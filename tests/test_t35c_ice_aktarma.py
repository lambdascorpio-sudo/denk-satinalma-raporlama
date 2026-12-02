"""Tur 35-C — içe aktarma: toplu "Yok say" · paket uygulama ilerlemesi · önizleme hızı (hızlı okuyucu) · arama ısıtma.
Uydurma fixture; gerçek firma/ürün adı YOK.

1. Toplu Yok say: tür kararında `store_unmapped: false` TEK istekte türün tüm kaynaklarına gider; sonuç her kaynağa ayrı
   ayrı (tekil kural) gönderilmesiyle BİREBİR aynı veritabanı (serbest alan yok, alan kaydı yok, aynı sayılar).
2. İlerleme: `GET /paket/{paket}?ilerleme=true` — uygula sürerken işlenen/toplam, bitince `bitti`.
3. Hızlı okuyucu: boş paylaşılan metin (<si><t/></si>), \\r\\n'li metin ve '5.0' / üslü sayı artık openpyxl'e düşürmez;
   ham satırlar ve önizleme yanıtı openpyxl ile birebir. calamine yoksa kayıtlı düşüş (değişmedi).
4. Isıtma: arka plan ısıtması arama dizinini kurar; sonuç soğuk aramayla aynı. Silme/geri dönüş de ısıtmayı tetikler.
"""
import io
import json
import re
import sqlite3
import zipfile

import openpyxl
import pytest

H_SIP = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Malzeme Kodu", "Onay Tarihi", "Miktar",
         "Birim Fiyat", "Tutar", "Para Birimi", "Uyd Not", "Uyd Bölüm"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _s(no, i):
    return [no, "01", "Uyd Tedarik A Ltd. Şti.", f"Uyd Parça {i}", f"UP-{i:03d}", "05.01.2026", i + 1, 10.0,
            10.0 * (i + 1), "TRY", f"not {i}", f"bölüm {i % 3}"]


def _kitap(satirlar, basliklar=H_SIP):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sayfa1"
    for r in [basliklar] + satirlar:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _paket(c, dosyalar):
    r = c.post("/api/import/paket", files=[("files", (ad, veri, XLSX)) for ad, veri in dosyalar])
    assert r.status_code == 200, r.text[:600]
    return r.json()


def _tur(pj, vt):
    return next(t for t in pj["turler"] if t["veri_turu"] == vt)


def _uygula(c, pj, govde):
    r = c.post(f"/api/import/paket/{pj['paket']}/uygula", json=govde)
    assert r.status_code == 200, r.text[:800]
    return r.json()


def _dokum(db):
    """Veritabanının içe aktarmadan etkilenen kısmı — kimlikten bağımsız, sıralı."""
    c = sqlite3.connect(db)
    try:
        return {
            "kalem": sorted(c.execute(
                "SELECT po.order_no, oi.quantity, oi.unit_price, oi.extra FROM order_items oi "
                "JOIN purchase_orders po ON po.id = oi.order_id").fetchall(), key=repr),
            "siparis": sorted(c.execute("SELECT order_no, extra FROM purchase_orders").fetchall(), key=repr),
            "alan": sorted(c.execute("SELECT key, label, entity, source FROM field_registry").fetchall()),
        }
    finally:
        c.close()


DOSYALAR = [(f"ay-{n}.xlsx", _kitap([_s(f"UYD-{n}-{i}", i) for i in range(4)])) for n in range(3)]


def _yeni_db(monkeypatch, tmp_path, ad):
    """Aynı test içinde ikinci, boş veritabanı + yeni yönetici oturumu (eşdeğerlik karşılaştırması için)."""
    import app.database as database
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / ad))
    c = TestClient(app)
    c.__enter__()
    assert c.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "admin123", "new_password": "Test-Sifre-2026"}).status_code == 200
    return c


# ── 1. Toplu Yok say ≡ tekil kural ─────────────────────────────────────────────────────────────────────────────────

