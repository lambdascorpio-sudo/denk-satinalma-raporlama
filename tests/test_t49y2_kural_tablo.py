"""Tur 49-Y2 — karar 2026-10-13, karar C: "Teklif ile sipariş tipinin ne alakası var".

Sütun kuralı TABLO BAZINDA uygulanır (app/filters.py KURAL_TABLO_ALANLARI): kuralın alanı teklif/talep tablosunda yoksa
(sipariş tipi, ödeme, sipariş serbest alanı) kural o tabloya GİRMEZ — teklif/talep görünürlüğünü yalnız firma yetkisi
ve tabloda karşılığı olan kurallar (para birimi teklif+talep, talep eden talep) belirler. Tabloda karşılığı olan kural
hâlâ uygulanır (değeri boş/farklı kayıt görünmez). Cari karar dışında: her kuralda kapsam dışı. Firma yetkisi ve kişi
izni (Benim verilerim) aynen geçerli. Kuralı tabloyu BÜTÜNÜYLE kapatan durumda (göçten kalmış doğrulanamayan alan)
Talepler de Teklifler gibi `kapsam_disi` bildirir — "kayıt yok" demez. Veriler uydurma (D._seed)."""
import sqlite3

import pytest

from tests import test_firma_yetki_detektor as D
from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil

_Q = "?page=1&page_size=100"
EKRANLAR = ["teklifler", "talepler", "siparisler"]


def _izleyici(admin, ad, firmalar, kurallar, ekranlar=EKRANLAR):
    _kullanici(admin, ad, _profil(admin, ad, firmalar=firmalar, kurallar=kurallar, ekranlar=ekranlar))
    return _istemci(ad)


def _teklif_gruplari(c):
    r = c.get(f"/api/quotes/comparisons{_Q}")
    assert r.status_code == 200, r.text
    j = r.json()
    assert not j.get("kapsam_disi"), j.get("kapsam_disi")
    return {(g["company_id"], g["internal_req_no"]) for g in j["data"]}


def _talepler(c):
    r = c.get(f"/api/talepler/{_Q}")
    assert r.status_code == 200, r.text
    j = r.json()
    assert not j.get("kapsam_disi"), j.get("kapsam_disi")
    return {t["talep_no"] for t in j["data"]}


def _siparisler(c):
    r = c.get(f"/api/orders/{_Q}")
    assert r.status_code == 200, r.text
    return {o["id"] for o in r.json()["data"]}


