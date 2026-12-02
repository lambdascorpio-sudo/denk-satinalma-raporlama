import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react'
import { useEkrandaTut } from './ekrandaTut'
import { Icon } from './Icon'
import { useTheme } from './theme'
import { MQ_NAV_BOTTOM, MQ_PHONE, useMedia } from './useMedia'

/** Üst çubuk gezinme grubu: düğme açılır menüdür. `items` uygulamanın yönlendiricisiyle kurulmuş <li><a/></li> öğeleridir. */
export interface NavGroup {
  key: string
  label: string
  /** gruptaki etkin sayfanın adı — varsa grup vurgulanır ve etikette görünür ("Grup · Sayfa") */
  current?: string | null
  /** grup düğmesinde (grup kapalıyken) gösterilen küçük sayaç — ör. gruptaki bir öğenin bekleyen sayısı */
  badge?: ReactNode
  items: ReactNode[]
}

/** Kullanıcı alanı: ad çubukta (yer varsa), geri kalan her şey kullanıcı menüsünde. */
export interface ShellUser {
  name: string
  /** adın yanında ikincil bilgi (ör. rol) */
  detail?: string
  /** menü gövdesi (bağlantılar, düğmeler) */
  menu: ReactNode
}

/** Açık/koyu tema seçimi — üst çubukta, yer kalmayınca kullanıcı menüsünde; alt çubuğun "Daha fazla" sayfasında da. */
export function ThemeToggle() {
  const [theme, setTheme] = useTheme()
  return (
    <span className="dui-theme" role="group" aria-label="Tema">
      <button type="button" aria-pressed={theme === 'acik'} aria-label="Açık tema" title="Açık tema" onClick={() => setTheme('acik')}>
        <Icon name="sun" />
      </button>
      <button type="button" aria-pressed={theme === 'koyu'} aria-label="Koyu tema" title="Koyu tema" onClick={() => setTheme('koyu')}>
        <Icon name="moon" />
      </button>
    </span>
  )
}

/** Kapsayıcının içindeki bağlantı/düğmeler (menü içi ok tuşu gezinmesi). */
function focusables(el: HTMLElement | null): HTMLElement[] {
  return el ? [...el.querySelectorAll<HTMLElement>('a[href], button:not([disabled])')] : []
}

/** Ok tuşlarıyla menü içinde gezinme: ↓/↑ döngüsel, Home/End uçlar. İşlendiyse true. */
function menuKey(e: ReactKeyboardEvent, list: HTMLElement | null): boolean {
  const items = focusables(list)
  if (!items.length) return false
  const i = items.indexOf(document.activeElement as HTMLElement)
  let next = -1
  if (e.key === 'ArrowDown') next = i < 0 ? 0 : (i + 1) % items.length
  else if (e.key === 'ArrowUp') next = i <= 0 ? items.length - 1 : i - 1
  else if (e.key === 'Home') next = 0
  else if (e.key === 'End') next = items.length - 1
  if (next < 0) return false
  e.preventDefault()
  items[next]?.focus()
  return true
}

/** Üst çubuk kademeleri: 0 düz · 1 sık (`dui-topbar--sik`) · 2 dar (`--sik` + `--dar`). Etkisi ui.css'te, genişliğe göre. */
function kademeUygula(bar: HTMLElement, k: number) {
  bar.classList.toggle('dui-topbar--sik', k >= 1)
  bar.classList.toggle('dui-topbar--dar', k >= 2)
}

/** Çubuk sonu sıkıştırma basamakları (Tur 38 Düzeltme 2) — menü değil, SAYFAYA BAĞLI uç öğeler daralır:
 *  1 durum bağlantısı yalnız ikon + tazelik kısa · 2 arama yalnız ikon · 3 sayfa eylemleri ve süzgeç yalnız ikon
 *  (adları title/aria-label'da). Sınıflar `dui-topbar--son1…3`, birikimli; etkisi ui.css'te. */
const SON_BASAMAK = 3
function sonUygula(bar: HTMLElement, s: number) {
  for (let i = 1; i <= SON_BASAMAK; i++) bar.classList.toggle(`dui-topbar--son${i}`, s >= i)
}

