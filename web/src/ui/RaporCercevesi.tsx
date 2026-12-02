/**
 * Mesaj 39 (Tur 50-A) — tek rapor çerçevesi. Her rapor türü (hazır, kurulan, kayıtlı, paylaşılan, gelen) AYNI sırayı
 * izler: eylem çubuğu (başlık + soru) → parametreler → cevap + KPI → tablo → toplam + sayfalama → Dayanak. Türden türe
 * değişen yalnız tür rozeti ve kilitli eylemler.
 *
 * Eylem çubuğu (karar 4): Excel · PDF │ Paylaş · Zamanla │ Kaydet · Düzenle / Benzerini kur │ Yıldız — ad ve sıra hiç
 * değişmez. Kullanılamayan eylem GİZLENMEZ: kesik çizgili ve kilitli görünür; nedeni ipucunda ve çubuğun ikinci
 * satırında. Masaüstü/tablette çubuk sayfaya yapışık (Tur 49-T: iç dikey kaydırma yok — sayfa kayar, çubuk ve tablo
 * başlığı yapışık, sayfalama tablonun altında ve uzun tabloda alta yapışık). Telefonda tek "Eylemler" düğmesi → alt
 * sayfada aynı 7 eylem, aynı sıra, kilitliler nedeniyle.
 *
 * Bileşen iş kuralı bilmez: hangi eylemin neden kilitli olduğunu sayfa söyler (kayıtlı mı, sahibi mi, Excel izni,
 * kilitli rapor). Rol izinleri (`izinler`: paylaş / zamanla / rapor kur) yalnız kilit nedenini doldurur; varsayılan açık.
 */
import { useState, type ReactNode } from 'react'
import { Icon, type IconName } from './Icon'
import { Button } from './Controls'
import { Dialog } from './Dialog'
import { useMedia, MQ_PHONE } from './useMedia'
import { ACTIONS, ActionBar, type Eylemler, type OzelEylem } from './ActionBar'
import { PageFrame, Pagination, useSayfalama, type SayfaDurumu } from './PageFrame'
import { RaporTabloSikiContext } from './TabloArama'

export type RaporEylemAnahtari = 'excel' | 'pdf' | 'paylas' | 'zamanla' | 'kaydet' | 'duzenle' | 'yildiz'

/**
 * Sabit sıra; grup ayracı (│) `ayrac: true` olan eylemden SONRA. Mesaj 40 (Tur 52 P0): sıra ve ikonlar eylem
 * sözlüğünden (`ACTIONS`) — Excel · PDF │ Paylaş · Zamanla │ Düzenle/Benzerini kur · Yıldız (sayfaya özgü) │ Kaydet.
 */
export const RAPOR_EYLEMLERI: readonly { anahtar: RaporEylemAnahtari; ad: string; icon: IconName; ayrac?: boolean }[] = [
  { anahtar: 'excel', ad: ACTIONS.excel.ad, icon: ACTIONS.excel.ikon },
  { anahtar: 'pdf', ad: ACTIONS.pdf.ad, icon: ACTIONS.pdf.ikon, ayrac: true },
  { anahtar: 'paylas', ad: ACTIONS.paylas.ad, icon: ACTIONS.paylas.ikon },
  { anahtar: 'zamanla', ad: ACTIONS.zamanla.ad, icon: ACTIONS.zamanla.ikon, ayrac: true },
  { anahtar: 'duzenle', ad: ACTIONS.duzenle.ad, icon: ACTIONS.duzenle.ikon },
  { anahtar: 'yildiz', ad: 'Yıldız', icon: 'star', ayrac: true },
  { anahtar: 'kaydet', ad: ACTIONS.kaydet.ad, icon: ACTIONS.kaydet.ikon },
]

