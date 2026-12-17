# Kalkūnes iela 16 — first person

Browser game: walk through the house from `Kalkuni16_plans.pdf` (4 sections, 60 flats, basement, 5 floors, attic).

## Play

```sh
cd web
bun install
bunx vite            # http://localhost:5173
```

WASD move, mouse look, Shift run, Space jump, C/Ctrl crouch, E door, M floor plan, W/S on the ladder at the 5th floor hatch.

## Multiplayer

On entry the page asks for a name (`Играть`) or starts the spectator mode (`Только наблюдать`). The model is loaded and
the collision data is built only after this choice (`?debug` loads at once). Up to 100 players share
the house. A player starts on a stair landing with 100 HP and no weapon. Weapons (pistol, assault rifle, rifle, bazooka)
and armor vests lie in random flats; walk over one to take it. Left mouse button fires, 1–4 or the wheel select a weapon.
A dead player loses weapons and armor and returns after 5 s. The plan (M) and the minimap show the items of the floor.
A spectator flies through the walls (WASD, Space up, C down, Shift fast), is not visible and cannot shoot or open doors.

The server is the private repo `kalkune-16-server` (Rust, WebSocket), at `wss://k16.70-34-221-126.sslip.io/ws`.
`bunx vite` connects to `ws://127.0.0.1:8787/ws`; `?server=<ws url>` selects another server.
`web/src/net.js` is the link, `web/src/game.js` holds the players, weapons, items and the combat HUD.

## Rebuild the model

1. `python3 tools/extract_plan.py` — reads the vector plans (sheets 02–08), the entrance facade (sheet 10) and the 6 texture pairs (sheet 12) from the PDF into `data/plan.json` and `data/tex/`. Needs poppler (`pdftocairo`, `pdftotext`, `pdfimages`).
2. `python3 tools/fetch_assets.py` — downloads the photo textures and the models of the entrance and the site from Poly Haven (CC0) into `data/polyhaven/`.
3. In Blender 5.3 with the Blender MCP add-on, run `blender/build_k16.py`
   (`exec(open(p).read(), {'__file__': p, '__name__': '__main__'})`), or headless: `blender -b -P blender/build_k16.py`.
   It writes `web/public/k16.glb` and `web/public/k16_meta.json`. `blender/Kalkuni16.blend` is the saved scene.

## Sounds

`web/src/audio.js` plays the sound effects of `web/public/sfx/` (107 files, mono Ogg Vorbis, 1.6 MB, all CC0).
A sound of another player comes from its place. The page loads the sounds together with the model.

- Weapons: the shot of each weapon (pistol: Walther PPQ, assault rifle: AK-47, rifle: Mosin Nagant), the falling case, the
  click of an empty weapon, the launch, the flight and the blast of a rocket, a new weapon in the hand, a taken item.
- Bullets: the hit on a body, on a vest, on a wall, on wood, on glass and on metal (from the material of the model),
  falling plaster, a ricochet, the whiz of a bullet that passes near.
- Players: steps on concrete, wood, grass, wet ground and the ladder (from the floor finish; faster and louder in a run,
  quiet in a crouch), a jump, a landing, a crouch, pain, death.
- House: doors, and the rain (quiet and dull in the house; R stops it).

`python3 tools/fetch_sounds.py` makes the files again from Kenney, OpenGameArt and Freesound. Needs `ffmpeg`.
`web/public/sfx/LICENSE.txt` gives the source of each file. The files `glass_break`, `glass_shards`, `glass_crunch`,
`punch` and `ui_click` have no use yet: the game has no glass that breaks and no blow.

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
Facade, plinth, inter-window inserts, balcony screens and stair windows use the PDF textures
(colour map as is, height map converted to a normal map). Interior finishes are procedural.

The entrances follow the owner's photo of an entrance: the two street doors are beige board doors in a panel of
orange brick, the stair door with a wide casing, a house-number plate and a mat; the thin canopy has moss on top and a
galvanized edge on two galvanized pipe posts. In front of the porch a pad runs to the curb of the drive, with a manhole
on the right and a bench of three red-brown boards on concrete blocks on the left; on the right a light well with a
grating lies at the basement window, with weeds along the facade, and a bush stands on the left. The 1st-floor windows
next to the canopy have no inserts; the lowest stair window has one on each side. These parts and the lawn and drive use
Poly Haven photo textures and models (`PHOTO_TEX`, `entrance_yard` in `blender/build_k16.py`).
