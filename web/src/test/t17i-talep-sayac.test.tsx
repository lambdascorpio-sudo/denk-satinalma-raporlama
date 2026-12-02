/** 17I — talep sayacı tekil talep (sipariş sayacıyla aynı sınıf): parse + ekran metni. Veri UYDURMA. */
import { describe, expect, it } from 'vitest'
import { parseSonuc } from '../pages/iceriAktar/veri'

describe('17I talep sayacı', () => {
  it('talep birimi ve talep kalem sayısı okunur; sipariş dışı türde null', () => {
    const s = parseSonuc({ inserted: 3, updated: 0, sayac_birimi: 'talep', req_items_inserted: 7, req_items_deleted: 0 })!
    expect(s.sayacBirimi).toBe('talep')
    expect(s.talepKalem).toEqual({ eklenen: 7, silinen: 0 })
    expect(parseSonuc({ inserted: 1 })!.talepKalem).toBeNull()
    expect(parseSonuc({ inserted: 1 })!.sayacBirimi).toBeNull()
  })
})
