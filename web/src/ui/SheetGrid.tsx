import { memo, useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { useEkrandaTut } from './ekrandaTut'
import { DND_MIME, DropArea } from './DragDrop'
import { Icon } from './Icon'
import { useYapisikBaslik } from './useMedia'

/**
 * Sayfa ızgarası — sütun başlığının ÜSTÜNDE bir denetim bölgesi taşıyan iki yönde kayan tablo (Denk UI, Mesaj 19).
 *   - Üst bölge (`top`): dar bir denetim (ör. seçici) + tek satır işaret; başlık satırıyla birlikte üstte sabit kalır.
 *   - İlk sütun (satır numarası) solda sabit; numaraya tıklayınca satır eylemi (`rowAction`) açılır.
 *   - Hücre işareti (`mark`): köşede küçük kırmızı üçgen + hafif zemin; neden ipucunda ve ekran okuyucuda.
 *   - Şerit (`strip`): ardışık gizli sütunlar tek dar sütunda toplanır; tıklayınca açılır.
 *   - Sütun bırakma (`drop`): sürüklenen bir öğe başlığa bırakılabilir.
 * İş alanı bilgisi içermez; metinler çağırandan gelir. DB/dosya metni yalnız React metin düğümü olarak girer.
 */
export interface SheetColumn {
  kind: 'column'
  key: number
  /** başlığın üstündeki denetim bölgesi (seçici + işaret) */
  top?: ReactNode
  /** başlık hücresinin içeriği */
  head: ReactNode
  /** başlık adının üstündeki küçük soluk satır (ör. sütun harfi · eşlenen alan) */
  headSub?: ReactNode
  /** başlık tıklanabilir: ui düğmesi çizer (sayfa ham düğme yazmaz) — `label` erişilebilir ad */
  headButton?: { label: string; title?: string; onClick: () => void; onFocus?: () => void }
  highlight?: boolean
  dim?: boolean
  testId?: string
  onEnter?: () => void
  drop?: { accepts: (payload: string) => boolean; onDrop: (payload: string) => void; label: string }
}
export interface SheetStrip {
  kind: 'strip'
  key: string
  /** görünen kısa ad (ör. "A–E") */
  label: string
  count: number
  /** erişilebilir ad */
  title: string
  onOpen: () => void
}
export interface SheetRow {
  key: string | number
  /** satır numarası (görünen) */
  num: ReactNode
  /** numaranın altında küçük not (ör. "ilk", "en büyük X") */
  note?: ReactNode
  /** numaranın önünde kısa etiket (ör. dosya numarası "3/12") */
  lead?: ReactNode
  /** sütun anahtarı → değer */
  cells: readonly string[]
  /** tüm sütunlara yayılan metin (ör. başlığın üstündeki sönük satır) — verilirse `cells` kullanılmaz */
  span?: string
  dim?: boolean
  warn?: boolean
  /** altında kalın çizgi (ör. başlık satırı sınırı) */
  rule?: boolean
}
export interface SheetRowAction {
  label: string
  /** true → kullanılabilir; metin → kullanılamaz ve nedeni */
  can: (row: SheetRow) => true | string
  run: (row: SheetRow) => void
}

/** Gövdenin girdisi: sütun vurgusu GİRMEZ (vurgu `<col>` ile boyanır) — üzerinde gezinmek gövdeyi yeniden çizmez. */
interface GovdeGirdisi {
  sutunlar: readonly { kind: 'column' | 'strip'; key: number | string; dim?: boolean }[]
  rows: SheetRow[]
  /** satır × sütun hücre işareti (null/boş: işaret yok) */
  isaretler: (string | null)[][]
  /** satır eylemi: etiket + satır başına izin; çalıştırma ref üzerinden (`calistir`) */
  eylem: { label: string; izin: (true | string)[] } | null
  menu: string | number | null
  setMenu: (m: string | number | null) => void
  calistir: (r: SheetRow) => void
  genislik: number
}
function ayniDizi<T>(a: readonly T[], b: readonly T[], esit: (x: T, y: T) => boolean = Object.is): boolean {
  if (a.length !== b.length) return false
  for (let i = 0; i < a.length; i++) if (!esit(a[i] as T, b[i] as T)) return false
  return true
}
const ayniSatir = (a: SheetRow, b: SheetRow) =>
  a.key === b.key && a.num === b.num && a.note === b.note && a.lead === b.lead && a.cells === b.cells && a.span === b.span && a.dim === b.dim && a.warn === b.warn && a.rule === b.rule
/** İçerik eşitse gövde yeniden çizilmez — çağıran her çizimde yeni dizi/fonksiyon üretse de (ör. yalnız sütun vurgusu değişti). */
export function govdeEsit(o: GovdeGirdisi, y: GovdeGirdisi): boolean {
  return (
    o.menu === y.menu &&
    o.genislik === y.genislik &&
    o.setMenu === y.setMenu &&
    o.calistir === y.calistir &&
    ayniDizi(o.sutunlar, y.sutunlar, (a, b) => a.kind === b.kind && a.key === b.key && !!a.dim === !!b.dim) &&
    ayniDizi(o.rows, y.rows, ayniSatir) &&
    ayniDizi(o.isaretler, y.isaretler, (a, b) => ayniDizi(a, b)) &&
    (o.eylem === y.eylem || (!!o.eylem && !!y.eylem && o.eylem.label === y.eylem.label && ayniDizi(o.eylem.izin, y.eylem.izin)))
  )
}

const Govde = memo(function Govde({ sutunlar, rows, isaretler, eylem, menu, setMenu, calistir, genislik }: GovdeGirdisi) {
  const menuTut = useEkrandaTut<HTMLSpanElement>()
  return (
    <tbody>
      {rows.map((r, ri) => {
        const izin = eylem ? (eylem.izin[ri] ?? null) : null
        return (
          <tr key={r.key} className={[r.warn ? 'dui-ptable__row--warn' : '', r.rule ? 'dui-sheetgrid__rule' : ''].join(' ').trim() || undefined} data-soluk={r.dim ? 'true' : undefined}>
            <td className="dui-sheetgrid__num">
              {r.lead && <span className="dui-sheetgrid__lead">{r.lead}</span>}
              {eylem ? (
                <button
                  type="button"
                  className="dui-ptable__colbtn"
                  aria-haspopup="menu"
                  aria-expanded={menu === r.key}
                  aria-label={`Satır ${typeof r.num === 'string' || typeof r.num === 'number' ? r.num : ''}: eylemler`}
                  onClick={() => setMenu(menu === r.key ? null : r.key)}
                >
                  <span className="dui-num">{r.num}</span>
                </button>
              ) : (
                <span className="dui-num">{r.num}</span>
              )}
              {r.note && (
                <span className="dui-ptable__sub dui-sheetgrid__note" title={typeof r.note === 'string' ? r.note : undefined}>
                  {r.note}
                </span>
              )}
              {eylem && menu === r.key && (
                <span ref={menuTut} className="dui-pop__panel dui-pop__panel--start dui-sheetgrid__menu" role="menu">
                  <button
                    type="button"
                    role="menuitem"
                    className="dui-sheetgrid__menuitem"
                    disabled={izin !== true}
                    title={izin !== true ? (izin ?? undefined) : undefined}
                    onClick={() => {
                      setMenu(null)
                      calistir(r)
                    }}
                  >
                    <Icon name="heading" size={14} /> {eylem.label}
                  </button>
                  {izin !== true && <span className="dui-card__sub">{izin}</span>}
                </span>
              )}
            </td>
            {r.span !== undefined ? (
              <td colSpan={genislik - 1} className="dui-sheetgrid__span">
                {r.span}
              </td>
            ) : (
              sutunlar.map((c) => {
                if (c.kind === 'strip') return <td key={c.key} className="dui-sheetgrid__strip" aria-hidden="true" />
                const k = c.key as number
                const v = r.cells[k] ?? ''
                const neden = isaretler[ri]?.[k] ?? null
                return (
                  <td key={c.key} data-soluk={c.dim ? 'true' : undefined} data-hata={neden ? 'true' : undefined} title={neden ?? undefined}>
                    <span className="dui-num">{v}</span>
                    {neden && <span className="dui-sr">{` — ${neden}`}</span>}
                  </td>
                )
              })
            )}
          </tr>
        )
      })}
    </tbody>
  )
}, govdeEsit)

/** kaydırma bittikten sonra bu süre (ms) içinde imlecin altına giren sütun vurgulanmaz */
const KAYDIRMA_SUSKUNLUGU = 150

/** Başlık hücresi: alt satır (`headSub`) + ad; `headButton` varsa ikisi tek düğmede (sütun kartı / alan seçimi). */
function basHucresi(c: SheetColumn): ReactNode {
  const ic = (
    <>
      {c.headSub !== undefined && <span className="dui-ptable__sub">{c.headSub}</span>}
      {c.head}
    </>
  )
  if (!c.headButton) return c.headSub !== undefined ? ic : c.head
  const b = c.headButton
  return (
    <button type="button" className="dui-ptable__colbtn" aria-label={b.label} title={b.title} onClick={b.onClick} onFocus={b.onFocus}>
      {ic}
    </button>
  )
}

export function SheetGrid({
  label,
  columns,
  rows,
  mark,
  rowAction,
  numHead = 'satır',
  testId,
}: {
  label: string
  columns: (SheetColumn | SheetStrip)[]
  rows: SheetRow[]
  mark?: (row: SheetRow, col: number) => string | null
  rowAction?: SheetRowAction
  numHead?: string
  testId?: string
}) {
  const [menu, setMenu] = useState<string | number | null>(null)
  useEffect(() => {
    if (menu === null) return
    const esc = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      setMenu(null)
    }
    document.addEventListener('keydown', esc, true)
    return () => document.removeEventListener('keydown', esc, true)
  }, [menu])
  // üst denetim satırının gerçek yüksekliği: başlık satırı tam onun altına yapışır (sabit 58px tahmini üstünü örtüyordu)
  const wrapRef = useRef<HTMLDivElement>(null)
  const ustRef = useRef<HTMLTableRowElement>(null)
  useLayoutEffect(() => {
    const tr = ustRef.current
    const w = wrapRef.current
    if (!tr || !w) return
    const yaz = () => w.style.setProperty('--dui-sheetgrid-top', `${tr.getBoundingClientRect().height}px`)
    yaz()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(yaz)
    ro.observe(tr)
    return () => ro.disconnect()
  })
  // Tur 61-A3 (denetim Ş1): iç dikey kutu yok — başlık SAYFAYA göre yapışık. Kap yatayda taşmıyorsa `overflow-x: clip`
  // (kaydıran değil → CSS sticky sayfaya bağlanır); taşıyorsa yalnız yatay kayar ve başlık `--dui-tasar-dy` ile tutulur
  // (gruplu tablonun ortak kancası).
  // Tur 72 (karar: "satırlar aşağı çok uzuyor, kendi içinde kaysın, dibi sayfanın tabanına otursun; yatay çubuk çok altta
  // kalıyor"): ızgara KENDİ kutusunda iki yönde kayar, yüksekliği ekranın yapışık şerit altındaki boyu — yatay çubuk her
  // zaman görünür, başlıklar kutuya yapışır (sayfaya yapışma satırların üstüne biniyordu). Sayfa yapışması (61-A3) kapalı.
  // Tur 75 (karar: "hâlâ en alta inip sola kaydırıp tekrar yukarı çıkıyoruz; ekrana oturacak şekilde"): kutunun boyu,
  // sayfa EN ÜSTTEYKEN dibi ekranın dibine (yapışık alt çubuğun ve kartın kendi alt payının üstüne) oturacak kadardır —
  // yatay çubuk sayfa kaydırmadan görünür. Üstteki içerik ekranı neredeyse dolduruyorsa eski kurala düşer: sayfa bir kez
  // kayınca kutu yapışık şeridin altını doldurur. İçerik değişince (çip satırı vb.) yeniden ölçülür.
  useLayoutEffect(() => {
    const w = wrapRef.current
    if (!w) return
    let son = ''
    const yaz = () => {
      const r = w.getBoundingClientRect()
      const kart = w.closest('.dui-card')
      const kartPayi = kart ? Math.max(0, kart.getBoundingClientRect().bottom - r.bottom) : 0
      let altCubuk = 0
      document.querySelectorAll('.dui-footbar--sticky').forEach((e) => {
        altCubuk = Math.max(altCubuk, e.getBoundingClientRect().height)
      })
      const ustYapisik = parseFloat(getComputedStyle(w).getPropertyValue('--dui-sticky-top')) || 0
      const sigan = window.innerHeight - (r.top + window.scrollY) - kartPayi - altCubuk - 12
      const h = Math.round(sigan >= 300 ? sigan : Math.max(280, window.innerHeight - ustYapisik - altCubuk - 16))
      const v = `${h}px`
      if (v === son) return
      son = v
      w.style.setProperty('--dui-sheetgrid-h', v)
    }
    yaz()
    window.addEventListener('resize', yaz)
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => yaz())
    ro?.observe(document.body)
    return () => {
      window.removeEventListener('resize', yaz)
      ro?.disconnect()
    }
  }, [])
  const tasar = useYapisikBaslik(wrapRef, false)
  // satır eylemi her çizimde yeni fonksiyon olabilir: gövde ref üzerinden en sonuncusunu çağırır
  const eylemRef = useRef(rowAction)
  useLayoutEffect(() => {
    eylemRef.current = rowAction
  })
  const calistir = useCallback((r: SheetRow) => eylemRef.current?.run(r), [])
  // Kaydırırken imlecin altına kayan sütun "girdi" sayılmaz (tarayıcı kaydırma sonrası mouseover gönderir): her sütun
  // geçişinde vurgu → panonun yeniden çizimi kaydırmayı takılı yapıyordu (karar 2026-10-04 "kasıyor"). Fare gerçekten
  // hareket edince vurgu yine izler.
  const sonKaydirma = useRef(-Infinity)
  const gir = (f?: () => void) => (f ? () => performance.now() - sonKaydirma.current > KAYDIRMA_SUSKUNLUGU && f() : undefined)
  const ust = columns.some((c) => c.kind === 'column' && c.top)
  const genislik = columns.length + 1
  const isaretler = rows.map((r) => {
    const m: (string | null)[] = []
    if (!mark || r.span !== undefined) return m
    for (const c of columns) if (c.kind === 'column') m[c.key] = mark(r, c.key)
    return m
  })
  return (
    <div className={`dui-ptable-wrap dui-ptable-wrap--sheet dui-sheetgrid dui-sheetgrid--kutu${tasar ? ' dui-ptable-wrap--tasar' : ''}`} data-testid={testId} ref={wrapRef} onScroll={() => (sonKaydirma.current = performance.now())}>
      <table className="dui-ptable dui-ptable--sheet" aria-label={label}>
        <colgroup>
          <col />
          {columns.map((c) => (
            <col key={c.key} data-vurgu={c.kind === 'column' && c.highlight ? 'true' : undefined} />
          ))}
        </colgroup>
        <thead>
          {ust && (
            <tr className="dui-sheetgrid__top" ref={ustRef}>
              <td aria-hidden="true" />
              {columns.map((c) =>
                c.kind === 'strip' ? (
                  <td key={c.key} rowSpan={2} className="dui-sheetgrid__strip">
                    <button type="button" className="dui-sheetgrid__stripbtn" aria-label={c.title} title={c.title} onClick={c.onOpen}>
                      <span className="dui-num">{c.label}</span>
                      <span className="dui-num">{c.count}</span>
                    </button>
                  </td>
                ) : (
                  <td key={c.key} className="dui-sheetgrid__ctl" data-vurgu={c.highlight ? 'true' : undefined} onMouseEnter={gir(c.onEnter)}>
                    {c.top}
                  </td>
                ),
              )}
            </tr>
          )}
          <tr>
            <th scope="col">{numHead}</th>
            {columns.map((c) =>
              c.kind === 'strip' ? (
                ust ? null : (
                  <th key={c.key} scope="col" className="dui-sheetgrid__strip">
                    <button type="button" className="dui-sheetgrid__stripbtn" aria-label={c.title} title={c.title} onClick={c.onOpen}>
                      <span className="dui-num">{c.label}</span>
                    </button>
                  </th>
                )
              ) : (
                <th
                  key={c.key}
                  scope="col"
                  data-testid={c.testId}
                  data-vurgu={c.highlight ? 'true' : undefined}
                  data-soluk={c.dim ? 'true' : undefined}
                  onMouseEnter={gir(c.onEnter)}
                >
                  {c.drop ? (
                    <DropArea className="dui-sheetgrid__drop" label={c.drop.label} accepts={c.drop.accepts} onDrop={c.drop.onDrop}>
                      {basHucresi(c)}
                    </DropArea>
                  ) : (
                    basHucresi(c)
                  )}
                </th>
              ),
            )}
          </tr>
        </thead>
        <Govde
          sutunlar={columns}
          rows={rows}
          isaretler={isaretler}
          eylem={rowAction ? { label: rowAction.label, izin: rows.map((r) => rowAction.can(r)) } : null}
          menu={menu}
          setMenu={setMenu}
          calistir={calistir}
          genislik={genislik}
        />
      </table>
    </div>
  )
}

