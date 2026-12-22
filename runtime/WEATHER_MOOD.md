# Weather ambience

The weather view can place a locally served film across the whole screen, behind the forecast and existing reading shade. Three short 720p H.264/AAC films total **19.4 MiB**. They are atmospheric reference scenes, not live views or observations of the home. No third-party request is made during playback.

Load `assets/weather-mood.js` with `defer` before `ambient.js`. It loads its own CSS, creates one video layer and a small source/license credit, and leaves the existing photograph untouched as a fallback. The `weather-mood-playing` body class hides the photograph's credit only while the video is actually playing. No HTML, existing application script, backend, Pi, or system audio setting is changed by this module.

```js
SkyDeckWeatherMood.update({ weather: dashboard.weather, active: scene === 'weather' && !paused && !overlayOpen });
SkyDeckWeatherMood.onGesture(); // Call directly from the keyboard/controller input handler.
SkyDeckWeatherMood.setMode('soft'); // 'soft', 'muted', or 'off'
SkyDeckWeatherMood.cycleMode();
SkyDeckWeatherMood.getMode();
```

`soft` is the default intention and remembers its setting locally. Playback begins muted until an input gesture, then requests audio at **8% of the video's volume**. `muted` keeps the film silent; `off` releases the video source. Leaving Weather, hiding the tab, or pausing the view stops audio and playback. Reduced-motion preference keeps the photograph. A rejected play request, missing file, decode error, or 12-second loading timeout quietly leaves the photograph. A later gesture can retry. The browser ultimately controls autoplay permission; some browsers require a keyboard or pointer interaction before accepting audio from a gamepad input. No system volume or mute state is changed. See [MDN's autoplay guidance](https://developer.mozilla.org/en-US/docs/Web/Media/Guides/Autoplay).

Rain/shower forecasts select the Japanese temple rain chain. Fair conditions select a sunny Mauritius beach. Cloud, fog, wind of at least 15 mph, and clear nighttime forecasts select a subdued Canadian forest-lake scene. These are deliberately complementary scenes; the nighttime choice is evening reference footage rather than a claim to be a current night view. Film and audio loops can have a noticeable seam. No artificial music was added. Each source contains audio and decoded successfully, but an end-to-end listening review was not performed.

## Sources and reuse

- **Rain chain at Kanzō-in temple, Zushi** — [Nesnad / Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Rain_chain_at_japanese_temple_-_july_4_2021.webm), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Source duration 12 seconds. Local `weather-media/rain-chain.mp4`.
- **Waves at Flic-en-Flac, Mauritius** — [Benoît Prieur / Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Vagues_%C3%A0_la_plage_de_Flic-en-Flac.webm), [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). Source duration 21 seconds. Local `weather-media/beach-waves.mp4`.
- **Late winter evening at Darke Lake, British Columbia** — [Extemporalist / Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Overlooking_Driftwood_on_a_Late_Winter_Evening_at_Darke_Lake,_in_BC_Canada.webm), [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). Source duration 50 seconds. Local `weather-media/lake-wind.mp4`.

These are the creators' own-work uploads on Commons, fetched from its official file/derivative URLs. No YouTube media was downloaded. To keep broad browser compatibility and modest size, the files were transcoded to 1280×720 H.264/AAC, and embedded metadata was removed. The application loops them and crops their display to cover the viewport. No new soundtrack was added. Full source URLs, license links, modifications, byte sizes, and SHA-256 hashes are recorded in `assets/weather-moods.json`; preserve that file and these credits when redistributing the films. No creator endorsement is implied.

The initial YouTube embed approach was replaced because YouTube's [embedded-player rules](https://developers.google.com/youtube/terms/required-minimum-functionality#overlays-and-frames) do not permit weather text or shading to obscure its player. Licensed local films allow the requested background presentation.

## Verification

`node tests/test-weather-mood.cjs` from the app directory runs 12 focused checks of mode changes, gesture audio, asynchronous scene exit, reduced motion, tab visibility, blocked autoplay, invalid metadata, load/decode failure, retries, one-player reuse, local-only requests, and asset hashes/size. This is a fake-DOM state harness, not certification of physical TV, Pi, Buffalo controller, or browser audio behavior. Media was fully decoded separately without errors. Desktop browser playback, muted/soft state and pause-on-scene-exit were checked in the in-app browser. Full auditory system-output review was unavailable in this tool session; physical TV/Pi playback remains an acceptance check.
