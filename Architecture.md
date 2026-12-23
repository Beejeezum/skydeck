# Where Sky Deck lives

Sky Deck has a browser interface and Python companion, currently running on the Mac. Source and public assets are in local Git. Precise home configuration and changing caches live outside the source tree. The GitHub repository [Beejeezum/skydeck](https://github.com/Beejeezum/skydeck) was created empty for source migration; no hosted deployment, Pi channel or paid service is configured.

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
| `runtime/neighborhood_imagery.py` | Private NAIP overhead-image preparation and proxy. |
| `runtime/aircraft_metadata.py` | Bounded registration/model lookup and short-lived published callsign context for selected aircraft. |
| `runtime/cloud_imagery.py` | Hourly NOAA still discovery, observation times and bounded last-good cache. |
| `runtime/nasa_discovery.py`, `sky_engine.py` | Changing NASA discoveries and local astronomy. |
| `tests/`, `ops/` | Offline checks, public-provider contracts and release/runtime operations. |

The browser is served at `http://127.0.0.1:8765/sky-deck-demo.html`. Orientation and ambience preferences use local storage. The launcher selects external private state via environment or ignored `.env.local` settings; the previous Codex `work/living-room-lab` remains a supported existing location. Data and media caches are not copied into a clone; the packaged source excludes home coordinates, logs, raw provider responses and location-bearing review captures.

Aircraft reports use a 15-second cache. The visible shortlist contains at most three fresh, nearby, high-angle aircraft. KBCT screening uses reported ceiling and visibility when available; it does not model buildings, trees or small cloud gaps. Aircraft highlights last 18 seconds; other Auto scenes last about 45 seconds. Empty aircraft scenes are skipped in Auto.

The north-up imagery uses a home-centered scaled Web Mercator projection. The featured-aircraft map reserves space for its lower information band, with a 1.25NM half-height; the empty full-screen neighborhood view uses a 1.6NM half-height. Near ±3NM imagery is preferred, with ±6NM available for coverage. These are cached aerial photographs, not live images.

NWS hourly forecasts cache for 15 minutes. NOAA cloud stills and NASA discovery check hourly, in background workers, with bounded caches and separate observation/retrieval times. The browser replaces the saved cloud loop when a current still is available. NASA keeps up to 20 active images; source quality determines which new scenes can be admitted. Licensed local films add weather mood without third-party requests during playback.

`/api/health` reports process identity, uptime and cached source summaries without calling providers. Individual source status and age stay separate from process health. A health-checked release switch, restart-on-failure services, watchdog examples and rollback are prepared in [ops/README.md](ops/README.md). No service is installed on this Mac or the Pi. The prepared CI workflow can run once code/workflow are pushed with GitHub Actions enabled; it separates offline tests from scheduled public-provider checks.

Desktop checks do not establish actual Pi/TV or physical Buffalo behavior. Deployment requires a supported browser/runtime and tested controller-only launch/return path. The older Pi installation remains unchanged.

Local Mac/Pi operation needs no Netlify account. The current browser depends on the local loopback Python data/image routes; a public static deployment alone does not replace that companion.
