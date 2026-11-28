# Canvas Radio

An offline pixel-art gallery and generative chiptune player for Game Boy Color and ModRetro Chromatic. Browse BasePaint canvases or play a slideshow that changes pictures on musical downbeats. Each canvas gets its own live chiptune based on its pixels and activity.

## Downloads

The eight-cartridge archive covers BasePaint Days 1–1206. Download the [complete archive ZIP](https://github.com/ryanfoxeth/canvas-radio/releases/download/v0.3.0/CanvasRadio-Archive-Days-1-1206.zip) or pick an edition below. Use the [canvas day index](https://github.com/ryanfoxeth/canvas-radio/releases/download/v0.3.0/Canvas-Day-Index.csv) to find the cartridge for a specific canvas. [Release notes and checksums](https://github.com/ryanfoxeth/canvas-radio/releases/tag/v0.3.0)

| Cart | Edition | Canvases | Download |
| ---: | --- | ---: | --- |
| 01 | [Games & Sci-Fi](collections/games-and-sci-fi) | 157 | [ROM](https://github.com/ryanfoxeth/canvas-radio/releases/download/v0.3.0/CanvasRadio-01-Games-and-Sci-Fi.gbc) |
| 02 | [Art & Masterpieces](collections/art-and-masterpieces) | 127 | [ROM](https://github.com/ryanfoxeth/canvas-radio/releases/download/v0.3.0/CanvasRadio-02-Art-and-Masterpieces.gbc) |
| 03 | [Life & Travel](collections/life-and-travel) | 157 | [ROM](https://github.com/ryanfoxeth/canvas-radio/releases/download/v0.3.0/CanvasRadio-03-Life-and-Travel.gbc) |
| 04 | [Animals & Myth](collections/animals-and-myth) | 160 | [ROM](https://github.com/ryanfoxeth/canvas-radio/releases/download/v0.3.0/CanvasRadio-04-Animals-and-Myth.gbc) |
| 05 | [Nature & Food](collections/nature-and-food) | 141 | [ROM](https://github.com/ryanfoxeth/canvas-radio/releases/download/v0.3.0/CanvasRadio-05-Nature-and-Food.gbc) |
| 06 | [Retro & Spooky](collections/retro-and-spooky) | 145 | [ROM](https://github.com/ryanfoxeth/canvas-radio/releases/download/v0.3.0/CanvasRadio-06-Retro-and-Spooky.gbc) |
| 07 | [Internet & Pop Culture](collections/internet-and-pop-culture) | 180 | [ROM](https://github.com/ryanfoxeth/canvas-radio/releases/download/v0.3.0/CanvasRadio-07-Internet-and-Pop-Culture.gbc) |
| 08 | [History & Crypto](collections/history-and-crypto) | 139 | [ROM](https://github.com/ryanfoxeth/canvas-radio/releases/download/v0.3.0/CanvasRadio-08-History-and-Crypto.gbc) |

Crypto Culture is the only subject split across two cartridges. Its canvases through Day 442 are on Cart 07, and those starting at Day 457 are on Cart 08.

Open the `.gbc` in a Game Boy Color emulator such as [SameBoy](https://sameboy.github.io/). For real hardware, use a Game Boy Color or Chromatic and a writable cartridge that supports a 4 MiB MBC5 ROM. Load the file with the tool for your cartridge. The original monochrome Game Boy cannot run this Color-only ROM. The download contains the converted artwork and runs offline.

## Player’s manual

[Read the illustrated manual](docs/manual/Canvas-Radio-Manual.pdf) or [open the editable HTML edition](docs/manual/index.html). It covers the controller, every menu and gallery view, all four playlist modes, credits, and the title replay loop.

## Controls

The title screen previews the cartridge themes above the menu. Left and Right scroll the strip when more than two themes are available. **Start** blinks three times before opening Browse. **Options** sets music output and the initial slideshow length for the session.

| Control | Action |
| --- | --- |
| D-pad Left or Right | Browse the canvases in the active gallery selection, in day order. The gallery wraps around. |
| Start | Open Gallery Browser. Choose Jump to Day, Browse by Subject, or All Canvases. |
| Start + Select | Return to the title and stop the current playlist and music. The session remembers your settings. |
| A | Open Playlist. Up and Down pick a mode, Left and Right set the bars per canvas, A starts playback, and B closes the menu. |
| Up | Cycle Default → Title → Full Screen → Info → Default. Tap once per view. |
| Select | Open Info from any gallery view. Left and Right switch cards. B or Select returns to the view you came from. |
| Down in Browse | Open Detail on a cartridge built with native artwork. Use A to zoom in, Select to zoom out, and the D-pad to pan. B returns to the same canvas and gallery view. |
| A on Tune | Switch between the generated tune and an alternate when the card shows an A prompt. |
| B in Browse | Stop advancing the playlist and keep the current tune playing. |

Default places each 128×128 canvas five pixels from the left edge, with its BasePaint day and original palette in the right column. Title adds the name at the top left and shrinks the canvas to 112×112. Full Screen uses the same centered artwork as Detail's Fit view. The Art info card shows the day the canvas opened for painting and its canvas stats. Tune and Why describe the generated music and the image measurements that shaped it.

In Gallery Browser, **Browse by Subject** lists all 15 published BasePaint genres. Empty genres appear dimmed. Up and Down move through the list, and A applies a genre with canvases. Browse and all playlist modes then use that selection. **All Canvases** restores the whole cartridge. In **Jump to Day**, tap Left or Right to move one available canvas, or hold either direction to scroll faster. A jumps to the day shown in the center. Jump to Day searches the whole cartridge and clears the subject filter if the destination lies outside it. B returns to Gallery Browser from either picker, and Start closes the browser.

Hold a direction to repeat it in a menu or to browse canvases. Detail opens at 1×. At 2×, every source pixel is drawn as a crisp 2×2 block. The D-pad pans whenever the picture is larger than the screen. On a 256×256 canvas, another press of Select shows the whole canvas in Fit. The music keeps playing while slideshow progression is paused.

## Cartridge credits

In builds with a verified contributor snapshot, choose **Options → Credits**. Up and Down scroll a row at a time, Left and Right jump ten places, A opens the selected credit, and B returns to the previous screen.

The rankings sum BasePaint's recorded pixels placed per painting wallet across this cartridge's days. The list uses verified public profile names where available and unique abbreviated wallet labels elsewhere. Full wallet addresses and exact totals are recorded in the generated manifest. [BasePaint's contribution records](https://paragraph.com/%40basepainter/read-write-paint)

## Title idle loop

Every released edition waits on the title for 16 bars at 120 BPM in 4/4. It then plays a complete canvas animation in a framed replay view and holds the final frame for four bars. Over the next eight bars the leaderboard scrolls up from the bottom with the ten leading contributors, their available profile names, and their exact on-cartridge pixel totals. Any button during these scenes returns straight to the title. Successive clips cycle through the subjects on each cartridge. The title, replay, and leaderboard are silent.

## Playlists

- **Ordered** follows the included canvas dates and wraps from the last canvas to the first.
- **Shuffle** plays each canvas once per pass and prevents an immediate repeat between passes.
- **Same Subject** follows BasePaint's subject labels, such as Crypto Culture or Nature, within the cartridge archive. The menu shows how many other days are available for the current subject.
- **Similar Canvases** follows BasePaint's published recommendations for the current canvas in their published order. The menu counts the recommendations included in the ROM. Playback starts from the current canvas and loops its included picks. If there is one pick, playback stays there with its tune playing.

Choose 4, 8, 16, 32, 64, 128, or 256 bars per canvas. Each session defaults to four bars. A applies the setting and starts the chosen playlist. The shared engine starts each new tune on a downbeat, and the next canvas uses the current gallery view. Opening Info or a menu pauses playlist advancement while the tune continues playing. A manual move or jump starts the selected canvas's tune and picks up the playlist from there. The newly selected canvas sets the subject for Same Subject and the recommendations for Similar Canvases.

The import script measures each source image and reduces the measurements and metadata to eight bytes of musical controls. The ROM's C sequencer uses those controls and a shared bank of instruments to schedule notes, rests, and percussion on the handheld’s sound hardware. Revisiting a canvas resets its sequencer and brings back the same opening motif.

| Measured input | Musical choice |
| --- | --- |
| Average color change between neighboring pixels | Tempo, rhythm, and number of layers. Tempo is 55 + 890 × edge score, rounded and capped at 155 BPM. Rhythm is spacious below 2.5%, swung from 2.5% to below 7.5%, and syncopated at 7.5% or higher. |
| Dominant hue | Root note, mapped by hue sector. |
| Average brightness and color intensity | Scale and lead sound. Color intensity at or above 30% selects Dorian. Below that, brightness below 40% selects minor, and brighter pieces use major. |
| Brightness contrast | Bass and percussion timbre. |
| Pixel placements | At least 180,000 placements can add a layer. |
| BasePaint day and artwork hash | Seed for the repeating motif and chord progression. |

The cartridge displays image measurements rounded to one decimal percentage point. The importer uses full precision to select the music.

## Build a released edition

Install [GBDK 4.5.0](https://github.com/gbdk-2020/gbdk-2020/releases/tag/4.5.0), Python 3.12 or later, GNU Make, curl, and FFmpeg with ffprobe. Set `GBDK_HOME` to the extracted folder containing `bin/lcc` and `bin/gbcompress`, or put both on `PATH`.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
export GBDK_HOME=/path/to/gbdk
edition=games-and-sci-fi
sources="collections/$edition/canvas_sources.json"
replays="collections/$edition/attract_sources.json"
credits="build/$edition-contributors.json"
names="collections/$edition/credits_profiles.json"
test -f "$names" || names=collections/credits_profiles.json
mkdir -p build
test -f "$credits" || cp "$names" "$credits"
.venv/bin/python tools/fetch_contributors.py "$sources" --output "$credits" --without-profiles
make fetch-edition EDITION="$edition" PYTHON=.venv/bin/python ATTRACT_SNAPSHOT="$replays"
make edition EDITION="$edition" PYTHON=.venv/bin/python CREDITS_SNAPSHOT="$credits" ATTRACT_SNAPSHOT="$replays"
```

Set `edition` to any folder from the Downloads table. The fetch step retrieves the edition's original PNGs and replay clips from BasePaint and checks their pinned SHA-256 hashes. The credits fetcher verifies BasePaint's artist and placement totals for each day and keeps the pinned public names from the copied snapshot. Leave the output snapshot in place to resume an interrupted fetch.

The build writes `build/collections/<edition>/CanvasRadio.gbc`. The accompanying local `assets/manifest.json` records the included days, artwork and replay hashes, recommendations, music profiles, and verified contributor records. For a basic gallery build, omit both snapshot arguments and the contributor fetch.

For emulator checks, install `pyboy==2.7.0` into the same environment. The capture target checks the gallery, menus, zoom, and playlists, then records sample tunes from the emulated sound hardware.

```sh
.venv/bin/python -m pip install pyboy==2.7.0
make capture COLLECTION_DIR=build/collections/games-and-sci-fi PYBOY_PYTHON=.venv/bin/python
```

## Download the full BasePaint archive

Individual days are available in the [BasePaint gallery](https://basepaint.xyz/gallery). To cache all completed days locally, run the full archive fetcher. It writes the original PNGs, official token and theme records, gallery metadata, and searchable indexes under `assets/archive/`.

```sh
python3 tools/fetch_full_archive.py
```

The fetcher detects the latest completed canvas and resumes from verified local files. To enrich the archive with historical placement counts, run `python3 tools/fetch_archive_placements.py --through-day DAY_NUMBER` with the last day recorded in `assets/archive/coverage.json`, then run `python3 tools/fetch_full_archive.py --index-only` to rebuild the indexes.

## Build a different collection

Select one or more BasePaint subjects from the local archive. Each collection gets its own generated code, manifest, and ROM in its output directory.

```sh
.venv/bin/python tools/import_canvases.py --source-manifest assets/archive/canvas_sources.json \
  --subjects Nature Animals --overview-filter adaptive --detail --full-height-fit \
  --gallery-title --output-root build/collections/nature-and-animals
make COLLECTION_DIR=build/collections/nature-and-animals
```

To build this collection with adaptive overviews and Detail, pass `--overview-filter adaptive --detail` and choose a separate output directory. Adaptive overviews choose a resize from the source artwork. The native Detail artwork uses the same Game Boy Color palette limits as the overview.

Add `--full-height-fit` for a centered 144×144 Fit view. The importer compares several ways to render each larger canvas. Pass `--fit-choices assets/fit_choices.json` to apply the collection's visual review choices. Add `--gallery-title` to generate compact 112×112 artwork for Title view. Collections without those assets use the 128×128 overview in that view.

Pass `--artwork-overrides assets/artwork_overrides.json` to include per-canvas artwork adjustments. `palette_seam_weight` penalizes color jumps at 8×8 tile boundaries where the original colors are similar. Day 1031 also uses `palette_seam_color_weight` to coordinate individual color choices across those boundaries. The settings apply at each gallery size. Day 1094 gets a violet adjustment in all views. Source artwork and its music measurements are preserved.

`--days` accepts explicit day numbers and inclusive ranges, such as `--days 5 16 40-60`. Combining `--days` and `--subjects` includes the canvases matching either selection. An expanded archive can supply its own `--source-manifest` and optional `--similar-snapshot`. The importer sorts by BasePaint day, builds the day lookup, and filters every recommendation against the assembled collection. Jump to Day accepts original day numbers up to 65535.

For future releases, keep one source and recommendation snapshot per edition under `collections/<edition>/`. Build it with `make fetch-edition EDITION=<edition>` and `make edition EDITION=<edition>`. Attach each verified ROM to a [versioned release](https://github.com/ryanfoxeth/canvas-radio/releases) with a checksum and add it to the Downloads table. A release can contain several individually downloadable editions.

## Artwork and credits

Canvas Radio is an independent fan project. The gallery artwork comes from BasePaint and the contributing artists of each day. BasePaint dedicates its canvases to CC0. Game and franchise names identify subjects portrayed on the canvases. [BasePaint About](https://basepaint.xyz/about) · [CC0 deed](https://creativecommons.org/publicdomain/zero/1.0/)

The releases include the GBDK runtime and ZX0 decompressor. [Third-party notices](THIRD_PARTY_NOTICES.md)
