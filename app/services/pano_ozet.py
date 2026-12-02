"""Tur 80 (pano yanıtı madde 9 + 4): kişisel panonun her sabah okuduğu `pano_ozet.json`. Pano Denk modülü çağırmaz, DB okumaz.

Sözleşme, her metrik: `deger`, `durum` (gecerli / uyarili / olculemiyor / engelli), `kapsam`, `veri_tarihi`, `neden`.
- Ölçülemeyen ya da kilitli değer None'dır, 0 yazılmaz. 0 yalnız ölçülmüş gerçek sıfırdır (kalem var, şüpheli kur yok).
- `olculemiyor` = veri yok. `engelli` = Denk'in hesabı kilitli (gereken sütun yüklenmemiş) ya da bu metriğin hesabı hata verdi.
- Yeni hesap yok: her sayı mevcut fonksiyondan (metrikler, açık sipariş, tasarruf, capabilities, grup içi, veri tazeliği) gelir.
- Kapsam tüm firmalar, süzgeçsiz. Mevcut yardımcılar yetki ve süzgeci ContextVar'dan okur: hesap BOŞ bağlamda koşar ki içe aktaran
  kısıtlı kullanıcının yetkisi ya da süzgeci dosyaya sızmasın. Kısıtlı bağlantının gölge görünümü bağlamla düzelmez, o yüzden reddedilir.
- `gun` taşıyan her satır `veri_tarihi` da taşır: `gun` üretim anına göredir, okuyan `uretim_zamani` ile birlikte değerlendirir.
- Dosya müşteri verisi taşır, `DB_PATH` yanında durur (`data/`, depo dışı). API ucu yok. Tablolara yazmaz.
"""
import contextvars
import json
import logging
import os
import statistics
import tempfile
import threading
import time
from datetime import date, datetime
from typing import Any, Callable, Dict, List, Optional

from app import database
from app.filters import po_filter
from app.services import capabilities
from app.services.analytics import acik_siparis as A
from app.services.analytics import metrikler as M
from app.services.analytics import tasarruf as T
from app.services.analytics.grup_ici import grup_ici_alim_tutari
from app.services.analytics.veri_tazeligi import firma_tazeligi

DOSYA_ADI = "pano_ozet.json"
SURUM = 1
GECERLI, UYARILI, OLCULEMIYOR, ENGELLI = "gecerli", "uyarili", "olculemiyor", "engelli"
NEDEN_KALEM_YOK = "Sipariş kalemi yok"
KUR_KURALI = ("metrikler.kur_durumu: döviz satırında kur boş, 0 ya da 1,0 = kur yok; 1'in altı şüpheli, toplama girmez; 1'in üstünde "
              "para birimi medyanından 5 kat sapan şüpheli, toplama girer. Sabit aralık yok.")
_DEGISTIRME_DENEME = 5           # Windows: okuyan süreç dosyayı açık tutuyorsa yeniden adlandırma kısa süre reddedilir
_DEGISTIRME_BEKLEME_SN = 0.2

_log = logging.getLogger("denk.pano_ozet")


class KisitliBaglanti(RuntimeError):
    """Bağlantı gölge görünümle açılmış: sayılar tüm firma kapsamını vermez."""


def _metrik(deger: Any, durum: str, kapsam: Optional[Dict] = None, veri_tarihi: Optional[str] = None,
            neden: Optional[str] = None) -> Dict[str, Any]:
    return {"deger": None if durum in (OLCULEMIYOR, ENGELLI) else deger, "durum": durum, "kapsam": kapsam or {},
            "veri_tarihi": veri_tarihi, "neden": neden}


