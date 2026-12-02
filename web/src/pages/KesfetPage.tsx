import { useId, useState } from 'react'
import { excelSatirSuzgeci, satirAnahtari } from '../ui/tabloKurali'
import { FiltreliDataTable } from './satinalma/tabloFiltreBag'
import { useSearchParams } from 'react-router'
import { buildUrl } from '../api/client'
import { useApiGet } from '../api/query'
import { errorText } from '../components/ErrorBox'
import { useDisaAktar } from '../components/indirme'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useFilters } from '../shell/filters'
import {
  ACTIONS,
  Card,
  Chip,
  DecisionHeader,
  Icon,
  NoData,
  NoticeCard,
  Segmented,
  Skeleton,
  StatusBadge,
  fmtInt,
  fmtOne,
  fmtPct,
  fmtScaled,
  type Column,
  type SentencePart,
  EmptyState,
  ActionBar,
  PageFrame,
} from '../ui'
import { AnalysisLock, VeriKapsamiLink, arr, bool, findAnalysis, num, obj, str, useCaps, type Caps } from './satinalma/kapsam'

// ── Veri ────────────────────────────────────────────────────────────────────

export const OLCULER = [
  { value: 'harcama', label: 'Harcama' },
  { value: 'siparis_sayisi', label: 'Sipariş' },
  { value: 'kalem_sayisi', label: 'Kalem' },
  { value: 'tedarikci_sayisi', label: 'Tedarikçi' },
  { value: 'otif', label: 'Tam teslim' },
  { value: 'teslim_suresi', label: 'Teslim süresi' },
] as const
export type Olcu = (typeof OLCULER)[number]['value']
const isOlcu = (v: string | null): v is Olcu => OLCULER.some((o) => o.value === v)

/** Standart boyutun kapsamını veren alan (yoksa kapsam bu uçtan bilinmez). */
const DIM_FIELD: Record<string, string> = {
  tedarikci: 'siparis.tedarikci',
  kategori: 'kalem.kategori',
  odeme_yontemi: 'siparis.odeme_yontemi',
  ay: 'siparis.onay_tarihi',
}

export interface DimOption {
  dim: string
  title: string
  source: string | null
  pct: number | null
}
export function dimOptions(caps: Caps | null): DimOption[] {
  if (!caps) return []
  const byField = new Map([...caps.standard, ...caps.registry].map((f) => [f.field, f.pct]))
  return caps.dims.map((d) => ({
    ...d,
    pct: d.dim === 'firma' ? 100 : DIM_FIELD[d.dim] ? byField.get(DIM_FIELD[d.dim] as string) ?? null : byField.get(d.dim) ?? null,
  }))
}

export interface Cell {
  kind: 'deger' | 'diger' | 'bos'
  key: string
  label: string
  value: number | null
  n: number | null
  /** kur yok kalem (harcamada TL toplamına ve n'e girmez, AYRI sayılır — rapor motoruyla aynı kural) */
  kurYok: number | null
  groups: number | null
}
export interface Breakdown {
  dimTitle: string | null
  dim2Title: string | null
  measureTitle: string | null
  additive: boolean
  total: number | null
  rows: (Cell & { cells: Cell[] })[]
  columns: Cell[]
  emptyItems: number | null
  itemCount: number | null
  otherGroups: number | null
  kurYok: number | null
}

const cell = (r: Record<string, unknown>): Cell => {
  const kind = r.kind === 'bos' || r.kind === 'diger' ? r.kind : 'deger'
  return {
    kind,
    key: kind === 'deger' ? String(r.key ?? r.label) : kind,
    label: str(r.label) ?? (kind === 'bos' ? '(boş)' : kind === 'diger' ? 'Diğer' : '—'),
    value: num(r.value),
    n: num(r.n),
    kurYok: num(r.kur_yok),
    groups: num(r.groups),
  }
}

export function parseBreakdown(raw: unknown): Breakdown | null {
  const o = obj(raw)
  if (!o || !Array.isArray(o.rows)) return null
  const b = obj(o.basis) ?? {}
  const m = obj(o.measure) ?? {}
  return {
    dimTitle: str(obj(o.dim)?.title),
    dim2Title: str(obj(o.dim2)?.title),
    measureTitle: str(m.title),
    additive: bool(m.additive) === true,
    total: num(o.total),
    rows: arr(o.rows).map((r) => ({ ...cell(r), cells: arr(r.cells).map(cell) })),
    columns: arr(o.columns).map(cell),
    emptyItems: num(b.dim_empty_items),
    itemCount: num(b.item_count),
    otherGroups: num(b.other_groups),
    kurYok: num(b.kur_yok),
  }
}

