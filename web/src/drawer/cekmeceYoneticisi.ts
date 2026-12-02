import { createContext, useContext, useLayoutEffect, useRef, useSyncExternalStore, type ReactNode } from 'react'
import type { DrawerRef } from './drawerState'
import { aralikMetni, aralikOku, type TarihAraligi } from '../pages/urunler/TarihAraligi'

/**
 * Çekmece yöneticisi (Tur 22-B, mesaj18 §B) — çekmece çalışma düzeninin TEK durum merkezi.
 * Açık çekmecelerin listesi ve sırası URL'de kalır (derin bağlantı, Geri); burada yalnız URL'nin taşımadığı:
 *  - her çekmecenin AÇILDIĞI kapsam (yıl + firma) — "Sayfaya uy" tıklanmadıkça değişmez;
 *  - ilişkili zincir (ürün → tedarikçi) ve rengi (teal, mor; en çok 2 zincir);
 *  - dock: URL'den düşmüş küçültülen çekmeceler (sayfa geçişinde kalır, ≤6, çıkışta temizlenir);
 *  - odak modu ve TÜM çekmecelerin ORTAK genişliği (Tur 37-E; Tur 26-A'nın tür başına hatırlaması kaldırıldı).
 * Hepsi OTURUM İÇİ bellek — TEK istisna ortak genişlik: yalnız bu tarayıcıda localStorage'da hatırlanır
 * (görünüm tercihi; veri değil, sunucuya yazılmaz). Depo yoksa/bozuksa varsayılan kullanılır.
 */

export interface Kapsam {
  yil: number | null
  firma: number | null
  /**
   * Tur 40 R2: Ürünler'in tarih aralığı (`bas`/`bit`) — YALNIZ Ürünler sayfasından açılan ÜRÜN çekmecesinde
   * (sayfaKapsamiOf). Aralık yıl yerine geçer (yil null). Başka sayfa/tür: alan yok → eski davranış.
   */
  aralik?: TarihAraligi | null
}

const URUNLER_YOLU = /(^|\/)urunler\/?$/
const HAZIR_YOLU = /(^|\/)raporlar\/hazir\/([^/]+)\/?$/
/**
 * F40 — aralığı UYGULAYAN hazır raporlar (sunucu yanıtındaki `aralik` bayrağı; HazirRaporPage bildirir). Satırdan açılan
 * ürün çekmecesi yalnız bunlarda aralığı taşır (satır = çekmece); aralık almayan raporda adresteki bas/bit tabloya
 * uygulanmadığı için çekmeceye de gitmez. Bayrak gelmeden (yükleniyor) aralık taşınmaz.
 */
const aralikliHazir = new Map<string, boolean>()
export function hazirAralikBildir(id: string, aralikli: boolean) {
  aralikliHazir.set(id, aralikli)
}
function aralikliSayfa(pathname: string): boolean {
  if (URUNLER_YOLU.test(pathname)) return true
  const m = HAZIR_YOLU.exec(pathname)
  return !!m && aralikliHazir.get(decodeURIComponent(m[2] ?? '')) === true
}
/**
 * Tur 40 R2 — çekmecenin SAYFADAN aldığı kapsam (açılış, derin bağlantı, "Sayfaya uy", fark notu tek yerden): yıl + firma;
 * Ürünler sayfasında aralık seçiliyse ürün çekmecesi aralığı da taşır (satır tutarı = çekmece tutarı). Geçersiz aralık
 * (aralikOku null) taşınmaz — sayfa da onu uygulamıyor.
 */
export function sayfaKapsamiOf(kind: DrawerRef['kind'], pathname: string, sp: URLSearchParams, yil: number | null, firma: number | null): Kapsam {
  // Tesis zaten tek firmadadır: sayfanın firma süzgeci başka firmanın tesisini boşaltmasın
  if (kind === 'tesis') return { yil, firma: null }
  const aralik = kind === 'urun' && aralikliSayfa(pathname) ? aralikOku(sp.get('bas'), sp.get('bit')) : null
  return aralik ? { yil: null, firma, aralik } : { yil, firma }
}
export type ZincirRengi = 'teal' | 'mor'
/** Zincir renkleri yalnız ilişkiyi gösterir; durum rengi (kırmızı/turuncu) DEĞİLDİR. */
export const ZINCIR_RENKLERI: readonly ZincirRengi[] = ['teal', 'mor']
export const DOCK_EN_COK = 6
/**
 * Çekmece genişlik sabitleri — TEK yer (Tur 26-A, karar 2026-10-02: mesaj18'in 420'si pratikte dar, tablolar
 * yatay kayıyordu). Varsayılan 560 · kullanıcı sürükleyerek 420…960 · "Genişlet" düğmesi 860 · karşılaştırma 960.
 * Tur 34-A (karar 2026-10-03: "çekmeceler üst üste açılıyor, yan yana değil"): çekmece açıkken sayfa payı 600 → 480.
 * Tur 37-E (karar 2026-10-03: "biri geniş biri dar açılıyor; ikisi de aynı genişlikte açılsın"): TEK ORTAK genişlik —
 * tüm türler (karşılaştırma dahil) aynı değerde; 34-A'nın sıkıştırması (`sikistir`) ve tür başına hatırlama KALDIRILDI.
 * Yeni çekmece eskileri daraltmaz; sığmıyorsa en eski dock'a iner.
 */
