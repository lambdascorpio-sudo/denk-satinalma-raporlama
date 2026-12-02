/** Tur 50-B (Mesaj 39 karar 1–2, 7–10): kütüphane (satırın tamamı tek bağlantı, rozetler, çipler, üst giriş noktaları,
 * izin kilidi) · Paylaş/Zamanla tek pencere (sekmeler, yetki önizlemesi, başarı/hata/yeniden dene, 5 soru + cümle +
 * sonraki 3) · Zamanlananlar (Duraklat, Veri yoksa, gönderim geçmişi) · Gelen raporlar (bölme, okunmamış, veri anı,
 * Gönderdikleriniz, sayfalama). Veriler uydurma. */
import { QueryClientProvider } from '@tanstack/react-query'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createQueryClient } from '../api/query'
import { RaporlarPage } from '../pages/raporlar/RaporlarPage'
import { PaylasZamanlaDialog, Zamanlananlar } from '../pages/raporlar/PaylasZamanla'
import { cipSayilari, konularOku, sutunlaraDagit, YILDIZ_ANAHTAR } from '../pages/raporlar/hazir'
import { aliciGorunumuOku, gonderimSonucuOku, kisaZaman, onizlemeDurumu, onizlemeMetni, paylasimDurumu, zamanRozeti } from '../pages/raporlar/paylasim'
import { ADMIN, COMPANIES, excelOgesi, mockServer, renderApp, type Handler } from './harness'

const ok = (body: unknown) => ({ status: 200, body })
type Cagri = { method: string; path: string; body?: unknown }

const rapor = (id: string, konu: string, soru: string) => ({ id, konu, soru, aciklama: `${soru} açıklaması`, kilit: null, motor_tanimi: null })
const KATALOG = {
  tabanlar: [],
  boyutlar: [],
  olculer: [],
  konular: [
    { anahtar: 'harcama', ad: 'Harcama', raporlar: [rapor('h1', 'harcama', 'Ne kadar harcadık?'), rapor('h2', 'harcama', 'Tek kaynak ürünler?'), rapor('h3', 'harcama', 'Firma başına harcama?')] },
    { anahtar: 'teslim', ad: 'Teslim', raporlar: [rapor('t1', 'teslim', 'Geciken tedarikçiler?'), rapor('t2', 'teslim', 'Termin sapması?')] },
    { anahtar: 'fatura', ad: 'Fatura', raporlar: [rapor('f1', 'fatura', 'Fatura eşleşmesi?')] },
  ],
}
const ZAMAN = {
  id: 3, rapor_id: null, hazir_id: 'h1', ad: 'Ne kadar harcadık?', siklik: 'haftalik', gun: 0, saat: '08:00', siklik_metni: 'her Pzt 08:00',
  kayan_donem: 'bu_yil', donem_metni: 'Yılbaşından bugüne', kapsam: {}, bicim: 'xlsx', veri_yoksa: 'gonderme', aktif: true,
  alicilar: [{ tur: 'kullanici', id: 5, ad: 'Ayşe', profil: null, kisi: 1 }], alici_sayisi: 1, sahip: 'admin',
  son_calisma: '2026-10-12 08:00', son_sonuc: null, sonraki: '2026-10-19 08:00', sonraki_uc: ['2026-10-19 08:00', '2026-10-26 08:00', '2026-11-02 08:00'],
  gecmis: [
    { vade: '2026-10-12 08:00', gonderilen: 2, bos_yetki: 0, veri_yok: 0, hata: 1, acilan: 1, hatali: ['Mert'] },
    { vade: '2026-10-05 08:00', gonderilen: 0, bos_yetki: 0, veri_yok: 3, hata: 0, acilan: 0, hatali: [] },
  ],
}
const DURAK = { ...ZAMAN, id: 4, hazir_id: 't1', ad: 'Geciken tedarikçiler?', siklik: 'gunluk', saat: '07:30', aktif: false, sonraki: null, sonraki_uc: [], gecmis: [] }
const KAYITLAR = [{ id: 7, name: 'Benim raporum', taban: 'firma', owner: 'admin', mine: true, alici_sayisi: 2, last_run_at: null, dropped: 0 }]

