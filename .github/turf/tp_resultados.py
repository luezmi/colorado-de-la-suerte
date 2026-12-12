#!/usr/bin/env python3
"""Today's (or any day's) race results from turfpremium.com.ar for San Isidro, Palermo or La Plata.
Fallback source; guest login, free. Based on lp_dividendos.py (same mapping/format rules).

Usage: python3 tp_resultados.py "San Isidro" YYYY-MM-DD
Prints JSON {nro: {"llegada": [{puesto, mandil, caballo, jockey}], "dividendos": [{apuesta, mandil, dividendo}]}}
only for races turfpremium already shows with a finish order.

idubi (turfpremium track id): Palermo=1, San Isidro=2, La Plata=3 (the day list page links its
summary with that idubi; verified 2026-12-04 Palermo, 2026-12-05 La Plata, 2026-12-06 San Isidro).
Pages (after guest login /web/web/sesiones/loginvi.php?vis=1):
  day list : gral/resul/resulnrocarr.php?idfec=YYYY/MM/DD[&idubi=N]   -> idcar= links
  summary  : gral/resul/resulnrocarr2.php?idfec=YYYY/MM/DD&idubi=N     -> Ganador/Segundo/Tercero per horse
  race     : gral/resul/resulresultados.php?idcar=N                    -> finish order, horse, jockey, "Apuestas:"
Notes: the race page's per-row "Pagos" column is misaligned, so win/place/show come from the summary.
Each race page is checked for its own "Día: dd/mm/yyyy Hipódromo: X" header; anything else is dropped.
Caballo/jockey are given as the page writes them (title case, e.g. "Point To Point").
"""
import re, sys, json, html, http.cookiejar, urllib.request

TP = 'https://turfpremium.com.ar/web/web/'
IDUBI = {'Palermo': 1, 'San Isidro': 2, 'La Plata': 3}
LEGS = {'Doble': 2, 'Triplo': 3, 'Cuaterna': 4, 'Quintuplo': 5, '5y6': 6}
RENAME = {'Cuaterna 4a': 'Cuaterna', 'Quintuplo 5a': 'Quintuplo', 'Quíntuplo 5a': 'Quintuplo', 'Quíntuplo': 'Quintuplo',
          'Cadena 6a': '5y6', 'Cadena': '5y6', 'Ap. 5 y 6 6a': '5y6', 'Pick 4': 'Cuaterna'}
# not in the wanted list -> skipped quietly: consolation pools (5 of 6, 4 of 5), Doble Place, Palermo's Pick 4
SKIP = re.compile(r'(Cadena|Ap\. 5 y 6) 5a|Quíntuplo 4a|Quintuplo 4a')
POOL = {'Exacta': 2, 'Imperfecta': 2, 'Trifecta': 3, 'Cuatrifecta': 4}
ALLOWED = ['Ganador', 'Segundo', 'Tercero', 'Exacta', 'Imperfecta', 'Trifecta', 'Cuatrifecta',
           'Doble Place', 'Doble', 'Triplo', 'Cuaterna', 'Quintuplo', '5y6']

_cj = http.cookiejar.CookieJar()
_op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_cj))
_op.addheaders = [('User-Agent', 'Mozilla/5.0')]


def get(u):
    return _op.open(u, timeout=40).read().decode('utf8', 'replace')


def txt(h):
    return html.unescape(re.sub(r'\s+', ' ', re.sub(r'<(script|style).*?</\1>|<[^>]+>', ' ', h, flags=re.S)))


def clean(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s))).strip()


def amount(s):  # "61.900" -> "61900.00"
    return f"{int(s.replace('.', '')):.2f}"


def summary(hip, fecha):
    h = get(TP + f'gral/resul/resulnrocarr2.php?idfec={fecha.replace("-", "/")}&idubi={IDUBI[hip]}&idi=es')
    if f'Hipódromo: {hip}' not in txt(h):
        print(f'warn: turfpremium summary is not {hip} for {fecha}', file=sys.stderr)
        return {}
    res = {}
    for tb in re.findall(r'<tbody>(.*?)</tbody>', h, flags=re.S):
        m = re.search(r'class="nronegro15"\s*>(\d+)</a>', tb)
        if not m:
            continue
        rows = re.findall(r'class="nroazul15ns"\s*>(\d+)</a>.*?class="nroverde15"\s*>\((\d+)\)</a>.*?class="arena15"\s*>([^<]*)</a>', tb, flags=re.S)
        res[int(m.group(1))] = [(int(p), str(int(md)), re.findall(r'\d+\.\d+', pays)) for p, md, pays in rows]
    return res


ROW = re.compile(r'<td\s*><a class="nronegro">(\d\d)</a></td>\s*<td\s*>\s*<(?:a|p)\s+class="nro\w*"\s*>\s*(\d+)\s*</(?:a|p)>(.*?)</tr>', re.S)


