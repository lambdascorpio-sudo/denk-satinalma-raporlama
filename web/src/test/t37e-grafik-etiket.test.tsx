/**
 * Tur 37-E — grafik eksen etiketleri üst üste binmez (kullanıcı ekran görüntüsü 2026-10-03: Fiyat hikâyesi x ekseninde
 * "2023-102023-11…"). Etiketler ÖLÇÜLEN genişliğe göre seyrelir (çakışan çizilmez; ilk ve son hep görünür), ay
 * etiketi kısa Türkçe ("Eki 23"), kesikli seride boşluk korunur, etiket kutu dışına taşmaz. Fixture UYDURMA.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { render } from '@testing-library/react'
import { BarTrend, eksenEtiketleri } from '../ui/Charts'
import { LineChart } from '../ui/Plots'
import { fmtAyKisa } from '../ui/format'

function olcum(px: number) {
  class RO {
    cb: ResizeObserverCallback
    constructor(cb: ResizeObserverCallback) {
      this.cb = cb
    }
    observe() {
      this.cb([{ contentRect: { width: px } } as ResizeObserverEntry], this as unknown as ResizeObserver)
    }
    disconnect() {}
  }
  vi.stubGlobal('ResizeObserver', RO)
}
afterEach(() => vi.unstubAllGlobals())

/** 2022-11 … 2024-10 (24 ay), ham sunucu biçimi YYYY-AA */
const AYLAR24 = Array.from({ length: 24 }, (_, i) => {
  const t = 2022 * 12 + 10 + i
  return `${Math.floor(t / 12)}-${String((t % 12) + 1).padStart(2, '0')}`
})

/** Görünen etiket kutuları (tahmini genişlik = karakter × 8 px, `text-anchor`a göre). */
function kutular(svg: SVGSVGElement): { metin: string; sol: number; sag: number }[] {
  return [...svg.querySelectorAll<SVGTextElement>('.dui-line__xlabel')]
    .filter((t) => (t.textContent ?? '') !== '')
    .map((t) => {
      const x = Number(t.getAttribute('x'))
      const w = (t.textContent ?? '').length * 8
      const a = t.getAttribute('text-anchor') ?? 'middle'
      const sol = a === 'start' ? x : a === 'end' ? x - w : x - w / 2
      return { metin: t.textContent ?? '', sol, sag: sol + w }
    })
}

describe('Tur 37-E: kısa Türkçe ay', () => {
  it('YYYY-AA → "Eki 23"; başka biçim olduğu gibi kalır', () => {
    expect(fmtAyKisa('2023-10')).toBe('Eki 23')
    expect(fmtAyKisa('2024-01')).toBe('Oca 24')
    expect(fmtAyKisa('2024-08')).toBe('Ağu 24')
    expect(fmtAyKisa('2024-13')).toBe('2024-13')
    expect(fmtAyKisa('Q1')).toBe('Q1')
  })
})

describe('Tur 37-E: eksen etiketi seçimi (saf hesap)', () => {
  for (const genislik of [380, 420, 560, 600, 900])
    it(`24 ay, ${genislik} px: seçilen kutular kesişmez, ilk ve son görünür, hepsi kutu içinde`, () => {
      const metinler = AYLAR24.map(fmtAyKisa)
      const sol = 60
      const sag = genislik - 24
      const xs = metinler.map((_, i) => sol + (i / (metinler.length - 1)) * (sag - sol))
      const e = eksenEtiketleri(metinler, xs, genislik)
      const g = e.filter((k) => k.gorunur)
      expect(e[0]!.gorunur).toBe(true)
      expect(e.at(-1)!.gorunur).toBe(true)
      for (const k of g) {
        expect(k.sol).toBeGreaterThanOrEqual(0)
        expect(k.sag).toBeLessThanOrEqual(genislik)
      }
      for (let i = 1; i < g.length; i++) expect(g[i]!.sol).toBeGreaterThanOrEqual(g[i - 1]!.sag)
      expect(g.length).toBeGreaterThanOrEqual(3)
    })
  it('kullanıcı senaryosu: 15 ham "YYYY-AA" etiketi 532 px çizimde de kesişmez', () => {
    const m = AYLAR24.slice(0, 15)
    const xs = m.map((_, i) => 44 + (i / 14) * 532)
    const g = eksenEtiketleri(m, xs, 600).filter((k) => k.gorunur)
    for (let i = 1; i < g.length; i++) expect(g[i]!.sol).toBeGreaterThanOrEqual(g[i - 1]!.sag)
  })
})

describe('Tur 37-E: LineChart ölçülen genişlikte çizer', () => {
  for (const px of [380, 520, 900])
    it(`24 aylık seri, kap ${px} px: viewBox kap genişliği (yazı şişmez/küçülmez); etiketler kesişmez; ilk/son ay yazılı`, () => {
      olcum(px)
      const degerler = AYLAR24.map((_, i) => (i >= 9 && i <= 11 ? null : 16000 + i * 400))
      const { container } = render(
        <LineChart labels={AYLAR24} series={[{ key: 's', label: 'S', tone: 0, values: degerler }]} formatValue={(v) => v.toFixed(2)} label="Fiyat" height={150} endLabels={false} />,
      )
      const svg = container.querySelector('svg') as SVGSVGElement
      expect(svg.getAttribute('viewBox')).toBe(`0 0 ${px} 150`)
      const k = kutular(svg)
      expect(k[0]!.metin).toBe('Kas 22')
      expect(k.at(-1)!.metin).toBe('Eki 24')
      for (const b of k) {
        expect(b.sol).toBeGreaterThanOrEqual(0)
        expect(b.sag).toBeLessThanOrEqual(px)
      }
      for (let i = 1; i < k.length; i++) expect(k[i]!.sol).toBeGreaterThanOrEqual(k[i - 1]!.sag)
      // kesikli seri: boşluk korunur (iki ayrı çizgi parçası)
      expect(svg.querySelectorAll('.dui-line__path')).toHaveLength(2)
    })
  it('uç etiketi (seri adı + değer) kutudan taşmaz', () => {
    olcum(420)
    const { container } = render(
      <LineChart labels={AYLAR24.slice(0, 6)} series={[{ key: 's', label: 'Çok uzun bir seri adı', tone: 0, values: [1, 2, 3, 4, 5, 123456.78] }]} formatValue={(v) => v.toFixed(2)} label="L" />,
    )
    const t = container.querySelector('.dui-line__end') as SVGTextElement
    const x = Number(t.getAttribute('x'))
    const w = (t.textContent ?? '').length * 7
    const a = t.getAttribute('text-anchor') ?? 'start'
    expect(a === 'end' ? x : x + w).toBeLessThanOrEqual(420)
  })
})

describe('Tur 37-E: BarTrend eksen etiketleri', () => {
  for (const px of [380, 560])
    it(`24 sütun, ${px} px: ilk ve son etiket görünür, kısa Türkçe ay`, () => {
      olcum(px)
      const bars = AYLAR24.map((a, i) => ({ key: a, label: a, value: 100 + i, title: a }))
      const { container } = render(<BarTrend label="t" bars={bars} formatValue={String} />)
      const l = [...container.querySelectorAll('.dui-bars__lbl')].map((e) => e.textContent ?? '')
      expect(l[0]).toBe('Kas 22')
      expect(l.at(-1)).toBe('Eki 24')
      const g = l.map((m, i) => (m ? i : -1)).filter((i) => i >= 0)
      const adim = px / 24
      for (let k = 1; k < g.length; k++) expect((g[k]! - g[k - 1]!) * adim).toBeGreaterThanOrEqual(6 * 8 + 8)
    })
})
