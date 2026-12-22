"""Writes `web/public/town_relief.bin`: the relief of the world map (key M, web/src/mapWorker.js).

Source: the ground grid of the territory `data/town/ground.json` + `ground.bin` (tools/extract_town_ground.py; LĢIA airborne
laser scan 2013-2019, CC BY 4.0). The client has no other heights of the whole territory: the tiles stream round the player.

    /Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13 tools/extract_map.py

File: little-endian int16. Header x0, z0, cell (game metres), nx, nz; then nx * nz heights in decimetres (LAS-2000.5),
row-major, z then x. A height is the mean of the cell x cell metres round its node.
"""
import json, os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOWN = os.path.join(ROOT, 'data', 'town')
OUT = os.path.join(ROOT, 'web', 'public', 'town_relief.bin')
X0, Z0, CELL, NX, NZ = -3944, -1968, 8, 833, 604


def main():
    g = json.load(open(os.path.join(TOWN, 'ground.json')))
    grid = np.memmap(os.path.join(TOWN, g['file']), '<i2', 'r', shape=(g['nz'], g['nx']))
    i, k = X0 - CELL // 2 - g['x0'], Z0 - CELL // 2 - g['z0']
    block = grid[k:k + NZ * CELL, i:i + NX * CELL].reshape(NZ, CELL, NX, CELL)
    metres = g['base'] + block.mean(axis=(1, 3), dtype=np.float64) / 100
    out = np.concatenate([np.array([X0, Z0, CELL, NX, NZ]), np.rint(metres * 10).ravel()]).astype('<i2')
    out.tofile(OUT)
    at = metres[round((8 - Z0) / CELL), round((32 - X0) / CELL)]
    print(f'{OUT}: {os.path.getsize(OUT)} bytes, {metres.min():.1f}..{metres.max():.1f} m, node (32, 8): {at:.1f} m')


main()
