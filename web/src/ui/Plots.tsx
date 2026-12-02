import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { eksenEtiketleri } from './Charts'
import { LinkButton } from './Controls'
import { fmtAyKisa, isNum } from './format'
import { metinGenisligi } from './sutunTurleri'

/**
 * Grafik takımının kalanı (ds-bilesenler "Chart set": ParetoCurve · Matrix) + yığılı pay çubuğu + renk r2 seri paleti.
 * Bileşenler hesap yapmaz, veri uydurmaz: çağıran ne verirse onu çizer; null değer çizilmez.
 */

const W = 720
const H = 260
const PAD = { l: 44, r: 12, t: 22, b: 26 }
/** x ölçeği çizim genişliğine göre (Tur 70: ParetoCurve / Matrix da LineChart gibi kabın ölçülen genişliğinde) */
const pxW = (w: number) => (x: number) => PAD.l + (x / 100) * (w - PAD.l - PAD.r)

/**
 * Tur 70 (karar: Analizler › Harcama Pareto'su geniş ekranda devleşiyordu): sabit viewBox `width:100%` ile ölçeklenince
 * 2000 px kapta yazı ~3×, grafik ekranı aşan boyda. viewBox = kabın ÖLÇÜLEN genişliği × sabit H → yazı her genişlikte
 * aynı punto, yükseklik sabit (şişirme yok). Ölçüm gelene dek (ilk çizim / test ortamı) W.
 */
function useKapGenisligi(ref: RefObject<SVGSVGElement | null>): number {
  const [olcu, setOlcu] = useState<number | null>(null)
  useEffect(() => {
    const el = ref.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width
      if (w && w > 0) setOlcu(Math.round(w))
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [ref])
  return olcu !== null ? Math.max(240, olcu) : W
}
const pctLabel = (v: number) => `%${v}`

/**
 * Birikimli pay eğrisi. `values` sıralı birikimli yüzdelerdir (0–100); x ekseni öğe sırasının yüzdesi.
 * `toplam`: x paydası (TÜM öğe sayısı). Liste kesikse (ilk N öğe) verilmezse eğri N öğeyi %100'e yayar ve bantlarla
 * (tüm öğelere göre) tutmaz — Tur 70 hatası: %80'i %7,6 üründe iken eğri o noktada %25 görünüyordu.
 */
export function ParetoCurve({
  values,
  toplam,
  guides = [],
  bands = [],
  label,
  yukseklik = H,
}: {
  values: number[]
  /** çizim yüksekliği (px, viewBox); verilmezse ortak 260 */
  yukseklik?: number
  toplam?: number
  /** yatay kılavuz (ör. %80) */
  guides?: { y: number; label: string }[]
  /** dikey sınıf sınırları (x yüzdesi) ve bölge adı; sonuncunun sağı son bölge */
  bands?: { x: number; label: string }[]
  label: string
}) {
  const kapRef = useRef<SVGSVGElement>(null)
  const W = useKapGenisligi(kapRef)
  const px = pxW(W)
  // Tur 94-E: yükseklik çağırandan (yan kartla denge); ölçek yerel
  const H = yukseklik
  const py = (y: number) => H - PAD.b - (y / 100) * (H - PAD.t - PAD.b)
  const n = Math.max(values.length, toplam ?? 0)
  const pts = values.filter(isNum).map((v, i) => `${px(((i + 1) / n) * 100).toFixed(1)},${py(Math.max(0, Math.min(100, v))).toFixed(1)}`)
  const edges = [0, ...bands.map((b) => b.x)]
  return (
    <svg ref={kapRef} className="dui-plot" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}>
      {bands.map((b, i) => (
        <g key={b.label}>
          <rect x={px(edges[i] ?? 0)} y={PAD.t} width={Math.max(0, px(b.x) - px(edges[i] ?? 0))} height={H - PAD.t - PAD.b} className={`dui-plot__band dui-plot__band--${i}`} />
          <text x={px(edges[i] ?? 0) + 4} y={PAD.t - 8} className="dui-plot__band-label">
            {b.label}
          </text>
        </g>
      ))}
      {[0, 25, 50, 75, 100].map((t) => (
        <g key={t}>
          <line x1={PAD.l} x2={W - PAD.r} y1={py(t)} y2={py(t)} className="dui-plot__grid" />
          <text x={PAD.l - 6} y={py(t) + 4} className="dui-plot__tick dui-plot__tick--y">
            {pctLabel(t)}
          </text>
          <text x={px(t)} y={H - 8} className={`dui-plot__tick dui-plot__tick--x${t === 100 ? ' dui-plot__tick--son' : ''}`}>
            {pctLabel(t)}
          </text>
        </g>
      ))}
      {guides.map((g) => (
        <g key={g.label}>
          <line x1={PAD.l} x2={W - PAD.r} y1={py(g.y)} y2={py(g.y)} className="dui-plot__guide" />
          <text x={W - PAD.r - 4} y={py(g.y) - 5} className="dui-plot__guide-label">
            {g.label}
          </text>
        </g>
      ))}
      {pts.length > 1 && <polyline points={`${px(0)},${py(0)} ${pts.join(' ')}`} className="dui-plot__line" />}
    </svg>
  )
}

