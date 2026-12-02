"""Kapsamlı arama ucu (Tur 33-A): GET /api/ara?q=…&tur=…&limit=…&year=…&company_id=…

Ara ekranı ve Ctrl K bunu çağırır. Uç her profilde açıktır (ESLEME: ortak); SONUÇLAR tür bazında ekran kapısıyla
süzülür (app.services.arama.tur_kosullari) ve veri bağlantının gölge görünümlerinden okunur (firma + sütun kuralı).
Kapalı türün grubu da toplamı da yanıtta YOKTUR. Mantık: app/services/arama.py (tek yardımcı)."""
from typing import Dict, List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.auth import _etkin_hesapla, get_current_user, okuyan_uid
from app.database import get_db
from app.services import arama as A

router = APIRouter()


class AraTerim(BaseModel):
    ham: str
    etiket: Optional[str] = None
    etiket_ad: Optional[str] = None
    etiket_ham: Optional[str] = None
    deger: str
    katli: str
    yok_sayildi: bool


class AraParca(BaseModel):
    metin: str
    vurgu: bool


class AraCekmece(BaseModel):
    kind: str
    id: int


class AraHedef(BaseModel):
    cekmece: Optional[AraCekmece] = None
    rota: Optional[str] = None
    sorgu: Optional[Dict[str, str]] = None


class AraSonuc(BaseModel):
    kimlik: Union[int, str]
    baslik: Optional[str] = None
    alt: Optional[str] = None
    parcalar: List[AraParca] = []
    hedef: AraHedef
    firma_kodu: Optional[str] = None       # sipariş ve tesis sonucu: kimlik = firma + tip + no
    tesis_id: Optional[int] = None         # sipariş sonucu: başlığın tesisi, karışıkta boş; tesis sonucu: kendisi
    tesis_durumu: Optional[str] = None
    tesis: Optional[str] = None
    siparis_tipi: Optional[str] = None


class AraTumu(BaseModel):
    rota: str
    sorgu: Dict[str, str]


class AraGrup(BaseModel):
    tur: str
    ad: str
    toplam: int
    sonuclar: List[AraSonuc]
    tumu: Optional[AraTumu] = None
    suzgecli: bool


class AraOneri(BaseModel):
    tur: str
    ad: str
    yazim: str


class AraEtiket(BaseModel):
    tur: str
    ad: str
    yazimlar: List[str]


class AraYaniti(BaseModel):
    q: str
    terimler: List[AraTerim]
    gruplar: List[AraGrup]
    oneriler: List[AraOneri]
    etiketler: List[AraEtiket]


@router.get("", response_model=AraYaniti)
def ara(q: str = Query("", max_length=A.AZAMI_UZUNLUK), tur: Optional[str] = None,
        limit: int = Query(A.VARSAYILAN_ADET, ge=1, le=A.AZAMI_ADET),
        year: Optional[int] = None, company_id: Optional[int] = None,
        user: dict = Depends(get_current_user), etkin=Depends(_etkin_hesapla)):
    if tur is not None and tur not in A.TURLER:
        raise HTTPException(400, f"tur şunlardan biri olmalı: {', '.join(A.TURLER)}")
    conn = get_db()
    try:
        return A.ara(conn, q, etkin.acik, tur=tur, limit=limit, year=year, company_id=company_id,
                     kullanici_id=okuyan_uid(user))      # Tur 60-B2: kişi önizlemesinde kişinin raporları
    finally:
        conn.close()
