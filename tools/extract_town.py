#!/usr/bin/env python3
"""Reads the map data of the territory (section 2j) and writes `data/town/town.json`.

Runs with the system python3 (stdlib only). Sources:
- OpenStreetMap through Overpass (roads, railways, level crossings, water, forest, trees, buildings), saved to
  `data/town/osm.json` (in git; `--refresh` queries again),
- the cadastre buildings of Daugavpils and Augšdaugavas novads (data.gov.lv, `data/town/cadastre/`, not in git),
- the address register VARIS (`data/town/varis/aw_eka.csv`, not in git).
The output is in the game frame (metres, 2 decimals). `extract_town_ground.py` adds the heights of the buildings,
`classify_town.py` the types.
"""
import csv, io, json, math, os, struct, sys, time, urllib.request, zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from geo import Frame, GridIndex, bbox, ccw, centroid, grow, inside, rect_ring_dist, ring_hits_rect, signed_area, simplify  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOWN = os.path.join(ROOT, 'data', 'town')
OSM_JSON = os.path.join(TOWN, 'osm.json')
OUT = os.path.join(TOWN, 'town.json')
CADASTRE = os.path.join(TOWN, 'cadastre')
VARIS = os.path.join(TOWN, 'varis')
PACKAGE = 'https://data.gov.lv/dati/api/3/action/package_show?id={id}'
CAD_NAMES = ('Daugavpils', 'Augšdaugavas novads')
EKA_URL = 'https://data.gov.lv/dati/dataset/6b06a7e8-dedf-4705-a47b-2a7c51177473/resource/a510737a-18ce-400f-ad4b-04fce5228272/download/aw_eka.csv'
OVERPASS = ('https://overpass-api.de/api/interpreter', 'https://overpass.kumi.systems/api/interpreter',
            'https://overpass.private.coffee/api/interpreter')

# the fence polygon (owner, 2026-12-21), WGS-84
POLY_WGS = [(55.86731714, 26.46506969), (55.84280405, 26.44062569), (55.82321072, 26.49389720),
            (55.86545728, 26.50715711), (55.87877778, 26.49613368), (55.88243726, 26.48404724)]
SITE = [-240.0, -240.0, 304.0, 240.0]              # GROUND of build_site.py: the modelled site stays as it is
TILE, TX0, TZ0, COLS, ROWS = 256, -4352, -2304, 29, 22
BUILT_MARGIN = 320.0                               # a tile is built when it is this near to the polygon
QUERY_MARGIN = 400.0

ROAD = {  # highway -> cls, width, curb, sidewalk default
    'motorway': ('main', 9.0, True, 'both'), 'trunk': ('main', 9.0, True, 'both'), 'primary': ('main', 9.0, True, 'both'),
    'secondary': ('main', 7.5, True, 'both'), 'tertiary': ('street', 6.5, True, None),
    'residential': ('street', 5.5, True, None), 'unclassified': ('street', 5.5, True, None),
    'living_street': ('street', 5.5, True, None), 'service': ('service', 4.0, False, None),
    'track': ('track', 3.5, False, None), 'path': ('path', 1.5, False, None), 'footway': ('path', 1.5, False, None),
    'cycleway': ('path', 2.5, False, None), 'pedestrian': ('path', 1.5, False, None), 'steps': ('path', 1.5, False, None),
}
UNPAVED = {'unpaved', 'gravel', 'ground', 'dirt', 'compacted', 'fine_gravel', 'sand', 'grass', 'earth', 'mud', 'pebblestone', 'woodchips'}
PAVED = {'asphalt', 'paved', 'concrete', 'paving_stones', 'concrete:plates', 'sett', 'cobblestone'}

F = Frame()
R2 = lambda v: round(v, 2)


def game(lat, lon):
    return F.wgs_to_game(lat, lon)


def wgs_poly(ring):
    return ' '.join(f'{lat:.7f} {lon:.7f}' for lat, lon in (F.game_to_wgs(x, z) for x, z in ring))


# ---------------------------------------------------------------- OpenStreetMap

