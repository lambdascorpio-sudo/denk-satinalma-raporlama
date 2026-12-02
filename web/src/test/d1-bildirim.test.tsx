/**
 * D1 (denetim bulgu 1): IstemciFiltreliTablo'nun Excel satır kümesi bildirimi bayat kalmaz.
 * a) filtreli tablo yerine başka (filtresiz) tablo çizilince son bildirim "tüm tablo" (null, tf []).
 * b) tablo koşullu olarak kaldırılınca son bildirim null + tf [].
 * c) veri değişti ama süzülen / toplam sayısı aynı → yeni satırlar yeniden bildirilir.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { DataTable, type Column } from '../ui'
import { IstemciFiltreliTablo } from '../pages/satinalma/tabloFiltreBag'

interface Kayit {
  id: string
  derece: string
}
const KOLON: Column<Kayit>[] = [{ key: 'derece', header: 'Derece', cell: (r) => r.derece, sortValue: (r) => r.derece }]
const VERI: Kayit[] = [
  { id: 'a', derece: 'Düşük' },
  { id: 'b', derece: 'Yüksek' },
]

type Bildirim = { rows: Kayit[] | null; etiket: string[] }

function Tablo({ tablo, rows, b, tf, kimlik }: { tablo: string; rows: Kayit[]; b: Bildirim[]; tf: string[][]; kimlik?: boolean }) {
  return (
    <IstemciFiltreliTablo tablo={tablo} rows={rows} columns={KOLON} satirKimligi={kimlik ? (r) => r.id : undefined} onSuz={(r, e) => b.push({ rows: r, etiket: e })} onTf={(x) => tf.push(x)}>
      {(h, t) => <DataTable rows={t.rows} columns={t.columns} rowKey={(r) => r.id} label={tablo} headerExtra={h.basEki} headerClass={h.basSinifi} />}
    </IstemciFiltreliTablo>
  )
}

async function yuksegeSuz() {
  fireEvent.click(screen.getByRole('button', { name: 'Derece filtresi' }))
  const pen = await screen.findByRole('dialog', { name: 'Derece filtresi' })
  fireEvent.click(await within(pen).findByRole('checkbox', { name: /Yüksek/ }))
  fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
  await waitFor(() => expect(screen.getByTestId('tablo-ozet').textContent).toMatch(/1\s*\/\s*2 satır/))
}

describe('IstemciFiltreliTablo bildirimi bayat kalmaz (D1 bulgu 1)', () => {
  it('a) filtreli tablonun yerine başka tablo çizilince son bildirim tüm tablo (null) ve tf boş', async () => {
    const b: Bildirim[] = []
    const tf: string[][] = []
    const { rerender } = render(<Tablo key="A" tablo="A" rows={VERI} b={b} tf={tf} />)
    await yuksegeSuz()
    expect(b.at(-1)?.rows?.map((r) => r.id)).toEqual(['b'])
    expect(tf.at(-1)?.length).toBe(1)
    rerender(<Tablo key="B" tablo="B" rows={VERI} b={b} tf={tf} />)
    await waitFor(() => expect(b.at(-1)?.rows).toBeNull())
    expect(b.at(-1)?.etiket).toEqual([])
    expect(tf.at(-1)).toEqual([])
  })

  it('b) tablo kaldırılınca son bildirim null + tf []', async () => {
    const b: Bildirim[] = []
    const tf: string[][] = []
    const { rerender } = render(<Tablo tablo="A" rows={VERI} b={b} tf={tf} />)
    await yuksegeSuz()
    expect(b.at(-1)?.rows).not.toBeNull()
    rerender(<div />)
    expect(b.at(-1)?.rows).toBeNull()
    expect(tf.at(-1)).toEqual([])
  })

  it('c) veri değişti, süzülen ve toplam sayısı aynı → yeni satırlar bildirilir', async () => {
    const b: Bildirim[] = []
    const tf: string[][] = []
    const { rerender } = render(<Tablo tablo="A" rows={VERI} b={b} tf={tf} />)
    await yuksegeSuz()
    const yeni: Kayit[] = [
      { id: 'x', derece: 'Düşük' },
      { id: 'y', derece: 'Yüksek' },
    ]
    const tfOnce = tf.length
    rerender(<Tablo tablo="A" rows={yeni} b={b} tf={tf} />)
    await waitFor(() => expect(b.at(-1)?.rows?.map((r) => r.id)).toEqual(['y']))
    // tf yalnız filtreye bağlı: satır değişimi tf'yi yeniden bildirmez (tf ile yeniden isteyen çağıranda döngü olmaz)
    expect(tf.length).toBe(tfOnce)
  })

  it('aynı satır nesneleri yeni dizide gelirse (sayfa her çizimde .filter) yeniden bildirim yok — döngü olmaz', async () => {
    const b: Bildirim[] = []
    const tf: string[][] = []
    const { rerender } = render(<Tablo tablo="A" rows={VERI} b={b} tf={tf} />)
    await yuksegeSuz()
    const n = b.length
    rerender(<Tablo tablo="A" rows={[...VERI]} b={b} tf={tf} />)
    rerender(<Tablo tablo="A" rows={VERI.slice()} b={b} tf={tf} />)
    expect(b.length).toBe(n)
  })

  it('çağıran satır nesnelerini her çizimde yeniden kursa da (aynı kimlikler) yeniden bildirim yok — döngü olmaz', async () => {
    const b: Bildirim[] = []
    const tf: string[][] = []
    const { rerender } = render(<Tablo tablo="A" rows={VERI} b={b} tf={tf} kimlik />)
    await yuksegeSuz()
    const n = b.length
    rerender(<Tablo tablo="A" rows={VERI.map((r) => ({ ...r }))} b={b} tf={tf} kimlik />)
    rerender(<Tablo tablo="A" rows={VERI.map((r) => ({ ...r }))} b={b} tf={tf} kimlik />)
    expect(b.length).toBe(n)
    // kimlik değişince (yeni veri) yeniden bildirilir
    rerender(<Tablo tablo="A" rows={[{ id: 'x', derece: 'Düşük' }, { id: 'y', derece: 'Yüksek' }]} b={b} tf={tf} kimlik />)
    await waitFor(() => expect(b.at(-1)?.rows?.map((r) => r.id)).toEqual(['y']))
  })
})
