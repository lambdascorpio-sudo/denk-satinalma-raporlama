"""Mesaj 30 — tablo sütun kataloğu, değer listesi ve tablo görünümü varsayılanı.

  GET /api/tablolar/{tablo}/sutunlar            sütun kataloğu (gruplar + sütunlar; veri_yok veriden)
  GET /api/tablolar/{tablo}/degerler            bir sütunun değer listesi (Süzgeç + DİĞER tf'ler uygulanmış)
  GET /api/tablolar/{tablo}/varsayilan-gorunum  kişisel varsayılan görünüm, yoksa profilin varsayılanı
  PUT /api/tablolar/{tablo}/profil-varsayilan   (yönetici) bir profil için varsayılan görünüm

Yetki: router `_auth` ile bağlıdır (oturum + ekran kapısı + firma kapsamı + alan süzgeci). Uç eşlemesi Kayıtlar
ekranlarından biri; TABLONUN kendi ekranı (tablo_filtre.TABLO_EKRANI) kapalıysa 404 (yetki = yokluk: katalog yok).
Satır kümeleri liste uçlarının yardımcılarından gelir (kopya sorgu yok) ve gölge görünümlü bağlantıyla okunur.
"""
import json
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.auth import etkin_yetki, get_current_user, okuyan_uid, require_admin
from app.database import get_db
from app.services.analytics.icgoru import veri_disi_yazim
from app.filters import aktif_secim, aralik_coz
from app.services import tablo_filtre as TF

router = APIRouter()


def _tablo(tablo: str, user) -> str:
    if tablo not in TF.TABLOLAR:
        raise HTTPException(404, "Tablo bulunamadı")
    if TF.TABLO_EKRANI[tablo] not in etkin_yetki(user).acik:
        raise HTTPException(404, "Tablo bulunamadı")
    if tablo in TF.YONETICI_TABLOLARI:      # Z4: yönetici tablosu — uç require_admin; değilse YOK (403 değil 404)
        try:
            require_admin(user)
        except HTTPException:
            raise HTTPException(404, "Tablo bulunamadı")
    return tablo


