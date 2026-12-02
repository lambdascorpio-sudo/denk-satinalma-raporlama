// Tur 64-A — ortak tablo araması (karar: "tüm listelerde … sip no, tedarikçi adı, ürün adı, tutar … ne yazarsa").
import { describe, expect, it } from 'vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { MemoryRouter, useLocation } from 'react-router'
import { TabloArama, aramaBitisik, satirEslesir, aramaTerimleri, useTabloArama } from '../ui/TabloArama'
import { FiltreliDataTable } from '../pages/satinalma/tabloFiltreBag'
import { BulguSatiri, PageFrame, type Column } from '../ui'

describe('arama katlaması ve eşleşme (sunucu arama.py ile aynı kural)', () => {
  it('Türkçe harf: İ/ı/I aynı, büyük/küçük ve noktalama farkı yok', () => {
    expect(aramaBitisik('İSTANBUL')).toBe('istanbul')
    expect(aramaBitisik('ıstanbul')).toBe('istanbul')
    expect(aramaBitisik('Çamkıya Ltd.')).toBe('camkiyaltd')
    expect(satirEslesir(aramaTerimleri('istanbul'), ['ISTANBUL DEMİR A.Ş.'])).toBe(true)
    expect(satirEslesir(aramaTerimleri('PO-0012'), ['po 0012'])).toBe(true)
  })
  it('tutar Türkçe yazımla: 1.250 · 1250 · 1250,5 · 1.250,50', () => {
    for (const q of ['1.250', '1250', '1250,5', '1.250,50']) expect(satirEslesir(aramaTerimleri(q), [1250.5]), q).toBe(true)
    expect(satirEslesir(aramaTerimleri('9999'), [1250.5])).toBe(false)
    // ekranda görünen iki ondalıklı yazım (virgül terim ayırdığından '1.250' VE '00' — ikisi de Türkçe biçimde geçer)
    expect(satirEslesir(aramaTerimleri('1.250,00'), [1250])).toBe(true)
  })
  it('tarih gg.aa.yyyy ile ISO değeri bulur', () => {
    expect(satirEslesir(aramaTerimleri('12.03.2026'), ['2026-03-12'])).toBe(true)
    expect(satirEslesir(aramaTerimleri('13.03.2026'), ['2026-03-12'])).toBe(false)
  })
  it('virgüllü terimler VE: her terim bir sütunda', () => {
    expect(satirEslesir(aramaTerimleri('acme, 1250'), ['ACME', 1250])).toBe(true)
    expect(satirEslesir(aramaTerimleri('acme, 777'), ['ACME', 1250])).toBe(false)
  })
})

function Adres() {
  const l = useLocation()
  return <output data-testid="adres">{l.search}</output>
}

function Kutu({ bos = false }: { bos?: boolean }) {
  const a = useTabloArama('ara')
  return (
    <TabloArama arama={a} bos={bos} etiket="Listede ara">
      <div data-testid="tablo">tablo</div>
    </TabloArama>
  )
}

