"""Veri yönetimi (Tur 14F; Mesaj 13 A5/A6 + PUAN kararları 2/3/6). KADEME AĞIR — silme geri alınamaz yüzeydir.

Dört işlem: yüklemeyi geri al · sil (firma / veri türü / tarih) · tüm veriyi sıfırla · fabrika ayarları.
Kurallar (tests/test_t14f_veri_yonetimi.py ile kilitli):
- TEK MOTOR: deneme sayımı işlemi gerçekten yürütür ve GERİ SARAR (ROLLBACK); uygula aynı motoru baştan koşup
  COMMIT eder. Sayımla uygulama farklı kod yolundan gelmez; uygula sayımı yeniden hesaplar.
- TEK İŞLEM: BEGIN IMMEDIATE … COMMIT. Yarıda hata (sunucu kapanması dahil) → hiçbir değişiklik kalmaz.
- Silme hedefleri ŞEMADAN TÜRETİLİR (sqlite_master + PRAGMA foreign_key_list + import_run_id sütunu):
    kök    = import_run_id taşıyan tablo (yüklemenin yazdığı iş kaydı)
    çocuk  = köke/çocuğa ON DELETE CASCADE yabancı anahtarıyla bağlı tablo (kalemler)
    ortak  = kök/çocuğun yabancı anahtarla başvurduğu tablo (firma, tedarikçi, ürün) — yalnız YETİM kalanı silinir
    bağımlı= silinen satıra yabancı anahtarla bağlı her satır: CASCADE → silinir, SET NULL → boşalır, diğeri → işlem durur
  Yabancı anahtarı olmayan bağlar (takip listesi, kayıtlı liste kalemi) YUMUSAK_BAG ile bildirilir; hiçbir sınıfa
  düşmeyen yeni tablo detektör testinde KIRMIZI olur (sınıflanmadan sıfırlama/fabrika davranışı tanımsız kalmasın).
- Yabancı anahtar denetimi (PRAGMA foreign_key_check) COMMIT'ten önce: kopuk bağ varsa işlem geri sarılır.
Yedek, denetim kaydı ve onay metni yönlendiricide (routers/settings_.py) — bu modül yalnız veritabanı motorudur.
"""
import json
import os
import sqlite3
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app import database
from app.services import backup
from app.services import tesis as tesis_cekirdek

# ── Anlam sözlükleri (şemadan türetilemeyen tek parça; detektör testi şemayla tutarlılığı denetler) ─────────────

# Kullanıcının seçtiği veri türü → kök tablo. Detektör: değerler kümesi == türetilen kök tablolar.
TURLER: Dict[str, Tuple[str, str]] = {
    "siparis": ("purchase_orders", "Siparişler"),
    "talep":   ("requisitions", "Talepler"),
    "teklif":  ("quotes", "Teklifler"),
    "cari":    ("ledger_balances", "Borç / Alacak"),
}
# Tarih aralığı süzgecinin kök tablodaki ifadesi. Cari (dönem bakiyesi) tarih taşımaz → tarih aralığıyla silinmez.
# Tur 29-B (DENETIM-27 O1): sipariş = DÖNEM tarihi (sanal sütun; sipariş tarihi, yoksa onay tarihi —
# database.DONEM_TARIHI_IFADE) — ekranların yıl süzgeci (filters.po_filter) ile AYNI küme: "2026'yı sil" ekranda 2026'da
# görünen siparişlerin tamamını kapsar (eski COALESCE(onay, talep) 1975 yer tutucu onay tarihli siparişleri dışarıda bırakıyordu).
TARIH_IFADESI = {
    "purchase_orders": "x.donem_tarihi",
    "requisitions": "x.request_date",
    "quotes": "x.quote_date",
}
# Birleştirme (merge) yüklemesinin satırı yerinde güncellemek yerine GRUBU yeniden yazdığı tablolar (importer
# TeklifYenileme): geri almada yüklemenin sildiği eski grup satırları yükleme öncesi yedekten geri gelir.
GRUP_ANAHTARI = {"quotes": ("company_id", "internal_req_no", "rfq_no", "supplier_id", "product_id")}


# ── İlerleme (Tur 15C; m13-veri-akis C) ─────────────────────────────────────────────────────────────────────
# Uygula isteği sürerken ekran GET /api/settings/veri/ilerleme ile okur. Dürüst sınır: silme tablo başına TEK
# DELETE deyimidir — tablo içi ara sayı yoktur; bir tablonun sayısı yalnız o tablonun deyimi bitince artar
# (sahte yüzde yok). Sayılar işlem içindedir: COMMIT'e kadar hiçbiri kalıcı değil; yarıda kesilirse "geri_sarildi".
# İş isteğe bağlıdır (sunucu tarafında ayrı iş kuyruğu yok) → istemci "pencereyi kapatabilirsiniz" YAZMAZ.
# Evreler: hazirlaniyor (sayım yeniden + onay) → yedek → yurutuluyor → kaydediliyor → bitti | geri_sarildi | yapilmadi
_ilerleme_kilit = threading.Lock()
# Tur 15H ş: ilerleme İŞLEM ANAHTARINA göre ayrı tutulur (eşzamanlı iki uygula birbirinin ilerlemesini ezmez). İstek
# kendi iş parçacığında koşar: `ilerleme_baslat` o iş parçacığının anahtarını kaydeder, sonraki evre/tablo çağrıları
# (anahtar almadan) onu günceller. Sözlük sınırlı: en eski bitmiş kayıtlar düşer.
_ILERLEMELER: Dict[Optional[str], Dict[str, Any]] = {}
_ILERLEME_TAVAN = 16
_aktif = threading.local()


def _benim() -> Dict[str, Any]:
    """Bu iş parçacığının ilerleme kaydı (başlatılmadıysa boş sözlük — yazılanlar hiçbir yere gitmez)."""
    return _ILERLEMELER.get(getattr(_aktif, "anahtar", None), {}) if getattr(_aktif, "var", False) else {}


def ilerleme_baslat(anahtar: Optional[str], islem: str) -> None:
    with _ilerleme_kilit:
        _aktif.anahtar, _aktif.var = anahtar, True
        _ILERLEMELER.pop(anahtar, None)
        while len(_ILERLEMELER) >= _ILERLEME_TAVAN:
            bitmis = [k for k, v in _ILERLEMELER.items() if "bitis" in v]
            _ILERLEMELER.pop((bitmis or list(_ILERLEMELER))[0])
        _ILERLEMELER[anahtar] = {"anahtar": anahtar, "islem": islem, "durum": "hazirlaniyor", "tablolar": [],
                                 "geri_donen": [], "baslangic": datetime.now().replace(microsecond=0).isoformat()}


def ilerleme_plan(once: Dict[str, Any]) -> None:
    """Yeniden hesaplanan sayım → tablo sırası ve beklenen satır (ekrandaki "37 / 37"nin paydası)."""
    with _ilerleme_kilit:
        d = _benim()
        if not d:
            return
        d["tablolar"] = [{"tablo": r["tablo"], "etiket": r["etiket"], "beklenen": r["satir"], "islenen": 0,
                          "durum": "bekliyor"} for r in once.get("tablolar", [])]
        d["geri_donen"] = [{"tablo": r["tablo"], "etiket": r["etiket"], "beklenen": r["satir"], "islenen": 0,
                            "durum": "bekliyor"} for r in once.get("geri_donen", [])]


def ilerleme_evre(durum: str) -> None:
    with _ilerleme_kilit:
        d = _benim()
        if d.get("durum", "yok") != "yok":
            d["durum"] = durum
            if durum in ("bitti", "geri_sarildi", "yapilmadi"):
                d["bitis"] = datetime.now().replace(microsecond=0).isoformat()


def ilerleme_hata() -> None:
    """İstek hatayla bitti: yürütme başlamışsa ve COMMIT olmadıysa geri sarıldı; başlamadıysa işlem yapılmadı.
    COMMIT'ten SONRA hata (ör. sonrası temizlik) → `kaydedildi` kalır (veri değişti; yalan söylenmez)."""
    with _ilerleme_kilit:
        d = _benim().get("durum")
        if d in (None, "yok", "kaydedildi", "bitti"):
            return
    ilerleme_evre("geri_sarildi" if d in ("yurutuluyor", "kaydediliyor") else "yapilmadi")


def _ilerleme_tablo(anahtar: str, t: str, durum: str, ek: int = 0) -> None:
    with _ilerleme_kilit:
        for r in _benim().get(anahtar, []):
            if r["tablo"] == t:
                r["islenen"] += ek
                r["durum"] = durum if durum != "tamam" or r["islenen"] >= r["beklenen"] else "kismi"
                return


def ilerleme_oku(anahtar: Optional[str]) -> Dict[str, Any]:
    """Anahtar eşleşmezse (başka pencerenin işi / hiç iş yok) yalnız {"durum": "yok"} döner."""
    with _ilerleme_kilit:
        d = _ILERLEMELER.get(anahtar) if anahtar else None
        if not d or d.get("durum") == "yok":
            return {"durum": "yok"}
        return json.loads(json.dumps(d))


def _liste_turleri() -> Dict[str, str]:
    """Kayıtlı liste türü → tablo (Tur 14B `routers/secim.TUR`). 14B yoksa boş: liste tabloları da yoktur."""
    try:
        from app.routers.secim import TUR   # type: ignore
        return {k: v[0] for k, v in TUR.items()}
    except Exception:
        return {}


