"""Tur 17 T17G — hızın kalan açıkları. Uydurma fixture (test_t7d_risk_ozet_bulgular._seed, test_kalem_yenileme); gerçek
veri YOK.

1) Oturum / denetim kaydı yazımı iş verisi değildir: içgörü önbelleğinin sürüm damgası taşınır (girişten sonra ilk
   sayfa soğuk hesaplamaz). Sözleşme: BAYAT SAYI OLAMAZ — arada başka bağlantının iş verisi yazımı varsa (pencerenin
   neresinde olursa olsun) taşıma yapılmaz; oturum yazımından sonra gelen içe aktarma önbelleği geçersiz kılar.
"""
import sqlite3
import threading

import pytest

from tests.test_t7d_risk_ozet_bulgular import _seed

YOL = "/api/analiz/fiyat"
UCLAR = [YOL, "/api/analiz/ozet-ek", "/api/analytics/uyum", "/api/bulgular/",
         "/api/suppliers/?page=1&page_size=1&ozet=true"]


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _al(c, yol):
    r = c.get(yol)
    assert r.status_code == 200, (yol, r.text)
    return r.json()


def _onbelleksiz(c, yol):
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()
    return _al(c, yol)


def _yaz(db_path, sql, *p):
    """Başka bir bağlantının iş verisi commit'i (içe aktarma / düzeltme gibi)."""
    c = sqlite3.connect(db_path)
    c.execute(sql, p)
    c.commit()
    c.close()


IS_YAZIMI = "UPDATE order_items SET unit_price = unit_price * 3, amount_excl_tax = amount_excl_tax * 3"


def _denetim_yaz(conn, eylem="t17g"):
    conn.execute("INSERT INTO audit_log(user_id, username, ip, action, target, detail, ok) VALUES(NULL,'t','::1',?,NULL,'{}',1)",
                 (eylem,))
    conn.commit()


def _uid(db_path):
    c = sqlite3.connect(db_path)
    u = c.execute("SELECT id FROM users WHERE username='admin'").fetchone()[0]
    c.close()
    return u


# ── Kırmızı → yeşil: giriş önbelleği düşürmez ────────────────────────────────────────────────────────────────────────

def test_giris_cikis_denetim_surumu_tasir(ortam, db_path):
    """Oturum aç (sessions INSERT + denetim), oturum kapat (DELETE + denetim), dışa aktarma denetimi: veri sürümü aynı
    kalır → önbellekteki hesap kullanılır. (Eski kod: her biri data_version'ı artırıyor, sürüm değişiyordu.)"""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.services.analytics import icgoru as I
    _al(ortam, YOL)
    v0 = I.veri_surumu()
    ikinci = TestClient(app)          # yaşam döngüsüz: açılış (init_db) yazımı karışmasın
    assert ikinci.post("/api/auth/login", json={"username": "admin", "password": "Test-Sifre-2026"}).status_code == 200
    assert I.veri_surumu() == v0
    assert ikinci.post("/api/auth/logout").status_code == 200
    assert I.veri_surumu() == v0
    from app import auth
    auth.delete_session(auth.create_session(_uid(db_path)))
    assert I.veri_surumu() == v0


