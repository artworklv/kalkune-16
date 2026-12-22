# House 14: the walls of the loggias without noise

Date: 2026-12-22. Pull request: [#43](https://github.com/edgarMeinart/kalkune-16/pull/43).

## What changes for the player

- The brick side walls of the 2 end loggias of house 14 (sections S1 and S3, all floors) showed noise, at night in the colour of the lamp of the next room. Now they are plain brick.
- The same fault at other places of house 14 is gone too:
  - the lamp of the next room shone through the brick wall of the yard entrances;
  - the lamps of the basement shone through the plinth at the 2 ends of the house, with noise;
  - a window sash in the tower of section S1 lay on the edge of 2 light zones;
  - the lamps of the yard and the flashes of shots gave no light in the loggias.

## Cause

The textures and the geometry are correct: house 14 has no 2 faces of different materials in one plane. The fault was in the grid that tells which lamps shine on a point (cells of 10 cm).

- The loggias and the yard niches are cut into the box of the house. The grid took them for the inside of a wall, and the light of a room goes 2 cells into a wall.
- The faces of the end loggias lie exactly on the edge of 2 cells. The rounding of the GPU selected for each pixel the cell with the lamp or the cell without it.

## Changes

- `web/src/lights.js`: the loggias and the niches are open air in the grid (`openAir`); a surface of houses 18 and 14 reads the cell 5 mm in front of it (`FACE_K`); the body of house 14 that hides the yard lamps ends at the wall behind the loggias (`bodyEnd`); the light zone of the stair halls of house 14 goes 3 cm into the side walls.
- `AGENTS.md`: section 2f (decision 22) and section 8.

## Checks

A scan of 131 512 points on the faces of house 14 (without the furniture):

| Points | Before | After |
|---|---:|---:|
| Loggias: noise | 120 | 0 |
| Loggias: the light of a room on the wall | 60 | 0 |
| Yard entrances: the light of a room on the wall | 57 | 0 |
| Plinth: noise | 78 | 0 |
| Plinth: the light of the basement | 72 | 0 |
| Window sashes of the towers: noise | 16 | 0 |

- `k16.lights.checkCells(8192)` with 2 seeds: `differ` 0. `k16.lights.unpatched()`: empty.
- House 18 uses the same grid: 2 views at night look the same before and after.

## Screenshots

The night pictures are 2 times brighter than the game. The lamps of the rooms behind the walls are on.

| Before | After |
|---|---|
| ![Loggia S3 at night before](img/2026-12-22-k14-loggia-light/before-loggia.webp) | ![Loggia S3 at night after](img/2026-12-22-k14-loggia-light/after-loggia.webp) |
| ![Loggia S3 by day before](img/2026-12-22-k14-loggia-light/before-loggia-day.webp) | ![Loggia S3 by day after](img/2026-12-22-k14-loggia-light/after-loggia-day.webp) |
| ![Loggia S1 before](img/2026-12-22-k14-loggia-light/before-loggia_s1.webp) | ![Loggia S1 after](img/2026-12-22-k14-loggia-light/after-loggia_s1.webp) |
| ![Yard entrance before](img/2026-12-22-k14-loggia-light/before-niche.webp) | ![Yard entrance after](img/2026-12-22-k14-loggia-light/after-niche.webp) |
| ![From the yard before](img/2026-12-22-k14-loggia-light/before-yard.webp) | ![From the yard after](img/2026-12-22-k14-loggia-light/after-yard.webp) |

## Known limits

- The frame rate was not measured: other work used the computer. The shader has 1 more addition for each pixel and no new texture read.
- Some jambs of basement doors between the sections stay dark, as before: the light of the rooms does not reach them.
