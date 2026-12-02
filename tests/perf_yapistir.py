"""
Yapıştırma (pano) PERFORMANS + EŞDEĞERLİK betiği — pytest bunu TOPLAMAZ (ad test_ ile başlamıyor).
Tüm veri UYDURMA ve tohumlu (seed): aynı parametreyle her koşuda birebir aynı metin üretilir.

Kullanım (proje kökünden):
  python tests/perf_yapistir.py olc [--satir 50000] [--tekrar 3] [--db KAYNAK.db]
      önizleme / kuru çalıştırma / gerçek uygulama sürelerinin ortancası (HTTP ucu, TestClient)
  python tests/perf_yapistir.py profil --adim onizleme|kuru|uygula [--satir 50000] [--db KAYNAK.db]
      cProfile — kümülatif süreye göre ilk 35 fonksiyon
  python tests/perf_yapistir.py anlik --out X.json [--gercek-db data/procurement.db] [--satir 50000]
      eşdeğerlik anlık görüntüsü: senaryo başına tablo satır sayısı + içerik özeti (sha256) + yanıt özeti
  python tests/perf_yapistir.py karsilastir A.json B.json
      iki anlık görüntü birebir mi? (fark varsa çıkış kodu 1)

--db / --gercek-db verilirse dosya GEÇİCİ dizine KOPYALANIR; kaynağa asla yazılmaz.
Anlık görüntüde müşteri verisi YOK (yalnız sayı + özet), yine de depo dışına (%TEMP%) yazın.
"""
import argparse
import cProfile
import datetime
import hashlib
import io
import json
import os
import pstats
import random
import shutil
import re
import sqlite3
import statistics
import sys
import tempfile
import time

KOK = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if KOK not in sys.path:
    sys.path.insert(0, KOK)

YENI_SIFRE = "Perf-Sifre-2026"

# ─── Uydurma veri üretimi ────────────────────────────────────────────────────

BASLIKLAR = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "VKN", "Malzeme Kodu", "Malzeme/Hizmet Adı",
             "Sipariş Onay Tarihi", "Talep Tarihi", "Miktar", "Birim", "Birim Fiyat", "Para Birimi",
             "Tutar (KDV Hariç)", "Stok Giriş Tarihi", "Malzeme Grubu", "Proje", "Uyd Renk Notu",
             "Uyd Raf Kodu"]
ESLEME = {"order_no": 0, "company_code": 1, "supplier_name": 2, "supplier_vkn": 3, "product_code": 4,
          "product_name": 5, "approval_date": 6, "request_date": 7, "quantity": 8, "unit": 9,
          "unit_price": 10, "currency": 11, "amount_excl_tax": 12, "stock_entry_date": 13,
          "malzeme_grubu": 14, "proje": 15}


def _tr(v: float) -> str:
    """Excel TR '#.##0,00' biçimi."""
    s = f"{abs(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-" if v < 0 else "") + s


def _tarih(rnd, yil_bas=2023, yil_son=2026) -> str:
    d = datetime.date(yil_bas, 1, 1) + datetime.timedelta(days=rnd.randrange((yil_son - yil_bas) * 365))
    return d.strftime("%d.%m.%Y")


