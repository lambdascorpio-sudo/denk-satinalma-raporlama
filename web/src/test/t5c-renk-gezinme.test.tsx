import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { ADMIN, COMPANIES, KPIS, mockServer, renderApp, type Handler, bilgiMetni } from './harness'
import { NAV, YONETIM_NAV } from '../nav'
import { ANALIZ_SEKMELERI } from '../pages/AnalizlerPage'
import { firmaRenkTablosu } from '../shell/firmaRenk'
import { buildFlow } from '../pages/ozet/ParaninYolu'
import { buildComparison } from '../pages/ozet/karar'
import { parseTrend } from '../pages/ozet/veri'
import { compareState, dataYears, firmaRengiKimlikle } from '../shell/FilterBar'
import { gunFarki, sonAktarma } from '../shell/Shell'
import { buildFiyatSentence, parseFiyat } from '../pages/FiyatPage'
import { notrBandMetni } from '../pages/SiparislerPage'
import { InsightBlock, KpiTile, pickSeries, seriesTable, type InsightRow } from '../ui'

type Res = { status: number; body?: unknown; headers?: Record<string, string> }
const ok = (body: unknown): Res => ({ status: 200, body })
function handler(me: unknown = ADMIN): Handler {
  return (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(me)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/analytics/kpis':
        return ok(KPIS)
      case '/api/analytics/sankey':
        return ok([])
      case '/api/analytics/risk':
        return ok({ single_source_products: [], late_invoice_suppliers: [], old_pending_orders: [], basis: {} })
    }
    return undefined
  }
}
const loc = () => screen.getByTestId('location').textContent

// ── InsightBlock ─────────────────────────────────────────────────────────────

const row = (key: string, over: Partial<InsightRow> = {}): InsightRow => ({
  key,
  tone: 'kotu',
  sentence: `Cümle ${key}`,
  value: 1,
  unit: 'birim',
  impact_try: null,
  ratio: null,
  basis: `dayanak ${key}`,
  status: 'hesaplandi',
  ...over,
})

