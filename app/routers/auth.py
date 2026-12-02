"""
Auth endpoint'leri:
  POST /api/auth/login          — kullanıcı adı + şifre ile giriş
  POST /api/auth/logout         — çıkış
  GET  /api/auth/me             — mevcut kullanıcı bilgisi
  GET  /api/auth/users          — kullanıcı listesi (admin)
  POST /api/auth/users          — yeni kullanıcı ekle (admin)
  PUT  /api/auth/users/{id}     — şifre / rol güncelle (admin)
  DELETE /api/auth/users/{id}   — kullanıcı sil (admin)
  GET  /api/auth/veri-yetkisi/alanlar — kural konabilecek alanlar + değerleri (admin)
Tur 32-A: kullanıcının kapsamı ve ekranları YETKİ PROFİLİNDEN gelir (app/yetki_profili.py, uçlar
app/routers/yetki_profilleri.py, sözleşme docs/YETKI-API.md); eski user_companies / user_field_rules tabloları artık
yazılmaz. Tur 37-C: eski `PUT /users/{id}/firmalar` ve `POST /users/{id}/veri-yetkisi/onizleme` KALDIRILDI (arayüzde
çağıran yoktu; firma kapsamı `PUT /api/auth/profiller/{id}`, önizleme `POST /api/auth/profiller/kapsam-onizleme`). Tur 35-A: eski `PUT /users/{id}/veri-yetkisi` KALDIRILDI —
arayüzde çağıran yoktu (yalnız ölü eski ekran) ve göçten kalan bilinmeyen kurallı özel profili kaydedemiyordu; kural
yazımı profil düzenlemesinden (`PUT /api/auth/profiller/{id}`, bilinmeyen eski kuralı korur/daraltır).
"""
from contextlib import ExitStack
import json
from typing import Optional
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, Cookie
from app.database import get_db, DEFAULT_ADMIN_PASSWORD
from app.filters import (ALAN_ONEK, DEGER_EN_COK, DEGER_UZUNLUK, KISI_IZNI, STANDART_ALANLAR,
                         VERI_YETKISI_STANDART, alan_ifadesi, bosluk_kirp, kural_etki_metni, kural_suzgeci, sozluk,
                         veri_yetkisi_alani_mi)
from app import yetki_profili as YP
from app.services.tesis import boyut_acik, tesis_etiket_sql
from app.auth import (
    etkin_yetki,
    hash_password, verify_password, yeniden_ozet_gerekli, SAHTE_TUZ, SAHTE_OZET,
    create_session, delete_session, set_session_cookie,
    get_session_user, require_admin, kapsam_disi, OnizlemeSaltOkunur,
    denetim, yonetim_denetimi, istemci_ip, yerel_istek_mi,
    giris_kilitli_mi, giris_hakki_ayir, giris_hatasi_kaydet, giris_basarili, giris_hakki_iade, OzetMesgul,
    kilit_hatasi as _kilit_hatasi,
)

router = APIRouter()
# Tur 46-A: /api/users altındaki yönetici uçları (Mesaj 34 kullanıcı düzenleyicisi) — kullanıcı CRUD ile AYNI dosya
users_router = APIRouter()

# Çerez ayarları (SameSite, Secure, süre) yayın profilinden gelir: app/config.py
# (SECURE_COOKIES=1 ortam değişkeni hâlâ geçerli; denk.ini guvenli_cerez=evet de aynı işi görür)


def _sifre_dogru_mu(user, password: str) -> bool:
    """Tur 94-G A2: kullanıcı yoksa/pasifse de sahte tuzla aynı PBKDF2 — yanıt süresi hesabın varlığını sızdırmaz."""
    if user is None:
        verify_password(password, SAHTE_TUZ, SAHTE_OZET)
        return False
    return verify_password(password, user["salt"], user["password_hash"])


def _ozeti_yenile(user, password: str) -> None:
    """Tur 94-G A5: doğrulanmış eski (öneksiz 200 bin / düşük turlu) özet aynı satırda önekli güncel turla yeniden yazılır.
    Tuz korunur; WHERE eski özet — araya giren şifre değişikliğinin üstüne yazılmaz."""
    eski = user["password_hash"]
    if not yeniden_ozet_gerekli(eski):
        return
    try:
        _, yeni = hash_password(password, user["salt"])
    except OzetMesgul:                              # H1: sunucu yoğun — giriş düşmez, yenileme sonraki girişte
        return
    conn = get_db()
    try:
        conn.execute("UPDATE users SET password_hash=? WHERE id=? AND password_hash=?", (yeni, user["id"], eski))
        conn.commit()
    finally:
        conn.close()


@router.post("/login")
def login(body: dict, request: Request, response: Response):
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    if not username or not password:
        raise HTTPException(400, "Kullanıcı adı ve şifre gerekli")

    # Tur 94-C: kurulum tamamlanmadan tek hesap varsayılan şifreli yöneticidir — ağdaki başka bilgisayar onunla giremez
    from app.routers import kurulum as kurulum_r
    if not kurulum_r.kurulum_tamam_mi() and not yerel_istek_mi(request):
        denetim(request, "giris_basarisiz", username="(kurulum öncesi)", ok=False, detail={"sebep": "kurulum_oncesi_ag"})
        raise HTTPException(403, "Kurulum tamamlanmadan giriş yalnız programın kurulu olduğu bilgisayardan yapılır.")

    ip = istemci_ip(request)
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE username=? AND is_active=1", (username,)
    ).fetchone()
    # Başarısız denemede kullanıcı adı yalnız VAR OLAN bir hesapla eşleşirse kayda yazılır; değilse
    # "(bilinmeyen)" + uzunluk — şifre yanlışlıkla kullanıcı adı kutusuna yazılırsa kayda sızmasın.
    var_mi = user is not None or conn.execute(
        "SELECT 1 FROM users WHERE username=?", (username,)).fetchone() is not None
    conn.close()
    kayit_adi = username if var_mi else "(bilinmeyen)"
    ek = {} if var_mi else {"uzunluk": len(username)}

    # Hak şifre denetiminden ÖNCE atomik ayrılır; kilitliyken doğru şifre de denetlenmez.
    # Tur 94-G A4: bu bilgisayardan gelen istekte kullanıcı adı kilidi (ağdan doldurulabilen) uygulanmaz
    yerel = yerel_istek_mi(request)
    kalan, sebep, damga = giris_hakki_ayir(username, ip, yerel=yerel)
    if kalan:
        denetim(request, "giris_basarisiz", username=kayit_adi, ok=False,
                detail={"sebep": sebep, "kalan_saniye": kalan, **ek})
        raise _kilit_hatasi(kalan, sebep)

    # Tur 94-G A2: olmayan kullanıcıda da sahte tuzla aynı PBKDF2 (zamanlama hesabın varlığını sızdırmaz)
    try:
        dogru = _sifre_dogru_mu(user, password)
    except OzetMesgul:                              # H1: denetlenemedi — hak geri verilir, hata sayılmaz
        giris_hakki_iade(username, ip, damga)
        raise
    if not dogru:
        kilit = giris_hatasi_kaydet(username, ip, yerel=yerel)
        denetim(request, "giris_basarisiz", username=kayit_adi, ok=False,
                detail={"sebep": "hatali_bilgi", "kilitlendi": bool(kilit), "kilit": kilit, **ek})
        if kilit:
            raise _kilit_hatasi(giris_kilitli_mi(username, ip, yerel=yerel), kilit)
        raise HTTPException(401, "Kullanıcı adı veya şifre hatalı")

    giris_basarili(username, ip, damga)
    _ozeti_yenile(user, password)
    token = create_session(user["id"])
    set_session_cookie(response, token)
    denetim(request, "giris", user=dict(user),
            detail={"sifre_degismeli": bool(user["must_change_password"])})
    return {
        "ok": True, "username": user["username"], "role": user["role"],
        "must_change_password": bool(user["must_change_password"]),
    }