export interface RaporEylemi {
  onClick?: () => void
  /** kilit nedeni — doluysa eylem kesik çizgili + kilitli, neden ipucunda ve ikinci satırda */
  kilit?: string | null
  /** yalnız Yıldız: yıldızlı mı */
  basili?: boolean
  /** yalnız 6. yuva: "Düzenle" ya da "Benzerini kur" (diğer eylemlerin adı sabittir) */
  ad?: 'Düzenle' | 'Benzerini kur' | 'Kendin kur’da aç'
  /** eylem bu görünümde hiç çizilmez (kilitli değil, yok); işi başka bir eyleme devredildiyse */
  gizli?: boolean
  /** açık eylemin ek ipucu (ör. "Kopyanız olarak kaydedilir") */
  ipucu?: string
  /** indirme adresi (Excel) — düğmede `data-url` (denetim ve test için; indirme `onClick`te) */
  url?: string
  /** yalnız Kaydet: `false` → birincil değil (sayfanın başka bir birincili varsa — ör. sihirbazın İleri'si; M40 en çok 1) */
  birincil?: boolean
}
export type RaporEylemleri = Partial<Record<RaporEylemAnahtari, RaporEylemi>>

/** Rol izinleri (rapor.paylas · rapor.zamanla · rapor.kur) — kaynağı sayfa/kanca; varsayılan açık. */
export interface RaporIzinleri {
  paylas?: boolean
  zamanla?: boolean
  /** kaydet / kopyala / düzenle / benzerini kur */
  kur?: boolean
}
export const ROL_KILIDI = {
  paylas: 'Rolünüz paylaşmaya izin vermiyor',
  zamanla: 'Rolünüz zamanlamaya izin vermiyor',
  kur: 'Rolünüz rapor kurmaya izin vermiyor',
} as const
const YOK = 'Bu raporda yok'

export interface EylemDurumu {
  anahtar: RaporEylemAnahtari
  ad: string
  icon: IconName
  ayrac: boolean
  kilit: string | null
  basili: boolean
  ipucu: string | null
  url: string | null
  onClick?: () => void
  birincil?: boolean
  gizli?: boolean
}

/** Saf: 7 eylemin son durumu (sıra sabit). Rol kilidi sayfanın kilidinden ÖNCE gelir (kaydetmek rol kilidini açmaz). */
export function eylemDurumlari(eylemler: RaporEylemleri, izinler: RaporIzinleri = {}): EylemDurumu[] {
  const rol: Partial<Record<RaporEylemAnahtari, string>> = {
    ...(izinler.paylas === false ? { paylas: ROL_KILIDI.paylas } : {}),
    ...(izinler.zamanla === false ? { zamanla: ROL_KILIDI.zamanla } : {}),
    ...(izinler.kur === false ? { kaydet: ROL_KILIDI.kur, duzenle: ROL_KILIDI.kur } : {}),
  }
  return RAPOR_EYLEMLERI.map((e) => {
    const x = eylemler[e.anahtar]
    const kilit = rol[e.anahtar] ?? (x ? (x.kilit ?? null) : YOK)
    return {
      anahtar: e.anahtar,
      ad: e.anahtar === 'duzenle' && x?.ad ? x.ad : e.ad,
      icon: e.icon,
      ayrac: e.ayrac === true,
      kilit: kilit || (x?.onClick ? null : YOK),
      basili: x?.basili === true,
      ipucu: x?.ipucu ?? null,
      url: x?.url ?? null,
      onClick: x?.onClick,
      birincil: x?.birincil,
      ...(x?.gizli ? { gizli: true } : {}),
    }
  })
}

/** İkinci satır: aynı nedenli kilitler tek maddede ("Paylaş, Zamanla ve Yıldız: Önce kaydedin"). */
export function kilitSatiri(d: readonly EylemDurumu[]): { neden: string; adlar: string }[] {
  const m = new Map<string, string[]>()
  d.forEach((e) => {
    if (e.kilit) m.set(e.kilit, [...(m.get(e.kilit) ?? []), e.ad])
  })
  return [...m].map(([neden, adlar]) => ({
    neden,
    adlar: adlar.length > 1 ? `${adlar.slice(0, -1).join(', ')} ve ${adlar[adlar.length - 1]}` : (adlar[0] ?? ''),
  }))
}

