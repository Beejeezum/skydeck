# Sky Deck television design

`flight-cinema.css` loads after `ambient.css`. It changes presentation only. Provider matching, expiry, control input, automatic view changes and content remain in JavaScript/backend owners' code.

## Read from the sofa

The hierarchy uses the bundled IBM Plex Sans for sentences, menus and information. Barlow Condensed is reserved for large airport codes, where its narrow shape creates an unmistakable focal point. No additional font download is needed.

At 1920 × 1080, ordinary labels are 24 px, secondary text about 36 px, figures about 47 px, and primary headlines about 104–115 px. At the 1204 × 821 desktop preview, labels retain a 20 px floor, body copy 22 px, secondary copy 24 px and figures 36 px. Photographer/model image attribution is the sole 12 px exception requested for the bottom-right byline. Source age/time remains ordinary readable text.

Warm white, near-black ink and one coral signal replace dim miniature captions. Coral marks the currently selected flight, connection or expected arrival; it does not encode invented urgency. Text over photographs has a purposeful dark reading gradient, while imagery remains full bleed. There are no glass panels, neon radar grids or permanent control menus.

## Three distinct flight compositions

- **Look outside** retains real aerial geography and observed positions. The directional sentence is the headline. A solid lower band occupies **32% of the viewport**, with model reference, aircraft identity, current matched route and three stacked measurements. The generic manufacturer fact is hidden here to give route/direction priority; it remains available in Details.
- **The journey** is a warm-paper typographic composition: giant airport codes, city names, a restrained endpoint connection and a small timing row. Its curve is a graphic connection, not a filed route, observed flight path or progress estimate.
- **A connected sky** uses an ink background, at most three origins and three destinations, and a single coral selected connection. Large labels and restrained flow lines show relationships without recreating an airport operations dashboard.

The two cinematic views use `#flightCinema[data-view]` and `.fc-*` classes. Only in aircraft Journey/Connections mode are the previous story, map, feature band, annotation, wayfinding and map-credit layers hidden. Existing data provenance stays above the new composition; popup menus and details keep their higher stacking order. The normal photo/story modes do not inherit a flight canvas.

## Integration contract

`body[data-aircraft-view="spotter|journey|connections"]` selects a flight composition; `body[data-scene="aircraft"]` scopes it. `#flightCinema` is positioned inside `#deck`. Its shared `.fc-top`, `.fc-kicker`, `.fc-identity`, `.fc-title`, `.fc-label` and `.fc-caption` establish consistent hierarchy. Journey uses `.fc-airports`, `.fc-endpoint`, `.fc-airport-code`, `.fc-city`, `.fc-airport-name`, `.fc-journey-arc` and `.fc-time-row`. Connections uses `.fc-network`, `.fc-nodes`, `.fc-node`, `.fc-flows`, `.fc-flow` and `.fc-is-selected`.

**The map renderer must use `round(viewportHeight * .68)` for a selected flight**, matching the CSS 68% map / 32% band on every aspect ratio. Using the previous 76%/70% renderer dimensions would stretch or displace reported positions. Quiet maps without a featured aircraft can still fill the viewport.

Weather keeps six actual hourly periods. It uses six columns at the TV and 1204 px preview, switching to a two-row, three-column strip below 1100 px. This is a layout change, not a change to the data window or a fabricated finer forecast. NASA and satellite scenes use a large left headline with a separate right fact; compact previews move that fact below the headline. Menus and Details deliberately scroll, with large focus targets, rather than fitting every item by shrinking text.

All animated CSS respects `prefers-reduced-motion`. The JavaScript owner must also honor that preference for any new programmatic motion. Timings, route confidence, observation timestamps and offline status must continue to come from real data. A clock is not an arrival certainty; an airport connection is not a visible line in the sky.

## Acceptance checks

The integrated app was reviewed in the Mac browser at 1920 × 1080 and 1204 × 821, including real matched flight routes, all three flight compositions, the quiet sky, weather, NASA imagery and controller menus. Offline checks cover missing routes, expired records, phase timing and controller actions. Square previews and physical TV/controller acceptance remain separate checks; browser screenshots do not establish sofa readability on the actual television.

Journey switches to ink after sunset to avoid a full bright page in a dark room. Type-reference labels are 20 px; only the photographer/license attribution remains 12 px.

## Temporary older-browser preview

`legacy-tv.js` detects missing browser features before app modules load. It supplies bounded local polyfills and an aborting ten-second, same-origin JSON transport when AbortController is absent. `legacy-tv.css` applies only under the feature-gated class, using explicit positioning and television-scale type. Video/audio ambience and photo drift are disabled in this mode. Modern browsers keep their native methods and normal presentation. Offline compatibility checks are separate from actual Chromium 60/Pi rendering and do not turn the old operating system into a maintained platform.
