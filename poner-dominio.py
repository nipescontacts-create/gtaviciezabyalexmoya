#!/usr/bin/env python3
"""Sustituye el dominio de ejemplo por el tuyo en index.html, robots.txt y sitemap.xml.
Uso: python poner-dominio.py minuevaweb.vercel.app"""
import sys
if len(sys.argv) != 2: sys.exit('Uso: python poner-dominio.py tudominio.com')
d = sys.argv[1].replace('https://', '').replace('http://', '').strip('/')
for f in ('index.html', 'robots.txt', 'sitemap.xml'):
    t = open(f, encoding='utf-8').read(); n = t.count('TU-DOMINIO.COM')
    open(f, 'w', encoding='utf-8').write(t.replace('TU-DOMINIO.COM', d)); print(f, '->', n, 'sustituciones')
