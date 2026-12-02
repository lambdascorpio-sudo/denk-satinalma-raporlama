import { describe, expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { DataTable, Drawer, EntityLink, LinkButton, MetricStrip, OverflowTabs, SectionHead, SekmeDizini, SourceLine, TotalList, compactColumns, splitTabs, stripColumns, type Column } from '../ui'
import { eskiSekmeTanimi, sekmeDiziniOgeleri } from '../drawer/DrawerBody'

/** Tur 52 P0 (Mesaj 40 kural B2): tablo kendi içinde KAYMAZ — tek iç kaydırma çekmece gövdesidir. jsdom'da gövde
 *  kaydırması: tablonun üst kenarı görünür bandın `y` px yukarısına alınır + belgede kaydırma olayı. */
function govdeKaydir(tablo: HTMLElement, y: number) {
  tablo.getBoundingClientRect = () => ({ top: -y, bottom: 0, left: 0, right: 0, width: 0, height: 0, x: 0, y: -y, toJSON: () => ({}) }) as DOMRect
  fireEvent.scroll(document)
}


/**
 * Tur 36-A — çekmece iskeleti (Mesaj 25 K1–K8, m25-iskelet). Fixture UYDURMA; gerçek ad yok.
 */

const css = readFileSync(resolve(__dirname, '../ui/ui.css'), 'utf8')
/** `.secici {` bloğunun gövdesi (ilk eşleşme) */
function kural(secici: string): string {
  const i = css.indexOf(`\n${secici} {`)
  if (i < 0) return ''
  return css.slice(i, css.indexOf('}', i))
}

describe('K1 yükseklik kilidi — başlık + sekme sabit, yalnız gövde kayar', () => {
  it('başlık (tür, ad, kapsam, sekmeler) gövdenin DIŞINDA; gövde tek kayan alan', () => {
    render(
      <Drawer title="Uzun bir kayıt adı" kind={<span>Tür</span>} depth={0} fromTop={0} isTop onClose={() => {}} scope={<span>kapsam</span>} tabs={<div role="tablist" aria-label="s" />}>
        <p>gövde</p>
      </Drawer>,
    )
    const aside = screen.getByRole('dialog')
    const head = aside.querySelector('.dui-drawer__head')!
    const body = aside.querySelector('.dui-drawer__body')!
    expect(head).toContainElement(screen.getByRole('tablist'))
    expect(head).toContainElement(screen.getByText('Tür'))
    expect(head).toContainElement(screen.getByText('kapsam'))
    expect(body).not.toContainElement(screen.getByRole('tablist'))
    expect(body).toHaveTextContent('gövde')
    // ad en çok 2 satır; tamamı title'da
    expect(screen.getByRole('heading', { level: 2 })).toHaveAttribute('title', 'Uzun bir kayıt adı')
  })

  it('CSS: başlık esnemez, gövde min-height 0 + overflow auto, ad 2 satır kırpılır, dock payı korunur', () => {
    expect(kural('.dui-drawer__head')).toMatch(/flex:\s*none/)
    const b = kural('.dui-drawer__body')
    expect(b).toMatch(/overflow:\s*auto/)
    expect(b).toMatch(/min-height:\s*0/)
    expect(b).toMatch(/margin-bottom:\s*var\(--dui-dock-pay/)
    expect(kural('.dui-drawer__title')).toMatch(/-webkit-line-clamp:\s*2/)
  })
})

const SEKMELER = [
  { key: 'ozet', label: 'Özet' },
  { key: 'kalemler', label: 'Kalemler', count: 3 },
  { key: 'karne', label: 'Karne' },
  { key: 'teklifler', label: 'Teklifler', count: 4 },
  { key: 'gecmis', label: 'Tedarikçi geçmişi', count: 200 },
]

describe('K2/K6 sekme çubuğu — sayı rozeti, "Diğer N" menüsü, açık sekme hep görünür', () => {
  it('splitTabs: genişlik yetince hepsi görünür; dar genişlikte taşan Diğer\'e iner, açık sekme görünür kalır', () => {
    const genis = splitTabs(SEKMELER, 'ozet', 960)
    expect(genis.overflow).toEqual([])
    const dar = splitTabs(SEKMELER, 'gecmis', 300)
    expect(dar.overflow.length).toBeGreaterThan(0)
    expect(dar.visible.map((t) => t.key)).toContain('gecmis')
    expect(dar.overflow.map((t) => t.key)).not.toContain('gecmis')
    // sıra korunur
    const sira = SEKMELER.map((t) => t.key)
    const vk = dar.visible.map((t) => t.key)
    expect([...vk].sort((a, b) => sira.indexOf(a) - sira.indexOf(b))).toEqual(vk)
    // ölçü bilinmiyorsa hepsi görünür (taşma kararı ölçüsüz verilmez)
    expect(splitTabs(SEKMELER, 'ozet', null).overflow).toEqual([])
  })

  it('sayı rozeti mono; 960 genişlikte Diğer yok', () => {
    render(<OverflowTabs label="Çekmece sekmeleri" items={SEKMELER} active="ozet" onChange={() => {}} width={960} />)
    const tab = screen.getByRole('tab', { name: /Kalemler/ })
    expect(tab.querySelector('.dui-tab__sayi')).toHaveTextContent('3')
    expect(screen.queryByRole('button', { name: /Diğer/ })).toBeNull()
  })

  it('420: "Diğer N ▾" menüsü klavyeyle açılır, seçilen sekme onChange alır; Esc menüyü kapatır (çekmeceyi değil)', async () => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    const kapandi = vi.fn()
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !e.defaultPrevented) kapandi()
    })
    render(<OverflowTabs label="Çekmece sekmeleri" items={SEKMELER} active="ozet" onChange={onChange} width={420} />)
    const diger = screen.getByRole('button', { name: /Diğer/ })
    const gizli = SEKMELER.length - screen.getAllByRole('tab').length
    expect(gizli).toBeGreaterThan(0)
    expect(diger).toHaveTextContent(String(gizli))
    expect(diger).toHaveAttribute('aria-expanded', 'false')
    diger.focus()
    await user.keyboard('{Enter}')
    const menu = screen.getByRole('menu')
    const ogeler = within(menu).getAllByRole('menuitem')
    expect(ogeler).toHaveLength(gizli)
    expect(ogeler[0]).toHaveFocus()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).toBeNull()
    expect(kapandi).not.toHaveBeenCalled()
    await user.click(diger)
    const son = within(screen.getByRole('menu')).getAllByRole('menuitem').at(-1)!
    await user.click(son)
    expect(onChange).toHaveBeenCalledWith('gecmis')
  })

  it('açık sekme menüdeyken bile çubukta görünür; ok tuşları görünür sekmeler arasında gezer', async () => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    render(<OverflowTabs label="Çekmece sekmeleri" items={SEKMELER} active="gecmis" onChange={onChange} width={420} />)
    expect(screen.getByRole('tab', { name: /Tedarikçi geçmişi/ })).toHaveAttribute('aria-selected', 'true')
    screen.getByRole('tab', { name: /Tedarikçi geçmişi/ }).focus()
    await user.keyboard('{Home}')
    expect(onChange).toHaveBeenCalledWith('ozet')
  })
})

