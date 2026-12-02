"""
Raporlar (Tur 5 D3b): rapor motoru uçları + kayıtlı raporlar (şema `saved_reports` — kullanıcı Tur 5 onayı).

Uçlar:
  GET    /api/raporlar/katalog            oluşturucunun beyaz listesi (taban, boyut, ölçü; kilitliler etiketli)
  GET    /api/raporlar/calistir           ?tanim=<JSON> ve/veya ?rapor_id=<kayıtlı> → sonuç + dayanak
                                          (ikisi birden: açık kayıtlı raporun güncel tanımı; son çalıştırma
                                          yalnız sahibinde işlenir)
  GET    /api/raporlar/excel              aynı parametreler → xlsx (export._build; "Dayanak" sayfası ilk)
  GET    /api/raporlar/hazir/{hazir_id}   hazır rapor (Mesaj 28): ?year&company_id&f → soru, cevap, sayılar, tablo, grafik,
                                          dayanak (her sayı bir ekran ucundan — hazir_raporlar)
  GET    /api/raporlar/hazir/{hazir_id}.xlsx  aynı rapor Excel: kapak yok, tablo 1. satırdan; ham TRY + formüllü toplam;
                                          soru, kapsam, hazırlayan Dayanak sayfasında; Kur yok, Veri yok sayfaları
  GET    /api/raporlar                    kendi raporlarım + paylaşılanlar
  POST   /api/raporlar                    kaydet (her oturumlu kullanıcı — kendi raporu)
  PUT    /api/raporlar/{rapor_id}         yeniden adlandır / üzerine kaydet / paylaşım — YALNIZ SAHİBİ
  DELETE /api/raporlar/{rapor_id}         YALNIZ SAHİBİ

Kayıtlı görünüm deseni (views.py) birebir: rapor YETKİ TAŞIMAZ — paylaşılan raporu açan kullanıcı veriyi KENDİ firma
ve sütun yetkisiyle görür ("alıcının veri yetkisiyle"). Süzgeçteki firma/tedarikçi/kategori KODLA saklanır
(views._durum_json) ve OKUYANIN kapsamında çözülür; alıcının göremediği süzgeç değeri ayıklanır, `dropped` sayılır
(views._coz — neyin düştüğü başkasına sızmaz).
"""
import functools
import json
import logging
import math
import os
import re
import socket
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator

from app.auth import (EkranKapali, denetim, etkin_yetki, get_current_user, okuyan_uid, require_admin,
                      tesis_suzgeci_denetle, yonetim_denetimi)
from app.database import get_db
from app.filters import LEAD_MAX_DAYS, aralik_coz
from app.routers.export import (AltSatir, AraToplam, Notlu, TesisHucre, _build, _firma_sutunu_var, _tesis_sutun_yerlestir, _xlsx,
                                aciklamalar_sayfasi, icerik_genisligi, safe_text)
from app.routers.views import ViewState, _ad, _coz, _durum_json
from app.services import hazir_raporlar as H
from app.services import tablo_filtre as TF
from app.services import kisaltmalar as KS
from app.services.analytics import metrikler as M
from app.services import rapor_motoru as R
from app.services import rapor_paylasim as P
from app.services import haric_tutma as HT
from app.services import arama as ARA

router = APIRouter()
_log = logging.getLogger(__name__)

# Tur 67-A H2/H4: rapor Excel uçlarının arama / sıralama parametreleri (hazır + kendin-kur ortak)
_ARA = "tablo araması (ekrandaki): görünen sütunlarda, terim ayracı ; ve rakam arası olmayan , — her terim (VE)"
_ARA_SUTUN = "aramanın baktığı görünen sütunlar (anahtar); yoksa tümü"
_SIRALA = "başlık sıralaması `<sütun>:<asc|desc>` — sayı sayısal, metin Türkçe harf sırası, boş en sonda"
_GORUNEN_SUTUNLAR = "ekranda görünen sütunlar `a,b,c` (anahtar); yoksa tümü. Sütun seçicide kaldırılan Excel'e yazılmaz"

VARSAYILAN = {"taban": "firma", "olculer": ["harcama"]}


def _tanim_oku(ham: Optional[str]) -> dict:
    if ham is None or ham.strip() == "":
        return R.dogrula(dict(VARSAYILAN))
    if len(ham) > R.TANIM_EN_COK:
        raise HTTPException(400, "Tanım çok uzun")
    try:
        t = json.loads(ham)
    except (ValueError, RecursionError):   # derin iç içe dizi/nesne de 400 (500 değil)
        raise HTTPException(400, "Tanım JSON değil")
    return R.dogrula(_haricsiz(t))


def _haricsiz(t):
    """Tur 63-F: İSTEMCİNİN gönderdiği tanımın `haric` alanı YOK SAYILIR — çıkarma yalnız kendi uçlarıyla (yetki +
    denetim kaydı) yazılır; kayıtlı raporun çıkarmaları her zaman SAKLI tanımdan gelir (_hazirla)."""
    return {k: v for k, v in t.items() if k != "haric"} if isinstance(t, dict) else t


def _saklama(conn, t: dict) -> str:
    """Doğrulanmış tanım → saklama JSON'u; süzgeç views biçiminde KODLA (kaydedenin kapsamında çözülür)."""
    try:
        vs = ViewState(firma=t["suzgec"]["firma"], yil=t["suzgec"]["yil"], f=t["suzgec"]["f"])
    except ValueError:
        raise HTTPException(400, "Süzgeç biçimi geçersiz")
    durum = json.loads(_durum_json(conn, vs))
    s = json.dumps({**t, "suzgec": durum}, ensure_ascii=False, separators=(",", ":"))
    # Tur 63-F: tavan tanımın KENDİSİNE; `haric` (≤ HT.HARIC_EN_COK çıkarma, açıklama ≤160) ayrıca sınırlı — 40
    # çıkarmalı rapor (Mesaj 41 ölçek) tanım tavanına takılmaz
    oz = json.dumps({**_haricsiz(t), "suzgec": durum}, ensure_ascii=False, separators=(",", ":"))
    if len(oz.encode("utf-8")) > R.TANIM_EN_COK:
        raise HTTPException(400, "Tanım çok büyük")
    return s


def _acik(user: dict):
    """İsteğin etkin yetkisinin açık ekran/özel anahtarları (rapor ekran kapısı: taban → ekran, kişi → ekip.kisi)."""
    return etkin_yetki(user).acik


def _boyut_ayikla(conn, d: dict, acik) -> int:
    """Paylaşılan rapor (B6): okuyanın göremediği serbest alan boyutu tanımdan çıkarılır — adı alıcıya
    listelenmez, yalnız SAYISI döner (views'in süzgeç ayıklamasıyla aynı ilke). Pivot boyutlarından biri
    görünmüyorsa pivot düşer."""
    dusen = 0
    taban = d.get("taban") if isinstance(d.get("taban"), str) else None
    g = d.get("gruplar")
    if isinstance(g, list):
        kalan = [x for x in g if isinstance(x, str) and R.boyut_gorunur(conn, x, taban, acik)]
        dusen += len(g) - len(kalan)
        d["gruplar"] = kalan
    p = d.get("pivot")
    if isinstance(p, dict):
        gizli = [x for x in (p.get("satir"), p.get("sutun"))
                 if not (isinstance(x, str) and R.boyut_gorunur(conn, x, taban, acik))]
        if gizli:
            dusen += len(gizli)
            d["pivot"] = None
    return dusen


