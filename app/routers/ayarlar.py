"""Ayarlar ana sayfası ve Hesap kuralları — SALT OKUR uçlar (Tur 53 P0b · Mesaj 38, PLAN-M38 §3).

  GET /api/ayarlar/kurallar  — 33 kural: değer + varsayılan + firma istisnası + son değişiklik (denetim kaydından)
  GET /api/ayarlar/bekleyen  — ana sayfa "bekleyen iş" kartları; her alan AYRI hesaplanır, hata → "hesaplanamadi"

Kurallar (kırmızı çizgi 1 — pano yalan söylemez):
- Son değişiklik denetim kaydından; kayıt yoksa `{"durum": "kayit_yok"}` — ASLA "değişmedi" (denetim başlamadan önceki
  değişiklik bilinmez).
- Bekleyen kartta hesaplanamayan alan "hesaplanamadi" döner, 0 uydurulmaz.
- "Hiç girmedi" yalnız kullanıcı denetim kaydının başlangıcından SONRA açıldıysa; öncekiler `bilinmeyen` sayılır.
Yazma uçları burada YOK (mevcut PUT /api/settings/{key} ve POST /api/ekip/ayar kullanılır) — TEK istisna Tur 63-F
Hariç tutma kalıcı kuralları (aşağıda; require_admin + fail-closed denetim)."""
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends

from app import ayar_kayit as K
from app.auth import require_admin
from app.database import get_db
from app.services import backup as backup_svc
from app.services import veri_duzeltme as V
from app.services.analytics import metrikler as M
from app.services.analytics import nakliye as NK
from app.services.analytics import tasarruf as TS
from app.services.analytics import uyum as UY
from app.services.ekip import ayar as EKIP

router = APIRouter()
_log = logging.getLogger(__name__)

HESAPLANAMADI = "hesaplanamadi"
ILK_GIRIS_LISTE_EN_COK = 20


# ── Kurallar ────────────────────────────────────────────────────────────────────────────────────────────────────────

def _denetim_baslangic(conn) -> Optional[str]:
    r = conn.execute("SELECT MIN(ts) FROM audit_log").fetchone()
    return r[0] if r else None


def _detay(ham) -> dict:
    try:
        d = json.loads(ham) if ham else {}
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def _son_degisiklikler(conn) -> Dict[str, Dict[str, Any]]:
    """`<depo>:<anahtar>` → en yeni başarılı değişiklik (audit_log id'si ile). ayar_degistir: target=anahtar, detail
    eski/yeni (yalnız metrikler.AYARLAR'da; diğerlerinde yok → None). ekip_ayar: detail.degisen listesi (eski/yeni
    bugün yazılmıyor → None; P1 ekler)."""
    out: Dict[str, Dict[str, Any]] = {}
    for r in conn.execute("SELECT id, ts, username, action, target, detail FROM audit_log "
                          "WHERE ok = 1 AND action IN ('ayar_degistir', 'ekip_ayar') ORDER BY id DESC"):
        d = _detay(r["detail"])
        if r["action"] == "ayar_degistir":
            anahtarlar = [f"{K.DEPO_SETTINGS}:{r['target']}"] if r["target"] else []
        else:
            degisen = d.get("degisen")
            anahtarlar = [f"{K.DEPO_EKIP}:{k}" for k in degisen] if isinstance(degisen, list) else []
        for a in anahtarlar:
            if a in out:
                continue
            ad = a.split(":", 1)[1]
            eski = d.get("eski", {}).get(ad) if isinstance(d.get("eski"), dict) else d.get("eski")
            yeni = d.get("yeni", {}).get(ad) if isinstance(d.get("yeni"), dict) else d.get("yeni")
            out[a] = {"durum": "var", "id": r["id"], "ts": r["ts"], "kullanici": r["username"], "eylem": r["action"],
                      "eski": eski, "yeni": yeni}
    return out


