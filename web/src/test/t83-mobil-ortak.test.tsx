import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DataTable, Segmented, Tabs, type Column } from '../ui'
import { Drawer } from '../ui/Drawer'

// Tur 83 (telefon ölçümü 2026-11-06): ana liste telefonda/tablette sayfalanır (500 satır sayfaya dökülmez), gezgin tek
// satır grubu, menüsüz sekme çubuğu telefonda "Diğer" kipine geçer, segment telefonda seçim çipi, çekmece alt bilgisi gövdede.
type R = { id: string; n: number }
const ROWS: R[] = Array.from({ length: 500 }, (_, i) => ({ id: `s${i}`, n: i }))
const COLS: Column<R>[] = [
  { key: 'id', header: 'Kimlik', cell: (r) => r.id, sortValue: (r) => r.id },
  { key: 'n', header: 'Sayı', cell: (r) => String(r.n), sortValue: (r) => r.n },
]

/** genişlik: 390 telefon · 768 tablet · 1366 masaüstü — `max-width: Npx` sorguları bu genişliğe göre */
function ekran(genislik: number) {
  vi.stubGlobal('matchMedia', (q: string) => {
    const m = /max-width:\s*(\d+)px/.exec(q)
    return {
      matches: m ? genislik <= Number(m[1]) : false,
      media: q,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    }
  })
}
beforeEach(() => ekran(1366))
afterEach(() => vi.unstubAllGlobals())

const grid = () => screen.getByRole('grid', { name: 'Siparişler' })

describe('Tur 83 — ana liste telefonda sayfalanır', () => {
  it('telefonda fill tablo 500 satırda 25 satır + "1–25 / 500" gezgini', () => {
    ekran(390)
    render(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="Siparişler" height="fill" />)
    const nav = screen.getByTestId('tablo-sayfa')
    expect(nav).toHaveTextContent('1–25 / 500')
    expect(nav).toHaveTextContent('1 / 20')
    expect(grid()).toHaveAttribute('aria-rowcount', '26') // 25 veri + başlık: sayfaya 500 satır dökülmez
    fireEvent.click(within(nav).getByRole('button', { name: /Sonraki/ }))
    expect(nav).toHaveTextContent('26–50 / 500')
  })

  it('tablette (768) de sayfalanır', () => {
    ekran(768)
    render(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="Siparişler" height="fill" />)
    expect(screen.getByTestId('tablo-sayfa')).toHaveTextContent('1–25 / 500')
  })

  it('masaüstünde fill davranışı değişmez: gezgin yok, tüm satırlar tabloda', () => {
    render(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="Siparişler" height="fill" />)
    expect(screen.queryByTestId('tablo-sayfa')).toBeNull()
    expect(grid()).toHaveAttribute('aria-rowcount', '501')
  })

  it('telefonda fill olmayan tablo varsayılan sayfalanmaz (yalnız sayfanın ana tablosu)', () => {
    ekran(390)
    render(<DataTable rows={ROWS.slice(0, 40)} columns={COLS} rowKey={(r) => r.id} label="Siparişler" />)
    expect(screen.queryByTestId('tablo-sayfa')).toBeNull()
  })

  it('etkin satır başka sayfadaysa o sayfa açılır', () => {
    ekran(390)
    const { rerender } = render(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="Siparişler" height="fill" seciliSatir={null} />)
    expect(screen.getByTestId('tablo-sayfa')).toHaveTextContent('1–25 / 500')
    rerender(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="Siparişler" height="fill" seciliSatir="s130" />)
    expect(screen.getByTestId('tablo-sayfa')).toHaveTextContent('126–150 / 500')
    // kullanıcı sonra sayfa değiştirebilir — etkin satır geri çekmez
    fireEvent.click(within(screen.getByTestId('tablo-sayfa')).getByRole('button', { name: /Önceki/ }))
    expect(screen.getByTestId('tablo-sayfa')).toHaveTextContent('101–125 / 500')
  })

  it('sona eklenerek büyüyen liste (onNearEnd) okunan sayfada kalır; ara sayfada yükleme tetiklenmez', () => {
    ekran(390)
    const yukle = vi.fn()
    const { rerender } = render(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="Siparişler" height="fill" onNearEnd={yukle} />)
    fireEvent.click(within(screen.getByTestId('tablo-sayfa')).getByRole('button', { name: /Sonraki/ }))
    expect(yukle).not.toHaveBeenCalled()
    const daha = [...ROWS, ...Array.from({ length: 500 }, (_, i) => ({ id: `t${i}`, n: 500 + i }))]
    rerender(<DataTable rows={daha} columns={COLS} rowKey={(r) => r.id} label="Siparişler" height="fill" onNearEnd={yukle} />)
    expect(screen.getByTestId('tablo-sayfa')).toHaveTextContent('26–50 / 1.000')
  })

  it('gezgin: Önceki · no · Sonraki tek satır grubunda (sarmaz)', () => {
    ekran(390)
    render(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="Siparişler" height="fill" />)
    const nav = screen.getByTestId('tablo-sayfa')
    const grup = nav.querySelector('.dui-tablo-sayfa__gez')
    expect(grup).not.toBeNull()
    expect(within(grup as HTMLElement).getByRole('button', { name: /Önceki/ })).toBeInTheDocument()
    expect(within(grup as HTMLElement).getByRole('button', { name: /Sonraki/ })).toBeInTheDocument()
    expect(grup).toHaveTextContent('1 / 20')
    expect(nav.querySelector('.dui-tablo-sayfa__sayi')).toHaveTextContent('1–25 / 500')
  })
})

