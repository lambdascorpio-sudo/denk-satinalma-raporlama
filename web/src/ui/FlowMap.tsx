import { useEffect, useMemo, useRef, useState } from 'react'
import { sankey, type SankeyLink, type SankeyNode } from 'd3-sankey'
import { linkHorizontal } from 'd3-shape'
import { Icon, type IconName } from './Icon'
import type { SeriesTone } from './Plots'

/**
 * Akış haritası (sankey) — tasarım "Paranın yolu" imza anı. d3-sankey yerleşimi, d3-shape şerit yolu.
 * Renk r2: ilk sütun düğümü `tone` taşıyorsa (ör. kaynak renk tablosu) o düğümden çıkan şeritler o seri rengini alır;
 * sonraki sütunların şeritleri nötr kalır. Değeri etiket taşır. Seçili rota (tıkla/Enter; fare üstü önizler) vurgu
 * renginde, kalanı soluklaşır. Risk işaretleri durum renginde kalır. Bütün metin React kaçışıyla basılır.
 * Dar ekranda harita `minWidth` altına küçülmez; kap yatay kaydırılır (kırılma/taşma yok).
 */
export interface FlowNode {
  id: string
  label: string
  column: number
  /** kısmi veri (kesikli uyarı çerçevesi + not) */
  partialNote?: string
  /** kategorik seri tonu (renk r2) — yalnız ilk sütunda anlamlı; verilmezse nötr */
  tone?: SeriesTone
}
export interface FlowLink {
  source: string
  target: string
  value: number
  /** bağ ipucuna eklenen kısa açıklama */
  note?: string
}
export interface FlowMarker {
  nodeId: string
  text: string
  tone: 'danger' | 'warn'
  icon: IconName
}

type N = FlowNode & { value?: number }
type L = { value: number; note?: string }
type SN = SankeyNode<N, L>
type SL = SankeyLink<N, L>

const NODE_W = 12
const TOP = 26
/** 14 px yarı kalın Plex Sans için ortalama harf genişliği (px) — etiket sığmazsa … ile kısalır, tam ad araç ipucunda. */
const CH = 7.8

export function clip(label: string, px: number): string {
  const n = Math.max(4, Math.floor(px / CH))
  return label.length > n ? `${label.slice(0, n - 1).trimEnd()}…` : label
}

/** Büyük harf CH'den geniştir (tedarikçi adları çoğunlukla büyük harf); son sütunda ad, tutarın yerini işgal etmesin diye. */
const BUYUK_CH = 10
/** 13 px JetBrains Mono: 0,6 em. */
const TUTAR_CH = 7.8
/** Üç nokta ve ad ↔ tutar aralığı (px). */
const UC_NOKTA_W = 8
const AD_TUTAR_ARA = 8
/** Son sütun tutarının SVG sağ kenarına payı (px). */
const SAG_PAY = 4

const harfPx = (c: string) => (c !== c.toLocaleLowerCase('tr') ? BUYUK_CH : CH)

/**
 * Tur 85: son sütunda ad, tutardan kalan yere sığacak kadar kısalır (tutar kırpılmaz). `clip` düz ortalama kullanır ve sabit
 * 70 px tutar varsayıyordu; "12.345.678 TL" 100 px'i geçince satır SVG'den taşıp son rakam kesiliyordu.
 */
export function sigdirAd(label: string, px: number): string {
  const harfler = [...label]
  const toplam = harfler.reduce((t, c) => t + harfPx(c), 0)
  if (toplam <= px) return label
  let n = 0
  let kullanilan = UC_NOKTA_W
  for (const c of harfler) {
    if (kullanilan + harfPx(c) > px) break
    kullanilan += harfPx(c)
    n += 1
  }
  return `${harfler.slice(0, Math.max(4, n)).join('').trimEnd()}…`
}

/** Ara sütun etiket şeridi: yazı başı/sonu payı ve üst sınırı (px). */
const SERIT_PAY = 18
const SERIT_TAVAN = 220

/**
 * Tur 94-E (1440 ölçümü: ara sütun adları gelen şeritlerin üstüne biniyordu): her ara sütunun
 * (ilk ve son değil) düğüm sağında kendi etiket şeridi olur; çıkan şeritler şeritten sonra başlar. Genişlik = sütunun en uzun
 * ad / değer yazısı + pay, tavan 220 px; şeritlerin toplamı akış alanının yarısını geçmez (orantılı daralır, ad … ile kısalır).
 * Saf işlev (test edilir): sütun başına px, ilk ve son sütun 0.
 */
