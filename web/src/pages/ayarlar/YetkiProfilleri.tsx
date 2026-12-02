/**
 * Ayarlar › Erişim › Roller (Tur 53 P2, Mesaj 38 m38-erisim: rol = ekranlar + veri kapsamı + sütunlar, tek ekran;
 * ekranlar 4 sütun, kapsam ve sütun anahtarları yan yana; Kaydet "N kişiyi etkiler"). Rol = yetki profili (§0 karar).
 * P6 sözleşmesi: "İçeri aktar" / "Tanımlar" yalnız TAM veri kapsamlı rolde verilir (tüm firmalar · tip/ek kural yok ·
 * siparişler tümü · satınalmacı adlarını görür) — kapsamlı rolde kilitli + neden; sunucu 400 `TAM_KAPSAM_GEREKLI`.
 * "Siparişler: tümü / yalnız kendi" (S2=B) gövdede `siparis_kapsami`. Gözüyle bak: POST /api/auth/profil-onizle.
 *
 * Eski başlık (Tur 32-B · mesaj22 m22-profiller, m22-cihazlar A/B). Sunucu sözleşmesi: docs/YETKI-API.md.
 * Profil = KAPSAM ("Hangi veriyi görür": firma VE sipariş tipi VE ek değer kuralları) + EKRANLAR ("Hangi ekranları açar").
 * Ekran kataloğu sunucudan (GET /api/auth/ekranlar) — yeni ekran eklenince listeye kendiliğinden girer.
 * AĞIR yüzey: kayıt gövdesi HER ZAMAN tam gider ({ad, aciklama, tum_firmalar, firmalar, kurallar, ekranlar}); kısmi gövde
 * yok. Karar sunucuda (Ayarlar / İçeri aktar yalnız Yönetici, Ekip'siz kişi izni 400, yerleşik 403, kullanımda silme 409);
 * arayüz yalnız aynı kuralları önceden gösterir. Canlı önizleme satırı sunucu sayım ucundan (kaydetmeden).
 *
 * Tur 77 tesis kapsamı (anlam docs/tesis/SEMA-YETKI-TASARIMI.md D, yazma kuralı `_tesis_govdesi`): kapı kapalıyken ya da hiç
 * tesis yokken bölüm çizilmez, gövdeye tesis alanı girmez (sunucu kayıtlı ayarı korur). Etiket sunucudan, burada kurulmaz.
 */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Fragment, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { useApiGet, useApiGetWithBasis } from '../../api/query'
import { onizlemeyiBaslat, ME_KEY } from '../../auth/session'
import { GIZLI_EKRANLAR, ONIZLEME_KENDI_MESAJI } from '../../auth/yetki'
import { ApiError, apiGet, type GetPath } from '../../api/client'
import { errorText } from '../../components/ErrorBox'
import { Bilgi, Button, Card, Checkbox, Dialog, DialogPoint, EmptyState, EntityLink, ErrorState, Field, Icon, NoData, NoticeCard, Segmented, Select, Skeleton, StatusBadge, TabloSayfaGezgini, TextInput, fmtInt, useTabloSayfasi } from '../../ui'
import { QueryBlock, ResultNote } from '../yonetim/durum'
import { FiltreliDataTable } from '../satinalma/tabloFiltreBag'
import { SendError, apiSend, arr, bool, num, obj, str, useSend } from '../yonetim/istek'
import { parseFirms, type Firma } from './Kullanicilar'
import { KuralSatiri, parseAlanlar, type Kural } from './VeriYetkisi'

export interface Profil {
  id: number
  ad: string
  aciklama: string | null
  tur: 'yerlesik' | 'normal' | 'ozel'
  yerlesik: string | null
  yonetici: boolean
  duzenlenebilir: boolean
  silinebilir: boolean
  kullaniciSayisi: number
  kullanicilar: string[]
  tumFirmalar: boolean
  firmalar: { id: number; ad: string | null }[]
  /** Tur 77: KAYITLI tesis ayarı; alan yoksa (eski sunucu) kısıt yok */
  tumTesisler: boolean
  tesisler: TesisSecimi[]
  tesisFirmalari: TesisFirmaAyari[]
  /** derlenmiş kapsamdaki tesis adedi (kısıtsızda null: "tümü" sayı değildir) */
  tesisSayisi: number | null
  tesisAtanmamis: boolean
  tumSiparisTipleri: boolean
  siparisTipleri: string[]
  kurallar: { field: string; label: string; values: { value: string; label: string }[] }[]
  ekranlar: string[]
  ozelAnahtarlar: string[]
  /** Tur 53 P6/P2 (S2=B): rolün sipariş kapsamı; alan yoksa (eski sunucu) bugünkü davranış "tumu" */
  siparisKapsami: 'tumu' | 'kendi'
  ekranSayisi: number
  ekranToplam: number
  olusturma: string | null
}
/** Tur 77: profildeki tek tesis seçimi (kaydedilen kimlik + firma bağı; firma kaldırılınca seçimden düşmesi için). */
export interface TesisSecimi {
  id: number
  companyId: number
  /** Sunucu etiketi (profil yanıtı `tesis`, liste `etiket`); burada `ad` birleştirilmez */
  etiket?: string | null
}
/** `tum`: firmanın tüm tesisleri, sonradan gelen dahil; `atanmamis`: tesisi atanmamış kayıtları da görür. */
export interface TesisFirmaAyari {
  companyId: number
  tum: boolean
  atanmamis: boolean
}
/** GET /api/settings/tesisler satırı; `etiket` sunucunun ("01 / 02 - Ad"), burada yeniden kurulmaz. */
export interface TesisSecenegi extends TesisSecimi {
  etiket: string
  firmaAd: string
}
export interface Katalog {
  ekranlar: { anahtar: string; ad: string; grup: string; yalnizYonetici: boolean }[]
  /** Tur 50-C: `aciklama` tek satır ipucu; `varsayilanAcik` yeni profil taslağında açık başlar (rapor izinleri) */
  ozel: { anahtar: string; ad: string; bagliEkran: string | null; grup: string | null; aciklama: string | null; varsayilanAcik: boolean }[]
  toplam: number
  tipAlani: string
  /** Tur 53 P6: tam veri kapsamında devredilebilen yönetim izinleri (`yetki_devri.anahtarlar`); eski sunucuda [] */
  devir: string[]
  /** sunucunun koşul cümlesi (bilgi ipucu); yoksa null */
  devirKosul: string | null
  /** "Siparişler: tümü / yalnız kendi" seçenekleri; eski sunucuda [] → seçim gösterilmez (kaydedilemez) */
  siparisKapsamlari: { deger: 'tumu' | 'kendi'; ad: string; varsayilan: boolean }[]
  /** Tur 77: tesis bölümü kapısı (sunucu `boyut_acik`); alan yoksa kapalı */
  tesisBoyutAcik: boolean
}

/** Tur 53 P5/P2: sütun anahtarları (rol editörü "Sütunlar" bölmesi). */
export const SATINALMACI_ADI = 'kisi.satinalmaci_adi'
export const EXCEL = 'export.excel'
/** Devir kilidinin nedeni (kapsamlı rolde) — Mesaj 38 / P6 kuralı. */
export const DEVIR_KILIT_NEDENI = 'Bu yetki tüm firmaların verisini değiştirir; rol tüm firmaları görmeli'
export const DEVIR_KILIT_TESIS_NEDENI = 'Bu yetki tüm firmaların verisini değiştirir; rol tüm firmaları ve tüm tesisleri görmeli'
/** Tur 77: seçili firmada tesis yokken (0 ya da boş satır yerine) */
export const TESIS_YOK_METNI = 'Bu firmada henüz tesis yok, tesis kolonlu döküm yüklenince burada görünür'
/** Tek sayfadaki satır (firma başlığı + tesis); fazlası sessizce kesilmez, gezgin "11–20 / 47" der (Tur 76 kalıbı). */
export const TESIS_SAYFA_BOYU = 10
/** Telefonda not ekranı doldurmasın: düşen seçimlerin ilk bu kadarı adıyla yazılır, kalanı sayılır */
const TESIS_DUSEN_SINIRI = 6
const TESIS_UCU = '/api/settings/tesisler'

const strs = (x: unknown) => arr(x).flatMap((v) => (typeof v === 'string' ? [v] : []))

/**
 * Tur 37-J (Mesaj 26 karar 3): ekran sayısı ("… / 12") GİZLİ ekranı saymaz. Sunucu `ekran_sayisi`/`ekran_toplam` gizli
 * ekranı sayabilir (bugün 13); arayüz sunucu sayısına değil ADLARA bakar (Tur 37-J2). Gizli ekran "Gizli ekranlar" bloğunda ayrı gösterilir.
 */
export function gorunurEkranSayisi(p: Pick<Profil, 'ekranSayisi' | 'ekranlar'>): number {
  // Tur 37-J2: açık ekranlar ADIYLA sayılır, gizli düşülür — sunucu sayısı gizliyi saysa da saymasa da doğru
  return p.ekranlar.filter((k) => !GIZLI_EKRANLAR.has(k)).length
}
/** Görünür ekran toplamı: katalog geldiyse içindeki gizli olmayan ekranlar; yoksa sunucu toplamı − gizli (36-E: 13 → 12). */
export function gorunurEkranToplami(katalog?: Katalog | null): number | null {
  // Tur 37-J2: gizli ekran ADIYLA düşülür (sunucu toplamı gizliyi saysa da saymasa da doğru); katalog yoksa toplam
  // bilinmez → null (yazılmaz; "toplam − 1" tahmini yok)
  return katalog ? katalog.ekranlar.filter((e) => !GIZLI_EKRANLAR.has(e.anahtar)).length : null
}

