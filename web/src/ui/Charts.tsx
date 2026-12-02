import { useEffect, useRef, useState, type ReactNode } from 'react'
import { fmtAyKisa, isNum } from './format'
import type { SeriesTone } from './Plots'

/** Satır içi eğilim çizgisi. null = veri yok → çizgi o noktada KESİLİR (0'a inmez). */
export function Sparkline({
  values,
  width = 72,
  height = 20,
  label,
}: {
  values: (number | null)[]
  width?: number
  height?: number
  label?: string
}) {
  const nums = values.filter(isNum)
  if (nums.length < 2) {
    return (
      <svg width={width} height={height} className="dui-spark" role="img" aria-label={label ?? 'eğilim: yeterli veri yok'}>
        <line x1={2} x2={width - 2} y1={height / 2} y2={height / 2} className="dui-spark__none" />
      </svg>
    )
  }
  const mx = Math.max(...nums)
  const mn = Math.min(...nums)
  const step = values.length > 1 ? (width - 4) / (values.length - 1) : 0
  const pt = (v: number, i: number): [number, number] => [i * step + 2, height - 2 - ((v - mn) / (mx - mn || 1)) * (height - 4)]
  const segs: string[] = []
  let cur: string[] = []
  values.forEach((v, i) => {
    if (isNum(v)) {
      const [x, y] = pt(v, i)
      cur.push(`${x.toFixed(1)},${y.toFixed(1)}`)
    } else if (cur.length) {
      segs.push(cur.join(' '))
      cur = []
    }
  })
  if (cur.length) segs.push(cur.join(' '))
  let lastI = values.length - 1
  while (lastI >= 0 && !isNum(values[lastI])) lastI--
  const lastV = values[lastI]
  const lp = isNum(lastV) ? pt(lastV, lastI) : null
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="dui-spark" role="img" aria-label={label}>
      {segs.map((s, i) => (
        <polyline key={i} points={s} className="dui-spark__line" />
      ))}
      {lp && <circle cx={lp[0]} cy={lp[1]} r={2.2} className="dui-spark__dot" />}
    </svg>
  )
}

export interface Bar {
  key: string
  label: string
  value: number | null
  /** karşılaştırma dönemi (kesikli gölge); null/undefined = gölge yok */
  prev?: number | null
  /** araç ipucu / erişilebilir ad */
  title: string
}

/**
 * Sütun grafiği + önceki dönem gölgesi (tasarım `trend`): karşılaştırma ikinci renk değil, kesikli çerçeve.
 * Değer yoksa sütun TARALI çizilir ve "veri yok" der.
 */
/** Değer etiketi (13 px JetBrains Mono) ortalama karakter genişliği (px) ve `.dui-bars__plot` sütun boşluğu (px). */
const DEGER_CH = 8
const SUTUN_BOSLUGU = 14
/** `.dui-bars__col` gap: değer etiketi ile çubuk tepesi arası (px). */
const SUTUN_ICI_ARALIK = 6

/**
 * Sütun değer etiketi çakışma kuralı (saf hesap): en uzun etiket iki komşu sütun merkezi arasına sığmıyorsa etiketler
 * `adim` sütunda bir yazılır — en son (vurgulu) sütundan geriye doğru; atlanan değer sütunun araç ipucunda kalır.
 * Çizim genişliği bilinmiyorsa (ölçüm yok) 1 = hepsi yazılır.
 */
export function degerEtiketAdimi(metinler: string[], cizimPx: number | null, boslukPx = SUTUN_BOSLUGU, chPx = DEGER_CH): number {
  const n = metinler.length
  if (!cizimPx || cizimPx <= 0 || n === 0) return 1
  const kolon = Math.max(1, (cizimPx - boslukPx * (n - 1)) / n)
  const en = Math.max(...metinler.map((m) => m.length)) * chPx + 4
  return Math.max(1, Math.ceil(en / (kolon + boslukPx)))
}

/**
 * Görünen değer etiketleri (saf hesap): önce `degerEtiketAdimi` ile komşu etiketler ayrılır; sonra kendi sütununu taşan
 * etiket, taştığı komşu sütunun çubuğu etiketin tabanına uzanıyorsa (etiket o çubuğun üstüne binerdi) gizlenir.
 * `yukseklikler` çizilen çubuk boyu (px; değersiz sütunun taralı boyu dahil). Ölçüm yoksa hepsi görünür.
 */