class _Ortak:
    """Aynı üretimde birden çok metriğin okuduğu mevcut hesap bir kez çağrılır; hata veren yalnız onu okuyan metriği düşürür."""

    def __init__(self, conn):
        self.conn = conn
        self._bellek: Dict[str, Any] = {}

    def _al(self, ad: str, hesap: Callable[[], Any]) -> Any:
        if ad not in self._bellek:
            self._bellek[ad] = hesap()
        return self._bellek[ad]

    def veri_tarihi(self) -> Optional[str]:
        return self._al("ref", lambda: M.ref_date_firma(self.conn, None))

    def esik(self) -> int:
        return self._al("esik", lambda: int(M.ayar(self.conn, "veri_eski_gun")))

    def tazelik(self) -> Dict:
        return self._al("taze", lambda: firma_tazeligi(self.conn))

    def acik(self) -> Dict:
        return self._al("acik", lambda: A.ozet(self.conn, None, None))

    def harcama(self):
        return self._al("harcama", lambda: _harcama_satiri(self.conn))

    def katalog(self) -> Dict:
        return self._al("katalog", lambda: capabilities.katalog(self.conn))

    def analiz(self, anahtar: str) -> Optional[Dict]:
        return next((a for a in self.katalog()["analizler"] if a["key"] == anahtar), None)

    def bos_sutunlar(self, anahtarlar) -> List[str]:
        """Sayının dayandığı katalog sütunlarından hiç dolu olmayanlar. Analiz durumu değil sütun: "Açık kalem yaşı" analizi onay tarihi de
        ister ama açık kalem SAYISI istemez. Kısmi doluluk uyarı sayılmaz: açık kalemin stok tarihi zaten boştur."""
        return [c["label"] for c in self.katalog()["sutunlar"] if c["key"] in anahtarlar and not c.get("filled")]


def _harcama_satiri(conn):
    """`/kpis` ile aynı küme ve aynı toplam ifadesi (`M.harcama_toplam_sql`)."""
    flt, params = po_filter(None, None, kalem="oi")
    return conn.execute(f"""
        SELECT {M.harcama_toplam_sql()} AS toplam,
               COUNT(CASE WHEN {M.IPTAL_DISI} THEN oi.id END) AS kalem,
               COUNT(CASE WHEN NOT {M.IPTAL_DISI} THEN oi.id END) AS iptal_kalem,
               COUNT(CASE WHEN {M.IPTAL_DISI} AND oi.amount_excl_tax IS NULL THEN oi.id END) AS tutarsiz_kalem,
               COUNT(CASE WHEN {M.rate_missing_sql()} THEN oi.id END) AS kur_yok_kalem
        FROM purchase_orders po LEFT JOIN order_items oi ON oi.order_id = po.id
        WHERE 1=1 {flt}""", params).fetchone()


def _kilit_durumu(o: _Ortak, anahtar: str) -> Optional[Dict]:
    """capabilities kararı (tasarruf: analizin tüm sütunları sayıya girer): açıksa None. Kısmi = uyarılı, kilitli = engelli."""
    a = o.analiz(anahtar)
    if a is None or a["durum"] == "acik":
        return None
    eksik = list(a.get("eksik") or [])
    kismi = a["durum"] == "kismi"
    return {"durum": UYARILI if kismi else ENGELLI, "eksik": eksik,
            "neden": ("Gereken sütun kısmen dolu" if kismi else "Gereken sütun yüklenmemiş") + (": " + ", ".join(eksik) if eksik else "")}


def _toplam_harcama(o: _Ortak) -> Dict:
    r = o.harcama()
    kapsam = {"kalem": r["kalem"], "iptal_haric_kalem": r["iptal_kalem"], "tutarsiz_kalem": r["tutarsiz_kalem"],
              "kur_yok_kalem": r["kur_yok_kalem"], "para_birimi": M.YEREL_PB}
    if not r["kalem"]:
        return _metrik(None, OLCULEMIYOR, kapsam, o.veri_tarihi(), NEDEN_KALEM_YOK)
    if r["toplam"] is None:
        return _metrik(None, OLCULEMIYOR, kapsam, o.veri_tarihi(), "TL tutarı bilinen kalem yok")
    if r["tutarsiz_kalem"] or r["kur_yok_kalem"]:
        return _metrik(float(r["toplam"]), UYARILI, kapsam, o.veri_tarihi(),
                       "Tutarı ya da kuru olmayan kalem toplama girmedi: toplam alt sınırdır")
    return _metrik(float(r["toplam"]), GECERLI, kapsam, o.veri_tarihi())


