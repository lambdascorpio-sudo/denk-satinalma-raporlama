import { describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { DataTable, GroupTable, ListFooter, MoreMenu, type Column } from '../ui'
import { happyHandler, mockServer, renderApp } from './harness'
import { ListeSayfasi, listeRitmi } from '../pages/Page'
import { EylemYuvasiContext } from '../shell/FilterBar'

/**
 * Tur 6 H10 — liste sayfası düzeni (karar: "footer'ı alt sınırda sabitle") → Tur 49-T (ekran kuralı: sayfa içinde ayrı
 * kayan kutu YOK): sayfa kayar, tablo kendi içinde dikey kaymaz (sanal liste penceredeki banttan), başlık sayfaya yapışık,
 * alt çubuk (ipuçları · sayaç · küçük "Sonraki N yükle") tablonun hemen altında ve ekranın alt kenarına yapışık.
 * Gerçek piksel ölçümü Playwright'ta (RAPOR-H10); burada bileşen sözleşmesi ve CSS kuralları.
 */
const ui = readFileSync(resolve(__dirname, '../ui/ui.css'), 'utf8')

type R = { id: string; ad: string }
const COLS: Column<R>[] = [{ key: 'ad', header: 'Ad', cell: (r) => r.ad }]
const satirlar = (n: number): R[] => Array.from({ length: n }, (_, i) => ({ id: String(i + 1), ad: `Kayıt ${i + 1}` }))
const veriSatiri = (grid: HTMLElement) => within(grid).getAllByRole('row').length - 1 // başlık hariç

describe('ListFooter (alt çubuk)', () => {
  const hints = [{ keys: ['j', 'k'], label: 'satır' }]
  it('ipuçları + sayaç + küçük yükle düğmesi tek çubukta; tıklayınca onLoad', () => {
    const onLoad = vi.fn()
    render(<ListFooter hints={hints} count="500 / 1.243 kayıt yüklendi" more={{ label: 'Sonraki 500 kaydı yükle', onLoad }} />)
    const bar = screen.getByTestId('liste-alt-cubuk')
    expect(bar).toHaveClass('dui-keyhints', 'dui-listfoot')
    expect(bar).toHaveTextContent('500 / 1.243 kayıt yüklendi')
    const btn = within(bar).getByRole('button', { name: 'Sonraki 500 kaydı yükle' })
    expect(btn).toHaveClass('dui-listfoot__more')
    expect(btn).not.toHaveClass('dui-btn--block')
    fireEvent.click(btn)
    expect(onLoad).toHaveBeenCalledTimes(1)
  })
  it('yüklenirken düğme kapalı ve "Yükleniyor…"; sonraki sayfa yoksa düğme yok', () => {
    const { rerender } = render(<ListFooter hints={hints} count="x" more={{ label: 'Sonraki 500 kaydı yükle', busy: true, onLoad: () => {} }} />)
    expect(screen.getByRole('button', { name: 'Yükleniyor…' })).toBeDisabled()
    rerender(<ListFooter hints={hints} count="x" more={null} />)
    expect(within(screen.getByTestId('liste-alt-cubuk')).queryByRole('button')).toBeNull()
  })
})

describe('DataTable height="fill"', () => {
  // Tur 52 P0 (Mesaj 40 kural B2/C): sayısal height YOK SAYILIR — tablo kutusunda sabit yükseklik yok
  it('doldurma kipi: sınıf var, satır içi max-height yok; sayı verilse de iç kaydırma kutusu çizilmez', () => {
    const { rerender } = render(<DataTable rows={satirlar(3)} columns={COLS} rowKey={(r) => r.id} label="T" height="fill" />)
    const g = screen.getByRole('grid', { name: 'T' })
    expect(g).toHaveClass('dui-table--fill')
    expect(g.style.maxHeight).toBe('')
    rerender(<DataTable rows={satirlar(3)} columns={COLS} rowKey={(r) => r.id} label="T" height={420} />)
    expect(screen.getByRole('grid', { name: 'T' })).not.toHaveClass('dui-table--fill')
    expect(screen.getByRole('grid', { name: 'T' })).toHaveClass('dui-table--sayfa')
    expect(screen.getByRole('grid', { name: 'T' }).style.maxHeight).toBe('')
  })
  it('boş tablo doldurma kipinde de alanı kaplar (alt çubuk yine en altta)', () => {
    const { container } = render(<DataTable rows={[]} columns={COLS} rowKey={(r) => r.id} label="T" height="fill" />)
    expect(container.querySelector('.dui-table-empty')).toHaveClass('dui-table--fill')
  })
  it('Tur 49-T sayfa kipi: iç dikey kaydırma yok; görünür satır sayısı ÖLÇÜLEN pencere bandından (tahmin değil)', () => {
    const h0 = window.innerHeight
    window.innerHeight = 1000
    try {
      render(<DataTable rows={satirlar(2000)} columns={COLS} rowKey={(r) => r.id} label="T" height="fill" rowHeight={36} overscan={8} />)
      const g = screen.getByRole('grid', { name: 'T' })
      expect(g).toHaveClass('dui-table--sayfa')
      // (1000 − 36 başlık) / 36 = 26,8 → 27 + 8 taşma payı
      expect(veriSatiri(g)).toBe(35)
    } finally {
      window.innerHeight = h0
    }
  })
  // Tur 52 P0 (Mesaj 40): tek iç kaydırma çekmece gövdesidir — çekmecedeki tablo da kendi içinde kaymaz (sayfa kipi)
  it('çekmece içindeki tablo da sayfa kipinde: kendi kabında kaymaz, max-height yok, yine yalnız görünen satırlar', () => {
    const { container } = render(
      <div className="dui-drawer">
        <DataTable rows={satirlar(2000)} columns={COLS} rowKey={(r) => r.id} label="T" rowHeight={36} overscan={8} />
      </div>,
    )
    const g = within(container).getByRole('grid', { name: 'T' })
    expect(g).toHaveClass('dui-table--sayfa')
    expect(g.style.maxHeight).toBe('')
    expect(veriSatiri(g)).toBeLessThan(2000)
  })
  it('baskıda doldurma kipindeki tablo TÜM satırları basar; sayı verilen (artık yok sayılan) tablo da', () => {
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: q === 'print', media: q, addEventListener() {}, removeEventListener() {} }))
    render(<DataTable rows={satirlar(300)} columns={COLS} rowKey={(r) => r.id} label="Dolu" height="fill" />)
    expect(veriSatiri(screen.getByRole('grid', { name: 'Dolu' }))).toBe(300)
    render(<DataTable rows={satirlar(300)} columns={COLS} rowKey={(r) => r.id} label="Sabit" height={360} />)
    expect(veriSatiri(screen.getByRole('grid', { name: 'Sabit' }))).toBe(300)
  })
})

