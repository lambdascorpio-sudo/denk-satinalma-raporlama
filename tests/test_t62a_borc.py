"""Tur 62-A — BORC B8 · B11.

B8: paylaşım teslimi (Ş4 10 dk) ve "Şimdi gönder" 60 sn penceresi süreç belleğinde değil VERİTABANINDA — iki istek/iki
    süreç aynı alıcıya ikinci kayıt yazamaz; pencere başka sürecin tetiklemesini görür. Şema değişmedi.
B11: çok yollu teslimde "hedef dışı" metni hangi hedefin düştüğünü söyler.
"""
import json
import sqlite3
import sys
import threading
import time
from datetime import datetime, timedelta

import pytest

from app.database import get_db
from app.routers import raporlar as RR
from app.services import rapor_paylasim as P
from tests.test_r3_paylasim_zamanlama import TANIM
from tests.test_t60b_gozuyle_bak import _paylas, r3  # noqa: F401  (fikstür)


def _db(path, sql, params=()):
    c = sqlite3.connect(path)
    try:
        out = c.execute(sql, params).fetchall()
        c.commit()
        return out
    finally:
        c.close()


def _gelen_sayisi(db, uid, rid=None, zid=None):
    if zid is not None:
        return _db(db, "SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id=? AND zamanlama_id=?", (uid, zid))[0][0]
    return _db(db, "SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id=? AND rapor_id=?", (uid, rid))[0][0]


def _ayni_anda(n, is_):
    """n iş parçacığını engelde hizalayıp aynı anda koşturur; yanıtları döner."""
    engel = threading.Barrier(n)
    out, hata = [None] * n, []

    def kos(k):
        try:
            engel.wait()
            out[k] = is_()
        except BaseException as e:      # noqa: BLE001 — iş parçacığı hatası testte görünsün
            hata.append(e)
    th = [threading.Thread(target=kos, args=(k,)) for k in range(n)]
    for t in th:
        t.start()
    for t in th:
        t.join(60)
    assert not hata, hata
    return out


# ═══ B8-1 · Paylaşım: önceki hedef okuması → yazma tek veritabanı işlemi ════════════════════════════════════════════

def test_b8_paylasim_bayat_onceki_okumasi_kilitte_tazelenir(r3, monkeypatch):
    """Başka süreç araya girdi: kilit öncesi okuma bayat ([]), kilit içindeki taze ([ayşe]) — ayşe YENİ sayılmaz."""
    a, ids, db = r3["admin"], r3["ids"], r3["db"]
    rid = a.post("/api/raporlar", json={"name": "Bayat", "tanim": TANIM}).json()["id"]
    assert _paylas(a, rid, [ids["ayse"]])["teslim"]["gonderilen"] == 1
    gercek, cagri = RR._paylasim_hedefleri, {"n": 0}

    def bayat_ilk(conn, r):
        cagri["n"] += 1
        return [] if cagri["n"] == 1 else gercek(conn, r)
    monkeypatch.setattr(RR, "_paylasim_hedefleri", bayat_ilk)
    monkeypatch.setattr(P, "YENIDEN_ARALIK_DK", -2)          # Ş4 süzgeci + yazma koşulu devre dışı: yalnız taze okuma
    t = _paylas(a, rid, [ids["ayse"]])["teslim"]
    assert t["gonderilen"] == 0 and cagri["n"] == 2
    assert _gelen_sayisi(db, ids["ayse"], rid=rid) == 1
    son = _db(db, "SELECT detail FROM audit_log WHERE action='rapor_paylasim' ORDER BY id DESC LIMIT 1")[0][0]
    assert json.loads(son)["onceki"] == [["kullanici", ids["ayse"]]]           # denetim de taze listeyi yazar


# ═══ B8-2 · Paylaşım: teslim yazma anında koşullu (Ş4 süzgeci bayat olsa da tek kayıt) ═════════════════════════════

def test_b8_paylasim_on_suzgec_bayatken_yazma_ani_ikinci_kaydi_yazmaz(r3, monkeypatch):
    a, ids, db = r3["admin"], r3["ids"], r3["db"]
    rid = a.post("/api/raporlar", json={"name": "Yazma ani", "tanim": TANIM}).json()["id"]
    assert _paylas(a, rid, [ids["ayse"]])["teslim"]["gonderilen"] == 1
    monkeypatch.setattr(P, "yakinda_teslim_alanlar", lambda *_a, **_k: set())   # öteki süreç ön süzgeçten önce
    t = _paylas(a, rid, [ids["ayse"]], yeniden=[ids["ayse"]])["teslim"]
    assert (t["gonderilen"], t["yeniden_atlanan"], t["alici"], t["kisiler"]) == (0, 1, 0, [])
    assert _gelen_sayisi(db, ids["ayse"], rid=rid) == 1


def test_b8_paylasim_eszamanli_iki_put_tek_teslim(r3):
    a, ids, db = r3["admin"], r3["ids"], r3["db"]
    for tur in range(5):
        rid = a.post("/api/raporlar", json={"name": f"Esz {tur}", "tanim": TANIM}).json()["id"]
        yanit = _ayni_anda(2, lambda: a.put(f"/api/raporlar/{rid}/paylasim",
                                            json={"hedefler": [{"tur": "kullanici", "id": ids["ayse"]}]}))
        assert all(r.status_code == 200 for r in yanit), [r.text for r in yanit]
        assert sum(r.json()["teslim"]["gonderilen"] for r in yanit) == 1, tur
        assert _gelen_sayisi(db, ids["ayse"], rid=rid) == 1, tur


# ═══ B8-3 · "Şimdi gönder" penceresi veritabanında ════════════════════════════════════════════════════════════════

@pytest.fixture
def saat(monkeypatch):
    an = {"t": datetime(2026, 10, 17, 9, 31, 5)}
    monkeypatch.setattr(RR, "_simdi", lambda: an["t"])
    return an


