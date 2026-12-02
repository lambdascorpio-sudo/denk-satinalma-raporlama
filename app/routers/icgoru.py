"""İçgörü uçları (Tur 5 A) — çekmece açılınca kayıt düzeyi içgörüler. Hesap: app/services/analytics/icgoru.py.

Yetki: main._auth (oturum + firma kapsamı). Veri bağlantısı gölge görünümlerle yalnız izinli firmaları görür;
görünmeyen kayıt kimliği → 404 (var olmayan kimlikle aynı yanıt — varlığı sızmaz).
"""
from typing import Optional

from fastapi import APIRouter, HTTPException

from app.database import get_db
from app.services.analytics import fiyat_gecmisi as FG
from app.services.analytics import icgoru as I

router = APIRouter()

BULUNAMADI = "Kayıt bulunamadı"


def _calistir(fn, kimlik: int, year: Optional[int] = None, company_id: Optional[int] = None):
    """Tur 23-A: `year`/`company_id` sayfalarla AYNI ad ve anlam (firma yetkisi main._auth → firma_kapsami: yetkisiz
    company_id 403). İkisi de yoksa hesap eskisiyle birebir (geri uyum: fonksiyon kapsam argümanı almadan çağrılır)."""
    conn = get_db()
    try:
        out = fn(conn, kimlik, year, company_id) if (year or company_id) else fn(conn, kimlik)
    finally:
        conn.close()
    if out is None:
        raise HTTPException(404, BULUNAMADI)
    return out


@router.get("/kalem/{item_id}")
def icgoru_kalem(item_id: int):
    return _calistir(I.kalem, item_id)


@router.get("/siparis/{order_id}")
def icgoru_siparis(order_id: int, year: Optional[int] = None, company_id: Optional[int] = None):
    return _calistir(I.siparis, order_id, year, company_id)


@router.get("/urun/{product_id}")
def icgoru_urun(product_id: int, year: Optional[int] = None, company_id: Optional[int] = None):
    return _calistir(I.urun, product_id, year, company_id)


@router.get("/tedarikci/{supplier_id}")
def icgoru_tedarikci(supplier_id: int, year: Optional[int] = None, company_id: Optional[int] = None):
    return _calistir(I.tedarikci, supplier_id, year, company_id)


@router.get("/firma/{company_id}")
def icgoru_firma(company_id: int):
    return _calistir(I.firma, company_id)


@router.get("/kalem/{item_id}/fiyat-dagilimi")
def icgoru_kalem_fiyat_dagilimi(item_id: int):
    """Kalem çekmecesi Fiyat sekmesi (Tur 7 M7): kalemin ürün fiyat dağılımındaki yeri (aynı para birimi, tüm görünür
    firmalar). Hesap: app/services/analytics/fiyat_gecmisi.kalem_fiyat_dagilimi."""
    return _calistir(FG.kalem_fiyat_dagilimi, item_id)


@router.get("/firma/{company_id}/profil")
def icgoru_firma_profili(company_id: int):
    """Firma çekmecesi Özet (M8): kategori dağılımı, tedarikçi yoğunlaşması (HHI), dönem eğilimi."""
    return _calistir(I.firma_profili, company_id)
