"""Tur 5 E2b — Süreç ve uyum (/api/analytics/uyum), yer tutucu onay (≥2100), analiz kataloğu (/api/capabilities/katalog).
Uydurma fixture; gerçek veri YOK.

Firmalar: 1 A · 2 B (GIZLI — izleyici görmez) · 3 C. Tedarikçi: 1 X · 2 Y · 3 GIZLI-B-TED.
Ürünler: 1 P1 · 2 P2 · 3 P3 · 4 'AB 12' · 5 'AB12' (ikisi aynı anahtar) · 11 teklif ürünü (kod boş, adı 'P1') ·
12 teklif ürünü (adı 'ab12' → belirsiz).

  Sip  Firma Ted Talep       Onay        Para/kur  Onay bilgisi                       Kalem (ürün × fiyat)     Teklif
  O1   A     X   2025-03-05  2025-03-10  TRY       boş                                P1 600.000               pencere (q1)
  O2   A     X   2025-03-05  2025-03-10  TRY       boş                                P2 400.000               yok
  O3   A     X   2025-03-05  2025-03-10  TRY       ALI 10.03 12:00                    P2 300.000               yok
  O4   A     Y   2025-03-30  2025-04-01  USD/1,0   boş                                P1 900.000 (KUR YOK)     pencere
  O5   A     Y   2025-03-30  2025-04-02  TRY       yalnız yer tutucu (2 adım 2100)     P3 1.000                 talep T5 (q2)
  O6   A     Y   2025-04-01  2025-04-03  TRY       VELI 03.04 10:00 + yer tutucu       AB 12 1.000 + AB12 1.000 belirsiz
  O7   C     X   2025-05-01  2025-05-01  TRY       CEM 02.05 00:00                    P1 50.000                yok (teklif A'nın)
  O8   B     GZ  2025-03-05  2025-03-10  TRY       boş                                P2 777.777,77            —
  O9   A     X   2025-06-01  2025-06-01  TRY       ALI 03.06 · VELI 05.06             P2 10.000                yok
Talep eden: O2 boş, O7 cem, O8 GIZLI-B-TALEPCI, diğerleri ali. B'nin P2 teklifi (q4) A'nın P2'sini teklifli YAPMAZ.
C'nin tek teklifi (q5) P3 için, 2024 — C'nin teklif dökümü VAR (O7 teklifsiz sayılabilir; döküm yoksa bağlanamadı olurdu).
"""
import sqlite3

import pytest
from fastapi.testclient import TestClient

A, B, C = 1, 2, 3
X, Y, GZ = 1, 2, 3
YT = "01.01.2100 00:00:00"


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A'),(2,'B2','GIZLI-B-FIRMA'),(3,'C3','Firma C')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Ted X'),(2,'Ted Y'),(3,'GIZLI-B-TED')")
    x("INSERT INTO products(id, code, name) VALUES(1,'P1','Urun 1'),(2,'P2','Urun 2'),(3,'P3','Urun 3'),"
      "(4,'AB 12','Urun AB'),(5,'AB12','Urun AB bitisik'),(11,'','P1'),(12,'','ab12')")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, currency, "
          "exchange_rate, approval_info, internal_req_no, requestor, source) VALUES(?,?,?,?,?,?,?,?,?,?,?,'SA')")
    for r in [
        (1, 'O1', A, X, '2025-03-05', '2025-03-10', 'TRY', 1.0, '', None, 'ali'),
        (2, 'O2', A, X, '2025-03-05', '2025-03-10', 'TRY', 1.0, '', None, ''),
        (3, 'O3', A, X, '2025-03-05', '2025-03-10', 'TRY', 1.0, '1 - ALI / 10.03.2025 12:00:00', None, 'ali'),
        (4, 'O4', A, Y, '2025-03-30', '2025-04-01', 'USD', 1.0, '', None, 'ali'),
        (5, 'O5', A, Y, '2025-03-30', '2025-04-02', 'TRY', 1.0, f'1 -  / {YT} || 2 -  / {YT}', 'T5', 'ali'),
        (6, 'O6', A, Y, '2025-04-01', '2025-04-03', 'TRY', 1.0, f'1 - VELI / 03.04.2025 10:00:00 || 2 -  / {YT}',
         None, 'ali'),
        (7, 'O7', C, X, '2025-05-01', '2025-05-01', 'TRY', 1.0, '1 - CEM / 02.05.2025 00:00:00', None, 'cem'),
        (8, 'O8', B, GZ, '2025-03-05', '2025-03-10', 'TRY', 1.0, '', 'B-T', 'GIZLI-B-TALEPCI'),
        (9, 'O9', A, X, '2025-06-01', '2025-06-01', 'TRY', 1.0,
         '1 - ALI / 03.06.2025 00:00:00 || 2 - VELI / 05.06.2025 00:00:00', None, 'ali'),
    ]:
        x(po, r)
    oi = ("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax) "
          "VALUES(?,?,?,?,?,?)")
    for (i, o, p, q, f) in [(1, 1, 1, 1, 600000), (2, 2, 2, 1, 400000), (3, 3, 2, 1, 300000), (4, 4, 1, 1, 900000),
                            (5, 5, 3, 10, 100), (6, 6, 4, 1, 1000), (7, 6, 5, 1, 1000), (8, 7, 1, 1, 50000),
                            (9, 8, 2, 1, 777777.77), (10, 9, 2, 1, 10000)]:
        x(oi, (i, o, p, q, f, q * f))
    qq = ("INSERT INTO quotes(id, company_id, internal_req_no, product_id, supplier_id, price, currency, quote_date) "
          "VALUES(?,?,?,?,?,?,?,?)")
    for r in [(1, A, 'T-X', 11, X, 500000, 'TRY', '2025-02-01'), (2, A, 'T5', 3, Y, 90, 'TRY', '2025-06-01'),
              (3, A, None, 12, X, 900, 'TRY', '2025-03-01'), (4, B, 'B-T', 2, GZ, 1, 'TRY', '2025-03-01'),
              (5, C, None, 3, X, 1, 'TRY', '2024-01-01')]:     # C'nin teklif dökümü var ama P1 için değil
        x(qq, r)
    c.commit()
    c.close()


