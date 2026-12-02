/**
 * Tur 89: telefonda "Bu sayfa hakkında" girişi görünür "⋯ Eylemler" sayfasında. Kök neden: giriş yalnız kabuğun "⋯"ına
 * (sayfa yuvası ya da üst çubuk eylemleri) konuyordu; telefonda üst çubuk eylemleri gizli, görünen ⋯ ise ActionBar'ın
 * "Eylemler" sayfası (yalnız Excel). Özet (üst çubuk yuvası) ve Açık siparişler (liste araçları) aynı ortak yoldan.
 * Fixture UYDURMA.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler } from './harness'

function telefon() {
  const eslesen = ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)']
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: eslesen.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
}
afterEach(() => vi.unstubAllGlobals())

/** Eylemler sayfasını açar, "Bu sayfa hakkında"ya dokunur, açılan bilgi sayfasını döndürür. */
async function bilgiyiAc(dugme: HTMLElement): Promise<HTMLElement> {
  fireEvent.click(dugme)
  const menu = await screen.findByTestId('eylemler-menusu')
  expect(within(menu).getByText('Excel')).toBeInTheDocument()
  const giris = within(menu).getByTestId('eylem-sayfa-bilgi')
  expect(giris).toHaveTextContent('Bu sayfa hakkında')
  fireEvent.click(giris)
  await waitFor(() => expect(screen.queryByTestId('eylemler-menusu')).toBeNull())
  const sayfa = screen.getByTestId('sayfa-bilgi')
  expect(sayfa.closest('.dui-tel-sayfa-kok')).not.toHaveAttribute('hidden')
  return sayfa
}

describe('Özet telefon: üst çubuk ⋯ Eylemler', () => {
  const ozet: Handler = (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/analytics/companies':
        return { status: 200, body: COMPANIES }
      case '/api/analytics/kpis':
        return { status: 200, body: KPIS }
      case '/api/analytics/monthly-trend':
        return { status: 200, body: url.searchParams.get('year') === '2026' ? [{ month: '2026-02', total_spend: 100, order_count: 4 }] : [{ month: '2026-02', total_spend: 1, order_count: 1 }] }
    }
    return undefined
  }

  it('Excel ile birlikte "Bu sayfa hakkında"; dokununca toplanan neden görünür', async () => {
    telefon()
    mockServer(ozet)
    renderApp('/ozet?yil=2026')
    await waitFor(() => expect(document.body).toHaveTextContent('önceki dönem: veri yok'))
    const yuva = document.querySelector('[data-yuva="telefon-ust-uc"]') as HTMLElement
    const dugme = await waitFor(() => within(yuva).getByTestId('eylemler-dugmesi'))
    const sayfa = await bilgiyiAc(dugme)
    expect(sayfa).toHaveTextContent('Önceki yıl verisi yok')
    // giriş tek yerde: üst çubukta ikinci (yedek) ⋯ çizilmez
    expect(screen.queryByTestId('telefon-ust-bilgi')).toBeNull()
  })
})

describe('Açık siparişler telefon: liste araçları ⋯ Eylemler', () => {
  const OZET = {
    reference_date: '2026-09-30', tanim: 'açık kalem: uydurma', tolerans_metni: 'miktar toleransı %20', tolerans_pct: 20, yaklasan_gun: 14,
    acik: { toplam_kalem: 100, acik_kalem: 40, hic_gelmedi: 30, eksik: 10, onay_yok: 0, termin_bos: 0 },
    kuyruklar: {
      gelecek: { durum: 'hesaplandi', sayi: 5, tutar_try: 1000, tedarikci: 2 },
      gecikmis: { durum: 'hesaplandi', sayi: 3, tutar_try: 500, tedarikci: 1 },
      fatura: { durum: 'hesaplandi', sayi: 9, fazla_try: 400, eksik_try: 90, alt: { fiyat: { sayi: 4 }, miktar: { sayi: 5 }, faturasiz: { sayi: 0 }, fiyatsiz: { sayi: 0 } } },
      baglanti: { durum: 'hesaplandi', sayi: 0, acik_kural: 0, kapali_kural: 0, kurallar: {} },
    },
  }
  const LISTE = {
    durum: 'hesaplandi', toplam: 1, tutar_try: 100, gruplar: [],
    satirlar: [{ item_id: 1, order_id: 1, order_no: 'PO-UYD-1', supplier_id: 7, supplier_name: 'Uyd Berk', product_name: 'Uyd Bobin', quantity: 10, received_qty: 10, kalan: 0, unit: 'KG', tutar_try: 100 }],
    dayanak: { kural: 'fatura birim fiyatı sipariş fiyatından farklı', birim_tutar_uyumsuz: 12, satir_toplami: 5 },
  }
  const acik: Handler = (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/analytics/companies':
        return { status: 200, body: COMPANIES }
      case '/api/acik-siparisler/':
        return { status: 200, body: OZET }
      case '/api/acik-siparisler/liste':
        return { status: 200, body: LISTE }
    }
    return undefined
  }

  it('Excel ile birlikte "Bu sayfa hakkında"; dokununca Dayanak ve iki sayaç görünür', async () => {
    telefon()
    mockServer(acik)
    renderApp('/acik-siparisler?kuyruk=fatura&alt=fiyat')
    fireEvent.click(await screen.findByTestId('telefon-araclar-ac'))
    const araclar = screen.getByTestId('telefon-araclar')
    const dugme = await waitFor(() => within(araclar).getByTestId('eylemler-dugmesi'))
    const sayfa = await waitFor(async () => {
      const s = screen.getByTestId('sayfa-bilgi')
      expect(s).toHaveTextContent('birim/tutar uyumsuz 12 kalem')
      return s
    })
    await bilgiyiAc(dugme)
    expect(sayfa).toHaveTextContent('Dayanak')
    expect(sayfa).toHaveTextContent('birim/tutar uyumsuz 12 kalem — toplama girmez')
    expect(sayfa).toHaveTextContent('faturaya satır toplamı yazılmış 5 kalem')
  })
})
