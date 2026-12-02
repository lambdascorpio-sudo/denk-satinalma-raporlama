"""Tur 63-K — DOGRULAMA-63-SON B1 + Ş1 kalıcı testleri.

B1 (YÜKSEK): not gizli raporda tanımın `haric.satirlar`ı (açıklama, ürün adı, kim, kim_id) sahip/yönetici DIŞINDAKİ
   okuyucuya HİÇBİR uçtan dönmez. Tek tek uç değil GENEL TARAMA: uygulamanın TÜM GET uçları alıcı gözüyle gezilir
   (yol parametreleri bu raporun / gelen kaydının / zamanlamanın kimliğiyle doldurulur) ve yanıtta (JSON / metin / xlsx
   hücreleri) gizli açıklama aranır; JSON'da ayrıca not_gizli işaretli her `haric` bloğunda `satirlar` olmamalı.
Ş1: çıkarmanın `kim`i görünen addır; görünen ad boşsa KULLANICI ADI (giriş kimliği) değil nötr metin yazılır.
Veriler UYDURMA (tohum test_t63f_haric_tutma)."""
import io
import json
import re
import sqlite3

import openpyxl

from tests.test_t63f_haric_tutma import EPAL, URUN_TANIM, _calis, _govde, _rapor, kur  # noqa: F401 (kur = fikstür)

GIZLI = "GIZLI-63K-aciklama: yillik anlasma depozito farki"


def _gizli_bloklar(x, yol="$"):
    """not_gizli işaretli olup `satirlar` taşıyan her blok (yol listesi)."""
    out = []
    if isinstance(x, dict):
        if x.get("not_gizli") is True and x.get("satirlar"):
            out.append(yol)
        for k, v in x.items():
            out += _gizli_bloklar(v, f"{yol}.{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            out += _gizli_bloklar(v, f"{yol}[{i}]")
    return out


def _metin(r) -> str:
    tur = r.headers.get("content-type", "")
    if "spreadsheetml" in tur:
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        return " ".join(str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row
                        if c.value is not None)
    if tur.startswith("application/json") or tur.startswith("text/"):
        return r.text
    return ""


def _kur_gizli(kur):
    a = kur["admin"]
    rid = _rapor(a, URUN_TANIM, ad="gizli notlu 63k", shared=True)
    assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL], aciklama=GIZLI)).status_code == 200
    assert a.put(f"/api/raporlar/{rid}/haric/not", json={"gizli": True}).status_code == 200
    z = a.post("/api/raporlar/zamanlamalar", json={
        "rapor_id": rid, "siklik": "gunluk", "saat": "08:00", "kayan_donem": "tum", "bicim": "xlsx",
        "alicilar": [{"tur": "kullanici", "id": kur["ids"]["can"]}, {"tur": "kullanici", "id": kur["ids"]["murat"]}],
        "simdi_gonder": True})
    assert z.status_code == 200, z.text
    return rid, z.json().get("id")


def _gelen_id(c):
    g = c.get("/api/raporlar/gelen").json()
    kayitlar = g["kayitlar"] if isinstance(g, dict) else g
    return kayitlar[0]["id"] if kayitlar else None


def _get_uclari():
    from app.main import app
    for r in app.routes:
        if "GET" in (getattr(r, "methods", None) or ()) and r.path.startswith("/api"):
            yield r.path


def test_B1_gizli_not_tanimi_hicbir_get_ucundan_aliciya_sizmaz(kur):
    rid, zid = _kur_gizli(kur)
    a = kur["admin"]
    # pozitif kontrol: sahip/yönetici tanımda ayrıntıyı görür (kırpma okuyana göre, veri silinmez)
    sahip = next(r for r in a.get("/api/raporlar").json() if r["id"] == rid)
    assert [s["aciklama"] for s in sahip["tanim"]["haric"]["satirlar"]] == [GIZLI]
    for ad in ("can", "murat"):
        c = kur[ad]
        gid = _gelen_id(c)
        assert gid is not None, f"{ad}: gelen kaydı yok (tarama eksik kalır)"
        doldur = {"rapor_id": rid, "id": rid, "gelen_id": gid, "zamanlama_id": zid}
        sizan, gezilen = [], 0
        for yol in _get_uclari():
            adlar = re.findall(r"{(\w+)(?::\w+)?}", yol)
            if any(p not in doldur for p in adlar):
                continue
            url = re.sub(r"{(\w+)(?::\w+)?}", lambda m: str(doldur[m.group(1)]), yol)
            try:
                r = c.get(url, params={"rapor_id": rid})
            except Exception:                      # uç kendi hatasını verir; sızıntı yanıtta aranır
                continue
            gezilen += 1
            m = _metin(r)
            if GIZLI in m or "yillik anlasma depozito" in m:
                sizan.append((url, "açıklama"))
            if "json" in r.headers.get("content-type", ""):
                try:
                    b = _gizli_bloklar(r.json())
                except ValueError:
                    b = []
                if b:
                    sizan.append((url, b))
        assert gezilen > 50, gezilen
        assert not sizan, f"{ad}: gizli not ayrıntısı sızdı: {sizan}"
    # tek rapor (liste ucu) alıcıda: rozet bilgisi kalır, satırlar yok
    v = next(r for r in kur["can"].get("/api/raporlar").json() if r["id"] == rid)
    assert v["tanim"]["haric"]["not_gizli"] is True and "satirlar" not in v["tanim"]["haric"]
    assert _calis(kur["can"], rid)["haric"]["rozet"] == "1 satır çıkarıldı"     # hesap kırpmadan etkilenmez


def test_S1_kim_gorunen_ad_bossa_kullanici_adi_degil_notr_metin(kur):
    a = kur["admin"]
    c = sqlite3.connect(kur["db"])
    c.execute("UPDATE users SET display_name = NULL WHERE username = 'admin'")
    c.commit()
    c.close()
    rid = _rapor(a, URUN_TANIM, ad="s1 63k", shared=True)
    assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL])).status_code == 200
    s = _calis(kur["can"], rid)["haric"]["satirlar"][0]
    assert s["kim"] == "adı girilmemiş kullanıcı", s
    assert "admin" not in json.dumps(s, ensure_ascii=False)
    # görünen ad girilince o yazılır
    c = sqlite3.connect(kur["db"])
    c.execute("UPDATE users SET display_name = 'Ayse Yilmaz' WHERE username = 'admin'")
    c.commit()
    c.close()
    rid2 = _rapor(a, URUN_TANIM, ad="s1b 63k", shared=True)
    assert a.post(f"/api/raporlar/{rid2}/haric", json=_govde("urun", [EPAL])).status_code == 200
    assert _calis(kur["can"], rid2)["haric"]["satirlar"][0]["kim"] == "Ayse Yilmaz"
