/** Tur 89-G: hazır raporun gelen görüntüsü hazır rapor sayfasının baskı bileşenleriyle çizilir (aynı KPI sayısı ve sırası,
 * sütun grubu bantları, dönem özetinde yönetici özeti ilk sayfası, "İlk 50 / N satır"); eski görüntü (alan yok) eski
 * gövdeyle çizilir; biçim seçeneği dürüst adıyla. Veriler uydurma. */
import { screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { BICIM_ADI, BICIM_SECENEKLERI, gelenOzetOku, gelenYoneticiGorunumu, zamanlamaCumlesi } from '../pages/raporlar/paylasim'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'

const ok = (body: unknown) => ({ status: 200, body })
const sayilar = ['tasarruf_oran', 'teklifli', 'harcama_kpi', 'kalem', 'urun', 'grupsuz'].map((anahtar, i) => ({
  anahtar, ad: `Sayı ${i + 1}`, deger: i === 5 ? null : (i + 1) * 10, birim: 'kalem', kural: null, n: 5, neden: i === 5 ? 'veri yok' : null,
}))
const sutunlar = [
  { anahtar: 'urun', baslik: 'Ürün', tur: 'text', grup: '' },
  { anahtar: 'harcama', baslik: 'Harcama', tur: 'money', grup: 'Harcama' },
  { anahtar: 'tasarruf', baslik: 'Tasarruf', tur: 'money', grup: 'Teklif kıyası' },
  { anahtar: 'teklifli', baslik: 'Teklifli', tur: 'int', grup: 'Teklif kıyası' },
]
const satirlar = Array.from({ length: 50 }, (_, i) => ({ urun: `Ürün ${i + 1}`, harcama: 1000 - i, tasarruf: i % 7 === 0 ? -5 : 3, teklifli: 1 }))
const hazirGorunum = {
  id: 'donem-ozeti', konu: 'teklif', soru: 'Dönem özeti', aciklama: 'Yöntem metni', cevap: 'Dönemde 120 ürün alındı.',
  sayilar, grafik: null, kilit: null, aralik: true, parametreler: [],
  dayanak: { kayit: 900, kur_yok: 2, veri_yok: [], kapsam_notu: 'Firma: tümü', notlar: ['Not bir'], uygulanmayan_suzgecler: [] },
  tablo: { sutunlar, satirlar, toplam: { harcama: 99999, harcama_bos: 0 }, kayit_sutun: null, sirali_sutun: 'harcama', satir_sayisi: 120, kesildi: true },
  yonetici: { satirlar: [{ urun: 'Uzak yıldız', harcama: 5, tasarruf: 777, teklifli: 1 }], listelenen: 120 },
}
const eskiOzet = { tur: 'hazir', soru: 'Dönem özeti', cevap: 'Eski cevap', sayilar: sayilar.slice(0, 4), sutunlar: [{ anahtar: 'urun', baslik: 'Ürün', tur: 'text' }], satirlar: [{ urun: 'A' }], satir_sayisi: 1, dayanak: { kayit: 3, notlar: [] }, veri_yok: false }
const kayit = (ozet: object) => ({
  id: 1, baslik: 'Dönem özeti (paylaşım)', olusma: '2026-11-12 10:00', okundu: true, tur: 'hazir', kurulan: null, paylasan: 'kullanıcı', veri_yok: false,
  kapsam: null, dosya: false, hazir_id: null, rapor_id: 4, cevap: 'c', yetki_degisti: false, yetki_mesaji: null, rapor_erisim: 'acik', ozet,
})

function sunucu(k: object): Handler {
  return (url) => {
    if (url.pathname === '/api/auth/me') return ok(ADMIN)
    if (url.pathname === '/api/analytics/companies') return ok(COMPANIES)
    if (url.pathname === '/api/raporlar/gelen') return ok({ okunmamis: 0, kayitlar: [], gonderdikleriniz: [] })
    if (url.pathname === '/api/raporlar/gelen/sayi') return ok({ okunmamis: 0 })
    if (url.pathname === '/api/raporlar/gonderilenler') return ok({ kullanici_id: 1, kullanicilar: [], kayitlar: [] })
    if (url.pathname === '/api/raporlar/gelen/1') return ok(k)
    return undefined
  }
}

afterEach(() => vi.unstubAllGlobals())

describe('gelen rapor = hazır rapor baskısı', () => {
  it('dönem özeti: 6 KPI aynı sırada, sütun grubu bantları, yönetici özeti sayfası, "İlk 50 / 120 satır"', async () => {
    mockServer(sunucu(kayit({ ...eskiOzet, hazir_gorunum: hazirGorunum })))
    const { container } = renderApp('/raporlar/gelen?g=1')
    expect(await screen.findByTestId('rapor-cevap')).toHaveTextContent('Dönemde 120 ürün alındı.')
    const etiketler = [...container.querySelectorAll('.dui-mstrip__cell')].map((c) => c.textContent ?? '')
    expect(etiketler).toHaveLength(6)
    etiketler.forEach((m, i) => expect(m).toContain(`Sayı ${i + 1}`))
    await waitFor(() => expect(container.querySelectorAll('.dui-gtable__grouphead').length).toBeGreaterThan(0))
    expect([...container.querySelectorAll('.dui-gtable__grouphead')].map((e) => e.textContent)).toEqual(expect.arrayContaining(['Harcama', 'Teklif kıyası']))
    expect(screen.getByTestId('rapor-ilk-n')).toHaveTextContent('İlk 50 / 120 satır')
    const ozet = screen.getByTestId('yonetici-ozeti')
    // Öne çıkanlar tüm listeden seçilen adaydan (50 satırda olmayan ürün), listelenen ürün tüm listeden
    expect(ozet).toHaveTextContent('Uzak yıldız')
    expect(ozet.querySelector('.dui-ozet-sayfa__serit')?.textContent).toContain('Listelenen ürün120')
    // yönetici özeti baskının ilk sayfası: okuma çerçevesinden ÖNCE
    const cerceve = screen.getByTestId('okuma-cercevesi')
    expect(ozet.compareDocumentPosition(cerceve) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.getAllByTestId('rapor-baski-dayanak')[0]).toHaveTextContent('900')
    expect(screen.queryByTestId('gelen-cevap')).toBeNull()
  })

  it('PDF düğmesi açık (kilitsiz) ve tek tıkla basar', async () => {
    const print = vi.fn()
    vi.stubGlobal('print', print)
    mockServer(sunucu(kayit({ ...eskiOzet, hazir_gorunum: hazirGorunum })))
    renderApp('/raporlar/gelen?g=1')
    await screen.findByTestId('rapor-cevap')
    const pdf = screen.getAllByRole('button', { name: /PDF/ }).find((b) => !b.hasAttribute('disabled') && b.getAttribute('aria-disabled') !== 'true')
    expect(pdf).toBeDefined()
    pdf?.click()
    expect(print).toHaveBeenCalledTimes(1)
  })

  it('eski anlık görüntü (yeni alanlar yok) eski gövdeyle çizilir; yönetici özeti uydurulmaz', async () => {
    mockServer(sunucu(kayit(eskiOzet)))
    renderApp('/raporlar/gelen?g=1')
    expect(await screen.findByTestId('gelen-cevap')).toHaveTextContent('Eski cevap')
    expect(screen.queryByTestId('rapor-cevap')).toBeNull()
    expect(screen.queryByTestId('yonetici-ozeti')).toBeNull()
    const oz = gelenOzetOku({ ozet: eskiOzet })
    expect(oz?.hazir).toBeNull()
    expect(oz && gelenYoneticiGorunumu(oz)).toBeNull()
  })

  it('kısmi süzgeç düşüşü: uyarı "Uygulanmayan süzgeç" kartında ve baskı dayanağında; "İlk N" ipucu gelen kaydını söyler', async () => {
    const uyari = 'Raporun 1 süzgeci yetkiniz ya da kapsamınız dışında kaldığı için uygulanamadı; sonuç kalan süzgeçlerle, daha geniş kapsamla hesaplandı'
    mockServer(sunucu(kayit({ ...eskiOzet, hazir_gorunum: { ...hazirGorunum, uyarilar: [uyari] } })))
    const { container } = renderApp('/raporlar/gelen?g=1')
    await screen.findByTestId('rapor-cevap')
    const kart = [...container.querySelectorAll('.dui-notice')].find((n) => n.textContent?.includes('Uygulanmayan süzgeç'))
    expect(kart).toBeDefined()
    expect(kart?.textContent).toContain(uyari)
    expect(kart?.closest('.dui-noprint')).toBeNull()                     // baskıda da görünür
    expect(screen.getAllByTestId('rapor-baski-dayanak')[0]).toHaveTextContent('uygulanmayan süzgeç 1')
    const ilk = screen.getByTestId('rapor-ilk-n')
    expect(ilk.getAttribute('title') ?? ilk.closest('[title]')?.getAttribute('title')).toContain('gelen kayıt')
    expect(container.querySelector('[title*="kaynak ekran"]')).toBeNull()
  })

  it('tüm süzgeç uygulanınca (uyarilar boş) uyarı kartı yok', async () => {
    mockServer(sunucu(kayit({ ...eskiOzet, hazir_gorunum: { ...hazirGorunum, uyarilar: [] } })))
    const { container } = renderApp('/raporlar/gelen?g=1')
    await screen.findByTestId('rapor-cevap')
    expect([...container.querySelectorAll('.dui-notice')].some((n) => n.textContent?.includes('Uygulanmayan süzgeç'))).toBe(false)
    expect(gelenOzetOku({ ozet: { ...eskiOzet, hazir_gorunum: hazirGorunum } })?.hazir?.dayanak.uygulanmayan).toEqual([])
  })

  it('yönetici adayı olmayan görüntüde listelenen sayısı yine tüm listeden (veri yok değil, 50 değil)', () => {
    const oz = gelenOzetOku({ ozet: { ...eskiOzet, hazir_gorunum: { ...hazirGorunum, yonetici: { satirlar: [], listelenen: 120 } } } })
    const h = oz && gelenYoneticiGorunumu(oz)
    expect(h?.tablo?.satirlar).toHaveLength(50)
    expect(h?.tablo?.sayfa?.satir).toBe(120)
  })
})

describe('biçim seçeneği dürüst', () => {
  it('Excel ekli / Excel’siz; "ikisi" yeni kayıtta seçenek değil, eski kayıt Excel ekli görünür', () => {
    expect(BICIM_SECENEKLERI).toEqual(['xlsx', 'pdf'])
    expect(BICIM_ADI.xlsx).toBe('Excel ekli')
    expect(BICIM_ADI.pdf).toBe('Excel’siz (alıcı PDF olarak basar)')
    expect(BICIM_ADI.ikisi).toBe('Excel ekli')
    const c = zamanlamaCumlesi({ siklik: 'gunluk', gun: 0, saat: '08:00', donem: 'Dün', kisi: 1, bicim: 'pdf', veriYoksa: 'gonder' })
    expect(c).toContain('Excel eki olmadan')
    expect(c).not.toContain('PDF')
  })
})
