#!/usr/bin/env python3
"""(requiere: pip install shapely numpy pillow scipy)
Fusiona Catastro (GML INSPIRE) + OpenStreetMap (GeoJSON de Overpass Turbo) en cieza-data.js
Uso: python build_data.py <carpeta con los archivos>   (solo librería estándar)"""
import re, json, math, sys, os, collections
SRC = sys.argv[1] if len(sys.argv) > 1 else '.'
LAT0, LON0 = 38.2397, -1.4185
KX = 111320 * math.cos(math.radians(LAT0)); KZ = 110574
def xz(lat, lon): return [round((lon - LON0) * KX, 1), round(-(lat - LAT0) * KZ, 1)]
def f(n):
    for c in (n, n.replace('_1', '')):
        p = os.path.join(SRC, c)
        if os.path.exists(p): return p
    raise SystemExit('Falta ' + n)

# --- UTM 30N (ETRS89) -> lat/lon ---
A, E2 = 6378137.0, 0.00669438002290
def utm2ll(E, N):
    k0 = 0.9996; e1 = (1 - math.sqrt(1 - E2)) / (1 + math.sqrt(1 - E2)); ep2 = E2 / (1 - E2)
    x = E - 500000.0; M = N / k0; mu = M / (A * (1 - E2 / 4 - 3 * E2**2 / 64 - 5 * E2**3 / 256))
    p = mu + (3*e1/2 - 27*e1**3/32)*math.sin(2*mu) + (21*e1**2/16 - 55*e1**4/32)*math.sin(4*mu) + (151*e1**3/96)*math.sin(6*mu) + (1097*e1**4/512)*math.sin(8*mu)
    sp, cp, tp = math.sin(p), math.cos(p), math.tan(p)
    N1 = A / math.sqrt(1 - E2 * sp**2); T1 = tp**2; C1 = ep2 * cp**2; R1 = A * (1 - E2) / (1 - E2 * sp**2)**1.5; D = x / (N1 * k0)
    lat = p - (N1 * tp / R1) * (D**2/2 - (5 + 3*T1 + 10*C1 - 4*C1**2 - 9*ep2) * D**4/24 + (61 + 90*T1 + 298*C1 + 45*T1**2 - 252*ep2 - 3*C1**2) * D**6/720)
    lon = math.radians(-3) + (D - (1 + 2*T1 + C1) * D**3/6 + (5 - 2*C1 + 28*T1 - 3*C1**2 + 8*ep2 + 24*T1**2) * D**5/120) / cp
    return math.degrees(lat), math.degrees(lon)
def ring(txt):
    v = list(map(float, txt.split())); pts = []
    for i in range(0, len(v) - 1, 2):
        la, lo = utm2ll(v[i], v[i + 1]); pts.append(xz(la, lo))
    if len(pts) > 1 and pts[0] == pts[-1]: pts.pop()
    return pts

# --- Catastro ---
USE = {'1_residential': 0, '2_agriculture': 1, '3_industrial': 2, '4_1_office': 3, '4_2_retail': 4, '4_3_publicServices': 5}
def members(path, tag):
    s = open(path, encoding='latin-1').read()
    for m in re.finditer(r'<bu-ext2d:%s gml:id="([^"]+)">(.*?)</bu-ext2d:%s>' % (tag, tag), s, re.S): yield m.group(1), m.group(2)
B = {}
for gid, body in members(f('A_ES_SDGC_BU_30019_building_1.gml'), 'Building'):
    pl = re.search(r'<gml:exterior>.*?<gml:posList[^>]*>([^<]+)</gml:posList>', body, re.S)
    if not pl: continue
    y = re.search(r'<bu-core2d:beginning>(\d{4})', body); u = re.search(r'<bu-ext2d:currentUse>([^<]+)<', body); d = re.search(r'<bu-ext2d:numberOfDwellings>(\d+)<', body)
    fl = re.search(r'<bu-ext2d:numberOfFloorsAboveGround>(\d+)<', body)
    B[gid.split('.')[-1]] = dict(p=ring(pl.group(1)), y=int(y.group(1)) if y else 0, u=USE.get(u.group(1) if u else '', 0), d=int(d.group(1)) if d else 0, f=int(fl.group(1)) if fl else 0, parts=[])