def satirlar_uret(n: int, tohum: int = 42):
    """n veri satırı (başlıksız). Dağılım: ~n/4 sipariş, birkaç firma, binlerce tedarikçi, ~n/2.5 ürün;
    içinde kalite tuzakları (1975 yer tutucu, çözülemeyen tarih/sayı, negatif, boş satır, belirsiz binlik)."""
    rnd = random.Random(tohum)
    n_ted = 2500
    n_urun = max(10, int(n / 2.5))
    tedarikciler = []
    for i in range(n_ted):
        vkn = str(1000000000 + i * 7919) if rnd.random() < 0.7 else ""
        tedarikciler.append((f"Uydurma Tedarikçi {i:04d}", vkn))
    urunler = []
    for i in range(n_urun):
        kod = f"UYD-{i:06d}" if rnd.random() < 0.9 else ""
        urunler.append((kod, f"Uydurma Malzeme {i:06d}"))
    gruplar = [f"Uyd Grup {i}" for i in range(40)]
    rows = []
    siparis = 4500000
    while len(rows) < n:
        siparis += 1
        firma = f"{rnd.randrange(1, 15):02d}"
        ted = tedarikciler[rnd.randrange(n_ted)]
        onay = _tarih(rnd)
        talep = _tarih(rnd, 2022, 2023)
        para = rnd.choice(["TRY", "TRY", "TRY", "USD", "EUR"])
        for _ in range(rnd.randrange(1, 8)):
            if len(rows) >= n:
                break
            kod, ad = urunler[rnd.randrange(n_urun)]
            miktar = rnd.randrange(1, 500)
            fiyat = round(rnd.uniform(0.5, 25000), 2)
            tutar = round(miktar * fiyat, 2)
            stok = _tarih(rnd) if rnd.random() < 0.8 else ""
            r = [str(siparis), firma, ted[0], ted[1], kod, ad, onay, talep, str(miktar), "ADET",
                 _tr(fiyat), para, _tr(tutar), stok, rnd.choice(gruplar) if rnd.random() < 0.6 else "",
                 f"PRJ-{rnd.randrange(50)}" if rnd.random() < 0.3 else "",
                 rnd.choice(["mavi", "kırmızı", 'koyu "gri"', ""]), f"R{rnd.randrange(900)}"]
            t = rnd.random()
            if t < 0.002:
                r[13] = "01.01.1975"                 # yer tutucu tarih
            elif t < 0.003:
                r[6] = "bilinmiyor"                  # çözülemeyen tarih
            elif t < 0.004:
                r[12] = "yok"                        # çözülemeyen sayı
            elif t < 0.005:
                r[12] = "-" + r[12]                  # negatif tutar
            elif t < 0.006:
                r[12] = "1.234"                      # binlik (sütunda virgüllü ondalık var → binlik)
            elif t < 0.007:
                r[1] = ""                            # firmasız → atlanır
            elif t < 0.008:
                r = [""] * len(BASLIKLAR)             # boş satır
            rows.append(r)
    return rows


def _hucre(s: str) -> str:
    if any(ch in s for ch in '\t\n"'):
        return '"' + s.replace('"', '""') + '"'
    return s


def pano_metni(n: int, tohum: int = 42) -> str:
    return "".join("\t".join(_hucre(c) for c in r) + "\r\n" for r in [BASLIKLAR] + satirlar_uret(n, tohum))


def xlsx_bayt(n: int, tohum: int = 7) -> bytes:
    """Aynı üreticiden Excel dosyası (dosya yolu). Sayılar/tarihler METİN hücre (ERP dökümü gibi)."""
    import openpyxl
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet()
    ws.append(BASLIKLAR)
    for r in satirlar_uret(n, tohum):
        ws.append([c if c != "" else None for c in r])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


# ─── Ortam: geçici DB + oturum açmış istemci ────────────────────────────────

class Ortam:
    def __init__(self, kaynak_db=None):
        self.dir = tempfile.mkdtemp(prefix="denk-perf-")
        self.db = os.path.join(self.dir, "procurement.db")
        if kaynak_db:
            src = sqlite3.connect(f"file:{os.path.abspath(kaynak_db)}?mode=ro", uri=True)
            dst = sqlite3.connect(self.db)
            src.backup(dst)                     # tutarlı kopya (WAL dahil), kaynağa yazmaz
            src.close()
            dst.close()

    def __enter__(self):
        import app.config as config
        import app.database as database
        from app import auth
        os.environ.pop("DENK_PROFIL", None)
        os.environ.pop("SECURE_COOKIES", None)
        config.INI_PATH = os.path.join(self.dir, "denk.ini")
        config._aktif = None
        database.DB_PATH = self.db
        auth.giris_sayaclarini_sifirla()
        from fastapi.testclient import TestClient
        from app.main import app
        self._tc = TestClient(app)
        self.c = self._tc.__enter__()
        # Tur 94-C: kurulum yapılmış sayılır (TestClient yerel istek değil → kurulum öncesi varsayılan hesap girişi 403)
        k = database.get_db()
        k.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('kurulum', '{\"perf\": true}')")
        k.commit()
        k.close()
        r = self.c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        if r.status_code == 200:
            r = self.c.post("/api/auth/change-password",
                            json={"old_password": "admin123", "new_password": YENI_SIFRE})
            assert r.status_code == 200, r.text
        else:                                  # kopya DB'de admin şifresi farklı: oturum doğrudan açılır
            self._oturum_zorla()
        return self

    def _oturum_zorla(self):
        """Var olan DB kopyasında admin şifresini bilmiyoruz: YALNIZ KOPYADA admin şifresi sıfırlanır."""
        from app import auth
        conn = sqlite3.connect(self.db)
        salt, h = auth.hash_password(YENI_SIFRE)
        conn.execute("UPDATE users SET password_hash=?, salt=?, must_change_password=0, is_active=1 "
                     "WHERE username='admin'", (h, salt))
        conn.commit()
        conn.close()
        r = self.c.post("/api/auth/login", json={"username": "admin", "password": YENI_SIFRE})
        assert r.status_code == 200, r.text

    def __exit__(self, *exc):
        self._tc.__exit__(*exc)
        shutil.rmtree(self.dir, ignore_errors=True)


