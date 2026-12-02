import { useId, useState, type ReactNode } from 'react'
import { Icon, type IconName } from './Icon'

/**
 * Değişiklik kümesi görünümü (tasarım m11b-fark): üç büyük toplam, gruplu alan tablosu (açılır ayrıntı), önce → sonra
 * örnek tablosu ve taralı not kutusu. İş alanı kelimesi içermez; metinleri ve sayıları çağıran verir.
 */

export type ChangeTone = 'plain' | 'warning' | 'accent'

export interface ChangeTotal {
  label: string
  value: number | null
  tone?: ChangeTone
  /** Tur 63-H: önce → sonra hücresi — verilince önceki değer soluk, ok, sonraki değer yazılır (null = "veri yok") */
  from?: number | null
  /** sayı biçimi (verilmezse tam sayı tr-TR); null değer biçimlenmez, "veri yok" yazılır */
  format?: (n: number) => string
  /** değerin yanındaki kısa birim (ör. para birimi, ölçü birimi) */
  unit?: string
  /** hücrenin alt satırı (fark, not) */
  note?: ReactNode
  /** Tur 63-H: çok satırlı hücre (ör. birim başına) — her satır kendi etiketi ve önce → sonra'sı; varsa `value` yerine */
  lines?: ChangeTotalLine[]
}

export interface ChangeTotalLine {
  key: string
  label: string
  from: number | null
  value: number | null
  note?: string
}

const fmt = (n: number | null) => (n === null ? null : new Intl.NumberFormat('tr-TR').format(n))
const yok = <span className="dui-nodata">veri yok</span>

function deger(v: number | null, f?: (n: number) => string): ReactNode {
  if (v === null) return yok
  return f ? f(v) : fmt(v)
}

/**
 * Büyük sayılar — başlık cümlesinin sağında (`row`) ya da önce → sonra ızgarası (`grid`, telefonda iki sütun).
 * Bilinmeyen değer "veri yok" yazar, 0 yazmaz.
 */
export function ChangeTotals({ items, label, layout = 'row' }: { items: ChangeTotal[]; label: string; layout?: 'row' | 'grid' }) {
  return (
    <dl className={layout === 'grid' ? 'dui-chg-totals dui-chg-totals--grid' : 'dui-chg-totals'} aria-label={label}>
      {items.map((t) => (
        <div key={t.label} className="dui-chg-totals__item" data-tone={t.tone ?? 'plain'} data-kind={t.lines ? 'lines' : t.from !== undefined ? 'shift' : undefined}>
          <dt>{t.label}</dt>
          {t.lines ? (
            <dd className="dui-chg-totals__lines">
              {t.lines.map((l) => (
                <span key={l.key} className="dui-chg-totals__line dui-num">
                  <span className="dui-chg-totals__lab">{l.label}</span>
                  <span className="dui-chg-totals__from">{deger(l.from, t.format)}</span>
                  <Icon name="arrow-right" size={12} />
                  <strong>{deger(l.value, t.format)}</strong>
                  {l.note && <span className="dui-chg-totals__note">{l.note}</span>}
                </span>
              ))}
            </dd>
          ) : (
            <dd className="dui-num">
              {t.from !== undefined && (
                <>
                  <span className="dui-chg-totals__from">{deger(t.from, t.format)}</span>
                  <Icon name="arrow-right" size={12} />
                </>
              )}
              <span>{deger(t.value, t.format)}</span>
              {t.unit && t.value !== null && <span className="dui-chg-totals__unit">{t.unit}</span>}
            </dd>
          )}
          {t.note && <dd className="dui-chg-totals__note">{t.note}</dd>}
        </div>
      ))}
    </dl>
  )
}

export interface ChangeColumn {
  label: string
  tone?: ChangeTone
}

export interface ChangeRow {
  key: string
  label: ReactNode
  sub?: ReactNode
  tag?: { icon: IconName; text: string }
  /** önceki bağ (üstü çizili) ve yeni bağ */
  from: ReactNode
  to: ReactNode
  /** sütun sırasıyla sayılar; 0 ya da null "—" */
  counts: (number | null)[]
  /** açılınca görünen ayrıntı; yoksa satır açılmaz */
  detail?: ReactNode
  defaultOpen?: boolean
}

export interface ChangeGroup {
  key: string
  title: string
  note?: ReactNode
  rows: ChangeRow[]
}

