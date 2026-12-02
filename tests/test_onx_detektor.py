"""DETEKTÖR — 10× birim/kayıt şüphesi TEK kural (Tur 5 G4; aynı hata sınıfı ÜÇÜNCÜ kez görüldü, kök §7).

Hata sınıfı: 10× şüphesini kendi kodunda yeniden kurmak. Görülen üç örnek:
  1) rapor motoru teklif tutarı kendi medyanıyla (G3 takip) — 2 teklifli grupta aşırı teklifi "temiz" saydı;
  2) analiz_ekranlari._supheli_ayir — <3 alımlı grubu sınamadan "temiz" saydı (az örnek kuralını atladı);
  3) icgoru._t_kazanim — grubun EN DÜŞÜK teklifine göre sınadı; eşik yerden yere ≥10 / >10 değişti.
Doğru kural TEK yerde: icgoru.suphe_siniflari (grup) ve onun iki değerli hâli icgoru._supheli (oran kıyası).
Eşik tek: oran 10×'u AŞARSA şüphe; tam 10× her yerde temiz.

İki kilit (kaynak taraması, app/ altındaki tüm .py):
 K1 · ORAN EŞİĞİ — 10× eşiğiyle yapılan her KARŞILAŞTIRMA yalnız icgoru._supheli içinde olabilir. Yakalanan biçimler:
      - bir tarafı BÖLME olan karşılaştırmada 10 / 10.0 / 0.1 / 1/10 sabiti   (a / b >= 10, oran <= 1 / 10)
      - bir tarafında sabit 10 ile ÇARPMA/BÖLME olan karşılaştırma            (a > b * 10, a < b / 10)
      - 10× eşik ADINI taşıyan (SUPHE_ORAN, *SUSPECT_RATIO) her karşılaştırma  (oran >= SCALE_SUSPECT_RATIO)
      - SQL metninde aynı biçimler                                           ("p / q.price > 10")
      - ARA DEĞİŞKENLİ oran: aynı fonksiyonda bölmeyle atanan ad sonra 10/0.1 ile kıyaslanır
        (oran = a / b … oran > 10 or oran < 0.1; g5 B2 — denetçinin M1 kopyası bu biçimdi ve YEŞİL geçiyordu)
 K2 · GRUP MEDYANI — bir değeri GRUP MEDYANINA göre _supheli ile sınamak (suphe_siniflari'nin işini elle yapmak,
      az örnek kuralını atlamak) yalnız suphe_siniflari içinde olabilir. Medyan argümanı: _medyan(...)/median(...)
      çağrısı ya da adı med/medyan/median/*_med(yan) olan değişken.

YANLIŞ POZİTİF VERMEMESİ İÇİN (gerekçe):
 - Tek başına 10 sabiti aranmaz: tarih dilimi (iso[:10], len(x) >= 10), KILIT_SANIYE = 10 * 60, KAZANIM_ESIK = 10
   ("en az 10 talep"), round(x, 10) 10× şüphesi DEĞİLDİR. K1 yalnız ORAN (bölme) ya da ×10/÷10 ölçek içeren
   KARŞILAŞTIRMAYI ve eşiğin kendi adını yakalar; atama (SCALE_SUSPECT_RATIO = 10.0, dayanakta gösterilen değer) serbest.
 - _supheli'nin TEK referansla çağrılması (kalem ↔ önceki alım, ↔ en ucuz teklif, ↔ son 3 alım ortalaması, firma ↔
   grup ortalaması) serbest: bu, suphe_siniflari'nin iki değerli hâlidir (iki değerde "belirsiz" ⇔ _supheli True) ve
   eşiği _supheli'den alır. Yalnız MEDYAN referansı (grup sınıflamasının kendisi) K2'ye girer.
 - ANOMALI_KAT (3×) ve diğer eşikler kapsam dışı (adları eşleşmez).
SINIR — BİLİNÇLİ OLARAK YAKALANMAYAN biçimler (kapsam dışı, KAPI g5 B2 kararı; yeni hata sınıfı görülürse genişlet):
 - logaritma: math.log10(a / b) > 1 (eşik 10 değil 1);
 - yerel eşik adı: ESIK = 10 … oran > ESIK (sabit adı _ESIK_ADI'na uymuyorsa);
 - SQL'de takma adlı oran: SELECT a / b AS oran … WHERE oran > 10 (bölme ile kıyas ayrı ifadelerde);
 - oranın fonksiyon sınırını aşması (başka fonksiyonun dönüş değeri, öznitelik, sözlük/liste elemanı, demet açma).
Detektörün kendisi sınanır: eski kod biçimleri (G3 öncesi _supheli_ayir, ≥10 eşikli suphe_siniflari, quotes/tasarruf
≥10 kıyasları, SQL oranı) KIRMIZI vermeli; bugünkü izinli yardımcılar tarama dışında değil, izin listesinde.
"""
import ast
import re
import sqlite3
from pathlib import Path

