// Rapor düzeltme (Ş3 + madde 8): değeri olmayan satır 0 değil "veri yok" basılır;
// dayanak satırı ölçü başına kaç kayıttan hesaplandığını ve teslim/tutarsız tarih sayaçlarını gösterir. Veriler uydurma.
import { describe, expect, it } from 'vitest'
import { tabloDuzeni } from '../pages/raporlar/RaporOlusturucuPage'
import { dayanakMetni, fmtOlcu, fmtVade, sonucOku, type Sonuc } from '../pages/raporlar/veri'
import { hucreMetni } from '../pages/raporlar/hazir'

function sonuc(satirlar: { tutar: number | null; n: number }[], toplam: { tutar: number | null; n: number }, olculer = ['harcama']): Sonuc {
  const s = sonucOku({
    taban: { key: 'tedarikci', title: 'Tedarikçi' },
    sutunlar: [{ key: 'tedarikci', title: 'Tedarikçi', tur: 'text' }],
    gruplar: [],
    olculer: olculer.map((k) => ({ key: k, title: k === 'harcama' ? 'Harcama (TRY, kur çevrimli)' : 'Ort. teslim süresi', additive: k === 'harcama', bicim: k === 'harcama' ? 'para' : 'gun' })),
    satirlar: satirlar.map((x, i) => ({ tur: 'satir', hucreler: { tedarikci: `Ted ${i}` }, degerler: { harcama: x.tutar }, n: { harcama: x.n }, kalem: 1 })),
    toplam: { degerler: { harcama: toplam.tutar }, n: { harcama: toplam.n }, kalem: satirlar.length, siparis: satirlar.length, satir: satirlar.length },
    para_birimleri: [],
    dayanak: { satir: satirlar.length, kalem: satirlar.length, siparis: satirlar.length, teslim_tarihi_yok: 4, teslim_negatif: 2, teslim_365_ustu: 1 },
  })
  if (!s) throw new Error('sonuç okunamadı')
  return s
}

describe('Ş3 baskıda veri yok', () => {
  it('Tur 78-p: sayfadaki her satır basılır; değeri olmayan satır "veri yok", 0 değil', () => {
    const dolu = Array.from({ length: 10 }, () => ({ tutar: 10, n: 1 }))
    const bos = Array.from({ length: 20 }, () => ({ tutar: null, n: 0 }))
    const { bloklar, basilan } = tabloDuzeni(sonuc([...dolu, ...bos], { tutar: 100, n: 10 }))
    expect(basilan).toBe(30)
    const satirlar = bloklar[0]?.rows ?? []
    expect(satirlar).toHaveLength(30)
    expect(satirlar[29]?.cells).toContain('veri yok')
    expect(satirlar[29]?.cells).not.toContain('0 TL')
  })
})

describe('madde 8: dayanak satırında n ve teslim sayaçları', () => {
  it('ölçü başına kaç kayıttan hesaplandığı yazılır', () => {
    expect(dayanakMetni(sonuc([{ tutar: 10, n: 3 }], { tutar: 10, n: 3 }))).toMatch(/sayıların dayanağı: Harcama \(TRY, kur çevrimli\) 3 kayıttan/)
  })
  it('teslim süresi seçiliyse teslim tarihi yok / tutarsız tarih / 365+ yazılır', () => {
    const m = dayanakMetni(sonuc([{ tutar: 10, n: 3 }], { tutar: 10, n: 3 }, ['harcama', 'teslim_suresi']))
    expect(m).toMatch(/4 teslim tarihi yok/)
    expect(m).toMatch(/2 tutarsız tarih/)
    expect(m).toMatch(/1 365 gün üstü/)
  })
})

// Tur 43 (KAPI): vade 0 gün = PEŞİN — tek biçimleyici; ortalama hesabı değişmez, boş "—"
describe('vade biçimi', () => {
  it('0 → Peşin, boş → —, 45 → 45', () => {
    expect(fmtVade(0)).toBe('Peşin')
    expect(fmtVade(null)).toBeNull()
    expect(fmtVade(45)).toBe('45')
    expect(hucreMetni(0, 'vade')).toBe('Peşin')
    expect(hucreMetni(null, 'vade')).toBe('—')
    expect(hucreMetni(45, 'vade')).toBe('45')
    expect(hucreMetni(0, 'num')).toBe('0,0')                 // yalnız vade sütunu peşin der
    expect(fmtOlcu(0, 'vade')).toBe('Peşin')
    expect(fmtOlcu(45, 'vade')).toBe('45 gün')
    expect(fmtOlcu(null, 'vade')).toBe('veri yok')
    expect(fmtOlcu(0, 'gun')).toBe('0,0 gün')                // teslim süresi 0 gün peşin değil
  })
})
