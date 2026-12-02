/**
 * U43 — hücre seçimi ekran davranışı + DETEKTÖR (karar 2026-10-07: "istisnasız tüm tablolar").
 *  1. Ortak tablo bileşenlerinin (DataTable, MiniTable, GroupTable, elle `dui-ptable`, role=table ChangeTable) her biri
 *     sürükle-seç / sütun / Shift / Ctrl / Esc / Ctrl+C / şerit davranışını taşır; tek tık mevcut davranışı (satır açma) korur.
 *  2. Detektör: web/src altındaki her tablo biçimi denetleyicinin tanıdığı biçimde (TABLO_SECICI) yazılmış; kapatma
 *     (`data-hucre-secimi="kapali"`) yalnız izin listesinde; katman uygulama kökünde bağlı. Yeni tablo kaçamaz.
 */
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative, resolve } from 'node:path'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { HucreSecimiKatmani, HUCRE_SECICI, TABLO_SECICI } from '../ui/HucreSecimi'
import { DataTable, type Column } from '../ui/DataTable'
import { GroupTable } from '../ui/GroupTable'
import { MiniTable } from '../ui/Cells'
import { ChangeTable } from '../ui/ChangeSet'

const bekle = () => act(() => new Promise<void>((r) => setTimeout(r, 20)))
const secililer = (kap: HTMLElement) => kap.querySelectorAll('[data-hucre-secili]')
const serit = () => screen.queryByTestId('hucre-seridi')

async function surukle(a: Element, b: Element) {
  fireEvent.mouseDown(a, { button: 0, buttons: 1 })
  fireEvent.mouseMove(b, { button: 0, buttons: 1 })
  fireEvent.mouseUp(b, { button: 0 })
  fireEvent.click(b, { button: 0 })
  await bekle()
}

afterEach(() => {
  fireEvent.keyDown(document, { key: 'Escape' })
})

interface Sat {
  id: string
  ad: string
  tutar: number
}
const satirlar: Sat[] = Array.from({ length: 200 }, (_, i) => ({
  id: String(i),
  ad: `Firma ${i}`,
  tutar: (i + 1) * 10,
}))
const kolonlar: Column<Sat>[] = [
  { key: 'ad', header: 'Ad', cell: (r) => r.ad, sortValue: (r) => r.ad },
  {
    key: 'tutar',
    header: 'Tutar',
    cell: (r) => `${r.tutar.toLocaleString('tr-TR')} TRY`,
    text: (r) => `${r.tutar.toLocaleString('tr-TR')} TRY`,
    sortValue: (r) => r.tutar,
    align: 'end',
  },
]

