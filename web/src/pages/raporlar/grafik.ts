/**
 * Rapor oluşturucu — grafik verisi (Tur 5 G2, tasarım mesaj7 rapor-olusturucu-1440-r2 "Grafik").
 * Saf işlev: sonuç + tanım + firma renk tablosu → çizilecek veri YA DA neden çizilmediği. Grafik yalan söylemez:
 *  - veri yok = "veri yok" (0 çizilmez) · tek nokta = grafik yerine değer ve neden
 *  - para ölçüsü yalnız TRY ekseninde (döviz sipariş günü kuruyla çevrilmiş); kur yok kalemler TRY toplamından
 *    hariç ve sayısı yazılır ("kur yok N") — farklı para birimi aynı eksene konmaz, ikili eksen yok
 *  - yığılmış % yalnız toplanabilir ölçüde ve negatif değersiz; çizgi ve ısı haritası yalnız zaman (ay) ekseninde,
 *    eksik ay boşluk olarak kalır (komşu aylar birleştirilmez)
 *  - firma boyutunda X7 firma renk tablosu (shell/firmaRenk), diğer boyutlarda sıra rengi
 */
import { isNum, fmtInt, fmtPct, pickSeries, seriesByRank, type HeatRow, type IconName, type LineSeries, type SeriesTone, type StackSegment } from '../../ui'
import { fmtHucre, fmtOlcu, type Grafik, type Olcu, type ParaBirimi, type Sonuc, type Tanim } from './veri'

export type GrafikSecim = Grafik | 'tablo'

export const GRAFIK_SECENEKLERI: { value: GrafikSecim; label: string; hint?: string; icon: IconName }[] = [
  { value: 'cubuk', label: 'Çubuk', hint: 'sıralı karşılaştırma', icon: 'chart-column' },
  { value: 'cizgi', label: 'Çizgi', hint: 'zaman · en çok 5 seri', icon: 'chart-line' },
  { value: 'yigilmis', label: 'Yığılmış %', hint: 'pay · en çok 6 dilim', icon: 'layers' },
  { value: 'isi', label: 'Isı haritası', hint: 'satır × ay değişimi', icon: 'grid-3x3' },
  { value: 'tablo', label: 'Yalnız tablo', icon: 'columns-3' },
]

export const CUBUK_EN_COK = 15
export const CIZGI_SERI_EN_COK = 5
/** 5 seri + "Diğer" */
export const DILIM_EN_COK = 6
export const ISI_SATIR_EN_COK = 20
const ZAMAN = 'ay'
const FIRMA = 'firma'
const BOS = '(boş)'

export interface Cubuk {
  key: string
  etiket: string
  deger: number | null
  ton?: SeriesTone
}
export interface PayRow {
  key: string
  label: string
  segments: StackSegment[]
  note?: string
}
export type GrafikGovde =
  | { tur: 'yok'; baslik: string; neden: string }
  | { tur: 'cubuk'; cubuklar: Cubuk[]; max: number }
  | { tur: 'cizgi'; x: string[]; seriler: LineSeries[] }
  | { tur: 'yigilmis'; tek: StackSegment[] | null; satirlar: PayRow[]; seriler: { key: string; label: string; tone: SeriesTone }[] }
  | { tur: 'isi'; sutunlar: string[]; satirlar: HeatRow[] }

export type GrafikVeri = GrafikGovde & {
  olcu: Olcu | null
  /** eksen/para/kapsam notu — ekranda ve baskıda grafiğin altında */
  notlar: string[]
}

const yok = (baslik: string, neden: string): GrafikGovde => ({ tur: 'yok', baslik, neden })

/** Grafik ölçüsü: sıralama bir ölçüyse o (tablo ile aynı sıra), değilse ilk ölçü. */
export function grafikOlcusu(s: Sonuc, t: Tanim): Olcu | null {
  const k = t.siralama.alan.startsWith('olcu:') ? t.siralama.alan.slice(5) : null
  return s.olculer.find((o) => o.key === k) ?? s.olculer[0] ?? null
}