/** KAPI 49-T tarayıcı ölçümü (Siparişler 1366×768): sayfa 1.500 px kayınca DOM'daki satırlar değişmiyordu (ekran boş) ve
 *  başlığın atası `overflow-x:auto` olduğundan başlık kabla birlikte kayboluyordu. Bu iki sınıfı yakalayan testler. */
describe('Tur 49-T sayfa kipi: sayfa kaydırması sanal listeyi yeniden çizer; başlığın atası kaydıran değil', () => {
  const ilkVeriSirasi = (g: HTMLElement) => Number(within(g).getAllByRole('row')[1]?.getAttribute('aria-rowindex'))
  it('belge kaydırma olayı sonrası görünür satır aralığı tablonun sayfadaki konumundan yeniden hesaplanır', () => {
    const h0 = window.innerHeight
    window.innerHeight = 768
    try {
      render(<DataTable rows={satirlar(2000)} columns={COLS} rowKey={(r) => r.id} label="T" height="fill" rowHeight={36} overscan={8} />)
      const g = screen.getByRole('grid', { name: 'T' })
      expect(ilkVeriSirasi(g)).toBe(2) // ilk veri satırı (başlık 1)
      expect(within(g).queryByText('Kayıt 42')).toBeNull()
      // sayfa 1.500 px kaydı: tablonun üst kenarı pencerenin 1.500 px üstünde
      vi.spyOn(g, 'getBoundingClientRect').mockReturnValue({ top: -1500, bottom: 70500, left: 0, right: 1000, width: 1000, height: 72000, x: 0, y: -1500, toJSON: () => ({}) })
      act(() => {
        document.dispatchEvent(new Event('scroll'))
      })
      // 1.500 / 36 = 41,7 → ilk görünen 41. sıra; 8 taşma payı → DOM'daki ilk veri satırı 33. sıra (aria-rowindex 35)
      expect(ilkVeriSirasi(g)).toBe(35)
      expect(within(g).queryByText('Kayıt 1')).toBeNull()
      expect(within(g).getByText('Kayıt 42')).toBeInTheDocument()
      // herhangi bir atanın kaydırması da (yakalama evresi) aynı hesaba girer
      vi.spyOn(g, 'getBoundingClientRect').mockReturnValue({ top: -3600, bottom: 68400, left: 0, right: 1000, width: 1000, height: 72000, x: 0, y: -3600, toJSON: () => ({}) })
      act(() => {
        g.parentElement!.dispatchEvent(new Event('scroll'))
      })
      expect(within(g).getByText('Kayıt 101')).toBeInTheDocument()
    } finally {
      window.innerHeight = h0
    }
  })
  it('yapışık başlık kabının hiçbir atası kaydıran değil (overflow auto/hidden/scroll yok); yatay kaydırma gövdede', () => {
    const st = document.createElement('style')
    st.textContent = ui + readFileSync(resolve(__dirname, '../ui/tablo-filtre.css'), 'utf8')
    document.head.appendChild(st)
    try {
      const genis: Column<R>[] = Array.from({ length: 12 }, (_, i) => ({ key: `k${i}`, header: `S${i}`, cell: (r: R) => r.ad }))
      const { container } = render(
        <div className="dui-shell">
          <main className="dui-main">
            <section className="page dui-listpage">
              <DataTable rows={satirlar(50)} columns={genis} rowKey={(r) => r.id} label="Geniş" height="fill" minWidth={2400} pinFirst />
              <GroupTable label="Gruplu" head={['Ad', 'Tutar']} turler={['metin', 'tutar']} blocks={[{ key: 'b', rows: [{ key: '1', cells: ['x', '1'] }] }]} />
            </section>
          </main>
        </div>,
      )
      const kaydiran = (el: Element) => ['overflow', 'overflowX', 'overflowY'].some((k) => /^(auto|hidden|scroll)$/.test(getComputedStyle(el)[k as 'overflow']))
      const atalar = (el: Element) => {
        const out: Element[] = []
        for (let p = el.parentElement; p; p = p.parentElement) out.push(p)
        return out
      }
      const bas = container.querySelector('.dui-table__bas')!
      expect(bas.querySelector('[role="row"]')).toHaveClass('dui-table__row--head')
      expect(getComputedStyle(bas).position).toBe('sticky')
      expect(atalar(bas).filter(kaydiran).map((e) => e.className)).toEqual([])
      expect(getComputedStyle(container.querySelector('.dui-table__govde')!).overflowX).toBe('auto')
      const th = container.querySelector('.dui-gtable__headrow th')!
      expect(getComputedStyle(th).position).toBe('sticky')
      expect(atalar(th).filter(kaydiran).map((e) => e.className)).toEqual([])
    } finally {
      st.remove()
    }
  })
})

