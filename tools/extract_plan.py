"""Extract the vector floor plans and the entrance facade of Kalkuni16_plans.pdf into data/plan.json.

Coordinates are in metres, local to one 16 m section:
  x = 0..16 along the building (left to right on the sheet, seen from the entrance side),
  y = 0..9.8 from the entrance facade (axis of the outer wall) to the rear facade.
Sections A (end) and B (row) are taken from the detail plans; C and D are mirrors of B and A.
Requires poppler (pdftocairo, pdftotext).
"""
import json, re, subprocess, sys, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
PDF = ROOT / 'Kalkuni16_plans.pdf'
NUM = r'-?\d+(?:\.\d+)?'
DARK, PART, BLUE, RED, GREY, STAIR, ARROW = '8.627319%', '20.783997%', '13.33313%', '64.312744%', '40.783691%', '27.058411%', '2.351379%'
PAGES = {'B1': 2, 'F1': 3, 'F2': 4, 'F3': 5, 'F4': 6, 'F5': 7, 'AT': 8}


def svg_paths(page):
    svg = subprocess.run(['pdftocairo', '-svg', '-f', str(page), '-l', str(page), str(PDF), '-'], capture_output=True, text=True, check=True).stdout
    body = svg.split('</defs>', 1)[1]
    out = []
    for m in re.finditer(r'<path ([^>]*?)/>', body):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(1)))
        nums = [float(x) for x in re.findall(NUM, a.get('d', ''))]
        pts = list(zip(nums[0::2], nums[1::2]))
        t = a.get('transform', '')
        if t.startswith('matrix'):
            ma, mb, mc, md, me, mf = [float(x) for x in re.findall(NUM, t)]
            pts = [(ma * x + mc * y + me, mb * x + md * y + mf) for x, y in pts]
        if not pts:
            continue
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        out.append(dict(fill=a.get('fill', ''), stroke=a.get('stroke', ''), sw=float(a.get('stroke-width') or 0),
                        dash=a.get('stroke-dasharray', ''), x0=min(xs), y0=min(ys), x1=max(xs), y1=max(ys), n=len(pts)))
    return out


def words(page):
    txt = subprocess.run(['pdftotext', '-f', str(page), '-l', str(page), '-bbox', str(PDF), '-'], capture_output=True, text=True, check=True).stdout
    for m in re.finditer(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)<', txt):
        x0, y0, x1, y1 = map(float, m.groups()[:4])
        yield (x0 + x1) / 2, (y0 + y1) / 2, m.group(5)


def rgb_hex(s):
    v = [float(x) for x in re.findall(NUM, s)]
    return '#%02x%02x%02x' % tuple(round(c * 2.55) for c in v) if len(v) == 3 else None


def detail(paths, wordlist, xlo, xhi):
    region = [p for p in paths if xlo < p['x0'] and p['x1'] < xhi and p['y0'] > 440]
    dark = [p for p in region if p['stroke'].startswith('rgb(' + DARK)]
    wmax = max(p['sw'] for p in dark)
    ext = [p for p in dark if p['sw'] == wmax]
    X0, Y0 = min(p['x0'] for p in ext), min(p['y0'] for p in ext)
    S = (max(p['x1'] for p in ext) - X0) / 16.0
    r2 = lambda v: round(v, 2)
    box = lambda p: [r2((p['x0'] - X0) / S), r2((p['y0'] - Y0) / S), r2((p['x1'] - X0) / S), r2((p['y1'] - Y0) / S)]
    inside = lambda b: -1.2 < b[1] and b[3] < 11.0 and -0.3 < b[0] and b[2] < 16.3
    d = dict(walls=[], openings=[], flights=[], treads=[], arrows=[], balconies=[], rooms=[], shafts=[], supports=[], hatch=None, walkway=[], labels=[])
    for p in region:
        b = box(p)
        if not inside(b):
            continue
        rel = p['sw'] / S
        st, fill = p['stroke'], p['fill']
        line = p['n'] == 2
        on_ext = line and (abs(b[1]) < 0.02 and abs(b[3]) < 0.02 or abs(b[1] - 9.8) < 0.02 and abs(b[3] - 9.8) < 0.02 or abs(b[0]) < 0.02 and abs(b[2]) < 0.02)
        if st.startswith('rgb(' + DARK) and line and rel > 0.07:
            d['walls'].append(dict(box=b, t=round(rel, 2)))
        elif st.startswith('rgb(' + PART) and line:
            d['walls'].append(dict(box=b, t=round(rel, 2)))
        elif st.startswith('rgb(' + BLUE) and on_ext and rel > 0.04:
            d['openings'].append(dict(kind='window', box=b))
        elif st.startswith('rgb(' + RED) and on_ext and rel > 0.045:
            d['openings'].append(dict(kind='ext_door', box=b))
        elif st.startswith('rgb(' + RED) and line and p['dash'] and not on_ext:
            d['openings'].append(dict(kind='apt_door', box=b))
        elif st.startswith('rgb(' + GREY) and line and p['dash']:
            d['openings'].append(dict(kind='door', box=b))
        elif st.startswith('rgb(' + RED) and p['n'] == 5 and not p['dash']:
            d['balconies'].append(b)
        elif st.startswith('rgb(' + STAIR) and p['n'] == 5:
            d['flights'].append(b)
        elif st.startswith('rgb(' + STAIR) and line and rel < 0.02:
            d['treads'].append(b)
        elif st.startswith('rgb(' + ARROW) and line and rel > 0.034 and not p['dash']:
            d['arrows'].append(b)
        elif st.startswith('rgb(' + ARROW) and p['n'] == 5 and rel > 0.04:
            d['hatch'] = b
        elif st.startswith('rgb(' + ARROW) and p['dash']:
            d['walkway'].append(b[1])
        elif (not st or st == 'none') and fill.startswith('rgb') and p['n'] == 5:
            w, h = b[2] - b[0], b[3] - b[1]
            if w < 0.5 and h < 0.5:
                (d['shafts'] if w > 0.3 else d['supports']).append(b)
            elif not (w > 15 and h > 9):
                d['rooms'].append(dict(box=b, color=rgb_hex(fill)))
    for wx, wy, t in wordlist:
        x, y = r2((wx - X0) / S), r2((wy - Y0) / S)
        if xlo < wx < xhi and wy > 440 and -0.2 < x < 16.2 and -0.2 < y < 10.0 and not re.fullmatch(r'\d+,\d+', t):
            d['labels'].append(dict(x=x, y=y, text=t))
    return d


