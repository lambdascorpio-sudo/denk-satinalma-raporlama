// Tur 41 P — Dönem satınalma özeti parametre şeridi: dönem (hızlı çeyrek), evrak tipi (veriden), ilk N, hizmet ürün
// grupları (kategori ağacından, aramalı); hepsi adreste, API'ye/Excel'e aynı değerle; kardeş kişi raporu bağlantısı;
// zamanlama kapsamı aralık + n + hizmet taşır. Uydurma fixture.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, excelOgesi, mockServer, renderApp, type Handler } from './harness'
import {
  buCeyrek,
  ceyrekAraligi,
  gecenCeyrek,
  hazirOku,
  hizmetOku,
  ilkNOku,
  urunGrubuAra,
  urunGruplariDuz,
  zamanlamaKapsami,
} from '../pages/raporlar/hazir'

const ok = (body: unknown) => ({ status: 200, body })
const loc = () => decodeURIComponent(screen.getByTestId('location').textContent ?? '')

const AGAC = {
  tree: [
    { id: 1, name: 'Hammadde', children: [] },
    { id: 2, name: 'Hizmetler', children: [{ id: 3, name: 'Bakım', children: [] }] },
  ],
}

const KATALOG = {
  konular: [
    { anahtar: 'teklif', ad: 'Teklif', raporlar: [{ id: 'donem-ozeti', soru: 'Dönem satınalma özeti: ürünler?', aciklama: '' }] },
    { anahtar: 'ekip', ad: 'Ekip', raporlar: [{ id: 'donem-ozeti-kisi', soru: 'Dönem satınalma özeti: satınalmacı?', aciklama: '' }] },
  ],
}

function rapor(id: string) {
  return {
    id,
    konu: id === 'donem-ozeti' ? 'teklif' : 'ekip',
    soru: id === 'donem-ozeti' ? 'Dönem satınalma özeti: ürünler?' : 'Dönem satınalma özeti: satınalmacı?',
    aciklama: '',
    cevap: 'Uyd cevap',
    sayilar: [],
    tablo: null,
    grafik: null,
    dayanak: { kayit: 3, kur_yok: 0, veri_yok: [], kapsam_notu: 'Dönem 01.07.2025–30.09.2025', notlar: [], uygulanmayan_suzgecler: [] },
    aralik: true,
    motor_tanimi: null,
    kilit: null,
    parametreler: [
      { ad: 'Dönem', deger: '01.07.2025–30.09.2025' },
      { ad: 'İlk N ürün', deger: '5' },
    ],
  }
}

function handler(calls: URL[], katalog: unknown = KATALOG): Handler {
  return (url) => {
    calls.push(url)
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/raporlar/katalog':
        return ok(katalog)
      case '/api/raporlar/hazir/donem-ozeti':
        return ok(rapor('donem-ozeti'))
      case '/api/raporlar/hazir/donem-ozeti-kisi':
        return ok(rapor('donem-ozeti-kisi'))
      case '/api/categories/':
        return ok(AGAC)
      case '/api/filters/fields':
        return ok({ fields: [{ field: 'evrak_tipi', label: 'Sipariş tipi' }] })
      case '/api/filters/values':
        return ok({ label: 'Sipariş tipi', total: 30, values: [{ value: 'PO001', count: 20 }, { value: 'PO002', count: 10 }], empty: { count: 0 } })
      case '/api/filters/count':
        return ok({ orders: 30 })
    }
    return undefined
  }
}

const Q3 = '/raporlar/hazir/donem-ozeti?bas=2025-07-01&bit=2025-09-30&f=evrak_tipi:PO001'

function ekran(telefon: boolean) {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: telefon && /max-width/.test(q),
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
  ekran(false)
})
afterEach(() => vi.unstubAllGlobals())

