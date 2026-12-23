# Sky Deck

A local living-room observatory: nearby aircraft worth looking for, weather, regional cloud imagery, the night sky and changing NASA discoveries. The current working preview runs on the Mac; Pi deployment remains a separate acceptance step.

Open [the local app](http://127.0.0.1:8765/sky-deck-demo.html), or [the sample-plane tour](http://127.0.0.1:8765/sky-deck-demo.html?demo=flights). The tour uses clearly labeled fictional positions and the same rendering and controller logic as live traffic.

[Start here](Start-here.md) covers the launcher and controls. [Architecture](Architecture.md) explains device code, private state and data providers. [Tests](tests/README.md) covers offline checks. [Operations](ops/README.md) covers release packaging, activation and rollback on a future supported Pi runtime.

Aircraft source caching is 15 seconds, cloud-image and NASA discovery checks are hourly, and NWS hourly forecasts use a 15-minute cache. Cloud observation times stay separate from download times. Failed refreshes retain cached imagery with explicit freshness status. [Cloud details](runtime/CLOUD_IMAGERY.md) and [image/media credits](assets/CREDITS.md) document provenance.

The [Beejeezum/skydeck GitHub repository](https://github.com/Beejeezum/skydeck) was initialized empty for the source migration. Precise home configuration, logs, orbital files and device caches stay outside the repository; the ignored `.env.local` points the launcher at existing external state and Python. No hosted deployment or Pi service has been configured.

Netlify is not required for the local Mac/Pi app. Hosting a public page or a remote frontend/API later is optional; creating the GitHub repository does not deploy the current private local companion.
