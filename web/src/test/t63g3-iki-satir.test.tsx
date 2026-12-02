import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { DecisionHeader } from '../ui'

/**
 * Tur 63-G3 (KAPI kararı): karar cümlesi her genişlikte en çok 2 satır. Taşarsa 2 satırda kesilir (üç nokta) ve tam
 * cümle yanındaki (i) balonunda okunur; metin uydurulmaz (parçalar aynen); ekran okuyucu tam cümleyi okur.
 * jsdom yerleşim yapmaz: satır yüksekliği 30 px, içerik yüksekliği (scrollHeight) teste göre verilir.
 */
let icerikPx = 0
const SATIR_PX = 30
const asilStil = window.getComputedStyle

beforeEach(() => {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: false,
    media: q,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }))
  vi.spyOn(window, 'getComputedStyle').mockImplementation((el: Element, ps?: string | null) => {
    const cs = asilStil(el, ps)
    if (el.classList?.contains('dui-sentence__metin')) Object.defineProperty(cs, 'lineHeight', { value: `${SATIR_PX}px` })
    return cs
  })
  Object.defineProperty(HTMLElement.prototype, 'scrollHeight', {
    configurable: true,
    get(this: HTMLElement) {
      return this.classList.contains('dui-sentence__metin') ? icerikPx : 0
    },
  })
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  delete (HTMLElement.prototype as { scrollHeight?: number }).scrollHeight
})

const PARCALAR = [
  'Tekrar eden ürünlerde TL fiyatları dönem içinde ',
  { text: '%12', mono: true, title: 'Fiyat değişimi', detail: 'dayanak' },
  ' arttı; en çok artış ambalajda.',
] as const
const TAM = 'Tekrar eden ürünlerde TL fiyatları dönem içinde %12 arttı; en çok artış ambalajda.'

describe('Tur 63-G3 karar cümlesi en çok 2 satır', () => {
  it('2 satırı aşan cümle: kesik sınıfı, (i) içinde tam cümle + kural, ekran okuyucu tam cümleyi okur', async () => {
    icerikPx = 5 * SATIR_PX
    render(<DecisionHeader title="Fiyat" parts={[...PARCALAR]} rule="Kural metni." />)
    const cumle = screen.getByTestId('karar-cumlesi')
    const metin = cumle.querySelector('.dui-sentence__metin') as HTMLElement
    await waitFor(() => expect(metin).toHaveClass('dui-sentence__metin--kesik'))
    expect(metin.dataset.satirSiniri).toBe('2')
    // tam metin DOM'da, gizlenmemiş (aria-hidden yok) → ekran okuyucu baştan sona okur
    expect(cumle).toHaveTextContent(TAM)
    expect(cumle.closest('[aria-hidden=true]')).toBeNull()
    expect(metin.closest('[aria-hidden=true]')).toBeNull()
    // (i): erişilebilir adı var, balonda cümle AYNEN (uydurma yok) ve cümle kuralı
    const dugme = screen.getByRole('button', { name: 'Cümlenin tamamı' })
    expect(dugme).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(dugme)
    expect(dugme).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByTestId('karar-cumlesi-tam-metin').textContent).toBe(TAM)
    const balon = screen.getByTestId('karar-cumlesi-tam')
    expect(balon).toHaveAttribute('role', 'dialog')
    expect(balon).toHaveTextContent('Cümle kuralı')
    expect(balon).toHaveTextContent('Kural metni.')
  })

  it('2 satıra sığan cümle: kesilmez, (i) çıkmaz', async () => {
    icerikPx = 2 * SATIR_PX
    render(<DecisionHeader title="Fiyat" parts={[...PARCALAR]} />)
    // ölçüm mikro görevde — bekletilir
    await act(async () => {
      await Promise.resolve()
    })
    const metin = screen.getByTestId('karar-cumlesi').querySelector('.dui-sentence__metin') as HTMLElement
    expect(metin).not.toHaveClass('dui-sentence__metin--kesik')
    expect(screen.queryByRole('button', { name: 'Cümlenin tamamı' })).toBeNull()
  })

  it('ölçüm tam genişlikte: (i)nin daralttığı kesik düzende 3, tam genişlikte 2 satır olan cümle kesik kalmaz', async () => {
    icerikPx = 5 * SATIR_PX
    const { rerender } = render(<DecisionHeader title="Fiyat" parts={[...PARCALAR]} />)
    const metin = screen.getByTestId('karar-cumlesi').querySelector('.dui-sentence__metin') as HTMLElement
    await waitFor(() => expect(metin).toHaveClass('dui-sentence__metin--kesik'))
    // kısa cümle: kesik (dar) düzende 3 satır, tam genişlikte 2 satır
    Object.defineProperty(HTMLElement.prototype, 'scrollHeight', {
      configurable: true,
      get(this: HTMLElement) {
        if (!this.classList.contains('dui-sentence__metin')) return 0
        return (this.classList.contains('dui-sentence__metin--kesik') ? 3 : 2) * SATIR_PX
      },
    })
    rerender(<DecisionHeader title="Fiyat" parts={['Kısa cümle.']} />)
    await waitFor(() => expect(metin).not.toHaveClass('dui-sentence__metin--kesik'))
    expect(screen.queryByRole('button', { name: 'Cümlenin tamamı' })).toBeNull()
  })

  it('CSS: kesik cümle 2 satırda üç noktayla kesilir; odakta/açık değer kutusunda açılır', () => {
    const css = readFileSync(resolve(__dirname, '../ui/ui.css'), 'utf8')
    const kural = css.match(/\.dui-sentence__metin--kesik \{([^}]*)\}/)?.[1] ?? ''
    expect(kural).toMatch(/-webkit-line-clamp:\s*2;/)
    // Tur 64-B: clip — hidden kutu programla kaydırılıp cümleyi 2./3. satırından gösteriyordu
    expect(kural).toMatch(/overflow:\s*clip;/)
    expect(css).toMatch(/\.dui-sentence__metin--kesik:has\(:focus-visible\),\s*\.dui-sentence__metin--kesik:has\(\.dui-pop__panel\)/)
  })
})