const tesisSecimleri = (x: unknown): TesisSecimi[] =>
  arr(x).flatMap((t) => {
    const o = obj(t)
    const id = num(o?.id)
    const companyId = num(o?.company_id)
    return id === null || companyId === null ? [] : [{ id, companyId, etiket: str(o?.tesis) }]
  })

const tesisFirmaAyarlari = (x: unknown): TesisFirmaAyari[] =>
  arr(x).flatMap((f) => {
    const o = obj(f)
    const companyId = num(o?.company_id)
    return companyId === null ? [] : [{ companyId, tum: bool(o?.tum) === true, atanmamis: bool(o?.atanmamis) === true }]
  })

/** Uç sayfalı (`toplam`); düzenleyici tüm kapsamı ister, fazlası sessizce kesilmez. `toplam` yoksa tek sayfa sayılır. */
export async function tesisSayfalariniTopla(getir: (sayfa: number) => Promise<unknown>): Promise<{ tesisler: unknown[] }> {
  const tesisler: unknown[] = []
  for (let sayfa = 1; ; sayfa++) {
    const o = obj(await getir(sayfa))
    const satirlar = arr(o?.tesisler)
    tesisler.push(...satirlar)
    const toplam = num(o?.toplam)
    if (satirlar.length === 0 || toplam === null || tesisler.length >= toplam) return { tesisler }
  }
}

export function parseTesisListesi(raw: unknown): TesisSecenegi[] {
  return arr(obj(raw)?.tesisler).flatMap((r) => {
    const o = obj(r)
    const id = num(o?.tesis_id)
    const companyId = num(o?.company_id)
    const etiket = str(o?.etiket)
    if (id === null || companyId === null || !etiket) return []
    return [{ id, companyId, etiket, firmaAd: [str(o?.company_code), str(o?.company_name)].filter(Boolean).join(' · ') }]
  })
}

export function parseProfiller(raw: unknown): Profil[] {
  return arr(obj(raw)?.profiller).flatMap((r) => {
    const o = obj(r)
    const id = num(o?.id)
    if (!o || id === null) return []
    const tur = o.tur === 'yerlesik' || o.tur === 'ozel' ? o.tur : 'normal'
    return [
      {
        id,
        ad: str(o.ad) ?? `#${id}`,
        aciklama: str(o.aciklama),
        tur,
        yerlesik: str(o.yerlesik),
        yonetici: bool(o.yonetici) === true,
        // Şüphede kilitli: alan yoksa düzenlenemez / silinemez sayılır
        duzenlenebilir: bool(o.duzenlenebilir) === true,
        silinebilir: bool(o.silinebilir) === true,
        kullaniciSayisi: num(o.kullanici_sayisi) ?? 0,
        kullanicilar: strs(o.kullanicilar),
        tumFirmalar: bool(o.tum_firmalar) === true,
        firmalar: arr(o.firmalar).flatMap((f) => {
          const x = obj(f)
          const fid = num(x?.id)
          return fid === null ? [] : [{ id: fid, ad: str(x?.ad) }]
        }),
        tumTesisler: o.tum_tesisler !== false,
        tesisler: tesisSecimleri(o.tesisler),
        tesisFirmalari: tesisFirmaAyarlari(o.tesis_firmalari),
        tesisSayisi: num(o.tesis_sayisi),
        tesisAtanmamis: bool(o.tesis_atanmamis) === true,
        tumSiparisTipleri: bool(o.tum_siparis_tipleri) === true,
        siparisTipleri: strs(o.siparis_tipleri),
        kurallar: arr(o.kurallar).flatMap((k) => {
          const x = obj(k)
          const field = str(x?.field)
          if (!x || !field) return []
          const values = arr(x.values).flatMap((v) => {
            const w = obj(v)
            const value = str(w?.value) ?? (typeof v === 'string' ? v : null)
            return value === null ? [] : [{ value, label: str(w?.label) ?? value }]
          })
          return [{ field, label: str(x.label) ?? field, values }]
        }),
        ekranlar: strs(o.ekranlar),
        ozelAnahtarlar: strs(o.ozel_anahtarlar),
        siparisKapsami: o.siparis_kapsami === 'kendi' ? 'kendi' : 'tumu',
        ekranSayisi: num(o.ekran_sayisi) ?? strs(o.ekranlar).length,
        ekranToplam: num(o.ekran_toplam) ?? 0,
        olusturma: str(o.olusturma),
      } satisfies Profil,
    ]
  })
}

export function parseKatalog(raw: unknown): Katalog | null {
  const o = obj(raw)
  if (!o) return null
  const ekranlar = arr(o.ekranlar).flatMap((e) => {
    const x = obj(e)
    const anahtar = str(x?.anahtar)
    return x && anahtar ? [{ anahtar, ad: str(x.ad) ?? anahtar, grup: str(x.grup) ?? 'Diğer', yalnizYonetici: bool(x.yalniz_yonetici) === true }] : []
  })
  const ozel = arr(o.ozel_anahtarlar).flatMap((e) => {
    const x = obj(e)
    const anahtar = str(x?.anahtar)
    return x && anahtar
      ? [{ anahtar, ad: str(x.ad) ?? anahtar, bagliEkran: str(x.bagli_ekran), grup: str(x.grup), aciklama: str(x.aciklama), varsayilanAcik: bool(x.varsayilan_acik) === true }]
      : []
  })
  const yd = obj(o.yetki_devri)
  const siparisKapsamlari = arr(o.siparis_kapsamlari).flatMap((e) => {
    const x = obj(e)
    const deger: 'tumu' | 'kendi' | null = x?.deger === 'kendi' ? 'kendi' : x?.deger === 'tumu' ? 'tumu' : null
    return x && deger ? [{ deger, ad: str(x.ad) ?? deger, varsayilan: bool(x.varsayilan) === true }] : []
  })
  return {
    ekranlar,
    ozel,
    toplam: num(o.ekran_toplam) ?? ekranlar.length,
    tipAlani: str(o.siparis_tipi_alani) ?? 'evrak_tipi',
    devir: strs(yd?.anahtarlar),
    devirKosul: str(yd?.kosul),
    siparisKapsamlari,
    tesisBoyutAcik: bool(o.tesis_boyut_acik) === true,
  }
}

const firmaKodu = (id: number, ad: string | null, firms: Firma[]) => {
  const f = firms.find((x) => x.id === id)
  return f?.code ?? f?.name ?? ad ?? `#${id}`
}

type KapsamProfili = Pick<Profil, 'tumFirmalar' | 'firmalar' | 'tumSiparisTipleri' | 'siparisTipleri' | 'kurallar'> &
  Partial<Pick<Profil, 'tumTesisler' | 'tesisler' | 'tesisSayisi' | 'tesisAtanmamis'>> & { siparisKapsami?: Profil['siparisKapsami'] }

/** Tur 77: tesis kısıtının metni ("3 tesis"); `n` 0 iken 0 yazılmaz, ne gördüğü söylenir. */
export function tesisKapsamMetni(n: number, atanmamis: boolean): string {
  if (n > 0) return `${fmtInt(n)} tesis${atanmamis ? ' + atanmamış kayıtlar' : ''}`
  return atanmamis ? 'yalnız tesisi atanmamış kayıtlar' : 'hiçbir tesis'
}

/** Kapsam özetinin tesis parçası: tüm tesiste yok (fazladan metin yok); kısıtta kapı kapalı olsa da söylenir, yetki kapıdan bağımsızdır. */
export function tesisParcasi(p: Pick<KapsamProfili, 'tumTesisler' | 'tesisler' | 'tesisSayisi' | 'tesisAtanmamis'>): string | null {
  if (p.tumTesisler !== false) return null
  return tesisKapsamMetni(p.tesisSayisi ?? p.tesisler?.length ?? 0, p.tesisAtanmamis === true)
}

/** Kapsamın parçaları (çip ya da düz metin): "Tüm firmalar", "Tüm tipler" ya da "Firma 120, 130", "3 tesis", "PO001", "+1 kural". */
export function kapsamParcalari(p: KapsamProfili, firms: Firma[], tipAlani: string): string[] {
  const ek = p.kurallar.filter((k) => k.field !== tipAlani).length
  const tesis = tesisParcasi(p)
  return [
    p.tumFirmalar ? 'Tüm firmalar' : p.firmalar.length ? `Firma ${p.firmalar.map((f) => firmaKodu(f.id, f.ad, firms)).join(', ')}` : 'hiçbir firma',
    ...(tesis ? [tesis] : []),
    p.tumSiparisTipleri ? 'Tüm tipler' : p.siparisTipleri.join(', '),
    ...(ek > 0 ? [`+${fmtInt(ek)} kural`] : []),
    ...(p.siparisKapsami === 'kendi' ? ['Yalnız kendi siparişleri'] : []),
  ]
}