describe('dönem parametreleri — saf mantık', () => {
  it('çeyrek aralıkları (iki uç dahil) ve bu/geçen çeyrek; ocakta geçen çeyrek geçen yılın Q4ü', () => {
    expect(ceyrekAraligi(2025, 1)).toEqual({ bas: '2025-01-01', bit: '2025-03-31' })
    expect(ceyrekAraligi(2025, 2)).toEqual({ bas: '2025-04-01', bit: '2025-06-30' })
    expect(ceyrekAraligi(2025, 3)).toEqual({ bas: '2025-07-01', bit: '2025-09-30' })
    expect(ceyrekAraligi(2025, 4)).toEqual({ bas: '2025-10-01', bit: '2025-12-31' })
    expect(buCeyrek(new Date(2026, 9, 6))).toEqual(ceyrekAraligi(2026, 4))
    expect(gecenCeyrek(new Date(2026, 9, 6))).toEqual(ceyrekAraligi(2026, 3))
    expect(gecenCeyrek(new Date(2026, 1, 1))).toEqual(ceyrekAraligi(2025, 4))
  })
  it('ilk N 1–50 tamsayı; hizmet tekrarsız sıralı pozitif kimlik, bozuk düşer', () => {
    expect(ilkNOku('8')).toBe(8)
    expect(ilkNOku('50')).toBe(50)
    for (const v of ['0', '51', 'x', '3.5', '', null]) expect(ilkNOku(v)).toBeNull()
    expect(hizmetOku(['3', '2', 'x', '3', '0', '-1'])).toEqual([2, 3])
  })
  it('kategori ağacı düzleşir (yol ile); arama yolda da arar, seçili olan aramada kalır', () => {
    const g = urunGruplariDuz(AGAC)
    expect(g.map((x) => [x.id, x.derinlik, x.yol])).toEqual([[1, 0, ''], [2, 0, ''], [3, 1, 'Hizmetler']])
    expect(urunGrubuAra(g, 'bakim').map((x) => x.id)).toEqual([3])
    expect(urunGrubuAra(g, 'hizmet').map((x) => x.id)).toEqual([2, 3])
    expect(urunGrubuAra(g, 'bakim', [1]).map((x) => x.id)).toEqual([1, 3])
    expect(urunGruplariDuz(null)).toEqual([])
  })
  it('yanıttaki parametreler okunur; eski sunucuda boş', () => {
    expect(hazirOku(rapor('donem-ozeti'))?.parametreler).toEqual([{ ad: 'Dönem', deger: '01.07.2025–30.09.2025' }, { ad: 'İlk N ürün', deger: '5' }])
    expect(hazirOku({ ...rapor('donem-ozeti'), parametreler: undefined })?.parametreler).toEqual([])
  })
  it('zamanlama kapsamı: aralık + n + hizmet yalnız doluysa; yıl yalnız sabit dönemde', () => {
    const sayfa = { firma: 3, yil: 2025, f: ['evrak_tipi:PO001'] }
    expect(zamanlamaKapsami(sayfa, 'sabit', { bas: '2025-07-01', bit: '2025-09-30', n: 5, hizmet: [2] })).toEqual({
      firma: 3, yil: 2025, f: ['evrak_tipi:PO001'], bas: '2025-07-01', bit: '2025-09-30', n: 5, hizmet: [2],
    })
    expect(zamanlamaKapsami(sayfa, 'bu_yil')).toEqual({ firma: 3, yil: null, f: ['evrak_tipi:PO001'] })
    expect(zamanlamaKapsami(sayfa, 'sabit', { bas: '2025-07-01', hizmet: [] })).toEqual({ firma: 3, yil: 2025, f: ['evrak_tipi:PO001'] })
  })
})

