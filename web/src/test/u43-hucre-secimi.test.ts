/**
 * U43 (karar 2026-10-07): hücre seçimi + kopyala + topla — saf mantık (aralık, sütun, TSV, toplam/ortalama, para birimi
 * karışık) ve hazır rapor Toplam satırı (toplanır / toplanmaz sütun, süzülen satır, birim karışık).
 */
import { describe, expect, it } from 'vitest'
import { aralikHucreleri, birlesim, ozetle, ozetMetni, sayiCoz, tsv, tsvDegeri, type Aralik } from '../ui/hucreHesap'
import { hazirOku, raporToplami, type HazirSutun } from '../pages/raporlar/hazir'

describe('sayiCoz — ekrandaki Türkçe biçimli metin → ham sayı + birim', () => {
  it('binlik nokta, ondalık virgül, para birimi', () => {
    expect(sayiCoz('1.234,56 ₺')).toEqual({ deger: 1234.56, birim: 'TRY' })
    expect(sayiCoz('1.234 TRY')).toEqual({ deger: 1234, birim: 'TRY' })
    expect(sayiCoz('12 TL')).toEqual({ deger: 12, birim: 'TRY' })
    expect(sayiCoz('$ 5,5')).toEqual({ deger: 5.5, birim: 'USD' })
    expect(sayiCoz('300 EUR')).toEqual({ deger: 300, birim: 'EUR' })
    expect(sayiCoz('2.241')).toEqual({ deger: 2241, birim: null })
    expect(sayiCoz('19,7')).toEqual({ deger: 19.7, birim: null })
  })
  it('yüzde (önde), eksi işareti, ölçek', () => {
    expect(sayiCoz('%12,5')).toEqual({ deger: 12.5, birim: '%' })
    expect(sayiCoz('−%3,1')).toEqual({ deger: -3.1, birim: '%' })
    expect(sayiCoz('−2,7')).toEqual({ deger: -2.7, birim: null })
    expect(sayiCoz('373,9 Mn')).toEqual({ deger: 373_900_000, birim: null })
    expect(sayiCoz('12,0 Bin TL')).toEqual({ deger: 12_000, birim: 'TRY' })
  })
  it('sayı olmayan metin null (tarih, kod, boş, —)', () => {
    for (const m of ['', '—', 'Acme A.Ş.', '07.10.2026', '2026-05', 'A-123', 'kur yok', '12:30']) expect(sayiCoz(m)).toBeNull()
  })
})

describe('aralık + birleşim', () => {
  it('dikdörtgen aralık, ters yönde sürükleme de aynı', () => {
    const a: Aralik = { capa: { r: 2, c: 1 }, uc: { r: 1, c: 0 } }
    expect(aralikHucreleri(a)).toEqual([
      { r: 1, c: 0 },
      { r: 1, c: 1 },
      { r: 2, c: 0 },
      { r: 2, c: 1 },
    ])
  })
  it('Ctrl ile eklenen aralıklar birleşir, çakışan hücre bir kez sayılır; olmayan hücre düşer', () => {
    const l = birlesim(
      [
        { capa: { r: 0, c: 0 }, uc: { r: 1, c: 0 } },
        { capa: { r: 1, c: 0 }, uc: { r: 1, c: 1 } },
      ],
      (h) => !(h.r === 1 && h.c === 1),
    )
    expect(l).toEqual([
      { r: 0, c: 0 },
      { r: 1, c: 0 },
    ])
  })
})

describe('ozetle — yalnız sayısal hücreler', () => {
  it('toplam, ortalama, sayı; metin hücresi sayılmaz', () => {
    const o = ozetle([{ metin: '1.000 TRY' }, { metin: '2.000 TRY' }, { metin: 'Acme' }])
    expect(o).toMatchObject({
      hucre: 3,
      sayi: 2,
      toplam: 3000,
      ortalama: 1500,
      birim: 'TRY',
      karisik: null,
    })
    expect(ozetMetni(o)).toBe('Seçili 3 hücre · Toplam 3.000 TL · Ortalama 1.500 TL · Sayı 2')
  })
  it('para birimi karışık → toplam yok', () => {
    const o = ozetle([{ metin: '10 USD' }, { metin: '5 EUR' }])
    expect(o.karisik).toBe('para birimi')
    expect(o.toplam).toBeNull()
    expect(ozetMetni(o)).toBe('Seçili 2 hücre · para birimi karışık · Sayı 2')
  })
  it('para + çıplak sayı (sipariş adedi) da karışık sayılır; birimsiz karışım "birim karışık"', () => {
    expect(ozetle([{ metin: '10 TRY' }, { metin: '3' }]).karisik).toBe('para birimi')
    expect(ozetle([{ metin: '3 adet' }, { metin: '%4' }]).karisik).toBe('birim')
  })
  it('ham değer (sanal ızgara verisi) metinden önce gelir; kayan nokta artığı yok', () => {
    const o = ozetle([
      { metin: '', ham: 0.1 },
      { metin: '', ham: 0.2 },
    ])
    expect(o.toplam).toBe(0.3)
    expect(ozetMetni(ozetle([]))).toBe('Seçili 0 hücre · Sayı 0')
  })
})

