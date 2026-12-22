# Sky Deck

Proposed family TV observatory · researched 22 December 2026

Sky Deck turns the living-room TV into a calm window onto the weather and sky above home. Leave it running as an ambient display; pick up the Buffalo controller to discover what is passing overhead or what to find outside tonight.

This is a proposal. The accompanying controller prototype uses labelled fixture data. One-time live source checks succeeded on 22 December; they are not continuous integration. No Sky Deck software, subscriptions, or accounts have been installed on the Pi.

## The experience

The opening scene is a clean horizon with a compass, local time, weather, and one interesting thing to find. Daylight becomes a night sky according to the computed Sun position.

| Page | At a glance | Explore |
|---|---|---|
| Home | Weather, next sky event, nearby aircraft count | Open one large information card |
| Weather | Station reading, hourly forecast, rain radar | Scrub radar time; inspect the next hours |
| Air | Recent aircraft positions around home | Select a generic marker for direction, altitude, speed, source, and age |
| Sky | Moon, planets, bright stars | “Tonight: what to find,” with direction and height above the horizon |
| Passes | Next promising ISS viewing opportunity | Where to look, appearance time, path, and shadow entry |

Use large type, generous spacing, clear focus outlines, and short sentences: approximately 64–88 px headlines and 28–36 px body text at 1080p. Ambient mode shows a few useful facts and rotates slowly. A 720p/30 fps presentation is the initial Pi 3 performance target, not a measured result.

## Weather above home: honest precision