describe('DataTable (sanal ızgara)', () => {
  it('tek tık çekmece açar; sürükleme seçer ve çekmece AÇMAZ; şerit toplam/ortalama/sayı', async () => {
    const onOpen = vi.fn()
    const { container } = render(
      <>
        <HucreSecimiKatmani />
        <DataTable label="Liste" rows={satirlar} columns={kolonlar} rowKey={(r) => r.id} onOpen={onOpen} height={400} />
      </>,
    )
    const hucre = (r: number, c: number) => container.querySelector(`[aria-rowindex="${r + 2}"]`)!.querySelectorAll('[role="gridcell"]')[c]!
    fireEvent.mouseDown(hucre(0, 0), { button: 0, buttons: 1 })
    fireEvent.mouseUp(hucre(0, 0), { button: 0 })
    fireEvent.click(hucre(0, 0), { button: 0 })
    expect(onOpen).toHaveBeenCalledTimes(1)
    expect(serit()).toBeNull()

    await surukle(hucre(0, 1), hucre(2, 1))
    expect(onOpen).toHaveBeenCalledTimes(1) // sürükleme satırı açmadı
    expect(secililer(container)).toHaveLength(3)
    expect(hucre(1, 1)).toHaveAttribute('aria-selected', 'true')
    expect(serit()).toHaveTextContent('Seçili 3 hücre · Toplam 60 TL · Ortalama 20 TL · Sayı 3')
  })

  it('Alt+tık başlık = sütunun TAMAMI (ekranda olmayan satırlar dahil, veriden)', async () => {
    const { container } = render(
      <>
        <HucreSecimiKatmani />
        <DataTable label="Liste" rows={satirlar} columns={kolonlar} rowKey={(r) => r.id} height={400} />
      </>,
    )
    const bas = container.querySelectorAll('[role="columnheader"]')[1]!
    fireEvent.mouseDown(bas.querySelector('button') ?? bas, {
      button: 0,
      buttons: 1,
      altKey: true,
    })
    fireEvent.mouseUp(bas, { button: 0 })
    await bekle()
    // 10+20+…+2000 = 10·200·201/2
    expect(serit()).toHaveTextContent(`Seçili 200 hücre · Toplam ${(201_000).toLocaleString('tr-TR')} TL`)
  })

  it('Ctrl+C → TSV (sayılar ham, simgesiz) panoya; Esc temizler', async () => {
    const yaz = vi.fn(() => Promise.resolve())
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText: yaz } })
    const { container } = render(
      <>
        <HucreSecimiKatmani />
        <DataTable label="Liste" rows={satirlar} columns={kolonlar} rowKey={(r) => r.id} height={400} />
      </>,
    )
    const hucre = (r: number, c: number) => container.querySelector(`[aria-rowindex="${r + 2}"]`)!.querySelectorAll('[role="gridcell"]')[c]!
    await surukle(hucre(0, 0), hucre(1, 1))
    fireEvent.keyDown(document, { key: 'c', ctrlKey: true })
    expect(yaz).toHaveBeenCalledWith('Firma 0\t10\nFirma 1\t20')
    fireEvent.keyDown(document, { key: 'Escape' })
    await bekle()
    expect(serit()).toBeNull()
    expect(secililer(container)).toHaveLength(0)
  })

  it('Shift+tık aralık, Ctrl+tık ek hücre, Shift+ok genişletir', async () => {
    const { container } = render(
      <>
        <HucreSecimiKatmani />
        <DataTable label="Liste" rows={satirlar} columns={kolonlar} rowKey={(r) => r.id} height={400} onOpen={() => undefined} />
      </>,
    )
    const hucre = (r: number, c: number) => container.querySelector(`[aria-rowindex="${r + 2}"]`)!.querySelectorAll('[role="gridcell"]')[c]!
    fireEvent.mouseDown(hucre(0, 1), { button: 0, buttons: 1, ctrlKey: true })
    fireEvent.mouseUp(hucre(0, 1))
    fireEvent.mouseDown(hucre(3, 1), { button: 0, buttons: 1, shiftKey: true })
    fireEvent.mouseUp(hucre(3, 1))
    await bekle()
    expect(serit()).toHaveTextContent('Seçili 4 hücre')
    fireEvent.mouseDown(hucre(5, 0), { button: 0, buttons: 1, ctrlKey: true })
    fireEvent.mouseUp(hucre(5, 0))
    await bekle()
    expect(serit()).toHaveTextContent('Seçili 5 hücre')
    fireEvent.keyDown(document, { key: 'ArrowRight', shiftKey: true })
    await bekle()
    expect(serit()).toHaveTextContent('Seçili 6 hücre')
  })

  it('telefonda seçim kapalı', async () => {
    vi.stubGlobal('matchMedia', (q: string) => ({
      matches: q.includes('max-width'),
      media: q,
      addEventListener() {},
      removeEventListener() {},
      addListener() {},
      removeListener() {},
    }))
    const { container } = render(
      <>
        <HucreSecimiKatmani />
        <MiniTable
          head={['Ad', 'Tutar']}
          rows={[
            { key: 'a', cells: ['A', '1'] },
            { key: 'b', cells: ['B', '2'] },
          ]}
        />
      </>,
    )
    const td = container.querySelectorAll('td')
    await surukle(td[0]!, td[3]!)
    expect(serit()).toBeNull()
  })
})