def _zamanlama(a, uid, ad="Simdi"):
    rid = a.post("/api/raporlar", json={"name": ad, "tanim": TANIM}).json()["id"]
    r = a.post("/api/raporlar/zamanlamalar", json={
        "rapor_id": rid, "siklik": "aylik", "gun": 28, "saat": "08:00", "kayan_donem": "sabit",
        "alicilar": [{"tur": "kullanici", "id": uid}]})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _simdi(a, zid):
    r = a.put(f"/api/raporlar/zamanlamalar/{zid}", json={"simdi_gonder": True})
    assert r.status_code == 200, r.text
    return r.json()["simdi"]


def _pencere_kayitlari(db, zid):
    return [json.loads(r[0]) | {"ok": r[1]} for r in _db(
        db, "SELECT detail, ok FROM audit_log WHERE action=? AND target=? ORDER BY id", (RR.SIMDI_EYLEMI, str(zid)))]


def test_b8_simdi_penceresi_baska_surecin_tetiklemesini_gorur(r3, saat):
    """Başka süreç 09:30:30'da tetikledi ve koşusu yarıda kaldı ("hata", yalnız veritabanında iz): 09:31:05 basışı AYNI
    vadeyle (09:30) devralır; pencere uzamaz."""
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    _db(db, "INSERT INTO audit_log(action, target, detail, ok) VALUES (?,?,?,0)",
        (RR.SIMDI_EYLEMI, str(zid), json.dumps({"zamanlama_id": zid, "an": "2026-10-17T09:30:30",
                                                 "vade": "2026-10-17T09:30:00", "durum": "hata"})))
    s = _simdi(a, zid)
    assert s["vade"] == "2026-10-17 09:30" and s["gonderilen"] == 1
    k = _pencere_kayitlari(db, zid)
    assert len(k) == 1 and (k[0]["durum"], k[0]["ok"]) == ("tamam", 1)          # tetikleme sayılmadı, devralındı
    saat["t"] = datetime(2026, 10, 17, 9, 31, 20)                                 # pencere içi, koşu tamam: hesap yok
    s = _simdi(a, zid)
    assert (s["gonderilen"], s["zaten_alindi"], s["pencere"]) == (0, 1, "tamam")
    saat["t"] = datetime(2026, 10, 17, 9, 31, 31)                                 # dış tetiklemeden 61 sn: yeni tetikleme
    s = _simdi(a, zid)
    assert s["vade"] == "2026-10-17 09:31" and s["gonderilen"] == 1
    son = _pencere_kayitlari(db, zid)[-1]
    surec = son.pop("surec")                      # Tur 62-A9: sahip süreç (kimlik, pid, makine, başlangıç, kalp)
    assert surec["baslangic"] == "2026-10-17T09:31:31" and surec["makine"] == RR._MAKINE
    assert son == {"zamanlama_id": zid, "an": "2026-10-17T09:31:31",
                   "vade": "2026-10-17T09:31:00", "durum": "tamam", "ok": 1,
                   "sonuc": {"alici": 1, "bos_yetki": 0, "veri_yok": 0,   # Ş2 sayaçlar
                             "gonderilmeyen_veri_yok": 0, "hata": 0}}


def test_b8_zamanlama_yazma_ani_kosulu_tek_kayit_ve_gecmis_temiz(r3, monkeypatch):
    """Aynı vadeyle iki koşu (ön süzgeç bayat): ikincisi yazma anında durur, "hata" diye koşu kaydı yazmaz."""
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    monkeypatch.setattr(P, "_zaten_alindi", lambda *_a, **_k: False)
    vade = datetime(2026, 10, 17, 9, 30)
    conn = get_db()
    try:
        z = conn.execute("SELECT * FROM rapor_zamanlama WHERE id=?", (zid,)).fetchone()
        assert P.calistir_zamanlama(conn, z, vade)["gonderilen"] == 1
        s = P.calistir_zamanlama(conn, z, vade)
    finally:
        conn.close()
    assert (s["gonderilen"], s["zaten_alindi"], s["hata"]) == (0, 1, 0)
    assert _gelen_sayisi(db, uid, zid=zid) == 1
    kosu = _db(db, "SELECT json_extract(detail,'$.sonuc') FROM audit_log WHERE action='zamanlanmis_kosu' "
                   "AND json_extract(detail,'$.zamanlama_id')=?", (zid,))
    assert [k[0] for k in kosu] == ["gonderildi"]


def test_b8_simdi_eszamanli_ikinci_basis_hesaba_baslamaz(r3, saat, monkeypatch):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    gercek, cagri = P.calistir_zamanlama, []

    def yavas(conn, z, vade):
        cagri.append(z["id"])
        time.sleep(1.0)                                  # ilk koşu sürerken ikinci basış gelsin
        return gercek(conn, z, vade)
    monkeypatch.setattr(P, "calistir_zamanlama", yavas)
    for tur in range(3):
        zid = _zamanlama(a, uid, f"Simdi {tur}")
        yanit = _ayni_anda(2, lambda: a.put(f"/api/raporlar/zamanlamalar/{zid}", json={"simdi_gonder": True}))
        assert all(r.status_code == 200 for r in yanit), [r.text for r in yanit]
        s = [r.json()["simdi"] for r in yanit]
        assert cagri.count(zid) == 1, (tur, s)                                    # hesap tek kez
        assert sum(x["gonderilen"] for x in s) == 1 and [x.get("atlandi") for x in s].count(RR.SIMDI_SURUYOR) == 1, s
        assert _gelen_sayisi(db, uid, zid=zid) == 1, tur
        assert len(_pencere_kayitlari(db, zid)) == 1                              # tek tetikleme