export type ColumnMapTone = 'on' | 'warning' | 'danger' | 'off'
/**
 * Sütun haritası: her sütun bir kutu (durum tonu), görünür bölüm çerçeveli. Kutuya tıklamak o sütuna gider.
 */
export function ColumnMap({
  label,
  items,
  onPick,
  testId,
}: {
  label: string
  items: { key: number; short: string; title: string; tone: ColumnMapTone; visible: boolean }[]
  onPick: (key: number) => void
  testId?: string
}) {
  return (
    <div className="dui-colmap" role="group" aria-label={label} data-testid={testId}>
      {items.map((it) => (
        <button
          key={it.key}
          type="button"
          className="dui-colmap__box"
          data-tone={it.tone}
          data-visible={it.visible ? 'true' : undefined}
          aria-label={it.title}
          title={it.title}
          onClick={() => onPick(it.key)}
        >
          <span className="dui-sr">{it.short}</span>
        </button>
      ))}
    </div>
  )
}

/**
 * Sürüklenebilir görev çipi (ör. zorunlu alan): tıklanır (çağıran ne olacağını söyler) ve bir bırakma alanına
 * sürüklenebilir. `missing`: eksik — kırmızı (renk tek anlam: eksik/yanlış).
 */
export function DragChip({
  label,
  children,
  payload,
  missing,
  onClick,
  testId,
}: {
  label: string
  children: ReactNode
  payload: string
  missing?: boolean
  onClick: () => void
  testId?: string
}) {
  return (
    <button
      type="button"
      className="dui-reqchip"
      draggable
      aria-label={label}
      title={label}
      data-eksik={missing ? 'true' : undefined}
      data-testid={testId}
      onDragStart={(e) => {
        e.dataTransfer.setData(DND_MIME, payload)
        e.dataTransfer.setData('text/plain', payload)
        e.dataTransfer.effectAllowed = 'move'
      }}
      onClick={onClick}
    >
      {missing && <Icon name="triangle-alert" size={13} />}
      {children}
    </button>
  )
}
