"""Tur 50-A (Mesaj 39 karar 6) — uzun rapor sunucudan sayfalı: rapor motoru (/calistir) ve hazır rapor (/hazir/{id})
uçlarında offset/limit. Toplam, KPI, Dayanak ve sayaç TÜM satırlardan; sayfa değişince hiçbiri değişmez. Sınırlar:
limit 1–500, offset ≥ 0, toplamı aşan offset son sayfaya çekilir. Veriler uydurma (diğer test modüllerinin tohumu)."""
import json

import pytest

from app.routers.raporlar import SAYFA_EN_COK, motor_sayfala, sayfa_baslangici, sayfala, sutun_toplami
from test_hazir_raporlar import veri  # noqa: F401  (fikstür)
from test_rapor_motoru import para  # noqa: F401  (fikstür)


def _run(c, tanim, **kw):
    return c.get("/api/raporlar/calistir", params={"tanim": json.dumps(tanim), **kw})


def _sabit(b: dict) -> dict:
    """Sayfadan bağımsız olması gereken alanlar."""
    return {k: b.get(k) for k in ("toplam", "dayanak", "para_birimleri")}


# ── Saf işlevler ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_sayfa_baslangici_sinirlar():
    assert sayfa_baslangici(0, 50, 50) == 0                 # boş tabloda offset 0
    assert sayfa_baslangici(3000, 200, 100) == 200
    assert sayfa_baslangici(3000, 3000, 100) == 2900        # tam sınır → son sayfa
    assert sayfa_baslangici(3000, 99999, 50) == 2950
    assert sayfa_baslangici(301, 400, 100) == 300           # yarım son sayfa


def test_sayfala_duz_liste():
    xs = list(range(3000))
    s, b = sayfala(xs, 200, 100)
    assert s == list(range(200, 300)) and b == {"offset": 200, "limit": 100, "satir": 3000}
    assert sayfala(xs, 0, None) == (xs, None)               # limit yok → eski davranış (tümü)
    s, b = sayfala(xs, 5000, 500)
    assert s == list(range(2500, 3000)) and b["offset"] == 2500


def test_motor_sayfala_grup_basliklari_tekrar_yazilir():
    g1 = {"tur": "grup", "seviye": 0, "etiket": "A"}
    g2 = {"tur": "grup", "seviye": 0, "etiket": "B"}
    yap = [{"tur": "satir", "k": i} for i in range(5)]
    liste = [g1, yap[0], yap[1], yap[2], g2, yap[3], yap[4]]
    s, b = motor_sayfala(liste, 2, 2)
    # 3. taban satırı A grubunda → A başlığı sayfanın başına yeniden yazılır; B başlığı kendi yerinde
    assert s == [g1, yap[2], g2, yap[3]] and b == {"offset": 2, "limit": 2, "satir": 5}
    s, _ = motor_sayfala(liste, 4, 2)
    assert s == [g2, yap[4]]


def test_sutun_toplami_karisik_ve_bos():
    sut = [{"anahtar": "ad"}, {"anahtar": "tutar", "toplanir": True},
           {"anahtar": "m", "toplanir": True, "toplam_ayrac": "birim", "toplam_karisik": "birim karışık"},
           {"anahtar": "ort", "toplanir": False}, {"anahtar": "bos", "toplanir": True}]
    rows = [{"ad": "x", "tutar": 10.5, "m": 2, "birim": "KG", "ort": 3, "bos": None},
            {"ad": "y", "tutar": 4, "m": 3, "birim": "ADET", "ort": 4, "bos": None}]
    t = sutun_toplami(sut, rows)
    assert t["tutar"] == {"deger": 14.5, "ayrac": None, "karisik": None}
    assert t["m"]["karisik"] == "birim karışık" and t["m"]["deger"] is None      # karışık birimde miktar toplanmaz
    assert t["bos"]["deger"] is None                                               # veri yok, 0 değil
    assert "ort" not in t and "ad" not in t
    assert sutun_toplami(sut, rows[:1])["m"] == {"deger": 2, "ayrac": "KG", "karisik": None}


# ── Rapor motoru ucu ────────────────────────────────────────────────────────────────────────────────────────────────

