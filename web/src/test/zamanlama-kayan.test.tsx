/** Tur 78: zamanlanmış raporda kayan dönem. Tarih hesabı sunucuda; burada seçim, öneri, gönderilen gövde ve metin. */
import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createQueryClient } from '../api/query'
import { PaylasZamanlaDialog, Zamanlananlar } from '../pages/raporlar/PaylasZamanla'
import {
  ARALIK_DONEMLER,
  SIKLIK_ONERISI,
  donemSecenekleri,
  sonrakiAralikMetni,
  zamanlamaCumlesi,
  zamanlamaOku,
} from '../pages/raporlar/paylasim'
import { zamanlamaKapsami } from '../pages/raporlar/hazir'
import { mockServer, type Handler } from './harness'

const ok = (body: unknown) => ({ status: 200, body })

const ALICILAR = {
  kullanicilar: [
    { id: 1, ad: 'admin', profil: 'Yönetici', ben: true },
    { id: 5, ad: 'ayse', profil: 'Firma A satınalma', ben: false },
  ],
  profiller: [],
  tum_kullanicilar: null,
}
const GORUNUM = { hedef: { tur: 'kullanici', id: 5, ad: 'ayse', profil: null, kisi: 1 }, ayni: true, kapsam: null, bos: null, sayilar: [], rapor: null, ozet: null }
const ZAMANLAMA = {
  id: 3, rapor_id: null, hazir_id: 'donem-ozeti', ad: 'Dönem özeti', siklik: 'haftalik', gun: 0, saat: '08:00', siklik_metni: 'her Pzt 08:00',
  kayan_donem: 'sabit', donem_metni: 'Raporun dönemi', kapsam: { firma: 'A01', yil: null, f: [], bas: '2025-07-01', bit: '2025-09-30', n: 5 },
  aralikli: true, sonraki_aralik: { bas: '2025-07-01', bit: '2025-09-30' }, bicim: 'xlsx', veri_yoksa: 'gonder', aktif: true,
  alicilar: [{ tur: 'kullanici', id: 5, ad: 'ayse', profil: null, kisi: 1 }], alici_sayisi: 1, sahip: 'admin',
  son_calisma: null, son_sonuc: null, sonraki: '2026-11-09 08:00',
}
/** Sunucunun gerçek hesabı değil: istemci yanıtı yalnız yazar, kendisi tarih hesaplamaz. Yanıt, sorguyu görünür kılar. */
const ONIZLEME: Record<string, { bas: string | null; bit: string | null }> = {
  gecen_hafta: { bas: '2026-11-02', bit: '2026-11-08' },
  gecen_ay: { bas: '2026-10-01', bit: '2026-10-31' },
  dun: { bas: '2026-11-04', bit: '2026-11-04' },
  son_7_gun: { bas: '2026-11-03', bit: '2026-11-09' },
  bu_yil: { bas: null, bit: null },
}

function sunucu(zamanlama: unknown = ZAMANLAMA): Handler {
  return (url, init) => {
    if (url.pathname === '/api/raporlar/zamanlamalar/onizle') {
      const k = url.searchParams.get('kayan_donem') ?? ''
      if (k === 'sabit') return ok({ sonraki: '2026-11-09 08:00', bas: url.searchParams.get('bas'), bit: url.searchParams.get('bit') })
      return ok({ sonraki: '2026-11-09 08:00', ...(ONIZLEME[k] ?? { bas: null, bit: null }) })
    }
    if (url.pathname === '/api/raporlar/alicilar') return ok(ALICILAR)
    if (url.pathname === '/api/raporlar/alici-gorunumu') return ok(GORUNUM)
    if (url.pathname === '/api/raporlar/zamanlamalar') return init.method === 'POST' ? ok({ ...ZAMANLAMA, sonraki_vadeler: [] }) : ok([zamanlama])
    if (url.pathname === '/api/raporlar/zamanlamalar/3') return ok(zamanlama)
    if (url.pathname.startsWith('/api/raporlar/gelen')) return ok({ okunmamis: 0, kayitlar: [] })
    return undefined
  }
}

function ciz(el: React.ReactNode) {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/raporlar/hazir/donem-ozeti']}>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
}

const IZIN = { kur: true, paylas: true, zamanla: true }
const pencere = (ek?: Record<string, unknown>, ceyrek = true) =>
  ciz(<PaylasZamanlaDialog kaynak={{ hazirId: 'donem-ozeti' }} ad="Dönem özeti" open onClose={() => undefined} sekme="zamanla" ek={ek} ceyrek={ceyrek} izin={IZIN} />)

