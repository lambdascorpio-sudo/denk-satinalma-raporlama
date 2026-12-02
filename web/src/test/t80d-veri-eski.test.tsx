import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, happyHandler, mockServer, renderApp, type Handler } from './harness'

/**
 * Tur 80 (pano yanıtı madde 5): firma seçili değilken genel tarih eski firmayı gizliyordu. En eski firma genel tarihten eşikten fazla
 * gerideyse şerit "En geride firma: <firma> (<n> gün eski)" der. Firma seçiliyken mevcut davranış. Firma adları uydurma.
 */
type Yanit = { gun: number; eski: boolean; esik_gun?: number; en_eski_firma?: object | null; veri_tarihi?: string }

const ile = (y: Yanit): Handler => (url, init) => {
  if (url.pathname === '/api/analytics/veri-tazeligi') {
    return { status: 200, body: { veri_tarihi: '2026-11-03', bugun: '2026-11-05', esik_gun: 7, ...y } }
  }
  if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
  return happyHandler(url, init)
}
const eskiFirma = (gun: number) => ({ company_id: 2, firma: 'Uydurma Firma', son_tarih: '2026-09-26', gun })

async function seritYok(calls: { path: string }[]) {
  await waitFor(() => expect(calls.some((c) => c.path === '/api/analytics/veri-tazeligi')).toBe(true))
  await new Promise((r) => setTimeout(r, 50))
  expect(screen.queryByTestId('veri-eski')).toBeNull()
}

describe('Tur 80 eski firma şeridi', () => {
  it('genel tarih taze, firma geride: başlık firmayı ve günü söyler, yönetici yükleme bağlantısı görür', async () => {
    mockServer(ile({ gun: 2, eski: false, en_eski_firma: eskiFirma(40) }))
    renderApp('/ozet')
    const serit = await screen.findByTestId('veri-eski')
    expect(serit).toHaveTextContent('En geride firma: Uydurma Firma (40 gün eski)')
    expect(serit).not.toHaveTextContent('tarihine kadar')
    expect(within(serit).getByRole('link', { name: 'Yeni rapor yükle' })).toHaveAttribute('href', '/iceri-aktar')
  })

  it('genel tarih de eski: mevcut başlık kalır, firma cümlesi gövdeye eklenir', async () => {
    mockServer(ile({ gun: 19, eski: true, en_eski_firma: eskiFirma(40) }))
    renderApp('/ozet')
    const serit = await screen.findByTestId('veri-eski')
    expect(serit).toHaveTextContent('19 gün eski')
    expect(serit).toHaveTextContent('tarihine kadar')
    expect(serit).toHaveTextContent('En geride firma: Uydurma Firma (40 gün eski).')
  })

  it('firma genel tarihten eşikten az geride: şerit yok', async () => {
    const { calls } = mockServer(ile({ gun: 2, eski: false, en_eski_firma: eskiFirma(8) }))
    renderApp('/ozet')
    await seritYok(calls)
  })

  it('eşik 0 (kapalı): firma ne kadar eski olursa olsun şerit yok', async () => {
    const { calls } = mockServer(ile({ gun: 2, eski: false, esik_gun: 0, en_eski_firma: eskiFirma(400) }))
    renderApp('/ozet')
    await seritYok(calls)
  })

  it('en eski firma yok ya da günü bilinmiyor: şerit yok, sayı uydurulmaz', async () => {
    const { calls } = mockServer(ile({ gun: 2, eski: false, en_eski_firma: { firma: 'Uydurma Firma', gun: null } }))
    renderApp('/ozet')
    await seritYok(calls)
  })

  it('firma seçiliyken eski firma cümlesi yok: seçili firmanın yanıtı mevcut davranışla okunur', async () => {
    const { calls } = mockServer(ile({ gun: 2, eski: false, en_eski_firma: eskiFirma(40) }))
    renderApp('/ozet?firma=3')
    await seritYok(calls)
  })

  it('firma seçili ve veri eski: mevcut başlık, firma cümlesi yok', async () => {
    mockServer(ile({ gun: 19, eski: true, en_eski_firma: eskiFirma(40) }))
    renderApp('/ozet?firma=3')
    const serit = await screen.findByTestId('veri-eski')
    expect(serit).toHaveTextContent('19 gün eski')
    expect(serit).not.toHaveTextContent('Uydurma Firma')
  })
})