# Yabancı anahtarı OLMAYAN bağ: tablo → (bağ sorgusu üreten işlev). Hedef satır silinince bu satırlar da düşer ve sayılır.
def _watchlist_bag() -> List[Tuple[str, str, Tuple]]:
    return [(t, "SELECT w.rowid FROM main.watchlist w WHERE w.entity_type=? AND w.entity_id IN "
                "(SELECT h.id FROM main.\"{t}\" h WHERE h.rowid IN (SELECT r FROM {tt}))", (tur,))
            for tur, t in (("supplier", "suppliers"), ("product", "products"), ("order", "purchase_orders"))]


def _liste_bag() -> List[Tuple[str, str, Tuple]]:
    return [(t, "SELECT k.rowid FROM main.kayitli_liste_kalemleri k JOIN main.kayitli_listeler l ON l.id=k.liste_id "
                "WHERE l.tur=? AND k.kayit_id IN (SELECT h.id FROM main.\"{t}\" h WHERE h.rowid IN (SELECT r FROM {tt}))",
             (tur,))
            for tur, t in _liste_turleri().items()]


def _liste_anahtar_bag() -> List[Tuple[str, str, Tuple]]:
    """Tur 19D (denetim B1): teklif listesi kalemi metin GRUP ANAHTARI taşır (`firma_talepAnahtarı_ürün`,
    routers/quotes.make_key; listeye `_normal` ile saklı anahtar yazımında girer). Yabancı anahtar yok → silinen kayda
    bağlı anahtar burada düşer, yoksa yetim kalır ve firma/ürün kimliği yeniden verilince İLGİSİZ grubu gösterir.
    - quotes: grubun TÜM teklifleri silinecekse (silinmeyen tek teklif kalırsa grup yaşar, anahtar kalır). Yükleme
      geri almada yedekten geri eklenen eski grup satırı silinmeyen teklif sayılır.
    - companies/products: anahtarın firma (ilk parça) / ürün (son parça) kimliği silinen kayıtsa — önceden yetim
      kalmış anahtar da kimlik yeniden kullanılmadan önce temizlenir."""
    return [
        ("quotes", "SELECT a.rowid FROM main.kayitli_liste_anahtarlari a JOIN main.\"{t}\" h "
                   "ON a.anahtar = (h.company_id || '_' || h.internal_req_key || '_' || h.product_id) "
                   "WHERE h.rowid IN (SELECT r FROM {tt}) AND NOT EXISTS (SELECT 1 FROM main.\"{t}\" q "
                   "WHERE q.company_id = h.company_id AND q.internal_req_key = h.internal_req_key "
                   "AND q.product_id = h.product_id AND q.rowid NOT IN (SELECT r FROM {tt}))", ()),
        ("companies", "SELECT a.rowid FROM main.kayitli_liste_anahtarlari a WHERE EXISTS (SELECT 1 FROM main.\"{t}\" h "
                      "WHERE h.rowid IN (SELECT r FROM {tt}) AND substr(a.anahtar, 1, length(h.id) + 1) = h.id || '_')",
         ()),
        ("products", "SELECT a.rowid FROM main.kayitli_liste_anahtarlari a WHERE EXISTS (SELECT 1 FROM main.\"{t}\" h "
                     "WHERE h.rowid IN (SELECT r FROM {tt}) AND substr(a.anahtar, -(length(h.id) + 1)) = '_' || h.id)",
         ()),
    ]


def _ayri_bag() -> List[Tuple[str, str, Tuple]]:
    """14H ş1: "bunlar farklı" kararı (imza 'varlik:id,id,…') silinen tedarikçi/ürün kimliğine bağlıysa o da gider —
    kimlik yeniden kullanılınca eski karar yeni kümeyi kapatmasın."""
    return [(t, "SELECT a.rowid FROM main.ayri_tutulan_kumeler a WHERE a.varlik=? AND EXISTS (SELECT 1 FROM main.\"{t}\" h "
                "WHERE h.rowid IN (SELECT r FROM {tt}) AND (',' || substr(a.imza, instr(a.imza, ':') + 1) || ',') "
                "LIKE ('%,' || h.id || ',%'))", (varlik,))
            for varlik, t in (("tedarikci", "suppliers"), ("urun", "products"))]


def _takma_ad_bag() -> List[Tuple[str, str, Tuple]]:
    """Tur 15B: birleşme takma adı (kalan_id yabancı anahtarsız) silinen tedarikçi/ürüne bağlıysa o da gider — kimlik
    yeniden kullanılınca eski yazım yeni kayda bağlanmasın."""
    return [(t, "SELECT a.rowid FROM main.birlesme_takma_adlari a WHERE a.varlik=? AND a.kalan_id IN "
                "(SELECT h.id FROM main.\"{t}\" h WHERE h.rowid IN (SELECT r FROM {tt}))", (varlik,))
            for varlik, t in (("tedarikci", "suppliers"), ("urun", "products"))]


YUMUSAK_BAG = {"watchlist": _watchlist_bag, "kayitli_liste_kalemleri": _liste_bag,
               "kayitli_liste_anahtarlari": _liste_anahtar_bag,
               "ayri_tutulan_kumeler": _ayri_bag, "birlesme_takma_adlari": _takma_ad_bag}

# Sıfırlamada iş verisiyle birlikte GİDEN ama iş verisine yabancı anahtarla bağlı olmayan tablolar (tasarım
# m13-ayarlar B: "bulgular, kayıtlı listeler"). Liste başlıkları da gider; kalemler CASCADE ile.
SIFIRLAMADA_GIDER = {
    "finding_state": "bulgu durumu", "finding_history": "bulgu geçmişi", "watchlist": "takip listesi",
    "kayitli_listeler": "kayıtlı liste", "kayitli_liste_kalemleri": "liste kalemi",
    "kayitli_liste_anahtarlari": "liste teklif grubu",    # Tur 19B: metin anahtarlı liste kalemi (CASCADE ile gider)
    # Tur 14E: iş verisindeki kayıtlara bağlı (kayıt kimliği/küme imzası) — veri gidince anlamsız kalır
    "degisiklik_kaydi": "veri düzeltme kaydı", "ayri_tutulan_kumeler": "'bunlar farklı' kararı",
    # Tur 15B: birleşme hafızası — kalan kayıt kimliğine bağlı, veri gidince anlamsız kalır
    "birlesme_takma_adlari": "birleşme takma adı",
    # Tur 38 (Raporlar 3/3): gelen kutusu iş verisinden alınmış rapor özeti taşır — veri gidince eski sayıları gösterir
    "gelen_raporlar": "gelen rapor",
    # Tur 63-F (Mesaj 41): kalıcı hariç tutma kuralı ürün/kalem KİMLİĞİNE bağlı — veri gidince anlamsız; kalırsa yeniden
    # yüklemede aynı kimliği alan BAŞKA ürünü sessizce hesaptan çıkarırdı (birlesme_takma_adlari ile aynı gerekçe)
    "hesap_haric_kurallari": "hariç tutma kuralı",
}
# Sıfırlamada KALAN (tasarım: kullanıcılar, ayarlar, kayıtlı eşlemeler, öğrenilen başlıklar) — fabrika ayarlarında gider.
SIFIRLAMADA_KALIR = {
    "users": "kullanıcı", "sessions": "oturum", "settings": "ayar", "import_templates": "kayıtlı eşleme",
    "grup_vkn": "grup VKN listesi",    # Tur 80-A: elle girilen ayar; sıfırlamada kalır, fabrika ayarlarında gider
    "ogrenilen_basliklar": "öğrenilen başlık", "import_runs": "yükleme geçmişi", "saved_views": "kayıtlı görünüm",
    "saved_reports": "kayıtlı rapor", "code_dictionary": "kod sözlüğü", "user_field_rules": "sütun yetkisi",
    "product_categories": "kategori", "audit_log": "denetim kaydı",
    # Tur 32-A: yetki profilleri (firma satırı access_profile_companies aşağıda: firma yetkisi ile aynı kader)
    "access_profiles": "yetki profili", "access_profile_rules": "profil değer kuralı",
    "access_profile_screens": "profil ekranı",
    # Tur 77: profilin tesis izni; tesis ve profille aynı kader (tesisler sıfırlamada kalır, aşağıda)
    "access_profile_tesisler": "profil tesis izni",
    # Tur 38 (Raporlar 3/3): kayıtlı raporun paylaşımı ve zamanlaması — kayıtlı raporla aynı kader
    "rapor_paylasim": "rapor paylaşımı", "rapor_zamanlama": "rapor zamanlaması",
}
# Tur 28-A (karar 2026-10-02, "veriyi komple sil"): firmalar ve firma yetkileri KULLANICI ALANIDIR — sıfırlamada kalır
# (yeniden yüklemede aynı firma kodu aynı firma satırına bağlanır, yetkili kullanıcı firmasını görmeye devam eder).
# Sınıfları değişmez (companies = ortak, user_companies = bağımlı): `sil` yetim firmayı ve yetkisini yine kaldırır,
# fabrika ayarlarında ikisi de gider.
# Tur 77: tesis firmanın parçasıdır (ad_panel kullanıcı verisi): aynı kural. tesisler ve access_profile_tesis_firmalari
# bağımlıdır (company_id CASCADE), yükleme damgası taşımaz; yetim firmayla birlikte gider.
SIFIRLAMADA_KORUNAN_ORTAK = {"companies": "firma", "user_companies": "firma yetkisi",
                             "access_profile_companies": "profil firma yetkisi", "tesisler": "tesis",
                             "access_profile_tesis_firmalari": "profil tesis firma kapsamı"}