export function gorunenDegerEtiketleri(
  metinler: string[],
  yukseklikler: number[],
  cizimPx: number | null,
  boslukPx = SUTUN_BOSLUGU,
  chPx = DEGER_CH,
): boolean[] {
  const n = metinler.length
  const adim = degerEtiketAdimi(metinler, cizimPx, boslukPx, chPx)
  if (!cizimPx || cizimPx <= 0) return metinler.map(() => true)
  const kolon = Math.max(1, (cizimPx - boslukPx * (n - 1)) / n)
  return metinler.map((m, i) => {
    if ((n - 1 - i) % adim !== 0) return false
    const tasma = (m.length * chPx + 4 - kolon) / 2          // bir yana taşan (px)
    if (tasma <= boslukPx) return true
    const boy = yukseklikler[i] ?? 0
    // etiket kendi çubuğunun `SUTUN_ICI_ARALIK` px üstünden başlar; komşu çubuk oraya uzanıyorsa üstüne biner
    return ![i - 1, i + 1].some((j) => j >= 0 && j < n && (yukseklikler[j] ?? 0) > boy + SUTUN_ICI_ARALIK)
  })
}

/** Eksen etiketi (13 px metin yazısı) ortalama karakter genişliği üst sınırı ve iki etiket arası en az boşluk (px). */
const EKSEN_CH = 8
const EKSEN_ARALIK = 8

/**
 * Eksen etiketi seyreltme (saf hesap): en uzun etiket bir sütun adımına (çizim genişliği / sütun sayısı) sığmıyorsa
 * etiketler `adim` sütunda bir yazılır — en son (vurgulu) sütundan geriye doğru, değer etiketleriyle aynı yön.
 * Çizim genişliği bilinmiyorsa (ölçüm yok): 12'den çok sütunda en çok ~12 etiket, azında hepsi.
 */
export function eksenEtiketAdimi(etiketler: string[], cizimPx: number | null, chPx = EKSEN_CH, aralikPx = EKSEN_ARALIK): number {
  const n = etiketler.length
  if (n === 0) return 1
  if (!cizimPx || cizimPx <= 0) return n > 12 ? Math.ceil(n / 12) : 1
  const en = Math.max(...etiketler.map((m) => m.length)) * chPx + aralikPx
  return Math.max(1, Math.ceil(en / (cizimPx / n)))
}

export interface EksenEtiketi {
  metin: string
  /** kutu içine kırpılmış merkez (text-anchor: middle) */
  x: number
  sol: number
  sag: number
  gorunur: boolean
}

/**
 * Tur 37-E — eksen etiketi seçimi (saf hesap, tüm grafiklerin ortak kuralı): her etiketin kutusu (karakter × `chPx`)
 * kendi x'inde ortalanır ve çizim kutusuna [0, genişlik] kırpılır (kutu dışına taşmaz). Görünenler: en son (vurgulu)
 * etiketten geriye `adim`da bir + İLK etiket (ilkle ya da kırpılmış sonla çakışan ara etiket düşer). `adim`, görünen komşu kutular arasında
 * en az `aralikPx` boşluk kalan en küçük değerdir — çakışan etiket ÇİZİLMEZ; ilk ve son her zaman görünür (ikisi bile
 * sığmıyorsa yalnız son).
 */
export function eksenEtiketleri(metinler: string[], xs: number[], genislik: number, chPx = EKSEN_CH, aralikPx = EKSEN_ARALIK): EksenEtiketi[] {
  const n = metinler.length
  const kutu: EksenEtiketi[] = metinler.map((m, i) => {
    const w = m.length * chPx
    const sol = Math.max(0, Math.min((xs[i] ?? 0) - w / 2, genislik - w))
    return { metin: m, x: sol + w / 2, sol, sag: sol + w, gorunur: false }
  })
  if (n === 0) return kutu
  const ayrik = (a: EksenEtiketi, b: EksenEtiketi) => b.sol >= a.sag + aralikPx
  const isaretle = (sec: number[]) => {
    for (const i of sec) kutu[i]!.gorunur = true
    return kutu
  }
  for (let adim = 1; adim < Math.max(2, n); adim++) {
    const sec: number[] = []
    for (let i = n - 1; i > 0; i -= adim) sec.unshift(i)
    // son kutu sağ kenara kırpılmış olabilir: sonla çakışan ara etiket düşer
    while (sec.length > 1 && !ayrik(kutu[sec[sec.length - 2]!]!, kutu[n - 1]!)) sec.splice(sec.length - 2, 1)
    while (sec.length > 1 && !ayrik(kutu[0]!, kutu[sec[0]!]!)) sec.shift()
    sec.unshift(0)
    if (sec.every((i, k) => k === 0 || ayrik(kutu[sec[k - 1]!]!, kutu[i]!))) return isaretle(sec)
  }
  return isaretle(n > 1 && ayrik(kutu[0]!, kutu[n - 1]!) ? [0, n - 1] : [n - 1])
}

