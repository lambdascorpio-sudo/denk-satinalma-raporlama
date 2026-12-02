"""Yetki profilleri uçları (Tur 32-A · Mesaj 22) — sözleşme: docs/YETKI-API.md. Model: app/yetki_profili.py.

Hepsi /api/auth altında. Yönetim uçları yalnız Yönetici (require_admin; önizlemede kapalı). Her değişiklik denetim
kaydına (audit_log) yazılır — yazılamazsa işlem YAPILMAZ (yonetim_denetimi, fail-closed). Değişiklik bir sonraki
istekte geçerli (oturum kapatılmaz; /me `kapsam_surumu` değişir)."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from app import yetki_profili as YP
from app.auth import (denetim, etkin_yetki, get_current_user, get_session_user, onizleme_baslat, onizleme_bitir,
                      require_admin, yonetim_denetimi)
from app.database import TesisKapsami, gecici_kapsam, get_db
from app.filters import alan_ifadesi, kural_suzgeci, sozluk
from app.routers.auth import (SON_YONETICI_MESAJ, _hedef, _islem, _kural_ciktisi, _kurallari_dogrula,
                              son_aktif_yonetici)
from app.services.tesis import boyut_acik, etiket_sozlugu, tesis_alanlari

router = APIRouter()

AD_EN_UZUN, ACIKLAMA_EN_UZUN = 80, 300
YERLESIK_DUZENLENMEZ = "Yerleşik profil düzenlenmez ve silinmez — kopyalayıp düzenleyin"


# ── Çıktı ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _gorunur_toplam() -> int:
    """Profil listesindeki "N / toplam ekran" GİZLİ ekranı (YP.GIZLI_EKRANLAR) saymaz (Tur 37-L; Mesaj 26 karar 3)."""
    return len([k for k in YP.EKRAN_ANAHTARLARI if k not in YP.GIZLI_EKRANLAR])


def _gorunur_sayi(ekranlar) -> int:
    """Açık ekran sayısı — katalogdaki, gizli olmayan anahtarlar (liste ve kapsam önizlemesi aynı kural; Tur 37-M)."""
    return len({k for k in ekranlar if k in YP.EKRAN_ANAHTARLARI and k not in YP.GIZLI_EKRANLAR})


def _cikti(conn, p, kullanicilar: Dict[int, List[str]]) -> Dict[str, Any]:
    e = YP.profil_etkin(conn, p["id"])
    adlar = {r[0]: r[1] for r in conn.execute("SELECT id, name FROM main.companies")}
    kurallar = _kural_ciktisi(conn, e.kurallar)
    kul = kullanicilar.get(p["id"], [])
    yerlesik = p["builtin"] in ("yonetici", "izleyici")
    tesis_ayari = {"tum": True, "tesisler": [], "firmalar": []} if e.yonetici else YP.tesis_ayari_oku(conn, p["id"])
    # Tur 77: etiket sunucunun (arayüz `ad` birleştirmez); kapı kapalıyken `tesis` None, `ad` kalır
    sozluk = etiket_sozlugu(conn) if tesis_ayari["tesisler"] else {}
    tesisler = [{**t, **tesis_alanlari(sozluk, t["id"])} for t in tesis_ayari["tesisler"]]
    return {
        "id": p["id"], "ad": p["name"], "aciklama": p["description"], "tur": YP._tur(p["builtin"]),
        "yerlesik": p["builtin"], "yonetici": e.yonetici, "duzenlenebilir": not yerlesik,
        "silinebilir": not yerlesik and not kul, "kullanici_sayisi": len(kul), "kullanicilar": kul,
        "tum_firmalar": e.firmalar is None,
        "firmalar": [{"id": i, "ad": adlar.get(i)} for i in sorted(e.firmalar or ())],
        # Tur 77: kayıtlı ayar (derlenmiş kapsam değil). tesisler: {id, ad, company_id, tesis_id, tesis}; tesis_firmalari: {company_id, tum, atanmamis}
        "tum_tesisler": tesis_ayari["tum"], "tesisler": tesisler, "tesis_firmalari": tesis_ayari["firmalar"],
        # Kapsam metni ("3 tesis"): derlenmiş kapsamdan (firma tümü satırı dahil, izinli firmalarla kesişim); kısıtsızda null
        "tesis_sayisi": None if e.tesisler is None else len(e.tesisler.ids),
        "tesis_atanmamis": e.tesisler is not None and bool(e.tesisler.atanmamis_firmalar),
        "tum_siparis_tipleri": not any(k["field"] == YP.SIPARIS_TIPI_ALANI for k in kurallar),
        "siparis_tipleri": [v["value"] for k in kurallar if k["field"] == YP.SIPARIS_TIPI_ALANI for v in k["values"]],
        "kurallar": kurallar, "ekranlar": e.ekranlar, "ozel_anahtarlar": e.ozel_anahtarlar,
        # Tur 53-P6 (S2=B): "tumu" | "kendi" (kendi = kullanıcıya bağlı ERP satınalmacı adlarının siparişleri)
        "siparis_kapsami": "kendi" if e.siparis_kendi else "tumu",
        "ekran_sayisi": _gorunur_sayi(e.ekranlar), "ekran_toplam": _gorunur_toplam(),
        "olusturma": p["created_at"],
    }


def _profil(conn, pid: int):
    p = YP.profil_satiri(conn, pid)
    if p is None:
        raise HTTPException(404, "Profil bulunamadı")
    return p


# ── Girdi doğrulama ──────────────────────────────────────────────────────────────────────────────────────────────────
def _tesis_govdesi(conn, body: Dict[str, Any], pid: Optional[int], tum_firma: bool, firmalar: List[int]):
    """Tur 77: isteğe bağlı `tum_tesisler`, `tesisler` (kimlik listesi), `tesis_firmalari` ({company_id, tum, atanmamis}).
    Gönderilmezse: yeni profilde tüm tesisler, düzenlemede KAYITLI değer korunur (eski istemci kapsamı sessizce
    genişletmesin). Liste kısıtsız profile gönderilirse 400: kısıt isteği sessizce yok sayılıp kapsam geniş kalmasın.
    Gönderilen tesis ve firma profilin firmalarında olmalı; korunan eski satır firması çıkarılmışsa etkisizdir (derleme)."""
    mevcut = YP.tesis_ayari_oku(conn, pid) if pid is not None else {"tum": True, "tesisler": [], "firmalar": []}
    tum = body["tum_tesisler"] if "tum_tesisler" in body else mevcut["tum"]
    if not isinstance(tum, bool):
        raise HTTPException(400, "'tum_tesisler' true ya da false olmalı")
    tesisler = body["tesisler"] if "tesisler" in body else [t["id"] for t in mevcut["tesisler"]]
    if not isinstance(tesisler, list) or any(isinstance(t, bool) or not isinstance(t, int) for t in tesisler):
        raise HTTPException(400, "'tesisler' tesis kimliklerinin (tamsayı) listesi olmalı")
    tesis_firmalari = body["tesis_firmalari"] if "tesis_firmalari" in body else mevcut["firmalar"]
    if not isinstance(tesis_firmalari, list) or any(
            not isinstance(f, dict) or isinstance(f.get("company_id"), bool) or not isinstance(f.get("company_id"), int)
            or not isinstance(f.get("tum", False), bool) or not isinstance(f.get("atanmamis", False), bool)
            for f in tesis_firmalari):
        raise HTTPException(400, "'tesis_firmalari' {company_id, tum, atanmamis} listesi olmalı")
    if tum:
        # Yalnız gövdede GÖNDERİLEN liste reddedilir: açık "tümü" kayıtlı kısıt satırlarını temizler, 400 vermez
        if body.get("tesisler") or body.get("tesis_firmalari"):
            raise HTTPException(400, "Tesis listesi yalnız 'tum_tesisler': false ile gönderilir")
        return True, [], []
    firma_kumesi = None if tum_firma else set(firmalar)
    if "tesisler" in body and tesisler:
        bag = {r[0]: r[1] for r in conn.execute(
            f"SELECT id, company_id FROM main.tesisler WHERE id IN ({','.join('?' * len(tesisler))})", tesisler)}
        yok = sorted(set(tesisler) - set(bag))
        if yok:
            raise HTTPException(400, f"Tesis bulunamadı: {yok}")
        disari = sorted(t for t, f in bag.items() if firma_kumesi is not None and f not in firma_kumesi)
        if disari:
            raise HTTPException(400, f"Tesisin firması profilde yok: {disari}")
    if "tesis_firmalari" in body and tesis_firmalari:
        var = {r[0] for r in conn.execute("SELECT id FROM main.companies")}
        kimlikler = [f["company_id"] for f in tesis_firmalari]
        if len(set(kimlikler)) != len(kimlikler):
            raise HTTPException(400, "'tesis_firmalari' aynı firmayı iki kez içeremez")
        disari = sorted(f for f in kimlikler if f not in var or (firma_kumesi is not None and f not in firma_kumesi))
        if disari:
            raise HTTPException(400, f"Firma profilde yok: {disari}")
    return False, sorted(set(tesisler)), tesis_firmalari



def _ad(v, zorunlu=True) -> Optional[str]:
    if v is None and not zorunlu:
        return None
    if not isinstance(v, str) or not v.strip() or len(v.strip()) > AD_EN_UZUN or \
            any(ord(c) < 32 for c in v):
        raise HTTPException(400, f"Profil adı 1–{AD_EN_UZUN} karakter olmalı")
    return v.strip()


def _govde(conn, body, pid: Optional[int] = None) -> Dict[str, Any]:
    """Tam gövde (kısmi gövde kapsamı sessizce silmesin): ad, aciklama, tum_firmalar, firmalar, kurallar, ekranlar."""
    gerek = ("ad", "tum_firmalar", "firmalar", "kurallar", "ekranlar")
    if not isinstance(body, dict) or any(k not in body for k in gerek):
        raise HTTPException(400, "Gövdede ad, tum_firmalar, firmalar, kurallar, ekranlar açıkça gönderilmeli")
    ad = _ad(body["ad"])
    aciklama = body.get("aciklama")
    if aciklama is not None and (not isinstance(aciklama, str) or len(aciklama) > ACIKLAMA_EN_UZUN):
        raise HTTPException(400, f"Açıklama en çok {ACIKLAMA_EN_UZUN} karakter")
    tum = body["tum_firmalar"]
    if not isinstance(tum, bool):
        raise HTTPException(400, "'tum_firmalar' true ya da false olmalı")
    firmalar = body["firmalar"]
    if not isinstance(firmalar, list) or any(isinstance(f, bool) or not isinstance(f, int) for f in firmalar):
        raise HTTPException(400, "'firmalar' firma kimliklerinin (tamsayı) listesi olmalı")
    firmalar = sorted(set(firmalar)) if not tum else []
    var = {r[0] for r in conn.execute("SELECT id FROM main.companies")}
    yok = [f for f in firmalar if f not in var]
    if yok:
        raise HTTPException(400, f"Firma bulunamadı: {yok}")
    # Düzenlemede profilin KAYITLI kuralları: göçten gelen doğrulanamayan alan korunabilsin (yenisi eklenemez; 32-C)
    mevcut: Dict[str, set] = {}
    if pid is not None:
        for r in conn.execute("SELECT field, value FROM main.access_profile_rules WHERE profile_id=?", (pid,)):
            mevcut.setdefault(r[0], set()).add(r[1])
    kurallar = _kurallari_dogrula(conn, {"kurallar": body["kurallar"]}, mevcut)
    ekranlar = body["ekranlar"]
    if not isinstance(ekranlar, list) or any(not isinstance(k, str) for k in ekranlar):
        raise HTTPException(400, "'ekranlar' anahtar listesi olmalı")
    bilinmeyen = sorted(set(ekranlar) - set(YP.TUM_ANAHTARLAR))
    if bilinmeyen:
        raise HTTPException(400, f"Bilinmeyen ekran anahtarı: {bilinmeyen}")
    kilitli = sorted(set(ekranlar) & YP.YALNIZ_YONETICI)
    if kilitli:
        raise HTTPException(400, f"Bu ekranlar yalnız Yönetici profilinde açılır: {kilitli}")
    for k, _a, bagli in YP.OZEL_ANAHTARLAR:
        if bagli and k in ekranlar and bagli not in ekranlar:
            raise HTTPException(400, f"'{k}' için '{bagli}' ekranı açık olmalı")
    # Tur 53-P6 (S2=B): isteğe bağlı `siparis_kapsami` ("tumu" | "kendi"). Gönderilmezse: yeni profilde tümü, düzenlemede
    # KAYITLI değer korunur (eski istemci kapsamı sessizce genişletmesin — "tam gövde" ilkesinin geri uyumlu eki)
    sk = body.get("siparis_kapsami")
    if sk is not None and sk not in YP.SIPARIS_KAPSAMLARI:
        raise HTTPException(400, "'siparis_kapsami' \"tumu\" ya da \"kendi\" olmalı")
    kendi = (sk == "kendi") if sk is not None else (YP.siparis_kendi_mi(conn, pid) if pid is not None else False)
    # Tur 53-P6 (S1=B): İçeri aktar / Tanımlar yalnız tam veri kapsamlı rolde (okumada da düşer — yetki_profili)
    devir = sorted(set(ekranlar) & YP.YONETIM_DEVREDILIR)
    tum_tesisler, tesisler, tesis_firmalari = _tesis_govdesi(conn, body, pid, tum, firmalar)
    if devir and not YP.tam_kapsam(None if tum else frozenset(firmalar), kurallar, kendi, set(ekranlar),
                                   None if tum_tesisler else YP.TESIS_KISITLI):
        raise HTTPException(400, f"{YP.TAM_KAPSAM_GEREKLI}: {devir}")
    return {"ad": ad, "aciklama": aciklama, "tum": tum, "firmalar": firmalar, "kurallar": kurallar,
            "ekranlar": set(ekranlar), "siparis_kendi": kendi, "tum_tesisler": tum_tesisler, "tesisler": tesisler,
            "tesis_firmalari": tesis_firmalari}


def _ad_bos_mu(conn, ad: str, haric: Optional[int] = None):
    r = conn.execute("SELECT id FROM main.access_profiles WHERE name=?", (ad,)).fetchone()
    if r is not None and r[0] != haric:
        raise HTTPException(409, "Bu adda bir profil var")


# ── Katalog ──────────────────────────────────────────────────────────────────────────────────────────────────────────

@router.get("/ekranlar")
def ekran_katalogu(user=Depends(get_current_user)):
    """Ekran kataloğu (menü + profil düzenleyici). Sunucudan gelir; yeni ekran eklenince listeye girer.
    Tur 36-E: gizli ekran (YP.GIZLI_EKRANLAR — Yönetici Göstergeleri) yalnız Yönetici'nin ve ekranı açık profilin
    kataloğunda yer alır; diğerleri onun varlığını katalogdan öğrenmez (menüde de yok)."""
    etkin = etkin_yetki(user)
    gizli = {k for k in YP.GIZLI_EKRANLAR if not (etkin.yonetici or k in etkin.acik)}
    ekranlar = [(k, a, g) for k, a, g in YP.EKRANLAR if k not in gizli]
    conn = get_db()
    try:
        # Tur 77: rol düzenleyicinin tesis bölümü kapısı; yalnız Yönetici (düzenleyici onun), kapalıyken bölüm yok
        tesis_acik = etkin.yonetici and boyut_acik(conn)
    finally:
        conn.close()
    return {
        "ekranlar": [{"anahtar": k, "ad": a, "grup": g, "yalniz_yonetici": k in YP.YALNIZ_YONETICI}
                     for k, a, g in ekranlar],
        # Tur 50-C: `aciklama` (tek satır, düzenleyici ipucu; yoksa null) · `varsayilan_acik` (yeni profil taslağında açık)
        "ozel_anahtarlar": [{"anahtar": k, "ad": a, "bagli_ekran": b, "grup": "Diğer" if b is None else None,
                             "aciklama": YP.OZEL_ACIKLAMA.get(k), "varsayilan_acik": k in YP.VARSAYILAN_ACIK_OZEL}
                            for k, a, b in YP.OZEL_ANAHTARLAR],
        "ekran_toplam": len(ekranlar),
        "siparis_tipi_alani": YP.SIPARIS_TIPI_ALANI,
        "tesis_boyut_acik": tesis_acik,
        # Tur 53-P6: verilebilir yönetim izinleri (tam veri kapsamı şartıyla) + rol sipariş kapsamı seçenekleri
        "yetki_devri": {"anahtarlar": sorted(YP.YONETIM_DEVREDILIR), "kosul": YP.TAM_KAPSAM_GEREKLI},
        "siparis_kapsamlari": [{"deger": "tumu", "ad": "Tümü", "varsayilan": True},
                               {"deger": "kendi", "ad": "Yalnız kendi", "varsayilan": False}],
    }


# ── Profil CRUD ──────────────────────────────────────────────────────────────────────────────────────────────────────

@router.get("/profiller")
def profil_listesi(_=Depends(require_admin)):
    """Tüm profiller (yerleşikler önce). Özel kapsam profilleri `tur='ozel'` ile döner (arayüz ayrı gösterir)."""
    conn = get_db()
    try:
        kul = YP.kullanici_sayilari(conn)
        rows = conn.execute("SELECT id, name, description, builtin, tum_firmalar, created_at FROM main.access_profiles "
                            "ORDER BY CASE builtin WHEN 'yonetici' THEN 0 WHEN 'izleyici' THEN 1 WHEN 'ozel' THEN 3 "
                            "ELSE 2 END, name").fetchall()
        return {"profiller": [_cikti(conn, p, kul) for p in rows], "ekran_toplam": _gorunur_toplam()}
    finally:
        conn.close()


@router.get("/profiller/{pid}")
def profil_getir(pid: int, _=Depends(require_admin)):
    conn = get_db()
    try:
        return _cikti(conn, _profil(conn, pid), YP.kullanici_sayilari(conn))
    finally:
        conn.close()


def _yaz(conn, pid: int, g: Dict[str, Any]):
    conn.execute("UPDATE access_profiles SET name=?, description=? WHERE id=?", (g["ad"], g["aciklama"], pid))
    YP.kapsami_yaz(conn, pid, g["tum"], g["firmalar"], g["kurallar"])
    YP.ekranlari_yaz(conn, pid, g["ekranlar"])
    YP.siparis_kapsami_yaz(conn, pid, g["siparis_kendi"])
    YP.tesis_kapsami_yaz(conn, pid, g["tum_tesisler"], g["tesisler"], g["tesis_firmalari"])


def _denetim_ozeti(g: Dict[str, Any]) -> Dict[str, Any]:
    return {"ad": g["ad"], "tum_firmalar": g["tum"], "firmalar": g["firmalar"],
            "kurallar": [{"field": a, "values": d} for a, d in g["kurallar"]], "ekranlar": sorted(g["ekranlar"]),
            "siparis_kapsami": "kendi" if g["siparis_kendi"] else "tumu", "tum_tesisler": g["tum_tesisler"],
            "tesisler": g["tesisler"], "tesis_firmalari": g["tesis_firmalari"]}


@router.post("/profiller")
def profil_olustur(body: Dict[str, Any], request: Request, user=Depends(require_admin)):
    conn = get_db()
    try:
        g = _govde(conn, body)
        _ad_bos_mu(conn, g["ad"])
    finally:
        conn.close()
    with yonetim_denetimi(request, "profil_olustur", user=user, target=g["ad"], detail=_denetim_ozeti(g)) as k:
        with _islem() as conn:
            _ad_bos_mu(conn, g["ad"])
            pid = conn.execute("INSERT INTO access_profiles(name, description, builtin, tum_firmalar) "
                               "VALUES(?,?,NULL,1)", (g["ad"], g["aciklama"])).lastrowid
            _yaz(conn, pid, g)
        k.detail["profil_id"] = pid
    return profil_getir(pid, user)


@router.put("/profiller/{pid}")
def profil_duzenle(pid: int, body: Dict[str, Any], request: Request, user=Depends(require_admin)):
    conn = get_db()
    try:
        p = _profil(conn, pid)
        if p["builtin"] in ("yonetici", "izleyici"):
            raise HTTPException(403, YERLESIK_DUZENLENMEZ)
        g = _govde(conn, body, pid)
        _ad_bos_mu(conn, g["ad"], haric=pid)
    finally:
        conn.close()
    with yonetim_denetimi(request, "profil_duzenle", user=user, target=p["name"], detail=_denetim_ozeti(g)):
        with _islem() as conn:
            if YP.profil_satiri(conn, pid) is None:
                raise HTTPException(404, "Profil bulunamadı")
            _ad_bos_mu(conn, g["ad"], haric=pid)
            _yaz(conn, pid, g)
    return profil_getir(pid, user)


@router.post("/profiller/{pid}/kopyala")
def profil_kopyala(pid: int, request: Request, body: Optional[Dict[str, Any]] = None, user=Depends(require_admin)):
    """Kopya her zaman adlı (düzenlenebilir) profildir; yönetim ekranlarını ve gizli ekranları (Yönetici
    Göstergeleri) taşımaz — gizli ekran yalnız açıkça açılırsa gelir (YP.kopya_ekranlari, Tur 36-E2)."""
    conn = get_db()
    try:
        p = _profil(conn, pid)
        ad = _ad((body or {}).get("ad"), zorunlu=False)
        if ad is not None:
            _ad_bos_mu(conn, ad)
    finally:
        conn.close()
    with yonetim_denetimi(request, "profil_kopyala", user=user, target=p["name"], detail={"ad": ad}) as k:
        with _islem() as conn:
            kaynak = YP.profil_etkin(conn, pid)
            yeni_ad = ad or YP._bos_ad(conn, f"{p['name']} kopyası")
            _ad_bos_mu(conn, yeni_ad)
            yeni = conn.execute("INSERT INTO access_profiles(name, description, builtin, tum_firmalar) "
                                "VALUES(?,?,NULL,1)", (yeni_ad, p["description"])).lastrowid
            YP.kapsami_yaz(conn, yeni, kaynak.firmalar is None, kaynak.firmalar or (), kaynak.kurallar)
            YP.ekranlari_yaz(conn, yeni, YP.kopya_ekranlari(kaynak.acik, kaynak.yonetici))
            YP.siparis_kapsami_yaz(conn, yeni, kaynak.siparis_kendi)     # Tur 53-P6: kopya kapsamı genişletmez
            YP.tesis_kapsami_kopyala(conn, pid, yeni)                    # Tur 77: tesis kapsamı da genişlemez
        k.detail["profil_id"] = yeni
    return profil_getir(yeni, user)


@router.delete("/profiller/{pid}")
def profil_sil(pid: int, request: Request, user=Depends(require_admin)):
    conn = get_db()
    try:
        p = _profil(conn, pid)
        kul = YP.kullanici_sayilari(conn).get(pid, [])
    finally:
        conn.close()
    if p["builtin"] in ("yonetici", "izleyici"):
        raise HTTPException(403, YERLESIK_DUZENLENMEZ)
    if kul:
        return JSONResponse({"detail": "Profil kullanımda — önce kullanıcılara başka profil atayın",
                             "kullanicilar": kul}, status_code=409)
    with yonetim_denetimi(request, "profil_sil", user=user, target=p["name"]):
        with _islem() as conn:
            kalan = [r[0] for r in conn.execute("SELECT username FROM users WHERE profile_id=? ORDER BY username",
                                                (pid,))]
            if kalan:          # yarış: kontrolden sonra atanmış
                raise HTTPException(409, "Profil kullanımda — önce kullanıcılara başka profil atayın")
            conn.execute("DELETE FROM access_profiles WHERE id=?", (pid,))
    return {"ok": True}


# ── Kullanıcıya atama · özel kapsam → profil ─────────────────────────────────────────────────────────────────────────

@router.put("/users/{uid}/profil")
def kullaniciya_ata(uid: int, body: Dict[str, Any], request: Request, current=Depends(require_admin)):
    """Kullanıcıya TEK profil. Rol profilden türer (Yönetici ⇔ admin). Son aktif yönetici Yönetici profilinden
    çıkarılamaz (409); kendi hesabını Yönetici'den çıkaramazsın (400). Eski özel kapsam yetim kalırsa silinir."""
    pid = (body or {}).get("profile_id")
    if isinstance(pid, bool) or not isinstance(pid, int):
        raise HTTPException(400, "'profile_id' tamsayı olmalı")
    conn = get_db()
    try:
        target = _hedef(conn, uid)
        p = _profil(conn, pid)
        eski = conn.execute("SELECT profile_id FROM users WHERE id=?", (uid,)).fetchone()[0]
    finally:
        conn.close()
    if p["builtin"] == "ozel" and pid != eski:
        raise HTTPException(400, "Özel kapsam yalnız kendi kullanıcısına aittir — adlı bir profil seçin")
    yeni_rol = "admin" if p["builtin"] == "yonetici" else "viewer"
    if yeni_rol != "admin":
        conn = get_db()
        try:
            son = son_aktif_yonetici(conn, uid)
        finally:
            conn.close()
        if son:
            raise HTTPException(409, SON_YONETICI_MESAJ)
        if uid == current["id"]:
            raise HTTPException(400, "Kendi hesabınızı Yönetici profilinden çıkaramazsınız")
    with yonetim_denetimi(request, "kullanici_profil", user=current, target=target["username"],
                          detail={"eski_profil_id": eski, "yeni_profil_id": pid, "profil": p["name"]}):
        with _islem() as conn:
            if yeni_rol != "admin" and son_aktif_yonetici(conn, uid):
                raise HTTPException(409, SON_YONETICI_MESAJ)
            conn.execute("UPDATE users SET profile_id=?, role=? WHERE id=?", (pid, yeni_rol, uid))
            YP.yetimleri_sil(conn)
    return {"ok": True, "profile_id": pid, "role": yeni_rol}


