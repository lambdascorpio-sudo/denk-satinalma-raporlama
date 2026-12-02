import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, happyHandler, mockServer, renderApp, type Handler } from './harness'
import { bantMetni, parseCount } from '../shell/SuzgecCubugu'
import { parseViews } from '../shell/Gorunumler'

/**
 * Tur 46-D — Mesaj 34 kalanları: kayıtlı görünümde sistem satırı "Benim verilerim" (karar 12), bant kalem/TL
 * (/api/filters/count `kalem`/`tutar_try`/`kur_yok`) + huni tek istekten (`adim=1`), Siparişler "Eşleşen" sütunu
 * (karar 4, yalnız kalem süzgecinde). Sunucu yanıtları SAHTE (RAPOR-46A sözleşmesi).
 */
const loc = () => screen.getByTestId('location').textContent ?? ''
const adresF = () => new URLSearchParams(loc().split('?')[1] ?? '').getAll('f')
const ELIF = { ...ADMIN, username: 'elif', kisi_izni: true, satinalmaci_adlari: ['EKAYA', 'E.KAYA'] }
const BENIM = 'satinalmaci:EKAYA|E.KAYA'

const FIELDS = {
  fields: [
    { field: 'evrak_tipi', label: 'Sipariş tipi', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 10, total: 10, pct: 100, distinct_values: 3, tur: 'liste' },
    { field: 'satinalmaci', label: 'Satınalmacı', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 10, total: 10, pct: 100, distinct_values: 2, tur: 'liste' },
    { field: 'tutar', label: 'Tutar, TL', group: 'taninan', level: 'kalem', unit: 'kalem', filled: 10, total: 10, pct: 100, distinct_values: 10, tur: 'para' },
  ],
  hidden_empty: [],
}

function sayim(url: URL, ek: Record<string, unknown>) {
  const f = url.searchParams.getAll('f')
  return {
    orders: f.length ? 318 : 2241, base_orders: 2241,
    filters: f.map((x) => ({ field: x.split(/[~:]/)[0], label: x.startsWith('satinalmaci') ? 'Satınalmacı' : 'Sipariş tipi', values: [], value_labels: [], empty: false, text: '', level: 'siparis' })),
    without: [],
    ...(url.searchParams.get('adim') === 'true' ? { adimlar: f.map((x, i) => ({ field: x.split(/[~:]/)[0], orders: i === 0 ? 400 : 318 })) } : {}),
    kalem: 1204, tutar_try: 7_812_000, kur_yok: 0,
    ...ek,
  }
}

function handler(me: Record<string, unknown>, o: { sayi?: Record<string, unknown>; views?: unknown[]; orders?: unknown } = {}): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: me }
      case '/api/filters/fields':
        return { status: 200, body: FIELDS }
      case '/api/filters/values':
        return { status: 200, body: { field: 'evrak_tipi', label: 'Sipariş tipi', level: 'siparis', unit: 'sipariş', total: 10, values: [], empty: { count: 0, share: 0 }, distinct_values: 0, truncated: false, dominant: null } }
      case '/api/filters/count':
        return { status: 200, body: sayim(url, o.sayi ?? {}) }
      case '/api/analytics/monthly-trend':
        return { status: 200, body: [] }
      case '/api/views':
        return { status: 200, body: o.views ?? [] }
      case '/api/orders/':
        if (o.orders) return { status: 200, body: o.orders }
        break
    }
    return happyHandler(url, init)
  }
}

const SISTEM = {
  id: 0, name: 'Benim verilerim', screen: 'ozet', system: true, mine: true, shared: false, owner: null, dropped: 0, warnings: [],
  state: { firma: null, yil: null, f: [BENIM], sekme: null, benim: true },
}
const KENDI = { id: 7, name: 'Yurtdışı', screen: 'ozet', state: { firma: null, yil: 2026, f: ['evrak_tipi:PO002'], sekme: null }, shared: false, owner: 'elif', mine: true, system: false }

async function gorunumMenusu(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole('button', { name: 'Daha fazla' }))
  await user.click(await screen.findByRole('menuitem', { name: /Görünümler/ }))
  return screen.findByRole('dialog', { name: 'Kayıtlı görünümler' })
}