/** Çubuk ya da bir öğesi kutusundan taşıyor mu (gerçek içerikle). */
function tasiyor(bar: HTMLElement): boolean {
  return bar.scrollWidth > bar.clientWidth + 1 || [...bar.children].some((c) => c.scrollWidth > c.clientWidth + 1)
}

/** Sayfaya bağlı yuvalar (sayfa eylemleri + süzgeç) için sabit pay: EN SIKIŞIK hâlleri (ölçüldü: Karşılaştır ikonu + ⋯
 *  82 px, süzgeç ikonu 42 px, iki 12 px aralık = 148) + "kısmi veri" rozeti ikonu (~38). Gerçek genişlikleri ölçüme
 *  girmez — kademe sayfadan sayfaya değişmesin diye; sığmayan sayfada menü değil eylemler daralır. */
const SAYFA_PAYI = 190
/** Dikey kaydırma çubuğu sayfaya göre gelir/gider; kullanılabilir genişlik hep onun varlığı varsayılarak alınır. */
const KAYDIRMA_PAYI = 20

/**
 * Sayfa içeriğinden bağımsız kademe tahmini. Çubuk geçici olarak içerik genişliğine (max-content) alınır, sayfaya bağlı
 * yuvalar gizlenir, uç öğeler en sıkışık basamağa alınır ve her kademe için doğal genişlik ölçülür; etkin grup açık
 * çizildiği kademelerde her grup sırayla etkin sayılıp EN GENİŞİ alınır. Hepsi aynı çizim karesinde geri alınır.
 * Tur 62-C: etkin sayfa bağlantısı kalın çizilir (ui.css `a[aria-current='page']`, 600) — hangi bağlantının kalın olduğu
 * sayfaya bağlıdır. Ölçümde hiçbir bağlantı etkin değildir; etkin sayılan grubun görünen bağlantılarından kalınlaşınca EN
 * ÇOK genişleyeninin farkı eklenir. Eskiden gerçek etkin bağlantı ölçüme giriyordu: izleyici @1440'ta 1–3 px fark, sınırda
 * kademeyi sayfadan sayfaya değiştiriyordu (Özet/Siparişler sık, Ayarlar/bilinmeyen adres düz — e2e ust-cubuk-kararlilik).
 */
function kademeTahmini(bar: HTMLElement, gruplar: HTMLElement[], genislik: number): number {
  if (!bar.clientWidth) return 0 // yerleşim yok (ör. jsdom): ölçülecek bir şey yok
  const sigan = Math.min(bar.clientWidth, genislik - KAYDIRMA_PAYI)
  // gizlenenler: sayfaya bağlı yuvalar + grup düğmesindeki "· Sayfa" eki (yalnız gerçek etkin grupta çizilir; düz/sık
  // kademede o grup zaten açık öğelerle durur — ölçümde başka grup etkin sayılınca ek yanlışlıkla genişlik katardı)
  const sayfaYuvalari = [
    ...bar.querySelectorAll<HTMLElement>(
      '.dui-topbar__end > .dui-topbar__actions, .dui-topbar__end > .dui-topbar__filter, .dui-navgroup__sep, .dui-navgroup__current',
    ),
  ]
  const eskiEtkin = gruplar.map((g) => g.classList.contains('dui-navgroup--on'))
  const eskiSinif = bar.className
  const eskiGenislik = bar.style.width
  const baglar = [...bar.querySelectorAll<HTMLElement>('.dui-navgroup__inline a')]
  const eskiBag = baglar.map((a) => ({ a, sinif: a.className, etkin: a.getAttribute('aria-current') }))
  const kalinFarki = new Map<HTMLElement, number>()
  /** Bağlantı etkin (kalın) çizilince çubuğun ne kadar genişlediği; yazı tipi kademeden bağımsız, bir kez ölçülür. */
  const fark = (a: HTMLElement): number => {
    let f = kalinFarki.get(a)
    if (f === undefined) {
      const once = bar.getBoundingClientRect().width
      a.setAttribute('aria-current', 'page')
      f = Math.max(0, bar.getBoundingClientRect().width - once)
      a.removeAttribute('aria-current')
      kalinFarki.set(a, f)
    }
    return f
  }
  try {
    bar.style.width = 'max-content'
    for (const y of sayfaYuvalari) y.style.display = 'none'
    for (const a of baglar) {
      a.classList.remove('active')
      a.removeAttribute('aria-current')
    }
    sonUygula(bar, SON_BASAMAK)
    for (let k = 0; k < 2; k++) {
      kademeUygula(bar, k)
      let enGenis = 0
      for (const etkin of gruplar.length ? gruplar : [null]) {
        for (const g of gruplar) g.classList.toggle('dui-navgroup--on', g === etkin)
        const taban = bar.getBoundingClientRect().width
        // etkin sayfa yalnız etkin grubun içindedir; görünmeyen (düğmeye dönmüş) bağlantı çubuğu genişletmez
        const gorunen = etkin ? [...etkin.querySelectorAll<HTMLElement>('.dui-navgroup__inline a')].filter((a) => a.getClientRects().length > 0) : []
        enGenis = Math.max(enGenis, taban + Math.max(0, ...gorunen.map(fark)))
      }
      if (enGenis + SAYFA_PAYI <= sigan) return k
    }
    return 2
  } finally {
    bar.style.width = eskiGenislik
    for (const y of sayfaYuvalari) y.style.display = ''
    gruplar.forEach((g, i) => g.classList.toggle('dui-navgroup--on', eskiEtkin[i]))
    for (const { a, sinif, etkin } of eskiBag) {
      a.className = sinif
      if (etkin === null) a.removeAttribute('aria-current')
      else a.setAttribute('aria-current', etkin)
    }
    bar.className = eskiSinif
  }
}

