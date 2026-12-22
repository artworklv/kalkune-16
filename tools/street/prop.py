#!/usr/bin/env python3
"""Lets the model write one unique object as `blender/detail_props/<name>.py` with `build(g, k)`, and checks it before use.

    uv run --no-project --with anthropic --with shapely --with jsonschema python tools/street/prop.py bus_stop z1-h01 \\
        "A Soviet bus stop: 3 walls of silicate brick, a concrete roof slab, a bench of boards"
    ... prop.py --check blender/detail_props/bus_stop.py       the checks only, no API

The code of the model never runs with the rights of this process: an AST check (no import, no names outside a list, no
underscore attributes), then a child process with a time limit and without builtins. The checks of the shape: at most
TRIANGLES, on the ground, no two faces in one plane that overlap.
"""
import argparse, ast, json, math, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
PROPS = os.path.join(ROOT, 'blender', 'detail_props')
TRIANGLES, REPEATS = 3000, 2
MATERIALS = ('st_wood st_metal st_concrete st_brick st_mesh st_wire ex_brick_red ex_brick_silicate ex_plaster ex_plaster_worn ex_panel ex_boards_h '
             'ex_boards_v ex_trim ex_metal ex_roof_slate ex_roof_metal ex_roof_felt ex_concrete').split()
BUILTINS = {n: __builtins__[n] if isinstance(__builtins__, dict) else getattr(__builtins__, n) for n in
            'abs enumerate float int len list max min range reversed round sorted sum tuple zip dict set bool'.split()}
SYSTEM = f"""You write one low-poly object for a game that shows Kalkūni, Latvia, in 2011 with the spirit of the USSR.
Answer with Python source: one function `def build(g, k):`, helper functions beside it are allowed.

Primitives (metres, z up, origin on the ground in the middle of the object, the front looks to -y):
- k.box(g, x0, x1, y0, y1, z0, z1, mat, skip=()) - skip: the faces that nobody can see, of '-x','+x','-y','+y','-z','+z'
- k.beam(g, (x,y,z), (x,y,z), w, h, mat) - a bar with the section w x h between two points
- k.cylinder(g, cx, cy, z0, z1, r, mat, n=12) - upright
- g.poly([(x,y,z), ...], mat, nh=None) - a flat face; nh = a vector on its outer side
`mat` is one of: {', '.join(MATERIALS)}
`math` is there. No import, no names with an underscore at the start, no files, no random numbers.

Rules
- At most {TRIANGLES} triangles, better below 1000. Real sizes. Lowest point at z = 0 (feet may go down to -0.3).
- Two faces must never lie in the same plane and overlap, also not back to back with different materials: that flickers. Let a part end 1 cm inside the other part or stand 1 cm out of it. Skip hidden faces.
- Every part touches another part or the ground.
- Wear and small signs of use make it real: a bent post, a missing board, a step. No text, no brands."""


class Shape:
    """Records the faces with the primitives of `blender/build_k16.py` (the same arguments), without Blender."""

    def __init__(self):
        self.faces = []

    def poly(self, pts, mat, nh=None, uv=None, ln=None):
        if mat not in MATERIALS:
            raise ValueError(f'unknown material {mat}')
        self.faces.append(([tuple(float(c) for c in p) for p in pts], mat))


