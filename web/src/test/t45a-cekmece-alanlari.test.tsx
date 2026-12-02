import { describe, expect, it } from 'vitest'
import { screen, within } from '@testing-library/react'
import { ADMIN, KPIS, mockServer, renderApp } from './harness'
import { extraAlani, kdvDahilToplam, parseOrderDetail } from '../pages/satinalma/veri'

/**
 * Tur 45-A — API'nin döndürdüğü ama sipariş / kalem çekmecesinde görünmeyen alanlar mevcut kv kalıbına eklendi.
 * Her alan: değer varken görünür, yokken NoData ("veri yok"). Fixture UYDURMA.
 */
type Res = { status: number; body?: unknown }
const ok = (body: unknown): Res => ({ status: 200, body })

const DOLU_SIPARIS = {
  id: 123,
  order_no: 'PO-T45A-1',
  supplier_id: 45,
  supplier_name: 'Uyd Ted',
  supplier_code: 'TED-045',
  supplier_vkn: '1234567890',
  company_id: 3,
  company_name: 'Uyd Firma',
  approval_date: '2026-03-01',
  order_date: '2026-02-27',
  currency: 'USD',
  exchange_rate: 34.25,
  yerel: false,
  payment_method: 'HAVALE',
  payment_terms: '60 GUN',
  internal_req_no: 'DSN-77',
  buyer: 'Uyd Ayse Alici',
  approval_to_order_days: 4,
  extra: JSON.stringify({ departman: 'Uyd Uretim', baska: 'x' }),
  talep_nolari: [],
  talepler: [],
}
const DOLU_KALEM = {
  id: 901,
  product_id: 77,
  product_name: 'Uyd vida',
  product_code: 'MLZ-77',
  quantity: 10,
  unit: 'AD',
  unit_price: 5,
  amount_excl_tax: 50,
  amount_incl_tax: 60,
  promised_date: '2026-03-15',
  line_status: 'kapandi',
  closed_date: '2026-04-02',
  invoice_no: 'FTR-9',
  invoice_amount: 61.5,
  invoice_unit_price: 6.2,
  received_qty: 10,
  // Tur 47 I: fatura tutarı = fatura br × gelen (sunucu fatura_tutari); invoice_amount (Canias'ta boş) GÖSTERİLMEZ
  fatura_tutari: 62,
  fatura_para_birimi: 'USD',
  fatura_fiyat_sinifi: 'ayni',
  kalem_para_birimi: 'USD',
  kalem_kur: 33.75,
  yerel: false,
  extra: JSON.stringify({ masraf_merkezi: 'Uyd MM-1', proje: 'Uyd PRJ-2', depo: 'Uyd Depo-3' }),
}
const BOS_SIPARIS = { id: 123, order_no: null, supplier_name: 'Uyd Ted', company_id: 3, currency: 'USD', yerel: false, talep_nolari: [], talepler: [] }
const BOS_KALEM = { id: 901, product_id: 77, product_name: 'Uyd vida', kalem_para_birimi: 'USD', yerel: false }

function handler(order: Record<string, unknown>, items: Record<string, unknown>[]) {
  return (url: URL): Res | undefined => {
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/kpis':
        return ok(KPIS)
      case '/api/analytics/companies':
        return ok([{ id: 3, name: 'Uyd Firma', code: 'UF', order_count: 1, total_spend: 1 }])
      case '/api/orders/123':
        return ok({ order, items, basis: { reference_date: '2026-07-17' } })
      case '/api/orders/123/process':
        return ok({ linked_requisitions: [], actual_quotes: [], rfq_comparison: [], items_timeline: [], supplier_history: [], benchmarks: {}, basis: {} })
      case '/api/icgoru/siparis/123':
        return ok({ rows: [] })
      case '/api/icgoru/kalem/901':
        return ok({ rows: [], basis: { order_id: 123 } })
      case '/api/icgoru/kalem/901/fiyat-dagilimi':
        return ok({ durum: 'veri_yok', noktalar: [], basis: {} })
      default:
        return undefined
    }
  }
}

