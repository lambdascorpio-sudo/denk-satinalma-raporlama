/**
 * Tur 53 P0a (Mesaj 38) — Ayarlar kabuğu: akordeon menü (tek grup açık), Ayarlarda arama (`/`, ↵, ?vurgu=),
 * ana sayfa bekleyen kartları (uç yok / null / hesaplanamadı → "veri yok" / "hesaplanamadı", ASLA 0), son değişiklikler,
 * telefon (grup listesi, açılır menü). Sahte sunucu, uydurma veri.
 */
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { BEKLEYEN_YOK, bekleyenCoz, goreliGun } from '../pages/ayarlar/AyarlarAna'
import { ayarAra } from '../pages/ayarlar/kayit'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'

const konum = () => screen.getByTestId('location').textContent
const KARTLAR = ['veri-duzeltme', 'kategorisiz', 'ilk-giris', 'son-yedek', 'son-yukleme']

function sunucu(ek?: Handler) {
  return mockServer((url, init) => ek?.(url, init) ?? happyHandler(url, init))
}

function telefon() {
  const eslesen = ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)']
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: eslesen.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
}

describe('M38 kabuk — akordeon menü', () => {
  it('tek grup açık: etkin bölümün grubu açık, kapalı grupta yalnız bölüm sayısı; başka grup açılınca öncekisi kapanır', async () => {
    sunucu()
    renderApp('/ayarlar/erisim/kullanicilar')
    const nav = await screen.findByRole('navigation', { name: 'Ayarlar bölümleri' })
    const grup = (ad: string) => within(nav).getByRole('button', { name: new RegExp(`^${ad}`) })
    expect(grup('Erişim')).toHaveAttribute('aria-expanded', 'true')
    for (const g of ['Veri bakımı', 'Tanımlar', 'Hesap kuralları', 'Sistem']) expect(grup(g)).toHaveAttribute('aria-expanded', 'false')
    expect(grup('Veri bakımı')).toHaveTextContent(/Veri bakımı\s*4/)
    expect(grup('Erişim').textContent).not.toMatch(/\d/)
    expect(within(nav).getByRole('link', { name: 'Kullanıcılar' })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).queryByRole('link', { name: 'Kod sözlüğü' })).toBeNull()

    fireEvent.click(grup('Tanımlar'))
    expect(grup('Tanımlar')).toHaveAttribute('aria-expanded', 'true')
    expect(grup('Erişim')).toHaveAttribute('aria-expanded', 'false')
    expect(within(nav).queryByRole('link', { name: 'Kullanıcılar' })).toBeNull()
    expect(konum()).toBe('/ayarlar/erisim/kullanicilar') // grup açmak gezinmez

    fireEvent.click(within(nav).getByRole('link', { name: 'Kod sözlüğü' }))
    await waitFor(() => expect(konum()).toBe('/ayarlar/tanim/sozluk'))
    expect(await screen.findByRole('heading', { name: 'Kod sözlüğü', level: 1 })).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Kod sözlüğü' })).toHaveAttribute('aria-current', 'page')
  })

  it('çerçeve: yol (Ayarlar › Grup) + ad + amaç; bölüm bileşeni çerçevenin içinde', async () => {
    sunucu()
    renderApp('/ayarlar/veri/yedekler')
    const cerceve = await screen.findByTestId('ayar-bolum-veri-yedekler')
    expect(within(cerceve).getByRole('heading', { name: 'Yedekler', level: 1 })).toBeInTheDocument()
    expect(within(cerceve).getByRole('link', { name: 'Ayarlar' })).toHaveAttribute('href', '/ayarlar')
    expect(within(cerceve).getByRole('link', { name: 'Veri bakımı' })).toHaveAttribute('href', '/ayarlar/veri')
    expect(cerceve).toHaveTextContent('Veritabanı yedekleri')
  })
})

