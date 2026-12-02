import { useId, useState, type ReactNode } from 'react'
import { Bilgi } from './Bilgi'
import { Icon } from './Icon'
import { isNum } from './format'
import { Skeleton } from './StatusBadge'

/**
 * İçgörü bloğu (Denk UI 1.2 önerisi — mesaj6 ds-icgoru-blogu): "bu kayıtta dikkat edilecek ne var" sorusuna sıralı,
 * dayanaklı yanıt. Alan bağımsızdır: bileşen hesap yapmaz, SIRALAMAZ (sıra sunucunundur), sayı uydurmaz.
 * Her satır (mesaj18 yazı bütçesi): 8 px işaret · tek satır cümle · sayı + birim · (i) dayanak · eylem. Sayı NÖTR;
 * renk yalnız işarette (kırmızı kötü, amber dikkat). İlk 3 satır görünür, "Tümü (N)" açar. Dört hâl (mesaj7 ds-icgoru-blogu-r2, kilitli): hesaplandı ·
 * hesaplanamaz (neden + kapsama) · kilitli (hangi sütun) · veri yok (satırda: hesaplandı ama sayı yok → taralı çip;
 * blokta: hiç satır yok). Hiçbiri 0 gibi görünmez.
 */
/** kötü = tehlike rengi (fazla ödeme/ihlal) · dikkat = uyarı rengi (fırsat) · nötr = gri · bilgi = vurgu · iyi = yeşil */
export type InsightTone = 'iyi' | 'kotu' | 'dikkat' | 'notr' | 'bilgi'
export type InsightStatus = 'hesaplandi' | 'hesaplanamaz' | 'kilitli'

export interface InsightRow {
  key: string
  tone: InsightTone
  /** tek yargı, düz Türkçe (en çok 2 satır) */
  sentence: string
  /** gösterilecek sayı (hesaplanamaz/kilitli satırda yok sayılır) */
  value: number | null
  /** birim metni — sayının altında yazılır (ör. "TRY fazla ödeme", "medyana oran") */
  unit: string | null
  impact_try: number | null
  ratio: number | null
  /** formül, tarih, kapsam: "neden bu sayı" — her satırda zorunlu */
  basis: string
  /** kapsama: sayı ise yüzde (0–100), metin ise olduğu gibi */
  coverage?: number | string | null
  status: InsightStatus
  /** hesaplanamaz nedeni */
  reason?: string | null
  /** kilitli: açmak için gereken sütun */
  column?: string | null
  /** kanıta götüren eylem; `href` yalnız uygulama içi yol ("/…") ise bağlantı olur */
  action?: { label: string; href?: string | null } | null
}

const TONE_TEXT: Record<InsightTone, string> = { iyi: 'iyi durum', kotu: 'olumsuz', dikkat: 'dikkat · fırsat', notr: 'nötr', bilgi: 'bilgi' }
const NUM = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 2 })

function defaultValue(r: InsightRow): string | null {
  return isNum(r.value) ? NUM.format(r.value) : null
}

function coverageText(c: InsightRow['coverage']): string | null {
  if (c === null || c === undefined || c === '') return null
  return isNum(c) ? `kapsama %${NUM.format(c)}` : String(c)
}

/** Güvenli iç bağlantı: yalnız "/" ile başlayan (ve "//" olmayan) yol. Diğer her şey düz metin kalır. */
function safeHref(h: string | null | undefined): string | null {
  return typeof h === 'string' && h.startsWith('/') && !h.startsWith('//') ? h : null
}

