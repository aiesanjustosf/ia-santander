from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import re, unicodedata
import fitz
import pandas as pd

CATEGORIES = ['Comisiones 21%', 'Intereses 10,5%', 'Intereses 21%', 'IVA 21%', 'IVA 10,5%', 'Percepción IVA 3%', 'Percepción IVA 1,5%', 'Percepción IVA sin alícuota', 'Gastos exentos / no gravados', 'Impuesto de Sellos', 'Ley 25.413 débitos', 'Ley 25.413 créditos', 'SIRCREB', 'Otras percepciones IIBB', 'Préstamos / cuotas', 'Transferencias', 'Haberes', 'Depósitos', 'Cheques', 'Inversiones', 'Otros movimientos', 'Revisar']
OPERATIVE = CATEGORIES[:14]
COLUMNS = ['ID','Fecha','Cuenta','Descripción','Origen','Débito','Crédito','Saldo','Página PDF','Categoría','Observaciones']
AMOUNT = r'\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}'
MONEY = re.compile(r'(?:pesos|\$)\s*(?P<minus>menos\s*|-\s*)?(?P<value>'+AMOUNT+r')',re.I)
DATE = r'\d{2}/\d{2}/\d{2,4}'
ACCOUNT = re.compile(r'Cuenta Corriente(?: en pesos)?\s+N[º°o.]\s*([\d-]+/\d+)',re.I)

def norm(s):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFD',s.lower()) if unicodedata.category(c)!='Mn').split())

def cents(s): return int(Decimal(s.replace('.','').replace(',','.'))*100)
def pesos(v): return v/100

def money(s): return [(-1 if m['minus'] else 1)*cents(m['value']) for m in MONEY.finditer(s)]

def classify(desc, debit, credit):
    t=norm(desc)
    if '25413' in t.replace('.','') or '25 413' in t:
        if 'credito' in t: return 'Ley 25.413 créditos'
        if 'debito' in t: return 'Ley 25.413 débitos'
        return 'Revisar'
    if 'sircreb' in t: return 'SIRCREB'
    if 'sello' in t: return 'Impuesto de Sellos'
    if ('iva' in t and 'percep' in t) or '2408' in t:
        if re.search(r'1[,.]5\s*%',t): return 'Percepción IVA 1,5%'
        if re.search(r'(?<![\d,.])3\s*%',t): return 'Percepción IVA 3%'
        return 'Percepción IVA sin alícuota'
    if 'iva' in t:
        if '10,5' in t or '10.5' in t: return 'IVA 10,5%'
        if re.search(r'21\s*%',t): return 'IVA 21%'
        if 'exento' in t or 'no gravado' in t: return 'Gastos exentos / no gravados'
        return 'Revisar'
    if 'iibb' in t or 'ingresos brutos' in t: return 'Otras percepciones IIBB'
    if ('exent' in t or 'no gravad' in t) and any(k in t for k in ['comision','gasto','cargo','interes']): return 'Gastos exentos / no gravados'
    if 'interes' in t and ('descubierto' in t or 'adelanto' in t): return 'Intereses 10,5%'
    if 'prestamo' in t or 'cuota' in t or 'amortizacion' in t: return 'Préstamos / cuotas'
    if 'interes' in t: return 'Intereses 21%' if '21%' in t else 'Revisar'
    if 'comision' in t: return 'Comisiones 21%'
    if any(k in t for k in ['transfer','interbanking','ctas propias','cuentas propias']): return 'Transferencias'
    if 'haberes' in t or 'sueldo' in t: return 'Haberes'
    if 'deposito' in t: return 'Depósitos'
    if 'cheque' in t or 'echeq' in t: return 'Cheques'
    if any(k in t for k in ['inversion','fondo comun','plazo fijo','rescate','suscripcion']): return 'Inversiones'
    if any(k in t for k in ['gasto','cargo','impuesto','retencion','percepcion','mantenimiento','servicio de cuenta','debito automatico','debito directo']): return 'Revisar'
    if any(k in t for k in ['pago','extraccion','compra','acreditacion','cobranza']): return 'Otros movimientos'
    return 'Revisar'

