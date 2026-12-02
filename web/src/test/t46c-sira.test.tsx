// Tur 46-C ek iş (karar 2026-10-09) — dönem özeti "İlk N ürün" sıralama ölçütü: En çok harcanan (varsayılan, adrese
// yazılmaz) · En sık alınan · En çok alınan (birim seçimi açılır) · En pahalı (birim + para birimi). Seçenekler sunucunun
// kapsamdaki veriden verdiği listeden (ürün sayısıyla); seçim adreste → API, Excel, zamanlama ve kayıt aynı değerle.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { hazirKayitAdresi, hazirKayitGovdesi, hazirKayitOku, hazirOku, siraOku, zamanlamaKapsami } from '../pages/raporlar/hazir'

vi.setConfig({ testTimeout: 20_000 })
const ok = (body: unknown) => ({ status: 200, body })
const loc = () => decodeURIComponent(screen.getByTestId('location').textContent ?? '')

function rapor(sira: string | null) {
  return {
    id: 'donem-ozeti',
    konu: 'teklif',
    soru: 'Dönem satınalma özeti: ürünler?',
    aciklama: '',
    cevap: 'Uyd cevap',
    sayilar: [],
    tablo: null,
    grafik: null,
    dayanak: { kayit: 3, kur_yok: 0, veri_yok: [], kapsam_notu: null, notlar: [], uygulanmayan_suzgecler: [] },
    aralik: true,
    motor_tanimi: null,
    kilit: null,
    parametreler: [],
    secenekler: {
      sira: sira ?? 'harcama',
      birim: sira === 'miktar' || sira === 'fiyat' ? 'KG' : null,
      para_birimi: sira === 'fiyat' ? 'TL' : null,
      birimler: sira === 'miktar' || sira === 'fiyat' ? [{ deger: 'KG', urun: 4 }, { deger: 'AD', urun: 1 }] : [],
      para_birimleri: sira === 'fiyat' ? [{ deger: 'TL', urun: 3 }, { deger: 'USD', urun: 1 }] : [],
    },
  }
}

function handler(calls: URL[]): Handler {
  return (url) => {
    calls.push(url)
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/raporlar/katalog':
        return ok({ konular: [{ anahtar: 'teklif', ad: 'Teklif', raporlar: [{ id: 'donem-ozeti', soru: 'Dönem satınalma özeti: ürünler?', aciklama: '' }] }] })
      case '/api/raporlar/hazir/donem-ozeti':
        return ok(rapor(url.searchParams.get('sira')))
      case '/api/categories/':
        return ok({ tree: [] })
      case '/api/filters/values':
        return ok({ label: 'Sipariş tipi', total: 1, values: [{ value: 'PO001', count: 1 }], empty: { count: 0 } })
    }
    return undefined
  }
}
const ADRES = '/raporlar/hazir/donem-ozeti?bas=2025-07-01&bit=2025-09-30'
const istek = (calls: URL[]) => [...calls].reverse().find((u) => u.pathname === '/api/raporlar/hazir/donem-ozeti')!

beforeEach(() => {
  window.localStorage.clear()
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: false, media: q, onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false }))
})
afterEach(() => vi.unstubAllGlobals())

describe('İlk N sıralama ölçütü — parametre çubuğu', () => {
  it('varsayılan "En çok harcanan": adreste sira yok, API isteğinde sira yok (eski adres = harcama); birim seçimi yok', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp(ADRES)
    const sec = (await screen.findByRole('combobox', { name: 'Sıralama' })) as HTMLSelectElement
    expect(sec.value).toBe('harcama')
    expect([...sec.options].map((o) => o.textContent)).toEqual(['Sıralama: En çok harcanan', 'Sıralama: En sık alınan', 'Sıralama: En çok alınan', 'Sıralama: En pahalı'])
    expect(istek(calls).searchParams.has('sira')).toBe(false)
    expect(screen.queryByRole('combobox', { name: 'Birim' })).toBeNull()
  })

  it('"En çok alınan" → adres + API sira=miktar; birim seçimi açılır (sunucunun listesi, ürün sayısıyla); birim seçimi adrese', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp(ADRES)
    fireEvent.change(await screen.findByRole('combobox', { name: 'Sıralama' }), { target: { value: 'miktar' } })
    await waitFor(() => expect(loc()).toContain('sira=miktar'))
    await waitFor(() => expect(istek(calls).searchParams.get('sira')).toBe('miktar'))
    const birim = (await screen.findByRole('combobox', { name: 'Birim' })) as HTMLSelectElement
    await waitFor(() => expect([...birim.options].map((o) => o.textContent)).toEqual(['Birim: KG · 4 ürün', 'Birim: AD · 1 ürün']))
    expect(birim.value).toBe('KG')                 // sunucunun seçtiği (kapsamda en sık)
    expect(screen.queryByRole('combobox', { name: 'Para birimi' })).toBeNull()
    fireEvent.change(birim, { target: { value: 'AD' } })
    await waitFor(() => expect(loc()).toContain('birim=AD'))
    await waitFor(() => expect(istek(calls).searchParams.get('birim')).toBe('AD'))
  })

  it('"En pahalı" → birim + para birimi seçimi; ölçüt değişince birim / para birimi sıfırlanır; harcamaya dönünce sira silinir', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp(`${ADRES}&sira=miktar&birim=AD`)
    const sec = await screen.findByRole('combobox', { name: 'Sıralama' })
    fireEvent.change(sec, { target: { value: 'fiyat' } })
    await waitFor(() => expect(loc()).toContain('sira=fiyat'))
    expect(loc()).not.toContain('birim=AD')
    const pb = (await screen.findByRole('combobox', { name: 'Para birimi' })) as HTMLSelectElement
    await waitFor(() => expect(pb.value).toBe('TL'))
    fireEvent.change(pb, { target: { value: 'USD' } })
    await waitFor(() => expect(istek(calls).searchParams.get('para_birimi')).toBe('USD'))
    fireEvent.change(screen.getByRole('combobox', { name: 'Sıralama' }), { target: { value: 'harcama' } })
    await waitFor(() => expect(loc()).not.toContain('sira='))
    expect(loc()).not.toContain('para_birimi=')
  })
})

describe('İlk N sıralama ölçütü — taşıma (zamanlama · kayıt · adres)', () => {
  it('zamanlama kapsamı ve kayıt gövdesi sira + birim + para_birimi taşır; kayıt adresi geri yazar', () => {
    const ek = { n: 5, sira: 'fiyat', birim: 'KG', para_birimi: 'TL' }
    expect(zamanlamaKapsami({ firma: null, yil: null, f: [] }, 'sabit', ek)).toMatchObject(ek)
    expect(hazirKayitGovdesi('donem-ozeti', { firma: null, yil: null, f: [] }, ek, null)).toMatchObject(ek)
    const k = hazirKayitOku({ id: 'donem-ozeti', sira: 'miktar', birim: 'KG', f: [] })!
    expect(hazirKayitAdresi(k).search).toContain('sira=miktar')
    expect(hazirKayitAdresi(k).search).toContain('birim=KG')
    expect(siraOku('rastgele')).toBeNull()
    expect(hazirOku(rapor('fiyat'))?.siraSecenekleri?.paraBirimleri[0]).toEqual({ deger: 'TL', urun: 3 })
  })
})