describe('Üst şerit — 4–6 sayı tek kutu', () => {
  it('stripColumns: 6 sayı → 960: 6×1 · 560: 3×2 · 420: 2×3', () => {
    expect(stripColumns(960, 6)).toBe(6)
    expect(stripColumns(560, 6)).toBe(3)
    expect(stripColumns(420, 6)).toBe(2)
    expect(stripColumns(960, 4)).toBe(4)
  })

  const ITEMS = [
    { key: 'a', label: 'Tutar', value: '309.520', unit: 'TL' },
    { key: 'b', label: 'Kalem', value: '3' },
    { key: 'c', label: 'Teslim', value: null },
    { key: 'd', label: 'Termin', value: '12.12', sub: '+4 gün', mark: 'dikkat' as const },
    { key: 'e', label: 'Değişim', value: '+%3,2', spark: [1, 2, 3, 2, 4] },
    { key: 'f', label: 'Teklif', value: '4' },
  ]

  it.each([
    [960, 6, 1],
    [560, 3, 2],
    [420, 2, 3],
  ])('%i px → %i sütun × %i satır', (w, cols, rows) => {
    const { container } = render(<MetricStrip items={ITEMS} width={w} />)
    const grid = container.querySelector('.dui-mstrip')!
    expect(grid).toHaveAttribute('data-cols', String(cols))
    expect(grid).toHaveAttribute('data-rows', String(rows))
  })

  it('veri yok "veri yok" der (0 değil); renk yalnız 8 px işarette; sparkline isteğe bağlı', () => {
    const { container } = render(<MetricStrip items={ITEMS} width={960} />)
    const teslim = screen.getByText('Teslim').closest('.dui-mstrip__cell')!
    expect(teslim).toHaveTextContent('veri yok')
    expect(teslim).not.toHaveTextContent('0')
    const isaret = container.querySelectorAll('.dui-mstrip__mark')
    expect(isaret).toHaveLength(1)
    expect(isaret[0]).toHaveClass('dui-mstrip__mark--dikkat')
    expect(screen.getByText('Termin').closest('.dui-mstrip__cell')!.querySelector('.dui-mstrip__value')).not.toHaveAttribute('style')
    // Tur 55 vurgu dili (bilerek değişti): işaret renkli nokta değil Lucide ikonu — sparkline sayımı işaret dışından
    expect(isaret[0]!.querySelector('svg')).not.toBeNull()
    expect(container.querySelectorAll('.dui-mstrip svg:not(.dui-icon)')).toHaveLength(1)
  })
})

