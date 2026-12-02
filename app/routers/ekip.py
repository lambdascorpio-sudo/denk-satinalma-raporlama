"""Ekip uçları (Tur 31-A · Mesaj 21) — sözleşme: docs/EKIP-API.md. Hesap: app/services/ekip/hesap.py (tek hesap).

Yetki: router `_auth_secim` bağımlılıklarıyla (oturum + firma kapsamı + alan süzgeci + seçim) bağlanır; başka firmaya
company_id → 403 (auth.firma_kapsami). KVKK: kişi bazlı veri yalnız yetki profilinde "Kişi bazlı veriyi görebilir"
(`ekip.kisi`, Tur 32-A; eskiden ayar `kisi_izinli_roller`) açık kullanıcıya — yoksa özet ekip toplamlarını döner (kişi listesi boş + kilit notu), kişi ucu 403. Kişi eşleme ve ayar
yazma yönetici ucudur (tüm firmaların kimlik yapılandırması)."""
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_serializer

from app.auth import etkin_yetki, get_current_user, require_admin, tanimlar_yetkisi, yonetim_denetimi
from app.database import get_db
from app.services.analytics import metrikler as M
from app.services.ekip import ayar as A
from app.services.ekip import hesap as H
from app.services.ekip import kisi as K

router = APIRouter()
Rol = Literal["satinalmaci", "talepci", "onayci"]
KISI_IZNI_YOK = "Kişi bazlı veriyi görme izniniz yok"


# ─── Yanıt şemaları (OpenAPI → web/src/api/schema.d.ts) ─────────────────────────────────────────────────────────────

class EkipAyar(BaseModel):
    az_veri_esik: int
    ekip_esik: int
    portfoy_fark_pct: float
    toplu_onay_adet: int
    yavas_gun: int
    yavas_tutar_mn_tl: float
    mukerrer_gun: int


class KpiTanim(BaseModel):
    anahtar: str
    ad: str
    birim: str
    tanim: str
    gerekli_alan: Optional[str] = None
    durum: Literal["hesaplandi", "veri_yok", "hesaplanmiyor"]


class KapsamDisi(BaseModel):
    tur: str
    neden: str


class RolKapsami(BaseModel):
    alan: str
    birim: str
    toplam: int
    dolu: int
    oran_pct: Optional[float] = None
    tutar_oran_pct: Optional[float] = None
    ayristirilamadi: Optional[int] = None
    negatif_sure: Optional[int] = None
    onceki_onaysiz: Optional[int] = None
    siparis_tarihsiz: Optional[int] = None
    bekleyen_kademe: Optional[int] = None
    kapsam_disi: Optional[KapsamDisi] = None
    aykiri: Optional[int] = None            # T31C onaycı: aykırı tarih (gelecek) / aykırı uzun süre — süreye girmez
    eski_alandan: Optional[int] = None      # T31C satınalmacı: değeri eski serbest alandan (extra.satinalmaci) gelen


class EkipToplami(BaseModel):
    kisi_sayisi: Optional[int] = None      # RF: alan boşken (veri_var=False) null, 0 değil
    hacim_adet: Optional[int] = None
    hacim_tutar_tl: Optional[float] = None
    medyanlar: Dict[str, Optional[float]]
    medyan_cizgisi: bool
    medyan_kisi: int
    hacim_tanimi: str


class AyNoktasi(BaseModel):
    ay: str
    adet: int
    tutar_tl: Optional[float] = None


class KisiSatiri(BaseModel):
    kisi_id: str
    ad: str
    n: int
    az_veri: bool
    hacim_adet: int
    siparis_adet: Optional[int] = None
    hacim_tutar_tl: Optional[float] = None
    kpi: Dict[str, Optional[float]]
    kpi_n: Dict[str, int]
    medyan_konum: Dict[str, Optional[Literal["ust", "alt", "esit"]]]
    sparkline: List[AyNoktasi]
    portfoy_fark_pct: Optional[float] = None
    portfoy_farki: bool
    diger_roller: Dict[str, int]


