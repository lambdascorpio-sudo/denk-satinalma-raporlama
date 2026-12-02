/**
 * Mesaj 30 yayma (G2 eksikleri, Z1): gruplu tablo (GroupTable), sayfalı istemci tablosu
 * (önce kalan sayfalar), alt bileşende çizilen sütunun filtre değeri. Kural tek: `ui/tabloKurali` (tfSuz).
 */
import { describe, expect, it, vi } from 'vitest'
import { useState } from 'react'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import type { Column } from '../ui'
import { FiltreliDataTable, FiltreliGrupTablo } from '../pages/satinalma/tabloFiltreBag'
import { olcuDegeri } from '../pages/BulgularPage'

type R = { id: string; firma: string; tutar: number | null }
const ROWS: R[] = [
  { id: 'a', firma: 'Nilüfer Plastik', tutar: 10 },
  { id: 'b', firma: 'Çamkıya Kağıt', tutar: 20 },
  { id: 'c', firma: 'Nilüfer Plastik', tutar: null },
]
const COLS: Column<R>[] = [
  { key: 'firma', header: 'Firma', cell: (r) => r.firma, sortValue: (r) => r.firma },
  { key: 'tutar', header: 'Tutar', cell: (r) => (r.tutar === null ? '—' : String(r.tutar)), sortValue: (r) => r.tutar, align: 'end' },
]

async function firmaSec(ad: RegExp) {
  fireEvent.click(screen.getByRole('button', { name: 'Firma filtresi' }))
  const pen = await screen.findByRole('dialog', { name: 'Firma filtresi' })
  fireEvent.click(await within(pen).findByRole('checkbox', { name: ad }))
  fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
}

// Tur 61-A2: FiltreliMiniTablo kalktı (ekranlarda kullanılmıyordu; küçük filtreli tablo = FiltreliDataTable)

describe('FiltreliGrupTablo (rapor tablosu)', () => {
  it('huni başlıkta; süzülünce satırlar daralır ve tümün toplamı (foot) gizlenir', async () => {
    render(
      <FiltreliGrupTablo
        tablo="deneme-grup"
        label="Grup deneme"
        rows={ROWS}
        columns={COLS}
        rowKey={(r) => r.id}
        foot={(filtreli) => (filtreli ? undefined : { cells: ['Toplam', '30'] })}
      />,
    )
    const tablo = screen.getByRole('table', { name: 'Grup deneme' })
    expect(within(tablo).getByText('Toplam')).toBeTruthy()
    await firmaSec(/Nilüfer/)
    await waitFor(() => expect(screen.getByTestId('tablo-ozet').textContent).toMatch(/2\s*\/\s*3 satır/))
    expect(within(tablo).queryByText('Çamkıya Kağıt')).toBeNull()
    expect(within(tablo).queryByText('Toplam')).toBeNull()
  })
})

describe('sayfalı istemci tablosu: filtre yalnız yüklenen sayfada DEĞİL (önce kalan sayfalar)', () => {
  function Sayfali({ yukle }: { yukle: () => void }) {
    const [rows, setRows] = useState(ROWS.slice(0, 1))
    return (
      <FiltreliDataTable
        tablo="deneme-sayfali"
        label="Sayfalı deneme"
        rows={rows}
        columns={COLS}
        rowKey={(r) => r.id}
        toplamSatir={ROWS.length}
        tamYuklu={rows.length >= ROWS.length}
        tumunuYukle={() => {
          yukle()
          setRows(ROWS)
        }}
      />
    )
  }
  it('huni açılınca / filtre kurulunca tümü istenir; değer listesi ve sonuç tüm listeden', async () => {
    const yukle = vi.fn()
    render(<Sayfali yukle={yukle} />)
    expect(screen.getByTestId('tablo-ozet').textContent).toMatch(/1\s*\/\s*3 satır/)
    await firmaSec(/Çamkıya/)
    expect(yukle).toHaveBeenCalled()
    await waitFor(() => expect(screen.getByTestId('tablo-ozet').textContent).toMatch(/1\s*\/\s*3 satır/))
    const tablo = screen.getByRole('grid', { name: 'Sayfalı deneme' })
    expect(within(tablo).getByText('Çamkıya Kağıt')).toBeTruthy()
  })
})

describe('alt bileşende çizilen sütun: Bulgular "Ölçü" filtre değeri', () => {
  const b = (x: Partial<Parameters<typeof olcuDegeri>[0]>) =>
    ({ grup: 'firsat', deger: null, tutar: null, alt: null, aralik: null, ...x }) as Parameters<typeof olcuDegeri>[0]
  it('para ailesi = tutar · para dışı = değer · endeks = alt metindeki son değer · veri yok = null', () => {
    expect(olcuDegeri(b({ grup: 'firsat', tutar: 1250 }))).toBe(1250)
    expect(olcuDegeri(b({ grup: 'kalite', deger: 7 }))).toBe(7)
    expect(olcuDegeri(b({ grup: 'endeks', alt: '100 → 112,5' }))).toBe(112.5)
    expect(olcuDegeri(b({ grup: 'firsat', tutar: null }))).toBeNull()
  })
})
