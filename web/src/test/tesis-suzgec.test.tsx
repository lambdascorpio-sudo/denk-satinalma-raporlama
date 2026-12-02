/**
 * Tur 77 web ilk parça: tesis süzgeci (kapı, firma daralması, adres, API, görünüm) ve tesis sütunu (katalog tabloları,
 * hücre, kısmi notu, telefon satırı, Risk gecikmiş sekmesi). Sahte sunucu; veriler uydurma.
 */
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { acikKatalogKolonlari, acikKatalogu } from '../pages/acik/sutunlar'
import { telefonKartYerleri } from '../pages/SiparislerPage'
import { katalogKolonu, tesisKolonu, tesisMetni, TESIS_ATANMAMIS, TESIS_KISMI_NOTU } from '../pages/satinalma/tabloFiltreBag'
import { TesisNotu } from '../shell/SuzgecKapsami'
import { TESIS_BILINMEZ } from '../shell/SuzgecCubugu'
import { DataTable, type Column } from '../ui'
import { telefonSlotlari } from '../ui/DataTable'
import { CIP_EN_DAR, cipYerlesimi } from '../ui/FilterBar'
import { parseKatalog } from '../ui/tabloKurali'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'

const TESISLER = [
  { tesis_id: 11, company_id: 3, tesis: '01 / 02 - Üç Ana', item_count: 40 },
  { tesis_id: 12, company_id: 3, tesis: '01 / 03 - Üç Yan', item_count: 8 },
  { tesis_id: 21, company_id: 5, tesis: '02 / 01 - Beş Ana', item_count: 15 },
]

/** Kapı açık/kapalı süzgeç uçları; `ek` ekrana özel uçları verir. */
function sunucu(acik: boolean, ek?: Handler): Handler {
  return (url, init) => {
    const ozel = ek?.(url, init)
    if (ozel) return ozel
    const p = url.pathname
    if (p === '/api/analytics/tesisler') {
      const firma = url.searchParams.get('company_id')
      return {
        status: 200,
        body: {
          tesisler: acik ? TESISLER.filter((t) => !firma || String(t.company_id) === firma) : [],
          basis: { boyut_acik: acik },
        },
      }
    }
    if (p === '/api/filters/fields') {
      const alanlar = [{ field: 'evrak_tipi', label: 'Evrak tipi', count: 3 }]
      return { status: 200, body: { fields: acik ? [{ field: 'tesis', label: 'Tesis', count: 3 }, ...alanlar] : alanlar, hidden_empty: [] } }
    }
    if (p === '/api/views' && init.method === 'POST') return { status: 200, body: { id: 9 } }
    if (p === '/api/views') return { status: 200, body: [] }
    return happyHandler(url, init) ?? { status: 200, body: {} }
  }
}

const adres = () => new URL(screen.getByTestId('location').textContent ?? '', 'http://x')
const fler = () => adres().searchParams.getAll('f')

async function paneliAc(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: /^Süzgeç/ }))
  return screen.findByRole('dialog', { name: /Süzgeç ekle/ })
}

afterEach(() => vi.unstubAllGlobals())

