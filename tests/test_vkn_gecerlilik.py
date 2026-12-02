"""KPI denetimi H1–H3 (2026-10-04) — yüzey: içe aktarma motoru. Tüm veri UYDURMA.

H1: yer tutucu / sağlaması tutmayan vergi no tedarikçi KİMLİĞİ sayılmaz (`kimlik.vkn_gecerli_mi`, tek kaynak); böyle
    satırda tedarikçi cari kod → ad ile ayrılır. Geçerli VKN eşleşmesi (aynı VKN farklı ad = tek tedarikçi) bozulmaz.
    Sayaç: kalite `gecersiz_vkn` (satır sayısı, önizlemede de).
H2: "Tedarikçi" (cari kod) + "Tedarikçi Adı" başlıklı dökümde "Tedarikçi" tedarikçi KODUNA önerilir; yalnız
    "Tedarikçi" varsa ad kalır.
H3: bütün sütunlarıyla aynı satır UYARI olarak sayılır (kalite `tam_mukerrer` + yanıtta satır/tutar), silinmez.
"""
import io
import json
import sqlite3

import openpyxl
import pytest

from app.services.importer import suggest_mapping_detay
from app.services.kimlik import kimlik_vkn, vkn_gecerli_mi

# Sağlaması tutan UYDURMA vergi no'lar
V1, V2, V3 = "1000000000", "2000000002", "3000000003"
T1 = "10000000146"            # TCKN sağlaması tutar


def _xlsx(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _yukle(c, headers, rows, mapping, data_type, dry_run=False):
    r = c.post("/api/import/apply", files={"file": ("uyd.xlsx", _xlsx(headers, rows), "application/octet-stream")},
               data={"mapping_json": json.dumps(mapping), "data_type": data_type, "mode": "merge",
                     "dry_run": "true" if dry_run else "false"})
    assert r.status_code == 200, r.text[:500]
    j = r.json()
    assert j["errors"] == [], j["errors"]
    return j


def _q(db_path, sql, prm=()):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(sql, prm).fetchall()
    finally:
        c.close()


# ─── Yardımcı: tek kural ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("v", ["1111111111", "11111111111", "111111111", "2222222222", "22222222222", "0000000000",
                               "00000000000", "3333333333", "1234567891", "10000000147", "12345", "123456789012",
                               "12A4567890", "", "   ", None, "1000000001"])
def test_h1_yer_tutucu_ve_saglamasiz_kimlik_degil(v):
    assert vkn_gecerli_mi(v) is False
    assert kimlik_vkn(v) is None


@pytest.mark.parametrize("v", [V1, V2, V3, T1, " 2000000002 ", "123456789", 123456789.0, 2000000002])
def test_h1_gecerli_vkn_tckn(v):
    # "123456789": Excel'in düşürdüğü baştaki sıfır → "0123456789" (VKN sağlaması tutar)
    assert vkn_gecerli_mi(v) is True
    assert kimlik_vkn(v) is not None


# ─── Sipariş ─────────────────────────────────────────────────────────────────────

SH = ["Firma", "Sipariş No", "Tedarikçi", "Tedarikçi Adı", "VKN/TCKN", "Malzeme", "Tutar", "Para Birimi", "Onay"]
SM = {"company_code": 0, "order_no": 1, "supplier_code": 2, "supplier_name": 3, "supplier_vkn": 4, "product_name": 5,
      "amount_excl_tax": 6, "currency": 7, "approval_date": 8}
SM_KODSUZ = {k: v for k, v in SM.items() if k != "supplier_code"}


def _sip(no, kod, ad, vkn, tutar=100):
    return ["UF1", no, kod, ad, vkn, "Uyd Ürün", tutar, "TRY", "2025-03-10"]


def _tedarikciler(db_path):
    return _q(db_path, "SELECT s.name, s.supplier_code, s.vkn, COUNT(po.id) FROM suppliers s "
                       "LEFT JOIN purchase_orders po ON po.supplier_id = s.id GROUP BY s.id ORDER BY s.name")