export const CEKMECE_VARSAYILAN = 560
export const CEKMECE_EN_DAR = 420
export const CEKMECE_GENISLETILMIS = 860
export const CEKMECE_EN_GENIS = 960
export const SAYFA_EN_AZ = 480
export const CEKMECE_EN_COK = 4
const TELEFON_EN_COK = 767
/** localStorage anahtarı: ortak genişlik (tek sayı, px). */
export const GENISLIK_ANAHTARI = 'denk-cekmece-ortak-genislik'
/** Tur 26-A'nın tür başına kaydı ({ [tür]: px }) — Tur 37-E'den beri OKUNMAZ (yok sayılır). */
export const ESKI_GENISLIK_ANAHTARI = 'denk-cekmece-genislik'

/** "Genişlet / Daralt" düğmesinin durumu: varsayılan ile geniş arasının ortasından büyükse geniş sayılır. */
export function genisMi(px: number): boolean {
  return px > (CEKMECE_VARSAYILAN + CEKMECE_GENISLETILMIS) / 2
}
/** Bir tık: ortak değer varsayılan (560) ↔ geniş (860). Tür ayrımı yok. */
export function genisletHedefi(px: number): number {
  return genisMi(px) ? CEKMECE_VARSAYILAN : CEKMECE_GENISLETILMIS
}

function genislikOku(): number {
  try {
    const ham: unknown = JSON.parse(window.localStorage.getItem(GENISLIK_ANAHTARI) ?? 'null')
    return typeof ham === 'number' && Number.isFinite(ham) ? genislikSiniri(ham) : CEKMECE_VARSAYILAN
  } catch {
    return CEKMECE_VARSAYILAN
  }
}
function genislikYaz(g: number) {
  try {
    if (g === CEKMECE_VARSAYILAN) window.localStorage.removeItem(GENISLIK_ANAHTARI)
    else window.localStorage.setItem(GENISLIK_ANAHTARI, JSON.stringify(g))
  } catch {
    // depo kapalı / dolu: tercih yalnız bu oturumda kalır
  }
}

export interface CekmeceMeta {
  kapsam: Kapsam
  zincir: number | null
  etiket?: string
  /** Tur 23-B: açılış/öne alınış sırası (sayfa çekmecesiyle birlikte sıralama için; yoksa derin bağlantı = en eski) */
  sira?: number
  /** Tur 37-P: SAYFADAN açılan KÖK çekmece (sayfa çekmecesinden yeniyse onu kapatır) */
  kok?: boolean
  /** Tur 37-P: adresle gelen (sırasız) çekmecenin ilk görüldüğü adres girişi (router konum anahtarı) */
  konum?: string
}
/**
 * Tur 23-B — SAYFAYA AİT çekmece (ör. Teklifler › teklif grubu, adresi sayfanın kendi parametresi `?grup=`). Eskiden
 * kendi `DrawerStack`'ini sağ kenara sabit çiziyordu: çekmece yöneticisinin yerleşimine girmediği için yanına açılan
 * sipariş çekmecesi onu ÖRTÜYORDU (kullanıcı ekran görüntüsü). Artık yöneticiye kaydolur; DrawerHost onu öteki
 * katmanlarla aynı sırada, aynı yuva hesabıyla yan yana çizer, sığmazsa dock'a küçültür.
 */
export interface SayfaCekmecesi {
  anahtar: string
  etiket: string
  title: ReactNode
  sub?: ReactNode
  /** sekme şeridi (Tabs) */
  tabs?: ReactNode
  /** kırıntı (verilmezse yalnız etiket) */
  trail?: string[]
  content: ReactNode
  onClose: () => void
}
export interface SayfaKatmani {
  govde: SayfaCekmecesi
  sira: number
  /** Tur 37-P: ilk çizildiği adres girişi (router konum anahtarı) */
  konum?: string
}
export interface Cip {
  anahtar: string
  ref: DrawerRef
  etiket: string
  kapsam: Kapsam
  zincir: number | null
}
export interface YoneticiDurumu {
  meta: Record<string, CekmeceMeta>
  /** URL'de OLMAYAN küçültülenler (eskiden yeniye) */
  cipler: Cip[]
  zincirler: Record<number, ZincirRengi>
  odak: boolean
  /** TÜM çekmecelerin ortak genişliği (px, 420…960; varsayılan 560); localStorage ile hatırlanır (Tur 37-E) */
  genislik: number
  /** açık sayfa çekmecesi (en çok bir) */
  sayfa: SayfaKatmani | null
  /** Tur 37-P: dar pencerede (tek görünür yuva) kök öne alındı mı — dock çipinden köke dönüş; yeni açılışta sıfırlanır */
  kokOnde: boolean
}

