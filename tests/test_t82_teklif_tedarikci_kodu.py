"""Tur 82: tedarikçi (cari) kodu FİRMA KAPSAMLI kimliktir — `tedarikci_firma_kodlari` (firma, kod anahtarı) → tedarikçi.
Kimlik sırası: geçerli VKN → firma + kod → ad. Eşlemeyi YALNIZ sipariş ve cari hattı yazar; teklif hattı kodu yalnız
okur (karar: ADAY cari — teklif verip kazanamamış, cari hesabı açılmamış tedarikçinin kodu boş ya da gerçek cari koduyla
aynı anlamda değil). `suppliers.supplier_code` gösterimdir. Tüm veri UYDURMA."""
import io
import json
import sqlite3

import openpyxl
import pytest

from app.services import importer


def _xlsx(headers, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _yukle(c, headers, rows, mapping, data_type, *, mode="merge"):
    r = c.post("/api/import/apply", files={"file": ("uyd.xlsx", _xlsx(headers, rows), "application/octet-stream")},
               data={"mapping_json": json.dumps(mapping), "data_type": data_type, "mode": mode,
                     "replace_onay": str(mode == "replace").lower(), "dry_run": "false"})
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


OH = ["Sipariş No", "Firma", "Tedarikçi Adı", "Tedarikçi Kodu", "Malzeme", "Miktar", "Birim Fiyat", "Para",
      "Sipariş Tarihi", "Onay Tarihi", "Dahili No"]
OM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "supplier_code": 3, "product_name": 4, "quantity": 5,
      "unit_price": 6, "currency": 7, "order_date": 8, "approval_date": 9, "internal_req_no": 10}
QH = ["Talep No", "Firma", "Tedarikçi Adı", "Tedarikçi Kodu", "Malzeme", "Fiyat", "Para", "Miktar", "Teklif Tarihi"]
QM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "supplier_code": 3, "product_name": 4, "price": 5,
      "currency": 6, "quantity": 7, "quote_date": 8}
QM_KODSUZ = {k: v for k, v in QM.items() if k != "supplier_code"}
LH = ["Firma", "Cari Kod", "Cari Adı", "Bakiye"]
LM = {"company_code": 0, "cari_code": 1, "supplier_name": 2, "balance": 3}


def _siparis(c, ad="Uyd ABC Ltd", kod="K1", fiyat=105.0, talep="T82"):
    return _yukle(c, OH, [["S-1", "Z01", ad, kod, "Uyd Vida M8", 1, fiyat, "TRY", "2025-02-01", "2025-02-01", talep]],
                  OM, "orders")


def _sid(db_path, ad):
    r = _q(db_path, "SELECT id FROM suppliers WHERE name=?", (ad,))
    assert len(r) == 1, r
    return r[0][0]


def _kodlar(db_path):
    """(firma kodu, kod anahtarı, tedarikçi adı) — firma kapsamlı eşleme."""
    return sorted(_q(db_path, "SELECT c.code, t.kod_anahtari, s.name FROM tedarikci_firma_kodlari t "
                              "JOIN companies c ON c.id = t.company_id JOIN suppliers s ON s.id = t.supplier_id"))


def _vknler(n):
    from app.services.kimlik import vkn_gecerli_mi
    out, i = [], 1000000001
    while len(out) < n:
        if vkn_gecerli_mi(str(i)):
            out.append(str(i))
        i += 7919
    return out


def test_alan_tanimi_ve_baslik_tanima():
    assert importer.DATA_TYPES["quotes"]["fields"]["supplier_code"]["label"] == "Tedarikçi Kodu"
    assert "supplier_code" in importer.ANAHTAR_ALANLARI["quotes"]       # VKN gibi tedarikçi kimliğine girer
    assert importer.suggest_mapping(QH, "quotes")["supplier_code"] == 3


def test_a_teklif_kodla_siparis_tedarikcisine_baglanir(admin_client, db_path):
    _siparis(admin_client)
    s1 = _sid(db_path, "Uyd ABC Ltd")
    _yukle(admin_client, QH, [["T82", "Z01", "UYD ABC LTD. ŞTİ.", "K1", "Uyd Vida M8", 100.0, "TRY", 1, "2025-01-10"]],
           QM, "quotes")
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers")[0][0] == 1
    assert {r[0] for r in _q(db_path, "SELECT supplier_id FROM quotes")} == {s1}