def _firma_sayisi(o: _Ortak) -> Dict:
    n = len(o.tazelik()["firmalar"])
    kapsam = {"tanimli_firma": o.conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0]}
    if not n:
        return _metrik(None, OLCULEMIYOR, kapsam, o.veri_tarihi(), "Siparişli firma yok")
    return _metrik(n, GECERLI, kapsam, o.veri_tarihi())


def _tazelik_uyarisi(o: _Ortak) -> Optional[str]:
    """Açık ve gecikmiş veri tarihine göre sayılır: veri eskiyse aradan geçen günün gecikmesi sayıya girmemiştir."""
    ref, esik = o.veri_tarihi(), o.esik()
    if ref is None or esik <= 0:
        return None
    try:
        gun = (date.today() - date.fromisoformat(ref)).days
    except ValueError:
        return None
    return "Veri tarihi eşikten eski: sonradan oluşan gecikme sayıda yok" if gun > esik else None


def _acik_kalem(o: _Ortak) -> Dict:
    oz = o.acik()
    a, ref = oz["acik"], oz["reference_date"]
    kapsam = {k: a[k] for k in ("toplam_kalem", "hic_gelmedi", "eksik", "termin_bos")}
    kapsam["tanim"] = oz["tanim"]
    if not a["toplam_kalem"]:
        return _metrik(None, OLCULEMIYOR, kapsam, ref, NEDEN_KALEM_YOK)
    bos = o.bos_sutunlar(("teslim",))
    if bos:
        return _metrik(None, ENGELLI, kapsam, ref, "Gereken sütun yüklenmemiş: " + ", ".join(bos))
    uyari = _tazelik_uyarisi(o)
    return _metrik(a["acik_kalem"], UYARILI if uyari else GECERLI, kapsam, ref, uyari)


def _gecikmis_kalem(o: _Ortak) -> Dict:
    oz = o.acik()
    g, ref = oz["kuyruklar"]["gecikmis"], oz["reference_date"]
    kapsam = {"tutar_try": g.get("tutar_try"), "tedarikci": g.get("tedarikci"), "kur_yok_kalem": g.get("kur_yok", 0)}
    if not oz["acik"]["toplam_kalem"]:
        return _metrik(None, OLCULEMIYOR, kapsam, ref, NEDEN_KALEM_YOK)
    if g.get("durum") == "kilitli":
        return _metrik(None, ENGELLI, kapsam, ref, g.get("neden"))
    bos = o.bos_sutunlar(("teslim", "soz_teslim_tarihi"))
    if bos:
        return _metrik(None, ENGELLI, kapsam, ref, "Gereken sütun yüklenmemiş: " + ", ".join(bos))
    uyari = _tazelik_uyarisi(o)
    return _metrik(g["sayi"], UYARILI if uyari else GECERLI, kapsam, ref, uyari)


def _tasarruf(o: _Ortak) -> Dict:
    t = T.tasarruf(o.conn)
    tt, items = t["toplam_try"] or {}, t.get("items") or []
    kapsam = {"ad": tt.get("ad"), "kalem": tt.get("kalem"), "karsilastirilan_kalem": len(items), "urun": tt.get("urun"),
              "kur_yok_kalem": tt.get("kur_yok"), "kural": tt.get("kural")}
    ref = o.veri_tarihi()
    if not items:
        return _metrik(None, OLCULEMIYOR, kapsam, ref, "Teklifle karşılaştırılan kalem yok")
    kilit = _kilit_durumu(o, "tasarruf_bulucu")
    if kilit and kilit["durum"] == ENGELLI:
        return _metrik(None, ENGELLI, kapsam, ref, kilit["neden"])
    if tt.get("tutar") is None and tt.get("kalem"):
        return _metrik(None, OLCULEMIYOR, kapsam, ref, "Tasarruf kalemlerinin TL kuru yok")
    deger = tt["tutar"] if tt.get("tutar") is not None else 0.0        # karşılaştırıldı, fırsat yok: ölçülmüş sıfır
    if tt.get("kur_yok"):
        return _metrik(deger, UYARILI, kapsam, ref, "Kuru olmayan kalem tutara girmedi: tutar alt sınırdır")
    if kilit:
        return _metrik(deger, UYARILI, kapsam, ref, kilit["neden"])
    return _metrik(deger, GECERLI, kapsam, ref)


