"""Tur 63-H EK-H3 — hazır raporda satır çıkarma: motor karşılığı eşdeğerliği + motorsuz raporda "yalnız kalıcı kural".

  E  ürün satırlı hazır raporun motor tanımı (çıkarma kopyasının çalıştıracağı tanım, raporlar.hazir_motor_tanimi) AYNI
     fikstürde hazır rapor tablosuyla BİREBİR: satır kümesi + sıra (ürün kimliği) ve eşlenen her sayı; yıl / firma /
     tümü / tarih aralığı / alan süzgeci kapsamlarında. Kopyaya geçmeyen sütun sessiz değil (MOTOR_EKSIK).
  K  kalıcı kuralın hazır rapora etkisi DAVRANIŞLA: kural kur → rapor değişir ⇔ H.kalici_kural_etkili (boş vaat yok).
  Y  motorsuz ürün / kalem raporu: haric_yetki gelir, "Rapordan çıkar" kilitli + neden, yönetici kural kurar; kural
     bu raporu değiştirmiyorsa kilit nedeni bunu söyler. Ayarlar ucuyla kural → etkili raporda sayı değişir.
Veriler uydurma (tests.test_hazir_raporlar._tohum; E-PAL benzeri ürün test_t63f_haric_tutma tohumunda)."""
import json

import pytest

from app.routers import raporlar as RR
from app.services import hazir_raporlar as H
from tests.test_hazir_raporlar import _tohum

# hazır rapor id → {motor ölçüsü: hazır tablo sütunu}. Satır anahtarı = ürün kimliği (kayit.id ↔ motor anahtar).
ESDEGER = {
    "en-cok-urun": {"harcama": "harcama", "tedarikci_sayisi": "tedarikci", "siparis_sayisi": "siparis"},
    "urun-aralik": {"miktar": "miktar", "harcama": "harcama", "siparis_sayisi": "siparis"},
}
KAPSAMLAR = [{"year": 2025}, {}, {"year": 2025, "company_id": 1}, {"year": 2024},
             {"bas": "2025-01-11", "bit": "2025-02-28"}, {"year": 2025, "f": "evrak_tipi:PO001"},
             {"year": 2025, "f": "evrak_tipi:YOK999"}]
ACIKLAMA = "Yıllık anlaşmayla alınıyor, teklif toplanmıyor."


@pytest.fixture
def veri(admin_client, db_path):
    _tohum(db_path)
    return admin_client


def _hazir_satirlari(c, hid, kap):
    r = c.get(f"/api/raporlar/hazir/{hid}", params=kap)
    assert r.status_code == 200, r.text
    return r.json()["tablo"]["satirlar"]


def _motor_satirlari(c, hid, kap):
    t = RR.hazir_motor_tanimi(H.RAPOR[hid], kap.get("year"), kap.get("company_id"),
                              [kap["f"]] if kap.get("f") else [], kap.get("bas"), kap.get("bit"))
    r = c.get("/api/raporlar/calistir", params={"tanim": json.dumps(t)})
    assert r.status_code == 200, r.text
    return [s for s in r.json()["satirlar"] if s.get("tur") == "satir"]


def test_esdeger_listesi_motor_tanimli_ve_eksik_sutun_yazili():
    for hid in ESDEGER:
        r = H.RAPOR[hid]
        assert r.motor and r.motor["taban"] == "urun" and not r.motor_yok, hid
        assert set(ESDEGER[hid]) <= set(r.motor["olculer"]), hid
        assert H.MOTOR_EKSIK.get(hid), hid           # kopyaya geçmeyen sütun açıkça yazılı


@pytest.mark.parametrize("hid", sorted(ESDEGER))
@pytest.mark.parametrize("kap", KAPSAMLAR, ids=lambda k: json.dumps(k, ensure_ascii=False))
def test_hazir_tablo_motor_karsiligiyla_birebir(veri, hid, kap):
    hz, mt = _hazir_satirlari(veri, hid, kap), _motor_satirlari(veri, hid, kap)
    assert [s["kayit"]["id"] for s in hz] == [s["anahtar"] for s in mt]       # aynı satırlar, aynı sıra
    for h, m in zip(hz, mt):
        for olcu, sutun in ESDEGER[hid].items():
            hv, mv = h[sutun], m["degerler"][olcu]
            ayni = mv is None if hv is None else (mv is not None and mv == pytest.approx(hv))   # veri yok = veri yok
            assert ayni, (hid, kap, h["kayit"]["id"], olcu, hv, mv)
    if hid == "urun-aralik":       # birim de aynı (motor satırın ölçü birimi)
        assert [s["birim"] for s in hz] == [(m["olcu_birimleri"].get("miktar") or {}).get("birim") for m in mt]


def test_kapsam_bos_degil(veri):
    """Eşdeğerlik testi boş tabloda kendiliğinden geçmesin: ana kapsamlarda satır var."""
    for hid in ESDEGER:
        for kap in KAPSAMLAR[:5]:
            assert _hazir_satirlari(veri, hid, kap), (hid, kap)


def _kural(c, urun):
    r = c.post("/api/ayarlar/haric-tutma", json={"duzey": "urun", "hedefler": [urun], "neden": "yillik_anlasma",
                                                  "aciklama": ACIKLAMA})
    assert r.status_code == 200, r.text
    return r.json()["kural_id"]


