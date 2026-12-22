# New trees with volume

Date: 2026-12-22. Pull request: [#29](https://github.com/edgarMeinart/kalkune-16/pull/29).

## What changes for the player

- A near tree has a trunk with bark, boughs and leaves on all sides. Before, a tree was 2 or 3 crossed flat pictures.
- The crowns are fuller. They keep the gold and copper colours of late October, and some leaves are still green.
- The trees move in the wind. The sun shines through the leaves when the player looks toward the sun.
- A far tree has a different picture from each side. It is a true view of the same model.
- The graphics menu has the new option "Объёмные деревья". It is on by default. When it is off, all trees are flat pictures.

The big willows at the pond and behind house 16 stay as they were. The places and the trunks of all trees also stay. The size of a crown differs from the old one by less than 4 %.

## How it works

The method is the one of SpeedTree, the tree system of TES IV: Oblivion. The project uses no file of that game. A Blender script makes all 8 kinds of trees. The bark comes from photos of Poly Haven (CC0).

### The build of the assets

```mermaid
flowchart TD
  photos[Bark photos] --> bark[Bark texture]
  leaves[Leaf shapes] --> twigs[Pictures of twigs]
  bones[Trunk and boughs] --> model[Tree model]
  twigs --> model
  bark --> model
  model --> geometry[trees.bin]
  model --> far[Pictures from 8 sides]
  model --> line[Tree line of the horizon]
  far --> textures[trees.glb]
  twigs --> textures
  bark --> textures
```

### The form of a tree in each frame

The game measures the distance from the camera to the middle of each tree.

```mermaid
flowchart TD
  start[Tree] --> crater{In a crater?}
  crater -- yes --> none[Draw nothing]
  crater -- no --> option{Option on?}
  option -- no --> flat[Flat picture]
  option -- yes --> scope{In the scope field?}
  scope -- yes --> half[Divide the distance by 2]
  scope -- no --> dist{Distance}
  half --> dist
  dist -- under 18 m --> full[Full bark and leaf cards]
  dist -- 18 to 40 m --> less[Simple bark and fewer, larger cards]
  dist -- 40 to 48 m --> both[Mix of the 2 forms]
  dist -- over 48 m --> flat
```

In the mix, each pixel shows only one of the 2 forms. A fixed dot pattern selects the form. Thus no tree is missing, and no tree shows twice.

### The turn of a leaf card

A leaf card is a small flat picture of a twig. The rule keeps the card from a view of its thin edge.

```mermaid
flowchart TD
  card[Leaf card] --> rank{Rank in the visible part?}
  rank -- no --> hide[Size 0]
  rank -- yes --> turn[Turn the card to the eye]
  turn --> wind[Rock the card in the wind]
  wind --> light[Compute light, shadow and fog at the corners]
  light --> draw[Draw the card]
```

From 10 m to 18 m, the visible part of the cards decreases from 100 % to 34 %. A card shrinks before it goes. Thus the player sees no sudden change.

### Why the new trees are not slower

- A far tree has 4 triangles.
- The corners of the cards carry the light and the fog. The pixels of a card read only one texture.
- The far trees stay in the memory of the graphics card. The game sends only the list of the near trees in each frame.
- Only the flat pictures cast shadows. The game does not draw the shadows again when the camera moves.

## Changed files

- `blender/build_trees.py`: makes the models, the twigs, the bark, the far pictures and the tree line.
- `web/src/trees.js`: draws the near trees, the far trees and their shadows.
- `web/src/vertexLight.js`: new. The grass and the trees share this light.
- `web/src/grass.js`, `web/src/main.js`, `web/index.html`: use the shared light and add the option.
- `web/public/trees.glb`, `web/public/trees/`, `web/public/town_parts.glb`: the new assets.
- `tools/fetch_assets.py`, `tools/assets.lock.json`, `tools/pack_glb.sh`: the bark photos and the pack step.

## Measurements

The best time of one frame from 128 samples, with the old and the new version in turn. The picture had 2400 × 1350 pixels on an Apple M1 Pro. Other programs loaded the machine, so the absolute numbers are too high.

| View | Before (ms) | After (ms) |
|---|---|---|
| Yard | 25.4 | 24.3 |
| Lawn | 30.7 | 28.6 |
| Park | 12.5 | 11.9 |
| Landing | 24.1 | 22.7 |
| Forest | 13.0 | 8.9 |
| Scope | 94.9 | 94.1 |

The row of the scope comes from a later run than the other rows. All rows are from before the merge with the garages and the new weapons.

The files of the trees have 9.2 MB. Before, they had 5.5 MB.

## Checks

- The build of the web page passes.
- Chrome and Firefox show the trees without an error.
- No new shader starts after the loading, also on a walk through the park.
- The brightness of the 2 forms differs by 3 % or less for each kind (mean of 8 directions).
- A trunk stops the player and a car.
- A crater removes its tree. A rebuild of the ground brings the tree back.
- The options for smoothing, ambient occlusion, grass and trees work without an error.
- Rain, fog, night, a flash and the view toward the sun look right.

## Screenshots

### Park

Before:

![The park with the old trees](img/2026-12-22-volume-trees/park-before.jpg)

After:

![The park with the new trees](img/2026-12-22-volume-trees/park-after.jpg)

### Forest at the fence

Before:

![The forest with the old trees](img/2026-12-22-volume-trees/forest-before.jpg)

After:

![The forest with the new trees](img/2026-12-22-volume-trees/forest-after.jpg)

### Lawn behind house 16

Before:

![The lawn with the old trees](img/2026-12-22-volume-trees/lawn-before.jpg)

After:

![The lawn with the new trees](img/2026-12-22-volume-trees/lawn-after.jpg)

### View toward the sun

![The new trees in front of the sun](img/2026-12-22-volume-trees/backlight-after.jpg)

### Renders of the models

The 8 kinds in Blender, each from 2 sides: birch, linden, maple, rowan, spruce, pine, lilac, willow.

![The 8 kinds of trees](img/2026-12-22-volume-trees/models.jpg)

The pictures of the twigs:

![A twig of each kind](img/2026-12-22-volume-trees/twigs.jpg)

## Known limits

- The noise of the measurement is larger than the difference in most views. The numbers show no loss, but they do not prove a gain, except in the forest.
- In the scope, a tree farther than about 96 m is a flat picture.
- Of the magnifying sights, only the PSO-1 had a test with the new trees.
- Bullets go through the trees, as before.
