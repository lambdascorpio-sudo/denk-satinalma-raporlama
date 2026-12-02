/**
 * Tur 53 P4 — Mesaj 38 Tanımlar: Kişi eşleme yalnız Kişiler · Kod sözlüğü › Kullanıcı kodu alanı · Kategoriler iki bölme
 * (kategorisiz ürünler sunucu sayfalı, toplam uçtan) · çerçeve altında eski bölüm başlığı yok · TEK YER detektörü.
 * Fikstürler uydurma (Kurgu…); sayılar yalnız sahte uç yanıtından.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative, resolve, sep } from 'node:path'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { kategorisizSayfaBoyu, parseKategorisiz, sayfaAraligi } from '../pages/ayarlar/tanim/KategorisizUrunler'
import { ADMIN, mockServer, renderApp, type Handler } from './harness'

afterEach(() => vi.unstubAllGlobals())

const ESLEME = {
  oneriler: [{ tur: 'bitisik', otomatik: false, guven: 0.7, anahtarlar: ['KURGU BIR', 'KBIR'], yazimlar: ['Kurgu Bir', 'KBIR'], kayit: 12, neden: 'bitişik' }],
  olasi_tekrar: 1,
  gruplar: [],
  kodlar: { U01: 'Kurgu Bir' },
  kisiler: [{ kisi_id: 'k-1', ad: 'Kurgu Bir', roller: { satinalmaci: 12 }, kayit: 12, iki_rolde: false }],
  tanim: 'Kurgu tanım.',
}
const SOZLUK = {
  fields: [{ field: 'evrak_tipi', label: 'Sipariş tipi', entries: [{ code: 'PO1', label: 'Kurgu tip', count: 3, in_data: true }], unlabeled: [], unlabeled_count: 0 }],
  available_fields: [{ field: 'evrak_tipi', label: 'Sipariş tipi' }],
  labels: {},
}
const AGAC = {
  tree: [{ id: 1, name: 'Kurgu Kök', parent_id: null, kind: 'dis', name_source: 'elle', products: 2, total_products: 2, total_spend: 100, total_spend_pct: 50, children: [] }],
  uncategorized: { products: 23, spend: 10, spend_pct: 5 },
  total_spend: 200,
  products: 25,
}
const urunler = (bas: number, n: number) =>
  Array.from({ length: n }, (_, i) => ({ id: bas + i, kod: `KRG-${bas + i}`, ad: `Kurgu ürün ${bas + i}`, birim: 'AD', harcama: i === 0 ? null : 100 + i, kalem: 1 }))

function sunucu(ek: Handler = () => undefined) {
  return mockServer((url, init) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: ADMIN }
    const r = ek(url, init)
    if (r) return r
    if (p === '/api/ekip/kisi-esleme' && init.method === 'GET') return { status: 200, body: ESLEME }
    if (p === '/api/settings/sozluk' && init.method === 'GET') return { status: 200, body: SOZLUK }
    if (p === '/api/categories/' && init.method === 'GET') return { status: 200, body: AGAC }
    return undefined
  })
}

/** kategorisiz ucu: 23 ürün, sunucu sayfalar (sayfa/boyut sorgudan) */
const kategorisiz23: Handler = (url) => {
  if (url.pathname !== '/api/categories/kategorisiz') return undefined
  const sayfa = Number(url.searchParams.get('sayfa'))
  const boyut = Number(url.searchParams.get('boyut'))
  const bas = (sayfa - 1) * boyut
  return { status: 200, body: { toplam: 23, sayfa, boyut, kural: 'kategorisiz ürün: kurgu kural', kayitlar: urunler(bas + 1, Math.max(0, Math.min(boyut, 23 - bas))) } }
}

