"""Tur 80 (pano yanıtı madde 2): grup içi alım tutarı, tek yardımcı. Özet ve `pano_ozet` buradan okur.

Harcama toplamlarından ÇIKARILMAZ (kullanıcı istemedi); yalnız ayrı ölçü. Dönüş `pano_ozet` sözleşmesi: `deger`, `durum` (gecerli /
uyarili / olculemiyor), `kapsam`, `veri_tarihi`, `neden`. Ölçülemeyen değer None'dır, 0 yazılmaz; 0 yalnız liste ve VKN verisi varken
gerçekten eşleşen alım yoksa döner.
"""
from typing import Any, Dict, Optional

from app.filters import kalem_suzgec_sql, po_filter
from app.services import grup_vkn
from app.services.analytics import metrikler as M

NEDEN_LISTE_BOS = "Grup VKN listesi girilmemiş"
NEDEN_SIPARIS_YOK = "Bu kapsamda tedarikçili sipariş yok"
NEDEN_VKN_BOS = "Tedarikçi VKN kolonu boş"
NEDEN_VKN_KISMI = "Bazı tedarikçilerde VKN boş: tutar alt sınırdır"
NEDEN_KUR_YOK = "Grup içi kalemlerin TL tutarı bilinmiyor"
NEDEN_KUR_KISMI = "Bazı grup içi kalemlerin TL tutarı bilinmiyor: tutar alt sınırdır"


def grup_ici_alim_tutari(conn, year: Optional[int] = None, company_id: Optional[int] = None) -> Dict[str, Any]:
    """Kapsam Özet ile aynı: yıl + firma + yetki + alan/tesis süzgeci, iptal kalem dışı, kur çevrimli TL."""
    flt, params = po_filter(year, company_id)
    kf, kp = kalem_suzgec_sql()
    veri_tarihi = M.ref_date_firma(conn, company_id)
    tedarikciler = conn.execute(
        f"SELECT DISTINCT s.id, s.vkn FROM purchase_orders po JOIN suppliers s ON s.id = po.supplier_id WHERE 1=1 {flt}",
        list(params)).fetchall()
    vkn_li = sum(1 for t in tedarikciler if grup_vkn.anahtar(t[1]))
    liste = grup_vkn.liste_anahtarlari(conn)
    kapsam: Dict[str, Any] = {"liste_vkn": len(liste), "tedarikci": len(tedarikciler), "vkn_li_tedarikci": vkn_li,
                              "grup_tedarikci": None, "grup_kalem": None, "tl_bilinmeyen_kalem": None}

    def sonuc(deger, durum, neden=None):
        return {"deger": deger, "durum": durum, "kapsam": kapsam, "veri_tarihi": veri_tarihi, "neden": neden}

    if not liste:
        return sonuc(None, "olculemiyor", NEDEN_LISTE_BOS)
    if not tedarikciler:
        return sonuc(None, "olculemiyor", NEDEN_SIPARIS_YOK)
    if vkn_li == 0:
        return sonuc(None, "olculemiyor", NEDEN_VKN_BOS)
    r = conn.execute(
        f"""SELECT {M.harcama_toplam_sql()} AS tutar,
                   COUNT(DISTINCT po.supplier_id) AS grup_tedarikci,
                   COUNT(CASE WHEN {M.IPTAL_DISI} THEN oi.id END) AS grup_kalem,
                   COUNT(CASE WHEN {M.IPTAL_DISI} AND {M.spend_sql()} IS NULL THEN oi.id END) AS bilinmeyen
            FROM purchase_orders po
            JOIN suppliers s ON s.id = po.supplier_id
            JOIN order_items oi ON oi.order_id = po.id {kf}
            WHERE s.is_group_co = 1 {flt}""", list(kp) + list(params)).fetchone()
    kapsam.update(grup_tedarikci=r["grup_tedarikci"], grup_kalem=r["grup_kalem"], tl_bilinmeyen_kalem=r["bilinmeyen"])
    if r["grup_kalem"] and r["tutar"] is None:
        return sonuc(None, "olculemiyor", NEDEN_KUR_YOK)
    deger = r["tutar"] if r["tutar"] is not None else 0.0
    if r["bilinmeyen"]:
        return sonuc(deger, "uyarili", NEDEN_KUR_KISMI)
    if vkn_li < len(tedarikciler):
        return sonuc(deger, "uyarili", NEDEN_VKN_KISMI)
    return sonuc(deger, "gecerli")
