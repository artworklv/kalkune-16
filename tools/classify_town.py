#!/usr/bin/env python3
"""Gives each building of `data/town/town.json` its `type`, `levels`, `roof` and `style` (section 2j).

Runs with the system python3.
    classify_town.py            the rules; the ambiguous buildings keep `type: null`
    classify_town.py --batches  writes data/town/types/batch_<n>.json (150 ambiguous buildings each) for the subagents
    classify_town.py --merge    applies data/town/types/batch_<n>.answer.json ({id: type}); a building without an
                                answer becomes a `house`; then `levels`, `roof`, `style` for all
Types: apartments, house, garage, shed, industrial, public, retail, church.
"""
import collections, glob, hashlib, json, math, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from geo import GridIndex, centroid, min_rect  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOWN = os.path.join(ROOT, 'data', 'town', 'town.json')
TYPES = os.path.join(ROOT, 'data', 'town', 'types')
KINDS = ('apartments', 'house', 'garage', 'shed', 'industrial', 'public', 'retail', 'church')
BY_TAG = {
    'apartments': 'apartments', 'dormitory': 'apartments',
    'house': 'house', 'detached': 'house', 'semidetached_house': 'house', 'terrace': 'house', 'residential': 'house', 'farm': 'house',
    'garage': 'garage', 'garages': 'garage',
    'shed': 'shed', 'hut': 'shed', 'barn': 'shed', 'roof': 'shed', 'greenhouse': 'shed', 'cabin': 'shed',
    'industrial': 'industrial', 'warehouse': 'industrial', 'service': 'industrial', 'hangar': 'industrial',
    'school': 'public', 'kindergarten': 'public', 'hospital': 'public', 'public': 'public', 'civic': 'public',
    'government': 'public', 'office': 'public', 'university': 'public',
    'retail': 'retail', 'commercial': 'retail', 'supermarket': 'retail', 'kiosk': 'retail',
    'church': 'church', 'chapel': 'church', 'cathedral': 'church',
}
STOREY = {'apartments': 2.8, 'house': 2.7, 'shed': 2.7, 'garage': 2.7, 'industrial': 4.0, 'public': 4.0, 'retail': 4.0, 'church': 4.0}
WALLS = {
    'apartments': ['wall_panel', 'wall_brick', 'wall_silicate'],
    'house': ['wall_wood', 'wall_brick', 'wall_plaster', 'wall_silicate'],
    'shed': ['wall_wood', 'wall_silicate'],
    'garage': ['wall_silicate', 'wall_panel'],
    'industrial': ['wall_silicate', 'wall_plaster', 'wall_panel'],
    'retail': ['wall_silicate', 'wall_plaster', 'wall_panel'],
    'public': ['wall_silicate', 'wall_plaster', 'wall_panel'],
    'church': ['wall_plaster'],
}