describe('M38 Tanımlar · Kişi eşleme yalnız Kişiler', () => {
  it('sekme yok; Kişiler tablosu, kod sütunu, Benzer adlar ve Kod sözlüğü bağlantıları', async () => {
    sunucu()
    renderApp('/ayarlar/tanim/kisi')
    const g = await screen.findByRole('grid', { name: /Kişiler/ })
    expect(within(g).getByText('U01')).toBeTruthy()
    expect(screen.queryByRole('tablist', { name: 'Kişi eşleme bölümleri' })).toBeNull()
    expect(screen.queryByText(/Olası tekrar/)).toBeNull()
    expect(screen.queryByRole('grid', { name: 'Kullanıcı kodları' })).toBeNull()
    expect(screen.getByText('1 kişi')).toBeTruthy()
    const tekYer = screen.getByTestId('kisi-tek-yer')
    expect(within(tekYer).getByRole('link', { name: 'Kod sözlüğü › Kullanıcı kodu' }).getAttribute('href')).toBe('/ayarlar/tanim/sozluk')
  })
})

describe('M38 Tanımlar · Kod sözlüğü › Kullanıcı kodu alanı', () => {
  it('alan seçicide sayıyla; tablo uçtan, kaydet POST /api/ekip/kisi-esleme/kod (tüm liste), sonuç sunucu yanıtından', async () => {
    const s = sunucu((url, init) =>
      url.pathname === '/api/ekip/kisi-esleme/kod' && init.method === 'POST' ? { status: 200, body: { kodlar: { U01: 'Kurgu Bir', U02: 'Kurgu İki' } } } : undefined,
    )
    renderApp('/ayarlar/tanim/sozluk')
    const secenek = await screen.findByRole('radio', { name: 'Kullanıcı kodu · 1 kod' })
    expect(screen.getByRole('button', { name: 'Kod ekle' })).toBeTruthy() // sözlük kodu ekleme (üst araç)
    fireEvent.click(secenek)
    const tablo = await screen.findByRole('grid', { name: 'Kullanıcı kodları' })
    expect((within(tablo).getByLabelText('Kod 1') as HTMLInputElement).value).toBe('U01')
    // üst "Kod ekle" (sözlük formu) gizlenir; tek "Kod ekle" kullanıcı kodu satırı ekler
    expect(screen.getAllByRole('button', { name: 'Kod ekle' })).toHaveLength(1)
    fireEvent.click(screen.getByRole('button', { name: 'Kod ekle' }))
    fireEvent.change(within(tablo).getByLabelText('Kod 2'), { target: { value: ' U02 ' } })
    fireEvent.change(within(tablo).getByLabelText('Görünen ad 2'), { target: { value: 'Kurgu İki' } })
    fireEvent.click(screen.getByRole('button', { name: 'Kodları kaydet' }))
    await waitFor(() => expect(s.calls.find((c) => c.method === 'POST' && c.path === '/api/ekip/kisi-esleme/kod')?.body).toEqual({ kodlar: { U01: 'Kurgu Bir', U02: 'Kurgu İki' } }))
    expect(await screen.findByText('2 kod kaydedildi')).toBeTruthy()
  })

  it('kişi eşleme ucu düşerse alan adı sayısız, seçilince hata (0 uydurulmaz)', async () => {
    sunucu((url) => (url.pathname === '/api/ekip/kisi-esleme' ? { status: 500, body: { detail: 'Kurgu hata' } } : undefined))
    renderApp('/ayarlar/tanim/sozluk')
    const secenek = await screen.findByRole('radio', { name: 'Kullanıcı kodu' })
    fireEvent.click(secenek)
    await waitFor(() => expect(screen.queryByRole('grid', { name: 'Kullanıcı kodları' })).toBeNull())
    expect(screen.queryByText(/0 kod/)).toBeNull()
  })
})