/**
 * Denk UI uygulama kabuğu (mesaj8 kabuk-ust-cubuk; Mesaj 10 liste ritmi): 48 px üst çubuk (ürün adı · gezinme
 * grupları · [eylemler] · süzgeç düğmesi · arama · durum · kişi) + YALNIZ VERİLİRSE 40 px süzgeç satırı yuvası — ikisi
 * birlikte yapışık, yüksekliği `--dui-sticky-top` — + ana alan + çekmece yuvası. Sayfa başlığı satırı yok: etkin
 * sayfanın adı gezinmede (`titleInNav`). Süzgeç düğmesi her genişlikte üst çubukta (telefonda sayfa adının yanında).
 * İçerik tamamen yuvalardan gelir; kabuk iş alanı bilmez. Hiçbir genişlikte yatay taşma yok; daralma sırası (ui.css):
 * ≥1440 tüm öğeler açık (gruplar ince çizgiyle) → 1280 yalnız etkin grup açık, diğerleri açılır menü → <1280 üç grup
 * düğmesi (etkin: "Grup · Sayfa"); arama önce metnini, sonra kısayolunu bırakır. Tema ve yönetim kullanıcı menüsünde.
 * ≤1023 px (telefon + tablet dikey): üst gezinme ve kullanıcı alanı yok — gezinme alt çubukta (ThumbBar).
 */