describe('dönem özeti sayfası — parametre şeridi', () => {
  it('adresteki dönem/evrak/n/hizmet API ve Excel isteğine aynen gider; dayanakta parametreler', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp(`${Q3}&n=5&hizmet=2`)
    await screen.findByTestId('rapor-cevap')
    const istek = calls.find((u) => u.pathname === '/api/raporlar/hazir/donem-ozeti')!
    expect(istek.searchParams.get('bas')).toBe('2025-07-01')
    expect(istek.searchParams.get('bit')).toBe('2025-09-30')
    expect(istek.searchParams.get('n')).toBe('5')
    expect(istek.searchParams.getAll('hizmet')).toEqual(['2'])
    expect(istek.searchParams.getAll('f')).toEqual(['evrak_tipi:PO001'])
    const excel = excelOgesi().getAttribute('data-url') ?? ''
    expect(excel).toContain('/api/raporlar/hazir/donem-ozeti.xlsx')
    expect(excel).toContain('n=5')
    expect(excel).toContain('hizmet=2')
    expect(excel).toContain('bas=2025-07-01')
    expect(screen.getByTestId('rapor-parametreler')).toHaveTextContent('Dönem: 01.07.2025–30.09.2025 · İlk N ürün: 5')
    const serit = screen.getByTestId('donem-parametreleri')
    expect(within(serit).getByLabelText('İlk N ürün')).toHaveValue('5')
    await waitFor(() => expect(within(serit).getByTestId('donem-hizmet-etiket')).toHaveTextContent('Hizmet grupları: Hizmetler'))
    expect(within(serit).getByTestId('donem-evrak-etiket')).toHaveTextContent('Evrak tipi: PO001')
    // kardeş rapor: aynı adres parametreleri
    expect(within(serit).getByTestId('donem-kardes').getAttribute('href')).toBe(`/raporlar/hazir/donem-ozeti-kisi?bas=2025-07-01&bit=2025-09-30&f=evrak_tipi:PO001&n=5&hizmet=2`)
  })

  // Tur 88-C (karar: "liste yapamadın mı?"): çeyrek düğmeleri şeridi sarkıtıyordu → tek satır seçici "Çeyrek: 2025 Q3 ▾"
  it('hızlı çeyrek: Q1 seçilince adreste o yılın ilk çeyreği; seçili çeyrek seçicide görünür', async () => {
    mockServer(handler([]))
    renderApp(Q3)
    await screen.findByTestId('rapor-cevap')
    const sec = screen.getByRole('combobox', { name: 'Çeyrek' }) as HTMLSelectElement
    expect(sec.selectedOptions[0]?.textContent).toBe('Çeyrek: 2025 Q3')
    expect(screen.queryByRole('button', { name: '2025 Q1' })).toBeNull()
    fireEvent.change(sec, { target: { value: 'Q1' } })
    await waitFor(() => expect(loc()).toContain('bas=2025-01-01&bit=2025-03-31'))
    expect((screen.getByRole('combobox', { name: 'Çeyrek' }) as HTMLSelectElement).selectedOptions[0]?.textContent).toBe('Çeyrek: 2025 Q1')
  })

  // Tur 87 (karar: "N sayıyı elle yazalım"): sayı kutusu "İlk [N] ürün"; yazarken adres değişmez, Enter / odak kaybında uygulanır
  it('ilk N: elle yazılır; Enter/odak kaybında adrese; geçersizde eski değer kalır ve neden yazar; 8 adresten kalkar', async () => {
    mockServer(handler([]))
    renderApp(Q3 + '&n=12')
    await screen.findByTestId('rapor-cevap')
    const n = screen.getByLabelText('İlk N ürün')
    expect(n).toHaveValue('12')
    fireEvent.change(n, { target: { value: '20' } })
    expect(loc()).toContain('n=12')                       // her tuşta adres değişmez
    fireEvent.keyDown(n, { key: 'Enter' })
    await waitFor(() => expect(loc()).toContain('n=20'))
    fireEvent.change(screen.getByLabelText('İlk N ürün'), { target: { value: '70' } })
    fireEvent.keyDown(screen.getByLabelText('İlk N ürün'), { key: 'Enter' })
    expect(await screen.findByTestId('ilk-n-neden')).toHaveTextContent('1–50 arası')
    expect(screen.getByLabelText('İlk N ürün')).toHaveValue('20')
    expect(loc()).toContain('n=20')
    fireEvent.change(screen.getByLabelText('İlk N ürün'), { target: { value: '8' } })
    fireEvent.blur(screen.getByLabelText('İlk N ürün'))
    await waitFor(() => expect(loc()).not.toContain('n='))
  })

  it('evrak tipi: seçenekler veriden; ikinci tip eklenir (aynı f parametresi, VEYA)', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp(Q3)
    await screen.findByTestId('rapor-cevap')
    fireEvent.click(screen.getByRole('button', { name: 'Evrak tipi: PO001' }))
    const panel = await screen.findByTestId('donem-evrak')
    expect(calls.some((u) => u.pathname === '/api/filters/values' && u.searchParams.get('field') === 'evrak_tipi')).toBe(true)
    fireEvent.click(within(panel).getByRole('checkbox', { name: /PO002/ }))
    fireEvent.click(within(panel).getByTestId('donem-evrak-uygula'))
    await waitFor(() => expect(loc()).toContain('f=evrak_tipi:PO001|PO002'))
  })

  it('hizmet grupları: aramayla bulunur, seçim adrese tekrarlanabilir kimlik olarak yazılır', async () => {
    mockServer(handler([]))
    renderApp(Q3)
    await screen.findByTestId('rapor-cevap')
    fireEvent.click(screen.getByRole('button', { name: /Hizmet sayılacak ürün grupları: seçilmedi/ }))
    const panel = await screen.findByTestId('donem-hizmet')
    await within(panel).findByRole('checkbox', { name: /Hammadde/ })
    fireEvent.change(within(panel).getByLabelText('Ürün grubu ara'), { target: { value: 'bakım' } })
    expect(within(panel).queryByRole('checkbox', { name: /Hammadde/ })).toBeNull()
    fireEvent.click(within(panel).getByRole('checkbox', { name: /Bakım/ }))
    fireEvent.click(within(panel).getByTestId('donem-hizmet-uygula'))
    await waitFor(() => expect(loc()).toContain('hizmet=3'))
  })

  it('kişi raporu: dönem + evrak paylaşılır, ilk N/hizmet yok; kardeş katalogda yoksa bağlantı yok', async () => {
    mockServer(handler([], { konular: [KATALOG.konular[1]] }))
    renderApp('/raporlar/hazir/donem-ozeti-kisi?bas=2025-07-01&bit=2025-09-30')
    await screen.findByTestId('rapor-cevap')
    const serit = screen.getByTestId('donem-parametreleri')
    expect(within(serit).queryByLabelText('İlk N ürün')).toBeNull()
    expect(within(serit).queryByTestId('donem-hizmet-etiket')).toBeNull()
    expect(within(serit).getByTestId('donem-evrak-etiket')).toBeInTheDocument()
    expect(within(serit).queryByTestId('donem-kardes')).toBeNull()
  })

  it('zamanla: sayfadaki aralık Sabit aralık seçilince dolu gelir; n + hizmet yazılır', async () => {
    mockServer(handler([]))
    renderApp(`${Q3}&n=5&hizmet=2`)
    await screen.findByTestId('rapor-cevap')
    fireEvent.click(screen.getByRole('button', { name: 'Zamanla' }))
    const not = await screen.findByTestId('zamanla-donem')
    expect(not).toHaveTextContent('ilk 5 ürün')
    expect(not).toHaveTextContent('1 hizmet grubu')
    const kutu = within(not).getByRole('combobox', { name: 'Dönem' }) as HTMLSelectElement
    expect(kutu.value).toBe('gecen_hafta')
    fireEvent.change(kutu, { target: { value: 'sabit' } })
    expect((within(not).getByLabelText('Başlangıç tarihi') as HTMLInputElement).value).toBe('01.07.2025')
    expect((within(not).getByLabelText('Bitiş tarihi') as HTMLInputElement).value).toBe('30.09.2025')
  })

  it('başka hazır raporda şerit yok', async () => {
    mockServer((url) => (url.pathname === '/api/raporlar/hazir/tedarikci-harcama' ? ok({ ...rapor('donem-ozeti'), id: 'tedarikci-harcama' }) : handler([])(url, {})))
    renderApp('/raporlar/hazir/tedarikci-harcama')
    await screen.findByTestId('rapor-cevap')
    expect(screen.queryByTestId('donem-parametreleri')).toBeNull()
  })
})
