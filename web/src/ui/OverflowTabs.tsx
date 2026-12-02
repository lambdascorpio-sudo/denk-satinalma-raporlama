import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react'
import { useEkrandaTut } from './ekrandaTut'
import { Icon } from './Icon'
import { fmtInt } from './format'
import { MQ_PHONE, useElementWidth, useMedia } from './useMedia'

export interface OverflowTabItem<K extends string> {
  key: K
  label: string
  /** sayı rozeti (mono); null/undefined = rozet yok (0 uydurulmaz). Metin verilirse olduğu gibi (birimli sayı). */
  count?: number | string | null
  /** sekmenin sorusu: üzerine gelince */
  hint?: string
}

/** "Diğer N ▾" düğmesinin payı (px) ve sekmeler arası boşluk. */
const DIGER_W = 84
const ARALIK = 2

/** Ölçü yokken (jsdom, ilk çizim) sekme genişliği tahmini: 14 px gövde yazısı ≈ 7,4 px/harf + 20 px iç kenar + rozet. */
export function tabWidthEstimate(t: { label: string; count?: number | string | null }): number {
  const rozet = t.count === null || t.count === undefined ? 0 : 6 + (typeof t.count === 'number' ? (fmtInt(t.count) ?? '') : t.count).length * 8
  return Math.ceil(t.label.length * 7.4) + 20 + rozet
}

/**
 * Sekmeleri genişliğe böler (K6): hepsi sığıyorsa hepsi görünür; sığmıyorsa "Diğer" payı ayrılır, sekmeler sırayla
 * dizilir, ilk sığmayandan sonrası menüye iner. AÇIK SEKME HER ZAMAN GÖRÜNÜR (gerekirse sırasıyla araya girer).
 * Genişlik bilinmiyorsa (null) hepsi görünür — ölçüsüz taşma kararı verilmez.
 */
export function splitTabs<T extends { key: string; label: string; count?: number | string | null }>(
  items: readonly T[],
  active: string,
  width: number | null,
  measure: (t: T, i: number) => number = (t) => tabWidthEstimate(t),
): { visible: T[]; overflow: T[] } {
  if (width === null) return { visible: [...items], overflow: [] }
  const ws = items.map(measure)
  const toplam = ws.reduce((a, b) => a + b, 0) + Math.max(0, items.length - 1) * ARALIK
  if (toplam <= width) return { visible: [...items], overflow: [] }
  const yer = width - DIGER_W
  const ai = items.findIndex((t) => t.key === active)
  const gorunur = new Set<number>()
  let kullanilan = 0
  if (ai >= 0) {
    gorunur.add(ai)
    kullanilan = (ws[ai] ?? 0) + ARALIK
  }
  for (let i = 0; i < items.length; i++) {
    if (i === ai) continue
    const w = (ws[i] ?? 0) + ARALIK
    if (kullanilan + w > yer) break
    gorunur.add(i)
    kullanilan += w
  }
  return { visible: items.filter((_, i) => gorunur.has(i)), overflow: items.filter((_, i) => !gorunur.has(i)) }
}

/**
 * Sekme çubuğu (Mesaj 25 K2/K6): 4–6 sekme, sayı rozeti; sığmayanlar "Diğer N ▾" menüsünde, açık sekme her zaman
 * çubukta. Ok tuşları/Home/End görünür sekmelerde gezer (WAI-ARIA tabs); "Diğer" Tab ile ulaşılır, menü ↑/↓/Esc.
 * Esc menüyü kapatır ve olayı tüketir (çekmece kapanmaz). Panel içeriği çağıranın `TabPanel`'inde (aynı kimlikler).
 */
