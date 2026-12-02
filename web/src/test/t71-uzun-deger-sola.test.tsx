import { describe, expect, it } from 'vitest'
import { turluKolon, uzunDegerSola } from '../ui/DataTable'
import { uzunDurumSutunlari } from '../ui/GroupTable'

/** Tur 71 (karar: "firma isimleri ortalı, sola yasla"): `durum` türü ortalı; değer ad uzunluğundaysa sola yaslanır. */
type R = { v: string }
const kolon = (align?: 'start' | 'end' | 'center') => ({ key: 'k', header: 'K', tur: 'durum' as const, text: (r: R) => r.v, ...(align ? { align } : {}) })
const hiza = (rows: R[], align?: 'start' | 'end' | 'center') => {
  const ham = kolon(align)
  return uzunDegerSola(turluKolon(ham), ham, rows).align
}

describe('uzunDegerSola', () => {
  it('kısa değer (TL, AD, teslim bekliyor) ortada kalır', () => {
    expect(hiza([{ v: 'TL' }, { v: 'teslim bekliyor' }])).toBe('center')
  })
  it('firma adı gibi uzun değer → sola', () => {
    expect(hiza([{ v: 'TL' }, { v: 'UYDR HOLDİNG A.Ş.' }])).toBe('start')
  })
  it('açık hiza verilmiş sütuna dokunulmaz', () => {
    expect(hiza([{ v: 'UYDR HOLDİNG A.Ş.' }], 'center')).toBe('center')
  })
  it('durum dışı tür değişmez', () => {
    const ham: { key: string; header: string; tur: 'kod'; text: (r: R) => string; align?: 'start' | 'end' | 'center' } = { key: 'k', header: 'K', tur: 'kod', text: (r) => r.v }
    expect(uzunDegerSola(turluKolon(ham), ham, [{ v: 'TM.TGL.23.01.018.X' }]).align).toBe('center')
  })
})

describe('GroupTable uzunDurumSutunlari', () => {
  const blok = (v: string[]) => [{ key: 'b', rows: v.map((x, i) => ({ key: String(i), cells: ['A', <span key="s">{x}</span>] })) }]
  it('uzun durum değeri (Bulgu adı) → sola; kısa kalır', () => {
    expect([...uzunDurumSutunlari(blok(['Tek kaynak riski', 'X']), ['metin', 'durum'])]).toEqual([1])
    expect([...uzunDurumSutunlari(blok(['0–50 bin', 'OK']), ['metin', 'durum'])]).toEqual([])
  })
  it('açık hiza verilmiş sütun aday değil', () => {
    expect([...uzunDurumSutunlari(blok(['Tek kaynak riski']), ['metin', 'durum'], [undefined as never, 'center'])]).toEqual([])
  })
})
