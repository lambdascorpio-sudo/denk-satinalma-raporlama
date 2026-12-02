"""Tur 18G — DENETİM-18 taze göz bulgularının düzeltmesi (içe aktarma AĞIR yüzeyi + yedek adı). Uydurma fixture.

1) Pakette aynı veri türü + ortak firmaya birden çok "tümünü yaz" (replace) → 400 (kuru dahil), hiçbir şey yazılmaz;
   farklı firma kapsamlı replace'ler serbest.
2) 0 kayıt yazan kaynak `durum: tamam` DEĞİL → `tamam_uyarili` + kaynakta `uyari`, üstte `uyarilar`.
3) Eşlemede aralık dışı sütun (negatif / dosyada olmayan) → 400 + Türkçe (eskiden negatif 500), paket ve tek dosya.
4) Yedek adı sonda satır sonu taşıyorsa geçersiz (`$` → `\\Z`).
"""
import json
import os

from app.services import backup as backup_svc
from tests.test_ice_aktarma import ORDERS_HEADERS, ORDERS_MAPPING, _xlsx_bytes
from tests.test_t18c_toplu_ice_aktarma import (H_SIP, H_TAL, _canias, _geri_al, _k, _kitap, _onayli, _paket, _runs,
                                               _say, _sip, _tal, _uygula)


def _sip_firma(n, onek, firma):
    return [[f"{onek}-{i}", firma, f"Uyd Tedarik {i % 3} Ltd. Şti.", f"Uyd Parça {i}", f"UP-{i:03d}", "05.01.2026",
             i + 1, 10.0, 10.0 * (i + 1), "TRY"] for i in range(n)]


def _iki_siparis(firma_a="01", firma_b="01"):
    return (("a.xlsx", _kitap([("S", [H_SIP] + _sip_firma(4, "UYD-A", firma_a))])),
            ("b.xlsx", _kitap([("S", [H_SIP] + _sip_firma(3, "UYD-B", firma_b))])))


def _replace_istek(pj):
    return _onayli(pj, _k(pj, "a.xlsx", "S")["kaynak"], _k(pj, "b.xlsx", "S")["kaynak"], mode="replace",
                   replace_onay=True)


# ── 1) Aynı tür + ortak firma: iki replace REDDEDİLİR ─────────────────────────────────────────────────────────────

def test_ayni_firmaya_iki_replace_reddedilir_kuru_ve_gercek(admin_client, db_path):
    # önceden firma 01'de 2 sipariş (denetim senaryosu: onaylanan silme 2, gerçekleşen 4 olurdu)
    on = _paket(admin_client, ("on.xlsx", _kitap([("S", [H_SIP] + _sip_firma(2, "UYD-O", "01"))])))
    assert _uygula(admin_client, on, _onayli(on, on["kaynaklar"][0]["kaynak"]))["durum"] == "tamam"
    once = _runs(db_path)
    pj = _paket(admin_client, *_iki_siparis("01", "1"))          # "1" = "01" (kimlik anahtarı)
    for kuru in (True, False):
        j = _uygula(admin_client, pj, _replace_istek(pj), dry_run=kuru, durum=400)
        d = j["detail"]
        assert "a.xlsx" in d["mesaj"] and "b.xlsx" in d["mesaj"] and "01" in d["mesaj"], d
        assert "birleştirin" in d["mesaj"] and "ekle/güncelle" in d["mesaj"]
        assert d["cakismalar"][0]["veri_turu"] == "orders"
        assert [x["dosya"] for x in d["cakismalar"][0]["kaynaklar"]] == ["a.xlsx", "b.xlsx"]
    assert _runs(db_path) == once                                 # kuru çalıştırma kaydı da yazılmadı
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 2
    # biri ekle/güncelle → serbest; replace yalnız kendi firmasını siler
    istek = _replace_istek(pj)
    istek[1]["mode"] = "merge"
    j = _uygula(admin_client, pj, istek)
    assert j["durum"] == "tamam", j
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 7          # 2 silindi, 4 + 3 yazıldı


def test_farkli_firma_replace_serbest(admin_client, db_path):
    pj = _paket(admin_client, *_iki_siparis("01", "02"))
    kuru = _uygula(admin_client, pj, _replace_istek(pj), dry_run=True)
    assert kuru["ok"] and kuru["durum"] == "tamam"
    j = _uygula(admin_client, pj, _replace_istek(pj))
    assert j["ok"] and j["durum"] == "tamam", j
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 7


def test_farkli_tur_ayni_firma_replace_serbest(admin_client, db_path):
    pj = _paket(admin_client, ("canias.xlsx", _canias()))
    kids = [k["kaynak"] for k in pj["kaynaklar"] if k["durum"] == "hazir"]
    j = _uygula(admin_client, pj, _onayli(pj, *kids, mode="replace", replace_onay=True))
    assert j["ok"] and j["durum"] == "tamam", j