describe('Tur 80 denetim: telefon ve uzun ad', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('telefon Özet ekranında da şerit görünür', async () => {
    vi.stubGlobal('matchMedia', (q: string) => ({
      matches: q.includes('max-width') && !q.includes('min-width'),
      media: q,
      addEventListener: () => {},
      removeEventListener: () => {},
    }))
    mockServer(ile({ gun: 2, eski: false, en_eski_firma: eskiFirma(40) }))
    renderApp('/ozet')
    const serit = await screen.findByTestId('veri-eski')
    expect(serit).toHaveTextContent('En geride firma: Uydurma Firma (40 gün eski)')
    expect(document.querySelector('.dui-pocket')).not.toBeNull() // gerçekten telefon özeti
  })

  it('Tur 89: telefon Özet kısa etiketinin yanında × var, uyarıyı kapatır', async () => {
    vi.stubGlobal('matchMedia', (q: string) => ({
      matches: q.includes('max-width') && !q.includes('min-width'),
      media: q,
      addEventListener: () => {},
      removeEventListener: () => {},
    }))
    mockServer(ile({ gun: 19, eski: true, veri_tarihi: '2026-10-09' }))
    renderApp('/ozet')
    const kisa = await screen.findByTestId('veri-eski-kisa')
    expect(kisa).toHaveTextContent('Veri 19 gün eski')
    const dugme = within(kisa).getByTestId('veri-eski-kapat')
    expect(dugme).toHaveAccessibleName('Uyarıyı kapat')
    expect(dugme).toHaveClass('dui-bilgi__btn') // telefonda 44×44 dokunma alanı (ortak sınıf)
    expect(dugme).not.toHaveAttribute('style')
    fireEvent.click(dugme)
    await waitFor(() => expect(screen.queryByTestId('veri-eski-kisa')).toBeNull())
    expect(screen.queryByTestId('veri-eski')).toBeNull()
    expect(window.localStorage.getItem('denk.veriEski.kapali:tum|2026-10-09|eski|7||')).toBe('1')
  })

  it('boşluksuz uzun ad taşmaz: bildirim başlığı ve gövdesi ortak sınıfta kırılır', () => {
    const css = readFileSync(resolve(__dirname, '../ui/ui.css'), 'utf8')
    for (const sinif of ['title', 'body']) {
      const kural = new RegExp(`\\.dui-notice__${sinif} \\{[^}]*overflow-wrap: anywhere`)
      expect(css).toMatch(kural)
    }
  })
})

/**
 * karar 2026-11-12 ("bir kere uyardın, kapatayım"): şerit kapatılır, kapatma durumun imzasıyla tarayıcıda hatırlanır; veri tarihi,
 * en geride firma ya da firma süzgeci değişince geri gelir. Oturum içi bellek modül düzeyinde kalıcı olduğundan her test kendi
 * veri tarihini kullanır (imzalar çakışmaz).
 */