describe('kayıtlı görünüm: sistem satırı "Benim verilerim" (karar 12)', () => {
  it('liste ?sistem=1 ile istenir; sistem satırı ilk, sabit (düzenle/sil yok), kendi görünümünde düzenle/sil var', async () => {
    const user = userEvent.setup()
    // sunucu sırası bozuk gelse de sistem satırı ilk
    const { calls } = mockServer(handler(ELIF, { views: [KENDI, SISTEM] }))
    renderApp('/ozet?evrak=1')
    const menu = await gorunumMenusu(user)
    await waitFor(() => expect(within(menu).getAllByRole('listitem').length).toBe(2))
    const [ilk, ikinci] = within(menu).getAllByRole('listitem')
    expect(ilk!.textContent).toContain('Benim verilerim')
    expect(ilk!.textContent).toContain('sistem · sabit')
    expect(within(ilk!).queryByRole('button', { name: /yeniden adlandır|sil$/ })).toBeNull()
    expect(within(ikinci!).getByRole('button', { name: 'Yurtdışı: sil' })).toBeInTheDocument()
    expect(within(ikinci!).getByRole('button', { name: 'Yurtdışı: yeniden adlandır' })).toBeInTheDocument()
    const istek = calls.find((c) => c.path === '/api/views')
    expect(new URLSearchParams(istek!.search).get('sistem')).toBe('true')
  })

  it('sistem görünümü uygulanınca mevcut çipler kalır, Satınalmacı çipi kendi adlarla gelir; gorunum=0 adrese yazılmaz', async () => {
    const user = userEvent.setup()
    mockServer(handler(ELIF, { views: [SISTEM, KENDI] }))
    renderApp('/ozet?yil=2026&f=evrak_tipi:PO002')
    const menu = await gorunumMenusu(user)
    await user.click(await within(menu).findByRole('button', { name: /Benim verilerim/ }))
    await waitFor(() => expect(adresF()).toEqual([BENIM, 'evrak_tipi:PO002']))
    expect(loc()).toContain('yil=2026')
    expect(loc()).not.toContain('gorunum=')
  })

  it('ad tanımsız: sunucu uyarısı satırda ve uygulanınca bilgi şeridinde; çip eklenmez', async () => {
    const user = userEvent.setup()
    const uyari = 'Profilinizde satınalmacı adı tanımlı değil — yöneticinize iletin'
    mockServer(handler({ ...ELIF, satinalmaci_adlari: [] }, { views: [{ ...SISTEM, state: { ...SISTEM.state, f: [] }, warnings: [uyari] }] }))
    renderApp('/ozet?f=evrak_tipi:PO002')
    const menu = await gorunumMenusu(user)
    const satir = await within(menu).findByRole('button', { name: /Benim verilerim/ })
    expect(satir.textContent).toContain(uyari)
    await user.click(satir)
    await waitFor(() => expect(screen.getByTestId('gorunum-bilgi').textContent).toContain(uyari))
    expect(adresF()).toEqual(['evrak_tipi:PO002'])
  })

  it('parseViews: system işareti okunur, sistem satırı öne alınır', () => {
    const v = parseViews([KENDI, SISTEM])
    expect(v.map((g) => [g.id, g.system])).toEqual([[0, true], [7, false]])
  })
})

describe('Benim verilerim bandı: kalem + TL /api/filters/count yanıtından (karar 8)', () => {
  it('bant sipariş · kalem · TL yazar; huni TEK istekten (adim=1), çip başına istek yok', async () => {
    const { calls } = mockServer(handler(ELIF))
    renderApp(`/ozet?f=${encodeURIComponent(BENIM)}&f=evrak_tipi:PO002`)
    const bant = await screen.findByTestId('kisi-bandi')
    await waitFor(() => expect(bant.textContent).toContain('318 sipariş · 1.204 kalem · 7,8 Mn TL · + 1 çip'))
    const bar = await screen.findByRole('group', { name: 'Genel filtre' })
    await waitFor(() => expect(within(bar).getAllByTestId('cip-sayisi').map((e) => e.textContent)).toEqual(['400', '318']))
    // çubuk: tüm sayım istekleri tam f ile (önek istekleri yok)
    const cubuk = calls.filter((c) => c.path === '/api/filters/count' && new URLSearchParams(c.search).get('adim') === 'true')
    expect(cubuk.length).toBeGreaterThan(0)
    const onekler = calls.filter((c) => c.path === '/api/filters/count' && new URLSearchParams(c.search).getAll('f').length === 1 && new URLSearchParams(c.search).get('f') === BENIM)
    expect(onekler).toEqual([])
  })

  it('tutar_try null → "tutar veri yok" (0 değil); kur_yok > 0 → "kur yok N kalem" notu', async () => {
    mockServer(handler(ELIF, { sayi: { tutar_try: null, kur_yok: 12 } }))
    renderApp(`/ozet?f=${encodeURIComponent(BENIM)}`)
    const bant = await screen.findByTestId('kisi-bandi')
    await waitFor(() => expect(bant.textContent).toContain('318 sipariş · 1.204 kalem · tutar veri yok · kur yok 12 kalem'))
    expect(bant.textContent).not.toMatch(/\b0 TL/)
  })

  it('tutar_bos > 0 → "N kalemde tutar yok" notu (KAPI eki); 0 iken not yok', async () => {
    mockServer(handler(ELIF, { sayi: { tutar_bos: 3 } }))
    renderApp(`/ozet?f=${encodeURIComponent(BENIM)}`)
    const bant = await screen.findByTestId('kisi-bandi')
    await waitFor(() => expect(bant.textContent).toContain('318 sipariş · 1.204 kalem · 7,8 Mn TL · 3 kalemde tutar yok'))
  })

  it('Benim verilerim + başka Satınalmacı süzgeci → 0 kayıtta "kesişim boş" yazar; yalnız benim çipinde yazmaz', async () => {
    mockServer(handler(ELIF, { sayi: { orders: 0 } }))
    renderApp(`/ozet?f=${encodeURIComponent(BENIM)}&f=${encodeURIComponent('satinalmaci~nin:SOZISIK')}`)
    expect((await screen.findByTestId('benim-kesisim')).textContent).toContain('Benim verilerim ile Satınalmacı süzgeci birlikte — kesişim boş')
  })

  it('kesişim notu yok: yalnız Benim verilerim + başka alan, ya da Benim olmadan Satınalmacı süzgeci', async () => {
    for (const f of [[BENIM, 'evrak_tipi:PO002'], ['satinalmaci~nin:SOZISIK', 'evrak_tipi:PO002']]) {
      mockServer(handler(ELIF, { sayi: { orders: 0 } }))
      const { unmount } = renderApp(`/ozet?${f.map((x) => `f=${encodeURIComponent(x)}`).join('&')}`)
      await screen.findByText(/0 kayıt/)
      expect(screen.queryByTestId('benim-kesisim')).toBeNull()
      unmount()
    }
  })

  it('bantMetni: kur_yok 0 iken not yok; kalem alanı yoksa (eski sunucu) kalem yazılmaz', () => {
    const s = parseCount({ orders: 5, base_orders: 9, filters: [], without: [], tutar_try: 1500, kur_yok: 0 })!
    expect(bantMetni(s)).toBe('5 sipariş · 1.500 TL')
  })
})

