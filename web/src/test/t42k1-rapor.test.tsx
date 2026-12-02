// Tur 42 K1 — kayan çeyrek (zamanlama + rapor oluşturucu), hazır rapor Raporlarım'a kayıt (parametreleriyle), teslim süresi
// kırılımı ve parçalı alım eşikleri adreste. Uydurma fixture.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import {
  buCeyrek,
  ceyrekKodu,
  gecenCeyrek,
  hazirKayitAdresi,
  hazirKayitGovdesi,
  hazirKayitOku,
  kirilimOku,
  tamOku,
  PARCALI_EN_AZ,
  PARCALI_GUN,
  zamanlamaKapsami,
} from '../pages/raporlar/hazir'
import { zamanlamaOku } from '../pages/raporlar/paylasim'
import { donemKodu, hazirDonemler } from '../pages/raporlar/sihirbaz'

const ok = (body: unknown) => ({ status: 200, body })
const loc = () => decodeURIComponent(screen.getByTestId('location').textContent ?? '')
const bugun = new Date()
const GC = gecenCeyrek(bugun)

function rapor(id: string, aralik = true) {
  return {
    id,
    konu: 'teslim',
    soru: `Soru ${id}`,
    aciklama: '',
    cevap: 'Uyd cevap',
    sayilar: [],
    tablo: null,
    grafik: null,
    dayanak: { kayit: 3, kur_yok: 0, veri_yok: [], kapsam_notu: null, notlar: [], uygulanmayan_suzgecler: [] },
    aralik,
    motor_tanimi: null,
    kilit: null,
    parametreler: [],
  }
}

function handler(): Handler {
  return (url, init) => {
    if (url.pathname === '/api/raporlar' && init.method === 'POST') return ok({ id: 9, name: 'x', taban: 'hazir' })
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/raporlar/katalog':
        return ok({ konular: [] })
      case '/api/raporlar':
        return ok([])
      case '/api/raporlar/hazir/teslim-sozu':
        return ok(rapor('teslim-sozu'))
      case '/api/raporlar/hazir/parcali-alim':
        return ok(rapor('parcali-alim'))
      case '/api/raporlar/hazir/fiyat-artis':
        return ok(rapor('fiyat-artis', false))
      case '/api/raporlar/hazir/donem-ozeti':
        return ok({ ...rapor('donem-ozeti'), konu: 'teklif' })
      case '/api/categories/':
        return ok({ tree: [] })
      case '/api/filters/values':
        return ok({ label: 'Sipariş tipi', total: 30, values: [{ value: 'PO001', count: 20 }], empty: { count: 0 } })
      case '/api/filters/fields':
        return ok({ fields: [{ field: 'evrak_tipi', label: 'Sipariş tipi' }] })
      case '/api/filters/count':
        return ok({ orders: 30 })
    }
    return undefined
  }
}

function ekran() {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: false,
    media: q,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }))
}
beforeEach(() => {
  window.localStorage.clear()
  ekran()
})
afterEach(() => vi.unstubAllGlobals())