def test_giris_sonrasi_ilk_ziyaret_onbellekten(ortam, monkeypatch):
    """Uçtan uca: girişten sonra aynı uç önbellekten gelir (hesap yeniden kurulmaz) ve yanıt taze hesapla aynıdır."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.services.analytics import icgoru as I
    ilk = _onbelleksiz(ortam, YOL)
    kurulan = []
    asil = I._onbellekten

    def say(tur, ek, kur):
        return asil(tur, ek, lambda: (kurulan.append(tur), kur())[1])
    monkeypatch.setattr(I, "_onbellekten", say)
    ikinci = TestClient(app)          # yaşam döngüsüz: açılış (init_db) yazımı karışmasın
    assert ikinci.post("/api/auth/login", json={"username": "admin", "password": "Test-Sifre-2026"}).status_code == 200
    assert _al(ikinci, YOL) == ilk
    assert kurulan == []
    monkeypatch.setattr(I, "_onbellekten", asil)
    assert _onbelleksiz(ortam, YOL) == ilk


# ── Bayat sayı olamaz ────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("an", ["commit_oncesi", "commit_sonrasi"])
def test_arada_is_verisi_yazimi_tasimaz_iki_baglanti(ortam, db_path, an):
    """İki bağlantı: veri dışı yazımın penceresinde başka bağlantı iş verisi commit'ler → sürüm DEĞİŞMELİ ve yanıt
    taze hesapla aynı. 'commit_sonrasi' durumu, izleyicinin iki commit'i tek +1 olarak görmesi (ölçüldü) yüzünden
    yalnız 'post == pre + 1' denetimini yanıltır — yazan bağlantının kendi data_version tanığı yakalar."""
    import app.database as database
    from app.services.analytics import icgoru as I
    for yol in UCLAR:
        _al(ortam, yol)
    v0 = I.veri_surumu()
    conn = database.get_db()
    try:
        with I.veri_disi_yazim(conn):
            if an == "commit_oncesi":
                _yaz(db_path, IS_YAZIMI)
            _denetim_yaz(conn)
            if an == "commit_sonrasi":
                _yaz(db_path, IS_YAZIMI)
    finally:
        conn.close()
    assert I.veri_surumu() != v0
    for yol in UCLAR:
        assert _al(ortam, yol) == _onbelleksiz(ortam, yol), yol


def test_tanik_olmadan_bayat_olurdu(ortam, db_path, monkeypatch):
    """Tanığın gerekliliği (kırmızı kanıtı): yazan bağlantının data_version tanığı devre dışıyken 'commit_sonrasi'
    senaryosunda sürüm taşınır → BAYAT. Bu test yalnız tanığın neden şart olduğunu belgeler."""
    import app.database as database
    from app.services.analytics import icgoru as I
    _al(ortam, YOL)
    v0 = I.veri_surumu()
    monkeypatch.setattr(I, "_baglanti_dv", lambda conn: 0)
    conn = database.get_db()
    try:
        with I.veri_disi_yazim(conn):
            _denetim_yaz(conn)
            _yaz(db_path, IS_YAZIMI)
    finally:
        conn.close()
    assert I.veri_surumu() == v0          # tanıksız kural yanılır: iş verisi değişti ama sürüm aynı


def test_oturum_sonra_ice_aktarma_gecersiz(admin_client, db_path):
    """Oturum yazımı (taşıma) + ardından içe aktarma → önbellek geçersiz: yanıt değişir ve taze hesapla aynı."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.services.analytics import icgoru as I
    from tests.test_kalem_yenileme import A3, B1, _yapistir
    _yapistir(admin_client, A3)
    yol = "/api/products/?sort_by=total_spend&sort_dir=desc&page=1&page_size=500"
    once = _al(admin_client, yol)
    v0 = I.veri_surumu()
    ikinci = TestClient(app)          # yaşam döngüsüz: açılış (init_db) yazımı karışmasın
    assert ikinci.post("/api/auth/login", json={"username": "admin", "password": "Test-Sifre-2026"}).status_code == 200
    assert I.veri_surumu() == v0                     # taşındı
    assert _al(admin_client, yol) == once
    _yapistir(admin_client, B1)
    assert I.veri_surumu() != v0
    sonra = _al(admin_client, yol)
    assert sonra != once
    assert sonra == _onbelleksiz(admin_client, yol)


def test_eszamanli_oturum_ve_is_yazimi_bayat_yok(ortam, db_path):
    """Yarış: oturum aç/kapat yapan iş parçacıklarıyla eşzamanlı iş verisi yazımı. Her iş yazımından sonra okunan
    sürüm, yazımdan önce okunan sürümden FARKLI olmalı (40 tur)."""
    from app import auth
    from app.services.analytics import icgoru as I
    uid = _uid(db_path)
    dur = threading.Event()
    hatalar = []

    def oturumcu():
        try:
            while not dur.is_set():
                auth.delete_session(auth.create_session(uid))
        except Exception as e:                        # pragma: no cover
            hatalar.append(e)
    isler = [threading.Thread(target=oturumcu) for _ in range(2)]
    for t in isler:
        t.start()
    try:
        for i in range(40):
            v = I.veri_surumu()
            _yaz(db_path, "UPDATE order_items SET quantity = quantity + 1 WHERE id = (SELECT MIN(id) FROM order_items)")
            assert I.veri_surumu() != v, i
    finally:
        dur.set()
        for t in isler:
            t.join()
    assert hatalar == []


