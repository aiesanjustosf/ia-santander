import pandas as pd

def balance_control(statement,df):
    rows=[]
    for a in statement.accounts:
        d=df[df['Cuenta']==a]; ini=statement.initial.get(a); end=statement.final.get(a)
        debit=round(float(d['Débito'].sum()),2); credit=round(float(d['Crédito'].sum()),2)
        calc=round(ini/100+credit-debit,2) if ini is not None else None
        dif=round(calc-end/100,2) if calc is not None and end is not None else None
        rows.append([a,ini/100 if ini is not None else None,credit,debit,calc,end/100 if end is not None else None,dif,statement.issues.get(a,0),'OK' if dif==0 and not statement.issues.get(a,0) else 'Revisar'])
    return pd.DataFrame(rows,columns=['Cuenta','Saldo inicial','Créditos','Débitos','Saldo calculado','Saldo final PDF','Diferencia','Saltos de saldo','Estado'])

def tax_control(statement,df):
    rows=[]
    for a in statement.accounts:
        for key in ['Ley 25.413 débitos','Ley 25.413 créditos','SIRCREB']:
            d=df[(df['Cuenta']==a)&(df['Categoría']==key)]
            calc=round(float((d['Débito']-d['Crédito']).sum()),2); pdf=statement.taxes.get(a,{}).get(key)
            diff=round(calc-pdf/100,2) if pdf is not None else None
            rows.append([a,key,calc,pdf/100 if pdf is not None else None,diff,'OK' if diff==0 else ('Sin dato PDF' if pdf is None else 'Revisar')])
    return pd.DataFrame(rows,columns=['Cuenta','Concepto','Movimientos','Importe PDF','Diferencia','Estado'])

def computable(statement):
    rows=[]
    for a in statement.accounts:
        t=statement.taxes.get(a,{})
        d=t.get('Computable débitos'); c=t.get('Computable créditos')
        rows.append([a,d/100 if d is not None else None,c/100 if c is not None else None,(d+c)/100 if d is not None and c is not None else None])
    return pd.DataFrame(rows,columns=['Cuenta','Computable débitos','Computable créditos','Total computable PDF'])
