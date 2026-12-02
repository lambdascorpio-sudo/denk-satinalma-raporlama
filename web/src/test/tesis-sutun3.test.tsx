/**
 * Tur 77: tesis sütununun son parçası. Tedarikçi çekmecesi (sipariş, firma, firmalar), ürün çekmecesi sipariş kalemleri,
 * Fiyat kalem listesi, Paranın yolu bağ ipucu. Kapı kapalıyken tablolar bugünkü gibi kalır.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createQueryClient } from '../api/query'
import { MeContext } from '../auth/MeContext'
import type { Me } from '../auth/session'
import { firmalarSutunlari } from '../drawer/TedarikciCekmece'
import { TedarikciSiparisSekmesi, firmaCols, siparisCols } from '../drawer/TedarikciSekmeleri'
import { UrunSiparisleri } from '../drawer/UrunCekmece'
import { listeTesisli, parseListe } from '../pages/FiyatPage'
import { buildFlow, tesisBagNotu } from '../pages/ozet/ParaninYolu'
import { parseFlows } from '../pages/ozet/veri'
import { parseOrderRow, parseSupplierDetail } from '../pages/satinalma/veri'
import { BolunmusKarti, type Uyum } from '../pages/UyumPage'
import { KalemBody } from '../drawer/KalemCekmece'
import { UrunFiyatGecmisi } from '../drawer/UrunFiyat'
import { FlowMap } from '../ui'
import { ADMIN, mockServer } from './harness'

const ok = (body: unknown) => ({ status: 200, body })
const noop = () => {}
const KAPI_ACIK = ok({ tesisler: [{ tesis_id: 1, company_id: 1, tesis: '01 / 02 - Merkez', item_count: 3 }], basis: { boyut_acik: true } })
const KAPI_KAPALI = ok({ tesisler: [], basis: { boyut_acik: false } })

function sar(el: ReactNode) {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <MeContext.Provider value={ADMIN as Me}>{el}</MeContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => vi.unstubAllGlobals())

const isaretleme = (e: Element) => new XMLSerializer().serializeToString(e)

describe('Tedarikçi çekmecesi › Siparişler', () => {
  const siparisSunucusu = (tesisYaniti: ReturnType<typeof ok>) =>
    mockServer((u) => {
      if (u.pathname === '/api/analytics/tesisler') return tesisYaniti
      if (u.pathname === '/api/suppliers/5') return ok({ supplier: { id: 5, name: 'Uyd Ted' }, basis: { reference_date: '2024-03-20' } })
      if (u.pathname === '/api/orders/')
        return ok({
          total: 3,
          data: [
            { id: 41, order_no: 'UYD-41', donem_tarihi: '2024-03-10', total_excl_tax: 1500, currency: 'USD', tesis: '01 / 02 - Merkez' },
            { id: 42, order_no: 'UYD-42', donem_tarihi: '2024-03-09', total_excl_tax: 2500, currency: 'EUR', tesis: 'Karışık' },
            { id: 43, order_no: 'UYD-43', donem_tarihi: '2024-03-08', total_excl_tax: 3500, currency: 'EUR', tesis: null },
          ],
        })
      return undefined
    })

  it('kapı açık: gerçek uç yanıtıyla tesis etiketi, "Karışık" aynen, null "Tesis atanmamış"', async () => {
    siparisSunucusu(KAPI_ACIK)
    sar(<TedarikciSiparisSekmesi id={5} onOpen={noop} />)
    await screen.findByText('UYD-41')
    await screen.findByText('01 / 02 - Merkez')
    expect(screen.getByText('Karışık')).toBeInTheDocument()
    expect(screen.getByText('Tesis atanmamış')).toBeInTheDocument()
  })

  it('kapı kapalı: tesis metni çizilmez', async () => {
    siparisSunucusu(KAPI_KAPALI)
    sar(<TedarikciSiparisSekmesi id={5} onOpen={noop} />)
    await screen.findByText('UYD-41')
    await waitFor(() => expect(screen.queryByText('01 / 02 - Merkez')).toBeNull())
    expect(screen.queryByText('Tesis atanmamış')).toBeNull()
  })

  it('satır eşlemesi alanı geçirir; alan yoksa undefined kalır, "atanmamış" sayılmaz', () => {
    expect(parseOrderRow({ id: 1, tesis: 'Karışık', kismi: true })).toMatchObject({ tesis: 'Karışık', kismi: true })
    expect(parseOrderRow({ id: 1, tesis: null })!.tesis).toBeNull()
    expect(parseOrderRow({ id: 1 })!.tesis).toBeUndefined()
    expect(siparisCols(noop).map((c) => c.key)).not.toContain('tesis')
    expect(siparisCols(noop, true).map((c) => c.key)).toContain('tesis')
  })
})

describe('Tedarikçi firma satırları', () => {
  const KIRILIM = [
    { tesis: '01 / 02 - Merkez', total_spend: 1000, order_count: 2 },
    { tesis: null, total_spend: 500, order_count: 1 },
  ]
  const ayrinti = (tesis_kirilimi: unknown[]) =>
    parseSupplierDetail({
      supplier: { id: 5, name: 'Uyd Ted' },
      company_breakdown: [{ company_id: 1, company_name: 'Firma A', order_count: 3, total_spend: 1500, tesis_kirilimi }],
    })!

  it('firmalar sekmesi: kırılım varsa "N tesis" hücresi ve kova değerleri, atanmamış adıyla', () => {
    const s = ayrinti(KIRILIM)
    expect(s.companies[0]!.tesisKirilimi).toHaveLength(2)
    const kolon = firmalarSutunlari(s.companies).find((c) => c.key === 'tesis')!
    render(<>{kolon.cell(s.companies[0]!)}</>)
    fireEvent.click(screen.getByRole('button', { name: '2 tesis: kırılım' }))
    expect(screen.getByText('01 / 02 - Merkez')).toBeInTheDocument()
    expect(screen.getByText('Tesis atanmamış')).toBeInTheDocument()
    expect(screen.getByText(/2 sipariş/)).toBeInTheDocument()
  })

  it('kapı kapalı (sunucu []): firmalar sekmesinde sütun yok', () => {
    expect(firmalarSutunlari(ayrinti([]).companies).map((c) => c.key)).not.toContain('tesis')
  })

  it('özet sekmesi firma tablosu: kapıya göre kırılım sütunu', () => {
    expect(firmaCols(noop).map((c) => c.key)).not.toContain('tesis')
    expect(firmaCols(noop, true).map((c) => c.key)).toContain('tesis')
  })
})

describe('Ürün çekmecesi › Siparişler', () => {
  const urunSunucusu = (tesisYaniti: ReturnType<typeof ok>) =>
    mockServer((u) => {
      if (u.pathname === '/api/analytics/tesisler') return tesisYaniti
      if (u.pathname === '/api/analytics/product/7/siparisler')
        return ok({
          total: 2,
          data: [
            { item_id: 1, id: 41, order_no: 'UYD-41', donem_tarihi: '2024-03-10', company_name: 'Firma A', tesis: '01 / 02 - Merkez' },
            { item_id: 2, id: 42, order_no: 'UYD-42', donem_tarihi: '2024-03-09', company_name: 'Firma A', tesis: null },
          ],
        })
      return undefined
    })

  it('kapı açık: kalem satırında tesis etiketi, null "Tesis atanmamış"', async () => {
    urunSunucusu(KAPI_ACIK)
    sar(<UrunSiparisleri id={7} onOpen={noop} />)
    await screen.findByText('UYD-41')
    await screen.findByText('01 / 02 - Merkez')
    expect(screen.getByText('Tesis atanmamış')).toBeInTheDocument()
  })

  it('kapı kapalı: tesis metni çizilmez', async () => {
    urunSunucusu(KAPI_KAPALI)
    sar(<UrunSiparisleri id={7} onOpen={noop} />)
    await screen.findByText('UYD-41')
    expect(screen.queryByText('01 / 02 - Merkez')).toBeNull()
    expect(screen.queryByText('Tesis atanmamış')).toBeNull()
  })
})

describe('Fiyat kalem listesi', () => {
  it('alan yanıtta yoksa sütun çizilmez: sunucu göndermeyince "atanmamış" denmez', () => {
    expect(listeTesisli(true, parseListe([{ item_id: 1 }]))).toBe(false)
  })

  it('alan varsa kapı açıkken sütun çizilir; null da alan sayılır; kapı kapalıyken çizilmez', () => {
    expect(listeTesisli(true, parseListe([{ item_id: 1, tesis: 'Karışık' }]))).toBe(true)
    expect(listeTesisli(true, parseListe([{ item_id: 1, tesis: null }]))).toBe(true)
    expect(listeTesisli(false, parseListe([{ item_id: 1, tesis: 'Karışık' }]))).toBe(false)
    expect(listeTesisli(true, undefined)).toBe(false)
  })
})

describe('Paranın yolu bağ ipucu', () => {
  const SATIR = {
    company: 'Firma A',
    category: 'Enerji',
    supplier: 'Ted A',
    value: 300,
    tesis_kirilimi: [
      { tesis: '01 / 02 - Merkez', value: 200 },
      { tesis: null, value: 100 },
    ],
  }

  it('kırılım bağ notuna girer, büyükten küçüğe; aynı bağa düşen satırlar toplanır', () => {
    const rows = parseFlows([SATIR, { ...SATIR, category: 'Enerji', value: 100, tesis_kirilimi: [{ tesis: null, value: 100 }] }])
    const { links } = buildFlow(rows, 'kategori')
    const bag = links.find((l) => l.source === 'f:Firma A')!
    expect(bag.value).toBe(400)
    expect(bag.note!.indexOf('Merkez')).toBeGreaterThanOrEqual(0)
    expect(bag.note).toContain('Tesis atanmamış')
    expect(links.every((l) => l.note !== undefined)).toBe(true)
  })

  it('kapı kapalı: kırılım boş, bağda not yok, satır biçimi eskisi gibi', () => {
    const rows = parseFlows([{ ...SATIR, tesis_kirilimi: [] }])
    expect(rows[0]).not.toHaveProperty('tesisKirilimi')
    expect(buildFlow(rows, 'kategori').links.every((l) => l.note === undefined)).toBe(true)
  })

  it('uzun kırılım sessiz kesilmez', () => {
    const not = tesisBagNotu(Array.from({ length: 8 }, (_, i) => ({ tesis: `T${i}`, value: 100 - i })))
    expect(not).toContain('T5')
    expect(not).not.toContain('T6')
    expect(not).toContain('+2 tesis daha')
  })

  it('FlowMap ipucu notu yazar', () => {
    const { container } = render(
      <FlowMap
        nodes={[
          { id: 'a', column: 0, label: 'Firma A' },
          { id: 'b', column: 1, label: 'Ted A' },
        ]}
        links={[{ source: 'a', target: 'b', value: 10, note: 'Tesis: Merkez' }]}
        columns={['Firma', 'Tedarikçi']}
        formatValue={(v) => String(v)}
        label="akış"
      />,
    )
    const ipuclari = [...container.querySelectorAll('title')].map((t) => t.textContent ?? '')
    expect(ipuclari.some((t) => t.includes('Tesis: Merkez'))).toBe(true)
  })
})

describe('Son küçük işler: bölünmüş sipariş, fiyat serisi, dağılım ipucu', () => {
  const sunucu = (kapi: ReturnType<typeof ok>) =>
    mockServer((u) => {
      if (u.pathname === '/api/analytics/tesisler') return kapi
      if (u.pathname === '/api/products/77/fiyat-gecmisi')
        return ok({
          seriler: [
            { anahtar: 'a', firma: 'Firma A', para_birimi: 'TRY', birim: 'AD', alim: 5, tesisler: ['T1', 'T2', 'T3', 'T4', 'T5'].map((tesis) => ({ tesis_id: 1, tesis, alim: 1 })) },
            { anahtar: 'b', firma: 'Firma B', para_birimi: 'USD', birim: 'AD', alim: 1, tesisler: [] },
          ],
        })
      if (u.pathname === '/api/icgoru/kalem/9/fiyat-dagilimi')
        return ok({ durum: 'var', para_birimi: 'TRY', birim: 'AD', medyan: 10, noktalar: [{ kalem_id: 9, fiyat: 10, tarih: '2025-01-01', firma: 'F', tedarikci: 'Ted', tesis: 'TesisDagilim', bu: true }] })
      return undefined
    })
  const satir = (tesis: unknown) => ({ firma: 'F', tedarikci: 'Ted', tesis, gun: '2025-01-01', parcalar: [1, 2], toplam: 3, siparisler: [1, 2] })
  const uyum = { bolunmus: { kilitli: false, reason: null, cift: 2, toplam: 3, sinirNotu: null, rows: [satir('Merkez'), { ...satir(null), gun: '2025-01-02' }] } } as unknown as Uyum

  it('kapı açık: bölünmüş grup tesis etiketi (title dahil), null "Tesis atanmamış"', async () => {
    sunucu(KAPI_ACIK)
    sar(<BolunmusKarti u={uyum} admin={false} />)
    await waitFor(() => expect(screen.getByTitle('Ted · F · Merkez')).toBeTruthy())
    expect(screen.getByTitle('Ted · F · Tesis atanmamış').textContent).toBe('Ted · F · Tesis atanmamış')
  })

  it('kapı kapalı: bölünmüş grup bugünkü gibi', async () => {
    sunucu(KAPI_KAPALI)
    sar(<BolunmusKarti u={uyum} admin={false} />)
    await waitFor(() => expect(screen.getAllByTitle('Ted · F').length).toBe(2))
  })

  it('fiyat serisi: en çok 3 tesis + kalan, boş liste ve kapalı kapı çizilmez', async () => {
    sunucu(KAPI_ACIK)
    const acik = sar(<UrunFiyatGecmisi id={77} />)
    await waitFor(() => expect(screen.getAllByTestId('seri-tesisleri').length).toBe(2))
    expect(screen.getAllByTestId('seri-tesisleri')[0]?.textContent).toBe(' · T1 · T2 · T3 · +2 tesis')
    acik.unmount()
    sunucu(KAPI_KAPALI)
    sar(<UrunFiyatGecmisi id={77} />)
    await screen.findByTestId('urun-fiyat-gecmisi')
    await new Promise((r) => setTimeout(r, 30))
    expect(screen.queryByTestId('seri-tesisleri')).toBeNull()
  })

  it('dağılım noktası ipucu: kapı açıkken tesis yazar, kapalıyken yazmaz', async () => {
    sunucu(KAPI_ACIK)
    const acik = sar(<KalemBody id={9} tab="fiyat" onOpen={noop} />)
    await waitFor(() => expect(isaretleme(acik.container)).toContain('TesisDagilim'))
    acik.unmount()
    sunucu(KAPI_KAPALI)
    const kapali = sar(<KalemBody id={9} tab="fiyat" onOpen={noop} />)
    await waitFor(() => expect(isaretleme(kapali.container)).toContain('Ted'))
    await new Promise((r) => setTimeout(r, 30))
    expect(isaretleme(kapali.container)).not.toContain('TesisDagilim')
  })
})