export function InsightBlock({
  rows,
  title = 'İçgörüler',
  sub,
  notes,
  max = 3,
  loading,
  formatValue = defaultValue,
  onAction,
  lockedHelp = 'nasıl yüklenir: içe aktarmada bu sütunu eşleyin',
  emptyText = 'Bu kayıt için içgörü üretecek veri yok.',
}: {
  /** null ya da [] = veri yok hâli */
  rows: readonly InsightRow[] | null
  title?: string
  /** başlık notu (ör. sıralama kuralı — sunucunun sırasını anlatır, bileşen sıralamaz); başlıktaki (i) içinde */
  sub?: string
  /** blok geneli dayanak (dönem, veri tarihi, kapsam); başlıktaki (i) içinde */
  notes?: readonly string[]
  /** görünen en çok satır; fazlası "Tümü" ile açılır */
  max?: number
  loading?: boolean
  formatValue?: (row: InsightRow) => string | null
  /** eylem tıklanınca (uygulama yönlendirmesi); verilmezse iç yol bağlantısı kullanılır */
  onAction?: (row: InsightRow) => void
  /** kilitli satırda "nasıl yüklenir" metni ya da bağlantısı */
  lockedHelp?: ReactNode
  emptyText?: string
}) {
  const [all, setAll] = useState(false)
  const listId = useId()
  const list = rows ?? []
  const shown = (r: InsightRow) => r.status === 'hesaplandi' && isNum(r.value)
  const computed = list.filter(shown).length
  const visible = all ? list : list.slice(0, Math.max(0, max))
  const hidden = list.length - visible.length
  // sıra numarası yalnız hesaplanan satırlarda (girdi sırası korunur) — ekran okuyucuya
  const ranks = new Map<string, number>()
  for (const r of list) if (shown(r)) ranks.set(r.key, ranks.size + 1)
  const blokNotu = [sub, ...(notes ?? [])].filter((x): x is string => !!x)

  return (
    <section className="dui-insight" aria-label={title}>
      <header className="dui-insight__head">
        <span className="dui-insight__title">
          <Icon name="layers" size={16} />
          {title}
        </span>
        {list.length > 0 && (
          <span className="dui-insight__count dui-num" title="hesaplanan / toplam">
            {computed} / {list.length}
          </span>
        )}
        <Bilgi label={`${title}: sıra ve renk`} title="Sıra ve renk" align="end" testId="icgoru-blok-bilgi">
          {blokNotu.map((t) => (
            <p key={t}>{t}</p>
          ))}
          <p>Sayı nötr yazılır; renk yalnız işarettedir: kırmızı olumsuz, koyu sarı dikkat, gri bilgi.</p>
        </Bilgi>
      </header>
      {loading ? (
        <div className="dui-insight__state">
          <Skeleton height={44} label={`${title} yükleniyor`} />
        </div>
      ) : list.length === 0 ? (
        <div className="dui-insight__state dui-insight__state--none" data-testid="icgoru-veri-yok">
          <Icon name="circle-dashed" size={16} />
          <span>
            <span className="dui-insight__none-title">veri yok</span> · {emptyText}
          </span>
        </div>
      ) : (
        <ol className="dui-insight__list" id={listId}>
          {visible.map((r) => (
            <InsightItem key={r.key} row={r} rank={ranks.get(r.key) ?? 0} formatValue={formatValue} onAction={onAction} lockedHelp={lockedHelp} />
          ))}
        </ol>
      )}
      {!loading && (hidden > 0 || (all && list.length > max)) && (
        <button type="button" className="dui-insight__more" aria-expanded={all} aria-controls={listId} onClick={() => setAll((a) => !a)}>
          {all ? `İlk ${max} içgörü` : `Tümü (${list.length})`}
          <Icon name={all ? 'chevron-up' : 'chevron-down'} size={14} />
        </button>
      )}
    </section>
  )
}

function ActionView({ row, onAction }: { row: InsightRow; onAction?: (row: InsightRow) => void }) {
  const a = row.action
  if (!a || !a.label) return <span className="dui-insight__action-yer" aria-hidden="true" />
  if (onAction)
    return (
      <button type="button" className="dui-insight__action" aria-label={a.label} title={a.label} onClick={() => onAction(row)}>
        <Icon name="arrow-right" size={14} />
      </button>
    )
  const href = safeHref(a.href)
  return href ? (
    <a className="dui-insight__action" href={href} aria-label={a.label} title={a.label}>
      <Icon name="arrow-right" size={14} />
    </a>
  ) : (
    <span className="dui-insight__action-yer" aria-hidden="true" />
  )
}