def overpass(poly_game, refresh):
    if os.path.exists(OSM_JSON) and not refresh:
        return json.load(open(OSM_JSON, encoding='utf-8'))
    poly = wgs_poly(grow(poly_game, QUERY_MARGIN))
    p = f'(poly:"{poly}")'
    q = (f'[out:json][timeout:180];( way["highway"]{p}; way["railway"]{p}; node["railway"~"crossing"]{p}; '
         f'way["natural"="water"]{p}; relation["natural"="water"]{p}; way["waterway"]{p}; way["landuse"]{p}; '
         f'way["natural"~"wood|scrub|tree_row"]{p}; node["natural"="tree"]{p}; way["building"]{p}; relation["building"]{p}; ); out geom;')
    data = None
    for attempt in range(3):
        for url in OVERPASS:
            try:
                print('overpass', url)
                req = urllib.request.Request(url, data=('data=' + urllib.parse.quote(q)).encode(), headers={'User-Agent': 'k16-town/1.0'})
                with urllib.request.urlopen(req, timeout=240) as r:
                    data = json.loads(r.read().decode('utf-8'))
                if data.get('elements') and not data.get('remark'):
                    break
                print('  empty or cut answer', data.get('remark'))      # a timed-out query gives a part and a remark
                data = None
            except Exception as e:  # noqa: BLE001
                print('  failed:', e)
        if data:
            break
        time.sleep(20)
    if not data:
        sys.exit('Overpass gave no data: try again later (do not build without data/town/osm.json)')
    os.makedirs(TOWN, exist_ok=True)
    with open(OSM_JSON, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(',', ':'))
    print(f'osm: {len(data["elements"])} elements -> {OSM_JSON}')
    return data


def way_pts(w):
    return [game(q['lat'], q['lon']) for q in w.get('geometry', [])]


def chain_rings(members):
    """Joins the member ways of a multipolygon into closed rings (by equal end points)."""
    ways = [[(q['lat'], q['lon']) for q in m.get('geometry', [])] for m in members]
    ways = [w for w in ways if len(w) >= 2]
    rings, left = [], ways
    while left:
        ring = left.pop()
        while ring[0] != ring[-1]:
            for k, w in enumerate(left):
                if w[0] == ring[-1]:
                    ring += w[1:]
                elif w[-1] == ring[-1]:
                    ring += w[-2::-1]
                elif w[0] == ring[0]:
                    ring = w[::-1] + ring[1:]
                elif w[-1] == ring[0]:
                    ring = w[:-1] + ring
                else:
                    continue
                left.pop(k)
                break
            else:
                break
        if ring[0] == ring[-1] and len(ring) >= 4:
            rings.append([game(a, b) for a, b in ring[:-1]])
        else:
            print(f'  water ring does not close ({len(ring)} points): skipped')
    return rings


def roads_of(osm):
    roads, rails, plats, streams = [], [], [], []
    for e in osm['elements']:
        if e['type'] != 'way':
            continue
        t = e.get('tags', {})
        pts = way_pts(e)
        if len(pts) < 2:
            continue
        hw = t.get('highway')
        if hw in ROAD:
            cls, width, curb, sw = ROAD[hw]
            if 'width' in t:
                try:
                    width = max(1.5, min(14.0, float(t['width'].split()[0].replace(',', '.'))))
                except ValueError:
                    pass
            surf = t.get('surface', '')
            if cls == 'track':
                surface = 'dirt'
            elif cls == 'path':
                surface = 'pavement' if (surf in PAVED or hw == 'steps' or t.get('footway') == 'sidewalk') else 'dirt'
            else:
                surface = 'dirt' if surf in UNPAVED else 'asphalt'
            if surface == 'dirt':
                curb = False
            if t.get('sidewalk') in ('both', 'left', 'right'):
                sw = t['sidewalk']
            elif t.get('sidewalk:left') == 'yes' and t.get('sidewalk:right') == 'yes':
                sw = 'both'
            elif t.get('sidewalk:left') == 'yes':
                sw = 'left'
            elif t.get('sidewalk:right') == 'yes':
                sw = 'right'
            if surface == 'dirt' or cls in ('path', 'track', 'service'):
                sw = None
            roads.append(dict(id=e['id'], cls=cls, width=width, surface=surface, curb=curb, sidewalk=sw,
                              lit=t.get('lit') == 'yes' or cls == 'main', name=t.get('name'), pts=[(R2(x), R2(z)) for x, z in pts]))
        rw = t.get('railway')
        if rw == 'rail':
            rails.append(dict(id=e['id'], pts=[(R2(x), R2(z)) for x, z in pts],
                              width=4.0 if t.get('service') in ('siding', 'yard', 'spur') else 5.0, kind='rail'))
        elif rw in ('abandoned', 'disused', 'razed'):
            rails.append(dict(id=e['id'], pts=[(R2(x), R2(z)) for x, z in pts], width=3.0, kind='old'))
        elif rw == 'platform':
            plats.append(dict(id=e['id'], cls='path', width=3.0, surface='pavement', curb=False, sidewalk=None, lit=False,
                              name=t.get('name'), pts=[(R2(x), R2(z)) for x, z in pts]))
        ww = t.get('waterway')
        if ww in ('river', 'stream', 'ditch', 'canal', 'drain'):
            try:
                width = float(t.get('width', '').split()[0])
            except (ValueError, IndexError):
                width = 2.5 if ww in ('river', 'canal') else 1.5
            streams.append(dict(id=e['id'], pts=[(R2(x), R2(z)) for x, z in pts], width=width))
    return roads + plats, rails, streams


