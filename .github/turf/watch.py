#!/usr/bin/env python3
# Vigilante de resultados de turf (Lucas 08/12/2026 18:50: ser competitivos, quedar a 1-2 min de la TV).
# Corre en GitHub Actions: cada 30 s mira turfpremium para las carreras de HOY ya largadas
# y actualiza carreras_hoy.json apenas aparece la llegada o un dividendo nuevo. Nunca inventa datos.
# Lucas 11/12/2026: ademas, en cada paso cruza cada hipodromo con SU fuente oficial (oficial.py):
#   Palermo -> old.palermo.com.ar, San Isidro -> hipodromosanisidro.com, La Plata -> PDF de resultados.
#   Cuando la oficial trae la carrera completa, pisa llegada+dividendos (fuente='oficial'); turfpremium ya no la toca.
#   La Plata oficial es parcial (solo llegada + Ganador): solo corrige el Ganador y avisa DIFERENCIA.
#   Carreras con fuente='ticket' NUNCA se tocan. Si la oficial falla, sigue con turfpremium.
import json, os, subprocess, sys, time, datetime

sys.path.insert(0, os.path.dirname(__file__))
import tp_resultados as tp
try:
    import oficial
except Exception as e:  # nunca romper el vigilante por la oficial
    print('oficial: no se pudo cargar', e); oficial = None

AR = datetime.timezone(datetime.timedelta(hours=-3))  # Argentina, sin horario de verano
F = 'carreras_hoy.json'
HERE = os.path.dirname(os.path.abspath(__file__))
MAX_MIN = float(os.environ.get('MAX_MIN', '50'))
VENTANA = float(os.environ.get('VENTANA_MIN', '120'))  # 2 h para tomar incrementos tardios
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

def es_cerrada(c):  # cargada por una fuente que no es turfpremium (oficial, ticket, url oficial del agente)
    return c.get('estado') == 'RESULTADO_OFICIAL' and c.get('fuente') != 'turfpremium'

def pendientes(d, n):
    """-> ({hip: [carreras para turfpremium]}, {hip: [carreras para la oficial]}, futuras)"""
    prox[0] = 9999
    hoy = n.strftime('%Y-%m-%d'); out = {}; ofi = {}; futuras = False
    for name, h in (d.get('hipodromos') or {}).items():
        if not h or h.get('fecha') != hoy: continue
        for c in h.get('carreras', []):
            m = mins(c, n)
            if m is None: continue
            if m < 3:
                futuras = True; prox[0] = min(prox[0], -m); continue
            if m > VENTANA or c.get('fuente') == 'ticket': continue
            if not es_cerrada(c):
                out.setdefault(name, []).append(c)
            if c.get('fuente') in (None, 'turfpremium', 'oficial'):
                ofi.setdefault(name, []).append(c)
    return out, ofi, futuras

K = lambda L: sorted((y.get('apuesta'), y.get('mandil'), y.get('dividendo')) for y in (L or []))
LL = lambda L: [(e.get('puesto'), str(e.get('mandil'))) for e in (L or [])]

def nombres(nueva, vieja):
    """Conserva caballo/jockey ya cargados (nombres completos del programa) para el mismo mandil."""
    v = {str(e.get('mandil')): e for e in (vieja or [])}
    out = []
    for e in nueva:
        e = dict(e); o = v.get(str(e['mandil']))
        if o:
            for k in ('caballo', 'jockey'):
                if o.get(k): e[k] = o[k]
        out.append(e)
    return out