def onizleme(c, metin):
    r = c.post("/api/import/paste/preview", json={"metin": metin})
    assert r.status_code == 200, r.text[:500]
    return r.json()


def uygula(c, metin, dry_run, esleme=None, data_type="orders", mode="merge", match_key="order_no",
           ilk_satir_baslik=True, **kw):
    govde = {"metin": metin, "ilk_satir_baslik": ilk_satir_baslik, "data_type": data_type,
             "mapping": esleme or ESLEME, "mode": mode, "replace_onay": mode == "replace", "match_key": match_key, "dry_run": dry_run}
    govde.update(kw)
    r = c.post("/api/import/paste/apply", json=govde)
    assert r.status_code == 200, r.text[:500]
    return r.json()


# ─── ölç / profil ───────────────────────────────────────────────────────────

def olc(args):
    metin = pano_metni(args.satir)
    print(f"metin: {args.satir} satır, {len(metin) / 1e6:.1f} MB; kaynak DB: {args.db or 'boş'}")
    sonuc = {"onizleme": [], "kuru": [], "uygula": []}
    for k in range(args.tekrar):
        with Ortam(args.db) as o:
            t = time.perf_counter(); onizleme(o.c, metin); sonuc["onizleme"].append(time.perf_counter() - t)
            t = time.perf_counter(); uygula(o.c, metin, True); sonuc["kuru"].append(time.perf_counter() - t)
            t = time.perf_counter(); r = uygula(o.c, metin, False); sonuc["uygula"].append(time.perf_counter() - t)
        print(f"  koşu {k + 1}: " + "  ".join(f"{a}={v[-1]:.2f}s" for a, v in sonuc.items())
              + f"  (eklenen={r['inserted']} güncellenen={r['updated']} atlanan={r['skipped']})")
    print("ORTANCA: " + "  ".join(f"{a}={statistics.median(v):.2f}s" for a, v in sonuc.items()))


def profil(args):
    metin = pano_metni(args.satir)
    with Ortam(args.db) as o:
        if args.adim == "uygula":
            pass
        pr = cProfile.Profile()
        pr.enable()
        if args.adim == "onizleme":
            onizleme(o.c, metin)
        else:
            uygula(o.c, metin, args.adim == "kuru")
        pr.disable()
    s = io.StringIO()
    pstats.Stats(pr, stream=s).sort_stats("cumulative").print_stats(35)
    print(s.getvalue())


# ─── Eşdeğerlik anlık görüntüsü ─────────────────────────────────────────────

# Doğası gereği her koşuda farklı olan (zaman, yedek adı/boyutu) alanlar ayıklanır — başka hiçbir şey.
# Tur 80-A: `import_runs.dokum_araliklari` (yeni kolon, içeriği test_t80a_dokum_araligi sınar) ve `grup_vkn` (yeni tablo; test bu
# senaryoda boş olduğunu ayrıca doğrular) açık listeyle çıkar. `suppliers.is_group_co` eski kolon, özette kalır.
_ZAMAN_SUTUN = {"field_registry": {"first_seen", "last_seen"}, "import_runs": {"ts", "yedek_ad", "dokum_araliklari"},
                "grup_vkn": None,
                "audit_log": {"ts"}, "sessions": None, "users": None,
                "access_profiles": {"created_at", "tum_tesisler"},   # Tur 32-A: yerleşik profillerin oluşturma zamanı
                # Tur 77 (KAPI K2): tesis eklemeleri özetten AÇIK LİSTEYLE çıkar; mevcut tablo/sütun çıkarılmaz, altın
                # dosya değişmez. Tesissiz yüklemede bu eklemeler NULL/boştur; esas kanıt kalan sütunların birebirliği.
                "tesisler": None, "access_profile_tesisler": None, "access_profile_tesis_firmalari": None,
                "order_items": {"tesis_id"}, "purchase_orders": {"tesis_id", "tesis_durumu"},
                "requisitions": {"tesis_id", "tesis_durumu", "tesis_kaynak"}, "requisition_items": {"tesis_id"},
                "quotes": {"tesis_id", "tesis_kaynak"}}
