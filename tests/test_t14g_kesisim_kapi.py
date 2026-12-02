"""Tur 14G — K6 veritabanı kesişimi · K9 güvenlik kapısı (uydurma veri; gerçek firma/ürün adı yok)."""
import json

import openpyxl

from app.services.tanima import kapi as kapi_svc
from app.services.tanima import kesisim

BASLIK = ["Firma Kodu", "Sipariş No", "Tedarikçi Adı", "Malzeme Adı", "Miktar", "Birim Fiyat", "Tutar KDV Hariç"]
ESLEME = {"company_code": 0, "order_no": 1, "supplier_name": 2, "product_name": 3, "quantity": 4, "unit_price": 5,
          "amount_excl_tax": 6}


def _kayitlar(n=24, ters=False):
    out = []
    for i in range(n):
        m, f = (i % 5) + 1, 1000.0 + 10 * i
        if ters:                                   # miktar ile birim fiyat sütunu yer değiştirmiş dosya
            m, f = f, m
        out.append([f"Z0{1 + i % 2}", f"S-{1000 + i // 2}", f"Uyd Tedarik {i % 4} Ltd", f"Uyd Malzeme {i % 6}", m, f,
                    round(m * f, 2)])
    return out


def _csv(rows):
    return "\n".join(",".join(str(v) for v in r) for r in rows).encode("utf-8")


def _uygula(c, rows, ad="a.csv", **ek):
    data = {"data_type": "orders", "mapping_json": json.dumps(ESLEME)}
    data.update({k: str(v) for k, v in ek.items()})
    return c.post("/api/import/apply", files={"file": (ad, _csv(rows))}, data=data)


def _db():
    from app.database import get_db
    return get_db()


# ─── K6 ──────────────────────────────────────────────────────────────────────

def test_k6_bos_veritabaninda_kanit_yok_hata_degil(admin_client):
    r = admin_client.post("/api/import/preview", files={"file": ("a.csv", _csv([BASLIK] + _kayitlar()))}).json()
    assert r["tanima"]["kesisim"]["durum"] == "veri_yok"
    assert all(s["ortusme"] is None for s in r["tanima"]["sutunlar"])
    assert all(k["tur"] != "ortusme" for a in r["tanima"]["turler"]["orders"].values()
               for k in a.get("kanitlar") or [])


def test_k6_ortusme_siparis_no_tedarikci_adi_kanit_olur(admin_client):
    assert _uygula(admin_client, [BASLIK] + _kayitlar()).json()["ok"]
    # ikinci dosya: başlıklar anlamsız; değerler kayıtlı sipariş no ve tedarikçi adlarıyla örtüşüyor
    ikinci = [["Kolon1", "Sipariş No", "Kolon3", "Kolon4"]]
    for i in range(10):
        ikinci.append([f"Z0{1 + i % 2}", f"S-{1000 + 2 * i}", f"uyd tedarik {i % 4} ltd", f"Yeni Değer {i}"])
    r = admin_client.post("/api/import/preview", files={"file": ("b.csv", _csv(ikinci))}).json()
    t = r["tanima"]
    assert t["kesisim"]["durum"] == "tamam"
    s = {x["sutun"]: x["ortusme"] for x in t["sutunlar"]}
    assert s[0]["hedef"] == "firma_kodu" and (s[0]["sayi"], s[0]["toplam"], s[0]["oran"]) == (2, 2, 100)
    assert s[1]["hedef"] == "siparis_no" and s[1]["oran"] == 60 and s[1]["guclu"] is True   # S-1000..1018 (çift): 6'sı kayıtlı
    assert s[2]["hedef"] == "tedarikci_adi" and s[2]["oran"] == 100                    # büyük/küçük harf yok sayılır
    assert s[3] is None
    ono = t["turler"]["orders"]["order_no"]
    assert ono["sutun"] == 1
    k = [x for x in ono["kanitlar"] if x["tur"] == "ortusme"]
    assert len(k) == 1 and (k[0]["sayi"], k[0]["toplam"]) == (6, 10) and "sipariş numaraları" in k[0]["metin"]


