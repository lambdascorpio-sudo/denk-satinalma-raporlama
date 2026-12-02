import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { Icon, type IconName } from './Icon'
import { Kbd } from './Controls'
import { restoreFocus } from './DataTable'

/**
 * Onay diyaloğu (ds-bilesenler · Dialog): geri dönüşü zor işlemden önce ne olacağını madde madde söyler.
 * - Odak GÜVENLİ seçenekte başlar (`data-autofocus` taşıyan öğe; yoksa ilk düğme) — Enter yanlışlıkla onaylamaz.
 * - Esc ve arka plan tıklaması kapatır; Tab diyalog içinde döner.
 * Açılmadıysa hiçbir şey basmaz.
 */
export interface DialogProps {
  open: boolean
  title: ReactNode
  sub?: ReactNode
  icon?: IconName
  children?: ReactNode
  footerNote?: ReactNode
  /** onay: alt satırdaki seçenekler · geniş: başlıktaki eylemler (Kapat'ın solunda) */
  actions?: ReactNode
  onClose: () => void
  /**
   * Mesaj 40 (kural F, katman karar tablosu: onay → Dialog): `onay` (varsayılan) geri dönüşü zor işlemden önce;
   * `genis` kayıt dışı büyük içerik (eski Modal: çekmecelerin üstünde, en çok 1280 px, gövde kendi içinde kayar).
   */
  size?: 'onay' | 'genis'
  /**
   * Tur 63-H (Mesaj 41 B): `iki` = onay diyaloğunun iki bölmeli hâli (sol form · sağ önce → sonra; en çok 900 px);
   * telefonda (≤767) alt sayfa olur. Gövdenin iki çocuğu bölmelerdir. Yalnız `size="onay"` ile.
   */
  bolme?: 'tek' | 'iki'
  /**
   * Tur 63-H EK-H3: tek bölmeli onay diyaloğu da telefonda (≤767) alt sayfa olur — başlık ve eylemler sabit, yalnız gövde
   * kayar (`bolme="iki"` bunu kendiliğinden yapar). Yalnız `size="onay"` ile.
   */
  altSayfa?: boolean
  /** geniş: başlık yanındaki (i) */
  info?: ReactNode
  /** geniş: kapanınca odağın döneceği öğe */
  donus?: HTMLElement | null
  testId?: string
}

/** Tek pencere bileşeni: `size="onay"` onay diyaloğu, `size="genis"` geniş pencere. Açılmadıysa hiçbir şey basmaz. */
export function Dialog(p: DialogProps) {
  if (p.size === 'genis') {
    return p.open ? (
      <GenisPencere title={p.title} sub={p.sub} info={p.info} actions={p.actions} onClose={p.onClose} donus={p.donus} testId={p.testId}>
        {p.children}
      </GenisPencere>
    ) : null
  }
  return <OnayDialog {...p} />
}