/**
 * Sütun grafiği ekseni (Tur 37-E): sütun merkezleri ölçülen çizim genişliğinden (`bosluk` = sütun aralığı) →
 * `eksenEtiketleri`. Ölçüm yoksa (ilk çizim / test ortamı) 12'den çok sütunda ~12 etiket: sondan geriye `adim`da bir +
 * ilk (ilkine `adim`dan yakın ara etiket düşer).
 */
export function sutunEksenEtiketleri(metinler: string[], cizimPx: number | null, bosluk = SUTUN_BOSLUGU): { gorunur: boolean[]; tasar: boolean[] } {
  const n = metinler.length
  if (!cizimPx || cizimPx <= 0) {
    const adim = n > 12 ? Math.ceil(n / 12) : 1
    const gorunur = metinler.map((_, i) => i === 0 || ((n - 1 - i) % adim === 0 && i >= adim))
    return { gorunur, tasar: metinler.map(() => false) }
  }
  const kolon = Math.max(1, (cizimPx - bosluk * (n - 1)) / n)
  const xs = metinler.map((_, i) => i * (kolon + bosluk) + kolon / 2)
  const e = eksenEtiketleri(metinler, xs, cizimPx)
  return { gorunur: e.map((k) => k.gorunur), tasar: metinler.map((m) => m.length * EKSEN_CH > kolon) }
}

