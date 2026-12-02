/**
 * Sütun türü → davranış (Mesaj 37 karar 4 — TEK TANIM). Her sütun — tasarlanmış ya da sunucunun sonradan eklediği —
 * hizalamasını, genişliğini, kesme kuralını, sıralama yönünü, filtre arayüzünü ve yazısını YALNIZ türünden alır.
 * Sayfa kodu hücre stili yazmaz. Sayı ve tutar asla kesilmez. İş alanı kelimesi yok.
 *
 * Genişlik (karar 5, 6 adım): ölç → daralt (metin/not) → öncelikle gizle → son çare yatay kaydır → büyüt
 * (metin 360 → not 480 → sayılar) → 2.200 px tavanda dur, ortala. `sutunGenislikleri` saf işlevdir (test edilir).
 */
import { cloneElement, createElement, isValidElement, useRef, type ReactNode } from 'react'
import type { FiltreTuru, SutunTuru } from './tabloKurali'
import { useElementWidth } from './useMedia'

export type TurAdi = 'metin' | 'kod' | 'sayi' | 'tutar' | 'tarih' | 'durum' | 'not' | 'evet_hayir'

export interface TurDavranisi {
  tur: TurAdi
  /** başlık = veri hizası (Tur 56 TEK KURAL): metin/not → sola · sayı/tutar → sağa (tabular rakam) · kısa sabit değer
   *  (kod, tarih, durum, evet/hayır) → ORTAYA. Sayfa sütun başına hiza yazmaz; hiza YALNIZ türden. */
  hiza: 'start' | 'end' | 'center'
  /** alt / üst genişlik (px); `sabit` türde ikisi eşit */
  min: number
  max: number
  /** büyüme sırası (5. adım): 1 metin → 2 not → 3 sayı/tutar/durum; 0 büyümez (kod, tarih) */
  buyume: 0 | 1 | 2 | 3
  /** 3. sıradaki türlerin içerik üstü payı (+24 / +28) */
  buyumePayi: number
  /** kesme: `uc` tek satır + "…" + ipucu (Rahat'ta 2 satır) · `orta` sütuna sığmazsa ortadan "…" (`hucreKesmesi`) · `asla` kesilmez */
  kesme: 'uc' | 'orta' | 'asla'
  /** ilk tık sıralama yönü (DataTable başlığı bunu okur); `yok` = tür sıralama önermez (sütun yine `sortValue` ile sıralanır) */
  siralama: 'asc' | 'desc' | 'yok'
  /** filtre çekirdeğindeki karşılığı (TEK kaynak — `tabloKurali.filtreTuru` bunu okur): kod/not → metin, tutar → para.
   *  Arayüz bundan çıkar: metin → içerir + değer listesi · sayı/para → aralık · tarih → aralık + göreli · evet/hayır. */
  filtreTuru: FiltreTuru
  /** Mono (JetBrains, tabular) mı. İkincil (soluk) yazı CSS'te türden: `dui-tur-kod` / `dui-tur-not` (tablo-filtre.css). */
  mono: boolean
  /** gizleme önceliği (3. adım): küçük önce gizlenir */
  gizleme: number
  /** DataTable ızgara izi (satır başına ayrı ızgara: içerik ölçülü iz kullanılamaz) */
  iz: string
}

const T = (d: TurDavranisi) => d

