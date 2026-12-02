"""Tur 77 P8 (ikinci grup): talep, onay, teslim, fatura raporlarında tesis. Yeni rapor `RAPORLAR2`ye bir satırla katılır.

Yol: `tablo` = hazır yanıt satırında Tesis etiketi · `motor` = raporun `motor_varyant` tanımı motor ucunda.
Sözleşme: iki ayrı etiket · kısıtlı kullanıcıda başka tesis yok · `f=tesis:` süzer, yetkiyi genişletmez · kapı kapalıyken alan
yok, sayı değişmez · Σ kırılım = satır, atanmamış kova görünür, tutar iki kez sayılmaz. Yalnız uydurma veri.
"""
import json
import sqlite3

import pytest

from app.database import get_db
from app.services import hazir_raporlar as H
from app.services import tesis as tesis_svc
from tests.test_tesis_hazir_rapor import E_A01, E_A02, GIZLI, TEMEL, _faturali, _hazir, _kapat, _tablo_etiketleri
from tests.test_tesis_yetki_detektor import T_A01, T_A02, kur  # noqa: F401  (fikstür)

KARISIK = tesis_svc.KARISIK_ETIKET
ATANMAMIS = tesis_svc.ATANMAMIS_ETIKET


def _sql(db_path, *komutlar):
    c = sqlite3.connect(db_path)
    for k in komutlar:
        c.execute(k)
    c.commit()
    c.close()


def _gecikmis(db_path):
    """Termini veri tarihinden önce: tohumun açık kalemi gecikmiş açık satırına düşer."""
    _sql(db_path, "UPDATE order_items SET promised_date = '2020-01-15'")


def _teslim(db_path):
    """Teslim alınmış kalem: stok girişi dolu, termin stok girişinden önce (geç teslim)."""
    _sql(db_path, "UPDATE order_items SET delivery_status = 'OK', received_qty = quantity, stock_entry_date = '2025-03-20'")


def _yer_tutucu(db_path):
    """Her siparişte bir gerçek, bir yer tutucu (2100 tarihli) onay adımı."""
    _sql(db_path, "UPDATE purchase_orders SET approval_info = "
                  "'1 - Uyd Onayci / 01.03.2025 10:00:00 || 2 - Uyd Onayci / 01.01.2100 00:00:00'")


# (rapor, yol, tohum). Teslim durumu stok giriş sütunu ister: sütun boşken rapor kilitlidir, kaynak çağrılmaz, tablo boş döner
RAPORLAR2 = [
    ("talepci", "motor", None),
    ("donmeyen-talep", "motor", None),
    ("talep-siparis-gun", "motor", None),
    ("otif", "motor", _teslim),
    ("onay-bekleyen", "tablo", None),
    ("onayi-eksik", "tablo", _yer_tutucu),
    ("teslim-durumu", "tablo", _teslim),
    ("teslim-durumu-ay", "tablo", _teslim),
    ("teslim-sozu", "tablo", _teslim),
    ("geciken-acik", "tablo", _gecikmis),
    ("faturasiz", "tablo", None),
    ("fatura-fiyat-sapmasi", "tablo", _faturali),
]
# Satırı sipariş başlığı olan raporlar: karışık başlık `Karışık` etiketiyle görünür, kısıtlı kullanıcıda da (tesis adı taşımaz)
BASLIK_DUZEYI = {"onay-bekleyen", "onayi-eksik"}


def test_birinci_grupla_ayrik():
    assert not {r for r, _, _ in RAPORLAR2} & {r for r, _ in TEMEL}


def _motor_cevap(istemci, rid, f=None):
    tanim = dict(_hazir(istemci, rid).json()["motor_varyant"])
    if f:
        tanim["suzgec"] = {"f": [f]}
    r = istemci.get("/api/raporlar/calistir", params={"tanim": json.dumps(tanim)})
    assert r.status_code == 200, (rid, r.text[:400])
    return r


def _motor_satirlari(r):
    return [s for s in r.json()["satirlar"] if s["tur"] == "satir"]


def _tesis_gruplari(r):
    """Talep varyantında tesis bir grup düzeyidir: etiket ve ölçü grup satırında, satır hücresi talep kalemini taşır."""
    return [s for s in r.json()["satirlar"] if s["tur"] == "grup" and s["boyut"] == "tesis"]


