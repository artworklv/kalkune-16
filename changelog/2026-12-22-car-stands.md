# The cars of the yards drive again after a join

Date: 2026-12-22. Pull request: [#46](https://github.com/edgarMeinart/kalkune-16/pull/46).

## What changes for the player

A player took the driver seat, the engine ran, and the car did not move. Now it drives.

## Cause

Rapier gives a new body its mass only in the next physics step. At a join, the page makes the cars again (5 cars become 13), and the static ground under the yard cars is already built. Then the wait for the ground (`settling`) ends at once, and the car controller runs before the first step of the new body. With the mass 0 the velocity became `NaN`, and Rapier disabled the body for good, without a message.

The page got this fault when it simulated the cars at the join. The server gives a new car to the first player who joins, for example after a start of the server.

## Changes

- `web/src/vehicles.js`: `makeBody` computes the mass of the body at once (`recomputeMassPropertiesFromColliders`).

## Checks

The page with a local server that just started, 2 s of full throttle in each car:

| Case | Before | After |
|---|---|---|
| Bodies that Rapier disabled | 5 of 13 | 0 of 13 |
| Way of the 5 yard cars (m) | 0 | 7.2 to 7.5 |

No screenshots: the change is not visible.

## Known limits

- A car in a garage stops at its closed gate, as before.
