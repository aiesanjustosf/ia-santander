from io import BytesIO
from pathlib import Path
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from xml.sax.saxutils import escape
from .santander import breakdown, summary_rows, OPERATIVE, SUMMARY_KEYS
from .reconciliation import balance_control, tax_control, computable

MONEY_COLUMNS={'Débito','Crédito','Saldo','Importe','Saldo inicial','Créditos','Débitos','Saldo calculado','Saldo final PDF','Diferencia','Movimientos','Importe PDF','Computable débitos','Computable créditos','Total computable PDF'}
def ar(v):
    if v is None or pd.isna(v): return '—'
    return f'{float(v):,.2f}'.translate(str.maketrans(',.','.,'))
def grid_ar(df):
    out=df.copy()
    for c in out.columns:
        if c in MONEY_COLUMNS: out[c]=out[c].map(ar)
    return out

def credit_payments(df): return df[(df['Categoría']=='Préstamos / cuotas') & (df['Débito']>0)].copy()
def incoming_credits(df): return df[df['Crédito']>0].copy()
def by_concept(df):
    d=df[df['Categoría'].isin(OPERATIVE)].copy(); d['Importe']=d['Débito']-d['Crédito']
    return d.groupby(['Categoría','Descripción'],as_index=False)['Importe'].sum().round(2)

def xlsx_report(statement,df):
    import xlsxwriter
    out=BytesIO()
    with pd.ExcelWriter(out,engine='xlsxwriter',engine_kwargs={'options':{'strings_to_formulas':False,'strings_to_urls':False}}) as writer:
        book=writer.book
        header=book.add_format({'bold':True,'bg_color':'#173552','font_color':'white','text_wrap':True,'valign':'vcenter'})
        num=book.add_format({'num_format':'#,##0.00;[Red]-#,##0.00','align':'right'})
        total=book.add_format({'bold':True,'bg_color':'#E3EBF3','num_format':'#,##0.00;[Red]-#,##0.00','bottom':1})
        def sheet(name,data):
            data.to_excel(writer,sheet_name=name,index=False,startrow=1)
            w=writer.sheets[name]; w.freeze_panes(2,0); w.hide_gridlines(2)
            w.write(0,0,f'AIE | Santander | {statement.month:02d}/{statement.year}',header); w.set_row(0,23); w.set_row(1,31)
            for i,c in enumerate(data.columns):
                w.write(1,i,c,header)
                width=60 if c in ['Descripción','Origen','Observaciones'] else 35 if c in ['Concepto','Categoría'] else 19
                w.set_column(i,i,width,num if c in MONEY_COLUMNS else None)
            if len(data): w.autofilter(1,0,len(data)+1,len(data.columns)-1)
            return w
        sheet('Movimientos',df)
        sums=breakdown(df); sr=pd.DataFrame(summary_rows(sums),columns=['Concepto','Importe']); w=sheet('Resumen operativo',sr)
        pos={k:i+3 for i,k in enumerate(SUMMARY_KEYS)}
        refs={
            'Neto 21%':['Comisiones 21%','Intereses 21%'], 'Neto 10,5%':['Intereses 10,5%'],
            'Bruto 21%':['Neto 21%','IVA 21%'],'Bruto 10,5%':['Neto 10,5%','IVA 10,5%'],
            'Total percepciones IVA':['Percepción IVA 3%','Percepción IVA 1,5%','Percepción IVA sin alícuota'],
            'Total Ley 25.413':['Ley 25.413 débitos','Ley 25.413 créditos'],
            'Total operativo':['Neto 21%','Neto 10,5%','IVA 21%','IVA 10,5%','Total percepciones IVA','Gastos exentos / no gravados','Impuesto de Sellos','Total Ley 25.413','SIRCREB','Otras percepciones IIBB']}
        for k,row in pos.items():
            if k in refs:
                if k=='Neto 10,5%':
                    formula='=SUMIF(Movimientos!$J:$J,"Intereses 10,5%",Movimientos!$F:$F)-SUMIF(Movimientos!$J:$J,"Intereses 10,5%",Movimientos!$G:$G)'
                else: formula='='+'+'.join('B'+str(pos[x]) for x in refs[k])
            else: formula=f'=SUMIF(Movimientos!$J:$J,A{row},Movimientos!$F:$F)-SUMIF(Movimientos!$J:$J,A{row},Movimientos!$G:$G)'
            w.write_formula(row-1,1,formula,total if k.startswith(('Total','Neto','Bruto')) else num,sums[k])
        sheet('Gastos e impuestos',df[df['Categoría'].isin(OPERATIVE)])
        sheet('Gastos por concepto',by_concept(df))
        sheet('Conciliación',balance_control(statement,df))
        sheet('Control impositivo',tax_control(statement,df))
        sheet('Ley 25413 computable',computable(statement))
        sheet('Préstamos',credit_payments(df)); sheet('Acreditaciones',incoming_credits(df))
        sheet('Exentos y sellos',df[df['Categoría'].isin(['Gastos exentos / no gravados','Impuesto de Sellos'])])
        sheet('Pendientes',df[df['Categoría'].isin(['Revisar','Percepción IVA sin alícuota'])])
        sheet('Datos del PDF',pd.DataFrame([['Titular',statement.company],['CUIT',statement.cuit],['Desde',statement.start],['Hasta',statement.end],['Archivo',statement.name],['Advertencias',' | '.join(statement.warnings)]],columns=['Concepto','Dato']))
    return out.getvalue()

