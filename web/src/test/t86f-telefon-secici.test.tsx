/**
 * Tur 86-he (karar: "liste yapamadın mı?"): telefonda ikinci satıra sarkan çip kümesi tek satır seçiciye iner; sığan
 * küme çip kalır; tablet/masaüstü değişmez. Karar seçenek uzunluğundan (`cipSatiriSarkar`), ölçümden değil.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { WizardSecim, cipSatiriSarkar } from '../ui/Wizard'

const telefonYap = (acik: boolean) => {
  window.matchMedia = ((q: string) => ({ matches: acik && q.includes('767'), media: q, onchange: null, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false })) as unknown as typeof window.matchMedia
}
afterEach(() => vi.restoreAllMocks())

const DONEMLER = ['Bu ay', 'Geçen ay', 'Bu çeyrek', 'Geçen çeyrek', 'Yılbaşından bugüne', 'Geçen yıl', 'Son 12 ay', 'Tüm dönem', 'Özel aralık']
const sec = DONEMLER.map((l, i) => ({ value: `d${i}`, label: l }))

describe('Tur 86-he telefon seçici', () => {
  it('sarkma kararı seçenek uzunluğundan: 9 dönem sarkar, Kapalı/Açık ve iki kısa çip sığar', () => {
    expect(cipSatiriSarkar(DONEMLER)).toBe(true)
    expect(cipSatiriSarkar(['Çubuk', 'Çizgi', 'Yığılmış %', 'Isı haritası'])).toBe(true)
    expect(cipSatiriSarkar(['Kapalı', 'Açık'])).toBe(false)
    expect(cipSatiriSarkar(['Ayırma', 'Firma'])).toBe(false)
  })

  it('360 genişlikte (telefon) çip kümesi yerine "Dönem: Tüm dönem" seçicisi; seçim değeri döner', () => {
    telefonYap(true)
    const onSec = vi.fn()
    render(<WizardSecim ad="Dönem" secenekler={sec} deger="d7" onSec={onSec} testId="donem" />)
    expect(screen.queryAllByRole('radio')).toHaveLength(0)
    const d = screen.getByTestId('donem')
    expect(d.textContent).toBe('Dönem: Tüm dönem')
    fireEvent.click(d)
    fireEvent.click(screen.getByRole('button', { name: 'Son 12 ay' }))
    expect(onSec).toHaveBeenCalledWith('d6')
  })

  it('telefonda sığan küme çip kalır; masaüstünde 9 dönem çip kalır', () => {
    telefonYap(true)
    const { unmount } = render(<WizardSecim ad="Kısa" secenekler={[{ value: 'a', label: 'Kapalı' }, { value: 'b', label: 'Açık' }]} deger="a" onSec={() => {}} />)
    expect(screen.getAllByRole('radio')).toHaveLength(2)
    unmount()
    telefonYap(false)
    const onSec = vi.fn()
    render(<WizardSecim ad="Dönem" secenekler={sec} deger="d7" onSec={onSec} />)
    expect(screen.getAllByRole('radio')).toHaveLength(9)
    fireEvent.click(screen.getByRole('radio', { name: 'Geçen yıl' }))
    expect(onSec).toHaveBeenCalledWith('d5')
  })

  it('sihirbaz dönem, karşılaştırma türü, ayırım ve grafik türü aynı seçimle çizilir; Karşılaştır tek satır', () => {
    const kod = readFileSync(resolve(__dirname, '../pages/raporlar/RaporSihirbazi.tsx'), 'utf8')
    for (const ad of ['ad="Dönem"', 'ad="Kıyas"', 'ad={ad}', 'ad="Grafik türü"']) expect(kod).toMatch(new RegExp(`<WizardSecim\\s+${ad.replace(/[?{}]/g, '\\$&')}`))
    expect(kod).not.toMatch(/role="radiogroup" aria-label="Dönem"/)
    const css = readFileSync(resolve(__dirname, '../ui/wizard.css'), 'utf8')
    const tel = css.slice(css.indexOf('Tur 86-he'))
    // Tur 88-C: başlık + Kapalı/Açık her genişlikte tek satır (masaüstünde de alt alta değil)
    expect(tel).toMatch(/\.dui-wiz__kars-bas \{\s*display: flex;/)
    expect(tel).not.toMatch(/\.dui-wiz__kars-bas \{\s*display: contents;/)
    expect(tel).toMatch(/\.dui-wiz__kars--kapali \.dui-wiz__kars-not \{\s*display: none;/)
  })

  it('rapor görünümü: tablo içi ad + süzgeç satırı ekranda yok (her genişlik), ad en çok 2 satır, cevap KPI üstünde (sıra kuralı yok)', () => {
    const css = readFileSync(resolve(__dirname, '../ui/rapor-cercevesi.css'), 'utf8')
    expect(css).toMatch(/@media screen \{\s*\.dui-rapor-ana-tablo \.dui-gtable__caption \{ display: none; \}/)
    expect(css).toMatch(/\.dui-pagerow__name \.dui-inlineedit \{\s*display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2;/)
    expect(css).not.toMatch(/\.dui-rapor-sutun > \.dui-cevap \{ order: 1; \}/)
  })
})
