/** Tur 49-P (karar: "paylaş dedim gitmedi kimseye"): Paylaş isteği gerçekten gider, sonuç sayıyla yazılır (sessiz
 * kapanma yok), hata yutulmaz; Zamanla "ilk raporu şimdi de gönder" ve Zamanlananlar "Şimdi gönder". */
import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createQueryClient } from '../api/query'
import { gonderimMetni, gonderimSonucuOku, gonderimSorunlu } from '../pages/raporlar/paylasim'
import { PaylasDialog, PaylasZamanlaDialog, Zamanlananlar } from '../pages/raporlar/PaylasZamanla'
import { mockServer, type Handler } from './harness'

type Cagri = { method: string; path: string; body?: unknown }
const ok = (body: unknown) => ({ status: 200, body })

const ALICILAR = {
  kullanicilar: [
    { id: 1, ad: 'admin', profil: 'Yönetici', ben: true },
    { id: 5, ad: 'ayse', profil: 'Firma A satınalma', ben: false },
  ],
  profiller: [{ id: 9, ad: 'Boş profil', kisi: 0 }],
  tum_kullanicilar: null,
}
const GORUNUM = { hedef: { tur: 'kullanici', id: 5, ad: 'ayse', profil: null, kisi: 1 }, ayni: true, kapsam: null, bos: null, sayilar: [], rapor: null, ozet: null }
const ZAMANLAMA = {
  id: 3, rapor_id: 7, hazir_id: null, ad: 'Ortak harcama', siklik: 'haftalik', gun: 0, saat: '08:00', siklik_metni: 'her Pzt 08:00',
  kayan_donem: 'bu_yil', donem_metni: 'Yılbaşından bugüne', kapsam: {}, bicim: 'xlsx', veri_yoksa: 'gonder', aktif: true,
  alicilar: [{ tur: 'kullanici', id: 5, ad: 'ayse', profil: null, kisi: 1 }], alici_sayisi: 1, sahip: 'admin',
  son_calisma: null, son_sonuc: null, sonraki: '2026-10-19 08:00',
}

function sunucu(cagrilar: Cagri[], paylasYaniti: { status: number; body?: unknown }): Handler {
  return (url, init) => {
    const method = String(init.method ?? 'GET')
    cagrilar.push({ method, path: url.pathname, body: typeof init.body === 'string' ? JSON.parse(init.body) : undefined })
    if (url.pathname === '/api/raporlar/7/paylasim') return method === 'PUT' ? paylasYaniti : ok({ rapor_id: 7, hedefler: [], alici_sayisi: 0 })
    if (url.pathname === '/api/raporlar/alicilar') return ok(ALICILAR)
    if (url.pathname === '/api/raporlar/alici-gorunumu') return ok(GORUNUM)
    if (url.pathname === '/api/raporlar/zamanlamalar') return ok([ZAMANLAMA])
    if (url.pathname === '/api/raporlar/zamanlamalar/3')
      return ok({ ...ZAMANLAMA, simdi: { vade: '2026-10-13 10:00', alici: 2, gonderilen: 1, bos_yetki: 1, veri_yok: 0, gonderilmeyen_veri_yok: 0, hata: 0, zaten_alindi: 0 } })
    if (url.pathname.startsWith('/api/raporlar/gelen')) return ok({ okunmamis: 0, kayitlar: [] })
    return undefined
  }
}

function ciz(el: React.ReactNode) {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/raporlar/7']}>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
}

async function ayseyiEkle(dlg: HTMLElement) {
  const sec = await within(dlg).findByRole('combobox', { name: 'Kişi ya da profil ekleyin' })
  await waitFor(() => expect(within(sec).getAllByRole('option').length).toBeGreaterThan(1))
  fireEvent.change(sec, { target: { value: 'kullanici:5' } })
}

afterEach(() => vi.unstubAllGlobals())

