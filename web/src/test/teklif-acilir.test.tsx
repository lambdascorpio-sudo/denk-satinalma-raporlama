/** Tur 79: Teklifler açılır satırı (DataTable `satirAyrinti`): tıklama ve klavye paneli açar, birden çok açık kalır, satır
 *  kümesinden düşen kapanır; panelde kazanan üstte, kaybeden altta, rozet ve fark; Aynı talep açılımı. Uydurma veri. */
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, mockServer, renderApp } from './harness'
import { DataTable, type Column } from '../ui'
import { DurumRozeti, GRUP_VARSAYILAN, TEKLIF_SEKME, panelTeklifleri, parseSummary, teklifKartlari } from '../pages/TekliflerPage'

interface R {
  id: string
  ad: string
}
const KOLON: Column<R>[] = [{ key: 'ad', header: 'Ad', cell: (r) => r.ad, width: '200px' }]
const satirlar = (...ad: string[]): R[] => ad.map((x) => ({ id: x, ad: x }))
const tablo = (rows: R[], onOpen?: (r: R) => void) => (
  <DataTable rows={rows} columns={KOLON} rowKey={(r) => r.id} label="Deneme" onOpen={onOpen} satirAyrinti={(r) => <button type="button">{`panel ${r.ad}`}</button>} />
)