describe('tesis çipi', () => {
  const DIZIN = resolve(dirname(fileURLToPath(import.meta.url)), '../ui')
  const kaldir = () => screen.findByRole('button', { name: 'Tesis süzgecini kaldır' })
  const kalemliSunucu = (acik: boolean) =>
    sunucu(acik, (url) =>
      url.pathname === '/api/filters/count'
        ? { status: 200, body: { base: 48, orders: 15, steps: [15], filters: [{ field: 'tesis', label: 'Tesis', level: 'kalem', valueLabels: [] }] } }
        : undefined,
    )

  it('seçili tesisin adı çipte yazılır, "kalem" rozeti yok; tam metin ipucunda', async () => {
    mockServer(kalemliSunucu(true))
    renderApp('/ozet?f=tesis:21')
    const cip = (await kaldir()).closest('.dui-dchip') as HTMLElement
    await within(cip).findByText('02 / 01 - Beş Ana')
    expect(within(cip).getByText('Tesis')).toHaveClass('dui-chip__label')
    expect(cip.querySelector('.dui-dchip__value')).toHaveTextContent('02 / 01 - Beş Ana')
    expect(cip.querySelector('.dui-dchip__badge')).toBeNull()
    expect(cip).toHaveAttribute('title', 'Tesis: 02 / 01 - Beş Ana')
  })

  it('görünür kümede olmayan tesis çipte yetkisiz metniyle yazılır', async () => {
    mockServer(kalemliSunucu(true))
    renderApp('/ozet?f=tesis:999')
    const cip = (await kaldir()).closest('.dui-dchip') as HTMLElement
    await within(cip).findByText(TESIS_BILINMEZ)
    expect(cip.querySelector('.dui-dchip__badge')).toBeNull()
  })

  it('CSS: rozet iri puntoyla değerin yerini yemez, çip tavanı uzun değeri taşır', () => {
    const facets = readFileSync(resolve(DIZIN, 'facets.css'), 'utf8')
    const rozet = /\.dui-dchip__badge \{([^}]*)\}/.exec(facets)?.[1] ?? ''
    expect(rozet).toContain('flex: none')
    expect(rozet).toContain('font-size: var(--dui-type-small)')
    const ui = readFileSync(resolve(DIZIN, 'ui.css'), 'utf8')
    expect(ui).toMatch(/\.dui-fbar \.dui-dchip \{[^}]*max-width: 400px/)
    expect(ui).toMatch(/\.dui-fbar__lead \{[^}]*gap: 6px/)
  })

  it('cipYerlesimi: tek uzun çip "+1"e düşmez, kalan yere daralır; sığan çipte hesap eskisi gibi', () => {
    const temel = { gap: 10, moreW: 40, tailW: 90, pinned: [false] }
    expect(cipYerlesimi({ ...temel, widths: [300], avail: 328 })).toEqual({ gizli: new Set(), daralan: { i: 0, px: 228 } })
    expect(cipYerlesimi({ ...temel, widths: [200], avail: 328 })).toEqual({ gizli: new Set(), daralan: null })
    // okunur çip sığmıyorsa eski davranış: "+N"
    expect(cipYerlesimi({ ...temel, widths: [300], avail: 90 + 10 + CIP_EN_DAR - 1 })).toEqual({ gizli: new Set([0]), daralan: null })
    // ikinci çip "+N"e girer, ilki "+N" yeri ayrılarak daralır: 328 - 40 - 90 - 2×10 = 178
    const iki = cipYerlesimi({ ...temel, pinned: [false, false], widths: [300, 100], avail: 328 })
    expect(iki).toEqual({ gizli: new Set([1]), daralan: { i: 0, px: 178 } })
    // ilk çip tam boyuyla sığıyorsa daralma yok, sığmayan "+N"de
    expect(cipYerlesimi({ ...temel, pinned: [false, false], widths: [150, 300], avail: 328 })).toEqual({ gizli: new Set([1]), daralan: null })
  })
})

describe('Siparişler telefon kartı', () => {
  type R = { ham: Record<string, unknown> }
  const k = (key: string, tur: Column<R>['tur'], ek?: Partial<Column<R>>): Column<R> => ({ key, header: key, tur, cell: (r) => String(r.ham[key] ?? 'veri yok'), ...ek })
  const YERLER = { title: ['supplier_name', 'order_no'], value: ['total_try', 'item_count'], meta: ['order_no', 'order_type'] }
  const SUTUNLAR = [k('order_no', 'kod'), k('order_type', 'durum'), k('item_count', 'sayi'), k('supplier_name', 'metin'), k('total_try', 'para'), tesisKolonu<R>((r) => r.ham.tesis), k('yerel_durum', 'durum', { phoneSlot: 'badge' })]

  it('tedarikçi başlık, TL tutar değer, numara ikincil; tesis alt satır, durum rozet; kalem sayısı ve tip kartta yok', () => {
    const y = telefonSlotlari(telefonKartYerleri(SUTUNLAR, YERLER))
    expect(Object.fromEntries(y)).toEqual({ supplier_name: 'title', total_try: 'value', order_no: 'meta', tesis: 'alt', yerel_durum: 'badge' })
  })

  it('gizlenen sütunun yerine sıradaki aday geçer; verilmiş yere dokunulmaz', () => {
    const gizli = SUTUNLAR.filter((c) => c.key !== 'supplier_name' && c.key !== 'total_try')
    const y = telefonSlotlari(telefonKartYerleri(gizli, YERLER))
    expect(y.get('order_no')).toBe('title')
    expect(y.get('item_count')).toBe('value')
    expect(y.get('order_type')).toBe('meta')
    expect(telefonKartYerleri(SUTUNLAR, YERLER).find((c) => c.key === 'yerel_durum')?.phoneSlot).toBe('badge')
  })

  it('TL birimi yalnız değer varken eklenir: boş tutar "veri yok TL" olmaz', () => {
    const tutar = telefonKartYerleri(SUTUNLAR, YERLER).find((c) => c.key === 'total_try')!
    const { container, rerender } = render(<div>{tutar.cell({ ham: { total_try: 1250 } })}</div>)
    expect(container).toHaveTextContent('1250 TL')
    rerender(<div>{tutar.cell({ ham: { total_try: null } })}</div>)
    expect(container.textContent).toBe('veri yok')
  })
})