class Kit:
    @staticmethod
    def box(g, x0, x1, y0, y1, z0, z1, mat, skip=()):
        if x1 - x0 < 1e-3 or y1 - y0 < 1e-3 or z1 - z0 < 1e-3:
            raise ValueError(f'box without a size: {x0} {x1} {y0} {y1} {z0} {z1}')
        c = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        for name, idx in {'-z': (0, 3, 2, 1), '+z': (4, 5, 6, 7), '-y': (0, 1, 5, 4), '+y': (2, 3, 7, 6), '-x': (3, 0, 4, 7), '+x': (1, 2, 6, 5)}.items():
            if name not in skip:
                g.poly([c[i] for i in idx], mat)

    @staticmethod
    def beam(g, p0, p1, w, h, mat):
        d = [b - a for a, b in zip(p0, p1)]
        n = math.hypot(*d)
        if n < 1e-3:
            raise ValueError('beam without a length')
        d = [v / n for v in d]
        s = [d[1], -d[0], 0.0]
        m = math.hypot(*s)
        s = [v / m for v in s] if m > 1e-6 else [1.0, 0.0, 0.0]
        u = [s[1] * d[2] - s[2] * d[1], s[2] * d[0] - s[0] * d[2], s[0] * d[1] - s[1] * d[0]]
        c = [[p[i] + s[i] * a * w / 2 + u[i] * b * h / 2 for i in range(3)] for p in (p0, p1) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for idx in ((0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            g.poly([c[i] for i in idx], mat)

    @staticmethod
    def cylinder(g, cx, cy, z0, z1, r, mat, n=12):
        p = [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]
        for a, b in zip(p, p[1:] + p[:1]):
            g.poly([(*a, z0), (*b, z0), (*b, z1), (*a, z1)], mat)
        g.poly([(*q, z1) for q in p], mat)
        g.poly([(*q, z0) for q in p], mat)


def lint(code):
    """What the source must not have."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f'syntax: {e}']
    bad = []
    own = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    own |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} | {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)}
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.ClassDef, ast.AsyncFunctionDef, ast.With, ast.Try, ast.Delete)):
            bad.append(f'line {n.lineno}: {type(n).__name__} is not allowed')
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in own and n.id not in BUILTINS and n.id != 'math':
            bad.append(f'line {n.lineno}: the name {n.id} is not allowed')
        elif isinstance(n, (ast.Name, ast.Attribute, ast.FunctionDef)) and (getattr(n, 'id', None) or getattr(n, 'attr', None) or getattr(n, 'name', '')).startswith('_'):
            bad.append(f'line {n.lineno}: a name with an underscore at the start')
        elif isinstance(n, ast.Attribute) and n.attr in ('format', 'format_map', 'mro'):
            bad.append(f'line {n.lineno}: .{n.attr} is not allowed')
    for n in tree.body:
        doc = isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
        if not doc and not isinstance(n, (ast.FunctionDef, ast.Assign)):
            bad.append(f'line {n.lineno}: only functions and constants at the top level')
    if 'build' not in {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}:
        bad.append('no function build(g, k)')
    return bad


def run(code):
    """In the child process: the faces of the object as JSON."""
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (2 ** 30, 2 ** 30))
    resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
    resource.setrlimit(resource.RLIMIT_NOFILE, (3, 3))
    space, g = {'__builtins__': BUILTINS, 'math': math}, Shape()
    exec(compile(code, 'prop', 'exec'), space)
    space['build'](g, Kit)
    print(json.dumps(g.faces))


def shape_errors(faces):
    from shapely.geometry import Polygon
    bad = []
    tris = sum(len(p) - 2 for p, _ in faces)
    if not faces or tris > TRIANGLES:
        bad.append(f'{tris} triangles, the limit is {TRIANGLES}')
    low = min((q[2] for p, _ in faces for q in p), default=0)
    if not -0.3 <= low <= 0.02:
        bad.append(f'the lowest point is at z = {low:.2f}, not on the ground')
    planes = {}
    for k, (p, mat) in enumerate(faces):
        n = [sum((a[i] - b[i]) * (a[j] + b[j]) for a, b in zip(p, p[1:] + p[:1])) for i, j in ((1, 2), (2, 0), (0, 1))]
        ln = math.hypot(*n)
        if ln < 1e-7:
            bad.append(f'face {k} ({mat}) has no area: {p}')
            continue
        n = [v / ln for v in n]
        lead = next(v for v in n if abs(v) > 1e-3)
        n = [v if lead > 0 else -v for v in n]              # both sides of a plane count as one plane
        d = sum(a * b for a, b in zip(n, p[0]))
        if any(abs(sum(a * b for a, b in zip(n, q)) - d) > 5e-3 for q in p):
            bad.append(f'face {k} ({mat}) is not flat')
        axis = max(range(3), key=lambda i: abs(n[i]))
        keep = [i for i in range(3) if i != axis]
        scale = 1 / abs(n[axis])
        flat = Polygon([[q[i] for i in keep] for q in p]).buffer(0)
        planes.setdefault((*[round(v, 2) for v in n], axis), []).append((d, flat, scale, k, mat, p))
    for rows in planes.values():
        rows.sort(key=lambda r: r[0])
        for i, a in enumerate(rows):
            for b in rows[i + 1:]:
                if b[0] - a[0] > 3e-3:
                    break
                if a[1].intersection(b[1]).area * a[2] > 1e-4:
                    mid = [round(sum(q[i] for q in b[5]) / len(b[5]), 2) for i in range(3)]
                    bad.append(f'faces {a[3]} ({a[4]}) and {b[3]} ({b[4]}) overlap in one plane near {mid}')
    return bad


def check(code):
    """(errors, triangles)"""
    if bad := lint(code):
        return bad, 0
    try:
        r = subprocess.run([sys.executable, '-I', os.path.abspath(__file__), '--run'], input=code, capture_output=True, text=True, timeout=20, env={})
    except subprocess.TimeoutExpired:
        return ['build() does not end'], 0
    if r.returncode:
        return [r.stderr.strip().splitlines()[-1] if r.stderr.strip() else f'exit {r.returncode}'], 0
    faces = json.loads(r.stdout)
    return shape_errors(faces), sum(len(p) - 2 for p, _ in faces)


def main():
    if sys.argv[1:] == ['--run']:
        return run(sys.stdin.read())
    ap = argparse.ArgumentParser()
    ap.add_argument('--check')
    ap.add_argument('name', nargs='?')
    ap.add_argument('block', nargs='?')
    ap.add_argument('what', nargs='?')
    a = ap.parse_args()
    if a.check:
        code = open(a.check, encoding='utf-8').read().split('import math\n', 1)[-1]
        errors, tris = check(code)
        print('\n'.join(errors) or f'good, {tris} triangles')
        sys.exit(bool(errors))
    if not a.what or not a.name.isidentifier():
        ap.error('give the name (an identifier), the block and the description')
    import api, schema
    client, talk = api.Api(), [{'role': 'user', 'content': f'Object: {a.name}. {a.what}'}]
    for _ in range(1 + REPEATS):
        code = client.ask(api.request(api.CODE, SYSTEM, talk, 16000, schema.PROP_ANSWER, 'medium'), a.block, 'prop')['code']
        errors, tris = check(code)
        if not errors:
            os.makedirs(PROPS, exist_ok=True)
            out = os.path.join(PROPS, f'{a.name}.py')
            with open(out, 'w', encoding='utf-8') as f:
                f.write(f'"""{a.what.strip()} (written by tools/street/prop.py, {tris} triangles)"""\nimport math\n\n\n{code.strip()}\n')
            print(f'{out}: {tris} triangles')
            break
        print('refused: ' + '; '.join(errors[:4]))
        talk += [{'role': 'assistant', 'content': json.dumps({'code': code})}, {'role': 'user', 'content': 'The checks refuse it. Correct it and give the whole source again:\n' + '\n'.join(errors[:20])}]
    else:
        sys.exit(f'{a.name}: no good version in {1 + REPEATS} tries')
    print(f'ledger: total ${client.spent():.4f}')


if __name__ == '__main__':
    main()
