from fastapi import APIRouter, HTTPException, Query
from typing import List, Optional
from app.auth import kapsam_disi_durumu
from app.database import get_db
from app.filters import (aktif_alanlar, aktif_secim, otif_sql, delivery_known_sql, kalem_suzgec_sql, lead_ok,
                         lead_negatif, po_filter,
                         TUTARSIZ_TARIH_KURALI)
from app.services.analytics import icgoru as I
from app.services.arama import AZAMI_UZUNLUK as ARAMA_AZAMI, ayristir, liste_gecerli
from app.services.kimlik import vkn_gecerli_mi
from app.services.analytics import metrikler as M
from app.services import tablo_filtre as TF
from app.services import tesis as tesis_svc
from app.routers import analiz_ekranlari as AE
from app.routers import quotes as Q

router = APIRouter()


_SUP_SORT_COLS = {
    'name': 's.name',
    'total_spend': 'total_spend',
    'order_count': 'order_count',
    'last_order_date': 'last_order_date',
    'current_balance_tl': 'current_balance_tl',
    'spend_share': 'total_spend',
}

SEKMELER = ("stratejik", "tek_kaynakli")
# Liste ve Excel'in süzgeç kuralı (TEK metin: basis.suzgec.kural, ekran şeridi, Excel kapağı)
SUZGEC_KURALI = ("firma/yıl + alan süzgeci seçiliyse yalnız süzgece uyan en az bir siparişi olan tedarikçi; tutar, "
                 "sipariş sayısı, pay, segment, eğilim ve risk sayaçları yalnız bu siparişlerden; kalem düzeyi süzgeç "
                 "(kategori, birim, teslim/fatura durumu) tutar, pay, segment ve kalem sayaçlarına yalnız EŞLEŞEN "
                 "kalemleri katar · tek kaynak (sayaç, sekme, KPI) süzgece uyan sipariş/kalemlerden yeniden hesaplanır "
                 "(Tur 83-G) · cari bakiye süzgeçsiz")


def siparis_suzgeci(year: Optional[int] = None, company_id: Optional[int] = None, kalem: Optional[str] = None):
    """Tedarikçi listesinin sipariş süzgeci (Tur 5 E2a — D açığı): firma/yıl + alan süzgeci (`?f=`) po_filter ile.
    Hiçbiri seçili değilse None (liste eskisi gibi tüm tedarikçileri gösterir). (flt, params) ya da None.
    `kalem` (Tur 37-G): kalem satırı takma adı — verilirse kalem düzeyi süzgeç yalnız eşleşen kalemleri bırakır
    (po_filter kalem kapsamı; çekmece tutarı listeyle aynı küme)."""
    if not (year or company_id or aktif_alanlar()):
        return None
    return po_filter(year, company_id, kalem=kalem)


def kalem_kapsami(suzgec):
    """Tur 37-F (37-B sınıfı): sipariş süzgecine kalem düzeyi alan süzgecinin KALEM koşulunu ekler
    (filters.kalem_suzgec_sql; kopya yok). po_filter kalem alanını sipariş seçimine çevirir → eşleşen kalemi olan
    siparişin TÜM kalemleri sayılırdı. `oi` takma adlı kalem satırı üzerindeki tutar/pay/kalem sorguları bunu kullanır;
    sipariş sayan/seçen sorgular `suzgec`te kalır. suzgec None → None (süzgeç yok)."""
    if suzgec is None:
        return None
    kf, kp = kalem_suzgec_sql()
    return suzgec[0] + kf, list(suzgec[1]) + kp


def tedarikci_secimi():
    """`?secim=tedarikci:…` verildiyse seçilen tedarikçi kimlikleri (liste), yoksa None. Seçim SÜZGEÇTEN BAĞIMSIZDIR
    (Tur 18E2 KAPI kararı): liste ve Excel yalnız seçilenleri verir; firma/yıl/alan süzgeci ve sekme uygulanmaz.
    Yetki bağlantının gölge görünümlerindedir (suppliers görünümü yalnız izinli firmaların tedarikçileri)."""
    s = aktif_secim()
    return list(s.ids) if s is not None and s.tur == "tedarikci" else None


def sekme_kimlikleri(conn, sekme: Optional[str], year: Optional[int] = None, company_id: Optional[int] = None,
                     suzgec=None):
    """Sekme süzgecinin tedarikçi kimlikleri (None = süzgeç yok). Bilinmeyen sekme → 400.
    `suzgec` (siparis_suzgeci çıktısı): stratejik segment süzgeçteki harcamadan; tek kaynak süzgeçli kümeden
    (Tur 83-G — metrikler.tek_kaynak suzgecli; KPI kartı ve satır riski aynı küme)."""
    if not sekme:
        return None
    if sekme not in SEKMELER:
        raise HTTPException(400, f"sekme şunlardan biri olmalı: {', '.join(SEKMELER)}")
    if sekme == "stratejik":
        seg, _ = segmentler(conn, *(kalem_kapsami(suzgec) or ("", [])))
        return sorted(sid for sid, v in seg.items() if v["segment"] == "strategic")
    return sorted({r["supplier_id"] for r in tek_kaynak(conn, year, company_id)["rows"]})


def tek_kaynak(conn, year=None, company_id=None) -> dict:
    """metrikler.tek_kaynak'ın içgörü önbellekli hâli (T17G): liste ucu aynı kümeyi sekme süzgecinde, satır riskinde ve
    özet şeridinde 3 kez ayrı hesaplıyordu (her biri ~10 SQL + 33 bin kalem). Anahtar veri sürümü + firma/sütun yetkisi +
    firma/yıl/alan süzgeci; sonuç KOPYA döner (çağıran değiştirebilir). Tur 83-G: küme isteğin alan süzgecinden
    (suzgecli) — KPI kartı süzülmüş toplamı aşan tek kaynak tutarı göstermesin; anahtar süzgeci zaten içerir."""
    return I.onbellekli("tek_kaynak_suzgecli", I.suzgec_anahtari(year, company_id),
                        lambda: M.tek_kaynak(conn, year, company_id, suzgecli=True))


def _seg_kopya(v):
    return (I.hizli_kopya(v[0]), v[1])


def segmentler(conn, flt: str = "", params=()):
    """metrikler.tedarikci_segmentleri'nin içgörü önbellekli hâli (T17G): aynı sipariş kapsamı (flt + parametre metni
    anahtarda; firma/sütun yetkisi _onbellekten anahtarında) bir istekte 2-3 kez hesaplanıyordu."""
    params = list(params)
    return I.onbellekli("tedarikci_segmentleri", (flt, tuple(params)),
                        lambda: M.tedarikci_segmentleri(conn, flt, params), kopya=_seg_kopya)