def _izleyici(admin, ad, firmalar):
    r = admin.post("/api/auth/users", json={"username": ad, "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)
    _firma_ver(admin, uid, firmalar, tum=False)
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": ad, "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "Gecici-1234", "new_password": "Izleyici-2026-Q"}).status_code == 200
    return c


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    return admin_client, _izleyici(admin_client, "iz_uyum", [A, C])


def _uyum(client, q=""):
    r = client.get("/api/analytics/uyum" + q)
    assert r.status_code == 200, r.text
    return r.json()


def _ayar(admin, key, value):
    assert admin.put(f"/api/settings/{key}", json={"value": value}).status_code == 200


# ── Bantlar + tek teklifsiz tanımı ────────────────────────────────────────────────────────────────

def test_bantlar_kur_yok_haric_ve_teklifsiz(ortam):
    _, iz = ortam
    d = _uyum(iz)["bantlar"]
    rows = {r["label"]: r for r in d["rows"]}
    assert list(rows) == ["0–50 bin", "50–250 bin", "250 bin–1 Mn", "1–5 Mn", "5 Mn+"]
    k = rows["0–50 bin"]                      # O5 1.000 (teklifli) · O6 2.000 (bağlanamaz) · O9 10.000 (teklifsiz)
    assert (k["siparis"], k["harcama_try"], k["teklifsiz_try"], k["baglanamaz_try"], k["teklifli_siparis"]) == \
        (3, 13000.0, 10000.0, 2000.0, 1)
    assert rows["50–250 bin"]["siparis"] == 1 and rows["50–250 bin"]["teklifsiz_try"] == 50000.0   # O7: A'nın teklifi C'ye bağlanmaz
    # O1 yalnız pencere bağı → OLASI teklif (denetim siparis-kimlik B2: teklifli değil, teklifsiz de değil) · O2, O3
    # teklifsiz (B'nin P2 teklifi bağlanmaz)
    o = rows["250 bin–1 Mn"]
    assert (o["siparis"], o["harcama_try"], o["teklifsiz_try"], o["teklifli_siparis"]) == (3, 1300000.0, 700000.0, 0)
    assert (o["olasi_siparis"], o["olasi_try"]) == (1, 600000.0)
    assert rows["5 Mn+"]["siparis"] == 0 and rows["5 Mn+"]["teklifsiz_pct"] is None      # boş bant %0 değil
    t = d["toplam"]
    assert (t["siparis"], t["harcama_try"], t["teklifsiz_try"]) == (7, 1363000.0, 760000.0)
    assert t["teklifsiz_pct"] == 55.8
    b = d["basis"]
    assert b["kur_yok_siparis"] == 1 and b["siparis_toplam"] == 8 and b["siparis_bantta"] == 7   # O4 kur yok: hariç
    # kalem: teklifli 1 (O5) · olası 2 (O1 + bant dışı O4, ikisi de yalnız pencere) — eskiden 3 teklifli
    assert b["kapsama"] == {"n": 1, "total": 9, "pct": 11.1, "teklifsiz": 4, "baglanamaz": 2, "olasi": 2,
                            "teklif_dokumu_yok": 0}
    assert d["toplam"]["olasi_siparis"] == 1 and "olası teklif" in b["not"]
    assert d["status"] == "hesaplandi" and b["eksi_tutar_siparis"] == 0 and b["tutar_bos_siparis"] == 0


def test_teklifsiz_tek_tanim_siparis_icgorusuyle_ayni(ortam):
    """Uyum bandındaki 'teklifli sipariş' ile sipariş çekmecesinin 'Teklif alındı mı' satırı AYNI kuraldan."""
    _, iz = ortam
    t2 = next(i for i in iz.get("/api/icgoru/siparis/2").json()["items"] if i["key"] == "teklif")
    assert t2["tone"] == "kotu" and t2["impact_label"] == "teklifsiz" and t2["impact_try"] == 400000.0
    t1 = next(i for i in iz.get("/api/icgoru/siparis/1").json()["items"] if i["key"] == "teklif")
    # pencere bağı (B2): olası teklif — "teklif alındı" denmez, teklifsiz de denmez
    assert t1["status"] == "hesaplanamaz" and "olası teklif" in t1["reason"]
    t6 = next(i for i in iz.get("/api/icgoru/siparis/6").json()["items"] if i["key"] == "teklif")
    assert t6["status"] == "hesaplanamaz" and "teklifsiz sayılmaz" in t6["reason"]   # belirsiz: teklifsiz DEĞİL
    teklifli = 0
    for oid in (1, 2, 3, 5, 6, 7, 9):          # bantlara giren siparişler (O4 kur yok)
        t = next(i for i in iz.get(f"/api/icgoru/siparis/{oid}").json()["items"] if i["key"] == "teklif")
        teklifli += t["status"] == "hesaplandi" and t["impact_label"] != "teklifsiz"
    assert teklifli == _uyum(iz)["bantlar"]["toplam"]["teklifli_siparis"] == 1