describe('TabloArama bileşeni', () => {
  it('yapışkan kutu tablonun üstünde; URL kalıcılığı (açılışta okur, yazınca yazar)', async () => {
    render(
      <MemoryRouter initialEntries={['/x?ara=acme']}>
        <Kutu />
        <Adres />
      </MemoryRouter>,
    )
    const kutu = screen.getByRole('textbox', { name: 'Listede ara' }) as HTMLInputElement
    expect(kutu.value).toBe('acme')
    expect(kutu.closest('.dui-tarama__kutu')).not.toBeNull()
    // kutu tablodan ÖNCE (sütun başlıklarının hemen üstünde)
    const tablo = screen.getByTestId('tablo')
    expect(kutu.compareDocumentPosition(tablo) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    fireEvent.change(kutu, { target: { value: '1.250' } })
    await waitFor(() => expect(screen.getByTestId('adres').textContent).toBe('?ara=1.250'))
    fireEvent.click(screen.getByRole('button', { name: 'Aramayı temizle' }))
    await waitFor(() => expect(screen.getByTestId('adres').textContent).toBe(''))
  })
  it('sonuç yoksa "Aramaya uyan kayıt yok" + temizle — sessiz boş tablo yok', () => {
    render(
      <MemoryRouter initialEntries={['/x?ara=zzz']}>
        <Kutu bos />
      </MemoryRouter>,
    )
    expect(screen.getByTestId('arama-bos').textContent).toContain('Aramaya uyan kayıt yok')
    expect(screen.getAllByRole('button', { name: 'Aramayı temizle' })).toHaveLength(2) // kutudaki × + uyarıdaki düğme
  })
  it('yapışma CSS: kutu dış payına yapışır, tablo başlığı kutu yüksekliği kadar aşağıda', () => {
    const css = readFileSync(join(__dirname, '../ui/tablo-filtre.css'), 'utf8')
    expect(css).toMatch(/\.dui-tarama__kutu\s*\{[^}]*position:\s*sticky;[^}]*top:\s*var\(--dui-tarama-dis\)/)
    expect(css).toMatch(/\.dui-tarama__icerik\s*\{[^}]*--dui-tablo-ust:\s*calc\(var\(--dui-tarama-dis\) \+ var\(--dui-tarama-h, 0px\)\)/)
  })
})

type Satir = { id: number; no: string; ted: string; tutar: number; tarih: string }
const SATIRLAR: Satir[] = Array.from({ length: 14 }, (_, i) => ({
  id: i + 1,
  no: `PO-${String(i + 1).padStart(4, '0')}`,
  ted: i === 3 ? 'İSTANBUL DEMİR' : `Tedarikçi ${i + 1}`,
  tutar: i === 5 ? 1250.5 : 100 + i,
  tarih: i === 7 ? '2026-03-12' : '2026-01-01',
}))
const KOLONLAR: Column<Satir>[] = [
  { key: 'no', header: 'No', cell: (r) => r.no, sortValue: (r) => r.no },
  { key: 'ted', header: 'Tedarikçi', cell: (r) => r.ted, sortValue: (r) => r.ted },
  { key: 'tutar', header: 'Tutar', cell: (r) => r.tutar.toLocaleString('tr-TR', { minimumFractionDigits: 2 }), sortValue: (r) => r.tutar },
  { key: 'tarih', header: 'Tarih', cell: (r) => r.tarih.split('-').reverse().join('.'), sortValue: (r) => r.tarih },
]