def suppliers_where(search: Optional[str] = None, is_group_co: Optional[bool] = None, ids=None, suzgec=None):
    """Tedarikçi listesi filtresi — liste ucu ve Excel dışa aktarma AYNI mantığı kullanır.
    `ids`: sekme süzgecinin kimlik listesi (None = süzgeç yok, boş liste = hiçbiri).
    `suzgec` (siparis_suzgeci çıktısı): verilirse yalnız süzgece uyan en az bir siparişi olan tedarikçi."""
    where = ["1=1"]
    params: list = []
    if suzgec is not None:
        # Tur 41 D: tamamı iptal sipariş tedarikçiyi listeye sokmaz (motor tedarikçi tabanı B2 ile aynı)
        where.append(f"EXISTS (SELECT 1 FROM purchase_orders po WHERE po.supplier_id = s.id "
                     f"AND {M.siparis_iptal_degil_sql()} {suzgec[0]})")
        params += list(suzgec[1])
    if ids is not None:
        where.append(f"s.id IN ({','.join('?' * len(ids))})" if ids else "0")
        params += list(ids)
    if search:
        # Tur 33-A: arama katlaması (Türkçe/ASCII, büyük/küçük, noktalama) + virgüllü çoklu terim (VE) — services/arama.
        # Tur 64-A: görünen her sütun — kimlik alanları satırda, sayı/tutar/tarih sütunları listenin AYNI süzgeçli
        # toplamlarında (suppliers_query; Türkçe yazımla da: "1.250", "12.03.2026")
        terimler = liste_gecerli(ayristir(search))
        if terimler:
            po_flt, po_p = suzgec if suzgec is not None else ("", [])
            oi_flt, oi_p = kalem_suzgec_sql() if suzgec is not None else ("", [])
            taban, taban_p = " AND ".join(where), list(params)
            ic = suppliers_query(taban, None, None, po_flt, oi_flt)
            for t in terimler:
                where.append(f"(ara_skor(?, ?, s.name, s.vkn, s.supplier_code, s.country) > 0 OR s.id IN (SELECT t.id "
                             f"FROM ({ic}) t WHERE ara_skor(?, ?, t.order_count, t.total_spend, t.last_order_date, "
                             f"t.current_balance_tl) > 0))")
                params += [t["bit"], t["numara"]] + list(po_p) + list(oi_p) + taban_p + [t["bit"], t["numara"]]
    if is_group_co is not None:
        where.append("s.is_group_co = ?"); params.append(1 if is_group_co else 0)
    return " AND ".join(where), params


def suppliers_query(where_sql: str, sort_by: Optional[str] = None, sort_dir: Optional[str] = None,
                    po_flt: str = "", oi_flt: str = "", pencere: str = "") -> str:
    """Filtrelenmiş tedarikçi sorgusu (LIMIT'siz; liste ucu LIMIT ekler). Sıralama beyaz listeli.
    `po_flt`: siparişlerin JOIN koşuluna eklenen süzgeç (siparis_suzgeci SQL'i) — parametreleri WHERE
    parametrelerinden ÖNCE verilir (metindeki sıra). `oi_flt` (Tur 37-F): kalem JOIN koşulu (kalem_suzgec_sql) —
    parametreleri po_flt'ninkilerden SONRA, WHERE'inkilerden ÖNCE."""
    order = f"{_SUP_SORT_COLS.get(sort_by, 'total_spend')} {'ASC' if (sort_dir or '').upper() == 'ASC' else 'DESC'}"
    return f"""
        SELECT s.*,
               {M.siparis_sayisi_sql()}     AS order_count,      -- Tur 17 H2: iptal dışı
               SUM({M.spend_sql()})         AS total_spend,
               SUM(CASE WHEN oi.id IS NOT NULL AND {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS missing_rate_items,
               MAX(CASE WHEN {M.IPTAL_DISI} THEN po.donem_tarihi END) AS last_order_date,   -- Tur 41 D
               (SELECT SUM(lb.balance_tl) FROM ledger_balances lb WHERE lb.supplier_id = s.id) AS current_balance_tl,
               -- T12C: TL bakiyesi boş cari satırı toplama girmez; kaç tane olduğu söylenir (kısmi toplam "tam"
               -- görünmez — icgoru cari_bakiye ile aynı dil). Hepsi boşsa current_balance_tl NULL (SUM kuralı)
               (SELECT COUNT(*) - COUNT(lb.balance_tl) FROM ledger_balances lb WHERE lb.supplier_id = s.id)
                                            AS bakiye_eksik_satir{pencere}
        FROM suppliers s
        LEFT JOIN purchase_orders po ON po.supplier_id = s.id {po_flt}
        LEFT JOIN order_items oi ON oi.order_id = po.id {oi_flt}
        WHERE {where_sql}
        GROUP BY s.id
        ORDER BY {order} NULLS LAST
        """


def tedarikci_tf_where(where_sql: str, params, po_flt: str, po_params, oi_flt: str, oi_params, kosullar) -> tuple:
    """Mesaj 30: tablo filtresi tedarikçi satırının (suppliers_query çıktısı — listeyle AYNI süzgeçli tutarlar)
    sütunlarında; liste, sayım, özet ve Excel AYNI kümeyi görür. Koşul yoksa girdi aynen döner."""
    if not kosullar:
        return where_sql, list(params)
    tfs, tfp = TF.tf_sql(kosullar, "t")
    ic = suppliers_query(where_sql, None, None, po_flt, oi_flt)
    return (f"{where_sql} AND s.id IN (SELECT t.id FROM ({ic}) t WHERE 1=1{tfs})",
            list(params) + list(po_params) + list(oi_params) + list(params) + tfp)


@router.get("/")
def list_suppliers(
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),  # Tur 33-B: /api/ara ile aynı sınır (aşan 422)
    is_group_co: Optional[bool] = None,
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
    page: int = 1,
    page_size: int = 50,
    sekme: Optional[str] = None,
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    ozet: bool = False,
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). "
                                    "Sütunlar: GET /api/tablolar/tedarikciler/sutunlar"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine)"),
):
    """Tedarikçi listesi (Tur 4 M1): `total_spend` KUR ÇEVRİMLİ (TL; kursuz satır girmez, sayısı
    `missing_rate_items`); sayfa satırlarına pay %, segment, 6 ay eğilimi ve risk sayaçları eklenir.
    `sekme=stratejik|tek_kaynakli` sunucu tarafı süzgeçtir. Firma/yıl + alan süzgeci (Tur 5 E2a): seçiliyse
    liste yalnız süzgece uyan siparişi olan tedarikçileri, tutar/sayı/pay/eğilim/risk yalnız o siparişlerden."""
    secili = tedarikci_secimi()
    suzgec = siparis_suzgeci(year, company_id) if secili is None else None
    conn = get_db()
    try:
        if secili is None:
            ids = sekme_kimlikleri(conn, sekme, year, company_id, suzgec)
            where_sql, params = suppliers_where(search, is_group_co, ids, suzgec)
        else:
            where_sql, params = suppliers_where(ids=secili)
            year = company_id = None      # seçim modu: tutar/eğilim tüm yetkili dönemden (süzgeç uygulanmaz)
        po_flt, po_params = suzgec if suzgec is not None else ("", [])
        oi_flt, oi_params = kalem_suzgec_sql() if suzgec is not None else ("", [])
        kat, kosullar = TF.istek_kosullari(conn, "tedarikciler", tf, company_id)
        sort_by, sort_dir = TF.siralama_coz(kat, siralama, sort_by, sort_dir)
        toplam_satir = conn.execute(f"SELECT COUNT(*) FROM suppliers s WHERE {where_sql}", params).fetchone()[0]
        where_sql, params = tedarikci_tf_where(where_sql, params, po_flt, po_params, oi_flt, oi_params, kosullar)
        # tablo_ozet + toplam sayfa sorgusunun pencere sütunlarından (ikinci tam toplulaştırma yok); boş sayfada ayrı
        pencere = TF.ozet_penceresi("tedarikciler", kat, f"SUM({M.spend_sql()})",
                                    f"SUM(CASE WHEN oi.id IS NOT NULL AND {M.rate_missing_sql()} THEN 1 ELSE 0 END)")
        rows = [dict(r) for r in conn.execute(
            suppliers_query(where_sql, sort_by, sort_dir, po_flt, oi_flt, pencere) + " LIMIT ? OFFSET ?",
            list(po_params) + oi_params + params + [page_size, (page - 1) * page_size]).fetchall()]
        oz = TF.ozet_penceresinden(rows)
        if oz is None:
            total = conn.execute(f"SELECT COUNT(*) FROM suppliers s WHERE {where_sql}", params).fetchone()[0]
            oz = conn.execute(TF.ozet_sorgusu(f"({suppliers_query(where_sql, None, None, po_flt, oi_flt)}) t",
                                              "tedarikciler", kat), list(po_params) + oi_params + params).fetchone()
        else:
            total = oz["n"]
        basis = _zenginlestir(conn, rows, suzgec, year, company_id)
        ozet_blok = tedarikci_ozeti(conn, suzgec, year, company_id) if ozet else None
    finally:
        conn.close()
    basis["suzgec"] = {"uygulandi": suzgec is not None, "year": year, "company_id": company_id,
                       "kural": SUZGEC_KURALI}
    basis["sekme"] = {"secili": sekme, "stratejik": "segment = strategic (" + M.SEGMENT_KURALI + ")",
                      "tek_kaynakli": "en az bir tek kaynak ürününün tek tedarikçisi — tanım basis.single_source"}
    yanit = {"total": total, "page": page, "page_size": page_size, "data": rows, "basis": basis,
             "tablo_ozet": TF.ozet_satirdan(oz, toplam_satir, "tedarikciler")}
    if ozet:
        yanit["ozet"] = ozet_blok
    kd = kapsam_disi_durumu("cari")
    if kd is not None:   # cari bakiye kural altında NULL: "bakiye yok" değil, kapsam dışı (Tur 5 F son tur Ş2)
        yanit["kapsam_disi"] = {"data[].current_balance_tl": kd}
    basis.update(tesis_bakiye_dayanagi())
    basis["bakiye_eksik_satir"] = ("current_balance_tl = cari satırlarının TL bakiye toplamı; bakiyesi boş satır "
                                   "toplama girmez, sayısı bakiye_eksik_satir (>0 ise toplam kısmi); tümü boşsa null")
    return yanit