class BosDurum(BaseModel):
    gerekli_alan: str
    neden: str


class EkipOzeti(BaseModel):
    rol: Rol
    rol_etiket: str
    veri_var: bool
    bos_durum: Optional[BosDurum] = None
    kapsam: RolKapsami
    kapsam_uyari: Optional[str] = None
    kapsam_esik_pct: float
    ekip: EkipToplami
    kpi_tanimlari: List[KpiTanim]
    esikler: EkipAyar
    olasi_tekrar: int
    sparkline_aylari: List[str]
    kisi_izni: bool
    kisiler: List[KisiSatiri]
    kilit_notu: Optional[str] = None
    goodhart: str
    varsayilan_siralama: str
    suzgec_uygulanmadi: List[str] = []      # T31C: bu rolün kayıtlarına uygulanamayan istek süzgeçleri (f, secim)
    suzgec_notu: Optional[str] = None


class KpiKarsilastirma(BaseModel):
    deger: Optional[float] = None
    n: int
    ekip_medyan: Optional[float] = None
    benzer_medyan: Optional[float] = None
    konum: Optional[Literal["ust", "alt", "esit"]] = None


class EkipAyNoktasi(BaseModel):
    """Tur 36-D: ayın ekip medyanı (kapsamdaki, az verili olmayan kişiler); kişi yoksa None."""
    ay: str
    adet: Optional[float] = None
    tutar_tl: Optional[float] = None


class DonguAyNoktasi(BaseModel):
    """Tur 37-A: ayın döngü süresi medyanı (gün) + n = o ayda süresi hesaplanan kayıt; kayıt yoksa gun None (0 değil)."""
    ay: str
    gun: Optional[float] = None
    n: int


class KisiOzetSekmesi(BaseModel):
    kpi: Dict[str, KpiKarsilastirma]
    trend: List[AyNoktasi]
    ekip_trend: List[EkipAyNoktasi] = []
    ekip_trend_neden: Optional[str] = None      # Tur 36-D2: ekip eşiği altında medyan yok → neden (null = medyan var)
    sparkline_aylari: List[str]
    dongu_trend: List[DonguAyNoktasi] = []
    dongu_n: int = 0                            # Tur 37-A: serideki ayların toplam kayıt sayısı (basis)
    dongu_tanim: Optional[str] = None           # Tur 37-A: serinin süre tanımı (rolün kendi tanımı); None = seri yok
    dongu_neden: Optional[str] = None           # Tur 37-A: rol için aylık süre hesaplanamıyorsa neden
    medyan_cizgisi: bool
    hacim_adet: int
    hacim_tutar_tl: Optional[float] = None


class IsSatiri(BaseModel):
    tur: Literal["siparis", "talep"]
    kimlik: int
    no: Optional[str] = None
    tarih: Optional[str] = None
    firma_id: int
    tesis_id: Optional[int] = None
    tesis_durumu: Optional[str] = None
    tesis: Optional[str] = None
    tutar_tl: Optional[float] = None
    tedarikci: Optional[str] = None
    tedarikci_id: Optional[int] = None
    kademe: Optional[int] = None
    gun: Optional[float] = None
    siparise_donustu: Optional[bool] = None


class IslerSekmesi(BaseModel):
    satirlar: List[IsSatiri]
    toplam: int
    sayfa: int
    sayfa_boyu: int


class KademeSuresi(BaseModel):
    kademe: int
    onay: int
    n: int
    medyan_gun: Optional[float] = None
    ortalama_gun: Optional[float] = None


class KademeTesisi(BaseModel):
    """Tur 77: kademe satırının tesis kovası (tek tesisli başlık tesisine, karışık başlık `Karışık`, tesissiz atanmamış)."""
    tesis_id: Optional[int] = None
    tesis: Optional[str] = None
    onay: int
    n: int
    medyan_gun: Optional[float] = None
    ortalama_gun: Optional[float] = None