function kutupSunucusu(): Handler {
  return (url) => {
    if (url.pathname === '/api/raporlar/katalog') return ok(KATALOG)
    if (url.pathname === '/api/raporlar') return ok(KAYITLAR)
    if (url.pathname === '/api/raporlar/zamanlamalar') return ok([ZAMAN, DURAK])
    if (url.pathname === '/api/raporlar/gelen/sayi') return ok({ okunmamis: 2 })
    return undefined
  }
}

function ciz(el: React.ReactNode, yol = '/raporlar') {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[yol]}>{el}</MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

describe('Kütüphane (karar 1–2)', () => {
  it('satırın TAMAMI tek bağlantı: soru + açıklama + rozetler içinde, satırda düğme yok; 40 px kuralı CSS’te', async () => {
    window.localStorage.setItem(YILDIZ_ANAHTAR, JSON.stringify(['h2']))
    mockServer(kutupSunucusu())
    ciz(<RaporlarPage />)
    const bag = await screen.findByRole('link', { name: 'Ne kadar harcadık?' })
    expect(bag).toHaveClass('dui-rk-satir')
    expect(bag).toHaveAccessibleDescription('Ne kadar harcadık? açıklaması')
    expect(within(bag).getByText('Ne kadar harcadık? açıklaması')).toBeInTheDocument()
    expect(within(bag).getByText(/Pzt 08:00/)).toBeInTheDocument() // Zamanlanmış rozeti
    expect(within(screen.getByRole('link', { name: 'Geciken tedarikçiler?' })).getByText(/duraklatıldı/)).toBeInTheDocument()
    expect(within(screen.getByRole('link', { name: 'Tek kaynak ürünler?' })).getByText('yıldızlı')).toBeInTheDocument()
    const izgara = screen.getByTestId('kutup-izgara')
    expect(izgara).toHaveAttribute('data-sutun', '4')
    expect(within(izgara).queryAllByRole('button')).toHaveLength(0) // ikinci tıklama hedefi yok
    const css = readFileSync(resolve(__dirname, '../styles/app.css'), 'utf8')
    const kural = /\.dui-rk-satir \{[^}]*min-height: (\d+)px/.exec(css)
    expect(Number(kural?.[1])).toBeGreaterThanOrEqual(39)
  })

  it('üst giriş noktaları: Gelen · N yeni, Zamanlananlar · N · sonraki; Raporlarım’da Paylaşıldı rozeti', async () => {
    mockServer(kutupSunucusu())
    ciz(<RaporlarPage />)
    await waitFor(() => expect(screen.getByTestId('kutup-gelen')).toHaveTextContent('Gelen raporlar · 2 yeni'))
    await waitFor(() => expect(screen.getByTestId('kutup-zamanlananlar')).toHaveTextContent('Zamanlananlar · 2 · sonraki Pzt 08:00'))
    fireEvent.click(screen.getByRole('radio', { name: 'Raporlarım' }))
    const bag = await screen.findByRole('link', { name: 'Benim raporum' })
    expect(within(bag).getByText(/2 kişi/)).toBeInTheDocument()
    fireEvent.click(screen.getByTestId('kutup-zamanlananlar'))
    expect(await screen.findByRole('dialog', { name: 'Zamanlananlar' })).toHaveTextContent('Gönderim geçmişi')
  })

  it('arama + çoklu konu çipi: sayılar aramayla güncellenir, 0 olan soluk ama yerinde', async () => {
    mockServer(kutupSunucusu())
    ciz(<RaporlarPage />)
    await screen.findByRole('region', { name: 'Harcama' })
    const cip = (ad: string) => screen.getAllByTestId('konu-cipi').find((c) => c.textContent?.startsWith(ad))!
    expect(cip('Harcama')).toHaveTextContent('Harcama 3')
    fireEvent.change(screen.getByRole('searchbox', { name: 'Rapor ara' }), { target: { value: 'tedarikçi' } })
    expect(cip('Harcama')).toHaveTextContent('Harcama 0')
    expect(cip('Harcama')).toHaveClass('dui-rk-cip--bos')
    expect(cip('Teslim')).toHaveTextContent('Teslim 1')
    fireEvent.change(screen.getByRole('searchbox', { name: 'Rapor ara' }), { target: { value: '' } })
    fireEvent.click(cip('Teslim'))
    fireEvent.click(cip('Fatura'))
    expect(screen.queryByRole('region', { name: 'Harcama' })).toBeNull()
    expect(screen.getByRole('region', { name: 'Teslim' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Fatura' })).toBeInTheDocument()
    expect(cip('Teslim')).toHaveAttribute('aria-pressed', 'true')
  })

  it('"Yeni rapor" izin kapalıysa kilitli + neden; açıkken Boş rapor · Şablondan', async () => {
    mockServer(kutupSunucusu())
    const { unmount } = ciz(<RaporlarPage izin={{ kur: false, paylas: true, zamanla: true }} />)
    expect(await screen.findByRole('button', { name: 'Yeni rapor' })).toBeDisabled()
    expect(screen.getByTestId('yeni-rapor-neden')).toHaveTextContent('Rolünüz rapor kurmaya izin vermiyor') // Tur 50-M: metin 50-C'nin
    expect(screen.queryByRole('link', { name: 'Yeni rapor' })).toBeNull()
    expect(screen.queryByText('Şablondan')).toBeNull()
    unmount()
    ciz(<RaporlarPage />)
    expect(await screen.findByRole('link', { name: 'Yeni rapor' })).toHaveAttribute('href', '/raporlar/yeni')
    expect(screen.getByText('Şablondan')).toBeInTheDocument()
  })

  it('tablet 2 sütun + konu başına 3 satır ve "N rapor daha"; telefon akordeon', async () => {
    const ekran = (q: RegExp) =>
      vi.stubGlobal('matchMedia', (s: string) => ({ matches: q.test(s), media: s, onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false }))
    ekran(/1279px/)
    mockServer(((url) => (url.pathname === '/api/raporlar/katalog' ? ok({ ...KATALOG, konular: [{ ...KATALOG.konular[0], raporlar: [...KATALOG.konular[0]!.raporlar, rapor('h4', 'harcama', 'Dördüncü?'), rapor('h5', 'harcama', 'Beşinci?')] }] }) : kutupSunucusu()(url, {}))))
    const { unmount } = ciz(<RaporlarPage />)
    expect(await screen.findByTestId('kutup-izgara')).toHaveAttribute('data-sutun', '2')
    expect(within(screen.getByRole('region', { name: 'Harcama' })).getAllByRole('link')).toHaveLength(3)
    fireEvent.click(screen.getByRole('button', { name: '2 rapor daha' }))
    expect(within(screen.getByRole('region', { name: 'Harcama' })).getAllByRole('link')).toHaveLength(5)
    unmount()
    ekran(/max-width/)
    ciz(<RaporlarPage />)
    expect(await screen.findByTestId('kutup-akordeon')).toBeInTheDocument()
  })

  it('saf: sütunlara dengeli dağıtım, çip sayıları', () => {
    const g = [8, 7, 6, 6, 6, 6, 7, 5].map((n, i) => ({ anahtar: String(i), raporlar: Array.from({ length: n }) }))
    const s = sutunlaraDagit(g, 4)
    const boy = s.map((c) => c.reduce((t, x) => t + x.raporlar.length + 1, 0))
    expect(s.flat()).toHaveLength(8)
    expect(Math.max(...boy) - Math.min(...boy)).toBeLessThanOrEqual(2)
    expect(cipSayilari(konularOku(KATALOG), 'harcama')).toEqual({ harcama: 3, teslim: 0, fatura: 0 })
    expect(kisaZaman('2026-10-19 08:00')).toBe('Pzt 08:00')
    expect(zamanRozeti({ aktif: false, siklik: 'gunluk', gun: null, saat: '07:30' })).toBe('duraklatıldı')
    expect(zamanRozeti({ aktif: true, siklik: 'aylik', gun: 1, saat: '09:00' })).toBe('Ayın 1’i 09:00')
  })
})

// ─── Paylaş + Zamanla penceresi ──────────────────────────────────────────────────────────────────────────────────────

const ALICILAR = {
  kullanicilar: [
    { id: 5, ad: 'Ayşe', profil: 'Firma A', ben: false },
    { id: 6, ad: 'Burak', profil: 'Satınalmacı', ben: false },
    { id: 8, ad: 'Hakan', profil: 'Kapalı', ben: false },
  ],
  profiller: [],
  tum_kullanicilar: null,
}
const GORUNUMLER: Record<string, unknown> = {
  5: { ayni: true, kapsam: null, bos: null, sayilar: [], satir: 1723, benim_satir: 1723 },
  6: { ayni: false, kapsam: 'yalnız kendi siparişleri', bos: null, sayilar: [], satir: 214, benim_satir: 1723 },
  8: { ayni: false, kapsam: null, bos: 'Bu alıcının yetkisiyle rapor boş — görmez', sayilar: [], satir: null, benim_satir: null },
}
const kisi = (id: number, ad: string, durum: string, gelen_id: number | null, kod: string | null = null) => ({ id, ad, durum, gelen_id, zaman: gelen_id ? '2026-10-13 09:15' : null, kod })

function pencereSunucusu(cagrilar: Cagri[], put: (body: { yeniden?: number[] }) => { status: number; body?: unknown }): Handler {
  return (url, init) => {
    const method = String(init.method ?? 'GET')
    const body = typeof init.body === 'string' ? JSON.parse(init.body) : undefined
    cagrilar.push({ method, path: url.pathname, body })
    if (url.pathname === '/api/raporlar/7/paylasim') return method === 'PUT' ? put(body) : ok({ rapor_id: 7, hedefler: [], alici_sayisi: 0 })
    if (url.pathname === '/api/raporlar/alicilar') return ok(ALICILAR)
    if (url.pathname === '/api/raporlar/alici-gorunumu') return ok(GORUNUMLER[url.searchParams.get('hedef_id') ?? ''])
    if (url.pathname === '/api/raporlar/zamanlamalar' && method === 'POST') return ok({ ...ZAMAN, simdi: null })
    return undefined
  }
}

async function ekle(dlg: HTMLElement, ...ids: number[]) {
  for (const id of ids) {
    const sec = await within(dlg).findByRole('combobox', { name: 'Kişi ya da profil ekleyin' })
    await waitFor(() => expect(within(sec).getAllByRole('option').length).toBeGreaterThan(1))
    fireEvent.change(sec, { target: { value: `kullanici:${id}` } })
  }
}

describe('Paylaş + Zamanla tek pencere (karar 7–9)', () => {
  it('yetki önizlemesi üç durum; gönderilemez üstü çizili ve düğme sayısına girmez', async () => {
    mockServer(pencereSunucusu([], () => ok({})))
    ciz(<PaylasZamanlaDialog kaynak={{ raporId: 7 }} ad="Karne" open onClose={() => undefined} />)
    const dlg = await screen.findByRole('dialog')
    expect(within(dlg).getByRole('tab', { name: /Paylaş/ })).toHaveAttribute('aria-selected', 'true')
    await ekle(dlg, 5, 6, 8)
    await waitFor(() => expect(within(dlg).getAllByTestId('alici-satiri').map((r) => r.getAttribute('data-durum'))).toEqual(['ayni', 'farkli', 'gonderilemez']))
    const satir = within(dlg).getAllByTestId('alici-gorecegi')
    expect(satir[0]).toHaveTextContent('aynı görür · 1.723 satır')
    expect(satir[1]).toHaveTextContent('kendi yetkisiyle görür · 214 / 1.723 satır')
    expect(satir[2]).toHaveTextContent('gönderilemez — Bu alıcının yetkisiyle rapor boş')
    expect(within(dlg).getByText('Hakan').tagName).toBe('S')
    expect(within(dlg).getByRole('button', { name: '2 kişiye gönder' })).toBeEnabled()
    expect(within(dlg).getByTestId('paylas-cumle')).toHaveTextContent('Hakan gönderilemez')
  })

  it('başarı yalnız her alıcı için gelen kaydı dönünce: kişi başı saat', async () => {
    const cagrilar: Cagri[] = []
    mockServer(pencereSunucusu(cagrilar, () => ok({ teslim: { alici: 2, gonderilen: 2, bos_yetki: 0, hata: 0, istek_no: 'ab12cd34', kisiler: [kisi(5, 'Ayşe', 'gitti', 101), kisi(6, 'Burak', 'gitti', 102)] } })))
    ciz(<PaylasZamanlaDialog kaynak={{ raporId: 7 }} ad="Karne" open onClose={() => undefined} />)
    const dlg = await screen.findByRole('dialog')
    await ekle(dlg, 5, 6)
    fireEvent.click(await within(dlg).findByRole('button', { name: '2 kişiye gönder' }))
    expect(await within(dlg).findByText('2 kişiye gönderildi — gelen kutularına düştü')).toBeInTheDocument()
    expect(within(dlg).getAllByTestId('kisi-sonucu')[0]).toHaveTextContent('Ayşe · gelen kutusuna düştü 13.10.2026 09:15')
    expect(cagrilar.find((c) => c.method === 'PUT')?.body).toEqual({ hedefler: [{ tur: 'kullanici', id: 5 }, { tur: 'kullanici', id: 6 }] })
  })

  it('kişi başı kayıt dönmezse "gönderildi" denmez', async () => {
    mockServer(pencereSunucusu([], () => ok({ teslim: { alici: 1, gonderilen: 1, bos_yetki: 0, hata: 0 } })))
    ciz(<PaylasZamanlaDialog kaynak={{ raporId: 7 }} ad="Karne" open onClose={() => undefined} />)
    const dlg = await screen.findByRole('dialog')
    await ekle(dlg, 5)
    fireEvent.click(await within(dlg).findByRole('button', { name: '1 kişiye gönder' }))
    expect(await within(dlg).findByText(/Gönderim doğrulanamadı/)).toBeInTheDocument()
    expect(within(dlg).queryByText(/gelen kutularına düştü/)).toBeNull()
  })

  it('hata: kaç kişiye gitti, gitmeyen, kod + istek no; Yeniden dene YALNIZ gitmeyene', async () => {
    const cagrilar: Cagri[] = []
    mockServer(
      pencereSunucusu(cagrilar, (b) =>
        b.yeniden
          ? ok({ teslim: { alici: 1, gonderilen: 1, bos_yetki: 0, hata: 0, istek_no: 'ff00ff00', kisiler: [kisi(6, 'Burak', 'gitti', 103)] } })
          : ok({ teslim: { alici: 2, gonderilen: 1, bos_yetki: 0, hata: 1, istek_no: 'ab12cd34', basarisiz: ['Burak'], kisiler: [kisi(5, 'Ayşe', 'gitti', 101), kisi(6, 'Burak', 'hata', null, 'INBOX_WRITE_FAILED')] } }),
      ),
    )
    ciz(<PaylasZamanlaDialog kaynak={{ raporId: 7 }} ad="Karne" open onClose={() => undefined} />)
    const dlg = await screen.findByRole('dialog')
    await ekle(dlg, 5, 6)
    fireEvent.click(await within(dlg).findByRole('button', { name: '2 kişiye gönder' }))
    expect(await within(dlg).findByText('1 / 2 kişiye gitti')).toBeInTheDocument()
    expect(within(dlg).getByTestId('paylas-kod')).toHaveTextContent('sunucu kodu INBOX_WRITE_FAILED · istek no ab12cd34')
    expect(within(dlg).getAllByTestId('kisi-sonucu')[1]).toHaveTextContent('Burak · gitmedi · INBOX_WRITE_FAILED')
    fireEvent.click(within(dlg).getByRole('button', { name: 'Yeniden dene · 1 kişi' }))
    expect(await within(dlg).findByText('2 kişiye gönderildi — gelen kutularına düştü')).toBeInTheDocument()
    const putlar = cagrilar.filter((c) => c.method === 'PUT')
    expect(putlar).toHaveLength(2)
    expect((putlar[1]?.body as { yeniden: number[] }).yeniden).toEqual([6])
  })

  it('HTTP hatası: "Paylaşılamadı", kimseye gitmedi, HTTP kodu; pencere açık', async () => {
    mockServer(pencereSunucusu([], () => ({ status: 500, body: { detail: 'Veritabanı kilitli' } })))
    const kapandi = vi.fn()
    ciz(<PaylasZamanlaDialog kaynak={{ raporId: 7 }} ad="Karne" open onClose={kapandi} />)
    const dlg = await screen.findByRole('dialog')
    await ekle(dlg, 5)
    fireEvent.click(await within(dlg).findByRole('button', { name: '1 kişiye gönder' }))
    expect(await within(dlg).findByText('Paylaşılamadı')).toBeInTheDocument()
    expect(within(dlg).getByTestId('paylas-sonuc')).toHaveTextContent('Kimseye gitmedi. Veritabanı kilitli')
    expect(within(dlg).getByTestId('paylas-kod')).toHaveTextContent('HTTP 500')
    expect(within(dlg).getByRole('button', { name: 'Yeniden dene' })).toBeInTheDocument()
    expect(kapandi).not.toHaveBeenCalled()
  })

  it('sekmeler: hazır raporda Paylaş kilitli + neden; izin kapalı Zamanla kilitli + neden', async () => {
    mockServer(pencereSunucusu([], () => ok({})))
    ciz(<PaylasZamanlaDialog kaynak={{ hazirId: 'h1' }} ad="Hazır" open onClose={() => undefined} sekme="paylas" izin={{ kur: true, paylas: true, zamanla: false }} />)
    const dlg = await screen.findByRole('dialog')
    expect(within(dlg).getByTestId('sekme-kilit-nedeni')).toHaveTextContent('önce Kaydet')
    fireEvent.click(within(dlg).getByRole('tab', { name: /Zamanla/ }))
    expect(within(dlg).getByTestId('sekme-kilit-nedeni')).toHaveTextContent('Rolünüz zamanlamaya izin vermiyor') // Tur 50-M: metin 50-C'nin
    expect(within(dlg).queryByRole('button', { name: 'Zamanla' })).toBeNull()
  })

  it('Zamanla: 5 soru, canlı cümle seçimle değişir, kayıttan sonra sonraki 3 gönderim', async () => {
    const cagrilar: Cagri[] = []
    mockServer(pencereSunucusu(cagrilar, () => ok({})))
    ciz(<PaylasZamanlaDialog kaynak={{ hazirId: 'h1' }} ad="Hazır" open onClose={() => undefined} sekme="zamanla" />)
    const dlg = await screen.findByRole('dialog')
    for (const s of ['1 · Ne zaman', '2 · Hangi dönem', '3 · Kime', '4 · Biçim', '5 · Veri yoksa']) expect(within(dlg).getByText(new RegExp(`^${s}`))).toBeInTheDocument()
    expect(within(dlg).getByTestId('zamanla-cumle')).toHaveTextContent('Her Pzt 08:00')
    fireEvent.click(within(dlg).getByRole('radio', { name: 'Günlük' }))
    fireEvent.click(within(dlg).getByRole('radio', { name: 'O dönem gönderme' }))
    expect(within(dlg).getByTestId('zamanla-cumle')).toHaveTextContent('Her gün 08:00')
    expect(within(dlg).getByTestId('zamanla-cumle')).toHaveTextContent('veri yoksa gönderilmez')
    expect(within(dlg).getByRole('button', { name: 'Zamanla' })).toBeDisabled() // alıcı yok
    await ekle(dlg, 5, 8)
    await waitFor(() => expect(within(dlg).getByTestId('zamanla-cumle')).toHaveTextContent('1 kişinin Gelen raporlar kutusuna'))
    fireEvent.click(within(dlg).getByRole('button', { name: 'Zamanla' }))
    const uc = await within(dlg).findByTestId('zamanla-sonraki-uc')
    expect(within(uc).getAllByRole('listitem').map((x) => x.textContent)).toEqual(['19.10.2026 08:00', '26.10.2026 08:00', '02.11.2026 08:00'])
    expect(cagrilar.find((c) => c.method === 'POST')?.body).toMatchObject({ siklik: 'gunluk', veri_yoksa: 'gonderme' })
  })
})

describe('Zamanlananlar (karar 9)', () => {
  it('Sonraki / Son gönderim / Veri yoksa; Duraklat · Sürdür; gönderim geçmişi hata ve veri yok dahil', async () => {
    mockServer((url) => (url.pathname === '/api/raporlar/zamanlamalar' ? ok([ZAMAN, DURAK]) : undefined))
    ciz(<Zamanlananlar masaustu />)
    expect(await screen.findByRole('button', { name: 'Duraklat' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sürdür' })).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Şimdi gönder' })).toHaveLength(2)
    expect(screen.getByRole('columnheader', { name: /Veri yoksa/ })).toBeInTheDocument()
    const gecmis = screen.getByTestId('gonderim-gecmisi')
    const satirlar = within(gecmis).getAllByRole('listitem')
    expect(satirlar[0]).toHaveTextContent('12.10.2026 08:00 · Ne kadar harcadık? · 2 gitti · 1 açtı · 1 hata: Mert')
    expect(satirlar[1]).toHaveTextContent('3 kişiye veri yok, gönderilmedi')
  })
})

describe('Gelen raporlar (karar 10)', () => {
  const satir = (id: number, okundu: boolean) => ({ id, baslik: `Rapor ${id}`, olusma: '2026-10-13 08:00', okundu, tur: 'hazir', kurulan: null, paylasan: 'Selin', veri_yok: false, kapsam: null, dosya: true, hazir_id: 'h1', rapor_id: null, cevap: `Cevap ${id}`, yetki_degisti: false, yetki_mesaji: null })
  const KUTU = {
    okunmamis: 2,
    kayitlar: Array.from({ length: 8 }, (_, i) => satir(i + 1, i >= 2)),
    gonderdikleriniz: [{ tur: 'zamanlama', baslik: 'Karne', zaman: '2026-10-12 08:00', gitti: 2, acilan: 1, alicilar: ['Ayşe', 'Burak'], hata: 1, hatali: ['Mert'] }],
  }
  const sunucu: Handler = (url) => {
    if (url.pathname === '/api/auth/me') return ok(ADMIN)
    if (url.pathname === '/api/analytics/companies') return ok(COMPANIES)
    if (url.pathname === '/api/raporlar/gelen') return ok(KUTU)
    if (url.pathname === '/api/raporlar/gelen/sayi') return ok({ okunmamis: 2 })
    if (url.pathname === '/api/raporlar/gelen/1') return ok({ ...satir(1, false), ozet: { soru: 'S', cevap: 'Cevap 1', sayilar: [], sutunlar: [], satirlar: [], satir_sayisi: 0, dayanak: null } })
    if (url.pathname === '/api/raporlar/gelen/1/okundu') return ok({})
    return undefined
  }

  it('liste: okunmamış nokta + kalın; Gönderdikleriniz; liste sayfalı', async () => {
    mockServer(sunucu)
    renderApp('/raporlar/gelen')
    expect(await screen.findByTestId('gelen-bolmeler')).toBeInTheDocument()
    const liste = await screen.findByRole('list', { name: 'Gelen raporlar' })
    expect(within(liste).getAllByTestId('gelen-satir')).toHaveLength(6)
    expect(within(liste).getAllByTestId('okunmamis-nokta')).toHaveLength(2)
    expect(within(liste).getByText('Rapor 1').tagName).toBe('STRONG')
    expect(within(liste).getByText('Rapor 3').tagName).not.toBe('STRONG')
    fireEvent.click(screen.getByRole('button', { name: 'Gelen raporlar: sonraki sayfa' }))
    expect(within(screen.getByRole('list', { name: 'Gelen raporlar' })).getAllByTestId('gelen-satir')).toHaveLength(2)
    const gon = screen.getByRole('region', { name: 'Gönderdikleriniz' })
    expect(within(gon).getByTestId('gonderilen')).toHaveTextContent('Ayşe, Burak · 2 kişiye gitti · 1 açtı · 1 hata: Mert')
  })

  it('rapor açılınca yalnız rapor: kimden ve veri anı; Denk’te aç, Excel, PDF çubukta', async () => {
    mockServer(sunucu)
    renderApp('/raporlar/gelen?g=1')
    const cerceve = await screen.findByTestId('okuma-cercevesi')
    expect(screen.queryByRole('list', { name: 'Gelen raporlar' })).toBeNull()
    expect(within(cerceve).getByText('Selin paylaştı')).toBeInTheDocument()
    expect(within(cerceve).getByTestId('gelen-veri-ani')).toHaveTextContent('13.10.2026 08:00 verisi')
    expect(within(cerceve).getByRole('link', { name: 'Denk’te aç' })).toHaveAttribute('href', '/raporlar/hazir/h1')
    expect(cerceve.contains(excelOgesi())).toBe(true)
    expect(within(cerceve).getByRole('button', { name: 'PDF' })).toBeInTheDocument()
  })

  it('seçim yoksa rapor açılmaz (kendiliğinden okundu yapmaz)', async () => {
    const { calls } = mockServer(sunucu)
    renderApp('/raporlar/gelen')
    expect(await screen.findByRole('list', { name: 'Gelen raporlar' })).toBeInTheDocument()
    expect(screen.queryByTestId('okuma-cercevesi')).toBeNull()
    expect(calls.some((c) => c.method === 'POST')).toBe(false)
  })
})

describe('saf: önizleme ve teslim durumu', () => {
  it('önizleme durumları ve metinleri; teslim doğrulama', () => {
    const g = aliciGorunumuOku({ ayni: false, kapsam: 'x', bos: null, sayilar: [], satir: 214, benim_satir: 1723 })
    expect(onizlemeDurumu({ kisi: 1 }, g, false, false)).toBe('farkli')
    expect(onizlemeDurumu({ kisi: 0 }, g, false, false)).toBe('gonderilemez')
    expect(onizlemeDurumu({ kisi: 1 }, null, true, false)).toBe('bekliyor')
    expect(onizlemeMetni('farkli', g)).toBe('kendi yetkisiyle görür · 214 / 1.723 satır')
    const t = gonderimSonucuOku({ alici: 2, gonderilen: 2, kisiler: [kisi(5, 'A', 'gitti', 1), kisi(6, 'B', 'gitti', null)] })!
    const d = paylasimDurumu(t)
    expect(d.basarili).toBe(false) // gelen_id yoksa gitmiş sayılmaz
    expect(d.gitmeyenler.map((k) => k.id)).toEqual([6])
  })
})
