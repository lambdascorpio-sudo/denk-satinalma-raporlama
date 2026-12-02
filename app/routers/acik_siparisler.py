"""Tur 47-F — Açık siparişler ekranı (Mesaj 36): dört kuyruk sayacı + sayfalı liste + Excel.

Hesap `app/services/analytics/acik_siparis.py`'de (tek tanımlar metriklerden). Kapsam: yıl + firma + firma yetkisi +
alan süzgeci `?f=` (Benim verilerim dahil) — `po_filter`; seçim (`?secim=`) de po_filter'dan geçer (main: _auth_secim).
Takip notu ve tedarikçiyle iletişim YOK (karar 2026-10-09).
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.auth import get_current_user
from app.database import get_db, satinalmaci_ayikla, satinalmaci_gizli
from app.routers.export import EkranTablosu, aciklamalar_sayfasi, ekran_tablosu_xlsx, satir_anahtari
from app.services.tesis import boyut_acik
from app.services.analytics import acik_siparis as A
from app.services.analytics import metrikler as M
from app.services import tablo_filtre as TF
from app.services.arama import AZAMI_UZUNLUK as ARAMA_AZAMI

router = APIRouter()

KUYRUK_ADI = {"gelecek": "Gelmesi gereken", "gecikmis": "Gecikmiş açık", "fatura": "Fatura sapmaları",
              "baglanti": "Yanlış bağlanma şüphesi"}
ALT_ADI = {"fiyat": "Fiyat farkı", "miktar": "Miktar farkı", "faturasiz": "Faturasız teslim",
           "fiyatsiz": "Fiyatsız faturalı"}


def gelecek_alt_adi(alt: str, gun) -> str:
    """Tur 48-U: kuyruk 1 alt sekmesinin adı — Yaklaşan'da gün sayısı (Ayarlar: termin_yaklasan_gun) adın içinde."""
    return {"yaklasan": f"Yaklaşan ({gun} gün)", "tumu": "Tümü", "termin_yok": "Termin yok"}[A.gelecek_alt(alt)]


def _kuyruk(k: str) -> str:
    if k not in A.KUYRUKLAR:
        raise HTTPException(400, "kuyruk: " + ", ".join(A.KUYRUKLAR))
    return k


TF_ACIKLAMA = ("Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir; farklı sütun VE) — kalem kataloğu: "
               "GET /api/tablolar/kalemler/sutunlar; `kuyruk_` önekli anahtarlar kuyruğun hesap sütunları (Kalan, "
               "Kalan/Fark TL, Termine/Gecikme, Kural, Kanıt — acik_siparis.kuyruk_sutunlari). Liste, toplamlar, gruplar ve "
               "Excel'e uygulanır; kuyruk sayaçlarına değil")


def _tf_kalemleri(conn, tf, year, company_id, kuyruk="gelecek", alt=None):
    """Tur 47-M: tablo filtresi (Mesaj 30 sunucu kalıbı) → geçen kalem kimlikleri; filtre yoksa None. Hatalı → 400.
    Tur 48-D: `kuyruk_` önekli tf'ler kalem kataloğuna gitmez — kuyruğun whitelist'inden Kosul'a çözülür (bu kuyrukta
    olmayan anahtar 400). Dönüş: (kalem kimlikleri, kalem koşulları, kuyruk koşulları)."""
    tf = tf if isinstance(tf, (list, tuple)) else None
    try:
        kalem_ham, kuyruk_ham = A.tf_ayir(tf)
        kuyruk_kos = A.kuyruk_kosullari(kuyruk, alt, kuyruk_ham)
    except ValueError as e:
        raise HTTPException(400, f"Tablo filtresi geçersiz: {e}")
    kat, kosullar = TF.istek_kosullari(conn, "kalemler", kalem_ham, company_id)
    return A.tf_kalemleri(conn, year, company_id, kosullar), kosullar, kuyruk_kos


def _arama_kalemleri(conn, year, company_id, search, ids):
    """Tur 64-A: liste araması (Siparişler kalem görünümüyle AYNI kural — sipariş/talep/teklif no, tedarikçi, ürün ve
    kalemin görünen sütunları; tutar/tarih Türkçe yazımla) → kalem kimlikleri; tablo filtresinin kimlikleriyle VE.
    Arama yoksa `ids` aynen döner."""
    if not (search or "").strip():
        return ids
    from app.routers.orders import kalem_sorgusu
    sql, p = kalem_sorgusu(conn, year, company_id, search=search, item_ids=ids)
    return [r[0] for r in conn.execute(sql + " SELECT item_id FROM k", p)]


