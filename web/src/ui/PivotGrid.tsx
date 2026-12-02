import type { ReactNode } from 'react'
import { turDavranisi } from './sutunTurleri'
import type { SutunTuru } from './tabloKurali'

function pivotHiza(tur: SutunTuru | undefined): string {
  const h = tur ? turDavranisi(tur).hiza : 'start'
  return h === 'end' ? 'dui-pivot__end' : h === 'center' ? 'dui-pivot__orta' : ''
}

/**
 * Satır × sütun grubu ızgarası (Denk UI · Mesaj 20 önerisi): solda SABİT sütunlar (yatay kaydırmada yerinde kalır),
 * sağda her grup için alt sütunlar (ör. birim · tutar · tarih); başlık üstte, özet satırları altta yapışık. Grup
 * başlığı düğmedir (`onOpen`); `vurgu` grubu sakin zeminle ayırır. Değer hesaplamaz, yalnız çizer — alan bağımsız.
 */
export interface PivotFixed {
  key: string
  header: ReactNode
  width: number
  /** Tur 56: hiza YALNIZ türden (sayı/tutar sağ · kod/tarih/durum orta · metin sol) */
  tur?: SutunTuru
}
export interface PivotGroup {
  key: string
  header: ReactNode
  /** başlık düğmesinin ipucu ve erişilebilir adı */
  title?: string
  onOpen?: () => void
  vurgu?: boolean
  /** başlık düğmesinin altında, düğme DIŞINDA (ör. (i) düğmesi iç içe düğme olmasın) */
  extra?: ReactNode
  sub: { key: string; header: ReactNode; width: number }[]
}
export interface PivotRow {
  key: string
  fixed: ReactNode[]
  /** grup anahtarı → alt sütun hücreleri (yoksa grup tek "boş" hücreyle kapanır; tek öğe = tüm alt sütunlara yayılır) */
  cells: Record<string, ReactNode[] | undefined>
  /** grup yokken yazılacak (ör. "değer yok") */
  empty?: ReactNode
  /** boş hücreler taralı zeminle (bilinmeyen değer gizlenmez, "veri yok" olarak görünür) */
  tarali?: boolean
  /** özet bölümünde ara başlık: tek hücre tüm genişliğe yayılır (`fixed[0]` metni) */
  bolum?: boolean
}

export function PivotGrid({
  fixed,
  groups,
  rows,
  ara,
  foot,
  label,
  testId,
}: {
  fixed: PivotFixed[]
  groups: PivotGroup[]
  rows: PivotRow[]
  /** gövdenin altında, YAPIŞIK OLMAYAN özet satırları (gövdeyle kayar; çok satırlı blok yapışık altlığı şişirmesin) */
  ara?: PivotRow[]
  foot?: PivotRow[]
  label: string
  testId?: string
}) {
  const sol: number[] = []
  fixed.reduce((a, f) => {
    sol.push(a)
    return a + f.width
  }, 0)
  const sabit = (i: number, son: boolean) => ({
    className: ['dui-pivot__fixed', son ? 'dui-pivot__fixed--son' : '', pivotHiza(fixed[i]?.tur)].join(' ').trim(),
    style: { left: sol[i], width: fixed[i]?.width, minWidth: fixed[i]?.width, maxWidth: fixed[i]?.width },
  })
  const satir = (r: PivotRow, tag: 'td' | 'th') =>
    groups.map((g, gi) => {
      const c = r.cells[g.key]
      const cls = (j: number) => ['dui-pivot__cell', j === 0 ? 'dui-pivot__grup-bas' : '', g.vurgu ? 'dui-pivot__vurgu' : ''].join(' ').trim()
      if (!c)
        return tag === 'td' ? (
          <td key={g.key} colSpan={g.sub.length} className={`${cls(0)} dui-pivot__bos${r.tarali ? ' dui-pivot__bos--tarali' : ''}`}>
            {r.empty}
          </td>
        ) : (
          <th key={g.key} colSpan={g.sub.length} className={`${cls(0)} dui-pivot__bos`} />
        )
      if (c.length === 1 && g.sub.length > 1)
        return (
          <td key={g.key} colSpan={g.sub.length} className={cls(0)}>
            {c[0]}
          </td>
        )
      return g.sub.map((s, j) =>
        tag === 'td' ? (
          <td key={`${gi}-${s.key}`} className={cls(j)}>
            {c[j]}
          </td>
        ) : (
          <th key={`${gi}-${s.key}`} className={cls(j)} scope="col">
            {c[j]}
          </th>
        ),
      )
    })
  const ozetSatiri = (r: PivotRow) =>
    r.bolum ? (
      <tr key={r.key} className="dui-pivot__bolum">
        <th scope="rowgroup" colSpan={fixed.length + groups.reduce((a, g) => a + g.sub.length, 0)} className="dui-pivot__bolum-bas">
          {r.fixed[0]}
        </th>
      </tr>
    ) : (
      <tr key={r.key}>
        <th scope="row" colSpan={fixed.length} className="dui-pivot__fixed dui-pivot__fixed--son dui-pivot__foot-bas" style={{ left: 0 }}>
          {r.fixed[0]}
        </th>
        {satir(r, 'td')}
      </tr>
    )
  return (
    <div className="dui-pivot" data-testid={testId}>
      <table className="dui-pivot__table" aria-label={label}>
        <thead>
          <tr>
            {fixed.map((f, i) => (
              <th key={f.key} rowSpan={2} scope="col" {...sabit(i, i === fixed.length - 1)}>
                {f.header}
              </th>
            ))}
            {groups.map((g) => (
              <th key={g.key} colSpan={g.sub.length} scope="colgroup" className={['dui-pivot__grup', 'dui-pivot__grup-bas', g.vurgu ? 'dui-pivot__vurgu' : ''].join(' ').trim()}>
                {g.onOpen ? (
                  <button type="button" className="dui-pivot__grup-btn" title={g.title} onClick={g.onOpen}>
                    {g.header}
                  </button>
                ) : (
                  g.header
                )}
                {g.extra && <div className="dui-pivot__grup-ek">{g.extra}</div>}
              </th>
            ))}
          </tr>
          <tr>
            {groups.flatMap((g) =>
              g.sub.map((s, j) => (
                <th key={`${g.key}-${s.key}`} scope="col" className={['dui-pivot__alt', j === 0 ? 'dui-pivot__grup-bas' : '', g.vurgu ? 'dui-pivot__vurgu' : ''].join(' ').trim()} style={{ minWidth: s.width }}>
                  {s.header}
                </th>
              )),
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              {r.fixed.map((v, i) => (
                <td key={fixed[i]?.key ?? i} {...sabit(i, i === fixed.length - 1)}>
                  {v}
                </td>
              ))}
              {satir(r, 'td')}
            </tr>
          ))}
        </tbody>
        {ara && ara.length > 0 && <tbody className="dui-pivot__ara">{ara.map(ozetSatiri)}</tbody>}
        {foot && foot.length > 0 && <tfoot>{foot.map(ozetSatiri)}</tfoot>}
      </table>
    </div>
  )
}
