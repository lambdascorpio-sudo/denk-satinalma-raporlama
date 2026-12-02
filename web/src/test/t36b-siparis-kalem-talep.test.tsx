import { describe, expect, it } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, KPIS, mockServer, renderApp } from './harness'
import { yonetici } from '../drawer/cekmeceYoneticisi'
import { TUR_SIMGE } from '../drawer/DrawerBody'
import { Icon } from '../ui'

/**
 * Tur 36-B — Mesaj 25 r2: sipariş (Özet · Kalemler · Süreç · Teklifler · Tedarikçi geçmişi), kalem (Özet · Son alım ·
 * Teslimatlar · Aynı ürünün alımları), talep (Özet · Kalemler · Teklifler · Siparişler · Onay akışı) sekmeleri ve
 * Varlık bağlantıları. Fixture UYDURMA.
 */
type Res = { status: number; body?: unknown }
const ok = (body: unknown): Res => ({ status: 200, body })
const loc = () => decodeURIComponent(screen.getByTestId('location').textContent ?? '')

const SIPARIS = {
  order: {
    id: 123,
    order_no: 'PO-DENEME-1',
    supplier_id: 45,
    supplier_name: 'Ted Deneme',
    company_id: 3,
    company_name: 'Deneme Firma',
    approval_date: '2026-03-01',
    order_date: '2026-02-27',
    currency: 'TRY',
    talep_nolari: ['T-DEN-1', 'T-DEN-2'],
    talepler: [{ talep_no: 'T-DEN-1', id: 88, kalem_nolari: ['T-DEN-1'] }],
  },
  items: [
    { id: 901, product_id: 77, product_name: 'Deneme vida', quantity: 10, unit: 'AD', unit_price: 5, amount_excl_tax: 50, delivery_status: 'OK', invoice_status: 'Hiç', req_no: 'T-DEN-1', stock_entry_date: '2026-03-05', received_qty: 8, waybill_no: 'IRS-1' },
  ],
  basis: { reference_date: '2026-07-17' },
}
const GECMIS_TOPLAM = 30
const gecmis = (i: number) => ({ id: 200 + i, order_no: `PO-ESKI-${i}`, donem_tarihi: '2025-01-01', total_spend: 1000 + i, ana_urun: `Eski ürün ${i}` })
const SUREC = {
  linked_requisitions: [{ req_id: 88, req_no: 'T-DEN-1', request_date: '2026-02-01' }],
  actual_quotes: [{ id: 1, supplier_id: 46, supplier_name: 'Rakip Deneme', product_id: 77, product_name: 'Deneme vida', price: 4, currency: 'TRY', quote_date: '2026-02-01' }],
  rfq_comparison: [{ id: 124, order_no: 'PO-AYNI-RFQ', supplier_name: 'Rakip Deneme', donem_tarihi: '2026-03-02', total_spend: 40 }],
  items_timeline: [],
  supplier_history: [1, 2, 3, 4, 5].map(gecmis),
  supplier_history_total: GECMIS_TOPLAM,
  benchmarks: {},
  order_scorecard: { order: { avg_req_to_order_days: 26 }, supplier: { avg_req_to_order_days: 12 }, global: { avg_req_to_order_days: 14 } },
  talep_siparis_olagan: { gun: 26, medyan: 12, kayit: 5, kapsam: 'tedarikci_kategori', esik_kat: 1.5, settings_key: 'surec_olagan_esik_kat', ton: 'dikkat', kural: 'Olağan = medyan' },
  basis: {},
}
const TALEP = {
  talep: { id: 88, talep_no: 'T-DEN-1', firma: { id: 3, kod: 'DF', ad: 'Deneme Firma' }, talep_tarihi: '2026-02-01', talep_eden: 'Uyd Talepci', talep_eden_kisi_id: 'abc123', talep_tipi: null, departman: 'Uretim', ihtiyac_tarihi: null, masraf_yeri: null },
  eksik_alanlar: ['talep_tipi', 'ihtiyac_tarihi', 'masraf_yeri'],
  durum: { deger: null, neden: 'Talep durumu içeri aktarılmıyor' },
  kalemler: [
    { anahtar: 'k1', urun_id: 77, urun_adi: 'Deneme vida', miktar: 10, birim: 'AD' },
    { anahtar: 'k2', urun_id: 78, urun_adi: 'Deneme somun', miktar: 5, birim: 'AD' },
  ],
  teklif_gruplari: [
    { kalem_anahtar: 'k1', teklifler: [{ id: 1, tedarikci_id: 45, tedarikci: 'Ted Deneme', fiyat: 5, para_birimi: 'TRY', tarih: '2026-02-10', secilen: true }] },
    { kalem_anahtar: 'k2', teklifler: [] },
  ],
  siparis_gruplari: [
    { kalem_anahtar: 'k1', siparisler: [{ siparis_id: 123, siparis_no: 'PO-DENEME-1', siparis_kalem_id: 901, tedarikci_id: 45, tedarikci: 'Ted Deneme', tarih: '2026-02-27', tutar_tl: 50, kur_yok: false, talepten_gun: 26 }] },
    { kalem_anahtar: 'k2', siparisler: [] },
  ],
  ozet: { kalem: 2, teklif: 1, siparis: 1, talepten_siparise_gun: 26, onay_gun: null },
  onay_akisi: { durum: 'veri_yok', neden: 'Onay bilgisi içeri aktarılmamış', kademeler: [] },
}
const DAGILIM = {
  durum: 'hesaplandi',
  para_birimi: 'TRY',
  birim: 'AD',
  fiyat: 5,
  medyan: 4.5,
  q1: 4,
  q3: 5,
  n: 4,
  noktalar: [
    { kalem_id: 1, fiyat: 4, tarih: '2025-01-01', tedarikci: 'A' },
    { kalem_id: 2, fiyat: 4.4, tarih: '2025-06-01', tedarikci: 'B' },
    { kalem_id: 3, fiyat: 4.5, tarih: '2025-09-01', tedarikci: 'A' },
    { kalem_id: 901, fiyat: 5, tarih: '2026-02-27', tedarikci: 'Ted Deneme', bu: true },
  ],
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
      case '/api/orders/123':
        return ok(SIPARIS)
      case '/api/orders/123/process':
        return ok(SUREC)
      case '/api/orders/123/tedarikci-gecmisi': {
        const limit = Number(url.searchParams.get('limit'))
        const offset = Number(url.searchParams.get('offset'))
        return ok({ data: Array.from({ length: GECMIS_TOPLAM }, (_, i) => gecmis(i)).slice(offset, offset + limit), total: GECMIS_TOPLAM })
      }
      case '/api/orders/123/onay-akisi':
        return ok({ durum: 'bos', kademeler: [], ayristirilamadi: 0, bekleyen: 0, uzun_bekleme_esik_gun: 5, tanim: '' })
      case '/api/orders/123/teklif-karsilastirma':
        return ok({ kalemler: [], tedarikciler: [] })
      case '/api/talepler/88':
        return ok(TALEP)
      case '/api/icgoru/kalem/901':
        return ok({ rows: [], basis: { order_id: 123 } })
      case '/api/icgoru/kalem/901/fiyat-dagilimi':
        return ok(DAGILIM)
      case '/api/icgoru/siparis/123':
        return ok({ rows: [] })
      case '/api/analytics/product/77/siparisler':
        return ok({ data: [{ id: 300, item_id: 3001, order_no: 'PO-URUN-1', supplier_id: 46, supplier_name: 'Rakip Deneme', donem_tarihi: '2025-05-01', unit_price: 4.2, currency: 'TRY' }], total: 1 })
      default:
        return undefined
    }
  }
}