def test_yazim_hatasi_davranisi_degismez(ortam, db_path):
    """Blokta hata → istisna aynen yükselir, sürüm taşınmaz; açık işlemdeki bağlantıda tanık yok → taşıma yok."""
    import app.database as database
    from app.services.analytics import icgoru as I
    v0 = I.veri_surumu()
    conn = database.get_db()
    try:
        with pytest.raises(sqlite3.OperationalError):
            with I.veri_disi_yazim(conn):
                conn.execute("INSERT INTO yok_boyle_tablo VALUES(1)")
        conn.rollback()
        conn.execute("INSERT INTO audit_log(username, ip, action, detail, ok) VALUES('t', '::1', 'acik', '{}', 1)")    # açık işlem
        with I.veri_disi_yazim(conn):
            conn.commit()
    finally:
        conn.close()
    assert I.veri_surumu() != v0                     # tanık yoktu → normal geçersizleşme


# ── 2) Tedarikçiler özeti: aynı hesap tek kez, yanıt birebir ─────────────────────────────────────────────────────────

def test_tedarikci_ozeti_tek_kaynak_bir_kez_ve_ayni(ortam, monkeypatch):
    """Liste + özet + sekme aynı istekte tek kaynak kümesini 2-3 kez hesaplıyordu → önbellekli tek hesap; yanıt eski
    yolla (metrikler doğrudan, önbelleksiz) birebir. Doğrudan yol da uçla aynı tanımı çağırır (Tur 83-G suzgecli=True;
    varsayılan False ürün çekmecesi/seçim tanımıdır, dayanak metni kasıtlı farklı)."""
    from app.routers import suppliers as S
    from app.services.analytics import icgoru as I
    from app.services.analytics import metrikler as M
    yollar = ["/api/suppliers/?page=1&page_size=50&ozet=true",
              "/api/suppliers/?sekme=tek_kaynakli&page=1&page_size=50&ozet=true",
              "/api/suppliers/?sekme=stratejik&page=1&page_size=50&ozet=true&year=2025"]
    yeni = {y: _onbelleksiz(ortam, y) for y in yollar}
    for y in yollar:
        assert _al(ortam, y) == yeni[y], y                               # sıcak önbellek de aynı
    yeni_tk, yeni_seg = S.tek_kaynak, S.segmentler
    monkeypatch.setattr(S, "tek_kaynak",                                # eski yol: önbelleksiz, aynı tanım
                        lambda conn, year=None, company_id=None: M.tek_kaynak(conn, year, company_id, suzgecli=True))
    monkeypatch.setattr(S, "segmentler", M.tedarikci_segmentleri)
    for y in yollar:
        assert _onbelleksiz(ortam, y) == yeni[y], y
    monkeypatch.setattr(S, "tek_kaynak", yeni_tk)
    monkeypatch.setattr(S, "segmentler", yeni_seg)
    sayac = []
    asil = M.tek_kaynak
    monkeypatch.setattr(M, "tek_kaynak", lambda *a, **k: (sayac.append(1), asil(*a, **k))[1])
    I.onbellek_temizle()
    _al(ortam, yollar[1])
    assert len(sayac) == 1


# ── 3) Önizleme hızlı okuyucu: openpyxl ile birebir (eşdeğerlik) ─────────────────────────────────────────────────────

import io as _io                                                          # noqa: E402
import os as _os                                                          # noqa: E402
import zipfile as _zip                                                    # noqa: E402
from datetime import date as _date, datetime as _datetime, time as _time  # noqa: E402

DEMO = _os.environ.get("DENK_DEMO_DIR") or _os.path.join(_os.path.dirname(__file__), "..", "..", "..", "arastirma", "denk-demo", "cikti")
FIXTURE = _os.path.join(_os.path.dirname(__file__), "fixtures", "erp_dokumleri")


def _openpyxl_ham(icerik, sayfa=None):
    """Eski önizleme okuması (T17D `_yukleme_kur`): read_only + data_only, istenen ya da etkin sayfa."""
    import openpyxl
    wb = openpyxl.load_workbook(_io.BytesIO(icerik), read_only=True, data_only=True)
    try:
        ad = sayfa or wb.active.title
        return list(wb.sheetnames), wb.active.title, [list(r) for r in wb[ad].iter_rows(values_only=True)]
    finally:
        wb.close()


def _ayni(a, b):
    """Değer + TÜR + satır uzunluğu birebir (1 == 1.0 == True eşitliği yetmez)."""
    return a == b and len(a) == len(b) and all(len(x) == len(y) and all(type(p) is type(q) for p, q in zip(x, y))
                                               for x, y in zip(a, b))


