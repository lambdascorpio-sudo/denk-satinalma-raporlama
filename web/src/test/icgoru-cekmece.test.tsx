import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, KPIS, mockServer, renderApp, type Handler, bilgiMetni } from './harness'
import { parseIcgoru, fmtTry } from '../drawer/Icgoru'
import { parseDrawerRef } from '../drawer/drawerState'

/**
 * Tur 5 E1 — çekmece içgörü blokları (mesaj7 icgoru-*-r2). Fixture UYDURMA; gerçek firma/ürün adı yok.
 * Sıra sunucunundur: istemci yeniden sıralamaz (X3). DB metni HTML olarak yorumlanmaz.
 */
type Res = { status: number; body?: unknown }
const ok = (body: unknown): Res => ({ status: 200, body })

const FIRMALAR = [
  { id: 3, name: 'Deneme Birinci A.Ş.', code: 'D1', order_count: 12, total_spend: 3_000_000 },
  { id: 5, name: 'Deneme İkinci Ltd.', code: 'D2', order_count: 4, total_spend: 1_000_000 },
  { id: 9, name: 'Boş Firma', code: 'D9', order_count: 0, total_spend: null },
]

const satir = (key: string, over: Record<string, unknown> = {}) => ({
  key,
  tone: 'kotu',
  sentence: `Cümle ${key}`,
  value: null,
  unit: null,
  impact_try: null,
  impact_label: null,
  ratio: null,
  basis: { text: `dayanak ${key}`, records: 4 },
  coverage: null,
  status: 'hesaplandi',
  reason: null,
  column: null,
  action: null,
  ...over,
})

const yanit = (entity: string, items: unknown[], extra: Record<string, unknown> = {}) => ({
  items,
  basis: {
    entity,
    donem: { metin: 'dönem (7 ay): 02.01.2026 – 23.07.2026' },
    reference_date: '2026-07-17',
    karsilastirma_kurali: 'aynı dönem, aynı ürün kodu, aynı para birimi',
    counts: { hesaplandi: 0, hesaplanamaz: 0, kilitli: 0, toplam: items.length },
    ...extra,
  },
})

// Sunucu sırası: TRY etkili satır → oran satırı → olumlu → hesaplanamaz → kilitli
const DOLU = [
  satir('onceki_alim', { value: 49.2, unit: '%', impact_try: 700_000, impact_label: 'fazla ödeme', action: { ekran: 'tedarikci', id: 45 } }),
  satir('teslim', { tone: 'dikkat', value: -3, unit: 'gün' }),
  satir('olagan', { tone: 'iyi', value: 1.3, unit: '×' }),
  satir('en_ucuz', { tone: 'notr', status: 'hesaplanamaz', reason: 'tek tedarikçi', coverage: { n: 16, total: 50, pct: 32 } }),
  satir('gecikme', { tone: 'notr', status: 'kilitli', column: 'söz verilen teslim tarihi' }),
]

function handler(over: Record<string, () => Res | undefined> = {}): Handler {
  return (url) => {
    const f = over[url.pathname]
    if (f) return f()
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/kpis':
        return ok(KPIS)
      case '/api/analytics/companies':
        return ok(FIRMALAR)
      case '/api/analytics/sankey':
        return ok([
          { company: 'Deneme Birinci A.Ş.', category: null, supplier: 'Ted A', value: 3_000_000 },
          { company: 'Deneme İkinci Ltd.', category: null, supplier: 'Ted A', value: 1_000_000 },
        ])
      case '/api/analytics/risk':
        return ok({ single_source_products: [], late_invoice_suppliers: [], old_pending_orders: [], basis: {} })
      case '/api/orders/123':
        return ok({
          order: { id: 123, order_no: 'PO-DENEME-1', supplier_id: 45, supplier_name: 'Ted A', company_id: 3, company_name: 'Deneme Birinci A.Ş.', approval_date: '2026-03-01', currency: 'TRY' },
          items: [{ id: 901, product_id: 77, product_name: 'Deneme vida M8', quantity: 10, unit: 'AD', unit_price: 5, amount_excl_tax: 50, delivery_status: 'OK', invoice_status: 'Hiç' }],
          basis: { reference_date: '2026-07-17' },
        })
      case '/api/suppliers/45':
        return ok({ supplier: { id: 45, name: 'Ted A' }, company_breakdown: [{ company_id: 3, company_name: 'Deneme Birinci A.Ş.', total: 50 }], top_products: [], monthly_trend: [] })
      case '/api/analytics/product/77':
        return ok({ product: { id: 77, name: 'Deneme vida M8' }, supplier_comparison: [], recent_orders: [], spend_by_year: [] })
      case '/api/icgoru/siparis/123':
        return ok(yanit('siparis', DOLU))
      case '/api/icgoru/urun/77':
        return ok(yanit('urun', DOLU))
      case '/api/icgoru/tedarikci/45':
        return ok(yanit('tedarikci', DOLU))
      case '/api/icgoru/kalem/901':
        return ok(yanit('kalem', DOLU, { order_id: 123 }))
      case '/api/icgoru/firma/3':
        return ok(yanit('firma', DOLU))
      case '/api/icgoru/firma/9':
        return ok(yanit('firma', [satir('grup', { tone: 'notr', status: 'hesaplanamaz', reason: 'bu dönemde firmanın siparişi yok' })]))
    }
    return undefined
  }
}
const loc = () => screen.getByTestId('location').textContent ?? ''

