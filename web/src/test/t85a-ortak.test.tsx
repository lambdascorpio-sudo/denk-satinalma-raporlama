import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { ActionBar } from '../ui/ActionBar'
import { MiniTable } from '../ui/Cells'
import { DataTable } from '../ui/DataTable'
import { GroupTable } from '../ui/GroupTable'

/**
 * Tur 85 birinci paket — ortak arayüz parçaları. jsdom yerleşim hesaplamaz: yerleşim sonucu CSS kuralı ve DOM yapısıyla,
 * kayma durumu `scrollWidth/clientWidth/scrollLeft` elle verilerek sınanır. Veri tamamen uydurma.
 */
const oku = (d: string) => readFileSync(resolve(__dirname, '..', 'ui', d), 'utf8')
const uiCss = oku('ui.css')
const kural = (css: string, secici: string) => {
  const i = css.indexOf(`\n${secici} {`)
  expect(i, `kural yok: ${secici}`).toBeGreaterThan(-1)
  return css.slice(i, css.indexOf('}', i))
}

function telefon() {
  vi.stubGlobal('matchMedia', (q: string) => {
    const m = /max-width:\s*(\d+)px/.exec(q)
    return {
      matches: m ? 360 <= Number(m[1]) : false,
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

/** Kaba kayma ölçüsü verir ve kaydırma olayını ateşler. */
function kaydir(el: Element, olcu: { scrollWidth: number; clientWidth: number; scrollLeft: number }) {
  for (const [ad, deger] of Object.entries(olcu)) Object.defineProperty(el, ad, { configurable: true, writable: true, value: deger })
  fireEvent.scroll(el)
}

describe('Tur 85a · liste alt çubuğu', () => {
  it('çubuk ortalayan atada içerik genişliğine büyümez: kabı doldurur, kabı aşamaz', () => {
    const k = kural(uiCss, '.dui-listfoot')
    expect(k).toMatch(/align-self:\s*stretch/)
    expect(k).toMatch(/max-width:\s*100%/)
    expect(k).toMatch(/min-width:\s*0/)
  })
})

describe('Tur 85a · Eylemler alt sayfası', () => {
  it('telefonda alt sayfa ve perde gövdeye çizilir (yapışık çubuğun yığın bağlamında kalmaz), baskıda yok', () => {
    telefon()
    const { container } = render(<ActionBar eylemler={{ excel: { onClick: () => undefined }, kaydet: { onClick: () => undefined } }} />)
    fireEvent.click(screen.getByTestId('eylemler-dugmesi'))
    const sayfa = screen.getByTestId('eylemler-menusu')
    expect(sayfa.parentElement).toBe(document.body)
    expect(container.contains(sayfa)).toBe(false)
    const perde = document.body.querySelector(':scope > .dui-sheet__scrim')
    expect(perde).not.toBeNull()
    expect(sayfa).toHaveClass('dui-noprint')
    expect(perde).toHaveClass('dui-noprint')
    expect(within(sayfa).getByRole('button', { name: /Kaydet/ })).toBeInTheDocument()
  })

  it('alt sayfa alt menünün üstündedir (kök yığında z-index karşılaştırması)', () => {
    const mobil = oku('mobil.css')
    const z = (s: string) => Number(/z-index:\s*(\d+)/.exec(kural(mobil, s))?.[1])
    expect(z('.dui-sheet')).toBeGreaterThan(z('.dui-thumbbar'))
    expect(z('.dui-sheet__scrim')).toBeGreaterThan(z('.dui-thumbbar'))
  })

  it('sayfa kapanınca gövdede kalıntı yok; Esc kapatır', () => {
    telefon()
    render(<ActionBar eylemler={{ kaydet: { onClick: () => undefined } }} />)
    fireEvent.click(screen.getByTestId('eylemler-dugmesi'))
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByTestId('eylemler-menusu')).toBeNull()
    expect(document.body.querySelector(':scope > .dui-sheet__scrim')).toBeNull()
  })
})

const golgeDurum = (kok: Element) => ({
  var: kok.hasAttribute('data-kayma-var'),
  sol: kok.hasAttribute('data-kayma-sol'),
  sag: kok.hasAttribute('data-kayma-sag'),
})

describe('Tur 85a · yatay kayma ipucu (tek ortak parça)', () => {
  const miniTablo = () => {
    const { container } = render(<MiniTable head={['A', 'B']} rows={[{ key: '1', cells: ['x', 'y'] }]} testId="mini" />)
    return { kok: container.querySelector('.dui-kayma')!, kayan: screen.getByTestId('mini') }
  }

  it('MiniTable: kayma yokken gölge yok; konuma göre sağ, iki yan, sol', () => {
    const { kok, kayan } = miniTablo()
    expect(kayan.parentElement).toBe(kok)
    expect(kok.querySelectorAll(':scope > .dui-kayma__golge')).toHaveLength(2)
    kaydir(kayan, { scrollWidth: 328, clientWidth: 328, scrollLeft: 0 })
    expect(golgeDurum(kok)).toEqual({ var: false, sol: false, sag: false })
    kaydir(kayan, { scrollWidth: 883, clientWidth: 328, scrollLeft: 0 })
    expect(golgeDurum(kok)).toEqual({ var: true, sol: false, sag: true })
    kaydir(kayan, { scrollWidth: 883, clientWidth: 328, scrollLeft: 200 })
    expect(golgeDurum(kok)).toEqual({ var: true, sol: true, sag: true })
    kaydir(kayan, { scrollWidth: 883, clientWidth: 328, scrollLeft: 555 })
    expect(golgeDurum(kok)).toEqual({ var: true, sol: true, sag: false })
  })

  it('GroupTable aynı parçayı kullanır; ikiz çubuk kayan kapla iki yönlü eşlenir', () => {
    const { container } = render(<GroupTable label="Uyd" head={['A', 'B']} blocks={[{ key: 'b', rows: [{ key: '1', cells: ['x', 'y'] }] }]} />)
    const kok = container.querySelector('.dui-kayma')!
    const kayan = kok.querySelector('.dui-gtable__wrap')!
    const cubuk = kok.querySelector<HTMLElement>(':scope > .dui-table__yatay')!
    expect(kok.firstElementChild).toBe(kayan)
    expect(cubuk).toHaveClass('dui-noprint')
    kaydir(kayan, { scrollWidth: 2271, clientWidth: 1289, scrollLeft: 300 })
    expect(golgeDurum(kok)).toEqual({ var: true, sol: true, sag: true })
    expect((cubuk.firstElementChild as HTMLElement).style.width).toBe('2271px')
    expect(cubuk.scrollLeft).toBe(300)
    cubuk.scrollLeft = 982
    fireEvent.scroll(cubuk)
    expect(kayan.scrollLeft).toBe(982)
  })

  it('DataTable aynı gölgeleri gövde kabına göre çizer (kendi ikiz çubuğu kalır)', () => {
    render(<DataTable rows={[{ id: 1 }]} columns={[{ key: 'a', header: 'A', cell: () => 'x' }]} rowKey={(r: { id: number }) => String(r.id)} label="Uyd tablo" />)
    const kok = screen.getByRole('grid', { name: 'Uyd tablo' })
    const govde = kok.querySelector('.dui-table__govde')!
    expect(kok.querySelectorAll(':scope > .dui-kayma__golge')).toHaveLength(2)
    kaydir(govde, { scrollWidth: 1588, clientWidth: 742, scrollLeft: 846 })
    expect(golgeDurum(kok)).toEqual({ var: true, sol: true, sag: false })
  })

  it('çubuk yalnız farede yapışır ve alt menüyü çiğnemez; gölge ekrana özgü, baskıda çıkmaz', () => {
    const fare = uiCss.slice(uiCss.indexOf('@media screen and (hover: hover) and (pointer: fine)'))
    expect(fare.slice(0, 600)).toMatch(/\.dui-kayma\[data-kayma-var\] > \.dui-table__yatay \{[^}]*position:\s*sticky/)
    expect(uiCss).toMatch(/body:has\(\.dui-thumbbar\) \.dui-kayma > \.dui-table__yatay \{[^}]*var\(--dui-thumbbar-h\)/)
    expect(kural(uiCss, '.dui-kayma__golge')).toMatch(/display:\s*none/)
    const { container } = render(<MiniTable head={['A']} rows={[{ key: '1', cells: ['x'] }]} />)
    container.querySelectorAll('.dui-kayma__golge').forEach((g) => expect(g).toHaveClass('dui-noprint'))
  })
})