def test_toplu_yok_say_tek_istek_tekil_kuralla_birebir(admin_client, db_path, monkeypatch, tmp_path):
    # A) toplu: tür kararı TEK istekte, store_unmapped false
    pj = _paket(admin_client, DOSYALAR)
    t = _tur(pj, "orders")
    assert len(t["dosyalar"]) == 3
    sa = _uygula(admin_client, pj, {"turler": [{"veri_turu": "orders", "mapping": t["esleme"]["mapping"],
                                                "gerekce": "uydurma", "store_unmapped": False}]})
    assert sa["durum"] == "tamam", sa
    toplu = _dokum(db_path)
    # B) tekil: aynı dosyalar, her kaynak AYRI kaynak kararıyla (kaynaklar[]), store_unmapped false
    c2 = _yeni_db(monkeypatch, tmp_path, "tekil.db")
    try:
        pj2 = _paket(c2, DOSYALAR)
        t2 = _tur(pj2, "orders")
        kaynaklar = [{"kaynak": d["kaynak"], "veri_turu": "orders", "mapping": t2["esleme"]["mapping"],
                      "gerekce": "uydurma", "store_unmapped": False} for d in t2["dosyalar"]]
        sb = _uygula(c2, pj2, {"kaynaklar": kaynaklar})
        assert sb["durum"] == "tamam", sb
        tekil = _dokum(str(tmp_path / "tekil.db"))
    finally:
        c2.__exit__(None, None, None)
    assert toplu == tekil
    # Yok say gerçekten uygulandı: eşlenmeyen dolu sütunlar ne serbest alan kaydında ne kalem/sipariş extra'sında
    assert toplu["kalem"] and not [a for a in toplu["alan"] if a[3] == "serbest"]
    assert not any("Uyd Not" in json.dumps(x, ensure_ascii=False) for x in toplu["kalem"] + toplu["siparis"])
    assert [k["durum"] for k in sa["kaynaklar"]] == ["uygulandi"] * 3


def test_varsayilan_sakla_degismedi(admin_client, db_path):
    """Kanıt karşılığı: store_unmapped gönderilmezse eşlenmeyen sütunlar SAKLANIR (evrensel sütun ilkesi)."""
    pj = _paket(admin_client, DOSYALAR[:1])
    t = _tur(pj, "orders")
    _uygula(admin_client, pj, {"turler": [{"veri_turu": "orders", "mapping": t["esleme"]["mapping"],
                                           "gerekce": "uydurma"}]})
    assert [a for a in _dokum(db_path)["alan"] if a[3] == "serbest"]


# ── 2. İlerleme ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_ilerleme_ucu_cok_dosya(admin_client, monkeypatch):
    from app.routers import import_ as imp
    from app.routers import import_paket as P
    dosyalar = [(f"d-{n:02d}.xlsx", _kitap([_s(f"UYD-P{n}-{i}", i) for i in range(2)])) for n in range(12)]
    pj = _paket(admin_client, dosyalar)
    r = admin_client.get(f"/api/import/paket/{pj['paket']}", params={"ilerleme": "true"})
    assert r.status_code == 200 and r.json()["ilerleme"]["durum"] == "yok"
    assert "kaynaklar" not in r.json()                                     # hafif: önizleme hesaplanmaz
    p = P._PAKETLER._d[pj["paket"]]
    goruntu = []
    gercek = imp.dosya_uygula

    def izle(*a, **k):
        goruntu.append(P._ilerleme_ozeti(p))
        return gercek(*a, **k)
    monkeypatch.setattr(imp, "dosya_uygula", izle)
    t = _tur(pj, "orders")
    s = _uygula(admin_client, pj, {"turler": [{"veri_turu": "orders", "mapping": t["esleme"]["mapping"],
                                               "gerekce": "uydurma"}]})
    assert s["durum"] == "tamam"
    assert [g["islenen"] for g in goruntu] == list(range(12))
    assert [g["sira"] for g in goruntu] == list(range(1, 13))
    assert all(g["durum"] == "yaziliyor" and g["toplam"] == 12 and g["denetlenen"] == 12 and g["kuru"] is False
               and g["dosya"].startswith("d-") for g in goruntu)
    son = admin_client.get(f"/api/import/paket/{pj['paket']}", params={"ilerleme": "true"}).json()["ilerleme"]
    assert son["durum"] == "bitti" and son["islenen"] == 12 and son["toplam"] == 12 and son["gecen_sn"] >= 0