describe('InsightBlock', () => {
  it('dolu satır: sıra no · cümle · sayı + birim · dayanak (açılır) · eylem', () => {
    render(<InsightBlock rows={[row('a', { value: 0.7, unit: 'Mn fazla', impact_try: 700_000, coverage: 46, action: { label: 'Kanıtı aç', href: '/siparisler' } })]} />)
    const li = screen.getByRole('listitem')
    expect(within(li).getByText('Cümle a')).toBeInTheDocument()
    expect(within(li).getByText('0,7')).toBeInTheDocument()
    expect(within(li).getByText('Mn fazla')).toBeInTheDocument()
    // mesaj18: dayanak varsayılan görünümde YOK — (i) arkasında, aynı metin
    expect(li).not.toHaveTextContent('dayanak a')
    expect(within(li).getByRole('link', { name: /Kanıtı aç/ })).toHaveAttribute('href', '/siparisler')
    expect(li).toHaveTextContent(/1\s*· olumsuz/) // ton yalnız renkle değil, metinle de
    // sayı nötr; renk yalnız 8 px işarette
    expect(li.querySelector('.dui-isaret--kotu')).not.toBeNull()
    const t = within(li).getByRole('button', { name: 'Cümle a: dayanak' })
    expect(t).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(t)
    expect(t).toHaveAttribute('aria-expanded', 'true')
    const panel = screen.getByTestId('icgoru-dayanak-a')
    expect(panel).toHaveTextContent('dayanak: dayanak a')
    expect(panel).toHaveTextContent('kapsama %46')
  })

  it('hesaplanamaz: neden + kapsama yazılır, sayı ve 0 YOK, sıra numarası almaz', () => {
    render(
      <InsightBlock
        rows={[row('x', { status: 'hesaplanamaz', value: 0, reason: 'tek tedarikçi', coverage: 'kalemlerin %54’ünde var' }), row('y')]}
      />,
    )
    const [a, b] = screen.getAllByRole('listitem')
    expect(a).toHaveAttribute('data-status', 'hesaplanamaz')
    expect(a).toHaveTextContent('hesaplanamaz')
    expect(a).not.toHaveTextContent(/\b0\b/)
    fireEvent.click(within(a as HTMLElement).getByRole('button', { name: 'Cümle x: dayanak' }))
    const panel = screen.getByTestId('icgoru-dayanak-x')
    expect(panel).toHaveTextContent('hesaplanamaz · tek tedarikçi')
    expect(panel).toHaveTextContent('kalemlerin %54’ünde var')
    expect(panel).not.toHaveTextContent(/\b0\b/)
    expect(b).toHaveTextContent(/^1/) // ilk HESAPLANAN satır 1 numara
    expect(screen.getByTitle('hesaplanan / toplam')).toHaveTextContent('1 / 2')
  })

  it('kilitli: gereken sütun + nasıl yüklenir; sayı yok', () => {
    render(<InsightBlock rows={[row('k', { status: 'kilitli', column: 'Söz verilen teslim tarihi', value: 5 })]} />)
    const li = screen.getByRole('listitem')
    expect(li).toHaveAttribute('data-status', 'kilitli')
    expect(li).toHaveTextContent('kilitli')
    expect(li).not.toHaveTextContent('5')
    fireEvent.click(within(li).getByRole('button', { name: 'Cümle k: dayanak' }))
    const panel = screen.getByTestId('icgoru-dayanak-k')
    expect(panel).toHaveTextContent('Söz verilen teslim tarihi sütunu gelince açılır')
    expect(panel).toHaveTextContent('nasıl yüklenir')
    expect(panel).not.toHaveTextContent('5')
  })

  it('veri yok (satır): hesaplandı ama sayı yok → taralı çip; sıra numarası ve ton rengi almaz, 0 yazmaz', () => {
    render(<InsightBlock rows={[row('v', { value: null, reason: 'bu dönemde kaydı yok' }), row('d', { value: 2 })]} />)
    const [a, b] = screen.getAllByRole('listitem')
    expect(a).toHaveAttribute('data-status', 'veri-yok')
    expect(within(a as HTMLElement).getByText('veri yok')).toHaveClass('dui-nodata')
    fireEvent.click(within(a as HTMLElement).getByRole('button', { name: 'Cümle v: dayanak' }))
    expect(screen.getByTestId('icgoru-dayanak-v')).toHaveTextContent('bu dönemde kaydı yok')
    expect(a).not.toHaveTextContent(/\d/)
    expect(b).toHaveTextContent(/^1/)
    expect(screen.getByTitle('hesaplanan / toplam')).toHaveTextContent('1 / 2')
  })

  it('veri yok: null ve boş dizi aynı hâl — 0 ya da boş liste gösterilmez', () => {
    const { rerender } = render(<InsightBlock rows={null} />)
    expect(screen.getByTestId('icgoru-veri-yok')).toHaveTextContent('veri yok')
    expect(screen.queryByRole('list')).toBeNull()
    rerender(<InsightBlock rows={[]} />)
    expect(screen.getByTestId('icgoru-veri-yok')).toBeInTheDocument()
  })

  it('varsayılan ilk 3 görünür (mesaj18), "Tümü (N)" hepsini açar; sıra GİRDİ sırası (bileşen sıralamaz)', () => {
    // bilerek etkiye göre ters sıra: bileşen yeniden sıralarsa test kırılır
    const rows = [1, 2, 3, 4, 5, 6, 7].map((i) => row(`r${i}`, { impact_try: i * 1000, value: i }))
    const { rerender } = render(<InsightBlock rows={rows} />)
    const names = () => screen.getAllByRole('listitem').map((li) => li.querySelector('.dui-insight__sentence')?.getAttribute('title'))
    expect(names()).toEqual(['Cümle r1', 'Cümle r2', 'Cümle r3'])
    fireEvent.click(screen.getByRole('button', { name: /Tümü \(7\)/ }))
    expect(names()).toEqual(['Cümle r1', 'Cümle r2', 'Cümle r3', 'Cümle r4', 'Cümle r5', 'Cümle r6', 'Cümle r7'])
    fireEvent.click(screen.getByRole('button', { name: /İlk 3/ }))
    expect(screen.getAllByRole('listitem')).toHaveLength(3)
    // çağıran sınırı değiştirebilir (eski 5'li davranış korunur)
    rerender(<InsightBlock rows={rows} max={5} />)
    expect(names()).toEqual(['Cümle r1', 'Cümle r2', 'Cümle r3', 'Cümle r4', 'Cümle r5'])
  })

  it('dikkat tonu (turuncu fırsat/dikkat): ayrı ton sınıfı ve ekran okuyucu metni', () => {
    render(<InsightBlock rows={[row('f', { tone: 'dikkat', value: 11.9, unit: 'Mn TRY fırsat' })]} />)
    const li = screen.getByRole('listitem')
    expect(li).toHaveClass('dui-insight__row--dikkat')
    expect(li).toHaveAttribute('data-tone', 'dikkat')
    expect(li).toHaveTextContent(/1\s*· dikkat · fırsat/)
  })

  it('güvenli eylem: uygulama dışı / javascript: adresi bağlantı olmaz', () => {
    render(<InsightBlock rows={[row('a', { action: { label: 'Dış', href: 'https://ornek.test' } }), row('b', { action: { label: 'Kötü', href: 'javascript:alert(1)' } })]} />)
    expect(screen.queryByRole('link')).toBeNull()
  })

  it('ui katmanı alan sözcüğü içermez (satınalma/ürün/tedarikçi yok)', () => {
    const src = readFileSync(resolve(__dirname, '../ui/InsightBlock.tsx'), 'utf8')
    expect(src).not.toMatch(/satınalma|satinalma|ürün|urun|tedarikçi|tedarikci|sipariş|siparis|firma/i)
  })
})

