# The garages can be destroyed

Date: 2026-12-22. Pull request: [#49](https://github.com/edgarMeinart/kalkune-16/pull/49). The server part: pull request #14 of the game server (deployed first; the messages do not change).

## What changes for the player

- A rocket (1.5 m) or C4 (4.5 m) makes a hole in the walls and the roofs of the 117 garages north of house 14. The player, bullets and debris pass through it.
- A leaf of a gate that the hole reaches flies off, falls and stays where it lies. A later blast near it throws it again.
- The shelves, the barrels and the lamp in the hole are gone; day light comes into a broken garage.
- The floors and the foot of each wall stay. "Restore the map" builds all garages again.

## Changes

- `blender/build_garages.py`: `plan`, the measures of the rows, in `gar.plan` of `k16_meta.json`. The model does not change.
- `web/src/plans.js`: `planG` with rules for turned rows. `web/src/destruction.js`: sloping roofs and wall tops, a cell size for the hole field, the height of the floor in the cell code.
- `web/src/garages.js`: the gates that fly off, the light of the day. `web/src/main.js`, `web/src/game.js`, `web/src/lights.js`: calls, collision, lamps.
- Server: a turned blast box for each garage.

## Checks

- With a local server: a rocket at a closed gate and one at an open gate each make a hole and tear off both leaves; after a new join the holes and the same 4 leaves are there; "Restore the map" clears all.
- Rockets at gates and walls of 5 rows (also a row turned by 43°), at the sectional gate and at a sloping roof; C4 in a box.
- Walk test: through the hole beside a gate 1.10 m into the garage; the wall and the closed gate next to it stop the player.
- The lamp grid in JavaScript and in the shader: 0 differences at 8192 points. No error in the console.
- Server: 85 tests pass, 2 of them new.

## Screenshots

Before, and after a rocket between two gates:

![Before: the row with closed gates](img/2026-12-22-garage-destruction/before.webp)
![After: a hole in the wall and the roof, two leaves on the ground](img/2026-12-22-garage-destruction/rocket.webp)

C4 in a garage, and a rocket hole in a roof:

![C4: three garages without walls](img/2026-12-22-garage-destruction/c4.webp)
![A hole in a roof](img/2026-12-22-garage-destruction/roof.webp)

## Known limits

- A roof that lost its walls does not fall (as in the houses).
- No craters at most garages: they are outside the crater map. The ramp, the fence and the shed do not break.
- The frame time was not measured: the test machine was busy with other programs.