describe('M38 kabuk — Ayarlarda arama', () => {
  it('ad, eşanlamlı, eski anahtar ve açıklama üzerinde; Türkçe büyük/küçük harf duyarsız', () => {
    expect(ayarAra('şifre')[0]?.bolum.anahtar).toBe('kullanicilar')
    expect(ayarAra('ŞİFRE')[0]?.bolum.anahtar).toBe('kullanicilar')
    expect(ayarAra('tolerans')[0]?.bolum.anahtar).toBe('teslim') // Tur 53 P1: konu sayfası (Teslim) eşanlamlısı
    expect(ayarAra('veri yönetimi')[0]?.bolum.anahtar).toBe('yuklemeler')
    expect(ayarAra('yetki-profilleri')[0]?.bolum.anahtar).toBe('roller')
    expect(ayarAra('nakliye')[0]).toMatchObject({ neden: 'ad', bolum: { grup: 'kurallar', anahtar: 'nakliye' } })
    expect(ayarAra('')).toEqual([])
    expect(ayarAra('qqqzzz')).toEqual([])
  })

  it('`/` kutuya odaklanır; ↵ bölüme ?vurgu= ile gider; başlık vurgulanır ve 2 sn sonra parametre düşer', async () => {
    const user = userEvent.setup()
    sunucu()
    renderApp('/ayarlar')
    const kutu = await screen.findByRole('combobox', { name: 'Ayarlarda ara' })
    fireEvent.keyDown(document.body, { key: '/' })
    expect(kutu).toHaveFocus()
    await user.type(kutu, 'nakliye')
    const liste = screen.getByRole('listbox', { name: 'Ayar arama sonuçları' })
    expect(within(liste).getAllByRole('option')[0]).toHaveTextContent('Hesap kuralları › Nakliye')
    await user.keyboard('{Enter}')
    await waitFor(() => expect(konum()).toBe('/ayarlar/kurallar/nakliye?vurgu=nakliye'))
    expect(screen.getByTestId('ayar-bolum-kurallar-nakliye')).toHaveClass('dui-ayar-sayfa--vurgu')
    await waitFor(() => expect(konum()).toBe('/ayarlar/kurallar/nakliye'), { timeout: 4000 })
    expect(screen.getByTestId('ayar-bolum-kurallar-nakliye')).not.toHaveClass('dui-ayar-sayfa--vurgu')
  })

  it('eşleşme yoksa "Eşleşen ayar yok" — boş liste sessiz kalmaz', async () => {
    const user = userEvent.setup()
    sunucu()
    renderApp('/ayarlar/erisim/kullanicilar')
    const nav = await screen.findByRole('navigation', { name: 'Ayarlar bölümleri' })
    await user.type(within(nav).getByRole('combobox', { name: 'Ayarlarda ara' }), 'qqqzzz')
    expect(screen.getByRole('listbox', { name: 'Ayar arama sonuçları' })).toHaveTextContent('Eşleşen ayar yok')
  })
})

