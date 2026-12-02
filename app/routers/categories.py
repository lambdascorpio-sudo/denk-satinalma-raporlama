"""
Ürün kategorileri — yerel kural tabanlı öneri/uygulama, ağaç, yeniden adlandırma, elle atama.
Kurallar ve kalıcılık tasarımı: app/services/categories.py başındaki açıklama.

main.py'ye eklenecek satır (KAPI):
  app.include_router(categories.router, prefix="/api/categories", tags=["categories"], dependencies=_auth)
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.auth import get_current_user, tanimlar_yetkisi, yonetim_denetimi
from app.database import get_db
from app.filters import SECIM_EN_COK
from app.services import categories as svc

router = APIRouter()


def _run(fn, *args, write: bool = False):
    conn = get_db()
    try:
        out = fn(conn, *args)
        if write:
            conn.commit()
        return out
    except svc.StateError as e:
        conn.rollback()
        raise HTTPException(409, str(e))
    except LookupError as e:
        conn.rollback()
        raise HTTPException(404, str(e))
    except ValueError as e:
        conn.rollback()
        raise HTTPException(400, str(e))
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.get("/")
def category_tree(_=Depends(get_current_user)):
    """Kategori ağacı + doğrudan/toplam ürün sayısı ve harcama + kategorisiz kalan."""
    return _run(svc.tree)


KATEGORISIZ_KURALI = ("kategorisiz ürün: kategorisi boş ya da silinmiş kategoriye bağlı ürün (ağaçtaki 'kategorisiz' "
                      "sayısıyla aynı küme) · sıra: harcama büyükten küçüğe, harcaması bilinmeyen sonda · harcama ağaçla "
                      "aynı kuralla (kur çevrimli, kalem tutarı)")


def _kategorisiz(conn, sayfa: int, boyut: int) -> dict:
    kosul = "p.category_id IS NULL OR p.category_id NOT IN (SELECT id FROM product_categories)"
    toplam = conn.execute(f"SELECT COUNT(*) FROM products p WHERE {kosul}").fetchone()[0]
    rows = conn.execute(f"""
        SELECT p.id, p.code, p.name, p.unit, s.harcama, COALESCE(s.kalem, 0) AS kalem
        FROM products p
        LEFT JOIN (SELECT oi.product_id AS pid, SUM({svc._SPEND}) AS harcama, COUNT(oi.id) AS kalem
                   FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
                   GROUP BY oi.product_id) s ON s.pid = p.id
        WHERE {kosul}
        ORDER BY s.harcama IS NULL, s.harcama DESC, p.name, p.id
        LIMIT ? OFFSET ?""", (boyut, (sayfa - 1) * boyut)).fetchall()
    return {"toplam": toplam, "sayfa": sayfa, "boyut": boyut, "kural": KATEGORISIZ_KURALI,
            "kayitlar": [{"id": r["id"], "kod": r["code"], "ad": r["name"], "birim": r["unit"],
                          "harcama": r["harcama"], "kalem": r["kalem"]} for r in rows]}


@router.get("/kategorisiz")
def kategorisiz(sayfa: int = Query(1, ge=1), boyut: int = Query(50, ge=1, le=200), _=Depends(tanimlar_yetkisi)):
    """Tur 53 P0b (Mesaj 38): kategorisiz ürünler, SUNUCU sayfalı; `toplam` süzgeçsiz küme büyüklüğü."""
    return _run(_kategorisiz, sayfa, boyut)


@router.post("/suggest")
def suggest(_=Depends(tanimlar_yetkisi)):
    """Kuru çalıştırma: hangi kural hangi kategoriye kaç ürün/harcama götürür. DB'ye yazmaz."""
    return _run(svc.suggest)


@router.post("/apply")
def apply(request: Request, user=Depends(tanimlar_yetkisi)):
    """Kuralları uygular; elle atanmış ve dışarıdan atanmış ürünlere dokunmaz."""
    with yonetim_denetimi(request, "kategori_uygula", user=user) as kayit:
        out = _run(svc.apply, write=True)
        if isinstance(out, dict):
            kayit.detail |= {k: v for k, v in out.items() if isinstance(v, (int, float, str, bool))}
    return out


