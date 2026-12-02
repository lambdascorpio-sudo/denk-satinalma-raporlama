"""DETEKTÖR — kümülatif sınıflama (Tur 5 E2a son tur; aynı hata sınıfı ikinci kez görüldü, kök §7).

Hata sınıfı: bir öğeyi (ürün / tedarikçi) KENDİ payı EKLENMİŞ kümülatife göre sınıflamak. Sonuç: payı %94 olan tek
baskın öğe en üst sınıfa (A / stratejik) giremez. Doğru kural "ÖNCESİ kümülatif": metrikler.kumulatif_sinifla.

İki kilit:
1) KAYNAK TARAMASI — app/ altında kümülatif birikim (cum/kum/birikim… +=, kümülatif değişkenin sayısal eşikle
   kıyası, SQL pencere toplamı, itertools.accumulate) yalnız metrikler.kumulatif_sinifla / kumulatif_sinif içinde
   olabilir. Yeni bir sınıflayıcı kendi döngüsünü kurarsa bu test KIRMIZI olur → tek yardımcıdan geçmeye zorlar.
   Web tarafında aynı tarama `web/src` için (izinli: AnalizPage.buildAbc — vitest ile sınanır).
2) DAVRANIŞ — tüm ABC/segment/Pareto sınıflayıcılarına baskın tek öğe (%94) + tam sınır durumları verilir;
   ilk öğe en üst sınıfta değilse ya da sınırdaki öğe yanlış sınıftaysa KIRMIZI. Uydurma fixture; gerçek veri YOK.

Fixture (tek firma, TRY):
  2025 (baskın): S1·P1 940 · S2·P2 30 · S3·P3 20 · S4·P4 10  → toplam 1000; P1/S1 payı %94
  2024 (sınır):  S1·P1 500 · S2·P1 300 · S3·P2 150 · S4·P3 50 → ürün önceki %0/80/95 · tedarikçi önceki %0/50/80/95
"""
import ast
import json
import re
import sqlite3
from pathlib import Path

import pytest

from app.services.analytics import metrikler as M

KOK = Path(__file__).resolve().parents[1]
IZINLI_PY = {("app/services/analytics/metrikler.py", "kumulatif_sinifla"),
             ("app/services/analytics/metrikler.py", "kumulatif_sinif")}
IZINLI_WEB = {("web/src/pages/AnalizPage.tsx", "buildAbc")}
# Türkçe kelimelerde yanlış pozitif vermesin ("cumle", "dokumsuz"): yalnız birikim adları ve tek başına "cum" parçası
_AD = re.compile(r"(?i)(cumul|cumsum|kumul|kümül|birikim|running|accum|(^|_)(cum|kum)(_|$))")


# ═══ 1) KAYNAK TARAMASI ══════════════════════════════════════════════════════════════════════

def kumulatif_bulgulari(kaynak: str, dosya: str = "<metin>"):
    """Kaynakta kümülatif sınıflama izleri → [(dosya, fonksiyon, satır, neden)] (izinli fonksiyonlar dahil)."""
    agac = ast.parse(kaynak)
    bulgular = []

    class Z(ast.NodeVisitor):
        def __init__(self):
            self.fn = ["<modül>"]

        def _fn(self, node):
            self.fn.append(node.name)
            self.generic_visit(node)
            self.fn.pop()

        visit_FunctionDef = visit_AsyncFunctionDef = _fn

        def _ekle(self, node, neden):
            bulgular.append((dosya, self.fn[-1], node.lineno, neden))

        def visit_AugAssign(self, node):
            hedef = ast.unparse(node.target)
            if isinstance(node.op, ast.Add) and _AD.search(hedef):
                self._ekle(node, f"kümülatif birikim: {hedef} +=")
            self.generic_visit(node)

        def visit_Compare(self, node):
            yanlar = [node.left, *node.comparators]
            sayi = any(isinstance(y, ast.Constant) and isinstance(y.value, (int, float)) and not isinstance(y.value, bool)
                       for y in yanlar)
            if sayi and any(_AD.search(ast.unparse(y)) for y in yanlar if not isinstance(y, ast.Constant)):
                self._ekle(node, f"kümülatif eşik kıyası: {ast.unparse(node)}")
            self.generic_visit(node)

        def visit_Constant(self, node):
            if isinstance(node.value, str) and re.search(r"(?is)\bOVER\s*\(.*ORDER\s+BY", node.value):
                self._ekle(node, "SQL pencere toplamı (OVER … ORDER BY)")

        def visit_Attribute(self, node):
            if node.attr == "accumulate":
                self._ekle(node, "itertools.accumulate")
            self.generic_visit(node)

        def visit_ImportFrom(self, node):
            if node.module == "itertools" and any(a.name == "accumulate" for a in node.names):
                self._ekle(node, "itertools.accumulate")

    Z().visit(agac)
    return bulgular