describe('her ortak tablo biçimi sürükle-seçi taşır', () => {
  const durumlar: [string, () => React.ReactElement][] = [
    [
      'MiniTable',
      () => (
        <MiniTable
          head={['Ad', 'Tutar']}
          rows={[
            { key: 'a', cells: ['A', '1.000 TRY'] },
            { key: 'b', cells: ['B', '2.000 TRY'] },
          ]}
        />
      ),
    ],
    [
      'GroupTable',
      () => (
        <GroupTable
          label="G"
          head={['Ad', 'Tutar']}
          blocks={[
            {
              key: 'x',
              rows: [
                { key: 'a', cells: ['A', '1.000 TRY'] },
                { key: 'b', cells: ['B', '2.000 TRY'] },
              ],
            },
          ]}
          foot={{ cells: ['Toplam', '3.000 TRY'] }}
        />
      ),
    ],
    [
      'elle dui-ptable',
      () => (
        <table className="dui-ptable">
          <thead>
            <tr>
              <th>Ad</th>
              <th>Tutar</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>A</td>
              <td>1.000 TRY</td>
            </tr>
            <tr>
              <td>B</td>
              <td>2.000 TRY</td>
            </tr>
          </tbody>
        </table>
      ),
    ],
  ]
  for (const [ad, ciz] of durumlar)
    it(`${ad}: sürükle → 4 hücre, şerit toplamı; başlığa tık → sütun (ara toplam/alt toplam hariç)`, async () => {
      const { container } = render(
        <>
          <HucreSecimiKatmani />
          {ciz()}
        </>,
      )
      const td = container.querySelectorAll('tbody td')
      await surukle(td[0]!, td[3]!)
      expect(secililer(container)).toHaveLength(4)
      expect(serit()).toHaveTextContent('Seçili 4 hücre · Toplam 3.000 TL · Ortalama 1.500 TL · Sayı 2')
      fireEvent.mouseDown(container.querySelectorAll('thead th')[1]!, {
        button: 0,
        buttons: 1,
      })
      await bekle()
      expect(serit()).toHaveTextContent('Seçili 2 hücre · Toplam 3.000 TL · Ortalama 1.500 TL · Sayı 2')
    })

  it('role=table (ChangeTable) de kapsanır', async () => {
    const { container } = render(
      <>
        <HucreSecimiKatmani />
        <ChangeTable
          label="D"
          head="Alan"
          from="Önce"
          columns={[{ label: 'Sayı' }]}
          groups={
            [
              {
                key: 'g',
                title: 'Grup',
                rows: [
                  { key: 'a', label: 'A', from: 'x', to: 'y', counts: [5] },
                  { key: 'b', label: 'B', from: 'y', to: 'z', counts: [7] },
                ],
              },
            ] as never
          }
        />
      </>,
    )
    const hucreler = container.querySelectorAll('[role="cell"]')
    expect(hucreler.length).toBeGreaterThan(2)
    await surukle(hucreler[0]!, hucreler[hucreler.length - 1]!)
    expect(secililer(container).length).toBeGreaterThan(1)
    expect(serit()).not.toBeNull()
  })
})

// ─── Detektör ─────────────────────────────────────────────────────────────────────────────────────────────────────
const SRC = resolve(__dirname, '..')
function tsxDosyalari(dir: string): string[] {
  return readdirSync(dir).flatMap((ad) => {
    const yol = join(dir, ad)
    if (statSync(yol).isDirectory()) return ad === 'test' ? [] : tsxDosyalari(yol)
    return ad.endsWith('.tsx') ? [yol] : []
  })
}
/** Seçimi bilerek kapatan tablolar — tablo değil ızgara düzeni (takvim günleri düğmedir). */
const KAPALI_IZINLI = new Set(['ui/TarihAlani.tsx', 'ui/HucreSecimi.tsx' /* tanımın kendisi */])

