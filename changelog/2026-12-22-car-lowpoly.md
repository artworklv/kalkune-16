# The Moskvich with a fifth of its triangles

Date: 2026-12-22. Pull request: [#55](https://github.com/edgarMeinart/kalkune-16/pull/55).

## What changes for the player

The car looks as before. It costs less to draw, and it loads faster.

## Changes

- `blender/build_car.py`: the source is now the high model of a bake. A light mesh is made from it (edge collapse, `SHARE` for each part), it takes the normals of the source, and the colours, the relief and the letters of the badges and the number plates go into the textures. The plates have 3.5 times more texels.
- A check of the build measures the distance from the source to the light mesh and fails above 4 mm.
- The normal map has 2048 px instead of 4096 px.
- `blender/build_props.py`: `save_maps` is a function of its own.
- No change of the code of the game, of the server or of the physics.

## Checks

| | Before | After |
|---|---|---|
| Triangles in the file (without the collision shell) | 98,750 | 20,292 |
| Vertices | 77,731 | 16,860 |
| Triangles drawn, nearer than 8 m | 42,476 | 16,001 |
| Triangles drawn, 8 to 25 m | 22,349 | 7,937 |
| Triangles drawn, farther than 25 m | 17,026 | 5,148 |
| `car.glb` | 9.1 MB | 5.9 MB |

Distance from the source to the light mesh: 0.17 mm on average, 2.8 mm for 99.9 % of the vertices, at most 4.3 mm (in the cabin). In the game: a dent in the nose and in the side, a door that flies off.

Before and after, from the same places:

![Before](img/2026-12-22-car-lowpoly/before-front.webp)
![After](img/2026-12-22-car-lowpoly/after-front.webp)
![Before](img/2026-12-22-car-lowpoly/before-rear.webp)
![After](img/2026-12-22-car-lowpoly/after-rear.webp)

Two dents and a lost door:

![Dent](img/2026-12-22-car-lowpoly/dent.webp)

## Known limits

- The frame rate was not measured: the browser of the checks draws one frame a second.
