/**
 * Tur 69-A — telefonda kart görünümünde sıralama: başlık satırı yok, çatının sağ araçlarında "Sırala" (arrow-up-down)
 * menüsü. Öğeler yalnız sıralanabilir sütunlar; seçim masaüstü başlığıyla AYNI sıralama durumunu sürer (DataTable'da
 * başlık tıklaması, rapor tablosunda `siraDegis` → Excel eki); yön çevrilebilir; sıralanabilir sütun yoksa menü yok;
 * masaüstünde menü yok. Uydurma veri.
 */
import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { FiltreliDataTable, IstemciFiltreliTablo, type TabloIndirmeEki } from '../pages/satinalma/tabloFiltreBag'
import type { Column, SortState } from '../ui'

function ekran(tur: 'telefon' | 'masaustu') {
  const eslesen = tur === 'telefon' ? ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)'] : []
  vi.stubGlobal('matchMedia', (q: string) => ({
    matches: eslesen.includes(q),
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    onchange: null,
    dispatchEvent: () => false,
  }))
}
afterEach(() => vi.unstubAllGlobals())

type Satir = { id: number; ad: string; tutar: number; not: string }
const SATIRLAR: Satir[] = [
  { id: 1, ad: 'Beta', tutar: 300, not: 'x' },
  { id: 2, ad: 'Alfa', tutar: 100, not: 'y' },
  { id: 3, ad: 'Gama', tutar: 200, not: 'z' },
]
const KOLONLAR: Column<Satir>[] = [
  { key: 'ad', header: 'Ad', cell: (r) => r.ad, sortValue: (r) => r.ad, tur: 'metin', phoneSlot: 'title' },
  { key: 'tutar', header: 'Tutar', cell: (r) => String(r.tutar), sortValue: (r) => r.tutar, tur: 'tutar', phoneSlot: 'value' },
  { key: 'not', header: 'Not', cell: (r) => r.not },
]

/** ekrandaki veri satırlarının ilk hücre metinleri, sırayla */
function adlar(): string[] {
  return screen
    .getAllByRole('row')
    .filter((r) => !r.className.includes('dui-table__row--head'))
    .map((r) => within(r).queryAllByRole('gridcell')[0]?.textContent ?? '')
    .filter(Boolean)
}
function menuyuAc() {
  fireEvent.click(within(screen.getByTestId('telefon-sirala')).getByRole('button'))
}

