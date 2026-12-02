import { Bilgi } from './Bilgi'
import { createContext, useContext, useEffect, useId, useLayoutEffect, useRef, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type Ref, type RefObject } from 'react'
import { Icon, type IconName } from './Icon'
import type { InsightTone } from './InsightBlock'
import { MQ_PHONE, useMedia } from './useMedia'

/** Klavye tuşu görünümü (Ctrl, K, Esc, ↵). */
export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="dui-kbd">{children}</kbd>
}

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  icon?: IconName
  variant?: 'default' | 'primary' | 'ghost'
  /** yalnız ikonlu düğmede zorunlu erişilebilir ad */
  label?: string
}

/**
 * Düğme görünümünün TEK sınıf kaynağı (Button bunu kullanır). Düğme gibi görünmesi gereken ama `<button>` olmayan öğe —
 * yönlendirici bağlantısı (ui yönlendirici bilmez), açılır kutu tetikleyicisi, `<summary>` — sınıfı buradan alır;
 * ekran `dui-btn` sınıfını elle yazmaz (M40 K4). Örnek: `<Link className={dugmeSinifi('ghost')} to="…">`.
 */
export function dugmeSinifi(variant: 'default' | 'primary' | 'ghost' = 'default'): string {
  return `dui-btn dui-btn--${variant}`
}

export function Button({ icon, variant = 'default', label, children, className, type = 'button', neden, ...rest }: BtnProps & { /** Tur 86: kapalıyken telefonda düğmenin yanında görünen neden */ neden?: string }) {
  const iconOnly = !children
  const dugme = (
    <button
      type={type}
      className={[dugmeSinifi(variant), iconOnly ? 'dui-btn--icon' : '', className ?? ''].join(' ').trim()}
      aria-label={label}
      title={iconOnly ? label : undefined}
      {...rest}
    >
      {icon && <Icon name={icon} />}
      {children}
    </button>
  )
  if (!rest.disabled || !neden) return dugme
  return (
    <>
      {dugme}
      <span className="dui-btn-neden">{neden}</span>
    </>
  )
}

/** Hap biçimli filtre/etiket kabı. `onClick` verilirse aç/kapa düğmesidir (`aria-pressed` = `active`). */
export function Chip({
  icon,
  label,
  active,
  title,
  onClick,
  className,
  testId,
  children,
}: {
  icon?: IconName
  label?: string
  active?: boolean
  /** araç ipucu — çip yalnız ikona daraldığında (ör. sıkışık üst çubuk) adı burada kalır */
  title?: string
  /** verilirse çip düğme olur (süzgeç/konu aç-kapa) */
  onClick?: () => void
  /** ek durum sınıfı (ör. sayısı sıfır olan çipin soluk görünümü) */
  className?: string
  testId?: string
  children?: ReactNode
}) {
  const sinif = ['dui-chip', active ? 'dui-chip--active' : '', className ?? ''].filter(Boolean).join(' ')
  const ic = (
    <>
      {icon && <Icon name={icon} className="dui-muted-icon" />}
      {label && <span className="dui-chip__label">{label}</span>}
      {children}
    </>
  )
  return onClick ? (
    <button type="button" className={sinif} title={title} aria-pressed={!!active} onClick={onClick} data-testid={testId}>
      {ic}
    </button>
  ) : (
    <span className={sinif} title={title} data-testid={testId}>
      {ic}
    </span>
  )
}

export interface SegmentOption<V extends string> {
  value: V
  label: string
  disabled?: boolean
  /** devre dışıysa nedeni (araç ipucu + ekran okuyucu) */
  reason?: string
}

/** Telefonda bölümlü seçimin tek satıra sığdığı tahmini genişlik (px): 13 px küçük yazı ≈ 7 px/harf + 20 px iç kenar. */
const SEG_TELEFON_TAVAN = 280

/**
 * Bölümlü seçim (radyo grubu).
 * Tur 83 (telefon ölçümü, Keşfet: 6 seçenekli ölçü seçici iki satıra sarıyordu): telefonda seçenekler tek satıra sığmıyorsa
 * aynı seçim tasarım sisteminin seçim çipiyle (etiket + açılır liste, `dui-chip` + `select`) çizilir.
 */
