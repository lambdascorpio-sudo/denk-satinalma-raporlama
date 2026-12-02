import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, KPIS, mockServer, renderApp } from './harness'

/** Tur 52 P0 (Mesaj 40 kural B2): tablo kendi içinde KAYMAZ — tek iç kaydırma çekmece gövdesidir. jsdom'da gövde
 *  kaydırması: tablonun üst kenarı görünür bandın `y` px yukarısına alınır + belgede kaydırma olayı. */
function govdeKaydir(tablo: HTMLElement, y: number) {
  tablo.getBoundingClientRect = () => ({ top: -y, bottom: 0, left: 0, right: 0, width: 0, height: 0, x: 0, y: -y, toJSON: () => ({}) }) as DOMRect
  fireEvent.scroll(document)
}


/**
 * Tur 35-D — çekmecelerde tıklanabilirlik + sessiz kesme yok. Fixture UYDURMA; gerçek firma/ürün adı yok.
 * Her satır: tıklama → doğru çekmece türü + kimlik (URL'deki çekmece yığını). Sınırlı liste "yüklenen / GERÇEK toplam" der,
 * kalanı kaydırınca yüklenir.
 */
type Res = { status: number; body?: unknown }
const ok = (body: unknown): Res => ({ status: 200, body })
const loc = () => decodeURIComponent(screen.getByTestId('location').textContent ?? '')

const URUN_TOPLAM = 47
const urun = (i: number) => ({ product_id: 1000 + i, name: `Deneme ürün ${i}`, total: 10_000 - i, cnt: 2, missing_rate_items: 0 })

const SIPARIS = {
  order: { id: 123, order_no: 'PO-DENEME-1', supplier_id: 45, supplier_name: 'Ted Deneme', company_id: 3, company_name: 'Deneme Firma', approval_date: '2026-03-01', currency: 'USD', exchange_rate: 30, rfq_no: 'TKL-DENEME-9' },
  items: [{ id: 901, product_id: 77, product_name: 'Deneme vida', quantity: 10, unit: 'AD', unit_price: 5, amount_excl_tax: 50, delivery_status: 'OK', invoice_status: 'OK' }],
  basis: { reference_date: '2026-07-17' },
}
const SUREC = {
  linked_requisitions: [],
  actual_quotes: [
    { id: 1, supplier_id: 46, supplier_name: 'Rakip Deneme', product_id: 78, product_name: 'Deneme somun', price: 4, currency: 'USD', quote_date: '2026-02-01' },
  ],
  items_timeline: [],
  supplier_history: [1, 2, 3, 4, 5].map((i) => ({ id: 200 + i, order_no: `PO-ESKI-${i}`, donem_tarihi: `2026-0${i}-01`, total_spend: 1000 * i })),
  supplier_history_total: 30,
  benchmarks: {},
  basis: {},
}

