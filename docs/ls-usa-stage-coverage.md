# LS American competition stage support

First reliability tranche: verified stage routes from the December 27, 2026 HAR recordings. The raw recordings are not included; the regression tests use minimal non-sensitive representative response shapes.

The numeric stage ID (Sid) is deliberately distinct from a competition ID (CompId). Stage routes use the verified country and competition slug with locale=en and countryCode=GB. No unverified competition ID is sent to another endpoint.

| Competition | Stage ID | Slug | Captured years | Converted fixtures and teams |
| --- | --- | --- | --- | --- |
| USL Championship | 24235 | usl-championship | 2026 | 376 fixtures / 25 teams |
| USL Championship play-offs | 26684 | usl-championship-play-off | 2026 | 15 fixtures / 16 teams |
| USL League One | 24234 | usl-league-one | 2026 | 273 fixtures / 17 teams |
| MLS Next Pro | 24459 | mls-next-pro | 2026 | 420 fixtures / 30 teams |
| NISA | 17014 | nisa | 2024 | 105 fixtures / 9 teams |
| NISA play-offs | 19523 | nisa-play-off | 2024 | 2 fixtures / 3 teams |
| USL League Two | 21161 | usl-league-two | 2025, 2026 | 485 / 151 and 1005 / 159 respectively |

Fixtures and teams are deduplicated by LS ID. Only the requested calendar year is selected. The 181 distinct USL League Two teams across both years are not all current members. No new league is inferred from historical NISA data.

| Feature | USL Championship | USL League One | MLS Next Pro | NISA (2024) | USL League Two |
| --- | --- | --- | --- | --- | --- |
| Stage resolution / fixture conversion / team ID extraction | PASS | PASS | PASS | PASS | PASS |
| Year isolation | PASS | PASS | PASS | PASS | PASS |
| Standings conversion | PASS (2 groups) | PASS | PASS (2 groups) | PASS (2 groups) | UNAVAILABLE (mixed-season table cannot be attributed safely) |
| Badge URLs in fixture model | PASS | PASS | PASS | PASS | PASS |
| Live feed mapping | NOT TESTED LIVE | NOT TESTED LIVE | NOT TESTED LIVE | NOT TESTED LIVE | NOT TESTED LIVE |
| Squads, managers, player/manager photos, news, highlights, match details, My Club and automations | NOT TESTED | NOT TESTED | NOT TESTED | NOT TESTED | NOT TESTED |
| Player leaderboards | UNAVAILABLE (no confirmed statistics competition ID) | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE | UNAVAILABLE |

USL League Two is added with the new internal catalogue ID 3016; other existing IDs remain unchanged. The existing LS match and club identity paths are retained. Named regional standings are separate, and unmatched historical years are not relabelled as current.

The two captured USA files were replayed offline. Regression tests exercise slug routing, mismatch rejection, calendar-year filtering, fixture deduplication, stage/live identifier separation, grouped standings and frontend rendering; no live Home Assistant instance was tested. Existing security regression tests also pass. No changes were made to the deployed player database, Cloudflare worker, version or release settings.

Next investigations: verified daily payloads for these leagues, historical season-specific table endpoints (especially USL League Two), full squad responses, international roster identity coverage and further competition mapping gaps. Check provider licensing and permitted data/image use before extending public redistribution.
