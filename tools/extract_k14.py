"""Reads the plans of house 14 (Kalkūnes iela 14) from the owner's PDF, edition 02 of 21.12.2026
(`Kalkunes14_Plans.pdf`: sheets 03-07 = floors 1-5 at 1:125, sheet 10 = the basement at 1:125). Writes
data/k14/plan.json: the lines of each level in package metres, by the colour and the width of the line on the sheet.

Package coordinates (data/k14/AGENT.md, section 3): +X along the entrance facade to the right hand of a person who
looks at it from the street (0 = the left end), +Y into the house (0 = the entrance facade, 12.481 = the yard facade).

Kinds of lines (the legend of the sheets):
  WALL    the outer walls, the walls of the loggias and of the yard niche (dark, 3.02 pt)
  ZONE    the flat borders and the walls of the stair halls (brown, 2.09 pt)
  ROOM    the partitions (grey, 1.07 pt); in the basement also the walls of the cells
  DOOR    a door: its open leaf (a straight line from the hinge), then its arc (a polyline from the other end of
          the opening to the end of the leaf)
  WINDOW  the windows of the entrance facade (3 lines across the wall and 2 along it)
  REAR    the windows of the yard facade and of the loggias
  STAIR   the treads of the flights and their arrows
  LOGGIA  the front edge (rail) of a loggia

Needs PyMuPDF (`pip install pymupdf`). The system python3 has a broken numpy; use a virtual environment:
  uv venv /tmp/pdfenv && uv pip install -p /tmp/pdfenv pymupdf
  /tmp/pdfenv/bin/python tools/extract_k14.py [path to Kalkunes14_Plans.pdf]
"""
import json, os, sys

import pymupdf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PDF = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'data', 'k14', 'Kalkunes14_Plans.pdf')
OUT = os.path.join(ROOT, 'data', 'k14', 'plan.json')

LENGTH, DEPTH = 48.9, 12.481          # the body without the towers (sheet 02: 48 887 front, 48 924 rear; the model uses 48.9)
PAGES = {'F1': 2, 'F2': 3, 'F3': 4, 'F4': 5, 'F5': 6, 'B1': 9}       # page index (0-based) of each level
KINDS = {
    ((0.07, 0.18, 0.23), 3.02): 'WALL',
    ((0.6, 0.31, 0.18), 2.09): 'ZONE',
    ((0.33, 0.42, 0.45), 1.07): 'ROOM',
    ((0.67, 0.27, 0.11), 0.5): 'DOOR',
    ((0.19, 0.39, 0.54), 1.22): 'WINDOW',
    ((0.19, 0.39, 0.54), 0.95): 'REAR',
    ((0.27, 0.37, 0.42), 0.5): 'STAIR',
    ((0.56, 0.42, 0.21), 1.95): 'LOGGIA',
}


def rgb(c):
    return tuple(round(v, 2) for v in c or ())


def level(page):
    """The lines of one sheet in package metres. The frame of the sheet comes from its outer walls: the left end of
    the body is X 0, the yard face (the smallest y of a wall line on the page) is Y 12.481."""
    drawings = page.get_drawings()
    walls = [it for d in drawings if (rgb(d.get('color')), round(d.get('width') or 0, 2)) == ((0.07, 0.18, 0.23), 3.02)
             for it in d['items'] if it[0] == 'l']
    x0 = min(min(it[1].x, it[2].x) for it in walls)
    x1 = max(max(it[1].x, it[2].x) for it in walls)
    ymin = min(min(it[1].y, it[2].y) for it in walls)
    s = (x1 - x0) / LENGTH                         # points per metre (1:125 -> 22.68)
    y0 = ymin + DEPTH * s                          # the entrance facade
    X = lambda v: round((v - x0) / s, 3)
    Y = lambda v: round((y0 - v) / s, 3)
    out = {k: [] for k in KINDS.values()}
    for d in drawings:
        kind = KINDS.get((rgb(d.get('color')), round(d.get('width') or 0, 2)))
        if not kind:
            continue
        for it in d['items']:
            if it[0] != 'l':
                continue
            seg = [X(it[1].x), Y(it[1].y), X(it[2].x), Y(it[2].y)]
            # the plan only: no legend, scale bar or dimension line outside the house
            if min(seg[1], seg[3]) < -3.0 or max(seg[1], seg[3]) > DEPTH + 0.2 or min(seg[0], seg[2]) < -0.2 or max(seg[0], seg[2]) > LENGTH + 0.2:
                continue
            out[kind].append(seg)
    return dict(scale=round(s, 4), **out)


def main():
    doc = pymupdf.open(PDF)
    plan = dict(
        source='Kalkunes14_Plans.pdf, edition 02 of 21.12.2026 (the owner): sheets 03-07 and 10, 1:125',
        units='metres, package coordinates: +X along the entrance facade (to the right from the street), +Y into the house',
        length=LENGTH, depth=DEPTH,
        levels={lvl: level(doc[p]) for lvl, p in PAGES.items()},
    )
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(plan, fh, ensure_ascii=False, separators=(',', ':'))
    for lvl, d in plan['levels'].items():
        print(lvl, {k: len(v) for k, v in d.items() if isinstance(v, list)})


if __name__ == '__main__':
    main()