def _kitap(yaz):
    import openpyxl
    wb = openpyxl.Workbook()
    yaz(wb)
    b = _io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _karisik(wb):
    ws = wb.active
    ws.title = "Veri"
    ws.append(["Sipariş Bilgisi", None, "Tutar Bilgisi"])                 # iki satırlı başlık (üst satır)
    ws.merge_cells("A1:B1")
    ws.append(["Sipariş No", "Tarih", "Tutar", "Miktar", "Onay", "Saat", " boşluklu ", "Not"])
    ws.append(["UYD-1", _date(2025, 3, 1), 1234.5, 3, True, _time(13, 45, 10), "  baş", "ÇĞİÖŞÜ çğıöşü"])
    ws.append(["UYD-2", _datetime(2025, 3, 2, 8, 30, 15), -99.25, 0, False, None, None, "a;b"])
    ws.append([None, None, None, None, None, None, None, None])
    ws.append(["UYD-3", _datetime(2024, 12, 31, 23, 59, 59, 500000), 0.1, 12345678901234, None, None, "x", None])
    ws["J9"].number_format = "0.00"                                     # biçimli boş hücre: boyut büyür
    wb.create_sheet("Ikinci").append(["İkinci sayfa", 1, 2.5])


def _basliksiz(wb):
    ws = wb.active
    for i in range(1, 6):
        ws.append([f"UYD-{i}", _date(2025, 1, i), i * 10.5, i, "Uyd Tedarikci"])


HAM_XML = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{}</sheetData>'
           '</worksheet>')
_CT = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
       '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
       '<Default Extension="xml" ContentType="application/xml"/>'
       '<Override PartName="/xl/workbook.xml" '
       'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
       '<Override PartName="/xl/worksheets/sheet1.xml" '
       'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
_RELS = ('<?xml version="1.0" encoding="UTF-8"?><Relationships '
         'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
         'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
         'Target="xl/workbook.xml"/></Relationships>')
_WB = ('<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
       'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><bookViews>'
       '<workbookView activeTab="0"/></bookViews><sheets><sheet name="Döküm" sheetId="1" r:id="rId1"/></sheets>'
       '</workbook>')
_WB_RELS = ('<?xml version="1.0" encoding="UTF-8"?><Relationships '
            'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/></Relationships>')


def _ham_kitap(satirlar_xml):
    """Boyutsuz (<dimension> yok) elle kurulmuş .xlsx — demo dökümleri gibi; satır uzunluğu son <c>'ye kadar."""
    b = _io.BytesIO()
    with _zip.ZipFile(b, "w") as z:
        z.writestr("[Content_Types].xml", _CT)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("xl/workbook.xml", _WB)
        z.writestr("xl/_rels/workbook.xml.rels", _WB_RELS)
        z.writestr("xl/worksheets/sheet1.xml", HAM_XML.format(satirlar_xml))
    return b.getvalue()


def _is(r, metin):
    return f'<c r="{r}" t="inlineStr"><is><t>{metin}</t></is></c>'


BOYUTSUZ = ('<row r="1">' + _is("A1", "No") + _is("B1", "Ad") + _is("C1", "Tutar") + '</row>'
            '<row r="2">' + _is("A2", "UYD-1") + '<c r="C2"><v>12.5</v></c></row>'
            '<row r="4">' + _is("A4", "UYD-2") + '<c r="B4" t="b"><v>1</v></c><c r="D4"><v>7</v></c></row>'
            '<row r="6"/>')


def _vakalar():
    """(ad, içerik, hızlı yol KULLANILMALI mı — None: iki yol da kabul, yalnız birebir şart)."""
    v = [("karisik", _kitap(_karisik), True), ("basliksiz", _kitap(_basliksiz), True),
         ("boyutsuz", _ham_kitap(BOYUTSUZ), True),
         ("boyutsuz_degersiz_hucre", _ham_kitap(BOYUTSUZ.replace('</row><row r="4">', '<c r="E2" s="0"/></row><row r="4">')), False),
         ("boyutsuz_bos_hucre", _ham_kitap(BOYUTSUZ.replace('<c r="D4"><v>7</v></c>', '<c r="D4"><v>7</v></c><c r="F4"></c>')), False),
         # Tur 35C: '12.0' / üslü sayı artık düşürmez — openpyxl'in XML metninden verdiği değer (float) yazılır; birebir şart
         ("noktali_tam_sayi", _ham_kitap(BOYUTSUZ.replace("<v>12.5</v>", "<v>12.0</v>")), True),
         ("uslu_sayi", _ham_kitap(BOYUTSUZ.replace("<v>12.5</v>", "<v>1.5E3</v>")), True),
         ("hata_hucresi", _ham_kitap(BOYUTSUZ.replace('<c r="D4"><v>7</v></c>', '<c r="D4" t="e"><v>#N/A</v></c>')), False),
         ("bos_metin", _ham_kitap(BOYUTSUZ.replace(_is("B1", "Ad"), '<c r="B1" t="inlineStr"><is><t></t></is></c>')), False)]
    for ad in sorted(_os.listdir(FIXTURE)):
        if ad.endswith(".xlsx"):
            v.append((ad, open(_os.path.join(FIXTURE, ad), "rb").read(), True))
    return v


