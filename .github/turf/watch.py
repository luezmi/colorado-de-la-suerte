#!/usr/bin/env python3
# Vigilante de resultados de turf (Lucas 08/12/2026 18:50: ser competitivos, quedar a 1-2 min de la TV).
# Corre en GitHub Actions: cada 30 s mira turfpremium para las carreras de HOY ya largadas
# y actualiza carreras_hoy.json apenas aparece la llegada o un dividendo nuevo. Nunca inventa datos:
# solo copia lo que muestra turfpremium; una carrera ya cargada desde la fuente oficial no se toca.
import json, os, subprocess, sys, time, datetime

sys.path.insert(0, os.path.dirname(__file__))
import tp_resultados as tp

AR = datetime.timezone(datetime.timedelta(hours=-3))  # Argentina, sin horario de verano
F = 'carreras_hoy.json'
HERE = os.path.dirname(os.path.abspath(__file__))
MAX_MIN = float(os.environ.get('MAX_MIN', '50'))
t0 = time.time()

def now(): return datetime.datetime.now(AR)

def mins(c, n):
    try:
        h, m = map(int, str(c.get('hora', '')).split(':')[:2])
    except Exception:
        return None
    return (n.hour * 60 + n.minute + n.second / 60) - (h * 60 + m)

def sh(*a):
    return subprocess.run(a, capture_output=True, text=True)

prox = [9999]  # minutos hasta la proxima carrera de hoy

def pendientes(d, n):
    prox[0] = 9999
    hoy = n.strftime('%Y-%m-%d'); out = {}; futuras = False
    for name, h in (d.get('hipodromos') or {}).items():
        if not h or h.get('fecha') != hoy: continue
        for c in h.get('carreras', []):
            m = mins(c, n)
            if m is None: continue
            if m < 3:
                futuras = True; prox[0] = min(prox[0], -m); continue
            oficial = c.get('estado') == 'RESULTADO_OFICIAL' and c.get('fuente') != 'turfpremium'
            if not oficial and m <= 120:  # 2 h para tomar incrementos tardios
                out.setdefault(name, []).append(c)
    return out, futuras

def paso():
    sh('git', 'pull', '-q', '--rebase')
    d = json.load(open(F, encoding='utf-8'))
    n = now()
    pend, futuras = pendientes(d, n)
    if not pend:
        if futuras and prox[0] > 15:  # Lucas 10/12: arrancar recien 15 min antes de la 1.a carrera
            print('proxima carrera en', round(prox[0]), 'min: salgo'); return False
        return futuras
    cambio = False
    for name, cs in pend.items():
        try:
            r = tp.resultados(name, n.strftime('%Y-%m-%d'))
        except Exception as e:
            print('turfpremium', name, e); continue
        for c in cs:
            x = r.get(str(c['nro']))
            if not x or not x.get('llegada'): continue
            nueva = len(x.get('dividendos', [])); vieja = len(c.get('dividendos') or [])
            # Lucas 09/12: el hipodromo puede dar un INCREMENTO despues (ej. Ganador 6.50 -> 10.55):
            # actualizar tambien cuando cambia algun valor, no solo cuando hay mas dividendos.
            k = lambda L: sorted((y.get('apuesta'), y.get('mandil'), y.get('dividendo')) for y in (L or []))
            if c.get('llegada') and (nueva < vieja or k(x.get('dividendos')) == k(c.get('dividendos'))): continue
            c['llegada'] = x['llegada']; c['dividendos'] = x['dividendos']
            c['estado'] = 'RESULTADO_OFICIAL'; c['fuente'] = 'turfpremium'
            cambio = True
            print(n.strftime('%H:%M:%S'), name, 'carrera', c['nro'], nueva, 'dividendos')
    if cambio:
        d['actualizado'] = now().strftime('%Y-%m-%d %H:%M')
        json.dump(d, open(F, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        sh(sys.executable, os.path.join(HERE, 'extracto.py'), F)
        sh('git', 'add', F)
        sh('git', 'commit', '-q', '-m', 'Turf ' + d['actualizado'])
        for _ in range(3):
            if sh('git', 'push', '-q').returncode == 0: break
            sh('git', 'pull', '-q', '--rebase')
    return True

while time.time() - t0 < MAX_MIN * 60:
    try:
        seguir = paso()
    except Exception as e:
        print('error', e); seguir = True
    if not seguir:
        print('sin carreras pendientes hoy'); break
    time.sleep(30)