@router.post("/users/{uid}/ozel-kapsam/profil-yap")
def ozel_kapsami_profil_yap(uid: int, body: Dict[str, Any], request: Request, current=Depends(require_admin)):
    """Mesaj 22 "Özel kapsam → Profil olarak kaydet": kullanıcının özel kapsamı adlı profile döner (kullanıcı onda
    kalır; başka kullanıcılara da atanabilir). Kapsam ve ekranlar DEĞİŞMEZ."""
    ad = _ad((body or {}).get("ad"))
    conn = get_db()
    try:
        target = _hedef(conn, uid)
        pid = conn.execute("SELECT profile_id FROM users WHERE id=?", (uid,)).fetchone()[0]
        p = YP.profil_satiri(conn, pid)
        if p is None or p["builtin"] != "ozel":
            raise HTTPException(400, "Kullanıcının özel kapsamı yok")
        _ad_bos_mu(conn, ad)
    finally:
        conn.close()
    with yonetim_denetimi(request, "ozel_kapsam_profil_yap", user=current, target=target["username"],
                          detail={"ad": ad, "profil_id": pid}):
        with _islem() as conn:
            _ad_bos_mu(conn, ad)
            conn.execute("UPDATE access_profiles SET name=?, builtin=NULL, description=NULL WHERE id=? "
                         "AND builtin='ozel'", (ad, pid))
    return profil_getir(pid, current)