describe('tesis süzgeci', () => {
  it('kapı kapalı: panelde tesis bölümü yok, adresteki tesis süzgeci düşer', async () => {
    const user = userEvent.setup()
    mockServer(sunucu(false))
    renderApp('/ozet?f=tesis:11')
    await screen.findByTestId('kpi-list')
    await waitFor(() => expect(fler()).toEqual([]))
    const panel = await paneliAc(user)
    await within(panel).findByRole('button', { name: /Tüm yıllar/ })
    expect(within(panel).queryByRole('button', { name: /Tüm tesisler/ })).toBeNull()
  })

  it('panel açılmadan ve tesis seçili değilken tesis listesi istenmez', async () => {
    const { calls } = mockServer(sunucu(true))
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    expect(calls.filter((c) => c.path === '/api/analytics/tesisler')).toEqual([])
  })

  it('firma seçiliyken liste o firmanın tesislerine daralır', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(sunucu(true))
    renderApp('/ozet?firma=3')
    await screen.findByTestId('kpi-list')
    const panel = await paneliAc(user)
    await user.click(await within(panel).findByRole('button', { name: /Tüm tesisler/ }))
    const secim = await screen.findByRole('dialog', { name: 'Tesis' })
    expect(within(secim).getByRole('radio', { name: /Üç Ana/ })).toBeInTheDocument()
    expect(within(secim).getByRole('radio', { name: /Üç Yan/ })).toBeInTheDocument()
    expect(within(secim).queryByRole('radio', { name: /Beş Ana/ })).toBeNull()
    const son = calls.filter((c) => c.path === '/api/analytics/tesisler').at(-1)!
    expect(new URLSearchParams(son.search).get('company_id')).toBe('3')
  })

  it('tesis seçimi f=tesis:<id> olarak adrese ve API isteğine gider', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(sunucu(true))
    renderApp('/ozet')
    await screen.findByTestId('kpi-list')
    const panel = await paneliAc(user)
    await user.click(await within(panel).findByRole('button', { name: /Tüm tesisler/ }))
    await user.click(within(await screen.findByRole('dialog', { name: 'Tesis' })).getByRole('radio', { name: /Beş Ana/ }))
    await waitFor(() => expect(fler()).toEqual(['tesis:21']))
    await waitFor(() => {
      const kpi = calls.filter((c) => c.path === '/api/analytics/kpis').at(-1)!
      expect(new URLSearchParams(kpi.search).getAll('f')).toEqual(['tesis:21'])
    })
  })

  it('firma değişince başka firmanın tesisi düşer, diğer süzgeçler kalır', async () => {
    const user = userEvent.setup()
    mockServer(sunucu(true))
    renderApp('/ozet?firma=3&f=tesis:11&f=evrak_tipi:PO002')
    await screen.findByTestId('kpi-list')
    const panel = await paneliAc(user)
    await user.click(await within(panel).findByRole('button', { name: /Üç A\.Ş\./ }))
    await user.click(within(await screen.findByRole('dialog', { name: 'Firma' })).getByRole('radio', { name: /Beş Ltd\./ }))
    await waitFor(() => expect(adres().searchParams.get('firma')).toBe('5'))
    await waitFor(() => expect(fler()).toEqual(['evrak_tipi:PO002']))
  })

  it('firma değişince listede olmayan tesis de düşer: temizlik yazım anında, listeyi beklemez', async () => {
    const user = userEvent.setup()
    mockServer(sunucu(true))
    renderApp('/ozet?firma=5&f=tesis:11')
    await screen.findByTestId('kpi-list')
    const panel = await paneliAc(user)
    await user.click(await within(panel).findByRole('button', { name: /Beş Ltd\./ }))
    await user.click(within(await screen.findByRole('dialog', { name: 'Firma' })).getByRole('radio', { name: /Üç A\.Ş\./ }))
    await waitFor(() => expect(adres().searchParams.get('firma')).toBe('3'))
    expect(fler()).toEqual([])
  })

  it('adresteki tesis listede yoksa süzgeç KALIR, çip kimlik yazmaz; varsa adıyla kalır', async () => {
    const yok = mockServer(sunucu(true))
    const ilk = renderApp('/ozet?firma=5&f=tesis:11')
    await screen.findByTestId('kpi-list')
    await waitFor(() => expect(yok.calls.some((c) => c.path === '/api/analytics/tesisler')).toBe(true))
    expect((await screen.findAllByText('Yetkisiz ya da bulunamayan tesis')).length).toBeGreaterThan(0)
    expect(fler()).toEqual(['tesis:11'])
    expect(screen.queryByText(/Tesis #/)).toBeNull()
    ilk.unmount()

    const { calls } = mockServer(sunucu(true))
    renderApp('/ozet?firma=3&f=tesis:11')
    await screen.findByTestId('kpi-list')
    await waitFor(() => expect(calls.some((c) => c.path === '/api/analytics/tesisler')).toBe(true))
    await screen.findByRole('button', { name: /Üç Ana/ })
    expect(fler()).toEqual(['tesis:11'])
  })

  it('kayıtlı görünüm tesis süzgecini taşır', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(sunucu(true))
    renderApp('/ozet?firma=3&f=tesis:11')
    await screen.findByTestId('kpi-list')
    await user.click(screen.getByRole('button', { name: 'Daha fazla' }))
    await user.click(await screen.findByRole('menuitem', { name: /Görünümler/ }))
    const menu = await screen.findByRole('dialog', { name: 'Kayıtlı görünümler' })
    // temiz adreste düğmenin adı "Bu süzgeçleri görünüm olarak kaydet"
    await user.click(within(menu).getByRole('button', { name: 'Bu süzgeçleri görünüm olarak kaydet' }))
    const dlg = await screen.findByRole('dialog', { name: 'Görünümü kaydet' })
    await user.type(within(dlg).getByRole('textbox'), 'Üç Ana')
    await user.click(within(dlg).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/views')).toBe(true))
    const post = calls.find((c) => c.method === 'POST' && c.path === '/api/views')!
    expect((post.body as { state: { f: string[]; firma: number } }).state).toMatchObject({ firma: 3, f: ['tesis:11'] })
  })
})