function handler(calls: string[]) {
  return (url: URL): Res | undefined => {
    calls.push(url.pathname + url.search)
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/kpis':
        return ok(KPIS)
      case '/api/analytics/companies':
        return ok([{ id: 3, name: 'Deneme Firma', code: 'DF', order_count: 1, total_spend: 1 }])
      case '/api/suppliers/45':
        return ok({
          supplier: { id: 45, name: 'Ted Deneme' },
          company_breakdown: [{ company_id: 3, company_name: 'Deneme Firma', total_spend: 50, order_count: 1 }],
          top_products: Array.from({ length: 10 }, (_, i) => urun(i)),
          top_products_total: URUN_TOPLAM,
          monthly_trend: [],
        })
      case '/api/suppliers/45/urunler': {
        const limit = Number(url.searchParams.get('limit'))
        const offset = Number(url.searchParams.get('offset'))
        const rows = Array.from({ length: URUN_TOPLAM }, (_, i) => urun(i)).slice(offset, offset + limit)
        return ok({ data: rows, total: URUN_TOPLAM, limit, offset })
      }
      case '/api/suppliers/45/quotes':
        return ok({
          total: 1,
          data: [{ id: 1, tarih: '2026-01-02', product_id: 1005, product_name: 'Deneme ürün 5', fiyat: 3, para_birimi: 'TRY', durum: 'kazandi', grup_key: null }],
          ozet: { toplam: 1, kazanilan: 1, kaybedilen: 0, karar_yok: 0 },
        })
      case '/api/suppliers/45/teklifler':
        return ok({
          total: 1,
          data: [{ key: 'k1', tarih: '2026-01-02', product_id: 1005, product_name: 'Deneme ürün 5', fiyat: 3, para_birimi: 'TRY', sonuc: 'kazandi', sonuc_adi: 'Kazandı' }],
          sayac: { tumu: 1, kazandi: 1 },
          ozet: { kazanim: { kazandi: 1, payda: 1, oran_pct: 100 } },
        })
      case '/api/suppliers/45/zenginlik':
        return ok({
          supplier_id: 45,
          kardes: {
            durum: 'hesaplandi',
            anahtar: 12,
            etki_ucuza_try: 100,
            satir_toplam: 12,
            satirlar: Array.from({ length: 12 }, (_, i) => ({ product_id: 2000 + i, product_name: `Kardeş ürün ${i}`, currency: 'TRY', fark_pct: 50 - i, pahali_firma_id: 3, pahali_firma: 'Deneme Firma', ucuz_firma_id: 5, ucuz_firma: 'Öbür Firma' })),
          },
        })
      case '/api/orders/123':
        return ok(SIPARIS)
      case '/api/orders/123/process':
        return ok(SUREC)
      case '/api/analytics/product/77':
        return ok({ product: { id: 77, name: 'Deneme vida' }, supplier_comparison: [], recent_orders: [], spend_by_year: [] })
      case '/api/analytics/product/77/siparisler': {
        const limit = Number(url.searchParams.get('limit'))
        const offset = Number(url.searchParams.get('offset'))
        const rows = Array.from({ length: 20 }, (_, i) => ({ item_id: 5000 + i, id: 300 + i, order_no: `PO-U-${i}`, donem_tarihi: '2026-01-01', supplier_id: 60 + i, supplier_name: `Ted U${i}`, unit_price: 2 + i, ...(i === 1 ? {} : { currency: i === 0 ? 'EUR' : 'TL' }) }))
        return ok({ data: rows.slice(offset, offset + limit), total: 20 })
      }
    }
    return undefined
  }
}