def test_motor_toplamlar_sayfadan_bagimsiz(para):  # noqa: F811
    tanim = {"taban": "kalem", "olculer": ["harcama", "kalem_sayisi"]}
    tum = _run(para, tanim).json()
    assert "sayfa" not in tum                                       # limit yok → eski yanıt birebir
    n = len([s for s in tum["satirlar"] if s["tur"] != "grup"])
    assert n >= 5
    birlesik = []
    for off in range(0, n, 2):
        b = _run(para, tanim, offset=off, limit=2).json()
        assert _sabit(b) == _sabit(tum)                             # toplam / dayanak sayfa değişince değişmez
        assert b["sayfa"] == {"offset": off, "limit": 2, "satir": n}
        assert len(b["satirlar"]) <= 2
        birlesik += b["satirlar"]
    assert birlesik == tum["satirlar"]                              # sayfalar birleşince tüm sonuç, aynı sıra


def test_motor_gruplu_sayfa(para):  # noqa: F811
    tanim = {"taban": "tedarikci", "gruplar": ["firma"], "olculer": ["harcama"]}
    tum = _run(para, tanim).json()
    yaprak = [s for s in tum["satirlar"] if s["tur"] != "grup"]
    b = _run(para, tanim, offset=1, limit=1).json()
    assert b["sayfa"]["satir"] == len(yaprak)
    assert [s for s in b["satirlar"] if s["tur"] != "grup"] == [yaprak[1]]
    assert b["satirlar"][0]["tur"] == "grup"                        # sayfanın satırı grubunun başlığıyla gelir
    assert b["toplam"] == tum["toplam"]


@pytest.mark.parametrize("prm", [{"limit": 0}, {"limit": SAYFA_EN_COK + 1}, {"limit": 10, "offset": -1}])
def test_motor_sinir_disi_422(para, prm):  # noqa: F811
    assert _run(para, {"taban": "kalem"}, **prm).status_code == 422


def test_motor_offset_asimi_son_sayfa(para):  # noqa: F811
    tanim = {"taban": "kalem"}
    b = _run(para, tanim, offset=999, limit=3).json()
    n = b["sayfa"]["satir"]
    assert b["sayfa"]["offset"] == ((n - 1) // 3) * 3 and len(b["satirlar"]) == n - b["sayfa"]["offset"]


# ── Hazır rapor ucu ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_hazir_sayfa_toplamlar_tum_satirdan(veri):  # noqa: F811
    tum = veri.get("/api/raporlar/hazir/tedarikci-harcama").json()
    t = tum["tablo"]
    assert "sayfa" not in t and "sutun_toplami" not in t            # limit yok → eski yanıt
    n = len(t["satirlar"])
    assert n >= 2
    beklenen = sutun_toplami(t["sutunlar"], t["satirlar"])
    assert beklenen, "tedarikçi harcamasında en az bir toplanır sütun olmalı"
    birlesik = []
    for off in range(n):
        b = veri.get("/api/raporlar/hazir/tedarikci-harcama", params={"offset": off, "limit": 1}).json()
        assert b["sayilar"] == tum["sayilar"] and b["dayanak"] == tum["dayanak"] and b["cevap"] == tum["cevap"]
        assert b["tablo"]["sutun_toplami"] == beklenen              # Toplam satırı sayfadan bağımsız
        assert b["tablo"]["satir_sayisi"] == t["satir_sayisi"]
        assert b["tablo"]["sayfa"] == {"offset": off, "limit": 1, "satir": n}
        birlesik += b["tablo"]["satirlar"]
    assert birlesik == t["satirlar"]


def test_hazir_sinirlar(veri):  # noqa: F811
    u = "/api/raporlar/hazir/tedarikci-harcama"
    assert veri.get(u, params={"limit": 0}).status_code == 422
    assert veri.get(u, params={"limit": SAYFA_EN_COK + 1}).status_code == 422
    assert veri.get(u, params={"offset": -1, "limit": 50}).status_code == 422
    b = veri.get(u, params={"offset": 10_000, "limit": 50}).json()["tablo"]
    assert b["sayfa"]["offset"] == 0 and len(b["satirlar"]) == b["sayfa"]["satir"]
