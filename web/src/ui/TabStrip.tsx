import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react'
import { useEkrandaTut } from './ekrandaTut'
import { Icon, type IconName } from './Icon'

/**
 * Sekme satırı (mesaj10 N3): 36 px tek satır — solda sekmeler, sığmayanlar "+N" menüsünde, sağda eylem yuvası (`end`).
 * Her sekme kendi sayısını KENDİ BİRİMİYLE taşır (`count` metni çağırandan gelir; bileşen sayı üretmez, toplamaz).
 * Seçili sekme hep görünür: sığmıyorsa sondaki görünenlerin yerine geçer. Ölçüm yoksa (ilk çizim, test ortamı)
 * hepsi görünür. Ok tuşları görünen sekmeler arasında gezer (WAI-ARIA tabs). Bileşen alan bilmez.
 */
export interface TabStripItem<K extends string> {
  key: K
  label: string
  /** sayı + birim (ör. "14 ürün", "4,62 Mn TRY"); null = veri yok (sayı yazılmaz, "veri yok" yazılır) */
  count?: string | null
  /** vurgu: kritik sayı kırmızı */
  tone?: 'kritik'
  icon?: IconName
  /** sayının açıklaması (ipucu) */
  title?: string
}

/** Mesaj 40: sayfa boyu (`Tabs size="md"`) gövdesi — doğrudan kullanılmaz; `Tabs` ya da `TabStrip` adaptörü. */
export function SekmeSeridi<K extends string>({
  items,
  active,
  onChange,
  label,
  end,
  idBase,
  overflow = true,
  dahaFazla = (n) => `+${n}`,
}: {
  items: readonly TabStripItem<K>[]
  active: K
  onChange: (k: K) => void
  label: string
  /** sağ uç: sayfa eylemleri (Excel · ⋯) */
  end?: ReactNode
  idBase?: string
  /** false = sığmayan sekme menüye inmez (hepsi görünür) */
  overflow?: boolean
  /** taşma düğmesinin metni */
  dahaFazla?: (n: number) => string
}) {
  const auto = useId()
  const base = idBase ?? auto
  const alan = useRef<HTMLDivElement>(null)
  const olcu = useRef<HTMLDivElement>(null)
  const refs = useRef<Record<string, HTMLButtonElement | null>>({})
  // görünen sekme sayısı (sıra korunur); null = hepsi
  const [sigan, setSigan] = useState<number | null>(null)
  const [menu, setMenu] = useState(false)
  const menuRef = useRef<HTMLSpanElement>(null)
  const menuTut = useEkrandaTut<HTMLDivElement>()
  const anahtar = items.map((t) => `${t.key}:${t.label}:${t.count ?? ''}`).join('|')
  const ilkOlcu = useRef(true)

  useLayoutEffect(() => {
    const kap = alan.current
    const ol = olcu.current
    if (!kap || !ol) return undefined
    const hesapla = () => {
      if (!overflow) return setSigan(null)
      const genislik = kap.clientWidth
      const parca = [...ol.querySelectorAll<HTMLElement>('[data-olcu="sekme"]')].map((e) => e.offsetWidth)
      const arti = (ol.querySelector<HTMLElement>('[data-olcu="arti"]')?.offsetWidth ?? 0) + 8
      const toplam = parca.reduce((a, b) => a + b, 0)
      if (!genislik || !toplam || toplam <= genislik) return setSigan(null)
      let n = 0
      let w = 0
      while (n < parca.length && w + (parca[n] ?? 0) + arti <= genislik) w += parca[n++] ?? 0
      setSigan(Math.max(1, n))
    }
    if (typeof ResizeObserver === 'undefined') {
      hesapla()
      return undefined
    }
    // Tur 63-A (63-B ölçümü: sekme sayıları "…"→sayı değişince eşzamanlı ölçüm sayfanın tamamını zorla yerleştiriyordu,
    // 4× yavaşlatmada ~190 ms): yalnız İLK çizimde eşzamanlı (taşan sekme bir kare görünmesin); sonraki değişimlerde ölçüm
    // ResizeObserver'ın ilk bildiriminde — yerleşim zaten yapılmışken, zorunlu yerleşim olmadan. Ölçü katmanı da izlenir.
    if (ilkOlcu.current) {
      ilkOlcu.current = false
      hesapla()
    }
    const ro = new ResizeObserver(hesapla)
    ro.observe(kap)
    ro.observe(ol)
    return () => ro.disconnect()
  }, [anahtar, overflow])

  // görünenler: ilk `sigan` sekme; seçili dışarıda kaldıysa son görünenin yerine geçer (sıra korunur)
  let gorunen = items
  if (sigan !== null && sigan < items.length) {
    const ilk = items.slice(0, sigan)
    const secili = items.find((t) => t.key === active)
    gorunen = secili && !ilk.includes(secili) ? [...ilk.slice(0, Math.max(0, sigan - 1)), secili] : ilk
  }
  const gizli = items.filter((t) => !gorunen.includes(t))

  useEffect(() => {
    if (!menu) return undefined
    const disari = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setMenu(false)
    }
    const esc = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      setMenu(false)
    }
    document.addEventListener('mousedown', disari)
    document.addEventListener('keydown', esc, true)
    return () => {
      document.removeEventListener('mousedown', disari)
      document.removeEventListener('keydown', esc, true)
    }
  }, [menu])

  function onKey(e: ReactKeyboardEvent<HTMLDivElement>) {
    const i = gorunen.findIndex((t) => t.key === active)
    let n = -1
    if (e.key === 'ArrowRight') n = (i + 1) % gorunen.length
    else if (e.key === 'ArrowLeft') n = (i - 1 + gorunen.length) % gorunen.length
    else if (e.key === 'Home') n = 0
    else if (e.key === 'End') n = gorunen.length - 1
    if (n < 0) return
    e.preventDefault()
    const next = gorunen[n]
    if (next) {
      onChange(next.key)
      refs.current[next.key]?.focus()
    }
  }

  const icerik = (t: TabStripItem<K>) => (
    <>
      {t.icon && <Icon name={t.icon} size={14} />}
      <span className="dui-tabstrip__label">{t.label}</span>
      {t.count !== undefined && (
        <span className={`dui-tabstrip__count${t.tone === 'kritik' ? ' dui-tabstrip__count--kritik' : ''}${t.count === null ? ' dui-tabstrip__count--yok' : ''}`}>
          {t.count ?? 'veri yok'}
        </span>
      )}
    </>
  )

  return (
    <div className="dui-tabstrip" data-testid="sekme-satiri">
      <div className="dui-tabstrip__tabs" ref={alan}>
        <div className="dui-tabstrip__list" role="tablist" aria-label={label} onKeyDown={onKey}>
          {gorunen.map((t) => (
            <button
              key={t.key}
              ref={(el) => {
                refs.current[t.key] = el
              }}
              type="button"
              role="tab"
              id={`${base}-tab-${t.key}`}
              aria-selected={t.key === active}
              aria-controls={`${base}-panel`}
              tabIndex={t.key === active ? 0 : -1}
              className={t.key === active ? 'dui-tabstrip__tab dui-tabstrip__tab--on' : 'dui-tabstrip__tab'}
              title={t.title}
              onClick={() => onChange(t.key)}
              data-sekme={t.key}
            >
              {icerik(t)}
            </button>
          ))}
        </div>
        {gizli.length > 0 && (
          <span className="dui-vmenu dui-tabstrip__more" ref={menuRef}>
            <button
              type="button"
              className="dui-tabstrip__tab dui-tabstrip__plus"
              aria-haspopup="menu"
              aria-expanded={menu}
              aria-label={`${gizli.length} sekme daha: ${gizli.map((t) => t.label).join(', ')}`}
              onClick={() => setMenu(!menu)}
              data-testid="sekme-arti"
            >
              {dahaFazla(gizli.length)}
            </button>
            {menu && (
              <div ref={menuTut} className="dui-vmenu__panel dui-vmenu__panel--menu dui-tabstrip__menu" role="menu" aria-label={`${label} · diğer`}>
                {gizli.map((t) => (
                  <button
                    key={t.key}
                    type="button"
                    role="menuitem"
                    className="dui-vmenu__pick dui-vmenu__pick--row"
                    onClick={() => {
                      setMenu(false)
                      onChange(t.key)
                    }}
                  >
                    {icerik(t)}
                  </button>
                ))}
              </div>
            )}
          </span>
        )}
        {/* ölçü katmanı: her sekmenin doğal genişliği (görünmez, erişilebilirlik ağacında yok) */}
        <div className="dui-tabstrip__olcu" ref={olcu} aria-hidden="true">
          {items.map((t) => (
            <span key={t.key} className="dui-tabstrip__tab" data-olcu="sekme">
              {icerik(t)}
            </span>
          ))}
          <span className="dui-tabstrip__tab" data-olcu="arti">
            {dahaFazla(items.length)}
          </span>
        </div>
      </div>
      {end && <div className="dui-tabstrip__end">{end}</div>}
    </div>
  )
}

/** Sekme paneli: `Tabs size="md"` / `TabStrip` ile aynı `idBase` (aria-controls/labelledby eşleşir). Liste yüksekliği kabın kalanı. */
export function TabStripPanel({ idBase, active, children }: { idBase: string; active: string; children: ReactNode }) {
  return (
    <div role="tabpanel" id={`${idBase}-panel`} aria-labelledby={`${idBase}-tab-${active}`} className="dui-tabstrip__panel dui-fill">
      {children}
    </div>
  )
}