export interface Yerlesim {
  /** yan: sayfanın yanında yan yana · ust: tek çekmece sayfanın üstünde · tam: telefonda tam ekran */
  kip: 'yan' | 'ust' | 'tam'
  /** görünen çekmece sayısı */
  adet: number
  /** görünenlerin genişlikleri; [0] en yeni (sayfaya en yakın, en sol) */
  genislikler: number[]
}

/** Kullanıcı genişliğinin sınırı: 420 … 960 (tam px). */
export function genislikSiniri(px: number): number {
  return Math.max(CEKMECE_EN_DAR, Math.min(CEKMECE_EN_GENIS, Math.round(px)))
}

/**
 * Ortak genişlikte 4 katmanlık yerleşim (bilgi/test): adet = ⌊(pencere − 480) / genişlik⌋, en çok 4, en az 1.
 * `yanYerlesim`in özel hâli — hesap tek yerde.
 */
export function cekmeceYerlesimi(pencere: number, genislik: number = CEKMECE_VARSAYILAN, telefon = false): Yerlesim {
  const y = yanYerlesim(pencere, CEKMECE_EN_COK, genislik, telefon)
  if (y.kip === 'tam') return { kip: 'tam', adet: 1, genislikler: [pencere] }
  if (y.kip === 'ust') return { kip: 'ust', adet: 1, genislikler: [genislikSiniri(genislik)] }
  return { kip: 'yan', adet: y.adet, genislikler: y.genislikler }
}

/**
 * Tur 23-B / 34-A / 37-E — yan yana yerleşimin TEK hesabı. `acik` = açık katman sayısı (eskiden yeniye 0…acik−1),
 * `ortak` = TÜM çekmecelerin ortak genişliği (kullanıcı seçimi ya da 560). Alan = pencere − 480.
 *  - Her görünen katman AYNI genişliktedir: ortak değer (420…960). Tek istisna: tek katman ve ortak > alan (dar
 *    pencere) → alan kadar (≥ 420); sayfaya 480 kalır.
 *  - Görünen adet = en yeni k katman; k = max(1, min(açık, 4, ⌊alan / ortak⌋)). Sığmayan EN ESKİLER dock'a iner;
 *    eskiler SIKIŞTIRILMAZ (Tur 37-E — 34-A'nın `sikistir`ı ikinci çekmece açılınca birinciyi daraltıyordu).
 *  - Tur 37-N (karar 2026-10-03: "bu cihazda çekmeceler üst üste açılıyor, yana açılmıyor"; ≈1333 px): 2+ açık
 *    ve yukarıdaki hesap tek çekmece veriyorsa İKİ çekmece yine yan yana, EŞİT: genişlik = min(ortak, ⌊pencere / 2⌋)
 *    (sayfa payı 480 → 0'a iner, o da yetmezse ikisi birlikte daralır). Bu < 420 ise (pencere < 840) tek çekmece.
 *    Üçüncü ve sonrası en eski dock'a iner. Genişlik yalnız pencere + ortak değerin işlevidir (büyüyünce geri döner).
 * Görünen toplam pencereyi asla aşmaz → katmanlar ayrık (sayfa payı 37-N hâlinde 480'den az olabilir). Alan < 420
 * (pencere < 900) ve tek görünen → 'ust' kipi; telefon (≤ 767) → 'tam'. `genislik` yalnız yan kipinde dolu.
 */
export interface YanYerlesim extends Yerlesim {
  gorunen: number[]
  gizli: number[]
  genislik: Record<number, number>
  /** görünen katmanların px toplamı (yan kipinde) */
  toplam: number
}
export function yanYerlesim(pencere: number, acik: number, ortak: number = CEKMECE_VARSAYILAN, telefon = false): YanYerlesim {
  const n = Math.max(0, acik)
  const tekGorunen = (kip: 'ust' | 'tam'): YanYerlesim => ({
    kip,
    adet: n > 0 ? 1 : 0,
    genislikler: [],
    gorunen: n > 0 ? [n - 1] : [],
    gizli: Array.from({ length: Math.max(0, n - 1) }, (_, i) => i),
    genislik: {},
    toplam: 0,
  })
  if (telefon || pencere <= TELEFON_EN_COK) return tekGorunen('tam')
  const alan = pencere - SAYFA_EN_AZ
  const ikiSigar = n >= 2 && Math.floor(pencere / 2) >= CEKMECE_EN_DAR
  if (alan < CEKMECE_EN_DAR && !ikiSigar) return tekGorunen('ust')
  const w = genislikSiniri(ortak)
  let adet = n === 0 ? 0 : Math.max(1, Math.min(n, CEKMECE_EN_COK, Math.floor(alan / w)))
  let gw = Math.min(w, alan)
  // Tur 37-N: 2+ açıkken ortak değerle sayfaya 480 bırakılarak ikisi sığmıyorsa İKİSİ yine yan yana: önce sayfa payı
  // küçülür (0'a kadar; çekmeceler sayfanın üstüne genişler), o da yetmezse ikisi birlikte EŞİT daralır (≥ 420).
  if (n >= 2 && adet < 2) {
    const ikili = Math.min(w, Math.floor(pencere / 2))
    if (ikili >= CEKMECE_EN_DAR) {
      adet = 2
      gw = ikili
    }
  }
  const gorunen = Array.from({ length: adet }, (_, p) => n - adet + p)
  const genislik: Record<number, number> = {}
  for (const i of gorunen) genislik[i] = gw
  const gizli = Array.from({ length: n - adet }, (_, i) => i)
  return { kip: 'yan', adet, genislikler: gorunen.map(() => gw), gorunen, gizli, genislik, toplam: gw * adet }
}