describe('Bölüm başlığı + Kaynak satırı', () => {
  it('ad + mono sayı + (i)', () => {
    render(<SectionHead title="Tedarikçiler" count={214} info="Açıklama" />)
    expect(screen.getByRole('heading', { name: /Tedarikçiler/ })).toBeInTheDocument()
    expect(screen.getByText('214')).toHaveClass('dui-num')
    expect(screen.getByRole('button', { name: /Tedarikçiler/ })).toBeInTheDocument()
  })

  it('kaynak: dosya bağlantısı (Yükleme çekmecesi) + tarih + (i)', async () => {
    const user = userEvent.setup()
    const ac = vi.fn()
    render(<SourceLine label="Siparişler" file="ornek_dosya.xlsx" onOpenFile={ac} date="02.10.2026" info="Kaynak açıklaması" />)
    await user.click(screen.getByRole('button', { name: 'ornek_dosya.xlsx' }))
    expect(ac).toHaveBeenCalled()
    expect(screen.getByText(/02\.10\.2026/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Kaynak/ })).toBeInTheDocument()
  })

  it('kaynak dosyası bilinmiyorsa "veri yok" (uydurma ad yok)', () => {
    render(<SourceLine label="Siparişler" file={null} date={null} />)
    expect(screen.getByText('veri yok')).toBeInTheDocument()
  })
})

interface Satir {
  id: string
  ad: string
  tutar: number
}
const satirlar = (n: number): Satir[] => Array.from({ length: n }, (_, i) => ({ id: `s${i}`, ad: `Kayıt ${i + 1}`, tutar: (i + 1) * 10 }))
const KOLON: Column<Satir>[] = [
  { key: 'ad', header: 'Ad', cell: (r) => r.ad },
  { key: 'tutar', header: 'Tutar', cell: (r) => r.tutar, align: 'end', mono: true },
]

