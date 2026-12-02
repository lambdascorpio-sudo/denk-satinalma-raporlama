import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useEkrandaTut } from './ekrandaTut'
import { Icon } from './Icon'

export interface SearchOption {
  value: string
  label: string
  /** grup başlığı — aynı gruptaki seçenekler art arda verilir; başlık ilk görüldüğü sırada basılır */
  group?: string
  disabled?: boolean
}

/**
 * Arama için katlama: büyük/küçük harf ve i / ı / İ / I farkı yok; aksanlar düşer (ş→s, ğ→g, ç→c, ö→o, ü→u).
 * "siparis" "Sipariş No"yu, "IRSALIYE" "İrsaliye No"yu bulur.
 */
export function katla(s: string): string {
  return s
    .toLocaleLowerCase('tr')
    .replace(/ı/g, 'i')
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
}

/** Seçenekleri arama metniyle süzer (her kelime etikette geçmeli, sıra fark etmez). */
export function suzSecenek(options: SearchOption[], q: string): SearchOption[] {
  const words = katla(q).split(/\s+/).filter(Boolean)
  if (!words.length) return options
  return options.filter((o) => {
    const l = katla(o.label)
    return words.every((w) => l.includes(w))
  })
}

const PHONE = 767

/** Panelin konumu: tetikleyicinin altı (yer yoksa üstü); dar ekranda `undefined` (CSS alttan sayfa yapar). */
function panelKonumu(b: HTMLElement | null): CSSProperties | undefined {
  if (!b || window.innerWidth <= PHONE) return undefined
  const r = b.getBoundingClientRect()
  const width = Math.min(Math.max(r.width, 320), 420, window.innerWidth - 32)
  const left = Math.max(16, Math.min(r.left, window.innerWidth - width - 16))
  const below = window.innerHeight - r.bottom
  const up = below < 320 && r.top > below
  return up
    ? { position: 'fixed', left, width, bottom: window.innerHeight - r.top + 6, top: 'auto', right: 'auto' }
    : { position: 'fixed', left, width, top: r.bottom + 6, right: 'auto' }
}

/**
 * Aramalı açılır seçici (tek seçim). Tetikleyici `combobox` rolündedir ve seçili etiketi gösterir; açılınca panelin
 * üstündeki arama kutusuna odak geçer, yazdıkça liste süzülür. Klavye: ↓ ↑ gezinir, Enter seçer, Esc kapatır (olay
 * tüketilir; alttaki çekmece kapanmaz), Tab kapatır. Dışarı tıklama kapatır. Panel `position: fixed` açılır ve portal ile
 * en yakın pencerenin (`role="dialog"`: pencere, çekmece, açılır kutu) ya da yoksa `body`'nin altına çizilir — kaydırılan
 * tablo kabında kesilmez, yapışkan tablo başlığının (kendi katmanı olan hücre) altında kalmaz (Tur 83); alt tarafta yer
 * yoksa yukarı açılır. Dar ekranda (≤767 px) alttan sayfa olur.
 * Görsel: `.dui-select` (tetikleyici) + `.dui-pop__panel` (panel) — yeni renk yok.
 * Dar tetikleyici (ızgara başlığı üstü): `trigger` kısa içerik (simge + kısa ad), `title` tam ad; tetikleyicide yazmak
 * paneli o harfle süzülmüş açar; `onAltDown` verilirse Alt+↓ paneli açmak yerine onu çağırır; `openSignal` her
 * değiştiğinde (0 dışı) panel dışarıdan açılır (ör. bir çipe tıklayınca ilgili seçici).
 */