# ── Canlı kapsam önizleme cümlesi ────────────────────────────────────────────────────────────────────────────────────

def _tesis_onizleme_kapsami(conn, g: Dict[str, Any], izinli):
    """Tur 77: kaydedilmemiş gövdenin tesis kapsamı. Kural YP.tesis_kapsami_derle ile aynı, kaynak tablo değil gövde (profil
    henüz yazılmadı): seçili tesisler ∪ `tum` firmaların tesisleri; atanmamış = `atanmamis` ∪ `tum`; ikisi izinli firmalarla
    kesişir. Önizleme kaydedilince görülecek sayıyı söyler."""
    if g["tum_tesisler"]:
        return None
    gorunur = (lambda f: True) if izinli is None else (lambda f: f in izinli)
    secili = set(g["tesisler"])
    tumu = {f["company_id"] for f in g["tesis_firmalari"] if f.get("tum")}
    ids = {r[0] for r in conn.execute("SELECT id, company_id FROM main.tesisler")
           if gorunur(r[1]) and (r[0] in secili or r[1] in tumu)}
    atanmamis = {f["company_id"] for f in g["tesis_firmalari"]
                 if gorunur(f["company_id"]) and (f.get("tum") or f.get("atanmamis"))}
    return TesisKapsami(frozenset(ids), frozenset(atanmamis))