export interface MatrixPoint {
  key: string
  /** 0–100 */
  x: number
  /** 0–100 */
  y: number
  /** göreli büyüklük 0–1 */
  size: number
  tone?: 'notr' | 'tehlike'
  /** yanında yazılan kısa ad (yalnız öne çıkanlar) */
  label?: string
  title: string
}

/**
 * Tur 94-E (bölge yazısı noktanın altında kalıyordu): bölge yazısı bölgenin dört köşesinden ilk BOŞ olana konur — önce
 * dış üst köşe (eski yer), sonra iç üst, dış alt, iç alt; hepsi doluysa en az nokta çakışan köşe. Saf işlev (test edilir).
 * Yazı genişliği ölçülür (12 px yazı ≈ 14 px ölçünün 12/14'ü; kalın başlık için %8 pay).
 */
export function bolgeYaziYeri(
  b: { x0: number; x1: number; y0: number; y1: number; dis: 'sol' | 'sag' },
  d: { title: string; sub?: string },
  daireler: readonly { cx: number; cy: number; r: number }[],
): { x: number; y: number; anchor: 'start' | 'end' } {
  const gen = Math.max(metinGenisligi(d.title) * (12 / 14) * 1.08, d.sub ? metinGenisligi(d.sub) * (12 / 14) : 0)
  const yuk = d.sub ? 15 : 0
  const yanlar: ('sol' | 'sag')[] = b.dis === 'sol' ? ['sol', 'sag'] : ['sag', 'sol']
  const adaylar = [true, false].flatMap((ust) =>
    yanlar.map((yan) => {
      const x = yan === 'sol' ? b.x0 + 8 : b.x1 - 8
      const y = ust ? b.y0 + 16 : b.y1 - 8 - yuk
      const kutu = { l: yan === 'sol' ? x : x - gen, r: yan === 'sol' ? x + gen : x, t: y - 12, b: y + yuk + 4 }
      const carpan = daireler.filter((c) => {
        const nx = Math.min(Math.max(c.cx, kutu.l), kutu.r)
        const ny = Math.min(Math.max(c.cy, kutu.t), kutu.b)
        return (c.cx - nx) ** 2 + (c.cy - ny) ** 2 < (c.r + 2) ** 2
      }).length
      return { x, y, anchor: yan === 'sol' ? ('start' as const) : ('end' as const), carpan }
    }),
  )
  const en = adaylar.reduce((a, c) => (c.carpan < a.carpan ? c : a))
  return { x: en.x, y: en.y, anchor: en.anchor }
}

