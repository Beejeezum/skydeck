# Flight city previews

A small image and one city fact appear for a selected fresh aircraft with a dated,
verified current route. Explicit `demo=flights` uses the same sources but labels the
route “Sample.” South Florida airports are excluded. Unsupported cities, missing
rights metadata, failed images and unverified/expired routes have no card.

The browser requests at most two curated IATA codes through
`GET /api/destinations?airports=JFK,ATL` with the existing local-app header.
There are no paid calls. The endpoint returns cached metadata immediately and
schedules a single background worker on a miss. Image GETs use only
`/api/destinations/image/city-<20 hex digits>` and never fetch on demand.

## Sources and rights

Wikipedia’s documented [Page Content Service summary API](https://www.mediawiki.org/wiki/Page_Content_Service)
selects the city’s lead photograph. Current responses can use the official
`thumb.wikimedia.org` host and tracking query parameters; the code resolves the
underlying Commons filename rather than treating a thumbnail URL as an original.
Named montages/collages are skipped because a single scene reads better at TV size.

The [Commons Imageinfo API](https://www.mediawiki.org/wiki/API:Imageinfo) verifies
the original file, author and exact license family/version before a thumbnail is
downloaded. Accepted rights are CC BY, CC BY-SA, CC0 and marked public domain;
unknown/nonfree/restricted files are skipped. Artist and license remain on the
card, with the complete source, license and cropping note in controller Details.
Image bytes are unmodified; CSS crops their display. Wikipedia text excerpts, when
used, retain contributor attribution and CC BY-SA 4.0. Source requests identify the
app under Wikimedia’s [API access policy](https://www.mediawiki.org/wiki/Wikimedia_APIs/Access_policy).

Six short curated facts avoid a generic city introduction:

| City | Fact source |
| --- | --- |
| New York | [NYC311: five boroughs/counties](https://portal.311.nyc.gov/article/?kanumber=KA-02877) |
| Atlanta | [Australian Olympic Committee: 1996 Games](https://www.olympics.com.au/games/atlanta-1996/) |
| Boston | [Freedom Trail Foundation: 2.5 miles, 16 sites](https://www.thefreedomtrail.org/visit) |
| Denver | [Visit Denver: Mile High City](https://visitdenver.com/discover/international-visitors-guide/) |
| Chicago | [Choose Chicago: Lake Michigan shoreline](https://www.choosechicago.com/things-to-do/parks-outdoors/) |
| San Francisco | [Presidio Trust: International Orange bridge](https://presidio.gov/explore/attractions/golden-gate-bridge) |

Other allowlisted cities require a complete source sentence containing a specific
geographic/historical detail; otherwise they are omitted. This first version has
limited airport coverage, not a worldwide travel database.

## Budgets and failure behavior

- External cache: `SKY_DECK_STATE_DIR/destination-cards`; never in static assets.
- Seven-day metadata refresh, one-hour failure backoff, one background worker;
  at most the fixed allowlisted cities can be queued. Browser loading retries are
  5 seconds while a fetch is pending, then cached checks at most hourly per airport pair.
- Provider JSON ≤1 MiB; raster ≤2 MiB and ≤1024×1024 pixels. Response MIME,
  JPEG header/end marker or PNG CRC/decoded pixel length are checked. The browser
  must finish loading the local image before showing its matching text.
- Only exact Wikimedia HTTPS hosts are allowed, including redirects; request
  input never supplies titles or URLs. Each network operation has a 7-second cap.
- Atomic metadata commit; an unsuccessful commit removes newly orphaned images
  and temporary files. Successful updates prune obsolete city images. The fixed
  city allowlist bounds retained images (one per city).
- A failed local thumbnail load is retried no sooner than60 seconds.
- A failed refresh retains the previous licensed city material. It does not
  change aircraft freshness, route proofs, lookup budgets or flight timing.

Local verification included real New York, Atlanta and Boston source calls:
single photographs, complete author/license metadata and 54–57 KB thumbnails.
Offline tests cover query/SSRF guards, rights mismatches, MIME/raster bounds,
queue/backoff, restart cache, failed-commit cleanup, symlink denial and HTTP routes.
Frontend fixtures cover two-city cycling, local/expired/unverified suppression,
external-image rejection and explicit demo labeling. Actual TV appearance is a
separate visual acceptance step.
