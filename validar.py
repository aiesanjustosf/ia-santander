from pathlib import Path
import sys
from core.santander import parse_santander, breakdown
from core.reconciliation import balance_control,tax_control,computable
from core.reports import xlsx_report,pdf_summary
p=Path(sys.argv[1]); s=parse_santander(p.read_bytes(),p.name)
print('Movimientos:',len(s.movements)); print('Total operativo:',breakdown(s.movements)['Total operativo']); print(balance_control(s,s.movements).to_string(index=False)); print(tax_control(s,s.movements).to_string(index=False)); print(computable(s).to_string(index=False))
assert len(xlsx_report(s,s.movements))>1000
assert pdf_summary(s,s.movements).startswith(b'%PDF')