/** Tur 86: telefon liste ekranının Filtre alt sayfasına giren hızlı süzgeç (durum sahibi sayfa; ilk seçenek = varsayılan) */
export interface TelefonSegment {
  id: string
  label: string
  options: { value: string; label: string; disabled?: boolean; reason?: string }[]
  value: string
  onChange: (v: string) => void
}

/**
 * Tur 86: telefon liste ekranının yuvaları (`PageFrame`, yalnız telefon + `dui-listpage`). Yoksa (tablet, masaüstü, çekmece)
 * bileşenler eskisi gibi yerinde çizilir.
 */
export interface TelefonListeDegeri {
  aracEl: HTMLElement | null
  aramaEl: HTMLElement | null
  etiketEl: HTMLElement | null
  altEl: HTMLElement | null
  setAltEl: (el: HTMLElement | null) => void
  setAracEl: (el: HTMLElement | null) => void
  setAramaEl: (el: HTMLElement | null) => void
  setEtiketEl: (el: HTMLElement | null) => void
  segmentler: TelefonSegment[]
  segmentKaydet: (s: TelefonSegment) => void
  segmentSil: (id: string) => void
  filtreAcik: boolean
  setFiltreAcik: (acik: boolean) => void
  tabloSahip: string | null
  aramaSahip: string | null
  sahiplen: (tur: 'tablo' | 'arama', id: string) => void
  birak: (tur: 'tablo' | 'arama', id: string) => void
  setTabloFiltre: (n: number) => void
  tumunuSec: (() => void) | null
  setTumunuSec: (f: (() => void) | null) => void
}

export const TelefonListeContext = createContext<TelefonListeDegeri | null>(null)

export function Segmented<V extends string>({
  label,
  options,
  value,
  onChange,
  busy = false,
  gorunumSecici = false,
}: {
  label: string
  options: SegmentOption<V>[]
  value: V
  onChange: (v: V) => void
  /** geçici meşguliyet (ör. seçim işleniyor): tıklama alınmaz, seçenek devre dışı GÖRÜNMEZ (üstü çizili değil) */
  busy?: boolean
  /** Tur 86: "hangi satırlar" değil "nasıl gösterilir" (Düz liste / gruba göre): telefonda Filtre'ye girmez, sayılmaz, × ile kaldırılmaz */
  gorunumSecici?: boolean
}) {
  const telefon = useMedia(MQ_PHONE)
  const id = useId()
  // Tur 86: telefon liste ekranında segment sayfadan kalkar, aynı durumla Filtre alt sayfasına girer
  const liste = useContext(TelefonListeContext)
  const kaydet = gorunumSecici ? undefined : liste?.segmentKaydet
  const sil = gorunumSecici ? undefined : liste?.segmentSil
  const degisRef = useRef(onChange)
  useLayoutEffect(() => {
    degisRef.current = onChange
  })
  const secenekIzi = JSON.stringify(options)
  useLayoutEffect(() => {
    kaydet?.({ id, label, options, value, onChange: (v) => degisRef.current(v as V) })
    // options her çizimde yeni dizi: izi secenekIzi
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kaydet, id, label, value, secenekIzi])
  useEffect(() => (sil ? () => sil(id) : undefined), [sil, id])
  if (liste && !gorunumSecici) return null
  const genislik = options.reduce((t, o) => t + Math.ceil(o.label.length * 7) + 20, 4)
  if (telefon && genislik > SEG_TELEFON_TAVAN) {
    const secili = options.find((o) => o.value === value)
    return (
      <span className="dui-chip dui-seg-secim" title={secili?.disabled ? secili.reason : undefined}>
        <label htmlFor={id} className="dui-chip__label">
          {label}
        </label>
        <select id={id} value={value} aria-busy={busy || undefined} onChange={(e) => !busy && onChange(e.target.value as V)}>
          {options.map((o) => (
            <option key={o.value} value={o.value} disabled={o.disabled}>
              {o.label}
            </option>
          ))}
        </select>
        <Icon name="chevron-down" className="dui-chip__caret" />
      </span>
    )
  }
  return (
    <span className="dui-seg" role="radiogroup" aria-label={label} aria-busy={busy || undefined}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={o.value === value}
          disabled={o.disabled}
          title={o.disabled ? o.reason : undefined}
          aria-description={o.disabled ? o.reason : undefined}
          aria-disabled={busy || undefined}
          className={o.value === value ? 'dui-seg__opt dui-seg__opt--on' : 'dui-seg__opt'}
          onClick={() => !busy && onChange(o.value)}
        >
          {o.label}
        </button>
      ))}
    </span>
  )
}

