import type { ReactNode } from 'react'
import { Icon, type IconName } from './Icon'

/**
 * Durum dili — tasarım `BADGE` tablosu (lib.js). Renk tek başına anlam taşımaz: her durumun ikonu ve metni var.
 * - veri-yok: TARALI (sıfır değil, "bilinmiyor")
 * - notr: değişim var ama iyi/kötü yargısı YOK (ör. hedef/bütçe tanımlı değilken artış)
 * - gercek-sifir: veri VAR ve sonuç sıfır (onay simgesi) — veri-yok ile asla aynı görünmez (mesaj2 kuralı)
 */
export type StatusKind =
  | 'normal'
  | 'iyilesiyor'
  | 'kotulesiyor'
  | 'notr'
  | 'veri-yok'
  | 'gercek-sifir'
  | 'kismi'
  | 'bos'
  | 'hata'
  | 'kilitli'
  | 'salt-okunur'
  | 'sifre'
  /** genel tonlar — iş alanı rozetleri (ör. "gecikmiş", "tek kaynak") uygulamada bunlarla + ikonla kurulur */
  | 'uyari'
  | 'tehlike'
  | 'yukleniyor'

const DEF: Record<Exclude<StatusKind, 'yukleniyor'>, { icon: IconName; style: 'line' | 'tint' | 'hatch' | 'solid' | 'soft' }> = {
  normal: { icon: 'circle', style: 'line' },
  iyilesiyor: { icon: 'arrow-up-right', style: 'tint' },
  kotulesiyor: { icon: 'arrow-up-right', style: 'tint' },
  notr: { icon: 'arrow-right', style: 'line' },
  'veri-yok': { icon: 'circle-dashed', style: 'hatch' },
  'gercek-sifir': { icon: 'circle-check', style: 'line' },
  kismi: { icon: 'pie-chart', style: 'line' },
  bos: { icon: 'inbox', style: 'line' },
  hata: { icon: 'circle-x', style: 'line' },
  kilitli: { icon: 'lock', style: 'line' },
  'salt-okunur': { icon: 'eye', style: 'soft' },
  sifre: { icon: 'tag', style: 'solid' },
  uyari: { icon: 'clock', style: 'tint' },
  tehlike: { icon: 'octagon-alert', style: 'solid' },
}

export function StatusBadge({ kind, children, icon }: { kind: StatusKind; children?: ReactNode; icon?: IconName }) {
  if (kind === 'yukleniyor') {
    return (
      <span className="dui-badge dui-badge--yukleniyor" aria-busy="true" role="status">
        <span className="dui-skeleton dui-skeleton--pill" />
        <span className="dui-sr">{children ?? 'Yükleniyor'}</span>
      </span>
    )
  }
  const d = DEF[kind]
  return (
    <span className={`dui-badge dui-badge--${kind} dui-badge--${d.style}`} data-state={kind}>
      <Icon name={icon ?? d.icon} size={14} strokeWidth={d.style === 'solid' ? 2.4 : 2} />
      {children ?? DEFAULT_TEXT[kind]}
    </span>
  )
}

const DEFAULT_TEXT: Record<Exclude<StatusKind, 'yukleniyor'>, string> = {
  normal: 'normal',
  iyilesiyor: 'iyileşiyor',
  kotulesiyor: 'kötüleşiyor',
  notr: 'değişti',
  'veri-yok': 'veri yok',
  'gercek-sifir': 'doğrulanmış sıfır',
  kismi: 'kısmi veri',
  bos: 'kayıt yok',
  hata: 'hata',
  kilitli: 'kilitli',
  'salt-okunur': 'salt okunur',
  sifre: 'şifre değiştirilmeli',
  uyari: 'uyarı',
  tehlike: 'tehlike',
}

/** Satır içi "veri yok" işareti (taralı hap) — değer yerine konur, asla 0 yazılmaz. */
export function NoData({ children }: { children?: ReactNode }) {
  return (
    <span className="dui-nodata" data-state="veri-yok">
      {children ?? 'veri yok'}
    </span>
  )
}

/** Mesaj 40 (kural G): iskelet son düzenin ölçüsünde — ölçüler tokenlardan (satır, KPI, kart), sabit px yok. */
export type SkeletonLayout = 'tablo' | 'kpi' | 'kart' | 'cumle' | 'satirlar'

/**
 * Yükleniyor iskeleti — ölçü verilir ki yerleşim zıplamasın. `layout` verilirse son düzenin biçimi çizilir:
 * tablo (başlık + `satir` satır, satır yüksekliği `--dui-row-h`) · kpi (`adet` kutu) · kart (`adet` kart) · cümle · satırlar.
 */
export function Skeleton({
  width = '100%',
  height = 14,
  label,
  layout,
  satir = 8,
  adet = 4,
}: {
  width?: string | number
  height?: number
  label?: string
  layout?: SkeletonLayout
  /** tablo/satırlar: satır sayısı */
  satir?: number
  /** kpi/kart: kutu sayısı */
  adet?: number
}) {
  if (layout) {
    const n = layout === 'kpi' || layout === 'kart' ? adet : layout === 'cumle' ? 1 : satir + (layout === 'tablo' ? 1 : 0)
    return (
      <div className={`dui-skel dui-skel--${layout}`} aria-busy="true" role="status" data-layout={layout}>
        <span className="dui-sr">{label ?? 'Yükleniyor'}</span>
        {Array.from({ length: n }, (_, i) => (
          <span key={i} className={`dui-skeleton dui-skel__parca${layout === 'tablo' && i === 0 ? ' dui-skel__parca--bas' : ''}`} aria-hidden="true" />
        ))}
      </div>
    )
  }
  return (
    <span className="dui-skeleton" style={{ width, height }} aria-busy="true" role="status">
      <span className="dui-sr">{label ?? 'Yükleniyor'}</span>
    </span>
  )
}