def test_k6_turkce_harf_katlanmaz_ve_firma_yetkisi(admin_client):
    conn = _db()
    try:
        conn.execute("INSERT INTO main.companies(code, name) VALUES ('Z01','Uyd Firma 1'), ('Z02','Uyd Firma 2')")
        z1, z2 = [r[0] for r in conn.execute("SELECT id FROM companies ORDER BY code")]
        for i, ad in enumerate(["ÇAM UYD LTD", "ŞEN UYD AŞ", "IŞIK UYD"]):
            conn.execute("INSERT INTO suppliers(id, name) VALUES (?, ?)", (i + 1, ad))
        for i in range(4):
            conn.execute("INSERT INTO purchase_orders(order_no, company_id, supplier_id, source) VALUES (?,?,?,'SA')",
                         (f"P-{i}", z1, 1 + i % 3))
        conn.commit()
        basliklar = ["Ad", "No"]
        rows = [["CAM UYD LTD", "P-0"], ["SEN UYD AS", "P-1"], ["çam uyd limited", "P-2"], ["şen uyd a.ş.", "P-3"]]
        o, ozet = kesisim.hesapla(conn, basliklar, rows)
        assert ozet["durum"] == "tamam"
        assert (o[0]["tedarikci_adi"]["sayi"], o[0]["tedarikci_adi"]["toplam"]) == (2, 4)   # ASCII yazım eşleşmez
        assert o[1]["siparis_no"]["oran"] == 100
        o2, _ = kesisim.hesapla(conn, basliklar, rows, izinli=frozenset({z2}))
        assert o2 == {}                                      # yetkisiz firmanın kayıtları kanıt olmaz
        o3, _ = kesisim.hesapla(conn, basliklar, rows, izinli=frozenset())
        assert o3 == {}
    finally:
        conn.close()


def test_k6_aday_yok_adaylarina_alanin_hedefi_islenir():
    tanima = {"sutunlar": [{"sutun": 0, "ortusme": None}, {"sutun": 1, "ortusme": None}],
              "turler": {"orders": {"supplier_name": {"sutun": None, "kademe": "ADAY_YOK", "kanitlar": [],
                                                         "adaylar": [{"sutun": 0, "ortusme": None},
                                                                     {"sutun": 1, "ortusme": None}]}}}}
    h0 = {"hedef": "tedarikci_adi", "oran": 61, "sayi": 61, "toplam": 100, "metin": "m0", "guclu": True}
    h1 = {"hedef": "tedarikci_adi", "oran": 58, "sayi": 58, "toplam": 100, "metin": "m1", "guclu": False}
    kesisim.uygula(tanima, {0: {"tedarikci_adi": h0}, 1: {"tedarikci_adi": h1}}, {"durum": "tamam"})
    ad = tanima["turler"]["orders"]["supplier_name"]
    assert [a["ortusme"]["oran"] for a in ad["adaylar"]] == [61, 58]
    assert ad["kademe"] == "ADAY_YOK" and ad["kanitlar"] == []       # kanıt kararı DEĞİŞTİRMEZ
    assert tanima["sutunlar"][0]["ortusme"]["oran"] == 61


# ─── K9 ──────────────────────────────────────────────────────────────────────

def test_k9_karsilastir_esik_ve_yer_degistirme_metni():
    onceki = {"run_id": 7, "ts": "t", "olculer": {"ort_birim_fiyat": 100.0, "ort_miktar": 50.0, "toplam_tutar": 1000.0,
                                                   "kalem": 10}}
    k = kapi_svc.karsilastir(onceki, {"ort_birim_fiyat": 990.0, "ort_miktar": 5.0, "toplam_tutar": 1000.0,
                                      "kalem": 10})
    assert k["uyarilar"][0]["olcu"] == "ort_miktar" and k["uyarilar"][0]["oran"] == 0.1          # 1/10 → uyarı
    assert all(u["olcu"] != "ort_birim_fiyat" for u in k["uyarilar"])                            # 9,9× → uyarı yok
    k = kapi_svc.karsilastir(onceki, {"ort_birim_fiyat": 3800.0, "ort_miktar": 1.3, "toplam_tutar": 1045.0,
                                      "kalem": 10})
    bf = next(u for u in k["uyarilar"] if u["olcu"] == "ort_birim_fiyat")
    assert bf["oran"] == 38 and "38× arttı" in bf["metin"] and "yer değiştirmiş" in bf["metin"]
    k = kapi_svc.karsilastir(None, {"kalem": 3}, {"esit": False, "uyari": "tutmuyor", "sutunlar": [
        {"esit": False, "dosya_toplami": 1.0, "kayit_toplami": 5.0}]})
    assert k["onceki_run_id"] is None and k["metin"].startswith(kapi_svc.YOK_METNI)
    assert [u["olcu"] for u in k["uyarilar"]] == ["kontrol_toplami"]
    k = kapi_svc.karsilastir({"run_id": 1, "ts": "t", "olculer": {"ort_miktar": 0.0, "kalem": 0}},
                             {"ort_miktar": 3.0, "kalem": 4, "ort_birim_fiyat": None})
    u = next(u for u in k["uyarilar"] if u["olcu"] == "ort_miktar")      # sıfır taban: oran yok, çökme yok, uyarı var
    assert u["oran"] is None and "sıfırdan büyüdü" in u["metin"]