def test_ilerleme_kaynak_hatasinda_durdu_ve_nerede(admin_client, monkeypatch):
    """DENETIM-35C: kaynak hata verip paket durunca ilerleme 'bitti N/N' DEMEZ — durdu + hangi kaynak + kaç yazıldı."""
    from fastapi import HTTPException
    from app.routers import import_ as imp
    dosyalar = [(f"h-{n}.xlsx", _kitap([_s(f"UYD-H{n}-{i}", i) for i in range(2)])) for n in range(4)]
    pj = _paket(admin_client, dosyalar)
    gercek, say = imp.dosya_uygula, {"n": 0}

    def ucuncude_hata(*a, **k):
        say["n"] += 1
        if say["n"] == 3:
            raise HTTPException(400, "uydurma kaynak hatası")
        return gercek(*a, **k)
    monkeypatch.setattr(imp, "dosya_uygula", ucuncude_hata)
    t = _tur(pj, "orders")
    s = _uygula(admin_client, pj, {"turler": [{"veri_turu": "orders", "mapping": t["esleme"]["mapping"],
                                               "gerekce": "uydurma"}]})
    assert s["durum"] == "yarim"
    il = admin_client.get(f"/api/import/paket/{pj['paket']}", params={"ilerleme": "true"}).json()["ilerleme"]
    assert il["durum"] == "durdu" and il["toplam"] == 4
    assert il["yazilan"] == 2 and il["islenen"] == 3                       # 2 yazıldı, 3.'de durdu
    assert il["hata_sira"] == 3 and il["hata_dosya"] == "h-2.xlsx" and il["hata_kaynak"]


def test_uygulama_surerken_ikinci_is_reddedilir_ilerleme_ezilmez(admin_client, monkeypatch):
    """DENETIM-35C: aynı pakette uygulama sürerken 'önce dene' / başka kaynak seçimi ilerlemenin üstüne YAZMAZ —
    ikinci iş 409 ile reddedilir (hiçbir şey yazılmaz), ilk işin ilerlemesi aynen kalır."""
    from app.routers import import_ as imp
    from app.routers import import_paket as P
    dosyalar = [(f"e-{n}.xlsx", _kitap([_s(f"UYD-E{n}-{i}", i) for i in range(2)])) for n in range(2)]
    pj = _paket(admin_client, dosyalar)
    t = _tur(pj, "orders")
    p = P._PAKETLER._d[pj["paket"]]
    gercek, ikinci = imp.dosya_uygula, []

    def arada_ikinci_is(*a, **k):
        if not ikinci:
            once = P._ilerleme_ozeti(p)
            kuru = {"dry_run": True, "kaynaklar": [{"kaynak": t["dosyalar"][1]["kaynak"], "veri_turu": "orders",
                                                    "mapping": t["esleme"]["mapping"], "gerekce": "uydurma"}]}
            with pytest.raises(P.HTTPException) as e:
                P._uygula(pj["paket"], P.PaketUygula(**kuru), None, {"id": 1, "username": "admin"})
            ikinci.append((e.value.status_code, once, P._ilerleme_ozeti(p)))
        return gercek(*a, **k)
    monkeypatch.setattr(imp, "dosya_uygula", arada_ikinci_is)
    s = _uygula(admin_client, pj, {"turler": [{"veri_turu": "orders", "mapping": t["esleme"]["mapping"],
                                               "gerekce": "uydurma"}]})
    assert s["durum"] == "tamam"
    kod, once, sonra = ikinci[0]
    assert kod == 409
    assert {k: v for k, v in sonra.items() if k != "gecen_sn"} == {k: v for k, v in once.items() if k != "gecen_sn"}
    assert once["kuru"] is False and once["durum"] == "yaziliyor"
    # iş bitince yeni iş kabul edilir
    r = admin_client.post(f"/api/import/paket/{pj['paket']}/uygula", json={
        "dry_run": True, "turler": [{"veri_turu": "orders", "mapping": t["esleme"]["mapping"], "gerekce": "uydurma"}]})
    assert r.status_code in (200, 409) and (r.status_code == 200 or "zaten" in r.text)


