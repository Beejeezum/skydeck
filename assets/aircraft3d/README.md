# Approximate aircraft type illustrations

This opt-in prototype renders original 3D polygon geometry with Canvas2D.
A320 and B738 illustrations have 313 faces each; C172 has 199. Length/span
come from the manufacturer references in `../aircraft3d-provenance.json`.
Other contours are approximate: these are type-family illustrations, not CAD,
actual aircraft images, airline liveries or registration identification.

The main page loads `assets/aircraft3d.js` locally; there are no package/CDN requests.
The controller menu has a **3D aircraft** row after the Live/Demo flight switch.
It affects only the selected supported type. Live pages and the legacy Pi default
to Off; an explicitly requested modern demo defaults to On. A saved On/Off choice
wins. Legacy preferences use a separate key, so a modern preview cannot silently
opt the Pi in. Unsupported types/unknown heading/Canvas failure retain 2D.
Details labels enabled type models as approximate illustrations; no turntable is
mounted by the main UI and no extra frame-loop work is added.
Fuselages use ten longitudinal rings and sixteen radial segments. A complete
silhouette undercoat is covered by matte lit faces without interior outlines;
engines have dark intakes and the cockpit has a conforming window band.
The script performs no rendering until called and owns no timers or RAF loop.
Keep the existing 2D glyph whenever a method returns `null` or `false`.

For **only the selected** map marker:

```js
const portrait = SkyDeckAircraft3D.marker(record, {size: 90});
// portrait: {url:dataPNG, width:90, height:90, rasterWidth:96,
//            rasterHeight:96, headingDeg, label}
```

Place this PNG at the actual projected marker coordinates as an SVG image or
HTML overlay. Its nose already points along the supplied reported track (then
reported heading if track is missing); do not rotate it again. No heading is
inferred from the observer's bearing. Angles are rounded to the nearest degree.
The 96px source displays at 90px without enlargement; at most 64 rendered headings are retained (2.25 MiB of uncompressed RGBA
pixels across all cached source frames, plus PNG encoding/browser overhead).
Use the returned label visibly in Details: **Type illustration · approximate model**.
Other aircraft remain ordinary 2D markers.

Optional Details viewer:

```js
const viewer = SkyDeckAircraft3D.createViewer(host, {size: 320});
// Caller supplies its existing frame; no extra rendering loop is created.
viewer.update({record, active: detailsOpen, paused, nowMs: performance.now()});
// On closing/removing the panel:
viewer.destroy();
```

The turntable rotates six degrees per second and caps redraws at 12fps.
It performs no drawing while inactive/hidden, freezes for pause/reduced motion,
and caps time steps on resume. It adds no inferred pitch, roll, altitude or
real aircraft attitude. The visual turntable is an illustration only.

The Pi3/Chromium60 is already thermally constrained. This module is **not
automatically enabled on the Pi**. Start with a Mac review, then measure the
selected-marker-only cost on hardware before enabling it. The source uses
legacy-compatible JavaScript, but offline/fake-Canvas tests do not establish
physical Pi GPU/CPU performance or appearance.

Run `node --test tests/test-aircraft3d.cjs`. No external meshes are bundled:
FlightGear's GPL models were researched as possible future high-detail inputs,
but none were downloaded, converted, or incorporated.
