#!/usr/bin/env python3
"""Checks blender/detail_plans.py: `python3 tools/test_detail_plans.py [synthetic count]`.

400 or more synthetic houses (all kinds, random windows and doors) and every house, apartment house, public and
industrial building of data/town/town.json with windows made by the rule of the placeholder houses. Each plan must have
no validator errors; the validator itself must see the damage in broken plans."""
import copy
import json
import multiprocessing
import os
import random
import sys
import time
from collections import Counter

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'blender'))
from detail_plans import HouseIn, Win, make_plan, validate  # noqa: E402

STOREY = {'house': 2.7, 'flats': 2.8, 'public': 4.0, 'industrial': 4.0}
PITCH = {'house': (2.8, 1.2, 1.3), 'flats': (3.0, 1.3, 1.4), 'public': (4.5, 2.4, 1.8), 'industrial': (4.5, 2.4, 1.8)}


def rule_windows(kind, L, W, storeys):
    pitch, w, hh = PITCH[kind]
    out = []
    for side, X in (('street', L), ('back', L), ('left', W), ('right', W)):
        n = max(1, round(X / pitch)) if X >= 2.4 else 0
        for k in range(storeys):
            for i in range(n):
                c = (i + 0.5) * X / n
                if side == 'street' and k == 0 and i == n // 2:
                    continue
                ww = min(w, X / n - 0.4)
                out.append(Win(side, k, c - ww / 2, c + ww / 2, 0.9, hh))
    return out


