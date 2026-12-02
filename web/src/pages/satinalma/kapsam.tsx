/**
 * Veri kapsamı (`/api/capabilities`) — Temel ilke 1 "ne kadar veri, o kadar çıktı".
 * Hangi analizin açık/kısmi/kapalı olduğu SUNUCUDA hesaplanır; burada yalnız okunur ve gösterilir.
 * Ekranlar kapalı analizi çizmez: `AnalysisLock` gereken alanı ve tek eylemi söyler.
 */
import type { ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { useApiGet } from '../../api/query'
import { useFilters, filterSearch } from '../../shell/filters'
import { LockedPanel, isNum } from '../../ui'

export type Obj = Record<string, unknown>
export const obj = (v: unknown): Obj | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Obj) : null)
export const arr = (v: unknown): Obj[] => (Array.isArray(v) ? v.map(obj).filter((x): x is Obj => x !== null) : [])
export const num = (v: unknown): number | null => (isNum(v) ? v : null)
export const str = (v: unknown): string | null => (typeof v === 'string' && v.trim() !== '' ? v : null)
export const bool = (v: unknown): boolean | null => (typeof v === 'boolean' ? v : null)

/** kapsam_disi: sütun kuralı bu kayıtları kullanıcıya göstermiyor — kapalı DEĞİL, içeri aktarma eylemi yok (Tur 5 F). */
export type CapStatus = 'acik' | 'kismi' | 'kapali' | 'kapsam_disi'
const status = (v: unknown): CapStatus | null => (v === 'acik' || v === 'kismi' || v === 'kapali' || v === 'kapsam_disi' ? v : null)
const kdNeden = (v: unknown): string | null => str(obj(v)?.neden)

export interface CapField {
  field: string
  label: string
  source: string | null
  base: string | null
  filled: number | null
  total: number | null
  pct: number | null
  status: CapStatus | null
  action: string | null
  kapsamDisi: string | null
}
export interface CapAnalysis {
  key: string
  title: string
  status: CapStatus
  thresholdPct: number | null
  requires: CapField[]
  action: string | null
  kapsamDisi: string | null
}
export interface RegistryField extends CapField {
  key: string | null
  entity: string | null
  distinct: number | null
  breakdownDim: string | null
}
export interface Caps {
  analyses: CapAnalysis[]
  summary: { acik: number | null; kismi: number | null; kapali: number | null; kapsamDisi: number | null }
  registry: RegistryField[]
  standard: CapField[]
  dims: { dim: string; title: string; source: string | null }[]
  bases: Record<string, { label: string | null; total: number | null; kapsamDisi: string | null }>
}

function parseField(r: Obj): CapField | null {
  const field = str(r.field)
  if (!field) return null
  return {
    field,
    label: str(r.label) ?? field,
    source: str(r.source),
    base: str(r.base),
    filled: num(r.filled),
    total: num(r.total),
    pct: num(r.pct),
    status: status(r.status),
    action: str(r.action),
    kapsamDisi: kdNeden(r.kapsam_disi),
  }
}

export function parseCaps(raw: unknown): Caps | null {
  const o = obj(raw)
  if (!o || !Array.isArray(o.analyses)) return null
  const analyses: CapAnalysis[] = []
  for (const a of arr(o.analyses)) {
    const key = str(a.key)
    const st = status(a.status)
    if (!key || !st) continue
    analyses.push({
      key,
      title: str(a.title) ?? key,
      status: st,
      thresholdPct: num(a.threshold_pct),
      requires: arr(a.requires).map(parseField).filter((f): f is CapField => f !== null),
      action: str(a.action),
      kapsamDisi: kdNeden(a.kapsam_disi),
    })
  }
  const s = obj(o.summary) ?? {}
  const b = obj(o.basis) ?? {}
  const bases: Caps['bases'] = {}
  for (const [k, v] of Object.entries(obj(b.bases) ?? {})) {
    const bo = obj(v)
    if (bo) bases[k] = { label: str(bo.label), total: num(bo.total), kapsamDisi: kdNeden(bo.kapsam_disi) }
  }
  return {
    analyses,
    summary: { acik: num(s.acik), kismi: num(s.kismi), kapali: num(s.kapali), kapsamDisi: num(s.kapsam_disi) },
    registry: arr(o.fields)
      .map((r) => {
        const f = parseField(r)
        return f ? { ...f, key: str(r.key), entity: str(r.entity), distinct: num(r.distinct_values), breakdownDim: str(r.breakdown_dim) } : null
      })
      .filter((f): f is RegistryField => f !== null),
    standard: arr(b.standard_fields).map(parseField).filter((f): f is CapField => f !== null),
    dims: arr(o.breakdown_dims)
      .map((d) => {
        const dim = str(d.dim)
        return dim ? { dim, title: str(d.title) ?? dim, source: str(d.source) } : null
      })
      .filter((d): d is Caps['dims'][number] => d !== null),
    bases,
  }
}

/** Filtredeki kapsam — tüm ekranlar aynı sorguyu paylaşır (tek istek, önbellekte). */
export function useCaps() {
  const { apiQuery } = useFilters()
  const q = useApiGet('/api/capabilities', { query: apiQuery })
  return { query: q, caps: q.data ? parseCaps(q.data) : null }
}

export function findAnalysis(caps: Caps | null, key: string): CapAnalysis | null {
  return caps?.analyses.find((a) => a.key === key) ?? null
}

/** Kapalı/kısmi alanların en darı — kilit metninde adı geçen alan. */
export function blockingField(a: CapAnalysis): CapField | null {
  const closed = a.requires.find((r) => r.status === 'kapali')
  if (closed) return closed
  const partial = a.requires.filter((r) => r.status === 'kismi').sort((x, y) => (x.pct ?? 0) - (y.pct ?? 0))
  return partial[0] ?? null
}

/** Veri kapsamı ekranına filtreyi koruyarak giden bağlantı. */
export function VeriKapsamiLink({ children }: { children: ReactNode }) {
  const { search } = useLocation()
  return (
    <Link className="dui-link" to={{ pathname: '/analizler/veri-kapsami', search: filterSearch(new URLSearchParams(search)) }}>
      {children}
    </Link>
  )
}

/**
 * Kapalı analiz yerine kilit. Analiz açık/kısmiyse ya da kapsam bilinmiyorsa `children` çizilir
 * (kısmi kapsamın yüzdesi çağıranın notunda yazılır). Kapsam ucu hata verirse analiz kilitlenmez —
 * kendi ucu zaten kendi dayanağını taşır.
 */
export function AnalysisLock({ caps, analysisKey, what, children }: { caps: Caps | null; analysisKey: string; what: ReactNode; children: ReactNode }) {
  const a = findAnalysis(caps, analysisKey)
  if (!a || a.status !== 'kapali') return <>{children}</>
  const f = blockingField(a)
  return (
    <LockedPanel need={<>{f?.label ?? 'gereken'} sütunu</>} action={<VeriKapsamiLink>Nasıl içeri aktarılır</VeriKapsamiLink>}>
      {what} {f?.action ? `${f.action}.` : ''}
    </LockedPanel>
  )
}