def test_b_ayni_ad_farkli_kod_ada_baglanir_kod_ezilmez(admin_client, db_path):
    """Mevcut davranış (belgelenir, değiştirilmez): kod (K2) kayıtta yoksa kimlik sırası ada düşer; aynı adlı kayıt
    VKN çelişkisi taşımıyorsa teklif ONA bağlanır (yeni tedarikçi açılmaz). Kayıttaki dolu kod (K1) ezilmez; farklı
    firma kodu sayılmadığı için (Canias: firma başına ayrı cari kod) çatışma da sayılmaz."""
    _siparis(admin_client, ad="Uyd Ayni Ad", kod="K1")
    s1 = _sid(db_path, "Uyd Ayni Ad")
    j = _yukle(admin_client, QH, [["T82", "Z01", "Uyd Ayni Ad", "K2", "Uyd Vida M8", 100.0, "TRY", 1, "2025-01-10"]],
               QM, "quotes")
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers")[0][0] == 1
    assert {r[0] for r in _q(db_path, "SELECT supplier_id FROM quotes")} == {s1}
    assert _q(db_path, "SELECT supplier_code FROM suppliers WHERE id=?", (s1,))[0][0] == "K1"
    assert j["tedarikci_catisma"] == 0


def test_c_kodsuz_teklif_eski_davranis(admin_client, db_path):
    _siparis(admin_client)
    s1 = _sid(db_path, "Uyd ABC Ltd")
    _yukle(admin_client, QH, [["T82", "Z01", "UYD ABC LTD. ŞTİ.", "K1", "Uyd Vida M8", 100.0, "TRY", 1, "2025-01-10"],
                              ["T82", "Z01", "uyd abc ltd", "K1", "Uyd Vida M8", 101.0, "TRY", 1, "2025-01-10"]],
           QM_KODSUZ, "quotes")
    yeni = _q(db_path, "SELECT id, supplier_code FROM suppliers WHERE id<>?", (s1,))
    assert len(yeni) == 1 and yeni[0][1] is None                        # farklı yazım: ayrı, kodsuz tedarikçi
    assert sorted(r[0] for r in _q(db_path, "SELECT supplier_id FROM quotes")) == sorted([s1, yeni[0][0]])


def test_c2_teklif_kodu_tedarikciye_yazilmaz(admin_client, db_path):
    """Aday cari kuralı: teklif hattı supplier_code DOLDURMAZ, eşleme YAZMAZ (cari kodu sipariş/cari hattından gelir)."""
    _siparis(admin_client, ad="Uyd Kodsuz", kod=None)
    s1 = _sid(db_path, "Uyd Kodsuz")
    j = _yukle(admin_client, QH, [["T82", "Z01", "Uyd Kodsuz", "K9", "Uyd Vida M8", 100.0, "TRY", 1, "2025-01-10"]],
               QM, "quotes")
    assert _q(db_path, "SELECT supplier_code FROM suppliers WHERE id=?", (s1,))[0][0] is None
    assert j["tedarikci_doldurulan"] == 0
    assert _kodlar(db_path) == []


def test_d_kazanan_kimlikle_bulunur_fazla_odenen_sifir(admin_client, db_path):
    from app.services.analytics import icgoru as I
    # sipariş fiyatı teklifle %1 içinde (fazla ödenen hesaplanabilsin); kodsuz bağda kazanan "price" yoluyla bulunurdu —
    # kimlik eşleşmesi ("supplier") yalnız kod bağıyla gelir
    _siparis(admin_client, fiyat=100.5)
    s1 = _sid(db_path, "Uyd ABC Ltd")
    _yukle(admin_client, QH, [["T82", "Z01", "UYD ABC LTD. ŞTİ.", "K1", "Uyd Vida M8", 100.0, "TRY", 1, "2025-01-10"],
                              ["T82", "Z01", "Uyd Rakip AŞ", "K5", "Uyd Vida M8", 120.0, "TRY", 1, "2025-01-10"]],
           QM, "quotes")
    I.onbellek_temizle()
    r = admin_client.get("/api/quotes/comparisons", params={"page_size": 500})
    assert r.status_code == 200, r.text
    g = next(g for g in r.json()["data"] if g["internal_req_no"] == "T82")
    assert g["link_status"] == "linked"
    assert g["winner"]["match"] == "supplier"           # kimlik — ad benzerliği değil
    assert g["winner"]["supplier_id"] == s1
    assert g["overpaid_status"] == "computed"
    assert g["overpaid"] == 0


