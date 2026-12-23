# Local checks

From the app directory, using the pinned runtime environment:

```sh
python3 -m unittest discover -s tests -p 'test_*.py'
node tests/test-ambient-state.cjs
node tests/test-flight-cinema.cjs
node tests/test-legacy-tv.cjs
node tests/test-weather-mood.cjs
```

The Python suite uses temporary files, synthetic locations, provider stubs and loopback HTTP servers. It does not query the private home or require outside APIs. The JavaScript harness checks state and controller logic with a minimal DOM; it does not replace browser, real-controller or Pi acceptance tests. Ops tests and explicit public-provider smoke checks are documented in `../ops/README.md`.
