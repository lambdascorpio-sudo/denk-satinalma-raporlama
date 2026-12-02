import { createContext, useCallback, useContext, useMemo } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router'
import { ayniSorgu, oncekiGiris } from '../shell/geriGecmis'
import { parsePositiveInt, parseYear } from '../shell/filters'
import { sayfaKapsamiOf, yonetici } from './cekmeceYoneticisi'

/**
 * Çekmece yığını URL'de yaşar: ?cekmece=siparis:123&cekmece=tedarikci:45
 * Her `cekmece` değeri bir katmandır; sonuncusu en üstte. Derin bağlantı ve geri tuşu çalışır.
 * Katmanın açık sekmesi üçüncü parçadadır: ?cekmece=siparis:123:surec (yoksa ilk sekme).
 * Tur 37-P: ilk giriş KÖK (sayfadan açılan), sonrakiler İKİNCİ YUVANIN geçmişi (görünen = sonuncusu). Sayfa çekmecesi
 * kökken (ör. teklif grubu) girişlerin hepsi ikinci yuvanın geçmişidir. Bkz. `kokDuzeni` (cekmeceYoneticisi).
 */
export const DRAWER_PARAM = 'cekmece'
export const DRAWER_KINDS = ['siparis', 'tedarikci', 'urun', 'kalem', 'firma', 'karsilastir', 'talep', 'tesis'] as const
export type DrawerKind = (typeof DRAWER_KINDS)[number]
/** Karşılaştır çekmecesinin kayıt türü (Tur 14C, mesaj12 R2). */
export const KARSILASTIR_HEDEFLER = ['urun', 'tedarikci', 'kalem', 'teklif'] as const
export type KarsilastirHedef = (typeof KARSILASTIR_HEDEFLER)[number]
export const KARSILASTIR_EN_AZ = 2
export const KARSILASTIR_EN_COK = 6
export interface DrawerRef {
  kind: DrawerKind
  /** kayıt kimliği; karşılaştırmada sütun sayısı */
  id: number
  /** açık sekme anahtarı (küçük harf); yoksa çekmecenin ilk sekmesi */
  tab?: string
  /** yalnız karşılaştırma: kayıt türü + sıralı sütun anahtarları (2–6) */
  hedef?: KarsilastirHedef
  anahtarlar?: string[]
}
/** kök + ikinci yuvanın geçmişi (en çok 5 giriş); aşınca geçmişin EN ESKİSİ düşer, kök korunur (Tur 37-P) */
export const MAX_DRAWER_DEPTH = 6

/**
 * Tur 37-P: bu ağacın altındaki açılışlar ÇEKMECENİN İÇİNDEN mi (DrawerHost katmanları ve teklif pop-up'ını sarar)?
 * `true` → açılan varlık ikinci yuvaya gider (kök değişmez); `false` (sayfa) → yeni KÖK.
 */
export const CekmeceIci = createContext<boolean>(false)

const REF_RE = /^(siparis|tedarikci|urun|kalem|firma|talep|tesis):(\d{1,9})(?::([a-z]{1,16}))?$/
// ?cekmece=karsilastir:urun:12,13,14[:sekme] — anahtarlar encodeURIComponent ile (teklif grubu anahtarı serbest metin taşır)
const CMP_RE = /^karsilastir:(urun|tedarikci|kalem|teklif):([^:]{1,2400})(?::([a-z]{1,16}))?$/

function parseKarsilastir(raw: string): DrawerRef | null {
  const m = CMP_RE.exec(raw)
  if (!m) return null
  const hedef = m[1] as KarsilastirHedef
  let anahtarlar: string[]
  try {
    anahtarlar = m[2]!.split(',').map((x) => decodeURIComponent(x))
  } catch {
    return null
  }
  anahtarlar = anahtarlar.filter((a, i) => a !== '' && anahtarlar.indexOf(a) === i)
  if (hedef !== 'teklif' && anahtarlar.some((a) => !/^\d{1,9}$/.test(a) || Number(a) <= 0)) return null
  if (anahtarlar.length < KARSILASTIR_EN_AZ || anahtarlar.length > KARSILASTIR_EN_COK) return null
  const ref: DrawerRef = { kind: 'karsilastir', id: anahtarlar.length, hedef, anahtarlar }
  return m[3] ? { ...ref, tab: m[3] } : ref
}