MIN_PASSWORD_LEN = 8


@router.post("/change-password")
def change_password(body: dict, request: Request, response: Response,
                    user: dict = Depends(get_session_user)):
    if user.get("onizleme_profil_id") is not None:
        raise OnizlemeSaltOkunur()
    old = body.get("old_password") or ""
    new = body.get("new_password") or ""
    sifre_kurali(new, eski=old)

    # Tur 94-G A3: eski şifre denemesi giriş kilidi sayaçlarına bağlı — çalınan oturumla şifre tahmini sınırsız değil
    ip, yerel = istemci_ip(request), yerel_istek_mi(request)
    kalan, sebep, damga = giris_hakki_ayir(user["username"], ip, yerel=yerel)
    if kalan:
        denetim(request, "sifre_degistir", user=user, ok=False, detail={"sebep": sebep, "kalan_saniye": kalan})
        raise _kilit_hatasi(kalan, sebep)
    conn = get_db()
    row = conn.execute("SELECT salt, password_hash FROM users WHERE id=?", (user["id"],)).fetchone()
    try:
        dogru = _sifre_dogru_mu(row, old)
    except OzetMesgul:
        conn.close()
        giris_hakki_iade(user["username"], ip, damga)
        raise
    if not dogru:
        conn.close()
        kilit = giris_hatasi_kaydet(user["username"], ip, yerel=yerel)
        denetim(request, "sifre_degistir", user=user, ok=False,
                detail={"sebep": "mevcut_sifre_hatali", "kilitlendi": bool(kilit), "kilit": kilit})
        if kilit:
            raise _kilit_hatasi(giris_kilitli_mi(user["username"], ip, yerel=yerel), kilit)
        raise HTTPException(401, "Mevcut şifre hatalı")
    giris_basarili(user["username"], ip, damga)
    try:
        salt, pw_hash = hash_password(new)
    except OzetMesgul:
        conn.close()
        raise
    conn.execute(
        "UPDATE users SET password_hash=?, salt=?, must_change_password=0 WHERE id=?",
        (pw_hash, salt, user["id"]),
    )
    # Eski şifreyle açılmış tüm oturumlar düşer; kullanıcıya taze oturum verilir
    conn.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
    conn.commit()
    conn.close()
    token = create_session(user["id"])
    set_session_cookie(response, token)
    denetim(request, "sifre_degistir", user=user)
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response, session_token: str = Cookie(None)):
    if session_token:
        try:
            kim = get_session_user(session_token)
        except HTTPException:
            kim = None
        delete_session(session_token)
        if kim:
            denetim(request, "cikis", user=kim)
    response.delete_cookie("session_token")
    return {"ok": True}


def _me_oturumu(session_token: str = Cookie(None), yokla: bool = Query(
        False, description="Oturum yoklaması (arayüz açılışı): oturum yok/geçersizse 401 yerine 200 "
                           "{\"girisli\": false} — başka bilgi yok. Oturum varsa yanıt yoklamasızla AYNI.")):
    """/me'nin oturum bağımlılığı (Tur 18E6). Kimlik kararı get_session_user'ın KENDİSİ — kural değişmez. Yalnız
    `?yokla=1` iken 401 (oturum yok/süresi dolmuş) → None; arayüz girişten önce her sayfada tarayıcı konsoluna beklenen
    401 hatası düşürmez. Başka her hata ve yoklamasız istek aynen (401 sözleşmesi korunur)."""
    try:
        return get_session_user(session_token)
    except HTTPException as e:
        if yokla and e.status_code == 401:
            return None
        raise


def _kisi_adi(uid) -> Optional[str]:
    if uid is None:
        return None
    from app.services.rapor_paylasim import gorunen_ad
    conn = get_db()
    try:
        return gorunen_ad(conn, uid) or None
    finally:
        conn.close()


def _tesis_kapsami_ciktisi(conn, kapsam, acik: bool) -> dict:
    """Tur 77: etkin tesis kapsamının /me ve /users biçimi. `tesisler` yalnız kapsamdaki kimlikler (Etkin'den, başka tesis adı
    girmez), etiket `tesis_etiket_sql`. Kısıtsızda (Yönetici dahil) liste boş, `tesis_sayisi` null: "tümü" bir sayı değildir.
    Kapı kapalıyken (`acik` false) etiket verilmez ama `tum_tesisler` ve `tesis_sayisi` gerçeği söyler: yetki kapıdan bağımsız."""
    if kapsam is None:
        return {"tum_tesisler": True, "tesisler": [], "tesis_sayisi": None, "tesis_atanmamis": False}
    ids = sorted(kapsam.ids)
    satirlar = [dict(r) for r in conn.execute(
        f"SELECT t.id AS tesis_id, t.company_id, {tesis_etiket_sql('t', 'c')} AS tesis FROM tesisler t "
        f"JOIN companies c ON c.id = t.company_id WHERE t.id IN ({','.join('?' * len(ids))}) "
        "ORDER BY c.code, t.tesis_kodu", ids)] if acik and ids else []
    return {"tum_tesisler": False, "tesisler": satirlar, "tesis_sayisi": len(ids),
            "tesis_atanmamis": bool(kapsam.atanmamis_firmalar)}


