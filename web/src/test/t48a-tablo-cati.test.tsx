/**
 * Tur 48-A (Mesaj 37) — tablo çatısı tek sistem: sütun türü tek eşleme (ui/sutunTurleri), çatı = tablonun kendi
 * 40 px başlık satırı (ayrı kart yok), huni her başlıkta, başlık filtresi çip ("başlıkta"), aynı sayfada 2. tablo kendi
 * çatısını alır, genişlik 6 adım + 2.200 px tavanda ortalama, GroupTable tür + grup düzeni. Veri UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { DataTable, GroupTable, type Column } from '../ui'
import { grupDuzeni } from '../ui/GroupTable'
import { TABLO_TAVAN, kisaAd, sutunGenislikleri, turDavranisi } from '../ui/sutunTurleri'
import { filtreTuru, tfHazirla, tfUyar } from '../ui/tabloKurali'
import { FiltreliDataTable } from '../pages/satinalma/tabloFiltreBag'
import { raporBasligi, raporSutunTuru } from '../pages/raporlar/HazirRaporPage'

const kaynak = (p: string) => readFileSync(resolve(__dirname, '..', p), 'utf8')

describe('sütun türü: tek eşleme', () => {
  it('tür → hiza · Mono · kesme · büyüme (tasarım tablosu); para = tutar; bilinmeyen = metin', () => {
    expect(turDavranisi('sayi')).toMatchObject({ hiza: 'end', mono: true, kesme: 'asla', siralama: 'desc', buyumePayi: 24 })
    expect(turDavranisi('tutar')).toMatchObject({ hiza: 'end', mono: true, kesme: 'asla', buyumePayi: 28 })
    expect(turDavranisi('para').tur).toBe('tutar')
    // Tur 56 (KAPI EK-2): kısa sabit değer (kod, tarih, durum, evet/hayır) ORTADA
    expect(turDavranisi('kod')).toMatchObject({ hiza: 'center', mono: true, kesme: 'orta', buyume: 0, max: 240 })
    expect(turDavranisi('tarih')).toMatchObject({ hiza: 'center', min: 92, max: 92, buyume: 0 })
    expect(turDavranisi('metin')).toMatchObject({ hiza: 'start', mono: false, min: 160, max: 360, buyume: 1 })
    expect(turDavranisi('not')).toMatchObject({ min: 140, max: 480, buyume: 2, siralama: 'yok' })
    expect(turDavranisi('bilinmeyen').tur).toBe('metin')
  })

  it('filtre çekirdeği: kod/not → metin, tutar → para (koşul aynı); tutar sütununda > koşulu çalışır', () => {
    expect([filtreTuru('kod'), filtreTuru('not'), filtreTuru('tutar'), filtreTuru('para')]).toEqual(['metin', 'metin', 'para', 'para'])
    const k = tfHazirla({ anahtar: 'h', tur: 'tutar' }, { anahtar: 'h', op: 'gt', degerler: ['100'] })
    expect(k).not.toBeNull()
    expect(tfUyar(k!, 150)).toBe(true)
    expect(tfUyar(k!, 50)).toBe(false)
    const m = tfHazirla({ anahtar: 'k', tur: 'kod' }, { anahtar: 'k', op: 'icerir', degerler: ['pk'] })
    expect(tfUyar(m!, 'PK.N.3')).toBe(true)
  })

  it('kısa ad: sunucu kisa_ad önce; yoksa ilk iki kelime, tam ad ipucunda (kesildi)', () => {
    expect(kisaAd('Ortalamaya göre tasarruf (TL)')).toEqual({ ad: 'Ortalamaya göre', kesildi: true })
    expect(kisaAd('Fatura PB')).toEqual({ ad: 'Fatura PB', kesildi: false })
    expect(kisaAd('Ortalamaya göre tasarruf (TL)', 'Tasarruf TL')).toEqual({ ad: 'Tasarruf TL', kesildi: true })
  })

  it('rapor: sutun_turu varsa o, yoksa veri biçiminden (money → tutar); başlık kisa_ad / açıklama / ilk iki kelime', () => {
    expect(raporSutunTuru({ tur: 'text', sutunTuru: 'kod' })).toBe('kod')
    expect(raporSutunTuru({ tur: 'money' })).toBe('tutar')
    expect(raporSutunTuru({ tur: 'date' })).toBe('tarih')
    expect(raporBasligi({ baslik: 'Fatura tutarı (TL)', aciklama: null, kisaAd: 'Fatura tutarı' })).toEqual({ ad: 'Fatura tutarı', tam: 'Fatura tutarı (TL)' })
    expect(raporBasligi({ baslik: 'Diğer ort.', aciklama: 'Diğer teklif ort. birim fiyat' })).toEqual({ ad: 'Diğer ort.', tam: 'Diğer teklif ort. birim fiyat' })
    expect(raporBasligi({ baslik: 'Önceki teklife bağlı kalem', aciklama: null })).toEqual({ ad: 'Önceki teklife', tam: 'Önceki teklife bağlı kalem' })
  })
})

describe('genişlik: 6 adım', () => {
  const s = [
    { anahtar: 'urun', tur: 'metin', ideal: 300 },
    { anahtar: 'kod', tur: 'kod', ideal: 130 },
    { anahtar: 'adet', tur: 'sayi', ideal: 80 },
    { anahtar: 'tutar', tur: 'tutar', ideal: 110 },
    { anahtar: 'not', tur: 'not', ideal: 400 },
  ]
  it('geniş kapta: metin 360 → not 480 → sayılar +24/+28; kod büyümez; tavanda durur ve ortalanır', () => {
    const r = sutunGenislikleri(s, 2560)
    expect(r.genislik).toEqual({ urun: 360, kod: 130, adet: 104, tutar: 138, not: 480 })
    expect(r.gizli).toEqual([])
    expect(r.kaydir).toBe(false)
    expect(r.tavanda).toBe(true)
    expect(r.toplam).toBeLessThanOrEqual(TABLO_TAVAN)
  })
  it('büyüme sırası: önce metin, sonra not; sayılar en son', () => {
    const r = sutunGenislikleri(s, 300 + 130 + 80 + 110 + 400 + 60 + 40)
    expect(r.genislik.urun).toBe(360)
    expect(r.genislik.not).toBe(440)
    expect(r.genislik.adet).toBe(80)
    expect(r.tavanda).toBe(false)
  })
  it('sığmıyorsa metin/not alt sınıra iner, sayı/tutar hiç kesilmez', () => {
    const r = sutunGenislikleri(s, 160 + 130 + 80 + 110 + 140 + 20)
    expect(r.gizli).toEqual([])
    expect(r.genislik.adet).toBe(80)
    expect(r.genislik.tutar).toBe(110)
    expect(r.genislik.urun).toBeGreaterThanOrEqual(160)
    expect(r.genislik.not).toBeGreaterThanOrEqual(140)
  })
  it('hâlâ sığmıyorsa öncelikle gizler (kod önce; ilk sütun hiç), en son çare kaydırır', () => {
    const r = sutunGenislikleri(s, 160 + 80 + 110 + 140)
    expect(r.gizli[0]).toBe('kod')
    expect(r.gizli).not.toContain('urun')
    expect(r.kaydir).toBe(false)
    const dar = sutunGenislikleri([{ anahtar: 'a', tur: 'metin', ideal: 200 }, { anahtar: 'b', tur: 'tutar', ideal: 300 }], 200)
    expect(dar.gizli).toEqual(['b'])
    const tek = sutunGenislikleri([{ anahtar: 'a', tur: 'tutar', ideal: 300 }], 200)
    expect(tek.kaydir).toBe(true)
  })
})

type R = { id: string; ad: string; kod: string; tutar: number; adet: number }
const ROWS: R[] = [
  { id: '1', ad: 'Uyd Ürün A', kod: 'K-1', tutar: 1500, adet: 3 },
  { id: '2', ad: 'Uyd Ürün B', kod: 'K-2', tutar: 90, adet: 1 },
]
const KOLON: Column<R>[] = [
  { key: 'ad', header: 'Ürün', cell: (r) => r.ad, sortValue: (r) => r.ad, tur: 'metin' },
  { key: 'kod', header: 'Kod', cell: (r) => r.kod, sortValue: (r) => r.kod, tur: 'kod' },
  { key: 'tutar', header: 'Tutar', cell: (r) => String(r.tutar), sortValue: (r) => r.tutar, tur: 'tutar' },
  { key: 'adet', header: 'Adet', cell: (r) => String(r.adet), sortValue: (r) => r.adet, tur: 'sayi' },
]

describe('DataTable: tür davranışı', () => {
  it('tür verilen sütun: sayı/tutar sağa + Mono + tür sınıfı; kod Mono sola; açık align yine önceliklidir', () => {
    render(<DataTable rows={ROWS} columns={[...KOLON, { key: 'x', header: 'X', cell: () => 'x', tur: 'tutar', align: 'start' }]} rowKey={(r) => r.id} label="Uyd tablo" />)
    const grid = screen.getByRole('grid', { name: 'Uyd tablo' })
    const tutar = within(grid).getByRole('columnheader', { name: /Tutar/ })
    expect(tutar).toHaveClass('dui-table__cell--end', 'dui-tur-tutar')
    const hucre = within(grid).getAllByRole('gridcell').find((c) => c.textContent === '1500')!
    expect(hucre).toHaveClass('dui-table__cell--end', 'dui-num', 'dui-tur-tutar')
    const kod = within(grid).getAllByRole('gridcell').find((c) => c.textContent === 'K-1')!
    expect(kod).toHaveClass('dui-num', 'dui-tur-kod')
    expect(kod).not.toHaveClass('dui-table__cell--end')
    expect(within(grid).getByRole('columnheader', { name: 'X' })).not.toHaveClass('dui-table__cell--end')
  })
})

describe('çatı: tablonun kendi başlık satırı', () => {
  const tablo = (ad: string) => (
    <FiltreliDataTable tablo={`uyd-${ad}`} rows={ROWS} columns={KOLON} rowKey={(r) => r.id} label={ad} />
  )

  it('40 px çatı: sol sayım, sağ sabit sıra Filtre ekle · Sütunlar (Mesaj 40: Excel çatıda değil, eylem çubuğunda); ayrı kart/etiket yok; kap tavan sınıfında', () => {
    const { container } = render(tablo('Uyd liste'))
    const cati = screen.getByRole('region', { name: 'Bu tablo' })
    expect(cati).toHaveClass('dui-cati')
    expect(cati).not.toHaveTextContent('Bu tablo')
    expect(container.querySelector('.dui-tf-serit')).toBeNull()
    expect(within(cati).getByTestId('tablo-ozet')).toHaveTextContent(/2\s*\/\s*2 satır/)
    const arac = within(cati).getByRole('group', { name: 'Tablo araçları' })
    expect(within(arac).getAllByRole('button').map((b) => b.getAttribute('aria-label') ?? b.textContent)).toEqual(['Filtre ekle', 'Sütunlar'])
    // Tur 54 (karar: "tablolar sağa sola tam oturmuyor"): 2.200 px tavan + ortalama KALKTI — kap tam genişlik
    expect(container.querySelector('.dui-tf')).toHaveClass('dui-cati-tavan')
    const css = kaynak('ui/tablo-filtre.css')
    expect(css).toMatch(/\.dui-cati-tavan\s*\{\s*width:\s*100%;\s*\}/)
    expect(css).toMatch(/\.dui-cati\s*\{[^}]*min-height:\s*40px/)
  })

  it('huni HER süzülebilir başlıkta (üzerine gelmeden) — CSS’te gizli değil', () => {
    render(tablo('Uyd liste'))
    for (const ad of ['Ürün', 'Kod', 'Tutar', 'Adet']) expect(screen.getByRole('button', { name: `${ad} filtresi` })).toBeInTheDocument()
    const css = kaynak('ui/tablo-filtre.css')
    const kural = /\.dui-tf-huni\s*\{([^}]*)\}/.exec(css)?.[1] ?? ''
    expect(kural).toMatch(/opacity:\s*0\.\d+/)
    expect(kural).not.toMatch(/opacity:\s*0;/)
  })

  it('başlık hunisinden eklenen filtre çatıda çip olur, "başlıkta" işaretli; 2+ çipte Temizle', async () => {
    render(tablo('Uyd liste'))
    fireEvent.click(screen.getByRole('button', { name: 'Tutar filtresi' }))
    const pen = await screen.findByRole('dialog')
    const girdi = within(pen).getAllByRole('textbox')[0]!
    fireEvent.change(girdi, { target: { value: '100' } })
    fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
    const cati = screen.getByRole('region', { name: 'Bu tablo' })
    const cipler = await within(cati).findByRole('list', { name: 'Tablo filtreleri' })
    expect(cipler).toHaveTextContent(/Tutar/)
    expect(cipler).toHaveTextContent('başlıkta')
    await waitFor(() => expect(within(cati).getByTestId('tablo-ozet')).toHaveTextContent(/1\s*\/\s*2 satır/))
    expect(within(cati).queryByRole('button', { name: 'Tümünü temizle' })).toBeNull()
    expect(screen.getByRole('columnheader', { name: /Tutar/ })).toHaveClass('dui-table__cell--filtreli')
  })

  it('aynı sayfada 2. tablo da kendi çatısını alır (yuva yalnız ilk tabloya gitmez)', () => {
    render(
      <>
        {tablo('Uyd bir')}
        {tablo('Uyd iki')}
      </>,
    )
    const catilar = screen.getAllByRole('region', { name: 'Bu tablo' })
    expect(catilar).toHaveLength(2)
    for (const c of catilar) expect(within(c).getByRole('button', { name: 'Filtre ekle' })).toBeInTheDocument()
  })

  it('kart kipine zorlama kalktı: aracSatiri={false} hiçbir yerde yok', () => {
    expect(kaynak('pages/satinalma/tabloFiltreBag.tsx')).not.toMatch(/aracSatiri/)
    expect(kaynak('ui/TotalList.tsx')).not.toMatch(/aracSatiri/)
    expect(kaynak('ui/TabloFiltre.tsx')).not.toMatch(/aracSatiri/)
  })
})

describe('GroupTable: tür, grup düzeni, ölçülü genişlik', () => {
  it('grup düzeni: null (sunucu grup vermedi) başlıksız son gruba, Not’tan önce; "" yerinde kalır', () => {
    // Ürün "" · Kod "" · Fiyat Bizim · PB null (sonradan) · Tutar Fatura · Not ""
    expect(grupDuzeni(['', '', 'Bizim', null, 'Fatura', ''], ['metin', 'kod', 'tutar', 'kod', 'tutar', 'not'])).toEqual([0, 1, 2, 4, 3, 5])
    // eski sunucu: grupsuz ilk sütunlar yerinde, sonradan gelen sona (Not türünden önce)
    expect(grupDuzeni([null, null, 'Bizim', null, null], ['metin', 'kod', 'tutar', 'kod', 'not'])).toEqual([0, 1, 2, 3, 4])
    expect(grupDuzeni([null, 'A', null, 'A'], ['metin', 'sayi', 'sayi', 'sayi'])).toEqual([0, 1, 3, 2])
    expect(grupDuzeni([null, null], ['metin', 'sayi'])).toEqual([0, 1])
  })

  it('türden hiza + Mono; grup sınırında ayraç; genişlik verilince colgroup + sabit düzen; tavanda ortala sınıfı', () => {
    const { container } = render(
      <GroupTable
        label="Uyd rapor"
        head={['Ürün', 'Fiyat', 'PB', 'Tutar']}
        groups={['', 'Bizim', null, 'Fatura']}
        turler={['metin', 'tutar', 'kod', 'tutar']}
        genislikler={[300, 120, 80, 140]}
        ortala
        blocks={[{ key: 'b', rows: [{ key: 'r', cells: ['Uyd A', '10', 'USD', '99'] }] }]}
      />,
    )
    const ths = [...container.querySelectorAll('thead tr.dui-gtable__headrow th')].map((t) => t.textContent)
    // PB (grupsuz, sonradan) başlıksız son gruba taşındı
    expect(ths).toEqual(['Ürün', 'Fiyat', 'Tutar', 'PB'])
    const tds = [...container.querySelectorAll('tbody td')]
    expect(tds.map((t) => t.textContent)).toEqual(['Uyd A', '10', '99', 'USD'])
    expect(tds[1]).toHaveClass('dui-gtable__end', 'dui-num', 'dui-tur-tutar', 'dui-gtable__grupbas')
    expect(tds[3]).toHaveClass('dui-num', 'dui-tur-kod')
    expect(tds[3]).not.toHaveClass('dui-gtable__end')
    const tablo = container.querySelector('table')!
    expect(tablo).toHaveClass('dui-gtable--olculu')
    expect([...container.querySelectorAll('col')].map((c) => c.getAttribute('width'))).toEqual(['300', '120', '140', '80'])
    expect(container.querySelector('.dui-gtable__wrap')).toHaveClass('dui-gtable__wrap--ortala')
  })

  it('rapor tablosu sola yaslanmaz: eski "width:auto" kuralı kalktı', () => {
    const css = kaynak('ui/ui.css')
    expect(css).not.toMatch(/\.dui-yogunluk \.dui-gtable\s*\{[^}]*width:\s*auto/)
    expect(css).toMatch(/\.dui-gtable__wrap--ortala > \.dui-gtable\s*\{[^}]*margin-inline:\s*auto/)
  })
})