export function parseDrawerRef(raw: string): DrawerRef | null {
  if (raw.startsWith('karsilastir:')) return parseKarsilastir(raw)
  const m = REF_RE.exec(raw)
  if (!m) return null
  const id = Number(m[2])
  if (!(id > 0)) return null
  return m[3] ? { kind: m[1] as DrawerKind, id, tab: m[3] } : { kind: m[1] as DrawerKind, id }
}

/** Karşılaştır çekmecesi başvurusu (sıra = sütun sırası). */
export function karsilastirRef(hedef: KarsilastirHedef, anahtarlar: readonly (string | number)[], tab?: string): DrawerRef {
  const a = anahtarlar.map(String)
  return tab ? { kind: 'karsilastir', id: a.length, hedef, anahtarlar: a, tab } : { kind: 'karsilastir', id: a.length, hedef, anahtarlar: a }
}

function kimlikParcasi(ref: DrawerRef): string {
  if (ref.kind === 'karsilastir') return `${ref.hedef ?? 'urun'}:${(ref.anahtarlar ?? []).map(encodeURIComponent).join(',')}`
  return String(ref.id)
}

export function drawerRefToParam(ref: DrawerRef): string {
  return ref.tab ? `${ref.kind}:${kimlikParcasi(ref)}:${ref.tab}` : `${ref.kind}:${kimlikParcasi(ref)}`
}

/** Çekmecenin sekmesiz kimliği (çekmece yöneticisinin anahtarı): `urun:11`, `karsilastir:urun:1,2`. */
export function cekmeceAnahtari(ref: DrawerRef): string {
  return `${ref.kind}:${kimlikParcasi(ref)}`
}

/** Aynı kayıt mı (sekme hariç). */
export function sameDrawer(a: DrawerRef, b: DrawerRef): boolean {
  return a.kind === b.kind && kimlikParcasi(a) === kimlikParcasi(b)
}

/** Derinlik sınırı: kök (ilk giriş) HEP korunur; ikinci yuvanın geçmişinden en eskiler düşer. */
export function yiginKirp<T>(stack: readonly T[]): T[] {
  if (stack.length <= MAX_DRAWER_DEPTH) return [...stack]
  return [stack[0]!, ...stack.slice(-(MAX_DRAWER_DEPTH - 1))]
}

export function parseDrawerStack(sp: URLSearchParams): DrawerRef[] {
  return yiginKirp(
    sp
      .getAll(DRAWER_PARAM)
      .map(parseDrawerRef)
      .filter((r): r is DrawerRef => r !== null),
  )
}

function withStack(prev: URLSearchParams, stack: DrawerRef[]): URLSearchParams {
  const next = new URLSearchParams(prev)
  next.delete(DRAWER_PARAM)
  for (const r of yiginKirp(stack)) next.append(DRAWER_PARAM, drawerRefToParam(r))
  return next
}