const kutu = (dlg: HTMLElement) => within(dlg).getByRole('combobox', { name: 'Dönem' }) as HTMLSelectElement
const siklikSec = (dlg: HTMLElement, ad: string) => fireEvent.click(within(within(dlg).getByRole('radiogroup', { name: 'Sıklık' })).getByRole('radio', { name: ad }))

async function ayseyiEkle(dlg: HTMLElement) {
  const sec = await within(dlg).findByRole('combobox', { name: 'Kişi ya da profil ekleyin' })
  await waitFor(() => expect(within(sec).getAllByRole('option').length).toBeGreaterThan(1))
  fireEvent.change(sec, { target: { value: 'kullanici:5' } })
  await within(dlg).findAllByTestId('alici-satiri')
}

afterEach(() => vi.unstubAllGlobals())

describe('saf mantık', () => {
  it('sıklık önerisi ve seçenek kümeleri', () => {
    expect(SIKLIK_ONERISI).toEqual({ gunluk: 'dun', haftalik: 'gecen_hafta', aylik: 'gecen_ay' })
    const hazir = donemSecenekleri('hazir').map((d) => d.value)
    expect(hazir[0]).toBe('sabit')
    for (const k of ['dun', 'gecen_hafta', 'bu_hafta', 'gecen_ay', 'bu_ay', 'son_7_gun', 'son_30_gun', 'gecen_ceyrek', 'bu_ceyrek', 'bu_yil', 'gecen_yil', 'tum']) {
      expect(hazir).toContain(k)
    }
    expect(new Set(hazir).size).toBe(hazir.length)
    expect(donemSecenekleri('yok').map((d) => d.value)).toEqual(['bu_yil', 'gecen_yil', 'tum', 'sabit'])
    expect(donemSecenekleri('kayitli').length).toBe(4 + ARALIK_DONEMLER.length)
  })

  it('sonraki aralık metni: aralık yoksa dönem adı; cümlede sonda', () => {
    expect(sonrakiAralikMetni({ bas: '2026-11-02', bit: '2026-11-08' }, 'x')).toBe('02.11.2026–08.11.2026')
    expect(sonrakiAralikMetni({ bas: null, bit: null }, 'Yılbaşından bugüne')).toBe('Yılbaşından bugüne')
    const cumle = zamanlamaCumlesi({ siklik: 'haftalik', gun: 0, saat: '08:00', donem: 'Geçen hafta', kisi: 1, bicim: 'xlsx', veriYoksa: 'gonder', sonraki: 'Sonraki gönderim 09.11.2026 08:00: 02.11.2026–08.11.2026' })
    expect(cumle.endsWith('Sonraki gönderim 09.11.2026 08:00: 02.11.2026–08.11.2026.')).toBe(true)
    expect(zamanlamaCumlesi({ siklik: 'gunluk', gun: 0, saat: '08:00', donem: 'Dün', kisi: 0, bicim: 'xlsx', veriYoksa: 'gonder' })).not.toContain('Sonraki gönderim')
  })

  it('kapsam: aralık yalnız sabit dönemde gider', () => {
    const sayfa = { firma: null, yil: null, f: [] }
    const ek = { bas: '2025-07-01', bit: '2025-09-30' }
    expect(zamanlamaKapsami(sayfa, 'sabit', ek)).toMatchObject(ek)
    expect(zamanlamaKapsami(sayfa, 'gecen_hafta', ek)).not.toHaveProperty('bas')
    expect(zamanlamaKapsami(sayfa, 'gecen_ceyrek', ek)).not.toHaveProperty('bit')
  })

  it('satır okuma: saklı aralık, aralikli, sonraki aralık; eksik alan sessizce uydurulmaz', () => {
    const z = zamanlamaOku(ZAMANLAMA)
    expect(z).toMatchObject({ bas: '2025-07-01', bit: '2025-09-30', aralikli: true, sonrakiAralik: { bas: '2025-07-01', bit: '2025-09-30' } })
    const y = zamanlamaOku({ id: 1, kayan_donem: 'gecen_ay' })
    expect(y).toMatchObject({ bas: null, bit: null, aralikli: false, sonrakiAralik: null, kayanDonem: 'gecen_ay' })
  })
})

