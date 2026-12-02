import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler } from './harness'
import {
  CEKMECE_EN_COK,
  CEKMECE_EN_DAR,
  CEKMECE_EN_GENIS,
  CEKMECE_GENISLETILMIS,
  CEKMECE_VARSAYILAN,
  DOCK_EN_COK,
  GENISLIK_ANAHTARI,
  SAYFA_EN_AZ,
  cekmeceYerlesimi,
  genislikSiniri,
  genisletHedefi,
  genisMi,
  kapsamMetni,
  sayfaKatmanYeri,
  yanYerlesim,
  yonetici,
} from '../drawer/cekmeceYoneticisi'

/**
 * Tur 22-B — çekmece çalışma düzeni (mesaj18 m18-cekmece-yanyana / -kucultulen / -icgoru / m18-390).
 * Fixture UYDURMA; gerçek firma/ürün adı yok.
 */

const ted = (id: number, name: string) => ({
  supplier: { id, name },
  company_breakdown: [
    { company_id: 3, company_name: 'Üç A.Ş.', order_count: 2, total_try: 100 },
    { company_id: 5, company_name: 'Beş Ltd.', order_count: 1, total_try: 50 },
  ],
  top_products: [],
  monthly_trend: [],
})
const urun = (id: number, name: string) => ({ product: { id, name }, supplier_comparison: [], orders: [] })

const handler: Handler = (url) => {
  switch (url.pathname) {
    case '/api/auth/me':
      return { status: 200, body: ADMIN }
    case '/api/analytics/kpis':
      return { status: 200, body: KPIS }
    case '/api/analytics/companies':
      return { status: 200, body: COMPANIES }
    case '/api/suppliers/45':
      return { status: 200, body: ted(45, 'Uyd Ambalaj Ted') }
    case '/api/suppliers/46':
      return { status: 200, body: ted(46, 'Uyd Kimya Ted') }
    case '/api/analytics/product/11':
      return { status: 200, body: urun(11, 'Uyd Kağıt Bobini') }
    case '/api/analytics/supplier-scorecard':
      return { status: 200, body: [] }
  }
  return undefined
}

function genislik(px: number) {
  Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: px })
  window.dispatchEvent(new Event('resize'))
}

const dialoglar = () => screen.queryAllByRole('dialog')
const dock = () => screen.queryByRole('region', { name: 'Küçültülen çekmeceler' })

beforeEach(() => {
  localStorage.removeItem(GENISLIK_ANAHTARI)
  yonetici.temizle()
  genislik(1440)
})
afterEach(() => {
  localStorage.removeItem(GENISLIK_ANAHTARI)
  genislik(1024)
})

