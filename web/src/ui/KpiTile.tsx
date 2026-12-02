import type { ReactNode } from 'react'
import { BasisPanel, type BasisExplain } from './Popover'
import { Bilgi } from './Bilgi'
import { useScopeNote } from './Facets'
import { DeltaText, NoData, Skeleton, StatusBadge, type DeltaDirection, type DeltaTone } from './StatusBadge'

export type KpiCompare =
  /** gizli: kıyas kavramı yok (ör. tüm zaman seçili) — "veri yok" rozeti çizilmez; neden (i) içinde kalır */
  | { available: false; reason?: string; gizli?: boolean }
  | {
      available: true
      deltaText: string
      tone: DeltaTone
      direction: DeltaDirection
      note?: ReactNode
      cur: number
      prev: number
      /** gölge çubuk ölçeği (ör. yüzde için 100); verilmezse max(cur, prev) */
      scaleMax?: number
      prevLabel: string
    }

/**
 * Gösterge kutusu: değer · önceki dönem farkı · karşılaştırma gölgesi. Dayanak (formül, kayıt sayısı, süzgeç,
 * karşılaştırma dönemi, not) varsayılan görünümde yazılmaz — etiketin yanındaki (i) içindedir (mesaj18 kural 2).
 * Değer yoksa taralı "veri yok"; önceki dönem yoksa "önceki dönem: veri yok" — asla 0 yazılmaz.
 */
export function KpiTile({
  label,
  value,
  unit,
  compare,
  why,
  sub,
  loading,
  taban,
  kaynak,
}: {
  label: string
  /** biçimli metin ya da sayı; null / undefined / NaN → "veri yok" (asla 0 yazılmaz) */
  value: string | number | null | undefined
  unit?: string
  compare: KpiCompare
  why?: { title: string; basis: BasisExplain } | null
  sub?: ReactNode
  loading?: boolean
  /** Mesaj 40: kıyas tabanı GÖRÜNÜR yazılır (ör. "önceki 30 gün"); verilmezse eski davranış ((i) içinde) */
  taban?: string
  /** Mesaj 40: değerin kaç kayıttan hesaplandığı (aynı süzgeçten); null → "kaynak: veri yok" */
  kaynak?: { sayi: number | null; birim?: string }
}) {
  const deger = kpiDegeri(value)
  // aktif süzgeç varsa her gösterge onu adlandırır (tasarım: "süzgeç: Evrak tipi = Yurtdışı") — (i) içinde
  const scope = useScopeNote()
  const note = compare.available ? (compare.note ?? sub) : sub
  const reason = !compare.available ? compare.reason : undefined
  const prevLabel = compare.available ? compare.prevLabel : undefined
  const hasInfo = !!why || !!scope || !!note || !!reason || !!prevLabel
  return (
    <article className="dui-kpi" aria-label={label}>
      <div className="dui-kpi__head">
        <span className="dui-kpi__label">{label}</span>
        {hasInfo && (
          <Bilgi label={why ? `${label}: nasıl hesaplandı?` : `${label}: dayanak`} title={why?.title ?? 'Dayanak'} align="end" testId="kpi-dayanak">
            {why && <BasisPanel basis={why.basis} />}
            {!why && scope && <p className="dui-kpi__scope">süzgeç: {scope.text}</p>}
            {prevLabel && <p className="dui-kpi__prev-label">Karşılaştırma: {prevLabel}</p>}
            {note && <p className="dui-kpi__sub">{note}</p>}
            {reason && <p className="dui-kpi__reason">{reason}</p>}
          </Bilgi>
        )}
      </div>
      {loading ? (
        <Skeleton height={33} width="60%" label={`${label} yükleniyor`} />
      ) : deger === null ? (
        <span className="dui-kpi__value dui-kpi__value--none">
          <NoData />
        </span>
      ) : (
        <span className="dui-kpi__value dui-num">
          {deger}
          {unit && <span className="dui-kpi__unit"> {unit}</span>}
        </span>
      )}
      {!loading && <KpiCompareView compare={compare} />}
      {!loading && taban && (
        <span className="dui-kpi__taban" data-testid="kpi-taban">
          kıyas: {taban}
        </span>
      )}
      {!loading && kaynak && (
        <span className="dui-kpi__kaynak dui-num" data-testid="kpi-kaynak">
          {kaynak.sayi === null ? 'kaynak: veri yok' : `${kaynak.sayi.toLocaleString('tr-TR')} ${kaynak.birim ?? 'kayıt'}`}
        </span>
      )}
    </article>
  )
}

/** Saf: gösterilecek değer; eksik/geçersiz → null ("veri yok"). Sayı tr-TR biçiminde. */
export function kpiDegeri(v: string | number | null | undefined): string | null {
  if (v === null || v === undefined) return null
  if (typeof v === 'number') return Number.isFinite(v) ? v.toLocaleString('tr-TR') : null
  return v.trim() === '' ? null : v
}

function KpiCompareView({ compare }: { compare: KpiCompare }) {
  if (!compare.available) {
    if (compare.gizli) return null
    return (
      <span className="dui-kpi__prev">
        <StatusBadge kind="veri-yok">önceki dönem: veri yok</StatusBadge>
      </span>
    )
  }
  const max = compare.scaleMax ?? Math.max(compare.cur, compare.prev)
  const w = (v: number) => `${max > 0 ? Math.max(0, Math.min(100, (v / max) * 100)).toFixed(1) : 0}%`
  return (
    <>
      <DeltaText text={compare.deltaText} tone={compare.tone} direction={compare.direction} />
      <div className="dui-kpi__ghost" aria-hidden="true">
        <span className="dui-kpi__bar" style={{ width: w(compare.cur) }} />
        <span className="dui-kpi__bar dui-kpi__bar--prev" style={{ width: w(compare.prev) }} />
      </div>
    </>
  )
}