def _motor_etiketleri(istemci, rid, f=None):
    r = _motor_cevap(istemci, rid, f)
    if H.RAPOR[rid].motor_varyant["taban"] == "tesis":
        return {s["hucreler"]["tesis"] for s in _motor_satirlari(r)}, r.text
    return {s["etiket"] for s in _tesis_gruplari(r)}, r.text


def _etiketler(istemci, rid, yol, f=None):
    if yol == "motor":
        return _motor_etiketleri(istemci, rid, f)
    if f is None:
        return _tablo_etiketleri(istemci, rid)
    r = istemci.get(f"/api/raporlar/hazir/{rid}", params={"f": f})
    assert r.status_code == 200, (rid, r.text[:300])
    return {e for s in r.json()["tablo"]["satirlar"] if s.get("tesis") for e in s["tesis"].split(" · ")}, r.text


@pytest.mark.parametrize("rid,yol,on", RAPORLAR2)
def test_iki_ayri_tesis_etiketi(kur, rid, yol, on):
    admin, _ = kur("s1", on=on)
    etiket, _metin = _etiketler(admin, rid, yol)
    assert {E_A01, E_A02} <= etiket, (rid, etiket)


@pytest.mark.parametrize("rid,yol,on", RAPORLAR2)
def test_kisitli_kullanicida_baska_tesis_yok(kur, rid, yol, on):
    _, izleyici = kur("s1", on=on)
    etiket, metin = _etiketler(izleyici, rid, yol)
    assert etiket - {KARISIK} == {E_A01}, (rid, etiket)
    if rid not in BASLIK_DUZEYI:
        assert KARISIK not in etiket, rid                   # kalem düzeyinde karışık yok, kalem kendi tesisinde
    assert not [g for g in GIZLI if g in metin], rid
    assert not [g for g in GIZLI if g in _hazir(izleyici, rid).text], rid


@pytest.mark.parametrize("rid,yol,on", RAPORLAR2)
def test_suzgec_tesise_daraltir(kur, rid, yol, on):
    admin, _ = kur("s1", on=on)
    etiket, _metin = _etiketler(admin, rid, yol, f=f"tesis:{T_A01}")
    assert etiket - {KARISIK} == {E_A01}, (rid, etiket)


@pytest.mark.parametrize("rid,yol,on", RAPORLAR2)
def test_suzgec_yetkiyi_genisletmez(kur, rid, yol, on):
    _, izleyici = kur("s1", on=on)
    r = izleyici.get(f"/api/raporlar/hazir/{rid}", params={"f": f"tesis:{T_A02}"})
    assert r.status_code == 403, (rid, r.status_code)
    assert not [g for g in GIZLI if g in r.text], rid
    assert izleyici.get(f"/api/raporlar/hazir/{rid}", params={"f": f"tesis:{T_A01}"}).status_code == 200, rid


def _sayilar(cevap):
    return {s["anahtar"]: s["deger"] for s in cevap["sayilar"]}


def _duz_satirlar(cevap):
    return [{k: v for k, v in s.items() if k != "tesis"} for s in (cevap.get("tablo") or {}).get("satirlar", [])]


@pytest.mark.parametrize("rid,yol,on", RAPORLAR2)
def test_kapi_kapaliyken_alan_yok_ve_sayi_ayni(kur, db_path, rid, yol, on):
    admin, _ = kur("s1", on=on)
    acik = _hazir(admin, rid).json()
    if yol == "tablo":                                      # kilitli raporda boş tablo eşitliği körlemesine geçerdi
        assert not acik.get("kilit"), (rid, acik.get("kilit"))
    assert ("motor_varyant" in acik) == (yol == "motor"), rid
    _kapat(db_path)
    kapali_yanit = _hazir(admin, rid)
    kapali = kapali_yanit.json()
    assert "motor_varyant" not in kapali and "ikiz" not in kapali, rid
    assert "tesis_kirilimi" not in kapali_yanit.text, rid
    if kapali.get("tablo"):
        assert "tesis" not in {s["anahtar"] for s in kapali["tablo"]["sutunlar"]}, rid
        assert not [s for s in kapali["tablo"]["satirlar"] if "tesis" in s], rid
    assert _sayilar(acik) == _sayilar(kapali), rid          # eski sayı
    assert _duz_satirlar(acik) == _duz_satirlar(kapali), rid
    if yol == "motor":                                      # varyant tanımı doğrudan gelirse de kapı reddeder
        r = admin.get("/api/raporlar/calistir", params={"tanim": json.dumps(H.RAPOR[rid].motor_varyant)})
        assert r.status_code == 400, (rid, r.status_code)


