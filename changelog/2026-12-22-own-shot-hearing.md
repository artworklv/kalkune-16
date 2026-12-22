# The own shots no longer dull the hearing

Date: 2026-12-22. Pull request: [#41](https://github.com/edgarMeinart/kalkune-16/pull/41).

## What changes for the player

After your own shot, from the RPG-7 or from a gun, you hear the game as before the shot. The blast of your own rocket does not dull your hearing and does not make your ears ring.

The other players hear as before: a shot of another player within 5 m, the blast of the rocket of another player and each C4 blast still dull the hearing.

## Cause

Each own shot called `deafen` in `web/src/audio.js`: a low-pass and a lower volume for some seconds, 2.5 times stronger in a room. The RPG-7 had the largest step (0.35), and in a room it also made the ears ring.

## Changes

- `web/src/audio.js`: the own shot does not call `deafen`; `blast` has the parameter `own`, which leaves the ears clear.
- `web/src/game.js`: the blast of a rocket tells `audio.blast` if the rocket is the own one.
- `README.md`, `AGENTS.md`: the new rule of the hearing.

## Measurements

In the page with a local server: the largest `k16.audio.state().deaf` (0 = clear, 1 = fully dull) after each sound.

| Sound | Dulling |
|---|---|
| Own AK-74M, a burst of 11 shots in the yard | 0 |
| Own AK-74M, a burst of 10 shots in a room | 0 |
| Own RPG-7, the launch in a room | 0 |
| Blast of the own rocket at 8 m (local event) | 0.002 (the rest of the sound before it) |
| AK-74M of another player at 1 m (local event) | 0.029 |
| Blast of the rocket of another player at 8 m (local event) | 0.475 |
| C4 blast at 15 m (local event) | 0.477 |

`bun run build` passes.

## Screenshots

No screenshots: the change is not visible.

## Known limits

- The own C4 still dulls the hearing.