describe('Tedarikçi › Ürünler — tıklanır, sessiz kesme yok', () => {
  // Tur 36-C: Ürünler sekmesi Toplamlı liste (Mesaj 25 K4) — ilk 20, sona kaydırınca 20'şer; başlıkta "yüklenen / GERÇEK toplam"
  it('"20 / 47"; satır → ürün çekmecesi; sona kaydırınca 47', async () => {
    const calls: string[] = []
    mockServer(handler(calls))
    renderApp('/ozet?cekmece=tedarikci:45:urunler')
    const grid = await screen.findByRole('grid', { name: 'Tedarikçinin ürünleri' })
    const sayac = () => (grid.closest('section') as HTMLElement).querySelector('.dui-shead')?.textContent ?? (grid.closest('section') as HTMLElement).textContent ?? ''
    await waitFor(() => expect(sayac()).toMatch(/20\s*\/\s*47/))
    expect(screen.queryByText(/kimliği bu uçta yok/)).toBeNull()
    // Tur 61-G: her adım bir önceki yükleme BİTİNCE kaydırılır (uçuştaki istek varken kaydırma bilerek yutulur — "hızlı
    // kaydırma" testi). Eski döngü istek SAYISINI bekleyip sabit 4 kez kaydırıyordu: yanıt gecikince (tam koşu yükü)
    // kaydırmalar yutuldu, liste 40'ta kaldı → kırmızı. Yanıtı 150 ms geciktirince her koşuda kırmızıydı (RAPOR-61G).
    for (const [i, hedef] of [/40\s*\/\s*47/, /47\s*\/\s*47/].entries()) {
      govdeKaydir(grid, 4000 + i * 2000)
      await waitFor(() => expect(sayac()).toMatch(hedef))
    }
    expect(calls.some((c) => c.includes('/api/suppliers/45/urunler') && c.includes('offset=20'))).toBe(true)
    govdeKaydir(grid, 0)
    fireEvent.click(await within(grid).findByText('Deneme ürün 3'))
    await waitFor(() => expect(loc()).toContain('cekmece=urun:1003'))
  })

  it('Teklifler satırı → ürün çekmecesi', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=tedarikci:45:teklifler')
    const grid = await screen.findByRole('grid', { name: 'Tedarikçinin teklifleri' })
    fireEvent.click(within(grid).getByText('Deneme ürün 5'))
    await waitFor(() => expect(loc()).toContain('cekmece=urun:1005'))
  })

  it('kardeş fiyat: ilk 8 + "8 / 12", Tümünü göster; ürün ve firma bağlantıları', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=tedarikci:45:fiyat') // Tur 36-C: fiyat davranışı Fiyat sekmesinde
    const blok = await screen.findByTestId('zenginlik')
    await within(blok).findByText(/8 \/\s*12 ürün/)
    expect(within(blok).queryByRole('button', { name: 'Kardeş ürün 9' })).toBeNull()
    fireEvent.click(within(blok).getByRole('button', { name: 'Tümünü göster (12)' }))
    fireEvent.click(await within(blok).findByRole('button', { name: 'Kardeş ürün 9' }))
    await waitFor(() => expect(loc()).toContain('cekmece=urun:2009'))
  })

  it('kardeş fiyat: firma adı → firma çekmecesi', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=tedarikci:45:fiyat')
    const blok = await screen.findByTestId('zenginlik')
    fireEvent.click((await within(blok).findAllByRole('button', { name: 'Öbür Firma' }))[0]!)
    await waitFor(() => expect(loc()).toContain('cekmece=firma:5'))
  })
})

describe('Sipariş çekmecesi', () => {
  it('son siparişler (T36B: Tedarikçi geçmişi sekmesi): rozet GERÇEK toplam 30, Özet\'te liste yok (K3)', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=siparis:123')
    const tabs = await screen.findByRole('tablist', { name: 'Çekmece sekmeleri' })
    await waitFor(() => expect(within(tabs).getByRole('tab', { name: /Tedarikçi geçmişi/ })).toHaveTextContent('30'))
    expect(screen.queryByText('Bu tedarikçiyle son siparişler')).toBeNull()
    expect(screen.queryByText(/kendi para biriminde/)).toBeNull()
  })

  it('teklif no → Teklifler ekranında arama', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=siparis:123')
    fireEvent.click(await screen.findByRole('button', { name: 'TKL-DENEME-9' }))
    await waitFor(() => expect(loc()).toContain('/teklifler?ara=TKL-DENEME-9'))
  })

  it('Teklifler: tedarikçi → tedarikçi çekmecesi', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=siparis:123:teklifler')
    fireEvent.click(await screen.findByRole('button', { name: 'Rakip Deneme' }))
    await waitFor(() => expect(loc()).toContain('cekmece=tedarikci:46'))
  })

  it('Teklifler: ürün → ürün çekmecesi', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=siparis:123:teklifler')
    fireEvent.click(await screen.findByRole('button', { name: 'Deneme somun' }))
    await waitFor(() => expect(loc()).toContain('cekmece=urun:78'))
  })
})

