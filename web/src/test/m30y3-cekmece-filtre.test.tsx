/**
 * Mesaj 30 G3 (karar 11) — çekmece listesi filtresi: filtre ve değer listesi eldeki 20'de DEĞİL listenin tamamında
 * ("20 / 24 gösteriliyor · Daha fazla 4"), "Tümü" filtreyi liste sayfasına taşır; teklif pop-up'ında tedarikçi filtresi
 * sütun gizler, seçilen teklif gizlenmez. Veri UYDURMA.
 */
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { FiltreliTotalList, type TotalListFiltresi } from '../ui/TotalList'
import type { Column } from '../ui'
import { tedarikciSuz } from '../drawer/TeklifKarsilastirma'
import { parseTf, type TabloFiltresi } from '../ui/tabloKurali'

interface Satir {
  id: string
  no: string
  urun: string
  tutar: number | null
}
const TUMU: Satir[] = Array.from({ length: 37 }, (_, i) => ({ id: `s${i}`, no: `UYD-${1000 + i}`, urun: i % 3 === 0 ? 'Koli Uyd' : 'Kraft Bobin Uyd', tutar: 100 + i }))
const KOLON: Column<Satir>[] = [
  { key: 'no', header: 'Sipariş', cell: (r) => r.no },
  { key: 'urun', header: 'Ürün', cell: (r) => r.urun },
  { key: 'tutar', header: 'Tutar · TL', cell: (r) => String(r.tutar), align: 'end' },
]
const FILTRE: TotalListFiltresi<Satir>['sutunlar'] = {
  no: { tur: 'metin', deger: (r) => r.no, liste: 'order_no' },
  urun: { tur: 'metin', deger: (r) => r.urun },
  tutar: { tur: 'para', deger: (r) => r.tutar, liste: 'total_try' },
}

function Sayfali({ onTumu, yukle }: { onTumu: (tf: string[]) => void; yukle: () => void }) {
  const [rows, setRows] = useState(TUMU.slice(0, 20))
  return (
    <FiltreliTotalList
      title="Tedarikçi geçmişi"
      label="Tedarikçi geçmişi"
      rows={rows}
      total={TUMU.length}
      columns={KOLON}
      rowKey={(r) => r.id}
      mode="sekme"
      tabLabel="Tedarikçi geçmişi"
      onLoadMore={() => undefined}
      filtre={{
        sutunlar: FILTRE,
        toplamSutunu: 'tutar',
        tumuEtiketi: 'Siparişler’de',
        tumunuYukle: () => {
          yukle()
          setRows(TUMU)
        },
        onTumu,
      }}
    />
  )
}

describe('çekmece listesi filtresi (FiltreliTotalList)', () => {
  it('filtre listenin TAMAMINDA: önce kalan sayfalar, değer sayısı 37 satırdan; "20 / 24 gösteriliyor · Daha fazla 4"', async () => {
    const yukle = vi.fn()
    const onTumu = vi.fn()
    render(<Sayfali onTumu={onTumu} yukle={yukle} />)
    expect(screen.getByRole('region', { name: 'Bu tablo' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Ürün filtresi' }))
    const pen = await screen.findByRole('dialog', { name: 'Ürün filtresi' })
    const kutu = await within(pen).findByRole('checkbox', { name: /Kraft Bobin Uyd/ })
    expect(yukle).toHaveBeenCalled()
    // değer listesi 37 satırın hepsinden: Kraft 24, Koli 13 (eldeki 20'den olsaydı 13 / 7)
    expect(within(pen).getByText('24')).toBeInTheDocument()
    expect(within(pen).getByText('13')).toBeInTheDocument()
    fireEvent.click(kutu)
    fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
    await waitFor(() => expect(screen.getByText('20 / 24 gösteriliyor')).toBeInTheDocument())
    expect(screen.getByRole('button', { name: 'Daha fazla · 4' })).toBeInTheDocument()
    expect(screen.getByTestId('tablo-ozet').textContent).toMatch(/^24 \/ 37 satır/)
    fireEvent.click(screen.getByRole('button', { name: 'Daha fazla · 4' }))
    expect(screen.getByText('24 / 24 gösteriliyor')).toBeInTheDocument()
    // ürün sütununun liste karşılığı yok → filtre taşınmaz, bağlantı "filtreyle" demez
    expect(screen.getByText(/Tümü · Siparişler’de$/)).toBeInTheDocument()
  })

  it('"Tümü · …, filtreyle" liste sayfasının anahtarıyla tf taşır', async () => {
    const onTumu = vi.fn()
    render(<Sayfali onTumu={onTumu} yukle={() => undefined} />)
    fireEvent.click(screen.getByRole('button', { name: 'Sipariş filtresi' }))
    const pen = await screen.findByRole('dialog', { name: 'Sipariş filtresi' })
    fireEvent.click(await within(pen).findByRole('checkbox', { name: /UYD-1030/ }))
    fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
    await waitFor(() => expect(screen.getByText('1 / 1 gösteriliyor')).toBeInTheDocument())
    fireEvent.click(screen.getByText(/Tümü · Siparişler’de, filtreyle/))
    expect(onTumu).toHaveBeenCalledWith(['order_no:in:UYD-1030'])
  })
})

describe('teklif pop-up tedarikçi filtresi', () => {
  const c = (anahtar: string, tedarikci: string | null, secilen = false) => ({ anahtar, tedarikci, secilen }) as unknown as Parameters<typeof tedarikciSuz>[0][number]
  const S = [c('a', 'Marmara Uyd'), c('b', 'Nilüfer Uyd', true), c('c', 'Ege Uyd'), c('d', null)]
  it('filtre sütun gizler; siparişte seçilen teklif hiç gizlenmez', () => {
    const f = parseTf('tedarikci:in:Ege Uyd') as TabloFiltresi
    expect(tedarikciSuz(S, f).map((x) => x.anahtar)).toEqual(['b', 'c'])
    expect(tedarikciSuz(S, parseTf('tedarikci:icerir:marmara') as TabloFiltresi).map((x) => x.anahtar)).toEqual(['a', 'b'])
    expect(tedarikciSuz(S, parseTf('tedarikci:bos:') as TabloFiltresi).map((x) => x.anahtar)).toEqual(['b', 'd'])
    expect(tedarikciSuz(S, null)).toHaveLength(4)
  })
})
