/**
 * Tur 63-A — ortak tabloda tek yerden: (1) sütun genişliği kişisel tercih olarak kalıcı (useSutunGenislik, localStorage),
 * (2) FiltreliDataTable genişlik tutamağı + sütun sırası sayfadan çıkınca kaybolmaz, (3) başlıktan sürükle-bırak ile sütun
 * yeri (ilk sütun sabit, tutamaktan başlayan hareket taşımaz), (4) KAPI canlı ek: varsayılan genişlikte başlık kesilmez,
 * türsüz esnek metin sütunu üst sınırlı, kullanıcı genişliği geçerli, (5) toplanacak sütunu olmayan tabloda "toplam veri yok"
 * yazılmaz.
 */
import { act, fireEvent, render, renderHook, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DataTable, type Column } from '../ui'
import { dataTableGenislikleri } from '../ui/DataTable'
import { idealGenislik, sutunGenislikleri } from '../ui/sutunTurleri'
import { siraTasi, useSutunGenislik, useSutunSirasi } from '../ui/useSutunGenislik'
import { FiltreliDataTable } from '../pages/satinalma/tabloFiltreBag'

type R = { id: string; ad: string; adet: number; kod: string }
const ROWS: R[] = [
  { id: '1', ad: 'Uyd A', adet: 3, kod: 'K1' },
  { id: '2', ad: 'Uyd B', adet: 5, kod: 'K2' },
]
const KOLON: Column<R>[] = [
  { key: 'ad', header: 'Ad', cell: (r) => r.ad, sortValue: (r) => r.ad, tur: 'metin' },
  { key: 'adet', header: 'Adet', cell: (r) => String(r.adet), sortValue: (r) => r.adet, tur: 'sayi' },
  { key: 'kod', header: 'Kod', cell: (r) => r.kod, sortValue: (r) => r.kod, tur: 'kod' },
]

beforeEach(() => window.localStorage.clear())
afterEach(() => {
  window.localStorage.clear()
  vi.restoreAllMocks()
})

const baslik = (ad: string) => screen.getAllByRole('columnheader').find((h) => h.textContent?.startsWith(ad))!

describe('useSutunGenislik: kişisel tercih (localStorage)', () => {
  it('genişlik kalıcı: yeniden bağlanınca okunur; sifirla siler; anahtarlar karışmaz', () => {
    const a = renderHook(() => useSutunGenislik('uyd-liste'))
    act(() => a.result.current.onResize('adet', 140))
    expect(a.result.current.genislikler).toEqual({ adet: 140 })
    a.unmount()
    const b = renderHook(() => useSutunGenislik('uyd-liste'))
    expect(b.result.current.genislikler).toEqual({ adet: 140 })
    expect(renderHook(() => useSutunGenislik('baska')).result.current.genislikler).toEqual({})
    act(() => b.result.current.sifirla())
    expect(b.result.current.genislikler).toEqual({})
    expect(renderHook(() => useSutunGenislik('uyd-liste')).result.current.genislikler).toEqual({})
  })
  it('bozuk kayıt / okunamayan depolama → varsayılan (boş), hata fırlatmaz', () => {
    window.localStorage.setItem('dui-sutun-genislik:bozuk', '{bozuk')
    expect(renderHook(() => useSutunGenislik('bozuk')).result.current.genislikler).toEqual({})
    window.localStorage.setItem('dui-sutun-genislik:yanlis', JSON.stringify({ a: 'x', b: -3, c: 90 }))
    expect(renderHook(() => useSutunGenislik('yanlis')).result.current.genislikler).toEqual({ c: 90 })
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('kapalı')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('kapalı')
    })
    const h = renderHook(() => useSutunGenislik('kapali'))
    expect(h.result.current.genislikler).toEqual({})
    act(() => h.result.current.onResize('ad', 200))
    expect(h.result.current.genislikler).toEqual({ ad: 200 })
  })
  it('sütun sırası tercihi kalıcı (sayfa içi tablolar)', () => {
    const a = renderHook(() => useSutunSirasi('uyd'))
    expect(a.result.current.sira).toBeNull()
    act(() => a.result.current.setSira(['ad', 'kod', 'adet']))
    a.unmount()
    expect(renderHook(() => useSutunSirasi('uyd')).result.current.sira).toEqual(['ad', 'kod', 'adet'])
  })
  it('siraTasi: önüne / arkasına; sabit ilk sütun yerinden oynamaz ve önüne bir şey konmaz', () => {
    expect(siraTasi(['a', 'b', 'c'], 'c', 'b', false, true)).toEqual(['a', 'c', 'b'])
    expect(siraTasi(['a', 'b', 'c'], 'b', 'c', true, true)).toEqual(['a', 'c', 'b'])
    expect(siraTasi(['a', 'b', 'c'], 'a', 'c', true, true)).toBeNull()
    expect(siraTasi(['a', 'b', 'c'], 'c', 'a', false, true)).toEqual(['a', 'c', 'b'])
    expect(siraTasi(['a', 'b', 'c'], 'b', 'a', true, true)).toBeNull()
  })
})

