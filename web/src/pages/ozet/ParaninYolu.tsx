import { useMemo, useState } from 'react'
import {
  Card,
  FlowMap,
  Icon,
  NoticeCard,
  Segmented,
  SeriesLegend,
  Skeleton,
  StatusBadge,
  fmtAmount,
  fmtOne,
  pickSeries,
  type FlowLink,
  type FlowMarker,
  type FlowNode,
  type SeriesTone,
  EmptyState,
} from '../../ui'
import { errorText } from '../../components/ErrorBox'
import { TESIS_ATANMAMIS, tesisMetni } from '../satinalma/tabloFiltreBag'
import { BUCKET, hasCategoryData, type FlowBasis, type FlowRow, type Risk } from './veri'

export type MiddleMode = 'kategori' | 'siparis-tipi' | 'gizle'

/** Orta sütun varsayılanı: kategori verisi yoksa GİZLE (tasarımın yedek kuralı). */
export function defaultMiddle(rows: FlowRow[], basis: FlowBasis | null): MiddleMode {
  return hasCategoryData(rows, basis) ? 'kategori' : 'gizle'
}

const MAX_COMPANIES = 5

/**
 * Firma → (kategori) → tedarikçi düğüm/bağları. Firmalar ilk 5 + "Diğer N firma" (aynı tür, toplanabilir).
 * `firmaRenk` (firma renk tablosu) verilirse firma düğümleri kararlı kategorik rengini alır; "Diğer N firma" gri.
 */
const TESIS_NOT_EN_COK = 6

/** Tur 77: bağ ipucunun tesis kırılımı, büyükten küçüğe; kalan sessiz kesilmez ("+N tesis daha"). Etiket yoksa atanmamış, 0 değil. */
export function tesisBagNotu(satirlar: readonly Record<string, unknown>[]): string | undefined {
  const toplam = new Map<string, number>()
  for (const k of satirlar) {
    if (typeof k.value !== 'number') continue
    const ad = tesisMetni(k.tesis) ?? TESIS_ATANMAMIS
    toplam.set(ad, (toplam.get(ad) ?? 0) + k.value)
  }
  if (toplam.size === 0) return undefined
  const sirali = [...toplam.entries()].sort((a, b) => b[1] - a[1])
  const parca = sirali.slice(0, TESIS_NOT_EN_COK).map(([ad, v]) => `${ad}: ${fmtAmount(v, 'TL') ?? '—'}`)
  if (sirali.length > TESIS_NOT_EN_COK) parca.push(`+${sirali.length - TESIS_NOT_EN_COK} tesis daha`)
  return `Tesis: ${parca.join(' · ')}`
}

export function buildFlow(
  rows: FlowRow[],
  mode: MiddleMode,
  firmaRenk?: ReadonlyMap<string, SeriesTone>,
): { nodes: FlowNode[]; links: FlowLink[]; columns: string[] } {
  const byCompany = new Map<string, number>()
  for (const r of rows) byCompany.set(r.company, (byCompany.get(r.company) ?? 0) + r.value)
  const ranked = [...byCompany.entries()].sort((a, b) => b[1] - a[1]).map(([k]) => k)
  const keep = new Set(ranked.length > MAX_COMPANIES + 1 ? ranked.slice(0, MAX_COMPANIES) : ranked)
  const restN = ranked.length - keep.size
  const tones = firmaRenk ? pickSeries(ranked.filter((c) => keep.has(c)), firmaRenk) : null
  const compId = (c: string) => (keep.has(c) ? `f:${c}` : 'f:*')
  const supId = (s: string | null) => `t:${s ?? '∅'}`
  const catId = (c: string) => `k:${c}`

  const nodes = new Map<string, FlowNode>()
  const links = new Map<string, FlowLink>()
  const addNode = (n: FlowNode) => {
    if (!nodes.has(n.id)) nodes.set(n.id, n)
  }
  const bagTesisleri = new Map<string, Record<string, unknown>[]>()
  const addLink = (s: string, t: string, r: FlowRow) => {
    const k = `${s}→${t}`
    const v = r.value
    if (r.tesisKirilimi) bagTesisleri.set(k, [...(bagTesisleri.get(k) ?? []), ...r.tesisKirilimi])
    const cur = links.get(k)
    if (cur) cur.value += v
    else links.set(k, { source: s, target: t, value: v })
  }
  const last = mode === 'kategori' ? 2 : 1
  for (const r of rows) {
    const f = compId(r.company)
    addNode({
      id: f,
      column: 0,
      label: f === 'f:*' ? `Diğer ${restN} firma` : r.company,
      ...(tones ? { tone: f === 'f:*' ? 'diger' : (tones.get(r.company) ?? 'diger') } : {}),
    })
    const t = supId(r.supplier)
    addNode({ id: t, column: last, label: r.supplier === null ? 'Adı olmayan tedarikçi' : r.supplier === BUCKET ? 'Diğer tedarikçiler' : r.supplier })
    if (mode === 'kategori') {
      const k = catId(r.category)
      addNode({ id: k, column: 1, label: r.category === BUCKET ? 'Diğer / kategorisiz' : r.category })
      addLink(f, k, r)
      addLink(k, t, r)
    } else {
      addLink(f, t, r)
    }
  }
  return {
    nodes: [...nodes.values()],
    links: [...links.entries()].map(([k, l]) => {
      const note = tesisBagNotu(bagTesisleri.get(k) ?? [])
      return note ? { ...l, note } : l
    }),
    columns: mode === 'kategori' ? ['Firma', 'Kategori', 'Tedarikçi'] : ['Firma', 'Tedarikçi'],
  }
}

