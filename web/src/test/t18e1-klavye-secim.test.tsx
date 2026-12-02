/**
 * Tur 18 · 18E1 — klavye + seçim çekirdeği (ui katmanı). Kaynak: TARAMA-18D §1/§4, ENVANTER-18B şüphe 1–6, 12.
 * Ş1 açılışta tablo odak · Ş2 çocuk öğeden tuş + kutu tıklaması sonrası odak · Ş3 çekmece/diyalog odak dönüşü ·
 * Ş4 Shift/Ctrl tık · Ş5 Esc seçimi temizler (tek yer: SelectionBar) · Ş6 yalın çekmece Esc · Ş12 değiştiricili tuş ·
 * YENİ-8 telefonda uzun bas seçim.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { DataTable, Dialog, Drawer, DrawerStack, SelectionBar, type Column } from '../ui'

type R = { id: string; ad: string }
const ROWS: R[] = Array.from({ length: 8 }, (_, i) => ({ id: `r${i}`, ad: `Kayıt ${i}` }))
const COLS: Column<R>[] = [{ key: 'ad', header: 'Ad', cell: (r) => r.ad, phoneSlot: 'title' }]

function Tablo(p: { onOpen?: (r: R) => void; fill?: boolean; onSel?: (s: Set<string>) => void }) {
  const [sel, setSel] = useState<Set<string>>(new Set())
  return (
    <DataTable
      rows={ROWS}
      columns={COLS}
      rowKey={(r) => r.id}
      label="Deneme"
      onOpen={p.onOpen}
      selectable
      selected={sel}
      onSelectionChange={(s) => {
        setSel(s)
        p.onSel?.(s)
      }}
      height={p.fill ? 'fill' : 480}
    />
  )
}
const grid = () => screen.getByRole('grid', { name: 'Deneme' })
const satirlar = () => within(grid()).getAllByRole('row').slice(1)
const seciliSira = () => satirlar().map((r, i) => (r.getAttribute('aria-selected') === 'true' ? i : -1)).filter((i) => i >= 0)
const etkin = () => satirlar().findIndex((r) => r.className.includes('dui-table__row--active'))

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('Ş1 — liste sayfası açılınca tablo odak alır', () => {
  it('doldurma kipindeki tablo, odak boştayken (body) odak alır; j çalışır', async () => {
    const user = userEvent.setup()
    render(<Tablo fill />)
    expect(document.activeElement).toBe(grid())
    await user.keyboard('jj')
    expect(etkin()).toBe(2)
  })
  it('odak bir giriş kutusundaysa (arama yazılıyor) odağı çalmaz', () => {
    render(
      <>
        <input aria-label="ara" autoFocus defaultValue="abc" />
        <Tablo fill />
      </>,
    )
    expect(document.activeElement).toBe(screen.getByLabelText('ara'))
  })
})

describe('Ş2 — hücre içi düğmeden tuş ve kutu tıklaması sonrası odak', () => {
  it('kutu tıklanınca odak tabloya döner, etkin satır o satır olur; j + x sonraki satırı seçer', async () => {
    const user = userEvent.setup()
    render(<Tablo />)
    await user.click(within(satirlar()[0]!).getByRole('checkbox'))
    expect(document.activeElement).toBe(grid())
    await user.keyboard('jx')
    expect(seciliSira()).toEqual([0, 1])
  })
  it('odak hücre içi düğmedeyken j/x yine tablo kısayoludur', async () => {
    const user = userEvent.setup()
    render(<Tablo />)
    within(satirlar()[0]!).getByRole('checkbox').focus()
    await user.keyboard('jx')
    expect(seciliSira()).toEqual([1])
  })
})

describe('Ş3 — çekmece ve diyalog kapanınca odak önceki yere (tabloya) döner', () => {
  function Sahne({ yigin }: { yigin?: boolean }) {
    const [acik, setAcik] = useState<R | null>(null)
    return (
      <>
        <Tablo onOpen={setAcik} />
        {acik && !yigin && (
          <Drawer depth={0} fromTop={0} isTop onClose={() => setAcik(null)} title={acik.ad}>
            gövde
          </Drawer>
        )}
        {yigin && <DrawerStack layers={acik ? [{ key: acik.id, title: acik.ad, crumb: acik.ad, content: 'gövde' }] : []} onCloseTop={() => setAcik(null)} />}
      </>
    )
  }
  it('Enter → çekmece → Esc → j: odak tabloda, gezinme etkin satırdan sürer (DrawerStack)', async () => {
    const user = userEvent.setup()
    render(<Sahne yigin />)
    grid().focus()
    await user.keyboard('jj{Enter}')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.activeElement).toBe(grid())
    await user.keyboard('j')
    expect(etkin()).toBe(3)
  })
  it('satır tıklaması → yalın çekmece → kapat düğmesi: odak tabloya döner', async () => {
    const user = userEvent.setup()
    render(<Sahne />)
    await user.click(satirlar()[3]!)
    await user.click(screen.getByRole('button', { name: 'Çekmeceyi kapat' }))
    expect(document.activeElement).toBe(grid())
    expect(etkin()).toBe(3)
  })
  it('çekmeceyi hücre içi düğme açtıysa kapanınca odak düğmeye değil TABLOYA döner', async () => {
    const user = userEvent.setup()
    function H() {
      const [acik, setAcik] = useState(false)
      const cols: Column<R>[] = [{ key: 'ad', header: 'Ad', cell: (r) => <button onClick={() => setAcik(true)}>{r.ad}</button> }]
      return (
        <>
          <DataTable rows={ROWS} columns={cols} rowKey={(r) => r.id} label="Deneme" />
          {acik && (
            <Drawer depth={0} fromTop={0} isTop onClose={() => setAcik(false)} title="x">
              gövde
            </Drawer>
          )}
        </>
      )
    }
    render(<H />)
    await user.click(screen.getByRole('button', { name: 'Kayıt 2' }))
    await user.keyboard('{Escape}')
    expect(document.activeElement).toBe(grid())
  })
  it('diyalog kapanınca, açan öğe artık yoksa odak tabloya düşer (body değil)', async () => {
    const user = userEvent.setup()
    function D() {
      const [acik, setAcik] = useState(false)
      return (
        <>
          <Tablo />
          {!acik && <button onClick={() => setAcik(true)}>aç</button>}
          <Dialog open={acik} title="Onay" actions={<button onClick={() => setAcik(false)}>Vazgeç</button>} onClose={() => setAcik(false)} />
        </>
      )
    }
    render(<D />)
    await user.click(screen.getByRole('button', { name: 'aç' }))
    await user.keyboard('{Escape}')
    expect(document.activeElement).toBe(grid())
  })
})

describe('Ş4 — Shift+tık aralık, Ctrl/⌘+tık tekli; düz tık çekmece açar', () => {
  it('düz tık açar, seçmez', async () => {
    const user = userEvent.setup()
    const onOpen = vi.fn()
    render(<Tablo onOpen={onOpen} />)
    await user.click(satirlar()[1]!)
    expect(onOpen).toHaveBeenCalledWith(ROWS[1])
    expect(seciliSira()).toEqual([])
  })
  it('kutu 1 + Shift+satır 4 → 1..4 seçili, çekmece açılmaz', async () => {
    const user = userEvent.setup()
    const onOpen = vi.fn()
    render(<Tablo onOpen={onOpen} />)
    await user.click(within(satirlar()[1]!).getByRole('checkbox'))
    await user.keyboard('{Shift>}')
    await user.click(satirlar()[4]!)
    await user.keyboard('{/Shift}')
    expect(seciliSira()).toEqual([1, 2, 3, 4])
    expect(onOpen).not.toHaveBeenCalled()
  })
  it('Shift+kutu da aralık seçer', async () => {
    const user = userEvent.setup()
    render(<Tablo />)
    await user.click(within(satirlar()[0]!).getByRole('checkbox'))
    await user.keyboard('{Shift>}')
    await user.click(within(satirlar()[5]!).getByRole('checkbox'))
    await user.keyboard('{/Shift}')
    expect(seciliSira()).toEqual([0, 1, 2, 3, 4, 5])
  })
  it('Ctrl+tık ve ⌘+tık tekli ekler/çıkarır, açmaz', async () => {
    const user = userEvent.setup()
    const onOpen = vi.fn()
    render(<Tablo onOpen={onOpen} />)
    await user.keyboard('{Control>}')
    await user.click(satirlar()[2]!)
    await user.click(satirlar()[5]!)
    await user.keyboard('{/Control}')
    expect(seciliSira()).toEqual([2, 5])
    await user.keyboard('{Meta>}')
    await user.click(satirlar()[2]!)
    await user.keyboard('{/Meta}')
    expect(seciliSira()).toEqual([5])
    expect(onOpen).not.toHaveBeenCalled()
  })
})

describe('Ş5 — Esc seçimi temizler (SelectionBar tek yer)', () => {
  it('seçim varken belgede Esc → onClear', () => {
    const onClear = vi.fn()
    render(<SelectionBar count={3} onClear={onClear} />)
    fireEvent.keyDown(document.body, { key: 'Escape' })
    expect(onClear).toHaveBeenCalledTimes(1)
  })
  it('çekmece/diyalog açıkken (aria-modal) Esc seçimi temizlemez — önce katman kapanır', () => {
    const onClear = vi.fn()
    render(
      <>
        <div role="dialog" aria-modal="true" />
        <SelectionBar count={3} onClear={onClear} />
      </>,
    )
    fireEvent.keyDown(document.body, { key: 'Escape' })
    expect(onClear).not.toHaveBeenCalled()
  })
  it('seçim yokken ya da Esc başka yerde tüketildiyse dokunmaz', () => {
    const onClear = vi.fn()
    const { rerender } = render(<SelectionBar count={0} onClear={onClear} emptyHint="ipucu" />)
    fireEvent.keyDown(document.body, { key: 'Escape' })
    rerender(<SelectionBar count={2} onClear={onClear} />)
    const ev = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })
    ev.preventDefault()
    document.body.dispatchEvent(ev)
    expect(onClear).not.toHaveBeenCalled()
  })
  it('çekmece açıkken Esc çekmeceyi kapatır, seçim kalır; ikinci Esc seçimi temizler', async () => {
    const user = userEvent.setup()
    const onClear = vi.fn()
    function S() {
      const [n, setN] = useState(1)
      return (
        <>
          <SelectionBar count={2} onClear={onClear} />
          <DrawerStack layers={n ? [{ key: 'a', title: 'A', crumb: 'A', content: 'x' }] : []} onCloseTop={() => setN(0)} />
        </>
      )
    }
    render(<S />)
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(onClear).not.toHaveBeenCalled()
    await user.keyboard('{Escape}')
    expect(onClear).toHaveBeenCalledTimes(1)
  })
})

describe('Ş6 — yalın çekmece (DrawerStack dışı) Esc ile kapanır', () => {
  it('Esc → onClose', async () => {
    const user = userEvent.setup()
    const onClose = vi.fn()
    render(
      <Drawer depth={0} fromTop={0} isTop onClose={onClose} title="Bulgu">
        gövde
      </Drawer>,
    )
    await user.keyboard('{Escape}')
    expect(onClose).toHaveBeenCalledTimes(1)
  })
  it('yığında Esc yalnız en üst katmanı bir kez kapatır', async () => {
    const user = userEvent.setup()
    const onCloseTop = vi.fn()
    render(
      <DrawerStack
        layers={[
          { key: 'a', title: 'A', crumb: 'A', content: 'x' },
          { key: 'b', title: 'B', crumb: 'B', content: 'y' },
        ]}
        onCloseTop={onCloseTop}
      />,
    )
    await user.keyboard('{Escape}')
    expect(onCloseTop).toHaveBeenCalledTimes(1)
  })
})

describe('Ş12 — Ctrl/⌘/Alt’lı tuş tablo kısayolu sayılmaz', () => {
  it('Ctrl+K, ⌘+J, Alt+X etkin satırı ve seçimi değiştirmez, olayı tüketmez', () => {
    render(<Tablo />)
    grid().focus()
    fireEvent.keyDown(grid(), { key: 'j' })
    expect(etkin()).toBe(1)
    const ctrlK = fireEvent.keyDown(grid(), { key: 'k', ctrlKey: true })
    fireEvent.keyDown(grid(), { key: 'j', metaKey: true })
    fireEvent.keyDown(grid(), { key: 'x', altKey: true })
    expect(ctrlK).toBe(true) // defaultPrevented değil
    expect(etkin()).toBe(1)
    expect(seciliSira()).toEqual([])
  })
})

describe('YENİ-8 — telefonda dokunmatik seçim (Ürünler deseni: uzun bas seçer, sonra dokunuş ekler)', () => {
  function telefon() {
    vi.stubGlobal('matchMedia', (q: string) => ({
      matches: ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)'].includes(q),
      media: q,
      addEventListener: () => {},
      removeEventListener: () => {},
    }))
  }
  it('uzun bas → seçer (çekmece açılmaz); seçim kipinde dokunuş ekler/çıkarır; kutu görünür', () => {
    telefon()
    vi.useFakeTimers()
    const onOpen = vi.fn()
    render(<Tablo onOpen={onOpen} />)
    const r2 = satirlar()[2]!
    fireEvent.pointerDown(r2)
    act(() => {
      vi.advanceTimersByTime(600)
    })
    fireEvent.pointerUp(r2)
    fireEvent.click(r2)
    expect(seciliSira()).toEqual([2])
    expect(onOpen).not.toHaveBeenCalled()
    expect(grid().className).toContain('dui-table--selecting')
    fireEvent.click(satirlar()[4]!)
    expect(seciliSira()).toEqual([2, 4])
    fireEvent.click(satirlar()[2]!)
    expect(seciliSira()).toEqual([4])
    expect(onOpen).not.toHaveBeenCalled()
  })
  it('seçim yokken kısa dokunuş çekmeceyi açar', () => {
    telefon()
    const onOpen = vi.fn()
    render(<Tablo onOpen={onOpen} />)
    fireEvent.click(satirlar()[1]!)
    expect(onOpen).toHaveBeenCalledWith(ROWS[1])
  })
  it('telefonda seçim çubuğu sıkışık kipe geçer, boş ipucu uzun basmayı anlatır', () => {
    telefon()
    const { rerender } = render(<SelectionBar count={0} onClear={() => {}} emptyHint="Satır seçerek toplu analiz açın" />)
    expect(screen.getByTestId('secim-ipucu')).toHaveTextContent(/uzun bas/i)
    rerender(<SelectionBar count={2} onClear={() => {}} />)
    expect(screen.getByTestId('secim-cubugu').className).toContain('dui-selbar--compact')
  })
})
