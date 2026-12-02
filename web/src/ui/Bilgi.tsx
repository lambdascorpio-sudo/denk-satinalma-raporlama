import { createContext, useCallback, useContext, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useEkrandaTut } from './ekrandaTut'
import { createPortal } from 'react-dom'
import { Icon } from './Icon'
import { MQ_PHONE, useMedia } from './useMedia'

/**
 * Bilgi seviyesi (i) (mesaj18 m18-yazi-butcesi · KİLİTLİ kural 2): dayanak, tanım, kapsam ve açıklama varsayılan
 * görünümde yazılmaz; bu düğmenin arkasındadır ve klavyeyle her zaman ulaşılır.
 * - Masaüstü: üzerine gelme ya da odak geçici açar; tıklama / Enter sabitler, ikinci kez kapatır; Esc kapatır
 *   (olay tüketilir, alttaki çekmece kapanmaz) ve odağı düğmeye geri verir.
 * - Telefon (≤767 px): dokunuş alttan açılan sayfa açar; örtüye dokunma ya da Esc kapatır.
 * Panel `document.body`'ye çizilir (taşan/kaydırılan kap içinde kırpılmaz); konum düğmeye göre hesaplanır.
 * Alan bağımsızdır: metin çağırandan gelir, bileşen iş alanı kelimesi bilmez.
 */
type Hal = 'kapali' | 'gecici' | 'sabit'

/** Tur 86: telefonda sayfanın bilgileri tek "Bu sayfa hakkında" alt sayfasında; (i) satırı/çekmecesi yerinde kalır. */
export interface BilgiToplayiciDeger {
  el: HTMLElement | null
  kaydol: () => () => void
}
export const BilgiToplayiciContext = createContext<BilgiToplayiciDeger | null>(null)
const YERINDE_KALIR = '.dui-table__row, tr, .dui-drawer, .dui-bilgi__panel, .dui-sayfa-bilgi'

/**
 * Tur 89: telefonda "Bu sayfa hakkında" girişi. Kabuk sağlar (yalnız telefonda). Telefonun görünür "⋯ Eylemler" alt
 * sayfası (`ActionBar`) girişi üstlenir ve kendi listesinde çizer; üstlenen yoksa kabuk girişi kendi "⋯"ına koyar —
 * giriş her telefon ekranında tek yerde, sayfa eylemi olsun olmasın.
 */
export interface SayfaBilgiGirisi {
  /** toplanan bilgi sayısı (0 ise giriş çizilmez) */
  n: number
  ac: () => void
  /** görünür eylem sayfası girişi üstlenince çağrılır; dönen işlev bırakır */
  sahiplen: () => () => void
}
export const SayfaBilgiGirisiContext = createContext<SayfaBilgiGirisi | null>(null)
export const SAYFA_BILGI_ADI = 'Bu sayfa hakkında'

/** Kabuğun bilgi alt sayfası: `n` toplanan bilgi sayısı (0 ise menü öğesi çizilmez), içerik sayfa açılmadan bağlanır. */
export function useBilgiToplayici(): { deger: BilgiToplayiciDeger; n: number; ac: () => void; sayfa: ReactNode; giris: SayfaBilgiGirisi; girisSahibi: number } {
  const [el, setEl] = useState<HTMLElement | null>(null)
  const [n, setN] = useState(0)
  const [acik, setAcik] = useState(false)
  const [girisSahibi, setGirisSahibi] = useState(0)
  const kaydol = useCallback(() => {
    setN((x) => x + 1)
    return () => setN((x) => x - 1)
  }, [])
  const deger = useMemo(() => ({ el, kaydol }), [el, kaydol])
  const ac = useCallback(() => setAcik(true), [])
  const sahiplen = useCallback(() => {
    setGirisSahibi((x) => x + 1)
    return () => setGirisSahibi((x) => x - 1)
  }, [])
  const giris = useMemo(() => ({ n, ac, sahiplen }), [n, ac, sahiplen])
  const sayfa = (
    <div className="dui-tel-sayfa-kok" hidden={!acik}>
      <div className="dui-tel-perde" aria-hidden="true" onClick={() => setAcik(false)} />
      <section className="dui-tel-sayfa" role="dialog" aria-label={SAYFA_BILGI_ADI} data-testid="sayfa-bilgi">
        <div className="dui-tel-sayfa__bas">
          <h2>{SAYFA_BILGI_ADI}</h2>
          <button type="button" className="dui-tel-sayfa__kapat" aria-label="Kapat" onClick={() => setAcik(false)}>
            <Icon name="x" size={22} />
          </button>
        </div>
        <div ref={setEl} className="dui-tel-sheet__body dui-sayfa-bilgi" />
      </section>
    </div>
  )
  return { deger, n, ac, sayfa, giris, girisSahibi }
}