def races(hip, fecha):
    f = fecha.replace('-', '/')
    ids = set()
    for u in (f'gral/resul/resulnrocarr.php?idfec={f}&idubi={IDUBI[hip]}&idi=es', f'gral/resul/resulnrocarr.php?idfec={f}&idi=es'):
        ids |= set(re.findall(r'idcar=(\d+)', get(TP + u)))
    out = {}
    for idc in sorted(ids, key=int):
        url = TP + f'gral/resul/resulresultados.php?idcar={idc}'
        p = get(url + '&idi=es')
        t = txt(p)
        m = re.search(r'Día: (\d\d/\d\d/\d{4}) Hipódromo: (.+?) Carrera: (\d+)(?: - (\d\d:\d\d))?', t)
        if not m or m.group(2).strip() != hip or m.group(1) != '/'.join(reversed(fecha.split('-'))):
            continue
        llegada = []
        for pos, md, rest in ROW.findall(p):
            e = {'puesto': int(pos), 'mandil': str(int(md))}
            cells = re.findall(r'<a [Cc]lass=\s*"cabaprog"\s*>(.*?)</a>', rest, flags=re.S)
            if cells:
                cab = clean(re.split(r'<font', cells[0], 1)[0])
                if cab:
                    e['caballo'] = cab
            if len(cells) > 1:
                jk = clean(re.split(r'<br', cells[1], 1)[0])
                if jk:
                    e['jockey'] = jk
            llegada.append(e)
        a = re.search(r'Apuestas: (.*?) Temp\. es', t)
        ap = re.findall(r'([A-Za-zÍíú. ]+?(?:\d y \d)?(?: ?\d+a)?|Pick \d): (Vacante|[\d.]+)', a.group(1)) if a else []
        out[int(m.group(3))] = {'hora': m.group(4), 'llegada': llegada, 'apuestas': [(n.strip(), v) for n, v in ap], 'idcar': idc}
    return out


def resultados(hip, fecha, meta=None):
    get(TP + 'sesiones/loginvi.php?vis=1')
    rc = races(hip, fecha)
    sm = summary(hip, fecha)
    rc = {n: r for n, r in rc.items() if r['llegada']}
    win = {n: r['llegada'][0]['mandil'] for n, r in rc.items()}
    res = {}
    for n in sorted(rc):
        r, L = rc[n], []
        orden = [e['mandil'] for e in r['llegada']]
        rows = sorted(sm.get(n, []))
        # sanity: a place/show pool pays every horse in it, so pay counts must step down 3,2,1 (or 2,1,0 ...).
        # turfpremium sometimes leaves the 2nd horse blank and puts its pay on the 3rd (seen SI 2026-12-06 r1);
        # from the first horse that breaks the step, drop its pays and those below it.
        cnt = [len(p) for _, _, p in rows]
        for i in range(1, min(3, len(rows))):
            if cnt[i] < cnt[i - 1] - 1:
                print(f'warn: race {n}: turfpremium place/show pays inconsistent {cnt[:3]}; dropped from puesto {i + 1}', file=sys.stderr)
                rows = rows[:i]
                break
        for pos, md, pays in rows:
            names = ['Ganador', 'Segundo', 'Tercero'][pos - 1:] if pos <= 3 else []
            for nm, v in zip(names, pays):
                L.append({'apuesta': nm, 'mandil': md, 'dividendo': f'{float(v):.2f}'})
        L.sort(key=lambda x: ALLOWED.index(x['apuesta']))
        for name, val in r['apuestas']:
            if SKIP.fullmatch(name):
                continue
            name = RENAME.get(name, name)
            if val == 'Vacante':
                continue
            if name in POOL:
                k = POOL[name]
                if len(orden) < k:
                    continue
                legs = sorted(orden[:2], key=int) if name == 'Imperfecta' else orden[:k]
            elif name == 'Doble Place':  # Lucas 11/12: Palermo paga doble place (ganador anterior + 2.º de esta)
                if (n - 1) not in win or len(orden) < 2:
                    continue
                legs = [win[n - 1], orden[1]]
            elif name in LEGS:
                rr = range(n - LEGS[name] + 1, n + 1)
                if any(x not in win for x in rr):
                    print(f'warn: race {n} {name}: missing leg winner, skipped', file=sys.stderr)
                    continue
                legs = [win[x] for x in rr]
            else:
                print(f'warn: race {n}: unmapped bet {name!r} {val}, skipped', file=sys.stderr)
                continue
            L.append({'apuesta': name, 'mandil': '/'.join(legs), 'dividendo': amount(val)})
        # Lucas 12/12 12:55: no subir dividendos hasta tener la plantilla completa
        # (se publico Ganador 7.80 suelto en SI C2, que despues fue 1.45).
        ap = {x['apuesta'] for x in L}
        plantilla = 'Ganador' in ap and 'Segundo' in ap and (ap & {'Exacta', 'Imperfecta'}) and \
            (len(orden) < 5 or ap & {'Trifecta', 'Cuatrifecta'})
        if not plantilla:
            print(f'warn: race {n}: plantilla incompleta {sorted(ap)}; dividendos retenidos', file=sys.stderr)
            L = []
        res[str(n)] = {'llegada': r['llegada'], 'dividendos': L}
        if meta is not None:
            meta[n] = {'hora': r['hora'], 'idcar': r['idcar'], 'url': TP + f"gral/resul/resulresultados.php?idcar={r['idcar']}"}
    return res


if __name__ == '__main__':
    if len(sys.argv) < 3 or sys.argv[1] not in IDUBI:
        raise SystemExit('usage: tp_resultados.py "San Isidro"|Palermo|"La Plata" YYYY-MM-DD')
    print(json.dumps(resultados(sys.argv[1], sys.argv[2]), ensure_ascii=False, indent=1))
