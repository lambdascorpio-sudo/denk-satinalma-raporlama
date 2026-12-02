"""Geçmiş yüklemeyi yeniden eşleme (Tur 11 T11D; şema onaylı 2026-09-28).

Üç parça:
1. Kaynak dosya saklama — gerçek (kuru olmayan) her uygulamada yüklenen dosya `data/yuklemeler/<run_id>-<güvenli ad>`
   altına yazılır (pano yapıştırması metin olarak, `.txt`). Saklama: son SAKLAMA_SINIRI farklı dosya; eskiler silinir,
   `import_runs` kaydı kalır, `kaynak_dosya` NULL'a çekilir. Klasör veritabanının yanındadır (DB_PATH'i izler);
   yedek servisi yalnız `yedekler/` klasörüne ve veritabanı dosyasına bakar — bu klasör yedeğe girmez, geri dönüş
   onu değiştirmez (import_runs de geri dönüşte korunur: backup.PRESERVED_TABLES → ikisi tutarlı kalır).
2. Satır kaynağı — sipariş/talep/teklif/cari satırı son yazan yüklemenin kimliğini taşır (`import_run_id`,
   database.KAYNAK_DAMGALI_TABLOLAR). Yeniden eşleme yalnız bu yüklemenin (ve bağlı önceki yeniden eşlemelerinin)
   damgasını taşıyan satırı yazar; sonraki bir yüklemenin değiştirdiği satır DOKUNULMAZ ve sayılır.
3. YenidenEsleme — importer.apply_mapping'e verilen bağlam: aynı işlem (transaction) içinde önce/sonra anlık
   görüntüsü ve alan başına fark. "Şüphede silme" (T11E): değer yalnız bu yüklemenin yazdığı kesinse temizlenir —
   teklif grubu bütünüyle yeniden yazılır; serbest alanı yüklemeler arasında birleşen düzeyler temizlenmez, söylenir.
"""
import json
import os
import re
import threading
from collections import Counter
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Set, Tuple

from app import database
from app.database import get_db
from app.services import importer as imp
from app.services.kimlik import numara_anahtari, vkn_gecerli_mi
from app.services.sources import ExcelKaynak, PanoKaynak

SAKLAMA_SINIRI = 20
KLASOR_ADI = "yuklemeler"
DOSYA_UZANTILARI = (".xlsx", ".xls", ".csv", ".txt")
# Saklanan dosya adı: yalnız bu biçim okunur ve budamada silinir (klasöre başka yoldan konmuş dosyaya dokunulmaz)
_AD_RE = re.compile(r"^[1-9][0-9]{0,11}-[A-Za-z0-9_-]{1,80}\.(?:xlsx|xls|csv|txt)$")


class YenidenEslemeHatasi(Exception):
    def __init__(self, durum: int, mesaj: Any):
        super().__init__(str(mesaj))
        self.durum, self.mesaj = durum, mesaj


_KILIT = threading.Lock()


@contextmanager
def kilit():
    """Yeniden eşleme istekleri SIRAYLA koşar (T11E Ş1): hazırlık (sahiplik zinciri, 'zaten yeniden eşlendi' 409)
    ile yazma arasına ikinci bir yeniden eşleme giremez. İkinci istek bekler; ilki yazdıysa hazırlıkta 409 alır.
    Süreç içi kilit — uygulama tek süreçte (uvicorn tek işçi) koşar."""
    with _KILIT:
        yield


# ─── Kaynak dosya saklama ────────────────────────────────────────────────────

def klasor() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(database.DB_PATH)), KLASOR_ADI)


def guvenli_kok(ad: Any, varsayilan: str = "dosya") -> str:
    """Kullanıcının verdiği dosya adından yalnız GÖVDE: yol parçaları (/, \\, sürücü), '..' ve ASCII dışı
    karakterler atılır; 80 karakterle sınırlanır. Uzantı ayrıca, beyaz listeden verilir."""
    taban = re.split(r"[\\/:]", str(ad or ""))[-1]
    kok = os.path.splitext(taban)[0]
    kok = re.sub(r"[^A-Za-z0-9_-]+", "_", kok).strip("_-")[:80].strip("_-")
    return kok or varsayilan


def dosya_yolu(kaynak_dosya: Optional[str]) -> Optional[str]:
    """Saklanan göreli ad → mutlak yol; ad biçim dışıysa, klasör dışına çıkıyorsa ya da dosya yoksa None."""
    if not kaynak_dosya or not _AD_RE.fullmatch(kaynak_dosya):
        return None
    k = os.path.realpath(klasor())
    p = os.path.realpath(os.path.join(k, kaynak_dosya))
    if os.path.dirname(p) != k or not os.path.isfile(p):
        return None
    return p


def sakla(run_id: int, *, ad: Optional[str], yol: Optional[str] = None, metin: Optional[str] = None) -> str:
    """Dosyayı (yol) ya da pano metnini (metin) saklar; dönen: import_runs.kaynak_dosya'ya yazılacak göreli ad."""
    if metin is not None:
        uz = ".txt"
    else:
        uz = os.path.splitext(yol or "")[1].lower()
        if uz not in DOSYA_UZANTILARI or uz == ".txt":
            raise ValueError(f"saklanamayan dosya türü: {uz or '?'}")
    rel = f"{int(run_id)}-{guvenli_kok(ad, 'pano' if metin is not None else 'dosya')}{uz}"
    if not _AD_RE.fullmatch(rel):
        raise ValueError("güvenli dosya adı üretilemedi")
    d = klasor()
    os.makedirs(d, exist_ok=True)
    hedef = os.path.join(d, rel)
    gecici = hedef + ".part"                       # yarım yazılmış dosya asla saklanan adla görünmez
    if metin is not None:
        with open(gecici, "w", encoding="utf-8", errors="surrogatepass", newline="") as f:   # eşsiz vekil karakter de birebir
            f.write(metin)
    else:
        with open(yol, "rb") as src, open(gecici, "wb") as dst:
            while True:
                parca = src.read(1 << 20)
                if not parca:
                    break
                dst.write(parca)
    os.replace(gecici, hedef)
    return rel


def kaydet(run_id: int, *, ad: Optional[str], yol: Optional[str] = None, metin: Optional[str] = None) -> Dict:
    """Sakla + kayda işle + buda. Çağıran içe aktarma kilidinin (backup.import_guard) İÇİNDEDİR."""
    rel = sakla(run_id, ad=ad, yol=yol, metin=metin)
    kaynak_dosya_isle(run_id, rel)
    try:
        bud = budama()
    except Exception as e:     # budama düşerse bu yüklemenin dosyası yine saklıdır (kayıt dolu) — yanıt DB ile tutarlı
        bud = {"hata": f"Eski kaynak dosyalar budanamadı (bu yüklemenin dosyası saklandı): {e}"}
    return {"kaynak_dosya": rel, "budama": bud}