describe('telefon: DataTable kartında Sırala menüsü', () => {
  it('yalnız sıralanabilir sütunlar; seçim satırları başlıkla aynı kuralla sıralar, yön çevrilir', () => {
    ekran('telefon')
    render(
      <MemoryRouter>
        <FiltreliDataTable tablo="t69a" rows={SATIRLAR} columns={KOLONLAR} rowKey={(r) => String(r.id)} label="Deneme" />
      </MemoryRouter>,
    )
    // çatının araç grubunda (diğer düğmelerle aynı satır)
    const grup = screen.getByRole('group', { name: 'Tablo araçları' })
    expect(within(grup).getByTestId('telefon-sirala')).toBeTruthy()
    expect(adlar()).toEqual(['Beta', 'Alfa', 'Gama'])
    menuyuAc()
    expect(screen.getByTestId('telefon-sirala-ad')).toBeTruthy()
    expect(screen.getByTestId('telefon-sirala-tutar')).toBeTruthy()
    expect(screen.queryByTestId('telefon-sirala-not')).toBeNull()
    // sıra yokken yön öğesi yok
    expect(screen.queryByTestId('telefon-sirala-yon')).toBeNull()
    // tutar: başlıktaki gibi ilk seçim büyükten küçüğe
    fireEvent.click(screen.getByTestId('telefon-sirala-tutar'))
    expect(adlar()).toEqual(['Beta', 'Gama', 'Alfa'])
    const tetik = within(screen.getByTestId('telefon-sirala')).getByRole('button')
    expect(tetik.getAttribute('aria-label')).toBe('Sırala: Tutar, azalan ↓')
    // yönü çevir
    menuyuAc()
    fireEvent.click(screen.getByTestId('telefon-sirala-yon'))
    expect(adlar()).toEqual(['Alfa', 'Gama', 'Beta'])
    // metin sütunu: A→Z ile başlar (tür kuralı, başlıkla aynı)
    menuyuAc()
    fireEvent.click(screen.getByTestId('telefon-sirala-ad'))
    expect(adlar()).toEqual(['Alfa', 'Beta', 'Gama'])
    // aynı sütun yeniden seçilince yön döner
    menuyuAc()
    fireEvent.click(screen.getByTestId('telefon-sirala-ad'))
    expect(adlar()).toEqual(['Gama', 'Beta', 'Alfa'])
  })

  it('denetimli tablo (sunucu sıralaması): menü çağıranın onSortChange yolunu sürer', () => {
    ekran('telefon')
    const degis = vi.fn<(s: SortState) => void>()
    render(
      <MemoryRouter>
        <FiltreliDataTable tablo="t69a-d" rows={SATIRLAR} columns={KOLONLAR} rowKey={(r) => String(r.id)} label="Deneme" sort={{ key: 'tutar', dir: 'desc' }} onSortChange={degis} />
      </MemoryRouter>,
    )
    menuyuAc()
    fireEvent.click(screen.getByTestId('telefon-sirala-yon'))
    expect(degis).toHaveBeenLastCalledWith({ key: 'tutar', dir: 'asc' })
  })

  it('sıralanabilir sütun yoksa menü çizilmez; masaüstünde menü yok', () => {
    ekran('telefon')
    const duz: Column<Satir>[] = KOLONLAR.map((k) => {
      const c = { ...k }
      delete c.sortValue
      return c
    })
    const { unmount } = render(
      <MemoryRouter>
        <FiltreliDataTable tablo="t69a-s" rows={SATIRLAR} columns={duz} rowKey={(r) => String(r.id)} label="Deneme" />
      </MemoryRouter>,
    )
    expect(screen.getByRole('group', { name: 'Tablo araçları' })).toBeTruthy()
    expect(screen.queryByTestId('telefon-sirala')).toBeNull()
    unmount()
    ekran('masaustu')
    render(
      <MemoryRouter>
        <FiltreliDataTable tablo="t69a-m" rows={SATIRLAR} columns={KOLONLAR} rowKey={(r) => String(r.id)} label="Deneme" />
      </MemoryRouter>,
    )
    expect(screen.getByRole('group', { name: 'Tablo araçları' })).toBeTruthy()
    expect(screen.queryByTestId('telefon-sirala')).toBeNull()
  })
})

describe('telefon: rapor tablosu (IstemciFiltreliTablo + siraDegis) Sırala menüsü', () => {
  it('seçim siraDegis yolundan: satırlar sıralanır, Excel eki `sirala` taşır, onSira bildirilir', () => {
    ekran('telefon')
    const ekler: TabloIndirmeEki[] = []
    const onSira = vi.fn()
    render(
      <MemoryRouter>
        <IstemciFiltreliTablo tablo="t69a-r" rows={SATIRLAR} columns={KOLONLAR} onIndirmeEki={(e) => ekler.push(e)} onSira={onSira} telefonSiralama>
          {(_h, t) => (
            <ul data-testid="kartlar">
              {t.rows.map((r) => (
                <li key={r.id}>{r.ad}</li>
              ))}
            </ul>
          )}
        </IstemciFiltreliTablo>
      </MemoryRouter>,
    )
    const kartlar = () => within(screen.getByTestId('kartlar')).getAllByRole('listitem').map((l) => l.textContent)
    expect(kartlar()).toEqual(['Beta', 'Alfa', 'Gama'])
    menuyuAc()
    expect(screen.queryByTestId('telefon-sirala-not')).toBeNull()
    fireEvent.click(screen.getByTestId('telefon-sirala-tutar'))
    expect(kartlar()).toEqual(['Beta', 'Gama', 'Alfa'])
    expect(onSira).toHaveBeenLastCalledWith({ key: 'tutar', dir: 'desc' })
    expect(ekler.at(-1)?.sirala).toBe('tutar:desc')
    menuyuAc()
    fireEvent.click(screen.getByTestId('telefon-sirala-yon'))
    expect(kartlar()).toEqual(['Alfa', 'Gama', 'Beta'])
    expect(ekler.at(-1)?.sirala).toBe('tutar:asc')
  })

  it('telefonSiralama verilmeyen rapor tablosunda menü yok (başlıkla sıralamayan elle tablo)', () => {
    ekran('telefon')
    render(
      <MemoryRouter>
        <IstemciFiltreliTablo tablo="t69a-y" rows={SATIRLAR} columns={KOLONLAR}>
          {(_h, t) => <span>{t.rows.length}</span>}
        </IstemciFiltreliTablo>
      </MemoryRouter>,
    )
    expect(screen.queryByTestId('telefon-sirala')).toBeNull()
  })
})