def _ek_veri(db_path):
    """Para birimi kuralı için USD teklif + USD talep (firma A) — teklif/talep tablosunda VAR olan alan."""
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO requisitions(req_no, company_id, product_id, quantity, unit, currency, request_date, requestor)
            VALUES ('A-TALEP-USD', {D.A}, {D.URUN_ORTAK}, 3, 'AD', 'USD', '2025-02-26', 'Ali');
        INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit,
            currency, quote_date, notes) VALUES
            ('A-RFQ-USD', 'A-TALEP-USD', {D.SUP_A}, {D.A}, {D.URUN_ORTAK}, 9, 3, 'AD', 'USD', '2025-02-26', 'usd'),
            ('A-RFQ-USD', 'A-TALEP-USD', {D.SUP_ORTAK}, {D.A}, {D.URUN_ORTAK}, 8, 3, 'AD', 'USD', '2025-02-27', 'usd');
    """)
    c.commit()
    c.close()


@pytest.mark.parametrize("firmalar", [[1], None], ids=["firma-A", "tum-firmalar"])
def test_siparis_tipi_kurali_teklif_ve_talebi_gizlemez_siparisi_suzer(admin_client, db_path, firmalar):
    D._seed(db_path)
    c = _izleyici(admin_client, "t49y2-tip" + ("-a" if firmalar else ""), firmalar,
                  [{"field": "evrak_tipi", "values": ["PO001"]}])
    me = c.get("/api/auth/me").json()
    assert me["veri_yetkisi_kapsam_disi"] == ["cari"], me["veri_yetkisi_kapsam_disi"]   # teklif/talep artık değil
    teklif, talep = _teklif_gruplari(c), _talepler(c)
    if firmalar:   # firma sınırı aynen: B'nin teklifi/talebi görünmez
        assert teklif == {(D.A, "A-TALEP-1")} and talep == {"A-TALEP-1"}
        assert c.get(f"/api/quotes/comparisons/{D._anahtar(D.B, 'B-TALEP-7', D.URUN_B)}").status_code == 404
        assert _siparisler(c) == {D.PO_A1, D.PO_A2}
        # sipariş 459 eşi: kural içi siparişin 2 teklifi artık "kapsam dışı" değil, görünür
        s = c.get(f"/api/orders/{D.PO_A1}/process").json()
        assert len(s["actual_quotes"]) == 2 and not s.get("kapsam_disi"), s.get("kapsam_disi")
    else:
        assert teklif == {(D.A, "A-TALEP-1"), (D.B, "B-TALEP-7")} and talep == {"A-TALEP-1", "B-TALEP-7"}
        assert _siparisler(c) == {D.PO_A1, D.PO_A2, D.PO_B_ORTAK}   # PO_B (GIZLI-B-TIP) kural dışı
    assert D.PO_B not in _siparisler(c)
    # Teklif sayfasının açılış uçları kapsam dışı bildirmez
    for u in ("/api/quotes/summary?tasarruf=true", "/api/quotes/savings?limit=50&offset=0"):
        assert not c.get(u).json().get("kapsam_disi"), u


def test_teklif_tablosunda_olan_alanin_kurali_hala_uygulanir(admin_client, db_path):
    """Para birimi teklif ve talepte VAR → kural uygulanır: USD teklif/talep TL kuralında görünmez; kural yokken görünür."""
    D._seed(db_path)
    _ek_veri(db_path)
    kural = _izleyici(admin_client, "t49y2-pb", [D.A], [{"field": "para_birimi", "values": ["TL"]}])
    serbest = _izleyici(admin_client, "t49y2-pb0", [D.A], [])
    assert kural.get("/api/auth/me").json()["veri_yetkisi_kapsam_disi"] == ["cari"]
    assert _teklif_gruplari(serbest) == {(D.A, "A-TALEP-1"), (D.A, "A-TALEP-USD")}     # tohum kör değil
    assert _talepler(serbest) == {"A-TALEP-1", "A-TALEP-USD"}
    assert _teklif_gruplari(kural) == {(D.A, "A-TALEP-1")}
    assert _talepler(kural) == {"A-TALEP-1"}
    usd = _izleyici(admin_client, "t49y2-pbusd", [D.A], [{"field": "para_birimi", "values": ["USD"]}])
    assert _teklif_gruplari(usd) == {(D.A, "A-TALEP-USD")} and _talepler(usd) == {"A-TALEP-USD"}
    assert _siparisler(usd) == set()                                                     # siparişler TRY


def test_talep_eden_kurali_talebe_uygulanir_teklife_uygulanmaz(admin_client, db_path):
    D._seed(db_path)
    c = _izleyici(admin_client, "t49y2-te", None, [{"field": "talep_eden", "values": ["Ali"]}])
    assert _talepler(c) == {"A-TALEP-1"}                                   # B-TALEP-7 talep edeni GIZLI-B-TALEPCI
    assert _teklif_gruplari(c) == {(D.A, "A-TALEP-1"), (D.B, "B-TALEP-7")}  # teklifte talep eden alanı yok
    assert _siparisler(c) == {D.PO_A1, D.PO_A2}


def test_kisi_izni_teklif_ve_talepte_de_aynen_gecerli(admin_client, db_path):
    """Benim verilerim / satınalmacı süzgeci kişi izni ister: kurallı profilde teklif ve talep ucunda da sipariş ucuyla
    AYNI yanıt (izinsiz 403) — karar C kişi iznini gevşetmez."""
    D._seed(db_path)
    c = _izleyici(admin_client, "t49y2-kisi", [D.A], [{"field": "evrak_tipi", "values": ["PO001"]}])
    f = {"f": f"satinalmaci:{D.ALICI_ORTAK}"}
    kodlar = {u: c.get(u, params=f).status_code for u in (f"/api/orders/{_Q}", f"/api/quotes/comparisons{_Q}",
                                                         f"/api/talepler/{_Q}")}
    assert set(kodlar.values()) == {403}, kodlar


def test_kurali_tabloyu_kapatan_durumda_talepler_kapsam_disi_der(admin_client, db_path):
    """Göçten kalmış doğrulanamayan alan (veri_yetkisi_alani_mi değil) her tabloyu `0` ile kapatır (fail-closed):
    Talepler listesi "0 talep" değil `kapsam_disi` döner (Teklifler ile aynı) ve /me ikisini de bildirir."""
    D._seed(db_path)
    pid = _profil(admin_client, "t49y2-kapali", firmalar=[D.A], kurallar=[], ekranlar=EKRANLAR)
    _kullanici(admin_client, "t49y2-kapali", pid)
    h = sqlite3.connect(db_path)
    h.execute("INSERT INTO access_profile_rules(profile_id, field, value) VALUES(?, 'eski alan!', 'x')", (pid,))
    h.commit()
    h.close()
    c = _istemci("t49y2-kapali")
    assert set(c.get("/api/auth/me").json()["veri_yetkisi_kapsam_disi"]) == {"teklif", "talep", "cari"}
    t = c.get(f"/api/talepler/{_Q}").json()
    assert t["kapsam_disi"]["tur"] == "talep" and t["total"] is None and t["data"] == []
    q = c.get(f"/api/quotes/comparisons{_Q}").json()
    assert q["kapsam_disi"]["tur"] == "teklif" and q["total"] is None


def test_kural_etki_ipucu_tek_kaynak(admin_client, db_path):
    """Profil düzenleyicisi ipucu (`etki`) sunucudan, uygulanan haritadan türer: sipariş tipi teklif/talebi etkilemez."""
    D._seed(db_path)
    alanlar = {a["field"]: a["etki"] for a in admin_client.get("/api/auth/veri-yetkisi/alanlar").json()["fields"]}
    assert "teklifleri ve talepleri etkilemez" in alanlar["evrak_tipi"]
    assert "teklifler, talepler" in alanlar["para_birimi"] and "etkilemez" not in alanlar["para_birimi"]
    assert "talepler — teklifleri etkilemez" in alanlar["talep_eden"]


def test_kapsam_disi_tablo_bazinda_birim():
    from app.auth import kapsam_disi
    from app.filters import po_filter, sutun_gorunum_kosullari
    assert kapsam_disi((("evrak_tipi", ("PO001",)),)) == ("cari",)
    assert kapsam_disi((("talep_eden", ("Ali",)), ("odeme_kosulu", ("30",)))) == ("cari",)
    assert kapsam_disi((("eski alan!", ("x",)),)) == ("teklif", "talep", "cari")
    k = sutun_gorunum_kosullari((("evrak_tipi", ("PO001",)),))
    assert k["quotes"] == "(1)" and k["requisitions"] == "(1)" and k["ledger_balances"] == "(0)"
    assert "order_type" in k["purchase_orders"]
    k = sutun_gorunum_kosullari((("evrak_tipi", ("PO001",)), ("talep_eden", ("Ali",))))
    assert k["quotes"] == "(1)" and "x.requestor" in k["requisitions"] and "order_type" not in k["requisitions"]
    # po_filter teklif/talep takma adı: aynı kural (gölge görünümle tek kaynak); bilinmeyen takma ad fail-closed
    assert po_filter(alias="q", izinli=None, sutun=(("evrak_tipi", ("PO001",)),), alanlar=()) == (" AND (1)", [])
    sql, prm = po_filter(alias="r", izinli=None, sutun=(("talep_eden", ("Ali",)),), alanlar=())
    assert "r.requestor" in sql and prm == ["Ali"]
    assert po_filter(alias="z", izinli=None, sutun=(("evrak_tipi", ("PO001",)),), alanlar=()) == (" AND 0", [])
