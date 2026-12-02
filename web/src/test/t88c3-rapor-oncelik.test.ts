// Tur 88-C3: rapor ekranlarında kalan dar işler — (1) tablette asıl sütun gizlenmez (dönem özeti 768 gerilemesi),
// (3) kısa başlıkta sıralama ölçüsü ikinci kez yazılmaz, kısaltma ("TRY") büyük harf kalır.
import { describe, expect, it } from 'vitest'
import { asilSutunMu, azOnemliMi, raporSutunTuru, sutunOnceligi, tabletSutunlari } from '../pages/raporlar/HazirRaporPage'
import { tanimCumlesi, tanimKisaBasligi, type HazirSutun } from '../pages/raporlar/hazir'
import type { Katalog, Tanim } from '../pages/raporlar/veri'
import { sutunGenislikleri, type GenislikSutunu } from '../ui/sutunTurleri'

const S = (anahtar: string, tur: string, ek: Partial<HazirSutun> = {}): HazirSutun => ({
  anahtar,
  baslik: anahtar,
  tur,
  toplanir: false,
  toplamAyrac: null,
  toplamKarisik: null,
  ...ek,
})

// dönem özeti tablosunun sütun dizisi (sunucu `hazir_raporlar.py` donem-ozeti tablosu, sıra korunur)
const DONEM: HazirSutun[] = [
  S('urun', 'text'),
  S('kod', 'text', { sutunTuru: 'kod' }),
  S('miktar', 'num'),
  S('birim', 'text', { sutunTuru: 'kod' }),
  S('para_birimi', 'text', { sutunTuru: 'kod' }),
  S('ort_fiyat', 'num'),
  S('bizim_vade', 'vade'),
  S('kiyas_fiyat', 'num', { dikkatUst: 'diger_fiyat' }),
  S('diger_fiyat', 'num'),
  S('tasarruf', 'money'),
  S('kiyas_vade', 'vade'),
  S('teklif_vade', 'vade'),
  S('teklifli', 'int'),
  S('harcama', 'money'),
  S('siparis', 'int'),
  S('kalem', 'int'),
  S('olasi', 'int'),
  S('onceki', 'int'),
  S('not', 'text', { sutunTuru: 'not' }),
]
// 768 ekranda ölçülene yakın ideal genişlikler (px)
const IDEAL: Record<string, number> = {
  urun: 260, kod: 120, miktar: 96, birim: 64, para_birimi: 56, ort_fiyat: 96, bizim_vade: 72, kiyas_fiyat: 84, diger_fiyat: 84,
  tasarruf: 124, kiyas_vade: 72, teklif_vade: 72, teklifli: 84, harcama: 132, siparis: 72, kalem: 64, olasi: 84, onceki: 84, not: 320,
}
const ASIL = ['urun', 'kiyas_fiyat', 'diger_fiyat', 'tasarruf', 'harcama']
const PB = new Set(['para_birimi'])