// ── Tek dönem kuralı (X1/X2) ─────────────────────────────────────────────────

describe('Tek dönem: önceki dönem yokken fark oku/rengi çizilmez', () => {
  it('KpiTile: karşılaştırma yoksa ok, fark metni, gölge çubuk yok', () => {
    const { container } = render(<KpiTile label="Harcama" value="373,9" unit="Mn TRY" compare={{ available: false }} />)
    expect(container.querySelector('.dui-kpi__ghost')).toBeNull()
    expect(container.querySelector('.dui-delta, [class*="delta"]')).toBeNull()
    expect(container).not.toHaveTextContent(/[+−]%/)
    expect(container).toHaveTextContent('önceki dönem: veri yok')
  })

  it('Özet karşılaştırması: önceki yıl verisi boşsa fark üretilmez', () => {
    const cur = parseTrend([
      { month: '2026-01', total_spend: 100, order_count: 1 },
      { month: '2026-02', total_spend: 200, order_count: 2 },
    ])
    const c = buildComparison(2026, cur, parseTrend([]), null, null)
    expect(c.spend).toBeNull()
  })
})

describe('Karşılaştır çipi (X1): önceki yıl verisi yoksa kilitli', () => {
  const Y = (ms: string[]) => dataYears(ms.map((m) => ({ month: m, total_spend: 1, order_count: 1 })))
  const KILIT = 'önceki yıl verisi yok · ay/çeyrek ya da firma seçin'
  it('tek dönem (yalnız 2026): yıl seçili de olsa, seçili olmasa da kilitli', () => {
    expect(compareState(2026, Y(['2026-01', '2026-07']))).toEqual({ locked: true, text: KILIT })
    expect(compareState(null, Y(['2026-01']))).toEqual({ locked: true, text: KILIT })
  })
  it('önceki yıl kaydı varsa açık; sıfır siparişli ay yıl sayılmaz', () => {
    expect(compareState(2026, Y(['2025-03', '2026-01']))).toEqual({ locked: false, text: '2025, aynı aylar' })
    expect(dataYears([{ month: '2025-01', order_count: 0 }, { month: '2026-01', order_count: 3 }])).toEqual(new Set([2026]))
  })
  it('ekran: karşılaştırma yapılamıyorken kabuk çubuğunda Karşılaştır HİÇ görünmez (Tur 6 H6); yapılabiliyorsa görünür', async () => {
    mockServer((url, init) =>
      url.pathname === '/api/analytics/monthly-trend' ? ok([{ month: '2026-02', total_spend: 5, order_count: 2 }]) : handler()(url, init),
    )
    const { unmount } = renderApp('/ozet?yil=2026')
    await screen.findByRole('article', { name: 'Harcama' })
    await waitFor(() => expect(screen.getByRole('article', { name: 'Harcama' })).toHaveTextContent('önceki dönem: veri yok'))
    expect(bilgiMetni(screen.getByRole('article', { name: 'Harcama' }))).toContain('Önceki yıl verisi yok; fark çizilmez.')
    expect(screen.queryByTestId('karsilastir')).toBeNull()
    expect(document.querySelector('.dui-fbar')).not.toHaveTextContent(/Karşılaştır|önceki yıl verisi yok/)
    unmount()
    mockServer((url, init) =>
      url.pathname === '/api/analytics/monthly-trend'
        ? ok([{ month: '2025-02', total_spend: 5, order_count: 2 }, { month: '2026-02', total_spend: 5, order_count: 2 }])
        : handler()(url, init),
    )
    renderApp('/ozet?yil=2026')
    await waitFor(() => expect(screen.getByTestId('karsilastir')).toHaveTextContent('2025, aynı aylar'))
  })
  it('Özet tek dönemde kilitli dil: KPI nedeni, karar cümlesi, aylık lejant ve alt not; fark/gölge yok', async () => {
    mockServer((url, init) =>
      url.pathname === '/api/analytics/monthly-trend' ? ok([{ month: '2026-02', total_spend: 5, order_count: 2 }]) : handler()(url, init),
    )
    renderApp('/ozet')
    const spend = await screen.findByRole('article', { name: 'Harcama' })
    // Tur 94-C B2: "Tüm dönemler"de rozet ve cümle eki yok; neden (i) içinde kalır.
    // bilgiMetni (i)'yi açıp kapatır = DOM değişikliği; waitFor içinde çağrılırsa kendi MutationObserver'ını tetikler,
    // mikro görev döngüsü veri yanıtlarını ve zaman aşımını aç bırakır (test sonsuza asılır). Önce kilit durumu beklenir.
    const aylik = await screen.findByRole('region', { name: 'Aylık harcama' })
    await waitFor(() => {
      expect(aylik).toHaveTextContent('önceki yıl verisi yok · gölge çizilmez')
      expect(screen.getByTestId('karar-cumlesi')).toBeInTheDocument()
    })
    expect(bilgiMetni(spend)).toContain('Önceki yıl verisi yok; fark çizilmez.')
    expect(spend).not.toHaveTextContent('önceki dönem: veri yok')
    expect(document.body).not.toHaveTextContent(/yıl seç/)
    expect(screen.getByTestId('karar-cumlesi')).not.toHaveTextContent(/önceki (dönem|yıl)/)
    expect(aylik).toHaveTextContent('önceki yıl verisi yok, fark çizilmez.')
    expect(aylik.querySelector('.dui-bars__ghost, .dui-legend-box--ghost')).toBeNull()
  })
})

