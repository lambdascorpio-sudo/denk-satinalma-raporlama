import json
import re
import sqlite3
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from app import config
from app.database import get_db
from app.auth import (etkin_yetki, get_current_user, iceri_aktar_yetkisi, require_admin, tanimlar_yetkisi,
                      verify_password, yonetici_mi, yonetim_denetimi, OzetMesgul, giris_basarili, giris_hakki_ayir,
                      giris_hakki_iade, giris_hatasi_kaydet, giris_kilitli_mi, istemci_ip, kilit_hatasi,
                      yerel_istek_mi)
from app.filters import (ALAN_ONEK, DEGER_UZUNLUK, SERBEST_DUZEY, STANDART_ALANLAR, AlanSuzgeci, alan_ifadesi,
                         bosluk_kirp, sozluk, sozluk_alani_mi)
from app.services import backup as backup_svc
from app.services import grup_vkn as grup_vkn_svc
from app.services import tesis as tesis_svc
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M
from app.services.analytics.tasarruf import TEKLIF_EVRAK_AYARI
from app.services.importer import ADAY_ONEK_AYARI, ADAY_ONEK_VARSAYILAN
from app.services import veri_yonetimi as vy

router = APIRouter()


# ── Yayın profili (yönetici) ─────────────────────────────────────────────────
# /{key} genel PUT ucundan ÖNCE tanımlı olmalı; yoksa PUT /yayin oraya düşer.

def _yayin_ozeti(calisan: config.Yayin, kayitli: config.Yayin) -> dict:
    return {
        "calisan_profil": calisan.profil,
        "calisan_kaynak": calisan.kaynak,
        "kayitli_profil": kayitli.profil,
        "profiller": list(config.PROFILLER),
        "izinli_alanlar": list(kayitli.izinli_alanlar),
        "guvenilen_vekil": list(kayitli.guvenilen_vekil),
        "guvenli_cerez": kayitli.guvenli_cerez,
        "oturum_saat": calisan.oturum_saat,
        "ortam_degiskeni_baskin": calisan.kaynak == "ortam",
        "internet_kontrol": config.internet_kontrol(kayitli),
        # Tur 94-B: ozel-ag'da diğer bilgisayarların yazacağı adresler (bilgisayar adı + IPv4); diğer profillerde boş
        "ag_adresleri": config.ag_adresleri(calisan),
    }


@router.get("/yayin")
def get_yayin(_=Depends(require_admin)):
    """Çalışan profil + denk.ini'de kayıtlı (yeniden başlatınca geçerli olacak) profil + internet şartları."""
    try:
        kayitli = config.yukle()
    except config.YayinHatasi as e:
        raise HTTPException(500, str(e))
    return _yayin_ozeti(config.current(), kayitli)


def _liste_al(v, alan: str):
    """Liste ya da virgülle ayrılmış metin. Her öğe denk.ini'ye yazılabilir olmalı: satır sonu,
    [ ] = % ; # ve kontrol karakteri → 400 (ini enjeksiyonu kapısı)."""
    if v is None:
        return None
    if isinstance(v, str):
        v = v.split(",")
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise HTTPException(400, f"{alan}: liste ya da virgülle ayrılmış metin bekleniyor")
    for x in v:
        if not config.deger_gecerli(x):
            raise HTTPException(400, f"{alan}: izin verilmeyen karakter (satır sonu, [ ] = % ; # "
                                     "ya da kontrol karakteri)")
    return [x.strip() for x in v if x.strip()]


@router.put("/yayin")
def put_yayin(body: dict, request: Request, user=Depends(require_admin)):
    """denk.ini'ye yazar; YENİDEN BAŞLATINCA geçerli olur. `internet` seçimi şart listesi tam değilse
    KAYDEDİLMEZ — yanıt eksik maddeleri tek tek döner."""
    profil = str(body.get("profil") or "").strip().lower()
    if profil not in config.PROFILLER:
        raise HTTPException(400, f"Profil şunlardan biri olmalı: {', '.join(config.PROFILLER)}")
    alanlar = _liste_al(body.get("izinli_alanlar"), "izinli_alanlar")
    vekil = _liste_al(body.get("guvenilen_vekil"), "guvenilen_vekil")
    cerez = body.get("guvenli_cerez")
    if cerez is not None and not isinstance(cerez, bool):
        raise HTTPException(400, "guvenli_cerez true/false olmalı")
    # Biçim her profilde denetlenir (internet'e geçmeden önce yazılmış hatalı değer de kalmasın)
    if alanlar and not config.alan_listesi_gecerli(alanlar):
        raise HTTPException(400, "izinli_alanlar: geçersiz alan adı. Tam ad (denk.sirket.com) ya da "
                                 "*.sirket.com biçimi; '*', '*.com', '*.*' kabul edilmez")
    if vekil and not config.vekil_listesi_gecerli(vekil):
        raise HTTPException(400, "guvenilen_vekil: IP ya da CIDR olmalı; /8'den geniş ya da 'herkes'i "
                                 "kapsayan liste kabul edilmez")

    try:
        mevcut = config.yukle()
    except (config.YayinHatasi, ValueError) as e:
        raise HTTPException(400, f"Mevcut denk.ini okunamadı: {e}")
    aday = config.Yayin(
        profil=profil, kaynak="denk.ini",
        izinli_alanlar=tuple(alanlar) if alanlar is not None else mevcut.izinli_alanlar,
        guvenilen_vekil=tuple(vekil) if vekil is not None else mevcut.guvenilen_vekil,
        guvenli_cerez=cerez if cerez is not None else mevcut.guvenli_cerez,
    )
    kontrol = config.internet_kontrol(aday)
    eksik = [m for m in kontrol if not m["tamam"]]
    calisan = config.current()
    with yonetim_denetimi(request, "yayin_profili", user=user, target=profil,
                          detail={"onceki_kayitli": mevcut.profil, "calisan": calisan.profil,
                                  "izinli_alanlar": list(aday.izinli_alanlar),
                                  "guvenilen_vekil": list(aday.guvenilen_vekil),
                                  "guvenli_cerez": aday.guvenli_cerez}) as kayit:
        if profil == "internet" and eksik:
            kayit.detail["eksik"] = [m["kod"] for m in eksik]
            raise HTTPException(400, {
                "mesaj": "internet profili KAYDEDİLMEDİ — şu şartlar eksik",
                "kontrol": kontrol,
            })
        try:
            config.ini_yaz(profil, alanlar, vekil, cerez)
        except (config.YayinHatasi, ValueError) as e:
            raise HTTPException(400, str(e))
        except OSError as e:
            raise HTTPException(500, f"denk.ini yazılamadı: {e}")
    uyari = None
    if calisan.kaynak == "ortam":
        uyari = (f"Ortam değişkeni {config.ORTAM_DEGISKENI} tanımlı; denk.ini'deki seçim o değişken "
                 "kaldırılmadan geçerli olmaz.")
    return {
        "ok": True,
        "kayitli_profil": profil,
        "calisan_profil": calisan.profil,
        "mesaj": "Kaydedildi — programı yeniden başlatınca geçerli olur.",
        "uyari": uyari,
        "kontrol": kontrol,
    }


# ── Denetim kaydı (yönetici) ─────────────────────────────────────────────────

def denetim_kaynagi(where: str = "") -> str:
    """Denetim kaydının tablo satır kümesi (FROM'a konacak alt sorgu, alias'sız). Liste ucu ve tablo kataloğu /
    değer listesi (tablolar.kume) AYNI kaynağı okur. `zaman` = ts yerel saatle (tablo filtresi sütunu).
    Tur 62-A5 EK: tablo sütunu `ok` ("Sonuç") = denetim_sonuc_sql (basarili | basarisiz | tamamlanmadi) — sütun hunisi
    ekranda gösterilen sonuçla ve üstteki "Sonuç" süzgeciyle AYNI değeri süzer; ham bayrak `ok_ham`. `where` alt sorgunun
    içinde audit_log sütunlarına bakar (aynı adlı sonuç takma adına değil)."""
    return ("(SELECT id, ts, datetime(ts, 'localtime') AS zaman, user_id, username, ip, action, target, detail, "
            f"ok AS ok_ham, {denetim_sonuc_sql('audit_log')} AS ok FROM audit_log{where})")


# Tur 62-A5 (RAPOR-62A4 kapsam dışı #1): satırın SONUCU tek tanımdan — liste ucu her satıra `sonuc` olarak yazar,
# "Sonuç" süzgeci aynı ifadeyle süzer, ekran (web denetimEylemleri.denetimSonucu) sunucunun değerini gösterir.
# Kayıt işlemden ÖNCE açılıp sonra kapatılan eylemlerde (yonetim_denetimi `asama: basliyor`, Şimdi gönder
# `durum: suruyor`) sonuç henüz yazılmamışsa satır "başarısız" değil "tamamlanmadı"dır (sürüyor ya da yarım kaldı).
# json_extract geçersiz JSON'da hata verir → yalnız json_valid ise bakılır (CASE tembel değerlendirilir).
DENETIM_SONUCLARI = ("basarili", "basarisiz", "tamamlanmadi")


def denetim_sonuc_sql(t: str = "") -> str:
    """Denetim satırının sonucu (SQL ifadesi): 'basarili' | 'basarisiz' | 'tamamlanmadi'. `t` = tablo takma adı."""
    p = f"{t}." if t else ""
    return (f"(CASE WHEN {p}ok THEN 'basarili' "
            f"WHEN (CASE WHEN json_valid({p}detail) THEN (json_extract({p}detail, '$.asama') = 'basliyor' "
            f"OR json_extract({p}detail, '$.durum') = 'suruyor') ELSE 0 END) THEN 'tamamlanmadi' "
            f"ELSE 'basarisiz' END)")