describe('Tur 83 — ortak bileşenlerin telefon kipi', () => {
  const SEKMELER = [
    { key: 'a', label: 'Tümü', count: 120 },
    { key: 'b', label: 'Gecikmiş', count: 40 },
    { key: 'c', label: 'Bugün', count: 8 },
    { key: 'd', label: 'Termin yok', count: 12 },
  ] as const

  it('menüsüz sekme çubuğu telefonda "Diğer" kipine geçer (sarmaz)', () => {
    ekran(390)
    render(<Tabs label="Kuyruk" items={[...SEKMELER]} active="a" onChange={() => {}} width={200} overflow={false} />)
    expect(document.querySelector('.dui-otabs--hepsi')).toBeNull()
    expect(screen.getAllByRole('tab').length).toBeLessThan(SEKMELER.length)
  })

  it('menüsüz sekme çubuğu masaüstünde hepsini gösterir (değişmedi)', () => {
    render(<Tabs label="Kuyruk" items={[...SEKMELER]} active="a" onChange={() => {}} width={200} overflow={false} />)
    expect(screen.getAllByRole('tab')).toHaveLength(SEKMELER.length)
  })

  it('6 seçenekli segment telefonda seçim çipi, masaüstünde radyo grubu', () => {
    const SECENEK = ['Tutar', 'Adet', 'Sipariş sayısı', 'Ortalama fiyat', 'Tedarikçi sayısı', 'Pay'].map((l, i) => ({ value: `o${i}`, label: l }))
    const degis = vi.fn()
    const { unmount } = render(<Segmented label="Ölçü" options={SECENEK} value="o0" onChange={degis} />)
    expect(screen.getByRole('radiogroup', { name: 'Ölçü' })).toBeInTheDocument()
    unmount()
    ekran(390)
    render(<Segmented label="Ölçü" options={SECENEK} value="o0" onChange={degis} />)
    expect(screen.queryByRole('radiogroup')).toBeNull()
    fireEvent.change(screen.getByLabelText('Ölçü'), { target: { value: 'o3' } })
    expect(degis).toHaveBeenCalledWith('o3')
  })

  it('çekmece: telefonda alt bilgi gövdede, Esc ipucu başlıkta değil (CSS) — masaüstünde başlıkta', () => {
    ekran(390)
    const { unmount } = render(
      <Drawer title="SIP-1" depth={0} fromTop={0} isTop onClose={() => {}} sub={<span>alt bilgi</span>}>
        <p>gövde</p>
      </Drawer>,
    )
    expect(screen.getByText('alt bilgi').closest('.dui-drawer__body')).not.toBeNull()
    unmount()
    ekran(1366)
    render(
      <Drawer title="SIP-1" depth={0} fromTop={0} isTop onClose={() => {}} sub={<span>alt bilgi</span>}>
        <p>gövde</p>
      </Drawer>,
    )
    expect(screen.getByText('alt bilgi').closest('.dui-drawer__head')).not.toBeNull()
  })
})
