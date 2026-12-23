# Local checks

From the app directory, using the pinned runtime environment:

```sh
python3 -m unittest discover -s tests -p 'test_*.py'
node tests/test-ambient-state.cjs
node tests/test-flight-cinema.cjs
node tests/test-flight-demo.cjs
node tests/test-demo-ui.cjs
node tests/test-aircraft3d.cjs
node tests/test-legacy-tv.cjs
node tests/test-weather-mood.cjs
node tests/test-map-camera.cjs
node tests/test-map-clouds.cjs
node tests/test-scene-motion.cjs
```

The Python suite uses temporary files, synthetic locations, provider stubs and loopback HTTP servers. It does not query the private home or require outside APIs. The JavaScript harness checks state and controller logic with a minimal DOM; it does not replace browser, real-controller or Pi acceptance tests. Ops tests and explicit public-provider smoke checks are documented in `../ops/README.md`.

The demo checks exercise all three sample aircraft through three views, source switching, live/sample isolation and the legacy static-render budget. The 3D checks cover bounded original meshes, heading, cached markers, unavailable-type fallback and caller-driven animation. These are functional checks; actual CPU load, temperature and TV readability require device measurements and visual review.