def _kur_durumu(o: _Ortak) -> Dict:
    """Madde 4: yeni kural ve sabit aralık yok, `M.kur_durumu` özetlenir. Medyan içe aktarma sağlamasıyla aynı: para birimi başına
    geçerli kurlar. Değer şüpheli satır sayısı; pay yalnız toplama GİREN şüpheli satırların harcamadaki payıdır."""
    flt, params = po_filter(None, None, kalem="oi")
    satirlar = o.conn.execute(f"""
        SELECT {M.kalem_pb_sql()} AS pb, {M.kalem_kur_sql()} AS kur, {M.spend_sql()} AS tl
        FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
        WHERE {M.IPTAL_DISI} {flt}""", params).fetchall()
    ref = o.veri_tarihi()
    if not satirlar:
        return _metrik(None, OLCULEMIYOR, {"kural": KUR_KURALI}, ref, NEDEN_KALEM_YOK)
    kurlar: Dict[str, List[float]] = {}
    for s in satirlar:
        if not M.yerel_mi(s["pb"]) and M.kur_gecerli(s["kur"]):
            kurlar.setdefault(M.para_birimi(s["pb"]), []).append(s["kur"])
    medyan = {k: statistics.median(v) for k, v in kurlar.items()}
    doviz = yok = supheli = giren = 0
    giren_tl = 0.0
    for s in satirlar:
        if M.yerel_mi(s["pb"]):
            continue
        doviz += 1
        d = M.kur_durumu(s["pb"], s["kur"], medyan.get(M.para_birimi(s["pb"])))
        if d == "yok":
            yok += 1
        elif d == "supheli":
            supheli += 1
            if s["tl"] is not None:
                giren += 1
                giren_tl += s["tl"]
    toplam = o.harcama()["toplam"]
    kapsam = {"doviz_kalem": doviz, "kur_yok_kalem": yok, "supheli_toplama_giren": giren,
              "supheli_toplama_girmeyen": supheli - giren, "supheli_tl": round(giren_tl, 2),
              "harcama_payi_pct": round(giren_tl / toplam * 100, 6) if toplam else None, "kural": KUR_KURALI}
    if supheli or yok:
        return _metrik(supheli, UYARILI, kapsam, ref, "Şüpheli ya da eksik kurlu döviz satırı var")
    return _metrik(0, GECERLI, kapsam, ref)


def _grup_ici(o: _Ortak) -> Dict:
    g = grup_ici_alim_tutari(o.conn)
    return _metrik(g["deger"], g["durum"], g["kapsam"], g["veri_tarihi"], g["neden"])


def _firma_tazeligi(o: _Ortak) -> Dict:
    """Değer eşikten eski firma sayısı (Ayarlar `veri_eski_gun`, ekran şeridiyle aynı eşik). Firma satırları `kapsam`da."""
    firmalar, esik, ref = o.tazelik()["firmalar"], o.esik(), o.veri_tarihi()
    tarihsiz = sum(1 for f in firmalar if f["gun"] is None)
    dogrulanamayan = sum(1 for f in firmalar if f["dokum_durumu"] != "kayitli")
    alanlar = ("company_id", "firma", "son_tarih", "gun", "dokum_en_eski", "dokum_en_yeni", "dokum_durumu")
    kapsam = {"firma": len(firmalar), "esik_gun": esik, "tarihsiz_firma": tarihsiz, "dogrulanamayan_dokum": dogrulanamayan,
              "firmalar": [{**{k: f[k] for k in alanlar}, "veri_tarihi": f["son_tarih"]} for f in firmalar]}
    if not firmalar:
        return _metrik(None, OLCULEMIYOR, kapsam, ref, "Siparişli firma yok")
    if esik <= 0:
        return _metrik(None, OLCULEMIYOR, kapsam, ref, "Ayarlarda veri eski eşiği kapalı")
    eski = sum(1 for f in firmalar if f["gun"] is not None and f["gun"] > esik)
    if eski or tarihsiz or dogrulanamayan:
        return _metrik(eski, UYARILI, kapsam, ref, "Eski, tarihsiz ya da döküm aralığı doğrulanamayan firma var")
    return _metrik(0, GECERLI, kapsam, ref)


