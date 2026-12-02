/** Tur 12 T12D — yeni sunucu alanları ekranda · yol haritası hesap_yok · telefon Özet tek tanım · grafik etiket çakışması.
 *  Tüm veri UYDURMADIR. */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { render } from '@testing-library/react'
import { bakiyeNotu, ilkUcArtiN, parseOrderDetail, parseSupplierDetail } from '../pages/satinalma/veri'
import { parseSonuc } from '../pages/iceriAktar/veri'
import { parseKatalog } from '../pages/satinalma/katalog'
import { buildGenisSentence } from '../pages/GenisAnalizlerPage'
import { BarTrend, degerEtiketAdimi, gorunenDegerEtiketleri } from '../ui/Charts'

describe('T12D 1a · tedarikçi cari bakiyesi kısmi', () => {
  const det = (balance: unknown) => parseSupplierDetail({ supplier: { id: 7, name: 'Uyd Ted' }, balance })!.bakiye
  it('cari satırı yoksa bakiye yok; eksik satır varsa kısmi; tümü boşsa veri yok', () => {
    expect(det(null)).toBeNull()
    expect(det({ balance_tl: null, cari_satir: 0, bakiye_eksik_satir: 0 })).toBeNull()
    const tam = det({ balance_tl: 300, cari_satir: 2, bakiye_eksik_satir: 0 })
    expect(tam).toEqual({ tl: 300, satir: 2, eksik: 0 })
    expect(bakiyeNotu(tam)).toBeNull()
    expect(bakiyeNotu(det({ balance_tl: 100, cari_satir: 2, bakiye_eksik_satir: 1 }))).toBe('kısmi · 1 cari satırı boş')
    const bos = det({ balance_tl: null, cari_satir: 2, bakiye_eksik_satir: 2 })
    expect(bos!.tl).toBeNull()                                            // 0 uydurulmaz
    expect(bakiyeNotu(bos)).toBe('veri yok · 2 cari satırının tümü boş')
  })
})

describe('T12D 1b · sipariş talep no\'ları', () => {
  it('tümü okunur; çoksa ilk 3 + "+N"', () => {
    const o = parseOrderDetail({ order: { id: 3, talep_nolari: ['T-1', 'T-2', '', 'T-3', 'T-4', 'T-5', 9] } })!
    expect(o.talepNolari).toEqual(['T-1', 'T-2', 'T-3', 'T-4', 'T-5'])  // boş/sayı olmayan atlanır
    expect(ilkUcArtiN(o.talepNolari)).toBe('T-1, T-2, T-3 +2')
    expect(ilkUcArtiN(['T-1', 'T-2'])).toBe('T-1, T-2')
    expect(ilkUcArtiN([])).toBeNull()
    expect(parseOrderDetail({ order: { id: 4 } })!.talepNolari).toEqual([])
  })
})

