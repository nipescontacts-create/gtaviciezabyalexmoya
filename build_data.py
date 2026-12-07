#!/usr/bin/env python3
"""Fusiona Catastro (GML INSPIRE) + OpenStreetMap (GeoJSON de Overpass Turbo) en cieza-data.js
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
dst = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cieza-data.js')
open(dst, 'w', encoding='utf-8').write('window.CIEZA=' + json.dumps(D, separators=(',', ':'), ensure_ascii=False) + ';')
print({k: len(v) for k, v in D.items()}, 'MB', round(os.path.getsize(dst) / 1e6, 1))
hn = [p for p in D['pois'] if re.search('hospital|centro comercial|siy|arboleja|ascoy|toros|ayuntamiento|esparto', p['name'], re.I)]
print([(p['name'], p['p']) for p in hn][:20])