describe('istemci tabloları (FiltreliDataTable → IstemciFiltreliTablo): arama görünen her sütunda', () => {
  it.each([
    ['PO-0002', 'PO-0002'],
    ['ıstanbul', 'İSTANBUL DEMİR'],
    ['1250', 'PO-0006'],
    ['12.03.2026', 'PO-0008'],
  ])('“%s” → doğru satır', async (q, beklenen) => {
    render(
      <MemoryRouter initialEntries={[`/x?ara-deneme=${encodeURIComponent(q)}`]}>
        <FiltreliDataTable tablo="deneme" rows={SATIRLAR} columns={KOLONLAR} rowKey={(r) => String(r.id)} label="Deneme" />
      </MemoryRouter>,
    )
    await waitFor(() => expect(screen.getAllByRole('row').length).toBe(2)) // başlık + 1 satır
    expect(screen.getAllByRole('row')[1]?.textContent).toContain(beklenen)
    expect(screen.getByTestId('arama-cipi').textContent).toContain(`ara: ${q}`)
  })
  it('eşleşme yoksa uyarı + temizle; küçük tablo (≤10 satır) kutu çizmez', async () => {
    const { unmount } = render(
      <MemoryRouter initialEntries={['/x?ara-deneme=yokyok']}>
        <FiltreliDataTable tablo="deneme" rows={SATIRLAR} columns={KOLONLAR} rowKey={(r) => String(r.id)} label="Deneme" />
      </MemoryRouter>,
    )
    expect(await screen.findByTestId('arama-bos')).toBeInTheDocument()
    await act(async () => unmount())
    render(
      <MemoryRouter>
        <FiltreliDataTable tablo="kucuk" rows={SATIRLAR.slice(0, 5)} columns={KOLONLAR} rowKey={(r) => String(r.id)} label="Küçük" />
      </MemoryRouter>,
    )
    expect(screen.queryByTestId('tablo-ara-kucuk')).toBeNull()
  })
  it('Tur 67-D: araç satırı yoksa (kart içi tablo) kutu tablonun çatısında, düğmelerden önce — tek başına satır yok', async () => {
    render(
      <MemoryRouter>
        <FiltreliDataTable tablo="kart" rows={SATIRLAR} columns={KOLONLAR} rowKey={(r) => String(r.id)} label="Kart" />
      </MemoryRouter>,
    )
    const kutu = await screen.findByTestId('tablo-ara-kart')
    await waitFor(() => expect(kutu.closest('[data-yuva="cati-arama"]')).not.toBeNull())
    const cati = screen.getByTestId('tablo-cati')
    expect(cati.contains(kutu)).toBe(true)
    expect(document.querySelector('.dui-tarama')?.getAttribute('data-yer')).toBe('cati')
    const filtre = screen.getByRole('button', { name: 'Filtre ekle' })
    expect(kutu.compareDocumentPosition(filtre) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // yazım çalışıyor (portal kutu aynı durumu taşır)
    fireEvent.change(kutu, { target: { value: 'PO-0002' } })
    await waitFor(() => expect(screen.getAllByRole('row').length).toBe(2))
  })
  it('Tur 67-D: liste sayfası (Risk kalıbı: çerçeve + bulgu satırı + istemci tablosu) — ilk kutu araç satırında, ikinci tablonun kutusu kendi çatısında', async () => {
    render(
      <MemoryRouter>
        <PageFrame density="liste" baslik="Risk">
          <BulguSatiri />
          <FiltreliDataTable tablo="bir" rows={SATIRLAR} columns={KOLONLAR} rowKey={(r) => String(r.id)} label="Bir" />
          <FiltreliDataTable tablo="iki" rows={SATIRLAR} columns={KOLONLAR} rowKey={(r) => String(r.id)} label="İki" />
        </PageFrame>
      </MemoryRouter>,
    )
    const bir = await screen.findByTestId('tablo-ara-bir')
    await waitFor(() => expect(bir.closest('.dui-ritim__satir [data-yuva="arama"]')).not.toBeNull())
    const iki = await screen.findByTestId('tablo-ara-iki')
    await waitFor(() => expect(iki.closest('[data-yuva="cati-arama"]')).not.toBeNull())
    expect(iki.closest('.dui-ritim__satir')).toBeNull()
  })
})

describe('telefon kartı yerleri (katalog sütunları)', () => {
  it('başlık yeri yoksa ilk metin sütunu başlık, ikincisi alt satır, tutar değer; verilmiş yer korunur', async () => {
    const { telefonSlotlari } = await import('../ui/DataTable')
    const m = telefonSlotlari([
      { key: 'no', header: 'No', tur: 'kod', cell: () => null },
      { key: 'ted', header: 'Tedarikçi', tur: 'metin', cell: () => null },
      { key: 'tutar', header: 'Tutar', tur: 'tutar', cell: () => null },
      { key: 'durum', header: 'Durum', cell: () => null, phoneSlot: 'badge' },
    ])
    expect(Object.fromEntries(m)).toEqual({ no: 'title', ted: 'meta', tutar: 'value', durum: 'badge' })
  })
  it('hiç yer verilmemiş tabloya dokunmaz; başlığı olan tabloya ekleme yapmaz', async () => {
    const { telefonSlotlari } = await import('../ui/DataTable')
    expect(telefonSlotlari([{ key: 'a', header: 'A', cell: () => null }]).size).toBe(0)
    const m = telefonSlotlari([{ key: 'a', header: 'A', cell: () => null, phoneSlot: 'title' }, { key: 'b', header: 'B', cell: () => null }])
    expect(Object.fromEntries(m)).toEqual({ a: 'title' })
  })
})
