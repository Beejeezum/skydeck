# Where Sky Deck lives

Sky Deck has a browser interface and Python companion, currently running on the Mac. Source and public assets are in local Git. Precise home configuration and changing caches live outside the source tree. The GitHub repository [Beejeezum/skydeck](https://github.com/Beejeezum/skydeck) holds the source checkout; no hosted deployment or Pi channel is configured.

```mermaid
flowchart LR
  A[Aircraft reports and metadata] --> C[Local companion]
  W[NWS forecasts and KBCT observations] --> C
  N[NOAA cloud imagery] --> C
  D[NASA Image and Video Library] --> C
  I[Private home and imagery caches] --> C
  C --> V[Local browser]
  F[Licensed local ambience films] --> V
  B[Controller or keyboard] --> V
```

| Source | Runtime role |
|---|---|
| `assets/ambient.js` and `.css` | Scene rotation, readable flight feature, imagery placement and controller controls. |
| `assets/flight-demo.js` | Explicit query-selected sample positions/routes; never modifies the live feed. |
| `assets/weather-mood.js` | One local video player, weather matching, soft/muted/off settings and quiet fallback. |
| `runtime/companion.py` | Loopback HTTP server, source isolation, caching, privacy and dashboard/health/image routes. |
| `runtime/spotting.py`, `regional_map.py` | Candidate screening, look directions and relative image coordinates. |
| `runtime/neighborhood_imagery.py`, `regional_imagery.py` | Private neighborhood NAIP and wider satellite mosaic caches, georeferencing and image proxies. |
| `runtime/aircraft_metadata.py` | Bounded registration/model lookup and short-lived published callsign context for selected aircraft. |
| `runtime/cloud_imagery.py` | Hourly NOAA still discovery, observation times and bounded last-good cache. |
| `runtime/nasa_discovery.py`, `sky_engine.py` | Changing NASA discoveries and local astronomy. |
| `tests/`, `ops/` | Offline checks, public-provider contracts and release/runtime operations. |

The browser is served at `http://127.0.0.1:8765/sky-deck-demo.html`. Orientation and ambience preferences use local storage. The launcher selects external private state via environment or ignored `.env.local` settings; the previous Codex `work/living-room-lab` remains a supported existing location. Data and media caches are not copied into a clone; the packaged source excludes home coordinates, logs, raw provider responses and location-bearing review captures.

Aircraft reports use a 15-second cache. Regional membership includes every fresh airborne report within 25 NM; low elevation and the optional close-view weather heuristic do not remove it. The API supplies a complete tour order. Reports age independently and disappear from the map at 30 seconds; retained delayed records never enter the fresh set. Aircraft highlights use 18-second reading intervals and last up to 54 seconds when all three views are available; other Auto scenes last about 45 seconds.

The north-up map and aircraft positions use matching, home-relative scaled Web Mercator coordinates. A stable regional camera has at least a 32 NM half-height and reserves space for the information band. The EOxCloudless 2025 reference mosaic covers land and ocean; NASA Blue Marble is a fallback. Source, year, credit and license remain attached to each raster. Near ±3 NM and wide ±6 NM NAIP variants remain for the explicit design demo. These are reference images, not live photographs. [Imagery provenance](runtime/REGIONAL_IMAGERY.md).

Optional callsign metadata is bounded to six requests per minute with at most twelve pending lookups. Airline and registration context can appear on the main card. Published callsign routes are memory-only references, can describe old services, and appear only in Details. The optional `runtime/aerodatabox.py` connector matches a unique dated airborne trip by Mode S, callsign, current position and timing. Its raw responses and routes remain in memory for at most five minutes. A private durable ledger reserves two units before each request and caps the app at 500 lookups/day and 16,000/month. No flight-plan add-on is requested. The browser independently expires dated routes; provider failure cannot freshen ADS-B observations. A direct API key is required; paid live coverage remains a separate verification step.

NWS hourly forecasts cache for 15 minutes. NOAA cloud stills and NASA discovery check hourly, in background workers, with bounded caches and separate observation/retrieval times. The browser replaces the saved cloud loop when a current still is available. NASA keeps up to 20 active images; source quality determines which new scenes can be admitted. Licensed local films add weather mood without third-party requests during playback.

`/api/health` reports process identity, uptime and cached source summaries without calling providers. Individual source status and age stay separate from process health. A health-checked release switch, restart-on-failure services, watchdog examples and rollback are prepared in [ops/README.md](ops/README.md). No service is installed on this Mac or the Pi. The prepared CI workflow can run once code/workflow are pushed with GitHub Actions enabled; it separates offline tests from scheduled public-provider checks.

Desktop checks do not establish actual Pi/TV or physical Buffalo behavior. Deployment requires a supported browser/runtime and tested controller-only launch/return path. The older Pi installation remains unchanged.

Local Mac/Pi operation needs no Netlify account. The current browser depends on the local loopback Python data/image routes; a public static deployment alone does not replace that companion.

The TV presentation loads `flight-cinema.js` and `flight-cinema.css` after the base assets. Ordinary labels use a 20 px floor on the Mac preview and reach 24 px at 1920×1080; airport codes and primary measurements are larger. Only photographic attribution stays at 12 px. Journey uses a dark palette after sunset. The three views use current source records, never sample padding. Paid reservations are durably paced at 20 calls/hour on average with at most three calls of accumulated credit; hard daily/monthly limits remain in force.

Paid lookup scheduling follows the visible aircraft. Cached validated routes remain available for other fresh regional records, enabling the connections view. Weather, NASA and hidden browser tabs do not enqueue new paid lookups. A same-origin app header is required to request paid work; read-only dashboard and health checks do not spend units. Returning to a visible tab refreshes its data immediately.
