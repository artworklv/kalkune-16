#!/usr/bin/env python3
"""Explicit floor plans for the flats, the public houses and the works: the model draws, `detail_plans.validate` decides.

    uv run --no-project --with anthropic --with jsonschema python tools/street/hero.py z1-h01 [--only ID,...]

A plan that passes goes into `layout` of `data/detail/spec/<bid>.json`. The errors go back to the model at most
REPEATS times; after that the house keeps the template of `blender/detail_plans.py`.
"""
import argparse, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'blender')]
import api, route, schema  # noqa: E402
import detail_plans as plans  # noqa: E402

SPECS = os.path.join(ROOT, 'data', 'detail', 'spec')
STOREY = {'house': 2.7, 'flats': 2.8, 'public': 3.3, 'industrial': 4.0}
REPEATS = 2
SYSTEM = f"""You draw floor plans of real Soviet buildings in Kalkūni (Latvia) as they were used in 2011: series panel and brick blocks of flats, village shops, schools, offices, workshops.

Frame: metres; u runs along the street facade from left to right (seen from the street), v from the street facade (0) to the back. Rooms are rectangles between u0,v0 and u1,v1: the clear faces between walls.
- The rooms of a storey fill the whole inside of the outer walls. Between two rooms leave 0.12 m for a partition; 0.20 m between a flat and the stair hall or another flat; 0.24 m between two sections. No overlaps, no gaps wider than 0.45 m.
- Least clear sizes (area, width): {'; '.join(f'{k} {a} m2, {w} m' for k, (a, w) in plans.MINIMA.items())}.
- Rooms of the kinds {', '.join(plans.DAYLIGHT)} need a window on their outer wall. A partition keeps {plans.WIN_GAP} m from the opening of a window.
- Every room is reached from the street door through `doors`; a door needs {plans.NEED:.2f} m of shared wall. Do not reach a flat through another flat, or a room through a bath.
- More than one storey: each section has a room of kind `stair` at the same place on all storeys, at least 2.8 x 5.4 m for flats, with the street door on level 0.
- Flats of one stair hall: 2 to 4 for each storey, each with a hall, a kitchen, a bath and 1-3 rooms; `flat` numbers them on the storey, -1 is the stair hall. Other buildings: `flat` 0, `section` 0.
- A public or industrial building: a shop or workshop hall, an office, a corridor, a bath, a store. Name the rooms in Russian for what they were in this building.
- Give storeys with the same plan once, with all their `levels`."""


def spans(spec, side, u, w):
    """The opening of width w at the fraction u (left to right from outside) in the frame of detail_plans."""
    length = spec['length'] if side in ('street', 'back') else spec['width']
    a = (u if side in ('street', 'right') else 1 - u) * length
    return a - w / 2, a + w / 2


def house_in(spec, layout=None):
    kind = spec['kind']
    wins = [plans.Win(f['side'], w['floor'], *spans(spec, f['side'], w['u'], w['w']), w['sill'], w['h'])
            for f in spec['facades'] for w in f['win'] if w['floor'] < spec['storeys']]
    doors = [(f['side'], sum(spans(spec, f['side'], f['door']['u'], 0)) / 2) for f in spec['facades'] if f['door']]
    return plans.HouseIn(spec['id'], spec['length'], spec['width'], 0.20 if spec['wall']['mat'] in ('boards_h', 'boards_v', 'log') else 0.30,
                         kind, spec['storeys'], STOREY[kind], wins, doors, layout)


def question(spec, h):
    rows = [f'{w.side} level {w.floor}: {w.a0:.2f}-{w.a1:.2f}' for w in h.windows]
    return (f'Building: {spec["addr"] or "no address"}, kind {spec["kind"]}, {spec["storeys"]} storeys of {h.storey_h} m, {spec["entrances"]} street entrances.\n'
            f'Outside {h.L:.2f} (u) x {h.W:.2f} m (v); outer walls {h.t_out} m: the inside is u {h.t_out:.2f}-{h.L - h.t_out:.2f}, v {h.t_out:.2f}-{h.W - h.t_out:.2f}.\n'
            f'Street doors (side, position): {[(s, round(a, 2)) for s, a in h.doors]}\nWindows (u on street and back, v on left and right):\n' + '\n'.join(rows))


def unroll(answer, storeys):
    floors = {lv: {'level': lv, 'rooms': f['rooms'], 'doors': f['doors']} for f in answer['floors'] for lv in f['levels'] if lv < storeys}
    return {'floors': [floors[k] for k in sorted(floors)]}


def check(spec, layout):
    if len(layout['floors']) != spec['storeys']:
        return [f'plans for {len(layout["floors"])} storeys, the building has {spec["storeys"]}']
    n = [len(f['rooms']) for f in layout['floors']]
    bad = [f'level {f["level"]}: door {d} names a room that does not exist' for f, k in zip(layout['floors'], n) for d in f['doors'] if max(d) >= k or min(d) < -1]
    return bad or plans.make_plan(house_in(spec, layout)).errors


def draw(client, block, spec):
    """(layout or None, the last errors)"""
    talk, errors = [{'role': 'user', 'content': question(spec, house_in(spec))}], []
    for _ in range(1 + REPEATS):
        answer = schema.clamp(client.ask(api.request(api.HERO, SYSTEM, talk, 24000, schema.HERO_ANSWER, 'medium'), block, 'hero'), schema.HERO_ANSWER)
        layout = unroll(answer, spec['storeys'])
        errors = check(spec, layout)
        if not errors:
            return layout, []
        talk += [{'role': 'assistant', 'content': json.dumps(answer, ensure_ascii=False)},
                 {'role': 'user', 'content': 'The validator refuses this plan. Correct it and give the whole plan again:\n' + '\n'.join(errors[:25])}]
    return None, errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('block')
    ap.add_argument('--only')
    a = ap.parse_args()
    block = next(b for b in json.load(open(route.BLOCKS, encoding='utf-8'))['blocks'] if b['id'] == a.block)
    client = api.Api()
    for bid in [int(v) for v in a.only.split(',')] if a.only else block['houses']:
        path = os.path.join(SPECS, f'{bid}.json')
        spec = json.load(open(path, encoding='utf-8'))
        if spec['kind'] == 'house':
            continue
        try:
            layout, errors = draw(client, a.block, spec)
        except (api.Refused, ValueError) as e:
            layout, errors = None, [str(e)]
        spec.pop('layout', None)
        if layout:
            spec['layout'] = layout
        if bad := schema.errors(spec, schema.SPEC):
            sys.exit('\n'.join(bad))
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(spec, f, ensure_ascii=False, indent=1)
            f.write('\n')
        print(f'{bid}: ' + (f'layout with {sum(len(q["rooms"]) for q in layout["floors"])} rooms' if layout else f'template ({"; ".join(errors[:3])})'))
    print(f'ledger: block ${client.spent(a.block):.4f}, total ${client.spent():.4f}')


if __name__ == '__main__':
    main()