describe('TSV — Excel’e yapıştırılabilir', () => {
  it('sayılar ham (simgesiz, binliksiz, ondalık virgüllü), metin tek satır, — boş', () => {
    expect(tsvDegeri('1.234,56 ₺')).toBe('1234,56')
    expect(tsvDegeri('%12,5')).toBe('12,5')
    expect(tsvDegeri('—')).toBe('')
    expect(tsvDegeri('Acme\tA.Ş.\nİst')).toBe('Acme A.Ş. İst')
  })
  it('seçili hücrelerin kapsadığı satır/sütun; seçilmeyen konum boş', () => {
    const veri: Record<string, string> = {
      '0:0': 'A',
      '0:1': '1.000 TRY',
      '1:0': 'B',
      '1:1': '2.000 TRY',
    }
    const m = (h: { r: number; c: number }) => veri[`${h.r}:${h.c}`] ?? ''
    expect(tsv(aralikHucreleri({ capa: { r: 0, c: 0 }, uc: { r: 1, c: 1 } }), m)).toBe('A\t1000\nB\t2000')
    expect(
      tsv(
        [
          { r: 0, c: 0 },
          { r: 1, c: 1 },
        ],
        m,
      ),
    ).toBe('A\t\n\t2000')
  })
})

describe('raporToplami — hazır rapor Toplam satırı (sunucu işaretiyle, süzülen satırlardan)', () => {
  const sut = (anahtar: string, tur: string, ek: Partial<HazirSutun> = {}): HazirSutun => ({
    anahtar,
    baslik: anahtar,
    tur,
    toplanir: false,
    toplamAyrac: null,
    toplamKarisik: null,
    ...ek,
  })
  const sutunlar = [
    sut('ad', 'text'),
    sut('harcama', 'money', { toplanir: true }),
    sut('siparis', 'int', { toplanir: true }),
    sut('pay', 'pct'),
    sut('fiyat', 'num'),
    sut('miktar', 'num', {
      toplanir: true,
      toplamAyrac: 'birim',
      toplamKarisik: 'birim karışık',
    }),
    sut('birim', 'text'),
  ]
  const satirlar = [
    {
      ad: 'A',
      harcama: 1000.4,
      siparis: 2,
      pay: 40,
      fiyat: 3,
      miktar: 5,
      birim: 'kg',
    },
    {
      ad: 'B',
      harcama: 2000.3,
      siparis: 3,
      pay: 60,
      fiyat: 4,
      miktar: 7,
      birim: 'kg',
    },
  ]
  it('toplanır sütun toplanır; yüzde/fiyat "—"; metin boş; ilk sütun "Toplam"', () => {
    const t = raporToplami(sutunlar, satirlar)
    expect(t).toEqual({
      ad: 'Toplam',
      harcama: '3.001 TL',
      siparis: '5',
      pay: '—',
      fiyat: '—',
      miktar: '12,0 kg',
      birim: '',
    })
  })
  it('süzülen satırlar verilince toplam yalnız onlardan', () => {
    expect(raporToplami(sutunlar, satirlar.slice(1)).harcama).toBe('2.000 TL')
  })
  it('birim karışıksa toplanmaz', () => {
    const t = raporToplami(sutunlar, [satirlar[0]!, { ...satirlar[1]!, birim: 'adet' }])
    expect(t.miktar).toBe('birim karışık')
  })
  it('hiç sayı yoksa "—"', () => {
    expect(raporToplami(sutunlar, [{ ad: 'A', harcama: null }]).harcama).toBe('—')
  })
  it('hazirOku sunucu işaretini okur (eski sunucu: işaret yok → toplanmaz)', () => {
    const h = hazirOku({
      id: 'x',
      soru: 's',
      cevap: 'c',
      tablo: {
        sutunlar: [
          {
            anahtar: 'tutar',
            baslik: 'Tutar',
            tur: 'money',
            toplanir: true,
            toplam_ayrac: 'pb',
            toplam_karisik: 'para birimi karışık',
          },
          { anahtar: 'eski', baslik: 'Eski', tur: 'money' },
        ],
        satirlar: [],
      },
      dayanak: {},
      sayilar: [],
    })
    expect(h?.tablo?.sutunlar[0]).toMatchObject({
      toplanir: true,
      toplamAyrac: 'pb',
      toplamKarisik: 'para birimi karışık',
    })
    expect(h?.tablo?.sutunlar[1]).toMatchObject({
      toplanir: false,
      toplamAyrac: null,
    })
  })
})

// Tur 43 W43 (DENETIM kararı 4, şüphe "kuruş")
describe('W43 — Peşin = 0 ve para birimi ayraçlı Toplam 2 ondalık', () => {
  it('sayiCoz("Peşin") = 0 (birimsiz vade günüyle aynı sınıf); şerit ortalamasına girer', () => {
    expect(sayiCoz('Peşin')).toEqual({ deger: 0, birim: null })
    expect(sayiCoz('peşin')).toEqual({ deger: 0, birim: null })
    const o = ozetle([{ metin: 'Peşin' }, { metin: '30' }, { metin: '—' }])
    expect(o).toMatchObject({ hucre: 3, sayi: 2, toplam: 30, ortalama: 15 })
    expect(tsvDegeri('Peşin')).toBe('0')
  })
  it('para birimi ayraçlı para sütunu Toplam 2 ondalık (Excel #,##0.00 ile aynı)', () => {
    const s: HazirSutun[] = [
      { anahtar: 'ad', baslik: 'ad', tur: 'text', toplanir: false, toplamAyrac: null, toplamKarisik: null },
      { anahtar: 'tutar', baslik: 'tutar', tur: 'money', toplanir: true, toplamAyrac: 'para', toplamKarisik: 'para birimi karışık' },
      { anahtar: 'para', baslik: 'para', tur: 'text', toplanir: false, toplamAyrac: null, toplamKarisik: null },
    ]
    expect(raporToplami(s, [{ ad: 'A', tutar: 1000.25, para: 'USD' }, { ad: 'B', tutar: 0.5, para: 'USD' }]).tutar).toBe('1.000,75 USD')
    expect(raporToplami(s, [{ ad: 'A', tutar: 7, para: 'EUR' }]).tutar).toBe('7,00 EUR')
  })
})