describe('Zamanla penceresi › Hangi dönem', () => {
  it('sıklık önerisini izler; elle seçim sıklıkla değişmez', async () => {
    mockServer(sunucu())
    pencere()
    const dlg = await screen.findByRole('dialog')
    expect(kutu(dlg).value).toBe('gecen_hafta')
    siklikSec(dlg, 'Aylık')
    expect(kutu(dlg).value).toBe('gecen_ay')
    siklikSec(dlg, 'Günlük')
    expect(kutu(dlg).value).toBe('dun')
    fireEvent.change(kutu(dlg), { target: { value: 'son_7_gun' } })
    siklikSec(dlg, 'Haftalık')
    expect(kutu(dlg).value).toBe('son_7_gun')
  })

  it('sonraki gönderim sunucudan: satırda ve cümlede aynı metin; sorgu seçimi taşır', async () => {
    const { calls } = mockServer(sunucu())
    pencere()
    const dlg = await screen.findByRole('dialog')
    const satir = await within(dlg).findByTestId('zamanla-sonraki')
    await waitFor(() => expect(satir).toHaveTextContent('Sonraki gönderim 09.11.2026 08:00: 02.11.2026–08.11.2026'))
    await waitFor(() => expect(dlg.textContent).toContain('“Geçen hafta” dönemi'))
    expect(dlg.querySelector('.dui-pz-cumle')?.textContent).toContain('Sonraki gönderim 09.11.2026 08:00: 02.11.2026–08.11.2026.')
    const q = new URLSearchParams(calls.find((c) => c.path === '/api/raporlar/zamanlamalar/onizle')?.search)
    expect([q.get('siklik'), q.get('gun'), q.get('saat'), q.get('kayan_donem'), q.get('bas')]).toEqual(['haftalik', '0', '08:00', 'gecen_hafta', null])
    fireEvent.change(kutu(dlg), { target: { value: 'bu_yil' } })
    await waitFor(() => expect(satir).toHaveTextContent('Sonraki gönderim 09.11.2026 08:00: Yılbaşından bugüne'))
  })

  it('sayfadaki elle aralık: öneri seçili, Sabit seçilince dolu, tarih değişir, POST sabit aralıkla', async () => {
    const { calls } = mockServer(sunucu())
    pencere({ bas: '2025-07-05', bit: '2025-08-20', n: 5 })
    const dlg = await screen.findByRole('dialog')
    expect(kutu(dlg).value).toBe('gecen_hafta')
    expect(within(dlg).queryByLabelText('Başlangıç tarihi')).toBeNull()
    fireEvent.change(kutu(dlg), { target: { value: 'sabit' } })
    const bas = within(dlg).getByLabelText('Başlangıç tarihi') as HTMLInputElement
    expect(bas.value).toBe('05.07.2025')
    expect((within(dlg).getByLabelText('Bitiş tarihi') as HTMLInputElement).value).toBe('20.08.2025')
    fireEvent.change(bas, { target: { value: '10.07.2025' } })
    await ayseyiEkle(dlg)
    await waitFor(() => expect(within(dlg).getByTestId('zamanla-sonraki')).toHaveTextContent('10.07.2025–20.08.2025'))
    const dugme = within(dlg).getAllByRole('button', { name: 'Zamanla' }).at(-1) as HTMLButtonElement
    await waitFor(() => expect(dugme).not.toBeDisabled())
    fireEvent.click(dugme)
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/raporlar/zamanlamalar')).toBe(true))
    const post = calls.find((c) => c.method === 'POST' && c.path === '/api/raporlar/zamanlamalar')
    expect(post?.body).toMatchObject({ hazir_id: 'donem-ozeti', kayan_donem: 'sabit', kapsam: { bas: '2025-07-10', bit: '2025-08-20', n: 5 } })
  })

  it('kayan seçiliyken POST saklı aralık taşımaz', async () => {
    const { calls } = mockServer(sunucu())
    pencere({ bas: '2025-07-05', bit: '2025-08-20' })
    const dlg = await screen.findByRole('dialog')
    await ayseyiEkle(dlg)
    const dugme = within(dlg).getAllByRole('button', { name: 'Zamanla' }).at(-1) as HTMLButtonElement
    await waitFor(() => expect(dugme).not.toBeDisabled())
    fireEvent.click(dugme)
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/raporlar/zamanlamalar')).toBe(true))
    const post = calls.find((c) => c.method === 'POST' && c.path === '/api/raporlar/zamanlamalar')
    expect(post?.body).toMatchObject({ kayan_donem: 'gecen_hafta' })
    expect((post?.body as { kapsam: object }).kapsam).not.toHaveProperty('bas')
  })

  it('başlangıç bitişten sonra: hata yazılır, düğme kapalı, önizleme tarih göndermez', async () => {
    const { calls } = mockServer(sunucu())
    pencere({ bas: '2025-07-05', bit: '2025-08-20' })
    const dlg = await screen.findByRole('dialog')
    fireEvent.change(kutu(dlg), { target: { value: 'sabit' } })
    await ayseyiEkle(dlg)
    fireEvent.change(within(dlg).getByLabelText('Başlangıç tarihi'), { target: { value: '01.09.2025' } })
    expect(await within(dlg).findByTestId('zamanla-tarih-hata')).toHaveTextContent('Başlangıç bitişten sonra olamaz')
    expect(within(dlg).queryByTestId('zamanla-sonraki')).toBeNull()
    expect(within(dlg).getAllByRole('button', { name: 'Zamanla' }).at(-1)).toBeDisabled()
    expect(calls.filter((c) => c.path === '/api/raporlar/zamanlamalar/onizle' && c.search.includes('2025-09-01'))).toEqual([])
    fireEvent.change(within(dlg).getByLabelText('Başlangıç tarihi'), { target: { value: '' } })
    expect(await within(dlg).findByTestId('zamanla-tarih-hata')).toHaveTextContent('Başlangıç ve bitiş tarihini girin')
  })

  it('sayfa aralığı tam bu çeyrekse o çeyrek seçili gelir', async () => {
    const d = new Date()
    const q = Math.floor(d.getMonth() / 3)
    const iki = (n: number) => String(n).padStart(2, '0')
    const son = new Date(d.getFullYear(), q * 3 + 3, 0).getDate()
    mockServer(sunucu())
    pencere({ bas: `${d.getFullYear()}-${iki(q * 3 + 1)}-01`, bit: `${d.getFullYear()}-${iki(q * 3 + 3)}-${iki(son)}` })
    const dlg = await screen.findByRole('dialog')
    expect(kutu(dlg).value).toBe('bu_ceyrek')
    siklikSec(dlg, 'Aylık')
    expect(kutu(dlg).value).toBe('bu_ceyrek')
  })

  it('aralık almayan raporda eski metin; önizleme isteği yok', async () => {
    const { calls } = mockServer(sunucu())
    pencere(undefined, false)
    const dlg = await screen.findByRole('dialog')
    await within(dlg).findByRole('combobox', { name: 'Kişi ya da profil ekleyin' })
    expect(kutu(dlg).value).toBe('bu_yil')
    expect(within(dlg).queryByTestId('zamanla-sonraki')).toBeNull()
    expect(within(kutu(dlg)).queryByRole('option', { name: 'Geçen hafta' })).toBeNull()
    expect(calls.filter((c) => c.path === '/api/raporlar/zamanlamalar/onizle')).toEqual([])
  })

  it('önizleme hatası yutulmaz', async () => {
    const temel = sunucu()
    mockServer((url, init) => (url.pathname === '/api/raporlar/zamanlamalar/onizle' ? { status: 500, body: { detail: 'x' } } : temel(url, init)))
    pencere()
    const dlg = await screen.findByRole('dialog')
    expect(await within(dlg).findByText('Sonraki gönderim hesaplanamadı')).toBeInTheDocument()
  })
})

