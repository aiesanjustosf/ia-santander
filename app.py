"""AIE San Justo | Santander Argentina | Streamlit."""
from __future__ import annotations
import hashlib
from pathlib import Path
import pandas as pd
import streamlit as st
from core.santander import parse_santander,breakdown,summary_rows,CATEGORIES,OPERATIVE
from core.reconciliation import balance_control,tax_control,computable
from core.reports import ar,grid_ar,pdf_summary,xlsx_report,credit_payments,incoming_credits,by_concept

ROOT=Path(__file__).resolve().parent
ICON=ROOT/'assets'/'favicon_aie.png'
LOGO=ROOT/'assets'/'logo_aie.png'
st.set_page_config(
    page_title='AIE | Resumen Operativo Bancario - Santander',
    page_icon=str(ICON) if ICON.exists() else '🏦',
    layout='wide',
    initial_sidebar_state='collapsed',
)
st.markdown('''<style>
.block-container {max-width:1190px;padding-top:1.6rem;padding-bottom:3rem}
html,body,[class*="css"] {font-family:Arial,sans-serif}
header[data-testid="stHeader"] {background:transparent}
h1,h2,h3 {color:#1A2A44;letter-spacing:-.02em}
[data-testid="stMetric"] {border:1px solid #E2E6EC;border-radius:12px;padding:12px 16px;background:white}
.aiehero {margin:4px auto 18px;text-align:center;max-width:960px}
.aiehero h1 {font-size:clamp(1.55rem,3vw,2rem);font-weight:750;margin:.15rem 0 .35rem;color:#173552}
.aiehero p {color:#526b87;font-size:.95rem;margin:0 0 .4rem}
.aie-foot {border-top:1px solid #E1E5EB;margin:42px 0 0;padding-top:14px;text-align:center;color:#6f8091;font-size:.76rem}
</style>''',unsafe_allow_html=True)

if LOGO.exists():
    _logo_l,_logo_mid,_logo_r=st.columns([4,1.3,4])
    with _logo_mid:
        st.image(str(LOGO),use_container_width=True)
st.markdown(
    '<div class="aiehero"><h1>AIE | Resumen Operativo Bancario</h1>'
    '<p>Banco Santander · Procesamiento de resúmenes bancarios · Registración Módulo IVA</p></div>',
    unsafe_allow_html=True,
)

@st.cache_data(show_spinner=False)
def extract(data:bytes, name:str):return parse_santander(data,name)

# Frente centrado como el resto de aplicaciones de AIE.
_pad_l,_upload_col,_pad_r=st.columns([1,7.5,1])
with _upload_col:
    input_pdf=st.file_uploader(
        'Subir resumen bancario PDF',
        type=['pdf'],
        accept_multiple_files=False,
        help='Adjuntá el resumen de cuenta corriente Santander Argentina con texto seleccionable.',
    )
    if not input_pdf:
        st.info('Cargá el PDF del Santander para obtener el resumen operativo, los movimientos en Excel y la conciliación de saldos.')
        st.markdown('<div class="aie-foot">Herramienta para uso interno AIE San Justo | Developer Alfonso Alderete</div>',unsafe_allow_html=True)
if not input_pdf:
    st.stop()

try:
    statement=extract(input_pdf.getvalue(),input_pdf.name)
except Exception as exc:
    st.error(f'No se pudo interpretar el extracto: {exc}')
    st.caption('Comprobá que el PDF sea un resumen Santander Argentina con texto seleccionable, sin contraseña y que incluya el período.')
    st.stop()

st.subheader(statement.company)
st.caption(f'CUIT: {statement.cuit or "No identificado"}  ·  Período: {statement.month:02d}/{statement.year}  ·  Cuentas: {", ".join(statement.accounts)}')
if statement.warnings:
    for msg in statement.warnings: st.warning(msg)

key='santander_editor_'+hashlib.sha256(input_pdf.getvalue()).hexdigest()
if key not in st.session_state:
    st.session_state[key]=statement.movements.copy()

editable=st.session_state[key]
# La categoría y observación pueden corregirse sin alterar el importe bancario original.
tabs=st.tabs(['Movimientos','Resumen operativo','Conciliación','Préstamos y créditos','Exportar','Ayuda'])