def kume(conn, tablo: str, kosullar, haric: Optional[str] = None, year=None, company_id=None, ek=None,
         currency: Optional[str] = None, denetim_suz=None, aralik=None):
    """Tablonun Süzgeç'teki satır kümesi + tablo filtresi (haric sütunu hariç).
    ("sql", (önek, FROM ifadesi `… t`, parametreler)) ya da ("py", satırlar).
    Ekranın tablo DIŞI süzgeci de uygulanır (DENETIM-FILTRE B5): tasarruf `currency` (/api/quotes/savings ile aynı),
    denetim `denetim_suz` = settings_.denetim_where çıktısı (/api/settings/denetim ile aynı WHERE); ürünler `aralik`
    (Tur 39 U2 tarih aralığı, /api/products/ ile aynı: yıl yerine)."""
    if tablo == "kalemler":
        from app.routers.orders import kalem_ek_anahtarlari, kalem_sorgusu
        cte, p = kalem_sorgusu(conn, year, company_id, tf=kosullar, tf_haric=haric,
                               ek=ek or kalem_ek_anahtarlari(kosullar, haric))
        return "sql", (cte, "k t", p)
    tfs, tfp = TF.tf_sql(kosullar, "t", haric)
    if tablo == "denetim":      # Ayarlar › Denetim kaydı: /api/settings/denetim ile AYNI kaynak (firma verisi değil)
        from app.routers.settings_ import denetim_kaynagi
        w, wp = denetim_suz or ("", [])
        return "sql", ("", f"{denetim_kaynagi(w)} t WHERE 1=1{tfs}", list(wp) + tfp)
    if tablo == "siparisler":
        from app.routers.orders import orders_where, siparis_kaynagi
        where, params = orders_where(company_id, year=year, secim=aktif_secim())
        return "sql", ("", f"({siparis_kaynagi(conn, where)}) t WHERE 1=1{tfs}", list(params) + tfp)
    if tablo == "tedarikciler":
        from app.filters import kalem_suzgec_sql
        from app.routers.suppliers import siparis_suzgeci, suppliers_query, suppliers_where
        suzgec = siparis_suzgeci(year, company_id)
        where, params = suppliers_where(suzgec=suzgec)
        po_flt, po_params = suzgec if suzgec is not None else ("", [])
        oi_flt, oi_params = kalem_suzgec_sql() if suzgec is not None else ("", [])
        return "sql", ("", f"({suppliers_query(where, None, None, po_flt, oi_flt)}) t WHERE 1=1{tfs}",
                       list(po_params) + list(oi_params) + list(params) + tfp)
    if tablo == "talepler":
        from app.routers.talepler import talep_kaynagi
        src, sp = talep_kaynagi(conn, year, company_id, tesis_suzgeci=True)
        return "sql", ("", f"{src} t WHERE 1=1{tfs}", sp + tfp)
    if tablo == "urunler":
        from app.filters import secimde_suzgecsiz
        from app.routers.products import suz_ve_sirala, urun_listesi, urun_serbest_alanlari
        y, c = secimde_suzgecsiz(year, company_id)
        rows, _ = suz_ve_sirala(urun_listesi(conn, y, c, aralik), None, conn=conn, year=y, company_id=c, aralik=aralik)
        return "py", TF.tf_python(urun_serbest_alanlari(conn, rows), kosullar, haric)
    from app.routers.quotes import compute_comparisons
    from app.auth import kapsam_disi_durumu
    if kapsam_disi_durumu("teklif") is not None:
        return "py", []
    if tablo == "tasarruf":     # Teklifler › Tasarruf fırsatı: /api/quotes/savings ile AYNI hesap (kopya sorgu yok)
        from app.services.analytics.tasarruf import tasarruf
        return "py", TF.tf_python(tasarruf(conn, year, company_id, currency, None)["rows"], kosullar, haric)
    groups, _ = compute_comparisons(conn, year, company_id, None)
    return "py", TF.tf_python(groups, kosullar, haric)


def _sql_secim(on: str, from_: str, alan_sql: str) -> str:
    if on and from_.startswith("k t"):
        return f"{on} SELECT {alan_sql} FROM {from_}"
    return f"SELECT {alan_sql} FROM {from_}"


def _veri_yok(conn, tablo: str, sutunlar: List[TF.Sutun], denetim_suz=None) -> List[str]:
    """Görünür kümede (tablo filtresiz, yetkiyle; denetimde ekranın eski süzgeciyle) hiç dolu değeri olmayan sütunlar."""
    tur, k = kume(conn, tablo, (), ek="hepsi", denetim_suz=denetim_suz)
    if tur == "py":
        return [s.anahtar for s in sutunlar
                if not any(TF.normal(s.tur, r.get(s.anahtar)) is not None for r in k)]
    on, from_, p = k
    sutunlar = [s for s in sutunlar if s.kaynakta]
    parca = ", ".join(f"COUNT(NULLIF(TRIM(CAST(t.{TF._q(s.anahtar)} AS TEXT)), ''))" for s in sutunlar)
    r = conn.execute(_sql_secim(on, from_, parca), p).fetchone()
    return [s.anahtar for s, n in zip(sutunlar, r) if not n]


def _denetim_suz(tablo: str, eylem, kullanici, basarili, baslangic, bitis, sonuc=None):
    if tablo != "denetim":
        return None
    from app.routers.settings_ import denetim_where
    return denetim_where(eylem, kullanici, basarili, baslangic, bitis, sonuc)