describe('M38 Tanımlar · Kategoriler iki bölme', () => {
  it('sayfa boyu ekran yüksekliğinden; 1366×768 → 10, sınırlar 5–50', () => {
    expect(kategorisizSayfaBoyu(768)).toBe(10)
    expect(kategorisizSayfaBoyu(1080)).toBe(17)
    expect(kategorisizSayfaBoyu(300)).toBe(5)
    expect(kategorisizSayfaBoyu(5000)).toBe(50)
  })

  it('aralık toplamı söyler; toplam yoksa null (uydurulmaz)', () => {
    expect(sayfaAraligi(parseKategorisiz({ toplam: 23, sayfa: 3, boyut: 10, kayitlar: urunler(21, 3) }, 1, 10))).toBe('21–23 / 23 ürün')
    expect(sayfaAraligi(parseKategorisiz({ sayfa: 1, boyut: 10, kayitlar: urunler(1, 3) }, 1, 10))).toBeNull()
  })

  it('ağaç + kategorisiz ürünler yan yana; sunucu sayfalı, toplam uçtan; son sayfada Sonraki kapalı', async () => {
    const s = sunucu(kategorisiz23)
    renderApp('/ayarlar/tanim/kategori')
    expect(await screen.findByRole('table', { name: 'Kategori ağacı' })).toBeTruthy()
    const bolme = await screen.findByTestId('kategorisiz-bolme')
    expect(await within(bolme).findByTestId('kategorisiz-aralik')).toHaveTextContent('1–10 / 23 ürün')
    expect(within(bolme).getByTestId('kategorisiz-toplam')).toHaveTextContent('23 ürün')
    expect(s.calls.find((c) => c.path === '/api/categories/kategorisiz')?.search).toBe('?sayfa=1&boyut=10')
    const tablo = within(bolme).getByRole('grid', { name: 'Kategorisiz ürünler' })
    expect(within(tablo).getAllByRole('checkbox', { name: 'Satırı seç' })).toHaveLength(10) // sayfa boyu kadar satır
    expect(within(tablo).getByText('veri yok')).toBeTruthy() // harcaması bilinmeyen ürün: 0 değil
    expect(within(bolme).getByRole('button', { name: 'Önceki' })).toBeDisabled()
    fireEvent.click(within(bolme).getByRole('button', { name: 'Sonraki' }))
    expect(await within(bolme).findByText('11–20 / 23 ürün')).toBeTruthy()
    fireEvent.click(within(bolme).getByRole('button', { name: 'Sonraki' }))
    expect(await within(bolme).findByText('21–23 / 23 ürün')).toBeTruthy()
    expect(s.calls.some((c) => c.path === '/api/categories/kategorisiz' && c.search === '?sayfa=3&boyut=10')).toBe(true)
    expect(within(bolme).getByRole('button', { name: 'Sonraki' })).toBeDisabled()
  })

  it('seçilen ürünler mevcut Kategori ata penceresiyle atanır', async () => {
    sunucu(kategorisiz23)
    renderApp('/ayarlar/tanim/kategori')
    const bolme = await screen.findByTestId('kategorisiz-bolme')
    const grid = await within(bolme).findByRole('grid', { name: 'Kategorisiz ürünler' })
    const kutular = within(grid).getAllByRole('checkbox', { name: 'Satırı seç' })
    fireEvent.click(kutular[1]!)
    fireEvent.click(kutular[2]!)
    expect(within(bolme).getByText('2 seçili')).toBeTruthy()
    fireEvent.click(within(bolme).getByTestId('kategorisiz-ata'))
    expect(await screen.findByRole('dialog', { name: 'Kategori ata' })).toBeTruthy()
  })

  it('toplam 0 → dürüst boş durum; uç yok (404) → "veri yok", 0 yazılmaz', async () => {
    sunucu((url) => (url.pathname === '/api/categories/kategorisiz' ? { status: 200, body: { toplam: 0, sayfa: 1, boyut: 10, kayitlar: [] } } : undefined))
    const { unmount } = renderApp('/ayarlar/tanim/kategori')
    expect(await screen.findByText('Kategorisiz ürün yok')).toBeTruthy()
    expect(screen.getByTestId('kategorisiz-toplam')).toHaveTextContent('0 ürün')
    unmount()
    vi.unstubAllGlobals()
    sunucu() // kategorisiz ucu yok → 404
    renderApp('/ayarlar/tanim/kategori')
    const bolme = await screen.findByTestId('kategorisiz-bolme')
    expect(await within(bolme).findByText('Kategorisiz ürün listesi alınamadı · veri yok')).toBeTruthy()
    expect(within(bolme).getByTestId('kategorisiz-toplam')).toHaveTextContent('veri yok')
    expect(within(bolme).queryByText(/^0/)).toBeNull()
  })
})

