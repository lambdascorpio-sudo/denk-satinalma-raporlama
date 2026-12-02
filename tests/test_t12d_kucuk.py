"""Tur 12 T12D — sunucu küçük maddeleri (tedarikçi dışa aktarımı kısmi bakiye · Risk/Özet kilit metni katalogdan ·
yol haritası 'hesap_yok' ayrı sayılır). Tüm veri UYDURMADIR."""
import io

import openpyxl

from app.routers import analiz_ekranlari as AE
from app.services.capabilities import HESAP_YOK_NEDENI
from tests.test_t12c_kucuk import KH, KM, _bakiye_tohumla, _katalog, _yukle


def _book(resp):
    assert resp.status_code == 200, resp.text
    return openpyxl.load_workbook(io.BytesIO(resp.content))


# ─── 2. Excel dışa aktarımı: bakiye kısmi ise yanında boş cari satırı sayısı ─────────────────────

def test_tedarikci_disa_aktarimi_bakiye_kismi_sutunu(admin_client, db_path):
    _bakiye_tohumla(db_path)
    wb = _book(admin_client.get("/api/export/suppliers.xlsx", params={"sort_by": "name", "sort_dir": "asc"}))
    rows = list(wb["Tedarikçiler"].iter_rows(values_only=True))
    ac = {k: t for k, t, *_ in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)}   # 63-K B3: kısa → tam ad
    h = [ac.get(x, x) for x in rows[0]]
    ib, ie = h.index("Güncel Bakiye (TL)"), h.index("Bakiyesi Boş Cari Satırı")
    assert ie == ib + 1
    d = {r[0]: (r[ib], r[ie]) for r in rows[1:]}
    assert d["Uyd Kismi"] == (100, 1)          # kısmi toplam + 1 satır toplama girmedi
    assert d["Uyd Hepsi Bos"] == (None, 2)     # hepsi boş → bakiye boş (veri yok), 0 değil
    assert d["Uyd Tam"] == (300, None)         # eksik yok → sütun boş (0 kısmi değil)
    assert d["Uyd Carisiz"] == (None, None)
    metin = " ".join(str(c) for ws in wb.worksheets for r in ws.iter_rows(values_only=True) for c in r if c)
    assert "kısmi toplamdır" in metin          # okuyana kuralı söyler


# ─── 3. Risk / Özet kilit metni katalogdan (sabit "söz tarihi olmadan" kalmaz) ───────────────────

KATALOGDAN = {"gercek_gecikme", "bakiye_riski", "bekleyen_talep", "zamaninda", "butce"}


def test_sablonda_katalogdan_gelen_kilit_sabit_metin_tasimaz():
    for k in AE.RISK_KILITLI + AE.OZET_KILITLI:
        if k["key"] in KATALOGDAN:
            assert "neden" not in k and "gereken" not in k, k["key"]


def _kil(c, uc):
    r = c.get(f"/api/analiz/{uc}")
    assert r.status_code == 200, r.text
    return {k["key"]: k for k in r.json()["kilitli"]}


def test_kilit_metni_sutun_durumuna_gore_katalogdan(admin_client, db_path):
    s0, _ = _katalog(admin_client)
    etiket = s0["soz_teslim_tarihi"]["label"]
    r0, o0 = _kil(admin_client, "risk-turleri"), _kil(admin_client, "ozet-ek")
    for k in (r0["gercek_gecikme"], o0["zamaninda"]):
        assert k["gereken"] == etiket and k["neden"] == f"{etiket} yüklenmedi"
        assert k["sutun_durumu"] == "yok"
    assert r0["iade_riski"]["neden"] == "iade kaydı olmadan tedarikçi iade oranı hesaplanmaz"   # katalogsuz kart
    # termin (takma ad) + masraf merkezi yüklenir → sütun var ama bu sürümde hesap yok: katalog kilit nedeni
    _yukle(admin_client, KH, [["S-1", "Z01", "Uyd Ted", "Uyd Vida", 1, 10.0, "2025-03-01", "MM-1"],
                              ["S-2", "Z01", "Uyd Ted", "Uyd Pul", 1, 5.0, "2025-03-05", "MM-2"]], KM)
    r1, o1 = _kil(admin_client, "risk-turleri"), _kil(admin_client, "ozet-ek")
    for k in (o1["butce"],):
        assert k["neden"] == HESAP_YOK_NEDENI and k["sutun_durumu"] in ("var", "kismi")
    # T13D: termin yüklüyse gecikme/zamanında HESAPLANIR — kilit kartı "hesap yok" demez, listeden düşer
    assert "gercek_gecikme" not in r1 and "zamaninda" not in o1
    for k in list(r1.values()) + list(o1.values()):
        assert "söz tarihi olmadan" not in k["neden"]


# ─── 4. Yol haritası: hesabı yazılmamış analiz "sütun eklenirse açılır" sayılmaz ─────────────────

def test_yol_haritasi_hesap_yok_ayri_sayilir(admin_client):
    k = admin_client.get("/api/capabilities/katalog").json()
    oz, an = k["ozet"], k["analizler"]
    hy = [a for a in an if a.get("hesap_yok")]
    assert hy and oz["hesap_yok"] == sum(1 for a in hy if a["durum"] not in ("acik", "kapsam_disi"))
    assert oz["acilacak_analiz"] == oz["toplam"] - oz["acik"] - oz.get("kapsam_disi", 0) - oz["hesap_yok"]
    hy_ad = {a["baslik"] for a in hy}
    for s in k["sutunlar"]:
        assert not (set(s["analizler"]) & hy_ad), s["key"]      # sütun "şunları açar" listesinde hesap_yok yok
        assert s["analiz"] == len(s["analizler"])
    s = {x["key"]: x for x in k["sutunlar"]}
    # söz tarihi sütununun tüm analizleri hesap_yok → eklemek analiz açmaz
    assert s["soz_teslim_tarihi"]["analiz"] == sum(
        1 for a in an if "soz_teslim_tarihi" in a["eksik"] and not a.get("hesap_yok"))