def pdf_summary(statement,df):
    out=BytesIO(); styles=getSampleStyleSheet(); styles['Title'].textColor=colors.HexColor('#173552')
    styles['Normal'].fontSize=9; styles['Normal'].leading=12
    doc=SimpleDocTemplate(out,pagesize=A4,rightMargin=42,leftMargin=42,topMargin=32,bottomMargin=38)
    story=[]; logo=Path(__file__).resolve().parents[1]/'assets'/'logo_aie.png'
    if logo.exists():
        from reportlab.lib.utils import ImageReader
        iw,ih=ImageReader(str(logo)).getSize(); story.append(Image(str(logo),width=95,height=95*ih/iw))
    story += [Paragraph('AIE | Resumen Operativo Bancario',styles['Title']),Paragraph('Banco Santander Argentina · Registración Módulo IVA',styles['Heading3']),Paragraph(escape(statement.company)+' | CUIT: '+escape(statement.cuit),styles['Normal']),Paragraph(f'Período: {statement.month:02d}/{statement.year} | Desde {statement.start} hasta {statement.end}',styles['Normal']),Spacer(1,10)]
    def table(data,widths,total_rows=()):
        t=Table(data,colWidths=widths,repeatRows=1,hAlign='LEFT'); t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#173552')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('FONTSIZE',(0,0),(-1,-1),8.5),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#F2F5F8')]),('ALIGN',(1,1),(-1,-1),'RIGHT'),('BOTTOMPADDING',(0,0),(-1,-1),4),('TOPPADDING',(0,0),(-1,-1),4)]+[('FONTNAME',(0,j),(-1,j),'Helvetica-Bold') for j in total_rows])); return t
    sums=breakdown(df); rec=summary_rows(sums)
    story.append(table([['Concepto','Importe ($)']]+[[k,ar(v)] for k,v in rec],[350,150],[i+1 for i,(k,v) in enumerate(rec) if k.startswith(('Total','Neto'))]))
    story.append(Spacer(1,9)); story.append(Paragraph('Los subtotales brutos no se suman nuevamente. Importes netos de devoluciones identificadas.',styles['Normal']))
    for _,b in balance_control(statement,df).iterrows():
        story += [Spacer(1,8),Paragraph('Conciliación — '+escape(b['Cuenta']),styles['Heading3']),table([['Concepto','Importe ($)']]+[[k,ar(b[k])] for k in ['Saldo inicial','Créditos','Débitos','Saldo calculado','Saldo final PDF','Diferencia']],[350,150],[6]),Paragraph('Estado: '+b['Estado'],styles['Normal'])]
    story += [Paragraph('Control impositivo',styles['Heading3'])]
    tax=tax_control(statement,df)
    for acc,g in tax.groupby('Cuenta'):
        story.append(Paragraph('Cuenta '+escape(acc),styles['Normal']))
        story.append(table([['Concepto','Movimientos','PDF','Diferencia']]+[[r['Concepto'],ar(r['Movimientos']),ar(r['Importe PDF']),ar(r['Diferencia'])] for _,r in g.iterrows()],[190,105,105,100]))
    story.append(Paragraph('Ley 25.413 — Importe computable informado por el banco',styles['Heading3']))
    for _,r in computable(statement).iterrows():
        story.append(table([['Cuenta','Débitos','Créditos','Total']]+[[r['Cuenta'],ar(r['Computable débitos']),ar(r['Computable créditos']),ar(r['Total computable PDF'])]],[150,115,115,120]))
    pending=len(df[df['Categoría'].isin(['Revisar','Percepción IVA sin alícuota'])]); inferred=len(df[df['Observaciones'].str.contains('Alícuota inferida',na=False)])
    story.append(Paragraph(f'Clasificaciones pendientes: {pending}. Alícuotas inferidas: {inferred}. Verificar imputación y crédito fiscal antes de registrar.',styles['Normal']))
    for warning in statement.warnings: story.append(Paragraph(escape(warning),styles['Normal']))
    def footer(canvas,doc):
        canvas.setFont('Helvetica',8); canvas.setFillColor(colors.HexColor('#526B87')); canvas.drawString(42,22,'Herramienta para uso interno AIE San Justo | Developer Alfonso Alderete'); canvas.drawRightString(A4[0]-42,22,str(doc.page))
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    return out.getvalue()