describe('T36B sipariş çekmecesi (Mesaj 25 r2)', () => {
  it('beş sekme: Özet · Kalemler · Süreç · Teklifler · Tedarikçi geçmişi (rozet 30)', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=siparis:123')
    const tabs = await screen.findByRole('tablist', { name: 'Çekmece sekmeleri' })
    await waitFor(() => expect(within(tabs).getByRole('tab', { name: /Tedarikçi geçmişi/ })).toHaveTextContent('30'))
    const adlar = within(tabs)
      .getAllByRole('tab')
      .map((t) => t.textContent ?? '')
    expect(adlar.map((a) => a.replace(/\d+/g, '').trim())).toEqual(['Özet', 'Kalemler', 'Süreç', 'Teklifler', 'Tedarikçi geçmişi'])
  })

  it('Özet: olağanı aşan talep → sipariş dikkat işaretli; talep no bağlantısı talep çekmecesini açar, kaydı olmayan düz', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=siparis:123')
    const cumle = await screen.findByTestId('olagan-cumle')
    expect(cumle).toHaveAttribute('data-ton', 'dikkat')
    expect(cumle).toHaveTextContent('26 gün')
    expect(cumle).toHaveTextContent('olağan 12,0 gün')
    expect(cumle).toHaveTextContent('1,5 katından uzun')
    const nolar = screen.getByTestId('talep-nolari')
    expect(within(nolar).queryByRole('button', { name: 'T-DEN-2' })).toBeNull()
    expect(nolar).toHaveTextContent('T-DEN-2')
    fireEvent.click(within(nolar).getByRole('button', { name: 'T-DEN-1' }))
    await waitFor(() => expect(loc()).toContain('cekmece=talep:88'))
  })

  it('Kalemler: üç yönlü eşleşme satırındaki kalem → kalem çekmecesi', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=siparis:123:kalemler')
    const grid = await screen.findByRole('grid', { name: 'Üç yönlü eşleşme' })
    fireEvent.click(within(grid).getByRole('button', { name: 'Deneme vida' }))
    await waitFor(() => expect(loc()).toContain('cekmece=kalem:901'))
  })

  it('Süreç: bağlı talep → talep çekmecesi; eski "karne" derin bağlantısı Süreç açar', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=siparis:123:karne')
    const p = await screen.findByTestId('surec-talepler')
    expect(screen.getByRole('grid', { name: 'Sipariş düzeyi süreler' })).toBeInTheDocument()
    fireEvent.click(within(p).getByRole('button', { name: 'T-DEN-1' }))
    await waitFor(() => expect(loc()).toContain('cekmece=talep:88'))
  })

  it('Teklifler: aynı teklif no’lu sipariş → sipariş çekmecesi', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=siparis:123:teklifler')
    const grid = await screen.findByRole('grid', { name: 'Aynı teklif no’lu siparişler' })
    fireEvent.click(within(grid).getByRole('button', { name: 'PO-AYNI-RFQ' }))
    await waitFor(() => expect(loc()).toContain('cekmece=siparis:124'))
  })

  it('Tedarikçi geçmişi: "20 / 30" gerçek toplam (sayfalı uç), satır bağlantısı → sipariş', async () => {
    const calls: string[] = []
    mockServer(handler(calls))
    renderApp('/ozet?cekmece=siparis:123:gecmis')
    const grid = await screen.findByRole('grid', { name: 'Tedarikçi geçmişi' })
    await waitFor(() => expect(calls.some((c) => c.startsWith('/api/orders/123/tedarikci-gecmisi') && c.includes('limit=20'))).toBe(true))
    expect(screen.getByText(/\/\s*30/)).toBeInTheDocument()
    fireEvent.click(within(grid).getByRole('button', { name: 'PO-ESKI-0' }))
    await waitFor(() => expect(loc()).toContain('cekmece=siparis:200'))
  })
})