import pytest

from app.services.analytics import icgoru as I

KOK = Path(__file__).resolve().parents[1]
IZINLI = {
    "K1": {("app/services/analytics/icgoru.py", "_supheli")},
    "K2": {("app/services/analytics/icgoru.py", "suphe_siniflamasi")},   # suphe_siniflari = onun sınıf hâli (g5 B4)
}
_ESIK_ADI = re.compile(r"(^|\.)(SUPHE_ORAN|\w*SUSPECT_RATIO)$")
_MEDYAN_ADI = re.compile(r"(?i)^(med|medyan|median|\w+_med|\w+_medyan|\w+_median)$")
_SQL = re.compile(r"\b(SELECT|WHERE|CASE\s+WHEN|HAVING)\b")
_SQL_ORAN = re.compile(r"(?i)/\s*[\w.()]+\s*[<>]=?\s*(10(\.0)?|0?\.1)\b|[<>]=?\s*[\w.()]+\s*[*/]\s*10(\.0)?\b")


def _on_mu(n) -> bool:
    """10 / 10.0 / 0.1 sabiti ya da 1 / 10 ifadesi."""
    if isinstance(n, ast.Constant) and not isinstance(n.value, bool) and isinstance(n.value, (int, float)):
        return n.value in (10, 0.1)
    return (isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div) and isinstance(n.right, ast.Constant)
            and n.right.value == 10)


def _bolme_var(n) -> bool:
    return any(isinstance(x, ast.BinOp) and isinstance(x.op, ast.Div) for x in ast.walk(n))


def _olcek_var(n) -> bool:
    """Alt ifadede sabit 10 ile çarpma/bölme (b * 10, b / 10)."""
    return any(isinstance(x, ast.BinOp) and isinstance(x.op, (ast.Mult, ast.Div))
               and any(isinstance(y, ast.Constant) and y.value in (10, 10.0) for y in (x.left, x.right))
               for x in ast.walk(n))


def _esik_adi_var(n) -> bool:
    return any(_ESIK_ADI.search(ast.unparse(x)) for x in ast.walk(n) if isinstance(x, (ast.Name, ast.Attribute)))


def _oran_adlari(fn) -> set:
    """Fonksiyon içinde BÖLME içeren ifadeyle atanan adlar (oran = a / b · oran: float = a / b · oran /= b ·
    (oran := a / b)). İç içe fonksiyonların atamaları da sayılır (kaba ama yanlış negatif vermez)."""
    adlar = set()
    for x in ast.walk(fn):
        if isinstance(x, ast.Assign) and _bolme_var(x.value):
            adlar |= {t.id for t in x.targets if isinstance(t, ast.Name)}
        elif (isinstance(x, (ast.AnnAssign, ast.NamedExpr)) and x.value is not None and _bolme_var(x.value)
              and isinstance(x.target, ast.Name)):
            adlar.add(x.target.id)
        elif isinstance(x, ast.AugAssign) and isinstance(x.op, ast.Div) and isinstance(x.target, ast.Name):
            adlar.add(x.target.id)
    return adlar