# ── 2) 0 kayıt yazan kaynak: tamam_uyarili ────────────────────────────────────────────────────────────────────────

def _bozuk_talep():
    """Talep düzeninde ama zorunlu alanlar (talep no, firma kodu) BOŞ — hiçbir satır kayda dönemez."""
    return _kitap([("T", [H_TAL] + [[None, None] + r[2:] for r in _tal()])])


def test_sifir_kayit_kaynak_tamam_uyarili(admin_client, db_path):
    pj = _paket(admin_client, ("s.xlsx", _kitap([("S", [H_SIP] + _sip())])),
                ("t.xlsx", _kitap([("T", [H_TAL] + _tal())])), ("bozuk.xlsx", _bozuk_talep()))
    s, t, b = (_k(pj, f, "S" if f == "s.xlsx" else "T") for f in ("s.xlsx", "t.xlsx", "bozuk.xlsx"))
    istek = _onayli(pj, s["kaynak"], t["kaynak"])
    istek.append({"kaynak": b["kaynak"], "veri_turu": "requisitions", "mapping": t["esleme"]["mapping"],
                  "gerekce": "uydurma test"})
    for kuru in (True, False):
        j = _uygula(admin_client, pj, istek, dry_run=kuru)
        assert j["ok"] is True and j["durum"] == "tamam_uyarili", j
        uy = {x["kaynak"]: x["uyari"] for x in j["kaynaklar"]}
        assert uy[s["kaynak"]] is None and uy[t["kaynak"]] is None
        assert uy[b["kaynak"]].startswith("uyarı: 0 kayıt " + ("yazılacak" if kuru else "yazıldı")), uy
        assert j["uyarilar"] == [{"kaynak": b["kaynak"], "metin": uy[b["kaynak"]]}]
        assert b["kaynak"] in j["metin"]
    # ikinci kaynak bozuk içerikle (monkeypatch'siz): ilk kaynaklar yazıldı, bozuk kaynak 0; geri alma tek tek çalışır
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 12
    run = {x["kaynak"]: x["import_run_id"] for x in j["kaynaklar"]}
    # Tur 53 R5 (BİLEREK değişti): yalnız son yükleme geri alınır. 0 kayıt yazan bozuk kaynak (en yeni kayıt) "son
    # yükleme" sayılmaz — veri yazan son kaynak (t) geri alınır; daha eskisi (s) 409
    assert run[b["kaynak"]] > run[t["kaynak"]] > run[s["kaynak"]]
    r = admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": run[s["kaynak"]]})
    assert r.status_code == 409 and f"#{run[t['kaynak']]}" in r.json()["detail"]
    _geri_al(admin_client, run[t["kaynak"]])
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 12


def test_hepsi_yazdiysa_tamam_ve_uyarilar_bos(admin_client):
    pj = _paket(admin_client, ("canias.xlsx", _canias()))
    kids = [k["kaynak"] for k in pj["kaynaklar"] if k["durum"] == "hazir"]
    j = _uygula(admin_client, pj, _onayli(pj, *kids))
    assert j["durum"] == "tamam" and j["uyarilar"] == [] and all(x["uyari"] is None for x in j["kaynaklar"])


# ── 3) Eşlemede aralık dışı sütun: 400 + Türkçe (paket + tek dosya) ──────────────────────────────────────────────

def _post_apply(c, mapping, dry_run=True):
    veri = _xlsx_bytes(ORDERS_HEADERS, [[f"P{i}", "01", "Tedarikçi A", "Ürün A", "05.01.2026", "10.01.2026", 100, 5]
                                        for i in range(3)])
    return c.post("/api/import/apply", files={"file": ("veri.xlsx", veri, "application/vnd.openxmlformats-"
                                                                           "officedocument.spreadsheetml.sheet")},
                  data={"data_type": "orders", "mapping_json": json.dumps(mapping), "mode": "merge",
                        "dry_run": "true" if dry_run else "false", "header_row": "0", "gerekce": "uydurma"})


def test_tek_dosya_negatif_ve_disarida_sutun_400(admin_client, db_path):
    once = _runs(db_path)
    for kuru in (True, False):
        r = _post_apply(admin_client, dict(ORDERS_MAPPING, quantity=-7), dry_run=kuru)
        assert r.status_code == 400, r.text
        assert "sütun numarası -7" in r.json()["detail"]["mesaj"] and r.json()["detail"]["alan"] == "quantity"
        r = _post_apply(admin_client, dict(ORDERS_MAPPING, quantity=50), dry_run=kuru)
        assert r.status_code == 400, r.text
        assert "51. sütuna" in r.json()["detail"]["mesaj"] and r.json()["detail"]["sutun_sayisi"] == 8
    assert _runs(db_path) == once
    assert _post_apply(admin_client, ORDERS_MAPPING).status_code == 200         # geçerli eşleme etkilenmedi


