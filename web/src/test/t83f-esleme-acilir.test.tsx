/**
 * Tur 83 — İçeri Aktar › Sütun eşleme: ızgara başlığındaki alan seçicisinin paneli yapışkan başlık satırının ALTINDA
 * kalıyordu (panel, kendi katmanı olan yapışkan başlık hücresinin içinde çiziliyordu; ikinci başlık satırı üstüne biniyordu).
 * Panel artık portal ile `body`'ye (pencere içindeyse pencerenin köküne) çizilir: kaydırma kutusunun ve yapışkan hücrenin
 * dışında. Aynı bileşen Alanlar panelindeki sütun seçicilerinde de kullanılır. Veriler uydurmadır.
 */
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SearchSelect } from '../ui'

const SECENEK = [
  { value: '', label: 'serbest alan olarak sakla' },
  { value: 'a', label: 'Uydurma Alan A' },
  { value: 'b', label: 'Uydurma Alan B' },
]

function Izgara({ onChange = () => {} }: { onChange?: (v: string) => void }) {
  return (
    <div data-testid="kutu" style={{ overflow: 'auto', maxHeight: 200 }}>
      <table>
        <thead>
          <tr className="dui-sheetgrid__top">
            <th data-testid="ust-hucre" style={{ position: 'sticky', top: 0, zIndex: 3 }}>
              <SearchSelect label="B · Hesap Tipi: alan" value="" dashed options={SECENEK} searchLabel="Alan ara" testId="secici" onChange={onChange} />
            </th>
          </tr>
          <tr>
            <th style={{ position: 'sticky', top: 58, zIndex: 3 }}>Hesap Tipi</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>uydurma</td>
          </tr>
        </tbody>
      </table>
    </div>
  )
}

describe('Eşleme seçicisinin paneli ızgaranın üstünde (Tur 83)', () => {
  it('panel body altına çizilir: kaydırma kutusunun ve yapışkan başlık hücresinin dışında', async () => {
    const user = userEvent.setup()
    render(<Izgara />)
    await user.click(screen.getByTestId('secici'))
    const liste = screen.getByRole('listbox', { name: 'B · Hesap Tipi: alan' })
    const panel = liste.closest('.dui-ssel__panel') as HTMLElement
    expect(panel).not.toBeNull()
    expect(panel.parentElement).toBe(document.body)
    expect(screen.getByTestId('kutu').contains(panel)).toBe(false)
    expect(screen.getByTestId('ust-hucre').contains(panel)).toBe(false)
    expect(panel.style.position).toBe('fixed')
  })

  it('portal paneli çalışır: aramada süzer, seçeneğe tıklamak seçer ve kapatır; dışarı tıklama kapatır', async () => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    render(<Izgara onChange={onChange} />)
    await user.click(screen.getByTestId('secici'))
    const ara = screen.getByRole('searchbox', { name: 'Alan ara' })
    expect(ara).toHaveFocus()
    await user.type(ara, 'uydurma b')
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['Uydurma Alan B'])
    await user.click(screen.getByRole('option', { name: 'Uydurma Alan B' }))
    expect(onChange).toHaveBeenCalledWith('b')
    expect(screen.queryByRole('listbox')).toBeNull()

    await user.click(screen.getByTestId('secici'))
    expect(screen.getByRole('listbox')).toBeInTheDocument()
    fireEvent.mouseDown(screen.getByText('uydurma'))
    expect(screen.queryByRole('listbox')).toBeNull()
  })

  it('pencere (role=dialog) içindeki seçicinin paneli pencerenin köküne çizilir (pencerenin üstünde, odak tuzağında kalır)', async () => {
    const user = userEvent.setup()
    render(
      <div role="dialog" aria-modal="true" aria-label="Uydurma pencere" data-testid="pencere">
        <div data-testid="govde" style={{ overflow: 'auto' }}>
          <SearchSelect label="Uydurma seçici" value="" options={SECENEK} testId="secici" onChange={() => {}} />
        </div>
      </div>,
    )
    await user.click(screen.getByTestId('secici'))
    const panel = screen.getByRole('listbox').closest('.dui-ssel__panel') as HTMLElement
    expect(panel.parentElement).toBe(screen.getByTestId('pencere'))
    expect(screen.getByTestId('govde').contains(panel)).toBe(false)
  })
})
