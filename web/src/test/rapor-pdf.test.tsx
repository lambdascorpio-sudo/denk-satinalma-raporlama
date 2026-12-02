// Tur 78-p rapor PDF kuralları. Tam sayfa kanıtı gerçek PDF'tir (bu dosya yalnız kuralı kilitler). Veriler uydurma.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { tabloDuzeni } from '../pages/raporlar/RaporOlusturucuPage'
import { baskiDayanakSatiri, type HazirDayanak } from '../pages/raporlar/hazir'
import { baskiSatirNotu, sonucOku, type Sonuc } from '../pages/raporlar/veri'
import { indirmeEkiSorgusu } from '../pages/satinalma/tabloFiltreBag'
import { GroupTable } from '../ui/GroupTable'

const css = readFileSync(resolve(__dirname, '../ui/print.css'), 'utf8').replace(/\r\n/g, '\n')
const baski = css.slice(css.indexOf('@media print'))
const hazirKaynak = readFileSync(resolve(__dirname, '../pages/raporlar/HazirRaporPage.tsx'), 'utf8').replace(/\r\n/g, '\n')
const kurucuKaynak = readFileSync(resolve(__dirname, '../pages/raporlar/RaporOlusturucuPage.tsx'), 'utf8').replace(/\r\n/g, '\n')

function liste(n: number, toplam: number): Sonuc {
  const s = sonucOku({
    taban: { key: 'tedarikci', title: 'Tedarikçi' },
    sutunlar: [{ key: 'tedarikci', title: 'Tedarikçi', tur: 'text' }],
    gruplar: [],
    olculer: [{ key: 'harcama', title: 'Harcama', additive: true, bicim: 'para' }],
    satirlar: Array.from({ length: n }, (_, i) => ({ tur: 'satir', hucreler: { tedarikci: `T${i}` }, degerler: { harcama: 10 }, n: { harcama: 1 }, kalem: 1 })),
    toplam: { degerler: { harcama: toplam * 10 }, n: { harcama: toplam }, kalem: toplam, siparis: toplam, satir: toplam },
    para_birimleri: [],
    dayanak: { satir: toplam, kalem: toplam, siparis: toplam },
  })
  if (!s) throw new Error('sonuç okunamadı')
  return s
}
const dayanak = { kayit: 120, kurYok: null, veriYok: [], kapsamNotu: null, notlar: [], uygulanmayan: [] } as unknown as HazirDayanak

describe('PDF ekrandaki sayfayı basar', () => {
  it('Kendin kur: sayfadaki 50 satırın hepsi basılır, yalnız ekran satırı ve "+N satır daha" yok', () => {
    const { bloklar, basilan } = tabloDuzeni(liste(50, 500))
    const satirlar = bloklar.flatMap((b) => b.rows)
    expect(basilan).toBe(50)
    expect(satirlar).toHaveLength(50)
    expect(satirlar.filter((r) => r.only)).toEqual([])
    expect(satirlar.map((r) => String(r.cells[0])).join(' ')).not.toMatch(/satır daha/)
  })
  it('dayanak "ilk N / M" doğru kalır; ikinci sayfada aralık, tümü basıldıysa yazılmaz', () => {
    expect(baskiSatirNotu(50, 500, 0)).toBe('ilk 50 / 500 satır')
    expect(baskiSatirNotu(50, 500, 50)).toBe('51–100 / 500 satır')
    expect(baskiSatirNotu(500, 500, 0)).toBeNull()
  })
})