describe('T36B kalem çekmecesi', () => {
  it('dört sekme; Özet üst şerit + dağılım; talep no → talep çekmecesi', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=kalem:901')
    const tabs = await screen.findByRole('tablist', { name: 'Çekmece sekmeleri' })
    expect(
      within(tabs)
        .getAllByRole('tab')
        .map((t) => (t.textContent ?? '').replace(/\d+/g, '').trim()),
    ).toEqual(['Özet', 'Son alım', 'Teslimatlar', 'Aynı ürünün alımları'])
    const serit = await screen.findByLabelText('Kalem özeti')
    fireEvent.click(await within(serit).findByRole('button', { name: 'T-DEN-1' }))
    await waitFor(() => expect(loc()).toContain('cekmece=talep:88'))
  })

  it('Son alım: son alımlardaki değişim çubukları (DeltaBars)', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=kalem:901:sonalim')
    expect(await screen.findByRole('img', { name: 'Son alımlarda birim fiyat değişimi' })).toBeInTheDocument()
  })

  it('Teslimatlar: stok girişi satırı (miktar, irsaliye)', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=kalem:901:teslimatlar')
    const grid = await screen.findByRole('grid', { name: 'Teslimatlar' })
    expect(grid).toHaveTextContent('IRS-1')
  })

  it('Aynı ürünün alımları: sipariş ve tedarikçi bağlantıları', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=kalem:901:alimlar')
    const grid = await screen.findByRole('grid', { name: 'Aynı ürünün alımları' })
    fireEvent.click(within(grid).getByRole('button', { name: 'Rakip Deneme' }))
    await waitFor(() => expect(loc()).toContain('cekmece=tedarikci:46'))
  })

  it('Tur 37-C: "Tümünü göster" çekmecenin kapsamını taşır (yil=2023, firma yok), sayfanın f/yıl/firmasını değil', async () => {
    mockServer(handler([]))
    yonetici.temizle()
    yonetici.ac('kalem:901', { yil: 2023, firma: null }, null, ['kalem:901'])
    try {
      renderApp('/ozet?yil=2024&firma=3&f=evrak_tipi:PO002&cekmece=kalem:901:alimlar')
      fireEvent.click(await screen.findByRole('button', { name: /Tümünü göster/ }))
      await waitFor(() => expect(loc()).toMatch(/^\/siparisler\?/))
      const q = new URLSearchParams(loc().split('?')[1])
      expect(q.get('urun')).toBe('77')
      expect(q.get('yil')).toBe('2023')
      expect(q.has('firma')).toBe(false)
      expect(q.has('f')).toBe(false)
    } finally {
      yonetici.temizle()
    }
  })
})

