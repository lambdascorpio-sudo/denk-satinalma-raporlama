"""İndirilen xlsx.in VERİ sayfasındaki (Dayanak dışındaki ilk sayfa) dolu satır sayısını basar — başlık HARİÇ.
Dosya xlsx değilse 'XLSX-DEGIL' basar (ör. ham JSON hata gövdesi indirildiyse)."""
import sys

import openpyxl

try:
    wb = openpyxl.load_workbook(sys.argv[1], read_only=True)
    ws = next(w for w in wb.worksheets if w.title != "Dayanak")
    dolu = sum(1 for r in ws.iter_rows(values_only=True) if any(v is not None and v != "" for v in r))
    print(dolu - 1)
except Exception:  # noqa: BLE001
    print("XLSX-DEGIL")