/** Tur 76: tablo hücresi için tek satır özet ("Tüm firmalar · Tüm tipler · 15 ekran") — hücre 36 px satıra sığar. */
export function profilKapsamOzeti(p: KapsamProfili, firms: Firma[], tipAlani: string, ekranSayisi?: number): string {
  // boş parça (ör. tip listesi boş) çift ayraç ("·  ·") üretmez
  const parca = kapsamParcalari(p, firms, tipAlani).filter((x) => x.trim() !== '')
  return (ekranSayisi !== undefined ? [...parca, `${fmtInt(ekranSayisi)} ekran`] : parca).join(' · ')
}

/** Tablo hücresinde tek satır kapsam özeti: sığmazsa "…" ile kısalır, tam metin üzerine gelince (title) görünür. */
export function KapsamHucresi({ metin }: { metin: string }) {
  return (
    <span className="dui-truncate" title={metin} data-testid="kapsam-hucre">
      {metin}
    </span>
  )
}

/** Liste/kullanıcı satırındaki kapsam çipleri: "Tüm firmalar · Tüm tipler" ya da "Firma 120, 130 · PO001 · +1 kural". */
export function KapsamCipleri({ p, firms, tipAlani }: { p: KapsamProfili; firms: Firma[]; tipAlani: string }) {
  const tesis = tesisParcasi(p)
  const [firma, ...kalan] = kapsamParcalari(p, firms, tipAlani)
  const [tip, ...ek] = tesis ? kalan.slice(1) : kalan
  return (
    <span className="dui-yetki-cipler">
      <span className="dui-chip">{firma}</span>
      {tesis && <span className="dui-chip dui-num">{tesis}</span>}
      <span className="dui-chip dui-num">{tip}</span>
      {ek.map((x) => (
        <span key={x} className="dui-chip">
          {x}
        </span>
      ))}
    </span>
  )
}

export function YetkiProfilleriBolumu() {
  const q = useApiGet('/api/auth/profiller')
  const katQ = useApiGet('/api/auth/ekranlar')
  const firmsQ = useApiGetWithBasis('/api/analytics/companies')
  const profiller = useMemo(() => parseProfiller(q.data), [q.data])
  const katalog = useMemo(() => parseKatalog(katQ.data), [katQ.data])
  const firms = useMemo(() => parseFirms(firmsQ.data?.data), [firmsQ.data])
  // Tur 53 P2: kişi detayından "Kapsamı düzenle" → `?rol=<id>` ile doğrudan rol editörü
  const [sp] = useSearchParams()
  const [sel, setSel] = useState<number | 'yeni' | null>(() => {
    const r = Number(sp.get('rol'))
    return Number.isInteger(r) && r > 0 ? r : null
  })
  const [kaynak, setKaynak] = useState<Profil | null>(null)
  const secili = typeof sel === 'number' ? (profiller.find((p) => p.id === sel) ?? null) : null
  const tipAlani = katalog?.tipAlani ?? 'evrak_tipi'
  const ekranToplami = gorunurEkranToplami(katalog)

  const geri = () => {
    setSel(null)
    setKaynak(null)
  }
  // Tur 38 (karar: "Yeni profil" tıklanınca hiçbir şey açılmadı): düzenleyici ekran kataloğu olmadan kurulamaz. Eskiden
  // katalog yokken düğme sessizce kapalı, satır tıklaması sessizce etkisizdi — artık seçim her zaman bir şey açar:
  // katalog yükleniyorsa iskelet, gelmediyse neden + Yeniden dene (sessiz başarısızlık yok).
  if ((sel === 'yeni' || secili) && !katalog)
    return (
      <div className="dui-stack" data-testid="katalog-yok">
        {/* Tur 61-A (K8): yol izi yalnız çerçevede (AyarFrame); burada rol listesine dönüş düğmesi + açılan rolün adı */}
        <span className="dui-toolbar">
          <Button variant="ghost" icon="arrow-left" onClick={geri}>
            Roller
          </Button>
          <span className="dui-card__sub">{secili ? secili.ad : 'Yeni rol'}</span>
        </span>
        {katQ.isError ? (
          <ErrorState
            title="Ekran kataloğu alınamadı"
            message={`Rol düzenleyici ekran listesi olmadan açılamaz · ${errorText(katQ.error)}`}
            code={katQ.error instanceof ApiError ? katQ.error.status : null}
            onRetry={() => void katQ.refetch()}
            testId="katalog-hata"
          />
        ) : (
          <Skeleton layout="satirlar" satir={6} label="Ekran kataloğu yükleniyor" />
        )}
      </div>
    )

  if ((sel === 'yeni' || secili) && katalog)
    return (
      <ProfilDuzenleyici
        key={sel === 'yeni' ? `yeni-${kaynak?.id ?? 0}` : sel}
        profil={secili}
        kaynak={sel === 'yeni' ? kaynak : null}
        profiller={profiller}
        katalog={katalog}
        firms={firms}
        onGeri={geri}
        onSec={(id) => {
          setKaynak(null)
          setSel(id)
        }}
      />
    )

  const yalnizYerlesik = profiller.length > 0 && profiller.every((p) => p.tur === 'yerlesik')
  const izleyici = profiller.find((p) => p.yerlesik === 'izleyici')
  return (
    <div className="dui-stack">
      {/* Mesaj 38: başlık çerçevede (AyarFrame); burada yalnız eylem satırı */}
      <div className="dui-toolbar">
        <span className="dui-card__sub">Rol = ekranlar + veri kapsamı + sütunlar. Ayarlar ve Erişim yalnız Yönetici rolündedir.</span>
        <span className="dui-toolbar__end">
          <Button variant="primary" icon="plus" onClick={() => setSel('yeni')}>
            Rol ekle
          </Button>
        </span>
      </div>
      <QueryBlock query={q} what="Roller">
        {() => (
          <>
            <FiltreliDataTable
              tablo="yetki_profilleri"
              label="Roller"
              rows={profiller}
              rowKey={(p) => String(p.id)}
              onOpen={(p) => setSel(p.id)}
              openLabel="Rolü aç"
              seciliSatir={typeof sel === 'number' ? String(sel) : null}
              fit
              sayfaBoyu={20}
              columns={[
                {
                  key: 'profil',
                  header: 'Rol',
                  text: (p) => (p.tur === 'ozel' ? 'Özel kapsam' : p.ad),
                  cell: (p) => (
                    <>
                      <EntityLink onOpen={() => setSel(p.id)}>{p.tur === 'ozel' ? 'Özel kapsam' : p.ad}</EntityLink>{' '}
                      {p.tur === 'yerlesik' && (
                        <StatusBadge kind="bos" icon="lock">
                          yerleşik
                        </StatusBadge>
                      )}
                      {p.tur === 'ozel' && p.kullanicilar.length > 0 && <span className="dui-card__sub">{p.kullanicilar.join(', ')}</span>}
                    </>
                  ),
                },
                { key: 'kullanici', header: 'Kullanıcı', sortValue: (p) => p.kullaniciSayisi, tur: 'sayi', cell: (p) => fmtInt(p.kullaniciSayisi) },
                // Tur 76: çip grubu sarıp 36 px satırdan taşıyordu → tek satır düz özet, tam metin title'da
                {
                  key: 'kapsam',
                  header: 'Kapsam',
                  tur: 'metin',
                  width: 'minmax(200px, 1.4fr)',
                  text: (p) => profilKapsamOzeti(p, firms, tipAlani),
                  cell: (p) => <KapsamHucresi metin={profilKapsamOzeti(p, firms, tipAlani)} />,
                },
                {
                  key: 'ekran',
                  header: 'Ekran',
                  tur: 'sayi',
                  sortValue: (p) => gorunurEkranSayisi(p),
                  cell: (p) => `${fmtInt(gorunurEkranSayisi(p))}${ekranToplami !== null ? ` / ${fmtInt(ekranToplami)}` : ''}`,
                },
              ]}
            />
            {yalnizYerlesik && (
              <EmptyState
                kind="veri-yok"
                title="Yalnız yerleşik roller var"
                action={
                  <span className="dui-ekip-eylem">
                    <Button icon="plus" onClick={() => setSel('yeni')}>
                      Rol ekle
                    </Button>
                    {izleyici && (
                      <Button
                        icon="layers"
                        onClick={() => {
                          setKaynak(izleyici)
                          setSel('yeni')
                        }}
                      >
                        İzleyici’den kopyala
                      </Button>
                    )}
                  </span>
                }
              />
            )}
          </>
        )}
      </QueryBlock>
    </div>
  )
}

interface Taslak {
  ad: string
  aciklama: string
  tumFirmalar: boolean
  firmalar: number[]
  /** Tur 77: tesis kapsamı (kayıtlı ayarla aynı biçim) */
  tumTesisler: boolean
  tesisler: TesisSecimi[]
  tesisFirmalari: TesisFirmaAyari[]
  tumTipler: boolean
  tipler: string[]
  ekKurallar: Kural[]
  acik: string[]
  /** Tur 53 P2 (S2=B): "Siparişler: tümü / yalnız kendi" */
  siparis: 'tumu' | 'kendi'
}