describe('veri eski şeridi kapatılır', () => {
  beforeEach(() => window.localStorage.clear())
  afterEach(() => vi.restoreAllMocks())

  async function kapatSerit() {
    const serit = await screen.findByTestId('veri-eski')
    const dugme = within(serit).getByRole('button', { name: 'Uyarıyı kapat' })
    expect(dugme).toHaveAttribute('title', 'Kapat')
    fireEvent.click(dugme)
    await waitFor(() => expect(screen.queryByTestId('veri-eski')).toBeNull())
  }

  it('kapatınca gizlenir ve imza anahtarı yazılır', async () => {
    mockServer(ile({ gun: 19, eski: true, veri_tarihi: '2026-10-01', en_eski_firma: eskiFirma(40) }))
    renderApp('/ozet')
    await kapatSerit()
    // en geride firmanın tarihi = bugün (2026-11-05) − 40 gün
    expect(window.localStorage.getItem('denk.veriEski.kapali:tum|2026-10-01|eski|7|Uydurma Firma|2026-09-26')).toBe('1')
  })

  it('yeniden render edilince gizli kalır', async () => {
    const y = { gun: 19, eski: true, veri_tarihi: '2026-10-02' }
    mockServer(ile(y))
    const ilk = renderApp('/ozet')
    await kapatSerit()
    ilk.unmount()
    const { calls } = mockServer(ile(y))
    renderApp('/ozet')
    await seritYok(calls)
  })

  it('veri tarihi değişince geri gelir', async () => {
    mockServer(ile({ gun: 19, eski: true, veri_tarihi: '2026-10-03' }))
    const ilk = renderApp('/ozet')
    await kapatSerit()
    ilk.unmount()
    mockServer(ile({ gun: 19, eski: true, veri_tarihi: '2026-10-21' }))
    renderApp('/ozet')
    expect(await screen.findByTestId('veri-eski')).toHaveTextContent('19 gün eski')
  })

  it('yalnız firma uyarısı kapatıldıysa genel veri eskiyince geri gelir', async () => {
    mockServer(ile({ gun: 2, eski: false, veri_tarihi: '2026-10-07', en_eski_firma: eskiFirma(40) }))
    const ilk = renderApp('/ozet')
    await kapatSerit()
    ilk.unmount()
    mockServer(ile({ gun: 8, eski: true, veri_tarihi: '2026-10-07', en_eski_firma: eskiFirma(40) }))
    renderApp('/ozet')
    expect(await screen.findByTestId('veri-eski')).toHaveTextContent('8 gün eski')
  })

  it('eşik değişince aynı durum geri gelir', async () => {
    mockServer(ile({ gun: 2, eski: false, veri_tarihi: '2026-10-08', esik_gun: 7, en_eski_firma: eskiFirma(40) }))
    const ilk = renderApp('/ozet')
    await kapatSerit()
    ilk.unmount()
    mockServer(ile({ gun: 2, eski: false, veri_tarihi: '2026-10-08', esik_gun: 10, en_eski_firma: eskiFirma(40) }))
    renderApp('/ozet')
    expect(await screen.findByTestId('veri-eski')).toHaveTextContent('(40 gün eski)')
  })

  it('en geride firma ya da firma süzgeci değişince geri gelir', async () => {
    mockServer(ile({ gun: 2, eski: false, veri_tarihi: '2026-10-05', en_eski_firma: eskiFirma(40) }))
    const ilk = renderApp('/ozet')
    await kapatSerit()
    ilk.unmount()
    mockServer(ile({ gun: 2, eski: false, veri_tarihi: '2026-10-05', en_eski_firma: eskiFirma(50) }))
    const ikinci = renderApp('/ozet')
    expect(await screen.findByTestId('veri-eski')).toHaveTextContent('(50 gün eski)')
    ikinci.unmount()
    mockServer(ile({ gun: 19, eski: true, veri_tarihi: '2026-10-05' }))
    renderApp('/ozet?firma=3')
    expect(await screen.findByTestId('veri-eski')).toHaveTextContent('19 gün eski')
  })

  it('localStorage hata atarsa çökmez: bu oturumda gizli kalır', async () => {
    const getAsil = Storage.prototype.getItem
    const setAsil = Storage.prototype.setItem
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(function (this: Storage, k: string) {
      if (k.startsWith('denk.veriEski')) throw new Error('depolama yok')
      return getAsil.call(this, k)
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, k: string, v: string) {
      if (k.startsWith('denk.veriEski')) throw new Error('depolama dolu')
      return setAsil.call(this, k, v)
    })
    const y = { gun: 19, eski: true, veri_tarihi: '2026-10-04' }
    mockServer(ile(y))
    const ilk = renderApp('/ozet')
    await kapatSerit()
    ilk.unmount()
    const { calls } = mockServer(ile(y))
    renderApp('/ozet')
    await seritYok(calls)
  })
})