// ── Firma renk tablosu (X7) ──────────────────────────────────────────────────

describe('Firma rengi kararlı', () => {
  const F = (id: number, total_spend: number | null = 0) => ({ id, name: `Firma ${id}`, code: `F${id}`, total_spend })

  it('HARCAMA sırası (tüm dönem): en çok harcayan 1. renk; liste sırası değişse de aynı sonuç; eşitlikte kimlik', () => {
    const a = firmaRenkTablosu([F(3, 500), F(1, 100), F(2, 900), F(4, 100)])
    const b = firmaRenkTablosu([F(4, 100), F(2, 900), F(1, 100), F(3, 500)])
    expect([...a.entries()].sort()).toEqual([...b.entries()].sort())
    expect(['Firma 2', 'Firma 3', 'Firma 1', 'Firma 4'].map((n) => a.get(n))).toEqual([0, 1, 2, 3])
  })

  it('ilk 7 renkli (cat-1..7), kalanı "Diğer" gri — döngü yok; harcaması bilinmeyen en sonda', () => {
    const t = firmaRenkTablosu([...Array.from({ length: 13 }, (_, i) => F(i + 1, (i + 1) * 10)), F(99, null)])
    expect([13, 12, 11, 10, 9, 8, 7].map((i) => t.get(`Firma ${i}`))).toEqual([0, 1, 2, 3, 4, 5, 6])
    expect([6, 1, 99].map((i) => t.get(`Firma ${i}`))).toEqual(['diger', 'diger', 'diger'])
  })

  it('grafikte iki seri asla aynı rengi paylaşmaz: çakışan ikinci seri "Diğer" grisine iner', () => {
    const table = new Map<string, 0 | 1>([
      ['X', 0],
      ['Y', 0],
      ['Z', 1],
    ])
    const shown = pickSeries(['X', 'Y', 'Z', 'Yok'], table)
    expect([...shown.values()]).toEqual([0, 'diger', 1, 'diger'])
  })

  it('akış haritası: firma düğümü tablodaki rengini taşır, "Diğer N firma" gri', () => {
    const table = seriesTable(['A', 'B', 'C', 'D', 'E', 'F', 'G'])
    const rows = ['A', 'B', 'C', 'D', 'E', 'F', 'G'].map((c, i) => ({ company: c, category: 'k', supplier: 'T', value: 100 - i }))
    const flow = buildFlow(rows, 'gizle', table)
    const tone = (label: string) => flow.nodes.find((n) => n.label === label)?.tone
    expect(tone('A')).toBe(0)
    expect(tone('E')).toBe(4)
    expect(tone('Diğer 2 firma')).toBe('diger')
    expect(buildFlow(rows, 'gizle').nodes.every((n) => n.tone === undefined)).toBe(true) // tablo yoksa nötr
  })
})