_KARMA = re.compile(r',\s*"dosya_karmasi":\s*"[0-9a-f]+"')
_OZET_DISI_SATIR = {"settings": ("key", {"tesis_boyutu", "kurulum", "program_surumu"})}   # Tur 77 (KAPI K2): göçün eklediği ayar · T94C kurulum bayrağı · T94B sürüm damgası (init_db her açılışta yazar; içe aktarma değil)


def db_ozeti(db):
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        out = {}
        tablolar = [r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%' ORDER BY name")]
        for t in tablolar:
            if t in _ZAMAN_SUTUN and _ZAMAN_SUTUN[t] is None:
                continue
            cols = [r[1] for r in c.execute(f"PRAGMA table_info({t})")]
            at = _ZAMAN_SUTUN.get(t, set())
            sec = [x for x in cols if x not in at]
            h = hashlib.sha256()
            n = 0
            for row in c.execute(f"SELECT {', '.join(sec)} FROM {t} ORDER BY rowid"):
                row = list(row)
                if t in _OZET_DISI_SATIR and row[sec.index(_OZET_DISI_SATIR[t][0])] in _OZET_DISI_SATIR[t][1]:
                    continue
                if t == "import_runs" and isinstance(row[sec.index("esleme")], str):
                    # Tur 80-A: esleme JSON'una eklenen içerik karması; dosya baytına bağlı, yalnız bu anahtar çıkar
                    row[sec.index("esleme")] = _KARMA.sub("", row[sec.index("esleme")])
                if t == "audit_log":
                    i = sec.index("detail")
                    try:
                        d = json.loads(row[i]) if row[i] else None
                        if isinstance(d, dict):
                            d.pop("yedek", None)
                        row[i] = d
                    except ValueError:
                        pass
                h.update(json.dumps(row, ensure_ascii=False, sort_keys=True, default=repr).encode("utf-8"))
                n += 1
            out[t] = {"satir": n, "ozet": h.hexdigest()[:16]}
        tutar = c.execute("SELECT COUNT(*), ROUND(COALESCE(SUM(amount_excl_tax),0),2), "
                          "ROUND(COALESCE(SUM(quantity),0),2) FROM order_items").fetchone()
        out["_tutar"] = {"kalem": tutar[0], "toplam_tutar": tutar[1], "toplam_miktar": tutar[2],
                         "siparis": c.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0]}
        return out
    finally:
        c.close()


def yanit_ozeti(j):
    """Yanıtın karşılaştırılabilir hâli: yedek adı/boyutu ayıklanır; geri kalan her alan (uyarılar,
    kalite raporu, hatalar, serbest alanlar, sayılar) birebir."""
    if isinstance(j, dict):
        j = dict(j)
        if j.get("backup"):
            j["backup"] = {"var": True}
        if isinstance(j.get("govde"), dict):          # {"durum", "govde"} sarmalı
            j["govde"] = yanit_ozeti(j["govde"])
    return j


