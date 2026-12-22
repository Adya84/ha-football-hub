"""Experimental LiveScore transport; not yet wired into the coordinator."""
from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import aiohttp
from homeassistant.helpers.aiohttp_client import async_get_clientsession

PUBLIC = "https://prod-cdn-public-api.lsmedia1.com/v1/api/app"
MATCHES = "https://prod-cdn-mev-api.lsmedia1.com/api/v2"
SEARCH = "https://prod-cdn-search-api.lsmedia1.com/api/v2"
TEAM = "https://prod-cdn-team-api.lsmedia1.com/v1/api/app"


class LiveScoreError(Exception):
    """LiveScore request failed."""


class LiveScoreClient:
    """Fetch raw LiveScore data using Home Assistant's shared session."""

    def __init__(self, hass):
        self.session = async_get_clientsession(hass)
        self._limit = asyncio.Semaphore(3)

    async def _get(self, url: str, **params: Any) -> dict:
        params.setdefault("locale", "en")
        try:
            async with self._limit:
                async with self.session.get(
                    url, params=params, timeout=aiohttp.ClientTimeout(total=20)
                ) as response:
                    if response.status != 200:
                        raise LiveScoreError(f"LiveScore HTTP {response.status}")
                    data = await response.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
            raise LiveScoreError("LiveScore request failed") from exc
        if not isinstance(data, dict):
            raise LiveScoreError("Unexpected LiveScore response structure")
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

    async def fixtures(self, competition_id: int) -> dict:
        return await self._get(f"{PUBLIC}/competition/{int(competition_id)}/details/0")

    async def standings(self, competition_id: int) -> dict:
        return await self._get(f"{PUBLIC}/competition/{int(competition_id)}/leagueTable")

    async def match(self, event_id: int, section: str) -> dict:
        if section not in {"scoreboard", "info", "incidents", "statistics", "lineups"}:
            raise ValueError("Unsupported match section")
        return await self._get(f"{PUBLIC}/{section}/soccer/{int(event_id)}")

    async def team(self, team_id: int) -> dict:
        return await self._get(f"{TEAM}/team/{int(team_id)}/details")