describe('Tur 60-B2 (KAPI): paylaşamayan rol yalnız kendine zamanlar', () => {
  it('Zamanla penceresinde kişi/profil listesi yok; tek alıcı kendisi, kaldırılamaz; istek yalnız kendisiyle', async () => {
    const cagrilar: Cagri[] = []
    const yalniz = { kullanicilar: [{ id: 1, ad: 'admin', profil: 'Yönetici', ben: true }], profiller: [], tum_kullanicilar: null, yalniz_kendi: true }
    const temel = sunucu(cagrilar, ok({}))
    mockServer((url, init) => (url.pathname === '/api/raporlar/alicilar' ? (temel(url, init), ok(yalniz)) : temel(url, init)))
    ciz(<PaylasZamanlaDialog kaynak={{ raporId: 7 }} ad="Ortak" open onClose={() => undefined} sekme="zamanla" izin={{ kur: true, paylas: false, zamanla: true }} />)
    const dlg = await screen.findByRole('dialog')
    expect(await within(dlg).findByTestId('zamanla-yalniz-kendine')).toHaveTextContent('yalnız size gönderilir')
    expect(within(dlg).queryByRole('combobox', { name: 'Kişi ya da profil ekleyin' })).toBeNull()
    await waitFor(() => expect(within(dlg).getAllByTestId('alici-satiri')).toHaveLength(1))
    expect(within(dlg).queryByRole('button', { name: /kaldır/ })).toBeNull()
    const gorunum = cagrilar.filter((c) => c.path === '/api/raporlar/alici-gorunumu')
    expect(gorunum.length).toBeGreaterThan(0)
  })

  it('gönderim sonucu: paylaşma izni yüzünden düşen alıcı sayısı yazılır ve uyarı tonundadır', () => {
    const s = gonderimSonucuOku({ alici: 1, gonderilen: 1, bos_yetki: 0, gonderilmeyen_veri_yok: 0, hata: 0, zaten_alindi: 0, paylasim_izni_yok: 2 })
    expect(s && gonderimMetni(s)).toContain('2 alıcıya gitmedi: rolünüz paylaşmaya izin vermiyor')
    expect(s && gonderimSorunlu(s)).toBe(true)
  })
})

describe('Paylaş geri bildirimi', () => {
  it('istek gider; pencere sessizce kapanmaz — kimin kutusuna düştüğü sayıyla yazılır', async () => {
    const cagrilar: Cagri[] = []
    mockServer(sunucu(cagrilar, ok({ rapor_id: 7, hedefler: [], alici_sayisi: 1, teslim: { alici: 1, gonderilen: 1, bos_yetki: 0, veri_yok: 0, hata: 0 } })))
    const kapandi = vi.fn()
    ciz(<PaylasDialog raporId={7} ad="Ortak harcama" open onClose={kapandi} />)
    const dlg = await screen.findByRole('dialog')
    await ayseyiEkle(dlg)
    fireEvent.click(await within(dlg).findByRole('button', { name: '1 kişiye gönder' }))
    expect(await within(dlg).findByTestId('paylas-sonuc')).toHaveTextContent('1 kişinin “Gelen raporlar” kutusuna düştü')
    const put = cagrilar.find((c) => c.method === 'PUT' && c.path === '/api/raporlar/7/paylasim')
    expect(put?.body).toEqual({ hedefler: [{ tur: 'kullanici', id: 5 }] })
    expect(kapandi).not.toHaveBeenCalled()
    fireEvent.click(within(dlg).getByRole('button', { name: 'Tamam' }))
    expect(kapandi).toHaveBeenCalled()
  })

  it('sunucu hatası yutulmaz: "Paylaşılamadı" + sunucunun mesajı, pencere açık kalır', async () => {
    mockServer(sunucu([], { status: 400, body: { detail: 'Alıcı bulunamadı (yalnız Denk kullanıcıları ve profilleri)' } }))
    const kapandi = vi.fn()
    ciz(<PaylasDialog raporId={7} ad="Ortak harcama" open onClose={kapandi} />)
    const dlg = await screen.findByRole('dialog')
    await ayseyiEkle(dlg)
    fireEvent.click(await within(dlg).findByRole('button', { name: '1 kişiye gönder' }))
    expect(await within(dlg).findByText('Paylaşılamadı')).toBeInTheDocument()
    expect(within(dlg).getByText(/Alıcı bulunamadı/)).toBeInTheDocument()
    expect(kapandi).not.toHaveBeenCalled()
  })

  it('kimseye gitmeyen paylaşım uyarı verir (boş yetki / kişisiz profil)', async () => {
    mockServer(sunucu([], ok({ rapor_id: 7, hedefler: [], alici_sayisi: 0, teslim: { alici: 1, gonderilen: 0, bos_yetki: 1, veri_yok: 0, hata: 0 } })))
    ciz(<PaylasDialog raporId={7} ad="Ortak harcama" open onClose={() => undefined} />)
    const dlg = await screen.findByRole('dialog')
    const sec = await within(dlg).findByRole('combobox', { name: 'Kişi ya da profil ekleyin' })
    await waitFor(() => expect(within(sec).getAllByRole('option').length).toBeGreaterThan(1))
    fireEvent.change(sec, { target: { value: 'profil:9' } })
    expect(await within(dlg).findByText('Seçilenlerde kimse yok')).toBeInTheDocument()
    await ayseyiEkle(dlg)
    fireEvent.click(await within(dlg).findByRole('button', { name: '1 kişiye gönder' }))
    expect(await within(dlg).findByTestId('paylas-sonuc')).toHaveTextContent('Kimsenin kutusuna düşmedi · 1 kişiye yetkisi raporu boşalttığı için gitmedi')
  })
})