describe('M38 Tanımlar · Kategoriler toplamsız yanıt', () => {
  it('uç 200 ama toplam yok → "veri yok", "0 ürün" ya da "Kategorisiz ürün yok" DEĞİL', async () => {
    sunucu((url) => (url.pathname === '/api/categories/kategorisiz' ? { status: 200, body: { sayfa: 1, boyut: 10, kayitlar: [] } } : undefined))
    renderApp('/ayarlar/tanim/kategori')
    const bolme = await screen.findByTestId('kategorisiz-bolme')
    expect(await within(bolme).findByText('Kategorisiz ürün listesi alınamadı · veri yok')).toBeTruthy()
    expect(within(bolme).getByTestId('kategorisiz-toplam')).toHaveTextContent('veri yok')
    expect(within(bolme).queryByText('Kategorisiz ürün yok')).toBeNull()
  })
})

describe('M38 Tanımlar · çerçeve altında eski bölüm başlığı yok', () => {
  it.each([
    ['/ayarlar/tanim/sozluk', 'Kod sözlüğü'],
    ['/ayarlar/tanim/birim', 'Birim eşleme'],
    ['/ayarlar/tanim/kisi', 'Kişi eşleme'],
    ['/ayarlar/tanim/kategori', 'Kategoriler'],
  ])('%s → "%s" yalnız çerçeve h1', async (yol, ad) => {
    sunucu((url) => (url.pathname === '/api/settings/birim-esleme' ? { status: 200, body: { birimler: [], eslemeler: [], oneriler: [] } } : undefined))
    renderApp(yol)
    expect(await screen.findByRole('heading', { name: ad, level: 1 })).toBeTruthy()
    await waitFor(() => expect(screen.queryByText(/yükleniyor/i)).toBeNull())
    expect(screen.getAllByRole('heading', { name: ad })).toHaveLength(1)
  })
})

// ── TEK YER detektörü (Mesaj 38 kararı 5): ad birleştirme yalnız Veri düzeltme, koda ad verme yalnız Kod sözlüğü ──
const SRC = resolve(__dirname, '..')
const AYARLAR = join(SRC, 'pages', 'ayarlar')
function dosyalar(kok: string): string[] {
  return readdirSync(kok).flatMap((a) => {
    const t = join(kok, a)
    return statSync(t).isDirectory() ? dosyalar(t) : /\.(tsx?|ts)$/.test(a) ? [t] : []
  })
}
const goreli = (f: string) => relative(SRC, f).split(sep).join('/')

describe('M38 Tanımlar · tek yer detektörü', () => {
  it('"Olası tekrarlar" metni Ayarlar\'da yalnız pages/ayarlar/bakim/ altında', () => {
    const ihlal = dosyalar(AYARLAR)
      .filter((f) => /Olası tekrar/i.test(readFileSync(f, 'utf8')))
      .map(goreli)
      .filter((f) => !f.startsWith('pages/ayarlar/bakim/'))
    expect(ihlal).toEqual([])
  })

  it('ad birleştirme uçları (POST kisi-esleme + geri-al) Ayarlar\'da yalnız bakim/ altında', () => {
    const ihlal = dosyalar(AYARLAR)
      .filter((f) => /kisi-esleme\/\{grup_id\}\/geri-al|esleme-oneri/.test(readFileSync(f, 'utf8')))
      .map(goreli)
      .filter((f) => !f.startsWith('pages/ayarlar/bakim/'))
    expect(ihlal).toEqual([])
  })

  it('kullanıcı koduna ad verme ucu (POST …/kisi-esleme/kod) ekran kodunda yalnız tanim/ altında', () => {
    const ihlal = dosyalar(join(SRC, 'pages'))
      .filter((f) => readFileSync(f, 'utf8').includes('/api/ekip/kisi-esleme/kod'))
      .map(goreli)
      .filter((f) => !f.startsWith('pages/ayarlar/tanim/'))
    expect(ihlal).toEqual([])
  })

  it('KisiEsleme.tsx: sekme yok, ekip eşikleri bileşeni tanımlanmaz (yalnız geçici köprü)', () => {
    const src = readFileSync(join(AYARLAR, 'KisiEsleme.tsx'), 'utf8')
    expect(src).not.toMatch(/<Tabs|Olası tekrar|Kullanıcı kodları|function EkipEsikleriBolumu|function Tekrarlar/)
  })
})