def test_b8_simdi_hesap_hata_verirse_pencere_kilitlemez(r3, saat, monkeypatch):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    gercek = P.calistir_zamanlama
    monkeypatch.setattr(P, "calistir_zamanlama", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("kasten")))
    with pytest.raises(RuntimeError):
        a.put(f"/api/raporlar/zamanlamalar/{zid}", json={"simdi_gonder": True})
    k = _pencere_kayitlari(db, zid)
    assert len(k) == 1 and (k[0]["durum"], k[0]["ok"]) == ("hata", 0)
    monkeypatch.setattr(P, "calistir_zamanlama", gercek)
    saat["t"] = datetime(2026, 10, 17, 9, 31, 30)                                 # aynı pencere, 25 sn sonra
    s = _simdi(a, zid)
    assert s["gonderilen"] == 1 and s["vade"] == "2026-10-17 09:31" and "atlandi" not in s
    assert [x["durum"] for x in _pencere_kayitlari(db, zid)] == ["tamam"]


def test_b8_silinen_zamanlamanin_penceresi_ayni_kimlikli_yenisine_gecmez(r3, saat):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    saat["t"] = datetime(2026, 10, 17, 9, 30, 40)
    eski = _zamanlama(a, uid, "Eski")
    assert _simdi(a, eski)["vade"] == "2026-10-17 09:30"
    assert a.delete(f"/api/raporlar/zamanlamalar/{eski}").status_code == 200
    yeni = _zamanlama(a, uid, "Yeni")
    assert yeni == eski                                                           # SQLite kimliği yeniden kullandı
    saat["t"] = datetime(2026, 10, 17, 9, 31, 10)                                 # eski tetiklemeden 30 sn: pencere içi
    s = _simdi(a, yeni)
    assert s["vade"] == "2026-10-17 09:31" and s["gonderilen"] == 1 and "pencere" not in s


# ═══ B11 · Çok yollu teslimde hangi hedef düştü ════════════════════════════════════════════════════════════════════

def _cok_yollu(r3):
    a, ids, db = r3["admin"], r3["ids"], r3["db"]
    rid = a.post("/api/raporlar", json={"name": "Cok yol", "tanim": TANIM}).json()["id"]
    p_a = _db(db, "SELECT profile_id FROM users WHERE id=?", (ids["ayse"],))[0][0]
    r = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": ids["ayse"]},
                                                                  {"tur": "profil", "id": p_a}]})
    assert r.status_code == 200, r.text
    gid = next(k["gelen_id"] for k in r.json()["teslim"]["kisiler"] if k["id"] == ids["ayse"])
    ham = json.loads(_db(db, "SELECT kapsam FROM gelen_raporlar WHERE id=?", (gid,))[0][0])
    assert ham["yol"] == [["kullanici", ids["ayse"]], ["profil", p_a]]
    p_ad = _db(db, "SELECT name FROM access_profiles WHERE id=?", (p_a,))[0][0]
    return a, rid, gid, p_a, p_ad


def _gelen(c, gid):
    r = c.get(f"/api/raporlar/gelen/{gid}")
    assert r.status_code == 200, r.text
    return r.json()


def test_b11_kisi_hedefi_kalkti_profil_duruyor_rol_degisti(r3):
    a, rid, gid, p_a, p_ad = _cok_yollu(r3)
    ids, db = r3["ids"], r3["db"]
    r = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "profil", "id": p_a}]})   # kişi kalktı
    assert r.status_code == 200, r.text
    p_b = _db(db, "SELECT id FROM access_profiles WHERE id != ? AND builtin = 'izleyici'", (p_a,))[0][0]
    _db(db, "UPDATE users SET profile_id=? WHERE id=?", (p_b, ids["ayse"]))                        # rolü değişti
    g = _gelen(r3["ayse"], gid)
    assert g["rapor_erisim"] == "hedef_disi" and g["rapor_erisim_nedeni"] == "hedef_ve_profil_degisti"
    m = g["rapor_erisim_mesaji"]
    assert "sahibi kaldırdı: kişi olarak siz" in m
    assert f"hedefte duruyor ama rolünüz (profiliniz) değişti: “{p_ad}” profili" in m
    liste = next(x for x in r3["ayse"].get("/api/raporlar/gelen").json()["kayitlar"] if x["id"] == gid)
    assert liste["rapor_erisim_mesaji"] == m                                   # kart ve ayrıntı aynı metin


def test_b11_iki_hedef_de_kalkti_ikisini_de_adlandirir(r3):
    a, rid, gid, _p_a, p_ad = _cok_yollu(r3)
    _paylas(a, rid, [r3["ids"]["mert"]])                       # ikisi de kalktı (paylaşım sürüyor: mert)
    g = _gelen(r3["ayse"], gid)
    assert g["rapor_erisim"] == "hedef_disi" and g["rapor_erisim_nedeni"] == "hedef_degisti"
    assert f"sahibi kaldırdı: kişi olarak siz, “{p_ad}” profili" in g["rapor_erisim_mesaji"]
    assert "rolünüz" not in g["rapor_erisim_mesaji"]


# ═══ Tur 62-A4 (DOGRULAMA-62A) · B1/B2 saat kilit içinde, gerçek eşzamanlılık · Ş2/Ş3/Ş4 ═══════════════════════════

def test_b1_saat_yazma_kilidi_altinda_okunur(r3, monkeypatch):
    """Saat okunurken veritabanı yazma kilidi BU basışta olmalı: başka bağlantı o an yazma kilidi ALAMAZ. Saat kilitten
    önce okunursa (B1) ya da işlem düz BEGIN ise (B2 — kilit ilk yazımda alınır) yoklama kilidi alır → kırmızı.
    Tur 84: PUT yanıtındaki liste satırı (`_gonderim_durumu`) ve kalp atışı (`_Kalp._at`) da saati okur; ikisi salt
    gösterim/kalp, pencere kararı DEĞİL, kilit aramaz. Karar okuması tam bir kez ve kilitli; başka okuyan çıkarsa kırmızı."""
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    yoklama = []

    def saat():
        c = sqlite3.connect(db, timeout=0, isolation_level=None)
        try:
            c.execute("BEGIN IMMEDIATE")
            c.execute("ROLLBACK")
            durum = "kilit_bosta"
        except sqlite3.OperationalError:
            durum = "kilitli"
        finally:
            c.close()
        yoklama.append((sys._getframe(1).f_code.co_name, durum))
        return datetime(2026, 10, 17, 9, 31, 5)
    monkeypatch.setattr(RR, "_simdi", saat)
    assert _simdi(a, zid)["gonderilen"] == 1
    assert [d for ad, d in yoklama if ad == "_simdi_al"] == ["kilitli"], yoklama
    assert {ad for ad, _ in yoklama} <= {"_simdi_al", "_gonderim_durumu", "_at"}, yoklama


