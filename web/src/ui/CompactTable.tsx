/**
 * Mesaj 40 (Tur 52 P0) — kompakt tablo (kural C: MiniTable · TotalList · FiltreliMiniTablo → CompactTable).
 * Kart, çekmece ve pano içi kısa liste: en çok 12 satır çizilir; fazlası SESSİZ KESİLMEZ — "Tümü" bağlantısı gerçek
 * toplamı ve kalan satır sayısını yazar. Toplam bilinmiyorsa (null) "veri yok" yazılır, sayı uydurulmaz.
 * Kendi içinde dikey kaymaz (sabit yükseklik yok); dar ekranda yalnız yatay kayar. Bileşen alan bilmez.
 */
import type { ReactNode } from 'react'
import { MiniTable } from './Cells'
import { NoData } from './StatusBadge'
import type { SutunTuru } from './tabloKurali'

/** Kompakt tablonun satır tavanı (m40-kurallar C). */
export const COMPACT_MAX = 12

export interface CompactColumn<T> {
  key: string
  header: string
  /** Tur 56: hiza YALNIZ türden (metin sol · sayı/tutar sağ · kod/tarih/durum/evet-hayır orta) */
  tur?: SutunTuru
  render: (row: T) => ReactNode
}

/** Saf: çizilecek satırlar + kalan sayısı. `toplam` gerçek toplam (sunucu); verilmezse eldeki satır sayısı. */
export function compactDilim<T>(rows: readonly T[], limit: number = COMPACT_MAX, toplam?: number | null): { gorunen: T[]; kalan: number | null; toplam: number | null } {
  const tavan = Math.max(1, Math.min(COMPACT_MAX, limit))
  const gorunen = rows.slice(0, tavan)
  const t = toplam === undefined ? rows.length : toplam
  return { gorunen, kalan: t === null ? null : Math.max(0, t - gorunen.length), toplam: t }
}

export function CompactTable<T>({
  label,
  columns,
  rows,
  rowKey,
  toplam,
  limit = COMPACT_MAX,
  onTumu,
  tumuEtiketi = 'Tümü',
  birim = 'satır',
  empty,
  dar,
  basEki,
  basSinifi,
  testId = 'kompakt-tablo',
}: {
  label: string
  columns: CompactColumn<T>[]
  rows: readonly T[]
  rowKey: (row: T) => string
  /** gerçek toplam (sunucu sayısı); null = bilinmiyor; verilmezse eldeki satır sayısı */
  toplam?: number | null
  /** çizilecek satır sayısı (en çok 12) */
  limit?: number
  /** "Tümü" bağlantısı: listenin tam hâline gider (sekme / liste sayfası) */
  onTumu?: () => void
  tumuEtiketi?: string
  /** sayaç birimi ("satır", "kalem" — çağırandan) */
  birim?: string
  empty?: ReactNode
  dar?: boolean
  basEki?: (i: number) => ReactNode
  basSinifi?: (i: number) => string | undefined
  testId?: string
}) {
  const d = compactDilim(rows, limit, toplam)
  if (rows.length === 0) return <div className="dui-compact dui-compact--bos" data-testid={testId}>{empty ?? <NoData>kayıt yok</NoData>}</div>
  const fazla = d.kalan === null || d.kalan > 0
  const sayi = (n: number) => n.toLocaleString('tr-TR')
  return (
    <div className="dui-compact" data-testid={testId}>
      <MiniTable
        label={label}
        dar={dar}
        head={columns.map((c) => c.header)}
        turler={columns.map((c) => c.tur)}
        basEki={basEki}
        basSinifi={basSinifi}
        rows={d.gorunen.map((r) => ({ key: rowKey(r), cells: columns.map((c) => c.render(r)) }))}
      />
      {fazla && (
        <div className="dui-compact__alt" data-testid={`${testId}-alt`}>
          <span className="dui-num muted">
            {d.toplam === null ? (
              <>
                {sayi(d.gorunen.length)} / <NoData />
              </>
            ) : (
              `${sayi(d.gorunen.length)} / ${sayi(d.toplam)} ${birim}`
            )}
          </span>
          {onTumu && (
            <button type="button" className="dui-compact__tumu" onClick={onTumu} data-testid={`${testId}-tumu`}>
              {tumuEtiketi}
              {d.toplam !== null && ` (${sayi(d.toplam)})`}
              {d.kalan !== null && <span className="muted"> · {sayi(d.kalan)} {birim} daha</span>}
            </button>
          )}
        </div>
      )}
    </div>
  )
}
