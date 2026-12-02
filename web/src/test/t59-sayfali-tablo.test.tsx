import { fireEvent, render, screen, within } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'
import { DataTable, type Column } from '../ui'

// Tur 59 (karar: "analizler sayfası sonsuza kadar uzuyor"): sayfaBoyu verilen tablo sayfalanır; sıralama TÜM satırlarda
type R = { id: string; n: number }
const ROWS: R[] = Array.from({ length: 45 }, (_, i) => ({ id: `u${i}`, n: i }))
const COLS: Column<R>[] = [
  { key: 'id', header: 'Kimlik', cell: (r) => r.id, sortValue: (r) => r.id },
  { key: 'n', header: 'Sayı', cell: (r) => String(r.n), sortValue: (r) => r.n },
]
const govdeSatirlari = () => within(screen.getByRole('grid', { name: 'Uyd' })).getAllByRole('row').slice(1)

describe('sayfalı tablo', () => {
  it('45 satır × 20: ilk sayfa 20 satır, "1–20 / 45"; Sonraki → 21–40; son sayfa 5 satır', () => {
    render(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="Uyd" sayfaBoyu={20} initialSort={{ key: 'n', dir: 'desc' }} />)
    const nav = screen.getByTestId('tablo-sayfa')
    expect(nav).toHaveTextContent('1–20 / 45')
    expect(govdeSatirlari()).toHaveLength(20)
    expect(govdeSatirlari()[0]).toHaveTextContent('44') // sıralama tüm satırlarda: en büyük ilk sayfada
    fireEvent.click(within(nav).getByRole('button', { name: /Sonraki/ }))
    expect(nav).toHaveTextContent('21–40 / 45')
    expect(govdeSatirlari()[0]).toHaveTextContent('24')
    fireEvent.click(within(nav).getByRole('button', { name: /Sonraki/ }))
    expect(govdeSatirlari()).toHaveLength(5)
    expect(within(nav).getByRole('button', { name: /Sonraki/ })).toBeDisabled()
  })
  it('sıralama değişince 1. sayfaya döner; sayfaBoyu altındaki tabloda gezgin yok', () => {
    const { unmount } = render(<DataTable rows={ROWS} columns={COLS} rowKey={(r) => r.id} label="Uyd" sayfaBoyu={20} />)
    fireEvent.click(within(screen.getByTestId('tablo-sayfa')).getByRole('button', { name: /Sonraki/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Sayı' }))
    expect(screen.getByTestId('tablo-sayfa')).toHaveTextContent('1–20 / 45')
    expect(govdeSatirlari()[0]).toHaveTextContent('u44') // sayı sütunu ilk tıkta büyükten küçüğe — tüm satırlardan
    unmount()
    render(<DataTable rows={ROWS.slice(0, 10)} columns={COLS} rowKey={(r) => r.id} label="Uyd" sayfaBoyu={20} />)
    expect(screen.queryByTestId('tablo-sayfa')).toBeNull()
  })
})

// Tur 61-A3 (denetim B1): selectable + sayfaBoyu — "Tümünü seç" TÜM satırları seçer, sayfalar arası seçim korunur
describe('sayfalı tablo seçimi', () => {
  const OTUZ = ROWS.slice(0, 30)
  function Secimli({ bildir }: { bildir: (n: number) => void }) {
    const [sec, setSec] = useState<Set<string>>(new Set())
    return (
      <DataTable
        rows={OTUZ}
        columns={COLS}
        rowKey={(r) => r.id}
        label="Uyd"
        sayfaBoyu={20}
        selectable
        selected={sec}
        onSelectionChange={(n) => {
          bildir(n.size)
          setSec(n)
        }}
      />
    )
  }
  const seciliSatir = () => govdeSatirlari().filter((r) => r.getAttribute('aria-selected') === 'true').length
  it('30 kayıt: Tümünü seç → 30; 2. sayfada bir satır bırak → 29; 1. sayfanın seçimi korunur', () => {
    const boy: number[] = []
    render(<Secimli bildir={(n) => boy.push(n)} />)
    fireEvent.click(screen.getByRole('checkbox', { name: 'Tümünü seç' }))
    expect(boy.at(-1)).toBe(30)
    expect(screen.getByRole('checkbox', { name: 'Tümünü seç' })).toHaveAttribute('aria-checked', 'true')
    const nav = screen.getByTestId('tablo-sayfa')
    fireEvent.click(within(nav).getByRole('button', { name: /Sonraki/ }))
    expect(seciliSatir()).toBe(10)
    fireEvent.click(within(govdeSatirlari()[0]!).getByRole('checkbox', { name: 'Satırı seç' }))
    expect(boy.at(-1)).toBe(29)
    expect(screen.getByRole('checkbox', { name: 'Tümünü seç' })).toHaveAttribute('aria-checked', 'false')
    fireEvent.click(within(nav).getByRole('button', { name: /Önceki/ }))
    expect(seciliSatir()).toBe(20)
    fireEvent.click(screen.getByRole('checkbox', { name: 'Tümünü seç' }))
    expect(boy.at(-1)).toBe(30)
  })
})