/** Şerit üstü risk işaretleri: yalnız tedarikçiye bağlanabilen türler (fatura, gecikme). */
export function riskMarkers(risk: Risk | null, filtered: boolean): FlowMarker[] {
  if (!risk) return []
  const out: FlowMarker[] = []
  for (const li of risk.lateInvoice) {
    if (!li.supplier || li.amount === null || li.amount <= 0) continue
    out.push({ nodeId: `t:${li.supplier}`, text: `faturası gelmemiş (tümü) · ${fmtAmount(li.amount)}`, tone: 'warn', icon: 'file-x' })
  }
  // Gecikmiş listesi firma/yıl filtresi ALMAZ — filtreli haritaya iliştirilmez (yanlış bağlam olur).
  if (!filtered) {
    // TAM kümeden (sunucu tedarikçi sayacı) — listelenen ilk N siparişten DEĞİL (liste TL'ye göre kesik olabilir)
    const age = new Map<string, number>()
    for (const o of risk.basis.old?.suppliers ?? []) {
      if (!o.supplier || o.oldestAge === null) continue
      age.set(o.supplier, Math.max(age.get(o.supplier) ?? 0, o.oldestAge))
    }
    for (const [s, d] of age) out.push({ nodeId: `t:${s}`, text: `gecikmiş · ${d} gün`, tone: 'warn', icon: 'clock' })
  }
  const seen = new Set<string>()
  return out.filter((m) => (seen.has(m.nodeId) ? false : (seen.add(m.nodeId), true))).slice(0, 4)
}

const fmtMn = (v: number) => fmtOne(v / 1e6) ?? '—'