@router.get("/")
def acik_siparisler_ozeti(year: Optional[int] = None, company_id: Optional[int] = None):
    """Dört kuyruk sayacı (aynı zamanda sekme) + tek "açık" tanımı satırı (açık / hiç gelmedi / eksik · onay yok)."""
    conn = get_db()
    try:
        return A.ozet(conn, year, company_id)
    finally:
        conn.close()


@router.get("/kirilim")
def acik_siparisler_kirilimi(
    kirilim: str = Query(A.VARSAYILAN_KIRILIM, description="firma · tesis (kapı açıkken) · tedarikci · satinalmaci"),
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    user: dict = Depends(get_current_user),
):
    """Tur 48-R: kuyruk sayaçları kırılım başına (hazır rapor "Açık siparişler"). Satınalmacı kırılımı kişi bazlı veridir:
    profilde `ekip.kisi` yoksa 403 (Ekip ekranının kişi kuralı)."""
    from app.auth import etkin_yetki
    from app.routers.ekip import KISI_IZNI_YOK
    if kirilim not in A.KIRILIMLAR:
        raise HTTPException(400, "kirilim: " + ", ".join(A.KIRILIMLAR))
    if kirilim == "satinalmaci" and "ekip.kisi" not in etkin_yetki(user).acik:
        raise HTTPException(403, KISI_IZNI_YOK)
    if kirilim == "satinalmaci" and satinalmaci_gizli():     # Tur 53-P5: ad anahtarı kapalı → kırılım yok (403)
        raise HTTPException(403, "Satınalmacı adı profilinize açık değil")
    conn = get_db()
    try:
        if kirilim == "tesis" and not boyut_acik(conn):     # kapı kapalı: tesis kırılımı sunulmaz
            raise HTTPException(400, "kirilim: tesis boyutu kapalı")
        return A.kirilim(conn, year, company_id, kirilim)
    finally:
        conn.close()


@router.get("/liste")
def acik_siparisler_listesi(
    kuyruk: str = Query("gelecek", description="gelecek · gecikmis · fatura · baglanti"),
    alt: Optional[str] = Query(None, description=("fatura alt sekmesi: fiyat · miktar · faturasiz · fiyatsiz · gelmesi "
                                                   "gereken alt sekmesi: yaklasan (varsayılan) · tumu · termin_yok")),
    kural: Optional[str] = Query(None, description="bağlanma kuralı a–f (boş = tümü)"),
    grupla: bool = False,
    supplier_id: Optional[int] = None,
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    limit: int = Query(A.SAYFA_ILK, ge=1, le=A.SAYFA_EN_COK),
    offset: int = Query(0, ge=0),
    tf: Optional[List[str]] = Query(None, description=TF_ACIKLAMA),
    deger_sutun: Optional[str] = Query(None, max_length=80, description=(
        "Tur 48-D: kuyruk sütununun (`kuyruk_` önekli) değer listesi — yanıta `degerler` eklenir (tablo filtresi "
        "penceresi; diğer tf'lerin süzdüğü TÜM kümeden). Kalem kataloğu sütunu için /api/tablolar/kalemler/degerler")),
    deger_ara: Optional[str] = Query(None, max_length=200),
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI, description="Tur 64-A: liste araması (görünen sütunlar)"),
):
    """Kuyruk listesi (sayfalı). Toplamlar (`toplam`, `tutar_try`, `gruplar`, `plan`) listenin TAMAMINDAN (tablo
    filtresi dahil); `tablo_ozet` = filtreli / filtresiz satır sayısı."""
    kuyruk = _kuyruk(kuyruk)
    conn = get_db()
    try:
        ids, _, kk = _tf_kalemleri(conn, tf, year, company_id, kuyruk, alt)
        ids = _arama_kalemleri(conn, year, company_id, search, ids)
        out = A.liste(conn, year, company_id, kuyruk, alt, kural, grupla, supplier_id, limit, offset, item_ids=ids,
                      kuyruk_tf=kk)
        A.ham_ekle(conn, year, company_id, out.get("satirlar") or [])     # Tur 48-J: Sütunlar menüsünün kalem alanları
        if deger_sutun is not None:
            try:
                out["degerler"] = A.kuyruk_degerleri(conn, year, company_id, kuyruk, alt, kural, supplier_id, deger_sutun,
                                                     deger_ara, item_ids=ids, kuyruk_tf=kk)
            except ValueError as e:
                raise HTTPException(400, f"Tablo filtresi geçersiz: {e}")
        return satinalmaci_ayikla(out)        # Tur 53-P5: ad anahtarı kapalı → satır/ham `buyer` hiç yok
    finally:
        conn.close()