/**
 * Tam veri kapsamı (P6 koşulu): tüm firmalar · tüm tesisler · tüm tipler · ek kural yok · siparişler tümü · satınalmacı adlarını görür.
 * Devredilebilen izinler (İçeri aktar, Tanımlar) yalnız bu durumda verilebilir. Katalog satınalmacı anahtarını
 * bilmiyorsa (eski sunucu) o koşul aranmaz.
 */
export function tamKapsam(t: Pick<Taslak, 'tumFirmalar' | 'tumTipler' | 'ekKurallar' | 'siparis' | 'acik'> & Partial<Pick<Taslak, 'tumTesisler'>>, katalog: Pick<Katalog, 'ozel'>): boolean {
  const saVar = katalog.ozel.some((o) => o.anahtar === SATINALMACI_ADI)
  return t.tumFirmalar && t.tumTesisler !== false && t.tumTipler && t.ekKurallar.length === 0 && t.siparis === 'tumu' && (!saVar || t.acik.includes(SATINALMACI_ADI))
}

function taslakOf(p: Profil | null, kaynak: Profil | null, katalog: Katalog): Taslak {
  const k = p ?? kaynak
  if (!k)
    // Yeni profil fail-closed başlar: hiçbir firma, hiçbir ekran (yönetici neyi açtığını görerek açar). Tur 50-C: rapor
    // yazma izinleri (sunucu `varsayilan_acik`) açık başlar — ekran kapalıyken etkisizdir, Raporlar açılınca bugünkü davranış
    return { ad: '', aciklama: '', tumFirmalar: false, firmalar: [], tumTesisler: true, tesisler: [], tesisFirmalari: [], tumTipler: true, tipler: [], ekKurallar: [], acik: katalog.ozel.filter((o) => o.varsayilanAcik).map((o) => o.anahtar), siparis: 'tumu' }
  // kopyada yönetim ekranları taşınmaz; Yönetici kopyası devredilebilen izinleri de taşımaz (sunucu kuralıyla aynı, P6)
  const yonetimEkrani = new Set([...katalog.ekranlar.filter((e) => e.yalnizYonetici).map((e) => e.anahtar), ...(k.yonetici ? katalog.devir : [])])
  return {
    ad: p ? p.ad : `${k.ad} kopyası`,
    aciklama: k.aciklama ?? '',
    tumFirmalar: k.tumFirmalar,
    firmalar: k.firmalar.map((f) => f.id),
    tumTesisler: k.tumTesisler,
    tesisler: k.tesisler,
    tesisFirmalari: k.tesisFirmalari,
    tumTipler: k.tumSiparisTipleri,
    tipler: k.siparisTipleri,
    ekKurallar: k.kurallar.filter((r) => r.field !== katalog.tipAlani).map((r) => ({ field: r.field, values: r.values.map((v) => v.value) })),
    acik: [...k.ekranlar.filter((e) => p !== null || !yonetimEkrani.has(e)), ...k.ozelAnahtarlar],
    siparis: k.siparisKapsami,
  }
}

const firmaKapsaminda = (t: Pick<Taslak, 'tumFirmalar' | 'firmalar'>, companyId: number) => t.tumFirmalar || t.firmalar.includes(companyId)

/**
 * Tur 77: gövdenin tesis alanları (sunucu `_tesis_govdesi`). Tümde liste gitmez. Kısıtta `tesis_firmalari` yalnız anlamı olan
 * satırı taşır (tum ya da atanmamis): satırı olmayan firmada seçili tesis dışında hiçbir şey görünmez. Firması kapsam dışı seçim
 * gitmez (sunucu 400); firma tümü seçiliyken o firmanın tek tek seçimi fazlalıktır, gitmez.
 */
export type TesisGovdesi =
  | { tum_tesisler: true }
  | { tum_tesisler: false; tesisler: number[]; tesis_firmalari: { company_id: number; tum: boolean; atanmamis: boolean }[] }

export function tesisGovdesi(t: Pick<Taslak, 'tumFirmalar' | 'firmalar' | 'tumTesisler' | 'tesisler' | 'tesisFirmalari'>): TesisGovdesi {
  if (t.tumTesisler) return { tum_tesisler: true }
  const ayarlar = t.tesisFirmalari.filter((f) => firmaKapsaminda(t, f.companyId) && (f.tum || f.atanmamis))
  const tumFirma = new Set(ayarlar.filter((f) => f.tum).map((f) => f.companyId))
  return {
    tum_tesisler: false,
    tesisler: t.tesisler
      .filter((x) => firmaKapsaminda(t, x.companyId) && !tumFirma.has(x.companyId))
      .map((x) => x.id)
      .sort((a, b) => a - b),
    tesis_firmalari: ayarlar.map((f) => ({ company_id: f.companyId, tum: f.tum, atanmamis: f.atanmamis })).sort((a, b) => a.company_id - b.company_id),
  }
}

/**
 * Kayıt gövdesi HER ZAMAN tam. Devredilebilen izinler tam kapsam yoksa GİTMEZ (kutusu kilitli ve boş görünür; sunucu
 * zaten 400 verir). `siparis_kapsami` yalnız sunucu seçenekleri bildirdiyse gider (eski sunucuya bilinmeyen alan yok).
 * Tesis alanları yalnız bölüm görünürken gider; yoksa sunucu kayıtlı ayarı korur (kapsam kendiliğinden genişlemez).
 */
function govde(t: Taslak, katalog: Katalog, tesisGonder: boolean) {
  const tipAlani = katalog.tipAlani
  const kurallar = [...(t.tumTipler ? [] : [{ field: tipAlani, values: t.tipler }]), ...t.ekKurallar]
  const tam = tamKapsam(t, katalog)
  const ekranlar = t.acik.filter((k) => tam || !katalog.devir.includes(k)).sort()
  return {
    tum_firmalar: t.tumFirmalar,
    firmalar: t.tumFirmalar ? [] : [...t.firmalar].sort((a, b) => a - b),
    kurallar,
    ekranlar,
    ...(katalog.siparisKapsamlari.length > 0 ? { siparis_kapsami: t.siparis } : {}),
    ...(tesisGonder ? tesisGovdesi(t) : {}),
  }
}

/** Tur 77: tesis kapsamı bölümü. Tek düz sayfalama (firma başlığı da satır sayılır), sayfa uzamaz, ayrı kayan kutu yok. */
function TesisKapsamiAlani({
  t,
  liste,
  firms,
  kilitli,
  dusen,
  onTumu,
  onTesis,
  onFirmaAyari,
}: {
  t: Taslak
  liste: TesisSecenegi[]
  firms: Firma[]
  kilitli: boolean
  dusen: string[]
  onTumu: (tum: boolean) => void
  onTesis: (x: TesisSecenegi, secili: boolean) => void
  onFirmaAyari: (companyId: number, p: Partial<Pick<TesisFirmaAyari, 'tum' | 'atanmamis'>>) => void
}) {
  const firmaAdi = (id: number) => {
    const f = firms.find((x) => x.id === id)
    return (f && [f.code, f.name].filter(Boolean).join(' · ')) || liste.find((x) => x.companyId === id)?.firmaAd || `#${id}`
  }
  const kimlikler = t.tumFirmalar ? [...firms.map((f) => f.id), ...liste.map((x) => x.companyId)] : [...firms.filter((f) => t.firmalar.includes(f.id)).map((f) => f.id), ...t.firmalar]
  const satirlar = [...new Set(kimlikler)].flatMap((companyId) => [
    { tur: 'firma' as const, companyId, tesis: null },
    ...liste.filter((x) => x.companyId === companyId).map((tesis) => ({ tur: 'tesis' as const, companyId, tesis })),
  ])
  const sayfa = useTabloSayfasi(satirlar, TESIS_SAYFA_BOYU, t.tumTesisler)
  const ayar = (companyId: number) => t.tesisFirmalari.find((f) => f.companyId === companyId)
  const g = tesisGovdesi(t)
  const secimYok = !t.tumTesisler && 'tesisler' in g && g.tesisler.length === 0 && g.tesis_firmalari.length === 0
  const etkisiz = t.tumTesisler ? 0 : t.tesisler.filter((x) => !firmaKapsaminda(t, x.companyId)).length
  return (
    <fieldset className="dui-stack" disabled={kilitli} data-testid="tesis-kapsami">
      <legend>
        <strong>Tesis</strong>{' '}
        <Bilgi label="Tesis kapsamı: açıklama" title="Tesis kapsamı">
          <span className="dui-stack">
            <span>Firmanın tüm tesisleri: sonradan gelen tesis kendiliğinden girer, tesisi atanmamış kayıtlar da görünür.</span>
            <span>Tek tek seçimde yeni tesis kendiliğinden gelmez. Hiç seçim yapılmayan firmada kalem görünmez.</span>
            <span>Tesis kısıtlı rolde cari kayıtlar görünmez.</span>
          </span>
        </Bilgi>
      </legend>
      <Segmented
        label="Tesis"
        value={t.tumTesisler ? 'tum' : 'secili'}
        options={[
          { value: 'tum', label: 'Tüm tesisler', disabled: kilitli },
          { value: 'secili', label: 'Seçili', disabled: kilitli },
        ]}
        onChange={(v) => onTumu(v === 'tum')}
      />
      {!t.tumTesisler && (
        <div className="dui-stack" data-testid="tesis-liste">
          {sayfa.gorunen.map((s, i) => {
            if (!s.tesis) {
              const f = ayar(s.companyId)
              return (
                <div key={`firma-${s.companyId}`} className="dui-stack" role="group" aria-label={`${firmaAdi(s.companyId)} tesisleri`}>
                  <strong className="dui-num">{firmaAdi(s.companyId)}</strong>
                  {!liste.some((x) => x.companyId === s.companyId) && (
                    <span className="dui-card__sub" data-testid="tesis-bos">
                      {TESIS_YOK_METNI}
                    </span>
                  )}
                  <Checkbox
                    label="Bu firmanın tüm tesisleri"
                    hint="Sonradan gelen tesis kendiliğinden girer"
                    checked={f?.tum === true}
                    onChange={(e) => onFirmaAyari(s.companyId, { tum: e.target.checked })}
                  />
                  <Checkbox
                    label="Tesisi atanmamış kayıtları da görür"
                    checked={f?.tum === true || f?.atanmamis === true}
                    disabled={kilitli || f?.tum === true}
                    onChange={(e) => onFirmaAyari(s.companyId, { atanmamis: e.target.checked })}
                  />
                </div>
              )
            }
            const tesis = s.tesis
            const tumu = ayar(s.companyId)?.tum === true
            return (
              <Fragment key={tesis.id}>
                {/* sayfa grubun ortasından başlıyorsa satırın firması belli kalsın */}
                {i === 0 && <strong className="dui-num">{firmaAdi(s.companyId)}</strong>}
                <Checkbox
                  className="dui-yetki-alt"
                  label={<span className="dui-num">{tesis.etiket}</span>}
                  checked={tumu || t.tesisler.some((x) => x.id === tesis.id)}
                  disabled={kilitli || tumu}
                  onChange={(e) => onTesis(tesis, e.target.checked)}
                />
              </Fragment>
            )
          })}
          <TabloSayfaGezgini s={sayfa} ad="Tesisler" />
        </div>
      )}
      {secimYok && <StatusBadge kind="uyari">hiçbir tesis — bu rol hiçbir kalem görmez</StatusBadge>}
      {dusen.length > 0 && (
        <div role="status" data-testid="tesis-dusen">
          <NoticeCard kind="kismi" title="Firma kapsamı değişti: bu tesis seçimi çıktı">
            {dusen.length > TESIS_DUSEN_SINIRI
              ? `${dusen.slice(0, TESIS_DUSEN_SINIRI).join(', ')} ve ${fmtInt(dusen.length - TESIS_DUSEN_SINIRI)} seçim daha`
              : dusen.join(', ')}
          </NoticeCard>
        </div>
      )}
      {etkisiz > 0 && !kilitli && (
        <div role="status" data-testid="tesis-etkisiz">
          <NoticeCard kind="kismi" title={`Firması bu rolde olmayan ${fmtInt(etkisiz)} tesis etkisiz`}>
            Rol kaydedilince seçimden çıkar.
          </NoticeCard>
        </div>
      )}
    </fieldset>
  )
}

