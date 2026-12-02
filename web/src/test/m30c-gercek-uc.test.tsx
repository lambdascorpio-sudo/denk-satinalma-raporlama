/**
 * Mesaj 30 (C — web gerçek uçlara): B'nin sahte sözleşmesi ile A'nın gerçek yanıtı arasındaki farklar + Talepler listesi.
 * Gerçek biçim: app/services/tablo_filtre.py (katalog `suzgec_anahtari`, `siralama=<anahtar>:asc|desc`, Excel `sutunlar`
 * yalnız katalog anahtarı), app/routers/talepler.py (`tablo_ozet.toplam_try=null` + `ort_bekleme_gun`).
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { parseKatalog, type Katalog } from '../ui/tabloKurali'
import { katmanKonumu, tabloOzetToplami } from '../ui/TabloFiltre'
import { excelSutunlari, sunucuSiralamasi, terfiAlani } from '../pages/satinalma/tabloFiltreBag'
import { parseSiparisSort } from '../pages/SiparislerPage'
import { parseTalepPage, talepOzetMetni } from '../pages/TaleplerPage'
import { NAV } from '../nav'
import { YOL_EKRAN } from '../auth/yetki'

const s = (anahtar: string, o: Partial<Record<string, unknown>> = {}) => ({
  anahtar,
  ad: anahtar.toUpperCase(),
  grup: 'siparis',
  tur: 'metin',
  varsayilan_gorunur: true,
  filtrelenir: true,
  siralanir: false,
  veri_yok: false,
  suzgec_anahtari: null,
  ...o,
})
const KATALOG_HAM = {
  tablo: 'kalemler',
  gruplar: [{ anahtar: 'siparis', ad: 'Sipariş' }],
  sutunlar: [s('order_no'), s('order_type', { suzgec_anahtari: 'evrak_tipi' }), s('amount_try', { tur: 'para', siralanir: true }), s('alan:proje', { suzgec_anahtari: 'alan:proje' })],
}

describe('sözleşme farkları (gerçek uç biçimi)', () => {
  it('katalog suzgec_anahtari okunur; terfi alanı ona göre (std sütun da terfi eder)', () => {
    const k = parseKatalog(KATALOG_HAM)!
    expect(k.sutunlar.find((x) => x.anahtar === 'order_type')?.suzgecAnahtari).toBe('evrak_tipi')
    expect(terfiAlani(k.sutunlar.find((x) => x.anahtar === 'order_type'))).toBe('evrak_tipi')
    expect(terfiAlani(k.sutunlar.find((x) => x.anahtar === 'alan:proje'))).toBe('alan:proje')
    expect(terfiAlani(k.sutunlar.find((x) => x.anahtar === 'order_no'))).toBeNull()
    expect(terfiAlani(undefined)).toBeNull()
  })
  it('katalog sütununa göre sıralama `siralama=<anahtar>:<yön>` — yalnız siralanir sütunda', () => {
    const k = parseKatalog(KATALOG_HAM)!
    expect(sunucuSiralamasi(k, { key: 'amount_try', dir: 'asc' })).toBe('amount_try:asc')
    expect(sunucuSiralamasi(k, { key: 'order_no', dir: 'asc' })).toBeUndefined()
    expect(sunucuSiralamasi(k, { key: 'yerel_sapma', dir: 'desc' })).toBeUndefined()
    expect(sunucuSiralamasi(k, null)).toBeUndefined()
    expect(sunucuSiralamasi(null, { key: 'amount_try', dir: 'asc' })).toBeUndefined()
  })
  it('Excel sütunları yalnız SUNUCU kataloğundaki anahtarlar (yerel hesaplanan sütun 400 döndürmesin)', () => {
    const k = parseKatalog(KATALOG_HAM) as Katalog
    expect(excelSutunlari(['order_no', 'yerel_sonalim', 'alan:proje'], k)).toBe('order_no,alan:proje')
    expect(excelSutunlari(['yerel_sonalim'], k)).toBeUndefined()
    expect(excelSutunlari([], null)).toBeUndefined()
  })
  it('sonuç satırı toplamı: tablonun kendi metni (talepte tutar yok) TL toplamının yerine geçer', () => {
    expect(tabloOzetToplami({ satir: 1, toplamSatir: 2, toplamTry: null, kural: null, n: 0, toplamMetni: 'tutar yok: talepte fiyat yok' })).toBe('tutar yok: talepte fiyat yok')
    expect(tabloOzetToplami({ satir: 1, toplamSatir: 2, toplamTry: null, kural: null, n: 0 })).toBe('toplam veri yok')
  })
  it('filtre penceresi ekranda kalır: alta sığmazsa yukarı kayar, yüksekliği ekranın altında biter (1280×900)', () => {
    const k = katmanKonumu({ x: 600, y: 700 }, 320, 1280, 900)
    expect(k.top + k.maxHeight).toBeLessThanOrEqual(892)
    expect(k.top).toBeLessThan(700)
    const u = katmanKonumu({ x: 1200, y: 200 }, 320, 1280, 900)
    expect(u).toEqual({ left: 952, top: 200, width: 320, maxHeight: 560 })
  })
  it('Siparişler sıralaması adreste katalog anahtarıyla da durur; bozuk değer varsayılana döner', () => {
    expect(parseSiparisSort('total_try:asc')).toEqual({ key: 'total_try', dir: 'asc' })
    expect(parseSiparisSort('alan:proje:desc')).toEqual({ key: 'alan:proje', dir: 'desc' })
    expect(parseSiparisSort('siparis:asc')).toEqual({ key: 'siparis', dir: 'asc' })
    expect(parseSiparisSort('x;y:asc')).toEqual({ key: 'tarih', dir: 'desc' })
    expect(parseSiparisSort(null)).toEqual({ key: 'tarih', dir: 'desc' })
  })
})

// ── Talepler ─────────────────────────────────────────────────────────────────────────────────────────────
const TALEP_KATALOG = {
  tablo: 'talepler',
  gruplar: [
    { anahtar: 'bag', ad: 'Bağ' },
    { anahtar: 'hesaplanan', ad: 'Hesaplanan' },
  ],
  sutunlar: [
    s('talep_no', { grup: 'bag', siralanir: true }),
    s('talep_tarihi', { grup: 'bag', tur: 'tarih', siralanir: true }),
    s('durum', { grup: 'hesaplanan', tur: 'durum', siralanir: true }),
    s('siparis_no', { grup: 'bag', siralanir: true }),
    s('bekleme_gun', { grup: 'hesaplanan', tur: 'sayi', siralanir: true }),
  ],
}
const TALEP = (id: number, kalem: number, durum: string, siparis: string | null) => ({
  id,
  kalem_id: kalem,
  talep_no: `T-${id}`,
  talep_tarihi: '2024-08-14',
  durum,
  siparis_no: siparis,
  siparis_id: siparis ? 77 : null,
  bekleme_gun: 139,
})
const TALEP_YANIT = {
  total: 2,
  page: 1,
  page_size: 200,
  data: [TALEP(5, 50, 'bekliyor', null), TALEP(6, 60, 'siparise_dondu', 'S-1')],
  tablo_ozet: { satir: 214, toplam_satir: 4870, toplam_try: null, kural: 'satır = tablo filtresi uygulanmış', n: 214, ort_bekleme_gun: 64.2, bekleme_n: 200 },
  basis: { kural: 'talep kalemi başına bir satır' },
}

describe('Talepler liste sayfası', () => {
  // Tur 47-O: ekran kapısı kendi anahtarı `talepler` (karar 2026-10-12 "tüm sayfalar kullanıcı bazlı" karar 12'yi ezer)
  it('menüde Kayıtlar grubunda Siparişler’in önünde; ekran kapısı = talepler ekranı (ESLEME)', () => {
    const i = NAV.findIndex((n) => n.path === 'talepler')
    expect(i).toBeGreaterThanOrEqual(0)
    expect(NAV[i]!.group).toBe('kayitlar')
    expect(NAV[i + 1]!.path).toBe('siparisler')
    expect(YOL_EKRAN.talepler).toBe('talepler')
  })
  it('yanıt ayrıştırma: satır anahtarı kalem, çekmece talep kimliği; özet ortalama bekleme taşır', () => {
    const p = parseTalepPage(TALEP_YANIT)
    expect(p.total).toBe(2)
    expect(p.rows.map((r) => [r.key, r.talepId])).toEqual([
      ['50', 5],
      ['60', 6],
    ])
    expect(p.rows[0]!.ham.talep_no).toBe('T-5')
    expect(p.tabloOzet?.toplamMetni).toBe(talepOzetMetni(64.2))
    expect(talepOzetMetni(64.2)).toBe('tutar yok: talepte fiyat yok · ort. bekleme 64,2 gün')
    expect(talepOzetMetni(null)).toBe('tutar yok: talepte fiyat yok · ort. bekleme veri yok')
  })
  it('adresteki tf liste ucuna gider; durum etiketi + bağlı sipariş yoksa "yok"; sonuç satırı', async () => {
    const h: Handler = (url) => {
      const p = url.pathname
      if (p === '/api/auth/me') return { status: 200, body: ADMIN }
      if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
      if (p === '/api/tablolar/talepler/sutunlar') return { status: 200, body: TALEP_KATALOG }
      if (p === '/api/talepler/') return { status: 200, body: TALEP_YANIT }
      if (p === '/api/views') return { status: 200, body: [] }
      return { status: 200, body: {} }
    }
    const { calls } = mockServer(h)
    renderApp('/talepler?tf=durum:in:bekliyor')
    const serit = await screen.findByRole('region', { name: 'Bu tablo' })
    expect(await within(serit).findByTestId('tablo-ozet')).toHaveTextContent('214 / 4.870 satır · tutar yok: talepte fiyat yok · ort. bekleme 64,2 gün')
    const grid = await screen.findByRole('grid', { name: 'Talepler' })
    expect(await within(grid).findByText('Bekliyor')).toBeInTheDocument()
    expect(within(grid).getByText('Siparişe döndü')).toBeInTheDocument()
    expect(within(grid).getByText('yok')).toBeInTheDocument()
    await waitFor(() => {
      // Tur 54: KPI "Bekliyor" sayımı aynı uca tek satırlık (page_size=1) ikinci istek atar — liste isteği ayrı süzülür
      const l = calls.filter((c) => c.path === '/api/talepler/' && new URLSearchParams(c.search).get('page_size') !== '1')
      expect(new URLSearchParams(l.at(-1)!.search).getAll('tf')).toEqual(['durum:in:bekliyor'])
    })
  })
})

// ── Siparişler › Sipariş sekmesi gerçek katalogla ────────────────────────────────────────────────────────
describe('Siparişler › Sipariş — tablo filtresi', () => {
  it('tf yalnız liste isteğine (+ Excel) gider; KPI/sayaç istekleri tabloya göre daralmaz', async () => {
    const h: Handler = (url) => {
      const p = url.pathname
      if (p === '/api/auth/me') return { status: 200, body: ADMIN }
      if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
      if (p === '/api/tablolar/siparisler/sutunlar')
        return { status: 200, body: { ...KATALOG_HAM, tablo: 'siparisler', sutunlar: [s('order_no', { siralanir: true }), s('total_try', { tur: 'para', siralanir: true })] } }
      if (p === '/api/orders/')
        return {
          status: 200,
          body: { total: 1, data: [{ id: 1, order_no: 'S-1', total_try: 150 }], basis: {}, tablo_ozet: { satir: 1, toplam_satir: 9, toplam_try: 150, kural: 'k', n: 1 } },
        }
      if (p === '/api/views') return { status: 200, body: [] }
      return { status: 200, body: {} }
    }
    const { calls } = mockServer(h)
    renderApp('/siparisler?tf=total_try:gt:100')
    const serit = await screen.findByRole('region', { name: 'Bu tablo' })
    expect(await within(serit).findByTestId('tablo-ozet')).toHaveTextContent('1 / 9 satır')
    await waitFor(() => {
      const liste = calls.filter((c) => c.path === '/api/orders/' && new URLSearchParams(c.search).get('page_size') === '500')
      expect(new URLSearchParams(liste.at(-1)!.search).getAll('tf')).toEqual(['total_try:gt:100'])
    })
    const sayac = calls.filter((c) => c.path === '/api/orders/' && new URLSearchParams(c.search).get('ozet') === 'true')
    expect(sayac.length).toBeGreaterThan(0)
    for (const c of sayac) expect(new URLSearchParams(c.search).getAll('tf')).toEqual([])
    expect(await screen.findByRole('grid', { name: 'Sipariş listesi' })).toHaveTextContent('S-1')
  })
})

describe('Sütun seçici — gizli serbest alanı açmak', () => {
  it('filtreli gizli sütun işaretlenince adrese ve tabloya girer', async () => {
    const kat = {
      tablo: 'kalemler',
      gruplar: [
        { anahtar: 'siparis', ad: 'Sipariş' },
        { anahtar: 'diger', ad: 'Diğer' },
      ],
      sutunlar: [s('order_no'), s('supplier_name'), s('alan:e2e_proje', { grup: 'diger', varsayilan_gorunur: false, kaynak_baslik: 'Proje Kodu', suzgec_anahtari: 'alan:e2e_proje' })].map((x) =>
        x.anahtar === 'alan:e2e_proje' ? { ...x, ad: 'Proje Kodu' } : x,
      ),
    }
    const h: Handler = (url) => {
      const p = url.pathname
      if (p === '/api/auth/me') return { status: 200, body: ADMIN }
      if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
      if (p === '/api/tablolar/kalemler/sutunlar') return { status: 200, body: kat }
      if (p === '/api/orders/items')
        return { status: 200, body: { total: 1, data: [{ item_id: 1, order_id: 2, order_no: 'S-1', 'alan:e2e_proje': 'PR-A' }], totals: { by_currency: [] }, basis: {}, tablo_ozet: { satir: 1, toplam_satir: 3, toplam_try: null, kural: 'k', n: 0 } } }
      if (p === '/api/views') return { status: 200, body: [] }
      return { status: 200, body: {} }
    }
    mockServer(h)
    renderApp('/siparisler?gorunum=kalem&tf=alan:e2e_proje:in:PR-A')
    const { fireEvent } = await import('@testing-library/react')
    fireEvent.click(await screen.findByRole('button', { name: 'Sütunlar' }))
    const pen = await screen.findByRole('dialog', { name: 'Sütunlar' })
    fireEvent.click(within(pen).getByRole('checkbox', { name: 'Proje Kodu' }))
    await waitFor(() => expect(screen.getByTestId('location').textContent).toContain('alan%3Ae2e_proje'))
    expect(within(pen).getByRole('checkbox', { name: 'Proje Kodu' })).toBeChecked()
  })
})