def crossings_of(osm, roads, rails):
    out = []
    ri, rr = GridIndex(100), GridIndex(100)
    for k, r in enumerate(roads):
        ri.add((k, r), bbox(r['pts']))
    for k, r in enumerate(rails):
        if r['kind'] == 'rail':
            rr.add((k, r), bbox(r['pts']))
    from geo import ring_dist
    for e in osm['elements']:
        if e['type'] != 'node':
            continue
        t = e.get('tags', {})
        rw = t.get('railway')
        if rw not in ('level_crossing', 'crossing'):
            continue
        x, z = game(e['lat'], e['lon'])
        near = lambda idx: min(((ring_dist(r['pts'], x, z, False), k) for k, r in idx.near(x - 3, z - 3, x + 3, z + 3)), default=(99, -1))
        d1, road = near(ri)
        d2, rail = near(rr)
        if d1 > 3 or d2 > 3:
            continue
        barrier = any(w in t.get('crossing:barrier', '') for w in ('yes', 'full', 'half', 'double_half'))
        out.append(dict(x=R2(x), z=R2(z), foot=rw == 'crossing', barrier=barrier, road=road, rail=rail))
    return out


def areas_of(osm):
    water, forest, scrub, rows, trees, osm_b = [], [], [], [], [], []
    for e in osm['elements']:
        t = e.get('tags', {})
        if e['type'] == 'node':
            if t.get('natural') == 'tree':
                trees.append([R2(v) for v in game(e['lat'], e['lon'])])
            continue
        if e['type'] == 'relation':
            if t.get('natural') == 'water' or t.get('waterway') == 'riverbank':
                outers = [m for m in e.get('members', []) if m.get('role') in ('outer', '') and m['type'] == 'way']
                rings = chain_rings(outers)
                if rings:
                    water.append(dict(id=e['id'], name=t.get('name') or t.get('name:lv'), level=None, rings=rings))
            elif 'building' in t and t.get('type') == 'multipolygon':
                outers = [m for m in e.get('members', []) if m.get('role') in ('outer', '') and m['type'] == 'way']
                for ring in chain_rings(outers):
                    osm_b.append((e['id'], ring, t))
            continue
        pts = way_pts(e)
        closed = len(pts) >= 4 and e['geometry'][0] == e['geometry'][-1]
        if closed:
            pts = pts[:-1]
        if (t.get('natural') == 'water' or t.get('waterway') == 'riverbank') and closed:
            water.append(dict(id=e['id'], name=t.get('name') or t.get('name:lv'), level=None, rings=[pts]))
        elif (t.get('landuse') == 'forest' or t.get('natural') == 'wood') and closed:
            forest.append(dict(rings=[pts]))
        elif t.get('natural') == 'scrub' and closed:
            scrub.append(dict(rings=[pts]))
        elif t.get('natural') == 'tree_row':
            rows.append(dict(pts=pts))
        if 'building' in t and closed and t['building'] != 'no':
            osm_b.append((e['id'], pts, t))
    rnd = lambda ring: [(R2(x), R2(z)) for x, z in ring]
    for w in water:
        w['rings'] = [rnd(r) for r in w['rings']]
        if not w['name'] and max(abs(signed_area(r)) for r in w['rings']) > 1e5:
            w['name'] = 'Daugava'          # the river has no name tag on its riverbank relation
    for f in forest + scrub:
        f['rings'] = [rnd(r) for r in f['rings']]
    for r in rows:
        r['pts'] = rnd(r['pts'])
    return water, forest, scrub, rows, trees, osm_b


