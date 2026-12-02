import { useEffect, useRef, useState, type RefObject } from 'react'
import { isNum } from './format'
import type { SeriesTone } from './Plots'

/**
 * Denk UI 1.5 (mesaj9 M1/M2/M7): zaman ekseninde nokta + basamak çizgisi, işaretli değişim çubukları, dağılım şeridi.
 * Bileşenler HESAP YAPMAZ: değerler, tonlar, ölçek dışı noktalar ve etiketler çağırandan gelir. Ölçek YALNIZ
 * çizime giren değerlerden kurulur — ölçek dışı (`outside`) değerler üst şeritte işaretlenir, eksene girmez.
 */

const AY = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara']
const GUN_MS = 86_400_000
/** ISO tarih (YYYY-MM-DD) → gün sayısı (UTC; saat dilimi kaymaz) */
const gun = (iso: string) => Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)) / GUN_MS

function adim(span: number, n: number): number {
  const ham = span / Math.max(1, n)
  const us = 10 ** Math.floor(Math.log10(ham))
  const k = ham / us
  return (k <= 1 ? 1 : k <= 2 ? 2 : k <= 2.5 ? 2.5 : k <= 5 ? 5 : 10) * us
}
/** lo..hi aralığında "yuvarlak" tik değerleri (en az 2). */
export function niceTicks(lo: number, hi: number, n = 4): number[] {
  if (!(hi > lo)) return [lo]
  const s = adim(hi - lo, n)
  const out: number[] = []
  for (let v = Math.ceil(lo / s - 1e-9) * s; v <= hi + s * 1e-9; v += s) out.push(Math.round(v / s) * s || 0)
  return out.length >= 2 ? out : [lo, hi]
}
const solBosluk = (etiketler: string[]) => Math.max(40, 14 + 7 * Math.max(0, ...etiketler.map((e) => e.length)))

export interface TimePoint {
  key: string
  /** ISO tarih YYYY-MM-DD */
  t: string
  y: number
  tone: SeriesTone
  title: string
  strong?: boolean
}
export interface TimeStep {
  key: string
  from: string
  to: string
  /** null = o aralıkta veri yok: çizgi KESİLİR, aralık taralı (0'a inmez, köprülenmez) */
  y: number | null
  title?: string
}
export interface TimeMarker {
  key: string
  t: string
  y: number
  title: string
}
export interface TimeOutside {
  key: string
  t: string
  text: string
  title: string
}

/**
 * Zaman ekseninde nokta grafiği: noktalar (seri rengi), basamak çizgisi (ör. dönem ortalaması; boş dönem taralı ve
 * kesik), ikinci katman elmas işaretler (kesikli çizgiyle bağlı) ve ölçek dışı üst şerit.
 */
