"""Football Hub data coordinator with independent dataset refresh periods."""

from __future__ import annotations

import asyncio
import copy
from datetime import datetime, timezone
from datetime import timedelta
import logging
import random
from time import monotonic, time
from typing import Any, Awaitable
from urllib.parse import urlsplit

import aiohttp

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from ..competitions import COMPETITIONS
from ..engine import FootballHubEngine
from ..engine.helpers import clean_fixture, is_finished, is_not_started
from ..engine.nuvio import match_nuvio_event, nuvio_deep_link
from ..engine.standings import league_table
from .api import FootballHubAPI
from .announced import AnnouncedLineups

_LOGGER = logging.getLogger(__name__)

LIVE_TTL = 60
LIVE_DISCOVERY_TTL = 60 * 60
LIVE_PREMATCH_TTL = 5 * 60
LIVE_PREMATCH_WINDOW = 10 * 60
# Fixture status drives Fixtures, Live and Results. Refresh it alongside the
# minute-by-minute match feed so completed scores do not remain stale for six
# hours after full-time. The provider still caches the larger league payload.
FIXTURES_TTL = 60
STANDINGS_TTL = 6 * 60 * 60
PLAYERS_TTL = 12 * 60 * 60
LIVE_EVENTS_TTL = 60
LIVE_STATISTICS_TTL = 60
LINEUPS_TTL = 5 * 60
CLUB_PROFILE_TTL = 24 * 60 * 60
CLUB_STATS_TTL = 12 * 60 * 60
CLUB_SQUAD_TTL = 7 * 24 * 60 * 60
CLUB_ROSTER_TTL = 12 * 60 * 60
CLUB_INJURIES_TTL = 4 * 60 * 60
CLUB_TRANSFERS_TTL = 24 * 60 * 60
CLUB_HISTORY_TTL = 7 * 24 * 60 * 60
NEWS_TTL = 60 * 60
TV_GUIDE_TTL = 6 * 60 * 60
TRANSFER_MARKET_TTL = 60 * 60
COMPETITION_CATALOGUE_TTL = 7 * 24 * 60 * 60
NUVIO_CATALOGUE_TTL = 2 * 60
LIVE_RATE_LIMIT_BACKOFF = 30
PRE_LIVE_WINDOW = timedelta(minutes=5)
POST_LIVE_WINDOW = timedelta(hours=3, minutes=15)
PRE_LIVE_PROMOTION_END = timedelta(hours=2, minutes=15)