def test_detektor_kaynak_taramasi_app_yalniz_tek_yardimci():
    ihlal = []
    for p in sorted((KOK / "app").rglob("*.py")):
        rel = p.relative_to(KOK).as_posix()
        for d, fn, satir, neden in kumulatif_bulgulari(p.read_text(encoding="utf-8"), rel):
            if (d, fn) not in IZINLI_PY:
                ihlal.append(f"{d}:{satir} {fn}() — {neden}")
    assert not ihlal, ("Kümülatif sınıflama tek yardımcıdan (metrikler.kumulatif_sinifla, 'öncesi kümülatif' "
                       "kuralı) geçmeli:\n" + "\n".join(ihlal))
    # yardımcının kendisi taranıyor (tarayıcı körleşmedi)
    assert any(fn == "kumulatif_sinifla" for _d, fn, *_ in kumulatif_bulgulari(
        (KOK / "app/services/analytics/metrikler.py").read_text(encoding="utf-8")))


@pytest.mark.parametrize("eski", [
    # Pareto (analytics.py, E2a öncesi)
    """def pareto(items, total):
    cumulative = 0
    for item in items:
        cumulative += item["total_spend"] or 0
        item["cumulative_pct"] = round(cumulative / total * 100, 2)
        if item["cumulative_pct"] <= 80:
            item["abc_class"] = "A"
""",
    # ürün ABC (products.py, E2a öncesi)
    """def _abc(rows, total):
    out, cum = {}, 0
    for r in rows:
        cum += r["total_spend"] or 0
        pct = round(cum / total * 100, 2)
        out[r["product_id"]] = "A" if pct <= 80 else "B"
""",
    'SQL = "SELECT SUM(x) OVER (ORDER BY x DESC) FROM t"',
    "from itertools import accumulate\n",
])
def test_detektor_eski_kodu_yakalar(eski):
    """Detektörün kendisi: E2a öncesi sınıflayıcı biçimleri tarama tarafından yakalanır (yakalamazsa kör)."""
    assert kumulatif_bulgulari(eski)


def test_detektor_kaynak_taramasi_web():
    desen = re.compile(r"\b(cum|kum|birikim|running|accum)\w*\s*\+=", re.I)
    fn_desen = re.compile(r"(?:function\s+(\w+)|const\s+(\w+)\s*=)")
    ihlal = []
    for p in sorted((KOK / "web/src").rglob("*.ts*")):
        rel = p.relative_to(KOK).as_posix()
        if "/test/" in rel or rel.endswith(".d.ts"):
            continue
        fn = None
        for n, satir in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if not satir.startswith((" ", "\t")):
                m = fn_desen.search(satir)
                if m:
                    fn = m.group(1) or m.group(2)
            if desen.search(satir) and (rel, fn) not in IZINLI_WEB:
                ihlal.append(f"{rel}:{n} {fn} — {satir.strip()}")
    assert not ihlal, "web'de kümülatif sınıflama yalnız AnalizPage.buildAbc'de (öncesi kural, vitest):\n" + "\n".join(ihlal)


# ═══ Yardımcının kuralı (sınır durumları) ═══════════════════════════════════════════════════

