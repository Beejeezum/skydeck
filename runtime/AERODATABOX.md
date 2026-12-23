# Current-flight routes with AeroDataBox

The connector needs a **direct AeroDataBox API key** for `api.aerodatabox.com`. A RapidAPI or API.Market key belongs to a different gateway and will not work here.

1. Use the official [pricing page](https://aerodatabox.com/pricing), choose **Directly with Us → Starter**, and complete the account, terms and payment steps yourself. The published price is **$19/month before tax**, with **40,000 API units/month**. This setup tool does not create an account or purchase anything.
2. Keep the existing private state/Python paths in the ignored `.env.local` beside the launchers. They are the same paths used by **Start Sky Deck.command**. Do not put the API key in that file.
3. Double-click **Configure AeroDataBox.command**. Paste the direct API key into its hidden Terminal prompt. The tool makes no network request and prints only setup status.
4. The updated companion recognizes the key on its next dashboard refresh. If Sky Deck was running older code, restart it once. A successful local save confirms secure storage, not the key's validity or paid-provider coverage. The companion's provider status will report authentication or quota problems without revealing the credential.

The key is stored only as `aerodatabox-key.txt` in the external state directory, with permissions `0600` (owner read/write). That directory must already exist, belong to your user, remain outside this repository and not be writable by other users. The config, state path and key cannot be symlinks; ordinary virtual-environment Python symlinks are supported. An existing invalid/unsafe key is left unchanged, and failed validation never replaces a working key. Run the helper with `--status` to check storage without entering or displaying a key.

Never paste the key into chat, a browser URL, a shell command argument, source files or a commit. Configure it locally on each machine that runs the companion. Keys are not distributed with the public frontend, release archive or GitHub source. AeroDataBox may log the caller IP and complete API request; this connector looks up aircraft/date identifiers rather than sending the home coordinates. [Provider privacy policy](https://aerodatabox.com/privacy).

## Usage and matching

The connector budget is **500 total lookup attempts/day and 16,000/month**, including retries. Normal Flight Status lookup costs **2 units**: the monthly cap therefore reserves at most **32,000 of 40,000 units**, leaving headroom. Daily limits can make the realized total lower. Flight-plan extras remain disabled; they can double the charge. This is a local application cap, not a provider-enforced dollar limit or a promise that every flight within 25 NM receives a route. [Pricing and unit costs](https://aerodatabox.com/pricing), [official API contract](https://doc.aerodatabox.com/docs/openapi-direct-v1.json).

Durable pacing spreads those calls through the day: a small burst of three, then one reservation every 180 seconds on average. Idle credit is capped at three. The pacing reservation and spending totals are saved atomically before transport and shared across restarts/processes. Daily, monthly and six-per-minute limits still apply. A paced request waits without becoming a negative route result. This trades lookup frequency for continuous coverage; cached route freshness is unchanged.

The usage ledger upgrades from version 1 to version 2 while preserving totals and authentication pause state. Version 2 adds the next pacing timestamp. Older connector versions reject this newer ledger safely; a code rollback does not roll back spending history.

ADS-B supplies positions. Route matching must select the current dated flight for that aircraft using status, times and available location; a reused callsign alone is insufficient. Ambiguous, schedule-only, missing or stale matches stay unavailable. General aviation and individual airport coverage vary. Paid data cannot guarantee every aircraft's trip. [Coverage](https://aerodatabox.com/data-coverage).

Provider data is cached only as needed for this feature and deleted within the standard **seven-day** maximum. No permanent route database, raw-data redistribution or public API-key proxy is included. [AeroDataBox terms](https://aerodatabox.com/terms).

This connector is installed in the local source. Live current-flight matching has been verified locally; each runtime still needs its own private key. Saving a key does not deploy the app, install services or change the Pi.

New paid lookups follow the visible selected aircraft. Its authorized focus renews a **35-second spend lease**. A passive Mac, demo, hidden tab or cache-only dashboard read neither renews that lease nor cancels the TV's queued work. A different active focus replaces waiting work. After the lease expires, no new transport starts; an existing response may finish only against a fresh, matching aircraft identity. Position freshness is rechecked independently, including immediately before transport. Other fresh regional flights retain qualified cached routes for Connections. The app header and a validated focus identifier remain required at the HTTP boundary.

There is no autonomous retry timer or upcoming-flight prefetch in this change. Deferred work runs on a later poll only while the existing focus lease and fresh position still permit it. If a lease expires during the durable ledger write, transport is skipped; that conservative local reservation is retained rather than risking undercounted spending. All pacing, burst, minute, daily and monthly limits above remain unchanged.

Provider UTC-labelled fields accept the observed offset-free minute format as UTC; generic caller timestamps still require an offset. A zero adjusted-altitude placeholder can fall back to valid positive pressure altitude. Old positions, conflicting identities, ambiguous trips and ground reports remain excluded.

## Possible airport-board optimization — researched, not implemented

The official [FIDS contract](https://doc.aerodatabox.com/docs/openapi-direct-v1.json) offers `GET /flights/airports/iata/FLL` (also PBI/MIA), relative or explicit local-time windows, `withLeg=true` for both movements, and optional `withLocation=true`. The board can return callsign, aircraft identity, status and timing together. A board's requested airport can be omitted inside its own movement object, so an adapter must restore that known context before matching. Optional fields still need the same dated, unique, fresh-position checks; a timetable is not proof of an overhead trip.

These are Tier 2 calls: **2 units each**. Starter remains **$19/month before tax, 40,000 units**, with up to a **12-hour board window**. Polling three airports every 30 minutes would be **144 calls/day**, **288 units/day**, or **8,640 units per 30 days**—six calls/hour within the current 20/hour cap, leaving 14/hour for focused exceptions. This is a budget illustration, not a new quota or enabled background service. [Current pricing](https://aerodatabox.com/pricing).

This could improve commercial coverage per unit when many nearby flights share those airports. It will miss overflights and many private aircraft; fields and freshness depend on airport feeds. ADS-B-derived updates may arrive seconds to half an hour apart, and airport listings inherit the same coverage gaps as individual queries. A 30-minute board cache cannot satisfy the current fresh-position proof by itself. A future pilot should measure qualified matches from a tightly bounded board refresh plus selected-flight fallback under the same ledger; it must not weaken identity checks. [Provider coverage](https://aerodatabox.com/data-coverage).

Keeping all three boards within a five-minute refresh would require 36 calls/hour and 864/day (51,840 units per 30 days), exceeding the app's pacing/daily caps and Starter's monthly units. Bulk cannot guarantee every nearby trip under the present budget. A future experiment could target one busy airport within the existing allowance and measure coverage gained before expanding.