def test_firma_teklifsiz_payi_tek_tanim(ortam):
    _, iz = ortam
    f = next(i for i in iz.get("/api/icgoru/firma/1").json()["items"] if i["key"] == "teklifsiz_pay")
    # A'nın kur çevrimli harcaması 1.313.000; teklifsiz: O2 + O3 + O9 = 710.000
    assert f["impact_try"] == 710000.0 and round(f["value"], 1) == 54.1
    assert "bağlanamadı" in f["basis"]["text"]


# ── Onay kaydı boş (eşik ayardan) ─────────────────────────────────────────────────────────────────

def test_onaysiz_esik_ve_ayar(ortam):
    admin, iz = ortam
    o = _uyum(iz)["onaysiz"]
    assert o["esik_metin"] == "500 bin TRY" and o["siparis"] == 1 and [r["order_no"] for r in o["rows"]] == ["O1"]
    assert o["toplam_try"] == 600000.0 and o["basis"]["kur_yok_siparis"] == 1 and o["basis"]["onay_kaydi_bos_siparis"] == 3
    _ayar(admin, "uyum_onaysiz_esik_tl", "300000")
    o = _uyum(iz)["onaysiz"]
    assert [r["order_no"] for r in o["rows"]] == ["O1", "O2"] and o["en_kucuk_try"] == 400000.0   # TL'ye göre sıralı
    assert o["esik_metin"] == "300 bin TRY"
    c = _uyum(iz)["cumle"]
    assert "%56" in c and "2 sipariş 300 bin TRY üstünde ve onay kaydı boş" in c


# ── Yer tutucu onay (≥2100) ───────────────────────────────────────────────────────────────────────

def test_yer_tutucu_ayri_sayilir(ortam):
    _, iz = ortam
    y = _uyum(iz)["yer_tutucu"]
    assert (y["siparis"], y["yalniz_yer_tutucu"], y["kismi"]) == (2, 1, 1)
    assert {r["order_no"]: (r["gercek_adim"], r["yer_tutucu_adim"]) for r in y["rows"]} == {"O5": (0, 2), "O6": (1, 1)}
    assert y["toplam_try"] == 3000.0


def test_approval_process_2100_dislanir(ortam):
    _, iz = ortam
    d = iz.get("/api/analytics/approval-process").json()
    b = d["basis"]
    assert b["orders_with_approval_info"] == 5 and b["excluded_placeholder_only"] == 1
    assert b["orders_counted"] == 4                      # O5 onay sayılmadı
    assert "" not in {x["name"] for x in d["leaderboard"]}   # yer tutucu adımın adsız 'onaylayanı' yok
    assert {x["stages"]: x["count"] for x in d["stage_dist"]} == {1: 3, 2: 1}   # O6 artık tek adımlı
    assert d["yer_tutucu"]["siparis"] == 2 and d["yer_tutucu"]["yalniz_yer_tutucu"] == 1


# ── Bölünmüş sipariş (onay sınırı ayardan) ────────────────────────────────────────────────────────

def test_bolunmus_sinir_yoksa_kilitli(ortam):
    _, iz = ortam
    b = _uyum(iz)["bolunmus"]
    assert b["status"] == "kilitli" and "Ayarlar" in b["reason"] and b["cift"] is None and b["rows"] == []


def test_bolunmus_genel_ve_firma_siniri(ortam):
    admin, iz = ortam
    _ayar(admin, "onay_siniri", "1000000")
    b = _uyum(iz)["bolunmus"]
    assert b["status"] == "hesaplandi" and b["cift"] == 1
    r = b["rows"][0]
    assert r["parcalar_try"] == [600000.0, 400000.0, 300000.0] and r["toplam_try"] == 1300000.0
    assert r["siparisler"] == [1, 2, 3] and r["sinir_kaynak"] == "genel"
    _ayar(admin, f"onay_siniri:{A}", "500000")          # A'ya özel sınır: 600 bin'lik parça sınırı aşıyor → bölünme değil
    b = _uyum(iz)["bolunmus"]
    assert b["cift"] == 0 and {s["company_id"]: s["kaynak"] for s in b["sinirlar"]} == {A: "firma", C: "genel"}


# ── Onay hızı (medyan) + talep eden ────────────────────────────────────────────────────────────────

