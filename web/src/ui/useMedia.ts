import { useEffect, useLayoutEffect, useState, useSyncExternalStore, type RefObject } from 'react'
import { flushSync } from 'react-dom'

/**
 * Baskı kipi: tarayıcı sayfayı yazıcıya dizmeden ÖNCE (`beforeprint`) eşzamanlı çizim yapılır — tablo ekran ölçüsünden
 * (genişliğe sığmayan sütunu gizleme, piksel sütun genişliği) kurtulur, çıktı ekran boyutuna bağlı olmaz.
 */
export function useBaskiKipi(): boolean {
  const ortam = useMedia('print')
  const [olay, setOlay] = useState(false)
  useEffect(() => {
    const ac = () => flushSync(() => setOlay(true))
    const kapa = () => setOlay(false)
    window.addEventListener('beforeprint', ac)
    window.addEventListener('afterprint', kapa)
    return () => {
      window.removeEventListener('beforeprint', ac)
      window.removeEventListener('afterprint', kapa)
    }
  }, [])
  return ortam || olay
}

/** Sayfa kenar kutusu kuralı: üst bilgi solda, alt bilgi + sayfa numarası sağda, sayfanın en altında. */
export function baskiBilgisiCss(ust: string, alt: string): string {
  const metin = (m: string) => `"${m.replace(/\s+/g, ' ').trim().replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"`
  // Tur 88-P: kenar kutusu sayfanın yazısını devralmaz (Chromium serif çiziyordu) — IBM Plex Sans açıkça; gri ≥4,5:1
  const kutu = "font-family: 'IBM Plex Sans', system-ui, sans-serif; font-size: 7.5pt; color: #474d58;"
  const sayfa = '"Sayfa " counter(page) " / " counter(pages)'
  const sag = [alt.trim() ? metin(alt) : '', sayfa].filter(Boolean).join(' " · " ')
  const sol = ust.trim() ? `@bottom-left { content: ${metin(ust)}; ${kutu} }` : ''
  return `@page { ${sol} ${sag ? `@bottom-right { content: ${sag}; ${kutu} }` : ''} }`
}

let baskiBilgisiBagli = false
/**
 * `.dui-print-ust` / `.dui-print-alt` metni her baskıda sayfa kenar kutusuna yazılır. `position: fixed` + eksi konum
 * Chromium'da sayfa kenarına değil içeriğin ortasına düşüyordu. Kural CSSOM ile kurulur: CSP satır içi stile izin vermez.
 */
export function baskiBilgisiniBagla(): void {
  if (baskiBilgisiBagli || typeof window === 'undefined' || typeof CSSStyleSheet === 'undefined' || !('replaceSync' in CSSStyleSheet.prototype)) return
  baskiBilgisiBagli = true
  const kural = new CSSStyleSheet()
  window.addEventListener('beforeprint', () => {
    const oku = (secici: string) =>
      [...document.querySelectorAll(secici)]
        .map((e) => e.textContent?.trim() ?? '')
        .filter(Boolean)
        .join(' · ')
    kural.replaceSync(baskiBilgisiCss(oku('.dui-print-ust'), oku('.dui-print-alt')))
    if (!document.adoptedStyleSheets.includes(kural)) document.adoptedStyleSheets = [...document.adoptedStyleSheets, kural]
  })
}

/** Denk UI kırılımları (tokens.css ile aynı): telefon ≤767 · tablet 768–1279 · masaüstü ≥1280. */
export const MQ_PHONE = '(max-width: 767px)'
export const MQ_TABLET_DOWN = '(max-width: 1279px)'
/** Gezinme alt çubukta (telefon + tablet dikey): üst çubukta gezinme ve kullanıcı alanı yok (Tur 6 K4). */
export const MQ_NAV_BOTTOM = '(max-width: 1023px)'