describe('genişliğe göre adet (Tur 37-E: tek ORTAK genişlik; adet = floor((pencere − 480) / ortak), en çok 4; sıkıştırma YOK)', () => {
  it('sabitler: varsayılan 560 · alt 420 · genişletilmiş 860 · üst 960 · sayfa en az 480', () => {
    expect([CEKMECE_VARSAYILAN, CEKMECE_EN_DAR, CEKMECE_GENISLETILMIS, CEKMECE_EN_GENIS, SAYFA_EN_AZ]).toEqual([560, 420, 860, 960, 480])
  })
  // Tur 37-N: 2+ açıkken orta/dar pencerede de İKİ çekmece yan yana, eşit (min(ortak, ⌊pencere / 2⌋), ≥ 420)
  it('2560→3 · 1920→2 · 1440→2 · 1366→2 · 1280→2 · 1100→2×550 · 1024→2×512 · 900→2×450 · 840→2×420 · 839→üst · 820→üst · 390→tam', () => {
    expect(cekmeceYerlesimi(2560)).toMatchObject({ kip: 'yan', adet: 3, genislikler: [560, 560, 560] })
    expect(cekmeceYerlesimi(1920)).toMatchObject({ kip: 'yan', adet: 2, genislikler: [560, 560] })
    expect(cekmeceYerlesimi(1440)).toMatchObject({ kip: 'yan', adet: 2, genislikler: [560, 560] })
    expect(cekmeceYerlesimi(1366)).toMatchObject({ kip: 'yan', adet: 2, genislikler: [560, 560] })
    expect(cekmeceYerlesimi(1280)).toMatchObject({ kip: 'yan', adet: 2, genislikler: [560, 560] })
    expect(cekmeceYerlesimi(1100)).toMatchObject({ kip: 'yan', adet: 2, genislikler: [550, 550] })
    expect(cekmeceYerlesimi(1024)).toMatchObject({ kip: 'yan', adet: 2, genislikler: [512, 512] })
    expect(cekmeceYerlesimi(900)).toMatchObject({ kip: 'yan', adet: 2, genislikler: [450, 450] })
    expect(cekmeceYerlesimi(840)).toMatchObject({ kip: 'yan', adet: 2, genislikler: [420, 420] })
    expect(cekmeceYerlesimi(839)).toMatchObject({ kip: 'ust', adet: 1 })
    expect(cekmeceYerlesimi(820)).toMatchObject({ kip: 'ust', adet: 1 })
    expect(cekmeceYerlesimi(390)).toMatchObject({ kip: 'tam', adet: 1 })
    expect(cekmeceYerlesimi(3840).adet).toBe(CEKMECE_EN_COK)
  })
  it('kullanıcı ortak değeri 420 yaparsa daha çok çekmece yan yana sığar; sınır 420…960', () => {
    expect(cekmeceYerlesimi(1440, 420)).toMatchObject({ adet: 2, genislikler: [420, 420] })
    expect(cekmeceYerlesimi(1920, 420)).toMatchObject({ adet: 3, genislikler: [420, 420, 420] })
    expect(cekmeceYerlesimi(2560, 420).adet).toBe(4)
    expect(cekmeceYerlesimi(1440, 200).genislikler[0]).toBe(420)
    expect(genislikSiniri(200)).toBe(420)
    expect(genislikSiniri(2000)).toBe(960)
    expect(genislikSiniri(700.4)).toBe(700)
  })
  it('dock yalnız ortak genişlikte sığmayınca; en yeni her zaman görünür; tek çekmece dar pencerede alana kırpılır', () => {
    expect(yanYerlesim(1920, 3, 560)).toMatchObject({ gorunen: [1, 2], gizli: [0], toplam: 1120 })
    expect(yanYerlesim(2560, 2, 960)).toMatchObject({ gorunen: [0, 1], genislik: { 0: 960, 1: 960 }, toplam: 1920 })
    expect(yanYerlesim(1440, 1, 960)).toMatchObject({ gorunen: [0], genislik: { 0: 960 }, toplam: 960 })
    expect(yanYerlesim(1280, 1, 960)).toMatchObject({ gorunen: [0], genislik: { 0: 800 }, toplam: 800 })
    expect(yanYerlesim(820, 2, 560)).toMatchObject({ kip: 'ust', gorunen: [1], gizli: [0] })
    expect(yanYerlesim(390, 2, 560)).toMatchObject({ kip: 'tam', gorunen: [1], gizli: [0] })
  })
})

describe('Tur 37-E: genişlik tablosu (1024…2560 × 1–4 çekmece, ortak 560) — hepsi aynı genişlik', () => {
  // [pencere][açık − 1] → görünen genişlikler; el hesabı: alan = pencere − 480, adet = floor(alan / 560)
  const TABLO: Record<number, number[][]> = {
    // Tur 37-N: ≥ 2 açıkken orta pencerede de iki yan yana (sayfa payı 480'in altına iner, eşit daralma ≥ 420)
    1024: [[544], [512, 512], [512, 512], [512, 512]],
    1280: [[560], [560, 560], [560, 560], [560, 560]],
    1366: [[560], [560, 560], [560, 560], [560, 560]],
    1440: [[560], [560, 560], [560, 560], [560, 560]],
    1536: [[560], [560, 560], [560, 560], [560, 560]],
    1920: [[560], [560, 560], [560, 560], [560, 560]],
    2000: [[560], [560, 560], [560, 560], [560, 560]],
    2560: [[560], [560, 560], [560, 560, 560], [560, 560, 560]],
  }
  for (const [pencere, satirlar] of Object.entries(TABLO))
    satirlar.forEach((beklenen, k) => {
      const n = k + 1
      it(`${pencere} px × ${n} çekmece → ${beklenen.length} yan yana [${beklenen.join(', ')}], ${n - beklenen.length} dock`, () => {
        const y = yanYerlesim(Number(pencere), n, 560)
        expect(y.kip).toBe('yan')
        expect(y.genislikler).toEqual(beklenen)
        expect(y.gizli).toEqual(Array.from({ length: n - beklenen.length }, (_, i) => i))
        // tek çekmece sayfaya 480 bırakır; iki çekmece (37-N) yalnız pencereye sığar
        expect(y.toplam).toBeLessThanOrEqual(Number(pencere) - (beklenen.length === 1 ? SAYFA_EN_AZ : 0))
      })
    })
  it('ortak değer kalıcı: pencere daralınca kırpılsa da yönetici değeri değişmez; genişleyince geri döner', () => {
    yonetici.genislikAyarla(860)
    expect(yanYerlesim(1280, 1, yonetici.durum().genislik).genislikler).toEqual([800])
    expect(yanYerlesim(1280, 2, yonetici.durum().genislik).genislikler).toEqual([640, 640]) // 37-N: ikisi eşit daralır
    expect(yonetici.durum().genislik).toBe(860)
    expect(JSON.parse(localStorage.getItem(GENISLIK_ANAHTARI)!)).toBe(860)
    expect(yanYerlesim(2560, 2, yonetici.durum().genislik).genislikler).toEqual([860, 860])
  })
})

