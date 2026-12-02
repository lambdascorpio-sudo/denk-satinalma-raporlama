import { afterEach, describe, expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, mockServer, renderApp } from './harness'
import { profilKapsamOzeti } from '../pages/ayarlar/YetkiProfilleri'
import { AD_SAYFA_BOYU } from '../pages/ayarlar/SatinalmaciAdlari'
import { SelectionBar } from '../ui'

/**
 * Tur 76 (karar: Ayarlar › Erişim) — (1) Kapsam hücresi tek satır (çip grubu 36 px satırdan taşıyordu), (2) sağ panel
 * ekrana oturur + satınalmacı adları sayfalanır (50 onay kutusu paneli ekranın üç katına uzatıyordu), (3) dolu seçim
 * çubuğu liste sayfasında ekranın altına yapışık (dolu tablonun altında ekran dışında kalıyordu; e2e ölçümü
 * `.kanit/erisim-2026-11-03`). Fixture UYDURMA.
 */
afterEach(() => vi.unstubAllGlobals())

const oku = (f: string) => readFileSync(resolve(__dirname, f), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '')
const TUM_EKRAN = ['ozet', 'siparisler', 'tedarikciler', 'urunler', 'ayarlar']
const ME = {
  ...ADMIN,
  firmalar: COMPANIES,
  tum_firmalar: true,
  profil: { id: 1, ad: 'Yönetici', tur: 'yerlesik', yonetici: true },
  ekranlar: TUM_EKRAN,
  ozel_anahtarlar: ['ekip.kisi'],
  kapsam: { tum_firmalar: true, firmalar: [], tum_siparis_tipleri: true, siparis_tipleri: [], ek_kurallar: [] },
  kapsam_kisitli: false,
  kapsam_surumu: 'y1',
  yonetici_adlari: ['admin'],
  onizleme: null,
  kisi_izni: true,
  satinalmaci_adlari: [],
}
const USERS = [
  { id: 1, username: 'admin', role: 'admin', is_active: 1, created_at: '2026-01-01 00:00:00', all_companies: true, firmalar: [], satinalmaci_adlari: [], kisi_izni: true },
  { id: 2, username: 'elif', role: 'viewer', is_active: 1, created_at: '2026-01-02 00:00:00', all_companies: false, firmalar: [3, 5], satinalmaci_adlari: [], kisi_izni: true },
  // ilk giriş yok: Durum hücresi rozet + "Geçici şifre ver" (tek satır `dui-ekip-eylem--tek`)
  { id: 3, username: 'deniz', role: 'viewer', is_active: 1, created_at: '2026-01-03 00:00:00', all_companies: true, firmalar: [], satinalmaci_adlari: [], kisi_izni: true },
]
const BEKLEYEN = { ilk_giris_yok: { kullanicilar: [{ id: 3 }] } }
const ADLAR = { adlar: Array.from({ length: 20 }, (_, i) => ({ ad: `UYD${String(i + 1).padStart(2, '0')}`, siparis: 100 - i, bagli: null })) }

function sunucu() {
  return mockServer((url, init) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: ME }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === '/api/auth/users' && init.method === 'GET') return { status: 200, body: USERS }
    if (p === '/api/users/satinalmaci-adlari') return { status: 200, body: ADLAR }
    if (p === '/api/ayarlar/bekleyen') return { status: 200, body: BEKLEYEN }
    return undefined
  })
}