def _en_eski_firma(o: _Ortak) -> Dict:
    f, esik, ref = o.tazelik()["en_eski_firma"], o.esik(), o.veri_tarihi()
    if not f:
        return _metrik(None, OLCULEMIYOR, {"genel_veri_tarihi": ref}, ref, "Tarihli firma yok")
    kapsam = {"company_id": f["company_id"], "son_tarih": f["son_tarih"], "gun": f["gun"], "veri_tarihi": f["son_tarih"], "genel_veri_tarihi": ref,
              "dokum_durumu": f["dokum_durumu"]}
    if esik > 0 and f["gun"] is not None and f["gun"] > esik:
        return _metrik(f["firma"], UYARILI, kapsam, f["son_tarih"], "En eski firma verisi eşikten eski")
    return _metrik(f["firma"], GECERLI, kapsam, f["son_tarih"])


def _cari_durumu(o: _Ortak) -> Dict:
    """Değer TL bakiye toplamı. Kural içgörü `cari_bakiye` ile aynı: kayıt yoksa ya da TL bakiye boşsa 0 değil, ölçülemez."""
    r = o.conn.execute("""
        SELECT COUNT(*) AS kayit, SUM(lb.balance_tl) AS toplam, COUNT(lb.balance_tl) AS tl_dolu,
               MAX(CASE WHEN lb.period GLOB '[0-9]*' THEN lb.period END) AS donem,
               SUM(CASE WHEN lb.company_id IS NULL OR lb.company_id NOT IN (SELECT po.company_id FROM purchase_orders po
                                                                            WHERE po.company_id IS NOT NULL)
                        THEN 1 ELSE 0 END) AS ortaksiz
        FROM ledger_balances lb""").fetchone()
    kapsam = {"kayit": r["kayit"], "tl_bakiyeli_kayit": r["tl_dolu"], "siparis_firmasi_disi_kayit": r["ortaksiz"] or 0,
              "para_birimi": M.YEREL_PB}
    if not r["kayit"]:
        return _metrik(None, OLCULEMIYOR, kapsam, None, "Cari dökümü yüklenmemiş")
    if not r["tl_dolu"]:
        return _metrik(None, OLCULEMIYOR, kapsam, r["donem"], "Cari kayıtlarında TL bakiye yok")
    if r["tl_dolu"] < r["kayit"] or r["ortaksiz"]:
        return _metrik(r["toplam"], UYARILI, kapsam, r["donem"], "TL bakiyesi boş ya da sipariş firmalarıyla eşleşmeyen cari kaydı var")
    return _metrik(r["toplam"], GECERLI, kapsam, r["donem"])


METRIKLER = (("toplam_harcama", _toplam_harcama), ("firma_sayisi", _firma_sayisi), ("acik_kalem", _acik_kalem),
             ("gecikmis_kalem", _gecikmis_kalem), ("tasarruf", _tasarruf), ("kur_durumu", _kur_durumu),
             ("grup_ici_alim", _grup_ici), ("firma_tazeligi", _firma_tazeligi), ("en_eski_firma", _en_eski_firma),
             ("cari_durumu", _cari_durumu))


def _uret(conn) -> Dict[str, Any]:
    if conn.execute("SELECT 1 FROM sqlite_temp_master WHERE type = 'view' AND name IN ('purchase_orders', 'order_items') LIMIT 1").fetchone():
        raise KisitliBaglanti("pano_ozet kısıtlı bağlantıyla üretilemez")
    o = _Ortak(conn)
    metrikler: Dict[str, Dict] = {}
    for ad, hesap in METRIKLER:
        try:
            metrikler[ad] = hesap(o)
        except Exception as e:
            _log.exception("pano_ozet metriği hesaplanamadı: %s", ad)
            metrikler[ad] = _metrik(None, ENGELLI, neden=f"Hesap hatası: {type(e).__name__}")
    return {"surum": SURUM, "uretim_zamani": datetime.now().astimezone().isoformat(timespec="seconds"),
            "kapsam": "tum_firmalar", "metrikler": metrikler}


