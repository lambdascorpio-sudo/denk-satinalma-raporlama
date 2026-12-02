import { useCallback, useContext, useEffect, useLayoutEffect, useRef, useSyncExternalStore } from 'react'
import { useLocation, useNavigate, useNavigationType } from 'react-router'
import { Button } from '../ui'
import { NAV, YONETIM_NAV } from '../nav'
import { MeContext } from '../auth/MeContext'
import type { Me } from '../auth/session'
import { gorunurNavItem } from '../auth/yetki'

/**
 * Tur 16C — uygulama içi geri (karar: "geriye bastığımızda bir önceki ekrana, kaldığı yere dönsün").
 *
 * TEK GEÇMİŞ: Geri düğmesi tarayıcının geri tuşuyla aynı şeyi yapar (`navigate(-1)`); ayrı bir yığın tutulmaz, yalnız
 * tarayıcı geçmişinin BU SEKMEDE uygulama içinde kalan kısmı izlenir (girişlerin yönlendirici anahtarı + adresi).
 * Böylece düğme "önceki ekran var mı / adı ne" sorusunu cevaplar; iki geri çelişmez. İz sessionStorage'da durur:
 * sayfa yenilenince tarayıcı geçmişi de durduğu için iz de sürer.
 *
 * KALDIĞI YER: süzgeç, sekme, görünüm, sıralama ve çekmece yığını zaten adreste (geri = aynı adres). Adreste olmayan
 * kaydırma konumu (pencere + ana alandaki tabloların kabı) geçmiş girişinin anahtarıyla sessionStorage'a yazılır;
 * geri/ileri dönüşte veri gelip tablo çizilene kadar yeniden denenir (erken uygulanıp 0'a düşmez).
 */

export interface GecmisGirisi {
  key: string
  pathname: string
  search: string
}
interface Gecmis {
  girisler: GecmisGirisi[]
  konum: number
}

const DEPO_GECMIS = 'denk-geri-gecmis'
const DEPO_KAYDIRMA = 'denk-geri-kaydirma'
/** izlenen en çok giriş / kaydırma kaydı (eskiler düşer) */
const EN_COK = 80
/** geri yüklemenin veri bekleme süresi (ms); aşılırsa bırakılır */
const BEKLEME_MS = 6000

function depoOku<T>(ad: string): T | null {
  try {
    const raw = sessionStorage.getItem(ad)
    return raw ? (JSON.parse(raw) as T) : null
  } catch {
    return null
  }
}
function depoYaz(ad: string, deger: unknown) {
  try {
    sessionStorage.setItem(ad, JSON.stringify(deger))
  } catch {
    /* depo dolu/kapalı: iz yalnız bellekte kalır */
  }
}

function gecerliGecmis(g: Gecmis | null): Gecmis {
  if (!g || !Array.isArray(g.girisler) || typeof g.konum !== 'number') return { girisler: [], konum: -1 }
  return g
}

let gecmis: Gecmis | null = null
let surum = 0
const dinleyiciler = new Set<() => void>()

function oku(): Gecmis {
  if (gecmis === null) gecmis = gecerliGecmis(depoOku<Gecmis>(DEPO_GECMIS))
  return gecmis
}
function degistir(g: Gecmis) {
  const fazla = Math.max(0, g.girisler.length - EN_COK)
  gecmis = fazla ? { girisler: g.girisler.slice(fazla), konum: g.konum - fazla } : g
  depoYaz(DEPO_GECMIS, gecmis)
  surum++
  dinleyiciler.forEach((f) => f())
}

/** Yönlendirici geçişini ize işler (saf; test edilebilir). Bilinen anahtar = o girişe geri/ileri dönüş. */
export function gecisIsle(g: Gecmis, giris: GecmisGirisi, tur: 'POP' | 'PUSH' | 'REPLACE'): Gecmis {
  const i = g.girisler.findIndex((x) => x.key === giris.key)
  if (i >= 0) return { girisler: g.girisler.map((x, j) => (j === i ? giris : x)), konum: i }
  if (tur === 'PUSH') return { girisler: [...g.girisler.slice(0, g.konum + 1), giris], konum: g.konum + 1 }
  if (tur === 'REPLACE' && g.konum >= 0) return { girisler: g.girisler.map((x, j) => (j === g.konum ? giris : x)), konum: g.konum }
  // İlk açılış / doğrudan bağlantı / izde olmayan giriş: uygulama içi geçmiş buradan başlar
  return { girisler: [giris], konum: 0 }
}

/** Bu sekmede uygulama içinde bir önceki giriş (yoksa null: ilk açılış ya da doğrudan bağlantı). */
export function oncekiGiris(): GecmisGirisi | null {
  const g = oku()
  return g.konum > 0 ? (g.girisler[g.konum - 1] ?? null) : null
}

/** Testler için: izi ve kaydırma kayıtlarını sıfırla. */
export function geriGecmisiniSifirla() {
  gecmis = { girisler: [], konum: -1 }
  try {
    sessionStorage.removeItem(DEPO_GECMIS)
    sessionStorage.removeItem(DEPO_KAYDIRMA)
  } catch {
    /* yok */
  }
  surum++
  dinleyiciler.forEach((f) => f())
}