/** Mesaj 40: kompakt (`Tabs size="sm"`) gövdesi — doğrudan kullanılmaz; `Tabs` ya da `OverflowTabs` adaptörü. */
export function KompaktSekmeler<K extends string>({
  items,
  active,
  onChange,
  label,
  idBase,
  width: widthProp,
  overflow = true,
  dahaFazla = 'Diğer',
  end,
}: {
  items: readonly OverflowTabItem<K>[]
  active: K
  onChange: (k: K) => void
  label: string
  idBase?: string
  /** çubuk genişliği (px); verilmezse ölçülür (vitrin/test için sabitlenebilir) */
  width?: number
  /** false = sığmayan sekme menüye inmez */
  overflow?: boolean
  /** taşma düğmesinin metni (sayı yanında) */
  dahaFazla?: string
  end?: ReactNode
}) {
  const auto = useId()
  const base = idBase ?? auto
  const kapRef = useRef<HTMLDivElement>(null)
  const olcuRef = useRef<HTMLDivElement>(null)
  const width = useElementWidth(kapRef, widthProp)
  // Tur 83 (telefon ölçümü v03: menüsüz çubukta "Termin yok" tek başına 2. satıra sarıyordu): telefonda menüsüz çubuk da
  // taşma ("Diğer") kipine geçer — sekme yetim kalmaz, çubuk tek satır. Tablet/masaüstünde `overflow={false}` sarar.
  const telefon = useMedia(MQ_PHONE)
  const tasma = overflow || telefon
  const [olculer, setOlculer] = useState<number[] | null>(null)
  const imza = items.map((t) => `${t.label}|${t.count ?? ''}`).join('·')
  // Gerçek genişlikler görünmez ölçü satırından (yazı tipi aynı); ölçü yoksa (jsdom) tahmin.
  useLayoutEffect(() => {
    const el = olcuRef.current
    if (!el) return
    const ws = Array.from(el.children).map((c) => (c as HTMLElement).offsetWidth)
    setOlculer(ws.length === items.length && ws.every((w) => w > 0) ? ws : null)
  }, [imza, items.length])
  const { visible, overflow: tasan } = splitTabs(items, active, tasma ? width : null, (t, i) => olculer?.[i] ?? tabWidthEstimate(t))

  const [acik, setAcik] = useState(false)
  const digerRef = useRef<HTMLButtonElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const menuTut = useEkrandaTut<HTMLDivElement>(undefined, menuRef)
  const sekmeRefs = useRef(new Map<string, HTMLButtonElement | null>())
  const odaklanacak = useRef<string | null>(null)

  useEffect(() => {
    if (acik) menuRef.current?.querySelector<HTMLButtonElement>('[role=menuitem]')?.focus()
  }, [acik])
  useEffect(() => {
    if (odaklanacak.current === active) {
      sekmeRefs.current.get(active)?.focus()
      odaklanacak.current = null
    }
  }, [active])
  useEffect(() => {
    if (!acik) return
    const disari = (e: PointerEvent) => {
      const t = e.target as Node
      if (!menuRef.current?.contains(t) && !digerRef.current?.contains(t)) setAcik(false)
    }
    document.addEventListener('pointerdown', disari)
    return () => document.removeEventListener('pointerdown', disari)
  }, [acik])

  function sec(k: K, odakla: boolean) {
    if (odakla) odaklanacak.current = k
    onChange(k)
    if (odakla && k === active) sekmeRefs.current.get(k)?.focus()
  }

  function onTabKey(e: ReactKeyboardEvent<HTMLDivElement>) {
    const i = visible.findIndex((t) => t.key === active)
    let n = -1
    if (e.key === 'ArrowRight') n = (i + 1) % visible.length
    else if (e.key === 'ArrowLeft') n = (i - 1 + visible.length) % visible.length
    else if (e.key === 'Home') n = 0
    else if (e.key === 'End') n = visible.length - 1
    if (n < 0) return
    e.preventDefault()
    const next = visible[n]
    if (next) sec(next.key, true)
  }

  function onMenuKey(e: ReactKeyboardEvent<HTMLDivElement>) {
    const ogeler = Array.from(menuRef.current?.querySelectorAll<HTMLButtonElement>('[role=menuitem]') ?? [])
    const i = ogeler.indexOf(document.activeElement as HTMLButtonElement)
    let n = -1
    if (e.key === 'ArrowDown') n = (i + 1) % ogeler.length
    else if (e.key === 'ArrowUp') n = (i - 1 + ogeler.length) % ogeler.length
    else if (e.key === 'Home') n = 0
    else if (e.key === 'End') n = ogeler.length - 1
    else if (e.key === 'Escape') {
      e.preventDefault() // çekmecenin Esc'i değil
      e.stopPropagation()
      setAcik(false)
      digerRef.current?.focus()
      return
    } else if (e.key === 'Tab') {
      setAcik(false)
      return
    }
    if (n < 0) return
    e.preventDefault()
    ogeler[n]?.focus()
  }

  const rozet = (c: number | string | null | undefined) =>
    c === null || c === undefined ? null : (
      <>
        {' '}
        <span className="dui-tab__sayi dui-num">{typeof c === 'number' ? fmtInt(c) : c}</span>
      </>
    )

  return (
    <div className={tasma ? 'dui-otabs' : 'dui-otabs dui-otabs--hepsi'} ref={kapRef}>
      <div className="dui-otabs__olcu" ref={olcuRef} aria-hidden="true">
        {items.map((t) => (
          <span key={t.key} className="dui-tab">
            {t.label}
            {rozet(t.count)}
          </span>
        ))}
      </div>
      <div className="dui-tabs dui-otabs__list" role="tablist" aria-label={label} onKeyDown={onTabKey}>
        {visible.map((t) => (
          <button
            key={t.key}
            ref={(el) => {
              sekmeRefs.current.set(t.key, el)
            }}
            type="button"
            role="tab"
            id={`${base}-tab-${t.key}`}
            aria-selected={t.key === active}
            aria-controls={`${base}-panel-${t.key}`}
            tabIndex={t.key === active ? 0 : -1}
            className={t.key === active ? 'dui-tab dui-tab--on' : 'dui-tab'}
            title={t.hint}
            onClick={() => onChange(t.key)}
          >
            {t.label}
            {rozet(t.count)}
          </button>
        ))}
      </div>
      {tasan.length > 0 && (
        <span className="dui-otabs__diger">
          <button
            ref={digerRef}
            type="button"
            className="dui-tab dui-otabs__digerbtn"
            aria-haspopup="menu"
            aria-expanded={acik}
            aria-controls={acik ? `${base}-diger` : undefined}
            title={tasan.map((t) => t.label).join(' · ')}
            onClick={() => setAcik((a) => !a)}
            onKeyDown={(e) => {
              if (e.key === 'ArrowDown' && !acik) {
                e.preventDefault()
                setAcik(true)
              }
            }}
          >
            {dahaFazla} <span className="dui-tab__sayi dui-num">{tasan.length}</span>
            <Icon name="chevron-down" size={13} />
          </button>
          {acik && (
            <div className="dui-otabs__menu" role="menu" id={`${base}-diger`} aria-label={`${label}: diğer`} ref={menuTut} onKeyDown={onMenuKey}>
              {tasan.map((t) => (
                <button
                  key={t.key}
                  type="button"
                  role="menuitem"
                  tabIndex={-1}
                  className="dui-otabs__item"
                  title={t.hint}
                  onClick={() => {
                    setAcik(false)
                    sec(t.key, true)
                  }}
                >
                  <span>{t.label}</span>
                  {t.count !== null && t.count !== undefined && <span className="dui-tab__sayi dui-num">{typeof t.count === 'number' ? fmtInt(t.count) : t.count}</span>}
                </button>
              ))}
            </div>
          )}
        </span>
      )}
      {end && <div className="dui-otabs__end">{end}</div>}
    </div>
  )
}
