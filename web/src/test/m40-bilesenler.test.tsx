/** Tur 52 P0 (Mesaj 40 — tek tasarım dili): ortak bileşenlerin kuralları. ActionBar (en çok 1 birincil, Sil asla
 *  birincil + onay, kapalı eylem görünür + neden, Excel adı/kapsam sorusu, telefon alt sayfası) · PageFrame yuva sırası ·
 *  KpiTile null → "veri yok" · EmptyState türü · Tabs taşma · CompactTable sessiz kesmez · ErrorState · Skeleton layout. */
import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  ACTIONS,
  ActionBar,
  CompactTable,
  EmptyState,
  ErrorState,
  KpiTile,
  PageFrame,
  Skeleton,
  Tabs,
  Answer,
  bosTuru,
  bosTuruOzetten,
  compactDilim,
  DataTable,
  EylemYuvasiContext,
  kapsamMetni,
  Pagination,
  eylemPlani,
  kpiDegeri,
  KpiCard,
  KpiStrip,
  TonDeger,
  vurguSinifi,
  SentenceInline,
  SayiVurgulu,
  FindingRow,
  type Eylemler,
  Bilgi,
  Dialog,
} from '../ui'

function ekran(telefon: boolean) {
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: telefon && /max-width/.test(q),
    media: q,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  }))
}
beforeEach(() => ekran(false))
afterEach(() => vi.unstubAllGlobals())

const birincilSayisi = (c: HTMLElement) => c.querySelectorAll('.dui-btn--primary').length