def _medyan_arg(n) -> bool:
    if isinstance(n, ast.Call):
        ad = ast.unparse(n.func)
        return ad.endswith(("_medyan", "median"))
    if isinstance(n, ast.Name):
        return bool(_MEDYAN_ADI.match(n.id))
    if isinstance(n, ast.Subscript):          # medyan[key]
        return _medyan_arg(n.value)
    return False


def onx_bulgulari(kaynak: str, dosya: str = "<metin>"):
    """Kaynakta 10× şüphe kıyası izleri → [(kilit, dosya, fonksiyon, satır, neden)] (izinli fonksiyonlar dahil)."""
    bulgular = []

    class Z(ast.NodeVisitor):
        def __init__(self):
            self.fn = ["<modül>"]
            self.oranlar = [set()]

        def _fn(self, node):
            self.fn.append(node.name)
            self.oranlar.append(_oran_adlari(node))
            self.generic_visit(node)
            self.oranlar.pop()
            self.fn.pop()

        visit_FunctionDef = visit_AsyncFunctionDef = _fn

        def _ekle(self, kilit, node, neden):
            bulgular.append((kilit, dosya, self.fn[-1], node.lineno, neden))

        def visit_Compare(self, node):
            yanlar = [node.left, *node.comparators]
            metin = ast.unparse(node)
            if any(_on_mu(y) for y in yanlar) and any(_bolme_var(y) for y in yanlar if not _on_mu(y)):
                self._ekle("K1", node, f"oran ↔ 10 kıyası: {metin}")
            elif any(_on_mu(y) for y in yanlar) and any(isinstance(y, ast.Name) and y.id in self.oranlar[-1]
                                                        for y in yanlar if not _on_mu(y)):
                self._ekle("K1", node, f"ara değişkenli oran ↔ 10 kıyası: {metin}")
            elif any(_olcek_var(y) for y in yanlar):
                self._ekle("K1", node, f"×10 / ÷10 ölçek kıyası: {metin}")
            elif any(_esik_adi_var(y) for y in yanlar):
                self._ekle("K1", node, f"10× eşik adıyla kıyas: {metin}")
            self.generic_visit(node)

        def visit_Call(self, node):
            ad = ast.unparse(node.func)
            if ad == "_supheli" or ad.endswith("._supheli"):
                if any(_medyan_arg(a) for a in node.args):
                    self._ekle("K2", node, f"grup medyanına elle 10× sınaması: {ast.unparse(node)}")
            self.generic_visit(node)

        def visit_Constant(self, node):
            # yalnız SQL metni (docstring/açıklama düzyazısı "<1/10" gibi kuralı ANLATIR, kıyaslamaz)
            if isinstance(node.value, str) and _SQL.search(node.value) and _SQL_ORAN.search(node.value):
                self._ekle("K1", node, f"SQL'de 10× oran kıyası: {_SQL_ORAN.search(node.value).group(0)}")

    Z().visit(ast.parse(kaynak))
    return bulgular


def test_detektor_kaynak_taramasi_app_yalniz_tek_yardimci():
    ihlal = []
    for p in sorted((KOK / "app").rglob("*.py")):
        rel = p.relative_to(KOK).as_posix()
        for kilit, d, fn, satir, neden in onx_bulgulari(p.read_text(encoding="utf-8"), rel):
            if (d, fn) not in IZINLI[kilit]:
                ihlal.append(f"{kilit} {d}:{satir} {fn}() — {neden}")
    assert not ihlal, ("10× şüphesi tek yardımcıdan geçmeli (grup: icgoru.suphe_siniflari, oran kıyası: "
                       "icgoru._supheli; eşik >10, tam 10× temiz):\n" + "\n".join(ihlal))
    # tarayıcı körleşmedi: izinli yardımcıların kendisi yakalanıyor
    yard = onx_bulgulari((KOK / "app/services/analytics/icgoru.py").read_text(encoding="utf-8"))
    assert {(k, fn) for k, _d, fn, *_ in yard} >= {("K1", "_supheli"), ("K2", "suphe_siniflamasi")}