def test_e_ledger_cari_kod_ayni_tedarikci(admin_client, db_path):
    _siparis(admin_client)
    s1 = _sid(db_path, "Uyd ABC Ltd")
    _yukle(admin_client, LH, [["Z01", "K1", "UYD ABC LTD. ŞTİ.", 500.0]], LM, "ledger")
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers")[0][0] == 1
    assert {r[0] for r in _q(db_path, "SELECT supplier_id FROM ledger_balances")} == {s1}


def test_e2_ledger_kodsuz_tedarikciye_cari_kod_dolar(admin_client, db_path):
    _siparis(admin_client, ad="Uyd Kodsuz", kod=None)
    s1 = _sid(db_path, "Uyd Kodsuz")
    _yukle(admin_client, LH, [["Z01", "C77", "Uyd Kodsuz", 500.0]], LM, "ledger")
    assert _q(db_path, "SELECT supplier_code FROM suppliers WHERE id=?", (s1,))[0][0] == "C77"


def test_f_kodsuz_eski_yukleme_kodla_yeniden_yuklenince_grup_bolunmez(admin_client, db_path):
    """Kodsuz yüklemede ayrı tedarikçiye (ad) yazılan teklif grubu, aynı dosya kodla yeniden yüklenince kod kaydına
    taşınır; eski ad kaydındaki satırlar kalmaz (VKN emsali `_eski_teklif_kimlikleri`) — teklif iki kez sayılmaz."""
    _siparis(admin_client)
    s1 = _sid(db_path, "Uyd ABC Ltd")
    satir = [["T82", "Z01", "UYD ABC LTD. ŞTİ.", "K1", "Uyd Vida M8", 100.0, "TRY", 1, "2025-01-10"]]
    _yukle(admin_client, QH, satir, QM_KODSUZ, "quotes")
    assert _q(db_path, "SELECT COUNT(*) FROM quotes WHERE supplier_id<>?", (s1,))[0][0] == 1
    _yukle(admin_client, QH, satir, QM, "quotes")
    assert _q(db_path, "SELECT supplier_id, price FROM quotes") == [(s1, 100.0)]


# ─── Firma kapsamı (Canias: aynı kod başka firmada başka şirket) ─────────────────────────────────────────────────────

def test_g_siparis_kodu_firma_kapsamli(admin_client, db_path):
    _siparis(admin_client, ad="Uyd Alfa", kod="100")
    j = _yukle(admin_client, OH, [["S-2", "Z02", "Uyd Beta", "100", "Uyd Vida M8", 1, 9.0, "TRY", "2025-02-01",
                                   "2025-02-01", "T9"]], OM, "orders")
    alfa, beta = _sid(db_path, "Uyd Alfa"), _sid(db_path, "Uyd Beta")
    assert alfa != beta and j["tedarikci_catisma"] == 0
    assert _q(db_path, "SELECT supplier_id FROM purchase_orders WHERE order_no='S-2'") == [(beta,)]
    assert _kodlar(db_path) == [("Z01", "100", "Uyd Alfa"), ("Z02", "100", "Uyd Beta")]
    # aynı firmada kod hâlâ bağlar (ad yazımı farklı olsa da)
    _yukle(admin_client, OH, [["S-3", "Z01", "UYD ALFA BAMBASKA YAZIM", "100", "Uyd Vida M8", 1, 9.0, "TRY",
                               "2025-02-01", "2025-02-01", "T9"]], OM, "orders")
    assert _q(db_path, "SELECT supplier_id FROM purchase_orders WHERE order_no='S-3'") == [(alfa,)]
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers")[0][0] == 2


def test_h_teklif_kodu_firma_kapsamli(admin_client, db_path):
    _siparis(admin_client, ad="Uyd Alfa", kod="100")
    _yukle(admin_client, QH, [["T9", "Z02", "Uyd Beta", "100", "Uyd Vida M8", 50.0, "TRY", 1, "2025-01-10"]],
           QM, "quotes")
    beta = _sid(db_path, "Uyd Beta")
    assert _q(db_path, "SELECT supplier_id FROM quotes") == [(beta,)]
    assert _q(db_path, "SELECT supplier_code FROM suppliers WHERE id=?", (beta,))[0][0] is None
    assert _kodlar(db_path) == [("Z01", "100", "Uyd Alfa")]