/** Para notu: eksen TRY; döviz kur çevrimli; kur yok kalem sayısı (TRY toplamından hariç). */
export function paraNotu(olcu: Olcu, kurYok: number, pb: ParaBirimi[], birim: 'kalem' | 'teklif' | 'talep' = 'kalem'): string[] {
  if (olcu.bicim !== 'para') return []
  const doviz = pb.filter((p) => p.pb !== 'TL' && p.pb !== 'TRY').map((p) => p.pb)
  const kur = birim === 'teklif' ? 'bağlı siparişin kuruyla (kur kuralı)' : 'sipariş günü kuruyla'
  const out = [doviz.length ? `Eksen TL: ${doviz.join(', ')} ${kur} TL’ye çevrildi; farklı para birimi aynı eksene konmaz` : 'Eksen TL']
  if (kurYok > 0) out.push(`kur yok ${fmtInt(kurYok)} ${birim} — TL toplamından ve grafikten hariç`)
  if (birim === 'teklif') {
    const sup = pb.reduce((a, p) => a + (p.supheli ?? 0), 0)
    const bel = pb.reduce((a, p) => a + (p.belirsiz ?? 0), 0)
    if (sup + bel > 0) out.push(`10× şüpheli ${fmtInt(sup)} · 10× belirsiz ${fmtInt(bel)} teklif — TL toplamından ve grafikten hariç`)
  }
  return out
}

/** "YYYY-MM" ardışık ay listesi: eksik ay boşluk olarak eklenir (komşu aylar birleştirilmez). Ay biçimi değilse olduğu gibi. */
export function aySirasi(etiketler: string[]): { x: string[]; idx: (number | null)[] } {
  const ay = /^(\d{4})-(\d{2})$/
  const say = etiketler.map((e) => {
    const m = ay.exec(e)
    return m ? Number(m[1]) * 12 + Number(m[2]) - 1 : null
  })
  if (etiketler.length === 0 || say.some((v) => v === null)) return { x: etiketler, idx: etiketler.map((_, i) => i) }
  const n = say as number[]
  const lo = Math.min(...n)
  const hi = Math.max(...n)
  if (hi - lo > 240) return { x: etiketler, idx: etiketler.map((_, i) => i) }
  const x: string[] = []
  const idx: (number | null)[] = []
  for (let v = lo; v <= hi; v++) {
    x.push(`${Math.floor(v / 12)}-${String((v % 12) + 1).padStart(2, '0')}`)
    const i = n.indexOf(v)
    idx.push(i < 0 ? null : i)
  }
  return { x, idx }
}

/** Tablo kategorileri: gruplu raporda üst düzey gruplar, değilse satırlar (ad sütunu; kod sütunu varsa yanındaki ad). */
function kategoriler(s: Sonuc): { key: string; etiket: string; degerler: Record<string, number | null> }[] {
  if (s.gruplar.length) {
    return s.satirlar.flatMap((r, i) => (r.tur === 'grup' && r.seviye === 0 ? [{ key: `g${i}`, etiket: r.etiket, degerler: r.degerler }] : []))
  }
  const c0 = s.sutunlar[0]
  const c1 = s.sutunlar[1]
  const ad = c0 && c0.key.endsWith('_kodu') && c1 ? c1 : c0
  return s.satirlar.flatMap((r, i) => (r.tur === 'satir' ? [{ key: `s${i}`, etiket: ad ? fmtHucre(r.hucreler[ad.key], ad.tur) : '—', degerler: r.degerler }] : []))
}

function tonlar(etiketler: string[], firmaMi: boolean, firmaRenk: ReadonlyMap<string, SeriesTone>): Map<string, SeriesTone> {
  if (firmaMi) return pickSeries(etiketler, firmaRenk)
  return new Map(etiketler.map((e, i) => [e, seriesByRank(i)]))
}

export const payYaz = (v: number) => fmtPct(v) ?? '—'

function cubuk(s: Sonuc, t: Tanim, olcu: Olcu, firmaRenk: ReadonlyMap<string, SeriesTone>, notlar: string[]): GrafikGovde {
  const k = kategoriler(s).map((c) => ({ key: c.key, etiket: c.etiket, deger: c.degerler[olcu.key] ?? null }))
  const sayili = k.filter((c) => isNum(c.deger))
  if (sayili.length === 0) return yok('Grafikte gösterilecek değer yok', `${olcu.title}: hiçbir satırda veri yok — 0 çizilmez.`)
  if (sayili.length === 1) return yok('Tek değer — karşılaştırma yok', `${sayili[0]?.etiket}: ${fmtOlcu(sayili[0]?.deger, olcu.bicim)}. Tek değerden çubuk karşılaştırması çizilmez.`)
  const max = Math.max(...sayili.map((c) => c.deger as number))
  if (!(max > 0)) return yok('Pozitif değer yok', `${olcu.title} değerlerinin hiçbiri sıfırdan büyük değil; çubuk boyu anlamsız olur.`)
  const sirali = [...sayili].sort((a, b) => (b.deger as number) - (a.deger as number)).concat(k.filter((c) => !isNum(c.deger)))
  const gorunen = sirali.slice(0, CUBUK_EN_COK)
  const firmaMi = (s.gruplar[0]?.dim ?? t.taban) === FIRMA
  const ton = firmaMi ? tonlar(gorunen.map((c) => c.etiket), true, firmaRenk) : null
  const bos = k.length - sayili.length
  const neg = sayili.filter((c) => (c.deger as number) < 0).length
  if (sirali.length > CUBUK_EN_COK) notlar.push(`ilk ${CUBUK_EN_COK} gösterildi, kalan ${fmtInt(sirali.length - CUBUK_EN_COK)} satır tabloda`)
  if (bos) notlar.push(`${fmtInt(bos)} satırda veri yok (taralı, 0 değil)`)
  if (neg) notlar.push(`${fmtInt(neg)} negatif değer çubuk olarak çizilmez (değeri yazılı)`)
  return { tur: 'cubuk', max, cubuklar: gorunen.map((c) => ({ ...c, ton: ton?.get(c.etiket) })) }
}