export function TimeScatter({
  points,
  steps = [],
  markers = [],
  outside = [],
  formatY,
  label,
  gapLabel,
  outsideLabel = 'dışı',
  width = 640,
  height = 260,
}: {
  points: TimePoint[]
  steps?: TimeStep[]
  markers?: TimeMarker[]
  outside?: TimeOutside[]
  formatY: (v: number) => string
  label: string
  /** boş aralık bandının etiketi (ilk bandın üstünde) */
  gapLabel?: string
  outsideLabel?: string
  width?: number
  height?: number
}) {
  const ys = [...points.map((p) => p.y), ...markers.map((m) => m.y), ...steps.map((s) => s.y).filter(isNum)]
  if (ys.length === 0) return null
  const ts = [...points.map((p) => p.t), ...markers.map((m) => m.t), ...outside.map((o) => o.t), ...steps.flatMap((s) => [s.from, s.to])].map(gun)
  let t0 = Math.min(...ts)
  let t1 = Math.max(...ts)
  if (t1 - t0 < 20) {
    t0 -= 10
    t1 += 10
  }
  const lo0 = Math.min(...ys)
  const hi0 = Math.max(...ys)
  const span = hi0 - lo0 || Math.abs(hi0) * 0.1 || 1
  // pozitif değerlerde eksen 0'ın altına inmez (negatif fiyat tiki uydurulmaz)
  const ticks = niceTicks(lo0 >= 0 ? Math.max(0, lo0 - span * 0.05) : lo0 - span * 0.05, hi0 + span * 0.05, 4)
  const lo = Math.min(lo0, ticks[0] ?? lo0)
  const hi = Math.max(hi0, ticks[ticks.length - 1] ?? hi0)
  const serit = outside.length > 0 ? 30 : 0
  const PAD = { l: solBosluk(ticks.map(formatY)), r: 16, t: 12 + serit, b: 28 }
  const x = (iso: string) => PAD.l + ((gun(iso) - t0) / (t1 - t0)) * (width - PAD.l - PAD.r)
  const y = (v: number) => height - PAD.b - ((v - lo) / (hi - lo || 1)) * (height - PAD.t - PAD.b)
  // ay tikleri: ayın 15'i (ay adı), ay başı ince çizgi
  const aylar: { key: string; mid: string; ad: string }[] = []
  {
    const a = new Date(t0 * GUN_MS)
    let yy = a.getUTCFullYear()
    let mm = a.getUTCMonth()
    for (let i = 0; i < 40; i++) {
      const mid = `${yy}-${String(mm + 1).padStart(2, '0')}-15`
      if (gun(mid) > t1 + 15) break
      if (gun(mid) >= t0 - 15) aylar.push({ key: mid, mid, ad: AY[mm] + (mm === 0 ? ` ${String(yy).slice(2)}` : '') })
      mm += 1
      if (mm === 12) {
        mm = 0
        yy += 1
      }
    }
  }
  const seyrek = Math.ceil(aylar.length / 12)
  const clampX = (v: number) => Math.max(PAD.l, Math.min(width - PAD.r, v))
  // boş aralıklar: ardışık null basamaklar tek bant
  const bantlar: { from: string; to: string }[] = []
  for (const s of steps) {
    if (s.y !== null) continue
    const son = bantlar[bantlar.length - 1]
    if (son && son.to === s.from) son.to = s.to
    else bantlar.push({ from: s.from, to: s.to })
  }
  const ms = [...markers].sort((a, b) => (a.t < b.t ? -1 : a.t > b.t ? 1 : 0))
  return (
    <svg className="dui-plot dui-tplot" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label}>
      {bantlar.map((b, i) => (
        <g key={`bant-${b.from}`}>
          <rect className="dui-tplot__gap" x={clampX(x(b.from))} y={PAD.t} width={Math.max(0, clampX(x(b.to)) - clampX(x(b.from)))} height={height - PAD.t - PAD.b} />
          {i === 0 && gapLabel && (
            <text className="dui-plot__dot-label dui-tplot__gaplabel" x={(clampX(x(b.from)) + clampX(x(b.to))) / 2} y={PAD.t + 14}>
              {gapLabel}
            </text>
          )}
        </g>
      ))}
      {ticks.map((t) => (
        <g key={t}>
          <line className="dui-plot__grid" x1={PAD.l} x2={width - PAD.r} y1={y(t)} y2={y(t)} />
          <text className="dui-plot__tick dui-plot__tick--y" x={PAD.l - 6} y={y(t) + 4}>
            {formatY(t)}
          </text>
        </g>
      ))}
      {serit > 0 && (
        <g className="dui-tplot__outside">
          <text className="dui-plot__tick" x={4} y={20}>
            {outsideLabel}
          </text>
          <line className="dui-tplot__outline" x1={PAD.l} x2={width - PAD.r} y1={16} y2={16} />
          {outside.map((o) => {
            const ox = clampX(x(o.t))
            const sag = ox > width * 0.6
            return (
              <g key={o.key}>
                <circle className="dui-tplot__outdot" cx={ox} cy={16} r={5}>
                  <title>{o.title}</title>
                </circle>
                {outside.length === 1 && (
                  <text className="dui-plot__dot-label dui-num" x={sag ? ox - 9 : ox + 9} y={20} textAnchor={sag ? 'end' : 'start'}>
                    {o.text}
                  </text>
                )}
              </g>
            )
          })}
        </g>
      )}
      {steps.map((s) =>
        s.y === null ? null : (
          <line key={s.key} className="dui-tplot__step" x1={clampX(x(s.from)) + 2} x2={clampX(x(s.to)) - 2} y1={y(s.y)} y2={y(s.y)}>
            {s.title && <title>{s.title}</title>}
          </line>
        ),
      )}
      {ms.length > 1 && <polyline className="dui-tplot__mline" points={ms.map((m) => `${x(m.t).toFixed(1)},${y(m.y).toFixed(1)}`).join(' ')} />}
      {ms.map((m) => {
        const cx = x(m.t)
        const cy = y(m.y)
        return (
          <path key={m.key} className="dui-tplot__marker" d={`M${cx} ${cy - 5}L${cx + 5} ${cy}L${cx} ${cy + 5}L${cx - 5} ${cy}Z`}>
            <title>{m.title}</title>
          </path>
        )
      })}
      {points.map((p) => (
        <circle key={p.key} className={`dui-tplot__dot dui-line__s--${p.tone}${p.strong ? ' dui-tplot__dot--strong' : ''}`} cx={x(p.t)} cy={y(p.y)} r={p.strong ? 5.5 : 4}>
          <title>{p.title}</title>
        </circle>
      ))}
      {aylar.map((a, i) =>
        i % seyrek === 0 ? (
          <text key={a.key} className="dui-plot__tick dui-plot__tick--x" x={x(a.mid)} y={height - 8}>
            {a.ad}
          </text>
        ) : null,
      )}
    </svg>
  )
}

