"""
Veri kapsamı ucu — her analiz/ekran için açık | kısmi | kapalı + gereken alanların gerçek kapsamı.
Tanım tablosu ve ölçüm: `app/services/capabilities.py`.
"""
from typing import Optional

from fastapi import APIRouter

from app.database import get_db
from app.services import capabilities as cap_svc

router = APIRouter()


@router.get("")
def get_capabilities(year: Optional[int] = None, company_id: Optional[int] = None):
    conn = get_db()
    try:
        return cap_svc.compute(conn, year, company_id)
    finally:
        conn.close()


@router.get("/katalog")
def get_katalog(year: Optional[int] = None, company_id: Optional[int] = None):
    """Analiz kataloğu (Geniş analizler + Veri yol haritası): sütun → analiz → ekran, gerçek kapsamla."""
    conn = get_db()
    try:
        return cap_svc.katalog(conn, year, company_id)
    finally:
        conn.close()