def denetim_where(eylem: Optional[str] = None, kullanici: Optional[str] = None, basarili: Optional[bool] = None,
                  baslangic: Optional[str] = None, bitis: Optional[str] = None, sonuc: Optional[str] = None):
    """Denetim kaydının eski süzgeçleri → (" WHERE …", parametreler). Liste ucu ve tablo değer listesi / katalog
    sayımı (tablolar.kume) AYNI WHERE'i kullanır (DENETIM-FILTRE B5).
    Tur 62-A5: `sonuc` = basarili | basarisiz | tamamlanmadi (denetim_sonuc_sql). Eski `basarili` parametresi aynı
    tanıma bağlanır: false = YALNIZ gerçekten başarısız (tamamlanmadı satırları gelmez)."""
    where, params = [], []
    # Tur 53 P0b: `eylem` virgüllü liste olabilir (Ayarlar ana sayfası › Son değişiklikler); tek değer eski davranış
    eylemler = [e.strip() for e in eylem.split(",") if e.strip()] if eylem and "," in eylem else None
    if eylemler:
        where.append(f"action IN ({','.join('?' * len(eylemler))})")
        params.extend(eylemler)
    elif eylem:
        where.append("action = ?")
        params.append(eylem)
    if kullanici:
        where.append("username = ?")
        params.append(kullanici)
    if basarili is not None:
        where.append(f"{denetim_sonuc_sql()} = ?")
        params.append("basarili" if basarili else "basarisiz")
    if sonuc:
        if sonuc not in DENETIM_SONUCLARI:
            raise HTTPException(400, "Sonuç süzgeci bilinmiyor (basarili, basarisiz, tamamlanmadi)")
        where.append(f"{denetim_sonuc_sql()} = ?")
        params.append(sonuc)
    if baslangic:
        where.append("ts >= datetime(?, 'utc')")
        params.append(baslangic)
    if bitis:
        where.append("ts < datetime(date(?, '+1 day'), 'utc')")
        params.append(bitis)
    return ((" WHERE " + " AND ".join(where)) if where else ""), params


@router.get("/denetim")
def get_denetim(
    sayfa: int = Query(1, ge=1),
    boyut: int = Query(50, ge=1, le=500),
    eylem: Optional[str] = None,
    kullanici: Optional[str] = None,
    basarili: Optional[bool] = None,
    baslangic: Optional[str] = None,
    bitis: Optional[str] = None,
    sonuc: Optional[Literal["basarili", "basarisiz", "tamamlanmadi"]] = None,
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). "
                                                       "Katalog: /api/tablolar/denetim/sutunlar"),
    _=Depends(require_admin),
):
    """Denetim kaydı, en yeni önce. Filtre: eylem, kullanıcı adı, başarılı mı, tarih aralığı (YYYY-AA-GG, YEREL gün).
    Saat kuralı (Tur 17F): audit_log.ts SQLite datetime('now') = UTC saklanır, yükleme geçmişi (import_runs.ts) Python
    yerel saatiyle; ikisi de arayüzde yerel saatle gösterilir (web `fmtTs(x, 'utc' | 'yerel')`). Süzgeçteki gün de
    ekranda görülen yerel gündür → sınırlar SQLite 'utc' değiştiricisiyle UTC'ye çevrilip karşılaştırılır."""
    w, params = denetim_where(eylem, kullanici, basarili, baslangic, bitis, sonuc)
    conn = get_db()
    try:
        from app.services import tablo_filtre as TF
        _kat, kosullar = TF.istek_kosullari(conn, "denetim", tf)
        tfs, tfp = TF.tf_sql(kosullar, "t")
        kaynak = f"{denetim_kaynagi(w)} t"
        toplam_satir = conn.execute(f"SELECT COUNT(*) FROM {kaynak}", params).fetchone()[0]
        toplam = (conn.execute(f"SELECT COUNT(*) FROM {kaynak} WHERE 1=1{tfs}", params + tfp).fetchone()[0]
                  if kosullar else toplam_satir)
        rows = conn.execute(
            f"SELECT t.id, t.ts, t.zaman, t.user_id, t.username, t.ip, t.action, t.target, t.detail, t.ok_ham AS ok, "
            f"t.ok AS sonuc FROM {kaynak} WHERE 1=1{tfs} ORDER BY t.id DESC LIMIT ? OFFSET ?",
            params + tfp + [boyut, (sayfa - 1) * boyut]).fetchall()
    finally:
        conn.close()
    kayitlar = []
    for r in rows:
        d = dict(r)
        try:
            d["detail"] = json.loads(d["detail"]) if d["detail"] else {}
        except ValueError:
            pass
        d["ok"] = bool(d["ok"])
        kayitlar.append(d)
    return {"toplam": toplam, "sayfa": sayfa, "boyut": boyut, "kayitlar": kayitlar,
            "tablo_ozet": TF.tablo_ozet(toplam, toplam_satir, None,
                                        "ayrıntı sütunu kayıttaki ham JSON metnine göre süzülür")}


# ── Kod sözlüğü (Tur 5 F) ─────────────────────────────────────────────────────
# Ham kod → okunur ad. Yönetici düzenler, herkes görür — ama yalnız KENDİ kapsamında geçen kodların adını:
# kısıtlı kullanıcı görmediği kodun varlığını sözlükten de öğrenmez (sayılar gölge görünümlerle). Kod
# değişmez; ad yalnız gösterimdir (süzgeç, yetki, dışa aktarma kodla çalışır).
ETIKET_UZUNLUK = 120
# Tur 38: yöneticinin Kod sözlüğü ekranında kayıt olmasa da listelenen alanlar (veriden gelen kodlar "adsız" satır).
HAZIR_SOZLUK_ALANLARI = ("firma_kodu", "evrak_tipi")


def _sozluk_alani(conn, alan: str):
    """(AlanSuzgeci, etiket) — isteğin kapsamında görünmeyen serbest alan → (None, anahtar)."""
    if alan.startswith(ALAN_ONEK):
        r = conn.execute("SELECT entity, label FROM field_registry WHERE key = ?", (alan[len(ALAN_ONEK):],)).fetchone()
        if r is None or r[0] not in SERBEST_DUZEY:
            return None, alan[len(ALAN_ONEK):]
        return AlanSuzgeci(alan, (), False, SERBEST_DUZEY[r[0]], r[0]), r[1]
    spec = STANDART_ALANLAR[alan]
    return AlanSuzgeci(alan, (), False, spec["duzey"]), spec["label"]


def _kod_sayilari(conn, s: AlanSuzgeci) -> dict:
    """Kod → SİPARİŞ sayısı (isteğin kapsamında; kalem alanında kodu geçen sipariş)."""
    e, xp = alan_ifadesi(s)
    if s.duzey == "siparis":
        q = f"SELECT {e} AS v, COUNT(*) AS n FROM purchase_orders po GROUP BY v"
    else:
        q = (f"SELECT {e} AS v, COUNT(DISTINCT po.id) AS n FROM purchase_orders po "
             "JOIN order_items oi ON oi.order_id = po.id LEFT JOIN products p ON p.id = oi.product_id GROUP BY v")
    return {str(r["v"]): r["n"] for r in conn.execute(q, xp) if r["v"] is not None}


@router.get("/sozluk")
def get_sozluk(user=Depends(get_current_user)):
    """Kod sözlüğü. Yönetici: tüm kayıtlar + 'veride yok' + etiketsiz kodlar + eklenebilir alanlar. İzleyici:
    yalnız kendi kapsamında geçen kodların adı (etiketsiz liste ve sayı sızmaz)."""
    # Tur 53-P6: Tanımlar izni (yalnız tam veri kapsamlı rolde etkin) düzenleyici görünümünü alır
    admin = yonetici_mi(user) or "tanimlar" in etkin_yetki(user).acik
    conn = get_db()
    try:
        sz = sozluk(conn)
        if admin:       # Tur 38: firma ve sipariş tipi kodları sözlük boşken de hazır gelir (yalnız ad yazılır)
            for alan in HAZIR_SOZLUK_ALANLARI:
                sz.setdefault(alan, {})
        fields, labels = [], {}
        for alan in sorted(sz, key=lambda a: (a not in HAZIR_SOZLUK_ALANLARI, a)):
            if not sozluk_alani_mi(alan) or (not alan.startswith(ALAN_ONEK) and alan not in STANDART_ALANLAR):
                continue
            s, etiket = _sozluk_alani(conn, alan)
            sayi = _kod_sayilari(conn, s) if s is not None else {}
            entries = [{"code": c, "label": lb, "count": sayi.get(c, 0), "in_data": c in sayi}
                       for c, lb in sorted(sz[alan].items(), key=lambda t: (-sayi.get(t[0], 0), t[0]))]
            if not admin:
                entries = [x for x in entries if x["in_data"]]
                if not entries:
                    continue
            item = {"field": alan, "label": etiket, "entries": entries}
            if admin:
                item["unlabeled"] = [{"code": c, "count": n} for c, n in
                                     sorted(sayi.items(), key=lambda t: (-t[1], t[0])) if c not in sz[alan]][:200]
                item["unlabeled_count"] = sum(1 for c in sayi if c not in sz[alan])
            fields.append(item)
            labels[alan] = {x["code"]: x["label"] for x in entries}
        out = {"fields": fields, "labels": labels,
               "basis": {"rule": "kod degismez, yalniz adlandirilir; sayilar siparis sayisi, isteğin yetki kapsaminda",
                         "scope": "tum veri" if admin else "yetkiniz"}}
        if admin:
            ekle = [{"field": k, "label": v["label"]} for k, v in STANDART_ALANLAR.items() if v["tur"] == "metin"]
            ekle += [{"field": ALAN_ONEK + r[0], "label": r[1]} for r in conn.execute(
                "SELECT key, label FROM field_registry WHERE entity IN ('purchase_orders','order_items','products') "
                "ORDER BY rowid")]
            out["available_fields"] = ekle
    finally:
        conn.close()
    return out


def _sozluk_dogrula(conn, body):
    if not isinstance(body, dict):
        raise HTTPException(400, "Gövde {field, code, label} olmalı")
    alan, kod = body.get("field"), body.get("code")
    if not isinstance(alan, str) or not sozluk_alani_mi(alan):
        raise HTTPException(400, "Bu alanın sözlüğü olamaz (yalnız metin alanları; tedarikçi/kategori zaten adla görünür)")
    if alan.startswith(ALAN_ONEK):
        r = conn.execute("SELECT entity FROM main.field_registry WHERE key = ?", (alan[len(ALAN_ONEK):],)).fetchone()
        if r is None or r[0] not in SERBEST_DUZEY:
            raise HTTPException(400, "Bilinmeyen alan")
    if not isinstance(kod, str) or not bosluk_kirp(kod) or len(bosluk_kirp(kod)) > DEGER_UZUNLUK             or any(ord(c) < 32 for c in kod.strip()):
        raise HTTPException(400, f"Kod 1–{DEGER_UZUNLUK} karakter olmalı")
    return alan, bosluk_kirp(kod)