export function fmtMeasure(v: number | null, olcu: Olcu): string | null {
  if (v === null) return null
  if (olcu === 'harcama') {
    const s = fmtScaled(v)
    return s ? `${s.value}${s.scale ? ` ${s.scale}` : ''}` : null
  }
  if (olcu === 'otif') return fmtPct(v)
  if (olcu === 'teslim_suresi') return `${fmtOne(v)} gün`
  return fmtInt(v)
}

export function buildKesfetSentence(b: Breakdown, olcu: Olcu): SentencePart[] {
  const known = b.rows.filter((r) => r.kind === 'deger' && r.value !== null)
  if (!known.length) return []
  const top = [...known].sort((x, y) => (y.value ?? 0) - (x.value ?? 0))[0]
  if (!top) return []
  const parts: SentencePart[] = []
  const dim = b.dimTitle ?? 'Boyut'
  const meas = (b.measureTitle ?? '').toLocaleLowerCase('tr-TR')
  parts.push(`${dim} bilinen kayıtlarda en yüksek ${meas.split(' (')[0]} `, { text: top.label, title: 'Satır', detail: `${fmtInt(top.n) ?? '—'} kayıttan hesaplandı.${olcu === 'harcama' && top.kurYok ? ` Kur yok ${fmtInt(top.kurYok)} kalem TL toplamına girmedi.` : ''}` }, ': ', {
    text: fmtMeasure(top.value, olcu) ?? '',
    mono: true,
    title: b.measureTitle ?? 'Ölçü',
    detail: b.additive ? 'Satırlar genel toplama eşittir.' : 'Oran/ortalama/farklı sayım: satırlar toplanmaz.',
  })
  const empty = b.rows.find((r) => r.kind === 'bos')
  if (empty && b.additive && b.total && empty.value !== null) {
    parts.push('. ', { text: fmtPct((empty.value / b.total) * 100) ?? '', mono: true, tone: 'uyari', title: '(boş) satırı', detail: `${fmtInt(b.emptyItems) ?? '—'} kalemde ${dim.toLocaleLowerCase('tr-TR')} yazılmamış; sonuçtan çıkarılmaz, bir değere dağıtılmaz.` }, ` payında ${dim.toLocaleLowerCase('tr-TR')} yazılmamış`)
  }
  parts.push('.')
  return parts
}

// ── Ekran ──────────────────────────────────────────────────────────────────