def ozet_uret(conn) -> Dict[str, Any]:
    """Tüm firma özeti. `conn` `database.get_db` bağlantısı olmalı (özel SQL işlevleri). Her zaman boş bağlamda koşar."""
    return contextvars.Context().run(_uret, conn)


def varsayilan_yol() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(database.DB_PATH)), DOSYA_ADI)


def _atomik_yaz(yol: str, icerik: str) -> None:
    dizin = os.path.dirname(os.path.abspath(yol))
    os.makedirs(dizin, exist_ok=True)
    tut, gecici = tempfile.mkstemp(dir=dizin, prefix=".pano_ozet-", suffix=".tmp")
    try:
        with os.fdopen(tut, "w", encoding="utf-8", newline="") as f:
            f.write(icerik)
            f.flush()
            os.fsync(f.fileno())
        for deneme in range(_DEGISTIRME_DENEME):
            try:
                os.replace(gecici, yol)
                return
            except PermissionError:
                if deneme == _DEGISTIRME_DENEME - 1:
                    raise
                time.sleep(_DEGISTIRME_BEKLEME_SN)
    finally:
        if os.path.exists(gecici):
            os.remove(gecici)


def yaz(conn, yol: str) -> Dict[str, Any]:
    """Üretir, atomik yazar: okuyan yarım dosya görmez, hata olursa önceki dosya yerinde kalır (eski `uretim_zamani` ile)."""
    ozet = ozet_uret(conn)
    _atomik_yaz(yol, json.dumps(ozet, ensure_ascii=False, indent=2, allow_nan=False))
    return ozet


# Tetik. Çağıran: uygulama açılışı + iş verisini değiştiren istek bitince (main.VeriDegisinceIsit) + rapor zamanlayıcısı günde bir
# (`gunluk_tetikle`; veri değişmese de `gun` donmasın). Arka planda tek iş parçacığı: yanıtı
# bekletmez. Sürerken gelen tetikler tek bir tekrar üretime iner: bir olay en fazla bir üretim. Hatası içe aktarmayı düşürmez.
_KILIT = threading.Lock()
_IS: Dict[str, Any] = {"kirli": False, "parcacik": None, "son_gun": None}


def _bir_kez() -> None:
    try:
        conn = database.get_db()
        try:
            conn.execute("PRAGMA query_only = ON")
            yaz(conn, varsayilan_yol())
        finally:
            conn.close()
    except Exception:
        _log.exception("pano_ozet üretilemedi; önceki dosya yerinde kaldı")


def _calis() -> None:
    while True:
        with _KILIT:
            if not _IS["kirli"]:
                _IS["parcacik"] = None
                return
            _IS["kirli"] = False
        contextvars.Context().run(_bir_kez)


def gunluk_tetikle(bugun: Optional[date] = None) -> Optional[threading.Thread]:
    """Rapor zamanlayıcısının dakikalık tıkından: o gün üretim denenmediyse bir kez tetikler. Hata olursa ertesi gün yeniden dener
    (arada veri değişirse olağan tetik); önceki dosya eski `uretim_zamani` ile kalır."""
    gun = (bugun or date.today()).isoformat()
    with _KILIT:
        if _IS.get("son_gun") == gun:
            return None
    t = tetikle()
    with _KILIT:
        _IS["son_gun"] = gun
    return t


def tetikle() -> threading.Thread:
    with _KILIT:
        _IS["kirli"] = True
        _IS["son_gun"] = date.today().isoformat()
        t = _IS["parcacik"]
        if t is not None and t.is_alive():
            return t
        t = threading.Thread(target=_calis, name="denk-pano-ozet", daemon=True)
        _IS["parcacik"] = t
        t.start()
        return t
