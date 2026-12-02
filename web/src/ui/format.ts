import { isValidElement, type ReactNode } from 'react'

/**
 * Denk UI sayı biçimleri (tr-TR). İş alanından bağımsız.
 * Kural: değer yoksa (null/undefined/NaN) biçimlendirici null döner — çağıran "veri yok" gösterir, 0 DEĞİL.
 */
const INT = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 0 })
const ONE = new Intl.NumberFormat('tr-TR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

export function isNum(v: unknown): v is number {
  return typeof v === 'number' && Number.isFinite(v)
}

/** 2241 → "2.241" */
export function fmtInt(v: unknown): string | null {
  return isNum(v) ? INT.format(Math.round(v)) : null
}

/** 19.73 → "19,7" */
export function fmtOne(v: unknown): string | null {
  return isNum(v) ? ONE.format(v) : null
}

/** Büyük tutarı ölçekli yazar: 373_900_000 → { value: "373,9", scale: "Mn" }. */
export function fmtScaled(v: unknown): { value: string; scale: string } | null {
  if (!isNum(v)) return null
  const a = Math.abs(v)
  if (a >= 1e9) return { value: ONE.format(v / 1e9), scale: 'Mr' }
  if (a >= 1e6) return { value: ONE.format(v / 1e6), scale: 'Mn' }
  if (a >= 1e4) return { value: ONE.format(v / 1e3), scale: 'Bin' }
  return { value: INT.format(Math.round(v)), scale: '' }
}

/** Ölçekli tutar tek metin: "373,9 Mn" */
export function fmtAmount(v: unknown, unit?: string): string | null {
  const s = fmtScaled(v)
  if (!s) return null
  return [s.value, s.scale, unit].filter(Boolean).join(' ')
}

/** 12.04 → "%12,0" (Türkçe yüzde işareti önde). İşaret istenirse "+%12,0" / "−%3,1". */
export function fmtPct(v: unknown, opts?: { signed?: boolean }): string | null {
  if (!isNum(v)) return null
  const body = `%${ONE.format(Math.abs(v))}`
  if (!opts?.signed) return v < 0 ? `−${body}` : body
  if (Math.abs(v) < 0.05) return body
  return v > 0 ? `+${body}` : `−${body}`
}

/** İşaretli fark: 2.4 → "+2,4", -2.7 → "−2,7" */
export function fmtSigned(v: unknown, digits: 0 | 1 = 1): string | null {
  if (!isNum(v)) return null
  const f = digits === 0 ? INT : ONE
  const body = f.format(Math.abs(v))
  if (v > 0) return `+${body}`
  if (v < 0) return `−${body}`
  return body
}

/** Yüzde değişim (önceki 0 ise tanımsız → null). */
export function pctChange(cur: unknown, prev: unknown): number | null {
  if (!isNum(cur) || !isNum(prev) || prev === 0) return null
  return ((cur - prev) / Math.abs(prev)) * 100
}

/** "2026-06-25" (ya da ISO zaman) → "25.06.2026"; geçersiz/boş → null (çağıran "veri yok" der). */
export function fmtDate(v: unknown): string | null {
  if (typeof v !== 'string') return null
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(v)
  return m ? `${m[3]}.${m[2]}.${m[1]}` : null
}

const KISA_AY = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara']
/**
 * Grafik eksenindeki ay etiketi (Tur 37-E): "2023-10" → "Eki 23" (kısa Türkçe ay + iki haneli yıl). Başka biçim
 * (zaten biçimli etiket, çeyrek, serbest metin) olduğu gibi döner.
 */
export function fmtAyKisa(v: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(v)
  const ay = m ? Number(m[2]) : 0
  return m && ay >= 1 && ay <= 12 ? `${KISA_AY[ay - 1]} ${m[1]!.slice(2)}` : v
}

/** İki ISO tarih arasındaki gün (b − a); biri geçersizse null. */
export function daysBetween(a: unknown, b: unknown): number | null {
  const pa = typeof a === 'string' ? Date.parse(a.slice(0, 10)) : NaN
  const pb = typeof b === 'string' ? Date.parse(b.slice(0, 10)) : NaN
  if (!Number.isFinite(pa) || !Number.isFinite(pb)) return null
  return Math.round((pb - pa) / 86_400_000)
}

/** Yerel bugünün ISO tarihi ("2026-09-25"). */
export function todayIso(now: Date = new Date()): string {
  const p = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`
}

/**
 * Yan yana okunan değerler için GEREKEN ondalık basamak (0..4): farklı değerler yuvarlanınca eşit
 * görünmez ve her değerin yuvarlama hatası kendisinin %0,5'ini aşmaz. (4,60 ile 4,63 → 2 basamak.)
 */
export function neededDigits(values: readonly unknown[], max = 4): number {
  const ns = values.filter(isNum)
  const distinct = new Set(ns).size
  for (let d = 0; d < max; d++) {
    const f = 10 ** d
    const r = ns.map((v) => Math.round(v * f) / f)
    const okErr = ns.every((v, i) => Math.abs((r[i] as number) - v) <= Math.abs(v) * 0.005)
    if (okErr && new Set(r).size === distinct) return d
  }
  return max
}

/** Yuvarlamasız sayı (en çok `maxDigits` ondalık, sondaki sıfırsız): 2.5 → "2,5" · 1200 → "1.200" · 0.125 → "0,125". */
export function fmtSayi(v: unknown, maxDigits = 3): string | null {
  if (!isNum(v)) return null
  return new Intl.NumberFormat('tr-TR', { minimumFractionDigits: 0, maximumFractionDigits: maxDigits }).format(v)
}

/** Sabit ondalıkla: fmtDec(4.6, 2) → "4,60". */
export function fmtDec(v: unknown, digits: number): string | null {
  if (!isNum(v)) return null
  return new Intl.NumberFormat('tr-TR', { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(v)
}

/** Anlamlı basamak biçiminin en çok ondalığı. */
export const ANLAMLI_EN_COK = 6

/**
 * Anlamlı basamak ondalığı: |x| ≥ 1 → 2 · 0 < |x| < 1 → en az 3 anlamlı basamak, en çok 6 ondalık · 0 → 0.
 * (0,000321 → 6 · 0,2345 → 3 · 0,01 → 4.)
 */
export function anlamliBasamak(v: number): number {
  const a = Math.abs(v)
  if (a === 0 || !Number.isFinite(a)) return 0
  if (a >= 1) return 2
  return Math.min(ANLAMLI_EN_COK, Math.ceil(-Math.log10(a)) + 2)
}

/**
 * Küçük değeri sıfıra yuvarlamayan sayı: 0,000321 → "0,000321" · 0,2345 → "0,235" · 4,1 → "4,10" · 0 → "0".
 * `enAz`: yan yana okunan değerleri ayırmak için en az ondalık (neededDigits); en çok 6. 6 ondalıkta sıfır görünecek kadar
 * küçük değer "< 0,000001" yazılır (0 değil). Yuvarlama sayının ondalık yazımından (0,2345 ikili 0,23449… değil).
 * Sunucu tarafında aynı kuralın eşi vardır (değişirse ikisi birlikte).
 */
export function fmtAnlamli(v: unknown, enAz = 0): string | null {
  if (!isNum(v)) return null
  if (v === 0) return '0'
  if (Math.abs(v) < 0.5 * 10 ** -ANLAMLI_EN_COK) return v > 0 ? '< 0,000001' : '> -0,000001'
  const d = Math.min(ANLAMLI_EN_COK, Math.max(anlamliBasamak(v), enAz))
  const f = new Intl.NumberFormat('tr-TR', { minimumFractionDigits: d, maximumFractionDigits: d })
  return (f.format as (x: number | string) => string)(String(v))
}

/**
 * Tur 64-B: bir React düğümünün düz metni (kesilen metnin `title`'ı için) — dize/sayı/dizi ve öğe `children` zinciri.
 * Metni prop'tan çizen bileşen (children'sız) katkı vermez; boşsa '' döner, çağıran `title` yazmaz.
 */
export function dugumMetni(n: ReactNode): string {
  if (n === null || n === undefined || typeof n === 'boolean') return ''
  if (typeof n === 'string' || typeof n === 'number') return String(n)
  if (Array.isArray(n)) return n.map(dugumMetni).join('')
  if (isValidElement<{ children?: ReactNode }>(n)) return dugumMetni(n.props.children)
  return ''
}