def _anahtar_var(x, ad):
    if isinstance(x, dict):
        return ad in x or any(_anahtar_var(v, ad) for v in x.values())
    return isinstance(x, list) and any(_anahtar_var(v, ad) for v in x)


@pytest.mark.parametrize("uc,on", [
    ("/api/analytics/teslim-durumu", None),
    ("/api/analytics/teslim-sozu", _teslim),
    ("/api/analytics/approval-process", _yer_tutucu),
    ("/api/ekip/onay-zinciri", None),
])
def test_kapi_kapaliyken_kaynak_ucta_tesis_alani_yok(kur, db_path, uc, on):
    admin, _ = kur("s1", on=on)
    assert _anahtar_var(admin.get(uc).json(), "tesis_kirilimi") or uc.endswith("approval-process")
    _kapat(db_path)
    govde = admin.get(uc).json()
    assert not _anahtar_var(govde, "tesis_kirilimi") and not _anahtar_var(govde, "tesis"), uc


def test_kapi_kapaliyken_risk_satirinda_kirilim_yok(kur, db_path):
    admin, _ = kur("s1")
    _kapat(db_path)
    govde = admin.get("/api/analytics/risk").json()
    assert govde["late_invoice_suppliers"] and not _anahtar_var(govde["late_invoice_suppliers"], "tesis_kirilimi")
    assert "tesis_kirilimi_kurali" not in govde["basis"]["late_invoice_suppliers"]


# ── Toplam tutarlılığı: Σ kırılım = satır, atanmamış kova görünür ────────────────

def _kova_toplami(satir, alan):
    return sum(k[alan] or 0 for k in satir["tesis_kirilimi"])


@pytest.mark.parametrize("liste", ["tedarikci", "aylik"])
def test_teslim_durumu_kirilim_toplami(kur, liste):
    admin, _ = kur("s1")
    j = admin.get("/api/analytics/teslim-durumu").json()
    for s in j[liste]:
        assert _kova_toplami(s, "kalem") == s["kalem"], s
        assert _kova_toplami(s, "teslim_edilmedi") == s["teslim_edilmedi"], s
    assert sum(s["kalem"] for s in j[liste]) == j["ozet"]["kalem"]
    assert ATANMAMIS in {k["tesis"] for s in j[liste] for k in s["tesis_kirilimi"]}


def test_teslim_durumu_karisik_siparis_kalem_duzeyinde_bolunur(kur):
    admin, _ = kur("s1")
    j = admin.get("/api/analytics/teslim-durumu").json()
    karisik = next(s for s in j["tedarikci"] if s["supplier_name"] == "Tedarikci A")     # A-01 kalem + atanmamış kalem aynı siparişte
    assert {E_A01, ATANMAMIS} <= {k["tesis"] for k in karisik["tesis_kirilimi"]}
    assert KARISIK not in {k["tesis"] for s in j["tedarikci"] for k in s["tesis_kirilimi"]}


def test_teslim_sozu_kirilim_toplami(kur):
    admin, _ = kur("s1", on=_teslim)
    j = admin.get("/api/analytics/teslim-sozu").json()
    assert j["satirlar"]
    for s in j["satirlar"]:
        assert _kova_toplami(s, "kalem") == s["kalem"], s
        assert _kova_toplami(s, "gec_kalem") == s["gec_kalem"], s
    assert ATANMAMIS in {k["tesis"] for s in j["satirlar"] for k in s["tesis_kirilimi"]}


def test_faturasiz_tutar_iki_kez_sayilmaz(kur):
    admin, _ = kur("s1")
    j = admin.get("/api/analytics/risk").json()
    for s in j["late_invoice_suppliers"]:
        assert _kova_toplami(s, "count") == s["count"], s
        assert _kova_toplami(s, "total_amount") == pytest.approx(s["total_amount"]), s
    toplam = sum(_kova_toplami(s, "total_amount") for s in j["late_invoice_suppliers"])
    assert toplam == pytest.approx(j["totals"]["late_invoice_suppliers"]["amount"])
    ortak = next(s for s in j["late_invoice_suppliers"] if s["supplier_name"] == "Ortak Tedarikci")
    assert {E_A01, E_A02} <= {k["tesis"] for k in ortak["tesis_kirilimi"]}
    assert ATANMAMIS in {k["tesis"] for s in j["late_invoice_suppliers"] for k in s["tesis_kirilimi"]}