@router.get("/me")
def me(user: dict = Depends(_me_oturumu)):
    """`tum_firmalar` + `firmalar`: arayüzün firma filtresi listesi (yalnız izinli firmalar).
    Şifresini değiştirmesi gereken hesap firma adı da görmez (kırmızı çizgi 4).
    `?yokla=1` ve oturum yok → {"girisli": false} (bkz. _me_oturumu)."""
    if user is None:
        return {"girisli": False}
    user["must_change_password"] = bool(user.get("must_change_password"))
    if user["must_change_password"]:
        user["tum_firmalar"], user["firmalar"] = False, []
        user["tum_tesisler"], user["tesisler"] = False, []
        user.pop("onizleme_profil_id", None)
        user.pop("onizleme_kullanici_id", None)
        return user
    etkin = etkin_yetki(user)
    izinli = etkin.firmalar
    conn = get_db()
    try:
        rows = conn.execute("SELECT id, code, name FROM main.companies ORDER BY code, id").fetchall()
        yoneticiler = [r[0] for r in conn.execute(
            "SELECT u.username FROM main.users u JOIN main.access_profiles p ON p.id = u.profile_id "
            "WHERE p.builtin='yonetici' AND u.role='admin' AND u.is_active=1 ORDER BY u.username")]
    finally:
        conn.close()
    user["tum_firmalar"] = izinli is None
    user["firmalar"] = [dict(r) for r in rows if izinli is None or r["id"] in izinli]
    # Sütun bazlı veri yetkisi (Tur 5 F): kullanıcının KENDİ kuralları (süzgeç çubuğunda kilitli "yetki" çipi).
    # Kendi izinli değerleridir — başka değer/sayı içermez.
    conn = get_db()
    try:
        kurallar = etkin.kurallar
        user["veri_yetkisi"] = _kural_ciktisi(conn, kurallar)
        # Kural varken hiç görünmeyen kayıt türleri — ekran sessiz boşluk yerine "yetkiniz kapsamıyor" der
        # Tur 77: /me firma kapısından geçmez, bağlamda tesis yok: kapsam Etkin'den açıkça verilir
        user["veri_yetkisi_kapsam_disi"] = list(kapsam_disi(kurallar, tesis=etkin.tesisler))
        tesis = _tesis_kapsami_ciktisi(conn, etkin.tesisler, boyut_acik(conn))
    finally:
        conn.close()
    # Tur 32-A (Mesaj 22): menü ve kapsam çipi buradan kurulur. "Gizlendi" sayısı YOK.
    tip = next((d for a, d in kurallar if a == YP.SIPARIS_TIPI_ALANI), None)
    user["profil"] = {"id": etkin.profil_id, "ad": etkin.profil_adi, "tur": etkin.tur, "yonetici": etkin.yonetici}
    user["ekranlar"] = etkin.ekranlar
    user["ozel_anahtarlar"] = etkin.ozel_anahtarlar
    user.update(tesis)
    user["kapsam"] = {
        "tum_firmalar": izinli is None,
        "firmalar": [{"id": r["id"], "ad": r["name"]} for r in rows if izinli is not None and r["id"] in izinli],
        "tum_tesisler": tesis["tum_tesisler"], "tesisler": tesis["tesisler"],
        "tum_siparis_tipleri": tip is None,
        "siparis_tipleri": [v["value"] for k in user["veri_yetkisi"] if k["field"] == YP.SIPARIS_TIPI_ALANI
                            for v in k["values"]] if tip is not None else [],
        "ek_kurallar": [k for k in user["veri_yetkisi"] if k["field"] != YP.SIPARIS_TIPI_ALANI],
    }
    # 53-P6: "yalnız kendi". Tur 77: tüm firmalı, tesis kısıtlı kullanıcının çipi de görünür (bildirim alanı, kapsam hesabı değil)
    user["kapsam_kisitli"] = (izinli is not None or bool(kurallar) or etkin.siparis_kendi
                              or not tesis["tum_tesisler"])
    user["kapsam_surumu"] = etkin.surum()
    user["yonetici_adlari"] = yoneticiler
    # Tur 46-A (Mesaj 34): "Benim verilerim" — kullanıcının KENDİ satınalmacı adları (boş = tanımsız) + kişi izni.
    # Tur 47-L (KAPI kararı): kendi adları kişi izninden BAĞIMSIZ döner — kendi verisiyle süzmek başkasının kişi verisini
    # görmek değildir (sunucu kapısı: filters.kendi_adi_suzgeci_mi). Önizlemede (başka profilin gözü) eski kural: izinle.
    user["kisi_izni"] = KISI_IZNI in etkin.acik
    conn = get_db()
    try:
        # Tur 53-P5: satınalmacı adı anahtarı kapalıysa kendi adları da dönmez ("Benim verilerim" süzgeci yok)
        # Tur 60-B: kişi önizlemesinde önizlenen kişinin kendi adları (o kişinin gördüğü "Benim verilerim")
        kisi = etkin.onizleme_kullanici
        user["satinalmaci_adlari"] = (kullanici_satinalmaci_adlari(conn, kisi if kisi is not None else user["id"])
                                      if YP.satinalmaci_gorur(etkin.acik)
                                      and (user["kisi_izni"] or not etkin.onizleme or kisi is not None) else [])
    finally:
        conn.close()
    # Tur 53-P6 (S1=B): verilebilir yönetim izinleri — ETKİN değer (tam veri kapsamı yoksa false; ekranlar listesiyle aynı)
    user["yetki_devri"] = {k: k in etkin.acik for k in sorted(YP.YONETIM_DEVREDILIR)}
    # Tur 53-P7 (KAPI Ş2): içe aktarmada "Tümünü değiştir" (replace) kipi yalnız yöneticide — false ise kip kilitli
    from app.routers.import_ import tumunu_degistir_yetkili
    user["tumunu_degistir_izni"] = tumunu_degistir_yetkili(user)
    # Tur 53-P6 (S2=B): rolün sipariş kapsamı. durum: "tumu" | "kendi" | "ad_bagli_degil" (veri uçları 409 + neden).
    # Ad listesi DÖNMEZ (P5 ad gizlemesiyle çelişmesin; "Benim verilerim" adları `satinalmaci_adlari`'nda kalır)
    kendi = etkin.siparis_adlari()
    user["siparis_kapsami"] = {
        "secim": "tumu" if kendi is None else "kendi",
        "durum": "tumu" if kendi is None else ("kendi" if kendi else "ad_bagli_degil"),
        "neden": YP.ERP_ADI_BAGLI_DEGIL if kendi is not None and not kendi else None,
    }
    user["onizleme"] = ({"profil_id": etkin.profil_id, "profil_adi": etkin.profil_adi}
                        if user.get("onizleme_profil_id") is not None else None)
    if user["onizleme"] is not None and etkin.onizleme_kullanici is not None:
        # Tur 60-B: kişi önizlemesi — önizlenen kişi (görünen ad; yoksa kullanıcı adı). Profil önizlemesinin şekli aynı kalır
        user["onizleme"].update(kullanici_id=etkin.onizleme_kullanici, kullanici_adi=_kisi_adi(etkin.onizleme_kullanici))
    user.pop("onizleme_profil_id", None)
    user.pop("onizleme_kullanici_id", None)
    # Tur 94-C: örnek veri şeridi ({var, kendi_verisi}) + şirket adı (baskı başlığı, Ayarlar › Sistem)
    from app.services import ornek_veri as ornek_veri_svc
    from app.routers.kurulum import SIRKET_AYARI
    user["ornek_veri"] = ornek_veri_svc.durum()
    conn = get_db()
    try:
        r = conn.execute("SELECT value FROM settings WHERE key=?", (SIRKET_AYARI,)).fetchone()
    finally:
        conn.close()
    user["sirket_adi"] = (r[0] or None) if r else None
    return user


