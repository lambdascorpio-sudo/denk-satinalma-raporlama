/**
 * Tur 39 U1 → Tur 48 (Mesaj 37 çatı): tablo denetimleri artık sayfanın araç satırında DEĞİL, tablonun kendi 40 px başlık
 * satırında (çatı): sol sayım + çipler, sağ sabit sıra Görünüm · Filtre ekle · Sütunlar (· Excel). Ayrı kart yok; filtre
 * yokken de çatı tek satır olarak durur. "Görünüm" ve "⋯ Görünümler" tek
 * menü (sil dahil). Özet cümlesinin info simgesi + "Ayrıntı" yalnız Siparişler/Talepler/Tedarikçiler/Teklifler'den kalkar.
 * Veri UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'

const KATALOG = {
  tablo: 'kalemler',
  gruplar: [
    { anahtar: 'siparis', ad: 'Sipariş' },
    { anahtar: 'tutar', ad: 'Tutar ve kur' },
  ],
  sutunlar: [
    { anahtar: 'siparis_no', ad: 'Sipariş No', grup: 'siparis', tur: 'metin', varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false },
    { anahtar: 'siparis_tarihi', ad: 'Sipariş Trh.', grup: 'siparis', tur: 'tarih', varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false },
    { anahtar: 'tutar_try', ad: 'TL karşılığı', grup: 'tutar', tur: 'para', varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false },
  ],
}

const SATIR = { item_id: 1, order_id: 101, order_no: 'UYD-1', supplier_name: 'Uyd Tedarik', siparis_no: 'UYD-1', siparis_tarihi: '2024-12-02', tutar_try: 1000 }

function handler(gorunumler: unknown[] = []): Handler {
  return (url, init) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: ADMIN }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === '/api/tablolar/kalemler/sutunlar') return { status: 200, body: KATALOG }
    if (p === '/api/tablolar/kalemler/degerler') return { status: 200, body: { degerler: [], bos: 0, toplam_farkli: 0, kesik: false } }
    if (p === '/api/orders/items')
      return {
        status: 200,
        body: { total: 1, data: [SATIR], totals: { by_currency: [] }, basis: {}, tablo_ozet: { satir: 1, toplam_satir: 3065, toplam_try: 1000, kural: 'TRY karşılığı', n: 1 } },
      }
    if (p === '/api/views' && init.method === 'GET') return { status: 200, body: url.searchParams.get('screen') === 'tablo-kalemler' ? gorunumler : [] }
    if (p.startsWith('/api/views/') && init.method === 'DELETE') return { status: 200, body: { ok: true } }
    return { status: 200, body: {} }
  }
}

const konum = () => screen.getByTestId('location').textContent ?? ''

describe('tablo çatısı (Mesaj 37): denetimler tablonun kendi başlık satırında', () => {
  it('filtre yokken çatı tek satır: sayım solda; Görünüm · Filtre ekle · Sütunlar sağda sabit sırada; sayfa eylemlerinde yok', async () => {
    mockServer(handler())
    renderApp('/siparisler?gorunum=kalem')
    expect(await screen.findByRole('grid', { name: 'Sipariş kalemleri' })).toBeInTheDocument()
    const eylem = await screen.findByTestId('sayfa-eylemleri')
    expect(within(eylem).queryByRole('group', { name: 'Tablo araçları' })).toBeNull()
    const cati = await screen.findByRole('region', { name: 'Bu tablo' })
    const arac = within(cati).getByRole('group', { name: 'Tablo araçları' })
    const adlar = within(arac)
      .getAllByRole('button')
      .map((b) => b.getAttribute('aria-label') ?? b.textContent?.trim())
    expect(adlar.filter((a) => ['Görünüm', 'Filtre ekle', 'Sütunlar'].includes(a ?? ''))).toEqual(['Görünüm', 'Filtre ekle', 'Sütunlar'])
    expect(within(cati).queryByRole('list', { name: 'Tablo filtreleri' })).toBeNull()
    await waitFor(() => expect(within(cati).getByTestId('tablo-ozet')).toHaveTextContent(/1\s*\/\s*3\.065 satır/))
    // araç satırındaki "+ Filtre ekle" kutusu açılır
    fireEvent.click(within(arac).getByRole('button', { name: 'Filtre ekle' }))
    expect(await screen.findByRole('dialog', { name: 'Filtre ekle' })).toBeInTheDocument()
  })

  it('filtre varken çipler + "N / M satır · toplam" aynı satırda; tek çipte Temizle yok, çipin x’i kaldırır', async () => {
    mockServer(handler())
    renderApp('/siparisler?gorunum=kalem&tf=tutar_try:gt:100')
    const serit = await screen.findByRole('region', { name: 'Bu tablo' })
    expect(within(serit).getByRole('list', { name: 'Tablo filtreleri' })).toHaveTextContent(/TL karşılığı > 100/)
    await waitFor(() => expect(within(serit).getByTestId('tablo-ozet')).toHaveTextContent(/1\s*\/\s*3\.065 satır/))
    // denetimler aynı satırda (ayrı kart / ikinci satır yok)
    expect(within(serit).getByRole('button', { name: 'Sütunlar' })).toBeInTheDocument()
    expect(within(serit).queryByRole('button', { name: 'Tümünü temizle' })).toBeNull()
    fireEvent.click(within(serit).getByRole('button', { name: 'TL karşılığı filtresini kaldır' }))
    await waitFor(() => expect(within(serit).queryByRole('list', { name: 'Tablo filtreleri' })).toBeNull())
    expect(konum()).not.toContain('tf=')
  })
})

describe('tek görünüm menüsü', () => {
  it('"⋯" menüsünde ayrı "Görünümler" yok; sayfa görünümleri Görünüm menüsünde bölüm', async () => {
    mockServer(handler())
    renderApp('/siparisler?gorunum=kalem')
    const eylem = await screen.findByTestId('sayfa-eylemleri')
    const cati = await screen.findByRole('region', { name: 'Bu tablo' })
    fireEvent.click(within(eylem).getByRole('button', { name: 'Daha fazla' }))
    expect(await screen.findByRole('menuitem', { name: /Bağlantıyı kopyala/ })).toBeInTheDocument()
    expect(screen.queryByRole('menuitem', { name: /Görünümler/ })).toBeNull()
    fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' })
    // sayfanın ilk tablosunun görünüm menüsü sayfa görünümlerini kendi menüsünde toplar (Tur 39 davranışı korunur)
    fireEvent.click(within(cati).getByRole('button', { name: 'Görünüm' }))
    const menu = await screen.findByRole('menu', { name: /görünümleri/ })
    expect(within(menu).getByRole('menuitem', { name: 'Bu hali yeni görünüm olarak kaydet' })).toBeInTheDocument()
    expect(within(menu).getByRole('region', { name: 'Sayfa görünümleri · süzgeç' })).toBeInTheDocument()
  })

  it('kendi tablo görünümü menüden silinir (onaylı); paylaşılan silinmez', async () => {
    const g = [
      { id: 5, name: 'Büyük kalemler', screen: 'tablo-kalemler', mine: true, state: { tablo: 'kalemler', tf: ['tutar_try:gt:100'], siralama: null, sutunlar: [], varsayilan: false, yildiz: false } },
      { id: 6, name: 'Ekibin görünümü', screen: 'tablo-kalemler', mine: false, owner: 'ayse', state: { tablo: 'kalemler', tf: [], siralama: null, sutunlar: [], varsayilan: false, yildiz: false } },
    ]
    const { calls } = mockServer(handler(g))
    renderApp('/siparisler?gorunum=kalem')
    const cati = await screen.findByRole('region', { name: 'Bu tablo' })
    fireEvent.click(await within(cati).findByRole('button', { name: 'Görünüm' }))
    const menu = await screen.findByRole('menu', { name: /görünümleri/ })
    await within(menu).findByRole('menuitem', { name: 'Büyük kalemler: sil' })
    expect(within(menu).queryByRole('menuitem', { name: 'Ekibin görünümü: sil' })).toBeNull()
    fireEvent.click(within(menu).getByRole('menuitem', { name: 'Büyük kalemler: sil' }))
    expect(within(menu).getByText(/“Büyük kalemler” silinsin mi\?/)).toBeInTheDocument()
    fireEvent.click(within(menu).getByRole('menuitem', { name: 'Sil' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.path === '/api/views/5')).toBe(true))
  })
})

describe('özet cümlesi: info simgesi yalnız dört ekrandan kalktı', () => {
  it('Talepler: "Talep kuralı" info simgesi yok (kural sunucudan gelse de)', async () => {
    mockServer((url, init) =>
      url.pathname === '/api/talepler/'
        ? { status: 200, body: { total: 0, data: [], basis: { kural: 'UYD TALEP KURALI' } } }
        : handler()(url, init),
    )
    renderApp('/talepler')
    expect(await screen.findByRole('textbox', { name: 'Taleplerde ara' })).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('UYD TALEP KURALI')).toBeNull())
    expect(screen.queryByRole('button', { name: 'Talep kuralı' })).toBeNull()
  })
})