export function Bilgi({
  label,
  title = 'Dayanak',
  children,
  align = 'start',
  testId,
  dugmeTestId,
  className,
  telefonYazi,
  etiket,
}: {
  /** telefonda (i) yerine düğmede yazan kısa kelime; toplanamayan (satır içi) bilgi yazısız simge kalmasın */
  telefonYazi?: string
  /**
   * Tur 88-C2 (ekran kuralı A5 "yazısız bilgi simgesi yok", isteğe bağlı): (i) yerine görünür etiket metninin kendisi
   * düğmedir (noktalı alt çizgi; üzerine gelince/odakta açılır, tıklama sabitler). Telefonda bilgi toplanırsa etiket düz
   * yazı olarak yerinde kalır. Verilmezse davranış değişmez.
   */
  etiket?: ReactNode
  /** düğmenin erişilebilir adı (ör. "Harcama: dayanak") */
  label: string
  /** panel başlığı */
  title?: ReactNode
  children: ReactNode
  /** panelin düğmeye göre yaslandığı kenar */
  align?: 'start' | 'end'
  /** panel test kimliği */
  testId?: string
  /** (i) düğmesinin test kimliği */
  dugmeTestId?: string
  className?: string
}) {
  const phone = useMedia(MQ_PHONE)
  const [hal, setHal] = useState<Hal>('kapali')
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null)
  const id = useId()
  const btnRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)
  const panelTut = useEkrandaTut<HTMLDivElement>(() => btnRef.current, panelRef)
  const timer = useRef<number | null>(null)
  // Esc/Kapat odağı düğmeye geri verir — bu programatik odak paneli yeniden açmamalı
  const odakSustur = useRef(false)
  const open = hal !== 'kapali'
  const toplayici = useContext(BilgiToplayiciContext)
  const kokRef = useRef<HTMLSpanElement>(null)
  const [yerinde, setYerinde] = useState(false)
  useLayoutEffect(() => {
    if (phone && toplayici) setYerinde(!!kokRef.current?.parentElement?.closest(YERINDE_KALIR))
  }, [phone, toplayici])
  const toplanir = phone && !!toplayici?.el && !yerinde
  const kaydol = toplayici?.kaydol
  useLayoutEffect(() => (toplanir && kaydol ? kaydol() : undefined), [toplanir, kaydol])

  const iptal = () => {
    if (timer.current !== null) {
      window.clearTimeout(timer.current)
      timer.current = null
    }
  }
  const kapat = useCallback((odakGeri: boolean) => {
    setHal('kapali')
    if (odakGeri && btnRef.current && document.activeElement !== btnRef.current) {
      odakSustur.current = true
      btnRef.current.focus({ preventScroll: true })
      odakSustur.current = false
    }
  }, [])

  // panel konumu: düğmenin altı, görünür alana kıstırılır (telefonda CSS alt sayfa)
  const yerlestir = useCallback(() => {
    const b = btnRef.current
    if (!b || phone) return
    const r = b.getBoundingClientRect()
    const W = Math.min(360, window.innerWidth - 32)
    const left = align === 'end' ? r.right - W : r.left
    setPos({ top: r.bottom + 6, left: Math.max(16, Math.min(left, window.innerWidth - W - 16)) })
  }, [align, phone])

  useLayoutEffect(() => {
    if (open) yerlestir()
  }, [open, yerlestir])

  useEffect(() => {
    if (!open) return
    function onKey(e: KeyboardEvent) {
      if (e.key !== 'Escape') return
      e.preventDefault()
      e.stopPropagation()
      kapat(true)
    }
    function onDown(e: MouseEvent) {
      const t = e.target as Node
      if (btnRef.current?.contains(t) || panelRef.current?.contains(t)) return
      setHal('kapali')
    }
    document.addEventListener('keydown', onKey, true)
    document.addEventListener('mousedown', onDown)
    window.addEventListener('scroll', yerlestir, true)
    window.addEventListener('resize', yerlestir)
    return () => {
      document.removeEventListener('keydown', onKey, true)
      document.removeEventListener('mousedown', onDown)
      window.removeEventListener('scroll', yerlestir, true)
      window.removeEventListener('resize', yerlestir)
    }
  }, [open, kapat, yerlestir])

  useEffect(() => iptal, [])

  const geciciAc = () => {
    iptal()
    if (!phone) setHal((h) => (h === 'kapali' ? 'gecici' : h))
  }
  const geciciKapat = () => {
    iptal()
    timer.current = window.setTimeout(() => setHal((h) => (h === 'gecici' ? 'kapali' : h)), 120)
  }

  const panelId = `${id}-bilgi`
  const panel = open ? (
    <>
      {phone && <div className="dui-bilgi__scrim" aria-hidden="true" onMouseDown={() => setHal('kapali')} />}
      <div
        ref={panelTut}
        id={panelId}
        role="dialog"
        tabIndex={-1}
        aria-labelledby={`${id}-baslik`}
        className={`dui-bilgi__panel${phone ? ' dui-bilgi__panel--sayfa' : ''}`}
        style={!phone && pos ? { top: pos.top, left: pos.left } : undefined}
        data-testid={testId}
        // panel body'ye çizilir ama React olayları ataya (tablo satırı, ızgara kısayolları) kabarır: tüketilir
        onClick={(e) => e.stopPropagation()}
        onMouseDown={(e) => e.stopPropagation()}
        onPointerDown={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key !== 'Escape') e.stopPropagation()
        }}
        onMouseEnter={iptal}
        onMouseLeave={() => {
          if (hal === 'gecici') geciciKapat()
        }}
        onBlur={(e) => {
          const t = e.relatedTarget as Node | null
          if (t && (btnRef.current?.contains(t) || panelRef.current?.contains(t))) return
          setHal('kapali')
        }}
      >
        <div className="dui-bilgi__head">
          <span id={`${id}-baslik`} className="dui-bilgi__title">
            {title}
          </span>
          {(phone || hal === 'sabit') && (
            <button type="button" className="dui-bilgi__close" aria-label="Kapat" onClick={() => kapat(true)}>
              <Icon name="x" size={14} />
            </button>
          )}
        </div>
        <div className="dui-bilgi__body">{children}</div>
        {!phone && <span className="dui-bilgi__hint">Esc kapatır</span>}
      </div>
    </>
  ) : null

  if (toplanir && etiket !== undefined)
    return (
      <span ref={kokRef} className="dui-bilgi dui-bilgi--etiket">
        {etiket}
        {createPortal(
          <section className="dui-bilgi-oge" data-testid={testId}>
            <h3>{label}</h3>
            {typeof title === 'string' && title !== 'Dayanak' && title !== label && <p className="dui-bilgi-oge__ad">{title}</p>}
            <div className="dui-bilgi__body">{children}</div>
          </section>,
          toplayici!.el!,
        )}
      </span>
    )
  if (toplanir)
    return (
      <span ref={kokRef} className="dui-bilgi dui-bilgi--toplandi" hidden>
        {createPortal(
          <section className="dui-bilgi-oge" data-testid={testId}>
            <h3>{label}</h3>
            {typeof title === 'string' && title !== 'Dayanak' && title !== label && <p className="dui-bilgi-oge__ad">{title}</p>}
            <div className="dui-bilgi__body">{children}</div>
          </section>,
          toplayici!.el!,
        )}
      </span>
    )

  return (
    <span ref={kokRef} className={`dui-bilgi${etiket !== undefined ? ' dui-bilgi--etiket' : ''}${className ? ` ${className}` : ''}`}>
      <button
        ref={btnRef}
        type="button"
        className={etiket !== undefined ? 'dui-bilgi__etiket' : phone && telefonYazi ? 'dui-bilgi__btn dui-bilgi__btn--yazili' : 'dui-bilgi__btn'}
        aria-label={label}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        aria-describedby={open ? panelId : undefined}
        data-hal={hal}
        data-testid={dugmeTestId}
        onMouseEnter={geciciAc}
        onMouseLeave={() => {
          if (hal === 'gecici') geciciKapat()
        }}
        onFocus={() => {
          if (!odakSustur.current) geciciAc()
        }}
        onBlur={(e) => {
          const t = e.relatedTarget as Node | null
          if (t && panelRef.current?.contains(t)) return
          if (hal !== 'kapali') setHal('kapali')
        }}
        onClick={(e) => {
          e.stopPropagation()
          iptal()
          setHal((h) => (h === 'sabit' ? 'kapali' : 'sabit'))
        }}
        onKeyDown={(e) => {
          // satır/ızgara kısayolları (Enter = satırı aç) düğmeye gelen tuşu almaz
          if (e.key === 'Enter' || e.key === ' ') e.stopPropagation()
        }}
      >
        {etiket !== undefined ? etiket : phone && telefonYazi ? telefonYazi : <Icon name="info" size={15} />}
      </button>
      {panel && typeof document !== 'undefined' ? createPortal(panel, document.body) : null}
    </span>
  )
}

