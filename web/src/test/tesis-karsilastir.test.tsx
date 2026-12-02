import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, useLocation, useSearchParams } from 'react-router'
import { TESIS_SEKMESI } from '../pages/AnalizlerPage'
import { TesisKarsilastirPage, farkHesapla, karisikAdresi, olcuMetni } from '../pages/TesisKarsilastirPage'
import { TESIS_ALANI } from '../shell/filters'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler } from './harness'

/**
 * Tur 77 Tesis karşılaştırma ekranı. Fixture UYDURMA. Sayıların kendisi sunucuda (pytest); burada ekranın Fark hesabı, veri yok ile
 * 0 ayrımı, kapı, tek yetkili, 2-6 sınırı, firma değişimi, Karışık adresi ve 403 çıkışı sınanır.
 */
afterEach(() => vi.unstubAllGlobals())

const UC = '/api/karsilastir/tesis'
const LISTE = '/api/analytics/tesisler'
const TESISLER = [
  { tesis_id: 1, company_id: 3, tesis: 'A1 / Bir', item_count: 90 },
  { tesis_id: 2, company_id: 3, tesis: 'A1 / İki', item_count: 80 },
  { tesis_id: 3, company_id: 3, tesis: 'A1 / Üç', item_count: 70 },
  { tesis_id: 4, company_id: 4, tesis: 'B2 / Dört', item_count: 100 },
  { tesis_id: 5, company_id: 4, tesis: 'B2 / Beş', item_count: 60 },
  { tesis_id: 6, company_id: 5, tesis: 'C3 / Altı', item_count: 50 },
  { tesis_id: 7, company_id: 6, tesis: 'D4 / Yedi', item_count: 40 },
]
const HARF = 'ABCDEF'
const ok = (body: unknown) => ({ status: 200, body })

function yanit(ids: number[], degerler?: (number | null)[], karisik = 0) {
  const sutunlar = ids.map((id, i) => ({ tesis_id: id, tesis: `Tesis ${id}`, harf: HARF[i], firma: 'X', kalem: 10 }))
  return {
    sutunlar,
    satirlar: [
      { grup: 'Hacim' },
      { anahtar: 'kalem', etiket: 'Kalem sayısı', birim: 'adet', yon: null, isaretli: false, degerler: ids.map((_, i) => ({ deger: degerler ? (degerler[i] ?? null) : 5, dayanak: '10 kalem', kalem: 10 })) },
    ],
    ozet: { tesis_sayisi: ids.length, firma_sayisi: 1, kalem: 10, son_veri: '2026-01-02' },
    donem: { yil: null, ilk: '2026-01-01', son: '2026-01-02', tarihsiz_kalem: 0, kural: '' },
    yillar: [2026],
    atanmamis: { kalem: 0, tutar_try: 0, tum_donem_kalem: 0 },
    karisik: { siparis: karisik, sutunlar: karisik ? [{ harf: 'A', siparis: karisik, tutar_try: 100 }] : [] },
    basis: {},
  }
}

function sunucu(o: { tesisler?: typeof TESISLER; acik?: boolean; degerler?: (number | null)[]; karisik?: number; ucRed?: boolean; listeRed?: boolean } = {}): Handler {
  const liste = o.tesisler ?? TESISLER
  return (url) => {
    if (url.pathname === LISTE) {
      if (o.listeRed) return { status: 403, body: { detail: 'Bu firmanın verisini görme yetkiniz yok' } }
      const firma = url.searchParams.get('company_id')
      return ok({ tesisler: liste.filter((t) => !firma || String(t.company_id) === firma), basis: { boyut_acik: o.acik ?? true } })
    }
    if (url.pathname === UC) {
      if (o.ucRed) return { status: 403, body: { detail: 'Bu tesisin verisini görme yetkiniz yok' } }
      return ok(yanit(url.searchParams.getAll('tesis').map(Number), o.degerler, o.karisik))
    }
    return undefined
  }
}

function Konum() {
  const l = useLocation()
  return <output data-testid="konum">{l.pathname + l.search}</output>
}
function FirmaDugmesi() {
  const [, setSp] = useSearchParams()
  const yaz = (f: string) => setSp((p) => { const n = new URLSearchParams(p); n.set('firma', f); return n })
  return <><button onClick={() => yaz('3')}>firma-3</button><button onClick={() => yaz('6')}>firma-6</button></>
}
function ac(adres: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[`/analizler/tesis-karsilastirma${adres}`]}>
        <FirmaDugmesi />
        <TesisKarsilastirPage />
        <Konum />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}
