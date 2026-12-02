"""Tur 62-A5 (RAPOR-62A4 kapsam dışı #1): Denetim kaydı "Sonuç" süzgeci — başarısız YALNIZ gerçekten başarısızı getirir,
"tamamlanmadı" (sonucu henüz yazılmamış: `asama: basliyor` / Şimdi gönder `durum: suruyor`) ayrı seçenektir. Liste ucu
her satıra sunucunun sonucunu (`sonuc`) yazar; süzgeç, değer listesi ve katalog sayımı AYNI tanımı (denetim_sonuc_sql)
kullanır. Fixture UYDURMA."""
import sqlite3

import pytest

from app.routers.settings_ import denetim_sonuc_sql

# (hedef, ok, detail, beklenen sonuç) — web/src/test/t62a5-denetim-sonuc.test.ts aynı tabloyu ekran tanımına sorar
DURUMLAR = [
    ("s-1", 1, '{"asama": "basliyor"}', "basarili"),        # ok=1 her zaman başarılı
    ("s-2", 0, '{"asama": "basliyor"}', "tamamlanmadi"),
    ("s-3", 0, '{"durum": "suruyor", "vade": "x"}', "tamamlanmadi"),
    ("s-4", 0, '{"durum": "hata"}', "basarisiz"),
    ("s-5", 0, '{"neden": "yanlış şifre"}', "basarisiz"),
    ("s-6", 0, None, "basarisiz"),
    ("s-7", 0, "bozuk {json", "basarisiz"),                  # geçersiz JSON süzgeci düşürmez
    ("s-8", 0, '["basliyor"]', "basarisiz"),
    ("s-9", 1, None, "basarili"),
]


@pytest.fixture
def denetim(admin_client, db_path):
    c = sqlite3.connect(db_path)
    try:
        c.execute("DELETE FROM audit_log")
        c.executemany("INSERT INTO audit_log(username, action, target, ok, detail) VALUES ('uyd_s', 'uyd_eylem', ?,?,?)",
                      [(h, ok, d) for h, ok, d, _ in DURUMLAR])
        c.commit()
    finally:
        c.close()
    return admin_client


def _hedefler(a, **params):
    r = a.get("/api/settings/denetim", params={"kullanici": "uyd_s", "boyut": 500, **params})
    assert r.status_code == 200, r.text
    return sorted(k["target"] for k in r.json()["kayitlar"])


def _bekl(sonuc):
    return sorted(h for h, _ok, _d, s in DURUMLAR if s == sonuc)


def test_her_satir_sunucu_sonucunu_tasir(denetim):
    k = denetim.get("/api/settings/denetim", params={"kullanici": "uyd_s", "boyut": 500}).json()["kayitlar"]
    assert {x["target"]: x["sonuc"] for x in k} == {h: s for h, _ok, _d, s in DURUMLAR}


@pytest.mark.parametrize("sonuc", ["basarili", "basarisiz", "tamamlanmadi"])
def test_sonuc_suzgeci_tek_tanim(denetim, sonuc):
    assert _hedefler(denetim, sonuc=sonuc) == _bekl(sonuc)


def test_eski_basarili_parametresi_ayni_tanim(denetim):
    """basarili=false artık "tamamlanmadı" satırlarını getirmez (RAPOR-62A4 bulgusu)."""
    assert _hedefler(denetim, basarili="false") == _bekl("basarisiz")
    assert _hedefler(denetim, basarili="true") == _bekl("basarili")


def test_bilinmeyen_sonuc_422(denetim):
    assert denetim.get("/api/settings/denetim", params={"sonuc": "belki"}).status_code == 422


def test_deger_listesi_ve_katalog_ayni_suzgeci_izler(denetim):
    """Değer listesi sayıları tablodaki satırlarla aynı kapsam: sonuc=tamamlanmadi → yalnız 2 satır."""
    r = denetim.get("/api/tablolar/denetim/degerler", params={"sutun": "target", "kullanici": "uyd_s",
                                                              "sonuc": "tamamlanmadi"})
    assert r.status_code == 200, r.text
    assert sorted(d["deger"] for d in r.json()["degerler"]) == _bekl("tamamlanmadi")
    r = denetim.get("/api/tablolar/denetim/sutunlar", params={"kullanici": "uyd_s", "sonuc": "basarisiz"})
    assert r.status_code == 200, r.text