// ── Gezinme 12 → 9 + Analizler merkezi ───────────────────────────────────────

describe('Gezinme ve Analizler merkezi', () => {
  // Tur 6 K1 (mesaj8 kabuk-ust-cubuk): 9 öğe 3 grupta; geniş çubukta açık, dar çubukta grup düğmesi + menü (CSS kırılımı)
  it('üst çubuk: 3 grup; 12 öğenin tamamı gezinmede; grup menüsü aynı öğeler; yönetim bağlantıları kullanıcı menüsünde', async () => {
    const user = userEvent.setup()
    mockServer(handler())
    renderApp('/ozet')
    const nav = await screen.findByRole('navigation', { name: 'Ana gezinme' })
    expect(within(nav).getAllByRole('button').map((b) => b.textContent)).toEqual(['İzle · Özet', 'Kayıtlar', 'Analiz'])
    const labels = within(nav)
      .getAllByRole('link')
      .map((a) => a.textContent ?? '')
    expect(labels).toEqual(NAV.map((n) => n.label))
    await user.click(within(nav).getByRole('button', { name: 'Kayıtlar' }))
    expect(within(within(nav).getByRole('list', { name: 'Kayıtlar' })).getAllByRole('link').map((a) => a.textContent)).toEqual(['Talepler', 'Siparişler', 'Tedarikçiler', 'Ürünler', 'Teklifler'])
    expect(labels).toEqual(['Özet', 'Açık siparişler', 'Bulgular', 'Risk', 'Talepler', 'Siparişler', 'Tedarikçiler', 'Ürünler', 'Teklifler', 'Analizler', 'Ekip', 'Raporlar']) // Tur 31-B: Ekip (mesaj21)
    expect(screen.queryByRole('group', { name: 'Yönetim' })).toBeNull() // çubukta değil
    await user.click(screen.getByRole('button', { name: /Kullanıcı menüsü/ }))
    const admin = screen.getByRole('group', { name: 'Yönetim' })
    expect(within(admin).getAllByRole('link').map((a) => a.textContent)).toEqual(YONETIM_NAV.map((n) => n.label))
  })

  it('izleyici yönetim bağlantılarını görmez', async () => {
    const user = userEvent.setup()
    mockServer(handler({ ...ADMIN, role: 'viewer' }))
    renderApp('/ozet')
    await screen.findByRole('navigation', { name: 'Ana gezinme' })
    await user.click(screen.getByRole('button', { name: /Kullanıcı menüsü/ }))
    expect(screen.getByRole('button', { name: 'Çıkış' })).toBeInTheDocument()
    expect(screen.queryByRole('group', { name: 'Yönetim' })).toBeNull()
  })

  it('gezinmede olmayan ekran yok: her çubuk öğesi ve her sekme gerçek bir ekran açar', async () => {
    mockServer(handler())
    const paths = [...NAV.map((n) => `/${n.path}`), ...ANALIZ_SEKMELERI.map((s) => `/analizler/${s.path}`)]
    for (const p of paths) {
      const { unmount } = renderApp(p)
      await screen.findByRole('navigation', { name: 'Ana gezinme' })
      expect(screen.queryByText('Bu adreste bir sayfa yok.')).toBeNull()
      expect(screen.queryByText('Analizler altında bu adla bir sekme yok.')).toBeNull()
      unmount()
    }
  })

  it('Analizler: 10 sekme (yalnız var olan ekranlar; Tur 5 E2a + E2b + Mesaj 29 Nakliye); /analizler ilk sekmeye, sorgu korunarak', async () => {
    expect(ANALIZ_SEKMELERI.map((s) => s.label)).toEqual(['Harcama', 'Fiyat', 'Nakit ve vade', 'Tedarikçi portföyü', 'Nakliye', 'Performans', 'Süreç ve uyum', 'Keşfet', 'Veri kapsamı', 'Geniş analizler'])
    mockServer(handler())
    renderApp('/analizler?yil=2026&firma=3')
    await waitFor(() => expect(loc()).toBe('/analizler/harcama?yil=2026&firma=3'))
    const sub = await screen.findByRole('navigation', { name: 'Analizler' })
    const tabs = within(sub).getAllByRole('link')
    expect(tabs.map((a) => a.textContent)).toEqual(ANALIZ_SEKMELERI.map((s) => s.label))
    expect(tabs[0]).toHaveAttribute('aria-current', 'page')
    expect(tabs[2]).toHaveAttribute('href', '/analizler/nakit-vade?firma=3&yil=2026') // süzgeç sekmeler arasında taşınır
    // üst çubukta Analiz grubu etkin, etikette sayfa adı; grup menüsünde Analizler etkin (Tur 6 K1)
    const nav = screen.getByRole('navigation', { name: 'Ana gezinme' })
    expect(within(nav).getByRole('button', { name: 'Analiz · Analizler' }).closest('li')?.className).toContain('dui-navgroup--on')
    expect(within(nav).getByRole('link', { name: 'Analizler' })).toHaveAttribute('aria-current', 'page')
  })

  it.each([
    ['/analiz', '/analizler/harcama'],
    ['/performans', '/analizler/performans'],
    ['/mali-isler', '/analizler/nakit-vade'],
    ['/kesfet', '/analizler/kesfet'],
    ['/veri-kapsami', '/analizler/veri-kapsami'],
  ])('eski adres %s → %s (sorgu dizesi korunur)', async (eski, yeni) => {
    mockServer(handler())
    renderApp(`${eski}?yil=2026&firma=3&boyut=alan:masraf`)
    await waitFor(() => expect(loc()).toBe(`${yeni}?yil=2026&firma=3&boyut=alan:masraf`))
  })

  it('bilinmeyen sekme uydurma ekran açmaz', async () => {
    mockServer(handler())
    renderApp('/analizler/olmayan-sekme') // listede olmayan sekme
    expect(await screen.findByText('Analizler altında bu adla bir sekme yok.')).toBeInTheDocument()
  })
})

