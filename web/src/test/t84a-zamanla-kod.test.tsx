/** Tur 84: "Zamanla" pencereyi rapor bitene kadar dondurmaz (kayıt hemen, ilk gönderim arkada; sayı uydurulmaz), düğme
 * alıcı yetki önizlemesini beklemez; kod hücresi sütundan taşmaz: ortadan kesilir, tam değer ipucunda. */
import { QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createQueryClient } from '../api/query'
import { gonderimBasligi, gonderimBitisKarti, gonderimMetni, gonderimSonucuOku, gonderimSorunlu, onizlemeMetni, sonGonderimYazisi, sonGonderimZamani, zamanlamaOku } from '../pages/raporlar/paylasim'
import { PaylasZamanlaDialog, Zamanlananlar } from '../pages/raporlar/PaylasZamanla'
import { DataTable } from '../ui/DataTable'
import { GroupTable } from '../ui/GroupTable'
import { hucreKesmesi, sutunGenislikleri, turDavranisi } from '../ui/sutunTurleri'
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
const BOS = { ...GORUNUM, ayni: false, bos: 'Bu alıcının yetkisiyle rapor boş — görmez' }
const ZAMANLAMA = {
  id: 3, rapor_id: 7, hazir_id: null, ad: 'Ortak harcama', siklik: 'haftalik', gun: 0, saat: '08:00', siklik_metni: 'her Pzt 08:00',
  kayan_donem: 'bu_yil', donem_metni: 'Yılbaşından bugüne', kapsam: {}, bicim: 'xlsx', veri_yoksa: 'gonder', aktif: true,
  alicilar: [{ tur: 'kullanici', id: 5, ad: 'ayse', profil: null, kisi: 1 }], alici_sayisi: 1, sahip: 'admin',
  son_calisma: null, son_sonuc: null, sonraki: '2026-10-19 08:00', gonderim_suruyor: false,
}

/** `gorunum`: null → alıcı önizlemesi yanıtlanmaz (sürüyor). `kayit`: null → zamanlama isteği yanıtlanmaz. */
function sunucu(a: { gorunum?: unknown; kayit?: unknown; liste?: unknown[] }): void {
  const temel: Handler = (url, init) => {
    if (url.pathname === '/api/raporlar/alicilar') return ok(ALICILAR)
    if (url.pathname === '/api/raporlar/alici-gorunumu') return ok(a.gorunum ?? GORUNUM)
    if (url.pathname === '/api/raporlar/zamanlamalar') return ok(init.method === 'POST' ? a.kayit : (a.liste ?? [ZAMANLAMA]))
    if (url.pathname === '/api/raporlar/zamanlamalar/3') return ok(a.kayit)
    if (url.pathname === '/api/raporlar/7/paylasim') return ok({ rapor_id: 7, hedefler: [], alici_sayisi: 0 })
    if (url.pathname.startsWith('/api/raporlar/gelen')) return ok({ okunmamis: 0, kayitlar: [] })
    if (url.pathname.endsWith('/zamanlamalar/sonraki')) return ok({ sonraki: '2026-10-19 08:00', bas: null, bit: null })
    return undefined
  }
  const { fetchMock } = mockServer(temel)
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), 'http://localhost')
    if (url.pathname === '/api/raporlar/alici-gorunumu' && a.gorunum === null) return new Promise(() => undefined)
    if (url.pathname === '/api/raporlar/zamanlamalar' && init.method === 'POST' && a.kayit === null) return new Promise(() => undefined)
    return fetchMock(input, init)
  })
}

function ciz(el: React.ReactNode, qc = createQueryClient()) {
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/raporlar/7']}>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
}

