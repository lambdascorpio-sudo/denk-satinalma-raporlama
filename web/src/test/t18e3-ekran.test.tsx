/// <reference types="node" />
/**
 * Tur 18E3 — ekran hataları (uydurma fixture):
 * Ş15 Bulgular eylemi sonrası diyalog kapanır, liste/sekme/çekmece HEMEN güncel (liste tazelemesi beklenmez) ·
 * B1 "Zamanında ve tam teslim" yüzde biçimi · görünen değer eşitse en iyi/en kötü işareti yok ·
 * B3 üst çubuk sığmazsa dar gezinme (ölçüm) · sipariş listesinde talep tarihi / talep eden sütunu ·
 * en yeni yedek geri yüklenir · DropZone görünür odak halkası.
 */
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler } from './harness'
import { hucreCevir, satirHucreleri, type KHucre } from '../pages/secim/veri'
import { bulguDurumunuYaz } from '../pages/BulgularPage'

const kok = dirname(fileURLToPath(import.meta.url))
const css = (ad: string) => readFileSync(resolve(kok, `../ui/${ad}`), 'utf8')

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

// ── Ş15 ─────────────────────────────────────────────────────────────────────────────────────────────

const bos = { sutunlar: ['A', 'B', 'C'], satirlar: [], toplam: 0 }
const madde = (kural: string, ek: Record<string, unknown>) => ({
  kural,
  alan: 'Fiyat',
  baslik: `Başlık ${kural}`,
  olcu: 'fırsat',
  grup: 'firsat',
  hedef: '/analizler/fiyat',
  hedef_ad: 'Fiyat',
  hesap: 'bulgu',
  neden: null,
  sayi: 3,
  birim: 'kalem',
  alt: 'alt metin',
  tutar_try: 1_000,
  kur_yok: 0,
  haric: [],
  tanim: 'tanım',
  not: null,
  kanit: bos,
  durum: 'acik',
  atanan: null,
  kapanis_nedeni: null,
  ...ek,
})
const BULGULAR = {
  items: [madde('uyd-pahali', { tutar_try: 9_000 }), madde('uyd-ikinci', { tutar_try: 5_000 })],
  sayac: { acik: 2, bana_atanan: 0, isaretli: 0, kapatilan: 0 },
  kapsam: { year: null, company_id: null, f: [] },
  basis: {
    sira: 'TRY büyükten küçüğe',
    erp: "ERP'ye hiçbir şey yazılmaz.",
    nedenler: { beklenen: 'beklenen (kur, sözleşme)', veri_hatasi: 'veri hatası', incelendi_islem_yok: 'incelendi, işlem yok' },
    yazabilir: true,
  },
}