export function useMedia(query: string): boolean {
  return useSyncExternalStore(
    (cb) => {
      if (typeof matchMedia !== 'function') return () => {}
      const m = matchMedia(query)
      m.addEventListener('change', cb)
      return () => m.removeEventListener('change', cb)
    },
    () => (typeof matchMedia === 'function' ? matchMedia(query).matches : false),
    () => false,
  )
}

/**
 * Bir öğenin içerik genişliği (px; ResizeObserver ile canlı). `override` verilirse ölçülmez (vitrin/test).
 * Ölçü yoksa (ilk çizim, ResizeObserver olmayan ortam) null — çağıran ölçüsüz karar VERMEZ (varsayılan düzende kalır).
 */
export function useElementWidth(ref: RefObject<HTMLElement | null>, override?: number, deps: readonly unknown[] = []): number | null {
  const [w, setW] = useState<number | null>(null)
  // Tur 54 Madde 8: ilk ölçüm BOYAMADAN ÖNCE (layout effect) — useEffect'te ilk kare ölçüsüz (tam genişlik fr izleri)
  // boyanıyor, ölçüm gelince tablo daralıyordu ("açılıp sonra daralıyor")
  useLayoutEffect(() => {
    const el = ref.current
    if (override !== undefined || !el || typeof ResizeObserver !== 'function') return
    const olc = () => {
      const g = el.getBoundingClientRect().width
      setW(g > 0 ? Math.round(g) : null)
    }
    olc()
    const ro = new ResizeObserver(olc)
    ro.observe(el)
    return () => ro.disconnect()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [override, ...deps])
  return override ?? w
}

/**
 * Tur 49-T (ekran kuralı: sayfa içinde ayrı kayan kutu YOK): sayfa tablosu kendi içinde dikey KAYMAZ, dikey kaydırmayı
 * sayfa yapar. En yakın GERÇEKTEN dikey kayan ata (kaydırma kipi + taşan içerik; yoksa null = pencere) — çekmece gövdesi
 * ya da pencere. Kaydırma kipindeki ama taşmayan ata (ör. `overflow-x` yüzünden `overflow-y: auto` hesaplanan) sayılmaz.
 */
export function kaydiranAta(el: HTMLElement): HTMLElement | null {
  for (let p = el.parentElement; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
    const oy = getComputedStyle(p).overflowY
    if ((oy === 'auto' || oy === 'scroll' || oy === 'overlay') && p.scrollHeight > p.clientHeight + 1) return p
  }
  return null
}

/**
 * Tur 61-G: kullanıcı `el`i daha aşağı kaydırabilir mi — atalardan biri (kaydırma kipinde) ya da belge aşağıda kaydırma payı
 * taşıyor mu. Sabit konumlu katmanda (çekmece) durulur: belgenin kaydırması o katmandaki tabloyu taşımaz.
 */
export function asagiKayabilir(el: HTMLElement): boolean {
  for (let p = el.parentElement; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
    const cs = getComputedStyle(p)
    const oy = cs.overflowY
    if ((oy === 'auto' || oy === 'scroll' || oy === 'overlay') && p.scrollTop + p.clientHeight < p.scrollHeight - 1) return true
    if (cs.position === 'fixed') return false
  }
  const d = document.scrollingElement ?? document.documentElement
  return d.scrollTop + d.clientHeight < d.scrollHeight - 1
}

/**
 * Sayfa kaydırması dinleyicisi: belgedeki HER kaydırma (pencere ya da herhangi bir ata) yakalama evresinde yakalanır —
 * hangi kabın kaydığını önceden bilmek gerekmez. Yalnız `haric`i taşıyan kaydırma (belge ya da atası) sayılır; içindeki
 * (tablonun kendi yatay gövdesi) ve yanındaki (komşu kap) kaydırma yok sayılır.
 * Eşzamanlı çağrılır (rAF yok: KAPI 49-T ölçümünde rAF'a bağlı yeniden çizim hiç gelmedi). Dönen işlev aboneliği kaldırır.
 */
export function sayfaKaydirmasiniDinle(haric: HTMLElement, cb: (kaydirma: boolean) => void): () => void {
  const kaydi = (e: Event) => {
    const t = e.target
    // Tur 61-G: yalnız `haric`i TAŞIYAN kaydırma sayılır (belge/pencere ya da onun atası — kendisi dahil). Komşu çekmece,
    // sekme şeridi, başka tablonun gövdesi gibi ilgisiz kaydırma bu tabloyu kaydırmaz; "kullanıcı bu listeyi kaydırdı"
    // sayılırsa sonsuz yüklemeli liste kendiliğinden sonraki sayfayı çekiyordu.
    if (t instanceof Node && t !== document && !t.contains(haric)) return
    cb(true)
  }
  const boyut = () => cb(false)
  document.addEventListener('scroll', kaydi, { capture: true, passive: true })
  window.addEventListener('resize', boyut)
  return () => {
    document.removeEventListener('scroll', kaydi, { capture: true })
    window.removeEventListener('resize', boyut)
  }
}

/**
 * Tablonun görünür bandı (pencere koordinatı, px): üst = kaydıranın üstü + yapışık başlık payı, alt = kaydıranın altı −
 * alt yapışık çubuk payı. Paylar CSS değişkeninden okunur (`--dui-tablo-ust` / `--dui-tablo-alt` → tablonun
 * `scroll-margin-top/bottom`'u; sabit px yok): JS, CSS'in çözdüğü değeri ölçer.
 */
export function gorunurBant(el: HTMLElement, ata: HTMLElement | null): { ust: number; alt: number } {
  const cs = getComputedStyle(el)
  const ust = parseFloat(cs.scrollMarginTop) || 0
  const alt = parseFloat(cs.scrollMarginBottom) || 0
  if (!ata) return { ust, alt: window.innerHeight - alt }
  // atanın pencereyle kesişimi (ata pencereden uzunsa bant yine pencerede kalır)
  const r = ata.getBoundingClientRect()
  return { ust: Math.max(r.top, 0) + ust, alt: Math.min(r.bottom, window.innerHeight) - alt }
}

/**
 * Tablo kabı yatayda taşıyor mu (ilk çocuğun genişliği kabı aşıyor) — gruplu tablo (GroupTable) için. Taşmıyorsa kap `overflow-x: clip` kalır ve başlık
 * satırı SAYFAYA göre yapışır (CSS sticky). Taşıyorsa kap yalnız yatay kayar (`--tasar` sınıfı); bu kap kaydıran olduğundan
 * CSS sticky sayfaya bağlanamaz → sayfa kaydıkça kabın `--dui-tasar-dy` değişkenine "bant üstü − kap üstü" yazılır, başlık
 * `top: var(--dui-tasar-dy)` ile yapışık kalır (transform DEĞİL: sabit konumlu süzgeç katmanının dayanağını bozmaz).
 * `etkin` yanlışsa (baskı) hiçbir şey yapmaz.
 */
export function useYapisikBaslik(ref: RefObject<HTMLElement | null>, etkin: boolean, deps: readonly unknown[] = []): boolean {
  const [tasar, setTasar] = useState(false)
  useEffect(() => {
    const kap = ref.current
    if (!etkin || !kap) {
      setTasar(false)
      return
    }
    const olc = () => {
      const ic = kap.firstElementChild as HTMLElement | null
      const w = ic ? Math.max(ic.scrollWidth, ic.offsetWidth) : 0
      setTasar(w > 0 && kap.clientWidth > 0 && w > kap.clientWidth + 1)
    }
    olc()
    if (typeof ResizeObserver !== 'function') return
    const ro = new ResizeObserver(olc)
    ro.observe(kap)
    if (kap.firstElementChild) ro.observe(kap.firstElementChild)
    return () => ro.disconnect()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [etkin, ...deps])
  useEffect(() => {
    const kap = ref.current
    if (!etkin || !tasar || !kap) return
    // eşzamanlı (rAF yok): kaydırma olayında hemen yazılır (KAPI 49-T: rAF'a bağlı güncelleme ölçümde gelmedi)
    const yaz = () => {
      const dy = Math.max(0, Math.round(gorunurBant(kap, kaydiranAta(kap)).ust - kap.getBoundingClientRect().top))
      kap.style.setProperty('--dui-tasar-dy', `${dy}px`)
    }
    yaz()
    const birak = sayfaKaydirmasiniDinle(kap, yaz)
    return () => {
      birak()
      kap.style.removeProperty('--dui-tasar-dy')
    }
  }, [etkin, tasar, ref])
  return tasar
}

/**
 * Tur 61-A3 (denetim Ş3): yan panel / ray EKRANA SIĞIYORSA sayfaya yapışık kalır (`.dui-yapisik--sigar`, CSS sticky);
 * sığmıyorsa (uzun liste) sayfada akar — iç kaydırma kutusu YOK (sığmayan yapışık panelin alt ucuna ulaşılamazdı).
 * Ölçü: panel yüksekliği + kabuğun yapışık şeridi (`--dui-sticky-top`) + 24 px pay ≤ pencere yüksekliği.
 */
export function useSigarsaYapis(ref: RefObject<HTMLElement | null>, deps: readonly unknown[] = []): boolean {
  const [sigar, setSigar] = useState(false)
  useEffect(() => {
    const el = ref.current
    if (!el || typeof window === 'undefined') return
    const olc = () => {
      const ust = parseFloat(getComputedStyle(el).getPropertyValue('--dui-sticky-top')) || 0
      const h = el.offsetHeight
      setSigar(h > 0 && h + ust + 24 <= window.innerHeight)
    }
    olc()
    window.addEventListener('resize', olc)
    const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(olc) : null
    ro?.observe(el)
    return () => {
      window.removeEventListener('resize', olc)
      ro?.disconnect()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  return sigar
}

/**
 * Tur 64-B (yerleşim taraması m-kirpik-metin): kesilen metin üç noktayla biter VE tam metni `title`'da taşır. Hücre içeriği
 * her zaman düz metin değildir (rozet, tutar bileşeni…) — tam metin çizilmiş DOM'dan okunur. Yalnız GERÇEKTEN kesilen öğeye
 * (scroll ölçüsü kutuyu aşan) `title` yazılır; sığınca kaldırılır. Bileşenin kendi `title`'ı varsa dokunulmaz.
 */
export function kesikBaslik(el: HTMLElement): void {
  const bizim = el.dataset.kesikBaslik === '1'
  if (!bizim && el.hasAttribute('title')) return
  const kesik = el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1
  const metin = kesik ? (el.textContent ?? '').replace(/\s+/g, ' ').trim() : ''
  if (metin) {
    if (el.getAttribute('title') !== metin) el.setAttribute('title', metin)
    el.dataset.kesikBaslik = '1'
  } else if (bizim) {
    el.removeAttribute('title')
    delete el.dataset.kesikBaslik
  }
}

/** `kesikBaslik`'ı kökün altındaki `secici` öğelerine her çizimden sonra ve kök boyu değişince uygular. */
export function useKesikBaslik(ref: RefObject<HTMLElement | null>, secici: string): void {
  useLayoutEffect(() => {
    ref.current?.querySelectorAll<HTMLElement>(secici).forEach(kesikBaslik)
  })
  useEffect(() => {
    const kok = ref.current
    if (!kok || typeof ResizeObserver !== 'function') return
    let kare = 0
    let bitti = false
    const gec = () => {
      cancelAnimationFrame(kare)
      kare = requestAnimationFrame(() => kok.querySelectorAll<HTMLElement>(secici).forEach(kesikBaslik))
    }
    const ro = new ResizeObserver(gec)
    ro.observe(kok)
    // yazı tipi geç yüklenince metin genişliği değişir, kök boyu değişmeyebilir
    void document.fonts?.ready.then(() => {
      if (!bitti) gec()
    })
    return () => {
      bitti = true
      cancelAnimationFrame(kare)
      ro.disconnect()
    }
  }, [ref, secici])
}