ILK_N = 10


def tedarikci_ozeti(conn, suzgec=None, year=None, company_id=None) -> dict:
    """KPI şeridi özeti (Tur 10 T10B · mesaj10 N1) — firma/yıl + alan süzgecinin sipariş kapsamından; arama ve sekme
    UYGULANMAZ (şerit kapsamı anlatır, liste daraltır). Aktif = kapsamda en az 1 siparişi olan tedarikçi. İlk N payı:
    kur çevrimli harcamaya göre ilk N tedarikçinin toplamı ÷ tüm harcama (pay paydasıyla aynı: tedarikçisi boş kalem
    dahil — metrikler.tedarikci_segmentleri). Tek kaynak: metrikler.tek_kaynak suzgecli (Tur 83-G: firma/yıl + alan
    süzgeci; ürün süzgeçte tek tedarikçiden alınıyorsa). Harcama yoksa pay None — asla 0."""
    flt, fp = suzgec if suzgec is not None else po_filter(None, None)
    fp = list(fp)
    aktif = conn.execute(f"SELECT COUNT(DISTINCT po.supplier_id) FROM purchase_orders po "
                         f"WHERE po.supplier_id IS NOT NULL {flt}", fp).fetchone()[0]
    # Tur 37-F: tutar/pay/kur yok sayacı kalem düzeyinde (kalem_kapsami); aktif tedarikçi sipariş düzeyinde
    kflt, kfp = kalem_kapsami((flt, fp))
    seg, grand = segmentler(conn, kflt, kfp)
    # Tur 10 T10B3 (KAPI B3): pay/toplam kursuz kalemi dışlar → aynı kapsamda kaç kalem dışlandığı sayılır ("kur yok N")
    kur_yok = conn.execute(f"SELECT COUNT(oi.id) FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id "
                           f"WHERE {M.rate_missing_sql()} {kflt}", kfp).fetchone()[0]
    ilk = sorted((v["spend"] for v in seg.values()), reverse=True)[:ILK_N]
    ilk_try = round(sum(ilk), 2) if grand else None
    tk = tek_kaynak(conn, year, company_id)
    tk_spend = [r["total_spend"] for r in tk["rows"] if r["total_spend"] is not None]
    tk_kur_yok = sum(r["missing_rate_items"] or 0 for r in tk["rows"])
    # Tur 10 T10B2 (KAPI karar 5): kimlik tekrarı = veri kalitesi ailesinin TEK tanımı (analiz_ekranlari.tedarikci_tekrari,
    # Bulgular "tedarikci-tekrar" aynı fonksiyon) · aynı sipariş kapsamı
    tt = AE.tedarikci_tekrari(conn, flt, fp)
    return {
        "aktif_tedarikci": aktif,
        "ilk_n": ILK_N,
        "ilk_n_try": ilk_try,
        "toplam_try": round(grand, 2) if grand else None,
        "ilk_n_pay_pct": round(ilk_try / grand * 100, 2) if grand else None,
        "ilk_n_tedarikci": len(ilk),
        "kur_yok_kalem": kur_yok,
        "tek_kaynak": {"urun": len(tk["rows"]), "tedarikci": len({r["supplier_id"] for r in tk["rows"]}),
                       "tutar_try": round(sum(tk_spend), 2) if tk_spend else None, "kur_yok_kalem": tk_kur_yok},
        "kimlik_tekrari": {"kayit": tt["sayi"], "kume": tt["kume"], "tedarikci": tt["tedarikci"]}
        if tt["tedarikci"] else None,
        "kazanma_orani": kazanma_orani_medyani(conn, year, company_id),
        "basis": {
            "kapsam": "firma/yıl + alan süzgecinin siparişleri; arama ve sekme uygulanmaz",
            "aktif_tedarikci": "kapsamda en az 1 siparişi olan tedarikçi (tedarikçisi boş sipariş sayılmaz)",
            "ilk_n_pay_pct": f"harcamaya göre ilk {ILK_N} tedarikçi ÷ tüm kur çevrimli harcama (tedarikçisi boş kalem "
                             "dahil); " + M.KUR_KURALI,
            "kur_yok_kalem": "kapsamdaki kur yok kalem (ilk N tutarına, toplama ve paya girmez)",
            "tek_kaynak": "metrikler.tek_kaynak — tanım basis.single_source; süzgeç kapsamında yeniden hesaplanır "
                          "(tutar süzülmüş toplamı aşmaz); kur_yok_kalem = tek kaynak ürünlerin tutara girmeyen kursuz "
                          "kalemleri",
            "kimlik_tekrari": tt["kural"] + " · Bulgular 'Tedarikçi kimlik tekrarı' ile aynı fonksiyon",
            "kazanma_orani": KAZANMA_MEDYAN_KURALI,
        },
    }


KAZANMA_MEDYAN_KURALI = ("tedarikçi başına kazanma oranı (quotes.kazanim_tablosu — " + Q.ORAN_KURALI + ") · liste "
                         "geneli = bu oranların medyanı · yalnız paydası (sonucu belli teklif grubu) en az Ayarlar "
                         "'analiz_kazanim_min_talep' olan tedarikçiler (Analizler kazanım tablosuyla aynı eşik) · "
                         "firma/yıl + alan süzgeci teklif karşılaştırmasınınki (yıl: grubun ilk teklif tarihi)")