def test_b1_saati_okuyup_bekleyen_basis_ikinci_teslim_uretmez(r3, monkeypatch):
    """DOGRULAMA-62A B1 deterministik yarış (iş parçacığı): A saati 09:30:59.950'de okur ve takılır; B 09:31:00.050'de
    okur. Saat kilitten önce okunursa B kilidi önce alır, A pencereyi dışarıda sayar → vade 09:30 + 09:31 = iki rapor."""
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    saatler = {"A": datetime(2026, 10, 17, 9, 30, 59, 950000), "B": datetime(2026, 10, 17, 9, 31, 0, 50000)}
    a_okudu = threading.Event()

    def saat():
        ad = threading.current_thread().name
        if ad == "A" and not a_okudu.is_set():
            a_okudu.set()
            time.sleep(0.6)                              # saat okundu, iş parçacığı burada takıldı
        return saatler.get(ad, saatler["B"])
    monkeypatch.setattr(RR, "_simdi", saat)
    gercek, cagri = P.calistir_zamanlama, []
    monkeypatch.setattr(P, "calistir_zamanlama", lambda conn, z, vade: (cagri.append(vade), gercek(conn, z, vade))[1])
    out, hata = {}, []

    def bas(ad):
        try:
            if ad == "B":
                assert a_okudu.wait(10)
            conn = get_db()
            try:
                out[ad] = RR._simdi_gonder(conn, zid, None)
            finally:
                conn.close()
        except BaseException as e:      # noqa: BLE001
            hata.append(e)
    th = [threading.Thread(target=bas, args=(ad,), name=ad) for ad in ("A", "B")]
    for t in th:
        t.start()
    for t in th:
        t.join(60)
    assert not hata, hata
    assert len(cagri) == 1, (cagri, out)                                          # hesap tek kez
    assert _gelen_sayisi(db, uid, zid=zid) == 1, out
    assert [k["vade"] for k in _pencere_kayitlari(db, zid)] == ["2026-10-17T09:30:00"]


# ─── Çok süreç (gerçek ayrı Python süreçleri; DOGRULAMA-62A scratch isci.py + test_cok_surec.py buraya taşındı) ──────
# Süreç başlatmak pahalı (uygulama içe aktarımı): her süreç bir kez açılır, turları kapı dosyalarıyla sırayla koşar.
ISCI = r"""
import json, os, sys, time
WT, db, mode, hids, uid, admin, kapi = sys.argv[1], sys.argv[2], sys.argv[3], [int(x) for x in sys.argv[4].split(",")], \
    int(sys.argv[5]), int(sys.argv[6]), sys.argv[7]
os.environ["DENK_ZAMANLAYICI"] = "0"
sys.path.insert(0, WT)
import app.database as D
D.DB_PATH = db
from datetime import datetime
from app.routers import raporlar as RR
from app.services import rapor_paylasim as P
TUR = {"i": 0}
if os.environ.get("YAVAS"):
    g = P.calistir_zamanlama
    def yavas(*a, **k):
        time.sleep(float(os.environ["YAVAS"])); return g(*a, **k)
    P.calistir_zamanlama = yavas
if os.environ.get("KALP"):                       # Tur 62-A9: kalp atışı aralığı (sn)
    RR.SIMDI_KALP_SN = float(os.environ["KALP"])
if os.environ.get("ASILI"):                      # Tur 62-A9: koşu ortasında takıl (işaret bırak) — test süreci öldürür
    def asili(*a, **k):
        open(os.environ["ASILI"], "w").close(); time.sleep(120)
    P.calistir_zamanlama = asili
if os.environ.get("ONSUZGEC_YOK"):
    P._zaten_alindi = lambda *a, **k: False
    P.yakinda_teslim_alanlar = lambda *a, **k: set()
if os.environ.get("SAAT"):                       # sabit saat; SAAT_BEKLE: saat okununca işaret bırak ve takıl
    _t = datetime.fromisoformat(os.environ["SAAT"])
    def _saat():
        isaret = os.environ.get("ISARET", "") + str(TUR["i"])
        if os.environ.get("SAAT_BEKLE") and not os.path.exists(isaret):
            open(isaret, "w").close()
            time.sleep(float(os.environ["SAAT_BEKLE"]))
        return _t
    RR._simdi = _saat
for i, hid in enumerate(hids):
    TUR["i"] = i
    open(f"{kapi}.{i}.hazir.{os.getpid()}", "w").close()
    while not os.path.exists(f"{kapi}.{i}.git"):
        time.sleep(0.0005)
    if os.environ.get("ONCE_BEKLE"):             # öteki süreç bu turda saatini okuyana kadar bekle
        _son = time.time() + 30
        while not os.path.exists(os.environ["ONCE_BEKLE"] + str(i)) and time.time() < _son:
            time.sleep(0.0005)
    t0 = time.time()
    conn = D.get_db()
    try:
        u = dict(conn.execute("SELECT * FROM users WHERE id=?", (admin,)).fetchone())
        if mode == "simdi":
            r = RR._simdi_gonder(conn, hid, u)
        elif mode == "teslim":
            r = P.paylasim_teslim(conn, hid, [uid], admin, istek_no="x")
        elif mode == "put":
            r = RR.paylasim_degistir(hid, RR.PaylasimBody(hedefler=[{"tur": "kullanici", "id": uid}]),
                                     P.sahte_istek(), u)["teslim"]
        elif mode == "zkosu":
            z = conn.execute("SELECT * FROM rapor_zamanlama WHERE id=?", (hid,)).fetchone()
            r = P.calistir_zamanlama(conn, z, datetime(2026, 10, 17, 9, 30))
        print(json.dumps({"tur": i, "ok": True, "sn": round(time.time() - t0, 3), "r": r}, default=str,
                         ensure_ascii=False), flush=True)
    except Exception as e:
        print(json.dumps({"tur": i, "ok": False, "sn": round(time.time() - t0, 3), "e": repr(e)}, ensure_ascii=False),
              flush=True)
    finally:
        conn.close()
"""