/** dl.dui-kv içinde etiketin değer hücresi (dt'nin hemen ardındaki dd). */
function deger(dl: HTMLElement, etiket: string): HTMLElement {
  const dt = within(dl)
    .getAllByText(etiket, { selector: 'dt' })
    .at(0)
  const dd = dt?.nextElementSibling
  if (!(dd instanceof HTMLElement) || dd.tagName !== 'DD') throw new Error(`dd yok: ${etiket}`)
  return dd
}
const bosMu = (dd: HTMLElement) => dd.querySelector('[data-state="veri-yok"]') !== null

async function siparisBilgileri(): Promise<HTMLElement> {
  const dt = await screen.findByText('Ödeme koşulu', { selector: 'dt' })
  return dt.closest('dl') as HTMLElement
}

const SIPARIS_ALANLARI: [string, string][] = [
  ['Sipariş no', 'PO-T45A-1'],
  ['Satınalmacı', 'Uyd Ayse Alici'],
  ['Departman', 'Uyd Uretim'],
  ['Dahili no', 'DSN-77'],
  ['Çevirme süresi', '4 gün'],
  ['Tedarikçi kodu', 'TED-045'],
  ['Tedarikçi VKN', '1234567890'],
  ['Kur', '34,2500'],
  ['KDV dahil', '60 USD'],
  ['Ödeme şekli', 'HAVALE'],
  ['Ödeme koşulu', '60 GUN'],
]
const KALEM_ALANLARI: [string, string][] = [
  ['Malzeme kodu', 'MLZ-77'],
  ['Söz teslim', '15.03.2026'],
  ['Satır durumu', 'Kapandı'],
  ['Kapanma tarihi', '02.04.2026'],
  ['Fatura no', 'FTR-9'],
  ['Fatura tutarı', '62,0 USD'],
  ['Fatura fiyatı', '6,2 USD'],
  ['Kalem kuru', '33,7500'],
  ['KDV dahil', '60,0 USD'],
  ['Masraf merkezi', 'Uyd MM-1'],
  ['Proje', 'Uyd PRJ-2'],
  ['Depo', 'Uyd Depo-3'],
]

describe('T45A sipariş çekmecesi · Sipariş bilgileri', () => {
  it.each(SIPARIS_ALANLARI)('%s değerle görünür', async (etiket, beklenen) => {
    mockServer(handler(DOLU_SIPARIS, [DOLU_KALEM]))
    renderApp('/ozet?cekmece=siparis:123:ozet')
    const dd = deger(await siparisBilgileri(), etiket)
    expect(dd).toHaveTextContent(beklenen)
    expect(bosMu(dd)).toBe(false)
  })

  it.each(SIPARIS_ALANLARI.map(([e]) => e))('%s boşsa veri yok', async (etiket) => {
    mockServer(handler(BOS_SIPARIS, [BOS_KALEM]))
    renderApp('/ozet?cekmece=siparis:123:ozet')
    expect(bosMu(deger(await siparisBilgileri(), etiket))).toBe(true)
  })

  it('ödeme şekli varken koşul da ayrı satırda görünür (eski yedek davranışı yok)', async () => {
    mockServer(handler(DOLU_SIPARIS, [DOLU_KALEM]))
    renderApp('/ozet?cekmece=siparis:123:ozet')
    const dl = await siparisBilgileri()
    expect(deger(dl, 'Ödeme şekli')).toHaveTextContent('HAVALE')
    expect(deger(dl, 'Ödeme koşulu')).toHaveTextContent('60 GUN')
    expect(within(dl).queryByText('Ödeme', { selector: 'dt' })).toBeNull()
  })

  it('TL siparişte Kur satırı yok', async () => {
    mockServer(handler({ ...DOLU_SIPARIS, currency: 'TRY', yerel: true }, [DOLU_KALEM]))
    renderApp('/ozet?cekmece=siparis:123:ozet')
    expect(within(await siparisBilgileri()).queryByText('Kur', { selector: 'dt' })).toBeNull()
  })

  it('başlık altında "Sipariş no" etiketi', async () => {
    mockServer(handler(DOLU_SIPARIS, [DOLU_KALEM]))
    renderApp('/ozet?cekmece=siparis:123:ozet')
    expect(await screen.findByTestId('baslik-siparis-no')).toHaveTextContent('Sipariş no PO-T45A-1')
  })

  it('başlık altında sipariş no yoksa etiket yok', async () => {
    mockServer(handler(BOS_SIPARIS, [BOS_KALEM]))
    renderApp('/ozet?cekmece=siparis:123:ozet')
    await siparisBilgileri()
    expect(screen.queryByTestId('baslik-siparis-no')).toBeNull()
  })

  it('etiketler en çok iki kelime', () => {
    for (const [e] of [...SIPARIS_ALANLARI, ...KALEM_ALANLARI]) expect(e.split(/\s+/).length).toBeLessThanOrEqual(2)
  })
})