def test_i_cari_kodu_firma_kapsamli(admin_client, db_path):
    j = _yukle(admin_client, LH, [["Z01", "100", "Uyd Alfa", 500.0], ["Z02", "100", "Uyd Beta", 700.0]], LM, "ledger")
    alfa, beta = _sid(db_path, "Uyd Alfa"), _sid(db_path, "Uyd Beta")
    assert sorted(_q(db_path, "SELECT supplier_id, balance FROM ledger_balances")) == sorted([(alfa, 500.0),
                                                                                             (beta, 700.0)])
    assert j["tedarikci_catisma"] == 0
    assert _kodlar(db_path) == [("Z01", "100", "Uyd Alfa"), ("Z02", "100", "Uyd Beta")]


def test_j_cari_tl_usd_iki_kod_catisma_degil(admin_client, db_path):
    """Aynı firmada aynı tedarikçinin TL ve USD cari hesabı: iki kod, tek tedarikçi, çatışma yok; ikinci kod da bağlar."""
    j = _yukle(admin_client, LH, [["Z01", "C1", "Uyd Alfa", 500.0], ["Z01", "C2", "Uyd Alfa", 70.0]], LM, "ledger")
    alfa = _sid(db_path, "Uyd Alfa")
    assert j["tedarikci_catisma"] == 0
    assert _kodlar(db_path) == [("Z01", "C1", "Uyd Alfa"), ("Z01", "C2", "Uyd Alfa")]
    _yukle(admin_client, LH, [["Z01", "C2", "UYD ALFA BAMBASKA YAZIM", 90.0]], LM, "ledger")
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers")[0][0] == 1
    assert {r[0] for r in _q(db_path, "SELECT supplier_id FROM ledger_balances")} == {alfa}


# ─── Aday cari: teklif hattı kodu YALNIZ okur ──────────────────────────────────────────────────────────────────────

def test_k_aday_cari_kodu_yazilmaz_adla_baglanir(admin_client, db_path):
    _siparis(admin_client, ad="Uyd Alfa", kod="K1")
    alfa = _sid(db_path, "Uyd Alfa")
    j = _yukle(admin_client, QH, [["T82", "Z01", "Uyd Aday", "A77", "Uyd Vida M8", 100.0, "TRY", 1, "2025-01-10"],
                                  ["T82", "Z01", "Uyd Alfa", "A99", "Uyd Vida M8", 101.0, "TRY", 1, "2025-01-10"]],
               QM, "quotes")
    aday = _sid(db_path, "Uyd Aday")
    assert _q(db_path, "SELECT supplier_code FROM suppliers WHERE id=?", (aday,))[0][0] is None
    assert _q(db_path, "SELECT supplier_code FROM suppliers WHERE id=?", (alfa,))[0][0] == "K1"
    assert sorted(_q(db_path, "SELECT supplier_id, price FROM quotes")) == sorted([(aday, 100.0), (alfa, 101.0)])
    assert _kodlar(db_path) == [("Z01", "K1", "Uyd Alfa")]
    assert j["tedarikci_catisma"] == 0 and j["tedarikci_doldurulan"] == 0


def test_l_aday_sonra_siparis_alir_ayni_kayit_gercek_kod(admin_client, db_path):
    _yukle(admin_client, QH, [["T82", "Z01", "Uyd Aday", "A77", "Uyd Vida M8", 100.0, "TRY", 1, "2025-01-10"]],
           QM, "quotes")
    aday = _sid(db_path, "Uyd Aday")
    _siparis(admin_client, ad="Uyd Aday", kod="500")
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers")[0][0] == 1
    assert _q(db_path, "SELECT supplier_id FROM purchase_orders") == [(aday,)]
    assert _q(db_path, "SELECT supplier_code FROM suppliers WHERE id=?", (aday,))[0][0] == "500"
    assert _kodlar(db_path) == [("Z01", "500", "Uyd Aday")]
    # artık gerçek kod eşlemede: farklı yazımlı teklif de koduyla aynı kayda
    _yukle(admin_client, QH, [["T83", "Z01", "UYD ADAY BAMBASKA YAZIM", "500", "Uyd Vida M8", 99.0, "TRY", 1,
                               "2025-03-10"]], QM, "quotes")
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers")[0][0] == 1
    assert {r[0] for r in _q(db_path, "SELECT supplier_id FROM quotes")} == {aday}