const adresTesis = () => new URLSearchParams((screen.getByTestId('konum').textContent ?? '').split('?')[1] ?? '').getAll('tesis').map(Number)
const ucIstekleri = (calls: { path: string; search: string }[]) => calls.filter((c) => c.path === UC).map((c) => new URLSearchParams(c.search).getAll('tesis').map(Number))
const olcu = (degerler: (number | null)[], birim = 'adet') => ({ anahtar: 'x', etiket: 'X', birim, yon: null, isaretli: false, degerler: degerler.map((deger) => ({ deger })) })
const SUTUN = [1, 2, 3].map((id, i) => ({ tesis_id: id, tesis: `T${id}`, harf: HARF[i] ?? '', firma: 'X', kalem: 1 }))

describe('Fark hesabı', () => {
  it('en yüksek eksi en düşük; yüzde puan olarak yazılır', () => {
    expect(farkHesapla(olcu([10, 4, 7]), SUTUN)).toEqual({ metin: '6', alt: 'A - B' })
    expect(farkHesapla(olcu([46.3, 43.5, 44], '%'), SUTUN).metin).toBe('2,8 puan')
  })
  it('veri yok hesaba girmez, adı altta söylenir; 0 hesaba girer', () => {
    expect(farkHesapla(olcu([10, null, 4]), SUTUN)).toEqual({ metin: '6', alt: 'A - C · B veri yok' })
    expect(farkHesapla(olcu([0, null, 7]), SUTUN)).toEqual({ metin: '7', alt: 'C - A · B veri yok' })
  })
  it('dolu değer ikiden azsa Fark ölçülemez, 0 yazılmaz', () => {
    expect(farkHesapla(olcu([null, 5, null]), SUTUN)).toEqual({ metin: '—', alt: 'A, C veri yok' })
    expect(farkHesapla(olcu([null, null, null]), SUTUN).metin).toBe('—')
  })
})

describe('veri yok ile 0 ayrı', () => {
  it('olcuMetni: null veri yok, 0 sıfır', () => {
    expect(olcuMetni(null, 'TL')).toBe('veri yok')
    expect(olcuMetni(0, 'adet')).toBe('0')
    expect(olcuMetni(0, 'TL')).not.toBe('veri yok')
  })
  it('hücrede deger 0 "0" yazar, kalemsiz hücre "veri yok" yazar', async () => {
    mockServer(sunucu({ degerler: [0, null, 7] }))
    ac('?tesis=1&tesis=2&tesis=3')
    const satir = (await screen.findByText('Kalem sayısı')).closest('[role=row]') as HTMLElement
    const hucre = within(satir).getAllByRole('cell')
    expect(hucre[0]?.querySelector('.dui-tk-deger')?.textContent).toBe('0')
    expect(hucre[0]?.textContent).not.toContain('veri yok')
    expect(hucre[1]?.textContent).toContain('veri yok')
    expect(hucre[1]?.querySelector('.dui-tk-deger')).toBeNull()
    expect(hucre[3]?.querySelector('.dui-tk-deger')?.textContent).toBe('7')
  })
})

describe('kapı', () => {
  const uygulama = (acik: boolean): Handler => {
    const alt = sunucu({ acik, tesisler: acik ? TESISLER : [] })
    return (url) => {
      if (url.pathname === '/api/auth/me') return ok(ADMIN)
      if (url.pathname === '/api/analytics/companies') return ok(COMPANIES)
      if (url.pathname === '/api/analytics/kpis') return ok(KPIS)
      return alt(url, {})
    }
  }
  it('kapalı: sekme yok, adres Analizler girişine döner, tesis süzgeci düşer, uç sorulmaz', async () => {
    const { calls } = mockServer(uygulama(false))
    renderApp('/analizler/tesis-karsilastirma?tesis=1&tesis=2&yil=2026')
    await waitFor(() => expect(screen.getByTestId('location').textContent).toBe('/analizler/harcama?yil=2026'))
    const sub = await screen.findByRole('navigation', { name: 'Analizler' })
    expect(within(sub).queryByRole('link', { name: TESIS_SEKMESI.label })).toBeNull()
    expect(calls.some((c) => c.path === UC)).toBe(false)
  })
  it('açık: sekme görünür', async () => {
    mockServer(uygulama(true))
    renderApp('/analizler/harcama')
    const sub = await screen.findByRole('navigation', { name: 'Analizler' })
    expect(await within(sub).findByRole('link', { name: TESIS_SEKMESI.label })).toBeInTheDocument()
  })
})

