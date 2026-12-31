"""Read-only integration diagnostics; no tokens, raw provider responses or player records."""
from .const import DOMAIN, VERSION

async def async_get_config_entry_diagnostics(hass, entry):
    runtime=hass.data.get(DOMAIN,{}).get(entry.entry_id,{})
    coordinator=runtime.get("coordinator")
    api=getattr(coordinator,"api",None)
    profiles=getattr(api,"_db1_profiles",None)
    return {"version":VERSION,"db1_profiles":profiles.diagnostics() if profiles is not None else {"status":"unavailable"},
            "db1_legacy_players":len(getattr(api,"_shared_players",{})),
            "db1_legacy_alternate_ids":len(getattr(api,"_shared_alternate_photos",{})),
            "db2_cached_teams":len(getattr(api,"_v2_team_cache",{})),
            "ls_cached_rosters":len(getattr(api,"_ls_squad_cache",{}))}