class OnayKademesi(KademeSuresi):
    tesis_kirilimi: Optional[List[KademeTesisi]] = None

    @model_serializer(mode="wrap")
    def _kapi_kapaliyken_alan_yok(self, isle):
        """Kapı kapalıyken `tesis_kirilimi` üretilmez: yanıtta null da olmaz, alan hiç yoktur."""
        d = isle(self)
        if d.get("tesis_kirilimi") is None:
            d.pop("tesis_kirilimi", None)
        return d


class SurecSekmesi(BaseModel):
    tur: Literal["kademe", "dongu", "istenen_sure"]
    kisi: Optional[List[KademeSuresi]] = None
    ekip: Optional[List[KademeSuresi]] = None
    dagilim: Optional[List[Dict[str, Any]]] = None
    veri_yok: Optional[str] = None


class PortfoyGrubu(BaseModel):
    grup: str
    deger: float
    pay_pct: Optional[float] = None
    ekip_pay_pct: Optional[float] = None


class PortfoyTedarikci(BaseModel):
    tedarikci: str
    tedarikci_id: Optional[int] = None
    tutar_tl: float
    pay_pct: Optional[float] = None


class PortfoySekmesi(BaseModel):
    birim: str
    gruplar: List[PortfoyGrubu]
    tedarikciler: List[PortfoyTedarikci]
    tedarikci_toplam: int = 0
    fark_pct: Optional[float] = None
    esik_pct: float
    portfoy_farki: bool
    benzer_kisi_sayisi: int
    tanim: str


class KisiDetayi(BaseModel):
    kisi_id: str
    bulundu: bool
    rol: Rol
    ad: Optional[str] = None
    yazimlar: List[str]
    roller: Dict[str, int]
    az_veri: Optional[bool] = None
    n: Optional[int] = None
    ozet: Optional[KisiOzetSekmesi] = None
    isler: Optional[IslerSekmesi] = None
    surec: Optional[SurecSekmesi] = None
    portfoy: Optional[PortfoySekmesi] = None
    # Veri tarihi (göreli tarih süzgeçlerinin referansı): tedarikçi ucuyla aynı hesap — firma kapsamına uyar, yıla
    # uymaz (metrikler.ref_date_firma / REF_KURALI). Veri yoksa None.
    reference_date: Optional[str] = None


class UzunBekleyen(BaseModel):
    siparis: int
    tutar_tl: Optional[float] = None
    gun_esik: int
    tutar_esik_mn_tl: float
    istisna: bool
    veri_tarihi: Optional[str] = None


class UzunlukDilimi(BaseModel):
    kademe_sayisi: int
    siparis: int


class OnayZinciri(BaseModel):
    veri_var: bool = True                  # RF: onay bilgisi yok / çözümlenemedi → False + bos_durum (açan sütun)
    bos_durum: Optional[BosDurum] = None
    kademeler: List[OnayKademesi]
    en_uzun_kademe: Optional[int] = None
    uzunluk_dagilimi: List[UzunlukDilimi]
    uctan_uca_medyan_gun: Optional[float] = None
    uctan_uca_n: int
    zincirli_siparis: int
    ayristirilamadi: int
    negatif_sure: int
    onceki_onaysiz: int
    siparis_tarihsiz: int
    bekleyen_kademe: int
    aykiri: int = 0
    uzun_bekleyen_acik: UzunBekleyen
    tanim: str


class Oneri(BaseModel):
    tur: Literal["ayni_anahtar", "harf_katlama", "duzenleme", "bas_harf_soyad", "kisaltma", "bitisik"]
    otomatik: bool
    guven: float
    anahtarlar: List[str]
    yazimlar: List[str]
    kayit: int
    neden: str
    belirsiz: bool = False                  # T31C: kısa biçim birden çok tam ada uyuyor