# ---------------------------------------------------------------- cadastre

def fetch_cadastre():
    os.makedirs(CADASTRE, exist_ok=True)
    have = [os.path.join(CADASTRE, f) for f in os.listdir(CADASTRE) if f.endswith('.zip')]
    if len(have) >= len(CAD_NAMES):
        return have
    req = urllib.request.Request(PACKAGE.format(id='kadastra-informacijas-sistemas-atverti-telpiskie-dati'), headers={'User-Agent': 'k16-town/1.0'})
    pkg = json.loads(urllib.request.urlopen(req, timeout=60).read())
    out = []
    for res in pkg['result']['resources']:
        if any(n in res['name'] for n in CAD_NAMES):
            path = os.path.join(CADASTRE, res['url'].rsplit('/', 1)[-1])
            if not os.path.exists(path):
                print('download', res['url'])
                urllib.request.urlretrieve(res['url'], path + '.part')
                os.replace(path + '.part', path)
            out.append(path)
    return out


def dbf_rows(data):
    n = struct.unpack_from('<I', data, 4)[0]
    hlen, rlen = struct.unpack_from('<HH', data, 8)
    fields, pos = [], 32
    while data[pos] != 0x0d:
        name = data[pos:pos + 11].split(b'\0')[0].decode('ascii')
        fields.append((name, data[pos + 16]))
        pos += 32
    for k in range(n):
        rec = data[hlen + k * rlen: hlen + (k + 1) * rlen]
        if rec[:1] == b'*':
            yield None
            continue
        row, p = {}, 1
        for name, ln in fields:
            row[name] = rec[p:p + ln].decode('utf-8', 'replace').strip()
            p += ln
        yield row


def shp_polys(data):
    """[(E, N) rings] of each record of a polygon shapefile (type 5); None for a null shape."""
    pos = 100
    while pos < len(data):
        _, clen = struct.unpack_from('>ii', data, pos)
        rec = data[pos + 8: pos + 8 + clen * 2]
        pos += 8 + clen * 2
        st = struct.unpack_from('<i', rec, 0)[0]
        if st != 5:
            yield None
            continue
        nparts, npts = struct.unpack_from('<ii', rec, 36)
        parts = list(struct.unpack_from(f'<{nparts}i', rec, 44)) + [npts]
        off = 44 + nparts * 4
        xy = struct.unpack_from(f'<{npts * 2}d', rec, off)
        rings = []
        for a, b in zip(parts, parts[1:]):
            rings.append([(xy[2 * i], xy[2 * i + 1]) for i in range(a, b)])
        yield rings