export function SearchSelect({
  value,
  options,
  onChange,
  label,
  dashed,
  placeholder = 'seçin',
  searchLabel = 'Ara',
  emptyText = 'eşleşen yok',
  disabled,
  className,
  testId,
  trigger,
  title,
  openSignal,
  onAltDown,
}: {
  value: string
  options: SearchOption[]
  onChange: (value: string) => void
  /** tetikleyicinin erişilebilir adı (tabloda sütun adıyla) */
  label: string
  /** kesikli kenar: "eşlenmedi / serbest" gibi pasif seçim */
  dashed?: boolean
  /** seçili değer seçeneklerde yoksa gösterilen metin */
  placeholder?: string
  searchLabel?: string
  emptyText?: string
  disabled?: boolean
  className?: string
  testId?: string
  /** tetikleyicide seçili etiket yerine gösterilen kısa içerik */
  trigger?: ReactNode
  /** tetikleyicinin üzerine gelince görünen tam metin */
  title?: string
  /** her değişişinde (0 dışı) panel açılır */
  openSignal?: number
  /** Alt+↓: paneli açmak yerine bu çağrılır (ör. kimlik kartı) */
  onAltDown?: () => void
}) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [active, setActive] = useState(-1)
  const [pos, setPos] = useState<CSSProperties | undefined>(undefined)
  const [kap, setKap] = useState<Element | null>(null)
  const id = useId()
  const wrapRef = useRef<HTMLSpanElement>(null)
  const btnRef = useRef<HTMLButtonElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)
  const panelTut = useEkrandaTut<HTMLDivElement>(() => btnRef.current, panelRef)

  const selected = options.find((o) => o.value === value)
  const shown = useMemo(() => suzSecenek(options, q), [options, q])
  const enabled = useMemo(() => shown.map((o, i) => (o.disabled ? -1 : i)).filter((i) => i >= 0), [shown])

  function openPanel(ilk = '') {
    if (disabled) return
    setQ(ilk)
    if (ilk) setActive(suzSecenek(options, ilk).findIndex((o) => !o.disabled))
    else {
      const i = options.findIndex((o) => o.value === value && !o.disabled)
      setActive(i >= 0 ? i : options.findIndex((o) => !o.disabled))
    }
    // portal yeri + ilk konum açılışta: panel ilk çizimde doğru yerde (ekranda tutma ölçümü kaymaz)
    setKap(wrapRef.current?.closest('[role="dialog"]') ?? document.body)
    setPos(panelKonumu(btnRef.current))
    setOpen(true)
  }
  // dışarıdan açma (çip → seçici): sinyal değiştikçe
  const sonSinyal = useRef(openSignal ?? 0)
  useEffect(() => {
    if (!openSignal || openSignal === sonSinyal.current) return
    sonSinyal.current = openSignal
    btnRef.current?.scrollIntoView?.({ block: 'nearest', inline: 'center' })
    openPanel()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openSignal])
  function close(focusTrigger: boolean) {
    setOpen(false)
    if (focusTrigger) btnRef.current?.focus()
  }
  function pick(o: SearchOption) {
    if (o.disabled) return
    close(true)
    if (o.value !== value) onChange(o.value)
  }

  // Konum: tetikleyicinin altı (yer yoksa üstü); dar ekranda CSS alttan sayfa yapar.
  useLayoutEffect(() => {
    if (!open) return
    function place() {
      setPos(panelKonumu(btnRef.current))
    }
    place()
    window.addEventListener('resize', place)
    window.addEventListener('scroll', place, true)
    return () => {
      window.removeEventListener('resize', place)
      window.removeEventListener('scroll', place, true)
    }
  }, [open])

  useEffect(() => {
    if (!open) return
    inputRef.current?.focus()
    function onDown(e: MouseEvent) {
      const t = e.target as Node
      if (wrapRef.current?.contains(t) || panelRef.current?.contains(t)) return
      setOpen(false)
    }
    // Esc yalnız bu paneli kapatır (Popover ile aynı: yakalama evresinde tüketilir, alttaki çekmece kapanmaz)
    function onEsc(e: KeyboardEvent) {
      if (e.key !== 'Escape') return
      e.preventDefault()
      e.stopPropagation()
      setOpen(false)
      btnRef.current?.focus()
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onEsc, true)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onEsc, true)
    }
  }, [open])

  // Aktif seçenek görünür kalsın
  useEffect(() => {
    if (!open || active < 0) return
    const el = listRef.current?.querySelector<HTMLElement>(`[data-i="${active}"]`)
    el?.scrollIntoView?.({ block: 'nearest' })
  }, [open, active])

  function onQuery(v: string) {
    setQ(v)
    const f = suzSecenek(options, v)
    setActive(f.findIndex((o) => !o.disabled))
  }

  function onKey(e: ReactKeyboardEvent<HTMLInputElement>) {
    const at = enabled.indexOf(active)
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      if (enabled.length) setActive(enabled[at < 0 ? 0 : Math.min(at + 1, enabled.length - 1)]!)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      if (enabled.length) setActive(enabled[at <= 0 ? 0 : at - 1]!)
    } else if (e.key === 'Home' && enabled.length) {
      e.preventDefault()
      setActive(enabled[0]!)
    } else if (e.key === 'End' && enabled.length) {
      e.preventDefault()
      setActive(enabled[enabled.length - 1]!)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      const o = shown[active]
      if (o) pick(o)
    } else if (e.key === 'Tab') {
      close(false)
    }
  }

  function onTriggerKey(e: ReactKeyboardEvent<HTMLButtonElement>) {
    if (e.key === 'ArrowDown' && e.altKey && onAltDown) {
      e.preventDefault()
      onAltDown()
      return
    }
    if (e.key.length === 1 && e.key !== ' ' && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault()
      openPanel(e.key)
      return
    }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      openPanel()
    }
  }

  // Grup başlıklarıyla bloklar (art arda aynı grup tek blok)
  const groups: { title: string | undefined; items: { o: SearchOption; i: number }[] }[] = []
  shown.forEach((o, i) => {
    const g = groups[groups.length - 1]
    if (g && g.title === o.group) g.items.push({ o, i })
    else groups.push({ title: o.group, items: [{ o, i }] })
  })
  const listId = `${id}-list`
  const optId = (i: number) => `${id}-o${i}`

  return (
    <span ref={wrapRef} className={['dui-select', 'dui-ssel', dashed ? 'dui-select--dashed' : '', className ?? ''].join(' ').trim()}>
      <button
        ref={btnRef}
        type="button"
        role="combobox"
        className="dui-ssel__trigger"
        aria-label={label}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        disabled={disabled}
        data-value={value}
        data-testid={testId}
        title={title}
        onClick={() => (open ? close(false) : openPanel())}
        onKeyDown={onTriggerKey}
      >
        <span className="dui-ssel__value">{trigger ?? (selected ? selected.label : placeholder)}</span>
      </button>
      <Icon name="chevron-down" size={14} className="dui-select__caret" />
      {open && kap && createPortal(
        <div ref={panelTut} className="dui-pop__panel dui-pop__panel--start dui-ssel__panel" style={pos}>
          <label className="dui-ssel__search">
            <Icon name="search" size={14} />
            <input
              ref={inputRef}
              type="search"
              className="dui-textinput"
              aria-label={searchLabel}
              aria-controls={listId}
              aria-autocomplete="list"
              aria-activedescendant={active >= 0 && shown[active] ? optId(active) : undefined}
              placeholder={searchLabel}
              value={q}
              autoComplete="off"
              spellCheck={false}
              onChange={(e) => onQuery(e.target.value)}
              onKeyDown={onKey}
            />
          </label>
          <div ref={listRef} id={listId} role="listbox" aria-label={label} className="dui-ssel__list">
            {shown.length === 0 && (
              <div className="dui-ssel__empty" role="presentation">
                {emptyText}
              </div>
            )}
            {groups.map((g, gi) => {
              const items = g.items.map(({ o, i }) => (
                <div
                  key={o.value}
                  id={optId(i)}
                  data-i={i}
                  role="option"
                  aria-selected={o.value === value}
                  aria-disabled={o.disabled || undefined}
                  className={['dui-ssel__opt', i === active ? 'dui-ssel__opt--active' : ''].join(' ').trim()}
                  onMouseDown={(e) => e.preventDefault()}
                  onMouseEnter={() => !o.disabled && setActive(i)}
                  onClick={() => pick(o)}
                >
                  <span className="dui-ssel__label">{o.label}</span>
                  {o.value === value && <Icon name="check" size={14} />}
                </div>
              ))
              if (g.title === undefined) return <div key={`g${gi}`} role="presentation">{items}</div>
              return (
                <div key={`g${gi}`} role="group" aria-labelledby={`${id}-g${gi}`}>
                  <div id={`${id}-g${gi}`} className="dui-ssel__group">
                    {g.title}
                  </div>
                  {items}
                </div>
              )
            })}
          </div>
        </div>,
        kap,
      )}
    </span>
  )
}
