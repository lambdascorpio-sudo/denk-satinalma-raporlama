/** Tur 83-E: Gelen raporlar düzeni (liste solda sabit, okuma sağda, rapor seçilince liste yerinde; başlık 2 satıra sarar)
 * ve Yönetici'nin kullanıcı bazlı "Gönderilenler" görünümü (seçici, gönderim → görüntü). Veriler uydurma. */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { gelenParametreSorgusu } from '../pages/raporlar/paylasim'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'

const ok = (body: unknown) => ({ status: 200, body })
const UZUN = 'Dönem satınalma özeti: en çok aldığımız ürünlerde diğer tekliflere göre neredeyiz?'
const PARAMETRE = { n: 10, sira: 'miktar', birim: 'AD', hizmet: [3] }
const satir = (id: number) => ({
  id, baslik: UZUN, olusma: '2026-11-06 14:29', okundu: true, tur: 'hazir', kurulan: 'kullanıcı', paylasan: null, veri_yok: false,
  kapsam: { siklik: 'her Pzt 08:00', donem: 'Geçen hafta', yil: null, firma: null, f: [], parametre: PARAMETRE },
  dosya: false, hazir_id: 'donem-ozeti', rapor_id: null, cevap: 'Cevap', yetki_degisti: false, yetki_mesaji: null,
})
const ozet = { soru: 'S', cevap: 'Cevap', sayilar: [], sutunlar: [{ anahtar: 'urun', baslik: 'Ürün', tur: 'text' }], satirlar: Array.from({ length: 10 }, (_, i) => ({ urun: `Ürün ${i + 1}` })), satir_sayisi: 34, dayanak: null }
const KUTU = {
  okunmamis: 0,
  kayitlar: [satir(1), satir(2)],
  gonderdikleriniz: [{ tur: 'zamanlama', baslik: 'Benim karnem', zaman: '2026-11-05 08:00', gitti: 1, acilan: 0, alicilar: ['Ayşe'], hata: 0, hatali: [] }],
}
const GONDERILENLER = (kid: number) => ({
  kullanici_id: kid,
  kullanicilar: [{ id: 1, ad: 'admin' }, { id: 7, ad: 'Ayşe' }],
  kayitlar:
    kid === 7
      ? [{ tur: 'zamanlama', baslik: 'Ayşe raporu', zaman: '2026-11-04 08:00', gitti: 2, acilan: 1, alicilar: ['Mert', 'Selin'], hata: 0, hatali: [], zamanlama: 'her Pzt 08:00', gelen_id: 55, goruntu_alici: 'Mert' }]
      : [{ tur: 'paylasim', baslik: 'Benim karnem', zaman: '2026-11-05 08:00', gitti: 1, acilan: 0, alicilar: ['Ayşe'], hata: 0, hatali: [], zamanlama: null, gelen_id: 44, goruntu_alici: 'Ayşe' }],
})

function sunucu(me: object): Handler {
  return (url) => {
    if (url.pathname === '/api/auth/me') return ok(me)
    if (url.pathname === '/api/analytics/companies') return ok(COMPANIES)
    if (url.pathname === '/api/raporlar/gelen') return ok(KUTU)
    if (url.pathname === '/api/raporlar/gelen/sayi') return ok({ okunmamis: 0 })
    if (url.pathname === '/api/raporlar/gelen/1') return ok({ ...satir(1), ozet })
    if (url.pathname === '/api/raporlar/gonderilenler') {
      if ((me as { role: string }).role !== 'admin') return { status: 403, body: { detail: 'Yok' } }
      return ok(GONDERILENLER(Number(url.searchParams.get('kullanici_id') ?? 1)))
    }
    if (url.pathname === '/api/raporlar/gonderilenler/kayit/55') return ok({ ...satir(55), baslik: 'Ayşe raporu', ozet, gonderen: 'Ayşe', goruntu_alici: 'Mert' })
    return undefined
  }
}

afterEach(() => vi.unstubAllGlobals())