# ── Tur 48-E: sayfanın KENDİ kalem kataloğu / değer listesi ────────────────────────────────────────────────────────────
# /api/tablolar/kalemler/* Siparişler ekranına bağlıdır (yalnız Açık siparişler açık profilde 404/403 → filtre katmanı
# çizilmezdi). Bu uçlar aynı ortak kataloğu (TF.katalog) ve aynı kalem gövdesini (orders.kalem_sorgusu) kullanır ama satır
# kümesi YALNIZ kuyruğun kalemleridir (acik_siparis.kuyruk_kalem_kimlikleri) — Siparişler'in kalem kümesi sızmaz.
# Firma yetkisi / alan süzgeci (Benim verilerim, kişi izni) router bağımlılıklarından aynen geçer (main._auth_secim).

def _kuyruk_kalem_cte(conn, year, company_id, ids, kosullar=(), haric=None, ek=None):
    from app.routers.orders import kalem_ek_anahtarlari, kalem_sorgusu
    return kalem_sorgusu(conn, year, company_id, item_ids=ids, tf=kosullar, tf_haric=haric,
                         ek=ek or kalem_ek_anahtarlari(kosullar, haric))


@router.get("/tablo/sutunlar")
def acik_tablo_katalogu(
    kuyruk: str = Query("gelecek", description="gelecek · gecikmis · fatura · baglanti"),
    alt: Optional[str] = None,
    kural: Optional[str] = None,
    year: Optional[int] = None,
    company_id: Optional[int] = None,
):
    """Kalem kataloğu (GET /api/tablolar/kalemler/sutunlar ile AYNI biçim); `veri_yok` yalnız bu kuyruğun kalemlerinden."""
    kuyruk = _kuyruk(kuyruk)
    alt, kural = A.kuyruk_alt_kural(kuyruk, alt, kural)     # Tur 60-D2: anahtara ham sorgu değeri girmez (sonuç aynı)
    conn = get_db()
    try:
        kat = TF.katalog(conn, "kalemler")
        sutunlar = [s for s in kat if s.kaynakta]

        def bos_sutunlar() -> tuple:
            ids = A.kuyruk_kalem_kimlikleri(conn, year, company_id, kuyruk, alt, kural)
            cte, p = _kuyruk_kalem_cte(conn, year, company_id, ids, ek="hepsi")
            parca = ", ".join(f"COUNT(NULLIF(TRIM(CAST(t.{TF._q(s.anahtar)} AS TEXT)), ''))" for s in sutunlar)
            r = conn.execute(f"{cte} SELECT {parca} FROM k t", p).fetchone()
            return tuple(s.anahtar for s, n in zip(sutunlar, r) if not n)

        # Tur 60-D: 'veri yok' sütunları (tüm katalog sütunlarında COUNT, ~0,2 sn) kuyruk kimlik kümesiyle aynı anahtarla
        # önbellekte (veri sürümü / yetki / kapsam değişince yeniden) — her filtre penceresi açılışında yeniden sayılmaz
        vy = list(A.kuyruk_onbellekli(conn, year, company_id, "acik_katalog_bos",
                                      (kuyruk, alt, kural, tuple(s.anahtar for s in sutunlar)), bos_sutunlar)
                  ) if sutunlar else []
    finally:
        conn.close()
    out = TF.katalog_json("kalemler", kat, vy)
    out["kural"] = {"para": TF.KURAL_PARA, "tarih": TF.KURAL_TARIH, "metin": TF.KURAL_METIN}
    return out