def test_onay_kademesi_kirilim_toplami_karisik_kovasi(kur):
    admin, _ = kur("s1")
    j = admin.get("/api/ekip/onay-zinciri").json()
    assert j["kademeler"]
    for s in j["kademeler"]:
        assert _kova_toplami(s, "onay") == s["onay"], s
        assert _kova_toplami(s, "n") == s["n"], s
    etiketler = {k["tesis"] for s in j["kademeler"] for k in s["tesis_kirilimi"]}
    assert {E_A01, E_A02, KARISIK, ATANMAMIS} <= etiketler


def test_onay_kademesi_kisitli_kullanici_sizinti_yok(kur):
    _, izleyici = kur("s1")
    r = izleyici.get("/api/ekip/onay-zinciri")
    assert r.status_code == 200, r.text[:300]
    assert not [g for g in GIZLI if g in r.text]
    assert {k["tesis"] for s in r.json()["kademeler"] for k in s["tesis_kirilimi"]} - {KARISIK} == {E_A01}


def test_onayi_eksik_her_siparis_bir_satir(kur):
    admin, _ = kur("s1", on=_yer_tutucu)
    j = _hazir(admin, "onayi-eksik").json()
    satirlar = j["tablo"]["satirlar"]
    assert len({s["siparis"] for s in satirlar}) == len(satirlar) == _sayilar(j)["yer_tutucu"]
    etiket = {s["siparis"]: s["tesis"] for s in satirlar}
    assert etiket["A-SIPARIS-1"] == E_A01 and etiket["A-SIPARIS-KARISIK"] == KARISIK
    assert etiket["GIZLI-T-ATN-SIP"] == ATANMAMIS


@pytest.mark.parametrize("rid,on,tutar", [("geciken-acik", _gecikmis, "tutar"), ("fatura-fiyat-sapmasi", _faturali, "fark")])
def test_kalem_raporu_tesis_kovalari_toplama_esit(kur, rid, on, tutar):
    admin, _ = kur("s1", on=on)
    j = _hazir(admin, rid).json()
    satirlar = j["tablo"]["satirlar"]
    assert satirlar
    kovalar = {}
    for s in satirlar:
        kovalar[s["tesis"]] = kovalar.get(s["tesis"], 0) + (s[tutar] or 0)
    assert KARISIK not in kovalar                            # kalem düzeyinde karışık kova yok
    assert sum(kovalar.values()) == pytest.approx(j["tablo"]["toplam"][tutar])


def test_geciken_atanmamis_kova_gorunur(kur):
    admin, _ = kur("s1", on=_gecikmis)
    assert ATANMAMIS in {s["tesis"] for s in _hazir(admin, "geciken-acik").json()["tablo"]["satirlar"]}


TALEP_MOTORU = [("talepci", "talep_sayisi"), ("donmeyen-talep", "talep_kalem_sayisi"), ("talep-siparis-gun", "talep_kalem_sayisi")]


@pytest.mark.parametrize("rid,olcu", TALEP_MOTORU)
def test_talep_motoru_toplam_ve_atanmamis(kur, rid, olcu):
    admin, _ = kur("s1")
    r = _motor_cevap(admin, rid)
    gruplar = _tesis_gruplari(r)
    assert sum(s["degerler"][olcu] for s in gruplar) == r.json()["toplam"]["degerler"][olcu] == 4   # tohumdaki dört talep, hiçbiri iki kez değil
    assert ATANMAMIS in {s["etiket"] for s in gruplar}


@pytest.mark.parametrize("rid,olcu", TALEP_MOTORU)
def test_talep_motoru_kisitli_kullanici(kur, rid, olcu):
    _, izleyici = kur("s1")
    r = _motor_cevap(izleyici, rid)
    assert "GIZLI-T-" not in r.text, rid                    # başka tesisin talebi, talepçisi ve bağlı siparişi yok
    gruplar = _tesis_gruplari(r)
    assert [s["etiket"] for s in gruplar] == [E_A01], rid
    assert gruplar[0]["degerler"][olcu] == r.json()["toplam"]["degerler"][olcu] == 1, rid