# ── Sütun bazlı veri yetkisi (Tur 5 F) ───────────────────────────────────────
KURAL_EN_COK = 20


def _alan_etiketi(conn, alan: str) -> str:
    if alan.startswith(ALAN_ONEK):
        r = conn.execute("SELECT label FROM main.field_registry WHERE key=?", (alan[len(ALAN_ONEK):],)).fetchone()
        return r[0] if r else alan[len(ALAN_ONEK):]
    return STANDART_ALANLAR[alan]["label"] if alan in STANDART_ALANLAR else alan


def _kural_ciktisi(conn, kurallar) -> list:
    sz = sozluk(conn)
    return [{"field": a, "label": _alan_etiketi(conn, a),
             "values": [{"value": v, "label": sz.get(a, {}).get(v, v)} for v in d]} for a, d in kurallar]


def _kurallari_dogrula(conn, body, mevcut=None) -> list:
    """{"kurallar": [{"field": .., "values": [..]}]} → [(alan, [değer…])]. Anahtar AÇIKÇA gönderilmeli (kısmi
    gövde kuralları sessizce silmesin); boş liste = kural yok. Değer listesi boş kural 400 (kaydedilemez).
    `mevcut` {alan: {değer…}} (Tur 32-C): bugün doğrulanamayan alan (göçten aynen taşınmış, ör. silinmiş serbest alan)
    yalnız ZATEN kayıtlıysa ve değerleri kayıtlı değerlerin alt kümesiyse kabul edilir — korunur ya da daralır; yeni
    bilinmeyen alan ya da o alana yeni değer 400."""
    if not isinstance(body, dict) or "kurallar" not in body or not isinstance(body["kurallar"], list):
        raise HTTPException(400, "Gövdede 'kurallar' listesi açıkça gönderilmeli (boş liste = kural yok)")
    kurallar = body["kurallar"]
    if len(kurallar) > KURAL_EN_COK:
        raise HTTPException(400, f"En çok {KURAL_EN_COK} kural")
    out, gorulen = [], set()
    for k in kurallar:
        if not isinstance(k, dict) or not isinstance(k.get("field"), str) or not isinstance(k.get("values"), list):
            raise HTTPException(400, "Kural biçimi: {field: alan, values: [değer…]}")
        alan = k["field"]
        gecerli = veri_yetkisi_alani_mi(alan)
        if gecerli and alan.startswith(ALAN_ONEK):
            r = conn.execute("SELECT entity FROM main.field_registry WHERE key=?", (alan[len(ALAN_ONEK):],)).fetchone()
            gecerli = r is not None and r[0] == "purchase_orders"
        korunan = None if gecerli else (mevcut or {}).get(alan)
        if not gecerli and korunan is None:
            raise HTTPException(400, "Bu alana veri yetkisi kuralı konamaz")
        if alan in gorulen:
            raise HTTPException(400, "Aynı alan iki kez")
        gorulen.add(alan)
        degerler = []
        for v in k["values"]:
            if not isinstance(v, str):
                raise HTTPException(400, "Değerler metin olmalı")
            v = bosluk_kirp(v)
            if not v or len(v) > DEGER_UZUNLUK or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in v):
                raise HTTPException(400, "Değer boş, çok uzun ya da geçersiz karakterli")
            if v not in degerler:
                degerler.append(v)
        if not degerler:
            raise HTTPException(400, "Kuralda en az bir değer seçilmeli")
        if korunan is not None and not set(degerler) <= set(korunan):
            raise HTTPException(400, "Doğrulanamayan alandaki eski kurala yeni değer eklenemez (yalnız korunur/daralır)")
        if len(degerler) > DEGER_EN_COK:
            raise HTTPException(400, f"Bir kuralda en çok {DEGER_EN_COK} değer")
        out.append((alan, degerler))
    return out


def _hedef(conn, uid: int):
    t = conn.execute("SELECT id, username, role FROM users WHERE id=?", (uid,)).fetchone()
    if not t:
        raise HTTPException(404, "Kullanıcı bulunamadı")
    return t


