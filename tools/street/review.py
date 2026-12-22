#!/usr/bin/env python3
"""Compares the renders of the built houses with the photos, corrects the specs, and says which houses are good.

    review.py z1-h01 --cameras      writes <workspace>/.street/renders/cameras_z1-h01.json: one camera for each photo
    review.py z1-h01 [--only ID,…]  sends the renders of --renders DIR (<workspace>/.street/renders) with their photos:
                                    <name>.png|webp|jpg, or <bid>_0_street.jpg of `build_detail.py --render DIR`

(run with `uv run --no-project --with anthropic --with pillow --with jsonschema python tools/street/…`)
A house is good with a score of 7 or more and no artifact. Else its fixes go into the spec, it is built again, and
reviewed once more. After ROUNDS rounds it gets `needs_review`. An artifact is never excused: exit code 1.
"""
import argparse, json, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(ROOT, 'tools')]
import api, route, schema  # noqa: E402
from geo import Frame  # noqa: E402

SPECS = os.path.join(ROOT, 'data', 'detail', 'spec')
PHOTOS = os.path.join(api.STREET, 'photos')
RENDERS = os.path.join(api.STREET, 'renders')
STATE = os.path.join(RENDERS, 'reviews.json')
GOOD, ROUNDS, EYE = 7, 2, 2.5
LOCKED = {'id', 'addr', 'inferred', 'road', 'street_normal', 'length', 'width', 'photos', 'notes', 'needs_review', 'visible', 'layout'}
SYSTEM = """You compare a render of a 3D model with a street photo of the same real house, taken from the same point.
The model shows the late autumn of 2011. These differences are right and cost nothing: season, light, weather, people, cars, other houses, later insulation or fences in a newer photo, simple vegetation, the panels of the map program.

- `score`: 10 = the same house, 7 = a neighbour would recognise it, 4 = the right type only, 0 = another house. Look at the shape of the roof, the storeys, the number and rhythm of windows and doors, wall material and colours, chimneys, porch, fence.
- `artifacts`: errors of the model itself, with their place: flickering or striped overlapping surfaces, holes and gaps, floating or sunk parts, stretched or missing textures, parts inside each other, black faces. Only what you can see in the render; an empty list is normal.
- `fixes`: changes of the given spec that make the render more like the photo. JSON pointers into the spec, the value as JSON text. Do not change what you cannot see. No fix for vegetation or light. An empty list when nothing matters."""


def cameras(block, views):
    frame, out = Frame(), []
    for name, v in views.items():
        head = name.split('_')[0]
        if not v['visible'] or not head.isdigit() or int(head) not in block['houses']:
            continue
        x, z = frame.wgs_to_game(*v['pos'])
        far = [v['pos'][0] + math.cos(math.radians(v['heading'])) * 1e-3,
               v['pos'][1] + math.sin(math.radians(v['heading'])) * 1e-3 / math.cos(math.radians(v['pos'][0]))]
        fx, fz = frame.wgs_to_game(*far)
        ln = math.hypot(fx - x, fz - z)
        out.append({'name': name, 'bid': int(head), 'x': round(x, 2), 'z': round(z, 2), 'above_ground': EYE,
                    'dir': [round((fx - x) / ln, 4), round((fz - z) / ln, 4)], 'pitch': v['pitch'], 'vfov': v['fov'], 'size': [1365, 768]})
    return out


def render_of(folder, name):
    """(file, True when it is from the point of the photo). `build_detail.py --render` gives `<bid>_0_street.jpg` from its own point."""
    for e in ('png', 'webp', 'jpg'):
        if os.path.exists(p := os.path.join(folder, f'{name}.{e}')):
            return p, True
    p = os.path.join(folder, f'{name.split("_")[0]}_0_street.jpg')
    return (p, False) if name.endswith('_0') and os.path.exists(p) else None