class EslemeGrubu(BaseModel):
    id: str
    kanonik: str
    anahtarlar: List[str]
    yazimlar: List[str]
    zaman: Optional[str] = None
    kullanici: Optional[str] = None
    geri_alindi: bool
    geri_alma_zamani: Optional[str] = None
    etkilenen_kayit: int = 0


class EslemeKisisi(BaseModel):
    kisi_id: str
    ad: str
    roller: Dict[str, int]
    kayit: int
    iki_rolde: bool


class KisiEslemeEkrani(BaseModel):
    oneriler: List[Oneri]
    olasi_tekrar: int
    gruplar: List[EslemeGrubu]
    kodlar: Dict[str, str]
    kisiler: List[EslemeKisisi]
    tanim: str


class BirlestirGirdi(BaseModel):
    model_config = {"extra": "forbid"}
    kanonik: str = Field(..., min_length=1, max_length=200)
    yazimlar: List[str] = Field(..., min_length=1, max_length=200)


class BirlestirSonucu(BaseModel):
    grup: EslemeGrubu
    etkilenen_kayit: int


class KodGirdi(BaseModel):
    model_config = {"extra": "forbid"}
    kodlar: Dict[str, str] = Field(..., max_length=5000)


class KodSonucu(BaseModel):
    kodlar: Dict[str, str]


class AyarYaniti(BaseModel):
    """Tur 35-A: anlamsız `roller` alanı (kullanıcı rolleri; kişi izni artık profilin `ekip.kisi` anahtarı) kaldırıldı."""
    ayar: EkipAyar
    aciklama: Dict[str, str]


# ─── Uçlar ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def _izin(conn, user) -> bool:
    """Tur 32-A: kişi bazlı veri izni = profilin `ekip.kisi` anahtarı (Ekip kapalıyken kapalı). Tek kaynak profil."""
    return "ekip.kisi" in etkin_yetki(user).acik


# Tur 53-P6 (KAPI kararı, P5 açığı): rolde satınalmacı adı KAPALIYKEN Ekip'in satınalmacı kişi uçları sessiz boş liste
# yerine 403 + açık neden. Kişi içermeyen kısımlar (talepçi / onaycı rolü, onay zinciri) çalışır.
SATINALMACI_ADI_KAPALI = "Bu rol satınalmacı adlarını görmez"


def _satinalmaci_kapisi(rol: str, user) -> None:
    from app import yetki_profili as YP
    if rol == "satinalmaci" and not YP.satinalmaci_gorur(etkin_yetki(user).acik):
        raise HTTPException(403, SATINALMACI_ADI_KAPALI)


@router.get("/ozet", response_model=EkipOzeti)
def ekip_ozeti(rol: Rol = "satinalmaci", year: Optional[int] = None, company_id: Optional[int] = None,
               user=Depends(get_current_user)):
    _satinalmaci_kapisi(rol, user)
    conn = get_db()
    try:
        return H.ozet(conn, rol, year, company_id, _izin(conn, user))
    finally:
        conn.close()


@router.get("/kisi/{kisi_id}", response_model=KisiDetayi)
def kisi_detayi(kisi_id: str, rol: Rol = "satinalmaci", year: Optional[int] = None,
                company_id: Optional[int] = None, sayfa: int = Query(1, ge=1),
                sayfa_boyu: int = Query(50, ge=1, le=500), user=Depends(get_current_user)):
    _satinalmaci_kapisi(rol, user)
    conn = get_db()
    try:
        if not _izin(conn, user):
            raise HTTPException(403, KISI_IZNI_YOK)
        d = H.kisi(conn, rol, kisi_id[:64], year, company_id, sayfa, sayfa_boyu)
        return {**d, "reference_date": M.ref_date_firma(conn, company_id)}
    finally:
        conn.close()


@router.get("/onay-zinciri", response_model=OnayZinciri)
def onay_zinciri(year: Optional[int] = None, company_id: Optional[int] = None, _=Depends(get_current_user)):
    conn = get_db()
    try:
        return H.onay_zinciri(conn, year, company_id)
    finally:
        conn.close()