describe('ActionBar — eylem sözlüğü', () => {
  it('sıra sabit (Excel · PDF │ Paylaş · Zamanla │ Düzenle · özel · Sil │ Geri al · Ekle · Kaydet); ad ve ikon kayıttan', () => {
    const tumu: Eylemler = { kaydet: {}, sil: {}, geriAl: {}, ekle: {}, duzenle: {}, zamanla: {}, paylas: {}, pdf: {}, excel: {} }
    const p = eylemPlani(tumu, [{ anahtar: 'tara', ad: 'Yeniden tara', ikon: 'refresh-cw' }])
    expect(p.map((o) => o.anahtar)).toEqual(['excel', 'pdf', 'paylas', 'zamanla', 'duzenle', 'tara', 'sil', 'geriAl', 'ekle', 'kaydet'])
    expect(p.find((o) => o.anahtar === 'excel')?.ad).toBe('Excel')
    expect(p.find((o) => o.anahtar === 'sil')?.ikon).toBe(ACTIONS.sil.ikon)
    render(<ActionBar eylemler={tumu} />)
    // grup değişiminde ayraç: 4 grup → 3 ayraç
    expect(document.querySelectorAll('.dui-eylem-cubugu__ayrac')).toHaveLength(3)
  })

  it('en çok 1 birincil: Kaydet + Ekle(birincil) + özel(birincil) → yalnız Kaydet', () => {
    const { container } = render(
      <ActionBar eylemler={{ kaydet: { onClick: vi.fn() }, ekle: { onClick: vi.fn(), birincil: true } }} ozel={[{ anahtar: 'x', ad: 'Özel', ikon: 'plus', birincil: true }]} />,
    )
    expect(birincilSayisi(container)).toBe(1)
    expect(screen.getByRole('button', { name: 'Kaydet' })).toHaveClass('dui-btn--primary')
    expect(screen.getByRole('button', { name: 'Ekle' })).not.toHaveClass('dui-btn--primary')
  })

  it('Kaydet yoksa birincil istenen ilk eylem; hiçbiri istemezse birincil yok', () => {
    const { container, unmount } = render(<ActionBar eylemler={{ ekle: { onClick: vi.fn(), birincil: true }, excel: {} }} />)
    expect(birincilSayisi(container)).toBe(1)
    expect(screen.getByRole('button', { name: 'Ekle' })).toHaveClass('dui-btn--primary')
    unmount()
    const r = render(<ActionBar eylemler={{ ekle: { onClick: vi.fn() }, excel: {} }} />)
    expect(birincilSayisi(r.container)).toBe(0)
  })

  it('Sil asla birincil (birincil istense de) ve her zaman onay ister; onaydan sonra çalışır', () => {
    const sil = vi.fn()
    const { container } = render(<ActionBar eylemler={{ sil: { onClick: sil, birincil: true, onay: { baslik: '3 kayıt silinsin mi?', onayAdi: '3 kaydı sil' } } }} />)
    const d = screen.getByRole('button', { name: 'Sil' })
    expect(birincilSayisi(container)).toBe(0)
    expect(d).toHaveClass('dui-eylem--tehlikeli')
    fireEvent.click(d)
    expect(sil).not.toHaveBeenCalled()
    const dlg = screen.getByRole('dialog', { name: '3 kayıt silinsin mi?' })
    fireEvent.click(within(dlg).getByRole('button', { name: 'Vazgeç' }))
    expect(sil).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Sil' }))
    fireEvent.click(screen.getByTestId('sil-onay'))
    expect(sil).toHaveBeenCalledTimes(1)
  })

  it('kapalı eylem gizlenmez: kesik çizgi sınıfı + kilit + neden ipucunda; tıklama çalışmaz', () => {
    const f = vi.fn()
    render(<ActionBar eylemler={{ excel: { onClick: f, kilit: ACTIONS.excel.kapaliNeden } }} />)
    // Tur 56: Excel ayrı düğme değil — "⋯" menüsünün ilk öğesi; kapalıyken öğede kilit + neden
    expect(screen.queryByRole('button', { name: 'Excel' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Daha fazla eylem' }))
    const b = screen.getAllByRole('menuitem')[0]!
    expect(b).toHaveAttribute('data-eylem', 'excel')
    expect(b).toHaveAttribute('aria-disabled', 'true')
    expect(b).toHaveAttribute('title', `Excel indir kilitli: ${ACTIONS.excel.kapaliNeden}`)
    expect(b).toHaveTextContent(ACTIONS.excel.kapaliNeden)
    fireEvent.click(b)
    expect(f).not.toHaveBeenCalled()
  })

  it('Excel: ad hep "Excel", sayı ipucunda; seçim varsa Tümü / Seçili sorar', () => {
    const kapsam = vi.fn()
    render(<ActionBar eylemler={{ excel: { onClick: vi.fn(), sayi: '1.723 satır', secili: 3, tumu: 612, onKapsam: kapsam } }} />)
    fireEvent.click(screen.getByRole('button', { name: 'Daha fazla eylem' }))
    const b = screen.getAllByRole('menuitem')[0]!
    expect(b).toHaveTextContent(/^Excel indir$/)
    expect(b).toHaveAttribute('title', '1.723 satır')
    fireEvent.click(b)
    const m = screen.getByRole('menu', { name: 'Excel kapsamı' })
    expect(within(m).getAllByRole('menuitem').map((x) => x.textContent)).toEqual(['Tümü (612)', 'Seçili (3)'])
    fireEvent.click(within(m).getByRole('menuitem', { name: 'Seçili (3)' }))
    expect(kapsam).toHaveBeenCalledWith('secili')
  })

  it('telefon: tek "Eylemler" düğmesi → alt sayfada aynı sıra, kapalılar nedeniyle', () => {
    ekran(true)
    render(<ActionBar eylemler={{ excel: { onClick: vi.fn() }, paylas: { kilit: 'Önce kaydedin' }, kaydet: { onClick: vi.fn() } }} />)
    expect(screen.queryByRole('button', { name: 'Excel' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Eylemler' }))
    const m = screen.getByRole('dialog', { name: 'Eylemler' })
    expect([...m.querySelectorAll<HTMLElement>('[data-eylem]')].map((x) => x.dataset.eylem)).toEqual(['excel', 'paylas', 'kaydet'])
    expect(within(m).getByRole('button', { name: /Paylaş/ })).toHaveTextContent('Önce kaydedin')
  })
})

describe('PageFrame', () => {
  it('yuva sırası sabit: baş (yol + başlık + amaç + eylemler) → sekmeler → süzgeç → içerik; boş yuva çizilmez', () => {
    render(
      <PageFrame yol={<a href="/">Ana sayfa</a>} baslik="Deneme" amac="Ne işe yarar" eylemler={<span>eylem</span>} suzgec={<span>süzgeç</span>} sekmeler={<span>sekme</span>}>
        <p>içerik</p>
      </PageFrame>,
    )
    const kok = screen.getByRole('region', { name: 'Deneme' })
    expect([...kok.children].map((x) => (x as HTMLElement).dataset.yuva ?? x.textContent)).toEqual(['cubuk', 'sekmeler', 'suzgec', 'içerik'])
    expect(kok).toHaveAttribute('data-density', 'liste')
  })
  it('Tur 56: düz metin yol izi sıkışık düzende yalnız etiket — görünür satır açmaz, erişilebilir kalır', () => {
    render(
      <PageFrame yol="Kayıtlar" baslik="Deneme">
        <p>içerik</p>
      </PageFrame>,
    )
    const kok = screen.getByRole('region', { name: 'Deneme' })
    expect(kok.querySelector('[data-yuva="cubuk"]')).toBeNull()
    expect(kok.querySelector('.dui-pageframe__yol')).toHaveClass('dui-sr')
  })
  it('yalnız başlık → h1 doğrudan kökte (baş satırı yer kaplamaz)', () => {
    const { container } = render(
      <PageFrame baslik="Yalın" density="pano">
        <p>x</p>
      </PageFrame>,
    )
    const kok = container.firstElementChild as HTMLElement
    expect(kok.firstElementChild?.tagName).toBe('H1')
    expect(kok.querySelector('[data-yuva]')).toBeNull()
  })
})

describe('KpiTile — null asla 0 olmaz', () => {
  it('kpiDegeri: null / undefined / NaN / boş → null; sayı tr-TR', () => {
    expect(kpiDegeri(null)).toBeNull()
    expect(kpiDegeri(undefined)).toBeNull()
    expect(kpiDegeri(Number.NaN)).toBeNull()
    expect(kpiDegeri('  ')).toBeNull()
    expect(kpiDegeri(1234.5)).toBe('1.234,5')
    expect(kpiDegeri(0)).toBe('0')
  })
  it('değer null → "veri yok"; kaynak sayısı null → "kaynak: veri yok"; kıyas tabanı yazılı', () => {
    render(<KpiTile label="Gösterge" value={null} compare={{ available: false }} taban="önceki 30 gün" kaynak={{ sayi: null }} />)
    const k = screen.getByRole('article', { name: 'Gösterge' })
    expect(k).toHaveTextContent('veri yok')
    expect(k.querySelector('.dui-kpi__value')?.textContent).not.toMatch(/\b0\b/)
    expect(screen.getByTestId('kpi-kaynak')).toHaveTextContent('kaynak: veri yok')
    expect(screen.getByTestId('kpi-taban')).toHaveTextContent('kıyas: önceki 30 gün')
  })
})

describe('EmptyState — tür sayılardan', () => {
  it('bosTuru: yetki → yetki-yok; toplam 0 → veri-yok; süzgeçli 0 → suzgecle-bos; bilinmiyorsa / dolu → null', () => {
    expect(bosTuru({ toplam: 5, yetki: false })).toBe('yetki-yok')
    expect(bosTuru({ toplam: 0, suzgecli: 0 })).toBe('veri-yok')
    expect(bosTuru({ toplam: 120, suzgecli: 0 })).toBe('suzgecle-bos')
    expect(bosTuru({ toplam: null })).toBeNull()
    expect(bosTuru({ toplam: 120, suzgecli: 4 })).toBeNull()
  })
  it('üç tür ayrı başlık; düzeltme eylemi çalışır', () => {
    const temizle = vi.fn()
    const { unmount } = render(<EmptyState kind="suzgecle-bos" action={{ label: 'Süzgeçleri temizle', onClick: temizle }} />)
    expect(screen.getByTestId('bos-durum')).toHaveAttribute('data-kind', 'suzgecle-bos')
    fireEvent.click(screen.getByRole('button', { name: 'Süzgeçleri temizle' }))
    expect(temizle).toHaveBeenCalled()
    unmount()
    const basliklar = (['veri-yok', 'yetki-yok', 'suzgecle-bos'] as const).map((k) => {
      const r = render(<EmptyState kind={k} />)
      const t = screen.getByRole('heading').textContent
      r.unmount()
      return t
    })
    expect(new Set(basliklar).size).toBe(3)
  })
})

describe('Tabs — tek bileşen, taşma "Daha fazla"', () => {
  const ITEMS = [
    { key: 'a', label: 'Birinci sekme', count: 12 },
    { key: 'b', label: 'İkinci sekme', count: 4 },
    { key: 'c', label: 'Üçüncü sekme', count: null },
    { key: 'd', label: 'Dördüncü sekme' },
    { key: 'e', label: 'Beşinci sekme' },
  ] as const
  it('genişlik yetince hepsi görünür, "Daha fazla" yok', () => {
    render(<Tabs label="S" items={[...ITEMS]} active="a" onChange={() => {}} width={2000} />)
    expect(screen.getAllByRole('tab')).toHaveLength(5)
    expect(screen.queryByRole('button', { name: /Daha fazla/ })).toBeNull()
  })
  it('dar genişlikte taşanlar "Daha fazla N" menüsüne iner; açık sekme görünür kalır; menüden seçilir', () => {
    const onChange = vi.fn()
    render(<Tabs label="S" items={[...ITEMS]} active="e" onChange={onChange} width={360} />)
    const gorunen = screen.getAllByRole('tab').map((t) => t.textContent)
    expect(gorunen.some((t) => t?.startsWith('Beşinci'))).toBe(true)
    const dah = screen.getByRole('button', { name: /Daha fazla/ })
    const n = 5 - gorunen.length
    expect(dah).toHaveTextContent(`Daha fazla ${n}`)
    fireEvent.click(dah)
    const menu = screen.getByRole('menu')
    expect(within(menu).getAllByRole('menuitem')).toHaveLength(n)
    fireEvent.click(within(menu).getAllByRole('menuitem')[0]!)
    expect(onChange).toHaveBeenCalled()
  })
  it('overflow={false}: dar genişlikte de hepsi görünür', () => {
    render(<Tabs label="S" items={[...ITEMS]} active="a" onChange={() => {}} width={200} overflow={false} />)
    expect(screen.getAllByRole('tab')).toHaveLength(5)
  })
})

describe('CompactTable — en çok 12 satır, sessiz kesme yok', () => {
  const rows = Array.from({ length: 30 }, (_, i) => ({ id: `r${i}`, ad: `Satır ${i + 1}` }))
  const cols = [{ key: 'ad', header: 'Ad', render: (r: { ad: string }) => r.ad }]
  it('compactDilim: tavan 12, kalan gerçek toplamdan', () => {
    expect(compactDilim(rows, 50, 200).gorunen).toHaveLength(12)
    expect(compactDilim(rows, 5, 200)).toMatchObject({ kalan: 195, toplam: 200 })
    expect(compactDilim(rows, 12, null).kalan).toBeNull()
  })
  it('12 satır çizilir; fazlası "Tümü (N) · M daha" bağlantısında', () => {
    const tumu = vi.fn()
    render(<CompactTable label="Kısa liste" columns={cols} rows={rows} rowKey={(r) => r.id} toplam={200} onTumu={tumu} />)
    expect(within(screen.getByRole('region', { name: 'Kısa liste' })).getAllByRole('row')).toHaveLength(13)
    expect(screen.getByTestId('kompakt-tablo-alt')).toHaveTextContent('12 / 200 satır')
    const b = screen.getByTestId('kompakt-tablo-tumu')
    expect(b).toHaveTextContent('Tümü (200) · 188 satır daha')
    fireEvent.click(b)
    expect(tumu).toHaveBeenCalled()
  })
  it('toplam bilinmiyorsa "veri yok" (sayı uydurulmaz); hepsi sığıyorsa alt satır yok', () => {
    const { unmount } = render(<CompactTable label="K" columns={cols} rows={rows} rowKey={(r) => r.id} toplam={null} />)
    expect(screen.getByTestId('kompakt-tablo-alt')).toHaveTextContent('12 / veri yok')
    unmount()
    render(<CompactTable label="K" columns={cols} rows={rows.slice(0, 3)} rowKey={(r) => r.id} />)
    expect(screen.queryByTestId('kompakt-tablo-alt')).toBeNull()
  })
})

describe('ErrorState · Skeleton · Answer', () => {
  it('ErrorState: mesaj + kod + Tekrar dene', () => {
    const r = vi.fn()
    render(<ErrorState message="Sunucuya ulaşılamadı" code={503} onRetry={r} />)
    const a = screen.getByRole('alert')
    expect(a).toHaveTextContent('Sunucuya ulaşılamadı')
    expect(a).toHaveTextContent('Kod: 503')
    fireEvent.click(within(a).getByRole('button', { name: 'Tekrar dene' }))
    expect(r).toHaveBeenCalled()
  })
  it('Skeleton layout: tablo = başlık + satır sayısı kadar parça; satır içi sabit yükseklik yok', () => {
    const { container } = render(<Skeleton layout="tablo" satir={6} />)
    const parcalar = container.querySelectorAll('.dui-skel__parca')
    expect(parcalar).toHaveLength(7)
    parcalar.forEach((p) => expect((p as HTMLElement).style.height).toBe(''))
  })
  it('Answer: parça yoksa "veri yok"; kısmi kapsam yazılır', () => {
    const { unmount } = render(<Answer parts={[]} />)
    expect(screen.getByTestId('cevap')).toHaveTextContent('veri yok')
    unmount()
    render(<Answer parts={['Tasarruf ', { text: '3,9 Mn', title: 'Dayanak', detail: 'x', mono: true }]} kismi="7 / 8 grup" />)
    expect(screen.getByTestId('cevap-kismi')).toHaveTextContent('kısmi · 7 / 8 grup')
  })
})

// ── Tur 52a-D: ortak eksikler + DOM kuralları ───────────────────────────────────────────────────────────────────────
describe('PageFrame kabuk bağı (52a-D)', () => {
  it('liste yoğunluğunda eylem çubuğu kabuğun "⋯" yuvasına kendiliğinden girer (sayfa SayfaEylemleri kurmaz)', () => {
    const sahiplen = vi.fn(() => () => {})
    const eylemler = vi.fn(() => <span data-testid="kabuk-menu">⋯</span>)
    render(
      <EylemYuvasiContext.Provider value={{ eylemler, sahiplen }}>
        <PageFrame density="liste" baslik="Liste" amac="a" eylemler={<ActionBar eylemler={{ excel: { onClick: () => {} } }} />} dahaFazla={[]}>
          x
        </PageFrame>
      </EylemYuvasiContext.Provider>,
    )
    expect(within(screen.getByTestId('sayfa-eylemleri')).getByTestId('kabuk-menu')).toBeInTheDocument()
    expect(sahiplen).toHaveBeenCalled()
  })
  it('pano yoğunluğunda kabuk bağı yok (kabuk={true} ile açılır)', () => {
    render(
      <PageFrame density="pano" baslik="Pano" eylemler={<span>e</span>}>
        x
      </PageFrame>,
    )
    expect(screen.queryByTestId('sayfa-eylemleri')).toBeNull()
  })
})

describe('Ortak yardımcılar (52a-D)', () => {
  it('bosTuruOzetten: sayılar karar verir; sayı yoksa süzgeç durumu', () => {
    expect(bosTuruOzetten({ toplamSatir: 0, satir: 0 }, true)).toBe('veri-yok')
    expect(bosTuruOzetten({ toplamSatir: 40, satir: 0 }, false)).toBe('suzgecle-bos')
    expect(bosTuruOzetten(null, true)).toBe('suzgecle-bos')
    expect(bosTuruOzetten(null, false)).toBe('veri-yok')
  })
  it('EmptyState türü sayılardan: toplam 40 / süzgeçli 0 → "Süzgeçle eşleşen kayıt yok"', () => {
    render(<EmptyState kind={bosTuruOzetten({ toplamSatir: 40, satir: 0 }, false)} />)
    expect(screen.getByTestId('bos-durum')).toHaveAttribute('data-kind', 'suzgecle-bos')
  })
  it('kapsamMetni: sayı tr-TR; null → "veri yok" (0 yazılmaz)', () => {
    expect(kapsamMetni(1723, 'sipariş')).toBe('1.723 sipariş, şu anki süzgeç ve sütunlarla')
    expect(kapsamMetni(null, 'sipariş')).toBe('sipariş: veri yok · şu anki süzgeç ve sütunlarla')
    expect(kapsamMetni(null, 'x')).not.toMatch(/\b0\b/)
  })
  it('kilitli Excel düğmesi adresini taşır (data-url)', () => {
    render(<ActionBar eylemler={{ excel: { url: '/api/x.xlsx', kilit: 'İndirilecek satır yok' } }} />)
    fireEvent.click(screen.getByRole('button', { name: 'Daha fazla eylem' }))
    const b = screen.getByRole('menuitem', { name: /Excel/ })
    expect(b).toHaveAttribute('data-kilitli', 'true')
    expect(b).toHaveAttribute('data-url', '/api/x.xlsx')
  })
})

describe('M40 DOM: toplam sunucudan — 2. sayfada değişmez', () => {
  it('Pagination: sayfa 1 → 2 sayaç aralığı ilerler, toplam (706) aynı kalır', () => {
    const onDegis = vi.fn()
    const { rerender } = render(<Pagination offset={0} limit={50} toplam={706} birim="kalem" onDegis={onDegis} />)
    expect(screen.getByTestId('sayfalama-sayac')).toHaveTextContent('1–50 / 706 kalem')
    fireEvent.click(screen.getByRole('button', { name: 'Sonraki sayfa' }))
    expect(onDegis).toHaveBeenCalledWith({ offset: 50, limit: 50 })
    rerender(<Pagination offset={50} limit={50} toplam={706} birim="kalem" onDegis={onDegis} />)
    expect(screen.getByTestId('sayfalama-sayac')).toHaveTextContent('51–100 / 706 kalem')
  })
})

describe('M40 DOM: null → "veri yok"', () => {
  it('Tabs md sayısı null → "veri yok" (0 değil) — KpiTile / CompactTable / Answer yukarıda', () => {
    render(<Tabs size="md" items={[{ key: 'a', label: 'A', count: null }, { key: 'b', label: 'B', count: 3 }]} active="a" onChange={() => {}} label="T" />)
    const a = screen.getByRole('tab', { name: /A/ })
    expect(a).toHaveTextContent('veri yok')
    expect(a.textContent).not.toMatch(/\b0\b/)
  })
})

describe('M40 DOM: sayfa içi kayan kutu yok (overflow yalnız Drawer gövdesinde)', () => {
  it('PageFrame + DataTable + CompactTable + Tabs + Pagination: hiçbir öğede satır içi overflow auto/scroll ya da max-height yok (sanal liste ara boşlukları kaydırma kutusu değildir)', () => {
    const rows = Array.from({ length: 40 }, (_, i) => ({ id: String(i), ad: `s${i}` }))
    const { container } = render(
      <PageFrame density="liste" baslik="L" amac="a" sekmeler={<Tabs size="md" items={[{ key: 'a', label: 'A', count: 1 }]} active="a" onChange={() => {}} label="T" />}>
        <DataTable label="T" rows={rows} rowKey={(r) => r.id} height={300} columns={[{ key: 'ad', header: 'Ad', cell: (r) => r.ad }]} />
        <CompactTable label="C" rows={rows} rowKey={(r) => r.id} columns={[{ key: 'ad', header: 'Ad', render: (r) => r.ad }]} />
        <Pagination offset={0} limit={50} toplam={706} onDegis={() => {}} />
      </PageFrame>,
    )
    const kayan = [...container.querySelectorAll<HTMLElement>('*')].filter((el) => /auto|scroll/.test(el.style.overflow + el.style.overflowY) || el.style.maxHeight !== '')
    expect(kayan.map((el) => `${el.tagName}.${el.className} ${el.getAttribute("style")}`)).toEqual([])
  })
})
describe('Tur 55 vurgu dili — ortak bileşenler', () => {
  it('TonDeger: ton → sınıf + Lucide işareti + ekran okuyucu kelimesi; üç ton', () => {
    for (const [ton, kelime] of [['tehlike', 'kötü'], ['uyari', 'dikkat'], ['iyi', 'iyi']] as const) {
      const { container, unmount } = render(<TonDeger ton={ton}>12 gün</TonDeger>)
      const el = container.querySelector('.dui-ton') as HTMLElement
      expect(el).toHaveClass(`dui-ton--${ton}`)
      expect(el.querySelector('svg')).not.toBeNull()
      expect(el.querySelector('svg')).toHaveAttribute('aria-label', kelime)
      expect(el.textContent).toBe('12 gün')
      unmount()
    }
  })

  it('TonDeger: eşiksiz (ton yok) → renksiz, işaretsiz; değer yoksa "veri yok" renksiz', () => {
    const { container, rerender } = render(<TonDeger ton={null}>1.250</TonDeger>)
    const el = container.querySelector('.dui-ton') as HTMLElement
    expect(el.className).toBe('dui-ton')
    expect(el.querySelector('svg')).toBeNull()
    rerender(<TonDeger ton="tehlike">{null}</TonDeger>)
    expect(container.querySelector('.dui-ton')).toBeNull()
    expect(container.querySelector('.dui-nodata')).toHaveTextContent('veri yok')
    expect(vurguSinifi(undefined)).toBe('dui-ton')
    expect(vurguSinifi('uyari')).toBe('dui-ton dui-ton--uyari')
  })

  it('KpiCard: tonlu kartta değer + işaret; kenar sınıfı yok; tonsuz kart renksiz; veri yoksa ton yok', () => {
    render(
      <KpiStrip
        cards={[
          { id: 'a', label: 'Gecikmiş', value: '12', unit: 'sipariş', critical: true },
          { id: 'b', label: 'Faturasız', value: '3', unit: 'tedarikçi', tone: 'uyari' },
          { id: 'c', label: 'Sipariş', value: '450', unit: 'adet' },
          { id: 'd', label: 'Tam teslim', value: null, unit: '%', tone: 'iyi' },
        ]}
      />,
    )
    const a = screen.getByTestId('kpi-a')
    expect(a).toHaveClass('dui-kpicard--ton-tehlike')
    expect(a.querySelector('.dui-kpicard__isaret svg')).not.toBeNull()
    expect(a.querySelector('.dui-kpicard__isaret svg')).toHaveAttribute('aria-label', 'kötü')
    const b = screen.getByTestId('kpi-b')
    expect(b).toHaveClass('dui-kpicard--ton-uyari')
    expect(b.querySelector('.dui-kpicard__isaret svg')).toHaveAttribute('aria-label', 'dikkat')
    const c = screen.getByTestId('kpi-c')
    expect(c.className).not.toMatch(/ton-/)
    expect(c.querySelector('.dui-kpicard__isaret')).toBeNull()
    const d = screen.getByTestId('kpi-d')
    expect(d.className).not.toMatch(/ton-/)
    expect(d.querySelector('.dui-kpicard__isaret')).toBeNull()
  })

  it('KpiStrip: tonlu kart tavanı 2 — üçüncü tonlu kart renksiz çizilir', () => {
    render(<KpiCard id="x" label="X" value="1" unit="adet" tone="iyi" toneAllowed={false} />)
    expect(screen.getByTestId('kpi-x').querySelector('.dui-kpicard__isaret')).toBeNull()
  })

  it('Answer: bağlayıcı metin soluk (dui-sentence__bag), değer kalın bağlantı; tonlu değerde işaret + kelime', () => {
    render(
      <Answer
        parts={[
          'Bu ay ',
          { text: '4,2 Mn', mono: true, tone: 'tehlike', title: 'Gecikmiş', detail: 'd' },
          ' gecikmiş, ',
          { text: 'Acme', title: 'Firma', detail: 'd' },
          ' en büyük.',
        ]}
      />,
    )
    const p = screen.getByTestId('cevap')
    expect(p.querySelectorAll('.dui-sentence__bag')).toHaveLength(3)
    const tonlu = p.querySelector('.dui-linked--tehlike') as HTMLElement
    expect(tonlu.querySelector('svg')).not.toBeNull()
    expect(tonlu.querySelector('svg')).toHaveAttribute('aria-label', 'kötü')
    expect(tonlu.textContent).toBe('4,2 Mn')
    const notr = p.querySelector('.dui-linked--notr') as HTMLElement
    expect(notr.querySelector('svg')).toBeNull()
  })

  it('Bulgu satırı: düz metinde sayı kalın (dui-sentence__deger), bağlayıcı soluk; parçalı cümlede tonlu değer işaretli', () => {
    const { container } = render(<FindingRow sentence="3 tedarikçide 12 sipariş gecikmiş" />)
    const b = [...container.querySelectorAll('.dui-sentence__deger')].map((e) => e.textContent)
    expect(b).toEqual(['3', '12'])
    expect(container.querySelectorAll('.dui-sentence__bag').length).toBeGreaterThan(0)
    const { container: c2 } = render(<p>{<SentenceInline parts={['Toplam ', { text: '9', title: 't', detail: 'd' }, ' · ', { text: '2', tone: 'uyari', title: 't', detail: 'd' }]} />}</p>)
    expect(c2.querySelector('b.dui-sentence__deger')).toHaveTextContent('9')
    expect(c2.querySelector('.dui-ton--uyari svg')).not.toBeNull()
    const { container: c3 } = render(<p><SayiVurgulu metin="veri yok" /></p>)
    expect(c3.querySelector('.dui-sentence__deger')).toBeNull()
  })
})

// Tur 61-E1 (e2e raporlar › zamanla): onay penceresi açılınca odak (i) bilgi düğmesine düşmez — odakla açılan balon
// pencere içeriğini örtüp ilk tıklamayı yutuyordu (Zamanlananlar penceresi: "Sonuç satırı" balonu sil düğmesini örttü).
describe('Dialog ilk odak', () => {
  it('(i) bilgi düğmesi atlanır, balon kendiliğinden açılmaz; ilk gerçek düğme odak alır', () => {
    ekran(false)
    render(
      <Dialog open title="Zamanlananlar" onClose={() => {}} actions={<button type="button">Kapat</button>}>
        <Bilgi label="Sonuç satırı: kural">açıklama</Bilgi>
        <button type="button">Sil</button>
      </Dialog>,
    )
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Sil' }))
    expect(screen.getByRole('button', { name: 'Sonuç satırı: kural' })).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText('açıklama')).toBeNull()
  })
})