@router.get("/{tablo}/sutunlar")
def sutunlar(tablo: str, eylem: Optional[str] = None, kullanici: Optional[str] = None,
             basarili: Optional[bool] = None, baslangic: Optional[str] = None, bitis: Optional[str] = None,
             sonuc: Optional[Literal["basarili", "basarisiz", "tamamlanmadi"]] = None,
             user=Depends(get_current_user)):
    """Sütun kataloğu: standart + serbest alanlar (`alan:<anahtar>`, dosyadaki başlık adıyla) + hesaplananlar.
    `veri_yok`: görünür veride hiç dolu değeri yok (huni soluk, filtrelenmez). Denetim: eylem/kullanici/basarili/
    baslangic/bitis = /api/settings/denetim'in eski süzgeci (aynı WHERE); diğer tablolarda yok sayılır."""
    _tablo(tablo, user)
    conn = get_db()
    try:
        kat = TF.katalog(conn, tablo)
        vy = _veri_yok(conn, tablo, kat, _denetim_suz(tablo, eylem, kullanici, basarili, baslangic, bitis, sonuc))
    finally:
        conn.close()
    out = TF.katalog_json(tablo, kat, vy)
    out["kural"] = {"para": TF.KURAL_PARA, "tarih": TF.KURAL_TARIH, "metin": TF.KURAL_METIN}
    return out


@router.get("/{tablo}/degerler")
def degerler(tablo: str, sutun: str = Query(..., max_length=80), ara: Optional[str] = Query(None, max_length=200),
             tf: Optional[List[str]] = Query(None), year: Optional[int] = None, company_id: Optional[int] = None,
             currency: Optional[str] = None, eylem: Optional[str] = None, kullanici: Optional[str] = None,
             basarili: Optional[bool] = None, baslangic: Optional[str] = None, bitis: Optional[str] = None,
             bas: Optional[str] = Query(None, max_length=10), bit: Optional[str] = Query(None, max_length=10),
             sonuc: Optional[Literal["basarili", "basarisiz", "tamamlanmadi"]] = None,
             user=Depends(get_current_user)):
    """Sütunun değer listesi: en sık önce, ≤200; sayılar Süzgeç (yıl/firma/alan süzgeci) + DİĞER tablo filtreleri
    uygulanmış (kendi sütunu hariç). Sayı/para sütununda aralık bilgisi (min/max/çeyrekler/eşikler).
    Ekranın tablo dışı süzgeci (B5): tasarruf `currency` (/api/quotes/savings ile aynı); denetim eylem/kullanici/
    basarili/baslangic/bitis (/api/settings/denetim ile aynı WHERE); ürünler `bas`/`bit` tarih aralığı (Tur 39 U2,
    /api/products/ ile aynı; geçersizi 400). Başka tabloda yok sayılır."""
    _tablo(tablo, user)
    aralik = aralik_coz(bas, bit)
    conn = get_db()
    try:
        kat, kosullar = TF.istek_kosullari(conn, tablo, tf, company_id, sutunlar=sutun)
        s = kat.get(sutun)
        if s is None or not s.filtrelenir:
            raise HTTPException(400, "Sütun bilinmiyor ya da filtrelenmez")
        tur, k = kume(conn, tablo, kosullar, sutun, year, company_id,
                      currency=currency if tablo == "tasarruf" else None,
                      denetim_suz=_denetim_suz(tablo, eylem, kullanici, basarili, baslangic, bitis, sonuc),
                      aralik=aralik if tablo == "urunler" else None)
        if tur == "py":
            ciftler = [(r.get(s.anahtar), r.get(s.kur_yok) if s.kur_yok else None) for r in k]
        else:
            on, from_, p = k
            ky = f"t.{TF._q(s.kur_yok)}" if s.kur_yok else "NULL"
            ciftler = [(r[0], r[1]) for r in conn.execute(_sql_secim(on, from_, f"t.{TF._q(s.anahtar)}, {ky}"), p)]
    finally:
        conn.close()
    out = TF.deger_listesi(s, ciftler, ara)
    out["sutun"] = sutun
    return out


