import { Fragment } from 'react'
/**
 * Özet karar cümlesi ve dönem karşılaştırması — KURALLA üretilir, veride olmayan iddia yazılmaz.
 * Kural sırası (tasarım): en büyük değişim · en büyük pay · açık riskler.
 * Harcama değişimi NÖTR yazılır ("arttı/azaldı"): bütçe/hedef tanımlı değil (PUAN düzeltme 2).
 * Farklı risk türleri ASLA toplanmaz (PUAN düzeltme 1).
 */
import type { KpiCompare, SentencePart } from '../../ui'
import { fmtAmount, fmtInt, fmtPct, pctChange } from '../../ui'
import { useApiGetWithBasis } from '../../api/query'
import { compareState, dataYears } from '../../shell/FilterBar'
import { BUCKET, sumKnown, type FlowRow, type Kpis, type MonthPoint, type Risk } from './veri'

/** Şirket türü ekleri (büyük harfe çevrilip karşılaştırılır): ad bu eklerden ilkinde kesilir. */
const SIRKET_EKI = new Set(['SAN.', 'SAN', 'SANAYİ', 'TİC.', 'TİC', 'TİCARET', 'LTD.', 'LTD', 'LİMİTED', 'ŞTİ.', 'ŞTİ', 'ŞİRKETİ', 'A.Ş.', 'A.Ş', 'AŞ', 'ANONİM', 'VE', 'PAZ.', 'İTH.', 'İHR.'])

/**
 * Tur 94-E (Özet 1440: cümle 2 satırda "faturası gelmemiş,…" diye kesiliyordu): cümledeki ad şirket türü eklerinden arınır
 * ("X Makina Tic. A.Ş." → "X Makina"); tam ad ipucunda ve ayrıntıda kalır. Ek dışında kelime kalmazsa ad olduğu gibi.
 */
export function cumleAdi(ad: string): string {
  const k = ad.trim().split(/\s+/)
  const i = k.findIndex((w, j) => j > 0 && SIRKET_EKI.has(w.toLocaleUpperCase('tr')))
  return i > 0 ? k.slice(0, i).join(' ') : ad.trim()
}

// ── Karşılaştırma ───────────────────────────────────────────────────────────

export interface Pair {
  cur: number
  prev: number
}
export interface Comparison {
  spend: Pair | null
  orders: Pair | null
  otif: Pair | null
  lead: Pair | null
  /** karşılaştırma neden yok / neyle yapıldı */
  reason: string
  months: string[] // karşılaştırılan ay numaraları (MM)
  /** Tur 94-C B2: "Tüm dönemler" (yıl seçili değil) — önceki dönem kavramı yok; rozet ve cümle eki çizilmez */
  donemsiz?: boolean
}

/** Tur 94-C B2: tüm dönemlerde "önceki dönem: veri yok" rozeti gizlenir; dönem seçiliyken karşılaştırma aynen döner. */
export function donemsizKiyas(cmp: Pick<Comparison, 'donemsiz'>, c: KpiCompare): KpiCompare {
  return cmp.donemsiz && !c.available ? { ...c, gizli: true } : c
}

/** X1 (mesaj7): kayıtlarda önceki yıl hiç yoksa karşılaştırma KİLİTLİ — fark/gölge çizilmez. */
export const ONCEKI_YIL_YOK = 'Önceki yıl verisi yok'

/**
 * X1 (mesaj7): kabuk Karşılaştır çipiyle AYNI karar — kayıtlarda önceki yıl yoksa karşılaştırma kilitli. Aynı uç
 * (firma süzgeçli, yıl süzgeçsiz aylık eğilim) → önbellek paylaşılır. Önceki yılı gösteren her ekran bunu kullanır.
 */
export function useOncekiYilKilidi(yil: number | null, firma: number | null): { locked: boolean; text: string } {
  const q = useApiGetWithBasis('/api/analytics/monthly-trend', { query: { company_id: firma ?? undefined } })
  return compareState(yil, q.data ? dataYears(q.data.data) : null)
}

/**
 * X4 "aynı aylar" (tek kural): oranlar (OTIF, teslim süresi, medyan, karne) ay kırılımı vermediği için önceki yılla
 * YALNIZ iki yılın ay kümesi aynıysa kıyaslanır (7 ay × 7 ay; 7 ay × 12 ay kıyaslanmaz). Özet ve Performans bunu kullanır.
 */