// ── Tur 6 H4: kabuk eksikleri (K1) + sayfa satırı (K3) + telefon çip satırı + tek eşik metni ─────────────────────

const RISK_DOLU = {
  single_source_products: [],
  late_invoice_suppliers: [],
  old_pending_orders: [],
  totals: { single_source_products: { count: 30 }, late_invoice_suppliers: { count: 25 }, gecikmis_kalem: { durum: 'kilitli', count: null } },
  basis: { old_pending_orders: { order_count: 40 } },
}
function h4Handler(opts: { me?: unknown; risk?: unknown; runs?: unknown } = {}): Handler {
  const base = handler(opts.me ?? ADMIN)
  return (url, init) => {
    if (url.pathname === '/api/analytics/risk' && opts.risk !== undefined) return ok(opts.risk)
    if (url.pathname === '/api/analytics/uyum' && opts.risk !== undefined) return ok({ onaysiz: { siparis: 7 } })
    if (url.pathname === '/api/import/runs' && opts.runs !== undefined) return ok(opts.runs)
    return base(url, init)
  }
}
const cssDosya = (ad: string) => readFileSync(resolve(__dirname, ad), 'utf8')
const detayOf = (parts: ReturnType<typeof buildFiyatSentence>, text: string) => {
  const p = parts.find((x) => typeof x !== 'string' && x.text === text)
  return p && typeof p !== 'string' ? String(p.detail ?? '') : ''
}