class GorunumKapsami:
    """Başkasının görünümünü OKUYANIN kapsamıyla ayıklamak için istek ömürlü önbellek (DENETIM-A B1 + B3).
    Tablo başına: okuyanın kataloğu (yalnız kullanılan serbest alanların türü veriden) + değer denetimli sütunların
    görünür değer kümeleri — TEK küme sorgusuyla (koşul başına tam sorgu yok). `hazirla` ile görünümler önceden
    taranırsa tablo başına bir sorgu; taranmayan sütun istenirse yalnız eksikler için bir sorgu daha."""

    def __init__(self, conn):
        self.conn = conn
        self._kat: dict = {}          # tablo → (tür çıkarılan anahtarlar, katalog)
        self._deger: dict = {}        # (tablo, anahtar) → (kova kümesi, esit kümesi)
        self._bekleyen: dict = {}     # tablo → önceden taranan tf'ler (değer sorgusu ilk ihtiyaçta, toplu)

    def katalog(self, tablo: str, ham=()) -> dict:
        gerek = TF.kullanilan(list(ham) + self._bekleyen.get(tablo, []))
        var = self._kat.get(tablo)
        if var is None or not gerek <= var[0]:
            anahtarlar = gerek | (var[0] if var else set())
            self._kat[tablo] = (anahtarlar, TF.katalog_sozluk(self.conn, tablo, anahtarlar))
        return self._kat[tablo][1]

    def hazirla(self, tablo: str, ham) -> None:
        self._bekleyen.setdefault(tablo, []).extend(h for h in ham if isinstance(h, str))

    def _yukle(self, tablo: str, kat: dict, anahtarlar: set) -> None:
        eksik = sorted(a for a in anahtarlar if a in kat and (tablo, a) not in self._deger)
        if not eksik:
            return
        tur, k = kume(self.conn, tablo, (), ek=set(eksik))
        if tur == "py":
            sutunlar = {a: [r.get(a) for r in k] for a in eksik}
        else:
            on, from_, p = k
            kaynakta = [a for a in eksik if kat[a].kaynakta]
            sutunlar = {a: [] for a in eksik}
            if kaynakta:    # sütun başına DISTINCT, tek sorguda (21 bin satırı Python'a taşımaz)
                if on:
                    sql = on + " " + " UNION ALL ".join(
                        f"SELECT {i}, x FROM (SELECT DISTINCT t.{TF._q(a)} AS x FROM {from_})"
                        for i, a in enumerate(kaynakta))
                else:
                    sql = (f"WITH t AS (SELECT * FROM {from_}) " + " UNION ALL ".join(
                        f"SELECT {i}, x FROM (SELECT DISTINCT t.{TF._q(a)} AS x FROM t)"
                        for i, a in enumerate(kaynakta)))
                for i, v in self.conn.execute(sql, p):
                    sutunlar[kaynakta[i]].append(v)
        for a, vs in sutunlar.items():
            self._deger[(tablo, a)] = TF.gorunur_degerler(kat, a, vs)

    def ayikla(self, tablo: str, ham) -> tuple:
        """tf listesi → (okuyanın kapsamında kalan tf, düşen sayısı)."""
        ham = [h for h in ham if isinstance(h, str)]
        kat = self.katalog(tablo, ham)
        gerek = {a for h in ham + self._bekleyen.get(tablo, []) if (a := TF.deger_gerekir(kat, h))}
        if any((tablo, a) not in self._deger for a in gerek):
            self._yukle(tablo, kat, gerek)
        return TF.gorunum_tf_ayikla(kat, ham, lambda a: self._deger.get((tablo, a), (set(), set())))