export interface DeltaBar {
  key: string
  label: string
  /** tam etiket sığmazsa kullanılan kısa biçim (ör. "18.03.2026" → "18.03"); yoksa etiket seyreltilir */
  shortLabel?: string
  /**
   * x etiketinin altındaki ikinci satır (ör. "aynı gün 2", "ölçek kesik"). Tüm çubuklarda aynıysa çizilmez; sığmazsa
   * kısaltılır ("…") ya da gizlenir — tam metin her durumda çubuğun ipucundadır.
   */
  sub?: string
  /** null = çubuk yok (hesaplanmadı); `note` sıfır çizgisinde yazılır — 0 çizilmez */
  value: number | null
  tone: 'iyi' | 'kotu' | 'notr'
  valueText?: string
  note?: string
  title?: string
}

/** 12 px yazının tahmini karakter genişliği (px): sayı yazısı eş aralıklı (0,6 em), alt satır orantılı — büyük harfe göre pay */
const KAR_SAYI = 7.2
const KAR_METIN = 7.5
/** iki komşu eksen yazısı arasında bırakılan en az boşluk (px) */
const ARA = 8
/** kısaltılmış alt satırda "…" dışında kalması gereken en az karakter; daha azı sığıyorsa satır gizlenir */
const EN_AZ_ALT = 4

/** Yazı genişlikleri `w` (boşsa yazı yok) olan çubuklardan, sondan başlayıp her `k`'ncıyı alınca hiçbiri çakışmıyor mu? */
function cakismaz(w: number[], merkez: (i: number) => number, genislik: number, k: number, solSinir: number): boolean {
  let sagSinir = -Infinity
  for (let i = (w.length - 1) % k; i < w.length; i += k) {
    const g = w[i] ?? 0
    if (g <= 0) continue
    const sol = Math.max(solSinir, Math.min(genislik - g, merkez(i) - g / 2))
    if (sol < sagSinir + ARA) return false
    sagSinir = sol + g
  }
  return true
}
/** `solSinir`: yazının girmeyeceği sol alan (ör. y ekseni etiketleri) — yazı bu sınırın sağına kırpılır */
function enKucukAdim(w: number[], merkez: (i: number) => number, genislik: number, solSinir = 0): number {
  for (let k = 1; k < w.length; k++) if (cakismaz(w, merkez, genislik, k, solSinir)) return k
  return Math.max(1, w.length)
}

export interface DeltaDuzen {
  /** her çubuğun x etiketi (null = seyreltildi) ve yazının ekrana kırpılmış merkezi */
  etiket: ({ metin: string; x: number } | null)[]
  /** her çubuğun alt satırı (kısaltılmış olabilir; null = çizilmez) */
  alt: (string | null)[]
  /**
   * çubuk üstü yazılar — sayısal çubukta değer yazısı, değersiz çubukta not — tek şeritte seyreltilir: kırpılmış merkez
   * `x` ve taban çizgisi `y` (null = seyreltildi / yazı yok). Hiçbiri y ekseni etiket alanına (solPay solu) girmez.
   */
  deger: ({ x: number; y: number } | null)[]
  not: ({ x: number; y: number } | null)[]
  /**
   * nötr bant yazısı: bant alt kenarının üstünde sağ / sol kenar (y ekseni alanının sağı), sonra altında sağ / sol;
   * dördü de bir çubuğa ya da değer/not yazısına biniyorsa yazılmaz (null) — metin nötr bandın ipucunda kalır.
   */
  notr: { x: number; y: number; anchor: 'start' | 'end' } | null
  /** çizilen çubuk dikdörtgenleri (yerleşimde engel; null = değersiz çubuk) */
  cubuk: ({ s: number; e: number; ust: number; alt: number } | null)[]
  /** çubuğun ipucu: çağıranın `title`'ı + ekranda görünmeyen/kısalan her yazının tam hâli ('' = ipucu yok) */
  ipucu: string[]
}

