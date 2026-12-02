/**
 * D1 (denetim bulgu 3): Veri düzeltme grup tablosunun filtresi listenin TAMAMINDA — sunucu sayfası 200 kayıt; filtre
 * açılınca önce kalan sayfalar yüklenir (G3 deseni), şerit "x / gerçek toplam" yazar.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { happyHandler, mockServer, renderApp } from './harness'

const ACIK = 450
const SAYFA = 200

function kayit(i: number) {
  return { kayit_id: i, baslik: `K${i}`, alt: null, tarih: null, panoda: i === 420 ? 'Hedef' : 'Sıradan' }
}

describe('Veri düzeltme: tablo filtresi listenin tamamında (D1 bulgu 3)', () => {
  it('ilk sayfa 200 / 450; filtre değer listesi 3. sayfadaki değeri de görür, sonuç 1 / 450', async () => {
    const istenen: number[] = []
    mockServer((url, init) => {
      if (url.pathname === '/api/veri-duzeltme/elle')
        return { status: 200, body: { gruplar: [{ tablo: 'items', alan: 'birim', alan_adi: 'Birim', duzey: 'items', run_id: 1, acik: ACIK }], toplam_acik: ACIK } }
      if (url.pathname === '/api/veri-duzeltme/elle/grup') {
        const s = Number(url.searchParams.get('sayfa') ?? 0)
        istenen.push(s)
        const ids = Array.from({ length: ACIK }, (_, i) => i + 1).slice(s * SAYFA, (s + 1) * SAYFA)
        return { status: 200, body: { tablo: 'items', alan: 'birim', acik: ACIK, sayfa: s, sayfa_boyu: SAYFA, kayitlar: ids.map(kayit) } }
      }
      return happyHandler(url, init)
    })
    renderApp('/ayarlar?bolum=veri-duzeltme')
    await screen.findByRole('grid', { name: 'Birim kayıtları' })
    await waitFor(() => expect(screen.getByTestId('tablo-ozet').textContent).toMatch(/200\s*\/\s*450 satır/))
    fireEvent.click(screen.getByRole('button', { name: 'Panoda şimdi filtresi' }))
    const pen = await screen.findByRole('dialog', { name: 'Panoda şimdi filtresi' })
    fireEvent.click(await within(pen).findByRole('checkbox', { name: /Hedef/ }, { timeout: 3000 }))
    fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
    await waitFor(() => expect(screen.getByTestId('tablo-ozet').textContent).toMatch(/1\s*\/\s*450 satır/))
    const tablo = screen.getByRole('grid', { name: 'Birim kayıtları' })
    expect(within(tablo).getByText('K420')).toBeInTheDocument()
    expect(istenen).toEqual(expect.arrayContaining([0, 1, 2]))
  })
})
