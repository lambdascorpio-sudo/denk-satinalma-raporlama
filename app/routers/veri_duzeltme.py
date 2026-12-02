"""Veri düzeltme merkezi uçları (Tur 14E, Mesaj 12 R4). Tümü YÖNETİCİ: veri değiştirir ve tüm firmaların kaydını
görür (firma kapsamı yöneticide tüm veridir; izleyici 403 alır). Her yazma audit_log'a (yonetim_denetimi) ve karar
satırı olarak degisiklik_kaydi'na girer. İş kuralları: app/services/veri_duzeltme.py."""
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.auth import iceri_aktar_yetkisi, yonetim_denetimi
from app.database import get_db
from app.services import veri_duzeltme as V

router = APIRouter()


def _cagir(f, *a, **kw):
    try:
        return f(*a, **kw)
    except V.DuzeltmeHatasi as e:
        raise HTTPException(e.durum, e.mesaj)


def _oku(f, *a, **kw):
    conn = get_db()
    try:
        return _cagir(f, conn, *a, **kw)
    finally:
        conn.close()


@router.get("/ozet")
def ozet(_=Depends(iceri_aktar_yetkisi)):
    """Sekme sayıları: elle düzeltilecek açık kayıt, benzer ad kümesi (tedarikçi + ürün), kayıt satırı."""
    return _oku(V.ozet)


@router.get("/elle")
def elle_gruplar(_=Depends(iceri_aktar_yetkisi)):
    return _oku(V.gruplar)


@router.get("/elle/grup")
def elle_grup(tablo: str, alan: str, sayfa: int = Query(0, ge=0), _=Depends(iceri_aktar_yetkisi)):
    """Grubun açık kayıtları: panodaki değer ↔ yeniden eşlenen dosyadaki değer (değerli uç — Mesaj 12 karar 5)."""
    return _oku(V.grup_kayitlari, tablo, alan, sayfa)


class KararGirdi(BaseModel):
    model_config = {"extra": "forbid"}
    tablo: str
    alan: str
    karar: str
    kapsam: str = Field("secili", pattern="^(secili|grup)$")
    kayit_ids: Optional[List[int]] = Field(None, max_length=5000)
    deger: Optional[Any] = None


@router.post("/elle/karar")
def elle_karar(g: KararGirdi, request: Request, user=Depends(iceri_aktar_yetkisi)):
    """Dosyadakini al (boşalt) · mevcut kalsın · elle düzenle — seçili kayıtlar ya da grubun tümü (açık olanlar)."""
    if g.kapsam == "secili" and not g.kayit_ids:
        raise HTTPException(400, "Seçili kayıt yok")
    with yonetim_denetimi(request, "veri_duzeltme_karar", user=user, target=f"{g.tablo}.{g.alan}",
                          detail={"karar": g.karar, "kapsam": g.kapsam,
                                  "kayit": len(g.kayit_ids or [])}) as k:
        s = _cagir(V.karar_ver, g.tablo, g.alan, g.karar, g.kayit_ids if g.kapsam == "secili" else None, g.deger,
                   user["username"])
        k.detail.update(yazilan=s["yazilan"], atlanan=s["atlanan"], grup_id=s["grup_id"])
    return s


class GeriAlGirdi(BaseModel):
    model_config = {"extra": "forbid"}
    degisiklik_id: Optional[int] = None
    grup_id: Optional[str] = Field(None, max_length=40)


@router.post("/geri-al")
def geri_al(g: GeriAlGirdi, request: Request, user=Depends(iceri_aktar_yetkisi)):
    """Tek karar (degisiklik_id) ya da aynı adımda yazılan tümü (grup_id). Birleştirme de geri alınır."""
    with yonetim_denetimi(request, "veri_duzeltme_geri_al", user=user,
                          target=g.degisiklik_id if g.degisiklik_id is not None else g.grup_id) as k:
        s = _cagir(V.geri_al, user["username"], g.degisiklik_id, g.grup_id)
        k.detail.update(geri_alinan=s["geri_alinan"], sonradan_degisen=s["sonradan_degisen"])
    return s


@router.get("/kayit")
def kayit(limit: int = Query(200, ge=1, le=1000), _=Depends(iceri_aktar_yetkisi)):
    return _oku(V.kayit_listesi, limit)


@router.get("/benzer")
def benzer(varlik: str = Query(..., pattern="^(tedarikci|urun)$"), _=Depends(iceri_aktar_yetkisi)):
    return _oku(V.benzer_kumeler, varlik)


class KumeGirdi(BaseModel):
    model_config = {"extra": "forbid"}
    varlik: str = Field(..., pattern="^(tedarikci|urun)$")
    kalan_id: int
    ids: List[int] = Field(..., min_length=1, max_length=500)


@router.post("/benzer/onizleme")
def benzer_onizleme(g: KumeGirdi, user=Depends(iceri_aktar_yetkisi)):
    """Etki önizlemesi — veri YAZILMAZ (birleştirme kopya işlemde denenir, geri alınır)."""
    return _cagir(V.onizleme, g.varlik, g.kalan_id, g.ids, user["id"])


@router.post("/benzer/birlestir")
def benzer_birlestir(g: KumeGirdi, request: Request, user=Depends(iceri_aktar_yetkisi)):
    with yonetim_denetimi(request, "veri_birlestir", user=user, target=f"{g.varlik}:{g.kalan_id}",
                          detail={"ids": g.ids}) as k:
        s = _cagir(V.birlestir_uygula, g.varlik, g.kalan_id, g.ids, user["username"])
        k.detail.update(degisiklik_id=s["degisiklik_id"], tasinan=s["tasinan"])
    return s


class AyriGirdi(BaseModel):
    model_config = {"extra": "forbid"}
    varlik: str = Field(..., pattern="^(tedarikci|urun)$")
    ids: List[int] = Field(..., min_length=2, max_length=500)


@router.post("/benzer/ayri")
def benzer_ayri(g: AyriGirdi, request: Request, user=Depends(iceri_aktar_yetkisi)):
    """"Bunlar farklı" — küme kalıcı kapanır; Kayıt sekmesinden geri açılır."""
    with yonetim_denetimi(request, "veri_ayri_tut", user=user, target=V.imza(g.varlik, g.ids)):
        return _cagir(V.ayri_tut, g.varlik, g.ids, user["username"])


@router.delete("/benzer/ayri/{ayri_id}")
def benzer_ayri_ac(ayri_id: int, request: Request, user=Depends(iceri_aktar_yetkisi)):
    with yonetim_denetimi(request, "veri_ayri_ac", user=user, target=ayri_id):
        return _cagir(V.ayri_ac, ayri_id)