describe('Tur 37-E: genişlet / daralt · ortak hatırlama', () => {
  it('düğme bir tıkla varsayılan ↔ geniş (860); türden bağımsız', () => {
    expect(genisMi(560)).toBe(false)
    expect(genisletHedefi(560)).toBe(860)
    expect(genisMi(860)).toBe(true)
    expect(genisletHedefi(860)).toBe(560)
    expect(genisletHedefi(960)).toBe(560)
  })
  it('genişletme (37-N): iki çekmece yine yan yana, eşit — önce sayfa payı küçülür, sonra ikisi birlikte daralır', () => {
    expect(yanYerlesim(1920, 2, 860)).toMatchObject({ gorunen: [0, 1], gizli: [], genislik: { 0: 860, 1: 860 }, toplam: 1720 })
    expect(yanYerlesim(1440, 2, 860)).toMatchObject({ gorunen: [0, 1], genislik: { 0: 720, 1: 720 }, toplam: 1440 })
    expect(yanYerlesim(2560, 2, 860)).toMatchObject({ gorunen: [0, 1], genislik: { 0: 860, 1: 860 }, toplam: 1720 })
  })
  it('ortak genişlik tarayıcıda (localStorage) kalır; çıkış (temizle) silmez; varsayılana dönen kayıt silinir', () => {
    yonetici.genislikAyarla(860)
    expect(JSON.parse(localStorage.getItem(GENISLIK_ANAHTARI)!)).toBe(860)
    yonetici.genislikAyarla(300)
    expect(JSON.parse(localStorage.getItem(GENISLIK_ANAHTARI)!)).toBe(420)
    yonetici.temizle()
    expect(yonetici.durum().genislik).toBe(420)
    yonetici.genislikAyarla(560)
    expect(localStorage.getItem(GENISLIK_ANAHTARI)).toBeNull()
  })
  it('bozuk / erişilemeyen depo: varsayılan kullanılır, hata fırlamaz; sunucuya istek yok', () => {
    localStorage.setItem(GENISLIK_ANAHTARI, '{bozuk')
    yonetici.temizle()
    expect(yonetici.durum().genislik).toBe(560)
    localStorage.setItem(GENISLIK_ANAHTARI, JSON.stringify({ siparis: 860 }))
    yonetici.temizle()
    expect(yonetici.durum().genislik).toBe(560)
    localStorage.setItem(GENISLIK_ANAHTARI, '5000')
    yonetici.temizle()
    expect(yonetici.durum().genislik).toBe(960)
    const yaz = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('kota')
    })
    const oku = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('kapalı')
    })
    try {
      expect(() => yonetici.genislikAyarla(700)).not.toThrow()
      expect(yonetici.durum().genislik).toBe(700)
      expect(() => yonetici.temizle()).not.toThrow()
      expect(yonetici.durum().genislik).toBe(560)
    } finally {
      yaz.mockRestore()
      oku.mockRestore()
    }
  })
})

