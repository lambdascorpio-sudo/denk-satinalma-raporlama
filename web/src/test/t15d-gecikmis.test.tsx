/**
 * Tur 15 T15D — Mesaj 14: Risk › Gecikmiş açık kalem (kilitli / olumlu / liste), Risk sayacı tek tanım, Karne Zamanında
 * hücresi, Performans / Nakit firma göstergeleri. Fixture UYDURMA (firma/tedarikçi adları sahte).
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router'
import { QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { createQueryClient } from '../api/query'
import { MeContext } from '../auth/MeContext'
import type { Me } from '../auth/session'
import { RiskPage } from '../pages/RiskPage'
import { ZamanindaHucre } from '../pages/TedarikcilerPage'
import { parseRiskData, parseScorecardRow, riskIslemSayilari, riskSayaci } from '../pages/satinalma/veri'
import { parseGecikmisKalem, teslimMetni } from '../pages/satinalma/gecikmisKalem'
import { FirmaGostergeleri, farkMetni, parseFirmaGostergeleri } from '../pages/satinalma/firmaGostergeleri'
import { ADMIN, mockServer, bilgiMetni } from './harness'

afterEach(() => vi.unstubAllGlobals())

function Konum() {
  const l = useLocation()
  return <output data-testid="konum">{l.pathname + l.search}</output>
}

function sar(children: ReactNode, yol = '/risk') {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[yol]}>
        <MeContext.Provider value={ADMIN as Me}>
          {children}
          <Konum />
        </MeContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const RISK = (gk: unknown) => ({
  single_source_products: [], late_invoice_suppliers: [], old_pending_orders: [],
  totals: { single_source_products: { count: 2 }, late_invoice_suppliers: { count: 1 }, old_pending_orders: { count: 3 }, gecikmis_kalem: gk },
  basis: { old_pending_orders: { order_count: 3 } },
})
const UYUM = { onaysiz: { siparis: 4, rows: [] } }

const LISTE = {
  durum: 'hesaplandi', sayi: 3, terminli_acik: 9, acik_tutar_try: 11_800_000, kur_yok: 1, tutar_yok: 0,
  ort_gecikme: 23.4, en_uzun_gecikme: 109,
  en_cok_geciken: { supplier_id: 7, supplier_name: 'Uyd Ambalaj Ted', kalem: 2, tutar_try: 3_100_000 },
  iptal_haric: 5, termin_yok: 4, toplam_kalem: 20,
  satirlar: [
    { item_id: 901, order_id: 1, order_no: 'U-412', supplier_id: 7, supplier_name: 'Uyd Ambalaj Ted', company_id: 1, company_name: 'Uyd Gida',
      product_name: 'Uyd film', promised_date: '2026-06-12', gecikme_gun: 109, delivery_status: 'Hiç', quantity: 10, received_qty: 0, acik_tutar_try: 1_184_400, kur_yok: false },
    { item_id: 902, order_id: 2, order_no: 'U-377', supplier_id: 8, supplier_name: 'Uyd Kimya Ted', company_id: 1, company_name: 'Uyd Gida',
      product_name: 'Uyd kimyasal', promised_date: '2026-07-02', gecikme_gun: 89, delivery_status: 'Kısmen', quantity: 10000, received_qty: 6000, acik_tutar_try: 412_800, kur_yok: false },
    { item_id: 903, order_id: 3, order_no: 'U-431', supplier_id: 7, supplier_name: 'Uyd Ambalaj Ted', company_id: 2, company_name: 'Uyd Ambalaj',
      product_name: 'Uyd koli', promised_date: '2026-07-19', gecikme_gun: 72, delivery_status: 'Hiç', quantity: 1, received_qty: 0, acik_tutar_try: null, kur_yok: true },
  ],
  secenekler: { tedarikciler: [{ id: 7, ad: 'Uyd Ambalaj Ted', kalem: 2 }, { id: 8, ad: 'Uyd Kimya Ted', kalem: 1 }], firmalar: [{ id: 1, ad: 'Uyd Gida', kalem: 2 }] },
  kural: 'gecikmiş açık kalem = …', tutar_kurali: 'açık tutar yalnız teslim edilmemiş kısım', reference_date: '2026-09-29',
}

function riskSunucu(gkRisk: unknown, gkListe: unknown) {
  return mockServer((url) => {
    if (url.pathname === '/api/analytics/risk') return { status: 200, body: RISK(gkRisk) }
    if (url.pathname === '/api/analytics/uyum') return { status: 200, body: UYUM }
    if (url.pathname === '/api/analiz/risk-turleri') return { status: 200, body: { turler: {}, kilitli: [] } }
    if (url.pathname === '/api/analiz/gecikmis-kalem') return { status: 200, body: gkListe }
    if (url.pathname === '/api/capabilities/katalog') return { status: 200, body: { sutunlar: [] } }
    return undefined
  })
}

describe('Risk sayacı — gecikmiş açık kalem tek tanım (KAPI 1)', () => {
  it('hesaplanan tür sayaca girer; kilitli tür katkı vermez (0 da yazılmaz); alan yoksa sayaç çizilmez', () => {
    const say = (gk: unknown) => riskSayaci(riskIslemSayilari(parseRiskData(RISK(gk)), UYUM))
    expect(say({ durum: 'hesaplandi', count: 7 })).toBe(2 + 3 + 1 + 4 + 7)
    expect(say({ durum: 'hesaplandi', count: 0 })).toBe(10)
    expect(say({ durum: 'kilitli', count: null })).toBe(10)
    expect(say(undefined)).toBeNull()
  })

  it('üst çubuk / telefon / tablet aynı fonksiyonu çağırır', () => {
    for (const f of ['../shell/Shell.tsx', '../pages/mobil/MobilOzet.tsx', '../pages/mobil/MobilBekleyenler.tsx']) {
      const src = readFileSync(resolve(__dirname, f), 'utf8')
      expect(src, f).toMatch(/riskSayaci\(/)
      expect(src, f).toMatch(/riskIslemSayilari\(/)
    }
  })
})

describe('Risk › Gecikmiş açık kalem sekmesi', () => {
  it('termin yoksa kilitli kart; sayı ve 0 yazmaz', async () => {
    riskSunucu({ durum: 'kilitli', count: null }, { ...LISTE, durum: 'kilitli', sayi: null, terminli_acik: null, satirlar: [], acik_tutar_try: null, toplam_kalem: 5191 })
    sar(<RiskPage />, '/risk?tur=gecikmis_kalem')
    const kilit = await screen.findByTestId('gecikmis-kilitli')
    expect(kilit.textContent).toContain('5.191 kalemin hiçbirinde termin yok')
    const sekme = screen.getByRole('tab', { name: /Gecikmiş açık kalem/ })
    expect(sekme.textContent).toContain('kilitli')
    expect(sekme.textContent).not.toMatch(/\b0 kalem/)
  })

  it('termin var, gecikmiş yok → olumlu durum (gerçek sıfır)', async () => {
    riskSunucu({ durum: 'hesaplandi', count: 0 }, { ...LISTE, sayi: 0, terminli_acik: 3912, satirlar: [], acik_tutar_try: null, en_cok_geciken: null, termin_yok: 1067 })
    sar(<RiskPage />, '/risk?tur=gecikmis_kalem')
    expect(await screen.findByText(/Gecikmiş açık kalem yok · 3\.912 terminli açık kalem süresi içinde/)).toBeTruthy()
    expect(screen.getByText(/Termini olmayan 1\.067 kalem bu hesaba girmez/)).toBeTruthy()
    expect(screen.queryByRole('grid', { name: 'Gecikmiş açık kalemler' })).toBeNull()
  })

  it('liste: KPI dayanağı, açık kısım tutarı, kur yok hücresi; satır → kalem çekmecesi', async () => {
    riskSunucu({ durum: 'hesaplandi', count: 3 }, LISTE)
    sar(<RiskPage />, '/risk?tur=gecikmis_kalem')
    const grid = await screen.findByRole('grid', { name: 'Gecikmiş açık kalemler' })
    expect(screen.getByText('9 terminli açık kalemden')).toBeTruthy()
    expect(screen.getByTestId('kpi-gk-ted').textContent).toContain('Uyd Ambalaj Ted')
    expect(grid.textContent).toContain('109 gün')
    expect(grid.textContent).toContain('Kısmi · 6.000 / 10.000')
    expect(grid.textContent).toContain('kur yok')
    expect(screen.getByText('İptal edilen 5 kalem sayılmadı')).toBeTruthy()
    expect(screen.getByRole('tab', { name: /Gecikmiş açık kalem/ }).textContent).toContain('3 kalem')
    await userEvent.click(within(grid).getByText('Uyd film'))
    await waitFor(() => expect(screen.getByTestId('konum').textContent).toContain('cekmece=kalem%3A901'))
  })

  it('ayrıştırma: teslim metni ve eksik alan null kalır', () => {
    const g = parseGecikmisKalem({ durum: 'hesaplandi', satirlar: [{ item_id: 1 }] })!
    expect(g.sayi).toBeNull()
    expect(g.satirlar[0]!.tutar).toBeNull()
    expect(teslimMetni({ teslim: 'Kısmen', miktar: 12000, alinan: 8000 })).toBe('Kısmi · 8.000 / 12.000')
    expect(teslimMetni({ teslim: 'Hiç', miktar: 1, alinan: 0 })).toBe('Teslim edilmedi')
  })
})

describe('Karne › Zamanında (KAPI 2: harfe katılmaz)', () => {
  const sc = (e: Record<string, unknown>) => parseScorecardRow({ supplier_id: 1, total_score: 91, ...e })!
  it('oran + dayanak; az veri renksiz işaret; veri yok ≠ %0', () => {
    const { container: a } = render(<ZamanindaHucre sc={sc({ zamaninda_pct: 94, zamaninda_n: 118 })} />)
    expect(a.textContent).toContain('118 kalemden')
    expect(a.textContent).not.toContain('az veri')
    const { container: b } = render(<ZamanindaHucre sc={sc({ zamaninda_pct: 83, zamaninda_n: 6, zamaninda_az_veri: true })} />)
    expect(b.textContent).toContain('6 kalemden · az veri')
    const { container: c } = render(<ZamanindaHucre sc={sc({ zamaninda_pct: null, zamaninda_n: 0, zamaninda_neden: 'termin yüklenmedi' })} />)
    expect(c.textContent).toContain('veri yok')
    expect(c.textContent).toContain('termin yüklenmedi')
    expect(c.textContent).not.toMatch(/%\s*0|0\s*%/)
    expect(sc({ zamaninda_pct: 20 }).total).toBe(91)        // puan/harf Zamanında'dan etkilenmez
  })
})

const FIRMA = {
  veri_yok: false,
  kurallar: { zamaninda: 'z', kapanma: 'k', faturasiz: 'f', fatura_farki: 'ff' },
  satirlar: [
    { company_id: 1, company_code: '110', company_name: 'Uyd Gida', kalem: 10,
      performans: { zamaninda: { deger: 81, n: 2604, neden: null }, ort_gecikme: { deger: 21, n: 41, neden: null, gecikme_yok: false }, kapanma: { deger: 18, n: 2211, neden: null } },
      nakit: { faturasiz: { deger: 24_100_000, n: 612, neden: null, kur_yok: 0 }, fatura_farki: { deger: 412_600, n: 38, neden: null, fazla_try: 412_600, eksik_try: null }, mukerrer: { deger: 3, n: 1944, neden: null } } },
    { company_id: 3, company_code: '130', company_name: 'Uyd Lojistik', kalem: 4,
      performans: { zamaninda: { deger: null, n: null, neden: 'termin yok' }, ort_gecikme: { deger: null, n: null, neden: 'termin yok', gecikme_yok: false }, kapanma: { deger: 29, n: 402, neden: null } },
      nakit: { faturasiz: { deger: null, n: null, neden: 'fatura durumu yok', kur_yok: 0 }, fatura_farki: { deger: null, n: null, neden: 'fatura birim fiyatı yok' }, mukerrer: { deger: null, n: null, neden: 'fatura no yok' } } },
  ],
}

describe('Performans / Nakit ve vade firma göstergeleri', () => {
  it('performans satırı: değer + dayanak; veri yok + neden; satır → firma çekmecesi', async () => {
    mockServer((url) => (url.pathname === '/api/analiz/firma-gostergeleri' ? { status: 200, body: FIRMA } : undefined))
    sar(<FirmaGostergeleri bolum="performans" />, '/analizler/performans')
    const grid = await screen.findByRole('grid', { name: 'Performans · firma göstergeleri' })
    // mesaj18: tablo satırında 0 yardımcı satır — dayanak (i) içinde, aynı metin
    const bilgi = bilgiMetni(grid)
    expect(bilgi).toContain('2.604 kalemden')
    expect(bilgi).toContain('41 geç kalem')
    expect(bilgi).toContain('2.211 kapanmış kalem')
    expect(bilgi + grid.textContent).toContain('termin yok')
    expect(bilgi).toContain('402 kapanmış kalem')    // kapanma satır durumundan: termin yokken de dolu
    await userEvent.click(within(grid).getByText('Uyd Lojistik'))
    await waitFor(() => expect(screen.getByTestId('konum').textContent).toContain('cekmece=firma%3A3'))
  })

  it('nakit satırı: işaretli fark, mükerrer dayanağı, eksik sütun adıyla veri yok', async () => {
    mockServer((url) => (url.pathname === '/api/analiz/firma-gostergeleri' ? { status: 200, body: FIRMA } : undefined))
    sar(<FirmaGostergeleri bolum="nakit" />, '/analizler/nakit-vade')
    const grid = await screen.findByRole('grid', { name: 'Nakit ve vade · firma göstergeleri' })
    expect(grid.textContent).toContain('+412.600')
    const bilgi = bilgiMetni(grid) + grid.textContent
    expect(bilgi).toContain('1.944 faturadan')
    expect(bilgi).toContain('fatura birim fiyatı yok')
    expect(bilgi).toContain('fatura no yok')
  })

  it('boş seçim: veri yok kartı, tablo yok', async () => {
    mockServer((url) => (url.pathname === '/api/analiz/firma-gostergeleri' ? { status: 200, body: { veri_yok: true, satirlar: [] } } : undefined))
    sar(<FirmaGostergeleri bolum="nakit" />, '/analizler/nakit-vade')
    expect(await screen.findByText('Bu seçimde sipariş kalemi yok')).toBeTruthy()
  })

  it('fark metni netleştirip gizlemez', () => {
    const f = parseFirmaGostergeleri(FIRMA)!.satirlar[0]!.faturaFarki
    expect(farkMetni(f)).toBe('+412.600')
    expect(farkMetni({ ...f, deger: -18_300, fazla: null, eksik: 18_300 })).toBe('−18.300')
    expect(farkMetni({ ...f, deger: 100, fazla: 300, eksik: 200 })).toBe('+300 / −200')
    expect(farkMetni({ ...f, deger: null })).toBeNull()
  })
})

// ── Tur 60-E: dar ekranda ilk 5 firma + "Tümünü göster", telefonda kompakt kart, Performans'ta süreler aynı tabloda ──
const FIRMA7 = {
  ...FIRMA,
  siparis_tarihi: true,
  satirlar: Array.from({ length: 7 }, (_, i) => ({
    ...FIRMA.satirlar[0]!,
    company_id: 10 + i,
    company_code: `2${i}`,
    company_name: `Uyd Firma ${i + 1}`,
    performans: { ...FIRMA.satirlar[0]!.performans, talep_siparis: { deger: 4, n: 12, neden: null }, siparis_onay: { deger: 2, n: 12, neden: null } },
  })),
}
function ekran(tur: 'telefon' | 'tablet' | 'masaustu') {
  const eslesen = { telefon: ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)'], tablet: ['(max-width: 1023px)', '(max-width: 1279px)'], masaustu: [] as string[] }[tur]
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: eslesen.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
}

describe('Tur 60-E firma göstergeleri: ilk 5 + Tümünü göster', () => {
  it('telefon: ilk 3 kompakt kart (Tur 83; gösterge başına tek dt/dd satırı, dayanak (i) içinde) → Tümünü göster (7) → 7 kart', async () => {
    ekran('telefon')
    mockServer((url) => (url.pathname === '/api/analiz/firma-gostergeleri' ? { status: 200, body: FIRMA7 } : undefined))
    sar(<FirmaGostergeleri bolum="nakit" />, '/analizler/nakit-vade')
    const kartlar = await screen.findByTestId('firma-kartlari-nakit')
    expect(within(kartlar).getAllByTestId('firma-kart-gostergeleri')).toHaveLength(3)
    const ilk = within(kartlar).getAllByTestId('firma-kart-gostergeleri')[0]!
    expect(ilk.querySelectorAll('dt')).toHaveLength(3)
    expect(ilk.querySelectorAll('dd')).toHaveLength(3)
    expect(ilk.textContent).toContain('+412.600')
    expect(ilk.textContent).not.toContain('1.944 faturadan')          // dayanak satır kaplamaz …
    expect(bilgiMetni(ilk)).toContain('1.944 faturadan')               // … (i) içinde, aynı metin
    expect(kartlar.textContent).not.toContain('Uyd Firma 4')
    const dugme = screen.getByTestId('firma-tumu-nakit')
    expect(dugme.textContent).toBe('Tümünü göster (7)')
    await userEvent.click(dugme)
    expect(within(kartlar).getAllByTestId('firma-kart-gostergeleri')).toHaveLength(7)
    expect(screen.getByTestId('firma-tumu-nakit').textContent).toBe('İlk 3 firmayı göster')
  })

  it('tablet: tablo ilk 5 firma + Tümünü göster', async () => {
    ekran('tablet')
    mockServer((url) => (url.pathname === '/api/analiz/firma-gostergeleri' ? { status: 200, body: FIRMA7 } : undefined))
    sar(<FirmaGostergeleri bolum="performans" />, '/analizler/performans')
    const grid = await screen.findByRole('grid', { name: 'Performans · firma göstergeleri' })
    expect(grid.textContent).toContain('Uyd Firma 5')
    expect(grid.textContent).not.toContain('Uyd Firma 6')
    await userEvent.click(screen.getByTestId('firma-tumu-performans'))
    expect(screen.getByRole('grid', { name: 'Performans · firma göstergeleri' }).textContent).toContain('Uyd Firma 7')
  })

  it('masaüstü: kesme yok, düğme yok; Performans süreleri aynı tabloda iki sütun', async () => {
    ekran('masaustu')
    mockServer((url) => (url.pathname === '/api/analiz/firma-gostergeleri' ? { status: 200, body: FIRMA7 } : undefined))
    sar(<FirmaGostergeleri bolum="performans" sureler />, '/analizler/performans')
    const grid = await screen.findByRole('grid', { name: 'Performans · firma göstergeleri' })
    expect(grid.textContent).toContain('Uyd Firma 7')
    expect(screen.queryByTestId('firma-tumu-performans')).toBeNull()
    expect(grid.textContent).toContain('Talep → sipariş')
    expect(grid.textContent).toContain('Sipariş → onay')
    expect(grid.textContent).toContain('4,0 gün')
  })

  it('sipariş tarihi yoksa süre sütunu çizilmez, not yazılır (veri yok sütunu uydurulmaz)', async () => {
    ekran('masaustu')
    mockServer((url) => (url.pathname === '/api/analiz/firma-gostergeleri' ? { status: 200, body: { ...FIRMA7, siparis_tarihi: false } } : undefined))
    sar(<FirmaGostergeleri bolum="performans" sureler />, '/analizler/performans')
    const grid = await screen.findByRole('grid', { name: 'Performans · firma göstergeleri' })
    expect(grid.textContent).not.toContain('Talep → sipariş')
    expect(screen.getByTestId('siparis-sureleri-yok').textContent).toContain('sipariş tarihi yok')
  })
})