describe('tek yetkili ve 2-6 sınırı', () => {
  it('tek yetkili tesis: dürüst durum, uç sorulmaz, adrese seçim yazılmaz', async () => {
    const { calls } = mockServer(sunucu({ tesisler: TESISLER.slice(0, 1) }))
    ac('')
    expect(await screen.findByText('Karşılaştıracak en az iki tesis gerekir')).toBeInTheDocument()
    expect(ucIstekleri(calls)).toEqual([])
    expect(adresTesis()).toEqual([])
  })
  it('boş adres: en çok kalemli üç tesis adrese yazılır', async () => {
    mockServer(sunucu())
    ac('')
    await waitFor(() => expect(adresTesis()).toEqual([4, 1, 2]))
  })
  it('adreste 1 tesis: uç sorulmaz, tesis ekleme yolu görünür', async () => {
    const { calls } = mockServer(sunucu())
    ac('?tesis=1')
    expect(await screen.findByText('En az iki tesis seçin')).toBeInTheDocument()
    expect(screen.getByTestId('tesis-ekle')).toBeEnabled()
    expect(ucIstekleri(calls)).toEqual([])
  })
  it('adreste 7 tesis: uç sorulmaz, ilk altı düğmesi adresi 6 tesise indirir', async () => {
    const { calls } = mockServer(sunucu())
    ac(`?${TESISLER.map((t) => `tesis=${t.tesis_id}`).join('&')}`)
    fireEvent.click(await screen.findByRole('button', { name: 'İlk altı tesisle aç' }))
    await waitFor(() => expect(adresTesis()).toEqual([1, 2, 3, 4, 5, 6]))
    await screen.findByText('Kalem sayısı')
    expect(ucIstekleri(calls).every((t) => t.length <= 6)).toBe(true)
  })
  it('2 tesiste sütun çıkarma kapalı, 6 tesiste ekleme kapalı', async () => {
    mockServer(sunucu())
    const { unmount } = ac('?tesis=1&tesis=2')
    expect(await screen.findByRole('button', { name: 'A sütununu çıkar' })).toBeDisabled()
    unmount()
    ac('?tesis=1&tesis=2&tesis=3&tesis=4&tesis=5&tesis=6')
    await screen.findByText('Kalem sayısı')
    expect(screen.getByTestId('tesis-ekle')).toBeDisabled()
  })
})

describe('firma değişimi', () => {
  it('dışarıda kalan düşer, not çıkar, uç firma dışı tesisle sorulmaz, seçici firmayı izler', async () => {
    const { calls } = mockServer(sunucu())
    ac('?tesis=1&tesis=2&tesis=4')
    await screen.findByText('Kalem sayısı')
    calls.length = 0
    fireEvent.click(screen.getByRole('button', { name: 'firma-3' }))
    await waitFor(() => expect(adresTesis()).toEqual([1, 2]))
    expect(await screen.findByText(/1 tesis bu firmada olmadığı için çıkarıldı/)).toBeInTheDocument()
    await waitFor(() => expect(screen.getAllByRole('columnheader').some((h) => h.textContent?.includes('Tesis 4'))).toBe(false))
    expect(ucIstekleri(calls).every((t) => !t.includes(4))).toBe(true)
    fireEvent.click(screen.getByTestId('tesis-ekle'))
    expect((await screen.findAllByRole('option')).map((o) => o.textContent)).toEqual(['A1 / Üç'])
  })
  it('firmada ikiden az tesis: uyarı, önceki sonuç ve notlar kalmaz', async () => {
    mockServer(sunucu())
    ac('?tesis=1&tesis=2')
    await screen.findByText('Kalem sayısı')
    fireEvent.click(screen.getByRole('button', { name: 'firma-6' }))
    expect(await screen.findByText('Bu firmada karşılaştırılacak en az iki tesis yok')).toBeInTheDocument()
    expect(adresTesis()).toEqual([])
    expect(screen.queryByText('Kalem sayısı')).toBeNull()
    expect(screen.queryByRole('region', { name: 'Karşılaştırma notları' })).toBeNull()
    expect(screen.getByText(/2 tesis bu firmada olmadığı için çıkarıldı/)).toBeInTheDocument()
  })
})

