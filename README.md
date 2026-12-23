# ⚽ Home Assistant Football Hub

[![License](https://img.shields.io/badge/license-Personal%20Use-red.svg)](LICENSE)
![Version](https://img.shields.io/badge/version-v0.9.1b12-orange)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.1%2B-blue)
![Marketplace](https://img.shields.io/badge/Marketplace-Custom%20repository-orange)
![Cloud Polling](https://img.shields.io/badge/IoT--Class-Cloud%20Polling-blue)

Football Hub is a football dashboard and private competition manager for Home Assistant. Follow live scores, fixtures, results, tables, teams, cups, players, news, TV listings and transfers in one football-themed interface.


It also includes Last Man Standing (LMS) and Acca League tools, with private player links, automatic fixture checking, payments, reminders and shared public pages.

---

## Contents

- [New data service](#release--new-football-data-service-v090)
- [Install Football Hub](#install-football-hub)
- [First-time setup](#first-time-setup)
- [Updating Football Hub](#updating-football-hub)
- [What Football Hub includes](#what-football-hub-includes)
- [Data refresh and troubleshooting](#data-refresh-and-troubleshooting)

---

## Release — new football data service (v0.9.0)

### v0.9.1b12 test build

Team names in scores, fixtures, results, tables and player leaderboards open a team detail view without adding that team to favourites. The detail view hides sections when the source has no data. Favourite clubs show their current league positions, highlights have a clearer YouTube button, and available manager data is loaded with the squad. This remains a beta build; check club identity and competition when opening teams from worldwide matches.

### v0.9.1b2 test build

The club page can now find a selected club when its fixtures have not populated yet, and it loads the available squad. Completed-match details show a highlights link when the match media feed supplies a verified video. The Players page now loads goals, assists, yellow cards and red cards where available; a club badge is shown when no player photograph is available. Club stadium details, player photographs and rating leaderboards are still being mapped.

### v0.9.1b1 test build

This pre-release clears saved club snapshots from the previous data service, rejects a club profile when its name or ID belongs to another team, and lets the Live page fetch details for a selected match after full time. It also aligns the dashboard cache version with the installed integration version.

Club enrichment, player photos and ratings, and competition coverage still need testing. To try the beta, enable pre-releases for Football Hub in Marketplace or HACS, install v0.9.1b1, restart Home Assistant, and refresh the dashboard. Report any wrong club identity or missing completed-match details with the club or match name and a redacted log.

Football Hub is transitioning to a new football data service following reliability issues with the previous service. Version 0.9.0 is a regular release introducing the new data service. The service itself remains in beta while development and testing continue.

**No API key is required.** Previous release 0.8.29 remains available for users who prefer to roll back.

### Working and tested

- Live scores, match timers, team badges and country flags in tested competitions.
- Fixtures, kickoff times, completed results and league tables in tested domestic leagues.
- Competition ordering and corrected postponed-match handling.
- Historical match details, including goals, assists, yellow cards, statistics, stadium, referee and starting line-ups, tested in earlier development builds; final-build regression testing remains incomplete.
- Substitute benches and the match-details loading indicator.
- Leading goalscorers and assists, with limited coverage.

### Known issues and ongoing development

- My Club information is incomplete; switching clubs may display incorrect or stale information. Do not rely on this section until corrected.
- Completed matches opened from the Live tab may not retrieve their full details.
- Player photos and ratings are not yet displayed reliably.
- Video highlights links, complete substitution/card timelines and additional player statistics are still being developed.
- Coverage varies by competition. Existing news, transfers, TV listings, LMS and Acca features have not undergone full regression testing with the new service.

### Update to 0.9.0

Install version 0.9.0 through Marketplace or HACS, or download it from [GitHub releases](https://github.com/Adya84/ha-football-hub/releases), restart Home Assistant and hard-refresh the dashboard. Back up your Home Assistant configuration before updating. If necessary, reinstall version 0.8.29.

Please report issues through the [GitHub issue tracker](https://github.com/Adya84/ha-football-hub/issues), including the installed version, Home Assistant version, competition, affected match or club, screenshots and relevant redacted logs. Development is ongoing and reported issues will help prioritise fixes.

---

## Install Football Hub

### Quick install — Marketplace (Home Assistant 2026.11 or newer)

1. Open **Settings → Marketplace** in Home Assistant. The Marketplace is built in; you do not need to install HACS separately.
2. In the upper-right corner, select **Add from link**.
3. Under **GitHub link**, enter `https://github.com/Adya84/ha-football-hub`, then select **Add**. Connect GitHub if the Marketplace asks you to. If it asks for a type, choose **Integration** and select **Add** again.
4. Open **Football Hub** in the Marketplace list and select **Install**. Complete the setup flow if it opens.
5. Open **Football Hub** from the Home Assistant sidebar. If setup did not open automatically, follow [First-time setup](#first-time-setup).

Football Hub is currently added as a custom repository. Choose the normal **Install** option for version 0.9.0 once published; enabling pre-releases is not required.

### Home Assistant 2026.10 or older — HACS

1. Open **HACS → Integrations**, select the three-dot menu, then **Custom repositories**.
2. Add `https://github.com/Adya84/ha-football-hub` as an **Integration**.
3. Find **Football Hub** in HACS, select **Download**, then restart Home Assistant.
4. Continue with [First-time setup](#first-time-setup).

On Home Assistant 2026.11 or newer, installed HACS repositories migrate to the Marketplace automatically. The repository's `hacs.json` file remains in place because the Marketplace uses it too.

### Manual installation

1. Download the source ZIP for the required [release](https://github.com/Adya84/ha-football-hub/releases), then extract it.
2. In your Home Assistant configuration directory, create `custom_components` if it does not already exist.
3. Copy the extracted `custom_components/football_hub` folder so the final path is exactly:

   ```text
   config/custom_components/football_hub/manifest.json
   ```

   Do not copy the outer repository folder or create a nested `football_hub/football_hub` folder.
4. Restart Home Assistant fully: **Settings → System → Restart Home Assistant**.
5. Continue with [First-time setup](#first-time-setup).

### First-time setup

1. In Home Assistant, go to **Settings → Devices & services**.
2. Select **Add integration**, search for **Football Hub**, and select it.
3. Confirm the empty setup form. Football Hub starts with the English Premier League and does not require an API key.
4. Open **Football Hub** from the Home Assistant sidebar.
5. Use the competition controls to choose your country, competition and season. Add clubs in **My Club** to follow them across supported competitions.

### Updating Football Hub

**Marketplace (Home Assistant 2026.11 or newer):** Open **Settings → Updates**, install the Football Hub update, then restart Home Assistant. You can also open its page under **Settings → Marketplace**.

**HACS (Home Assistant 2026.10 or older):** Open **HACS → Integrations**, select Football Hub, install the update, then restart Home Assistant.

**Manual installation:** Download the new release, replace only `config/custom_components/football_hub`, and restart Home Assistant. Keep your Home Assistant configuration directory and do not remove unrelated custom components.

After any update, hard-refresh the Football Hub browser page with **Ctrl+F5** (Windows/Linux) or **Cmd+Shift+R** (macOS). This ensures the new dashboard JavaScript is loaded.

### Installation checks

- **Football Hub is not listed in Add integration:** Confirm the path ends in `custom_components/football_hub/manifest.json`, restart Home Assistant, and check the logs for a manifest or import error.
- **The panel still shows an older version:** Restart Home Assistant, then hard-refresh the browser. Clear the browser cache for your Home Assistant URL if needed.
- **Marketplace cannot add the repository:** Check that the GitHub link is exactly `https://github.com/Adya84/ha-football-hub`. Connect GitHub if prompted, and select **Integration** if the Marketplace asks for a type. On older Home Assistant versions, add it as an **Integration** in HACS instead.

---

## What Football Hub includes

### Live Centre

> **0.9.0 known issue:** Completed matches opened from Live may not load full details. Try the Results page instead.

- Worldwide live scores grouped by country and competition
- Country flags, match timers, goals, cards, substitutions and score updates
- Starred preferred competitions and favourite-club priority
- Optional on-page alerts for kick-off, goals, cards, half-time and full-time
- Individual match notification selection, plus Select all matches and Deselect non-favourites controls
- A green LIVE badge during play, plus clear half-time, full-time and extra-time states
- Online/offline status, live-match count and an update-age timer
- Match details with timeline, statistics, line-ups, venue, referee and weather where available
- Optional Sports Streams hand-off links for exact football-event matches (requires Sports Streams to be installed in Stremio)

### Watch live matches with Stremio + Sports Streams

Football Hub can optionally add a **Watch** button beside a live match. Football Hub does not host video or choose a broadcaster. It compares the football fixture with the public event names supplied by the Sports Streams add-on and, when one exact match is found, hands the event over to Stremio so you can choose from the sources that Sports Streams makes available.

> Use streaming services and add-ons only where you have the right to access the content in your country. Availability, source quality and legality are controlled by the third-party service, not Football Hub.

#### 1. Create a Stremio account

1. Install the latest **Stremio** app for your device from [stremio.com/downloads](https://www.stremio.com/downloads), or use Stremio Web.
2. Open Stremio and create/sign in to your Stremio account.
3. Stay signed in to the same account in the browser/device you will open from Football Hub. Stremio synchronises installed add-ons across devices on the same account.

#### 2. Configure Sports Streams

1. Open the [Sports Streams configuration page](https://sports.highfly.dev/configure).
2. Choose the sports and preferences you want. For Football Hub, make sure **Football** is included if you are filtering the catalogue.
3. Sports Streams currently offers a free tier and optional paid/premium features. A paid account is **not required by Football Hub**; Football Hub only needs a valid Sports Streams manifest URL.
4. Click **Add to Stremio Web** or **Install in Stremio** to add Sports Streams to your Stremio account.
5. In Stremio, open **Add-ons** and confirm **Sports Streams** appears as installed.

Sports Streams says its catalogue normally refreshes every 60–120 seconds. If a match has only just started, refresh Stremio/Football Hub before assuming it is unavailable.

#### 3. Copy your Sports Streams manifest URL

Football Hub needs the **raw manifest URL**, not the configure-page address.

1. Return to the [Sports Streams configuration page](https://sports.highfly.dev/configure).
2. Set your preferences.
3. Use the **Copy** button on the page. Sports Streams documents this as the way to copy the raw manifest URL.
4. The copied value should be an HTTPS address ending in **`/manifest.json`**, for example:

   `https://sports.highfly.to/YOUR-TOKEN/manifest.json`

5. **Keep this URL private.** It can contain a personal/configuration token. Do not post it in GitHub issues, screenshots or logs.

If you change your Sports Streams preferences later, copy the newly generated manifest URL and save the new value in Football Hub.

#### 4. Add the manifest to Football Hub

1. Open **Football Hub → Live**.
2. Open the **Sports Streams (Beta)** settings section.
3. Paste the complete Sports Streams manifest URL into **Sports Streams manifest URL**.
4. Press **Save Sports Streams link**.
5. Press **Refresh** on the Live page, or restart Home Assistant if the catalogue does not update immediately.

Football Hub accepts the Sports Streams HTTPS manifest and uses its football catalogue for event-name matching. It does **not** retrieve or store the underlying video stream URLs.

#### 5. Use the Watch button

When Football Hub finds one exact Sports Streams event for the two teams:

1. A green **Watch** button appears on the compact live-match row.
2. Press **Watch**.
3. Stremio Web opens the matched sports event and requests the available sources for that event.
4. Choose the source you want from Stremio's stream list.
5. Playback is then handled by Stremio/Sports Streams.

Football Hub deliberately does not choose a particular source. Sports Streams itself recommends trying another source from its stream list if one is buffering or fails.

#### Watch button not appearing?

Check these in order:

1. Make sure the fixture is actually present in Sports Streams.
2. Confirm Sports Streams is installed in the Stremio account you are using.
3. Re-copy the manifest URL from Sports Streams and make sure it ends in `/manifest.json`.
4. In **Football Hub → Live → Sports Streams (Beta)**, save the URL again and refresh the page.
5. The button only appears when Football Hub can identify **one exact team-v-team event**. Ambiguous or differently named events are intentionally not linked.
6. If Sports Streams shows no matches, refresh/restart Stremio and try again after a minute or two.
7. If the correct event opens but a source is wrong, return to the stream list and choose another source. Football Hub only matches the event metadata; it cannot verify the video carried by a third-party source.

#### Privacy and security

The Sports Streams manifest can contain a token in its URL. Treat it like a private credential. Football Hub needs the URL for catalogue matching, but you should redact the token before sharing diagnostics publicly.

### My Club

> **0.9.0 known issue:** Club information can be missing or belong to a previously selected club. Verify the club identity before relying on this section.

Follow up to five favourite clubs across countries and competitions. Club pages can show profile information, league position, upcoming fixtures, results, squad, injuries, suspensions, transfers, club records and trophies.

Each favourite club is also available through Home Assistant sensors. Removing a club from **My Club** removes its associated Football Hub device and sensors.

### Fixtures, results and tables

- Full fixture lists with local kick-off dates and times
- Completed results, scores and match status
- Domestic and supported cup coverage
- League tables, scorers, assists, player statistics and squad information where supplied by the provider

### Last Man Standing

- Private competitions with player links and hidden picks until the deadline
- Automatic result checking and player status grouping
- Live match score and minute for active selections
- Buy-back support with visible paid-back status
- Payment tracking, prize fund, reminders and previous winners
- Restart a completed competition with the same player links

### Acca League

- Two-pick 3/1/0 scoring competitions
- Round fixtures and result checking across selected competitions
- Payment/payer tracking and historic correction controls
- Shared standings and round history

---

## Supported football coverage

Football Hub supports a wide range of domestic leagues, cups, UEFA competitions and international football, including England, Scotland, Wales, Ireland, major European leagues and United States coverage. Available details depend on the data available for each fixture and competition.

---

## Data refresh and troubleshooting

Live scores refresh more often than fixtures, tables and club information. If a panel looks outdated after an update:

1. Restart Home Assistant.
2. Hard-refresh Football Hub with **Ctrl+F5**.
3. Open **Live** and press **Refresh** if needed.
4. Check **Settings → System → Logs** for a Football Hub error and include it in an [issue](https://github.com/Adya84/ha-football-hub/issues).

---

## Support Football Hub

Football Hub is independently developed by Adrian Apel. You can support future updates through [Ko-fi](https://ko-fi.com/ady1984) or [PayPal](https://paypal.me/graffidoodle). Please also star the repository and report problems through the [issue tracker](https://github.com/Adya84/ha-football-hub/issues).

---

## Licence

Copyright (C) 2026 Adrian Apel

This software is provided for personal, private and non-commercial use only. Redistribution, resale, rebranding, commercial use and publication of modified versions are prohibited without prior written permission. See [LICENSE](LICENSE) for the full terms.

---

## Disclaimer

Football Hub is an independent Home Assistant integration. It is not affiliated with, endorsed by, sponsored by or officially connected to Home Assistant, HACS, FIFA, UEFA, any football data provider, association, competition, club, venue or broadcaster. All trademarks, competition names, club names, team names and logos remain the property of their respective owners.