def h01(*parts):
    d = hashlib.sha1(':'.join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(d[:4], 'little') / 2 ** 32


def levels_of(b, t):
    tl = b['tags'].get('building:levels')
    if tl:
        try:
            return max(1, min(9, int(round(float(tl.replace(',', '.'))))))
        except ValueError:
            pass
    if b['h'] is None:
        return 1 if t != 'apartments' else (3 if b['area'] > 400 else 2)
    extra = 1.5 if b['ridge'] else 0.5
    return max(1, min(9, int(round((b['h'] - extra) / STOREY[t]))))


def rule_type(b):
    t = BY_TAG.get(b['tags'].get('building', ''))
    if t:
        return t
    a, h = b['area'], b['h']
    lv = levels_of(b, 'house')
    if a < 40:
        return 'shed'
    if a < 70 and (h is None or h <= 3.5):
        return 'garage'
    if a < 260 and lv <= 2:
        return 'house'
    if a >= 260 and lv >= 3:
        return 'apartments'
    if a >= 600 and lv <= 2:
        return 'industrial'
    return None


def finish(b, t):
    b['type'] = t
    b['levels'] = levels_of(b, t)
    cx, cz, ang, lo, sh = min_rect(b['pts'])
    fit = b['area'] / max(1e-6, lo * sh)
    b['rect'] = [round(cx, 2), round(cz, 2), round(ang, 4), round(lo, 2), round(sh, 2)]
    gabled = (b['ridge'] or t in ('house', 'shed', 'church')) and fit >= 0.8
    if b['tags'].get('roof:shape') in ('flat',):
        gabled = False
    b['roof'] = 'gabled' if gabled else 'flat'
    walls = WALLS[t]
    b['style'] = walls[int(h01(b['id'], 'wall') * len(walls))]
    b['roof_mat'] = ('roof_slate' if h01(b['id'], 'roof') < 0.6 else 'roof_metal') if gabled else 'roof_felt'


def main():
    town = json.load(open(TOWN, encoding='utf-8'))
    blds = town['buildings']
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    answers = {}
    if mode == '--merge':
        for f in sorted(glob.glob(os.path.join(TYPES, 'batch_*.answer.json'))):
            for k, v in json.load(open(f, encoding='utf-8')).items():
                if v in KINDS:
                    answers[int(k)] = v
        print(f'answers: {len(answers)}')
    open_ = []
    for b in blds:
        t = answers.get(b['id']) or rule_type(b)
        if t is None and mode == '--merge':
            t = 'house'
        if t is None:
            b['type'] = None
            open_.append(b)
        else:
            finish(b, t)
    hist = collections.Counter(b['type'] for b in blds)
    print('types:', dict(hist))
    if mode == '--batches' and open_:
        os.makedirs(TYPES, exist_ok=True)
        idx = GridIndex(100)
        for b in blds:
            if b['type']:
                c = centroid(b['pts'])
                idx.add((c, b['type']), (c[0], c[1], c[0], c[1]))
        addrs = town['addresses']
        for n in range(0, len(open_), 150):
            rows = []
            for b in open_[n:n + 150]:
                c = centroid(b['pts'])
                near = sorted(idx.near(c[0] - 150, c[1] - 150, c[0] + 150, c[1] + 150), key=lambda it: math.hypot(it[0][0] - c[0], it[0][1] - c[1]))[:5]
                a = addrs[b['addr']] if b['addr'] is not None else None
                rc = min_rect(b['pts'])
                rows.append(dict(id=b['id'], area=b['area'], levels=levels_of(b, 'house'), h=b['h'], ridge=b['ridge'],
                                 aspect=round(rc[3] / max(0.1, rc[4]), 2),
                                 addr=a['std'] if a else None, place=a['place'] if a else None, tags=b['tags'],
                                 neighbours=[t for _, t in near]))
            doc = dict(question='Give each building one type of: apartments, house, garage, shed, industrial, public, retail, church. '
                                'The buildings are in Grīva (a suburb of Daugavpils, Latvia), Kalkūni, Randene and Laucese: '
                                'dwelling streets of one-family wooden or brick houses, some Soviet 5-storey blocks, garages, '
                                'sheds, a few schools, shops and workshops. Rule: a dwelling street of Grīva/Kalkūni: house unless '
                                'the footprint is large (>= 300 m²) and 3+ levels (then apartments). A large flat hall (>= 600 m², '
                                '1-2 levels) is industrial; a mid-size flat building on a main road may be retail; an address '
                                'without a street number (a farm name) is a house. Write data/town/types/batch_<n>.answer.json '
                                'as {"<id>": "<type>", ...} with every id of this file.',
                       batch=n // 150, rows=rows)
            json.dump(doc, open(os.path.join(TYPES, f'batch_{n // 150}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(f'{len(open_)} ambiguous buildings in {math.ceil(len(open_) / 150)} batches -> {TYPES}')
    elif open_:
        print(f'{len(open_)} ambiguous buildings (type null): run --batches, the subagents, then --merge')
    json.dump(town, open(TOWN, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('wrote', TOWN)


if __name__ == '__main__':
    main()