def _profil(c, ad="Uyd Profil"):
    assert c.post("/api/settings/templates", json={"name": ad, "data_type": "orders",
                                                   "mapping": {"order_no": "Sipariş No"}}).status_code == 200
    return {t["name"]: t["id"] for t in c.get("/api/settings/templates").json()}[ad]


def test_k9_profilsiz_karsilastirma_yok_kayit_bicimi_degismez(admin_client):
    ilk = [BASLIK] + _kayitlar()
    s = _uygula(admin_client, ilk).json()
    assert s["ok"] and s["kapi"]["metin"].startswith(kapi_svc.YOK_METNI)   # 17A: "yapılamadı" notu eklenebilir
    k = _uygula(admin_client, [BASLIK] + _kayitlar(ters=True), dry_run="true").json()["kapi"]
    assert k["onceki_run_id"] is None                                      # profil yok → karşılaştırma yok
    assert not [u for u in k["uyarilar"] if u["olcu"] in {o[0] for o in kapi_svc.OLCULER}]
    # 17E K2: profilsiz yer değişimini satır düzeyi kanıt (ürün içi kararlılık + DB geçmişi) yakalar — bilinçli fark
    assert {u["olcu"] for u in k["uyarilar"]} == {"miktar_fiyat_kararliligi", "miktar_fiyat_gecmisi"}
    conn = _db()
    try:
        e = json.loads(conn.execute("SELECT esleme FROM import_runs WHERE id=?", (s["import_run_id"],)).fetchone()[0])
    finally:
        conn.close()
    assert "kapi_olculeri" not in e and "sablon_id" not in e


def test_k9_once_dene_kapi_gerekce_zorunlu_ve_denetime_yazilir(admin_client):
    sid = _profil(admin_client)
    ilk = [BASLIK] + _kayitlar()
    k0 = _uygula(admin_client, ilk, dry_run="true", sablon_id=sid).json()["kapi"]
    assert k0["onceki_run_id"] is None and k0["metin"].startswith(kapi_svc.YOK_METNI) and k0["uyarilar"] == []
    s = _uygula(admin_client, ilk, sablon_id=sid).json()
    assert s["ok"] and s["kapi"]["uyarilar"] == []
    run1 = s["import_run_id"]
    # aynı profil, miktar ile birim fiyat sütunu yer değiştirmiş
    ters = [BASLIK] + _kayitlar(ters=True)
    kuru = _uygula(admin_client, ters, "b.csv", dry_run="true", sablon_id=sid).json()
    k = kuru["kapi"]
    assert k["onceki_run_id"] == run1 and k["gerekce_gerekli"] is True
    bf = next(u for u in k["uyarilar"] if u["olcu"] == "ort_birim_fiyat")
    assert bf["oran"] < 0.1 and set(bf) >= {"olcu", "onceki", "simdi", "oran", "metin"}
    assert "yer değiştirmiş" in bf["metin"]
    conn = _db()
    try:
        once = (conn.execute("SELECT COUNT(*) FROM import_runs WHERE dry_run=0").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='ice_aktarma'").fetchone()[0],
                conn.execute("SELECT SUM(unit_price) FROM order_items").fetchone()[0])
    finally:
        conn.close()
    r = _uygula(admin_client, ters, "b.csv", sablon_id=sid)                   # gerekçesiz gerçek uygulama
    assert r.status_code == 400 and "gerekçe" in r.json()["detail"]["mesaj"]
    r = _uygula(admin_client, ters, "b.csv", sablon_id=sid, gerekce="   ")
    assert r.status_code == 400
    conn = _db()
    try:
        sonra = (conn.execute("SELECT COUNT(*) FROM import_runs WHERE dry_run=0").fetchone()[0],
                 conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='ice_aktarma'").fetchone()[0],
                 conn.execute("SELECT SUM(unit_price) FROM order_items").fetchone()[0])
    finally:
        conn.close()
    assert sonra == once                                                    # hiçbir şey yazılmadı
    s = _uygula(admin_client, ters, "b.csv", sablon_id=sid, gerekce="Uyd gerekçe: tedarikçi birim değiştirdi").json()
    assert s["ok"] and s["kapi"]["uyarilar"]
    conn = _db()
    try:
        d = json.loads(conn.execute("SELECT detail FROM audit_log WHERE action='ice_aktarma' ORDER BY id DESC"
                                    ).fetchone()[0])
        e = json.loads(conn.execute("SELECT esleme FROM import_runs WHERE id=?", (s["import_run_id"],)).fetchone()[0])
    finally:
        conn.close()
    assert d["kapi_gerekce"] == "Uyd gerekçe: tedarikçi birim değiştirdi"
    assert d["kapi_onceki_run_id"] == run1 and any("birim fiyat" in m for m in d["kapi_uyarilari"])
    assert e["kapi_olculeri"]["kalem"] == 24 and e["sablon_id"] == sid