@router.get("/veri-yetkisi/alanlar")
def veri_yetkisi_alanlari(_=Depends(require_admin)):
    """Kural konabilecek alanlar (değeri olan sipariş metin alanları + sipariş serbest alanları) ve değerleri
    (tüm veri — yönetici kapsamı; sözlük adıyla). Değeri olmayan alan listelenmez."""
    conn = get_db()
    try:
        sz = sozluk(conn)
        alanlar = list(VERI_YETKISI_STANDART) + [
            ALAN_ONEK + r[0] for r in conn.execute(
                "SELECT key FROM main.field_registry WHERE entity='purchase_orders' ORDER BY rowid")]
        out = []
        for a in alanlar:
            if not veri_yetkisi_alani_mi(a):
                continue
            e, xp = alan_ifadesi(kural_suzgeci(a))
            rows = conn.execute(f"SELECT {e} AS v, COUNT(*) AS n FROM purchase_orders po GROUP BY v", xp).fetchall()
            dolu = sorted(((r["v"], r["n"]) for r in rows if r["v"] is not None), key=lambda t: (-t[1], str(t[0])))
            bos = next((r["n"] for r in rows if r["v"] is None), 0)
            if not dolu:
                continue
            etiket = _alan_etiketi(conn, a)
            # `etki` (Tur 49-Y2): kural hangi ekranları etkiler — tek satır ipucu (filters.KURAL_TABLO_ALANLARI)
            out.append({"field": a, "label": etiket, "empty": bos, "etki": kural_etki_metni(a, etiket),
                        "values": [{"value": str(v), "label": sz.get(a, {}).get(str(v), str(v)), "count": n}
                                   for v, n in dolu[:2000]], "truncated": len(dolu) > 2000})
        toplam = conn.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0]
    finally:
        conn.close()
    return {"fields": out, "total_orders": toplam,
            "basis": {"rule": "yalniz siparis duzeyindeki metin alanlari (firma kodu firma yetkisidir); sayilar tum "
                              "veride siparis sayisi; bos = alani bos siparis (kisitli kullaniciya gorunmez)"}}


class _islem:
    """BEGIN IMMEDIATE … COMMIT (hata → ROLLBACK) — profil yazımları tek işlemde."""
    def __enter__(self):
        self.conn = get_db()
        self.conn.isolation_level = None
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, et, ev, tb):
        try:
            if et is None:
                self.conn.execute("COMMIT")
            elif self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
        finally:
            self.conn.close()
        return False


# ── Kullanıcı yönetimi (admin) ────────────────────────────────────────────────

@router.get("/users")
def list_users(user: dict = Depends(require_admin)):
    conn = get_db()
    rows = conn.execute(
        "SELECT id, username, display_name, role, is_active, created_at, satinalmaci_adlari FROM users ORDER BY id"
    ).fetchall()
    out = []
    try:
        tesis_acik = boyut_acik(conn)
        for r in rows:
            d = dict(r)
            # Tur 32-A: alanlar PROFİLDEN türer (geri uyum: all_companies/firmalar/veri_yetkisi aynı anlamda kalır)
            e = YP.kullanici_etkin(conn, d["id"])
            d["all_companies"] = e.firmalar is None
            d["firmalar"] = sorted(e.firmalar or ())
            d.update(_tesis_kapsami_ciktisi(conn, e.tesisler, tesis_acik))     # Tur 77: Yönetici tüm tesis
            d["veri_yetkisi"] = _kural_ciktisi(conn, e.kurallar)
            d["profil"] = {"id": e.profil_id, "ad": e.profil_adi, "tur": e.tur, "yonetici": e.yonetici}
            # Tur 46-A: satınalmacı adları (boş liste = tanımsız) + kişi bazlı veri izni (liste sütunu)
            d["satinalmaci_adlari"] = satinalmaci_adlari_oku(d["satinalmaci_adlari"])
            d["kisi_izni"] = KISI_IZNI in e.acik
            out.append(d)
    finally:
        conn.close()
    return out


GORUNEN_AD_EN_COK = 80


# Görünmez görünen "harf"ler (kategori L/S ama ekranda boş): Hangul dolgu, Braille boş hücresi (DENETIM-KUCUK1 B2)
_GORUNMEZ_HARF = frozenset("ᅟᅠㅤﾠ⠀")


def _ad_anahtari(v: str) -> str:
    """Taklit karşılaştırması: NFKC + casefold + boşluk sadeleştirme."""
    return " ".join(unicodedata.normalize("NFKC", v).casefold().split())


def _yazi_sistemleri(v: str) -> set:
    return {unicodedata.name(ch, "").split(" ")[0] for ch in v if unicodedata.category(ch).startswith("L")}


def gorunen_ad_dogrula(v, haric_uid=None):
    """Görünen ad (users.display_name): metin, kırpılır; boş → None (kullanıcı adı görünür); ≤80 karakter; kontrol/biçim
    karakteri (satır sonu, sıfır genişlik, yön çevirici) yok — başka kullanıcının ekranında başka ad gibi görünmesin.
    DENETIM-KUCUK1: görünmez "harf" ve normal boşluk dışı ayırıcı yok, en az bir harf/rakam; Latin/Kiril/Yunan karışık ad
    yok ("аdmin" taklidi); başka kullanıcının görünen adı ya da kullanıcı adıyla (NFKC + büyük/küçük harf duyarsız) aynı olamaz."""
    if v is None:
        return None
    if not isinstance(v, str):
        raise HTTPException(400, "'display_name' metin olmalı")
    v = v.strip()
    if not v:
        return None
    if len(v) > GORUNEN_AD_EN_COK:
        raise HTTPException(400, f"Görünen ad en çok {GORUNEN_AD_EN_COK} karakter olabilir")
    if any(unicodedata.category(ch).startswith("C") or ch in _GORUNMEZ_HARF
           or (unicodedata.category(ch).startswith("Z") and ch != " ") for ch in v):
        raise HTTPException(400, "Görünen ad görünmeyen/kontrol karakteri içeremez")
    if not any(unicodedata.category(ch)[0] in "LN" and ch not in _GORUNMEZ_HARF for ch in v):
        raise HTTPException(400, "Görünen ad en az bir harf ya da rakam içermeli")
    if len(_yazi_sistemleri(v) & {"LATIN", "CYRILLIC", "GREEK"}) > 1:
        raise HTTPException(400, "Görünen ad farklı alfabelerden harfleri karıştıramaz")
    anahtar = _ad_anahtari(v)
    conn = get_db()
    try:
        for r in conn.execute("SELECT id, username, display_name FROM users"):
            if haric_uid is not None and r["id"] == haric_uid:
                continue
            if anahtar in {_ad_anahtari(r["username"] or ""), _ad_anahtari(r["display_name"] or "")}:
                raise HTTPException(400, "Bu görünen ad başka bir kullanıcının adıyla aynı; ayırt edilebilir bir ad girin")
    finally:
        conn.close()
    return v


# ── Satınalmacı adları (Tur 46-A, Mesaj 34 "Benim verilerim"; şema karar 2026-10-09) ─────────────────────────────
# users.satinalmaci_adlari = JSON liste (NULL = tanımsız). Değer süzgeçle AYNI normalleştirmeyle saklanır (boşluk kümesi
# filters.bosluk_kirp) → `f=satinalmaci:<ad>` dökümdeki değerle birebir eşleşir. Bir ad = bir kullanıcı (KAPI kararı):
# başkasına bağlı ad → 409 + bağlı kullanıcının görünen adı. Kontrol yazmayla AYNI işlemde (BEGIN IMMEDIATE) tekrarlanır.
SATINALMACI_AD_EN_COK = 20