def test_m_aday_kodu_baska_carinin_kodu_vkn_kazanir(admin_client, db_path):
    v1, v2 = _vknler(2)
    _yukle(admin_client, OH + ["VKN"], [["S-1", "Z01", "Uyd Gercek", "300", "Uyd Vida M8", 1, 9.0, "TRY",
                                         "2025-02-01", "2025-02-01", "T9", v1]], dict(OM, supplier_vkn=11), "orders")
    gercek = _sid(db_path, "Uyd Gercek")
    j = _yukle(admin_client, QH + ["VKN"], [["T9", "Z01", "Uyd Aday", "300", "Uyd Vida M8", 50.0, "TRY", 1,
                                             "2025-01-10", v2]], dict(QM, supplier_vkn=9), "quotes")
    aday = _q(db_path, "SELECT id, vkn, supplier_code FROM suppliers WHERE id<>?", (gercek,))
    assert len(aday) == 1 and aday[0][1:] == (v2, None)
    assert _q(db_path, "SELECT supplier_id FROM quotes") == [(aday[0][0],)]
    assert j["tedarikci_catisma"] == 1                      # kod eşleşmesi VKN'yle çelişti: kullanılmadı, sayıldı
    assert _kodlar(db_path) == [("Z01", "300", "Uyd Gercek")]
    assert _q(db_path, "SELECT vkn FROM suppliers WHERE id=?", (gercek,)) == [(v1,)]


def test_n_teklif_yeniden_yuklenince_eslesme_degismez(admin_client, db_path):
    _siparis(admin_client, ad="Uyd Alfa", kod="K1")
    satir = [["T82", "Z01", "UYD ALFA BAMBASKA YAZIM", "K1", "Uyd Vida M8", 100.0, "TRY", 1, "2025-01-10"],
             ["T82", "Z01", "Uyd Aday", "A1", "Uyd Vida M8", 120.0, "TRY", 1, "2025-01-10"]]
    _yukle(admin_client, QH, satir, QM, "quotes")

    def durum():
        return (_kodlar(db_path), _q(db_path, "SELECT id, name, supplier_code, vkn FROM suppliers ORDER BY id"),
                sorted(_q(db_path, "SELECT supplier_id, price FROM quotes")))
    once = durum()
    j = _yukle(admin_client, QH, satir, QM, "quotes")
    assert durum() == once
    assert once[0] == [("Z01", "K1", "Uyd Alfa")]
    assert j["quotes_unchanged"] == 2


# ─── Ön tarama: grup anahtarı satır yazımıyla aynı bölünür ─────────────────────────────────────────────────────────

def test_o_on_tarama_ayni_ad_farkli_kod_satir_yazimiyla_ayni_grup(admin_client, db_path):
    """Aynı dosyada aynı firmada aynı ad farklı (eşlemesiz) kodla: teklif hattı yeni tedarikçiyi koda göre açmaz →
    tek tedarikçi, ön taramada TEK grup. Farklı yazım aynı eşlemesiz kodla: iki tedarikçi, iki grup. Eşlemedeki kod +
    aynı ad farklı kod: mevcut tedarikçide tek grup. Ön taramanın bölüşü satır yazımının bölüşüyle BİREBİR."""
    _siparis(admin_client, ad="Uyd Delta", kod="D1", talep="T99")
    satir = [["T82", "Z01", "Uyd Gama", "G1", "Uyd Vida M8", 10.0, "TRY", 1, "2025-01-10"],
             ["T82", "Z01", "Uyd Gama", "G2", "Uyd Vida M8", 11.0, "TRY", 1, "2025-01-10"],
             ["T82", "Z01", "Uyd Gamma Baska", "G1", "Uyd Vida M8", 12.0, "TRY", 1, "2025-01-10"],
             ["T82", "Z01", "UYD DELTA BAMBASKA", "D1", "Uyd Vida M8", 13.0, "TRY", 1, "2025-01-10"],
             ["T82", "Z01", "Uyd Delta", "D9", "Uyd Vida M8", 14.0, "TRY", 1, "2025-01-10"]]
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    try:
        ty = importer.TeklifYenileme(QM, satir, 0, importer.KimlikOnbellegi(c))
    finally:
        c.close()
    on = sorted(sorted(p for _rn, p, _c in g) for g in ty.dosya.values())
    j = _yukle(admin_client, QH, satir, QM, "quotes")
    yazim = {}
    for sid, p in _q(db_path, "SELECT supplier_id, price FROM quotes"):
        yazim.setdefault(sid, []).append(p)
    assert on == sorted(sorted(v) for v in yazim.values()) == [[10.0, 11.0], [12.0], [13.0, 14.0]]
    assert j["quotes_inserted"] == 5
    j = _yukle(admin_client, QH, satir, QM, "quotes")
    assert _q(db_path, "SELECT COUNT(*) FROM quotes")[0][0] == 5
    assert (j["quote_groups_replaced"], j["quotes_deleted"], j["quotes_unchanged"]) == (3, 5, 5)