# product_categories istisnası (Tur 17F): sıfırlamada yalnız elle adlandırılan kategori (+ üst zinciri) kalır; içe
# aktarmadan türeyen ürünsüz ağaç silinir — `_turemis_kategorileri_isaretle`.
# İşlemden sonra veriden yeniden hesaplanan tablo (reconcile_field_registry) — silme hedefi değil.
TURETILMIS = {"field_registry": "alan kaydı"}
# Fabrika ayarlarında da KALAN: denetim izi (işlemin kendi kaydı dahil silinemez). Kullanıcılardan yalnız ilk
# yönetici ve onun oturumları kalır. Yedek DOSYALARI veritabanında değildir, hiç dokunulmaz (PUAN karar 2).
FABRIKADA_KALIR = ("audit_log",)

ETIKET = {
    "purchase_orders": "sipariş", "order_items": "sipariş kalemi", "requisitions": "talep",
    "requisition_items": "talep kalemi", "quotes": "teklif", "ledger_balances": "cari",
    "companies": "firma", "suppliers": "tedarikçi", "products": "ürün", "user_companies": "firma yetkisi",
    "access_profile_companies": "profil firma yetkisi", "tesisler": "tesis",
    "access_profile_tesis_firmalari": "profil tesis firma kapsamı",
    # Tur 82: firma kapsamlı cari kod eşlemesi — firma/tedarikçiye CASCADE bağlı (bağımlı; yetimle birlikte gider)
    "tedarikci_firma_kodlari": "tedarikçi kod eşlemesi",
    **SIFIRLAMADA_GIDER, **SIFIRLAMADA_KALIR, **TURETILMIS,
}

ONAY_SIFIRLA = "SIFIRLA"
ONAY_SIL = "SIL"
# Yetim temizliği (KPI denetimi 2026-10-04): yeniden yükleme sonrası hiçbir veri satırının başvurmadığı tedarikçi
# (ör. yer tutucu VKN altında toplanmış eski kayıt) içe aktarmada otomatik silinmez; bu işlem onları `yetimleri_sil`
# ile — sil/geri al ile AYNI yetim kuralıyla — kaldırır. Firma (yetki bağı) ve ürün kapsam dışı.
YETIM_TEMIZLIK = ("suppliers",)


class VeriYonetimiHatasi(Exception):
    def __init__(self, durum: int, mesaj: str):
        super().__init__(mesaj)
        self.durum, self.mesaj = durum, mesaj


def _q(ad: str) -> str:
    return '"' + ad.replace('"', '""') + '"'


# ── Şema türetme ─────────────────────────────────────────────────────────────────────────────────────────────


class Sema:
    def __init__(self, conn: sqlite3.Connection):
        self.tablolar = [r[0] for r in conn.execute(
            "SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%' ORDER BY name")]
        self.sutun = {t: [r[1] for r in conn.execute(f"PRAGMA main.table_info({_q(t)})")] for t in self.tablolar}
        pk = {t: [r[1] for r in sorted(conn.execute(f"PRAGMA main.table_info({_q(t)})"), key=lambda r: r[5]) if r[5]]
              for t in self.tablolar}
        # fk[t] = [(hedef, [(kaynak_sütun, hedef_sütun)], on_delete)]
        self.fk: Dict[str, List[Tuple[str, List[Tuple[str, str]], str]]] = {}
        for t in self.tablolar:
            grup: Dict[int, Any] = {}
            for r in conn.execute(f"PRAGMA main.foreign_key_list({_q(t)})"):
                g = grup.setdefault(r[0], [r[2], [], (r[6] or "NO ACTION").upper()])
                g[1].append((r[3], r[4] or (pk.get(r[2]) or ["rowid"])[len(g[1])]))
            self.fk[t] = [tuple(g) for g in grup.values()]
        self.gelen: Dict[str, List[Tuple[str, List[Tuple[str, str]], str]]] = {t: [] for t in self.tablolar}
        for t, fks in self.fk.items():
            for hedef, cift, od in fks:
                if hedef in self.gelen:
                    self.gelen[hedef].append((t, cift, od))
        # Tur 82 (D5a): damga taşıyan eşleme hafızası kök DEĞİL (satır kimliği yok, veri türü değil) — bağımlı kalır;
        # geri almada damgasıyla ayrıca silinir (`_geri_al_isaretle`)
        self.kok = {t for t in self.tablolar if "import_run_id" in self.sutun[t]
                    and t not in database.DAMGALI_ESLEME_TABLOLARI}
        self.cocuk: set = set()
        degisti = True
        while degisti:
            degisti = False
            for t in self.tablolar:
                if t in self.kok or t in self.cocuk:
                    continue
                if any(h in self.kok | self.cocuk and od == "CASCADE" for h, _c, od in self.fk[t]):
                    self.cocuk.add(t)
                    degisti = True
        veri = self.kok | self.cocuk
        self.ortak = {h for t in veri for h, _c, _od in self.fk[t] if h not in veri}
        self.veri = veri | self.ortak

    def sinifi(self, t: str) -> Optional[str]:
        """Detektör: her tablo tam olarak bir sınıfa düşer; None = sınıflanmamış (test kırmızı)."""
        if t in self.kok:
            return "kok"
        if t in self.cocuk:
            return "cocuk"
        if t in self.ortak:
            return "ortak"
        if t in SIFIRLAMADA_GIDER or t in YUMUSAK_BAG:
            return "sifirlamada_gider"
        if t in SIFIRLAMADA_KALIR:
            return "sifirlamada_kalir"
        if t in TURETILMIS:
            return "turetilmis"
        # Yalnız CASCADE ile veri/ortak tablolara bağlı (ör. firma yetkisi): kaderi o satırı izler
        if self.fk.get(t) and all(od in ("CASCADE", "SET NULL") for _h, _c, od in self.fk[t]) \
                and any(h in self.veri for h, _c, _od in self.fk[t]):
            return "bagimli"
        return None


# ── İşaretleme planı (geçici tablolarda satır kimlikleri) ────────────────────────────────────────────────────