function OnayDialog({ open, title, sub, icon, children, footerNote, actions, onClose, testId, bolme, altSayfa }: DialogProps) {
  const alt = bolme === 'iki' || altSayfa === true
  const titleId = useId()
  const ref = useRef<HTMLDivElement>(null)
  const back = useRef<Element | null>(null)

  useEffect(() => {
    if (!open) return
    back.current = document.activeElement
    const root = ref.current
    // Tur 61-E1: (i) bilgi düğmesi ilk düğme sayılmaz — odak alınca balonu açar, balon içeriği örter ve ilk tıklamayı yutardı
    // Tur 85: başlıktaki Kapat düğmesi de ilk düğme sayılmaz (ilk odak pencerenin kendi seçeneğinde kalır)
    const first = root?.querySelector<HTMLElement>('[data-autofocus]') ?? root?.querySelector<HTMLElement>('button:not(.dui-bilgi__btn):not(.dui-dialog__kapat)')
    first?.focus()
    // kapanınca odak açan öğeye; o artık yoksa sayfadaki tabloya (body'ye düşüp klavye ölmesin — Tur 18 Ş3)
    return () => restoreFocus(back.current)
  }, [open])

  if (!open) return null

  function onKeyDown(e: KeyboardEvent) {
    if (e.key === 'Escape') {
      e.stopPropagation()
      onClose()
      return
    }
    if (e.key !== 'Tab' || !ref.current) return
    // Tur 85: fareli geniş ekranda gizli Kapat düğmesi Tab döngüsüne girmez (gizli öğeye odak verilemez)
    const f = [...ref.current.querySelectorAll<HTMLElement>('button, input, select, textarea, a[href], [tabindex]:not([tabindex="-1"])')].filter(
      (el) => !el.hasAttribute('disabled') && getComputedStyle(el).display !== 'none',
    )
    if (f.length === 0) return
    const a = f[0]
    const z = f[f.length - 1]
    if (e.shiftKey && document.activeElement === a) {
      e.preventDefault()
      z?.focus()
    } else if (!e.shiftKey && document.activeElement === z) {
      e.preventDefault()
      a?.focus()
    }
  }

  return (
    <div className={alt ? 'dui-dialog-backdrop dui-dialog-backdrop--alt' : 'dui-dialog-backdrop'} onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} className={['dui-dialog', bolme === 'iki' ? 'dui-dialog--iki' : '', alt ? 'dui-dialog--alt' : ''].filter(Boolean).join(' ')} role="dialog" aria-modal="true" aria-labelledby={titleId} onKeyDown={onKeyDown} data-testid={testId}>
        <header className="dui-dialog__head">
          {icon && (
            <span className="dui-dialog__icon" aria-hidden="true">
              <Icon name={icon} size={18} />
            </span>
          )}
          <span className="dui-dialog__titles">
            <h2 className="dui-dialog__title" id={titleId}>
              {title}
            </h2>
            {sub && <span className="dui-dialog__sub">{sub}</span>}
          </span>
          <span className="dui-dialog__esc">
            <Kbd>Esc</Kbd>
          </span>
          {/* Tur 85: Esc rozeti dokunmatikte kapatma yolu değil; telefon/dokunmatikte rozetin yerine bu düğme görünür (forms.css) */}
          <button type="button" className="dui-btn dui-btn--ghost dui-btn--icon dui-dialog__kapat" aria-label="Pencereyi kapat" title="Kapat · Esc" onClick={onClose}>
            <Icon name="x" />
          </button>
        </header>
        {children && <div className="dui-dialog__body">{children}</div>}
        <footer className="dui-dialog__foot">
          {footerNote && <span className="dui-dialog__note">{footerNote}</span>}
          <span className="dui-dialog__actions">{actions}</span>
        </footer>
      </div>
    </div>
  )
}

/** Adaptör (Mesaj 40: Modal → Dialog): `<Dialog open size="genis" …/>`. P1+ doğrudan Dialog kullanır. */
export function Modal(p: { title: ReactNode; sub?: ReactNode; info?: ReactNode; actions?: ReactNode; children: ReactNode; onClose: () => void; donus?: HTMLElement | null; testId?: string }) {
  return <Dialog open size="genis" {...p} />
}

/**
 * Geniş açılır pencere (Mesaj 20): çekmecelerin ÜSTÜNDE, en çok 1280 px; başlık + alt satır + (i) + sağda eylemler
 * (ör. Küçült) + Kapat. Esc / Kapat / dış tıklama kapatır; Tab pencere içinde döner; kapanınca odak `donus` öğesine
 * (yoksa açan öğeye) geri döner. Gövde kendi içinde kayar. Alan bağımsız: içerik çağırandan gelir.
 * Tur 61 (karar: "pop-up'ı tam ekran yapabilmeliyiz, iyi okuma için"): Kapat'ın solunda Tam ekran / Pencereye dön;
 * seçim bu tarayıcıda hatırlanır (telefonda pencere zaten tam ekran — düğme gizli).
 */
const TAM_EKRAN_ANAHTAR = 'dui-modal-tam-ekran'
function tamEkranOku(): boolean {
  try {
    return window.localStorage.getItem(TAM_EKRAN_ANAHTAR) === '1'
  } catch {
    return false
  }
}

