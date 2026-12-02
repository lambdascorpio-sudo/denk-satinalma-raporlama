import { useEffect, useLayoutEffect, useRef, type KeyboardEvent as ReactKeyboardEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { Icon, type IconName } from './Icon'
import { Kbd, TelefonListeContext } from './Controls'
import { restoreFocus } from './DataTable'
import { MQ_PHONE, useMedia } from './useMedia'

/**
 * Sağdan açılan çekmece katmanı (tasarım `drawer`). Yığın mantığı (hangi katman, URL) çağıranda;
 * bu bileşen yalnız bir katmanın görünümü ve odak/erişilebilirlik kurallarıdır.
 * `fromTop` 0 = en üst; alttakiler sola kayarak kenarı görünür.
 * Esc en üst katmanı kapatır (yığında da yalın kullanımda da — başlıktaki Esc rozeti her yerde doğru);
 * olayı daha önce bir açılır kutu/diyalog tükettiyse (defaultPrevented) dokunmaz.
 * Kapanınca odak açılmadan önceki yere (ör. tablo, etkin satır) döner; o öğe yoksa sayfadaki tabloya.
 */
export function Drawer({
  title,
  kind,
  crumbs,
  sub,
  depth,
  fromTop,
  isTop,
  onClose,
  actions,
  tabs,
  children,
  backLabel,
  onBack,
  onActivate,
  wide,
  width,
  chain,
  linkRight,
  scope,
  notice,
  modal,
  onResize,
}: {
  title: ReactNode
  /** tür etiketi + simge (başlığın üstünde; Mesaj 25 bölge 1) */
  kind?: ReactNode
  crumbs?: ReactNode[]
  sub?: ReactNode
  depth: number
  fromTop: number
  isTop: boolean
  onClose: () => void
  actions?: ReactNode
  tabs?: ReactNode
  children: ReactNode
  /** telefonda yığın yerine üstte geri oku + önceki seviyenin adı */
  backLabel?: string
  /** geri okunun eylemi (verilmezse `onClose`) — kapatmadan ayrı: ör. katmanın kendi geçmişinde bir geri. Verilince geri
   * oku her genişlikte görünür (verilmezse yalnız telefonda). */
  onBack?: () => void
  /** alttaki seviyenin görünen şeridine tıklanınca o seviyeye in */
  onActivate?: () => void
  /** geniş katman (yan yana sütunlu içerik; mesaj12 karşılaştırma) */
  wide?: boolean
  /** yan yana düzende px genişlik (yoksa tasarım belirteci) */
  width?: number
  /** ilişkili zincir rengi: üstte 3 px şerit (yalnız ilişki; durum rengi değil) */
  chain?: 'teal' | 'mor'
  /** sağındaki (daha eski) çekmeceyle aynı zincirde: sınırda bağ simgesi */
  linkRight?: boolean
  /** başlık altı kapsam satırı (mono) */
  scope?: ReactNode
  /** kapsam şeridi gibi nötr bildirim (başlığın altında) */
  notice?: ReactNode
  /** aria-modal (odak modunda en yeni çekmece); verilmezse isTop */
  modal?: boolean
  /** sol kenardan sürükleyerek genişlik (px; sınırı çağıran uygular) */
  onResize?: (px: number) => void
}) {
  const headingRef = useRef<HTMLHeadingElement>(null)
  const asideRef = useRef<HTMLElement>(null)
  // Tur 83 (telefon ölçümü: tam ekran çekmecede başlık bloğu 230–300 px, gövde 519 px'e sıkışıyordu): telefonda alt bilgi
  // satırları başlıktan gövdenin başına iner (gövdeyle kayar); başlık yalnız geri · tür · kapat, ad, kapsam ve sekmeler.
  const telefon = useMedia(MQ_PHONE)
  const titleId = `cekmece-baslik-${depth}`
  const closeRef = useRef(onClose)
  useEffect(() => {
    closeRef.current = onClose
  })

  // Açılışta odağın yeri saklanır (başlığa geçmeden ÖNCE); sökülünce geri verilir (Tur 18 Ş3).
  useEffect(() => {
    const prev = document.activeElement
    return () => restoreFocus(prev)
  }, [])
  useEffect(() => {
    if (isTop) headingRef.current?.focus()
  }, [isTop])
  // Esc yalnız odaktaki (modal) en yeni katmanı kapatır; odak sayfadaysa Esc sayfanındır (Tur 22-B odak modu).
  const escDinle = modal ?? isTop
  useEffect(() => {
    if (!escDinle) return
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape' && !e.defaultPrevented) {
        e.preventDefault()
        closeRef.current()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [escDinle])

  const yanYana = width !== undefined
  const style: Record<string, string | number> = { ['--dui-drawer-depth']: yanYana ? 0 : fromTop }
  if (yanYana) style['--dui-drawer-w'] = `${width}px`

  function surukle(e: ReactPointerEvent<HTMLDivElement>) {
    if (!onResize || !asideRef.current) return
    e.preventDefault()
    const x0 = e.clientX
    const w0 = asideRef.current.getBoundingClientRect().width
    const move = (ev: PointerEvent) => onResize?.(w0 + (x0 - ev.clientX))
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }
  function tusla(e: ReactKeyboardEvent<HTMLDivElement>) {
    if (!onResize || width === undefined) return
    if (e.key === 'ArrowLeft') onResize(width + 10)
    else if (e.key === 'ArrowRight') onResize(width - 10)
    else return
    e.preventDefault()
  }

  const cls = ['dui-drawer', wide && 'dui-drawer--wide', yanYana && 'dui-drawer--yan', chain && `dui-drawer--zincir-${chain}`].filter(Boolean).join(' ')
  return (
    // Tur 86: çekmece içi segment ve aramalar listenin Filtre/⋯ sayfasına çıkmaz
    <TelefonListeContext.Provider value={null}>
    <aside
      ref={asideRef}
      className={cls}
      role="dialog"
      aria-modal={(modal ?? isTop) ? 'true' : undefined}
      aria-hidden={yanYana || isTop ? undefined : 'true'}
      aria-labelledby={titleId}
      data-depth={depth}
      style={style}
    >
      {!yanYana && !isTop && onActivate && (
        <button type="button" className="dui-drawer__strip" tabIndex={-1} onClick={onActivate} aria-label="Bu seviyeye dön" />
      )}
      {onResize && yanYana && (
        <div
          className="dui-drawer__resize"
          role="separator"
          aria-orientation="vertical"
          aria-label="Çekmece genişliği"
          aria-valuenow={width}
          tabIndex={0}
          onPointerDown={surukle}
          onKeyDown={tusla}
        />
      )}
      {linkRight && chain && (
        <span className="dui-drawer__bag" aria-hidden="true">
          <Icon name="link" size={12} />
        </span>
      )}
      <div className="dui-drawer__head">
        {backLabel && (
          <button type="button" className={onBack ? 'dui-drawer__back dui-drawer__back--gecmis' : 'dui-drawer__back'} onClick={onBack ?? onClose}>
            <Icon name="chevron-left" size={16} />
            {backLabel}
          </button>
        )}
        <div className="dui-drawer__bar">
          {crumbs && crumbs.length > 0 && (
            <nav className="dui-drawer__crumbs" aria-label="Çekmece yığını">
              {crumbs.map((c, i) => (
                <span key={i} className={i === crumbs.length - 1 ? 'dui-crumb dui-crumb--last' : 'dui-crumb'}>
                  {i > 0 && <Icon name="chevron-right" size={14} />}
                  {c}
                </span>
              ))}
            </nav>
          )}
          <span className="dui-drawer__actions">
            {actions}
            <Kbd>Esc</Kbd>
            <button type="button" className="dui-drawer__close" onClick={onClose} aria-label="Çekmeceyi kapat">
              <Icon name="x" size={18} />
            </button>
          </span>
        </div>
        {kind && <span className="dui-drawer__tur">{kind}</span>}
        <h2 id={titleId} ref={headingRef} tabIndex={-1} className="dui-drawer__title" title={typeof title === 'string' ? title : undefined}>
          {title}
        </h2>
        {scope && <div className="dui-drawer__scope">{scope}</div>}
        {notice}
        {sub && !telefon && <div className="dui-drawer__sub">{sub}</div>}
        {tabs}
      </div>
      <div className="dui-drawer__body">
        {sub && telefon && <div className="dui-drawer__sub">{sub}</div>}
        {children}
      </div>
    </aside>
    </TelefonListeContext.Provider>
  )
}

/** Çekmece arka planı: tıklama en üst katmanı kapatır. */
export function DrawerBackdrop({ onClick }: { onClick: () => void }) {
  return <div className="dui-drawer-backdrop" onClick={onClick} aria-hidden="true" />
}

export interface DrawerLayerSpec {
  key: string
  title: ReactNode
  /** tür etiketi + simge (başlığın üstünde) */
  kind?: ReactNode
  /** yol/geri etiketi için düz metin */
  crumb: string
  content: ReactNode
  /** başlık altı satır (ör. bağlı kayıtlar, tarih) */
  sub?: ReactNode
  /** sekme şeridi (Tabs) */
  tabs?: ReactNode
  /** başlık çubuğunda Esc'in solundaki eylemler (ör. bağlantı kopyala) */
  actions?: ReactNode
  /** geniş katman (yan yana sütunlu içerik) */
  wide?: boolean
  /** yan yana düzende px genişlik */
  width?: number
  /** ortak iz (verilmezse yığın kırıntısı); öğe tıklanabilir olabilir (Tur 37-P2: ikinci yuvada kök adı) */
  trail?: ReactNode[]
  chain?: 'teal' | 'mor'
  linkRight?: boolean
  scope?: ReactNode
  notice?: ReactNode
  /** bu katmanı kapat (verilmezse en üst katman kapanır) */
  onClose?: () => void
  /** telefonda geri etiketi (verilmezse önceki katmanın kırıntısı) */
  backLabel?: string
  /** geri okunun eylemi (verilmezse `onClose`) */
  onBack?: () => void
  /** yan yana düzende bu katmanın sol kenarından sürükleyerek genişlik (px; sınırı çağıran uygular) */
  onResize?: (px: number) => void
}

/**
 * Çekmece yığını / yan yana çalışma yüzeyi (durum çağıranda, ör. URL + çekmece yöneticisi). Esc en yeni katmanı
 * kapatır (`Drawer` dinler) — olayı daha önce bir açılır kutu tükettiyse (defaultPrevented) dokunmaz.
 * `mode` verilmezse eski yığın: alttaki seviyeler solda şerit. `yan`: katmanlar yan yana, en yeni (dizide son) en
 * solda — sayfanın yanında. `focus`: sayfa soluk zeminin arkasında; zemine tıklama `onPageFocus` (çekmece kapanmaz).
 */
export function DrawerStack({
  layers,
  onCloseTop,
  onGoTo,
  mode,
  focus = true,
  onPageFocus,
  onDrawerFocus,
  onResize,
}: {
  layers: DrawerLayerSpec[]
  onCloseTop: () => void
  /** i. seviyeye in (üstündekiler kapanır) */
  onGoTo?: (index: number) => void
  mode?: 'yan' | 'ust' | 'tam'
  focus?: boolean
  onPageFocus?: () => void
  onDrawerFocus?: () => void
  /** katman kendi `onResize`'ını vermediyse en yeni katmanın sürükleme işleyicisi */
  onResize?: (px: number) => void
}) {
  const n = layers.length
  if (n === 0) return null
  const yan = mode === 'yan'
  return (
    <div className={mode ? `dui-drawer-root dui-drawer-root--${mode}` : 'dui-drawer-root'}>
      {focus && <DrawerBackdrop onClick={onPageFocus ?? onCloseTop} />}
      <div className="dui-drawer-row" onPointerDown={onDrawerFocus} onFocus={onDrawerFocus}>
        {layers.map((l, i) => (
          <Drawer
            key={l.key}
            title={l.title}
            kind={l.kind}
            sub={l.sub}
            tabs={l.tabs}
            actions={l.actions}
            crumbs={l.trail ?? layers.slice(0, i + 1).map((x) => x.crumb)}
            depth={i}
            fromTop={n - 1 - i}
            isTop={i === n - 1}
            modal={i === n - 1 && focus}
            onClose={l.onClose ?? onCloseTop}
            backLabel={l.backLabel ?? (i > 0 ? layers[i - 1]?.crumb : undefined)}
            onBack={l.onBack}
            onActivate={onGoTo ? () => onGoTo(i) : undefined}
            wide={l.wide}
            width={yan ? l.width : undefined}
            chain={l.chain}
            linkRight={l.linkRight}
            scope={l.scope}
            notice={l.notice}
            onResize={yan ? (l.onResize ?? (i === n - 1 ? onResize : undefined)) : undefined}
          >
            {l.content}
          </Drawer>
        ))}
      </div>
    </div>
  )
}

export interface DockItem {
  key: string
  icon: IconName
  label: string
  /** mono not (ör. farklı kapsam) — nötr işaretle gösterilir */
  note?: string
  chain?: 'teal' | 'mor'
  onOpen: () => void
  onClose: () => void
}

/** Dock görünürken çekmece gövdesinin alttan bıraktığı pay (dock'un pencere altından üst kenarına + 8 px boşluk). */
export const DOCK_PAY_DEGISKENI = '--dui-dock-pay'

/**
 * Küçültülen çekmeceler: alt kenarda çipler (en çok 6; sayıyı çağıran sınırlar). Çipe tıkla = geri aç.
 * Tur 35-A: dock açık çekmecenin içeriğini örtmez — yüksekliği ölçülür, `--dui-dock-pay` kökte yayımlanır, çekmece
 * gövdesi o kadar alttan pay alır (ui.css `.dui-drawer__body`). Dock kalkınca değişken silinir.
 */
export function DrawerDock({ items, label = 'Küçültülen çekmeceler' }: { items: DockItem[]; label?: string }) {
  const ref = useRef<HTMLElement>(null)
  const gorunur = items.length > 0
  useLayoutEffect(() => {
    const el = ref.current
    const kok = document.documentElement
    if (!gorunur || !el) return
    const olc = () => {
      const pay = Math.max(0, Math.ceil(window.innerHeight - el.getBoundingClientRect().top) + 8)
      kok.style.setProperty(DOCK_PAY_DEGISKENI, `${pay}px`)
    }
    olc()
    window.addEventListener('resize', olc)
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(olc)
    ro?.observe(el)
    return () => {
      window.removeEventListener('resize', olc)
      ro?.disconnect()
      kok.style.removeProperty(DOCK_PAY_DEGISKENI)
    }
  }, [gorunur])
  if (!gorunur) return null
  return (
    <section ref={ref} className="dui-dock" aria-label={label}>
      <span className="dui-dock__title">Küçültülen</span>
      {items.map((c) => (
        <span key={c.key} className={['dui-dock__chip', c.note && 'dui-dock__chip--farkli', c.chain && `dui-dock__chip--zincir-${c.chain}`].filter(Boolean).join(' ')}>
          <button type="button" className="dui-dock__open" onClick={c.onOpen} title={c.note ? `${c.label} · ${c.note}` : c.label}>
            <Icon name={c.icon} size={14} />
            <span className="dui-dock__text">
              <span className="dui-dock__label">{c.label}</span>
              {c.note && <span className="dui-dock__note">{c.note}</span>}
            </span>
          </button>
          <button type="button" className="dui-dock__close" onClick={c.onClose} aria-label={`Çipi kapat: ${c.label}`}>
            <Icon name="x" size={12} />
          </button>
        </span>
      ))}
    </section>
  )
}

export interface TabItem<K extends string> {
  key: K
  label: string
}

/** Sekmeler: Mesaj 40'ta tek bileşen `Tabs` (ui/Tabs.tsx) — çekmece sekmeleri onun kompakt boyudur. */

export function TabPanel({ idBase, tabKey, children }: { idBase: string; tabKey: string; children: ReactNode }) {
  return (
    <div role="tabpanel" id={`${idBase}-panel-${tabKey}`} aria-labelledby={`${idBase}-tab-${tabKey}`} className="dui-tabpanel">
      {children}
    </div>
  )
}
