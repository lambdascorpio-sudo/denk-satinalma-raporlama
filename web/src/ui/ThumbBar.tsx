import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Icon } from './Icon'
import { useMedia, MQ_NAV_BOTTOM, MQ_PHONE } from './useMedia'

/**
 * Denk UI — alt çubuk (1.1 başparmak çubuğu; Tur 6 K4: tüm gezinme altta). Telefon ve tablet dikeyde (≤1023 px)
 * ekranın dibinde birincil hedefler + "Daha fazla" düğmesi; geniş ekranda HİÇ bağlanmaz (üst çubuk yeter).
 * İçerik yuvadan gelir: uygulama kendi yönlendiricisiyle kurduğu <li> öğelerini verir (bileşen iş alanı bilmez).
 * Öğe içi beklenen biçim: <a> içinde <Icon/> + <span>etiket</span>; etkin öğe `aria-current="page"`.
 * "Daha fazla" alttan açılan sayfadır (kalan gezinme grupları, tema, kullanıcı, çıkış — içerik çağırandan).
 */
export function ThumbBar({
  items,
  label = 'Hızlı gezinme',
  more,
  navKey,
}: {
  items: ReactNode[]
  label?: string
  more?: {
    label: string
    /** sayfa başlığı (verilmezse label) */
    title?: string
    /** Tur 86-h: telefonda görünen kısa etiket; erişilebilir ad `label` kalır */
    kisa?: string
    /** etkin sayfa bu sayfanın içindeyse düğme vurgulanır */
    active?: boolean
    content: ReactNode
  }
  /** değişince "Daha fazla" sayfası kapanır (ör. geçerli yol) */
  navKey?: string
}) {
  const navBottom = useMedia(MQ_NAV_BOTTOM)
  const phone = useMedia(MQ_PHONE)
  const [open, setOpen] = useState(false)
  const [lastKey, setLastKey] = useState(navKey)
  if (navKey !== lastKey) {
    setLastKey(navKey)
    setOpen(false)
  }
  const id = useId()
  const sheetRef = useRef<HTMLDivElement>(null)
  const btnRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    sheetRef.current?.focus()
    const btn = btnRef.current
    function onKey(e: KeyboardEvent) {
      // sayfadan açılan başka pencere (ör. şifre değiştir) Esc'i kendisi alır
      const t = e.target
      if (e.key !== 'Escape') return
      const pencere = t instanceof Element ? t.closest('[role="dialog"]') : null
      if (pencere && pencere !== sheetRef.current) return
      e.preventDefault()
      e.stopPropagation()
      setOpen(false)
      btn?.focus()
    }
    document.addEventListener('keydown', onKey, true)
    return () => document.removeEventListener('keydown', onKey, true)
  }, [open])

  if (!navBottom && !phone) return null
  return (
    <>
      <nav className="dui-thumbbar" aria-label={label} data-testid="dui-thumbbar">
        <ul>
          {items}
          {more && (
            <li className="dui-thumbbar__oge">
              <button
                ref={btnRef}
                type="button"
                className={more.active ? 'dui-thumbbar__more dui-thumbbar__more--on' : 'dui-thumbbar__more'}
                aria-expanded={open}
                aria-controls={`${id}-sheet`}
                aria-label={phone && more.kisa ? more.label : undefined}
                onClick={() => setOpen((o) => !o)}
              >
                <Icon name="ellipsis" size={20} />
                {/* Tur 63-D: açık sayfanın uzun adı ("Veri yol haritası") sekmeyi genişletip sayfayı 412'de yana kaydırıyordu */}
                <span className="dui-thumbbar__etiket" title={more.label}>
                  {phone && more.kisa ? more.kisa : more.label}
                </span>
              </button>
            </li>
          )}
        </ul>
      </nav>
      {more && open && (
        <>
          <div className="dui-sheet__scrim" aria-hidden="true" onClick={() => setOpen(false)} />
          <div
            ref={sheetRef}
            id={`${id}-sheet`}
            className="dui-sheet dui-sheet--more"
            role="dialog"
            aria-modal="true"
            aria-labelledby={`${id}-t`}
            tabIndex={-1}
            data-testid="dui-more-sheet"
          >
            <div className="dui-sheet__head">
              <span id={`${id}-t`} className="dui-sheet__title">
                {more.title ?? more.label}
              </span>
              <button type="button" className="dui-pop__close" aria-label="Kapat" onClick={() => setOpen(false)}>
                <Icon name="x" />
              </button>
            </div>
            <div className="dui-sheet__body">{more.content}</div>
          </div>
        </>
      )}
    </>
  )
}

/** "Daha fazla" sayfasında başlıklı bölüm (başlık + <li> öğeleri ya da serbest içerik). */
export function SheetGroup({ title, children, list = true }: { title: string; children: ReactNode; list?: boolean }) {
  return (
    <section className="dui-sheet__group" aria-label={title}>
      <h3 className="dui-sheet__group-title">{title}</h3>
      {list ? <ul className="dui-sheet__list">{children}</ul> : <div className="dui-sheet__row">{children}</div>}
    </section>
  )
}