@router.post("/profiller/kapsam-onizleme")
def kapsam_onizleme(body: Dict[str, Any], _=Depends(require_admin)):
    """Kaydetmeden: 'Bu profildeki kullanıcı: N sipariş · firma adları · sipariş tipleri · ek kurallar · M ekran'.
    Sayılar GERÇEK veri uçlarının gölge görünümleriyle (aynı kapsam mekanizması). `tip_sayilari`: firma + ek kural
    kapsamında her sipariş tipinin kayıt adedi (sipariş tipi seçiminden bağımsız — seçici listesi)."""
    if not isinstance(body, dict) or "tum_firmalar" not in body or "firmalar" not in body or "kurallar" not in body:
        raise HTTPException(400, "Gövdede tum_firmalar, firmalar, kurallar açıkça gönderilmeli")
    conn = get_db()
    try:
        g = _govde(conn, dict(body, ad=body.get("ad") or "önizleme", ekranlar=body.get("ekranlar") or []))
        adlar = {r[0]: r[1] for r in conn.execute("SELECT id, name FROM main.companies")}
        sz = sozluk(conn, YP.SIPARIS_TIPI_ALANI).get(YP.SIPARIS_TIPI_ALANI, {})
        toplam = conn.execute("SELECT COUNT(*) FROM main.purchase_orders").fetchone()[0]
        izinli = None if g["tum"] else g["firmalar"]
        tesis = _tesis_onizleme_kapsami(conn, g, izinli)
    finally:
        conn.close()
    tipsiz = [(a, d) for a, d in g["kurallar"] if a != YP.SIPARIS_TIPI_ALANI]
    e, xp = alan_ifadesi(kural_suzgeci(YP.SIPARIS_TIPI_ALANI))
    with gecici_kapsam(izinli, g["kurallar"], tesis=tesis):
        c = get_db()
        try:
            siparis = c.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0]
            kalem = c.execute("SELECT COUNT(*) FROM order_items").fetchone()[0]
        finally:
            c.close()
    with gecici_kapsam(izinli, tipsiz, tesis=tesis):
        c = get_db()
        try:
            tipler = c.execute(f"SELECT {e} AS v, COUNT(*) AS n FROM purchase_orders po GROUP BY v ORDER BY n DESC, v",
                               xp).fetchall()
        finally:
            c.close()
    return {
        "siparis_sayisi": siparis, "tum_siparis": toplam, "kalem_sayisi": kalem,
        "firmalar": "tum" if izinli is None else [{"id": i, "ad": adlar.get(i)} for i in g["firmalar"]],
        "siparis_tipleri": "tum" if len(tipsiz) == len(g["kurallar"]) else
        next(list(d) for a, d in g["kurallar"] if a == YP.SIPARIS_TIPI_ALANI),
        "tip_sayilari": [{"value": str(r["v"]), "label": sz.get(str(r["v"]), str(r["v"])), "count": r["n"]}
                         for r in tipler if r["v"] is not None],
        "ek_kurallar": [{"field": a, "values": list(d)} for a, d in tipsiz],
        "ekran_sayisi": _gorunur_sayi(g["ekranlar"]), "ekran_toplam": _gorunur_toplam(),
        "basis": {"rule": "firma VE sipariş tipi VE ek kurallar (alan başına değerler VEYA); kısıtlı alanı boş sipariş "
                          "görünmez; sayı = kullanıcının Siparişler ekranında göreceği kayıt"},
    }