@dataclass
class Statement:
    company: str
    cuit: str
    month: int
    year: int
    accounts: list[str]
    movements: pd.DataFrame
    initial: dict = field(default_factory=dict)
    final: dict = field(default_factory=dict)
    taxes: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    name: str = ''
    start: str = ''
    end: str = ''
    issues: dict = field(default_factory=dict)


def parse_date(s): return datetime.strptime(s,'%d/%m/%Y' if len(s)==10 else '%d/%m/%y')

def parse_santander(data:bytes, name:str=''):
    with fitz.open(stream=data,filetype='pdf') as doc:
        if doc.is_encrypted: raise ValueError('PDF protegido con contraseña.')
        texts=[p.get_text() for p in doc]
        first=texts[0] if texts else ''
        if 'santander' not in norm(first): raise ValueError('No se identificó un resumen Santander Argentina.')
        start=re.search(r'Desde:\s*('+DATE+')',first,re.I)
        end=re.search(r'Hasta:\s*('+DATE+')',first,re.I)
        if not start or not end: raise ValueError('No se identificó el período del resumen.')
        start,end=start[1],end[1]; closing=parse_date(end); opening=parse_date(start)
        company=re.search(r'Resumen de cuenta\s*\n\s*(.*?)\s*\n\s*CUIT',first,re.I|re.S)
        cuit=re.search(r'CUIT:\s*(\d{2})\s*-\s*(\d{8})\s*-\s*(\d)',first,re.I)
        s=Statement(' '.join(company[1].split()) if company else 'Titular no identificado','-'.join(cuit.groups()) if cuit else '',closing.month,closing.year,[],pd.DataFrame(columns=COLUMNS),name=name,start=start,end=end)
        rows=[]; running={}; account=None; currency='pesos'; tax_account=None
        for i,(page,txt) in enumerate(zip(doc,texts),1):
            # Locate transaction columns by their actual PDF positions, not by the description.
            words=page.get_text('words'); header=[w for w in words if w[4]=='Débito']; headers=[w for w in words if w[4]=='Crédito']
            if header and headers and 'Saldo en cuenta' in txt:
                # Right edges of the monetary columns: from the headings and the fixed margin.
                dx=header[0][2]; cx=headers[0][2]; sx=cx+(cx-dx)
                amount_words=[w for w in words if re.fullmatch(AMOUNT,w[4]) and w[1]>header[0][3] and min(abs(w[2]-dx),abs(w[2]-cx),abs(w[2]-sx))<13]
                amount_words.sort(key=lambda w:(round(w[1],1),w[0]))
                candidates=[]
                for w in amount_words:
                    if not candidates or abs(w[1]-candidates[-1][0][1])>3: candidates.append([w])
                    else: candidates[-1].append(w)
                cursor=0
                # Stop before tax details, loan rate tables or notices.
                main=re.split(r'\n\s*Detalle impositivo|\n\s*Tasas de Acuerdos|\n\s*Cambio de comisiones',txt,flags=re.I)[0]
                tokens=re.split(r'(?m)(?=^Cuenta Corriente(?: en pesos)?\s+N[º°o.]\s*\d|^Movimientos en (?:pesos|d[oó]lares))',main)
                for part in tokens:
                    if re.match(r'Movimientos en d[oó]lares',part,re.I): currency='dólares'; continue
                    if re.match(r'Movimientos en pesos',part,re.I): currency='pesos'; continue
                    am=ACCOUNT.match(part)
                    if am: account=am[1]
                    if 'Saldo en cuenta' not in part: continue
                    if not account: raise ValueError(f'Página {i}: tabla sin número de cuenta.')
                    if currency!='pesos':
                        raise ValueError('Esta versión admite cuentas en pesos; el PDF contiene movimientos en moneda extranjera.')
                    if account not in s.accounts: s.accounts.append(account)
                    body=part.split('Saldo en cuenta',1)[1]
                    # Explicit closing balances are independent of the movement sum.
                    fin=re.search(r'(?im)^Saldo (?:total|final)\s*\n\s*((?:pesos|\$)[^\n]+)',body)
                    if fin and money(fin[1]): s.final[account]=money(fin[1])[0]
                    body=re.split(r'(?im)^Saldo (?:total|final)\s*$|^\* Salvo error|^\d+\s*-\s*\d+\s*$',body)[0]
                    chunks=re.split(r'(?m)^('+DATE+r')(?=\s|$)',body)
                    for j in range(1,len(chunks),2):
                        date=chunks[j]; content=chunks[j+1].strip()
                        amount_lines=re.search(r'(?im)^\s*(?:pesos|\$)\s*(?:menos\s*|-\s*)?(?:'+AMOUNT+r')',content)
                        vals=money(content[amount_lines.start():]) if amount_lines else []
                        desc=content[:amount_lines.start()].strip() if amount_lines else content
                        if norm(desc).startswith('saldo inicial'):
                            if len(vals)!=1: raise ValueError(f'Página {i}: saldo inicial ilegible.')
                            if account in running and running[account]!=vals[0]: s.issues[account]=s.issues.get(account,0)+1
                            if account not in s.initial: s.initial[account]=vals[0]
                            running[account]=vals[0]
                            # consume the matching amount row if present
                            while cursor<len(candidates):
                                group=candidates[cursor]; cursor+=1
                                if [cents(w[4]) for w in group]==[abs(vals[0])]: break
                            continue
                        if len(vals) not in (2,3): raise ValueError(f'Página {i}, {date}: movimiento sin importes completos ({desc[:80]}).')
                        # The last value is the running balance. Match the amount row in visual order.
                        match=None
                        for k in range(cursor,len(candidates)):
                            group=candidates[k]
                            if [cents(w[4]) for w in group]==[abs(v) for v in vals]: match=group; cursor=k+1; break
                        if match is None: raise ValueError(f'Página {i}, {date}: no se pudieron verificar las columnas débito/crédito ({desc[:60]}).')
                        debit=credit=0
                        for w,v in zip(match[:-1],vals[:-1]):
                            if abs(w[2]-dx)<13: debit+=abs(v)
                            elif abs(w[2]-cx)<13: credit+=abs(v)
                            else: raise ValueError(f'Página {i}: columna de importe no reconocida.')
                        balance=vals[-1]
                        if account not in running or running[account]+credit-debit!=balance:
                            s.issues[account]=s.issues.get(account,0)+1
                            s.warnings.append(f'Página {i}, {date}: salto de saldo en cuenta {account}. Revisar integridad del PDF.')
                        running[account]=balance
                        dt=parse_date(date)
                        if dt<opening or dt>closing:
                            s.warnings.append(f'Página {i}: movimiento fuera del período ({date}).'); continue
                        if (dt.year,dt.month)!=(closing.year,closing.month):
                            # A prior-month effective movement contributes to the opening balance, not the operating month.
                            if account in s.initial: s.initial[account]+=credit-debit
                            s.warnings.append(f'Movimiento de {date} excluido del mes de cierre; se ajustó el saldo inicial del mes.'); continue
                        lines=desc.splitlines(); receipt=''
                        if lines:
                            m=re.match(r'^(\d+)\s*(.*)$',lines[0].strip())
                            if m: receipt=m[1]; lines=([m[2]] if m[2] else [])+lines[1:]
                        description=lines[0].strip() if lines else 'Sin descripción'; extra=' | '.join(x.strip() for x in lines[1:] if x.strip())
                        source=' · '.join(x for x in [receipt,extra] if x)
                        cat=classify(description,debit,credit)
                        obs=''
                        if cat=='Percepción IVA sin alícuota':
                            # Infer only from immediately preceding related VAT charge and net base, with cent tolerance.
                            recent=[r for r in rows[-5:] if r['Cuenta']==account and r['Fecha']==dt.strftime('%d/%m/%Y')]
                            possibilities=[]
                            for r in recent:
                                if r['Categoría'] not in ['Comisiones 21%','Intereses 10,5%','Intereses 21%']: continue
                                base=Decimal(str(r['Débito']-r['Crédito']))*100
                                rate=Decimal('.105') if r['Categoría']=='Intereses 10,5%' else Decimal('.21')
                                p_rate=Decimal('.015') if rate==Decimal('.105') else Decimal('.03')
                                expected=int((base*p_rate).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
                                expected_iva=int((base*rate).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
                                if abs(expected-(debit-credit))<=1 and any(v['Categoría']==('IVA 10,5%' if rate==Decimal('.105') else 'IVA 21%') and abs(round((v['Débito']-v['Crédito'])*100)-expected_iva)<=1 for v in recent):
                                    possibilities.append('Percepción IVA 1,5%' if rate==Decimal('.105') else 'Percepción IVA 3%')
                            if len(set(possibilities))==1:
                                cat=possibilities[0]; obs='Alícuota inferida por base e IVA relacionados; verificar imputación.'
                            else: obs='Alícuota no discriminada por el banco; verificar.'
                        rows.append(dict(zip(COLUMNS,[len(rows)+1,dt.strftime('%d/%m/%Y'),account,description,source,pesos(debit),pesos(credit),pesos(balance),i,cat,obs])))
            # Tax section only: never include its totals in transactions.
            if re.search(r'Detalle impositivo',txt,re.I): tax_account=None
            if re.search(r'Detalle impositivo',txt,re.I) or (tax_account and 'Tipo de impuesto' in txt):
                tax_text=re.split(r'Detalle impositivo',txt,flags=re.I)[-1]
                for block in re.split(r'(?m)(?=^Cuenta Corriente en pesos)',tax_text):
                    a=ACCOUNT.search(block)
                    if a: tax_account=a[1]
                    if not tax_account: continue
                    t=norm(block); items=s.taxes.setdefault(tax_account,{})
                    patterns={'Ley 25.413 créditos':r'total retencion impuesto ley 25\.?413 por creditos','Ley 25.413 débitos':r'total retencion impuesto ley 25\.?413 por debitos','Computable créditos':r'por retencion impuesto ley 25\.?413 por creditos alicuota\s*[\d,.]+\s*%','Computable débitos':r'por retencion impuesto ley 25\.?413 por debitos alicuota\s*[\d,.]+\s*%','SIRCREB':r'total retencion regimen de recaudacion sircreb(?: en el periodo de emision)?'}
                    for key,pat in patterns.items():
                        m=re.search(pat+r'\s*((?:pesos|\$)\s*(?:menos\s*)?(?:'+AMOUNT+r'))',t)
                        if m: items[key]=money(m[1])[0]
        if not s.accounts: raise ValueError('No se encontró la tabla de movimientos en pesos; verificar formato o PDF escaneado.')
        s.movements=pd.DataFrame(rows,columns=COLUMNS)
        for a in s.accounts:
            if a not in s.final: s.warnings.append(f'Cuenta {a}: no se identificó un saldo final explícito.')
            if a not in s.initial: s.warnings.append(f'Cuenta {a}: no se identificó el saldo inicial.')
        return s


def breakdown(df):
    by={c:round(float((df.loc[df['Categoría']==c,'Débito']-df.loc[df['Categoría']==c,'Crédito']).sum()),2) for c in CATEGORIES}
    return {**by,'Neto 21%':round(by['Comisiones 21%']+by['Intereses 21%'],2),'Neto 10,5%':by['Intereses 10,5%'],'Bruto 21%':round(by['Comisiones 21%']+by['Intereses 21%']+by['IVA 21%'],2),'Bruto 10,5%':round(by['Intereses 10,5%']+by['IVA 10,5%'],2),'Total percepciones IVA':round(sum(by[k] for k in ['Percepción IVA 3%','Percepción IVA 1,5%','Percepción IVA sin alícuota']),2),'Total Ley 25.413':round(by['Ley 25.413 débitos']+by['Ley 25.413 créditos'],2),'Total operativo':round(sum(by[k] for k in OPERATIVE),2)}

SUMMARY_KEYS=['Comisiones 21%','Intereses 21%','Neto 21%','IVA 21%','Bruto 21%','Neto 10,5%','IVA 10,5%','Bruto 10,5%','Percepción IVA 3%','Percepción IVA 1,5%','Percepción IVA sin alícuota','Total percepciones IVA','Gastos exentos / no gravados','Impuesto de Sellos','Ley 25.413 débitos','Ley 25.413 créditos','Total Ley 25.413','SIRCREB','Otras percepciones IIBB','Total operativo']

def summary_rows(sums): return [(k,sums[k]) for k in SUMMARY_KEYS]