def _kos_surecler(tmp_path, db, isler, hids, uid, admin):
    """isler: süreç başına (mod, ek ortam); hids: tur başına kayıt kimliği. Her turda süreçler hazır olunca aynı anda
    başlar. Dönüş: tur başına süreçlerin JSON yanıtları."""
    import glob
    import os
    import pathlib
    import subprocess
    import sys
    isci = tmp_path / "isci.py"
    isci.write_text(ISCI, encoding="utf-8")
    kok = str(pathlib.Path(__file__).resolve().parent.parent)
    kapi = str(tmp_path / f"kapi{time.time_ns()}")
    ps = [subprocess.Popen([sys.executable, str(isci), kok, db, mod, ",".join(map(str, hids)), str(uid), str(admin),
                            kapi], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                           cwd=kok, env=dict(os.environ, PYTHONIOENCODING="utf-8", **ortam)) for mod, ortam in isler]
    try:
        for i in range(len(hids)):
            son = time.time() + 120
            while len(glob.glob(f"{kapi}.{i}.hazir.*")) < len(ps) and time.time() < son \
                    and all(p.poll() is None for p in ps):
                time.sleep(0.01)
            open(f"{kapi}.{i}.git", "w").close()
        out = [[None] * len(ps) for _ in hids]
        for k, p in enumerate(ps):
            o, er = p.communicate(timeout=180)
            for x in o.splitlines():
                if x.startswith("{"):
                    j = json.loads(x)
                    out[j["tur"]][k] = j
            assert all(out[i][k] is not None for i in range(len(hids))), er[-3000:]
        return out
    finally:
        for p in ps:
            if p.poll() is None:
                p.kill()


def _admin_id(db):
    return _db(db, "SELECT id FROM users WHERE username='admin'")[0][0]


def test_b2_cok_surec_saati_okuyup_takilan_basis_tek_teslim(r3, tmp_path):
    """B1 + B2 gerçek eşzamanlılıkla (iki ayrı süreç, B'nin saati A'nınkinden ileri): A saati okuyup 1 sn takılır, B o
    sırada basar. Saat kilitten önce okunursa ya da işlem düz BEGIN ise A kilidi tutmaz → B tetikler, A pencereyi
    dışarıda sayar → iki vade, alıcıya iki rapor. BEGIN IMMEDIATE + saat kilit içinde → B bekler, pencereyi görür."""
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zidler = [_zamanlama(a, uid, f"B2 {tur}") for tur in range(3)]
    isaret = str(tmp_path / "a_saati_okudu")
    turlar = _kos_surecler(tmp_path, db, [
        ("simdi", {"SAAT": "2026-10-17T09:30:59.950000", "SAAT_BEKLE": "1.0", "ISARET": isaret}),
        ("simdi", {"SAAT": "2026-10-17T09:31:00.050000", "ONCE_BEKLE": isaret})], zidler, uid, _admin_id(db))
    for zid, out in zip(zidler, turlar):
        assert all(o["ok"] for o in out), out
        assert sum(o["r"]["gonderilen"] for o in out) == 1, out
        assert _gelen_sayisi(db, uid, zid=zid) == 1, out
        assert [k["vade"] for k in _pencere_kayitlari(db, zid)] == ["2026-10-17T09:30:00"], out


@pytest.mark.parametrize("ortam", [{}, {"YAVAS": "0.5"}])
def test_cok_surec_simdi_gercek_saat_tek_tetikleme(r3, tmp_path, ortam):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zidler = [_zamanlama(a, uid, f"MP {tur}") for tur in range(4)]
    for zid, out in zip(zidler, _kos_surecler(tmp_path, db, [("simdi", ortam)] * 3, zidler, uid, _admin_id(db))):
        assert all(o["ok"] for o in out), out
        assert sum(o["r"]["gonderilen"] for o in out) == 1, out
        assert _gelen_sayisi(db, uid, zid=zid) == 1
        assert len(_pencere_kayitlari(db, zid)) == 1, _pencere_kayitlari(db, zid)


@pytest.mark.parametrize("ortam", [{}, {"ONSUZGEC_YOK": "1"}])
def test_cok_surec_paylasim_teslimi_tek(r3, tmp_path, ortam):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    ridler = [a.post("/api/raporlar", json={"name": f"T {tur}", "tanim": TANIM}).json()["id"] for tur in range(4)]
    for rid, out in zip(ridler, _kos_surecler(tmp_path, db, [("teslim", ortam)] * 3, ridler, uid, _admin_id(db))):
        assert all(o["ok"] for o in out), out
        assert sum(o["r"]["gonderilen"] for o in out) == 1, out
        assert _gelen_sayisi(db, uid, rid=rid) == 1


def test_cok_surec_paylasim_put_tek(r3, tmp_path):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    ridler = [a.post("/api/raporlar", json={"name": f"P {tur}", "tanim": TANIM}).json()["id"] for tur in range(4)]
    for rid, out in zip(ridler, _kos_surecler(tmp_path, db, [("put", {})] * 3, ridler, uid, _admin_id(db))):
        assert all(o["ok"] for o in out), out
        assert sum(o["r"]["gonderilen"] for o in out) == 1, out
        assert _gelen_sayisi(db, uid, rid=rid) == 1