/**
 * Tur 37-P — KÖK + İKİNCİ YUVA (karar 2026-10-03: "ilk açılan kalsın; o çekmeceyle bağlantılı açılanlar birbirinin
 * üzerine açılsın. Asıl analizin yolu karışmasın"). En çok 2 çekmece görünür:
 *  - KÖK = sayfadan açılan (adres yığınının ilki) ya da sayfa çekmecesi (ör. teklif grubu). Kullanıcı kapatana ya da
 *    sayfadan başka kök açılana kadar yerinde, içeriği değişmez.
 *  - İKİNCİ YUVA = kökün/ikinci yuvanın içinden açılanlar; adres yığınında kökten sonraki girişler bu yuvanın GEÇMİŞİdir,
 *    görünen = en sonuncusu. "<" geçmişte bir geri gider.
 * `metalar` = adres yığınının (eskiden yeniye) yönetici kayıtları; `sayfaSira` = açık sayfa çekmecesinin sırası.
 * Sonuç: `kok` (yığın indeksi; −1 = sayfa çekmecesi; null = yok) · `ikinci` (yığın indeksi ya da null) · `gecmis`
 * (ikinci yuvanın görünmeyen önceki girişleri, eskiden yeniye) · `bayat` (sayfa çekmecesinden ÖNCE açılmış, artık
 * kapanacak yığın girişleri) · `sayfaBayat` (sayfadan daha yeni bir kök açıldı → sayfa çekmecesi kapanacak).
 * Sayfa çekmecesi kökken sırası olmayan (adresle gelen) giriş: sayfa çekmecesiyle AYNI adres girişinde görüldüyse
 * (paylaşılan bağlantı) ikinci yuvanın geçmişidir; daha önceki bir adres girişinde görüldüyse (önce o açıktı, sonra
 * sayfadan sayfa çekmecesi açıldı) bayattır.
 */
export interface KokDuzeni {
  kok: number | null
  ikinci: number | null
  gecmis: number[]
  bayat: number[]
  sayfaBayat: boolean
}
export function kokDuzeni(metalar: readonly (CekmeceMeta | undefined)[], sayfaSira: number | null, sayfaKonum?: string): KokDuzeni {
  const n = metalar.length
  const urlKok = (): KokDuzeni => ({
    kok: n > 0 ? 0 : null,
    ikinci: n > 1 ? n - 1 : null,
    gecmis: Array.from({ length: Math.max(0, n - 2) }, (_, i) => i + 1),
    bayat: [],
    sayfaBayat: sayfaSira !== null && n > 0,
  })
  if (sayfaSira === null) return urlKok()
  const ilk = metalar[0]
  if (ilk?.kok && (ilk.sira ?? 0) > sayfaSira) return urlKok()
  const bayat: number[] = []
  const kalan: number[] = []
  const bayatMi = (m: CekmeceMeta | undefined) =>
    m?.sira !== undefined ? m.sira < sayfaSira : m?.konum !== undefined && sayfaKonum !== undefined && m.konum !== sayfaKonum
  metalar.forEach((m, i) => (bayatMi(m) ? bayat : kalan).push(i))
  return { kok: -1, ikinci: kalan.at(-1) ?? null, gecmis: kalan.slice(0, -1), bayat, sayfaBayat: false }
}

export function ayniKapsam(a: Kapsam, b: Kapsam): boolean {
  return a.yil === b.yil && a.firma === b.firma && (a.aralik?.bas ?? null) === (b.aralik?.bas ?? null) && (a.aralik?.bit ?? null) === (b.aralik?.bit ?? null)
}

/** Çekmece kapsamının API sorgu parametreleri — sayfalarla AYNI ad ve anlam (`year`, `company_id`; firma yetkisi
 * sunucuda). Boş kapsam → undefined: sorgu anahtarı kapsamsız istekle aynı kalır (geri uyum). */