ESKI_SUPHELI_AYIR = '''
def _supheli_ayir(grup):
    temiz, suphe, anomali, medyan = {}, [], [], {}
    for key, ks in grup.items():
        if len(ks) < 3:
            temiz[key] = list(ks)
            continue
        kalan, _ = I._temizle(ks)
        med = I._medyan([x["unit_price"] for x in kalan])
        medyan[key] = med
        tk = []
        for x in ks:
            if I._supheli(x["unit_price"], med):
                suphe.append((x, med))
                continue
            tk.append(x)
            oran = x["unit_price"] / med
            if oran >= I.ANOMALI_KAT or oran <= 1 / I.ANOMALI_KAT:
                anomali.append((x, med))
        temiz[key] = tk
    return temiz, suphe, anomali, medyan
'''


@pytest.mark.parametrize("eski, kilit", [
    (ESKI_SUPHELI_AYIR, "K2"),                                                     # G3 öncesi Fiyat ekranı
    ("def suphe_siniflari(p):\n    return max(p) / min(p) >= SUPHE_ORAN\n", "K1"),    # ≥10 eşikli belirsiz dalı
    ("def f(max_p, min_p):\n    return max_p / min_p >= SCALE_SUSPECT_RATIO\n", "K1"),  # quotes.py eski kıyas
    ("def f(a, b):\n    oran = a / b\n    return oran >= 10 or oran <= 1 / 10\n", "K1"),  # tasarruf eski kıyas
    ("def f(a, b):\n    return a > b * 10\n", "K1"),
    ("def f(x, xs):\n    return I._supheli(x, _medyan(xs))\n", "K2"),
    ('SQL = "SELECT CASE WHEN q.price / m.med > 10 THEN 1 END FROM q"\n', "K1"),
    # g5 B2: ara değişkenli oran (denetçinin M1 kopyası) ve türevleri
    ("def f(a, b):\n    oran = a / b\n    return oran > 10 or oran < 0.1\n", "K1"),
    ("def f(a, b):\n    oran: float = a / b\n    if oran < 0.1:\n        return True\n    return False\n", "K1"),
    ("def f(a, b):\n    oran = a\n    oran /= b\n    return 10 < oran\n", "K1"),
    ("def f(a, b):\n    return (o := a / b) > 10.0 or o < 0.1\n", "K1"),
])
def test_detektor_eski_kodu_yakalar(eski, kilit):
    """Detektörün kendisi: eski kod biçimleri yakalanır (yakalamazsa kör)."""
    assert kilit in {k for k, *_ in onx_bulgulari(eski)}


@pytest.mark.parametrize("temiz", [
    "def f(iso):\n    return iso[8:10] if len(str(iso)) >= 10 else None\n",   # tarih dilimi
    "KILIT_SANIYE = 10 * 60\n",                                                # atama, kıyas değil
    "def f(t, k):\n    return len(t) >= KAZANIM_ESIK and not k\n",           # başka eşik
    "def f(a, b):\n    return a / b >= ANOMALI_KAT or a / b <= 1 / ANOMALI_KAT\n",   # 3× anomali (kapsam dışı)
    "def f(k, p):\n    return I._supheli(k['unit_price'], p['unit_price'])\n",       # tek referans (önceki alım)
    "def f(n):\n    return round(n / 3, 10) > 0\n",                           # 10 yuvarlama basamağı
    'SQL = "SELECT substr(x, 1, 10) FROM t WHERE a > 0"\n',
    "def f(a, b):\n    oran = a / b\n    return oran >= ANOMALI_KAT\n",          # ara değişken, başka eşik
    "def f(a, b, xs):\n    oran = a / b\n    return len(xs) >= 10 and oran > 1\n",  # 10 ile kıyaslanan oran değil
    "def g(a, b):\n    oran = a / b\n    return oran\n\n\ndef f(oran):\n    return oran > 10\n",  # başka fonksiyonun adı
])
def test_detektor_yanlis_pozitif_vermez(temiz):
    assert onx_bulgulari(temiz) == []