def test_cok_surec_zamanlama_kosusu_onsuzgecsiz_tek(r3, tmp_path):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zidler = [_zamanlama(a, uid, f"Z {tur}") for tur in range(3)]
    for zid, out in zip(zidler, _kos_surecler(tmp_path, db, [("zkosu", {"ONSUZGEC_YOK": "1"})] * 3, zidler, uid,
                                              _admin_id(db))):
        assert all(o["ok"] for o in out), out
        assert sum(o["r"]["gonderilen"] for o in out) == 1, out
        assert _gelen_sayisi(db, uid, zid=zid) == 1
        kosu = _db(db, "SELECT json_extract(detail,'$.sonuc') FROM audit_log WHERE action='zamanlanmis_kosu' "
                       "AND json_extract(detail,'$.zamanlama_id')=?", (zid,))
        assert [k[0] for k in kosu] == ["gonderildi"], kosu


# ─── Ş2 · pencere içi yanıt sayıları: bilinmeyen 0 değil ─────────────────────────────────────────────────────────

def test_s2_pencere_ici_yanit_ilk_kosunun_sayilarini_tasir(r3, saat, monkeypatch):
    """İlk koşuda alıcı boş yetkili (gitmedi): pencere içi ikinci basış "Yeni alıcı yok" demesin diye ilk koşunun
    sayıları (alıcı 1, boş yetki 1) döner; gonderilen 0 (bu basış göndermedi)."""
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    monkeypatch.setattr(P, "calistir_zamanlama", lambda conn, z, vade: {
        "vade": vade.strftime(P.ZAMAN_BICIMI), "alici": 1, "gonderilen": 0, "bos_yetki": 1, "veri_yok": 0,
        "gonderilmeyen_veri_yok": 0, "hata": 0, "zaten_alindi": 0})
    assert _simdi(a, zid)["bos_yetki"] == 1
    saat["t"] = datetime(2026, 10, 17, 9, 31, 20)
    s = _simdi(a, zid)
    assert (s["pencere"], s["alici"], s["bos_yetki"], s["gonderilen"], s["zaten_alindi"]) == ("tamam", 1, 1, 0, 0), s
    assert "atlandi" not in s


def test_s2_suruyor_yanitinda_sayilar_bilinmiyor(r3, saat):
    """Koşu sürerken sayılar bilinmez → None (0 değil); metin "sürüyor"."""
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    _db(db, "INSERT INTO audit_log(action, target, detail, ok) VALUES (?,?,?,0)",
        (RR.SIMDI_EYLEMI, str(zid), json.dumps({"zamanlama_id": zid, "an": "2026-10-17T09:30:50",
                                                 "vade": "2026-10-17T09:30:00", "durum": "suruyor"})))
    s = _simdi(a, zid)
    assert s["pencere"] == "suruyor" and s["atlandi"] == RR.SIMDI_SURUYOR and s["gonderilen"] == 0
    assert all(s[k] is None for k in ("alici", "bos_yetki", "veri_yok", "gonderilmeyen_veri_yok", "hata")), s


# ─── Ş4 · 60 sn'yi aşan koşu: sonraki basış paralel ikinci vade açmaz ──────────────────────────────────────────────

def test_s4_uzun_suren_kosu_pencere_dolunca_ikinci_vade_acmaz(r3, saat, monkeypatch):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    _db(db, "INSERT INTO audit_log(action, target, detail, ok) VALUES (?,?,?,0)",
        (RR.SIMDI_EYLEMI, str(zid), json.dumps({"zamanlama_id": zid, "an": "2026-10-17T09:29:35",
                                                 "vade": "2026-10-17T09:29:00", "durum": "suruyor"})))
    gercek, cagri = P.calistir_zamanlama, []
    monkeypatch.setattr(P, "calistir_zamanlama", lambda conn, z, vade: (cagri.append(vade), gercek(conn, z, vade))[1])
    s = _simdi(a, zid)                                     # 09:31:05 = başlangıçtan 90 sn: koşu hâlâ sürüyor
    assert (s["pencere"], s["gonderilen"], s.get("atlandi")) == ("suruyor", 0, RR.SIMDI_SURUYOR) and cagri == []
    assert len(_pencere_kayitlari(db, zid)) == 1
    saat["t"] = datetime(2026, 10, 17, 9, 29, 35) + timedelta(seconds=RR.SIMDI_SURUYOR_TAVAN_SN)
    s = _simdi(a, zid)                                     # tavan doldu: koşu ölü sayılır, yeni tetikleme
    assert s["gonderilen"] == 1 and len(cagri) == 1 and "pencere" not in s
    assert [k["durum"] for k in _pencere_kayitlari(db, zid)] == ["suruyor", "tamam"]


# ─── Ş3 · ekle kaydının hedefi sonradan yazılamasa da silinen zamanlamanın penceresi geçmez ─────────────────────────

def test_s3_ekle_kaydi_bitisi_dusse_de_eski_pencere_yenisine_gecmez(r3, saat, monkeypatch):
    """Eski zamanlama raporuyla birlikte silindi (FK cascade — "rapor_zamanlama_sil" kaydı YOK); yeni zamanlama aynı
    kimliği aldı ve yonetim_denetimi'nin bitiş UPDATE'i düştü. Hedef ekleme işlemiyle aynı anda yazıldığı için eski
    pencere yenisine geçmez."""
    import app.auth as AUTH
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    saat["t"] = datetime(2026, 10, 17, 9, 30, 40)
    eski = _zamanlama(a, uid, "Eski")
    eski_rapor = _db(db, "SELECT rapor_id FROM rapor_zamanlama WHERE id=?", (eski,))[0][0]
    assert _simdi(a, eski)["vade"] == "2026-10-17 09:30"
    assert a.delete(f"/api/raporlar/{eski_rapor}").status_code == 200
    assert _db(db, "SELECT COUNT(*) FROM rapor_zamanlama WHERE id=?", (eski,))[0][0] == 0
    gercek_json = AUTH._json

    def bitisi_dusur(x):
        if isinstance(x, dict) and x.get("asama") == "bitti":
            raise RuntimeError("kasten: denetim bitiş UPDATE'i düştü")
        return gercek_json(x)
    monkeypatch.setattr(AUTH, "_json", bitisi_dusur)
    yeni = _zamanlama(a, uid, "Yeni")
    monkeypatch.setattr(AUTH, "_json", gercek_json)
    assert yeni == eski
    ekle = _db(db, "SELECT target, json_extract(detail,'$.asama') FROM audit_log WHERE action='rapor_zamanlama_ekle' "
                   "ORDER BY id DESC LIMIT 1")[0]
    assert ekle == (str(yeni), "basliyor"), ekle                 # bitiş düştü ama hedef yazılı
    saat["t"] = datetime(2026, 10, 17, 9, 31, 10)
    s = _simdi(a, yeni)
    assert s["vade"] == "2026-10-17 09:31" and s["gonderilen"] == 1 and "pencere" not in s


