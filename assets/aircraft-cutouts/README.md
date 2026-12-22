# Aircraft model cutouts

These three transparent PNGs derive from the existing licensed type-reference photographs. Use the label **Model reference**: neither the livery nor registration identifies the live tracked aircraft. Do not stretch, mirror, or crop them in the UI; use `object-fit: contain`.

- `a320.png` — Airbus A320-200; photo by **Sebastian Koppehel**, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Original photo source](https://commons.wikimedia.org/wiki/File:Airbus_A320-200_D-AIZH_at_HAM_2019-04-01.jpg).
- `b738.png` — Boeing 737-800; photo by **Pasci23456**, [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). [Original photo source](https://commons.wikimedia.org/wiki/File:KLM_Boeing_737-800_PH-BCA_landing_at_EHAM_2.jpg).
- `c172.png` — Cessna 172M, representing the C172 family; photo by **Seaotter7778**, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Original photo source](https://commons.wikimedia.org/wiki/File:Cessna_172_on_ground.jpg).

**Changes:** AI-assisted background removal and transparent framing using the built-in `image_gen` tool, with `transparent_background: true`. A second targeted edit added transparent margins. No intentional geometry, livery, color, or lettering changes. No creator or aircraft-manufacturer endorsement is implied. Original photos remain unchanged.

Visual review checked both engines, original wingtip forms and landing gear on the airliners, and the Cessna's single propeller, high wing, strut, antennas, wheel fairings and N21804 lettering. These are generative extractions rather than certified pixel-for-pixel masks. Small lettering and fine edges should not be used as reference evidence. Alpha-channel inspection confirms genuine transparent backgrounds and margins around each visible aircraft. The three PNGs total approximately 2.5 MiB. Source and output hashes, dimensions, credits and licenses are in `../aircraft-cutouts.json`.

## Prompt set

Mode: built-in tool; use case `background-extraction`; one independent edit per source photo, followed by one framing correction per cutout.

The extraction prompts requested only removal of sky, ground, buildings, vegetation, cast ground shadow and other background, with genuine alpha transparency. They explicitly locked the original photographic colors, silhouette, proportions, perspective, livery, text, engine shapes, wings, wheels and antennas, forbade restyling, relighting, outlines, shadows, backgrounds and invented details, and required transparent gaps between structures. Type-specific constraints preserved the Lufthansa Star Alliance A320's two engines and wingtip fences, the KLM 737-800's two engines and winglets without a MAX substitution, and the Cessna's high wing, single propeller, struts, blue/white wheel fairings and exact N21804 marking. The Cessna's external date stamp was removed with the background.

Final framing prompt, applied independently to all three first-pass cutouts:

> Use case: background-extraction. The input is the exact already-extracted photographed aircraft cutout that must be preserved unchanged. Make ONLY a canvas/framing correction: place this same complete cutout, at its exact original proportions and perspective, centered on a wider/taller genuinely transparent canvas with a clear 6 percent TRANSPARENT MARGIN on EVERY side of all aircraft parts. No part of either wingtip, tail beacon, antenna, landing wheel or propeller may touch or cross the image boundary. Retain all original photographic details, livery colors, text, geometry and existing alpha mask. Do not redraw or restyle anything. Do not add any shadow, ground, background, gradient, white or black fill, checkerboard, outline, label or text. The aircraft should occupy about 88 percent of canvas width, not the entire width. This is strictly padding and preservation, not creation of a different aircraft.
