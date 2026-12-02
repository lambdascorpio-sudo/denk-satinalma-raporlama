import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { useEkrandaTut } from './ekrandaTut'
import { Bilgi } from './Bilgi'
import { Icon } from './Icon'
import { MQ_PHONE, useMedia } from './useMedia'
import { useScopeNote } from './Facets'

/**
 * Tıklamayla açılan açıklama kutusu (tasarım: "Neden?" ve karar cümlesi değerleri).
 * Esc yalnız bu kutuyu kapatır (olay tüketilir; alttaki çekmece kapanmaz); dışarı tıklama kapatır.
 * Dar ekranda (≤640 px) alttan açılan sayfa olur — taşma yok.
 */
export function Popover({
  trigger,
  triggerClassName,
  triggerLabel,
  title,
  children,
  align = 'end',
  tone = 'accent',
  inline,
}: {
  trigger: ReactNode
  triggerClassName?: string
  /** tetikleyicinin erişilebilir adı (görünen metinden farklıysa) */
  triggerLabel?: string
  title: ReactNode
  children: ReactNode
  align?: 'start' | 'end'
  tone?: 'accent' | 'warn'
  /** metin akışı içinde (karar cümlesi) */
  inline?: boolean
}) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const wrapRef = useRef<HTMLSpanElement>(null)
  const btnRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)
  const panelTut = useEkrandaTut<HTMLDivElement>(() => btnRef.current, panelRef)

  useEffect(() => {
    if (!open) return
    panelRef.current?.focus()
    function onDown(e: MouseEvent) {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false)
    }
    function onKey(e: KeyboardEvent) {
      if (e.key !== 'Escape') return
      e.preventDefault()
      e.stopPropagation()
      setOpen(false)
      btnRef.current?.focus()
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey, true)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey, true)
    }
  }, [open])

  return (
    <span ref={wrapRef} className={inline ? 'dui-pop dui-pop--inline' : 'dui-pop'}>
      <button
        ref={btnRef}
        type="button"
        className={triggerClassName ?? 'dui-pop__trigger'}
        aria-expanded={open}
        aria-controls={open ? `${id}-panel` : undefined}
        aria-label={triggerLabel}
        onClick={() => setOpen((o) => !o)}
      >
        {trigger}
      </button>
      {open && (
        <div
          ref={panelTut}
          id={`${id}-panel`}
          role="dialog"
          aria-labelledby={`${id}-title`}
          tabIndex={-1}
          className={`dui-pop__panel dui-pop__panel--${align} dui-pop__panel--${tone}`}
        >
          <div className="dui-pop__head">
            <span id={`${id}-title`} className="dui-pop__title">
              {title}
            </span>
            <button
              type="button"
              className="dui-pop__close"
              aria-label="Kapat"
              onClick={() => {
                setOpen(false)
                btnRef.current?.focus()
              }}
            >
              <Icon name="x" />
            </button>
          </div>
          {children}
        </div>
      )}
    </span>
  )
}

export interface BasisExplain {
  /** formül / kural metni (mono kutu) */
  formula?: string
  formulaNote?: string
  /** hesaba giren / toplam kayıt */
  included?: { n: number; total: number; unit: string }
  /** dışlanan ya da ayrıca bilinmesi gereken kalemler */
  notes?: { count?: number | null; text: string }[]
  /** son satır (önceki dönem, filtre bağlamı) */
  footer?: ReactNode
}

/** "Neden?" gövdesi — içerik çağırandan (API dayanağı) gelir; bileşen hesap yapmaz. */
export function BasisPanel({ basis }: { basis: BasisExplain }) {
  const { formula, formulaNote, included, notes, footer } = basis
  const scope = useScopeNote()
  const pct = included && included.total > 0 ? Math.max(0, Math.min(100, (included.n / included.total) * 100)) : null
  return (
    <div className="dui-basis">
      {formula && (
        <div className="dui-basis__formula">
          {formula}
          {formulaNote && <span className="dui-basis__formula-note">{formulaNote}</span>}
        </div>
      )}
      {included && (
        <div className="dui-basis__included">
          <div className="dui-basis__row">
            <span>Hesaba giren</span>
            <span className="dui-num">
              <b>{included.n.toLocaleString('tr-TR')}</b> / {included.total.toLocaleString('tr-TR')} {included.unit}
            </span>
          </div>
          {pct !== null && (
            <div className="dui-basis__bar" aria-hidden="true">
              <span style={{ width: `${pct}%` }} />
              <span />
            </div>
          )}
        </div>
      )}
      {notes && notes.length > 0 && (
        <ul className="dui-basis__notes">
          {notes.map((n, i) => (
            <li key={i}>
              <span className="dui-num">{n.count === undefined || n.count === null ? '' : n.count.toLocaleString('tr-TR')}</span>
              <span>{n.text}</span>
            </li>
          ))}
        </ul>
      )}
      {scope && (
        <div className="dui-basis__row dui-basis__scope">
          <span>Süzgeç</span>
          <span>{scope.text}</span>
        </div>
      )}
      {footer && <div className="dui-basis__footer">{footer}</div>}
    </div>
  )
}

/** "Neden?" açılır kutusu: formül, kayıt sayısı, hariç kalanlar (tasarım: BasisPopover). */
export function BasisPopover({
  title,
  basis,
  trigger,
  triggerLabel,
  triggerClassName,
}: {
  title: string
  basis: BasisExplain
  trigger: ReactNode
  triggerLabel?: string
  triggerClassName?: string
}) {
  return (
    <Popover trigger={trigger} triggerLabel={triggerLabel} triggerClassName={triggerClassName} title={title}>
      <BasisPanel basis={basis} />
    </Popover>
  )
}

/**
 * Satır içi ipucu (mesaj8 K3): ayrı satır açan kural / sıralama / açıklama alt başlığı buraya taşınır — bilgi
 * kaybolmaz. Metin DOM'da kalır (ekran okuyucu `aria-describedby` ile okur); fare üstünde ya da odakta görünür.
 */
export function InfoTip({
  label,
  children,
  align = 'start',
  testId,
}: {
  /** düğmenin erişilebilir adı (ör. "Sekme kuralı") */
  label: string
  children: ReactNode
  align?: 'start' | 'end'
  testId?: string
}) {
  const id = useId()
  const telefon = useMedia(MQ_PHONE)
  // Tur 86: telefonda üzerine gelme yok; aynı içerik sayfanın bilgi alt sayfasında (Bilgi)
  if (telefon)
    return (
      <Bilgi label={label} title={label} align={align} testId={testId}>
        {children}
      </Bilgi>
    )
  return (
    <span className={align === 'end' ? 'dui-tip dui-tip--end' : 'dui-tip'}>
      <button type="button" className="dui-tip__btn" aria-label={label} aria-describedby={id}>
        <Icon name="info" size={16} />
      </button>
      <span role="tooltip" id={id} className="dui-tip__body" data-testid={testId}>
        {children}
      </span>
    </span>
  )
}