async function zamanlaAcAyseEkle() {
  ciz(<PaylasZamanlaDialog kaynak={{ raporId: 7 }} ad="Ortak" open onClose={() => undefined} sekme="zamanla" izin={{ kur: true, paylas: true, zamanla: true }} />)
  const dlg = await screen.findByRole('dialog')
  const sec = await within(dlg).findByRole('combobox', { name: 'Kişi ya da profil ekleyin' })
  await waitFor(() => expect(within(sec).getAllByRole('option').length).toBeGreaterThan(1))
  fireEvent.change(sec, { target: { value: 'kullanici:5' } })
  await waitFor(() => expect(within(dlg).getAllByTestId('alici-satiri')).toHaveLength(1))
  return dlg
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('Tur 84: Zamanla donuk beklemez', () => {
  it('yanıt "suruyor": kuruldu ekranı "hazırlanıyor" der, "şimdi yapıldı" ve 0 gönderildi yazmaz', async () => {
    sunucu({ kayit: { ...ZAMANLAMA, simdi: { durum: 'suruyor', alici: 3 } } })
    const dlg = await zamanlaAcAyseEkle()
    fireEvent.click(await within(dlg).findByRole('button', { name: 'Zamanla' }))
    const kuruldu = await within(dlg).findByTestId('zamanla-kuruldu')
    expect(kuruldu).toHaveTextContent('İlk gönderim hazırlanıyor (3 alıcı). Sonuç Zamanlananlar listesinde görünür.')
    expect(kuruldu).not.toHaveTextContent('şimdi yapıldı')
    expect(kuruldu).not.toHaveTextContent('Kimsenin kutusuna')
  })

  it('tıklanınca düğme "Kuruluyor…" ve pasif', async () => {
    sunucu({ kayit: null })
    const dlg = await zamanlaAcAyseEkle()
    fireEvent.click(await within(dlg).findByRole('button', { name: 'Zamanla' }))
    expect(await within(dlg).findByRole('button', { name: 'Kuruluyor…' })).toBeDisabled()
  })

  it('sürüyor sonucu okunur: sorunlu sayılmaz, sayı uydurulmaz; kişi sayısı yoksa yazılmaz', () => {
    const s = gonderimSonucuOku({ durum: 'suruyor', alici: 2 })
    expect(s?.hazirlaniyor).toBe(true)
    expect(s && gonderimMetni(s)).toBe('Gönderim hazırlanıyor (2 alıcı). Sonuç Zamanlananlar listesinde görünür.')
    expect(s && gonderimSorunlu(s)).toBe(false)
    const bilinmez = gonderimSonucuOku({ durum: 'suruyor' })
    expect(bilinmez && gonderimMetni(bilinmez)).toBe('Gönderim hazırlanıyor. Sonuç Zamanlananlar listesinde görünür.')
  })
})

describe('Tur 84: düğme yetki önizlemesini beklemez', () => {
  it('önizleme sürerken düğme açık, satır "Yetkisi kontrol ediliyor…", cümlede seçilen kişi sayısı', async () => {
    sunucu({ gorunum: null })
    const dlg = await zamanlaAcAyseEkle()
    expect(within(dlg).getByTestId('alici-gorecegi')).toHaveTextContent('Yetkisi kontrol ediliyor…')
    expect(within(dlg).getByRole('button', { name: 'Zamanla' })).toBeEnabled()
    expect(within(dlg).getByTestId('zamanla-cumle')).toHaveTextContent('1 kişinin Gelen raporlar kutusuna')
  })

  it('önizleme bitti ve hepsi boş yetkili: düğme kapalı, cümle kimseye gitmediğini söyler', async () => {
    sunucu({ gorunum: BOS })
    const dlg = await zamanlaAcAyseEkle()
    await waitFor(() => expect(within(dlg).getByTestId('alici-satiri')).toHaveAttribute('data-durum', 'gonderilemez'))
    expect(within(dlg).getByRole('button', { name: 'Zamanla' })).toBeDisabled()
    expect(within(dlg).getByTestId('zamanla-cumle')).toHaveTextContent('henüz kimseye')
  })

  it('bekleyen durum metni tek kaynaktan', () => {
    expect(onizlemeMetni('bekliyor', null)).toBe('Yetkisi kontrol ediliyor…')
  })
})

describe('Tur 84: Zamanlananlar arkadaki gönderimi gösterir', () => {
  it('sürüyor satırda "Gönderiliyor", düğme pasif; 5 sn’de bir yenilenir, bitince durur', async () => {
    let liste: unknown[] = [{ ...ZAMANLAMA, gonderim_suruyor: true }]
    let sayac = 0
    mockServer((url) => {
      if (url.pathname === '/api/raporlar/zamanlamalar') {
        sayac += 1
        return ok(liste)
      }
      if (url.pathname.startsWith('/api/raporlar/gelen')) return ok({ okunmamis: 0, kayitlar: [] })
      return undefined
    })
    vi.useFakeTimers({ shouldAdvanceTime: true })
    ciz(<Zamanlananlar masaustu izin={{ kur: true, paylas: true, zamanla: true }} />)
    await waitFor(() => expect(screen.getAllByText('Gönderiliyor').length).toBeGreaterThan(0))
    expect(screen.getByRole('button', { name: 'Şimdi gönder' })).toBeDisabled()
    const once = sayac
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5100)
    })
    await waitFor(() => expect(sayac).toBeGreaterThan(once))
    liste = [ZAMANLAMA]
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5100)
    })
    await waitFor(() => expect(screen.getByRole('button', { name: 'Şimdi gönder' })).toBeEnabled())
    expect(screen.queryByText('Gönderiliyor')).toBeNull()
    const son = sayac
    await act(async () => {
      await vi.advanceTimersByTimeAsync(11000)
    })
    expect(sayac).toBe(son)
  })

  it('"Şimdi gönder" yanıtı sürüyor: "Gönderim başladı", "Şimdi gönderildi" değil', async () => {
    sunucu({ kayit: { ...ZAMANLAMA, simdi: { durum: 'suruyor', alici: 1 } }, liste: [ZAMANLAMA] })
    ciz(<Zamanlananlar masaustu izin={{ kur: true, paylas: true, zamanla: true }} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Şimdi gönder' }))
    expect(await screen.findByTestId('zamanlama-simdi-sonuc')).toHaveTextContent('Gönderim hazırlanıyor (1 alıcı)')
    expect(screen.getByText(/Gönderim başladı · Ortak harcama/)).toBeInTheDocument()
    expect(screen.queryByText(/Şimdi gönderildi/)).toBeNull()
  })
})

