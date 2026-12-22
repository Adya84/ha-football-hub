"""Football Hub experimental LS adapter."""
from __future__ import annotations

import logging
from .fm import FMProvider, FMProviderError, FM_COUNTRY_CODES
from .ls import LSClient, LSError
from .ls_mapping import competition_fixtures, standings

_LOGGER = logging.getLogger(__name__)
LS_COMPETITIONS = {39: (65, "England", "Premier League")}
LS_NAMES = {
    "39": "Premier League",
    "40": "Championship",
    "41": "League One",
    "42": "League Two",
    "43": "National League",
    "61": "Ligue 1",
    "78": "Bundesliga",
    "88": "Eredivisie",
    "94": "Primeira Liga",
    "110": "Cymru Premier",
    "135": "Serie A",
    "140": "LaLiga",
    "144": "Belgian Pro League",
    "179": "Scottish Premiership",
    "180": "Scottish Championship",
    "181": "Scottish League One",
    "182": "Scottish League Two",
    "183": "Scottish Highland / Lowland leagues",
    "203": "Turkish Super Lig",
    "357": "Republic of Ireland Premier Division",
    "408": "Northern Ireland Premiership",
    "1001": "UEFA Champions League",
    "1002": "UEFA Europa League",
    "1003": "UEFA Conference League",
    "1101": "FA Cup",
    "1102": "EFL Cup",
    "1103": "Community Shield",
    "1201": "Scottish Cup",
    "1202": "Scottish League Cup",
    "1301": "Welsh Cup",
    "1401": "Irish Cup",
    "1501": "FAI Cup",
    "1601": "Copa del Rey",
    "1602": "Spanish Super Cup",
    "1701": "DFB-Pokal",
    "1702": "German Super Cup",
    "1801": "Coppa Italia",
    "1802": "Supercoppa Italiana",
    "1901": "Coupe de France",
    "1902": "Trophee des Champions",
    "2001": "KNVB Cup",
    "2002": "Johan Cruyff Shield",
    "2101": "Taca de Portugal",
    "2102": "Portuguese League Cup",
    "2103": "Portuguese Super Cup",
    "2201": "Belgian Cup",
    "2202": "Belgian Super Cup",
    "2301": "Turkish Cup",
    "2302": "Turkish Super Cup",
    "2400": "Greek Super League 1",
    "2401": "Greece Cup",
    "3010": "MLS",
    "3011": "USL Championship",
    "3012": "USL League One",
    "3013": "MLS Next Pro",
    "3014": "NISA",
    "3015": "NWSL",
    "3101": "US Open Cup",
    "3102": "USL Cup",
    "3103": "NWSL Challenge Cup"
}


class FootballHubAPIError(FMProviderError):
    """Football Hub provider error."""


class FootballHubAPI(FMProvider):
    """Experimental LS fixtures and standings with existing FM fallback."""

    def __init__(self, hass, api_key: str | None = None):
        super().__init__(hass)
        self.ls = LSClient(hass)
        self._ls_competitions = dict(LS_COMPETITIONS)

    async def _ls_competition(self, league_id):
        league_id = int(league_id)
        if league_id in self._ls_competitions:
            return self._ls_competitions[league_id]
        name = LS_NAMES.get(str(league_id))
        if not name:
            return None
        try:
            payload = await self.ls.search_competitions(name)
            candidates = {}
            for stage in payload.get("Stages", []):
                title = stage.get("Snm") or stage.get("CompN") or stage.get("Nm") or ""
                country = stage.get("Cnm") or ""
                cid = stage.get("CompId")
                if cid and self._norm(title) == self._norm(name):
                    candidates[str(cid)] = (int(cid), country, name)
            if len(candidates) == 1:
                result = next(iter(candidates.values()))
                self._ls_competitions[league_id] = result
                return result
            _LOGGER.warning("LS competition unresolved: %s", name)
        except (LSError, ValueError, TypeError) as exc:
            _LOGGER.warning("LS competition discovery failed: %s", exc)
        return None

    async def get_fixtures(self, league_id, season):
        competition = await self._ls_competition(league_id)
        if competition:
            try:
                cid, country, name = competition
                rows = competition_fixtures(await self.ls.fixtures(cid), int(league_id), country)
                if rows:
                    for row in rows:
                        row["league"]["name"] = name
                        row["league"]["country_code"] = FM_COUNTRY_CODES.get(int(league_id), "")
                    return rows
                _LOGGER.warning("LS fixtures returned no mapped events")
            except LSError as exc:
                _LOGGER.warning("LS fixtures unavailable: %s", exc)
        return await super().get_fixtures(league_id, season)

    async def get_standings(self, league_id, season):
        competition = await self._ls_competition(league_id)
        if competition:
            try:
                rows = standings(await self.ls.standings(competition[0]))
                if rows:
                    return rows
                _LOGGER.warning("LS standings returned no mapped rows")
            except LSError as exc:
                _LOGGER.warning("LS standings unavailable: %s", exc)
        return await super().get_standings(league_id, season)
