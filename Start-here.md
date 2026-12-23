# Sky Deck — TV and Mac preview

Open [Sky Deck](http://127.0.0.1:8765/sky-deck-demo.html), [live Aircraft mode](http://127.0.0.1:8765/sky-deck-demo.html?view=aircraft), or [the three-plane design demo](http://127.0.0.1:8765/sky-deck-demo.html?view=aircraft&demo=flights). The data companion runs locally on this Mac; **Skybox** displays the same app on the TV. Keep the Mac awake and logged in for this preview. The demo uses labeled fictional positions, speeds, airlines and sample routes. Menu offers **Live flights** or **Demo flights** to switch sources. Each sample plane tours all three views over 54 seconds.

Aircraft tours use 18-second reading intervals: **Look outside**, **The journey**, and **Connected sky**. A flight stays selected for up to 54 seconds when all three views have valid data. Unavailable views are skipped. L/R still changes the aircraft immediately; B opens Details. The north-facing TV controls the look direction. Model pictures remain credited type references, while actual airlines and dated departure/arrival airports come from the [AeroDataBox connector](runtime/AERODATABOX.md).

Live Aircraft mode starts with fresh airborne reports within 25 nautical miles and shows those at least **10° above your horizon**. Adjust the minimum angle in the controller menu. Unknown and lower angles stay out of the tour; the map can still include high aircraft over the ocean and Everglades. Positions expire after 30 seconds, and sample planes never fill gaps. One eligible flight is highlighted at a time. An empty Aircraft view stays quiet; Auto continues through other scenes.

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

In Night Details, X selects the next sky object. Viewing-direction calibration, minimum aircraft elevation and **Weather ambience** are in the same controller menu. Ambience cycles through Soft sound, Video only and Off. A browser may need a keyboard/pointer interaction before accepting audio from controller input. Playback never changes system volume.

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

The [Beejeezum/skydeck GitHub repository](https://github.com/Beejeezum/skydeck) holds the source for this app. Private home settings, downloaded imagery, provider caches, logs and review captures remain outside source control. Creating a repository does not deploy a website or update the Pi. The loopback server binds only to `127.0.0.1` and does not serve dotfiles or directory listings.

[Operations](ops/README.md) contains versioned release, health-check, activation and rollback tooling plus service examples for a future supported Pi runtime. The workflow in `.github/workflows/checks.yml` can run after its code is pushed and GitHub Actions is enabled; a remote URL alone does not run it. API contract checks detect provider changes; they do not automatically rewrite adapters or upgrade the OS.

**Netlify is optional.** Local Mac/Pi operation uses the local Python companion and needs no hosting account. A static Netlify upload alone would not supply the current private data/image API. Public hosting or a remote API would be a separate deployment decision; neither is configured here.

[Tests](tests/README.md) documents offline checks, and [GitHub Actions](https://github.com/Beejeezum/skydeck/actions) records CI. The temporary kiosk has survived a controlled reboot and automatic bridge reconnection; physical TV visibility and Buffalo left/right have been confirmed. The return-to-games chord and perceived motion smoothness still need physical feedback.

For current departure and arrival airports, follow [AeroDataBox setup](runtime/AERODATABOX.md). The Starter connector enforces bounded usage and recognizes a locally saved key without putting it in source control.

## Switching between games and the TV display

Recalbox remains the default OS. Choose **Sky Deck TV** in its game menu to request a one-time boot into the existing Raspberry Pi desktop and kiosk. The Buffalo can make that selection without using the NOOBS boot picker. From the TV preview, hold **L + R + Select + Start for three seconds** to return to games; this return chord still needs a physical test. A startup guard requests games if the preview cannot establish readiness. The existing game library and saves are preserved.

The current Pi uses a browser compatibility adapter for its old Chromium. Modern Pi OS and a Pi-local data server are a later migration. GitHub CI checks source changes; it does not automatically install new code on the TV.