export function KesfetPage() {
  const { apiQuery } = useFilters()
  const [sp, setSp] = useSearchParams()
  const { caps, query: capsQ } = useCaps()
  const dims = dimOptions(caps)
  const boyut = sp.get('boyut') ?? 'firma'
  const olcuRaw = sp.get('olcu')
  const olcu: Olcu = isOlcu(olcuRaw) ? olcuRaw : 'harcama'
  const boyut2 = sp.get('boyut2')
  const dimId = useId()
  const dim2Id = useId()
  const q = useApiGet('/api/analytics/breakdown', { query: { ...apiQuery, dim: boyut, measure: olcu, dim2: boyut2 ?? undefined, limit: 50 } })
  const b = q.data !== undefined ? parseBreakdown(q.data) : null
  // Tur 19A2: ekrandaki kırılım (boyut × ölçü × ikinci boyut) ekrandaki süzgeçle; analiz kilitliyse tablo yok → düğme ve `e` yok
  const kilitli = findAnalysis(caps, 'serbest_kirilim')?.status === 'kapali'
  // ekrandaki tablo filtresi (istemci) → Excel satırları (sunucu `_kesfet_anahtari` = tür + anahtar)
  const [suz, setSuz] = useState<{ anahtarlar: string[]; etiketler: string[] } | null>(null)
  const setSuzulmus = (rows: { kind: string; key: string }[] | null, etiketler: string[]) => setSuz(rows ? { anahtarlar: rows.map((r) => satirAnahtari(r.kind, r.key)), etiketler } : null)
  const disaAktar = useDisaAktar({ secimSayisi: 0, secimUrl: null, kisayol: !kilitli, listeUrl: buildUrl('/api/export/kesfet.xlsx', null, { ...apiQuery, dim: boyut, measure: olcu, dim2: boyut2 ?? undefined, ...excelSatirSuzgeci(suz?.anahtarlar ?? null, suz?.etiketler) }) })
  // Mesaj 40 (Tur 52b): Excel eylem çubuğunda; kapalıysa gizlenmez — kilit + neden (kilitli analiz / boş kırılım: tek tablo)
  const excelHam = useExcelEylemi(disaAktar, { sayi: null, testId: 'kesfet-excel' })
  // Tur 60 (denetim Ş1): rolde Excel kapalıysa rol nedeni önce gelir (MobilBekleyenler ile aynı sıra)
  const rolKapali = excelHam.kilit === ACTIONS.excel.kapaliNeden
  const excelE = rolKapali ? excelHam : kilitli ? { ...excelHam, kilit: 'Serbest kırılım yapılamaz — gereken alan yok' } : b && b.rows.length === 0 ? { ...excelHam, kilit: excelHam.kilit ?? 'İndirilecek satır yok' } : excelHam

  const set = (k: string, v: string | null) =>
    setSp((prev) => {
      const n = new URLSearchParams(prev)
      if (v) n.set(k, v)
      else n.delete(k)
      return n
    })

  const option = (d: DimOption) => (
    <option key={d.dim} value={d.dim}>
      {d.title}
      {d.source && d.source !== 'standart' ? ` · ${d.source}` : ''}
      {d.pct !== null ? ` · %${fmtOne(d.pct)}` : ''}
    </option>
  )
  const std = dims.filter((d) => d.source === 'standart')
  const extra = dims.filter((d) => d.source !== 'standart')
  const knownDim = dims.some((d) => d.dim === boyut)

  return (
    <PageFrame density="pano" className="page dui-listpage dui-listpage--pano dui-pano" eylemler={<ActionBar eylemler={{ excel: excelE }} label="Keşfet eylemleri" />}>
      <DecisionHeader
        title="Keşfet"
        parts={b ? buildKesfetSentence(b, olcu) : []}
        rule="Herhangi bir alan × ölçü; içeri aktarılan her sütun burada. Boş değer “(boş)” satırında kalır, uydurulmuş bir değere dağıtılmaz."
        status={
          q.isPending ? (
            <Skeleton layout="cumle" label="Karar cümlesi yükleniyor" />
          ) : q.isError ? (
            <NoticeCard kind="hata" title="Kırılım alınamadı">
              {errorText(q.error)} — seçilen alan bu dönemde kırılamıyor olabilir.
            </NoticeCard>
          ) : undefined
        }
      >
      </DecisionHeader>
      <AnalysisLock caps={caps} analysisKey="serbest_kirilim" what="Serbest kırılım yapılamaz.">
        <Card title="Görünüm" right={<VeriKapsamiLink>Kilitli alanlar nasıl açılır</VeriKapsamiLink>}>
          <div className="dui-fbar__items dui-sarar">
            <Chip icon="layers">
              <label htmlFor={dimId} className="dui-chip__label">
                Boyut
              </label>
              <select id={dimId} value={boyut} onChange={(e) => set('boyut', e.target.value)} disabled={capsQ.isPending}>
                {!knownDim && <option value={boyut}>{boyut}</option>}
                <optgroup label="Standart">{std.map(option)}</optgroup>
                {extra.length > 0 && <optgroup label="Dosyadan gelen alanlar">{extra.map(option)}</optgroup>}
              </select>
              <Icon name="chevron-down" className="dui-chip__caret" />
            </Chip>
            <Segmented<Olcu> label="Ölçü" value={olcu} onChange={(v) => set('olcu', v)} options={OLCULER.map((o) => ({ value: o.value, label: o.label }))} />
            <Chip icon="layers">
              <label htmlFor={dim2Id} className="dui-chip__label">
                İkinci boyut
              </label>
              <select id={dim2Id} value={boyut2 ?? ''} onChange={(e) => set('boyut2', e.target.value || null)} disabled={capsQ.isPending}>
                <option value="">yok</option>
                <optgroup label="Standart">{std.filter((d) => d.dim !== boyut).map(option)}</optgroup>
                {extra.length > 0 && <optgroup label="Dosyadan gelen alanlar">{extra.filter((d) => d.dim !== boyut).map(option)}</optgroup>}
              </select>
              <Icon name="chevron-down" className="dui-chip__caret" />
            </Chip>
          </div>
        </Card>
        {b && <Result b={b} olcu={olcu} onSuz={setSuzulmus} />}
      </AnalysisLock>
    </PageFrame>
  )
}

type Row = Breakdown['rows'][number]