describe('Gelen raporlar düzeni (Tur 83-E)', () => {
  it('liste kipi: Gelen ve Gönderdikleriniz aynı bölmede iki sütun; başlık title taşır', async () => {
    mockServer(sunucu(ADMIN))
    renderApp('/raporlar/gelen')
    const bolme = await screen.findByTestId('gelen-bolmeler')
    expect(bolme).toHaveClass('dui-gr-bolme')
    // Bölme liste yüklenirken de çizilir; ikinci sütun gelen liste gelince eklenir, sütunları o zaman say
    await within(bolme).findByRole('region', { name: 'Gönderdikleriniz' })
    const [sol, sag] = [...bolme.children]
    expect(sol).toHaveClass('dui-gr-sol')
    expect(sag).toHaveClass('dui-gr-sol')
    expect(within(sag as HTMLElement).getByRole('region', { name: 'Gönderdikleriniz' })).toBeInTheDocument()
    const liste = within(sol as HTMLElement).getByRole('list', { name: 'Gelen raporlar' })
    expect(within(liste).getAllByTestId('gelen-satir')).toHaveLength(2)
    expect(within(liste).getAllByTitle(UZUN)).toHaveLength(2)
    // eski 1fr/2fr bölme + dengesizlikte yığın (listeyi alta iten) kullanılmaz
    expect(document.querySelector('.dui-pageframe__iki')).toBeNull()
  })

  it('CSS: iki eşit sütun, başlık 2 satıra sarar (tek satır "…" yok)', () => {
    const css = readFileSync(resolve(__dirname, '../styles/app.css'), 'utf8')
    expect(css).toMatch(/\.dui-gr-bolme \{[^}]*grid-template-columns: minmax\(0, 1fr\) minmax\(0, 1fr\)/)
    const baslik = css.match(/\.dui-gr-satir__baslik \{([^}]*)\}/)?.[1] ?? ''
    expect(baslik).toContain('-webkit-line-clamp: 2')
    expect(baslik).not.toContain('nowrap')
  })

  it('görüntü parametreleri kapsamda yazılır ve "Denk’te aç" aynı parametrelerle açar', async () => {
    mockServer(sunucu(ADMIN))
    renderApp('/raporlar/gelen?g=1')
    const cerceve = await screen.findByTestId('okuma-cercevesi')
    expect(within(cerceve).getByTestId('gelen-not')).toHaveTextContent('ilk 10 ürün · sıralama en çok alınan (AD) · 1 hizmet grubu')
    expect(within(cerceve).getByRole('link', { name: 'Denk’te aç' })).toHaveAttribute('href', '/raporlar/hazir/donem-ozeti?n=10&sira=miktar&birim=AD&hizmet=3')
    expect(gelenParametreSorgusu({ kapsamHam: null })).toBe('')
  })
})

describe('Gönderilenler — kullanıcı bazlı (Tur 83-E)', () => {
  it('Yönetici kullanıcı seçer; seçilenin gönderimleri listelenir, gönderim → görüntü okuma alanında', async () => {
    const { calls } = mockServer(sunucu(ADMIN))
    renderApp('/raporlar/gelen')
    const secici = (await screen.findByRole('combobox', { name: 'Gönderen kullanıcı' })) as HTMLSelectElement
    expect(screen.getByRole('region', { name: 'Gönderdikleriniz' })).toBeInTheDocument()
    fireEvent.change(secici, { target: { value: '7' } })
    const bolum = await screen.findByRole('region', { name: 'Ayşe gönderdikleri' })
    await waitFor(() => expect(within(bolum).getByTestId('gonderilen')).toHaveTextContent('zamanlama her Pzt 08:00 · Mert, Selin · 2 kişiye gitti · 1 açtı'))
    expect(calls.some((c) => c.path === '/api/raporlar/gonderilenler' && c.search.includes('kullanici_id=7'))).toBe(true)
    fireEvent.click(within(bolum).getByRole('link', { name: /Ayşe raporu/ }))
    const cerceve = await screen.findByTestId('okuma-cercevesi')
    expect(within(cerceve).getByText('Ayşe gönderdi · Mert kutusundaki görüntü')).toBeInTheDocument()
    // Tur 84: görüntü tam genişlikte; liste "Listeye dön" ile geri gelir
    expect(screen.queryByRole('list', { name: 'Gelen raporlar' })).toBeNull()
    expect(screen.getByRole('link', { name: 'Listeye dön' })).toBeInTheDocument()
    // görüntü alıcının kutusunu okundu yapmaz
    expect(calls.some((c) => c.method === 'POST')).toBe(false)
  })

  it('Yönetici olmayana seçici yok ve başkasının listesi istenmez; kendi gönderdikleri /gelen yanıtından', async () => {
    const { calls } = mockServer(sunucu({ ...ADMIN, role: 'viewer' }))
    renderApp('/raporlar/gelen')
    const bolum = await screen.findByRole('region', { name: 'Gönderdikleriniz' })
    expect(within(bolum).getByTestId('gonderilen')).toHaveTextContent('Ayşe · 1 kişiye gitti')
    expect(screen.queryByRole('combobox', { name: 'Gönderen kullanıcı' })).toBeNull()
    expect(calls.some((c) => c.path === '/api/raporlar/gonderilenler')).toBe(false)
    expect(within(bolum).queryByRole('link')).toBeNull()
  })
})
