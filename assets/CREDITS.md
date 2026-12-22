# Photo and imagery credits

Credits and source dates accompany the photographs and cached imagery. Aircraft position reports are a separate layer; the imagery itself is not a live view.

- **airbus-a320-reference.jpg** — Sebastian Koppehel; [CC BY 4.0](https://creativecommons.org/licenses/by/4.0). [Source](https://commons.wikimedia.org/wiki/File:Airbus_A320-200_D-AIZH_at_HAM_2019-04-01.jpg). Verified type-reference photograph only; not the currently selected or tracked flight.
- **boeing-737-800-reference.jpg** — Pasci23456; [CC0](http://creativecommons.org/publicdomain/zero/1.0/deed.en). [Source](https://commons.wikimedia.org/wiki/File:KLM_Boeing_737-800_PH-BCA_landing_at_EHAM_2.jpg). Verified type-reference photograph only; not the currently selected or tracked flight.
- **approaching-storm.jpg** — Henry P. Gray; [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0). [Source](https://commons.wikimedia.org/wiki/File:Storm%27s_approaching_-_panoramio.jpg). Historical approaching storm over Nantucket, not current Boca Raton weather.
- **earth-milky-way.jpg** — NASA; [NASA U.S. government imagery; educational/informational use under NASA media guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/). [Source](https://www.nasa.gov/image-article/milky-way-pictured-above-earths-atmospheric-glow/). Historical real NASA photograph; do not label as live conditions or a calculated view from the home.
- **orbital-lightning.png** — NASA / Nichole Ayers; [NASA U.S. government imagery; educational/informational use under NASA media guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/). [Source](https://science.nasa.gov/svs/gigantic-jet-seen-from-the-iss/). Historical real NASA photograph; do not label as live conditions or a calculated view from the home.
- **airbus-a320neo-reference.jpg** — Shougissime; [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0). [Source](https://commons.wikimedia.org/wiki/File:A320neo_-_F-WNEO_in_flight_near_LFBT_airport.jpg). A320neo type-reference photograph only; not the currently selected or tracked flight. Provider-generated 1920px variant, downloaded unchanged; no local image editing.
- Additional Cessna 172 and Piper PA-28 family portraits have full source and license links in [aircraft-extra-credits.md](aircraft-extra-credits.md), with hashes in [aircraft-extra-provenance.json](aircraft-extra-provenance.json).

## Neighborhood aerial imagery

The full-screen home-centered background is **USDA / USGS NAIP aerial imagery**, supplied through the [USGS National Map NAIP imagery service](https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPImagery/ImageServer). The source is public-domain USDA NAIP orthoimagery. Near and wide JPEG variants are cached in private local state and served through the companion; they are not bundled as public neighborhood exports.

Provider-generated variants are cached without local image editing. The interface crops the image to its camera view. Source attribution is retained. Cache preparation time and service-update time are not asserted to be the photograph’s capture date. Private coordinates and export request URLs are excluded from these public credits.

## Satellite and NASA stories

- **goes19-southeast-geocolor-snapshot.jpg** and **goes19-southeast-geocolor-loop.gif** — CIRA/NOAA; NOAA/NESDIS/STAR GOES-19. [Official product](https://www.star.nesdis.noaa.gov/GOES/sector_band.php?sat=G19&sector=se&band=GEOCOLOR&length=48). Observation times, original URLs and unmodified asset hashes are in [weather-imagery-assets.json](weather-imagery-assets.json).
- **nasa-webb-cosmic-cliffs.jpg** — NASA, ESA, CSA, STScI. [NASA image record](https://images.nasa.gov/details/carina_nebula). Released 12 July 2022; original image variant downloaded unchanged.
- **nasa-sdo-flare-2024.jpg** — NASA / SDO. [NASA release](https://science.nasa.gov/svs/largest-flare-yet-from-solar-cycle-25/). Event observed 14 May 2024; original image variant downloaded unchanged.
- NASA story metadata, credits, dates and per-fact sources are in [nasa-stories.json](nasa-stories.json). NASA usage follows its [media guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/); no endorsement is implied.

## NASA discovery queue

The keyless [NASA Image and Video Library](https://images.nasa.gov/) supplies the changing discovery queue. Records retain the provider’s full credit, source link and date, with facts derived from descriptions/captions. The discovery code filters restricted and third-party material and preserves per-item reuse provenance in the private cache. NASA’s [media guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/) apply; an item’s appearance in a NASA catalog does not transfer third-party rights or imply endorsement. Full joint credits on the curated images above remain intact.

## Weather icons and type

Weather icons are from [Lucide](https://github.com/lucide-icons/lucide). The ISC license and additional MIT notice for Feather-derived artwork are preserved in [icons/LICENSE.txt](icons/LICENSE.txt); original source URLs and hashes are in [icons/provenance.json](icons/provenance.json). SVG files are unchanged.

Barlow Condensed and IBM Plex Sans use the SIL Open Font License. License files and provenance are in the local `fonts` folder.

## Weather ambience films

- **Rain chain at Kanzō-in temple, Zushi** — [Nesnad](https://commons.wikimedia.org/wiki/File:Rain_chain_at_japanese_temple_-_july_4_2021.webm), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- **Waves at Flic-en-Flac, Mauritius** — [Benoît Prieur](https://commons.wikimedia.org/wiki/File:Vagues_%C3%A0_la_plage_de_Flic-en-Flac.webm), [CC0](https://creativecommons.org/publicdomain/zero/1.0/).
- **Darke Lake, British Columbia** — [Extemporalist](https://commons.wikimedia.org/wiki/File:Overlooking_Driftwood_on_a_Late_Winter_Evening_at_Darke_Lake,_in_BC_Canada.webm), [CC0](https://creativecommons.org/publicdomain/zero/1.0/).

These licensed source films were transcoded/resized to 720p H.264/AAC, with metadata removed; playback loops and crops their display. No soundtrack was added. Source URLs, hashes, licenses and modifications are preserved in [weather-moods.json](weather-moods.json) and [the ambience guide](../runtime/WEATHER_MOOD.md). They are atmospheric reference footage.

## Aircraft model cutouts

The A320, Boeing 737-800 and Cessna 172 cutouts are edited derivatives of the credited model photographs. Backgrounds were removed and transparent margins added with image_gen. The original photographer, license, source and modifications remain in [aircraft-cutouts.json](aircraft-cutouts.json) and [the cutout notes](aircraft-cutouts/README.md). They identify a model reference; they do not identify a tracked aircraft’s actual paint scheme.