export interface KapsamSorgusu {
  year?: number
  company_id?: number
  /** Tur 40 R2: ürün çekmecesinin tarih aralığı (sunucu: ürün detay + siparişler uçları; aralık yıl yerine) */
  bas?: string
  bit?: string
}
export function kapsamSorgusu(k: Kapsam | null | undefined): KapsamSorgusu | undefined {
  if (!k) return undefined
  const q: KapsamSorgusu = {}
  if (k.yil !== null) q.year = k.yil
  if (k.firma !== null) q.company_id = k.firma
  if (k.aralik) {
    q.bas = k.aralik.bas
    q.bit = k.aralik.bit
  }
  return Object.keys(q).length === 0 ? undefined : q
}
/** Kapsamlı GET parametresi: `ek` (sayfalama, sonuç süzgeci…) kapsamla birleşir; ikisi de yoksa `query` hiç eklenmez. */
export function kapsamli<T extends object>(params: T, k: Kapsam | null | undefined): T {
  const kq = kapsamSorgusu(k)
  if (!kq) return params
  const ek = (params as { query?: object }).query
  return { ...params, query: { ...(ek ?? {}), ...kq } }
}
/** Yalnız kapsam parametresi olan uçlar için: kapsam yoksa `undefined` (anahtar kapsamsız sorguyla birebir aynı). */
export function kapsamParametresi(k: Kapsam | null | undefined): { query: KapsamSorgusu } | undefined {
  const kq = kapsamSorgusu(k)
  return kq ? { query: kq } : undefined
}
/**
 * Tur 37-C — çekmeceden liste ekranına giden HER bağlantının tek yardımcısı (5f454ee "Ne alıyoruz" emsalinin genel hâli):
 * varlığın kendi süzgeci (`varlik`: tedarikci/firma/urun) + çekmecenin kapsamı (yıl/firma; varlık aynı anahtarı veriyorsa
 * varlık kazanır) + varlığa özgü alan süzgeci (`f`). Sayfanın süzgeci (`f`, sayfa yılı/firması) TAŞINMAZ — liste,
 * çekmecedeki sayıyla aynı kapsamda açılır.
 */
export function cekmeceListeAdresi(ck: Kapsam | null | undefined, varlik: Record<string, string | number>, f: readonly string[] = []): string {
  const u = new URLSearchParams()
  for (const [k, v] of Object.entries(varlik)) u.set(k, String(v))
  if (ck?.firma != null && !u.has('firma')) u.set('firma', String(ck.firma))
  if (ck?.yil != null && !u.has('yil')) u.set('yil', String(ck.yil))
  for (const x of f) u.append('f', x)
  return `?${u.toString()}`
}

/**
 * Mesaj 30 karar 11: çekmece listesinin "Tümü · …, filtreyle" bağlantısı — kapsam + varlık + tablo filtresi (`tf`, liste
 * sayfasının sütun anahtarlarıyla). `ek`: liste sayfasının görünümü (ör. `gorunum=kalem`).
 */
export function filtreliListeAdresi(ck: Kapsam | null | undefined, varlik: Record<string, string | number>, tf: readonly string[], ek: Record<string, string> = {}): string {
  const u = new URLSearchParams(cekmeceListeAdresi(ck, varlik).slice(1))
  for (const [k, v] of Object.entries(ek)) u.set(k, v)
  for (const x of tf) u.append('tf', x)
  return `?${u.toString()}`
}

/** Gövde/sekme/alt başlıktaki sorgular için: çekmecenin kapsamı (Provider dışında null → sayfa sorgusu değişmez). */
export function useCekmeceKapsami(): Kapsam | null {
  return useContext(CekmeceKapsami)
}

/**
 * Kapsamın UYGULANMADIĞI çekmece parçaları (Tur 22-D, "pano yalan söylemez"): bu parçalar kayıt düzeyi ya da tüm
 * dönem hesaplardır (içgörü dizini, fiyat geçmişi, firma profili, cari bakiyenin yılı). Kapsam çipi bunları AÇIKÇA
 * "Tüm dönem" diye yazar — etiket ile sayı çelişmez. Liste sunucunun `basis.kapsam` / uç kapsamıyla eşleşir.
 * Tur 23-A: sipariş · ürün · tedarikçi içgörüleri kapsamla hesaplanır → çipte toptan 'içgörüler' YOK; kapsamın
 * uygulanmadığı tek tek içgörü satırları kendi notunu (i) taşır (sunucu kapsam_notu). Kalem ve firma içgörüsü hâlâ
 * tüm dönem (bu turun kapsamı dışında) → çipte kalır.
 */