export function etiketSeritleri(
  ns: readonly FlowNode[],
  ls: readonly FlowLink[],
  sutunSayisi: number,
  formatValue: (v: number) => string,
  akisAlani: number,
): number[] {
  const out = Array.from({ length: sutunSayisi }, () => 0)
  for (let c = 1; c < sutunSayisi - 1; c += 1) {
    let en = 0
    for (const n of ns) {
      if (n.column !== c) continue
      const gelen = ls.reduce((t, l) => t + (l.target === n.id && l.value > 0 ? l.value : 0), 0)
      const giden = ls.reduce((t, l) => t + (l.source === n.id && l.value > 0 ? l.value : 0), 0)
      const v = formatValue(Math.max(gelen, giden))
      en = Math.max(en, n.label.length * CH, (n.partialNote ? `${v} · ${n.partialNote}` : v).length * TUTAR_CH)
    }
    if (en > 0) out[c] = Math.min(SERIT_TAVAN, Math.ceil(en + SERIT_PAY))
  }
  const toplam = out.reduce((t, s) => t + s, 0)
  const tavan = Math.max(0, akisAlani / 2)
  return toplam > tavan && toplam > 0 ? out.map((s) => Math.floor((s * tavan) / toplam)) : out
}

interface Kutu {
  x0: number
  x1: number
  y0: number
  y1: number
}
const kesisir = (a: Kutu, b: Kutu) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1
/** Yalnız ikonlu işaretin genişliği (9 + ikon 14 + 9). */
const KISA_ISARET_W = 32

/**
 * Tur 85 (768–1024 ölçümü): tam yazılı risk işareti sütun boşluğunda yer bulamazsa komşu düğümün çubuğuna ya da etiketine
 * biniyordu. Yazı komşu bir kutuya değiyorsa işaret kısa çizilir: yalnız ikon, tam metin `<title>` içinde.
 */
export function isaretTamSigar(isaret: Kutu, komsular: readonly Kutu[]): boolean {
  return isaret.x0 >= 0 && !komsular.some((k) => kesisir(isaret, k))
}

