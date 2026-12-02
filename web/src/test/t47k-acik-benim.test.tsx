/**
 * Tur 47-K — Açık siparişler satınalmacıya özel açılır (karar 2026-10-12): adreste süzgeç yokken varsayılan Benim verilerim
 * (`f=satinalmaci:<adlar>`, Tur 46 süzgeci); kapatılınca `benim=0` (paylaşılan/yenilenen adres kapalı kalır); adı tanımsızda
 * tüm satınalmacılar + tek satır neden. Kuyruk 3 alt sekme çipleri kendi satırında. Siparişler › Gecikmiş bağlantısı tüm
 * süzgeç durumunu (dönem aralığı dahil) taşır. Fixture UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, happyHandler, menudenAl, mockServer, renderApp, type Handler } from './harness'
import { BENIM_KAPALI, varsayilanAdres } from '../pages/AcikSiparislerPage'

/** Mesaj 40 (Tur 52 P1): dört kuyruk sayılı SEKME (eskiden KPI sayacı `kpi-acik-*`) — kimlik `acik-tab-<kuyruk>`. */
const kuyrukSekmesi = (k: string) => document.getElementById(`acik-tab-${k}`) as HTMLElement

const loc = () => screen.getByTestId('location').textContent ?? ''
const adres = () => new URLSearchParams(loc().split('?')[1] ?? '')
const ELIF = { ...ADMIN, role: 'viewer', username: 'elif', kisi_izni: true, satinalmaci_adlari: ['EKAYA', 'E.KAYA'] }
const MUDUR = { ...ADMIN, username: 'mudur', kisi_izni: true, satinalmaci_adlari: [] }
const BENIM = 'satinalmaci:EKAYA|E.KAYA'
const DONEM = 'donem_tarihi~arasinda:2026-01-01|2026-03-31'

const FIELDS = {
  fields: [
    { field: 'evrak_tipi', label: 'Sipariş tipi', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 10, total: 10, pct: 100, distinct_values: 3, tur: 'liste' },
    { field: 'satinalmaci', label: 'Satınalmacı', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 10, total: 10, pct: 100, distinct_values: 2, tur: 'liste' },
    { field: 'donem_tarihi', label: 'Dönem tarihi', group: 'taninan', level: 'siparis', unit: 'sipariş', filled: 10, total: 10, pct: 100, distinct_values: 9, tur: 'tarih' },
  ],
  hidden_empty: [],
}
const OZET = {
  reference_date: '2026-09-30', tanim: 'x', tolerans_pct: 20, yaklasan_gun: 14,
  acik: { toplam_kalem: 100, acik_kalem: 10, hic_gelmedi: 8, eksik: 2, onay_yok: 0, termin_bos: 0 },
  kuyruklar: {
    gelecek: { durum: 'hesaplandi', sayi: 3, tutar_try: 3000, tedarikci: 2 },
    gecikmis: { durum: 'hesaplandi', sayi: 4, tutar_try: 4000, tedarikci: 2 },
    fatura: { durum: 'hesaplandi', sayi: 5, fazla_try: 10, eksik_try: 5, alt: { fiyat: { sayi: 1 }, miktar: { sayi: 2 }, faturasiz: { sayi: 1 }, fiyatsiz: { sayi: 1 } } },
    baglanti: { durum: 'hesaplandi', sayi: 0, acik_kural: 0, kapali_kural: 0, kurallar: {} },
  },
}
const SATIR = {
  item_id: 1, order_id: 1, order_no: 'PO001-26-1', supplier_id: 7, supplier_name: 'Uyd Berk', product_name: 'Uyd Bobin', quantity: 10,
  received_qty: 0, kalan: 10, unit: 'KG', tutar_try: 1000, promised_date: '2026-10-02', gecikme_gun: -2, buyer: 'EKAYA',
}
const LISTE = { durum: 'hesaplandi', toplam: 1, tutar_try: 1000, satirlar: [SATIR], gruplar: [], dayanak: {} }

function handler(me: Record<string, unknown>): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: me }
      case '/api/filters/fields':
        return { status: 200, body: FIELDS }
      case '/api/filters/count':
        return { status: 200, body: { orders: 318, base_orders: 2241, filters: [], without: [], kalem: 1204, tutar_try: 7_812_000, kur_yok: 0 } }
      case '/api/views':
        return { status: 200, body: [] }
      case '/api/acik-siparisler/':
        return { status: 200, body: OZET }
      case '/api/acik-siparisler/liste':
        return { status: 200, body: LISTE }
      case '/api/orders/':
        return { status: 200, body: { total: 0, page: 1, page_size: 1, data: [], basis: { suzgecler: {} }, ozet: { siparis: 0, kalem: 0, aylik: [] } } }
    }
    return happyHandler(url, init)
  }
}

const acikCagrilari = (calls: { path: string; search: string }[]) => calls.filter((c) => c.path.startsWith('/api/acik-siparisler/'))

