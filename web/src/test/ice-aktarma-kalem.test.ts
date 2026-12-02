/** İçeri Aktar sonucu: sipariş kalem yenileme özeti (Tur 6 importer-fix) okunur; sunucu vermezse null (0 uydurulmaz). */
import { describe, expect, it } from 'vitest'
import { parseSonuc } from '../pages/iceriAktar/veri'

describe('kalem yenileme özeti', () => {
  it('sipariş türünde üç sayı okunur', () => {
    const s = parseSonuc({ dry_run: true, items_replaced_orders: 3, items_deleted: 5, items_inserted: 4 })!
    expect(s.kalem).toEqual({ siparis: 3, silinen: 5, eklenen: 4, korunamadi: null })
  })
  it('17A: eşlenmemiş alanı korunamayan kalem, sayaç birimi ve tümünü yaz kapsamı okunur', () => {
    const s = parseSonuc({
      items_replaced_orders: 1, items_deleted: 2, items_inserted: 2, items_alan_korunamadi: 1, sayac_birimi: 'siparis',
      replace_kapsami: { birim: 'talep', firmalar: ['01'], kayit_silinen: 2, kalem_silinen: 3 },
    })!
    expect(s.kalem?.korunamadi).toBe(1)
    expect(s.sayacBirimi).toBe('siparis')
    expect(s.replaceKapsami).toEqual({ birim: 'talep', firmalar: ['01'], kayit: 2, kalem: 3 })
    expect(parseSonuc({ replace_kapsami: null })!.replaceKapsami).toBeNull()
  })
  it('sipariş dışı tür (null) ya da alan yoksa null', () => {
    expect(parseSonuc({ items_replaced_orders: null, items_deleted: null, items_inserted: null })!.kalem).toBeNull()
    expect(parseSonuc({ inserted: 1 })!.kalem).toBeNull()
  })
})