def _s(tutarlar, esikler, kalan, toplam=None):
    r = M.kumulatif_sinifla(tutarlar, sum(t or 0 for t in tutarlar) if toplam is None else toplam, esikler, kalan)
    return None if r is None else [x[0] for x in r]


def test_yardimci_tam_sinirlar():
    seg = (M.SEGMENT_ESIKLERI, M.SEGMENT_KALAN)
    abc = (M.ABC_ESIKLERI, M.ABC_KALAN)
    # tam %50/%80/%95: öncesi eşiğe EŞİT olan öğe bir alt sınıfa düşer (< kuralı)
    assert _s([50, 30, 15, 5], *seg) == ["strategic", "important", "transactional", "routine"]
    assert _s([50, 50], *seg) == ["strategic", "important"]                   # iki eşit %50 (N3)
    assert _s([80, 15, 5], *abc) == ["A", "B", "C"]
    # baskın tek öğe en üst sınıfta
    assert _s([94, 3, 2, 1], *seg) == ["strategic", "transactional", "routine", "routine"]
    assert _s([94, 3, 2, 1], *abc) == ["A", "B", "C", "C"]
    assert _s([100], *seg) == ["strategic"] and _s([100], *abc) == ["A"]
    # eşiğin hemen altı: öncesi %49,9 → hâlâ stratejik
    assert _s([49.9, 50.1], *seg) == ["strategic", "strategic"]
    # sonraki kümülatif (eğri) payı EKLENMİŞ değerdir
    assert [round(x[2], 6) for x in M.kumulatif_sinifla([50, 30, 20], 100, *abc)] == [50, 80, 100]


@pytest.mark.parametrize("toplam", [0, None, -5, 0.0])
def test_yardimci_toplam_sifir_veri_yok(toplam):
    assert M.kumulatif_sinifla([100, -100], toplam, M.ABC_ESIKLERI, M.ABC_KALAN) is None


# ═══ 2) DAVRANIŞ — tüm sınıflayıcı uçlar ═══════════════════════════════════════════════════

def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'F1','Firma Bir')")
    c.execute("INSERT INTO suppliers(id, name) VALUES(1,'Ted S1'),(2,'Ted S2'),(3,'Ted S3'),(4,'Ted S4')")
    c.execute("INSERT INTO products(id, code, name) VALUES(1,'P1','Urun 1'),(2,'P2','Urun 2'),(3,'P3','Urun 3'),"
              "(4,'P4','Urun 4')")
    siparis = [  # id, sid, pid, tarih, tutar
        (1, 1, 1, '2025-03-01', 940), (2, 2, 2, '2025-03-02', 30), (3, 3, 3, '2025-03-03', 20),
        (4, 4, 4, '2025-03-04', 10),
        (5, 1, 1, '2024-03-01', 500), (6, 2, 1, '2024-03-02', 300), (7, 3, 2, '2024-03-03', 150),
        (8, 4, 3, '2024-03-04', 50),
    ]
    for i, sid, pid, t, tutar in siparis:
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
                  "exchange_rate, order_type, source) VALUES(?,?,1,?,?,'TRY',1.0,'PO001','SA')", (i, f'PO{i}', sid, t))
        c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax) "
                  "VALUES(?,?,?,1,?,?)", (i, i, pid, tutar, tutar))
    c.commit()
    c.close()