describe('Zamanlananlar › Dönemi değiştir', () => {
  const ac = async () => {
    fireEvent.click(await screen.findByRole('button', { name: 'Dönem özeti: dönemi değiştir' }))
    return await screen.findByRole('dialog', { name: /Dönemi değiştir/ })
  }

  it('eski kayıt: Sabit dolu; tabloda tarih + sonraki aralık', async () => {
    mockServer(sunucu())
    ciz(<Zamanlananlar masaustu izin={IZIN} />)
    await screen.findByRole('button', { name: 'Dönem özeti: dönemi değiştir' })
    expect(screen.getByText('her Pzt 08:00 · 01.07.2025–30.09.2025')).toBeInTheDocument()
    expect(screen.getByText('09.11.2026 08:00: 01.07.2025–30.09.2025')).toBeInTheDocument()
    const dlg = await ac()
    expect(kutu(dlg).value).toBe('sabit')
    expect((within(dlg).getByLabelText('Başlangıç tarihi') as HTMLInputElement).value).toBe('01.07.2025')
    expect((within(dlg).getByLabelText('Bitiş tarihi') as HTMLInputElement).value).toBe('30.09.2025')
  })

  it('kayan seçilince PUT yalnız dönem + aralik:null gönderir (süzgeç, alıcı gitmez); kapanır', async () => {
    const { calls } = mockServer(sunucu())
    ciz(<Zamanlananlar masaustu izin={IZIN} />)
    const dlg = await ac()
    fireEvent.change(kutu(dlg), { target: { value: 'gecen_ay' } })
    expect(within(dlg).queryByLabelText('Başlangıç tarihi')).toBeNull()
    await waitFor(() => expect(within(dlg).getByTestId('zamanla-sonraki')).toHaveTextContent('Sonraki gönderim 09.11.2026 08:00: 01.10.2026–31.10.2026'))
    fireEvent.click(within(dlg).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: /Dönemi değiştir/ })).toBeNull())
    const put = calls.find((c) => c.method === 'PUT' && c.path === '/api/raporlar/zamanlamalar/3')
    expect(put?.body).toEqual({ kayan_donem: 'gecen_ay', aralik: null })
  })

  it('sabit kaldığında PUT aralığı taşır; tarih geçersizse Kaydet kapalı', async () => {
    const { calls } = mockServer(sunucu())
    ciz(<Zamanlananlar masaustu izin={IZIN} />)
    const dlg = await ac()
    const kaydet = within(dlg).getByRole('button', { name: 'Kaydet' })
    fireEvent.change(within(dlg).getByLabelText('Başlangıç tarihi'), { target: { value: '01.12.2025' } })
    expect(kaydet).toBeDisabled()
    fireEvent.change(within(dlg).getByLabelText('Başlangıç tarihi'), { target: { value: '01.08.2025' } })
    expect(kaydet).not.toBeDisabled()
    fireEvent.click(kaydet)
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ kayan_donem: 'sabit', aralik: { bas: '2025-08-01', bit: '2025-09-30' } })
  })

  it('kayıtlı rapor: aralık alanı hiç gitmez; aralık almayan raporda yalnız yıl dönemleri', async () => {
    const { calls } = mockServer(sunucu({ ...ZAMANLAMA, hazir_id: null, rapor_id: 7, kapsam: {}, kayan_donem: 'bu_yil', sonraki_aralik: null, ad: 'Dönem özeti' }))
    ciz(<Zamanlananlar masaustu izin={IZIN} />)
    const dlg = await ac()
    fireEvent.change(kutu(dlg), { target: { value: 'gecen_ay' } })
    fireEvent.click(within(dlg).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ kayan_donem: 'gecen_ay' })
  })

  it('aralık almayan hazır rapor: seçenek yıl dönemleri, tarih alanı yok', async () => {
    mockServer(sunucu({ ...ZAMANLAMA, kapsam: {}, kayan_donem: 'bu_yil', aralikli: false, sonraki_aralik: null }))
    ciz(<Zamanlananlar masaustu izin={IZIN} />)
    const dlg = await ac()
    expect(within(kutu(dlg)).getAllByRole('option').map((o) => (o as HTMLOptionElement).value)).toEqual(['bu_yil', 'gecen_yil', 'tum', 'sabit'])
    fireEvent.change(kutu(dlg), { target: { value: 'sabit' } })
    expect(within(dlg).queryByLabelText('Başlangıç tarihi')).toBeNull()
    expect(within(dlg).getByRole('button', { name: 'Kaydet' })).not.toBeDisabled()
  })

  it('sunucu reddi yutulmaz: pencere açık, mesaj görünür', async () => {
    const temel = sunucu()
    mockServer((url, init) => (init.method === 'PUT' ? { status: 400, body: { detail: 'Bu rapor tarih aralığı almıyor' } } : temel(url, init)))
    ciz(<Zamanlananlar masaustu izin={IZIN} />)
    const dlg = await ac()
    fireEvent.change(kutu(dlg), { target: { value: 'gecen_ay' } })
    fireEvent.click(within(dlg).getByRole('button', { name: 'Kaydet' }))
    expect(await within(dlg).findByText('Bu rapor tarih aralığı almıyor')).toBeInTheDocument()
  })

  it('izin kapalıysa düğme kapalı', async () => {
    mockServer(sunucu())
    ciz(<Zamanlananlar masaustu izin={{ ...IZIN, zamanla: false }} />)
    expect(await screen.findByRole('button', { name: 'Dönem özeti: dönemi değiştir' })).toBeDisabled()
  })
})
