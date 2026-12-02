/**
 * Tur 90-C (KAPI): küçük birim fiyat "0,0" görünmez. |x| ≥ 1 → 2 ondalık · 0 < |x| < 1 → en az 3 anlamlı basamak,
 * en çok 6 ondalık · 0 → "0". Yan yana ayırt etme (neededDigits, en çok 4) korunur. Değerler UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { anlamliBasamak, fmtAnlamli } from '../ui'
import { hazirOku, hucreMetni } from '../pages/raporlar/hazir'
import { fmtOlcu } from '../pages/raporlar/veri'
import { fmtFiyat } from '../pages/urunler/sutunlar'
import { priceText } from '../pages/TekliflerPage'
import { fiyat as urunFiyat } from '../drawer/UrunFiyat'
import { fiyatMetni as karsilastirmaFiyat } from '../drawer/teklifKarsilastirmaVeri'

describe('fmtAnlamli tablosu', () => {
  it.each([
    [0.000321, '0,000321'],
    [0.0000321, '0,000032'],
    [0.2345, '0,235'],
    [0.01, '0,0100'],
    [0.999, '0,999'],
    [4.1, '4,10'],
    [1234.5, '1.234,50'],
    [0, '0'],
    [-0.000321, '-0,000321'],
    [1e-8, '< 0,000001'],
  ] as const)('%s → %s', (v, metin) => {
    expect(fmtAnlamli(v)).toBe(metin)
  })

  it('sayı olmayan → null', () => {
    expect(fmtAnlamli(null)).toBeNull()
    expect(fmtAnlamli(undefined)).toBeNull()
    expect(fmtAnlamli(Number.NaN)).toBeNull()
  })

  it('ondalık sayısı', () => {
    expect([0.000321, 0.2345, 0.01, 4.1, 0, 0.0000321].map(anlamliBasamak)).toEqual([6, 3, 4, 2, 0, 6])
  })

  it('yan yana ayırt etme korunur (en az ondalık), en çok 6', () => {
    expect(fmtAnlamli(4.6012, 3)).toBe('4,601')
    expect(fmtAnlamli(0.000321, 4)).toBe('0,000321')
    expect(fmtAnlamli(0.000321, 9)).toBe('0,000321')
    expect(priceText(4.6012, [4.6034])).toBe('4,601')
    expect(priceText(4.6, [4.63])).toBe('4,60')
    expect(priceText(0.000321, [0.000345])).toBe('0,000321')
  })
})

describe('hazır rapor: fiyat sütunu', () => {
  const h = hazirOku({
    id: 'ornek',
    tablo: {
      sutunlar: [
        { anahtar: 'ad', baslik: 'Ad', tur: 'text' },
        { anahtar: 'ort', baslik: 'Ort. birim fiyat', tur: 'fiyat' },
      ],
      satirlar: [
        { ad: 'A', ort: 0.000321 },
        { ad: 'B', ort: 12.5 },
        { ad: 'C', ort: null },
      ],
    },
  })
  it('0,000321 görünür ("0,0" değil); eksik değer "—"', () => {
    const c = h!.tablo!.sutunlar[1]!
    expect(c.tur).toBe('fiyat')
    expect(h!.tablo!.satirlar.map((r) => hucreMetni(r[c.anahtar], c.tur))).toEqual(['0,000321', '12,50', '—'])
  })
  it('Rapor oluşturucu ölçüsü (birim_fiyat) aynı biçimde', () => {
    expect(fmtOlcu(0.000321, 'birim_fiyat')).toContain('0,000321')
  })
})

describe('ekranlar ve çekmeceler: küçük fiyat', () => {
  it('Ürünler sütunu', () => {
    expect(fmtFiyat(0.000321)).toBe('0,000321')
    expect(fmtFiyat(17.5)).toBe('17,50')
  })
  it('Ürün çekmecesi fiyat geçmişi', () => {
    expect(urunFiyat(0.000321)).toBe('0,000321')
    expect(urunFiyat(0)).toBe('0')
    expect(urunFiyat(null)).toBeNull()
  })
  it('teklif karşılaştırma çekmecesi', () => {
    expect(karsilastirmaFiyat(0.000321)).toBe('0,000321')
    expect(karsilastirmaFiyat(0.4543)).toBe('0,454')
    expect(karsilastirmaFiyat(17.5)).toBe('17,50')
  })
})

describe('ui katmanı: eklenen biçim işlevleri iş alanı kelimesi içermez', () => {
  it('format.ts anlamlı basamak bloğu', () => {
    const src = readFileSync(resolve(__dirname, '../ui/format.ts'), 'utf8')
    const bas = src.indexOf('export const ANLAMLI_EN_COK')
    const son = src.indexOf('\n}', src.indexOf('export function fmtAnlamli'))
    expect(bas).toBeGreaterThan(-1)
    expect(son).toBeGreaterThan(bas)
    expect(src.slice(bas - 200, son).match(/sipariş|tedarikçi|teklif|ürün|fatura|kalem|firma|satınalma|fiyat/i)).toBeNull()
  })
})

describe('Tur 90-D: kur sütunu 2–4 ondalık (sunucu kur_metni, Excel #,##0.00## ile aynı)', () => {
  it('kur türü 1 ondalığa yuvarlanmaz', () => {
    expect(hucreMetni(49.8712, 'kur')).toBe('49,8712')
    expect(hucreMetni(50, 'kur')).toBe('50,00')
    expect(hucreMetni(49.87, 'kur')).toBe('49,87')
    expect(hucreMetni(null, 'kur')).toBe('—')
  })
})