describe('Ürün › Siparişler', () => {
  it('"15 / 20"; kaydırınca 20; tedarikçi adı → tedarikçi (satır tıklaması yutmaz)', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=urun:77:siparisler')
    const sayac = await screen.findByTestId('urun-siparis-sayac')
    await waitFor(() => expect(sayac.textContent).toContain('15 / 20'))
    const grid = screen.getByRole('grid', { name: 'Ürünün sipariş kalemleri' })
    fireEvent.scroll(grid, { target: { scrollTop: 400 } })
    await waitFor(() => expect(screen.getByTestId('urun-siparis-sayac').textContent).toContain('20 / 20'))
    govdeKaydir(grid, 0)
    fireEvent.click(await within(grid).findByRole('button', { name: 'Ted U2' }))
    await waitFor(() => expect(loc()).toContain('cekmece=tedarikci:62'))
  })

  it('satır → sipariş çekmecesi', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=urun:77:siparisler')
    const grid = await screen.findByRole('grid', { name: 'Ürünün sipariş kalemleri' })
    fireEvent.click(await within(grid).findByText('PO-U-4'))
    await waitFor(() => expect(loc()).toContain('cekmece=siparis:304'))
  })
})

describe('Denetim düzeltmeleri (DENETIM-35D)', () => {
  it('ürün siparişleri: birim fiyat UÇTAN gelen para birimiyle (karışık döviz); para birimi yoksa birim uydurulmaz', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=urun:77:siparisler')
    const grid = await screen.findByRole('grid', { name: 'Ürünün sipariş kalemleri' })
    const satir = (no: string) => within(grid).getByText(no).closest('[role=row]') as HTMLElement
    await within(grid).findByText('PO-U-0')
    expect(satir('PO-U-0').textContent).toMatch(/2(,0+)?\s*EUR/)
    expect(satir('PO-U-2').textContent).toMatch(/4(,0+)?\s*TL/)
    expect(satir('PO-U-1').textContent).not.toMatch(/EUR|TL|TRY/)
  })

  it('hızlı kaydırma: uçuşta istek varken yenisi başlamaz (tek sonraki-sayfa isteği)', async () => {
    const calls: string[] = []
    mockServer(handler(calls))
    renderApp('/ozet?cekmece=tedarikci:45:urunler')
    const grid = await screen.findByRole('grid', { name: 'Tedarikçinin ürünleri' })
    await waitFor(() => expect((grid.closest('section') as HTMLElement).textContent).toMatch(/20\s*\/\s*47/))
    for (let i = 0; i < 6; i++) govdeKaydir(grid, 4000 + i)
    await waitFor(() => expect(calls.filter((c) => c.includes('/api/suppliers/45/urunler') && c.includes('offset=20')).length).toBe(1))
    await new Promise((r) => setTimeout(r, 100))
    expect(calls.filter((c) => c.includes('/api/suppliers/45/urunler') && c.includes('offset=20')).length).toBe(1)
    // Tur 36 SON: kaydırma sürünce TAM liste "47 / 47" — her sayfa (offset 20, 40) TEK kez istenir, sessiz kesme yok
    const sayac = () => (grid.closest('section') as HTMLElement).textContent ?? ''
    // Tur 61-G: sonraki kaydırma uçuştaki istek bitince (sayaç ilerleyince) — sabit sayılı döngü yanıt gecikince yutuluyordu
    await waitFor(() => expect(sayac()).toMatch(/40\s*\/\s*47/))
    govdeKaydir(grid, 8000)
    await waitFor(() => expect(sayac()).toMatch(/47\s*\/\s*47/))
    const sayfalar = calls.filter((c) => c.includes('/api/suppliers/45/urunler')).map((c) => new URLSearchParams(c.split('?')[1]).get('offset'))
    expect(sayfalar.filter((o) => o === '20')).toHaveLength(1)
    expect(sayfalar.filter((o) => o === '40')).toHaveLength(1)
    expect(grid).toHaveAttribute('aria-rowcount', String(47 + 1)) // 47 veri satırı + başlık: tablo tam listeyi taşır
  })
})