const TUM_DONEM: Record<DrawerRef['kind'], { yil: string[]; firma: string[] }> = {
  siparis: { yil: [], firma: [] },
  kalem: { yil: ['içgörüler', 'fiyat dağılımı'], firma: ['içgörüler', 'fiyat dağılımı'] },
  // teklif bandı (tüm teklif geçmişi) ve tek kaynak (kendi penceresi) içgörüleri kapsamı uygulamaz (DENETİM-23 #4)
  urun: { yil: ['fiyat geçmişi', 'teklif bandı', 'tek kaynak'], firma: ['fiyat geçmişi', 'teklif bandı', 'tek kaynak'] },
  tedarikci: { yil: ['cari bakiye'], firma: [] },
  firma: { yil: ['içgörüler', 'profil'], firma: [] },
  karsilastir: { yil: [], firma: [] },
  // Tur 36-B: talep kayıt düzeyidir (bağlı teklif/sipariş tüm dönem) — sipariş çekmecesi gibi kapsam notu yok
  talep: { yil: [], firma: [] },
  tesis: { yil: [], firma: [] },
}
/** Tur 40 R2: tarih aralığını UYGULAMAYAN ürün çekmecesi parçaları — içgörü ucu aralık almaz (yıl/firmayla hesaplar;
 * aralıkta yıl yok → tüm dönem). Ürün detayı ve Siparişler sekmesi aralıkla hesaplar. */
const ARALIK_DISI: Partial<Record<DrawerRef['kind'], string[]>> = { urun: ['içgörüler'] }
/** Kapsam boşsa (tüm yıllar · tüm firmalar) not yok: her şey zaten tüm dönem. */
export function tumDonemParcalari(kind: DrawerRef['kind'], k: Kapsam): string[] {
  const t = TUM_DONEM[kind]
  const out = [...(k.yil !== null || k.aralik ? t.yil : []), ...(k.aralik ? (ARALIK_DISI[kind] ?? []) : []), ...(k.firma !== null ? t.firma : [])]
  return [...new Set(out)]
}

export function kapsamMetni(k: Kapsam, firmaAdi: (id: number) => string | null): string {
  const yil = k.aralik ? `Dönem: ${aralikMetni(k.aralik)}` : k.yil === null ? 'Tüm yıllar' : String(k.yil)
  const firma = k.firma === null ? 'Tüm firmalar' : (firmaAdi(k.firma) ?? `Firma #${k.firma}`)
  return `${yil} · ${firma}`
}

const TUR_ADI: Record<DrawerRef['kind'], string> = {
  siparis: 'Sipariş',
  tedarikci: 'Tedarikçi',
  urun: 'Ürün',
  kalem: 'Kalem',
  firma: 'Firma',
  karsilastir: 'Karşılaştır',
  talep: 'Talep',
  tesis: 'Tesis',
}
function yedekEtiket(ref: DrawerRef): string {
  return ref.kind === 'karsilastir' ? TUR_ADI.karsilastir : `${TUR_ADI[ref.kind]} #${ref.id}`
}

function bos(): YoneticiDurumu {
  return { meta: {}, cipler: [], zincirler: {}, odak: true, genislik: genislikOku(), sayfa: null, kokOnde: false }
}

/**
 * Tur 23-B: URL yığını (eskiden yeniye; `siralar[i]` = o çekmecenin açılış sırası) içinde sayfa çekmecesinin yeri.
 * Sayfa çekmecesinden SONRA açılan/öne alınan çekmeceler onun solunda (daha yeni) kalır.
 */
export function sayfaKatmanYeri(siralar: readonly number[], sayfaSira: number): number {
  let i = siralar.length
  while (i > 0 && siralar[i - 1]! > sayfaSira) i--
  return i
}