with tabs[0]:
    st.markdown('#### Movimientos del extracto')
    a,b,c=st.columns(3)
    a.metric('Movimientos',f'{len(editable):,}'.replace(',','.'))
    b.metric('Débitos',f'$ {ar(editable["Débito"].sum())}')
    c.metric('Créditos',f'$ {ar(editable["Crédito"].sum())}')
    st.caption('Corregí **Categoría** u **Observaciones** cuando sea necesario. Las fechas, importes, saldos y la página de origen se mantienen como evidencia del PDF.')
    if len(editable):
        # El usuario puede editar la clasificación, no los importes extraídos.
        # En pantalla los importes son texto '1.000,00' para evitar que Streamlit
        # los presente como '1000.00'; el dataframe contable conserva float.
        visual=grid_ar(editable)
        show=st.data_editor(visual,hide_index=True,key='editor_'+key,use_container_width=True,
          num_rows='fixed',height=440,
          disabled=['ID','Fecha','Cuenta','Descripción','Origen','Débito','Crédito','Saldo','Página PDF'],
          column_config={
            'Categoría':st.column_config.SelectboxColumn('Categoría',options=CATEGORIES,required=True,width='medium'),
            'Descripción':st.column_config.TextColumn('Descripción',width='large'),
            'Observaciones':st.column_config.TextColumn('Observaciones',width='large'),
            'Débito':st.column_config.TextColumn('Débito',width='medium'),
            'Crédito':st.column_config.TextColumn('Crédito',width='medium'),
            'Saldo':st.column_config.TextColumn('Saldo',width='medium'),
          })
        updated=editable.copy()
        updated['Categoría']=show['Categoría'].to_numpy()
        updated['Observaciones']=show['Observaciones'].to_numpy()
        st.session_state[key]=updated
        editable=updated
    else:st.success('El período no registra movimientos bancarios.')
    def reset_classification():
        st.session_state[key]=statement.movements.copy()
        st.session_state.pop('editor_'+key,None)
    st.button('Restablecer clasificación automática',type='secondary',on_click=reset_classification)

sums=breakdown(editable)
with tabs[1]:
    st.markdown('#### Resumen Operativo · Registración Módulo IVA')
    c1,c2,c3=st.columns(3)
    c1.metric('Neto gravado 21%',f'$ {ar(sums["Neto 21%"])}')
    c2.metric('Neto gravado 10,5%',f'$ {ar(sums["Neto 10,5%"])}')
    c3.metric('Total gastos e impuestos',f'$ {ar(sums["Total operativo"])}')
    rec=pd.DataFrame(summary_rows(sums),columns=['Concepto','Importe'])
    st.dataframe(grid_ar(rec),hide_index=True,use_container_width=True)
    st.caption('Los importes brutos son subtotales de comprobación: no se suman nuevamente. La Ley 25.413 se informa neta de devoluciones registradas en el extracto.')
    sub=editable[editable['Categoría'].isin(OPERATIVE)]
    with st.expander('Movimientos que integran el resumen'):
        st.dataframe(grid_ar(sub),hide_index=True,use_container_width=True)
    with st.expander('Gastos discriminados por concepto'):
        st.dataframe(grid_ar(by_concept(editable)),hide_index=True,use_container_width=True)
    st.markdown('#### Ley 25.413 · Importe computable informado por Santander')
    st.dataframe(grid_ar(computable(statement)),hide_index=True,use_container_width=True)
    st.caption('El importe computable se informa por separado y no integra nuevamente el total operativo.')
    ignored=editable[editable['Categoría'].isin(['Revisar','Percepción IVA sin alícuota'])]
    if len(ignored):st.error(f'{len(ignored)} movimientos tienen clasificación pendiente. Revisalos antes de registrar.')
    if sums['Neto 21%'] and abs(sums['Neto 21%']*0.21-sums['IVA 21%'])>max(2,sums['Neto 21%']*.002):
        st.warning('El IVA 21% no guarda la relación habitual con las comisiones: podría existir una clasificación faltante o algún cargo particular.')
    if sums['Neto 10,5%'] and abs(sums['Neto 10,5%']*.105-sums['IVA 10,5%'])>max(2,sums['Neto 10,5%']*.002):
        st.warning('Revisá la composición de los intereses y la alícuota reducida de IVA.')