# ═══ Kural (tek eşik) ═══════════════════════════════════════════════════════════════════════════

def test_esik_tek_10x_asan_tam_10x_temiz():
    """KAPI G4 (a): eşik tek — "10× AŞAN"; ≥3 ve <3 değerli grupta ve oran kıyasında tam 10× temiz."""
    S = I.suphe_siniflari
    assert S([10, 100]) == ["temiz", "temiz"]                      # <3: tam 10× temiz (eskiden belirsiz)
    assert S([10, 100.01]) == ["belirsiz", "belirsiz"]             # <3: 10×'u aşan → belirsiz
    assert S([10, 10, 100]) == ["temiz", "temiz", "temiz"]         # ≥3: medyan 10, 100 tam 10× → temiz
    assert S([10, 10, 100.01]) == ["temiz", "temiz", "supheli"]
    assert S([10, 10, 1]) == ["temiz", "temiz", "temiz"]           # 1/10 tam → temiz
    assert S([10, 10, 0.99]) == ["temiz", "temiz", "supheli"]
    assert I._supheli(100, 10) is False and I._supheli(100.01, 10) is True
    # ekranlar aynı eşiği kullanır (tam 10× her yerde temiz)
    from app.routers import quotes as Q
    from app.services.analytics import tasarruf as T
    assert T._olcek_suphesi(100, 10) is False and T._olcek_suphesi(100.01, 10) is True
    assert T._olcek_suphesi(10, 100) is False and T._olcek_suphesi(10, 100.01) is True
    assert Q.SCALE_SUSPECT_RATIO == T.SCALE_SUSPECT_RATIO == I.SUPHE_ORAN
    assert "≥" not in I.SUPHE_KURALI and "tam 10× her yerde temiz" in I.SUPHE_KURALI
    assert "≥" not in Q.OVERPAID_REASONS["scale_suspect"] and "≥" not in T.NEDENLER["scale_suspect"]


# ═══ Bağlanan yerler: Fiyat ekranı (_supheli_ayir) ve teklif kazanımı (_t_kazanim) — KAPI G4 (b) ═══════════════

def test_fiyat_ekrani_az_alimli_grupta_belirsiz_kurali():
    """Eskiden <3 alımlı grup sınanmadan "temiz"di: 10 ile 200 TL'lik iki alım endeks/fırsat/kardeşe giriyordu."""
    from app.routers.analiz_ekranlari import _supheli_ayir
    k = lambda i, f: {"id": i, "unit_price": f}                                    # noqa: E731
    grup = {"iki-10x-ustu": [k(1, 10), k(2, 200)], "iki-tam-10x": [k(3, 10), k(4, 100)],
            "uc": [k(5, 10), k(6, 10), k(7, 150)], "uc-anomali": [k(8, 10), k(9, 10), k(10, 40)]}
    temiz, suphe, anomali, medyan, belirsiz = _supheli_ayir(grup)
    assert temiz["iki-10x-ustu"] == [] and [x["id"] for x in belirsiz] == [1, 2]
    assert [x["id"] for x in temiz["iki-tam-10x"]] == [3, 4]                      # tam 10× temiz
    assert [(x["id"], m) for x, m in suphe] == [(7, 10)] and medyan["uc"] == 10
    assert [x["id"] for x, _ in anomali] == [10]                                   # 4× anomali, şüphe değil
    assert "iki-10x-ustu" not in medyan                                            # anomali en az 3 alım


