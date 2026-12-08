"""Generate synthetic Phase 12.14 browser acceptance files; no DB writes."""
import csv
from pathlib import Path
import sys
from openpyxl import Workbook


def main(directory):
    out=Path(directory)
    out.mkdir(parents=True,exist_ok=False)
    rows=[('Project','Attribute','Value'),('Phase12 Cedar','Authentication','Keycloak'),('Phase12 Cedar','Database','PostgreSQL'),('Phase12 Cedar','Verification identifier','CEDAR-1214-TEST')]
    with (out/'phase12-14-cedar.csv').open('w',encoding='utf-8',newline='') as f:
        csv.writer(f).writerows(rows)
    wb=Workbook(); ws=wb.active; ws.title='Infrastructure'
    for row in rows: ws.append(row)
    wb.save(out/'phase12-14-cedar.xlsx')
    wb.close()
    text=('Phase12 Cedar is a synthetic equipment inventory project. The authentication service is Keycloak. The database is PostgreSQL. '
          'The verification identifier is CEDAR-1214-TEST.\n\n' +
          '\n\n'.join(f'Section {i}: Equipment inventory records store item descriptions, quantity and location. The operator can inspect records without modifying them.' for i in range(1,13)))
    for strategy in ('semantic','hierarchical'):
        (out/f'phase12-14-{strategy}.txt').write_text(f'{strategy.capitalize()} chunking acceptance test.\n\n{text}',encoding='utf-8')

if __name__=='__main__':
    main(sys.argv[1])