def satinalmaci_adlari_oku(ham) -> list:
    """Saklanan JSON → ad listesi (bozuk/NULL → boş liste = tanımsız)."""
    try:
        v = json.loads(ham) if ham else []
    except (TypeError, ValueError):
        return []
    return [x for x in v if isinstance(x, str) and x] if isinstance(v, list) else []


def kullanici_satinalmaci_adlari(conn, uid: int) -> list:
    r = conn.execute("SELECT satinalmaci_adlari FROM main.users WHERE id = ?", (uid,)).fetchone()
    return satinalmaci_adlari_oku(r[0]) if r else []


def satinalmaci_adlari_dogrula(v) -> list:
    """Gelen liste → normalleşmiş (bosluk_kirp), tekrarsız, sıralı liste. Boş liste = tanımsız."""
    if v is None:
        return []
    if not isinstance(v, list) or any(not isinstance(x, str) for x in v):
        raise HTTPException(400, "'satinalmaci_adlari' metin listesi olmalı")
    out: list = []
    for x in v:
        x = bosluk_kirp(x)
        if not x:
            continue
        if len(x) > DEGER_UZUNLUK:
            raise HTTPException(400, f"Satınalmacı adı en çok {DEGER_UZUNLUK} karakter olabilir")
        if any(unicodedata.category(ch).startswith("C") for ch in x):
            raise HTTPException(400, "Satınalmacı adı görünmeyen/kontrol karakteri içeremez")
        if x not in out:
            out.append(x)
    if len(out) > SATINALMACI_AD_EN_COK:
        raise HTTPException(400, f"Bir kullanıcıya en çok {SATINALMACI_AD_EN_COK} satınalmacı adı bağlanabilir")
    return out


def satinalmaci_baglari(conn) -> dict:
    """{ad: (kullanıcı kimliği, görünen ad)} — tüm kullanıcıların bağlı adları."""
    out: dict = {}
    for r in conn.execute("SELECT id, username, display_name, satinalmaci_adlari FROM main.users "
                          "WHERE satinalmaci_adlari IS NOT NULL ORDER BY id"):
        gorunen = (r["display_name"] or "").strip() or r["username"]
        for a in satinalmaci_adlari_oku(r["satinalmaci_adlari"]):
            out.setdefault(a, (r["id"], gorunen))
    return out


def satinalmaci_cakismasi(conn, adlar, uid: Optional[int]) -> None:
    """Ad başka kullanıcıya bağlıysa 409 (hangi kullanıcı yazılır)."""
    baglar = satinalmaci_baglari(conn)
    for a in adlar:
        b = baglar.get(a)
        if b is not None and b[0] != uid:
            raise HTTPException(409, f"“{a}” adı {b[1]} kullanıcısına bağlı — bir satınalmacı adı yalnız bir "
                                     "kullanıcıya bağlanır")


def _adlar_json(adlar: list):
    return json.dumps(adlar, ensure_ascii=False) if adlar else None


@users_router.get("/satinalmaci-adlari")
def satinalmaci_adlari_listesi(year: Optional[int] = None, company_id: Optional[int] = None,
                               _=Depends(require_admin)):
    """Ayarlar › Kullanıcılar düzenleyicisinin ad listesi (yalnız yönetici; kişi izninden bağımsız — editör için):
    dökümdeki satınalmacı adları (süzgeçle AYNI ifade: filters @satinalmaci = ekip/hesap.BUYER_SQL + boşluk kırpma),
    sipariş sayısı (firma/yıl kapsamı; alan süzgeçleri uygulanmaz) ve bağlı kullanıcı (varsa)."""
    from app.filters import AlanSuzgeci, po_filter
    conn = get_db()
    try:
        e, xp = alan_ifadesi(AlanSuzgeci("satinalmaci", (), False, "siparis"))
        flt, fp = po_filter(year, company_id, alanlar=())
        rows = conn.execute(f"SELECT v, COUNT(*) AS n FROM (SELECT {e} AS v FROM purchase_orders po WHERE 1=1 {flt}) "
                            "WHERE v IS NOT NULL GROUP BY v ORDER BY n DESC, v", xp + fp).fetchall()
        baglar = satinalmaci_baglari(conn)
    finally:
        conn.close()
    adlar = [{"ad": r["v"], "siparis": r["n"],
              "bagli": ({"id": baglar[r["v"]][0], "ad": baglar[r["v"]][1]} if r["v"] in baglar else None)}
             for r in rows]
    gorulen = {a["ad"] for a in adlar}
    # Bağlı ama bu kapsamda siparişi olmayan ad da listelenir (0) — düzenleyicide sessizce kaybolmaz
    adlar += [{"ad": a, "siparis": 0, "bagli": {"id": b[0], "ad": b[1]}} for a, b in sorted(baglar.items())
              if a not in gorulen]
    return {"adlar": adlar, "basis": {"period": {"year": year, "company_id": company_id},
                                      "rule": "ad = siparisin satinalmaci degeri (suzgecle ayni ifade); "
                                              "siparis sayisi firma/yil kapsaminda"}}


def sifre_kurali(sifre: str, eski: str = None):
    """Tek şifre kuralı: kullanıcının kendi değişimi, yeni kullanıcı ve yönetici sıfırlaması aynı."""
    if len(sifre or "") < MIN_PASSWORD_LEN:
        raise HTTPException(400, f"Şifre en az {MIN_PASSWORD_LEN} karakter olmalı")
    if sifre == DEFAULT_ADMIN_PASSWORD or (eski is not None and sifre == eski):
        raise HTTPException(400, "Yeni şifre eskisiyle veya varsayılan şifreyle aynı olamaz")
    if sifre.casefold() in YAYGIN_SIFRELER:
        raise HTTPException(400, "Bu şifre çok yaygın; tahmin edilmesi zor bir şifre seçin")


# Tur 94-G A5: ilk denenecek yaygın şifreler (en az 8 karakter olanlar; casefold ile karşılaştırılır)
YAYGIN_SIFRELER = frozenset({
    "12345678", "123456789", "1234567890", "87654321", "11111111", "00000000", "12341234", "123123123",
    "password", "password1", "password123", "qwerty123", "qwertyui", "1q2w3e4r", "1qaz2wsx", "abc12345",
    "abcd1234", "asdf1234", "iloveyou", "sifre123", "şifre123", "sifre1234", "parola123", "admin1234",
})