@router.get("/tablo/degerler")
def acik_tablo_degerleri(
    sutun: str = Query(..., max_length=80),
    ara: Optional[str] = Query(None, max_length=200),
    kuyruk: str = Query("gelecek", description="gelecek · gecikmis · fatura · baglanti"),
    alt: Optional[str] = None,
    kural: Optional[str] = None,
    tf: Optional[List[str]] = Query(None, description=TF_ACIKLAMA),
    year: Optional[int] = None,
    company_id: Optional[int] = None,
):
    """Kalem kataloğu sütununun değer listesi (GET /api/tablolar/kalemler/degerler biçimi) — YALNIZ bu kuyruğun
    kalemlerinden; diğer tf'ler (kalem + `kuyruk_`) uygulanmış, kendi sütunu hariç. Kuyruk sütunu → 400 (liste ucu
    `deger_sutun`)."""
    kuyruk = _kuyruk(kuyruk)
    tf = tf if isinstance(tf, (list, tuple)) else None
    conn = get_db()
    try:
        try:
            kalem_ham, kuyruk_ham = A.tf_ayir(tf)
            kk = A.kuyruk_kosullari(kuyruk, alt, kuyruk_ham)
        except ValueError as e:
            raise HTTPException(400, f"Tablo filtresi geçersiz: {e}")
        kat, kosullar = TF.istek_kosullari(conn, "kalemler", kalem_ham, company_id, sutunlar=sutun)
        s = kat.get(sutun)
        if s is None or not s.filtrelenir:
            raise HTTPException(400, "Sütun bilinmiyor ya da filtrelenmez")
        ids = A.kuyruk_kalem_kimlikleri(conn, year, company_id, kuyruk, alt, kural, kk)
        cte, p = _kuyruk_kalem_cte(conn, year, company_id, ids, kosullar, sutun)
        ky = f"t.{TF._q(s.kur_yok)}" if s.kur_yok else "NULL"
        ciftler = [(r[0], r[1]) for r in conn.execute(f"{cte} SELECT t.{TF._q(s.anahtar)}, {ky} FROM k t", p)]
    finally:
        conn.close()
    out = TF.deger_listesi(s, ciftler, ara)
    out["sutun"] = sutun
    return out


def _tarih(v):
    return (v or "")[:10] or None


def _fno(r):
    return A.fatura_nolari(r.get("invoice_no"))


# Excel sütunu: (başlık, tür, genişlik, değer, ekran sütununun tablo filtresi anahtarı, bağlam mı). Görünür sütun listesi
# (`sutunlar=`) verilince anahtarlı sütun yalnız görünürse yazılır; bağlam sütunu (kod / VKN / birim / PB / tip) her zaman
# yazılır ve aynı anahtarın ek sütun olarak tekrar yazılmasını önler. Anahtarsız sütun hep yazılır.
def _s(ad, tur, gen, fn, anahtar=None, baglam=False):
    return (ad, tur, gen, fn, anahtar, baglam)


def _sutunlar(kuyruk: str, alt: Optional[str]):
    """Tur 53-P5: ad anahtarı kapalıysa Satınalmacı sütunu Excel'de HİÇ yok."""
    s = _sutunlar_tum(kuyruk, alt)
    return [x for x in s if x[4] != "buyer"] if satinalmaci_gizli() else s


