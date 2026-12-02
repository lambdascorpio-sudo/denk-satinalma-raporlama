/**
 * Tur 86 kol B: telefonda kabulü tutmayan tekil ekranlar. Ürünler Kalemler düzeninde (tek şerit, görünüm Filtre'de, dönem ⋯ içinde),
 * Toplantı'da tazelik tek satır ve bilgi simgeleri toplanır, Ara sorgusuz boş kalmaz, 768 ve üstü değişmez.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ADMIN, COMPANIES, mockServer, renderApp } from './harness'

const sunucu = () =>
  mockServer((url) => {
    if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
    if (url.pathname === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    return undefined
  })

const genislik = (px: number) => {
  window.matchMedia = ((q: string) => {
    const ust = /max-width:\s*(\d+)/.exec(q)
    const alt = /min-width:\s*(\d+)/.exec(q)
    const matches = (!ust || px <= Number(ust[1])) && (!alt || px >= Number(alt[1]))
    return { matches, media: q, onchange: null, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false }
  }) as unknown as typeof window.matchMedia
}
afterEach(() => {
  genislik(1280)
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

const kaynak = (yol: string) => readFileSync(resolve(__dirname, yol), 'utf8')

describe('Ürünler telefon', () => {
  it('kontrol tek şeritte: sekme ve süzgeç satırı yok, dönem ve Excel ⋯ içinde', async () => {
    genislik(360)
    sunucu()
    renderApp('/urunler')
    const serit = await screen.findByTestId('telefon-serit')
    expect(serit).toBeVisible()
    expect(document.querySelector('.dui-pageframe__sekmeler')).toBeNull()
    expect(document.querySelector('.dui-pageframe__suzgec')).toBeNull()
    expect(screen.queryByRole('tab', { name: /Tümü/ })).toBeNull()
    const araclar = screen.getByTestId('telefon-araclar')
    await waitFor(() => expect(araclar.querySelector('.dui-daterange__tetik')).not.toBeNull())
  })

  it('seçili görünüm ve dönem listeyi değiştirdiği için etiket satırında görünür', async () => {
    genislik(360)
    sunucu()
    renderApp('/urunler?sekme=a_sinifi&bas=2026-01-01&bit=2026-02-01')
    const etiketler = await screen.findByTestId('telefon-etiketler')
    await waitFor(() => expect(within(etiketler).getByRole('button', { name: /A sınıfı.*süzgecini kaldır/ })).toBeInTheDocument())
    expect(within(etiketler).getByTestId('telefon-kapsam')).toBeInTheDocument()
  })
})

describe('Toplantı telefon', () => {
  it('tazelik tek satır; tam kapsam ve bilgi simgeleri Bilgi alt sayfasında', async () => {
    genislik(360)
    sunucu()
    renderApp('/toplanti')
    const tazelik = await screen.findByTestId('toplanti-tazelik')
    expect(tazelik.textContent).toMatch(/Veri sonu/)
    expect(tazelik.textContent).not.toMatch(/Firma:/)
    expect(await screen.findByRole('button', { name: 'Bilgi' })).toBeInTheDocument()
    expect(document.querySelector('.dui-meeting__body .dui-bilgi__btn')).toBeNull()
    expect(document.querySelector('.dui-meeting__bar .dui-brand')).toBeNull()
    expect(within(screen.getByTestId('sayfa-bilgi')).getByText(/Toplantı modu · salt okunur/)).toBeInTheDocument()
  })

  it('768: görünüm aynı (marka, sayaç, üç ayrı tazelik parçası)', async () => {
    genislik(768)
    sunucu()
    renderApp('/toplanti')
    await screen.findByTestId('toplanti-modu')
    expect(screen.queryByTestId('toplanti-tazelik')).toBeNull()
    expect(document.querySelector('.dui-meeting__bar .dui-brand')).not.toBeNull()
    expect(document.querySelector('.dui-meeting__count')).not.toBeNull()
    expect(screen.getByText(/Firma:/)).toBeInTheDocument()
  })
})

describe('Ara sorgusuz', () => {
  it('telefonda kısa boş durum; tablette eski ipucu', async () => {
    genislik(360)
    sunucu()
    const { unmount } = renderApp('/ara')
    expect(await screen.findByTestId('ara-baslangic')).toHaveTextContent(/En az \d+ harf/)
    unmount()
    genislik(768)
    renderApp('/ara')
    await screen.findByText(/En az \d+ harf yazın/)
    expect(screen.queryByTestId('ara-baslangic')).toBeNull()
  })
})

describe('Ölçü kuralları', () => {
  const css = kaynak('../ui/mobil.css')
  const blok = css.slice(css.indexOf('Tur 86 kol B'))

  it('kural yalnız telefon bloğunda: toplantı çubuğu tek satır, kurallar aralığı, ekran okuyucu metni taşmaz', () => {
    expect(blok).toMatch(/@media screen and \(max-width: 767px\)/)
    expect(blok).toMatch(/\.dui-meeting__bar \{ flex-wrap: nowrap/)
    expect(blok).toMatch(/\.dui-ayar-duzen \.dui-ayar-kurallar \{ gap: 8px; \}/)
    expect(blok).toMatch(/\.dui-sr \{ white-space: normal; word-break: break-all; \}/)
    expect(blok).toMatch(/\.dui-listpage:has\(\.dui-touchlist\):has\(\.dui-tel-etiketler__tablo:empty\):not\(:has\(\.dui-tel-etiket, \.dui-tel-kapsam\)\) \.dui-tf-sonuc \{ display: none; \}/)
  })

  it('Fiyat yıl notu telefonda satır açmaz, metin kaybolmaz', () => {
    expect(kaynak('../pages/FiyatPage.tsx')).toMatch(/telefon \? \(\s*<Bilgi label="Yıl karşılaştırması"[^>]*>\s*yıl karşılaştırması henüz yok · önceki yıl verisi yok/)
  })
})