describe('T12D 1c · içe aktarma sonuç özeti', () => {
  it('teklif birleştirme ve tedarikçi doldurma/çatışma okunur; anahtar yoksa null', () => {
    const s = parseSonuc({ quote_groups_replaced: 2, quotes_deleted: 5, quotes_inserted: 4, tedarikci_doldurulan: 3, tedarikci_catisma: 1 })!
    expect(s.teklif).toEqual({ grup: 2, silinen: 5, eklenen: 4, korunamadi: null, aynen: 0 })
    // T12F: eşlenmemiş alanı eski satırdan korunamayan teklif satırı sayısı
    expect(parseSonuc({ quote_groups_replaced: 1, quotes_deleted: 1, quotes_inserted: 2, quotes_alan_korunamadi: 1 })!.teklif?.korunamadi).toBe(1)
    expect(s.tedarikci).toEqual({ doldurulan: 3, catisma: 1 })
    const y = parseSonuc({ total: 1 })!
    expect(y.teklif).toBeNull()
    expect(y.tedarikci).toBeNull()
  })
  it('sonuç adımı çatışmayı uyarı olarak söyler', () => {
    const src = readFileSync(resolve(__dirname, '../pages/IceriAktarPage.tsx'), 'utf8')
    expect(src).toContain('Dolu VKN/kod üzerine yazılmadı: ${fmtInt(s.tedarikci.catisma)}')
    expect(src).toMatch(/s\.tedarikci\.catisma > 0 && \(\s*<NoticeCard kind="kismi"/)
  })
})

describe('T12D 4 · yol haritası hesap_yok ayrı sayılır', () => {
  it('hesabı yazılmamış analiz "eklenirse açılır" cümlesine girmez, ayrı söylenir', () => {
    const k = parseKatalog({
      sutunlar: [{ key: 'a', label: 'A', durum: 'yok', analiz: 2, ekran: 1, ekranlar: ['X'], oncelik: 1 }],
      eksik_sutunlar: ['a'],
      ozet: { toplam: 10, acik: 5, kismi: 0, kilitli: 5, eksik_sutun: 1, acilacak_analiz: 2, hesap_yok: 3, sonraki: 'a' },
    })!
    expect(k.ozet.hesapYok).toBe(3)
    const c = buildGenisSentence(k).map((p) => (typeof p === 'string' ? p : p.text)).join('')
    expect(c).toContain('1 sütun eklenirse 2 yeni analiz açılır.')
    expect(c).toContain('3 analiz bu sürümde hesaplanmıyor.')
    const tam = parseKatalog({ sutunlar: [], ozet: { toplam: 10, acik: 7, eksik_sutun: 0, acilacak_analiz: 0, hesap_yok: 3 } })!
    const c2 = buildGenisSentence(tam).map((p) => (typeof p === 'string' ? p : p.text)).join('')
    expect(c2).not.toContain('tamamı açık')                              // hesabı yok = açık değil
    expect(c2).toContain('3 analiz bu sürümde hesaplanmıyor.')
  })
})

describe('T12D 5 · telefon Özet "Sizi bekleyen N konu" tek tanım', () => {
  it('Risk sayacı ile aynı fonksiyon; üç türlü eski sayı kalmadı', () => {
    const src = readFileSync(resolve(__dirname, '../pages/mobil/MobilOzet.tsx'), 'utf8')
    expect(src).toContain('riskSayaci(riskIslemSayilari(risk, uyumQ.data))')
    expect(src).not.toContain('konuSayisi')
    const bk = readFileSync(resolve(__dirname, '../pages/mobil/bekleyenler.ts'), 'utf8')
    expect(bk).not.toMatch(/export function konuSayisi/)
  })
})

describe('T12D 6 · grafik değer etiketi çakışma kuralı (ortak BarTrend)', () => {
  afterEach(() => vi.unstubAllGlobals())
  it('saf hesap: sığıyorsa her sütun, sığmıyorsa adım adım', () => {
    const m = Array.from({ length: 12 }, () => '881,1 Bin')                // 9 karakter ≈ 76 px
    expect(degerEtiketAdimi(m, null)).toBe(1)                              // ölçüm yok → hepsi
    expect(degerEtiketAdimi(m, 1400)).toBe(1)                              // geniş: sütun+boşluk ≈ 117 px
    expect(degerEtiketAdimi(m, 420)).toBe(3)                               // dar çekmece: ≈ 35 px → 3'te bir
  })
  it('kendi sütununu taşan etiket daha yüksek komşu çubuğun üstüne binecekse gizlenir', () => {
    // 12 sütun, 560 px → sütun ≈ 33 px; "881,1 Bin" ≈ 76 px → bir yana ≈ 21 px taşar (> 14 px boşluk)
    const m = ['a', 'a', 'a', 'a', 'a', 'a', 'a', 'a', 'a', '881,1 Bin', 'a', 'a']
    const boy = [10, 10, 10, 10, 10, 10, 10, 10, 10, 5, 90, 10]              // sağ komşu (90) kendisinden (5) yüksek
    expect(gorunenDegerEtiketleri(m, boy, 560)[9]).toBe(false)
    const alcak = boy.map((b, i) => (i === 10 ? 1 : i === 9 ? 12 : b))        // komşular etiket tabanına (12+6) uzanmıyor → yazılır
    expect(gorunenDegerEtiketleri(m, alcak, 560)[9]).toBe(true)
    expect(gorunenDegerEtiketleri(m, boy, null).every(Boolean)).toBe(true)     // ölçüm yok → hepsi
  })
  it('dar çizimde son (vurgulu) sütundan geriye her adımda bir etiket yazılır', () => {
    class RO {
      cb: ResizeObserverCallback
      constructor(cb: ResizeObserverCallback) {
        this.cb = cb
      }
      observe() {
        this.cb([{ contentRect: { width: 420 } } as ResizeObserverEntry], this as unknown as ResizeObserver)
      }
      disconnect() {}
    }
    vi.stubGlobal('ResizeObserver', RO)
    const bars = Array.from({ length: 12 }, (_, i) => ({ key: `m${i}`, label: `A${i}`, value: 881100 + i, title: `m${i}` }))
    const { container } = render(<BarTrend label="t" bars={bars} formatValue={() => '881,1 Bin'} />)
    const vals = container.querySelectorAll('.dui-bars__val')
    expect(vals.length).toBe(4)                                            // 12 sütun, adım 3 → 11, 8, 5, 2
    const cols = Array.from(container.querySelectorAll('.dui-bars__col'))
    expect(cols[11]!.querySelector('.dui-bars__val--hl')).not.toBeNull()    // vurgulu son değer hep yazılır
    expect(cols[10]!.querySelector('.dui-bars__val')).toBeNull()
    expect(cols[10]!.getAttribute('title')).toBe('m10')                     // atlanan değer ipucunda kalır
  })
})
