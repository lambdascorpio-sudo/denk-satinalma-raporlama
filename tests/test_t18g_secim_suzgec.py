"""Tur 18G — seçim modunda yıl/firma süzgeci şu 7 uçta da sonucu DEĞİŞTİRMEZ (DENETİM-18 #3; 18E2/18E6 KAPI kararı:
seçim süzgeçten bağımsız, yalnız seçim + firma/sütun yetkisi). Firma yetkisi gevşemez. Uydurma fixture.

Veri iki yıl × iki firma; aynı ürün yıla/firmaya göre farklı tedarikçiden alınır (tek kaynak kümesi yıl/firma
süzgeciyle değişir), fiyat yıllara göre artar (ortalama/önceki alım/oynaklık), teklif ve talep iki yılda.
"""
import json
import sqlite3

import pytest

from tests.test_t14b_karsilastir_secim import _izleyici
from tests.test_t18c_toplu_ice_aktarma import H_SIP, H_TAL, H_TEK, _kitap, _onayli, _paket, _uygula

UCLAR = ["/api/analytics/risk", "/api/analiz/portfoy", "/api/analiz/risk-turleri", "/api/analiz/fiyat",
         "/api/products/", "/api/analytics/uyum", "/api/orders/items"]
# yanıtın isteği yankılayan alanları (süzgeç metni / dönem) karşılaştırmaya girmez
YANKI = {"period", "donem", "filtre", "filters", "year", "company_id", "yil", "firma", "suzgec"}

TED = ["Uyd Tedarik Alfa Ltd. Şti.", "Uyd Tedarik Beta Ltd. Şti.", "Uyd Tedarik Gama Ltd. Şti."]


def _siparisler():
    rows, n = [], 0
    for yil, ay_fiyat in ((2024, 100.0), (2025, 140.0)):
        for firma in ("01", "02"):
            for urun in range(4):
                for tekrar in range(3):
                    # ürün 0: hep Alfa · ürün 1: 2024 Alfa, 2025 Beta · ürün 2: firma 01 Alfa, 02 Beta · ürün 3: Gama
                    ted = {0: 0, 1: 0 if yil == 2024 else 1, 2: 0 if firma == "01" else 1, 3: 2}[urun]
                    fiyat = ay_fiyat * (1 + urun) + tekrar * 7
                    miktar = 400 + 10 * tekrar
                    n += 1
                    rows.append([f"UYD-{yil}-{n}", firma, TED[ted], f"Uyd Parça {urun}", f"UP-{urun:03d}",
                                 f"{5 + tekrar * 7:02d}.{3 + tekrar:02d}.{yil}", miktar, fiyat, round(miktar * fiyat, 2),
                                 "TRY"])
    return rows


def _teklifler():
    rows = []
    for yil in (2024, 2025):
        for firma in ("01", "02"):
            for g in range(3):
                for t in range(3):
                    rows.append([f"UYD-{yil}-{g + 1}", f"RFQ-{yil}-{firma}-{g}", firma, TED[t], f"Uyd Parça {g}",
                                 100.0 + 5 * t + g, 10, "TRY", f"02.03.{yil}"])
    return rows


def _talepler():
    return [[f"UYD-T-{yil}-{firma}-{i}", firma, f"Uyd Parça {i % 4}", f"UP-{i % 4:03d}", 5 + i, "Adet",
             f"01.03.{yil}", f"uyd.kisi{i % 2}", "Uyd Bakım"]
            for yil in (2024, 2025) for firma in ("01", "02") for i in range(6)]


@pytest.fixture
def veri(admin_client, db_path):
    pj = _paket(admin_client, ("v.xlsx", _kitap([("Siparişler", [H_SIP] + _siparisler()),
                                                ("Teklifler", [H_TEK] + _teklifler()),
                                                ("Talepler", [H_TAL] + _talepler())])))
    kids = [k["kaynak"] for k in pj["kaynaklar"] if k["durum"] in ("hazir", "onay_bekler")]
    j = _uygula(admin_client, pj, _onayli(pj, *kids))
    assert j["ok"], j
    db = sqlite3.connect(db_path)
    try:
        ted = dict(db.execute("SELECT name, id FROM suppliers").fetchall())
        firma = dict(db.execute("SELECT code, id FROM companies").fetchall())
    finally:
        db.close()
    return admin_client, [ted[TED[0]], ted[TED[1]]], firma


def _temiz(o):
    if isinstance(o, dict):
        return {k: _temiz(v) for k, v in o.items() if k not in YANKI}
    if isinstance(o, list):
        return [_temiz(x) for x in o]
    return o


def _al(c, uc, q):
    r = c.get(uc, params=q)
    assert r.status_code == 200, (uc, q, r.text[:300])
    return _temiz(r.json())


@pytest.mark.parametrize("uc", UCLAR)
def test_secimde_yil_firma_suzgeci_sonucu_degistirmez(veri, uc):
    c, ted, firma = veri
    q = {"secim": "tedarikci:" + "|".join(map(str, ted))}
    tek = _al(c, uc, q)
    for suzgec in ({"year": 2024}, {"year": 2025}, {"company_id": firma["02"]},
                   {"year": 2024, "company_id": firma["01"]}):
        assert _al(c, uc, {**q, **suzgec}) == tek, (uc, suzgec)


def test_secimsiz_suzgec_eskisi_gibi_uygulanir(veri):
    """Kontrol: veri yıl/firma süzgecine DUYARLI (yukarıdaki eşitlik boş geçmiyor) — seçimsiz süzgeç sonucu değiştirir."""
    c, _, firma = veri
    for uc in UCLAR:
        farkli = any(_al(c, uc, s) != _al(c, uc, {}) for s in ({"year": 2024}, {"company_id": firma["02"]}))
        assert farkli, uc


def test_secim_firma_yetkisini_gevsetmez(veri):
    c, ted, firma = veri
    iz = _izleyici(c, "kurgu_izle_18g", [firma["01"]])
    q = {"secim": "tedarikci:" + "|".join(map(str, ted))}
    for uc in UCLAR:
        metin = json.dumps(iz.get(uc, params=q).json(), ensure_ascii=False)
        # firma 02'nin kodu/kimliği yanıtta görünmez (yetkisiz firma)
        assert '"company_code": "02"' not in metin and '"firma": "02"' not in metin, uc
        # izinsiz firma süzgeci seçimle de 403 (seçim yetkiyi aşmaz)
        assert iz.get(uc, params={**q, "company_id": firma["02"]}).status_code == 403, uc
    # yalnız yetkili firmanın kalemleri döner (seçim firma-02 kalemlerini getirmez)
    kalem = iz.get("/api/orders/items", params={**q, "limit": 500}).json()
    assert kalem["data"] and all(k["company_code"] == "01" for k in kalem["data"])
    hepsi = c.get("/api/orders/items", params={**q, "limit": 500}).json()
    assert {k["company_code"] for k in hepsi["data"]} == {"01", "02"}


def test_kalem_ortalama_kapsam_metni_secimde_dogru(veri):
    c, ted, _ = veri
    q = {"secim": "tedarikci:" + "|".join(map(str, ted))}
    secimli = c.get("/api/orders/items", params={**q, "year": 2024}).json()["basis"]["price_avg_scope"]
    assert secimli.startswith("seçim modu") and "yıl/firma süzgeci uygulanmaz" in secimli
    secimsiz = c.get("/api/orders/items", params={"year": 2024}).json()["basis"]["price_avg_scope"]
    assert secimsiz.startswith("yıl + firma süzgeci")