TEXTURES = ['stone', 'insert', 'screen', 'entrance_door', 'stair_window', 'canopy']


def extract_textures():
    """Sheet 12: six colour / height pairs, in reading order. Saved as data/tex/<name>_color.png and <name>_height.png."""
    tex = ROOT / 'data' / 'tex'
    tex.mkdir(parents=True, exist_ok=True)
    tmp = tex / '_raw'
    subprocess.run(['pdfimages', '-png', '-f', '12', '-l', '12', str(PDF), str(tmp)], check=True)
    raw = sorted(tex.glob('_raw-*.png'))
    assert len(raw) == 2 * len(TEXTURES), raw
    for i, name in enumerate(TEXTURES):
        raw[2 * i].rename(tex / f'{name}_color.png')
        raw[2 * i + 1].rename(tex / f'{name}_height.png')


def facade():
    """Entrance facade (page 10, upper drawing): vertical data for sections A and B."""
    paths = svg_paths(10)
    frame = max((p for p in paths if p['y1'] < 420), key=lambda p: (p['x1'] - p['x0']) * (p['y1'] - p['y0']))
    S = (frame['x1'] - frame['x0']) / 64.0
    z0 = next(y for x, y, t in words(10) if t == '±0,00' and y < 420)
    out = {}
    for sec, xo in (('A', 0.0), ('B', 16.0)):
        f = dict(inserts=[], stair_windows=[], windows=[], vents=[], basement_windows=[], canopy=None, posts=[], entrance=None, balcony_screens=[])
        for p in paths:
            if not (frame['y0'] - 1 <= p['y0'] and p['y1'] <= frame['y1'] + 1):
                continue
            x0, x1 = round((p['x0'] - frame['x0']) / S - xo, 2), round((p['x1'] - frame['x0']) / S - xo, 2)
            za, zb = round((z0 - p['y1']) / S, 2), round((z0 - p['y0']) / S, 2)
            if x0 < -0.05 or x1 > 16.05 or p['n'] != 5:
                continue
            fl, st = p['fill'], p['stroke']
            b = [x0, za, x1, zb]
            if fl.startswith('rgb(88.23'):
                f['inserts'].append(b)
            elif fl.startswith('rgb(20.78') and 'rgb(100%' in st:
                f['stair_windows'].append(b)
            elif fl.startswith('rgb(44.31') and 'rgb(100%' in st:
                f['windows'].append(b)
            elif fl.startswith('rgb(67.84') and 'rgb(100%' not in st and zb > 14:
                f['vents'].append(b)
            elif fl.startswith('rgb(36.47'):
                f['entrance'] = b
            elif fl.startswith('rgb(75.29'):
                f['balcony_screens'].append(b)
            elif fl.startswith('rgb(27.05'):
                if zb < 0 and za > -0.8:
                    f['basement_windows'].append(b)
                elif x1 - x0 > 3.2 and zb < 2:
                    f['canopy'] = b
                elif x1 - x0 < 0.2:
                    f['posts'].append(b)
        for k, v in f.items():
            if v and isinstance(v[0], list):
                v.sort()
        out[sec] = f
    return out


def main():
    plan = dict(units='m', section_length=16.0, depth=9.8, sections=['A', 'B', 'C', 'D'],
                mirror={'C': 'B', 'D': 'A'}, levels={}, facade=facade(),
                elevations={'ground': -0.96, 'entry': -0.90, 'B1': -2.40, 'F1': 0.0, 'F2': 2.8, 'F3': 5.6, 'F4': 8.4, 'F5': 11.2, 'AT': 14.0,
                            'roof_edge': 15.20, 'roof_mid': 15.06, 'parapet': 15.61})
    for lvl, page in PAGES.items():
        paths = svg_paths(page)
        wl = list(words(page))
        plan['levels'][lvl] = {'A': detail(paths, wl, 100, 600), 'B': detail(paths, wl, 600, 1100)}
    extract_textures()
    out = ROOT / 'data' / 'plan.json'
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(plan, ensure_ascii=False, indent=1))
    for lvl, secs in plan['levels'].items():
        for s, d in secs.items():
            print(lvl, s, {k: (len(v) if isinstance(v, list) else v) for k, v in d.items()})
    for s, f in plan['facade'].items():
        print('facade', s, {k: (len(v) if isinstance(v, list) else v) for k, v in f.items()})


if __name__ == '__main__':
    main()