class FootballHubCoordinator(DataUpdateCoordinator):
    """Coordinate Football Hub data updates."""

    def __init__(self, hass, entry):
        """Initialise the coordinator."""
        self.entry = entry
        self.api = FootballHubAPI(hass, entry.data.get("api_key"))
        self._photo_task = None
        self._announced=AnnouncedLineups(self.api,Store(hass,1,f"football_hub_announced_{entry.entry_id}"))
        self._announced_task=None
        self._announced_tick=0
        self._photo_tick = 0
        self._photo_discovered = {}
        self._photo_active_team = None
        requested_competition = entry.options.get(
            "active_competition", entry.data["competition"]
        )
        self.competition_key = (
            requested_competition
            if requested_competition in COMPETITIONS
            else "premier_league"
        )
        self.competition = COMPETITIONS[self.competition_key]
        requested_cup = entry.options.get("active_cup", "")
        self.cup_key = requested_cup if requested_cup in COMPETITIONS and COMPETITIONS[requested_cup].get("type") == "cup" else ""
        self.cup_competition = COMPETITIONS.get(self.cup_key)
        self.season = entry.data["season"]
        self.engine = FootballHubEngine()
        self.cup_engine = FootballHubEngine()
        self._cache: dict[str, Any] = {}
        self._updated_at: dict[str, float] = {}
        self._club_page_store = Store(hass, 1, f"football_hub_club_pages_{entry.entry_id}")
        self._club_page_saved = None
        self._club_page_restored = None
        self._random_ttls: dict[str, float] = {}
        self._refresh_retry_after: dict[tuple, float] = {}
        self._live_rate_limited_until = 0.0
        self.supported_teams = dict(entry.options.get("supported_teams", {}))
        self.supported_team = self.supported_teams.get(
            self.competition_key, entry.options.get("supported_team", "")
        )
        self.my_clubs = dict(entry.options.get("my_clubs", {}))
        self.ui_preferences = dict(entry.options.get("ui_preferences", {}))
        stored_favourites = entry.options.get("favourite_clubs", [])
        self.favourite_clubs = self._normalise_favourite_clubs(stored_favourites)
        if "favourite_clubs" not in entry.options:
            # Migrate the old one-club-per-league selections without losing them.
            for competition_key, team in self.my_clubs.items():
                competition = COMPETITIONS.get(competition_key, {})
                if team and competition:
                    self.favourite_clubs.append({
                        "team": team,
                        "home_competition": competition_key,
                        "competitions": [competition_key],
                        "country": competition.get("country", ""),
                    })
        self.favourite_clubs = self._normalise_favourite_clubs(self.favourite_clubs)
        self.my_club = self._favourite_for_competition(self.competition_key) or self.my_clubs.get(self.competition_key, "")
        self.selected_live_fixture = ""

        super().__init__(
            hass,
            _LOGGER,
            name=f"Football Hub - {self.competition['name']}",
            update_interval=timedelta(seconds=30),
        )

    @staticmethod
    def _default_club_competitions(home_competition: str) -> list[str]:
        """Return the league, national cups and UEFA cups for a saved club."""
        home = COMPETITIONS.get(home_competition, {})
        home_country = home.get("country", "")
        national_cups = [
            key for key, competition in COMPETITIONS.items()
            if competition.get("type") == "cup"
            and competition.get("country") == home_country
        ]
        european_cups = [
            key for key, competition in COMPETITIONS.items()
            if competition.get("type") == "cup"
            and competition.get("country") == "Europe"
        ]
        return list(dict.fromkeys([home_competition, *national_cups, *european_cups]))

    @staticmethod
    def _normalise_favourite_clubs(records: list[dict[str, Any]] | Any) -> list[dict[str, Any]]:
        """Merge legacy competition-specific favourites into one club record."""
        merged: dict[str, dict[str, Any]] = {}
        for item in records or []:
            if not isinstance(item, dict) or not str(item.get("team") or "").strip():
                continue
            team = str(item["team"]).strip()
            key = team.casefold()
            competitions = item.get("competitions") or [item.get("home_competition") or item.get("competition")]
            competitions = [str(value) for value in competitions if str(value) in COMPETITIONS]
            if not competitions:
                continue
            record = merged.setdefault(key, {"team": team, "home_competition": "", "competitions": [], "country": item.get("country", "")})
            for competition in competitions:
                if competition not in record["competitions"]:
                    record["competitions"].append(competition)
            preferred = str(item.get("home_competition") or item.get("competition") or "")
            if not record["home_competition"] or (COMPETITIONS.get(preferred, {}).get("type") == "league"):
                record["home_competition"] = preferred if preferred in COMPETITIONS else record["competitions"][0]
            if not record["country"]:
                record["country"] = COMPETITIONS[record["home_competition"]].get("country", "")
            for competition in FootballHubCoordinator._default_club_competitions(record["home_competition"]):
                if competition not in record["competitions"]:
                    record["competitions"].append(competition)
        return list(merged.values())

    def _favourite_for_competition(self, competition_key: str) -> str:
        return next((str(item.get("team")) for item in self.favourite_clubs if competition_key in item.get("competitions", [])), "")

    def club_matches(self, team: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Return one club's matches across its linked competitions."""
        favourite = next((item for item in self.favourite_clubs if str(item.get("team", "")).casefold() == str(team or "").casefold()), {})
        competition_keys = favourite.get("competitions", []) or [self.competition_key]
        merged: dict[str, dict[str, Any]] = {}
        folded = str(team or "").casefold()
        for competition_key in competition_keys:
            source = self._cache.get("fixtures", []) if competition_key == self.competition_key else self._cache.get(f"favourite:{competition_key}:fixtures", [])
            for raw in source or []:
                clean = clean_fixture(raw)
                if folded not in {str(clean.get("home_team") or "").casefold(), str(clean.get("away_team") or "").casefold()}:
                    continue
                clean["competition_key"] = competition_key
                clean["competition_name"] = COMPETITIONS.get(competition_key, {}).get("name", clean.get("league", ""))
                merged[str(clean.get("fixture_id") or f"{competition_key}:{clean.get('timestamp')}")] = clean
        matches = list(merged.values())
        return (
            sorted([item for item in matches if is_not_started({"fixture": {"status": {"short": item.get("status_short")}, "timestamp": item.get("timestamp")}})], key=lambda item: item.get("timestamp") or 0),
            sorted([item for item in matches if item.get("status_short") in {"FT", "AET", "PEN"}], key=lambda item: item.get("timestamp") or 0, reverse=True),
        )

    def _is_stale(self, key: str, ttl: int, *, randomise: bool = True) -> bool:
        """Return whether a cached dataset needs refreshing."""
        if monotonic() < self._refresh_retry_after.get((self.competition_key, key), 0):
            return False
        if key not in self._cache or key not in self._updated_at:
            return True
        if key == "club_squad":
            rows = self._cache.get(key) or []
            if not rows or rows[0].get("roster_stale"):
                return True
        effective_ttl = ttl
        if randomise:
            effective_ttl = self._random_ttls.setdefault(
                key, random.uniform(ttl, ttl * 2)
            )
        return monotonic() - self._updated_at[key] >= effective_ttl

    def _store(self, key: str, value: Any) -> None:
        """Store a refreshed dataset."""
        if key in {"club_profile", "club_squad"} and value:
            profile = value[0] if isinstance(value, list) else {}
            team = profile.get("team", {}) if isinstance(profile, dict) else {}
            expected_id = getattr(self, "_club_data_id", None) or self._club_context()[0]
            actual_id = team.get("id") if isinstance(team, dict) else None
            actual_name = team.get("name") if isinstance(team, dict) else None
            if ((expected_id and actual_id and str(expected_id) != str(actual_id))
                    or (self.my_club and actual_name and actual_name.casefold() != self.my_club.casefold())):
                _LOGGER.warning("Discarding club data for a different team: %s", actual_name)
                for cached_key in list(self._cache):
                    if cached_key.startswith("club_"):
                        self._cache.pop(cached_key, None)
                        self._updated_at.pop(cached_key, None)
                return
        if self._cache.get(key) != value:
            self._cache[key] = value
            if key == "fixtures":
                self._updated_at.pop("club_prediction", None)
                self._updated_at.pop("club_statistics", None)
        self._updated_at[key] = monotonic()
        self._random_ttls.pop(key, None)
        if self._club_page_saved is not None and (key.startswith("club_") or key.endswith(":standings") or key in {"fixtures", "standings", "player_leaderboards", "teams"}):
            namespace = self._club_page_namespace(key)
            self._club_page_saved.setdefault(namespace, {})[key] = {"data": value, "checked": time()}
            self._club_page_store.async_delay_save(lambda: self._club_page_saved, 5)

    def _club_page_namespace(self, key):
        if key.startswith("favourite:"):
            return f"{key.split(':', 2)[1]}:{self.season}:favourite"
        club = self.my_club.strip().casefold() if key.startswith("club_") else "league"
        # Older club snapshots can contain identifiers from the previous data
        # service. Keep those snapshots out of the current club page.
        if key.startswith("club_"):
            return f"{self.competition_key}:{self.season}:v3:{club}"
        return f"{self.competition_key}:{self.season}:{club}"

    @staticmethod
    def _obsolete_ls_squad(rows):
        """Reject pre-LS-authority squad snapshots, not other club datasets."""
        if not isinstance(rows, list):
            return True
        for group in rows:
            if not isinstance(group, dict):
                return True
            team = group.get("team") or {}
            if str(team.get("id") or "").startswith("ls:") and group.get("roster_source") != "LS":
                return True
        return False

    async def _restore_club_page(self):
        if self._club_page_saved is None:
            self._club_page_saved = await self._club_page_store.async_load() or {}
        selection = self._club_page_namespace("club_profile")
        if self._club_page_restored == selection:
            return
        favourite_namespaces = {
            self._club_page_namespace(f"favourite:{key}:standings")
            for favourite in self.favourite_clubs
            for key in favourite.get("competitions", [])
        }
        for namespace in (self._club_page_namespace("fixtures"), selection, *favourite_namespaces):
            for key, record in self._club_page_saved.get(namespace, {}).items():
                if key not in self._cache and isinstance(record, dict) and "data" in record:
                    if key == "club_squad" and self._obsolete_ls_squad(record["data"]):
                        _LOGGER.info("Ignoring old club squad cache; refreshing from LS")
                        continue
                    self._cache[key] = record["data"]
                    self._updated_at[key] = monotonic() - max(0, time() - record.get("checked", 0))
        self._club_page_restored = selection

    def _live_feed_refresh_due(self) -> bool:
        """Use hourly discovery, five-minute pre-match and one-minute live polling."""
        if "live_feed" not in self._cache or "live_feed" not in self._updated_at:
            return True
        age = monotonic() - self._updated_at["live_feed"]
        feed = self._cache.get("live_feed", []) or []
        live_statuses = {"1H", "HT", "2H", "ET", "BT", "P", "SUSP", "INT", "LIVE"}
        if any(
            (((item or {}).get("fixture") or {}).get("status") or {}).get("short") in live_statuses
            for item in feed
        ):
            return age >= LIVE_TTL

        # Reconstruct the wall-clock time of the last successful feed request,
        # then wake exactly ten minutes before the nearest scheduled kickoff.
        fetched_at = datetime.now(timezone.utc).timestamp() - age
        seconds_to_window: list[float] = []
        now = datetime.now(timezone.utc)
        for item in feed:
            fixture = (item or {}).get("fixture", {}) or {}
            status = (fixture.get("status", {}) or {}).get("short")
            if status not in {"NS", "TBD"}:
                continue
            value = fixture.get("date")
            if not value:
                continue
            try:
                kickoff = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except ValueError:
                continue
            seconds = (kickoff - now).total_seconds()
            if 0 <= seconds <= LIVE_PREMATCH_WINDOW:
                return age >= LIVE_PREMATCH_TTL
            if seconds > LIVE_PREMATCH_WINDOW:
                seconds_to_window.append(kickoff.timestamp() - fetched_at - LIVE_PREMATCH_WINDOW)

        next_due = min([LIVE_DISCOVERY_TTL, *seconds_to_window]) if seconds_to_window else LIVE_DISCOVERY_TTL
        return age >= max(30, next_due)

    def _live_poll_window_active(self) -> bool:
        """Poll live data from five minutes before kickoff through match end."""
        now = datetime.now(timezone.utc)
        for item in self._cache.get("fixtures", []) or []:
            fixture = (item or {}).get("fixture", {}) or {}
            status = (fixture.get("status", {}) or {}).get("short")
            if status in {"1H", "HT", "2H", "ET", "BT", "P", "SUSP", "INT", "LIVE"}:
                return True
            value = fixture.get("date")
            if not value:
                continue
            try:
                kickoff = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except ValueError:
                continue
            if kickoff - PRE_LIVE_WINDOW <= now <= kickoff + POST_LIVE_WINDOW:
                return True
        return not self._cache.get("fixtures")

    def _pre_live_matches(self) -> list[dict[str, Any]]:
        """Expose matches as awaiting live data shortly before kickoff."""
        now = datetime.now(timezone.utc)
        waiting: list[dict[str, Any]] = []
        for item in self._cache.get("fixtures", []) or []:
            fixture = (item or {}).get("fixture", {}) or {}
            status = (fixture.get("status", {}) or {}).get("short")
            if status not in {"NS", "TBD"}:
                continue
            value = fixture.get("date")
            if not value:
                continue
            try:
                kickoff = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except ValueError:
                continue
            if not kickoff - PRE_LIVE_WINDOW <= now <= kickoff + PRE_LIVE_PROMOTION_END:
                continue
            promoted = copy.deepcopy(item)
            promoted_league = promoted.setdefault("league", {})
            if not promoted_league.get("country"):
                promoted_league["country"] = self.competition.get("country")
            promoted_fixture = promoted.setdefault("fixture", {})
            promoted_fixture["status"] = {
                "short": "LIVE",
                "long": "Awaiting kickoff API data",
                "elapsed": None,
            }
            promoted["awaiting_live_api_data"] = True
            waiting.append(promoted)
        return waiting

    async def async_set_competition(self, competition_key: str, club_override: str = "") -> None:
        """Switch the active competition and refresh every dataset."""
        if competition_key not in COMPETITIONS:
            raise ValueError(f"Unknown competition: {competition_key}")
        if competition_key == self.competition_key:
            return
        old_competition_key = self.competition_key
        if self._cache.get("fixtures") is not None:
            self._cache[f"favourite:{old_competition_key}:fixtures"] = self._cache["fixtures"]
            self._updated_at[f"favourite:{old_competition_key}:fixtures"] = self._updated_at.get("fixtures", monotonic())
        if self._cache.get("standings") is not None:
            self._cache[f"favourite:{old_competition_key}:standings"] = self._cache["standings"]
            self._updated_at[f"favourite:{old_competition_key}:standings"] = self._updated_at.get("standings", monotonic())
        saved_favourite_cache = {key: value for key, value in self._cache.items() if key.startswith("favourite:")}
        saved_favourite_times = {key: value for key, value in self._updated_at.items() if key.startswith("favourite:")}
        self.competition_key = competition_key
        self.competition = COMPETITIONS[competition_key]
        self.supported_team = self.supported_teams.get(competition_key, "")
        self.my_club = club_override or self._favourite_for_competition(competition_key) or self.my_clubs.get(competition_key, "")
        self._cache.clear()
        self._updated_at.clear()
        self._cache.update(saved_favourite_cache)
        self._updated_at.update(saved_favourite_times)
        cached_fixtures = self._cache.get(f"favourite:{competition_key}:fixtures")
        cached_standings = self._cache.get(f"favourite:{competition_key}:standings")
        if cached_fixtures is not None:
            self._cache["fixtures"] = cached_fixtures
            self._updated_at["fixtures"] = self._updated_at.get(f"favourite:{competition_key}:fixtures", monotonic())
        if cached_standings is not None:
            self._cache["standings"] = cached_standings
            self._updated_at["standings"] = self._updated_at.get(f"favourite:{competition_key}:standings", monotonic())
        self._random_ttls.clear()
        self._club_data_id = None
        for retry_key in list(self._refresh_retry_after):
            if retry_key[1].startswith("club_"):
                self._refresh_retry_after.pop(retry_key, None)
        self._live_rate_limited_until = 0.0
        empty_data = {
            "live": [],
            "fixtures": [],
            "standings": [],
            "top_scorers": [],
            "top_assists": [],
            "live_events": [],
            "live_statistics": [],
            "live_lineups": [],
            "live_details": {},
        }
        self.engine.update(empty_data)
        options = {**self.entry.options, "active_competition": competition_key}
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        self.async_set_updated_data(empty_data)
        await self.async_request_refresh()

    async def async_set_cup(self, competition_key: str) -> None:
        """Select a cup without changing the active domestic league."""
        competition = COMPETITIONS.get(competition_key)
        if not competition or competition.get("type") != "cup":
            raise ValueError(f"Unknown cup competition: {competition_key}")
        if competition_key == self.cup_key and self._cache.get("cup_fixtures") is not None:
            return
        self.cup_key = competition_key
        self.cup_competition = competition
        for key in list(self._cache):
            if key.startswith("cup_"):
                self._cache.pop(key, None)
                self._updated_at.pop(key, None)
        self.cup_engine.update({"live": [], "fixtures": [], "standings": [], "top_scorers": [], "top_assists": []})
        options = {**self.entry.options, "active_cup": competition_key}
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        current = dict(self.data or {})
        current.update({"cup_key": self.cup_key, "cup_fixtures": [], "cup_standings": []})
        self.async_set_updated_data(current)
        await self.async_request_refresh()

    async def async_set_supported_team(self, team: str) -> None:
        """Persist the team whose live match receives detailed API polling."""
        self.supported_team = str(team or "").strip()
        self.supported_teams[self.competition_key] = self.supported_team
        options = {
            **self.entry.options,
            "supported_team": self.supported_team,
            "supported_teams": self.supported_teams,
        }
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        await self.async_request_refresh()

    async def async_set_my_club(self, team: str, home_competition: str = "", view_only: bool = False) -> None:
        """Persist the My Club selection and refresh club datasets."""
        saved = next((item for item in self.favourite_clubs if str(item.get("team") or "").casefold() == str(team or "").strip().casefold()), None)
        home_competition = home_competition or (saved or {}).get("home_competition") or self.competition_key
        if home_competition not in COMPETITIONS or COMPETITIONS[home_competition]["type"] != "league":
            raise ValueError(f"Unknown home league: {home_competition}")
        previous_club = self.my_club
        self.my_club = str(team or "").strip()
        if not view_only:
            self.my_clubs[home_competition] = self.my_club
        if previous_club.casefold() != self.my_club.casefold():
            for key in list(self._cache):
                if key.startswith("club_"):
                    self._cache.pop(key, None)
                    self._updated_at.pop(key, None)
            self._club_page_restored = None
            self._club_data_id = None
            for retry_key in list(self._refresh_retry_after):
                if retry_key[1].startswith("club_"):
                    self._refresh_retry_after.pop(retry_key, None)
        else:
            # Manual reload checks stale sections without blanking saved data.
            for key in list(self._updated_at):
                if key.startswith("club_"):
                    self._updated_at.pop(key, None)
        favourite = next((item for item in self.favourite_clubs if item.get("team", "").casefold() == self.my_club.casefold()), None)
        if favourite and not view_only:
            old_home = favourite.get("home_competition")
            if old_home != home_competition and self.my_clubs.get(old_home) == self.my_club:
                self.my_clubs.pop(old_home, None)
            favourite["home_competition"] = home_competition
            favourite["competitions"] = self._default_club_competitions(home_competition)
            favourite["country"] = COMPETITIONS[home_competition]["country"]
        elif self.my_club and not view_only:
            if len(self.favourite_clubs) >= 5:
                raise ValueError("A maximum of five favourite clubs is supported")
            self.favourite_clubs.append({
                "team": self.my_club,
                "home_competition": home_competition,
                "competitions": self._default_club_competitions(home_competition),
                "country": COMPETITIONS[home_competition]["country"],
            })
        if not view_only:
            options = {
                **self.entry.options,
                "my_clubs": self.my_clubs,
                "favourite_clubs": self.favourite_clubs,
            }
            self.hass.config_entries.async_update_entry(self.entry, options=options)
        if home_competition != self.competition_key:
            if view_only:
                await self.async_set_competition(home_competition, self.my_club)
            else:
                await self.async_set_competition(home_competition)
        else:
            await self.async_request_refresh()

    async def async_set_ui_preferences(self, preferences: dict[str, Any]) -> None:
        """Persist shared panel preferences for use on every device."""
        self.ui_preferences = dict(preferences or {})
        options = {**self.entry.options, "ui_preferences": self.ui_preferences}
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        self._updated_at.pop("nuvio_events", None)
        current = dict(self.data or {})
        current["ui_preferences"] = self.ui_preferences
        self.async_set_updated_data(current)
        await self.async_request_refresh()

    def _nuvio_catalogue_url(self) -> str:
        """Return the supported public Nuvio football catalogue URL, if set.

        The beta intentionally accepts only Sports Streams' public catalogue.
        That avoids turning a Home Assistant preference into a general-purpose
        server-side URL fetcher while the matching behaviour is being tested.
        """
        manifest_url = str(self.ui_preferences.get("nuvioManifestUrl") or "").strip()
        parsed = urlsplit(manifest_url)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "sports.highfly.to"
            or not parsed.path.endswith("/manifest.json")
        ):
            return ""
        return f"{manifest_url.rsplit('/manifest.json', 1)[0]}/catalog/sport/sports_football.json"

    async def _async_get_nuvio_events(self) -> list[dict[str, Any]]:
        """Read public event names only; stream resources are never requested."""
        catalogue_url = self._nuvio_catalogue_url()
        if not catalogue_url:
            return []
        try:
            timeout = aiohttp.ClientTimeout(total=10)
            async with async_get_clientsession(self.hass).get(catalogue_url, timeout=timeout) as response:
                response.raise_for_status()
                payload = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            _LOGGER.warning("Football Hub could not load the configured Nuvio football catalogue: %s", err)
            return []
        metas = payload.get("metas", []) if isinstance(payload, dict) else []
        return [item for item in metas if isinstance(item, dict)]

    @staticmethod
    def _nuvio_watch_links(matches: list[dict[str, Any]], events: list[dict[str, Any]]) -> dict[str, str]:
        """Map known Football Hub fixture IDs to uniquely matching Nuvio events."""
        links: dict[str, str] = {}
        for match in matches:
            fixture = (match or {}).get("fixture", {}) or {}
            teams = (match or {}).get("teams", {}) or {}
            event = match_nuvio_event(
                (teams.get("home") or {}).get("name"),
                (teams.get("away") or {}).get("name"),
                events,
            )
            fixture_id = fixture.get("id")
            if fixture_id not in (None, "") and event:
                links[str(fixture_id)] = nuvio_deep_link(event["id"])
        return links

    @staticmethod
    def _with_nuvio_watch_links(matches: list[dict[str, Any]], links: dict[str, str]) -> list[dict[str, Any]]:
        """Attach a UI-only Nuvio link without changing provider cache entries."""
        enriched = []
        for match in matches or []:
            if not isinstance(match, dict):
                continue
            fixture_id = str(((match.get("fixture") or {}).get("id") or ""))
            link = links.get(fixture_id)
            enriched.append({**match, **({"nuvio_watch_url": link} if link else {})})
        return enriched

    async def async_remove_favourite_club(self, team: str, competition_key: str = "") -> None:
        """Remove a permanent favourite while leaving the viewed club selectable."""
        folded = str(team or "").strip().casefold()
        self.favourite_clubs = [
            item for item in self.favourite_clubs
            if not (
                str(item.get("team", "")).casefold() == folded
                and (not competition_key or competition_key in item.get("competitions", []))
            )
        ]
        options = {**self.entry.options, "favourite_clubs": self.favourite_clubs}
        self.hass.config_entries.async_update_entry(self.entry, options=options)
        await self.async_request_refresh()

    async def async_set_selected_live_match(self, fixture_id: str) -> None:
        """Load detailed data for the match selected in the panel."""
        self.selected_live_fixture = str(fixture_id or "").strip()
        await self.async_request_refresh()

    async def _resolve_club_data_id(self, team_id, league_id):
        """Use the verified LS identity for enrichment, not a foreign provider ID."""
        if str(team_id).startswith("ls:"):
            return team_id
        resolved = await self.api.find_team_id(self.my_club, league_id)
        if resolved:
            return resolved
        if str(team_id).startswith("espn:") or int(league_id) in (111, 112):
            return None
        return team_id

    def _club_context(self) -> tuple[int | None, int | None, int | None]:
        """Return selected team id, next opponent id and fixture id."""
        team_id = opponent_id = fixture_id = None
        next_time = float("inf")
        for item in self._cache.get("fixtures", []) or []:
            teams = (item or {}).get("teams", {}) or {}
            home = teams.get("home", {}) or {}
            away = teams.get("away", {}) or {}
            if str(home.get("name", "")).casefold() == self.my_club.casefold():
                team_id, candidate_opponent = home.get("id"), away.get("id")
            elif str(away.get("name", "")).casefold() == self.my_club.casefold():
                team_id, candidate_opponent = away.get("id"), home.get("id")
            else:
                continue
            fixture = (item or {}).get("fixture") or {}
            timestamp = fixture.get("timestamp")
            if timestamp and timestamp > datetime.now(timezone.utc).timestamp() and timestamp < next_time and (fixture.get("status") or {}).get("short") in {"NS", "TBD"}:
                fixture_id, opponent_id, next_time = fixture.get("id"), candidate_opponent, timestamp
        return team_id, opponent_id, fixture_id

    @staticmethod
    def _team_context(team: str, fixtures: list[dict[str, Any]]) -> tuple[int | None, list, list]:
        """Return a team id plus its upcoming and completed fixtures."""
        team_id = None
        upcoming, results = [], []
        folded = str(team or "").casefold()
        for item in fixtures or []:
            teams = (item or {}).get("teams", {}) or {}
            home, away = teams.get("home", {}) or {}, teams.get("away", {}) or {}
            if folded not in {str(home.get("name", "")).casefold(), str(away.get("name", "")).casefold()}:
                continue
            team_id = team_id or (home.get("id") if str(home.get("name", "")).casefold() == folded else away.get("id"))
            status = ((((item or {}).get("fixture") or {}).get("status") or {}).get("short") or "")
            (results if status in {"FT", "AET", "PEN"} else upcoming).append(item)
        return team_id, upcoming, results

    def _merge_finished_live_friendlies(self, feed: list[dict[str, Any]]) -> None:
        """Move completed friendlies into the active league's result dataset."""
        fixtures = self._cache.get("fixtures", []) or []
        league_teams = {
            str(team.get("name") or "").casefold()
            for item in fixtures
            for team in (
                (((item or {}).get("teams") or {}).get("home") or {}),
                (((item or {}).get("teams") or {}).get("away") or {}),
            )
            if team.get("name")
        }
        # Welsh fallback tables can be available before their first fixture.
        for wrapper in self._cache.get("teams", []) or []:
            team = (wrapper or {}).get("team") or wrapper or {}
            if team.get("name"):
                league_teams.add(str(team["name"]).casefold())

        merged = {
            str(((item or {}).get("fixture") or {}).get("id")): item
            for item in fixtures
            if ((item or {}).get("fixture") or {}).get("id") not in (None, "")
        }
        for item in feed or []:
            league_name = str(((item or {}).get("league") or {}).get("name") or "").casefold()
            status = ((((item or {}).get("fixture") or {}).get("status") or {}).get("short"))
            sides = (item or {}).get("teams") or {}
            names = {
                str((sides.get("home") or {}).get("name") or "").casefold(),
                str((sides.get("away") or {}).get("name") or "").casefold(),
            }
            fixture_id = ((item or {}).get("fixture") or {}).get("id")
            if (
                "friend" in league_name
                and status in {"FT", "AET", "PEN"}
                and fixture_id not in (None, "")
                and bool(names & league_teams)
            ):
                merged[str(fixture_id)] = item
        self._cache["fixtures"] = sorted(
            merged.values(),
            key=lambda item: (((item or {}).get("fixture") or {}).get("timestamp") or 0),
        )

    async def _async_update_data(self):
        await self._restore_club_page()
        """Refresh only datasets whose cache period has expired."""
        league_id = self.competition["league_id"]
        requests: list[tuple[str, Awaitable[Any]]] = []

        if self._live_feed_refresh_due():
            requests.append(("live_feed", self.api.get_live_feed(league_id, self.season)))
        if self._is_stale("fixtures", FIXTURES_TTL):
            requests.append(("fixtures", self.api.get_fixtures(league_id, self.season)))
        if self._is_stale("standings", STANDINGS_TTL):
            requests.append(("standings", self.api.get_standings(league_id, self.season)))
        if self._is_stale("player_leaderboards", PLAYERS_TTL):
            requests.append(
                ("player_leaderboards", self.api.get_player_leaderboards(league_id, self.season))
            )
        if self._nuvio_catalogue_url() and self._is_stale("nuvio_events", NUVIO_CATALOGUE_TTL, randomise=False):
            requests.append(("nuvio_events", self._async_get_nuvio_events()))

        # Portal feeds are cached independently and never join the one-minute
        # live loop. They refresh only when their own longer TTL expires.
        portal_requests = [
            ("news", NEWS_TTL, self.api.get_trending_news),
            (
                "tv_guide",
                TV_GUIDE_TTL,
                lambda: self.api.get_tv_guide(self.competition.get("country", "England")),
            ),
            ("latest_transfers", TRANSFER_MARKET_TTL, self.api.get_latest_transfers),
            ("top_transfers", TRANSFER_MARKET_TTL, self.api.get_top_transfers),
            ("competition_catalogue", COMPETITION_CATALOGUE_TTL, self.api.get_competition_catalogue),
        ]
        portal_request_budget = 2
        for key, ttl, request_factory in portal_requests:
            if portal_request_budget and self._is_stale(key, ttl):
                requests.append((key, request_factory()))
                portal_request_budget -= 1

        # Cup datasets are independent so selecting a cup never replaces the
        # active domestic league used by the main dashboard tabs.
        if self.cup_competition:
            cup_league_id = self.cup_competition["league_id"]
            if self._is_stale("cup_fixtures", FIXTURES_TTL):
                requests.append(("cup_fixtures", self.api.get_fixtures(cup_league_id, self.season)))
            if self.cup_competition.get("has_table") and self._is_stale("cup_standings", STANDINGS_TTL):
                requests.append(("cup_standings", self.api.get_standings(cup_league_id, self.season)))
            if self._is_stale("cup_top_scorers", PLAYERS_TTL):
                requests.append(("cup_top_scorers", self.api.get_top_scorers(cup_league_id, self.season)))

        team_id, opponent_id, next_fixture_id = self._club_context()
        if self.my_club and not team_id:
            # The club page must not depend on the selected league's fixture
            # cache being populated before it can identify its team.
            for group in self._cache.get("standings", []) or []:
                for table in ((group.get("league") or {}).get("standings") or []):
                    for row in table:
                        candidate = row.get("team") or {}
                        if str(candidate.get("name") or "").casefold() == self.my_club.casefold():
                            team_id = candidate.get("id")
                            break
                    if team_id:
                        break
                if team_id:
                    break
        club_data_id = await self._resolve_club_data_id(team_id, league_id) if self.my_club else None
        self._club_data_id = club_data_id
        # The fixture identity stays untouched for tables and match navigation.
        # Invalidate enrichment if a previous provider identity was cached.
        for key in ("club_profile", "club_squad"):
            cached = self._cache.get(key) or []
            if club_data_id and cached and str((cached[0].get("team") or {}).get("id")) != str(club_data_id):
                for cached_key in list(self._cache):
                    if cached_key.startswith("club_"):
                        self._cache.pop(cached_key, None)
                        self._updated_at.pop(cached_key, None)
                break
        if str(club_data_id).startswith("ls:"):
            cached = self._cache.get("club_squad") or []
            if cached and (self._obsolete_ls_squad(cached) or cached[0].get("roster_source") != "LS"):
                self._cache.pop("club_squad", None)
                self._updated_at.pop("club_squad", None)
                self._refresh_retry_after.pop((self.competition_key, "club_squad"), None)
                _LOGGER.info("Discarded obsolete club roster for %s", self.my_club)
        if not team_id:
            team_id = club_data_id
        if self.my_club and team_id:
            # Two datasets per cycle; fixtures and club enrichment use separate IDs.
            club_request_budget = 2
            club_requests = [
                ("club_profile", CLUB_PROFILE_TTL, lambda: self.api.get_team(club_data_id, league_id)),
                ("club_squad", CLUB_ROSTER_TTL, lambda: self.api.get_squad(club_data_id)),
                ("club_coach", CLUB_PROFILE_TTL, lambda: self.api.get_coach(club_data_id)),
                ("club_statistics", CLUB_STATS_TTL, lambda: self.api.get_team_statistics(club_data_id, league_id, self.season)),
                ("club_seasons", CLUB_PROFILE_TTL, lambda: self.api.get_team_seasons(club_data_id)),
                ("club_injuries", CLUB_INJURIES_TTL, lambda: self.api.get_injuries(club_data_id, self.season)),
                ("club_transfers", CLUB_TRANSFERS_TTL, lambda: self.api.get_transfers(club_data_id)),
                ("club_history", CLUB_HISTORY_TTL, lambda: self.api.get_team_history(club_data_id)),
                ("club_players", CLUB_STATS_TTL, lambda: self.api.get_team_players(club_data_id, league_id, self.season)),
            ] if club_data_id else []
            if opponent_id and club_data_id and str(team_id).startswith("ls:") == str(opponent_id).startswith("ls:"):
                club_requests.append(("club_head_to_head", CLUB_STATS_TTL, lambda: self.api.get_head_to_head(team_id, opponent_id)))
            if next_fixture_id:
                club_requests.append(("club_prediction", CLUB_STATS_TTL, lambda: self.api.get_prediction(next_fixture_id, self._cache.get("fixtures", []))))
            for key, ttl, request_factory in club_requests:
                if club_request_budget and self._is_stale(key, ttl):
                    requests.append((key, request_factory()))
                    club_request_budget -= 1

            squad_response = self._cache.get("club_squad", []) or []
            squad_players = (squad_response[0].get("players", []) if squad_response else []) or []
            player_ids = [item.get("id") for item in squad_players if item.get("id")]
            coach_response = self._cache.get("club_coach", []) or []
            coach_id = (coach_response[0] or {}).get("id") if coach_response else None
            if club_request_budget and player_ids and self._is_stale("club_player_trophies", CLUB_SQUAD_TTL):
                requests.append(("club_player_trophies", self.api.get_trophies_for_players(player_ids)))
                club_request_budget -= 1
            if club_request_budget and player_ids and self._is_stale("club_sidelined", CLUB_INJURIES_TTL):
                requests.append(("club_sidelined", self.api.get_sidelined_players(player_ids)))
                club_request_budget -= 1
            if club_request_budget and coach_id and self._is_stale("club_coach_trophies", CLUB_SQUAD_TTL):
                requests.append(("club_coach_trophies", self.api.get_trophies_for_coach(coach_id)))
                club_request_budget -= 1

        # Keep lightweight fixture/table snapshots for every permanent favourite.
        # Current-league data is reused, and at most two background datasets are
        # requested per coordinator cycle to avoid bursts.
        favourite_competitions = dict.fromkeys(
            competition_key
            for favourite in self.favourite_clubs
            for competition_key in favourite.get("competitions", [])
        )
        home_competitions = dict.fromkeys(
            favourite.get("home_competition") for favourite in self.favourite_clubs
        )
        favourite_candidates = []
        for competition_key in home_competitions:
            if competition_key != self.competition_key and competition_key in COMPETITIONS:
                key = f"favourite:{competition_key}:standings"
                if self._is_stale(key, STANDINGS_TTL):
                    favourite_candidates.append((key, competition_key, "standings"))
        for competition_key in favourite_competitions:
            if competition_key != self.competition_key and competition_key in COMPETITIONS:
                key = f"favourite:{competition_key}:fixtures"
                if self._is_stale(key, FIXTURES_TTL):
                    favourite_candidates.append((key, competition_key, "fixtures"))
        # Oldest first keeps one busy league from starving other favourites.
        favourite_candidates.sort(key=lambda item: (self._updated_at.get(item[0], 0), item[2] != "standings"))
        for key, competition_key, kind in favourite_candidates[:2]:
            league_id = COMPETITIONS[competition_key]["league_id"]
            request = self.api.get_standings(league_id, self.season) if kind == "standings" else self.api.get_fixtures(league_id, self.season)
            requests.append((key, request))

        if requests:
            results = await asyncio.gather(
                *(request for _, request in requests), return_exceptions=True
            )
            failures: list[str] = []

            for (key, _), result in zip(requests, results, strict=True):
                if isinstance(result, Exception):
                    failures.append(f"{key}: {result}")
                    if key in {"player_leaderboards", "latest_transfers", "top_transfers"}:
                        self._refresh_retry_after[(self.competition_key, key)] = monotonic() + (3600 if "403" in str(result) else 300)
                    _LOGGER.warning("Football Hub %s refresh failed for %s: %s", key, self.competition_key, result, exc_info=(type(result), result, result.__traceback__))
                elif key in {"club_profile", "club_squad", "club_coach"} and not result:
                    # Empty upstream responses must not replace a good squad or
                    # be considered fresh for the normal multi-day TTL.
                    self._refresh_retry_after[(self.competition_key, key)] = monotonic() + 300
                else:
                    self._refresh_retry_after.pop((self.competition_key, key), None)
                    self._store(key, result)
                    if key == "club_squad" and result and result[0].get("roster_stale"):
                        self._refresh_retry_after[(self.competition_key, key)] = monotonic() + 300
                    if key == "live_feed" and isinstance(result, list):
                        self._merge_finished_live_friendlies(result)

            # A lower-league provider can temporarily return no dataset. Keep
            # the coordinator online so the status entity retains the complete
            # country/competition catalogue and users can still change league.
            if failures and "fixtures" not in self._cache:
                self._store("fixtures", [])
            if failures and "standings" not in self._cache:
                self._store("standings", [])
            if failures and "player_leaderboards" not in self._cache:
                self._store("player_leaderboards", {})

        live_feed = self._cache.get("live_feed", []) or []
        raw_live = [
            item for item in live_feed
            if (((item or {}).get("fixture") or {}).get("status") or {}).get("short")
            in {"1H", "HT", "2H", "ET", "BT", "P", "SUSP", "INT", "LIVE"}
        ]
        def team_pair(item):
            teams = (item or {}).get("teams") or {}
            return tuple(str((teams.get(side) or {}).get("name") or "").casefold() for side in ("home", "away"))
        known_live_ids = {str((item.get("fixture") or {}).get("id")) for item in raw_live}
        known_live_pairs = {team_pair(item) for item in raw_live}
        finished_ids = {
            str((item.get("fixture") or {}).get("id")) for item in live_feed
            if (((item or {}).get("fixture") or {}).get("status") or {}).get("short")
            in {"FT", "AET", "PEN", "CANC", "PST", "ABD", "AWD", "WO"}
        }
        finished_pairs = {
            team_pair(item) for item in live_feed
            if (((item or {}).get("fixture") or {}).get("status") or {}).get("short")
            in {"FT", "AET", "PEN", "CANC", "PST", "ABD", "AWD", "WO"}
        }
        for item in [*(self._cache.get("fixtures", []) or []), *self._pre_live_matches()]:
            fixture = (item or {}).get("fixture") or {}
            fixture_id = str(fixture.get("id"))
            status = (fixture.get("status") or {}).get("short")
            pair = team_pair(item)
            if fixture_id in known_live_ids or fixture_id in finished_ids or pair in known_live_pairs or pair in finished_pairs:
                continue
            if status in {"1H", "HT", "2H", "ET", "BT", "P", "SUSP", "INT", "LIVE"}:
                raw_live.append(item)
                known_live_ids.add(fixture_id)
                known_live_pairs.add(pair)
        nuvio_events = self._cache.get("nuvio_events", []) or []
        nuvio_links = self._nuvio_watch_links(
            [*raw_live, *(self._cache.get("fixtures", []) or [])],
            nuvio_events,
        )
        raw_live = self._with_nuvio_watch_links(raw_live, nuvio_links)
        fixtures_with_nuvio = self._with_nuvio_watch_links(
            self._cache.get("fixtures", []) or [], nuvio_links
        )
        live_fixture_ids: list[int] = []
        supported_fixture_id = None
        for item in raw_live:
            if not isinstance(item, dict):
                continue
            fixture_id = (item.get("fixture") or {}).get("id")
            if fixture_id:
                live_fixture_ids.append(fixture_id)
                teams = (item.get("teams") or {}) if isinstance(item, dict) else {}
                home_name = str((teams.get("home") or {}).get("name") or "").casefold()
                away_name = str((teams.get("away") or {}).get("name") or "").casefold()
                if self.supported_team.casefold() in {home_name, away_name}:
                    supported_fixture_id = fixture_id

        selected_fixture_id = next(
            (fixture_id for fixture_id in live_fixture_ids if str(fixture_id) == self.selected_live_fixture),
            None,
        )
        selected_raw_match: dict[str, Any] | None = None
        if self.selected_live_fixture:
            for source in (raw_live, live_feed, self._cache.get("fixtures", []) or [], self._cache.get("cup_fixtures", []) or []):
                candidate = next((item for item in source if isinstance(item, dict) and str(((item.get("fixture") or {}).get("id") or "")) == self.selected_live_fixture), None)
                if candidate:
                    selected_raw_match = candidate
                    selected_fixture_id = ((candidate.get("fixture") or {}).get("id"))
                    break
        favourite_names = {
            str(item.get("team") or "").casefold()
            for item in self.favourite_clubs if item.get("team")
        }
        favourite_fixture_ids = []
        for item in raw_live:
            teams = (item.get("teams") or {}) if isinstance(item, dict) else {}
            names = {
                str((teams.get("home") or {}).get("name") or "").casefold(),
                str((teams.get("away") or {}).get("name") or "").casefold(),
            }
            fixture_id = ((item.get("fixture") or {}).get("id")) if isinstance(item, dict) else None
            if fixture_id and names & favourite_names:
                favourite_fixture_ids.append(fixture_id)
        detail_fixture_ids = []
        if selected_fixture_id:
            detail_fixture_ids.append(selected_fixture_id)
        if live_fixture_ids:
            detail_fixture_ids.append(selected_fixture_id or supported_fixture_id or live_fixture_ids[0])
            detail_fixture_ids.extend(favourite_fixture_ids)
        detail_fixture_ids = list(dict.fromkeys(detail_fixture_ids))

        # World Cup-style per-fixture live caches. This allows the frontend to
        # select any live match while the remaining games stay score-only.
        if detail_fixture_ids and monotonic() >= self._live_rate_limited_until:
            detail_requests: list[tuple[str, int, str, Awaitable[Any]]] = []
            for fixture_id in detail_fixture_ids:
                if str(fixture_id).startswith("espn:"):
                    continue
                event_key = f"live_events:{fixture_id}"
                stats_key = f"live_statistics:{fixture_id}"
                lineup_key = f"live_lineups:{fixture_id}"
                info_key = f"live_info:{fixture_id}"
                if self._is_stale(event_key, LIVE_EVENTS_TTL, randomise=False):
                    detail_requests.append((event_key, fixture_id, "events", self.api.get_fixture_events(fixture_id)))
                if self._is_stale(stats_key, LIVE_STATISTICS_TTL, randomise=False):
                    detail_requests.append((stats_key, fixture_id, "statistics", self.api.get_fixture_statistics(fixture_id)))
                if self._is_stale(lineup_key, LINEUPS_TTL, randomise=False):
                    detail_requests.append((lineup_key, fixture_id, "lineups", self.api.get_fixture_lineups(fixture_id)))
                if self._is_stale(info_key, LIVE_EVENTS_TTL, randomise=False):
                    detail_requests.append((info_key, fixture_id, "details", self.api.get_fixture_details(fixture_id)))

            if detail_requests:
                detail_results = await asyncio.gather(
                    *(request for _, _, _, request in detail_requests),
                    return_exceptions=True,
                )
                for (cache_key, fixture_id, kind, _), result in zip(
                    detail_requests, detail_results, strict=True
                ):
                    if isinstance(result, Exception):
                        if "rate limit" in str(result).lower() or "429" in str(result):
                            self._live_rate_limited_until = monotonic() + LIVE_RATE_LIMIT_BACKOFF
                        _LOGGER.warning(
                            "Football Hub live %s refresh failed for fixture %s: %s",
                            kind,
                            fixture_id,
                            result,
                        )
                    else:
                        self._store(cache_key, result)

        live_details: dict[str, dict[str, Any]] = {}
        for fixture_id in detail_fixture_ids:
            if str(fixture_id).startswith("espn:"):
                continue
            events = copy.deepcopy(self._cache.get(f"live_events:{fixture_id}", []) or [])
            announced=getattr(self,"_announced",None)
            fixture_record=next((item for item in [*raw_live,*([selected_raw_match] if selected_raw_match else [])] if str((item.get("fixture") or {}).get("id"))==str(fixture_id)),None)
            lineups = copy.deepcopy(self._cache.get(f"live_lineups:{fixture_id}", []) or (announced.get(fixture_id,fixture_record) if announced else []))
            if str(fixture_id).startswith("ls:"):
                await self.api.fill_match_photos(lineups, events)
            live_details[str(fixture_id)] = {
                **(self._cache.get(f"live_info:{fixture_id}", {}) or {}),
                "events": events,
                "statistics": self._cache.get(f"live_statistics:{fixture_id}", []),
                "lineups": lineups,
            }

        # Pre-match collection is separate from live polling and never writes its cache.
        # Only one bounded background job at a time, after live details are handled.
        if (getattr(self,"_announced",None) is not None
                and monotonic() >= max(self._announced_tick,self._live_rate_limited_until)
                and (self._announced_task is None or self._announced_task.done())):
            self._announced_tick=monotonic()+60
            scheduled=[]
            for key,data in self._cache.items():
                if key in ("fixtures","cup_fixtures") or (key.startswith("favourite:") and key.endswith(":fixtures")):
                    if isinstance(data,list):scheduled.extend(data)
            async def pre_match_cycle():
                try:await self._announced.refresh(scheduled)
                except Exception:_LOGGER.debug("Pre-match lineup collection deferred",exc_info=True)
            self._announced_task=self.entry.async_create_background_task(self.hass,pre_match_cycle(),"football_hub_announced_lineups")

        primary_fixture_id = live_fixture_ids[0] if live_fixture_ids else None

        club_profile = copy.deepcopy(self._cache.get("club_profile", []))
        if isinstance(club_profile, list) and club_profile:
            profile = club_profile[0] or {}
            if not isinstance(profile, dict):
                profile = {}
                club_profile[0] = profile
            venue = profile.get("venue")
            if not isinstance(venue, dict):
                venue = {}
                profile["venue"] = venue
            for match in self._cache.get("fixtures", []) or []:
                teams = (match or {}).get("teams", {}) or {}
                home = teams.get("home", {}) or {}
                if str(home.get("name", "")).casefold() != self.my_club.casefold():
                    continue
                fixture_venue = ((match or {}).get("fixture", {}) or {}).get("venue", {}) or {}
                if fixture_venue.get("name"):
                    venue.setdefault("name", fixture_venue.get("name"))
                if fixture_venue.get("city"):
                    venue.setdefault("city", fixture_venue.get("city"))
                break

        cup_fixtures = self._cache.get("cup_fixtures", []) or []
        cup_live = [item for item in cup_fixtures if (((item.get("fixture") or {}).get("status") or {}).get("short")) in {"1H", "HT", "2H", "ET", "BT", "P", "SUSP", "INT", "LIVE"}]
        self.cup_engine.update({
            "live": cup_live,
            "fixtures": cup_fixtures,
            "standings": self._cache.get("cup_standings", []),
            "top_scorers": self._cache.get("cup_top_scorers", []),
            "top_assists": [],
        })

        favourite_data = {}
        for favourite in self.favourite_clubs:
            team = str(favourite.get("team") or "")
            competition_key = str(favourite.get("home_competition") or favourite.get("competition") or "")
            competition = COMPETITIONS.get(competition_key, {})
            fixtures = (
                self._cache.get("fixtures", [])
                if competition_key == self.competition_key
                else self._cache.get(f"favourite:{competition_key}:fixtures", [])
            ) or []
            raw_standings = (
                self._cache.get("standings", [])
                if competition_key == self.competition_key
                else self._cache.get(f"favourite:{competition_key}:standings", [])
            ) or []
            standings = league_table(raw_standings)
            favourite_team_id, upcoming, completed = self._team_context(team, fixtures)
            standing = next(
                (row for row in standings if (
                    (favourite_team_id is not None and str(row.get("team_id")) == str(favourite_team_id))
                    or str(row.get("team") or "").casefold() == team.casefold()
                )),
                None,
            )
            favourite_team_id = favourite_team_id or (standing or {}).get("team_id")
            live_match = next((item for item in raw_live if team.casefold() in {
                str((((item or {}).get("teams") or {}).get("home") or {}).get("name") or "").casefold(),
                str((((item or {}).get("teams") or {}).get("away") or {}).get("name") or "").casefold(),
            }), None)
            fixture_id = (((live_match or {}).get("fixture") or {}).get("id"))
            favourite_data[f"{competition_key}:{team.casefold()}"] = {
                **favourite,
                "team_id": favourite_team_id,
                "competition_name": competition.get("name", competition_key),
                "next_fixture": upcoming[0] if upcoming else None,
                "fixtures": upcoming[:10],
                "last_result": completed[-1] if completed else None,
                "results": completed[-5:],
                "standing": standing,
                "live_match": live_match,
                "live_details": live_details.get(str(fixture_id), {}) if fixture_id else {},
            }

        # Apply stored portraits to cached data on every normal coordinator refresh.
        if self._photo_active_team != club_data_id:
            self._photo_active_team = club_data_id
            for record in self.api._photo_queue.values():
                if record['priority'] == 0:
                    record['priority'] = 2
        squad = copy.deepcopy(self._cache.get("club_squad", []) or [])
        coaches = copy.deepcopy(self._cache.get("club_coach", []) or [])
        for group in squad:
            await self.api._fill_photos(group.get("players", []), (group.get("team") or {}).get("name"), 0)
        await self.api._fill_photos(coaches, priority=0, role="coach")
        self._cache["club_squad"] = squad
        self._cache["club_coach"] = coaches
        # Reapply photos every coordinator cycle, including after background
        # discovery or a shared database sync, without waiting for stats TTL.
        leaderboards = copy.deepcopy(self._cache.get("player_leaderboards", {}) or {})
        cup_scorers = copy.deepcopy(self._cache.get("cup_top_scorers", []) or [])
        club_players = copy.deepcopy(self._cache.get("club_players", []) or [])
        await self.api.fill_leaderboard_photos({**leaderboards, "cup": cup_scorers, "club": club_players})
        self._cache["player_leaderboards"] = leaderboards
        self._cache["cup_top_scorers"] = cup_scorers
        self._cache["club_players"] = club_players
        if (monotonic() >= self._photo_tick or self.api.shared_refresh_due()) and (self._photo_task is None or self._photo_task.done()):
            self._photo_tick = monotonic() + 60
            candidates = {}
            for item in favourite_data.values():
                if item.get("team_id"):
                    candidates[str(item["team_id"])] = 1
            for key, rows in self._cache.items():
                if key == "standings" or (key.startswith("favourite:") and key.endswith(":standings")):
                    for row in league_table(rows or []):
                        if row.get("team_id"):
                            candidates.setdefault(str(row["team_id"]), 3)
            async def photo_cycle():
                try:
                    await self.api.process_photo_queue()
                    # Publish fresh photo attributes on the next coordinated refresh.
                    await self.async_request_refresh()
                    # Discover at most one additional squad per minute.
                    for candidate, priority in sorted(candidates.items(), key=lambda pair: pair[1]):
                        if candidate == str(club_data_id) or not candidate.startswith("ls:"):
                            continue
                        if self._photo_discovered.get(candidate, 0) > time():
                            continue
                        await self.api.get_squad(candidate, photo_priority=priority)
                        self._photo_discovered[candidate] = time() + 7 * 86400
                        break
                except Exception:
                    _LOGGER.debug("Optional photo background cycle failed", exc_info=True)
            self._photo_task = self.entry.async_create_background_task(self.hass, photo_cycle(), "football_hub_photo_queue")

        data = {
            "live": raw_live,
            "fixtures": fixtures_with_nuvio,
            "standings": self._cache.get("standings", []),
            "top_scorers": (self._cache.get("player_leaderboards", {}) or {}).get("top_scorers", []),
            "top_assists": (self._cache.get("player_leaderboards", {}) or {}).get("top_assists", []),
            "top_yellow_cards": (self._cache.get("player_leaderboards", {}) or {}).get("top_yellow_cards", []),
            "top_red_cards": (self._cache.get("player_leaderboards", {}) or {}).get("top_red_cards", []),
            "top_ratings": (self._cache.get("player_leaderboards", {}) or {}).get("top_ratings", []),
            "top_appearances": (self._cache.get("player_leaderboards", {}) or {}).get("top_appearances", []),
            "top_minutes": (self._cache.get("player_leaderboards", {}) or {}).get("top_minutes", []),
            "live_events": live_details.get(str(primary_fixture_id), {}).get("events", []),
            "live_statistics": live_details.get(str(primary_fixture_id), {}).get("statistics", []),
            "live_lineups": live_details.get(str(primary_fixture_id), {}).get("lineups", []),
            "live_details": live_details,
            "selected_match": self._with_nuvio_watch_links([selected_raw_match], nuvio_links)[0] if selected_raw_match else {},
            "my_club": self.my_club,
            "my_club_team_id": team_id,
            "favourite_clubs": self.favourite_clubs,
            "ui_preferences": self.ui_preferences,
            "favourite_clubs_data": favourite_data,
            "club_profile": club_profile,
            "club_statistics": self._cache.get("club_statistics", []),
            "club_seasons": self._cache.get("club_seasons", []),
            "club_squad": self._cache.get("club_squad", []),
            "club_coach": self._cache.get("club_coach", []),
            "club_injuries": self._cache.get("club_injuries", []),
            "club_transfers": self._cache.get("club_transfers", []),
            "club_history": self._cache.get("club_history", {}),
            "club_players": self._cache.get("club_players", []),
            "club_yellow_cards": (self._cache.get("player_leaderboards", {}) or {}).get("top_yellow_cards", []),
            "club_red_cards": (self._cache.get("player_leaderboards", {}) or {}).get("top_red_cards", []),
            "club_head_to_head": self._cache.get("club_head_to_head", []),
            "club_prediction": self._cache.get("club_prediction", []),
            "club_player_trophies": self._cache.get("club_player_trophies", []),
            "club_coach_trophies": self._cache.get("club_coach_trophies", []),
            "club_sidelined": self._cache.get("club_sidelined", []),
            "cup_key": self.cup_key,
            "cup_fixtures": self._cache.get("cup_fixtures", []),
            "cup_standings": self._cache.get("cup_standings", []),
            "cup_top_scorers": self._cache.get("cup_top_scorers", []),
            "news": self._cache.get("news", []),
            "tv_guide": self._cache.get("tv_guide", []),
            "tv_guide_country": self.competition.get("country", "England"),
            "latest_transfers": self._cache.get("latest_transfers", []),
            "top_transfers": self._cache.get("top_transfers", []),
            "competition_catalogue": self._cache.get("competition_catalogue", {}),
        }
        self.engine.update(data)
        return data