@pytest.fixture
def api(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _j(c, yol, **q):
    r = c.get(yol, params=q)
    assert r.status_code == 200, r.text
    return r


def _siniflayicilar(c, year):
    """Her sınıflayıcı uç → ({öğe: sınıf}, sınıf özeti). YENİ sınıflayıcı eklenirse buraya da eklenir; kaynak
    taraması kendi döngüsünü kuranı zaten kırmızıya düşürür."""
    par = _j(c, "/api/analytics/pareto", year=year)
    pb = json.loads(par.headers["X-Basis"])
    urun = _j(c, "/api/products/", year=year, page_size=1000).json()
    ted = _j(c, "/api/suppliers/", year=year, page_size=100).json()
    segs = _j(c, "/api/analytics/supplier-segments", year=year).json()
    pf = _j(c, "/api/analiz/portfoy", year=year).json()
    return {
        "pareto": {i["product_id"]: i["abc_class"] for i in par.json()},
        "pareto_ozet": {k: v["products"] for k, v in pb["class_summary"].items()},
        "urunler": {r["product_id"]: r["abc_class"] for r in urun["data"]},
        "urunler_a_sekmesi": urun["counts"]["a_sinifi"],
        "tedarikciler": {r["id"]: r["segment"] for r in ted["data"]},
        "stratejik_sekme": _j(c, "/api/suppliers/", year=year, sekme="stratejik").json()["total"],
        "supplier_segments": {r["id"]: r["segment"] for r in segs},
        "portfoy": {r["segment"]: r["tedarikci"] for r in pf["segmentler"]["satirlar"]},
    }


def test_baskin_tek_oge_en_ust_sinifta_tum_uclarda(api):
    s = _siniflayicilar(api, 2025)
    urun = {1: "A", 2: "B", 3: "C", 4: "C"}                 # P1 %94 → A (eski kural: B)
    ted = {1: "strategic", 2: "transactional", 3: "routine", 4: "routine"}   # S1 %94 → stratejik (eski: işlemsel)
    assert s["pareto"] == urun and s["urunler"] == urun
    assert s["pareto_ozet"] == {"A": 1, "B": 1, "C": 2} and s["urunler_a_sekmesi"] == 1
    assert s["tedarikciler"] == ted and s["supplier_segments"] == ted
    assert s["stratejik_sekme"] == 1
    assert s["portfoy"] == {"strategic": 1, "important": 0, "transactional": 1, "routine": 2}
    # ürün kartı (süzgeçsiz, tüm yıllar): P1 1740 / 2000 = %87 → A (eski kural: B)
    assert _j(api, "/api/analytics/product/1").json()["abc_class"] == "A"


def test_tam_sinirlar_tum_uclarda(api):
    s = _siniflayicilar(api, 2024)
    urun = {1: "A", 2: "B", 3: "C"}                         # önceki %0 / %80 / %95
    ted = {1: "strategic", 2: "important", 3: "transactional", 4: "routine"}   # önceki %0 / %50 / %80 / %95
    assert s["pareto"] == urun and s["urunler"] == urun
    assert s["pareto_ozet"] == {"A": 1, "B": 1, "C": 1}
    assert s["tedarikciler"] == ted and s["supplier_segments"] == ted
    assert s["stratejik_sekme"] == 1
    assert s["portfoy"] == {"strategic": 1, "important": 1, "transactional": 1, "routine": 1}


def test_toplam_sifir_cokmez_veri_yok(api, db_path):
    """N5: toplam harcama tam 0 (+100 / −100 iade) → çökme yok; segment/sınıf null ("veri yok")."""
    c = sqlite3.connect(db_path)
    for i, sid, pid, tutar in [(20, 1, 1, 100), (21, 2, 2, -100)]:
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
                  "exchange_rate, order_type, source) VALUES(?,?,1,?,'2023-05-01','TRY',1.0,'PO001','SA')",
                  (i, f'PO{i}', sid))
        c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax) "
                  "VALUES(?,?,?,1,?,?)", (i, i, pid, tutar, tutar))
    c.commit()
    c.close()
    ham = sqlite3.connect(db_path)
    ham.row_factory = sqlite3.Row
    seg, toplam = M.tedarikci_segmentleri(ham, " AND po.approval_date LIKE '2023%'")
    ham.close()
    assert (seg, toplam) == ({}, None)
    s = _siniflayicilar(api, 2023)
    assert set(s["tedarikciler"].values()) == {None} and set(s["supplier_segments"].values()) <= {None}
    assert s["stratejik_sekme"] == 0 and sum(s["portfoy"].values()) == 0
    assert set(s["pareto"].values()) == {None} and set(s["urunler"].values()) == {None}
    assert s["pareto_ozet"] == {"A": 0, "B": 0, "C": 0}