describe('çekmece yöneticisi: zincir · dock · kapsam', () => {
  const K = { yil: 2024, firma: 3 }
  it('ilişkili zincir: ebeveynden açılan aynı zincirde; en çok 2 zincir (teal, mor); üçüncüde en eski zincir tahliye', () => {
    expect(yonetici.ac('urun:1', K, null, ['urun:1']).zincir).toBeNull()
    const b = yonetici.ac('tedarikci:2', K, 'urun:1', ['urun:1', 'tedarikci:2'])
    expect(b.tahliye).toEqual([])
    const s = yonetici.durum()
    expect(s.meta['urun:1']?.zincir).toBe(b.zincir)
    expect(s.zincirler[b.zincir!]).toBe('teal')
    yonetici.ac('urun:3', K, null, ['urun:1', 'tedarikci:2', 'urun:3'])
    const d = yonetici.ac('tedarikci:4', K, 'urun:3', ['urun:1', 'tedarikci:2', 'urun:3', 'tedarikci:4'])
    expect(yonetici.durum().zincirler[d.zincir!]).toBe('mor')
    yonetici.ac('urun:5', K, null, ['tedarikci:2', 'urun:3', 'tedarikci:4', 'urun:5'])
    const f = yonetici.ac('tedarikci:6', K, 'urun:5', ['tedarikci:2', 'urun:3', 'tedarikci:4', 'urun:5', 'tedarikci:6'])
    expect(f.tahliye).toEqual(['tedarikci:2'])
    expect(yonetici.durum().zincirler[f.zincir!]).toBe('teal')
    // zincir renkleri yalnız ilişki içindir: kırmızı/turuncu yok
    expect(Object.values(yonetici.durum().zincirler).every((r) => r === 'teal' || r === 'mor')).toBe(true)
  })
  it('dock en çok 6 çip; aynı kayıt bir kez; temizle (çıkış) hepsini siler', () => {
    for (let i = 1; i <= 8; i++) yonetici.cipEkle({ kind: 'urun', id: i }, `urun:${i}`)
    yonetici.cipEkle({ kind: 'urun', id: 8 }, 'urun:8')
    const c = yonetici.durum().cipler
    expect(c).toHaveLength(DOCK_EN_COK)
    expect(c.map((x) => x.anahtar)).toEqual(['urun:3', 'urun:4', 'urun:5', 'urun:6', 'urun:7', 'urun:8'])
    yonetici.temizle()
    expect(yonetici.durum().cipler).toHaveLength(0)
  })
  it('kapsam metni mono biçim: yıl · firma; boşsa "Tüm yıllar" / "Tüm firmalar"', () => {
    const ad = (id: number) => (id === 3 ? 'Üç A.Ş.' : null)
    expect(kapsamMetni({ yil: 2024, firma: 3 }, ad)).toBe('2024 · Üç A.Ş.')
    expect(kapsamMetni({ yil: null, firma: null }, ad)).toBe('Tüm yıllar · Tüm firmalar')
    expect(kapsamMetni({ yil: 2023, firma: 9 }, ad)).toBe('2023 · Firma #9')
  })
})