describe('T45A kalem çekmecesi · Kalem bilgileri', () => {
  it.each(KALEM_ALANLARI)('%s değerle görünür', async (etiket, beklenen) => {
    mockServer(handler(DOLU_SIPARIS, [DOLU_KALEM]))
    renderApp('/ozet?cekmece=kalem:901')
    const dd = deger(await screen.findByTestId('kalem-bilgileri'), etiket)
    expect(dd).toHaveTextContent(beklenen)
    expect(bosMu(dd)).toBe(false)
  })

  it.each(KALEM_ALANLARI.map(([e]) => e))('%s boşsa veri yok', async (etiket) => {
    mockServer(handler(BOS_SIPARIS, [BOS_KALEM]))
    renderApp('/ozet?cekmece=kalem:901')
    expect(bosMu(deger(await screen.findByTestId('kalem-bilgileri'), etiket))).toBe(true)
  })

  it('TL kalemde Kalem kuru satırı yok', async () => {
    mockServer(handler({ ...DOLU_SIPARIS, currency: 'TRY', yerel: true }, [{ ...DOLU_KALEM, kalem_para_birimi: 'TRY', yerel: true }]))
    renderApp('/ozet?cekmece=kalem:901')
    expect(within(await screen.findByTestId('kalem-bilgileri')).queryByText('Kalem kuru', { selector: 'dt' })).toBeNull()
  })

  it('Tur 47 I: fatura tutarı fatura br × gelen — invoice_amount değil; başlık formülü söyler', async () => {
    mockServer(handler(DOLU_SIPARIS, [DOLU_KALEM]))
    renderApp('/ozet?cekmece=kalem:901')
    const dl = await screen.findByTestId('kalem-bilgileri')
    const dd = deger(dl, 'Fatura tutarı')
    expect(dd).not.toHaveTextContent('61,5')
    expect(within(dl).getByText('Fatura tutarı', { selector: 'dt' })).toHaveAttribute('title', expect.stringContaining('Fatura birim fiyatı × gelen miktar'))
    expect(within(dd).queryByText('birim/tutar uyumsuz')).toBeNull()
  })

  // Tur 89: eski beklenti "tutar gösterilir (800,0 USD)" — sunucu artık birim/tutar uyumsuz kalemde tutar vermez (null)
  it("Tur 89: 'supheli' sınıfta tutar yok (veri yok), yanında birim/tutar uyumsuz uyarısı ve sunucunun nedeni", async () => {
    const neden = 'Fatura birimi ya da miktarı farklı olabilir (oran ×16)'
    mockServer(handler(DOLU_SIPARIS, [{ ...DOLU_KALEM, invoice_unit_price: 80, fatura_tutari: null, fatura_fiyat_sinifi: 'supheli',
      fatura_uyumsuz_nedeni: neden }]))
    renderApp('/ozet?cekmece=kalem:901')
    const dd = deger(await screen.findByTestId('kalem-bilgileri'), 'Fatura tutarı')
    expect(dd).not.toHaveTextContent('800')
    expect(dd).toHaveTextContent('veri yok')
    expect(within(dd).getByText('birim/tutar uyumsuz')).toBeInTheDocument()
    expect(within(dd).getByTestId('kalem-uyumsuz-nedeni')).toHaveAttribute('title', expect.stringContaining(neden))
  })

  it("Tur 47 I: 'tl' sınıfında fatura tutarı TL etiketiyle", async () => {
    mockServer(handler(DOLU_SIPARIS, [{ ...DOLU_KALEM, invoice_unit_price: 170, fatura_tutari: 1700, fatura_para_birimi: 'TL', fatura_fiyat_sinifi: 'tl' }]))
    renderApp('/ozet?cekmece=kalem:901')
    const dd = deger(await screen.findByTestId('kalem-bilgileri'), 'Fatura tutarı')
    expect(dd).toHaveTextContent('TL')
    expect(dd).not.toHaveTextContent('USD')
  })

  it("Tur 90-B: 'kur_farki' rozeti; TL faturada kullanılan fatura günü kuru, kaynağı ve ayrılan kur farkı", async () => {
    const not1 = 'Kur farkı olabilir — fatura günü kuru yok: kalem kuruyla oran ×1,11 (tolerans ±%3 dışında) — fiyat farkına girmez'
    mockServer(handler(DOLU_SIPARIS, [{ ...DOLU_KALEM, fatura_para_birimi: 'TL', fatura_fiyat_sinifi: 'kur_farki', fatura_tutari: 2000,
      fatura_kur_notu: not1 }]))
    renderApp('/ozet?cekmece=kalem:901')
    const dl = await screen.findByTestId('kalem-bilgileri')
    expect(within(deger(dl, 'Fatura tutarı')).getByText('Kur farkı olabilir')).toBeInTheDocument()
    expect(within(dl).getByTestId('kalem-kur-farki')).toHaveAttribute('title', not1)
    expect(within(dl).getByTestId('kalem-kur-notu')).toHaveTextContent(not1)
  })

  it("Tur 90-B: 'tl' + fatura günü kuru — kullanılan kur, kaynağı ve ayrılan kur farkı; rozet yok", async () => {
    const not2 = 'Fatura günü kuru 50,00 (aynı gün 3 siparişin kurundan); kalem kuru 45,00'
    mockServer(handler(DOLU_SIPARIS, [{ ...DOLU_KALEM, fatura_para_birimi: 'TL', fatura_fiyat_sinifi: 'tl', fatura_tutari: 2000,
      fatura_gunu_kuru: 50, kur_farki_try: 200, fatura_kur_notu: not2 }]))
    renderApp('/ozet?cekmece=kalem:901')
    const dl2 = await screen.findByTestId('kalem-bilgileri')
    expect(within(dl2).queryByTestId('kalem-kur-farki')).toBeNull()
    expect(within(dl2).getByTestId('kalem-kur-notu')).toHaveTextContent(/^Fatura günü kuru 50,00 \(aynı gün 3 siparişin kurundan\); kalem kuru 45,00 · kur farkı 200(,0+)? TL \(fiyat farkına girmez\)$/)
  })

  it('bilinmeyen satır durumu ham kodla yazılır', async () => {
    mockServer(handler(DOLU_SIPARIS, [{ ...DOLU_KALEM, line_status: 'beklemede' }]))
    renderApp('/ozet?cekmece=kalem:901')
    expect(deger(await screen.findByTestId('kalem-bilgileri'), 'Satır durumu')).toHaveTextContent('beklemede')
  })
})