describe('saf mantık', () => {
  it('aralık bu/geçen çeyreğe eşitse kayan kod; değilse null', () => {
    const d = new Date(2026, 9, 7)
    expect(ceyrekKodu({ bas: '2026-10-01', bit: '2026-12-31' }, d)).toBe('bu_ceyrek')
    expect(ceyrekKodu({ bas: '2026-07-01', bit: '2026-09-30' }, d)).toBe('gecen_ceyrek')
    expect(ceyrekKodu({ bas: '2025-07-01', bit: '2025-09-30' }, d)).toBeNull()
    expect(ceyrekKodu(null, d)).toBeNull()
  })
  it('zamanlama kapsamı: kayan çeyrekte saklı aralık gitmez; kırılım/pencere taşınır', () => {
    const sayfa = { firma: null, yil: 2026, f: [] }
    const ek = { bas: '2026-07-01', bit: '2026-09-30', n: 5, kirilim: 'urun', gun: 10, en_az: 3 }
    expect(zamanlamaKapsami(sayfa, 'gecen_ceyrek', ek)).toEqual({ firma: null, yil: null, f: [], n: 5, kirilim: 'urun', gun: 10, en_az: 3 })
    expect(zamanlamaKapsami(sayfa, 'sabit', ek)).toMatchObject({ bas: '2026-07-01', bit: '2026-09-30', yil: 2026 })
  })
  it('kırılım ve eşik adres doğrulaması', () => {
    expect(kirilimOku('urun')).toBe('urun')
    expect(kirilimOku('x')).toBeNull()
    expect(tamOku('7', PARCALI_GUN)).toBe(7)
    for (const v of ['0', '366', 'x', '', null]) expect(tamOku(v, PARCALI_GUN)).toBeNull()
    expect(tamOku('1', PARCALI_EN_AZ)).toBeNull()
    expect(tamOku('2', PARCALI_EN_AZ)).toBe(2)
  })
  it('hazır kayıt: okunur, adresi parametreleri taşır; gövde kayan çeyrekte aralık göndermez', () => {
    const h = hazirKayitOku({ id: 'donem-ozeti', soru: 'S', kayan: 'gecen_ceyrek', bas: '2026-07-01', bit: '2026-09-30', firma: 2, yil: null, f: ['evrak_tipi:PO001'], n: 5, hizmet: [3], kirilim: null, gun: null, en_az: null })
    expect(h).not.toBeNull()
    const a = hazirKayitAdresi(h!)
    expect(a.pathname).toBe('/raporlar/hazir/donem-ozeti')
    const sp = new URLSearchParams(a.search)
    expect([sp.get('firma'), sp.get('bas'), sp.get('bit'), sp.get('n'), sp.getAll('hizmet'), sp.getAll('f'), sp.get('yil')]).toEqual(['2', '2026-07-01', '2026-09-30', '5', ['3'], ['evrak_tipi:PO001'], null])
    expect(hazirKayitOku({ soru: 'x' })).toBeNull()
    const sayfa = { firma: null, yil: 2026, f: [] }
    expect(hazirKayitGovdesi('donem-ozeti', sayfa, { bas: '2026-07-01', bit: '2026-09-30', n: 5 }, 'gecen_ceyrek')).toEqual({ id: 'donem-ozeti', firma: null, f: [], kayan: 'gecen_ceyrek', n: 5 })
    expect(hazirKayitGovdesi('donem-ozeti', sayfa, { bas: '2026-07-01', bit: '2026-09-30' }, null)).toEqual({ id: 'donem-ozeti', firma: null, f: [], bas: '2026-07-01', bit: '2026-09-30' })
    expect(hazirKayitGovdesi('parcali-alim', sayfa, { gun: 10, en_az: 3 }, null)).toEqual({ id: 'parcali-alim', firma: null, f: [], yil: 2026, gun: 10, en_az: 3 })
  })
  it('zamanlama satırı kayan çeyreği okur; sihirbazda geçen çeyrek çipi', () => {
    expect(zamanlamaOku({ id: 1, kayan_donem: 'gecen_ceyrek' })?.kayanDonem).toBe('gecen_ceyrek')
    const d = new Date(2026, 1, 10)
    expect(hazirDonemler(d).find((x) => x.kod === 'gecen_ceyrek')?.aralik).toEqual({ bas: '2025-10-01', bit: '2025-12-31' })
    expect(donemKodu({ bas: '2025-10-01', bit: '2025-12-31' }, d)).toBe('gecen_ceyrek')
  })
})