def _ozet(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


# Küçük "tuzak" seti: önbellek/toplu sorgunun bozabileceği her köşe (tekrarlayan ad/kod, boş kod, VKN ile
# bulma, küçük harfli firma kodu, hatalı satır, boş satır, internal_req_no eşleme, replace, diğer veri türleri).
def tuzak_tohumla(db):
    c = sqlite3.connect(db)
    c.executescript("""
        INSERT INTO companies(code, name) VALUES('01', 'Uyd Firma 1');
        INSERT INTO suppliers(name, supplier_code, vkn) VALUES('Uyd Ted Ayni', 'K1', '111');
        INSERT INTO suppliers(name, supplier_code, vkn) VALUES('Uyd Ted Ayni', 'K2', '222');
        INSERT INTO suppliers(name, supplier_code, vkn) VALUES('Uyd Ted VKN', NULL, '333');
        INSERT INTO products(name, code) VALUES('Uyd Urun X', 'KOD-1');
        INSERT INTO products(name, code) VALUES('Uyd Urun Y', 'KOD-1');
        INSERT INTO products(name, code) VALUES('Uyd Urun Z', NULL);
        INSERT INTO products(name, code) VALUES('Uyd Urun Z', NULL);
        INSERT INTO products(name, code) VALUES('Uyd Urun Z', '');
    """)
    c.commit()
    c.close()


TUZAK_BASLIK = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "VKN", "Malzeme Kodu", "Malzeme Adı",
                "Onay Tarihi", "Stok Giriş Tarihi", "Tutar (KDV Hariç)", "Miktar", "Malzeme Grubu",
                "Alt Grup", "Dahili Sipariş No", "Uyd Serbest"]
TUZAK_ESLEME = {"order_no": 0, "company_code": 1, "supplier_name": 2, "supplier_vkn": 3, "product_code": 4,
                "product_name": 5, "approval_date": 6, "stock_entry_date": 7, "amount_excl_tax": 8,
                "quantity": 9, "malzeme_grubu": 10, "alt_grup": 11, "internal_req_no": 12}
TUZAK_SATIR = [
    ["T1", "01", "Uyd Ted Ayni", "", "KOD-1", "Uyd Urun Farkli Ad", "05.01.2025", "10.01.2025", "1.234,50", "3", "G1", "A1", "D1", "s1"],
    ["T1", "01", "Uyd Ted Ayni", "222", "KOD-1", "Uyd Urun X", "05.01.2025", "01.01.1975", "12,5", "1", "G2", "", "D1", "s2"],
    ["T2", "02", "Uyd Ted Yeni", "999", "", "Uyd Urun Z", "06.02.2025", "abc", "-5,00", "2", "", "A9", "D2", ""],
    ["T3", "02", "Uyd Ted VKN Farkli Ad", "333", "", "Uyd Urun Z", "07.03.2025", "", "yok", "1.500", "G1", "", "D3", "s3"],
    ["", "", "", "", "", "", "", "", "", "", "", "", "", ""],
    ["T4", "", "Uyd Ted Yeni", "", "KOD-2", "Uyd Urun Q", "08.04.2025", "", "10,00", "1", "", "", "D4", ""],
    ["T5", "03", "Uyd Ted Yeni", "", "KOD-2", "Uyd Urun Q2", "09.05.2025", "01.01.2099", "20,00", "1", "G3", "A3", "D5", "s5"],
    ["T5", "03", "Uyd Ted Yeni ", "", "KOD-2", "Uyd Urun Q2", "09.05.2025", "", "30,00", "2", "G3", "", "D5", ""],
    ["T6", "01", "Uyd Ted Ayni", "111", "KOD-3", "Uyd Urun R", "10.06.2025", "", "1.000,00", "1.000", "", "", "D1", ""],
    ["", "01", "Uyd Ted Siparissiz", "", "KOD-4", "Uyd Urun S", "10.06.2025", "", "1,00", "1", "", "", "", ""],
    ["T7", "04", "", "", "", "", "11.07.2025", "", "", "", "", "", "", "s7"],
]


def tuzak_metni(satirlar=None):
    return "".join("\t".join(_hucre(c) for c in r) + "\r\n" for r in [TUZAK_BASLIK] + (satirlar or TUZAK_SATIR))