describe('M38 kabuk — ana sayfa bekleyen kartları', () => {
  it('uç yok (404): her kart "veri yok", hiçbir kartta 0 yok', async () => {
    sunucu()
    renderApp('/ayarlar')
    await screen.findByTestId('ayarlar-ana')
    await waitFor(() => expect(screen.getByTestId('bekleyen-veri-duzeltme')).toHaveAttribute('data-durum', 'yok'))
    for (const k of KARTLAR) {
      expect(screen.getByTestId(`bekleyen-${k}-deger`)).toHaveTextContent(/^veri yok$/)
      expect(screen.getByTestId(`bekleyen-${k}`).textContent).not.toMatch(/(^|\D)0(\D|$)/)
    }
  })

  it('uç 500: "veri yok" (0 değil); alanlar null: "veri yok"', async () => {
    sunucu((url) => (url.pathname === '/api/ayarlar/bekleyen' ? { status: 500, body: { detail: 'x' } } : undefined))
    const a = renderApp('/ayarlar')
    await screen.findByTestId('ayarlar-ana')
    await waitFor(() => expect(screen.getByTestId('bekleyen-kategorisiz-deger')).toHaveTextContent('veri yok'))
    a.unmount()
    sunucu((url) =>
      url.pathname === '/api/ayarlar/bekleyen'
        ? { status: 200, body: { veri_duzeltme: null, kategorisiz_urun: null, ilk_giris_yok: null, son_yedek: null, son_yukleme: null } }
        : undefined,
    )
    renderApp('/ayarlar')
    await waitFor(() => expect(screen.getByTestId('bekleyen-veri-duzeltme')).toHaveAttribute('data-durum', 'yok'))
    for (const k of KARTLAR) expect(screen.getByTestId(`bekleyen-${k}-deger`)).toHaveTextContent(/^veri yok$/)
  })

  it('dolu yanıt: sayı + sekme kırılımı; "hesaplanamadi" → hesaplanamadı; giriş kaydı yoksa "kayıt yok"', async () => {
    sunucu((url) =>
      url.pathname === '/api/ayarlar/bekleyen'
        ? {
            status: 200,
            body: {
              veri_duzeltme: { toplam: 37, sekmeler: { elle: 12, benzer: 20, kayit: 5 }, hesap_ts: '2026-10-15T10:00:00' },
              kategorisiz_urun: 'hesaplanamadi',
              ilk_giris_yok: { n: null, kullanicilar: [], kayit_baslangic: '2026-10-01' },
              son_yedek: { ts: '2026-10-10T02:00:00', basarili: true, son_basarisiz: null },
              son_yukleme: { ts: '2026-10-10T09:00:00', satir: 4425 },
            },
          }
        : undefined,
    )
    renderApp('/ayarlar')
    await waitFor(() => expect(screen.getByTestId('bekleyen-veri-duzeltme-deger')).toHaveTextContent('37'))
    expect(screen.getByTestId('bekleyen-veri-duzeltme')).toHaveTextContent('Elle 12 · Benzer adlar 20 · Kayıt 5')
    expect(screen.getByTestId('bekleyen-kategorisiz-deger')).toHaveTextContent('hesaplanamadı')
    expect(screen.getByTestId('bekleyen-ilk-giris-deger')).toHaveTextContent('kayıt yok')
    expect(screen.getByTestId('bekleyen-son-yedek')).toHaveAttribute('data-durum', 'zaman')
    expect(screen.getByTestId('bekleyen-son-yukleme')).toHaveTextContent('4.425 satır')
    expect(within(screen.getByTestId('bekleyen-veri-duzeltme')).getByRole('link', { name: 'Düzelt' })).toHaveAttribute('href', '/ayarlar/veri/duzeltme')
  })

  it('bekleyenCoz: tanınmayan biçim "yok" olur; sunucunun gerçek 0’ı 0 kalır', () => {
    expect(bekleyenCoz(null)).toEqual(BEKLEYEN_YOK)
    expect(bekleyenCoz([1, 2])).toEqual(BEKLEYEN_YOK)
    expect(bekleyenCoz({ kategorisiz_urun: '12' }).kategorisiz).toEqual({ tur: 'yok' })
    expect(bekleyenCoz({ kategorisiz_urun: 0 }).kategorisiz).toEqual({ tur: 'sayi', n: 0 })
    expect(bekleyenCoz({ veri_duzeltme: { toplam: 'hesaplanamadi', hesap_ts: '2026-10-15T10:00:00' } }).veriDuzeltme).toEqual({ tur: 'hata', ts: '2026-10-15T10:00:00' })
    expect(bekleyenCoz({ son_yedek: { ts: null, son_basarisiz: '2026-10-14T02:00:00' } }).sonYedek).toMatchObject({ tur: 'yok', metin: 'başarılı yedek yok' })
  })

  it('goreliGun: bugün · dün · N gün önce', () => {
    const simdi = new Date(2026, 9, 16, 12, 0)
    expect(goreliGun('2026-10-16T01:00:00', simdi)).toBe('bugün')
    expect(goreliGun('2026-10-15T23:00:00', simdi)).toBe('dün')
    expect(goreliGun('2026-10-13T08:00:00', simdi)).toBe('3 gün önce')
  })

  it('son değişiklikler: denetim ucuna virgüllü eylem listesi gider; hata → "veri yok"; kayıtlar sıralanır', async () => {
    const { calls } = sunucu((url) =>
      url.pathname === '/api/settings/denetim'
        ? { status: 200, body: { toplam: 1, sayfa: 1, boyut: 7, kayitlar: [{ id: 1, ts: '2026-10-15 10:00:00', zaman: '2026-10-15 13:00:00', username: 'murat', action: 'ayar_degistir', target: 'gecikme_esik_gun', ok: true }] } }
        : undefined,
    )
    const a = renderApp('/ayarlar')
    const sutun = await screen.findByTestId('ayar-son-degisiklikler')
    await waitFor(() => expect(sutun).toHaveTextContent('Kural değişti · gecikme_esik_gun'))
    expect(sutun).toHaveTextContent('murat')
    const istek = calls.find((c) => c.path === '/api/settings/denetim')
    expect(new URLSearchParams(istek?.search).get('eylem')?.split(',')).toEqual(expect.arrayContaining(['ayar_degistir', 'ekip_ayar', 'profil_duzenle']))
    a.unmount()
    sunucu((url) => (url.pathname === '/api/settings/denetim' ? { status: 500, body: { detail: 'x' } } : undefined))
    renderApp('/ayarlar')
    await waitFor(() => expect(screen.getByTestId('son-degisiklik-durum')).toHaveTextContent(/^veri yok$/))
  })

  // Tur 63-D (kullanıcı ekran kuralı, yerleşim taraması): dördüncü sütundaki son değişiklikler kayıt sayısı kadar kısa kalıp
  // sütun altında boşluk bırakıyordu → üç dengeli grup sütunu + son değişiklikler tam genişlik şerit
  it('3 dengeli sütun: Veri bakımı + Erişim · Tanımlar + Sistem · Hesap kuralları; Son değişiklikler altta şerit', async () => {
    sunucu()
    renderApp('/ayarlar')
    await screen.findByTestId('ayarlar-ana')
    const sutunlar = [...document.querySelectorAll('.dui-ayar-ana__sutun')].map((s) => [...s.querySelectorAll('h2')].map((h) => h.textContent?.trim()))
    expect(sutunlar).toEqual([
      ['Veri bakımıher hafta', 'Erişimayda bir'],
      ['Tanımlarayda bir', 'Sistemkurulumda'],
      ['Hesap kurallarıkurulumda'],
    ])
    expect(document.querySelector('.dui-ayar-ana__serit h2')?.textContent?.trim()).toBe('Son değişikliklerDenetim kaydı')
  })
})