export function BarTrend({
  bars,
  formatValue,
  height = 180,
  highlightLast = true,
  label,
  footer,
}: {
  bars: Bar[]
  formatValue: (v: number) => string
  height?: number
  highlightLast?: boolean
  label: string
  footer?: ReactNode
}) {
  const all = bars.flatMap((b) => [b.value, b.prev ?? null]).filter(isNum)
  const max = all.length ? Math.max(...all, 0) : 0
  const h = (v: number) => (max > 0 ? Math.max(0, (v / max) * height) : 0)
  const dense = bars.length > 12
  const plotRef = useRef<HTMLDivElement>(null)
  const [cizimPx, setCizimPx] = useState<number | null>(null)
  useEffect(() => {
    const el = plotRef.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width
      if (w && w > 0) setCizimPx(Math.round(w))
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const metinler = bars.map((b) => (isNum(b.value) ? formatValue(b.value) : 'yok'))
  const gorunur = gorunenDegerEtiketleri(
    metinler,
    bars.map((b) => (isNum(b.value) ? h(b.value) : height * 0.25)),
    cizimPx,
  )
  // Tur 37-E: ay etiketi kısa Türkçe; seçim ölçülen genişlikten (ilk + son hep, çakışan yok); uçtaki geniş etiket
  // hücresine sola/sağa yaslanır → kutu dışına taşmaz
  const eksenMetin = bars.map((b) => fmtAyKisa(b.label))
  const eksen = sutunEksenEtiketleri(eksenMetin, cizimPx, dense ? 3 : SUTUN_BOSLUGU)
  return (
    <figure className="dui-bars" aria-label={label}>
      <div
        ref={plotRef}
        className={dense ? 'dui-bars__plot dui-bars__plot--dense' : 'dui-bars__plot'}
        role="list"
        style={{ gridTemplateColumns: `repeat(${bars.length}, minmax(0, 1fr))`, height: height + 24 }}
      >
        {bars.map((b, i) => {
          const hl = highlightLast && i === bars.length - 1
          const hv = isNum(b.value) ? h(b.value) : null
          const hp = isNum(b.prev) ? h(b.prev) : null
          return (
            <div key={b.key} className="dui-bars__col" role="listitem" title={b.title} aria-label={b.title}>
              {!dense && gorunur[i] && (
                <span className={hl ? 'dui-bars__val dui-bars__val--hl dui-num' : 'dui-bars__val dui-num'}>
                  {metinler[i]}
                </span>
              )}
              <div className="dui-bars__stack" style={{ height: Math.max(hv ?? height * 0.25, hp ?? 0) }}>
                {hv === null ? (
                  <div className="dui-bars__bar dui-bars__bar--none" style={{ height: height * 0.25 }} />
                ) : (
                  <div className={hl ? 'dui-bars__bar dui-bars__bar--hl' : 'dui-bars__bar'} style={{ height: hv }} />
                )}
                {hp !== null && <div className="dui-bars__ghost" style={{ height: hp }} />}
              </div>
            </div>
          )
        })}
      </div>
      <div className="dui-bars__axis" style={{ gridTemplateColumns: `repeat(${bars.length}, minmax(0, 1fr))` }} aria-hidden="true">
        {bars.map((b, i) => (
          <span
            key={b.key}
            className={highlightLast && i === bars.length - 1 ? 'dui-bars__lbl dui-bars__lbl--hl' : 'dui-bars__lbl'}
            style={eksen.tasar[i] && bars.length > 1 && (i === 0 || i === bars.length - 1) ? { justifyContent: i === 0 ? 'flex-start' : 'flex-end' } : undefined}
          >
            {eksen.gorunur[i] ? eksenMetin[i] : ''}
          </span>
        ))}
      </div>
      {footer && <figcaption className="dui-bars__foot">{footer}</figcaption>}
    </figure>
  )
}

/**
 * Yatay çubuk satırı (tasarım HBar): etiket · çubuk · değer · alt not. Değer yoksa çubuk TARALI ve
 * "veri yok" yazar (0 çizilmez). `marks` kesikli eşik çizgileridir (ör. 60 ve 80). `series` verilirse dolgu kategorik
 * seri rengini alır (renk tablosundan; yargı değil kimlik taşır) — `tone`un yerine geçer.
 */
export function HBar({
  label,
  value,
  max,
  valueText,
  note,
  tone = 'notr',
  marks,
  title,
  series,
}: {
  label: ReactNode
  value: number | null
  max: number
  valueText?: ReactNode
  note?: ReactNode
  tone?: 'notr' | 'iyi' | 'uyari' | 'kotu'
  marks?: number[]
  title?: string
  series?: SeriesTone
}) {
  const pct = isNum(value) && max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : null
  return (
    <div className={`dui-hbar dui-hbar--${tone}`} title={title}>
      <span className="dui-hbar__label">{label}</span>
      <span className={pct === null ? 'dui-hbar__track dui-hbar__track--none' : 'dui-hbar__track'} aria-hidden="true">
        {pct !== null && <span className={series === undefined ? 'dui-hbar__fill' : `dui-hbar__fill dui-stackbar__seg--${series}`} style={{ width: `${pct}%` }} />}
        {marks?.map((m) => (
          <span key={m} className="dui-hbar__mark" style={{ left: `${(m / max) * 100}%` }} />
        ))}
      </span>
      <span className="dui-hbar__value dui-num">{pct === null ? <span className="dui-nodata">veri yok</span> : valueText ?? value}</span>
      {note && <span className="dui-hbar__note">{note}</span>}
    </div>
  )
}

/**
 * Referans işareti (Tur 31-B, mesaj21): kısa yatay çizgi, ortada dikey referans çizgisi, nokta değerin referansa göre
 * KONUMU. Konum çağırandan (sunucudan) gelir — bileşen hesaplamaz, yönü iyi/kötü diye boyamaz. `konum` yoksa çizilmez.
 */
export function RefMark({ konum, label }: { konum: 'ust' | 'alt' | 'esit' | null | undefined; label: string }) {
  if (!konum) return null
  return (
    <span className={`dui-refmark dui-refmark--${konum}`} data-testid="konum-isareti" data-konum={konum} role="img" aria-label={label} title={label}>
      <span className="dui-refmark__line" />
      <span className="dui-refmark__ref" />
      <span className="dui-refmark__dot" />
    </span>
  )
}

export interface ChainStage {
  key: string
  /** üst satır (ör. "Kademe 2") */
  label: string
  /** ana değer (ör. "2,9") */
  value: ReactNode
  unit?: string
  /** alt not (ör. "22 onay") */
  sub?: ReactNode
  /** istisna = turuncu işaret (renk tek anlam) */
  tone?: 'istisna'
  /** istisnanın kısa adı (ör. "en uzun") — etiketin yanına yazılır */
  toneText?: string
}

/**
 * Aşama zinciri (Tur 31-B): soldan sağa aşamalar ve arada ok; telefonda (≤767 px) yukarıdan aşağı. Değerler çağırandan;
 * vurgu yalnız `tone: 'istisna'` ile (turuncu sol/üst çizgi + metin), başka renk yok.
 */
export function StageChain({ stages, label }: { stages: ChainStage[]; label: string }) {
  return (
    <ol className="dui-chain" aria-label={label}>
      {stages.map((s) => (
        <li key={s.key} className={s.tone ? 'dui-chain__stage dui-chain__stage--istisna' : 'dui-chain__stage'} data-testid="kademe" data-ton={s.tone ?? undefined}>
          <span className="dui-chain__label">
            {s.label}
            {s.tone && s.toneText ? ` · ${s.toneText}` : ''}
          </span>
          <span className="dui-chain__value dui-num">
            {s.value}
            {s.unit && <span className="dui-chain__unit"> {s.unit}</span>}
          </span>
          {s.sub && <span className="dui-chain__sub">{s.sub}</span>}
        </li>
      ))}
    </ol>
  )
}