const K = (anahtar: string, ad: string, varsayilan_gorunur = true, filtrelenir = true) => ({
  anahtar, ad, grup: 'siparis', tur: 'metin', varsayilan_gorunur, filtrelenir, siralanir: true, veri_yok: false,
})
const TESIS_K = K('tesis', 'Tesis')
const katalog = (acik: boolean, sutunlar: ReturnType<typeof K>[], tesis = TESIS_K) => ({ sutunlar: acik ? [...sutunlar, tesis] : sutunlar })
const TABLO_OZET = { satir: 3, toplam_satir: 3, toplam_try: null, kural: 'x', n: 0 }

/** Üç hücre durumu: atanmamış (null), karışık, tek tesis. Kısmi bit kalemde yok; sunucu yalnız sipariş ve talepte işaretler. */
const hucreler = [{ tesis: null }, { tesis: 'Karışık' }, { tesis: '01 / 02 - Üç Ana' }]

function kalemUclari(acik: boolean, satirlar: Record<string, unknown>[] = hucreler): Handler {
  return (url) => {
    if (url.pathname === '/api/tablolar/kalemler/sutunlar') return { status: 200, body: katalog(acik, [K('order_no', 'Sipariş No')]) }
    if (url.pathname === '/api/orders/items') {
      return {
        status: 200,
        body: {
          total: satirlar.length,
          data: satirlar.map((h, i) => ({ item_id: i + 1, order_id: 100 + i, order_no: `S-${i + 1}`, ...(acik ? h : {}) })),
          totals: { by_currency: [] },
          basis: {},
          tablo_ozet: TABLO_OZET,
        },
      }
    }
    return undefined
  }
}

function siparisUclari(acik: boolean, basis: Record<string, unknown> = {}): Handler {
  return (url) => {
    if (url.pathname === '/api/tablolar/siparisler/sutunlar') return { status: 200, body: katalog(acik, [K('order_no', 'Sipariş No')]) }
    if (url.pathname === '/api/orders/') {
      return {
        status: 200,
        body: { total: 2, data: [{ id: 1, order_no: 'S-1', ...(acik ? { tesis: null } : {}) }, { id: 2, order_no: 'S-2', ...(acik ? { tesis: 'Karışık', kismi: true } : {}) }], totals: { by_currency: [] }, basis, tablo_ozet: TABLO_OZET },
      }
    }
    return undefined
  }
}

function talepUclari(acik: boolean, basis: Record<string, unknown> = {}): Handler {
  return (url) => {
    if (url.pathname === '/api/tablolar/talepler/sutunlar') return { status: 200, body: katalog(acik, [K('req_no', 'Talep No')]) }
    if (url.pathname === '/api/talepler/') {
      return {
        status: 200,
        body: { total: 2, data: [{ id: 1, kalem_id: 1, req_no: 'T-1', ...(acik ? { tesis: 'Karışık', kismi: true } : {}) }, { id: 2, kalem_id: 2, req_no: 'T-2', ...(acik ? { tesis: null } : {}) }], basis, tablo_ozet: TABLO_OZET },
      }
    }
    return undefined
  }
}

function teklifUclari(acik: boolean): Handler {
  return (url) => {
    // katalogda varsayılan gizli; GRUP_VARSAYILAN yine görünür kılar
    if (url.pathname === '/api/tablolar/teklifler/sutunlar') return { status: 200, body: katalog(acik, [K('product_name', 'Ürün')], K('tesis', 'Tesis', false)) }
    if (url.pathname === '/api/tablolar/tasarruf/sutunlar') return { status: 200, body: katalog(acik, [K('product_name', 'Ürün')]) }
    if (url.pathname === '/api/quotes/comparisons') {
      return { status: 200, body: { total: 1, data: [{ key: 'g1', product_name: 'Uyd ürün', quote_count: 2, ...(acik ? { tesis: 'Karışık' } : {}) }], basis: {}, tablo_ozet: { ...TABLO_OZET, satir: 1, toplam_satir: 1 } } }
    }
    return undefined
  }
}