describe('Toplamlı liste — gerçek toplam, önizleme, 20\'şer yükleme, sessiz kesme yok', () => {
  it('önizleme: ilk 5 + başlıkta "5 / 200" + "Tümü · <sekme>"', async () => {
    const user = userEvent.setup()
    const tumu = vi.fn()
    render(<TotalList title="Siparişler" label="Siparişler" rows={satirlar(200)} total={200} columns={KOLON} rowKey={(r) => r.id} mode="onizleme" tabLabel="Siparişler" onAll={tumu} />)
    expect(screen.getByRole('heading', { name: /Siparişler/ })).toHaveTextContent('5 / 200')
    expect(screen.getAllByText(/^Kayıt \d+$/)).toHaveLength(5)
    await user.click(screen.getByRole('button', { name: 'Tümü · Siparişler' }))
    expect(tumu).toHaveBeenCalled()
  })

  it('toplam bilinmiyorsa "veri yok" yazar, uydurmaz', () => {
    render(<TotalList title="Siparişler" label="Siparişler" rows={satirlar(3)} total={null} columns={KOLON} rowKey={(r) => r.id} mode="onizleme" tabLabel="Siparişler" />)
    expect(screen.getByRole('heading', { name: /Siparişler/ })).toHaveTextContent(/3 \/ veri yok/)
  })

  it('sekme kipi: 20 satır; çekmece gövdesi kayınca 20 daha; sonda "Tümünü göster ↗"', async () => {
    const goster = vi.fn()
    render(<TotalList title="Siparişler" label="Siparişler" rows={satirlar(45)} total={45} columns={KOLON} rowKey={(r) => r.id} mode="sekme" tabLabel="Siparişler" onShowAll={goster} />)
    const heading = screen.getByRole('heading', { name: /Siparişler/ })
    expect(heading).toHaveTextContent('20 / 45')
    const kayan = document.querySelector('.dui-tlist__scroll') as HTMLElement
    expect(kayan).toBeTruthy()
    govdeKaydir(kayan, 600)
    expect(heading).toHaveTextContent('40 / 45')
    govdeKaydir(kayan, 1400)
    expect(heading).toHaveTextContent('45 / 45')
    expect(screen.getByText(/45 \/ 45 · listenin sonu/)).toBeInTheDocument()
    await userEvent.setup().click(screen.getByRole('button', { name: /Tümünü göster/ }))
    expect(goster).toHaveBeenCalled()
  })

  it('sekme kipi sunucudan sayfalı: satır bitince onLoadMore; yüklenirken "41–60 yükleniyor"', () => {
    const more = vi.fn()
    const { rerender } = render(
      <TotalList title="Siparişler" label="Siparişler" rows={satirlar(40)} total={200} columns={KOLON} rowKey={(r) => r.id} mode="sekme" tabLabel="Siparişler" onLoadMore={more} />,
    )
    const kayan = document.querySelector('.dui-tlist__scroll') as HTMLElement
    govdeKaydir(kayan, 600) // 20 → 40 (eldeki satırlar)
    govdeKaydir(kayan, 1400) // eldekiler bitti → sunucudan iste
    expect(more).toHaveBeenCalledTimes(1)
    rerender(<TotalList title="Siparişler" label="Siparişler" rows={satirlar(40)} total={200} columns={KOLON} rowKey={(r) => r.id} mode="sekme" tabLabel="Siparişler" onLoadMore={more} loading />)
    expect(screen.getByText('41–60 yükleniyor')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Tümünü göster/ })).toBeNull()
  })
})

interface Ted {
  id: string
  ad: string
  aralik: string
  toplam: string
  teslim: string
  son: string
}
const TEDLER: Ted[] = [
  { id: 't1', ad: 'Örnek Birinci Ticaret Anonim Şirketi Uzun Ad', aralik: '16,90–18,42', toplam: '18,9 Mn', teslim: '14 gün', son: '27.11.2024' },
  { id: 't2', ad: 'İkinci Örnek Ltd.', aralik: '16,70–17,95', toplam: '4,1 Mn', teslim: '18 gün', son: '19.11.2024' },
]
const TKOLON: Column<Ted>[] = [
  { key: 'ad', header: 'Ad', cell: (r) => r.ad, sortValue: (r) => r.ad, compact: 'id' },
  { key: 'aralik', header: 'En düşük–en yüksek', cell: (r) => r.aralik, compact: 'sub' },
  { key: 'toplam', header: 'Toplam', cell: (r) => r.toplam, align: 'end', compact: 'value' },
  { key: 'teslim', header: 'Teslim', cell: (r) => r.teslim, compact: 'sub' },
  { key: 'son', header: 'Son alım', cell: (r) => r.son, compact: 'value' },
  { key: 'not', header: 'Not', cell: () => 'ek bilgi', compact: 'detail' },
]

