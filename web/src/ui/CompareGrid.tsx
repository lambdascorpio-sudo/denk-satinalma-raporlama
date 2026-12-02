import { useRef, useState, type ReactNode } from 'react'
import { Icon, type IconName } from './Icon'

/** Hücre işareti: yalnız çağıran verir (bileşen hesaplamaz). */
export type CompareMark = 'best' | 'worst' | 'opportunity' | ''
/** Sütun çizgi deseni — grafik çizgisiyle aynı (renk tek başına anlam taşımaz). */
export type ComparePattern = 'solid' | 'dash' | 'dot' | 'dashdot' | 'long' | 'dense'

export const COMPARE_PATTERNS: readonly ComparePattern[] = ['solid', 'dash', 'dot', 'dashdot', 'long', 'dense']
/** SVG çizgi deseni (stroke-dasharray); grafik ile başlık örneği aynı değeri kullanır. */
export const PATTERN_DASH: Record<ComparePattern, string | undefined> = {
  solid: undefined,
  dash: '6 4',
  dot: '1.5 3',
  dashdot: '7 3 1.5 3',
  long: '12 4',
  dense: '3 2',
}

export interface CompareColumn {
  id: string
  /** sütun harfi (A–F) — grafikte çizgi ucunda da yazar */
  letter: string
  title: ReactNode
  meta?: ReactNode
  pattern?: ComparePattern
  /** kayıt bulunamadı / görünmüyor: sütun KALIR, hücreler boş durum */
  missing?: boolean
  onOpen?: () => void
  onRemove?: () => void
}

export interface CompareCell {
  /** null → boş durum (çizgili zemin + `empty` ya da "veri yok") */
  value: ReactNode | null
  sub?: ReactNode
  mark?: CompareMark
  /** düz metin değer (ör. durum adı): sayı yazı tipi kullanılmaz */
  plain?: boolean
  /** değer yokken yazılacak metin (ör. "tek kaynak") */
  empty?: ReactNode
}

export type CompareRow = { group: string } | { key: string; label: ReactNode; basis?: ReactNode; values: CompareCell[] }

const MARK_ICON: Record<Exclude<CompareMark, ''>, IconName> = { best: 'check', worst: 'triangle-alert', opportunity: 'lightbulb' }
const DEFAULT_MARKS: Record<Exclude<CompareMark, ''>, string> = { best: 'en iyi', worst: 'en kötü', opportunity: 'en büyük fırsat' }

/** Sütun deseni örneği (başlıkta; grafik çizgisiyle aynı desen). */
export function PatternSwatch({ pattern }: { pattern: ComparePattern }) {
  return (
    <svg className="dui-cmp__swatch" width="22" height="8" viewBox="0 0 22 8" aria-hidden="true">
      <line x1="1" x2="21" y1="4" y2="4" strokeDasharray={PATTERN_DASH[pattern]} />
    </svg>
  )
}

function MarkText({ mark, labels }: { mark: CompareMark | undefined; labels: Record<Exclude<CompareMark, ''>, string> }) {
  if (!mark) return null
  return (
    <span className={`dui-cmp__mark dui-cmp__mark--${mark}`} data-mark={mark}>
      <Icon name={MARK_ICON[mark]} size={12} />
      {labels[mark]}
    </span>
  )
}

function CellView({ cell, emptyText, labels }: { cell: CompareCell | undefined; emptyText: string; labels: Record<Exclude<CompareMark, ''>, string> }) {
  if (!cell || cell.value === null || cell.value === undefined) {
    return (
      <span className="dui-cmp__empty" data-empty="true">
        <span className="dui-num">{cell?.empty ?? emptyText}</span>
        {cell?.sub && <span className="dui-cmp__sub">{cell.sub}</span>}
      </span>
    )
  }
  return (
    <>
      <span className="dui-cmp__val">
        <span className={cell.plain ? undefined : 'dui-num'}>{cell.value}</span>
        <MarkText mark={cell.mark} labels={labels} />
      </span>
      {cell.sub && <span className="dui-cmp__sub">{cell.sub}</span>}
    </>
  )
}

function Head({ c, letter = true }: { c: CompareColumn; letter?: boolean }) {
  return (
    <div className="dui-cmp__head">
      <span className="dui-cmp__letter">
        {letter && c.letter}
        {c.pattern && <PatternSwatch pattern={c.pattern} />}
      </span>
      {c.onOpen && !c.missing ? (
        <button type="button" className="dui-cmp__title dui-cmp__title--link" onClick={c.onOpen}>
          {c.title}
        </button>
      ) : (
        <span className="dui-cmp__title">{c.title}</span>
      )}
      {c.meta && <span className="dui-cmp__meta">{c.meta}</span>}
      {c.onRemove && (
        <button type="button" className="dui-cmp__remove" onClick={c.onRemove} aria-label={`${c.letter} sütununu çıkar`} title="Sütunu çıkar">
          <Icon name="x" size={14} />
        </button>
      )}
    </div>
  )
}