/** Tur 22-B (mesaj18 §B): İçgörü Özet'in başında, ilk 3 satır; "Tümü (5)" hepsini açar. */
async function blokDolu(tur: string) {
  const blok = await screen.findByTestId(`icgoru-${tur}`)
  await waitFor(() => expect(within(blok).getAllByRole('listitem').length).toBe(3))
  fireEvent.click(within(blok).getByRole('button', { name: 'Tümü (5)' }))
  await waitFor(() => expect(within(blok).getAllByRole('listitem').length).toBe(5))
  return blok
}

/**
 * Tur 36-C (Mesaj 25 r2, K5): tedarikçi · ürün · firma çekmecelerinde İçgörüler TEK yerde, kapalı — tedarikçide Karne,
 * üründe Fiyat geçmişi, firmada Eğilim sekmesinin altında. Sipariş ve kalem (Dalga 2'nin başka işi) Özet'in başında.
 */
const ICGORU_SEKMESI = { urun: 'Fiyat geçmişi', tedarikci: 'Karne', firma: 'Eğilim' } as const
async function icgoruAc(tur: string) {
  if (tur in ICGORU_SEKMESI) fireEvent.click(await screen.findByRole('button', { name: 'İçgörüler' }))
}

describe('Çekmece içgörüleri — sipariş/kalem Özet başında; tedarikçi/ürün/firma tek yerde (36-C)', () => {
  for (const [tur, url] of [
    ['siparis', '/ozet?cekmece=siparis:123'],
    ['urun', '/ozet?cekmece=urun:77:fiyat'],
    ['tedarikci', '/ozet?cekmece=tedarikci:45:karne'],
    ['kalem', '/ozet?cekmece=kalem:901'],
    ['firma', '/ozet?cekmece=firma:3:egilim'],
  ] as const) {
    it(`${tur}: blok görünür, sıra sunucudan, TRY etkisi büyük sayı, sekme sayısı`, async () => {
      mockServer(handler())
      renderApp(url)
      await icgoruAc(tur)
      const blok = await blokDolu(tur)
      const li = within(blok).getAllByRole('listitem')
      // sunucu sırası korunur (yeniden sıralama yok)
      expect(li.map((x) => x.textContent)).toEqual([
        expect.stringContaining('Cümle onceki_alim'),
        expect.stringContaining('Cümle teslim'),
        expect.stringContaining('Cümle olagan'),
        expect.stringContaining('Cümle en_ucuz'),
        expect.stringContaining('Cümle gecikme'),
      ])
      expect(li[0]).toHaveTextContent('0,70 Mn')
      expect(li[0]).toHaveTextContent('TL fazla ödeme')
      expect(li[0]).not.toHaveTextContent('4 kayıt') // dayanak varsayılan görünümde yok
      expect(bilgiMetni(li[0] as HTMLElement)).toContain('4 kayıt')
      expect(li[1]).toHaveTextContent('−3')
      expect(li[2]).toHaveTextContent('1,3×')
      expect(li[3]).toHaveAttribute('data-status', 'hesaplanamaz')
      expect(bilgiMetni(li[3] as HTMLElement)).toContain('kapsama %32 (16 / 50)')
      expect(li[4]).toHaveAttribute('data-status', 'kilitli')
      expect(within(blok).getByTitle('hesaplanan / toplam')).toHaveTextContent('3 / 5')
      const sekme = tur in ICGORU_SEKMESI ? ICGORU_SEKMESI[tur as keyof typeof ICGORU_SEKMESI] : 'Özet'
      expect(await screen.findByRole('tab', { name: new RegExp(`^${sekme}`) })).toHaveAttribute('aria-selected', 'true')
      expect(screen.queryByRole('tab', { name: /İçgörü/ })).toBeNull()
      expect(blok).not.toHaveTextContent('veri tarihi 17.07.2026') // blok notu başlıktaki (i) içinde
      expect(bilgiMetni(blok.querySelector('.dui-insight__head') as Element)).toContain('veri tarihi 17.07.2026')
    })
  }

  it('veri yok: satırsız yanıt "veri yok" der, 0 göstermez', async () => {
    mockServer(handler({ '/api/icgoru/siparis/123': () => ok(yanit('siparis', [])) }))
    renderApp('/ozet?cekmece=siparis:123')
    const yok = await screen.findByTestId('icgoru-veri-yok')
    expect(yok).toHaveTextContent('veri yok')
    expect(screen.getByRole('tab', { name: 'Özet' })).toHaveAttribute('aria-selected', 'true')
  })

  it('bulunamadı / yetki yok (404): kayıt varlığını sızdırmayan not; hata (500): tekrar dene', async () => {
    mockServer(handler({ '/api/icgoru/urun/77': () => ({ status: 404, body: { detail: 'Kayıt bulunamadı' } }) }))
    renderApp('/ozet?cekmece=urun:77:fiyat')
    await icgoruAc('urun')
    expect(await screen.findByText('İçgörü yok: kayıt bulunamadı ya da görme yetkiniz yok')).toBeInTheDocument()
  })

  it('sunucu hatası: hata kartı + Tekrar dene, eski sayı yok', async () => {
    mockServer(handler({ '/api/icgoru/tedarikci/45': () => ({ status: 500, body: { detail: 'Sunucu hatası' } }) }))
    renderApp('/ozet?cekmece=tedarikci:45:karne')
    await icgoruAc('tedarikci')
    expect(await screen.findByText('İçgörüler alınamadı')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Tekrar dene' }).length).toBeGreaterThan(0)
  })

  it('HTML kaçışı: DB metni (cümle, dayanak, neden) düz metin kalır', async () => {
    const kotu = '<img src=x onerror="alert(1)"><b>kalın</b>'
    mockServer(
      handler({
        '/api/icgoru/siparis/123': () =>
          ok(yanit('siparis', [satir('x', { sentence: kotu, value: 2, unit: 'gün', basis: { text: kotu } }), satir('y', { status: 'hesaplanamaz', reason: kotu })])),
      }),
    )
    const { container } = renderApp('/ozet?cekmece=siparis:123')
    const blok = await screen.findByTestId('icgoru-siparis')
    await waitFor(() => expect(within(blok).getAllByText(kotu, { exact: false }).length).toBeGreaterThan(0))
    expect(container.querySelector('img')).toBeNull()
    expect(document.querySelector('b')?.textContent ?? '').not.toBe('kalın')
    expect(blok.textContent).toContain('<img src=x onerror=')
  })

  it('eylem: satırın eylemi ilgili çekmeceyi yığına açar', async () => {
    mockServer(handler())
    renderApp('/ozet?cekmece=urun:77:fiyat')
    await icgoruAc('urun')
    const blok = await blokDolu('urun')
    fireEvent.click(within(blok).getByRole('button', { name: /Tedarikçiyi aç/ }))
    await waitFor(() => expect(loc()).toMatch(/cekmece=urun%3A77(%3Afiyat)?&cekmece=tedarikci%3A45/))
  })
})

describe('Kalem ve firma çekmeceleri', () => {
  it('sipariş Kalemler satırı kalem çekmecesini açar; başlık ürün adı', async () => {
    mockServer(handler())
    renderApp('/ozet?cekmece=siparis:123:kalemler')
    const grid = await screen.findByRole('grid', { name: 'Kalemler' }).catch(() => screen.findByLabelText('Kalemler'))
    fireEvent.click(await within(grid).findByText('Deneme vida M8'))
    await waitFor(() => expect(loc()).toContain('cekmece=kalem%3A901'))
    await blokDolu('kalem')
    expect(await screen.findByRole('heading', { name: 'Deneme vida M8' })).toBeInTheDocument()
    // kırıntı da ürün adı ("Kalem #id" değil)
    await waitFor(() => expect(screen.queryByText('Kalem #901')).toBeNull())
    expect(screen.getAllByText('Deneme vida M8').length).toBeGreaterThanOrEqual(2)
  })

  it('Özet firma göstergesinden firma çekmecesi açılır; başlık firma adı', async () => {
    mockServer(handler())
    renderApp('/ozet')
    const legend = await screen.findByRole('list', { name: 'Şerit rengi: kaynak firma' })
    fireEvent.click(within(legend).getByRole('button', { name: 'Deneme Birinci A.Ş.' }))
    await waitFor(() => expect(loc()).toContain('cekmece=firma%3A3'))
    expect(await screen.findByRole('heading', { name: 'Deneme Birinci A.Ş.' })).toBeInTheDocument()
  })

  it('sipariş çekmecesinde firma adı firma çekmecesini yığına açar', async () => {
    mockServer(handler())
    renderApp('/ozet?cekmece=siparis:123')
    const dlg = await screen.findByRole('dialog')
    // başlık altındaki firma bağlantısı (Özet gövdesinde de aynı ad var — Tur 22-B'de Özet ilk sekme)
    fireEvent.click((await within(dlg).findAllByRole('button', { name: 'Deneme Birinci A.Ş.' }))[0]!)
    await waitFor(() => expect(loc()).toContain('cekmece=siparis%3A123&cekmece=firma%3A3'))
  })

  it('verisi olmayan firma: "bu dönemde veri yok", Özet sekmesi sıfır harcama yazmaz', async () => {
    mockServer(handler())
    renderApp('/ozet?cekmece=firma:9:ozet')
    expect(await screen.findByText('Firma verisi hiç gelmedi')).toBeInTheDocument()
    expect(screen.getByText('bu dönemde veri yok')).toBeInTheDocument()
  })

  it('URL: kalem ve firma türleri ayrıştırılır', () => {
    expect(parseDrawerRef('kalem:901')).toEqual({ kind: 'kalem', id: 901 })
    expect(parseDrawerRef('firma:3:ozet')).toEqual({ kind: 'firma', id: 3, tab: 'ozet' })
    expect(parseDrawerRef('firma:0')).toBeNull()
  })
})

describe('parseIcgoru — biçim, hesap değil', () => {
  it('TRY etkisi varsa büyük sayı odur; yoksa değer + birim; sayı yoksa null (veri yok)', () => {
    const d = parseIcgoru(
      yanit('kalem', [
        satir('a', { value: 12.5, unit: '%', impact_try: 43_210_000, impact_label: 'teklifsiz' }),
        satir('b', { value: 1.4, unit: '%/ay' }),
        satir('c', { value: 8400, unit: 'TL' }),
        satir('d', { value: null }),
        satir('e', { tone: 'xyz', status: 'bilinmez' }),
      ]),
    )
    expect(d.display.get('a')).toBe('43,2 Mn')
    expect(d.rows[0]?.unit).toBe('TL teklifsiz')
    expect(d.display.get('b')).toBe('%1,4')
    expect(d.rows[1]?.unit).toBe('aylık')
    expect(d.display.get('c')).toBe('8.400')
    expect(d.display.get('d')).toBeNull()
    expect(d.rows[3]?.value).toBeNull()
    expect(d.rows[4]).toMatchObject({ tone: 'notr', status: 'hesaplanamaz' })
    expect(d.rows.map((r) => r.key)).toEqual(['a', 'b', 'c', 'd', 'e'])
    expect(fmtTry(130_000)).toBe('0,13 Mn')
  })
})