/** Kısa etiket sınırı (mesaj18 kural 1): bu uzunluğu aşan alt başlık açıklamadır → başlıktaki (i) içine gider. */
const KISA_ETIKET = 24

/**
 * Kart + başlık satırı (başlık · kısa etiket · (i) · sağ yuva). Yazı bütçesi (mesaj18): alt başlık kısa bir etiketse
 * (birim gibi, ≤24 karakter) görünür kalır; daha uzunsa ya da metin değilse — ve `info` — başlıktaki (i) içindedir.
 */
export function Card({
  title,
  sub,
  info,
  right,
  children,
  className,
  labelledBy,
  gap,
  tone,
}: {
  title?: ReactNode
  sub?: ReactNode
  /** kartın tanımı/dayanağı — görünmez, başlıktaki (i) içinde */
  info?: ReactNode
  right?: ReactNode
  children: ReactNode
  className?: string
  labelledBy?: string
  gap?: 'tight' | 'normal'
  /** kenar tonu: `uyari` bekleyen karar · `tehlike` reddedildi / hata (sol şerit) */
  tone?: 'uyari' | 'tehlike'
}) {
  const kisa = typeof sub === 'string' && sub.length <= KISA_ETIKET
  const bilgi = [kisa ? null : sub, info].filter((x) => x !== undefined && x !== null && x !== false && x !== '')
  return (
    <section
      className={['dui-card', gap === 'tight' ? 'dui-card--tight' : '', className ?? ''].join(' ').trim()}
      aria-labelledby={labelledBy}
      data-tone={tone}
    >
      {(title || right) && (
        <header className="dui-card__head">
          {title && (
            <h2 className="dui-card__title" id={labelledBy}>
              {title}
            </h2>
          )}
          {kisa && <span className="dui-card__etiket">{sub}</span>}
          {bilgi.length > 0 && (
            <Bilgi label={`${typeof title === 'string' ? title : 'Kart'}: açıklama`} title={typeof title === 'string' ? title : 'Açıklama'}>
              {bilgi.map((b, i) => (
                <div key={i}>{b}</div>
              ))}
            </Bilgi>
          )}
          {right && <span className="dui-card__right">{right}</span>}
        </header>
      )}
      {children}
    </section>
  )
}

/**
 * Pano ızgarası satırı (Mesaj 10 N5): 12 sütun, 12 px aralık, kutular eş yükseklik. Genişlik kutu sayısından gelir
 * (1 → 12, 2 → 6+6, 3 → 4+4+4, 4 → 3+3+3+3); `duzen="8-4"` iki kutuda 8+4; `"4-4-4"`/`"6-6"` çok kutulu
 * listede satır başına 3/2 kutu, son satırın artanı genişler. Sayfa kökü `.dui-pano` taşır.
 * Kural ve değerler yalnız ui.css + tokens.css'te; sayfa kendi aralığını yazmaz.
 */
export function PanoSatir({ children, duzen, label, testId }: { children: ReactNode; duzen?: '8-4' | '4-4-4' | '6-6'; label?: string; testId?: string }) {
  const ref = useRef<HTMLDivElement>(null)
  const yigin = useDengesizSatir(ref)
  const sinif = ['dui-pano__satir', duzen ? `dui-pano__satir--${duzen}` : '', yigin ? 'dui-yigin' : ''].filter(Boolean).join(' ')
  return (
    <div ref={ref} className={sinif} role={label ? 'region' : undefined} aria-label={label} data-testid={testId} data-yigin={yigin || undefined}>
      {children}
    </div>
  )
}

