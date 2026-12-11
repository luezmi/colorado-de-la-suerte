#!/usr/bin/env python3
"""Resultados desde la fuente OFICIAL de cada hipodromo (Lucas 11/12/2026: cruzar cada hipodromo con SU oficial).

resultados(hip, fecha) -> {nro(str): {"llegada": [...], "dividendos": [{apuesta, mandil, dividendo}], "parcial": bool}}
Mismo formato que tp_resultados.resultados(). Solo carreras que la oficial ya muestra con llegada.

  Palermo    : https://old.palermo.com.ar/es/turf/ver-carreras/<id>   (id del dia: calendario-de-carreras,
               <li> del dia con enlace ver-dia/<id>). Trae "Marcador Oficial" con combinaciones y retirados ("9,11").
               Palermo lista DOBLE varias veces sin decir cual es Doble Place: ultima pata = ganador -> Doble,
               = 2.o -> Doble Place, otra (retirado/empate) -> la etiqueta de la entrada con el mismo dividendo, o Doble.
               "N DE M" con N<M (consuelo 5 de 6) se omite, igual que con turfpremium.
  San Isidro : https://hipodromosanisidro.com/programacion/programa-oficial/<YYYY-MM-DD> (JSON Inertia data-page;
               si no responde directo, via r.jina.ai). Solo carreras estado RESULTADO_OFICIAL con dividendos.
               "Cadena" (6 patas) = 5y6; si hay mas de una Cadena/Quintuplo/etc con distinto monto, la mayor es la
               principal y las menores (consuelo) se omiten.
  La Plata   : http://www.hipodromolaplata.gba.gov.ar/hplp/ih_carreraspdf/06_resultados/<YYYY-MM-DD>_resultado.pdf
               El sitio oficial solo publica llegada + "Pago" (Ganador); no publica dividendos combinados.
               -> parcial=True: se usa para verificar/corregir llegada y Ganador; el resto sigue de turfpremium.
               Necesita pdftotext (poppler-utils); si no esta, La Plata oficial se omite.
"""
import re, sys, json, html, subprocess, os, tempfile, urllib.request

UA = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36'}
PAL = 'https://old.palermo.com.ar/es/turf/'
SI = 'https://hipodromosanisidro.com/programacion/programa-oficial/'
LP = 'http://www.hipodromolaplata.gba.gov.ar/hplp/ih_carreraspdf/06_resultados/'
ORDER = ['Ganador', 'Segundo', 'Tercero', 'Exacta', 'Imperfecta', 'Trifecta', 'Cuatrifecta',
         'Doble Place', 'Doble', 'Triplo', 'Cuaterna', 'Quintuplo', '5y6']
MULTI = {'Triplo', 'Cuaterna', 'Quintuplo', '5y6'}
URLS = {}  # hip -> url usada (para el log / fuente)