function GenisPencere({
  title,
  sub,
  info,
  actions,
  children,
  onClose,
  donus,
  testId,
}: {
  title: ReactNode
  sub?: ReactNode
  info?: ReactNode
  actions?: ReactNode
  children: ReactNode
  onClose: () => void
  donus?: HTMLElement | null
  testId?: string
}) {
  const titleId = useId()
  const ref = useRef<HTMLDivElement>(null)
  const back = useRef<Element | null>(null)
  const kapat = useRef(onClose)
  const [tam, setTam] = useState(tamEkranOku)
  function tamDegistir() {
    const yeni = !tam
    setTam(yeni)
    try {
      window.localStorage.setItem(TAM_EKRAN_ANAHTAR, yeni ? '1' : '0')
    } catch {
      /* depolama kapalı: yalnız bu açılışta */
    }
  }
  useEffect(() => {
    kapat.current = onClose
  })
  useEffect(() => {
    back.current = donus ?? document.activeElement
    ref.current?.focus({ preventScroll: true })
    // Esc pencere düzeyinde de yakalanır (odak (i) panelinde/gövde dışındayken); alttaki çekmece kapanmaz
    function onKey(e: globalThis.KeyboardEvent) {
      if (e.key !== 'Escape' || e.defaultPrevented) return
      e.preventDefault()
      kapat.current()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      const geri = back.current
      // odak bir sonraki karede: pencere DOM'dan düştükten sonra
      window.setTimeout(() => {
        if (geri instanceof HTMLElement && geri.isConnected) geri.focus({ preventScroll: true })
        else restoreFocus(geri)
      }, 0)
    }
    // yalnız açılış/kapanış
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  function onKeyDown(e: KeyboardEvent) {
    if (e.key === 'Escape') {
      if (e.defaultPrevented) return // (i) paneli gibi iç öğe Esc'i tüketti
      e.preventDefault()
      e.stopPropagation()
      onClose()
      return
    }
    if (e.key !== 'Tab' || !ref.current) return
    const f = [...ref.current.querySelectorAll<HTMLElement>('button, input, select, textarea, a[href], [tabindex]:not([tabindex="-1"])')].filter(
      (el) => !el.hasAttribute('disabled'),
    )
    if (f.length === 0) return
    const a = f[0]
    const z = f[f.length - 1]
    if (e.shiftKey && (document.activeElement === a || document.activeElement === ref.current)) {
      e.preventDefault()
      z?.focus()
    } else if (!e.shiftKey && document.activeElement === z) {
      e.preventDefault()
      a?.focus()
    }
  }

  return (
    <div className={`dui-modal-backdrop${tam ? ' dui-modal-backdrop--tam' : ''}`} onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} className={`dui-modal${tam ? ' dui-modal--tam' : ''}`} role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1} onKeyDown={onKeyDown} data-testid={testId}>
        <header className="dui-modal__head">
          <h2 className="dui-modal__title" id={titleId}>
            {title}
          </h2>
          {sub && <span className="dui-modal__sub">{sub}</span>}
          {info}
          <span className="dui-modal__actions">
            {actions}
            <button
              type="button"
              className="dui-btn dui-btn--ghost dui-btn--icon dui-modal__tam"
              aria-label={tam ? 'Pencereye dön' : 'Tam ekran'}
              aria-pressed={tam}
              title={tam ? 'Pencereye dön' : 'Tam ekran'}
              onClick={tamDegistir}
              data-testid="pencere-tam-ekran"
            >
              <Icon name={tam ? 'minimize-2' : 'maximize-2'} />
            </button>
            <button type="button" className="dui-btn dui-btn--ghost dui-btn--icon" aria-label="Kapat" title="Kapat · Esc" onClick={onClose}>
              <Icon name="x" />
            </button>
          </span>
        </header>
        <div className="dui-modal__body">{children}</div>
      </div>
    </div>
  )
}

/** Diyalog gövdesinde ikonlu madde (ne olacak / ne korunur). */
export function DialogPoint({ icon, tone, children }: { icon: IconName; tone?: 'uyari' | 'iyi' | 'notr'; children: ReactNode }) {
  return (
    <p className={`dui-dialog__point dui-dialog__point--${tone ?? 'notr'}`}>
      <Icon name={icon} size={16} />
      <span>{children}</span>
    </p>
  )
}
