# Kalkūnes iela 16 — first person

Browser game: walk through the house from `Kalkuni16_plans.pdf` (4 sections, 60 flats, basement, 5 floors, attic).

## Play

```sh
cd web
bun install
bunx vite            # http://localhost:5173
```

WASD move, mouse look, Shift run, Space jump, C/Ctrl crouch, E door, M floor plan, W/S on the ladder at the 5th floor hatch.

## Rebuild the model

1. `python3 tools/extract_plan.py` — reads the vector plans (sheets 02–08), the entrance facade (sheet 10) and the 6 texture pairs (sheet 12) from the PDF into `data/plan.json` and `data/tex/`. Needs poppler (`pdftocairo`, `pdftotext`, `pdfimages`).
2. In Blender 5.3 with the Blender MCP add-on, run `blender/build_k16.py`
   (`exec(open(p).read(), {'__file__': p, '__name__': '__main__'})`), or headless: `blender -b -P blender/build_k16.py`.
   It writes `web/public/k16.glb` and `web/public/k16_meta.json`. `blender/Kalkuni16.blend` is the saved scene.

Weather and light (`web/src/autumn.js`): late October in Latgale, about 14:30. Overcast sky shader with the sun 15° above the horizon
in the south-west, sky reflections (IBL), haze, drizzle (R toggles it), wet facades with streaks and rising damp, puddles with rain rings,
yellowed lawn with fallen leaves, AgX tone mapping and a muted colour grade.

Sections A and B come from the detail plans; C and D are their mirrors (sheet notes "C и D зеркальны B и A").
The PDF takes the room split from the standard project (sheet 01). The model follows the real building instead
(`LAYOUTS` in `blender/build_k16.py`): in every entrance, facing the door straight ahead on the landing, the right flat
has 2 rooms, the flat straight ahead 1, the left flat 3. The 2-room and 1-room flats follow the owner's plans "2А" and "1"
(`WEST_FLATS`). The 2-room flat fills the bay west of the stairs: from the landing door a hall runs along the bearing wall,
with a door to room 1 (entrance facade) and a door to room 2 (behind room 1, up to the rear facade) side by side; the bathroom is
opposite, and a short leg past it leads to the kitchen on the entrance facade. The 1-room flat is behind the stairs: hall
at the door, bathroom and kitchen (rear facade) one behind the other on the east, the room with the rear balcony on the
west, its door on the leg to the kitchen. The 3-room flat follows the owner's sketch (`THREE_ROOM`): it fills
the bay east of the stairs, full depth. From the landing door a corridor runs straight on along the bearing wall to room 3;
on the left at once are the toilet and the shower (two doors), then a short leg to the kitchen on the entrance facade;
room 3 is on the entrance side next to the kitchen; at the far end of the corridor, on the right, a door leads to room 1
at the rear, and room 2 is entered through room 1. Each entrance has two street doors under the canopy, the same way
round in all four entrances: seen from the street, the right door opens on the flight up to the 1st floor, the left door on
the flight down to the basement; a partition separates them.
Facade, plinth, inter-window inserts, balcony screens, entrance doors, stair windows and canopy use the PDF textures
(colour map as is, height map converted to a normal map). Interior finishes are procedural.