@router.get("/kisi-esleme", response_model=KisiEslemeEkrani)
def kisi_esleme(_=Depends(tanimlar_yetkisi)):
    conn = get_db()
    try:
        return H.esleme_ekrani(conn)
    finally:
        conn.close()


@router.post("/kisi-esleme", response_model=BirlestirSonucu)
def kisi_birlestir(body: BirlestirGirdi, request: Request, user=Depends(tanimlar_yetkisi)):
    if not K.ad_anahtari(body.kanonik) or not any(K.ad_anahtari(y) for y in body.yazimlar):
        raise HTTPException(422, "kanonik ad ve en az bir yazım dolu olmalı")
    with yonetim_denetimi(request, "ekip_kisi_birlestir", user=user, target=body.kanonik,
                          detail={"yazim_sayisi": len(body.yazimlar)}) as kayit:
        conn = get_db()
        try:
            etk = H.etkilenen_kayit(conn, list(body.yazimlar) + [body.kanonik])
            g = K.grup_ekle(conn, body.kanonik, body.yazimlar, user.get("username"))
            conn.commit()
        finally:
            conn.close()
        kayit.detail.update({"grup_id": g["id"], "etkilenen_kayit": etk})
    return {"grup": {**g, "etkilenen_kayit": etk}, "etkilenen_kayit": etk}


@router.post("/kisi-esleme/kod", response_model=KodSonucu)
def kisi_kodlari(body: KodGirdi, request: Request, user=Depends(tanimlar_yetkisi)):
    with yonetim_denetimi(request, "ekip_kullanici_kodlari", user=user, detail={"kod_sayisi": len(body.kodlar)}):
        conn = get_db()
        try:
            kodlar = K.kodlari_yaz(conn, body.kodlar)
            conn.commit()
        finally:
            conn.close()
    return {"kodlar": kodlar}


@router.post("/kisi-esleme/{grup_id}/geri-al", response_model=EslemeGrubu)
def kisi_birlestirme_geri_al(grup_id: str, request: Request, user=Depends(tanimlar_yetkisi)):
    with yonetim_denetimi(request, "ekip_kisi_birlestir_geri_al", user=user, target=grup_id[:64]):
        conn = get_db()
        try:
            g = K.grup_geri_al(conn, grup_id[:64])
            if g is None:
                raise HTTPException(404, "Birleştirme bulunamadı ya da zaten geri alındı")
            conn.commit()
        finally:
            conn.close()
    return g


@router.get("/ayar", response_model=AyarYaniti)
def ekip_ayari(_=Depends(get_current_user)):
    conn = get_db()
    try:
        return {"ayar": A.oku(conn), "aciklama": A.ACIKLAMA}
    finally:
        conn.close()


@router.post("/ayar", response_model=AyarYaniti)
def ekip_ayari_yaz(body: Dict[str, Any], request: Request, user=Depends(require_admin)):
    try:
        yeni = A.dogrula(body)
    except A.AyarHatasi as e:
        raise HTTPException(422, str(e))
    # Tur 53 P1: denetim detayına eski → yeni (Hesap kuralları "son değişiklik"; ayar_kayit ekip anahtarları). Eski =
    # hesabın kullandığı etkin değer (kayıt yoksa varsayılan) — kayıtta olmayan değer "None" diye yazılmaz.
    conn = get_db()
    try:
        once = A.oku(conn)
    finally:
        conn.close()
    detay = {"degisen": sorted(body), "eski": {k: once.get(k) for k in sorted(yeni)}, "yeni": {k: yeni[k] for k in sorted(yeni)}}
    with yonetim_denetimi(request, "ekip_ayar", user=user, detail=detay):
        conn = get_db()
        try:
            d = A.yaz(conn, body)
            conn.commit()
        finally:
            conn.close()
    return {"ayar": d, "aciklama": A.ACIKLAMA}