describe('ekranda: yan yana · dock · kapsam · odak · sekmeler', () => {
  it('1920: iki çekmece yan yana; yeni olan en solda (DOM sonunda, row-reverse); pencere daralınca en eski dock çipine, genişleyince geri gelir', async () => {
    genislik(1920)
    mockServer(handler)
    renderApp('/tedarikciler?cekmece=urun:11&cekmece=tedarikci:45')
    await screen.findByRole('dialog', { name: 'Uyd Ambalaj Ted' })
    expect(await screen.findByRole('dialog', { name: 'Uyd Kağıt Bobini' })).toBeInTheDocument()
    expect(dialoglar()).toHaveLength(2)
    expect(document.querySelector('.dui-drawer-root')).toHaveClass('dui-drawer-root--yan')

    // Tur 37-N: dock yalnız 2 × 420 bile sığmayınca (pencere < 840)
    act(() => genislik(820))
    await waitFor(() => expect(dialoglar()).toHaveLength(1))
    expect(screen.getByRole('dialog', { name: 'Uyd Ambalaj Ted' })).toBeInTheDocument()
    const d = dock()!
    expect(within(d).getByRole('button', { name: /^Uyd Kağıt Bobini/ })).toBeInTheDocument()

    act(() => genislik(1024))
    // Tur 37-N: 1024'te ikisi yan yana, eşit daralmış (2 × 512)
    await waitFor(() => expect(dialoglar()).toHaveLength(2))
    expect(dock()).toBeNull()
    act(() => genislik(1440))
    // Tur 37-N: 1440'ta ikisi yan yana 560 + 560 (37-E'de eski dock'a iniyordu; karar "yana açılmıyor")
    await waitFor(() => expect(dialoglar()).toHaveLength(2))
    act(() => genislik(1920))
    await waitFor(() => expect(dialoglar()).toHaveLength(2))
    expect(dock()).toBeNull()
  })

  // Tur 37-P: kök çipine tıklamak KÖKE döner; adres (kök + ikinci yuva) DEĞİŞMEZ, ikinci yuva çipe iner
  it('çipe tıkla = köke dön; adres derin bağlantıyı korur', async () => {
    const user = userEvent.setup()
    mockServer(handler)
    genislik(820) // Tur 37-N: dock'a inmesi için 2 × 420'den dar pencere
    renderApp('/tedarikciler?cekmece=urun:11&cekmece=tedarikci:45')
    await screen.findByRole('dialog', { name: 'Uyd Ambalaj Ted' })
    await user.click(within(dock()!).getByRole('button', { name: /^Uyd Kağıt Bobini/ }))
    expect(await screen.findByRole('dialog', { name: 'Uyd Kağıt Bobini' })).toBeInTheDocument()
    expect(screen.getByTestId('location').textContent).toMatch(/cekmece=urun(%3A|:)11&cekmece=tedarikci(%3A|:)45$/)
    await user.click(within(dock()!).getByRole('button', { name: /^Uyd Ambalaj Ted/ }))
    expect(await screen.findByRole('dialog', { name: 'Uyd Ambalaj Ted' })).toBeInTheDocument()
  })

  it('kapsam farklı: çekmece açıldığı kapsamı tutar, mono yazı + "Sayfaya uy"; tıklanmadıkça değişmez', async () => {
    const user = userEvent.setup()
    mockServer(handler)
    yonetici.ac('tedarikci:45', { yil: 2023, firma: null }, null, ['tedarikci:45'])
    renderApp('/tedarikciler?yil=2024&firma=3&cekmece=tedarikci:45')
    const dlg = await screen.findByRole('dialog', { name: 'Uyd Ambalaj Ted' })
    const serit = await within(dlg).findByTestId('cekmece-kapsam-farkli')
    expect(serit).toHaveTextContent('2023 · Tüm firmalar')
    expect(serit).toHaveTextContent('Sayfa: 2024 · Üç A.Ş.')
    expect(yonetici.durum().meta['tedarikci:45']?.kapsam).toEqual({ yil: 2023, firma: null })
    await user.click(within(serit).getByRole('button', { name: 'Sayfaya uy' }))
    await waitFor(() => expect(within(dlg).queryByTestId('cekmece-kapsam-farkli')).toBeNull())
    expect(yonetici.durum().meta['tedarikci:45']?.kapsam).toEqual({ yil: 2024, firma: 3 })
    // sayfa kapsamı değişmedi (ters yön yok)
    expect(screen.getByTestId('location').textContent).toContain('yil=2024&firma=3')
  })

  it('odak modu: çekmece açıkken sayfa soluk; sayfaya tıklama odağı geri verir, çekmece açık kalır', async () => {
    const user = userEvent.setup()
    mockServer(handler)
    renderApp('/tedarikciler?cekmece=tedarikci:45')
    await screen.findByRole('dialog', { name: 'Uyd Ambalaj Ted' })
    const perde = document.querySelector('.dui-drawer-backdrop') as HTMLElement
    expect(perde).toBeInTheDocument()
    await user.click(perde)
    expect(document.querySelector('.dui-drawer-backdrop')).toBeNull()
    expect(screen.getByRole('dialog', { name: 'Uyd Ambalaj Ted' })).toBeInTheDocument()
  })

  it('tedarikçi sekmeleri (Tur 36-C, Mesaj 25 r2): Özet · Ürünler · Fiyat · Karne · Siparişler · Teklifler · Firmalar ve yıllar; İçgörü Karne’de; Firmalar kapsam satırında', async () => {
    mockServer(handler)
    renderApp('/tedarikciler?yil=2024&cekmece=tedarikci:45')
    const dlg = await screen.findByRole('dialog', { name: 'Uyd Ambalaj Ted' })
    const tabs = within(dlg).getAllByRole('tab').map((t) => t.textContent?.replace(/\s*[\d.]+$/, ''))
    expect(tabs).toEqual(['Özet', 'Ürünler', 'Fiyat', 'Karne', 'Siparişler', 'Teklifler', 'Firmalar ve yıllar'])
    expect(within(dlg).getByRole('tab', { name: /Özet/ })).toHaveAttribute('aria-selected', 'true')
    // K5: İçgörü Özet'te değil (tek yer: Karne, kapalı)
    expect(within(within(dlg).getByRole('tabpanel')).queryByText(/İçgörü yok/)).toBeNull()
    const kapsam = within(dlg).getByTestId('cekmece-kapsam')
    expect(kapsam).toHaveTextContent('2024 · Tüm firmalar')
    expect(await within(kapsam).findByText(/Üç A\.Ş\., Beş Ltd\./)).toBeInTheDocument()
  })

  it('eski derin bağlantılar: icgoru → Karne; firmalar → Firmalar ve yıllar', async () => {
    mockServer(handler)
    renderApp('/tedarikciler?cekmece=tedarikci:45:firmalar')
    const dlg = await screen.findByRole('dialog', { name: 'Uyd Ambalaj Ted' })
    expect(within(dlg).getByRole('tab', { name: /Firmalar ve yıllar/ })).toHaveAttribute('aria-selected', 'true')
  })

  it('eski derin bağlantı icgoru → Karne', async () => {
    mockServer(handler)
    renderApp('/tedarikciler?cekmece=tedarikci:45:icgoru')
    const dlg = await screen.findByRole('dialog', { name: 'Uyd Ambalaj Ted' })
    expect(within(dlg).getByRole('tab', { name: /Karne/ })).toHaveAttribute('aria-selected', 'true')
  })
})