def test_k9_profil_sablon_id_ile_ayrilir(admin_client):
    esleme = {"order_no": "Sipariş No"}
    for ad in ("Uyd P1", "Uyd P2"):
        assert admin_client.post("/api/settings/templates", json={"name": ad, "data_type": "orders",
                                                                  "mapping": esleme}).status_code == 200
    sid = {t["name"]: t["id"] for t in admin_client.get("/api/settings/templates").json()}
    assert _uygula(admin_client, [BASLIK] + _kayitlar(), sablon_id=sid["Uyd P1"]).json()["ok"]
    ters = [BASLIK] + _kayitlar(ters=True)
    k = _uygula(admin_client, ters, dry_run="true", sablon_id=sid["Uyd P2"]).json()["kapi"]
    assert k["onceki_run_id"] is None                       # başka profilin yüklemesiyle karşılaştırılmaz
    k = _uygula(admin_client, ters, dry_run="true", sablon_id=sid["Uyd P1"]).json()["kapi"]
    assert k["onceki_run_id"] is not None and k["uyarilar"]


def test_k9_kontrol_toplami_esitsizligi_profil_olmadan_uyari(admin_client, tmp_path):
    rows = [list(BASLIK)] + _kayitlar(6) + [[None, None, None, "GENEL TOPLAM", None, None, 1.0]]
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    yol = tmp_path / "t.xlsx"
    wb.save(yol)
    data = {"data_type": "orders", "mapping_json": json.dumps(ESLEME), "dry_run": "true",
            "ayikla_json": json.dumps([7])}
    k = admin_client.post("/api/import/apply", files={"file": ("t.xlsx", yol.read_bytes())}, data=data).json()["kapi"]
    assert k["onceki_run_id"] is None and [u["olcu"] for u in k["uyarilar"]] == ["kontrol_toplami"]
    data["dry_run"] = "false"
    r = admin_client.post("/api/import/apply", files={"file": ("t.xlsx", yol.read_bytes())}, data=data)
    assert r.status_code == 400


def test_k9_pano_uygulamasi_da_kapidan_gecer(admin_client):
    metin = "\n".join("\t".join(str(v) for v in r) for r in [BASLIK] + _kayitlar())
    govde = {"metin": metin, "ilk_satir_baslik": True, "data_type": "orders", "mapping": ESLEME,
             "binlik_nokta": False, "sablon_id": _profil(admin_client)}
    assert admin_client.post("/api/import/paste/apply", json=govde).json()["ok"]
    ters = "\n".join("\t".join(str(v) for v in r) for r in [BASLIK] + _kayitlar(ters=True))
    r = admin_client.post("/api/import/paste/apply", json=dict(govde, metin=ters))
    assert r.status_code == 400
    s = admin_client.post("/api/import/paste/apply", json=dict(govde, metin=ters, gerekce="Uyd gerekçe")).json()
    assert s["ok"] and s["kapi"]["uyarilar"]


def test_parola_korumali_dosya_nedeniyle_reddedilir(admin_client):
    cfb = bytes.fromhex("D0CF11E0A1B11AE1") + bytes(504) + "EncryptionInfo".encode("utf-16-le")
    r = admin_client.post("/api/import/preview", files={"file": ("gizli.xlsx", cfb)})
    assert r.status_code == 400 and "parola korumalı" in r.json()["detail"]
    r = admin_client.post("/api/import/preview", files={"file": ("gizli.xls", cfb)})
    assert r.status_code == 400 and "parola korumalı" in r.json()["detail"]
    r = admin_client.post("/api/import/preview", files={"file": ("duz.csv", _csv([BASLIK] + _kayitlar(3)))})
    assert r.status_code == 200