_VAKALAR = _vakalar()


@pytest.mark.parametrize("ad,icerik,hizli", _VAKALAR, ids=[x[0] for x in _VAKALAR])
def test_hizli_okuyucu_openpyxl_ile_birebir(ad, icerik, hizli):
    """Önizleme okuması (`_yukleme_kur` / `_ham_al` → ham satırlar, sayfa listesi, etkin sayfa) eski openpyxl okumasıyla
    birebir. hizli=True: calamine yolu KULLANILMALI (düşüş yok); False: bilinen fark türü → openpyxl'e KAYITLI düşüş."""
    from app.routers import import_ as imp
    from app.services.sources import excel as E
    sayfalar, etkin, beklenen = _openpyxl_ham(icerik)
    once = dict(E.DUSUS)
    y = imp._yukleme_kur(ad + ".xlsx", ".xlsx", icerik, "1:t", "")
    assert y.sayfalar == sayfalar and y.etkin == etkin
    assert _ayni(imp._ham_al(y, etkin), beklenen)
    assert (E.DUSUS != once) is (not hizli), (ad, E.DUSUS)
    if len(sayfalar) > 1:                                                # başka sayfa da (belirteçle sayfa seçimi)
        assert _ayni(imp._ham_al(y, sayfalar[1]), _openpyxl_ham(icerik, sayfalar[1])[2])


@pytest.mark.parametrize("ad", ["01-Siparisler-2023-2026.xlsx", "10-ERP-dokumu-basliksiz.xlsx",
                                "11-ERP-dokumu-farkli-basliklar.xlsx", "12-Guncelleme-Ekim.xlsx",
                                "13-Yazim-farkli-tedarikciler.xlsx"])
def test_demo_dosyalari_birebir(ad):
    """Demo dökümleri (uydurma veri, depo dışında; yoksa atlanır): hızlı okuyucu openpyxl ile birebir, düşmeden."""
    yol = _os.path.join(DEMO, ad)
    if not _os.path.exists(yol):
        pytest.skip("demo dosyası yok")
    from app.services.sources import excel as E
    icerik = open(yol, "rb").read()
    sayfalar, etkin, _, ham = E.hizli_oku(icerik)
    s2, e2, beklenen = _openpyxl_ham(icerik)
    assert (sayfalar, etkin) == (s2, e2)
    assert _ayni(ham, beklenen)


def _temiz(j):
    if isinstance(j, dict):
        return {k: _temiz(v) for k, v in j.items() if k not in ("sure_ms", "yukleme_belirteci")}
    if isinstance(j, list):
        return [_temiz(v) for v in j]
    return j


@pytest.mark.parametrize("ad", sorted(a for a in _os.listdir(FIXTURE) if a.endswith(".xlsx")) + ["_karisik", "_boyutsuz"])
def test_onizleme_yaniti_calamine_openpyxl_ayni(admin_client, monkeypatch, ad):
    """API önizleme yanıtı (ilk + 'ilk satır başlık/veri' iki kararı): hızlı okuyucu ↔ openpyxl (calamine kapalı)
    birebir; tek fark süre alanı (sure_ms) ve belirteç."""
    from app.routers import import_ as imp
    from app.services.sources import excel as E
    if ad == "_karisik":
        icerik = _kitap(_karisik)
    elif ad == "_boyutsuz":
        icerik = _ham_kitap(BOYUTSUZ)
    else:
        icerik = open(_os.path.join(FIXTURE, ad), "rb").read()

    def yanitlar():
        imp._ONBELLEK.bosalt()
        r = admin_client.post("/api/import/preview", data={"otomatik_baslik": "true"},
                              files={"file": ("d.xlsx", icerik, "application/octet-stream")})
        assert r.status_code == 200, r.text
        j = r.json()
        out = [_temiz(j)]
        for yok in ("true", "false"):
            r2 = admin_client.post("/api/import/preview", data={"otomatik_baslik": "true", "baslik_yok": yok,
                                                                "yukleme": j["yukleme_belirteci"]})
            out.append(_temiz(r2.json()) if r2.status_code == 200 else r2.status_code)
        return out
    hizli = yanitlar()
    monkeypatch.setattr(E, "HAS_CALAMINE", False)
    assert yanitlar() == hizli