const ACIK_OZET = {
  acik: { toplam_kalem: 100, acik_kalem: 10, hic_gelmedi: 8, eksik: 2, onay_yok: 0, termin_bos: 0 },
  kuyruklar: {
    gelecek: { durum: 'hesaplandi', sayi: 3, tutar_try: 3000, tedarikci: 2 },
    gecikmis: { durum: 'hesaplandi', sayi: 4, tutar_try: 4000, tedarikci: 2 },
    fatura: { durum: 'hesaplandi', sayi: 5, fazla_try: 10, eksik_try: 5, alt: { fiyat: { sayi: 1 }, miktar: { sayi: 2 }, faturasiz: { sayi: 1 }, fiyatsiz: { sayi: 1 } } },
    baglanti: { durum: 'hesaplandi', sayi: 0, acik_kural: 0, kapali_kural: 0, kurallar: {} },
  },
}

function acikUclari(acik: boolean): Handler {
  return (url) => {
    if (url.pathname === '/api/acik-siparisler/tablo/sutunlar') {
      // sunucu tesisi `filtrelenir` işaretlemese de açık sipariş kataloğu göstermeli
      return { status: 200, body: katalog(acik, [K('order_no', 'Sipariş No'), K('supplier_name', 'Tedarikçi'), K('product_name', 'Ürün')], K('tesis', 'Tesis', false, false)) }
    }
    if (url.pathname === '/api/acik-siparisler/') return { status: 200, body: ACIK_OZET }
    if (url.pathname === '/api/acik-siparisler/liste') {
      return {
        status: 200,
        body: {
          durum: 'hesaplandi', alt: 'fiyat', toplam: 1, tutar_try: 1000, gruplar: [], dayanak: {}, tablo_ozet: { ...TABLO_OZET, satir: 1, toplam_satir: 1 },
          satirlar: [{ item_id: 1, order_id: 1, order_no: 'PO-1', supplier_id: 7, supplier_name: 'Uyd Berk', product_name: 'Uyd Bobin', quantity: 10, received_qty: 10, unit: 'KG', unit_price: 5, invoice_unit_price: 6, pb: 'EUR', tutar_try: 1000, ham: { order_no: 'PO-1', ...(acik ? { tesis: 'Karışık' } : {}) } }],
        },
      }
    }
    return undefined
  }
}

const TABLOLAR: [string, string, (acik: boolean) => Handler][] = [
  ['Kalemler', '/siparisler?gorunum=kalem', kalemUclari],
  ['Siparişler', '/siparisler', siparisUclari],
  ['Talepler', '/talepler', talepUclari],
  ['Teklifler', '/teklifler', teklifUclari],
  ['Açık sipariş', '/acik-siparisler?kuyruk=fatura&alt=fiyat&grupla=0', acikUclari],
]

/** Kapı testi anlamlı olsun diye önce tablonun çizildiğini bekler. */
async function tabloBasliklari(): Promise<string[]> {
  await waitFor(() => expect(screen.getAllByRole('columnheader').length).toBeGreaterThan(0))
  return screen.getAllByRole('columnheader').map((h) => h.textContent ?? '')
}

describe('tesis sütunu: katalog tabloları', () => {
  it.each(TABLOLAR)('%s: kapı açıkken sütun görünür', async (_ad, yol, uclar) => {
    mockServer(sunucu(true, uclar(true)))
    renderApp(yol)
    expect(await screen.findByRole('columnheader', { name: /^Tesis/ })).toBeInTheDocument()
  })

  it.each(TABLOLAR)('%s: kapı kapalıyken sütun yok', async (_ad, yol, uclar) => {
    mockServer(sunucu(false, uclar(false)))
    renderApp(yol)
    const basliklar = await tabloBasliklari()
    expect(basliklar.filter((b) => /Tesis/.test(b))).toEqual([])
    expect(screen.queryByTestId('tesis-notu')).toBeNull()
  })

  it('Kalemler hücreleri: null → atanmamış, Karışık aynen, tek tesis etiketi aynen', async () => {
    mockServer(sunucu(true, kalemUclari(true)))
    renderApp('/siparisler?gorunum=kalem')
    expect(await screen.findByText(TESIS_ATANMAMIS)).toBeInTheDocument()
    expect(screen.getByText('Karışık')).toBeInTheDocument()
    expect(screen.getByText('01 / 02 - Üç Ana')).toBeInTheDocument()
  })

  it.each([
    ['Siparişler', '/siparisler', siparisUclari],
    ['Talepler', '/talepler', talepUclari],
  ] as const)('%s hücreleri: kismi satırda (i) notu (CellStack satır içinde ikinci metni (i) içine alır); kismi olmayanda yok', async (_ad, yol, uclar) => {
    const user = userEvent.setup()
    mockServer(sunucu(true, uclar(true)))
    renderApp(yol)
    expect(await screen.findByText('Karışık')).toBeInTheDocument()
    expect(screen.getByText(TESIS_ATANMAMIS)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: `${TESIS_ATANMAMIS}: ayrıntı` })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Karışık: ayrıntı' }))
    expect(await screen.findByText(TESIS_KISMI_NOTU)).toBeInTheDocument()
  })

  it('Açık sipariş: tesis hücresi ham satırdan okunur', async () => {
    mockServer(sunucu(true, acikUclari(true)))
    renderApp('/acik-siparisler?kuyruk=fatura&alt=fiyat&grupla=0')
    const tablo = await screen.findByRole('grid', { name: /^Fatura sapmaları/ })
    expect(await within(tablo).findByText('Karışık')).toBeInTheDocument()
  })
})