for gid, body in members(f('A_ES_SDGC_BU_30019_buildingpart_1.gml'), 'BuildingPart'):
    k = gid.split('.')[-1].split('_part')[0]; pl = re.search(r'<gml:exterior>.*?<gml:posList[^>]*>([^<]+)</gml:posList>', body, re.S); fl = re.search(r'<bu-ext2d:numberOfFloorsAboveGround>(\d+)<', body)
    if k in B and pl: B[k]['parts'].append((ring(pl.group(1)), int(fl.group(1)) if fl else 1))
units = []
for b in B.values():
    ps = b['parts'] or [(b['p'], b['f'] or 1)]
    for p, fl in ps:
        if len(p) >= 3: units.append([b['u'], fl, b['y'], b['d'], [c for q in p for c in q]])
print('catastro: edificios', len(B), 'volúmenes', len(units))

# --- OSM ---
def load(n):
    return json.load(open(f(n), encoding='utf-8'))['features']
feats = {}
for n in ('export_1.geojson', 'export__1__1.geojson', 'export22_1.geojson'):
    for ft in load(n): feats[ft['properties'].get('@id', id(ft))] = ft
def inb(c): return -1.72 < c[0] < -1.25 and 38.04 < c[1] < 38.45
def conv(co): return [xz(c[1], c[0]) for c in co]
D = dict(roads=[], water=[], rivers=[], landuse=[], walls=[], pois=[], stad=[], named=[], lamps=[], signals=[])
RA = {}
def cen(p): return [sum(q[0] for q in p) / len(p), sum(q[1] for q in p) / len(p)]
for ft in feats.values():
    P = ft['properties']; g = ft['geometry']; t = g['type']
    if t == 'Point':
        if inb(g['coordinates']) and (P.get('name') or P.get('amenity')): D['pois'].append(dict(name=P.get('name') or P.get('amenity'), p=xz(g['coordinates'][1], g['coordinates'][0]), k=P.get('place') or P.get('amenity') or P.get('natural') or P.get('tourism') or P.get('historic') or 'poi'))
        continue
    co = g['coordinates']
    if t == 'LineString':
        if not inb(co[0]): continue
        p = conv(co)
        if 'highway' in P: D['roads'].append(dict(t=P['highway'].replace('_link', ''), p=p, oneway=P.get('oneway') == 'yes' or P.get('junction') == 'roundabout', round=P.get('junction') == 'roundabout', bridge='bridge' in P, tunnel='tunnel' in P, name=P.get('name', ''), lanes=P.get('lanes', ''), maxspeed=P.get('maxspeed', '')))
        elif P.get('waterway') in ('river', 'stream', 'canal'): D['rivers'].append(dict(p=p, w=14 if P['waterway'] == 'river' else 3, name=P.get('name', '')))
        elif P.get('barrier') or P.get('historic') == 'citywalls': D['walls'].append(dict(p=p, k=P.get('barrier', 'wall')))
    elif t == 'Polygon':
        if not inb(co[0][0]): continue
        p = conv(co[0])[:-1]
        if len(p) < 3: continue
        if 'building' in P or P.get('amenity') or P.get('tourism') == 'museum':
            nm = P.get('name'); k = P.get('building', '')
            if nm or P.get('amenity') in ('hospital', 'clinic', 'townhall', 'place_of_worship', 'police', 'school', 'marketplace', 'theatre', 'library'):
                D['named'].append(dict(p=p, nm=nm or '', k=k, a=P.get('amenity', ''), w=1 if (P.get('amenity') == 'place_of_worship' or k in ('church', 'cathedral', 'chapel')) else 0))
                if nm: D['pois'].append(dict(name=nm, p=cen(p), k=P.get('amenity') or k or 'poi'))
        elif P.get('natural') == 'water': D['water'].append(p)
        elif P.get('leisure') in ('stadium', 'pitch'):
            D['stad'].append(dict(name=P.get('name', ''), k=P['leisure'], p=p))
            if P.get('leisure') == 'pitch': D['landuse'].append(dict(k='pitch', p=p))
        elif P.get('leisure') == 'park': D['landuse'].append(dict(k='park', p=p))
        elif P.get('highway') in ('pedestrian', 'footway') or P.get('area') == 'yes': D['landuse'].append(dict(k='plaza', p=p))
        elif P.get('landuse') in ('orchard', 'forest', 'farmland', 'industrial', 'residential', 'retail', 'vineyard', 'meadow', 'grass', 'cemetery'): D['landuse'].append(dict(k=P['landuse'], p=p))
        elif P.get('natural') in ('scrub', 'bare_rock', 'wood'): D['landuse'].append(dict(k={'wood': 'forest'}.get(P['natural'], P['natural']), p=p))