/** Dört bölgeli dağılım (ds-bilesenler: Matrix). Bölge sınırı her iki eksende 50. */
export function Matrix({
  points,
  quadrants,
  xLabel,
  yLabel,
  label,
  onSelect,
  yukseklik = H,
}: {
  /** çizim yüksekliği (px, viewBox); verilmezse ortak 260 */
  yukseklik?: number
  points: MatrixPoint[]
  /** verilirse nokta tıklanır / Enter ile seçilir (anahtar = MatrixPoint.key) */
  onSelect?: (key: string) => void
  /** sol üst · sağ üst · sol alt · sağ alt */
  quadrants: [{ title: string; sub?: string }, { title: string; sub?: string }, { title: string; sub?: string }, { title: string; sub?: string }]
  xLabel: ReactNode
  yLabel: ReactNode
  label: string
}) {
  const kapRef = useRef<SVGSVGElement>(null)
  const W = useKapGenisligi(kapRef)
  const px = pxW(W)
  // Tur 94-E: yükseklik çağırandan (yan kartla denge); ölçek yerel
  const H = yukseklik
  const py = (y: number) => H - PAD.b - (y / 100) * (H - PAD.t - PAD.b)
  const daireler = points.map((p) => {
    const r = 4 + Math.sqrt(Math.max(0, Math.min(1, p.size))) * 14
    // Tur 70: kenardaki (x/y = 0 ya da 100) büyük nokta çizim alanından taşıp kırpılmasın
    return { p, r, cx: Math.min(Math.max(px(p.x), PAD.l + r), W - 2 - r), cy: Math.min(Math.max(py(p.y), 2 + r), H - PAD.b - r) }
  })
  const bolgeler = [
    { x0: px(0), x1: px(50), y0: PAD.t, y1: py(50), dis: 'sol' },
    { x0: px(50), x1: px(100), y0: PAD.t, y1: py(50), dis: 'sag' },
    { x0: px(0), x1: px(50), y0: py(50), y1: H - PAD.b, dis: 'sol' },
    { x0: px(50), x1: px(100), y0: py(50), y1: H - PAD.b, dis: 'sag' },
  ] as const
  const q = quadrants.map((d, i) => bolgeYaziYeri(bolgeler[i] ?? bolgeler[0], d, daireler))
  return (
    <figure className="dui-matrix" aria-label={label}>
      <svg ref={kapRef} className="dui-plot" viewBox={`0 0 ${W} ${H}`} role={onSelect ? 'group' : 'img'} aria-label={label}>
        <rect x={px(50)} y={PAD.t} width={px(100) - px(50)} height={py(50) - PAD.t} className="dui-plot__band dui-plot__band--1" />
        <line x1={px(50)} x2={px(50)} y1={PAD.t} y2={H - PAD.b} className="dui-plot__grid" />
        <line x1={PAD.l} x2={W - PAD.r} y1={py(50)} y2={py(50)} className="dui-plot__grid" />
        {quadrants.map((d, i) => (
          <text key={d.title} x={q[i]?.x} y={q[i]?.y} textAnchor={q[i]?.anchor} className="dui-plot__quad">
            <tspan className="dui-plot__quad-title">{d.title}</tspan>
            {d.sub && (
              <tspan x={q[i]?.x} dy={15} className="dui-plot__quad-sub">
                {d.sub}
              </tspan>
            )}
          </text>
        ))}
        {daireler.map(({ p, r, cx, cy }) => {
          return (
            <g key={p.key}>
              <circle
                cx={cx}
                cy={cy}
                r={r}
                className={[p.tone === 'tehlike' ? 'dui-plot__dot dui-plot__dot--tehlike' : 'dui-plot__dot', onSelect ? 'dui-plot__dot--link' : ''].join(' ').trim()}
                {...(onSelect
                  ? {
                      role: 'button',
                      tabIndex: 0,
                      'aria-label': p.title,
                      onClick: () => onSelect(p.key),
                      onKeyDown: (e: { key: string; preventDefault: () => void }) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          onSelect(p.key)
                        }
                      },
                    }
                  : {})}
              >
                <title>{p.title}</title>
              </circle>
              {p.label && (
                <text x={cx - r - 4} y={cy + 4} textAnchor="end" className="dui-plot__dot-label">
                  {p.label}
                </text>
              )}
            </g>
          )
        })}
      </svg>
      <figcaption className="dui-matrix__axes">
        <span>{xLabel}</span>
        <span>{yLabel}</span>
      </figcaption>
    </figure>
  )
}

