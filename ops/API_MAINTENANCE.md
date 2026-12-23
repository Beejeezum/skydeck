# Keeping data and provider contracts healthy

A data refresh fetches another response using the existing adapter. It does not update code, adopt a new API version, reinterpret changed units, fix a removed endpoint, renew licenses, or establish that a new response is accurate. Those changes need review, fixtures, a new release, and a health-checked activation.

## Four distinct jobs

| Job | Prepared behavior | Limit |
|---|---|---|
| Application data refresh | Dashboard requests about every 15 seconds; aircraft source cache 15 seconds; NWS hourly forecast cache 15 minutes; sky results about one minute; NASA/cloud discovery hourly; ISS elements normally every 4 hours, minimum 2 hours. | Client caches/adapter settings, not provider latency guarantees. Read source observation/validity ages. |
| Local runtime health | `/api/health` process/version, generated `/release.json` identity, and `skydeck_ops.py check --data` source summaries. Optional user timer every 15 minutes. | A responsive process can still have stale upstream data. A failed check reports to its journal; it does not modify code. |
| Public contract smoke | `check_sources.py` verifies HTTP, essential schema and image magic/content type independently for each provider. | Generic samples, not coverage at the house, forecast skill, visual correctness or a full source-data audit. |
| Code/OS maintenance | Reviewed commits, explicit versioned build/stage/activate/rollback; separately validated dependency environments and supported OS maintenance. | No automatic release channel, OS upgrade, provider repair, or unattended deployment is implemented. |

Cadences are the current local implementation. The actual source modules and their status metadata are authoritative after future changes. Keep the OS clock correct; astronomy/age calculations depend on it.

## Manual public checks

From the app folder:

```sh
python3 ops/check_sources.py
python3 ops/check_sources.py --provider aircraft --provider nws
```

The default set is NWS, aircraft, NASA, NOAA clouds, and NAIP imagery. NWS/aircraft use generic Denver coordinates; the tiny NAIP sample is generic Washington, DC. The tool never imports the companion or reads home settings, source-cache URLs, credentials, or precise home coordinates. It prints small status/count summaries, not raw aircraft records. Each HTTP operation has a 6-second socket timeout and bounded response reads; failures remain isolated so one broken provider does not hide the others. There are no automatic retries.

Checks currently cover:

- NWS point discovery plus hourly fields/types.
- adsb.fi v3 aircraft list, accepting an empty list as valid.
- NASA Image and Video Library source-caption fields.
- NOAA GOES-19 GeoColor image header/type.
- USGS NAIP export dimensions/provider host and image header/type.

adsb.fi's [terms](https://github.com/adsbfi/opendata/blob/main/README.md) permit personal noncommercial use with linked attribution. This home project is not a general commercial-data license. Preserve provider credit and check terms when changing distribution/use.

An optional orbital check is deliberately excluded from defaults:

```sh
python3 ops/check_sources.py --provider orbit --cache-dir /absolute/private/provider-smoke
```

It uses official ISS CSV, reuses its own cache for at least two hours, and pauses after errors until a human investigates/removes `orbit-paused.json`. Coordinate it with the production adapter: independent caches do not know whether another process recently fetched the same data. Routine monitoring should use the production sky status instead. [CelesTrak policy](https://celestrak.org/usage-policy.php)

## When a check fails

1. Keep the current release and cached, clearly aged data while identifying which source/contract failed. Do not invent replacement readings or silently substitute units.
2. Compare the provider's official docs and an isolated generic sample. Distinguish outage/rate limit from schema, license or product changes.
3. Add the changed response as a sanitized public fixture, adjust the adapter, and run portable runtime/frontend/ops tests. Preserve timestamps, nullable fields, attribution and stale/offline handling.
4. Build a new explicit version; stage and validate it before activation. A successful process check alone does not establish source correctness. Preserve the prior release/environment for rollback.

A GitHub repository has been created for this migration. Scheduled checks become active only when the workflow is pushed and GitHub Actions is enabled; a configured remote URL alone does not run checks. A future nightly provider job must keep these generic inputs, respect provider policies and bounded requests, and report failures for review. It should not auto-merge code or deploy a guessed API fix.

## Verification performed here

Provider tests use offline fixtures for good/malformed responses, image/type mismatches, approved-host checks, isolated outages, and orbital caching/error-stop behavior. A one-time generic smoke on 22 December 2026 at 22:33 UTC passed NWS, adsb.fi, NASA and NOAA cloud-image checks. The generic 64px NAIP export timed out at the configured 6-second socket timeout; its failure was isolated rather than reported as success. The report is retained in the private working test folder. No long-running maintenance interval or actual Pi service was observed.
