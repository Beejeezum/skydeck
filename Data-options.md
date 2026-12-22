# Data budget — $10–25/month

The current local prototype uses free public data and saved licensed imagery. No paid subscription or account was created. Keep NASA/NOAA imagery and basic aircraft positions on that baseline; spend only where a trial shows a useful improvement.

| Upgrade | Current published offer | Proposed use |
|---|---|---|
| More detailed precipitation timing | OpenWeather One Call v4: 1,000 calls/day free, then $0.0015 per additional call, with no fixed monthly fee | Compare its next-hour, one-minute precipitation forecast against actual local rain before making it the primary timing source. |
| Flight origins, destinations and status | AeroDataBox lists API.Market plans at $7.50/month for 5,000 API units or $15/month for 15,000; direct Starter at $19/month for 40,000 | Look up selected new flights once and cache results, rather than pay for metadata on every aircraft position update. |
| NASA image stories | Curated NASA Library/SVS assets; EPIC metadata is keyless in the availability check | Start at $0 in data fees. Add a dated Earth image sequence later. |

Sources checked 22 December 2026: [OpenWeather pricing](https://openweathermap.org/price), [AeroDataBox pricing](https://aerodatabox.com/pricing/), [NASA Library API](https://images.nasa.gov/docs/images.nasa.gov_api_docs.pdf), [NASA EPIC API](https://epic.gsfc.nasa.gov/about/api).

OpenWeather v4 separates its weather products into endpoints. A hypothetical three single-page requests every ten minutes would be 432 calls/day; pagination and additional products increase that total. An account/subscription and usage cap still need configuration before integration. One-minute forecast intervals do not establish minute-perfect rain-arrival accuracy. The separate paid map packages are unnecessary for this prototype.

AeroDataBox units are not requests: endpoint tiers cost different amounts, and some add-ons increase usage. We have not yet verified coverage and identity matching for the actual flights selected by this app. Its pricing page’s FAQ says direct subscriptions are available while a section heading still says “coming soon”; check the portal before committing. Prices are before tax and may change.

Suggested order: finish the free visual prototype, validate a rain feed, then trial flight metadata. A $15 flight plan plus a weather feed kept within its free daily allowance would fit the target budget, but it is a proposed configuration, not a purchased or tested integration.