# ─── Göç: geriye dönük doldurma (bir kez) ────────────────────────────────────────────────────────────────────────────

def test_p_goc_geriye_donuk_doldurma_bir_kez(admin_client, db_path):
    from app import database
    _siparis(admin_client, ad="Uyd Tekfirma", kod="T100")
    _yukle(admin_client, OH, [["S-2", "Z01", "Uyd Cokfirma", "C200", "Uyd Vida M8", 1, 9.0, "TRY", "2025-02-01",
                               "2025-02-01", "T9"],
                              ["S-3", "Z02", "Uyd Cokfirma", None, "Uyd Vida M8", 1, 9.0, "TRY", "2025-02-01",
                               "2025-02-01", "T9"]], OM, "orders")
    _yukle(admin_client, LH, [["Z02", "L300", "Uyd Carili", 500.0], ["Z01", "A77", "Uyd Adaycari", 1.0]], LM, "ledger")
    _yukle(admin_client, QH, [["T9", "Z02", "Uyd Teklifci", None, "Uyd Vida M8", 50.0, "TRY", 1, "2025-01-10"]],
           QM, "quotes")
    c = sqlite3.connect(db_path)
    try:                                 # Tur 82 öncesi veri: kod yalnız suppliers.supplier_code'da, eşleme tablosu yok
        c.execute("UPDATE suppliers SET supplier_code='Q400' WHERE name='Uyd Teklifci'")
        c.execute("DROP TABLE tedarikci_firma_kodlari")
        c.commit()
    finally:
        c.close()
    database.init_db()
    # D4a: kodun firması yalnız cari satırında kesin — eski sipariş/teklif kodu (supplier_code) tek ya da çok firmalı
    # fark etmez eşlemeye GİRMEZ (Tekfirma T100, Cokfirma C200, Teklifci Q400); yeni sipariş yüklemesiyle öğrenilir.
    # D4b: aday önekli cari kod (A77) göçte de yazılmaz. Göç satırının yükleme damgası yok.
    beklenen = [("Z02", "L300", "Uyd Carili")]
    assert _kodlar(db_path) == beklenen
    assert _q(db_path, "SELECT import_run_id FROM tedarikci_firma_kodlari") == [(None,)]
    database.init_db()                                   # ikinci koşu: aynı sonuç (doldurma yalnız tablo açılınca)
    assert _kodlar(db_path) == beklenen
    c = sqlite3.connect(db_path)
    try:                                 # tablo varken yeniden koşmaz: tek firmalı hâle gelen eski kod sonradan yazılmaz
        c.execute("DELETE FROM purchase_orders WHERE order_no='S-3'")
        c.commit()
        database.goc_t82_tedarikci_kodlari(c)
        c.commit()
    finally:
        c.close()
    assert _kodlar(db_path) == beklenen
    _yukle(admin_client, OH, [["S-4", "Z01", "Uyd Tekfirma", "T100", "Uyd Vida M8", 1, 9.0, "TRY", "2025-02-01",
                               "2025-02-01", "T9"]], OM, "orders")
    assert ("Z01", "T100", "Uyd Tekfirma") in _kodlar(db_path)      # eski kod yeni sipariş yüklemesiyle öğrenilir


# ─── Silme yolları: yetim eşleme kalmaz ───────────────────────────────────────────────────────────────────────────────

def _veri_uygula(c, kapsam):
    s = c.post("/api/settings/veri/sayim", json=kapsam)
    assert s.status_code == 200, s.text
    sj = s.json()
    r = c.post("/api/settings/veri/uygula", json=dict(kapsam, onay=sj["onay_metni"], beklenen_toplam=sj["toplam"],
                                                         beklenen_geri_donen=sj["toplam_geri_donen"]))
    assert r.status_code == 200, r.text
    return r.json()