def test_onay_hizi_medyan_firma_kirilimi(ortam):
    admin, iz = ortam
    _ayar(admin, "uyum_onay_hizi_min_siparis", "1")          # küçük fixture: herkes sıralamaya girsin
    h = _uyum(iz)["onay_hizi"]
    rows = {r["etiket"]: r for r in h["rows"]}
    assert rows["ALI · Firma A"]["medyan_gun"] == 3.75          # 5,5 (1. adım: talepten) ve 2,0
    assert rows["VELI · Firma A"]["medyan_gun"] == 2.21         # 2,4167 ve 2,0 → medyan 2,2083
    assert rows["CEM · Firma C"]["medyan_gun"] == 1.0
    assert [r["etiket"] for r in h["rows"]] == ["ALI · Firma A", "VELI · Firma A", "CEM · Firma C"]
    assert h["basis"]["rol_verisi"] == "yok" and h["basis"]["yer_tutucu_adim"] == 3


def test_onay_hizi_medyan_ortalama_degil(ortam, db_path):
    """Üç adımda medyan ile ortalama ayrışır: ALI 5,5 · 2,0 · 20,0 → medyan 5,5 (ortalama 9,17)."""
    admin, iz = ortam
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, currency,"
              " exchange_rate, approval_info, requestor, source) VALUES(10,'O10',1,1,'2025-06-01','2025-06-21','TRY',1.0,"
              "'1 - ALI / 21.06.2025 00:00:00','ali','SA')")
    c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax) "
              "VALUES(11,10,2,1,5,5)")
    c.commit()
    c.close()
    _ayar(admin, "uyum_onay_hizi_min_siparis", "1")
    rows = {r["etiket"]: r for r in _uyum(iz)["onay_hizi"]["rows"]}
    assert rows["ALI · Firma A"]["medyan_gun"] == 5.5 and rows["ALI · Firma A"]["adim"] == 3


def test_onay_hizi_az_ornek_siralamaya_girmez(ortam):
    """KAPI takip 2: varsayılan eşik 5 sipariş — fixture'da kimse yetmez; eşik 2 → ALI (O3, O9) ve VELI (O6, O9) sırada,
    CEM (O7) 'az örnek'."""
    admin, iz = ortam
    h = _uyum(iz)["onay_hizi"]
    assert h["min_siparis"] == 5 and h["rows"] == [] and len(h["az_ornek"]) == 3
    assert h["basis"]["az_ornek_onaylayan"] == 3
    _ayar(admin, "uyum_onay_hizi_min_siparis", "2")
    h = _uyum(iz)["onay_hizi"]
    assert [r["etiket"] for r in h["rows"]] == ["ALI · Firma A", "VELI · Firma A"]
    assert [r["etiket"] for r in h["az_ornek"]] == ["CEM · Firma C"]


def test_talep_eden_sinirsiz_ve_bos_ayri(ortam):
    _, iz = ortam
    t = _uyum(iz)["talep_eden"]
    rows = {r["etiket"]: r for r in t["rows"]}
    assert set(rows) == {"ali · Firma A", "cem · Firma C"}
    a = rows["ali · Firma A"]
    assert a["siparis"] == 6 and a["harcama_try"] == 913000.0 and a["kur_yok_kalem"] == 1   # O4 kur yok hariç
    assert t["basis"]["bos_alan_siparis"] == 1


def test_talep_eden_20_siniri_yok(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A')")
    for i in range(1, 26):
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, approval_date, currency, requestor, source) "
                  "VALUES(?,?,1,'2025-01-01','TRY',?,'SA')", (i, f'S{i}', f'kisi{i}'))
        c.execute("INSERT INTO order_items(order_id, quantity, unit_price, amount_excl_tax) VALUES(?,1,1,1)", (i,))
    c.commit()
    c.close()
    assert len(_uyum(admin_client)["talep_eden"]["rows"]) == 25


def test_talep_dokumu_kilidi_ve_yetki(ortam, db_path):
    admin, iz = ortam
    assert _uyum(iz)["talep_dokumu"]["status"] == "kilitli"
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO requisitions(req_no, company_id, request_date) VALUES('R-B', 2, '2025-03-01')")
    c.commit()
    c.close()
    assert _uyum(iz)["talep_dokumu"]["status"] == "kilitli"            # B'nin talebi A/C izleyicisini açmaz
    d = _uyum(admin)["talep_dokumu"]
    assert d["status"] == "hesaplanamaz" and d["satir"] == 1


# ── Yetki + alan süzgeci ──────────────────────────────────────────────────────────────────────────

def test_firma_yetkisi_sizmaz(ortam):
    admin, iz = ortam
    _ayar(admin, "onay_siniri", "1000000")
    r = iz.get("/api/analytics/uyum")
    assert "GIZLI" not in r.text and "777777" not in r.text
    assert iz.get(f"/api/analytics/uyum?company_id={B}").status_code == 403
    tum = _uyum(admin)
    assert tum["bantlar"]["toplam"]["siparis"] == 8 and "GIZLI-B-TALEPCI · GIZLI-B-FIRMA" in \
        {x["etiket"] for x in tum["talep_eden"]["rows"]}                 # karşı kanıt: yönetici B'yi görür
    assert "GIZLI" not in iz.get("/api/analytics/approval-process").text