# edificios con nombre -> asignar a volúmenes del catastro (centroide dentro)
def inside(p, x, z):
    c = False; j = len(p) - 1
    for i in range(len(p)):
        if (p[i][1] > z) != (p[j][1] > z) and x < (p[j][0] - p[i][0]) * (z - p[i][1]) / (p[j][1] - p[i][1]) + p[i][0]: c = not c
        j = i
    return c
ext = []
for n in D['named']:
    xs = [q[0] for q in n['p']]; zs = [q[1] for q in n['p']]; n['bb'] = (min(xs), max(xs), min(zs), max(zs)); n['n'] = 0
for u in units:
    c = u[4]; cx = sum(c[0::2]) / (len(c) // 2); cz = sum(c[1::2]) / (len(c) // 2)
    for n in D['named']:
        b = n['bb']
        if b[0] <= cx <= b[1] and b[2] <= cz <= b[3] and inside(n['p'], cx, cz):
            ext.append((u, n)); n['n'] += 1; break
for u, n in ext:
    u.append(dict(nm=n['nm'], k=n['k'], a=n['a'], w=n['w']))
for n in D['named']:  # sin cobertura catastral: se añade el volumen de OSM
    if n['n'] == 0: units.append([5 if n['a'] else 0, 2, 0, 0, [c for q in n['p'] for c in q], dict(nm=n['nm'], k=n['k'], a=n['a'], w=n['w'])])
del D['named']
D['b'] = units

# ===== limpieza geométrica: calles vs. casas, solares vallados =====
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
ROADW = {'motorway': 14, 'trunk': 12, 'primary': 10, 'secondary': 9, 'tertiary': 8, 'residential': 6.5, 'unclassified': 6, 'living_street': 5}
MINOR = ('service', 'track', 'path', 'footway', 'cycleway', 'pedestrian', 'steps')
def parea(c):
    a = 0; n = len(c) // 2
    for i in range(n):
        j = (i + 1) % n; a += c[2 * i] * c[2 * j + 1] - c[2 * j] * c[2 * i + 1]
    return abs(a) / 2
segs = []; sg = {}
for r in D['roads']:
    w = dict(ROADW, pedestrian=5).get(r['t'])
    if not w or r['tunnel']: continue
    for a, b in zip(r['p'], r['p'][1:]):
        if abs(a[0]) > 6500 or abs(a[1]) > 6500: continue
        segs.append((a, b, w / 2 + .6)); k = len(segs) - 1
        for gx in range(int(min(a[0], b[0]) // 40), int(max(a[0], b[0]) // 40) + 1):
            for gz in range(int(min(a[1], b[1]) // 40), int(max(a[1], b[1]) // 40) + 1): sg.setdefault((gx, gz), []).append(k)
def nearest(x, z):
    best = (1e9, 0, 0, 0)
    for gx in (int(x // 40) - 1, int(x // 40), int(x // 40) + 1):
        for gz in (int(z // 40) - 1, int(z // 40), int(z // 40) + 1):
            for k in sg.get((gx, gz), ()):
                a, b, hw = segs[k]; dx, dz = b[0] - a[0], b[1] - a[1]; t = max(0, min(1, ((x - a[0]) * dx + (z - a[1]) * dz) / (dx * dx + dz * dz or 1)))
                qx, qz = a[0] + dx * t, a[1] + dz * t; d = math.hypot(x - qx, z - qz)
                if d - hw < best[0] - best[3]: best = (d, qx, qz, hw)
    return best
pushed = removed = moved = 0; keep = []
for u in units:
    c = u[4]; n = len(c) // 2
    if n < 3 or abs(c[0]) > 6500: keep.append(u); continue
    cx = sum(c[0::2]) / n; cz = sum(c[1::2]) / n; d0, qx0, qz0, hw0 = nearest(cx, cz); ar = parea(c)
    if d0 < hw0 * .75:   # el centro del edificio cae dentro de la calzada
        if ar < 30 and not (len(u) > 5 and u[5].get('nm')): removed += 1; continue
        dm = min(nearest(c[2 * i], c[2 * i + 1])[0] - nearest(c[2 * i], c[2 * i + 1])[3] for i in range(n))
        vx, vz = (cx - qx0, cz - qz0) if d0 > 1e-3 else (1.0, 0.0); L = math.hypot(vx, vz) or 1; sh = min(8.0, max(0.0, -dm) + .2)
        for i in range(n): c[2 * i] = round(c[2 * i] + vx / L * sh, 1); c[2 * i + 1] = round(c[2 * i + 1] + vz / L * sh, 1)
        moved += 1
    else:                # solo se recolocan los vértices que invaden poco la calzada
        ch = False
        for i in range(n):
            x, z = c[2 * i], c[2 * i + 1]; d, qx, qz, hw = nearest(x, z)
            if d < hw and hw - d <= 1.6:
                vx, vz = (x - qx, z - qz) if d > 1e-3 else (cx - qx, cz - qz); L = math.hypot(vx, vz) or 1
                c[2 * i] = round(qx + vx / L * hw, 1); c[2 * i + 1] = round(qz + vz / L * hw, 1); ch = True
        pushed += ch
    if parea(c) >= 5: keep.append(u)
    else: removed += 1
print('calles vs casas: ajustados', pushed, 'trasladados', moved, 'eliminados (casetas)', removed)
units[:] = keep
# calles menores (servicio, pistas, sendas) que cruzan edificios: se cortan
bg = {}
polys = []
for u in units:
    c = u[4]; P = [(c[i], c[i + 1]) for i in range(0, len(c), 2)]; polys.append(P)
    for gx in range(int(min(p[0] for p in P) // 50), int(max(p[0] for p in P) // 50) + 1):
        for gz in range(int(min(p[1] for p in P) // 50), int(max(p[1] for p in P) // 50) + 1): bg.setdefault((gx, gz), []).append(P)
def inb(x, z):
    for P in bg.get((int(x // 50), int(z // 50)), ()):
        cc = False; j = len(P) - 1
        for i in range(len(P)):
            if (P[i][1] > z) != (P[j][1] > z) and x < (P[j][0] - P[i][0]) * (z - P[i][1]) / (P[j][1] - P[i][1]) + P[i][0]: cc = not cc
            j = i
        if cc: return True
    return False
newroads = []; cut = 0
for r in D['roads']:
    if r['t'] not in MINOR or abs(r['p'][0][0]) > 6500: newroads.append(r); continue
    cur = [r['p'][0]]
    for a, b in zip(r['p'], r['p'][1:]):
        m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        if inb(m[0], m[1]) or inb(*a) and inb(*b):
            cut += 1
            if len(cur) > 1: newroads.append(dict(r, p=cur))
            cur = [b]
        else: cur.append(b)
    if len(cur) > 1: newroads.append(dict(r, p=cur))
D['roads'] = newroads; print('tramos menores cortados:', cut)
# casas pequeñas que quedan bajo una calle: se eliminan; las grandes se conservan
def pin(P, x, z):
    cc = False; j = len(P) - 1
    for i in range(len(P)):
        if (P[i][1] > z) != (P[j][1] > z) and x < (P[j][0] - P[i][0]) * (z - P[i][1]) / (P[j][1] - P[i][1]) + P[i][0]: cc = not cc
        j = i
    return cc
bi = {}; PP = []
for idx, u in enumerate(units):
    c = u[4]; P = [(c[i], c[i + 1]) for i in range(0, len(c), 2)]; PP.append(P)
    for gx in range(int(min(p[0] for p in P) // 50), int(max(p[0] for p in P) // 50) + 1):
        for gz in range(int(min(p[1] for p in P) // 50), int(max(p[1] for p in P) // 50) + 1): bi.setdefault((gx, gz), []).append(idx)
kill = set()
for r in D['roads']:
    if r['t'] not in ROADW or r['tunnel']: continue
    for a, b in zip(r['p'], r['p'][1:]):
        if abs(a[0]) > 6500: continue
        L = math.hypot(b[0] - a[0], b[1] - a[1]); k = max(2, int(L / 2))
        for i in range(k + 1):
            t = i / k; x = a[0] + (b[0] - a[0]) * t; z = a[1] + (b[1] - a[1]) * t
            for idx in bi.get((int(x // 50), int(z // 50)), ()):
                if idx in kill: continue
                u = units[idx]
                if parea(u[4]) < 200 and not (len(u) > 5 and u[5].get('nm')) and pin(PP[idx], x, z): kill.add(idx)
units[:] = [u for i, u in enumerate(units) if i not in kill]
polys = [[(u[4][i], u[4][i + 1]) for i in range(0, len(u[4]), 2)] for u in units]
print('casas pequeñas bajo calles eliminadas:', len(kill))
# ===== garantía de circulación: ningún edificio invade el corredor de una calle (ni siquiera por un vértice) =====
from shapely.strtree import STRtree
from shapely.geometry import Polygon, LineString, Point
from shapely.validation import make_valid
def clear_streets():
    cut_n = 0; blocked = []
    GW = dict(ROADW, pedestrian=5)
    polysh = []
    for u in units:
        c = u[4]; P = Polygon([(c[k], c[k + 1]) for k in range(0, len(c), 2)])
        polysh.append(P if P.is_valid else make_valid(P))
    tree = STRtree(polysh)
    new_units = list(units); touched = {}
    for r in D['roads']:
        w = GW.get(r['t'])
        if not w or r['tunnel'] or len(r['p']) < 2 or abs(r['p'][0][0]) > 6500: continue
        cor = LineString(r['p']).buffer(w / 2 + .3, cap_style=2)
        for i in tree.query(cor):
            P = touched.get(i, polysh[i])
            if P is None or not P.intersects(cor): continue
            u = units[i]
            if len(u) > 5 and u[5].get('nm') and P.intersection(cor).area > .25 * P.area: blocked.append((u[5]['nm'], r.get('name'), round(P.intersection(cor).area / P.area * 100))); continue
            touched[i] = P.difference(cor); cut_n += 1
    out = []
    for i, u in enumerate(units):
        if i not in touched: out.append(u); continue
        R = touched[i]
        for g in (R.geoms if hasattr(R, 'geoms') else [R]):
            if g.geom_type == 'Polygon' and g.area >= 8: out.append(list(u[:4]) + [[round(v, 1) for qq in list(g.exterior.coords)[:-1] for v in qq]] + list(u[5:]))
    return out, cut_n, blocked
_units2, _cut, _blk = clear_streets()
units[:] = _units2
_nb = {x[0] for x in _blk}
_NP = [Polygon([(u[4][k], u[4][k + 1]) for k in range(0, len(u[4]), 2)]) for u in units if len(u) > 5 and u[5].get('nm') in _nb]
_nr = []; _rm = 0
for r in D['roads']:
    if r['t'] not in dict(ROADW, pedestrian=5) or r['tunnel'] or not _NP: _nr.append(r); continue
    cur = [r['p'][0]]
    for a_, b_ in zip(r['p'], r['p'][1:]):
        mid = Point((a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2)
        if any(P.contains(mid) for P in _NP):
            _rm += 1
            if len(cur) > 1: _nr.append(dict(r, p=cur))
            cur = [b_]
        else: cur.append(b_)
    if len(cur) > 1: _nr.append(dict(r, p=cur))
D['roads'] = _nr; print('tramos de calle bajo edificios singulares eliminados:', _rm)
print('corredores de calle despejados: edificios recortados', _cut, '| edificios singulares que invaden alguna calle:', sorted(set(_blk))[:12])
# ===== accesos: plazas y lugares de interés cercados por edificios del Catastro se conectan con la calle =====
import heapq
from shapely.geometry import Polygon, LineString, Point
from shapely.validation import make_valid
TK = {'townhall', 'place_of_worship', 'museum', 'monument', 'attraction', 'theatre', 'library', 'marketplace', 'viewpoint', 'castle', 'church', 'chapel', 'cathedral', 'monastery', 'hospital', 'school', 'memorial'}
targets = [tuple(p['p']) for p in D['pois'] if p['k'] in TK and abs(p['p'][0]) < 4500 and abs(p['p'][1]) < 4500]
for l in D['landuse']:
    if l['k'] == 'plaza' and len(l['p']) > 2 and abs(l['p'][0][0]) < 4500: targets.append((sum(q[0] for q in l['p']) / len(l['p']), sum(q[1] for q in l['p']) / len(l['p'])))
def carve_all():
    carved = already = 0
    for (tx, tz) in targets:
        Wn = 130; C = 1.0; Nn = int(2 * Wn / C)
        idxs = [i for i, u in enumerate(units) if abs(u[4][0] - tx) < Wn + 80 and abs(u[4][1] - tz) < Wn + 80]
        ib = Image.new('L', (Nn, Nn), 0); db = ImageDraw.Draw(ib); named = np.zeros((Nn, Nn), bool)
        for i in idxs:
            c = units[i][4]; poly = [((c[k] - tx + Wn) / C, (c[k + 1] - tz + Wn) / C) for k in range(0, len(c), 2)]; db.polygon(poly, fill=255)
        bld = np.array(ib) > 0; free = ~bld
        for i in idxs:
            if len(units[i]) > 5 and units[i][5].get('nm'):
                c = units[i][4]; tmp = Image.new('L', (Nn, Nn), 0); ImageDraw.Draw(tmp).polygon([((c[k] - tx + Wn) / C, (c[k + 1] - tz + Wn) / C) for k in range(0, len(c), 2)], fill=255); named |= np.array(tmp) > 0
        er = ndimage.binary_erosion(free, iterations=2)
        lab, n = ndimage.label(er)
        if n == 0: continue
        main = np.bincount(lab[lab > 0]).argmax()
        yy, xx = np.mgrid[0:Nn, 0:Nn]; dd = np.hypot(xx - Wn, yy - Wn)
        ids = [k for k in np.unique(lab[(dd < 60) & (lab > 0)]) if k != main and (lab == k).sum() >= 500]   # espacios abiertos (plazas) sin salida
        if not ids: already += 1; continue
        cost = np.where(free, 2.0, 14.0); cost[er] = 1.0; cost[named] = 400.0; goal = lab == main; did = False
        for k in ids:
            dist = np.full((Nn, Nn), 1e18); pq = []
            for y, x in zip(*np.nonzero(lab == k)): dist[y, x] = 0; pq.append((0.0, y, x))
            heapq.heapify(pq); prev = {}; end = None
            while pq:
                d0, y, x = heapq.heappop(pq)
                if d0 > dist[y, x]: continue
                if goal[y, x]: end = (y, x); break
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if not dy and not dx: continue
                        ny, nx = y + dy, x + dx
                        if 0 <= ny < Nn and 0 <= nx < Nn:
                            nd = d0 + cost[ny, nx] * (1.414 if dy and dx else 1.0)
                            if nd < dist[ny, nx]: dist[ny, nx] = nd; prev[(ny, nx)] = (y, x); heapq.heappush(pq, (nd, ny, nx))
            if not end: continue
            path = [end]
            while path[-1] in prev: path.append(prev[path[-1]])
            pts = [(tx - Wn + x * C, tz - Wn + y * C) for y, x in path[::3]]
            if len(pts) < 2: continue
            cor = LineString(pts).buffer(3.1); newu = []; gone = set()
            for i in idxs:
                u = units[i]
                if u is None or (len(u) > 5 and u[5].get('nm')): continue
                c = u[4]; P = Polygon([(c[q], c[q + 1]) for q in range(0, len(c), 2)])
                if not P.is_valid: P = make_valid(P)
                if not P.intersects(cor): continue
                R = P.difference(cor); gone.add(i)
                for g in (R.geoms if hasattr(R, 'geoms') else [R]):
                    if g.geom_type == 'Polygon' and g.area >= 8: newu.append(list(u[:4]) + [[round(v, 1) for qq in list(g.exterior.coords)[:-1] for v in qq]] + list(u[5:]))
            for i in gone: units[i] = None
            did = did or bool(gone)
            idxs = [i for i in idxs if units[i] is not None]
            units.extend(newu)
        if did: units[:] = [u for u in units if u is not None]; carved += 1
    return carved, already
cv, al = carve_all()
print('accesos abiertos a lugares aislados:', cv, '| ya accesibles:', al, '| objetivos:', len(targets))
polys = [[(u[4][i], u[4][i + 1]) for i in range(0, len(u[4]), 2)] for u in units]
# solares y parcelas abiertas a la calle -> trazado de vallas
R = 3800; CELL = 4.0; N = int(2 * R / CELL)
def ij(p): return ((p[0] + R) / CELL, (p[1] + R) / CELL)
ib = Image.new('L', (N, N), 0); db = ImageDraw.Draw(ib)
for P in polys:
    if abs(P[0][0]) < R and abs(P[0][1]) < R: db.polygon([ij(p) for p in P], fill=255)
ir = Image.new('L', (N, N), 0); dr = ImageDraw.Draw(ir)
for r in D['roads']:
    w = ROADW.get(r['t'], 4 if r['t'] == 'service' else 0)
    if not w or r['tunnel']: continue
    dr.line([ij(p) for p in r['p']], fill=255, width=max(1, int(round((w + 3.5) / CELL))))
iw = Image.new('L', (N, N), 0); dw = ImageDraw.Draw(iw)
for p in D['water']:
    if len(p) > 2: dw.polygon([ij(q) for q in p], fill=255)
for r in D['rivers']: dw.line([ij(q) for q in r['p']], fill=255, width=max(1, int(r['w'] * 1.5 / CELL)))
for l in D['landuse']:
    if l['k'] in ('plaza', 'park', 'pitch', 'cemetery') and len(l['p']) > 2 and abs(l['p'][0][0]) < R: dw.polygon([ij(q) for q in l['p']], fill=255)   # no se vallan plazas, parques ni campos
for r in D['roads']:
    if r['t'] in MINOR and not r['tunnel']: dr.line([ij(p) for p in r['p']], fill=255, width=max(1, int(round(5 / CELL))))
b = np.array(ib) > 0; rd = np.array(ir) > 0; wt = np.array(iw) > 0
urban = ndimage.binary_dilation(b, iterations=int(60 / CELL))
empty = urban & ~b & ~rd & ~wt
empty = ndimage.binary_opening(empty, iterations=2)
lab, nl = ndimage.label(empty); cnt = np.bincount(lab.ravel(), minlength=nl + 1)
roadbuf = ndimage.binary_dilation(rd, iterations=3)
touch = np.bincount(lab[roadbuf & empty].ravel(), minlength=nl + 1)
ok = np.zeros(nl + 1, bool)
for i in range(1, nl + 1):
    a = cnt[i] * CELL * CELL
    ok[i] = 350 <= a <= 25000 and touch[i] >= 12
lots = ok[lab]
print('solares/parques abiertos a la calle:', int(ok.sum()), 'superficie ha:', round(float(cnt[ok].sum()) * CELL * CELL / 1e4, 1))
fen = []
for r in D['roads']:
    w = ROADW.get(r['t'])
    if not w or r['tunnel']: continue
    for side in (1, -1):
        run = []
        for a, b2 in zip(r['p'], r['p'][1:]):
            L = math.hypot(b2[0] - a[0], b2[1] - a[1])
            if L < .5 or abs(a[0]) > R - 50 or abs(a[1]) > R - 50: continue
            ux, uz = (b2[0] - a[0]) / L, (b2[1] - a[1]) / L; off = (w / 2 + 2.4) * side
            for k in range(int(L // 2) + 1):
                t = k * 2; x = a[0] + ux * t - uz * off; z = a[1] + uz * t + ux * off; ix, iz = int((x + R) / CELL), int((z + R) / CELL)
                if 0 <= ix < N and 0 <= iz < N and lots[iz, ix]: run.append((round(x, 1), round(z, 1)))
                else:
                    if len(run) >= 4: fen.append([v for q in run for v in q])
                    run = []
        if len(run) >= 4: fen.append([v for q in run for v in q])
D['fen'] = fen
print('tramos de valla:', len(fen), 'longitud aprox km:', round(sum(len(f) // 2 for f in fen) * 2 / 1000, 1))
dst = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cieza-data.js')
open(dst, 'w', encoding='utf-8').write('window.CIEZA=' + json.dumps(D, separators=(',', ':'), ensure_ascii=False) + ';')
print({k: len(v) for k, v in D.items() if hasattr(v, '__len__')}, 'MB', round(os.path.getsize(dst) / 1e6, 1))
hn = [p for p in D['pois'] if re.search('hospital|centro comercial|siy|arboleja|ascoy|toros|ayuntamiento|esparto', p['name'], re.I)]
print([(p['name'], p['p']) for p in hn][:20])