def _kazanim_db(teklifler):
    # Tur 7: _t_kazanim tek kazanan tanımını (quotes.compute_comparisons) çağırır → uygulama şeması gerekir
    from app.database import SCHEMA
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    c.executescript("INSERT INTO companies(id, code, name) VALUES(1, '01', 'F'); INSERT INTO products(id, code, name) "
                    "VALUES(1, 'U', 'U'); INSERT INTO suppliers(id, name) VALUES(1, 'T1'), (2, 'T2'), (3, 'T3');")
    # sipariş 2'ye (kimlikle kazanan) → 1'in sonucu belli (Elendi): oran satırı hesaplanır, ratio sınanır
    c.executescript("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, internal_req_no, currency) "
                    "VALUES(1, 'S1', 1, 2, 'T-1', 'TRY'); INSERT INTO order_items(order_id, product_id, unit_price, "
                    "quantity) VALUES(1, 1, 1, 1);")
    c.executemany("INSERT INTO quotes(company_id, internal_req_no, product_id, supplier_id, price, currency) "
                  "VALUES(1, 'T-1', 1, ?, ?, 'TRY')", teklifler)
    from app.database import _migrate
    _migrate(c)             # T15A: teklif bağı saklı anahtar sütunlarıyla (göç sütunları ekler + anahtarları doldurur)
    return c


@pytest.mark.parametrize("teklifler, oran, notu", [
    # ≥3 teklif, aşırı DÜŞÜK teklif (5): eskiden en düşüğe göre 100/5 = 20× → tedarikçinin teklifi "şüpheli", oran yok
    ([(1, 100), (2, 100), (3, 5)], 1.0, "1 teklif"),
    # 2 teklif 10×'u aşar: hangisi yanlış bilinemez → oran dışı, dayanakta "10× belirsiz (az örnek) 1 teklif"
    ([(1, 100), (2, 5)], None, "10× belirsiz (az örnek) 1 teklif"),
    ([(1, 100), (2, 10)], 10.0, None),                                             # tam 10× temiz
])
def test_kazanim_orani_tek_kurali_kullanir(teklifler, oran, notu):
    r = I._t_kazanim(_kazanim_db(teklifler), 1)
    assert r["ratio"] == (None if oran is None else pytest.approx(oran))
    if notu == "1 teklif":
        assert "10× şüphesiyle" not in r["basis"]["text"]
    elif notu:
        assert notu in r["basis"]["text"]
    else:
        assert "10×" not in r["basis"]["text"]


# ═══ g5 B2: denetçinin M1 kopyası (ara değişkenli oran) app taramasında KIRMIZI ═══════════════════════════════

M1_KOPYA = '''

def _olcek_kopya(birim_fiyat, teklif_fiyati):
    oran = teklif_fiyati / birim_fiyat
    return oran > 10 or oran < 0.1
'''


def test_detektor_denetci_m1_kopyasini_app_taramasinda_yakalar():
    """Denetçinin M1 mutasyonu (tasarruf.py'ye ara değişkenli 10× kopya) YEŞİL geçiyordu (DENETIM-ek-dalga B2).
    Aynı taramayı gerçek dosya + kopya üzerinde koşar: izin listesi dışında K1 çıkmalı."""
    rel = "app/services/analytics/tasarruf.py"
    kaynak = (KOK / rel).read_text(encoding="utf-8") + M1_KOPYA
    ihlal = [(k, fn) for k, d, fn, *_ in onx_bulgulari(kaynak, rel) if (d, fn) not in IZINLI[k]]
    assert ihlal == [("K1", "_olcek_kopya"), ("K1", "_olcek_kopya")]      # oran > 10 ve oran < 0.1


# ═══ g5 B3: kıyas çarpımla, tam 10× iki yönde temiz (ondalık kenarlar) ═══════════════════════════════════════