def tuzak_senaryosu(c, db):
    """Küçük tuzak setinde tüm veri türleri + modlar; (yanıt listesi, DB özeti) döner."""
    tuzak_tohumla(db)
    y = []
    metin = tuzak_metni()
    y.append(uygula(c, metin, True, esleme=TUZAK_ESLEME, binlik_nokta=True))
    y.append(uygula(c, metin, False, esleme=TUZAK_ESLEME, binlik_nokta=True))
    y.append(uygula(c, metin, False, esleme=TUZAK_ESLEME, binlik_nokta=True))            # ikinci kez: güncelleme yolu
    # internal_req_no eşleme: aynı sipariş no farklı dahili no → UNIQUE hatası (kısmi içe aktarma B)
    y.append(uygula(c, metin, False, esleme=TUZAK_ESLEME, match_key="internal_req_no", binlik_nokta=True))
    irn = [r[:] for r in TUZAK_SATIR]
    irn[0][12] = "D-YENI"                        # T1 var, dahili no yeni → UNIQUE hatası
    irn[2][0] = "T2-YENI"
    y.append(uygula(c, tuzak_metni(irn), False, esleme=TUZAK_ESLEME, match_key="internal_req_no",
                    binlik_nokta=True))
    y.append(uygula(c, metin, False, esleme=TUZAK_ESLEME, mode="replace", binlik_nokta=True))
    y.append(uygula(c, metin, False, esleme=TUZAK_ESLEME, data_type="orders_sd", binlik_nokta=False))
    # teklif / talep / cari
    qm = {"internal_req_no": 12, "rfq_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 5,
          "price": 8, "quantity": 9, "quote_date": 6, "malzeme_grubu": 10}
    y.append(uygula(c, metin, False, esleme=qm, data_type="quotes", binlik_nokta=True))
    y.append(uygula(c, metin, False, esleme=qm, data_type="quotes", binlik_nokta=True))
    y.append(uygula(c, metin, False, esleme=qm, data_type="quotes", mode="replace", binlik_nokta=True))
    rm = {"req_no": 0, "company_code": 1, "product_name": 5, "product_code": 4, "quantity": 9,
          "request_date": 6, "malzeme_grubu": 10}
    y.append(uygula(c, metin, False, esleme=rm, data_type="requisitions", binlik_nokta=True))
    y.append(uygula(c, metin, False, esleme=rm, data_type="requisitions", binlik_nokta=True))
    lm = {"company_code": 1, "cari_code": 0, "supplier_name": 2, "supplier_vkn": 3, "debt": 8, "balance": 9}
    y.append(uygula(c, metin, False, esleme=lm, data_type="ledger", binlik_nokta=True))
    y.append(uygula(c, metin, False, esleme=lm, data_type="ledger", binlik_nokta=True))
    # Excel dosyası yolu (aynı tuzak satırları, tarih/sayı hücreleri gerçek tip)
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(TUZAK_BASLIK)
    for r in TUZAK_SATIR:
        ws.append([c2 if c2 != "" else None for c2 in r])
    ws.append(["X1", "05", "Uyd Ted Tipli", None, 12345, "Uyd Urun Tipli", datetime.datetime(2025, 1, 2),
               datetime.datetime(1975, 1, 1), 1234.5, 7, "G9", None, None, 3.0])
    b = io.BytesIO()
    wb.save(b)
    r = c.post("/api/import/apply", files={"file": ("tuzak.xlsx", b.getvalue(), "application/octet-stream")},
               data={"data_type": "orders", "mapping_json": json.dumps(TUZAK_ESLEME), "mode": "merge",
                     "match_key": "order_no", "dry_run": "false"})
    assert r.status_code == 200, r.text[:500]
    y.append(r.json())
    # Tek başına eşlenmemiş vekil karakter (lone surrogate): SQL bağlamada UnicodeEncodeError → satır hatası.
    # Önbellekli arama bu hatayı YUTMAMALI (VKN'de vekil + adı bilinen tedarikçi).
    vek = [r[:] for r in TUZAK_SATIR[:3]]
    vek[0][3] = "12\ud800"
    vek[1][4] = "KOD\ud800"
    vek[2][1] = "0\ud8002"
    govde = json.dumps({"metin": tuzak_metni(vek), "ilk_satir_baslik": True, "data_type": "orders",
                        "mapping": TUZAK_ESLEME, "binlik_nokta": True})          # ensure_ascii: \ud800 kaçışı
    r = c.post("/api/import/paste/apply", content=govde.encode("ascii"),
               headers={"Content-Type": "application/json"})
    y.append({"durum": r.status_code, "govde": r.json()})
    return [yanit_ozeti(j) for j in y], db_ozeti(db)