function yoneticiKur() {
  let d: YoneticiDurumu = bos()
  let sonZincir = 0
  let sonSira = 0
  /** son çizimde URL'de olup dock'ta duran (gizli) çekmeceler — URL'den düşerlerse kalıcı çipe döner */
  let sonGizli: Cip[] = []
  const dinleyiciler = new Set<() => void>()
  const yay = (yeni: YoneticiDurumu) => {
    d = yeni
    for (const f of dinleyiciler) f()
  }

  function cipYap(ref: DrawerRef, anahtar: string): Cip {
    const m = d.meta[anahtar]
    return { anahtar, ref, etiket: m?.etiket ?? yedekEtiket(ref), kapsam: m?.kapsam ?? { yil: null, firma: null }, zincir: m?.zincir ?? null }
  }
  function ciplereEkle(liste: Cip[], c: Cip): Cip[] {
    return [...liste.filter((x) => x.anahtar !== c.anahtar), c].slice(-DOCK_EN_COK)
  }

  return {
    abone(f: () => void) {
      dinleyiciler.add(f)
      return () => dinleyiciler.delete(f)
    },
    durum: () => d,

    /**
     * Yeni çekmece açılışı: kapsamı kaydeder; `ebeveyn` (çekmecenin içinden açıldıysa) ile aynı zincire girer.
     * Yeni zincir gerekip 2 zincir zaten açıksa EN ESKİ zincirin açık çekmeceleri `tahliye` olarak döner (çağıran
     * onları `cipEkle` ile dock'a koyar ve URL'den çıkarır). `acik` = açılıştan sonraki açık anahtarlar.
     */
    ac(anahtar: string, kapsam: Kapsam, ebeveyn: string | null, acik: readonly string[], kok = false): { zincir: number | null; tahliye: string[] } {
      const meta = { ...d.meta }
      const zincirler = { ...d.zincirler }
      let zincir: number | null = null
      let tahliye: string[] = []
      if (ebeveyn) {
        const pz = meta[ebeveyn]?.zincir ?? null
        if (pz !== null && zincirler[pz]) zincir = pz
        else {
          const aktif = [...new Set(acik.map((k) => meta[k]?.zincir).filter((z): z is number => z != null && !!zincirler[z]))].sort((a, b) => a - b)
          if (aktif.length >= ZINCIR_RENKLERI.length) {
            const eski = aktif[0]!
            tahliye = acik.filter((k) => meta[k]?.zincir === eski && k !== anahtar && k !== ebeveyn)
            aktif.shift()
          }
          const kullanilan = new Set(aktif.map((z) => zincirler[z]))
          const renk = ZINCIR_RENKLERI.find((r) => !kullanilan.has(r)) ?? ZINCIR_RENKLERI[0]!
          zincir = ++sonZincir
          zincirler[zincir] = renk
          meta[ebeveyn] = { ...(meta[ebeveyn] ?? { kapsam }), zincir }
        }
      }
      meta[anahtar] = { ...meta[anahtar], kapsam: meta[anahtar]?.kapsam ?? kapsam, zincir, sira: ++sonSira, kok }
      const cipler = d.cipler.filter((c) => c.anahtar !== anahtar)
      yay({ ...d, meta, zincirler, cipler, odak: true, kokOnde: false })
      return { zincir, tahliye }
    },

    /** URL'de olup kaydı olmayan (derin bağlantı) çekmeceye o anki sayfa kapsamını yazar. */
    eksikleriKaydet(anahtarlar: readonly string[], kapsamOf: Kapsam | ((anahtar: string) => Kapsam), konum?: string) {
      const eksik = anahtarlar.filter((k) => !d.meta[k])
      if (eksik.length === 0) return
      const meta = { ...d.meta }
      for (const k of eksik) {
        // Tur 40 R2: kapsam türe göre değişebilir (ürün çekmecesi Ürünler'in aralığını alır) → anahtar başına
        const kapsam = typeof kapsamOf === 'function' ? kapsamOf(k) : kapsamOf
        meta[k] = konum === undefined ? { kapsam, zincir: null } : { kapsam, zincir: null, konum }
      }
      yay({ ...d, meta })
    },

    etiketBildir(etiketler: Record<string, string>) {
      let degisti = false
      const meta = { ...d.meta }
      for (const [k, e] of Object.entries(etiketler)) {
        const m = meta[k]
        if (m && m.etiket !== e) {
          meta[k] = { ...m, etiket: e }
          degisti = true
        }
      }
      if (degisti) yay({ ...d, meta })
    },

    /**
     * Her çizimden sonra: `gizli` = URL'de olup sığmadığı için dock'ta duranlar; `acik` = URL'deki tüm anahtarlar.
     * Önceden gizli olup URL'den düşen (sayfa geçişi) kalıcı çipe döner; URL'ye geri gelen kalıcı çip silinir.
     */
    tasmaBildir(gizli: Cip[], acik: readonly string[]) {
      const acikSet = new Set(acik)
      let cipler = d.cipler.filter((c) => !acikSet.has(c.anahtar))
      for (const c of sonGizli) if (!acikSet.has(c.anahtar)) cipler = ciplereEkle(cipler, d.meta[c.anahtar] ? cipYap(c.ref, c.anahtar) : c)
      sonGizli = gizli
      if (cipler.length !== d.cipler.length || cipler.some((c, i) => c !== d.cipler[i])) yay({ ...d, cipler })
    },

    /** URL'den çıkarılan (en çok 4 sınırı / zincir tahliyesi) çekmeceyi kalıcı çipe koyar. */
    cipEkle(ref: DrawerRef, anahtar: string) {
      yay({ ...d, cipler: ciplereEkle(d.cipler, cipYap(ref, anahtar)) })
    },

    /** Çekmece ya da çip kullanıcı tarafından kapatıldı: iz bırakmaz. */
    unut(anahtar: string) {
      sonGizli = sonGizli.filter((c) => c.anahtar !== anahtar)
      const meta = { ...d.meta }
      delete meta[anahtar]
      yay({ ...d, meta, cipler: d.cipler.filter((c) => c.anahtar !== anahtar) })
    },

    /** Kalıcı çipten geri açılış: çipin kapsamı ve (hâlâ renkliyse) zinciri çekmeceye taşınır. */
    cipten(anahtar: string): Cip | null {
      const c = d.cipler.find((x) => x.anahtar === anahtar) ?? null
      if (!c) return null
      const zincir = c.zincir !== null && d.zincirler[c.zincir] ? c.zincir : null
      yay({ ...d, meta: { ...d.meta, [anahtar]: { kapsam: c.kapsam, zincir, etiket: c.etiket, sira: ++sonSira, kok: true } }, cipler: d.cipler.filter((x) => x.anahtar !== anahtar), odak: true, kokOnde: false })
      return c
    },

    /** Açık çekmece en yeniye taşındı (yeniden açılış / dock'tan geri alma): sırası güncellenir. */
    oneCek(anahtar: string) {
      const m = d.meta[anahtar]
      if (m) yay({ ...d, meta: { ...d.meta, [anahtar]: { ...m, sira: ++sonSira } }, odak: true })
    },

    /** Sayfa çekmecesi açıldı (anahtar değişti): en yeni katman olur. */
    sayfaAc(govde: SayfaCekmecesi) {
      yay({ ...d, sayfa: { govde, sira: ++sonSira }, odak: true })
    },
    /** Sayfa çekmecesinin içeriği her çizimde tazelenir (sırası değişmez). */
    sayfaGovde(govde: SayfaCekmecesi) {
      if (d.sayfa && d.sayfa.govde.anahtar === govde.anahtar && d.sayfa.govde !== govde) yay({ ...d, sayfa: { ...d.sayfa, govde } })
    },
    /** Tur 37-P: sayfa çekmecesinin ilk çizildiği adres girişi (bir kez yazılır). */
    sayfaKonumu(konum: string) {
      if (d.sayfa && d.sayfa.konum === undefined) yay({ ...d, sayfa: { ...d.sayfa, konum } })
    },
    sayfaKapat(anahtar: string) {
      if (d.sayfa?.govde.anahtar === anahtar) yay({ ...d, sayfa: null })
    },
    /** Dock'tan sayfa çekmecesini geri al: en yeni olur. */
    sayfaOneCek() {
      if (d.sayfa) yay({ ...d, sayfa: { ...d.sayfa, sira: ++sonSira }, odak: true })
    },

    /** "Sayfaya uy": YALNIZ çekmecenin kapsamı sayfanınkine çekilir (ters yön yok). */
    kapsamUydur(anahtar: string, kapsam: Kapsam) {
      const m = d.meta[anahtar]
      yay({ ...d, meta: { ...d.meta, [anahtar]: { zincir: null, ...m, kapsam } } })
    },

    /** Tur 37-P: dar pencerede görünür yuva — `true` kök, `false` ikinci yuva (adres değişmez). */
    kokOndeAyarla(kokOnde: boolean) {
      if (d.kokOnde !== kokOnde) yay({ ...d, kokOnde, odak: true })
    },

    /** Tur 37-P: adres yığınının kökü sayfa çekmecesi mi (yığındakilerin hepsi ikinci yuvanın geçmişi)? */
    sayfaKokMu(anahtarlar: readonly string[]): boolean {
      return kokDuzeni(anahtarlar.map((k) => d.meta[k]), d.sayfa?.sira ?? null, d.sayfa?.konum).kok === -1
    },

    odakAyarla(odak: boolean) {
      if (d.odak !== odak) yay({ ...d, odak })
    },

    /**
     * ORTAK genişlik (sürükleme / Genişlet-Daralt; Tur 37-E): sınırlanır (420…960), tarayıcıda hatırlanır (varsayılana
     * dönünce kayıt silinir). Açık tüm çekmeceler aynı değere geçer.
     */
    genislikAyarla(px: number) {
      const g = genislikSiniri(px)
      if (g === d.genislik) return
      genislikYaz(g)
      yay({ ...d, genislik: g })
    },

    /** Çıkış / oturum sonu: dock ve tüm kayıtlar silinir (ortak genişlik bir görünüm tercihidir, depodan yeniden okunur). */
    temizle() {
      sonGizli = []
      sonZincir = 0
      yay(bos())
    },
  }
}

