# Aircraft enrichment

Reviewed against the official AeroDataBox specification on 22 December 2026.

The live application currently uses ADS-B positions, a small manufacturer-sourced type catalog, bounded free registration/model context, and AeroDataBox dated flight matching. The additional aircraft endpoint below is **proposed, not enabled**. No new subscription or lookup budget has been added.

| Layer | Useful presentation | Source and limits |
|---|---|---|
| Airframe | Model, age, first-flight date, engine type/count, reported passenger-seat capacity | AeroDataBox `AircraftContract` documents `model`, `typeName`, `ageYears`, `firstFlightDate`, `numEngines`, `engineType`, `numSeats`. Fields are nullable. Seat capacity is never occupancy. Registration date is not aircraft age. |
| Aircraft type | Typical range, cruise performance, wingspan, cabin layout, one distinguishing fact | Manufacturer references, matched to the exact variant when possible. A family code cannot establish the newest generation's performance. Range is a reference capability, not remaining fuel or the current flight's range. |
| Current journey | Origin, destination, reported departure, estimated arrival | Existing unique dated aircraft/callsign/position match. A private flight may have no published route; absence stays absent. |
| Filed plan | Planned route, altitude, airspeed, IFR/VFR and plan status | Optional AeroDataBox `withFlightPlan=true`, mainland-U.S. coverage. A filed route is a plan, not the flown track. Not currently requested. |
| View from home | Bearing, elevation, distance, motion relative to the observer | Existing reported geometry. A future closest-approach estimate must be short-lived, use reported velocity, and be labeled approximate. It cannot predict a turn or guarantee visibility. |
| Visual | A matching type silhouette or licensed airframe photograph | Preserve model-versus-airframe distinction and image attribution. Do not label a generic livery as the tracked aircraft. |

The default TV composition should retain identity, look direction and journey, with **one short interesting fact at a time**. Engine/configuration history and provenance belong in Details. Omit unknown fields instead of filling the screen with availability notices. Do not infer occupants or identify private owners from a registration.

## Integration boundary

The single-aircraft endpoint is Tier 1 (one unit on the documented direct Starter plan). Adding flight-plan data can double a Tier 2 request to four units when a plan is returned. Any implementation must reserve the worst-case units in the **same authoritative durable ledger** before transport; separate counters or unbudgeted calls are not acceptable. Queue aircraft details only for the visible selected aircraft, deduplicate by identity, and negatively cache misses. Match returned registration and Mode S to the observed aircraft; historical reused registrations must not silently attach to another airframe.

Starter's standard cache term is seven days unless a specific exemption or response header permits otherwise. Keep aircraft detail caches private, with bounded size and expiry; never add provider responses to the public repository. The current app's flight-plan parameter remains `false` and existing pacing is unchanged.

Sources: [Official API specification](https://doc.aerodatabox.com/docs/openapi-direct-v1.json), [pricing and cache terms](https://aerodatabox.com/pricing/), [flight-plan fields and coverage](https://aerodatabox.com/flight-plans/), [coverage limitations](https://aerodatabox.com/data-coverage/).