def test_talep_motoru_talebin_kendi_tesisine_bakar(kur):
    """Dosyadan gelen talep tesisi esastır: talep A-01, bağlı siparişi A-02 olsa da A-01 satırında kalır (tohumdaki bağ)."""
    admin, _ = kur("s1")
    r = _motor_cevap(admin, "donmeyen-talep")
    gruplar = {s["etiket"]: s for s in _tesis_gruplari(r)}
    assert gruplar[E_A01]["degerler"]["talep_kalem_sayisi"] == 1
    assert gruplar[E_A02]["degerler"]["talep_kalem_sayisi"] == 1
    satirlar = r.json()["satirlar"]
    assert satirlar[satirlar.index(gruplar[E_A01]) + 1]["etiket"] == "Siparişe döndü"    # bağ A-02 siparişinde, satır A-01


def test_talep_siparis_gun_varyant_olcusu_acik_yazilir(kur, db_path):
    admin, _ = kur("s1")
    notu = _hazir(admin, "talep-siparis-gun").json()["motor_varyant_notu"]
    assert "ortalama bekleme" in notu and "medyan" in notu
    _kapat(db_path)
    assert "motor_varyant_notu" not in _hazir(admin, "talep-siparis-gun").json()


def _motor_toplam(istemci, tanim, olcu):
    r = istemci.get("/api/raporlar/calistir", params={"tanim": json.dumps(tanim)})
    assert r.status_code == 200, r.text[:300]
    return sum(s["degerler"][olcu] or 0 for s in _motor_satirlari(r))


def test_otif_varyanti_tutari_iki_kez_saymaz(kur):
    admin, _ = kur("s1", on=_teslim)
    varyant = H.RAPOR["otif"].motor_varyant
    bolunmus = _motor_toplam(admin, {"taban": varyant["taban"], "olculer": ["harcama"], "gruplar": varyant["gruplar"]}, "harcama")
    assert bolunmus == pytest.approx(_motor_toplam(admin, {"taban": "firma", "olculer": ["harcama"]}, "harcama"))


def test_varyant_kisi_izni_degismez():
    r = H.RAPOR["talepci"]
    assert r.izinler == (H.KISI,) and "talep_eden" in r.motor_varyant["gruplar"]


@pytest.mark.parametrize("rid,yol,_on", RAPORLAR2)
def test_katalog_kapiya_uyar(kur, db_path, rid, yol, _on):
    admin, _ = kur("s1")

    def katalog():
        j = admin.get("/api/raporlar/katalog").json()
        return {x["id"]: x for k in j["konular"] for x in k["raporlar"]}

    if yol == "motor":
        assert katalog()[rid]["motor_varyant"] == H.RAPOR[rid].motor_varyant
    _kapat(db_path)
    assert "motor_varyant" not in katalog()[rid]


def test_kalem_ekleme_kalemsiz_satir(kur):
    """Gerçek şema: `tesisler` ad sütunu `get_db` bağlantısının görünümündedir (ham sqlite3 bağlantısı ana tabloyu görür)."""
    kur("s1")
    c = get_db()
    try:
        a01 = c.execute("SELECT MIN(id) FROM order_items WHERE tesis_id = ?", (T_A01,)).fetchone()[0]
        tesissiz = c.execute("SELECT MIN(id) FROM order_items WHERE tesis_id IS NULL").fetchone()[0]
        satirlar = [{"item_id": None}, {"item_id": a01}, {"item_id": tesissiz}]
        assert tesis_svc.kalem_satirlarina_ekle(c, satirlar) is satirlar
    finally:
        c.close()
    assert satirlar[0] == {"item_id": None, "tesis_id": None, "tesis": None}
    assert satirlar[1] == {"item_id": a01, "tesis_id": T_A01, "tesis": E_A01}
    assert satirlar[2] == {"item_id": tesissiz, "tesis_id": None, "tesis": None}


def test_baslik_alanlari():
    soz = {1: "F / 01"}
    assert tesis_svc.baslik_alanlari({}, 1, "tek") == {}
    assert tesis_svc.baslik_alanlari(soz, 1, "tek") == {"tesis_id": 1, "tesis": "F / 01"}
    assert tesis_svc.baslik_alanlari(soz, None, "karisik") == {"tesis_id": None, "tesis": KARISIK}
    assert tesis_svc.baslik_alanlari(soz, None, None) == {"tesis_id": None, "tesis": None}