// ── Tur 23-B: çekmeceler üst üste binmez (kullanıcı ekran görüntüsü: teklif grubu + sipariş) ─────────────────────────

describe('Tur 23-B / 37-E: yerleşim gerçek genişlikleri toplar (pencere × ortak genişlik × açık sayı)', () => {
  it('her pencere × açık × ortak: toplam ≤ pencere − 480; ayrık; hepsi aynı genişlik ≥ 420; dock yalnız ortak genişlikte sığmayınca', () => {
    const pencereler = [2560, 2000, 1920, 1536, 1440, 1366, 1280, 1279, 1100, 1024, 900, 899, 820, 768, 767, 390]
    for (let w = 768; w <= 3840; w += 16) pencereler.push(w)
    const ortaklar: number[] = [300]
    for (let w = 420; w <= 960; w += 10) ortaklar.push(w)
    const hatalar: string[] = []
    const hata = (kosul: boolean, ne: string) => {
      if (!kosul && hatalar.length < 20) hatalar.push(ne)
    }
    let denetlenen = 0
    for (const pencere of pencereler)
      for (let n = 1; n <= 6; n++)
        for (const ortak of ortaklar) {
          const y = yanYerlesim(pencere, n, ortak)
          const ad = `pencere ${pencere} × ${n} × ${ortak}`
          const tum = Array.from({ length: n }, (_, i) => i)
          // her katman ya görünür ya dock'ta; en yeni hep görünür; dock'takiler en eskiler (önek)
          hata(JSON.stringify([...y.gizli, ...y.gorunen]) === JSON.stringify(tum), `${ad}: önek`)
          hata(y.gorunen.at(-1) === n - 1, `${ad}: en yeni görünmüyor`)
          hata(y.adet === y.gorunen.length, `${ad}: adet`)
          // Tur 37-N: 2+ açık ve 2 × 420 pencereye sığıyorsa iki çekmece yan yana (sayfa payı 480'in altına inebilir)
          const ikiSigar = n >= 2 && pencere > 767 && Math.floor(pencere / 2) >= CEKMECE_EN_DAR
          if (y.kip !== 'yan') {
            hata(y.gorunen.length === 1, `${ad}: üst/tam kipte tek çekmece`)
            hata(pencere - SAYFA_EN_AZ < CEKMECE_EN_DAR && !ikiSigar, `${ad}: alan 420'ye / iki çekmeceye yetiyordu ama üst/tam`)
            denetlenen++
            continue
          }
          const alan = pencere - SAYFA_EN_AZ
          const w = genislikSiniri(ortak)
          const ws = y.gorunen.map((i) => y.genislik[i]!)
          // 37-N hâli: ortak değerde sayfaya 480 bırakarak ikisi sığmıyor → iki eşit, min(ortak, ⌊pencere / 2⌋)
          const iki37n = ikiSigar && 2 * w > alan
          hata(ws.reduce((a, b) => a + b, 0) === y.toplam, `${ad}: toplam`)
          hata(y.toplam <= (iki37n ? pencere : alan), `${ad}: sığmıyor (${y.toplam})`)
          hata(y.gorunen.length <= CEKMECE_EN_COK, `${ad}: en çok 4`)
          hata(new Set(ws).size === 1, `${ad}: farklı genişlikler ${ws.join(',')}`)
          if (iki37n) hata(ws.length === 2 && ws[0] === Math.min(w, Math.floor(pencere / 2)), `${ad}: 37-N iki eşit değil ${ws.join(',')}`)
          // ortak değerde; yalnız tek katman dar pencerede alana kırpılır
          else hata(ws.every((g) => g === w) || (ws.length === 1 && ws[0] === alan && alan < w), `${ad}: ortak değerden farklı`)
          let sag = pencere
          for (let p = ws.length - 1; p >= 0; p--) {
            hata(ws[p]! >= CEKMECE_EN_DAR, `${ad}: ${ws[p]} < 420`)
            const sol = sag - ws[p]!
            hata(sol >= (iki37n ? 0 : SAYFA_EN_AZ), `${ad}: sayfayı örtüyor / pencereden taşıyor`)
            sag = sol
          }
          if (y.gizli.length > 0)
            hata(
              y.gorunen.length === CEKMECE_EN_COK || ((y.gorunen.length >= 2 || !ikiSigar) && (y.gorunen.length + 1) * w > alan),
              `${ad}: sığıyordu ama dock'a indi`,
            )
          denetlenen++
        }
    expect(hatalar).toEqual([])
    expect(denetlenen).toBeGreaterThan(50_000)
  })

  it('kullanıcı senaryosu 2560 / 1920 / 1440 / 1280: karşılaştırma + sipariş AYNI genişlikte → örtme yok, sıkıştırma yok', () => {
    expect(yanYerlesim(2560, 2, 560)).toMatchObject({ gorunen: [0, 1], genislik: { 0: 560, 1: 560 }, toplam: 1120 })
    expect(yanYerlesim(1920, 2, 560)).toMatchObject({ gorunen: [0, 1], genislik: { 0: 560, 1: 560 } })
    // Tur 37-N: orta ekranda da ikisi yan yana, eşit (sayfa payı 480'in altına iner)
    expect(yanYerlesim(1440, 2, 560)).toMatchObject({ gorunen: [0, 1], gizli: [], toplam: 1120 })
    expect(yanYerlesim(1280, 2, 560)).toMatchObject({ gorunen: [0, 1], gizli: [], toplam: 1120 })
  })

  it('sayfa çekmecesinin yeri: kendisinden sonra açılan/öne alınanlar solunda (daha yeni)', () => {
    expect(sayfaKatmanYeri([], 5)).toBe(0)
    expect(sayfaKatmanYeri([1, 2], 5)).toBe(2) // sonra açılan yok → en yeni
    expect(sayfaKatmanYeri([1, 6], 5)).toBe(1) // 6 sonra açıldı → onun sağında
    expect(sayfaKatmanYeri([0, 0], 1)).toBe(2) // derin bağlantı (sıra yok) = en eski
  })
})