describe('DataTable: başlıktan sürükle-bırak', () => {
  function cizim(onSiraDegis = vi.fn()) {
    render(<DataTable rows={ROWS} columns={KOLON} rowKey={(r) => r.id} label="Uyd sürükle" pinFirst selectable onResize={() => {}} onSiraDegis={onSiraDegis} />)
    return onSiraDegis
  }
  function birak(kaynak: HTMLElement, hedef: HTMLElement, sol: boolean) {
    vi.spyOn(hedef, 'getBoundingClientRect').mockReturnValue({ left: 100, width: 100, right: 200, top: 0, bottom: 30, height: 30, x: 100, y: 0, toJSON: () => ({}) })
    const dataTransfer = { setData: vi.fn(), effectAllowed: '', dropEffect: '' }
    fireEvent.dragStart(kaynak, { dataTransfer })
    fireEvent.dragOver(hedef, { dataTransfer, clientX: sol ? 110 : 190 })
    fireEvent.drop(hedef, { dataTransfer, clientX: sol ? 110 : 190 })
    fireEvent.dragEnd(kaynak, { dataTransfer })
  }
  it('sürükle → onSiraDegis yeni sırayla çağrılır (önüne / arkasına)', () => {
    const f = cizim()
    birak(baslik('Kod'), baslik('Adet'), true)
    expect(f).toHaveBeenLastCalledWith(['ad', 'kod', 'adet'])
    birak(baslik('Adet'), baslik('Kod'), false)
    expect(f).toHaveBeenLastCalledWith(['ad', 'kod', 'adet'])
  })
  it('sabit ilk sütun sürüklenmez, önüne bırakılan arkasına gider; seçim kutusu sütun değildir', () => {
    const f = cizim()
    expect(baslik('Ad')).not.toHaveAttribute('draggable')
    expect(baslik('Adet')).toHaveAttribute('draggable', 'true')
    birak(baslik('Kod'), baslik('Ad'), true)
    expect(f).toHaveBeenLastCalledWith(['ad', 'kod', 'adet'])
    const grid = screen.getByRole('grid', { name: 'Uyd sürükle' })
    const secim = within(grid).getByRole('checkbox', { name: 'Tümünü seç' }).closest('[role="columnheader"]')!
    expect(secim).not.toHaveAttribute('draggable')
  })
  it('genişlik tutamağından başlayan hareket sütun taşımaz', () => {
    const f = cizim()
    const tut = screen.getByRole('separator', { name: 'Kod genişliği' })
    fireEvent.pointerDown(tut, { pointerId: 1, clientX: 5 })
    birak(baslik('Kod'), baslik('Adet'), true)
    expect(f).not.toHaveBeenCalled()
  })
  it('onSiraDegis verilmezse başlık sürüklenmez', () => {
    render(<DataTable rows={ROWS} columns={KOLON} rowKey={(r) => r.id} label="Uyd düz" />)
    expect(baslik('Adet')).not.toHaveAttribute('draggable')
  })
})