def cadastre_buildings(box_lks):
    """[(code, ring_game)] of the cadastre buildings whose group touches the box (E0, N0, E1, N1)."""
    out, groups, seen = [], 0, set()      # a group at the border is in both zips: each code once
    for path in fetch_cadastre():
        z = zipfile.ZipFile(path)
        for name in z.namelist():
            if not name.endswith('KKBuilding.shp'):
                continue
            shp = z.read(name)
            E0, N0, E1, N1 = struct.unpack_from('<4d', shp, 36)
            if E1 < box_lks[0] or E0 > box_lks[2] or N1 < box_lks[1] or N0 > box_lks[3]:
                continue
            groups += 1
            dbf = z.read(name[:-4] + '.dbf')
            for rings, row in zip(shp_polys(shp), dbf_rows(dbf)):
                if not rings or row is None:
                    continue
                code = row.get('CODE') or row.get('OBJECTCODE') or ''
                if code in seen:
                    continue
                seen.add(code)
                for k, ring in enumerate(rings):
                    if len(ring) < 4:
                        continue
                    if ring[0] == ring[-1]:
                        ring = ring[:-1]
                    # shapefile: outer rings clockwise in (E, N)
                    a = 0.0
                    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
                        a += x0 * y1 - x1 * y0
                    if a >= 0:
                        continue      # a hole
                    cx = sum(p[0] for p in ring) / len(ring)
                    cy = sum(p[1] for p in ring) / len(ring)
                    if not (box_lks[0] <= cx <= box_lks[2] and box_lks[1] <= cy <= box_lks[3]):
                        continue
                    out.append((code + ('' if k == 0 else f'/{k}'), [F.to_game(E, N) for E, N in ring]))
    print(f'cadastre: {groups} groups, {len(out)} building rings in the box')
    return out


# ---------------------------------------------------------------- addresses

def addresses(box_lks):
    os.makedirs(VARIS, exist_ok=True)
    path = os.path.join(VARIS, 'aw_eka.csv')
    if not os.path.exists(path):
        print('download', EKA_URL)
        urllib.request.urlretrieve(EKA_URL, path + '.part')
        os.replace(path + '.part', path)
    out = []
    with open(path, encoding='utf-8-sig', errors='replace', newline='') as fh:
        rd = csv.DictReader(fh)
        for row in rd:
            if row.get('STATUSS') != 'EKS' or row.get('PLAN_ADR') == 'Y':
                continue
            try:
                a, b = float(row['KOORD_X']), float(row['KOORD_Y'])
            except (ValueError, KeyError):
                continue
            N, E = (a, b) if a < b else (b, a)        # Latvian X is north (about 192 000 here), Y is east (655 000)
            if not (box_lks[0] <= E <= box_lks[2] and box_lks[1] <= N <= box_lks[3]):
                continue
            std = row['STD']
            parts = [p.strip() for p in std.split(', ')]
            parts = [p for p in parts if not p.startswith('LV-')]
            head = parts[0] if parts else ''
            rest = parts[1:]
            if head.startswith('"'):
                street, no = None, head.strip('"')
            else:
                toks = head.rsplit(' ', 1)
                if len(toks) == 2 and toks[1][:1].isdigit():
                    street, no = toks[0], toks[1]
                else:
                    street, no = None, head
            place = None
            for p in rest:
                if p.endswith(' pag.') or p.endswith(' nov.'):
                    continue
                place = p
                break
            if place is None:
                pag = next((p for p in rest if p.endswith(' pag.')), None)
                place = pag[:-4] + 'pagasts' if pag else (rest[0] if rest else '')
            x, z = F.to_game(E, N)
            out.append(dict(std=std, x=R2(x), z=R2(z), street=street, no=no, place=place))
    print(f'addresses: {len(out)} in the box')
    return out


# ---------------------------------------------------------------- main

def built_tiles(poly):
    out = []
    for i in range(COLS):
        for j in range(ROWS):
            rect = (TX0 + TILE * i, TZ0 + TILE * j, TX0 + TILE * (i + 1), TZ0 + TILE * (j + 1))
            if rect_ring_dist(rect, poly) <= BUILT_MARGIN:
                out.append([i, j])
    return out