def aplicar_oficial(name, c, x, hora):
    """Aplica el resultado oficial x a la carrera c. Devuelve True si cambio algo."""
    if c.get('fuente') == 'ticket' or not x or not x.get('llegada'): return False
    tag = f'{hora} {name} carrera {c["nro"]}'
    if x.get('parcial'):  # La Plata: solo llegada + Ganador
        if not c.get('llegada'):
            c['llegada'] = x['llegada']; c['dividendos'] = list(x['dividendos'])
            c['estado'] = 'RESULTADO_OFICIAL'; c['fuente'] = 'turfpremium'  # sigue abierta para turfpremium
            print(tag, 'llegada oficial (parcial) cargada'); return True
        if LL(c['llegada'])[:3] != LL(x['llegada'])[:3]:
            print(tag, 'DIFERENCIA llegada turfpremium', LL(c['llegada'])[:3], 'oficial', LL(x['llegada'])[:3], '(no se toca: revisar)')
            return False
        g = next((y for y in x['dividendos'] if y['apuesta'] == 'Ganador'), None)
        cg = next((y for y in c.get('dividendos') or [] if y['apuesta'] == 'Ganador'), None)
        if g and cg and (cg['mandil'], cg['dividendo']) != (g['mandil'], g['dividendo']):
            print(tag, 'DIFERENCIA Ganador', cg['mandil'], cg['dividendo'], '-> oficial', g['dividendo'])
            cg['mandil'], cg['dividendo'] = g['mandil'], g['dividendo']; return True
        return False
    if not any(y['apuesta'] == 'Ganador' for y in x.get('dividendos') or []):
        return False  # la oficial todavia no publico los dividendos
    nuevos = list(x['dividendos'])
    tipos = {y['apuesta'] for y in nuevos}
    viejos = c.get('dividendos') or []
    if c.get('fuente') in (None, 'turfpremium'):
        for y in viejos:  # lo que turfpremium trae y la oficial no lista: se deja, con aviso
            if y['apuesta'] not in tipos:
                print(tag, 'DIFERENCIA: turfpremium trae', y['apuesta'], y['mandil'], y['dividendo'], 'y la oficial no lo lista (se deja)')
                nuevos.append(y)
    else:  # ya era oficial: conservar lo que se agrego antes y la oficial dejo de listar
        nuevos += [y for y in viejos if y['apuesta'] not in tipos]
    lleg = nombres(x['llegada'], c.get('llegada'))
    if c.get('fuente') == 'oficial' and K(nuevos) == K(viejos) and LL(lleg) == LL(c.get('llegada')):
        return False
    if c.get('llegada') and c.get('fuente') != 'oficial':
        a, b = set(K(viejos)), set(K(nuevos))
        if LL(c['llegada'])[:4] != LL(lleg)[:4]:
            print(tag, 'DIFERENCIA llegada', LL(c['llegada'])[:4], '-> oficial', LL(lleg)[:4])
        for y in sorted(a - b): print(tag, 'DIFERENCIA corregido (turfpremium)', y)
        for y in sorted(b - a): print(tag, '               oficial ->', y)
    c['llegada'] = lleg; c['dividendos'] = nuevos
    c['estado'] = 'RESULTADO_OFICIAL'; c['fuente'] = 'oficial'
    print(tag, 'oficial', len(nuevos), 'dividendos')
    return True

def paso():
    sh('git', 'pull', '-q', '--rebase')
    d = json.load(open(F, encoding='utf-8'))
    n = now(); hoy = n.strftime('%Y-%m-%d'); hora = n.strftime('%H:%M:%S')
    pend, ofi, futuras = pendientes(d, n)
    if not pend and not ofi:
        if futuras and prox[0] > 15:  # Lucas 10/12: arrancar recien 15 min antes de la 1.a carrera
            print('proxima carrera en', round(prox[0]), 'min: salgo'); return False
        return futuras
    cambio = False
    for name, cs in pend.items():
        try:
            r = tp.resultados(name, hoy)
        except Exception as e:
            print('turfpremium', name, e); continue
        for c in cs:
            if es_cerrada(c) or c.get('fuente') == 'ticket': continue
            x = r.get(str(c['nro']))
            if not x or not x.get('llegada'): continue
            nueva = len(x.get('dividendos', [])); vieja = len(c.get('dividendos') or [])
            # Lucas 09/12: el hipodromo puede dar un INCREMENTO despues (ej. Ganador 6.50 -> 10.55):
            # actualizar tambien cuando cambia algun valor, no solo cuando hay mas dividendos.
            if c.get('llegada') and (nueva < vieja or K(x.get('dividendos')) == K(c.get('dividendos'))): continue
            c['llegada'] = nombres(x['llegada'], c.get('llegada')); c['dividendos'] = x['dividendos']
            c['estado'] = 'RESULTADO_OFICIAL'; c['fuente'] = 'turfpremium'
            cambio = True
            print(hora, name, 'carrera', c['nro'], nueva, 'dividendos (turfpremium)')
    if oficial is not None:
        for name, cs in ofi.items():
            try:
                r = oficial.resultados(name, hoy)
            except Exception as e:
                print('oficial', name, e); continue
            for c in cs:
                try:
                    cambio = aplicar_oficial(name, c, r.get(str(c['nro'])), hora) or cambio
                except Exception as e:
                    print('oficial', name, c.get('nro'), e)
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

if __name__ == '__main__':
    while time.time() - t0 < MAX_MIN * 60:
        try:
            seguir = paso()
        except Exception as e:
            print('error', e); seguir = True
        if not seguir:
            print('sin carreras pendientes hoy'); break
        time.sleep(30)