function abone(f: () => void) {
  dinleyiciler.add(f)
  return () => dinleyiciler.delete(f)
}

/** Sıra ve kodlamadan bağımsız sorgu karşılaştırması. */
export function ayniSorgu(a: string, b: string): boolean {
  const n = (s: string) => [...new URLSearchParams(s)].map(([k, v]) => `${k}=${v}`).sort().join('&')
  return n(a) === n(b)
}

// ── Kaydırma konumu ───────────────────────────────────────────────────────────

export interface Kaydirma {
  /** pencere (belge) dikey kaydırması */
  y: number
  /** ana alandaki tablo kaplarının dikey kaydırması, belge sırasıyla */
  t: number[]
}

const TABLO_SECICI = '#dui-main .dui-table'
function belgeKoku(): Element {
  return document.scrollingElement ?? document.documentElement
}
function olc(): Kaydirma {
  return { y: belgeKoku().scrollTop, t: [...document.querySelectorAll(TABLO_SECICI)].map((el) => el.scrollTop) }
}
function kayitlar(): Record<string, Kaydirma> {
  return depoOku<Record<string, Kaydirma>>(DEPO_KAYDIRMA) ?? {}
}
export function kaydirmaYaz(key: string, k: Kaydirma) {
  const hepsi = kayitlar()
  delete hepsi[key]
  hepsi[key] = k
  const anahtarlar = Object.keys(hepsi)
  for (const a of anahtarlar.slice(0, Math.max(0, anahtarlar.length - EN_COK))) delete hepsi[a]
  depoYaz(DEPO_KAYDIRMA, hepsi)
}
export function kaydirmaOku(key: string): Kaydirma | null {
  const k = kayitlar()[key]
  return k && typeof k.y === 'number' && Array.isArray(k.t) ? k : null
}

/** Bir kaydırma kabını hedefe getirmeyi dener; hedefte (±1 px) kaldıysa true. */
function uygula(el: Element, hedef: number): boolean {
  if (Math.abs(el.scrollTop - hedef) <= 1) return true
  el.scrollTop = hedef
  return Math.abs(el.scrollTop - hedef) <= 1
}

/**
 * Kabuğa bir kez bağlanır: geçmiş izini tutar, kaydırmayı giriş anahtarıyla kaydeder, geri/ileri dönüşte geri yükler.
 * Yeni ekrana gidişte (PUSH, farklı yol) sayfa başından açılır; çekmece açmak (aynı yol) kaydırmayı bozmaz.
 */
export function useGeriGecmisi() {
  const loc = useLocation()
  const tur = useNavigationType()
  const anahtar = useRef(loc.key)
  const oncekiYol = useRef(loc.pathname)
  const yukleniyor = useRef(false)

  const kayitYolu = useRef(loc.pathname)
  useLayoutEffect(() => {
    anahtar.current = loc.key
    degistir(gecisIsle(oku(), { key: loc.key, pathname: loc.pathname, search: loc.search }, tur))
    // Aynı ekranda yeni giriş (çekmece açma, sekme/süzgeç değişimi): sayfa yerinde durur → konumu bu girişe de yaz;
    // yoksa çekmeceli girişe geri dönülünce liste başa düşerdi. Geri/ileri (POP) kaydı EZMEZ, geri yükler.
    if (tur !== 'POP' && kayitYolu.current === loc.pathname) kaydirmaYaz(loc.key, olc())
    kayitYolu.current = loc.pathname
  }, [loc.key, loc.pathname, loc.search, tur])

  // Kaydırma kaydı: tüm kaydırma olayları (yakalama evresinde; kaydırma olayı kabarmaz), kare başına bir yazım.
  useEffect(() => {
    let kare = 0
    const kaydet = () => {
      kare = 0
      if (!yukleniyor.current) kaydirmaYaz(anahtar.current, olc())
    }
    const onScroll = () => {
      if (!kare) kare = requestAnimationFrame(kaydet)
    }
    document.addEventListener('scroll', onScroll, { capture: true, passive: true })
    return () => {
      document.removeEventListener('scroll', onScroll, { capture: true })
      if (kare) cancelAnimationFrame(kare)
    }
  }, [])

  useEffect(() => {
    const yolDegisti = oncekiYol.current !== loc.pathname
    oncekiYol.current = loc.pathname
    if (tur === 'PUSH') {
      if (yolDegisti) belgeKoku().scrollTop = 0
      return
    }
    if (tur !== 'POP') return
    const hedef = kaydirmaOku(loc.key)
    if (!hedef) return
    // Veri gelip tablo çizilene kadar yeniden dene; kullanıcı kendisi kaydırmaya başlarsa bırak.
    yukleniyor.current = true
    let zaman = 0
    let bitti = false
    let ardArda = 0
    const bas = Date.now()
    const bitir = () => {
      if (bitti) return
      bitti = true
      yukleniyor.current = false
      window.clearTimeout(zaman)
      for (const o of KULLANICI_OLAYLARI) window.removeEventListener(o, bitir, true)
    }
    const dene = () => {
      if (bitti) return
      let tamam = uygula(belgeKoku(), hedef.y)
      const tablolar = document.querySelectorAll(TABLO_SECICI)
      hedef.t.forEach((v, i) => {
        if (v <= 0) return
        const el = tablolar[i]
        if (!el || !uygula(el, v)) tamam = false
      })
      ardArda = tamam ? ardArda + 1 : 0
      // iki ardışık denemede hedefte kaldıysa bitti (tablo yeniden çizilip sıfırlanmadı)
      if (ardArda >= 2 || Date.now() - bas > BEKLEME_MS) return bitir()
      zaman = window.setTimeout(dene, 60)
    }
    for (const o of KULLANICI_OLAYLARI) window.addEventListener(o, bitir, true)
    dene()
    return bitir
  }, [loc.key, loc.pathname, tur])
}
/** çekmece yığınının adres parametresi (drawerState.DRAWER_PARAM ile aynı; döngüsel içe aktarma olmasın diye burada) */
export const CEKMECE_PARAM = 'cekmece'
const KULLANICI_OLAYLARI = ['wheel', 'touchstart', 'keydown', 'mousedown'] as const