def test_alan_suzgeci_uygulanir(ortam):
    _, iz = ortam
    d = _uyum(iz, f"?f=tedarikci:{Y}")                  # yalnız Y: O4 (kur yok), O5, O6
    assert d["bantlar"]["toplam"]["siparis"] == 2 and d["bantlar"]["basis"]["kur_yok_siparis"] == 1
    assert [r["etiket"] for r in d["onay_hizi"]["rows"] + d["onay_hizi"]["az_ornek"]] == ["VELI · Firma A"]
    assert d["onaysiz"]["siparis"] == 0 and d["yer_tutucu"]["siparis"] == 2


def test_yil_suzgeci(ortam):
    _, iz = ortam
    assert _uyum(iz, "?year=2024")["bantlar"]["toplam"]["teklifsiz_pct"] is None      # veri yok: %0 değil
    assert _uyum(iz, "?year=2024")["cumle"] is None


# ── Analiz kataloğu (Geniş analizler + Veri yol haritası) ─────────────────────────────────────────

def test_katalog_payda_gercek_analiz_sayisi(ortam):
    import json
    from app.services.capabilities import KATALOG_YOLU
    kat = json.load(open(KATALOG_YOLU, encoding="utf-8"))
    admin, iz = ortam
    d = iz.get("/api/capabilities/katalog").json()
    o = d["ozet"]
    assert o["toplam"] == len(kat["analizler"]) == len(d["analizler"])
    assert o["acik"] + o["kismi"] + o["kilitli"] == o["toplam"]
    assert o["olgunluk_pct"] == round(o["acik"] * 100 / o["toplam"], 1)
    assert "örnek" in d["basis"]["erp_alan_adlari"] and "uydurma" in d["basis"]["ornekler"]
    s = {c["key"]: c for c in d["sutunlar"]}
    assert s["kalem_olcu_birimi"]["durum"] == "yok" and s["soz_teslim_tarihi"]["durum"] == "yok"
    assert s["onceki_yillar"]["durum"] == "yok"                         # fixture yalnız 2025
    assert s["talep_dokumu"]["durum"] == "yok"
    # Her eksik sütunun 'açar' sayısı, onu gerektiren açık olmayan analiz sayısıdır — hesabı bu sürümde yazılmamış
    # (katalog 'hesap_yok') analiz sütun eklemekle açılmadığı için sayılmaz (T12D)
    for c in d["sutunlar"]:
        assert c["analiz"] == sum(1 for a in d["analizler"] if c["key"] in a["eksik"] and not a.get("hesap_yok"))
    oncelik = [c for c in d["sutunlar"] if c["oncelik"]]
    assert sorted(c["oncelik"] for c in oncelik) == list(range(1, len(oncelik) + 1))
    assert sum(c["oncelikli"] for c in oncelik) == min(4, len(oncelik))


def test_katalog_talep_tabani_ve_yetki(ortam, db_path):
    admin, iz = ortam
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO requisitions(req_no, company_id, request_date) VALUES('R-B', 2, '2025-03-01')")
    c.commit()
    c.close()
    s = {x["key"]: x for x in admin.get("/api/capabilities/katalog").json()["sutunlar"]}
    assert s["talep_dokumu"]["durum"] == "var"
    s = {x["key"]: x for x in iz.get("/api/capabilities/katalog").json()["sutunlar"]}
    assert s["talep_dokumu"]["durum"] == "yok"                           # B'nin talebi izleyiciye sayılmaz
    kap = iz.get("/api/capabilities").json()["basis"]["bases"]
    assert kap["talep"]["total"] == 0


# ── KAPI takip 3: yer tutucu / adsız adım gerçek onay adımı değil ──────────────────────────────────

def test_parse_approvals_yer_tutucu_ve_adsiz_adim_donmez():
    from app.routers.analytics import _parse_approvals
    info = f"1 - ALI / 10.03.2025 12:00:00 || 2 -  / 11.03.2025 09:00:00 || 3 -  / {YT} || 4 - VELI / {YT}"
    assert [a["name"] for a in _parse_approvals(info)] == ["ALI"]
    assert len(_parse_approvals(info, yer_tutucu_dahil=True)) == 4


def test_siparis_cekmecesi_adim_sayisi_yer_tutucusuz(ortam):
    _, iz = ortam
    o6 = next(i for i in iz.get("/api/icgoru/siparis/6").json()["items"] if i["key"] == "onay_zinciri")
    assert o6["value"] == 1 and o6["sentence"].startswith("Tek adımlı onay: VELI")      # 2. (2100) adım sayılmaz
    o5 = next(i for i in iz.get("/api/icgoru/siparis/5").json()["items"] if i["key"] == "onay_zinciri")
    assert o5["status"] == "hesaplandi" and o5["value"] == 0 and "yer tutucu" in o5["sentence"]
    assert o5["impact_try"] == 1000.0
    # Uyum yer tutucu listesiyle aynı sayım: O6 1 gerçek adım
    y = {r["order_no"]: r for r in _uyum(iz)["yer_tutucu"]["rows"]}
    assert y["O6"]["gercek_adim"] == o6["value"] and y["O5"]["gercek_adim"] == o5["value"]


# ── KAPI takip 1: katalog tek kaynak ──────────────────────────────────────────────────────────────