def _sutunlar_tum(kuyruk: str, alt: Optional[str]):
    ortak = [_s("Sipariş No", "text", 16, lambda r: r.get("order_no"), "order_no"),
             _s("Tedarikçi Kodu", "text", 12, lambda r: r.get("supplier_code"), "supplier_code", True),
             _s("Tedarikçi", "text", 36, lambda r: r.get("supplier_name"), "supplier_name")]
    alici = _s("Satınalmacı", "text", 14, lambda r: r.get("buyer"), "buyer")
    if kuyruk in ("gelecek", "gecikmis"):
        s = ortak + [_s("Tedarikçi VKN", "text", 14, lambda r: r.get("supplier_vkn"), "supplier_vkn", True),
                     _s("Ürün", "text", 36, lambda r: r.get("product_name"), "product_name"),
                     _s("Sipariş Miktarı", "num", 12, lambda r: r.get("quantity"), "quantity"),
                     _s("Gelen", "num", 12, lambda r: r.get("received_qty"), "received_qty"),
                     _s("Kalan", "num", 12, lambda r: r.get("kalan"), "kuyruk_kalan"),
                     _s("Birim", "text", 8, lambda r: r.get("unit"), "unit", True),
                     _s("Kalan TL", "money", 16, lambda r: r.get("tutar_try"), "kuyruk_tutar"),
                     _s("Termin", "date", 12, lambda r: _tarih(r.get("promised_date")), "promised_date")]
        if kuyruk == "gecikmis":
            s += [_s("Gecikme (gün)", "int", 12, lambda r: r.get("gecikme_gun"), "kuyruk_gecikme"),
                  _s("Son Stok Girişi", "date", 12, lambda r: _tarih(r.get("stock_entry_date")), "stock_entry_date")]
        else:
            s += [_s("Termine (gün)", "int", 12, lambda r: -r["gecikme_gun"] if r.get("gecikme_gun") is not None else None,
                     "kuyruk_termine")]
        return s + [alici]
    # Tur 48-J (karar: "fatura numarasına göre muhasebeye soracağım"): fatura kuyruğunda ve bağlanmada Sipariş Tarihi +
    # Fatura No (çok faturalı kalemde hepsi, virgülle) varsayılan sütun
    starih = _s("Sipariş Tarihi", "date", 12, lambda r: _tarih(r.get("order_date")), "order_date")
    fno = _s("Fatura No", "text", 18, _fno, "invoice_no")
    if kuyruk == "fatura":
        s = ortak + [_s("Ürün", "text", 36, lambda r: r.get("product_name"), "product_name"),
                     _s("Sipariş fiyatı", "num", 14, lambda r: r.get("unit_price"), "unit_price"),
                     _s("Fatura fiyatı", "num", 14, lambda r: r.get("invoice_unit_price"), "invoice_unit_price"),
                     _s("Para Birimi", "text", 8, lambda r: r.get("pb"), "currency", True),
                     _s("Sipariş Miktarı", "num", 12, lambda r: r.get("quantity"), "quantity"),
                     _s("Gelen", "num", 12, lambda r: r.get("received_qty"), "received_qty"),
                     starih,
                     _s("Fatura Tarihi", "date", 12, lambda r: _tarih(r.get("invoice_date")), "invoice_date"),
                     fno,
                     _s("Tutar TL" if alt in ("faturasiz", "fiyatsiz") else "Fark TL", "money", 16,
                        lambda r: r.get("tutar_try"), "kuyruk_tutar"),
                     # Tur 48-L: KDV (Dahil (%20 düşüldü) / Hariç) — ekranda fatura kuyruğunda varsayılan görünür, aynı
                     # yerde (Fark TL'den sonra). Fatura PB varsayılan gizli → yalnız seçilince (seçim sırasıyla) eklenir.
                     _s("KDV", "text", 18, A.kdv_metni, "kuyruk_kdv")]
        return s + [alici]
    return [_s("Kural", "text", 20, lambda r: r.get("kural_adi"), "kuyruk_kural"),
            _s("Sipariş No", "text", 16, lambda r: r.get("order_no")),
            _s("Evrak Tipi", "text", 10, lambda r: r.get("order_type"), "order_type", True),
            _s("Tedarikçi", "text", 36, lambda r: r.get("supplier_name")),
            _s("Karşı kayıt", "text", 30, lambda r: ((r.get("kanit") or {}).get("sag") or {}).get("order_no"),
               "kuyruk_kanit"),
            _s("Neden", "text", 60, lambda r: r.get("neden"), "kuyruk_kanit"),
            starih, fno,
            _s("Tutar TL", "money", 16, lambda r: r.get("tutar_try"), "kuyruk_tutar"),
            alici]


def _ham_degeri(s, r):
    h = r.get("ham") or {}
    if s.anahtar == "invoice_no":
        return A.fatura_nolari(h.get("invoice_no"))
    return TF.excel_degeri(s, h)


# Tur 63-G: başlığı ≤ 15'e kısaltılan sabit sütunların tam adı + kuralı ("Açıklamalar" sayfası; diğer Excel'ler gibi)
SABIT_ACIKLAMA = {
    "Sipariş fiyatı": ("Sipariş birim fiyatı", "sipariş satırının birim fiyatı, sipariş para biriminde"),
    "Fatura fiyatı": ("Fatura birim fiyatı", "faturadaki birim fiyat, fatura para biriminde"),
    "Karşı kayıt": ("Aday / karşı kayıt", "çakışan karşı kaydın (aday kalem ya da fatura) numarası"),
}


