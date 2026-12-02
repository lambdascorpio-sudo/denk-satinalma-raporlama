import { useRef, type MouseEvent, type ReactNode } from 'react'
import { Icon } from './Icon'
import { dugumMetni } from './format'

/** Uzun basış süresi (ms) — ilk kaydı seçer. */
export const LONG_PRESS_MS = 500

/**
 * Telefonda çekmecenin yerini alan tam ekran sayfa (mobil-kurallar: "Çekmece → tam ekran sayfa"):
 * sol üstte geri oku + yol, gövde kayar, eylemler başparmak bölgesinde (altta, birincil en altta).
 * Geri davranışı çağırandan gelir (yönlendirici bilmez).
 */
export function PhonePage({
  backLabel,
  onBack,
  tools,
  actions,
  children,
  labelledBy,
}: {
  backLabel: string
  onBack: () => void
  /** sağ üst araçlar (ör. bağlantı kopyala) */
  tools?: ReactNode
  /** alt eylem alanı */
  actions?: ReactNode
  children: ReactNode
  labelledBy?: string
}) {
  return (
    <section className="dui-phonepage" aria-labelledby={labelledBy}>
      <div className="dui-phonepage__top">
        <button type="button" className="dui-phonepage__back" onClick={onBack}>
          <Icon name="chevron-left" size={18} />
          {backLabel}
        </button>
        {tools && <span className="dui-phonepage__tools">{tools}</span>}
      </div>
      <div className="dui-phonepage__body">{children}</div>
      {actions && <div className="dui-phonepage__actions">{actions}</div>}
    </section>
  )
}

/** Dokunmatik liste satırı (56–72 px): ikon · iki satır metin · sağda sayı + birim · ok. */
export function TouchRow({
  icon,
  tone,
  primary,
  secondary,
  meta,
  value,
  unit,
  onOpen,
  highlight,
  selected,
  selecting,
  onSelect,
  option,
  sar,
}: {
  icon?: ReactNode
  tone?: 'notr' | 'uyari' | 'tehlike'
  primary: ReactNode
  secondary?: ReactNode
  meta?: ReactNode
  value?: ReactNode
  unit?: ReactNode
  onOpen?: () => void
  highlight?: boolean
  /** seçim (mesaj12 R5): uzun basış ilk kaydı seçer; seçim kipindeyken dokunuş seçer/bırakır */
  selected?: boolean
  selecting?: boolean
  onSelect?: () => void
  /** liste kutusu (role="listbox") seçeneği: role="option", ok işareti yok (gezinme değil, seçim) */
  option?: boolean
  /** Tur 88-F: ana satır kesilmez, gerekirse ikinci satıra sarar (sona eklenen bilgi — ör. süre — kaybolmasın) */
  sar?: boolean
}) {
  const timer = useRef<number | null>(null)
  const uzun = useRef(false)
  const secimli = onSelect !== undefined
  const birak = () => {
    if (timer.current !== null) window.clearTimeout(timer.current)
    timer.current = null
  }
  const basis = secimli
    ? {
        onPointerDown: () => {
          uzun.current = false
          birak()
          timer.current = window.setTimeout(() => {
            uzun.current = true
            onSelect()
          }, LONG_PRESS_MS)
        },
        onPointerUp: birak,
        onPointerLeave: birak,
        onPointerCancel: birak,
        onContextMenu: (e: MouseEvent) => {
          e.preventDefault()
          if (!uzun.current) {
            uzun.current = true
            onSelect()
          }
        },
      }
    : {}
  const tikla = () => {
    if (uzun.current) {
      uzun.current = false
      return
    }
    if (secimli && selecting) onSelect()
    else onOpen?.()
  }
  const body = (
    <>
      {secimli && selecting && <Icon name={selected ? 'square-check' : 'square'} size={20} className="dui-touchrow__check" />}
      {icon && <span className={`dui-touchrow__icon dui-touchrow__icon--${tone ?? 'notr'}`}>{icon}</span>}
      <span className="dui-touchrow__text">
        <span className="dui-touchrow__primary" title={dugumMetni(primary) || undefined}>
          {primary}
        </span>
        {secondary && <span className="dui-touchrow__secondary">{secondary}</span>}
        {meta && <span className="dui-touchrow__meta">{meta}</span>}
      </span>
      {(value !== undefined || unit) && (
        <span className="dui-touchrow__value">
          {value !== undefined && <span className="dui-num">{value}</span>}
          {unit && <span className="dui-touchrow__unit">{unit}</span>}
        </span>
      )}
      {onOpen && !option && !(secimli && selecting) && <Icon name="chevron-right" size={16} className="dui-touchrow__chev" />}
    </>
  )
  const cls = `dui-touchrow${highlight ? ' dui-touchrow--new' : ''}${selected ? ' dui-touchrow--selected' : ''}${sar ? ' dui-touchrow--sar' : ''}`
  return onOpen || secimli ? (
    <button
      type="button"
      className={cls}
      onClick={tikla}
      role={option ? 'option' : undefined}
      aria-selected={option ? !!selected : undefined}
      aria-pressed={!option && secimli && selecting ? !!selected : undefined}
      {...basis}
    >
      {body}
    </button>
  ) : (
    <div className={cls}>{body}</div>
  )
}