export function AppShell({
  brand,
  product,
  groups,
  navLabel = 'Ana gezinme',
  status,
  user,
  filterBar,
  ikinciSatir,
  filterButton,
  actions,
  drawer,
  children,
  navKey,
  titleInNav,
  pageTitle,
  search,
  back,
  banner,
}: {
  /** marka adı (ör. "Denk") */
  brand: string
  /** ürün/pano adı — telefonda yalnız bu görünür */
  product: string
  groups: NavGroup[]
  navLabel?: string
  status?: ReactNode
  user?: ShellUser
  /** süzgeç satırı (ör. etkin süzgeç çipleri) — verilmezse satır HİÇ çizilmez (yükseklik 0) */
  filterBar?: ReactNode
  /** üst çubuğun altında, süzgeç satırının üstünde tam genişlik satır (telefon; üst çubuğa sığmayan içerik). Boşsa çizilmez. */
  ikinciSatir?: ReactNode
  /** üst çubukta aramanın solunda süzgeç girişi (sayı rozetli düğme + paneli); telefonda da görünür */
  filterButton?: ReactNode
  /** üst çubukta süzgeç düğmesinin solunda ikincil eylemler (sayfa kendi eylem yuvasını çizmiyorsa); telefonda gizli */
  actions?: ReactNode
  drawer?: ReactNode
  children: ReactNode
  /** değişince açık menüler kapanır (ör. geçerli yol) */
  navKey?: string
  /** etkin sayfanın adı gezinme etiketinde görünüyor: sayfa başlığı (h1) görsel olarak tekrar edilmez, erişilebilir kalır */
  titleInNav?: boolean
  /** telefonda üst çubukta ürün adı yerine görünen sayfa adı */
  pageTitle?: string
  /** üst çubuğun ÜSTÜNDE tam genişlik şerit(ler) (ör. TopStrip) — başlık bloğuyla birlikte yapışık kalır */
  banner?: ReactNode
  /** üst çubukta kişi alanından önce arama girişi (uygulamanın bağlantısı) */
  search?: ReactNode
  /** üst çubukta ürün/sayfa adının hemen solunda geri düğmesi (davranışı çağırandan gelir); her genişlikte görünür */
  back?: ReactNode
}) {
  const [openGroup, setOpenGroup] = useState<string | null>(null)
  const [userOpen, setUserOpen] = useState(false)
  // Sayfa değişince açık menüleri kapat (render sırasında durum ayarı — efekt zinciri yok).
  const [lastKey, setLastKey] = useState(navKey)
  if (navKey !== lastKey) {
    setLastKey(navKey)
    setOpenGroup(null)
    setUserOpen(false)
  }
  const navBottom = useMedia(MQ_NAV_BOTTOM)
  const phone = useMedia(MQ_PHONE)
  const bottomNav = navBottom || phone
  const navRef = useRef<HTMLElement>(null)
  const userRef = useRef<HTMLDivElement>(null)
  const navMenuTut = useEkrandaTut<HTMLUListElement>()
  const userPanelTut = useEkrandaTut<HTMLDivElement>()
  const headRef = useRef<HTMLDivElement>(null)
  const shellRef = useRef<HTMLDivElement>(null)
  const uid = useId()

  // Yapışık kabuğun (üst çubuk + süzgeç çubuğu) gerçek yüksekliği → --dui-sticky-top (yapışık tablo başlıkları bunu kullanır).
  // Süzgeç çubuğu sarılınca yükseklik değişir; ölçülür, tahmin edilmez.
  useEffect(() => {
    const head = headRef.current
    const shell = shellRef.current
    if (!head || !shell || typeof ResizeObserver !== 'function') return
    const yaz = () => shell.style.setProperty('--dui-sticky-top', `${Math.round(head.getBoundingClientRect().height)}px`)
    yaz()
    const ro = new ResizeObserver(yaz)
    ro.observe(head)
    return () => ro.disconnect()
  }, [])

  // Tur 18E3 (B3): ≥1440'ta düz gezinme + sayfa eylemleri (Karşılaştır çipi, ⋯) + süzgeç + arama + tazelik + kullanıcı
  // menüsü 1440'a SIĞMIYORDU (ölçüldü: 1569 px) — çubuk öğeleri esneyip üst üste biniyor, kullanıcı menüsü sağdan
  // kesiliyor, sayfa 29 px yatay taşıyordu (yalnız eylemli sayfalar: Özet, Analizler, Ayarlar, İçeri aktar).
  // Sığmazsa çubuk dar masaüstü gezinmesine (1280–1439 tasarımı: yalnız etkin grup açık) döner. Ölçülür, tahmin
  // edilmez: önce düz hâl denenir; bir öğe kutusundan taşıyorsa `dui-topbar--sik` (etkisi yalnız ≥1440, ui.css).
  // Tur 37-M: o da sığmazsa ikinci kademe `dui-topbar--dar` (≥1280: etkin grup da düğme). Kök neden: 1280–1439 düzeni
  // (etkin grup açık) ölçülmüyordu; yönetici oturumunda fazladan grup + eylemli sayfa (/analizler @1280) kullanıcı
  // menüsünü sağdan 7 px taşırıyordu.
  // Tur 38 menü kararlılığı: kademe SAYFA İÇERİĞİNE bağlı ölçülünce aynı genişlikte sayfadan sayfaya değişiyordu
  // (1440 yönetici: Özet/Analizler/Raporlar dar, Siparişler/Tedarikçiler/Ayarlar sık — sayfa eylemleri 234 px). Artık
  // kademe pencere genişliği + kullanıcının sabit öğeleri (gezinme grupları, arama, durum, kişi) ile seçilir: sayfaya bağlı
  // yuvalar (eylemler, süzgeç) ölçüme girmez, yerlerine EN SIKIŞIK hâllerinin payı; etkin grubun açık hâli için EN GENİŞ
  // grup hesaplanır. Sığmayan sayfada menü değil uç öğeler daralır (sonUygula). Düzeltme 2 (KAPI): eski sabit 352 px pay
  // 1280–1600'ü her sayfada dara itiyordu — menü en geniş kademede kalır, eylemler ona yer verir.
  const barRef = useRef<HTMLElement>(null)
  const tahminRef = useRef<{ iz: string; k: number } | null>(null)
  const sigdir = useCallback(() => {
    const bar = barRef.current
    if (!bar) return
    const genislik = window.innerWidth
    const gruplar = [...bar.querySelectorAll<HTMLElement>('.dui-navgroup')]
    const iz = [genislik, bar.clientWidth, bar.querySelector('.dui-nav')?.textContent ?? '', bar.querySelector('.dui-topbar__status')?.textContent ?? ''].join('|')
    if (tahminRef.current?.iz !== iz) tahminRef.current = { iz, k: kademeTahmini(bar, gruplar, genislik) }
    // Menü kademesi tahminden gelir (sayfadan bağımsız); sığmayan sayfada önce uç öğeler daralır (basamak 1…3). Ancak en
    // sıkışık uç da sığmazsa (pay aşıldı — taşma kabul edilmez) o sayfada menü bir kademe daha daralır. Hafıza tutulmaz:
    // yükleme anındaki geçici bir taşma (yazı tipi gelmeden) kademeyi kalıcı daraltmasın.
    let k = tahminRef.current.k
    for (;;) {
      kademeUygula(bar, k)
      let s = 0
      sonUygula(bar, s)
      while (s < SON_BASAMAK && tasiyor(bar)) sonUygula(bar, ++s)
      if (k >= 2 || !tasiyor(bar)) break
      k++
    }
  }, [])
  // Tur 63-A (63-B ölçümü: kabuğun her çiziminde kademe yeniden uygulanıp ölçülüyordu — 4× yavaşlatmada ~90 ms zorunlu
  // yerleşim): çubuğun İÇERİĞİ (pencere genişliği · metin · öğe sayısı · etkin grup) değişmedikçe yeniden ölçülmez.
  // Boyut değişimi (ResizeObserver) ve yazı tipi gelişi her zaman ölçer.
  // İmza ölçümden SONRA alınır: React sınıfı yeniden yazarsa (kademe sınıfları silinir) imza tutmaz → yeniden uygulanır.
  const sonImza = useRef('')
  const gerekirseSigdir = useCallback(() => {
    const bar = barRef.current
    if (!bar) return
    const imza = () => {
      const ogeler = bar.getElementsByTagName('*')
      let siniflar = bar.className
      for (let i = 0; i < ogeler.length; i++) siniflar += `|${ogeler[i]!.getAttribute('class') ?? ''}`
      return `${window.innerWidth}#${ogeler.length}#${bar.textContent ?? ''}#${siniflar}`
    }
    if (imza() === sonImza.current) return
    sigdir()
    sonImza.current = imza()
  }, [sigdir])
  useLayoutEffect(gerekirseSigdir)
  useEffect(() => {
    const bar = barRef.current
    if (!bar || typeof ResizeObserver !== 'function') return
    const ro = new ResizeObserver(() => sigdir())
    ro.observe(bar)
    // yazı tipi geç gelir: metin genişlikleri değişir ama çubuk boyu değişmez → tahmin yeniden ölçülür
    let iptal = false
    void document.fonts?.ready.then(() => {
      if (iptal) return
      tahminRef.current = null
      sigdir()
    })
    // eylemler / tazelik metni kabuk yeniden çizilmeden değişebilir (süzgeç, yıl seçimi) → çubuk sonu izlenir
    const mo = typeof MutationObserver === 'function' ? new MutationObserver(() => gerekirseSigdir()) : null
    const son = bar.querySelector('.dui-topbar__end')
    if (mo && son) mo.observe(son, { childList: true, subtree: true, characterData: true })
    return () => {
      iptal = true
      ro.disconnect()
      mo?.disconnect()
    }
  }, [sigdir, gerekirseSigdir])

  // Dışarı tıklama ve Esc: açık menü kapanır, odak düğmesine döner.
  useEffect(() => {
    if (openGroup === null && !userOpen) return
    // Menüden açılan pencere (ör. şifre değiştir) menünün dışında çizilse de menüyü kapatmaz; Esc'i o pencere alır.
    const baskaPencere = (t: EventTarget | null) => t instanceof Element && !!t.closest('[role="dialog"]')
    function onDown(e: MouseEvent) {
      const t = e.target as Node
      if (baskaPencere(e.target)) return
      if (openGroup !== null && navRef.current && !navRef.current.contains(t)) setOpenGroup(null)
      if (userOpen && userRef.current && !userRef.current.contains(t)) setUserOpen(false)
    }
    function onKey(e: KeyboardEvent) {
      if (e.key !== 'Escape' || baskaPencere(e.target)) return
      e.preventDefault()
      e.stopPropagation()
      if (openGroup !== null) {
        navRef.current?.querySelector<HTMLElement>(`[data-navgroup="${openGroup}"]`)?.focus()
        setOpenGroup(null)
      }
      if (userOpen) {
        userRef.current?.querySelector<HTMLElement>('.dui-usermenu__btn')?.focus()
        setUserOpen(false)
      }
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey, true)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey, true)
    }
  }, [openGroup, userOpen])

  function groupButtons(): HTMLElement[] {
    return navRef.current ? [...navRef.current.querySelectorAll<HTMLElement>('[data-navgroup]')] : []
  }

  function onGroupKey(e: ReactKeyboardEvent<HTMLButtonElement>, key: string) {
    const btns = groupButtons()
    const i = btns.indexOf(e.currentTarget)
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault()
      const n = btns[(i + (e.key === 'ArrowRight' ? 1 : btns.length - 1)) % btns.length]
      n?.focus()
      if (openGroup !== null) setOpenGroup(n?.dataset.navgroup ?? null)
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      setOpenGroup(key)
      const first = e.key === 'ArrowDown'
      // menü bir sonraki çizimde oluşur
      requestAnimationFrame(() => {
        const items = focusables(document.getElementById(`${uid}-${key}`))
        items[first ? 0 : items.length - 1]?.focus()
      })
    }
  }

  function onMenuKey(e: ReactKeyboardEvent<HTMLUListElement>, key: string) {
    if (menuKey(e, e.currentTarget)) return
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault()
      const btns = groupButtons()
      const i = btns.findIndex((b) => b.dataset.navgroup === key)
      const n = btns[(i + (e.key === 'ArrowRight' ? 1 : btns.length - 1)) % btns.length]
      n?.focus()
      setOpenGroup(null)
    } else if (e.key === 'Tab') {
      setOpenGroup(null)
    }
  }

  const brandEl = (
    <span className="dui-brand" title={`${brand} · ${product}`}>
      <Icon name="route" size={18} />
      <span className="dui-brand__sub">{product}</span>
      {pageTitle && <span className="dui-brand__page">{pageTitle}</span>}
    </span>
  )

  return (
    <div ref={shellRef} className={titleInNav ? 'dui-shell dui-shell--navtitle' : 'dui-shell'}>
      <a className="dui-skip" href="#dui-main">
        İçeriğe geç
      </a>
      <div ref={headRef} className="dui-shell__head">
        {banner}
        <header ref={barRef} className="dui-topbar">
          {back ? (
            <span className="dui-topbar__lead">
              {back}
              {brandEl}
            </span>
          ) : (
            brandEl
          )}
          {!bottomNav && (
            <nav ref={navRef} aria-label={navLabel} className="dui-nav">
              <ul className="dui-nav__groups">
                {groups.map((g) => {
                  const open = openGroup === g.key
                  const menuId = `${uid}-${g.key}`
                  return (
                    <li key={g.key} className={g.current ? 'dui-navgroup dui-navgroup--on' : 'dui-navgroup'}>
                      {/* geniş çubukta grubun öğeleri açık (etkin grup 1280'de de); dar çubukta yalnız grup düğmesi */}
                      <ul className="dui-navgroup__inline">
                        <li className="dui-navgroup__tag" aria-hidden="true">
                          {g.label}
                        </li>
                        {g.items}
                      </ul>
                      <button
                        type="button"
                        className="dui-navgroup__btn"
                        data-navgroup={g.key}
                        aria-label={g.current ? `${g.label} · ${g.current}` : g.label}
                        aria-expanded={open}
                        aria-controls={menuId}
                        onClick={() => setOpenGroup(open ? null : g.key)}
                        onKeyDown={(e) => onGroupKey(e, g.key)}
                      >
                        <span className="dui-navgroup__label">{g.label}</span>
                        {g.current && (
                          <>
                            <span className="dui-navgroup__sep"> · </span>
                            <span className="dui-navgroup__current">{g.current}</span>
                          </>
                        )}
                        {g.badge}
                        <Icon name="chevron-down" size={14} className="dui-navgroup__caret" />
                      </button>
                      {open && (
                        <ul ref={navMenuTut} id={menuId} className="dui-navgroup__menu" aria-label={g.label} onKeyDown={(e) => onMenuKey(e, g.key)}>
                          {g.items}
                        </ul>
                      )}
                    </li>
                  )
                })}
              </ul>
            </nav>
          )}
          <div className="dui-topbar__end">
            {actions && <span className="dui-topbar__actions">{actions}</span>}
            {filterButton && <span className="dui-topbar__filter">{filterButton}</span>}
            {!bottomNav && search && <span className="dui-topbar__search">{search}</span>}
            {status && <span className="dui-topbar__status">{status}</span>}
            {!bottomNav && user && (
              <div ref={userRef} className="dui-usermenu">
                <button
                  type="button"
                  className="dui-usermenu__btn"
                  aria-expanded={userOpen}
                  aria-controls={`${uid}-user`}
                  aria-label={`Kullanıcı menüsü: ${user.name}`}
                  title={user.detail ? `${user.name} (${user.detail})` : user.name}
                  onClick={() => setUserOpen((o) => !o)}
                  onKeyDown={(e) => {
                    if (e.key !== 'ArrowDown') return
                    e.preventDefault()
                    setUserOpen(true)
                    requestAnimationFrame(() => focusables(document.getElementById(`${uid}-user`))[0]?.focus())
                  }}
                >
                  <Icon name="user" size={18} />
                  <Icon name="chevron-down" size={14} className="dui-navgroup__caret" />
                </button>
                {userOpen && (
                  <div ref={userPanelTut} id={`${uid}-user`} className="dui-usermenu__panel" role="group" aria-label="Kullanıcı" onKeyDown={(e) => menuKey(e, e.currentTarget)}>
                    <p className="dui-usermenu__who">
                      <span className="dui-truncate">{user.name}</span>
                      {user.detail && <span className="dui-usermenu__detail">{user.detail}</span>}
                    </p>
                    <div className="dui-usermenu__theme">
                      <span>Tema</span>
                      <ThemeToggle />
                    </div>
                    {user.menu}
                  </div>
                )}
              </div>
            )}
          </div>
        </header>
        {ikinciSatir && <div className="dui-shell__ikinci">{ikinciSatir}</div>}
        {filterBar && <div className="dui-filterbar">{filterBar}</div>}
      </div>
      <main id="dui-main" className="dui-main" tabIndex={-1}>
        {children}
      </main>
      {drawer}
    </div>
  )
}
