import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { ActionBar } from '../ui/ActionBar'
import { FlowMap } from '../ui/FlowMap'
import { SelectionBar } from '../ui/SelectionBar'
import { FiltreliTablo } from '../ui/TabloFiltre'
import type { Katalog } from '../ui/tabloKurali'

/**
 * Tur 85 son düzeltme paketi: seçim çubuğu telefonda taşmaz · Sütunlar ve aynı aileden pencereler baş + gövde + alt ·
 * Eylemler alt sayfası odağı açan düğmeye döner · akış haritası alt payı. jsdom yerleşim hesaplamaz: yerleşim sonucu CSS
 * kuralı ve DOM yapısıyla sınanır, gerçek ölçüm tarayıcıda. Veri tamamen uydurma.
 */
const oku = (d: string) => readFileSync(resolve(__dirname, '..', 'ui', d), 'utf8').replace(/\r\n/g, '\n')
const kural = (css: string, secici: string) => {
  const i = css.indexOf(`\n${secici} {`)
  expect(i, `kural yok: ${secici}`).toBeGreaterThan(-1)
  return css.slice(i, css.indexOf('}', i))
}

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

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('Tur 85d · seçim çubuğu telefonda', () => {
  it('çubuk ortalayan atada içerik genişliğine büyümez: kabı doldurur, kabı aşamaz', () => {
    const k = kural(oku('ui.css'), '.dui-selbar')
    expect(k).toMatch(/align-self:\s*stretch/)
    expect(k).toMatch(/min-width:\s*0/)
    expect(k).toMatch(/max-width:\s*100%/)
  })

  it('sıkışık kipte eylemler satır kırar; `nowrap` yok', () => {
    const k = kural(oku('ui.css'), '.dui-selbar--compact .dui-selbar__actions')
    expect(k).toMatch(/flex-wrap:\s*wrap/)
    expect(k).not.toMatch(/nowrap/)
    expect(k).toMatch(/min-width:\s*0/)
  })

  it('alt menünün üst çizgisi kadar yukarıda durur (1 px binme yok)', () => {
    expect(oku('mobil.css')).toMatch(/\.dui-selbar--compact \{\n\s*bottom: calc\(var\(--dui-thumbbar-h\) \+ 1px \+ env/)
  })

  it('telefonda hiçbir eylem kaybolmaz, kapalı eylem de çizilir', () => {
    ekran(360)
    render(
      <SelectionBar
        count={3}
        unit="kalem"
        onClear={() => undefined}
        actions={[
          { key: 'a', label: 'Karşılaştır', enabled: true, primary: true, testId: 'e-a' },
          { key: 'b', label: 'Listeye ekle', enabled: true, testId: 'e-b' },
          { key: 'c', label: 'Excel', icon: 'download', enabled: true, testId: 'e-c' },
          { key: 'd', label: 'Toplu analiz', enabled: false, reason: 'En az iki kayıt', testId: 'e-d' },
        ]}
      />,
    )
    expect(screen.getByTestId('secim-cubugu')).toHaveClass('dui-selbar--compact')
    for (const t of ['e-a', 'e-b', 'e-c', 'e-d']) expect(screen.getByTestId(t)).toBeInTheDocument()
  })
})

describe('Tur 85d · Sütunlar penceresi baş + gövde + alt', () => {
  const KATALOG: Katalog = {
    tablo: 't',
    gruplar: [{ anahtar: 'g', ad: 'Genel' }],
    sutunlar: ['a', 'b', 'c'].map((x, i) => ({ anahtar: x, ad: `Alan ${x}`, grup: 'g', tur: 'metin', varsayilanGorunur: i < 2, filtrelenir: true, siralanir: true, veriYok: false })),
  }
  const tablo = () =>
    render(
      <FiltreliTablo katalog={KATALOG} filtreler={[]} onFiltreler={() => undefined} sutunlar={['a', 'b']} onSutunlar={() => undefined} degerYukle={async () => null} ozet={null}>
        {() => <div />}
      </FiltreliTablo>,
    )

  it('Sütunlar: başlık ve alt satır gövdenin dışında, liste gövdede', () => {
    ekran(1366)
    tablo()
    fireEvent.click(screen.getByRole('button', { name: 'Sütunlar' }))
    const pen = screen.getByRole('dialog', { name: 'Sütunlar' })
    const kok = pen.querySelector('.dui-tf-pencere--bolmeli')!
    expect(kok.parentElement).toBe(pen)
    const cocuklar = [...kok.children].map((c) => c.className)
    expect(cocuklar).toEqual(['dui-tf-pencere__bas', 'dui-tf-pencere__govde', 'dui-tf-pencere__alt'])
    const govde = kok.querySelector('.dui-tf-pencere__govde')!
    expect(within(govde as HTMLElement).getByRole('searchbox', { name: 'Sütun ara' })).toBeInTheDocument()
    expect(within(govde as HTMLElement).getByRole('checkbox', { name: 'Alan c' })).toBeInTheDocument()
    expect(within(kok.querySelector('.dui-tf-pencere__alt') as HTMLElement).getByRole('button', { name: 'Bitti' })).toBeInTheDocument()
  })

  it('telefon Filtre sayfası da aynı yapıda; "Göster" alt satırda, liste gövdede', () => {
    ekran(360)
    const { container } = tablo()
    fireEvent.click(container.querySelector('.dui-tf-telefon-dugme')!)
    const pen = screen.getByRole('dialog', { name: 'Filtre' })
    const kok = pen.querySelector('.dui-tf-pencere--bolmeli')!
    expect([...kok.children].map((c) => c.className)).toEqual(['dui-tf-pencere__bas', 'dui-tf-pencere__govde', 'dui-tf-pencere__alt'])
    expect(within(kok.querySelector('.dui-tf-pencere__alt') as HTMLElement).getByRole('button', { name: /göster/i })).toBeInTheDocument()
  })

  it('aynı aile: alt satırlı her pencere bölmeli; yalnız gövde kayar', () => {
    const kaynak = oku('TabloFiltre.tsx')
    expect(kaynak.match(/dui-tf-pencere dui-tf-pencere--bolmeli/g)).toHaveLength(kaynak.match(/className="dui-tf-pencere__alt"/g)!.length)
    expect(oku('TabloGorunum.tsx')).toMatch(/<form className="dui-tf-pencere dui-tf-pencere--bolmeli"/)
    const css = oku('tablo-filtre.css')
    expect(kural(css, '.dui-tf-katman .dui-tf-pencere__govde')).toMatch(/overflow:\s*auto/)
    expect(css).toMatch(/\.dui-tf-katman:has\(> \.dui-tf-pencere--bolmeli\) \{[^}]*overflow:\s*hidden/)
  })
})

describe('Tur 85d · Eylemler alt sayfası odağı', () => {
  const ac = () => {
    ekran(360)
    render(<ActionBar eylemler={{ kaydet: { onClick: () => undefined } }} />)
    const dugme = screen.getByTestId('eylemler-dugmesi')
    fireEvent.click(dugme)
    const sayfa = screen.getByTestId('eylemler-menusu')
    expect(document.activeElement).toBe(sayfa)
    return { dugme, sayfa }
  }

  it('Kapat düğmesiyle kapanınca odak açan düğmede', () => {
    const { dugme, sayfa } = ac()
    fireEvent.click(within(sayfa).getByRole('button', { name: 'Kapat' }))
    expect(screen.queryByTestId('eylemler-menusu')).toBeNull()
    expect(document.activeElement).toBe(dugme)
  })

  it('Esc ile kapanınca odak açan düğmede', () => {
    const { dugme } = ac()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByTestId('eylemler-menusu')).toBeNull()
    expect(document.activeElement).toBe(dugme)
  })

  it('perdeye dokununca odak açan düğmede', () => {
    const { dugme } = ac()
    fireEvent.click(document.body.querySelector(':scope > .dui-sheet__scrim')!)
    expect(screen.queryByTestId('eylemler-menusu')).toBeNull()
    expect(document.activeElement).toBe(dugme)
  })
})

describe('Tur 85h · alta yapışan şeritler birbirini örtmez', () => {
  it('telefonda seçim çubuğu liste alt şeridinin üstünde, alt menünün altında', () => {
    const serit = /\.dui-listpage \.dui-listfoot \{[^}]*z-index:\s*(\d+)/.exec(oku('ui.css'))
    const cubuk = /@media \(max-width: 1023px\) \{(?:(?!\n\}).)*?\n {2}\.dui-selbar--compact \{\s*z-index:\s*(\d+)/s.exec(oku('mobil.css'))
    expect(serit, 'liste alt şeridi z-index yok').not.toBeNull()
    expect(cubuk, 'seçim çubuğu telefon z-index yok').not.toBeNull()
    expect(Number(cubuk![1])).toBeGreaterThan(Number(serit![1]))
    expect(Number(cubuk![1])).toBeLessThan(30)
  })

  it('sihirbazda sayfalama akışta, yatay çubuk Geri/Bitir çubuğunun üstünde', () => {
    expect(oku('rapor-cercevesi.css')).toMatch(/@media screen \{[^@]*body:has\(\.dui-wiz-bar\) \.dui-sayfalama \{\s*position: static;/)
    const ui = oku('ui.css')
    const sayfalama = ui.indexOf('body:has(.dui-sayfalama) {')
    const sihirbaz = ui.indexOf('body:has(.dui-wiz-bar) {')
    expect(sayfalama).toBeGreaterThan(-1)
    expect(sihirbaz, 'sihirbaz payı sayfalama payını ezmeli').toBeGreaterThan(sayfalama)
    expect(ui.slice(sihirbaz)).toMatch(/^body:has\(\.dui-wiz-bar\) \{\s*--dui-kayma-alt: calc\(var\(--dui-hit-min\) \+ 21px\);/)
  })

  it('alt menüye yapışan şeritlerde alt menünün üst çizgisi de sayılır', () => {
    const mobil = oku('mobil.css')
    for (const s of [/\.dui-phonepage__actions \{\s*bottom: calc\(var\(--dui-thumbbar-h\) \+ 1px \+ env/, /\.dui-footbar--sticky \{\s*bottom: calc\(var\(--dui-thumbbar-h\) \+ 1px \+ env/]) {
      expect(mobil).toMatch(s)
    }
    expect(oku('rapor-cercevesi.css')).toMatch(/body:has\(\.dui-thumbbar\) \.dui-sayfalama \{\s*bottom: calc\(var\(--dui-thumbbar-h\) \+ 1px \+ env/)
    expect(oku('ui.css')).toMatch(/body:has\(\.dui-thumbbar\) \.dui-listpage \.dui-listfoot \{\s*bottom: calc\(var\(--dui-thumbbar-h\) \+ 1px \+ env/)
  })
})

describe('Tur 85d · akış haritası alt payı', () => {
  it('SVG yüksekliği üst pay + çizim + 8 px alt pay', () => {
    const { container } = render(
      <FlowMap
        nodes={[
          { id: 'a', label: 'Firma', column: 0 },
          { id: 'b', label: 'Tedarikçi', column: 1 },
        ]}
        links={[{ source: 'a', target: 'b', value: 10 }]}
        columns={['Firma', 'Tedarikçi']}
        formatValue={(v) => String(v)}
        label="Akış"
        height={300}
      />,
    )
    expect(container.querySelector('svg.dui-flow__svg')!.getAttribute('height')).toBe(String(26 + 300 + 8))
  })
})
