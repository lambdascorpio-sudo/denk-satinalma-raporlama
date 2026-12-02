"""Tur 84: "Excel + PDF" (bicim="ikisi") zamanlaması uçtan uca: alıcının kutusunda dosyalı kayıt, uç dosyayı verir; Excel
yetkisi olmayan alıcıda dosya yok ve neden yazılı (yetki gevşetilmez). Uydurma fikstür."""
import test_firma_yetki_detektor as FD
from app import yetki_profili as YP
from tests.test_r3_paylasim_zamanlama import TANIM, _istemci, _kullanici, _profil
from tests.test_t60b_gozuyle_bak import r3  # noqa: F401  (fikstür)


def _gonder(a, uids, bicim):
    rid = a.post("/api/raporlar", json={"name": f"Excel PDF {bicim}", "tanim": TANIM}).json()["id"]
    r = a.post("/api/raporlar/zamanlamalar", json={
        "rapor_id": rid, "siklik": "aylik", "gun": 28, "saat": "08:00", "kayan_donem": "sabit", "simdi_gonder": True,
        "bicim": bicim, "alicilar": [{"tur": "kullanici", "id": u} for u in uids]})
    assert r.status_code == 200, r.text
    return r.json()


def _kayit(c):
    k = c.get("/api/raporlar/gelen").json()["kayitlar"]
    assert len(k) == 1, k
    return k[0]


def test_ikisi_kayitta_dosya_var_uc_veriyor(r3):
    a, uid, ayse = r3["admin"], r3["ids"]["ayse"], r3["ayse"]
    _gonder(a, [uid], "ikisi")
    g = _kayit(ayse)
    assert g["dosya"] is True
    d = ayse.get(f"/api/raporlar/gelen/{g['id']}/dosya")
    assert d.status_code == 200, d.text
    assert d.content[:2] == b"PK"           # xlsx (zip)


def test_excel_yetkisi_olmayan_aliciya_dosya_yok_neden_yazili(r3):
    a = r3["admin"]
    ekranlar = YP.IZLEYICI_EKRANLARI - {"export.excel"}
    uid = _kullanici(a, "veli", _profil(a, "Excelsiz", [FD.A], ekranlar))
    veli = _istemci("veli", "Veli-Sifre-2026")
    _gonder(a, [uid], "ikisi")
    g = _kayit(veli)
    assert g["dosya"] is False
    tam = veli.get(f"/api/raporlar/gelen/{g['id']}").json()
    assert tam["ozet"]["dosya_notu"] == "Excel indirme yetkiniz yok — dosya eklenmedi"
    assert veli.get(f"/api/raporlar/gelen/{g['id']}/dosya").status_code in (403, 404)


def test_yalniz_pdf_dosya_uretmez(r3):
    a, uid, ayse = r3["admin"], r3["ids"]["ayse"], r3["ayse"]
    _gonder(a, [uid], "pdf")
    assert _kayit(ayse)["dosya"] is False