def test_h1_yer_tutucu_vkn_cari_kodla_ayrilir(admin_client, db_path):
    rows = [_sip("S-1", "C01-1", "Uyd Peşin", "1111111111"),
            _sip("S-2", "C01-2", "Uyd Alfa", "1111111111"),
            _sip("S-3", "C01-3", "Uyd Beta", "11111111111"),
            _sip("S-4", "C01-2", "Uyd Alfa Ltd (yeni yazım)", "1111111111"),   # aynı cari kod → aynı tedarikçi
            _sip("S-5", "C01-4", "Uyd Gama", "1234567891")]                    # sağlama tutmuyor
    j = _yukle(admin_client, SH, rows, SM, "orders")
    t = _tedarikciler(db_path)
    assert [(a, k, n) for a, k, _, n in t] == [("Uyd Alfa", "C01-2", 2), ("Uyd Beta", "C01-3", 1),
                                               ("Uyd Gama", "C01-4", 1), ("Uyd Peşin", "C01-1", 1)]
    assert all(v is None for _, _, v, _ in t)          # geçersiz vergi no tedarikçinin (tekil) vkn alanına yazılmaz
    assert j["quality"]["gecersiz_vkn"]["fields"] == {"supplier_vkn": 5}


def test_h1_cari_kod_yoksa_adla_ayrilir(admin_client, db_path):
    rows = [_sip("S-1", None, "Uyd Peşin", "1111111111"), _sip("S-2", None, "Uyd Alfa", "1111111111"),
            _sip("S-3", None, "Uyd Alfa", "2222222222")]
    _yukle(admin_client, SH, rows, SM_KODSUZ, "orders")
    assert [(a, n) for a, _, _, n in _tedarikciler(db_path)] == [("Uyd Alfa", 2), ("Uyd Peşin", 1)]


def test_h1_gecerli_vkn_eslesmesi_bozulmaz(admin_client, db_path):
    rows = [_sip("S-1", "C01-1", "Uyd Delta", V1), _sip("S-2", "C02-9", "Uyd Delta A.Ş. (başka yazım)", V1),
            _sip("S-3", "C01-5", "Uyd Delta", V2)]       # aynı ad, BAŞKA geçerli VKN = başka şirket
    j = _yukle(admin_client, SH, rows, SM, "orders")
    t = _tedarikciler(db_path)
    assert sorted((v, n) for _, _, v, n in t) == [(V1, 2), (V2, 1)]
    assert j["quality"]["gecersiz_vkn"]["fields"] == {}


def test_h1_mevcut_yer_tutucu_vknli_kayda_baglanmaz(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO suppliers(name, vkn) VALUES('Uyd Peşin', '1111111111')")
    c.commit()
    c.close()
    _yukle(admin_client, SH, [_sip("S-1", None, "Uyd Alfa", "1111111111"),
                              _sip("S-2", None, "Uyd Peşin", "1111111111")], SM_KODSUZ, "orders")
    assert [(a, v, n) for a, _, v, n in _tedarikciler(db_path)] == [("Uyd Alfa", None, 1),
                                                                    ("Uyd Peşin", "1111111111", 1)]


def test_h1_onizleme_sayaci_yazmaz(admin_client, db_path):
    j = _yukle(admin_client, SH, [_sip("S-1", "C01-1", "Uyd A", "1111111111"), _sip("S-2", "C01-2", "Uyd B", V1)],
               SM, "orders", dry_run=True)
    assert j["dry_run"] is True
    assert j["quality"]["gecersiz_vkn"]["fields"] == {"supplier_vkn": 1}
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers") == [(0,)]


# ─── Teklif ──────────────────────────────────────────────────────────────────────

QH = ["Dahili No", "Firma", "Tedarikçi Adı", "Malzeme", "Fiyat", "Tedarikçi VKN"]
QM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4, "supplier_vkn": 5}