/** Tasarımın tür tablosu (m37-sutun-turleri). */
export const TUR_DAVRANISI: Readonly<Record<TurAdi, TurDavranisi>> = {
  metin: T({ tur: 'metin', hiza: 'start', min: 160, max: 360, buyume: 1, buyumePayi: 0, kesme: 'uc', siralama: 'asc', filtreTuru: 'metin', mono: false, gizleme: 6, iz: 'minmax(160px, 2fr)' }),
  not: T({ tur: 'not', hiza: 'start', min: 140, max: 480, buyume: 2, buyumePayi: 0, kesme: 'uc', siralama: 'yok', filtreTuru: 'metin', mono: false, gizleme: 5, iz: 'minmax(140px, 3fr)' }),
  kod: T({ tur: 'kod', hiza: 'center', min: 64, max: 240, buyume: 0, buyumePayi: 0, kesme: 'orta', siralama: 'asc', filtreTuru: 'metin', mono: true, gizleme: 1, iz: '120px' }),
  sayi: T({ tur: 'sayi', hiza: 'end', min: 56, max: 9999, buyume: 3, buyumePayi: 24, kesme: 'asla', siralama: 'desc', filtreTuru: 'sayi', mono: true, gizleme: 3, iz: '104px' }),
  tutar: T({ tur: 'tutar', hiza: 'end', min: 72, max: 9999, buyume: 3, buyumePayi: 28, kesme: 'asla', siralama: 'desc', filtreTuru: 'para', mono: true, gizleme: 7, iz: '124px' }),
  tarih: T({ tur: 'tarih', hiza: 'center', min: 92, max: 92, buyume: 0, buyumePayi: 0, kesme: 'asla', siralama: 'desc', filtreTuru: 'tarih', mono: true, gizleme: 2, iz: '96px' }),
  durum: T({ tur: 'durum', hiza: 'center', min: 64, max: 9999, buyume: 3, buyumePayi: 24, kesme: 'asla', siralama: 'asc', filtreTuru: 'durum', mono: false, gizleme: 4, iz: '120px' }),
  evet_hayir: T({ tur: 'evet_hayir', hiza: 'center', min: 64, max: 88, buyume: 0, buyumePayi: 0, kesme: 'asla', siralama: 'desc', filtreTuru: 'evet_hayir', mono: false, gizleme: 4, iz: '88px' }),
}

/** `para` → `tutar` (eski ad); bilinmeyen tür metin sayılır. */
export function turAdi(tur: SutunTuru | string | null | undefined): TurAdi {
  if (tur === 'para') return 'tutar'
  return tur && tur in TUR_DAVRANISI ? (tur as TurAdi) : 'metin'
}

/** Tür → davranış (TEK eşleme işlevi). */
export function turDavranisi(tur: SutunTuru | string | null | undefined): TurDavranisi {
  return TUR_DAVRANISI[turAdi(tur)]
}

/** Hücre/başlık sınıfı: `dui-tur-<tür>` (hiza, yazı, kesme CSS'te türden). */
export function turSinifi(tur: SutunTuru | string | null | undefined): string {
  return `dui-tur-${turAdi(tur)}`
}

/** Bu uzunluğa kadar değer bölünmez (kod sütununa her genişlikte sığar). */
const ORTA_ESIK = 12
/** Kesilince sonda kalan harf sayısı (kodun ayırt edici kuyruğu görünür). */
const ORTA_SON = 8

function ortaKesMetin(metin: string): ReactNode {
  if (metin.length <= ORTA_ESIK) return metin
  const kesim = metin.length - ORTA_SON
  return createElement(
    'span',
    { className: 'dui-orta-kes', title: metin },
    createElement('span', { className: 'dui-orta-kes__bas' }, metin.slice(0, kesim)),
    createElement('span', { className: 'dui-orta-kes__son' }, metin.slice(kesim)),
  )
}

/**
 * Tur 84 — `kesme: 'orta'` tek uygulama yeri (DataTable + GroupTable veri hücresi): değer sütuna sığmazsa ortadan "…", tam
 * değer ipucunda; sığarsa olduğu gibi (üç nokta yalnız taşınca çıkar — CSS `.dui-orta-kes`). Metin yerine öğe verilmişse
 * (bağlantı vb.) tek metin çocuğu aynı şekilde kesilir; başka içerik kendi kutusunda sonundan kesilir, sütunu aşmaz.
 */
export function hucreKesmesi(tur: SutunTuru | string | null | undefined, icerik: ReactNode): ReactNode {
  if (tur === null || tur === undefined || turDavranisi(tur).kesme !== 'orta') return icerik
  if (typeof icerik === 'string') return ortaKesMetin(icerik)
  if (icerik === null || icerik === undefined || typeof icerik !== 'object') return icerik
  if (isValidElement<{ children?: ReactNode }>(icerik) && typeof icerik.props.children === 'string') {
    return cloneElement(icerik, undefined, ortaKesMetin(icerik.props.children))
  }
  return createElement('span', { className: 'dui-orta-kes' }, createElement('span', { className: 'dui-orta-kes__bas' }, icerik))
}

/**
 * Tur 60: elle yazılmış tablo hücresinin (ve başlığının) hiza sınıfı YALNIZ türden — sayfa `dui-ptable__end` yazmaz.
 * metin/not → '' (sol) · sayı/tutar → sağ · kod/tarih/durum/evet-hayır → orta. Başlıklar yine ortalı (ui.css sonu).
 */