describe('Tur 6 H4 — üst çubuk: Risk sayacı, veri tazeliği, Ctrl K, firma rengi', () => {
  it('Risk sayacı = Risk ekranının işlem sekmelerinin toplamı (T10C: 40 + 25 + 30 + onay kaydı boş 7); Risk öğesinde ve İzle grup düğmesinde', async () => {
    mockServer(h4Handler({ risk: RISK_DOLU }))
    renderApp('/siparisler')
    await waitFor(() => expect(screen.getAllByTestId('risk-sayac').length).toBeGreaterThan(0))
    const riskLink = screen.getAllByRole('link', { name: /^Risk/ })[0]
    expect(riskLink).toHaveTextContent('Risk102')
    const izle = document.querySelector('[data-navgroup="izle"]') as HTMLElement
    expect(within(izle).getByTestId('risk-sayac')).toHaveTextContent('102')
  })

  it('risk verisi eksikse sayaç HİÇ çizilmez (0 yazılmaz)', async () => {
    mockServer(h4Handler())
    renderApp('/siparisler')
    await screen.findAllByRole('link', { name: 'Siparişler' })
    await new Promise((r) => setTimeout(r, 50))
    expect(screen.queryByTestId('risk-sayac')).toBeNull()
  })

  it('veri tazeliği: son GERÇEK içe aktarma (deneme ve hiçbir satırı değiştirmeyen koşu atlanır); kayıt yoksa gösterilmez', async () => {
    const simdi = new Date()
    const ts = `${simdi.getFullYear()}-${String(simdi.getMonth() + 1).padStart(2, '0')}-${String(simdi.getDate()).padStart(2, '0')} 08:00:00`
    const runs = {
      toplam: 3,
      kayitlar: [
        { id: 3, ts, dry_run: true, eklenen: 9, guncellenen: 0 },
        { id: 2, ts, dry_run: false, eklenen: 0, guncellenen: 0 },
        { id: 1, ts: '2026-01-02 10:00:00', dry_run: false, eklenen: 5, guncellenen: 1 },
      ],
    }
    expect(sonAktarma(runs)?.getDate()).toBe(2)
    expect(sonAktarma({ kayitlar: [] })).toBeNull()
    expect(sonAktarma({ kayitlar: [{ ts: 'bozuk', dry_run: false, eklenen: 1 }] })).toBeNull()
    // Tur 14F: "tüm veriyi sıfırla" sonrası geçmiş kalır ama veri yoktur → sıfırlamadan önceki aktarma sayılmaz
    expect(sonAktarma(runs, { sifirlama: { islem: 'sifirla', zaman: '2026-01-03T09:00:00' } })).toBeNull()
    expect(sonAktarma(runs, { sifirlama: { islem: 'sifirla', zaman: '2026-01-01T09:00:00' } })?.getDate()).toBe(2)
    expect(sonAktarma(runs, { sifirlama: null })?.getDate()).toBe(2)
    expect(gunFarki(new Date(2026, 8, 24, 23, 0), new Date(2026, 8, 27, 1, 0))).toBe(3)
    expect(gunFarki(new Date(2026, 8, 28), new Date(2026, 8, 27))).toBe(0)

    mockServer(h4Handler({ runs: { toplam: 1, kayitlar: [{ id: 1, ts, dry_run: false, eklenen: 2, guncellenen: 0 }] } }))
    renderApp('/siparisler')
    expect(await screen.findByTestId('veri-tazeligi')).toHaveTextContent('Veri bugün')
  })

  it('izleyicide içe aktarma kaydı istenmez, tazelik çizilmez', async () => {
    const { calls } = mockServer(h4Handler({ me: { ...ADMIN, role: 'viewer' } }))
    renderApp('/siparisler')
    await screen.findAllByRole('link', { name: 'Siparişler' })
    await new Promise((r) => setTimeout(r, 50))
    expect(calls.some((c) => c.path === '/api/import/runs')).toBe(false)
    expect(screen.queryByTestId('veri-tazeligi')).toBeNull()
  })

  it('Ctrl K → Ara ekranı (süzgeç sorgusu korunur), arama kutusu odakta', async () => {
    mockServer(h4Handler())
    renderApp('/siparisler?yil=2026')
    await screen.findAllByRole('link', { name: 'Siparişler' })
    fireEvent.keyDown(document, { key: 'k', ctrlKey: true })
    await waitFor(() => expect(loc()).toBe('/ara?yil=2026'))
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('searchbox')))
    expect(screen.getByRole('link', { name: 'Ara' })).toHaveAttribute('aria-keyshortcuts', 'Control+K')
  })

  it('firma çipi X7 firma rengini taşır (grafiklerle aynı tablo)', async () => {
    mockServer(h4Handler())
    renderApp('/siparisler?firma=5')
    const cip = await screen.findByRole('button', { name: 'Firma: BS — Beş Ltd.' })
    expect(cip.querySelector('.dui-swatch')).toHaveClass('dui-stackbar__seg--1')
    expect(firmaRengiKimlikle(COMPANIES).get(3)).toBe(0)
  })
})