describe('ekran', () => {
  it('teslim süresi: kırılım adreste ve API sorgusunda; hızlı çeyrek düğmesi', async () => {
    const { calls } = mockServer(handler())
    renderApp('/raporlar/hazir/teslim-sozu')
    await screen.findByTestId('rapor-cevap')
    const serit = screen.getByTestId('rapor-secenekleri')
    fireEvent.change(within(serit).getByRole('combobox', { name: 'Kırılım' }), { target: { value: 'urun' } })
    await waitFor(() => expect(loc()).toContain('kirilim=urun'))
    await waitFor(() => expect(calls.some((c) => c.path === '/api/raporlar/hazir/teslim-sozu' && c.search.includes('kirilim=urun'))).toBe(true))
    await waitFor(() => expect(calls.filter((c) => c.path === '/api/raporlar/hazir/teslim-sozu').length).toBeGreaterThan(1))
    fireEvent.click(within(await screen.findByTestId('rapor-secenekleri')).getByRole('button', { name: 'Geçen çeyrek' }))
    await waitFor(() => expect(loc()).toContain(`bas=${GC.bas}`))
  })

  it('parçalı alım: pencere ve en az sipariş adrese; varsayılan yazılmaz', async () => {
    const { calls } = mockServer(handler())
    renderApp('/raporlar/hazir/parcali-alim')
    await screen.findByTestId('rapor-cevap')
    const gun = screen.getByLabelText('Pencere (gün)')
    expect(gun).toHaveValue(7)
    fireEvent.change(gun, { target: { value: '14' } })
    fireEvent.blur(gun)
    await waitFor(() => expect(loc()).toContain('gun=14'))
    const enAz = screen.getByLabelText('En az sipariş')
    expect(enAz).toHaveValue(2)
    fireEvent.change(enAz, { target: { value: '1' } })
    fireEvent.blur(enAz)
    expect(loc()).not.toContain('en_az')                                   // 1 geçersiz → adrese yazılmaz
    await waitFor(() => expect(calls.some((c) => c.path === '/api/raporlar/hazir/parcali-alim' && c.search.includes('gun=14'))).toBe(true))
  })

  it('aralık almayan raporda hızlı çeyrek yok', async () => {
    mockServer(handler())
    renderApp('/raporlar/hazir/fiyat-artis')
    await screen.findByTestId('rapor-cevap')
    expect(screen.queryByTestId('rapor-secenekleri')).toBeNull()
  })

  it('zamanla: aralık geçen çeyrekse varsayılan kayan çeyrek; seçeneklerin başında sabit aralık', async () => {
    const { calls } = mockServer((url, init) => (url.pathname === '/api/raporlar/zamanlamalar' && init.method === 'POST' ? ok({ id: 1, kayan_donem: 'gecen_ceyrek' }) : url.pathname === '/api/raporlar/alicilar' ? ok({ kullanicilar: [{ id: 1, ad: 'admin', kisi: 1 }], profiller: [] }) : handler()(url, init)))
    renderApp(`/raporlar/hazir/teslim-sozu?bas=${GC.bas}&bit=${GC.bit}&kirilim=urun`)
    await screen.findByTestId('rapor-cevap')
    fireEvent.click(screen.getByRole('button', { name: 'Zamanla' }))
    const sec = await screen.findByTestId('zamanla-donem')
    const kutu = within(sec).getByRole('combobox', { name: 'Dönem' }) as HTMLSelectElement
    expect(kutu.value).toBe('gecen_ceyrek')
    expect(kutu.options[0]?.textContent).toBe('Sabit aralık')
    expect(calls.filter((c) => c.method === 'POST')).toEqual([])
  })

  it('Raporlarım’a kaydet: geçen çeyrek kayan, parametrelerle POST', async () => {
    const { calls } = mockServer(handler())
    renderApp(`/raporlar/hazir/donem-ozeti?bas=${GC.bas}&bit=${GC.bit}&n=5&f=evrak_tipi:PO001`)
    await screen.findByTestId('rapor-cevap')
    fireEvent.click(within(screen.getByTestId('rapor-eylem-cubugu')).getByRole('button', { name: 'Kaydet' }))
    const d = await screen.findByTestId('hazir-kaydet')
    expect((within(d).getByRole('combobox', { name: 'Kayıt dönemi' }) as HTMLSelectElement).value).toBe('kayan')
    fireEvent.change(within(d).getByLabelText('Rapor adı'), { target: { value: 'Q özet' } })
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Kaydet' }))
    await screen.findByText('Kaydedildi')
    const post = calls.find((c) => c.method === 'POST' && c.path === '/api/raporlar')
    expect(post?.body).toEqual({ name: 'Q özet', hazir: { id: 'donem-ozeti', firma: null, f: ['evrak_tipi:PO001'], kayan: 'gecen_ceyrek', n: 5 } })
  }, 20000)

  it('Raporlarım: hazır kayıt hazır rapor sayfasına parametreleriyle açılır', async () => {
    const BC = buCeyrek(bugun)
    mockServer((url, init) => (url.pathname === '/api/raporlar' && (init.method ?? 'GET') === 'GET'
      ? ok([{ id: 7, name: 'Bu çeyrek teslim', taban: 'hazir', tanim: null, mine: true, owner: 'admin', dropped: 0,
             hazir: { id: 'teslim-sozu', soru: 'S', kayan: 'bu_ceyrek', bas: BC.bas, bit: BC.bit, firma: null, yil: null, f: [], n: null, hizmet: [], kirilim: 'urun', gun: null, en_az: null } }])
      : handler()(url, init)))
    renderApp('/raporlar')
    fireEvent.click(await screen.findByRole('radio', { name: 'Raporlarım' }))
    const bag = await screen.findByRole('link', { name: 'Bu çeyrek teslim' })
    expect(bag).toHaveAccessibleDescription(/^Hazır rapor · Bu çeyrek/)
    fireEvent.click(bag)
    await waitFor(() => expect(loc()).toContain('/raporlar/hazir/teslim-sozu'))
    expect(loc()).toContain(`bas=${BC.bas}`)
    expect(loc()).toContain('kirilim=urun')
  })
})