def main():
    refresh = '--refresh' in sys.argv
    osm_only = '--osm-only' in sys.argv
    poly = ccw([game(lat, lon) for lat, lon in POLY_WGS])
    area = signed_area(poly) / 1e6
    print(f'polygon area {area:.3f} km²')
    qpoly = grow(poly, QUERY_MARGIN)
    lks_pts = [F.to_lks(x, z) for x, z in qpoly]
    box_lks = (min(p[0] for p in lks_pts), min(p[1] for p in lks_pts), max(p[0] for p in lks_pts), max(p[1] for p in lks_pts))
    print('LKS-92 box', [round(v) for v in box_lks])

    osm = overpass(poly, refresh)
    roads, rails, streams = roads_of(osm)
    crossings = crossings_of(osm, roads, rails)
    water, forest, scrub, rows, trees, osm_b = areas_of(osm)
    addrs = addresses(box_lks)

    # buildings: cadastre polygons first, OSM polygons where no cadastre polygon has their centroid
    cad = [] if osm_only else cadastre_buildings(box_lks)
    bidx = GridIndex(50)
    blds = []
    for code, ring in cad:
        ring = ccw(ring)
        b = dict(id=len(blds), cad=code, osm=None, addr=None, ring=ring, tags={})
        blds.append(b)
        bidx.add(b, bbox(ring))
    dropped_q = 0
    for oid, ring, tags in osm_b:
        if abs(signed_area(ring)) < 1:
            continue
        ring = ccw(ring)
        cx, cz = centroid(ring)
        host = next((b for b in bidx.near(cx, cz) if inside(b['ring'], cx, cz)), None)
        if host is not None:
            if host['osm'] is None:
                host['osm'], host['tags'] = oid, tags
            continue
        if not inside(qpoly, cx, cz):
            dropped_q += 1
            continue
        b = dict(id=len(blds), cad=None, osm=oid, addr=None, ring=ring, tags=tags)
        blds.append(b)
        bidx.add(b, bbox(ring))

    aidx = GridIndex(50)
    for k, a in enumerate(addrs):
        aidx.add((k, a), (a['x'], a['z'], a['x'], a['z']))
    out_b, small, in_site, outside = [], 0, 0, 0
    for b in blds:
        ring = simplify(b['ring'], 0.3)
        a = signed_area(ring)
        if a < 12:
            small += 1
            continue
        if ring_hits_rect(ring, SITE):
            in_site += 1
            continue
        cx, cz = centroid(ring)
        if not inside(qpoly, cx, cz):
            outside += 1
            continue
        x0, z0, x1, z1 = bbox(ring)
        best, bk = 25.0, None
        for k, ad in aidx.near(x0 - 25, z0 - 25, x1 + 25, z1 + 25):
            if inside(ring, ad['x'], ad['z']):
                bk, best = k, -1
                break
            d = math.hypot(ad['x'] - cx, ad['z'] - cz)
            if d < best:
                best, bk = d, k
        tags = {k: v for k, v in b['tags'].items() if k in ('building', 'building:levels', 'name', 'name:lv', 'roof:shape', 'height', 'amenity', 'shop', 'addr:street', 'addr:housenumber')}
        out_b.append(dict(id=len(out_b), cad=b['cad'], osm=b['osm'], addr=bk, pts=[(R2(x), R2(z)) for x, z in ring],
                          area=round(a, 1), tags=tags, h=None, y0=None, ridge=None, levels=None, roof=None, type=None, style=None))
    print(f'buildings: {len(out_b)} ({len(cad)} cadastre, {len(osm_b)} osm rings; dropped {small} small, {in_site} in the site, '
          f'{outside + dropped_q} outside the query polygon); without address: {sum(1 for b in out_b if b["addr"] is None)}')

    town = dict(
        frame=dict(E=F.E, N=F.N, x=F.x, z=F.z, ex=list(F.ex), ez=list(F.ez)),
        polygon=[[R2(x), R2(z)] for x, z in poly], polygon_wgs=POLY_WGS, site=SITE,
        tiles=dict(x0=TX0, z0=TZ0, size=TILE, cols=COLS, rows=ROWS, built=built_tiles(poly)),
        roads=roads, rails=rails, crossings=crossings, water=water, streams=streams, forest=forest, scrub=scrub,
        tree_rows=rows, trees_osm=trees, buildings=out_b, addresses=addrs,
    )
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(town, fh, ensure_ascii=False, separators=(',', ':'))
    print(f'roads {len(roads)}, rails {len(rails)}, crossings {len(crossings)}, water {len(water)}, streams {len(streams)}, '
          f'forest {len(forest)}, scrub {len(scrub)}, tree rows {len(rows)}, trees {len(trees)}, tiles built {len(town["tiles"]["built"])} '
          f'of {COLS * ROWS}; wrote {OUT}')


if __name__ == '__main__':
    main()