describe('Tur 37-C: talep simgesi file-text (tasarım mesaj25)', () => {
  it('tür simgesi file-text; ui setinde Lucide file-text (5 yol) kayıtlı', () => {
    expect(TUR_SIMGE.talep).toBe('file-text')
    const { container } = render(<Icon name="file-text" />)
    expect(container.querySelectorAll('svg path')).toHaveLength(5)
  })
})

describe('T36B talep çekmecesi', () => {
  it('başlık "Talep T-DEN-1", dört sekme (onay verisi yok → Onay akışı gizli), Özet durum ve onay veri yok, eksik alan sayısı', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=talep:88')
    const tabs = await screen.findByRole('tablist', { name: 'Çekmece sekmeleri' })
    await waitFor(() =>
      expect(
        within(tabs)
          .getAllByRole('tab')
          .map((t) => (t.textContent ?? '').replace(/\d+/g, '').trim()),
      ).toEqual(['Özet', 'Kalemler', 'Teklifler', 'Siparişler']),
    )
    expect((await screen.findAllByText('Talep T-DEN-1')).length).toBeGreaterThan(0)
    // Tur 94-E Z: içeri aktarılmamış dört alan (Durum, İhtiyaç tarihi, Masraf yeri, Onay) satır/kutu değil, listede;
    // aktarılan ama bu talepte boş "Talep tipi" satırında veri yok kalır, listeye girmez
    const eksik = await screen.findByTestId('talep-eksik')
    expect(eksik).toHaveTextContent('4 alan talep raporunda yok')
    const ozet = screen.getByLabelText('Talep özeti')
    expect(ozet).not.toHaveTextContent(/Onay|Durum/)
    const kv = screen.getByTestId('talep-bilgileri')
    expect(kv).not.toHaveTextContent(/Durum|İhtiyaç tarihi|Masraf yeri/)
    expect((within(kv).getByText('Talep tipi').nextElementSibling as HTMLElement).textContent).toBe('veri yok')
    expect(screen.getByTestId('talep-surec')).toHaveTextContent('26 gün')
  })

  it('Tur 94-E Z: sunucu durum, ihtiyaç tarihi, masraf yeri, onay zinciri gönderirse kutu/satır görünür, liste yok', async () => {
    const talep = {
      ...TALEP,
      talep: { ...TALEP.talep, talep_tipi: 'Stok', ihtiyac_tarihi: '2026-03-01', masraf_yeri: 'MM-01 Üretim' },
      eksik_alanlar: [],
      durum: { deger: 'Onaylandı', neden: null },
      onay_akisi: { durum: 'tam', neden: null, kademeler: [] },
    }
    mockServer(yama((u) => (u.pathname === '/api/talepler/88' ? ok(talep) : undefined)))
    renderApp('/ozet?cekmece=talep:88')
    const kv = await screen.findByTestId('talep-bilgileri')
    expect((within(kv).getByText('İhtiyaç tarihi').nextElementSibling as HTMLElement).textContent).toBe('01.03.2026')
    expect((within(kv).getByText('Masraf yeri').nextElementSibling as HTMLElement).textContent).toBe('MM-01 Üretim')
    const ozet = screen.getByLabelText('Talep özeti')
    expect(ozet).toHaveTextContent('Onaylandı')
    expect(within(ozet).getByText('Onay')).toBeInTheDocument()
    expect(within(ozet).getByText('Durum')).toBeInTheDocument()
    expect(screen.queryByTestId('talep-eksik')).not.toBeInTheDocument()
  })

  it('Siparişler: kalem başlığıyla gruplu, siparişsiz kalem de görünür; sipariş no → sipariş çekmecesi', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=talep:88:siparisler')
    const blok = await screen.findByTestId('talep-siparisler')
    expect(within(blok).getByText('Deneme somun')).toBeInTheDocument()
    expect(blok).toHaveTextContent('sipariş yok')
    fireEvent.click(within(blok).getByRole('button', { name: 'PO-DENEME-1' }))
    await waitFor(() => expect(loc()).toContain('cekmece=siparis:123'))
  })

  it('Teklifler: seçilen işaretli; tedarikçi → tedarikçi çekmecesi', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=talep:88:teklifler')
    const blok = await screen.findByTestId('talep-teklifler')
    expect(blok).toHaveTextContent('seçilen')
    expect(blok).toHaveTextContent('teklif yok')
    fireEvent.click(within(blok).getByRole('button', { name: 'Ted Deneme' }))
    await waitFor(() => expect(loc()).toContain('cekmece=tedarikci:45'))
  })

  it('Tur 94-E: onay verisi yokken Onay akışı derin bağlantısı Özet açar, sahte adım yok', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=talep:88:onay')
    expect(await screen.findByTestId('talep-surec')).toHaveTextContent('26 gün')
    expect(screen.queryByText('Bu talep için onay bilgisi içeri aktarılmamış')).not.toBeInTheDocument()
    const tabs = screen.getByRole('tablist', { name: 'Çekmece sekmeleri' })
    expect(within(tabs).queryByRole('tab', { name: /Onay akışı/ })).not.toBeInTheDocument()
  })

  it('Tur 94-E: sunucu onay zinciri gönderirse Onay akışı sekmesi görünür', async () => {
    const talep = { ...TALEP, onay_akisi: { durum: 'tam', neden: null, kademeler: [] } }
    mockServer(yama((u) => (u.pathname === '/api/talepler/88' ? ok(talep) : undefined)))
    renderApp('/ozet?cekmece=talep:88')
    const tabs = await screen.findByRole('tablist', { name: 'Çekmece sekmeleri' })
    await waitFor(() => expect(within(tabs).getByRole('tab', { name: /Onay akışı/ })).toBeInTheDocument())
  })

  it('görünmeyen talep (404): "bulunamadı ya da görme yetkiniz yok"', async () => {
    mockServer((url) => (url.pathname === '/api/talepler/99' ? { status: 404, body: { detail: 'Talep bulunamadı' } } : handler([])(url)))
    renderApp('/ozet?cekmece=talep:99')
    expect(await screen.findByText('Talep bulunamadı ya da görme yetkiniz yok')).toBeInTheDocument()
  })
})