export function ayniAylar(cur: MonthPoint[] | null, prev: MonthPoint[] | null): boolean {
  if (!cur || !prev || cur.length === 0) return false
  const mm = (p: MonthPoint) => p.month.slice(5)
  const curMonths = cur.map(mm)
  return curMonths.length === prev.length && prev.every((p) => curMonths.includes(mm(p)))
}
export const AYNI_AY_DEGIL = 'Önceki yılın ay kümesi bu yılınkinden farklı; oranlar yalnız aynı aylarla kıyaslanır.'

const NONE = (reason: string): Comparison => ({ spend: null, orders: null, otif: null, lead: null, reason, months: [] })

/**
 * Önceki dönem = seçili yılın bir öncesi, AYNI AYLAR (yarım yıl tam yılla kıyaslanmaz).
 * Oranlar (OTIF, teslim süresi) ay kırılımı vermediği için yalnız iki yılın ay kümesi aynıysa kıyaslanır.
 */
export function buildComparison(
  yil: number | null,
  cur: MonthPoint[] | null,
  prev: MonthPoint[] | null,
  curKpis: Kpis | null,
  prevKpis: Kpis | null,
  /** kabuk Karşılaştır çipiyle aynı karar (shell/FilterBar compareState) */
  kilitli = false,
): Comparison {
  if (kilitli) return { ...NONE(`${ONCEKI_YIL_YOK}; fark çizilmez.`), donemsiz: yil === null }
  if (yil === null) return { ...NONE('Karşılaştırma için yıl seçin.'), donemsiz: true }
  if (!cur || !prev) return NONE('Önceki dönem verisi alınamadı.')
  if (prev.length === 0) return NONE(`${yil - 1} için kayıt yok.`)
  const mm = (p: MonthPoint) => p.month.slice(5)
  const curMonths = cur.map(mm)
  const prevSame = prev.filter((p) => curMonths.includes(mm(p)))
  if (prevSame.length === 0) return NONE(`${yil - 1} yılında aynı aylarda kayıt yok.`)
  const pair = (a: (number | null)[], b: (number | null)[]): Pair | null => {
    const x = sumKnown(a)
    const y = sumKnown(b)
    return x === null || y === null || y === 0 ? null : { cur: x, prev: y }
  }
  const sameSet = ayniAylar(cur, prev)
  const ratio = (a: number | null | undefined, b: number | null | undefined): Pair | null =>
    sameSet && a !== null && a !== undefined && b !== null && b !== undefined ? { cur: a, prev: b } : null
  return {
    spend: pair(cur.map((p) => p.spend), prevSame.map((p) => p.spend)),
    orders: pair(cur.map((p) => p.orders), prevSame.map((p) => p.orders)),
    otif: ratio(curKpis?.otif, prevKpis?.otif),
    lead: ratio(curKpis?.leadTime, prevKpis?.leadTime),
    reason: `${yil - 1}, aynı aylar (onay tarihli kalemler)`,
    months: curMonths,
  }
}

// ── Pay ve risk özetleri ────────────────────────────────────────────────────

export interface TopShare {
  name: string
  spend: number
  total: number
  pct: number
}

/** En büyük tek tedarikçi payı. Sunucunun "Diğer" kovası ve adı olmayan tedarikçi aday değildir. */
export function topSupplierShare(rows: FlowRow[]): TopShare | null {
  const total = rows.reduce((a, r) => a + r.value, 0)
  if (!(total > 0)) return null
  const by = new Map<string, number>()
  for (const r of rows) {
    if (!r.supplier || r.supplier === BUCKET) continue
    by.set(r.supplier, (by.get(r.supplier) ?? 0) + r.value)
  }
  let best: TopShare | null = null
  for (const [name, spend] of by) {
    if (!best || spend > best.spend) best = { name, spend, total, pct: (spend / total) * 100 }
  }
  return best
}

export interface RiskTotal {
  total: number | null
  count: number | null
  /** liste sunucuda kesildi → toplam "en az" */
  truncated: boolean
}