def test_ilerleme_reddedilen_uygulamada_durdu(admin_client):
    pj = _paket(admin_client, DOSYALAR[:1])
    t = _tur(pj, "orders")
    m = dict(t["esleme"]["mapping"], order_no=99)                          # dosyada olmayan sütun → 400, hiçbir şey yazılmaz
    r = admin_client.post(f"/api/import/paket/{pj['paket']}/uygula",
                          json={"turler": [{"veri_turu": "orders", "mapping": m, "gerekce": "uydurma"}]})
    assert r.status_code == 400
    il = admin_client.get(f"/api/import/paket/{pj['paket']}", params={"ilerleme": "true"}).json()["ilerleme"]
    assert il["durum"] == "durdu" and il["islenen"] == 0


def test_ilerleme_baskasinin_paketi_410(admin_client, client):
    pj = _paket(admin_client, DOSYALAR[:1])
    admin_client.post("/api/auth/logout")
    r = client.get(f"/api/import/paket/{pj['paket']}", params={"ilerleme": "true"})
    assert r.status_code in (401, 403, 410)


# ── 3. Hızlı okuyucu: boş paylaşılan metin, \r\n, noktalı/üslü sayı ────────────────────────────────────────────────

def _openpyxl_ham(icerik):
    wb = openpyxl.load_workbook(io.BytesIO(icerik), read_only=True, data_only=True)
    try:
        return [list(r) for r in wb[wb.active.title].iter_rows(values_only=True)]
    finally:
        wb.close()


def _ayni(a, b):
    return a == b and len(a) == len(b) and all(len(x) == len(y) and all(type(p) is type(q) for p, q in zip(x, y))
                                               for x, y in zip(a, b))


_RE_SATIR_ICI = re.compile(rb'<c r="([A-Z]+\d+)"((?: s="\d+")?) t="inlineStr"><is><t(?: [^>]*)?>(.*?)</t></is></c>', re.S)


def _paylasilan_yap(ham: bytes, metin_duzelt) -> bytes:
    """openpyxl satır içi metin yazar; ERP (Excel) paylaşılan metin tablosu yazar → satır içi metinleri tabloya taşı."""
    zin, zout = zipfile.ZipFile(io.BytesIO(ham)), io.BytesIO()
    tablo: list = []

    def sira(m):
        if m.group(3) not in tablo:
            tablo.append(m.group(3))
        return b'<c r="%s"%s t="s"><v>%d</v></c>' % (m.group(1), m.group(2), tablo.index(m.group(3)))
    with zipfile.ZipFile(zout, "w", zipfile.ZIP_DEFLATED) as z:
        for ad in zin.namelist():
            v = zin.read(ad)
            if ad == "xl/worksheets/sheet1.xml":
                v = v.replace(b"<v>10</v>", b"<v>10.0</v>", 3).replace(b"<v>20</v>", b"<v>2E1</v>", 1)
                v = _RE_SATIR_ICI.sub(sira, v)                 # sayılar ÖNCE (paylaşılan metin sırası da <v>)
                assert b"inlineStr" not in v
            elif ad == "[Content_Types].xml":
                v = v.replace(b"</Types>", b'<Override PartName="/xl/sharedStrings.xml" ContentType="application/'
                              b'vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>')
            elif ad == "xl/_rels/workbook.xml.rels":
                v = v.replace(b"</Relationships>", b'<Relationship Id="rIdSS" Type="http://schemas.openxmlformats.org/'
                              b'officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
                              b"</Relationships>")
            z.writestr(ad, v)
        govde = b"".join(metin_duzelt(b"<si><t>%s</t></si>" % t) for t in tablo)
        z.writestr("xl/sharedStrings.xml", b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n<sst xmlns='
                   b'"http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="%d" uniqueCount="%d">%s</sst>'
                   % (len(tablo), len(tablo), govde))
    return zout.getvalue()