/** Satırın (i) gövdesi: tam cümle + dayanak + kapsama + ek not — metin AYNEN (yalnız yeri değişti). */
function RowInfo({ row, extra }: { row: InsightRow; extra?: ReactNode }) {
  return (
    <Bilgi label={`${row.sentence}: dayanak`} align="end" testId={`icgoru-dayanak-${row.key}`}>
      <p className="dui-insight__full">{row.sentence}</p>
      {extra}
    </Bilgi>
  )
}

function InsightItem({
  row,
  rank,
  formatValue,
  onAction,
  lockedHelp,
}: {
  row: InsightRow
  rank: number
  formatValue: (row: InsightRow) => string | null
  onAction?: (row: InsightRow) => void
  lockedHelp: ReactNode
}) {
  const cov = coverageText(row.coverage)

  if (row.status === 'kilitli') {
    return (
      <li className="dui-insight__row dui-insight__row--kilitli" data-status="kilitli">
        <span className="dui-insight__mark" aria-hidden="true">
          <Icon name="lock" size={12} />
        </span>
        <span className="dui-insight__name" title={row.sentence}>
          {row.sentence}
        </span>
        <span className="dui-insight__side">
          <span className="dui-insight__state-text">kilitli</span>
        </span>
        <RowInfo
          row={row}
          extra={
            <>
              <p className="dui-insight__basis">
                <span className="dui-sr">kilitli: </span>
                {row.column ? (
                  <>
                    <b className="dui-insight__col">{row.column}</b> sütunu gelince açılır
                  </>
                ) : (
                  'gereken sütun yüklenince açılır'
                )}
              </p>
              <div className="dui-insight__help">{lockedHelp}</div>
            </>
          }
        />
        <ActionView row={row} onAction={onAction} />
      </li>
    )
  }
  if (row.status === 'hesaplanamaz') {
    return (
      <li className="dui-insight__row dui-insight__row--hesaplanamaz" data-status="hesaplanamaz">
        <span className="dui-insight__mark" aria-hidden="true">
          <Icon name="circle-dashed" size={12} />
        </span>
        <span className="dui-insight__name" title={row.sentence}>
          {row.sentence}
        </span>
        <span className="dui-insight__side">
          <span className="dui-insight__state-text">hesaplanamaz</span>
        </span>
        <RowInfo
          row={row}
          extra={
            <>
              <p className="dui-insight__basis">hesaplanamaz{row.reason ? ` · ${row.reason}` : ''}</p>
              {cov && <p className="dui-insight__cov">{cov}</p>}
            </>
          }
        />
        <span className="dui-insight__action-yer" aria-hidden="true" />
      </li>
    )
  }
  const v = isNum(row.value) ? formatValue(row) : null
  if (v === null) {
    // veri yok (satır): kayıt yok — sıra numarası, ton rengi ve sayı YOK
    return (
      <li className="dui-insight__row dui-insight__row--veriyok" data-status="veri-yok">
        <span className="dui-insight__mark" aria-hidden="true">
          <Icon name="inbox" size={12} />
        </span>
        <span className="dui-insight__name" title={row.sentence}>
          {row.sentence}
        </span>
        <span className="dui-insight__side">
          <span className="dui-nodata">veri yok</span>
        </span>
        <RowInfo row={row} extra={<p className="dui-insight__basis">{row.reason || row.basis}</p>} />
        <ActionView row={row} onAction={onAction} />
      </li>
    )
  }
  return (
    <li className={`dui-insight__row dui-insight__row--${row.tone}`} data-status="hesaplandi" data-tone={row.tone}>
      <span className={`dui-isaret dui-isaret--${row.tone}`} aria-hidden="true" />
      <span className="dui-insight__sentence" title={row.sentence}>
        <span className="dui-insight__rank dui-sr">
          {rank} · {TONE_TEXT[row.tone]} ·{' '}
        </span>
        {row.sentence}
      </span>
      <span className="dui-insight__side">
        <span className="dui-insight__value dui-num">{v}</span>
        {row.unit && <span className="dui-insight__unit">{row.unit}</span>}
      </span>
      <RowInfo
        row={row}
        extra={
          <>
            <p className="dui-insight__basis">dayanak: {row.basis}</p>
            {cov && <p className="dui-insight__extra">{cov}</p>}
          </>
        }
      />
      <ActionView row={row} onAction={onAction} />
    </li>
  )
}
