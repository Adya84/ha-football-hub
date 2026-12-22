"""Football Hub experimental LS adapter."""
from __future__ import annotations

import logging
from .fm import FMProvider, FMProviderError
from .ls import LSClient, LSError
from .ls_mapping import competition_fixtures, standings

_LOGGER = logging.getLogger(__name__)
LS_COMPETITIONS = {39: (65, "England", "Premier League")}


class FootballHubAPIError(FMProviderError):
    """Football Hub provider error."""


class FootballHubAPI(FMProvider):
    """Experimental LS fixtures and standings with existing FM fallback."""

    def __init__(self, hass, api_key: str | None = None):
        super().__init__(hass)
        self.ls = LSClient(hass)

    async def get_fixtures(self, league_id, season):
        competition = LS_COMPETITIONS.get(int(league_id))
        if competition:
            try:
                cid, country, name = competition
                rows = competition_fixtures(await self.ls.fixtures(cid), int(league_id), country)
                if rows:
                    for row in rows:
                        row["league"]["name"] = name
                        row["league"]["country_code"] = "ENG"
                    return rows
                _LOGGER.warning("LS fixtures returned no mapped events")
            except LSError as exc:
                _LOGGER.warning("LS fixtures unavailable: %s", exc)
        return await super().get_fixtures(league_id, season)

    async def get_standings(self, league_id, season):
        competition = LS_COMPETITIONS.get(int(league_id))
        if competition:
            try:
                rows = standings(await self.ls.standings(competition[0]))
                if rows:
                    return rows
                _LOGGER.warning("LS standings returned no mapped rows")
            except LSError as exc:
                _LOGGER.warning("LS standings unavailable: %s", exc)
        return await super().get_standings(league_id, season)