/**
 * Yan yana kutu DENGESİ (Tur 63-D, kullanıcı ekran kuralı: asimetrik alan yok, şişirerek doldurma yok). Kabın yan yana
 * duran çocuklarının DOĞAL boyları (kap geçici `align-items: start`, `yiginSinifi` kaldırılmış hâlde) ölçülür; aynı
 * satırdaki en uzunla en kısa arasındaki fark `DENGE_ESIK.px`'ten VE en uzunun `DENGE_ESIK.oran`ından büyükse `true`
 * döner — çağıran düzeni değiştirir (ör. `dui-yigin`: tek sütun). Kısa kutu uzatılmaz; ölçüm her zaman yan yana hâlde
 * yapıldığından karar titreşmez (yığılınca da aynı sonucu verir). Kap ve çocuklar ResizeObserver ile izlenir, çocuk
 * eklenip çıkınca (yükleme → içerik) yeniden ölçülür. Eşik detektörün (e2e/yerlesim-olcum.ts, 120 px · %25) altında
 * tutulur: kapı kırmızısına yaklaşmadan düzen değişir.
 */
export const DENGE_ESIK = { px: 100, oran: 0.2 }
export function useDengesizSatir(ref: RefObject<HTMLElement | null>, yiginSinifi = 'dui-yigin'): boolean {
  const [dengesiz, setDengesiz] = useState(false)
  // Tur 63-G2: kap SONRADAN da bağlanabilir (yükleme iskeleti → veri; bölme kabı ilk çizimde yoktu, kanca hiç
  // ölçmüyordu: 286 px ↔ 556 px yan yana kaldı). Her çizimden sonra ref'teki öğe karşılaştırılır (ucuz),
  // değişince gözlem o öğeye yeniden kurulur.
  const sonKap = useRef<HTMLElement | null>(null)
  const [kapSurum, setKapSurum] = useState(0)
  useLayoutEffect(() => {
    const yokla = () => {
      if (ref.current === sonKap.current) return
      sonKap.current = ref.current
      setKapSurum((n) => n + 1)
    }
    yokla()
  })
  useLayoutEffect(() => {
    const kap = ref.current
    if (!kap || typeof ResizeObserver === 'undefined') return
    const olc = () => {
      const vardi = kap.classList.contains(yiginSinifi)
      const eskiHiza = kap.style.alignItems
      if (vardi) kap.classList.remove(yiginSinifi)
      kap.style.alignItems = 'start'
      const kutular = [...kap.children].map((c) => c.getBoundingClientRect()).filter((r) => r.width > 0 && r.height > 0)
      kap.style.alignItems = eskiHiza
      if (vardi) kap.classList.add(yiginSinifi)
      // üst kenarı ±4 px aynı olanlar aynı satır
      const satirlar: DOMRect[][] = []
      for (const r of [...kutular].sort((a, b) => a.top - b.top)) {
        const son = satirlar[satirlar.length - 1]
        const ilk = son?.[0]
        if (son && ilk && Math.abs(ilk.top - r.top) <= 4) son.push(r)
        else satirlar.push([r])
      }
      const sonuc = satirlar.some((s) => {
        if (s.length < 2) return false
        const boylar = s.map((r) => r.height)
        const enUzun = Math.max(...boylar)
        const fark = enUzun - Math.min(...boylar)
        return fark > DENGE_ESIK.px && fark > DENGE_ESIK.oran * enUzun
      })
      setDengesiz(sonuc)
    }
    const ro = new ResizeObserver(() => olc())
    // Tur 63-G: kutunun İÇİ de izlenir — gerdirilmiş (stretch) kutunun boyu içeriği değişince değişmeyebilir (iskelet →
    // veri aynı satır boyunda kaldı: Fiyat @1920 sol kart 355 px içerik / 552 px kutu, karar bayat kalıyordu). Kutunun
    // doğrudan çocukları gözlenir; alt ağaçta eklenen/çıkan öğe (yükleme → içerik) bir sonraki karede yeniden ölçtürür.
    const izle = () => {
      ro.disconnect()
      ro.observe(kap)
      for (const c of kap.children) {
        ro.observe(c)
        for (const ic of c.children) ro.observe(ic)
      }
    }
    let kare = 0
    const mo = new MutationObserver(() => {
      if (kare) return
      kare = requestAnimationFrame(() => {
        kare = 0
        izle()
        olc()
      })
    })
    izle()
    mo.observe(kap, { childList: true, subtree: true })
    olc()
    return () => {
      if (kare) cancelAnimationFrame(kare)
      ro.disconnect()
      mo.disconnect()
    }
  }, [ref, yiginSinifi, kapSurum])
  return dengesiz
}