def excel_sutunlari(conn, kuyruk: str, alt: Optional[str], sutunlar: Optional[str]) -> list:
    return excel_sutunlari_ve_aciklama(conn, kuyruk, alt, sutunlar)[0]


def excel_sutunlari_ve_aciklama(conn, kuyruk: str, alt: Optional[str], sutunlar: Optional[str]):
    """Tur 63-G: (sütunlar, Açıklamalar satırları) — açıklama: kuyruk hesap sütununun kuralı, kısaltılan sabit başlığın
    tam adı, seçilen katalog sütununun tam adı + kuralı. Sütun listesi `excel_sutunlari` ile birebir.

    Tur 48-J: Excel sütunları = ekranın görünür sütunları. `sutunlar` yoksa kuyruğun varsayılan sütunları (eski
    davranış). Varsa: anahtarlı varsayılan sütun yalnız görünürse; ardından görünür ama varsayılanda olmayan kalem kataloğu
    sütunları (değer satırın `ham`ından — ekrandaki hücreyle aynı) ve kuyruk hesap sütunları (Fatura PB, KDV), ekran
    sırasıyla. Bilinmeyen / yetkisiz anahtar → 400 (diğer Excel uçları gibi)."""
    taban = _sutunlar(kuyruk, alt)
    hesap = A.kuyruk_sutunlari(kuyruk, alt)
    hesap_ad = {h[0].ad: h[0] for h in hesap.values()}

    def aciklama(out, secili=None):
        ac = []
        for x in out:
            if x[0] in SABIT_ACIKLAMA:
                ad, kural = SABIT_ACIKLAMA[x[0]]
                ac.append({"kisa": x[0], "ad": ad, "aciklama": kural})
            elif len(x) > 4 and x[4] in hesap:
                ac.append({"kisa": x[0], "ad": hesap[x[4]][0].ad, "aciklama": hesap[x[4]][0].kural})
            elif len(x) == 4 and x[0] in hesap_ad:          # seçimle eklenen hesap sütunu (Fatura PB, KDV)
                ac.append({"kisa": x[0], "ad": hesap_ad[x[0]].ad, "aciklama": hesap_ad[x[0]].kural})
        for sx in (secili or {}).values():
            ac.append({"kisa": sx.kisa, "ad": sx.ad, "aciklama": sx.kural})
        return [x[:4] for x in out], ac

    if not isinstance(sutunlar, str) or not sutunlar.strip():
        return aciklama(taban)
    anahtarlar = list(dict.fromkeys(a.strip() for a in sutunlar.split(",") if a.strip()))
    if any(a.startswith(A.KUYRUK_TF_ONEK) and a not in hesap for a in anahtarlar):
        raise HTTPException(400, "Sütun listesi geçersiz: bilinmeyen sütun")
    kalem_ham = ",".join(a for a in anahtarlar if not a.startswith(A.KUYRUK_TF_ONEK))
    kat = TF.katalog_sozluk(conn, "kalemler", TF.kullanilan([], kalem_ham))
    secili = {s.anahtar: s for s in (TF.excel_sutunlari(kat, kalem_ham) or [])}
    gorunen = set(anahtarlar)
    out = [x for x in taban if x[4] is None or x[5] or x[4] in gorunen]
    kapsanan = {x[4] for x in out if x[4]}
    for a in anahtarlar:
        if a in kapsanan:
            continue
        if a in secili:
            s = secili[a]
            out.append((s.kisa, TF.excel_turu(s), 18, lambda r, s=s: _ham_degeri(s, r)))   # T63-E EK-2: kısa
        elif a == "kuyruk_fatura_pb":
            out.append(("Fatura PB", "text", 12, A.fatura_pb_metni))
        elif a == "kuyruk_kdv":
            out.append(("KDV", "text", 18, A.kdv_metni))
        kapsanan.add(a)
    eklenen = {a: secili[a] for a in anahtarlar if a in secili and a not in {x[4] for x in taban if x[4]}}
    return aciklama(out, eklenen)


