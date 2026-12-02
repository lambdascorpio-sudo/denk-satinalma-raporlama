import { useRef, type ReactNode } from 'react'
import { Bilgi } from './Bilgi'
import { Sparkline } from './Charts'
import { Icon } from './Icon'
import { NoData } from './StatusBadge'
import { useElementWidth } from './useMedia'

export interface StripItem {
  key: string
  label: ReactNode
  /** null = veri yok (0 yazılmaz) */
  value: ReactNode | null
  /** birim (değerin yanında, küçük) */
  unit?: ReactNode
  /** alt satır (ör. "+4 gün", "seçilen 2. sırada") */
  sub?: ReactNode
  /** renk YALNIZ 8 px işarette: dikkat (turuncu) · kotu (kırmızı) */
  mark?: 'dikkat' | 'kotu'
  /** isteğe bağlı eğilim (null = boşluk) */
  spark?: (number | null)[]
  /** (i) içeriği: tanım / dayanak */
  info?: ReactNode
}

/** Genişliğe göre sütun sayısı (m25-iskelet): ≥900 → tek satır (en çok 6) · ≥500 → 3 (4 sayıda 2×2) · dar → 2. */
export function stripColumns(width: number | null, n: number): number {
  const k = Math.max(1, Math.min(6, n))
  if (width === null) return Math.min(k, 3)
  if (width >= 900) return k
  if (width >= 500) return k === 4 ? 2 : Math.min(k, 3)
  return Math.min(k, 2)
}

const ISARET: Record<NonNullable<StripItem['mark']>, string> = { dikkat: 'dikkat', kotu: 'kötü' }

/**
 * Üst şerit (Mesaj 25): 4–6 sayı tek kutuda — "ne bu, iyi mi?". 960 → 6×1 · 560 → 3×2 · 420 → 2×3.
 * Değer rengi nötrdür; durum yalnız 8 px işaretle (ve ekran okuyucuya metinle) söylenir. Eksik değer "veri yok".
 */
/** `bilgiEtikette` (Tur 88-C2, isteğe bağlı): tanım (i) simgesi yerine etiketin kendisinde (ekran kuralı A5); verilmezse (i) kalır. */
export function MetricStrip({ items, label = 'Üst şerit', width: widthProp, bilgiEtikette = false }: { items: readonly StripItem[]; label?: string; width?: number; bilgiEtikette?: boolean }) {
  const ref = useRef<HTMLDivElement>(null)
  const width = useElementWidth(ref, widthProp)
  const cols = stripColumns(width, items.length)
  const rows = Math.max(1, Math.ceil(items.length / cols))
  const bos = rows * cols - items.length
  return (
    <div ref={ref} className="dui-mstrip" role="group" aria-label={label} data-cols={cols} data-rows={rows} style={{ ['--dui-mstrip-cols' as string]: cols }}>
      {items.map((it) => (
        <div key={it.key} className="dui-mstrip__cell">
          <span className="dui-mstrip__label">
            {it.mark && (
              <span className={`dui-mstrip__mark dui-mstrip__mark--${it.mark}`}>
                <Icon name={it.mark === 'kotu' ? 'octagon-alert' : 'triangle-alert'} size={13} strokeWidth={2.2} />
                <span className="dui-sr">{ISARET[it.mark]}</span>
              </span>
            )}
            {it.info && bilgiEtikette ? (
              <Bilgi label={`${typeof it.label === 'string' ? it.label : 'Gösterge'}: tanım`} title={it.label} etiket={<span className="dui-mstrip__labeltext">{it.label}</span>}>
                {it.info}
              </Bilgi>
            ) : (
              <span className="dui-mstrip__labeltext">{it.label}</span>
            )}
            {it.info && !bilgiEtikette && (
              <Bilgi label={`${typeof it.label === 'string' ? it.label : 'Gösterge'}: tanım`} title={it.label}>
                {it.info}
              </Bilgi>
            )}
          </span>
          <span className="dui-mstrip__row">
            {it.value === null || it.value === undefined ? (
              <NoData />
            ) : (
              <>
                <b className="dui-mstrip__value dui-num">{it.value}</b>
                {it.unit && <span className="dui-mstrip__unit">{it.unit}</span>}
              </>
            )}
            {it.spark && (
              <span className="dui-mstrip__spark">
                <Sparkline values={it.spark} width={56} height={18} label={`${typeof it.label === 'string' ? it.label : 'Gösterge'}: eğilim`} />
              </span>
            )}
          </span>
          {it.sub && <span className="dui-mstrip__sub">{it.sub}</span>}
        </div>
      ))}
      {Array.from({ length: bos }, (_, i) => (
        <span key={`bos-${i}`} className="dui-mstrip__cell dui-mstrip__cell--bos" aria-hidden="true" />
      ))}
    </div>
  )
}