@router.get("/{tablo}/varsayilan-gorunum")
def varsayilan_gorunum(tablo: str, user=Depends(get_current_user)):
    """Açılışta uygulanacak görünüm: kişisel varsayılan (kendi görünümüm, varsayilan=true), yoksa profilimin
    yönetici tarafından atanmış varsayılanı, yoksa null. Başkasının görünümü OKUYANIN kapsamıyla ayıklanır."""
    from app.routers.views import _SEC, _satir, ekran_adi
    _tablo(tablo, user)
    ekran = ekran_adi(tablo)
    uid = okuyan_uid(user)          # Tur 60-B2: kişi önizlemesinde kişinin kişisel varsayılanı
    conn = get_db()
    try:
        for r in conn.execute(f"{_SEC} WHERE v.user_id = ? AND v.screen = ? ORDER BY v.updated_at DESC, v.id DESC",
                              (uid, ekran)).fetchall():
            if _durum(r["state"]).get("varsayilan") is True:
                return {"kaynak": "kisisel", "gorunum": _satir(conn, r, uid), "dropped": 0}
        pid = etkin_yetki(user).profil_id
        for r in conn.execute(f"{_SEC} WHERE v.screen = ? ORDER BY v.updated_at DESC, v.id DESC", (ekran,)).fetchall():
            if pid is not None and pid in (_durum(r["state"]).get("pv") or []):
                g = _satir(conn, r, uid)
                return {"kaynak": "profil", "gorunum": g, "dropped": g["dropped"]}
    finally:
        conn.close()
    return {"kaynak": None, "gorunum": None, "dropped": 0}


def _durum(ham) -> dict:
    try:
        d = json.loads(ham)
    except (TypeError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


class ProfilVarsayilan(BaseModel):
    profil_id: int = Field(..., ge=1)
    gorunum_id: Optional[int] = Field(None, ge=1)


@router.put("/{tablo}/profil-varsayilan")
def profil_varsayilan(tablo: str, body: ProfilVarsayilan, user=Depends(require_admin)):
    """Yönetici: profil için tablo varsayılan görünümü (m30 açık soru 3 — KAPI cevabı). Görünüm yöneticinin KENDİ
    görünümü olmalı; profil başına tablo başına tek varsayılan (öncekinden kaldırılır). gorunum_id null = kaldır.
    Görünüm yetki taşımaz: profil üyesi kendi kapsamıyla görür; kapsamında geçmeyen değer koşulu ayıklanır."""
    from app.routers.views import ekran_adi
    if tablo not in TF.TABLOLAR:
        raise HTTPException(404, "Tablo bulunamadı")
    ekran = ekran_adi(tablo)
    conn = get_db()
    try:
        if not conn.execute("SELECT 1 FROM access_profiles WHERE id = ?", (body.profil_id,)).fetchone():
            raise HTTPException(404, "Profil bulunamadı")
        if body.gorunum_id is not None and not conn.execute(
                "SELECT 1 FROM saved_views WHERE id = ? AND user_id = ? AND screen = ?",
                (body.gorunum_id, user["id"], ekran)).fetchone():
            raise HTTPException(404, "Görünüm bulunamadı")
        # Tur 63-C: görünüm kaydı analiz girdisi değil — içgörü önbelleği düşmez (T17G)
        with veri_disi_yazim(conn):
            for r in conn.execute("SELECT id, state FROM saved_views WHERE screen = ?", (ekran,)).fetchall():
                d = _durum(r["state"])
                pv = [p for p in (d.get("pv") or []) if isinstance(p, int) and p != body.profil_id]
                if r["id"] == body.gorunum_id:
                    pv.append(body.profil_id)
                if pv != (d.get("pv") or []):
                    d["pv"] = pv
                    conn.execute("UPDATE saved_views SET state = ? WHERE id = ?",
                                 (json.dumps(d, ensure_ascii=False, separators=(",", ":")), r["id"]))
            conn.commit()
    finally:
        conn.close()
    return {"ok": True, "tablo": tablo, "profil_id": body.profil_id, "gorunum_id": body.gorunum_id}