describe('Tur 84: "Şimdi gönder" sonucu dürüst yazılır', () => {
  it.each([
    [{ durum: 'suruyor', alici: 1 }, 'Gönderim başladı'],
    [{ alici: 1, gonderilen: 0, pencere: 'suruyor', atlandi: 'aynı gönderim sürüyor' }, 'Yeni gönderim başlatılmadı'],
    [{ alici: 0, gonderilen: 0, atlandi: 'kurucu devre dışı' }, 'Gönderilmedi'],
    [{ alici: 0, gonderilen: 0 }, 'Yeni gönderim olmadı'],
    [{ alici: 2, gonderilen: 0, bos_yetki: 2 }, 'Yeni gönderim olmadı'],
    [{ alici: 3, gonderilen: 1, hata: 1 }, 'Kısmen gönderildi'],
    [{ alici: 2, gonderilen: 2 }, 'Şimdi gönderildi'],
  ])('başlık %j → %s', (ham, baslik) => {
    expect(gonderimBasligi(gonderimSonucuOku(ham)!)).toBe(baslik)
  })

  it('kimseye gitmeyen yanıt "Şimdi gönderildi" demez; okunamayan yanıt "Gönderildi" demez', async () => {
    sunucu({ kayit: { ...ZAMANLAMA, simdi: { alici: 0, gonderilen: 0 } }, liste: [ZAMANLAMA] })
    const { unmount } = ciz(<Zamanlananlar masaustu izin={{ kur: true, paylas: true, zamanla: true }} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Şimdi gönder' }))
    expect(await screen.findByText(/Yeni gönderim olmadı · Ortak harcama/)).toBeInTheDocument()
    expect(screen.queryByText(/Şimdi gönderildi/)).toBeNull()
    unmount()
    sunucu({ kayit: { ...ZAMANLAMA }, liste: [ZAMANLAMA] })
    ciz(<Zamanlananlar masaustu izin={{ kur: true, paylas: true, zamanla: true }} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Şimdi gönder' }))
    expect(await screen.findByText(/Sonuç okunamadı · Ortak harcama/)).toBeInTheDocument()
    expect(screen.getByTestId('zamanlama-simdi-sonuc')).toHaveTextContent('Gönderim sonucu okunamadı. Gelen raporlar kutusundan kontrol edin.')
  })

  /** Basış "suruyor" döner, liste koşuyu görür, sonra `bitmis` satırıyla biter. */
  async function basVeBitir(bitmis: Record<string, unknown>) {
    let liste: unknown[] = [ZAMANLAMA]
    mockServer((url) => {
      if (url.pathname === '/api/raporlar/zamanlamalar') return ok(liste)
      if (url.pathname === '/api/raporlar/zamanlamalar/3') {
        liste = [{ ...ZAMANLAMA, gonderim_suruyor: true, simdi_son: { durum: 'suruyor', zaman: '2026-11-09 10:00' } }]
        return ok({ ...ZAMANLAMA, simdi: { durum: 'suruyor', alici: 2 } })
      }
      if (url.pathname.startsWith('/api/raporlar/gelen')) return ok({ okunmamis: 0, kayitlar: [] })
      return undefined
    })
    vi.useFakeTimers({ shouldAdvanceTime: true })
    ciz(<Zamanlananlar masaustu izin={{ kur: true, paylas: true, zamanla: true }} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Şimdi gönder' }))
    expect(await screen.findByTestId('zamanlama-simdi-sonuc')).toHaveTextContent('Gönderim hazırlanıyor (2 alıcı)')
    await waitFor(() => expect(screen.getAllByText('Gönderiliyor').length).toBeGreaterThan(0))
    liste = [{ ...ZAMANLAMA, ...bitmis }]
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5100)
    })
    await waitFor(() => expect(screen.getByTestId('zamanlama-simdi-sonuc')).not.toHaveTextContent('hazırlanıyor'))
  }

  it('hazırlanıyor kartı koşu tamam bitince gerçek sayıya döner', async () => {
    await basVeBitir({ simdi_son: { durum: 'tamam', zaman: '2026-11-09 10:00' }, son_sonuc: { alici: 2, gonderilen: 1, hata: 0, bos_yetki: 1 } })
    expect(screen.getByText(/Şimdi gönderildi · Ortak harcama/)).toBeInTheDocument()
    expect(screen.getByTestId('zamanlama-simdi-sonuc')).toHaveTextContent('1 kişinin “Gelen raporlar” kutusuna düştü · 1 kişiye yetkisi raporu boşalttığı için gitmedi')
  })

  it.each(['hata', 'yarim'])('hazırlanıyor kartı koşu %s bitince "tamamlanamadı" olur', async (durum) => {
    await basVeBitir({ simdi_son: { durum, zaman: '2026-11-09 10:00' } })
    expect(screen.getByText(/Gönderim tamamlanamadı · Ortak harcama/)).toBeInTheDocument()
    expect(screen.getByTestId('zamanlama-simdi-sonuc')).toHaveTextContent('Rapor hazırlanırken sorun çıktı, kutulara düşmemiş olabilir. Gelen raporlar kutusunu kontrol edip yeniden deneyin.')
    expect(screen.queryByText(/Şimdi gönderildi/)).toBeNull()
  })

  it('hazırlanıyor kartı koşu atlanınca nedeni yazar', async () => {
    await basVeBitir({ simdi_son: { durum: 'atlandi', zaman: '2026-11-09 10:00' }, son_sonuc: { alici: 0, gonderilen: 0, atlandi: 'kurucu devre dışı' } })
    expect(screen.getByText(/Gönderilmedi · Ortak harcama/)).toBeInTheDocument()
    expect(screen.getByTestId('zamanlama-simdi-sonuc')).toHaveTextContent('Gönderilmedi: kurucu devre dışı')
  })

  it('tamam ama son_sonuc biçimi uyumsuz: "Şimdi gönderildi" demez, satır metnine düşer, uyarı tonunda', async () => {
    await basVeBitir({ simdi_son: { durum: 'tamam', zaman: '2026-11-09 10:00' }, son_sonuc: { alici: 2 } })
    expect(screen.getByText(/Gönderim tamamlandı · Ortak harcama/)).toBeInTheDocument()
    expect(screen.getByTestId('zamanlama-simdi-sonuc')).toHaveTextContent('0 / 2 gitti')
    expect(screen.queryByText(/Şimdi gönderildi/)).toBeNull()
  })

  const satir = (ek: Record<string, unknown>) => zamanlamaOku({ id: 3, ...ek })!
  const Z = '2026-11-09 10:00'
  const KISMI = { simdi_son: { durum: 'hata', zaman: Z }, son_sonuc: { vade: Z, alici: 3, gonderilen: 1, hata: 1, basarisiz: ['mert'] } }

  it('hazırlanıyor kartı kısmi hatada "Kısmen gönderildi" olur, sayılar yazılır', async () => {
    await basVeBitir(KISMI)
    expect(screen.getByText(/Kısmen gönderildi · Ortak harcama/)).toBeInTheDocument()
    expect(screen.getByTestId('zamanlama-simdi-sonuc')).toHaveTextContent('1 kişinin “Gelen raporlar” kutusuna düştü · 1 kişi için üretilemedi: mert')
    expect(screen.queryByText(/Gönderim tamamlanamadı/)).toBeNull()
  })

  it.each([
    ['kimseye gitmedi', { vade: Z, alici: 2, gonderilen: 0, hata: 2 }],
    ['sonuç okunamadı', { alici: 2 }],
    ['sonuç önceki koşunun', { vade: '2026-11-02 08:00', alici: 3, gonderilen: 1, hata: 1 }],
  ])('hata + %s: kart ve satır "tamamlanamadı" der, sayı yazmaz', (_ad, son_sonuc) => {
    const z = satir({ simdi_son: { durum: 'hata', zaman: Z }, son_sonuc })
    expect(gonderimBitisKarti(z)?.baslik).toBe('Gönderim tamamlanamadı')
    expect(sonGonderimYazisi(z)).toBe('09.11.2026 10:00 · Son gönderim tamamlanamadı')
  })

  it('satır: kısmi hatada "tamamlanamadı" yazmaz, sayıları yazar', () => {
    expect(sonGonderimYazisi(satir(KISMI))).toBe('09.11.2026 10:00 · 1 / 3 gitti · 1 kişi için üretilemedi')
  })

  it('koşu yarım kaldıysa son_sonuc dolu olsa da kart "tamamlanamadı" der', () => {
    expect(gonderimBitisKarti(satir({ ...KISMI, simdi_son: { durum: 'yarim', zaman: Z } }))?.baslik).toBe('Gönderim tamamlanamadı')
  })

  it('başka satır sürerken kart kendi satırı bitince sonuca döner', async () => {
    const DIGER = { ...ZAMANLAMA, id: 4, ad: 'Diğer rapor', gonderim_suruyor: true, simdi_son: { durum: 'suruyor', zaman: Z } }
    let liste: unknown[] = [ZAMANLAMA, DIGER]
    mockServer((url) => {
      if (url.pathname === '/api/raporlar/zamanlamalar') return ok(liste)
      if (url.pathname === '/api/raporlar/zamanlamalar/3') {
        liste = [{ ...ZAMANLAMA, gonderim_suruyor: true, simdi_son: { durum: 'suruyor', zaman: Z } }, DIGER]
        return ok({ ...ZAMANLAMA, simdi: { durum: 'suruyor', alici: 2 } })
      }
      if (url.pathname.startsWith('/api/raporlar/gelen')) return ok({ okunmamis: 0, kayitlar: [] })
      return undefined
    })
    vi.useFakeTimers({ shouldAdvanceTime: true })
    ciz(<Zamanlananlar masaustu izin={{ kur: true, paylas: true, zamanla: true }} />)
    fireEvent.click((await screen.findAllByRole('button', { name: 'Şimdi gönder' }))[0]!)
    expect(await screen.findByTestId('zamanlama-simdi-sonuc')).toHaveTextContent('hazırlanıyor')
    liste = [{ ...ZAMANLAMA, simdi_son: { durum: 'tamam', zaman: Z }, son_sonuc: { vade: Z, alici: 2, gonderilen: 2 } }, DIGER]
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5100)
    })
    await waitFor(() => expect(screen.getByText(/Şimdi gönderildi · Ortak harcama/)).toBeInTheDocument())
    expect(screen.getAllByText('Gönderiliyor').length).toBeGreaterThan(0)
  })

  it('PUT "suruyor", liste koşuyu bitmiş gösteriyor: kart sonuca döner, eski simdi_son ile sonuç üretilmez, kutular tazelenir', async () => {
    const ESKI = { simdi_son: { durum: 'tamam', zaman: '2026-11-02 09:00' }, son_sonuc: { vade: '2026-11-02 09:00', alici: 9, gonderilen: 9 } }
    let liste: unknown[] = [{ ...ZAMANLAMA, ...ESKI }]
    let kapi: Promise<void> | null = null
    let ac: () => void = () => undefined
    const { fetchMock } = mockServer((url) => {
      if (url.pathname === '/api/raporlar/zamanlamalar') return ok(liste)
      if (url.pathname === '/api/raporlar/zamanlamalar/3') {
        liste = [{ ...ZAMANLAMA, simdi_son: { durum: 'tamam', zaman: Z }, son_sonuc: { vade: Z, alici: 2, gonderilen: 2 } }]
        kapi = new Promise((r) => {
          ac = r
        })
        return ok({ ...ZAMANLAMA, simdi: { durum: 'suruyor', alici: 2 } })
      }
      if (url.pathname.startsWith('/api/raporlar/gelen')) return ok({ okunmamis: 0, kayitlar: [] })
      return undefined
    })
    vi.stubGlobal('fetch', async (input: RequestInfo | URL, init: RequestInit = {}) => {
      if (new URL(String(input), 'http://localhost').pathname === '/api/raporlar/zamanlamalar' && kapi) await kapi
      return fetchMock(input, init)
    })
    const qc = createQueryClient()
    const tazeleme = vi.spyOn(qc, 'invalidateQueries')
    ciz(<Zamanlananlar masaustu izin={{ kur: true, paylas: true, zamanla: true }} />, qc)
    fireEvent.click(await screen.findByRole('button', { name: 'Şimdi gönder' }))
    await waitFor(() => expect(kapi).not.toBeNull())
    await act(async () => {
      await new Promise((r) => window.setTimeout(r, 50))
    })
    expect(screen.queryByTestId('zamanlama-simdi-sonuc')).toBeNull() // liste tazelenmeden kart yok: eski kayıtla karar verilmez
    ac()
    expect(await screen.findByText(/Şimdi gönderildi · Ortak harcama/)).toBeInTheDocument()
    expect(screen.getByTestId('zamanlama-simdi-sonuc')).toHaveTextContent('2 kişinin')
    expect(screen.getByTestId('zamanlama-simdi-sonuc')).not.toHaveTextContent('9 kişinin')
    expect(tazeleme.mock.calls.filter(([f]) => f?.queryKey?.[1] === '/api/raporlar/gelen').length).toBeGreaterThanOrEqual(2) // basış + bitiş
  })

  it('satır: "Şimdi gönder" kaydı varken "henüz gönderilmedi" yazmaz, tarih yenisinden', async () => {
    const simdi = { simdi_son: { durum: 'tamam', zaman: '2026-11-09 10:00' } }
    sunucu({ liste: [{ ...ZAMANLAMA, ...simdi, son_calisma: null, son_sonuc: null }] })
    ciz(<Zamanlananlar masaustu izin={{ kur: true, paylas: true, zamanla: true }} />)
    expect((await screen.findAllByText(/09\.11\.2026 10:00/)).length).toBeGreaterThan(0)
    expect(screen.queryByText(/henüz gönderilmedi/)).toBeNull()
    const sonuc = { son_sonuc: { alici: 2, gonderilen: 2 } }
    expect(sonGonderimYazisi(satir({ ...simdi, ...sonuc, son_calisma: '2026-11-02 08:00' }))).toBe('09.11.2026 10:00 · 2 / 2 gitti')
    expect(sonGonderimYazisi(satir({ ...simdi, ...sonuc, son_calisma: '2026-11-16 08:00' }))).toBe('16.11.2026 08:00 · 2 / 2 gitti')
    expect(sonGonderimZamani(satir({ ...simdi, son_calisma: '2026-11-02 08:00' }))).toBe('2026-11-09 10:00')
    expect(sonGonderimYazisi(satir({}))).toBe('henüz gönderilmedi')
  })

  it.each(['hata', 'yarim'])('satır: yeni kayıt %s ise "tamamlanamadı"; eski kayıtta zamanlayıcı sonucu kalır', (durum) => {
    const simdi = { simdi_son: { durum, zaman: '2026-11-09 10:00' }, son_sonuc: { alici: 2, gonderilen: 2 } }
    expect(sonGonderimYazisi(satir({ ...simdi, son_calisma: '2026-11-02 08:00' }))).toBe('09.11.2026 10:00 · Son gönderim tamamlanamadı')
    expect(sonGonderimYazisi(satir({ ...simdi, son_calisma: null }))).toBe('09.11.2026 10:00 · Son gönderim tamamlanamadı')
    expect(sonGonderimYazisi(satir({ ...simdi, son_calisma: '2026-11-16 08:00' }))).toBe('16.11.2026 08:00 · 2 / 2 gitti')
  })
})