def _erp_kitabi(metin_duzelt=lambda si: si):
    """ERP dökümü taklidi: boş paylaşılan metin, satır sonlu (\\r\\n) metin, '10.0' ve üslü sayı metinleri."""
    satirlar = [_s(f"UYD-E-{i}", i) for i in range(6)]
    for i, r in enumerate(satirlar):
        r[10] = "BOSYER" if i % 2 else f"çok satırlı CRSATIR {i}"
        r[11] = "BOSYER"

    def duzelt(si):
        return metin_duzelt(si.replace(b"<t>BOSYER</t>", b"<t/>").replace(b"CRSATIR", b"\r\nikinci satir"))
    return _paylasilan_yap(_kitap(satirlar), duzelt)


def test_hizli_okuyucu_erp_paylasilan_metin_birebir_ve_dusmez():
    from app.routers import import_ as imp
    from app.services.sources import excel as E
    icerik = _erp_kitabi()
    beklenen = _openpyxl_ham(icerik)
    assert "" in beklenen[2] and any(isinstance(v, float) and v == 10.0 for v in beklenen[1])   # fixture gerçekten zor
    assert any(isinstance(v, str) and "\n" in v for r in beklenen for v in r)
    sayfalar, etkin, _, ham = E.hizli_oku(icerik)                        # DÜŞMEZ (eskiden: paylasilan_metin)
    assert _ayni(ham, beklenen)
    once = dict(E.DUSUS)
    y = imp._yukleme_kur("erp.xlsx", ".xlsx", icerik, "1:t", "")
    assert _ayni(imp._ham_al(y, y.etkin), beklenen) and E.DUSUS == once


@pytest.mark.parametrize("bozuk,neden", [
    (b"<t xml:space=\"preserve\"> </t>", "paylasilan_metin"),           # yalnız boşluk: garanti yok → düşüş
    (b"<t>a\rb</t>", "paylasilan_metin"),                               # tek CR
    (b"<t>a&#13;b</t>", "paylasilan_metin"),                            # karakter başvurusu CR
])
def test_hizli_okuyucu_garanti_edemedigi_metinde_hala_duser(bozuk, neden):
    from app.services.sources import excel as E
    icerik = _erp_kitabi(lambda si: si.replace(b"<t>Uyd Not</t>", bozuk))
    assert bozuk in zipfile.ZipFile(io.BytesIO(icerik)).read("xl/sharedStrings.xml")
    with pytest.raises(E.HizliOkumaYok) as e:
        E.hizli_oku(icerik)
    assert str(e.value) == neden
    from app.routers import import_ as imp                              # düşüşle de sonuç openpyxl ile aynı
    y = imp._yukleme_kur("erp.xlsx", ".xlsx", icerik, "1:t", "")
    assert _ayni(imp._ham_al(y, y.etkin), _openpyxl_ham(icerik))