describe('Tur 47-K — varsayılan Benim verilerim', () => {
  it('adı tanımlı satınalmacı süzgeçsiz adresle açınca Benim süzgeci yazılır; sayaç + liste + Excel aynı süzgeçle, süzgeçsiz istek HİÇ atılmaz', async () => {
    const { calls } = mockServer(handler(ELIF))
    renderApp('/acik-siparisler?firma=3')
    await waitFor(() => expect(adres().getAll('f')).toEqual([BENIM]))
    expect(adres().get('firma')).toBe('3')
    await waitFor(() => expect(kuyrukSekmesi('gelecek')).toHaveTextContent('3'))
    const acik = acikCagrilari(calls)
    expect(acik.some((c) => c.path === '/api/acik-siparisler/')).toBe(true)
    expect(acik.some((c) => c.path === '/api/acik-siparisler/liste')).toBe(true)
    for (const c of acik) expect(new URLSearchParams(c.search).getAll('f')).toEqual([BENIM])
    const excel = await waitFor(() => menudenAl('acik-excel'))
    expect(new URL(excel.getAttribute('data-url') ?? '', 'http://x').searchParams.getAll('f')).toEqual([BENIM])
    expect(screen.queryByTestId('acik-benim-tanimsiz')).toBeNull()
  })

  it('kapatınca benim=0 yazılır ve süzgeç geri gelmez', async () => {
    const user = userEvent.setup()
    mockServer(handler(ELIF))
    renderApp('/acik-siparisler')
    await waitFor(() => expect(adres().getAll('f')).toEqual([BENIM]))
    const bant = await screen.findByTestId('kisi-bandi')
    await user.click(within(bant).getByRole('button', { name: 'Benim verilerim: Kapat' }))
    await waitFor(() => expect(adres().get(BENIM_KAPALI)).toBe('0'))
    expect(adres().getAll('f')).toEqual([])
    await new Promise((r) => setTimeout(r, 50))
    expect(adres().getAll('f')).toEqual([])
    expect(adres().get(BENIM_KAPALI)).toBe('0')
  })

  it('benim=0 adresi (paylaşılan/yenilenen) kapalı açılır: süzgeç yazılmaz, istekler süzgeçsiz', async () => {
    const { calls } = mockServer(handler(ELIF))
    renderApp(`/acik-siparisler?${BENIM_KAPALI}=0`)
    await waitFor(() => expect(kuyrukSekmesi('gelecek')).toHaveTextContent('3'))
    expect(adres().getAll('f')).toEqual([])
    expect(acikCagrilari(calls).length).toBeGreaterThan(0)
    for (const c of acikCagrilari(calls)) expect(new URLSearchParams(c.search).getAll('f')).toEqual([])
  })

  it('başka süzgeç taşıyan adres: varsayılan eklenmez', async () => {
    mockServer(handler(ELIF))
    renderApp('/acik-siparisler?f=evrak_tipi%3APO001')
    await waitFor(() => expect(kuyrukSekmesi('gelecek')).toHaveTextContent('3'))
    expect(adres().getAll('f')).toEqual(['evrak_tipi:PO001'])
  })

  it('adı tanımsız (yönetici/müdür): tüm satınalmacılar + tek satır neden + Ayarlar › Kullanıcılar bağlantısı; süzgeç yazılmaz', async () => {
    mockServer(handler(MUDUR))
    renderApp('/acik-siparisler')
    // Tur 63-B: kendi satırı yerine tanım satırında kısa not + (i); neden ve bağlantı (i) içinde
    const not = await screen.findByTestId('acik-benim-tanimsiz')
    expect(not).toHaveTextContent('Tüm satınalmacılar')
    expect(not).not.toHaveTextContent('tanımlı değil')
    await userEvent.setup().click(within(not).getByRole('button', { name: 'Tüm satınalmacılar: açıklama' }))
    const bilgi = await screen.findByTestId('acik-benim-tanimsiz-bilgi')
    expect(bilgi).toHaveTextContent('Satınalmacı adınız tanımlı değil — tüm satınalmacılar gösteriliyor')
    expect(within(bilgi).getByRole('link', { name: 'Ayarlar › Kullanıcılar' }).getAttribute('href')).toContain('/ayarlar/erisim/kullanicilar')
    expect(adres().getAll('f')).toEqual([])
  })

  it('varsayilanAdres: ilk açılış ekler · ekran içinde boşalınca işaretler · süzgeç varken işaret silinir · adsızda hiçbir şey', () => {
    const ad = ['EKAYA', 'E.KAYA']
    expect(varsayilanAdres(new URLSearchParams('firma=3'), ad, true)?.getAll('f')).toEqual([BENIM])
    expect(varsayilanAdres(new URLSearchParams('firma=3'), ad, false)?.toString()).toBe('firma=3&benim=0')
    expect(varsayilanAdres(new URLSearchParams('benim=0'), ad, true)).toBeNull()
    expect(varsayilanAdres(new URLSearchParams('f=evrak_tipi%3APO001'), ad, true)).toBeNull()
    expect(varsayilanAdres(new URLSearchParams('f=evrak_tipi%3APO001&benim=0'), ad, false)?.toString()).toBe('f=evrak_tipi%3APO001')
    expect(varsayilanAdres(new URLSearchParams(''), [], true)).toBeNull()
  })
})