describe('FiltreliDataTable: genişlik tutamağı + kalıcı genişlik/sıra + sürükle', () => {
  const ciz = (ek: Partial<Parameters<typeof FiltreliDataTable<R>>[0]> = {}) =>
    render(
      <MemoryRouter>
        <FiltreliDataTable tablo="uyd-analiz" rows={ROWS} columns={KOLON} rowKey={(r) => r.id} label="Uyd analiz" {...ek} />
      </MemoryRouter>,
    )
  it('her başlıkta genişlik tutamağı var; ← → genişliği kaydeder, yeniden açılınca geçerli', () => {
    const a = ciz()
    for (const ad of ['Ad', 'Adet', 'Kod']) expect(screen.getByRole('separator', { name: `${ad} genişliği` })).toBeInTheDocument()
    fireEvent.keyDown(screen.getByRole('separator', { name: 'Adet genişliği' }), { key: 'ArrowRight' })
    const kayit = JSON.parse(window.localStorage.getItem('dui-sutun-genislik:tablo:uyd-analiz') ?? 'null') as Record<string, number>
    expect(kayit.adet).toBeGreaterThanOrEqual(60)
    a.unmount()
    ciz()
    const sat = screen.getByRole('grid', { name: 'Uyd analiz' }).querySelector('.dui-table__row--head') as HTMLElement
    expect(sat.style.getPropertyValue('grid-template-columns') || sat.getAttribute('style')).toContain(`${kayit.adet}px`)
  })
  it('başlıktan sürükle → sıra değişir ve sayfadan çıkıp dönünce korunur', () => {
    const a = ciz()
    const sirasi = () => screen.getAllByRole('columnheader').map((h) => h.textContent)
    expect(sirasi()).toEqual(['Ad', 'Adet', 'Kod'])
    const hedef = baslik('Adet')
    vi.spyOn(hedef, 'getBoundingClientRect').mockReturnValue({ left: 100, width: 100, right: 200, top: 0, bottom: 30, height: 30, x: 100, y: 0, toJSON: () => ({}) })
    const dataTransfer = { setData: vi.fn(), effectAllowed: '', dropEffect: '' }
    fireEvent.dragStart(baslik('Kod'), { dataTransfer })
    fireEvent.dragOver(hedef, { dataTransfer, clientX: 110 })
    fireEvent.drop(hedef, { dataTransfer, clientX: 110 })
    expect(sirasi()).toEqual(['Ad', 'Kod', 'Adet'])
    a.unmount()
    ciz()
    expect(sirasi()).toEqual(['Ad', 'Kod', 'Adet'])
  })
  it('toplanacak sütunu olmayan tabloda sonuç satırı "toplam veri yok" YAZMAZ; tablo toplam metni null verirse yazar', () => {
    const a = ciz()
    expect(screen.getByTestId('tablo-ozet').textContent).not.toMatch(/toplam/)
    expect(screen.getByTestId('tablo-ozet').textContent).toMatch(/2 \/ 2 satır/)
    a.unmount()
    ciz({ toplamMetni: () => null })
    expect(screen.getByTestId('tablo-ozet')).toHaveTextContent('toplam veri yok')
  })
})

