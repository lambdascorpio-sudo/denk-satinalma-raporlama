// Tur 46-C denetim düzeltmeleri (DOGRULAMA-BC) — B1/S4: "↓" ve kalınlık sunucunun `sirali_sutun`'unda (seçilen İlk N
// ölçütü), telefon kartının sağdaki değeri aynı sütun. Tur 67-A H4 (karar): başlık tıklaması tabloyu o sütuna göre sıralar
// — işaret tıklanan sütuna TAŞINIR, sunucunun sütununda bayat işaret kalmaz. S5: "En pahalı"da birim değişince para birimi sıfırlanır.
// Uydurma fixture.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'

vi.setConfig({ testTimeout: 20_000 })
const ok = (body: unknown) => ({ status: 200, body })
const loc = () => decodeURIComponent(screen.getByTestId('location').textContent ?? '')

const SUTUNLAR = [
  { anahtar: 'urun', baslik: 'Ürün', tur: 'text', grup: null },
  { anahtar: 'miktar', baslik: 'Adet', tur: 'num', grup: 'Bizim' },
  { anahtar: 'harcama', baslik: 'Harcama TL', tur: 'money', grup: 'Kapsam' },
  { anahtar: 'siparis', baslik: 'Sipariş', tur: 'int', grup: 'Kapsam' },
  { anahtar: 'kalem', baslik: 'Kalem', tur: 'int', toplanir: true, grup: 'Kapsam' },
]
// sipariş ölçütü: C 3 · A 2 · D 1 (harcama azalan DEĞİL — işaret Harcama'da olsaydı yalan olurdu)
const SATIRLAR = [
  { urun: 'Urun C', miktar: 3, harcama: 300, siparis: 3, kalem: 3 },
  { urun: 'Urun A', miktar: 150, harcama: 1_500, siparis: 2, kalem: 2 },
  { urun: 'Urun D', miktar: 500, harcama: 30_000, siparis: 1, kalem: 1 },
]
function rapor(sp: URLSearchParams) {
  const sira = sp.get('sira') ?? 'harcama'
  const birimli = sira === 'miktar' || sira === 'fiyat'
  return {
    id: 'donem-ozeti', konu: 'teklif', soru: 'Dönem satınalma özeti: ürünler?', aciklama: '', cevap: 'Uyd cevap', sayilar: [],
    tablo: { sutunlar: SUTUNLAR, satirlar: SATIRLAR, toplam: null, satir_sayisi: 3, kesildi: false, sirali_sutun: 'siparis' },
    grafik: null,
    dayanak: { kayit: 6, kur_yok: 0, veri_yok: [], kapsam_notu: null, notlar: [], uygulanmayan_suzgecler: [] },
    aralik: true, motor_tanimi: null, kilit: null, parametreler: [],
    secenekler: {
      sira,
      birim: birimli ? (sp.get('birim') ?? 'KG') : null,
      para_birimi: sira === 'fiyat' ? (sp.get('para_birimi') ?? 'TL') : null,
      birimler: birimli ? [{ deger: 'KG', urun: 4 }, { deger: 'AD', urun: 1 }] : [],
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
        return ok(rapor(url.searchParams))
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

function ekran(telefon = false) {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: telefon && q.includes('767'), media: q, onchange: null,
    addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false,
  }))
}
beforeEach(() => {
  window.localStorage.clear()
  ekran()
})
afterEach(() => vi.unstubAllGlobals())

const tabloAl = () => document.querySelector<HTMLElement>('table[aria-label="Rapor tablosu"]')
const basliklar = (t: HTMLElement) => [...t.querySelectorAll<HTMLElement>('thead tr.dui-gtable__headrow th')]
const ilkSutun = (t: HTMLElement) => [...t.querySelectorAll('tbody tr')].map((tr) => tr.querySelector('td, th')?.textContent)

describe('denetim B1/S4 — sıralama işareti sunucunun sütununda', () => {
  it('"↓" + aria-sort yalnız Sipariş başlığında (Harcama değil); Harcama başlığı tıklanınca satırlar Harcama’ya göre, işaret yalnız orada', async () => {
    mockServer(handler([]))
    renderApp(`${ADRES}&sira=siparis`)
    await waitFor(() => expect(tabloAl()).not.toBeNull())
    const t = tabloAl()!
    // yönlü işaret (asc/desc); sıralanabilen diğer başlıklar aria-sort="none"
    const isaretliler = (x: HTMLElement) => basliklar(x).filter((th) => /^(a|de)scending$/.test(th.getAttribute('aria-sort') ?? ''))
    const isaretli = isaretliler(t)
    expect(isaretli.map((th) => th.textContent?.replace(/\s*[↓↑]$/, ''))).toEqual(['Sipariş'])
    expect(isaretli[0]?.getAttribute('aria-sort')).toBe('descending')
    expect(isaretli[0]?.textContent).toContain('↓')
    expect(basliklar(t).find((th) => th.textContent?.startsWith('Harcama'))?.textContent).not.toMatch(/[↓↑]/)
    expect(ilkSutun(t)).toEqual(['Urun C', 'Urun A', 'Urun D'])
    // ilk tık azalan: Harcama 30.000 · 1.500 · 300
    fireEvent.click(basliklar(t).find((th) => th.textContent?.startsWith('Harcama'))!.querySelector('button.dui-table__sort')!)
    await waitFor(() => expect(ilkSutun(tabloAl()!)).toEqual(['Urun D', 'Urun A', 'Urun C']))
    const sonra = isaretliler(tabloAl()!)
    expect(sonra).toHaveLength(1)
    expect(sonra[0]?.textContent).toMatch(/^Harcama.*↓$/)
    expect(sonra[0]?.getAttribute('aria-sort')).toBe('descending')
    expect(basliklar(tabloAl()!).find((th) => th.textContent?.startsWith('Sipariş'))?.textContent).not.toMatch(/[↓↑]/)
  })

  it('telefon kartı: sağdaki değer sunucunun sıraladığı sütun (Sipariş), harcama değil', async () => {
    ekran(true)
    mockServer(handler([]))
    renderApp(`${ADRES}&sira=siparis`)
    const kartlar = await screen.findByTestId('rapor-kartlari')
    const ilk = kartlar.querySelector('li')!
    expect(ilk.querySelector('.dui-satirkart__deger')?.textContent).toBe('3')
  })
})

describe('denetim S5 — En pahalı: birim değişince para birimi sıfırlanır', () => {
  it('birim KG → AD: adresten ve API isteğinden para_birimi düşer (sunucu yeni birimde en sık PB’yi seçer)', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp(`${ADRES}&sira=fiyat&birim=KG&para_birimi=USD`)
    const birim = await screen.findByRole('combobox', { name: 'Birim' })
    await waitFor(() => expect(istek(calls).searchParams.get('para_birimi')).toBe('USD'))
    fireEvent.change(birim, { target: { value: 'AD' } })
    await waitFor(() => expect(loc()).toContain('birim=AD'))
    expect(loc()).not.toContain('para_birimi=')
    await waitFor(() => expect(istek(calls).searchParams.get('birim')).toBe('AD'))
    expect(istek(calls).searchParams.has('para_birimi')).toBe(false)
  })
})