describe('DETEKTÖR: tablo eklenince hücre seçimi kaçmaz', () => {
  const dosyalar = tsxDosyalari(SRC).map((y) => ({
    yol: relative(SRC, y).replace(/\\/g, '/'),
    metin: readFileSync(y, 'utf8'),
  }))
  const tabloKullanan = dosyalar.filter((d) =>
    /<table\b|role="(grid|table|treegrid)"|<(DataTable|MiniTable|GroupTable|PivotGrid|CompareGrid|SheetGrid|ChangeTable|ValueShift)\b|dui-ptable/.test(
      d.metin,
    ),
  )

  it('katman uygulama kökünde bağlı (main.tsx)', () => {
    expect(readFileSync(join(SRC, 'main.tsx'), 'utf8')).toMatch(/<HucreSecimiKatmani\s*\/>/)
  })
  it('tablo kullanan dosyalar tarandı (boş tarama yeşil vermez)', () => {
    expect(tabloKullanan.length).toBeGreaterThan(20)
  })
  it('her tablo kökü denetleyicinin tanıdığı biçimde: <table> ya da role=grid/table; tanınmayan tablo rolü yok', () => {
    const roller = new Set<string>()
    for (const d of dosyalar) for (const m of d.metin.matchAll(/role="([a-z]+)"/g)) roller.add(m[1]!)
    const tabloRolleri = [...roller].filter((r) => /grid|table|row|cell|header/.test(r))
    for (const r of tabloRolleri)
      expect(`${TABLO_SECICI}, ${HUCRE_SECICI}, [role="row"], [role="rowgroup"]`, `tanınmayan tablo rolü: ${r}`).toContain(`[role="${r}"]`)
  })
  it('"dui-ptable" sınıfı yalnız <table> üzerinde (div tablosu seçimden kaçar)', () => {
    const kacan: string[] = []
    for (const d of dosyalar)
      for (const m of d.metin.matchAll(/<(\w+)\b[^>]*className=(?:"[^"]*\bdui-ptable\b(?![-_])[^"]*"|\{?'[^']*\bdui-ptable\b(?![-_])[^']*')/g))
        if (m[1] !== 'table') kacan.push(`${d.yol}: <${m[1]}>`)
    expect(kacan).toEqual([])
  })
  it('seçimi kapatan tablo yalnız izin listesinde', () => {
    const kapatan = dosyalar.filter((d) => d.metin.includes('data-hucre-secimi="kapali"')).map((d) => d.yol)
    expect(kapatan.filter((y) => !KAPALI_IZINLI.has(y))).toEqual([])
  })
})

// ─── Tur 43 W43 (DENETIM kararları 3, 6, şüphe "tablet") ─────────────────────────────────────────────────────────
describe('W43 — seçim kutulu tablo: Shift/Ctrl+tık SATIR seçer, hücre seçimi sürükleyerek', () => {
  function Secimli({ onSel, onOpen }: { onSel: (s: Set<string>) => void; onOpen?: () => void }) {
    const [sec, setSec] = useState<Set<string>>(new Set())
    return (
      <>
        <HucreSecimiKatmani />
        <DataTable
          label="Liste"
          rows={satirlar}
          columns={kolonlar}
          rowKey={(r) => r.id}
          height={400}
          selectable
          selected={sec}
          onSelectionChange={(s) => {
            setSec(s)
            onSel(s)
          }}
          onOpen={onOpen}
        />
      </>
    )
  }
  const veriHucre = (kap: HTMLElement, r: number, c: number) =>
    kap.querySelector(`[aria-rowindex="${r + 2}"]`)!.querySelectorAll('[role="gridcell"]')[c]!

  it('Ctrl+tık satırı ekler, Shift+tık aralık seçer; hücre seçimi başlamaz', async () => {
    const onSel = vi.fn()
    const { container } = render(<Secimli onSel={onSel} />)
    const h = (r: number) => veriHucre(container, r, 1)
    fireEvent.mouseDown(h(0), { button: 0, buttons: 1, ctrlKey: true })
    fireEvent.mouseUp(h(0), { button: 0, ctrlKey: true })
    fireEvent.click(h(0), { button: 0, ctrlKey: true })
    await bekle()
    expect([...(onSel.mock.lastCall?.[0] as Set<string>)]).toEqual(['0'])
    fireEvent.mouseDown(h(3), { button: 0, buttons: 1, shiftKey: true })
    fireEvent.mouseUp(h(3), { button: 0, shiftKey: true })
    fireEvent.click(h(3), { button: 0, shiftKey: true })
    await bekle()
    expect([...(onSel.mock.lastCall?.[0] as Set<string>)].sort()).toEqual(['0', '1', '2', '3'])
    expect(secililer(container)).toHaveLength(0)
    expect(serit()).toBeNull()
  })

  it('sürükle hücre seçer (satır seçimi değişmez); Shift+sürükle seçimi genişletir', async () => {
    const onSel = vi.fn()
    const onOpen = vi.fn()
    const { container } = render(<Secimli onSel={onSel} onOpen={onOpen} />)
    const h = (r: number) => veriHucre(container, r, 2) // 0: seçim kutusu, 1: Ad, 2: Tutar
    expect(h(0).textContent).toBe('10 TRY')
    await surukle(h(0), h(1))
    expect(secililer(container)).toHaveLength(2)
    expect(onSel).not.toHaveBeenCalled()
    expect(onOpen).not.toHaveBeenCalled()
    fireEvent.mouseDown(h(2), { button: 0, buttons: 1, shiftKey: true })
    fireEvent.mouseMove(h(3), { button: 0, buttons: 1, shiftKey: true })
    fireEvent.mouseUp(h(3), { button: 0, shiftKey: true })
    fireEvent.click(h(3), { button: 0, shiftKey: true })
    await bekle()
    expect(serit()).toHaveTextContent('Seçili 4 hücre · Toplam 100 TL')
    expect(onSel).not.toHaveBeenCalled()
  })

  it('bağlantı/düğme üzerinde Ctrl/Meta+tık tarayıcıya kalır (hücre seçimi yok, varsayılan engellenmez)', async () => {
    const { container } = render(
      <>
        <HucreSecimiKatmani />
        <MiniTable
          head={['Ad', 'Tutar']}
          rows={[
            {
              key: 'a',
              cells: [
                <a key="l" href="/x">
                  A
                </a>,
                '1',
              ],
            },
            {
              key: 'b',
              cells: [
                <button key="b" type="button">
                  B
                </button>,
                '2',
              ],
            },
          ]}
        />
      </>,
    )
    const a = container.querySelector('a')!
    const b = container.querySelector('button')!
    expect(fireEvent.mouseDown(a, { button: 0, buttons: 1, ctrlKey: true })).toBe(true)
    fireEvent.mouseUp(a, { button: 0, ctrlKey: true })
    const engelle = (e: Event) => {
      if (e.target instanceof HTMLAnchorElement) e.preventDefault() // jsdom gezinmesin; yakalama aşaması engellemiş mi?
    }
    let yakalamadaEngellendi = false
    const bak = (e: Event) => {
      yakalamadaEngellendi = e.defaultPrevented
    }
    a.addEventListener('click', bak)
    a.addEventListener('click', engelle)
    fireEvent.click(a, { button: 0, ctrlKey: true })
    expect(yakalamadaEngellendi).toBe(false)
    expect(fireEvent.mouseDown(b, { button: 0, buttons: 1, metaKey: true })).toBe(true)
    fireEvent.mouseUp(b, { button: 0, metaKey: true })
    expect(fireEvent.click(b, { button: 0, metaKey: true })).toBe(true)
    await bekle()
    expect(secililer(container)).toHaveLength(0)
    expect(serit()).toBeNull()
  })
})

describe('W43 — değer kaynağı ve özet satırı (DENETIM 6: W4, W6, W7)', () => {
  it('W4: ekrandaki hücre GÖRÜNEN metinden okunur (sıralama anahtarı farklı olsa da)', async () => {
    const k: Column<Sat>[] = [
      kolonlar[0]!,
      {
        key: 'tutar',
        header: 'Tutar',
        cell: (r) => `${r.tutar} TRY`,
        text: (r) => `${r.tutar} TRY`,
        sortValue: (r) => r.tutar * 1000,
        align: 'end',
      },
    ]
    const { container } = render(
      <>
        <HucreSecimiKatmani />
        <DataTable label="Liste" rows={satirlar} columns={k} rowKey={(r) => r.id} height={400} />
      </>,
    )
    const h = (r: number) => container.querySelector(`[aria-rowindex="${r + 2}"]`)!.querySelectorAll('[role="gridcell"]')[1]!
    await surukle(h(0), h(1))
    expect(serit()).toHaveTextContent('Seçili 2 hücre · Toplam 30 TL')
  })

  it('W6: sayı olmayan hücrenin sayısal sıralama anahtarı toplanmaz (ekranda olmayan satırlar dahil)', async () => {
    const k: Column<Sat>[] = [
      { key: 'ad', header: 'Ad', cell: (r) => r.ad, sortValue: (r) => Number(r.id) },
      {
        key: 'durum',
        header: 'Durum',
        cell: (r) => `durum ${r.id}`,
        text: (r) => `durum ${r.id}`,
        sortValue: (r) => Number(r.id),
        align: 'end',
      },
    ]
    const { container } = render(
      <>
        <HucreSecimiKatmani />
        <DataTable label="Liste" rows={satirlar} columns={k} rowKey={(r) => r.id} height={400} />
      </>,
    )
    for (const ci of [0, 1]) {
      const bas = container.querySelectorAll('[role="columnheader"]')[ci]!
      fireEvent.mouseDown(bas.querySelector('button') ?? bas, { button: 0, buttons: 1, altKey: true })
      fireEvent.mouseUp(bas, { button: 0 })
      await bekle()
      expect(serit()).toHaveTextContent('Seçili 200 hücre · Sayı 0')
      expect(serit()).not.toHaveTextContent('Toplam')
    }
  })

  it('W7: GroupTable ara toplam (grup) satırı sütun seçimine girmez', async () => {
    const { container } = render(
      <>
        <HucreSecimiKatmani />
        <GroupTable
          label="G"
          head={['Ad', 'Tutar']}
          blocks={[
            {
              key: 'x',
              rows: [
                { key: 'g', group: 0, cells: ['Grup', '3.000 TRY'] },
                { key: 'a', cells: ['A', '1.000 TRY'] },
                { key: 'b', cells: ['B', '2.000 TRY'] },
              ],
            },
          ]}
        />
      </>,
    )
    const th = container.querySelectorAll('thead th')
    fireEvent.mouseDown(th[th.length - 1]!, { button: 0, buttons: 1 })
    fireEvent.mouseUp(th[th.length - 1]!, { button: 0 })
    await bekle()
    expect(serit()).toHaveTextContent('Seçili 2 hücre · Toplam 3.000 TL')
  })

  it('tablet: gizli sütunun hücresi seçime, panoya ve toplama girmez (DOM ve veri yolu)', async () => {
    const yaz = vi.fn(() => Promise.resolve())
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText: yaz } })
    const { container } = render(
      <>
        <HucreSecimiKatmani />
        <table>
          <tbody>
            <tr>
              <td>A</td>
              <td style={{ display: 'none' }}>500</td>
              <td>1</td>
            </tr>
            <tr>
              <td>B</td>
              <td style={{ display: 'none' }}>700</td>
              <td>2</td>
            </tr>
          </tbody>
        </table>
      </>,
    )
    const td = container.querySelectorAll('td')
    await surukle(td[0]!, td[5]!)
    expect(serit()).toHaveTextContent('Seçili 4 hücre · Toplam 3 · Ortalama 1,5 · Sayı 2')
    expect(container.querySelectorAll('td[style][data-hucre-secili]')).toHaveLength(0)
    fireEvent.keyDown(document, { key: 'c', ctrlKey: true })
    expect(yaz).toHaveBeenLastCalledWith('A\t1\nB\t2')
    fireEvent.keyDown(document, { key: 'Escape' })

    // sanal ızgara: gizli sütun ekranda olmayan satırlarda da (veriden) sayılmaz
    const { container: k2 } = render(<DataTable label="Liste2" rows={satirlar} columns={kolonlar} rowKey={(r) => r.id} height={400} />)
    k2.querySelectorAll('[role="row"]').forEach((row) => {
      const c = row.querySelectorAll('[role="gridcell"], [role="columnheader"]')[1] as HTMLElement | undefined
      if (c) c.style.display = 'none'
    })
    const bas = k2.querySelectorAll('[role="columnheader"]')[0]!
    fireEvent.mouseDown(bas.querySelector('button') ?? bas, { button: 0, buttons: 1, altKey: true })
    fireEvent.mouseUp(bas, { button: 0 })
    await bekle()
    fireEvent.keyDown(document, { key: 'ArrowRight', shiftKey: true })
    await bekle()
    expect(serit()).toHaveTextContent('Seçili 200 hücre · Sayı 0')
  })
})
