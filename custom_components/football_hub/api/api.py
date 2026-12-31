"""Football Hub experimental LS adapter."""
from __future__ import annotations

import logging
import asyncio
import time
import json
import re
from pathlib import Path
from homeassistant.helpers.storage import Store
import unicodedata
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .fm import FMProvider, FMProviderError, FM_COUNTRY_CODES, ESPN_LEAGUES
from .ls import LSClient, LSError
from .ls_match_media import commentary, social_highlights
from ..competitions.competitions import COMPETITIONS
from .db1_profiles import DB1Profiles
from .squad_identity import ls_squad, db1_alternates, apply_db1, enrich_ls_players, apply_v2_metadata, apply_v2_photo, _https_photo, _actor_id, apply_archived_profile
from .photo_matching import (normal as photo_name, name_variant, name_queries, iso_dob, photo_url, known_lookup_hint)
from .news import CombinedNews
from .ls_mapping import competition_fixtures, standings, fixture, player_leaders
from .ls_stages import LS_STAGES, stage_payload, stage_fixtures, stage_live_mapping, stage_standings
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)
LS_COMPETITIONS = {
    # Verified against LS competition metadata; do not substitute stage IDs.
    39: (65, "England", "Premier League"),
    40: (70, "England", "Championship"),
    41: (71, "England", "League One"),
    42: (72, "England", "League Two"),
    43: (123, "England", "National League"),
    61: (68, "France", "Ligue 1"),
    78: (67, "Germany", "Bundesliga"),
    88: (64, "Netherlands", "Eredivisie"),
    94: (79, "Portugal", "Primeira Liga"),
    110: (130, "Wales", "Cymru Premier"),
    135: (77, "Italy", "Serie A"),
    140: (75, "Spain", "LaLiga"),
    144: (73, "Belgium", "Belgian Pro League"),
    179: (69, "Scotland", "Scottish Premiership"),
    180: (769, "Scotland", "Scottish Championship"),
    181: (770, "Scotland", "Scottish League One"),
    203: (32, "Turkiye", "Süper Lig"),
    357: (750, "Ireland", "Premier Division"),
    408: (291, "Northern Ireland", "Premiership"),
    2400: (88, "Greece", "Super League 1"),
    3010: (145, "USA", "MLS"),
    3015: (565, "USA", "NWSL"),
    1001: (60, "Europe", "Champions League"),
    1002: (36, "Europe", "Europa League"),
    1003: (62, "Europe", "Conference League"),
    1101: (113, "England", "FA Cup"),
    1102: (1114, "England", "EFL Cup"),
}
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
    "3016": "USL League Two",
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
        self._combined_news = CombinedNews(self.session, super().get_trending_news)
        self._ls_competitions = dict(LS_COMPETITIONS)
        self._club_lookup_cache = {}
        self._photo_session = async_get_clientsession(hass)
        self._db1_profiles = DB1Profiles(self._photo_session, Store(hass, 1, 'football_hub.db1_profiles'))
        self._photo_cache = {}
        self._photo_teams = {}
        self._photo_profiles = {}
        self._shared_players = {}
        self._shared_alternate_photos = {}
        self._upload_next = 0.0
        self._uploaded_players = set()
        self._upload_store = Store(hass, 1, 'football_hub.player_uploads')
        self._shared_next = 0.0
        self._shared_on_demand_next = 0.0
        self._shared_requested = False
        self._shared_store = Store(hass, 1, 'football_hub.shared_players')
        self._photo_hass = hass
        self._photo_store = Store(hass, 1, 'football_hub.player_photos')
        self._v2_store = Store(hass, 1, "football_hub.v22_teams")
        self._v2_team_cache = {}
        self._v2_team_lock = asyncio.Lock()
        self._v2_loaded = False
        self._ls_squad_store = Store(hass, 1, "football_hub.ls_squads")
        self._ls_squad_cache = {}
        self._ls_squad_loaded = False
        self._ls_squad_lock = asyncio.Lock()
        self._photo_loaded = False
        self._photo_queue = {}
        self._photo_worker_running = False
        self._photo_lock = asyncio.Lock()
        self._photo_next = 0.0
        self._photo_budget = 12
        self._photo_budget_reset = time.monotonic() + 60

    async def get_trending_news(self):
        """Combine both news sources without changing the news sensor contract."""
        return await self._combined_news.get()

    @staticmethod
    def _photo_normalize(value):
        return ' '.join(''.join(c for c in unicodedata.normalize('NFKD', str(value or '').casefold()) if not unicodedata.combining(c)).split())

    @staticmethod
    def _photo_country(value):
        country = FootballHubAPI._photo_normalize(value).removeprefix("the ")
        return {"czech republic": "czechia", "holland": "netherlands", "usa": "united states", "united states of america": "united states", "korea republic": "south korea", "republic of korea": "south korea", "korea, south": "south korea", "uk": "united kingdom", "great britain": "united kingdom"}.get(country, country)

    @staticmethod
    def _photo_club(value):
        parts = photo_name(value).split()
        while parts and parts[0] in {"fc", "afc", "cf", "sc"}:
            parts.pop(0)
        while parts and parts[-1] in {"fc", "afc", "cf", "sc"}:
            parts.pop()
        name = ' '.join(parts)
        return {"wolves": "wolverhampton wanderers", "wolverhampton": "wolverhampton wanderers", "brighton": "brighton hove albion", "brighton and hove albion": "brighton hove albion", "man utd": "manchester united", "man united": "manchester united", "man city": "manchester city", "newcastle": "newcastle united", "spurs": "tottenham hotspur", "tottenham": "tottenham hotspur", "west ham": "west ham united"}.get(name, name)

    def _photo_key(self, player, club=None):
        return json.dumps(['player', str(player['id'])] if player.get('id') else ['name', self._photo_normalize(player.get('name')), self._photo_normalize(player.get('nationality')), self._photo_normalize(club)], ensure_ascii=False)

    async def _load_photos(self):
        if self._photo_loaded:
            return
        async with self._photo_lock:
            if self._photo_loaded:
                return
            try:
                stored = await self._photo_store.async_load()
                if isinstance(stored, dict):
                    self._photo_cache.update({key: value for key, value in stored.get('cache', stored).items() if isinstance(value, (list, tuple)) and len(value) >= 2 and (value[1] or stored.get('retry_revision') == 11)})
                    self._photo_queue.update(stored.get('queue', {}))
                    if stored.get('retry_revision') != 11:
                        for person in self._photo_queue.values():
                            person.pop('query_offset', None)
                    if stored.get('retry_revision') == 11:
                        self._photo_teams.update(stored.get('teams', {}))
                    self._photo_profiles.update(stored.get('profiles', {}))
            except Exception as err:
                _LOGGER.debug('Photo cache load failed: %s', type(err).__name__)
            try:
                raw = await self._photo_hass.async_add_executor_job(Path(__file__).with_name('player_database.json').read_text, 'utf-8')
                shared = json.loads(raw)
                if shared.get('schema_version') == 1 and isinstance(shared.get('players'), dict):
                    self._shared_players = shared['players']
                    self._shared_alternate_photos = db1_alternates(shared)
                _LOGGER.debug('Shared player database loaded: %s records', len(self._shared_players))
            except Exception as err:
                _LOGGER.debug('Shared player database unavailable: %s', type(err).__name__)
            try:
                offline = await self._shared_store.async_load()
                if isinstance(offline, dict) and offline.get('schema_version') == 1 and isinstance(offline.get('players'), dict):
                    self._shared_players.update(offline['players'])
                    self._shared_alternate_photos.update(db1_alternates(offline))
            except Exception as err:
                _LOGGER.debug('Shared offline cache unavailable: %s', type(err).__name__)
            try:
                uploaded = await self._upload_store.async_load()
                if isinstance(uploaded, dict):
                    self._uploaded_players.update(uploaded.get('submitted', []))
            except Exception as err:
                _LOGGER.debug('Player upload cache unavailable: %s', type(err).__name__)
            self._photo_loaded = True

    def shared_refresh_due(self):
        return False


        return now >= self._shared_next or (self._shared_requested and now >= self._shared_on_demand_next)

    async def _refresh_shared_players(self):
        now = time.time()
        if now < getattr(self, '_legacy_photo_next', 0):
            return
        self._legacy_photo_next = now + 3600
        self._shared_requested = False
        self._shared_next = now + 3600
        self._shared_on_demand_next = now + 3600
        url = 'https://raw.githubusercontent.com/Adya84/ha-football-hub/main/custom_components/football_hub/api/player_database.json'
        try:
            async with self._photo_session.get(url, timeout=10) as response:
                response.raise_for_status()
                raw = await response.content.read(16 * 1024 * 1024 + 1)
                if len(raw) > 16 * 1024 * 1024 or not response.content.at_eof():
                    # Read remaining chunks within the same size limit.
                    while not response.content.at_eof() and len(raw) <= 16 * 1024 * 1024:
                        raw += await response.content.read(65536)
                    if len(raw) > 16 * 1024 * 1024:
                        raise ValueError('Shared database too large')
                data = json.loads(raw)
            if data.get('schema_version') != 1 or not isinstance(data.get('players'), dict):
                raise ValueError('Invalid shared database schema')
            records = {key: value for key, value in data['players'].items() if key.startswith('ls:') and key[3:].isdigit() and isinstance(value, dict) and isinstance(value.get('photo'), str) and value['photo'].startswith('https://') and value.get('secondary_player_id')}
            if len(records) != len(data['players']):
                raise ValueError('Invalid shared player records')
            self._shared_players = records
            self._shared_alternate_photos = db1_alternates(data)
            await self._shared_store.async_save({'schema_version': 1, 'players': records, 'alternate_photos': self._shared_alternate_photos})
            self._legacy_photo_next = now + 43200
            self._shared_next = now + 43200
            self._shared_on_demand_next = now + 300
            _LOGGER.debug('Shared player database synced: %s records', len(records))
        except Exception as err:
            _LOGGER.debug('Shared player database sync deferred: %s', type(err).__name__)

    async def _submit_player_records(self):
        """Opt-in maintainer test; never send credentials or raw cache."""
        now = time.monotonic()
        if now < self._upload_next:
            return
        self._upload_next = now + 60
        marker = Path(self._photo_hass.config.path('football_hub_enable_uploads'))
        if not await self._photo_hass.async_add_executor_job(marker.is_file):
            return
        batch = []
        for key, cached in self._photo_cache.items():
            try:
                identity = json.loads(key)
                if len(identity) != 2 or identity[0] != 'player':
                    continue
                player_id = identity[1]
                if not re.fullmatch(r'ls:[0-9]{1,12}', player_id):
                    continue
                if player_id in self._shared_players or player_id in self._uploaded_players:
                    continue
                photo = cached[1]
                profile = self._photo_profiles.get(key, {})
                secondary = str(profile.get('secondary_player_id') or '')
                if not re.fullmatch(r'[0-9]{1,12}', secondary):
                    continue
                if not isinstance(photo, str) or not re.fullmatch(r'https://r2[.]thesportsdb[.]com/images/media/player/(thumb|cutout)/[a-zA-Z0-9_-]+[.](png|jpg|jpeg|webp)', photo):
                    continue
                record = {'player_id': player_id, 'secondary_player_id': secondary, 'photo': photo}
                for field, limit in (('full_name', 150), ('nationality', 80), ('date_of_birth', 10)):
                    value = profile.get(field)
                    if isinstance(value, str) and value.strip():
                        record[field] = value.strip()[:limit]
                batch.append(record)
                if len(batch) == 20:
                    break
            except (ValueError, TypeError, IndexError):
                continue
        if not batch:
            return
        try:
            async with self._photo_session.post(
                'https://football-hub-database.graffidoodle.workers.dev/submit',
                json={'players': batch}, timeout=10, allow_redirects=False
            ) as response:
                if response.status != 200:
                    self._upload_next = now + 3600
                    _LOGGER.warning('Player submission deferred: HTTP %s', response.status)
                    return
                result = await response.json()
            if result.get('status') != 'received' or result.get('valid') != len(batch):
                raise ValueError('Unexpected submission response')
            self._uploaded_players.update(record['player_id'] for record in batch)
            await self._upload_store.async_save({'submitted': sorted(self._uploaded_players)})
            _LOGGER.info('Shared player submissions: %s accepted, %s new', len(batch), result.get('added'))
        except Exception as err:
            self._upload_next = now + 3600
            _LOGGER.warning('Player submission deferred: %s', type(err).__name__)

    def _save_photos(self):
        self._photo_store.async_delay_save(lambda: {'cache': dict(self._photo_cache), 'queue': dict(self._photo_queue), 'retry_revision': 11, 'teams': dict(self._photo_teams), 'profiles': dict(self._photo_profiles)}, 10)

    async def _fill_photos(self, players, club=None, priority=0, role="player"):
        await self._load_photos()
        await self._load_v2_cache()
        profiles=getattr(self,"_db1_profiles",None)
        if profiles is not None:
            await profiles.load_cached()
            profiles.kick(self._photo_hass.async_create_task)
            for player in players:
                profiles.apply(player,role)
        if role == "coach":
            for coach in players:
                self._restore_coach_photo(coach)
            return
        records = {}
        for entry in self._v2_team_cache.values():
            if not isinstance(entry,(tuple,list)) or len(entry)!=2:continue
            data = entry[1] or {}
            if not isinstance(data,dict):continue
            for record in data.get("players") or []:
                if not isinstance(record,dict) or str(record.get("verified")) not in ("1","True"):continue
                identity=_actor_id(record.get("ls_id"))
                if identity:records.setdefault(identity,[]).append(record)
        for player in players:
            identity = str(player.get("id") or "")
            rows=records.get(identity,[])
            # Same DB1 priority everywhere (squads, events and leaderboards).
            apply_db1(player,self._shared_players,getattr(self,"_shared_alternate_photos",{}))
            apply_v2_photo(player,rows)
            apply_v2_metadata(player,rows)

    def _restore_coach_photo(self, coach):
        """Keep confirmed manager portraits independent of the player-only feed."""
        identity = str(coach.get("id") or "")
        if not re.fullmatch(r"(?:ls:[0-9]{1,12}|sportscore:[a-zA-Z0-9_-]+)", identity):
            return
        key = json.dumps(["coach", identity], ensure_ascii=False)
        names = {photo_name(coach.get(k)) for k in ("name", "full_name")} - {""}
        def matches(record):
            return isinstance(record, dict) and bool(names & {
                photo_name(record.get(k)) for k in ("name", "full_name", "photo_full_name")
            } - {""})
        if not _https_photo(coach.get("photo")):
            coach["photo"] = None
            # Existing DB2 caches may carry the same person as a former
            # player or manager. Require both the verified LS ID and name.
            candidates = set()
            for entry in self._v2_team_cache.values():
                data = entry[1] or {}
                for record in [data.get("manager"), *(data.get("players") or [])]:
                    if (matches(record) and str(record.get("verified")) in ("1", "True")
                            and _actor_id(identity) and _actor_id(record.get("ls_id")) == identity
                            and _https_photo(record.get("photo_url"))):
                        candidates.add(record["photo_url"])
            if len(candidates) == 1:
                coach.update(photo=next(iter(candidates)), photo_source="DB2")
            # Legacy published records sometimes contain managers under player
            # IDs. Require the canonical LS ID AND corroborating name.
            old = self._shared_players.get(identity) or {}
            alternates = self._shared_alternate_photos.get(identity) or {}
            if identity.startswith("ls:"):
                apply_db1(coach, {identity: old} if matches(old) else {},
                    {identity: {source: record for source, record in alternates.items()
                                if matches(record) or (isinstance(record, dict) and not record.get("full_name") and not record.get("name") and matches(old))}})
            # Reuse only a previously confirmed role-specific cache entry.
            if not coach.get("photo"):
                cached = self._photo_cache.get(key)
                detail = self._photo_profiles.get(key)
                if cached and _https_photo(cached[1]) and matches(detail):
                    coach.update(photo=cached[1], photo_source=detail.get("photo_source", "DB2"))
        if _https_photo(coach.get("photo")) and names:
            detail = {"name": coach.get("name"), "full_name": coach.get("full_name"),
                      "photo_source": coach.get("photo_source") or "DB2"}
            if self._photo_cache.get(key, [None,None])[1] != coach["photo"] or self._photo_profiles.get(key) != detail:
                self._photo_cache[key] = [0, coach["photo"], 0]
                self._photo_profiles[key] = detail
                self._save_photos()

    async def fill_leaderboard_photos(self, leaderboards):
        """Reuse the squad portrait cache and background queue for LS rankings."""
        groups = {}
        for rows in leaderboards.values():
            for row in rows or []:
                player = row.get("player") or {}
                if not re.fullmatch(r"ls:[0-9]{1,12}", str(player.get("id") or "")):
                    # Legacy provider players already carry their own photo URL.
                    continue
                stats = (row.get("statistics") or [{}])[0] or {}
                club = (stats.get("team") or {}).get("name")
                if not isinstance(club, str) or not club.strip():
                    continue
                groups.setdefault(club, []).append(player)
        # Keep My Club and favourite squads ahead of leaderboard discovery.
        # _fill_photos keys by player ID, so duplicate rows share one queue entry.
        for club, players in groups.items():
            await self._fill_photos(players, club, priority=2)

    async def fill_match_photos(self, lineups, events):
        """Apply shared portraits to match players using verified LS actor IDs."""
        groups = {}

        def add(player, club):
            if not re.fullmatch(r"ls:[0-9]{1,12}", str(player.get("id") or "")):
                return
            if not isinstance(club, str) or not club.strip():
                return
            # The match feed sometimes exposes a relative image filename.
            if player.get("photo") and not str(player["photo"]).startswith("https://"):
                player["photo"] = None
            groups.setdefault(club, []).append(player)

        for lineup in lineups:
            club = (lineup.get("team") or {}).get("name")
            for entry in [*(lineup.get("startXI") or []), *(lineup.get("substitutes") or [])]:
                add(entry.get("player") or {}, club)
        for event in events:
            club = (event.get("team") or {}).get("name")
            for field in ("player", "assist"):
                player = event.get(field) or {}
                # Incident ID is not always an actor ID. Only use verified Aid.
                if player.get("photo_actor_id") == player.get("id"):
                    add(player, club)
        for club, players in groups.items():
            await self._fill_photos(players, club, priority=1)

    def _remember_photo_profile(self, key, candidate):
        fields = {'nationality': 'strNationality', 'full_name': 'strPlayerAlternate',
                  'date_of_birth': 'dateBorn', 'height': 'strHeight', 'weight': 'strWeight',
                  'biography': 'strDescriptionEN', 'secondary_player_id': 'idPlayer'}
        profile = {field: candidate.get(source) for field, source in fields.items() if candidate.get(source)}
        profile.setdefault('full_name', candidate.get('strPlayer'))
        self._photo_profiles[key] = profile

    async def _photo_team_roster(self, club):
        team = self._photo_club(club)
        if not team:
            return []
        stored = self._photo_teams.get(team, {})
        if stored.get('expires', 0) > time.time():
            return stored.get('players', [])
        if not self._photo_budget:
            return []
        try:
            team_id = stored.get('id')
            if not team_id:
                self._photo_budget -= 1
                async with self._photo_session.get('https://www.thesportsdb.com/api/v1/json/123/searchteams.php', params={'t': team}, timeout=5) as response:
                    if response.status == 429:
                        self._photo_next = time.monotonic() + 60
                        return []
                    if response.status != 200:
                        raise ValueError('Team lookup failed')
                    data = await response.json()
                teams = [t for t in (data.get('teams') or []) if t.get('strSport') == 'Soccer' and self._photo_club(t.get('strTeam')) == team and t.get('idTeam')]
                _LOGGER.debug('Photo team search: club=%s exact_matches=%s', club, len(teams))
                if len(teams) != 1:
                    raise ValueError('Team not uniquely matched')
                team_id = teams[0]['idTeam']
                self._photo_teams[team] = {'id': team_id}
            if not self._photo_budget:
                return []
            self._photo_budget -= 1
            async with self._photo_session.get('https://www.thesportsdb.com/api/v1/json/123/lookup_all_players.php', params={'id': team_id}, timeout=5) as response:
                if response.status == 429:
                    self._photo_next = time.monotonic() + 60
                    return []
                if response.status != 200:
                    raise ValueError('Roster lookup failed')
                data = await response.json()
            players = [p for p in (data.get('player') or []) if p.get('strSport') == 'Soccer' and str(p.get('idTeam')) == str(team_id)]
            _LOGGER.debug('Photo roster: club=%s id=%s returned=%s verified=%s names=%s', club, team_id, len(data.get('player') or []), len(players), [(p.get('strPlayer'), p.get('strPlayerAlternate'), p.get('strNumber')) for p in players])
            self._photo_teams[team] = {'id': team_id, 'players': players, 'expires': time.time() + (7 * 86400 if players else 3600)}
            self._save_photos()
            return players
        except Exception as err:
            self._photo_teams[team] = {'id': self._photo_teams.get(team, {}).get('id'), 'expires': time.time() + 3600}
            self._save_photos()
            _LOGGER.debug('Optional team roster lookup failed: %s', str(err))
            return []

    def _photo_candidate(self, person, candidate, *, allow_variant=True):
        """Verify identity, not merely the provider's search relevance score."""
        if not re.fullmatch(r"[0-9]{1,12}", str(candidate.get('idPlayer') or '')):
            return False
        if photo_name(candidate.get('strSport')) != 'soccer' or photo_name(candidate.get('strStatus')) == 'retired':
            return False
        team = self._photo_club(person.get('club'))
        if not team or self._photo_club(candidate.get('strTeam')) != team:
            return False
        nation = self._photo_country(person.get('nationality'))
        other = self._photo_country(candidate.get('strNationality'))
        dob = iso_dob(person.get('dob'))
        other_dob = iso_dob(candidate.get('dateBorn'))
        if dob and other_dob and dob != other_dob:
            return False
        same_dob = bool(dob and dob == other_dob)
        same_country = bool(nation and nation == other)
        home = {'england', 'wales', 'scotland', 'northern ireland'}
        british = ((nation == 'united kingdom' and other in home) or (other == 'united kingdom' and nation in home))
        left = {photo_name(person.get(k)) for k in ('name', 'full_name')} - {''}
        right = {photo_name(candidate.get(k)) for k in ('strPlayer', 'strPlayerAlternate')} - {''}
        exact = left & right
        if exact:
            if nation and not (same_country or british or same_dob):
                return False
            # An exact full name in the confirmed club can fill sparse rows;
            # single-token names additionally need a country or matching DOB.
            return any(' ' in n for n in exact) or same_country or same_dob
        if not allow_variant or not (same_country or same_dob):
            return False
        if any(name_variant(a, b) for a in left for b in right):
            return True
        # Mononym / nickname: corroborate against the squad shirt number.
        shirt = str(person.get('number') or '').strip()
        other_shirt = str(candidate.get('strNumber') or '').strip()
        if not (same_dob or (shirt.isdigit() and other_shirt.isdigit() and int(shirt) > 0 and int(shirt) == int(other_shirt))):
            return False
        return any(' ' not in a and len(a) >= 4 and a in (b.split()[0], b.split()[-1]) for a in left for b in right)

    def _photo_unique(self, person, candidates):
        matches = {str(p['idPlayer']): p for p in candidates if self._photo_candidate(person, p)}
        return next(iter(matches.values())) if len(matches) == 1 else None

    async def _photo_lookup_detail(self, sid):
        if not self._photo_budget:
            return None, True
        self._photo_budget -= 1
        async with self._photo_session.get('https://www.thesportsdb.com/api/v1/json/123/lookupplayer.php', params={'id': sid}, timeout=5) as response:
            if response.status == 429:
                self._photo_next = time.monotonic() + 60
                return None, True
            if response.status != 200:
                return None, False
            data = await response.json()
        matches = [p for p in (data.get('players') or data.get('player') or []) if isinstance(p, dict) and str(p.get('idPlayer')) == str(sid)]
        return (matches[0] if len(matches) == 1 else None), False

    async def process_photo_queue(self):
        return


        if self._photo_worker_running:
            return
        self._photo_worker_running = True
        try:
            await self._refresh_shared_players()
            await self._submit_player_records()
            now = time.monotonic()
            if now >= self._photo_budget_reset:
                self._photo_budget = 12
                self._photo_budget_reset = now + 60
            if now < self._photo_next:
                return
            attempted = found = 0
            for key, person in sorted(list(self._photo_queue.items()), key=lambda pair: (pair[1]['priority'], bool((self._photo_cache.get(pair[0]) or (0, None))[1]), bool(self._photo_cache.get(pair[0])))):
                if not self._photo_budget:
                    break
                cached = self._photo_cache.get(key)
                identity = json.loads(key)
                shared = self._shared_players.get(identity[1]) if identity[0] == 'player' else None
                if isinstance(shared, dict) and shared.get('photo') and shared.get('secondary_player_id'):
                    if not cached or not cached[1]:
                        self._photo_cache[key] = [0, shared['photo'], 0]
                    self._photo_profiles[key] = {**{k: v for k, v in shared.items() if k in ('nationality', 'full_name', 'date_of_birth', 'height', 'weight', 'secondary_player_id')}, **self._photo_profiles.get(key, {})}
                    self._photo_queue.pop(key, None)
                    self._save_photos()
                    continue
                if cached and ((cached[1] and key in self._photo_profiles) or (not cached[1] and cached[0] > time.time())):
                    if cached[1]:
                        self._photo_queue.pop(key, None)
                    continue
                photo = None
                name = person['name']
                nationality = self._photo_country(person.get('nationality'))
                team = self._photo_club(person.get('club'))
                queries = name_queries(name, person.get('full_name'))
                offset = int(person.get('query_offset', 0)) % max(1, len(queries))
                queries = queries[offset:] + queries[:offset]
                roster = await self._photo_team_roster(person.get('club'))
                if time.monotonic() < self._photo_next:
                    break
                candidate = self._photo_unique(person, roster)
                photo = photo_url(candidate) if candidate else None
                if photo:
                    self._remember_photo_profile(key, candidate)
                deferred = False
                no_image = bool(candidate and not photo)
                completed = 0
                looked = set()
                hint = known_lookup_hint(name, team, nationality)
                if not photo and hint:
                    try:
                        detail, deferred = await self._photo_lookup_detail(hint)
                        looked.add(hint)
                        if detail and self._photo_candidate(person, detail):
                            photo = photo_url(detail)
                            if photo:
                                self._remember_photo_profile(key, detail)
                    except Exception as err:
                        _LOGGER.debug('Optional photo hint lookup failed: %s', type(err).__name__)
                for query in ([] if photo or deferred else queries):
                    if not self._photo_budget:
                        deferred = True
                        break
                    self._photo_budget -= 1
                    attempted += 1
                    try:
                        async with self._photo_session.get('https://www.thesportsdb.com/api/v1/json/123/searchplayers.php', params={'p': query}, timeout=5) as response:
                            if response.status == 429:
                                self._photo_next = time.monotonic() + 60
                                deferred = True
                                break
                            if response.status != 200:
                                raise ValueError(f'Photo HTTP {response.status}')
                            data = await response.json()
                        candidates = [p for p in (data.get('player') or data.get('players') or []) if isinstance(p, dict) and photo_name(p.get('strSport')) == 'soccer']
                        candidate = self._photo_unique(person, candidates)
                        if not candidate or not photo_url(candidate):
                            # Search results omit strPlayerAlternate. Hydrate one
                            # plausible same-club, same-country candidate by ID.
                            plausible = {str(p['idPlayer']): p for p in candidates if re.fullmatch(r'[0-9]{1,12}', str(p.get('idPlayer') or '')) and team and nationality and self._photo_club(p.get('strTeam')) == team and self._photo_country(p.get('strNationality')) == nationality and photo_name(p.get('strStatus')) != 'retired'}
                            if len(plausible) == 1:
                                sid = next(iter(plausible))
                                if sid not in looked:
                                    detail, deferred = await self._photo_lookup_detail(sid)
                                    if deferred:
                                        break
                                    looked.add(sid)
                                    if detail and self._photo_candidate(person, detail):
                                        candidate = detail
                        if candidate:
                            photo = photo_url(candidate)
                            no_image = no_image or not photo
                        if photo:
                            self._remember_photo_profile(key, candidate)
                            break
                    except Exception as err:
                        _LOGGER.debug('Optional photo lookup unavailable: %s', type(err).__name__)
                    completed += 1
                if deferred:
                    person['query_offset'] = (offset + completed) % max(1, len(queries))
                    self._photo_cache[key] = (time.time() + 90, None, 0) if not (cached and cached[1]) else cached
                    self._save_photos()
                    break
                person.pop('query_offset', None)
                if no_image and not photo:
                    _LOGGER.debug('Player identity found without image: %s', person['name'])
                failures = 0 if photo else ((cached[2] if cached and len(cached) > 2 else 0) % 3) + 1
                if not photo and cached and cached[1]:
                    self._photo_queue.pop(key, None)
                    self._photo_profiles.setdefault(key, {})
                    self._save_photos()
                    continue
                self._photo_cache[key] = (time.time() + (30 * 86400 if photo else 86400 if no_image else 3600 if failures == 3 else 60), photo, failures)
                if photo:
                    found += 1
                    self._photo_queue.pop(key, None)
                self._save_photos()
            _LOGGER.debug('Photo batch: attempted=%s found=%s pending=%s', attempted, found, len(self._photo_queue))
        finally:
            self._photo_worker_running = False

    async def find_team_id(self, name: str, league_id: int):
        """Resolve club identity independently of the fixture/table provider."""
        country = next((entry["country"] for entry in COMPETITIONS.values()
                        if str(entry["league_id"]) == str(league_id)), None)
        if not country or country == "Europe":
            return None
        aliases = {"united states": "usa", "united states of america": "usa",
                   "türkiye": "turkey", "turkiye": "turkey",
                   "republic of ireland": "ireland"}
        def canonical_country(value):
            value = str(value or "").strip().casefold()
            return aliases.get(value, value)
        name_key = name.strip().casefold()
        country = canonical_country(country)
        key = (str(league_id), name_key)
        cached = self._club_lookup_cache.get(key)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        try:
            payload = await self.ls.search_teams(name)
        except LSError:
            self._club_lookup_cache[key] = (time.monotonic() + 300, None)
            return None
        matches = {str(team["ID"]) for team in payload.get("Teams", [])
                   if str(team.get("Nm") or "").strip().casefold() == name_key
                   and canonical_country(team.get("CoNm")) == country
                   and team.get("national") is not True and team.get("ID")}
        result = f"ls:{next(iter(matches))}" if len(matches) == 1 else None
        self._club_lookup_cache[key] = (time.monotonic() + (86400 if result else 300), result)
        return result

    async def _v2_sportscore_squad(self, team_name):
        """Fetch a whole squad only for an unambiguous exact club search."""
        if not team_name:
            return None
        if not hasattr(self, "_v2_provider_cache"):
            self._v2_provider_cache = {}
        if not hasattr(self, "_v2_provider_lock"):
            self._v2_provider_lock = asyncio.Lock()
            self._v2_provider_next = 0
        async with self._v2_provider_lock:
            cached = self._v2_provider_cache.get(team_name)
            if cached and cached[0] > time.monotonic():
                return cached[1]
            async def request(endpoint, params):
                await asyncio.sleep(max(0, self._v2_provider_next - time.monotonic()))
                self._v2_provider_next = time.monotonic() + 6
                async with self._photo_session.get(
                    "https://sportscore.com/api/v1/" + endpoint + "/",
                    params=params, timeout=15,
                ) as response:
                    if response.status == 429:
                        self._v2_provider_next = time.monotonic() + 180
                    if response.status != 200:
                        return None
                    return await response.json()
            def normal(value):
                return "".join(c for c in unicodedata.normalize("NFKD", str(value)).casefold() if c.isalnum())
            try:
                result = await request("search", {"sport": "football", "q": team_name, "limit": 20})
                if isinstance(result, dict):
                    result = result.get("teams") or result.get("results") or result.get("data") or []
                if not isinstance(result, list):
                    return None
                matches = [r for r in result if isinstance(r, dict) and r.get("slug") and normal(r.get("name", "")) == normal(team_name)]
                if len(matches) != 1:
                    return None
                slug = matches[0]["slug"]
                data = await request("team", {"sport": "football", "slug": slug, "limit": 5})
                if not isinstance(data, dict) or not isinstance(data.get("squad"), list):
                    return None
                self._v2_provider_cache[team_name] = (time.monotonic() + 43200, data)
                return data
            except Exception as exc:
                _LOGGER.debug("SportScore squad lookup failed: %s", exc)
                return None

    async def _v2_submit_team(self, team_id, name):
        """Request independent server verification under a shared team lease."""
        raw_id = str(team_id).removeprefix("ls:")
        if not raw_id.isdigit() or not name:
            return
        if not hasattr(self, "_v2_submit_next"):
            self._v2_submit_next = {}
        if self._v2_submit_next.get(raw_id, 0) > time.monotonic():
            return
        self._v2_submit_next[raw_id] = time.monotonic() + 60
        base = "https://football-hub-v2.graffidoodle.workers.dev"
        team = {"ls_id": raw_id, "name": name}
        lease = None
        submitted = False
        def defer(result,default):
            try: delay=max(60,min(86400,int(result.get("retry_after",default))))
            except (AttributeError,TypeError,ValueError,OverflowError): delay=default
            self._v2_submit_next[raw_id]=time.monotonic()+delay
        try:
            async with self._photo_session.post(base + "/lock", json={"team": team}, timeout=10) as response:
                lease = await response.json()
                if response.status != 200:
                    defer(lease,1800)
                    return
            if not isinstance(lease,dict) or not lease.get("acquired") or not lease.get("lock_token"):
                defer(lease,1800)
                return
            submitted=True
            async with self._photo_session.post(base + "/submit", json={"team": team, "lock_token": lease["lock_token"]}, timeout=120) as response:
                result = await response.json()
                if response.status == 200 and isinstance(result, dict):
                    self._v2_team_cache.pop(raw_id, None)
                    defer(result,86400 if result.get("complete") else 1800)
                else:
                    defer(result,1800)
        except Exception as exc:
            defer({},1800)
            _LOGGER.debug("Shared team verification failed: %s", exc)
        finally:
            # Once a submit has been dispatched the server owns the lease.
            # Never unlock a still-processing request after a client timeout.
            if not submitted and isinstance(lease,dict) and lease.get("lock_token"):
                try:
                    async with self._photo_session.post(base + "/unlock", json={"team_id": lease.get("team_id"), "lock_token": lease["lock_token"]}, timeout=10):
                        pass
                except Exception:
                    pass

    async def _load_v2_cache(self):
        """Make verified DB2 data available even before a club lookup."""
        if self._v2_loaded:return
        async with self._v2_team_lock:
            if self._v2_loaded:return
            try:
                data=await self._v2_store.async_load()
                self._v2_team_cache=data if isinstance(data,dict) else {}
            except Exception:
                self._v2_team_cache={}
            self._v2_loaded=True

    async def _v2_team(self, team_id):
        """Read verified team records; failures must not break the LS fallback."""
        raw_id = str(team_id).removeprefix("ls:")
        if not raw_id.isdigit():
            return None
        await self._load_v2_cache()
        async with self._v2_team_lock:
            cached = self._v2_team_cache.get(raw_id)
            if cached and cached[0] > time.time():
                return cached[1]
            try:
                async with self._photo_session.get(
                    "https://football-hub-v2.graffidoodle.workers.dev/team",
                    params={"ls_id": raw_id}, timeout=8,
                ) as response:
                    if response.status not in (200,404):
                        raise ValueError("Shared team HTTP "+str(response.status))
                    data = await response.json() if response.status == 200 else None
                if data is None and cached and isinstance(cached[1],dict):
                    # A temporary empty response must not discard verified portraits.
                    raise ValueError("Shared team temporarily unavailable")
                if data is not None and (not isinstance(data,dict) or data.get("source")!="sportscore"
                        or not isinstance(data.get("team"),dict) or _actor_id(data["team"].get("ls_id"))!=_actor_id(team_id)
                        or not isinstance(data.get("players"),list)):
                    raise ValueError("Unconfirmed shared team identity")
                complete=bool(data and not data.get("refresh_required",True))
                ttl=43200 if complete else 60
                if data and data.get("retry_after"):
                    try:ttl=max(60,min(ttl,int(data["retry_after"])))
                    except (TypeError,ValueError,OverflowError):pass
                self._v2_team_cache[raw_id]=(time.time()+ttl,data)
                if complete:
                    self._v2_store.async_delay_save(lambda: {k: v for k, v in self._v2_team_cache.items() if v[1] and not v[1].get("refresh_required", True)}, 5)
                return data
            except Exception as exc:
                _LOGGER.debug("Shared team database unavailable: %s", exc)
                stale=cached[1] if cached and isinstance(cached[1],dict) else None
                if stale:
                    stale={**stale,"refresh_required":False,"db2_stale":True}
                self._v2_team_cache[raw_id]=(time.time()+60,stale)
                return stale

    @staticmethod
    def _v2_profile(record):
        return {"id": "ls:" + str(record["ls_id"]).removeprefix("ls:") if record.get("ls_id") else None,
                "name": record["name"], "number": record.get("shirt_number"),
                "position": record.get("position"), "nationality": record.get("nationality"),
                "photo": record.get("photo_url"), "height": record.get("height_cm"),
                "date_of_birth": record.get("date_of_birth")}

    async def _ls_roster_snapshot(self, team_id):
        """Prefer the live LS squad. Persist only confirmed LS membership."""
        key = str(team_id).removeprefix("ls:")
        async with self._ls_squad_lock:
            if not self._ls_squad_loaded:
                try:
                    data = await self._ls_squad_store.async_load()
                    if isinstance(data, dict):
                        self._ls_squad_cache = data
                except Exception as exc:
                    _LOGGER.debug("LS squad cache unavailable: %s", exc)
                self._ls_squad_loaded = True
        try:
            raw = await self.ls.squad(key)
            snapshot = ls_squad(raw, team_id)
            if snapshot is None:
                raise LSError("LS squad empty or team identity not confirmed")
            # The stored snapshot contains LS players only, never DB photos.
            now = time.time()
            async with self._ls_squad_lock:
                previous = self._ls_squad_cache.get(key)
                if not previous or previous.get("squad") != snapshot or now - previous.get("updated_at", 0) >= 3600:
                    self._ls_squad_cache[key] = {"squad": snapshot, "updated_at": now}
                    self._ls_squad_store.async_delay_save(lambda: dict(self._ls_squad_cache), 5)
            return snapshot
        except LSError as exc:
            cached = self._ls_squad_cache.get(key) or {}
            squad = cached.get("squad")
            if (isinstance(squad, dict) and squad.get("roster_source") == "LS"
                    and str((squad.get("team") or {}).get("id")) == str(team_id)
                    and isinstance(squad.get("players"), list) and squad["players"]
                    and all(isinstance(p, dict) and (not p.get("id") or re.fullmatch(r"ls:[0-9]{1,12}", str(p["id"]))) for p in squad["players"])):
                _LOGGER.warning("LS squad unavailable for %s; using last confirmed LS roster: %s", team_id, exc)
                return {**squad, "roster_stale": True, "roster_updated_at": cached.get("updated_at")}
            _LOGGER.warning("LS squad unavailable for %s; no confirmed LS roster: %s", team_id, exc)
            return None

    async def get_squad(self, team_id, photo_priority=0):
        if not str(team_id).startswith("ls:"):
            return await super().get_squad(team_id)
        # Resolve membership FIRST. DB2 must never replace, truncate or append
        # to the LS roster, even if LS is temporarily unavailable.
        snapshot = await self._ls_roster_snapshot(team_id)
        if not snapshot:
            return []
        players = [dict(p) for p in snapshot["players"]]
        await self._load_photos()
        await self._refresh_shared_players()
        shared = await self._v2_team(team_id) or {}
        if not snapshot.get("roster_stale") and (
            not shared or shared.get("refresh_required")
        ):
            # Do not wait for remote bulk discovery to finish before returning
            # the LS squad. Its lease and existing cooldown govern retries.
            raw_id = str(team_id).removeprefix("ls:")
            if not hasattr(self, "_v2_pending_squads"):
                self._v2_pending_squads = set()
            if raw_id not in self._v2_pending_squads:
                self._v2_pending_squads.add(raw_id)
                async def refresh():
                    try:
                        await self._v2_submit_team(team_id, snapshot["team"]["name"])
                    finally:
                        self._v2_pending_squads.discard(raw_id)
                self._photo_hass.async_create_task(refresh())
        profiles=getattr(self,"_db1_profiles",None)
        if profiles is not None:
            await profiles.load_cached()
            profiles.kick(self._photo_hass.async_create_task)
            for player in players:profiles.apply(player)
        enrich_ls_players(players, shared, team_id, self._shared_players, self._shared_alternate_photos)
        # Players who moved clubs may already have a verified DB2 identity in
        # another cached squad. Only exact LS IDs may fill these gaps.
        await self._fill_photos(players)
        for player in players:apply_archived_profile(player)
        return [{**snapshot, "players": players}]

    async def _ls_competition(self, league_id):
        league_id = int(league_id)
        # Cymru North/South fixtures and tables remain with All Wales Sport.
        if league_id in (111, 112):
            return None
        if league_id in self._ls_competitions:
            return self._ls_competitions[league_id]
        countries = {"ENG":"England","SCO":"Scotland","WAL":"Wales","NIR":"Northern Ireland","IRL":"Ireland","USA":"USA","ESP":"Spain","GER":"Germany","ITA":"Italy","FRA":"France","NED":"Netherlands","POR":"Portugal","BEL":"Belgium","TUR":"Turkey","GRE":"Greece"}
        expected_country = countries.get(FM_COUNTRY_CODES.get(league_id))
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
                if cid and self._norm(title) == self._norm(name) and (not expected_country or self._norm(country) == self._norm(expected_country)):
                    candidates[str(cid)] = (int(cid), country, name)
            if len(candidates) == 1:
                result = next(iter(candidates.values()))
                self._ls_competitions[league_id] = result
                return result
            _LOGGER.warning("LS competition unresolved: %s", name)
        except (LSError, ValueError, TypeError) as exc:
            _LOGGER.warning("LS competition discovery failed: %s", exc)
        return None

    async def _ls_stage_payload(self, league_id, *, playoffs=False):
        """Use the confirmed stage route; never send Sid to a competition endpoint."""
        country, name, stages = LS_STAGES[int(league_id)]
        payloads = []
        for index, (slug, sid) in enumerate(stages if playoffs else stages[:1]):
            try:
                raw = await self.ls.stage(country, slug)
                payloads.append(stage_payload(raw, country, slug, sid))
            except (LSError, ValueError) as exc:
                if index == 0:
                    raise LSError(f"LS stage unavailable for {name}: {exc}") from exc
                _LOGGER.warning("LS optional stage unavailable for %s: %s", name, exc)
        return {"Stages": [stage for payload in payloads for stage in payload["Stages"]]}

    async def get_fixtures(self, league_id, season):
        if int(league_id) in LS_STAGES:
            return stage_fixtures(await self._ls_stage_payload(league_id, playoffs=True), int(league_id), season)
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
        if int(league_id) in LS_STAGES:
            return stage_standings(await self._ls_stage_payload(league_id), int(league_id), season)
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

    async def get_player_leaderboards(self, league_id, season):
        if int(league_id) in LS_STAGES:
            # No confirmed competition-level stats ID for these stage-only leagues.
            return {key: [] for key in ("top_scorers", "top_assists", "top_yellow_cards",
                                       "top_red_cards", "top_ratings", "top_appearances", "top_minutes")}
        competition = await self._ls_competition(league_id)
        if not competition:
            if LS_NAMES.get(str(league_id)):
                raise LSError(f"LS leaderboard competition unresolved: {league_id}")
            return await super().get_player_leaderboards(league_id, season)
        groups = {"top_scorers": "goals", "top_assists": "assist",
                  "top_yellow_cards": "yellow_cards", "top_red_cards": "red_cards"}
        responses = await asyncio.gather(
            *(self.ls.player_leaders(competition[0], group) for group in groups.values()),
            return_exceptions=True,
        )
        failures = [f"{group}: {response}" for group, response in zip(groups.values(), responses, strict=True)
                    if isinstance(response, Exception)]
        if failures:
            raise LSError(f"LS leaderboard refresh failed for {league_id}: " + "; ".join(failures))
        leaders = {key: player_leaders(response, group) if isinstance(response, dict) else []
                   for (key, group), response in zip(groups.items(), responses, strict=True)}
        leaders.update({"top_ratings": [], "top_appearances": [], "top_minutes": []})
        return leaders

    async def get_live_feed(self, league_id, season):
        """Return LS daily matches for resolved competitions."""
        try:
            competition = None if int(league_id) in LS_STAGES else await self._ls_competition(league_id)
            payload = await self.ls.daily_matches(dt_util.now().date())
            reverse = {str(value[0]): (key, value) for key, value in self._ls_competitions.items()}
            rows = {}
            for section in payload.get("Sctns", []):
                for stage in [section.get("Ts", {})]:
                    match = stage_live_mapping(stage) or reverse.get(str(stage.get("CompId")))
                    if not match:
                        continue
                    key, (_, country, name) = match
                    for event in stage.get("Evs", []):
                        row = fixture(event, key, name, country)
                        if row:
                            row["league"]["country_code"] = FM_COUNTRY_CODES.get(key, "")
                            rows[row["fixture"]["id"]] = row
            if rows or ((competition or int(league_id) in LS_STAGES) and isinstance(payload.get("Sctns"), list)):
                return list(rows.values())
        except LSError as exc:
            _LOGGER.warning("LS daily feed unavailable: %s", exc)
        # Bypass the rejected legacy provider for live scores.
        today = dt_util.now()
        matches = {}
        errors = []
        successful = False
        requests = [self._espn_uk_scores(today)]
        if int(league_id) in ESPN_LEAGUES:
            requests.append(self._espn_league_scores(int(league_id), today))
        for response in await asyncio.gather(*requests, return_exceptions=True):
            if isinstance(response, Exception):
                errors.append(str(response))
                continue
            successful = True
            for item in response:
                matches[str(item["fixture"]["id"])] = item
        if not successful:
            raise LSError("Live score fallback failed: " + "; ".join(errors))
        if errors:
            _LOGGER.debug("Partial ESPN live score fallback: %s", "; ".join(errors))
        return list(matches.values())

    async def get_live(self, league_id, season):
        return [row for row in await self.get_live_feed(league_id, season)
                if row["fixture"]["status"]["short"] in {"LIVE", "1H", "HT", "2H", "ET", "BT", "P"}]

    async def _ls_match(self, fixture_id, section):
        try:
            event_id = str(fixture_id).split(":", 1)[1]
            if section == "highlights":
                return await self.ls.highlights(event_id)
            if section == "commentary":
                return await self.ls.commentary(event_id)
            if section == "social_highlights":
                return await self.ls.social_highlights(event_id)
            return await self.ls.match(event_id, section)
        except LSError as exc:
            _LOGGER.debug("LS match section %s unavailable: %s", section, exc)
            return {}

    async def get_fixture_events(self, fixture_id):
        if not str(fixture_id).startswith("ls:"):
            return await super().get_fixture_events(fixture_id)
        from .ls_mapping import _team
        board = await self._ls_match(fixture_id, "scoreboard")
        payload = await self._ls_match(fixture_id, "incidents")
        event_id=str(fixture_id).removeprefix("ls:")
        if any(doc.get("Eid") is not None and str(doc["Eid"])!=event_id for doc in (board,payload)):return []
        output = []
        def player(item):
            return {"id": "ls:" + str(item.get("Aid") or item["ID"]) if item.get("Aid") or item.get("ID") else None,
                    "photo_actor_id": "ls:" + str(item["Aid"]) if item.get("Aid") else None,
                    "name": item.get("Snm") or " ".join(filter(None, [item.get("Fn"), item.get("Ln")])) or item.get("Pn") or None}
        for period in payload.get("Incs", {}).values():
            for group in period:
                items = group.get("Incs") or [group]
                assist = next((p for p in items if p.get("IT") == 63), {})
                for item in items:
                    code = item.get("IT")
                    if code not in (36, 43, 62) or (code == 62 and item.get("IR") != "no_goal"):
                        continue
                    team = (board.get("T" + str(item.get("Nm"))) or [{}])[0]
                    output.append({"time": {"elapsed": item.get("Min"), "extra": item.get("MinEx")},
                                   "team": _team(team) if team.get("ID") else {},
                                   "player": player(item), "assist": player(assist) if code == 36 else {},
                                   "type": "Goal" if code == 36 else "Var" if code == 62 else "Card",
                                   "detail": "Normal Goal" if code == 36 else "Goal cancelled" if code == 62 else "Yellow Card"})
        return output

    async def get_fixture_details(self, fixture_id):
        if not str(fixture_id).startswith("ls:"):
            return await super().get_fixture_details(fixture_id)
        board = await self._ls_match(fixture_id, "scoreboard")
        info = await self._ls_match(fixture_id, "info")
        row = fixture(board, 0, "", "")
        status = row["fixture"]["status"] if row else {}
        highlights = []
        text_details = {}
        if status.get("short") in {"LIVE", "1H", "HT", "2H", "ET", "BT", "P", "SUSP", "INT", "FT", "AET", "PEN"}:
            comments, posts = await asyncio.gather(
                self._ls_match(fixture_id, "commentary"),
                self._ls_match(fixture_id, "social_highlights"),
            )
            text_details = commentary(comments, str(fixture_id).split(":", 1)[1])
            highlights.extend(social_highlights(posts))
        if status.get("short") in {"FT", "AET", "PEN"}:
            media = await self._ls_match(fixture_id, "highlights")
            for section in media.get("sections", []):
                for item in (section.get("videoPlaylist") or {}).get("items", []):
                    video_id = str(item.get("streamId") or "")
                    if item.get("type") == "Y" and len(video_id) == 11 and all(c.isalnum() or c in "-_" for c in video_id):
                        highlights.append({"title": item.get("name") or "Match highlights",
                                           "url": f"https://www.youtube.com/watch?v={video_id}"})
        return {"elapsed": status.get("elapsed"), "status_short": status.get("short"),
                "status": status.get("long"), "referee": (info.get("Refs") or [{}])[0].get("Nm"),
                "stadium": info.get("Vnm"), "city": info.get("Vcy"), "capacity": info.get("Vsp"),
                "highlights": highlights, **text_details}

    async def get_fixture_statistics(self, fixture_id):
        if not str(fixture_id).startswith("ls:"):
            return await super().get_fixture_statistics(fixture_id)
        from .ls_mapping import _team
        board = await self._ls_match(fixture_id, "scoreboard")
        payload = await self._ls_match(fixture_id, "statistics")
        event_id=str(fixture_id).removeprefix("ls:")
        if any(doc.get("Eid") is not None and str(doc["Eid"])!=event_id for doc in (board,payload)):return []
        names = {"Fls": "Fouls", "Ofs": "Offsides", "Ycs": "Yellow Cards", "Rcs": "Red Cards",
                 "Shon": "Shots on Target", "Shof": "Shots off Target", "Shbl": "Blocked Shots",
                 "Pss": "Ball Possession", "Cos": "Corner Kicks", "Xg": "Expected Goals"}
        output = []
        for raw in payload.get("Stat", []):
            team = (board.get("T" + str(raw.get("Tnb"))) or [{}])[0]
            if team.get("ID"):
                output.append({"team": _team(team), "statistics": [
                    {"type": label, "value": str(raw[key]) + "%" if key == "Pss" else raw[key], "group": None}
                    for key, label in names.items() if key in raw]})
        return output

    async def get_fixture_lineups(self, fixture_id):
        if not str(fixture_id).startswith("ls:"):
            return await super().get_fixture_lineups(fixture_id)
        from .ls_mapping import _team
        board = await self._ls_match(fixture_id, "scoreboard")
        payload = await self._ls_match(fixture_id, "lineups")
        event_id=str(fixture_id).removeprefix("ls:")
        if any(doc.get("Eid") is not None and str(doc["Eid"])!=event_id for doc in (board,payload)):return []
        output = []
        for raw in payload.get("Lu", []):
            team = (board.get("T" + str(raw.get("Tnb"))) or [{}])[0]
            if not team.get("ID"):
                continue
            starters, subs = [], []
            for p in raw.get("Ps", []):
                pos = str(p.get("Pos") or "")
                if pos not in ("1","2","3","4","5"):
                    continue
                entry = {"player": {"id": "ls:" + str(p["Aid"]) if p.get("Aid") else None,
                                    "name": p.get("Snm") or " ".join(filter(None, [p.get("Fn"), p.get("Ln")])),
                                    "number": p.get("Snu"), "pos": p.get("Pon"), "grid": p.get("Fp"),
                                    "photo": p.get("imageUrl"), "rating": None}}
                (subs if pos == "5" else starters).append(entry)
            output.append({"team": _team(team), "formation": "-".join(map(str, raw.get("Fo") or [])),
                           "startXI": starters, "substitutes": subs})
        return output

    async def get_teams(self, league_id, season):
        if int(league_id) in LS_STAGES:
            payload = await self._ls_stage_payload(league_id)
            found = {}
            tables = stage_standings(payload, int(league_id), season)
            for result in tables:
                for group in result["league"]["standings"]:
                    for row in group:
                        team = row["team"]
                        found[team["id"]] = {"team": team, "venue": {}}
            for row in stage_fixtures(payload, int(league_id), season):
                for team in row["teams"].values():
                    found.setdefault(team["id"], {"team": team, "venue": {}})
            self._team_names.update({key: item["team"]["name"] for key, item in found.items()})
            return sorted(found.values(), key=lambda item: item["team"]["name"].casefold())
        competition = await self._ls_competition(league_id)
        if competition:
            try:
                cid, country, name = competition
                rows = standings(await self.ls.standings(cid))
                found = {}
                for result in rows:
                    for group in result["league"]["standings"]:
                        for row in group:
                            team = row["team"]
                            found[team["id"]] = {"team": team, "venue": {}}
                if not found:
                    for row in competition_fixtures(await self.ls.fixtures(cid), int(league_id), country):
                        for team in row["teams"].values():
                            found[team["id"]] = {"team": team, "venue": {}}
                if found:
                    self._team_names.update({key: item["team"]["name"] for key, item in found.items()})
                    return sorted(found.values(), key=lambda item: item["team"]["name"].casefold())
            except LSError as exc:
                _LOGGER.warning("LS teams unavailable: %s", exc)
        return await super().get_teams(league_id, season)

    async def get_team(self, team_id, league_id):
        if not str(team_id).startswith("ls:"):
            return await super().get_team(team_id, league_id)
        from .ls_mapping import _team
        try:
            raw = await self.ls.team(str(team_id).split(":", 1)[1])
        except LSError:
            return []
        if str(raw.get("ID")) != str(team_id).split(":", 1)[1] or not raw.get("Nm"):
            return []
        team = _team(raw)
        team.update({"code": raw.get("Abr"), "country": raw.get("CoNm"), "founded": None})
        self._team_names[str(team_id)] = team["name"]
        return [{"team": team, "venue": {}}]

    async def _team_data(self, team_id, tab=None):
        """Never send LS identifiers to the legacy provider."""
        if str(team_id).startswith("ls:"):
            return {}
        return await super()._team_data(team_id, tab)

    async def get_head_to_head(self, team_id, opponent_id):
        if not str(team_id).startswith("ls:"):
            return await super().get_head_to_head(team_id, opponent_id)
        try:
            raw = await self.ls.team(str(team_id).split(":", 1)[1])
        except LSError:
            return []
        rows = competition_fixtures(raw, 0, raw.get("CoNm", ""))
        ids = {str(team_id), str(opponent_id)}
        return [row for row in rows if row["fixture"]["status"]["short"] == "FT"
                and {str(t["id"]) for t in row["teams"].values()} == ids][-10:]

    async def get_coach(self, team_id):
        if not str(team_id).startswith("ls:"):
            return await super().get_coach(team_id)
        from .ls_mapping import competition_fixtures
        raw_id = str(team_id).split(":", 1)[1]
        shared=await self._v2_team(team_id) or {}
        manager=shared.get("manager") or {}
        valid_manager=(isinstance(manager,dict) and _actor_id((shared.get("team") or {}).get("ls_id"))==_actor_id(team_id)
                       and str(manager.get("verified")) in ("1","True") and manager.get("name")
                       and (manager.get("ls_id") or manager.get("sportscore_id")))
        def coaches(items):
            output=[]
            for item in items:
                if not isinstance(item,dict):continue
                if str(item.get("PosA"))!="10" and str(item.get("Pos"))!="10" and str(item.get("Pon","")).upper()!="COACH":continue
                name=item.get("Pnm") or " ".join(filter(None,(item.get("Fn"),item.get("Ln")))) or item.get("Snm")
                if name:
                    output.append({"id":_actor_id(item.get("Aid")),"name":name,
                        "full_name":" ".join(str(item[k]) for k in ("Fn","Ln") if item.get(k)) or None,
                        "nationality":item.get("Cn") or item.get("CoNm"),"photo":None,"career":[]})
            return output
        async def enrich(found):
            # Published role-specific DB1 profile, then DB2 fallback for the
            # same exact LS actor. Never overwrite LS's name or nationality.
            await self._fill_photos(found,role="coach")
            if valid_manager:
                for coach in found:
                    if not _actor_id(coach.get("id")) or _actor_id(manager.get("ls_id"))!=coach["id"]:continue
                    if not _https_photo(coach.get("photo")) and _https_photo(manager.get("photo_url")):
                        coach.update(photo=manager["photo_url"],photo_source="DB2")
                    apply_v2_metadata(coach,[manager])
            return found
        try:
            raw=await self.ls.squad(raw_id)
            if str(raw.get("ID"))==raw_id:
                found=coaches(raw.get("Ps",[]))
                if found:return await enrich(found)
        except LSError:
            pass
        try:
            raw=await self.ls.team(raw_id)
        except LSError:
            raw={}
        rows=competition_fixtures(raw,0,raw.get("CoNm",""))
        recent=[row for row in rows if row["fixture"]["status"]["short"] in {"FT","AET","PEN"}
                and any(str(t.get("id"))==str(team_id) for t in row["teams"].values())]
        recent.sort(key=lambda row:row["fixture"].get("date") or "",reverse=True)
        for row in recent[:3]:
            fixture_id=row["fixture"]["id"]
            board=await self._ls_match(fixture_id,"scoreboard")
            payload=await self._ls_match(fixture_id,"lineups")
            for lineup in payload.get("Lu",[]):
                team=(board.get("T"+str(lineup.get("Tnb"))) or [{}])[0]
                if str(team.get("ID"))==raw_id:
                    found=coaches(lineup.get("Ps",[]))
                    if found:
                        for coach in found:coach["coach_source"]="LS historical"
                        return await enrich(found)
        if valid_manager:
            # No current LS authority was available. Mark the fallback stale.
            found=[{**self._v2_profile(manager),"id":_actor_id(manager.get("ls_id")) or "sportscore:"+str(manager["sportscore_id"]),
                    "career":[],"photo_source":"DB2","coach_source":"DB2 fallback","coach_stale":True}]
            return await enrich(found)
        return []

    async def get_team_history(self, team_id):
        if not str(team_id).startswith("ls:"):
            return await super().get_team_history(team_id)
        try:
            raw = await self.ls.team(str(team_id).split(":", 1)[1])
        except LSError:
            raw = {}
        return {"trophies": [], "league_history": [], "coach_history": [],
                "team_colours": {key: raw[key] for key in ("firstColor", "secondColor") if raw.get(key)}}