interface OnizlemeSonucu {
  siparisSayisi: number | null
  firmalar: 'tum' | { id: number; ad: string | null }[]
  tipler: 'tum' | string[]
  tipSayilari: { value: string; label: string; count: number }[]
  ekranSayisi: number | null
}

function parseOnizlemeSonucu(raw: unknown): OnizlemeSonucu | null {
  const o = obj(raw)
  if (!o) return null
  return {
    siparisSayisi: num(o.siparis_sayisi),
    firmalar: o.firmalar === 'tum' ? 'tum' : arr(o.firmalar).flatMap((f) => (num(obj(f)?.id) === null ? [] : [{ id: num(obj(f)?.id)!, ad: str(obj(f)?.ad) }])),
    tipler: o.siparis_tipleri === 'tum' ? 'tum' : strs(o.siparis_tipleri),
    tipSayilari: arr(o.tip_sayilari).flatMap((x) => {
      const w = obj(x)
      const value = str(w?.value)
      return value === null ? [] : [{ value, label: str(w?.label) ?? value, count: num(w?.count) ?? 0 }]
    }),
    ekranSayisi: num(o.ekran_sayisi),
  }
}

function ProfilDuzenleyici({
  profil,
  kaynak,
  profiller,
  katalog,
  firms,
  onGeri,
  onSec,
}: {
  profil: Profil | null
  kaynak: Profil | null
  profiller: Profil[]
  katalog: Katalog
  firms: Firma[]
  onGeri: () => void
  onSec: (id: number) => void
}) {
  const send = useSend()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const alanQ = useApiGet('/api/auth/veri-yetkisi/alanlar')
  const tumAlanlar = useMemo(() => parseAlanlar(alanQ.data).fields, [alanQ.data])
  const alanlar = useMemo(() => tumAlanlar.filter((a) => a.field !== katalog.tipAlani), [tumAlanlar, katalog.tipAlani])
  // Tur 49-Y2: sipariş tipi kuralının etkilediği ekranlar (tek satır ipucu; sunucu metni)
  const tipEtki = tumAlanlar.find((a) => a.field === katalog.tipAlani)?.etki ?? null
  const baslangic = useMemo(() => taslakOf(profil, kaynak, katalog), [profil, kaynak, katalog])
  const [t, setT] = useState<Taslak>(baslangic)
  const [busy, setBusy] = useState<string | null>(null)
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  const [silOnay, setSilOnay] = useState(false)
  // Gizli ekran (Mesaj 26 karar 3): başka profilde açarken BİR KEZ sorulur — onaylanan anahtar bu düzenleyicide yeniden sorulmaz
  const [gizliSoru, setGizliSoru] = useState<string | null>(null)
  const [gizliOnayli, setGizliOnayli] = useState<ReadonlySet<string>>(() => new Set())
  // Tur 77: firma kaldırılınca çıkan tesis seçimleri; sessiz düşme yok, kaydedilene kadar görünür
  const [tesisDusen, setTesisDusen] = useState<string[]>([])
  const kilitli = profil !== null && !profil.duzenlenebilir
  const tesisQ = useQuery({
    queryKey: ['api', TESIS_UCU, null],
    queryFn: ({ signal }) =>
      tesisSayfalariniTopla((sayfa) =>
        apiGet(TESIS_UCU as unknown as GetPath, (sayfa === 1 ? undefined : { query: { sayfa } }) as never, signal) as Promise<unknown>,
      ),
    enabled: katalog.tesisBoyutAcik,
    retry: false,
  })
  const tesisListesi = useMemo(() => parseTesisListesi(tesisQ.data), [tesisQ.data])
  const tesisGorunur = katalog.tesisBoyutAcik && tesisListesi.length > 0
  const body = govde(t, katalog, tesisGorunur)
  const dirty = JSON.stringify(body) !== JSON.stringify(govde(baslangic, katalog, tesisGorunur)) || t.ad !== baslangic.ad || t.aciklama !== baslangic.aciklama
  const tam = tamKapsam(t, katalog)
  const eksikKural = t.ekKurallar.some((k) => k.values.length === 0) || (!t.tumTipler && t.tipler.length === 0)

  // Canlı önizleme (kaydetmeden): sunucu sayım ucu; firma + ek kural kapsamında tip başına kayıt adedi de buradan
  // Tip seçimi henüz boşken de tip listesi (kayıt adedi) gerekir: önizleme gövdesinde boş seçim "tüm tipler" sayılır
  // (tip_sayilari tip seçiminden bağımsızdır); kayıt ise boş seçimle KAPALI kalır (eksikKural).
  const onBody = govde({ ...t, tumTipler: t.tumTipler || t.tipler.length === 0 }, katalog, tesisGorunur)
  const ekBos = t.ekKurallar.some((k) => k.values.length === 0)
  const on = useQuery({
    queryKey: ['api', '/api/auth/profiller/kapsam-onizleme', onBody],
    queryFn: async ({ signal }) => parseOnizlemeSonucu(await apiSend('POST', '/api/auth/profiller/kapsam-onizleme', { body: onBody, signal })),
    enabled: !ekBos,
    staleTime: 30_000,
    retry: false,
  })
  const acik = new Set(t.acik)
  // Gizli ekranlar ayrı blokta; sayaç ve gruplar yalnız görünür ekranlardan (Mesaj 26 karar 3: "… / 12")
  const gorunur = katalog.ekranlar.filter((e) => !GIZLI_EKRANLAR.has(e.anahtar))
  const gizli = katalog.ekranlar.filter((e) => GIZLI_EKRANLAR.has(e.anahtar))
  const ekranToplam = gorunurEkranToplami(katalog) ?? 0
  const ekranSayisi = gorunur.filter((e) => acik.has(e.anahtar)).length
  const set = (p: Partial<Taslak>) => setT((x) => ({ ...x, ...p }))
  /** Tur 77: firma kapsamı değişince dışarıda kalan firmanın tesis seçimi düşer ve söylenir (sunucu 400 verirdi; sessiz düşme yok). */
  const firmaKapsamiDegistir = (p: Pick<Taslak, 'tumFirmalar' | 'firmalar'>) => {
    if (!tesisGorunur) return set(p)
    const yeni = { ...t, ...p }
    const dusenTesis = t.tesisler.filter((x) => !firmaKapsaminda(yeni, x.companyId))
    const dusenAyar = t.tesisFirmalari.filter((f) => !firmaKapsaminda(yeni, f.companyId) && (f.tum || f.atanmamis))
    setT({
      ...yeni,
      tesisler: t.tesisler.filter((x) => firmaKapsaminda(yeni, x.companyId)),
      tesisFirmalari: t.tesisFirmalari.filter((f) => firmaKapsaminda(yeni, f.companyId)),
    })
    if (t.tumTesisler || dusenTesis.length + dusenAyar.length === 0) return
    setTesisDusen([
      ...dusenTesis.map((x) => tesisListesi.find((o) => o.id === x.id)?.etiket ?? x.etiket ?? `#${x.id}`),
      ...dusenAyar.map((f) => `${firmaKodu(f.companyId, null, firms)} ${f.tum ? 'firmasının tüm tesisleri' : 'firmasının tesisi atanmamış kayıtları'}`),
    ])
  }
  const tesisSec = (x: TesisSecenegi, secili: boolean) =>
    setT((s) => ({ ...s, tesisler: secili ? [...s.tesisler, { id: x.id, companyId: x.companyId }] : s.tesisler.filter((y) => y.id !== x.id) }))
  const tesisFirmaAyari = (companyId: number, p: Partial<Pick<TesisFirmaAyari, 'tum' | 'atanmamis'>>) =>
    setT((s) => {
      const once = s.tesisFirmalari.find((f) => f.companyId === companyId)
      return { ...s, tesisFirmalari: [...s.tesisFirmalari.filter((f) => f.companyId !== companyId), { companyId, tum: false, atanmamis: false, ...once, ...p }] }
    })
  const ekranAc = (k: string, ac: boolean) =>
    setT((x) => {
      const n = new Set(x.acik)
      if (ac) n.add(k)
      else {
        n.delete(k)
        // bağlı özel anahtar (Ekip → Kişi bazlı veri) ekranla birlikte kapanır
        for (const o of katalog.ozel) if (o.bagliEkran === k) n.delete(o.anahtar)
      }
      return { ...x, acik: [...n] }
    })
  const ozelSerbest = katalog.ozel.filter((o) => o.bagliEkran === null)
  // Mesaj 38: "Sütunlar" bölmesi — satınalmacı adı + Excel; kalan serbest izinler (rapor) "Diğer"de
  const sutunAnahtarlari = [SATINALMACI_ADI, EXCEL].flatMap((k) => katalog.ozel.filter((o) => o.anahtar === k && o.bagliEkran === null))
  const digerSerbest = ozelSerbest.filter((o) => o.anahtar !== SATINALMACI_ADI && o.anahtar !== EXCEL)
  /** Tur 47-O: Siparişler'den bölünen ekranlar (Açık siparişler, Talepler) bu hazır seçimde Siparişler'le birlikte açılır */
  const SIPARIS_HAZIR = new Set(['ozet', 'siparisler', 'acik_siparisler', 'talepler'])
  const veriEkranlari = gorunur.filter((e) => !e.yalnizYonetici).map((e) => e.anahtar)
  // Hazır ayarlar ve "başka profilden kopyala" gizli ekranın durumunu DEĞİŞTİRMEZ (yalnız kendi anahtarıyla, onayla açılır)
  const korunan = (k: string) => ozelSerbest.some((o) => o.anahtar === k) || GIZLI_EKRANLAR.has(k)
  const hazir = (anahtarlar: string[]) => set({ acik: [...anahtarlar, ...t.acik.filter(korunan)] })
  const gruplar = [...new Set(gorunur.map((e) => e.grup))]
  const gizliAc = (k: string, ac: boolean) => {
    if (ac && !gizliOnayli.has(k)) return setGizliSoru(k)
    ekranAc(k, ac)
  }
  const kpiGruplari = new Set<string>(gruplar.filter((g) => g === 'İzle' || g === 'Analiz'))

  async function kaydet() {
    if (!t.ad.trim()) return setNote({ ok: false, text: 'Rol adı gerekli' })
    setBusy('kaydet')
    setNote(null)
    const tamGovde = { ad: t.ad.trim(), aciklama: t.aciklama.trim() || null, ...body }
    try {
      const refresh = ['/api/auth/profiller' as const, '/api/auth/users' as const]
      if (profil) {
        await send('PUT', '/api/auth/profiller/{pid}', { path: { pid: profil.id }, body: tamGovde }, refresh)
        setNote({ ok: true, text: 'Rol kaydedildi' })
        setTesisDusen([])
      } else {
        const r = obj(await send('POST', '/api/auth/profiller', { body: tamGovde }, refresh))
        const id = num(r?.id) ?? num(obj(r?.profil)?.id)
        if (id !== null) onSec(id)
        else onGeri()
      }
      void qc.invalidateQueries({ queryKey: ME_KEY })
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
    } finally {
      setBusy(null)
    }
  }

  async function kopyala() {
    if (!profil) return
    setBusy('kopya')
    setNote(null)
    try {
      const r = obj(await send('POST', '/api/auth/profiller/{pid}/kopyala', { path: { pid: profil.id }, body: {} }, ['/api/auth/profiller']))
      const id = num(r?.id) ?? num(obj(r?.profil)?.id)
      if (id !== null) onSec(id)
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
    } finally {
      setBusy(null)
    }
  }

  async function sil() {
    if (!profil) return
    setBusy('sil')
    try {
      await send('DELETE', '/api/auth/profiller/{pid}', { path: { pid: profil.id } }, ['/api/auth/profiller', '/api/auth/users'])
      setSilOnay(false)
      onGeri()
    } catch (e) {
      setSilOnay(false)
      const d = e instanceof SendError ? obj(e.detail) : null
      setNote({ ok: false, text: d && Array.isArray(d.kullanicilar) ? `Silinemez · ${strs(d.kullanicilar).join(', ')}` : errorText(e) })
    } finally {
      setBusy(null)
    }
  }

  async function onizle() {
    if (!profil) return
    setBusy('onizle')
    setNote(null)
    try {
      await onizlemeyiBaslat(qc, profil.id)
      navigate({ pathname: '/' })
    } catch (e) {
      // Tur 53 P2: "yalnız kendi" rolün kişisi yok → sunucu 409 (ERP adı bağlı değil); açık neden
      setNote({ ok: false, text: e instanceof ApiError && e.status === 409 ? ONIZLEME_KENDI_MESAJI : errorText(e) })
      setBusy(null)
    }
  }

  const onData = on.data ?? null
  const firmaMetni = t.tumFirmalar ? 'Tüm firmalar' : t.firmalar.length ? t.firmalar.map((id) => [firmaKodu(id, null, firms), firms.find((f) => f.id === id)?.name].filter(Boolean).join(' · ')).join(', ') : 'hiçbir firma'
  const ekMetni = t.ekKurallar.map((k) => k.values.map((v) => alanlar.find((a) => a.field === k.field)?.values.find((x) => x.value === v)?.label ?? v).join(', ')).filter(Boolean)
  const kullaniciSayisi = profil?.kullaniciSayisi ?? 0
  // Önizleme cümlesinin tesis parçası: bölüm görünürken taslaktan; değilse kayıtlı kapsamdan (yetki kapıdan bağımsız)
  const tesisTaslak = tesisGovdesi(t)
  const tesisMetni = !tesisGorunur
    ? tesisParcasi(profil ?? { tumTesisler: true })
    : !('tesisler' in tesisTaslak)
      ? null
      : tesisKapsamMetni(
          new Set([...tesisTaslak.tesisler, ...tesisListesi.filter((x) => firmaKapsaminda(t, x.companyId) && tesisTaslak.tesis_firmalari.some((f) => f.tum && f.company_id === x.companyId)).map((x) => x.id)]).size,
          tesisTaslak.tesis_firmalari.length > 0,
        )

  return (
    <div className="dui-stack" data-testid="profil-duzenleyici">
      {/* Tur 61-A (K8): yol izi yalnız çerçevede (AyarFrame); rolün adı aşağıdaki kart başlığında */}
      <span>
        <Button variant="ghost" icon="arrow-left" onClick={onGeri}>
          Roller
        </Button>
      </span>
      <Card
        title={
          <span className="dui-yetki-baslik">
            {profil?.tur === 'yerlesik' && <Icon name="lock" />}
            {profil ? (profil.tur === 'ozel' ? `Özel kapsam · ${profil.kullanicilar.join(', ')}` : profil.ad) : t.ad.trim() || 'Yeni rol'}
            {profil && <span className="dui-card__sub dui-num">{`${fmtInt(kullaniciSayisi)} kişi`}</span>}
          </span>
        }
        right={
          <span className="dui-ekip-eylem">
            {profil && (
              <Button icon="eye" onClick={() => void onizle()} disabled={busy !== null} data-testid="profille-onizle">
                Gözüyle bak
              </Button>
            )}
            {kilitli ? (
              <Button icon="layers" onClick={() => void kopyala()} disabled={busy !== null}>
                Kopyala
              </Button>
            ) : (
              <Button variant="primary" onClick={() => void kaydet()} disabled={busy !== null || !dirty || eksikKural || !t.ad.trim()} data-testid="rol-kaydet">
                {busy === 'kaydet' ? 'Kaydediliyor…' : profil && kullaniciSayisi > 0 ? `Kaydet · ${fmtInt(kullaniciSayisi)} kişiyi etkiler` : 'Kaydet'}
              </Button>
            )}
          </span>
        }
      >
        {kilitli ? (
          <span className="dui-card__sub">Yerleşik rol düzenlenmez ve silinmez; kopyalanarak yeni rol açılır.</span>
        ) : (
          <div className="dui-grid-2">
            <Field label="Rol adı">
              <TextInput value={t.ad} maxLength={80} onChange={(e) => set({ ad: e.target.value })} autoComplete="off" />
            </Field>
            <Field label="Açıklama">
              <TextInput value={t.aciklama} maxLength={300} onChange={(e) => set({ aciklama: e.target.value })} autoComplete="off" />
            </Field>
          </div>
        )}
        {/* Önizleme satırı — rolün etkisi tek cümlede, her değişiklikte sunucudan güncellenir */}
        <p className="dui-yetki-onizleme" aria-live="polite" data-testid="profil-onizleme">
          <span className="dui-card__sub">Bu roldeki kişi:</span> <span className="dui-num">{firmaMetni}</span>
          {tesisMetni && <span className="dui-num" data-testid="onizleme-tesis">{` · ${tesisMetni}`}</span>}
          {' · '}
          <span className="dui-num">{t.tumTipler ? 'tüm' : t.tipler.join(', ') || '—'}</span> siparişleri
          {t.siparis === 'kendi' && ' · yalnız kendi siparişleri (kişiye bağlı ERP satınalmacı adları)'}
          {ekMetni.length > 0 && ` · ${ekMetni.join(' · ')}`}
          {` · ${fmtInt(ekranSayisi)} ekran`}
          {on.isFetching && <span className="dui-card__sub"> · hesaplanıyor…</span>}
          {on.isError && <span className="dui-field__error"> · önizleme alınamadı: {errorText(on.error)}</span>}
        </p>
      </Card>

      <Card title="Ekranlar" right={<span className="dui-num" data-testid="ekran-sayaci">{`${fmtInt(ekranSayisi)} / ${fmtInt(ekranToplam)} ekran`}</span>}>
        {!kilitli && (
          <span className="dui-ekip-eylem dui-yetki-hazir">
            <Button onClick={() => hazir(veriEkranlari)}>Tümünü aç</Button>
            <Button onClick={() => hazir(veriEkranlari.filter((k) => SIPARIS_HAZIR.has(k)))}>Yalnız özet ve siparişler</Button>
            <Button onClick={() => hazir(katalog.ekranlar.filter((e) => !e.yalnizYonetici && !katalog.devir.includes(e.anahtar) && kpiGruplari.has(e.grup)).map((e) => e.anahtar))}>Yalnız KPI ekranları</Button>
            <Select
              aria-label="Başka rolden kopyala"
              value=""
              options={[
                { value: '', label: 'Başka rolden kopyala' },
                ...profiller.filter((p) => p.id !== profil?.id && p.tur !== 'ozel').map((p) => ({ value: String(p.id), label: p.ad })),
              ]}
              onChange={(e) => {
                const p = profiller.find((x) => String(x.id) === e.target.value)
                if (p) set({ acik: [...p.ekranlar.filter((k) => veriEkranlari.includes(k)), ...p.ozelAnahtarlar, ...t.acik.filter((k) => GIZLI_EKRANLAR.has(k))] })
              }}
            />
            {gizli.length > 0 && (
              <Bilgi label="Hazır ayarlar: gizli ekran" title="Toplu düğmeler ve gizli ekran">
                Bu düğmeler ve başka rolden kopyalama gizli ekranı açmaz ve kapatmaz; gizli ekran yalnız kendi anahtarıyla, onayla
                değişir.
              </Bilgi>
            )}
          </span>
        )}
        <div className="dui-yetki-ekranlar" data-testid="rol-ekranlar">
          {gruplar.map((g) => {
            const ekr = gorunur.filter((e) => e.grup === g)
            return (
              <fieldset key={g} className="dui-stack" disabled={kilitli}>
                <legend>
                  <strong>{g}</strong> <span className="dui-card__sub dui-num">{`${fmtInt(ekr.filter((e) => acik.has(e.anahtar) && (tam || !katalog.devir.includes(e.anahtar))).length)} / ${fmtInt(ekr.length)}`}</span>
                </legend>
                {ekr.map((e) => {
                  // Tur 53 P2 (S1=B): devredilebilen izin yalnız tam veri kapsamlı rolde açılır; kapsamlı rolde kilit + neden
                  const devir = katalog.devir.includes(e.anahtar)
                  const devirKilit = devir && !tam
                  return (
                    <div key={e.anahtar} className="dui-stack dui-yetki-ekran">
                      <Checkbox
                        label={e.ad}
                        hint={e.yalnizYonetici ? 'yalnız Yönetici' : devir && !devirKilit ? 'tam veri kapsamında' : undefined}
                        checked={acik.has(e.anahtar) && !devirKilit}
                        disabled={kilitli || e.yalnizYonetici || devirKilit}
                        onChange={(x) => ekranAc(e.anahtar, x.target.checked)}
                      />
                      {devirKilit && (
                        <span className="dui-card__sub" data-testid={`devir-kilit-${e.anahtar}`}>
                          <Icon name="lock" size={12} /> {t.tumTesisler ? DEVIR_KILIT_NEDENI : DEVIR_KILIT_TESIS_NEDENI}
                        </span>
                      )}
                      {katalog.ozel
                        .filter((o) => o.bagliEkran === e.anahtar)
                        .map((o) => (
                          <Checkbox
                            key={o.anahtar}
                            className="dui-yetki-alt"
                            label={o.ad}
                            checked={acik.has(o.anahtar)}
                            disabled={kilitli || !acik.has(e.anahtar)}
                            onChange={(x) => ekranAc(o.anahtar, x.target.checked)}
                          />
                        ))}
                    </div>
                  )
                })}
              </fieldset>
            )
          })}
          {gizli.length > 0 && (
            <fieldset className="dui-stack" disabled={kilitli} data-testid="gizli-ekranlar">
              <legend>
                <strong>Gizli ekranlar</strong>{' '}
                <Bilgi label="Gizli ekranlar: açıklama" title="Gizli ekranlar">
                  <span className="dui-stack">
                    <span>Kapalı olduğu rolde menüde, aramada ve kısayolda hiç görünmez; adres yazılırsa “Sayfa bulunamadı” açılır.</span>
                    <span>Yönetici rolünde her zaman açık, İzleyici’de her zaman kapalıdır. Ekran sayısına girmez.</span>
                  </span>
                </Bilgi>
              </legend>
              {gizli.map((e) => {
                const yon = profil?.yonetici === true
                const acikMi = yon || acik.has(e.anahtar)
                const kisi = profil?.kullaniciSayisi ?? 0
                return (
                  <Checkbox
                    key={e.anahtar}
                    label={e.ad}
                    hint={
                      yon
                        ? 'Yönetici rolünde her zaman açık'
                        : kilitli
                          ? 'bu rolde kapalı'
                          : acikMi
                            ? kisi > 0
                              ? `${fmtInt(kisi)} kişi görür`
                              : 'bu role atanan herkes görür'
                            : 'kimse görmez'
                    }
                    checked={acikMi}
                    disabled={kilitli}
                    onChange={(x) => gizliAc(e.anahtar, x.target.checked)}
                  />
                )
              })}
            </fieldset>
          )}
        </div>
      </Card>

      <div className="dui-grid-2 dui-yetki-bloklar">
        <Card
          title="Veri kapsamı"
          info={
            <Bilgi label="Koşullar nasıl birleşir" title="Koşullar nasıl birleşir">
              <span className="dui-stack">
                <span>Farklı alanlar VE ile birleşir: siparişler ve firma ve sipariş tipi ve ek kurallar.</span>
                <span>Bir alanın değerleri VEYA ile: seçilen tiplerden herhangi biri.</span>
                <span>Bugünkü süzgeç davranışıyla aynı. Kısıtlı alanı boş kayıt görünmez.</span>
              </span>
            </Bilgi>
          }
        >
          {katalog.siparisKapsamlari.length > 0 && (
            <fieldset className="dui-stack" disabled={kilitli} data-testid="siparis-kapsami">
              <legend>
                <strong>Siparişler</strong>
              </legend>
              <Segmented
                label="Siparişler"
                value={t.siparis}
                options={katalog.siparisKapsamlari.map((o) => ({ value: o.deger, label: o.ad, disabled: kilitli }))}
                onChange={(v) => set({ siparis: v === 'kendi' ? 'kendi' : 'tumu' })}
              />
              <span className="dui-card__sub">Kendi = kişiye bağlı ERP satınalmacı adları. Adı bağlı olmayan kişi sipariş görmez; açık uyarı görür.</span>
            </fieldset>
          )}
          <fieldset className="dui-stack" disabled={kilitli}>
            <legend>
              <strong>Firma</strong>
            </legend>
            <Segmented
              label="Firma"
              value={t.tumFirmalar ? 'tum' : 'secili'}
              options={[
                { value: 'tum', label: 'Tüm firmalar', disabled: kilitli },
                { value: 'secili', label: 'Seçili', disabled: kilitli },
              ]}
              onChange={(v) => firmaKapsamiDegistir({ tumFirmalar: v === 'tum', firmalar: t.firmalar })}
            />
            {!t.tumFirmalar &&
              firms.map((f) => (
                <Checkbox
                  key={f.id}
                  label={<span className="dui-num">{[f.code, f.name].filter(Boolean).join(' · ') || `#${f.id}`}</span>}
                  checked={t.firmalar.includes(f.id)}
                  onChange={(e) => firmaKapsamiDegistir({ tumFirmalar: false, firmalar: e.target.checked ? [...t.firmalar, f.id] : t.firmalar.filter((x) => x !== f.id) })}
                />
              ))}
            {!t.tumFirmalar && t.firmalar.length === 0 && <StatusBadge kind="uyari">hiçbir firma — bu profil hiçbir veri görmez</StatusBadge>}
          </fieldset>
          {tesisQ.isLoading && <Skeleton layout="satirlar" satir={2} label="Tesisler yükleniyor" />}
          {tesisQ.isError && (
            <NoticeCard kind="hata" title="Tesis listesi alınamadı">
              Kayıtlı tesis ayarı korunur · {errorText(tesisQ.error)}
            </NoticeCard>
          )}
          {tesisGorunur && (
            <TesisKapsamiAlani
              t={t}
              liste={tesisListesi}
              firms={firms}
              kilitli={kilitli}
              dusen={tesisDusen}
              onTumu={(tum) => {
                set({ tumTesisler: tum })
                if (tum) setTesisDusen([])
              }}
              onTesis={tesisSec}
              onFirmaAyari={tesisFirmaAyari}
            />
          )}
          <fieldset className="dui-stack" disabled={kilitli}>
            <legend>
              <strong>Sipariş tipi</strong>
            </legend>
            <Segmented
              label="Sipariş tipi"
              value={t.tumTipler ? 'tum' : 'secili'}
              options={[
                { value: 'tum', label: 'Tüm tipler', disabled: kilitli },
                { value: 'secili', label: 'Seçili', disabled: kilitli || (onData !== null && onData.tipSayilari.length === 0 && t.tipler.length === 0), reason: onData && onData.tipSayilari.length === 0 ? 'Sipariş tipi verisi yok' : undefined },
              ]}
              onChange={(v) => set({ tumTipler: v === 'tum' })}
            />
            {!t.tumTipler && tipEtki && <span className="dui-card__sub" data-testid="kural-etki">{tipEtki}</span>}
            {!t.tumTipler &&
              (onData === null ? (
                on.isPending && !ekBos ? (
                  <Skeleton layout="satirlar" satir={2} label="Tipler yükleniyor" />
                ) : (
                  t.tipler.map((v) => <Checkbox key={v} label={<span className="dui-num">{v}</span>} checked onChange={() => set({ tipler: t.tipler.filter((x) => x !== v) })} />)
                )
              ) : (
                [...onData.tipSayilari, ...t.tipler.filter((v) => !onData.tipSayilari.some((x) => x.value === v)).map((v) => ({ value: v, label: v, count: 0 }))].map((x) => (
                  <Checkbox
                    key={x.value}
                    label={
                      <>
                        <span className="dui-num">{x.value}</span> {x.label !== x.value && x.label}
                      </>
                    }
                    hint={<span className="dui-num">{fmtInt(x.count)}</span>}
                    checked={t.tipler.includes(x.value)}
                    onChange={(e) => set({ tipler: e.target.checked ? [...t.tipler, x.value] : t.tipler.filter((v) => v !== x.value) })}
                  />
                ))
              ))}
            {onData !== null && onData.tipSayilari.length === 0 && t.tumTipler && <NoData />}
          </fieldset>
          <fieldset className="dui-stack" disabled={kilitli}>
            <legend>
              <strong>Ek kapsam</strong>
            </legend>
            {t.ekKurallar.map((k, i) => (
              <KuralSatiri
                key={k.field}
                kural={k}
                alan={alanlar.find((a) => a.field === k.field)}
                onChange={(values) => set({ ekKurallar: t.ekKurallar.map((x, j) => (j === i ? { ...x, values } : x)) })}
                onRemove={() => set({ ekKurallar: t.ekKurallar.filter((_, j) => j !== i) })}
              />
            ))}
            {!kilitli && alanQ.isError && <NoticeCard kind="hata" title="Alan listesi alınamadı" />}
            {!kilitli && alanlar.some((a) => !t.ekKurallar.some((k) => k.field === a.field)) && (
              <Select
                aria-label="Kural ekle"
                value=""
                options={[{ value: '', label: 'Kural ekle' }, ...alanlar.filter((a) => !t.ekKurallar.some((k) => k.field === a.field)).map((a) => ({ value: a.field, label: a.label }))]}
                onChange={(e) => e.target.value && set({ ekKurallar: [...t.ekKurallar, { field: e.target.value, values: [] }] })}
              />
            )}
          </fieldset>
        </Card>

        <Card title="Sütunlar">
          {sutunAnahtarlari.length > 0 ? (
            <fieldset className="dui-stack" disabled={kilitli} data-testid="rol-sutunlar">
              <legend className="dui-sr">Sütunlar</legend>
              {sutunAnahtarlari.map((o) => (
                <Checkbox
                  key={o.anahtar}
                  label={o.anahtar === SATINALMACI_ADI ? 'Satınalmacı adlarını görür' : 'Excel indirir'}
                  hint={
                    o.anahtar === SATINALMACI_ADI
                      ? 'Kapalıysa satınalmacı sütunu, süzgeci ve Excel sütunu bu rolde hiç yok.'
                      : 'Tablolardaki Excel düğmesi.'
                  }
                  checked={acik.has(o.anahtar)}
                  disabled={kilitli}
                  onChange={(x) => ekranAc(o.anahtar, x.target.checked)}
                />
              ))}
            </fieldset>
          ) : (
            <NoData />
          )}
          {digerSerbest.length > 0 && (
            <fieldset className="dui-stack" disabled={kilitli}>
              <legend>
                <strong>Diğer</strong>
              </legend>
              {digerSerbest.map((o) => (
                <Checkbox
                  key={o.anahtar}
                  label={o.ad}
                  hint={o.aciklama ?? undefined}
                  checked={acik.has(o.anahtar)}
                  disabled={kilitli}
                  onChange={(x) => ekranAc(o.anahtar, x.target.checked)}
                />
              ))}
            </fieldset>
          )}
        </Card>
      </div>

      {note && <ResultNote ok={note.ok}>{note.text}</ResultNote>}
      {profil && (
        <div className="dui-toolbar">
          {profil.tur !== 'yerlesik' && (
            <span className="dui-ekip-eylem">
              <Button icon="circle-x" disabled={!profil.silinebilir || busy !== null} onClick={() => setSilOnay(true)} data-testid="profil-sil">
                Rolü sil
              </Button>
              {!profil.silinebilir && profil.kullanicilar.length > 0 && (
                <Bilgi label="Neden silinemez" title={`Silinemez · ${fmtInt(profil.kullaniciSayisi)} kişi bu rolde`} testId="sil-neden">
                  <span className="dui-stack">
                    <span>{profil.kullanicilar.join(', ')}</span>
                    <span>Önce bu kişileri başka bir role taşıyın.</span>
                  </span>
                </Bilgi>
              )}
            </span>
          )}
          {profil.olusturma && <span className="dui-card__sub dui-toolbar__end">Oluşturuldu {profil.olusturma.slice(0, 10).split('-').reverse().join('.')}</span>}
        </div>
      )}

      <Dialog
        open={gizliSoru !== null}
        icon="eye"
        title={`${gizli.find((e) => e.anahtar === gizliSoru)?.ad ?? 'Gizli ekran'} bu rolde açılsın mı?`}
        onClose={() => setGizliSoru(null)}
        footerNote="Odak “Vazgeç”te başlar"
        actions={
          <>
            <Button data-autofocus onClick={() => setGizliSoru(null)}>
              Vazgeç
            </Button>
            <Button
              variant="primary"
              onClick={() => {
                if (gizliSoru) {
                  const k = gizliSoru
                  setGizliOnayli((x) => new Set([...x, k]))
                  ekranAc(k, true)
                }
                setGizliSoru(null)
              }}
            >
              Aç
            </Button>
          </>
        }
      >
        <DialogPoint icon="user" tone="uyari">
          {profil && profil.kullanicilar.length > 0
            ? `Kaydedince görecek: ${profil.kullanicilar.join(', ')}`
            : 'Bu rolde henüz kişi yok; sonradan atanan herkes görecek.'}
        </DialogPoint>
        <DialogPoint icon="triangle-alert" tone="uyari">
          Dikkat: ekranda alıcı ve onaylayan adları var.
        </DialogPoint>
      </Dialog>

      <Dialog
        open={silOnay && profil !== null}
        icon="circle-x"
        title={`${profil?.ad ?? ''} silinsin mi?`}
        onClose={() => setSilOnay(false)}
        footerNote="Odak “Vazgeç”te başlar"
        actions={
          <>
            <Button data-autofocus onClick={() => setSilOnay(false)}>
              Vazgeç
            </Button>
            <Button disabled={busy !== null} onClick={() => void sil()}>
              Sil
            </Button>
          </>
        }
      >
        <DialogPoint icon="check" tone="iyi">
          Bu rolde kişi yok.
        </DialogPoint>
      </Dialog>
    </div>
  )
}