def _kayit_yok(baslangic) -> dict:
    return {"durum": "kayit_yok", "kayit_baslangic": baslangic}


def _son(degisiklikler: dict, anahtarlar: List[str], baslangic) -> dict:
    adaylar = [degisiklikler[a] for a in anahtarlar if a in degisiklikler]
    if not adaylar:
        return _kayit_yok(baslangic)
    en = max(adaylar, key=lambda x: x["id"])
    return {k: v for k, v in en.items() if k != "id"}


def _deger(conn, depo: str, k: str, ekip: dict, kayitli: dict):
    """(etkin değer, okuma hatası). Okuma her zaman hesabın kullandığı okuyucudan (iki kaynak olmasın)."""
    if depo == K.DEPO_EKIP:
        return ekip[k], None
    if k in M.AYARLAR:
        return M.ayar(conn, k), None
    if k == TS.TEKLIF_EVRAK_AYARI:
        kodlar = TS.teklif_evrak_tipleri(conn)
        return (list(kodlar) if kodlar is not None else []), None
    if k == NK.AYAR:
        ks, hata = NK.kurallar(conn)
        return (None, hata) if hata else (ks, None)
    if k == UY.ONAY_SINIRI:
        genel, _firma = UY.onay_sinirlari(conn)
        return genel, None
    return kayitli.get(k), None


def _firma_istisnalari(conn, degisiklikler: dict, baslangic) -> List[dict]:
    _genel, firma = UY.onay_sinirlari(conn)
    adlar = {r["id"]: (r["code"], r["name"]) for r in conn.execute("SELECT id, code, name FROM companies")}
    out = []
    for fid in sorted(firma, key=lambda f: (adlar.get(f, ("", ""))[1] or "", f)):
        kod, ad = adlar.get(fid, (None, None))
        hedef = f"{UY.ONAY_SINIRI}:{fid}"
        out.append({"firma_id": fid, "firma_kodu": kod, "firma_adi": ad, "anahtar": hedef, "deger": firma[fid],
                    "son_degisiklik": _son(degisiklikler, [f"{K.DEPO_SETTINGS}:{hedef}"], baslangic)})
    return out


def kurallar_yaniti(conn) -> dict:
    kayitli = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM settings")}
    ekip_kayitli = _detay(kayitli.get(EKIP.ANAHTAR))
    ekip = EKIP.oku(conn)
    baslangic = _denetim_baslangic(conn)
    degisiklikler = _son_degisiklikler(conn)
    kurallar = []
    for kural in K.KURALLAR:
        anahtarlar, hatalar = [], []
        for depo, k in kural.yazim:
            deger, hata = _deger(conn, depo, k, ekip, kayitli)
            if hata:
                hatalar.append(hata)
            vs = K.anahtar_varsayilani(depo, k)
            anahtarlar.append({
                "anahtar": k, "depo": depo, "deger": deger, "varsayilan": vs,
                "kayitli": (k in ekip_kayitli) if depo == K.DEPO_EKIP else (str(kayitli.get(k) or "").strip() != ""),
            })
        degerler = [a["deger"] for a in anahtarlar]
        farkli = any(d != degerler[0] for d in degerler)
        deger = None if farkli else degerler[0]
        vs = K.varsayilan(kural)
        kurallar.append({
            "anahtar": kural.anahtar, "konu": kural.konu, "konu_adi": K.KONU_ADI[kural.konu], "ad": kural.ad,
            "aciklama": K.aciklama(kural), "birim": kural.birim, "tur": kural.tur, "min": kural.min, "maks": kural.maks,
            "kullanan": list(kural.kullanan),
            "deger": deger, "varsayilan": vs,
            # varsayılan bilinmiyorsa ya da değer okunamadıysa karşılaştırma YOK (None), "aynı" denmez
            "varsayilandan_farkli": (None if vs is None or farkli or hatalar else deger != vs),
            "degerler_farkli": farkli,
            "okuma_hatasi": "; ".join(hatalar) or None,
            "anahtarlar": anahtarlar,
            "firma_istisnasi": _firma_istisnalari(conn, degisiklikler, baslangic) if kural.firma_istisnasi else None,
            "son_degisiklik": _son(degisiklikler, [f"{d}:{k}" for d, k in kural.yazim], baslangic),
        })
    konular = [{"anahtar": k, "ad": ad, "kural_sayisi": sum(1 for x in K.KURALLAR if x.konu == k)}
               for k, ad in K.KONULAR]
    return {"toplam": len(kurallar), "konular": konular, "kurallar": kurallar, "denetim_baslangic": baslangic}


