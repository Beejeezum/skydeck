# Sky Deck

A local living-room observatory: live regional aircraft, weather, regional cloud imagery, the night sky and changing NASA discoveries. The companion runs on the Mac and **Skybox**, the living-room Raspberry Pi, displays it on the TV. TV visibility and physical Buffalo left/right controls have been confirmed.

Open [the local app](http://127.0.0.1:8765/sky-deck-demo.html), or [the sample-plane tour](http://127.0.0.1:8765/sky-deck-demo.html?demo=flights). The tour uses clearly labeled fictional positions and the same rendering and controller logic as live traffic.

[Start here](Start-here.md) covers the launcher and controls. [Architecture](Architecture.md) explains device code, private state and data providers. [Tests](tests/README.md) covers offline checks. [Operations](ops/README.md) covers release packaging, activation and rollback on a future supported Pi runtime.

Aircraft source caching is 15 seconds, cloud-image and NASA discovery checks are hourly, and NWS hourly forecasts use a 15-minute cache. Cloud observation times stay separate from download times. Failed refreshes retain cached imagery with explicit freshness status. [Cloud details](runtime/CLOUD_IMAGERY.md) and [image/media credits](assets/CREDITS.md) document provenance.

The [Beejeezum/skydeck GitHub repository](https://github.com/Beejeezum/skydeck) contains the app source; the working checkout is the `skydeck` repository. Precise home configuration, logs, orbital files and device caches stay outside the repository; the ignored `.env.local` points the launcher at existing external state and Python. Private state and the deployment copy live under `~/Library/Application Support/SkyDeck`. The temporary Pi preview uses its existing desktop; see [Architecture](Architecture.md) for dependencies and the separate modern-OS migration.

Netlify is not required for the local Mac/Pi app. Hosting a public page or a remote frontend/API later is optional; creating the GitHub repository does not deploy the current private local companion.

Open [live Aircraft mode](http://127.0.0.1:8765/sky-deck-demo.html?view=aircraft) for fresh airborne reports within 25 NM that meet the viewing threshold, initially 10° above the home horizon. Each highlighted flight receives up to three 18-second views as qualified data allows. The regional satellite mosaic covers the Atlantic and Everglades. Airline names use sourced callsign metadata. Unconfirmed callsign reference routes stay in Details. The [AeroDataBox connector](runtime/AERODATABOX.md) supplies current-trip airports only after a fresh dated aircraft match; it needs a private direct API key.

Aircraft mode now cycles between the satellite spotter map, a large departure/arrival journey and the currently matched nearby connections. The TV typography is designed for distance reading, with a quieter nighttime palette. AeroDataBox live matching has been verified locally; individual flight coverage still varies.

The flight log pairs elapsed departure time with the arrival countdown, distinguishing runway estimates, gate departure and schedules. A small city photo and sourced fact can accompany supported nonlocal airports. [City-card sources and caching](runtime/DESTINATION_CARDS.md) use free Wikipedia/Commons data and a local image proxy. Skybox uses short map fades; the modern Mac view retains the camera fly-through.