describe('Zamanlananlar › Şimdi gönder', () => {
  it('PUT simdi_gonder gider; sonuç sayıyla yazılır', async () => {
    const cagrilar: Cagri[] = []
    mockServer(sunucu(cagrilar, ok({})))
    ciz(<Zamanlananlar masaustu />)
    fireEvent.click(await screen.findByRole('button', { name: 'Şimdi gönder' }))
    expect(await screen.findByTestId('zamanlama-simdi-sonuc')).toHaveTextContent('1 kişinin “Gelen raporlar” kutusuna düştü · 1 kişiye yetkisi raporu boşalttığı için gitmedi')
    expect(cagrilar.find((c) => c.method === 'PUT' && c.path === '/api/raporlar/zamanlamalar/3')?.body).toEqual({ simdi_gonder: true })
  })
})

describe('Saf mantık', () => {
  it('gönderim metni: 0 yazılmaz, hata adlarıyla, atlanan neden', () => {
    const s = gonderimSonucuOku({ alici: 3, gonderilen: 1, bos_yetki: 0, hata: 1, basarisiz: ['mert'] })!
    expect(gonderimMetni(s)).toBe('1 kişinin “Gelen raporlar” kutusuna düştü · 1 kişi için üretilemedi: mert')
    expect(gonderimMetni(gonderimSonucuOku({ alici: 0, gonderilen: 0 })!)).toMatch(/Yeni alıcı yok/)
    expect(gonderimMetni(gonderimSonucuOku({ alici: 0, gonderilen: 0, atlandi: 'kurucu devre dışı' })!)).toBe('Gönderilmedi: kurucu devre dışı')
    expect(gonderimSonucuOku(null)).toBeNull()
  })
})

describe('Tur 62-A4 Ş2: Şimdi gönder penceresi içindeki basış', () => {
  it('sürüyor: "Gönderilmedi" demez, sayı uydurmaz, uyarı tonu yok', () => {
    const s = gonderimSonucuOku({
      vade: '2026-10-17 09:30', gonderilen: 0, zaten_alindi: 0, pencere: 'suruyor', alici: null, bos_yetki: null,
      atlandi: 'aynı gönderim az önce başlatıldı ve sürüyor — sonucu Zamanlananlar › Gönderim geçmişinde',
    })!
    expect(gonderimMetni(s)).toBe('Yeni gönderim başlatılmadı: aynı gönderim az önce başlatıldı ve sürüyor — sonucu Zamanlananlar › Gönderim geçmişinde')
    expect(gonderimMetni(s)).not.toMatch(/Yeni alıcı yok|Gönderilmedi/)
    expect(gonderimSorunlu(s)).toBe(false)
  })
  it('tamam: ilk koşunun boş yetki sayısı "Yeni alıcı yok" yerine söylenir', () => {
    const s = gonderimSonucuOku({ gonderilen: 0, zaten_alindi: 0, pencere: 'tamam', alici: 1, bos_yetki: 1 })!
    expect(gonderimMetni(s)).not.toMatch(/Yeni alıcı yok/)
    expect(gonderimMetni(s)).toContain('1 kişiye yetkisi raporu boşalttığı için gitmedi')
  })
  it('pencere dışı atlama eskisi gibi uyarı', () => {
    const s = gonderimSonucuOku({ alici: 0, gonderilen: 0, atlandi: 'kurucu devre dışı' })!
    expect(gonderimMetni(s)).toBe('Gönderilmedi: kurucu devre dışı')
    expect(gonderimSorunlu(s)).toBe(true)
  })
})