/** Gruplu değişiklik tablosu. Grup başlığı tam genişlik satır; satır başına açılır ayrıntı (aria-expanded). */
export function ChangeTable({ label, head, from, columns, groups }: { label: string; head: string; from: string; columns: ChangeColumn[]; groups: ChangeGroup[] }) {
  return (
    <div className="dui-chg" role="table" aria-label={label} style={{ ['--dui-chg-cols' as string]: columns.length }}>
      <div className="dui-chg__head" role="row">
        <span role="columnheader">{head}</span>
        <span role="columnheader">{from}</span>
        {columns.map((c) => (
          <span key={c.label} role="columnheader" className="dui-chg__num" data-tone={c.tone ?? 'plain'}>
            {c.label}
          </span>
        ))}
        <span aria-hidden="true" />
      </div>
      {groups
        .filter((g) => g.rows.length > 0)
        .map((g) => (
          <div key={g.key} role="rowgroup" aria-label={g.title}>
            <div className="dui-chg__group" role="row">
              <strong role="cell">{g.title}</strong>
              <span role="cell" className="dui-chg__groupnote">
                {g.note}
              </span>
            </div>
            {g.rows.map((r) => (
              <ChangeRowView key={r.key} row={r} columns={columns} />
            ))}
          </div>
        ))}
    </div>
  )
}

function ChangeRowView({ row, columns }: { row: ChangeRow; columns: ChangeColumn[] }) {
  const [open, setOpen] = useState(row.defaultOpen ?? false)
  const id = useId()
  const acilir = row.detail !== undefined
  return (
    <div className="dui-chg__item" data-open={acilir && open ? 'true' : undefined}>
      <div className="dui-chg__row" role="row">
        <span role="cell" className="dui-chg__label">
          <strong>{row.label}</strong>
          {row.sub && <span className="dui-chg__sub">{row.sub}</span>}
          {row.tag && (
            <span className="dui-chg__tag">
              <Icon name={row.tag.icon} size={12} /> {row.tag.text}
            </span>
          )}
        </span>
        <span role="cell" className="dui-chg__map">
          <s className="dui-chg__from">{row.from}</s>
          <span>{row.to}</span>
        </span>
        {columns.map((c, i) => {
          const v = row.counts[i] ?? null
          return (
            <span key={c.label} role="cell" className="dui-chg__num dui-num" data-tone={v ? (c.tone ?? 'plain') : 'none'}>
              {v ? fmt(v) : '—'}
            </span>
          )
        })}
        <span role="cell" className="dui-chg__toggle">
          {acilir && (
            <button type="button" className="dui-btn dui-btn--ghost dui-btn--icon" aria-expanded={open} aria-controls={id} aria-label={open ? 'Ayrıntıyı kapat' : 'Ayrıntıyı aç'} onClick={() => setOpen(!open)}>
              <Icon name={open ? 'chevron-up' : 'chevron-down'} size={16} />
            </button>
          )}
        </span>
      </div>
      {acilir && open && (
        <div className="dui-chg__detail" id={id}>
          {row.detail}
        </div>
      )}
    </div>
  )
}

export interface ValueShiftRow {
  key: string
  ref: ReactNode
  before: ReactNode
  after: ReactNode
  /** sonrası boş: vurgulu "boş" yazılır */
  afterEmpty?: boolean
}

/** Önce → sonra örnek tablosu (önce üstü çizili). */
export function ValueShift({ label, refHead, rows, foot }: { label: string; refHead: string; rows: ValueShiftRow[]; foot?: ReactNode }) {
  return (
    <div className="dui-vshift">
      <table aria-label={label}>
        <thead>
          <tr>
            <th>{refHead}</th>
            <th className="dui-vshift__end">Önce</th>
            <th aria-hidden="true" />
            <th className="dui-vshift__end">Sonra</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              <td className="dui-num">{r.ref}</td>
              <td className="dui-vshift__end dui-num">
                <s>{r.before}</s>
              </td>
              <td className="dui-vshift__arrow" aria-label="sonra">
                <Icon name="arrow-right" size={13} />
              </td>
              <td className="dui-vshift__end dui-num" data-empty={r.afterEmpty ? 'true' : undefined}>
                {r.after}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {foot && <p className="dui-vshift__foot">{foot}</p>}
    </div>
  )
}

/** Taralı, kesik kenarlı not kutusu: sayılara girmeyen ya da işlem dışı kalan kalemler. */
export function HatchPanel({ title, sub, end, children, label }: { title: ReactNode; sub?: ReactNode; end?: ReactNode; children: ReactNode; label?: string }) {
  return (
    <section className="dui-hatchpanel" aria-label={label}>
      <header className="dui-hatchpanel__head">
        <strong>{title}</strong>
        {sub && <span className="dui-hatchpanel__sub">{sub}</span>}
        {end && <span className="dui-hatchpanel__end dui-num">{end}</span>}
      </header>
      {children}
    </section>
  )
}

/** Değişiklik başlığı: üst etiket, karar cümlesi, alt satır ve sağda toplamlar. */
export function ChangeHeader({ eyebrow, title, sub, totals }: { eyebrow?: ReactNode; title: ReactNode; sub?: ReactNode; totals?: ReactNode }) {
  return (
    <header className="dui-chg-header">
      <div className="dui-chg-header__text">
        {eyebrow && <span className="dui-chg-header__eyebrow">{eyebrow}</span>}
        <h2 className="dui-chg-header__title">{title}</h2>
        {sub && <p className="dui-chg-header__sub">{sub}</p>}
      </div>
      {totals}
    </header>
  )
}