def kaynak_dosya_isle(run_id: int, rel: Optional[str]) -> None:
    conn = get_db()
    try:
        conn.execute("UPDATE import_runs SET kaynak_dosya=? WHERE id=?", (rel, int(run_id)))
        conn.commit()
    finally:
        conn.close()


def budama(sinir: Optional[int] = None) -> Dict[str, int]:
    """En yeni `sinir` FARKLI dosya tutulur (yeniden eşleme kaydı aynı dosyayı paylaşır, ikinci kez sayılmaz).
    Tutulmayan dosyanın kayıtlarında kaynak_dosya NULL olur; klasördeki biçime uyan ama hiçbir tutulan kaydın
    göstermediği dosya (eski / yarım kalmış) silinir. Başka ada sahip dosyaya dokunulmaz."""
    sinir = SAKLAMA_SINIRI if sinir is None else int(sinir)
    conn = get_db()
    try:
        rows = conn.execute("SELECT id, kaynak_dosya FROM import_runs WHERE kaynak_dosya IS NOT NULL "
                            "ORDER BY id DESC").fetchall()
        tut: List[str] = []
        for _id, ad in rows:
            if ad not in tut and len(tut) < sinir:
                tut.append(ad)
        tut_kume = set(tut)
        dusen = [(r[0],) for r in rows if r[1] not in tut_kume]
        conn.executemany("UPDATE import_runs SET kaynak_dosya=NULL WHERE id=?", dusen)
        conn.commit()
    finally:
        conn.close()
    silinen = 0
    d = klasor()
    if os.path.isdir(d):
        for ad in os.listdir(d):
            yarim = ad.endswith(".part") and _AD_RE.fullmatch(ad[:-5])
            if (_AD_RE.fullmatch(ad) and ad not in tut_kume) or yarim:
                try:
                    os.remove(os.path.join(d, ad))
                    silinen += 1
                except OSError:
                    pass
    return {"tutulan": len(tut_kume), "kaydi_bosaltilan": len(dusen), "silinen_dosya": silinen}


# ─── Yükleme kaydı ayrıntısı ─────────────────────────────────────────────────

def _run_satiri(conn, run_id: int) -> Optional[Dict]:
    r = conn.execute("SELECT * FROM import_runs WHERE id=?", (int(run_id),)).fetchone()
    if r is None:
        return None
    d = dict(r)
    d["dry_run"] = bool(d["dry_run"])
    d["data_type"] = imp.veri_turu(d["data_type"])     # T16B: eski orders_sa / orders_sd kaydı → orders
    d.pop("dokum_araliklari", None)                    # Tur 80-A: firma başına ham kayıt, yanıta girmez
    for alan in ("kalite", "esleme"):
        try:
            d[alan] = json.loads(d[alan]) if d.get(alan) else None
        except ValueError:
            d[alan] = None
    return d


def _sonraki_esleme(conn, run_id: int) -> Optional[int]:
    r = conn.execute("SELECT id FROM import_runs WHERE onceki_run_id=? AND dry_run=0 ORDER BY id DESC LIMIT 1",
                     (int(run_id),)).fetchone()
    return r[0] if r else None


def _soy(conn, run_id: int) -> List[int]:
    """Yüklemenin kendisi + bağlı olduğu önceki yeniden eşleme zinciri (en eski en sonda)."""
    out: List[int] = []
    cur: Optional[int] = int(run_id)
    while cur is not None and cur not in out:
        out.append(cur)
        r = conn.execute("SELECT onceki_run_id FROM import_runs WHERE id=?", (cur,)).fetchone()
        cur = r[0] if r else None
    return out


def _engel(d: Dict, yol: Optional[str], sonraki: Optional[int]) -> Optional[Tuple[int, str]]:
    if d["dry_run"]:
        return 409, "Kuru çalıştırma veri yazmadı — yeniden eşlenemez"
    if d["data_type"] not in imp.DATA_TYPES:
        return 409, "Bu yükleme türü yeniden eşlenemez"
    if sonraki is not None:
        return 409, f"Bu yükleme zaten yeniden eşlendi (kayıt #{sonraki}) — en son kaydı yeniden eşleyin"
    if not d.get("esleme") or not isinstance(d["esleme"], dict) or not d.get("kaynak_dosya") or yol is None:
        return 409, "Kaynak dosya saklanmamış — dosyayı yeniden yükleyin"
    return None


def kaynak_kur(esleme: Dict, yol: str):
    if esleme.get("kaynak_tur") == "pano":
        with open(yol, encoding="utf-8", errors="surrogatepass", newline="") as f:
            return PanoKaynak(f.read(), ad=esleme.get("kaynak_ad") or "pano")
    return ExcelKaynak(yol, os.path.splitext(yol)[1], ad=esleme.get("kaynak_ad"))


def _kalan_satir(conn, run_id: int) -> int:
    """Tur 20-D: bu yüklemenin damgasını (import_run_id) HÂLÂ taşıyan veri satırı sayısı. 0 → yüklemeden panoda kayıt
    kalmadı (geri alındı ya da sonraki yüklemeler hepsini yeniden yazdı) — paket sonucu "Geri al"ı yeniden sunmaz."""
    n = 0
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        if t in database.DAMGALI_ESLEME_TABLOLARI:       # Tur 82: eşleme hafızası panoda kayıt değil
            continue
        if any(c[1] == "import_run_id" for c in conn.execute(f'PRAGMA table_info("{t}")').fetchall()):
            n += conn.execute(f'SELECT COUNT(*) FROM "{t}" WHERE import_run_id=?', (run_id,)).fetchone()[0]
    return n


def run_getir(run_id: int, ozet: bool = False) -> Optional[Dict]:
    """GET /api/import/runs/{id}: kayıt özeti + esleme + dosya var mı + yeniden eşlenebilir mi (+ başlıklar)
    + `kalan_satir` (Tur 20-D). `ozet`: saklı dosya okunmaz (`basliklar` null) — paket sonucunun hafif durum sorgusu."""
    conn = get_db()
    try:
        d = _run_satiri(conn, run_id)
        if d is None:
            return None
        sonraki = _sonraki_esleme(conn, run_id)
        kayda_temizlenmedi_ekle(conn, d)
        d["kalan_satir"] = _kalan_satir(conn, run_id)
    finally:
        conn.close()
    yol = dosya_yolu(d.get("kaynak_dosya"))
    engel = _engel(d, yol, sonraki)
    d["dosya_var"] = yol is not None
    d["sonraki_esleme_id"] = sonraki
    d["yeniden_eslenebilir"] = engel is None
    d["engel"] = engel[1] if engel else None
    d["basliklar"] = None
    if engel is None and not ozet:
        try:
            basliklar, _satirlar = kaynak_kur(d["esleme"], yol).oku(_okuma_parametreleri(d["esleme"], None, None))
            d["basliklar"] = list(basliklar)
        except Exception as e:           # okunamayan saklı dosya: kayıt yine döner, neden söylenir
            d["yeniden_eslenebilir"] = False
            d["engel"] = f"Saklanan dosya okunamadı: {e}"
    return d