describe('Ş15 Bulgular eylemi', () => {
  it('Kapat: diyalog POST sonrası kapanır; liste tazelemesi BİTMEDEN sekme sayısı, satır ve çekmece güncel', async () => {
    let postOldu = false
    let bekleyenGet = 0
    const h: Handler = (url, init) => {
      switch (url.pathname) {
        case '/api/auth/me':
          return { status: 200, body: ADMIN }
        case '/api/analytics/companies':
          return { status: 200, body: COMPANIES }
        case '/api/bulgular/':
          return { status: 200, body: BULGULAR }
        case '/api/bulgular/gecmis':
          return { status: 200, body: { rows: [] } }
        case '/api/bulgular/eylem':
          postOldu = true
          return init.method === 'POST'
            ? { status: 200, body: { ok: true, kural: 'uyd-pahali', durum: 'kapatildi', atanan_id: null, neden: 'veri_hatasi' } }
            : undefined
      }
      return undefined
    }
    const { fetchMock } = mockServer(h)
    // sunucu durum yazımından sonra bulguları yeniden hesaplar (demo verisinde ~7 sn) → liste isteği CEVAPSIZ kalır
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init: RequestInit = {}) => {
      const u = new URL(String(input), 'http://localhost')
      if (postOldu && u.pathname === '/api/bulgular/' && (init.method ?? 'GET') === 'GET') {
        bekleyenGet++
        return new Promise<Response>(() => {})
      }
      return fetchMock(input, init)
    })
    renderApp('/bulgular?bulgu=uyd-pahali')
    const cek = await screen.findByRole('dialog', { name: /Başlık uyd-pahali/ })
    expect(screen.getByRole('tab', { name: /Fazla ödeme/ })).toHaveTextContent('2 bulgu')
    fireEvent.click(within(cek).getByRole('button', { name: 'Kapat' }))
    const dlg = await screen.findByRole('dialog', { name: 'Bulguyu kapat' })
    fireEvent.change(within(dlg).getByLabelText('Kapatma nedeni'), { target: { value: 'veri_hatasi' } })
    fireEvent.click(within(dlg).getAllByRole('button', { name: 'Kapat' }).at(-1)!)
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Bulguyu kapat' })).toBeNull())
    await waitFor(() => expect(screen.getByRole('tab', { name: /Fazla ödeme/ })).toHaveTextContent('1 bulgu'))
    // çekmece: kapatılan bulgu → "Yeniden aç"; ikinci basış yolu (Kapat) yok
    expect(within(cek).getByRole('button', { name: 'Yeniden aç' })).toBeInTheDocument()
    expect(within(cek).queryByRole('button', { name: 'Kapat' })).toBeNull()
    expect(within(cek).getByTestId('bulgu-eylem-sonuc')).toHaveTextContent('Bulgu kapatıldı.')
    // tazeleme istendi (arkada sürer) ama beklenmedi
    await waitFor(() => expect(bekleyenGet).toBeGreaterThan(0))
  })

  it('bulguDurumunuYaz: yalnız ilgili kural değişir; bilinmeyen gövde aynen döner', () => {
    const yeni = bulguDurumunuYaz(BULGULAR, 'uyd-pahali', { durum: 'kapatildi', kapanisNedeni: 'beklenen' }) as typeof BULGULAR
    expect(yeni.items[0]).toMatchObject({ durum: 'kapatildi', kapanis_nedeni: 'beklenen' })
    expect(yeni.items[1]).toBe(BULGULAR.items[1])
    expect(BULGULAR.items[0]!.durum).toBe('acik')
    const atandi = bulguDurumunuYaz(BULGULAR, 'uyd-ikinci', { durum: 'acik', atanan: { id: 9, ad: 'murat' } }) as typeof BULGULAR
    expect(atandi.items[1]).toMatchObject({ atanan: { id: 9, ad: 'murat' }, kapanis_nedeni: null })
    expect(bulguDurumunuYaz(null, 'x', { durum: 'acik' })).toBeNull()
    expect(bulguDurumunuYaz({ a: 1 }, 'x', { durum: 'acik' })).toEqual({ a: 1 })
  })
})

// ── B1 + görünen değer işaret kuralı ────────────────────────────────────────────────────────────────

const hc = (deger: unknown, isaret: string, ek: Record<string, unknown> = {}): KHucre => ({
  deger,
  dayanak: '10 kalemden',
  isaret: isaret === 'en_iyi' ? 'best' : isaret === 'en_kotu' ? 'worst' : isaret === 'en_buyuk_firsat' ? 'opportunity' : '',
  not: null,
  ek,
})

describe('Karşılaştır biçim ve işaret', () => {
  it('B1: "Zamanında ve tam teslim" yüzde, 1 ondalık — "Tam teslim" ile aynı biçim', () => {
    expect(hucreCevir('zamaninda', hc(81.82, 'en_iyi')).value).toBe('%81,8')
    expect(hucreCevir('otif', hc(89.04, '')).value).toBe('%89,0')
  })

  it('görünen değer eşitse en iyi / en kötü işareti yok (%89,04 ↔ %88,96 → ikisi de %89,0)', () => {
    expect(satirHucreleri('otif', [hc(89.04, 'en_iyi'), hc(88.96, 'en_kotu')]).map((c) => c.mark)).toEqual(['', ''])
    // görünür fark varsa işaret aynen
    expect(satirHucreleri('otif', [hc(90, 'en_iyi'), hc(80, 'en_kotu')]).map((c) => c.mark)).toEqual(['best', 'worst'])
    // aynı görünen değerli işaretsiz hücre aynı işareti alır; değersiz hücre almaz
    const uc = satirHucreleri('otif', [hc(90.02, 'en_iyi'), hc(89.98, ''), hc(70, 'en_kotu'), hc(null, '')])
    expect(uc.map((c) => c.mark)).toEqual(['best', 'best', 'worst', undefined])
    // fırsat işareti de aynı kuralla
    expect(satirHucreleri('tasarruf', [hc(50, 'en_buyuk_firsat', { para_birimi: 'TL' }), hc(50.001, '', { para_birimi: 'TL' })]).map((c) => c.mark)).toEqual(['opportunity', 'opportunity'])
  })
})

// ── B3 üst çubuk sığma ölçümü ───────────────────────────────────────────────────────────────────────

