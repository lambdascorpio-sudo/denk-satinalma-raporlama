import type { ReactNode } from 'react'
import { Icon } from './Icon'
import { dugumMetni, isNum } from './format'

/** Kilidi açacak alanın kaynak sistemlerdeki örnek adı (ör. sistem adı + alan kodu). */
export interface LockSource {
  system: string
  field: string
}

export type LockSize = 'card' | 'row' | 'metric'

/**
 * Kilitli analiz (ds-bilesenler: LockedPanel · mesaj9 M12 kilit deseni — üç boy).
 * Gereken alan gelmeden analiz gizlenmez ve uydurulmaz: sakin bir kilit, kesikli çerçeve, çizgili zemin (veri yok ile
 * aynı dil), gereken alanın adı, kaynak sistemlerdeki örnek alan adları ("örnek, teyit edin") ve tek bağlantı.
 * - card: panel yerine (başlık + bağlantı üst satırda) · row: liste/kart içinde satır · metric: dar metrik kutusu.
 * Alan adı, kaynaklar ve eylem çağırandan gelir; bileşen iş alanı bilmez.
 */
export function LockedPanel({
  need,
  children,
  action,
  inline,
  size,
  title,
  sources,
  sourcesNote = 'örnek, teyit edin',
}: {
  /** gereken alanın adı (kalın basılır) */
  need: ReactNode
  /** analiz kapalıyken ne olduğu (uydurulmadığı) */
  children?: ReactNode
  action?: ReactNode
  /** eski ad: satır içi = size "row" */
  inline?: boolean
  size?: LockSize
  /** kilitli analizin kendi adı */
  title?: ReactNode
  /** kaynak sistemlerdeki örnek alan adları; boşsa satır çizilmez (uydurulmaz) */
  sources?: readonly LockSource[]
  sourcesNote?: ReactNode
}) {
  const boy: LockSize = size ?? (inline ? 'row' : 'card')
  const src = sources && sources.length > 0 && (
    <span className="dui-locked__src">
      {sources.map((s) => (
        <span key={s.system} className="dui-locked__srcitem">
          <span className="dui-locked__srcsys">{s.system}</span> <code className="dui-locked__srcfield">{s.field}</code>
        </span>
      ))}
      {sourcesNote && <span className="dui-locked__srcnote">{sourcesNote}</span>}
    </span>
  )
  const cumle =
    boy === 'row' && title ? (
      <>
        <strong>{title}</strong> · bu analiz için <strong>{need}</strong> gerekli
      </>
    ) : boy === 'metric' ? (
      <>
        <strong>{need}</strong> gerekli
      </>
    ) : (
      <>
        Bu analiz için <strong>{need}</strong> gerekli
      </>
    )
  return (
    <div className={`dui-locked dui-locked--${boy}${inline ? ' dui-locked--inline' : ''}`} data-state="kilitli" data-size={boy}>
      <span className="dui-locked__icon" aria-hidden="true">
        <Icon name="lock" size={boy === 'metric' ? 13 : 16} />
      </span>
      <span className="dui-locked__body">
        {title && boy !== 'row' && <span className="dui-locked__name">{title}</span>}
        <span className="dui-locked__title" title={dugumMetni(cumle) || undefined}>
          {cumle}
        </span>
        {children && <span className="dui-locked__text">{children}</span>}
        {boy !== 'metric' && src}
        {action && boy === 'metric' && <span className="dui-locked__action">{action}</span>}
      </span>
      {action && boy !== 'metric' && <span className="dui-locked__action">{action}</span>}
    </div>
  )
}

/**
 * Kapsam ölçer (ds-bilesenler: CoverageMeter · 0 / kısmi / tam).
 * 0 ya da bilinmeyen kapsam taralı iz olarak görünür, asla dolu çubuk değil.
 */
export function CoverageMeter({
  pct,
  fullAt = 95,
  label,
  showValue = true,
}: {
  /** 0–100; null = ölçülemedi */
  pct: number | null
  /** bu yüzdeye eşit/üstü "tam" */
  fullAt?: number
  label?: string
  showValue?: boolean
}) {
  const known = isNum(pct)
  const v = known ? Math.max(0, Math.min(100, pct)) : 0
  const state = !known || v === 0 ? 'yok' : v >= fullAt ? 'tam' : 'kismi'
  const text = known ? `%${v.toLocaleString('tr-TR', { maximumFractionDigits: 1 })}` : 'veri yok'
  return (
    <span className={`dui-cov dui-cov--${state}`} role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={known ? v : undefined} aria-label={label ? `${label}: ${text}` : text}>
      <span className="dui-cov__track" aria-hidden="true">
        {state !== 'yok' && <span className="dui-cov__fill" style={{ width: `${v}%` }} />}
      </span>
      {showValue && <span className="dui-cov__value dui-num">{text}</span>}
    </span>
  )
}