describe('Varsayılan genişlik dengeli (KAPI canlı: başlık "Ta…", metin sütunu ekranın yarısı)', () => {
  type K = { ad: string; z: number; s: number }
  const satir: K[] = [{ ad: 'Uydurma Tedarikçi A.Ş.', z: 91, s: 3 }]
  const uzunBaslik = 'Zamanında teslim oranı'
  const kolon: Column<K>[] = [
    { key: 'ad', header: 'Tedarikçi', cell: (r) => r.ad, sortValue: (r) => r.ad, width: 'minmax(180px, 3fr)' },
    { key: 'z', header: uzunBaslik, cell: (r) => String(r.z), sortValue: (r) => r.z, tur: 'sayi', width: '64px' },
    { key: 's', header: '6 ay OTIF', cell: () => '', width: '40px' },
  ]
  const px = (iz: string) => Number(/^(?:minmax\()?(\d+)px/.exec(iz)?.[1])
  it('sayfa 64 px verse de başlık kesilmez; türsüz sabit sütun da başlığa çıkar', () => {
    const g = dataTableGenislikleri(kolon, satir, 1920)!
    expect(g).not.toBeNull()
    const basZ = idealGenislik({ baslik: uzunBaslik, tur: 'metin', degerler: [], huni: false, ok: true })
    expect(px(g.izler[1]!)).toBeGreaterThanOrEqual(basZ)
    expect(px(g.izler[2]!)).toBeGreaterThanOrEqual(idealGenislik({ baslik: '6 ay OTIF', tur: 'metin', degerler: [], huni: false, ok: false }))
  })
  it('türsüz esnek metin sütunu tek başına kalan alanı yutmaz (fr değil, ölçülü ve üst sınırlı); kullanıcı genişliği geçerli', () => {
    const g = dataTableGenislikleri(kolon, satir, 1920)!
    expect(g.izler[0]).not.toMatch(/minmax\(180px, 3fr\)/)
    expect(g.sonuc.genislik.ad).toBeLessThanOrEqual(360)
    const e = dataTableGenislikleri(kolon.map((c) => (c.key === 'z' ? { ...c, width: '61px' } : c)), satir, 1920, { elle: new Set(['z']) })!
    expect(e.izler[1]).toBe('61px')
  })
  it('sutunGenislikleri: alt sınır (başlık) tarih/kod tavanını ve daraltmayı aşar', () => {
    const r = sutunGenislikleri([{ anahtar: 't', tur: 'tarih', ideal: 90, alt: 130 }, { anahtar: 'm', tur: 'metin', ideal: 400, alt: 220 }], 300, undefined, { gizle: false })
    expect(r.genislik.t).toBe(130)
    expect(r.genislik.m).toBeGreaterThanOrEqual(220)
  })
})

describe('Tur 63-A ek: ölçüm tekrarı yok · tüm genişliğe yayılan satır', () => {
  type S = { id: string; ad: string; grup?: string }
  const satirlar: S[] = [
    { id: 'g1', ad: '', grup: 'Uyd grup 1 · 2 kalem' },
    { id: '1', ad: 'Uyd A' },
    { id: '2', ad: 'Uyd B' },
  ]
  it('sayfa her çizimde yeni sütun dizisi / aynı satırların yeni dizisi / yeni başlık eki verse de ölçüm tekrar koşmaz; satırlar değişince koşar', () => {
    let say = 0
    const kolon = (): Column<S>[] => [
      { key: 'ad', header: 'Ad', cell: (r) => r.ad, text: (r) => (say++, r.ad), sortValue: (r) => r.ad, tur: 'metin' },
      { key: 'id', header: 'No', cell: (r) => r.id, sortValue: (r) => r.id, tur: 'kod' },
    ]
    const ciz = (rows: S[]) => <DataTable rows={rows} columns={kolon()} rowKey={(r) => r.id} label="Uyd ölçüm" fit fitWidth={1400} headerExtra={() => null} />
    const { rerender } = render(ciz([...ROWS2]))
    const ilk = say
    expect(ilk).toBeGreaterThan(0)
    rerender(ciz([...ROWS2]))
    rerender(ciz([...ROWS2]))
    expect(say).toBe(ilk)
    rerender(ciz([...ROWS2, { id: '9', ad: 'Uyd yeni' }]))
    expect(say).toBeGreaterThan(ilk)
  })
  it('tamSatir: grup satırı TEK gridcell (aria-colspan = tüm sütunlar + seçim), seçim kutusu yok; diğer satırlar olağan', () => {
    render(
      <DataTable
        rows={satirlar}
        columns={KOLON2}
        rowKey={(r) => r.id}
        label="Uyd grup"
        selectable
        pinFirst
        tamSatir={(r) => (r.grup ? <b>{r.grup}</b> : null)}
      />,
    )
    const grid = screen.getByRole('grid', { name: 'Uyd grup' })
    const tam = within(grid).getByTestId('tablo-tam-satir')
    expect(tam).toHaveAttribute('role', 'row')
    const hucre = within(tam).getAllByRole('gridcell')
    expect(hucre).toHaveLength(1)
    expect(hucre[0]).toHaveAttribute('aria-colspan', String(KOLON2.length + 1))
    expect(hucre[0]).toHaveClass('dui-table__cell--tam')
    expect(hucre[0]).toHaveTextContent('Uyd grup 1 · 2 kalem')
    expect(within(tam).queryByRole('checkbox')).toBeNull()
    const olagan = within(grid).getAllByRole('row').filter((r) => r !== tam && !r.classList.contains('dui-table__row--head'))
    expect(olagan).toHaveLength(2)
    for (const r of olagan) expect(within(r).getAllByRole('gridcell')).toHaveLength(KOLON2.length + 1)
  })
})

const ROWS2 = [
  { id: '1', ad: 'Uyd A' },
  { id: '2', ad: 'Uyd B' },
]
const KOLON2: Column<{ id: string; ad: string; grup?: string }>[] = [
  { key: 'ad', header: 'Ad', cell: (r) => r.ad, sortValue: (r) => r.ad, tur: 'metin' },
  { key: 'id', header: 'No', cell: (r) => r.id, sortValue: (r) => r.id, tur: 'kod' },
]

describe('ekrandaKonum: açılır öğe ekranın içinde (8 px pay)', () => {
  const E = { w: 1366, h: 768 }
  it('soldan taşan panel sağa kayar; sağdan taşan sola; ekrandan geniş olan sınırlanır', async () => {
    const { ekrandaKonum } = await import('../ui/ekrandaTut')
    expect(ekrandaKonum({ left: -200, top: 100, width: 320, height: 200 }, null, E)).toMatchObject({ dx: 208, dy: 0, yukari: false })
    expect(ekrandaKonum({ left: 1200, top: 100, width: 320, height: 200 }, null, E).dx).toBe(1366 - 8 - 320 - 1200)
    const genis = ekrandaKonum({ left: 0, top: 0, width: 500, height: 100 }, null, { w: 412, h: 800 })
    expect(genis.maxW).toBe(396)
    expect(genis.dx).toBe(8)
  })
  it('alta sığmayan: tetiğin üstünde yer varsa yukarı çevrilir, yoksa ekrana kaydırılır; ekrandan uzunsa sınırlanır', async () => {
    const { ekrandaKonum } = await import('../ui/ekrandaTut')
    const tetik = { left: 100, top: 600, width: 80, height: 30 }
    const y = ekrandaKonum({ left: 100, top: 636, width: 300, height: 300 }, tetik, E)
    expect(y.yukari).toBe(true)
    expect(636 + y.dy + 300).toBeLessThanOrEqual(600)
    const dar = ekrandaKonum({ left: 100, top: 136, width: 300, height: 800 }, { left: 100, top: 100, width: 80, height: 30 }, E)
    expect(dar.maxH).toBe(752)
    expect(136 + dar.dy).toBe(8)
    const k = ekrandaKonum({ left: 100, top: 700, width: 300, height: 200 }, null, E)
    expect(700 + k.dy + 200).toBe(768 - 8)
  })
  it('ekrandaysa dokunulmaz', async () => {
    const { ekrandaKonum } = await import('../ui/ekrandaTut')
    expect(ekrandaKonum({ left: 100, top: 100, width: 300, height: 200 }, null, E)).toEqual({ dx: 0, dy: 0, yukari: false })
  })
})