def _ozet(c, hid, kap):
    b = c.get(f"/api/raporlar/hazir/{hid}", params=kap).json()
    return ([(s["anahtar"], s["deger"]) for s in b.get("sayilar") or []],
            [{k: v for k, v in s.items() if k not in ("haric_hedef",)} for s in (b.get("tablo") or {}).get("satirlar", [])])


def _motorsuz_urun_kalem():
    out = []
    for r in H.RAPORLAR:
        if r.motor or not r.tablo or not r.tablo.kayit or r.tablo.kayit[0] not in ("urun", "kalem"):
            continue
        out.append(r.id)
    return out


def test_kalici_kural_etkisi_davranisla_kanitli(veri):
    """Kural kur → hazır rapor değişir ⇔ kalici_kural_etkili. Etkili denen rapor kanıtla değişmeli (boş vaat yok);
    etkisiz denen rapor değişmemeli (kilit nedeni yalan söylemesin)."""
    ids = _motorsuz_urun_kalem()
    assert {"fiyat-artis", "farkli-fiyat", "tek-kaynak", "donem-ozeti"} <= set(ids)
    kaps = [{}, {"year": 2025}]
    once = {(h, json.dumps(k)): _ozet(veri, h, k) for h in ids for k in kaps}
    _kural(veri, 1)
    _kural(veri, 2)
    degisen = {h for h in ids for k in kaps if _ozet(veri, h, k) != once[(h, json.dumps(k))]}
    etkili = {h for h in ids if H.kalici_kural_etkili(H.RAPOR[h])}
    assert degisen == etkili, {"degisen": sorted(degisen), "etkili_denen": sorted(etkili)}
    assert etkili, "fikstürde kuralın etkili olduğu en az bir rapor görünmeli"


def test_motorsuz_urun_raporu_yalniz_kural_kilidi_ve_neden(veri):
    a = veri
    etkili = next(h for h in _motorsuz_urun_kalem() if H.kalici_kural_etkili(H.RAPOR[h]))
    etkisiz = "tek-kaynak"
    assert not H.kalici_kural_etkili(H.RAPOR[etkisiz])
    for hid, metin in ((etkili, RR.HAZIR_YALNIZ_KURAL), (etkisiz, RR.HAZIR_KURAL_ETKISIZ)):
        b = a.get(f"/api/raporlar/hazir/{hid}", params={"year": 2025}).json()
        y = b["haric_yetki"]
        assert y["cikarabilir"] is False and y["neden"] == metin, (hid, y)
        assert y["yalniz_kural"] is True and y["kural_kurabilir"] is True and y["duzey"] == "urun"
        assert y["kural_etkili"] is (hid == etkili)
        sat = b["tablo"]["satirlar"]
        assert all(s["haric_hedef"] == (s.get("kayit") or {}).get("id") for s in sat)
        # motor yok: kopya ucu yine 400 (sunucu kapısı değişmedi)
        g = {"duzey": "urun", "hedefler": [1], "neden": "diger", "aciklama": ACIKLAMA, "kapsam": "rapor"}
        assert a.post(f"/api/raporlar/hazir/{hid}/haric/onizleme", json=g).status_code == 400


def test_motorlu_urun_raporu_cikarir_ve_kopya_notu_tasir(veri):
    b = veri.get("/api/raporlar/hazir/en-cok-urun", params={"year": 2025, "company_id": 1}).json()
    y = b["haric_yetki"]
    assert y["cikarabilir"] is True and y["yalniz_kural"] is False and y["duzey"] == "urun"
    assert y["kopya_notu"] == H.MOTOR_EKSIK["en-cok-urun"]
    assert {s["haric_hedef"] for s in b["tablo"]["satirlar"]} == {1, 2}
    g = {"duzey": "urun", "hedefler": [1], "neden": "diger", "aciklama": ACIKLAMA, "kapsam": "rapor", "year": 2025, "company_id": 1}
    p = veri.post("/api/raporlar/hazir/en-cok-urun/haric/onizleme", json=g)
    assert p.status_code == 200, p.text
    hz = {s["kayit"]["id"]: s["harcama"] for s in b["tablo"]["satirlar"]}
    assert p.json()["haric"]["once"]["tutar"] == pytest.approx(sum(hz.values()))
    assert p.json()["haric"]["sonra"]["tutar"] == pytest.approx(hz[2])


def test_tedarikci_satirli_motorsuz_rapor_kilitli_kural_yok(veri):
    hid = next(r.id for r in H.RAPORLAR if not r.motor and r.tablo and r.tablo.kayit
               and r.tablo.kayit[0] == "tedarikci" and veri.get(f"/api/raporlar/hazir/{r.id}").status_code == 200
               and veri.get(f"/api/raporlar/hazir/{r.id}").json().get("tablo", {}).get("satirlar"))
    y = veri.get(f"/api/raporlar/hazir/{hid}").json()["haric_yetki"]
    assert y["cikarabilir"] is False and y["neden"] == RR.HAZIR_CIKARILAMAZ and y["kural_kurabilir"] is False