def test_h1_teklif_yer_tutucu_vkn_adla_ayrilir_ham_deger_saklanir(admin_client, db_path):
    rows = [["D-1", "UF1", "Uyd Teklifçi A", "Uyd Ürün", 10, "11111111111"],
            ["D-1", "UF1", "Uyd Teklifçi B", "Uyd Ürün", 11, "11111111111"],
            ["D-2", "UF1", "Uyd Teklifçi C", "Uyd Ürün", 12, V3],
            ["D-2", "UF1", "Uyd Teklifçi C Ltd", "Uyd Ürün", 13, V3]]           # geçerli VKN → tek tedarikçi
    j = _yukle(admin_client, QH, rows, QM, "quotes")
    t = _q(db_path, "SELECT s.name, s.vkn, COUNT(q.id) FROM suppliers s JOIN quotes q ON q.supplier_id = s.id "
                    "GROUP BY s.id ORDER BY s.name")
    assert t == [("Uyd Teklifçi A", None, 1), ("Uyd Teklifçi B", None, 1), ("Uyd Teklifçi C", V3, 2)]
    ham = _q(db_path, "SELECT DISTINCT supplier_vkn FROM quotes ORDER BY 1")
    assert ham == [("11111111111",), (V3,)]          # ham değer teklif satırında kalır
    assert j["quality"]["gecersiz_vkn"]["fields"] == {"supplier_vkn": 2}


# ─── Cari (borç/alacak) ──────────────────────────────────────────────────────────

def test_h1_cari_yer_tutucu_vkn_adla_ayrilir(admin_client, db_path):
    h = ["Firma", "Cari Kod", "Cari Adı", "VKN", "Bakiye TL"]
    m = {"company_code": 0, "cari_code": 1, "supplier_name": 2, "supplier_vkn": 3, "balance_tl": 4}
    _yukle(admin_client, h, [["UF1", "C1", "Uyd Cari A", "2222222222", 5], ["UF1", "C2", "Uyd Cari B", "2222222222", 6]],
           m, "ledger")
    assert _q(db_path, "SELECT name, vkn FROM suppliers ORDER BY name") == [("Uyd Cari A", None), ("Uyd Cari B", None)]


# ─── H2: önerici ─────────────────────────────────────────────────────────────────

def test_h2_tedarikci_basligi_ad_sutunu_varken_cari_koda_onerilir():
    m, _ = suggest_mapping_detay(["Sipariş No", "Firma Kodu", "Tedarikçi", "Tedarikçi Adı", "VKN/TCKN"], "orders")
    assert (m["supplier_code"], m["supplier_name"], m["supplier_vkn"]) == (2, 3, 4)


def test_h2_tek_tedarikci_basligi_ad_kalir():
    m, _ = suggest_mapping_detay(["Sipariş No", "Firma Kodu", "Tedarikçi", "VKN"], "orders")
    assert (m["supplier_name"], m["supplier_code"]) == (2, None)


# ─── H3: tam mükerrer satır ──────────────────────────────────────────────────────

def test_h3_tam_mukerrer_uyari_silinmez(admin_client, db_path):
    rows = [_sip("S-1", "C01-1", "Uyd A", V1, 100), _sip("S-1", "C01-1", "Uyd A", V1, 100),
            _sip("S-1", "C01-1", "Uyd A", V1, 100), _sip("S-2", "C01-1", "Uyd A", V1, 40)]
    j = _yukle(admin_client, SH, rows, SM, "orders")
    assert j["quality"]["tam_mukerrer"]["fields"] == {"satir": 2}
    assert j["tam_mukerrer"] == {"satir": 2, "tutar": {"TRY": 200.0}}
    assert _q(db_path, "SELECT COUNT(*) FROM order_items") == [(4,)]    # silinmedi
    j2 = _yukle(admin_client, SH, rows[2:], SM, "orders", dry_run=True)
    assert j2["tam_mukerrer"] == {"satir": 0, "tutar": {}}