def _yetim_esleme(db_path):
    return _q(db_path, "SELECT COUNT(*) FROM tedarikci_firma_kodlari t LEFT JOIN suppliers s ON s.id = t.supplier_id "
                       "LEFT JOIN companies c ON c.id = t.company_id WHERE s.id IS NULL OR c.id IS NULL")[0][0]


def test_q_silme_yolu_yetim_esleme_birakmaz(admin_client, db_path):
    from app.services import veri_yonetimi as vy
    _siparis(admin_client, ad="Uyd Alfa", kod="100")
    _yukle(admin_client, LH, [["Z02", "100", "Uyd Beta", 700.0], ["Z02", "200", "Uyd Alfa", 5.0]], LM, "ledger")
    assert _kodlar(db_path) == [("Z01", "100", "Uyd Alfa"), ("Z02", "100", "Uyd Beta"), ("Z02", "200", "Uyd Alfa")]
    z02 = _q(db_path, "SELECT id FROM companies WHERE code='Z02'")[0][0]
    t = {x["tablo"]: x["satir"] for x in _veri_uygula(admin_client, {"islem": "sil", "firmalar": [z02],
                                                                     "turler": list(vy.TURLER)})["tablolar"]}
    assert t.get("tedarikci_firma_kodlari") == 2
    assert _kodlar(db_path) == [("Z01", "100", "Uyd Alfa")] and _yetim_esleme(db_path) == 0
    assert _q(db_path, "PRAGMA foreign_key_check") == []
    _veri_uygula(admin_client, {"islem": "sifirla"})
    assert _q(db_path, "SELECT COUNT(*) FROM tedarikci_firma_kodlari")[0][0] == 0


def test_r_sema_siniflanir_bagimli(db_path):
    # Göçlü tam şema (yalnız SCHEMA'da kök tablolar henüz import_run_id taşımaz → firma/tedarikçi ortak sayılmaz).
    # D5a: eşleme import_run_id taşır ama kök DEĞİL (satır kimliği yok, veri türü değil) — bağımlı kalır.
    from app import database
    from app.services import veri_yonetimi as vy
    database.init_db()
    c = sqlite3.connect(db_path)
    try:
        s = vy.Sema(c)
        assert "import_run_id" in s.sutun["tedarikci_firma_kodlari"]
        assert "tedarikci_firma_kodlari" not in s.kok
        assert s.sinifi("tedarikci_firma_kodlari") == "bagimli"
    finally:
        c.close()


# ─── D5a: geri alınan yüklemenin eşlemesi kalmaz ──────────────────────────────────────────────────────────────────────

def _sip(no, firma, ad, kod, talep="T1"):
    return [no, firma, ad, kod, "Uyd Vida M8", 1, 10.0, "TRY", "2025-02-01", "2025-02-01", talep]


def test_s_geri_alinan_yuklemenin_eslemesi_silinir(admin_client, db_path):
    _yukle(admin_client, OH, [_sip("S1", "Z01", "Uyd Alfa", "C100")], OM, "orders")
    r1 = _q(db_path, "SELECT MAX(id) FROM import_runs")[0][0]
    _yukle(admin_client, OH, [_sip("S2", "Z01", "Uyd Alfa", "C900", talep="T9")], OM, "orders")   # yanlış eşleme
    r2 = _q(db_path, "SELECT MAX(id) FROM import_runs")[0][0]
    assert _q(db_path, "SELECT kod_anahtari, import_run_id FROM tedarikci_firma_kodlari ORDER BY kod_anahtari") ==         [("C100", r1), ("C900", r2)]
    j = _veri_uygula(admin_client, {"islem": "geri_al", "run_id": r2})
    assert {x["tablo"]: x["satir"] for x in j["tablolar"]}.get("tedarikci_firma_kodlari") == 1
    assert _kodlar(db_path) == [("Z01", "C100", "Uyd Alfa")]
    _yukle(admin_client, OH, [_sip("S3", "Z01", "Uyd Beta", "C900", talep="T8")], OM, "orders")
    assert _q(db_path, "SELECT s.name FROM purchase_orders p JOIN suppliers s ON s.id = p.supplier_id "
                       "WHERE p.order_no='S3'") == [("Uyd Beta",)]
    assert _kodlar(db_path) == [("Z01", "C100", "Uyd Alfa"), ("Z01", "C900", "Uyd Beta")]