export type NoticeKind = 'veri-yok' | 'gercek-sifir' | 'kismi' | 'bos' | 'hata' | 'bilgi'
const NOTICE_ICON: Record<NoticeKind, IconName> = {
  'veri-yok': 'circle-dashed',
  'gercek-sifir': 'circle-check',
  kismi: 'pie-chart',
  bos: 'inbox',
  hata: 'circle-x',
  bilgi: 'info',
}

/**
 * Dürüstlük kartı: veride ne eksik, sayıya nasıl yansıdı (tasarım `honesty`).
 * `onKapat` verilirse sağ üstte kapatma düğmesi çizilir; kapatmanın hatırlanması çağıranın işidir.
 */
export function NoticeCard({
  kind,
  title,
  children,
  action,
  onKapat,
}: {
  kind: NoticeKind
  title: ReactNode
  children?: ReactNode
  action?: ReactNode
  onKapat?: () => void
}) {
  return (
    <div
      className={`dui-notice dui-notice--${kind}${onKapat ? ' dui-notice--kapatilir' : ''}`}
      role={kind === 'hata' ? 'alert' : undefined}
      data-state={kind}
    >
      {onKapat && (
        <button type="button" className="dui-notice__kapat" aria-label="Uyarıyı kapat" title="Kapat" onClick={onKapat}>
          <Icon name="x" size={14} />
        </button>
      )}
      <span className="dui-notice__title">
        <Icon name={NOTICE_ICON[kind]} size={15} />
        {title}
      </span>
      {children && <span className="dui-notice__body">{children}</span>}
      {action && <span className="dui-notice__action">{action}</span>}
    </div>
  )
}

export type DeltaTone = 'iyi' | 'kotu' | 'notr'
export type DeltaDirection = 'up' | 'down' | 'flat'

/**
 * Değişim gösterimi. `tone` yargıdır ve ÇAĞIRAN verir: hedef/bütçe tanımlı değilse 'notr' kullanılır
 * (renk yok, "arttı/azaldı" gibi yargısız söz).
 */
export function DeltaText({
  text,
  tone,
  direction,
  note,
}: {
  text: string
  tone: DeltaTone
  direction: DeltaDirection
  note?: ReactNode
}) {
  const icon: IconName = direction === 'down' ? 'arrow-down-right' : direction === 'flat' ? 'arrow-right' : 'arrow-up-right'
  return (
    <span className={`dui-delta dui-delta--${tone}`} data-tone={tone}>
      <Icon name={icon} />
      <span className="dui-num">{text}</span>
      {note && <span className="dui-delta__note">{note}</span>}
    </span>
  )
}

/**
 * Tur 55 — vurgu dili: YARGI taşıyan değerin tonu. tehlike = kötü (kırmızı) · uyari = dikkat (turuncu) · iyi = başarı (yeşil).
 * Ton ÇAĞIRANIN eşiğinden gelir; eşik yoksa `ton` verilmez → değer renksiz yazılır (yeşil abartılmaz).
 * Renk tek başına anlam taşımaz: tonlu değerin yanında Lucide işareti her zaman vardır; durum kelimesi işaretin adıdır
 * (role=img + aria-label) — metin içeriği değişmez, ekran okuyucu kelimeyi okur.
 * Değer yoksa (null) taralı "veri yok" — renksiz.
 */
export type VurguTon = 'tehlike' | 'uyari' | 'iyi'

export const VURGU_ISARET: Record<VurguTon, { icon: IconName; kelime: string }> = {
  tehlike: { icon: 'octagon-alert', kelime: 'kötü' },
  uyari: { icon: 'triangle-alert', kelime: 'dikkat' },
  iyi: { icon: 'circle-check', kelime: 'iyi' },
}

/** Saf: tonun sınıfı; ton yoksa boş (renksiz). Tek kaynak — sayfa kodu `dui-ton--*` sınıfını elle yazmaz. */
export function vurguSinifi(ton: VurguTon | null | undefined): string {
  return ton ? `dui-ton dui-ton--${ton}` : 'dui-ton'
}

export function TonDeger({
  ton,
  children,
  kelime,
  icon,
  mono = true,
}: {
  ton: VurguTon | null | undefined
  /** biçimli değer; null/undefined → "veri yok" (renksiz) */
  children: ReactNode
  /** ekran okuyucu kelimesi (varsayılan: kötü/dikkat/iyi) — ör. "gecikmiş" */
  kelime?: string
  /** işaret (varsayılan tona göre); yön işareti gereken yerde ok verilir */
  icon?: IconName
  mono?: boolean
}) {
  if (children === null || children === undefined || children === '') return <NoData />
  if (!ton)
    return (
      <span className="dui-ton" data-ton="yok">
        <span className={mono ? 'dui-num' : undefined}>{children}</span>
      </span>
    )
  const d = VURGU_ISARET[ton]
  return (
    <span className={vurguSinifi(ton)} data-ton={ton}>
      <Icon name={icon ?? d.icon} size={13} strokeWidth={2.2} label={kelime ?? d.kelime} />
      <span className={mono ? 'dui-num' : undefined}>{children}</span>
    </span>
  )
}
