"""Tur 94-C: ilk açılış (kurulum) ve örnek veri uçları — prefix /api/auth, _auth zinciri DIŞINDA.

GET  /api/auth/kurulum    oturumsuz · {tamam, yerel, ag_adresleri}; adresler yalnız yerel istek + kurulum öncesi + ozel-ag
POST /api/auth/kurulum    oturumsuz · yalnız yerel istek (auth.yerel_istek_mi) · tamamsa 409 · varsayılan yönetici
                          hesabını devralır (kullanıcı adı, şifre, must_change_password=0) · oturum açar · seçime göre
                          örnek veriyi normal içe aktarma hattından yükler
POST/DELETE /api/auth/ornek-veri   yalnız yönetici · örnek veriyi yükler / yalnız örnek firmanın kayıtlarını siler

Kurulum tamam = settings `kurulum` VEYA şifresini değiştirmiş (must_change_password=0) kullanıcı VEYA sipariş/talep/
teklif/cari kaydı VEYA gerçek (dry_run=0) yükleme kaydı. Mevcut kurulumlar ilk açılışı ASLA görmez.
"""
import datetime
import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app import config
from app.auth import (create_session, denetim, hash_password, require_admin, set_session_cookie, yerel_istek_mi)
from app.database import get_db
from app.services import ornek_veri

router = APIRouter()

KURULUM_AYARI = "kurulum"
SIRKET_AYARI = "sirket_adi"
SIRKET_EN_UZUN = 120
KULLANICI_EN_UZUN = 64
YEREL_DEGIL = "Kurulum yalnız programın kurulu olduğu bilgisayardan yapılır."


def kurulum_tamam_mi(conn=None) -> bool:
    kapat = conn is None
    conn = conn or get_db()
    try:
        if conn.execute("SELECT 1 FROM settings WHERE key=?", (KURULUM_AYARI,)).fetchone():
            return True
        if conn.execute("SELECT 1 FROM users WHERE must_change_password=0 LIMIT 1").fetchone():
            return True
        for t in ("purchase_orders", "requisitions", "quotes", "ledger_balances"):
            if conn.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone():
                return True
        return conn.execute("SELECT 1 FROM import_runs WHERE dry_run=0 LIMIT 1").fetchone() is not None
    finally:
        if kapat:
            conn.close()


def sirket_adi_dogrula(v) -> str:
    ad = " ".join(str(v or "").split())
    if len(ad) > SIRKET_EN_UZUN:
        raise HTTPException(400, f"Şirket adı en çok {SIRKET_EN_UZUN} karakter olabilir")
    return ad


@router.get("/kurulum")
def kurulum_durumu(request: Request):
    if kurulum_tamam_mi():
        return {"tamam": True, "yerel": False, "ag_adresleri": []}
    yerel = yerel_istek_mi(request)
    return {"tamam": False, "yerel": yerel,
            "ag_adresleri": config.ag_adresleri(config.current()) if yerel else []}


@router.post("/kurulum")
def kurulum_yap(body: dict, request: Request, response: Response):
    from app.routers.auth import sifre_kurali
    if not yerel_istek_mi(request):
        # Ağdan kurulum denemesi iz bırakır (giriş tarafındaki kurulum_oncesi_ag deseni); gövde/şifre yazılmaz
        denetim(request, "kurulum", username="(kurulum öncesi)", ok=False, detail={"sebep": "yerel_degil"})
        raise HTTPException(403, YEREL_DEGIL)
    kullanici = str(body.get("kullanici_adi") or "").strip()
    sifre = str(body.get("sifre") or "")
    baslangic = body.get("baslangic")
    sirket = sirket_adi_dogrula(body.get("sirket_adi"))
    if not kullanici:
        raise HTTPException(400, "Yönetici kullanıcı adı gerekli")
    if len(kullanici) > KULLANICI_EN_UZUN:
        raise HTTPException(400, f"Kullanıcı adı en çok {KULLANICI_EN_UZUN} karakter olabilir")
    if baslangic not in ("ornek", "excel"):
        raise HTTPException(400, "Başlangıç seçimi 'ornek' ya da 'excel' olmalı")
    if sifre != str(body.get("sifre_tekrar") or ""):
        raise HTTPException(400, "Şifreler aynı değil")
    sifre_kurali(sifre)
    salt, pw_hash = hash_password(sifre)
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if kurulum_tamam_mi(conn):
            conn.rollback()
            raise HTTPException(409, "Kurulum zaten yapılmış")
        admin = conn.execute("SELECT id FROM users WHERE role='admin' ORDER BY id LIMIT 1").fetchone()
        cakisan = conn.execute("SELECT id FROM users WHERE username=?", (kullanici,)).fetchone()
        if cakisan and (admin is None or cakisan[0] != admin[0]):
            conn.rollback()
            raise HTTPException(409, "Bu kullanıcı adı başka bir hesapta kullanılıyor")
        if admin is None:
            uid = conn.execute(
                "INSERT INTO users(username, password_hash, salt, role, must_change_password, profile_id) "
                "VALUES(?,?,?,'admin',0,(SELECT id FROM access_profiles WHERE builtin='yonetici'))",
                (kullanici, pw_hash, salt)).lastrowid
        else:
            uid = admin[0]
            conn.execute("UPDATE users SET username=?, password_hash=?, salt=?, must_change_password=0, is_active=1 "
                         "WHERE id=?", (kullanici, pw_hash, salt, uid))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        ts = datetime.datetime.now().replace(microsecond=0).isoformat()
        conn.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     (KURULUM_AYARI, json.dumps({"ts": ts, "kullanici_id": uid, "baslangic": baslangic})))
        if sirket:
            conn.execute("INSERT INTO settings(key, value) VALUES(?, ?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (SIRKET_AYARI, sirket))
        conn.commit()
        user = dict(conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())
    finally:
        conn.close()
    set_session_cookie(response, create_session(uid))
    denetim(request, "kurulum", user=user, detail={"baslangic": baslangic, "sirket_adi": bool(sirket)})
    out = {"ok": True, "username": user["username"], "baslangic": baslangic}
    if baslangic == "ornek":
        try:
            out["ornek_veri"] = ornek_veri.yukle(user, request)
        except HTTPException as e:
            # Kurulum yapıldı, oturum açık; örnek veri yüklenemedi → ekran İçeri aktar'a gider, neden yazılır
            out["ornek_veri_hatasi"] = e.detail if isinstance(e.detail, str) else "Örnek veri yüklenemedi"
    return out


@router.post("/ornek-veri")
def ornek_veri_yukle(request: Request, user: dict = Depends(require_admin)):
    return ornek_veri.yukle(user, request)


@router.delete("/ornek-veri")
def ornek_veri_sil(request: Request, user: dict = Depends(require_admin)):
    return ornek_veri.sil(user, request)