def test_paket_negatif_ve_disarida_sutun_400(admin_client, db_path):
    pj = _paket(admin_client, ("canias.xlsx", _canias()))
    kids = [k["kaynak"] for k in pj["kaynaklar"] if k["durum"] == "hazir"]
    once = _runs(db_path)
    for deger, parca in ((-7, "sütun numarası -7"), (99, "100. sütuna")):
        for kuru in (True, False):
            istek = _onayli(pj, *kids)
            istek[0]["mapping"] = dict(istek[0]["mapping"], quantity=deger)
            r = admin_client.post(f"/api/import/paket/{pj['paket']}/uygula",
                                  json={"kaynaklar": istek, "dry_run": kuru})
            assert r.status_code == 400, r.text
            assert parca in r.json()["detail"]["mesaj"] and r.json()["detail"]["kaynak"] == kids[0]
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 0
    assert _runs(db_path) == once                                  # kuru çalıştırma kaydı da yazılmadı


# ── 4) Yedek adı: sonda satır sonu geçersiz ───────────────────────────────────────────────────────────────────────

def test_yedek_adi_sonda_satir_sonu_400(admin_client, db_path):
    eski = backup_svc.create_backup("elle")["name"]
    backup_svc.create_backup("elle")
    assert backup_svc._parse(eski) is not None and backup_svc._parse(eski + "\n") is None
    r = admin_client.delete(f"/api/settings/backups/{eski}%0a")
    assert r.status_code == 400, r.text
    assert os.path.exists(os.path.join(os.path.dirname(db_path), "yedekler", eski))


# ── Ek (KAPI): paket uygulamasında yükleme modu doğrulanır ───────────────────────────────────────────────────────

def test_paket_gecersiz_mod_400(admin_client, db_path):
    pj = _paket(admin_client, ("canias.xlsx", _canias()))
    kids = [k["kaynak"] for k in pj["kaynaklar"] if k["durum"] == "hazir"]
    once = _runs(db_path)
    for kuru in (True, False):
        for mod in ("sil", "REPLACE", ""):
            istek = _onayli(pj, *kids)
            istek[-1]["mode"] = mod
            j = _uygula(admin_client, pj, istek, dry_run=kuru, durum=400)
            d = j["detail"]
            assert d["alan"] == "mode" and d["kaynak"] == kids[-1] and "Geçersiz yükleme modu" in d["mesaj"], d
    assert _runs(db_path) == once and _say(db_path, "SELECT count(*) FROM purchase_orders") == 0
    assert _uygula(admin_client, pj, _onayli(pj, *kids, mode="merge"), dry_run=True)["ok"]


# ── Ek 2 (DENETİM-18B B1): aynı tür + firma, istekte önce ekle/güncelle sonra tümünü yaz ───────────────────────────

def test_merge_sonra_replace_tur_icinde_replace_once_uygulanir(admin_client, db_path):
    on = _paket(admin_client, ("on.xlsx", _kitap([("S", [H_SIP] + _sip_firma(2, "UYD-O", "01"))])))
    assert _uygula(admin_client, on, _onayli(on, on["kaynaklar"][0]["kaynak"]))["durum"] == "tamam"
    pj = _paket(admin_client, *_iki_siparis("01", "01"))
    a, b = _k(pj, "a.xlsx", "S")["kaynak"], _k(pj, "b.xlsx", "S")["kaynak"]
    istek = _onayli(pj, a) + _onayli(pj, b, mode="replace", replace_onay=True)       # istek: merge, sonra replace
    kuru = _uygula(admin_client, pj, istek, dry_run=True)
    gercek = _uygula(admin_client, pj, istek)
    for j in (kuru, gercek):
        assert j["sira"] == [b, a], j["sira"]                       # tür içinde tümünü yaz ÖNCE (yanıtta görünür)
        assert [x["mode"] for x in j["kaynaklar"]] == ["replace", "merge"]
        assert "tümünü yaz" in j["sira_kurali"]
    sil = [x["replace_kapsami"]["kayit_silinen"] for j in (kuru, gercek) for x in j["kaynaklar"] if x["mode"] == "replace"]
    assert sil == [2, 2], sil                                       # onaylanan silme = gerçekleşen silme
    assert gercek["durum"] == "tamam"
    assert _say(db_path, "SELECT count(*) FROM purchase_orders WHERE order_no LIKE 'UYD-A-%'") == 4   # ilk dosya duruyor
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 7