describe('B3 üst çubuk', () => {
  function olcuSahte(tasar: boolean) {
    // jsdom yerleşim yapmaz: çubuk sonu düz hâlde 700 px ister, 600 px'e sığar; dar hâlde 500 px ister
    vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockImplementation(function (this: HTMLElement) {
      if (!this.classList.contains('dui-topbar__end')) return 0
      return tasar && !this.closest('.dui-topbar')?.classList.contains('dui-topbar--sik') ? 700 : 500
    })
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(function (this: HTMLElement) {
      return this.classList.contains('dui-topbar__end') ? 600 : 0
    })
  }
  const h: Handler = (url) => {
    if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
    if (url.pathname === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (url.pathname === '/api/analytics/kpis') return { status: 200, body: KPIS }
    return undefined
  }

  it('bir öğe kutusundan taşıyorsa çubuk dar gezinmeye döner (dui-topbar--sik)', async () => {
    olcuSahte(true)
    mockServer(h)
    const { container } = renderApp('/siparisler')
    await waitFor(() => expect(container.querySelector('.dui-topbar')).toHaveClass('dui-topbar--sik'))
  })

  it('sığıyorsa düz gezinme kalır', async () => {
    olcuSahte(false)
    mockServer(h)
    const { container } = renderApp('/siparisler')
    await waitFor(() => expect(container.querySelector('.dui-topbar__end')).not.toBeNull())
    expect(container.querySelector('.dui-topbar')).not.toHaveClass('dui-topbar--sik')
  })

  // Tur 37-M: 1280–1439'da (etkin grup açık) da sığmazsa ikinci kademe — etkin grup da düğmeye döner. 37-J'de yönetici
  // oturumundaki fazladan "Yönetici" grubu /analizler @1280'de kullanıcı menüsünü sağdan 7 px taşırıyordu.
  it('dar hâl de sığmazsa ikinci kademe (dui-topbar--dar)', async () => {
    vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockImplementation(function (this: HTMLElement) {
      if (!this.classList.contains('dui-topbar__end')) return 0
      const bar = this.closest('.dui-topbar')
      return bar?.classList.contains('dui-topbar--dar') ? 500 : bar?.classList.contains('dui-topbar--sik') ? 650 : 700
    })
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(function (this: HTMLElement) {
      return this.classList.contains('dui-topbar__end') ? 600 : 0
    })
    mockServer(h)
    const { container } = renderApp('/siparisler')
    await waitFor(() => expect(container.querySelector('.dui-topbar')).toHaveClass('dui-topbar--dar'))
  })

  it('tek kademe yetiyorsa ikinci kademe konmaz', async () => {
    olcuSahte(true)
    mockServer(h)
    const { container } = renderApp('/siparisler')
    await waitFor(() => expect(container.querySelector('.dui-topbar')).toHaveClass('dui-topbar--sik'))
    expect(container.querySelector('.dui-topbar')).not.toHaveClass('dui-topbar--dar')
  })

  it('CSS: ikinci kademe ≥1280 her grubu (etkin dahil) düğme yapar', () => {
    const ui = css('ui.css')
    const blok = ui.slice(ui.indexOf('.dui-topbar--dar {'))
    expect(blok).toMatch(/\.dui-topbar--dar \.dui-navgroup--on \.dui-navgroup__inline\s*{\s*display:\s*none/)
    expect(blok).toMatch(/\.dui-topbar--dar \.dui-navgroup--on \.dui-navgroup__btn\s*{\s*display:\s*flex/)
  })

  it('CSS: ≥1440 dar hâl grup düğmelerini gösterir, açık öğeleri yalnız etkin grupta açar', () => {
    const ui = css('ui.css')
    const blok = ui.slice(ui.indexOf('.dui-topbar--sik {'), ui.indexOf('@media (min-width: 1280px) and (max-width: 1439px)'))
    expect(blok).toMatch(/\.dui-topbar--sik \.dui-navgroup__inline\s*{\s*display:\s*none/)
    expect(blok).toMatch(/\.dui-topbar--sik \.dui-navgroup__btn\s*{\s*display:\s*flex/)
    expect(blok).toMatch(/\.dui-topbar--sik \.dui-navgroup--on \.dui-navgroup__inline\s*{\s*display:\s*flex/)
  })
})

// ── Sipariş listesi talep sütunları ─────────────────────────────────────────────────────────────────

describe('Sipariş listesi', () => {
  it('talep tarihi ve talep eden sütunu (türetilmiş değer; yoksa "veri yok"); tablet/telefonda gizlenebilir', async () => {
    const satir = (id: number, o: Record<string, unknown>) => ({
      id,
      order_no: `UYD-${id}`,
      supplier_name: `Uyd Tedarik ${id}`,
      company_code: '01',
      approval_date: '2026-09-10',
      total_excl_tax: 100,
      currency: 'TL',
      item_count: 1,
      delivery_statuses: 'OK',
      invoice_statuses: 'OK',
      ...o,
    })
    const data = [satir(1, { request_date: '2026-09-08', requestor: 'Uyd Kişi' }), satir(2, { request_date: null, requestor: null })]
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/analytics/companies') return { status: 200, body: COMPANIES }
      if (url.pathname === '/api/orders/') return { status: 200, body: { total: 2, page: 1, page_size: 500, data, basis: { suzgecler: {} } } }
      return undefined
    })
    renderApp('/siparisler')
    const grid = await screen.findByRole('grid', { name: 'Sipariş listesi' })
    await within(grid).findByText('UYD-1')
    const baslik = within(grid).getByRole('columnheader', { name: 'Talep tarihi' })
    expect(within(grid).getByRole('columnheader', { name: 'Talep eden' })).toBeInTheDocument()
    expect(within(grid).getByText('08.09.2026')).toBeInTheDocument()
    expect(within(grid).getByText('Uyd Kişi')).toBeInTheDocument()
    const ikinci = within(grid).getByText('UYD-2').closest('[role="row"]') as HTMLElement
    expect(within(ikinci).getAllByText('veri yok').length).toBeGreaterThanOrEqual(2)
    expect(baslik.className).toContain('dui-table__cell--p3')
  })
})

// ── Yedekler: en yeni de geri yüklenir ──────────────────────────────────────────────────────────────

describe('Yedekler', () => {
  it('en yeni yedek "en yeni" etiketiyle GERİ YÜKLENİR; silinemez (sil düğmesi yok)', async () => {
    const YEDEKLER = [
      { name: 'procurement-20260930-120001-elle.db', created_at: '2026-09-30T12:00:01', reason: 'elle', size: 2048, bagli_yuklemeler: [] },
      { name: 'procurement-20260930-120000-ice-aktarma-orders.db', created_at: '2026-09-30T12:00:00', reason: 'ice-aktarma-orders', size: 1024, bagli_yuklemeler: [] },
    ]
    const { calls } = mockServer((url, init) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/analytics/companies') return { status: 200, body: COMPANIES }
      if (url.pathname === '/api/settings/backups') return { status: 200, body: YEDEKLER }
      if (url.pathname.endsWith('/restore') && init.method === 'POST') return { status: 200, body: { ok: true } }
      return undefined
    })
    renderApp('/ayarlar?bolum=yedekler')
    const table = await screen.findByRole('grid', { name: 'Yedekler' })
    const enYeni = (await within(table).findByText('procurement-20260930-120001-elle.db')).closest('[role="row"]') as HTMLElement
    expect(within(enYeni).getByText('en yeni')).toBeInTheDocument()
    expect(within(enYeni).queryByRole('button', { name: /sil$/ })).toBeNull()
    // Tur 61-E1: Eylem sütunu "en yeni" + Geri yükle + sil'i tek satırda taşır (≥ 220 px) — dar sütunda sarıp alttaki
    // satırın üstüne taşıyor, sil düğmesi tıklanamıyordu
    const sablon = enYeni.style.getPropertyValue('--dui-tpl-d').trim().split(/\s+(?![^(]*\))/)
    expect(parseInt(sablon[sablon.length - 1] ?? '', 10)).toBeGreaterThanOrEqual(220)
    fireEvent.click(within(enYeni).getByRole('button', { name: 'Geri yükle' }))
    // Tur 53 P3 (BİLEREK değişti): diyalog yerine tehlike bölgesi — "anladım" + yedeğin adı
    const dlg = await screen.findByTestId('yedek-geri-yukle')
    fireEvent.click(within(dlg).getByRole('checkbox'))
    fireEvent.change(within(dlg).getByRole('textbox'), { target: { value: 'procurement-20260930-120001-elle.db' } })
    fireEvent.click(within(dlg).getByRole('button', { name: 'Yedeğe dön' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path.includes('procurement-20260930-120001-elle.db'))).toBe(true))
  })
})

// ── DropZone odak halkası ───────────────────────────────────────────────────────────────────────────

describe('DropZone', () => {
  it('görünmez dosya girdisi klavyeyle odaklanınca bırakma alanında odak halkası (genel odak halkası belirteci)', () => {
    const forms = css('forms.css')
    const kural = forms.match(/\.dui-drop:has\(input:focus-visible\)\s*{([^}]*)}/)?.[1] ?? ''
    expect(kural).toMatch(/outline:\s*2px solid var\(--dui-color-accent\)/)
    // genel odak halkası belirteci (ui.css :focus-visible) ile aynı
    expect(css('ui.css')).toMatch(/:focus-visible\s*{\s*outline:\s*2px solid var\(--dui-color-accent\);\s*outline-offset:\s*2px/)
  })
})