# ─── Kalıcı "temizlenmedi" izi (T11G Y1) ─────────────────────────────────────
# Gerçek yeniden eşleme, temizlemediği (yerinde bıraktığı) değerleri yeni yükleme kaydının `kalite.temizlenmedi`
# alanına kayıt kimliği + değerle yazar (şema değişmez). Okurken yalnız değeri HÂLÂ aynı olan kayıt sayılır: elle
# düzeltilen ya da sonradan başka değer yazılan kayıt "elle düzeltilecek" listesinden düşer.

def temizlenmedi_kalici_oku(kalite: Any) -> List[Dict[str, Any]]:
    if isinstance(kalite, str):
        try:
            kalite = json.loads(kalite)
        except ValueError:
            return []
    liste = kalite.get("temizlenmedi") if isinstance(kalite, dict) else None
    return [o for o in (liste if isinstance(liste, list) else [])
            if isinstance(o, dict) and isinstance(o.get("alan"), str) and isinstance(o.get("degerler"), list)
            and ((o.get("tablo") in TEMIZLENMEYEN_TABLOLAR and o["alan"].startswith("alan:"))
                 or (o.get("tablo") == "suppliers" and o["alan"] in TEDARIKCI_ALANLARI))]


def hala_duran(conn, tablo: str, alan: str, degerler: List) -> List[Tuple[int, Any]]:
    """Kalıcı listedeki (kayıt, değer) çiftlerinden değeri hâlâ aynı olanlar."""
    sutunlu = tablo == "suppliers"
    if not ((tablo in TEMIZLENMEYEN_TABLOLAR and alan.startswith("alan:"))
            or (sutunlu and alan in TEDARIKCI_ALANLARI)):
        return []
    k = alan if sutunlu else alan[5:]
    beklenen = {int(c[0]): c[1] for c in degerler if isinstance(c, list) and len(c) == 2}
    ids = sorted(beklenen)
    out = []
    for n in range(0, len(ids), 500):
        parca = ids[n:n + 500]
        for r in conn.execute(f"SELECT id, {k if sutunlu else 'extra'} AS d FROM {tablo} "
                              f"WHERE id IN ({','.join('?' * len(parca))})", parca).fetchall():
            v = r["d"] if sutunlu else imp._loads(r["d"]).get(k)
            if v is not None and v == beklenen[r["id"]]:
                out.append((r["id"], v))
    return out


def kararli_kayitlar(conn, tablo: str, alan: str) -> Dict[int, Any]:
    """Veri düzeltme merkezi (Tur 14E): kayıt → geri alınmamış EN SON düzeltme kararının yazdığı değer. Değeri hâlâ bu
    olan kayıt kararlıdır ("mevcut kalsın" değeri değiştirmez) ve elle düzeltilecek sayısına girmez."""
    try:
        rows = conn.execute("SELECT kayit_id, yeni FROM degisiklik_kaydi WHERE tur='duzeltme' AND geri_alindi=0 "
                            "AND tablo=? AND alan=? ORDER BY id", (tablo, alan)).fetchall()
    except Exception:            # şema göçü öncesi (tablo yok)
        return {}
    return {r[0]: (json.loads(r[1]) if r[1] is not None else None) for r in rows}


def kayda_temizlenmedi_ekle(conn, d: Dict) -> Dict:
    """Yükleme kaydı sözlüğüne `temizlenmedi` (değeri hâlâ duran ve karar verilmemiş kayıt sayısıyla) +
    `elle_duzeltilecek` (toplam) ekler; ağır kayıt/değer listesi yanıttaki `kalite`den çıkarılır — değerler Veri
    düzeltme merkezinin değerli ucundadır (/api/veri-duzeltme/elle/grup)."""
    kal = d.get("kalite")
    d["temizlenmedi"] = []
    for oge in temizlenmedi_kalici_oku(kal):
        karar = kararli_kayitlar(conn, oge["tablo"], oge["alan"])
        n = sum(1 for i, v in hala_duran(conn, oge["tablo"], oge["alan"], oge["degerler"])
                if not (i in karar and karar[i] == v))
        if n:
            d["temizlenmedi"].append({k: v for k, v in oge.items() if k != "degerler"} | {"kayit": n})
    d["elle_duzeltilecek"] = sum(t["kayit"] for t in d["temizlenmedi"])
    if isinstance(kal, dict) and "temizlenmedi" in kal:
        d["kalite"] = {k: v for k, v in kal.items() if k != "temizlenmedi"}
    return d


def kayitlara_temizlenmedi_ekle(kayitlar: List[Dict]) -> List[Dict]:
    """GET /api/import/runs listesi: her kayda `elle_duzeltilecek` N (+ güncel `temizlenmedi`)."""
    conn = get_db()
    try:
        for d in kayitlar:
            kayda_temizlenmedi_ekle(conn, d)
    finally:
        conn.close()
    return kayitlar


# ─── Yeniden eşleme hazırlığı ───────────────────────────────────────────────

def _okuma_parametreleri(esleme: Dict, yeni_mapping: Optional[Dict], binlik_nokta: Optional[bool]) -> Dict:
    """Saklı okuma parametreleri; pano binlik kararı sayısal sütunları YENİ eşlemeden yeniden hesaplar."""
    p = dict(esleme.get("kaynak_parametreleri") or {})
    p.pop("binlik_nokta_sutunlari", None)
    p.pop("ondalik_nokta_sutunlari", None)
    if esleme.get("kaynak_tur") == "pano":
        karar = binlik_nokta if binlik_nokta is not None else esleme.get("binlik_nokta")
        sayisal = sayisal_sutunlar(yeni_mapping if yeni_mapping is not None else esleme.get("mapping") or {})
        if karar is True:
            p["binlik_nokta_sutunlari"] = sayisal
        elif karar is False:
            p["ondalik_nokta_sutunlari"] = sayisal
        p["onizleme"] = False
    return p


NUMERIC_FIELDS = {"quantity", "unit_price", "exchange_rate", "amount_excl_tax", "amount_incl_tax",
                  "received_qty", "approval_to_order_days", "price", "debt", "credit", "balance",
                  "debt_tl", "credit_tl", "balance_tl"}


def sayisal_sutunlar(mapping: Dict) -> List[int]:
    return sorted({int(v) for k, v in (mapping or {}).items()
                   if k in NUMERIC_FIELDS and v is not None and not isinstance(v, bool)})


def _mapping_dogrula(data_type: str, mapping: Any) -> Dict[str, Optional[int]]:
    if not isinstance(mapping, dict):
        raise YenidenEslemeHatasi(422, "Eşleme bir nesne olmalı (alan → sütun numarası)")
    alanlar = imp.DATA_TYPES[data_type]["fields"]
    out: Dict[str, Optional[int]] = {}
    for k, v in mapping.items():
        if k not in alanlar:
            raise YenidenEslemeHatasi(422, f"Bu veri türünde olmayan alan: {k}")
        if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 0):
            raise YenidenEslemeHatasi(422, f"Geçersiz sütun numarası: {k}")
        out[k] = v
    return out