# ── Profil önizlemesi (salt okunur oturum) ───────────────────────────────────────────────────────────────────────────

@router.post("/profil-onizle")
def profil_onizle(body: Dict[str, Any], request: Request, session_token: str = Cookie(None),
                  user=Depends(require_admin)):
    """Yönetici kendi oturumunda bir profili 'o profildeki kullanıcı gibi' görür: kapsam + ekranlar o profilin; yalnız
    GET; yazma uçları 403 (onizleme:true); yönetim uçları 403. Çıkış: POST /profil-onizle/cik (ya da oturum kapatma)."""
    pid = (body or {}).get("profile_id")
    if isinstance(pid, bool) or not isinstance(pid, int):
        raise HTTPException(400, "'profile_id' tamsayı olmalı")
    conn = get_db()
    try:
        p = _profil(conn, pid)
    finally:
        conn.close()
    with yonetim_denetimi(request, "profil_onizleme_basla", user=user, target=p["name"], detail={"profil_id": pid}):
        onizleme_baslat(session_token, pid)
    return {"ok": True, "onizleme": {"profil_id": pid, "profil_adi": p["name"]}}


KENDI_ONIZLENMEZ = "Kendi hesabınız önizlenmez — önizleme başka bir kişinin gözüyle bakmak içindir"