describe('Tur 76 · Erişim › Kullanıcılar', () => {
  it('Kapsam özeti tek satır düz metin: "Tüm firmalar · Tüm tipler · 15 ekran"; kısıtlı kapsam parçaları aynı sırada', () => {
    const acik = { tumFirmalar: true, firmalar: [], tumSiparisTipleri: true, siparisTipleri: [], kurallar: [] }
    expect(profilKapsamOzeti(acik, [], 'evrak_tipi', 15)).toBe('Tüm firmalar · Tüm tipler · 15 ekran')
    const dar = {
      tumFirmalar: false,
      firmalar: [{ id: 7, ad: 'Uydurma' }],
      tumSiparisTipleri: false,
      siparisTipleri: ['PO1', 'PO2'],
      kurallar: [{ field: 'evrak_tipi' }, { field: 'depo' }],
      siparisKapsami: 'kendi',
    } as unknown as Parameters<typeof profilKapsamOzeti>[0]
    expect(profilKapsamOzeti(dar, [{ id: 7, code: 'Z07', name: 'Uydurma AŞ' }], 'evrak_tipi')).toBe('Firma Z07 · PO1, PO2 · +1 kural · Yalnız kendi siparişleri')
    // boş parça (tip listesi boş) çift ayraç üretmez
    expect(profilKapsamOzeti({ ...acik, tumSiparisTipleri: false }, [], 'evrak_tipi', 15)).toBe('Tüm firmalar · 15 ekran')
  })

  it('tabloda Kapsam hücresi kısalan tek satırdır (title = tam metin); sarılan çip/eylem grubu yok; sütun ölçüme girer', async () => {
    sunucu()
    renderApp('/ayarlar/erisim/kullanicilar')
    const t = await screen.findByRole('grid', { name: 'Kullanıcılar' })
    await waitFor(() => expect(within(t).getAllByTestId('kapsam-hucre')).toHaveLength(3))
    // ilk giriş yok hücresi gerçekten çizildi ve sarmasız
    const ilk = await within(t).findByTestId('ilk-giris-yok')
    expect(ilk).toHaveClass('dui-ekip-eylem', 'dui-ekip-eylem--tek')
    expect(within(ilk).getByRole('button', { name: 'Geçici şifre ver' })).toBeInTheDocument()
    const appCss = oku('../styles/app.css').replace(/\s+/g, ' ')
    expect(appCss).toMatch(/\.dui-ekip-eylem--tek \{ flex-wrap: nowrap;/)
    for (const h of within(t).getAllByTestId('kapsam-hucre')) {
      expect(h).toHaveClass('dui-truncate')
      expect(h.getAttribute('title')).toBe(h.textContent)
    }
    expect(within(t).getAllByTestId('kapsam-hucre')[1]).toHaveTextContent(/^2 firma · /)
    expect(t.querySelector('.dui-yetki-cipler')).toBeNull()
    expect(t.querySelector('.dui-ekip-eylem:not(.dui-ekip-eylem--tek)')).toBeNull()
    const kaynak = oku('../pages/ayarlar/Kullanicilar.tsx')
    expect(kaynak).toMatch(/key: 'kapsam',[\s\S]{0,400}?tur: 'metin',\s*width: 'minmax\(200px, 1\.4fr\)',\s*text: kapsamOzeti/)
    // Profil ve Durum da ölçüme girer
    expect(kaynak).toMatch(/key: 'profil',[\s\S]{0,500}?tur: 'metin',\s*width: 'minmax\(140px, 1fr\)',\s*text: profilAdi/)
    expect(kaynak).toMatch(/key: 'durum',\s*header: 'Durum',\s*tur: 'metin',\s*width: 'minmax\(120px, 1fr\)',/)
    expect(oku('../pages/ayarlar/YetkiProfilleri.tsx')).toMatch(/key: 'kapsam',\s*header: 'Kapsam',\s*tur: 'metin',/)
  })

  it('panel açılınca ızgara ekranın kalan boyunu alır (--dui-yan-h + sığdır kalıbı); adlar 8\'lik sayfalanır, arama ilk sayfaya döner', async () => {
    const user = userEvent.setup()
    sunucu()
    renderApp('/ayarlar/erisim/kullanicilar')
    const t = await screen.findByRole('grid', { name: 'Kullanıcılar' })
    const izgara = screen.getByTestId('kullanici-izgara')
    expect(izgara).not.toHaveClass('dui-gridrail--sigdir')
    await user.click(await within(t).findByRole('button', { name: 'elif' }))
    const alan = await screen.findByTestId('satinalmaci-adlari')
    await waitFor(() => expect(within(alan).getAllByRole('checkbox')).toHaveLength(AD_SAYFA_BOYU))
    expect(AD_SAYFA_BOYU).toBe(8)
    expect(izgara).toHaveClass('dui-main-side', 'dui-gridrail--sigdir')
    expect(izgara.style.getPropertyValue('--dui-yan-h')).toMatch(/^\d+px$/)
    // panel ızgaranın SON çocuğu (sığdır kuralı `> :last-child`); pencere ızgaranın dışında
    expect(izgara.lastElementChild).toContainElement(alan)
    const nav = within(alan).getByTestId('tablo-sayfa')
    expect(nav).toHaveTextContent('1–8 / 20')
    await user.click(within(nav).getByRole('button', { name: 'Sonraki' }))
    expect(within(alan).getByTestId('satinalmaci-secenek-UYD09')).toBeInTheDocument()
    expect(within(alan).queryByTestId('satinalmaci-secenek-UYD01')).toBeNull()
    await user.type(within(alan).getByRole('textbox', { name: 'Satınalmacı adı ara' }), 'UYD1')
    expect(within(alan).getAllByRole('checkbox')).toHaveLength(8)
    expect(within(alan).getByTestId('tablo-sayfa')).toHaveTextContent('1–8 / 10')
  })

  it('CSS: geniş ekranda ızgara --dui-yan-h boyunda, panel içinde kayar; tek sütunda boy sınırı kalkar', () => {
    const css = oku('../ui/forms.css').replace(/\s+/g, ' ')
    expect(css).toMatch(/@media \(min-width: 1280px\) \{ \.dui-main-side\.dui-gridrail--sigdir \{ min-height: var\(--dui-yan-h, auto\); \} \}/)
    expect(css).toMatch(/\.dui-gridrail--sigdir > :last-child \{ align-self: stretch; contain: size; overflow-y: auto;/)
    expect(css).toMatch(/@media \(max-width: 1279px\) \{ \.dui-main-side\.dui-gridrail--sigdir > :last-child \{ align-self: auto; contain: none; overflow-y: visible; \} \}/)
  })
})

describe('Tur 76 · seçim çubuğu ekranda kalır', () => {
  it('CSS: liste sayfasında dolu (boş ipucu / telefon kipi değil) çubuk alt çubuğun üstüne yapışık; tablo alt payı çubuk kadar', () => {
    const css = oku('../ui/ui.css').replace(/\s+/g, ' ')
    expect(css).toMatch(/\.dui-listpage \.dui-selbar:not\(\.dui-selbar--empty\):not\(\.dui-selbar--compact\) \{ position: sticky; bottom: calc\(var\(--dui-tablo-alt, 0px\) \+ 8px\);/)
    expect(css).toMatch(/\.dui-listpage:has\(\.dui-selbar:not\(\.dui-selbar--empty\):not\(\.dui-selbar--compact\)\) \{ --dui-secim-pay: \d+px; \}/)
    expect(css).toMatch(/\.dui-table\.dui-table--sayfa \{ overflow: clip; scroll-margin-top: [^;]+; scroll-margin-bottom: calc\(var\(--dui-tablo-alt, 0px\) \+ var\(--dui-secim-pay, 0px\)\);/)
  })

  it('DOM: dolu çubuk kendi boyunu ölçüp en yakın liste sayfasına pay yazar (boy + 16 px); seçim kalkınca pay silinir', () => {
    const sayfa = document.createElement('div')
    sayfa.className = 'dui-listpage'
    document.body.appendChild(sayfa)
    const temizle = vi.fn()
    const { rerender, unmount } = render(<SelectionBar compact={false} count={2} unit="kayıt" onClear={temizle} emptyHint="ipucu" />, { container: sayfa })
    const cubuk = screen.getByTestId('secim-cubugu')
    expect(cubuk.className).toBe('dui-selbar')
    expect(sayfa.contains(cubuk)).toBe(true)
    // jsdom'da boy 0 → yalnız 16 px pay: değer ÖLÇÜMDEN geliyor (CSS yedeği 84 değil)
    expect(sayfa.style.getPropertyValue('--dui-secim-pay')).toBe('16px')
    rerender(<SelectionBar compact={false} count={0} unit="kayıt" onClear={temizle} emptyHint="ipucu" />)
    expect(screen.getByTestId('secim-ipucu')).toBeInTheDocument()
    expect(sayfa.style.getPropertyValue('--dui-secim-pay')).toBe('')
    unmount()
    sayfa.remove()
  })

  it('DOM: çekmece/pencere/alt sayfa gövdesi sayfanın seçim payını devralmaz (ui.css kuralı uygulanınca 0px)', () => {
    const css = oku('../ui/ui.css')
    const kural = css.match(/\.dui-drawer__body,\s*\.dui-modal__scroll,\s*\.dui-sheet__body \{[^}]*\}/)?.[0]
    expect(kural).toMatch(/--dui-secim-pay: 0px/)
    const stil = document.createElement('style')
    stil.textContent = kural ?? ''
    document.head.appendChild(stil)
    const sayfa = document.createElement('div')
    sayfa.className = 'dui-listpage'
    sayfa.style.setProperty('--dui-secim-pay', '96px')
    const govde = document.createElement('div')
    govde.className = 'dui-sheet__body'
    sayfa.appendChild(govde)
    document.body.appendChild(sayfa)
    expect(getComputedStyle(govde).getPropertyValue('--dui-secim-pay').trim()).toBe('0px')
    sayfa.remove()
    stil.remove()
  })

  it('Tedarikçiler ve Ürünler: seçim çubuğu alt çubuktan ÖNCE (Siparişler sırası; dipte yapışıkken ters dönmez)', () => {
    for (const f of ['SiparislerPage.tsx', 'TedarikcilerPage.tsx', 'UrunlerPage.tsx']) {
      const s = oku(`../pages/${f}`)
      expect(s.indexOf('<SelectionBar'), f).toBeGreaterThan(0)
      expect(s.indexOf('<SelectionBar'), f).toBeLessThan(s.indexOf('<ListFooter'))
    }
  })
})
