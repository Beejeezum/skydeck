# Regional satellite imagery

`regional_imagery.py` supplies one cached, georeferenced satellite mosaic covering South Florida, the Everglades, and the Atlantic. The prepared 4000×4000 JPEG is approximately 2.7 MiB. It was inspected visually: land, coastline and ocean are present without the NAIP ocean NoData holes. It is a **2025 reference mosaic**, not a live satellite photograph or current cloud observation.

The preferred source is [EOX::Maps](https://maps.eox.at/), using its published `s2cloudless-2025_3857` WMS layer. EOX permits free personal/non-commercial use under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), with visible attribution. Its [current license summary](https://cloudless.eox.at/documentation/license) states the required credit:

**EOxCloudless by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2025)**

Keep that credit visible in the map, link to EOX::Maps and make the license available in Details/credits. This personal-use imagery is not an unrestricted commercial asset. The service-generated JPEG is cached unchanged; the application crops and scales it for display. No image is committed under the public application output. Preserve the imagery's separate license if redistributing it.

If EOX is unavailable, the module makes one request to NASA GIBS for the coarser, historical Blue Marble Next Generation mosaic. The API then reports the NASA source, year and credit instead. Neither source requires an account, payment or API key. NASA access uses its [documented WMS interface](https://nasa-gibs.github.io/gibs-api-docs/access-basics/#ogc-web-map-service-wms). The Esri World Imagery export option was excluded because its [current published terms](https://www.esri.com/content/dam/arcgisonline/docs/tou_summary.pdf) restrict downloading/self-hosting hosted content. USGS Imagery Only was tested and excluded because its regional image retained ocean NoData gaps.

## Integration

```python
import regional_imagery

metadata = regional_imagery.build_imagery()  # Nonblocking; starts one background worker if missing.
path = regional_imagery.get_imagery_path('regional')  # Validated JPEG or None.
# get_image_path is an alias. prepare_cache() explicitly refreshes the cache.
```

The existing imagery route can serve that file at `/api/map/imagery/regional`. `build_imagery()` returns `variants.regional` with `url`, `bounds`, `width`, `height`, `bytes` and `sha256`, plus top-level `source`, `sourceUrl`, `credit`, `license`, `licenseUrl`, `termsUrl`, `imageryYear`, `preparedAt`, `isLive:false`, `captureDate:null`, and `projection:'local-web-mercator-nm'`. A `current` status means the reference cache is available, not that the imagery was captured now.

Use `aircraft.rasterEastNm/rasterNorthNm` for placement. The supplied bounds use exactly the same EPSG:3857 differences, scaled by cosine of observer latitude and converted to nautical miles. Keep equal ground scale when fitting all reported aircraft. The cached rectangle has more than ±90 NM horizontal and ±30 NM vertical clearance around the configured Boca area, sufficient for a 30 NM half-height viewport at aspect 3. It is deliberately larger than the 25 NM live feed, so a wide TV viewport can include ocean and Everglades without blank edges.

Provider requests always use the same generic regional rectangle, independent of the home. Exact observer coordinates and address are not sent to these providers or serialized in the metadata. The private `SKY_DECK_STATE_DIR/regional-imagery` cache holds the JPEG, source request/georeferencing manifest and one prior version; the home remains in the existing private configuration. The module never serves a user-supplied path. It validates proxy ID, symlinks, JPEG dimensions, size, hash and georeferencing before returning a file.

HTTP responses are capped at 20 MiB with a 25-second timeout per provider; attempts are throttled to ten minutes after failure. A valid cache avoids subsequent automatic requests. Atomic writes retain the previous valid image if refresh fails, and storage is limited to the active JPEG plus one older JPEG. Existing neighborhood NAIP files, the running server and the Pi are untouched.

Run `python3 -m unittest discover -s outputs/living-room-lab/tests -p test_regional_imagery.py -v` for the focused tests. They use temporary state and no network. Actual initial provider retrieval, image dimensions, complete JPEG decode, source/hash metadata and land/ocean coverage were also checked. Browser layout and all-aircraft fit remain integration checks.