@router.post("/kullanici-onizle")
def kullanici_onizle(body: Dict[str, Any], request: Request, session_token: str = Cookie(None),
                     user=Depends(require_admin)):
    """Tur 60-B "Gözüyle bak" (kişi): yönetici kendi oturumunda bir KULLANICININ gözüyle bakar — etkin yetki o kişinin
    (profil + firma kapsamı + sipariş kapsamı "yalnız kendi" ise onun ERP satınalmacı adları + ad gizleme). Profil
    önizlemesiyle aynı kurallar: yalnız GET; yazma uçları 403 (onizleme:true); yönetim uçları 403. Çıkış:
    POST /profil-onizle/cik (ya da oturum kapatma). Pasif kişi de önizlenebilir (yeniden açmadan önce bakmak için)."""
    uid = (body or {}).get("user_id")
    if isinstance(uid, bool) or not isinstance(uid, int):
        raise HTTPException(400, "'user_id' tamsayı olmalı")
    if uid == user["id"]:
        raise HTTPException(400, KENDI_ONIZLENMEZ)
    conn = get_db()
    try:
        u = conn.execute("SELECT id, username, profile_id FROM main.users WHERE id = ?", (uid,)).fetchone()
        if u is None:
            raise HTTPException(404, "Kullanıcı bulunamadı")
        e = YP.kullanici_etkin(conn, uid)
    finally:
        conn.close()
    # Oturum kaydı profil kimliğini de taşır (önizleme bayrağı onunla açılır); etkin yetki her istekte kişiden yeniden kurulur
    pid = e.profil_id if e.profil_id is not None else (u["profile_id"] or 0)
    with yonetim_denetimi(request, "kullanici_onizleme_basla", user=user, target=u["username"],
                          detail={"kullanici_id": uid, "profil_id": e.profil_id}):
        onizleme_baslat(session_token, pid, kullanici_id=uid)
    return {"ok": True, "onizleme": {"profil_id": e.profil_id, "profil_adi": e.profil_adi, "kullanici_id": uid}}


@router.post("/profil-onizle/cik")
def profil_onizleme_cik(request: Request, session_token: str = Cookie(None), user=Depends(get_session_user)):
    """Önizlemedeki yönetici oturumu (get_current_user DEĞİL: önizleme GET dışını kapatır). Yönetici olmayana 403.
    Profil ve kişi önizlemesinin ortak çıkışı (Tur 60-B)."""
    if user["role"] != "admin":
        raise HTTPException(403, "Bu işlem için yönetici yetkisi gerekli")
    kayit = onizleme_bitir(session_token)
    if kayit is not None:
        pid, kid = kayit
        if kid is not None:
            denetim(request, "kullanici_onizleme_bitir", user=user, detail={"kullanici_id": kid, "profil_id": pid})
        else:
            denetim(request, "profil_onizleme_bitir", user=user, detail={"profil_id": pid})
    return {"ok": True, "onizleme_vardi": kayit is not None}