The home pin centers the experience; it does not create a sensor on the roof. The supplied location was matched to a street-interpolated point, not an independently verified rooftop. NWS forecasts use approximately 2.5 km grid cells. Observations come from an identified station; show its distance and reading time. US forecasts, observations, and alerts are free; the API requires an identifying User-Agent. [NWS API](https://www.weather.gov/documentation/services-web-api)

Animate official NOAA radar with a visible frame time. The selected MRMS service offers a four-hour window; metadata describes both five-minute updates and approximately ten-minute time-extent refreshes, so follow actual timestamps. Radar reflectivity is not a verified rain-arrival forecast. Radar-cell motion is not surface wind. An exact “rain here in 12 minutes” claim needs a separately validated nowcast. [NOAA radar service](https://mapservices.weather.noaa.gov/eventdriven/rest/services/radar/radar_base_reflectivity_time/ImageServer)

## Pick up and explore

Keep the arcade’s B-to-confirm / A-to-back convention:

| Control | Action |
|---|---|
| D-pad | Move focus or select an item |
| B / A | Inspect / back |
| L / R | Previous / next page |
| X | Labelled page action, such as pause radar |
| Y | Return to Here and Now |
| Select | Ambient mode |
| Start | Open the Living Room Hub |
| Select + Start | Return to Family Arcade |

The first button press wakes ambient mode without activating an item. Explicit **Pan mode** can temporarily use D-pad to pan and L/R to zoom, with its controls always visible; A exits. Everyday use needs no mouse, keyboard, or phone.

## Make “look that way” meaningful

Confirm the home point, timezone, and viewing direction once. The Pi has no built-in compass: ask **“Which compass direction are you looking toward while watching the TV?”**, then allow D-pad adjustment. The home pin can also be adjusted with the controller or configured from the Mac.

An upward arrow means in front of the viewer beyond the TV; right means the viewer’s right. Pair it with an elevation arc and wording such as “northwest, about 30° up.” Keep the compass available for calibration. Aircraft ground track describes motion, which must remain distinct from bearing from home. Elevation is estimated, especially with barometric altitude.

## Live air, computed sky

For a private home prototype, **adsb.fi** is the initial aircraft candidate. Its official API permits personal noncommercial use, requires linked attribution, and limits public requests to one per second. Start with one regional poll every 15 seconds, then measure local coverage and data age. [adsb.fi API and terms](https://github.com/adsbfi/opendata/blob/main/README.md)

Aircraft cards show callsign, available aircraft type, reported altitude, speed, direction, and data age. Origin and destination need a separate route-data source; missing route information stays unknown.

Satellites use fresh CelesTrak elements and local propagation. Prefer OMM-compatible CSV, retrieve only the needed small set, and never refresh faster than two hours. Legacy TLE cannot represent newly allocated six-digit catalog numbers. [CelesTrak policy](https://celestrak.org/usage-policy.php)

Separate **above the horizon** from **potentially visible**. ISS viewing needs a dark enough observer, a sunlit station, useful elevation, and clear enough sky/horizon. Clouds and trees can defeat a promising pass. Use rise/set and illumination calculations; chosen darkness/elevation thresholds are viewing heuristics, not visibility guarantees. [Skyfield satellites](https://rhodesmill.org/skyfield/earth-satellites.html), [NASA viewing FAQ](https://www.nasa.gov/missions/station/spot-the-station-frequently-asked-questions/)

Moon, planets, and bright stars can be calculated locally from cached astronomy data. This is a computed sky map; correct time, location, and orientation matter. [Skyfield planets](https://rhodesmill.org/skyfield/planets.html), [Skyfield stars](https://rhodesmill.org/skyfield/stars.html)

## Build in useful stages

1. **Controller shell:** refine the labelled fixture prototype on the Mac, connect the actual Buffalo controller, and validate couch-distance reading and every navigation path.
2. **First live release:** NWS weather, timestamped radar, and locally calculated Moon/planets/bright stars. Confirm the Pi runtime first; Recalbox 17.12 does not establish compatibility with current browsers or Python packages.
3. **Overhead layer:** validate aircraft coverage, add approximate direction arrows, then fresh ISS predictions and promising visible passes.
4. **Finishing touches:** restrained event cards, richer constellations, and optional route enrichment or a future local radio receiver if worthwhile.

Every feed carries source time, retrieval time, validity, and status. Failures show unavailable or last-known data with its age. Empty coverage never means an empty sky. Stale aircraft lose directional guidance; old orbital data loses confident countdowns. Cached planets/stars continue offline if the clock is trustworthy. Demo/replay data stays labelled.

Release checks include controller-only setup and exit, actual TV performance, clock/timezone/DST, independent astronomy cross-checks, and injected offline/stale/rate-limit failures. No invented readings fill gaps.

---

## Technical and source appendix

### Verified availability, not continuous service

At **20:03:33 UTC on 22 December 2026**, the parent agent’s source checks returned HTTP 200 for the home-area NWS point/hourly forecast, an adsb.fi 25-nautical-mile regional query, and CelesTrak ISS orbital data. The air response contained 63 raw records, including possible ground or incomplete records: this is not 63 overhead aircraft. ISS element epoch was 09:56:42 UTC that day. Precise coordinates and raw snapshots remain in private working files, outside these deliverables.

### Suggested adapters

| Adapter | Route and proposed client behavior | Terms and limits |
|---|---|---|
| NWS | Discover URLs through `https://api.weather.gov/points/{lat},{lon}`; follow forecast/hourly/station links. Honor cache headers; initially refresh forecast about every 10–15 minutes. | No fee/key currently; unpublished rate limit. Rediscover point mapping periodically rather than permanently hardcode a grid. [Official documentation](https://www.weather.gov/documentation/services-web-api) |
| NOAA radar | Bounded regional `exportImage` or WMS requests, with explicit time selection. Cache frames; initially check about every five minutes. Avoid raw-radar decoding on Pi 3. | Keep source/frame metadata and missing-data transparency. [Service metadata](https://mapservices.weather.noaa.gov/eventdriven/rest/services/radar/radar_base_reflectivity_time/ImageServer?f=pjson) |
| adsb.fi | `https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{dist}`; nautical-mile radius up to 250. One regional request, not one per plane; use a local adapter. | No public key described; 1 request/second ceiling. Personal noncommercial only, linked credit, no service guarantee. A public/commercial product requires a different licensing decision. [Official README](https://github.com/adsbfi/opendata/blob/main/README.md) |
| CelesTrak | ISS plus a small selected list in current GP CSV/OMM; initially fetch every 4–6 hours, never faster than two hours. Propagate locally with SGP4 and retain element epoch. | Free access subject to policy. Stop queries on non-200 and report errors; server errors require at least 15 minutes without requests. Do not infer public redistribution rights from access alone. [Policy](https://celestrak.org/usage-policy.php), [GP formats](https://celestrak.org/NORAD/documentation/gp-data-formats.php) |
| Astronomy | Pin a modest JPL ephemeris and bright-star subset; calculate apparent altitude/azimuth for the observer locally. | Skyfield is MIT; retain its license. Record JPL kernel/version and scientific credit. [Skyfield license](https://raw.githubusercontent.com/skyfielders/python-skyfield/master/LICENSE), [JPL ephemerides](https://ssd.jpl.nasa.gov/planets/eph_export.html) |

These are proposed polling intervals, not promises about update rates or end-to-end latency. Store `observed_at`, `fetched_at`, `valid_for`, `source`, `status`, and quality fields. Successful retrieval does not make an old observation fresh. Initial aircraft policy could be recent through 30 seconds, delayed through 120 seconds, then suppress position guidance; validate against actual source fields and coverage.

Do not turn barometric altitude into precise height above the house. Prefer geometric altitude where present, document its reference, and account for observer height. Do not keep extrapolating a lost position to maintain animation. Keep exact home coordinates local to configuration; regional requests necessarily disclose their requested area to the provider.

### Aircraft alternatives

| Provider | Current finding | Decision |
|---|---|---|
| OpenSky | Operational REST use inside a live product, service, or automated system requires prior written agreement, including internal/nonprofit use. API authentication/quotas do not remove that condition. [Current terms](https://opensky-network.org/about/terms-of-use) | Exclude from default always-on home plan; no license requested. |
| adsb.lol | Docs updated 4 December 2026: no-key 500 requests/day/IP; free adhoc key 1,000/day; feeder 7,200/day. Data uses ODbL 1.0; 429 returns `Retry-After`. [API documentation](https://www.adsb.lol/docs/open-data/api) | Optional source. 500/day allows roughly one request every 173 seconds over 24 hours, not continuous 15-second polling. Old unlimited/no-key descriptions are outdated. Review attribution/database obligations before redistribution. |
| ADS-B Exchange | Official community page advertises $10/month and 10,000 requests; API key required. The quota period/reset needs confirmation. [Developer hub](https://api-direct.adsbexchange.com/community/developer-hub/) | Optional paid alternative; not selected or purchased. Advertised update frequency is not guaranteed delivery age. |
| Local receiver | Future ADS-B radio hardware could provide locally received traffic without a remote position feed. Antenna, compatible software, and installation are additional work. | Later experiment only; coverage and route metadata remain separate questions. |

Receiver visibility, aircraft equipment, altitude, geography, and processing affect aircraft coverage. Satellite predictions are models whose errors grow as elements age; maneuvers/reboosts can invalidate passes. Neither is a roof-mounted visual sensor.

### Assets and distribution

Use a small local [Natural Earth basemap](https://www.naturalearthdata.com/about/terms-of-use/), placed in the public domain by its author. It supplies regional context rather than street/property detail. Avoid depending on third-party public tile servers for unlimited ambient display.

A pinned HYG bright-star subset is an option under its [CC BY-SA 4.0 license](https://raw.githubusercontent.com/astronexus/HYG-Database/main/LICENSE), retaining attribution and the dataset’s ShareAlike requirements. Its old GitHub repository is archived and points to Codeberg; verify the exact file before bundling. Catalog rights do not cover unrelated constellation artwork. Original simple labels are enough for the first release.

The recommended private prototype has no required subscription. Public distribution, paid deployment, commercial route enrichment, and asset packaging each need current source terms checked for that use. No accounts, purchases, publication, or additional hardware were initiated during this research.