describe('tesis sütunu: birim', () => {
  const satir = (v: Record<string, unknown>) => ({ ham: v })
  const hucre = (c: Column<{ ham: Record<string, unknown> }>, r: { ham: Record<string, unknown> }) => render(<div data-testid="h">{c.cell(r)}</div>)
  const kolon = katalogKolonu<{ ham: Record<string, unknown> }>(parseKatalog({ sutunlar: [TESIS_K] })!.sutunlar[0]!)

  it('tesisMetni: alan yok → null (atanmamış denmez); null/boş → atanmamış; metin aynen; 0 yazılmaz', () => {
    expect(tesisMetni(undefined)).toBeNull()
    expect(tesisMetni(null)).toBe(TESIS_ATANMAMIS)
    expect(tesisMetni('')).toBe(TESIS_ATANMAMIS)
    expect(tesisMetni('Karışık')).toBe('Karışık')
    expect(tesisMetni(0)).toBe(TESIS_ATANMAMIS)
  })

  it('katalog hücresi: alan yoksa "veri yok", null atanmamış, kısmi not yalnız kismi=true iken', () => {
    const a = hucre(kolon, satir({}))
    expect(a.container.querySelector('[data-state="veri-yok"]')).not.toBeNull()
    a.unmount()
    const b = hucre(kolon, satir({ tesis: null }))
    expect(b.container).toHaveTextContent(TESIS_ATANMAMIS)
    expect(b.container).not.toHaveTextContent(TESIS_KISMI_NOTU)
    b.unmount()
    const c = hucre(kolon, satir({ tesis: 'Karışık', kismi: true }))
    expect(c.container).toHaveTextContent('Karışık')
    expect(c.container).toHaveTextContent(TESIS_KISMI_NOTU)
    c.unmount()
    const d = hucre(kolon, satir({ tesis: 'Karışık', kismi: 'evet' }))
    expect(d.container).not.toHaveTextContent(TESIS_KISMI_NOTU)
  })

  it('tesisKolonu okuyucuyla çalışır; Excel/sıralama metni aynı kuraldan', () => {
    const c = tesisKolonu<{ t?: string | null }>((r) => r.t)
    expect(c.text?.({ t: null })).toBe(TESIS_ATANMAMIS)
    expect(c.text?.({})).toBe('')
    expect(c.sortValue?.({})).toBeNull()
    expect(c.phoneSlot).toBe('alt')
  })

  it('Açık sipariş kataloğu: tesis kuyruk sütunlarının ardında, filtrelenmese de varsayılan görünür; kapalıyken yok', () => {
    const girdi = (acik: boolean) => parseKatalog(katalog(acik, [K('ozel', 'Özel'), K('order_no', 'Sipariş No'), K('supplier_name', 'Tedarikçi')], K('tesis', 'Tesis', false, false)))!
    const acik = acikKatalogu(girdi(true), 'fatura', 'fiyat')
    const tesis = acik.sutunlar.find((s) => s.anahtar === 'tesis')
    expect(tesis?.varsayilanGorunur).toBe(true)
    const sira = (a: string) => acik.sutunlar.findIndex((s) => s.anahtar === a)
    expect(sira('order_no')).toBeLessThan(sira('tesis'))
    expect(sira('supplier_name')).toBeLessThan(sira('tesis'))
    expect(sira('ozel')).toBeGreaterThan(sira('tesis'))
    expect(acik.sutunlar.slice(sira('tesis') + 1).every((s) => !s.varsayilanGorunur)).toBe(true)
    const kolon =acikKatalogKolonlari(acik, 'fatura').find((c) => c.key === 'tesis')
    expect(kolon?.priority).toBeUndefined()
    expect(kolon?.phoneSlot).toBe('alt')
    const kapali = acikKatalogu(girdi(false), 'fatura', 'fiyat')
    expect(kapali.sutunlar.map((s) => s.anahtar)).not.toContain('tesis')
    expect(acikKatalogKolonlari(kapali, 'fatura').map((c) => c.key)).not.toContain('tesis')
  })
})