describe('Tur 84: kod sütunu taşmaz', () => {
  const UZUN = 'ABCD-1234567890-XYZ-001'

  it('kod türü 240 px’e kadar genişler, dar ekranda daralmaz', () => {
    expect(turDavranisi('kod')).toMatchObject({ max: 240, kesme: 'orta', buyume: 0 })
    const genis = sutunGenislikleri([{ anahtar: 'k', tur: 'kod', ideal: 202 }], 1000)
    expect(genis.genislik.k).toBe(202)
    const tavan = sutunGenislikleri([{ anahtar: 'k', tur: 'kod', ideal: 400 }], 1000)
    expect(tavan.genislik.k).toBe(240)
  })

  it('uzun değer ortadan bölünür, tam değer ipucunda ve metin bütün; kısa değer bölünmez', () => {
    const { container } = render(<div>{hucreKesmesi('kod', UZUN)}</div>)
    const kap = container.querySelector('.dui-orta-kes')
    expect(kap).toHaveAttribute('title', UZUN)
    expect(kap?.textContent).toBe(UZUN)
    expect(container.querySelector('.dui-orta-kes__son')?.textContent).toBe(UZUN.slice(-8))
    expect(hucreKesmesi('kod', 'KISA-1')).toBe('KISA-1')
    expect(hucreKesmesi('metin', UZUN)).toBe(UZUN)
    expect(hucreKesmesi('tutar', UZUN)).toBe(UZUN)
  })

  it('bağlantı içindeki kod da kesilir, bağlantı korunur', () => {
    const { container } = render(<div>{hucreKesmesi('kod', <a href="#k">{UZUN}</a>)}</div>)
    expect(container.querySelector('a .dui-orta-kes')).toHaveAttribute('title', UZUN)
  })

  it('GroupTable veri hücresi aynı yardımcıdan geçer; ara toplam satırı kesilmez', () => {
    const { container } = render(
      <GroupTable
        label="Gruplu"
        head={['Kod', 'Ad']}
        turler={['kod', 'metin']}
        blocks={[{ key: 'b', rows: [{ key: 'r', cells: [UZUN, 'Ürün'] }, { key: 't', group: 1, cells: [`${UZUN} toplam`, ''] }] }]}
      />,
    )
    const hucreler = container.querySelectorAll('td.dui-tur-kod')
    expect(hucreler[0]?.querySelector('.dui-orta-kes')).toHaveAttribute('title', UZUN)
    expect(hucreler[1]?.querySelector('.dui-orta-kes')).toBeNull()
  })

  it('DataTable hücresi de aynı yardımcıdan geçer', () => {
    const { container } = render(
      <DataTable
        label="Kodlar"
        rows={[{ id: '1', kod: UZUN }]}
        rowKey={(r: { id: string; kod: string }) => r.id}
        columns={[{ key: 'kod', header: 'Kod', tur: 'kod', cell: (r: { id: string; kod: string }) => r.kod }]}
      />,
    )
    expect(container.querySelector('.dui-tur-kod .dui-orta-kes')).toHaveAttribute('title', UZUN)
  })
})