describe('K7 tablo kuralı — DataTable genişlik duyarlı kip', () => {
  it('compactColumns: 560/420 en çok 4 sütun; kalanlar alt yazı/ayrıntı; 960 tam', () => {
    const tam = compactColumns(TKOLON, 960)
    expect(tam.shown).toHaveLength(6)
    for (const w of [560, 420]) {
      const d = compactColumns(TKOLON, w)
      expect(d.shown.length).toBeLessThanOrEqual(4)
      expect(d.shown[0]!.key).toBe('ad')
      expect(d.sub.map((c) => c.key)).toEqual(['aralik', 'teslim'])
      expect(d.detail.map((c) => c.key)).toContain('not')
    }
    // rolsüz sütunlarda da 4 sütun kuralı (ilk sütun kimlik)
    const rolsuz = TKOLON.map((c) => ({ ...c, compact: undefined }))
    expect(compactColumns(rolsuz, 420).shown).toHaveLength(4)
  })

  it('dar kip: 4 sütun başlığı; kimlik altında gri alt yazı; kimlik 2 satır + title; yatay kaydırma yok', () => {
    const { container } = render(<DataTable label="Tablo" rows={TEDLER} columns={TKOLON} rowKey={(r) => r.id} fit fitWidth={420} />)
    const grid = screen.getByRole('grid', { name: 'Tablo' })
    expect(grid).toHaveClass('dui-table--dar')
    expect(within(grid).getAllByRole('columnheader')).toHaveLength(3)
    const alt = container.querySelector('.dui-table__alt')!
    expect(alt).toHaveTextContent('16,90–18,42 · 14 gün')
    const kimlik = container.querySelector('.dui-table__kimlik')!
    expect(kimlik).toHaveAttribute('title', TEDLER[0]!.ad)
    expect(grid.style.getPropertyValue('--dui-table-min')).toBe('0px')
  })

  it('dar kip: satıra dokununca ayrıntı açılır (gizli alanlar + "aç" düğmesi çekmeceyi açar)', async () => {
    const user = userEvent.setup()
    const ac = vi.fn()
    render(<DataTable label="Tablo" rows={TEDLER} columns={TKOLON} rowKey={(r) => r.id} fit fitWidth={420} onOpen={ac} openLabel="Ayrıntıyı aç" />)
    const satir = screen.getAllByRole('row')[1]!
    await user.click(satir)
    expect(ac).not.toHaveBeenCalled()
    const ayr = screen.getByRole('region', { name: /ayrıntı/i })
    expect(ayr).toHaveTextContent('Not')
    expect(ayr).toHaveTextContent('ek bilgi')
    await user.click(within(ayr).getByRole('button', { name: 'Ayrıntıyı aç' }))
    expect(ac).toHaveBeenCalledWith(TEDLER[0])
  })

  it('960: tam tablo (6 sütun), kip yok; matris kipinde ilk sütun sabit + yatay kaydırma serbest', () => {
    const { unmount } = render(<DataTable label="Tablo" rows={TEDLER} columns={TKOLON} rowKey={(r) => r.id} fit fitWidth={960} />)
    expect(within(screen.getByRole('grid')).getAllByRole('columnheader')).toHaveLength(6)
    expect(screen.getByRole('grid')).not.toHaveClass('dui-table--dar')
    unmount()
    render(<DataTable label="Matris" rows={TEDLER} columns={TKOLON} rowKey={(r) => r.id} fit fitWidth={420} matrix />)
    const g = screen.getByRole('grid', { name: 'Matris' })
    expect(g).toHaveClass('dui-table--matris')
    expect(within(g).getAllByRole('columnheader')).toHaveLength(6)
  })
})

