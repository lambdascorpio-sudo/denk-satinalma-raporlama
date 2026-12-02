/**
 * Izgara kullanılabilirliği (karar 2026-10-04): sabit "satır" sütunu veriyi örtmez (yalnız satır no, köşe hücresi sütun
 * başlıklarının üstünde), sütun vurgusu gövdeyi yeniden çizmez ve kaydırırken imlecin altına kayan sütun vurgulanmaz,
 * Alanlar paneli kendi içinde kayar ve Eşlenen/Boşta/Zorunlu/Tümü süzgeci + ad araması taşır. Veriler uydurmadır.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'
import { SheetGrid, govdeEsit, katla, type SheetColumn, type SheetRow } from '../ui'
import { alanSayilari, alanSuz } from '../pages/iceriAktar/izgaraKurallari'

const TYPES = {
  orders: {
    label: 'Uydurma Siparişler',
    fields: {
      order_no: { label: 'Sipariş No', required: true },
      supplier_name: { label: 'Tedarikçi Adı', required: true },
      quantity: { label: 'Miktar', required: false, kind: 'number' },
      order_date: { label: 'Sipariş Tarihi', required: true, kind: 'date' },
    },
  },
}
const HEADERS = ['Sipariş No', 'Poz', 'Tedarikçi', 'Mkt', 'Tarih']
const SATIRLAR = [
  ['S-1', '1', 'Uyd A', '12', '01.03.2025'],
  ['S-2', '2', 'Uyd B', '7', '02.03.2025'],
]
const BODY = {
  headers: HEADERS,
  preview_rows: SATIRLAR,
  total_rows: 2,
  uyarilar: [],
  baslik: { ilk_satir_baslik: true, zorlandi: false },
  suggested_mappings: { orders: { order_no: 0, supplier_name: 2, quantity: 3, order_date: null } },
  suspect_mappings: { orders: {} },
  tur_onerisi: { tur: 'tam_kayit', data_type: 'orders', gerekce: 'x' },
}
const handler: Handler = (url, init) => {
  switch (url.pathname) {
    case '/api/import/data-types':
      return { status: 200, body: TYPES }
    case '/api/import/runs':
      return { status: 200, body: { toplam: 0, sayfa: 1, adet: 20, kayitlar: [] } }
    case '/api/import/paste/preview':
      return { status: 200, body: BODY }
  }
  return happyHandler(url, init)
}
async function izgarayaGit() {
  const user = userEvent.setup()
  mockServer(handler)
  renderApp('/iceri-aktar')
  await user.type(await screen.findByLabelText('Yapıştır'), 'x')
  await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
  const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
  await waitFor(() => expect(devam).toBeEnabled())
  await user.click(devam)
  await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
  await screen.findByTestId('izgara-tablo')
  return { user }
}

describe('Alanlar paneli: süzgeç + arama, kendi içinde kayar', () => {
  it('saf kural: Eşlenen + Boşta = Tümü; Zorunlu ayrı; arama Türkçe katlamalı ve süzgeçle birlikte', () => {
    const fs = [
      { key: 'a', label: 'Sipariş Tarihi', required: true },
      { key: 'b', label: 'İŞLEM TARİHİ' },
      { key: 'c', label: 'Miktar', required: true },
    ]
    const esli = (k: string) => k === 'a'
    expect(alanSayilari(fs, esli)).toEqual({ eslenen: 1, bosta: 2, zorunlu: 2, tumu: 3 })
    expect(alanSuz(fs, esli, 'bosta', '', katla).map((f) => f.key)).toEqual(['b', 'c'])
    expect(alanSuz(fs, esli, 'zorunlu', '', katla).map((f) => f.key)).toEqual(['a', 'c'])
    expect(alanSuz(fs, esli, 'tumu', 'tarih', katla).map((f) => f.key)).toEqual(['a', 'b'])
    expect(alanSuz(fs, esli, 'bosta', 'TARİH', katla).map((f) => f.key)).toEqual(['b'])
    expect(alanSuz(fs, esli, 'eslenen', 'miktar', katla)).toEqual([])
  })

  it('segment sayıları ve süzme; arama; seçim davranışı aynı (Boşta listesinden eşlemek sayıları günceller)', async () => {
    const { user } = await izgarayaGit()
    const liste = screen.getByTestId('alanlar-listesi')
    const suz = within(liste).getByRole('radiogroup', { name: 'Alan süzgeci' })
    const secenek = (ad: RegExp) => within(suz).getByRole('radio', { name: ad })
    expect(secenek(/^Eşlenen/)).toHaveTextContent('Eşlenen 3')
    expect(secenek(/^Boşta/)).toHaveTextContent('Boşta 1')
    expect(secenek(/^Zorunlu/)).toHaveTextContent('Zorunlu 3')
    expect(secenek(/^Tümü/)).toHaveTextContent('Tümü 4')
    expect(secenek(/^Tümü/)).toHaveAttribute('aria-checked', 'true')
    // satırlar kendi içinde kayan kapta; süzgeç ve arama onun dışında (üstte sabit)
    const kap = screen.getByTestId('alanlar-kaydir')
    expect(within(kap).getAllByTestId(/^alan-satiri-/)).toHaveLength(4)
    expect(kap).not.toContainElement(suz)
    const satirlar = () => within(kap).queryAllByTestId(/^alan-satiri-/).map((e) => e.dataset.testid)

    await user.click(secenek(/^Boşta/))
    expect(satirlar()).toEqual(['alan-satiri-order_date'])
    await user.click(secenek(/^Zorunlu/))
    expect(satirlar()).toEqual(['alan-satiri-order_no', 'alan-satiri-supplier_name', 'alan-satiri-order_date'])
    await user.click(secenek(/^Eşlenen/))
    expect(satirlar()).toEqual(['alan-satiri-order_no', 'alan-satiri-supplier_name', 'alan-satiri-quantity'])
    await user.click(secenek(/^Tümü/))
    await user.type(within(liste).getByRole('searchbox', { name: 'Alanlarda ara' }), 'TEDARİKÇİ')
    expect(satirlar()).toEqual(['alan-satiri-supplier_name'])
    await user.clear(within(liste).getByRole('searchbox', { name: 'Alanlarda ara' }))

    // Boşta listesinden eşle: ızgaradaki seçici değişir, sayılar güncellenir, liste boşalır
    await user.click(secenek(/^Boşta/))
    await user.click(within(screen.getByTestId('alan-satiri-order_date')).getByRole('combobox', { name: 'Sipariş Tarihi: sütun' }))
    await user.click(await screen.findByRole('option', { name: /^E · Tarih/ }))
    expect(screen.getByTestId('sutun-secici-4')).toHaveAttribute('data-value', 'order_date')
    expect(secenek(/^Eşlenen/)).toHaveTextContent('Eşlenen 4')
    expect(secenek(/^Boşta/)).toHaveTextContent('Boşta 0')
    expect(satirlar()).toEqual([])
    expect(within(kap).getByText('Bu süzgeçte alan yok.')).toBeInTheDocument()
  })
})

const kol = (key: number, ek: Partial<SheetColumn> = {}): SheetColumn => ({ kind: 'column', key, head: `B${key}`, testId: `k-${key}`, ...ek })
const SATIR: SheetRow[] = [
  { key: 1, num: '1', note: 'en küçük uydurma uzun alan adı', cells: ['a', 'b', 'c'] },
  { key: 2, num: '2', cells: ['d', 'e', 'f'] },
]

describe('SheetGrid: sabit satır sütunu, vurgu, kaydırma', () => {
  it('satır notu dar sabit sütunda kısaltılır, tamamı ipucunda; vurgu <col> üzerinde, gövde hücresinde değil', () => {
    const { container, rerender } = render(<SheetGrid label="Uydurma" columns={[kol(0), kol(1, { highlight: true }), kol(2)]} rows={SATIR} />)
    const not = screen.getByText('en küçük uydurma uzun alan adı')
    expect(not).toHaveClass('dui-sheetgrid__note')
    expect(not).toHaveAttribute('title', 'en küçük uydurma uzun alan adı')
    const cols = container.querySelectorAll('colgroup > col')
    expect(cols).toHaveLength(4)
    expect(cols[2]).toHaveAttribute('data-vurgu', 'true')
    expect(container.querySelectorAll('tbody td[data-vurgu]')).toHaveLength(0)
    const hucre = screen.getByText('b').closest('td')
    rerender(<SheetGrid label="Uydurma" columns={[kol(0, { highlight: true }), kol(1), kol(2)]} rows={SATIR.map((r) => ({ ...r }))} />)
    expect(container.querySelectorAll('colgroup > col')[1]).toHaveAttribute('data-vurgu', 'true')
    expect(container.querySelectorAll('colgroup > col')[2]).not.toHaveAttribute('data-vurgu')
    expect(screen.getByText('b').closest('td')).toBe(hucre)
  })

  it('gövde eşitliği: yalnız vurgu değişince eşit; hücre işareti, soluk sütun ya da satır değişince değil', () => {
    const temel = {
      sutunlar: [kol(0), kol(1)],
      rows: SATIR,
      isaretler: [[null, null], [null, 'neden']],
      eylem: null,
      menu: null,
      setMenu: () => {},
      calistir: () => {},
      genislik: 3,
    }
    expect(govdeEsit(temel, { ...temel, sutunlar: [kol(0, { highlight: true }), kol(1)], rows: SATIR.map((r) => ({ ...r })), isaretler: [[null, null], [null, 'neden']] })).toBe(true)
    expect(govdeEsit(temel, { ...temel, isaretler: [[null, null], [null, null]] })).toBe(false)
    expect(govdeEsit(temel, { ...temel, sutunlar: [kol(0, { dim: true }), kol(1)] })).toBe(false)
    expect(govdeEsit(temel, { ...temel, rows: [SATIR[0]!, { ...SATIR[1]!, cells: ['x'] }] })).toBe(false)
  })

  it('kaydırma sırasında imlecin altına kayan sütun vurgulanmaz; kaydırma durunca fare girişi yine vurgular', () => {
    const onEnter = vi.fn()
    let simdi = 1_000
    vi.spyOn(performance, 'now').mockImplementation(() => simdi)
    render(<SheetGrid label="Uydurma" columns={[kol(0, { onEnter }), kol(1)]} rows={SATIR} testId="uyd" />)
    fireEvent.mouseEnter(screen.getByTestId('k-0'))
    expect(onEnter).toHaveBeenCalledTimes(1)
    fireEvent.scroll(screen.getByTestId('uyd'))
    simdi += 50
    fireEvent.mouseEnter(screen.getByTestId('k-0'))
    expect(onEnter).toHaveBeenCalledTimes(1)
    simdi += 500
    fireEvent.mouseEnter(screen.getByTestId('k-0'))
    expect(onEnter).toHaveBeenCalledTimes(2)
  })

  it('stil: köşe hücresi başlık satırı kuralından özgül (z-index 4), sabit sütun dar (≤96px), not kısaltılır', () => {
    const css = readFileSync(resolve(__dirname, '../ui/forms.css'), 'utf-8').replace(/\r\n/g, '\n')
    expect(css).toMatch(/\.dui-sheetgrid thead tr\.dui-sheetgrid__top \+ tr > :first-child,\n\.dui-sheetgrid thead tr > :first-child \{\n {2}left: 0;\n {2}z-index: 4;/)
    expect(css).toMatch(/\.dui-ptable--sheet td:first-child \{\n {2}width: 1%;\n {2}max-width: 96px;/)
    expect(css).toMatch(/\.dui-sheetgrid__note \{[^}]*text-overflow: ellipsis;/)
    // Tur 61-C (ekran kuralı "sayfa içinde kayan kutu YOK"): alan listesi kendi içinde kaymaz, sayfa akar
    expect(css).toMatch(/\.dui-fieldrail__list \{[^}]*\}/)
    expect(css.match(/\.dui-fieldrail__list \{([^}]*)\}/)?.[1] ?? '').not.toMatch(/overflow|max-height/)
  })
})