function siparisYaniti(kalemSuzgeci: boolean) {
  const satir = (id: number, no: string, tutar: number, ek: Record<string, unknown>) => ({
    id, order_no: no, supplier_name: 'Demir A.Ş.', company_code: 'B01', donem_tarihi: '2026-03-01', total_excl_tax: tutar, currency: 'TRY',
    item_count: 5, delivery_statuses: 'OK', invoice_statuses: 'OK', ...ek,
  })
  return {
    total: 2, page: 1, page_size: 50,
    data: [
      satir(1, 'SP-1', 90_000, kalemSuzgeci ? { kalem_eslesen: 2, kalem_toplam: 5, eslesen_tutar: 31_600, eslesen_tutar_try: 31_600, eslesen_kur_yok: 0 } : {}),
      satir(2, 'SP-2', 40_000, kalemSuzgeci ? { kalem_eslesen: 1, kalem_toplam: 1, eslesen_tutar: null, eslesen_tutar_try: null, eslesen_kur_yok: 0 } : {}),
    ],
    basis: {},
    ...(kalemSuzgeci ? { kalem_suzgeci: true } : {}),
  }
}

describe('Siparişler "Eşleşen" sütunu (karar 4)', () => {
  it('kalem süzgecinde "2 / 5" ve tutar yalnız eşleşen kalemlerden; eşleşen tutar yoksa veri yok', async () => {
    mockServer(handler(ADMIN, { orders: siparisYaniti(true) }))
    renderApp('/siparisler?f=tutar~arasinda:10000|50000')
    const tablo = await screen.findByRole('grid', { name: 'Sipariş listesi' })
    expect(await within(tablo).findByRole('columnheader', { name: /Eşleşen/ })).toBeInTheDocument()
    const sp1 = (await within(tablo).findByText('SP-1')).closest('[role="row"]') as HTMLElement
    expect(sp1.textContent).toContain('2 / 5')
    expect(sp1.textContent).toContain('31.600')
    expect(sp1.textContent).not.toContain('90.000')
    const sp2 = within(tablo).getByText('SP-2').closest('[role="row"]') as HTMLElement
    expect(sp2.textContent).toContain('1 / 1')
    expect(sp2.textContent).not.toContain('40.000')
    expect(sp2.textContent).toContain('veri yok')
  })

  it('kalem süzgeci yoksa sütun görünmez, tutar siparişin tamamı', async () => {
    mockServer(handler(ADMIN, { orders: siparisYaniti(false) }))
    renderApp('/siparisler?f=evrak_tipi:PO002')
    const tablo = await screen.findByRole('grid', { name: 'Sipariş listesi' })
    const sp1 = (await within(tablo).findByText('SP-1')).closest('[role="row"]') as HTMLElement
    expect(sp1.textContent).toContain('90.000')
    expect(within(tablo).queryByRole('columnheader', { name: /Eşleşen/ })).toBeNull()
  })
})