describe('Tur 61-E3: sayfa kipinde başlık kabı (odak / scrollIntoView)', () => {
  it('başlık kabı da sabit sütun payını alır ve kendisi kayınca gövdeyi aynı yere götürür', async () => {
    const genis: Column<R>[] = Array.from({ length: 12 }, (_, i) => ({ key: `k${i}`, header: `S${i}`, cell: (r: R) => r.ad }))
    const { container } = render(
      <section className="page dui-listpage">
        <DataTable rows={satirlar(20)} columns={genis} rowKey={(r) => r.id} label="Geniş" height="fill" minWidth={2400} pinFirst />
      </section>,
    )
    const bas = container.querySelector<HTMLElement>('.dui-table__bas')!
    const govde = container.querySelector<HTMLElement>('.dui-table__govde')!
    // payı gövdeyle aynı ölçüden (sabit şeridin sağ kenarı) — boş değil; jsdom'da düzen yok, değer 0px
    await waitFor(() => expect(bas.style.scrollPaddingLeft).not.toBe(''))
    expect(bas.style.scrollPaddingLeft).toBe(govde.style.scrollPaddingLeft)
    // odak/scrollIntoView başlık kabını kaydırdı → gövde (sütunlar) başlıkla aynı yerde
    bas.scrollLeft = 300
    fireEvent.scroll(bas)
    expect(govde.scrollLeft).toBe(300)
  })
})

