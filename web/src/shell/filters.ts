import { useCallback, useContext, useMemo } from 'react'
import { useLocation, useSearchParams } from 'react-router'
import { useApiGet } from '../api/query'
import { MeContext } from '../auth/MeContext'
import { formatF, readSuzgecler, type AlanSecimi } from './suzgec'

/** Süzgeç dilindeki tesis alanı (`/api/filters/fields`, kapı kapalıyken listede yok). */
export const TESIS_ALANI = 'tesis'

/**
 * Global filtre durumu URL'de yaşar: ?firma=3&yil=2026&f=evrak_tipi:PO002 — derin bağlantı ve geri tuşu çalışır.
 * Geçersiz değer (harf, negatif, uç yıl) sessizce "filtre yok" sayılır; API'ye gitmez.
 * Alan süzgeçleri (`f`, tekrarlanabilir): biçimi bozuk ya da bu kullanıcının kapsamında OLMAYAN alan API'ye
 * gitmez (sunucu 400 verirdi); çubukta çizgili çip olarak kalır ("uygulanmadı").
 * Tesis (Tur 77): firma ile aynı seviyede süzgeç, ama adresi `f=tesis:<tesis_id>`: `f` taşınan her yolda (sayfa geçişi,
 * kayıtlı görünüm, paylaşılan bağlantı) kendiliğinden gider. Kimlikle süzülür; çıplak kod iki firmada iki ayrı tesistir.
 */
export const FILTER_KEYS = ['firma', 'yil'] as const
export type FilterKey = (typeof FILTER_KEYS)[number]

export function parsePositiveInt(v: string | null): number | null {
  if (!v || !/^\d{1,9}$/.test(v)) return null
  const n = Number(v)
  return n > 0 ? n : null
}

export function parseYear(v: string | null): number | null {
  if (!v || !/^\d{4}$/.test(v)) return null
  const n = Number(v)
  return n >= 2000 && n <= 2100 ? n : null
}

/**
 * Tur 83-G: önceki yıl kıyas isteği = ekranın sorgusu, yalnız yıl bir eksik. Alan süzgeci (`f`) DA gider: süzgeçli bu
 * yıl süzgeçsiz geçen yılla kıyaslanmaz (pano yalan söylemez). Yıl yoksa kıyas isteği zaten kapalıdır (year undefined).
 */
export function oncekiYilSorgusu<T extends { year?: number | undefined }>(q: T): T {
  return { ...q, year: q.year ? q.year - 1 : undefined }
}

/** Sayfalar arası gezinirken korunacak sorgu parçası (çekmece gibi sayfaya özel durum düşer). */
export function filterSearch(sp: URLSearchParams): string {
  const out = new URLSearchParams()
  for (const k of FILTER_KEYS) {
    const v = sp.get(k)
    if (v) out.set(k, v)
  }
  for (const f of sp.getAll('f')) out.append('f', f)
  const s = out.toString()
  return s ? `?${s}` : ''
}

/**
 * Tur 46-B (Mesaj 34 karar 13): ekranın UYGULAYAMADIĞI alan süzgeçleri — çip kesikli + üstü çizili kalır, API'ye
 * gitmez, sayfa onsuz hesaplanır. Teklifler: teklif kalemi sipariş kalemine eşlenmiyor → kalem düzeyi Tutar yok sayılır.
 */
export const UYGULANAMAZ: Readonly<Record<string, readonly string[]>> = { teklifler: ['tutar'] }

export interface TesisSecenegi {
  id: number
  companyId: number | null
  /** sunucunun hazır etiketi (`01 / 02 - Ad`); arayüz yeniden kurmaz */
  etiket: string
  /** kapsamdaki kalem sayısı; sunucu vermediyse null (0 değil) */
  kalem: number | null
}

