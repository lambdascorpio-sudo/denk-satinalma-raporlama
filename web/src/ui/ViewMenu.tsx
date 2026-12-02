import { useEffect, useId, useRef, useState, useSyncExternalStore, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react'
import { useEkrandaTut } from './ekrandaTut'
import { Icon, type IconName } from './Icon'

/**
 * Kayıtlı görünüm listesi (mesaj6 kayitli-gorunum) ve "⋯" menüsü. Ayrı açılır "Görünümler" düğmesi (eski ViewMenu)
 * Tur 6'dan beri kullanılmıyordu, T12B'de kaldırıldı; liste gövdesi "⋯" menüsünün alt menüsünde. İş alanı BİLMEZ.
 */
export interface ViewItem {
  id: string
  name: string
  /** "benim · 2 süzgeç" / "<sahip> · paylaşıldı" */
  meta: string
  active?: boolean
  /** satır içi küçük eylemler (yeniden adlandır, sil) */
  tools?: ReactNode
}

/** Görünüm listesi gövdesi: "Daha fazla" menüsünün alt menüsünde. */
export function ViewMenuBody({
  title,
  items,
  emptyText,
  dirtyNote,
  actions,
  onSelect,
}: {
  title?: ReactNode
  items: ViewItem[]
  emptyText?: ReactNode
  dirtyNote?: ReactNode
  actions?: ReactNode
  onSelect: (id: string) => void
}) {
  return (
    <>
      {title && <div className="dui-vmenu__title">{title}</div>}
      {items.length === 0 ? (
        <p className="dui-facet__note">{emptyText}</p>
      ) : (
        <ul className="dui-vmenu__list">
          {items.map((v) => (
            <li key={v.id} className={v.active ? 'dui-vmenu__item dui-vmenu__item--active' : 'dui-vmenu__item'}>
              <button type="button" className="dui-vmenu__pick" aria-current={v.active ? 'true' : undefined} onClick={() => onSelect(v.id)}>
                <span className="dui-vmenu__name">{v.name}</span>
                <span className="dui-vmenu__meta">{v.meta}</span>
              </button>
              {v.tools && <span className="dui-vmenu__tools">{v.tools}</span>}
            </li>
          ))}
        </ul>
      )}
      {dirtyNote && <div className="dui-vmenu__dirty">{dirtyNote}</div>}
      {actions && <div className="dui-vmenu__actions">{actions}</div>}
    </>
  )
}

// ── Tur 67-A: süren indirmeler (ortak indirme yolu `indir` doldurur) — düğme/menü öğesi "Hazırlanıyor…" + dönen gösterge,
// ikinci tıklama yok sayılır. ui katmanında: düğmeler (ActionBar · MoreMenu · DisaAktarDugmesi) adresle sorar.
const surenIndirmeler = new Set<string>()
const indirmeAboneleri = new Set<() => void>()
let indirmeSurumu = 0
function indirmeYayinla() {
  indirmeSurumu += 1
  indirmeAboneleri.forEach((f) => f())
}
/** Bu adresin indirmesi sürüyor mu (anlık). */
export function indirmeSuruyor(url: string | null | undefined): boolean {
  return !!url && surenIndirmeler.has(url)
}
/** İndirmeyi başlatır; aynı adres zaten iniyorsa false (iki kez tıklama engeli). */
export function indirmeBaslat(url: string): boolean {
  if (surenIndirmeler.has(url)) return false
  surenIndirmeler.add(url)
  indirmeYayinla()
  return true
}
export function indirmeBitti(url: string): void {
  if (surenIndirmeler.delete(url)) indirmeYayinla()
}
function indirmeAbone(f: () => void) {
  indirmeAboneleri.add(f)
  return () => {
    indirmeAboneleri.delete(f)
  }
}
/** Adresin indirmesi sürerken true (yeniden çizer). */
export function useIndiriliyor(url: string | null | undefined): boolean {
  useSyncExternalStore(indirmeAbone, () => indirmeSurumu, () => indirmeSurumu)
  return indirmeSuruyor(url)
}
/** "Hazırlanıyor…" metni — tüm Excel düğmelerinde aynı. */
export const HAZIRLANIYOR = 'Hazırlanıyor…'

/** "Daha fazla" menüsünün öğesi: ya doğrudan eylem (`onSelect`) ya da aynı panelde açılan alt menü (`submenu`). */
export interface MoreMenuItem {
  key: string
  label: string
  icon?: IconName
  /** sağda kısa ek (ör. açık olanın adı) */
  hint?: string
  /** öğede uyarı noktası (ör. kaydedilmemiş değişiklik) */
  dot?: boolean
  onSelect?: () => void
  submenu?: { title: string; render: (close: () => void) => ReactNode }
  /** Tur 56: kapalı öğe GİZLENMEZ — kilit ikonu + neden öğenin içinde; seçilince bir şey yapmaz */
  kilit?: string | null
  /** öğe kimliği (`data-eylem`: eylem sözlüğü anahtarı, `data-url`: indirme adresi — denetim/test) */
  eylem?: string
  url?: string | null
  /** öğenin ipucu (ör. dışa aktarma kapsamı "1.723 satır, şu anki süzgeçle") */
  ipucu?: string | null
  testId?: string
}

/**
 * Tek "⋯" (daha fazla) menüsü (Tur 6 H6): çubuğun sağındaki seyrek eylemler tek ikon düğmede. Klavye: açılınca ilk
 * öğe odakta; ↑/↓/Home/End gezinir; Enter/Boşluk seçer; → alt menüyü açar; Esc alt menüden geri, kökte kapatır ve
 * odağı düğmeye verir. Alt menü aynı panelde "Geri" ile açılır. İş alanı bilmez.
 */
export function MoreMenu({
  label = 'Daha fazla',
  items,
  dot,
  dotLabel,
  status,
  onOpen,
  icon = 'ellipsis',
}: {
  label?: string
  items: MoreMenuItem[]
  /** tetik düğmesinin ikonu (Tur 69-A: telefon sıralama menüsü `arrow-up-down`); verilmezse "⋯" */
  icon?: IconName
  /** düğmede uyarı noktası */
  dot?: boolean
  dotLabel?: string
  /** kısa geri bildirim (ör. "Bağlantı kopyalandı"); ekran okuyucuya duyurulur */
  status?: ReactNode
  onOpen?: () => void
}) {
  useIndiriliyor(null) // Tur 67-A: süren indirme değişince öğe/düğme "Hazırlanıyor…" çizilir
  const iniyor = items.some((i) => indirmeSuruyor(i.url))
  const [open, setOpen] = useState(false)
  const [alt, setAlt] = useState<string | null>(null)
  const id = useId()
  const wrap = useRef<HTMLSpanElement>(null)
  const btn = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const panelTut = useEkrandaTut<HTMLDivElement>(() => btn.current, panel)
  const donus = useRef<string | null>(null)
  const altOge = alt !== null ? items.find((i) => i.key === alt && i.submenu) : undefined
  // kapanınca odağı düğmeye ver (istek sayacı: çizimde ref'e dokunulmaz)
  const [odakIste, setOdakIste] = useState(0)
  useEffect(() => {
    if (odakIste > 0) btn.current?.focus()
  }, [odakIste])

  function kapat(odak = false) {
    setOpen(false)
    setAlt(null)
    if (odak) setOdakIste((n) => n + 1)
  }

  useEffect(() => {
    if (!open) return
    function onDown(e: MouseEvent) {
      const t = e.target as Node
      // açık diyalog (ör. kaydet penceresi) menünün dışında çizilir; oradaki tıklama menüyü kapatmaz
      if (wrap.current && !wrap.current.contains(t) && !(t instanceof Element && t.closest('[role="dialog"]'))) {
        setOpen(false)
        setAlt(null)
      }
    }
    function onKey(e: KeyboardEvent) {
      if (e.key !== 'Escape') return
      // menünün dışındaki açık diyalogun Esc'i onundur
      const odak = document.activeElement
      if (odak && !wrap.current?.contains(odak) && odak.closest('[role="dialog"]')) return
      e.stopPropagation()
      if (alt !== null) {
        donus.current = alt
        setAlt(null)
      } else {
        setOpen(false)
        btn.current?.focus()
      }
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey, true)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey, true)
    }
  }, [open, alt])

  // odak: kökte ilk öğe (ya da alt menüden dönülen öğe); alt menüde "Geri"
  useEffect(() => {
    if (!open || !panel.current) return
    if (alt !== null) {
      panel.current.querySelector<HTMLElement>('.dui-vmenu__back')?.focus()
      return
    }
    const hedef = donus.current
    donus.current = null
    const ogeler = [...panel.current.querySelectorAll<HTMLElement>('[role="menuitem"]')]
    const ilk = ogeler.find((o) => o.dataset.key === hedef) ?? ogeler[0]
    ilk?.focus()
  }, [open, alt])

  function sec(it: MoreMenuItem) {
    if (it.kilit || indirmeSuruyor(it.url)) return
    if (it.submenu) {
      setAlt(it.key)
      return
    }
    kapat(true)
    it.onSelect?.()
  }

  function tus(e: ReactKeyboardEvent<HTMLDivElement>) {
    const ogeler = [...e.currentTarget.querySelectorAll<HTMLElement>('[role="menuitem"]')]
    const i = ogeler.indexOf(document.activeElement as HTMLElement)
    let j: number | null = null
    if (e.key === 'ArrowDown') j = (i + 1) % ogeler.length
    else if (e.key === 'ArrowUp') j = (i - 1 + ogeler.length) % ogeler.length
    else if (e.key === 'Home') j = 0
    else if (e.key === 'End') j = ogeler.length - 1
    else if (e.key === 'ArrowRight' && i >= 0) {
      const it = items.find((x) => x.key === ogeler[i]?.dataset.key)
      if (it?.submenu) {
        e.preventDefault()
        setAlt(it.key)
      }
      return
    } else if (e.key === 'Tab') {
      kapat()
      return
    }
    if (j === null) return
    e.preventDefault()
    ogeler[j]?.focus()
  }

  return (
    <span ref={wrap} className="dui-vmenu">
      <button
        ref={btn}
        type="button"
        className="dui-btn dui-btn--default dui-btn--icon dui-vmenu__trigger"
        aria-label={iniyor ? `${label} · ${HAZIRLANIYOR}` : label}
        title={iniyor ? HAZIRLANIYOR : label}
        aria-busy={iniyor ? 'true' : undefined}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? `${id}-m` : undefined}
        onClick={() => {
          if (open) kapat()
          else {
            onOpen?.()
            setOpen(true)
          }
        }}
      >
        {iniyor ? <Icon name="loader-circle" className="dui-spin" /> : <Icon name={icon} />}
        {dot && <span className="dui-vmenu__dot" role="img" aria-label={dotLabel ?? 'uyarı'} />}
      </button>
      {open && !altOge && (
        <div ref={panelTut} id={`${id}-m`} className="dui-vmenu__panel dui-vmenu__panel--menu" role="menu" aria-label={label} onKeyDown={tus}>
          {items.map((it) => (
            <button
              key={it.key}
              type="button"
              role="menuitem"
              tabIndex={-1}
              data-key={it.key}
              className={it.kilit ? 'dui-vmenu__pick dui-vmenu__pick--row dui-vmenu__pick--kilitli' : 'dui-vmenu__pick dui-vmenu__pick--row'}
              aria-haspopup={it.submenu && !it.kilit ? 'dialog' : undefined}
              aria-disabled={it.kilit ? 'true' : undefined}
              title={it.kilit ? `${it.label} kilitli: ${it.kilit}` : (it.ipucu ?? undefined)}
              data-eylem={it.eylem}
              data-kilitli={it.kilit ? 'true' : undefined}
              data-url={it.url ?? undefined}
              data-testid={it.testId}
              aria-busy={indirmeSuruyor(it.url) ? 'true' : undefined}
              onClick={() => sec(it)}
            >
              {indirmeSuruyor(it.url) ? <Icon name="loader-circle" className="dui-muted-icon dui-spin" /> : it.icon && <Icon name={it.icon} className="dui-muted-icon" />}
              <span className="dui-vmenu__name">{indirmeSuruyor(it.url) ? HAZIRLANIYOR : it.label}</span>
              {it.kilit ? (
                <>
                  <small className="dui-vmenu__meta dui-vmenu__neden">{it.kilit}</small>
                  <Icon name="lock" className="dui-muted-icon" />
                </>
              ) : (
                it.hint && <span className="dui-vmenu__meta dui-vmenu__hint">{it.hint}</span>
              )}
              {it.dot && <span className="dui-vmenu__dot" role="img" aria-label={dotLabel ?? 'uyarı'} />}
              {it.submenu && !it.kilit && <Icon name="chevron-right" className="dui-muted-icon" />}
            </button>
          ))}
        </div>
      )}
      {open && altOge?.submenu && (
        <div ref={panelTut} id={`${id}-m`} className="dui-vmenu__panel" role="dialog" aria-label={altOge.submenu.title}>
          <button
            type="button"
            className="dui-vmenu__pick dui-vmenu__pick--row dui-vmenu__back"
            aria-label={`Geri: ${label}`}
            onClick={() => {
              donus.current = altOge.key
              setAlt(null)
            }}
          >
            <Icon name="chevron-left" className="dui-muted-icon" />
            <span className="dui-vmenu__title">{altOge.submenu.title}</span>
          </button>
          {altOge.submenu.render(() => kapat(true))}
        </div>
      )}
      <span role="status" className="dui-vmenu__status">
        {status}
      </span>
    </span>
  )
}