def patch(spec, fixes):
    """The spec with the fixes that keep it valid, and the ones that do not."""
    refused = []
    for f in fixes:
        trial = json.loads(json.dumps(spec))
        keys = [k.replace('~1', '/').replace('~0', '~') for k in f['path'].strip('/').split('/')]
        try:
            if keys[0] in LOCKED:
                raise ValueError('measured')
            node = trial
            for k in keys[:-1]:
                node = node[int(k) if isinstance(node, list) else k]
            last = keys[-1]
            if f['op'] == 'remove':
                if isinstance(node, list):
                    node.pop(int(last))
                else:
                    node[last] = None
            else:
                value = json.loads(f['value'])
                old = node[last] if isinstance(node, dict) else None
                if isinstance(value, str) and isinstance(old, (int, float)):
                    value = json.loads(value)           # a number in quotes
                if isinstance(node, list):
                    node.insert(len(node) if last == '-' else int(last), value) if f['op'] == 'add' else node.__setitem__(int(last), value)
                else:
                    node[last] = value
            if bad := schema.errors(trial, schema.SPEC):
                raise ValueError(bad[0])
            spec = trial
        except (LookupError, ValueError, TypeError) as e:
            refused.append(f'{f["path"]}: {e}')
    return spec, refused


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('block')
    ap.add_argument('--cameras', action='store_true')
    ap.add_argument('--only')
    ap.add_argument('--renders', default=RENDERS)
    a = ap.parse_args()
    block = next(b for b in json.load(open(route.BLOCKS, encoding='utf-8'))['blocks'] if b['id'] == a.block)
    views = json.load(open(os.path.join(PHOTOS, 'index.json'), encoding='utf-8'))['views']
    os.makedirs(RENDERS, exist_ok=True)
    if a.cameras:
        rows, out = cameras(block, views), os.path.join(RENDERS, f'cameras_{a.block}.json')
        json.dump(rows, open(out, 'w', encoding='utf-8'), indent=1)
        print(f'{len(rows)} cameras -> {out}')
        return
    state = json.load(open(STATE, encoding='utf-8')) if os.path.exists(STATE) else {}
    ask, specs = {}, {}
    for bid in [int(v) for v in a.only.split(',')] if a.only else block['houses']:
        spec = json.load(open(os.path.join(SPECS, f'{bid}.json'), encoding='utf-8'))
        shots = [(v, r) for n, v in sorted(views.items()) if n.split('_')[0] == str(bid) and v['visible'] and (r := render_of(a.renders, n))]
        if spec['inferred'] or not shots or state.get(str(bid), {}).get('good') or state.get(str(bid), {}).get('round', 0) >= ROUNDS:
            continue
        specs[bid] = spec
        content = [{'type': 'text', 'text': 'Spec of the model:\n' + json.dumps({k: v for k, v in spec.items() if k not in LOCKED}, ensure_ascii=False)}]
        for v, r in shots:
            content += [{'type': 'text', 'text': f'Photo of {v["date"]}:'}, api.picture(os.path.join(PHOTOS, v['file'])),
                        {'type': 'text', 'text': 'Render from the same point:' if r[1] else 'Render from the street, from another distance and angle:'}, api.picture(r[0])]
        ask[f'v{bid}'] = api.request(api.SURVEY, SYSTEM, content, 6000, schema.REVIEW_ANSWER, 'low')
    answers = api.Api().batch(ask, a.block, 'review')
    for bid, spec in specs.items():
        r = answers.get(f'v{bid}')
        if not isinstance(r, dict):
            print(f'{bid}: no answer ({r})')
            continue
        r = schema.clamp(r, schema.REVIEW_ANSWER)
        was = state.get(str(bid), {'round': 0})
        good = r['score'] >= GOOD and not r['artifacts']
        now = {'round': was['round'] + 1, 'score': r['score'], 'artifacts': r['artifacts'], 'good': good}
        state[str(bid)] = now
        refused = []
        if not good:
            if now['round'] < ROUNDS:
                spec, refused = patch(spec, r['fixes'])
            else:
                spec['needs_review'] = True
            for fc in spec['facades']:            # a correction may name a window that is there already: two panes in one place
                fc['win'] = [w for k, w in enumerate(fc['win']) if not any(abs(w['u'] - q['u']) < 0.02 and w['floor'] == q['floor'] for q in fc['win'][:k])]
            with open(os.path.join(SPECS, f'{bid}.json'), 'w', encoding='utf-8') as f:
                json.dump(spec, f, ensure_ascii=False, indent=1)
                f.write('\n')
        json.dump(state, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(f'{bid}: {r["score"]}/10, round {now["round"]}, ' + ('good' if good else f'{len(r["fixes"]) - len(refused)} fixes') +
              ''.join(f'\n    ARTIFACT {q["what"]} ({q["where"]})' for q in r['artifacts']) + ''.join(f'\n    refused {q}' for q in refused))
    mine = {str(b): state[str(b)] for b in block['houses'] if str(b) in state}
    broken = [b for b, s in mine.items() if s['artifacts']]
    print(f'{sum(s["good"] for s in mine.values())} of {len(mine)} reviewed houses are good; with artifacts: {broken or "none"}; ledger total ${api.Api().spent():.4f}')
    sys.exit(bool(broken))


if __name__ == '__main__':
    main()
