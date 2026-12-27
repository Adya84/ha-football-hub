"""Normalize optional LS commentary and public match highlight links."""
from html import unescape
from html.parser import HTMLParser
import re


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def plain(value, limit):
    if not isinstance(value, str):
        return ""
    parser = _PlainText()
    try:
        parser.feed(unescape(value[:limit * 8]))
        parser.close()
    except ValueError:
        return ""
    return " ".join(" ".join(parser.parts).split())[:limit]


def commentary(payload, event_id):
    if str(payload.get("Eid")) != str(event_id):
        return {}
    rows = []
    seen = set()
    for item in (payload.get("Com") or []) if isinstance(payload.get("Com"), list) else []:
        if not isinstance(item, dict):
            continue
        minute, extra = item.get("Min"), item.get("MinEx")
        minute = str(minute) if isinstance(minute, (str, int)) else ""
        extra = str(extra) if isinstance(extra, (str, int)) else ""
        if not re.fullmatch(r"[0-9]{1,3}", minute):
            minute = ""
        if minute and re.fullmatch(r"[1-9][0-9]?", extra):
            minute += "+" + extra
        text = plain(item.get("Txt"), 280)
        key = (minute, text)
        if not text or key in seen:
            continue
        seen.add(key)
        rows.append({"minute": minute, "text": text})
        if len(rows) >= 20:
            break
    summary = payload.get("Els")
    return {"commentary": rows, "live_summary": plain(summary.get("Txt"), 850) if isinstance(summary, dict) else ""}


def social_highlights(payload, region="GB"):
    """Return attributable publisher links, not downloaded video streams."""
    output = []
    seen = set()
    for tweet in (payload.get("tweets") or []) if isinstance(payload.get("tweets"), list) else []:
        if not isinstance(tweet, dict):
            continue
        author = tweet.get("author") or {}
        if not isinstance(author, dict) or author.get("verified") is not True:
            continue
        regions = tweet.get("allowedRegions")
        if regions is not None and (not isinstance(regions, list) or region not in regions):
            continue
        username, post_id = str(author.get("username") or ""), str(tweet.get("id") or "")
        if not re.fullmatch(r"[A-Za-z0-9_]{1,15}", username) or not re.fullmatch(r"[0-9]{1,25}", post_id):
            continue
        url = f"https://x.com/{username}/status/{post_id}"
        if tweet.get("url") not in (url, f"https://twitter.com/{username}/status/{post_id}") or url in seen:
            continue
        seen.add(url)
        output.append({"title": "Match highlight", "publisher": plain(author.get("name"), 100) or username,
                       "url": url})
        if len(output) >= 5:
            break
    return output