export function FlowMap({
  nodes,
  links,
  columns,
  formatValue,
  height = 440,
  label,
  minWidth = 760,
  markers = [],
  leftLabelWidth = 200,
  rightLabelWidth = 260,
}: {
  nodes: FlowNode[]
  links: FlowLink[]
  columns: string[]
  formatValue: (v: number) => string
  height?: number
  label: string
  minWidth?: number
  markers?: FlowMarker[]
  leftLabelWidth?: number
  rightLabelWidth?: number
}) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const [measured, setMeasured] = useState(1200)
  const [hover, setHover] = useState<string | null>(null)
  const [picked, setPicked] = useState<string | null>(null)
  const focus = hover ?? picked

  useEffect(() => {
    const el = wrapRef.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width
      if (w && w > 0) setMeasured(Math.round(w))
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const W = Math.max(measured, minWidth)
  const lastCol = columns.length - 1

  const yerlesim = useMemo(() => {
    const used = new Set(links.flatMap((l) => [l.source, l.target]))
    const ns: N[] = nodes.filter((n) => used.has(n.id)).map((n) => ({ ...n }))
    const ls = links.filter((l) => l.value > 0).map((l) => ({ ...l }))
    if (ns.length === 0 || ls.length === 0) return null
    const perCol = columns.map((_, i) => ns.filter((n) => n.column === i).length)
    const maxN = Math.max(...perCol, 1)
    const pad = maxN > 1 ? Math.min(18, (height * 0.3) / (maxN - 1)) : 18
    const serit = etiketSeritleri(ns, ls, columns.length, formatValue, W - leftLabelWidth - rightLabelWidth - columns.length * NODE_W)
    const toplamSerit = serit.reduce((t, s) => t + s, 0)
    const gen = sankey<N, L>()
      .nodeId((d) => d.id)
      .nodeWidth(NODE_W)
      .nodePadding(pad)
      .nodeAlign((d) => (d as N).column)
      .nodeSort((a, b) => (b.value ?? 0) - (a.value ?? 0))
      .extent([
        [leftLabelWidth, TOP],
        [W - rightLabelWidth - toplamSerit, TOP + height],
      ])
    const g = gen({ nodes: ns, links: ls as unknown as SL[] })
    // Tur 94-E: her ara sütunun etiket şeridi kadar sonraki sütunlar sağa kayar (şerit yerleşimden ayrılır, akış daralır)
    for (const n of g.nodes) {
      const kay = serit.slice(0, n.column).reduce((t, s) => t + s, 0)
      n.x0 = (n.x0 ?? 0) + kay
      n.x1 = (n.x1 ?? 0) + kay
    }
    return { g, serit }
  }, [nodes, links, columns, height, W, leftLabelWidth, rightLabelWidth, formatValue])
  const layout = yerlesim?.g ?? null
  const serit = yerlesim?.serit

  const path = useMemo(
    () =>
      linkHorizontal<SL, [number, number]>()
        .source((d) => [((d.source as SN).x1 ?? 0) + (serit?.[(d.source as SN).column] ?? 0), d.y0 ?? 0])
        .target((d) => [(d.target as SN).x0 ?? 0, d.y1 ?? 0]),
    [serit],
  )

  if (!layout) return null
  const seritW = (n: { column: number }) => serit?.[n.column] ?? 0
  // Telefon: harita yerine "akış listesi" — her şerit sıralı yatay çubuk (tasarım, 390).
  const sortedLinks = [...layout.links].sort((a, b) => b.value - a.value).slice(0, 12)
  const maxLink = sortedLinks[0]?.value ?? 0
  const colX = columns.map((_, i) => layout.nodes.find((n) => n.column === i)?.x0 ?? 0)
  // Tur 85: alt pay 6 → 8 px; en alttaki düğümün iki satırlık etiketi SVG alt kenarından 0,6-0,9 px çıkıyordu (SVG kesiyor)
  const H = TOP + height + 8
  /** Düğümün çubuğu ve etiket metinlerinin kapladığı alan — işaret çakışmasında kullanılır; çizimle aynı konum ve kısaltma. */
  const dugumKutulari = (n: SN): Kutu[] => {
    const x0 = n.x0 ?? 0
    const y0 = n.y0 ?? 0
    const y1 = Math.max(y0 + 2, n.y1 ?? 0)
    const cy = (y0 + y1) / 2
    const cubuk = { x0, x1: x0 + NODE_W, y0, y1 }
    const v = formatValue(n.value ?? 0)
    if (n.column === lastCol) return [cubuk, { x0: x0 + NODE_W + 10, x1: W - SAG_PAY, y0: cy - 9, y1: cy + 9 }]
    if (seritW(n) > 0) return [cubuk, { x0: x0 + NODE_W, x1: x0 + NODE_W + seritW(n), y0: Math.min(y0, cy - 13), y1: Math.max(y1, cy + 20) }]
    const sag = x0 - (n.column === 0 ? 10 : 8)
    const kucuk = y1 - y0 < 30
    const uzunluk = Math.max(clip(n.label, leftLabelWidth - 16).length, kucuk ? 0 : (n.partialNote ? `${v} · ${n.partialNote}` : v).length)
    return [cubuk, { x0: sag - uzunluk * CH, x1: sag, y0: kucuk ? cy - 9 : cy - 13, y1: kucuk ? cy + 9 : cy + 20 }]
  }

  return (
    <div ref={wrapRef} className={focus !== null ? 'dui-flow dui-flow--focus' : 'dui-flow'}>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="group" aria-label={label} className="dui-flow__svg">
        {columns.map((c, i) => (
          <text
            key={c}
            x={i === lastCol || (serit?.[i] ?? 0) > 0 ? (colX[i] ?? 0) + NODE_W + (i === lastCol ? 10 : 8) : (colX[i] ?? 0) - (i === 0 ? 10 : 8)}
            y={14}
            textAnchor={i === lastCol || (serit?.[i] ?? 0) > 0 ? 'start' : 'end'}
            className="dui-flow__head"
          >
            {c}
          </text>
        ))}
        <g className="dui-flow__links">
          {layout.links.map((l, i) => {
            const s = l.source as SN
            const t = l.target as SN
            const hl = focus !== null && (s.id === focus || t.id === focus)
            const tone = s.column === 0 ? s.tone : undefined
            const cls = ['dui-flow__link', tone !== undefined ? `dui-flow__link--s${tone}` : '', hl ? 'dui-flow__link--hl' : ''].filter(Boolean).join(' ')
            return (
              <path key={i} d={path(l) ?? undefined} strokeWidth={Math.max(1, l.width ?? 1)} className={cls}>
                <title>{`${s.label} → ${t.label} · ${formatValue(l.value)}${l.note ? ` · ${l.note}` : ''}`}</title>
              </path>
            )
          })}
        </g>
        {layout.nodes.map((n) => {
          const x0 = n.x0 ?? 0
          const y0 = n.y0 ?? 0
          const h = Math.max(2, (n.y1 ?? 0) - y0)
          const cy = y0 + h / 2
          const last = n.column === lastCol
          const hl = focus === n.id
          const toggle = () => setPicked((p) => (p === n.id ? null : n.id))
          const small = h < 30 // değer satırı yalnız sığıyorsa (komşu etiketle çakışmasın)
          const v = formatValue(n.value ?? 0)
          return (
            <g
              key={n.id}
              className={hl ? 'dui-flow__node dui-flow__node--hl' : 'dui-flow__node'}
              onMouseEnter={() => setHover(n.id)}
              onMouseLeave={() => setHover(null)}
              onClick={toggle}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault()
                  toggle()
                }
              }}
              role="button"
              tabIndex={0}
              aria-pressed={picked === n.id}
              aria-label={`${n.label} · ${v} — rotayı vurgula`}
            >
              <rect
                x={x0}
                y={y0}
                width={NODE_W}
                height={h}
                rx={2}
                className={
                  n.partialNote
                    ? 'dui-flow__rect dui-flow__rect--partial'
                    : n.column === 0 && n.tone !== undefined
                      ? `dui-flow__rect dui-flow__rect--s${n.tone}`
                      : 'dui-flow__rect'
                }
              >
                <title>{`${n.label} · ${v}${n.partialNote ? ` · ${n.partialNote}` : ''}`}</title>
              </rect>
              {seritW(n) > 0 && !last ? (
                <>
                  {/* Tur 94-E: çıkan şeritlerin düğüme bağlandığı düz bant; ad ve değer bu bandın üstünde, akış başlamadan */}
                  <rect x={x0 + NODE_W} y={y0} width={seritW(n)} height={h} className="dui-flow__serit" aria-hidden="true" />
                  <text x={x0 + NODE_W + 8} y={small ? cy + 5 : cy - 2} className="dui-flow__label">
                    {clip(n.label, seritW(n) - SERIT_PAY)}
                  </text>
                  {!small && (
                    <text x={x0 + NODE_W + 8} y={cy + 15} className={n.partialNote ? 'dui-flow__value dui-flow__value--partial' : 'dui-flow__value'}>
                      {n.partialNote ? `${v} · ${n.partialNote}` : v}
                    </text>
                  )}
                </>
              ) : last ? (
                <>
                  {/* Tur 85: tutar sağ kenara yaslı, ad kalan yere kısalır: tutar SVG sınırında kırpılamaz */}
                  <text x={x0 + NODE_W + 10} y={cy + 5} className="dui-flow__label">
                    {sigdirAd(n.label, W - SAG_PAY - (x0 + NODE_W + 10) - v.length * TUTAR_CH - AD_TUTAR_ARA)}
                  </text>
                  <text x={W - SAG_PAY} y={cy + 5} textAnchor="end" className="dui-flow__value">
                    {v}
                  </text>
                </>
              ) : (
                <>
                  <text x={x0 - (n.column === 0 ? 10 : 8)} y={small ? cy + 5 : cy - 2} textAnchor="end" className="dui-flow__label dui-flow__halo">
                    {clip(n.label, leftLabelWidth - 16)}
                  </text>
                  {!small && (
                    <text
                      x={x0 - (n.column === 0 ? 10 : 8)}
                      y={cy + 15}
                      textAnchor="end"
                      className={n.partialNote ? 'dui-flow__value dui-flow__value--partial dui-flow__halo' : 'dui-flow__value dui-flow__halo'}
                    >
                      {n.partialNote ? `${v} · ${n.partialNote}` : v}
                    </text>
                  )}
                </>
              )}
            </g>
          )
        })}
        {markers.map((m, i) => {
          const n = layout.nodes.find((x) => x.id === m.nodeId)
          if (!n) return null
          const tamW = Math.round(m.text.length * 7.1 + 36)
          const cy = ((n.y0 ?? 0) + (n.y1 ?? 0)) / 2
          const yerlesim = (w: number) => (n.column === lastCol ? (n.x0 ?? 0) - 8 - w : (n.x1 ?? 0) + seritW(n) + 8)
          const tamX = yerlesim(tamW)
          const tamSigar = isaretTamSigar(
            { x0: tamX, x1: tamX + tamW, y0: cy - 12, y1: cy + 12 },
            layout.nodes.filter((d) => d !== n).flatMap(dugumKutulari),
          )
          const w = tamSigar ? tamW : KISA_ISARET_W
          const x = yerlesim(w)
          return (
            <g key={i} transform={`translate(${x.toFixed(1)},${(cy - 12).toFixed(1)})`} className={`dui-flow__marker dui-flow__marker--${m.tone}`}>
              <rect width={w} height={24} rx={12} />
              <g transform="translate(9,5)">
                <Icon name={m.icon} size={14} />
              </g>
              {tamSigar ? (
                <text x={28} y={16.5}>
                  {m.text}
                </text>
              ) : (
                <title>{m.text}</title>
              )}
            </g>
          )
        })}
      </svg>
      <ol className="dui-flow__list" aria-label={`${label} — akış listesi`}>
        {sortedLinks.map((l, i) => {
          const s = l.source as SN
          const t = l.target as SN
          return (
            <li key={i} className="dui-flow__item">
              <span className="dui-flow__item-label">
                {s.label} → {t.label}
              </span>
              <span className="dui-num dui-flow__item-value">{formatValue(l.value)}</span>
              <span className="dui-flow__item-bar" style={{ width: `${maxLink > 0 ? (l.value / maxLink) * 100 : 0}%` }} />
            </li>
          )
        })}
      </ol>
    </div>
  )
}