def _sayfa_yamasi(eski: bytes, yeni: bytes) -> bytes:
    """Tek hücreli openpyxl kitabının sayfa XML'inde bir parçayı değiştirir."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Kod", "Değer"])
    ws.append(["UYD-1", "YAMAYERI"])
    b = io.BytesIO()
    wb.save(b)
    zin, zout = zipfile.ZipFile(io.BytesIO(b.getvalue())), io.BytesIO()
    with zipfile.ZipFile(zout, "w") as z:
        for ad in zin.namelist():
            v = zin.read(ad)
            if ad == "xl/worksheets/sheet1.xml":
                assert eski in v
                v = v.replace(eski, yeni)
            z.writestr(ad, v)
    return zout.getvalue()


def test_metin_turlu_hucredeki_sayi_metni_duzeltilmez_ve_dusurmez():
    """DENETIM-35C: t="str" (formül metni) hücresindeki '1E5' metin kalır; sayı düzeltmesi bu hücreyi ATLAR ve hızlı yol
    düşmez (atlama satırı kapatılırsa calamine metni sayı sanılıp openpyxl'e düşer → bu test KIRMIZI)."""
    from app.services.sources import excel as E
    icerik = _sayfa_yamasi(b'<c r="B2" t="inlineStr"><is><t>YAMAYERI</t></is></c>',
                           b'<c r="B2" t="str"><f>"1E5"</f><v>1E5</v></c>')
    beklenen = _openpyxl_ham(icerik)
    assert beklenen[1][1] == "1E5"
    _, _, _, ham = E.hizli_oku(icerik)                                  # düşüş YOK (HizliOkumaYok fırlamaz)
    assert _ayni(ham, beklenen)


def test_kendinden_kapali_bos_paylasilan_metin_openpyxl_ile_ayni():
    """DENETIM-35C: paylaşılan metin `<si/>` (t'siz boş): openpyxl '' okur; hızlı okuyucu da '' vermeli (eskiden None)."""
    from app.services.sources import excel as E
    icerik = _erp_kitabi(lambda si: si.replace(b"<si><t/></si>", b"<si/>"))
    assert b"<si/>" in zipfile.ZipFile(io.BytesIO(icerik)).read("xl/sharedStrings.xml")
    beklenen = _openpyxl_ham(icerik)
    assert "" in beklenen[2]
    once = dict(E.DUSUS)
    _, _, _, ham = E.hizli_oku(icerik)
    assert _ayni(ham, beklenen) and E.DUSUS == once


def test_tarih_bicimli_uslu_hucre_dusur(monkeypatch):
    """Sayı metni düzeltmesi yalnız sayı hücresinde: hücre calamine'de sayı değilse (tarih) → düşüş, uydurma yok."""
    from app.services.sources import excel as E
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Tarih"])
    ws.append([45000])
    ws["A2"].number_format = "dd.mm.yyyy"
    b = io.BytesIO()
    wb.save(b)
    zin, zout = zipfile.ZipFile(io.BytesIO(b.getvalue())), io.BytesIO()
    with zipfile.ZipFile(zout, "w") as z:
        for ad in zin.namelist():
            v = zin.read(ad)
            if ad == "xl/worksheets/sheet1.xml":
                v = v.replace(b"<v>45000</v>", b"<v>4.5E4</v>")
            z.writestr(ad, v)
    with pytest.raises(E.HizliOkumaYok):
        E.hizli_oku(zout.getvalue())


def _temiz(j):
    if isinstance(j, dict):
        return {k: _temiz(v) for k, v in j.items() if k not in ("sure_ms", "yukleme_belirteci", "paket")}
    if isinstance(j, list):
        return [_temiz(v) for v in j]
    return j


def test_paket_onizleme_govdesi_hizli_ve_openpyxl_birebir(admin_client, monkeypatch):
    """Önizleme gövdesi (paket + tek dosya) hızlı okuyucuyla ve calamine kapalıyken (openpyxl) BİREBİR."""
    from app.routers import import_ as imp
    from app.services.sources import excel as E
    icerik = _erp_kitabi()

    def govdeler():
        imp._ONBELLEK.bosalt()
        pk = _paket(admin_client, [("erp.xlsx", icerik)])
        r = admin_client.post("/api/import/preview", data={"otomatik_baslik": "true"},
                              files={"file": ("erp.xlsx", icerik, XLSX)})
        assert r.status_code == 200, r.text[:300]
        return _temiz(pk), _temiz(r.json())
    once = dict(E.DUSUS)
    hizli = govdeler()
    assert E.DUSUS == once                                               # hızlı yol gerçekten kullanıldı
    monkeypatch.setattr(E, "HAS_CALAMINE", False)
    assert govdeler() == hizli
    assert E.DUSUS.get("calamine_kurulu_degil", 0) > once.get("calamine_kurulu_degil", 0)   # kurulum yoksa düşer


# ── 4. Arama dizini ısıtma ────────────────────────────────────────────────────────────────────────────────────────

def _ara_dizini_var():
    from app.services.analytics import icgoru as I
    surum = I.veri_surumu()                                              # kilit DIŞINDA (veri_surumu kilidi alır)
    with I._KILIT:
        return [k for k in I._ONBELLEK if k[0] == "ara_dizin" and k[1] == surum]


def test_isitma_arama_dizinini_kurar_sonuc_ayni(admin_client, monkeypatch):
    from app.routers import import_ as imp
    from app.services.analytics import icgoru as I
    pj = _paket(admin_client, DOSYALAR[:1])
    t = _tur(pj, "orders")
    _uygula(admin_client, pj, {"turler": [{"veri_turu": "orders", "mapping": t["esleme"]["mapping"],
                                           "gerekce": "uydurma"}]})
    I.onbellek_temizle()
    soguk = admin_client.get("/api/ara", params={"q": "UYD-0-1"}).json()
    I.onbellek_temizle()
    assert not _ara_dizini_var()
    monkeypatch.setattr(imp, "ANALIZ_ISITMA", True)
    th = imp.analiz_isit_baslat(gecikme=0)
    th.join(60)
    assert not th.is_alive()
    assert _ara_dizini_var()                                             # dizin arka planda kuruldu
    assert admin_client.get("/api/ara", params={"q": "UYD-0-1"}).json() == soguk


def test_uygulama_silme_geri_donus_isitmayi_tetikler(admin_client, monkeypatch):
    from app.routers import import_ as imp
    cagri = []

    def isit(*a, **k):
        cagri.append("isit")
        with imp._ANALIZ_ISIT_KILIT:        # Tur 63-C: gerçek tetik gibi nesli artırır — veri değişikliği ara katmanı
            imp._ANALIZ_ISIT["nesil"] += 1  # (main.VeriDegisinceIsit) uç ısıttıysa ikinci kez tetiklemez; sayım bunu da sınar
    monkeypatch.setattr(imp, "analiz_isit_baslat", isit)
    pj = _paket(admin_client, DOSYALAR[:1])
    t = _tur(pj, "orders")
    s = _uygula(admin_client, pj, {"turler": [{"veri_turu": "orders", "mapping": t["esleme"]["mapping"],
                                               "gerekce": "uydurma"}]})
    assert cagri == ["isit"]                                              # içe aktarma (mevcut 17I)
    run_id = s["kaynaklar"][0]["import_run_id"]
    sayim = admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": run_id})
    assert sayim.status_code == 200, sayim.text[:300]
    sj = sayim.json()
    r = admin_client.post("/api/settings/veri/uygula", json={
        "islem": "geri_al", "run_id": run_id, "onay": f"#{run_id}", "beklenen_toplam": sj["toplam"],
        "beklenen_geri_donen": sj["toplam_geri_donen"]})
    assert r.status_code == 200, r.text[:300]
    assert cagri == ["isit", "isit"]                                      # silme / geri alma
    yedekler = admin_client.get("/api/settings/backups").json()
    ad = (yedekler.get("backups") if isinstance(yedekler, dict) else yedekler)[0]["name"]
    r = admin_client.post(f"/api/settings/backups/{ad}/restore")
    assert r.status_code == 200, r.text[:300]
    assert cagri == ["isit", "isit", "isit"]                              # geri dönüş