@pytest.mark.parametrize("kucuk, buyuk", [
    (0.3, 3), (3, 30), (0.09, 0.9), (0.07, 0.7), (1.1, 11), (0.0003, 0.003), (2.3, 23), (12.34, 123.4),
    (0.018, 0.18), (8333.3334, 83333.334), (1e-7, 1e-6),
])
def test_tam_10x_ondalik_kenar_iki_yonde_temiz(kucuk, buyuk):
    """KAPI g5 B3: bölmeyle 3/0,3 = 10,000000000000002 (şüpheli), 0,3/3 = 0,09999999999999999 (temiz) — yöne bağlıydı.
    Yalın float çarpım da yetmez: 10 × 0,09 = 0,8999999999999999 < 0,9. Kıyas ondalık çarpımla: tam 10× iki yönde
    temiz; bir ondalık adım ötesi iki yönde şüpheli."""
    from app.services.analytics import tasarruf as T
    assert I._supheli(kucuk, buyuk) is False and I._supheli(buyuk, kucuk) is False
    assert T._olcek_suphesi(kucuk, buyuk) is False and T._olcek_suphesi(buyuk, kucuk) is False
    assert I.suphe_siniflari([kucuk, buyuk]) == ["temiz", "temiz"]
    ote = buyuk * 1.000001
    assert I._supheli(kucuk, ote) is True and I._supheli(ote, kucuk) is True
    assert I.suphe_siniflari([kucuk, ote]) == ["belirsiz", "belirsiz"]


def test_uc_degerli_grupta_tam_10x_iki_yonde_temiz():
    S = I.suphe_siniflari
    assert S([3, 3, 0.3]) == ["temiz", "temiz", "temiz"]
    assert S([3, 3, 30]) == ["temiz", "temiz", "temiz"]
    assert S([0.9, 0.9, 0.09]) == ["temiz"] * 3 and S([0.09, 0.09, 0.9]) == ["temiz"] * 3
    assert S([3, 3, 0.2999]) == ["temiz", "temiz", "supheli"]
    assert S([3, 3, 30.0001]) == ["temiz", "temiz", "supheli"]
    from app.services.analytics import tasarruf as T
    assert T._olcek_suphesi(3.0, 0.3) is False and T._olcek_suphesi(0.3, 3.0) is False


# ═══ g5 k5: ≤0 değer 3-değer eşiğine sayılmaz, medyana girmez; kendi sınıfı değişmez (şüpheli) ═══════════════

def test_sifir_negatif_esige_ve_medyana_girmez():
    S = I.suphe_siniflamasi
    # eskiden: [0, 10, 200] üç "dolu" değer → medyan 10 → 0 şüpheli, 10 temiz, 200 şüpheli
    assert S([0, 10, 200]) == (["supheli", "belirsiz", "belirsiz"], None)
    assert S([None, 10, 200]) == S([0, 10, 200]) == S([-5, 10, 200])     # boş, 0 ve negatif aynı muamele
    # eskiden: [-1, 0, 5, 100] → medyan 2,5 → 5 temiz, 100 şüpheli; şimdi iki pozitif değer, 20× → belirsiz
    assert S([-1, 0, 5, 100]) == (["supheli", "supheli", "belirsiz", "belirsiz"], None)
    # medyan yalnız pozitiflerden: eskiden [0, 0, 0, 10, 10, 90] medyanı 5 → 90 (18×) şüpheli idi; şimdi medyan 10
    assert S([0, 0, 0, 10, 10, 90]) == (["supheli"] * 3 + ["temiz"] * 3, 10)
    assert S([0, 10, 10, 101]) == (["supheli", "temiz", "temiz", "supheli"], 10)
    assert S([0, 5, 8]) == (["supheli", "temiz", "temiz"], None)          # iki pozitif ≤10× → temiz
    assert I.suphe_siniflari([0, 10, 200]) == S([0, 10, 200])[0]


# ═══ g5 B4: Fiyat ekranı şüpheli listesinde gösterilen medyan = sınıflama medyanı ═══════════════════════════════