class Hazirlik:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def hazirla(run_id: int, yeni_mapping: Any, *, binlik_nokta: Optional[bool] = None) -> Hazirlik:
    """Doğrular ve yeniden eşlemenin girdilerini kurar. Hata: YenidenEslemeHatasi(durum, mesaj)."""
    conn = get_db()
    try:
        d = _run_satiri(conn, run_id)
        if d is None:
            raise YenidenEslemeHatasi(404, "Yükleme kaydı bulunamadı")
        sonraki = _sonraki_esleme(conn, run_id)
        soy = _soy(conn, run_id)
    finally:
        conn.close()
    yol = dosya_yolu(d.get("kaynak_dosya"))
    engel = _engel(d, yol, sonraki)
    if engel:
        raise YenidenEslemeHatasi(*engel)
    esleme = d["esleme"]
    dt = d["data_type"]
    mapping = _mapping_dogrula(dt, yeni_mapping)
    eski = esleme.get("mapping") or {}
    anahtar = [a for a in imp.ANAHTAR_ALANLARI[dt]      # sipariş: talep no yalnız eşleşme anahtarıysa kimliktir
               if not (dt == "orders" and a == "internal_req_no"
                       and (esleme.get("match_key") or "order_no") != "internal_req_no")]
    degisen = [a for a in anahtar if imp._to_idx(eski.get(a)) != imp._to_idx(mapping.get(a))]
    kaynak = kaynak_kur(esleme, yol)
    if degisen:
        try:                                    # hangi anahtarın hangi sütundan hangisine değiştiği söylenir
            basliklar = list(kaynak.oku(_okuma_parametreleri(esleme, None, None))[0])
        except Exception:
            basliklar = []

        def ad(v):
            i = imp._to_idx(v)
            if i is None:
                return None
            b = basliklar[i] if i < len(basliklar) else None
            return str(b).strip() if b is not None and str(b).strip() else f"Sütun {i + 1}"
        etiketler = imp.DATA_TYPES[dt]["fields"]
        raise YenidenEslemeHatasi(422, {
            "mesaj": "Kaydı tanımlayan anahtar sütunu değişemez — yanlış satır eşleşirdi. Dosyayı doğru eşlemeyle "
                     "yeniden yükleyin. Değişen anahtar: "
                     + ", ".join(str(etiketler.get(a, {}).get("label") or a) for a in degisen),
            "alanlar": degisen,
            "degisen": [{"alan": a, "etiket": etiketler.get(a, {}).get("label") or a,
                         "once_sutun": ad(eski.get(a)), "sonra_sutun": ad(mapping.get(a))} for a in degisen]})
    params = _okuma_parametreleri(esleme, mapping, binlik_nokta)
    if kaynak.tur == "pano":
        sayisal = sayisal_sutunlar(mapping)
        belirsiz = [u for u in kaynak.oku(params).uyarilar if u.get("tur") == "binlik" and u["sutun"] in sayisal]
        karar = binlik_nokta if binlik_nokta is not None else esleme.get("binlik_nokta")
        if belirsiz and karar is None:
            raise YenidenEslemeHatasi(422, {
                "mesaj": "Sayısal sütunda '1.234' biçimi binlik mi ondalık mı belirsiz; binlik_nokta true (binlik) "
                         "ya da false (ondalık) gönderin", "sutunlar": belirsiz})
    yeni_esleme = dict(esleme, mapping=mapping, mod="merge", kaynak_parametreleri=params)
    if kaynak.tur == "pano":
        yeni_esleme["binlik_nokta"] = binlik_nokta if binlik_nokta is not None else esleme.get("binlik_nokta")
    esleme_ayni = (_esleme_ozu(eski) == _esleme_ozu(mapping)
                   and (kaynak.tur != "pano" or yeni_esleme.get("binlik_nokta") == esleme.get("binlik_nokta")))

    def baglam_kur():
        return YenidenEsleme(data_type=dt, sahip=soy, eski_mapping=eski,
                             store_unmapped=esleme.get("store_unmapped", True), kaynak_run_id=int(run_id),
                             yeni_mapping=mapping, esleme_ayni=esleme_ayni)
    return Hazirlik(run=d, esleme=esleme, yeni_esleme=yeni_esleme, mapping=mapping, kaynak=kaynak, params=params,
                    baglam=baglam_kur(), baglam_kur=baglam_kur, esleme_ayni=esleme_ayni, data_type=dt)


def _esleme_ozu(mapping: Dict) -> Dict[str, int]:
    """Eşleme karşılaştırması (T11G Y2): boş (None) alan yok sayılır, sütun numarası tamsayıya indirgenir."""
    return {k: imp._to_idx(v) for k, v in (mapping or {}).items() if imp._to_idx(v) is not None}


# ─── Yeniden eşleme bağlamı (apply_mapping içinde, aynı işlem) ───────────────

_TABLOLAR = {
    "orders": ("purchase_orders",), "requisitions": ("requisitions",),
    "quotes": ("quotes",), "ledger": ("ledger_balances",),
}
# T24A: donem_tarihi SANAL sütundur (onay/sipariş tarihinden türer) — kendi farkı yok, kaynak sütunların farkı yeter
_KARSILASTIRILMAZ = {"id", "import_run_id", "order_id", "requisition_id", "donem_tarihi"}


def _dj(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True, default=str)


def _sirali(anahtarlar) -> List:
    """Kayıt anahtarları doğal sırada (kimlik / (sipariş, kalem)); karışık türde (teklif grubu, NULL) metin sırası."""
    try:
        return sorted(anahtarlar)
    except TypeError:
        return sorted(anahtarlar, key=_dj)


def _duz(row) -> Dict[str, Any]:
    d = dict(row)
    ex = imp._loads(d.pop("extra", None))
    for k in _KARSILASTIRILMAZ:
        d.pop(k, None)
    for k, v in ex.items():
        d["alan:" + k] = v
    return d


# Satır sahipliği değerin kendisini kanıtlamayan düzeyler: sipariş başlığı / talep / cari serbest alanı yüklemeler
# arasında BİRLEŞTİRİLİR (satır damgası "satırı son kim yazdı"yı söyler, serbest alanın her anahtarını değil); ürün
# alanının damgası hiç yok. "Şüphede silme" (T11E KAPI kararı): yeniden eşleme buralarda DEĞER TEMİZLEMEZ — eski
# eşlemede olup yenisinde olmayan alan yerinde kalır ve sonuçta `temizlenmedi` altında kayıt sayısıyla söylenir.
# Değer doldurma/değiştirme (yeni eşlemenin getirdiği) serbesttir. Sipariş kalemi (sahip siparişte her yüklemede
# baştan yazılır) ve teklif satırı (grup bütünüyle bu yüklemenin olduğunda yeniden yazılır) satır düzeyinde kesindir.
TEMIZLENMEYEN_TABLOLAR = ("purchase_orders", "requisitions", "ledger_balances", "products", "quotes")
# T11G: tedarikçi düzeyi (satır damgası yok, yüklemeler arasında paylaşılır): yeni eşlemenin getirdiği VKN / tedarikçi
# kodu doldurulur ya da değiştirilir, kaldırılan alan TEMİZLENMEZ (temizlenmedi, düzey "tedarikçi").
TEDARIKCI_ALANLARI = {"vkn": "supplier_vkn", "supplier_code": "supplier_code"}     # sütun → eşleme alanı
KALICI_TABLOLAR = TEMIZLENMEYEN_TABLOLAR + ("suppliers",)
TEMIZLENMEDI_NOTU = "temizlenmedi — başka yüklemeler de yazmış olabilir; gerekirse elle düzeltin"


