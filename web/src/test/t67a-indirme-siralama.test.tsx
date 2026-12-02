/**
 * Tur 67-A — (1) Excel inerken bekleme göstergesi: aynı adres inerken düğme "Hazırlanıyor…" + aria-busy, ikinci tıklama
 * yeni istek açmaz; bitince eski hâline döner. (2) Rapor tablosunda başlıkla sıralama (GroupTable + ortak istemci
 * tablosu): ilk tık azalan, ikinci artan, ok görünür; listenin TAMAMINDA (sayfalı listede önce tümü istenir); metin
 * Türkçe harf sırası; huni tıklaması sıralamaz; sıralama Excel ekine (`sirala`) gider. Uydurma veri, ağ sahte.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DisaAktarDugmesi } from '../components/IndirmeBildirimi'
import { indir, useDisaAktar } from '../components/indirme'
import { GroupTable, type Column } from '../ui'
import { IstemciFiltreliTablo, indirmeEkiSorgusu, type TabloIndirmeEki } from '../pages/satinalma/tabloFiltreBag'

const URL_X = '/api/raporlar/hazir/deneme.xlsx?year=2025'

function ExcelSahne() {
  const da = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: URL_X, kisayol: false })
  return <DisaAktarDugmesi da={da} testId="excel" kisayolIpucu={false} />
}

beforeEach(() => {
  Object.assign(URL, { createObjectURL: () => 'blob:sahte', revokeObjectURL: () => undefined })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('Excel inme göstergesi', () => {
  it('inerken Hazırlanıyor + aria-busy, çift tık tek istek; bitince eski hâl', async () => {
    let bitir: (r: Response) => void = () => undefined
    const f = vi.fn(() => new Promise<Response>((res) => (bitir = res)))
    vi.stubGlobal('fetch', f)
    render(
      <MemoryRouter>
        <ExcelSahne />
      </MemoryRouter>,
    )
    const b = screen.getByTestId('excel')
    expect(b.getAttribute('aria-busy')).toBeNull()
    expect(b.textContent).toBe('Excel')
    fireEvent.click(b)
    await waitFor(() => expect(screen.getByTestId('excel').getAttribute('aria-busy')).toBe('true'))
    expect(screen.getByTestId('excel').textContent).toContain('Hazırlanıyor')
    // ikinci tıklama ve aynı adrese doğrudan ikinci çağrı yeni istek açmaz
    fireEvent.click(screen.getByTestId('excel'))
    await expect(indir(URL_X)).resolves.toBe(false)
    expect(f).toHaveBeenCalledTimes(1)
    await act(async () => {
      bitir(new Response(new Blob(['PK']), { status: 200, headers: { 'content-type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'content-disposition': 'attachment; filename="r.xlsx"' } }))
    })
    await waitFor(() => expect(screen.getByTestId('excel').getAttribute('aria-busy')).toBeNull())
    expect(screen.getByTestId('excel').textContent).toBe('Excel')
  })
})

describe('GroupTable başlık sıralaması', () => {
  it('başlık adı düğme, ok yönü ve aria-sort; huni (ek) tıklaması sıralamaz; kapalı sütun düğmesiz', () => {
    const onSort = vi.fn()
    const huni = vi.fn()
    render(
      <GroupTable
        label="t"
        head={['Ad', 'Tutar', '']}
        sorted={1}
        sortDir="asc"
        onSort={onSort}
        sortable={[true, true, false]}
        basEki={(i) => (i === 1 ? <button type="button" onClick={huni}>huni</button> : null)}
        blocks={[{ key: 'b', rows: [{ key: 'r', cells: ['a', '1', ''] }] }]}
      />,
    )
    const ths = screen.getAllByRole('columnheader')
    expect(ths[1]!.getAttribute('aria-sort')).toBe('ascending')
    expect(ths[0]!.getAttribute('aria-sort')).toBe('none')
    expect(within(ths[1]!).getByTestId('gtable-sirala-1').textContent).toContain('↑')
    expect(within(ths[2]!).queryByRole('button')).toBeNull()
    fireEvent.click(within(ths[1]!).getByText('huni'))
    expect(onSort).not.toHaveBeenCalled()
    expect(huni).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByTestId('gtable-sirala-0'))
    expect(onSort).toHaveBeenCalledWith(0)
  })
})

type S = { ad: string; tutar: number | null }
const KOLON: Column<S>[] = [
  { key: 'ad', header: 'Ad', cell: (r) => r.ad, sortValue: (r) => r.ad },
  { key: 'tutar', header: 'Tutar', tur: 'tutar', cell: (r) => String(r.tutar ?? '—'), sortValue: (r) => r.tutar },
]

function Tablo({ rows, tamYuklu = true, tumunuYukle, onEk }: { rows: S[]; tamYuklu?: boolean; tumunuYukle?: () => void; onEk?: (e: TabloIndirmeEki) => void }) {
  return (
    <IstemciFiltreliTablo tablo="t67a" rows={rows} columns={KOLON} aramaYok tamYuklu={tamYuklu} tumunuYukle={tumunuYukle} onIndirmeEki={onEk}>
      {(bh, f) => (
        <GroupTable
          label="t"
          head={f.columns.map((c) => c.header)}
          sorted={f.sira ? f.columns.findIndex((c) => c.key === f.sira?.key) : null}
          sortDir={f.sira?.dir}
          onSort={(i) => f.siraDegis(f.columns[i]!.key)}
          basEki={(i) => bh.basEki(f.columns[i]?.key ?? '')}
          blocks={[{ key: 'b', rows: f.rows.map((r) => ({ key: r.ad, cells: [r.ad, String(r.tutar ?? '—')] })) }]}
        />
      )}
    </IstemciFiltreliTablo>
  )
}

const adlar = () => screen.getAllByRole('row').slice(1).map((tr) => tr.querySelector('td')?.textContent)

describe('ortak istemci tablosu: başlıkla sıralama', () => {
  const ROWS: S[] = [
    { ad: 'şeker', tutar: 5 },
    { ad: 'Çay', tutar: null },
    { ad: 'sabun', tutar: 120 },
    { ad: 'cam', tutar: 30 },
    { ad: 'İnci', tutar: 9 },
    { ad: 'ılık', tutar: 1000 },
  ]
  it('ilk tık azalan (sayı sayısal, boş sonda), ikinci artan; Excel eki aynı sırayı taşır', () => {
    const ekler: TabloIndirmeEki[] = []
    render(
      <MemoryRouter>
        <Tablo rows={ROWS} onEk={(e) => ekler.push(e)} />
      </MemoryRouter>,
    )
    expect(adlar()).toEqual(ROWS.map((r) => r.ad))
    fireEvent.click(screen.getByTestId('gtable-sirala-1'))
    expect(adlar()).toEqual(['ılık', 'sabun', 'cam', 'İnci', 'şeker', 'Çay'])
    expect(screen.getByTestId('gtable-sirala-1').textContent).toContain('↓')
    expect(indirmeEkiSorgusu(ekler.at(-1))).toEqual({ sirala: 'tutar:desc' })
    fireEvent.click(screen.getByTestId('gtable-sirala-1'))
    expect(adlar()).toEqual(['şeker', 'İnci', 'cam', 'sabun', 'ılık', 'Çay'])
    expect(screen.getByTestId('gtable-sirala-1').textContent).toContain('↑')
    expect(indirmeEkiSorgusu(ekler.at(-1))).toEqual({ sirala: 'tutar:asc' })
  })
  it('metin Türkçe harf sırası (c < ç, ı < i, s < ş)', () => {
    render(
      <MemoryRouter>
        <Tablo rows={ROWS} />
      </MemoryRouter>,
    )
    fireEvent.click(screen.getByTestId('gtable-sirala-0'))
    fireEvent.click(screen.getByTestId('gtable-sirala-0'))
    expect(adlar()).toEqual(['cam', 'Çay', 'ılık', 'İnci', 'sabun', 'şeker'])
  })
  it('sayfalı liste: sıralama listenin tamamını ister (yalnız eldeki sayfada kalmaz)', () => {
    const tumunu = vi.fn()
    render(
      <MemoryRouter>
        <Tablo rows={ROWS.slice(0, 2)} tamYuklu={false} tumunuYukle={tumunu} />
      </MemoryRouter>,
    )
    expect(tumunu).not.toHaveBeenCalled()
    fireEvent.click(screen.getByTestId('gtable-sirala-1'))
    expect(tumunu).toHaveBeenCalled()
  })
})