def test_fiyat_supheli_listesi_siniflama_medyanini_gosterir():
    """Grup 100, 100, 1000, 1000, 10500: sınıflama medyanı 1000 → 10500 (10,5×) şüpheli. Eski gösterim TEMİZ
    kalemlerin medyanını (550) koyuyordu: liste "10×'u aşan" derken oran 19,09 görünüyordu (gerçek kopyada tersi:
    7,8× ve 9,8× görünen iki şüpheli)."""
    from app.routers.analiz_ekranlari import _liste, _supheli_ayir
    k = lambda i, f: {"id": i, "unit_price": f, "order_id": i, "order_no": f"S-{i}", "product_id": 1,  # noqa: E731
                      "company_id": 1, "supplier_id": 1, "cur": "TL", "approval_date": "2025-01-01",
                      "donem_tarihi": "2025-01-01"}   # T24A: kalem satırı dönem tarihini taşır
    grup = {"g": [k(1, 100), k(2, 100), k(3, 1000), k(4, 1000), k(5, 10500)]}
    _, suphe, _, medyan, _ = _supheli_ayir(grup)
    assert [(x["id"], m) for x, m in suphe] == [(5, 1000)]
    assert medyan["g"] == 550                                   # anomali (3×) referansı temiz medyan — ayrı kavram
    satir = _liste(suphe, {}, {}, {}, {})[0]
    assert satir["medyan"] == 1000 and satir["oran"] == 10.5
    assert I.suphe_siniflamasi([x["unit_price"] for x in grup["g"]])[1] == satir["medyan"]


# ═══ g5 ek: içgörü _k_anomali "medyana oran" = sınıflamada kullanılan medyan (B4'ün içgörü ikizi) ═══════════════

class _SahteV:
    def __init__(self, ks):
        self.fiyat = {"u": ks}

    def kapsama(self, _ad):
        return None

    @staticmethod
    def anahtar(_k):
        return "u"


def _kalem(i, f):
    return {"id": i, "product_id": 1, "unit_price": f, "approval_date": "2025-01-01", "donem_tarihi": "2025-01-01",
            "cur": "TL", "quantity": 1}   # T24A: kalem satırı dönem tarihini taşır


def test_icgoru_anomali_suphe_metni_siniflama_medyanini_kullanir():
    """Grup 100, 200, 3000, 29000, 31000: sınıflama medyanı 3000 → 31000 (10,33×) şüpheli. Temiz medyan (3000, 29000
    → 16000) ile metin "medyana oran 1,9×" diyordu — 10× şüphesi derken 10×'un altında oran."""
    ks = [_kalem(i, f) for i, f in enumerate([100, 200, 3000, 29000, 31000])]
    r = I._k_anomali(_SahteV(ks), ks[4])
    assert r["status"] == "hesaplanamaz" and r["reason"] == "birim/kayıt şüphesi: medyana oran 10,3×"
    # grupta olmayan kalem: grubuna eklenerek sınıflanır, oran o sınıflamanın medyanına göre
    r2 = I._k_anomali(_SahteV(ks[:4]), _kalem(9, 31000))
    assert r2["reason"] == "birim/kayıt şüphesi: medyana oran 10,3×"
    # temiz kalemde metin/oran değişmez: anomali (3×) referansı temiz medyan
    r3 = I._k_anomali(_SahteV(ks), ks[3])
    assert r3["status"] == "hesaplandi" and r3["basis"]["medyan"] == 16000 and r3["ratio"] == 29000 / 16000


def test_kural_metinleri_esigi_pozitif_deger_diye_yazar():
    """g5 k5 sonrası eşik POZİTİF değer sayısıdır; dayanak/kural metinleri bunu söyler (eski "3'ten az değer" yok)."""
    from app.services import rapor_motoru as R
    assert "3'ten az pozitif değer" in I.SUPHE_KURALI
    assert "3'ten az pozitif fiyatlı teklif" in R.TEKLIF_SUPHE_KURALI
    kaynak = (KOK / "app/routers/analiz_ekranlari.py").read_text(encoding="utf-8")
    assert "3'ten az pozitif fiyatlı alımı olan üründe" in kaynak
    for p in (KOK / "app").rglob("*.py"):
        metin = p.read_text(encoding="utf-8")
        assert "3'ten az değer" not in metin and "3'ten az alımlı" not in metin, p