ESKI_KAPSAM_ANAHTARLARI = ["ozet_kpi", "akis_haritasi", "pareto_abc", "kraljic", "teslim_suresi", "otif", "faturalama",
                           "teklif_karsilastirma", "talep_onay_suresi", "mali_isler_vade", "cari_bakiye",
                           "tedarikci_karnesi", "serbest_kirilim",
                           "siparis_sureleri"]                                  # Tur 24-A: + sipariş süreleri (sira 14)


def test_veri_kapsami_analizleri_katalogdan_kaybolan_yok(admin_client):
    from app.services import capabilities as C
    kat = C.katalog_yukle()
    assert C.ANALYSES == C.kapsam_analizleri(kat)
    assert [a["key"] for a in C.ANALYSES] == ESKI_KAPSAM_ANAHTARLARI                 # önce 13, sonra 13, sıra aynı (T24A: +1 sonda)
    for a in C.ANALYSES:
        assert all(r in C.FIELDS for r in a["requires"]), a["key"]
    kat_keys = {a["key"] for a in kat["analizler"]}
    assert set(ESKI_KAPSAM_ANAHTARLARI) <= kat_keys
    b = admin_client.get("/api/capabilities").json()
    assert [a["key"] for a in b["analyses"]] == ESKI_KAPSAM_ANAHTARLARI


# ── Tur 5 E2b düzeltme turu (KAPI: Y1, Y2, O1, O3/O4, teklif dökümü boş, bölünme tek temel) ─────────

def _siparis_ekle(db_path, oid, firma, ted, onay, tutar, info="", para="TRY", kur=1.0, urun=2):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, currency,"
              " exchange_rate, approval_info, requestor, source) VALUES(?,?,?,?,?,?,?,?,?,'ali','SA')",
              (oid, f"O{oid}", firma, ted, onay, onay, para, kur, info))
    c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax) "
              "VALUES(?,?,?,1,?,?)", (100 + oid, oid, urun, tutar, tutar))
    c.commit()
    c.close()


def test_y1_eksi_sifir_bos_tutar_uyumu_dusurmez(ortam, db_path):
    """Y1: eksi toplamlı (iade) sipariş bant bulamadığı için tüm ucu düşürüyordu (StopIteration). Artık bant ve eşik
    listelerinden dışlanır, ayrı sayılır. Sıfır tutar 0–50 bin bandına girer; boş tutar 'tutar boş' sayılır."""
    admin, iz = ortam
    _siparis_ekle(db_path, 11, A, X, "2025-03-10", -200000)          # iade: O1–O3 ile aynı gün grubu, onay kaydı boş
    _siparis_ekle(db_path, 12, A, Y, "2025-07-01", 0)                 # sıfır tutar
    _siparis_ekle(db_path, 13, A, Y, "2025-07-02", None)              # tutar boş (kur var)
    d = _uyum(iz)
    b = d["bantlar"]["basis"]
    assert (b["eksi_tutar_siparis"], b["eksi_tutar_try"], b["tutar_bos_siparis"], b["bant_disi_siparis"]) == \
        (1, -200000.0, 1, 0)
    assert d["basis"]["eksi_tutar"]["siparis"] == 1
    rows = {r["label"]: r for r in d["bantlar"]["rows"]}
    assert rows["0–50 bin"]["siparis"] == 4 and d["bantlar"]["toplam"]["siparis"] == 8     # 7 + sıfır tutarlı O12
    assert d["bantlar"]["toplam"]["harcama_try"] == 1363000.0                                # iade toplamı düşmez
    o = d["onaysiz"]
    assert o["basis"]["eksi_tutar_siparis"] == 1 and "O11" not in [r["order_no"] for r in o["rows"]]
    _ayar(admin, "uyum_onaysiz_esik_tl", "0")                         # eşik 0'da bile iade listeye girmez
    assert "O11" not in [r["order_no"] for r in _uyum(iz)["onaysiz"]["rows"]]
    _ayar(admin, "onay_siniri", "1000000")
    bo = _uyum(iz)["bolunmus"]                                         # iade gruba parça olarak girmez
    assert bo["basis"]["eksi_tutar_siparis"] == 1 and bo["rows"][0]["siparisler"] == [1, 2, 3]