/**
 * Gövde notu (mesaj18): grafik/tablo altındaki dayanak cümlesi yerine tek satırlık kısa etiket + (i). Cümle (i) içindedir,
 * aynen. Görünen yalnız `label` (ör. "Sınıf kaynağı") — açıklama paragrafı değil.
 */
export function BilgiNotu({ label, children, testId }: { label: string; children: ReactNode; testId?: string }) {
  return (
    <div className="dui-bilgi-notu">
      <Bilgi label={`${label}: açıklama`} title={label} testId={testId}>
        {children}
      </Bilgi>
      <span className="dui-bilgi-notu__label">{label}</span>
    </div>
  )
}

/**
 * Mesaj 40 (kural E: 4 ipucu varyantı → InfoHint) — `Bilgi` (i) düğmesinin yapılı içeriği: Ne · Nasıl · Kaynak.
 * Üçü de isteğe bağlı; verilen sırayla yazılır. Ek serbest içerik `children` ile en alta.
 */
export function InfoHint({
  label,
  title,
  ne,
  nasil,
  kaynak,
  children,
  align,
  testId,
}: {
  label: string
  title?: ReactNode
  /** ne gösteriyor */
  ne?: ReactNode
  /** nasıl hesaplandı */
  nasil?: ReactNode
  /** kaynak: kaç kayıt, hangi süzgeç, hangi dönem */
  kaynak?: ReactNode
  children?: ReactNode
  align?: 'start' | 'end'
  testId?: string
}) {
  return (
    <Bilgi label={label} title={title ?? 'Bilgi'} align={align} testId={testId}>
      <dl className="dui-infohint">
        {ne && (
          <>
            <dt>Ne</dt>
            <dd>{ne}</dd>
          </>
        )}
        {nasil && (
          <>
            <dt>Nasıl</dt>
            <dd>{nasil}</dd>
          </>
        )}
        {kaynak && (
          <>
            <dt>Kaynak</dt>
            <dd>{kaynak}</dd>
          </>
        )}
      </dl>
      {children}
    </Bilgi>
  )
}