def get(u, timeout=30, raw=False):
    req = urllib.request.Request(u, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        b = r.read()
    return b if raw else b.decode('utf-8', 'replace')


def cells(h):
    t = re.sub(r'<(script|style).*?</\1>', '', h, flags=re.S)
    t = html.unescape(re.sub(r'\s*\|[\s|]*', '|', re.sub(r'<[^>]+>', '|', t)))
    return [x.strip() for x in t.split('|')]


def money(s):  # "19.950,00" -> "19950.00" ; "1.100" -> "1100.00"
    s = s.strip()
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    elif re.fullmatch(r'\d{1,3}(\.\d{3})+', s):
        s = s.replace('.', '')
    return f'{float(s):.2f}'


def simple(s):  # "2.1" -> "2.10" ; "0" -> None
    try:
        v = float(s.replace(',', '.'))
    except ValueError:
        return None
    return f'{v:.2f}' if v > 0 else None


def legs(m):  # normaliza marcador: "08-09,11/05" -> "8/9,11/5"
    parts = re.split(r'[/-]', str(m).strip())
    return '/'.join(','.join(str(int(x)) if x.strip().isdigit() else x.strip() for x in p.split(',')) for p in parts)


def title(s):
    return ' '.join(w.capitalize() for w in s.split())


def sort_divs(L, lleg):
    pos = {e['mandil']: e['puesto'] for e in lleg}
    return sorted(L, key=lambda x: (ORDER.index(x['apuesta']) if x['apuesta'] in ORDER else 99,
                                    pos.get(x['mandil'].split('/')[0], 99) if x['apuesta'] in ('Ganador', 'Segundo', 'Tercero') else 0))


def consuelo(L, why):
    """Para Triplo/Cuaterna/Quintuplo/5y6 repetidos: los de menor monto que el maximo son consuelo -> fuera."""
    out = []
    for x in L:
        if x['apuesta'] in MULTI:
            mx = max(float(y['dividendo']) for y in L if y['apuesta'] == x['apuesta'])
            if float(x['dividendo']) < mx:
                print(f'oficial {why}: {x["apuesta"]} {x["mandil"]} {x["dividendo"]} parece consuelo (hay uno mayor), omitido', file=sys.stderr)
                continue
        out.append(x)
    return out


# ---------------- Palermo ----------------
PAL_MAP = {'GANADOR': 'Ganador', 'EXACTA': 'Exacta', 'IMPERFECTA': 'Imperfecta', 'TRIFECTA': 'Trifecta',
           'CUATRIFECTA': 'Cuatrifecta', 'DOBLE': 'Doble', 'DOBLE PLACE': 'Doble Place', 'TRIPLO': 'Triplo',
           'CUATERNA': 'Cuaterna', 'PICK CUATRO': 'Cuaterna', 'PICK 4': 'Cuaterna', 'QUINTUPLO': 'Quintuplo',
           'QUÍNTUPLO': 'Quintuplo', 'CINCO Y SEIS': '5y6', '5 Y 6': '5y6', 'CADENA': '5y6'}


_PID = {}


def palermo_id(fecha):
    if _PID.get(fecha):
        return _PID[fecha]
    y, m, d = map(int, fecha.split('-'))
    h = get(PAL + 'calendario-de-carreras', timeout=40)
    i = h.find('calendario_mes_nombre">%s&nbsp;%d' % (['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto',
                                                         'Septiembre', 'Octubre', 'Noviembre', 'Diciembre'][m - 1], y))
    if i < 0:
        return None
    j = h.find('calendario_mes_nombre', i + 30)
    blk = h[i:j if j > 0 else len(h)]
    mm = re.search(r'ver-(?:dia|carreras)/(\d+)"\s*>\s*%d\s*<' % d, blk)
    if mm:
        _PID[fecha] = mm.group(1)
    return mm.group(1) if mm else None


def palermo(fecha):
    pid = palermo_id(fecha)
    if not pid:
        return {}
    url = PAL + f'ver-carreras/{pid}'
    URLS['Palermo'] = url
    T = cells(get(url, timeout=60))
    res = {}
    idx = [k for k, x in enumerate(T) if re.match(r'Nro\. \d+ - ', x)]
    for a, k in enumerate(idx):
        seg = T[k:idx[a + 1] if a + 1 < len(idx) else len(T)]
        nro = int(re.match(r'Nro\. (\d+)', seg[0]).group(1))
        try:
            f = seg[seg.index('FECHA') + 7]
        except (ValueError, IndexError):
            continue
        if f != '/'.join(reversed(fecha.split('-'))):
            continue
        if 'Dividendos' not in seg or 'Apuesta' not in seg:
            continue
        lleg, byname = [], {}
        for b in range(len(seg) - 6):
            if seg[b] == 'PAGARIA' and seg[b + 1].isdigit() and seg[b + 2].isdigit():
                p, md, cab, jk = int(seg[b + 1]), str(int(seg[b + 2])), seg[b + 3], seg[b + 6]
                byname.setdefault(cab.upper(), md)
                lleg.append({'puesto': p, 'mandil': md, 'caballo': title(cab), 'jockey': title(jk)})
        if not lleg:
            continue
        lleg.sort(key=lambda e: e['puesto'])
        D = seg[seg.index('Dividendos'):]
        L = []
        b = D.index('3ro.') + 1 if '3ro.' in D else len(D)
        while b + 4 < len(D) and D[b].isdigit():
            md = byname.get(D[b + 1].upper()) or next((e['mandil'] for e in lleg if e['puesto'] == int(D[b])), None)
            for ap, v in zip(('Ganador', 'Segundo', 'Tercero'), D[b + 2:b + 5]):
                v = simple(v)
                if v and md:
                    L.append({'apuesta': ap, 'mandil': md, 'dividendo': v})
            b += 5
        c = D.index('Apuesta') + 3
        raw = []
        while c + 2 < len(D) and re.fullmatch(r'[A-ZÁÉÍÓÚÑ0-9 ]+', D[c] or '') and re.fullmatch(r'[\d,/ -]+', D[c + 1] or ''):
            ap, mk = D[c], D[c + 1]
            ac = None
            if re.fullmatch(r'\d+ DE \d+', D[c + 2]):
                ac, dv = D[c + 2], D[c + 3]; c += 4
            else:
                dv = D[c + 2]; c += 3
            raw.append((ap, mk, ac, dv))
        win = {e['mandil'] for e in lleg if e['puesto'] == 1}
        seg2 = {e['mandil'] for e in lleg if e['puesto'] == 2}
        dob = []
        for ap, mk, ac, dv in raw:
            name = PAL_MAP.get(ap)
            if not name:
                print(f'oficial Palermo C{nro}: apuesta no mapeada {ap!r} {mk} {dv}, omitida', file=sys.stderr); continue
            if ac:
                n1, n2 = map(int, ac.split(' DE '))
                if n1 < n2:
                    continue  # consuelo (5 de 6)
            try:
                v = money(dv)
            except ValueError:
                continue  # Vacante, etc.
            e = {'apuesta': name, 'mandil': legs(mk), 'dividendo': v}
            (dob if name == 'Doble' else L).append(e)
        # DOBLE repetido: clasificar por la ultima pata
        for e in dob:
            last = set(e['mandil'].split('/')[-1].split(','))
            if last & win:
                e['apuesta'] = 'Doble'
            elif last & seg2:
                e['apuesta'] = 'Doble Place'
            else:
                e['apuesta'] = None
        for e in dob:
            if e['apuesta'] is None:
                same = [x['apuesta'] for x in dob if x['apuesta'] and x['dividendo'] == e['dividendo']]
                e['apuesta'] = same[0] if same else 'Doble'
        L += dob
        res[str(nro)] = {'llegada': lleg, 'dividendos': sort_divs(consuelo(L, f'Palermo C{nro}'), lleg), 'parcial': False}
    return res


# ---------------- San Isidro ----------------
SI_MAP = {'Ganador': 'Ganador', 'Segundo': 'Segundo', 'Tercero': 'Tercero', 'Exacta': 'Exacta', 'Imperfecta': 'Imperfecta',
          'Trifecta': 'Trifecta', 'Cuatrifecta': 'Cuatrifecta', 'Doble': 'Doble', 'Triplo': 'Triplo', 'Cuaterna': 'Cuaterna',
          'Quintuplo': 'Quintuplo', 'Quíntuplo': 'Quintuplo', 'Cadena': '5y6', '5 y 6': '5y6', 'Cinco y Seis': '5y6'}


def _si_page(fecha):
    url = SI + fecha
    URLS['San Isidro'] = url
    for u, hdr in ((url, None), ('https://r.jina.ai/' + url, {'X-Return-Format': 'html'})):
        try:
            req = urllib.request.Request(u, headers=dict(UA, **(hdr or {})))
            with urllib.request.urlopen(req, timeout=60 if hdr else 25) as r:
                s = r.read().decode('utf-8', 'replace')
            m = re.search(r'<script data-page="app"[^>]*>(.*?)</script>', s, re.S)
            if m:
                return json.loads(html.unescape(m.group(1)) if m.group(1).lstrip().startswith('{&') else m.group(1))
            m = re.search(r'data-page="([^"]+)"', s)
            if m:
                return json.loads(html.unescape(m.group(1)))
        except Exception as e:
            print('oficial San Isidro', u[:60], e, file=sys.stderr)
    return None


def san_isidro(fecha):
    d = _si_page(fecha)
    if not d:
        return {}
    races = []

    def find(o):
        if isinstance(o, dict):
            if 'dividendos' in o and 'orden' in o and 'hora' in o:
                races.append(o); return
            for v in o.values():
                find(v)
        elif isinstance(o, list):
            for v in o:
                find(v)
    find(d.get('props', d))
    pf = (d.get('props') or {}).get('fecha')
    if pf and str(pf)[:10] != fecha:
        print('oficial San Isidro: la pagina es de', pf, file=sys.stderr); return {}
    res = {}
    for r in races:
        if r.get('estado') != 'RESULTADO_OFICIAL' or not r.get('dividendos'):
            continue
        ins = []

        def fi(o):
            if isinstance(o, dict):
                if 'puesto' in o and 'jockey' in o:
                    ins.append(o)
                for v in o.values():
                    fi(v)
            elif isinstance(o, list):
                for v in o:
                    fi(v)
        fi(r.get('inscripciones') or [])
        lleg = []
        for i in sorted([i for i in ins if isinstance(i.get('puesto'), int) and i['puesto'] > 0], key=lambda i: i['puesto']):
            md = str(i.get('orden') or i.get('mandil') or '').strip()
            md = str(int(md)) if md.isdigit() else md
            lleg.append({'puesto': i['puesto'], 'mandil': md, 'caballo': title(i.get('ejemplar_nombre') or ''), 'jockey': title(i.get('jockey') or '')})
        if not lleg:
            continue
        L = []
        for x in r['dividendos']:
            ley = (x.get('leyenda') or '').strip()
            name = SI_MAP.get(ley)
            if not name:
                print(f'oficial San Isidro C{r["orden"]}: apuesta no mapeada {ley!r}, omitida', file=sys.stderr); continue
            try:
                v = f'{float(str(x.get("dividendo")).replace(",", "")):.2f}'
            except ValueError:
                continue
            if float(v) <= 0:
                continue
            L.append({'apuesta': name, 'mandil': legs(x.get('mandil') or x.get('marcador') or ''), 'dividendo': v})
        res[str(int(r['orden']))] = {'llegada': lleg, 'dividendos': sort_divs(consuelo(L, f'San Isidro C{r["orden"]}'), lleg), 'parcial': False}
    return res


# ---------------- La Plata (solo llegada + Ganador) ----------------
def la_plata(fecha):
    url = LP + f'{fecha}_resultado.pdf'
    URLS['La Plata'] = url
    try:
        b = get(url, timeout=40, raw=True)
    except Exception as e:
        if '404' not in str(e):
            print('oficial La Plata', e, file=sys.stderr)
        return {}
    if not b.startswith(b'%PDF'):
        return {}
    with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
        f.write(b); pdf = f.name
    try:
        lay = subprocess.run(['pdftotext', '-layout', pdf, '-'], capture_output=True, text=True, timeout=60).stdout
    except FileNotFoundError:
        print('oficial La Plata: falta pdftotext, se omite', file=sys.stderr); return {}
    finally:
        os.unlink(pdf)
    m = re.search(r'Reuni[oó]n del d[ií]a:\s*(\d+)/(\d+)/(\d{4})', lay)
    if not m or '%04d-%02d-%02d' % (int(m.group(3)), int(m.group(2)), int(m.group(1))) != fecha:
        return {}
    res = {}
    for blk in re.split(r'(?=^\s*\d+\s*ª\s*Carrera)', lay, flags=re.M)[1:]:
        mn = re.match(r'\s*(\d+)\s*ª\s*Carrera', blk)
        if not mn or 'Tiempo:' not in blk:
            continue
        nro = int(mn.group(1))
        if str(nro) in res:
            continue
        lleg, pago1 = [], None
        lines = blk.splitlines()
        for li, ln in enumerate(lines):
            mm = re.match(r'^(\d\d)\s+(\d\d)\s+(.+?)\s{2,}(.+?)\s{2,}', ln)
            if not mm:
                continue
            p = int(mm.group(1))
            jk = re.sub(r'\s*-\s*\d*\s*$', '', mm.group(4)).strip()
            lleg.append({'puesto': p, 'mandil': str(int(mm.group(2))), 'caballo': title(mm.group(3)), 'jockey': title(jk)})
            if p == 1 and pago1 is None:
                for ln2 in [ln] + lines[li + 1:li + 4]:  # la fila puede partirse en 2-3 renglones
                    if ln2 is not ln and re.match(r'^(\d\d|NC)\s+\d\d\s', ln2):
                        break
                    pg = re.findall(r'\s(\d+\.\d\d)\s', ' ' + ln2 + ' ')
                    if pg:
                        pago1 = pg[0]; break
        if not lleg or lleg[0]['puesto'] != 1:
            continue
        L = [{'apuesta': 'Ganador', 'mandil': lleg[0]['mandil'], 'dividendo': f'{float(pago1):.2f}'}] if pago1 and float(pago1) > 0 else []
        res[str(nro)] = {'llegada': lleg, 'dividendos': L, 'parcial': True}
    return res


FUN = {'Palermo': palermo, 'San Isidro': san_isidro, 'La Plata': la_plata}


def resultados(hip, fecha):
    return FUN[hip](fecha)


if __name__ == '__main__':
    if len(sys.argv) < 3 or sys.argv[1] not in FUN:
        raise SystemExit('uso: oficial.py Palermo|"San Isidro"|"La Plata" YYYY-MM-DD')
    print(json.dumps(resultados(sys.argv[1], sys.argv[2]), ensure_ascii=False, indent=1))
    print('fuente:', URLS.get(sys.argv[1]), file=sys.stderr)
