import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { isValidElement, type ReactNode } from 'react'
import { MeContext } from '../auth/MeContext'
import type { Me } from '../auth/session'
import { ARAMA_AYRACI, aramaTerimleri, satirEslesir } from '../ui/TabloArama'
import { katalogKolonu, ondalikTutarSutunu, tutarMetni } from '../pages/satinalma/tabloFiltreBag'
import type { KatalogSutun } from '../ui/tabloKurali'
import { haricOku } from '../pages/raporlar/haric'
import { HaricNotu } from '../pages/raporlar/RaporCikarma'

/** Tur 65-A — (2) tutar 2 hane · (3) "1250,5" tek terim (sunucuyla aynı desen) · (5) çıkarma notu en çok 2 satır. */

describe('(3) rakam,rakam tek ondalık terim', () => {
  it('ondalık virgül ayırmaz; metin virgülü ayırır', () => {
    expect(aramaTerimleri('1250,5')).toEqual(['12505'])
    expect(aramaTerimleri('1.250,50')).toEqual(['125050'])
    expect(aramaTerimleri('elma, armut')).toEqual(['elma', 'armut'])
    expect(aramaTerimleri('elma,armut')).toEqual(['elma', 'armut'])
    expect(aramaTerimleri('1250,5, vida')).toEqual(['12505', 'vida'])
    expect(aramaTerimleri('1250, 5')).toEqual(['1250', '5'])
    expect(aramaTerimleri('12,ab;cd')).toEqual(['12', 'ab', 'cd'])
  })
  it('"1250,5" tam sayı 1250 değerini bulmaz (eskiden "1250" VE "5" idi); 1250,5 değerini bulur', () => {
    expect(satirEslesir(aramaTerimleri('1250,5'), [1250])).toBe(false)
    expect(satirEslesir(aramaTerimleri('1250,5'), [1250.5])).toBe(true)
  })
  it('sunucu ayırıcısıyla AYNI desen (app/services/arama.py _AYRAC)', () => {
    const py = readFileSync(resolve(__dirname, '../../../app/services/arama.py'), 'utf-8')
    const m = /_AYRAC = re\.compile\(r"([^"]+)"\)/.exec(py)
    expect(m?.[1]).toBe(ARAMA_AYRACI.source)
  })
})

const sut = (anahtar: string, grup: string, tur: KatalogSutun['tur']): KatalogSutun => ({
  anahtar, ad: anahtar, grup, tur, varsayilanGorunur: true, filtrelenir: true, siralanir: true, veriYok: false,
})
const hucre = (s: KatalogSutun, v: unknown): string => {
  const n = katalogKolonu<{ ham: Record<string, unknown> }>(s).cell({ ham: { [s.anahtar]: v } }) as ReactNode
  if (typeof n === 'string') return n
  return isValidElement<{ children?: ReactNode }>(n) ? String(n.props.children) : String(n)
}

describe('(2) katalog hücresinde ondalıklı tutar 2 hane', () => {
  it('tutar sütunu: 277,5 → "277,50"; tam sayı da 2 hane; büyük sayı binlik ayraçlı', () => {
    const s = sut('actual_amount', 'tutar', 'sayi')
    expect(hucre(s, 277.5)).toBe('277,50')
    expect(hucre(s, 1250)).toBe('1.250,00')
    expect(hucre(s, 1234567.891)).toBe('1.234.567,89')
    expect(hucre(sut('saving', 'hesaplanan', 'sayi'), 12.3)).toBe('12,30')
    expect(hucre(sut('invoice_amount', 'fatura', 'sayi'), 9.5)).toBe('9,50')
  })
  it('birim fiyat 2–4 hane (kesilmez); kur, yüzde, sayaç ve TL toplamı (para) değişmez', () => {
    expect(hucre(sut('unit_price', 'tutar', 'sayi'), 277.5)).toBe('277,50')
    expect(hucre(sut('unit_price', 'tutar', 'sayi'), 0.0125)).toBe('0,0125')
    expect(hucre(sut('exchange_rate', 'tutar', 'sayi'), 32.1234)).toBe('32,1234')
    expect(hucre(sut('share_pct', 'tutar', 'sayi'), 12.5)).toBe('12,5')
    expect(hucre(sut('missing_rate_items', 'tutar', 'sayi'), 3)).toBe('3')
    expect(hucre(sut('total_spend', 'tutar', 'para'), 1250.4)).toBe('1.250')
    expect(hucre(sut('quantity', 'malzeme', 'sayi'), 2.5)).toBe('2,5')
  })
  it('sınıflama ve metin yardımcıları', () => {
    expect(ondalikTutarSutunu(sut('amount_excl_tax', 'tutar', 'sayi'))).toBe(true)
    expect(ondalikTutarSutunu(sut('total_spend', 'tutar', 'para'))).toBe(false)
    expect(ondalikTutarSutunu(sut('currency_count', 'tutar', 'sayi'))).toBe(false)
    expect(tutarMetni(277.5, 'actual_amount')).toBe('277,50')
  })
})