def test_y1_tumu_kursuz(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A')")
    c.commit()
    c.close()
    for i in (1, 2):
        _siparis_ekle(db_path, i, 1, None, "2025-01-0" + str(i), 1000, para="USD", kur=1.0)
    d = _uyum(admin_client)
    assert d["bantlar"]["basis"]["kur_yok_siparis"] == 2 and d["bantlar"]["toplam"]["siparis"] == 0
    assert d["bantlar"]["toplam"]["teklifsiz_pct"] is None and d["cumle"] is None
    assert d["onaysiz"]["basis"]["kur_yok_siparis"] == 2 and d["basis"]["eksi_tutar"]["siparis"] == 0


def test_o1_onaysiz_esik_sinir_degeri_dahil(ortam):
    admin, iz = ortam
    _ayar(admin, "uyum_onaysiz_esik_tl", "600000")                    # O1 tam 600.000: eşiğe EŞİT → listede
    assert [r["order_no"] for r in _uyum(iz)["onaysiz"]["rows"]] == ["O1"]


def test_o1_bolunmus_parca_sinira_esitse_bolunme_degil(ortam):
    admin, iz = ortam
    _ayar(admin, "onay_siniri", "600000")                             # O1 parçası sınıra EŞİT: sınırın altında değil
    assert _uyum(iz)["bolunmus"]["cift"] == 0
    _ayar(admin, "onay_siniri", "600001")
    assert _uyum(iz)["bolunmus"]["cift"] == 1


def test_o1_siparis_onay_tarihi_2100_yer_tutucu(ortam, db_path):
    _, iz = ortam
    _siparis_ekle(db_path, 14, A, X, "2100-01-01", 5000, info="1 - ALI / 01.03.2025 10:00:00")
    y = {r["order_no"]: r for r in _uyum(iz)["yer_tutucu"]["rows"]}
    assert y["O14"]["onay_tarihi_yer_tutucu"] is True and y["O14"]["yer_tutucu_adim"] == 0
    assert y["O14"]["gercek_adim"] == 1


def test_o1_teklif_penceresi_alt_siniri_dahil(ortam):
    """O1 onayı 2025-03-10; q1 2025-02-01 → 37 gün önce. Pencere 37: alt sınırda → olası teklif (B2; teklifli değil);
    36: dışında → teklifsiz."""
    admin, iz = ortam
    _ayar(admin, "analiz_tasarruf_pencere_gun", "37")
    rows = {r["label"]: r for r in _uyum(iz)["bantlar"]["rows"]}
    assert rows["250 bin–1 Mn"]["olasi_siparis"] == 1 and rows["250 bin–1 Mn"]["teklifsiz_try"] == 700000.0
    _ayar(admin, "analiz_tasarruf_pencere_gun", "36")
    rows = {r["label"]: r for r in _uyum(iz)["bantlar"]["rows"]}
    assert rows["250 bin–1 Mn"]["olasi_siparis"] == 0 and rows["250 bin–1 Mn"]["teklifsiz_try"] == 1300000.0


def _teklif_sil(db_path, where="1=1"):
    c = sqlite3.connect(db_path)
    c.execute(f"DELETE FROM quotes WHERE {where}")
    c.commit()
    c.close()


def _icgoru_satir(client, yol, key):
    return next(i for i in client.get(f"/api/icgoru/{yol}").json()["items"] if i["key"] == key)


def test_teklif_dokumu_bos_teklifsiz_denmez(ortam, db_path):
    """Evrensel sütun ilkesi: teklif dökümü yokken Uyum '%100 teklifsiz' demez (kilitli), sipariş ve firma içgörüsünün
    teklifsiz satırı hesaplanamaz."""
    _, iz = ortam
    _teklif_sil(db_path)
    d = _uyum(iz)
    b = d["bantlar"]
    assert b["status"] == "kilitli" and "Teklif dökümü yüklenmedi" in b["reason"] and b["column"] == "Teklif dökümü"
    assert b["toplam"]["teklifsiz_pct"] is None and b["toplam"]["teklifsiz_try"] is None
    assert all(r["teklifsiz_try"] is None and r["teklifsiz_pct"] is None for r in b["rows"])
    assert b["toplam"]["siparis"] == 7 and b["basis"]["teklif_satir"] == 0          # sipariş/harcama yine görünür
    assert d["cumle"] is None or "Teklifsiz" not in d["cumle"]
    t = _icgoru_satir(iz, "siparis/2", "teklif")
    assert t["status"] == "hesaplanamaz" and "teklif dökümü yüklenmedi" in t["reason"]
    f = _icgoru_satir(iz, "firma/1", "teklifsiz_pay")
    assert f["status"] == "hesaplanamaz" and f["impact_try"] is None


def test_teklif_kapsamasi_sifir_kilitli(ortam, db_path):
    """Teklif satırı var ama hiçbir kalem bağlanamıyor (kapsama 0) → Uyum kilitli, firma teklifsiz payı hesaplanamaz."""
    _, iz = ortam
    _teklif_sil(db_path, "id != 5")                                    # yalnız C'nin P3 teklifi kalır (C P3 almıyor)
    b = _uyum(iz)["bantlar"]
    assert b["status"] == "kilitli" and "bağlanamadı" in b["reason"] and b["basis"]["kapsama"]["n"] == 0
    assert b["toplam"]["teklifsiz_pct"] is None
    assert _icgoru_satir(iz, "firma/3", "teklifsiz_pay")["status"] == "hesaplanamaz"


def test_firmanin_teklif_dokumu_yoksa_kalemi_baglanamaz(ortam, db_path):
    """Karışık kapsam: C'nin dökümü yok → O7 teklifsiz DEĞİL bağlanamadı; bantlar açık kalır (A'nın teklifi var).
    Sipariş çekmecesi ve Uyum aynı sınıfı verir (tek tanım)."""
    _, iz = ortam
    _teklif_sil(db_path, f"company_id = {C}")
    b = _uyum(iz)["bantlar"]
    r = {x["label"]: x for x in b["rows"]}["50–250 bin"]
    assert b["status"] == "hesaplandi" and r["teklifsiz_try"] == 0.0 and r["baglanamaz_try"] == 50000.0
    assert b["basis"]["kapsama"]["teklif_dokumu_yok"] == 1
    assert _icgoru_satir(iz, "siparis/7", "teklif")["status"] == "hesaplanamaz"
    assert _icgoru_satir(iz, "firma/3", "teklifsiz_pay")["status"] == "hesaplanamaz"
    assert _icgoru_satir(iz, "firma/1", "teklifsiz_pay")["status"] == "hesaplandi"


def test_bolunme_tek_gruplama_cekmece_ve_uyum(ortam, monkeypatch):
    """Çekmece 'aynı gün grubu' ile Uyum 'onay sınırı altı bölünmüş' AYNI gruplama fonksiyonundan; Uyum üstüne sınır
    süzgeci ekler. Fonksiyon değişince iki taraf birlikte değişir."""
    admin, iz = ortam
    _ayar(admin, "onay_siniri", "1000000")
    s = _icgoru_satir(iz, "siparis/1", "bolunme")
    assert s["impact_label"] == "aynı gün grubu" and "bölünme" not in s["sentence"].lower()
    assert "onay sınırına bakılmaz" in s["basis"]["text"]
    u = _uyum(iz)["bolunmus"]
    assert sorted([1] + s["basis"]["siparisler"]) == u["rows"][0]["siparisler"] == [1, 2, 3]
    assert "onay sınırı süzgeci" in u["basis"]["text"]
    from app.services.analytics import uyum as U
    from app.services.analytics import icgoru as I
    # T17D: uyum sonucu veri sürümüne bağlı önbellekte; KOD değişimi (monkeypatch) veri değildir → önbellek elle boşaltılır
    # Gruplama gün bağımsız olsa (firma + tedarikçi): iki taraf da O9'u (başka gün) aynı gruba alır
    monkeypatch.setattr(U, "bolunme_anahtari",
                        lambda s: None if s.get("supplier_id") is None else (s.get("company_id"), s["supplier_id"], "*"))
    I.onbellek_temizle()
    assert _icgoru_satir(iz, "siparis/1", "bolunme")["basis"]["siparisler"] == [2, 3, 9]
    assert _uyum(iz)["bolunmus"]["rows"][0]["siparisler"] == [1, 2, 3, 9]
    monkeypatch.setattr(U, "bolunme_anahtari", lambda s: None)
    I.onbellek_temizle()
    h = _icgoru_satir(iz, "siparis/1", "bolunme")
    assert h["status"] == "hesaplanamaz" and h["sentence"].startswith("Aynı gün grubu")
    assert _uyum(iz)["bolunmus"]["cift"] == 0


def test_y2_analiz_durumu_iki_ekranda_ayni(ortam, db_path):
    """Y2: Veri kapsamı ve Geniş analizler aynı analiz için aynı durumu verir; eşik analiz başına (genel %50 yok)."""
    admin, _ = ortam
    c = sqlite3.connect(db_path)                                       # 10 kalemin 5'inde teslim bilgisi: %50
    c.execute("UPDATE order_items SET delivery_status='Teslim', stock_entry_date='2025-04-01' WHERE id <= 5")
    c.commit()
    c.close()
    from app.services.capabilities import katalog_yukle
    kat = katalog_yukle()
    assert "esik_pct" not in kat and all(0 < a["esik"] <= 1 for a in kat["analizler"])
    assert all("esik" not in a.get("kapsam", {}) for a in kat["analizler"])              # eşik TEK alan
    vk = {a["key"]: a["status"] for a in admin.get("/api/capabilities").json()["analyses"]}
    ga = {a["key"]: a["durum"] for a in admin.get("/api/capabilities/katalog").json()["analizler"]}
    ad = {"kapali": "kilitli", "kismi": "kismi", "acik": "acik"}
    assert len(vk) == 14 and {k: ad[v] for k, v in vk.items()} == {k: ga[k] for k in vk}
    assert vk["teslim_suresi"] == "kismi" and vk["otif"] == "kismi"
    assert ga["firma_disiplini"] == "kismi"                             # %50 kapsam eski genel eşikte 'açık'tı


def test_s2_iade_siparisi_icgoruda_teklifsiz_denmez_uyumla_ayni_kural(ortam, db_path):
    """Tur 5 entegre Ş2: eksi toplamlı (iade) sipariş Uyum'da teklifsizden dışlanıyor (uyum.eksi_tutar); sipariş
    içgörüsü aynı kuralla 'Teklif alınmadı' + pozitif etki DEMEZ — hesaplanamaz 'iade/eksi tutar'. Pozitif sipariş aynı."""
    _, iz = ortam
    _siparis_ekle(db_path, 11, A, X, "2025-03-10", -200000)          # P2 (teklifi yok) — eskiden 'Teklif alınmadı' +200.000
    t = _icgoru_satir(iz, "siparis/11", "teklif")
    assert t["status"] == "hesaplanamaz" and t["reason"] == "iade/eksi tutar — teklif sınaması yapılmaz", t
    assert t["impact_try"] is None
    assert _uyum(iz)["bantlar"]["basis"]["eksi_tutar_siparis"] == 1
    p = _icgoru_satir(iz, "siparis/2", "teklif")                      # aynı ürün, pozitif tutar: davranış aynı
    assert p["status"] != "hesaplanamaz" and p["impact_label"] == "teklifsiz" and p["impact_try"] == 400000.0
