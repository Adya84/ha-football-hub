"""Independent news feeds, combined without changing the existing news schema."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import logging
import re
from time import monotonic
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.etree import ElementTree

import aiohttp

_LOGGER = logging.getLogger(__name__)
LS_RSS = "https://www.livescore.com/en/news/rss.xml"
_MEDIA = "{http://search.yahoo.com/mrss/}"
_MAX_BYTES = 2 * 1024 * 1024
_MAX_PER_SOURCE = 30
_REFRESH_SECONDS = 3600
_RETRY_SECONDS = 300
_STALE_SECONDS = 86400


def _safe_url(value):
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme in ("https", "http") and parts.hostname and not (parts.username or parts.password):
            return value
    except ValueError:
        pass
    return None


def _published(value):
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
            stamp = float(value)
            return datetime.fromtimestamp(stamp / 1000 if stamp > 1e11 else stamp, timezone.utc)
        if not isinstance(value, str):
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            parsed = parsedate_to_datetime(value)
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def parse_ls_news(raw):
    """Read football headlines and metadata only, not article bodies."""
    if len(raw) > _MAX_BYTES or re.search(br"<!\s*(?:DOCTYPE|ENTITY)", raw, re.I):
        raise ValueError("Unsupported news XML")
    root = ElementTree.fromstring(raw)
    if root.tag != "rss" or root.find("channel") is None:
        raise ValueError("Unexpected news feed")
    output = []
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        url = _safe_url((item.findtext("link") or "").strip())
        published = _published(item.findtext("pubDate"))
        if not title or not url or published is None:
            continue
        parts = urlsplit(url)
        if parts.hostname not in {"www.livescore.com", "livescore.com"} or not parts.path.startswith("/en/news/football/"):
            continue
        image = None
        for tag in ("thumbnail", "content"):
            media = item.find(_MEDIA + tag)
            if media is not None:
                image = _safe_url(media.get("url"))
                if image:
                    break
        output.append({
            "id": "ls:" + hashlib.sha256(url.encode()).hexdigest()[:24],
            "title": title, "url": url, "image": image,
            "published": published.isoformat(), "source": "LiveScore",
            "source_icon": None,
        })
    if not output:
        raise ValueError("No usable football news items")
    return output


def _url_key(url):
    parts = urlsplit(url)
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                             if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid"}))
    return urlunsplit(("https", parts.netloc.lower(), parts.path.rstrip("/"), query, ""))


def merge_news(*feeds):
    """Keep newest articles, remove exact title/link duplicates, bound output."""
    output = []
    for feed in feeds:
        if not isinstance(feed, list):
            continue
        valid = []
        for item in feed:
            if not isinstance(item, dict) or not isinstance(item.get("title"), str):
                continue
            title = item["title"].strip()
            url = _safe_url(item.get("url"))
            if not title or not url:
                continue
            date = _published(item.get("published"))
            valid.append({**item, "title": title, "url": url,
                          "image": _safe_url(item.get("image")),
                          "source_icon": _safe_url(item.get("source_icon")),
                          "published": date.isoformat() if date else None})
        valid.sort(key=lambda item: item["published"] or "", reverse=True)
        output.extend(valid[:_MAX_PER_SOURCE])
    output.sort(key=lambda item: item["published"] or "", reverse=True)
    seen_urls, seen_titles = set(), set()
    result = []
    for item in output:
        url = _url_key(item["url"])
        title = " ".join(re.findall(r"\w+", item["title"].casefold()))
        if url in seen_urls or title in seen_titles:
            continue
        seen_urls.add(url)
        if title:
            seen_titles.add(title)
        result.append(item)
    return result


class CombinedNews:
    """Maintain a bounded independent cache for each news provider."""

    def __init__(self, session, fm_fetch):
        self.session = session
        self.fm_fetch = fm_fetch
        self._cache = {}
        self._retry_at = {}
        self._lock = asyncio.Lock()

    async def _fetch_ls(self):
        async with self.session.get(LS_RSS, timeout=aiohttp.ClientTimeout(total=15)) as response:
            response.raise_for_status()
            raw = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                raw.extend(chunk)
                if len(raw) > _MAX_BYTES:
                    raise ValueError("News feed too large")
        return await asyncio.to_thread(parse_ls_news, bytes(raw))

    async def _source(self, name, fetch):
        now = monotonic()
        cached = self._cache.get(name)
        if now < self._retry_at.get(name, 0):
            return cached[1] if cached and now - cached[0] < _STALE_SECONDS else []
        try:
            async with asyncio.timeout(35):
                result = await fetch()
            if not isinstance(result, list) or not result:
                raise ValueError("Empty or invalid news response")
            # Store only bounded metadata, not the RSS response or article text.
            result = merge_news(result)
            if not result:
                raise ValueError("No valid news articles")
            self._cache[name] = (monotonic(), result)
            self._retry_at[name] = monotonic() + _REFRESH_SECONDS
            return result
        except Exception as exc:
            self._retry_at[name] = monotonic() + _RETRY_SECONDS
            _LOGGER.debug("Optional %s news unavailable: %s", name, type(exc).__name__)
            return cached[1] if cached and monotonic() - cached[0] < _STALE_SECONDS else []

    async def get(self):
        async with self._lock:
            fm, ls = await asyncio.gather(self._source("FM", self.fm_fetch), self._source("LS", self._fetch_ls))
            return merge_news(fm, ls)[:40]
