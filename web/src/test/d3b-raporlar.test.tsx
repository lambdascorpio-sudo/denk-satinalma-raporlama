import { describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { ADMIN, COMPANIES, excelOgesi, mockServer, renderApp, type Handler } from './harness'
import { BASKI_PARCA, MQ_PANEL_DAR, MQ_PANEL_TEK, tabloBloklari } from '../pages/raporlar/RaporOlusturucuPage'
import { dayanakMetni, fmtOlcu, karsilastirmaDayanak, katalogOku, sonucOku, tabanDegistir, tanimJson, tanimOku, BOS_TANIM } from '../pages/raporlar/veri'
import { GroupTable, printChunks } from '../ui/GroupTable'
import { render } from '@testing-library/react'

const ok = (body: unknown) => ({ status: 200, body })

const KATALOG = {
  tabanlar: [
    { key: 'kalem', title: 'Kalem', kilitli: null },
    { key: 'siparis', title: 'Sipariş', kilitli: null },
    { key: 'urun', title: 'Ürün', kilitli: null },
    { key: 'tedarikci', title: 'Tedarikçi', kilitli: null },
    { key: 'firma', title: 'Firma', kilitli: null },
    { key: 'teklif', title: 'Teklif', kilitli: 'Teklif tabanı — sonraki tur' },
  ],
  boyutlar: [
    { dim: 'firma', title: 'Firma', source: 'standart' },
    { dim: 'ay', title: 'Ay (sipariş onay)', source: 'standart' },
  ],
  olculer: [
    { key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para', kilitli: null },
    { key: 'otif', title: 'OTIF %', additive: false, bicim: 'yuzde', kilitli: null },
    { key: 'onceki_alim_pct', title: 'Önceki alıma göre %', additive: false, bicim: null, kilitli: 'Önceki alıma göre % — sonraki tur' },
  ],
  yetki_notu: 'alıcının veri yetkisiyle: rapor çalıştıranın firma ve veri yetkisi uygulanır',
}

const SONUC = {
  ad: 'Rapor',
  taban: { key: 'tedarikci', title: 'Tedarikçi' },
  sutunlar: [{ key: 'tedarikci', title: 'Tedarikçi', tur: 'text' }],
  gruplar: [{ dim: 'firma', title: 'Firma' }],
  olculer: [{ key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para' }],
  satirlar: [
    { tur: 'grup', seviye: 0, etiket: 'Firma <b>Bir</b>', degerler: { harcama: 3_300_000 }, kalem: 5, satir: 2 },
    { tur: 'satir', hucreler: { tedarikci: 'Ted A' }, degerler: { harcama: 3_000_000 }, kalem: 3 },
    { tur: 'satir', hucreler: { tedarikci: 'Ted B' }, degerler: { harcama: 300_000 }, kalem: 2 },
    { tur: 'grup', seviye: 0, etiket: 'Firma Iki', degerler: { harcama: null }, kalem: 1, satir: 1 },
    { tur: 'satir', hucreler: { tedarikci: 'Ted C' }, degerler: { harcama: null }, kalem: 1 },
  ],
  toplam: { degerler: { harcama: 3_300_000 }, kalem: 6, siparis: 4, satir: 3 },
  para_birimleri: [
    { para_birimi: 'TL', tutar: 3_300_000, tl: 3_300_000, kalem: 5, kur_yok: 0 },
    { para_birimi: 'USD', tutar: 5, tl: null, kalem: 1, kur_yok: 1 },
  ],
  pivot: {
    satir: { title: 'Firma' },
    sutun: { title: 'Ay (sipariş onay)' },
    deger: { key: 'harcama', title: 'Harcama', additive: true, bicim: 'para' },
    sutunlar: [
      { etiket: '2025-01', toplam: 1_000_000 },
      { etiket: '2025-02', toplam: 2_300_000 },
    ],
    satirlar: [{ etiket: 'Firma Bir', toplam: 3_300_000, hucreler: [1_000_000, 2_300_000] }],
    toplam: 3_300_000,
    kesilen_satir: 0,
    para_birimleri: [{ para_birimi: 'USD', tutar: 5, tl: null, kalem: 1, kur_yok: 1 }],
  },
  karsilastirma: {
    boyut: 'Firma',
    olcu: { key: 'harcama', title: 'Harcama', bicim: 'para' },
    c1: { bas: '2025-01-01', bit: '2025-03-31' },
    c2: { bas: '2024-01-01', bit: '2024-03-31' },
    kilit: 'Ç2 döneminde veri yok — fark çizilmez',
    satirlar: [{ etiket: 'Firma Bir', c1: 1_000_000, c2: null, fark: null, degisim_pct: null }],
    toplam: { c1: 1_000_000, c2: null, fark: null, degisim_pct: null, kalem_c1: 4, kalem_c2: 0, n_c1: 3, n_c2: 0, kur_yok_c1: 1, kur_yok_c2: 0 },
    toplanabilir: true,
  },
  dayanak: {
    satir: 3, kesilen_satir: 0, kalem: 6, siparis: 4, kur_yok: 1, tutar_bos: 0, kalemsiz_siparis: 0,
    suzgec: { yil: 2025 }, yetki: 'alıcının veri yetkisiyle: rapor çalıştıranın firma ve veri yetkisi uygulanır',
  },
  uyarilar: [],
}

function handler(calls: URL[] = []): Handler {
  return (url) => {
    calls.push(url)
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/raporlar/katalog':
        return ok(KATALOG)
      case '/api/raporlar/calistir':
        return ok(SONUC)
      case '/api/raporlar':
        return ok([
          { id: 7, name: 'Benim raporum', taban: 'firma', owner: 'admin', mine: true, shared: false, last_run_at: '2026-09-25 14:20:00', dropped: 0, tanim: null },
          { id: 8, name: 'Paylaşılan', taban: 'kalem', owner: 'elif', mine: false, shared: true, last_run_at: null, dropped: 2, tanim: null },
        ])
    }
    return undefined
  }
}

describe('Rapor motoru — istemci', () => {
  it('ayrıştırma: veri yok 0 değil; bloklar üst düzey grup başına (baskıda bölünmez)', () => {
    const s = sonucOku(SONUC)
    expect(s).not.toBeNull()
    if (!s) return
    expect(fmtOlcu(null, 'para')).toBe('veri yok')
    const b = tabloBloklari(s)
    expect(b).toHaveLength(2)
    expect(b[0]?.rows).toHaveLength(3)
    expect(b[0]?.rows[0]?.group).toBe(0)
    expect(b[1]?.rows[1]?.cells).toContain('veri yok')
    expect(dayanakMetni(s)).toMatch(/1 kalem kur yok, TL toplamından hariç/)
    expect(dayanakMetni(s)).toMatch(/alıcının veri yetkisiyle/)
  })

  it('tanım JSON: süzgeç kabuktan, pivot/karşılaştırma yalnız seçiliyse', () => {
    const j = JSON.parse(tanimJson(BOS_TANIM, { firma: 3, yil: 2025, f: ['evrak_tipi:PO001'] })) as Record<string, unknown>
    expect(j.suzgec).toEqual({ firma: 3, yil: 2025, f: ['evrak_tipi:PO001'] })
    expect('pivot' in j).toBe(false)
    expect('karsilastirma' in j).toBe(false)
  })

  it('oluşturucu: gruplu tablo, ara toplam, pivot, kilitli karşılaştırmada fark yok; DB metni kaçışlı', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp('/raporlar/yeni?yil=2025&gorunum=gelismis')
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    expect(within(tablo).getByText('Firma <b>Bir</b> · 2 satır')).toBeInTheDocument() // HTML olarak işlenmez
    expect(tablo.querySelectorAll('tbody.dui-gtable__block')).toHaveLength(2)
    expect(within(tablo).getByText(/Dayanak: 3 satır/)).toBeInTheDocument()
    expect(within(tablo).getByText(/Süzgeç: yil 2025/)).toBeInTheDocument()
    const pivot = screen.getByRole('table', { name: 'Çapraz tablo' })
    expect(within(pivot).getAllByText('3,3 Mn TL').length).toBeGreaterThan(0)
    expect(screen.getByText('Bu dönemde veri yok — fark çizilmez')).toBeInTheDocument()
    const kars = screen.getByRole('table', { name: 'Karşılaştırma tablosu' })
    expect(within(kars).queryByText(/[+−-]?%[0-9]/)).toBeNull()
    // B5: karşılaştırma baskıda başlık + süzgeç (thead, her sayfada) ve dönem başına dayanak (tfoot)
    const kbas = kars.querySelector('thead .dui-gtable__caption')
    expect(kbas?.textContent).toMatch(/Karşılaştırma · Harcama · Önceki dönem 01.01.2025 – 31.03.2025 · Bu dönem 01.01.2024 – 31.03.2024 · Süzgeç: yil 2025/)
    expect(kars.querySelector('tfoot')?.textContent).toMatch(/Dayanak: Önceki dönem 4 kalem \(sayı 3 kayıttan\), 1 kalem kur yok, TL toplamından hariç · Bu dönem 0 kalem/)
    // teklif tabanı ve Python ölçüsü kilitli
    expect(screen.getByRole('option', { name: 'Teklifler · sonraki tur' })).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: /Önceki alıma göre %/ })).toBeDisabled()
    // istek süzgeci adresten taşır
    const run = calls.find((u) => u.pathname === '/api/raporlar/calistir')
    expect(JSON.parse(run?.searchParams.get('tanim') ?? '{}').suzgec).toEqual({ firma: null, yil: 2025, f: [] })
    // Excel bağlantısı aynı tanımla
    const excel = excelOgesi()
    expect(excel.getAttribute('data-url')).toContain('/api/raporlar/excel?tanim=')
  })

  it('oluşturucu: grup seçimi yeni tanımla çalıştırır', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp('/raporlar/yeni?gorunum=gelismis')
    const sel = await screen.findByRole('combobox', { name: '1. ayırım' })
    fireEvent.change(sel, { target: { value: 'ay' } })
    await waitFor(() => {
      const son = calls.filter((u) => u.pathname === '/api/raporlar/calistir').at(-1)
      expect(JSON.parse(son?.searchParams.get('tanim') ?? '{}').gruplar).toEqual(['ay'])
    })
  })

  it('kütüphane (Mesaj 28): kayıtlı raporlar Raporlarım altında rozetle, paylaşılanda sil yok; şablonlar Gelişmiş içinde', async () => {
    mockServer(handler())
    renderApp('/raporlar')
    // Mesaj 39: kayıtlılar "Raporlarım" görünümünde; silme yalnız "Kayıtlıları yönet" kipinde (satırda ikinci hedef yok)
    fireEvent.click(await screen.findByRole('radio', { name: 'Raporlarım' }))
    expect(await screen.findByText('Benim raporum')).toBeInTheDocument()
    expect(screen.getByText(/elif paylaştı · 2 süzgeç uygulanmaz/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Benim raporum: sil' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Kayıtlıları yönet' }))
    expect(screen.getByRole('button', { name: 'Benim raporum: sil' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Paylaşılan: sil' })).toBeNull()
    // şablonlar "Yeni rapor › Şablondan" (eski Gelişmiş)
    expect(screen.getByText('Firma × ay harcama')).toBeInTheDocument()
    expect(screen.getByText('Şablondan')).toBeInTheDocument()
  })

  it('B4: uzun grup baskıda parçalara bölünür, grup başlığı her parçada tekrarlanır (ilk sayfa boş kalmaz)', () => {
    const rows = [
      { key: 'g0', group: 0 as const, cells: ['Grup A', '10'] },
      ...Array.from({ length: 5 }, (_, i) => ({ key: `a${i}`, cells: [`a${i}`, '1'] })),
      { key: 'g1', group: 1 as const, cells: ['Alt B', '5'] },
      ...Array.from({ length: 5 }, (_, i) => ({ key: `b${i}`, cells: [`b${i}`, '1'] })),
    ]
    const p = printChunks({ key: 'k', rows }, 4)
    expect(p.map((x) => x.rows.length)).toEqual([4, 4, 4])
    expect(p[0]?.repeat).toEqual([])
    expect(p[1]?.repeat.map((r) => r.key)).toEqual(['g0'])            // a3… parçası: üst grup başlığı
    expect(p[2]?.repeat.map((r) => r.key)).toEqual(['g0', 'g1'])      // b2… parçası: iki düzey başlık
    expect(printChunks({ key: 'k', rows }, undefined)).toHaveLength(1)  // parçalama istenmezse tek blok
    const { container } = render(<GroupTable label="t" head={['Ad', 'Değer']} blocks={[{ key: 'k', rows }]} printChunk={4} />)
    expect(container.querySelectorAll('tbody.dui-gtable__block')).toHaveLength(3)
    // ilk parça akar (ilk sayfa boş kalmaz); sonraki grup parçaları bütün tutulur
    expect([...container.querySelectorAll('tbody')].map((t) => t.classList.contains('dui-gtable__block--flow'))).toEqual([true, false, false])
    const tekrar = container.querySelectorAll('tr.dui-gtable__repeat')
    expect(tekrar).toHaveLength(3)
    expect(tekrar[0]?.textContent).toContain('Grup A (devam)')
    expect(BASKI_PARCA).toBeGreaterThan(0)
    const css = readFileSync(resolve(__dirname, '../ui/print.css'), 'utf8')
    expect(css).toMatch(/\.dui-gtable__repeat\s*{\s*display:\s*none/)                // ekranda gizli
    expect(css).toMatch(/\.dui-gtable__block--flow\s*{\s*break-inside:\s*auto/)
    expect(css).toMatch(/@media print[\s\S]*\.dui-gtable__repeat\s*{\s*display:\s*table-row/) // baskıda görünür
  })

  it('B5: karşılaştırma dayanağı dönem başına kalem, kayıt ve kur yok taşır', () => {
    const s = sonucOku(SONUC)
    expect(s && karsilastirmaDayanak(s)).toMatch(/Önceki dönem 4 kalem \(sayı 3 kayıttan\), 1 kalem kur yok.*Bu dönem 0 kalem.*Yetki: alıcının veri yetkisiyle/)
  })

  it('B8: kayıtlı rapor rapor kimliğiyle çalışır; son çalıştırma (sahibi) gösterilir', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp('/raporlar/7?gorunum=gelismis')
    // last_run_at SQLite datetime('now') = UTC saklanır → yerel saatle gösterilir (Tur 17F Ek)
    const yerel = new Date(Date.UTC(2026, 8, 25, 14, 20)).toLocaleString('tr-TR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })
    expect(await screen.findByText((t) => t.includes(`Son çalıştırma (sahibi): ${yerel}`))).toBeInTheDocument()
    await waitFor(() => {
      const run = calls.filter((u) => u.pathname === '/api/raporlar/calistir').at(-1)
      expect(run?.searchParams.get('rapor_id')).toBe('7')
    })
    expect(excelOgesi().getAttribute('data-url')).toContain('rapor_id=7')
  })

  it('Tur 6 K5 (mesaj8 r3): üç bölge — sol ve sağ panel yapışık, kendi kayar; orta sonuç çubuğu yapışık; baskıda yok', async () => {
    mockServer(handler())
    renderApp('/raporlar/yeni?gorunum=gelismis')
    await screen.findByRole('table', { name: 'Rapor tablosu' })
    const sol = screen.getByRole('complementary', { name: 'Kaynak ve dönem' })
    const sag = screen.getByRole('complementary', { name: 'Sayılar ve gösterim' })
    for (const p of [sol, sag]) expect(p).toHaveClass('dui-sidenav-layout__side', 'dui-noprint')
    const yerlesim = sol.parentElement as HTMLElement
    expect(yerlesim).toHaveClass('dui-sidenav-layout', 'dui-sidenav-layout--uc')
    expect(yerlesim).not.toHaveClass('dui-sidenav-layout--dar')
    const orta = yerlesim.querySelector(':scope > .dui-sidenav-layout__main') as HTMLElement
    // DOM sırası: sol · orta · sağ
    expect(Array.from(yerlesim.children)).toEqual([sol, orta, sag])
    expect(within(orta).getByRole('table', { name: 'Rapor tablosu' })).toBeInTheDocument()
    expect(within(sol).getByRole('combobox', { name: 'Neyin raporu' })).toBeInTheDocument()
    expect(within(sol).getByRole('combobox', { name: '1. ayırım' })).toBeInTheDocument()
    expect(within(sag).getByRole('radiogroup', { name: 'Grafik türü' })).toBeInTheDocument()
    expect(within(sol).queryByRole('radiogroup', { name: 'Grafik türü' })).toBeNull()
    // orta bölgenin sonuç çubuğu
    const bar = within(orta).getByRole('status', { name: 'Sonuç özeti' })
    expect(bar).toHaveClass('dui-sidenav-layout__bar', 'dui-noprint')
    expect(bar).toHaveTextContent(/satır/)
    // sol panel 48 px şeride daralır ve geri açılır
    fireEvent.click(within(sol).getByRole('button', { name: 'Kaynak ve dönem panelini daralt' }))
    const dar = await screen.findByRole('complementary', { name: 'Kaynak ve dönem' })
    expect(dar).toHaveClass('dui-sidenav-layout__side--dar')
    expect(yerlesim).toHaveClass('dui-sidenav-layout--dar')
    expect(within(dar).queryByRole('combobox', { name: 'Neyin raporu' })).toBeNull()
    fireEvent.click(within(dar).getByRole('button', { name: 'Kaynak ve dönem panelini aç' }))
    expect(await within(screen.getByRole('complementary', { name: 'Kaynak ve dönem' })).findByRole('combobox', { name: 'Neyin raporu' })).toBeInTheDocument()
    // CSS: Tur 61-C (ekran kuralı "sayfa içinde kayan kutu YOK") — panel kendi içinde kaymaz, sayfayla akar; 48 px şerit;
    // dar ekranda tek sütun; baskıda paneller ve çubuk yok
    const forms = readFileSync(resolve(__dirname, '../ui/forms.css'), 'utf8')
    const kural = forms.match(/\.dui-sidenav-layout__side\s*{([^}]*)}/)?.[1] ?? ''
    expect(kural).toMatch(/align-content:\s*start/)
    expect(kural).not.toMatch(/overflow|max-height|position:\s*sticky/)
    expect(forms).toMatch(/\.dui-sidenav-layout--uc\s*{\s*grid-template-columns:\s*240px minmax\(0, 1fr\) 240px/)
    expect(forms).toMatch(/\.dui-sidenav-layout--uc\.dui-sidenav-layout--dar\s*{\s*grid-template-columns:\s*48px minmax\(0, 1fr\) 240px/)
    expect(forms).toMatch(/\.dui-sidenav-layout__bar\s*{\s*position:\s*sticky/)
    expect(forms).toMatch(/@media \(max-width: 1023px\)[\s\S]*\.dui-sidenav-layout__side\s*{\s*position:\s*static;\s*max-height:\s*none/)
    const baski = readFileSync(resolve(__dirname, '../ui/print.css'), 'utf8')
    expect(baski).toMatch(/@media print[\s\S]*\.dui-sidenav-layout__side,\s*\.dui-sidenav-layout__bar\s*{\s*display:\s*none !important/)
  })

  it('Tur 6 K5: 1280 ve altında sol panel varsayılan daraltılmış; 1023 altında daraltma yok (tek sütun)', async () => {
    const mq = (eslesen: string[]) =>
      vi.stubGlobal('matchMedia', (q: string) => ({ matches: eslesen.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
    mq([MQ_PANEL_DAR])
    mockServer(handler())
    const r1 = renderApp('/raporlar/yeni?gorunum=gelismis')
    await screen.findByRole('table', { name: 'Rapor tablosu' })
    expect(screen.getByRole('complementary', { name: 'Kaynak ve dönem' })).toHaveClass('dui-sidenav-layout__side--dar')
    r1.unmount()
    mq([MQ_PANEL_DAR, MQ_PANEL_TEK])
    renderApp('/raporlar/yeni?gorunum=gelismis')
    await screen.findByRole('table', { name: 'Rapor tablosu' })
    const sol = screen.getByRole('complementary', { name: 'Kaynak ve dönem' })
    expect(sol).not.toHaveClass('dui-sidenav-layout__side--dar')
    expect(within(sol).queryByRole('button', { name: /panelini daralt/ })).toBeNull()
    vi.unstubAllGlobals()
  })

  it('A4 baskı kuralları: yatay, başlık her sayfada, grup bölünmez, satır içi stil yok', () => {
    const css = readFileSync(resolve(__dirname, '../ui/print.css'), 'utf8')
    expect(css).toMatch(/size:\s*A4 landscape/)
    expect(css).toMatch(/thead\s*{\s*display:\s*table-header-group/)
    // Tur 88-P tasarımı: toplam yalnız son sayfada (devam sayfasında tekrar etmez)
    expect(css).toMatch(/tfoot\s*{\s*display:\s*table-row-group/)
    expect(css).toMatch(/\.dui-gtable__block\s*{\s*break-inside:\s*avoid/)
    const tsx = readFileSync(resolve(__dirname, '../ui/GroupTable.tsx'), 'utf8')
    expect(tsx).not.toMatch(/style=/)
  })
})

// ── G4: teklif tabanı (web) — sunucu `rapor_motoru` teklif beyaz listesi, kur kuralı, 10× şüpheli/belirsiz ─────────
const KATALOG_T = {
  ...KATALOG,
  tabanlar: [...KATALOG.tabanlar.filter((t) => t.key !== 'teklif'), { key: 'teklif', title: 'Teklif', kilitli: null }],
  teklif: {
    boyutlar: [
      { dim: 'firma', title: 'Firma', source: 'standart' },
      { dim: 'para_birimi', title: 'Para birimi', source: 'standart' },
      { dim: 'talep_no', title: 'Talep no (firma içinde)', source: 'standart' },
    ],
    olculer: [
      { key: 'teklif_sayisi', title: 'Teklif sayısı', additive: true, bicim: 'sayi', kilitli: null },
      { key: 'teklif_tutari', title: 'Teklif tutarı (TRY, kur çevrimli)', additive: true, bicim: 'para', kilitli: null },
    ],
    kur_kurali: 'kur: aynı firma + talep no + para birimindeki siparişin kuru; bulunamazsa kur yok.',
  },
}
const T_TANIM = { taban: 'teklif', gruplar: ['para_birimi'], olculer: ['teklif_tutari'], siralama: { alan: 'olcu:teklif_tutari', yon: 'azalan' }, grafik: 'cubuk', suzgec: { firma: null, yil: null, f: [] } }
const SONUC_T = {
  ad: 'Teklif raporu',
  taban: { key: 'teklif', title: 'Teklif' },
  kayit_birimi: 'teklif',
  sutunlar: [
    { key: 'talep_no', title: 'Talep no', tur: 'text' },
    { key: 'para_birimi', title: 'Para birimi', tur: 'text' },
  ],
  gruplar: [{ dim: 'para_birimi', title: 'Para birimi' }],
  olculer: [{ key: 'teklif_tutari', title: 'Teklif tutarı (TRY, kur çevrimli)', additive: true, bicim: 'para' }],
  satirlar: [
    { tur: 'grup', seviye: 0, etiket: 'TL', degerler: { teklif_tutari: 900 }, kalem: 6, satir: 1 },
    { tur: 'satir', hucreler: { talep_no: 'T-1', para_birimi: 'TL' }, degerler: { teklif_tutari: 900 }, kalem: 6 },
    { tur: 'grup', seviye: 0, etiket: 'EUR', degerler: { teklif_tutari: 300 }, kalem: 3, satir: 1 },
    { tur: 'satir', hucreler: { talep_no: 'T-2', para_birimi: 'EUR' }, degerler: { teklif_tutari: 300 }, kalem: 3 },
  ],
  toplam: { degerler: { teklif_tutari: 1200 }, kalem: 9, siparis: null, satir: 2 },
  para_birimleri: [
    { para_birimi: 'TL', tutar: 900, tl: 900, kalem: 6, kur_yok: 0, supheli: 3, supheli_tutar: 50000, belirsiz: 0, belirsiz_tutar: null },
    { para_birimi: 'EUR', tutar: 10, tl: 300, kalem: 3, kur_yok: 1, supheli: 0, supheli_tutar: null, belirsiz: 2, belirsiz_tutar: 700 },
  ],
  pivot: null,
  karsilastirma: null,
  dayanak: {
    satir: 2, kesilen_satir: 0, teklif: 9, kalem: 9, siparis: null, kur_yok: 1, tutar_bos: 0, doviz_teklif: 3,
    supheli_teklif: 3, supheli_tutar: { TL: 50000 }, belirsiz_teklif: 2, belirsiz_tutar: { EUR: 700 },
    suphe_kurali: 'grupta 3’ten az pozitif fiyatlı teklif varken en yüksek/en düşük 10×’u aşarsa belirsiz',
    kur_kurali: 'kur: aynı firma + talep no + para birimindeki siparişin kuru; bulunamazsa kur yok.',
    suzgec: {}, yetki: 'alıcının veri yetkisiyle: rapor çalıştıranın firma ve veri yetkisi uygulanır',
  },
  uyarilar: [],
}
function handlerT(calls: URL[] = [], sonuc: unknown = SONUC_T): Handler {
  const base = handler([])
  return (url, init) => {
    if (url.pathname === '/api/raporlar/katalog') return ok(KATALOG_T)
    if (url.pathname === '/api/raporlar/calistir') {
      calls.push(url)
      const t = JSON.parse(url.searchParams.get('tanim') ?? '{}') as { taban?: string }
      return ok(t.taban === 'teklif' ? sonuc : SONUC)
    }
    if (url.pathname === '/api/raporlar') return ok([{ id: 9, name: 'Teklif raporu', taban: 'teklif', owner: 'admin', mine: true, shared: false, last_run_at: null, dropped: 0, tanim: T_TANIM }])
    return base(url, init)
  }
}
const sonTanim = (calls: URL[]) => JSON.parse(calls.at(-1)?.searchParams.get('tanim') ?? '{}') as Record<string, unknown>

describe('G4 · teklif tabanı (web)', () => {
  it('tanım: teklif tabanında alan süzgeci, pivot ve karşılaştırma GİTMEZ; taban değişimi beyaz listeye indirger', () => {
    const k = katalogOku(KATALOG_T)
    expect(k).not.toBeNull()
    if (!k) return
    const kars = { c1: { bas: 'a', bit: 'b' }, c2: { bas: 'c', bit: 'd' } }
    const t = tabanDegistir({ ...BOS_TANIM, gruplar: ['ay', 'firma'], pivot: { satir: 'firma', sutun: 'ay', deger: 'harcama' }, karsilastirma: kars }, 'teklif', k)
    expect(t).toMatchObject({ taban: 'teklif', gruplar: ['firma'], olculer: ['teklif_sayisi'], siralama: { alan: 'olcu:teklif_sayisi' }, pivot: null, karsilastirma: null })
    const j = JSON.parse(tanimJson({ ...t, pivot: { satir: 'firma', sutun: 'ay', deger: 'x' }, karsilastirma: kars }, { firma: 3, yil: 2025, f: ['evrak_tipi:K02'] })) as Record<string, unknown>
    expect(j.suzgec).toEqual({ firma: 3, yil: 2025, f: [] })
    expect('pivot' in j).toBe(false)
    expect('karsilastirma' in j).toBe(false)
    // geri dönüş: sipariş tabanında teklif ölçüsü düşer, varsayılan ölçü
    expect(tabanDegistir(t, 'firma', k)).toMatchObject({ taban: 'firma', olculer: ['harcama'], siralama: { alan: 'olcu:harcama' } })
    expect(tanimOku(T_TANIM)?.taban).toBe('teklif')
  })

  it('oluşturucu: "Teklif" seçilince yalnız teklif boyut/ölçüleri; sipariş ölçüsü gönderilmez; pivot/karşılaştırma yok', async () => {
    const calls: URL[] = []
    mockServer(handlerT(calls))
    renderApp('/raporlar/yeni?yil=2025&gorunum=gelismis')
    await screen.findByRole('table', { name: 'Rapor tablosu' })
    fireEvent.change(screen.getByRole('combobox', { name: 'Neyin raporu' }), { target: { value: 'teklif' } })
    await waitFor(() => expect(sonTanim(calls).taban).toBe('teklif'))
    const t = sonTanim(calls)
    expect(t.olculer).toEqual(['teklif_sayisi'])
    expect('pivot' in t).toBe(false)
    // Tur 49-Q: sipariş sayısı teklif raporunda SEÇİLEMEZ ama görünür (soluk + nedeni); gönderilmez (yukarıda olculer)
    expect(screen.getByRole('checkbox', { name: /Harcama/ })).toBeDisabled()
    expect(screen.getAllByText(/Teklifler raporunda yok — "Sipariş satırları" raporuna geç/).length).toBeGreaterThan(1)
    expect(screen.getByRole('checkbox', { name: 'Teklif sayısı' })).toBeChecked()
    expect(screen.queryByRole('checkbox', { name: 'Çapraz tablo ekle' })).toBeNull()
    expect(screen.queryByRole('checkbox', { name: 'Önceki dönemle karşılaştır' })).toBeNull()
    const g1 = screen.getByRole('combobox', { name: '1. ayırım' })
    expect(within(g1).getByRole('option', { name: 'Talep no (firma içinde)' })).toBeInTheDocument()
    expect(within(g1).queryByRole('option', { name: 'Ay (sipariş onay)' })).toBeNull()
    fireEvent.click(screen.getByRole('checkbox', { name: 'Teklif tutarı (TRY, kur çevrimli)' }))
    await waitFor(() => expect(sonTanim(calls).olculer).toEqual(['teklif_sayisi', 'teklif_tutari']))
    expect(screen.getAllByText(/Tekliflerde karşılaştırma, çapraz tablo ve alan daraltma yok./)[0]).toHaveTextContent(/Kur kuralı — kur: aynı firma \+ talep no/)
  })

  it('kayıtlı teklif raporu açılır: dayanakta kur kuralı + 10× şüpheli/belirsiz; birim sütunu "Teklif"; grafik çizilir', async () => {
    const calls: URL[] = []
    mockServer(handlerT(calls))
    renderApp('/raporlar/9?gorunum=gelismis')
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    expect(sonTanim(calls).taban).toBe('teklif')
    expect(within(tablo).getByRole('columnheader', { name: 'Teklif' })).toBeInTheDocument()
    const ayak = tablo.querySelector('tfoot')?.textContent ?? ''
    expect(ayak).toMatch(/9 teklif/)
    expect(ayak).toMatch(/1 teklif kur yok, TL toplamından hariç/)
    expect(ayak).toMatch(/10× şüpheli 3 teklif \(50,0 Bin TL\)/)
    expect(ayak).toMatch(/10× belirsiz \(az örnek\) 2 teklif \(700 EUR\)/)
    expect(ayak).toMatch(/Kur kuralı — kur: aynı firma \+ talep no \+ para birimindeki siparişin kuru/)
    expect(ayak).toMatch(/10× kuralı — grupta 3’ten az pozitif fiyatlı teklif varken/)
    // grafik seçimi teklif tabanında da çalışır (kayıtlı seçim: çubuk)
    const cubuk = screen.getByRole('list', { name: /Çubuk grafik · Teklif tutarı/ })
    expect(within(cubuk).getAllByRole('listitem')).toHaveLength(2)
    expect(screen.getByText(/10× şüpheli 3 · 10× belirsiz 2 teklif — TL toplamından ve grafikten hariç/)).toBeInTheDocument()
    expect(screen.getByText(/bağlı siparişin kuruyla/)).toBeInTheDocument()
  })

  it('görünür teklif yok: "veri yok" kartı, 0 teklif yazılmaz', async () => {
    const bos = { ...SONUC_T, satirlar: [], toplam: { degerler: { teklif_tutari: null }, kalem: 0, siparis: null, satir: 0 }, veri_yok: 'görünür kapsamda teklif kaydı yok — teklif dökümü yüklenmemiş olabilir (0 teklif sayılmaz)' }
    mockServer(handlerT([], bos))
    renderApp('/raporlar/9?gorunum=gelismis')
    expect(await screen.findByText('Teklif verisi görünmüyor')).toBeInTheDocument()
    expect(screen.getByText(/0 teklif sayılmaz/)).toBeInTheDocument()
  })
})

describe('Z5 · oluşturucu tablo filtresi: ara toplam ve Toplam süzülen satırlardan (sunucu), Excel aynı tf', () => {
  // Sunucu `tf` ile aynı kuralla süzer, grup/Toplam kalan satırların kayıtlarından yeniden hesaplar (uydurma)
  const SUZULMUS = {
    ...SONUC,
    satirlar: [
      { tur: 'grup', seviye: 0, etiket: 'Firma Bir', degerler: { harcama: 3_000_000 }, kalem: 3, satir: 1 },
      { tur: 'satir', hucreler: { tedarikci: 'Ted A' }, degerler: { harcama: 3_000_000 }, kalem: 3 },
    ],
    toplam: { degerler: { harcama: 3_000_000 }, kalem: 3, siparis: 2, satir: 1 },
    pivot: null,
    karsilastirma: null,
    dayanak: { ...SONUC.dayanak, satir: 1, tablo_filtresi: { satir: 1, tum_satir: 3, okunus: 'Tedarikçi şunlardan biri Ted A' } },
  }
  it('Tedarikçi = Ted A → calistir tf ile; grup "· 1 satır" ve Toplam süzülenden; Excel bağlantısı tf taşır', async () => {
    const calls: URL[] = []
    const temel = handler(calls)
    mockServer((u, i) => (u.pathname === '/api/raporlar/calistir' && u.searchParams.getAll('tf').length ? (calls.push(u), ok(SUZULMUS)) : temel(u, i)))
    renderApp('/raporlar/yeni?yil=2025&gorunum=gelismis')
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    fireEvent.click(within(tablo).getByRole('button', { name: 'Tedarikçi filtresi' }))
    const pen = await screen.findByRole('dialog', { name: 'Tedarikçi filtresi' })
    fireEvent.click(await within(pen).findByRole('checkbox', { name: /Ted A/ }))
    fireEvent.click(within(pen).getByRole('button', { name: /^Uygula/ }))
    await waitFor(() => expect(calls.filter((u) => u.pathname === '/api/raporlar/calistir').map((u) => u.searchParams.getAll('tf').join(','))).toContain('s_tedarikci:in:Ted A'))
    const t2 = screen.getByRole('table', { name: 'Rapor tablosu' })
    await waitFor(() => expect(within(t2).getByText('Firma Bir · 1 satır')).toBeInTheDocument())
    expect(within(t2).queryByText(/Firma Iki/)).toBeNull()
    const foot = t2.querySelector('tfoot')?.textContent ?? ''
    expect(foot).toMatch(/Toplam · tablo filtresi 1 \/ 3 satır/)
    expect(foot).toMatch(/3,0 Mn TL/)
    expect(foot).not.toMatch(/3,3 Mn/)
    expect(foot).toMatch(/süzülen satırların kayıtlarından yeniden hesaplandı/)
    const excel = excelOgesi()
    expect(excel.getAttribute('data-url')).toContain('tf=s_tedarikci%3Ain%3ATed+A')
  })
})

describe('Rapor oluşturucu — tarih aralığı (Tur 39 U2; Tur 52b: ortak DateRange)', () => {
  const tanimSon = (calls: URL[]) => JSON.parse(calls.filter((u) => u.pathname === '/api/raporlar/calistir').at(-1)?.searchParams.get('tanim') ?? '{}')
  const excelTanim = () => JSON.parse(new URL(excelOgesi().getAttribute('data-url') ?? '', 'http://x').searchParams.get('tanim') ?? '{}')
  async function ac() {
    fireEvent.click(await screen.findByRole('button', { name: 'Tarih aralığı seç' }))
    return screen.findByTestId('rapor-donem')
  }

  it('iki uç girilip Uygula → tanıma donem gider, yıl gönderilmez; not GG.AA.YYYY; Aralığı kaldır → eski biçim', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp('/raporlar/yeni?yil=2025&gorunum=gelismis')
    const kutu = await ac()
    fireEvent.change(within(kutu).getByLabelText('Başlangıç tarihi'), { target: { value: '2025-01-01' } })
    // yarım giriş uygulanamaz, raporu değiştirmez
    expect(within(kutu).getByTestId('rapor-donem-uygula')).toBeDisabled()
    expect(tanimSon(calls).donem).toBeUndefined()
    fireEvent.change(within(kutu).getByLabelText('Bitiş tarihi'), { target: { value: '2025-03-31' } })
    fireEvent.click(within(kutu).getByTestId('rapor-donem-uygula'))
    await waitFor(() => {
      const t = tanimSon(calls)
      expect(t.donem).toEqual({ bas: '2025-01-01', bit: '2025-03-31' })
      expect(t.suzgec).toEqual({ firma: null, yil: null, f: [] })
    })
    expect(screen.getByTestId('rapor-donem-notu')).toHaveTextContent('Dönem: 01.01.2025–31.03.2025 · yıl süzgeci uygulanmaz')
    expect(excelTanim().donem).toEqual({ bas: '2025-01-01', bit: '2025-03-31' })
    fireEvent.click(await screen.findByRole('button', { name: 'Tarih aralığı: 01.01.2025–31.03.2025' }))
    fireEvent.click(within(await screen.findByTestId('rapor-donem')).getByTestId('rapor-donem-temizle'))
    // kaldırınca eski tanım (önbellekten — yeni istek gerekmez): Excel bağlantısı donemsiz, yıl geri
    await waitFor(() => expect('donem' in excelTanim()).toBe(false))
    expect(excelTanim().suzgec.yil).toBe(2025)
    expect(screen.getByTestId('rapor-donem-notu')).toHaveTextContent('Boş = tüm dönem')
  })

  it('ters aralık (bitiş başlangıçtan önce) uygulanamaz; dönem değişmez', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp('/raporlar/yeni?yil=2025&gorunum=gelismis')
    const kutu = await ac()
    fireEvent.change(within(kutu).getByLabelText('Başlangıç tarihi'), { target: { value: '31.03.2025' } })
    fireEvent.change(within(kutu).getByLabelText('Bitiş tarihi'), { target: { value: '01.01.2025' } })
    expect(within(kutu).getByTestId('rapor-donem-uygula')).toBeDisabled()
    expect(within(kutu).getByText('Bitiş başlangıçtan önce olamaz')).toBeInTheDocument()
    expect(screen.getByTestId('rapor-donem-notu')).toHaveTextContent('Boş = tüm dönem')
  })

  it('geçersiz yazım (31.02) uygulanamaz; uygulanmış dönem kalır', async () => {
    const calls: URL[] = []
    mockServer(handler(calls))
    renderApp('/raporlar/yeni?yil=2025&gorunum=gelismis')
    let kutu = await ac()
    fireEvent.change(within(kutu).getByLabelText('Başlangıç tarihi'), { target: { value: '01.01.2025' } })
    fireEvent.change(within(kutu).getByLabelText('Bitiş tarihi'), { target: { value: '31.03.2025' } })
    fireEvent.click(within(kutu).getByTestId('rapor-donem-uygula'))
    await waitFor(() => expect(screen.getByTestId('rapor-donem-notu')).toHaveTextContent('Dönem: 01.01.2025–31.03.2025'))
    fireEvent.click(await screen.findByRole('button', { name: 'Tarih aralığı: 01.01.2025–31.03.2025' }))
    kutu = await screen.findByTestId('rapor-donem')
    fireEvent.change(within(kutu).getByLabelText('Başlangıç tarihi'), { target: { value: '31.02.2025' } })
    expect(within(kutu).getByTestId('rapor-donem-uygula')).toBeDisabled()
    expect(screen.getByTestId('rapor-donem-notu')).toHaveTextContent('Dönem: 01.01.2025–31.03.2025')
  })
})