def test_ifade_tablo_takma_adiyla(denetim, db_path):
    c = sqlite3.connect(db_path)
    try:
        out = c.execute(f"SELECT {denetim_sonuc_sql('t')} FROM (SELECT 0 AS ok, '{{\"asama\":\"basliyor\"}}' AS detail) t"
                        ).fetchone()[0]
    finally:
        c.close()
    assert out == "tamamlanmadi"


# ── Tur 62-A5 EK: tablo sütunu "Sonuç" (`ok`) hunisi de aynı tek ifadeyi süzer ─────────────────────────────────────────

@pytest.mark.parametrize("sonuc", ["basarili", "basarisiz", "tamamlanmadi"])
def test_sutun_suzgeci_ust_suzgecle_ayni_kume(denetim, sonuc):
    tf = _hedefler(denetim, tf=f"ok:in:{sonuc}")
    assert tf == _hedefler(denetim, sonuc=sonuc) == _bekl(sonuc)


def test_sutun_degeri_gosterilen_sonucla_ayni(denetim):
    """Satırın sütunda süzülen değeri = ekrana giden `sonuc`; ham bayrak `ok` (bool) ayrı alan olarak kalır."""
    k = denetim.get("/api/settings/denetim", params={"kullanici": "uyd_s", "boyut": 500}).json()["kayitlar"]
    for x in k:
        hedef = [d for d in DURUMLAR if d[0] == x["target"]][0]
        assert x["ok"] is bool(hedef[1]) and x["sonuc"] == hedef[3]
        assert _hedefler(denetim, tf=f"ok:in:{x['sonuc']}").count(x["target"]) == 1


def test_sutun_deger_listesi_okunur_ad(denetim):
    r = denetim.get("/api/tablolar/denetim/degerler", params={"sutun": "ok", "kullanici": "uyd_s"})
    assert r.status_code == 200, r.text
    assert {d["deger"]: (d.get("ad"), d["sayi"]) for d in r.json()["degerler"]} == {
        "basarili": ("başarılı", 2), "basarisiz": ("başarısız", 5), "tamamlanmadi": ("tamamlanmadı", 2)}
    kat = {s["anahtar"]: s for s in denetim.get("/api/tablolar/denetim/sutunlar").json()["sutunlar"]}
    assert kat["ok"]["tur"] == "durum"


def test_sonuc_adlari_ekranla_ayni():
    """Sunucu etiketleri (tablo_filtre.DENETIM_SONUCU) = ekran sözlüğü (denetimEylemleri.DENETIM_SONUC_ADI) = süzgeç kodları."""
    import os
    import re
    from app.routers.settings_ import DENETIM_SONUCLARI
    from app.services.tablo_filtre import DENETIM_SONUCU
    ts = open(os.path.join(os.path.dirname(__file__), "..", "web", "src", "pages", "ayarlar", "denetimEylemleri.ts"),
              encoding="utf-8").read()
    blok = re.search(r"export const DENETIM_SONUC_ADI[^{]*\{(.*?)\}", ts, re.S).group(1)
    ekran = dict(re.findall(r"(\w+): '([^']*)'", blok))
    assert ekran == dict(DENETIM_SONUCU)
    assert tuple(ekran) == DENETIM_SONUCLARI


# ── Tur 62-A6 EK: eski `ok` değerleri (0/1, evet/hayır dönemi) yer imi / paylaşılan bağlantı / kayıtlı görünümde ─────
# eski anlamı BİREBİR korur (0 = ham ok=0 = başarısız + tamamlanmadı, 1 = başarılı); tanınmayan değer sessiz boş değil hata.

def _ham_ok(ok):
    return sorted(h for h, o, _d, _s in DURUMLAR if o == ok)


@pytest.mark.parametrize("tf,beklenen", [
    ("ok:in:0", 0), ("ok:in:1", 1), ("ok:esit:0", 0), ("ok:esit:1", 1), ("ok:nin:0", 1), ("ok:nin:1", 0),
])
def test_eski_tf_eski_anlami_korur(denetim, tf, beklenen):
    assert _hedefler(denetim, tf=tf) == _ham_ok(beklenen)


def test_eski_ve_yeni_karisik_ve_hepsi(denetim):
    assert _hedefler(denetim, tf="ok:in:0|1") == sorted(h for h, *_ in DURUMLAR)
    assert _hedefler(denetim, tf="ok:in:1|tamamlanmadi") == sorted(_ham_ok(1) + _bekl("tamamlanmadi"))