export function tabloHizaSinifi(tur: SutunTuru | string | null | undefined): string {
  if (tur === null || tur === undefined) return ''
  const h = turDavranisi(tur).hiza
  return h === 'end' ? 'dui-ptable__end' : h === 'center' ? 'dui-ptable__orta' : ''
}

/** Kısa ad (karar 6): sunucu `kisa_ad` verdiyse o; yoksa adın ilk iki kelimesi. `kesildi` = tam ad ipucuna gider. */
export function kisaAd(ad: string, kisa?: string | null): { ad: string; kesildi: boolean } {
  if (kisa && kisa.trim()) return { ad: kisa.trim(), kesildi: kisa.trim() !== ad }
  const k = ad.trim().split(/\s+/)
  if (k.length <= 2) return { ad: ad.trim(), kesildi: false }
  return { ad: k.slice(0, 2).join(' '), kesildi: true }
}

let tuval: CanvasRenderingContext2D | null | undefined
let sonFont = ''
const ONBELLEK_TAVAN = 20_000
const olcuOnbellegi = new Map<string, number>()
function olcumTuvali(): CanvasRenderingContext2D | null {
  if (tuval !== undefined) return tuval
  try {
    // jsdom tuvali desteklemez (her çağrıda "Not implemented" yazar) → doğrudan tahmine düş
    const jsdom = typeof navigator !== 'undefined' && /jsdom/i.test(navigator.userAgent)
    tuval = typeof document !== 'undefined' && !jsdom ? document.createElement('canvas').getContext('2d') : null
    // yazı tipi geç gelir: önbellekteki (yedek yazı tipiyle ölçülmüş) genişlikler atılır
    if (tuval) document.fonts?.addEventListener?.('loadingdone', () => olcuOnbellegi.clear())
  } catch {
    tuval = null
  }
  return tuval
}

/**
 * Metin genişliği (px). Tarayıcıda tuvalle ölçülür (Rahat yoğunluğun 14 px yazısıyla — Sıkı'da pay kalır); tuval yoksa
 * (jsdom) kaba tahmin: Plex ≈ 7 px, Mono ≈ 7,6 px. KAPI 1280 ölçümü: tahmin başlıkları %45 geniş sayıp 8 sütun gizletiyordu.
 */
export function metinGenisligi(metin: string, mono = false): number {
  const c = olcumTuvali()
  if (c) {
    // Tur 63-A (63-B ölçümü: tablo ölçümü 4× yavaşlatmada ~90 ms): aynı metin yeniden ölçülmez; yazı tipi yalnız değişince
    // atanır (her atama yazı tipi tanımını yeniden ayrıştırır)
    const anahtar = (mono ? 'm' : 's') + metin
    const eski = olcuOnbellegi.get(anahtar)
    if (eski !== undefined) return eski
    const font = mono ? '13.5px "JetBrains Mono", monospace' : '14px "IBM Plex Sans", sans-serif'
    if (sonFont !== font) {
      c.font = font
      sonFont = font
    }
    const w = Math.ceil(c.measureText(metin).width)
    if (olcuOnbellegi.size >= ONBELLEK_TAVAN) olcuOnbellegi.clear()
    olcuOnbellegi.set(anahtar, w)
    return w
  }
  return Math.ceil([...metin].length * (mono ? 7.6 : 7))
}

// ── Genişlik algoritması (6 adım) ─────────────────────────────────────────────────────────────────────

export const TABLO_TAVAN = 2200
/** başlık hunisinin sütun başına aldığı yer (karar 1 / açık soru 1): 10 px huni + 4 px boşluk */
export const HUNI_PAYI = 14
/** sıralama oku (" ↓" / chevron 14 px) payı */
export const OK_PAYI = 16
/** hücre iç boşluğu, iki yan (Rahat 12 + 12 — Sıkı 8 + 8'de de taşmaz). Sabit tablo düzeninde sütun genişliği
 *  hücre boşluğunu İÇERİR: ölçüme eklenmezse içerik sütunu ezer (KAPI 1990 ölçümü: 1896 → 1974 px taşma). */