// ── Düğme ─────────────────────────────────────────────────────────────────────

const EK_ADLAR: Record<string, string> = { ara: 'Ara', 'toplu-analiz': 'Toplu analiz' }

/**
 * Yolun ekran adı (gezinmedeki ad); bilinmeyen yol → null. Gizli ekran yalnız `me`'de açıksa adıyla (Tur 37-J2: kapalıda
 * ya da oturum bilinmezken bilinmeyen adresle aynı — geçmişte ekranın adı geçmez).
 */
export function ekranAdi(pathname: string, me?: Me | null): string | null {
  const ilk = pathname.split('/').filter(Boolean)[0] ?? ''
  return gorunurNavItem(me, pathname)?.label ?? YONETIM_NAV.find((n) => n.path === ilk)?.label ?? NAV.find((n) => n.path === ilk)?.label ?? EK_ADLAR[ilk] ?? null
}

/**
 * Türkçe yönelme eki: "Siparişler" → "Siparişler'e", "Raporlar" → "Raporlar'a", "Ara" → "Ara'ya".
 * Çok sözcüklü ad dar ünlüyle (ı/i/u/ü) bitiyorsa iyelik ekli tamlamadır → kaynaştırma "n" (Tur 37-M):
 * "Yönetici Göstergeleri" → "Yönetici Göstergeleri'ne", "Fiyat Geçmişi" → "Fiyat Geçmişi'ne"; tek sözcük "Kişi" → "Kişi'ye".
 */
export function yonelme(ad: string): string {
  const kucuk = ad.trim().toLocaleLowerCase('tr')
  const unlu = 'aeıioöuü'
  const son = [...kucuk].reverse().find((c) => unlu.includes(c))
  const ek = son && 'aıou'.includes(son) ? 'a' : 'e'
  const sonHarf = kucuk.slice(-1)
  if (!unlu.includes(sonHarf)) return `${ad}'${ek}`
  const tamlama = /\s/.test(kucuk) && 'ıiuü'.includes(sonHarf)
  return `${ad}'${tamlama ? 'n' : 'y'}${ek}`
}

function cekmeceSayisi(search: string): number {
  return new URLSearchParams(search).getAll(CEKMECE_PARAM).length
}

/** Geri düğmesinin ipucu: önceki girişin ne olduğu (aynı ekransa çekmece/görünüm farkı). */
export function geriIpucu(onceki: GecmisGirisi, simdi: { pathname: string; search: string }, me?: Me | null): string {
  if (onceki.pathname === simdi.pathname) {
    const a = cekmeceSayisi(onceki.search)
    const b = cekmeceSayisi(simdi.search)
    if (a < b) return a === 0 ? 'Çekmeceyi kapat' : 'Önceki çekmeceye dön'
    if (a > b) return 'Çekmeceye dön'
    return 'Önceki görünüme dön'
  }
  const ad = ekranAdi(onceki.pathname, me)
  return ad ? `${yonelme(ad)} dön` : 'Önceki ekrana dön'
}

/** Üst çubuktaki Geri: tarayıcı geri tuşuyla aynı (tek geçmiş). Uygulama içi geçmiş yoksa kapalı; nedeni ipucunda. */
export function GeriDugmesi() {
  useSyncExternalStore(abone, () => surum)
  const navigate = useNavigate()
  const { pathname, search } = useLocation()
  const me = useContext(MeContext)
  const onceki = oncekiGiris()
  const geri = useCallback(() => navigate(-1), [navigate])
  const ipucu = onceki ? geriIpucu(onceki, { pathname, search }, me) : 'Geri gidilecek ekran yok: bu sekmede ilk açılan ekran'
  return (
    <Button
      variant="ghost"
      icon="arrow-left"
      label="Geri"
      title={onceki ? `${ipucu} (Alt ←)` : ipucu}
      aria-keyshortcuts="Alt+ArrowLeft"
      disabled={!onceki}
      data-testid="geri"
      onClick={geri}
    />
  )
}