@router.post("/users")
def create_user(body: dict, request: Request, user: dict = Depends(require_admin)):
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    role     = body.get("role", "viewer")
    if not username or not password:
        raise HTTPException(400, "Kullanıcı adı ve şifre gerekli")
    if role not in ("admin", "viewer"):
        raise HTTPException(400, "Rol 'admin' veya 'viewer' olmalı")
    sifre_kurali(password)
    gorunen = gorunen_ad_dogrula(body.get("display_name"))
    adlar = satinalmaci_adlari_dogrula(body.get("satinalmaci_adlari"))
    if adlar:
        conn = get_db()
        try:
            satinalmaci_cakismasi(conn, adlar, None)
        finally:
            conn.close()
    # Tur 32-A: profil verilirse rol ondan türer (Yönetici ⇔ admin). Verilmezse eski davranış: admin → Yönetici;
    # izleyici → firmasız özel kapsam (bugünkü "yeni izleyici hiçbir firmayı görmez" kuralı; daralmaz/genişlemez).
    pid = body.get("profile_id")
    if pid is not None:
        if isinstance(pid, bool) or not isinstance(pid, int):
            raise HTTPException(400, "'profile_id' tamsayı olmalı")
        conn = get_db()
        try:
            p = YP.profil_satiri(conn, pid)
        finally:
            conn.close()
        if p is None or p["builtin"] == "ozel":
            raise HTTPException(400, "Profil bulunamadı")
        role = "admin" if p["builtin"] == "yonetici" else "viewer"

    with yonetim_denetimi(request, "kullanici_ekle", user=user, target=username,
                          detail={"rol": role, "profil_id": pid, "gorunen_ad": gorunen,
                                  "satinalmaci_adlari": adlar}):
        salt, pw_hash = hash_password(password)
        try:
            with _islem() as conn:
                if adlar:
                    satinalmaci_cakismasi(conn, adlar, None)        # yazmayla aynı işlemde (yarış)
                cur = conn.execute(
                    "INSERT INTO users(username, password_hash, salt, role, must_change_password, display_name, "
                    "satinalmaci_adlari) VALUES(?,?,?,?,1,?,?)",
                    (username, pw_hash, salt, role, gorunen, _adlar_json(adlar)),
                )
                uid = cur.lastrowid
                if pid is None:
                    pid = (YP.yerlesik_id(conn, "yonetici") if role == "admin" else
                           YP.ozel_profil_olustur(conn, username, False, (), (),
                                                  YP.profil_acik(conn, YP.yerlesik_id(conn, "izleyici"))))
                conn.execute("UPDATE users SET profile_id=? WHERE id=?", (pid, uid))
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(409, "Bu kullanıcı adı zaten kullanımda")
    return {"ok": True}


def son_aktif_yonetici(conn, uid: int) -> bool:
    """uid aktif bir yöneticiyse ve başka aktif yönetici YOKSA True — bu hesap kilitlenirse sistem yönetilemez."""
    row = conn.execute("SELECT role, is_active FROM users WHERE id=?", (uid,)).fetchone()
    if not row or row["role"] != "admin" or not row["is_active"]:
        return False
    diger = conn.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND is_active=1 AND id<>?",
                         (uid,)).fetchone()[0]
    return diger == 0


SON_YONETICI_MESAJ = ("Son aktif yönetici hesabı kilitlenemez — önce başka bir yöneticiyi etkinleştirin "
                      "(şifre sıfırlama, pasifleştirme, rol düşürme ve silme kapalı)")


