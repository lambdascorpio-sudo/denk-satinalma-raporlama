"""Tur 61-D — BORC kapanışları (uydurma fixture; gerçek veri YOK).

B9: kapalı bulgu yeni veride yeniden açılır (davranış korunur); profil / kişi önizlemesinde (salt okur) GET /api/bulgular
    ve /excel finding_state / finding_history YAZMAZ — yanıt yine "yeniden açıldı" gösterir; kayıt önizleme dışındaki
    ilk okumada düşer.
B7: gelen kaydı teslim anındaki paylaşım yolunu mevcut `kapsam` JSON'unda taşır (`yol`, yeni sütun yok); "hedef dışı"
    nedeni ayrılır: sahip hedefi değiştirdi / alıcının profili değişti. Yolsuz eski kayıtta ortak metin kalır; `yol`
    yanıta girmez.
"""
import json
import sqlite3

from tests import test_bulgular as TB
from tests.test_bulgular import ortam  # noqa: F401  (fikstür)
from tests.test_r3_paylasim_zamanlama import TANIM
from tests.test_t60b_gozuyle_bak import CIK, ONIZLE, _paylas, r3  # noqa: F401  (fikstürler)

KURAL = "son-alim-pahali"


def _db(path, sql, params=()):
    c = sqlite3.connect(path)
    try:
        rows = c.execute(sql, params).fetchall()
        c.commit()
        return rows
    finally:
        c.close()


def _yeni_veri(db_path):
    """test_bulgular.test_kapatilan_bulgu_yeni_veride_yeniden_acilir ile AYNI ek: son-alim-pahali imzası değişir."""
    _db(db_path, "INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate,"
                 " source, order_type) VALUES(10,'O10',1,1,'2025-03-20','TRY',1.0,'SA','PO001')")
    _db(db_path, "INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax) "
                 "VALUES(10,10,1,10,150,1500)")


def _durum_db(db_path):
    return [r[0] for r in _db(db_path, "SELECT durum FROM finding_state WHERE kural=?", (KURAL,))]


def _yeni_veri_kaydi(db_path):
    return _db(db_path, "SELECT COUNT(*) FROM finding_history WHERE kural=? AND eylem='yeni_veri'", (KURAL,))[0][0]


# ═══ B9 ══════════════════════════════════════════════════════════════════════════════════════════════════════════════

def test_b9_kisi_onizlemesi_yeni_veride_durum_yazmaz(ortam, db_path):  # noqa: F811
    a = ortam
    _, uid = TB._izleyici(a, "murat", tum=True)                    # kısıtsız kişi: durum görünür, yeniden açma sınanır
    assert TB._eylem(a, KURAL, "kapat", neden="beklenen").status_code == 200
    _yeni_veri(db_path)
    assert a.post(ONIZLE, json={"user_id": uid}).status_code == 200
    try:
        assert TB._kural(a.get(TB.URL), KURAL)["durum"] == "yeniden_acildi"     # görünüm aynı
        assert a.get("/api/bulgular/excel").status_code == 200                  # Excel de aynı ucu okur
        assert _durum_db(db_path) == ["kapatildi"] and _yeni_veri_kaydi(db_path) == 0   # ama YAZILMADI
    finally:
        a.post(CIK)
    # önizleme dışında davranış korunur: ilk okuma sistem kaydını düşer, bir kez
    assert TB._kural(a.get(TB.URL), KURAL)["durum"] == "yeniden_acildi"
    assert _durum_db(db_path) == ["yeniden_acildi"] and _yeni_veri_kaydi(db_path) == 1
    g = a.get("/api/bulgular/gecmis", params={"kural": KURAL}).json()["rows"]
    assert g[0]["eylem"] == "yeni_veri" and g[0]["sistem"] is True
    a.get(TB.URL)
    assert _yeni_veri_kaydi(db_path) == 1


def test_b9_profil_onizlemesi_yeni_veride_durum_yazmaz(ortam, db_path):  # noqa: F811
    a = ortam
    _, uid = TB._izleyici(a, "selin", tum=True)
    pid = _db(db_path, "SELECT profile_id FROM users WHERE id=?", (uid,))[0][0]
    assert TB._eylem(a, KURAL, "kapat", neden="beklenen").status_code == 200
    _yeni_veri(db_path)
    assert a.post("/api/auth/profil-onizle", json={"profile_id": pid}).status_code == 200
    try:
        r = a.get(TB.URL)
        assert r.status_code == 200
        assert _durum_db(db_path) == ["kapatildi"] and _yeni_veri_kaydi(db_path) == 0
    finally:
        a.post(CIK)
    assert TB._kural(a.get(TB.URL), KURAL)["durum"] == "yeniden_acildi"
    assert _durum_db(db_path) == ["yeniden_acildi"] and _yeni_veri_kaydi(db_path) == 1