/** Rapor eylemleri → eylem sözlüğü (ActionBar) girdisi. "Benzerini kur" ve "Yıldız" sayfaya özgü eylemlerdir (grup 3). */
export function raporEylemSozlugu(d: readonly EylemDurumu[]): { eylemler: Eylemler; ozel: OzelEylem[] } {
  const eylemler: Eylemler = {}
  const ozel: OzelEylem[] = []
  for (const e of d) {
    const ortak = { onClick: e.onClick, kilit: e.kilit, ipucu: e.ipucu ?? undefined }
    if (e.anahtar === 'yildiz') ozel.push({ anahtar: 'yildiz', ad: e.ad, ikon: e.icon, basili: e.basili, ...ortak })
    else if (e.anahtar === 'duzenle' && e.ad !== ACTIONS.duzenle.ad) ozel.unshift({ anahtar: 'duzenle', ad: e.ad, ikon: 'columns-3', ...ortak })
    else eylemler[e.anahtar] = { ...ortak, url: e.url, ...(e.birincil === false ? { birincil: false } : {}) }
  }
  return { eylemler, ozel }
}

/**
 * Eylem çubuğu: solda yol + başlık (h1) + tür rozeti, sağda 7 eylem; ikinci satırda soru ve kilit nedenleri.
 * `ek`: başlık ile eylemler arasındaki sayfa denetimleri (görünüm seçici, yoğunluk, açıklama ipucu…).
 */
export function EylemCubugu({
  yol,
  baslik,
  baslikId = 'sayfa-baslik',
  baslikIpucu,
  baslikEki,
  tur,
  turIpucu,
  turTestId,
  soru,
  ek,
  eylemler,
  izinler,
  excelCubukta = false,
  adAyriSatir = false,
}: {
  yol?: ReactNode
  baslik: ReactNode
  baslikId?: string
  baslikIpucu?: string
  /** başlığın hemen yanında, h1'in DIŞINDA (ör. "kaydedilmemiş değişiklik" noktası — başlığın adına karışmaz) */
  baslikEki?: ReactNode
  /** tür rozeti: "hazır rapor" · "kayıtlı" · "paylaşılan" · "gelen" … */
  tur?: ReactNode
  /** rozetin açıklaması: ipucunda + ekran okuyucuya */
  turIpucu?: string
  turTestId?: string
  soru?: ReactNode
  ek?: ReactNode
  eylemler: RaporEylemleri
  izinler?: RaporIzinleri
  /** Tur 84: yalnız gelen rapor açar (orada Excel gelen kaydın ekidir); diğer raporlarda Tur 56 kuralı, çubukta yok */
  excelCubukta?: boolean
  /** Tur 85: telefonda ad kendi satırında (en çok iki satır), rozet ve düğmeler altta — adı uzun, eylemi az olan gelen rapor */
  adAyriSatir?: boolean
}) {
  const telefon = useMedia(MQ_PHONE)
  const d = eylemDurumlari(eylemler, izinler).filter((e) => !e.gizli)
  const kilitler = kilitSatiri(d)
  const sozluk = raporEylemSozlugu(d)
  return (
    <header className={adAyriSatir ? 'dui-eylem-cubugu dui-eylem-cubugu--ad-satir' : 'dui-eylem-cubugu'} data-testid="rapor-eylem-cubugu">
      <div className="dui-eylem-cubugu__ust">
        <span className="dui-pagerow__path dui-eylem-cubugu__baslik">
          {yol}
          <h1 id={baslikId} className="dui-pagerow__name" title={baslikIpucu}>
            {baslik}
          </h1>
          {baslikEki}
          {tur && (
            <span className="dui-eylem-cubugu__tur dui-noprint" data-testid={turTestId ?? 'rapor-tur-rozeti'}>
              <span className="dui-chip" title={turIpucu}>
                <span className="dui-chip__label">{tur}</span>
              </span>
              {turIpucu && <span className="dui-sr">{turIpucu}</span>}
            </span>
          )}
        </span>
        {ek && <span className="dui-eylem-cubugu__ek dui-noprint">{ek}</span>}
        <ActionBar {...sozluk} excelCubukta={excelCubukta} label="Rapor eylemleri" testIds={{ dugme: 'rapor-eylemler-dugmesi', menu: 'rapor-eylemler-menusu' }} />
      </div>
      {soru && (
        <div className="dui-eylem-cubugu__alt">
          <span className="dui-eylem-cubugu__soru">{soru}</span>
        </div>
      )}
      {/* Tur 63-D (karar): kilitli eylemin nedeni düğmenin KENDİ ipucunda (title); çubuğun altında ayrı açıklama satırı
          yok. Nedenler ekran okuyucu için görünmez metin olarak kalır. */}
      {!telefon && kilitler.length > 0 && (
        <span className="dui-sr" data-testid="rapor-kilit-nedenleri">
          {kilitler.map((k) => (
            <span key={k.neden}>
              <strong>{k.adlar}</strong>: {k.neden}{' '}
            </span>
          ))}
        </span>
      )}
    </header>
  )
}

