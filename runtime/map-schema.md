# Regional map API

`dashboard.map` uses `projection: "local-east-north-nm"`, with `northUp:true`, `radiusNm:25`, `scaleNm:5`, and bounds `{west:-25,east:25,south:-25,north:25}`. Both axes use equal nautical-mile scale.

`features[]` are GeoJSON Features whose coordinate arrays are **[eastNm,northNm]**, not geographic coordinates. Supported geometries are Polygon/MultiPolygon, LineString/MultiLineString and Point. Properties preserve sourced `kind`, `name`, `code`, `icao`, `iata`, and `municipality` labels. Natural Earth land/water and OurAirports points share the same local WGS84 ground projection as aircraft. Geometry is clipped to the map square. Provider attribution, retrieval metadata and source hashes are included.

Default input is packaged `assets/region-basemap.geojson`, with the existing state map-cache file as fallback. `SKY_DECK_MAP_FILE` overrides the source. No home latitude/longitude is returned.

Each aircraft adds `eastNm`, `northNm`, reported `trackDeg`, reported true `headingDeg` when available, and `recentTrail:[{eastNm,northNm,observedAt}]`. Ground track is not bearing from home. Missing angles remain null. `sourceTime` and `motionSourceTime` identify the feed snapshot clock; individual speed/track/heading timestamps are not supplied by the feed.

Trails include actual position samples only, deduplicated by observation time. They are bounded to 8 samples per ICAO aircraft, 60 seconds, and 256 aircraft in memory. Positions and trail points expire at 60 seconds, including after failed refreshes. There are no extrapolated positions, invented routes or future paths.

Verification: 14 backend/map tests pass, including WGS84 orientation/NM scale, clipping, real Florida-land/Atlantic-water controls, normalized/null angles, observed-history deduplication/expiry, and private-origin exclusion. Isolated 8766 smoke returned 35 aircraft and 8 projected features in 1.26 seconds. The temporary smoke server was stopped; the active 8765 server was untouched.