export const HUCRE_PAYI = 24
/** dikey kaydırma çubuğu payı: sabit başlıklı kap kendi içinde kayınca çubuk kabın iç genişliğinden yer alır */
export const KAYDIRMA_PAYI = 16

/**
 * 6 adımın 1.si (ölçüm, saf): sütunun ideal genişliği = max(başlık + huni + sıralama oku, en geniş değer) + hücre iç
 * boşluğu. Değerler ekrandaki metinleridir (biçimlenmiş); başlık metin yazısıyla, değer türün yazısıyla (Mono) ölçülür.
 */
export function idealGenislik(a: { baslik: string; tur: SutunTuru | string; degerler: readonly string[]; huni?: boolean; ok?: boolean }): number {
  const t = turDavranisi(a.tur)
  const bas = metinGenisligi(a.baslik) + (a.huni === false ? 0 : HUNI_PAYI) + (a.ok === false ? 0 : OK_PAYI)
  let en = 0
  for (const d of a.degerler) en = Math.max(en, metinGenisligi(d, t.mono))
  return Math.ceil(Math.max(bas, en) + HUCRE_PAYI)
}

export interface GenislikSutunu {
  anahtar: string
  tur: SutunTuru | string
  /** ölçülen ideal: max(en geniş değer, başlık + huni + ↓) — hücre iç boşluğu dahil */
  ideal: number
  /** gizleme önceliği (küçük önce); verilmezse türden. İlk sütun hiç gizlenmez; `Infinity` = hiç gizlenmez (korunan). */
  gizleme?: number
  /** genişliği çağıran sabitledi (elle px ya da esnek izin alt sınırı): genişlik = `ideal`, daralmaz/büyümez; yalnız
   *  sığma hesabına ve 3. adıma (gizleme) girer (Tur 48-F) */
  sabit?: boolean
  /** Tur 63-A: hiçbir adımda altına inilmeyen genişlik (başlık + huni + ok; sayfanın verdiği iz) — tür tavanını da aşar
   *  (başlık kesilmez) */
  alt?: number
}

export interface GenislikSonucu {
  /** görünen sütunların genişliği (px) */
  genislik: Record<string, number>
  /** 3. adımda gizlenenler (gizlenme sırasıyla) */
  gizli: string[]
  /** 4. adım: zorunlu sütunlar sığmadı → yatay kaydırma */
  kaydir: boolean
  /** görünen sütunların toplamı (px) */
  toplam: number
  /** 6. adım: hepsi tavanında / 2.200 px'e ulaşıldı → tablo durur, ortalanır */
  tavanda: boolean
}

/**
 * 6 adım. `kap` = kabın genişliği (px); `iç` = tablo dışı sabit pay (seçim sütunu, kenar). Tavan 2.200 px.
 * Kod ve tarih büyümez; sayı/tutar asla idealinin altına inmez (kesilmez).
 */