def anlik(args):
    out = {}
    t0 = time.perf_counter()
    # 1) tuzak seti (boş DB)
    with Ortam() as o:
        y, d = tuzak_senaryosu(o.c, o.db)
        out["tuzak"] = {"yanitlar": [_ozet(j) for j in y], "yanit_ham": y, "db": d}
    print(f"tuzak bitti ({time.perf_counter() - t0:.0f}s)")
    # 2) 50k yapıştırma: boş DB — önizleme, kuru, uygula, ikinci uygula (güncelleme yolu)
    metin = pano_metni(args.satir)
    with Ortam() as o:
        on = onizleme(o.c, metin)
        kuru = uygula(o.c, metin, True)
        u1 = uygula(o.c, metin, False)
        u2 = uygula(o.c, metin, False)
        out["pano50k_bos"] = {"onizleme": _ozet(on), "kuru": _ozet(yanit_ozeti(kuru)),
                              "uygula1": _ozet(yanit_ozeti(u1)), "uygula2": _ozet(yanit_ozeti(u2)),
                              "sayilar": {k: [x.get(k) for x in (kuru, u1, u2)]
                                          for k in ("inserted", "updated", "skipped", "total_rows")},
                              "hata_sayisi": [len(x["errors"]) for x in (kuru, u1, u2)],
                              "uyarilar": on.get("uyarilar"), "db": db_ozeti(o.db)}
    print(f"pano50k_bos bitti ({time.perf_counter() - t0:.0f}s)")
    # 3) Excel dosyası yolu (10k satır)
    x = xlsx_bayt(10000)
    with Ortam() as o:
        r = o.c.post("/api/import/apply", files={"file": ("perf.xlsx", x, "application/octet-stream")},
                     data={"data_type": "orders", "mapping_json": json.dumps(ESLEME), "mode": "merge",
                           "match_key": "order_no", "dry_run": "false"})
        assert r.status_code == 200, r.text[:500]
        out["excel10k"] = {"yanit": _ozet(yanit_ozeti(r.json())), "db": db_ozeti(o.db)}
    print(f"excel10k bitti ({time.perf_counter() - t0:.0f}s)")
    # 4) var olan DB KOPYASI üzerine 50k yapıştırma (mevcut tedarikçi/ürünle birleşme yolu)
    if args.gercek_db:
        with Ortam(args.gercek_db) as o:
            once = db_ozeti(o.db)
            u = uygula(o.c, metin, False)
            out["gercek_kopya"] = {"once": once, "yanit": _ozet(yanit_ozeti(u)), "sonra": db_ozeti(o.db)}
        print(f"gercek_kopya bitti ({time.perf_counter() - t0:.0f}s)")
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(f"yazildi -> {args.out}")


def karsilastir(args):
    a = json.load(open(args.a, encoding="utf-8"))
    b = json.load(open(args.b, encoding="utf-8"))
    for x in (a, b):                                  # ham yanıtlardan yeniden özetle (normalizasyon tek yerde)
        if "tuzak" in x:
            x["tuzak"]["yanit_ham"] = [yanit_ozeti(j) for j in x["tuzak"]["yanit_ham"]]
            x["tuzak"]["yanitlar"] = [_ozet(j) for j in x["tuzak"]["yanit_ham"]]
    fark = []

    def gez(x, y, yol):
        if isinstance(x, dict) and isinstance(y, dict):
            for k in sorted(set(x) | set(y)):
                if k not in x or k not in y:
                    fark.append(f"{yol}.{k}: yalnız bir tarafta")
                else:
                    gez(x[k], y[k], f"{yol}.{k}")
        elif x != y:
            fark.append(f"{yol}: {str(x)[:120]} != {str(y)[:120]}")
    gez(a, b, "")
    for f in fark:
        print("FARK", f)
    print(f"fark={len(fark)}")
    return 1 if fark else 0


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("olc")
    s.add_argument("--satir", type=int, default=50000)
    s.add_argument("--tekrar", type=int, default=3)
    s.add_argument("--db")
    s = sp.add_parser("profil")
    s.add_argument("--adim", choices=["onizleme", "kuru", "uygula"], required=True)
    s.add_argument("--satir", type=int, default=50000)
    s.add_argument("--db")
    s = sp.add_parser("anlik")
    s.add_argument("--out", required=True)
    s.add_argument("--satir", type=int, default=50000)
    s.add_argument("--gercek-db", dest="gercek_db")
    s = sp.add_parser("karsilastir")
    s.add_argument("a")
    s.add_argument("b")
    args = ap.parse_args()
    if args.cmd == "karsilastir":
        sys.exit(karsilastir(args))
    {"olc": olc, "profil": profil, "anlik": anlik}[args.cmd](args)


if __name__ == "__main__":
    main()