class _Plan:
    def __init__(self, conn: sqlite3.Connection, sema: Sema):
        self.conn, self.sema = conn, sema
        self.tt: Dict[str, str] = {}
        self.aday: Dict[str, str] = {}   # ortak tablo → yetim adayları (geçici tablo)
        self.gorulen: Dict[str, str] = {}  # ortak tablo → işlem boyunca aday olmuş TÜM satırlar (Tur 28-A: kalan sebebi)
        self.engel: List[str] = []
        self.silinen: Dict[str, int] = {}
        self.bosalan: Dict[str, int] = {}
        self.listeler: Dict[str, Any] = {"kalem": 0, "adlar": []}
        self.ilerleme = False            # uygula=True iken tablo başına ilerleme yazılır (15C)

    def _gecici(self, sozluk: Dict[str, str], onek: str, t: str) -> str:
        if t not in sozluk:
            ad = f"temp._{onek}_{len(sozluk)}"
            self.conn.execute(f"CREATE TEMP TABLE IF NOT EXISTS _{onek}_{len(sozluk)} (r INTEGER PRIMARY KEY)")
            self.conn.execute(f"DELETE FROM {ad}")
            sozluk[t] = ad
        return sozluk[t]

    def isaretle(self, t: str, sql_rowid: str, params=()) -> int:
        tt = self._gecici(self.tt, "sil", t)
        return self.conn.execute(f"INSERT OR IGNORE INTO {tt} (r) {sql_rowid}", params).rowcount

    def aday_ekle(self, t: str, sql_id: str, params=()):
        """Ortak tablo satırı yetim adayı: silinen/değişen kayıtların başvurduğu kimlik."""
        for tt in (self._gecici(self.aday, "aday", t), self._gecici(self.gorulen, "gor", t)):
            self.conn.execute(f"INSERT OR IGNORE INTO {tt} (r) SELECT h.rowid FROM main.{_q(t)} h WHERE h.id IN ({sql_id})",
                              params)

    def kalan_ortak(self) -> List[Dict[str, Any]]:
        """Tur 28-A: silinen kayıtların başvurduğu ama başka veri hâlâ kullandığı için KALAN ortak kayıtlar (tedarikçi,
        ürün, firma) — sayı + onları tutan veri tabloları. Yetimleri_sil'den SONRA, aynı işlem içinde çağrılır."""
        out: List[Dict[str, Any]] = []
        for o, tg in self.gorulen.items():
            n = self.conn.execute(f"SELECT COUNT(*) FROM main.{_q(o)} WHERE rowid IN (SELECT r FROM {tg})").fetchone()[0]
            if not n:
                continue
            kullanan = []
            for u, cift, _od in self.sema.gelen.get(o, []):
                if u not in self.sema.veri or u in self.sema.ortak:
                    continue
                m = self.conn.execute(
                    f"SELECT COUNT(*) FROM main.{_q(o)} o WHERE o.rowid IN (SELECT r FROM {tg}) AND EXISTS "
                    f"(SELECT 1 FROM main.{_q(u)} u WHERE {self._eslesme('u', 'o', cift)})").fetchone()[0]
                if m:
                    kullanan.append({"tablo": u, "etiket": ETIKET.get(u, u), "satir": m})
            out.append({"tablo": o, "etiket": ETIKET.get(o, o), "satir": n, "kullanan": kullanan,
                        "neden": "başka veride kullanıldığı için kaldı"
                                 + (" (" + ", ".join(f"{k['etiket']} {k['satir']}" for k in kullanan) + ")" if kullanan else "")})
        return sorted(out, key=lambda r: _sira_anahtari(r["tablo"]))

    def sayi(self, t: str) -> int:
        return self.conn.execute(f"SELECT COUNT(*) FROM {self.tt[t]}").fetchone()[0] if t in self.tt else 0

    @staticmethod
    def _eslesme(u_alias: str, h_alias: str, cift) -> str:
        return " AND ".join(f"{u_alias}.{_q(k)} = {h_alias}.{_q(h)}" for k, h in cift)

    def _baglilar_sql(self, u: str, hedef: str, cift) -> str:
        """u tablosunda, işaretli hedef satırlarına başvuran satırların rowid'i."""
        if len(cift) == 1:
            k, h = cift[0]
            return (f"SELECT u.rowid FROM main.{_q(u)} u WHERE u.{_q(k)} IN "
                    f"(SELECT h.{_q(h)} FROM main.{_q(hedef)} h WHERE h.rowid IN (SELECT r FROM {self.tt[hedef]}))")
        return (f"SELECT u.rowid FROM main.{_q(u)} u WHERE EXISTS (SELECT 1 FROM main.{_q(hedef)} h "
                f"WHERE h.rowid IN (SELECT r FROM {self.tt[hedef]}) AND {self._eslesme('u', 'h', cift)})")

    def yay(self):
        """Sabit noktaya kadar: CASCADE bağımlıları + yumuşak bağlar işaretlenir."""
        while True:
            yeni = 0
            for hedef in list(self.tt):
                for u, cift, od in self.sema.gelen.get(hedef, []):
                    if od == "CASCADE":
                        yeni += self.isaretle(u, self._baglilar_sql(u, hedef, cift))
                for u, uret in YUMUSAK_BAG.items():
                    if u not in self.sema.tablolar:
                        continue
                    for t, sql, params in uret():
                        if t == hedef and t in self.sema.tablolar:
                            yeni += self.isaretle(u, sql.format(t=t, tt=self.tt[hedef]), params)
            if not yeni:
                return

    def yetimleri_sil(self):
        """Silmeden SONRA: ortak tablo adaylarından, hiçbir veri satırının artık başvurmadığı kimlikler yetimdir →
        işaretlenir, bağımlıları yayılır ve silinir. Zincir (yetim firma → firma yetkisi) bitene kadar."""
        while True:
            yeni = 0
            for o, att in list(self.aday.items()):
                kosul = [f"NOT EXISTS (SELECT 1 FROM main.{_q(u)} u WHERE {self._eslesme('u', 'o', cift)})"
                         for u, cift, _od in self.sema.gelen.get(o, [])
                         if u in self.sema.veri]   # veri dışı başvuru (firma yetkisi) satırı yaşatmaz; CASCADE ile düşer
                where = " AND ".join(kosul) or "1"
                yeni += self.isaretle(o, f"SELECT o.rowid FROM main.{_q(o)} o WHERE o.rowid IN (SELECT r FROM {att})"
                                         f" AND {where}")
                self.conn.execute(f"DELETE FROM {att}")
            if not yeni:
                return
            self.yay()
            self.adaylari_topla()
            self.tur_bitir(None)

    def adaylari_topla(self, tablolar=None):
        """İşaretli veri satırlarının başvurduğu ortak kayıtlar yetim adayıdır."""
        for t in list(tablolar or self.tt):
            if t not in self.sema.veri:
                continue
            for hedef, cift, _od in self.sema.fk.get(t, []):
                if hedef in self.sema.ortak and len(cift) == 1:
                    k, _h = cift[0]
                    self.aday_ekle(hedef, f"SELECT x.{_q(k)} FROM main.{_q(t)} x "
                                          f"WHERE x.rowid IN (SELECT r FROM {self.tt[t]})")

    def bosalacaklar(self) -> Dict[str, int]:
        """SET NULL bağları (silinmeyen satırda bağ boşalır) ve engelleyen bağlar."""
        out: Dict[str, int] = {}
        for hedef in list(self.tt):
            for u, cift, od in self.sema.gelen.get(hedef, []):
                if od == "CASCADE":
                    continue
                haric = f" AND u.rowid NOT IN (SELECT r FROM {self.tt[u]})" if u in self.tt else ""
                n = self.conn.execute(f"SELECT COUNT(*) FROM ({self._baglilar_sql(u, hedef, cift)}{haric})").fetchone()[0]
                if not n:
                    continue
                if od == "SET NULL":
                    out[f"{u}.{cift[0][0]}"] = n
                else:
                    self.engel.append(f"{ETIKET.get(u, u)} tablosunda silinmeyen {n} satır "
                                      f"{ETIKET.get(hedef, hedef)} kaydına bağlı")
        return out

    def tur_bitir(self, conn_liste) -> None:
        """İşaretli satırları siler (SET NULL bağlarını boşaltarak), sayıları biriktirir ve işaretleri temizler.
        Engelleyen bağ varsa VeriYonetimiHatasi (işlem geri sarılır). Her işaretli satır silinmiş olmalı."""
        for k, n in self.bosalacaklar().items():
            self.bosalan[k] = self.bosalan.get(k, 0) + n
        if self.engel:
            raise VeriYonetimiHatasi(409, "İşlem yapılamaz: " + "; ".join(self.engel))
        le = _liste_etkisi(self.conn, self)
        self.listeler["kalem"] += le["kalem"]
        self.listeler["adlar"] = list(dict.fromkeys(self.listeler["adlar"] + le["adlar"]))
        for hedef in list(self.tt):
            for u, cift, od in self.sema.gelen.get(hedef, []):
                if od == "SET NULL":
                    haric = f" AND rowid NOT IN (SELECT r FROM {self.tt[u]})" if u in self.tt else ""
                    for k, _h in cift:
                        self.conn.execute(f"UPDATE main.{_q(u)} SET {_q(k)}=NULL WHERE rowid IN "
                                          f"(SELECT rowid FROM ({self._baglilar_sql(u, hedef, cift)})){haric}")
        for t, tt in self.tt.items():
            beklenen = self.conn.execute(f"SELECT COUNT(*) FROM {tt}").fetchone()[0]
            if self.ilerleme and beklenen:
                _ilerleme_tablo("tablolar", t, "isleniyor")
            n = self.conn.execute(f"DELETE FROM main.{_q(t)} WHERE rowid IN (SELECT r FROM {tt})").rowcount
            if self.ilerleme and n:
                _ilerleme_tablo("tablolar", t, "tamam", n)
            if n != beklenen:
                raise VeriYonetimiHatasi(500, f"İşlem geri sarıldı: {ETIKET.get(t, t)} silinen {n} ≠ sayılan {beklenen}")
            if n:
                self.silinen[t] = self.silinen.get(t, 0) + n
            self.conn.execute(f"DELETE FROM {tt}")


# ── Bağlantı / işlem ─────────────────────────────────────────────────────────────────────────────────────────


