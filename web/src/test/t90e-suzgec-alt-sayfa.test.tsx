import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { FacetSheet } from '../ui'

/**
 * Tur 90-E (karar, gerçek telefon: "süzgeç seçiliyor ama uygulanamıyor, uygula tuşunu göremedim"). Kök neden: alt sayfa
 * yapışık üst çubuğun yığın bağlamında (z-index 20) çiziliyordu; alt menü (30) altbilgideki Uygula düğmesinin üstüne
 * biniyordu. jsdom yerleşim hesaplamaz: sonuç DOM yerinden (gövdeye çizilir) ve CSS kuralından sınanır. Veri uydurma.
 */
const oku = (d: string) => readFileSync(resolve(__dirname, '..', 'ui', d), 'utf8')
const kural = (css: string, secici: string) => {
  const i = css.indexOf(`\n${secici} {`)
  expect(i, `kural yok: ${secici}`).toBeGreaterThan(-1)
  return css.slice(i, css.indexOf('}', i))
}
const z = (css: string, s: string) => Number(/z-index:\s*(\d+)/.exec(kural(css, s))?.[1])

function ekran(genislik: number) {
  vi.stubGlobal('matchMedia', (q: string) => {
    const m = /max-width:\s*(\d+)px/.exec(q)
    return {
      matches: m ? genislik <= Number(m[1]) : false,
      media: q,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    }
  })
}
afterEach(() => vi.unstubAllGlobals())

function Ornek({ onClose = () => undefined, onUygula = () => undefined }: { onClose?: () => void; onUygula?: () => void }) {
  return (
    <div className="dui-shell__head" data-testid="yapisik-kap">
      <FacetSheet
        open
        title="Alan"
        onClose={onClose}
        wide
        footer={
          <>
            <button type="button">Vazgeç</button>
            <button type="button" onClick={onUygula}>
              Uygula
            </button>
          </>
        }
      >
        <ul>
          {Array.from({ length: 60 }, (_, i) => (
            <li key={i}>değer {i}</li>
          ))}
        </ul>
      </FacetSheet>
    </div>
  )
}

describe('Tur 90-E · telefonda süzgeç alt sayfası', () => {
  it('alt sayfa ve perde gövdeye çizilir: yapışık kabın yığın bağlamında kalmaz', () => {
    ekran(390)
    render(<Ornek />)
    const sayfa = screen.getByRole('dialog', { name: 'Alan' })
    expect(sayfa).toHaveClass('dui-facet--sheet')
    expect(sayfa.parentElement).toBe(document.body)
    expect(screen.getByTestId('yapisik-kap').contains(sayfa)).toBe(false)
    expect(document.body.querySelector(':scope > .dui-facet__scrim')).not.toBeNull()
  })

  it('altbilgi kaydırılan gövdenin dışında; Uygula basılınca çalışır, sayfa içi dokunuş paneli kapatmaz', () => {
    ekran(390)
    const onClose = vi.fn()
    const onUygula = vi.fn()
    render(<Ornek onClose={onClose} onUygula={onUygula} />)
    const sayfa = screen.getByRole('dialog', { name: 'Alan' })
    const govde = sayfa.querySelector('.dui-facet__body') as HTMLElement
    const alt = sayfa.querySelector('.dui-facet__foot') as HTMLElement
    expect(alt.parentElement).toBe(sayfa)
    expect(govde.contains(alt)).toBe(false)
    const uygula = within(alt).getByRole('button', { name: 'Uygula' })
    fireEvent.mouseDown(uygula)
    fireEvent.click(uygula)
    expect(onUygula).toHaveBeenCalledTimes(1)
    expect(onClose).not.toHaveBeenCalled()
  })

  it('masaüstünde kutu çapasında kalır (gövdeye taşınmaz)', () => {
    ekran(1366)
    render(<Ornek />)
    const kutu = screen.getByRole('dialog', { name: 'Alan' })
    expect(kutu).not.toHaveClass('dui-facet--sheet')
    expect(screen.getByTestId('yapisik-kap').contains(kutu)).toBe(true)
    expect(document.body.querySelector('.dui-facet__scrim')).toBeNull()
  })

  it('kök yığında alt sayfa ve perde alt menünün üstünde; yükseklik görünen alana göre (dvh)', () => {
    const facets = oku('facets.css')
    const mobil = oku('mobil.css')
    expect(z(facets, '.dui-facet--sheet')).toBeGreaterThan(z(mobil, '.dui-thumbbar'))
    expect(z(facets, '.dui-facet__scrim')).toBeGreaterThan(z(mobil, '.dui-thumbbar'))
    const s = kural(facets, '.dui-facet--sheet')
    expect(s).toMatch(/max-height:\s*86dvh/)
    expect(s).toMatch(/env\(safe-area-inset-bottom/)
  })
})