/** `/api/analytics/tesisler` gövdesi: `basis.boyut_acik` false ya da okunamaz gövde → kapalı, liste boş. */
export function parseTesisler(raw: unknown): { acik: boolean; tesisler: TesisSecenegi[] } {
  const o = raw && typeof raw === 'object' ? (raw as { tesisler?: unknown; basis?: { boyut_acik?: unknown } }) : {}
  if (o.basis?.boyut_acik !== true || !Array.isArray(o.tesisler)) return { acik: false, tesisler: [] }
  const tesisler: TesisSecenegi[] = []
  for (const r of o.tesisler as Record<string, unknown>[]) {
    if (!r || typeof r !== 'object' || typeof r.tesis_id !== 'number' || typeof r.tesis !== 'string' || !r.tesis) continue
    tesisler.push({
      id: r.tesis_id,
      companyId: typeof r.company_id === 'number' ? r.company_id : null,
      etiket: r.tesis,
      kalem: typeof r.item_count === 'number' ? r.item_count : null,
    })
  }
  return { acik: true, tesisler }
}

/** Seçicinin yazdığı biçim: koşulsuz, tek kimlikli tesis süzgeci. Çok değerli ya da koşullu seçim genel alan çipi kalır. */
export function tesisSecimi(secimler: readonly AlanSecimi[]): { secim: AlanSecimi; id: number } | null {
  for (const s of secimler) {
    if (s.alan !== TESIS_ALANI || s.op || s.bos || s.degerler.length !== 1) continue
    const id = parsePositiveInt(s.degerler[0] ?? null)
    if (id !== null) return { secim: s, id }
  }
  return null
}

/** Adresin tesis süzgecini yazar (`id` null: kaldırır). Diğer `f` girdileri, okunamayanlar dahil, olduğu gibi kalır. */
export function tesisYaz(sp: URLSearchParams, id: number | null): URLSearchParams {
  const next = new URLSearchParams(sp)
  const kalan = next.getAll('f').filter((x) => readSuzgecler([x]).secimler[0]?.alan !== TESIS_ALANI)
  next.delete('f')
  for (const x of kalan) next.append('f', x)
  if (id !== null) next.append('f', formatF({ alan: TESIS_ALANI, degerler: [String(id)], bos: false }))
  next.delete('sayfa')
  return next
}

/** Tesis seçicisinin listesi: firma seçiliyse yalnız o firmanın tesisleri (sunucu daraltır). */
export function useTesisListesi(firma: number | null, yil: number | null, enabled: boolean) {
  const q = useApiGet('/api/analytics/tesisler', { query: { company_id: firma ?? undefined, year: yil ?? undefined } }, { enabled })
  const veri = useMemo(() => parseTesisler(q.data), [q.data])
  return { ...veri, yuklendi: q.isSuccess, bekliyor: enabled && q.isPending, hata: q.isError }
}

/**
 * Tesis kapısı açık mı (`boyut_acik`). Sunucu kataloğundan gelmeyen tablolar için: kapalıysa ya da uç okunamıyorsa sütun
 * hiç çizilmez, tablo bugünkü gibi kalır. Katalog tablolarında kapı katalogdadır (kapalıyken `tesis` sütunu yok).
 */
export function useTesisKapisi(enabled = true): boolean {
  const q = useApiGet('/api/analytics/tesisler', undefined, { enabled })
  return useMemo(() => parseTesisler(q.data).acik, [q.data])
}