describe('Karışık bağlantısı', () => {
  it('adres tesis süzgecini, tablo filtresini, yılı ve firmayı taşır', () => {
    const p = new URLSearchParams(karisikAdresi([1, 2], 2026, 3))
    expect(p.get('firma')).toBe('3')
    expect(p.get('yil')).toBe('2026')
    expect(p.getAll('tf')).toEqual(['tesis:esit:Karışık'])
    expect(p.getAll('f')).toEqual([`${TESIS_ALANI}:1|2`])
    expect(new URLSearchParams(karisikAdresi([1, 2], null, null)).has('firma')).toBe(false)
  })
  it('ekrandaki bağlantı seçili tesisleri taşır; karışık 0 iken bağlantı yok', async () => {
    mockServer(sunucu({ karisik: 4 }))
    const { unmount } = ac('?tesis=1&tesis=2')
    const a = await screen.findByRole('link', { name: 'Karışık siparişleri aç' })
    const u = new URL(a.getAttribute('href') ?? '', 'http://x')
    expect(u.pathname).toBe('/siparisler')
    expect(u.searchParams.getAll('f')).toEqual([`${TESIS_ALANI}:1|2`])
    expect(u.searchParams.getAll('tf')).toEqual(['tesis:esit:Karışık'])
    unmount()
    mockServer(sunucu({ karisik: 0 }))
    ac('?tesis=1&tesis=2')
    await screen.findByText('Kalem sayısı')
    expect(screen.queryByRole('link', { name: 'Karışık siparişleri aç' })).toBeNull()
  })
})

describe('yetki reddi', () => {
  it('tesis 403: tekrar dene değil seçimi sıfırla; sıfırlayınca varsayılan seçim kurulur', async () => {
    let red = true
    const alt = sunucu()
    const redli = sunucu({ ucRed: true })
    mockServer((url, init) => (red ? redli(url, init) : alt(url, init)))
    ac('?tesis=1&tesis=99999&yil=2026')
    const d = await screen.findByRole('button', { name: 'Seçimi sıfırla' })
    expect(screen.getByTestId('tesis-yetkisiz')).toHaveTextContent('Bu tesis için yetkiniz yok')
    expect(screen.queryByRole('button', { name: 'Tekrar dene' })).toBeNull()
    red = false
    fireEvent.click(d)
    await waitFor(() => expect(adresTesis()).toEqual([4, 1, 2]))
    expect(screen.getByTestId('konum').textContent).toContain('yil=2026')
    expect(await screen.findByText('Kalem sayısı')).toBeInTheDocument()
    expect(screen.queryByTestId('tesis-yetkisiz')).toBeNull()
  })
  it('yetkisiz firma adresi: "alınamadı" değil yetki durumu, firma süzgecini kaldıran eylem', async () => {
    let red = true
    const alt = sunucu()
    const redli = sunucu({ listeRed: true })
    mockServer((url, init) => (red ? redli(url, init) : alt(url, init)))
    ac('?firma=9')
    const d = await screen.findByRole('button', { name: 'Yetkili olduğum firmalarla aç' })
    expect(screen.queryByText('Tesis listesi alınamadı')).toBeNull()
    red = false
    fireEvent.click(d)
    await waitFor(() => expect(screen.getByTestId('konum').textContent).not.toContain('firma='))
  })
  it('firma dışı liste hatası (500): yetki denmez, liste alınamadı denir', async () => {
    mockServer((url) => (url.pathname === LISTE ? { status: 500, body: { detail: 'x' } } : undefined))
    ac('?tesis=1&tesis=2')
    expect(await screen.findByText('Tesis listesi alınamadı')).toBeInTheDocument()
    expect(screen.queryByTestId('firma-yetkisiz')).toBeNull()
  })
})