// ── (5) çıkarma notu en çok 2 satır (jsdom yerleşim yapmaz: satır 30 px, içerik yüksekliği teste göre) ──
let icerikPx = 0
const asilStil = window.getComputedStyle
beforeEach(() => {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: q.includes('max-width'), media: q, onchange: null, addEventListener: () => {}, removeEventListener: () => {},
    addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
  }))
  vi.spyOn(window, 'getComputedStyle').mockImplementation((el: Element, ps?: string | null) => {
    const cs = asilStil(el, ps)
    if (el.classList?.contains('dui-sentence__metin')) Object.defineProperty(cs, 'lineHeight', { value: '30px' })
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

const ME: Me = { id: 1, username: 'admin', role: 'admin', must_change_password: false }
const BLOK = {
  adet: 1, rozet: '1 satır çıkarıldı', rapor_adet: 1, kural_adet: 0, not_gizli: false, kayit: { kalem: 9, siparis: 3 },
  dayanak: { metin: '9 / 13 kalem · 3 / 4 sipariş', kalem: { once: 13, sonra: 9 }, siparis: { once: 4, sonra: 3 } },
  once: null, sonra: null, satirlar: [],
}
const ciz = () =>
  render(
    <MemoryRouter>
      <MeContext.Provider value={ME}>
        <HaricNotu blok={haricOku(BLOK)!} yetki={null} acik={false} setAcik={() => {}} onGeriAl={() => {}} onNot={() => {}} islem={false} sonuc={null} saat={null} />
      </MeContext.Provider>
    </MemoryRouter>,
  )

describe('(5) satır çıkarma notu en çok 2 satır, tam metin (i)', () => {
  it('4 satıra taşan not kesilir (2 satır) ve (i) tam metni verir; metin DOM içinde kalır', async () => {
    icerikPx = 120
    ciz()
    const p = screen.getByTestId('haric-notu')
    await waitFor(() => expect(p.className).toContain('dui-sentence--kesik'))
    expect(p.querySelector('[data-satir-siniri="2"]')?.className).toContain('dui-sentence__metin--kesik')
    expect(screen.getByTestId('haric-dayanak').textContent).toBe('9 / 13 kalem · 3 / 4 sipariş')
    fireEvent.click(screen.getByRole('button', { name: 'Notun tamamı' }))
    expect((await screen.findByTestId('haric-notu-tam-metin')).textContent).toBe('9 / 13 kalem · 3 / 4 sipariş · 1 satır çıkarıldı · toplamlar yeniden hesaplandı')
  })
  it('2 satıra sığan not kesilmez, (i) yok', async () => {
    icerikPx = 55
    ciz()
    const p = screen.getByTestId('haric-notu')
    await waitFor(() => expect(p.querySelector('[data-satir-siniri="2"]')).toBeTruthy())
    expect(p.className).not.toContain('dui-sentence--kesik')
    expect(screen.queryByRole('button', { name: 'Notun tamamı' })).toBeNull()
  })
  it('CSS kuralı: kesik metin 2 satır (line-clamp) — ortak ui.css sınıfı', () => {
    const css = readFileSync(resolve(__dirname, '../ui/ui.css'), 'utf-8')
    expect(css).toMatch(/\.dui-sentence__metin--kesik \{[^}]*-webkit-line-clamp: 2;/)
  })
})
