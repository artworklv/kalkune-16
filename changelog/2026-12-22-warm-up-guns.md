# The loading prepares each gun and module

Date: 2026-12-22. Pull request: [#31](https://github.com/edgarMeinart/kalkune-16/pull/31).

## What changes for the player

On a slow computer the game could stop for a moment at the first look at a new gun or module. Now the loading draws each of them once. The guns look the same as before.

## Cause

- The warm-up of the loading ended after 15 s, also when it had not drawn all guns and modules.
- The model of the РПК-74М had vertex colours. Its painted versions needed 2 shader programs of their own, and the warm-up did not make them.

## Changes

- `web/src/main.js`: the warm-up goes on until each gun and module was drawn, at most 45 s.
- `web/src/actors.js`: the page removes the vertex colours of the gun models.
- `AGENTS.md`: the requirements of the arsenal have the numbers 60 to 62, its decision the number 92. The old numbers were in use.

## Measurements

| Case | Before | After |
|---|---|---|
| New shader programs at the first use of each gun with each module | 2 | 0 |

Without the breath sway, the sight line of each gun with each sight is within 0.003 of the middle of the screen (the edge is 1).

## Screenshots

![The РПК-74М after the change](img/2026-12-22-warm-up-guns/rpk74m.jpg)

## Known limits

- On a slow computer the loading can take longer than before.