/**
 * Renk r2 — kategorik seri sırası (0–7 → --dui-cat-1..8). 8'den fazlası 'diger' (gri); 'yok' = taralı (veri yok).
 * Renk = anlam: seri kimliği taşır, yargı (iyi/kötü) TAŞIMAZ — yargı durum renklerindedir.
 */
export type SeriesTone = 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 'diger'
export const SERIES_MAX = 8

/**
 * Kararlı renk tablosu: anahtarların SABİT sırası (ör. kimlik artan) → renk sırası. Aynı anahtar her ekranda aynı renktir.
 * İlk `colored` anahtar renkli (en çok 8), kalanı 'diger' (gri) — renk döngüsü yok, iki anahtar aynı rengi almaz.
 */
export function seriesTable<K>(orderedKeys: readonly K[], colored: number = SERIES_MAX): Map<K, SeriesTone> {
  const n = Math.max(0, Math.min(SERIES_MAX, colored))
  const out = new Map<K, SeriesTone>()
  let i = 0
  for (const k of orderedKeys) {
    if (out.has(k)) continue
    out.set(k, i < n ? (i as SeriesTone) : 'diger')
    i += 1
  }
  return out
}

/**
 * Bir grafikte gösterilecek seriler (önem sırasıyla): renk tablodan gelir; tabloda yoksa ya da aynı renk bu grafikte
 * daha önce kullanıldıysa 'diger' (gri) olur — iki seri asla aynı rengi paylaşmaz, lejant yalan söylemez.
 */
export function pickSeries<K>(shown: readonly K[], table: ReadonlyMap<K, SeriesTone>): Map<K, SeriesTone> {
  const used = new Set<SeriesTone>()
  const out = new Map<K, SeriesTone>()
  for (const k of shown) {
    const t = table.get(k)
    if (t === undefined || t === 'diger' || used.has(t)) out.set(k, 'diger')
    else {
      used.add(t)
      out.set(k, t)
    }
  }
  return out
}

/** Sıra numarasından seri tonu (tablo gerekmeyen, tek ekranlık kırılımlar): ilk 8 renkli, kalanı 'diger'. */
export function seriesByRank(i: number): SeriesTone {
  return i >= 0 && i < SERIES_MAX ? (i as SeriesTone) : 'diger'
}

export interface StackSegment {
  key: string
  label: string
  value: number
  /** kategorik seri tonu (0–7, 'diger'); 'yok' = taralı (veri yok) */
  tone: SeriesTone | 'yok'
  title: string
}

/**
 * Yığılı pay çubuğu ("bileşime göre"): parçalar toplamın payı kadar genişler. Parça içine yazı yazılmaz (renkli zeminde
 * küçük metin AA'yı tutmaz); ad ve pay LEJANTTA durur. `legend={false}` yalnız yanında aynı renklerle tablo varsa.
 */