# ═══ B7 ══════════════════════════════════════════════════════════════════════════════════════════════════════════════

def _gelen(c, gid):
    r = c.get(f"/api/raporlar/gelen/{gid}")
    assert r.status_code == 200, r.text
    return r.json()


def test_b7_teslim_yolu_kapsam_jsonunda_yanita_girmez(r3):  # noqa: F811
    a, ayse, ids, db = r3["admin"], r3["ayse"], r3["ids"], r3["db"]
    rid = a.post("/api/raporlar", json={"name": "Yol", "tanim": TANIM}).json()["id"]
    gid = _paylas(a, rid, [ids["ayse"]])["teslim"]["kisiler"][0]["gelen_id"]
    ham = json.loads(_db(db, "SELECT kapsam FROM gelen_raporlar WHERE id=?", (gid,))[0][0])
    assert ham["yol"] == [["kullanici", ids["ayse"]]] and ham["paylasim"] is True
    g = _gelen(ayse, gid)
    assert "yol" not in (g["kapsam"] or {}) and g["rapor_erisim"] == "acik" and g["rapor_erisim_nedeni"] is None
    assert all("yol" not in (x.get("kapsam") or {}) for x in ayse.get("/api/raporlar/gelen").json()["kayitlar"])


def test_b7_hedef_disi_nedeni_sahip_hedefi_degistirdi(r3):  # noqa: F811
    a, ayse, ids = r3["admin"], r3["ayse"], r3["ids"]
    rid = a.post("/api/raporlar", json={"name": "Hedef", "tanim": TANIM}).json()["id"]
    gid = _paylas(a, rid, [ids["ayse"]])["teslim"]["kisiler"][0]["gelen_id"]
    _paylas(a, rid, [ids["mert"]])                                    # sahibi hedefi değiştirdi (Ayşe çıktı)
    g = _gelen(ayse, gid)
    assert g["rapor_erisim"] == "hedef_disi" and g["rapor_erisim_nedeni"] == "hedef_degisti"
    assert "sahibi paylaşım hedeflerini değiştirdi" in g["rapor_erisim_mesaji"]


def test_b7_hedef_disi_nedeni_profil_degisti(r3):  # noqa: F811
    a, ayse, ids, db = r3["admin"], r3["ayse"], r3["ids"], r3["db"]
    rid = a.post("/api/raporlar", json={"name": "Profil", "tanim": TANIM}).json()["id"]
    p_a = _db(db, "SELECT profile_id FROM users WHERE id=?", (ids["ayse"],))[0][0]
    r = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "profil", "id": p_a}]})
    assert r.status_code == 200, r.text
    gid = next(k["gelen_id"] for k in r.json()["teslim"]["kisiler"] if k["id"] == ids["ayse"])
    ham = json.loads(_db(db, "SELECT kapsam FROM gelen_raporlar WHERE id=?", (gid,))[0][0])
    assert ham["yol"] == [["profil", p_a]]
    p_b = _db(db, "SELECT id FROM access_profiles WHERE id != ? AND builtin = 'izleyici'", (p_a,))[0][0]
    _db(db, "UPDATE users SET profile_id=? WHERE id=?", (p_b, ids["ayse"]))          # profil hedefi duruyor, Ayşe çıktı
    g = _gelen(ayse, gid)
    assert g["rapor_erisim"] == "hedef_disi" and g["rapor_erisim_nedeni"] == "profil_degisti"
    assert "rolünüz (profiliniz) değişti" in g["rapor_erisim_mesaji"]


def test_b7_yolsuz_eski_kayit_ortak_metin(r3):  # noqa: F811
    a, ayse, ids, db = r3["admin"], r3["ayse"], r3["ids"], r3["db"]
    rid = a.post("/api/raporlar", json={"name": "Eski", "tanim": TANIM}).json()["id"]
    gid = _paylas(a, rid, [ids["ayse"]])["teslim"]["kisiler"][0]["gelen_id"]
    _db(db, "UPDATE gelen_raporlar SET kapsam = json_remove(kapsam, '$.yol') WHERE id=?", (gid,))   # 61-D öncesi kayıt
    _paylas(a, rid, [ids["mert"]])
    g = _gelen(ayse, gid)
    assert g["rapor_erisim"] == "hedef_disi" and g["rapor_erisim_nedeni"] is None
    assert "paylaşım hedefleri ya da rolünüz değişti" in g["rapor_erisim_mesaji"]          # birini uydurmaz