function Result({ b, olcu, onSuz }: { b: Breakdown; olcu: Olcu; onSuz?: (rows: Row[] | null, etiketler: string[]) => void }) {
  const empty = b.rows.find((r) => r.kind === 'bos')
  const title = [b.dimTitle, b.dim2Title].filter(Boolean).join(' × ')
  const total = <span className="dui-num">{fmtMeasure(b.total, olcu) ?? '—'}</span>
  const label = (r: Cell) =>
    r.kind === 'bos' ? (
      <StatusBadge kind="veri-yok">boş</StatusBadge>
    ) : r.kind === 'diger' ? (
      <span>Diğer {fmtInt(r.groups) ?? ''} değer</span>
    ) : (
      <span className="dui-truncate" title={r.label}>{r.label}</span>
    )
  const cols: Column<Row>[] = [{ key: 'ad', header: b.dimTitle ?? 'Boyut', cell: label, text: (r) => (r.kind === 'diger' ? 'Diğer' : r.label), width: 'minmax(180px, 2fr)', phoneSlot: 'title' }]
  if (b.dim2Title) {
    b.columns.forEach((c, i) => {
      cols.push({
        key: `c${i}`,
        header: c.kind === 'bos' ? '(boş)' : c.kind === 'diger' ? `Diğer ${fmtInt(c.groups) ?? ''}` : c.label,
        cell: (r) => {
          const v = r.cells.find((x) => x.kind === c.kind && x.key === c.key)
          return v ? fmtMeasure(v.value, olcu) ?? <NoData /> : '—'
        },
        tur: 'sayi',
        width: 'minmax(96px, 1fr)',
        mono: true,
        priority: i < 4 ? 2 : 3,
      })
    })
    cols.push({ key: 'toplam', header: 'Toplam', tur: 'sayi', cell: (r) => fmtMeasure(r.value, olcu) ?? <NoData />, sortValue: (r) => r.value, phoneSlot: 'value' })
  } else {
    cols.push(
      { key: 'deger', header: b.measureTitle ?? 'Ölçü', tur: 'sayi', cell: (r) => fmtMeasure(r.value, olcu) ?? <NoData />, sortValue: (r) => r.value, phoneSlot: 'value' },
      { key: 'pay', header: 'Pay', tur: 'sayi', cell: (r) => (b.additive && b.total && r.value !== null ? fmtPct((r.value / b.total) * 100) : '—') },
      { key: 'n', header: 'Kayıt', tur: 'sayi', cell: (r) => fmtInt(r.n) ?? <NoData />, sortValue: (r) => r.n, phoneSlot: 'meta' },
    )
    // Kur yok kalem kayıt sayısına girmez, AYRI sütunda sayılır (yalnız harcamada ve varsa)
    if (olcu === 'harcama' && b.kurYok) cols.push({ key: 'kur', header: 'Kur yok', tur: 'sayi', cell: (r) => fmtInt(r.kurYok) ?? <NoData />, sortValue: (r) => r.kurYok, priority: 2 })
  }
  return (
    <Card title={title} sub={`${b.measureTitle ?? ''} · ${fmtInt(b.itemCount) ?? '—'} kalem${olcu === 'harcama' && b.kurYok ? ` · kur yok ${fmtInt(b.kurYok)} kalem TL toplamına girmedi` : ''}`} right={<span className="dui-card__sub">Toplam {total}{b.additive ? '' : ' · satırlar toplanmaz'}</span>}>
      {empty && (
        <NoticeCard kind="veri-yok" title={`${fmtInt(b.emptyItems) ?? '—'} kalem “boş” satırında`}>
          {b.additive && b.total && empty.value !== null ? `Karşılığı ${fmtMeasure(empty.value, olcu)} (${fmtPct((empty.value / b.total) * 100)}). ` : ''}Boş satır sonuçtan çıkarılmaz, uydurulmuş bir değere dağıtılmaz.
        </NoticeCard>
      )}
      <FiltreliDataTable
        tablo="kesfet"
        onSuz={onSuz}
        rows={b.rows}
        columns={cols}
        rowKey={(r) => `${r.kind}-${r.key}`}
        label={title || 'Kırılım'}
        minWidth={b.dim2Title ? 360 + b.columns.length * 100 : 520}
        empty={<EmptyState kind="veri-yok" title="Bu seçimde kayıt yok" />}
      />
      {(b.otherGroups ?? 0) > 0 && <span className="dui-card__sub">İlk 50 değer ayrı; kalan {fmtInt(b.otherGroups)} değer “Diğer” satırında toplandı.</span>}
    </Card>
  )
}
