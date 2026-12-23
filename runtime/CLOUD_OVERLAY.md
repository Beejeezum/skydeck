# Observed cloud overlay

`cloud_overlay.py` converts the public NOAA GOES19 ABI CONUS Clear Sky Mask
(`ABI-L2-ACMC`) into a transparent PNG over the regional map. It uses the
NetCDF file's ellipsoid, fixed-grid origin and scan angles, then bilinearly
resamples styled alpha onto the same Web Mercator rectangle as `regional_imagery.py`.
No observer location is sent to NOAA. The public response contains relative NM
bounds, source times and cache IDs; private configuration and NetCDF files stay
under `SKY_DECK_STATE_DIR/cloud-overlay`.

`build_cloud_overlay(home_file=None)` returns cached metadata immediately and
starts at most one background refresh every 600 seconds. `get_image_path(id)`
only reads a validated local PNG: it never triggers a download. Inject no
provider in offline dashboard tests. A missing optional `h5py` decoder produces
an unavailable result without HTTP requests. `CloudOverlay.prepare_cache()` is
available for explicit bounded warmup; ordinary HTTP image requests never use it.

The flat response includes `status`, `imageId`, `url`, `bounds`, `projection`,
`width`, `height`, `observedAt` (scan end), `scanStartedAt`, `fetchedAt`,
`ageSeconds`, `source`, `sourceUrl`, `credit` and `nominalResolutionKm`.
URLs have the exact form `/api/map/clouds/image/cloudmask-<24 lowercase hex>`.
Source observations are current through 15 minutes, stale through 30 minutes,
then withheld. Scan cadence is approximately five minutes; this is a delayed
satellite observation, not a live house camera or an individual cloud forecast.

Cloudy and probably-cloudy native pixels become white at alpha 180 and 96.
Clear/probably-clear source samples remain zero. Standard bilinear weights
between native cell centres soften display boundaries without creating cloud
texture or moving clouds. Target positions whose nearest sample is fill or
non-good quality, or which are off-grid/off-limb, remain fully transparent;
invalid neighboring samples contribute zero. Interpolated alpha stays 0–180.
The alpha is confidence styling, **not measured optical opacity**.
There are no baked-in land or ocean colors. Native sampling is nominally 2 km;
the 1024-pixel output adds no detail. Cloud-top parallax is uncorrected and mask
misclassification is possible, particularly at coasts and for warm low clouds.

Downloads are unsigned, account-free, fixed NOAA-host requests: at most two
bounded hour listings, then one NetCDF up to 12 MiB with a 20-second timeout.
Cache retention is two NetCDF sources and two PNGs plus a small manifest.
`renderVersion: 2` invalidates earlier block-rendered PNG manifests, including
the unchanged-source fast path. An exact scan already in the bounded private
cache can be hash-validated and rerendered without downloading its NetCDF again;
its original data retrieval timestamp is preserved.
No subscriptions, paid flight quota or third-party cloud imagery services are
involved. `h5py==3.14.0` was installed from the official PyPI binary wheel with
`--no-deps` and verified against the existing NumPy 2.0.2 runtime.

Credit: **NOAA / NESDIS GOES19 ABI**. U.S. government data; credit requested.

Sources: [NCEI Clear Sky Mask product metadata](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc:C01503),
[NOAA free/open satellite access](https://www.star.nesdis.noaa.gov/atmospheric-composition-training/satellite_data.php),
[NOAA fixed-grid projection guidance](https://www.star.nesdis.noaa.gov/atmospheric-composition-training/satellite_data_goes_imager_projection.php),
[NOAA cloud-mask limitations](https://vlab.noaa.gov/web/towr-s/goes-csm).

Run offline checks with `python -m unittest discover -s tests -p test_cloud_overlay.py`.
Initial live verification rendered a real 4.86-MB NOAA file with a scan ending
2026-12-23 04:33:54.5 UTC, fetched at 04:38:23 UTC. The source was 269 seconds
old; output was 1024 by 1024 RGBA with 53.6% cloudy/probably-cloudy pixels.
This confirms an initial observation and decoder, not a completed unattended
refresh cycle or physical TV rendering.