@router.post("/sozluk")
def put_sozluk(body: dict, request: Request, user=Depends(tanimlar_yetkisi)):
    """{field, code, label} — kaydı ekler ya da adını değiştirir (kod değişmez)."""
    conn = get_db()
    try:
        alan, kod = _sozluk_dogrula(conn, body)
    finally:
        conn.close()
    etiket = body.get("label")
    if not isinstance(etiket, str) or not etiket.strip() or len(etiket.strip()) > ETIKET_UZUNLUK             or any(ord(c) < 32 for c in etiket):
        raise HTTPException(400, f"Ad 1–{ETIKET_UZUNLUK} karakter olmalı")
    etiket = etiket.strip()
    with yonetim_denetimi(request, "sozluk_kaydet", user=user, target=alan,
                          detail={"kod": kod, "ad": etiket}):
        conn = get_db()
        try:
            conn.execute("INSERT INTO code_dictionary(field, code, label) VALUES(?,?,?) "
                         "ON CONFLICT(field, code) DO UPDATE SET label=excluded.label, updated_at=datetime('now')",
                         (alan, kod, etiket))
            conn.commit()
        finally:
            conn.close()
    return {"ok": True, "field": alan, "code": kod, "label": etiket}


@router.post("/sozluk/sil")
def delete_sozluk(body: dict, request: Request, user=Depends(tanimlar_yetkisi)):
    """{field, code} — kaydı siler (kod veride kalır; yeniden ham kodla görünür). Kod '/' içerebildiği için
    yol parametresi değil gövde."""
    conn = get_db()
    try:
        alan, kod = _sozluk_dogrula(conn, body)
        var = conn.execute("SELECT 1 FROM code_dictionary WHERE field=? AND code=?", (alan, kod)).fetchone()
    finally:
        conn.close()
    if not var:
        raise HTTPException(404, "Sözlük kaydı bulunamadı")
    with yonetim_denetimi(request, "sozluk_sil", user=user, target=alan, detail={"kod": kod}):
        conn = get_db()
        try:
            conn.execute("DELETE FROM code_dictionary WHERE field=? AND code=?", (alan, kod))
            conn.commit()
        finally:
            conn.close()
    return {"ok": True}


# ── Tesis adı (Tur 77, tasarım B "Ad katmanı") ──
# Firma adı kalıbı: kod değişmez, yalnız adlandırılır. Öncelik görünümde: panel > döküm açıklaması > kod. İçe aktarma `ad_panel`e
# yazmaz. Kapı firma adıyla aynı (Tanımlar); denetim kaydı da aynı eylem adları: "Kod adı kaydedildi / silindi".
TESIS_LISTE_BOYU = 200      # tek sayfa; fazlası sessizce kesilmez, `toplam` döner, istemci sayfaları gezer


def _tesis_satirlari(conn, tesis_id: Optional[int] = None, boyut: Optional[int] = None, atla: int = 0) -> List[dict]:
    kosul, prm = ("WHERE t.id = ?", (tesis_id,)) if tesis_id is not None else ("", ())
    sinir, sprm = (" LIMIT ? OFFSET ?", (boyut, atla)) if boyut is not None else ("", ())
    satirlar = [dict(r) for r in conn.execute(
        "SELECT t.id AS tesis_id, t.company_id, c.code AS company_code, c.name AS company_name, t.tesis_kodu, m.aciklama, m.ad_panel, "
        f"t.name, {tesis_svc.tesis_etiket_sql('t', 'c')} AS etiket, COALESCE(x.kalem, 0) AS kalem, x.son_veri "
        "FROM tesisler t JOIN main.tesisler m ON m.id = t.id JOIN companies c ON c.id = t.company_id "
        f"LEFT JOIN (SELECT oi.tesis_id AS tid, COUNT(CASE WHEN {M.IPTAL_DISI} THEN oi.id END) AS kalem, "
        f"MAX(CASE WHEN {M.IPTAL_DISI} THEN po.donem_tarihi END) AS son_veri FROM order_items oi "
        "JOIN purchase_orders po ON po.id = oi.order_id WHERE oi.tesis_id IS NOT NULL GROUP BY oi.tesis_id) x ON x.tid = t.id "
        f"{kosul} ORDER BY c.code, t.tesis_anahtari, t.id{sinir}", prm + sprm)]
    for s in satirlar:
        s["ad_kaynak"] = _tesis_ad_kaynagi(s)
    return satirlar


def _tesis_ad_kaynagi(s: dict) -> str:
    """Görünen adın kaynağı: panel | dokum | kod. Öncelik `database.tesis_ad_gorunumu_sql` ile aynı (boşluk boş sayılır)."""
    if (s.get("ad_panel") or "").strip():
        return "panel"
    return "dokum" if (s.get("aciklama") or "").strip() else "kod"


@router.get("/tesisler")
def get_tesisler(sayfa: int = Query(1, ge=1, le=1_000_000), boyut: int = Query(TESIS_LISTE_BOYU, ge=1, le=500), user=Depends(tanimlar_yetkisi)):
    """Tesis listesi ve adları, sayfalı (`toplam`, `sayfa`, `boyut`). Satırlar yetki görünümünden: kapsam dışı tesis görünmez.
    `ozet`: sayfadan bağımsız üst şerit; kalem sayıları iptal dışı, atanmamış kalem hiçbir tesise girmez. Kapı kapalıyken de açılır."""
    conn = get_db()
    try:
        toplam = conn.execute("SELECT COUNT(*) FROM tesisler t JOIN companies c ON c.id = t.company_id").fetchone()[0]
        satirlar = _tesis_satirlari(conn, boyut=boyut, atla=(sayfa - 1) * boyut)
        k = conn.execute(f"SELECT COUNT(CASE WHEN {M.IPTAL_DISI} AND oi.tesis_id IS NOT NULL THEN oi.id END) AS atanmis, "
                         f"COUNT(CASE WHEN {M.IPTAL_DISI} AND oi.tesis_id IS NULL THEN oi.id END) AS atanmamis "
                         "FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id").fetchone()
        a = conn.execute("SELECT COUNT(DISTINCT t.company_id) AS firma, "
                         "COUNT(CASE WHEN COALESCE(NULLIF(TRIM(m.ad_panel), ''), NULLIF(TRIM(m.aciklama), '')) IS NULL THEN 1 END) AS adsiz "
                         "FROM tesisler t JOIN main.tesisler m ON m.id = t.id JOIN companies c ON c.id = t.company_id").fetchone()
        return {"toplam": toplam, "sayfa": sayfa, "boyut": boyut, "tesisler": satirlar,
                "ozet": {"tesis": toplam, "firma": a["firma"], "adsiz": a["adsiz"], "kalem_atanmis": k["atanmis"], "kalem_atanmamis": k["atanmamis"],
                         "boyut_acik": tesis_svc.boyut_acik(conn)},
                "basis": {"rule": "kod degismez, yalniz adlandirilir; ad onceligi panel > dokum aciklamasi > kod",
                          "scope": "isteğin yetki kapsami", "kayit": toplam,
                          "turetilmis": tesis_svc.turetilmis_sayilari(conn)}}
    finally:
        conn.close()


@router.put("/tesisler/{tesis_id}")
def put_tesis(tesis_id: int, body: dict, request: Request, user=Depends(tanimlar_yetkisi)):
    """{ad_panel} — panel adını yazar; boş ya da null paneli temizler (döküm açıklaması ya da kod görünür)."""
    if not isinstance(body, dict) or "ad_panel" not in body:
        raise HTTPException(400, "Gövde {ad_panel} olmalı")
    ad = body["ad_panel"]
    if ad is not None and not isinstance(ad, str):
        raise HTTPException(400, f"Ad en çok {ETIKET_UZUNLUK} karakter metin olmalı")
    ad = (ad or "").strip() or None
    if ad is not None and (len(ad) > ETIKET_UZUNLUK or any(ord(c) < 32 for c in ad)):
        raise HTTPException(400, f"Ad en çok {ETIKET_UZUNLUK} karakter metin olmalı")
    conn = get_db()
    try:
        var = _tesis_satirlari(conn, tesis_id)
    finally:
        conn.close()
    if not var:
        raise HTTPException(404, "Tesis bulunamadı")
    kod = f"{var[0]['company_code']} / {var[0]['tesis_kodu']}"
    with yonetim_denetimi(request, "sozluk_kaydet" if ad else "sozluk_sil", user=user, target="tesis",
                          detail={"tesis_id": tesis_id, "kod": kod, "ad": ad}):
        conn = get_db()
        try:
            conn.execute("UPDATE main.tesisler SET ad_panel = ? WHERE id = ?", (ad, tesis_id))
            conn.commit()
            I.onbellek_temizle()    # içgörü dizini tesis etiketini önbellekte tutar
            return _tesis_satirlari(conn, tesis_id)[0]
        finally:
            conn.close()


# ── Grup şirketi VKN listesi (Tur 80-A, pano yanıtı madde 2) ───────────────────────────────────────────────────────────
# Liste tüm firmaların tedarikçi işaretini değiştirir: yalnız yönetici (Tanımlar izni devredilebilir, bu devredilmez).
GRUP_VKN_LISTE_BOYU = 50


@router.get("/grup-vkn")
def get_grup_vkn(sayfa: int = Query(1, ge=1, le=1_000_000), boyut: int = Query(GRUP_VKN_LISTE_BOYU, ge=1, le=500),
                 user=Depends(require_admin)):
    """Sayfalı VKN listesi; her satırda eşleşen tedarikçi sayısı, `ozet`: sayfadan bağımsız tedarikçi sayıları."""
    conn = get_db()
    try:
        return grup_vkn_svc.liste(conn, sayfa, boyut)
    finally:
        conn.close()