# ═══ Tur 62-A9 (DOGRULAMA-62A2) ══════════════════════════════════════════════════════════════════════════════════════
# B-1: atlanan koşu (kurucu devre dışı / "Zamanlayabilir" izni kapalı) pencere kaydını "tamam"/başarılı yazmaz.
# Ş-d: süren kaydın sahibi (`surec`: pid, makine, başlangıç, kalp) ölmüşse kayıt devralınır — 600 sn beklenmez.

def _sonuc(db, zid):
    from app.routers.settings_ import denetim_sonuc_sql
    return [r[0] for r in _db(db, f"SELECT {denetim_sonuc_sql()} FROM audit_log WHERE action=? AND target=? ORDER BY id",
                              (RR.SIMDI_EYLEMI, str(zid)))]


def _izin_kapat(monkeypatch, sahip):
    """Kurucunun "Zamanlayabilir" izni yalnız koşunun gözünde kapalı (istek yetkisi değişmez). Dönüş: geri açan."""
    import sys as _sys
    from types import SimpleNamespace
    from app import yetki_profili as YP
    gercek = YP.kullanici_etkin

    def sahte(*a, **k):
        if _sys._getframe(1).f_code.co_name == "calistir_zamanlama" and a[1] == sahip:
            return SimpleNamespace(acik=frozenset())
        return gercek(*a, **k)
    monkeypatch.setattr(YP, "kullanici_etkin", sahte)
    return lambda: monkeypatch.setattr(YP, "kullanici_etkin", gercek)


def test_a9_atlanan_kosu_basarili_degil_ikinci_basis_ayni_nedeni_doner(r3, saat, monkeypatch):
    """DOGRULAMA-62A2 scratch test_scratch_atla.py buraya taşındı (+ kayıt ve denetim sonucu)."""
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    ac = _izin_kapat(monkeypatch, _db(db, "SELECT sahip FROM rapor_zamanlama WHERE id=?", (zid,))[0][0])
    s1 = _simdi(a, zid)
    assert s1["atlandi"].startswith("kurucunun zamanlama izni kapalı") and s1["gonderilen"] == 0, s1
    s2 = _simdi(a, zid)                                   # pencere içi: hesap yok, AYNI neden
    assert s2["atlandi"] == s1["atlandi"] and s2["pencere"] == RR.SIMDI_ATLANDI and s2["alici"] == 0, s2
    k = _pencere_kayitlari(db, zid)
    assert len(k) == 1 and k[0]["durum"] == RR.SIMDI_ATLANDI and k[0]["ok"] == 0 and k[0]["neden"] == s1["atlandi"]
    assert _sonuc(db, zid) == ["basarisiz"]               # denetimde "başarılı" görünmez
    assert _gelen_sayisi(db, uid, zid=zid) == 0
    ac()
    saat["t"] = saat["t"] + timedelta(seconds=RR.SIMDI_PENCERE_SN + 1)
    s3 = _simdi(a, zid)                                   # pencere doldu, izin açık: normal koşu
    assert s3["gonderilen"] == 1 and "atlandi" not in s3, s3
    assert [x["durum"] for x in _pencere_kayitlari(db, zid)] == [RR.SIMDI_ATLANDI, "tamam"]


def test_a9_devre_disi_kurucu_atlanir_nedeni_kayitta(r3, saat):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    _db(db, "UPDATE rapor_zamanlama SET sahip=? WHERE id=?", (uid, zid))
    _db(db, "UPDATE users SET is_active=0 WHERE id=?", (uid,))
    s1, s2 = _simdi(a, zid), _simdi(a, zid)
    assert s1["atlandi"] == s2["atlandi"] == "kurucu devre dışı — zamanlama çalışmadı", (s1, s2)
    assert _sonuc(db, zid) == ["basarisiz"]


def _olu_pid():
    import subprocess
    import sys
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def _suruyor_kaydi(db, zid, an, pid, kalp=None):
    _db(db, "INSERT INTO audit_log(action, target, detail, ok) VALUES (?,?,?,0)",
        (RR.SIMDI_EYLEMI, str(zid), json.dumps({
            "zamanlama_id": zid, "an": an, "vade": an[:16] + ":00", "durum": "suruyor",
            "surec": {"kimlik": "eski", "pid": pid, "makine": RR._MAKINE, "baslangic": an, "kalp": kalp or an}})))


def test_a9_sahibi_olu_suruyor_kaydi_ayni_vadeyle_devralinir(r3, saat):
    import os
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    _suruyor_kaydi(db, zid, "2026-10-17T09:30:50", _olu_pid())
    s = _simdi(a, zid)
    assert s["vade"] == "2026-10-17 09:30" and s["gonderilen"] == 1 and "pencere" not in s, s
    k = _pencere_kayitlari(db, zid)
    assert len(k) == 1 and k[0]["durum"] == "tamam" and k[0]["surec"]["pid"] == os.getpid(), k


def test_a9_sahibi_canli_kalbi_taze_suruyor_kalir(r3, saat):
    import os
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    _suruyor_kaydi(db, zid, "2026-10-17T09:30:50", os.getpid(), kalp="2026-10-17T09:31:00")
    s = _simdi(a, zid)
    assert s["pencere"] == "suruyor" and s["atlandi"] == RR.SIMDI_SURUYOR and _gelen_sayisi(db, uid, zid=zid) == 0