export function useFilters() {
  const [sp, setSp] = useSearchParams()
  const ekran = useLocation().pathname.split('/').filter(Boolean)[0] ?? ''
  const firma = parsePositiveInt(sp.get('firma'))
  const yil = parseYear(sp.get('yil'))
  const fRaw = sp.getAll('f')
  const fKey = JSON.stringify(fRaw)
  // Alan geçerliliği yalnız süzgeç varken sorulur (süzgeçsiz ekranda ek istek yok). Liste gelene kadar
  // biçimi sağlam süzgeçler gönderilir; sunucu yine doğrular.
  const alanlarQ = useApiGet('/api/filters/fields', { query: { company_id: firma ?? undefined, year: yil ?? undefined } }, { enabled: fRaw.length > 0 })
  const bilinen = useMemo(() => {
    const d = alanlarQ.data as { fields?: { field: string }[]; hidden_empty?: { field: string }[] } | undefined
    if (!d || !Array.isArray(d.fields)) return null
    return new Set([...d.fields, ...(Array.isArray(d.hidden_empty) ? d.hidden_empty : [])].map((x) => x.field))
  }, [alanlarQ.data])
  // Tur 47-O: kişi izni olmayan kullanıcıya sunucu Satınalmacı alanını alan listesinde vermez (varlığı sızmasın), ama
  // KENDİ adlarıyla kurulmuş "Benim verilerim" süzgecini kabul eder (filters.py kişi kapısı muafiyeti). Bu seçim
  // alan listesinde olmasa da uygulanabilir sayılır — yoksa çip görünür ama API'ye gitmez (sessiz "süzülmedi").
  const me = useContext(MeContext)
  const adlarKey = JSON.stringify(me?.satinalmaciAdlari ?? [])
  const suzgec = useMemo(() => {
    const { secimler, bozuk } = readSuzgecler(JSON.parse(fKey) as string[])
    const adlar = JSON.parse(adlarKey) as string[]
    const kendiAdi = (s: AlanSecimi) =>
      adlar.length > 0 && s.alan === 'satinalmaci' && !s.op && !s.bos &&
      s.degerler.length === adlar.length && s.degerler.every((d) => adlar.includes(d))
    const uygulanir = (s: AlanSecimi) => !bilinen || bilinen.has(s.alan) || kendiAdi(s)
    const gecerli = secimler.filter(uygulanir)
    const uygulanmayan = secimler.filter((s) => !uygulanir(s))
    const disari = UYGULANAMAZ[ekran] ?? []
    const uygulanamaz = gecerli.filter((s) => disari.includes(s.alan))
    const giden = gecerli.filter((s) => !disari.includes(s.alan))
    return { secimler, gecerli, uygulanmayan, uygulanamaz, giden, bozuk, f: giden.map(formatF) }
  }, [fKey, bilinen, ekran, adlarKey])

  const setFilter = useCallback(
    (key: FilterKey, value: number | null) => {
      setSp((prev) => {
        const next = new URLSearchParams(prev)
        if (value === null) next.delete(key)
        else next.set(key, String(value))
        next.delete('sayfa') // filtre değişince sayfalama başa döner
        return next
      })
    },
    [setSp],
  )

  /**
   * Tur 77: firma değişince tesis süzgeci AYNI adres yazımında düşer; başka firmanın tesisiyle istek gitmez, efekt beklenmez.
   * `tesisKalsin`: yalnız tesisin yeni kapsamda geçerli olduğu biliniyorsa (tesisin kendi firması seçildi, ya da sayım tesis
   * süzgeciyle yapıldı: "Firma süzgecini kaldır · N sipariş").
   */
  const setFirma = useCallback(
    (value: number | null, opt?: { tesisKalsin?: boolean }) => {
      setSp((prev) => {
        const degisti = prev.get('firma') !== (value === null ? null : String(value))
        const next = degisti && !opt?.tesisKalsin ? tesisYaz(prev, null) : new URLSearchParams(prev)
        if (value === null) next.delete('firma')
        else next.set('firma', String(value))
        next.delete('sayfa')
        return next
      })
    },
    [setSp],
  )
  const setTesis = useCallback(
    (value: number | null, opt?: { replace?: boolean }) => {
      setSp((prev) => tesisYaz(prev, value), opt?.replace ? { replace: true } : undefined)
    },
    [setSp],
  )
  const tesis = useMemo(() => tesisSecimi(suzgec.secimler), [suzgec.secimler])

  /** FastAPI veri uçlarının ortak sorgu parametreleri (alan süzgeçleri dahil — tüm uçlar po_filter'dan geçer). */
  const apiQuery = useMemo(
    () => ({ company_id: firma ?? undefined, year: yil ?? undefined, f: suzgec.f.length ? suzgec.f : undefined }),
    [firma, yil, suzgec.f],
  )

  return {
    firma,
    yil,
    /** seçili tesis kimliği (`f=tesis:<id>`); çok değerli / koşullu tesis süzgecinde null, o seçim genel çiptir */
    tesis: tesis?.id ?? null,
    setFirma,
    setTesis,
    setYil: (v: number | null) => setFilter('yil', v),
    apiQuery,
    /** alan süzgeçleri: tümü, alanı bilinen, kapsam dışı (çizgili), bu ekranda uygulanamaz (kesikli), API'ye giden
     *  (`giden` = `f`), biçimi bozuk */
    suzgec,
  }
}