@router.post("/grup-vkn")
def post_grup_vkn(body: dict, request: Request, user=Depends(require_admin)):
    """{vkn}: 10-11 hane rakam; geçersiz ya da tekrar 400. Eklenince eşleşen tedarikçiler `is_group_co=1`. Harcama toplamı değişmez."""
    try:
        vkn = grup_vkn_svc.vkn_temizle(body.get("vkn"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    conn = get_db()
    try:
        if grup_vkn_svc.kayitli_mi(conn, vkn):
            raise HTTPException(400, grup_vkn_svc.HATA_TEKRAR)
    finally:
        conn.close()
    with yonetim_denetimi(request, "sozluk_kaydet", user=user, target="grup_vkn", detail={"vkn": vkn}):
        conn = get_db()
        try:
            degisen = grup_vkn_svc.ekle(conn, vkn, user.get("username"))
            conn.commit()
            I.onbellek_temizle()
            return {"vkn": vkn, "degisen_tedarikci": degisen}
        finally:
            conn.close()


@router.delete("/grup-vkn/{vkn}")
def delete_grup_vkn(vkn: str, request: Request, user=Depends(require_admin)):
    """Listeden çıkarır; eşleşen tedarikçilerin işareti kalkar. Listede yoksa 404."""
    conn = get_db()
    try:
        var = conn.execute("SELECT 1 FROM main.grup_vkn WHERE vkn = ?", (vkn,)).fetchone()
    finally:
        conn.close()
    if not var:
        raise HTTPException(404, "Bu VKN listede yok")
    with yonetim_denetimi(request, "sozluk_sil", user=user, target="grup_vkn", detail={"vkn": vkn}):
        conn = get_db()
        try:
            degisen = grup_vkn_svc.sil(conn, vkn)
            conn.commit()
            I.onbellek_temizle()
            return {"vkn": vkn, "degisen_tedarikci": degisen}
        finally:
            conn.close()


# ── Birim eşleme (Tur 42 K2) ───────────────────────────────────────────────────
# Veride aynı ölçü birimi farklı yazılmış olabilir (AD / ADET, MT / M). Yönetici eş birimi kanonik birime bağlar; hesaplar
# (miktar toplamı, ortalama birim fiyat, fiyat geçmişi serisi, tasarruf birim şartı, rapor Miktar ölçüleri, dönem özeti)
# TEK kuraldan (metrikler.birim_sql / birim) okur. Kayıt kod sözlüğü tablosunda (alan M.BIRIM_ESLEME_ALANI) — yeni tablo
# yok. Sistem yalnız ÖNERİR (yazım farkı / kısaltma benzerliği); koda sabit birim sözlüğü YOK. Zincir kurulmaz.
BIRIM_UZUNLUK = 40
BIRIM_ONERI_EN_COK = 100
_TR_KATLA = str.maketrans("İIıŞşĞğÜüÖöÇç", "IIISSGGUUOOCC")


def _birim_katla(b: str) -> str:
    """Öneri için kaba anahtar: büyük harf + Türkçe harf katlama + harf/rakam dışı (nokta, boşluk, tire) atılır."""
    return "".join(ch for ch in b.translate(_TR_KATLA).upper() if ch.isalnum())


def _alt_dizi_mi(kisa: str, uzun: str) -> bool:
    it = iter(uzun)
    return all(ch in it for ch in kisa)


def _birim_oneri_nedeni(a: str, b: str) -> Optional[str]:
    """İki birim olası eş mi (öneri; uygulanmaz): yazım farkı (büyük/küçük harf, nokta, Türkçe harf) ya da kısaltma
    benzerliği (ilk harf aynı, rakamlar aynı, kısa olanın harfleri uzunun içinde sırayla geçer: AD ↔ ADET, MT ↔ METRE)."""
    ka, kb = _birim_katla(a), _birim_katla(b)
    if not ka or not kb:
        return None
    if ka == kb:
        return "yazım farkı"
    rk = lambda x: "".join(ch for ch in x if ch.isdigit())          # noqa: E731
    ha, hb = ("".join(ch for ch in x if not ch.isdigit()) for x in (ka, kb))
    kisa, uzun = sorted((ha, hb), key=len)
    if rk(ka) == rk(kb) and kisa and kisa[0] == uzun[0] and len(kisa) < len(uzun) and _alt_dizi_mi(kisa, uzun):
        return "kısaltma benzerliği"
    return None


def birim_onerileri(sayilar: dict, esleme: dict) -> list:
    """[{birimler: [a, b], kanonik, neden}] — en çok kalemli birim kanonik önerilir. Zaten aynı kanoniğe çözülen çift
    önerilmez. En çok BIRIM_ONERI_EN_COK çift (kalem sayısı büyük olan önce)."""
    birimler = sorted(sayilar, key=lambda b: (-sayilar[b], b))[:1000]
    out = []
    for i, a in enumerate(birimler):
        for b in birimler[i + 1:]:
            if esleme.get(a, a) == esleme.get(b, b):
                continue
            neden = _birim_oneri_nedeni(a, b)
            if neden:
                out.append({"birimler": [a, b], "kanonik": a, "neden": neden})
            if len(out) >= BIRIM_ONERI_EN_COK:
                return out
    return out


@router.get("/birim-esleme")
def get_birim_esleme(user=Depends(tanimlar_yetkisi)):
    """Veride geçen ölçü birimleri (eşleme ÖNCESİ, BIRIM_KURALI ile normalleşmiş) + kalem/teklif sayısı + eşlemeler +
    olası eş önerileri. Yalnız yönetici (tüm veri)."""
    conn = get_db()
    try:
        es = M.birim_eslemesi(conn)
        sayilar = {}
        for kaynak, tablo in (("kalem", "order_items"), ("teklif", "quotes")):
            for b, n in conn.execute(f"SELECT {M.birim_ham_sql('x')} AS b, COUNT(*) FROM {tablo} x GROUP BY b"):
                sayilar.setdefault(b, {"kalem": 0, "teklif": 0})[kaynak] = n
    finally:
        conn.close()
    bos = sayilar.pop("", {"kalem": 0, "teklif": 0})
    for b in es:
        sayilar.setdefault(b, {"kalem": 0, "teklif": 0})
    liste = [{"birim": b, "kalem": x["kalem"], "teklif": x["teklif"], "kanonik": es.get(b),
              "esler": sorted(k for k, v in es.items() if v == b)}
             for b, x in sorted(sayilar.items(), key=lambda t: (-t[1]["kalem"] - t[1]["teklif"], t[0]))]
    return {"birimler": liste,
            "eslemeler": [{"birim": k, "kanonik": v} for k, v in sorted(es.items())],
            "oneriler": birim_onerileri({b: x["kalem"] + x["teklif"] for b, x in sayilar.items()}, es),
            "birimsiz": bos,
            "basis": {"kural": f"{M.BIRIM_KURALI} · {M.BIRIM_ESLEME_KURALI}",
                      "oneri": "öneri yalnız benzerliktir (yazım farkı / kısaltma); yönetici onaylamadan uygulanmaz",
                      "sayilar": "kalem = sipariş kalemi, teklif = teklif satırı (iptal dahil, tüm veri)",
                      "scope": "tum veri"}}


def _birim_degeri(v, ad: str) -> str:
    b = M.birim(v) if isinstance(v, str) else ""
    if not b or len(b) > BIRIM_UZUNLUK or any(ord(c) < 32 for c in b):
        raise HTTPException(400, f"{ad} geçerli bir ölçü birimi değil (harf içermeli, 1–{BIRIM_UZUNLUK} karakter)")
    return b


@router.post("/birim-esleme")
def put_birim_esleme(body: dict, request: Request, user=Depends(tanimlar_yetkisi)):
    """{birim, kanonik} — birimi kanonik birime bağlar (varsa hedefini değiştirir). Zincir yok: kanonik başka birime
    eşli olamaz, başka birimlerin kanoniği olan birim eşlenemez."""
    if not isinstance(body, dict):
        raise HTTPException(400, "Gövde {birim, kanonik} olmalı")
    birim, kanonik = _birim_degeri(body.get("birim"), "Birim"), _birim_degeri(body.get("kanonik"), "Kanonik birim")
    if birim == kanonik:
        raise HTTPException(400, "Birim kendisine eşlenemez")
    conn = get_db()
    try:
        es = M.birim_eslemesi(conn)
    finally:
        conn.close()
    if kanonik in es:
        raise HTTPException(400, f"{kanonik} zaten {es[kanonik]} birimine eşli — kanonik olarak {es[kanonik]} seçin")
    if any(v == birim for v in es.values()):
        raise HTTPException(400, f"{birim} başka birimlerin kanoniği — önce o eşlemeleri kaldırın")
    with yonetim_denetimi(request, "birim_esleme_kaydet", user=user, target=birim,
                          detail={"birim": birim, "kanonik": kanonik, "onceki": es.get(birim)}):
        conn = get_db()
        try:
            conn.execute("INSERT INTO code_dictionary(field, code, label) VALUES(?,?,?) "
                         "ON CONFLICT(field, code) DO UPDATE SET label=excluded.label, updated_at=datetime('now')",
                         (M.BIRIM_ESLEME_ALANI, birim, kanonik))
            conn.commit()
        finally:
            conn.close()
    I.onbellek_temizle()                    # içgörü dizini birim anahtarını önbellekte tutar — eski eşlemeyle kalmasın
    return {"ok": True, "birim": birim, "kanonik": kanonik}


@router.post("/birim-esleme/sil")
def delete_birim_esleme(body: dict, request: Request, user=Depends(tanimlar_yetkisi)):
    """{birim} — eşlemeyi kaldırır; birim yeniden kendi adıyla ayrı hesaplanır."""
    if not isinstance(body, dict):
        raise HTTPException(400, "Gövde {birim} olmalı")
    birim = _birim_degeri(body.get("birim"), "Birim")
    conn = get_db()
    try:
        onceki = M.birim_eslemesi(conn).get(birim)
    finally:
        conn.close()
    if onceki is None:
        raise HTTPException(404, "Birim eşlemesi bulunamadı")
    with yonetim_denetimi(request, "birim_esleme_sil", user=user, target=birim,
                          detail={"birim": birim, "kanonik": onceki}):
        conn = get_db()
        try:
            conn.execute("DELETE FROM code_dictionary WHERE field=? AND code=?", (M.BIRIM_ESLEME_ALANI, birim))
            conn.commit()
        finally:
            conn.close()
    I.onbellek_temizle()
    return {"ok": True, "birim": birim, "kanonik": onceki}


@router.get("/nakliye/oneri")
def nakliye_oneri(_=Depends(require_admin)):
    """Veri girişi (Mesaj 29 §2.6): nakliye kalemi kuralı ÖNERİSİ veriden (en sık nakliye/navlun/kargo adları ve kod son
    ekleri) + mevcut kural. Öneri kendiliğinden kural olmaz; kullanıcı PUT /nakliye/kural ile onaylar."""
    from app.services.analytics import nakliye as N
    conn = get_db()
    try:
        from app.services.analytics import metrikler as M
        return {**N.oneri(conn), "pencere_gun": int(M.ayar(conn, N.PENCERE_AYAR)), "bt": N.bt_sutunlari(conn)}
    finally:
        conn.close()


@router.post("/nakliye/onizle")
def nakliye_onizle(body: dict, _=Depends(require_admin)):
    """Mesaj 29 (m29b) — Ayarlar canlı önizleme: KAYDEDİLMEMİŞ kurallar (+ isteğe bağlı ± N gün) ile her kuralın
    eşleştirdiği kalem/sipariş/TL, örnek ürünler ('nakliye olmayabilir' işaretli) ve kesin/olası/bağlanamayan sınıfları.
    Hiçbir şey yazmaz; doğrulama PUT /nakliye/kural ile aynı."""
    from app.services.analytics import nakliye as N
    try:
        kurallar = N.kural_dogrula(body.get("kurallar"))
        gun = body.get("pencere_gun")
        gun = None if gun is None else int(gun)
        if gun is not None and not 0 <= gun <= 365:
            raise ValueError("± gün 0–365 olmalı")
    except (ValueError, TypeError) as e:
        raise HTTPException(400, f"Nakliye kuralı geçersiz: {e}")
    conn = get_db()
    try:
        return N.onizle(conn, kurallar, gun)
    finally:
        conn.close()


@router.put("/nakliye/kural")
def nakliye_kural(body: dict, request: Request, user=Depends(require_admin)):
    """Nakliye kalemi kuralı (settings.nakliye_kalem_kurali): [{tur: kod|ad|malzeme_grubu, deger}] — doğrulanır, boş
    liste = kural yok (hiçbir kalem nakliye sayılmaz)."""
    from app.services.analytics import nakliye as N
    try:
        kurallar = N.kural_dogrula(body.get("kurallar"))
    except (ValueError, TypeError) as e:
        raise HTTPException(400, f"Nakliye kuralı geçersiz: {e}")
    with yonetim_denetimi(request, "ayar_degistir", user=user, target=N.AYAR, detail={"kural_sayisi": len(kurallar)}):
        conn = get_db()
        try:
            conn.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                         (N.AYAR, json.dumps(kurallar, ensure_ascii=False)))
            conn.commit()
        finally:
            conn.close()
    return {"ok": True, "kurallar": kurallar}


_EVRAK_TUMU = ("[]", "tüm tipler", "tum tipler")
_EVRAK_YASAK = set("[]{}\"'")


def _evrak_listesi(v) -> str:
    """Tur 45-E `teklif_analizi_evrak_tipleri`: liste ya da virgülle ayrılmış metin → JSON kod listesi. "" = ayarı kaldır
    (varsayılan döner); "[]" / boş liste / "Tüm tipler" = tüm evrak tipleri (AÇIK kabul). 45-E2 B6: bozuk JSON
    ("[PO001"), köşeli/tırnaklı kod ve yalnız ayırıcıdan oluşan girdi (",") 400 — kısıt sessizce kalkmaz/bozulmaz."""
    if v is None or (isinstance(v, str) and bosluk_kirp(v) == ""):
        return ""
    hata = f"{TEKLIF_EVRAK_AYARI}: evrak tipi kodu listesi ya da virgülle ayrılmış metin bekleniyor"
    if isinstance(v, str):
        ham = bosluk_kirp(v)
        if ham.casefold() in _EVRAK_TUMU or ham.replace(" ", "") == "[]":
            return "[]"
        if ham[:1] in ("[", '"', "{"):
            try:
                v = json.loads(ham)
            except ValueError:
                raise HTTPException(400, f"{hata} (bozuk JSON)")
        else:
            v = ham.split(",")
    if isinstance(v, str):
        v = v.split(",")
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise HTTPException(400, hata)
    if not v:
        return "[]"                                  # açık boş liste = tüm tipler
    kodlar = sorted({bosluk_kirp(x).upper() for x in v if bosluk_kirp(x)})
    if not kodlar:
        raise HTTPException(400, f"{hata} (kod yok — tüm tipler için \"Tüm tipler\" ya da [] gönderin)")
    if any(_EVRAK_YASAK & set(x) for x in kodlar):
        raise HTTPException(400, f"{hata} (kodda köşeli parantez / tırnak olamaz)")
    if any(len(x) > 64 for x in kodlar):
        raise HTTPException(400, f"{TEKLIF_EVRAK_AYARI}: kod en çok 64 karakter")
    return json.dumps(kodlar, ensure_ascii=False)


@router.get("/")
def get_settings(_=Depends(require_admin)):
    conn = get_db()
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    conn.close()
    return {r["key"]: r["value"] for r in rows}


# Tur 47 B (karar 2026-10-09): miktar toleransı TEK eşik — tam teslim, fazla/eksik teslim, fatura miktar farkı. Değer
# kanonik sayı olarak yazılır (SQL eşi metrikler.tolerans_sql yalnız rakam + nokta okur); 0–100 arası.
TOLERANS_AYARI = "miktar_toleransi_yuzde"


def _tolerans_degeri(v) -> str:
    s = str(v if v is not None else "").strip().replace(",", ".")
    if s == "":
        return ""                                    # boş = varsayılana dön (%20)
    try:
        f = float(s)
    except ValueError:
        raise HTTPException(400, "Miktar toleransı sayı olmalı (ör. 20)")
    if not (0.0 <= f <= 100.0):                      # NaN/sonsuz da buraya düşer
        raise HTTPException(400, "Miktar toleransı 0 ile 100 arasında olmalı (yüzde)")
    return str(int(f)) if f.is_integer() else ('%.6f' % f).rstrip('0').rstrip('.')


# Tur 89: fatura fiyat farkı bandı K (metrikler.FATURA_FARK_BANDI_AYARI) — 1 < K ≤ 100, dışı 422 (K = 1 bandı kapatır, çok
# büyük K her oranı "fark" sayar). Boş = varsayılana dön.
FARK_BANDI_UST = 100.0


def _fark_bandi_degeri(v) -> str:
    s = str(v if v is not None else "").strip().replace(",", ".")
    if s == "":
        return ""
    try:
        f = float(s)
    except ValueError:
        raise HTTPException(422, "Fatura fiyat farkı bandı sayı olmalı (ör. 2)")
    if not (1.1 <= f <= FARK_BANDI_UST):             # NaN/sonsuz da buraya düşer; alt sınır ayar_kayit ile aynı (1,1)
        raise HTTPException(422, f"Fatura fiyat farkı bandı en az 1,1, en çok {FARK_BANDI_UST:.0f} olmalı (kat)")
    return str(int(f)) if f.is_integer() else ('%.6f' % f).rstrip('0').rstrip('.')


# Tur 90-B: fatura kur toleransı % (metrikler.FATURA_KUR_TOL_AYARI) — 0 ≤ % ≤ 25, dışı 422 (çok büyük tolerans kur
# farkını fiyat farkı sayılmaz diye yutar). Boş = varsayılana dön.
def _kur_tolerans_degeri(v) -> str:
    s = str(v if v is not None else "").strip().replace(",", ".")
    if s == "":
        return ""
    try:
        f = float(s)
    except ValueError:
        raise HTTPException(422, "Fatura kur toleransı sayı olmalı (ör. 3)")
    if not (0 <= f <= M.FATURA_KUR_TOL_UST):         # NaN/sonsuz da buraya düşer; sınırlar ayar_kayit ile aynı (0–25)
        raise HTTPException(422, f"Fatura kur toleransı en az 0, en çok {M.FATURA_KUR_TOL_UST:.0f} olmalı (%)")
    return str(int(f)) if f.is_integer() else ('%.6f' % f).rstrip('0').rstrip('.')


# Tur 82 (D8): aday cari kod önekleri (`importer.ADAY_ONEK_AYARI`) — virgüllü önek listesi, kimlik anahtarı biçiminde
# (büyük harf, boşluksuz; `importer.aday_onekleri_coz` ile aynı) yazılır. "" = kural kapalı (geçerli). Boş parça,
# 1–5 harf/rakam dışı önek, 10'dan çok önek ya da değersiz istek 422: biçimsiz değer kuralı sessizce kapatmasın.
ADAY_ONEK_EN_COK = 10
_ADAY_ONEK_DESEN = re.compile(r"[^\W_]{1,5}")


def _aday_onek_degeri(v) -> str:
    from app.services.kimlik import numara_anahtari
    if v is None:
        raise HTTPException(422, "Aday cari kod önekleri: değer gönderilmedi (kuralı kapatmak için boş metin gönderin)")
    if not isinstance(v, str):
        raise HTTPException(422, "Aday cari kod önekleri metin olmalı (ör. A veya A, X)")
    if not v.strip():
        return ""
    parcalar = [x.strip() for x in v.split(",")]
    if any(not x for x in parcalar):
        raise HTTPException(422, "Aday cari kod önekleri: boş önek olamaz (virgüller arasında önek yazın, ör. A, X)")
    hatali = [x for x in parcalar if not _ADAY_ONEK_DESEN.fullmatch(x)]
    if hatali:
        raise HTTPException(422, f"Aday cari kod öneki 1–5 harf ya da rakam olmalı: {hatali[0][:20]}")
    out: List[str] = []
    for x in parcalar:
        k = numara_anahtari(x)
        if k not in out:
            out.append(k)
    if len(out) > ADAY_ONEK_EN_COK:
        raise HTTPException(422, f"Aday cari kod önekleri en çok {ADAY_ONEK_EN_COK} önek olabilir")
    return ",".join(out)


@router.put("/{key}")
def set_setting(key: str, body: dict, request: Request, user=Depends(require_admin)):
    if key == TEKLIF_EVRAK_AYARI:
        value = _evrak_listesi(body.get("value"))
    elif key == TOLERANS_AYARI:
        value = _tolerans_degeri(body.get("value"))
    elif key == M.FATURA_FARK_BANDI_AYARI:
        value = _fark_bandi_degeri(body.get("value"))
    elif key == M.FATURA_KUR_TOL_AYARI:
        value = _kur_tolerans_degeri(body.get("value"))
    elif key == ADAY_ONEK_AYARI:
        value = _aday_onek_degeri(body.get("value"))
    elif key == "sirket_adi":                       # Tur 94-C: baskı başlığı + Ayarlar › Sistem (kurulumda da yazılır)
        from app.routers.kurulum import sirket_adi_dogrula
        value = sirket_adi_dogrula(body.get("value"))
    elif key in ("kurulum", "ornek_veri"):          # Tur 94-C: kurulum bayrağı / örnek firma kimliği yalnız kendi uçlarından
        raise HTTPException(400, "Bu ayar buradan değiştirilemez")
    else:
        value = str(body.get("value", ""))
    # Değer kayda YAZILMAZ (ileride ERP bağlantı sırrı gibi ayarlar da buradan geçebilir) — İSTİSNA: metrikler.AYARLAR
    # eşikleri (sayı, sır değil): Tur 47 B değişiklik kaydı kim / ne zaman (audit_log) + eski → yeni değer. Tur 82:
    # aday cari kod önekleri de (sır değil) eski → yeni yazılır.
    detail = {"deger_uzunlugu": len(value)}
    acik = key in M.AYARLAR or key == ADAY_ONEK_AYARI
    conn = get_db()
    try:
        eski = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone() if acik else None
    finally:
        conn.close()
    if key in M.AYARLAR:
        detail = {"eski": eski[0] if eski else None, "yeni": value, "varsayilan": M.AYARLAR[key][0]}
    elif key == ADAY_ONEK_AYARI:
        detail = {"eski": eski[0] if eski else None, "yeni": value, "varsayilan": ADAY_ONEK_VARSAYILAN}
    with yonetim_denetimi(request, "ayar_degistir", user=user, target=key, detail=detail):
        conn = get_db()
        try:
            conn.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value)
            )
            conn.commit()
        finally:
            conn.close()
    if key in M.AYARLAR:
        I.onbellek_temizle()          # eşik değişince TÜM raporlar yeni eşikle (tarihli eşik yok — karar 2026-10-09)
    return {"ok": True}