with tabs[2]:
    st.markdown('#### Conciliación de saldos del extracto')
    bal=balance_control(statement,editable)
    st.dataframe(grid_ar(bal),hide_index=True,use_container_width=True)
    if (bal['Estado']=='OK').all(): st.success('Saldos iniciales y finales conciliados contra el PDF en todas las cuentas.')
    else:st.error('Hay diferencias o saldos sin identificar. No se debe dar por conciliado el extracto.')
    st.caption('Por cuenta: saldo inicial + créditos - débitos = saldo final calculado. La diferencia se compara con el saldo final del PDF. No se carga ni se utiliza mayor contable.')
    st.markdown('#### Control contra detalle impositivo Santander')
    tax=tax_control(statement,editable)
    st.dataframe(grid_ar(tax),hide_index=True,use_container_width=True)
    if (tax['Estado']=='OK').all(): st.success('Ley 25.413 y SIRCREB coinciden con el detalle impositivo del PDF.')
    elif (tax['Estado']=='Revisar').any(): st.error('Existen diferencias contra el detalle impositivo.')
    else: st.warning('El PDF no informa todos los totales impositivos; verificar manualmente.')

with tabs[3]:
    st.markdown('#### Pagos de préstamos / cuotas debitadas')
    loan=credit_payments(editable)
    if loan.empty:st.info('No se identificaron pagos de préstamos en los movimientos del período.')
    else:
        st.metric('Total debitado por préstamos',f'$ {ar(loan["Débito"].sum())}')
        st.dataframe(grid_ar(loan),hide_index=True,use_container_width=True)
    st.caption('Se listan los pagos efectivamente debitados; el PDF puede no separar amortización de capital, intereses y seguros. Un acuerdo de descubierto no equivale a un préstamo pagado.')
    st.divider()
    st.markdown('#### Acreditaciones recibidas')
    inc=incoming_credits(editable)
    if inc.empty:st.info('No se registraron acreditaciones durante el período.')
    else:st.dataframe(grid_ar(inc),hide_index=True,use_container_width=True)

with tabs[4]:
    st.markdown('#### Exportaciones contables')
    c1,c2=st.columns(2)
    stem=f'Santander_{statement.month:02d}_{statement.year}'
    try:
        excel=xlsx_report(statement,editable)
        c1.download_button('Descargar Excel completo',excel,file_name=f'AIE_{stem}_movimientos_conciliacion.xlsx',mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',use_container_width=True,type='primary')
    except Exception as exc:st.error(f'Error al preparar Excel: {exc}')
    try:
        pdf=pdf_summary(statement,editable)
        c2.download_button('Descargar resumen operativo PDF',pdf,file_name=f'AIE_{stem}_resumen_operativo.pdf',mime='application/pdf',use_container_width=True)
    except Exception as exc:st.error(f'Error al preparar PDF: {exc}')
    st.caption('El Excel incluye movimientos, resumen con fórmulas, gastos, conciliación de saldos, pagos de préstamos, acreditaciones y exentos. No requiere mayor contable.')

with tabs[5]:
    st.markdown('#### Criterios contables y limitaciones')
    st.write('**Período:** el motor usa el mes de cierre informado en el resumen y excluye automáticamente las líneas de meses anteriores (como 31/10).')
    st.write('**Movimientos sin cargos:** una carátula con intereses, límites o tarifas informativas no se considera movimiento efectivo.')
    st.write('**Reglas modificables:** la categoría puede cambiarse en la tabla; el movimiento bancario original no se altera.')
    st.write('**Créditos:** los débitos por cuotas y préstamos se listan aparte, pero no se mezclan en gastos bancarios sin desglose contable.')
    st.write('**Conciliación:** se verifica exclusivamente la igualdad saldo inicial + créditos - débitos = saldo final PDF, para cada cuenta. No se utiliza mayor contable.')
    st.write('**Precaución:** el resumen operativo es un auxiliar de trabajo. Revisar imputación y crédito fiscal antes de registrar, especialmente cuando el extracto advierte sobre IVA no computable.')
    st.write('**Formatos:** PDF con texto seleccionable de Santander Argentina. No analiza PDFs escaneados, cuentas en dólares ni extractos de otros bancos. Las percepciones sin alícuota explícita se infieren únicamente cuando coinciden la base y el IVA relacionados; revisar las observaciones.')

st.markdown('<div class="aie-foot">Herramienta para uso interno AIE San Justo | Developer Alfonso Alderete</div>',unsafe_allow_html=True)