def _cozumle(conn, ham: str, mine: bool, acik):
    """Saklanan tanım → OKUYANIN kapsamında tanım + düşen süzgeç/boyut sayısı + uyarılar + kapalı ekran (ya da None).
    Tabanının ekranı okuyanda kapalıysa rapor AÇILMAZ (tanım None) ve nedeni dürüstçe söylenir (madde 5)."""
    try:
        d = json.loads(ham)
    except (TypeError, ValueError, RecursionError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    durum, dusen, uyari = _coz(conn, json.dumps(d.get("suzgec") or {}), mine)
    if d.get("hazir_id"):           # Tur 42 K1: hazır rapor kaydı — motor tanımı yok, hazır rapor sayfasında açılır
        return None, dusen, uyari + [HAZIR_KAYIT_NOTU], None
    d["suzgec"] = {"firma": durum["firma"], "yil": durum["yil"], "f": durum["f"]}
    if not mine:
        gizli = _boyut_ayikla(conn, d, acik)
        if gizli:
            dusen += gizli
            uyari = uyari + [f"Yetkiniz dışındaki {gizli} boyut rapordan çıkarıldı"]
    try:
        t = R.dogrula(d)
    except HTTPException as e:   # boyut/ölçü sonradan kalktıysa rapor açılır ama çalışmaz; neden söylenir
        return None, dusen, uyari + [f"Rapor tanımı artık geçerli değil: {e.detail}"], None
    if not R.taban_acik(t["taban"], acik):
        return None, dusen, uyari + [R.taban_kapali_notu(t["taban"])], R.TABAN_EKRANI[t["taban"]]
    return t, dusen, uyari, None


_SEC = ("SELECT r.id, r.user_id, r.name, r.base, r.definition, r.shared, r.last_run_at, r.created_at, "
        f"r.updated_at, {P.gorunen_ad_sql('u')} AS owner, NULLIF(TRIM(u.display_name), '') AS owner_gorunen "
        "FROM saved_reports r LEFT JOIN users u ON u.id = r.user_id")


def _hazirlayan(user: dict) -> str:
    """Dışa aktarılan raporun "Hazırlayan"ı: oturumun görünen adı (boşsa kullanıcı adı — P.gorunen_ad)."""
    conn = get_db()
    try:
        return P.gorunen_ad(conn, user.get("id")) or user.get("username") or ""
    finally:
        conn.close()


def _gorunur(conn, rapor_id: int, uid: int):
    """Raporlar 3/3: görünürlük = sahibi ya da paylaşım hedefi (kişi, profili, "Tüm kullanıcılar" = eski shared=1)."""
    R.kimlik(rapor_id, "rapor_id")          # 64-bit dışı kimlik 400 (sürücüde OverflowError → 500 olmasın)
    r = conn.execute(f"{_SEC} WHERE r.id = ? AND {P.gorunur_kosulu('r')}", (rapor_id, uid, uid, uid)).fetchone()
    if r is None:
        raise HTTPException(404, "Rapor bulunamadı")
    return r


def _sahibi(conn, rapor_id: int, uid: int):
    r = _gorunur(conn, rapor_id, uid)
    if r["user_id"] != uid:
        raise HTTPException(403, "Raporu yalnız sahibi değiştirebilir")
    return r


def _satir(conn, r, uid: int, acik, yonetici: bool = False) -> dict:
    mine = r["user_id"] == uid
    t, dusen, uyari, _ = _cozumle(conn, r["definition"], mine, acik)
    t = HT.tanim_okuyana_gore(t, mine or yonetici)      # 63-K B1: gizli notun satırları alıcıya dönmez (/calistir gibi)
    hazir = None
    if r["base"] == HAZIR_TABAN:
        hazir, dusen, uyari = _hazir_kaydi_oku(conn, r["definition"], mine)
    return {"id": r["id"], "name": r["name"], "taban": r["base"], "tanim": t, "hazir": hazir, "dropped": dusen,
            # Rapor 1/3 EK: sahibin KULLANICI ADI (giriş kimliği) alıcıya dönmez. Alıcıya yalnız GÖRÜNEN AD (doluysa —
            # "X paylaştı"); boşsa None ("Size paylaşıldı"). Sahibine görünen ad, boşsa kullanıcı adı.
            "warnings": uyari, "shared": P.herkese_acik(conn, r["id"]),
            "owner": r["owner"] if mine else r["owner_gorunen"],
            "mine": mine,
            "alici_sayisi": _alici_sayisi(conn, r["id"]) if mine else None,
            "last_run_at": r["last_run_at"], "created_at": r["created_at"], "updated_at": r["updated_at"]}


# ─── Tur 42 K1: hazır rapor kaydı (Raporlarım) ────────────────────────────────────────────────────────────────────
# saved_reports satırı: base = "hazir", definition = {"hazir_id", "suzgec" (views saklama biçimi, KODLU — motor kaydıyla
# aynı _durum_json/_coz yolu: kaydedende doğrulanır, OKUYANIN kapsamında çözülür), "kayan" | "bas"/"bit", parametreler}.
HAZIR_TABAN = "hazir"
HAZIR_KAYIT_NOTU = "Hazır rapor kaydı — motor tanımı yok; hazır rapor sayfasında parametreleriyle açılır"
HAZIR_KAYIT_ZAMANLANMAZ = "Hazır rapor kaydı rapor kimliğiyle zamanlanmaz — hazır raporun kendi sayfasından zamanlayın"
_HAZIR_ANAHTARLAR = {"id", "firma", "yil", "f", "kayan", "bas", "bit", "n", "hizmet", "kirilim", "gun", "en_az",
                     "sira", "birim", "para_birimi"}


def _hazir_kaydi_sakla(conn, h: dict, user: dict, acik) -> str:
    """Hazır rapor + parametreleri → saklama JSON'u. Kurallar zamanlamayla AYNI (_zamanlama_parametreleri): aralık iki uç
    birlikte, kayan çeyrek ile saklı aralık birlikte verilmez, aralık/çeyrek yalnız aralık alan raporda."""
    from app.auth import FIRMA_YETKISIZ
    if not isinstance(h, dict) or set(h) - _HAZIR_ANAHTARLAR:
        raise HTTPException(400, "Hazır rapor kaydı geçersiz")
    r = H.RAPOR.get(h.get("id")) if isinstance(h.get("id"), str) else None
    if r is None:
        raise HTTPException(404, "Rapor bulunamadı")
    H.kapi(r, acik)
    kayan = h.get("kayan")
    if kayan is not None:
        if kayan not in P.CEYREK_DONEMLERI:
            raise HTTPException(400, "Kayan dönem yalnız bu çeyrek ya da geçen çeyrek olabilir")
        if h.get("bas") not in (None, "") or h.get("bit") not in (None, ""):
            raise HTTPException(400, "Kayan çeyrek ile sabit tarih aralığı birlikte kaydedilmez")
    firma = h.get("firma")
    if firma not in (None, 0):
        izinli = etkin_yetki(user).firmalar
        if isinstance(firma, int) and izinli is not None and firma not in izinli:
            raise HTTPException(403, FIRMA_YETKISIZ)
    try:
        vs = ViewState(firma=firma or None, yil=h.get("yil"), f=[x for x in (h.get("f") or []) if isinstance(x, str)])
    except ValueError:
        raise HTTPException(400, "Süzgeç biçimi geçersiz")
    par = _zamanlama_parametreleri(conn, h, {"hazir_id": r.id}, "sabit")
    if (par.get("bas") or kayan) and not r.aralikli():
        raise HTTPException(400, "Bu rapor tarih aralığı almıyor")
    d = {"hazir_id": r.id, "suzgec": json.loads(_durum_json(conn, vs)), "kayan": kayan, **par}
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


def _hazir_kaydi_oku(conn, ham: str, mine: bool):
    """Saklanan hazır kaydı → (parametreler, düşen, uyarılar) OKUYANIN kapsamında; kayan çeyrek bugünün çeyreğine çözülür."""
    from datetime import datetime
    try:
        d = json.loads(ham)
    except (TypeError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    durum, dusen, uyari = _coz(conn, json.dumps(d.get("suzgec") or {}), mine)
    hid = d.get("hazir_id")
    r = H.RAPOR.get(hid)
    if r is None:
        uyari = uyari + ["Hazır rapor artık yok"]
    kayan = d.get("kayan")
    ar = P.ceyrek_araligi(kayan, datetime.now()) if kayan else ((d["bas"], d["bit"]) if d.get("bas") else None)
    return ({"id": hid, "soru": r.soru if r else None, "kayan": kayan,
             "bas": ar[0] if ar else None, "bit": ar[1] if ar else None,
             "firma": durum["firma"], "yil": durum["yil"], "f": durum["f"],
             "n": d.get("n"), "hizmet": d.get("hizmet") or [], "kirilim": d.get("kirilim"),
             "gun": d.get("gun"), "en_az": d.get("en_az"),
             "sira": d.get("sira"), "birim": d.get("birim"), "para_birimi": d.get("para_birimi")}, dusen, uyari)


KUR_IZNI = "rapor.kur"
KUR_YOK_KAYITLI_NOTU = ("Rolünüz rapor kurmaya izin vermiyor — kayıtlı tanım çalıştırıldı; ekrandaki tanım değişikliği "
                        "uygulanmadı")


def _kur_kapisi(acik) -> None:
    """Tur 50-C: oluşturucunun SERBEST tanım çalıştırması (önizleme / Excel, rapor_id yok) = rapor kurmak → rapor.kur.
    Yanıt ekran kapısıyla aynı şekil (403 ekran_kapali, gereken rapor.kur) + izin nedeni."""
    from app import yetki_profili as YP
    if KUR_IZNI not in acik:
        raise EkranKapali([KUR_IZNI], YP.IZIN_NEDENI[KUR_IZNI])


def _hazirla(conn, tanim: Optional[str], rapor_id: Optional[int], uid: int, acik):
    """(tanım, başlık, uyarılar, son çalıştırması işlenecek rapor kimliği | None).
    - yalnız `tanim`: serbest çalıştırma.
    - yalnız `rapor_id`: kayıtlı tanım, okuyanın kapsamında çözülür.
    - ikisi birden: oluşturucuda açık kayıtlı raporun (düzenlenmiş olabilir) tanımı çalışır; rapor okuyana
      görünür olmalı (aksi 404). Kayıtlı tanımın OKUYANIN kapsamında ayıklanan süzgeç/boyut uyarısı bu dalda da
      döner (Tur 5 B1: web raporu hep böyle açar; uyarı düşerse alıcı süzgecin uygulandığını sanır).
    Son çalıştırma (B8) YALNIZ sahibin çalıştırmasıyla ve ÇALIŞTIRMA BAŞARILI OLDUKTAN SONRA işlenir; alıcı
    sahibin kaydını değiştirmez."""
    if rapor_id is None:
        _kur_kapisi(acik)
        return _tanim_oku(tanim), "Rapor", [], None
    r = _gorunur(conn, rapor_id, uid)
    mine = r["user_id"] == uid
    kayitli, _, uyari, kapali = _cozumle(conn, r["definition"], mine, acik)
    if kapali:                   # kayıtlı raporun tabanı okuyanda kapalı: açılmaz — ekran kapısının kendi yanıtı
        raise EkranKapali([kapali])
    if tanim is not None and tanim.strip() != "" and KUR_IZNI not in acik:
        # Tur 50-C: kurma izni yok — kayıtlı raporu AÇMAK okumadır: kayıtlı tanım çalışır, yalnız süzgeç (dönem/firma,
        # okuyanın kapsamında) ekrandan alınır. Gönderilen tanımın geri kalanı farklıysa uygulanmaz ve SÖYLENİR.
        # Kayıtlı tanım yoksa (hazır kayıt / artık geçerli değil) gönderilen tanım çalışmaz: serbest çalıştırma = kurmak.
        if kayitli is None:
            _kur_kapisi(acik)
        gonderilen = _tanim_oku(tanim)
        t = {**kayitli, "suzgec": gonderilen["suzgec"]}
        if {k: v for k, v in gonderilen.items() if k not in ("suzgec", "haric")} != \
                {k: v for k, v in kayitli.items() if k not in ("suzgec", "haric")}:
            uyari = uyari + [KUR_YOK_KAYITLI_NOTU]
    elif tanim is not None and tanim.strip() != "":
        t = _tanim_oku(tanim)
        if kayitli is None:          # "artık geçerli değil" kayıtlı tanım içindir; çalışan tanım gönderilen
            uyari = uyari[:-1]
        elif kayitli.get("haric"):   # Tur 63-F: düzenlenen kayıtlı raporun çıkarmaları SAKLI tanımdan (istemciden değil)
            t["haric"] = kayitli["haric"]
    else:
        t = kayitli
        if t is None:
            raise HTTPException(400, uyari[-1])
    return t, r["name"], uyari, (rapor_id if mine else None)


def _son_calistirma(conn, rapor_id: Optional[int], user: dict) -> None:
    if rapor_id is None or user.get("onizleme_profil_id") is not None:    # 60-B2: önizleme salt okur (GET de yazmaz)
        return
    uid = user["id"]
    conn.execute("UPDATE main.saved_reports SET last_run_at = datetime('now') WHERE id = ? AND user_id = ?",
                 (rapor_id, uid))
    conn.commit()


@router.get("/katalog")
def katalog(user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        acik = _acik(user)
        out = R.katalog(conn, acik)
        out["konular"] = H.katalog(conn, acik)     # Mesaj 28: hazır rapor kütüphanesi (yetki = yokluk)
        return out
    finally:
        conn.close()


# Rapor tablosu tablo filtresi (Z5): istemci sütun anahtarları (RaporOlusturucuPage anaTabloKolonlari ile AYNI) —
# taban sütunu `s_<anahtar>`, ölçü `o_<anahtar>`, kayıt sayısı `kalem`. Tür eşlemesi ekrandaki `anaTurler` ile aynı.
_KURUCU_TF_TURU = {"date": "tarih", "money": "sayi"}


def _kurucu_duz(x: dict) -> dict:
    """Kurucu taban satırı → ekran sütun anahtarlarıyla düz değerler (`s_<sütun>`, `o_<ölçü>`, `kalem`) — tablo filtresi,
    Tur 67-A arama ve başlık sıralaması aynı değerlerden."""
    d = {f"s_{k}": (v if isinstance(v, (int, float, str)) and not isinstance(v, bool) else None)
         for k, v in x["hucreler"].items()}
    d.update({f"o_{k}": v for k, v in x["degerler"].items()})
    d["kalem"] = x["kalem"]
    return d


def _kurucu_tf(request: Request, t: dict, acik):
    """Z5 (KAPI kararı 1): `tf` varsa taban satırı süzgeci (rapor_motoru.calistir `satir_suz`) + okunuş; yoksa (None,
    None). Kural `tablo_filtre` (istemci `tfSuz` ile eşitliği ortak fikstürle kanıtlı); bilinmeyen sütun / bozuk koşul
    400 (sessiz tümü yok). Göreli tarih bugüne göre — ekranda da `refTarih` yok (rapor yanıtı veri tarihi taşımaz)."""
    ham = request.query_params.getlist("tf")
    if not ham:
        return None, None
    R.taban_kapisi(t["taban"], acik)       # kapalı tabanın sütun adları 400 mesajına bile girmez (403 önce)
    teklif = t["taban"] == "teklif"
    taban = R.taban_tanimi(t["taban"])
    kat = {f"s_{c[0]}": TF.Sutun(f"s_{c[0]}", c[1], "tablo", _KURUCU_TF_TURU.get(c[3], "metin")) for c in taban["cols"]}
    kat.update({f"o_{k}": TF.Sutun(f"o_{k}", R.olcu_basligi(k)["kisa"], "tablo", "sayi") for k in t["olculer"]})   # T63-E
    kat["kalem"] = TF.Sutun("kalem", "Teklif" if teklif else "Talep kalemi" if t["taban"] == "talep" else "Kalem", "tablo", "sayi")
    try:
        kosullar = TF.tf_coz(kat, ham)
    except ValueError as e:
        raise HTTPException(400, str(e))

    duz = _kurucu_duz

    def suz(satirlar: list) -> list:
        duzler = [duz(x) for x in satirlar]
        kalan = {id(d) for d in TF.tf_python(duzler, kosullar)}
        return [x for x, d in zip(satirlar, duzler) if id(d) in kalan]

    return suz, " · ".join(k.okunus for k in kosullar)


def _tf_notu(out: dict, okunus: Optional[str]) -> Optional[str]:
    tf = out.get("dayanak", {}).get("tablo_filtresi")
    if not tf:
        return None
    return (f"Filtreli: {tf['satir']} / {tf['tum_satir']} satır — tablo filtresi (ekrandaki): {okunus}. Grup ara "
            f"toplamları ve Toplam YALNIZ süzülen satırların kayıtlarından yeniden hesaplandı (tümün toplamı yok).")


def _tf_tavan_notu(out: dict) -> Optional[str]:
    """KAPI: filtre SATIR_EN_COK tavanında süzer — tavan aşıldıysa Dayanak'ta AYRI satır (sessiz kesilme yok)."""
    tf = out.get("dayanak", {}).get("tablo_filtresi")
    if not tf or not tf.get("tavan_asildi"):
        return None
    return f"Filtre yalnız ilk {tf['tavan']} satırda uygulandı — raporu daralt"


# Mesaj 39 karar 6 (Tur 50-A): uzun rapor sunucudan sayfalı — ekran tüm satırı çizmez. Sayfa yalnız GÖRÜNEN satırları
# keser; toplam satırı, KPI, Dayanak ve sayaç TÜM satırlardan hesaplanmış hâliyle kalır (sayfa değişince değişmez).
# `limit` verilmezse eski davranış (tümü — Excel, zamanlama ve tablo filtresi yolu). Sayfa sınırı aşan offset son
# sayfaya çekilir (boş sayfa yok); boş tabloda offset 0.
SAYFA_EN_COK = 500
_OFFSET = "Sayfalı sonuç: atlanacak satır (0'dan); limit ile birlikte"
_LIMIT = f"Sayfalı sonuç: sayfa başına satır (1–{SAYFA_EN_COK}; ekran 50 / 100 / 500). Verilmezse tümü"


# Tur 51-A: sayfa kuralı TEK yerde (rapor_motoru) — motor sayfayı kaynağında (SQL) keser
sayfa_baslangici = R.sayfa_baslangici
motor_sayfala = R.motor_sayfala


def sayfala(satirlar: list, offset: Optional[int], limit: Optional[int]):
    """Düz liste (hazır rapor tablosu) → (sayfa satırları, sayfa bilgisi | None)."""
    if limit is None:
        return satirlar, None
    toplam = len(satirlar)
    bas = sayfa_baslangici(toplam, offset or 0, limit)
    return satirlar[bas:bas + limit], {"offset": bas, "limit": limit, "satir": toplam}



@router.get("/calistir")
def calistir(request: Request,
             tanim: Optional[str] = Query(None, max_length=R.TANIM_EN_COK, description="Rapor tanımı (JSON)"),
             rapor_id: Optional[int] = Query(None, ge=1), tf: List[str] = Query(default=[]),
             offset: int = Query(0, ge=0, description=_OFFSET),
             limit: Optional[int] = Query(None, ge=1, le=SAYFA_EN_COK, description=_LIMIT),
             cikarilanlar: bool = Query(False, description="Tur 63-F: rapordan çıkarılan satırları ayrı liste olarak da "
                                                           "döndür (toplama girmez; not gizliyse yalnız sahip/yönetici)"),
             user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        acik = _acik(user)
        t, ad, uyari, sahip = _hazirla(conn, tanim, rapor_id, okuyan_uid(user), acik)     # 60-B2: önizlemede kişinin
        suz, okunus = _kurucu_tf(request, t, acik)
        # Tur 51-A: sayfa motora iner (grupsuzda SQL LIMIT/OFFSET); toplam / grup ara toplamı / dayanak TÜM satırlardan
        out = R.calistir(conn, t, acik, satir_suz=suz, sayfa=(offset, limit) if limit is not None else None)
        if okunus:
            out["dayanak"]["tablo_filtresi"]["okunus"] = okunus
        # Tur 63-F: şeffaflık bloğu OKUYANA göre (not gizliyse ayrıntı yalnız sahip/yönetici; rozet + kayıt herkese)
        tam = rapor_id is None or sahip is not None or _yonetici_rolu(user)
        if "tanim" in out:                              # 63-K B1: yanıttaki tanım da okuyana göre (çalışan tanım değişmez)
            out["tanim"] = HT.tanim_okuyana_gore(out["tanim"], tam)
        if out.get("haric"):
            out["haric"] = HT.okuyana_gore(out["haric"], tam)
            if cikarilanlar and (tam or not out["haric"].get("not_gizli")):
                out["cikarilanlar"] = R.cikarilan_satirlar(conn, t, acik)
        if rapor_id is not None:
            out["haric_yetki"] = _haric_yetki(user, acik, sahip is not None, t)
        _son_calistirma(conn, sahip, user)
        out["ad"] = ad
        out["uyarilar"] = uyari + out.pop("yetki_uyarilari", [])     # Ş6: yetki dışı süzgeç açık uyarı
        if limit is not None and "sayfa" not in out:    # kapsam dışı (sorgu koşmadı): boş sayfa bilgisi yine döner
            out["satirlar"], out["sayfa"] = motor_sayfala(out.get("satirlar") or [], offset, limit)
        return out
    finally:
        conn.close()


# Tur 63-E EK-2: başlık ≤ 15 — "(n)" ve kural "Açıklamalar" sayfasında. Ölçü kısalarından ("Kalem sayısı", "Teklif sayısı")
# ayrı ad: aynı başlıklı iki sütun olmaz (B5).
KAYIT_SUTUNU = "Kayıt sayısı"
# Tur 41 (KAPI notu, B'nin miktar ölçüleri): birimi satıra göre değişen sayı (miktar, ortalama birim fiyat) Excel'de
# yanında kendi birim sütunuyla yazılır — birimsiz miktar/fiyat olmaz. Birim motorun `olcu_birimleri`nden; yoksa neden.
BIRIMLI_BICIM = ("miktar", "birim_fiyat")


def _birim_metni(s: dict, m: dict):
    """Yalnız birim ("kg", "EUR / kg"). Tur 63-E: neden bu sütuna YAZILMAZ — değer hücresinin notundadır."""
    b = (s.get("olcu_birimleri") or {}).get(m["key"]) or {}
    birim, pb = b.get("birim"), b.get("para_birimi")
    if m["bicim"] == "birim_fiyat" and birim and pb:
        return f"{pb} / {birim}"
    if m["bicim"] == "miktar" and birim:
        return birim
    return None


def neden_metni(neden):
    """Motorun miktar nedeni ANAHTARI → ekrandaki Türkçe metin (TEK sözlük: rapor_motoru.MIKTAR_NEDENLERI; web
    veri.ts MIKTAR_NEDEN_METNI aynı sözlüğün eşidir). Bilinmeyen anahtar "veri yok" — ham anahtar ASLA yazılmaz."""
    if not neden:
        return None
    return R.MIKTAR_NEDENLERI.get(neden, "veri yok")


def _olcu_hucreleri(s: dict, olc: list) -> list:
    out = []
    for m in olc:
        v = s["degerler"][m["key"]]
        neden = ((s.get("olcu_birimleri") or {}).get(m["key"]) or {}).get("neden")
        if v is None and neden:      # Tur 63-E: hücre "veri yok", neden hücrenin NOTUNDA (ayrı sütun değil)
            out.append(Notlu(None, neden_metni(neden)))
        else:
            out.append(H.vade_hucresi(v) if m.get("bicim") == "vade" else v)     # Tur 43: 0 gün = "Peşin" (metin)
        if m.get("bicim") in BIRIMLI_BICIM:
            out.append(_birim_metni(s, m))
    return out


def kayit_sutunu_var(out: dict) -> bool:
    """Tur 79: ekrandaki `kayitSutunuVar` ile aynı kural. Talep tabanında "Talep kalemi" ölçüsü seçiliyse kayıt sayısı o ölçünün
    aynısıdır; Excel de ekran gibi tek sütun yazar."""
    return not (out.get("kayit_birimi") == "talep" and any(m["key"] == R.TALEP_VARSAYILAN_OLCU for m in out["olculer"]))


def _kurucu_adlari(out: dict) -> dict:
    return {**{f"s_{c['key']}": _kisa(c) for c in out["sutunlar"]}, **{f"o_{m['key']}": _kisa(m) for m in out["olculer"]},
            **({"kalem": KAYIT_SUTUNU} if kayit_sutunu_var(out) else {})}


# Tur 77 P8: satırı tek kayıt olan taban → satır anahtarının tesisi (bağlantının yetki görünümünden). Sipariş başlığı karışık olabilir.
_TABAN_TESIS_SQL = {
    "kalem": "SELECT id, tesis_id FROM order_items WHERE id IN (SELECT value FROM json_each(?))",
    "siparis": "SELECT id, tesis_id, tesis_durumu FROM purchase_orders WHERE id IN (SELECT value FROM json_each(?))",
    "teklif": "SELECT id, tesis_id FROM quotes WHERE id IN (SELECT value FROM json_each(?))",
}


def _taban_tesisleri(conn, taban: str, anahtarlar: list) -> dict:
    if taban == "talep":             # satır anahtarı talep kalemi, kalemsiz talepte eksi talep kimliği (motor TALEP_TABANI)
        from app.routers.talepler import talep_kaynagi
        src, prm = talep_kaynagi(conn)
        sql = (f"SELECT COALESCE(x.kalem_id, -x.id) AS id, x.tesis_id FROM {src} x "
               "WHERE COALESCE(x.kalem_id, -x.id) IN (SELECT value FROM json_each(?))")
    else:
        sql, prm = _TABAN_TESIS_SQL[taban], []
    return {r["id"]: dict(r) for r in conn.execute(sql, [*prm, json.dumps(anahtarlar)])}


def _excel_tesis_sutunlari(out: dict, cols: list, rows: list, kaynak: list) -> list:
    """Tur 77 P8: kurucu Excel'inde firma sütununun yanına "Tesis Kodu" + "Tesis" (`TesisHucre`, tek Excel biçimi), `rows` yerinde.
    Yalnız satırı tek kayda inen tabanda: firma/tedarikçi/ürün satırı özettir, tek tesisi yok. Tesis tabanı etiketi zaten taşır, yalnız
    kod eklenir. Kapı kapalıyken dosya aynı kalır. Grup ve Toplam satırında hücre boş."""
    taban = (out.get("tanim") or {}).get("taban")
    if not (taban in _TABAN_TESIS_SQL or taban in ("talep", "tesis")) or not _firma_sutunu_var(cols):
        return cols
    conn = get_db()
    try:
        T = TesisHucre(conn)
        if not T.acik:
            return cols
        ekler = [("Tesis Kodu", "text", 12)]
        if taban == "tesis":
            def hucre(s):
                return (T.etiket_kod.get(s["hucreler"].get("tesis")),)
        else:
            cift = any(str(c[0]).casefold() == "tesis" for c in cols)      # grup sütunu "Tesis" ise aynı başlık iki kez olmaz
            ekler.append(("Tesis (satır)" if cift else "Tesis", "text", 30))
            tesisler = _taban_tesisleri(conn, taban, [s["anahtar"] for s in kaynak if s is not None])

            def hucre(s):
                return T(tesisler.get(s["anahtar"], {}))     # görünmeyen kayıt "veri yok", atanmamış diye uydurulmaz
        yeni = _tesis_sutun_yerlestir(cols, ekler)
        i = yeni.index(ekler[0])
        for r, s in zip(rows, kaynak):
            r[i:i] = [None] * len(ekler) if s is None else list(hucre(s))
        return yeni
    finally:
        conn.close()


def _hazir_tesis_kodu(t: dict) -> dict:
    """Tur 77 P8: rapor Tesis sütununun soluna "Tesis Kodu" (Excel'in iki sütunlu tek biçimi). Sözlük yetki görünümünden; birden çok
    tesisli ve atanmamış hücrede kod yok, boş kalır. Kapı kapalıyken sütun `t`de zaten yok."""
    i = next((n for n, c in enumerate(t["sutunlar"]) if c["anahtar"] == "tesis"), None)
    if i is None:
        return t
    kod = TesisHucre().etiket_kod
    sutun = {"anahtar": "tesis_kodu", "baslik": "Tesis Kodu", "tur": "text", "toplanir": False, "toplam_ayrac": None,
             "toplam_karisik": None, "aciklama": None}
    return {**t, "sutunlar": [*t["sutunlar"][:i], sutun, *t["sutunlar"][i:]],
            "satirlar": [{**s, "tesis_kodu": kod.get(s.get("tesis"))} for s in t["satirlar"]]}


def _excel_satirlari(out: dict, sirala: Optional[str] = None):
    """Sonuç → (sütunlar, satırlar). Grup satırı ara toplamıyla, taban satırı hücreleriyle; son satır toplam.
    Tur 67-A H4: `sirala` (ekrandaki başlık sıralaması) verilirse taban satırları listenin TAMAMINDA o sırayla, grup ara
    toplam satırları yazılmaz (ekran da sıralıyken düz liste); grup sütunları satırın grubunu taşır, Toplam aynı."""
    olc = out["olculer"]
    derinlik = len(out["gruplar"])
    # Tur 63-E: başlık = KISA ad (tam ad + açıklama "Açıklamalar" sayfasında); eski yanıtta kisa yoksa title
    sutun_adlari = {_kisa(c) for c in out["sutunlar"]}
    # B5: grup sütunu taban sütunuyla aynı adı taşıyorsa (ör. sipariş tabanı + firma grubu) "(grup)" eki alır
    cols = [(_kisa(g) + (" (grup)" if _kisa(g) in sutun_adlari else ""), "text", 24) for g in out["gruplar"]]
    cols += [(_kisa(c), c["tur"], 18 if c["tur"] != "text" else 28) for c in out["sutunlar"]]
    # B5: kayıt sütunu ölçü başlığıyla ("Kalem sayısı" / "Teklif sayısı") ÇAKIŞMAZ — aynı başlıklı iki sütun olmaz
    birimler = birim_basliklari(out)
    for m in olc:
        cols.append((_kisa(m), "money" if m["bicim"] == "para" else "fiyat" if m["bicim"] == "birim_fiyat" else "num", 18))
        if m.get("bicim") in BIRIMLI_BICIM:
            cols.append((birimler[m["key"]], "text", 14))
    kayit_var = kayit_sutunu_var(out)
    if kayit_var:
        cols.append((KAYIT_SUTUNU, "int", 12))

    def kayit(s):
        return [s["kalem"]] if kayit_var else []
    yol = [None] * derinlik
    rows = []
    kaynak = []       # `rows` ile paralel: taban satırı, grup ve Toplam satırında None (Tur 77: Tesis hücreleri)
    sirali = None
    if sirala:
        yollar, yapraklar = {}, []
        for s in out["satirlar"]:
            if s["tur"] == "grup":
                yol[s["seviye"]] = s["etiket"]
                for i in range(s["seviye"] + 1, derinlik):
                    yol[i] = None
            else:
                yollar[id(s)] = list(yol)
                yapraklar.append(s)
        gecerli = set(_kurucu_adlari(out))
        sirali = [(yollar[id(s)], s) for s in tablo_sirala(yapraklar, sirala, gecerli, lambda r, k: _kurucu_duz(r).get(k))]
    for s in ([] if sirali is not None else out["satirlar"]):
        if s["tur"] == "grup":
            yol[s["seviye"]] = s["etiket"]
            for i in range(s["seviye"] + 1, derinlik):
                yol[i] = None
            ilk = [yol[i] if i <= s["seviye"] else None for i in range(derinlik)]
            ilk[s["seviye"]] = f"{s['etiket']} · ara toplam ({s['satir']} satır)"
            rows.append(ilk + [None] * len(out["sutunlar"]) + _olcu_hucreleri(s, olc) + kayit(s))
            kaynak.append(None)
        else:
            rows.append(list(yol) + [s["hucreler"][c["key"]] for c in out["sutunlar"]]
                        + _olcu_hucreleri(s, olc) + kayit(s))
            kaynak.append(s)
    for y, s in sirali or []:
        rows.append(y + [s["hucreler"][c["key"]] for c in out["sutunlar"]] + _olcu_hucreleri(s, olc) + kayit(s))
        kaynak.append(s)
    t = out["toplam"]
    bas = derinlik + len(out["sutunlar"])        # taban en az bir sütun taşır → bas ≥ 1
    rows.append(["Toplam"] + [None] * (bas - 1) + _olcu_hucreleri(t, olc) + kayit(t))
    kaynak.append(None)
    cols = _excel_tesis_sutunlari(out, cols, rows, kaynak)
    # Tur 63-E: genişlik İÇERİK KADAR (başlık ve en uzun değer; sabit 18/28 değil)
    cols = [(ad, tur, icerik_genisligi(ad, (r[i] for r in rows))) for i, (ad, tur, _w) in enumerate(cols)]
    # Tur 78-X: Toplam tablonun altına, grup ara toplamı ayrı sayfaya (`export._build`): filtre ve toplam iki kez saymasın
    son = len(rows) - 1
    for i, s in enumerate(kaynak):
        if s is None:
            rows[i] = AltSatir(rows[i]) if i == son else AraToplam(rows[i])
    return cols, rows


def _kurucu_sutun_sec(out: dict, cols: list, rows: list, sutunlar: Optional[str]):
    """Tur 78-X: ekranda sütun seçiciyle kaldırılan sütun Excel'e de yazılmaz. `sutunlar`: görünen ekran anahtarları (`s_<sütun>`,
    `o_<ölçü>`, `kalem`). Grup ve Tesis sütunları ekranın seçicisinde yoktur, kalır. Dönüş: (cols, rows, gizlenen başlıklar)."""
    secili = {x for x in (sutunlar or "").split(",") if x}
    adlar = _kurucu_adlari(out)
    if not secili or not secili & set(adlar):
        return cols, rows, []
    gizli = {ad for k, ad in adlar.items() if k not in secili}
    birim = birim_basliklari(out)
    birimler = {birim[m["key"]] for m in out["olculer"] if m["key"] in birim and f"o_{m['key']}" not in secili}
    kalan = [i for i, c in enumerate(cols) if c[0] not in gizli | birimler]
    if len(kalan) == len(cols):
        return cols, rows, []
    gizlenen = [c[0] for c in cols if c[0] in gizli]

    def kes(r):
        y = type(r)(r[i] for i in kalan)
        if type(r) is AltSatir and y and y[0] is None:   # Toplam etiketi kaldırılan ilk sütundaydı
            y[0] = "Toplam"
        return y
    return [cols[i] for i in kalan], [kes(r) for r in rows], gizlenen


def _kisa(x: dict) -> str:
    return x.get("kisa") or x["title"]


def birim_basliklari(out: dict) -> dict:
    """Tur 63-E EK-2: birimli ölçünün (miktar, birim fiyat) yanındaki birim sütununun başlığı, ≤ 15 karakter:
    "<kısa> · birimi" sığarsa o ("Miktar · birimi"); sığmazsa "Birim", doluysa "Birim 2", "Birim 3"… (taban/grup "Birim"
    sütunu ya da başka birimli ölçü — aynı başlıklı iki sütun olmaz, B5). Hangi ölçünün birimi "Açıklamalar"da.
    Dönüş: ölçü anahtarı → başlık (Excel sütunları ve Açıklamalar sayfası AYNI eşlemeyi kullanır)."""
    kullanilan = {_kisa(x) for x in (*out["gruplar"], *out["sutunlar"], *out["olculer"])} | {KAYIT_SUTUNU}
    sonuc = {}
    for m in out["olculer"]:
        if m.get("bicim") not in BIRIMLI_BICIM:
            continue
        aday, i = f"{_kisa(m)} · birimi", 1
        if len(aday) > KS.KISA_EN_COK or aday in kullanilan:
            aday = "Birim"
            while aday in kullanilan:
                i += 1
                aday = f"Birim {i}"
        kullanilan.add(aday)
        sonuc[m["key"]] = aday
    return sonuc


def excel_aciklamalari(out: dict):
    """Tur 63-E: Excel "Açıklamalar" sayfası (kısa → tam ad → açıklama): gruplar, taban sütunları, ölçüler, kayıt."""
    def b(x):
        return {"kisa": _kisa(x), "ad": x.get("ad") or x["title"], "aciklama": x.get("aciklama")}
    kayit = {"kisa": KAYIT_SUTUNU, "ad": "Kayıt sayısı (n)",
             "aciklama": "satırın hesaplandığı kayıt (kalem / teklif / talep kalemi) sayısı"}
    bb = birim_basliklari(out)
    birim = [{"kisa": bb[m["key"]], "ad": f"{m.get('ad') or m['title']} birimi",
              "aciklama": f"solundaki '{_kisa(m)}' sütununun birimi (satıra göre değişir; birimsiz sayı yazılmaz)"}
             for m in out["olculer"] if m["key"] in bb]
    return aciklamalar_sayfasi([*map(b, out["gruplar"]), *map(b, out["sutunlar"]), *map(b, out["olculer"]), *birim,
                                *([kayit] if kayit_sutunu_var(out) else [])])


@router.get("/excel")
def excel(request: Request, tanim: Optional[str] = Query(None, max_length=R.TANIM_EN_COK),
          rapor_id: Optional[int] = Query(None, ge=1), tf: List[str] = Query(default=[]),
          ara: Optional[str] = Query(None, max_length=ARA.AZAMI_UZUNLUK, description=_ARA),
          ara_sutun: List[str] = Query([], description=_ARA_SUTUN),
          sirala: Optional[str] = Query(None, max_length=120, description=_SIRALA),
          sutunlar: Optional[str] = Query(None, max_length=8000, description=_GORUNEN_SUTUNLAR),
          user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        acik = _acik(user)
        t, ad, uyari, sahip = _hazirla(conn, tanim, rapor_id, okuyan_uid(user), acik)     # 60-B2
        suz, okunus = _kurucu_tf(request, t, acik)
        ara = (ara or "").strip()
        if ara:
            # Tur 67-A H2: tablo araması da taban satırı süzgecine (ekranla aynı satırlar; grup/Toplam süzülenlerden)
            tf_suz = suz

            def suz(satirlar: list) -> list:
                return tablo_ara(tf_suz(satirlar) if tf_suz else satirlar, ara, ara_sutun, _kurucu_duz)
            okunus = " · ".join(x for x in (okunus, f"ara “{ara}”") if x)
        out = R.calistir(conn, t, acik, satir_suz=suz)
        _son_calistirma(conn, sahip, user)
    finally:
        conn.close()
    cols, rows = _excel_satirlari(out, sirala)
    cols, rows, gizlenen = _kurucu_sutun_sec(out, cols, rows, sutunlar)
    tf_notu = _tf_notu(out, okunus)
    tavan_notu = _tf_tavan_notu(out)
    notlar = ([tf_notu] if tf_notu else []) + ([tavan_notu] if tavan_notu else []) + _excel_notlari(out) + uyari + out.pop("yetki_uyarilari", [])
    if gizlenen:
        notlar.append("Ekranda gizlenen sütunlar Excel'e yazılmadı: " + ", ".join(gizlenen))
    if sirala:
        notlar.append(f"Ekrandaki sırayla ({_sira_okunus(sirala, _kurucu_adlari(out))}): grup ara toplamları yazılmadı "
                      "(satırlar grup dışında sıralı); Toplam tüm satırlardan.")
    pv = out.get("pivot") or {}
    if pv.get("kesilen_sutun"):     # Tur 42 madde 2: çapraz tablo Excel'e yazılmaz; ekrandaki sütun kesmesi açıkça söylenir
        notlar.append(f"Çapraz tablo: ekranda ilk {pv['sutun_siniri']} sütun, {pv['kesilen_sutun']} sütun daha var "
                      "(toplamlar tümünden). Çapraz tablo Excel'e aktarılmaz; bu sayfadaki satırlar eksiksizdir.")
    # B3: "Satır sayısı" taban satırlarıdır — Toplam ve ara toplam satırları SAYILMAZ (ekrandaki satır sayacıyla aynı)
    taban_satiri = sum(1 for s in out["satirlar"] if s["tur"] == "satir")
    content = _build(ad, "Rapor", cols, rows, out["dayanak"]["suzgec"], notlar, satir_sayisi=taban_satiri,
                     extra_sheets=[excel_aciklamalari(out)] + haric_sayfalari(out),
                     ust_satirlar=HT.excel_ust_satirlari(out.get("haric")))
    return _xlsx(content, "rapor.xlsx", request, user)


def haric_sayfalari(out: dict) -> list:
    """Tur 63-F (Mesaj 41 J): not açıksa ayrı "Çıkarılanlar" sayfası; gizliyse sayfa YOK (rozet + kayıt sayısı
    Dayanak'ta — _excel_notlari). Okuyandan bağımsız: dosya iletilir, gizli not dosyada da gizlidir."""
    sat = HT.cikarilanlar_satirlari(out.get("haric"))
    return [("Çıkarılanlar", HT.CIKARILANLAR_SUTUNLARI, sat)] if sat else []


def _para_birimi_notu(out: dict, birim: str) -> str:
    return "Para birimi başına: " + "; ".join(
        f"{p['para_birimi']} {p['tutar'] if p['tutar'] is not None else 'veri yok'} ({p['kalem']} {birim}"
        f"{', kur yok ' + str(p['kur_yok']) if p['kur_yok'] else ''})" for p in out["para_birimleri"])


def _supheli_notu(d: dict) -> str:
    """KAPI takip kararı 1: "10× şüphe N teklif · X" — X para birimi başına (para birimleri toplanmaz)."""
    x = "; ".join(f"{pb} {t}" for pb, t in d["supheli_tutar"].items())
    b = "; ".join(f"{pb} {t}" for pb, t in d["belirsiz_tutar"].items())
    return (f"10× şüphe {d['supheli_teklif']} teklif" + (f" · {x}" if x else "")
            + f" · 10× belirsiz (az örnek) {d['belirsiz_teklif']} kayıt" + (f" · {b}" if b else "")
            + f" — {d['suphe_kurali']}")


def _excel_notlari(out: dict) -> list:
    """Excel "Dayanak" notları — ekrandaki dayanakla aynı sayılar. Teklif tabanı kendi kur kuralını ve sayaçlarını
    yazar; sütun kuralı altında açık kapsam dışı notu (boş tablo "teklif yok" demek değildir).
    Tur 63-F: rapordan satır çıkarıldıysa İLK not çıkarma satırıdır (gizli notta yalnız rozet + kayıt sayısı)."""
    return HT.disa_aktarim_notlari(out.get("haric")) + _excel_notlari_t62(out)


def _excel_notlari_t62(out: dict) -> list:
    d = out["dayanak"]
    tum = "toplamlar süzülen satırlardan" if d.get("tablo_filtresi") else "toplamlar tümünden"
    if out.get("kapsam_disi"):
        return [f"Taban: {out['taban']['title']} · {out['kapsam_disi']['neden']} — boş tablo \"teklif yok\" "
                f"demek değildir; sayılar hesaplanmadı (0 değil)", f"Yetki: {R.YETKI_NOTU}"]
    if out.get("kayit_birimi") == "teklif":
        notlar = [f"Taban: {out['taban']['title']} · {d['satir']} satır ({d['kesilen_satir']} satır sınır dışında, "
                  f"{tum}) · {d['teklif']} teklif · talep no boş {d['talep_nosuz']} · "
                  f"tedarikçisiz {d['tedarikcisiz']}",
                  f"TL toplamı: {d['kur_kurali']} Kur yok {d['kur_yok']} teklif, tutar boş {d['tutar_bos']} "
                  f"teklif hariç.", _supheli_notu(d), _para_birimi_notu(out, "teklif")]
        if out.get("veri_yok"):
            notlar.append(out["veri_yok"])
        return notlar + [f"Yetki: {R.YETKI_NOTU}"]
    if out.get("kayit_birimi") == "talep":
        return [f"Taban: {out['taban']['title']} · {d['satir']} satır ({d['kesilen_satir']} satır sınır dışında, "
                f"{tum}) · {d['talep_kalem']} talep kalemi · {d['talep']} talep · siparişe dönen {d['siparise_donen']}",
                f"Talep tarihi yok {d['talep_tarihi_yok']} kalem · bekleme günü veri yok {d['bekleme_veri_yok']} kalem "
                f"(ortalamaya girmez, 0 sayılmaz).", d["talep_kurali"], f"Yetki: {R.YETKI_NOTU}"]
    return [f"Taban: {out['taban']['title']} · {d['satir']} satır ({d['kesilen_satir']} satır sınır dışında, "
            f"{tum}) · {d['kalem']} kalem · {d['siparis']} sipariş",
            _olcu_dayanagi_notu(out),
            f"TL toplamı: {d['kur_kurali']} Kur yok {d['kur_yok']} kalem, tutar boş {d['tutar_bos']} kalem hariç.",
            *_teslim_notu(out), _para_birimi_notu(out, "kalem"), f"Yetki: {R.YETKI_NOTU}"]


def _olcu_dayanagi_notu(out: dict) -> str:
    """Madde 8: her ölçünün kaç kayıttan hesaplandığı (toplam satırının n'i) — ekrandaki dayanak satırıyla aynı."""
    n = out["toplam"]["n"]
    return "Ölçü dayanağı: " + " · ".join(
        f"{m['title']} {n[m['key']] if n.get(m['key']) is not None else 'veri yok'} kayıttan" for m in out["olculer"])


def _teslim_notu(out: dict) -> list:
    """Madde 8: OTIF / teslim süresine GİRMEYEN kalem sayaçları (hesaplanıyordu, görünmüyordu)."""
    d, secili = out["dayanak"], {m["key"] for m in out["olculer"]}
    notlar = []
    if "otif" in secili:
        notlar.append(f"Tam teslim %: teslim durumu yok {d['teslim_durumu_yok']} kalem hariç.")
    if "teslim_suresi" in secili:
        notlar.append(f"Teslim süresi: teslim tarihi yok {d['teslim_tarihi_yok']} · tutarsız tarih (stok girişi "
                      f"onaydan önce) {d['teslim_negatif']} · {LEAD_MAX_DAYS} gün üstü {d['teslim_365_ustu']} kalem "
                      f"hariç.")
    return notlar



class RaporCreate(BaseModel):
    name: str
    tanim: Optional[dict] = None
    hazir: Optional[dict] = None      # Tur 42 K1: hazır rapor + parametreleri (tanim ile birlikte verilmez)
    shared: bool = False
    kaynak_id: Optional[int] = None   # Tur 63-F2: "Kopyasını kaydet" — çıkarmalar SUNUCUDA kaynak rapordan kopyalanır

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return _ad(v)


class RaporUpdate(BaseModel):
    name: Optional[str] = None
    tanim: Optional[dict] = None
    shared: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return None if v is None else _ad(v)


@router.get("")
def list_raporlar(user: dict = Depends(get_current_user)):
    uid = okuyan_uid(user)          # Tur 60-B2: kişi önizlemesinde kişinin Raporlarım'ı
    conn = get_db()
    try:
        acik = _acik(user)
        rows = conn.execute(f"{_SEC} WHERE {P.gorunur_kosulu('r')} "
                            "ORDER BY (r.user_id = ?) DESC, r.name COLLATE NOCASE, r.id",
                            (uid, uid, uid, uid)).fetchall()
        return [_satir(conn, r, uid, acik, _yonetici_rolu(user)) for r in rows]
    finally:
        conn.close()


@router.post("")
def create_rapor(body: RaporCreate, user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        acik = _acik(user)
        if body.shared and not _yonetici_rolu(user):
            raise HTTPException(403, P.TUM_KULLANICILAR_YALNIZ_YONETICI)
        if (body.tanim is None) == (body.hazir is None):
            raise HTTPException(400, "tanim ya da hazir (yalnız biri) gerekli")
        if body.hazir is not None:
            taban, s = HAZIR_TABAN, _hazir_kaydi_sakla(conn, body.hazir, user, acik)
        else:
            t = R.denetle(conn, _haricsiz(body.tanim), acik)   # motorla AYNI kapı (B7); 63-F: haric istemciden gelmez
            if body.kaynak_id is not None:                     # 63-F2: kopya kaynağın çıkarmalarını TAŞIR (sunucudan)
                # F3 (DOGRULAMA-63F B5, KAPI kararı — KABUL EDİLEN DAVRANIŞ): not gizleme SUNUM içindir, gizlilik değil.
                # Kopyalayan kendi kopyasının SAHİBİDİR: gizli not bayrağı taşınır ama sahip olarak ayrıntıyı görür ve
                # notu açabilir; kaynak rapor gizli kalır. Test: tests/test_t63f3_denetim.py::test_B5_…
                kay = _gorunur(conn, body.kaynak_id, user["id"])
                if kay is None:
                    raise HTTPException(404, "Kaynak rapor bulunamadı")
                kh = _sakli_haric(kay["definition"])
                if kh and kh.get("satirlar"):
                    if t["taban"] not in HT.TABAN_DUZEYI:
                        raise HTTPException(400, "Kaynak raporda çıkarılmış satır var — kopya bu tabanda kaydedilemez")
                    t["haric"] = kh
            taban, s = t["taban"], _saklama(conn, t)
        try:
            cur = conn.execute("INSERT INTO main.saved_reports(user_id, name, base, definition, shared) "
                               "VALUES (?,?,?,?,?)", (user["id"], body.name, taban, s, int(body.shared)))
        except Exception as e:
            if "UNIQUE" in str(e):
                raise HTTPException(409, "Aynı adla bir raporunuz var")
            raise
        if body.shared:
            P.herkese_ayarla(conn, cur.lastrowid, True)
        conn.commit()
        return _satir(conn, _gorunur(conn, cur.lastrowid, user["id"]), user["id"], acik)
    finally:
        conn.close()


@router.put("/{rapor_id}")
def update_rapor(rapor_id: int, body: RaporUpdate, request: Request, user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        eski = _sahibi(conn, rapor_id, user["id"])
        acik = _acik(user)
        if body.tanim is not None and eski["base"] == HAZIR_TABAN:
            raise HTTPException(400, HAZIR_KAYIT_NOTU)
        sets, params = [], []
        if body.name is not None:
            sets.append("name = ?"); params.append(body.name)
        if body.tanim is not None:
            t = R.denetle(conn, _haricsiz(body.tanim), acik)
            _haric_aktar(t, _sakli_haric(eski["definition"]))   # Tur 63-F: üzerine kaydet çıkarmaları KORUR (erken 400)
            sets += ["definition = ?", "base = ?"]; params += [None, t["taban"]]    # tanım kilit içinde (aşağıda)
        if body.shared is not None and body.shared != P.herkese_acik(conn, rapor_id):
            if "rapor.paylas" not in acik:                         # Tur 50-C: paylaşımı değiştirmek = paylaşmak
                from app import yetki_profili as YP
                raise EkranKapali(["rapor.paylas"], YP.IZIN_NEDENI["rapor.paylas"])
            if body.shared and not _yonetici_rolu(user):           # açmak yalnız Yönetici; kapatmak sahibin hakkı
                raise HTTPException(403, P.TUM_KULLANICILAR_YALNIZ_YONETICI)
            P.herkese_ayarla(conn, rapor_id, body.shared)      # eski alan = "Tüm kullanıcılar" hedefi
            denetim(request, "rapor_paylasim", user=user, target=str(rapor_id),
                    detail={"tum_kullanicilar": bool(body.shared)})
        if sets:
            if body.tanim is not None:
                # F3 (B3): çıkarmalar yazma kilidi altında TAZE tanımdan — eşzamanlı çıkar / geri al / not kaybolmaz
                if not conn.in_transaction:
                    conn.execute("BEGIN IMMEDIATE")
                taze = conn.execute("SELECT definition FROM main.saved_reports WHERE id = ?", (rapor_id,)).fetchone()
                _haric_aktar(t, _sakli_haric(taze["definition"]) if taze is not None else None)
                params[sets.index("definition = ?")] = _saklama(conn, t)
            try:
                conn.execute(f"UPDATE main.saved_reports SET {', '.join(sets)}, updated_at = datetime('now') "
                             "WHERE id = ? AND user_id = ?", params + [rapor_id, user["id"]])
            except Exception as e:
                if "UNIQUE" in str(e):
                    raise HTTPException(409, "Aynı adla bir raporunuz var")
                raise
        conn.commit()
        return _satir(conn, _gorunur(conn, rapor_id, user["id"]), user["id"], acik)
    finally:
        conn.close()


@router.delete("/{rapor_id}")
def delete_rapor(rapor_id: int, user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        _sahibi(conn, rapor_id, user["id"])
        conn.execute("DELETE FROM main.saved_reports WHERE id = ? AND user_id = ?", (rapor_id, user["id"]))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "id": rapor_id}


# ─── Hazır raporlar (Mesaj 28 — Raporlar 1/3) ─────────────────────────────────────────────────────────────────────

# Tur 40: hazır raporda dönem tarih aralığı (Tur 39 U2 deseni — filters.aralik_coz; geçersiz/eksik → 400). Yalnız
# kaynak uçları aralığı uygulayan raporda geçerli (yanıt `aralik`); diğerinde dayanakta "uygulanmaz" yazar.
_BAS = "Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer"
_BIT = "Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte"
_N = "Dönem özeti: ilk N ürün (1–50, varsayılan 8); diğer raporlar yok sayar"
_HIZMET = "Dönem özeti: hizmet sayılacak ürün grubu kimliği (tekrarlanabilir; alt grupları dahil)"
# Tur 42 K1 — yalnız belge (doğrulama hazir_raporlar._kirilim / _parcali_esik → 400)
_KIRILIM = "Teslim süresi: kırılım tedarikci | urun | kategori (varsayılan tedarikci); diğer raporlar yok sayar"
_GUN = "Parçalı alım: pencere (gün, 1–365, varsayılan 7); diğer raporlar yok sayar"
_EN_AZ = "Parçalı alım: pencerede en az sipariş (2–50, varsayılan 2); diğer raporlar yok sayar"
_SIRA = "Dönem özeti: İlk N sıralama ölçütü harcama | siparis | miktar | fiyat (varsayılan harcama); diğer raporlar yok sayar"
_BIRIM = "Dönem özeti: miktar/fiyat sıralamasında ölçü birimi (yoksa kapsamda en sık)"
_PB = "Dönem özeti: fiyat sıralamasında para birimi (yoksa kapsamda en sık)"


# U43 (karar 2026-10-07) — toplanabilir sütun kuralı TEK kaynak: Excel'in formüllü Toplam'ı (_hazir_xlsx) ve ekranın
# Toplam satırı (yanıttaki `toplanir` işareti) buradan beslenir. Toplanır: TL tutar (money; "toplama girmez" yazanı
# hariç) · sayım (int) YALNIZ rapor tanımında açık işaretliyse (hazir_raporlar.Sutun.toplanir — S43 KAPI 2: sipariş
# sayımı yalnız satırlar siparişleri paylaştırıyorsa; ürün/kategori kırılımında toplanmaz; varsayılan toplanmaz) ·
# kendi para birimindeki tutar ve miktar YALNIZ ayraç sütunu (para birimi / birim) tek değerliyse. Toplanmaz: ortalama,
# fiyat, yüzde/oran, gün/vade, ayrık sayım (tedarikçi sayısı, ürün, grup, HHI), tarih, metin.
_TOPLANIR_PARA_NUM = frozenset({"tutar", "toplam_farki"})
_PARA_SUTUNU = ("para_birimi", "pb")
_PARA_KARISIK, _BIRIM_KARISIK = "para birimi karışık", "birim karışık"


def toplam_isaretle(sutunlar: list) -> list:
    """Rapor tablosu sütunlarına `toplanir` · `toplam_ayrac` · `toplam_karisik` işaretini yazar (yerinde, eş-güçlü)."""
    import re

    anahtarlar = {c["anahtar"] for c in sutunlar}
    pb = next((k for k in _PARA_SUTUNU if k in anahtarlar), None)
    for c in sutunlar:
        tur, k = c.get("tur"), c.get("anahtar")
        # Tur 45: kısa başlığın uzun tanımı `aciklama`da — kural ("toplama girmez", "TL") ikisinden birlikte okunur
        baslik = f'{c.get("baslik") or ""} {c.get("aciklama") or ""}'.strip()
        toplanir, ayrac, karisik = False, None, None
        if tur == "money":
            toplanir = "toplama girmez" not in baslik.lower() and not c.get("toplanmaz")   # Tur 43: tanımın açık kapatması
            if toplanir and pb and not re.search(r"\bTL\b", baslik):
                ayrac, karisik = pb, _PARA_KARISIK
        elif tur == "int":
            toplanir = c.get("toplanir") is True        # tanımın açık işareti (eş-güçlü: ikinci çağrı aynı sonucu verir)
        elif tur == "num" and k == "miktar" and "birim" in anahtarlar:
            toplanir, ayrac, karisik = True, "birim", _BIRIM_KARISIK
        elif tur == "num" and k in _TOPLANIR_PARA_NUM and pb:
            toplanir, ayrac, karisik = True, pb, _PARA_KARISIK
        c["toplanir"], c["toplam_ayrac"], c["toplam_karisik"] = toplanir, ayrac, karisik
    return sutunlar


def _hazir(request: Request, hazir_id: str, year, company_id, user, bas=None, bit=None):
    r = H.RAPOR.get(hazir_id)
    if r is None:
        raise HTTPException(404, "Rapor bulunamadı")
    acik = _acik(user)
    H.kapi(r, acik)          # yetki = yokluk: kişi izni / kaynak ekranları (403); katalogda zaten yok
    conn = get_db()
    try:
        kilit = H.kilit(conn, r, H._sutun_durumlari(conn))
        b = H.Baglam(year, company_id, request.query_params.getlist("f"), request, user, acik, aralik_coz(bas, bit))
        out = H.calistir(conn, r, b, kilit)
        # Z5: göreli tarih (Son 30 gün…) veri tarihine göre — Kişi deseni (firma kapsamına uyar, yıla uymaz)
        out["reference_date"] = M.ref_date_firma(conn, company_id)
        if out.get("tablo"):
            toplam_isaretle(out["tablo"]["sutunlar"])   # U43: ekran Toplam satırı = Excel Toplam'ı (aynı kural)
        return out
    finally:
        conn.close()


# .xlsx rotası ÖNCE: "/hazir/{hazir_id}" "x.xlsx"i de yakalardı
@router.get("/hazir/{hazir_id}.xlsx")
def hazir_excel(request: Request, hazir_id: str, year: Optional[int] = None, company_id: Optional[int] = None,
                bas: Optional[str] = Query(None, max_length=10, description=_BAS),
                bit: Optional[str] = Query(None, max_length=10, description=_BIT),
                n: Optional[str] = Query(None, max_length=6, description=_N),
                hizmet: List[str] = Query([], description=_HIZMET),
                kirilim: Optional[str] = Query(None, max_length=12, description=_KIRILIM),
                gun: Optional[str] = Query(None, max_length=6, description=_GUN),
                en_az: Optional[str] = Query(None, max_length=6, description=_EN_AZ),
                sira: Optional[str] = Query(None, max_length=10, description=_SIRA),
                birim: Optional[str] = Query(None, max_length=20, description=_BIRIM),
                para_birimi: Optional[str] = Query(None, max_length=10, description=_PB),
                ara: Optional[str] = Query(None, max_length=ARA.AZAMI_UZUNLUK, description=_ARA),
                ara_sutun: List[str] = Query([], description=_ARA_SUTUN),
                sirala: Optional[str] = Query(None, max_length=120, description=_SIRALA),
                sutunlar: Optional[str] = Query(None, max_length=8000, description=_GORUNEN_SUTUNLAR),
                user: dict = Depends(get_current_user)):
    out = _hazir(request, hazir_id, year, company_id, user, bas, bit)
    out, filtre_notu = _hazir_tf(request, out)
    return _xlsx(_hazir_xlsx(out, user, filtre_notu, sutunlar), f"rapor-{hazir_id}.xlsx", request, user)


# Rapor sütun türü → tablo filtresi türü (ekran HazirRaporPage RAPOR_TURU ile aynı; para TL karşılığı, kur yok bayrağı yok)
_TF_TURU = {"int": "sayi", "num": "sayi", "fiyat": "sayi", "kur": "sayi", "pct": "sayi", "money": "sayi", "date": "tarih", "vade": "sayi"}


def _hazir_tf(request: Request, out: dict):
    """Mesaj 30 yayma (Z1): ekranda süzülen rapor tablosu Excel'e AYNI kuralla (`tablo_filtre`, istemci `tfSuz` ile
    eşitliği ortak fikstürle kanıtlı) — `tf` yoksa tümü. Bilinmeyen sütun / bozuk koşul 400 (sessiz tümü yok).
    Tur 67-A H2/H4: tablo araması (`ara`, görünen sütunlar `ara_sutun`) ve başlık sıralaması (`sirala`) da — indirilen
    satır = ekrandaki satır, aynı sırayla."""
    ham = request.query_params.getlist("tf")
    # getlist (tek değer okuyucusu yerine): çağıran yalnız `getlist` sağlayan sorgu nesnesi de verebilir
    ara = ((request.query_params.getlist("ara") or [""])[-1] or "").strip()
    sirala = (request.query_params.getlist("sirala") or [None])[-1]
    t = out.get("tablo")
    if not ham and not ara and not sirala:
        return out, None
    if not t:
        raise HTTPException(400, "bu raporun tablosu yok")
    kalan, parcalar = t["satirlar"], []
    if ham:
        kat = {c["anahtar"]: TF.Sutun(c["anahtar"], c["baslik"], "tablo", _TF_TURU.get(c["tur"], "metin"))
               for c in t["sutunlar"]}
        try:
            kosullar = TF.tf_coz(kat, ham, out.get("reference_date"))   # Z5: göreli tarih ekrandaki veri tarihine göre
        except ValueError as e:
            raise HTTPException(400, str(e))
        kalan = TF.tf_python(kalan, kosullar)
        parcalar += [k.okunus for k in kosullar]
    turler = {c["anahtar"]: c["tur"] for c in t["sutunlar"]}
    if ara:
        kalan = tablo_ara(kalan, ara, request.query_params.getlist("ara_sutun"), lambda r: r, turler)
        parcalar.append(f"ara “{ara}”")
    if sirala:
        kalan = tablo_sirala(kalan, sirala, set(turler), lambda r, k: r.get(k))
        parcalar.append(_sira_okunus(sirala, {c["anahtar"]: c["baslik"] for c in t["sutunlar"]}))
    if not ham and not ara:
        notu = f"{len(kalan)} satır — ekrandaki sırayla: {parcalar[-1]}"
    else:
        notu = (f"{len(kalan)} / {len(t['satirlar'])} satır — ekrandaki {'filtreli ' if ham else ''}satırlar: "
                + " · ".join(parcalar))
    return {**out, "tablo": {**t, "satirlar": kalan}}, notu


# ── Tur 67-A H2/H4: rapor tablosunun araması ve başlık sıralaması sunucuda (Excel = ekran) ─────────────────────────────
_TR_ABC = "abcçdefgğhıijklmnoöprsştuüvwxyz"


def _tr_kucuk(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def _tr_anahtar(s: str) -> list:
    """İstemci `Intl.Collator('tr-TR', {numeric: true, sensitivity: 'base'})` eşi: büyük/küçük harf ayrımı yok, Türkçe
    harf sırası (c < ç, g < ğ, ı < i, o < ö, s < ş, u < ü), rakam dizisi sayı olarak; noktalama/boşluk rakamdan önce."""
    out = []
    for parca in re.split(r"(\d+)", _tr_kucuk(s)):
        if not parca:
            continue
        if parca.isdigit():
            out.append((1, int(parca)))
            continue
        for ch in parca:
            i = _TR_ABC.find(ch)
            out.append((2, i) if i >= 0 else (2, 100 + ord(ch)) if ch.isalpha() else (0, ord(ch)))
    return out


def _sira_degeri(v):
    """İstemci `sortValue` eşi: sayı / metin; diğerleri (None, bool, sonsuz) boş."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return v if math.isfinite(v) else None
    return v if isinstance(v, str) else None


def tablo_sirala(satirlar: list, sirala: str, gecerli: set, deger) -> list:
    """`<anahtar>:<asc|desc>` → satırlar (kararlı). Boş en sonda (iki yönde de; istemci `sortRows` ile aynı kural).
    Bilinmeyen sütun / yön 400 (sessiz sırasız yok)."""
    anahtar, _, yon = (sirala or "").rpartition(":")
    if anahtar not in gecerli or yon not in ("asc", "desc"):
        raise HTTPException(400, f"geçersiz sıralama: {sirala}")
    isaret = 1 if yon == "asc" else -1

    def kars(a, b):
        va, vb = _sira_degeri(deger(a, anahtar)), _sira_degeri(deger(b, anahtar))
        if va is None or vb is None:
            return 0 if (va is None) == (vb is None) else (1 if va is None else -1)
        if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
            c = (va > vb) - (va < vb)
        else:
            ka, kb = _tr_anahtar(str(va)), _tr_anahtar(str(vb))
            c = (ka > kb) - (ka < kb)
        return c * isaret
    return sorted(satirlar, key=functools.cmp_to_key(kars))


def _sira_okunus(sirala: str, adlar: dict) -> str:
    anahtar, _, yon = sirala.rpartition(":")
    return f"sıra: {adlar.get(anahtar, anahtar)} {'artan' if yon == 'asc' else 'azalan'}"


def _tr_sayi(x: str) -> str:
    return x.replace(",", "_").replace(".", ",").replace("_", ".")


def _ekran_bicimleri(v, tur: Optional[str]) -> tuple:
    """Tur 64-A `bicimler` + ekranın yazdığı biçim (tutar yuvarlanmış + "TL", yüzde/ondalık tek basamak) — arama
    kullanıcının ekranda gördüğü yazımla da bulsun (istemci hücre metnini de arar)."""
    out = list(ARA.bicimler(v))
    if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
        if tur == "money":
            out.append(_tr_sayi(f"{round(v):,}") + " TL")
        elif tur in ("pct", "num"):
            bir = _tr_sayi(f"{v:,.1f}")
            out += [("%" if tur == "pct" else "") + bir, bir[:-2] if bir.endswith(",0") else bir]
        elif tur == "fiyat":
            out.append(H.fiyat_metni(v))
        elif tur == "kur":                      # Tur 90-D: kur 2–4 ondalık (çekmecenin kur_metni ile aynı)
            out.append(M.kur_metni(v))
    return tuple(out)


def tablo_ara(satirlar: list, ara: str, sutunlar: list, duz, turler: Optional[dict] = None) -> list:
    """Tur 64-A tablo araması sunucuda — istemci `satirlariAra` ile AYNI kural: terimler `arama._AYRAC` ile ayrılır,
    her terim (bitişik biçim) satırın görünen sütun değerlerinden birinin bitişik yazımında geçer (VE). Değerler
    `arama.satir_degerleri` (+ ekrandaki biçim). `sutunlar` boşsa tüm sütunlar."""
    if len(ara) > ARA.AZAMI_UZUNLUK:
        raise HTTPException(422, f"Arama en çok {ARA.AZAMI_UZUNLUK} karakter olabilir.")
    terimler = [b for b in (ARA.bitisik(p) for p in ARA._AYRAC.split(ara)) if b]
    if not terimler:
        return satirlar
    izin = set(sutunlar) if sutunlar else None
    tur = turler or {}

    def uyar(r) -> bool:
        d = duz(r)
        degerler = [b for k in d if izin is None or k in izin
                    for v in ARA.satir_degerleri({k: d[k]}) for b in _ekran_bicimleri(v, tur.get(k))]
        katli = [x for x in (ARA.bitisik(b) for b in degerler) if x]
        return all(any(t in k for k in katli) for t in terimler)
    return [r for r in satirlar if uyar(r)]


@router.get("/hazir/{hazir_id}")
def hazir_rapor(request: Request, hazir_id: str, year: Optional[int] = None, company_id: Optional[int] = None,
                bas: Optional[str] = Query(None, max_length=10, description=_BAS),
                bit: Optional[str] = Query(None, max_length=10, description=_BIT),
                n: Optional[str] = Query(None, max_length=6, description=_N),
                hizmet: List[str] = Query([], description=_HIZMET),
                kirilim: Optional[str] = Query(None, max_length=12, description=_KIRILIM),
                gun: Optional[str] = Query(None, max_length=6, description=_GUN),
                en_az: Optional[str] = Query(None, max_length=6, description=_EN_AZ),
                sira: Optional[str] = Query(None, max_length=10, description=_SIRA),
                birim: Optional[str] = Query(None, max_length=20, description=_BIRIM),
                para_birimi: Optional[str] = Query(None, max_length=10, description=_PB),
                offset: int = Query(0, ge=0, description=_OFFSET),
                limit: Optional[int] = Query(None, ge=1, le=SAYFA_EN_COK, description=_LIMIT),
                user: dict = Depends(get_current_user)):
    out = _hazir(request, hazir_id, year, company_id, user, bas, bit)
    t = out.get("tablo")
    _hazir_cikarma_isaretle(out, user, H.RAPOR[hazir_id])
    if limit is not None and t:
        # Tur 50-A: sütun toplamı (ekranın Toplam satırı) sayfadan ÖNCE tüm satırlardan; sonra yalnız görünen satırlar
        t["sutun_toplami"] = sutun_toplami(t["sutunlar"], t["satirlar"])
        t["satirlar"], t["sayfa"] = sayfala(t["satirlar"], offset, limit)
    # Tur 68-B hız: FastAPI'nin dönüş değerine uyguladığı jsonable_encoder'ın birebir eşi (H._kodla) + aynı JSONResponse
    # (varsayılan yanıt sınıfı; bağımlılıklarda Response parametresi yok → başlık kaybı yok). Gövde baytları aynı.
    return JSONResponse(H._kodla(out))


# Tur 63-H EK-H3: motor tanımı olmayan hazır raporda satır menüsü GİZLENMEZ — "Rapordan çıkar" kilitli + neden; ürün /
# kalem satırında yönetici için kalıcı kural yolu (Ayarlar ucu). Kural bu raporu değiştirmiyorsa kilit nedeni söyler.
HAZIR_YALNIZ_KURAL = "Bu raporda yalnız kalıcı kural kurulabilir — kendin-kur tanımı yok, kopya çıkarılamaz"
HAZIR_KURAL_ETKISIZ = ("Bu raporda satır çıkarılamaz — kendin-kur tanımı yok; kalıcı kural da bu raporun sayılarını "
                       "değiştirmez (rapor fiyat / tasarruf ölçüsü kullanmıyor)")
HAZIR_CIKARILAMAZ = "Bu raporda satır çıkarılamaz — kendin-kur tanımı yok"
# Tur 65-B: satırı TEK KAYDA İNMEYEN (toplam / oran / kişi / firma / ay satırı) hazır rapor — menü yine gelir (sessiz
# eksik yok): "Rapordan çıkar" kilitli + neden; kalıcı kural yolu Ayarlar › Hariç tutma (kayıt orada seçilir).
HAZIR_TOPLU = ("Bu raporda satır çıkarılamaz — satır tek kayda inmiyor (toplam / oran satırı); ürün ya da kalemi "
               "Ayarlar › Hariç tutma'dan kalıcı kuralla çıkarın")
HAZIR_TOPLU_ETKISIZ = ("Bu raporda satır çıkarılamaz — satır tek kayda inmiyor (toplam / oran satırı); kalıcı kural da "
                       "bu raporun sayılarını değiştirmez (rapor fiyat / tasarruf ölçüsü kullanmıyor)")


def _hedef_kimligi(s: dict, duzey: str):
    k = s.get("kayit") or {}
    h = k.get("id")
    return h if (k.get("tur") == duzey and isinstance(h, int) and not isinstance(h, bool) and h > 0) else None


def _hazir_cikarma_isaretle(out: dict, user: dict, r=None) -> None:
    """Tur 63-H EK-H2: hazır rapor sayfasında satır çıkarma. "Kendin kur" motor tanımı olan ve tabanı satır düzeyine
    eşlenen hazır raporda (çıkarma motor tanımının kopyasına yazılır; hazır rapor herkes için değişmez):
    `haric_yetki` (kurucu çalıştırma yanıtıyla aynı biçim) + her tablo satırına `haric_hedef` = satırın varlık kimliği,
    yalnız varlık türü raporun satır düzeyiyle aynıysa (aksi None → satırda eylem kapalı + nedenli). Kilitli raporda yok.
    EK-H3: motor tanımı YOKSA ve satırlar tek bir çıkarma düzeyindeyse (ürün / kalem / tedarikçi / sipariş) alan yine
    gelir: `cikarabilir` False + neden, `yalniz_kural` True; kalıcı kural yalnız ürün / kalem + yönetici, `kural_etkili`
    = kural bu raporun sayılarını değiştirir mi (H.kalici_kural_etkili). Firma tabanlı motor / varlıksız satır: alan yok."""
    m = out.get("motor_tanimi") or {}
    t = out.get("tablo")
    if not t or out.get("kilit"):
        return
    duzey = HT.TABAN_DUZEYI.get(m.get("taban"))
    acik = _acik(user)
    if duzey is not None:
        out["haric_yetki"] = _haric_yetki(user, acik, True, {"taban": m["taban"]})
        out["haric_yetki"].update({"yalniz_kural": False, "kural_etkili": None,
                                   "kopya_notu": H.kopya_notu(r) if r is not None else None})
    elif not m and r is not None:
        tur = r.tablo.kayit[0] if (r.tablo and r.tablo.kayit) else None
        if tur == "*":      # kırılıma göre değişen satır türü (teslim sözü): satırlar tek düzeydeyse o düzey
            turler = {(s.get("kayit") or {}).get("tur") for s in t["satirlar"]} - {None}
            tur = next(iter(turler)) if len(turler) == 1 else None
        if tur not in HT.RAPOR_DUZEYLERI:
            _hazir_toplu_isaretle(out, user, acik, r)
            return
        duzey = tur
        etkili = H.kalici_kural_etkili(r)
        y = _haric_yetki(user, acik, True, {"taban": duzey})
        neden = (y["neden"] or (HAZIR_CIKARILAMAZ if duzey not in HT.KURAL_DUZEYLERI
                                else HAZIR_YALNIZ_KURAL if etkili else HAZIR_KURAL_ETKISIZ))
        y.update({"cikarabilir": False, "neden": neden, "kalem_de": False, "yalniz_kural": True,
                  "kural_etkili": etkili, "kopya_notu": None})
        out["haric_yetki"] = y
    else:
        if r is not None:          # firma / ay / kategori tabanlı motor: satır toplu (Tur 65-B)
            _hazir_toplu_isaretle(out, user, acik, r)
        return
    for s in t["satirlar"]:
        s["haric_hedef"] = _hedef_kimligi(s, duzey)


def _hazir_toplu_isaretle(out: dict, user: dict, acik, r) -> None:
    """Tur 65-B: satırı tek kayda inmeyen hazır rapor — `haric_yetki` gelir (`toplu` True, `duzey` None, çıkarma
    kilitli + neden); kalıcı kural yolu yönetici için Ayarlar ucu (`kural_kurabilir`), `kural_etkili` = kural bu raporun
    sayılarını değiştirir mi. Satırlara `haric_hedef` = None (tek kayıt yok). Yetki engeli (izleyici / önizleme) önce."""
    etkili = H.kalici_kural_etkili(r)
    y = _haric_yetki(user, acik, True, {"taban": "urun"})
    y.update({"cikarabilir": False, "neden": y["neden"] or (HAZIR_TOPLU if etkili else HAZIR_TOPLU_ETKISIZ),
              "duzey": None, "kalem_de": False, "yalniz_kural": True, "toplu": True, "kural_etkili": etkili,
              "kopya_notu": None})
    out["haric_yetki"] = y
    for s in out["tablo"]["satirlar"]:
        s["haric_hedef"] = None


def sutun_toplami(sutunlar: list, satirlar: list) -> dict:
    """Ekranın Toplam satırının HAM değerleri (web hazir.ts `raporToplami` ile aynı kural; biçim istemcide): yalnız
    `toplanir` sütun; ayraç sütunu (para birimi / birim) birden çok değerliyse `karisik` (toplanmaz); sayı yoksa None."""
    out = {}
    for c in sutunlar[1:]:
        if c.get("icinde"):     # hücre içi sayaç ("5 · olası 1") — ev sahibinin Toplam hücresinde düz toplam
            vs = [r.get(c["anahtar"]) for r in satirlar]
            out[c["anahtar"]] = {"deger": sum(v for v in vs if isinstance(v, (int, float)) and not isinstance(v, bool)),
                                 "ayrac": None, "karisik": None}
            continue
        if not c.get("toplanir"):
            continue
        k, ayrac_k = c["anahtar"], c.get("toplam_ayrac")
        ayrac = None
        if ayrac_k:
            degerler = {r.get(ayrac_k) for r in satirlar}
            if len(degerler) > 1:
                out[k] = {"deger": None, "ayrac": None, "karisik": c.get("toplam_karisik") or "—"}
                continue
            tek = next(iter(degerler), None)
            ayrac = tek if isinstance(tek, str) and tek else None
        sayilar = [v for v in (r.get(k) for r in satirlar)
                   if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")]
        out[k] = {"deger": round(sum(sayilar), 6) if sayilar else None, "ayrac": ayrac, "karisik": None}
    return out


_EXCEL_TURU = {"text": ("text", 30), "int": ("int", 12), "num": ("num", 14), "fiyat": ("fiyat", 14), "money": ("money", 18),
               "kur": ("num", 14),   # Tur 90-D: NUM_FMT #,##0.00## = 2–4 ondalık (ekran/çekmece kur_metni ile aynı)
               "pct": ("pct", 12), "date": ("date", 12), "vade": ("num", 14)}   # vade: 0 → "Peşin" metin (formülsüz)
# Tur 78-X: kapak yok, tablo 1. satırdan başlar; soru · kapsam · dayanak · hazırlayan "Dayanak" sayfasında


def _deger_metni(s: dict) -> str:
    if s["deger"] is None:
        return f"veri yok — {s['neden']}"
    n = f" · {s['n']} kayıttan" if s.get("n") is not None else ""
    return f"{s['deger']} {s['birim']}{n}"


def _hazir_xlsx(out: dict, user: dict, filtre_notu: Optional[str] = None, sutunlar: Optional[str] = None) -> bytes:
    """Tur 78-X: tablo 1. satırdan başlar (soru · kapsam · dayanak · kim `Dayanak` sayfasında); ham TRY hücre + formüllü Toplam
    (filtreye uyar, veriden bir boş satırla ayrı); ayrı Dayanak / Kur yok / Veri yok sayfaları. Hücre yazımı export._Sheet ile
    (metin kalkanı, sayı biçimi) — DB metni formül olarak açılmaz. `sutunlar`: ekranda görünen sütun anahtarları (`a,b,c`)."""
    import io
    from datetime import datetime

    from openpyxl.cell import WriteOnlyCell

    from app.database import aktif_sutun
    from app.filters import STANDART_ALANLAR
    from app.routers.export import HizliKitap, _Sheet, _Xlsx, bos_hucre_satirlari, dayanak_sayfasi, kapsam_disi

    d = out["dayanak"]
    t = out["tablo"] or {"sutunlar": [], "satirlar": [], "toplam": None, "satir_sayisi": 0, "kesildi": False}
    toplam_isaretle(t["sutunlar"])                   # U43: zamanlanmış gönderim de buradan geçer (rapor_paylasim)
    t = _hazir_tesis_kodu(t)
    gizlenen = []
    secili = {x for x in (sutunlar or "").split(",") if x}
    if secili:
        if "tesis" in secili:
            secili.add("tesis_kodu")                  # kod, Tesis sütununun Excel'deki ikizi: ekranda ayrı sütun değil
        kalan = [c for c in t["sutunlar"] if c["anahtar"] in secili or c.get("icinde") in secili]
        if kalan:                                     # hiçbiri tanınmadıysa tablo boşaltılmaz
            gizlenen = [c["baslik"] for c in t["sutunlar"] if c not in kalan]
            t = {**t, "sutunlar": kalan}
    simdi = datetime.now().replace(microsecond=0)
    kayit = f"{d['kayit']} kayıttan" if d["kayit"] is not None else "kayıt sayısı bu kaynakta verilmiyor"
    kur = f"kur yok {d['kur_yok']}" if d["kur_yok"] is not None else "kur yok: bu kaynakta sayılmaz"
    dayanak = f"{kayit} · {kur} · veri yok {len(d['veri_yok'])}"

    wb = HizliKitap()
    ws = wb.create_sheet("Rapor")
    cols = [(c["baslik"],) + _EXCEL_TURU.get(c["tur"], ("text", 20)) for c in t["sutunlar"]] or [("Rapor", "text", 40)]
    sheet = _Sheet(ws, cols, baski=out["soru"], toplamli=True)
    sheet.ornek = len(t["satirlar"]) + 1          # satırlar zaten bellekte: Toplam'ın genişliği hepsinden ölçülür
    anahtarlar = [c["anahtar"] for c in t["sutunlar"]]
    vadeli = {c["anahtar"] for c in t["sutunlar"] if c["tur"] == "vade"}     # Tur 43: 0 gün = "Peşin"

    def _h(k, v):
        return H.vade_hucresi(v) if k in vadeli else v
    for s in t["satirlar"]:
        sheet.append([_h(k, s.get(k)) for k in anahtarlar])
    alt = []
    # Etiket ilk METİN sütununa: sütun seçimi yalnız sayı bıraktıysa etiket yazılmaz, sayı hücresine metin girmez
    etiket_i = next((i for i, c in enumerate(cols) if c[1] == "text"), None)

    def _etiketli(etiket):
        satir = [None] * len(cols)
        if etiket_i is not None:
            satir[etiket_i] = etiket
        return satir
    genel_var = False
    if t["satirlar"]:
        toplam = _etiketli("Toplam")
        for i, sc in enumerate(t["sutunlar"]):
            if i == etiket_i or not sc["toplanir"]:
                continue
            ay = sc["toplam_ayrac"]
            if ay and len({s.get(ay) for s in t["satirlar"]}) > 1:
                toplam[i] = safe_text(sc["toplam_karisik"])     # ekranla aynı: karışık birim toplanmaz
                continue
            # SUBTOTAL(109): kullanıcı dosyada filtre uygulayınca Toplam görünen satırlardan (SUM gizli satırı da toplardı);
            # değeri önbellekte: Korumalı Görünüm hesap yapmaz, Toplam boş/0 görünmez. Sütunda sayı yoksa hücre boş.
            toplam[i] = sheet.toplam_formulu(i, "#,##0" if sc["tur"] == "int" else "#,##0.00")
        alt.append(toplam)
        # Z5: filtreliyken tümün toplamı süzülmüş satırların yanında DURMAZ (rapor oluşturucudaki ilke); Toplam = formül,
        # yalnız süzülen satırlar
        if not filtre_notu and t.get("toplam") and any(v is not None for v in t["toplam"].values()):
            genel = _etiketli("Genel toplam (tüm kayıtlar, ekran)")
            genel_var = True
            for i, k in enumerate(anahtarlar):
                if i != etiket_i and k in t["toplam"]:
                    genel[i] = sheet._cell(cols[i][1], _h(k, t["toplam"][k]))
            alt.append(genel)
    sheet.bitir(alt)

    _, kv = dayanak_sayfasi(wb)

    kv("Rapor", out["soru"])
    kv("Cevap", out["cevap"])
    kv("Kapsam", d["kapsam_notu"])
    # Tur 89-G: paylaşılan hazır rapor kaydında alıcıya uygulanamayan süzgeç (rapor GENİŞLEDİ) — kayıtlı raporun Excel'i
    # gibi "Not" satırı, Kapsam'ın hemen altında: dar kapsam adı taşıyan dosya genişlediğini kendisi söyler
    for u in out.get("uyarilar") or []:
        if isinstance(u, str) and u:
            kv("Not", u)
    kv("Dayanak", dayanak)
    if gizlenen:
        kv("Ekranda gizlenen sütunlar", "Excel'e yazılmadı: " + ", ".join(gizlenen))
    if alt and etiket_i is None:                           # etiketsiz alt satırların ne olduğu burada söylenir
        kv("Alt satırlar", "Tabloda metin sütunu yok: boş satırdan sonraki satır Toplam (filtreye uyar)"
           + (", altındaki Genel toplam (tüm kayıtlar, ekran)" if genel_var else ""))
    for prm in out.get("parametreler") or []:              # Tur 41 P: raporun parametreleri (ekrandaki şeritle aynı)
        kv(f"Parametre · {prm['ad']}", prm["deger"])
    kv("Kayıt sayısı", d["kayit"] if d["kayit"] is not None else "bu kaynakta verilmiyor")
    kv("Kur yok", d["kur_yok"] if d["kur_yok"] is not None else "bu kaynakta sayılmaz")
    kv("Tablo satırı", f"{len(t['satirlar'])} / {t['satir_sayisi']}"
       + (" (ilk satırlar; tamamı ekranda)" if t.get("kesildi") else ""))
    if filtre_notu:
        kv("Tablo filtresi (ekranda)", filtre_notu)
    for s in out["sayilar"]:
        kv(s["ad"], _deger_metni(s) + (f" — {s['kural']}" if s.get("kural") else ""))
    for n in d["notlar"]:
        kv("Not", n)
    for c in t["sutunlar"]:              # Tur 45: kısa sütun başlığının açıklaması (ekranda başlık ipucu)
        if c.get("aciklama"):
            kv(f"Sütun · {c['baslik']}", c["aciklama"])
    for n in d["uygulanmayan_suzgecler"]:
        kv("Uygulanmayan süzgeç", n)
    sutun = aktif_sutun()
    if sutun:
        alanlar = ", ".join(STANDART_ALANLAR.get(a, {}).get("label", a) for a, _ in sutun)
        kv("Veri yetkisi", f"alanlar: {alanlar} · kapsam dışı: {', '.join(kapsam_disi(sutun))}")
    now = WriteOnlyCell(wb["Dayanak"], value=simdi)
    now.number_format = "DD.MM.YYYY HH:MM:SS"
    kv("Dışa aktarma zamanı", now)
    kv("Hazırlayan", _hazirlayan(user))
    for k, v in bos_hucre_satirlari([sheet]):
        kv(k, v)

    # Tur 63-E: ayrı "Açıklamalar" sayfası (kısa başlık → açıklama) — rapor oluşturucu Excel'iyle aynı sayfa
    a_ad, a_cols, a_rows = aciklamalar_sayfasi({"kisa": c["baslik"], "ad": c["baslik"], "aciklama": c.get("aciklama")}
                                               for c in t["sutunlar"])
    kurlar = [s for s in out["sayilar"] if s["anahtar"] == "kur_yok"]
    if d["kur_yok"] is not None:
        kur_satiri = ["Kur yok kalem (toplama girmedi)", d["kur_yok"],
                      kurlar[0]["kural"] if kurlar and kurlar[0].get("kural") else
                      "kuru olmayan döviz kalemi TL toplamına girmez, sayılır"]
    else:
        kur_satiri = ["Kur yok sayacı", None, "bu raporun kaynağında kur çevrimi yok ya da sayılmıyor"]
    veri_yok = d["veri_yok"] or [{"ad": "—", "neden": "Tüm sayılar hesaplandı"}]
    for ad, sutun_list, satirlar in (
            (a_ad, a_cols, a_rows),
            ("Kur yok", [("Ne", "text", 30), ("Sayı", "int", 10), ("Kural", "text", 60)], [kur_satiri]),
            ("Veri yok", [("Sayı", "text", 30), ("Neden", "text", 60)], [[v["ad"], v["neden"]] for v in veri_yok])):
        ek = _Sheet(wb.create_sheet(ad), sutun_list, meta=True, say_bos=False)
        for r in satirlar:
            ek.append(r)
        ek.bitir()

    buf = io.BytesIO()
    wb.save(buf)
    x = _Xlsx(buf.getvalue())
    x.satir = len(t["satirlar"])
    return x


# ═══ Raporlar 3/3 (Mesaj 28 karar 7–8): paylaşım · alıcı gözüyle · zamanlama · Gelen raporlar ══════════════════════
# Kurallar app/services/rapor_paylasim.py başında. Özet: rapor yetki taşımaz; okuyan/alıcı KENDİ yetkisiyle görür;
# "onun gözüyle" = hedef ∩ bakan (bakanın göremediği sayı üretilmez); boş yetkide zamanlanmış rapor gitmez.

def _alici_sayisi(conn, rapor_id: int) -> int:
    hedefler = [(r[0], r[1]) for r in conn.execute(
        "SELECT hedef_tur, hedef_id FROM rapor_paylasim WHERE rapor_id = ?", (rapor_id,))]
    return len(P.hedef_kullanicilari(conn, hedefler))


def _paylasim_yaniti(conn, rapor_id: int) -> dict:
    rows = conn.execute("SELECT hedef_tur, hedef_id FROM rapor_paylasim WHERE rapor_id = ? ORDER BY id",
                        (rapor_id,)).fetchall()
    hedefler = [P.hedef_adi(conn, r[0], r[1]) for r in rows]
    return {"rapor_id": rapor_id, "hedefler": hedefler,
            "alici_sayisi": len(P.hedef_kullanicilari(conn, [(r[0], r[1]) for r in rows]))}


def _paylasabilir(user: dict) -> bool:
    """Paylaşım/zamanlama yapabilen oturum: Raporlar ekranı açık ve yazabilen (önizleme yazamaz → paylaşamaz)."""
    return user.get("onizleme_profil_id") is None and "raporlar" in _acik(user)


@router.get("/alicilar")
def alicilar(user: dict = Depends(get_current_user)):
    """Paylaşım/zamanlama alıcı seçimi: yalnız Denk kullanıcıları (etkin) ve profilleri — adres/e-posta yok. EK4 revize
    (KAPI 2026-10-04): yalnız paylaşabilen/zamanlayabilen oturuma; ad = görünen ad (yoksa kullanıcı adı) — dahili meslektaş
    listesi. "Tüm kullanıcılar" yalnız Yönetici'ye (başkası seçemez)."""
    if not _paylasabilir(user):
        raise HTTPException(403, "Paylaşım ve zamanlama bu oturumda kapalı")
    conn = get_db()
    try:
        if "rapor.paylas" not in _acik(user):
            # Tur 60-B2 (KAPI, DOGRULAMA-60B Ş2): paylaşamayan (yalnız kendine zamanlayan) başkalarının ad/profilini
            # okumaz — liste yalnız kendisi; profil ve "Tüm kullanıcılar" yok
            r = conn.execute("SELECT u.id, p.name FROM main.users u LEFT JOIN main.access_profiles p "
                             "ON p.id = u.profile_id WHERE u.id = ?", (user["id"],)).fetchone()
            return {"kullanicilar": [{"id": r[0], "ad": P.gorunen_ad(conn, r[0]), "profil": r[1], "ben": True}],
                    "profiller": [], "tum_kullanicilar": None, "yalniz_kendi": True}
        kul = [{"id": r[0], "ad": P.gorunen_ad(conn, r[0]), "profil": r[1], "ben": r[0] == user["id"]}
               for r in conn.execute(
            "SELECT u.id, p.name FROM main.users u LEFT JOIN main.access_profiles p ON p.id = u.profile_id "
            f"WHERE u.is_active = 1 ORDER BY {P.gorunen_ad_sql('u')} COLLATE NOCASE, u.id")]
        prof = [{"id": r[0], "ad": r[1], "kisi": r[2]} for r in conn.execute(
            "SELECT p.id, p.name, (SELECT COUNT(*) FROM main.users u WHERE u.profile_id = p.id AND u.is_active = 1) "
            "FROM main.access_profiles p ORDER BY p.name COLLATE NOCASE")]
        return {"kullanicilar": kul, "profiller": prof,
                "tum_kullanicilar": P.hedef_adi(conn, "profil", P.TUM_KULLANICILAR) if _yonetici_rolu(user) else None}
    finally:
        conn.close()


class PaylasimBody(BaseModel):
    hedefler: list
    # Mesaj 39 karar 8 "Yeniden dene": yalnız kutusuna düşmeyen alıcılar (kullanıcı kimliği). Paylaşımın güncel
    # alıcılarıyla kesişir; başkası yok sayılır. Paylaşımın kendisi `hedefler`le her zamanki gibi yazılır.
    yeniden: Optional[List[int]] = None


@router.get("/{rapor_id}/paylasim")
def paylasim(rapor_id: int, user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        _sahibi(conn, rapor_id, okuyan_uid(user))
        return _paylasim_yaniti(conn, rapor_id)
    finally:
        conn.close()


# Tur 60-B2 (DOGRULAMA-60B2 Ş1) → Tur 62-A (BORC B8): aynı rapora eşzamanlı iki PUT /paylasim, Ş4 10 dk sınırını aşmasın.
# Kilit artık VERİTABANINDA (çok süreçte de doğru, süreç belleği yok): (1) önceki hedeflerin okunması → hedeflerin yazılması
# tek BEGIN IMMEDIATE işlemi (yazma kilidi okumadan önce alınır; araya başka istek giremez — "yeni eklenen" taze listeden);
# (2) teslim, alıcı başına "son 10 dk'da paylaşım kaydı YOKSA yaz" tek deyimi (rapor_paylasim.paylasim_teslim → _kutuya_yaz).
def _paylasim_hedefleri(conn, rapor_id: int) -> list:
    return [(r[0], r[1]) for r in conn.execute(
        "SELECT hedef_tur, hedef_id FROM rapor_paylasim WHERE rapor_id = ? ORDER BY id", (rapor_id,))]


@router.put("/{rapor_id}/paylasim")
def paylasim_degistir(rapor_id: int, body: PaylasimBody, request: Request, user: dict = Depends(get_current_user)):
    """Paylaşımın TAMAMI yenisiyle değişir (kişi + profil; "Tüm kullanıcılar" = profil 0). YALNIZ SAHİBİ. Denetim kaydı
    fail-closed (yazılamazsa paylaşım değişmez)."""
    conn = get_db()
    try:
        _sahibi(conn, rapor_id, user["id"])
        onceki = _paylasim_hedefleri(conn, rapor_id)
        hedefler = P.hedefleri_dogrula(conn, body.hedefler, _yonetici_rolu(user)
                                       or ("profil", P.TUM_KULLANICILAR) in onceki)   # mevcut olan korunabilir
        with yonetim_denetimi(request, "rapor_paylasim", user=user, target=str(rapor_id),
                              detail={"onceki": [list(x) for x in onceki], "yeni": [list(x) for x in hedefler]}) as k:
            # denetimin "başlıyor" kaydı ayrı bağlantıyla YAZILDIKTAN sonra kilit alınır (kilit içinde başka bağlantı
            # beklemez); blok bitmeden commit ya da rollback — denetimin "bitti" yazımı kilide takılmaz
            conn.execute("BEGIN IMMEDIATE")
            try:
                taze = _paylasim_hedefleri(conn, rapor_id)
                if taze != onceki:          # bu arada başka istek değiştirdi: doğrulama ve fark TAZE listeden
                    onceki = taze
                    hedefler = P.hedefleri_dogrula(conn, body.hedefler, _yonetici_rolu(user)
                                                   or ("profil", P.TUM_KULLANICILAR) in onceki)
                    k.detail.update(onceki=[list(x) for x in onceki], yeni=[list(x) for x in hedefler])
                conn.execute("DELETE FROM main.rapor_paylasim WHERE rapor_id = ?", (rapor_id,))
                conn.executemany("INSERT INTO main.rapor_paylasim(rapor_id, hedef_tur, hedef_id) VALUES (?,?,?)",
                                 [(rapor_id, t, i) for t, i in hedefler])
                conn.execute("UPDATE main.saved_reports SET shared = ? WHERE id = ?",
                             (1 if ("profil", P.TUM_KULLANICILAR) in hedefler else 0, rapor_id))
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
        # Tur 49-P: paylaşım yalnız kütüphane görünürlüğüydü — alıcıya hiçbir şey "düşmüyordu". YENİ eklenen alıcının
        # Gelen raporlar kutusuna (kendi yetkisiyle) bildirim + özet düşer; sonuç sayıyla döner (sessiz başarı yok).
        eski_uids = set(P.hedef_kullanicilari(conn, onceki))
        guncel = P.hedef_kullanicilari(conn, hedefler)
        # Tur 60-B (DOGRULAMA-50 Ş4): "Yeniden dene" yalnız kutusuna düşmeyene. Tur 60-B2 (DOGRULAMA-60B 2): sınır alıcı
        # LİSTESİNDEN değil TESLİM GEÇMİŞİNDEN — son P.YENIDEN_ARALIK_DK dakikada bu raporun paylaşım kaydı kutusuna düşmüş
        # alıcı hem "yeniden"de hem YENİ eklenende atlanır (kaldır → yeniden ekle ile kutu taşkını olmasın); sayıyla döner
        tekrar = set(body.yeniden or [])
        # Tur 89-G (karar: "kendime rapor gönderemiyorum"): paylaşan kendini alıcı seçtiyse kendi kutusuna da düşer
        # (gelen görüntüsünü görür). Yalnız KİŞİ olarak açıkça seçilince: profil/"Tüm kullanıcılar" yoluyla paylaşana
        # kayıt yazılmaz (eski davranış). PUT zaten "Paylaşabilir" izni ister.
        ben = ("kullanici", user["id"])
        adaylar = [u for u in guncel if u != user["id"] and (u not in eski_uids or u in tekrar)]
        if ben in hedefler and (ben not in onceki or user["id"] in tekrar):
            adaylar.append(user["id"])
        yakin = P.yakinda_teslim_alanlar(conn, rapor_id, adaylar)
        yeni_uids = [u for u in adaylar if u not in yakin]
        teslim = P.paylasim_teslim(conn, rapor_id, yeni_uids, user["id"], istek_no=uuid.uuid4().hex[:8])
        teslim["yeniden_atlanan"] = len(yakin) + teslim.pop("yakinda_atlanan", 0)   # 62-A: yazma anında yakalanan da
        return {**_paylasim_yaniti(conn, rapor_id), "teslim": teslim}
    finally:
        conn.close()


def _kaynak(conn, rapor_id: Optional[int], hazir_id: Optional[str], uid: int) -> dict:
    if (rapor_id is None) == (hazir_id is None):
        raise HTTPException(400, "rapor_id ya da hazir_id (yalnız biri) gerekli")
    if hazir_id is not None:
        if hazir_id not in H.RAPOR:
            raise HTTPException(404, "Rapor bulunamadı")
        return {"hazir_id": hazir_id}
    _gorunur(conn, rapor_id, uid)
    return {"rapor_id": rapor_id}


def _firma_kodu(conn, company_id: Optional[int]) -> Optional[str]:
    if not company_id:
        return None
    r = conn.execute("SELECT code FROM companies WHERE id = ?", (int(company_id),)).fetchone()
    if r is None:
        raise HTTPException(404, "Firma bulunamadı")
    return r[0]


@router.get("/alici-gorunumu")
def alici_gorunumu(request: Request, hedef_tur: str = Query(..., pattern="^(kullanici|profil)$"),
                   hedef_id: int = Query(..., ge=0, le=2 ** 62), rapor_id: Optional[int] = Query(None, ge=1),
                   hazir_id: Optional[str] = Query(None, max_length=80), year: Optional[int] = None,
                   company_id: Optional[int] = None, tam: bool = False, user: dict = Depends(get_current_user)):
    """Alıcı satırı ("sizinle aynı" / "yalnız 120: …") ve "Onun gözüyle" (tam=1: raporun tamamı). Hesap HEDEF ∩ BAKAN
    yetkisiyle: hedef daha genişse fazlası gösterilmez (bakanın göremediği sayı üretilmez). "Tüm kullanıcılar" hedefinin
    tek bir yetkisi yoktur → sayı yok, "herkes kendi yetkisiyle"."""
    # Tur 60-B (DOGRULAMA-50 Ş2): alıcı satırı ve "onun gözüyle" yalnız paylaşan/zamanlayan oturuma (Paylaş ve Zamanla
    # pencereleri çağırır). Önceden yalnız Raporlar ekranı istenirdi: hedef_id taranarak kişi adı + profil + kapsam okunurdu.
    if not _paylasabilir(user):
        raise HTTPException(403, "Paylaşım ve zamanlama bu oturumda kapalı")
    if "rapor.paylas" not in _acik(user) and not (hedef_tur == "kullanici" and hedef_id == user["id"]):
        # Tur 60-B2 (KAPI): paylaşamayan yalnız KENDİ satırını görür (tek alıcısı kendisi); başkasının ad/kapsamı okunmaz
        from app import yetki_profili as YP
        raise EkranKapali(["rapor.paylas"], YP.IZIN_NEDENI["rapor.paylas"])
    f = request.query_params.getlist("f")
    conn = get_db()
    try:
        kaynak = _kaynak(conn, rapor_id, hazir_id, user["id"])
        hedef = P.hedef_adi(conn, hedef_tur, hedef_id)
        firma_kodu = _firma_kodu(conn, company_id)
        h_etkin = P.hedef_etkin(conn, hedef_tur, hedef_id)
    finally:
        conn.close()
    bakan = etkin_yetki(user)
    if h_etkin is None:
        return {"hedef": hedef, "ayni": None, "kapsam": "herkes kendi yetkisiyle görür", "bos": None, "sayilar": [],
                "rapor": None, "ozet": None, "rapor_turu": None}
    kes = P.kesisim(bakan, h_etkin)
    conn = get_db()
    try:
        kapsam = P.kapsam_metni(conn, kes, bakan)            # B1: hedefin kural DEĞERİ yazılmaz, sayılır
        # B2: kaynak uçlar BAKANIN kimliğiyle (denetim kaydı bakana, hedef ayrıntıda), yetkileri KESİŞİMDEN (kişi dahil)
        kul = P.kullanici_sozlugu(conn, user["id"], kes, gozuyle={"hedef_tur": hedef_tur, "hedef_id": hedef_id})
    finally:
        conn.close()
    if tam:
        denetim(request, "rapor_onun_gozuyle", user=user, target=str(rapor_id or hazir_id),
                detail={"hedef_tur": hedef_tur, "hedef_id": hedef_id})
    try:
        s = P.hesapla(kaynak, kes, kul, year, firma_kodu, f, request=request,
                      yil_ez=rapor_id is None or year is not None,
                      sahip_uid=hedef_id if hedef_tur == "kullanici" else None)
    except P.BosYetki:
        return {"hedef": hedef, "ayni": False, "kapsam": kapsam, "bos": "Bu alıcının yetkisiyle rapor boş — görmez",
                "sayilar": [], "rapor": None, "ozet": None, "rapor_turu": None}
    # Z5: tablo göreli tarihi veri tarihine göre (hazır rapor ucuyla aynı hesap). Kapsam TABLONUNKİ: P.hesapla raporu
    # kesişimle (hedef ∩ bakan, gecici_kapsam) üretir → veri tarihi de kesişimden (bakanın geniş verisinden değil).
    from app.database import gecici_kapsam
    # Tur 77: tesis da kesişimden (hedef ∩ bakan), veri tarihi bakanın görmediği tesisten türemez
    with gecici_kapsam(kes.firmalar, kes.kurallar, siparis_kendi=P._kendi_kapsami(kes),      # Tur 53-P6
                       tesis=P._tesis_kapsami(kes)):
        conn = get_db()
        try:
            ref = M.ref_date_firma(conn, company_id)
        finally:
            conn.close()
    ayni = P.ayni_kapsam(kes, bakan)
    oz = P.ozet(s)
    # Mesaj 39 karar 7: gönderim öncesi yetki önizlemesi — alıcının satır sayısı (KESİŞİMDEN: bakanın göremediği satır
    # sayılmaz) ve bakanın kendi satır sayısı ("214 / 1.723"). Yalnız SAYI; alıcının satırı/değeri dönmez.
    benim = oz["satir_sayisi"] if ayni else (None if tam else _benim_satir(kaynak, bakan, user, year, firma_kodu, f,
                                                                           rapor_id))
    return {"hedef": hedef, "ayni": ayni, "kapsam": kapsam, "bos": None,
            "sayilar": oz["sayilar"][:2], "rapor": s["out"] if (tam and s["tur"] == "hazir") else None,
            "ozet": P.ozet(s, satir=P.GORUNTU_SATIR) if tam else None, "rapor_turu": s["tur"], "reference_date": ref,
            "satir": oz["satir_sayisi"], "benim_satir": benim}


def _benim_satir(kaynak, bakan, user, year, firma_kodu, f, rapor_id) -> Optional[int]:
    """Bakanın KENDİ yetkisiyle satır sayısı (alıcı önizlemesindeki "/ N"). Kaynak uç kaydı bakana düşmez (önizleme
    hesabı; bakan raporu zaten görüyor)."""
    conn = get_db()
    try:
        kul = P.kullanici_sozlugu(conn, user["id"], bakan, zamanlama={"eylemler": []})
    finally:
        conn.close()
    try:
        s = P.hesapla(kaynak, bakan, kul, year, firma_kodu, f, yil_ez=rapor_id is None or year is not None)
    except P.BosYetki:
        return None
    return P.ozet(s)["satir_sayisi"]


class ZamanlamaBody(BaseModel):
    rapor_id: Optional[int] = None
    hazir_id: Optional[str] = None
    siklik: Optional[str] = None
    gun: Optional[int] = None
    saat: Optional[str] = None
    kayan_donem: Optional[str] = None
    kapsam: Optional[dict] = None
    # Tur 78: yalnız PUT — dönem düzenlemesi {"bas","bit"} ya da null (kayan): saklı kapsamın geri kalanına dokunmaz
    aralik: Optional[dict] = None
    bicim: Optional[str] = None
    alicilar: Optional[list] = None
    veri_yoksa: Optional[str] = None
    aktif: Optional[bool] = None
    # Tur 49-P "Şimdi gönder": kurarken ya da sonradan (PUT yalnız bu alanla) zamanlamayı ŞU AN bir kez çalıştırır —
    # ilk gönderim haftayı/ayı beklemesin. Takvim (son_calisma) değişmez; 60 sn içinde ikinci basış ikinci kayıt yazmaz.
    simdi_gonder: Optional[bool] = None


# Tur 60-B2 (DOGRULAMA-60B 3): "Şimdi gönder" çift basış koruması dakika kovası DEĞİL zaman penceresi — son tetiklemeden
# itibaren SIMDI_PENCERE_SN saniye içindeki basış AYNI vadeyle koşar (alıcı başına "zaten alındı"); 08:00:59 + 08:01:00
# iki teslim üretmez. Saat `_simdi` ile enjekte.
# Tur 62-A (BORC B8): pencere süreç belleğinde DEĞİL veritabanında — tetikleme anı + vadesi mevcut denetim tablosuna
# (audit_log, yeni tablo/sütun yok) SIMDI_EYLEMI kaydı olarak yazılır; oku → karar → yaz tek BEGIN IMMEDIATE işlemi (çok
# süreç/yeniden başlatma pencereyi paylaşır). Aynı vadeyle eşzamanlı iki koşu alıcı başına tek kayıt yazar (_kutuya_yaz).
# Tur 62-A EK: (1) pencere kaydı yalnız zamanlamanın SON "rapor_zamanlama_ekle" denetim kaydından sonrakidir — silinen
# zamanlamanın kimliği yeniden kullanılınca eski pencere yenisine geçmez. (2) Kayıt hesaptan ÖNCE "suruyor" alınır;
# pencere içindeki ikinci basış hesaba başlamadan döner. Koşu biterse "tamam"; koşu hata verirse (ya da bir alıcı
# üretilemediyse) "hata" — sonraki basış aynı vadeyle devralır (kullanıcı 60 sn kilitli kalmaz, alan ikinci kez almaz).
# Tur 62-A4 (DOGRULAMA-62A): (B1) saat yazma kilidi ALINDIKTAN sonra okunur — kilidi bekleyen basış, önce giren basışın
# kaydından daha eski bir an yazamaz (yoksa pencereyi dışarıda sayıp ikinci vade açardı). (Ş4) "suruyor" kayıt pencere
# dolsa da SIMDI_SURUYOR_TAVAN_SN dolana kadar yeni vade açtırmaz (60 sn'yi aşan koşuya paralel ikinci teslim yok);
# tavandan sonra koşu ölü sayılır. (Ş2) "tamam" kaydı ilk koşunun sayılarını taşır; pencere içi yanıt bilinmeyeni 0
# yazmaz. (Ş3) pencere, zamanlamanın son ekle YA DA sil kaydından sonrakidir; ekle kaydının hedefi ekleme işlemiyle aynı
# anda yazılır (yonetim_denetimi bitişi düşse de).
SIMDI_PENCERE_SN = 60
SIMDI_SURUYOR_TAVAN_SN = 600
SIMDI_EYLEMI = "rapor_simdi_gonder"
SIMDI_SURUYOR = "aynı gönderim az önce başlatıldı ve sürüyor — sonucu Zamanlananlar › Gönderim geçmişinde"
SIMDI_YAPILDI = "aynı gönderim az önce yapıldı — sayıları Zamanlananlar › Gönderim geçmişinde"
# Pencere kaydında saklanan ilk koşu sayaçları (Ş2)
SIMDI_SAYACLAR = ("alici", "bos_yetki", "veri_yok", "gonderilmeyen_veri_yok", "hata", "paylasim_izni_yok")
# Tur 62-A9 (DOGRULAMA-62A2): atlanan koşu (kurucu devre dışı / "Zamanlayabilir" izni kapalı) ayrı sonuçtur — kayıt
# "atlandi" + neden, ok=0 (denetimde başarılı görünmez); pencere içi ikinci basış aynı nedeni döner. Süren kaydın sahibi
# (`surec`: kimlik, pid, makine, başlangıç, kalp) — süreç yoksa ya da kalp atışı bayatsa kayıt devralınır (şema yok).
SIMDI_ATLANDI = "atlandi"
SIMDI_ATLANDI_METNI = "zamanlama çalışmadı"
SIMDI_KALP_SN = 10.0
SIMDI_BEKLEME_SN = 2.0      # Tur 84: istek koşuyu bu kadar bekler; bitmezse "suruyor" döner, koşu arkada sürer
SIMDI_KALP_BAYAT_SN = 45
_MAKINE = socket.gethostname()


def _simdi() -> datetime:
    return datetime.now()


def _tarih_oku(x) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(x) if isinstance(x, str) else None
    except ValueError:
        return None


def _surec_canli(pid) -> bool:
    """Bu makinede `pid` kimlikli süreç yaşıyor mu. Belirsizlikte True: devralma yalnız KANITLA (süreç yok) yapılır."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0 or pid == os.getpid():
        return True
    try:
        if os.name == "nt":                 # Windows'ta os.kill(pid, 0) süreci ÖLDÜRÜR — yalnız tutamaçla sorulur
            import ctypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.OpenProcess.restype = ctypes.c_void_p
            h = k32.OpenProcess(0x1000, False, pid)            # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return ctypes.get_last_error() == 5             # ERROR_ACCESS_DENIED: var ama sorulamıyor
            try:
                kod = ctypes.c_ulong()
                if not k32.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(kod)):
                    return True
                return kod.value == 259                         # STILL_ACTIVE
            finally:
                k32.CloseHandle(ctypes.c_void_p(h))
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except Exception:
        return True
    return True


def _sahip_olu(d: dict, simdi: datetime) -> bool:
    """Tur 62-A9 (DOGRULAMA-62A2 Ş-d): "suruyor" kaydın sahibi öldü mü. Kanıt: kalp atışı SIMDI_KALP_BAYAT_SN'den eski
    YA DA kayıt bu makinede açıldı ve süreci yok. Sahip bilgisi olmayan (eski) kayıtta bilinmez → False
    (SIMDI_SURUYOR_TAVAN_SN kuralı sürer)."""
    s = d.get("surec")
    if not isinstance(s, dict):
        return False
    kalp = _tarih_oku(s.get("kalp"))
    if kalp is not None and simdi - kalp > timedelta(seconds=SIMDI_KALP_BAYAT_SN):
        return True
    return s.get("makine") == _MAKINE and not _surec_canli(s.get("pid"))


def _surec_bilgisi(simdi: datetime) -> dict:
    return {"kimlik": uuid.uuid4().hex, "pid": os.getpid(), "makine": _MAKINE, "baslangic": simdi.isoformat(),
            "kalp": simdi.isoformat()}


def _simdi_son_kayit(conn, zid: int):
    """Bu zamanlamanın son "Şimdi gönder" pencere kaydı (zamanlama silinip kimlik yeniden kullanıldıysa eskisi sayılmaz)."""
    ekle = conn.execute("SELECT MAX(id) FROM main.audit_log WHERE action IN ('rapor_zamanlama_ekle', "
                        "'rapor_zamanlama_sil') AND target = ?", (str(zid),)).fetchone()[0] or 0
    return conn.execute("SELECT id, detail FROM main.audit_log WHERE action = ? AND "
                        "json_extract(detail, '$.zamanlama_id') = ? AND id > ? ORDER BY id DESC LIMIT 1",
                        (SIMDI_EYLEMI, zid, ekle)).fetchone()


def _gonderim_durumu(conn, zid: int) -> Tuple[bool, Optional[dict]]:
    """Tur 84: liste satırı için tek kayıt okumasıyla (koşu sürüyor mu, son "Şimdi gönder" özeti). Sahibi ölmüş ya da
    tavanı aşmış kayıt sürüyor sayılmaz (`_simdi_al` kararı); hâlâ "suruyor" yazıyorsa özeti "yarim" olur (koşu yarıda
    kaldı). Özet: {"durum": tamam|hata|atlandi|suruyor|yarim, "zaman": başlatma anı (son_calisma biçimi)}; kayıt yok → None."""
    son = _simdi_son_kayit(conn, zid)
    if son is None:
        return False, None
    try:
        d = json.loads(son["detail"])
    except (TypeError, ValueError):
        return False, None
    if not isinstance(d, dict):
        return False, None
    an, simdi = _tarih_oku(d.get("an")), _simdi()
    durum = d.get("durum") or "tamam"                  # `_simdi_al` ile aynı: durumsuz eski kayıt "tamam"
    suruyor = (durum == "suruyor" and an is not None
               and timedelta(0) <= simdi - an < timedelta(seconds=SIMDI_SURUYOR_TAVAN_SN) and not _sahip_olu(d, simdi))
    if an is None:
        return suruyor, None
    return suruyor, {"durum": "yarim" if durum == "suruyor" and not suruyor else durum,
                     "zaman": an.strftime(P.ZAMAN_BICIMI)}


def _simdi_al(conn, zid: int, user: Optional[dict]) -> Tuple[datetime, Optional[int], Optional[str], Optional[dict], dict]:
    """Pencere kararı veritabanı yazma kilidi altında → (vade, alınan kaydın id'si, pencere durumu, ilk koşu sayaçları,
    ek). Kayıt alındıysa (yeni tetikleme ya da "hata"daki / sahibi ölmüş kaydı devralma) koşu bu basışındır,
    ek = {"kimlik": koşu kimliği}; alınmadıysa ("suruyor"/"tamam"/"atlandi") hesap yapılmaz, ek = {"neden": atlama
    nedeni} (yalnız "atlandi")."""
    from app.services.analytics.icgoru import veri_disi_yazim      # denetim yazımı iş verisi değil (T17G)
    with veri_disi_yazim(conn):
        conn.execute("BEGIN IMMEDIATE")
        try:
            simdi = _simdi()                            # B1: saat KİLİT İÇİNDE (kilit sırası = an sırası)
            son = _simdi_son_kayit(conn, zid)
            try:
                d = json.loads(son["detail"]) if son is not None else {}
            except (TypeError, ValueError):
                d = {}
            d = d if isinstance(d, dict) else {}
            an, son_vade = _tarih_oku(d.get("an")), _tarih_oku(d.get("vade"))
            gecen = simdi - an if an is not None and son_vade is not None else None
            durum = d.get("durum") or "tamam"
            sayac = d.get("sonuc") if isinstance(d.get("sonuc"), dict) else None
            pencere_ici = gecen is not None and timedelta(0) <= gecen < timedelta(seconds=SIMDI_PENCERE_SN)
            olu = gecen is not None and durum == "suruyor" and _sahip_olu(d, simdi)
            if olu:
                durum = "hata"                          # Tur 62-A9: sahibi ölmüş koşu = yarım kalan koşu
            surec = _surec_bilgisi(simdi)
            if pencere_ici and durum == "hata":
                # yarım kalan koşu: aynı vadeyle devral (pencere uzamaz); sahip bu süreç olur
                conn.execute("UPDATE main.audit_log SET ok = 0, detail = json_set(detail, '$.durum', 'suruyor', "
                             "'$.surec', json(?)) WHERE id = ?", (json.dumps(surec), son["id"]))
                out = (son_vade, son["id"], None, None, {"kimlik": surec["kimlik"]})
            elif pencere_ici:
                neden = d.get("neden") if durum == SIMDI_ATLANDI and isinstance(d.get("neden"), str) else None
                out = (son_vade, None, durum, sayac, {"neden": neden} if durum == SIMDI_ATLANDI else {})
            elif gecen is not None and durum == "suruyor" and \
                    timedelta(0) <= gecen < timedelta(seconds=SIMDI_SURUYOR_TAVAN_SN):
                out = (son_vade, None, "suruyor", None, {})  # Ş4: koşu 60 sn'yi aştı ama sürüyor — ikinci vade yok
            else:
                if olu:                                 # pencere dışı ölü koşu "hata" ile kapanır ("tamamlanmadı" kalmaz)
                    conn.execute("UPDATE main.audit_log SET ok = 0, detail = json_set(detail, '$.durum', 'hata', "
                                 "'$.sahip_oldu', json('true')) WHERE id = ?", (son["id"],))
                vade = simdi.replace(second=0, microsecond=0)
                cur = conn.execute("INSERT INTO main.audit_log(user_id, username, action, target, detail, ok) "
                                   "VALUES (?,?,?,?,?,0)",
                                   ((user or {}).get("id"), (user or {}).get("username"), SIMDI_EYLEMI, str(zid),
                                    json.dumps({"zamanlama_id": zid, "an": simdi.isoformat(), "vade": vade.isoformat(),
                                                "durum": "suruyor", "surec": surec})))
                out = (vade, cur.lastrowid, None, None, {"kimlik": surec["kimlik"]})
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
    return out


def _simdi_bitir(conn, kid: int, durum: str, sonuc: Optional[dict] = None, kimlik: Optional[str] = None,
                 neden: Optional[str] = None) -> None:
    """Pencere kaydını kapatır. Yalnız "tamam" başarılıdır (ok=1); "atlandi" (kurucu devre dışı / izni kapalı) ok=0 ve
    nedeni kayıtta. `kimlik` verilirse kayıt yalnız hâlâ bu koşunundaysa yazılır (sahibi ölü sanılıp devralındıysa
    yenisinin kaydı ezilmez)."""
    from app.services.analytics.icgoru import veri_disi_yazim
    sayac = {k: v for k, v in (sonuc or {}).items()
             if k in SIMDI_SAYACLAR and isinstance(v, int) and not isinstance(v, bool)}
    try:
        if conn.in_transaction:
            conn.rollback()
        with veri_disi_yazim(conn):
            ek, ek_p = (", '$.neden', ?", (neden,)) if neden is not None else ("", ())
            cur = conn.execute(
                f"UPDATE main.audit_log SET ok = ?, detail = json_set(detail, '$.durum', ?, '$.sonuc', json(?){ek}) "
                "WHERE id = ? AND (? IS NULL OR json_extract(detail, '$.surec.kimlik') = ?)",
                (1 if durum == "tamam" else 0, durum, json.dumps(sayac), *ek_p, kid, kimlik, kimlik))
            conn.commit()
        if cur.rowcount == 0:
            _log.warning("Şimdi gönder pencere kaydı başka koşuya geçmiş, kapatılmadı: #%s", kid)
    except Exception:                                  # yazılamazsa sahibi ölünce / kalp atışı bayatlayınca devralınır
        _log.exception("Şimdi gönder pencere kaydı kapatılamadı: #%s", kid)


class _Kalp:
    """Tur 62-A9: koşu sürerken pencere kaydına SIMDI_KALP_SN'de bir kalp atışı (`$.surec.kalp`) yazan iş parçacığı.
    Kendi bağlantısıyla, kısa işlemle; yalnız kayıt hâlâ "suruyor" ve bu koşununsa. Yazamazsa koşu düşmez."""

    def __init__(self, kid: int, kimlik: Optional[str]):
        import threading
        self._dur = threading.Event()
        self._kid, self._kimlik = kid, kimlik
        self._is = threading.Thread(target=self._at, name=f"simdi-kalp-{kid}", daemon=True)
        self._is.start()

    def _at(self) -> None:
        from app.services.analytics.icgoru import veri_disi_yazim
        while not self._dur.wait(SIMDI_KALP_SN):
            c = None
            try:
                c = get_db()
                with veri_disi_yazim(c):
                    c.execute("UPDATE main.audit_log SET detail = json_set(detail, '$.surec.kalp', ?) WHERE id = ? "
                              "AND json_extract(detail, '$.durum') = 'suruyor' "
                              "AND json_extract(detail, '$.surec.kimlik') = ?",
                              (_simdi().isoformat(), self._kid, self._kimlik))
                    c.commit()
            except Exception:
                _log.warning("Şimdi gönder kalp atışı yazılamadı: #%s", self._kid, exc_info=True)
            finally:
                if c is not None:
                    c.close()

    def durdur(self) -> None:
        self._dur.set()
        self._is.join(5)


def _pencere_sonucu(conn, zid: int, vade: datetime, durum: str, sayac: Optional[dict],
                    neden: Optional[str] = None) -> dict:
    """Pencere içindeki basış: hesap yok, yazım yok. zaten_alindi gelen kutularından (bu vadeyi alan kişi sayısı); öteki
    sayılar ilk koşunun pencere kaydından. Bilinmiyorsa (koşu sürüyor / sayaç yok) None — 0 yazılmaz (Pano yalan
    söylemez: "Yeni alıcı yok" denmesin). İlk koşu atlandıysa aynı neden döner (Tur 62-A9, DOGRULAMA-62A2 B-1)."""
    v = vade.strftime(P.ZAMAN_BICIMI)
    zaten = conn.execute("SELECT COUNT(DISTINCT kullanici_id) FROM gelen_raporlar WHERE zamanlama_id = ? AND "
                         "json_extract(kapsam, '$.vade') = ?", (zid, v)).fetchone()[0]
    bilinen = durum != "suruyor" and sayac is not None
    out = {"vade": v, "gonderilen": 0, "zaten_alindi": zaten, "pencere": durum,
           **{k: (sayac.get(k, 0) if bilinen else None) for k in SIMDI_SAYACLAR if k != "paylasim_izni_yok"}}
    if bilinen and sayac.get("paylasim_izni_yok"):
        out["paylasim_izni_yok"] = sayac["paylasim_izni_yok"]
    if durum == SIMDI_ATLANDI:
        out["atlandi"] = neden or SIMDI_ATLANDI_METNI
    elif not bilinen:
        out["atlandi"] = SIMDI_SURUYOR if durum == "suruyor" else SIMDI_YAPILDI
    return out


def _simdi_kos(zid: int, vade: datetime, kid: int, kimlik: Optional[str], kap: dict) -> None:
    """Tur 84: "Şimdi gönder" koşusu kendi iş parçacığında, kendi bağlantısıyla (zamanlayıcı döngüsünün deseni). Yeni iş
    parçacığı isteğin ContextVar'larını DEVRALMAZ (`copy_context` yok): `get_db` kapsamsız açılır, her alıcının kapsamını
    `calistir_zamanlama` → `gecici_kapsam` alıcıdan kurar. Sonuç/istisna `kap`ta; istisna kayda "hata" yazılır ve loglanır."""
    conn = None
    kalp = _Kalp(kid, kimlik)
    try:
        try:
            conn = get_db()
            z = conn.execute("SELECT * FROM rapor_zamanlama WHERE id = ?", (zid,)).fetchone()
            sonuc = P.calistir_zamanlama(conn, z, vade)
        except BaseException as exc:
            _log.exception("Şimdi gönder koşusu düştü: zamanlama %s, kayıt #%s", zid, kid)
            kap["hata"] = exc
            if conn is None:
                conn = get_db()
            _simdi_bitir(conn, kid, "hata", kimlik=kimlik)
            return
        finally:
            kalp.durdur()
        if isinstance(sonuc.get("atlandi"), str):      # Tur 62-A9: atlanan koşu başarılı DEĞİL, nedeni kayıtta
            _simdi_bitir(conn, kid, SIMDI_ATLANDI, sonuc, kimlik, neden=sonuc["atlandi"])
        else:
            _simdi_bitir(conn, kid, "hata" if sonuc.get("hata") else "tamam", sonuc, kimlik)
        kap["sonuc"] = sonuc
    except Exception:                                  # kayıt yazılamazsa kalp atışı bayatlayınca devralınır
        _log.exception("Şimdi gönder koşusu kapatılamadı: zamanlama %s, kayıt #%s", zid, kid)
    finally:
        if conn is not None:
            conn.close()


def _simdi_gonder(conn, zid: int, user: Optional[dict] = None) -> dict:
    """Zamanlanmış koşuyla AYNI kurallar (her alıcı kendi yetkisiyle, boş yetkide gitmez, kurana bilgi). Tur 84: pencere
    istek içinde alınır, koşu arkada; SIMDI_BEKLEME_SN içinde biterse tam sonuç, bitmezse {"durum": "suruyor", "alici": n}."""
    vade, kid, durum, sayac, ek = _simdi_al(conn, zid, user)
    if kid is None:
        return _pencere_sonucu(conn, zid, vade, durum, sayac, ek.get("neden"))
    kap: dict = {}
    is_parcacigi = threading.Thread(target=_simdi_kos, args=(zid, vade, kid, ek.get("kimlik"), kap),
                                    name=f"simdi-gonder-{kid}", daemon=True)
    is_parcacigi.start()
    is_parcacigi.join(SIMDI_BEKLEME_SN)
    if is_parcacigi.is_alive():
        from app import yetki_profili as YP
        z = conn.execute("SELECT * FROM rapor_zamanlama WHERE id = ?", (zid,)).fetchone()
        uids = P.zamanlama_alicilari(conn, z, YP.kullanici_etkin(conn, z["sahip"]).acik)[0] if z is not None else []
        return {"durum": "suruyor", "alici": len(uids)}
    if "sonuc" not in kap:
        raise kap.get("hata") or RuntimeError("Şimdi gönder koşusu sonuç üretmedi")
    return kap["sonuc"]


def _zamanlama_satiri(conn, z, simdi=None) -> dict:
    from datetime import datetime
    simdi = simdi or datetime.now()
    kapsam = json.loads(z["kapsam"] or "{}")
    hedefler = [(a.get("tur"), a.get("id")) for a in json.loads(z["alicilar"] or "[]") if isinstance(a, dict)]
    hedefler = [(t, i) for t, i in hedefler if t in P.HEDEF_TURLERI and isinstance(i, int)]
    if z["hazir_id"]:
        ad = H.RAPOR[z["hazir_id"]].soru if z["hazir_id"] in H.RAPOR else z["hazir_id"]
    else:
        r = conn.execute("SELECT name FROM saved_reports WHERE id = ?", (z["rapor_id"],)).fetchone()
        ad = r[0] if r else "(silinmiş rapor)"
    sahip = conn.execute("SELECT id FROM users WHERE id = ?", (z["sahip"],)).fetchone()
    sonraki_ar = None
    if z["aktif"]:      # Tur 78: bir sonraki gönderimin gerçek aralığı (kayan: o vadenin; eski kayıt: saklı sabit aralık)
        sonraki_ar = (P.kayan_aralik(z["kayan_donem"], P.sonraki_vade(z["siklik"], z["gun"], z["saat"], simdi))
                      or ((kapsam["bas"], kapsam["bit"]) if kapsam.get("bas") and kapsam.get("bit") else None))
    gonderim_suruyor, simdi_son = _gonderim_durumu(conn, z["id"])
    return {"id": z["id"], "rapor_id": z["rapor_id"], "hazir_id": z["hazir_id"], "ad": ad, "siklik": z["siklik"],
            "aralikli": _aralik_alir(conn, {"hazir_id": z["hazir_id"], "rapor_id": z["rapor_id"]}),
            "sonraki_aralik": {"bas": sonraki_ar[0], "bit": sonraki_ar[1]} if sonraki_ar else None,
            "gun": z["gun"], "saat": z["saat"], "siklik_metni": P.siklik_metni(z["siklik"], z["gun"], z["saat"]),
            "gonderim_suruyor": gonderim_suruyor, "simdi_son": simdi_son,
            "kayan_donem": z["kayan_donem"], "donem_metni": P.KAYAN_DONEMLER.get(z["kayan_donem"]),
            "kapsam": kapsam, "bicim": z["bicim"], "veri_yoksa": z["veri_yoksa"], "aktif": bool(z["aktif"]),
            "alicilar": [P.hedef_adi(conn, t, i) for t, i in hedefler],
            "alici_sayisi": len(P.hedef_kullanicilari(conn, hedefler)),
            "sahip": P.gorunen_ad(conn, sahip[0]) if sahip else None, "son_calisma": z["son_calisma"],
            "son_sonuc": json.loads(z["son_sonuc"]) if z["son_sonuc"] else None,
            "sonraki": P.sonraki_vade(z["siklik"], z["gun"], z["saat"], simdi).strftime(P.ZAMAN_BICIMI)
            if z["aktif"] else None,
            # Mesaj 39 karar 9: sonraki 3 gönderim (duraklatılmışta yok) + gönderim geçmişi (hata ve "veri yok" dahil)
            "sonraki_uc": P.sonraki_vadeler(z["siklik"], z["gun"], z["saat"], simdi) if z["aktif"] else [],
            "gecmis": P.gonderim_gecmisi(conn, z["id"])}


def _zamanlama_yaz(conn, body: "ZamanlamaBody", eski, user: dict) -> dict:
    """Gövde (+ eski kayıt) → doğrulanmış alanlar. Kayıtlı rapor YALNIZ sahibince zamanlanır; hazır rapor her Raporlar
    kullanıcısınca. Kapsamdaki firma kuranın yetkisinde olmalı (403) ve KODLA saklanır."""
    from app.auth import FIRMA_YETKISIZ
    deger = dict(eski) if eski is not None else {}
    v = body.model_dump(exclude_unset=True)
    if eski is None:
        if (v.get("rapor_id") is None) == (v.get("hazir_id") is None):
            raise HTTPException(400, "rapor_id ya da hazir_id (yalnız biri) gerekli")
        if v.get("hazir_id") is not None:
            r = H.RAPOR.get(v["hazir_id"])
            if r is None:
                raise HTTPException(404, "Rapor bulunamadı")
            H.kapi(r, _acik(user))
            deger.update(hazir_id=v["hazir_id"], rapor_id=None)
        else:
            r0 = _sahibi(conn, v["rapor_id"], user["id"])
            if r0["base"] == HAZIR_TABAN:
                raise HTTPException(400, HAZIR_KAYIT_ZAMANLANMAZ)
            deger.update(rapor_id=v["rapor_id"], hazir_id=None)
    siklik = v.get("siklik", deger.get("siklik"))
    if siklik not in P.SIKLIKLAR:
        raise HTTPException(400, "Sıklık günlük, haftalık ya da aylık olmalı")
    deger["siklik"] = siklik
    deger["gun"] = P.gun_dogrula(siklik, v.get("gun", deger.get("gun")))
    deger["saat"] = P.saat_dogrula(v.get("saat", deger.get("saat") or "08:00"))
    kayan = v.get("kayan_donem", deger.get("kayan_donem") or "bu_yil")
    if kayan not in P.KAYAN_DONEMLER:
        raise HTTPException(400, "Dönem geçersiz")
    deger["kayan_donem"] = kayan
    if kayan in P.ARALIK_DONEMLERI:
        _ceyrek_uygun(conn, deger)
    bicim = v.get("bicim", deger.get("bicim") or "xlsx")
    if bicim not in P.BICIMLER:
        raise HTTPException(400, "Biçim Excel, PDF ya da ikisi olmalı")
    deger["bicim"] = bicim
    vy = v.get("veri_yoksa", deger.get("veri_yoksa") or "gonder")
    if vy not in P.VERI_YOKSA:
        raise HTTPException(400, "Veri yoksa seçeneği geçersiz")
    deger["veri_yoksa"] = vy
    if "aralik" in v:
        _donem_duzenle(conn, v, deger, eski, kayan)
    elif "kapsam" in v or eski is None:
        k = v.get("kapsam") or {}
        if not isinstance(k, dict):
            raise HTTPException(400, "Kapsam geçersiz")
        firma = k.get("firma")
        kod = None
        if firma not in (None, "", 0):
            if isinstance(firma, bool) or not isinstance(firma, int):
                raise HTTPException(400, "Firma geçersiz")
            izinli = etkin_yetki(user).firmalar
            if izinli is not None and firma not in izinli:
                raise HTTPException(403, FIRMA_YETKISIZ)
            kod = _firma_kodu(conn, firma)
        yil = k.get("yil")
        if yil is not None and (isinstance(yil, bool) or not isinstance(yil, int) or not 1900 <= yil <= 2200):
            raise HTTPException(400, "Yıl geçersiz")
        f = [x for x in (k.get("f") or []) if isinstance(x, str)][:20]
        if f:
            from app.filters import alan_suzgecleri_coz, f_ayristir
            f_ayristir(f)
            # Tur 77: gövdedeki tesis süzgeci `?f=` kapısından geçmez; firma kuralı (üstte 403) gibi kayıtta reddedilir
            tesis_f = [x for x in f if x.split(":", 1)[0].split("~", 1)[0] == "tesis"]
            if tesis_f:
                tesis_suzgeci_denetle(conn, alan_suzgecleri_coz(conn, tesis_f))
        kd = {"firma": kod, "yil": yil, "f": f}
        kd.update(_zamanlama_parametreleri(conn, k, deger, kayan))
        deger["kapsam"] = json.dumps(kd, ensure_ascii=False)
    elif kayan != "sabit" and json.loads(deger.get("kapsam") or "{}").get("bas"):
        raise HTTPException(400, "Tarih aralığı yalnız 'Raporun dönemi' ile zamanlanır")
    if "alicilar" in v or eski is None:
        onceki = json.loads((eski or {}).get("alicilar") or "[]")
        tum_vardi = any(isinstance(a, dict) and a.get("tur") == "profil" and a.get("id") == P.TUM_KULLANICILAR
                        for a in onceki)
        hedefler = P.hedefleri_dogrula(conn, v.get("alicilar") or [], _yonetici_rolu(user) or tum_vardi)
        if not hedefler:
            raise HTTPException(400, "En az bir alıcı seçin")
        # Tur 60-B (DOGRULAMA-50 Ş3): başkasının kutusuna rapor düşürmek = paylaşmak. "Paylaşabilir" izni yoksa
        # zamanlama yalnız kurana gider (koşuda da aynı kural: rapor_paylasim.calistir_zamanlama).
        if "rapor.paylas" not in _acik(user) and P.baskasina_gider(hedefler, user["id"]):
            raise EkranKapali(["rapor.paylas"], P.ZAMANLAMA_YALNIZ_KENDINE)
        deger["alicilar"] = json.dumps([{"tur": t, "id": i} for t, i in hedefler])
    deger["aktif"] = (1 if v["aktif"] else 0) if v.get("aktif") is not None else deger.get("aktif", 1)
    return deger


def _donem_duzenle(conn, v: dict, deger: dict, eski, kayan: str) -> None:
    """Tur 78: var olan zamanlamanın dönemi. Firma, süzgeç, alıcı, parametre aynen kalır (saklı kapsam KODLU firma taşır;
    kapsam gövdesi kimlik ister, bu yüzden ayrı alan). Kayan + aralık, sabit + aralıksız 400 (sessiz düşme yok)."""
    if eski is None or "kapsam" in v:
        raise HTTPException(400, "Aralık yalnız var olan zamanlamanın dönem düzenlemesinde verilir")
    a = v["aralik"] or {}
    kd = json.loads(deger.get("kapsam") or "{}")
    if a.get("bas") or a.get("bit"):
        kd.update(_zamanlama_parametreleri(conn, {"bas": a.get("bas"), "bit": a.get("bit")}, deger, kayan))
    elif kayan == "sabit" and (kd.get("bas") or (eski["kayan_donem"] != "sabit" and deger.get("hazir_id")
                                                 and _aralik_alir(conn, deger))):
        raise HTTPException(400, "Sabit aralık için başlangıç ve bitiş tarihi gerekli")
    else:
        kd.pop("bas", None)
        kd.pop("bit", None)
    deger["kapsam"] = json.dumps(kd, ensure_ascii=False)


def _aralik_alir(conn, deger: dict) -> bool:
    """Tarih aralığıyla çalışır mı: aralık alan hazır rapor ya da karşılaştırmasız rapor oluşturucu kaydı."""
    if deger.get("hazir_id"):
        r = H.RAPOR.get(deger["hazir_id"])
        return r is not None and r.aralikli()
    row = conn.execute("SELECT definition FROM saved_reports WHERE id = ?", (deger.get("rapor_id"),)).fetchone()
    try:
        d = json.loads(row[0]) if row else {}
    except (TypeError, ValueError):
        d = {}
    return not (isinstance(d, dict) and d.get("karsilastirma"))


def _ceyrek_uygun(conn, deger: dict) -> None:
    """Tur 42 K1 · Tur 78: kayan dönem bir TARİH ARALIĞIDIR — yalnız aralık alan hazır raporda ve karşılaştırmasız rapor
    oluşturucu kaydında (dönemini ezer). Aralık almayan rapor sessizce yıla düşmez: 400."""
    if _aralik_alir(conn, deger):
        return
    raise HTTPException(400, "Bu rapor tarih aralığı almıyor — kayan dönemle zamanlanamaz" if deger.get("hazir_id")
                        else "Karşılaştırmalı rapor kayan dönemle zamanlanamaz — iki dönem sabit kalır")


def _zamanlama_parametreleri(conn, k: dict, deger: dict, kayan: str) -> dict:
    """Tur 41 P: hazır raporun dönem aralığı (bas/bit) ve dönem özeti parametreleri (n, hizmet) zamanlamada saklanır.
    Aralık yalnız hazır raporda ve "Raporun dönemi" (sabit) ile — kayan dönemle çelişen aralık sessizce düşmez, 400.
    Verilmeyen anahtar saklanmaz (eski kayıt biçimi aynen)."""
    out: dict = {}
    if k.get("bas") not in (None, "") or k.get("bit") not in (None, ""):
        if not deger.get("hazir_id"):
            raise HTTPException(400, "Tarih aralığı yalnız hazır raporun zamanlamasında saklanır")
        if kayan != "sabit":
            raise HTTPException(400, "Tarih aralığı yalnız 'Raporun dönemi' ile zamanlanır")
        if not all(isinstance(k.get(a), str) for a in ("bas", "bit")):
            raise HTTPException(400, "Tarih aralığı: bas ve bit birlikte verilmeli")
        out["bas"], out["bit"] = aralik_coz(k["bas"], k["bit"])
    if k.get("n") is not None:
        n = k["n"]
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 50:
            raise HTTPException(400, "İlk N 1–50 arası tamsayı olmalı")
        out["n"] = n
    if k.get("hizmet"):
        h = k["hizmet"]
        if not isinstance(h, list) or len(h) > 200 or any(isinstance(x, bool) or not isinstance(x, int) for x in h):
            raise HTTPException(400, "Hizmet grupları ürün grubu kimliği listesi olmalı")
        var = {r[0] for r in conn.execute(
            f"SELECT id FROM product_categories WHERE id IN ({','.join('?' * len(h))})", h)}
        if set(h) - var:
            raise HTTPException(400, "Bilinmeyen ürün grubu")
        out["hizmet"] = sorted(set(h))
    if k.get("sira") is not None:                 # Tur 46-C ek iş: dönem özeti İlk N sıralama ölçütü (+ birim / para birimi)
        from app.services.analytics.donem_ozeti import SIRALAR
        if k["sira"] not in SIRALAR:
            raise HTTPException(400, f"Sıralama {', '.join(SIRALAR)} olmalı")
        out["sira"] = k["sira"]
    for ad, tavan in (("birim", 20), ("para_birimi", 10)):
        if k.get(ad) not in (None, ""):
            if not isinstance(k[ad], str) or len(k[ad]) > tavan:
                raise HTTPException(400, f"{ad}: en çok {tavan} karakter metin olmalı")
            out[ad] = k[ad]
    if k.get("kirilim") is not None:              # Tur 42 K1: teslim-sozu kırılımı
        from app.services.analytics.teslim_sozu import KIRILIMLAR
        if k["kirilim"] not in KIRILIMLAR:
            raise HTTPException(400, "Kırılım tedarikçi, ürün ya da kategori olmalı")
        out["kirilim"] = k["kirilim"]
    if k.get("gun") is not None or k.get("en_az") is not None:    # Tur 42 K1: parçalı alım eşikleri (tek tanım)
        from app.services.analytics import parcali_alim as PA
        try:
            out["gun"], out["en_az"] = PA.esik_dogrula(k.get("gun", PA.VARSAYILAN_GUN),
                                                       k.get("en_az", PA.VARSAYILAN_EN_AZ))
        except ValueError as e:
            raise HTTPException(400, str(e))
    return out


def _yonetici_rolu(user: dict) -> bool:
    return user.get("role") == "admin" and user.get("onizleme_profil_id") is None


def _zamanlama_sahibi(conn, zid: int, user: dict):
    R.kimlik(zid, "zamanlama_id")
    z = conn.execute("SELECT * FROM rapor_zamanlama WHERE id = ?", (zid,)).fetchone()
    if z is None or (z["sahip"] != user["id"] and not _yonetici_rolu(user)):
        raise HTTPException(404, "Zamanlama bulunamadı")       # başkasının zamanlaması: varlığı da söylenmez
    return z


@router.get("/zamanlamalar")
def zamanlamalar(user: dict = Depends(get_current_user)):
    """Kütüphane › Zamanlananlar: kendi kurduklarım; Yönetici hepsini görür ve değiştirir (tasarım F)."""
    conn = get_db()
    try:
        uid = okuyan_uid(user)                                                     # 60-B2: önizlemede kişinin
        # 60-B2 (DOGRULAMA-60B2): önizlenen kişi yöneticiyse kendi oturumundaki gibi hepsini görür (yalnız okuma; önizleme
        # yazamaz). Kişi rolü her istekte DB'den.
        onizlenen_yonetici = uid != user["id"] and (conn.execute(
            "SELECT role FROM main.users WHERE id = ?", (uid,)).fetchone() or [None])[0] == "admin"
        if _yonetici_rolu(user) or onizlenen_yonetici:
            rows = conn.execute("SELECT * FROM rapor_zamanlama ORDER BY id").fetchall()
        else:
            rows = conn.execute("SELECT * FROM rapor_zamanlama WHERE sahip = ? ORDER BY id", (uid,)).fetchall()
        return [_zamanlama_satiri(conn, z) for z in rows]
    finally:
        conn.close()


@router.get("/zamanlamalar/onizle")
def zamanlama_onizle(siklik: str, saat: str, kayan_donem: str, gun: Optional[int] = None, bas: Optional[str] = None,
                     bit: Optional[str] = None, user: dict = Depends(get_current_user)):
    """Tur 78: Zamanla penceresi "Sonraki gönderim … : aralık" satırı. Hesap gönderimle AYNI (P.kayan_aralik) ve sunucuda:
    tarayıcının saati ya da ikinci bir tarih hesabı yok. Veri okumaz."""
    if siklik not in P.SIKLIKLAR:
        raise HTTPException(400, "Sıklık günlük, haftalık ya da aylık olmalı")
    if kayan_donem not in P.KAYAN_DONEMLER:
        raise HTTPException(400, "Dönem geçersiz")
    vade = P.sonraki_vade(siklik, P.gun_dogrula(siklik, gun), P.saat_dogrula(saat), P.simdi_tr())
    sabit = aralik_coz(bas, bit)
    if sabit and kayan_donem != "sabit":
        raise HTTPException(400, "Tarih aralığı yalnız 'Raporun dönemi' ile zamanlanır")
    ar = P.kayan_aralik(kayan_donem, vade) or sabit
    return {"sonraki": vade.strftime(P.ZAMAN_BICIMI), "bas": ar[0] if ar else None, "bit": ar[1] if ar else None}


@router.post("/zamanlamalar")
def zamanlama_ekle(body: ZamanlamaBody, request: Request, user: dict = Depends(get_current_user)):
    from datetime import datetime
    conn = get_db()
    try:
        d = _zamanlama_yaz(conn, body, None, user)
        with yonetim_denetimi(request, "rapor_zamanlama_ekle", user=user,
                              detail={"rapor_id": d["rapor_id"], "hazir_id": d["hazir_id"], "siklik": d["siklik"],
                                      "alicilar": d["alicilar"]}) as k:
            cur = conn.execute(
                "INSERT INTO main.rapor_zamanlama(rapor_id, hazir_id, siklik, gun, saat, kayan_donem, kapsam, bicim, "
                "alicilar, veri_yoksa, sahip, aktif, olusma) VALUES (?,?,?,?,?,?,?,?,?,?,?,1,?)",
                (d["rapor_id"], d["hazir_id"], d["siklik"], d["gun"], d["saat"], d["kayan_donem"], d["kapsam"],
                 d["bicim"], d["alicilar"], d["veri_yoksa"], user["id"], datetime.now().strftime(P.ZAMAN_BICIMI)))
            k.target = str(cur.lastrowid)
            # Tur 62-A4 Ş3: denetim kaydının hedefi zamanlamayla AYNI işlemde — yonetim_denetimi'nin bitiş yazımı düşse
            # de "Şimdi gönder" penceresi bu kimliğin yeni zamanlamaya ait olduğunu bilir (eski pencere geçmez).
            conn.execute("UPDATE main.audit_log SET target = ? WHERE id = ?", (k.target, k.id))
            conn.commit()
        simdi = _simdi_gonder(conn, cur.lastrowid, user) if body.simdi_gonder else None
        out = _zamanlama_satiri(conn, conn.execute("SELECT * FROM rapor_zamanlama WHERE id = ?",
                                                   (cur.lastrowid,)).fetchone())
        return {**out, "simdi": simdi} if simdi is not None else out
    finally:
        conn.close()


@router.put("/zamanlamalar/{zamanlama_id}")
def zamanlama_degistir(zamanlama_id: int, body: ZamanlamaBody, request: Request,
                       user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        z = _zamanlama_sahibi(conn, zamanlama_id, user)
        if body.rapor_id is not None or body.hazir_id is not None:
            raise HTTPException(400, "Zamanlamanın raporu değiştirilemez — yeni zamanlama kurun")
        d = _zamanlama_yaz(conn, body, dict(z), user)
        with yonetim_denetimi(request, "rapor_zamanlama_degistir", user=user, target=str(zamanlama_id),
                              detail=body.model_dump(exclude_unset=True)):
            conn.execute("UPDATE main.rapor_zamanlama SET siklik=?, gun=?, saat=?, kayan_donem=?, kapsam=?, bicim=?, "
                         "alicilar=?, veri_yoksa=?, aktif=? WHERE id=?",
                         (d["siklik"], d["gun"], d["saat"], d["kayan_donem"], d["kapsam"], d["bicim"], d["alicilar"],
                          d["veri_yoksa"], d["aktif"], zamanlama_id))
            conn.commit()
        simdi = _simdi_gonder(conn, zamanlama_id, user) if body.simdi_gonder else None
        out = _zamanlama_satiri(conn, conn.execute("SELECT * FROM rapor_zamanlama WHERE id = ?",
                                                   (zamanlama_id,)).fetchone())
        return {**out, "simdi": simdi} if simdi is not None else out
    finally:
        conn.close()


@router.delete("/zamanlamalar/{zamanlama_id}")
def zamanlama_sil(zamanlama_id: int, request: Request, user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        _zamanlama_sahibi(conn, zamanlama_id, user)
        with yonetim_denetimi(request, "rapor_zamanlama_sil", user=user, target=str(zamanlama_id)):
            conn.execute("DELETE FROM main.rapor_zamanlama WHERE id = ?", (zamanlama_id,))
            conn.commit()
        return {"ok": True, "id": zamanlama_id}
    finally:
        conn.close()


# ─── Gelen raporlar (uygulama içi kutu; e-posta YOK — kullanıcı S2=A) ──────────────────────────────────────────────────

def _gelen(conn, gid: int, uid: int):
    """Gelen kayıt YALNIZ sahibine (Yönetici dahil başkasına 404 — varlığı da söylenmez)."""
    R.kimlik(gid, "gelen_id")
    g = conn.execute(f"{_GELEN_SEC} WHERE g.id = ? AND g.kullanici_id = ?", (gid, uid)).fetchone()
    if g is None:
        raise HTTPException(404, "Kayıt bulunamadı")
    return g


YETKI_DEGISTI = "Yetkiniz değişti — bu rapor artık sizin yetkinizle görülemiyor; içerik gösterilmez"
GELEN_AD_GIZLI = "Bu dosya satınalmacı adları içeriyor — rolünüz satınalmacı adlarını görmez"


class _GelenKapisi:
    """Eski Gelen kaydı açılırken GÜNCEL yetki (KAPI 2026-10-04): rapor artık görülemiyorsa (ekran/izin kapısı, kayıtlı
    raporun tanımı kapalı) ya da kapsam üretildiği andan DARSA (firma/sütun kuralı — yetki_izi) içerik gösterilmez.
    Bir istekte tek etkin yetki; rapor kapısı rapor başına bir kez."""

    def __init__(self, conn, user: dict):
        self.conn, self.uid, self.e = conn, okuyan_uid(user), etkin_yetki(user)
        self._onbellek: dict = {}

    def _rapor_kapali(self, g) -> bool:
        anahtar = (g["hazir_id"], g["rapor_id"])
        if anahtar not in self._onbellek:
            kapali = False
            if g["hazir_id"]:
                r = H.RAPOR.get(g["hazir_id"])
                kapali = r is None
                if r is not None:
                    try:
                        H.kapi(r, self.e.acik)
                    except HTTPException:
                        kapali = True
            elif g["rapor_id"]:
                row = self.conn.execute("SELECT user_id, base, definition FROM main.saved_reports WHERE id = ?",
                                        (g["rapor_id"],)).fetchone()
                if row is not None and row["base"] == HAZIR_TABAN:
                    # Tur 89-G: hazır rapor KAYDI motor tanımı taşımaz (_cozumle None döner → her okuyana "yetkiniz
                    # değişti" düşüyordu); kapı kaydın hazır raporunun kapısıdır. Kapsam daralması yetki_izi ile ayrıca.
                    try:
                        hid = json.loads(row["definition"]).get("hazir_id")
                    except (TypeError, ValueError, AttributeError):
                        hid = None
                    r = H.RAPOR.get(hid) if isinstance(hid, str) else None
                    kapali = r is None
                    if r is not None:
                        try:
                            H.kapi(r, self.e.acik)
                        except HTTPException:
                            kapali = True
                elif row is not None:
                    t, _d, _u, k = _cozumle(self.conn, row["definition"], row["user_id"] == self.uid, self.e.acik)
                    # DENETIM-R3B: sahip yolu boyut ayıklamasını atlar → kaydedilmiş içerik, okuyanın artık göremediği
                    # boyutu (tedarikçi → Tedarikçiler, kişi → ekip.kisi) taşıyorsa kayıt kapalı sayılır.
                    kapali = bool(k) or t is None or _boyut_ayikla(self.conn, dict(t), self.e.acik) > 0
            self._onbellek[anahtar] = kapali
        return self._onbellek[anahtar]

    def rapor_erisimi(self, g) -> Optional[str]:
        """Tur 60-B (BORC B5) · 60-B2 (DOGRULAMA-60B Ş): gelen kaydın KAYITLI raporu okuyana hâlâ açık mı. "Denk'te aç"
        404'e düşmesin: arayüz bağlantı yerine NEDENİ yazar. Değerler (şema/veri biçimi değişmeden, güncel durumdan):
        - "silindi": kaynak raporu silindi — gelen_raporlar.rapor_id FK'si ON DELETE SET NULL; her kayıt kaynakla
          (rapor_id ya da hazir_id) yazılır (_kutuya_yaz), ikisi de boşsa rapor silinmiştir.
        - "acik": okuyana görünür.
        - "paylasim_kaldirildi": rapor duruyor, sahibi paylaşımı TÜMÜYLE kaldırdı (hiç hedef yok).
        - "hedef_disi": rapor hâlâ paylaşılıyor ama okuyan hedefte değil (sahibi hedefleri değiştirdi ya da okuyanın
          profili değişti — iki neden güncel durumdan ayrılamaz; metin ikisini de söyler, birini uydurmaz).
        - "paylasilmiyor": kayıt zamanlanmış gönderimdi (paylaşım değil); rapor okuyanla hiç paylaşılmadı.
        Hazır rapor kaydında None."""
        if g["hazir_id"]:
            return None
        if not g["rapor_id"]:
            return "silindi"
        try:
            paylasim = bool((json.loads(g["kapsam"]) or {}).get("paylasim")) if g["kapsam"] else False
        except (TypeError, ValueError, AttributeError):
            paylasim = False
        anahtar = ("erisim", g["rapor_id"], paylasim)
        if anahtar not in self._onbellek:
            gor = self.conn.execute(f"SELECT 1 FROM main.saved_reports r WHERE r.id = ? AND {P.gorunur_kosulu('r')}",
                                    (g["rapor_id"], self.uid, self.uid, self.uid)).fetchone()
            if gor is not None:
                d = "acik"
            elif not paylasim:
                d = "paylasilmiyor"
            elif self.conn.execute("SELECT 1 FROM main.rapor_paylasim WHERE rapor_id = ? LIMIT 1",
                                   (g["rapor_id"],)).fetchone() is None:
                d = "paylasim_kaldirildi"
            else:
                d = "hedef_disi"
            self._onbellek[anahtar] = d
        return self._onbellek[anahtar]

    def hedef_disi_yollari(self, g) -> Optional[Tuple[list, list]]:
        """Tur 62-A (BORC B11): teslim anındaki yolun (`kapsam.yol`) her hedefi için durum — (kalkan, duran): kalkan =
        sahibin kaldırdığı hedef(ler), duran = hâlâ hedefte ama okuyan artık o yoldan görmüyor (profili değişti). Sıra
        yoldaki sıradır. Yol yazılmamış eski kayıtta None."""
        if self.rapor_erisimi(g) != "hedef_disi":
            return None
        try:
            yol = (json.loads(g["kapsam"]) or {}).get("yol") if g["kapsam"] else None
        except (TypeError, ValueError, AttributeError):
            yol = None
        if not isinstance(yol, list) or not yol:
            return None
        hedefler: list = []
        for x in yol:
            if isinstance(x, list) and len(x) == 2 and isinstance(x[1], int) and not isinstance(x[1], bool) \
                    and (str(x[0]), x[1]) not in hedefler:
                hedefler.append((str(x[0]), x[1]))
        if not hedefler:
            return None
        kalkan, duran = [], []
        for t, i in hedefler:
            var = self.conn.execute("SELECT 1 FROM main.rapor_paylasim WHERE rapor_id = ? AND hedef_tur = ? AND "
                                    "hedef_id = ?", (g["rapor_id"], t, i)).fetchone()
            (duran if var else kalkan).append((t, i))
        return kalkan, duran

    def hedef_disi_nedeni(self, g) -> Optional[str]:
        """Tur 61-D (BORC B7): "hedef_disi" kaydının nedeni, teslim anındaki yoldan (`kapsam.yol`, rapor_paylasim.
        teslim_yolu): "hedef_degisti" = alıcının ulaştığı hedef(ler)in hiçbiri artık yok (sahip hedefleri değiştirdi) ·
        "profil_degisti" = ulaştığı hedef(ler) duruyor ama okuyan görmüyor (profili değişti) · Tur 62-A (B11)
        "hedef_ve_profil_degisti" = çok yollu teslimde biri kalktı, biri duruyor (ikisi birden). Yol yazılmamış eski
        kayıtta None (iki neden ayrılamaz; ortak metin kalır)."""
        yollar = self.hedef_disi_yollari(g)
        if yollar is None:
            return None
        kalkan, duran = yollar
        return "hedef_ve_profil_degisti" if kalkan and duran else "profil_degisti" if duran else "hedef_degisti"

    def hedef_disi_mesaji(self, g) -> Optional[str]:
        """Tur 62-A (BORC B11): çok yollu teslimde HANGİ hedefin düştüğünü söyleyen metin (tek kaynak: hedef_disi_metni).
        Tek yollu kayıtta None (B7 metni yeterli: düşen hedef zaten tek)."""
        yollar = self.hedef_disi_yollari(g)
        if yollar is None or len(yollar[0]) + len(yollar[1]) < 2:
            return None
        return hedef_disi_metni(self.conn, *yollar)

    @property
    def ad_gizli(self) -> bool:
        """Tur 53-P7 (KAPI Ş4): okuyanın GÜNCEL rolü satınalmacı adını görmüyor mu."""
        from app import yetki_profili as YP
        return not YP.satinalmaci_gorur(self.e.acik)

    def degisti(self, g, oz: dict) -> bool:
        if oz.get("tur") == "bilgi":
            return False                                   # kurana sayaç bilgisi: veri yok
        return self._rapor_kapali(g) or P.yetki_daraldi(oz.get("yetki_izi"), self.e)


# Gelen satırı + kurucunun GÜNCEL görünen adı (zamanlama silinmişse kayıttaki ad kalır)
_GELEN_SEC = ("SELECT g.*, (SELECT " + P.gorunen_ad_sql("u") + " FROM main.rapor_zamanlama z JOIN main.users u "
              "ON u.id = z.sahip WHERE z.id = g.zamanlama_id) AS kurulan_guncel FROM gelen_raporlar g")


# Tur 53-P7 (KAPI Ş4): kayıtlı gelen özetinde satınalmacı sütunu — anahtar (standart / serbest / süzgeç / rapor motoru
# boyutu) ya da başlık. Rol SONRADAN ad gizliye çevrildiyse eski özet adları taşımasın (satinalmaci_ayikla deseni).
GELEN_AD_ANAHTARLARI = frozenset({"buyer", "satinalmaci", "alan:buyer", "alan:satinalmaci", "f:satinalmaci", "f:buyer",
                                  "f:alan:satinalmaci", "f:alan:buyer", "alici", "alicilar", "alici_kisi_id"})


def _ad_sutunu_mu(c) -> bool:
    if not isinstance(c, dict):
        return isinstance(c, str) and c in GELEN_AD_ANAHTARLARI
    baslik = str(c.get("baslik") or "").strip().casefold()
    return c.get("anahtar") in GELEN_AD_ANAHTARLARI or baslik in ("satınalmacı", "satinalmaci")


def gelen_ad_ayikla(oz: dict) -> Tuple[dict, bool]:
    """Özetten satınalmacı sütunlarını, satır değerlerini ve iç içe `buyer`/`alici*` anahtarlarını ÇIKARIR (alan hiç
    yok). Dönen: (yeni özet, bir şey çıkarıldı mı)."""
    sutunlar = oz.get("sutunlar") or []
    ad = {c.get("anahtar") for c in sutunlar if isinstance(c, dict) and _ad_sutunu_mu(c)}
    cikti = {"n": 0}

    def yuru(v):
        if isinstance(v, dict):
            out = {}
            for k, w in v.items():
                if k in GELEN_AD_ANAHTARLARI:
                    cikti["n"] += 1
                    continue
                out[k] = yuru(w)
            return out
        if isinstance(v, list):
            return [yuru(w) for w in v]
        return v
    yeni = dict(oz)
    if ad or any(_ad_sutunu_mu(c) for c in sutunlar):
        yeni["sutunlar"] = [c for c in sutunlar if not _ad_sutunu_mu(c)]
        yeni["satirlar"] = [{k: v for k, v in r.items() if k not in ad} if isinstance(r, dict) else r
                            for r in oz.get("satirlar") or []]
        cikti["n"] += 1
    hg = oz.get("hazir_gorunum")            # Tur 89-G: hazır rapor görüntüsünün tablosu da aynı kuralla
    t = hg.get("tablo") if isinstance(hg, dict) else None
    if isinstance(t, dict):
        hs = t.get("sutunlar") or []
        had = {c.get("anahtar") for c in hs if isinstance(c, dict) and _ad_sutunu_mu(c)}
        if had:
            def sil(rows):
                return [{k: v for k, v in r.items() if k not in had} if isinstance(r, dict) else r for r in rows or []]
            hg2 = dict(hg, tablo=dict(t, sutunlar=[c for c in hs if not _ad_sutunu_mu(c)], satirlar=sil(t.get("satirlar"))),
                       grafik=None)         # grafik etiketi ad sütunu olabilir: görüntüden düşer
            if isinstance(hg.get("yonetici"), dict):
                hg2["yonetici"] = dict(hg["yonetici"], satirlar=sil(hg["yonetici"].get("satirlar")))
            yeni["hazir_gorunum"] = hg2
            cikti["n"] += 1
    yeni = yuru(yeni)
    return yeni, cikti["n"] > 0


def gelen_kapsam_ad_ayikla(kapsam) -> Tuple[object, bool]:
    """Tur 53 KAPI (taze göz B2): zamanlamanın süzgeç listesi (`kapsam.f`) `satinalmaci:<ad>` taşır — ad gizli rolde
    çıkarılır. Dönen: (yeni kapsam, bir şey çıkarıldı mı)."""
    if not isinstance(kapsam, dict) or not isinstance(kapsam.get("f"), list):
        return kapsam, False
    f = [x for x in kapsam["f"] if not (isinstance(x, str) and x.split(":", 1)[0] == "satinalmaci")]
    if len(f) == len(kapsam["f"]):
        return kapsam, False
    return {**kapsam, "f": f}, True


RAPOR_ERISIM_MESAJI = {
    "paylasim_kaldirildi": "Sahibi paylaşımı kaldırdı — rapor artık kimseyle paylaşılmıyor; bu kayıt gönderim anının "
                           "görüntüsü",
    "hedef_disi": "Artık paylaşım hedefinde değilsiniz — paylaşım hedefleri ya da rolünüz değişti; bu kayıt gönderim "
                  "anının görüntüsü",
    "paylasilmiyor": "Rapor sizinle paylaşılmıyor — bu kayıt zamanlanmış gönderimin görüntüsü",
    "silindi": "Rapor silindi — bu kayıt gönderim anının görüntüsü",
}
# Tur 61-D (BORC B7): teslim yolu kayıtlıysa "hedef dışı" metni nedeni AYIRIR (yol yoksa yukarıdaki ortak metin)
HEDEF_DISI_MESAJI = {
    "hedef_degisti": "Artık paylaşım hedefinde değilsiniz — sahibi paylaşım hedeflerini değiştirdi; bu kayıt gönderim "
                     "anının görüntüsü",
    "profil_degisti": "Artık paylaşım hedefinde değilsiniz — rolünüz (profiliniz) değişti; bu kayıt gönderim anının "
                      "görüntüsü",
}


def _yol_adi(conn, tur: str, hid: int) -> str:
    """Okuyanın KENDİ yolunun kısa adı (yol yalnız okuyanın kendisini / kendi profilini / "Tüm kullanıcılar"ı taşır)."""
    if tur == "kullanici":
        return "kişi olarak siz"
    if hid == P.TUM_KULLANICILAR:
        return f"“{P.TUM_KULLANICILAR_ADI}”"
    return f"“{P.hedef_adi(conn, tur, hid)['ad']}” profili"


def hedef_disi_metni(conn, kalkan: list, duran: list) -> str:
    """Tur 62-A (BORC B11): "hedef dışı" metni hedef hedef — hangisini sahip kaldırdı, hangisi duruyor ama rolünüz
    değişti. Gelen raporlar kartı ve ayrıntısı bu tek metni gösterir (arayüz `rapor_erisim_mesaji`'nı aynen yazar)."""
    parca = []
    if kalkan:
        parca.append("sahibi kaldırdı: " + ", ".join(_yol_adi(conn, t, i) for t, i in kalkan))
    if duran:
        parca.append("hedefte duruyor ama rolünüz (profiliniz) değişti: "
                     + ", ".join(_yol_adi(conn, t, i) for t, i in duran))
    return "Artık paylaşım hedefinde değilsiniz — " + " · ".join(parca) + "; bu kayıt gönderim anının görüntüsü"


def _gelen_satiri(g, tam: bool = False, kapi: Optional[_GelenKapisi] = None) -> dict:
    oz = json.loads(g["ozet_json"] or "{}")
    ad_cikti = False
    if kapi is not None and kapi.ad_gizli:
        oz, ad_cikti = gelen_ad_ayikla(oz)        # Tur 53-P7 Ş4: Excel dosyası da açılmaz (dosya ad taşıyabilir)
    kapsam = json.loads(g["kapsam"]) if g["kapsam"] else None
    if isinstance(kapsam, dict) and "yol" in kapsam:          # 61-D B7: teslim yolu iç kayıttır, yanıta girmez
        kapsam = {k: v for k, v in kapsam.items() if k != "yol"}
    if kapi is not None and kapi.ad_gizli:
        kapsam, k_cikti = gelen_kapsam_ad_ayikla(kapsam)
        ad_cikti = ad_cikti or k_cikti            # süzgeç metni dosya başlığında da yazılı → dosya açılmaz
    if oz.get("kurulan") and "kurulan_guncel" in g.keys() and g["kurulan_guncel"]:
        oz["kurulan"] = g["kurulan_guncel"]
    degisti = bool(kapi and kapi.degisti(g, oz))
    oz.pop("yetki_izi", None)
    out = {"id": g["id"], "baslik": g["baslik"], "olusma": g["olusma"], "okundu": bool(g["okundu"]),
           "tur": oz.get("tur"), "kurulan": oz.get("kurulan"), "paylasan": oz.get("paylasan"),
           "veri_yok": bool(oz.get("veri_yok")),
           "kapsam": kapsam,
           "dosya": bool(g["dosya_yolu"]) and not degisti and not ad_cikti,
           "hazir_id": g["hazir_id"], "rapor_id": g["rapor_id"], "cevap": None if degisti else oz.get("cevap"),
           "yetki_degisti": degisti, "yetki_mesaji": YETKI_DEGISTI if degisti else None}
    erisim = kapi.rapor_erisimi(g) if kapi is not None else None       # Tur 60-B (B5)
    out["rapor_erisim"] = erisim
    neden = kapi.hedef_disi_nedeni(g) if erisim == "hedef_disi" else None     # 61-D B7
    out["rapor_erisim_nedeni"] = neden
    cok_yol = kapi.hedef_disi_mesaji(g) if neden else None                  # 62-A B11: hangi hedef düştü
    out["rapor_erisim_mesaji"] = (cok_yol or HEDEF_DISI_MESAJI.get(neden) or RAPOR_ERISIM_MESAJI.get(erisim)) \
        if erisim else None
    if tam:
        out["ozet"] = None if degisti else oz
    return out


GONDERDIKLERINIZ_EN_COK = 10


def _gonderdikleriniz(conn, uid: int, adet: int = GONDERDIKLERINIZ_EN_COK, goruntu: bool = False) -> list:
    """Mesaj 39 karar 10 — Gelen raporlar altı "Gönderdikleriniz": kurduğunuz zamanlamaların koşuları ve sahibi
    olduğunuz raporun paylaşım teslimleri. Kime gitti (ad), kaçı açtı (SAYI), hata (zamanlamada koşu kaydından).
    Alıcının içeriği/sayıları dönmez; yalnız teslim ve açılma.
    Tur 83-E: `zamanlama` (sıklık metni) her satırda; `goruntu` (yalnız Yönetici, /gonderilenler) gönderimin ilk
    alıcısının Gelen kaydını (`gelen_id`, `goruntu_alici`) verir — okuma alanı o görüntüyü açar. Gönderen kendi
    gönderiminin görüntüsünü AÇAMAZ: kayıt ALICININ yetkisiyle üretildi, gönderenin göremediği sayıyı taşıyabilir."""
    out = []
    for zid, vade, baslik, zaman, n, acilan, adlar, ilk, siklik, gun, saat in conn.execute(
            "SELECT g.zamanlama_id, json_extract(g.kapsam, '$.vade') AS vade, MAX(g.baslik), MAX(g.olusma), COUNT(*), "
            "SUM(g.okundu), GROUP_CONCAT(g.kullanici_id), MIN(g.id), MAX(z.siklik), MAX(z.gun), MAX(z.saat) "
            "FROM gelen_raporlar g JOIN main.rapor_zamanlama z "
            "ON z.id = g.zamanlama_id WHERE z.sahip = ? AND json_extract(g.ozet_json, '$.tur') IS NOT 'bilgi' "
            "GROUP BY g.zamanlama_id, vade ORDER BY MAX(g.id) DESC LIMIT ?", (uid, adet)):
        gec = next((k for k in P.gonderim_gecmisi(conn, zid, adet=50) if k["vade"] == vade), None)
        out.append({"tur": "zamanlama", "baslik": baslik, "zaman": zaman, "gitti": n, "acilan": acilan or 0,
                    "alicilar": [P.gorunen_ad(conn, int(x)) for x in (adlar or "").split(",") if x][:10],
                    "hata": gec["hata"] if gec else 0, "hatali": gec["hatali"] if gec else [],
                    "zamanlama": P.siklik_metni(siklik, gun, saat) if siklik else None, "_ilk": ilk})
    for rid, baslik, zaman, n, acilan, adlar, ilk in conn.execute(
            "SELECT g.rapor_id, MAX(g.baslik), g.olusma, COUNT(*), SUM(g.okundu), GROUP_CONCAT(g.kullanici_id), "
            "MIN(g.id) FROM gelen_raporlar g JOIN main.saved_reports r ON r.id = g.rapor_id WHERE r.user_id = ? "
            "AND g.zamanlama_id IS NULL AND json_extract(g.kapsam, '$.paylasim') = 1 AND g.kullanici_id != ? "
            "GROUP BY g.rapor_id, g.olusma ORDER BY MAX(g.id) DESC LIMIT ?", (uid, uid, adet)):
        out.append({"tur": "paylasim", "baslik": baslik, "zaman": zaman, "gitti": n, "acilan": acilan or 0,
                    "alicilar": [P.gorunen_ad(conn, int(x)) for x in (adlar or "").split(",") if x][:10],
                    "hata": 0, "hatali": [], "zamanlama": None, "_ilk": ilk})
    out = sorted(out, key=lambda x: x["zaman"] or "", reverse=True)[:adet]
    for x in out:
        ilk = x.pop("_ilk")
        x["gelen_id"] = ilk if goruntu else None
        x["goruntu_alici"] = None
        if goruntu and ilk is not None:
            r = conn.execute("SELECT kullanici_id FROM gelen_raporlar WHERE id = ?", (ilk,)).fetchone()
            x["goruntu_alici"] = P.gorunen_ad(conn, r[0]) if r else None
    return out


GONDERILENLER_EN_COK = 50


def _gonderen(conn, g) -> Optional[int]:
    """Gelen kaydını GÖNDEREN: zamanlamanın kurucusu ya da paylaşılan kayıtlı raporun sahibi; bilgi kaydı/kendine
    düşen kayıt gönderim değildir (None)."""
    oz = json.loads(g["ozet_json"] or "{}")
    if oz.get("tur") == "bilgi":
        return None
    if g["zamanlama_id"] is not None:
        r = conn.execute("SELECT sahip FROM main.rapor_zamanlama WHERE id = ?", (g["zamanlama_id"],)).fetchone()
        return r[0] if r else None
    kapsam = json.loads(g["kapsam"]) if g["kapsam"] else {}
    if g["rapor_id"] is not None and isinstance(kapsam, dict) and kapsam.get("paylasim"):
        r = conn.execute("SELECT user_id FROM main.saved_reports WHERE id = ?", (g["rapor_id"],)).fetchone()
        if r and r[0] != g["kullanici_id"]:
            return r[0]
    return None


@router.get("/gonderilenler")
def gonderilenler(request: Request, kullanici_id: Optional[int] = Query(None, ge=1),
                  user: dict = Depends(get_current_user)):
    """Tur 83-E (karar: "kullanıcının gönderdiği raporları da görmek isterim, kullanıcı bazlı"): bir kullanıcının
    paylaştığı ve zamanladığı raporların gönderim listesi. Kendi listesi herkese; BAŞKASININ listesi yalnız Yönetici'ye
    (önizlemesiz — _yonetici_rolu), diğerine 403. Yönetici başkasının listesini açınca denetim kaydı. Yönetici yanıtında
    seçim kutusu için kullanıcı listesi (kimlik + görünen ad) ve her gönderimin görüntü kaydı (gelen_id)."""
    ben = okuyan_uid(user)
    yonetici = _yonetici_rolu(user)
    hedef = ben if kullanici_id is None else kullanici_id
    if hedef != ben and not yonetici:
        raise HTTPException(403, "Başka kullanıcının gönderdiklerini yalnız Yönetici görür")
    conn = get_db()
    try:
        if hedef != ben and conn.execute("SELECT 1 FROM main.users WHERE id = ?", (hedef,)).fetchone() is None:
            raise HTTPException(404, "Kullanıcı bulunamadı")
        kayitlar = _gonderdikleriniz(conn, hedef, adet=GONDERILENLER_EN_COK, goruntu=yonetici)
        kullanicilar = [{"id": r[0], "ad": r[1]} for r in conn.execute(
            f"SELECT u.id, {P.gorunen_ad_sql('u')} FROM main.users u WHERE u.is_active = 1 OR u.id = ? "
            "ORDER BY 2 COLLATE NOCASE", (hedef,))] if yonetici else []
    finally:
        conn.close()
    if hedef != ben:
        denetim(request, "rapor_gonderilenler", user=user, target=str(hedef), detail={"kayit": len(kayitlar)})
    return {"kullanici_id": hedef, "kayitlar": kayitlar, "kullanicilar": kullanicilar}


@router.get("/gonderilenler/kayit/{gelen_id}")
def gonderilen_goruntu(gelen_id: int, request: Request, user: dict = Depends(require_admin)):
    """Tur 83-E: gönderimin görüntüsü (alıcının kutusuna düşen sabit ekran) — YALNIZ Yönetici. Gelen kaydının kendi
    kapısı (_gelen: yalnız sahibine) burada Yönetici için gönderim kaydına açılır; bilgi kaydı ve kendine düşen kayıt
    gönderim değildir (404). Okuyan Yönetici'nin GÜNCEL yetkisiyle alıcı görünümü kuralları aynen (_GelenKapisi:
    yetki daraldıysa içerik yok, ad gizliyse ad sütunu ayıklanır). Excel dosyası alıcınındır, açılmaz. Başkasının
    gönderimi açılınca denetim kaydı."""
    R.kimlik(gelen_id, "gelen_id")
    conn = get_db()
    try:
        g = conn.execute(f"{_GELEN_SEC} WHERE g.id = ?", (gelen_id,)).fetchone()
        gonderen = _gonderen(conn, g) if g is not None else None
        if gonderen is None:
            raise HTTPException(404, "Kayıt bulunamadı")
        out = _gelen_satiri(g, tam=True, kapi=_GelenKapisi(conn, user))
        # erişim mesajı alıcıya hitap eder ("artık hedefte değilsiniz"); Yönetici'nin gönderim görüntüsünde yanıltır
        out.update(okundu=True, dosya=False, goruntu_alici=P.gorunen_ad(conn, g["kullanici_id"]),
                   gonderen=P.gorunen_ad(conn, gonderen), rapor_erisim_mesaji=None)
    finally:
        conn.close()
    if gonderen != user["id"]:
        denetim(request, "rapor_gonderim_goruntu", user=user, target=str(gelen_id),
                detail={"gonderen": gonderen, "alici": g["kullanici_id"]})
    return out


def _okunmamis(conn, uid: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id = ? AND okundu = 0",
                        (uid,)).fetchone()[0]


@router.get("/gelen")
def gelen_kutusu(user: dict = Depends(get_current_user)):
    uid = okuyan_uid(user)          # Tur 60-B2: kişi önizlemesinde kişinin Gelen kutusu
    conn = get_db()
    try:
        rows = conn.execute(f"{_GELEN_SEC} WHERE g.kullanici_id = ? ORDER BY g.id DESC LIMIT ?",
                            (uid, P.KUTU_SAKLAMA)).fetchall()
        kapi = _GelenKapisi(conn, user)
        return {"okunmamis": _okunmamis(conn, uid), "kayitlar": [_gelen_satiri(g, kapi=kapi) for g in rows],
                "gonderdikleriniz": _gonderdikleriniz(conn, uid)}
    finally:
        conn.close()


@router.get("/gelen/sayi")
def gelen_sayi(user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        return {"okunmamis": _okunmamis(conn, okuyan_uid(user))}
    finally:
        conn.close()


@router.get("/gelen/{gelen_id}")
def gelen_kaydi(gelen_id: int, user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        return _gelen_satiri(_gelen(conn, gelen_id, okuyan_uid(user)), tam=True, kapi=_GelenKapisi(conn, user))
    finally:
        conn.close()


@router.post("/gelen/{gelen_id}/okundu")
def gelen_okundu(gelen_id: int, user: dict = Depends(get_current_user)):
    from app.services.analytics.icgoru import veri_disi_yazim
    conn = get_db()
    try:
        # Tur 63-C: okundu işareti analiz girdisi değil — içgörü önbelleği düşmez (T17G)
        with veri_disi_yazim(conn):
            _gelen(conn, gelen_id, user["id"])
            conn.execute("UPDATE main.gelen_raporlar SET okundu = 1 WHERE id = ? AND kullanici_id = ?",
                         (gelen_id, user["id"]))
            conn.commit()
            return {"ok": True, "id": gelen_id}
    finally:
        conn.close()


@router.get("/gelen/{gelen_id}/dosya")
def gelen_dosya(gelen_id: int, request: Request, user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        g = _gelen(conn, gelen_id, okuyan_uid(user))
        kapi = _GelenKapisi(conn, user)
        oz = json.loads(g["ozet_json"] or "{}")
        if kapi.degisti(g, oz):
            raise HTTPException(403, YETKI_DEGISTI)
        kapsam = json.loads(g["kapsam"]) if g["kapsam"] else None
        if kapi.ad_gizli and (gelen_ad_ayikla(oz)[1] or gelen_kapsam_ad_ayikla(kapsam)[1]):  # Ş4 + B2: dosya ad taşır
            raise HTTPException(403, GELEN_AD_GIZLI)
    finally:
        conn.close()
    yol = P.dosya_yolu(g["dosya_yolu"])
    if not yol or not os.path.isfile(yol):
        raise HTTPException(404, "Dosya yok (eklenmemiş ya da budanmış)")
    with open(yol, "rb") as fh:
        content = fh.read()
    return _xlsx(content, g["dosya_yolu"].split("-", 1)[-1], request, user)


# ─── Tur 63-F (Mesaj 41): RAPORDAN SATIR ÇIKARMA — uçlar (arayüz sonraki iş; sözleşme iç kayıt) ─
# Yetki (yeni yetki sistemi YOK — mevcut yardımcılar): Yönetici (önizlemesiz, _yonetici_rolu) her raporda çıkarır ve kalıcı
# kural kurar · rapor sahibi `rapor.kur` izniyle (satınalmacı) YALNIZ kendi raporunda · `rapor.kur` izni olmayan (izleyici)
# çıkaramaz · not gizle/göster: sahip ya da yönetici. Her eylem denetim kaydına FAIL-CLOSED (yonetim_denetimi) yazılır:
# kayıt yazılamazsa çıkarma YAPILMAZ (belgelenmiş karar kayıtsız olmaz). Veri silinmez/düzenlenmez.
HARIC_IZLEYICI = "Rolünüz rapor kurmaya izin vermiyor — rapordan satır çıkaramazsınız"
HARIC_YERLESIK_IZLEYICI = "İzleyici rapordan satır çıkaramaz, not gizleyemez, kural kuramaz"
HARIC_SAHIBI_DEGIL = "Yalnız rapor sahibi ya da yönetici bu rapordan satır çıkarır"
HARIC_ONIZLEME = "Önizlemede rapor değiştirilmez"
HARIC_KURAL_YONETICI = "Kalıcı kural yalnız yönetici kurar"
HARIC_NOT_YETKI = "Notu yalnız rapor sahibi ya da yönetici gizler/gösterir"
HARIC_HAZIR_KAYDI = "Hazır rapor kaydında satır çıkarılmaz — hazır raporun sayfasından çıkarın (kopyası kaydedilir)"


def _sakli_haric(ham) -> Optional[dict]:
    """Saklı tanımın `haric` bloğu (yoksa None). Bozuksa None — rapor açılır, çıkarma yok sayılmaz: dogrula 400 verir."""
    try:
        d = json.loads(ham)
    except (TypeError, ValueError, RecursionError):
        return None
    h = d.get("haric") if isinstance(d, dict) else None
    return h if isinstance(h, dict) else None


def _haric_aktar(t: dict, h: Optional[dict]) -> None:
    """Saklı çıkarmalar (`h`) yeni tanıma taşınır (üzerine kaydet); çıkarma yoksa tanımda `haric` alanı yok."""
    t.pop("haric", None)
    if h and (h.get("satirlar") or h.get("not_gizli")):
        if h.get("satirlar") and t["taban"] not in HT.TABAN_DUZEYI:
            raise HTTPException(400, "Rapordan çıkarılmış satır var — bu tabana geçmeden önce Geri al")
        t["haric"] = h


@contextmanager
def _tanim_kilidi(conn, rapor_id: int):
    """F3 (DOGRULAMA-63F B3): rapor tanımının `haric` oku-değiştir-yaz'ı VERİTABANI YAZMA KİLİDİ altında (Tur 62
    `_simdi_al` emsali, BEGIN IMMEDIATE): tanım kilit İÇİNDE yeniden okunur, değişiklik onun üstüne yazılır, çıkışta
    commit (hata → rollback). Eşzamanlı iki yazım sıraya girer; ikincisi birincinin sonucunu görür (kayıp güncelleme yok).
    Denetim kaydı AYRI bağlantıda yazılır → kilit `yonetim_denetimi` bloğunun İÇİNDE alınır (başlangıç kaydı kilitten
    önce yazılmış, sonuç kaydı commit'ten sonra; kilit tutulurken başka bağlantıya yazım beklenmez)."""
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    try:
        r = conn.execute("SELECT definition FROM main.saved_reports WHERE id = ?", (rapor_id,)).fetchone()
        if r is None:
            raise HTTPException(404, "Rapor bulunamadı")
        yield r["definition"]
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def _tanim_yaz(conn, rapor_id: int, ham: str, h: dict) -> None:
    conn.execute("UPDATE main.saved_reports SET definition = ?, updated_at = datetime('now') WHERE id = ?",
                 (json.dumps({**json.loads(ham), "haric": h}, ensure_ascii=False, separators=(",", ":")), rapor_id))


HARIC_RAPORDA_YOK = "Bu satır raporda yok"


def _rapordaki(conn, t: dict, yeni: List[dict]) -> None:
    """F3 (DOGRULAMA-63F B4): hedef raporun KAPSAMINDA (süzgeç + dönem + yetki, çıkarma öncesi, iptal dışı — etki
    hesabıyla aynı küme) en az bir kalemle bulunmalı; yoksa 400 (rozet olmayan bir çıkarmayı saymasın). Önizleme aynı."""
    from app.routers.analytics import _BD_FROM
    flt, prm, _ = R._modda("kapali", R._filtre, conn, t)
    ic = HT._iptal_disi()
    for s in yeni:
        k, kp = HT._kosul(s["duzey"], [s["hedef"]])
        if conn.execute(f"SELECT 1 {_BD_FROM.format(flt=flt + f' AND {ic} AND {k}')} LIMIT 1",
                        list(prm) + kp).fetchone() is None:
            raise HTTPException(400, HARIC_RAPORDA_YOK)


def _izleyici_mi(user: dict) -> bool:
    """F2 (KAPI kararı 1): İZLEYİCİ = yerleşik İzleyici profili (`builtin='izleyici'`). rapor.kur açık olsa da satır
    çıkaramaz, not gizleyemez, kural kuramaz. NOT: users.role yalnız admin|viewer — satınalmacı profilleri de 'viewer'
    rolündedir; rol esas alınsaydı yönetici dışında KİMSE çıkaramazdı (Mesaj 41: satınalmacı kendi raporunda çıkarır)."""
    if _yonetici_rolu(user):
        return False
    e = etkin_yetki(user)
    return e.tur == "yerlesik" and not e.yonetici


def _izleyici_degil(user: dict = Depends(get_current_user)) -> dict:
    """Uç bağımlılığı: gövde doğrulamasından ÖNCE 403 (izleyiciye 422 / 404 ile uç varlığı bile sızmaz)."""
    if _izleyici_mi(user):
        raise HTTPException(403, HARIC_YERLESIK_IZLEYICI)
    return user


def _cikarma_engeli(user: dict, acik, sahip_mi: bool) -> Optional[str]:
    if user.get("onizleme_profil_id") is not None:
        return HARIC_ONIZLEME
    if _yonetici_rolu(user):
        return None
    if _izleyici_mi(user):
        return HARIC_YERLESIK_IZLEYICI
    if KUR_IZNI not in acik:
        return HARIC_IZLEYICI
    return None if sahip_mi else HARIC_SAHIBI_DEGIL


def _haric_yetki(user: dict, acik, sahip_mi: bool, t: Optional[dict]) -> dict:
    """Arayüzün disabled-with-reason bilgisi (Mesaj 41 A/B/D). Sunucu yine her uçta ayrıca denetler."""
    neden = _cikarma_engeli(user, acik, sahip_mi)
    taban = (t or {}).get("taban")
    if neden is None and taban not in HT.TABAN_DUZEYI:
        neden = "Bu rapor tabanında satır çıkarılmaz (ürün, kalem, tedarikçi ve sipariş tabanında çıkarılır)"
    kural = None if _yonetici_rolu(user) and user.get("onizleme_profil_id") is None else HARIC_KURAL_YONETICI
    if kural is None and taban not in ("urun", "kalem"):
        kural = "Kalıcı kural yalnız ürün ya da kalem satırında kurulur"
    return {"cikarabilir": neden is None, "neden": neden, "kural_kurabilir": kural is None, "kural_neden": kural,
            "not_degistirebilir": user.get("onizleme_profil_id") is None and not _izleyici_mi(user)
                                  and (sahip_mi or _yonetici_rolu(user)),
            "duzey": HT.TABAN_DUZEYI.get(taban), "kalem_de": taban in HT.TABAN_DUZEYI,
            "nedenler": [{"anahtar": k, "ad": v} for k, v in HT.NEDENLER.items()],
            "aciklama_sinir": [HT.ACIKLAMA_EN_AZ, HT.ACIKLAMA_EN_COK]}


class HaricBody(BaseModel):
    duzey: str
    hedefler: list
    neden: str
    aciklama: str
    kapsam: str = "rapor"             # rapor (Yalnız bu rapor) | kural (Kalıcı kural — yalnız yönetici)
    firma_id: Optional[int] = None    # yalnız kalıcı ürün kuralı: boş = tüm firmalar


class HazirHaricBody(HaricBody):
    rapor_adi: Optional[str] = None   # hazır raporun Raporlarım kopyasının adı (Yalnız bu rapor'da ZORUNLU)
    year: Optional[int] = None
    company_id: Optional[int] = None
    f: List[str] = []
    bas: Optional[str] = None
    bit: Optional[str] = None


class HaricNotBody(BaseModel):
    gizli: bool


ADI_GIRILMEMIS = "adı girilmemiş kullanıcı"


def _kim_adi(conn, uid: int) -> str:
    """Tur 63-K Ş1: çıkarmanın / not gizlemenin `kim`i alıcıya gider — görünen ad; boşsa KULLANICI ADI (giriş kimliği)
    değil nötr metin (Rapor 1/3 EK: sahibin kullanıcı adı alıcıya dönmez)."""
    r = conn.execute("SELECT NULLIF(TRIM(display_name), '') FROM main.users WHERE id = ?", (uid,)).fetchone()
    return (r[0] if r and r[0] else ADI_GIRILMEMIS)


def _haric_girdisi(conn, body: HaricBody, taban: str, user: dict) -> List[dict]:
    """Gövde → yeni çıkarma satırları (doğrulanmış; hedef OKUYANIN kapsamında görünmeli, aksi 404). Düzey satırı izler
    (S2=C): raporun taban düzeyi; kalem her raporda (ürün raporunda tek sipariş satırı — Mesaj 41 Filtre kağıdı)."""
    if taban not in HT.TABAN_DUZEYI:
        raise HTTPException(400, "Bu rapor tabanında satır çıkarılmaz (ürün, kalem, tedarikçi ve sipariş tabanında)")
    if body.duzey not in (HT.TABAN_DUZEYI[taban], "kalem"):
        raise HTTPException(400, f"Düzey satırı izler: bu raporda {HT.DUZEY_ADI[HT.TABAN_DUZEYI[taban]]} ya da kalem")
    if body.kapsam not in ("rapor", "kural"):
        raise HTTPException(400, "Kapsam: rapor (Yalnız bu rapor) ya da kural (Kalıcı kural)")
    if body.kapsam == "kural" and body.duzey not in HT.KURAL_DUZEYLERI:
        raise HTTPException(400, "Tedarikçi ve sipariş satırına kalıcı kural kurulmaz (fazla kaba) — Yalnız bu rapor "
                                 "seçin; kalıcı kural yalnız ürün ya da kalem için")
    neden, aciklama = HT.neden_dogrula(body.neden), HT.aciklama_dogrula(body.aciklama)
    zaman, kim = HT.simdi(), _kim_adi(conn, user["id"])
    out = []
    for h in HT.hedefler_dogrula(body.hedefler):
        b = HT.hedef_bilgisi(conn, body.duzey, h)
        if b is None:
            raise HTTPException(404, "Kayıt bulunamadı")
        out.append({"id": HT.yeni_kimlik(), "duzey": body.duzey, "hedef": h, "ad": b["ad"][:HT.AD_EN_COK],
                    "neden": neden, "aciklama": aciklama, "kim": kim, "kim_id": user["id"], "zaman": zaman,
                    "_kod": b["kod"], "_firma": b["firma_id"]})
    return out


def _temiz(s: dict) -> dict:
    return {k: v for k, v in s.items() if not k.startswith("_")}


def _mukerrer(mevcut: List[dict], yeni: List[dict]) -> None:
    var = {(s["duzey"], s["hedef"]) for s in mevcut}
    if any((s["duzey"], s["hedef"]) in var for s in yeni):
        raise HTTPException(409, "Bu satır bu rapordan zaten çıkarılmış")
    if len(mevcut) + len(yeni) > HT.HARIC_EN_COK:
        raise HTTPException(400, f"Bir raporda en çok {HT.HARIC_EN_COK} çıkarma")


def _ne_gider(s: dict, etki: Optional[dict]) -> str:
    """Diyalogun "ne gider" cümlesi: "E-PAL palet ürününün bu rapordaki 64 kalemi"."""
    n = (etki or {}).get("kalem")
    ek = {"urun": "ürününün", "tedarikci": "tedarikçisinin", "siparis": "siparişinin", "kalem": "satırının"}[s["duzey"]]
    return f"{s['ad']} {ek} bu rapordaki {n if n is not None else 'veri yok'} kalemi"


def _onizleme_yaniti(conn, t: dict, acik, yeni: List[dict]) -> dict:
    blok = R.haric_ozeti(conn, t, acik, ek_rapor=[_temiz(s) for s in yeni])
    ids = {s["id"] for s in yeni}
    satirlar = (blok or {}).get("satirlar") or []
    for s in satirlar:
        s["yeni"] = s["id"] in ids
    gidenler = [{"id": s["id"], "ne_gider": _ne_gider(s, next((x["etki"] for x in satirlar if x["id"] == s["id"]), None))}
                for s in yeni]
    return {"kaydedilmedi": True, "gidenler": gidenler, "haric": blok}


def _kurallari_yaz(conn, request, user, yeni: List[dict], firma_id: Optional[int], kaynak: str) -> List[int]:
    """Kalıcı kural(lar) — yalnız yönetici; aynı hedef + kapsamda etkin kural varsa 409. Fail-closed denetim."""
    if not _yonetici_rolu(user):
        raise HTTPException(403, HARIC_KURAL_YONETICI)
    if firma_id is not None and conn.execute("SELECT 1 FROM main.companies WHERE id = ?", (firma_id,)).fetchone() is None:
        raise HTTPException(404, "Firma bulunamadı")
    ids = []
    with yonetim_denetimi(request, "haric_kural_ekle", user=user,
                          detail={"kaynak": kaynak, "duzey": yeni[0]["duzey"], "hedef": [s["hedef"] for s in yeni],
                                  "neden": yeni[0]["neden"], "firma_id": firma_id}) as kayit:
        for s in yeni:
            firma = s["_firma"] if s["duzey"] == "kalem" else firma_id
            try:
                cur = conn.execute(
                    f"INSERT INTO {HT.TABLO}(firma_id, duzey, hedef_id, hedef_ad, hedef_kod, neden, aciklama, etki_alani, "
                    "olusturan_id, olusturan, olusturma) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (firma, s["duzey"], s["hedef"], s["ad"], s["_kod"], s["neden"], s["aciklama"], HT.ETKI_ALANI,
                     user["id"], s["kim"], s["zaman"]))
            except Exception as e:
                conn.rollback()
                if "UNIQUE" in str(e):
                    raise HTTPException(409, "Bu hedef için etkin kalıcı kural zaten var")
                raise
            ids.append(cur.lastrowid)
        conn.commit()
        kayit.target = ",".join(str(i) for i in ids)
    return ids


@router.post("/{rapor_id}/haric/onizleme")
def haric_onizleme(rapor_id: int, body: HaricBody, user: dict = Depends(_izleyici_degil)):
    """Etki önizlemesi (KAYDETMEZ): önce → sonra (tutar, kalem, sipariş, ağırlık, miktar, raporun ölçüleri) + satır etkileri."""
    conn = get_db()
    try:
        acik = _acik(user)
        r = _gorunur(conn, rapor_id, user["id"])
        neden = _cikarma_engeli(user, acik, r["user_id"] == user["id"])
        if neden:
            raise HTTPException(403, neden)
        if r["base"] == HAZIR_TABAN:
            raise HTTPException(400, HARIC_HAZIR_KAYDI)
        t, _, _, _ = _hazirla(conn, None, rapor_id, user["id"], acik)
        yeni = _haric_girdisi(conn, body, t["taban"], user)
        if body.kapsam == "kural" and not _yonetici_rolu(user):
            raise HTTPException(403, HARIC_KURAL_YONETICI)
        _rapordaki(conn, t, yeni)
        _mukerrer(((t.get("haric") or {}).get("satirlar") or []), yeni)
        return _onizleme_yaniti(conn, t, acik, yeni)
    finally:
        conn.close()


@router.post("/{rapor_id}/haric")
def haric_ekle(rapor_id: int, body: HaricBody, request: Request, user: dict = Depends(_izleyici_degil)):
    """Rapordan çıkar. kapsam=rapor → tanıma yazılır (paylaşım/zamanlama/gelen kutusunda tanımla gider); kapsam=kural →
    kalıcı kural (yalnız yönetici; tüm analiz ve raporlarda). Dönen: {rapor_id, eklenen | kural_id}; sonuç için calistir."""
    conn = get_db()
    try:
        acik = _acik(user)
        r = _gorunur(conn, rapor_id, user["id"])
        neden = _cikarma_engeli(user, acik, r["user_id"] == user["id"])
        if neden:
            raise HTTPException(403, neden)
        if r["base"] == HAZIR_TABAN:
            raise HTTPException(400, HARIC_HAZIR_KAYDI)
        t, _, _, _ = _hazirla(conn, None, rapor_id, user["id"], acik)
        yeni = _haric_girdisi(conn, body, t["taban"], user)
        _rapordaki(conn, t, yeni)
        if body.kapsam == "kural":
            ids = _kurallari_yaz(conn, request, user, yeni, body.firma_id, f"rapor:{rapor_id}")
            return {"rapor_id": rapor_id, "kural_id": ids, "kapsam": HT.KAPSAM_KURAL}
        _mukerrer((_sakli_haric(r["definition"]) or {}).get("satirlar") or [], yeni)     # erken 409 (denetimsiz)
        with yonetim_denetimi(request, "rapor_haric_ekle", user=user, target=str(rapor_id),
                              detail={"duzey": body.duzey, "hedef": [s["hedef"] for s in yeni], "neden": body.neden,
                                      "sahibin_raporu": r["user_id"] == user["id"]}):
            with _tanim_kilidi(conn, rapor_id) as ham:                  # F3 B3: taze tanım, yazma kilidi altında
                h = dict(_sakli_haric(ham) or {"satirlar": [], "not_gizli": False})
                _mukerrer(h.get("satirlar") or [], yeni)
                h["satirlar"] = list(h.get("satirlar") or []) + [_temiz(s) for s in yeni]
                HT.tanim_haric_dogrula(h)
                _tanim_yaz(conn, rapor_id, ham, h)
        return {"rapor_id": rapor_id, "eklenen": [s["id"] for s in yeni], "kapsam": HT.KAPSAM_RAPOR,
                "adet": len(h["satirlar"])}
    finally:
        conn.close()


@router.post("/{rapor_id}/haric/{haric_id}/geri-al")
def haric_geri_al(rapor_id: int, haric_id: str, request: Request, user: dict = Depends(_izleyici_degil)):
    """Yalnız bu rapor çıkarmasını geri al (kalıcı kural Ayarlar'dan geri alınır). Toplamlar bir sonraki çalıştırmada döner."""
    conn = get_db()
    try:
        acik = _acik(user)
        r = _gorunur(conn, rapor_id, user["id"])
        neden = _cikarma_engeli(user, acik, r["user_id"] == user["id"])
        if neden:
            raise HTTPException(403, neden)
        if haric_id.startswith("kural-"):
            raise HTTPException(400, "Kalıcı kural Ayarlar › Hesap kuralları › Hariç tutma'dan geri alınır")
        def _bul(h):
            return next((s for s in (h.get("satirlar") or []) if isinstance(s, dict) and s.get("id") == haric_id), None)
        giden = _bul(_sakli_haric(r["definition"]) or {})
        if giden is None:
            raise HTTPException(404, "Çıkarma bulunamadı")
        with yonetim_denetimi(request, "rapor_haric_geri_al", user=user, target=str(rapor_id),
                              detail={"duzey": giden.get("duzey"), "hedef": giden.get("hedef"),
                                      "sahibin_raporu": r["user_id"] == user["id"]}):
            with _tanim_kilidi(conn, rapor_id) as ham:                  # F3 B3: taze tanım, yazma kilidi altında
                h = _sakli_haric(ham) or {}
                giden = _bul(h)
                if giden is None:                                        # arada başka istek geri aldı
                    raise HTTPException(404, "Çıkarma bulunamadı")
                h = {**h, "satirlar": [s for s in (h.get("satirlar") or []) if s is not giden]}
                _tanim_yaz(conn, rapor_id, ham, h)
        return {"rapor_id": rapor_id, "geri_alinan": haric_id, "adet": len(h["satirlar"])}
    finally:
        conn.close()


@router.put("/{rapor_id}/haric/not")
def haric_not(rapor_id: int, body: HaricNotBody, request: Request, user: dict = Depends(_izleyici_degil)):
    """Notu gizle / göster (S3=A): gizlemek çıkarmayı GERİ ALMAZ; rozet ve kayıt sayısı herkese kalır."""
    conn = get_db()
    try:
        r = _gorunur(conn, rapor_id, user["id"])
        if user.get("onizleme_profil_id") is not None or not (r["user_id"] == user["id"] or _yonetici_rolu(user)):
            raise HTTPException(403, HARIC_NOT_YETKI)
        if r["base"] == HAZIR_TABAN:
            raise HTTPException(400, HARIC_HAZIR_KAYDI)
        gizleyen = _kim_adi(conn, user["id"]) if body.gizli else None
        with yonetim_denetimi(request, "rapor_haric_not", user=user, target=str(rapor_id),
                              detail={"gizli": body.gizli}):
            with _tanim_kilidi(conn, rapor_id) as ham:                  # F3 B3: taze tanım, yazma kilidi altında
                h = dict(_sakli_haric(ham) or {"satirlar": [], "not_gizli": False})
                h["not_gizli"] = body.gizli
                h["not_gizleyen"] = gizleyen
                h["not_zaman"] = HT.simdi() if body.gizli else None
                h = {k: v for k, v in h.items() if v is not None}
                _tanim_yaz(conn, rapor_id, ham, h)
        return {"rapor_id": rapor_id, "not_gizli": body.gizli}
    finally:
        conn.close()


def _hazir_tanimi(conn, hazir_id: str, body: HazirHaricBody, acik) -> dict:
    """Hazır raporun "Kendin kur" motor tanımı + istekteki kapsam (yıl/firma/alan süzgeci/dönem) → doğrulanmış tanım.
    Motor tanımı olmayan hazır rapor (kaynak ekran ucu hesaplar) satır çıkaramaz — gerekçesi söylenir."""
    r = H.RAPOR.get(hazir_id)
    if r is None:
        raise HTTPException(404, "Rapor bulunamadı")
    H.kapi(r, acik)
    if not r.motor:
        raise HTTPException(400, "Bu hazır raporda satır çıkarılamaz — kendin-kur tanımı yok"
                            + (f" ({r.motor_yok})" if r.motor_yok else ""))
    return R.denetle(conn, hazir_motor_tanimi(r, body.year, body.company_id, body.f, body.bas, body.bit), acik)


def hazir_motor_tanimi(r, year, company_id, f, bas=None, bit=None) -> dict:
    """Hazır raporun motor tanımı + kapsam (yıl / firma / alan süzgeci / dönem) — çıkarma kopyasının çalıştıracağı tanım
    (Tur 63-H EK-H3: eşdeğerlik testi de BU tanımı hazır rapor çıktısıyla karşılaştırır)."""
    t = {**r.motor, "suzgec": {"firma": company_id or None, "yil": year, "f": list(f or [])}}
    if bas or bit:
        ar = aralik_coz(bas, bit)
        t["donem"] = {"bas": ar[0], "bit": ar[1]}
        t["suzgec"]["yil"] = None
    return t


@router.post("/hazir/{hazir_id}/haric/onizleme")
def hazir_haric_onizleme(hazir_id: str, body: HazirHaricBody, user: dict = Depends(_izleyici_degil)):
    conn = get_db()
    try:
        acik = _acik(user)
        neden = _cikarma_engeli(user, acik, True)
        if neden:
            raise HTTPException(403, neden)
        t = _hazir_tanimi(conn, hazir_id, body, acik)
        yeni = _haric_girdisi(conn, body, t["taban"], user)
        if body.kapsam == "kural" and not _yonetici_rolu(user):
            raise HTTPException(403, HARIC_KURAL_YONETICI)
        _rapordaki(conn, t, yeni)
        out = _onizleme_yaniti(conn, t, acik, yeni)
        out["kopya_gerekir"] = body.kapsam == "rapor"
        return out
    finally:
        conn.close()


@router.post("/hazir/{hazir_id}/haric")
def hazir_haric_ekle(hazir_id: str, body: HazirHaricBody, request: Request, user: dict = Depends(_izleyici_degil)):
    """Hazır rapora ilk çıkarma: hazır rapor HERKES için değişmez — tanımın kopyası (motor tanımı + kapsam + çıkarma)
    kullanıcının Raporlarım'ına `ad` ile kaydedilir. kapsam=kural: kopya yok, kalıcı kural (yalnız yönetici)."""
    conn = get_db()
    try:
        acik = _acik(user)
        neden = _cikarma_engeli(user, acik, True)
        if neden:
            raise HTTPException(403, neden)
        t = _hazir_tanimi(conn, hazir_id, body, acik)
        yeni = _haric_girdisi(conn, body, t["taban"], user)
        _rapordaki(conn, t, yeni)
        if body.kapsam == "kural":
            ids = _kurallari_yaz(conn, request, user, yeni, body.firma_id, f"hazir:{hazir_id}")
            return {"rapor_id": None, "kural_id": ids, "kapsam": HT.KAPSAM_KURAL}
        try:
            ad = _ad(body.rapor_adi or "")
        except ValueError as e:
            raise HTTPException(400, f"Rapor adı: {e}")
        t["haric"] = {"satirlar": [_temiz(s) for s in yeni], "not_gizli": False}
        HT.tanim_haric_dogrula(t["haric"])
        s = _saklama(conn, t)
        with yonetim_denetimi(request, "rapor_haric_ekle", user=user, target=f"hazir:{hazir_id}",
                              detail={"duzey": body.duzey, "hedef": [x["hedef"] for x in yeni], "neden": body.neden,
                                      "kopya": True}) as kayit:
            try:
                cur = conn.execute("INSERT INTO main.saved_reports(user_id, name, base, definition, shared) "
                                   "VALUES (?,?,?,?,0)", (user["id"], ad, t["taban"], s))
            except Exception as e:
                if "UNIQUE" in str(e):
                    raise HTTPException(409, "Aynı adla bir raporunuz var")
                raise
            conn.commit()
            kayit.target = str(cur.lastrowid)
            kayit.detail["hazir_id"] = hazir_id
        return {"rapor_id": cur.lastrowid, "eklenen": [x["id"] for x in yeni], "kapsam": HT.KAPSAM_RAPOR,
                "kopya": True, "rapor_adi": ad}
    finally:
        conn.close()