# ─── KAPI devamı (2026-10-04): kalan VKN kullanımları tek yardımcıdan · çatışma gürültüsü · yetim temizliği ─────────

def _sipf(firma, no, kod, ad, vkn, tutar=100):
    return [firma, no, kod, ad, vkn, "Uyd Ürün", tutar, "TRY", "2025-03-10"]


def test_catisma_cok_firmali_ayni_gecerli_vkn_farkli_cari_kod_normal(admin_client, db_path):
    # Canias: her firmada ayrı cari kod — aynı geçerli VKN'nin firmalar arası farklı kodu çatışma DEĞİL
    rows = [_sipf("UF1", "S-1", "C01-1", "Uyd Delta", V1), _sipf("UF2", "S-2", "C02-7", "Uyd Delta", V1),
            _sipf("UF3", "S-3", "C03-4", "Uyd Delta", V1), _sipf("UF2", "S-4", "C02-7", "Uyd Delta", V1)]
    j = _yukle(admin_client, SH, rows, SM, "orders")
    assert j["tedarikci_catisma"] == 0
    assert [(v, n) for _, _, v, n in _tedarikciler(db_path)] == [(V1, 4)]
    # sonraki yükleme: yeni firma, yeni kod, aynı geçerli VKN → yine çatışma değil
    j2 = _yukle(admin_client, SH, [_sipf("UF4", "S-5", "C04-1", "Uyd Delta", V1)], SM, "orders")
    assert j2["tedarikci_catisma"] == 0


def test_catisma_ayni_firmada_ayni_vkn_iki_cari_kod(admin_client, db_path):
    rows = [_sipf("UF1", "S-1", "C01-1", "Uyd Delta", V1), _sipf("UF1", "S-2", "C01-2", "Uyd Delta", V1),
            _sipf("UF1", "S-3", "C01-2", "Uyd Delta", V1)]
    j = _yukle(admin_client, SH, rows, SM, "orders")
    assert j["tedarikci_catisma"] == 1


def test_catisma_ayni_cari_kod_farkli_gecerli_vkn(admin_client, db_path):
    rows = [_sipf("UF1", "S-1", "C01-1", "Uyd Delta", V1), _sipf("UF1", "S-2", "C01-1", "Uyd Epsilon", V2)]
    j = _yukle(admin_client, SH, rows, SM, "orders")
    assert j["tedarikci_catisma"] == 1
    assert sorted((v, n) for _, _, v, n in _tedarikciler(db_path)) == [(V1, 1), (V2, 1)]   # birleşmez


def _ekle_ted(db_path, ad, vkn):
    c = sqlite3.connect(db_path)
    try:
        sid = c.execute("INSERT INTO suppliers(name, vkn) VALUES(?, ?)", (ad, vkn)).lastrowid
        c.commit()
        return sid
    finally:
        c.close()


def test_tedarikci_teklif_kimligi_yer_tutucu_vkn_ile_eslesti_demez(admin_client, db_path):
    s_yer = _ekle_ted(db_path, "Uyd Peşin", "1111111111")         # eski yüklemeden kalmış yer tutucu VKN'li kayıt
    s_gec = _ekle_ted(db_path, "Uyd Geçerli", V1)
    _yukle(admin_client, QH, [["D-1", "UF1", "Uyd Peşin", "Uyd Ürün", 10, None],
                              ["D-1", "UF1", "Uyd Geçerli", "Uyd Ürün", 11, V1]], QM, "quotes")
    a = admin_client.get(f"/api/suppliers/{s_yer}/teklifler").json()
    assert a["kimlik"]["vkn_var"] is False and a["kimlik"]["eslesme"] == "ad"
    assert a["data"] and {r["kimlik"] for r in a["data"]} == {"ad"}
    b = admin_client.get(f"/api/suppliers/{s_gec}/teklifler").json()
    assert b["kimlik"]["vkn_var"] is True and {r["kimlik"] for r in b["data"]} == {"vkn"}