def kazanma_orani_medyani(conn, year=None, company_id=None):
    """Liste geneli kazanma oranı (Tur 10 T10B2): tedarikçi başına oranın medyanı + kaç tedarikçiden hesaplandığı.
    Oran TEK tanımdan (quotes._sonuc → kazanim_tablosu). Sütun kuralı teklifleri gizliyorsa None + kapsam_disi;
    eşiği geçen tedarikçi yoksa medyan None (0 değil). Önbellekli (T17D hız)."""
    return I.onbellekli("kazanma_orani_medyani", I.suzgec_anahtari(year, company_id),
                        lambda: _kazanma_orani_medyani(conn, year, company_id))


def _kazanma_orani_medyani(conn, year=None, company_id=None):
    kd = kapsam_disi_durumu("teklif")
    if kd is not None:
        return {"medyan_pct": None, "tedarikci": None, "min_payda": None, "kapsam_disi": kd}
    min_payda = M.ayar(conn, "analiz_kazanim_min_talep")
    groups, _ = Q.compute_comparisons(conn, year, company_id, ayrinti=True)
    tablo = Q.kazanim_tablosu(groups)
    oranlar = [c["oran_pct"] for c in tablo.values() if c["payda"] >= max(min_payda, 1) and c["oran_pct"] is not None]
    med = I._medyan(oranlar)
    return {"medyan_pct": round(med, 2) if med is not None else None, "tedarikci": len(oranlar),
            "teklif_veren": len(tablo), "min_payda": min_payda, "grup": len(groups)}


def _zenginlestir(conn, rows, suzgec=None, year=None, company_id=None) -> dict:
    """Sayfa satırlarına pay/segment/eğilim/risk alanlarını ekler; dayanağı döner. `suzgec` (siparis_suzgeci
    çıktısı) verilirse tüm hesaplar yalnız süzgece uyan siparişlerden."""
    flt, fp = suzgec if suzgec is not None else ("", [])
    fp = list(fp)
    # Tur 37-F: kalem satırı üzerindeki tutar/pay/eğilim/faturasız kalem hesapları kalem düzeyi süzgeçle (kalem_kapsami)
    kflt, kfp = kalem_kapsami((flt, fp))
    kf, kp = kflt[len(flt):], kfp[len(fp):]
    seg, grand = segmentler(conn, kflt, kfp)
    ref = M.ref_date_firma(conn, company_id) if suzgec is not None else M.ref_date(conn)
    tk = tek_kaynak(conn, year, company_id)
    tk_say = {}
    for r in tk["rows"]:
        tk_say[r["supplier_id"]] = tk_say.get(r["supplier_id"], 0) + 1
    ids = [r["id"] for r in rows]
    months, trend, gec, fat = [], {}, {}, {}
    if ref and ids:
        months = [conn.execute("SELECT strftime('%Y-%m', date(?, 'start of month', ?))",
                               (ref, f"-{k} months")).fetchone()[0] for k in range(5, -1, -1)]
        ph = ",".join("?" * len(ids))
        for t in conn.execute(f"""
            SELECT po.supplier_id AS sid, strftime('%Y-%m', po.donem_tarihi) AS m,
                   SUM({M.spend_sql()}) AS spend, COUNT(DISTINCT po.id) AS oc,
                   SUM(CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS no_rate
            FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
            WHERE po.supplier_id IN ({ph}) AND strftime('%Y-%m', po.donem_tarihi) >= ?
              AND po.donem_tarihi <= ? AND {M.IPTAL_DISI} {kflt}   -- Tur 41 D: iptal kalem eğilime girmez
            GROUP BY po.supplier_id, m
        """, ids + [months[0], ref] + kfp):
            trend[(t["sid"], t["m"])] = t
        esik = M.ayar(conn, "analiz_gecikme_esik_gun")
        for g in conn.execute(f"""
            SELECT po.supplier_id AS sid, COUNT(DISTINCT po.id) AS n FROM purchase_orders po
            WHERE po.supplier_id IN ({ph}) AND {M.gecikmis_kosul()} AND EXISTS (SELECT 1 FROM order_items oi
                  WHERE oi.order_id = po.id AND {M.BEKLEYEN_KALEM} {kf}) {flt} GROUP BY po.supplier_id
        """, ids + [ref, esik] + kp + fp):
            gec[g["sid"]] = g["n"]
        for f in conn.execute(f"""
            SELECT po.supplier_id AS sid, COUNT(oi.id) AS n FROM purchase_orders po
            JOIN order_items oi ON oi.order_id = po.id
            WHERE po.supplier_id IN ({ph}) AND {M.FATURASIZ_KALEM} {kflt} GROUP BY po.supplier_id
        """, ids + kfp):
            fat[f["sid"]] = f["n"]

    def ay(r, m, k, bos):
        t = trend.get((r["id"], m))
        return t[k] if t is not None else bos

    for r in rows:
        sg = seg.get(r["id"])
        r["spend_share_pct"] = (round(r["total_spend"] / grand * 100, 4)
                                if (grand and r["total_spend"] is not None) else None)
        r["segment"] = sg["segment"] if sg else None
        r["trend_6m"] = [{"month": m, "spend": ay(r, m, "spend", 0.0), "order_count": ay(r, m, "oc", 0),
                          "missing_rate_items": ay(r, m, "no_rate", 0)} for m in months]
        r["risk"] = {"single_source_products": tk_say.get(r["id"], 0),
                     "delayed_orders": gec.get(r["id"], 0),
                     "delivered_uninvoiced_items": fat.get(r["id"], 0)}
        r["is_strategic"] = r["segment"] == "strategic"
        r["is_single_source"] = tk_say.get(r["id"], 0) > 0
    return {
        "kur_kurali": M.KUR_KURALI,
        "grand_total_try": grand,
        "spend_share_denominator": "görünür verideki tüm kur çevrimli harcama (tedarikçisi boş kalem dahil)",
        "segment_kurali": M.SEGMENT_KURALI,
        "reference_date": ref,
        "trend_months": months,
        "trend_note": "sipariş olmayan ay = 0 (gerçek sıfır); spend NULL = o ayın tüm kalemleri kursuz",
        "risk_tanim": {"single_source_products": "tek kaynak ürün sayısı (basis.single_source)",
                       "delayed_orders": "gecikmiş sipariş (risk ucuyla aynı tanım)",
                       "delivered_uninvoiced_items": M.TANIM_FATURASIZ},
        "single_source": tk["basis"],
    }


URUN_ILK = 10