export function ParaninYolu({
  rows,
  basis,
  loading,
  error,
  risk,
  filtered,
  firmaRenk,
  onFirma,
}: {
  /** firma adına tıklanınca (gösterge) — firma çekmecesini açar; adı bilinmeyen/"Diğer" düğüm bağlantı olmaz */
  onFirma?: (company: string) => (() => void) | undefined
  /** firma renk tablosu (shell/firmaRenk) — yoksa şeritler nötr */
  firmaRenk?: ReadonlyMap<string, SeriesTone>
  rows: FlowRow[] | null
  basis: FlowBasis | null
  loading: boolean
  error: unknown
  risk: Risk | null
  filtered: boolean
}) {
  const [choice, setChoice] = useState<MiddleMode | null>(null)
  const hasCat = rows ? hasCategoryData(rows, basis) : false
  const mode: MiddleMode = choice ?? (rows ? defaultMiddle(rows, basis) : 'gizle')
  const flow = useMemo(() => (rows ? buildFlow(rows, mode, firmaRenk) : null), [rows, mode, firmaRenk])
  const legend = flow
    ? flow.nodes
        .filter((n) => n.column === 0 && n.tone !== undefined)
        .map((n) => {
          const sel = n.id === 'f:*' ? undefined : onFirma?.(n.id.slice(2))
          return { key: n.id, label: n.label, tone: n.tone as SeriesTone, ...(sel ? { onSelect: sel, selectTitle: 'Firma çekmecesini aç' } : {}) }
        })
        // lejant renk tablosu sırasıyla: renkliler 1..7, sonra gri firmalar, "Diğer N firma" en sonda
        .sort((a, b) => (a.key === 'f:*' ? 1 : 0) - (b.key === 'f:*' ? 1 : 0) || (a.tone === 'diger' ? 99 : a.tone) - (b.tone === 'diger' ? 99 : b.tone))
    : []
  const markers = useMemo(() => riskMarkers(risk, filtered), [risk, filtered])
  const total = rows ? rows.reduce((a, r) => a + r.value, 0) : 0

  const right = (
    <>
      {rows && !hasCat && <StatusBadge kind="veri-yok">kategori verisi henüz yok</StatusBadge>}
      <span className="dui-card__sub">Orta sütun</span>
      <Segmented<MiddleMode>
        label="Orta sütun"
        value={mode}
        onChange={setChoice}
        options={[
          { value: 'kategori', label: 'Kategori', disabled: !hasCat, reason: 'Ürün kategorisi sütunu yüklenmemiş' },
          { value: 'siparis-tipi', label: 'Sipariş tipi', disabled: true, reason: 'Sunucu bu kırılımı henüz vermiyor' },
          { value: 'gizle', label: 'Gizle' },
        ]}
      />
    </>
  )
  const sub =
    mode === 'kategori'
      ? 'firma → kategori → tedarikçi · kalınlık = harcama (Mn TL)'
      : hasCat
        ? 'firma → tedarikçi · orta sütun gizlendi'
        : 'firma → tedarikçi · orta sütun gizli: ürün kategorisi sütunu yüklenince açılır'

  return (
    <Card title="Paranın yolu" labelledBy="paranin-yolu" sub={sub} right={right}>
      {loading ? (
        <Skeleton layout="kart" adet={1} label="Akış haritası yükleniyor" />
      ) : error ? (
        <NoticeCard kind="hata" title="Akış haritası alınamadı">
          {errorText(error)} — ekranda eski sayı bırakılmaz.
        </NoticeCard>
      ) : !flow || flow.links.length === 0 ? (
        <EmptyState kind="veri-yok" title="Bu seçimde akış yok">
          Pozitif tutarlı sipariş kalemi bulunamadı; harita çizilmedi.
        </EmptyState>
      ) : (
        <>
          <FlowMap
            nodes={flow.nodes}
            links={flow.links}
            columns={flow.columns}
            formatValue={fmtMn}
            height={mode === 'kategori' ? 440 : 380}
            label={`Harcama akış haritası, toplam ${fmtAmount(total, 'TL') ?? ''}`}
            markers={markers}
          />
          <SeriesLegend items={legend} label="Şerit rengi: kaynak firma" />
          <div className="dui-legend">
            <span>
              <span className="dui-legend__swatch" />
              {legend.length ? 'şerit rengi kaynak firmayı izler · düğüme tıkla: rota vurgusu · firma adına tıkla: firma çekmecesi' : 'akış'} · değerler Mn TL
            </span>
            {markers.some((m) => m.icon === 'clock') && (
              <span className="dui-legend__warn">
                <Icon name="clock" size={14} />
                gecikmiş
              </span>
            )}
            {markers.some((m) => m.icon === 'file-x') && (
              <span className="dui-legend__warn">
                <Icon name="file-x" size={14} />
                faturası gelmemiş (tümü)
              </span>
            )}
            <span>“Diğer tedarikçiler” = harcamada ilk 10 dışındakiler</span>
            {basis?.excludedNonpositiveGroups ? (
              <span>{basis.excludedNonpositiveGroups} grup sıfır/negatif tutarlı, haritada yok</span>
            ) : null}
          </div>
        </>
      )}
    </Card>
  )
}