describe('tek satır dayanak', () => {
  it('kaç kayıttan ve ek parçalar tek metinde; boş parça yazılmaz', () => {
    const m = baskiDayanakSatiri(dayanak, ['ilk 50 / 500 satır', null, 'basılmayan sütun: PB'])
    expect(m).toMatch(/^120 kayıttan · ilk 50 \/ 500 satır · basılmayan sütun: PB/)
    expect(m.split('\n')).toHaveLength(1)
  })
  it('ekrandaki Dayanak bloğu baskıda gizli, yerine yalnız baskıda tek satır', () => {
    expect(hazirKaynak).toMatch(/<footer className="dui-noprint dui-dayanak"/)
    expect(hazirKaynak).toMatch(/className="dui-printonly dui-baski-dayanak" data-testid="rapor-baski-dayanak"/)
    expect(kurucuKaynak).toMatch(/className="dui-printonly dui-baski-dayanak" data-testid="rapor-baski-dayanak"/)
    expect(baski).toMatch(/\.dui-noprint,/)
  })
  it('tablo sayfayı doldursa da dayanak ayrı sayfaya düşmez: tablo altında yer ayrılır', () => {
    expect(baski).toMatch(/\.dui-gtable tfoot::after\s*{[^}]*display:\s*table-row;[^}]*height:\s*20px/)
    expect(baski).toMatch(/\.dui-baski-dayanak\s*{[^}]*margin:\s*-24px 0 0/)
  })
})

describe('sütun seçimi baskıya yansır', () => {
  it('baskıda tablet kısıtı uygulanmaz, seçimde olmayan sütun basılmaz ve dayanakta adıyla yazılır', () => {
    expect(hazirKaynak).toMatch(/tablet && !gizliGoster && !baski \? tabletSutunlari\(aday, t\.siraliSutun, pbKorunan\) : null/)
    // Tur 88-C3: tablet önceliği (az önemli önce gizlenir) yalnız ekranda — baskı geniş ekranın önceliğini kullanır
    expect(hazirKaynak).toMatch(/tablet: tablet && !baski/)
    expect(hazirKaynak).toMatch(/basılmayan sütun: \$\{aday\.filter\(\(c\) => gizli\.has\(c\.anahtar\)\)/)
  })
  it('Excel indirme adresi seçili sütunları taşır', () => {
    expect(indirmeEkiSorgusu({ sutunlar: 'a,b' })).toEqual({ sutunlar: 'a,b' })
    expect(indirmeEkiSorgusu({})).toEqual({})
  })
})

describe('baskı yazı ve kesik kuralı', () => {
  it('Tur 88-P: baskıda ölçek yok; tablo yazısı gerçek pt, gövde 9 pt, en küçük 7,5 pt', () => {
    const boyutlar = [...baski.matchAll(/\.dui-yogunluk \.dui-gtable[^{]*{\s*font-size:\s*([\d.]+)pt/g)].map((m) => Number(m[1]))
    expect(boyutlar.length).toBeGreaterThanOrEqual(4)
    expect(boyutlar[0]).toBe(9)
    for (const b of boyutlar) expect(b).toBeGreaterThanOrEqual(7.5)
    expect(baski).not.toMatch(/zoom\s*:|scale\(/)
  })
  it('sütun sayısı kademesi: 12 / 16 / 24 sütunda sınıf değişir', () => {
    const kademe = (n: number) => {
      const head = Array.from({ length: n }, (_, i) => `S${i}`)
      const { container } = render(<GroupTable label="t" head={head} blocks={[{ key: 'b', rows: [{ key: 'r', cells: head.map(() => '1') }] }]} />)
      return container.querySelector('table')?.className ?? ''
    }
    expect(kademe(11)).not.toMatch(/--sik|--cok-sik|--en-sik/)
    expect(kademe(12)).toMatch(/dui-gtable--sik/)
    expect(kademe(16)).toMatch(/dui-gtable--cok-sik/)
    expect(kademe(24)).toMatch(/dui-gtable--en-sik/)
  })
  it('ekranın üç nokta ve genişlik tavanı kâğıda geçmez; sihirbaz çerçevesi ve bilgi düğmesi basılmaz', () => {
    expect(baski).toMatch(/\.dui-gtable \.dui-gtable__ad,\s*\.dui-gtable \.dui-gtable__not\s*{[^}]*max-width:\s*none !important;[^}]*-webkit-line-clamp:\s*none !important/)
    for (const s of ['.dui-bilgi__btn', '.dui-wiz-sentence', '.dui-wiz__soru']) expect(baski).toContain(`${s},`)
  })
})
