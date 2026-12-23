# Where Sky Deck lives

Sky Deck has a browser interface and Python companion. The companion runs on the Mac; the living-room Pi displays it through a loopback SSH bridge. The TV picture and physical Buffalo left/right controls have been confirmed. The GitHub repository [Beejeezum/skydeck](https://github.com/Beejeezum/skydeck) holds public source and assets. Private home configuration, credentials and caches remain outside the repository. No public hosting is required.

```mermaid
flowchart LR
  A[Aircraft reports and metadata] --> C[Local companion]
  W[NWS forecasts and KBCT observations] --> C
  N[NOAA cloud imagery] --> C
  D[NASA Image and Video Library] --> C
  I[Private home and imagery caches] --> C
  C --> V[Mac browser]
  C --> T[Loopback SSH bridge]
  T --> P[Pi Chromium kiosk on TV]
  B --> P
  F[Licensed local ambience films] --> V
  B[Controller or keyboard] --> V
```

| Source | Runtime role |
|---|---|
| `assets/ambient.js` and `.css` | Scene rotation, readable flight feature, imagery placement and controller controls. |
| `assets/flight-demo.js` | Explicit query-selected sample positions/routes; never modifies the live feed. |
| `runtime/destination_cards.py` | Bounded background city-photo cache, source/license validation and local image delivery. |
| `assets/weather-mood.js` | One local video player, weather matching, soft/muted/off settings and quiet fallback. |
| `runtime/companion.py` | Loopback HTTP server, source isolation, caching, privacy and dashboard/health/image routes. |
| `runtime/spotting.py`, `regional_map.py` | Candidate screening, look directions and relative image coordinates. |
| `runtime/neighborhood_imagery.py`, `regional_imagery.py` | Private neighborhood NAIP and wider satellite mosaic caches, georeferencing and image proxies. |
| `runtime/aircraft_metadata.py` | Bounded registration/model lookup and short-lived published callsign context for selected aircraft. |
| `runtime/cloud_imagery.py` | Hourly NOAA still discovery, observation times and bounded last-good cache. |
| `runtime/cloud_overlay.py` | Recent GOES-19 cloud-mask pixels on the same map projection, with transparent clear areas and separate scan timestamps. |
| `runtime/nasa_discovery.py`, `sky_engine.py` | Changing NASA discoveries and local astronomy. |
| `tests/`, `ops/` | Offline checks, public-provider contracts and release/runtime operations. |

The browser is served at `http://127.0.0.1:8765/sky-deck-demo.html`. Orientation and ambience preferences use local storage. The launcher selects external private state via environment or ignored `.env.local` settings. Canonical Mac state is under `~/Library/Application Support/SkyDeck/state`; the previous Codex `work/living-room-lab` is a compatibility symlink to the same directory. There is one authoritative API-usage ledger. The deployment copy uses the sibling `app` directory; source stays in the Git checkout. Data and media caches are not copied into a clone; the packaged source excludes home coordinates, logs, raw provider responses and location-bearing review captures.

Aircraft reports use a 15-second cache. The API retains fresh airborne reports within 25 NM and supplies a complete regional tour order. The TV filters its displayed set and tour to the selected minimum elevation, default 10°. Low and unknown angles are excluded from the default sky view and automatic paid focus; this geometry does not assess trees or cloud gaps. Reports age independently and disappear from the map at 30 seconds; retained delayed records never enter the fresh set. Aircraft highlights use 18-second reading intervals and last up to 54 seconds when all three views are available; other Auto scenes last about 45 seconds.

The north-up map and aircraft positions use matching, home-relative scaled Web Mercator coordinates. The imagery fills the screen, with a compact overlay for look direction and the selected journey. Camera framing and the home indicator use the same relative projection. The EOxCloudless 2025 reference mosaic covers land and ocean; NASA Blue Marble is a fallback. Source, year, credit and license remain attached to each raster. Live and demo flights use the same regional imagery and camera basis. The older near ±3 NM and wide ±6 NM NAIP variants remain available to the companion. These are reference images, not live photographs. [Imagery provenance](runtime/REGIONAL_IMAGERY.md).

The map can add observed NOAA GOES-19 cloud coverage over the reference landscape. A bounded background worker refreshes about every ten minutes; PNG requests only read the private cache. Cloud and land share the exact relative Web Mercator extent. The cloud product has nominal 2 km resolution; styled alpha interpolates its classifications for display, with invalid data transparent. Its scan time is independent of retrieval time and displayed in Eastern Time. Delayed frames are labeled and disappear after thirty minutes. This is regional observed cloud cover, with no advection forecast or cloud-height parallax correction. The optional decoder adds the verified `h5py==3.14.0` dependency; there is no new API subscription. [Cloud data contract](runtime/CLOUD_OVERLAY.md).

Optional callsign metadata is bounded to six requests per minute with at most twelve pending lookups. Airline and registration context can appear on the main card. Published callsign routes are memory-only references, can describe old services, and appear only in Details. The optional `runtime/aerodatabox.py` connector matches a unique dated airborne trip by Mode S, callsign, current position and timing. Its raw responses and routes remain in memory for at most five minutes. A private durable ledger reserves two units before each request and caps the app at 500 lookups/day and 16,000/month. No flight-plan add-on is requested. The browser independently expires dated routes; provider failure cannot freshen ADS-B observations. A direct API key is configured privately, and current dated flight matches have been verified. Aircraft registry enrichment (age, seats, engines) is a proposed separate endpoint, not yet requested. Its fields do not reveal occupied seats. See [the enrichment scope](runtime/AIRCRAFT_ENRICHMENT.md).

NWS hourly forecasts cache for 15 minutes. NOAA cloud stills and NASA discovery check hourly, in background workers, with bounded caches and separate observation/retrieval times. The browser replaces the saved cloud loop when a current still is available. NASA keeps up to 20 active images; source quality determines which new scenes can be admitted. Licensed local films add weather mood without third-party requests during playback.

`/api/health` reports process identity, uptime and cached source summaries without calling providers. Individual source status and age stay separate from process health. A health-checked release switch, restart-on-failure services, watchdog examples and rollback are prepared in [ops/README.md](ops/README.md). The temporary TV preview uses a Pi desktop autostart and recovery guard. The Mac companion and SSH bridge are installed as login services, and a controlled Pi reboot restored the bridge, kiosk and root-owned readiness confirmation automatically. The deployed preview kit is preserved in [ops/legacy_tv](ops/legacy_tv/README.md), alongside offline tests and a generic service template. GitHub Actions runs offline checks on pushes and scheduled public-provider checks; it does not automatically push code to the Pi.

The Pi is a Pi3 running its existing 2017 Raspbian desktop for this preview, with a compatibility adapter for Chromium60. Recalbox remains the default OS. Its Sky Deck TV launcher requests a one-time boot into the desktop. The recovery guard can return to games if startup fails; L+R+Select+Start held three seconds requests games. That return chord still needs a physical user test. This preview depends on the Mac being awake and logged in. A modern supported Pi OS and Pi-local backend remain a separate migration; neither partitioning nor the existing game library was replaced.

Local Mac/Pi operation needs no Netlify account. The current browser depends on the local loopback Python data/image routes; a public static deployment alone does not replace that companion.

The TV presentation loads `flight-cinema.js` and `flight-cinema.css` after the base assets. Ordinary labels use a 20 px floor on the Mac preview and reach 24 px at 1920×1080; airport codes and primary measurements are larger. Only photographic attribution stays at 12 px. Journey uses a dark palette after sunset. The three views use current source records, never sample padding. Photo transitions preload and decode the next image, retain the old opaque layer through the blend, and publish the matching caption and credit together. GSAP3.15.0 is vendored locally under its Standard No-Charge license; older browsers and reduced-motion settings use simpler transitions. Paid reservations are durably paced at 20 calls/hour on average with at most three calls of accumulated credit; hard daily/monthly limits remain in force.

Paid lookup scheduling follows the visible aircraft. Cached validated routes remain available for other fresh regional records, enabling the connections view. Weather, NASA and hidden browser tabs do not enqueue new paid lookups. A same-origin app header is required to request paid work; read-only dashboard and health checks do not spend units. Returning to a visible tab refreshes its data immediately.