def _urun_sayfasi(conn, supplier_id: int, flt: str, fp: list, limit: int, offset: int):
    """Tedarikçinin ürünleri, kur çevrimli harcamaya göre (eşitlikte ürün kimliği — sayfalar kararlı).
    Tur 41 B: miktar + birim (Ürünler listesiyle AYNI kural — products.MIKTAR_KURALI: iptal dışı, tek ölçü biriminde ve
    miktarı dolu ise toplam; değilse None + quantity_reason)."""
    sp, nr = M.spend_sql(), f"SUM(CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END)"
    ak, ub = M.iptal_disi(), M.birim_sql()
    rows = conn.execute(f"""
        SELECT p.id AS product_id, p.name, SUM({sp}) AS total, SUM(CASE WHEN {ak} THEN 1 ELSE 0 END) AS cnt,   -- Tur 41 D: iptal dışı kalem
               {nr} AS missing_rate_items,
               SUM(CASE WHEN {ak} THEN 1 ELSE 0 END) AS _aktif,
               SUM(CASE WHEN {ak} AND {ub} = '' THEN 1 ELSE 0 END) AS _birimsiz,
               COUNT(DISTINCT CASE WHEN {ak} AND {ub} != '' THEN {ub} END) AS _birim_n,
               MAX(CASE WHEN {ak} THEN {ub} END) AS _birim,
               SUM(CASE WHEN {ak} AND NOT COALESCE(oi.quantity, 0) > 0 THEN 1 ELSE 0 END) AS _miktarsiz,
               SUM(CASE WHEN {ak} THEN oi.quantity END) AS _miktar
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN products p ON p.id = oi.product_id
        WHERE po.supplier_id = ? AND {ak} {flt}     -- Tur 41 D: yalnız iptal kalemli ürün satır değil (toplamla aynı)
        GROUP BY p.id ORDER BY total DESC NULLS LAST, p.id LIMIT ? OFFSET ?
    """, [supplier_id] + fp + [limit, offset]).fetchall()
    return [_miktarli(dict(r)) for r in rows]


def _miktar_kurali() -> str:
    from app.routers.products import MIKTAR_KURALI      # tek metin (Ürünler listesi); geç içe aktarma: döngü yok
    return MIKTAR_KURALI


def _miktarli(r: dict) -> dict:
    """Ürün satırının miktar alanları — products._miktar ile aynı neden sırası (kalem_yok → birim_yok → birim_karisik →
    miktar_yok). Yardımcı sütunlar (_ önekli) yanıta girmez."""
    neden = ("kalem_yok" if not r["_aktif"] else "birim_yok" if r["_birimsiz"] else
             "birim_karisik" if r["_birim_n"] > 1 else "miktar_yok" if r["_miktarsiz"] else None)
    birim = r["_birim"] if neden in (None, "miktar_yok") else None
    out = {k: v for k, v in r.items() if not k.startswith("_")}
    out.update(quantity=round(r["_miktar"], 6) if neden is None else None, quantity_unit=birim or None,
               quantity_reason=neden)
    return out


def _urun_toplami(conn, supplier_id: int, flt: str, fp: list) -> int:
    return conn.execute(f"""
        SELECT COUNT(*) FROM (SELECT 1 FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
                              WHERE po.supplier_id = ? AND {M.IPTAL_DISI} {flt} GROUP BY oi.product_id)
    """, [supplier_id] + fp).fetchone()[0]


