/**
 * Tur 25A (Mesaj 19) — ızgarada eşleme: saf kurallar. Hücre denetimi alan TÜRÜNDEN (istemcide kural tablosu; ERP/şirkete
 * özel sabit yok), güven 3 kademe (başlıksız dosyada en çok 2), sütun işareti önceliği, "Açık" görünüm (eşli + şüpheli;
 * ardışık eşlenmeyenler şerit), zorunlu alan için aday sütun, yeniden eşlemede fark çipi. Veriler uydurmadır.
 */
import { describe, expect, it } from 'vitest'
import {
  acikGorunum,
  adaySutun,
  alanTuruCoz,
  farkCipi,
  guvenKademesi,
  hucreNedeni,
  sayiOkunur,
  sutunIsareti,
  tarihOkunur,
  turuCoz,
} from '../pages/iceriAktar/izgaraKurallari'

describe('hücre kural tablosu (alan türünden)', () => {
  it('tarih: ISO, gün.ay.yıl, Excel seri sayısı okunur; okunamayan ve yer tutucu işaretlenir; boş hücre hata değildir', () => {
    expect(tarihOkunur('2025-03-01')).toBe('2025-03-01')
    expect(tarihOkunur('2025-03-01 00:00:00')).toBe('2025-03-01')
    expect(tarihOkunur('01.03.2025')).toBe('2025-03-01')
    expect(tarihOkunur('1/3/2025')).toBe('2025-03-01')
    expect(tarihOkunur('45717')).not.toBeNull()
    expect(tarihOkunur('31.02.2025')).toBeNull()
    expect(tarihOkunur('yarın')).toBeNull()
    expect(hucreNedeni('tarih', 'abc', [])).toBe('tarih olarak okunamadı')
    expect(hucreNedeni('tarih', '', [])).toBeNull()
    // yer tutucu: sunucunun saptadığı değer (sabit yıl kodda yok) — biçimi farklı yazılsa da yakalanır
    expect(hucreNedeni('tarih', '01.01.1975', ['1975-01-01'])).toMatch(/boş tarih yerine/)
    expect(hucreNedeni('tarih', '01.01.1976', ['1975-01-01'])).toBeNull()
  })

  it('sayı: binlik/ondalık ayırıcı, eksi, birim ya da para birimi eki okunur; metin işaretlenir', () => {
    for (const v of ['12', '-3', '1.234,56', '1,234.56', '45,00 TL', 'USD 12', '12 Adet', '%18']) expect(sayiOkunur(v)).toBe(true)
    for (const v of ['abc', 'yok', '12-34-56', '1,2,3,4x']) expect(sayiOkunur(v)).toBe(false)
    expect(hucreNedeni('sayi', 'on iki', [])).toBe('sayı değil')
    expect(hucreNedeni('metin', 'her şey', [])).toBeNull()
  })

  it('alan türü: veri türü tablosundan (kind) okunur; yoksa sütunun çoğunluk türünden ve bunu söyler', () => {
    expect(turuCoz('date')).toBe('tarih')
    expect(turuCoz('number')).toBe('sayi')
    expect(turuCoz('text')).toBe('metin')
    expect(turuCoz('bilinmeyen')).toBeNull()
    expect(alanTuruCoz({ tur: 'tarih' }, null)).toEqual({ tur: 'tarih', kaynak: 'alan' })
    expect(alanTuruCoz({ tur: null }, { min: 1, max: 9, tarihAraligi: null })).toEqual({ tur: 'sayi', kaynak: 'sutun' })
    expect(alanTuruCoz({ tur: null }, { min: null, max: null, tarihAraligi: { min: '2025-01-01', max: '2025-02-01', yerTutucu: 0 } })).toEqual({ tur: 'tarih', kaynak: 'sutun' })
    expect(alanTuruCoz({ tur: null }, null)).toBeNull()
  })
})