/**
 * Karşılaştırma ızgarası (mesaj12 R2): yan yana sütun, aynı satırlar, sabit satır adları. En çok 6 sütun (fazlası çağıranın
 * işi değil — kapalı). İşaret yalnız çağıranın verdiği `mark` ile; renk tek başına kalmaz (simge + yazı). Değer yoksa
 * çizgili zemin + "veri yok" (0 değil). `layout="cards"`: dar ekranda sütunlar yatay kaydırılan kartlar + sayfa göstergesi.
 */
export function CompareGrid({
  columns,
  rows,
  label,
  emptyText = 'veri yok',
  markLabels = DEFAULT_MARKS,
  layout = 'grid',
  footer,
}: {
  columns: CompareColumn[]
  rows: CompareRow[]
  label: string
  emptyText?: string
  markLabels?: Record<Exclude<CompareMark, ''>, string>
  layout?: 'grid' | 'cards'
  footer?: ReactNode
}) {
  const scroller = useRef<HTMLDivElement>(null)
  const [at, setAt] = useState(0)
  if (layout === 'cards') {
    return (
      <div className="dui-cmp dui-cmp--cards" data-testid="karsilastir-izgara">
        <div className="dui-cmp__dots" aria-hidden="true">
          {columns.map((c, i) => (
            <span key={c.id} className={i === at ? 'dui-cmp__dot dui-cmp__dot--on' : 'dui-cmp__dot'} />
          ))}
        </div>
        <div
          className="dui-cmp__track"
          ref={scroller}
          role="region"
          aria-label={label}
          tabIndex={0}
          onScroll={(e) => {
            const el = e.currentTarget
            const w = el.firstElementChild instanceof HTMLElement ? el.firstElementChild.offsetWidth : el.clientWidth
            if (w > 0) setAt(Math.min(columns.length - 1, Math.round(el.scrollLeft / w)))
          }}
        >
          {columns.map((c, ci) => (
            <section key={c.id} className={c.missing ? 'dui-cmp__card dui-cmp__card--missing' : 'dui-cmp__card'} aria-label={`${c.letter} · ${ci + 1} / ${columns.length}`}>
              <span className="dui-cmp__pos dui-num">
                {c.letter} · {ci + 1} / {columns.length}
              </span>
              <Head c={c} letter={false} />
              <dl className="dui-cmp__list">
                {rows.map((r, ri) =>
                  'group' in r ? (
                    <dt key={`g${ri}`} className="dui-cmp__cardgroup">
                      {r.group}
                    </dt>
                  ) : (
                    <div key={r.key} className="dui-cmp__cardrow">
                      <dt>{r.label}</dt>
                      <dd className={r.values[ci]?.value === null || r.values[ci] === undefined ? 'dui-cmp__cell dui-cmp__cell--empty' : 'dui-cmp__cell'}>
                        <CellView cell={r.values[ci]} emptyText={emptyText} labels={markLabels} />
                      </dd>
                    </div>
                  ),
                )}
              </dl>
            </section>
          ))}
        </div>
        {footer && <p className="dui-cmp__foot">{footer}</p>}
      </div>
    )
  }
  return (
    <div className="dui-cmp" data-testid="karsilastir-izgara">
      <table className="dui-cmp__table" aria-label={label}>
        <thead>
          <tr>
            <td className="dui-cmp__corner" />
            {columns.map((c) => (
              <th key={c.id} scope="col" className={c.missing ? 'dui-cmp__col dui-cmp__col--missing' : 'dui-cmp__col'}>
                <Head c={c} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, ri) =>
            'group' in r ? (
              <tr key={`g${ri}`} className="dui-cmp__group">
                <th scope="colgroup" colSpan={columns.length + 1}>
                  {r.group}
                </th>
              </tr>
            ) : (
              <tr key={r.key} data-row={r.key}>
                <th scope="row" className="dui-cmp__label">
                  {r.label}
                  {r.basis && <span className="dui-cmp__sub">{r.basis}</span>}
                </th>
                {columns.map((c, ci) => {
                  const cell = r.values[ci]
                  const empty = !cell || cell.value === null || cell.value === undefined
                  const cls = ['dui-cmp__cell', empty ? 'dui-cmp__cell--empty' : '', cell?.mark ? `dui-cmp__cell--${cell.mark}` : ''].filter(Boolean).join(' ')
                  return (
                    <td key={c.id} className={cls}>
                      <CellView cell={cell} emptyText={emptyText} labels={markLabels} />
                    </td>
                  )
                })}
              </tr>
            ),
          )}
        </tbody>
      </table>
      {footer && <p className="dui-cmp__foot">{footer}</p>}
    </div>
  )
}