describe('Tur 47-K — yerleşim ve bağlantı', () => {
  it('kuyruk 3 fatura alt sekme çipleri sayfa satırında değil kendi satırında (tanım satırıyla çakışmaz)', async () => {
    mockServer(handler(ADMIN))
    renderApp('/acik-siparisler?kuyruk=fatura')
    const satir = await screen.findByTestId('acik-alt-satiri')
    expect(within(satir).getByRole('tablist', { name: 'Fatura sapması türü' })).toBeInTheDocument()
    expect(within(screen.getByTestId('sayfa-eylemleri')).queryByRole('tablist', { name: 'Fatura sapması türü' })).toBeNull()
  })

  it("Siparişler › Gecikmiş: firma · yıl · dönem aralığı ve diğer tüm süzgeçler taşınır; Siparişler'e özel tablo durumu düşer", async () => {
    const user = userEvent.setup()
    mockServer(handler(ADMIN))
    const q = new URLSearchParams([['firma', '4'], ['yil', '2026'], ['f', DONEM], ['f', 'evrak_tipi:PO001'], ['f', 'satinalmaci~bos:'], ['ara', 'vida']])
    renderApp(`/siparisler?${q.toString()}`)
    await waitFor(() => expect(screen.getByTestId('kpi-gecikmis').tagName).toBe('BUTTON'))
    await user.click(screen.getByTestId('kpi-gecikmis'))
    await waitFor(() => expect(loc().startsWith('/acik-siparisler?')).toBe(true))
    const a = adres()
    expect(a.get('firma')).toBe('4')
    expect(a.get('yil')).toBe('2026')
    expect(a.getAll('f')).toEqual([DONEM, 'evrak_tipi:PO001', 'satinalmaci~bos:'])
    expect(a.get('kuyruk')).toBe('gecikmis')
    expect(a.has('ara')).toBe(false)
  })

  it('eski Siparişler ?sekme=gecikmis adresi dönem aralığını da korur', async () => {
    mockServer(handler(ADMIN))
    renderApp(`/siparisler?${new URLSearchParams([['yil', '2026'], ['f', DONEM], ['sekme', 'gecikmis']]).toString()}`)
    await waitFor(() => expect(loc().startsWith('/acik-siparisler?')).toBe(true))
    expect(adres().getAll('f')).toEqual([DONEM])
    expect(adres().get('yil')).toBe('2026')
  })
})

describe('Tur 47-O — kişi izni olmayan satınalmacı: Benim süzgeci API’ye GERÇEKTEN gider', () => {
  // Sunucu izinsiz kullanıcıya Satınalmacı alanını alan listesinde vermez; kendi adıyla süzgeç yine de uygulanmalı
  // (yoksa çip görünür ama istekler süzgeçsiz gider — sessiz "süzülmedi").
  const IZINSIZ = { ...ELIF, kisi_izni: false }
  const ALANSIZ = { ...FIELDS, fields: FIELDS.fields.filter((f) => f.field !== 'satinalmaci') }
  function izinsizHandler(): Handler {
    const h = handler(IZINSIZ)
    return (url, init) => (url.pathname === '/api/filters/fields' ? { status: 200, body: ALANSIZ } : h(url, init))
  }

  it('kendi adlarıyla süzgeç alan listesinde olmasa da tüm Açık siparişler isteklerine gider', async () => {
    const { calls } = mockServer(izinsizHandler())
    renderApp('/acik-siparisler')
    await waitFor(() => expect(adres().getAll('f')).toEqual([BENIM]))
    await waitFor(() => expect(kuyrukSekmesi('gelecek')).toHaveTextContent('3'))
    await waitFor(() => expect(acikCagrilari(calls).some((c) => new URLSearchParams(c.search).getAll('f').includes(BENIM))).toBe(true))
    const sonOzet = acikCagrilari(calls).filter((c) => c.path === '/api/acik-siparisler/').at(-1)
    expect(new URLSearchParams(sonOzet?.search ?? '').getAll('f')).toEqual([BENIM])
  })

  it('başka adla satınalmacı süzgeci izinsiz kullanıcıda uygulanmaz (API’ye gitmez)', async () => {
    const { calls } = mockServer(izinsizHandler())
    renderApp('/acik-siparisler?f=satinalmaci%3AVELI')
    await waitFor(() => expect(kuyrukSekmesi('gelecek')).toHaveTextContent('3'))
    // alan listesi gelmeden önceki ilk istek süzgeci taşıyabilir (sunucu 403 ile reddeder — pytest t47l); liste gelince
    // istemci de uygulamaz: son özet isteği başka adı TAŞIMAZ
    await waitFor(() => {
      const son = acikCagrilari(calls).filter((c) => c.path === '/api/acik-siparisler/').at(-1)
      expect(new URLSearchParams(son?.search ?? '').getAll('f')).not.toContain('satinalmaci:VELI')
    })
  })
})
