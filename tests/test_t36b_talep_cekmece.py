"""Tur 36-B — Talep çekmecesi ucu (GET /api/talepler/{req_id}) + sipariş çekmecesinin yeni sunucu parçaları.

Yetki: firma kapsamı (B firmasının talebi var olmayanla AYNI 404 — sayı/ad sızmaz) · sipariş tipi kapsamı (kurallı
profilde talep kaydı görünmez: fail-closed, Tur 5 F) · ekran kapısı (kayıt çekmecesi zinciri) · girişsiz 401.
Olağan süre: talep → sipariş, aynı tedarikçi + kategori medyanı; eşik katı Ayarlar'dan (sabit kod yok).
"""
import sqlite3

import pytest

from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil

A, B = 1, 2
T1, T_B, T_SEYREK = 1, 2, 3          # talep kimlikleri (ekleme sırası)
YOK = 999999


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', 'GIZLI-B-FIRMA');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Ted Bir', '1', 'T1'), (2, 'Ted Iki', '2', 'T2'),
            (3, 'GIZLI-B-TED', '3', 'T3');
        INSERT INTO product_categories(id, name) VALUES (1, 'Kat Bir'), (2, 'Kat Iki');
        INSERT INTO products(id, code, name, category_id, unit) VALUES (1, 'U-1', 'Urun Bir', 1, 'KG'),
            (2, 'U-2', 'Urun Iki', 1, 'KG'), (3, 'U-3', 'Urun Uc', 2, 'AD'), (4, 'U-4', 'GIZLI-B-URUN', 2, 'AD');
        INSERT INTO requisitions(id, req_no, company_id, product_id, quantity, unit, request_date, requestor, dept, req_type)
        VALUES ({T1}, 'A-T-1', {A}, NULL, NULL, NULL, '2024-11-04', 'Uyd Talepci', 'Uretim', 'Satinalma talebi'),
               ({T_B}, 'B-T-9', {B}, 4, 1, 'AD', '2024-11-04', 'GIZLI-B-TALEPCI', 'GIZLI-B-BOLUM', 'Normal'),
               ({T_SEYREK}, 'A-T-2', {A}, 1, 5, 'KG', NULL, NULL, NULL, NULL);
        INSERT INTO requisition_items(requisition_id, line_no, product_code, product_name, product_id, quantity, unit) VALUES
            ({T1}, 1, 'U-1', 'Urun Bir', 1, 12000, 'KG'), ({T1}, 2, 'U-2', 'Urun Iki', 2, 4000, 'KG'),
            ({T1}, 3, 'U-3', 'Urun Uc', 3, 120, 'AD');
        INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency, quote_date)
        VALUES ('RFQ-1', 'D-10', 1, {A}, 1, 18.42, 12000, 'KG', 'TRY', '2024-11-10'),
               ('RFQ-1', 'D-11', 2, {A}, 1, 17.48, 12000, 'KG', 'TRY', '2024-11-11'),
               ('RFQ-1', 'D-10', 1, {A}, 2, 19.60, 4000, 'KG', 'TRY', '2024-11-10'),
               ('RFQ-B', 'GIZLI-D-12', 3, {B}, 4, 777777.77, 1, 'AD', 'TRY', '2024-11-10'),
               ('RFQ-ESKI', 'A-T-1', 1, {A}, 1, 99.99, 1, 'KG', 'TRY', '2024-11-09');
    """)
    # Ş1 (Canias dökümü 2026-10-03): teklifin 'Dahili Sipariş No'su SİPARİŞİN dahili sipariş no'sudur (talep no
    # değil) → teklif talebe sipariş üzerinden bağlanır. 'RFQ-ESKI' dahili no = talep no (tesadüfi numara) → bağlanMAZ.
    # Bu talebin siparişi (10: tip PO001, 23 gün) + aynı tedarikçi/kategoride olağan süre geçmişi (20-24: 10..14 gün)
    pos = [(10, 'S-10', A, 1, 'PO001', '2024-11-04', '2024-11-27'), (11, 'S-11', A, 2, 'PO003', '2024-11-04', '2024-12-01'),
           (12, 'GIZLI-B-S', B, 3, 'PO001', '2024-11-04', '2024-11-20')]
    for i, gun in enumerate((10, 11, 12, 13, 14)):
        pos.append((20 + i, f'S-2{i}', A, 1, 'PO001', '2024-01-01', f'2024-01-{1 + gun:02d}'))
    dahili = {10: 'D-10', 11: 'D-11', 12: 'GIZLI-D-12'}
    for pid, no, cid, sid, tip, talep, sip in pos:
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_type, request_date, order_date,"
                  " approval_date, currency, exchange_rate, internal_req_no) VALUES (?,?,?,?,?,?,?,?, 'TRY', 1.0, ?)",
                  (pid, no, cid, sid, tip, talep, sip, sip, dahili.get(pid)))
    items = [(10, 1, 12000, 18.42, 221040, 'A-T-1'), (10, 2, 4000, 19.6, 78400, 'A-T-1'),
             (11, 1, 100, 17.0, 1700, 'A-T-1'), (12, 4, 1, 777777.77, 777777.77, 'B-T-9')]
    items += [(20 + i, 1, 10, 18.0, 180, None) for i in range(5)]
    for oid, pid, q, up, amt, req in items:
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status,"
                  " req_no) VALUES (?,?,?,?,?,?, 'OK', ?)", (oid, pid, q, 'KG', up, amt, req))
    from app.database import anahtar_tamamla
    anahtar_tamamla(c)
    c.commit()
    c.close()


@pytest.fixture
def adm(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _izleyici(admin, ad, firmalar=None, kurallar=(), ekranlar=("siparisler",)):
    pid = _profil(admin, f"P-{ad}", firmalar, kurallar, ekranlar=list(ekranlar))
    _kullanici(admin, ad, pid)
    return _istemci(ad)


# ── Uç: içerik ────────────────────────────────────────────────────────────────────────────────────────

def test_talep_bilgisi_kalemler_ve_ozet(adm):
    r = adm.get(f"/api/talepler/{T1}")
    assert r.status_code == 200, r.text
    d = r.json()
    t = d["talep"]
    assert t["talep_no"] == "A-T-1" and t["firma"]["id"] == A
    assert t["talep_tarihi"] == "2024-11-04" and t["talep_eden"] == "Uyd Talepci" and t["departman"] == "Uretim"
    assert [k["urun_id"] for k in d["kalemler"]] == [1, 2, 3]
    assert d["kalemler"][0]["miktar"] == 12000 and d["kalemler"][0]["birim"] == "KG"
    # Durum içeri aktarılmıyor: her zaman veri yok (M23 cevap 1) — türetilmiş "siparişe dönüştü" YOK
    assert d["durum"]["deger"] is None and d["durum"]["neden"]
    assert d["onay_akisi"]["durum"] == "veri_yok"
    o = d["ozet"]
    assert o["kalem"] == 3 and o["teklif"] == 3 and o["siparis"] == 2
    assert o["talepten_siparise_gun"] == 23            # ilk sipariş (27.11) − talep (04.11)


def test_teklifler_kalem_basligiyla_gruplu_secilen_isaretli(adm):
    d = adm.get(f"/api/talepler/{T1}").json()
    gr = {g["kalem_anahtar"]: g for g in d["teklif_gruplari"]}
    k1, k2, k3 = (k["anahtar"] for k in d["kalemler"])
    assert [q["fiyat"] for q in gr[k1]["teklifler"]] == [17.48, 18.42]          # fiyata göre
    secilen = [q for q in gr[k1]["teklifler"] if q["secilen"]]
    assert sorted(q["tedarikci_id"] for q in secilen) == [1, 2]                       # iki tedarikçiden de sipariş var
    assert len(gr[k2]["teklifler"]) == 1
    assert gr[k3]["teklifler"] == []                                              # teklifsiz kalem de başlıkla görünür


def test_siparisler_kalem_basligiyla_gruplu_ve_gun(adm):
    d = adm.get(f"/api/talepler/{T1}").json()
    gr = {g["kalem_anahtar"]: g for g in d["siparis_gruplari"]}
    k1, k2, k3 = (k["anahtar"] for k in d["kalemler"])
    s1 = gr[k1]["siparisler"]
    assert sorted(s["siparis_id"] for s in s1) == [10, 11]
    s10 = next(s for s in s1 if s["siparis_id"] == 10)
    assert s10["siparis_no"] == "S-10" and s10["tedarikci_id"] == 1 and s10["talepten_gun"] == 23
    assert s10["tutar_tl"] == pytest.approx(221040)
    assert gr[k3]["siparisler"] == []                                             # siparişsiz kalem başlıkla görünür


def test_seyrek_talep_veri_yok_alanlari(adm):
    d = adm.get(f"/api/talepler/{T_SEYREK}").json()
    assert d["talep"]["talep_tarihi"] is None and d["talep"]["talep_eden"] is None
    assert "talep_tarihi" in d["eksik_alanlar"] and "talep_eden" in d["eksik_alanlar"]
    assert len(d["kalemler"]) == 1 and d["kalemler"][0]["urun_id"] == 1          # kalemsiz başlık tek satır
    assert d["ozet"]["talepten_siparise_gun"] is None                              # 0 uydurulmaz
    assert d["ozet"]["siparis"] == 0 and d["ozet"]["teklif"] == 0


def test_olmayan_talep_404(adm):
    assert adm.get(f"/api/talepler/{YOK}").status_code == 404


# ── Yetki ─────────────────────────────────────────────────────────────────────────────────────────────

def test_girissiz_401(client, db_path):
    _seed(db_path)
    assert client.get(f"/api/talepler/{T1}").status_code == 401


def test_baska_firmanin_talebi_var_olmayanla_ayni_404(adm):
    c = _izleyici(adm, "izle_a", [A])
    r_b, r_yok = c.get(f"/api/talepler/{T_B}"), c.get(f"/api/talepler/{YOK}")
    assert r_b.status_code == 404 and r_yok.status_code == 404
    assert r_b.json() == r_yok.json()
    assert "GIZLI" not in r_b.text and "B-T-9" not in r_b.text
    assert c.get(f"/api/talepler/{T1}").status_code == 200


def test_izinli_talepte_baska_firma_siparisi_ve_teklifi_sizmaz(adm):
    c = _izleyici(adm, "izle_a2", [A])
    r = c.get(f"/api/talepler/{T1}")
    assert "GIZLI" not in r.text and "777777" not in r.text


def test_siparis_tipi_kurali_talebi_gizler_sayi_sizmaz(kapali_tablolar, adm):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    c = _izleyici(adm, "izle_tip", [A], kurallar=[{"field": "evrak_tipi", "values": ["PO001"]}])
    r, r_yok = c.get(f"/api/talepler/{T1}"), c.get(f"/api/talepler/{YOK}")
    assert r.status_code == 404 and r.json() == r_yok.json()
    assert "A-T-1" not in r.text


def test_ekran_kapisi_cekmece_zinciri(adm):
    kapali = _izleyici(adm, "izle_rapor", [A], ekranlar=("raporlar",))
    r = kapali.get(f"/api/talepler/{T1}")
    assert r.status_code == 403 and r.json().get("ekran_kapali") is True
    acik = _izleyici(adm, "izle_ted", [A], ekranlar=("tedarikciler",))
    assert acik.get(f"/api/talepler/{T1}").status_code == 200


def test_talep_eden_herkese_gorunur_kisi_kimligi_izne_bagli(adm):
    kisisiz = _izleyici(adm, "izle_k0", [A], ekranlar=("siparisler",))
    d = kisisiz.get(f"/api/talepler/{T1}").json()
    assert d["talep"]["talep_eden"] == "Uyd Talepci"
    assert d["talep"]["talep_eden_kisi_id"] is None
    kisili = _izleyici(adm, "izle_k1", [A], ekranlar=("siparisler", "ekip", "ekip.kisi"))
    assert kisili.get(f"/api/talepler/{T1}").json()["talep"]["talep_eden_kisi_id"]


# ── Sipariş çekmecesi: talep kimlikleri, olağan süre, tedarikçi geçmişi ───────────────────────────────

def test_siparis_talep_kimlikleri(adm):
    d = adm.get("/api/orders/10").json()
    assert d["order"]["talepler"] == [{"talep_no": "A-T-1", "id": T1, "kalem_nolari": ["A-T-1"]}]
    p = adm.get("/api/orders/10/process").json()
    assert {r["req_id"] for r in p["linked_requisitions"]} == {T1}


def test_olagan_sure_tedarikci_kategori_medyani_ve_ayardan_esik(adm):
    o = adm.get("/api/orders/10/process").json()["talep_siparis_olagan"]
    assert o["gun"] == 23
    assert o["medyan"] == 12 and o["kayit"] == 5 and o["kapsam"] == "tedarikci_kategori"
    assert o["esik_kat"] == 1.5 and o["settings_key"] == "surec_olagan_esik_kat"
    assert o["ton"] == "dikkat"                                                   # 23 > 12 × 1,5
    assert adm.put("/api/settings/surec_olagan_esik_kat", json={"value": "2"}).status_code == 200
    o2 = adm.get("/api/orders/10/process").json()["talep_siparis_olagan"]
    assert o2["esik_kat"] == 2 and o2["ton"] == "notr"                            # 23 ≤ 24


def test_olagan_sure_az_kayitta_hesaplanmaz(adm):
    o = adm.get("/api/orders/11/process").json()["talep_siparis_olagan"]
    assert o["gun"] == 27 and o["medyan"] is None and o["ton"] == "notr"          # tedarikçi 2'nin geçmişi yok


def test_tedarikci_gecmisi_sayfali_gercek_toplam(adm):
    j = adm.get("/api/orders/10/tedarikci-gecmisi", params={"limit": 2, "offset": 0}).json()
    assert j["total"] == 5 and len(j["data"]) == 2
    j2 = adm.get("/api/orders/10/tedarikci-gecmisi", params={"limit": 20, "offset": 2}).json()
    ids = [r["id"] for r in j["data"] + j2["data"]]
    assert len(ids) == len(set(ids)) == 5 and 10 not in ids
    p = adm.get("/api/orders/10/process").json()
    assert p["supplier_history_total"] == j["total"]


def test_tedarikci_gecmisi_tamami_iptal_siparis_iptal_kalem_sayar(adm, db_path):
    # Tur 94-E: tamamı iptal siparişin TL tutarı boş (iptal harcama değil) — iptal_kalem = item_count ile ayrılır,
    # arayüz "veri yok" yerine "iptal" yazar; kısmen iptal siparişte iptal_kalem < item_count
    _ekle(db_path, "UPDATE order_items SET line_status = 'iptal' WHERE order_id = 20")
    _ekle(db_path, "INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status,"
                   " line_status) VALUES (21, 2, 1, 'KG', 5, 5, 'OK', 'iptal')")
    d = {r["id"]: r for r in adm.get("/api/orders/10/tedarikci-gecmisi", params={"limit": 20}).json()["data"]}
    assert d[20]["total_spend"] is None and d[20]["iptal_kalem"] == d[20]["item_count"] == 1
    assert d[21]["total_spend"] == 180.0 and d[21]["iptal_kalem"] == 1 and d[21]["item_count"] == 2
    assert d[22]["iptal_kalem"] == 0


def test_tedarikci_gecmisi_baska_firma_404(adm):
    c = _izleyici(adm, "izle_a3", [A])
    assert c.get("/api/orders/12/tedarikci-gecmisi").status_code == 404


# ── Tur 36-B2: denetim düzeltmeleri (DENETIM-36B) ─────────────────────────────────────────────────────

def _ekle(db_path, sql, *params):
    c = sqlite3.connect(db_path)
    if params:
        c.execute(sql, params)
    else:
        c.executescript(sql)
    from app.database import anahtar_tamamla
    anahtar_tamamla(c)
    c.commit()
    c.close()


def _talep_ve_siparis(db_path, talep_tarihi, siparis_tarihi, onay_tarihi, req_no="A-T-5", oid=40, rid=40):
    sip = f"'{siparis_tarihi}'" if siparis_tarihi else "NULL"
    _ekle(db_path, f"""
        INSERT INTO requisitions(id, req_no, company_id, product_id, quantity, unit, request_date)
        VALUES ({rid}, '{req_no}', {A}, 3, 1, 'AD', '{talep_tarihi}');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_type, request_date, order_date, approval_date,
                                    currency, exchange_rate)
        VALUES ({oid}, 'S-{oid}', {A}, 2, 'PO001', '{talep_tarihi}', {sip}, '{onay_tarihi}', 'TRY', 1.0);
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status, req_no)
        VALUES ({oid}, 3, 1, 'AD', 10, 10, 'OK', '{req_no}');""")


def _siparis_satirlari(d):
    return [x for g in d["siparis_gruplari"] for x in g["siparisler"]]


def test_b2_orta1_negatif_talepten_gun_tutarsiz_tarih_hesap_disi(adm, db_path):
    # talep 2024-05-10, sipariş 2024-05-01 → −9: ekranda "−9 gün" ASLA; hesap dışı + tutarsız tarih (tek süre kuralı)
    _talep_ve_siparis(db_path, "2024-05-10", "2024-05-01", "2024-05-02")
    d = adm.get("/api/talepler/40").json()
    s = _siparis_satirlari(d)[0]
    assert s["talepten_gun"] is None and s["tutarsiz_tarih"] is True
    assert d["ozet"]["talepten_siparise_gun"] is None and d["ozet"]["tutarsiz_tarih"] == 1
    assert "tutarsız tarih" in d["basis"]["tutarsiz_tarih_kurali"]
    o = adm.get("/api/orders/40/process").json()["talep_siparis_olagan"]
    assert o["gun"] is None and o["tutarsiz_tarih"] is True and o["ton"] == "notr"


def test_b2_orta1_aralik_disi_gun_hesaba_girmez(adm, db_path):
    _talep_ve_siparis(db_path, "2023-01-01", "2024-06-01", "2024-06-02")          # 517 gün > 365
    s = _siparis_satirlari(adm.get("/api/talepler/40").json())[0]
    assert s["talepten_gun"] is None and s["tutarsiz_tarih"] is False
    assert adm.get("/api/orders/40/process").json()["talep_siparis_olagan"]["gun"] is None


def test_b2_s2_siparis_tarihi_yoksa_onay_tarihi_ve_basis(adm, db_path):
    _talep_ve_siparis(db_path, "2024-05-01", None, "2024-05-08")
    d = adm.get("/api/talepler/40").json()
    s = _siparis_satirlari(d)[0]
    assert s["talepten_gun"] == 7 and s["gun_tarihi"] == "onay_tarihi"
    assert d["ozet"]["talepten_siparise_gun"] == 7 and d["ozet"]["talepten_siparise_tarih"] == "onay_tarihi"
    assert d["basis"]["gun_tarihi"] == {"siparis_tarihi": 0, "onay_tarihi": 1}
    o = adm.get("/api/orders/40/process").json()["talep_siparis_olagan"]
    assert o["gun"] == 7 and o["gun_tarihi"] == "onay_tarihi" and "onay tarihi" in o["kural"]
    # sipariş tarihi doluysa O (onaydan değil): seed siparişi 10 → 23 gün sipariş tarihinden
    o10 = adm.get("/api/orders/10/process").json()["talep_siparis_olagan"]
    assert o10["gun"] == 23 and o10["gun_tarihi"] == "siparis_tarihi"


def test_b2_s2_olagan_kumesi_onay_tarihine_duser(adm, db_path):
    # tedarikçi 2'nin sipariş tarihi boş 3 geçmiş siparişi (onaydan 4, 5, 6 gün) → olağan hesaplanır, medyan 5
    for i, gun in enumerate((4, 5, 6)):
        _ekle(db_path, "INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_type, request_date, "
              "order_date, approval_date, currency, exchange_rate) VALUES (?,?,?,?,?,?,NULL,?, 'TRY', 1.0)",
              50 + i, f"S-5{i}", A, 2, "PO001", "2024-02-01", f"2024-02-{1 + gun:02d}")
    o = adm.get("/api/orders/11/process").json()["talep_siparis_olagan"]
    assert o["medyan"] == 5 and o["kayit"] == 3 and o["kapsam"] == "tedarikci"
    assert o["kume_tarihi"] == {"siparis_tarihi": 0, "onay_tarihi": 3}


def test_b2_orta2_talep_no_bastaki_sifir_kalem_nolari(adm, db_path):
    # kalem '00777', talep '777' → sunucu bağı (numara anahtarı) kurar; arayüz ham no'yu sunucunun listesinden eşler
    _talep_ve_siparis(db_path, "2024-05-01", "2024-05-08", "2024-05-09", req_no="00777")
    _ekle(db_path, "UPDATE requisitions SET req_no = '777' WHERE id = 40")
    d = adm.get("/api/orders/40").json()["order"]
    assert d["talep_nolari"] == ["00777"]
    assert d["talepler"] == [{"talep_no": "777", "id": 40, "kalem_nolari": ["00777"]}]


def test_b2_dusuk3_ayni_talep_no_baska_firmada_karismaz(adm, db_path):
    # B firmasında AYNI talep no'lu sipariş + o siparişin dahili no'lu A teklifi; A siparişinin dahili no'lu B teklifi.
    # Yönetici (iki firma da görünür) A talebini açınca B kayıtları gelmez — firma koşulu silinirse KIRMIZI.
    _ekle(db_path, f"""
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_type, request_date, order_date, approval_date,
                                    currency, exchange_rate, internal_req_no)
        VALUES (60, 'GIZLI-B-S60', {B}, 3, 'PO001', '2024-11-04', '2024-11-20', '2024-11-20', 'TRY', 1.0, 'D-B60');
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status, req_no)
        VALUES (60, 1, 1, 'KG', 5, 5, 'OK', 'A-T-1');
        INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency, quote_date)
        VALUES ('RFQ-Z', 'D-B60', 1, {A}, 1, 55.55, 1, 'KG', 'TRY', '2024-11-10'),
               ('RFQ-Y', 'D-10', 3, {B}, 1, 66.66, 1, 'KG', 'TRY', '2024-11-10');""")
    d = adm.get(f"/api/talepler/{T1}").json()
    sip = {x["siparis_id"] for x in _siparis_satirlari(d)}
    fiy = {x["fiyat"] for g in d["teklif_gruplari"] for x in g["teklifler"]}
    assert sip == {10, 11}
    assert 55.55 not in fiy and 66.66 not in fiy


def test_b2_s1_teklif_siparis_uzerinden_baglanir(adm):
    d = adm.get(f"/api/talepler/{T1}").json()
    fiy = sorted(x["fiyat"] for g in d["teklif_gruplari"] for x in g["teklifler"])
    assert fiy == [17.48, 18.42, 19.60]                  # dahili no = talep no olan 'RFQ-ESKI' (99.99) bağlanmaz
    assert "sipariş üzerinden" in d["basis"]["kural"]


def test_b2_dusuk4_process_ilk5_sayfali_uc_ile_ayni_sira(adm, db_path):
    for oid in (70, 71, 72):                              # aynı dönem tarihi → ikincil anahtar kimlik (yeni önce)
        _ekle(db_path, "INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_type, order_date, "
              "approval_date, currency, exchange_rate) VALUES (?,?,?,1,'PO001','2025-03-01','2025-03-01','TRY',1.0)",
              oid, f"S-{oid}", A)
    p = [r["id"] for r in adm.get("/api/orders/10/process").json()["supplier_history"]]
    j = [r["id"] for r in adm.get("/api/orders/10/tedarikci-gecmisi", params={"limit": 5}).json()["data"]]
    assert p == j and p[:3] == [72, 71, 70]


def test_b2_s3_kisi_izni_var_ekip_ekrani_yok_kimlik_donmez(adm, monkeypatch):
    # Profil kaydı 'ekip' kapalıyken 'ekip.kisi'yi zaten reddeder (bugünkü değişmez) …
    r = adm.post("/api/auth/profiller", json={"ad": "P-kisi-ekipsiz", "tum_firmalar": False, "firmalar": [A],
                                               "kurallar": [], "ekranlar": ["siparisler", "ekip.kisi"]})
    assert r.status_code == 400 and "ekip" in r.text
    # … ama uç da ikisini birden arar: etkin yetkide kişi izni olup Ekip ekranı yoksa kişi kimliği DÖNMEZ (bağlantı
    # /ekip'e gider ve 403'e düşerdi); ikisi birden varsa döner
    from app.routers import talepler as TL

    class _E:
        acik = frozenset({"siparisler", "ekip.kisi"})
    monkeypatch.setattr(TL, "etkin_yetki", lambda _u: _E)
    assert adm.get(f"/api/talepler/{T1}").json()["talep"]["talep_eden_kisi_id"] is None
    _E.acik = frozenset({"siparisler", "ekip", "ekip.kisi"})
    assert adm.get(f"/api/talepler/{T1}").json()["talep"]["talep_eden_kisi_id"]