@router.get("/templates")
def list_templates(_=Depends(iceri_aktar_yetkisi)):
    conn = get_db()
    rows = conn.execute(
        "SELECT id, name, data_type, mapping, header_row, skip_rows, created_at FROM import_templates ORDER BY name"
    ).fetchall()
    conn.close()
    import json
    from app.services.importer import guncel_esleme, veri_turu   # T16B: orders_sa/sd → orders · T31C: satinalmaci → buyer
    return [dict(r) | {"mapping": guncel_esleme(r["data_type"], json.loads(r["mapping"])),
                       "data_type": veri_turu(r["data_type"])} for r in rows]


@router.post("/templates")
def save_template(body: dict, request: Request, user=Depends(iceri_aktar_yetkisi)):
    from app.services.importer import veri_turu          # T16B: eski orders_sa / orders_sd → orders
    with yonetim_denetimi(request, "sablon_kaydet", user=user, target=body.get("name"),
                          detail={"veri_turu": body.get("data_type")}):
        conn = get_db()
        try:
            conn.execute(
                "INSERT INTO import_templates(name, data_type, mapping, header_row, skip_rows) "
                "VALUES(?,?,?,?,?) ON CONFLICT(name, data_type) DO UPDATE SET "
                "mapping=excluded.mapping, header_row=excluded.header_row, skip_rows=excluded.skip_rows",
                (body["name"], veri_turu(body["data_type"]), json.dumps(body["mapping"]),
                 body.get("header_row", 0), body.get("skip_rows", 0))
            )
            conn.commit()
        finally:
            conn.close()
    return {"ok": True}