export function sutunGenislikleri(sutunlar: readonly GenislikSutunu[], kap: number, tavan = TABLO_TAVAN, secenek?: { gizle?: boolean }): GenislikSonucu {
  const hedef = Math.max(0, Math.min(kap, tavan))
  const d = new Map(sutunlar.map((s) => [s.anahtar, turDavranisi(s.tur)]))
  // 1 · ölç: ideal, tür alt sınırı ile; metin/not üst sınırla (büyüme 5. adımda), kod türün üst sınırında durur (ortadan "…")
  const w = new Map<string, number>()
  const sabit = new Set(sutunlar.filter((s) => s.sabit).map((s) => s.anahtar))
  for (const s of sutunlar) {
    const t = d.get(s.anahtar)!
    if (s.sabit) {
      w.set(s.anahtar, Math.round(s.ideal))
      continue
    }
    let x = Math.max(s.ideal, t.min)
    if (t.kesme !== 'asla') x = Math.min(x, t.max)
    if (t.tur === 'tarih') x = t.min
    x = Math.max(x, s.alt ?? 0)
    w.set(s.anahtar, Math.round(x))
  }
  const top = (ks: readonly string[]) => ks.reduce((a, k) => a + (w.get(k) ?? 0), 0)
  const altOf = new Map(sutunlar.map((s) => [s.anahtar, s.alt ?? 0]))
  const taban = (k: string) => Math.max(d.get(k)!.min, altOf.get(k)!)
  let gorunen = sutunlar.map((s) => s.anahtar)
  // 2 · sığmıyorsa metin/not alt sınıra doğru (fazlalık oranında) iner
  let fazla = top(gorunen) - hedef
  if (fazla > 0) {
    const esnek = gorunen.filter((k) => !sabit.has(k) && d.get(k)!.kesme === 'uc')
    const pay = esnek.reduce((a, k) => a + Math.max(0, w.get(k)! - taban(k)), 0)
    if (pay > 0) {
      const oran = Math.min(1, fazla / pay)
      for (const k of esnek) w.set(k, Math.floor(w.get(k)! - Math.max(0, w.get(k)! - taban(k)) * oran))
    }
  }
  // 3 · hâlâ sığmıyorsa öncelikle gizle (ilk sütun hiç; eşit öncelikte sondaki önce)
  const gizli: string[] = []
  const sira = sutunlar
    .map((s, i) => ({ k: s.anahtar, i, p: s.gizleme ?? d.get(s.anahtar)!.gizleme }))
    .filter((x) => x.i > 0 && Number.isFinite(x.p))
    .sort((a, b) => a.p - b.p || b.i - a.i)
  for (const x of secenek?.gizle === false ? [] : sira) {
    if (top(gorunen) <= hedef) break
    gizli.push(x.k)
    gorunen = gorunen.filter((k) => k !== x.k)
  }
  // 4 · zorunlu sütunlar (en az ilk sütun + bir değer) sığmıyorsa yatay kaydırma
  fazla = top(gorunen) - hedef
  const kaydir = fazla > 0
  // 5 · artarsa sırayla büyüt: metin → 360, not → 480, sonra sayı/tutar/durum eşit pay (+24 / +28)
  let artan = hedef - top(gorunen)
  for (const asama of [1, 2] as const) {
    const ks = gorunen.filter((k) => !sabit.has(k) && d.get(k)!.buyume === asama)
    while (artan > 0.5) {
      const acik = ks.filter((k) => w.get(k)! < d.get(k)!.max)
      if (!acik.length) break
      const pay = artan / acik.length
      for (const k of acik) {
        const ek = Math.min(pay, d.get(k)!.max - w.get(k)!)
        w.set(k, w.get(k)! + ek)
        artan -= ek
      }
    }
  }
  const ucuncu = gorunen.filter((k) => !sabit.has(k) && d.get(k)!.buyume === 3)
  if (artan > 0.5 && ucuncu.length) {
    const ust = new Map(ucuncu.map((k) => [k, w.get(k)! + d.get(k)!.buyumePayi]))
    while (artan > 0.5) {
      const acik = ucuncu.filter((k) => w.get(k)! < ust.get(k)!)
      if (!acik.length) break
      const pay = artan / acik.length
      for (const k of acik) {
        const ek = Math.min(pay, ust.get(k)! - w.get(k)!)
        w.set(k, w.get(k)! + ek)
        artan -= ek
      }
    }
  }
  // 6 · hepsi tavanında (ya da 2.200'e ulaşıldı) → tablo durur, ortalanır
  const genislik: Record<string, number> = {}
  // aşağı yuvarla: toplam hedefi yuvarlamayla aşmaz (KAPI 1990: birkaç px bile yatay kaydırma açar); sayı/tutar idealin
  // tam sayı alt sınırının altına inmez (ideal tam sayı, büyüme yalnız ekler)
  for (const k of gorunen) genislik[k] = Math.floor(w.get(k)! + 1e-6)
  const toplam = Object.values(genislik).reduce((a, x) => a + x, 0)
  return { genislik, gizli, kaydir, toplam, tavanda: !kaydir && (artan > 0.5 || kap >= tavan) }
}

/**
 * Kabı ölçer ve 6 adımı uygular. Genişlik bilinmiyorsa (ilk çizim, test ortamı) `null` — çağıran bugünkü düzende çizer.
 * `ref` tablonun kabına (kartın içi) bağlanır; kap genişliği tablodan bağımsız olmalı (tablo kabı itmez).
 */
export function useSutunGenislikleri(sutunlar: readonly GenislikSutunu[], override?: number, pay = 0) {
  const ref = useRef<HTMLDivElement>(null)
  const kap = useElementWidth(ref, override, [sutunlar.length])
  const sonuc = kap === null ? null : sutunGenislikleri(sutunlar, Math.max(0, kap - pay))
  return { ref, kap, sonuc }
}
