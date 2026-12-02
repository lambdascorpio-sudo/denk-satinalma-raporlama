import { describe, expect, it } from 'vitest'
import { gorunumTuru, katalogKolonu } from '../pages/satinalma/tabloFiltreBag'
import type { KatalogSutun } from '../ui'

const s = (anahtar: string, tur: KatalogSutun['tur']) =>
  ({ anahtar, ad: anahtar, grup: 'g', tur, varsayilanGorunur: true, filtrelenir: true, siralanir: true, veriYok: false }) as KatalogSutun

describe('Tur 56 · katalog kimlik/kod alanı ekranda kod (ortada)', () => {
  it('*_no / *_code / *_vkn metin → kod; ad ve diğer türler aynen', () => {
    expect(gorunumTuru(s('order_no', 'metin'))).toBe('kod')
    expect(gorunumTuru(s('product_code', 'metin'))).toBe('kod')
    expect(gorunumTuru(s('supplier_vkn', 'metin'))).toBe('kod')
    expect(gorunumTuru(s('supplier_name', 'metin'))).toBe('metin')
    expect(gorunumTuru(s('currency', 'durum'))).toBe('durum')
    expect(gorunumTuru(s('amount_no', 'sayi'))).toBe('sayi')
  })
  it('katalogKolonu türü buradan alır', () => {
    expect(katalogKolonu(s('order_no', 'metin')).tur).toBe('kod')
  })
})