# Tur 62-A9 (DOGRULAMA-62A2 Ş-a): evet/hayır döneminde sunucunun okuduğu elle yazılmış biçimler aynı anlamla çevrilir
# (268201c normal(): sayı ≠ 0 / evet,e,true,var → 1; sayı 0 → 0; olumsuz kelime → 0).
@pytest.mark.parametrize("tf,beklenen", [
    ("ok:in:evet", 1), ("ok:esit:Hayır", 0), ("ok:esit:hayir", 0), ("ok:in:TRUE", 1), ("ok:in:false", 0),
    ("ok:in:2", 1), ("ok:esit:0.0", 0), ("ok:nin:yok", 1), ("ok:nin:var", 0), ("ok:in: e ", 1), ("ok:in:h", 0),
])
def test_eski_elle_yazilmis_evet_hayir_eski_anlamla(denetim, tf, beklenen):
    assert _hedefler(denetim, tf=tf) == _ham_ok(beklenen)


def test_eski_elle_yazilmis_karisik():
    from app.services import tablo_filtre as TF
    kat = {s.anahtar: s for s in TF.STANDART["denetim"]}
    assert TF.eski_tf_cevir(kat, "ok:in:evet|hayir") == "ok:in:basarili|basarisiz|tamamlanmadi"
    assert TF.eski_tf_cevir(kat, "ok:in:basarili|2") == "ok:in:basarili"
    assert TF.eski_tf_cevir(kat, "ok:esit:basarisiz") == "ok:esit:basarisiz"          # yeni kod dokunulmaz


@pytest.mark.parametrize("tf", ["ok:in:belki", "ok:esit:olmaz", "ok:in:basarili|tamam", "ok:nin:x", "ok:in:inf"])
def test_taninmayan_deger_bos_degil_hata(denetim, tf):
    r = denetim.get("/api/settings/denetim", params={"tf": tf})
    assert r.status_code == 400 and "Tablo filtresi geçersiz" in r.text
    r = denetim.get("/api/tablolar/denetim/degerler", params={"sutun": "target", "tf": tf})
    assert r.status_code == 400


def test_kayitli_gorunum_eski_tf_okumada_cevrilir(denetim, db_path):
    r = denetim.post("/api/views", json={"name": "Eski sonuç", "screen": "tablo-denetim",
                                         "state": {"tablo": "denetim", "tf": ["ok:in:basarili"]}})
    assert r.status_code == 200, r.text
    vid = r.json()["id"]
    c = sqlite3.connect(db_path)          # tur 62-A6 öncesi saklanmış kayıt: eski değer DB'de
    try:
        c.execute("UPDATE saved_views SET state = ? WHERE id = ?",
                  ('{"tablo":"denetim","tf":["ok:in:0","ok:esit:1","username:in:uyd_s"]}', vid))
        c.commit()
    finally:
        c.close()
    g = [v for v in denetim.get("/api/views", params={"screen": "tablo-denetim"}).json() if v["id"] == vid][0]
    assert g["state"]["tf"] == ["ok:in:basarisiz|tamamlanmadi", "ok:esit:basarili", "username:in:uyd_s"]
    assert g["dropped"] == 0
    # çevrilmiş tf sorguda eski kümeyi verir (ikisi VE: ok=0 ve ok=1 → boş; tek tek doğru)
    assert _hedefler(denetim, tf=g["state"]["tf"][0]) == _ham_ok(0)


def test_baskasinin_gorunumu_ayiklamasi_cevirir_ve_kod_dusmez():
    """Başkasının görünümü değer başına ayıklanır: çevrilen kod veride olmasa da düşmez (sabit kod kümesi kapsam
    bilgisi taşımaz); tanınmayan değer düşer ve sayılır (mevcut uyarı)."""
    from app.services import tablo_filtre as TF
    kat = {s.anahtar: s for s in TF.STANDART["denetim"]}
    out, dusen = TF.gorunum_tf_ayikla(kat, ["ok:in:0", "ok:esit:1", "ok:in:belki"], lambda a: (set(), set()))
    assert out == ["ok:in:basarisiz|tamamlanmadi", "ok:esit:basarili"] and dusen == 1