describe('TesisNotu', () => {
  it('birim: bilgi yoksa çizilmez; her durum kendi metnini yazar', () => {
    const { container, rerender } = render(<TesisNotu />)
    expect(container).toBeEmptyDOMElement()
    rerender(<TesisNotu kismi />)
    expect(screen.getByTestId('tesis-notu')).toHaveTextContent('Bu listede bir kısmı yetkiniz dışında')
    rerender(<TesisNotu kayitKismi />)
    expect(screen.getByTestId('tesis-notu')).toHaveTextContent('Bu kaydın bir kısmı yetkiniz dışında')
    rerender(<TesisNotu atanmamisGizli />)
    expect(screen.getByTestId('tesis-notu')).toHaveTextContent('Tesisi atanmamış kayıtlar yetkiniz dışında')
    rerender(<TesisNotu kural="kalem bazında" />)
    expect(screen.getByTestId('tesis-notu')).toHaveTextContent('Tesis süzgeci: kalem bazında')
  })

  it('liste: Siparişler sunucunun tesis kuralını yazar', async () => {
    mockServer(sunucu(true, siparisUclari(true, { tesis_suzgeci: 'en az bir kalemi bu tesiste olan siparişler' })))
    renderApp('/siparisler')
    expect(await screen.findByTestId('tesis-notu')).toHaveTextContent('en az bir kalemi bu tesiste olan siparişler')
  })

  it('liste: Talepler kısmi satır ve gizli atanmamış notu', async () => {
    mockServer(sunucu(true, talepUclari(true, { atanmamis_gizli: true })))
    renderApp('/talepler')
    const not = await screen.findByTestId('tesis-notu')
    expect(not).toHaveTextContent('Bu listede bir kısmı yetkiniz dışında')
    expect(not).toHaveTextContent('Tesisi atanmamış kayıtlar yetkiniz dışında')
  })

  const siparisCekmecesi = (kismi: boolean): Handler => (url) =>
    url.pathname === '/api/orders/123'
      ? { status: 200, body: { order: { id: 123, supplier_id: 45, supplier_name: 'Uyd Ted', ...(kismi ? { kismi: true } : {}) }, items: [] } }
      : undefined

  it('çekmece: sipariş kaydı kısmiyse not görünür', async () => {
    mockServer(sunucu(true, siparisCekmecesi(true)))
    renderApp('/ozet?cekmece=siparis:123')
    expect(await screen.findByTestId('tesis-notu')).toHaveTextContent('Bu kaydın bir kısmı yetkiniz dışında')
  })

  it('çekmece: kısmi değilse not yok', async () => {
    const { calls } = mockServer(sunucu(true, siparisCekmecesi(false)))
    renderApp('/ozet?cekmece=siparis:123')
    await waitFor(() => expect(calls.some((c) => c.path === '/api/orders/123')).toBe(true))
    await screen.findAllByText(/Uyd Ted/)
    expect(screen.queryByTestId('tesis-notu')).toBeNull()
  })

  it('çekmece: talep kaydı kısmiyse not görünür', async () => {
    mockServer(sunucu(true, (url) =>
      url.pathname === '/api/talepler/88'
        ? { status: 200, body: { talep: { id: 88, talep_no: 'T-88', firma: { id: 3, kod: 'UC', ad: 'Üç A.Ş.' }, kismi: true }, kalemler: [], onay: [] } }
        : undefined))
    renderApp('/ozet?cekmece=talep:88')
    expect(await screen.findByTestId('tesis-notu')).toHaveTextContent('Bu kaydın bir kısmı yetkiniz dışında')
  })
})

describe('telefon satırı', () => {
  interface S { id: string; ad: string; tutar: string; tesis: string | null }
  const SATIRLAR: S[] = [{ id: '1', ad: 'Uyd', tutar: '10', tesis: 'Karışık' }]
  const AD: Column<S> = { key: 'ad', header: 'Ad', tur: 'metin', cell: (r) => r.ad, phoneSlot: 'title' }
  const TUTAR: Column<S> = { key: 'tutar', header: 'Tutar', tur: 'metin', cell: (r) => r.tutar, phoneSlot: 'value' }
  const DUZ: Column<S> = { key: 'ad', header: 'Ad', tur: 'metin', cell: (r) => r.ad }
  const TESIS = tesisKolonu<S>((r) => r.tesis)

  function telefon(acik = true) {
    const liste = acik ? ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)'] : []
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: liste.includes(q), media: q, addEventListener() {}, removeEventListener() {} }))
  }
  function ciz(columns: Column<S>[]) {
    render(<DataTable rows={SATIRLAR} columns={columns} rowKey={(r) => r.id} label="Deneme" onOpen={() => undefined} />)
    const satirlar = within(screen.getByRole('grid', { name: 'Deneme' })).getAllByRole('row')
    return satirlar.at(-1)!
  }

  it('kapı kapalı (alt yok): 56 px token, satırda elle yükseklik yok', () => {
    telefon()
    const satir = ciz([AD, TUTAR])
    expect(satir.style.height).toBe('')
    const SRC = resolve(dirname(fileURLToPath(import.meta.url)), '..')
    expect(readFileSync(resolve(SRC, 'ui/tokens.css'), 'utf8')).toMatch(/--dui-row-h:\s*56px/)
  })

  it('kapı açık, kart + alt: 100 px, tesis alt satırda', () => {
    telefon()
    const satir = ciz([AD, TUTAR, TESIS])
    expect(satir.style.height).toBe('100px')
    expect(satir.querySelector('.dui-table__cell--ph-alt')).toHaveTextContent('Karışık')
  })

  it('kart kurmayan katalog tablosu (yalnız alt): 100 değil, ph-alt sınıfı yok', () => {
    telefon()
    const satir = ciz([DUZ, TESIS])
    expect(satir.style.height).toBe('')
    expect(satir.querySelector('.dui-table__cell--ph-alt')).toBeNull()
  })

  it('alt sütun priority 3 (telefonda çizilmez): 100 değil', () => {
    telefon()
    const satir = ciz([AD, TUTAR, { ...TESIS, priority: 3 }])
    expect(satir.style.height).toBe('')
  })

  it('masaüstü: aynı sütunlarla satır 100 olmaz (ph-alt sınıfı yalnız telefon medyasında etkili)', () => {
    telefon(false)
    const satir = ciz([AD, TUTAR, TESIS])
    expect(satir.style.height).toBe('')
  })

  it('telefonSlotlari: yalnız alt varsa boş, kart varken alt da döner', () => {
    expect(telefonSlotlari([DUZ, TESIS]).size).toBe(0)
    expect(telefonSlotlari([AD, TUTAR, TESIS]).get('tesis')).toBe('alt')
    expect(telefonSlotlari([AD, TUTAR, TESIS]).get('ad')).toBe('title')
  })
})