describe('T45A veri yardımcıları', () => {
  it('extraAlani: metin JSON · nesne · bozuk · boş · sayı', () => {
    expect(extraAlani('{"proje":"P1"}', 'proje')).toBe('P1')
    expect(extraAlani({ proje: ' P2 ' }, 'proje')).toBe('P2')
    expect(extraAlani('{bozuk', 'proje')).toBeNull()
    expect(extraAlani('{"proje":"  "}', 'proje')).toBeNull()
    expect(extraAlani(null, 'proje')).toBeNull()
    expect(extraAlani('{"depo":12}', 'depo')).toBe('12')
  })

  it('kdvDahilToplam: değeri olmayan kalem 0 sayılmaz', () => {
    const o = parseOrderDetail({ order: { id: 1 }, items: [{ id: 1, amount_incl_tax: 10 }, { id: 2 }, { id: 3, amount_incl_tax: 5 }] })
    expect(o && kdvDahilToplam(o.items)).toEqual({ tutar: 15, bilinen: 2, toplam: 3 })
    expect(kdvDahilToplam([])).toEqual({ tutar: null, bilinen: 0, toplam: 0 })
  })

  it('KDV dahil kısmi toplamda kalem sayısı yazılır', async () => {
    mockServer(handler(DOLU_SIPARIS, [DOLU_KALEM, { ...BOS_KALEM, id: 902 }]))
    renderApp('/ozet?cekmece=siparis:123:ozet')
    expect(await screen.findByTestId('kdv-dahil-toplam')).toHaveTextContent('60 USD (1 / 2 kalem)')
  })
})