def test_a9_kalp_atisi_bayat_ise_devralinir(r3, saat):
    """Süreç kimliği yaşıyor görünse de (pid yeniden kullanıldı / süreç asılı) kalp atışı bayatsa devralınır."""
    import os
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    eski = (saat["t"] - timedelta(seconds=RR.SIMDI_KALP_BAYAT_SN + 1)).isoformat()
    _suruyor_kaydi(db, zid, "2026-10-17T09:30:50", os.getpid(), kalp=eski)
    s = _simdi(a, zid)
    assert s["gonderilen"] == 1 and len(_pencere_kayitlari(db, zid)) == 1, s


def test_a9_pencere_disi_olu_kayit_hata_ile_kapanir_yeni_vade_acilir(r3, saat):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    _suruyor_kaydi(db, zid, "2026-10-17T09:29:35", _olu_pid())          # 90 sn önce, tavan (600) dolmadı
    s = _simdi(a, zid)
    assert s["vade"] == "2026-10-17 09:31" and s["gonderilen"] == 1, s
    k = _pencere_kayitlari(db, zid)
    assert [x["durum"] for x in k] == ["hata", "tamam"] and k[0]["sahip_oldu"] is True
    assert _sonuc(db, zid) == ["basarisiz", "basarili"]                    # "tamamlanmadı" asılı kalmaz


def test_a9_devralinan_kaydi_eski_sahip_kapatamaz(r3, saat):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    _suruyor_kaydi(db, zid, "2026-10-17T09:30:50", _olu_pid())
    kid = _db(db, "SELECT MAX(id) FROM audit_log WHERE action=?", (RR.SIMDI_EYLEMI,))[0][0]
    conn = get_db()
    try:
        RR._simdi_bitir(conn, kid, "tamam", {"alici": 1}, kimlik="baskasi")
    finally:
        conn.close()
    assert _pencere_kayitlari(db, zid)[0]["durum"] == "suruyor"


def _asili_surec(tmp_path, db, zid, uid, admin, ortam=None):
    """Ayrı süreçte Şimdi gönder: koşu ortasında takılır (ASILI işareti bırakır). Dönüş: süreç."""
    import glob
    import os
    import pathlib
    import subprocess
    import sys
    isci = tmp_path / "isci.py"
    isci.write_text(ISCI, encoding="utf-8")
    kok = str(pathlib.Path(__file__).resolve().parent.parent)
    kapi, isaret = str(tmp_path / "kapi"), str(tmp_path / "asili")
    p = subprocess.Popen([sys.executable, str(isci), kok, db, "simdi", str(zid), str(uid), str(admin), kapi],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", cwd=kok,
                         env=dict(os.environ, PYTHONIOENCODING="utf-8", ASILI=isaret, **(ortam or {})))
    son = time.time() + 120
    while not glob.glob(f"{kapi}.0.hazir.*") and time.time() < son and p.poll() is None:
        time.sleep(0.01)
    open(f"{kapi}.0.git", "w").close()
    while not os.path.exists(isaret) and time.time() < son and p.poll() is None:
        time.sleep(0.01)
    if not os.path.exists(isaret):
        p.kill()
        raise AssertionError(p.communicate(timeout=30)[1][-3000:])
    return p


def _oldur(p, pid):
    """Süreci ve (venv başlatıcısı ardında) asıl Python sürecini öldürür — yalnız bu testin açtığı süreçler."""
    import os
    import signal
    if pid and pid != os.getpid() and RR._surec_canli(pid):
        try:
            os.kill(pid, signal.SIGTERM)                  # Windows: TerminateProcess
        except OSError:
            pass
    p.kill()
    p.communicate(timeout=30)
    son = time.time() + 15
    while pid and RR._surec_canli(pid) and time.time() < son:
        time.sleep(0.05)
    assert not RR._surec_canli(pid), pid


def test_a9_cok_surec_olen_surecin_kaydi_devralinir(r3, tmp_path):
    """Gerçek ayrı süreç koşu ortasında ÖLDÜRÜLÜR: kayıt "suruyor", sahibi o süreç. Sonraki basış (gerçek saat, 60 sn
    içinde) 600 sn beklemeden aynı vadeyle devralır; alıcıya tek rapor."""
    import os
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid, "Olu")
    p = _asili_surec(tmp_path, db, zid, uid, _admin_id(db))
    k = _pencere_kayitlari(db, zid)
    pid = k[0]["surec"]["pid"]
    assert len(k) == 1 and k[0]["durum"] == "suruyor" and pid != os.getpid(), k
    assert RR._surec_canli(pid)
    _oldur(p, pid)
    s = _simdi(a, zid)
    assert s["gonderilen"] == 1 and s["vade"] == k[0]["vade"][:16].replace("T", " "), s
    k2 = _pencere_kayitlari(db, zid)
    assert len(k2) == 1 and k2[0]["durum"] == "tamam" and k2[0]["surec"]["pid"] == os.getpid(), k2
    assert _gelen_sayisi(db, uid, zid=zid) == 1


def test_a9_cok_surec_canli_surecin_kalbi_atar_kaydi_devralinmaz(r3, tmp_path):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid, "Canli")
    p = _asili_surec(tmp_path, db, zid, uid, _admin_id(db), {"KALP": "0.2"})
    pid = _pencere_kayitlari(db, zid)[0]["surec"]["pid"]
    try:
        k0 = _pencere_kayitlari(db, zid)[0]["surec"]["kalp"]
        son = time.time() + 20
        while _pencere_kayitlari(db, zid)[0]["surec"]["kalp"] == k0 and time.time() < son:
            time.sleep(0.05)
        assert _pencere_kayitlari(db, zid)[0]["surec"]["kalp"] > k0         # öteki süreçten kalp atışı geliyor
        s = _simdi(a, zid)
        assert s["pencere"] == "suruyor" and s["atlandi"] == RR.SIMDI_SURUYOR, s
        assert _gelen_sayisi(db, uid, zid=zid) == 0 and len(_pencere_kayitlari(db, zid)) == 1
    finally:
        _oldur(p, pid)