describe('Varlık bağlantısı — tek kaynak, klavye, dokunma', () => {
  it('Enter ve Space ile açar; LinkButton aynı parçadır', async () => {
    const user = userEvent.setup()
    const ac = vi.fn()
    render(
      <>
        <EntityLink onOpen={ac}>Örnek Kayıt</EntityLink>
        <LinkButton onClick={() => {}}>Eski</LinkButton>
      </>,
    )
    const b = screen.getByRole('button', { name: 'Örnek Kayıt' })
    expect(b).toHaveClass('dui-entity')
    expect(screen.getByRole('button', { name: 'Eski' })).toHaveClass('dui-entity')
    b.focus()
    await user.keyboard('{Enter}')
    await user.keyboard(' ')
    expect(ac).toHaveBeenCalledTimes(2)
  })

  it('blok kipi ≥44 px dokunma satırı (CSS) + odak halkası + hover zemini', () => {
    render(
      <EntityLink onOpen={() => {}} block>
        Satır
      </EntityLink>,
    )
    expect(screen.getByRole('button', { name: 'Satır' })).toHaveClass('dui-entity--blok')
    expect(kural('.dui-entity--blok')).toMatch(/min-height:\s*44px/)
    expect(css).toMatch(/\.dui-entity:focus-visible\s*\{[^}]*outline:\s*2px solid var\(--dui-color-accent\)/)
    expect(css).toMatch(/\.dui-entity:hover\s*\{[^}]*background/)
  })
})

describe('Çekmece sekme tanımı (sekme → soru → içerik) — uyum katmanı', () => {
  it('bugünkü sipariş sekmeleri yeni yapıda: her sekmenin sorusu ve içeriği var', () => {
    const t = eskiSekmeTanimi({ kind: 'siparis', id: 1 }, { teklifler: 4, kalemler: 3 })
    expect(t.sekmeler.map((s) => s.key)).toEqual(['ozet', 'surec', 'karne', 'teklifler', 'kalemler'])
    expect(t.sekmeler.find((s) => s.key === 'kalemler')?.sayi).toBe(3)
    for (const s of t.sekmeler) {
      expect(s.soru.length).toBeGreaterThan(3)
      expect(typeof s.icerik).toBe('function')
    }
    expect(t.varsayilan).toBe('ozet')
  })

  it('tedarikçi / ürün / kalem / firma tanımları bugünkü sekmeleri korur', () => {
    expect(eskiSekmeTanimi({ kind: 'tedarikci', id: 1 }, {}).sekmeler.map((s) => s.key)).toEqual(['ozet', 'urunler', 'teklifler'])
    expect(eskiSekmeTanimi({ kind: 'urun', id: 1 }, {}).sekmeler.map((s) => s.key)).toEqual(['ozet', 'fiyat', 'tedarikciler', 'siparisler'])
    expect(eskiSekmeTanimi({ kind: 'kalem', id: 1 }, {}).sekmeler.map((s) => s.key)).toEqual(['ozet', 'fiyat'])
    expect(eskiSekmeTanimi({ kind: 'firma', id: 1 }, {}).sekmeler.map((s) => s.key)).toEqual(['ozet'])
  })
})

describe('ui katmanı: yeni iskelet parçaları iş alanı kelimesi içermez', () => {
  it.each(['MetricStrip.tsx', 'SectionHead.tsx', 'TotalList.tsx', 'OverflowTabs.tsx', 'DataTable.tsx', 'Controls.tsx', 'Drawer.tsx', 'useMedia.ts', 'TimePlots.tsx'])('%s', (f) => {
    const src = readFileSync(resolve(__dirname, '../ui', f), 'utf8')
    expect(src.match(/sipariş|tedarikçi|teklif|ürün|fatura|kalem|firma|satınalma/i), f).toBeNull()
  })
  // Tur 88-E: stil dosyalarının yorumları da (baskı ve telefon katmanı temizlendi; diğer css dosyaları henüz taranmıyor)
  it.each(['print.css', 'mobil.css'])('%s', (f) => {
    const src = readFileSync(resolve(__dirname, '../ui', f), 'utf8')
    expect(src.match(/sipariş|tedarikçi|teklif|ürün|fatura|kalem|firma|satınalma/i), f).toBeNull()
  })
})

