# Adds agency-format "extracto" (Lotería de la Ciudad ticket) to each official race.
# 2026-12-06 17:56 Lucas: show all dividends x1 (as the track publishes). Previously x2/÷2.
# Combined bets (base $2000) assumed /2 like EXA/TRI (inferred, not verified on a ticket).
# Rule verified vs agency ticket San Isidro 06/12 race 1: simples (GAN/SEG/TER) = official x2; EXA/TRI = official / 2.
import json,sys
COD={'Ganador':('GAN',1,1.0),'Segundo':('SEG',1,1.0),'Tercero':('TER',1,1.0),'Exacta':('EXA',2,1.0),'Trifecta':('TRI',3,1.0),'Imperfecta':('IMP',2,1.0),'Cuatrifecta':('CUA',4,1.0),'Doble Place':('DBL',2,1.0),'Doble':('DBL',2,1.0),'Triplo':('TPL',3,1.0),'Cuaterna':('CTA',4,1.0),'Quintuplo':('QTP',5,1.0),'Quíntuplo':('QTP',5,1.0),'5y6':('5Y6',6,1.0),'Cinco y Seis':('5Y6',6,1.0),'5 y 6':('5Y6',6,1.0),'5y6 6 aciertos':('5Y6',6,1.0),'5y6 5 aciertos':('5Y6',5,1.0),'5y6 (6 aciertos)':('5Y6',6,1.0),'Cadena':('5Y6',5,1.0)}
def fmt(x):
    s=f"{x:,.2f}"; return '$ '+s.replace(',','X').replace('.',',').replace('X','.')
def combo(m):
    return '-'.join(','.join(q.strip().zfill(2) for q in p.split(',')) for p in str(m).replace('-','/').split('/'))
f=sys.argv[1]; d=json.load(open(f))
for h in (d.get('hipodromos') or {}).values():
    if not h: continue
    for c in h.get('carreras',[]):
        if c.get('fuente')=='ticket' and c.get('extracto'): continue  # cargada del ticket: nunca se toca
        ex=[]
        if c.get('estado')=='RESULTADO_OFICIAL':
            last=None
            pos={str(l.get('mandil')).lstrip('0'):l.get('puesto',99) for l in c.get('llegada',[])}
            order=['Ganador','Segundo','Tercero','Exacta','Imperfecta','Trifecta','Cuatrifecta','Doble Place','Doble','Triplo','Cuaterna','Quintuplo','Quíntuplo','5y6','Cinco y Seis','5 y 6','5y6 6 aciertos','5y6 5 aciertos','5y6 (6 aciertos)','Cadena']
            divs=sorted(c.get('dividendos',[]),key=lambda x:(order.index(x['apuesta']) if x.get('apuesta') in order else 9, pos.get(str(x.get('mandil')).split('/')[0].lstrip('0'),99)))
            for x in divs:
                k=COD.get(x.get('apuesta'))
                if not k or not x.get('dividendo'): continue
                cod,hit,mult=k
                # Lucas 11/12: retirados/empates van en UNA linea con coma, como el ticket de Loteria
                # (ej. CTA 02-04-02-07,08,10,11). Antes se partia en una linea por alternativa.
                ex.append({'apu':cod if cod!=last else '','hit':str(hit).zfill(2),'combinacion':combo(x.get('mandil')),'dividendo':fmt(float(x['dividendo'])*mult)})
                last=cod
        c['extracto']=ex
json.dump(d,open(f,'w'),ensure_ascii=False,indent=1)