def town():
    kinds = {'house': 'house', 'apartments': 'flats', 'public': 'public', 'industrial': 'industrial'}
    out = []
    with open(os.path.join(ROOT, 'data/town/town.json')) as f:
        buildings = json.load(f)['buildings']
    for b in buildings:
        kind = kinds.get(b['type'])
        if not kind:
            continue
        L, W = b['rect'][3:]
        L, W = max(L, W), min(L, W)
        if kind == 'house' and b['id'] % 3 == 0:
            L, W = W, L                 # the gable to the street
        n = max(1, round(L / PITCH[kind][0]))
        doors = [('street', (n // 2 + 0.5) * L / n)] if kind != 'flats' else []
        out.append(HouseIn(b['id'], L, W, 0.2 if b['style'] == 'wall_wood' else 0.3, kind, b['levels'], STOREY[kind],
                           rule_windows(kind, L, W, b['levels']), doors))
    return out


def synthetic(i):
    rng = random.Random(i)
    kind = ('house', 'house', 'flats', 'public', 'industrial')[i % 5]
    L = rng.uniform(4, 80) if rng.random() < 0.4 else rng.uniform(4, 18)
    W = rng.uniform(3, 16)
    storeys = rng.randint(1, 5)
    wins = []
    for side, X in (('street', L), ('back', L), ('left', W), ('right', W)):
        for k in range(storeys):
            a = rng.uniform(0.4, 3)
            while True:
                w = rng.uniform(0.5, 2.4)
                if a + w > X - 0.4:
                    break
                if rng.random() < 0.8:
                    wins.append(Win(side, k, a, a + w, rng.uniform(0.6, 1.2), rng.uniform(0.8, 1.4)))
                a += w + rng.uniform(0.3, 3)
    doors = []
    for _ in range(rng.choice((0, 1, 1, 1, 2, 3))):
        side = rng.choice(('street', 'street', 'back', 'left', 'right'))
        doors.append((side, rng.uniform(0.8, (L if side in ('street', 'back') else W) - 0.8)))
    return HouseIn(100000 + i, L, W, rng.choice((0.2, 0.3)), kind, storeys, STOREY[kind], wins, doors)


def run(h):
    t = time.perf_counter()
    p = make_plan(h)
    dt = time.perf_counter() - t
    known = sum(w.src >= 0 for w in p.windows)
    levels = [w.floor for w in h.windows]
    return dict(bid=h.bid, kind=h.kind, size=(round(h.L, 1), round(h.W, 1), h.storeys), dt=dt, errors=p.errors, template=p.template,
                sealed=len(p.sealed), windows=sum(k not in p.sealed for k in levels), kept=known,
                moved=sum(w.src >= 0 and abs(w.a0 - h.windows[w.src].a0) + abs(w.a1 - h.windows[w.src].a1) > 0.01 for w in p.windows),
                street=sum(w.src >= 0 and w.side == 'street' and abs(w.a0 - h.windows[w.src].a0) + abs(w.a1 - h.windows[w.src].a1) > 0.01 for w in p.windows),
                added=len(p.windows) - known, closed=len(p.closed_doors),
                shift=[abs(w.a0 + w.a1 - h.windows[w.src].a0 - h.windows[w.src].a1) / 2 for w in p.windows if w.src >= 0 and w.side == 'street'],
                kinds=[r.kind for f in p.floors for r in f.rooms])


def report(name, houses, pool):
    t = time.perf_counter()
    rows = pool.map(run, houses, chunksize=4)
    wall = time.perf_counter() - t
    dts = sorted(r['dt'] for r in rows)
    bad = [r for r in rows if r['errors']]
    print(f'== {name}: {len(rows)} houses, {len(bad)} with errors, {wall:.0f} s; per house median {dts[len(dts) // 2]:.2f} s, '
          f'95 % {dts[int(len(dts) * 0.95)]:.2f} s, max {dts[-1]:.2f} s')
    for kind in ('house', 'flats', 'public', 'industrial'):
        rs = [r for r in rows if r['kind'] == kind]
        print(f'  {kind} {len(rs)}:', ', '.join(f'{k} {v}' for k, v in Counter(r['template'] for r in rs).most_common(12)))
    print('  rooms:', dict(Counter(k for r in rows for k in r['kinds']).most_common()))
    print('  windows given {}, kept {}, of them moved or narrowed {} (street {}), added {}; closed doors {}; houses with sealed storeys {}'.format(
        *(sum(r[k] for r in rows) for k in ('windows', 'kept', 'moved', 'street', 'added', 'closed')), sum(r['sealed'] > 0 for r in rows)))
    sh = sorted(x for r in rows for x in r['shift'])
    print(f'  street windows {len(sh)}: over 0.1 m from their place {sum(x > 0.1 for x in sh)}, over 0.4 m {sum(x > 0.4 for x in sh)}')
    print('  sealed:', ', '.join(f"{r['bid']} {r['size']}" for r in rows if r['sealed'])[:400])
    for r in bad[:12]:
        print('  BAD', r['bid'], r['kind'], r['size'], r['template'], r['errors'][:3])
    return bad


def test_validator():
    """The validator reports each kind of damage."""
    h = HouseIn(7, 11, 8.5, 0.3, 'house', 2, 2.7, rule_windows('house', 11, 8.5, 2), [('street', 5.5)])
    p = make_plan(h)
    assert not p.errors, p.errors

    def broken(change, word):
        q = copy.deepcopy(p)
        change(q)
        e = validate(q, h)
        assert any(word in x for x in e), (word, e)

    def drop_door(q):
        # a leaf of the door tree: only its room is cut off
        d = q.floors[0].doors.pop(next(i for i, d in enumerate(q.floors[0].doors) if d.kind == 'inner'))
        for w in q.floors[0].walls:
            w.holes = [o for o in w.holes if abs(o[0] - d.span[0]) > 1e-6]

    broken(drop_door, 'no way to room')
    broken(lambda q: setattr(q.floors[0].rooms[1], 'u1', q.floors[0].rooms[1].u1 - 0.05), 'cover')
    broken(lambda q: setattr(q.floors[0].rooms[1], 'u0', q.floors[0].rooms[1].u0 - 0.05), 'cell')
    broken(lambda q: q.floors[1].windows.clear(), 'has no window')
    broken(lambda q: setattr(q.floors[0].windows[0], 'a0', q.floors[0].windows[0].a0 - 3), 'not clear of the walls')
    broken(lambda q: q.floors[0].stairs.clear(), 'no way to room')
    broken(lambda q: setattr(q.floors[0].stairs[0], 'opening', (0, 0, 0, 0)), 'over the tread')


def test_same():
    h = synthetic(3)
    assert make_plan(h) == make_plan(copy.deepcopy(h))


def test_hero():
    rooms = [dict(name='Вестибюль', kind='hall', u0=0, v0=0, u1=4, v1=5), dict(name='Зал', kind='shop', u0=4, v0=0, u1=14, v1=9),
             dict(name='Кабинет', kind='office', u0=0, v0=5, u1=4, v1=9)]
    h = HouseIn(1, 14, 9, 0.3, 'public', 1, 3.3, rule_windows('public', 14, 9, 1), [('street', 2)], dict(floors=[dict(level=0, rooms=rooms)]))
    p = make_plan(h)
    assert not p.errors and len(p.floors[0].rooms) == 3, p.errors
    h.layout['floors'][0]['rooms'] = rooms[:2]
    assert any('no room covers' in e for e in make_plan(h).errors)
    stair = [dict(name='Лестница', kind='stair', u0=0, v0=0, u1=4, v1=9), dict(name='Зал', kind='shop', u0=4, v0=0, u1=14, v1=9)]
    h = HouseIn(1, 14, 9, 0.3, 'public', 2, 3.3, rule_windows('public', 14, 9, 2), [('street', 2)],
                dict(floors=[dict(level=k, rooms=stair) for k in (0, 1)]))
    p = make_plan(h)
    assert not p.errors and len(p.floors[0].stairs) == 1, p.errors


if __name__ == '__main__':
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    test_validator()
    test_same()
    test_hero()
    with multiprocessing.Pool() as pool:
        bad = report('synthetic', [synthetic(i) for i in range(n)], pool)
        bad += report('town', town(), pool)
    assert not bad, f'{len(bad)} houses with errors'
    print('ok')