export const yonetici = yoneticiKur()

/** Çekmecenin tuttuğu kapsam (gövdedeki dönemli sorgular sayfanınkini değil BUNU kullanır). */
export const CekmeceKapsami = createContext<Kapsam | null>(null)

export function useCekmeceYoneticisi(): YoneticiDurumu {
  return useSyncExternalStore(yonetici.abone, yonetici.durum, yonetici.durum)
}

/**
 * Sayfaya ait çekmeceyi (Tur 23-B) çekmece yüzeyine kaydeder: `null` = kapalı. Çizimi DrawerHost yapar (öteki
 * çekmecelerle aynı satırda, aynı yuva hesabıyla) — sayfa kendi `DrawerStack`'ini ÇİZMEZ.
 */
export function useSayfaCekmecesi(govde: SayfaCekmecesi | null): void {
  const anahtar = govde?.anahtar ?? null
  const son = useLatestRef(govde)
  useLayoutEffect(() => {
    if (anahtar === null) return
    const g = son.current
    if (g) yonetici.sayfaAc(g)
    return () => yonetici.sayfaKapat(anahtar)
  }, [anahtar, son])
  useLayoutEffect(() => {
    if (govde) yonetici.sayfaGovde(govde)
  })
}
function useLatestRef<T>(v: T): { current: T } {
  const r = useRef(v)
  useLayoutEffect(() => {
    r.current = v
  })
  return r
}