@router.delete("/templates/{template_id}")
def delete_template(template_id: int, request: Request, user=Depends(iceri_aktar_yetkisi)):
    with yonetim_denetimi(request, "sablon_sil", user=user, target=template_id) as kayit:
        conn = get_db()
        try:
            r = conn.execute("SELECT name, data_type FROM import_templates WHERE id=?", (template_id,)).fetchone()
            if r is None:                                 # Tur 18E4: olmayan şablon 404 (sessiz "ok" değil)
                raise HTTPException(404, "Şablon bulunamadı")
            kayit.detail |= {"ad": r["name"], "veri_turu": r["data_type"]}
            conn.execute("DELETE FROM import_templates WHERE id=?", (template_id,))
            conn.commit()
        finally:
            conn.close()
    return {"ok": True}


# ── Veri yönetimi (Tur 14F; Mesaj 13 A5/A6) ─────────────────────────────────────────────────────────────────────
# Eski `DELETE /data/{target}` (yedeksiz, sayımsız, elle tablo listesi) KALDIRILDI: tüm silme bu akıştan geçer.
# Akış: kapsam → deneme sayımı (motor yürütür + geri sarar) → uygula: sayım YENİDEN hesaplanır, onay metni sunucuda
# doğrulanır → otomatik yedek (başarısızsa işlem YOK) → tek işlem → denetim kaydı (kim, ne, kapsam, tablo başına
# satır, yedek adı). Motor: app/services/veri_yonetimi.py.

_YEDEK_SEBEBI = {"geri_al": "oncesi-geri-al", "sil": "oncesi-sil", "sifirla": "oncesi-sifirla",
                 "fabrika": "oncesi-fabrika", "yetim": "oncesi-sil"}      # yetim temizliği = silme (aynı saklama)


def _kapsam_al(body: dict) -> dict:
    if not isinstance(body, dict):
        raise HTTPException(400, "Kapsam nesnesi bekleniyor")
    k = {"islem": body.get("islem")}
    for a in ("run_id", "firmalar", "turler", "baslangic", "bitis", "sonrakiler"):
        if body.get(a) not in (None, "", []):
            k[a] = body[a]
    if "firmalar" in k and (not isinstance(k["firmalar"], list)
                            or not all(isinstance(f, int) and not isinstance(f, bool) for f in k["firmalar"])):
        raise HTTPException(400, "firmalar: firma kimliği listesi")
    if "turler" in k and not isinstance(k["turler"], list):
        raise HTTPException(400, "turler: liste")
    return k


def _onay_beklenen(kapsam: dict) -> str:
    """Kullanıcının yazması gereken onay metni (sunucuda doğrulanır — istemci metnine güvenilmez)."""
    islem = kapsam.get("islem")
    if islem in ("sifirla", "fabrika"):
        return vy.ONAY_SIFIRLA
    if islem == "geri_al":
        return f"#{kapsam.get('run_id')}"
    firmalar = kapsam.get("firmalar") or []
    if len(firmalar) == 1:
        conn = get_db()
        try:
            r = conn.execute("SELECT name FROM companies WHERE id=?", (firmalar[0],)).fetchone()
        finally:
            conn.close()
        if r:
            return str(r["name"]).strip()
    return vy.ONAY_SIL


def _vy_hata(e: "vy.VeriYonetimiHatasi"):
    raise HTTPException(e.durum, e.mesaj)


# "Son yükleme" adayı: gerçek (kuru değil) ve veri YAZMIŞ olabilecek kayıt. Hiçbir şey yazmadığını KENDİ söyleyen kayıt
# (eklenen = güncellenen = 0 · ya da hata verip yazma sayısı hiç işlenmemiş) aday değildir — yoksa yarım paketin hata
# veren kaynağı ya da 0 satırlık dosya, gerçekten veri yazan son yüklemenin geri alınmasını kilitlerdi. Sayıları
# bilinmeyen (NULL, hatasız) kayıt "yazmış olabilir" sayılır ve aday KALIR (güvenli taraf: kilitler, serbest bırakmaz).
SON_YUKLEME_KOSULU = ("COALESCE(dry_run, 0) = 0 AND NOT ("
                      "(eklenen IS NOT NULL OR guncellenen IS NOT NULL OR COALESCE(hata, 0) > 0) "
                      "AND COALESCE(eklenen, 0) = 0 AND COALESCE(guncellenen, 0) = 0)")


# Tur 53 R5 ek (KAPI: adım adım geri alma, ŞEMASIZ): "geri alındı" bilgisi denetim kaydından okunur — `_veri_uygula`
# her işlemi `yonetim_denetimi(action="veri_geri_al", detail={"kapsam": {"run_id": …}})` ile yazar; ok=1 yalnız işlem
# BAŞARIYLA bittiyse (HTTPException / istisna → ok=0, yarıda ölen süreç → ok=0 "basliyor"). Son başarılı yedeğe dönüşten
# ("geri_donus", ok=1) ÖNCEKİ geri alma kayıtları sayılmaz: dönüş veri tablolarını (yükleme kayıtları dahil) eski hâline
# getirir, denetim kaydını getirmez — eski kayıt "geri alındı" derse geri gelen yüklemeyi atlatırdı (güvenli taraf: kilitler).
GERI_AL_EYLEMI = vy.GERI_AL_EYLEMI


def geri_alinan_yuklemeler(conn) -> set:
    return vy.geri_alinan_yuklemeler(conn)


def son_geri_alinabilir(conn, geri_alinan: Optional[set] = None):
    """"Son yükleme" = veri yazmış olabilecek (SON_YUKLEME_KOSULU) ve başarıyla geri alınmamış en yeni yükleme."""
    ga = geri_alinan if geri_alinan is not None else geri_alinan_yuklemeler(conn)
    for r in conn.execute(f"SELECT id, kaynak_ad, data_type FROM import_runs WHERE {SON_YUKLEME_KOSULU} "
                          "ORDER BY id DESC"):
        if r["id"] not in ga:
            return r
    return None


def son_yukleme_kapisi(run_id) -> None:
    """Tur 53 R5 (KAPI kararı): yalnız SON yükleme geri alınır — istemcideki kısıt eski bağlantıyla
    (`islem=geri_al&run=`) aşılmasın diye sunucuda da zorlanır. Adım adım: son yükleme geri alınınca bir öncekisi
    "son" olur. Başarıyla geri alınmış yükleme yeniden geri alınamaz (409). Var olmayan / kuru yükleme burada geçer:
    motor kendi 404/400 nedenini verir. Daha eski bir duruma dönüş yedekten (Yedekler › Tehlikeli işlemler)."""
    try:
        rid = int(run_id)
    except (TypeError, ValueError):
        return
    conn = get_db()
    try:
        run = conn.execute("SELECT id, dry_run FROM import_runs WHERE id=?", (rid,)).fetchone()
        if run is None or run["dry_run"]:
            return
        ga = geri_alinan_yuklemeler(conn)
        son = son_geri_alinabilir(conn, ga)
    finally:
        conn.close()
    if rid in ga:
        raise HTTPException(409, f"#{rid} zaten geri alındı — yeniden geri alınmaz. Daha eski bir duruma dönmek için "
                                 f"önceki yüklemeyi geri alın ya da Yedekler › Tehlikeli işlemler'den yedeğe dönün.")
    if son is None or rid >= son["id"]:
        return
    ad = " · ".join(str(x) for x in (son["kaynak_ad"], son["data_type"]) if x)
    raise HTTPException(409, f"Yalnız son yükleme geri alınır: #{rid} en son yükleme değil (son yükleme #{son['id']}"
                             f"{f' — {ad}' if ad else ''}). Daha eski bir duruma dönmek için Yedekler › Tehlikeli "
                             f"işlemler'den yedeğe dönün.")