describe('Tur 6 H4 — sayfa satırı (K3) ve metinler', () => {
  it('ritim belirteçleri: sayfa satırı 48 belirteçten, .page aralığı --dui-main-gap, süzgeç çubuğu 44 içinde', () => {
    const tokens = cssDosya('../ui/tokens.css')
    const ui = cssDosya('../ui/ui.css')
    expect(tokens).toMatch(/--dui-pagerow-h:\s*48px/)
    expect(ui).toMatch(/\.dui-pagerow\s*\{[^}]*min-height:\s*calc\(var\(--dui-pagerow-h\) - 2 \* var\(--dui-space-2\)\)/)
    expect(cssDosya('../styles/app.css')).toMatch(/\.page\s*\{[^}]*gap:\s*var\(--dui-main-gap\)/)
    expect(ui).toMatch(/\.dui-filterbar\s*\{[^}]*padding:\s*5px var\(--dui-page-pad\)/)
  })

  it('Siparişler: arama araç satırında, tablo çatısının solunda (Tur 67-B, karar); özet cümlesi ve "Ayrıntı" yok', async () => {
    mockServer(h4Handler())
    renderApp('/siparisler')
    // Tur 67-B (karar: "info yazısını kaldır, arama ile sağdaki filtre sütun butonlarıyla aynı sıraya"): özet cümlesi
    // satırda yok (sayılar kartlarda); arama kutusu araç satırının arama yuvasında, tek kutu
    const kutu = await screen.findByRole('textbox', { name: 'Siparişlerde ara' })
    const yuva = kutu.closest('[data-yuva="arama"]') as HTMLElement | null
    expect(yuva).not.toBeNull()
    const satir = yuva!.closest('.dui-ritim__satir') as HTMLElement
    expect(satir).not.toBeNull()
    expect(within(satir).queryByTestId('bulgu-satiri')).toBeNull()
    expect(within(satir).queryByTestId('bulgu-ayrinti')).toBeNull()
    expect(within(satir).queryByRole('button', { name: 'Durum kuralı' })).toBeNull()
    // sıra: arama yuvası çatı yuvasından ÖNCE
    const cati = satir.querySelector('[data-yuva="cati"]')
    expect(cati).not.toBeNull()
    expect(yuva!.compareDocumentPosition(cati!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(kutu.closest('.dui-tarama__kutu')).not.toBeNull()
    expect(screen.getAllByRole('textbox', { name: 'Siparişlerde ara' })).toHaveLength(1)
    const suzgec = document.querySelector('[data-yuva="suzgec"]') as HTMLElement | null
    if (suzgec) expect(within(suzgec).queryByRole('textbox', { name: 'Siparişlerde ara' })).toBeNull()
    expect(document.querySelector('.page > p.dui-sentence__rule')).toBeNull()
  })

  it('telefonda sayfa içi çip satırları (Keşfet Görünüm seçicileri) gizlenmez; yalnız genel süzgeç çubuğunun çipleri', () => {
    const ui = cssDosya('../ui/ui.css')
    const telefon = [...ui.matchAll(/@media \(max-width: 767px\) \{([\s\S]*?)\n\}/g)].map((m) => m[1]).join('\n')
    expect(telefon).not.toMatch(/(^|\n)\s*\.dui-fbar__items\s*\{\s*display:\s*none/)
    expect(telefon).toMatch(/\.dui-fbar > \.dui-fbar__items,\s*\.dui-fbar__end\s*\{\s*display:\s*none/)
  })

  it('tek eşik: Fiyat "son alıma göre pahalı" açıklaması sunucu kuralını yazar (koda eşik yazılmaz)', () => {
    const f = parseFiyat({ onceki_alim: { kalem: 4, karsilastirilan: 10, kural: 'SUNUCU-KURALI > %7 (±%7 nötr)' } })
    expect(f).not.toBeNull()
    const d = detayOf(buildFiyatSentence(f as NonNullable<typeof f>), '4 kalem')
    expect(d).toContain('Kural: SUNUCU-KURALI > %7 (±%7 nötr)')
    expect(d).not.toMatch(/en az %1/)
    const g = parseFiyat({ onceki_alim: { kalem: 4, karsilastirilan: 10 } })
    expect(detayOf(buildFiyatSentence(g as NonNullable<typeof g>), '4 kalem')).toContain('Kural sunucudan gelmedi')
  })

  it('Siparişler son alım lejantı nötr bandı sunucu sabitinden yazar (notr_pct); gelmezse sayı uydurmaz', () => {
    expect(notrBandMetni(2)).toBe('±%2 nötr (sınır dahil)')
    expect(notrBandMetni(2.5)).toBe('±%2,5 nötr (sınır dahil)')
    expect(notrBandMetni(null)).toBe('nötr bant sunucudan gelmedi')
  })
})