/** Pivot zaman ekseni: '(boş)' sütun dışarıda, ay sırası boşluklu. */
function pivotZaman(s: Sonuc) {
  const p = s.pivot
  if (!p || p.sutunDim !== ZAMAN) return null
  const dolu = p.sutunlar.map((c, i) => ({ e: c.etiket, i })).filter((c) => c.e !== BOS)
  const a = aySirasi(dolu.map((c) => c.e))
  return { p, x: a.x, idx: a.idx.map((j) => (j === null ? null : (dolu[j]?.i ?? null))), bosVar: dolu.length < p.sutunlar.length }
}

function cizgi(s: Sonuc, olcu: Olcu, firmaRenk: ReadonlyMap<string, SeriesTone>, notlar: string[]): GrafikGovde {
  const pz = pivotZaman(s)
  let x: string[]
  let seriler: LineSeries[]
  if (pz) {
    const gorunen = pz.p.satirlar.slice(0, CIZGI_SERI_EN_COK)
    const ton = tonlar(gorunen.map((r) => r.etiket), pz.p.satirDim === FIRMA, firmaRenk)
    x = pz.x
    seriler = gorunen.map((r, i) => ({
      key: `p${i}`,
      label: r.etiket,
      tone: ton.get(r.etiket) ?? 'diger',
      values: pz.idx.map((j) => (j === null ? null : (r.hucreler[j] ?? null))),
    }))
    const gizli = pz.p.satirlar.length - gorunen.length + pz.p.kesilen
    if (gizli > 0) notlar.push(`en büyük ${CIZGI_SERI_EN_COK} seri gösterildi, kalan ${fmtInt(gizli)} seri tabloda`)
    if (pz.bosVar) notlar.push('tarihi boş kalemler çizgiye girmez (tabloda)')
  } else if (s.gruplar[0]?.dim === ZAMAN) {
    const g = s.satirlar.filter((r) => r.tur === 'grup' && r.seviye === 0 && r.etiket !== BOS)
    const a = aySirasi(g.map((r) => r.etiket))
    x = a.x
    seriler = [{ key: 'tek', label: olcu.title, tone: seriesByRank(0), values: a.idx.map((j) => (j === null ? null : (g[j]?.degerler[olcu.key] ?? null))) }]
    if (g.length < s.satirlar.filter((r) => r.tur === 'grup' && r.seviye === 0).length) notlar.push('tarihi boş kalemler çizgiye girmez (tabloda)')
  } else {
    return yok('Zaman ekseni yok', 'Çizgi yalnız zamanda çizilir: 1. ayırım ya da çapraz tablo sütunu olarak “Ay” seçin.')
  }
  const nokta = seriler.map((sr) => sr.values.filter(isNum).length)
  if (nokta.every((n) => n === 0)) return yok('Grafikte gösterilecek değer yok', 'Seçili aylarda hiç veri yok — 0 çizilmez.')
  if (x.length < 2 || nokta.every((n) => n < 2)) return yok('Tek zaman noktası — eğilim yok', 'Eğilim için en az iki ayda veri gerekir; tek noktadan çizgi çizilmez. Değer tabloda.')
  if (seriler.some((sr) => sr.values.some((v) => v === null))) notlar.push('boş ay = veri yok, çizgi o ayda kesilir (0’a inmez)')
  return { tur: 'cizgi', x, seriler }
}