def test_birlestirme_onerisi_yer_tutucu_vkn_kimlik_degil(admin_client, db_path):
    from app.services import birlestir as B
    from app.services import veri_duzeltme as D
    a = _ekle_ted(db_path, "Uyd Zeta", "1111111111")
    b = _ekle_ted(db_path, "Uyd Zeta", V1)
    c1 = _ekle_ted(db_path, "Uyd Bambaşka Lojistik", "2222222222")
    c = sqlite3.connect(db_path)
    try:
        k = next(x for x in B.tedarikci_kumeleri(c) if {u["id"] for u in x["uyeler"]} == {a, b})
        assert k["atla"] is None and k["kalan"]["id"] == b            # yer tutucu "farklı dolu VKN" engeli değil
        assert B.kullanici_kumesi(c, "tedarikci", b, [a])["atla"] is None
        # benzer ad kümesi: yer tutucu VKN ayrı düğüm açmaz; ortak yer tutucu VKN "aynı tedarikçi" yapmaz
        kum = D.kumele({a: "Uyd Zeta", b: "Uyd Zeta", c1: "Uyd Bambaşka Lojistik"}, True,
                       vkn={a: "1111111111", b: V1, c1: "1111111111"})
        assert sorted(sorted(x) for x in kum) == [sorted([a, b])]
    finally:
        c.close()


def test_birlestirme_yer_tutucu_vkn_kalana_doldurulmaz_gecerli_yer_tutucunun_yerine_gecer(admin_client, db_path):
    from app.services import birlestir as B
    a = _ekle_ted(db_path, "Uyd Teta", None)
    b = _ekle_ted(db_path, "Uyd Teta", "1111111111")
    c = sqlite3.connect(db_path)
    try:
        B.kume_birlestir(c, "tedarikci", a, [b])
        assert c.execute("SELECT vkn FROM suppliers WHERE id=?", (a,)).fetchone()[0] is None
        d = c.execute("INSERT INTO suppliers(name, vkn) VALUES('Uyd Iota', '2222222222')").lastrowid
        e = c.execute("INSERT INTO suppliers(name, vkn) VALUES('Uyd Iota', ?)", (V2,)).lastrowid
        B.kume_birlestir(c, "tedarikci", d, [e])
        assert c.execute("SELECT vkn FROM suppliers WHERE id=?", (d,)).fetchone()[0] == V2
    finally:
        c.close()


def test_yetim_tedarikci_temizligi_yeniden_yukleme_sonrasi(admin_client, db_path):
    # yeniden yükleme sonrası hiç siparişi/teklifi/carisi kalmayan tedarikçi: içe aktarma silmez, yetim temizliği siler
    _yukle(admin_client, SH, [_sip("S-1", "C01-1", "Uyd Kappa", V1)], SM, "orders")
    yetim = _ekle_ted(db_path, "Uyd Peşin", "1111111111")
    s = admin_client.post("/api/settings/veri/sayim", json={"islem": "yetim"})
    assert s.status_code == 200, s.text
    sj = s.json()
    assert {r["tablo"]: r["satir"] for r in sj["tablolar"]}.get("suppliers") == 1
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers")[0][0] == 2          # sayım yazmaz
    u = admin_client.post("/api/settings/veri/uygula", json={"islem": "yetim", "onay": sj["onay_metni"],
                                                            "beklenen_toplam": sj["toplam"],
                                                            "beklenen_geri_donen": sj["toplam_geri_donen"]})
    assert u.status_code == 200, u.text
    assert _q(db_path, "SELECT id FROM suppliers WHERE id=?", (yetim,)) == []
    assert _q(db_path, "SELECT name FROM suppliers") == [("Uyd Kappa",)]


def test_bilinen_sahte_numaralar_kimlik_degil():
    from app.services.kimlik import vkn_gecerli_mi
    for v in ("11111111110", "1234567890", "12345678901"):
        assert vkn_gecerli_mi(v) is False, v