/**
 * Tur 93: eksen yazılarının yerleşimi (çizimden bağımsız, saf hesap). Hiçbir yazı komşusuyla çakışmaz:
 * 1) tam etiketler sığıyorsa hepsi; sığmıyorsa kısa biçim (varsa), o da sığmıyorsa sondan başlayarak seyreltilir.
 * 2) alt satır tüm çubuklarda aynıysa çizilmez; değilse görünen etiketin payına (adım × dilim − boşluk) kısaltılır,
 *    `EN_AZ_ALT` karakter sığmıyorsa gizlenir. 3) değer yazısı ve not (değersiz çubuk) tek şeritte
 *    seyreltilir, y ekseni alanına girmez; eksi çubuğun değeri x etiketi bandına düşecekse sıfır çizgisinin üstüne alınır.
 * Gizlenen/kısalan her metin ipucunda tam hâliyle durur — bilgi kaybolmaz.
 */
export interface DeltaDikey {
  yukseklik: number
  ust: number
  alt: number
  clip: number
  /** nötr bandın yarı genişliği ve yazısı (yazı yoksa yerleşim yapılmaz) */
  neutral?: number
  neutralLabel?: string
}
export function deltaDuzeni(
  bars: readonly DeltaBar[],
  genislik: number,
  solPay: number,
  sagPay: number,
  dikey: DeltaDikey = { yukseklik: 230, ust: 22, alt: 40, clip: 10 },
): DeltaDuzen {
  const n = bars.length
  const slot = (genislik - solPay - sagPay) / Math.max(1, n)
  const merkez = (i: number) => solPay + slot * i + slot / 2
  const tamW = bars.map((b) => b.label.length * KAR_SAYI)
  let metinler = bars.map((b) => b.label)
  let adim = enKucukAdim(tamW, merkez, genislik)
  if (adim > 1 && bars.some((b) => b.shortLabel)) {
    const kisa = bars.map((b) => b.shortLabel ?? b.label)
    const kAdim = enKucukAdim(kisa.map((m) => m.length * KAR_SAYI), merkez, genislik)
    if (kAdim < adim) {
      metinler = kisa
      adim = kAdim
    }
  }
  const gorunur = (i: number) => (n - 1 - i) % adim === 0
  const etiket = metinler.map((m, i) => {
    if (!gorunur(i) || !m) return null
    const g = m.length * KAR_SAYI
    return { metin: m, x: Math.max(0, Math.min(genislik - g, merkez(i) - g / 2)) + g / 2 }
  })

  const altlar = bars.map((b) => b.sub ?? '')
  const hepsiAyni = n > 1 && altlar.every((s) => s !== '' && s === altlar[0])
  const alt = altlar.map((s, i) => {
    if (!s || hepsiAyni || !gorunur(i)) return null
    const pay = Math.min(adim * slot - ARA, 2 * Math.min(merkez(i), genislik - merkez(i)))
    const sigan = Math.floor(pay / KAR_METIN)
    if (s.length <= sigan) return s
    return sigan - 1 >= EN_AZ_ALT ? `${s.slice(0, sigan - 1).trimEnd()}…` : null
  })

  // Çubuk üstü şerit: değer yazısı (sayısal çubuk) ve not (değersiz çubuk) aynı yükseklik bandına düşebilir → birlikte
  // seyreltilir; y ekseni etiketlerine girmesin diye solPay'in sağına kırpılır.
  const { yukseklik, ust, alt: altPay, clip } = dikey
  const yv = (v: number) => ust + ((clip - Math.max(-clip, Math.min(clip, v))) / (2 * clip)) * (yukseklik - ust - altPay)
  const sayisal = (b: DeltaBar) => b.value !== null && isNum(b.value)
  const ustW = bars.map((b) => (sayisal(b) ? (b.valueText ? b.valueText.length * KAR_SAYI : 0) : b.note ? b.note.length * KAR_METIN : 0))
  const uAdim = enKucukAdim(ustW, merkez, genislik, solPay)
  const ustX = (i: number) => {
    const g = ustW[i] ?? 0
    return g > 0 && (n - 1 - i) % uAdim === 0 ? Math.max(solPay, Math.min(genislik - g, merkez(i) - g / 2)) + g / 2 : null
  }
  const y0 = yv(0)
  const deger = bars.map((b, i) => {
    const x = sayisal(b) ? ustX(i) : null
    if (x === null) return null
    const v = b.value as number
    const h = Math.max(3, Math.abs(yv(v) - y0))
    // eksi çubuğun altına yazı çizim alanı dibini (x etiketi bandı) aşacaksa sıfır çizgisinin üstüne alınır
    const y = v >= 0 ? y0 - h - 4 : y0 + h + 12 <= yukseklik - altPay ? y0 + h + 12 : y0 - 4
    return { x, y }
  })
  const bw = Math.max(4, Math.min(44, slot * 0.6))
  const cubuk = bars.map((b, i) => {
    if (!sayisal(b)) return null
    const v = b.value as number
    const h = Math.max(3, Math.abs(yv(v) - y0))
    const ust = v >= 0 ? y0 - h : y0
    return { s: merkez(i) - bw / 2, e: merkez(i) + bw / 2, ust, alt: ust + h }
  })
  const not = bars.map((b, i) => {
    const x = sayisal(b) ? null : ustX(i)
    return x === null ? null : { x, y: y0 - 6 }
  })

  const ipucu = bars.map((b, i) => {
    const t = b.title ?? ''
    const ek: string[] = []
    if (etiket[i]?.metin !== b.label && b.label && !t.includes(b.label)) ek.push(b.label)
    const parca = [...ek, ...(t ? [t] : [])]
    if (b.sub && alt[i] !== b.sub && !t.includes(b.sub)) parca.push(b.sub)
    if (b.valueText && sayisal(b) && deger[i] === null && !t.includes(b.valueText)) parca.push(b.valueText)
    if (b.note && !sayisal(b) && not[i] === null && !t.includes(b.note)) parca.push(b.note)
    return parca.join(' · ')
  })
  // Nötr bant yazısı çubuk ve çubuk üstü yazılarla aynı alanda: çubuklara ve değer/not kutularına binmeyen ilk yer seçilir.
  let notr: DeltaDuzen['notr'] = null
  if (dikey.neutralLabel && dikey.neutral !== undefined) {
    const kutu = (x: number, g: number, y: number) => ({ s: x - g / 2, e: x + g / 2, ust: y - 10, alt: y + 3 })
    const engeller = [
      ...cubuk.flatMap((c) => (c ? [c] : [])),
      ...deger.flatMap((p, i) => (p ? [kutu(p.x, (bars[i]?.valueText ?? '').length * KAR_SAYI, p.y)] : [])),
      ...not.flatMap((p, i) => (p ? [kutu(p.x, (bars[i]?.note ?? '').length * KAR_METIN, p.y)] : [])),
    ]
    const g = dikey.neutralLabel.length * KAR_METIN
    // bant alt kenarının hemen üstü (sağ, sol), sonra hemen altı (sağ, sol)
    const adaylar = [yv(-dikey.neutral) - 2, yv(-dikey.neutral) + 12].flatMap((y) => [
      { x: genislik - sagPay - 4, y, anchor: 'end' as const, s: genislik - sagPay - 4 - g },
      { x: solPay + 4, y, anchor: 'start' as const, s: solPay + 4 },
    ])
    const bos = adaylar.find((a) => engeller.every((k) => a.s + g + 4 <= k.s || k.e + 4 <= a.s || a.y + 3 + 2 <= k.ust || k.alt + 2 <= a.y - 10))
    notr = bos ? { x: bos.x, y: bos.y, anchor: bos.anchor } : null
  }
  return { etiket, alt, deger, not, notr, cubuk, ipucu }
}