@router.put("/users/{uid}")
def update_user(uid: int, body: dict, request: Request, current: dict = Depends(require_admin)):
    conn = get_db()
    target = conn.execute("SELECT id, username, role, display_name, satinalmaci_adlari FROM users WHERE id=?",
                          (uid,)).fetchone()
    conn.close()
    if not target:
        raise HTTPException(404, "Kullanıcı bulunamadı")

    # Önce doğrula (hiçbir şey yazılmadan), sonra denetim kaydı, sonra yaz
    sifre = body.get("password")
    rol_degisir = bool(body.get("role")) and body["role"] != target["role"]
    if sifre:
        sifre_kurali(sifre)
    # Görünen ad: yönetici herkesinkini (kendisininki dahil) değiştirir — kilit/yetki etkisi yok, yalnız gösterim
    ad_degisir = "display_name" in body
    yeni_gorunen = gorunen_ad_dogrula(body.get("display_name"), haric_uid=uid) if ad_degisir else None
    # Tur 46-A: satınalmacı adları — normalleştir, başkasına bağlı ad → 409 (yazmadan önce ve yazmayla aynı işlemde)
    sa_degisir = "satinalmaci_adlari" in body
    yeni_adlar = satinalmaci_adlari_dogrula(body.get("satinalmaci_adlari")) if sa_degisir else []
    if yeni_adlar:
        conn = get_db()
        try:
            satinalmaci_cakismasi(conn, yeni_adlar, uid)
        finally:
            conn.close()
    # Rol yalnız bilinen değerlerden biri olabilir (keyfi rol yazılıyordu — Tur 3 ajan bulgusu)
    if body.get("role") is not None and body["role"] not in ("admin", "viewer"):
        raise HTTPException(400, "Rol 'admin' veya 'viewer' olmalı")
    if rol_degisir and uid == current["id"] and body["role"] != "admin":
        raise HTTPException(400, "Kendi rolünüzü değiştiremezsiniz")
    # Tur 32-C (DENETIM-32A bulgu 1): rol düşürmede hedef profil — açık `profile_id` (Yönetici / başkasının özeli
    # olamaz) ya da yeni kullanıcıyla AYNI güvenli varsayılan (firmasız özel kapsam). Yerleşik İzleyici (TÜM firmalar)
    # varsayılan DEĞİL: kısıtlı izleyici → yönetici → izleyici yolu kapsamı sessizce genişletiyordu.
    dusus_pid = body.get("profile_id")
    if dusus_pid is not None:
        if not (rol_degisir and body["role"] == "viewer"):
            raise HTTPException(400, "'profile_id' yalnız rol izleyiciye düşürülürken verilir")
        if isinstance(dusus_pid, bool) or not isinstance(dusus_pid, int):
            raise HTTPException(400, "'profile_id' tamsayı olmalı")
        conn = get_db()
        try:
            p = YP.profil_satiri(conn, dusus_pid)
        finally:
            conn.close()
        if p is None or p["builtin"] in ("ozel", "yonetici"):
            raise HTTPException(400, "Profil bulunamadı ya da izleyiciye atanamaz")
    if "is_active" in body and uid == current["id"]:
        raise HTTPException(400, "Kendi hesabınızı devre dışı bırakamazsınız")
    # Kendine geçici şifre: sunucu tüm oturumları siler ve must_change_password koyar → yönetici yeni
    # şifreyi göremeden dışarı düşer; tek yöneticiyse sistem kilitlenir (Tur 4 M2-b denetim B1).
    if (sifre or "must_change_password" in body) and uid == current["id"]:
        raise HTTPException(400, "Kendi hesabınıza geçici şifre veremezsiniz — kendi şifrenizi kullanıcı "
                                 "menüsündeki “Şifremi değiştir” ile (mevcut şifrenizle) değiştirin")
    aktif = None
    if "is_active" in body:
        try:
            aktif = int(body["is_active"])
        except (TypeError, ValueError):
            aktif = None
        if aktif not in (0, 1) or isinstance(body["is_active"], float):
            raise HTTPException(400, "'is_active' 0 ya da 1 olmalı")
    kilitler = bool(sifre) or (rol_degisir and body["role"] != "admin") or aktif == 0
    # Hızlı ret (denetim kaydı açılmadan). ASIL kontrol aşağıda, yazmayla AYNI işlemde (yarış: denetim Y1).
    if kilitler:
        conn = get_db()
        try:
            son = son_aktif_yonetici(conn, uid)
        finally:
            conn.close()
        if son:
            raise HTTPException(400, SON_YONETICI_MESAJ)

    with ExitStack() as kayitlar:
        ad = target["username"]
        if sifre:
            kayitlar.enter_context(yonetim_denetimi(request, "kullanici_sifre_sifirla", user=current, target=ad))
        if rol_degisir:
            kayitlar.enter_context(yonetim_denetimi(request, "kullanici_rol", user=current, target=ad,
                                                    detail={"eski": target["role"], "yeni": body["role"]}))
        if aktif is not None:
            kayitlar.enter_context(yonetim_denetimi(request, "kullanici_durum", user=current, target=ad,
                                                    detail={"aktif": bool(aktif)}))
        if ad_degisir:
            kayitlar.enter_context(yonetim_denetimi(request, "kullanici_gorunen_ad", user=current, target=ad,
                                                    detail={"eski": target["display_name"], "yeni": yeni_gorunen}))
        if sa_degisir:
            kayitlar.enter_context(yonetim_denetimi(
                request, "kullanici_satinalmaci_adlari", user=current, target=ad,
                detail={"eski": satinalmaci_adlari_oku(target["satinalmaci_adlari"]), "yeni": yeni_adlar}))
        conn = get_db()
        conn.isolation_level = None
        try:
            # BEGIN IMMEDIATE: yazma kilidi kontrolden ÖNCE alınır → eşzamanlı ikinci istek bu işlem bitene
            # kadar bekler ve kontrolü güncel veriyle yapar (iki yönetici birbirini düşüremez).
            conn.execute("BEGIN IMMEDIATE")
            if kilitler and son_aktif_yonetici(conn, uid):
                conn.execute("ROLLBACK")
                raise HTTPException(400, SON_YONETICI_MESAJ)
            if sifre:
                salt, pw_hash = hash_password(sifre)
                # Admin'in verdiği şifre geçicidir: kullanıcı ilk girişte değiştirir
                conn.execute(
                    "UPDATE users SET password_hash=?, salt=?, must_change_password=1 WHERE id=?",
                    (pw_hash, salt, uid),
                )
                conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
            if rol_degisir:
                # Tur 32-A/32-C: rol profilden türer — admin → Yönetici; izleyici → açık profile_id ya da yeni
                # kullanıcının varsayılanı (firmasız özel kapsam, İzleyici ekranları). Kapsam genişlemez.
                if body["role"] == "admin":
                    yeni_pid = YP.yerlesik_id(conn, "yonetici")
                elif dusus_pid is not None:
                    p = YP.profil_satiri(conn, dusus_pid)
                    if p is None or p["builtin"] in ("ozel", "yonetici"):
                        conn.execute("ROLLBACK")
                        raise HTTPException(400, "Profil bulunamadı ya da izleyiciye atanamaz")
                    yeni_pid = dusus_pid
                else:
                    yeni_pid = YP.ozel_profil_olustur(conn, ad, False, (), (),
                                                      YP.profil_acik(conn, YP.yerlesik_id(conn, "izleyici")))
                conn.execute("UPDATE users SET role=?, profile_id=? WHERE id=?", (body["role"], yeni_pid, uid))
                YP.yetimleri_sil(conn)
            if aktif is not None:
                conn.execute("UPDATE users SET is_active=? WHERE id=?", (aktif, uid))
            if ad_degisir:
                conn.execute("UPDATE users SET display_name=? WHERE id=?", (yeni_gorunen, uid))
            if sa_degisir:
                if yeni_adlar:
                    try:
                        satinalmaci_cakismasi(conn, yeni_adlar, uid)
                    except HTTPException:
                        conn.execute("ROLLBACK")
                        raise
                conn.execute("UPDATE users SET satinalmaci_adlari=? WHERE id=?", (_adlar_json(yeni_adlar), uid))
            conn.execute("COMMIT")
        except HTTPException:
            raise
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
    return {"ok": True}


@router.delete("/users/{uid}")
def delete_user(uid: int, request: Request, current: dict = Depends(require_admin)):
    if uid == current["id"]:
        raise HTTPException(400, "Kendi hesabınızı silemezsiniz")
    conn = get_db()
    try:
        row = conn.execute("SELECT username FROM users WHERE id=?", (uid,)).fetchone()
        son = bool(row) and son_aktif_yonetici(conn, uid)
    finally:
        conn.close()
    if not row:
        return {"ok": True}
    if son:
        raise HTTPException(400, SON_YONETICI_MESAJ)
    with yonetim_denetimi(request, "kullanici_sil", user=current, target=row["username"]):
        conn = get_db()
        conn.isolation_level = None
        try:
            conn.execute("BEGIN IMMEDIATE")        # kontrol + silme tek işlemde (yarış: denetim Y1)
            if son_aktif_yonetici(conn, uid):
                conn.execute("ROLLBACK")
                raise HTTPException(400, SON_YONETICI_MESAJ)
            conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
            conn.execute("DELETE FROM users WHERE id=?", (uid,))
            YP.yetimleri_sil(conn)
            conn.execute("COMMIT")
        except HTTPException:
            raise
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
    return {"ok": True}