export function useDrawerStack() {
  const [sp, setSp] = useSearchParams()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const icten = useContext(CekmeceIci)
  // Yığın yalnız çekmece parametresi değişince yeniden kurulur (firma/yıl değişimi katmanları yeniden bağlamaz).
  const key = JSON.stringify(sp.getAll(DRAWER_PARAM))
  const stack = useMemo(() => yiginKirp((JSON.parse(key) as string[]).map(parseDrawerRef).filter((r): r is DrawerRef => r !== null)), [key])

  /**
   * Tur 16C geçmiş kuralı (genel hâli): hedef yığın önceki geçmiş girişiyle AYNIYSA geri gidilir (yeni giriş eklenmez);
   * böylece kapatıp Geri'ye basan kapanmış çekmeceyi yeniden açmaz.
   */
  const yiginaGit = useCallback(
    (hedefYigin: DrawerRef[]) => {
      const onceki = oncekiGiris()
      const hedef = withStack(sp, hedefYigin)
      if (onceki && onceki.pathname === pathname && ayniSorgu(onceki.search, hedef.toString())) {
        navigate(-1)
        return
      }
      setSp((prev) => withStack(prev, hedefYigin))
    },
    [setSp, sp, navigate, pathname],
  )

  /**
   * Tur 37-P — KÖK SABİT (karar 2026-10-03). `cocuk` = çekmecenin İÇİNDEN açılış: `ebeveyn` verildiyse, ağaç
   * `CekmeceIci` içindeyse ya da açıkça `cocuk: true`. Aksi hâlde SAYFADAN açılış.
   *  - Sayfadan: yeni KÖK — adres yığını yalnız bu çekmece olur (ikinci yuva kapanır). Aynı kök zaten açıksa yerinde kalır.
   *  - İçten: İKİNCİ YUVA — kökten sonra eklenir (yuvanın geçmişi); kök değişmez, kopyası açılmaz. Geçmişte varsa en sona
   *    taşınır. En çok MAX_DRAWER_DEPTH; aşınca geçmişin en eskisi düşer. Dock'a itme YOK (en çok 2 çekmece).
   * `stack` eski çağrılarla uyum için kabul edilir, etkisi yoktur.
   */
  const open = useCallback(
    (ref: DrawerRef, opts?: { stack?: boolean; ebeveyn?: DrawerRef; cocuk?: boolean }) => {
      const cocuk = opts?.cocuk ?? (!!opts?.ebeveyn || icten)
      setSp((prev) => {
        const cur = parseDrawerStack(prev)
        const anahtarlar = cur.map(cekmeceAnahtari)
        const sayfaKok = yonetici.sayfaKokMu(anahtarlar)
        // Tur 40 R2: ürün çekmecesi Ürünler'in tarih aralığını da alır (sayfaKapsamiOf); başka tür/sayfa yalnız yıl + firma
        const kapsam = sayfaKapsamiOf(ref.kind, pathname, prev, parseYear(prev.get('yil')), parsePositiveInt(prev.get('firma')))
        const sekmeli = (var_: DrawerRef) => (ref.tab ? { ...var_, tab: ref.tab } : var_)
        if (!cocuk) {
          const kok = cur[0]
          if (!sayfaKok && kok && sameDrawer(kok, ref)) {
            yonetici.oneCek(cekmeceAnahtari(kok))
            yonetici.odakAyarla(true)
            return ref.tab && kok.tab !== ref.tab ? withStack(prev, [sekmeli(kok), ...cur.slice(1)]) : prev
          }
          for (const k of anahtarlar) yonetici.unut(k)
          yonetici.ac(cekmeceAnahtari(ref), kapsam, null, [cekmeceAnahtari(ref)], true)
          return withStack(prev, [ref])
        }
        const kokParca = sayfaKok ? [] : cur.slice(0, 1)
        let gecmis = sayfaKok ? cur : cur.slice(1)
        const kok = kokParca[0]
        if (kok && sameDrawer(kok, ref)) {
          // kökün kendisine bağlantı: kök zaten açık, ikinci yuvaya kopyası açılmaz
          yonetici.odakAyarla(true)
          return prev
        }
        const son = gecmis.at(-1)
        if (son && sameDrawer(son, ref)) {
          yonetici.oneCek(cekmeceAnahtari(son))
          yonetici.odakAyarla(true)
          return ref.tab && son.tab !== ref.tab ? withStack(prev, [...kokParca, ...gecmis.slice(0, -1), sekmeli(son)]) : prev
        }
        const onceki = gecmis.find((r) => sameDrawer(r, ref))
        gecmis = gecmis.filter((r) => !sameDrawer(r, ref))
        const next = [...kokParca, ...gecmis, onceki ? sekmeli(onceki) : ref]
        yonetici.ac(cekmeceAnahtari(ref), kapsam, opts?.ebeveyn ? cekmeceAnahtari(opts.ebeveyn) : null, next.map(cekmeceAnahtari), !sayfaKok && cur.length === 0)
        const kirpik = yiginKirp(next)
        for (const r of next) if (!kirpik.includes(r)) yonetici.unut(cekmeceAnahtari(r))
        return withStack(prev, kirpik)
      })
    },
    [setSp, icten, pathname],
  )

  /** Tur 37-P: KÖK kapanır, ikinci yuva da (asıl analiz yolu biter). Sayfa çekmecesi kökken yığının tamamı. */
  const kokuKapat = useCallback(() => {
    for (const r of parseDrawerStack(sp)) yonetici.unut(cekmeceAnahtari(r))
    yiginaGit([])
  }, [sp, yiginaGit])

  /** Tur 37-P: İKİNCİ YUVA (geçmişiyle) kapanır, kök kalır. `sayfaKok`: adres yığınında kök yok. */
  const ikinciyiKapat = useCallback(
    (sayfaKok: boolean) => {
      const cur = parseDrawerStack(sp)
      const kalan = sayfaKok ? [] : cur.slice(0, 1)
      for (const r of cur.slice(kalan.length)) yonetici.unut(cekmeceAnahtari(r))
      yiginaGit(kalan)
    },
    [sp, yiginaGit],
  )

  /** i. çekmeceyi kapatır (en yeniyse Tur 16C geçmiş kuralıyla). */
  const closeAt = useCallback(
    (index: number) => {
      const cur = parseDrawerStack(sp)
      const at = cur[index]
      if (!at) return
      yonetici.unut(cekmeceAnahtari(at))
      if (index === cur.length - 1) {
        const onceki = oncekiGiris()
        const hedef = withStack(sp, cur.slice(0, -1))
        if (onceki && onceki.pathname === pathname && ayniSorgu(onceki.search, hedef.toString())) {
          navigate(-1)
          return
        }
      }
      setSp((prev) => withStack(prev, parseDrawerStack(prev).filter((r) => !sameDrawer(r, at))))
    },
    [setSp, sp, navigate, pathname],
  )

  /** i. çekmeceyi en yeniye (sayfanın yanına) taşır — dock çipinden geri açma. */
  const oneAl = useCallback(
    (index: number) => {
      yonetici.odakAyarla(true)
      const secili = parseDrawerStack(sp)[index]
      if (secili) yonetici.oneCek(cekmeceAnahtari(secili))
      setSp((prev) => {
        const cur = parseDrawerStack(prev)
        const at = cur[index]
        if (!at || index === cur.length - 1) return prev
        return withStack(prev, [...cur.slice(0, index), ...cur.slice(index + 1), at])
      })
    },
    [setSp, sp],
  )

  /** Kalıcı çipten (URL'de olmayan) geri aç: çipin kapsamıyla yeni KÖK olur. */
  const ciptenAc = useCallback(
    (anahtar: string) => {
      const c = yonetici.cipten(anahtar)
      if (!c) return
      // Tur 37-P: dock çipi sayfa düzeyindedir, geri açılan çekmece yeni KÖK olur (ikinci yuva kapanır)
      setSp((prev) => {
        for (const r of parseDrawerStack(prev)) if (!sameDrawer(r, c.ref)) yonetici.unut(cekmeceAnahtari(r))
        return withStack(prev, [c.ref])
      })
    },
    [setSp],
  )

  /**
   * Tur 16C: üst katmanı kapatmak, önceki geçmiş girişi tam da "bu katman yokken"ki adresse GERİ gider (yeni giriş
   * eklemez). Böylece çekmeceyi kapatıp Geri'ye basan kapanmış çekmeceyi yeniden açmaz, bir önceki ekrana döner.
   */
  const closeTop = useCallback(() => {
    const cur = parseDrawerStack(sp)
    const ust = cur.at(-1)
    if (ust) yonetici.unut(cekmeceAnahtari(ust))
    yiginaGit(cur.slice(0, -1))
  }, [sp, yiginaGit])

  /** i. katmanın sekmesini değiştirir (URL'e yazılır; geri tuşu sekmeler arasında gezmez → replace). */
  const setTab = useCallback(
    (index: number, tab: string) => {
      setSp(
        (prev) => {
          const cur = parseDrawerStack(prev)
          const at = cur[index]
          if (!at || at.tab === tab) return prev
          return withStack(prev, cur.map((r, i) => (i === index ? { ...r, tab } : r)))
        },
        { replace: true },
      )
    },
    [setSp],
  )

  /** i. seviyeye in: üstündeki katmanlar kapanır. */
  const goTo = useCallback(
    (index: number) => {
      setSp((prev) => withStack(prev, parseDrawerStack(prev).slice(0, index + 1)))
    },
    [setSp],
  )

  /** i. katmanı başka bir başvuruyla değiştirir (ör. karşılaştırmadan sütun çıkarma); üstündekiler korunur. */
  const replaceAt = useCallback(
    (index: number, ref: DrawerRef) => {
      setSp((prev) => {
        const cur = parseDrawerStack(prev)
        if (!cur[index]) return prev
        return withStack(prev, cur.map((r, i) => (i === index ? ref : r)))
      })
    },
    [setSp],
  )

  const closeAll = useCallback(() => {
    setSp((prev) => withStack(prev, []))
  }, [setSp])

  /** Tur 37-P: verilen anahtarlı girişleri sessizce çıkarır (sayfa çekmecesinden önce açılmış bayat yığın). */
  const closeMany = useCallback(
    (anahtarlar: readonly string[]) => {
      for (const k of anahtarlar) yonetici.unut(k)
      setSp((prev) => withStack(prev, parseDrawerStack(prev).filter((r) => !anahtarlar.includes(cekmeceAnahtari(r)))), { replace: true })
    },
    [setSp],
  )

  return { stack, open, closeTop, closeAt, oneAl, ciptenAc, closeAll, setTab, goTo, replaceAt, kokuKapat, ikinciyiKapat, closeMany }
}