function yigilmis(s: Sonuc, t: Tanim, olcu: Olcu, firmaRenk: ReadonlyMap<string, SeriesTone>, notlar: string[]): GrafikGovde {
  if (!olcu.additive) return yok('Pay çizilmez', `${olcu.title} toplanabilir değil (oran, ortalama ya da farklı sayım); yığılmış % yalnız toplanabilir sayıda anlamlıdır.`)
  const ilk = DILIM_EN_COK - 1
  const p = s.pivot
  if (p) {
    const seri = p.satirlar.slice(0, ilk)
    const digerVar = p.satirlar.length > ilk || p.kesilen > 0
    if (seri.length < 2 && !digerVar) return yok('Tek dilim — pay yok', `Tek satır her sütunda %100 olur; yığılmış % bilgi taşımaz.`)
    const ton = tonlar(seri.map((r) => r.etiket), p.satirDim === FIRMA, firmaRenk)
    const neg = p.satirlar.some((r) => r.hucreler.some((h) => isNum(h) && h < 0))
    if (neg) return yok('Negatif değer — pay çizilmez', 'Negatif değer (ör. iade) içeren kesitte pay hesaplanmaz; değerler tabloda.')
    const satirlar: PayRow[] = p.sutunlar.map((c, j) => {
      const segs: StackSegment[] = seri.map((r, i) => ({ key: `p${i}`, label: r.etiket, value: r.hucreler[j] ?? 0, tone: ton.get(r.etiket) ?? 'diger', title: `${r.etiket}: ${fmtOlcu(r.hucreler[j] ?? null, olcu.bicim)}` }))
      const ust = seri.reduce((a, r) => a + (r.hucreler[j] ?? 0), 0)
      const kalan = isNum(c.toplam) ? c.toplam - ust : 0
      if (digerVar && kalan > Math.abs(c.toplam ?? 0) * 1e-9) segs.push({ key: 'diger', label: 'Diğer', value: kalan, tone: 'diger', title: `Diğer: ${fmtOlcu(kalan, olcu.bicim)}` })
      return { key: `c${j}`, label: c.etiket, segments: isNum(c.toplam) && c.toplam > 0 ? segs : [], note: fmtOlcu(c.toplam, olcu.bicim) }
    })
    if (satirlar.every((r) => r.segments.length === 0)) return yok('Grafikte gösterilecek değer yok', `${olcu.title}: hiçbir kesitte veri yok — 0 çizilmez.`)
    notlar.push(`her satır ${p.sutunTitle.toLocaleLowerCase('tr-TR')} kesiti, parçalar ${p.satirTitle.toLocaleLowerCase('tr-TR')} payı; sağda kesit toplamı`)
    const seriler = seri.map((r, i) => ({ key: `p${i}`, label: r.etiket, tone: ton.get(r.etiket) ?? ('diger' as const) }))
    if (digerVar) seriler.push({ key: 'diger', label: `Diğer (${fmtInt(p.satirlar.length - seri.length + p.kesilen)})`, tone: 'diger' })
    return { tur: 'yigilmis', tek: null, satirlar, seriler }
  }
  const k = kategoriler(s).map((c) => ({ ...c, deger: c.degerler[olcu.key] ?? null }))
  const sayili = k.filter((c) => isNum(c.deger)).sort((a, b) => (b.deger as number) - (a.deger as number))
  if (sayili.some((c) => (c.deger as number) < 0)) return yok('Negatif değer — pay çizilmez', 'Negatif değer (ör. iade) içeren kesitte pay hesaplanmaz; değerler tabloda.')
  const pozitif = sayili.filter((c) => (c.deger as number) > 0)
  if (pozitif.length === 0) return yok('Grafikte gösterilecek değer yok', `${olcu.title}: hiçbir satırda veri yok — 0 çizilmez.`)
  if (pozitif.length === 1) return yok('Tek dilim — pay yok', `${pozitif[0]?.etiket} toplamın %100’ü; yığılmış % bilgi taşımaz.`)
  const ust = pozitif.slice(0, pozitif.length > DILIM_EN_COK ? ilk : DILIM_EN_COK)
  const kalan = pozitif.slice(ust.length)
  const firmaMi = (s.gruplar[0]?.dim ?? t.taban) === FIRMA
  const ton = tonlar(ust.map((c) => c.etiket), firmaMi, firmaRenk)
  const tek: StackSegment[] = ust.map((c) => ({ key: c.key, label: c.etiket, value: c.deger as number, tone: ton.get(c.etiket) ?? 'diger', title: `${c.etiket}: ${fmtOlcu(c.deger, olcu.bicim)}` }))
  if (kalan.length) {
    const v = kalan.reduce((a, c) => a + (c.deger as number), 0)
    tek.push({ key: 'diger', label: `Diğer (${fmtInt(kalan.length)})`, value: v, tone: 'diger', title: `Diğer ${fmtInt(kalan.length)} satır: ${fmtOlcu(v, olcu.bicim)}` })
  }
  const bos = k.length - sayili.length
  if (bos) notlar.push(`${fmtInt(bos)} satırda veri yok — paya girmez`)
  return { tur: 'yigilmis', tek, satirlar: [], seriler: [] }
}

