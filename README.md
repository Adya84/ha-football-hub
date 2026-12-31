# ⚽ Home Assistant Football Hub

[![License](https://img.shields.io/badge/license-Personal%20Use-red.svg)](LICENSE)
![Version](https://img.shields.io/badge/version-v0.10.2.3b3-orange)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.1%2B-blue)
![Marketplace](https://img.shields.io/badge/Marketplace-Custom%20repository-orange)
![Cloud Polling](https://img.shields.io/badge/IoT--Class-Cloud%20Polling-blue)

Football Hub is a football dashboard and private competition manager for Home Assistant. Follow live scores, animated match action, text commentary, highlights, fixtures, results, tables, teams, cups, players, news, TV listings and transfers in one football-themed interface.


It also includes Last Man Standing (LMS) and Acca League tools, with private player links, automatic fixture checking, payments, reminders and shared public pages.

---

## What's new in v0.10.2.3b3 (beta)

- Loads saved DB1 profile data on the first view, before any background network refresh. Home Assistant integration diagnostics report the active profile snapshot and actual coverage.
- Preserves LS as current squad and manager authority. Published DB1 photos and identity fields enrich existing actors, with verified DB2 records only as fallback; current lineups and shirt numbers never come from a photo database.
- Cooperates with the database refresh cooldown, avoiding retries merely because a photo is unavailable. Keeps last confirmed data if the shared database is temporarily unreachable.

- Restores confirmed manager portraits from existing sources and keeps a separate role-specific portrait cache.
- A cached DB1 profile feed enriches existing player and manager identities even without a portrait. Missing portraits use a silhouette; confirmed live membership, shirt numbers and existing photos are preserved.
- Pre-match starting XI and substitutes are collected in a bounded, separate background task from up to 75 minutes before kickoff for loaded competitions and favourite club fixtures. Existing live polling remains unchanged.
- If the profile feed is unavailable, the last valid cached feed and existing portrait sources remain in use. This beta requires the separate DB1 read-only profile feed to be deployed before new profile data is available.

## What's new in v0.10.2

- **Improved Live Action matching:** Finds fixtures using the live and daily schedules and handles supported alternative club names, accents and spelling variants.
- **Safer fixture linking:** Checks both clubs, kickoff time and tracker coverage; ambiguous matches remain unlinked.
- **More efficient lookups:** Reuses shared fixture lists and backs off when the tracker service is unavailable.
- **Last Man Standing:** Corrects matchweek separation and reconciles duplicate fixtures.
- **Updated player database:** Includes the latest published player database snapshot.

Live Action was confirmed working in Home Assistant for FC Porto vs Nacional. Tracker availability still varies by match. Update through HACS, restart Home Assistant and hard-refresh the browser.

## What's new in v0.10.1

- **Complete club squads:** The primary squad feed (LS) determines membership, including players without photographs. Repeated player identities are consolidated; photo databases never add or remove squad members.
- **Two verified photo databases:** DB1 and DB2 supply player portraits and available profile details, with small labels identifying the actual photo database. Alternate verified photographs are supported.
- **Reliable squad refresh:** Outdated squad snapshots are invalidated on upgrade. The last confirmed squad remains available during temporary feed failures and is explicitly labelled as cached until refreshed.
- **Efficient background discovery:** Whole-team lookups, shared verification and caching reduce repeated individual player lookups; missing photographs can be resolved as the shared databases are updated.
- **Live tracker reliability:** Improved match identity checks, catalogue lookup and aliases for the animated match tracker.

This stable release includes the tested v0.10.1 beta-series improvements. Upgrade via HACS, restart Home Assistant and refresh the browser. Squad and photo availability depends on provider coverage.

## Contents

- [What's new in v0.10.2.3b3](#whats-new-in-v01023b3-beta)

- [What's new in v0.10.2](#whats-new-in-v0102)
- [What's new in v0.10.1](#whats-new-in-v0101)
- [What's new in v0.10.0](#whats-new-in-v0100)
- [What's new in v0.9.5](#whats-new-in-v095)
- [What's new in v0.9.2](#whats-new-in-v092)
- [What's new in v0.9.1](#whats-new-in-v091)
- [Player photographs and shared database](#player-photographs-and-shared-database)
- [Install Football Hub](#install-football-hub)
- [First-time setup](#first-time-setup)
- [Updating Football Hub](#updating-football-hub)
- [What Football Hub includes](#what-football-hub-includes)
- [Live Action, commentary and highlights](#live-action-commentary-and-highlights)
- [Supported football coverage](#supported-football-coverage)
- [Data refresh and troubleshooting](#data-refresh-and-troubleshooting)

---

## What's new in v0.10.0

This stable release brings together the improvements from the 0.9.6 beta series.

- **Live Action:** An optional animated pitch tracker with live attacking action, match clock, score, momentum and player information where available. The tracker loads only when its tab is selected and the correct fixture has been verified.
- **Live commentary:** Follow minute-by-minute text commentary and an evolving match summary, alongside the existing match events, statistics and line-ups.
- **In-game highlights:** Official publisher clips can appear during a match. X links are labelled **Watch highlights via X**; existing YouTube highlights remain supported.
- **Expanded US football coverage:** Improved support for USL Championship, USL League One, USL League Two and MLS Next Pro, including season selection and regional standings where available. NISA is historical coverage only.
- **Shared player photographs:** The latest verified player database is included, with existing background synchronisation, local caching and player identity checks preserved.
- **Reliability:** Improved fixture matching for the tracker, frontend cache versioning and preservation of existing security protections and preferences.

No additional API key or paid tracker subscription is required for normal setup. Live Action has been tested during an active match in Home Assistant; commentary, highlights and tracker coverage vary by fixture. The regular release does not require enabling pre-releases.

## What's new in v0.9.5

- Corrected English League Two and verified competition links for 22 domestic leagues.
- Club profiles, squads and managers use a consistent club identity across all 30 configured domestic leagues, with the existing shared photograph cache.
- Club searches no longer depend on a competition identifier. Existing sources for Welsh lower-division fixtures and tables are preserved.
- Missing upstream squad or manager data is retried rather than cached for days. Availability still depends on the provider's coverage of individual clubs.
- Updated the dashboard version and invalidated old club-page snapshots.

## What's new in v0.9.2

This stable release combines the news and shared player photograph improvements from the 0.9.2 beta series.

- Player leaderboards, club statistics, starting line-ups, substitutes and verified match-event players reuse the existing shared player photograph system.
- The same verified player ID uses the same local/shared cache and background discovery queue, with no increase to the existing lookup budget.
- Match line-ups and available event portraits display in the dashboard. Unknown images continue to use placeholders where applicable.

- Football News now combines two independent news feeds in one chronological list, with publisher attribution, thumbnails and links to original articles.
- Duplicate headlines and article links are removed; at most 40 stories are exposed to the dashboard.
- Each source is separately cached and can continue working if the other is unavailable. Only football news is imported from the additional feed.
- Existing fixtures, standings, live scores and the shared database infrastructure are retained.

Install the normal release through Marketplace or HACS, restart Home Assistant and hard-refresh the dashboard. Photos appear as verified matches become available; players with different provider IDs are not linked by name alone.

## What's new in v0.9.1

This regular release brings together the improvements developed throughout the 0.9.1 beta series. No API key is required for normal setup.

- Improved club identity checks and club selection, including teams opened directly from scores, fixtures, results, tables and player leaderboards without adding favourites.
- Expanded club views with current league position, surrounding standings, expandable full tables, squads and manager information where available.
- Responsive, compact card layouts and automatic hiding of unavailable sections.
- Improved completed-match detail retrieval, video highlights links and player leaderboards.
- Background player and manager photograph retrieval, persistent caching, improved name matching and prioritisation of viewed and favourite clubs.
- Additional player profile information where available, including nationality, date of birth, height and weight.
- Shared player database with background synchronisation and offline caching.

### Coverage and known limitations

Photographs and player information depend on source coverage and matching accuracy. Some players have no available image; others may take time to resolve. Rate limits can delay retrieval and shared database verification. Match details, ratings, highlights and competition coverage vary. Full regression testing of every competition and existing feature remains incomplete.

### Player photographs and shared database

Photographs are retrieved in the background, with up to 12 lookups per minute. Successful local matches are cached across restarts. The shared database is checked in the background every 12 hours after a successful sync. Missing photos in the active squad trigger an earlier background check, limited to once every five minutes after success, with one-hour retries after failures. Verified photo URLs and player profiles are saved locally for future visits. Previously downloaded records remain available offline. Database updates do not require a new integration release.

Optional contribution uploads remain a maintainer test, disabled by default. When explicitly enabled, only player identifiers, image URLs and available name, nationality and birth-date fields are submitted to the shared service. No Home Assistant credentials or raw cache are uploaded. Submissions are subject to verification before publication; availability and processing speed are not guaranteed.

---

## Install Football Hub

### Quick install — Marketplace (Home Assistant 2026.11 or newer)

1. Open **Settings → Marketplace** in Home Assistant. The Marketplace is built in; you do not need to install HACS separately.
2. In the upper-right corner, select **Add from link**.
3. Under **GitHub link**, enter `https://github.com/Adya84/ha-football-hub`, then select **Add**. Connect GitHub if the Marketplace asks you to. If it asks for a type, choose **Integration** and select **Add** again.
4. Open **Football Hub** in the Marketplace list and select **Install**. Complete the setup flow if it opens.
5. Open **Football Hub** from the Home Assistant sidebar. If setup did not open automatically, follow [First-time setup](#first-time-setup).

Football Hub is currently added as a custom repository. Choose the normal **Install** option for version 0.10.2; enabling pre-releases is not required.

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

Back up your Home Assistant configuration before updating. Report problems with the installed version, competition, club or match and redacted logs.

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

Completed-match details are available where supplied; if a match cannot be loaded from Live, try Results.

- Worldwide live scores grouped by country and competition
- Country flags, match timers, goals, cards, substitutions and score updates
- Starred preferred competitions and favourite-club priority
- Optional on-page alerts for kick-off, goals, cards, half-time and full-time
- Individual match notification selection, plus Select all matches and Deselect non-favourites controls
- A green LIVE badge during play, plus clear half-time, full-time and extra-time states
- Online/offline status, live-match count and an update-age timer
- Match details with timeline, statistics, line-ups, venue, referee and weather where available
- Separate Events, Commentary and Live Action tabs for supported matches
- Live match summaries and official publisher highlight links where available
- Optional Sports Streams hand-off links for exact football-event matches (requires Sports Streams to be installed in Stremio)

### Live Action, commentary and highlights

1. Open **Football Hub → Live** and select a match.
2. In **Match timeline**, choose **Events** for goals, cards and substitutions or **Commentary** for minute-by-minute text updates and any available match summary.
3. Select **Live Action** to load the animated pitch tracker for a supported live match. It can display attacking movements, the score and clock, player names, available portraits and match momentum.
4. When official in-game highlights are available, choose **Watch highlights via X**. Existing YouTube highlights remain available where supplied.

Live Action is an external embedded tracker, not a live television broadcast. Football Hub checks the teams and kickoff before displaying it and shows the tracker attribution in the panel. Coverage and update timing vary, and halftime may temporarily pause the animation. The Events and Commentary views remain available independently of the tracker. The browser needs internet access to load it.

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

Open team names throughout Football Hub to view club details without changing your favourites. Club information and photographs populate as data becomes available.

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

Football Hub supports a wide range of domestic leagues, cups, UEFA competitions and international football, including England, Scotland, Wales, Ireland, major European leagues and United States coverage. US coverage includes USL Championship, USL League One, USL League Two and MLS Next Pro, with historical NISA data where available. Season selection and regional standings are supported where supplied. Available details, photographs, commentary, highlights and Live Action depend on each fixture and competition.

---

## Data refresh and troubleshooting

Live scores refresh more often than fixtures, tables and club information. If a panel looks outdated after an update:

1. Restart Home Assistant.
2. Hard-refresh Football Hub with **Ctrl+F5**.
3. Open **Live** and press **Refresh** if needed.
4. If Live Action is unavailable, check the match is live, the browser can reach the internet and the fixture has tracker coverage. Football Hub will not load an ambiguous or unverified match. Use Events or Commentary in the meantime.
5. Check **Settings → System → Logs** for a Football Hub error and include it in an [issue](https://github.com/Adya84/ha-football-hub/issues).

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




