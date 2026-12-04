"""Resume el CSV de k6 por ventanas de 5 s y lo une con el uso de CPU y RAM del contenedor.

    python tests/carga/analizar.py resultados/esfuerzo.csv resultados/docker-stats.txt > resultados/esfuerzo-ventanas.md
"""
import csv
import statistics
import sys
from collections import defaultdict

csv_path, stats_path = sys.argv[1], sys.argv[2]
win = defaultdict(lambda: {'dur': [], 'fail': 0, 'n': 0, 'codes': defaultdict(int), 'fase': ''})
t0 = None
with open(csv_path, newline='') as f:
    for r in csv.DictReader(f):
        if r['metric_name'] != 'http_req_duration' or r.get('scenario', '') == '':
            continue
        t = float(r['timestamp'])
        t0 = t if t0 is None else min(t0, t)
        w = win[int(t)]
        w['dur'].append(float(r['metric_value']))
        w['n'] += 1
        w['codes'][r.get('status', '')] += 1
        w['fase'] = r['scenario']

stats = {}
try:
    for line in open(stats_path, encoding='utf-8'):
        p = line.split()
        if len(p) >= 3:
            stats[int(float(p[0]))] = (p[1], p[2])
except FileNotFoundError:
    pass

buckets = defaultdict(lambda: {'dur': [], 'n': 0, 'codes': defaultdict(int), 'fase': set(), 'cpu': [], 'mem': []})
for sec, w in win.items():
    b = buckets[(sec - int(t0)) // 5]
    b['dur'] += w['dur']
    b['n'] += w['n']
    b['fase'].add(w['fase'])
    for c, k in w['codes'].items():
        b['codes'][c] += k
for sec, (cpu, mem) in stats.items():
    k = (sec - int(t0)) // 5
    if k in buckets:
        buckets[k]['cpu'].append(float(cpu.rstrip('%')))
        buckets[k]['mem'].append(mem)

print('| Segundo | Fase | Peticiones | req/s | p50 (ms) | p95 (ms) | Máx (ms) | 2xx | 429 | 5xx / sin respuesta | CPU máx | RAM |')
print('|---|---|---|---|---|---|---|---|---|---|---|---|')
for k in sorted(buckets):
    b = buckets[k]
    d = sorted(b['dur'])
    p = lambda q: d[min(len(d) - 1, int(q * len(d)))]
    ok = sum(v for c, v in b['codes'].items() if c.startswith('2'))
    lim = b['codes'].get('429', 0)
    bad = b['n'] - ok - lim
    cpu = f"{max(b['cpu']):.0f} %" if b['cpu'] else '-'
    mem = b['mem'][-1] if b['mem'] else '-'
    print(f"| {k * 5}-{k * 5 + 5} | {'/'.join(sorted(b['fase']))} | {b['n']} | {b['n'] / 5:.0f} | {statistics.median(d):.0f} | {p(0.95):.0f} | {d[-1]:.0f} | {ok} | {lim} | {bad} | {cpu} | {mem} |")