@router.get("/kurallar")
def get_kurallar(_=Depends(require_admin)):
    """Hesap kuralları listesi (salt okur). Zamanlar audit_log.ts = UTC (denetim kaydıyla aynı)."""
    conn = get_db()
    try:
        return kurallar_yaniti(conn)
    finally:
        conn.close()


# ── Bekleyen iş kartları ─────────────────────────────────────────────────────────────────────────────────────────────

def _veri_duzeltme(conn) -> dict:
    o = V.ozet(conn)
    return {"toplam": int(o["elle_duzeltilecek"]) + int(o["benzer_kume"]),
            "sekmeler": {"elle": o["elle_duzeltilecek"], "benzer": o["benzer_kume"], "kayit": o["kayit"]},
            "benzer_turleri": o.get("benzer") or {},
            "hesap_ts": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")}


def _kategorisiz_urun(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM products p WHERE p.category_id IS NULL "
                        "OR p.category_id NOT IN (SELECT id FROM product_categories)").fetchone()[0]


def _ilk_giris_yok(conn) -> dict:
    baslangic = _denetim_baslangic(conn)
    girenler = {r[0] for r in conn.execute(
        "SELECT DISTINCT user_id FROM audit_log WHERE action = 'giris' AND ok = 1 AND user_id IS NOT NULL")}
    hic, bilinmeyen = [], 0
    for u in conn.execute("SELECT id, username, created_at FROM users WHERE is_active = 1 ORDER BY id"):
        if u["id"] in girenler:
            continue
        if baslangic is not None and u["created_at"] is not None and u["created_at"] >= baslangic:
            hic.append({"id": u["id"], "username": u["username"], "created_at": u["created_at"]})
        else:
            bilinmeyen += 1          # denetim kaydından önce açılmış (ya da kayıt yok): girip girmediği bilinmez
    return {"n": len(hic), "kullanicilar": hic[:ILK_GIRIS_LISTE_EN_COK], "kayit_baslangic": baslangic,
            "bilinmeyen": bilinmeyen}


def _son_yedek(conn) -> dict:
    lst = backup_svc.list_backups()
    son = lst[0] if lst else None
    hata = conn.execute("SELECT ts FROM audit_log WHERE ok = 0 AND action LIKE 'yedek%' "
                        "ORDER BY id DESC LIMIT 1").fetchone()
    return {"ts": son["created_at"] if son else None, "ad": son["name"] if son else None,
            "basarili": (True if son else None), "son_basarisiz": hata[0] if hata else None}


def _son_yukleme(conn) -> dict:
    r = conn.execute("SELECT id, ts, satir, data_type, kaynak_ad FROM import_runs WHERE dry_run = 0 "
                     "ORDER BY id DESC LIMIT 1").fetchone()
    if r is None:
        return {"ts": None, "satir": None, "tur": None, "ad": None, "run_id": None}
    return {"ts": r["ts"], "satir": r["satir"], "tur": r["data_type"], "ad": r["kaynak_ad"], "run_id": r["id"]}


# Alan adı → hesap. Sıra yanıt sırasıdır. Test bir alanı bozup yalnız onun "hesaplanamadi" olduğunu doğrular.
BEKLEYEN_ALANLARI = {
    "veri_duzeltme": _veri_duzeltme,
    "kategorisiz_urun": _kategorisiz_urun,
    "ilk_giris_yok": _ilk_giris_yok,
    "son_yedek": _son_yedek,
    "son_yukleme": _son_yukleme,
}


def bekleyen_yaniti(conn) -> dict:
    out: Dict[str, Any] = {}
    for alan, fn in BEKLEYEN_ALANLARI.items():
        try:
            out[alan] = fn(conn)
        except Exception:                                  # tek alanın hatası diğerlerini düşürmez; 0 uydurulmaz
            _log.exception("Ayarlar bekleyen: %s hesaplanamadı", alan)
            out[alan] = HESAPLANAMADI
    return out


@router.get("/bekleyen")
def get_bekleyen(_=Depends(require_admin)):
    conn = get_db()
    try:
        return bekleyen_yaniti(conn)
    finally:
        conn.close()


# ── Tur 63-F (Mesaj 41 H): Hesap kuralları › Hariç tutma — kalıcı kural listele / ekle / etki / geri al ─────────────────
# YALNIZ yönetici (require_admin). Geri alınan kural SİLİNMEZ (durum='geri_alindi', geri alan + ne zaman — tarihçe).
# Her yazım FAIL-CLOSED denetim kaydıyla (yonetim_denetimi). Veri silinmez/düzenlenmez: kural yalnız hesabı süzer.
from fastapi import HTTPException, Request          # noqa: E402
from pydantic import BaseModel                       # noqa: E402

from app.auth import yonetim_denetimi               # noqa: E402
from app.services import haric_tutma as HT          # noqa: E402

KURAL_ANALIZLERI = ("Fiyat analizi", "Tasarruf fırsatı")   # kalıcı kuralın hesapladığı analizler (rapor motoru ayrıca)


class KuralBody(BaseModel):
    duzey: str
    hedefler: list
    neden: str
    aciklama: str
    firma_id: Optional[int] = None


def _kural_etkisi(conn, k: dict) -> dict:
    """Kuralın TÜM veride etkisi (yönetici kapsamı): kalem, sipariş, TL — Etki sütunu ("64 kalem · 2,14 M TL")."""
    e = HT.satir_etkileri(conn, "", [], [HT._kosul(k["duzey"], [k["hedef_id"]], k["firma_id"])])[0]
    return {"kalem": e["kalem"], "siparis": e["siparis"], "tutar": e["tutar"]}


_hedef_durumu = HT.hedef_durumu       # F2: kapsam uyarısı ile aynı tanım (haric_tutma.kayitsiz_uyarisi)


def _kural_satiri(conn, r) -> dict:
    k = dict(r)
    o = HT.kural_ozeti(k)
    return {**o, "durum": k["durum"], "geri_alan": k["geri_alan"], "geri_alma": k["geri_alma"],
            "etki": _kural_etkisi(conn, k), "hedef_durumu": _hedef_durumu(conn, k)}


@router.get("/haric-tutma")
def haric_kurallari(_=Depends(require_admin)):
    """Etkin kurallar önce, sonra geri alınanlar (tarihçe, soluk). Boşsa `kurallar: []` + `bos` metni (Ekle eylemi)."""
    conn = get_db()
    try:
        if not HT.tablo_var(conn):
            return {"kurallar": [], "etkin": 0, "geri_alinan": 0, "bos": "Hariç tutma kuralı yok"}
        rows = conn.execute(f"SELECT * FROM {HT.TABLO} ORDER BY durum = 'geri_alindi', id DESC").fetchall()
        out = [_kural_satiri(conn, r) for r in rows]
        return {"kurallar": out, "etkin": sum(1 for x in out if x["durum"] == "etkin"),
                "geri_alinan": sum(1 for x in out if x["durum"] == "geri_alindi"),
                "bos": None if out else "Hariç tutma kuralı yok", "nedenler": HT.NEDENLER,
                "etki_alani": HT.ETKI_ALANI_METNI, "kural": HT.KURAL_METNI}
    finally:
        conn.close()


@router.post("/haric-tutma")
def haric_kurali_ekle(body: KuralBody, request: Request, user=Depends(require_admin)):
    """Ayarlar › Ekle: ürün ya da kalem için kalıcı kural (aynı doğrulama ve denetim yolu raporun Kalıcı kural seçimiyle)."""
    from app.routers import raporlar as RR
    if body.duzey not in HT.KURAL_DUZEYLERI:
        raise HTTPException(400, "Kalıcı kural yalnız ürün ya da kalem için kurulur")
    conn = get_db()
    try:
        g = RR.HaricBody(duzey=body.duzey, hedefler=body.hedefler, neden=body.neden, aciklama=body.aciklama,
                         kapsam="kural", firma_id=body.firma_id)
        yeni = RR._haric_girdisi(conn, g, body.duzey, user)
        ids = RR._kurallari_yaz(conn, request, user, yeni, body.firma_id, "ayarlar")
        return {"kural_id": ids}
    finally:
        conn.close()


class KuralOnizlemeBody(BaseModel):
    duzey: str
    hedefler: list
    firma_id: Optional[int] = None


ONIZLEME_KAPSAMI = "Fiyat ve tasarruf hesabına giren kalemler · tüm veri, iptal dışı, etkin kurallar zaten dışarıda"


@router.post("/haric-tutma/onizleme")
def haric_kurali_onizleme(body: KuralOnizlemeBody, _=Depends(require_admin)):
    """Tur 65-B: Ekle önizlemesi — YAZMAZ, denetim kaydı yok. Kural kaydedilmeden önce → sonra: fiyat / tasarruf
    hesabına giren kalemler (tüm veri, iptal dışı; etkin kurallar iki tarafta da dışarıda) bu kural eklenince ne olur.
    `fark` = önce − sonra (kalem = etkilenen satır, sipariş yalnız bütün kalemleri çıkınca düşer, TL tutar). Kalem
    kuralı kalemin kendi kimliğiyle eşleşir (firma yok sayılır — `_kurallari_yaz` ile aynı); ürün kuralı firma_id ile
    daralır. Hedef zaten etkin kuraldaysa fark 0 ve `zaten_kural` True (Kuralı ekle 409 verir)."""
    if body.duzey not in HT.KURAL_DUZEYLERI:
        raise HTTPException(400, "Kalıcı kural yalnız ürün ya da kalem için kurulur")
    ids = HT.hedefler_dogrula(body.hedefler)
    firma = body.firma_id if body.duzey == "urun" else None
    conn = get_db()
    try:
        kurallar = HT.etkin_kurallar(conn, tum=True)
        mevcut = HT.kural_kosullari(kurallar)
        f0, p0 = HT.disla_sql(mevcut)
        f1, p1 = HT.disla_sql(mevcut + [HT._kosul(body.duzey, ids, firma)])
        once, sonra = HT.ozet_sorgusu(conn, f0, p0), HT.ozet_sorgusu(conn, f1, p1)
        zaten = any(k["duzey"] == body.duzey and k["hedef_id"] in ids
                    and (body.duzey == "kalem" or k["firma_id"] is None or k["firma_id"] == firma)
                    for k in kurallar)  # kalem kuralı kalemin firmasıyla yazılır; kalem kimliği tek başına eşsiz
        tutar = None if once["tutar"] is None else once["tutar"] - (sonra["tutar"] or 0)
        return {"once": once, "sonra": sonra,
                "fark": {"kalem": once["kalem"] - sonra["kalem"], "siparis": once["siparis"] - sonra["siparis"],
                         "tutar": tutar},
                "zaten_kural": zaten, "kapsam": ONIZLEME_KAPSAMI}
    finally:
        conn.close()


def _kural(conn, kural_id: int):
    r = conn.execute(f"SELECT * FROM {HT.TABLO} WHERE id = ?", (kural_id,)).fetchone() if HT.tablo_var(conn) else None
    if r is None:
        raise HTTPException(404, "Kural bulunamadı")
    return r


def kural_erisimi(conn, k: dict) -> dict:
    """Geri almanın erişimi ("8 rapor ve 3 analiz yeniden hesaplanır"): kuralın kalem çıkardığı kayıtlı raporlar (her
    rapor kendi kapsamında, kural dışı tutularak sayılır) + kuralın hesapladığı analizler. Çözülemeyen rapor sayılır."""
    from app.routers.analytics import _BD_FROM
    from app.services import rapor_motoru as R
    kos, kp = HT._kosul(k["duzey"], [k["hedef_id"]], k["firma_id"])
    rapor, cozulemeyen = 0, 0
    for r in conn.execute("SELECT id, definition FROM main.saved_reports WHERE base != 'hazir'"):
        try:
            d = json.loads(r["definition"])
            from app.routers.raporlar import _coz
            durum, _, _ = _coz(conn, json.dumps(d.get("suzgec") or {}), True)
            d["suzgec"] = {"firma": durum["firma"], "yil": durum["yil"], "f": durum["f"]}
            t = R.dogrula(d)
            if not R.kural_uygulanir(t):          # KAPI 1: kural yalnız fiyat/tasarruf raporunu değiştirir
                continue
            flt, fprm, _ = R._modda("kapali", R._filtre, conn, t)
            n = conn.execute(f"SELECT COUNT(*) {_BD_FROM.format(flt=flt + ' AND ' + kos)}", fprm + kp).fetchone()[0]
            rapor += 1 if n else 0
        except Exception:
            cozulemeyen += 1
    etki = _kural_etkisi(conn, k)
    analiz = list(KURAL_ANALIZLERI) if etki["kalem"] else []
    return {"rapor": rapor, "analiz": len(analiz), "analizler": analiz, "cozulemeyen_rapor": cozulemeyen,
            "etki": etki, "metin": f"{rapor} rapor ve {len(analiz)} analiz yeniden hesaplanır"}


@router.get("/haric-tutma/{kural_id}/etki")
def haric_kurali_etki(kural_id: int, _=Depends(require_admin)):
    """Geri al onay penceresinin erişim satırı — yazmaz."""
    conn = get_db()
    try:
        return kural_erisimi(conn, dict(_kural(conn, kural_id)))
    finally:
        conn.close()


@router.post("/haric-tutma/{kural_id}/geri-al")
def haric_kurali_geri_al(kural_id: int, request: Request, user=Depends(require_admin)):
    """Kuralı geri al: SİLİNMEZ (tarihçe). Cevap etkilenen rapor/analiz sayısını döner."""
    conn = get_db()
    try:
        k = dict(_kural(conn, kural_id))
        if k["durum"] != "etkin":
            raise HTTPException(409, "Kural zaten geri alınmış")
        erisim = kural_erisimi(conn, k)
        from app.services.rapor_paylasim import gorunen_ad
        ad = gorunen_ad(conn, user["id"]) or user.get("username") or ""
        with yonetim_denetimi(request, "haric_kural_geri_al", user=user, target=str(kural_id),
                              detail={"duzey": k["duzey"], "hedef": k["hedef_id"], "rapor": erisim["rapor"],
                                      "analiz": erisim["analiz"]}):
            conn.execute(f"UPDATE {HT.TABLO} SET durum = 'geri_alindi', geri_alan_id = ?, geri_alan = ?, "
                         "geri_alma = ? WHERE id = ? AND durum = 'etkin'", (user["id"], ad, HT.simdi(), kural_id))
            conn.commit()
        return {"kural_id": kural_id, "durum": "geri_alindi", **erisim}
    finally:
        conn.close()
