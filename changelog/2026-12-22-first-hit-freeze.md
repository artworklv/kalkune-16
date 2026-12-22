# No stop of the game at the first hole of a house

Date: 2026-12-22. Pull request: [#22](https://github.com/edgarMeinart/kalkune-16/pull/22).

## What changes for the player

The first rocket hit on a house, or the first crater, stopped the game for seconds. Now the game goes on. The holes look the same as before.

## Cause

The first hole of a house switches all its materials to the shader variant with the hole cut. A crater does this for all houses. The graphics driver completed these shaders only at their first draw, and the frame waited for it.

## Changes

- `web/src/plans.js`: the rules of the hole cut have no `&&` and `||` chains. The chains made the compiler about 10 times slower.
- `web/src/main.js`: the warm-up of the loading draws all materials of all houses, with and without the hole cut.
- `web/src/destruction.js`: the warm-up also draws the broken wall edges (liners) and the rebar.

## Measurements

The longest frame at the first hit, with a cold shader cache. Other programs loaded the machine (Apple M1 Pro), so the absolute numbers are too high.

| Case | Before (ms) | After (ms) |
|---|---|---|
| House 22, wall | 10560 | 150 |
| House 18, wall | 1249 | 211 |
| House 16, crater | 25832 | 283 |

## Screenshots

The deployed game after the change.

![A rocket hole in the wall of house 22](img/2026-12-22-first-hit-freeze/house22-hole.jpg)

![A crater at the entrance of house 16](img/2026-12-22-first-hit-freeze/house16-crater.jpg)

## Known limits

- The warm-up with a cold shader cache takes about 14 s, before the change about 7 s, on the same loaded machine.
- House 14 still has one long frame at its first hit: [#23](https://github.com/edgarMeinart/kalkune-16/issues/23).