/**
 * m25-iskelet örneği (Sipariş · 560 × 900) — Denk UI vitrini yok; iskeletin beş bölgesi parçalarla burada kurulur.
 * Dalga 2 çekmeceleri aynı sırayı izler: başlık (tür · ad · kapsam · sekmeler) → üst şerit → analiz → listeler → kaynak.
 * Değerler UYDURMA.
 */
describe('m25-iskelet örneği — beş bölge parçalarla', () => {
  it('başlık · üst şerit · bölüm · toplamlı liste · kaynak aynı çekmecede, sırayla', () => {
    const ornek = satirlar(200)
    render(
      <Drawer
        title="Örnek Kayıt 4500100"
        kind={<span>Kayıt</span>}
        depth={0}
        fromTop={0}
        isTop
        onClose={() => {}}
        scope={<span>Örnek Kapsam · 27.11.2024</span>}
        tabs={<OverflowTabs label="Çekmece sekmeleri" items={SEKMELER} active="ozet" onChange={() => {}} width={520} />}
      >
        <MetricStrip
          width={520}
          items={[
            { key: 'tutar', label: 'Tutar', value: '309.520', unit: 'TL' },
            { key: 'adet', label: 'Satır', value: '3' },
            { key: 'teslim', label: 'Teslim alınan', value: '2 / 3' },
            { key: 'termin', label: 'Termin', value: '12.12', sub: '+4 gün', mark: 'dikkat' },
            { key: 'degisim', label: 'Son alıma göre', value: '+%3,2' },
            { key: 'sira', label: 'Sıra', value: null },
          ]}
        />
        <section>
          <SectionHead title="Süreç zaman çizelgesi" count="talep → termin" info="Olağan süre: aynı grubun medyanı." />
        </section>
        <TotalList title="Geçmiş" label="Geçmiş" rows={ornek} total={200} columns={KOLON} rowKey={(r) => r.id} mode="onizleme" tabLabel="Geçmiş" onAll={() => {}} />
        <SourceLine label="Kayıtlar" file="ornek_dokum.xlsx" onOpenFile={() => {}} date="02.10.2026" info="Kaynak dosya ve içeri aktarma." />
      </Drawer>,
    )
    const body = document.querySelector('.dui-drawer__body')!
    const bolgeler = ['.dui-mstrip', '.dui-shead', '.dui-tlist', '.dui-source'].map((s) => body.querySelector(s))
    bolgeler.forEach((b) => expect(b).toBeTruthy())
    for (let i = 1; i < bolgeler.length; i++) {
      expect(bolgeler[i - 1]!.compareDocumentPosition(bolgeler[i]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    }
    expect(document.querySelector('.dui-mstrip')).toHaveAttribute('data-cols', '3')
    expect(screen.getByRole('heading', { name: /Geçmiş/ })).toHaveTextContent('5 / 200')
    expect(screen.getByRole('button', { name: 'Tümü · Geçmiş' })).toBeInTheDocument()
  })
})

describe('Ek (KAPI): Varlık bağlantısı satırın kendi tıklamasını tetiklemez', () => {
  it('fare: satır onClick çalışmaz, bağlantı açar', async () => {
    const user = userEvent.setup()
    const satir = vi.fn()
    const ac = vi.fn()
    render(
      <div role="row" onClick={satir}>
        <EntityLink onOpen={ac}>Örnek</EntityLink>
      </div>,
    )
    await user.click(screen.getByRole('button', { name: 'Örnek' }))
    expect(ac).toHaveBeenCalledTimes(1)
    expect(satir).not.toHaveBeenCalled()
  })

  it('klavye Enter/Space: satırın onKeyDown ve onClick çalışmaz', async () => {
    const user = userEvent.setup()
    const tik = vi.fn()
    const tus = vi.fn()
    const ac = vi.fn()
    render(
      <div role="row" onClick={tik} onKeyDown={tus}>
        <LinkButton onClick={ac}>Örnek</LinkButton>
      </div>,
    )
    screen.getByRole('button', { name: 'Örnek' }).focus()
    await user.keyboard('{Enter}')
    await user.keyboard(' ')
    expect(ac).toHaveBeenCalledTimes(2)
    expect(tik).not.toHaveBeenCalled()
    expect(tus).not.toHaveBeenCalled()
  })

  it('DataTable hücresindeki bağlantı tablonun onOpen\'ını tetiklemez', async () => {
    const user = userEvent.setup()
    const satirAc = vi.fn()
    const bag = vi.fn()
    const kol: Column<Satir>[] = [{ key: 'ad', header: 'Ad', cell: (r) => <EntityLink onOpen={() => bag(r.id)}>{r.ad}</EntityLink> }]
    render(<DataTable label="Tablo" rows={satirlar(2)} columns={kol} rowKey={(r) => r.id} onOpen={satirAc} />)
    await user.click(screen.getByRole('button', { name: 'Kayıt 1' }))
    expect(bag).toHaveBeenCalledWith('s0')
    expect(satirAc).not.toHaveBeenCalled()
  })
})

describe('Ek (KAPI): K3 "Sekmelerde" dizini', () => {
  const OGELER = [
    { key: 'urunler', label: 'Ürünler', desc: 'Ne alıyoruz · Ürünler', count: 10 },
    { key: 'fiyat', label: 'Fiyat', desc: 'Fiyat endeksi · Fiyat davranışı' },
    { key: 'siparisler', label: 'Siparişler', desc: 'tam liste · kaydırınca yüklenir', count: 200 },
  ]
  it('her satır: ad · içindekiler · sayı (mono) · ›; tıklayınca o sekme açılır', async () => {
    const user = userEvent.setup()
    const ac = vi.fn()
    render(<SekmeDizini items={OGELER} onOpen={ac} />)
    expect(screen.getByRole('heading', { name: 'Sekmelerde' })).toBeInTheDocument()
    const satirlar = screen.getAllByRole('button')
    expect(satirlar).toHaveLength(3)
    expect(satirlar[0]).toHaveTextContent('Ürünler')
    expect(satirlar[0]).toHaveTextContent('Ne alıyoruz · Ürünler')
    expect(satirlar[0]!.querySelector('.dui-num')).toHaveTextContent('10')
    expect(satirlar[1]!.querySelector('.dui-num')).toBeNull() // sayı yoksa uydurulmaz
    expect(satirlar[0]!.querySelector('svg')).toBeTruthy()
    await user.click(satirlar[2]!)
    expect(ac).toHaveBeenCalledWith('siparisler')
  })

  it('klavye: Tab ile satıra gelinir, Enter ve Space açar; satır ≥44 px (CSS)', async () => {
    const user = userEvent.setup()
    const ac = vi.fn()
    render(<SekmeDizini items={OGELER} onOpen={ac} />)
    await user.tab()
    expect(screen.getAllByRole('button')[0]).toHaveFocus()
    await user.keyboard('{Enter}')
    await user.tab()
    await user.keyboard(' ')
    expect(ac.mock.calls).toEqual([['urunler'], ['fiyat']])
    expect(kural('.dui-sdizin__row')).toMatch(/min-height:\s*44px/)
  })

  it('DrawerBody tanımından otomatik: açık sekme hariç, içindekiler = soru, sayı = rozet', () => {
    const t = eskiSekmeTanimi({ kind: 'siparis', id: 1 }, { teklifler: 4, kalemler: 3 })
    const o = sekmeDiziniOgeleri(t, 'ozet')
    expect(o.map((x) => x.key)).toEqual(['surec', 'karne', 'teklifler', 'kalemler'])
    expect(o.find((x) => x.key === 'kalemler')).toMatchObject({ label: 'Kalemler', desc: 'Hangi kalemler alındı?', count: 3 })
  })
})