@router.put("/products/{product_id}")
def assign_product(product_id: int, body: dict, request: Request, user=Depends(tanimlar_yetkisi)):
    """Elle atama: {"category_id": 12} ya da {"category_id": null} (kategorisiz kilidi).
    {"otomatik": true} elle kilidi kaldırır."""
    release = bool(body.get("otomatik"))
    if not release and "category_id" not in body:
        raise HTTPException(400, "category_id ya da otomatik:true gerekli")
    cid = body.get("category_id")
    if cid is not None and (isinstance(cid, bool) or not isinstance(cid, int)):
        raise HTTPException(400, "category_id tamsayı ya da null olmalı")
    with yonetim_denetimi(request, "kategori_elle_atama", user=user, target=product_id,
                          detail={"kategori_id": cid, "otomatige_birak": release}):
        return _run(svc.assign_manual, product_id, cid, release, write=True)


def _ad_al(body: dict) -> str:
    name = body.get("name") if isinstance(body, dict) else None
    name = name.strip() if isinstance(name, str) else ""
    if not name:
        raise HTTPException(400, "Kategori adı boş olamaz")
    if len(name) > 120:
        raise HTTPException(400, "Kategori adı en fazla 120 karakter")
    if any(ord(c) < 32 for c in name):
        raise HTTPException(400, "Kategori adında denetim karakteri olamaz")
    return name


def _kimlik_mi(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


@router.put("/products")
def assign_products_bulk(body: dict, request: Request, user=Depends(tanimlar_yetkisi)):
    """Seçimden toplu elle atama (Tur 18E4): {"product_ids": [..], "category_id": 12 | null}."""
    ids = body.get("product_ids") if isinstance(body, dict) else None
    if not isinstance(ids, list) or not ids or not all(_kimlik_mi(i) for i in ids):
        raise HTTPException(400, "product_ids: en az bir ürün kimliği listesi")
    if len(ids) > SECIM_EN_COK:
        raise HTTPException(400, f"Tek seferde en çok {SECIM_EN_COK} ürün")
    if "category_id" not in body:
        raise HTTPException(400, "category_id gerekli (kategorisiz için null)")
    cid = body.get("category_id")
    if cid is not None and not _kimlik_mi(cid):
        raise HTTPException(400, "category_id tamsayı ya da null olmalı")
    with yonetim_denetimi(request, "kategori_toplu_atama", user=user, target=cid,
                          detail={"kategori_id": cid, "istenen": len(set(ids))}) as kayit:
        out = _run(svc.assign_bulk, ids, cid, write=True)
        kayit.detail |= {"atanan": out["atanan"], "bulunamayan": out["bulunamayan"]}
    return out


@router.post("/")
def create_category(body: dict, request: Request, user=Depends(tanimlar_yetkisi)):
    """Elle kategori oluştur (Tur 18E4): {"name": "...", "parent_id": 3 | null}. Ad kullanıcıdan gelir."""
    name = _ad_al(body)
    parent = body.get("parent_id")
    if parent is not None and not _kimlik_mi(parent):
        raise HTTPException(400, "parent_id tamsayı ya da null olmalı")
    with yonetim_denetimi(request, "kategori_olustur", user=user, target=name,
                          detail={"ad": name, "ust_kategori_id": parent}) as kayit:
        out = _run(svc.create, name, parent, write=True)
        kayit.target = out["id"]
    return out


@router.delete("/{category_id}")
def delete_category(category_id: int, request: Request, user=Depends(tanimlar_yetkisi)):
    """Kategori sil (Tur 18E4). Ürünleri kategorisiz'e düşer, alt kategoriler üste bağlanır; sayılar yanıtta ve
    denetim kaydında. Geri alınamaz (yalnız yedekten)."""
    with yonetim_denetimi(request, "kategori_sil", user=user, target=category_id) as kayit:
        out = _run(svc.delete, category_id, write=True)
        kayit.detail |= {k: v for k, v in out.items() if k != "ok"}
    return out


@router.put("/{category_id}")
def rename_category(category_id: int, body: dict, request: Request, user=Depends(tanimlar_yetkisi)):
    name = _ad_al(body)
    with yonetim_denetimi(request, "kategori_yeniden_adlandir", user=user, target=category_id,
                          detail={"yeni_ad": name}):
        return _run(svc.rename, category_id, name, write=True)