@router.get("/veri/durum")
def veri_durum(_=Depends(require_admin)):
    """Veri yönetimi ekranı: son yedek, firmalar, veri türleri, ilk yönetici, satır sayıları."""
    conn = get_db()
    try:
        firmalar = [dict(r) for r in conn.execute("SELECT id, code, name FROM companies ORDER BY code")]
        sayilar = {tur: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for tur, (t, _e) in vy.TURLER.items()}
        ilk = conn.execute("SELECT id, username FROM users WHERE role='admin' AND is_active=1 ORDER BY id LIMIT 1").fetchone()
    finally:
        conn.close()
    yedekler = backup_svc.list_backups()
    return {"firmalar": firmalar,
            "turler": [{"tur": k, "etiket": e, "satir": sayilar[k]} for k, (_t, e) in vy.TURLER.items()],
            "son_yedek": yedekler[0] if yedekler else None, "yedek_sayisi": len(yedekler),
            "ilk_yonetici": dict(ilk) if ilk else None}


@router.post("/veri/sayim")
def veri_sayim(body: dict, user=Depends(iceri_aktar_yetkisi)):
    """Deneme sayımı: işlem aynı motorla yürütülür, sayılır ve geri sarılır — hiçbir kayıt değişmez."""
    kapsam = _kapsam_al(body)
    _yalniz_geri_al_devredilir(kapsam, user)
    if kapsam.get("islem") == "geri_al":
        son_yukleme_kapisi(kapsam.get("run_id"))
    try:
        out = vy.calistir(kapsam, uygula=False, kullanici=user)
    except vy.VeriYonetimiHatasi as e:
        _vy_hata(e)
    out["onay_metni"] = _onay_beklenen(kapsam)
    return out


@router.post("/veri/uygula")
def veri_uygula(body: dict, request: Request, user=Depends(iceri_aktar_yetkisi)):
    """Uygula. Tur 15C: gövdedeki `ilerleme_anahtari` ile istek sürerken GET /veri/ilerleme okunur (tablo sırası +
    tablo başına işlenen satır; yarıda kesilirse `geri_sarildi`, hiçbir değişiklik kalmaz)."""
    _yalniz_geri_al_devredilir(_kapsam_al(body), user)    # Tur 53-P6: yönetici dışı ilerleme kaydına da dokunmaz
    anahtar = body.get("ilerleme_anahtari") if isinstance(body, dict) else None
    vy.ilerleme_baslat(str(anahtar)[:64] if anahtar else None, str((body or {}).get("islem") if isinstance(body, dict) else ""))
    try:
        out = _veri_uygula(body, request, user)
    except BaseException:
        vy.ilerleme_hata()
        raise
    vy.ilerleme_evre("bitti")
    if out.get("uygulandi", True) is not False:
        from app.routers import import_ as _imp
        _imp.analiz_isit_baslat()           # Tur 35C: silme / geri alma sonrası arama dizini + analizler arka planda
    return out


@router.get("/veri/ilerleme")
def veri_ilerleme(anahtar: str = "", _=Depends(iceri_aktar_yetkisi)):
    """Süren silme/sıfırlamanın ilerlemesi (salt okur; veri içermez — tablo adı ve satır sayısı).
    Anahtar uygula isteğindeki `ilerleme_anahtari` ile eşleşmezse {"durum": "yok"}."""
    return vy.ilerleme_oku(anahtar or None)


def _yalniz_geri_al_devredilir(kapsam: dict, user) -> None:
    """Tur 53-P6 (S1=B): İçeri aktar izni yalnız SON yüklemeyi geri almayı açar (son_yukleme_kapisi aynen). Silme,
    komple silme, fabrika ayarı ve diğer her işlem YÖNETİCİDE kalır."""
    if kapsam.get("islem") != "geri_al":
        require_admin(user)


def _veri_uygula(body: dict, request: Request, user):
    kapsam = _kapsam_al(body)
    _yalniz_geri_al_devredilir(kapsam, user)
    islem = kapsam.get("islem")
    with yonetim_denetimi(request, f"veri_{islem}", user=user, target=islem,
                          detail={"kapsam": kapsam}) as kayit:
        if islem == "geri_al":          # Tur 53 R5: yalnız son yükleme (409 denetim kaydına düşer)
            son_yukleme_kapisi(kapsam.get("run_id"))
        # 1) sayım yeniden hesaplanır (istemcinin gördüğü sayı bayatsa işlem durur)
        try:
            once = vy.calistir(kapsam, uygula=False, kullanici=user)
        except vy.VeriYonetimiHatasi as e:
            _vy_hata(e)
        beklenen = body.get("beklenen_toplam")
        if beklenen is not None and (int(beklenen) != once["toplam"]
                                     or int(body.get("beklenen_geri_donen") or 0) != once["toplam_geri_donen"]):
            raise HTTPException(409, f"Sayım değişti: deneme sayımından sonra veri değişmiş "
                                     f"(şimdi {once['toplam']} satır). Deneme sayımını yenileyin.")
        if once["toplam"] + once["toplam_geri_donen"] == 0:
            raise HTTPException(409, "Bu kapsamda etkilenecek kayıt yok — işlem yapılmadı, yedek alınmadı")
        # 2) onay metni sunucuda doğrulanır
        if " ".join(str(body.get("onay") or "").split()) != _onay_beklenen(kapsam):
            raise HTTPException(400, "Onay metni eşleşmedi — işlem yapılmadı")
        if beklenen is None:          # 14H ş3: bayat sayım kontrolü atlanamaz
            raise HTTPException(400, "beklenen_toplam zorunlu — önce deneme sayımını alın; işlem yapılmadı")
        if islem == "fabrika":
            conn = get_db()
            try:
                u = conn.execute("SELECT salt, password_hash FROM users WHERE id=?", (user["id"],)).fetchone()
            finally:
                conn.close()
            # Tur 94-G H2: parola denemesi giriş kilidi sayaçlarına bağlı (giriş / şifre değiştirme ile aynı)
            ad, ip, yerel = user["username"], istemci_ip(request), yerel_istek_mi(request)
            kalan, sebep, damga = giris_hakki_ayir(ad, ip, yerel=yerel)
            if kalan:
                raise kilit_hatasi(kalan, sebep)
            try:
                dogru = bool(u) and verify_password(str(body.get("parola") or ""), u["salt"], u["password_hash"])
            except OzetMesgul:
                giris_hakki_iade(ad, ip, damga)
                raise
            if not dogru:
                kilit = giris_hatasi_kaydet(ad, ip, yerel=yerel)
                if kilit:
                    raise kilit_hatasi(giris_kilitli_mi(ad, ip, yerel=yerel), kilit)
                raise HTTPException(403, "Yönetici parolası doğrulanamadı — işlem yapılmadı")
            giris_basarili(ad, ip, damga)
        vy.ilerleme_plan(once)
        vy.ilerleme_evre("yedek")
        # 3) yedek: başarısızsa işlem YOK; içe aktarma / geri dönüş ile aynı anda koşmaz
        try:
            with backup_svc.bakim_kilidi():
                # Tur 53-P7 (KAPI Ş1): "yalnız son yükleme" kapısı kilit İÇİNDE yeniden değerlendirilir — kilit
                # içe aktarmayı dışarıda tutar; kontrol ile uygulama arasında yeni yükleme bitip "son"u değiştiremez
                # (TOCTOU). Kilit öncesi kontrol erken ret + denetim kaydı için kalır.
                if islem == "geri_al":
                    son_yukleme_kapisi(kapsam.get("run_id"))
                try:
                    yedek = backup_svc.create_backup(_YEDEK_SEBEBI[islem])
                except backup_svc.BackupError as e:
                    raise HTTPException(507, f"Yedek alınamadı, işlem çalışmadı. Hiçbir kayıt değişmedi. Neden: {e}")
                kayit.detail["yedek"] = yedek["name"]
                try:
                    out = vy.calistir(kapsam, uygula=True, kullanici=user, yedek_ad=yedek["name"])
                except vy.VeriYonetimiHatasi as e:
                    _vy_hata(e)
                except Exception as e:
                    raise HTTPException(500, f"İşlem geri sarıldı, hiçbir kayıt değişmedi: {type(e).__name__}")
        except backup_svc.BusyError as e:
            raise HTTPException(409, str(e))
        vy.sonrasi(islem)
        kayit.detail |= {"tablolar": {r["tablo"]: r["satir"] for r in out["tablolar"]},
                         "geri_donen": {r["tablo"]: r["satir"] for r in out["geri_donen"]},
                         "toplam": out["toplam"], "liste_kalemi": out["listeler"]["kalem"],
                         # Tur 28-A: kalan ortak kayıt (sebebiyle sayılır) ve sıfırlama sonrası dolu kalan tablolar
                         "kalan_ortak": {r["tablo"]: r["satir"] for r in out.get("kalan_ortak", [])},
                         "kalan_tablolar": {r["tablo"]: r["satir"] for r in out.get("kalan_tablolar", [])}}
    out["yedek"] = yedek
    return out


@router.get("/veri/sifirlama")
def veri_sifirlama(_=Depends(get_current_user)):
    """Son 'tüm veriyi sıfırla / fabrika ayarları' kaydı (boş Özet: kim, ne zaman, hangi yedekten dönülür).
    Veri içermez; yalnız işlem bilgisi."""
    conn = get_db()
    try:
        r = conn.execute("SELECT value FROM settings WHERE key='veri_sifirlama'").fetchone()
    finally:
        conn.close()
    try:
        return {"sifirlama": json.loads(r["value"]) if r else None}
    except (TypeError, ValueError):
        return {"sifirlama": None}


_CAKISMA_TUR = {"purchase_orders": "Sipariş", "requisitions": "Talep", "ledger_balances": "Borç / Alacak"}


