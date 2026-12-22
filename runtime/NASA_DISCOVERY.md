# Automatic NASA discoveries

`nasa_discovery.py` uses Python's standard library. It requires no API key, paid service or language-model call.

## Companion integration

- `nasa_discovery.build_nasa()` is integrated under `dashboard.nasa`. Its `stories` array matches the existing Space story fields.
- The companion serves `/api/nasa/image/<id>` using `nasa_discovery.get_image_path(id)`. A missing/invalid ID returns `None`; an accepted path ends in `.jpg` or `.png`. Set the corresponding image MIME type and `X-Content-Type-Options: nosniff`.
- `build_nasa()` returns a cached snapshot immediately and starts at most one background refresh. It never performs network requests on the calling thread. Initial cache loading validates files locally.
- State defaults to `work/living-room-lab/nasa-discovery`, or follows `SKY_DECK_STATE_DIR`. Images and internal filenames stay private. Public stories use the allowlisted local image route; no home location or credentials enter this module.

The reviewed first queue contains **15 images and 53 fact cards across six topics**. Thereafter a refresh runs every hour, admits at most four new images, and retains at most 20 active scenes. Topic rotation, advancing archive pages, stable IDs, exact-image hashes, title checks and a persistent history reduce repetition. Search results and source quality still determine whether a refresh can add four scenes.

## Sources and copy

The [official NASA Image and Video Library API documentation](https://images.nasa.gov/docs/images.nasa.gov_api_docs.pdf) documents the keyless `search`, `asset` and `metadata` endpoints. Live requests to those endpoints succeeded during the initial warmup. NASA's index includes agency science imagery and indexed NASA/Goddard/SVS archive material; this module does not scrape arbitrary sites or depend on APOD.

Each scene preserves the NASA item link, original provider image URL, full supplied credit, file dimensions and SHA-256. It selects two to four complete factual sentences from the source description, with a maximum of 115 words of fact text. It favors physical quantities and processes, rejects short captions, and removes links, camera geometry, press material, obvious fragments and time-relative predictions. It preserves the source's uncertainty and negations. It does not count stars in pixels, infer planets, measure pictured objects, or invent explanations. Automatic selection can miss interesting captions and is less polished than editorial science writing.

NASA's `date_created` is exposed only as `cataloguedAt`, labelled **NASA record**, never relabelled capture or publication time. `observedAt` appears only when the caption explicitly attaches an unambiguous date to taking the image. Unknown dates remain absent. Composite/mosaic, instrument color and illustration labels are retained conservatively; the queue is historical imagery, never a live space camera.

## Usage and cache limits

The [NASA media guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/) permit factual educational use of NASA material with acknowledgement, subject to their restrictions. The pipeline requires a NASA-origin supplied credit and rejects stated restrictions, copyright notices, known ambiguous external/citizen credits and unsuitable content. Camera color-profile copyright is distinguished from image rights. It preserves full supplied attribution and does not claim NASA endorsement or apply a blanket public-domain licence. Its conservative automatic screen skips some legitimate partner imagery; the separately curated local stories are unaffected.

Only allowlisted NASA HTTPS hosts are contacted; legacy NASA HTTP manifest links are upgraded to HTTPS and redirects are checked. JSON and image responses are bounded. Actual JPEG/PNG signatures and dimensions are checked; tiny thumbnails, oversized assets and extreme aspect ratios are skipped. Provider variants are downloaded unchanged.

The image cache refuses writes beyond **40 files or 150 MiB**. Only after an atomic good manifest is saved may it prune unreferenced images. Previous-queue image IDs retain a one-hour allowlisted grace period when storage permits. Network failure retains the last good queue, reports stale status and retries after 15 minutes. No source exception text is exposed.

## Verification

Focused offline tests in `work/living-room-lab/test_nasa_discovery.py` cover sentence boundaries, qualifiers, irrelevant content, rights restrictions, record/capture dates, official hosts, invalid image bodies, deduplication, reload integrity, last-good fallback, cooldown, traversal/symlinks, nonblocking snapshots, pagination, four-new limits, queue capacity, previous-image grace and the hard byte cap. All 19 tests passed. The live cache audit separately verified the 15 active files and their hashes, dimensions, source URLs, date labels and fact limits.
