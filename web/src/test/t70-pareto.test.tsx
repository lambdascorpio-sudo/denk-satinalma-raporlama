import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ParetoCurve } from '../ui'

/** Tur 70: eğrinin x paydası TÜM öğeler; kesik listede eğri %100'e yayılmaz, bantlarla aynı ölçekte biter. */
function sonNoktaX(el: HTMLElement): number {
  const pts = el.querySelector('polyline')!.getAttribute('points')!.trim().split(' ')
  return Number(pts[pts.length - 1]!.split(',')[0])
}

describe('ParetoCurve toplam', () => {
  it('kesik liste: 100 öğeden ilk 25 → eğri x ekseninin %25inde biter', () => {
    const values = Array.from({ length: 25 }, (_, i) => (i + 1) * 3)
    const { container: tam } = render(<ParetoCurve values={values} label="t" />)
    const { container: kesik } = render(<ParetoCurve values={values} toplam={100} label="t" />)
    const xTam = sonNoktaX(tam)
    const xKesik = sonNoktaX(kesik)
    // varsayılan W=720, PAD.l=44, PAD.r=12 → çizim 664 px
    expect(xTam).toBeCloseTo(44 + 664, 0)
    expect(xKesik).toBeCloseTo(44 + 664 * 0.25, 0)
  })

  it('toplam liste uzunluğundan küçükse liste uzunluğu kullanılır', () => {
    const values = [50, 100]
    const { container } = render(<ParetoCurve values={values} toplam={1} label="t" />)
    expect(sonNoktaX(container)).toBeCloseTo(44 + 664, 0)
  })
})
