/**
 * Tur 6 H2 (mesaj-8 K7) — sipariş kalemlerinde "Son alım" ve "Değişim".
 * Değer sunucudan (icgoru.onceki_alim, tek kaynak); ton Ürünler sapma bandı (±%2 nötr, artış kötü, düşüş iyi).
 * Değer yoksa neden yazılır: "ilk alım" / "karşılaştırılamaz" / veri yok — 0 gösterilmez. Uydurma fixture.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, KPIS, menudenAl, mockServer, renderApp, type Handler } from './harness'
import { parseSonAlim } from '../pages/satinalma/veri'
import { parseItemPage } from '../pages/SiparislerPage'

type Res = { status: number; body?: unknown }
const ok = (body: unknown): Res => ({ status: 200, body })
const loc = () => screen.getByTestId('location').textContent ?? ''

const SA = (pct: number | null, durum: string, ton: string | null, onceki: Record<string, unknown> | null, neden: string | null = null) => ({
  son_alim: onceki,
  son_alima_gore_pct: pct,
  son_alim_durum: durum,
  son_alim_neden: neden,
  son_alim_sapma_durumu: ton,
})
const ONCEKI = (siparis_id: number, fiyat: number, pb = 'TL') => ({
  birim_fiyat: fiyat,
  tarih: '2026-02-10',
  siparis_id,
  siparis_no: `PO-ONCEKI-${siparis_id}`,
  kalem_id: siparis_id * 10,
  para_birimi: pb,
  olcu_birimi: 'AD',
})
const ITEM = (id: number, sa: Record<string, unknown>, o: Record<string, unknown> = {}) => ({
  item_id: id,
  order_id: 500 + id,
  order_no: `PO-${id}`,
  approval_date: '2026-03-01',
  company_code: 'A1',
  supplier_id: 7,
  supplier_name: 'Deneme Tedarik',
  product_id: 70 + id,
  product_code: `U-${id}`,
  product_name: `Deneme ürün ${id}`,
  quantity: 10,
  unit_price: 110,
  currency: 'TL',
  amount_excl_tax: 1100,
  price_avg: 100,
  price_avg_n: 3,
  price_deviation_pct: 3.3,
  ...sa,
  ...o,
})
const ROWS = [
  ITEM(1, SA(10, 'hesaplandi', 'yukari', ONCEKI(41, 100))),
  ITEM(2, SA(-5, 'hesaplandi', 'asagi', ONCEKI(42, 115.79))),
  ITEM(3, SA(1.5, 'hesaplandi', 'notr', ONCEKI(43, 108.37))),
  ITEM(4, SA(null, 'ilk_alim', null, null, 'bu firmada bu ürünün (aynı para birimi) önceki alımı yok — ilk alım')),
  ITEM(5, SA(null, 'farkli_para_birimi', null, ONCEKI(45, 7, 'USD'), 'bu firmada bu ürünün önceki alımı başka para biriminde (USD) — para birimleri karşılaştırılmaz')),
  ITEM(6, SA(null, 'urun_yok', null, null, 'kalemin ürün kodu yok'), { product_id: null, product_name: null, product_code: null }),
  // Denetim düzeltmesi O2: 10× şüphe ve farklı ölçü birimi "ilk alım" DEĞİL, nedeniyle "karşılaştırılmaz"
  ITEM(7, SA(null, 'supheli', null, ONCEKI(47, 11), 'birim/kayıt şüphesi: önceki alıma oran 10,0× — farka katılmaz')),
  ITEM(8, SA(null, 'farkli_birim', null, { ...ONCEKI(48, 50), olcu_birimi: 'KG' }, 'bu firmada bu ürünün önceki alımı başka ölçü biriminde (KG) — karşılaştırılmaz · farklı birim')),
]
const ITEMS = (rows: unknown[]) => ({
  total: rows.length,
  paging: { limit: 500, offset: 0 },
  data: rows,
  totals: { item_count: rows.length, by_currency: [{ currency: 'TL', item_count: rows.length, amount: 6600, amount_try: 6600, avg_deviation_pct: 10, deviation_n: rows.length }] },
  basis: {
    deviation: '(birim fiyat − ortalama) / ortalama × 100',
    price_avg_scope: 'yıl + firma süzgeci',
    deviation_null: { total: 0, under_min_items: 0 },
    son_alim: { kural: 'önceki alım: aynı firmada …', notr_pct: 2, sayac: { karsilastirilan: 3, pahali: 1, ucuz: 1, notr: 1, ilk_alim: 1, karsilastirilamaz: 1, veri_yok: 1 } },
  },
})

function handler(over: Record<string, (url: URL) => Res> = {}): Handler {
  return (url) => {
    const o = over[url.pathname]
    if (o) return o(url)
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/analytics/kpis':
        return ok(KPIS)
      case '/api/orders/':
        return ok({ total: 0, data: [], basis: {} })
      case '/api/orders/items':
        return ok(ITEMS(ROWS))
    }
    return undefined
  }
}

const satir = (grid: HTMLElement, metin: string) => within(grid).getByText(metin).closest('[role="row"]') as HTMLElement

describe('Son alım · ayrıştırma', () => {
  it('değer yoksa null (0 değil); bilinmeyen durum/ton null; önceki sipariş kimliği taşınır', () => {
    const tam = parseSonAlim(SA(10, 'hesaplandi', 'yukari', ONCEKI(41, 100)))
    expect(tam).toEqual({ last: { price: 100, date: '2026-02-10', orderId: 41, orderNo: 'PO-ONCEKI-41', currency: 'TL', sameDay: null }, pct: 10, state: 'hesaplandi', reason: null, tone: 'yukari', impactTry: null })
    const ilk = parseSonAlim(SA(null, 'ilk_alim', null, null, 'ilk alım'))
    expect(ilk.pct).toBeNull()
    expect(ilk.last).toBeNull()
    expect(parseSonAlim({ son_alim_durum: 'uydurma', son_alim_sapma_durumu: 'kirmizi' })).toMatchObject({ state: null, tone: null, pct: null, last: null })
    const p = parseItemPage(ITEMS(ROWS))
    expect(p.sonAlimSayac).toEqual({ karsilastirilan: 3, ilkAlim: 1, karsilastirilamaz: 1, veriYok: 1 })
    expect(p.rows[3]?.sonAlim.pct).toBeNull()
  })
})

describe('Siparişler · kalem görünümü: Son alım + Değişim', () => {
  it('sütunlar, ton bandı (artış kötü, düşüş iyi, ±%2 nötr), ilk alım / karşılaştırılamaz metni; eski Sapma başlığı "Ortalamaya göre"', async () => {
    mockServer(handler())
    renderApp('/siparisler?gorunum=kalem')
    const grid = await screen.findByRole('grid', { name: 'Sipariş kalemleri' })
    const basliklar = within(grid).getAllByRole('columnheader').map((h) => h.textContent)
    expect(basliklar).toEqual(expect.arrayContaining(['Son alım', 'Değişim', 'Ortalamaya göre']))
    expect(basliklar).not.toContain('Sapma')
    const tonu = (urun: string) => satir(grid, urun).querySelector('[data-tone]')?.getAttribute('data-tone')
    // her satırda iki DeltaText olabilir değil: "Ortalamaya göre" StatusBadge, Değişim DeltaText — tek data-tone
    expect(tonu('Deneme ürün 1')).toBe('kotu')
    expect(tonu('Deneme ürün 2')).toBe('iyi')
    expect(tonu('Deneme ürün 3')).toBe('notr')
    expect(within(satir(grid, 'Deneme ürün 1')).getByText('+%10,0')).toBeInTheDocument()
    const ilk = satir(grid, 'Deneme ürün 4')
    expect(within(ilk).getByTestId('son-alim-yok')).toHaveTextContent('—') // tasarım r3: son alım yok = tire, metin Değişim'de
    expect(within(ilk).getByTestId('degisim-yok')).toHaveTextContent('ilk alım')
    expect(ilk.querySelector('[data-tone]')).toBeNull() // 0 / renk yok
    const pb = satir(grid, 'Deneme ürün 5')
    expect(within(pb).getByTestId('degisim-yok')).toHaveTextContent('karşılaştırılmaz')
    expect(within(pb).getByTestId('degisim-yok').getAttribute('title')).toContain('para birimleri karşılaştırılmaz')
    expect(within(pb).getByTitle(/Önceki siparişi aç/).textContent).toBe('7,00 USD') // önceki alım kendi para biriminde, çevrilmez; Tur 90-C: ≥ 1 → 2 ondalık
    expect(within(satir(grid, 'PO-6')).getAllByText('veri yok').length).toBeGreaterThanOrEqual(2)
    expect(screen.getByTestId('son-alim-kurali').textContent).toContain('3 kalemde karşılaştırıldı · ilk alım 1 · karşılaştırılmaz 1')
  })

  it('karşılaştırılmaz NEDENİYLE yazılır: 10× şüphe / farklı birim / farklı para birimi — "ilk alım" denmez; lejant dönemden bağımsız', async () => {
    mockServer(handler())
    renderApp('/siparisler?gorunum=kalem')
    const grid = await screen.findByRole('grid', { name: 'Sipariş kalemleri' })
    const hucre = (urun: string) => within(satir(grid, urun)).getByTestId('degisim-yok')
    expect(hucre('Deneme ürün 7')).toHaveTextContent('karşılaştırılmaz · 10× şüphe')
    expect(hucre('Deneme ürün 7')).not.toHaveTextContent('ilk alım')
    expect(within(satir(grid, 'Deneme ürün 7')).queryByTestId('son-alim-yok')).toBeNull() // son alım gösterilir (bilgi)
    expect(satir(grid, 'Deneme ürün 7').querySelector('[data-tone]')).toBeNull()
    expect(hucre('Deneme ürün 8')).toHaveTextContent('karşılaştırılmaz · farklı birim')
    expect(hucre('Deneme ürün 5')).toHaveTextContent('karşılaştırılmaz · farklı para birimi')
    const lejant = screen.getByTestId('son-alim-kurali').textContent ?? ''
    expect(lejant).toContain('Son alım · dönemden bağımsız')
    expect(lejant).toContain('10× şüphe')
    expect(lejant).toContain('farklı ölçü birimi')
    expect(lejant).not.toContain('son alım başka para biriminde.')
  })

  it('sıralama sunucuda (sort_by=degisim / son_alim); Excel bağlantısı ekrandaki sırayı taşır', async () => {
    const srv = mockServer(handler())
    renderApp('/siparisler?gorunum=kalem')
    const grid = await screen.findByRole('grid', { name: 'Sipariş kalemleri' })
    fireEvent.click(within(grid).getByRole('button', { name: 'Değişim' }))
    await waitFor(() => expect(srv.calls.some((c) => c.path === '/api/orders/items' && c.search.includes('sort_by=degisim'))).toBe(true))
    await waitFor(() => expect(menudenAl('kalem-excel').getAttribute('data-url')).toContain('sort_by=degisim'))
    fireEvent.click(within(await screen.findByRole('grid', { name: 'Sipariş kalemleri' })).getByRole('button', { name: 'Son alım' }))
    await waitFor(() => expect(srv.calls.some((c) => c.path === '/api/orders/items' && c.search.includes('sort_by=son_alim'))).toBe(true))
  })

  it('son alım fiyatına tıklayınca ÖNCEKİ siparişin çekmecesi açılır (satırın kendi siparişi değil)', async () => {
    mockServer(handler())
    renderApp('/siparisler?gorunum=kalem')
    const grid = await screen.findByRole('grid', { name: 'Sipariş kalemleri' })
    fireEvent.click(within(satir(grid, 'Deneme ürün 1')).getByTitle(/Önceki siparişi aç/))
    await waitFor(() => expect(loc()).toContain('cekmece=siparis%3A41'))
    expect(loc()).not.toContain('siparis%3A501')
  })
})

describe('Sipariş çekmecesi · Kalemler: Son alım + Değişim', () => {
  const siparis = (over: Record<string, (url: URL) => Res> = {}) =>
    handler({
      '/api/orders/123': () =>
        ok({
          order: { id: 123, order_no: 'PO-DENEME-1', supplier_id: 45, supplier_name: 'Ted A', company_id: 3, approval_date: '2026-03-01', currency: 'TRY' },
          items: [
            { id: 901, product_id: 77, product_name: 'Deneme vida M8', quantity: 10, unit: 'AD', unit_price: 5, amount_excl_tax: 50, delivery_status: 'OK', invoice_status: 'OK', ...SA(-4, 'hesaplandi', 'asagi', ONCEKI(88, 5.21)) },
            { id: 902, product_id: 78, product_name: 'Deneme somun M8', quantity: 10, unit: 'AD', unit_price: 1, amount_excl_tax: 10, delivery_status: 'OK', invoice_status: 'OK', ...SA(null, 'ilk_alim', null, null, 'ilk alım') },
          ],
          son_alim_ozeti: {
            agirlikli_pct: -4,
            agirlikli_sapma_durumu: 'asagi',
            etki_try: -2100,
            etki_kalem: 1,
            sayac: { toplam: 2, karsilastirilan: 1, ilk_alim: 1, karsilastirilamaz: 0, veri_yok: 0, tutar_yok: 0, miktar_yok: 0, kur_yok: 0 },
            kural: 'tutar ağırlıklı ortalama …',
          },
          basis: { reference_date: '2026-07-17' },
        }),
      ...over,
    })

  it('aynı iki alan, aynı ton; ilk alım metni; tıklayınca önceki sipariş yığına açılır', async () => {
    mockServer(siparis())
    renderApp('/ozet?cekmece=siparis:123:kalemler')
    const grid = await screen.findByRole('grid', { name: 'Kalemler' })
    const basliklar = within(grid).getAllByRole('columnheader').map((h) => h.textContent)
    expect(basliklar).toEqual(expect.arrayContaining(['Son alım', 'Değişim', 'Ortalamaya göre']))
    const vida = satir(grid, 'Deneme vida M8')
    expect(vida.querySelector('[data-tone]')?.getAttribute('data-tone')).toBe('iyi')
    expect(within(satir(grid, 'Deneme somun M8')).getByTestId('degisim-yok')).toHaveTextContent('ilk alım')
    fireEvent.click(within(vida).getByTitle(/Önceki siparişi aç/))
    await waitFor(() => expect(loc()).toContain('cekmece=siparis%3A123%3Akalemler&cekmece=siparis%3A88'))
    expect(loc()).not.toContain('kalem%3A901')
  })

  it('toplam satırı: TUTAR ağırlıklı değişim (sunucu tonu), fark × miktar, hariç sayaçları; özet yoksa satır yok', async () => {
    mockServer(siparis())
    renderApp('/ozet?cekmece=siparis:123:kalemler')
    const t = await screen.findByTestId('son-alim-toplami')
    expect(t.textContent).toContain('Son alıma göre (tutar ağırlıklı)')
    expect(t.textContent).not.toContain('miktar ağırlıklı')
    expect(t.textContent).toContain('1 / 2')
    expect(t.textContent).toContain('hariç: ilk alım 1')
    expect(t.querySelector('[data-tone]')?.getAttribute('data-tone')).toBe('iyi')
    expect(t.textContent).toContain('−%4,0')
    expect(t.textContent).toMatch(/−2[.,]1 ?Bin TL|−2\.100 TL/)
    expect(t.textContent).toContain('1 kalemin toplamı')
  })

  it('toplam satırı: tutarı olmayan kalem ortalamaya, miktarı olmayan TL etkisine girmez — ikisi de sayılır', async () => {
    mockServer(
      siparis({
        '/api/orders/123': () =>
          ok({
            order: { id: 123, order_no: 'PO-DENEME-1', supplier_id: 45, company_id: 3, approval_date: '2026-03-01', currency: 'TRY' },
            items: [{ id: 901, product_id: 77, product_name: 'Deneme vida M8', quantity: null, unit_price: 5, amount_excl_tax: null, ...SA(-4, 'hesaplandi', 'asagi', ONCEKI(88, 5.21)) }],
            son_alim_ozeti: { agirlikli_pct: null, agirlikli_sapma_durumu: null, etki_try: null, etki_kalem: 0, sayac: { toplam: 1, karsilastirilan: 1, ilk_alim: 0, karsilastirilamaz: 0, veri_yok: 0, tutar_yok: 1, miktar_yok: 1, kur_yok: 0 } },
            basis: {},
          }),
      }),
    )
    renderApp('/ozet?cekmece=siparis:123:kalemler')
    const t = await screen.findByTestId('son-alim-toplami')
    expect(t.textContent).toContain('tutar yok 1 (ortalamaya girmedi)')
    expect(t.textContent).toContain('miktar yok 1 (TL etkisine girmedi)')
    expect(within(t).getAllByText('veri yok').length).toBe(2)
  })

  it('toplam satırı: karşılaştırılan yoksa değer "veri yok", 0 değil', async () => {
    mockServer(
      siparis({
        '/api/orders/123': () =>
          ok({
            order: { id: 123, order_no: 'PO-DENEME-1', supplier_id: 45, company_id: 3, approval_date: '2026-03-01', currency: 'TRY' },
            items: [{ id: 902, product_id: 78, product_name: 'Deneme somun M8', quantity: 10, unit_price: 1, amount_excl_tax: 10, ...SA(null, 'ilk_alim', null, null, 'ilk alım') }],
            son_alim_ozeti: { agirlikli_pct: null, agirlikli_sapma_durumu: null, etki_try: null, etki_kalem: 0, sayac: { toplam: 1, karsilastirilan: 0, ilk_alim: 1, karsilastirilamaz: 0, veri_yok: 0, miktar_yok: 0, kur_yok: 0 } },
            basis: {},
          }),
      }),
    )
    renderApp('/ozet?cekmece=siparis:123:kalemler')
    const t = await screen.findByTestId('son-alim-toplami')
    expect(within(t).getAllByText('veri yok').length).toBe(2)
    expect(t.textContent).not.toMatch(/[+−]?%0/)
  })
})