/** Mesaj 40 (Tur 52a-D): sayfalama artık ortak (`PageFrame.tsx` → `Pagination` / `useSayfalama`); rapor adları adaptör. */
export type RaporSayfasi = SayfaDurumu

/** Adaptör: `useSayfalama`. */
export function useRaporSayfasi(kimlik: string): [RaporSayfasi, (s: RaporSayfasi) => void] {
  return useSayfalama(kimlik)
}

/** Adaptör: `Pagination` (rapor test kimlikleri korunur). */
export function RaporSayfalama(p: { offset: number; limit: number; toplam: number; birim?: string; onDegis: (s: RaporSayfasi) => void }) {
  return <Pagination {...p} testId="rapor-sayfalama" sayacTestId="rapor-sayfa-sayac" />
}

/**
 * Çerçeve: çubuk → parametreler → gövde (cevap + KPI → tablo → toplam + sayfalama → Dayanak). Mesaj 40: `PageFrame`
 * belge yoğunluğunun adaptörü — çubuk baş satırı, parametreler genel süzgeç yuvası. Çubuğun yüksekliği ölçülür ve tablo
 * başlığının yapışma payına (`--dui-tablo-ust`) eklenir — başlık çubuğun altına yapışır.
 */
export function RaporCercevesi({ cubuk, parametreler, parametreOzeti, children, className }: { cubuk: ReactNode; parametreler?: ReactNode; /** Tur 86: telefonda tek satır özet; dokununca parametreler alt pencerede */ parametreOzeti?: string; children?: ReactNode; className?: string }) {
  const telefon = useMedia(MQ_PHONE)
  const [parametreAcik, setParametreAcik] = useState(false)
  const suzgec =
    telefon && parametreler ? (
      <>
        <button type="button" className="dui-rapor-parametre-ozet" aria-haspopup="dialog" aria-label={`Parametreleri aç: ${parametreOzeti ?? ''}`} data-testid="rapor-parametre-ozet" onClick={() => setParametreAcik(true)}>
          <span className="dui-rapor-parametre-ozet__metin">{parametreOzeti ?? 'Parametreler'}</span>
          <Icon name="chevron-down" />
        </button>
        <Dialog
          open={parametreAcik}
          title="Parametreler"
          altSayfa
          onClose={() => setParametreAcik(false)}
          actions={
            <Button variant="primary" onClick={() => setParametreAcik(false)}>
              Tamam
            </Button>
          }
        >
          {parametreler}
        </Dialog>
      </>
    ) : (
      parametreler
    )
  return (
    <PageFrame
      as="div"
      density="belge"
      bas={cubuk}
      suzgec={suzgec}
      className={['dui-rapor-cerceve', className].filter(Boolean).join(' ')}
      sinif={{ bas: 'dui-rapor-cerceve__cubuk', suzgec: 'dui-rapor-cerceve__parametreler' }}
      basOlcuDegiskeni="--dui-rapor-cubuk-h"
      testId="rapor-cercevesi"
    >
      <RaporTabloSikiContext.Provider value={telefon}>{children}</RaporTabloSikiContext.Provider>
    </PageFrame>
  )
}