describe('DataTable satirAyrinti', () => {
  it('tıklama paneli açar, onOpen çağrılmaz, aria-expanded değişir, birden çok açık kalır', () => {
    const onOpen = vi.fn()
    render(tablo(satirlar('a', 'b'), onOpen))
    const a = screen.getByText('a').closest('[role=row]') as HTMLElement
    expect(a).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(a)
    expect(a).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('panel a')).toBeInTheDocument()
    fireEvent.click(screen.getByText('b'))
    expect(screen.getByText('panel a')).toBeInTheDocument()
    expect(screen.getByText('panel b')).toBeInTheDocument()
    expect(onOpen).not.toHaveBeenCalled()
    fireEvent.click(a)
    expect(screen.queryByText('panel a')).toBeNull()
  })

  it('klavye: Enter ve → açar, ← kapatır; paneldeki tuş üst tabloya kaçmaz, Esc kapatır', () => {
    render(tablo(satirlar('a', 'b')))
    const grid = screen.getByRole('grid', { name: 'Deneme' })
    fireEvent.keyDown(grid, { key: 'Enter' })
    expect(screen.getByText('panel a')).toBeInTheDocument()
    fireEvent.keyDown(grid, { key: 'ArrowLeft' })
    expect(screen.queryByText('panel a')).toBeNull()
    fireEvent.keyDown(grid, { key: 'ArrowRight' })
    const d = screen.getByText('panel a')
    fireEvent.keyDown(d, { key: 'j' })
    expect(grid.getAttribute('aria-activedescendant')).toMatch(/r0$/)
    fireEvent.keyDown(d, { key: 'Escape' })
    expect(screen.queryByText('panel a')).toBeNull()
  })

  it('satır kümesinden düşen satırın paneli kapanır, geri gelince kapalı kalır', () => {
    const { rerender } = render(tablo(satirlar('a', 'b')))
    fireEvent.click(screen.getByText('a'))
    rerender(tablo(satirlar('b')))
    expect(screen.queryByText('panel a')).toBeNull()
    rerender(tablo(satirlar('a', 'b')))
    expect(screen.getByText('a')).toBeInTheDocument()
    expect(screen.queryByText('panel a')).toBeNull()
  })

  it('satırlar bir an boşalınca (yeniden yükleme) açık panel kapanmaz', () => {
    const { rerender } = render(tablo(satirlar('a', 'b')))
    fireEvent.click(screen.getByText('a'))
    rerender(tablo([]))
    rerender(tablo(satirlar('a', 'b')))
    expect(screen.getByText('panel a')).toBeInTheDocument()
  })

  it('dar kipte gizlenen sütunlar panelin üstünde yazılır', () => {
    const kolonlar: Column<R>[] = [
      { key: 'ad', header: 'Ad', cell: (r) => r.ad, compact: 'id' },
      { key: 'not', header: 'Not', cell: (r) => `not ${r.ad}`, compact: 'detail' },
    ]
    render(<DataTable rows={satirlar('a')} columns={kolonlar} rowKey={(r) => r.id} label="Dar" fit fitWidth={600} satirAyrinti={(r) => <span>{`panel ${r.ad}`}</span>} />)
    expect(screen.queryByText('not a')).toBeNull()
    fireEvent.click(screen.getByText('a'))
    const blok = screen.getByLabelText('Satır ayrıntısı')
    expect(blok).toHaveTextContent('Not')
    expect(blok).toHaveTextContent('not a')
    expect(blok.compareDocumentPosition(screen.getByText('panel a')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('satirAyrinti yoksa eski davranış: onOpen, aria-expanded yok', () => {
    const onOpen = vi.fn()
    render(<DataTable rows={satirlar('a')} columns={KOLON} rowKey={(r) => r.id} label="Deneme" onOpen={onOpen} />)
    const a = screen.getByText('a').closest('[role=row]') as HTMLElement
    expect(a).not.toHaveAttribute('aria-expanded')
    fireEvent.click(a)
    expect(onOpen).toHaveBeenCalledTimes(1)
  })
})

const q = (id: number, durum: string, price: number, ek: Record<string, unknown> = {}) => ({
  id, supplier_id: id, supplier_name: `Uyd ${id}`, price, currency: 'TRY', quote_date: '2026-03-01', durum, durum_neden: null, fark_kazanana_pct: null, bagli_siparis: [], is_winner: durum === 'kazandi', is_lowest: false, excluded_reason: null, ticari_sartlar: {}, ...ek,
})

describe('Teklif paneli verisi', () => {
  it('sıra kazanan → kaybeden → karar yok; yanıt sırasından bağımsız', () => {
    const r = panelTeklifleri({ quotes: [q(1, 'karar_yok', 5), q(2, 'kaybetti', 20), q(3, 'kazandi', 15), q(4, 'kaybetti', 16)] })
    expect(r.map((x) => x.id)).toEqual(['3', '4', '2', '1'])
  })

  it('konsolide: aynı satırlar birleşir, siparişler tekilleşir; fiyat ya da tarih farkı ayrı kalır; bilinmeyen birleşmez', () => {
    const s = (id: number) => ({ id, order_no: `S${id}` })
    const ayni = { supplier_id: 7, supplier_name: 'Uyd Yedi', is_lowest: true, fark_kazanana_pct: -5 }
    const r = panelTeklifleri({
      quotes: [
        q(1, 'kaybetti', 10, { ...ayni, bagli_siparis: [s(1), s(2)] }),
        q(2, 'kaybetti', 10, { ...ayni, bagli_siparis: [s(2), s(3)] }),
        q(3, 'kaybetti', 10, ayni),
        q(4, 'kaybetti', 10, { ...ayni, quote_date: '2026-03-02' }),
        q(5, 'kaybetti', 11, { ...ayni, is_lowest: false }),
        q(6, 'kazandi', 12, { supplier_id: 8, supplier_name: 'Uyd Sekiz' }),
        q(7, 'kazandi', 12, { supplier_id: 8, supplier_name: 'Uyd Sekiz' }),
        q(8, 'karar_yok', null as unknown as number, { supplier_id: 9, supplier_name: 'Uyd Dokuz' }),
        q(9, 'karar_yok', null as unknown as number, { supplier_id: 9, supplier_name: 'Uyd Dokuz' }),
      ],
    })
    expect(r.map((x) => [x.id, x.adet])).toEqual([['6', 2], ['1', 3], ['4', 1], ['5', 1], ['8', 1], ['9', 1]])
    const birlesik = r.find((x) => x.id === '1')
    expect(birlesik?.siparisler.map((x) => x.id)).toEqual([1, 2, 3])
    expect(birlesik?.enDusuk).toBe(true)
    expect(birlesik?.fark).toBe(-5)
    expect(r.find((x) => x.id === '5')?.enDusuk).toBe(false)
  })

  it('konsolide: birim, miktar ya da hariç nedeni farklı satır birleşmez', () => {
    const ortak = { supplier_id: 7, supplier_name: 'Uyd Yedi', unit: 'AD', quantity: 10 }
    const r = panelTeklifleri({
      quotes: [
        q(1, 'kaybetti', 10, ortak),
        q(2, 'kaybetti', 10, ortak),
        q(3, 'kaybetti', 10, { ...ortak, unit: 'KG' }),
        q(4, 'kaybetti', 10, { ...ortak, quantity: 20 }),
        q(5, 'kaybetti', 10, { ...ortak, excluded_reason: 'uyd neden' }),
      ],
    })
    expect(r.map((x) => [x.id, x.adet])).toEqual([['1', 2], ['3', 1], ['4', 1], ['5', 1]])
  })

  it('özet dayanağı: kapsam dışı evrak yüzünden gruba girmeyen teklif sayısı kartta yazılır, yoksa yazılmaz', () => {
    const grupKarti = (raw: unknown) => teklifKartlari({ s: parseSummary(raw), loading: false, farkEtkin: false, onFark: () => undefined, lock: null }).find((c) => c.id === 'grup') as unknown as { context?: string }
    expect(grupKarti({ basis: { evrak_kapsami: { dusen_teklif: 4 } } }).context).toContain('4 teklif kapsam dışı evrak tipine bağlı olduğu için grupta yok')
    expect(grupKarti({ basis: { evrak_kapsami: { dusen_teklif: 0 } } }).context).toBe('firma + talep no + ürün')
    expect(grupKarti({ basis: {} }).context).toBe('firma + talep no + ürün')
  })

  it('kart ve süzgeç: Kaybeden teklif KPI sunucu sayısı, Kaybedenler süzgeci, seçilen tedarikçi varsayılan', () => {
    const s = parseSummary({ kaybeden_teklif: 7, kaybeden_grup: 3 })
    const kart = teklifKartlari({ s, loading: false, farkEtkin: false, onFark: () => undefined, lock: null }).find((c) => c.id === 'kaybeden-teklif') as unknown as { value?: string; context?: string }
    expect(kart?.value).toBe('7')
    expect(kart?.context).toContain('3 grupta')
    expect(TEKLIF_SEKME.find((t) => t.key === 'kaybeden_var')?.label).toBe('Kaybedenler')
    expect(GRUP_VARSAYILAN).toContain('secilen_tedarikci')
  })
})

describe('Teklifler sayfasında açılır satır', () => {
  const grup = {
    key: 'K1', product_code: 'UYD-1', product_name: 'Uyd Ürün', product_id: 5, currency: 'TRY', quote_count: 2, supplier_count: 2, status: 'computed', link_status: 'linked', kaybeden_sayisi: 1, bagli_siparisler: [{ id: 9, order_no: 'S9' }],
  }
  const sunucu = (quotes: unknown[] = [q(2, 'kaybetti', 12, { fark_kazanana_pct: 20 }), q(1, 'kazandi', 10, { bagli_siparis: [{ id: 9, order_no: 'S9' }] })]) =>
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/quotes/comparisons') return { status: 200, body: { data: [grup], total: 1, page: 1 } }
      if (url.pathname === '/api/quotes/comparisons/K1')
        return {
          status: 200,
          body: {
            group: grup,
            quotes,
            basis: {},
            ayni_talep: [{ key: 'K2', product_code: 'UYD-2', product_name: 'Uyd İkinci', quote_count: 3, supplier_count: 2, last_quote_date: '2026-03-02' }],
          },
        }
      if (url.pathname === '/api/orders/9/teklif-karsilastirma') return { status: 200, body: { sutunlar: [], satirlar: [], karsilastirma_var: false } }
      return undefined
    })

  it('satır tıklaması paneli açar: kazanan üstte, rozetler, Ayrıntı çekmeceyi açar, aynı talep listesi açılır', async () => {
    sunucu()
    renderApp('/teklifler')
    const hucre = await screen.findByText('Uyd Ürün')
    fireEvent.click(hucre.closest('[role=row]') as HTMLElement)
    const panel = await screen.findByTestId('teklif-paneli')
    const tablo = await within(panel).findByRole('grid', { name: 'Grubun teklifleri' })
    const sira = within(tablo).getAllByRole('row').slice(1).map((r) => r.textContent ?? '')
    expect(sira[0]).toContain('Uyd 1')
    expect(sira[0]).toContain('Kazanan')
    expect(sira[1]).toContain('Uyd 2')
    expect(sira[1]).toContain('Kaybeden')
    expect(sira[1]).toContain('%20')
    fireEvent.click(within(panel).getByTestId('teklif-paneli-ayni-talep'))
    expect(await within(panel).findByText('Uyd İkinci')).toBeInTheDocument()
    fireEvent.click(within(panel).getByTestId('teklif-paneli-ayrinti'))
    await waitFor(() => expect(screen.getByTestId('teklif-grubu')).toBeInTheDocument())
  })

  it('panel yeniden bağlanınca (sanal pencere) "Aynı talep" açık kalır', async () => {
    sunucu()
    renderApp('/teklifler')
    const satir = async () => (await screen.findByText('Uyd Ürün')).closest('[role=row]') as HTMLElement
    fireEvent.click(await satir())
    const panel = await screen.findByTestId('teklif-paneli')
    fireEvent.click(await within(panel).findByTestId('teklif-paneli-ayni-talep'))
    expect(await within(panel).findByText('Uyd İkinci')).toBeInTheDocument()
    fireEvent.click(await satir())
    await waitFor(() => expect(screen.queryByTestId('teklif-paneli')).toBeNull())
    fireEvent.click(await satir())
    expect(await within(await screen.findByTestId('teklif-paneli')).findByText('Uyd İkinci')).toBeInTheDocument()
  })

  it('panel konsolide: "× N", ilk 2 sipariş + "N daha", üst bilgi ham satır ve tedarikçi sayar, en düşük kaybeden rozeti', async () => {
    const kazanan = (id: number, sip: number) => q(id, 'kazandi', 12, { supplier_id: 1, supplier_name: 'Uyd Kazanan', bagli_siparis: [{ id: sip, order_no: `S${sip}` }] })
    const kaybeden = (id: number) => q(id, 'kaybetti', 10, { supplier_id: 2, supplier_name: 'Uyd Kaybeden', is_lowest: true, fark_kazanana_pct: -16.7 })
    sunucu([kazanan(1, 21), kazanan(2, 22), kazanan(3, 23), kazanan(4, 24), kaybeden(5), kaybeden(6), q(7, 'kaybetti', 15, { supplier_id: 3, supplier_name: 'Uyd Pahali', fark_kazanana_pct: 25 })])
    renderApp('/teklifler')
    fireEvent.click((await screen.findByText('Uyd Ürün')).closest('[role=row]') as HTMLElement)
    const panel = await screen.findByTestId('teklif-paneli')
    const tablo = await within(panel).findByRole('grid', { name: 'Grubun teklifleri' })
    const sira = within(tablo).getAllByRole('row').slice(1).map((r) => (r.textContent ?? '').replace(/\s+/g, ' '))
    expect(sira).toHaveLength(3)
    expect(within(panel).getByTestId('teklif-paneli-ozet')).toHaveTextContent('7 satır, 3 tedarikçi')
    expect(sira[0]).toContain('Uyd Kazanan × 4')
    expect(sira[0]).toContain('S21 · S22 · 2 daha')
    expect(sira[0]).not.toContain('S23')
    expect(sira[1]).toContain('Uyd Kaybeden × 2')
    expect(sira[1]).toContain('Kaybeden · en düşük')
    expect(sira[1]).toContain('−%16,7')
    expect(sira[2]).toContain('Uyd Pahali')
    expect(sira[2]).not.toContain('×')
    expect(sira[2]).not.toContain('en düşük')
  })
})

describe('Teklif durum rozeti', () => {
  it('rozet sarmalanmaz (telefon kartı kenarı kırpmasın), neden ipucu rozetin içinde kalır', () => {
    const { container } = render(<DurumRozeti durum="kaybetti" neden="fiyat yüksek" enDusuk />)
    expect(container.firstElementChild).toHaveClass('dui-badge')
    expect(screen.getByTitle('fiyat yüksek')).toHaveTextContent('Kaybeden · en düşük')
  })
})