const teklifHandler: Handler = (url, init) => {
  switch (url.pathname) {
    case '/api/quotes/comparisons/A1':
      return { status: 200, body: { group: { key: 'A1', product_code: 'UYD-GRUP-1', status: 'computed' }, quotes: [], basis: {} } }
    case '/api/quotes/comparisons':
      return { status: 200, body: { total: 0, page: 1, page_size: 200, data: [], basis: {} } }
  }
  return handler(url, init)
}

const katmanlar = () => Array.from(document.querySelectorAll<HTMLElement>('.dui-drawer'))
const pxGenislik = (el: HTMLElement) => Number.parseFloat(el.style.getPropertyValue('--dui-drawer-w'))

describe('Tur 23-B ekranda: teklif grubu (sayfa çekmecesi) + sipariş', () => {
  it('1920: iki çekmece AYNI yan yana satırda, ikisinin de genişliği yerleşimden; toplam ≤ pencere − 480', async () => {
    genislik(1920)
    mockServer(teklifHandler)
    renderApp('/teklifler?grup=A1&cekmece=siparis:5')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    // tek çekmece yüzeyi: grup çekmecesi kendi sabit katmanını açıp siparişin altında kalmaz
    expect(document.querySelectorAll('.dui-drawer-root')).toHaveLength(1)
    const satir = document.querySelector('.dui-drawer-root--yan .dui-drawer-row')
    expect(satir).not.toBeNull()
    for (const k of katmanlar()) expect(satir!.contains(k)).toBe(true)
    const ws = katmanlar().map(pxGenislik)
    // Tur 26-A: ikisi de varsayılan 560 (eskiden 420)
    expect(ws).toEqual([560, 560])
    expect(ws.reduce((a, b) => a + b, 0)).toBeLessThanOrEqual(1920 - SAYFA_EN_AZ)
  })

  it('Tur 37-E/37-N: "Genişlet" ORTAK değeri 860 yapar — iki çekmece birlikte; dar pencerede ikisi eşit daralır; "Daralt" geri getirir', async () => {
    const user = userEvent.setup()
    genislik(1920)
    mockServer(teklifHandler)
    renderApp('/teklifler?grup=A1&cekmece=siparis:5')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    // Tur 37-P: grup (sayfa çekmecesi) KÖK — DOM'da ilk, sağda sabit; sipariş ikinci yuvada
    const grup = katmanlar()[0]!
    await waitFor(() => expect(grup).toHaveTextContent('UYD-GRUP-1'))
    await user.click(within(grup).getByRole('button', { name: 'Genişlet' }))
    // Tur 37-N: 1920'de 2 × 860 = 1720 pencereye sığar → ikisi yan yana 860 (sayfa payı 200); dock yok
    await waitFor(() => expect(katmanlar().map(pxGenislik)).toEqual([860, 860]))
    expect(dock()).toBeNull()
    expect(JSON.parse(localStorage.getItem(GENISLIK_ANAHTARI)!)).toBe(860)
    act(() => genislik(1440))
    // 1440: 2 × 860 sığmaz → ikisi BİRLİKTE eşit daralır (720 + 720); ortak değer 860 kalır
    await waitFor(() => expect(katmanlar().map(pxGenislik)).toEqual([720, 720]))
    expect(yonetici.durum().genislik).toBe(860)
    act(() => genislik(2560))
    await waitFor(() => expect(katmanlar().map(pxGenislik)).toEqual([860, 860]))
    await user.click(within(katmanlar()[1]!).getByRole('button', { name: 'Daralt' }))
    await waitFor(() => expect(katmanlar().map(pxGenislik)).toEqual([560, 560]))
    expect(localStorage.getItem(GENISLIK_ANAHTARI)).toBeNull()
  })

  it('Tur 37-E: hatırlanan ortak genişlik açılışta TÜM çekmecelere uygulanır (localStorage)', async () => {
    localStorage.setItem(GENISLIK_ANAHTARI, '860')
    yonetici.temizle()
    genislik(2560)
    mockServer(teklifHandler)
    renderApp('/teklifler?grup=A1&cekmece=siparis:5')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    expect(katmanlar().map(pxGenislik)).toEqual([860, 860])
    expect(within(katmanlar()[0]!).getByRole('button', { name: 'Daralt' })).toBeInTheDocument()
    expect(within(katmanlar()[1]!).getByRole('button', { name: 'Daralt' })).toBeInTheDocument()
    // her yan yana katmanın kendi sürükleme tutamacı
    expect(document.querySelectorAll('.dui-drawer__resize')).toHaveLength(2)
  })

  // Tur 37-N: tek yuva artık yalnız 2 × 420'den dar pencerede (1100'de ikisi yan yana 550 + 550)
  // Tur 37-P: grup (sayfa çekmecesi) KÖK, sipariş ikinci yuva. Dar pencerede ikinci yuva görünür, kök dock çipinde;
  // Esc ikinci yuvayı kapatır (geçmişinde bir geri) → kök (grup) görünür.
  it('820: tek yuva → ikinci yuva (sipariş) görünür, kök (grup) dock çipine iner; Esc siparişi kapatır, grup gelir', async () => {
    genislik(820)
    mockServer(teklifHandler)
    renderApp('/teklifler?grup=A1&cekmece=siparis:5')
    await waitFor(() => expect(katmanlar()).toHaveLength(1))
    await waitFor(() => expect(katmanlar()[0]).not.toHaveTextContent('UYD-GRUP-1'))
    expect(within(dock()!).getAllByRole('button').length).toBeGreaterThan(0)
    await userEvent.keyboard('{Escape}')
    await waitFor(() => expect(katmanlar()[0]).toHaveTextContent('UYD-GRUP-1'))
    expect(katmanlar()).toHaveLength(1)
    expect(screen.getByTestId('location').textContent).not.toMatch(/cekmece=/)
  })

  it('Tur 37-P: kök grup kapatılınca ikinci yuva (sipariş) da kapanır', async () => {
    const user = userEvent.setup()
    genislik(1440)
    mockServer(teklifHandler)
    renderApp('/teklifler?grup=A1&cekmece=siparis:5')
    await waitFor(() => expect(katmanlar()).toHaveLength(2))
    await waitFor(() => expect(katmanlar()[0]).toHaveTextContent('UYD-GRUP-1'))
    await user.click(within(katmanlar()[0]!).getByRole('button', { name: 'Çekmeceyi kapat' }))
    await waitFor(() => expect(katmanlar()).toHaveLength(0))
    const adres = screen.getByTestId('location').textContent ?? ''
    expect(adres).not.toMatch(/cekmece=/)
    expect(adres).not.toMatch(/grup=/)
  })
})