DUZEY = {"purchase_orders": "sipariş başlığı", "order_items": "sipariş kalemi", "requisition_items": "talep kalemi",
         "products": "ürün",
         "quotes": "teklif", "requisitions": "talep", "ledger_balances": "cari", "suppliers": "tedarikçi"}
# Para alanları (ekranda işaretli gösterilir; kırmızı çizgi 1)
PARA_ALANLARI = {"unit_price", "exchange_rate", "amount_excl_tax", "amount_incl_tax", "price", "debt", "credit",
                 "balance", "debt_tl", "credit_tl", "balance_tl"}
# Tablo sütunu → eşleme alanı (adı farklı olanlar); diğerleri aynı adla eşlemede
_SUTUN_ALANI = {"supplier_id": "supplier_name", "product_id": "product_name", "company_id": "company_code",
                "vkn": "supplier_vkn"}
ORNEK_SINIRI = 3


DegisiklikYok = imp.YenidenEslemeDegisiklikYok


class YenidenEsleme:
    def __init__(self, *, data_type: str, sahip: List[int], eski_mapping: Dict, store_unmapped: bool,
                 kaynak_run_id: int, yeni_mapping: Optional[Dict] = None, esleme_ayni: bool = False):
        self.data_type = imp.veri_turu(data_type)
        self.sahip: Set[int] = set(sahip)
        self.eski_mapping = eski_mapping
        self.yeni_mapping = yeni_mapping or {}
        self.dokunulmayan_yukleme: Set[int] = set()
        self._urun_ad: Dict[int, Any] = {}
        self.store_unmapped = store_unmapped
        self.kaynak_run_id = kaynak_run_id
        self.korunan = 0
        self.korunan_kayit: Set[Tuple[str, int]] = set()
        self.bulunamayan = 0
        self.damga: Optional[int] = None
        # teklif grupları (T11E B1)
        self._teklif: Dict[Tuple, Dict] = {}
        self._teklif_dosya: Dict[Tuple, List[Tuple[Tuple, Dict]]] = {}
        self.dokunulmayan_grup = 0
        self.uyusmayan_grup = 0
        self.uyusmayan_satir = 0
        self.temizlenen: Dict[str, Dict[str, int]] = {}
        self.esleme_ayni = esleme_ayni
        self.tedarikci_catisma = 0
        self._ted_ad: Dict[int, Any] = {}
        # T11G Y1: yükleme kaydına (import_runs.kalite.temizlenmedi) kalıcı yazılan liste — kayıt kimliği + değer
        self.temizlenmedi_kalici: List[Dict[str, Any]] = []

    # importer satır işlevleri çağırır
    def yazilabilir(self, tablo: str, existing) -> bool:
        if existing is None:
            self.bulunamayan += 1              # satır artık yok (sonraki yükleme / veri silme) — yeniden EKLENMEZ
            return False
        if existing["import_run_id"] in self.sahip:
            return True
        self.korunan += 1
        self.korunan_kayit.add((tablo, existing["id"]))
        if existing["import_run_id"] is not None:
            self.dokunulmayan_yukleme.add(existing["import_run_id"])
        return False

    def tedarikci_yaz(self, conn, sid: Optional[int], onbellek, alanlar: Dict[str, Any],
                      firma: Optional[int] = None) -> None:
        """T11G: yeni eşlemenin getirdiği tedarikçi düzeyi değeri (VKN / tedarikçi kodu) yazılır — doldurma ve
        değiştirme; boş değer mevcut değeri TEMİZLEMEZ. VKN başka tedarikçinindeyse (tekil) yazılmaz, sayılır.
        Tur 82: kodun kimliği firma kapsamlı eşlemedir (`importer.tedarikci_kodu_esle`, normal yüklemeyle TEK işlev):
        (firma, kod) eşlemesi yazılır; aynı firmada kod başka tedarikçiye eşliyse ezilmez, çatışma sayılır.
        `suppliers.supplier_code` yalnız gösterimdir (değiştirilir; başka firmadaki bağları etkilemez)."""
        yeni = {k: str(v).strip() for k, v in alanlar.items() if v is not None and str(v).strip()
                and (k != "vkn" or vkn_gecerli_mi(v))}      # KPI H1: yer tutucu VKN tedarikçiye (UNIQUE) yazılmaz
        if sid and "supplier_code" in yeni:                   # Tur 82: aday önekli kod yazılmaz (importer ile tek kapı)
            kapi = onbellek if onbellek is not None else imp.KimlikOnbellegi(conn)
            if kapi.tedarikci_kodu(yeni["supplier_code"]) is None:
                del yeni["supplier_code"]
        if not sid or not yeni:
            return
        r = conn.execute("SELECT vkn, supplier_code FROM suppliers WHERE id=?", (sid,)).fetchone()
        if r is None:
            return
        for k, v in yeni.items():
            if k == "supplier_code":
                sahip = imp.tedarikci_kodu_esle(conn, onbellek, firma, sid, v)
                if sahip is not None and sahip != sid:
                    self.tedarikci_catisma += 1
                    continue
            if r[k] == v:
                continue
            if k == "vkn":
                # T15A: VKN kimlik ANAHTARIYLA karşılaştırılır (importer.tedarikci_doldur ile aynı kural, kimlik.
                # numara_anahtari): aynı anahtar = aynı VKN (yazım farkı değişiklik değil); başka tedarikçide aynı
                # anahtar → yazılmaz, sayılır (eskiden ham eşitlik: "0123" ile "123" iki ayrı VKN sayılıyordu)
                a = numara_anahtari(v)
                if numara_anahtari(r[k]) == a:
                    continue
                if any(numara_anahtari(x) == a for (x,) in conn.execute(
                        "SELECT vkn FROM suppliers WHERE vkn IS NOT NULL AND id<>?", (sid,))):
                    self.tedarikci_catisma += 1
                    continue
            conn.execute(f"UPDATE suppliers SET {k}=? WHERE id=?", (v, sid))
            if k == "vkn" and onbellek is not None:
                onbellek.tedarikci()[0].setdefault(v, sid)

    # ─── Teklif: grup bütünüyle yeniden yazılır (T11E B1) ───────────────────
    def _ham(self, row) -> Tuple:
        """Dosya satırının teklif grubu anahtarı — importer'ın kimlik çözümüyle birebir (firma kodu büyük harf,
        tedarikçi/ürün adı kırpılmış; boş → None). Anahtar sütunları eski ve yeni eşlemede aynıdır (hazirla).
        T15A: teklif no / talep no saklı anahtar kuralıyla (`kimlik.numara_anahtari`) — veritabanı grubu da
        rfq_key / internal_req_key ile okunur (`_teklif_karar`)."""
        m = self.eski_mapping

        def s(f):
            return imp._str(row, imp._to_idx(m.get(f)))
        firma = s("company_code")
        return (numara_anahtari(s("rfq_no")), numara_anahtari(s("internal_req_no")), firma.upper() if firma else None,
                s("supplier_name") or None, s("product_name") or None)

    @staticmethod
    def _grup(anahtar: Tuple) -> Tuple:
        """importer'ın (teklif no, talep no, firma, tedarikçi, ürün) anahtarı → numaralar saklı anahtar kuralıyla:
        "00123" ve "123" satırları AYNI grup (DB'de aynı internal_req_key) — iki kez karar verilip yeni yazılan
        satırlar silinmez."""
        rfq, req, cid, sid, pid = anahtar
        return (numara_anahtari(rfq), numara_anahtari(req), cid, sid, pid)

    def _eski_fiyat(self, row) -> Tuple:
        m = self.eski_mapping
        return (imp._float(row, imp._to_idx(m.get("price"))), imp._str(row, imp._to_idx(m.get("currency"))))

    def teklif_grubu(self, conn, anahtar: Tuple, row) -> Optional[Dict]:
        """Dosya satırı için karar. None: gruba dokunulmaz (satır sayılır). Sözlük: grup silindi, satır yeni
        eşlemeyle yazılır; dönen sözlük bu satırın eski karşılığından TAŞINAN serbest alanlar (bu yüklemenin
        yazmadığı, başka yüklemenin birleştirdiği anahtarlar)."""
        anahtar = self._grup(anahtar)
        g = self._teklif.get(anahtar)
        if g is None:
            g = self._teklif[anahtar] = self._teklif_karar(conn, anahtar, self._ham(row))
        if g["durum"] == "yok":
            self.bulunamayan += 1
            return None
        if g["durum"] == "korunan":
            self.korunan += 1
            return None
        if g["durum"] == "uyusmayan":
            self.uyusmayan_satir += 1
            return None
        return dict(g["tasinan"].get(self._eski_fiyat(row), {}))

    def _teklif_karar(self, conn, anahtar: Tuple, ham: Tuple) -> Dict:
        rfq, req, cid, sid, pid = anahtar            # numaralar saklı anahtar (`_grup`)
        esit = "rfq_key=?" if rfq else "rfq_key IS NULL"
        prm = ((rfq,) if rfq else ()) + (req, cid, sid, pid)
        rows = conn.execute(
            f"SELECT id, price, currency, extra, import_run_id FROM quotes WHERE {esit} AND internal_req_key=? "
            "AND company_id=? AND supplier_id IS ? AND product_id IS ? ORDER BY id", prm).fetchall()
        if not rows:
            return {"durum": "yok"}
        if any(r["import_run_id"] not in self.sahip for r in rows):
            # sonraki (ya da zincir dışı) bir yüklemenin satırı var: grup bütünüyle dokunulmaz
            self.dokunulmayan_grup += 1
            self.korunan_kayit |= {("quotes", r["id"]) for r in rows}
            self.dokunulmayan_yukleme |= {r["import_run_id"] for r in rows
                                          if r["import_run_id"] is not None and r["import_run_id"] not in self.sahip}
            return {"durum": "korunan"}
        dosya = self._teklif_dosya.get(ham, [])
        tum = [f for f, _ex in dosya]                            # T12A birleştirmesi: dosyanın her satırı (fiyat+para)
        ayrik = list(dict.fromkeys(tum))      # tümünü yaz (replace) modunun tam-kopya atlaması: fiyat+para tekil
        db = Counter((r["price"], r["currency"]) for r in rows)
        if db == Counter(tum):
            tekil = False
        elif db == Counter(ayrik):
            tekil = True
        else:
            # grup, bu dosyanın eski eşlemeyle yazdığı satırlarla birebir örtüşmüyor (ör. T12A öncesi birleştirmede
            # aynı anahtarlı satırlar tek satıra inmiş): hangi satırın hangi dosya satırı olduğu kesin değil → dokunulmaz
            self.uyusmayan_grup += 1
            return {"durum": "uyusmayan"}
        uretilen: Dict[Tuple, Set[str]] = {}
        for f, ex in dosya:
            uretilen.setdefault(f, set()).update(ex)
        kaldir = self._kaldirilan("quotes")
        tasinan: Dict[Tuple, Dict] = {}
        for r in rows:
            f = (r["price"], r["currency"])
            d = imp._loads(r["extra"])
            for k in [k for k in d if k in uretilen.get(f, ())]:
                d.pop(k)                       # bu yüklemenin yazdığı değer: yeni eşlemeden yeniden yazılır
                if k in kaldir:
                    self.temizlenen.setdefault("quotes", {}).setdefault(k, 0)
                    self.temizlenen["quotes"][k] += 1
            tasinan[f] = d
        ids = [r["id"] for r in rows]
        conn.execute(f"DELETE FROM quotes WHERE id IN ({','.join('?' * len(ids))})", ids)
        return {"durum": "yaz", "tasinan": tasinan, "tekil": tekil}

    def teklif_tekil(self, anahtar: Tuple) -> bool:
        """Yazılan grupta tam aynı dosya satırı tek satıra mı iner (tümünü yaz yüklemesi) — yoksa her dosya satırı
        ayrı satır mı (T12A birleştirme yüklemesi; grup DB'de dosyanın tüm satırlarıyla örtüştü)."""
        return self._teklif.get(self._grup(anahtar), {}).get("tekil", True)

    def _kaldirilan(self, tablo: str) -> Set[str]:
        return self.eski_anahtar.get(tablo, set()) - self.yeni_anahtar.get(tablo, set())

    # ─── Anlık görüntü / fark ───────────────────────────────────────────────
    def _sahip_sql(self) -> Tuple[str, List[int]]:
        ids = sorted(self.sahip)
        return ",".join("?" * len(ids)), ids

    def _anlik(self, conn) -> Dict[str, Dict]:
        ph, ids = self._sahip_sql()
        out: Dict[str, Dict] = {}
        for t in _TABLOLAR[self.data_type]:
            if t == "quotes":
                # teklif satırı yeniden yazılınca kimliği değişir: grup anahtarı + grup içi sıra ile eşlenir
                sira: Dict[Tuple, int] = {}
                d: Dict[Tuple, Dict] = {}
                for r in conn.execute(f"SELECT * FROM quotes WHERE import_run_id IN ({ph}) ORDER BY id", ids):
                    g = (r["rfq_key"], r["internal_req_key"], r["company_id"], r["supplier_id"], r["product_id"])
                    n = sira.get(g, 0)
                    sira[g] = n + 1
                    d[g + (n,)] = _duz(r)
                out[t] = d
                continue
            out[t] = {r["id"]: _duz(r) for r in conn.execute(
                f"SELECT * FROM {t} WHERE import_run_id IN ({ph})", ids)}
        if self.data_type in ("orders", "ledger"):
            # T11G: bu yüklemenin satırlarının bağlı olduğu tedarikçilerin VKN / kodu (fark + temizlenmedi)
            t0 = _TABLOLAR[self.data_type][0]
            out["suppliers"] = {}
            for r in conn.execute(f"SELECT id, name, vkn, supplier_code FROM suppliers WHERE id IN "
                                  f"(SELECT supplier_id FROM {t0} WHERE import_run_id IN ({ph}))", ids):
                out["suppliers"][r["id"]] = {k: r[k] for k in TEDARIKCI_ALANLARI}
                self._ted_ad[r["id"]] = r["name"]
        urun_sql = []
        if self.data_type == "orders":
            kalem: Dict[Tuple[int, int], Dict] = {}
            sira2: Dict[int, int] = {}
            for r in conn.execute(
                    "SELECT oi.* FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                    f"WHERE po.import_run_id IN ({ph}) ORDER BY oi.order_id, oi.id", ids):
                n = sira2.get(r["order_id"], 0)
                sira2[r["order_id"]] = n + 1
                kalem[(r["order_id"], n)] = _duz(r)
            out["order_items"] = kalem
            urun_sql.append("SELECT oi.product_id FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                            f"WHERE po.import_run_id IN ({ph})")
        elif self.data_type == "requisitions":
            # Tur 13: talep kalemleri sahip talepte her yüklemede baştan yazılır (sipariş kalemi deseni) → (talep, sıra)
            tk: Dict[Tuple[int, int], Dict] = {}
            for r in conn.execute(
                    "SELECT ri.* FROM requisition_items ri JOIN requisitions r ON r.id = ri.requisition_id "
                    f"WHERE r.import_run_id IN ({ph}) ORDER BY ri.requisition_id, ri.line_no, ri.id", ids):
                tk[(r["requisition_id"], r["line_no"] or 0)] = _duz(r)
            out["requisition_items"] = tk
            urun_sql.append("SELECT ri.product_id FROM requisition_items ri JOIN requisitions r ON r.id = ri.requisition_id "
                            f"WHERE r.import_run_id IN ({ph}) UNION SELECT product_id FROM requisitions "
                            f"WHERE import_run_id IN ({ph})")
        elif self.data_type == "quotes":
            urun_sql.append(f"SELECT product_id FROM {_TABLOLAR[self.data_type][0]} WHERE import_run_id IN ({ph})")
        if urun_sql:
            out["products"] = {}
            for r in conn.execute(f"SELECT id, name, extra FROM products WHERE id IN ({urun_sql[0]})",
                                  ids * urun_sql[0].count(f"({ph})")):   # her sahip listesi için aynı kimlikler
                out["products"][r["id"]] = {"alan:" + k: v for k, v in imp._loads(r["extra"]).items()}
                self._urun_ad[r["id"]] = r["name"]
        return out

    # ─── Ekran için fark ayrıntısı (Mesaj 11b) ──────────────────────────────
    def _sutun_adi(self, idx: Optional[int]) -> Optional[str]:
        if idx is None:
            return None
        ad = self.basliklar[idx] if idx < len(self.basliklar) else None
        return str(ad).strip() if ad is not None and str(ad).strip() else f"Sütun {idx + 1}"

    def _esleme_sutunu(self, tablo: str, alan: str, yeni: bool) -> Optional[str]:
        """Farktaki alanın kaynak başlığı (eşleme önce / sonra)."""
        if alan.startswith("alan:"):
            return self._sutun_adi((self.yeni_sutun if yeni else self.eski_sutun).get((tablo, alan[5:])))
        f = _SUTUN_ALANI.get(alan, alan)
        return self._sutun_adi(imp._to_idx((self.yeni_mapping if yeni else self.eski_mapping).get(f)))

    def _kayit_anahtari(self, tablo: str, anahtar, a: Dict) -> Dict[str, Any]:
        if tablo == "purchase_orders":
            return {"siparis_no": a.get("order_no")}
        if tablo == "order_items":
            po = self.once.get("purchase_orders", {}).get(anahtar[0]) or {}
            return {"siparis_no": po.get("order_no"), "kalem_sira": anahtar[1] + 1}
        if tablo == "quotes":
            return {"talep_no": a.get("internal_req_no"), "rfq_no": a.get("rfq_no"), "sira": anahtar[-1] + 1}
        if tablo == "requisitions":
            return {"talep_no": a.get("req_no")}
        if tablo == "requisition_items":
            r = self.once.get("requisitions", {}).get(anahtar[0]) or {}
            return {"talep_no": r.get("req_no"), "kalem_sira": anahtar[1]}
        if tablo == "ledger_balances":
            return {"cari_kodu": a.get("cari_code")}
        if tablo == "products":
            return {"urun": self._urun_ad.get(anahtar)}
        if tablo == "suppliers":
            return {"tedarikci": self._ted_ad.get(anahtar)}
        return {"kayit": anahtar}

    def basla(self, conn, *, damga: int, data_rows, headers, yeni_plan) -> None:
        self.damga = damga
        self.sahip.add(damga)
        eski_plan = imp._build_extra_plan(conn, self.data_type, self.eski_mapping, headers, data_rows,
                                          self.store_unmapped)
        self.eski_anahtar = {e: {c[0] for c in cols} for e, cols in eski_plan.cols.items()}
        self.yeni_anahtar = {e: {c[0] for c in cols} for e, cols in yeni_plan.cols.items()}
        self.basliklar = list(headers or [])
        self.eski_sutun = {(e, c[0]): c[1] for e, cols in eski_plan.cols.items() for c in cols}
        self.yeni_sutun = {(e, c[0]): c[1] for e, cols in yeni_plan.cols.items() for c in cols}
        if self.data_type == "quotes":
            # dosyanın ESKİ eşlemeyle ürettiği teklif satırları: grup → [((fiyat, para), serbest alanlar)]
            for row in data_rows:
                if not any(c is not None and str(c).strip() != "" for c in row):
                    continue
                ham = self._ham(row)
                if ham[1] and ham[2]:
                    self._teklif_dosya.setdefault(ham, []).append((self._eski_fiyat(row),
                                                                   eski_plan.values(row, "quotes")))
        self.once = self._anlik(conn)

    def _temizlenmedi(self, conn, sonra: Dict[str, Dict]) -> List[Dict[str, Any]]:
        """Eski eşlemede olup yenisinde olmayan alan, temizlenmeyen düzeylerde kaç kayıtta hâlâ duruyor. Bu sayılar
        fark toplamlarına (değişecek/boşalacak/dolacak) GİRMEZ — değer yerinde kalır.
        T11G Y1: zincirdeki önceki yeniden eşleme kayıtlarının kalıcı `temizlenmedi` değerleri de (kayıttaki değer
        hâlâ o yüklemenin yazdığı değerse) yeniden listelenir; tam liste `temizlenmedi_kalici`da (kayıt + değer)."""
        birlesik: Dict[Tuple[str, str], Dict[str, Any]] = {}

        def ekle(t, alan, sutun, degerler):
            if not degerler:
                return
            g = birlesik.setdefault((t, alan), {"kaynak_sutun": sutun, "degerler": {}})
            if g["kaynak_sutun"] is None:
                g["kaynak_sutun"] = sutun
            g["degerler"].update(degerler)

        for t in TEMIZLENMEYEN_TABLOLAR:
            kaldir = sorted(self._kaldirilan(t))
            if not sonra.get(t) or not kaldir:
                continue
            if t == "products":
                urun_ids = list(sonra[t])
                satirlar = conn.execute(f"SELECT id, extra FROM products WHERE id IN ({','.join('?' * len(urun_ids))})",
                                        urun_ids).fetchall()
            else:
                ph, ids = self._sahip_sql()
                satirlar = conn.execute(f"SELECT id, extra FROM {t} WHERE import_run_id IN ({ph})", ids).fetchall()
            extra = {r["id"]: imp._loads(r["extra"]) for r in satirlar}
            for k in kaldir:
                ekle(t, "alan:" + k, self._sutun_adi(self.eski_sutun.get((t, k))),
                     {i: ex[k] for i, ex in extra.items() if ex.get(k) is not None})
        if sonra.get("suppliers"):
            for k, f in TEDARIKCI_ALANLARI.items():
                if (imp._to_idx(self.eski_mapping.get(f)) is not None
                        and imp._to_idx(self.yeni_mapping.get(f)) is None):
                    ekle("suppliers", k, self._sutun_adi(imp._to_idx(self.eski_mapping.get(f))),
                         {i: d[k] for i, d in sonra["suppliers"].items() if d.get(k) is not None})
        ph, ids = self._sahip_sql()
        for r in conn.execute(f"SELECT kalite FROM import_runs WHERE id IN ({ph}) AND dry_run=0 ORDER BY id",
                              ids).fetchall():
            for oge in temizlenmedi_kalici_oku(r["kalite"]):
                ekle(oge["tablo"], oge["alan"], oge.get("kaynak_sutun"),
                     dict(hala_duran(conn, oge["tablo"], oge["alan"], oge["degerler"])))
        out = []
        self.temizlenmedi_kalici = []
        for (t, alan), g in sorted(birlesik.items()):
            ozet = {"tablo": t, "duzey": DUZEY.get(t, t), "alan": alan, "kaynak_sutun": g["kaynak_sutun"],
                    "kayit": len(g["degerler"]), "not": TEMIZLENMEDI_NOTU}
            out.append(ozet)
            self.temizlenmedi_kalici.append(dict(ozet, degerler=sorted([i, v] for i, v in g["degerler"].items())))
        return out

    def bitir(self, conn) -> Dict[str, Any]:
        sonra = self._anlik(conn)
        fark: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for tablo in sorted(set(self.once) | set(sonra)):
            a_t, b_t = self.once.get(tablo, {}), sonra.get(tablo, {})
            for anahtar in _sirali(set(a_t) | set(b_t)):
                a, b = a_t.get(anahtar), b_t.get(anahtar)
                if a is None or b is None:
                    continue                    # kalem / teklif sayısı farkı ayrıca döner
                for alan in sorted(set(a) | set(b)):
                    x, y = a.get(alan), b.get(alan)
                    if x == y:
                        continue
                    tur = "dolacak" if x is None else "bosalacak" if y is None else "degisecek"
                    f = fark.setdefault((tablo, alan), {"degisecek": 0, "bosalacak": 0, "dolacak": 0,
                                                        "ornekler": []})
                    f[tur] += 1
                    if len(f["ornekler"]) < ORNEK_SINIRI:
                        f["ornekler"].append({"anahtar": self._kayit_anahtari(tablo, anahtar, a), "once": x,
                                              "sonra": y})
        once_k, sonra_k = self.once.get("order_items"), sonra.get("order_items")
        once_t, sonra_t = self.once.get("quotes"), sonra.get("quotes")
        once_tk, sonra_tk = self.once.get("requisition_items"), sonra.get("requisition_items")
        kalem = None if once_k is None else {"once": len(once_k), "sonra": len(sonra_k or {})}
        teklif = None if once_t is None else {"once": len(once_t), "sonra": len(sonra_t or {})}
        liste = [{"tablo": t, "duzey": DUZEY.get(t, t), "alan": a, "para": a in PARA_ALANLARI,
                  "once_sutun": self._esleme_sutunu(t, a, False), "sonra_sutun": self._esleme_sutunu(t, a, True),
                  **v} for (t, a), v in sorted(fark.items())]
        toplam = {k: sum(f[k] for f in liste) for k in ("degisecek", "bosalacak", "dolacak")}
        veri_ayni = (not liste and not self.temizlenen
                     and (kalem is None or kalem["once"] == kalem["sonra"])
                     and (teklif is None or teklif["once"] == teklif["sonra"])
                     and (once_tk is None or len(once_tk) == len(sonra_tk or {})))
        # T11G Y2: "değişiklik yok" yalnız eşleme de aynıysa; eşleme değişip veri değişmiyorsa (ör. yalnız yanlış
        # alan kaldırıldı) gerçek uygulama izinli — düzeltilmiş eşleme geçmişe yazılır, veri değeri değişmez
        degisiklik_yok = veri_ayni and self.esleme_ayni
        return {
            "kaynak_run_id": self.kaynak_run_id,
            "sahip_zincir": sorted(i for i in self.sahip if i != self.damga),
            "yazilan_kayit": {t: len(sonra.get(t, {})) for t in _TABLOLAR[self.data_type]},
            "dokunulmayan_satir": self.korunan,
            "dokunulmayan_kayit": len(self.korunan_kayit),
            "dokunulmayan_yuklemeler": sorted(self.dokunulmayan_yukleme),
            "bulunamayan_satir": self.bulunamayan,
            "dokunulmayan_grup": self.dokunulmayan_grup,
            "uyusmayan_grup": self.uyusmayan_grup,
            "uyusmayan_satir": self.uyusmayan_satir,
            "fark": liste,
            "toplam": toplam,
            "degisiklik_yok": degisiklik_yok,
            "yalniz_esleme_duzeltildi": veri_ayni and not self.esleme_ayni,
            "temizlenen": self.temizlenen,
            "temizlenmedi": self._temizlenmedi(conn, sonra),
            "tedarikci_catisma": self.tedarikci_catisma,
            "kalem_sayisi": kalem,
            "teklif_sayisi": teklif,
            "talep_kalem_sayisi": None if once_tk is None else {"once": len(once_tk), "sonra": len(sonra_tk or {})},
        }