@router.get("/anahtar-cakisma")
def anahtar_cakisma(sinir: int = Query(200, ge=1, le=1000), user=Depends(iceri_aktar_yetkisi)):
    """T13K: numarası temizlenince başka (daha küçük kimlikli) kayda düşen, bu yüzden ANAHTARSIZ bırakılan eski
    kayıtlar (silinmez/birleştirilmez). Salt okur: `settings.anahtar_cakisma` özeti + kayıt listesi (tür, ham numara,
    firma, anahtarı taşıyan kayıt). Firma yetkisiyle sınırlı (izinli_firmalar)."""
    from app.database import T13K_KIMLIK
    from app.services.kimlik import numara_anahtari
    from app.auth import izinli_firmalar
    izinli = izinli_firmalar(user)
    conn = get_db()
    try:
        r = conn.execute("SELECT value FROM settings WHERE key='anahtar_cakisma'").fetchone()
        try:
            ozet = json.loads(r["value"]) if r else None
        except (TypeError, ValueError):
            ozet = None
        kayitlar, toplam = [], 0
        for tablo, ham, anahtar, grup in T13K_KIMLIK:
            cols = {c[1] for c in conn.execute(f"PRAGMA table_info({tablo})")}
            if "anahtar_cakisma" not in cols:
                continue
            kosul, prm = "t.anahtar_cakisma <> 0", []
            if izinli is not None:
                kosul += f" AND t.company_id IN ({','.join('?' * len(izinli)) or 'NULL'})"
                prm += sorted(izinli)
            toplam += conn.execute(f"SELECT COUNT(*) FROM {tablo} t WHERE {kosul}", prm).fetchone()[0]
            g = ", ".join(f"t.{x}" for x in grup)
            for x in conn.execute(
                    f"SELECT t.id, t.{ham} AS ham, {g}, c.code AS firma_kod, c.name AS firma_ad FROM {tablo} t "
                    f"LEFT JOIN companies c ON c.id = t.company_id WHERE {kosul} ORDER BY t.id LIMIT ?",
                    prm + [sinir - len(kayitlar)] if len(kayitlar) < sinir else prm + [0]):
                k = numara_anahtari(x["ham"])
                sahip = None
                if k is not None and all(x[c] is not None for c in grup):
                    s = conn.execute(f"SELECT id FROM {tablo} WHERE {anahtar}=? AND "
                                     + " AND ".join(f"{c}=?" for c in grup), [k] + [x[c] for c in grup]).fetchone()
                    sahip = s["id"] if s else None
                kayitlar.append({"tur": _CAKISMA_TUR.get(tablo, tablo), "tablo": tablo, "id": x["id"], "numara": x["ham"],
                                 "anahtar": k, "firma_kod": x["firma_kod"], "firma_ad": x["firma_ad"], "sahip_id": sahip})
        # Tur 15H detektörü: saklı anahtarı ham numarasıyla uyuşmayan satır (sağlık sayacı; 0 beklenir)
        from app.database import anahtar_uyumsuz_say
        try:
            uyumsuz = anahtar_uyumsuz_say(conn)
        except sqlite3.OperationalError:          # T13K öncesi şema: anahtar sütunu yok
            uyumsuz = None
    finally:
        conn.close()
    return {"toplam": toplam, "uyumsuz": uyumsuz, "ozet": ozet, "kayitlar": kayitlar, "sinir": sinir,
            "kesildi": toplam > len(kayitlar)}


# ── Yedek & geri dönüş (yönetici) ─────────────────────────────────────────────

def _bagli_yuklemeler(adlar) -> dict:
    """Tur 18A: yedek adı → "geri al"ı o yedeğe bağlı yüklemeler. Kaynak `veri_yonetimi._geri_al_hazirlik` ile aynı:
    yüklemenin KENDİ öncesi yedeği (`yedek_ad`) yoksa geri alma yapılamaz (`geri_alinamaz`); bir SONRAKİ gerçek
    yüklemenin öncesi yedeği yoksa geri alma yine yapılır ama sonradan değişen satırlar ölçülemez (`kismi`)."""
    adlar = set(adlar)
    if not adlar:
        return {}
    conn = get_db()
    try:
        runs = conn.execute("SELECT id, ts, kaynak_ad, data_type, yedek_ad FROM import_runs WHERE dry_run=0 "
                            "ORDER BY id").fetchall()
    except sqlite3.OperationalError:          # yükleme kaydı tablosu yok (çok eski şema)
        return {}
    finally:
        conn.close()
    out: dict = {}

    def ekle(ad, r, etki):
        out.setdefault(ad, []).append({"run_id": r["id"], "ts": r["ts"], "kaynak_ad": r["kaynak_ad"],
                                       "data_type": r["data_type"], "etki": etki})

    for i, r in enumerate(runs):
        if r["yedek_ad"] in adlar:
            ekle(r["yedek_ad"], r, "geri_alinamaz")
        sonraki = runs[i + 1]["yedek_ad"] if i + 1 < len(runs) else None
        if sonraki in adlar and sonraki != r["yedek_ad"]:
            ekle(sonraki, r, "kismi")
    return out


def _bagli_uyari(bagli: list) -> Optional[str]:
    tam = [b for b in bagli if b["etki"] == "geri_alinamaz"]
    kismi = [b for b in bagli if b["etki"] == "kismi"]
    ad = lambda b: f"#{b['run_id']} ({b['kaynak_ad'] or b['data_type']})"   # noqa: E731
    parca = []
    if tam:
        parca.append("Şu yüklemeler artık geri alınamaz: " + ", ".join(ad(b) for b in tam) + ".")
    if kismi:
        parca.append("Şu yüklemelerin geri alınmasında sonradan değişen satırlar ölçülemez: "
                     + ", ".join(ad(b) for b in kismi) + ".")
    return " ".join(parca) or None


@router.get("/backups")
def list_backups(_=Depends(require_admin)):
    """Yedekler, en yeni önce: ad, zaman, sebep, boyut (bayt), geri al'ı bu yedeğe bağlı yüklemeler (Tur 18A)."""
    lst = backup_svc.list_backups()
    bagli = _bagli_yuklemeler(b["name"] for b in lst)
    return [dict(b, bagli_yuklemeler=bagli.get(b["name"], [])) for b in lst]


def _yedek_sil(adlar, request: Request, user) -> dict:
    """Tekli ve çoklu silmenin ortak yolu: yönetici · ad doğrulaması (restore ile aynı `resolve_backup`) · en yeni
    yedek silinmez · hep ya da hiç doğrulama · denetim kaydı (reddedilen deneme de ok=0 ile kalır)."""
    if not isinstance(adlar, list) or not all(isinstance(a, str) for a in adlar):
        raise HTTPException(400, "adlar: yedek adı listesi olmalı")
    hedef = adlar[0] if len(adlar) == 1 else f"{len(dict.fromkeys(adlar))} yedek"
    with yonetim_denetimi(request, "yedek_sil", user=user, target=hedef, detail={"adlar": adlar[:200]}) as kayit:
        try:
            out = backup_svc.delete_backups(adlar)
        except backup_svc.InvalidNameError as e:
            raise HTTPException(400, str(e))
        except backup_svc.NotFoundError as e:
            raise HTTPException(404, str(e))
        except backup_svc.ProtectedError as e:
            raise HTTPException(409, str(e))
        except backup_svc.BusyError:
            raise HTTPException(409, "Geri dönüş, geri alma ya da içe aktarma sürüyor — yedek şu an silinemez, "
                                     "biraz sonra deneyin")
        bagli_map = _bagli_yuklemeler(out["silinen"])
        bagli = [dict(b, yedek=ad) for ad in out["silinen"] for b in bagli_map.get(ad, [])]
        out["geri_alinamaz"] = bagli
        out["uyari"] = _bagli_uyari(bagli)
        kayit.detail |= {"silinen": out["silinen"], "bosalan_bayt": out["bosalan_bayt"],
                         "silinemeyen": out["silinemeyen"],
                         "geri_alinamaz": [b["run_id"] for b in bagli if b["etki"] == "geri_alinamaz"],
                         "kismi": [b["run_id"] for b in bagli if b["etki"] == "kismi"]}
    return out


@router.delete("/backups")
def delete_backups(body: dict, request: Request, user=Depends(require_admin)):
    """Çoklu yedek silme: `{"adlar": [...]}`. Bir ad bile geçersiz / yok / en yeni ise HİÇBİRİ silinmez.
    Yanıt: silinen, adet, bosalan_bayt, silinemeyen, geri_alinamaz (bağlı yüklemeler), uyari."""
    return _yedek_sil(body.get("adlar"), request, user)


@router.delete("/backups/{name:path}")
def delete_backup(name: str, request: Request, user=Depends(require_admin)):
    """Tek yedek silme (kurallar çoklu ile aynı)."""
    # 18G: Starlette yol eşlemesi (`…/(?P<name>.*)$`) sondaki satır sonunu (`%0a`) parametreden düşürür — `….db%0a`
    # isteği aynı dosyayı silerdi. Ad yolun kendisinden alınır; satır sonu kalır ve ad doğrulaması (`\Z`) 400 verir.
    yol = request.scope.get("path") or ""
    if not yol.endswith("/" + name) and "/backups/" in yol:
        name = yol.split("/backups/", 1)[1]
    return _yedek_sil([name], request, user)


@router.post("/backups")
def create_backup(request: Request, user=Depends(require_admin)):
    """Elle yedek."""
    with yonetim_denetimi(request, "yedek_elle", user=user) as kayit:
        try:
            info = backup_svc.create_backup("elle")
        except backup_svc.BackupError as e:
            raise HTTPException(500, str(e))
        kayit.target = info.get("name")
        kayit.detail["boyut"] = info.get("size")
    return info


@router.post("/backups/{name:path}/restore")
def restore_backup(name: str, request: Request, user=Depends(require_admin)):
    """Seçilen yedeğe geri dön. Önce mevcut durumun yedeği alınır (`geri-donus-oncesi`).
    Yalnız veri tabloları döner; kullanıcılar, oturumlar ve denetim kaydı korunur."""
    with yonetim_denetimi(request, "geri_donus", user=user, target=name) as kayit:
        try:
            out = backup_svc.restore_backup(name)
        except backup_svc.InvalidNameError as e:
            raise HTTPException(400, str(e))
        except backup_svc.NotFoundError as e:
            raise HTTPException(404, str(e))
        except backup_svc.BusyError as e:
            raise HTTPException(409, str(e))
        except backup_svc.BackupError as e:
            raise HTTPException(500, str(e))
        kayit.detail |= {"oncesi_yedek": (out.get("pre_restore_backup") or {}).get("name"),
                         "tablolar": {k: v for k, v in (out.get("tables") or {}).items()
                                      if isinstance(v, int)}}
    from app.routers import import_ as _imp
    _imp.analiz_isit_baslat()               # Tur 35C: geri dönüş sonrası arama dizini + analizler arka planda
    return out