describe('Tur 88-C3: raporun asıl sütunu dar ekranda gizlenmez', () => {
  it('asıl = sıralandığı sütun + cevabın ölçüsü (tasarruf / fark); az önemli = kod, birim, vade, sayım, not', () => {
    expect(asilSutunMu(S('harcama', 'money'), 'harcama')).toBe(true)
    expect(asilSutunMu(S('tasarruf', 'money'), 'harcama')).toBe(true)
    expect(asilSutunMu(S('fiyat_fark', 'num'), null)).toBe(true)
    expect(asilSutunMu(S('miktar', 'num'), 'harcama')).toBe(false)
    for (const k of ['kod', 'birim', 'bizim_vade', 'teklifli', 'siparis', 'not']) expect(azOnemliMi(DONEM.find((c) => c.anahtar === k)!), k).toBe(true)
    for (const k of ['urun', 'miktar', 'ort_fiyat', 'tasarruf', 'harcama']) expect(azOnemliMi(DONEM.find((c) => c.anahtar === k)!), k).toBe(false)
  })

  it('tablet sütun tavanı (9): Ürün, Bizim, Diğer, Tasarruf TL, Harcama TL ve TL dışı para birimi seçilir; az önemliler düşer', () => {
    const { kalan, gizli } = tabletSutunlari(DONEM, 'harcama', PB)
    const k = kalan.map((c) => c.anahtar)
    expect(k).toHaveLength(9)
    for (const a of [...ASIL, 'para_birimi']) expect(k).toContain(a)
    for (const a of ['kod', 'birim', 'bizim_vade', 'siparis', 'kalem']) expect(gizli.map((c) => c.anahtar)).toContain(a)
  })

  it('768 genişlik ölçüsü: yer önce Not ve sayılardan açılır, asıl sütunlar ve para birimi görünür kalır', () => {
    const { kalan } = tabletSutunlari(DONEM, 'harcama', PB)
    const olcu: GenislikSutunu[] = kalan.map((c) => ({
      anahtar: c.anahtar,
      tur: raporSutunTuru(c),
      ideal: IDEAL[c.anahtar] ?? 0,
      ...sutunOnceligi(c, DONEM, { sirali: 'harcama', korunan: PB, tablet: true, notVar: true, uzunNot: c.anahtar === 'not' }),
    }))
    const sonuc = sutunGenislikleri(olcu, 680, 2200, { gizle: true })
    for (const a of [...ASIL, 'para_birimi']) expect(sonuc.gizli, a).not.toContain(a)
    expect(sonuc.gizli).toContain('not')
    expect(sonuc.kaydir).toBe(false)
  })

  it('masaüstü kuralı korunur: uzun Not ve kıyas çifti ölçüde gizlenmez; asıl sütun da gizlenmez', () => {
    const o = (k: string) => sutunOnceligi(DONEM.find((c) => c.anahtar === k)!, DONEM, { sirali: 'harcama', korunan: new Set(), tablet: false, notVar: true, uzunNot: k === 'not' })
    expect(o('not').gizleme).toBe(Infinity)
    expect(o('kiyas_fiyat').gizleme).toBe(Infinity)
    expect(o('harcama').gizleme).toBe(Infinity)
    expect(o('tasarruf').gizleme).toBe(Infinity)
    expect(o('kod').gizleme).toBeUndefined()
  })
})

describe('Tur 88-C3: kısa başlıkta sıralama ölçüsü bir kez yazılır', () => {
  const k = {
    tabanlar: [{ key: 'tedarikci', title: 'Tedarikçi' }],
    boyutlar: [{ key: 'firma', title: 'Firma' }],
    olculer: [
      { key: 'harcama', title: 'Harcama (TRY, kur çevrimli)' },
      { key: 'siparis', title: 'Sipariş sayısı' },
    ],
    teklif: null,
    talep: null,
    yetkiNotu: null,
    gorunmeyen: [],
  } as unknown as Katalog
  const t = (ek: Partial<Tanim> = {}): Tanim =>
    ({ taban: 'tedarikci', gruplar: [], olculer: ['harcama', 'siparis'], siralama: { alan: 'olcu:harcama', yon: 'azalan' }, pivot: null, karsilastirma: null, ...ek }) as Tanim

  it('sıralama ölçüsü = başlıktaki ölçü → ad bir kez, yalnız yön; "TRY" büyük harf kalır', () => {
    const b = tanimKisaBasligi(t(), k)
    expect(b).toBe('Tedarikçi başına · harcama (TRY, kur çevrimli) ve 1 ölçü · büyükten küçüğe')
    expect(b.match(/harcama/gi)).toHaveLength(1)
    expect(b).toContain('TRY')
    expect(b).not.toContain('try')
  })

  it('tek ölçü cümlede de bir kez; başka ölçüyle sıralanınca o ölçünün adı + yön', () => {
    expect(tanimCumlesi(t({ olculer: ['harcama'] }), k)).toBe('harcama (TRY, kur çevrimli) — tedarikçi başına, büyükten küçüğe')
    expect(tanimKisaBasligi(t({ siralama: { alan: 'olcu:siparis', yon: 'artan' } }), k)).toBe(
      'Tedarikçi başına · harcama (TRY, kur çevrimli) ve 1 ölçü · sipariş sayısı küçükten büyüğe',
    )
    expect(tanimKisaBasligi(t({ siralama: { alan: 'firma', yon: 'azalan' } }), k)).toMatch(/· firma büyükten küçüğe$/)
  })
})