/**
 * Tek satır açıklama (Tur 63-D, ekran kuralı "açıklama kısa + (i)"): metin TEK satırdır; sığmazsa üç nokta ile kesilir ve
 * yanında (i) belirir — tam metin (i) içindedir, aynen. Sığıyorsa (i) çizilmez. Ölçüm ResizeObserver ile: genişlik
 * değişince yeniden karar verilir. `as` dış öğeyi seçer (sayfa amacı `p`, bölüm alt bilgisi `span`).
 */
export function TekSatirMetin({
  children,
  as: Kok = 'span',
  className,
  baslik = 'Açıklama',
  testId,
}: {
  children: ReactNode
  as?: 'span' | 'p' | 'div'
  className?: string
  /** (i) panel başlığı ve düğme adı */
  baslik?: string
  testId?: string
}) {
  const ref = useRef<HTMLSpanElement>(null)
  const [kesik, setKesik] = useState(false)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const olc = () => setKesik(el.scrollWidth > el.clientWidth + 1)
    olc()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(olc)
    ro.observe(el)
    return () => ro.disconnect()
  }, [children])
  return (
    <Kok className={['dui-tek-satir', className].filter(Boolean).join(' ')} data-testid={testId}>
      <span ref={ref} className="dui-tek-satir__metin">
        {children}
      </span>
      {kesik && (
        <Bilgi label={`${baslik}: tamamı`} title={baslik}>
          {children}
        </Bilgi>
      )}
    </Kok>
  )
}
