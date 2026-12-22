# Real recordings for all water effects

Date: 2026-12-22. Pull request: [#52](https://github.com/edgarMeinart/kalkune-16/pull/52).

## What changes for the player

- The player: the splash of a fall into the water, the strokes of a swimmer, steps in water over the ankles, the air that goes out under water, the gasp after a long dive, the gurgle of a player who drowns. The other players sound the same.
- Ears under water: the world above is dull and low, with the hum of the water.
- The car: the splash when it falls into the water, the spray of the wheels, the water that runs into the cabin, the hull that sinks and its air that comes up to the surface.
- A bullet that goes into water gives a splash at the surface, not the sound of the bottom. A blast in water is a dull thump with a column of water.
- Waves at the shores of the lake, the river and the ponds, louder with the wind.
- Steps in the lake and the river sound wet. Before, only those in the pond did.

## Changes

- `tools/fetch_sounds.py`: 15 new sounds (40 files, 1.1 MB) from 22 recordings of Freesound: CC0, CC BY 3.0 and CC BY 4.0. `web/public/sfx/LICENSE.txt` has the author and the link of each file. Sounds made by an AI model were left out. The hum under water, the sinking hull and one of the 2 blasts are recordings that their authors processed. The tool can now make only the sounds that it gets as arguments.
- `web/src/audio.js`: `submerge`, the strokes and the wading in `walker`, the blast in water; `water` gets the depth of all waters.
- `web/src/vehicles.js`: `waterSounds`. `web/src/ambience.js`: `updateShore`. `web/src/main.js`: the breath. `web/src/game.js`: bullets, drowning.

## Checks

The page with a local server; the number of started sounds and the level of the output were read from the page.

| Case | Result |
|---|---|
| Fall into the lake, swim, dive, come up, drown | each sound starts at its event |
| Part of the tones above 1 kHz in the output, in the yard and under water | 0.18 and 0.005 |
| Car in the lake, heard by the driver and by a second player | splash, filling, sinking, air; silence 12 s after the cabin is full |
| 3 shots into the pond | 3 splashes |
| Highest peak of the output (a blast in the pond) | 0.75 of the full scale, no clipping |

No screenshots: the change is not visible.

## Known limits

- The recordings were chosen by their descriptions, levels and spectra. Nobody has compared the mix by ear yet: the volumes are in `MIX` of `web/src/audio.js`.
- The rain on the water has no sound of its own.