/** SVG'nin ölçülen genişliği (px); ölçü yoksa (ilk çizim, test ortamı) null. */
function useSvgGenisligi(ref: RefObject<SVGSVGElement | null>, etkin: boolean): number | null {
  const [olcu, setOlcu] = useState<number | null>(null)
  useEffect(() => {
    const el = ref.current
    if (!etkin || !el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width
      if (w && w > 0) setOlcu(Math.round(w))
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [ref, etkin])
  return olcu
}

/**
 * İşaretli değişim çubukları: sıfır çizgisi, ±`neutral` nötr bant (sınır dahil — ton çağırandan), ±`clip` ölçek; ölçeği
 * aşan çubuk kesilir (kırık işaret) ve değeri yazılı kalır.
 * Tur 93: viewBox = kabın ÖLÇÜLEN genişliği (yazı her genişlikte 12 px; sabit 640 ölçeklenince geniş çekmecede yazı
 * büyüyüp komşusuna biniyordu). `width` verilirse ölçülmez. Eksen yazılarının yerleşimi `deltaDuzeni`'nde.
 */
export function DeltaBars({
  bars,
  neutral,
  neutralLabel,
  clip = 10,
  formatTick,
  label,
  width: sabitGenislik,
  height = 230,
}: {
  bars: DeltaBar[]
  neutral: number
  neutralLabel?: string
  clip?: number
  formatTick: (v: number) => string
  label: string
  width?: number
  height?: number
}) {
  const ref = useRef<SVGSVGElement>(null)
  const olcu = useSvgGenisligi(ref, sabitGenislik === undefined && bars.length > 0)
  if (bars.length === 0) return null
  const width = sabitGenislik ?? (olcu !== null ? Math.max(240, olcu) : 640)
  const ticks = [-clip, -clip / 2, 0, clip / 2, clip]
  const PAD = { l: solBosluk(ticks.map(formatTick)), r: 12, t: 22, b: 40 }
  const y = (v: number) => PAD.t + ((clip - Math.max(-clip, Math.min(clip, v))) / (2 * clip)) * (height - PAD.t - PAD.b)
  const slot = (width - PAD.l - PAD.r) / bars.length
  const bw = Math.max(4, Math.min(44, slot * 0.6))
  const duzen = deltaDuzeni(bars, width, PAD.l, PAD.r, { yukseklik: height, ust: PAD.t, alt: PAD.b, clip, neutral, neutralLabel })
  return (
    <svg ref={ref} className="dui-plot dui-dbars" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label}>
      <rect className="dui-dbars__neutral" x={PAD.l} width={width - PAD.l - PAD.r} y={y(neutral)} height={Math.max(1, y(-neutral) - y(neutral))}>
        {neutralLabel && <title>{neutralLabel}</title>}
      </rect>
      {ticks.map((t) => (
        <g key={t}>
          <line className={t === 0 ? 'dui-dbars__zero' : 'dui-plot__grid'} x1={PAD.l} x2={width - PAD.r} y1={y(t)} y2={y(t)} />
          <text className="dui-plot__tick dui-plot__tick--y" x={PAD.l - 6} y={y(t) + 4}>
            {formatTick(t)}
          </text>
        </g>
      ))}
      {bars.map((b, i) => {
        const cx = PAD.l + slot * i + slot / 2
        const et = duzen.etiket[i]
        const alt = duzen.alt[i]
        const ipucu = duzen.ipucu[i]
        const yazilar = (
          <>
            {et && (
              <text className="dui-plot__tick dui-plot__tick--x" x={et.x} y={height - 22}>
                {et.metin}
                {ipucu && <title>{ipucu}</title>}
              </text>
            )}
            {alt && (
              <text className="dui-plot__dot-label dui-dbars__sub" x={cx} y={height - 6} textAnchor="middle">
                {alt}
                {ipucu && <title>{ipucu}</title>}
              </text>
            )}
          </>
        )
        if (b.value === null || !isNum(b.value)) {
          return (
            <g key={b.key}>
              {b.note && duzen.not[i] && (
                <text className="dui-plot__dot-label dui-dbars__note" x={duzen.not[i]?.x} y={duzen.not[i]?.y} textAnchor="middle">
                  {b.note}
                  {ipucu && <title>{ipucu}</title>}
                </text>
              )}
              {yazilar}
            </g>
          )
        }
        const v = b.value
        const kesik = Math.abs(v) > clip
        const y0 = y(0)
        const y1 = y(v)
        const h = Math.max(3, Math.abs(y1 - y0))
        const top = v >= 0 ? y0 - h : y0
        return (
          <g key={b.key} className={`dui-dbars__bar dui-dbars__bar--${b.tone}`}>
            <rect x={cx - bw / 2} y={top} width={bw} height={h}>
              {ipucu && <title>{ipucu}</title>}
            </rect>
            {kesik && <path className="dui-dbars__cut" d={`M${cx - bw / 2} ${v > 0 ? top + 6 : top + h - 6}l${bw / 4} -4l${bw / 4} 4l${bw / 4} -4l${bw / 4} 4`} />}
            {b.valueText && duzen.deger[i] && (
              <text className="dui-dbars__value dui-num" x={duzen.deger[i]?.x} y={duzen.deger[i]?.y} textAnchor="middle">
                {b.valueText}
              </text>
            )}
            {yazilar}
          </g>
        )
      })}
      {/* çubuklardan SONRA: hiçbir çubuk yazıyı örtmez (yerleşim zaten çubuklara binmeyen yeri seçer) */}
      {neutralLabel && duzen.notr && (
        <text className="dui-plot__dot-label" x={duzen.notr.x} y={duzen.notr.y} textAnchor={duzen.notr.anchor}>
          {neutralLabel}
        </text>
      )}
    </svg>
  )
}

export interface StripValue {
  key: string
  value: number
  title: string
  /** vurgulanan değer (ör. bu kayıt): büyük, tonlu, altında etiket */
  strong?: boolean
}

/**
 * Dağılım şeridi: değerler yatay eksende nokta; çeyrekler arası kutu, medyan çizgisi; vurgulanan değer tonlu ve
 * etiketli. Çeyrek/medyan verilmezse (az örnek) yalnız noktalar çizilir.
 */
export function DistributionStrip({
  values,
  median,
  q1,
  q3,
  formatValue,
  label,
  medianLabel = 'medyan',
  strongLabel,
  strongTone = 'notr',
  width = 560,
  height = 110,
}: {
  values: StripValue[]
  median: number | null
  q1: number | null
  q3: number | null
  formatValue: (v: number) => string
  label: string
  medianLabel?: string
  strongLabel?: string
  strongTone?: 'iyi' | 'kotu' | 'notr'
  width?: number
  height?: number
}) {
  if (values.length === 0) return null
  const vs = values.map((v) => v.value)
  const lo0 = Math.min(...vs)
  const hi0 = Math.max(...vs)
  const span = hi0 - lo0 || Math.abs(hi0) * 0.1 || 1
  const lo = lo0 - span * 0.06
  const hi = hi0 + span * 0.06
  const PAD = { l: 12, r: 12 }
  const x = (v: number) => PAD.l + ((v - lo) / (hi - lo)) * (width - PAD.l - PAD.r)
  const cy = 50
  const s = values.find((v) => v.strong)
  return (
    <svg className="dui-plot dui-dstrip" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label}>
      <line className="dui-plot__grid" x1={PAD.l} x2={width - PAD.r} y1={cy} y2={cy} />
      {isNum(q1) && isNum(q3) && <rect className="dui-dstrip__box" x={x(q1)} y={cy - 12} width={Math.max(1, x(q3) - x(q1))} height={24} />}
      {isNum(median) && (
        <g>
          <line className="dui-dstrip__median" x1={x(median)} x2={x(median)} y1={cy - 16} y2={cy + 16} />
          <text className="dui-plot__dot-label dui-num" x={x(median)} y={cy - 22} textAnchor="middle">
            {medianLabel} {formatValue(median)}
          </text>
        </g>
      )}
      {values.map((v) =>
        v.strong ? null : (
          <circle key={v.key} className="dui-dstrip__dot" cx={x(v.value)} cy={cy} r={4}>
            <title>{v.title}</title>
          </circle>
        ),
      )}
      {s && (
        <g className={`dui-dstrip__strong dui-dstrip__strong--${strongTone}`}>
          <line x1={x(s.value)} x2={x(s.value)} y1={cy + 6} y2={cy + 22} />
          <circle cx={x(s.value)} cy={cy} r={6}>
            <title>{s.title}</title>
          </circle>
          {strongLabel && (
            <text className="dui-num" x={x(s.value)} y={cy + 36} textAnchor={x(s.value) > width * 0.75 ? 'end' : x(s.value) < width * 0.25 ? 'start' : 'middle'}>
              {strongLabel}
            </text>
          )}
        </g>
      )}
      <text className="dui-plot__tick" x={PAD.l} y={height - 6}>
        {formatValue(lo0)}
      </text>
      <text className="dui-plot__tick" x={width - PAD.r} y={height - 6} textAnchor="end">
        {formatValue(hi0)}
      </text>
    </svg>
  )
}