def _baglan() -> sqlite3.Connection:
    """Ham bağlantı (firma görünümü YOK — yalnız yönetici uçlarından çağrılır). Yabancı anahtar KAPALI: bağımlı
    satırları motor kendisi işaretler ve sayar; COMMIT öncesi foreign_key_check bütünlüğü doğrular."""
    conn = sqlite3.connect(database.DB_PATH, uri=True, isolation_level=None, timeout=backup.BUSY_TIMEOUT_MS / 1000)
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout = {backup.BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA foreign_keys = OFF")
    return conn


def ara_adim(adim: str, uygula: bool):
    """Test kancası: işlem ortasında hata enjeksiyonu (tests/test_t14f). Üretimde hiçbir şey yapmaz."""


def _ilk_yonetici(conn) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT id, username FROM users WHERE role='admin' AND is_active=1 ORDER BY id LIMIT 1").fetchone()


_SIRA = ["purchase_orders", "order_items", "requisitions", "requisition_items", "quotes", "ledger_balances",
         "suppliers", "products", "companies"]


def _sira_anahtari(t: str) -> Tuple[int, str]:
    return (_SIRA.index(t) if t in _SIRA else len(_SIRA), t)


def _tablo_listesi(sayilar: Dict[str, int]) -> List[Dict[str, Any]]:
    return [{"tablo": t, "etiket": ETIKET.get(t, t), "satir": n}
            for t, n in sorted(sayilar.items(), key=lambda kv: _sira_anahtari(kv[0])) if n]


def calistir(kapsam: Dict[str, Any], *, uygula: bool, kullanici: Optional[dict] = None,
             yedek_ad: Optional[str] = None) -> Dict[str, Any]:
    """Kapsamı yürütür. uygula=False → aynı işlem yürütülür, sayılır ve GERİ SARILIR (deneme sayımı)."""
    islem = kapsam.get("islem")
    if islem not in ("geri_al", "sil", "sifirla", "fabrika", "yetim"):
        raise VeriYonetimiHatasi(400, "Geçersiz işlem (geri_al | sil | sifirla | fabrika | yetim)")
    conn = _baglan()
    ekli: List[str] = []
    try:
        hazirlik = _geri_al_hazirlik(conn, kapsam) if islem == "geri_al" else None
        if hazirlik:
            for ad, yol in hazirlik["ekle"]:
                conn.execute(f"ATTACH DATABASE ? AS {ad}", (backup._ro_uri(yol),))
                ekli.append(ad)
        conn.execute("BEGIN IMMEDIATE")
        try:
            sema = Sema(conn)
            plan = _Plan(conn, sema)
            plan.ilerleme = uygula
            if uygula:
                ilerleme_evre("yurutuluyor")
            sonuc: Dict[str, Any] = {"islem": islem, "uyarilar": [], "geri_alinamaz": [], "bilgiler": []}
            geri_donen: Dict[str, int] = {}
            if islem == "sil":
                _sil_isaretle(conn, sema, plan, kapsam, sonuc)
            elif islem == "yetim":
                for t in YETIM_TEMIZLIK:
                    if t in sema.ortak:
                        plan.aday_ekle(t, f"SELECT id FROM main.{_q(t)}")
            elif islem == "sifirla":
                for t in sema.tablolar:
                    if t in SIFIRLAMADA_KORUNAN_ORTAK:
                        continue
                    if t in sema.kok or t in sema.ortak or t in SIFIRLAMADA_GIDER:
                        plan.isaretle(t, f"SELECT rowid FROM main.{_q(t)}")
                if "product_categories" in sema.tablolar and "products" in sema.tablolar:
                    _turemis_kategorileri_isaretle(conn, plan)
                # Tur 28-A: 14H ş2 uyarısı ("firma yetkileri de gider") kalktı — firmalar ve yetkiler korunur
                korunan = {t: conn.execute(f"SELECT COUNT(*) FROM main.{_q(t)}").fetchone()[0]
                           for t in SIFIRLAMADA_KORUNAN_ORTAK if t in sema.tablolar}
                if any(korunan.values()):
                    sonuc["bilgiler"] = [f"Firmalar ve firma yetkileri korunur: {korunan.get('companies', 0)} firma, "
                                         f"{korunan.get('access_profile_companies', 0)} profil-firma bağı kalır."]
            elif islem == "fabrika":
                ilk = _ilk_yonetici(conn)
                if ilk is None:
                    raise VeriYonetimiHatasi(409, "Etkin yönetici yok — fabrika ayarları yapılamaz")
                if kullanici is not None and kullanici.get("id") != ilk["id"]:
                    raise VeriYonetimiHatasi(403, f"Fabrika ayarlarını yalnız ilk yönetici ({ilk['username']}) yapabilir")
                for t in sema.tablolar:
                    if t in FABRIKADA_KALIR:
                        continue
                    if t == "users":
                        plan.isaretle(t, "SELECT rowid FROM main.users WHERE id <> ?", (ilk["id"],))
                    elif t == "sessions":
                        plan.isaretle(t, "SELECT rowid FROM main.sessions WHERE user_id <> ?", (ilk["id"],))
                    else:
                        plan.isaretle(t, f"SELECT rowid FROM main.{_q(t)}")
                sonuc["kalan_yonetici"] = ilk["username"]
                # Saklı kaynak dosyalar (data/yuklemeler) müşteri verisidir: fabrika ayarlarında onlar da gider
                # (COMMIT'ten sonra, `sonrasi`). Sayım aynı sayıyı gösterir.
                sonuc["kaynak_dosya"] = len(_kaynak_dosyalari())
            else:
                geri_donen, ikinci_asama = _geri_al_isaretle(conn, sema, plan, kapsam, hazirlik, sonuc)
                if uygula:
                    for t, n in geri_donen.items():
                        if n:
                            _ilerleme_tablo("geri_donen", t, "tamam", n)
            plan.yay()
            if islem in ("sil", "geri_al"):
                plan.adaylari_topla()
            ara_adim("silme_oncesi", uygula)
            plan.tur_bitir(None)
            ara_adim("silme_sonrasi", uygula)
            if islem == "geri_al":
                for t, n in ikinci_asama().items():
                    geri_donen[t] = geri_donen.get(t, 0) + n
                    if uygula and n:
                        _ilerleme_tablo("geri_donen", t, "tamam", n)
            if islem in ("sil", "geri_al", "yetim"):
                plan.yetimleri_sil()
            if islem == "geri_al":
                # Tur 15H #1: yedekten dönen ham numara (anahtar sütunu olmayan eski yedek dahil) saklı anahtarla
                # AYNI işlemde uzlaşır — bayat anahtar bağı sessizce koparırdı
                database.anahtar_tamamla(conn)
            if "tesisler" in sema.tablolar:      # Tur 77: silinen ya da geri dönen sipariş talep/teklif bağını değiştirir
                tesis_cekirdek.bagli_turet(conn)
            alan_kaydi = database.reconcile_field_registry(conn) if "field_registry" in sema.tablolar else 0
            kopuk = conn.execute("PRAGMA main.foreign_key_check").fetchall()
            if kopuk:
                raise VeriYonetimiHatasi(409, f"İşlem geri sarıldı: {len(kopuk)} kopuk bağlantı oluşurdu "
                                              f"(ilk tablo: {ETIKET.get(kopuk[0][0], kopuk[0][0])})")
            silinen = plan.silinen
            # Tur 28-A: sil/geri al sonrası KALAN ortak kayıtlar (sebebiyle); sıfırla/fabrika sonrası dolu kalan tablolar
            # (beklenen yalnız kural-2 kullanıcı verisi). Deneme sayımında da aynı işlem içinde ölçülür.
            sonuc["kalan_ortak"] = plan.kalan_ortak() if islem in ("sil", "geri_al") else []
            if islem in ("sifirla", "fabrika"):
                # Tur 29-B (DENETIM-27 şüphe): işlemin kendi 'veri_sifirlama' kaydı (boş Özet: kim/ne zaman/hangi yedek)
                # kalan tablolar ölçülmeden ÖNCE yazılır → yanıttaki kalan_tablolar fabrika/sıfırla sonrası 'settings 1'
                # satırını da gösterir (eskiden sayımdan sonra yazılıyordu, yanıtta görünmüyordu). Deneme sayımında da
                # yazılır ve ROLLBACK ile geri sarılır — sayım ile uygulama aynı tabloyu söyler.
                conn.execute("INSERT OR REPLACE INTO main.settings(key, value) VALUES('veri_sifirlama', ?)",
                             (json.dumps({"islem": islem, "kim": (kullanici or {}).get("username"),
                                          "zaman": datetime.now().replace(microsecond=0).isoformat(),
                                          "yedek": yedek_ad}, ensure_ascii=False),))
                if islem == "fabrika":
                    # Tur 94-B: `sonrasi` → init_db sürüm damgasını (program_surumu) yeniden yazar; yanıttaki kalan
                    # tablolar uygulama sonrası veritabanıyla aynı sayıyı söylesin diye aynı değer burada da yazılır.
                    conn.execute("INSERT OR REPLACE INTO main.settings(key, value) VALUES(?, ?)",
                                 (database.SURUM_AYARI, database.program_surumu()))
            sonuc["kalan_tablolar"] = _tablo_listesi({
                t: conn.execute(f"SELECT COUNT(*) FROM main.{_q(t)}").fetchone()[0] for t in sema.tablolar
            }) if islem in ("sifirla", "fabrika") else []
            sonuc.update({
                "tablolar": _tablo_listesi(silinen),
                "geri_donen": _tablo_listesi(geri_donen),
                "bosalan": plan.bosalan,
                "listeler": {"kalem": plan.listeler["kalem"], "liste": len(plan.listeler["adlar"]),
                             "adlar": plan.listeler["adlar"][:10]},
                "alan_kaydi_temizlenen": alan_kaydi,
                "toplam": sum(silinen.values()),
                "toplam_geri_donen": sum(geri_donen.values()),
            })
            if uygula:
                ilerleme_evre("kaydediliyor")
                ara_adim("commit_oncesi", uygula)
                conn.execute("COMMIT")
                ilerleme_evre("kaydedildi")
            else:
                conn.execute("ROLLBACK")
            sonuc["uygulandi"] = uygula
            return sonuc
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        for ad in ekli:
            try:
                conn.execute(f"DETACH DATABASE {ad}")
            except sqlite3.Error:
                pass
        conn.close()


def _kaynak_dosyalari() -> List[str]:
    """data/yuklemeler altında uygulamanın sakladığı kaynak dosyalar (yalnız saklama ad biçimi + yarım .part;
    klasöre başka yoldan konmuş dosyaya dokunulmaz — yeniden_esleme.budama ile aynı kural)."""
    from app.services import yeniden_esleme as ye
    d = ye.klasor()
    if not os.path.isdir(d):
        return []
    return [os.path.join(d, ad) for ad in sorted(os.listdir(d))
            if ye._AD_RE.fullmatch(ad) or (ad.endswith(".part") and ye._AD_RE.fullmatch(ad[:-5]))]


def sonrasi(islem: str) -> Dict[str, Any]:
    """COMMIT'ten sonra: önbellek boşalır; fabrika ayarlarında varsayılan şema/ayarlar yeniden kurulur ve saklı
    kaynak dosyalar silinir (yükleme geçmişi gittiği için hiçbir kayıt onları göstermez). Dönen: silinen dosya sayısı."""
    ozet: Dict[str, Any] = {}
    if islem == "fabrika":
        database.init_db()
        silinen = 0
        for yol in _kaynak_dosyalari():
            try:
                os.remove(yol)
                silinen += 1
            except OSError:
                pass
        ozet["kaynak_dosya_silinen"] = silinen
    from app.services.analytics import icgoru as _icgoru
    _icgoru.onbellek_temizle()
    return ozet


# ── Sıfırla: içe aktarmadan türemiş kategoriler (Tur 17F, DENETIM-DEMO-B 6c) ─────────────────────────────────


def _turemis_kategorileri_isaretle(conn, plan: "_Plan") -> None:
    """Kategori ağacı yalnız içe aktarmadan türer (categories.apply); şemada "elle oluşturuldu" ayrımı yoktur —
    kullanıcı yalnız AD verebilir (category_state.renamed). Sıfırlamada ürünler gidince ağaç ürünsüz kalır:
    elle adlandırılmamış kategori silinir; elle adlandırılan ve onu taşıyan üst zincir (parent_id bağı) kalır ki
    yeniden yüklemede aynı anahtar aynı adı bulsun. Silinen kimliklere bakan bayat anahtar ve ürün kimliğine bağlı
    elle atamalar (`manual`) durumdan çıkarılır
    (INTEGER PRIMARY KEY kimliği yeniden kullanılır; bayat anahtar yeni kategoriye bağlanırdı). Aynı işlem içinde:
    deneme sayımında geri sarılır."""
    from app.services import categories as cat
    try:
        st: Optional[dict] = cat.load_state(conn)
    except cat.StateError:      # bozuk durum: elle ad okunamaz → hepsi türemiş sayılır, durum dosyasına yazılmaz
        st = None
    renamed = st["renamed"] if st else []
    ust = {r[0]: r[1] for r in conn.execute("SELECT id, parent_id FROM main.product_categories")}
    kalan: set = set()
    for cid in renamed:
        while isinstance(cid, int) and cid in ust and cid not in kalan:
            kalan.add(cid)
            cid = ust[cid]
    sil = [cid for cid in ust if cid not in kalan]
    for i in range(0, len(sil), 900):
        part = sil[i:i + 900]
        plan.isaretle("product_categories",
                      f"SELECT rowid FROM main.product_categories WHERE id IN ({','.join('?' * len(part))})", part)
    if st is not None and (sil or st["manual"]):
        st["keys"] = {k: v for k, v in st["keys"].items() if v in kalan}
        st["renamed"] = [c for c in st["renamed"] if c in kalan]
        # Elle atama ürün kimliğine bağlıdır; sıfırlamada tüm ürünler gider ve kimlik yeniden kullanılır → eski kilit
        # yeni yüklenen BAŞKA ürüne uygulanırdı. Hepsi temizlenir (Tur 17F Ek).
        st["manual"] = {}
        cat.save_state(conn, st)


# ── Sil: firma / tür / tarih ─────────────────────────────────────────────────────────────────────────────────


def _sil_isaretle(conn, sema: Sema, plan: _Plan, kapsam: Dict[str, Any], sonuc: Dict[str, Any]):
    turler = kapsam.get("turler") or []
    if not turler or any(t not in TURLER for t in turler):
        raise VeriYonetimiHatasi(400, "En az bir veri türü seçin: " + ", ".join(TURLER))
    firmalar = [int(f) for f in (kapsam.get("firmalar") or [])]
    bas, bit = kapsam.get("baslangic") or None, kapsam.get("bitis") or None
    if (bas or bit) and "cari" in turler:
        raise VeriYonetimiHatasi(400, "Borç / Alacak dönem bakiyesidir, tarih aralığıyla silinmez — "
                                      "tarih aralığını kaldırın ya da Borç / Alacak'ı seçimden çıkarın")
    if firmalar:
        var = {r[0] for r in conn.execute(
            f"SELECT id FROM main.companies WHERE id IN ({','.join('?' * len(firmalar))})", firmalar)}
        if var != set(firmalar):
            raise VeriYonetimiHatasi(404, "Seçilen firmalardan biri bulunamadı")
    for tur in turler:
        t = TURLER[tur][0]
        if t not in sema.kok:
            raise VeriYonetimiHatasi(500, f"{t} kök tablo değil (şema değişti)")
        kosul, params = [], []
        if firmalar:
            kosul.append(f"x.company_id IN ({','.join('?' * len(firmalar))})")
            params += firmalar
        if bas or bit:
            ifade = TARIH_IFADESI[t]
            tarihsiz = conn.execute(f"SELECT COUNT(*) FROM main.{_q(t)} x WHERE {ifade} IS NULL"
                                    + (" AND " + kosul[0] if kosul else ""), params).fetchone()[0]
            if tarihsiz:
                sonuc["uyarilar"].append(f"{ETIKET[t]}: tarihi boş {tarihsiz} satır tarih aralığına girmedi, kalır")
            if bas:
                kosul.append(f"{ifade} >= ?")
                params.append(str(bas)[:10])
            if bit:
                kosul.append(f"substr({ifade}, 1, 10) <= ?")
                params.append(str(bit)[:10])
        plan.isaretle(t, f"SELECT x.rowid FROM main.{_q(t)} x" + (" WHERE " + " AND ".join(kosul) if kosul else ""),
                      params)


# ── Yüklemeyi geri al ────────────────────────────────────────────────────────────────────────────────────────


def _yedek_yolu(ad: Optional[str]) -> Optional[str]:
    if not ad:
        return None
    try:
        return backup.resolve_backup(ad)
    except (backup.InvalidNameError, backup.NotFoundError):
        return None


def _geri_al_hazirlik(conn, kapsam: Dict[str, Any]) -> Dict[str, Any]:
    """ATTACH işlem dışında yapılmalı: yükleme öncesi yedek (bk) ve sonraki yüklemenin öncesi (sn) burada bulunur."""
    try:
        rid = int(kapsam.get("run_id"))
    except (TypeError, ValueError):
        raise VeriYonetimiHatasi(400, "Yükleme numarası (run_id) gerekli")
    run = conn.execute("SELECT * FROM import_runs WHERE id=?", (rid,)).fetchone()
    if run is None:
        raise VeriYonetimiHatasi(404, f"#{rid} numaralı yükleme yok")
    if run["dry_run"]:
        raise VeriYonetimiHatasi(400, f"#{rid} bir deneme (kuru) çalıştırmaydı — veri yazmadı, geri alınacak bir şey yok")
    out: Dict[str, Any] = {"run": dict(run), "ekle": [], "bk": None, "sn": None, "sonraki": None}
    bk = _yedek_yolu(run["yedek_ad"])
    if bk:
        out["ekle"].append(("bk", bk))
        out["bk"] = "bk"
    sonraki = conn.execute("SELECT id, yedek_ad, kaynak_ad, data_type FROM import_runs WHERE id > ? AND dry_run=0 "
                           "ORDER BY id LIMIT 1", (rid,)).fetchone()
    if sonraki is not None:
        out["sonraki"] = dict(sonraki)
        sn = _yedek_yolu(sonraki["yedek_ad"])
        if sn:
            out["ekle"].append(("sn", sn))
            out["sn"] = "sn"
    return out


def _ortak_sutunlar(conn, sema_adi: str, t: str, ana: List[str]) -> List[str]:
    var = {r[1] for r in conn.execute(f"PRAGMA {sema_adi}.table_info({_q(t)})")}
    return [c for c in ana if c in var]


def _tablo_var(conn, sema_adi: str, t: str) -> bool:
    return conn.execute(f"SELECT 1 FROM {sema_adi}.sqlite_master WHERE type='table' AND name=?", (t,)).fetchone() is not None


def _geri_al_isaretle(conn, sema: Sema, plan: _Plan, kapsam, hz, sonuc) -> Dict[str, int]:
    """Veri modelinin geri alabildiği (ölçüldü, RAPOR-14F §geri al):
    - import_run_id satırı SON yazan yüklemeyi söyler; ekleme/güncelleme ayrımı ve önceki değer SAKLANMAZ.
    - Ayrım ve önceki değer yalnız YÜKLEME ÖNCESİ YEDEKTEN gelir (import_runs.yedek_ad). Yedek yoksa ya da saklama
      kuralıyla ya da elle (Tur 18A) silindiyse geri alma YAPILMAZ: 'geri alınamaz: N satır (önceki değer saklanmıyor)'.
    - Sonradan değişen satır: sonraki yüklemenin öncesi yedeğinde bu yüklemenin damgasını taşıyıp şimdi başka
      damga taşıyan ya da değeri farklı olan satır. Sonraki yüklemenin yedeği yoksa bu sayı ÖLÇÜLEMEZ (söylenir).
    - 'değiştir' (replace) kipi önceki verinin tamamını siler: satır satır geri alınamaz, yedeğe dönüş önerilir.
    - Ortak kayıtlar (tedarikçi/ürün/firma adı) damga taşımaz: yüklemenin bunlarda yaptığı ad değişikliği geri alınmaz;
      yalnız artık hiçbir kayıtta kullanılmayan (yetim) ortak kayıt kaldırılır."""
    run = hz["run"]
    rid = run["id"]
    sonrakiler = kapsam.get("sonrakiler") or "koru"
    if sonrakiler not in ("koru", "geri_al"):
        raise VeriYonetimiHatasi(400, "sonrakiler: koru | geri_al")
    damgali = {t: conn.execute(f"SELECT COUNT(*) FROM main.{_q(t)} WHERE import_run_id=?", (rid,)).fetchone()[0]
               for t in sorted(sema.kok)}
    n_damgali = sum(damgali.values())
    sonuc["yukleme"] = {"id": rid, "kaynak_ad": run["kaynak_ad"], "data_type": run["data_type"], "ts": run["ts"],
                        "kullanici": run["kullanici"], "mode": run["mode"], "eklenen": run["eklenen"],
                        "guncellenen": run["guncellenen"], "yedek_ad": run["yedek_ad"], "damgali": n_damgali}
    if str(run["data_type"] or "").startswith("zenginlestirme"):
        raise VeriYonetimiHatasi(409, "Zenginleştirme yüklemesi satır damgası bırakmaz — geri alma ölçülemez. "
                                      f"Yükleme öncesi yedeğe dönün: {run['yedek_ad'] or 'yedek yok'}")
    if run["mode"] == "replace":
        raise VeriYonetimiHatasi(409, "Bu yükleme 'değiştir' kipindeydi: önceki verinin tamamını silip yeniden yazdı. "
                                      "Satır satır geri alınamaz; yükleme öncesi yedeğe dönün: "
                                      f"{run['yedek_ad'] or 'yedek yok'}")
    if not hz["bk"]:
        raise VeriYonetimiHatasi(409, f"Geri alınamaz: {n_damgali} satır (önceki değer saklanmıyor — yükleme öncesi "
                                      f"yedek {'yok' if not run['yedek_ad'] else 'silinmiş (saklama kuralıyla ya da elle)'}; eklenen ile "
                                      "güncellenen satır ayırt edilemez)")
    degisen: Dict[str, int] = {}
    if hz["sonraki"] and not hz["sn"]:
        sonuc["geri_alinamaz"].append(
            f"Sonradan değişen satırlar ölçülemedi: sonraki yükleme #{hz['sonraki']['id']} öncesi yedeği yok. "
            "Bu yüklemenin damgasını hâlâ taşıyan satırlar geri alınır.")
    geri_donen: Dict[str, int] = {}
    cocuk_geri: List[Tuple[str, str, str, List[str]]] = []
    for t in sorted(sema.kok):
        if not _tablo_var(conn, "bk", t):
            sonuc["geri_alinamaz"].append(f"{ETIKET.get(t, t)}: yükleme öncesi yedekte tablo yok")
            continue
        cols = _ortak_sutunlar(conn, "bk", t, sema.sutun[t])
        ana_id = f"temp._ga_{t}"
        conn.execute(f"CREATE TEMP TABLE IF NOT EXISTS _ga_{t} (r INTEGER PRIMARY KEY)")
        conn.execute(f"DELETE FROM {ana_id}")
        conn.execute(f"INSERT INTO {ana_id} SELECT id FROM main.{_q(t)} WHERE import_run_id=?", (rid,))
        sayilan: set = set()                 # sonraki yükleme yedeğiyle zaten "sonradan değişen" sayılanlar
        if hz["sn"] and _tablo_var(conn, "sn", t):
            scols = [c for c in _ortak_sutunlar(conn, "sn", t, sema.sutun[t]) if c != "import_run_id"]
            fark = " OR ".join(f"m.{_q(c)} IS NOT s.{_q(c)}" for c in scols) or "0"
            rows = conn.execute(
                f"SELECT s.id, m.id AS mid, m.import_run_id AS damga, ({fark}) AS farkli FROM sn.{_q(t)} s "
                f"LEFT JOIN main.{_q(t)} m ON m.id = s.id WHERE s.import_run_id=?", (rid,)).fetchall()
            for r in rows:
                if r["mid"] is None:
                    anahtar = "silindi"
                elif r["damga"] != rid:
                    anahtar = f"#{r['damga']}" if r["damga"] is not None else "damgasız değişiklik"
                elif r["farkli"]:
                    anahtar = "damgasız değişiklik"
                else:
                    continue
                degisen[anahtar] = degisen.get(anahtar, 0) + 1
                sayilan.add(r["id"])
                if anahtar == "silindi":
                    continue
                if sonrakiler == "koru":
                    conn.execute(f"DELETE FROM {ana_id} WHERE r=?", (r["id"],))
                else:
                    conn.execute(f"INSERT OR IGNORE INTO {ana_id} (r) VALUES (?)", (r["id"],))
        # 14H 5c: bu yüklemenin damgasını taşıyan satırda sonradan ETKİN (geri alınmamış) elle düzeltme/birleştirme
        # kaydı varsa satır sonradan değişmiştir — sessizce silinmez/ezilmez; koru|geri_al sorusuna girer
        if _tablo_var(conn, "main", "degisiklik_kaydi"):
            elle = [r[0] for r in conn.execute(
                f"SELECT m.id FROM main.{_q(t)} m WHERE m.import_run_id=? AND m.id IN (SELECT r FROM {ana_id}) "
                "AND EXISTS (SELECT 1 FROM main.degisiklik_kaydi d WHERE d.tablo=? AND d.kayit_id=m.id "
                "AND d.geri_alindi=0 AND d.tur <> 'geri_al' AND datetime(d.zaman) >= datetime(?, 'utc'))",   # kayıt UTC, yükleme ts yerel saat
                (rid, t, run["ts"])) if r[0] not in sayilan]
            if elle:
                degisen["elle düzeltme"] = degisen.get("elle düzeltme", 0) + len(elle)
                if sonrakiler == "koru":
                    conn.executemany(f"DELETE FROM {ana_id} WHERE r=?", [(i,) for i in elle])
        # eklenen: yükleme öncesinde yoktu → silinir
        plan.isaretle(t, f"SELECT m.rowid FROM main.{_q(t)} m WHERE m.id IN (SELECT r FROM {ana_id}) "
                         f"AND NOT EXISTS (SELECT 1 FROM bk.{_q(t)} b WHERE b.id = m.id)")
        # güncellenen: yükleme öncesi değeri yedekte → o değere döner (başvurduğu ortak kayıt yetim adayı olur)
        gun = f"SELECT m.id FROM main.{_q(t)} m JOIN bk.{_q(t)} b ON b.id = m.id WHERE m.id IN (SELECT r FROM {ana_id})"
        n_gun = conn.execute(f"SELECT COUNT(*) FROM ({gun})").fetchone()[0]
        if n_gun:
            for hedef, cift, _od in sema.fk[t]:
                if hedef in sema.ortak and len(cift) == 1:
                    plan.aday_ekle(hedef, f"SELECT x.{_q(cift[0][0])} FROM main.{_q(t)} x WHERE x.id IN ({gun})")
            atama = ", ".join(f"{_q(c)} = b.{_q(c)}" for c in cols if c != "id")
            liste_ciftleri = _teklif_grup_degisimi(conn, t, cols, gun)
            conn.execute(f"UPDATE main.{_q(t)} AS m SET {atama} FROM bk.{_q(t)} AS b "
                         f"WHERE b.id = m.id AND m.id IN ({gun})")
            geri_donen[t] = n_gun
            n_liste = _teklif_liste_anahtari_geri(conn, plan, liste_ciftleri)
            if n_liste:
                geri_donen["kayitli_liste_anahtarlari"] = geri_donen.get("kayitli_liste_anahtarlari", 0) + n_liste
            # çocuk satırlar (kalemler): yükleme kalemleri yeniden yazdıysa, şimdiki kalemler silinir (1. aşama),
            # yedekteki kalemler silmeden SONRA geri gelir (2. aşama — özgün kimlik ancak o zaman boşalır)
            for c, cift, od in sema.gelen.get(t, []):
                if od != "CASCADE" or len(cift) != 1 or c not in sema.cocuk or not _tablo_var(conn, "bk", c):
                    continue
                k = cift[0][0]
                eb = f"_ga_eb_{c}"
                conn.execute(f"CREATE TEMP TABLE IF NOT EXISTS {eb} (r INTEGER PRIMARY KEY)")
                conn.execute(f"DELETE FROM temp.{eb}")
                # Tur 77: kimlik değil satır karşılaştırılır; sil-yaz tablo sonundaki kimliği yeniden kullanınca kimlik aynı,
                # içerik (tesis dahil) farklı olur, kalem geri gelmezdi.
                kalem_sut = _ortak_sutunlar(conn, "bk", c, sema.sutun[c])
                ks = ", ".join(_q(x) for x in kalem_sut)
                conn.execute(
                    f"INSERT INTO temp.{eb} SELECT p.r FROM {ana_id} p WHERE p.r IN (SELECT b.id FROM bk.{_q(t)} b) AND ("
                    f"EXISTS (SELECT {ks} FROM main.{_q(c)} WHERE {_q(k)}=p.r EXCEPT SELECT {ks} FROM bk.{_q(c)} WHERE {_q(k)}=p.r)"
                    f" OR EXISTS (SELECT {ks} FROM bk.{_q(c)} WHERE {_q(k)}=p.r EXCEPT SELECT {ks} FROM main.{_q(c)} WHERE {_q(k)}=p.r))")
                plan.isaretle(c, f"SELECT rowid FROM main.{_q(c)} WHERE {_q(k)} IN (SELECT r FROM temp.{eb})")
                cocuk_geri.append((c, k, eb, kalem_sut))
        # grubu yeniden yazan tablo: yüklemenin yerini aldığı eski grup satırları geri gelir
        if t in GRUP_ANAHTARI:
            g = GRUP_ANAHTARI[t]
            es = " AND ".join(f"b.{_q(c)} IS m.{_q(c)}" for c in g)
            n = conn.execute(
                f"INSERT INTO main.{_q(t)} ({', '.join(_q(c) for c in cols)}) "
                f"SELECT {', '.join('b.' + _q(c) for c in cols)} FROM bk.{_q(t)} b "
                f"WHERE b.id NOT IN (SELECT id FROM main.{_q(t)}) AND EXISTS (SELECT 1 FROM main.{_q(t)} m "
                f"WHERE m.id IN (SELECT r FROM {ana_id}) AND {es})").rowcount
            if n:
                geri_donen[t] = geri_donen.get(t, 0) + n
    # Tur 82 (D5a): bu yüklemenin yazdığı (firma, cari kod) → tedarikçi eşlemesi silinir — yanlış eşlemeli yükleme
    # geri alınınca eşleme kalıp sonraki satırları yanlış tedarikçiye bağlamasın. Göç satırı (NULL) ve önceki
    # yüklemenin eşlemesi kalır; sonraki yükleme aynı eşlemeyi kullandıysa kod yeniden görülünce öğrenilir.
    for t in database.DAMGALI_ESLEME_TABLOLARI:
        if t in sema.tablolar and "import_run_id" in sema.sutun[t]:
            plan.isaretle(t, f"SELECT rowid FROM main.{_q(t)} WHERE import_run_id=?", (rid,))
    sonuc["sonradan_degisen"] = [{"kaynak": k, "satir": v} for k, v in sorted(degisen.items())]
    sonuc["sonrakiler"] = sonrakiler
    sonuc["geri_alinamaz"].append("Tedarikçi/ürün/firma adında yüklemenin yaptığı değişiklik geri alınmaz "
                                  "(ortak kayıtlar damga taşımaz); yalnız artık kullanılmayanlar kaldırılır.")

    def ikinci_asama() -> Dict[str, int]:
        """Silmeden sonra: yedekteki kalemler geri gelir — özgün kimlikle (liste bağları korunur); kimlik başka
        satırda kullanılıyorsa yeni kimlikle."""
        out: Dict[str, int] = {}
        for c, k, eb, ccols in cocuk_geri:
            cl = ", ".join(_q(x) for x in ccols)
            cl_idsiz = ", ".join(_q(x) for x in ccols if x != "id")
            kaynak = f"FROM bk.{_q(c)} b WHERE b.{_q(k)} IN (SELECT r FROM temp.{eb})"
            conn.execute("CREATE TEMP TABLE IF NOT EXISTS _ga_cakisan (r INTEGER PRIMARY KEY)")
            conn.execute("DELETE FROM temp._ga_cakisan")
            conn.execute(f"INSERT INTO temp._ga_cakisan SELECT b.id {kaynak} AND b.id IN (SELECT id FROM main.{_q(c)})")
            n = conn.execute(f"INSERT INTO main.{_q(c)} ({cl}) SELECT {cl} {kaynak} "
                             f"AND b.id NOT IN (SELECT r FROM temp._ga_cakisan)").rowcount
            n += conn.execute(f"INSERT INTO main.{_q(c)} ({cl_idsiz}) SELECT {cl_idsiz} {kaynak} "
                              f"AND b.id IN (SELECT r FROM temp._ga_cakisan)").rowcount
            if n:
                out[c] = out.get(c, 0) + n
        return out

    return geri_donen, ikinci_asama


_TEKLIF_GRUP_ANAHTAR = "{a}.company_id || '_' || {a}.internal_req_key || '_' || {a}.product_id"   # quotes.make_key


def _teklif_grup_degisimi(conn, t: str, cols: List[str], gun: str) -> List[Tuple[str, str]]:
    """Tur 20-D: geri alınan güncelleme teklif satırının GRUBUNU (firma/talep/ürün) değiştirmişse (yeni, eski) grup
    anahtarı çiftleri — UPDATE'ten ÖNCE okunur. Yedekte saklı talep anahtarı yoksa (eski yedek) boş döner."""
    if t != "quotes" or "internal_req_key" not in cols or not _tablo_var(conn, "main", "kayitli_liste_anahtarlari"):
        return []
    return [(r[0], r[1]) for r in conn.execute(
        f"SELECT DISTINCT {_TEKLIF_GRUP_ANAHTAR.format(a='m')}, {_TEKLIF_GRUP_ANAHTAR.format(a='b')} "
        f"FROM main.quotes m JOIN bk.quotes b ON b.id = m.id WHERE m.id IN ({gun}) "
        f"AND ({_TEKLIF_GRUP_ANAHTAR.format(a='m')}) IS NOT ({_TEKLIF_GRUP_ANAHTAR.format(a='b')})").fetchall()
            if r[0] is not None and r[1] is not None]


def _teklif_liste_anahtari_geri(conn, plan: _Plan, ciftler: List[Tuple[str, str]]) -> int:
    """Tur 20-D: satır eski gruba döndükten SONRA — yeni grubun bu geri almadan sonra yaşayan teklifi kalmadıysa
    listedeki yeni anahtar eski anahtara döner (birleştirme geri almasıyla aynı kural); liste eski anahtarı zaten
    tutuyorsa yeni anahtar düşer (aynı grup iki kez olmaz). Yeni grup yaşıyorsa anahtarına dokunulmaz. Dönen: taşınan."""
    n = 0
    silinecek = plan.tt.get("quotes")
    haric = f" AND q.rowid NOT IN (SELECT r FROM {silinecek})" if silinecek else ""
    for yeni, eski in ciftler:
        if conn.execute(f"SELECT 1 FROM main.quotes q WHERE ({_TEKLIF_GRUP_ANAHTAR.format(a='q')}) = ?{haric} LIMIT 1",
                        (yeni,)).fetchone():
            continue
        for (lid,) in conn.execute("SELECT liste_id FROM main.kayitli_liste_anahtarlari WHERE anahtar=?",
                                   (yeni,)).fetchall():
            if conn.execute("SELECT 1 FROM main.kayitli_liste_anahtarlari WHERE liste_id=? AND anahtar=?",
                            (lid, eski)).fetchone():
                conn.execute("DELETE FROM main.kayitli_liste_anahtarlari WHERE liste_id=? AND anahtar=?", (lid, yeni))
            else:
                n += conn.execute("UPDATE main.kayitli_liste_anahtarlari SET anahtar=? WHERE liste_id=? AND anahtar=?",
                                  (eski, lid, yeni)).rowcount
    return n


def _liste_etkisi(conn, plan: _Plan) -> Dict[str, Any]:
    """Kayıtlı listelerden düşen kalemler ve etkilenen listeler (liste başlığı kalır — sıfırlama hariç). Tamsayı kalem
    (`kayitli_liste_kalemleri`) ve teklif grubu anahtarı (`kayitli_liste_anahtarlari`, Tur 19D) birlikte sayılır."""
    parca = [f"SELECT k.liste_id FROM main.{t} k WHERE k.rowid IN (SELECT r FROM {plan.tt[t]})"
             for t in ("kayitli_liste_kalemleri", "kayitli_liste_anahtarlari") if t in plan.tt]
    if not parca:
        return {"kalem": 0, "liste": 0, "adlar": []}
    rows = conn.execute(f"SELECT l.ad, COUNT(*) AS n FROM ({' UNION ALL '.join(parca)}) k JOIN main.kayitli_listeler l "
                        f"ON l.id=k.liste_id GROUP BY l.id ORDER BY n DESC").fetchall()
    return {"kalem": sum(r["n"] for r in rows), "liste": len(rows), "adlar": [r["ad"] for r in rows[:10]]}


# Tur 80 (denetim): `import_runs` geri alma ve yedekten dönüşte silinmez (PRESERVED); kayıt tek başına "bu veri DB'de" demez.
# Geri alınan yükleme denetim kaydından okunur (Tur 53 R5, şemasız). Yedekten dönüş, sıfırlama ve firma/yıl silmeden önceki kayıtların verisi DB'de
# olmayabilir: hangisinin kaldığı bilinemez, geçerli sayılmaz. audit_log.ts UTC, import_runs.ts yerel saat: karşılaştırma yerel.
GERI_AL_EYLEMI = "veri_geri_al"
GECMISI_KESEN_EYLEMLER = ("geri_donus", "veri_sifirla", "veri_fabrika", "veri_sil")


def geri_alinan_yuklemeler(conn) -> set:
    # Fabrika ayarı `import_runs` kimliğini baştan başlatır: geçmişi kesen olaydan önceki geri alma kaydı aynı kimlikli yeni yüklemeye yapışmaz.
    yer = ",".join("?" * len(GECMISI_KESEN_EYLEMLER))
    rows = conn.execute(
        "SELECT DISTINCT CAST(json_extract(detail, '$.kapsam.run_id') AS INTEGER) AS rid FROM audit_log "
        "WHERE action = ? AND ok = 1 AND json_valid(detail) "
        f"AND id > COALESCE((SELECT MAX(id) FROM audit_log WHERE action IN ({yer}) AND ok = 1), 0)",
        (GERI_AL_EYLEMI, *GECMISI_KESEN_EYLEMLER)).fetchall()
    return {r[0] for r in rows if r[0] is not None}


def yukleme_gecerliligi(conn) -> Tuple[set, Optional[str]]:
    """(geri alınan yükleme kimlikleri, son yedekten dönüş/sıfırlama zamanı). Bir üretimde bir kez okunur."""
    yer = ",".join("?" * len(GECMISI_KESEN_EYLEMLER))
    r = conn.execute(f"SELECT MAX(datetime(ts, 'localtime')) FROM audit_log WHERE ok = 1 AND action IN ({yer})",
                     GECMISI_KESEN_EYLEMLER).fetchone()
    return geri_alinan_yuklemeler(conn), r[0] if r else None


def yukleme_canli_mi(run_id: int, ts: Optional[str], gecerlilik: Tuple[set, Optional[str]]) -> bool:
    """Yükleme geri alınmadı ve son dönüş/sıfırlamadan SONRA yapıldı. Aynı saniye geçerli sayılmaz (güvenli taraf)."""
    geri_alinan, sinir = gecerlilik
    return run_id not in geri_alinan and (sinir is None or str(ts or "") > sinir)