/** Sayı gösterimi (JetBrains Mono, tabular). */
export function Num({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={className ? `dui-num ${className}` : 'dui-num'}>{children}</span>
}

/** Metin girişi (tasarım Form set · Input). `icon` verilirse solda; telefonda 44 px. */
export function Input({
  icon,
  label,
  className,
  inputRef,
  ...rest
}: InputHTMLAttributes<HTMLInputElement> & { icon?: IconName; label: string; inputRef?: Ref<HTMLInputElement> }) {
  return (
    <label className={['dui-input', className ?? ''].join(' ').trim()}>
      {icon && <Icon name={icon} className="dui-muted-icon" />}
      <span className="dui-sr">{label}</span>
      <input ref={inputRef} {...rest} />
    </label>
  )
}

/** Tek değerli ölçü kutusu (çekmece özeti): etiket · değer · alt not. Değer yoksa "veri yok". */
/**
 * Metrik. `tone` isteğe bağlıdır ve InsightBlock'un 5 tonundan biridir (yeni renk yok). Gökkuşağı olmasın diye YALNIZ
 * 'kotu' ve 'dikkat' görsel vurgu üretir (değer rengi + sol çizgi); 'iyi' · 'notr' · 'bilgi' sade kalır.
 * Değer yoksa ton yok sayılır: "veri yok" her zaman gri.
 */
export function Metric({ label, value, sub, tone }: { label: ReactNode; value: ReactNode | null; sub?: ReactNode; tone?: InsightTone }) {
  const vurgu = value !== null && value !== undefined && (tone === 'kotu' || tone === 'dikkat') ? tone : null
  return (
    <div className={vurgu ? `dui-metric dui-metric--${vurgu}` : 'dui-metric'} data-tone={vurgu ?? undefined}>
      <span className="dui-metric__label">{label}</span>
      <span className="dui-metric__value">
        {vurgu && <Icon name={vurgu === 'kotu' ? 'octagon-alert' : 'triangle-alert'} size={13} strokeWidth={2.2} className="dui-metric__isaret" label={vurgu === 'kotu' ? 'kötü' : 'dikkat'} />}
        {value ?? <span className="dui-nodata">veri yok</span>}
      </span>
      {sub && <span className="dui-metric__sub">{sub}</span>}
    </div>
  )
}

/**
 * Varlık bağlantısı (Mesaj 25, tek kaynak): bir kaydın adı — tabloda, çipte, grafik etiketinde, cümlede aynı görünüm.
 * Alt çizgi t3 %60 · üzerine gelince koyu alt çizgi + zemin · Tab odağında vurgu halkası · dokunmada ≥44 px (ui.css).
 * Tıklama = zincirde çekmece (çağıran `onOpen`'da açar); olay satıra/karta KABARMAZ (satırın kendi tıklaması çalışmaz).
 * `block`: satır boyu dokunma hedefi (liste satırı).
 */
export function EntityLink({ children, onOpen, title, block, className }: { children: ReactNode; onOpen: () => void; title?: string; block?: boolean; className?: string }) {
  return (
    <button
      type="button"
      className={['dui-link dui-entity', block ? 'dui-entity--blok' : '', className ?? ''].join(' ').trim()}
      title={title}
      // Satır/kart içinde: bağlantı KENDİ kaydını açar, satırın tıklaması/klavye kısayolu tetiklenmez (fare + Enter/Space)
      onClick={(e) => {
        e.stopPropagation()
        onOpen()
      }}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') e.stopPropagation()
      }}
    >
      {children}
    </button>
  )
}

/** Metin görünümlü bağlantı düğmesi — Varlık bağlantısının eski adı (aynı parça; yeni kodda `EntityLink`). */
export function LinkButton({ children, onClick, title }: { children: ReactNode; onClick: () => void; title?: string }) {
  return (
    <EntityLink onOpen={onClick} title={title}>
      {children}
    </EntityLink>
  )
}