def test_calamine_yoksa_kayitli_dusus(caplog, monkeypatch):
    """Kurulum yoksa önizleme openpyxl ile sürer ve düşüş GÜNLÜĞE + sayaca yazılır (sessiz değil)."""
    import logging
    from app.routers import import_ as imp
    from app.services.sources import excel as E
    monkeypatch.setattr(E, "HAS_CALAMINE", False)
    icerik = _kitap(_basliksiz)
    once = E.DUSUS.get("calamine_kurulu_degil", 0)
    with caplog.at_level(logging.WARNING, logger="app.services.sources.excel"):
        y = imp._yukleme_kur("d.xlsx", ".xlsx", icerik, "1:t", "")
    assert _ayni(imp._ham_al(y, y.etkin), _openpyxl_ham(icerik)[2])
    assert E.DUSUS["calamine_kurulu_degil"] == once + 1
    assert any("calamine_kurulu_degil" in r.getMessage() for r in caplog.records)


# ── 4) Önizleme ısıtması uygulamayla yarışmaz ────────────────────────────────────────────────────────────────────────

def _isitma_ortami(monkeypatch):
    from app.routers import import_ as imp
    monkeypatch.setattr(imp, "ISITMA_GECIKME_SN", 0.0, raising=False)
    icerik = _kitap(_basliksiz)
    y = imp._yukleme_kur("d.xlsx", ".xlsx", icerik, "1:t", "")
    imp._onizleme_hesapla(y, "", True, None, None, None)
    return imp, y


def _isitma_sonucu_var(imp, y, yok):
    return any(k[3] is yok for k in y.sonuc)


def test_isitma_uygulama_surerken_baslamaz(client, monkeypatch):
    """Uygulama sürerken (ya da ısıtma beklerken başlarsa) öteki seçenek HESAPLANMAZ; uygulama yokken hesaplanır."""
    imp, y = _isitma_ortami(monkeypatch)
    iz = imp._uygulama_izi()
    next(iz)                                                            # /apply sürüyor
    try:
        imp._isit(y, "", [False], None)
    finally:
        next(iz, None)
    assert not _isitma_sonucu_var(imp, y, False)
    imp._isit(y, "", [False], None)                                     # uygulama bitti → ısıtma yapılır
    assert _isitma_sonucu_var(imp, y, False)


def test_isitma_hesap_ortasinda_uygulama_baslarsa_durur(client, monkeypatch):
    """Isıtma hesaplarken uygulama başlar → bir sonraki aşama sınırında durur, yarım sonuç saklanmaz."""
    imp, y = _isitma_ortami(monkeypatch)
    asil = imp.preview_with_samples
    cagri = []

    def araya_uygulama(*a, **k):
        cagri.append(1)
        iz = imp._uygulama_izi()
        next(iz)                                                        # hesap sürerken /apply başladı
        try:
            return asil(*a, **k)
        finally:
            next(iz, None)
    monkeypatch.setattr(imp, "preview_with_samples", araya_uygulama)
    imp._isit(y, "", [False], None)
    assert cagri == [1]
    assert not _isitma_sonucu_var(imp, y, False)


def test_apply_ucu_uygulama_izi_birakir(admin_client, monkeypatch):
    """/apply isteği iz bırakır (nesil +1) ve bitince 'etkin' sıfıra döner (hata yolunda da)."""
    from app.routers import import_ as imp
    n0, e0 = imp._uygulama_durumu()
    r = admin_client.post("/api/import/apply", files={"file": ("d.xlsx", _kitap(_basliksiz), "application/octet-stream")},
                          data={"data_type": "orders", "mapping_json": "{}", "dry_run": "true"})
    assert r.status_code in (200, 400, 422), r.text[:300]
    n1, e1 = imp._uygulama_durumu()
    assert n1 == n0 + 1 and e1 == e0 == 0