export function StackBar({
  segments,
  label,
  legend = true,
  formatShare,
  genislik,
}: {
  segments: StackSegment[]
  label: string
  legend?: boolean
  /** lejantta pay yazımı (verilmezse yalnız ad) */
  formatShare?: (pct: number) => string
  /** çubuğun satır genişliğindeki payı (%, 0–100) — satırlar arası büyüklük kıyası; verilmezse tam genişlik */
  genislik?: number
}) {
  const total = segments.reduce((a, s) => a + Math.max(0, s.value), 0)
  if (!(total > 0)) return null
  return (
    <div className="dui-stack" style={genislik !== undefined ? { width: `${Math.min(100, Math.max(0, genislik))}%` } : undefined}>
      <div className="dui-stackbar" role="img" aria-label={label}>
        {segments.map((s) => {
          const w = (Math.max(0, s.value) / total) * 100
          if (w <= 0) return null
          return <span key={s.key} className={`dui-stackbar__seg dui-stackbar__seg--${s.tone}`} style={{ width: `${w}%` }} title={s.title} />
        })}
      </div>
      {legend && (
        <ul className="dui-serilegend" aria-label={`${label} — lejant`}>
          {segments.map((s) => (
            <li key={s.key}>
              <Swatch tone={s.tone} />
              <span>{s.label}</span>
              {formatShare && <span className="dui-num dui-serilegend__val">{formatShare((Math.max(0, s.value) / total) * 100)}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/**
 * Yığılı pay satırları (%100 yığılmış): her satır bir kesit (ör. dönem), parçalar o satırın toplamındaki pay kadar
 * genişler. Seriler tüm satırlarda aynı renk; gösterge bir kez altta. Toplamı olmayan satır TARALI (veri yok) — 0 gibi
 * boş bırakılmaz. Hesap yapmaz: pay = parça / satır toplamı (çağıranın verdiği değerlerden).
 */
export function StackRows({
  rows,
  series,
  label,
  formatShare,
}: {
  rows: { key: string; label: string; segments: StackSegment[]; note?: string }[]
  series: { key: string; label: string; tone: SeriesTone }[]
  label: string
  formatShare: (pct: number) => string
}) {
  if (rows.length === 0) return null
  return (
    <figure className="dui-stackrows" aria-label={label}>
      {rows.map((r) => {
        const total = r.segments.reduce((a, s) => a + Math.max(0, s.value), 0)
        return (
          <div key={r.key} className="dui-stackrows__row">
            <span className="dui-stackrows__label" title={r.label}>
              {r.label}
            </span>
            {total > 0 ? (
              <div className="dui-stackbar" role="img" aria-label={`${r.label}: ${r.segments.filter((s) => s.value > 0).map((s) => `${s.label} ${formatShare((s.value / total) * 100)}`).join(', ')}`}>
                {r.segments.map((s) => {
                  const w = (Math.max(0, s.value) / total) * 100
                  return w > 0 ? <span key={s.key} className={`dui-stackbar__seg dui-stackbar__seg--${s.tone}`} style={{ width: `${w}%` }} title={`${s.title} · ${formatShare(w)}`} /> : null
                })}
              </div>
            ) : (
              <div className="dui-stackbar" role="img" aria-label={`${r.label}: veri yok`}>
                <span className="dui-stackbar__seg dui-stackbar__seg--yok dui-stackrows__none" />
              </div>
            )}
            <span className="dui-stackrows__note dui-num">{total > 0 ? r.note : 'veri yok'}</span>
          </div>
        )
      })}
      <SeriesLegend items={series} label={`${label} — gösterge`} />
    </figure>
  )
}

/** Renk karesi (StackBar ile aynı sıra) — tablo satırı başında ya da lejantta açıklama için. */
export function Swatch({ tone }: { tone: StackSegment['tone'] }) {
  return <span className={`dui-swatch dui-stackbar__seg--${tone}`} aria-hidden="true" />
}

/** Seri lejantı: her çok serili grafiğin altında (renk tek başına kalmaz — ad yazılı). */
/** Seri göstergesi. `onSelect` verilen öğe bağlantı düğmesi olur (ör. seriyi ayrıntıda aç); verilmeyen düz metin kalır. */
export function SeriesLegend({
  items,
  label,
}: {
  items: { key: string; label: string; tone: SeriesTone; onSelect?: () => void; selectTitle?: string }[]
  label: string
}) {
  if (items.length === 0) return null
  return (
    <ul className="dui-serilegend" aria-label={label}>
      {items.map((i) => (
        <li key={i.key}>
          <Swatch tone={i.tone} />
          {i.onSelect ? (
            <LinkButton onClick={i.onSelect} title={i.selectTitle}>
              {i.label}
            </LinkButton>
          ) : (
            <span>{i.label}</span>
          )}
        </li>
      ))}
    </ul>
  )
}

// ── Denk UI 1.4 (mesaj7 r2 analiz ekranları): çok serili çizgi · ısı ızgarası · nokta şeridi · ton lejantı ─────────

export interface LineSeries {
  key: string
  label: string
  tone: SeriesTone
  /** x etiketleriyle aynı uzunlukta; null = o noktada veri yok → çizgi KESİLİR (taşınmaz, 0'a inmez) */
  values: (number | null)[]
  /** çizgi deseni (stroke-dasharray); renk tek başına anlam taşımasın diye seriler desenle de ayrılır */
  dash?: string
}

const LW = 600
const LH = 230
const LPAD = { l: 44, r: 96, t: 14, b: 30 }
/** y ekseni etiketi için sol boşluk (tik yazısı uzunsa kesilmesin): ~7 birim/karakter */
const solBosluk = (etiketler: string[]) => Math.max(LPAD.l, 12 + 7 * Math.max(0, ...etiketler.map((e) => e.length)))

/** Uç etiketi (13 px, kalın) karakter başına üst sınır (px) — kutudan taşma denetimi için. */
const UC_CH = 7.5

/**
 * Çok serili çizgi (tasarım mesaj7 fiyat endeksi): her seri kendi rengi, son değer ucunda ad + değer yazılı (renk tek
 * başına kalmaz). `baseline` kesikli referans çizgisidir (ör. 100). Ölçek çağıranın değerlerinden; bileşen hesap yapmaz.
 * Tur 37-E: çizim alanı kabın ÖLÇÜLEN genişliğidir (viewBox = px; yazı geniş kapta şişmez, dar kapta küçülmez) —
 * `width` yalnız ölçüm gelene dek (ilk çizim / test ortamı). x etiketleri `eksenEtiketleri` ile seyrelir (çakışan
 * çizilmez; ilk ve son hep görünür; "2023-10" → "Eki 23"); uç etiketi sağa sığmazsa noktanın üstüne, sağa yaslanır.
 */
export function LineChart({
  labels,
  series,
  baseline,
  formatValue,
  label,
  width = LW,
  height = LH,
  endLabels = true,
}: {
  labels: string[]
  series: LineSeries[]
  baseline?: number
  formatValue: (v: number) => string
  label: string
  /** çizim alanı (viewBox) genişliği/yüksekliği: geniş kapta büyütülünce yazı şişmesin diye kabın genişliğine yakın ver */
  width?: number
  height?: number
  /** seri adı + son değer çizgi ucunda (varsayılan). Adlar uzun ya da çoksa kapat ve SeriesLegend kullan. */
  endLabels?: boolean
}) {
  const kapRef = useRef<SVGSVGElement>(null)
  const [olcu, setOlcu] = useState<number | null>(null)
  const all = series.flatMap((s) => s.values).filter(isNum)
  const bos = all.length === 0 || labels.length === 0
  useEffect(() => {
    const el = kapRef.current
    if (bos || !el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width
      if (w && w > 0) setOlcu(Math.round(w))
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [bos])
  if (bos) return null
  const LW = olcu !== null ? Math.max(200, olcu) : width
  const LH = height
  const lo0 = Math.min(...all, baseline ?? Infinity)
  const hi0 = Math.max(...all, baseline ?? -Infinity)
  const span = hi0 - lo0 || 1
  const lo = lo0 - span * 0.08
  const hi = hi0 + span * 0.08
  const ticks = [lo0, isNum(baseline) ? baseline : (lo0 + hi0) / 2, hi0].filter((v, i, a) => a.indexOf(v) === i)
  const PAD = { ...LPAD, l: solBosluk(ticks.map(formatValue)), r: endLabels ? LPAD.r : 24 }
  const x = (i: number) => PAD.l + (labels.length > 1 ? (i / (labels.length - 1)) * (LW - PAD.l - PAD.r) : 0)
  const y = (v: number) => LH - PAD.b - ((v - lo) / (hi - lo)) * (LH - PAD.t - PAD.b)
  return (
    <svg ref={kapRef} className="dui-plot dui-line" viewBox={`0 0 ${LW} ${LH}`} role="img" aria-label={label}>
      {ticks.map((t) => (
        <g key={t}>
          <line className="dui-plot__grid" x1={PAD.l} x2={LW - PAD.r} y1={y(t)} y2={y(t)} />
          <text className="dui-plot__tick dui-plot__tick--y" x={PAD.l - 6} y={y(t) + 4}>
            {formatValue(t)}
          </text>
        </g>
      ))}
      {isNum(baseline) && <line className="dui-plot__guide" x1={PAD.l} x2={LW - PAD.r} y1={y(baseline)} y2={y(baseline)} />}
      {series.map((s) => {
        const segs: string[][] = []
        let cur: string[] = []
        s.values.forEach((v, i) => {
          if (isNum(v)) cur.push(`${x(i).toFixed(1)},${y(v).toFixed(1)}`)
          else if (cur.length) {
            segs.push(cur)
            cur = []
          }
        })
        if (cur.length) segs.push(cur)
        let li = s.values.length - 1
        while (li >= 0 && !isNum(s.values[li])) li--
        const lv = s.values[li]
        return (
          <g key={s.key} className={`dui-line__s dui-line__s--${s.tone}`}>
            {segs.map((p, i) => (p.length > 1 ? <polyline key={i} points={p.join(' ')} className="dui-line__path" strokeDasharray={s.dash} /> : null))}
            {s.values.map((v, i) => (isNum(v) ? <circle key={i} cx={x(i)} cy={y(v)} r={i === li ? 3.5 : 2} className="dui-line__dot" /> : null))}
            {endLabels && isNum(lv) && (() => {
              const sigmaz = x(li) + 8 + (s.label.length + 1 + formatValue(lv).length) * UC_CH > LW
              return (
                <text className="dui-line__end" x={sigmaz ? LW - 2 : x(li) + 8} y={sigmaz ? Math.max(12, y(lv) - 10) : y(lv) + 4} textAnchor={sigmaz ? 'end' : undefined}>
                  {s.label} <tspan className="dui-line__endval">{formatValue(lv)}</tspan>
                </text>
              )
            })()}
          </g>
        )
      })}
      {eksenEtiketleri(labels.map(fmtAyKisa), labels.map((_, i) => x(i)), LW).map((e, i) =>
        e.gorunur ? (
          <text key={`${labels[i]}-${i}`} className="dui-plot__tick dui-plot__tick--x dui-line__xlabel" x={e.x} y={LH - 8} textAnchor="middle">
            {e.metin}
          </text>
        ) : null,
      )}
    </svg>
  )
}

export type HeatStep = -3 | -2 | -1 | 0 | 1 | 2 | 3

/** Isı ızgarası basamağı: |v| ≤ esikler[0] nötr; sonra 1–3 (üst uç "ve üstü"). İşaret yönü verir. */
export function heatStep(v: number, esikler: readonly [number, number, number] = [2, 7, 20]): HeatStep {
  const a = Math.abs(v)
  const s = a <= esikler[0] ? 0 : a < esikler[1] ? 1 : a < esikler[2] ? 2 : 3
  return (v < 0 && s > 0 ? -s : s) as HeatStep
}

export interface HeatRow {
  key: string
  label: string
  /** etiket yanındaki kısa kod (ör. para birimi) */
  sub?: string
  cells: (number | null)[]
  /** hücre araç ipucu (null hücre dahil) */
  titles?: string[]
}

/**
 * Isı ızgarası (tasarım mesaj7 fiyat ısı haritası): ıraksak ölçek (--dui-div-*), yeşil azalma, kırmızı artış;
 * null hücre TARALI (veri yok) — 0 gibi boyanmaz. Hücrede değer yazılıdır (renk tek başına kalmaz).
 */
export function HeatGrid({
  columns,
  rows,
  formatCell,
  label,
  esikler,
}: {
  columns: string[]
  rows: HeatRow[]
  formatCell: (v: number) => string
  label: string
  esikler?: readonly [number, number, number]
}) {
  if (rows.length === 0) return null
  const tpl = { gridTemplateColumns: `minmax(96px, 170px) 40px repeat(${columns.length}, minmax(0, 1fr))` }
  return (
    <div className="dui-heat" role="table" aria-label={label}>
      <div className="dui-heat__row dui-heat__row--head" role="row" style={tpl}>
        <span role="columnheader" className="dui-heat__label">
          <span className="dui-sr">Satır</span>
        </span>
        <span role="columnheader" className="dui-heat__sub">
          <span className="dui-sr">Kod</span>
        </span>
        {columns.map((c, i) => (
          <span key={`${c}-${i}`} role="columnheader" className="dui-heat__col">
            {c}
          </span>
        ))}
      </div>
      {rows.map((r) => (
        <div key={r.key} className="dui-heat__row" role="row" style={tpl}>
          <span role="rowheader" className="dui-heat__label" title={r.label}>
            {r.label}
          </span>
          <span role="cell" className="dui-heat__sub dui-num">
            {r.sub}
          </span>
          {r.cells.map((v, i) => {
            const t = r.titles?.[i]
            if (!isNum(v))
              return (
                <span key={i} role="cell" className="dui-heat__cell dui-heat__cell--none" title={t ?? 'veri yok'}>
                  <span className="dui-sr">veri yok</span>
                </span>
              )
            const st = heatStep(v, esikler)
            return (
              <span key={i} role="cell" className={`dui-heat__cell dui-heat__cell--${st < 0 ? `m${-st}` : `p${st}`} dui-num`} title={t}>
                {formatCell(v)}
              </span>
            )
          })}
        </div>
      ))}
    </div>
  )
}

/** Isı ızgarası lejantı: taralı = veri yok, ıraksak basamaklar uçlarda yazılı. */
export function HeatLegend({ low, high, none }: { low: string; high: string; none: string }) {
  return (
    <div className="dui-heatlegend" aria-label="Isı ölçeği">
      <span className="dui-num">{low}</span>
      {(['m3', 'm2', 'm1', 'p0', 'p1', 'p2', 'p3'] as const).map((k) => (
        <span key={k} className={`dui-heatlegend__sw dui-heat__cell--${k}`} aria-hidden="true" />
      ))}
      <span className="dui-num">{high}</span>
      <span className="dui-heatlegend__mid" />
      <span className="dui-heatlegend__sw dui-heat__cell--none" aria-hidden="true" />
      <span>{none}</span>
    </div>
  )
}

export interface DotPoint {
  key: string
  value: number
  tone: SeriesTone
  title: string
}

/**
 * Nokta şeridi (tasarım mesaj7 vade dağılımı): satır başına bir eksen, her nokta bir seri (renk tablosundan); aynı
 * değerdeki noktalar üst üste binmesin diye dikeyde kaydırılır. Lejant çağıranda (SeriesLegend).
 */
export function DotStrip({
  rows,
  max,
  ticks,
  formatTick,
  label,
}: {
  rows: { key: string; label: string; points: DotPoint[] }[]
  max: number
  ticks: number[]
  formatTick: (v: number) => string
  label: string
}) {
  if (rows.length === 0 || !(max > 0)) return null
  const pos = (v: number) => `${Math.max(0, Math.min(100, (v / max) * 100))}%`
  return (
    <div className="dui-dots" role="list" aria-label={label}>
      {rows.map((r) => {
        const seen = new Map<number, number>()
        return (
          <div key={r.key} className="dui-dots__row" role="listitem">
            <span className="dui-dots__label" title={r.label}>
              {r.label}
            </span>
            <span className="dui-dots__track">
              {r.points.map((p) => {
                const k = seen.get(p.value) ?? 0
                seen.set(p.value, k + 1)
                return (
                  <span
                    key={p.key}
                    className={`dui-dots__dot dui-stackbar__seg--${p.tone}`}
                    style={{ left: pos(p.value), top: `${50 + (k % 2 ? 1 : -1) * Math.ceil(k / 2) * 22}%` }}
                    title={p.title}
                    aria-label={p.title}
                    role="img"
                  />
                )
              })}
            </span>
          </div>
        )
      })}
      <div className="dui-dots__row dui-dots__row--axis" aria-hidden="true">
        <span />
        <span className="dui-dots__track dui-dots__track--axis">
          {ticks.map((t) => (
            <span key={t} className="dui-dots__tick dui-num" style={{ left: pos(t) }}>
              {formatTick(t)}
            </span>
          ))}
        </span>
      </div>
    </div>
  )
}

/** Durum tonu lejantı (HBar tonlarıyla aynı renk): ör. "eşik üstü / altı". */
export function ToneLegend({ items, label }: { items: { key: string; label: string; tone: 'notr' | 'iyi' | 'uyari' | 'kotu' }[]; label: string }) {
  return (
    <ul className="dui-serilegend" aria-label={label}>
      {items.map((i) => (
        <li key={i.key}>
          <span className={`dui-swatch dui-swatch--${i.tone}`} aria-hidden="true" />
          <span>{i.label}</span>
        </li>
      ))}
    </ul>
  )
}