describe('Risk gecikmiş sekmesi', () => {
  const SATIRLAR = [
    { item_id: 901, order_id: 1, order_no: 'U-412', supplier_id: 7, supplier_name: 'Uyd Ted', company_id: 3, company_name: 'Üç A.Ş.', product_name: 'Uyd film', promised_date: '2026-06-12', gecikme_gun: 109, delivery_status: 'Hiç', quantity: 10, received_qty: 0, acik_tutar_try: 1000 },
  ]
  const liste = (acik: boolean) => ({
    durum: 'hesaplandi', sayi: 1, terminli_acik: 10, acik_tutar_try: 1000, kur_yok: 0, en_cok_geciken: null, iptal_haric: 0, termin_yok: 0, toplam_kalem: 10,
    satirlar: acik ? SATIRLAR.map((s) => ({ ...s, tesis: '01 / 02 - Üç Ana' })) : SATIRLAR,
    secenekler: {
      tedarikciler: [{ id: 7, ad: 'Uyd Ted', kalem: 1 }],
      firmalar: [{ id: 3, ad: 'Üç A.Ş.', kalem: 1 }, { id: 5, ad: 'Beş Ltd.', kalem: 1 }],
      ...(acik ? { tesisler: [{ id: 11, ad: '01 / 02 - Üç Ana', kalem: 1 }] } : {}),
    },
    kural: 'x', tutar_kurali: 'y', reference_date: '2026-09-29',
  })
  const uclar = (acik: boolean): Handler => (url) => {
    if (url.pathname === '/api/analytics/risk') return { status: 200, body: { totals: { single_source_products: { count: 0 }, late_invoice_suppliers: { count: 0 }, old_pending_orders: { count: 0 }, gecikmis_kalem: { durum: 'hesaplandi', count: 1 } } } }
    if (url.pathname === '/api/analiz/risk-turleri') return { status: 200, body: { turler: {}, kilitli: [] } }
    if (url.pathname === '/api/analiz/gecikmis-kalem') return { status: 200, body: liste(acik) }
    return undefined
  }
  const gkSorgu = (calls: { path: string; search: string }[]) => new URLSearchParams(calls.filter((c) => c.path === '/api/analiz/gecikmis-kalem').at(-1)!.search)

  it('kapı açık: Tesis seçici tesis_id gönderir, firma değişince düşer; sütun görünür', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(sunucu(true, uclar(true)))
    renderApp('/risk?tur=gecikmis_kalem')
    const tablo = await screen.findByRole('grid', { name: 'Gecikmiş açık kalemler' })
    await within(tablo).findByRole('columnheader', { name: /^Tesis/ })
    await user.click(await screen.findByRole('combobox', { name: 'Tesis' }))
    await user.click(await screen.findByRole('option', { name: /01 \/ 02 - Üç Ana/ }))
    await waitFor(() => expect(gkSorgu(calls).get('tesis_id')).toBe('11'))
    await user.click(screen.getByRole('combobox', { name: 'Firma' }))
    await user.click(await screen.findByRole('option', { name: /Beş Ltd\./ }))
    await waitFor(() => expect(gkSorgu(calls).get('firma_id')).toBe('5'))
    expect(gkSorgu(calls).get('tesis_id')).toBeNull()
  })

  it('kapı kapalı: seçici ve sütun yok, istekte tesis_id yok', async () => {
    const { calls } = mockServer(sunucu(false, uclar(false)))
    renderApp('/risk?tur=gecikmis_kalem')
    const tablo = await screen.findByRole('grid', { name: 'Gecikmiş açık kalemler' })
    await screen.findByRole('combobox', { name: 'Firma' })
    expect(screen.queryByRole('combobox', { name: 'Tesis' })).toBeNull()
    expect(within(tablo).queryByRole('columnheader', { name: /^Tesis/ })).toBeNull()
    expect(gkSorgu(calls).get('tesis_id')).toBeNull()
  })
})
