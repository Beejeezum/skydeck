# Aircraft identity and published route context

`aircraft_metadata.py` enriches the displayed regional aircraft, prioritizing callsign context. It uses the documented [adsbdb public API](https://github.com/mrjackwills/adsbdb#readme), in a background worker, with a six-request-per-minute limit, five-second request timeouts, bounded responses, at most twelve pending keys and no redirects. Demo/sample records are excluded.

Registration/model metadata must match the aircraft's Mode S identifier. A conflicting observed registration is rejected. Legal owners or trustees are not displayed as operating airlines. Registry responses use a bounded private seven-day cache; failures retain qualified stale context. No aircraft photos are downloaded or represented as the exact tracked aircraft.

Individual callsign lookups can supply a named airline and origin/destination. These are **published callsign context**, not independent confirmation of the current trip. Routes have `quality: published-callsign-route`, `verified: false`, source links and lookup times. They appear only in Details as callsign reference routes, since published services can be stale or unrelated to the current position. The main flight card requires a confirmed current trip. Reference routes retain that qualification and expire after 15 minutes in memory; no route dataset, raw response history or route cache is persisted or bundled.

The UI uses the actual registered model when available, shows the reported callsign airline and registration, and omits unsupported route guesses. The demo uses fictional sample journeys so the presentation can be reviewed even during a quiet sky. Model-reference cutouts retain their source credits and may have a different livery from a tracked aircraft. The Details view preserves route-source context.

Source failure never blocks or changes aircraft position age. Optional metadata status is separate from the aircraft feed and process health. Offline tests cover matching, cache lifetimes, failure isolation, demo exclusion, limits and privacy; public example lookups were also verified during desktop integration.
