/**
 * Tur 53 sıkılaştırma — Ayarlar satırları uzatmaz:
 * (1) Kategori ağacı üst düzey kategorileri sayfalar (sayfa başı 25; 26. kategori 2. sayfada), sayaç toplamı söyler,
 *     ad hücresi tek satır (ad üç nokta + title);
 * (2) Denetim kaydı Ayrıntı hücresi en çok 2 satır (clamp sınıfı), tam metin title'da, düz metin.
 * Fikstürler uydurma (Kurgu…).
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, within } from '@testing-library/react'
import { AGAC_BOYUT, agacSayfasi } from '../pages/ayarlar/Kategoriler'
import { ADMIN, mockServer, renderApp } from './harness'

const kategori = (i: number) => ({
  id: 100 + i, name: `Kurgu kategori ${i}`, parent_id: null, kind: 'dis', name_source: 'elle',
  products: 1, total_products: 1, total_spend: 10, total_spend_pct: 1,
  children: i === 26 ? [{ id: 900, name: 'Kurgu alt', parent_id: 126, kind: 'dis', name_source: 'elle', products: 1, total_products: 1, total_spend: 5, total_spend_pct: 0.5, children: [] }] : [],
})
const AGAC = {
  tree: Array.from({ length: 30 }, (_, i) => kategori(i + 1)),
  uncategorized: { products: 0, spend: 0, spend_pct: 0 },
  total_spend: 300, products: 31,
}
const UZUN = 'x'.repeat(5261)

function sunucu() {
  return mockServer((url) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: ADMIN }
    if (p === '/api/categories/') return { status: 200, body: AGAC }
    if (p === '/api/categories/kategorisiz') return { status: 200, body: { toplam: 0, sayfa: 1, boyut: 10, kayitlar: [] } }
    if (p === '/api/settings/denetim')
      return { status: 200, body: { toplam: 1, sayfa: 1, boyut: 50, kayitlar: [{ id: 1, ts: '2026-10-16 10:00:00', username: 'admin', ip: '127.0.0.1', action: 'giris', target: null, detail: { a: '<img src=x>', uzun: UZUN }, ok: true }] } }
    return undefined
  })
}

describe('T53 · Kategori ağacı sayfalı, satır tek satır', () => {
  it('sayaç ve sayfa kenetleme', () => {
    expect(AGAC_BOYUT).toBe(25)
    expect(agacSayfasi(94, 1).sayac).toBe('94 üst kategori · 1–25')
    expect(agacSayfasi(94, 4)).toMatchObject({ sayfa: 4, son: 4, bas: 76, bit: 94 })
    expect(agacSayfasi(30, 9)).toMatchObject({ sayfa: 2, son: 2 }) // silmeden sonra son sayfa küçülürse kenetlenir
    expect(agacSayfasi(0, 1)).toMatchObject({ sayfa: 1, son: 1, bas: 0, bit: 0 })
  })

  it('26. kategori 2. sayfada; açık alt kategori üstünün sayfasında; ad hücresi tek satır sınıfı + title', async () => {
    sunucu()
    renderApp('/ayarlar/tanim/kategori')
    const tablo = await screen.findByRole('table', { name: 'Kategori ağacı' })
    expect(within(tablo).getByText('Kurgu kategori 25')).toBeInTheDocument()
    expect(within(tablo).queryByText('Kurgu kategori 26')).toBeNull()
    const nav = screen.getByRole('navigation', { name: 'Kategori ağacı sayfaları' })
    expect(within(nav).getByTestId('kategori-agac-aralik')).toHaveTextContent('30 üst kategori · 1–25')
    expect(within(nav).getByRole('button', { name: 'Önceki' })).toBeDisabled()
    const ad = within(tablo).getByText('Kurgu kategori 1').closest('.dui-ayar-kategori-agaci__metin')
    expect(ad).toHaveAttribute('title', 'Kurgu kategori 1')
    // Tur 60-F: ortak MiniTable — tek satır sınıfı ad hücresinin kabında, hücre tablonun İLK sütunu (app.css td:first-child)
    expect(ad?.closest('.dui-ayar-kategori-agaci__ad')?.closest('td')?.cellIndex).toBe(0)
    expect(ad?.closest('.dui-ayar-kategori-agaci')).not.toBeNull()

    fireEvent.click(within(nav).getByRole('button', { name: 'Sonraki' }))
    const t2 = screen.getByRole('table', { name: 'Kategori ağacı' })
    expect(within(t2).getByText('Kurgu kategori 26')).toBeInTheDocument()
    expect(within(t2).queryByText('Kurgu kategori 25')).toBeNull()
    expect(within(nav).getByTestId('kategori-agac-aralik')).toHaveTextContent('30 üst kategori · 26–30')
    expect(within(nav).getByRole('button', { name: 'Sonraki' })).toBeDisabled()
    fireEvent.click(within(t2).getByRole('button', { name: 'Kurgu kategori 26 alt kategorilerini göster' }))
    expect(within(t2).getByText('Kurgu alt')).toBeInTheDocument()
    expect(within(t2).getAllByRole('row')).toHaveLength(1 + 5 + 1 + 1) // başlık + 5 üst + 1 açık alt + Kategorisiz
  })
})

describe('T53 · Denetim kaydı ayrıntısı 2 satıra kırpılır', () => {
  it('clamp sınıfı + tam metin title; HTML yorumlanmaz', async () => {
    sunucu()
    renderApp('/ayarlar?bolum=denetim')
    const tablo = await screen.findByRole('table', { name: 'Denetim kaydı' })
    const tam = JSON.stringify({ a: '<img src=x>', uzun: UZUN })
    const hucre = within(tablo).getByText(tam)
    expect(hucre).toHaveClass('dui-mono-box', 'dui-ayar-denetim__ayrinti')
    expect(hucre).toHaveAttribute('title', tam)
    expect(tablo.querySelector('img')).toBeNull()
  })
})