describe('liste sayfası CSS kuralları (ui.css)', () => {
  const ekran = ui.slice(ui.indexOf('@media screen {'), ui.indexOf('@media screen and (max-width: 1023px)'))
  it('Tur 49-T yalnız ekranda: kabuk pencereye SABİTLENMEZ (sayfa kayar), tablo esnemez, alt çubuk tablonun altında ve alta yapışık', () => {
    expect(ui).not.toMatch(/height: 100dvh;\s*min-height: 0;/)
    expect(ui).not.toMatch(/\.dui-listpage \.dui-table--fill \{/)
    expect(ekran).toMatch(/\.dui-shell:has\(\.dui-listpage\) > \.dui-main \{[^}]*padding-bottom: 0;/)
    expect(ekran).toMatch(/\.dui-listpage \{[^}]*flex: 1 0 auto;/)
    expect(ekran).not.toMatch(/\.dui-listpage \.dui-listfoot \{[^}]*margin-top: auto;/)
    expect(ekran).toMatch(/\.dui-listpage \.dui-listfoot \{[^}]*position: sticky;[^}]*bottom: 0;/)
    // sayfa tablosu: iç dikey kaydırma yok, başlık sayfaya yapışık (CSS değişkeni, sabit px yok)
    expect(ui).toMatch(/\.dui-table\.dui-table--sayfa \{[^}]*overflow: clip;/)
    expect(ui).toMatch(/\.dui-table--sayfa > \.dui-table__row--head \{[^}]*top: var\(--dui-tablo-ust, var\(--dui-sticky-top, 0px\)\);/)
    // tablo ile alt çubuk arası 8 px
    expect(ekran).toMatch(/\.dui-table--fill:has\(\+ \.dui-listfoot\) \{[^}]*margin-bottom: calc\(8px - var\(--dui-main-gap\)\);/)
    // sayfa satırı/sekmeler ezilmez
    expect(ekran).toMatch(/\.dui-listpage > \*,\s*\.dui-listpage \.dui-fill > \* \{[^}]*flex-shrink: 0;/)
  })
  it('alt gezinme çubuğu varken alt çubuk onun üstünde; baskıda tablo akışta', () => {
    expect(ui).toMatch(/body:has\(\.dui-thumbbar\) \.dui-shell:has\(\.dui-listpage\) > \.dui-main \{[^}]*padding-bottom: calc\(var\(--dui-thumbbar-h\)/)
    expect(ui).toMatch(/body:has\(\.dui-thumbbar\) \.dui-listpage \.dui-listfoot \{[^}]*bottom: calc\(var\(--dui-thumbbar-h\)/)
    expect(ui).toMatch(/@media print \{\s*\.dui-table--fill,\s*\.dui-table--sayfa \{[^}]*overflow: visible;/)
  })
})

describe('liste sayfaları düzeni kullanır', () => {
  const siparis = (id: number) => ({ id, order_no: `S-${id}`, supplier_name: 'Uydurma Ltd.', approval_date: '2026-01-02', total_excl_tax: 10, currency: 'TL', delivery_statuses: ['OK'], invoice_statuses: ['OK'] })
  it('Siparişler: sayfa dui-listpage, tablo doldurur, "Sonraki 500" alt çubukta küçük düğme ve 2. sayfayı ister', async () => {
    const { calls } = mockServer((url, init) => {
      if (url.pathname === '/api/orders/') {
        const ps = Number(url.searchParams.get('page_size'))
        const pg = Number(url.searchParams.get('page') ?? 1)
        const n = ps === 1 ? 1 : Math.min(500, 1243 - (pg - 1) * 500)
        return { status: 200, body: { total: 1243, data: Array.from({ length: n }, (_, i) => siparis((pg - 1) * 500 + i + 1)), basis: {} } }
      }
      return happyHandler(url, init)
    })
    const { container } = renderApp('/siparisler')
    const grid = await screen.findByRole('grid', { name: 'Sipariş listesi' })
    expect(container.querySelector('section.page')).toHaveClass('dui-listpage')
    expect(grid).toHaveClass('dui-table--fill')
    const bar = screen.getByTestId('liste-alt-cubuk')
    expect(bar).toHaveTextContent('500 / 1.243 sipariş yüklendi')
    fireEvent.click(within(bar).getByRole('button', { name: 'Sonraki 500 siparişi yükle' }))
    await waitFor(() => expect(bar).toHaveTextContent('1.000 / 1.243 sipariş yüklendi'))
    expect(calls.some((c) => c.path === '/api/orders/' && c.search.includes('page=2') && c.search.includes('page_size=500'))).toBe(true)
  })
  it('Tedarikçiler ve Ürünler: sayfa dui-listpage, tablo doldurur, alt çubuk tek', async () => {
    mockServer((url, init) => {
      if (url.pathname === '/api/suppliers/') return { status: 200, body: { total: 1, data: [{ id: 7, name: 'Uydurma Tedarikçi' }], basis: {} } }
      if (url.pathname === '/api/products/') return { status: 200, body: { total: 1, data: [{ product_id: 9, name: 'Uydurma ürün', code: 'U1' }], counts: {}, basis: {} } }
      return happyHandler(url, init)
    })
    const t = renderApp('/tedarikciler')
    expect(await screen.findByRole('grid', { name: 'Tedarikçi listesi' })).toHaveClass('dui-table--fill')
    expect(t.container.querySelector('section.page')).toHaveClass('dui-listpage')
    expect(screen.getAllByTestId('liste-alt-cubuk')).toHaveLength(1)
    t.unmount()
    const u = renderApp('/urunler')
    expect(await screen.findByRole('grid', { name: 'Ürün listesi' })).toHaveClass('dui-table--fill')
    expect(u.container.querySelector('section.page')).toHaveClass('dui-listpage')
    expect(screen.getAllByTestId('liste-alt-cubuk')).toHaveLength(1)
  })
})

describe('Takip (KAPI): pano varyantı · telefon eylem/sekme · son alım kuralı ipucunda', () => {
  it('pano varyantı: tablolar ezilmez (kabuk sabitlenmez), gövde en az pencere kadar, altta boş şerit yok', () => {
    // Tur 49-T: hiçbir liste sayfasında kabuk pencereye sabitlenmez (pano ve düz liste aynı akış)
    expect(ui).not.toMatch(/\.dui-shell:has\(\.dui-listpage[^)]*\)\) \{[^}]*height: 100dvh;/)
    expect(ui).not.toMatch(/\.dui-shell:has\(\.dui-listpage\) \{/)
    expect(ui).toMatch(/\.dui-shell:has\(\.dui-listpage\) > \.dui-main \{[^}]*padding-bottom: 0;/)
    expect(ui).toMatch(/\.dui-listpage\.dui-listpage--pano \{[^}]*flex: 1 0 auto;/)
    // alt gezinme çubuğu varken iki varyant da onun üstünde biter
    expect(ui).toMatch(/body:has\(\.dui-thumbbar\) \.dui-shell:has\(\.dui-listpage\) > \.dui-main \{[^}]*padding-bottom: calc\(var\(--dui-thumbbar-h\)/)
  })
  it('telefonda sayfa eylemleri sarar (sağdan taşmaz), sekme şeridi tam satır ve kendi içinde kayar', () => {
    const tel = ui.slice(ui.indexOf('/* sayfa başlığı: başlık üstte, arama + eylemler altta tam genişlik */'))
    expect(tel).toMatch(/\.dui-pagehead__actions \{[^}]*flex-wrap: wrap;/)
    expect(tel).toMatch(/\.dui-pagerow \.dui-tabs \{[^}]*flex: 1 1 100%;/)
    expect(ui).toMatch(/\.dui-tabs \{[^}]*overflow-x: auto;/)
  })
  it('pano sayfaları varyantı taşır: Raporlar, Analizler sekmesi; sekmeli sayfalar (Risk, Bulgular, Teklifler) ekranı doldurur (T10C)', async () => {
    mockServer(happyHandler)
    for (const yol of ['/raporlar', '/analizler/kesfet']) {
      const r = renderApp(yol)
      await waitFor(() => expect(r.container.querySelector('main section.page')).toHaveClass('dui-listpage', 'dui-listpage--pano'))
      r.unmount()
    }
    for (const yol of ['/risk', '/bulgular', '/teklifler']) {
      const r = renderApp(yol)
      await waitFor(() => expect(r.container.querySelector('main section.page')).toHaveClass('dui-listpage', 'dui-ritim'))
      expect(r.container.querySelector('main section.page')).not.toHaveClass('dui-listpage--pano')
      expect(r.container.querySelector('[data-testid="sekme-satiri"]')).not.toBeNull()
      r.unmount()
    }
  })
  it('Kalem görünümü: son alım kuralı ayrı paragraf değil, ipucunda (ⓘ); metin ve sayaç aynı', async () => {
    mockServer((url, init) => {
      if (url.pathname === '/api/orders/items')
        return { status: 200, body: { total: 0, data: [], totals: {}, basis: { son_alim: { kural: 'k', notr_pct: 2, sayac: { karsilastirilan: 3, ilk_alim: 1, karsilastirilamaz: 1, veri_yok: 0 } } } } }
      return happyHandler(url, init)
    })
    renderApp('/siparisler?gorunum=kalem')
    const tip = await screen.findByTestId('son-alim-kurali')
    expect(tip).toHaveAttribute('role', 'tooltip')
    expect(tip.tagName).not.toBe('P')
    expect(tip.textContent).toContain('Son alım · dönemden bağımsız')
    expect(tip.textContent).toContain('3 kalemde karşılaştırıldı')
    expect(screen.getByRole('button', { name: 'Son alım kuralı' })).toBeInTheDocument()
  })
})

describe('Mesaj 10 liste ritmi (T10A): yuvalar ve yükseklik hesabı', () => {
  it('listeRitmi: 48 + (40) + 8 + [96] + [36] + tablo + 36 — 1440×900 süzgeçsiz ilk satır 224 px', () => {
    expect(listeRitmi({ pencere: 900, suzgecSatiri: false, kpi: true })).toEqual({ tabloUst: 188, tabloYuksekligi: 676, ilkSatirY: 224, gorunenSatir: 17 })
    // süzgeç etkin: satır 40 px iter, tablo 40 px kısalır
    expect(listeRitmi({ pencere: 900, suzgecSatiri: true, kpi: true })).toMatchObject({ ilkSatirY: 264, tabloYuksekligi: 636 })
    // KPI şeridi yok (ör. sekmeli sayfa): yalnız sekme satırı
    expect(listeRitmi({ pencere: 800, suzgecSatiri: false, kpi: false })).toMatchObject({ tabloUst: 92, ilkSatirY: 128, tabloYuksekligi: 672 })
    expect(listeRitmi({ pencere: 100, suzgecSatiri: true, kpi: true }).tabloYuksekligi).toBe(0)
  })

  it('ListeSayfasi: sıra kpi → satır (sol + eylem yuvası) → tablo → alt çubuk; yuva kabuk "⋯"sine sayfanın öğelerini ekler ve sahiplenir', () => {
    let sahip = 0
    const sahiplen = vi.fn(() => {
      sahip++
      return () => {
        sahip--
      }
    })
    const eylemler = (ek: { key: string; label: string; onSelect?: () => void }[] = []) => (
      <MoreMenu items={[...ek, { key: 'baglanti', label: 'Bağlantıyı kopyala', onSelect: () => {} }]} />
    )
    const { container, unmount } = render(
      <EylemYuvasiContext.Provider value={{ eylemler, sahiplen }}>
        <ListeSayfasi
          baslik="Liste"
          kpi={<div data-testid="kpi">şerit</div>}
          satir={<p data-testid="bulgu">bulgu</p>}
          eylemler={<button type="button">Excel'e aktar</button>}
          dahaFazla={[{ key: 'sayfa', label: 'Sütunlar', onSelect: () => {} }]}
          altCubuk={<ListFooter hints={[]} count="1 / 1" />}
        >
          <div className="dui-table--fill" data-testid="tablo" />
        </ListeSayfasi>
      </EylemYuvasiContext.Provider>,
    )
    const sec = container.querySelector('section') as HTMLElement
    expect(sec).toHaveClass('page', 'dui-listpage', 'dui-ritim')
    expect(sec).not.toHaveClass('dui-listpage--pano')
    expect(screen.getByRole('heading', { level: 1, name: 'Liste' })).toHaveClass('dui-pagehead__title')
    // Tur 54: liste yoğunluğunda h1 görsel olarak gizli (.dui-sr) — sayfa adı üst gezinmede
    expect([...sec.children].map((c) => c.className || c.tagName)).toEqual([
      'dui-pagehead__title dui-sr',
      'dui-ritim__kpi',
      'dui-ritim__satir',
      'dui-table--fill',
      expect.stringContaining('dui-listfoot'),
    ])
    const yuva = screen.getByTestId('sayfa-eylemleri')
    expect(yuva.parentElement).toHaveClass('dui-ritim__satir')
    expect(within(yuva).getByRole('button', { name: "Excel'e aktar" })).toBeInTheDocument()
    fireEvent.click(within(yuva).getByRole('button', { name: 'Daha fazla' }))
    expect(screen.getAllByRole('menuitem').map((m) => m.textContent)).toEqual(['Sütunlar', 'Bağlantıyı kopyala'])
    expect(sahip).toBe(1)
    unmount()
    expect(sahip).toBe(0) // sayfa gidince kabuk eylemleri üst çubuğa döner
  })

  it('CSS: yuva yükseklikleri jetonlardan, satırlar arası boşluk yok; telefonda üst çubuk eylemleri yok, etkin süzgeç satırı kısa biçimde var', () => {
    const tok = readFileSync(resolve(__dirname, '../ui/tokens.css'), 'utf8')
    expect(tok).toMatch(/--dui-kpistrip-h:\s*96px/)
    expect(tok).toMatch(/--dui-findrow-h:\s*36px/)
    expect(tok).toMatch(/--dui-listfoot-h:\s*36px/)
    expect(ui).toMatch(/\.dui-listpage\.dui-ritim \{\s*gap: 0;/)
    expect(ui).toMatch(/\.dui-ritim > \.dui-ritim__kpi \{\s*height: var\(--dui-kpistrip-h\);/)
    expect(ui).toMatch(/\.dui-ritim > \.dui-ritim__satir \{\s*height: var\(--dui-findrow-h\);/)
    expect(ui).toMatch(/\.dui-ritim > \.dui-listfoot \{\s*height: var\(--dui-listfoot-h\);/)
    expect(ui).toMatch(/\.dui-topbar__actions \{\s*display: none;/)
    // T10C: telefonda etkin süzgeç satırı GİZLENMEZ (kısa biçim) — süzülmüş liste süzgeçsiz görünmez
    expect(ui).not.toMatch(/\.dui-shell__head > \.dui-filterbar,\s*\.dui-topbar__actions \{\s*display: none;/)
    expect(ui).toMatch(/\.dui-shell__head > \.dui-filterbar \{\s*grid-column: 1 \/ -1;/)
  })

  it('kabuk: süzgeç düğmesi üst çubukta aramanın solunda; etkin süzgeçte 40 px satır açılır, yoksa hiç yok', async () => {
    mockServer(happyHandler)
    const r = renderApp('/siparisler')
    const dugme = await screen.findByRole('button', { name: /^Süzgeç/ })
    const bitis = document.querySelector('.dui-topbar__end') as HTMLElement
    const sira = [...bitis.children].map((c) => c.className)
    expect(sira.indexOf('dui-topbar__filter')).toBeGreaterThanOrEqual(0)
    expect(sira.indexOf('dui-topbar__filter')).toBeLessThan(sira.indexOf('dui-topbar__search'))
    expect(bitis.querySelector('.dui-topbar__filter')).toContainElement(dugme)
    expect(document.querySelector('.dui-filterbar')).toBeNull()
    r.unmount()
    renderApp('/siparisler?yil=2026')
    expect(await screen.findByRole('button', { name: 'Süzgeç · 1 etkin' })).toBeInTheDocument()
    const satir = document.querySelector('.dui-filterbar') as HTMLElement
    expect(satir).not.toBeNull()
    expect(within(satir).getByText('Etkin süzgeç')).toBeInTheDocument()
    expect(within(satir).getByRole('button', { name: 'Yıl: 2026' })).toBeInTheDocument()
    expect(within(satir).getByRole('button', { name: 'Temizle' })).toBeInTheDocument()
    expect(within(satir).queryByRole('button', { name: /^Süzgeç/ })).toBeNull()
  })
})