describe('M38 kabuk — telefon / dar ekran', () => {
  it('telefon: /ayarlar grup listesi → /ayarlar/:grup bölüm listesi (yönlendirme yok)', async () => {
    telefon()
    sunucu()
    renderApp('/ayarlar')
    const gruplar = await screen.findByRole('list', { name: 'Ayar grupları' })
    fireEvent.click(within(gruplar).getByRole('link', { name: /Veri bakımı/ }))
    await waitFor(() => expect(konum()).toBe('/ayarlar/veri'))
    const liste = await screen.findByTestId('ayar-grup-liste-veri')
    expect(within(liste).getAllByRole('link').map((l) => l.getAttribute('href'))).toEqual([
      '/ayarlar/veri/duzeltme',
      '/ayarlar/veri/basliklar',
      '/ayarlar/veri/yuklemeler',
      '/ayarlar/veri/yedekler',
    ])
  })

  it('telefon: menü tek satır seçici; seçim bölüme gider', async () => {
    telefon()
    sunucu()
    renderApp('/ayarlar/veri/yedekler')
    const nav = await screen.findByRole('navigation', { name: 'Ayarlar bölümleri' })
    const secici = within(nav).getByTestId('ayar-secici')
    expect(secici.textContent).toMatch(/^Ayar: /)
    expect(within(nav).queryByRole('button', { name: /Veri bakımı/ })).toBeNull()
    fireEvent.click(secici)
    const ogeler = within(screen.getByTestId('ayar-secici-sayfa')).getAllByRole('button')
    fireEvent.click(ogeler.find((b) => /denetim/i.test(b.textContent ?? ''))!)
    await waitFor(() => expect(konum()).toBe('/ayarlar/sistem/denetim'))
  })
})