/**
 * Tur 36-B2 — DENETIM-36B düzeltmeleri: talep no eşlemesi sunucunun numara anahtarıyla (ORTA-2) · negatif süre ekranda
 * asla "−N gün" değil "tutarsız tarih" (ORTA-1) · sipariş tarihi yoksa onay tarihinden ve söylenir (Ş2) · kişi bağlantısı
 * izin + Ekip ekranı birden (Ş3) · Tedarikçi geçmişi TL etiketi + tedarikçinin siparişleri (t35d iddiaları, r2 yerleşimi).
 */
const yama = (degis: (u: URL) => Res | undefined) => (url: URL) => degis(url) ?? handler([])(url)
const SIFIRLI = {
  ...SIPARIS,
  order: { ...SIPARIS.order, talep_nolari: ['00777'], talepler: [{ talep_no: '777', id: 88, kalem_nolari: ['00777'] }] },
  items: [{ ...SIPARIS.items[0], req_no: '00777' }],
}

describe('T36B2 denetim düzeltmeleri', () => {
  it('ORTA-2: kalemde "00777", talep "777" → sipariş Özet ve kalem çekmecesinde bağlantı sunucu bağından', async () => {
    mockServer(yama((u) => (u.pathname === '/api/orders/123' ? ok(SIFIRLI) : undefined)))
    renderApp('/ozet?cekmece=siparis:123')
    fireEvent.click(await within(await screen.findByTestId('talep-nolari')).findByRole('button', { name: '00777' }))
    await waitFor(() => expect(loc()).toContain('cekmece=talep:88'))
  })

  it('ORTA-2: kalem çekmecesi talep no "00777" → talep 88', async () => {
    mockServer(yama((u) => (u.pathname === '/api/orders/123' ? ok(SIFIRLI) : undefined)))
    renderApp('/ozet?cekmece=kalem:901')
    const serit = await screen.findByLabelText('Kalem özeti')
    fireEvent.click(await within(serit).findByRole('button', { name: '00777' }))
    await waitFor(() => expect(loc()).toContain('cekmece=talep:88'))
  })

  it('ORTA-1: negatif talep → sipariş günü "tutarsız tarih" (talep Siparişler + sipariş Özet), "−9 gün" asla', async () => {
    const talep = {
      ...TALEP,
      siparis_gruplari: [
        { kalem_anahtar: 'k1', siparisler: [{ siparis_id: 123, siparis_no: 'PO-DENEME-1', siparis_kalem_id: 901, tedarikci_id: 45, tedarikci: 'Ted Deneme', tarih: '2026-02-27', tutar_tl: 50, kur_yok: false, talepten_gun: null, tutarsiz_tarih: true }] },
        { kalem_anahtar: 'k2', siparisler: [{ siparis_id: 124, siparis_no: 'PO-ESKI-SUNUCU', tedarikci_id: 45, tedarikci: 'Ted Deneme', tarih: '2026-02-01', tutar_tl: 1, kur_yok: false, talepten_gun: -9 }] },
      ],
      ozet: { ...TALEP.ozet, talepten_siparise_gun: null, tutarsiz_tarih: 1 },
    }
    const surec = { ...SUREC, talep_siparis_olagan: { ...SUREC.talep_siparis_olagan, gun: -9, ton: 'notr' } }
    mockServer(yama((u) => (u.pathname === '/api/talepler/88' ? ok(talep) : u.pathname === '/api/orders/123/process' ? ok(surec) : undefined)))
    renderApp('/ozet?cekmece=talep:88:siparisler')
    const blok = await screen.findByTestId('talep-siparisler')
    await waitFor(() => expect(within(blok).getAllByText('tutarsız tarih').length).toBe(2))
    expect(blok.textContent).not.toMatch(/[-−]\s?9/)
    expect(blok).toHaveTextContent('tutarsız tarih 1 (hesap dışı)')
    cleanup()
    renderApp('/ozet?cekmece=siparis:123')
    const cumle = await screen.findByTestId('olagan-cumle')
    expect(cumle).toHaveTextContent('Talepten siparişe tutarsız tarih')
    expect(cumle.textContent).not.toMatch(/[-−]\s?9/)
    expect(screen.getByLabelText('Sipariş özeti').textContent ?? '').not.toMatch(/[-−]\s?9/)
  })

  it('Ş2: sipariş tarihi yoksa onay tarihinden — sipariş Özet cümlesi ve talep Özet şeridi söyler', async () => {
    const surec = { ...SUREC, talep_siparis_olagan: { ...SUREC.talep_siparis_olagan, gun_tarihi: 'onay_tarihi' } }
    const talep = { ...TALEP, ozet: { ...TALEP.ozet, talepten_siparise_tarih: 'onay_tarihi' } }
    mockServer(yama((u) => (u.pathname === '/api/orders/123/process' ? ok(surec) : u.pathname === '/api/talepler/88' ? ok(talep) : undefined)))
    renderApp('/ozet?cekmece=siparis:123')
    expect(await screen.findByTestId('olagan-cumle')).toHaveTextContent('26 gün (sipariş tarihi yok: onay tarihinden)')
    cleanup()
    renderApp('/ozet?cekmece=talep:88')
    expect(await screen.findByLabelText('Talep özeti')).toHaveTextContent('ilk sipariş · onay tarihinden')
  })

  it('Ş3: kişi izni var ama Ekip ekranı kapalı → talep eden düz metin; ikisi birden açıkken bağlantı', async () => {
    const izleyici = (ekranlar: string[]) => ({ ...ADMIN, role: 'viewer', ekranlar, ozel_anahtarlar: ['ekip.kisi'] })
    mockServer(yama((u) => (u.pathname === '/api/auth/me' ? ok(izleyici(['ozet', 'siparisler'])) : undefined)))
    renderApp('/ozet?cekmece=talep:88')
    const bilgi = await screen.findByTestId('talep-bilgileri')
    await waitFor(() => expect(bilgi).toHaveTextContent('Uyd Talepci'))
    expect(within(bilgi).queryByRole('button', { name: 'Uyd Talepci' })).toBeNull()
    cleanup()
    mockServer(yama((u) => (u.pathname === '/api/auth/me' ? ok(izleyici(['ozet', 'siparisler', 'ekip'])) : undefined)))
    renderApp('/ozet?cekmece=talep:88')
    expect(await within(await screen.findByTestId('talep-bilgileri')).findByRole('button', { name: 'Uyd Talepci' })).toBeInTheDocument()
  })

  it('t35d iddiaları (r2): Tedarikçi geçmişi TL karşılığı (kur çevrimli) + tedarikçinin siparişlerini aç → Siparişler', async () => {
    // liste sonu (3 / 3) → "Tümünü göster" = tedarikçinin tüm siparişleri (Siparişler ekranı, tedarikçi süzgeci)
    mockServer(yama((u) => (u.pathname === '/api/orders/123/tedarikci-gecmisi' ? ok({ data: [1, 2, 3].map(gecmis), total: 3 }) : undefined)))
    renderApp('/ozet?cekmece=siparis:123:gecmis')
    const grid = await screen.findByRole('grid', { name: 'Tedarikçi geçmişi' })
    expect(grid).toHaveTextContent('Tutar · TL')
    fireEvent.click(screen.getByRole('button', { name: /Tümünü göster · Tedarikçi geçmişi/ }))
    await waitFor(() => expect(loc()).toContain('/siparisler?tedarikci=45'))
  })

  it('t35d iddiaları (eski Özet gövdesi — tanımsız sekme yedeği): "TL karşılığı (kur çevrimli)" + "Tedarikçinin siparişlerini aç"', async () => {
    mockServer(handler([]))
    renderApp('/ozet?cekmece=siparis:123:eski')
    expect(await screen.findByText(/tutarlar TL karşılığı \(kur çevrimli\)/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Tedarikçinin siparişlerini aç' }))
    await waitFor(() => expect(loc()).toContain('/siparisler?tedarikci=45'))
  })
})