export function lateInvoiceTotal(r: Risk): RiskTotal {
  const b = r.basis.li
  return {
    total: r.totals.li ?? sumKnown(r.lateInvoice.map((x) => x.amount)),
    count: b?.supplierGroups ?? r.lateInvoice.length,
    truncated: r.totals.li === null && !!b && b.supplierGroups !== null && b.returned !== null && b.supplierGroups > b.returned,
  }
}
export function oldOrdersTotal(r: Risk): RiskTotal {
  const b = r.basis.old
  return {
    total: r.totals.old ?? sumKnown(r.oldOrders.map((x) => x.amount)),
    count: b?.orderCount ?? r.oldOrders.length,
    truncated: r.totals.old === null && !!b && b.orderCount !== null && b.returned !== null && b.orderCount > b.returned,
  }
}
export function singleSourceTotal(r: Risk): RiskTotal {
  const b = r.basis.ss
  return {
    total: r.totals.ss ?? sumKnown(r.singleSource.map((x) => x.spend)),
    count: b?.groups ?? r.singleSource.length,
    truncated: r.totals.ss === null && !!b && b.groups !== null && b.returned !== null && b.groups > b.returned,
  }
}

// ── Karar cümlesi ───────────────────────────────────────────────────────────

export interface DecisionInput {
  yil: number | null
  kpis: Kpis | null
  comparison: Comparison
  flows: FlowRow[] | null
  risk: Risk | null
  /** firma/yıl filtresi uygulanmış mı (gecikmiş listesi filtre almaz) */
  filtered: boolean
}

function Detail({ rows, note }: { rows: [string, string][]; note?: string }) {
  return (
    <>
      <dl className="dui-kv">
        {rows.map(([k, v]) => (
          <Fragment key={k}>
            <dt>{k}</dt>
            <dd className="dui-num">{v}</dd>
          </Fragment>
        ))}
      </dl>
      {note && <span className="dui-basis__footer">{note}</span>}
    </>
  )
}

