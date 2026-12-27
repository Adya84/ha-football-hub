"""Experimental LS transport; not yet wired into the coordinator."""
from __future__ import annotations

import asyncio
import time
from datetime import date
from typing import Any

import aiohttp
from homeassistant.helpers.aiohttp_client import async_get_clientsession

PUBLIC = "https://prod-cdn-public-api.lsmedia1.com/v1/api/app"
MATCHES = "https://prod-cdn-mev-api.lsmedia1.com/api/v2"
SEARCH = "https://prod-cdn-search-api.lsmedia1.com/api/v2"
TEAM = "https://prod-cdn-team-api.lsmedia1.com/v1/api/app"
MEDIA = "https://prod-cdn-media-api.lsmedia1.com/api/v1"
COMMENTARY = "https://prod-cdn-commentary-api.lsmedia1.com/v1/api/app"
STATS = "https://prod-cdn-stats-api.lsmedia1.com/api/v1"


class LSError(Exception):
    """LS request failed."""


class LSClient:
    """Fetch raw LS data using Home Assistant's shared session."""

    def __init__(self, hass):
        self.session = async_get_clientsession(hass)
        self._limit = asyncio.Semaphore(3)
        self._cache = {}
        self._locks = {}

    async def _get(self, url: str, **params: Any) -> dict:
        params.setdefault("locale", "en")
        key = (url, tuple(sorted(params.items())))
        ttl = 15 if "/scoreboard/" in url or "/incidents/" in url or "/statistics/" in url or "/date/" in url else 300
        if url.startswith(COMMENTARY + "/") or "/media/twitter-highlights/" in url:
            ttl = 60
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            cached = self._cache.get(key)
            if cached and time.monotonic() - cached[0] < ttl:
                return cached[1]
            try:
                data = await self._request(url, params)
            except LSError:
                if url.startswith(COMMENTARY + "/") or "/media/twitter-highlights/" in url:
                    # Optional feed failures must not interrupt match data or trigger repeated requests.
                    data = cached[1] if cached else {}
                else:
                    raise
            self._cache[key] = (time.monotonic(), data)
            return data

    async def _request(self, url, params):
        try:
            async with self._limit:
                async with self.session.get(
                    url, params=params, timeout=aiohttp.ClientTimeout(total=20)
                ) as response:
                    if response.status != 200:
                        raise LSError(f"LS HTTP {response.status}")
                    data = await response.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
            raise LSError("LS request failed") from exc
        if not isinstance(data, dict):
            raise LSError("Unexpected LS response structure")
        return data

    async def daily_matches(self, day: date) -> dict:
        return await self._get(
            f"{MATCHES}/date/soccer/{day:%Y%m%d}/0",
            countryCode="GB", paging="false",
        )

    async def search_competitions(self, query: str) -> dict:
        return await self._get(
            f"{SEARCH}/search/soccer/stage",
            countryCode="GB", limit=10, query=query,
        )

    async def search_teams(self, query: str) -> dict:
        return await self._get(
            f"{SEARCH}/search/soccer/team",
            countryCode="GB", limit=10, query=query,
        )

    async def fixtures(self, competition_id: int) -> dict:
        return await self._get(f"{PUBLIC}/competition/{int(competition_id)}/details/0")

    async def stage(self, country: str, slug: str) -> dict:
        """Fetch a confirmed competition stage by its slugs, not its numeric ID."""
        return await self._get(
            f"{PUBLIC}/stage/soccer/{country}/{slug}/0", countryCode="GB"
        )

    async def standings(self, competition_id: int) -> dict:
        return await self._get(f"{PUBLIC}/competition/{int(competition_id)}/leagueTable")

    async def match(self, event_id: int, section: str) -> dict:
        if section not in {"scoreboard", "info", "incidents", "statistics", "lineups"}:
            raise ValueError("Unsupported match section")
        return await self._get(f"{PUBLIC}/{section}/soccer/{int(event_id)}")

    async def team(self, team_id: int) -> dict:
        return await self._get(f"{TEAM}/team/{int(team_id)}/details")

    async def squad(self, team_id: int) -> dict:
        return await self._get(f"{TEAM}/team/{int(team_id)}/squad")

    async def highlights(self, event_id: int) -> dict:
        return await self._get(
            f"{MEDIA}/event/{int(event_id)}",
            countryCode="GB", ageRestricted="true", platform="web",
        )

    async def commentary(self, event_id: int) -> dict:
        return await self._get(f"{COMMENTARY}/event/{int(event_id)}/comments")

    async def social_highlights(self, event_id: int) -> dict:
        return await self._get(f"{MEDIA}/media/twitter-highlights/{int(event_id)}", countryCode="GB")

    async def player_leaders(self, competition_id: int, group: str) -> dict:
        if group not in {"goals", "assist", "yellow_cards", "red_cards"}:
            raise ValueError("Unsupported player leaderboard")
        return await self._get(
            f"{STATS}/competition/{int(competition_id)}/playerStats/group/{group}",
            limit=25,
        )