@router.get("/{supplier_id}/urunler")
def supplier_urunler(supplier_id: int, year: Optional[int] = None, company_id: Optional[int] = None,
                     limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
    """Tur 35-D — tedarikçi çekmecesi Ürünler sekmesinin sayfalı ucu (sessiz kesme yok): çekmeceyle AYNI süzgeç
    (siparis_suzgeci; firma yetkisi bağlantının gölge görünümlerinde). `total` = kapsamdaki tüm ürün sayısı."""
    conn = get_db()
    try:
        _gorunur_tedarikci(conn, supplier_id)
        # Tur 37-H: alan süzgeci (`?f=`) tek başına da kapsamdır (siparis_suzgeci: yıl/firma/alan yoksa None)
        flt, fp = siparis_suzgeci(year, company_id, kalem="oi") or ("", [])
        rows = _urun_sayfasi(conn, supplier_id, flt, list(fp), limit, offset)
        return {"data": rows, "total": _urun_toplami(conn, supplier_id, flt, list(fp)),
                "limit": limit, "offset": offset,
                "basis": {"kur_kurali": M.KUR_KURALI, "siralama": "kur çevrimli harcama azalan, eşitlikte ürün kimliği",
                          "miktar_kurali": _miktar_kurali()}}
    finally:
        conn.close()


@router.get("/{supplier_id}")
def get_supplier(supplier_id: int, year: Optional[int] = None, company_id: Optional[int] = None):
    """Tedarikçi çekmecesi. Tur 22-D: `year`/`company_id` verilirse tutar, sayı, ürün, süre, firma kırılımı ve aylık
    eğilim TEDARİKÇİ LİSTESİYLE AYNI süzgeçten (siparis_suzgeci = po_filter; firma yetkisi dahil) — çekmece kapsam
    çipiyle sayı çelişmez. Cari bakiye anlık durumdur: firma kapsamı uygulanır, yıl uygulanmaz (basis.kapsam).
    Parametre yoksa tüm dönem (geri uyum)."""
    conn = get_db()
    s = conn.execute("SELECT * FROM suppliers WHERE id=?", (supplier_id,)).fetchone()
    if not s:
        raise HTTPException(404, "Tedarikçi bulunamadı")
    # Tur 37-G: kalem düzeyi süzgeç tüm bloklarda yalnız EŞLEŞEN kalem (liste tutarıyla aynı küme). Tur 37-H: alan
    # süzgeci (`?f=`) tek başına da kapsamdır (ürün çekmecesiyle aynı kural; siparis_suzgeci yıl/firma/alan yoksa None)
    flt, fp = siparis_suzgeci(year, company_id, kalem="oi") or ("", [])

    # Tutarlar KUR ÇEVRİMLİ (TL; tedarikçi listesiyle aynı kural — Tur 4 M1b). Kursuz döviz kalem tutara
    # girmez, `missing_rate_items` ile sayılır.
    sp, nr = M.spend_sql(), f"SUM(CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END)"
    spend_by_year = conn.execute(f"""
        SELECT strftime('%Y', po.donem_tarihi) AS year,
               SUM({sp}) AS total, {nr} AS missing_rate_items
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        WHERE po.supplier_id = ? {flt}
        GROUP BY year ORDER BY year
    """, [supplier_id] + fp).fetchall()

    top_products = _urun_sayfasi(conn, supplier_id, flt, fp, URUN_ILK, 0)
    top_products_total = _urun_toplami(conn, supplier_id, flt, fp)

    lead_times = conn.execute(f"""
        SELECT {M.termin_baslangic_sql()} AS baslangic, {M.ONAY_YOK_SQL} AS onay_yok, po.order_type,
               oi.stock_entry_date, oi.invoice_date,
               oi.delivery_status, oi.invoice_status
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        WHERE po.supplier_id = ? {flt}
        ORDER BY po.donem_tarihi DESC LIMIT 100
    """, [supplier_id] + fp).fetchall()

    # cari bakiye anlık durum: firma kapsamı uygulanır (company_id), yıl uygulanmaz
    lb_flt, lb_fp = (" AND company_id = ?", [company_id]) if company_id else ("", [])
    balance = conn.execute(f"""
        SELECT supplier_id,
               SUM(balance_tl) AS balance_tl,
               SUM(debt_tl)    AS debt_tl,
               SUM(credit_tl)  AS credit_tl,
               COUNT(DISTINCT company_id) AS company_count,
               -- T12C: boş (NULL = veri yok) değer toplama 0 olarak girmez; kaç cari satırında boş olduğu ayrı
               -- sayılır → kısmi toplam "tam" görünmez. Tüm satırlarda boşsa toplam NULL (SUM kuralı), 0 değil.
               COUNT(*)                        AS cari_satir,
               COUNT(*) - COUNT(balance_tl)    AS bakiye_eksik_satir,
               COUNT(*) - COUNT(debt_tl)       AS borc_eksik_satir,
               COUNT(*) - COUNT(credit_tl)     AS alacak_eksik_satir
        FROM ledger_balances WHERE supplier_id=?{lb_flt}
        GROUP BY supplier_id
    """, [supplier_id] + lb_fp).fetchone()
    # Tur 45-B: cari satırları (döviz cinsinden borç/alacak/bakiye + para birimi + dönem + cari kodu) — satır başına,
    # para birimleri TOPLANMAZ. Gölge `ledger_balances` görünümünden: firma yetkisi uygulanır, sütun kuralında boş.
    cari_satirlari = conn.execute(f"""
        SELECT lb.cari_code, lb.company_id, c.code AS company_code, lb.currency, lb.debt, lb.credit, lb.balance,
               lb.period
        FROM ledger_balances lb LEFT JOIN companies c ON c.id = lb.company_id
        WHERE lb.supplier_id = ?{lb_flt.replace("company_id", "lb.company_id")}
        ORDER BY c.code, lb.currency, lb.cari_code, lb.id
    """, [supplier_id] + lb_fp).fetchall()

    # Son 24 ay aylık trend (Tur 36-C: Mesaj 25 r2 tedarikçi Özet 24 ay BarTrend) (sipariş sayısı + harcama) — VERİ TARİHİNE göre (görünür verideki en son onay;
    # now() değil: döküm eskidikçe pencere boşalmasın)
    ref = M.ref_date_firma(conn, company_id)   # veri tarihi firma kapsamına uyar, yıla uymaz (M.REF_KURALI)
    monthly_trend = conn.execute(f"""
        SELECT strftime('%Y-%m', po.donem_tarihi) AS month,
               {M.siparis_sayisi_sql()} AS order_count,   -- Tur 22-D: liste ile aynı sayım (iptal dışı, Tur 17 H2)
               SUM({sp}) AS total_spend, {nr} AS missing_rate_items
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        WHERE po.supplier_id = ? AND po.donem_tarihi IS NOT NULL
          AND po.donem_tarihi > date(?, '-24 months') AND po.donem_tarihi <= ? {flt}
        GROUP BY month ORDER BY month
    """, [supplier_id, ref, ref] + fp).fetchall()

    # Firma bazlı kırılım (çok firmaya satıyorsa)
    company_breakdown = conn.execute(f"""
        SELECT c.id AS company_id, c.name AS company_name, c.code AS company_code,
               {M.siparis_sayisi_sql()} AS order_count,   -- Tur 22-D: liste ile aynı sayım (iptal dışı, Tur 17 H2)
               SUM({sp}) AS total_spend, {nr} AS missing_rate_items,
               {otif_sql()} AS otif_pct,
               SUM(CASE WHEN NOT {delivery_known_sql()} THEN 1 ELSE 0 END) AS missing_delivery_status,
               MAX(po.donem_tarihi)   AS last_order_date
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        LEFT JOIN companies c ON c.id = po.company_id
        WHERE po.supplier_id = ? {flt}
        GROUP BY po.company_id ORDER BY total_spend DESC NULLS LAST
    """, [supplier_id] + fp).fetchall()
    # Tur 77: aynı kümenin tesis kırılımı. Atanmamış kova firma başına; kapı kapalıyken (`sozluk` boş) sorgu çalışmaz, [] kalır
    # Tur 79: yalnız iptal kalemli tesis kovası açılmaz (HAVING: karışık kovanın sayaçları firma satırıyla aynı kalsın diye WHERE
    # değil). order_count, total_spend, missing_rate_items, otif_pct iptal saymaz, Σ değişmez. missing_delivery_status firma satırında
    # iptali de sayar: yalnız iptal kovadaki durumu boş kalem kırılımda görünmez, o sayaçta doğru sayı FİRMA SATIRIDIR.
    firma_satirlari = [dict(r) for r in company_breakdown]
    tesis_breakdown, firma_tesisleri = [], {}
    sozluk = tesis_svc.etiket_sozlugu(conn)
    if sozluk:
        for r in conn.execute(f"""
            SELECT c.id AS company_id, c.name AS company_name, c.code AS company_code, oi.tesis_id,
                   {M.siparis_sayisi_sql()} AS order_count, SUM({sp}) AS total_spend, {nr} AS missing_rate_items,
                   {otif_sql()} AS otif_pct,
                   SUM(CASE WHEN NOT {delivery_known_sql()} THEN 1 ELSE 0 END) AS missing_delivery_status,
                   MAX(po.donem_tarihi) AS last_order_date
            FROM purchase_orders po
            JOIN order_items oi ON oi.order_id = po.id
            LEFT JOIN companies c ON c.id = po.company_id
            WHERE po.supplier_id = ? {flt}
            GROUP BY po.company_id, oi.tesis_id
            HAVING SUM({M.IPTAL_DISI}) > 0
        """, [supplier_id] + fp).fetchall():
            d = dict(r)
            tid = d.pop("tesis_id")
            firma = {a: d.pop(a) for a in ("company_id", "company_name", "company_code")}
            tesis_breakdown.append(tesis_svc.kirilim_satiri(sozluk, tid, {**firma, **d}))
            firma_tesisleri.setdefault(firma["company_id"], []).append(tesis_svc.kirilim_satiri(sozluk, tid, d))
    for f in firma_satirlari:
        f["tesis_kirilimi"] = tesis_svc.kirilim_sirala(firma_tesisleri.get(f["company_id"], []))
    tesis_breakdown = tesis_svc.kirilim_sirala(tesis_breakdown)
    tot = conn.execute(f"""
        SELECT SUM({sp}) AS total_spend, {nr} AS missing_rate_items, COUNT(oi.id) AS item_count
        FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id WHERE po.supplier_id = ? {flt}
    """, [supplier_id] + fp).fetchone()

    # Lead time hesapla
    lt_rows = [dict(r) for r in lead_times]
    import statistics as _stats
    def _avg(lst): return round(_stats.mean(lst), 1) if lst else None
    # Tur 47 G: başlangıç = termin başlangıcı (onay, yoksa sipariş tarihi — M.termin_baslangic_sql; karne/Özet ile aynı)
    order_to_stock   = [r for r in lt_rows if r['stock_entry_date'] and r['baslangic']]
    order_to_invoice = [r for r in lt_rows if r['invoice_date'] and r['baslangic']]
    def _days(a, b):
        try:
            from datetime import date
            da = date.fromisoformat(a[:10]); db = date.fromisoformat(b[:10])
            return (db - da).days
        except: return None
    # Tur 35-B: ortak süre kuralı (0..365, lead_ok); negatif = tutarsız tarih (lead_negatif) hesap dışı + SAYILIR
    ots_ham = [_days(r['baslangic'], r['stock_entry_date']) for r in order_to_stock]
    oti_ham = [_days(r['baslangic'], r['invoice_date']) for r in order_to_invoice]
    ots_days = [d for d in ots_ham if lead_ok(d)]
    oti_days = [d for d in oti_ham if lead_ok(d)]
    # yedek sayacı (kural 1, sessiz dışlama yok): ortalamaya GİREN kalemlerden onayı olmayıp sipariş tarihi kullanılan
    ots_yedek = sum(1 for r, d in zip(order_to_stock, ots_ham) if lead_ok(d) and r['onay_yok'])
    oti_yedek = sum(1 for r, d in zip(order_to_invoice, oti_ham) if lead_ok(d) and r['onay_yok'])

    conn.close()
    return {
        "supplier": dict(s),
        "spend_by_year": [dict(r) for r in spend_by_year],
        "top_products": [dict(r) for r in top_products],
        # Tur 35-D: sessiz kesme yok — ilk URUN_ILK satır + GERÇEK toplam; kalanı /{id}/urunler (limit/offset)
        "top_products_total": top_products_total,
        "lead_times": {
            "avg_order_to_stock":   _avg(ots_days),
            "avg_order_to_invoice": _avg(oti_days),
            "tutarsiz_tarih": {"order_to_stock": sum(1 for d in ots_ham if lead_negatif(d)),
                               "order_to_invoice": sum(1 for d in oti_ham if lead_negatif(d))},
            "onay_yok": {"order_to_stock": ots_yedek, "order_to_invoice": oti_yedek},
            "onay_yok_uyari": M.onay_yok_metni(ots_yedek),
        },
        "balance": dict(balance) if balance else None,
        # sütun kuralında cari kapsam dışı → null (boş liste "cari yok" iddiası olurdu; kapsam_disi.balance nedeni taşır)
        # Tur 77: cari dökümünde tesis yok, satır tesise bağlanamaz: alan boş, atanmamış kovası da uydurulmaz
        "cari_satirlari": None if kapsam_disi_durumu("cari") else [dict(r, tesis_id=None, tesis=None) for r in cari_satirlari],
        **({"kapsam_disi": {"balance": kd}} if (kd := kapsam_disi_durumu("cari")) else {}),   # Tur 5 F son tur Ş2
        "monthly_trend": [dict(r) for r in monthly_trend],
        "company_breakdown": firma_satirlari,
        "tesis_breakdown": tesis_breakdown,
        "total_spend": tot["total_spend"],
        "basis": {
            **tesis_bakiye_dayanagi(),
            "tesis_kirilimi_kurali": "total_spend toplanir; order_count toplanmaz (karisik siparis her tesisinde sayilir)",
            "kur_kurali": M.KUR_KURALI,
            "total_spend_note": "tedarikçi listesindeki total_spend ile aynı hesap (kur çevrimli TL)",
            "missing_rate_items": tot["missing_rate_items"],
            "item_count": tot["item_count"],
            "reference_date": ref,
            "reference_rule": M.REF_KURALI,
            "monthly_trend_window": "veri tarihinden geriye 24 ay",
            "lead_times": f"ortalama: geçerli süre 0–365 gün · {M.TANIM_TERMIN_BASLANGIC} · {TUTARSIZ_TARIH_KURALI}",
            "top_products": f"harcamaya göre ilk {URUN_ILK} ürün; top_products_total = kapsamdaki tüm ürün; kalanı /urunler ucu",
            "lead_times_window": "ortalama teslim/fatura süresi tedarikçinin en son 100 sipariş kalemi penceresinden",
            # Tur 22-D: çekmece kapsamı; `uygulanmayan` = kapsamın uygulanmadığı parça (arayüz "Tüm dönem" der)
            "kapsam": {"year": year, "company_id": company_id, "uygulanmayan": ["balance:yil"] if year else []},
        },
    }


@router.get("/{supplier_id}/scorecard")
def supplier_scorecard(supplier_id: int, year: Optional[int] = None, company_id: Optional[int] = None):
    """Tek tedarikçinin 5 boyutlu karnesi — /api/analytics/supplier-scorecard ile AYNI hesap
    (app.services.analytics.karne; hız ölçeği ve veri tarihi aynı kapsamdan). Veri yok = null + neden.
    Tek siparişli tedarikçi de döner (`eligible=false`, `rank=null`)."""
    from app.services.analytics.karne import karne
    conn = get_db()
    try:
        k = karne(conn, year, company_id)
    finally:
        conn.close()
    row = next((r for r in k["rows"] if r["supplier_id"] == supplier_id), None)
    if row is None:
        # Görünmeyen (yetkisiz) ve olmayan tedarikçi AYNI yanıtı alır (varlık sızmaz)
        return {"supplier_id": supplier_id, "scores": None, "karne": None}
    return {
        "supplier_id": supplier_id,
        # eski alan adları korunur (delivery = otif_pct)
        "scores": {"delivery": row["otif_pct"], "invoice": row["invoice_pct"],
                   "price_stability": row["price_stability"], "speed": row["speed_score"],
                   "trend": row["trend_score"], "total": row["total_score"]},
        "karne": row,
        "basis": {**k["basis"], "item_count": row["total_items"], "delivery_n": row["otif_n"],
                  "missing_delivery_status": row["missing_delivery_status"]},
    }


# ─── Tedarikçi çekmecesi · Teklifler (M3), Fiyat endeksi (M4), Zenginlik (M5) — Tur 7 ───────────────────────────
# Kazanan TEK tanım: quotes.compute_comparisons + quotes.tedarikci_sonucu (içgörü `teklif_kazanim` ve Portföy kazanımı
# aynı fonksiyonu çağırır). Firma yetkisi: gölge görünümler (get_db) + firma_kapsami; görünmeyen ve olmayan tedarikçi
# AYNI 404'ü alır. Sütun kuralı altında teklif kayıtları görünmez → "kapsam dışı" (0 / boş liste DEĞİL).
TEKLIF_SIRALAMA = {
    "tarih": lambda r: r["tarih"],
    "fark": lambda r: r["fark_pct"],
    "sira": lambda r: r["sira"],
    "rakip": lambda r: r["rakip"],
    "urun": lambda r: (r["product_name"] or r["product_code"] or "").lower() or None,
    "sonuc": lambda r: Q.SONUC_TURLERI.index(r["sonuc"]),
    "firma": lambda r: r["company_code"],
}
TEKLIF_SIRALAMA_KURALI = ("sort_by: " + ", ".join(TEKLIF_SIRALAMA) + " (bilinmeyen → tarih) · boş değer yönden bağımsız "
                          "SONDA · eşitlikte grup anahtarı · fark % para biriminden bağımsız orandır (fiyatla sıralama yok)")
KIMLIK_KURALI = ("teklif tedarikçisi vergi no'su varsa ona, yoksa ada göre eşlenmiş kayıttır · kazanan önce "
                 "tedarikçi kimliğiyle, bulunamazsa sipariş birim fiyatıyla (%1, TEK tedarikçi) eşlenir · kimlikle "
                 "kesinleşmeyen gruplar Belirsiz (orana girmez)")
BELIRSIZ_KIMLIK = ("winner_not_quoted", "split_not_in_order", "order_supplier_other_quote", "winner_ambiguous")


def _gorunur_tedarikci(conn, supplier_id: int):
    s = conn.execute("SELECT id, name, vkn FROM suppliers WHERE id=?", (supplier_id,)).fetchone()
    if s is None:
        raise HTTPException(404, "Tedarikçi bulunamadı")
    return s


def _kimlik(s, rows) -> dict:
    vkn = vkn_gecerli_mi(s["vkn"])          # KPI H1: yer tutucu / sağlamasız VKN "VKN ile eşleşti" sayılmaz
    fiyatla = sum(1 for r in rows if r["sonuc"] == "kazandi" and r["eslesme"] == "price")
    belirsiz = sum(1 for r in rows if r["sonuc"] == "belirsiz" and r["sonuc_neden"] in BELIRSIZ_KIMLIK)
    return {"vkn_var": vkn, "eslesme": "vkn" if vkn else "ad", "grup": len(rows),
            "vkn_siz_grup": 0 if vkn else len(rows), "fiyatla_kazanilan": fiyatla, "kimlik_belirsiz": belirsiz,
            "kismi": (not vkn and bool(rows)) or bool(fiyatla or belirsiz),
            "kilit": {"anahtar": "teklif_vkn_no", "sutun": "Tekliflerde VKN + teklif no"}, "kural": KIMLIK_KURALI}


def _teklif_sirala(rows, sort_by, sort_dir):
    ad = sort_by if sort_by in TEKLIF_SIRALAMA else "tarih"
    al = TEKLIF_SIRALAMA[ad]
    desc = (sort_dir or "desc").lower() != "asc"
    dolu = sorted((r for r in rows if al(r) is not None), key=lambda r: (al(r), r["key"]), reverse=desc)
    bos = sorted((r for r in rows if al(r) is None), key=lambda r: r["key"])
    return dolu + bos, ad


def tesis_bakiye_dayanagi() -> dict:
    """Tur 77 (denetim bulgusu): `current_balance_tl` tesis süzgecine uymaz, cari satırda tesis yok; değer aynı kalır, dayanak
    söyler. Süzgeç yoksa alan yok."""
    from app.filters import aktif_alanlar
    return {"tesis": "uygulanmaz (cari satırda tesis yok)"} if any(s.alan == "tesis" for s in aktif_alanlar()) else {}


@router.get("/{supplier_id}/quotes")
def supplier_quotes(supplier_id: int, year: Optional[int] = None, company_id: Optional[int] = None,
                    page: int = 1, page_size: int = 50):
    """Tur 79-B · tedarikçinin TEKLİF SATIRLARI (grup değil): talep nosuz ve kapsam dışı evrak dahil, tarih yeni→eski, sayfalı.
    Durum: Kazandı / Kaybetti / Karar yok (kazanan kuralı teklif karşılaştırmasıyla aynı). `/teklifler` grup ucu ayrı kalır."""
    page = max(page, 1)
    page_size = min(max(page_size, 1), 200)
    conn = get_db()
    try:
        _gorunur_tedarikci(conn, supplier_id)
        if (kd := kapsam_disi_durumu("teklif")) is not None:
            return {"supplier_id": supplier_id, "total": None, "page": page, "page_size": page_size, "data": [],
                    "ozet": None, "kapsam_disi": kd, "basis": {"kapsam_disi": kd}}
        rows, ozet, basis = Q.tedarikci_teklif_kalemleri(conn, supplier_id, year, company_id)
    finally:
        conn.close()
    start = (page - 1) * page_size
    return {"supplier_id": supplier_id, "total": len(rows), "page": page, "page_size": page_size,
            "data": rows[start:start + page_size], "ozet": ozet, "basis": basis}


@router.get("/{supplier_id}/teklifler")
def supplier_teklifler(supplier_id: int, year: Optional[int] = None, company_id: Optional[int] = None,
                       sonuc: Optional[str] = None, sort_by: Optional[str] = None, sort_dir: Optional[str] = None,
                       page: int = 1, page_size: int = 50):
    """M3 · tedarikçinin teklif grupları (firma + talep no + ürün): tarih · ürün · bu tedarikçinin fiyatı · kazanan fiyat ·
    fark % · rakip · sıra · sonuç. Sayaçlar ve kazanma oranı SÜZGEÇSİZ (sonuç sekmesinden bağımsız) aynı satırlardan;
    `sonuc` yalnız listeyi süzer. Sayfalama ve sıralama sunucuda. Elendi nedeni iddia edilmez ("bilinmiyor")."""
    page = max(page, 1)
    page_size = min(max(page_size, 1), 500)
    if sonuc and sonuc not in Q.SONUC_TURLERI:
        raise HTTPException(400, f"sonuc şunlardan biri olmalı: {', '.join(Q.SONUC_TURLERI)}")
    conn = get_db()
    try:
        s = _gorunur_tedarikci(conn, supplier_id)
        if (kd := kapsam_disi_durumu("teklif")) is not None:
            return {"supplier_id": supplier_id, "total": None, "page": page, "page_size": page_size, "data": [],
                    "sayac": None, "ozet": None, "kimlik": None, "elenme_nedeni": dict(Q.ELENME_NEDENI),
                    "kapsam_disi": kd, "basis": {"kapsam_disi": kd}}
        rows, qb = Q.tedarikci_teklif_satirlari(conn, supplier_id, year, company_id)
    finally:
        conn.close()
    oz = AE.teklif_ozeti(rows)
    liste = [r for r in rows if not sonuc or r["sonuc"] == sonuc]
    liste, sira_ad = _teklif_sirala(liste, sort_by, sort_dir)
    start = (page - 1) * page_size
    para = {}
    for r in rows:
        para[r["para_birimi"] or "yok"] = para.get(r["para_birimi"] or "yok", 0) + 1
    return {
        "supplier_id": supplier_id, "total": len(liste), "page": page, "page_size": page_size,
        "data": liste[start:start + page_size],
        "sayac": {k: oz["kazanim"][k] for k in ("tumu",) + Q.SONUC_TURLERI},
        "ozet": oz, "kimlik": _kimlik(s, rows), "elenme_nedeni": dict(Q.ELENME_NEDENI),
        "basis": {"sonuc_kurali": Q.SONUC_KURALI, "oran_kurali": Q.ORAN_KURALI, "fark_kurali": Q.FARK_KURALI,
                  "suphe_kurali": I.SUPHE_KURALI, "siralama": TEKLIF_SIRALAMA_KURALI, "sort_by": sira_ad,
                  "sonuc_secili": sonuc, "sonuc_adlari": Q.SONUC_ADLARI, "para_birimi_grup": para,
                  "year_filter": qb["rules"]["year_filter"], "alan_suzgeci": qb.get("alan_suzgeci"),
                  "excluded_quotes": qb["excluded_quotes"], "period": {"year": year, "company_id": company_id}},
    }


@router.get("/{supplier_id}/fiyat-endeksi")
def supplier_fiyat_endeksi(supplier_id: int, year: Optional[int] = None, company_id: Optional[int] = None):
    """M4 · tedarikçi fiyat değişimi: aylık sepet zincir endeksi (tutar ağırlıklı, en az 3 ürün çifti, eksik ay null)
    + aynı ürünlerde grup endeksi (analiz_ekranlari.sepet_endeksi)."""
    conn = get_db()
    try:
        _gorunur_tedarikci(conn, supplier_id)
        return {"supplier_id": supplier_id, **AE.tedarikci_fiyat_endeksi(conn, supplier_id, year, company_id)}
    finally:
        conn.close()


@router.get("/{supplier_id}/zenginlik")
def supplier_zenginlik(supplier_id: int, year: Optional[int] = None, company_id: Optional[int] = None):
    """M5 · elenme farkı dağılımı, kardeş firmaya farklı fiyat, teklif → sipariş fiyat sadakati, cüzdan payı. Veri
    yetmeyen blok `durum` (hesaplanamaz / kilitli + katalog anahtarı / kapsam_disi) döner — 0 değil."""
    conn = get_db()
    try:
        _gorunur_tedarikci(conn, supplier_id)
        return {"supplier_id": supplier_id, **AE.tedarikci_zenginlik(conn, supplier_id, year, company_id)}
    finally:
        conn.close()