/** Cümle parçaları; harcama verisi yoksa BOŞ dizi (bileşen "veri yok" der, iddia kurulmaz). */
export function buildDecision(inp: DecisionInput): SentencePart[] {
  const { kpis, comparison: cmp } = inp
  const spendTxt = fmtAmount(kpis?.spend, 'TL')
  if (!kpis || kpis.spend === null || !spendTxt) return []

  const period = inp.yil ? `${inp.yil}` : 'Tüm dönemler'
  const parts: SentencePart[] = []
  const spendPart: SentencePart = {
    text: spendTxt,
    mono: true,
    title: `${spendTxt} harcama`,
    detail: (
      <Detail
        rows={[
          ['Dönem', period],
          ['Tutarı olan kalem', fmtInt(kpis.basis?.spend.n) ?? 'veri yok'],
          ['Tutarı boş kalem', fmtInt(kpis.basis?.spend.missingAmount) ?? 'veri yok'],
          ['Dövizli kalem', fmtInt(kpis.basis?.spend.nonTry) ?? 'veri yok'],
        ]}
        note="KDV hariç kalem tutarı × kalemin kendi kuru; tutarı boş kalem hesaba girmez (0 sayılmaz)."
      />
    ),
  }

  // 1) En büyük değişim — harcama (nötr)
  const ch = cmp.spend ? pctChange(cmp.spend.cur, cmp.spend.prev) : null
  if (ch !== null && cmp.spend) {
    const flat = Math.abs(ch) < 0.05
    parts.push('Harcama geçen döneme göre ')
    if (flat) {
      parts.push('değişmeden ')
    } else {
      parts.push({
        text: fmtPct(ch, { signed: true }) ?? '',
        mono: true,
        tone: 'notr',
        title: 'Değişim nasıl hesaplandı?',
        detail: (
          <Detail
            rows={[
              ['Bu dönem', fmtAmount(cmp.spend.cur, 'TL') ?? '—'],
              ['Önceki dönem', fmtAmount(cmp.spend.prev, 'TL') ?? '—'],
            ]}
            note={`Karşılaştırma: ${cmp.reason}. Bütçe/hedef tanımlı değil; artış iyi ya da kötü sayılmaz.`}
          />
        ),
      })
      parts.push(ch > 0 ? ' artarak ' : ' azalarak ')
    }
    parts.push(spendPart, ' oldu')
  } else {
    parts.push(`${period} harcaması `, spendPart)
    if (!cmp.donemsiz) parts.push(cmp.reason.startsWith(ONCEKI_YIL_YOK) ? ' (önceki yıl verisi yok)' : ' (önceki dönem: veri yok)')
  }

  // 2) En büyük pay
  const top = inp.flows ? topSupplierShare(inp.flows) : null
  if (top) {
    // Tur 94-E (Özet 1440: cümle 2 satırda "faturası gelmemiş,…" diye kesiliyordu): kısa söz, risk türleri sığar
    parts.push('; en büyük tedarikçi ', {
      text: cumleAdi(top.name),
      title: top.name,
      detail: (
        <Detail
          rows={[
            ['Tedarikçi harcaması', fmtAmount(top.spend, 'TL') ?? '—'],
            ['Akıştaki toplam', fmtAmount(top.total, 'TL') ?? '—'],
            ['Pay', fmtPct(top.pct) ?? '—'],
          ]}
          note="Pay, akış haritasına giren (tutarı pozitif) harcamaya göredir."
        />
      ),
    }, ' (', { text: fmtPct(top.pct) ?? '', mono: true, title: 'Pay', detail: <Detail rows={[['Pay', fmtPct(top.pct) ?? '—']]} /> }, ')')
  }
  parts.push('.')

  // 3) Açık riskler — türler ayrı, toplanmaz
  if (inp.risk) {
    const li = lateInvoiceTotal(inp.risk)
    const old = oldOrdersTotal(inp.risk)
    const risks: SentencePart[][] = []
    if (li.total !== null && li.total > 0) {
      const t = fmtAmount(li.total) ?? ''
      risks.push([
        li.truncated ? 'en az ' : '',
        { text: t, mono: true, tone: 'uyari', title: `${t} TL faturası gelmemiş`, detail: (
          <Detail
            rows={[
              ['Tedarikçi', fmtInt(li.count) ?? 'veri yok'],
              ...inp.risk.lateInvoice.slice(0, 3).map((x): [string, string] => [x.supplier ?? 'adı yok', fmtAmount(x.amount) ?? 'veri yok']),
            ]}
            note={`Açık tutar: stok girişi yapılmış, faturası "Hiç" olan kalemler.${li.truncated ? ' Liste ilk 10 tedarikçiyle sınırlı; toplam en az bu kadar.' : ''}`}
          />
        ) },
        ' faturasız',
      ])
    }
    if (old.total !== null && old.total > 0) {
      const t = fmtAmount(old.total) ?? ''
      risks.push([
        old.truncated ? 'en az ' : '',
        { text: t, mono: true, tone: 'tehlike', title: `${t} TL gecikmiş sipariş`, detail: (
          <Detail
            rows={[
              [`Sipariş (${inp.risk.basis.old?.thresholdDays != null ? `${fmtInt(inp.risk.basis.old.thresholdDays)}+ gün` : 'eşik bilinmiyor'})`, fmtInt(old.count) ?? 'veri yok'],
              ['En eski', `${fmtInt(inp.risk.basis.old?.oldestAge) ?? '—'} gün`],
            ]}
            note={`Açık tutar: onaydan veri tarihine göre ${inp.risk.basis.old?.thresholdDays != null ? `${fmtInt(inp.risk.basis.old.thresholdDays)}+ gün` : 'eşik (bilinmiyor)'} geçmiş, teslimi tamamlanmamış kalemler.${inp.risk.basis.old?.filterApplied === false ? ' Bu liste firma/yıl filtresi ALMAZ.' : ''}${old.truncated ? ' İlk 20 siparişle sınırlı; toplam en az bu kadar.' : ''}`}
          />
        ) },
        inp.filtered && inp.risk.basis.old?.filterApplied === false ? ' gecikmiş sipariş (filtreden bağımsız)' : ' gecikmiş sipariş',
      ])
    }
    if (risks.length > 0) {
      parts.push(' Açık risk: ')
      risks.forEach((r, i) => {
        if (i > 0) parts.push(', ')
        parts.push(...r)
      })
      parts.push('.')
    }
  }
  return parts
}