@router.get("/excel")
def acik_siparisler_excel(
    request: Request,
    kuyruk: str = Query("gelecek"),
    alt: Optional[str] = None,
    kural: Optional[str] = None,
    grupla: bool = False,
    supplier_id: Optional[int] = Query(None, description="grup başlığındaki 'Excel · bu tedarikçi'"),
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    tf: Optional[List[str]] = Query(None, description=TF_ACIKLAMA),
    sutunlar: Optional[str] = Query(None, max_length=8000, description=(
        "Görünen sütunlar `a,b,c` (kalem kataloğu + `kuyruk_` anahtarları, ekran sırası); verilmezse kuyruğun "
        "varsayılan sütunları")),
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI, description="Tur 64-A: liste aramasıyla aynı süzme"),
    user: dict = Depends(get_current_user),
):
    """Açık kuyruğun TAMAMI → Excel (ekran sütunları; mevcut ekran Excel kalıbı — Dayanak sayfası + denetim kaydı)."""
    kuyruk = _kuyruk(kuyruk)
    conn = get_db()
    try:
        ids, kosullar, kk = _tf_kalemleri(conn, tf, year, company_id, kuyruk, alt)
        ids = _arama_kalemleri(conn, year, company_id, search, ids)
        d = A.tum_satirlar(conn, year, company_id, kuyruk, alt, kural, grupla, supplier_id, item_ids=ids, kuyruk_tf=kk)
        sut, sut_aciklama = excel_sutunlari_ve_aciklama(conn, kuyruk, d.get("alt"), sutunlar)
        if d.get("durum") == "hesaplandi":
            A.ham_ekle(conn, year, company_id, d["satirlar"])
    finally:
        conn.close()
    if d.get("durum") != "hesaplandi":
        raise HTTPException(400, "Bu kuyrukta dışa aktarılacak tablo yok")
    da = d.get("dayanak") or {}
    alt_adi = (gelecek_alt_adi(d["alt"], da.get("yaklasan_gun")) if kuyruk == "gelecek"
               else ALT_ADI[d["alt"]] if d.get("alt") else None)
    ad = KUYRUK_ADI[kuyruk] + (f" · {alt_adi}" if alt_adi else "")
    if kuyruk == "baglanti" and d.get("kural"):
        ad += f" · {A.KURAL_ADI[d['kural']]}"
    notlar = [f"Açık kalem: {M.TANIM_ACIK}", da.get("tolerans_metni"),
              f"Veri tarihi: {d.get('reference_date') or 'yok'} — termin hesapları bu tarihe göre (bugüne göre değil)"]
    if kuyruk == "gelecek":     # Tur 48-U: dayanak notu hangi alt sekme olduğunu yazar (sekme adı + kuralı)
        notlar.append(f"Alt sekme: {alt_adi} — {da.get('kural')}")
    elif da.get("durum_bos_tamam_uyari"):       # Tur 80-B: "gelecek"te kural metninin içinde, tekrar yazılmaz
        notlar.append(da["durum_bos_tamam_uyari"])
    if da.get("onay_yok_uyari"):
        notlar.append(da["onay_yok_uyari"])
    if da.get("termin_bos"):
        notlar.append(f"termin boş {da['termin_bos']} açık kalem hariç")
    kural_metni = da.get("kural")
    if isinstance(kural_metni, str):
        notlar.append(kural_metni)
    notlar += [f"Tablo filtresi: {ad_} {okunus}" for ad_, okunus, _ham in TF.okunus(list(kosullar) + list(kk))]
    tablo = EkranTablosu(sayfa=KUYRUK_ADI[kuyruk][:31], sutunlar=sut, satirlar=d["satirlar"],
                         notlar=[n for n in notlar if n],
                         anahtar=lambda r: satir_anahtari(r.get("item_id"), r.get("kural")))
    return ekran_tablosu_xlsx(request, user, ekran="acik-siparisler", sekme=kuyruk, baslik=f"Açık siparişler › {ad}",
                              tablo=tablo, suzgec={"yıl": year, "firma_id": company_id, "kuyruk": ad,
                                                   "tedarikçi": supplier_id},
                              ek_sayfalar=[x for x in [aciklamalar_sayfasi(sut_aciklama)] if x[2]])
