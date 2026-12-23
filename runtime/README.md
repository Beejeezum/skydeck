# Local companion runtime

From the workspace root:

```sh
work/living-room-lab/.venv/bin/python outputs/living-room-lab/runtime/companion.py
```

Or double-click **Start Sky Deck.command** in the parent folder. The default is `http://127.0.0.1:8765`; `SKY_DECK_PORT=8766` selects an isolated smoke port. The server binds to loopback and does not terminate other processes.

Skybox can receive a viewing preference from the private state file `tv-preferences.json`: `{"target":"skybox","revision":"unique-change-token","minimumElevation":5}`. Use a new revision for each requested change; elevation is an integer from 0 to 80 in 5° steps. The legacy TV client applies a new revision once and saves the revision and value together. Later controller changes remain saved. Modern Mac clients ignore this TV preference. Removing the file leaves the saved client choice in place; restore 10° through the controller or a new revision. This adds no HTTP write endpoint or paid data requests.

## Paths and modules

`SKY_DECK_STATIC_DIR` defaults to the parent output folder. `SKY_DECK_STATE_DIR` defaults to workspace `work/living-room-lab`, outside the served source. Keep home configuration, orbital elements and all imagery/astronomy/discovery caches there. Set the state directory explicitly when moving the package. This workspace already has its private inputs and tested Python environment; requirements are pinned in `requirements.txt`.

`companion.py` serves the app and source data. `spotting.py` handles viewing eligibility; `regional_map.py` supplies relative projections and observed trails; `neighborhood_imagery.py` prepares and serves private aerial-cache variants. `sky_engine.py` calculates astronomy and `nasa_discovery.py` manages NASA search, caption-derived facts and image caching.

## APIs and image alignment

- `GET /api/health`: process health.
- `GET /api/dashboard`: weather, sanitized aircraft reports, spotting shortlist, sky, imagery metadata, NASA discoveries and source status.
- `GET /api/map/imagery/near` or `/wide`: private cached NAIP JPEG variants through the companion.
- `GET /api/nasa/image/{id}`: selected cached NASA image.

The aerial view prefers the ±3 NM variant, with ±6 NM available. It is north-up with a fixed camera half-height of 1.6 NM. Aircraft `rasterEastNm`/`rasterNorthNm` match the image’s home-centered, scaled EPSG:3857 projection. ENU coordinates remain separate for geometry. Image bounds, dimensions and provenance come from the companion. Acquisition dates are not invented from cache or service-update timestamps.

## Source policy

The wider 25 NM aircraft response is retained internally. The visible shortlist contains at most three reports aged ≤30 seconds, within 6 NM and at elevation ≥15°. Nearby KBCT METAR ceiling/visibility screening runs when geometric candidates exist, using observations no older than 90 minutes and a five-minute cache. “Worth looking for” is a heuristic rather than a visibility guarantee. Missing weather produces explicit quality metadata. The client removes expired targets and never pads an empty shortlist.

Aircraft reports use a 15-second source cache. Observed trails contain at most eight points per ICAO aircraft over 60 seconds; no future path or flight itinerary is inferred. Aircraft mode stays quiet when empty and Auto skips empty flight scenes. Hero rotation is about 18 seconds; other Auto scenes use about 45 seconds.

NWS uses one-day point discovery and 15-minute hourly-forecast caching. Astronomy uses a one-minute companion cache with separate orbital-element provenance. NOAA cloud stills now check hourly through `cloud_imagery.py`, with their actual observation times and a bounded private last-good cache.

NASA discovery is free and keyless, checked every 3,600 seconds with at most four additions per hour and 20 active items. The changing queue contains source-caption facts across six categories. Its image cache is capped at 40 files and 150 MiB; credits, source links, dates and reuse checks are retained. Initial live discovery, clock-advanced refresh behavior and a subsequent natural hourly refresh were observed; the queue grew from 15 to 19 scenes during desktop review.

Home coordinates, address, ownership fields and private imagery request URLs are excluded from API responses. Regional weather/aircraft providers necessarily receive rounded query coordinates, and the imagery provider receives the requested area. No accounts or subscriptions were created.

## Verified scope

The portable backend checks and expanded JavaScript state harness are under `../tests`; release and provider-contract checks are under `../ops`. [GitHub Actions](https://github.com/Beejeezum/skydeck/actions) records the source checks; [Architecture](../Architecture.md) describes the current deployment scope. The temporary Pi kiosk picture and physical Buffalo left/right input have been confirmed. The Mac remains the data server, and the existing Recalbox OS and game library are preserved. Public source is on GitHub with CI; automatic code deployment is not enabled.

Licensed local weather-film playback and controller sound settings are documented in [WEATHER_MOOD.md](WEATHER_MOOD.md). Hourly cloud images and independent process health are documented in [CLOUD_IMAGERY.md](CLOUD_IMAGERY.md). Release staging, safe activation, rollback and service examples are in [the operations guide](../ops/README.md).
