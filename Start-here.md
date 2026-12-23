# Sky Deck — Mac preview

Open [Sky Deck](http://127.0.0.1:8765/sky-deck-demo.html), or [the three-plane design demo](http://127.0.0.1:8765/sky-deck-demo.html?demo=flights). Sky Deck runs locally on this Mac. The demo uses labeled fictional positions, speeds, airlines and sample routes; it leaves the live feed unchanged.

Aircraft highlights rotate every 18 seconds. A fixed heading tells you where to look relative to the north-facing TV. A solid lower band keeps the model reference, identity, available route, one fact and flight measurements readable. Model cutouts come from credited reference photographs. Live identity and published-route context use [sourced metadata](runtime/AIRCRAFT_METADATA.md); unsupported route guesses stay hidden. The map stays north-up and close to home; the camera reserves room for the information band.

Live aircraft are shortlisted as **Worth looking for**: positions at most 30 seconds old, within 6 nautical miles and at least 15° above the horizon, capped at three. Nearby KBCT visibility/cloud observations screen candidates when available. Trees, roofs and local cloud gaps remain outside this heuristic. An empty Aircraft view stays quiet; Auto continues through other scenes.

## Controls

| Action | Buffalo Classic USB | Mac keyboard |
|---|---|---|
| Previous / next aircraft or scene | L / R or left / right | Left / right |
| Details / confirm | B | Enter |
| Back | A | Escape |
| Change mode | Select; Start opens menu | M, then arrows + Enter |
| Pause / resume | X or menu | Space |
| Living Room home | Select + Start | H |
| Move through menus | D-pad | Arrows |

In Night Details, X selects the next sky object. Viewing-direction calibration and **Weather ambience** are in the same controller menu. Ambience cycles through Soft sound, Video only and Off. A browser may need a keyboard/pointer interaction before accepting audio from controller input. Playback never changes system volume.

## Weather, clouds and discoveries

NWS hourly forecasts provide the next six hours with condition icons; source caching is 15 minutes. Complementary licensed rain, beach and forest-lake films can play behind the forecast. Soft sound uses 8% of the video volume, after an input gesture; playback pauses outside Weather. These are reference scenes, not views of the house.

The separate NOAA GOES-19 cloud view checks for a new regional still hourly. Its actual observation time is shown in EST/EDT. Failed refreshes retain the last image with freshness status. The old saved loop is kept only as a fallback; it does not masquerade as the current hourly still. [Cloud details](runtime/CLOUD_IMAGERY.md).

NASA discovery also checks hourly, adding up to four new images and keeping at most 20 active scenes. Facts are selected from NASA source captions, with credits and dates preserved. Astronomy and ISS views use calculated positions and dated orbital elements. Exact rain-arrival timing is not implemented.

## Run and maintain

Double-click **Start Sky Deck.command**, leave its Terminal window open, and open the local link. Control-C stops it. The launcher uses an existing Python environment and external private state; it does not install software or a background service.

After moving/cloning the source, create an ignored `.env.local` beside the launcher:

```dotenv
SKY_DECK_STATE_DIR="/absolute/path/to/private/skydeck-state"
SKY_DECK_PYTHON="/absolute/path/to/existing/venv/bin/python"
SKY_DECK_PORT=8765
```

Keep home settings and downloaded caches outside the repository. The launcher accepts only those three `KEY=value` settings, with optional matching whole-value quotes. Values are literal: use absolute paths; variable/tilde expansion and inline-comment parsing are not performed. Existing environment values take precedence. Static files always come from the launcher's own app directory. `.env.local` is already ignored by Git and must remain private.

The old Codex layout still works without this file when its existing `work/living-room-lab` directory and `.venv/bin/python` exist. A new clone does not guess that private location or create a replacement environment. It stops with setup instructions until its paths are configured.

The [Beejeezum/skydeck GitHub repository](https://github.com/Beejeezum/skydeck) was created empty for this source migration. Private home settings, downloaded imagery, provider caches, logs and review captures remain outside source control. Creating a repository does not deploy a website or update the Pi. The loopback server binds only to `127.0.0.1` and does not serve dotfiles or directory listings.

[Operations](ops/README.md) contains versioned release, health-check, activation and rollback tooling plus service examples for a future supported Pi runtime. The workflow in `.github/workflows/checks.yml` can run after its code is pushed and GitHub Actions is enabled; a remote URL alone does not run it. API contract checks detect provider changes; they do not automatically rewrite adapters or upgrade the OS.

**Netlify is optional.** Local Mac/Pi operation uses the local Python companion and needs no hosting account. A static Netlify upload alone would not supply the current private data/image API. Public hosting or a remote API would be a separate deployment decision; neither is configured here.

[Tests](tests/README.md) and [the validation record](preview-validation.json) document current desktop checks. Actual Buffalo input and final Pi/TV launch, playback and arcade return remain deployment acceptance work. The existing Pi installation has not been changed for Sky Deck.