function isi(s: Sonuc, notlar: string[]): GrafikGovde {
  const pz = pivotZaman(s)
  if (!pz) return yok('Isı haritası ay sütunu ister', 'Çapraz tablo ekleyin: satırda istediğiniz ayırım, sütunda “Ay”. Hücre = önceki aya göre değişim.')
  if (pz.x.length < 2) return yok('Tek ay — değişim yok', 'Değişim için en az iki ardışık ay gerekir.')
  const b = pz.p.deger.bicim
  const gorunen = pz.p.satirlar.slice(0, ISI_SATIR_EN_COK)
  const satirlar: HeatRow[] = gorunen.map((r, i) => {
    const cells: (number | null)[] = []
    const titles: string[] = []
    for (let j = 1; j < pz.x.length; j++) {
      const a = pz.idx[j - 1]
      const c = pz.idx[j]
      const once = a === null || a === undefined ? null : (r.hucreler[a] ?? null)
      const son = c === null || c === undefined ? null : (r.hucreler[c] ?? null)
      const v = isNum(once) && isNum(son) && once !== 0 ? ((son - once) / Math.abs(once)) * 100 : null
      cells.push(v)
      titles.push(`${r.etiket} · ${pz.x[j - 1]} → ${pz.x[j]}: ${fmtOlcu(once, b)} → ${fmtOlcu(son, b)}${v === null ? ' · değişim hesaplanamaz (veri yok ya da önceki ay 0)' : ''}`)
    }
    return { key: `p${i}`, label: r.etiket, cells, titles }
  })
  if (satirlar.every((r) => r.cells.every((v) => v === null))) return yok('Değişim hesaplanamadı', 'Ardışık iki ayda birlikte veri olan satır yok — 0 çizilmez.')
  notlar.push(`hücre = önceki aya göre değişim % (${pz.x[0]} taban); ±%2 nötr; taralı = veri yok ya da önceki ay yok (0 değil)`)
  const gizli = pz.p.satirlar.length - gorunen.length + pz.p.kesilen
  if (gizli > 0) notlar.push(`ilk ${ISI_SATIR_EN_COK} satır gösterildi, kalan ${fmtInt(gizli)} satır tabloda`)
  if (pz.bosVar) notlar.push('tarihi boş kalemler ısı haritasına girmez (tabloda)')
  return { tur: 'isi', sutunlar: pz.x.slice(1), satirlar }
}

/** Seçili grafik türü için çizilecek veri (ya da çizilmeme nedeni) + notlar. */
export function grafikVerisi(s: Sonuc, t: Tanim, tur: Grafik, firmaRenk: ReadonlyMap<string, SeriesTone>): GrafikVeri {
  const notlar: string[] = []
  const pivotKaynak = (tur === 'cizgi' && s.pivot?.sutunDim === ZAMAN) || tur === 'isi' || (tur === 'yigilmis' && s.pivot !== null)
  const olcu = pivotKaynak && s.pivot ? s.pivot.deger : grafikOlcusu(s, t)
  if (!olcu) return { ...yok('Sayı yok', 'Rapor bir sayı seçmeden grafik çizmez.'), olcu: null, notlar }
  let g: GrafikGovde
  if (tur === 'cubuk') g = cubuk(s, t, olcu, firmaRenk, notlar)
  else if (tur === 'cizgi') g = cizgi(s, olcu, firmaRenk, notlar)
  else if (tur === 'yigilmis') g = yigilmis(s, t, olcu, firmaRenk, notlar)
  else g = isi(s, notlar)
  const kurYok = pivotKaynak && s.pivot ? s.pivot.paraBirimleri.reduce((a, p) => a + p.kurYok, 0) : (typeof s.dayanak.kur_yok === 'number' ? s.dayanak.kur_yok : 0)
  const pb = pivotKaynak && s.pivot ? s.pivot.paraBirimleri : s.paraBirimleri
  // İsı haritası oran gösterir (para değil) ama kaynağı TRY toplamıdır: kur yok notu yine yazılır
  return { ...g, olcu, notlar: [...paraNotu(olcu, kurYok, pb, s.kayitBirimi), ...notlar] }
}