describe('güven ve işaret', () => {
  it('güven 3 kademe; başlıksız dosyada en çok 2; kullanıcının onayı tam', () => {
    expect(guvenKademesi({ kaynak: 'oneri', kademe: 'KESIN', puan: 95, basliksiz: false })).toBe(3)
    expect(guvenKademesi({ kaynak: 'oneri', kademe: 'ONERI', puan: 70, basliksiz: false })).toBe(2)
    expect(guvenKademesi({ kaynak: 'oneri', kademe: null, puan: 30, basliksiz: false })).toBe(1)
    expect(guvenKademesi({ kaynak: 'oneri', kademe: 'KESIN', puan: 95, basliksiz: true })).toBe(2)
    expect(guvenKademesi({ kaynak: 'profil', kademe: null, puan: null, basliksiz: true })).toBe(2)
    expect(guvenKademesi({ kaynak: 'onay', kademe: null, puan: null, basliksiz: true })).toBe(3)
  })

  it('tek işaret, öncelik: hatalı hücre (kırmızı) > şüpheli > aynı başlık > dolu eşlenmedi > boş sütun > saklanır', () => {
    const t = { esli: true, hatali: 3, supheli: true, ayniBaslik: true, dolu: true, saklar: true, dikkat: false }
    expect(sutunIsareti(t)).toEqual({ ton: 'tehlike', metin: '3 hücre' })
    expect(sutunIsareti({ ...t, hatali: 0 })).toEqual({ ton: 'uyari', metin: 'şüpheli' })
    expect(sutunIsareti({ ...t, hatali: 0, supheli: false })).toEqual({ ton: 'uyari', metin: 'aynı başlık' })
    const e = { ...t, esli: false, hatali: 0, supheli: false, ayniBaslik: false }
    expect(sutunIsareti(e)).toEqual({ ton: 'notr', metin: 'saklanır' })
    expect(sutunIsareti({ ...e, dikkat: true })).toEqual({ ton: 'uyari', metin: 'dolu, eşlenmedi' })
    expect(sutunIsareti({ ...e, saklar: false })).toEqual({ ton: 'uyari', metin: 'dolu, eşlenmedi' })
    expect(sutunIsareti({ ...e, dolu: false })).toEqual({ ton: 'notr', metin: 'boş sütun' })
    expect(sutunIsareti({ ...t, hatali: 0, supheli: false, ayniBaslik: false })).toBeNull() // eşli + sakin: işaret yok
  })
})

describe('görünüm, aday, fark', () => {
  it('"Açık" görünüm: eşli + şüpheli sütunlar açık, ardışık eşlenmeyenler tek şerit', () => {
    const g = acikGorunum(8, (i) => [0, 3, 7].includes(i), (i) => i === 5)
    expect(g).toEqual([
      { tur: 'sutun', i: 0 },
      { tur: 'serit', sutunlar: [1, 2] },
      { tur: 'sutun', i: 3 },
      { tur: 'serit', sutunlar: [4] },
      { tur: 'sutun', i: 5 },
      { tur: 'serit', sutunlar: [6] },
      { tur: 'sutun', i: 7 },
    ])
  })

  it('eksik zorunlu alanın aday sütunu: motorun ilk adayı > önerisi > şüpheli adayı; kullanılan sütun atlanır', () => {
    const kul = { 0: 'order_no' } as Record<number, string>
    expect(adaySutun('order_date', kul, { adaylar: [{ sutun: 0 }, { sutun: 10 }] }, { order_date: 4 }, [])).toBe(10)
    expect(adaySutun('order_date', kul, null, { order_date: 4 }, [])).toBe(4)
    expect(adaySutun('order_date', kul, null, {}, [{ sutun: 6, alan: 'order_date' }])).toBe(6)
    expect(adaySutun('order_date', kul, null, { order_date: 0 }, [])).toBeNull()
  })

  it('fark çipi: önceki → şimdiki alan adı; değişmediyse yok', () => {
    const ad = (k: string) => ({ amount: 'Tutar', net: 'Net Tutar' })[k] ?? k
    expect(farkCipi({ 5: 'amount' }, { 5: 'net' }, 5, ad)).toBe('Tutar → Net Tutar')
    expect(farkCipi({ 5: 'amount' }, {}, 5, ad)).toBe('Tutar → eşleme yok')
    expect(farkCipi({}, { 5: 'net' }, 5, ad)).toBe('eşleme yok → Net Tutar')
    expect(farkCipi({ 5: 'amount' }, { 5: 'amount' }, 5, ad)).toBeNull()
  })
})

describe('paket örnekleri (Tur 25A · madde 8)', () => {
  it('türün tüm dosyalarından, başlık adıyla hizalı, dosya numaralı; sırayla dağıtılır; tek dosyada boş', async () => {
    const { paketOrnekleri } = await import('../pages/iceriAktar/izgaraKurallari')
    const a = { headers: ['No', 'Tutar'], rows: [['1', '10'], ['2', '20']] }
    const b = { headers: ['Tutar', 'No', 'Ek'], rows: [['30', '3']] }
    const s = paketOrnekleri(['No', 'Tutar'], [a, null, b])
    expect(s.map((x) => [x.lead, x.sira, ...x.degerler])).toEqual([
      ['1/3', 1, '1', '10'],
      ['3/3', 1, '3', '30'],
      ['1/3', 2, '2', '20'],
    ])
    expect(paketOrnekleri(['No'], [a])).toEqual([])
    expect(paketOrnekleri(['No', 'Tutar'], [a, b], 2)).toHaveLength(2)
  })
})
