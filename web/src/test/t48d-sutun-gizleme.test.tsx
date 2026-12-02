/**
 * Tur 48-D (KAPI 1280 ölçümü: Siparişler 1944/1207, Açık siparişler 1296/1207 px yatay kayıyordu): DataTable 3. adım
 * (öncelikle gizle) — yalnız çatı (not çipi) varken; ilk sütun ve Sütunlar menüsünden açıkça açılan sütun gizlenmez;
 * priority → tür sırası (kod/tarih/metin ikincilleri sayı/tutardan önce); "göster" → gizleme yok, son çare yatay kaydırma.
 * Fixture UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { DataTable, KAYDIRMA_PAYI, type Column } from '../ui'
import { dataTableGenislikleri, dataTableGizleme } from '../ui/DataTable'
import { FiltreliTablo, type TabloFiltreDenetimi } from '../ui/TabloFiltre'
import type { SutunTuru } from '../ui/tabloKurali'

type R = Record<string, string>
const TANIM: [string, string, SutunTuru, string][] = [
  ['order_no', 'Sipariş no', 'kod', 'PO001-26-000123'],
  ['donem', 'Tarih', 'tarih', '2026-09-02'],
  ['supplier', 'Tedarikçi', 'metin', 'Uydurma Berk Ambalaj Sanayi ve Ticaret A.Ş.'],
  ['supplier_code', 'Tedarikçi kodu', 'kod', 'T-000123'],
  ['product', 'Malzeme / hizmet adı', 'metin', 'Uyd Bobin Streç Film 23 mikron 50 cm'],
  ['category', 'Kategori', 'durum', 'Ambalaj malzemeleri'],
  ['qty', 'Miktar', 'sayi', '12.345,5'],
  ['unit', 'Birim', 'durum', 'KG'],
  ['price', 'Birim fiyat', 'sayi', '1.234,5678'],
  ['currency', 'Para birimi', 'durum', 'USD'],
  ['amount', 'Tutar (KDV hariç)', 'tutar', '15.240.123,45'],
  ['amount_try', 'TL karşılığı', 'tutar', '512.345.678,90'],
  ['termin', 'Teslim tarihi (termin)', 'tarih', '2026-10-01'],
  ['delivery', 'Teslim durumu', 'durum', 'Kısmen'],
  ['invoice', 'Fatura durumu', 'durum', 'Faturalandı'],
  ['buyer', 'Satınalmacı', 'metin', 'UYDURMA KAYA'],
]
const KOLON: Column<R>[] = TANIM.map(([key, header, tur]) => ({ key, header, tur, cell: (r) => r[key], sortValue: (r) => r[key] ?? null }))
const ROWS: R[] = Array.from({ length: 5 }, (_, i) => Object.fromEntries(TANIM.map(([k, , , v]) => [k, `${v}${i}`])))
// KAPI ölçümü 1280'de kaydırma kabı 1207 px; diğer genişlikler aynı kenar payıyla
const KAPLAR = [1207, 1293, 1495, 1917]

describe('gizleme önceliği (saf)', () => {
  it('ilk sütun ve korunan hiç gizlenmez; priority önce (3 → 2 → yok); aynı öncelikte kod → tarih → metin → sayı → tutar', () => {
    expect(dataTableGizleme({ tur: 'kod' }, true)).toBe(Infinity)
    expect(dataTableGizleme({ tur: 'kod' }, false, true)).toBe(Infinity)
    expect(dataTableGizleme({ tur: 'tutar', priority: 3 })).toBeLessThan(dataTableGizleme({ tur: 'kod', priority: 2 }))
    expect(dataTableGizleme({ tur: 'tutar', priority: 2 })).toBeLessThan(dataTableGizleme({ tur: 'kod' }))
    const sira = (['kod', 'tarih', 'metin', 'sayi', 'tutar'] as const).map((t) => dataTableGizleme({ tur: t }, false))
    expect([...sira].sort((a, b) => a - b)).toEqual(sira)
    expect(new Set(sira).size).toBe(sira.length)
  })
})

describe('DataTable 6 adım + gizleme: 1280 / 1366 / 1568 / 1990', () => {
  for (const kap of KAPLAR)
    it(`${kap} px kap: gizleme açıkken yatay kaydırma yok (ızgara ≤ kap), ilk sütun duruyor`, () => {
      const g = dataTableGenislikleri(KOLON, ROWS, kap, { huni: true, gizle: true })!
      expect(g.sonuc.kaydir).toBe(false)
      expect(g.min).toBeLessThanOrEqual(kap - KAYDIRMA_PAYI)
      expect(g.sonuc.gizli).not.toContain('order_no')
      expect(g.izler).toHaveLength(KOLON.length - g.sonuc.gizli.length)
    })
  it('1207 px: sığmıyor → kod/tarih/metin ikincilleri sayı/tutardan önce gider; gizleme kapalıyken son çare kaydırma', () => {
    const kapali = dataTableGenislikleri(KOLON, ROWS, 1207, { huni: true })!
    expect(kapali.sonuc.kaydir).toBe(true)
    expect(kapali.sonuc.gizli).toEqual([])
    const g = dataTableGenislikleri(KOLON, ROWS, 1207, { huni: true, gizle: true })!
    expect(g.sonuc.gizli.length).toBeGreaterThan(0)
    const tur = (k: string) => TANIM.find((t) => t[0] === k)![2]
    const ilkSayi = g.sonuc.gizli.findIndex((k) => tur(k) === 'sayi' || tur(k) === 'tutar')
    if (ilkSayi >= 0) for (const k of g.sonuc.gizli.slice(0, ilkSayi)) expect(['kod', 'tarih', 'not', 'metin', 'durum']).toContain(tur(k))
    expect(g.sonuc.gizli[0]).toBe('supplier_code')   // kod — ilk giden
  })
  it('korunan (açıkça açılan) sütun gizlenmez; priority 3 sütun önce gider', () => {
    const g = dataTableGenislikleri(KOLON, ROWS, 1207, { huni: true, gizle: true, korunan: new Set(['supplier_code']) })!
    expect(g.sonuc.gizli).not.toContain('supplier_code')
    const p = KOLON.map((c) => (c.key === 'amount_try' ? { ...c, priority: 3 as const } : c))
    expect(dataTableGenislikleri(p, ROWS, 1207, { huni: true, gizle: true })!.sonuc.gizli[0]).toBe('amount_try')
  })
})

describe('çatı: sütun gizleme kapalı (Tur 57)', () => {
  const d: TabloFiltreDenetimi = {
    katalog: {
      tablo: 'uyd', gruplar: [{ anahtar: 'g', ad: 'G' }],
      sutunlar: TANIM.map(([anahtar, ad, tur]) => ({ anahtar, ad, grup: 'g', tur, varsayilanGorunur: anahtar !== 'supplier_code', filtrelenir: true, siralanir: true, veriYok: false })),
    },
    filtreler: [], onFiltreler: () => undefined, sutunlar: TANIM.map((t) => t[0]), onSutunlar: () => undefined,
    degerYukle: async () => null, ozet: { satir: 5, toplamSatir: 5, toplamTry: null, kural: null, n: null },
  }
  const tablo = () => <DataTable rows={ROWS} columns={KOLON} rowKey={(r) => r.order_no!} label="Uyd geniş" fit fitWidth={1207} />
  it('Tur 57: çatı içinde de sığmayan sütun GİZLENMEZ — çip yok, Sütunlar’da seçili her sütun görünür (tablo yatay kayar)', () => {
    render(<FiltreliTablo {...d}>{() => tablo()}</FiltreliTablo>)
    const grid = screen.getByRole('grid', { name: 'Uyd geniş' })
    expect(screen.queryByTestId('cati-gizli-sutun')).toBeNull()
    expect(within(grid).getAllByRole('columnheader')).toHaveLength(KOLON.length)
    expect(within(grid).getByRole('columnheader', { name: /Tedarikçi kodu/ })).toBeInTheDocument()
  })
  it('çatısız DataTable gizlemez (not yok → sessiz kesme olurdu)', () => {
    render(tablo())
    expect(within(screen.getByRole('grid', { name: 'Uyd geniş' })).getAllByRole('columnheader')).toHaveLength(KOLON.length)
  })
})

/**
 * Tur 48-F (KAPI 1366 ölçümü: izleri elle px verilmiş tablolar 1576/1293 ve 1370/1293 px kayıyordu — ölçülecek sütun
 * olmadığı için gizleme hiç çalışmıyordu). Beş liste tablosunun GERÇEK iz dizileri (sayfa sütun tanımlarından) her kapta:
 * çizilen ızgaranın en küçük genişliği, izlerden BAĞIMSIZ toplanarak ≤ kap − kaydırma payı. Fixture UYDURMA.
 */
type Iz = [key: string, width: string | undefined, tur: SutunTuru | undefined, priority?: 1 | 2 | 3]
const kolonlar = (izler: readonly Iz[]): Column<R>[] =>
  izler.map(([key, width, tur, priority]) => ({
    key, header: key, cell: (r: R) => r[key], sortValue: (r: R) => r[key] ?? null,
    ...(width ? { width } : {}), ...(tur ? { tur } : {}), ...(priority ? { priority } : {}),
  }))
const satirlar = (izler: readonly Iz[]): R[] => Array.from({ length: 5 }, (_, i) => Object.fromEntries(izler.map(([k]) => [k, `Uydurma değer ${k} ${i}`])))
/** ızgara izinin alt sınırı (px) — DataTable'dan bağımsız: "88px" → 88, "minmax(190px, 3fr)" → 190, yoksa 120 */
const taban = (iz: string | undefined) => Number((/^(\d+)px$/.exec(iz ?? '') ?? /^minmax\((\d+)px/.exec(iz ?? ''))?.[1] ?? 120)
/** çizilen ızgaranın en küçük genişliği (ui.css: satır kenarı 2×16, aralık 12) */
const izToplami = (izler: readonly (string | undefined)[]) => izler.reduce((a, iz) => a + taban(iz), 0) + 32 + Math.max(0, izler.length - 1) * 12

const URUNLER: Iz[] = [
  ['urun', 'minmax(190px, 3fr)', 'metin'], ['tutar', '88px', 'tutar'], ['pay', '60px', 'sayi', 2], ['abc', '44px', 'durum'],
  ['tedarikci', '48px', 'sayi', 2], ['fiyat', '180px', 'tutar'], ['sapma', '88px', 'sayi'], ['siparis', '76px', 'sayi', 3],
  ['teklif_alma_orani', '84px', 'sayi', 3], ['quantity', '100px', 'sayi', 3], ['last_quantity', '100px', 'sayi', 3],
  ['son', '88px', 'tarih', 3], ['risk', 'minmax(210px, 1.6fr)', undefined],
]
const TEDARIKCILER: Iz[] = [
  ['ad', 'minmax(220px, 3fr)', 'metin'], ['tutar', '120px', 'tutar'], ['pay', undefined, 'sayi', 2], ['egilim', '84px', undefined, 3],
  ['risk', 'minmax(270px, 2fr)', undefined, 2], ['siparis', undefined, 'sayi', 2], ['son', undefined, 'tarih', 3],
  ['otif', '70px', 'sayi', 2], ['karne', '64px', undefined, 2], ['zamaninda', '120px', 'sayi', 2], ['durum', '140px', 'durum'],
]
const SIPARISLER: Iz[] = TANIM.map(([k, , tur]) => [k, undefined, tur])
const TALEPLER: Iz[] = [
  ['talep_no', undefined, 'metin'], ['talep_tarihi', undefined, 'tarih'], ['company_code', undefined, 'durum'],
  ['product_code', undefined, 'metin'], ['product_name', undefined, 'metin'], ['quantity', undefined, 'sayi'], ['unit', undefined, 'durum'],
  ['talep_eden', undefined, 'metin'], ['durum', undefined, 'durum'], ['siparis_no', undefined, 'metin'], ['bekleme_gun', undefined, 'sayi'],
]
const TEKLIFLER: Iz[] = [
  ['urun', 'minmax(200px, 3fr)', 'metin'], ['teklif', undefined, 'sayi', 2], ['ucuz', undefined, 'tutar', 2], ['secilen', undefined, 'tutar'],
  ['yayilim', undefined, 'sayi', 3], ['fark', '140px', 'tutar'], ['durum', 'minmax(170px, 1.5fr)', 'durum'],
]
const TABLOLAR: [ad: string, izler: Iz[], secim: boolean][] = [
  ['urunler', URUNLER, true], ['tedarikciler', TEDARIKCILER, true], ['siparisler', SIPARISLER, true], ['talepler', TALEPLER, false], ['teklifler', TEKLIFLER, true],
]

describe('Tur 48-F: elle iz verilmiş tablolarda da gizleme (gerçek iz dizileri × 1207 / 1293 / 1495 / 1917)', () => {
  it('fixture gerçek: KAPI 1366 ölçümündeki iz dizisi ve 1576 px en küçük genişlik', () => {
    const k = kolonlar(URUNLER)
    expect(['32px', ...k.map((c) => c.width!)].map((iz) => `${taban(iz)}px`).join(' ')).toBe('32px 190px 88px 60px 44px 48px 180px 88px 76px 84px 100px 100px 88px 210px')
    expect(izToplami(['32px', ...k.map((c) => c.width)])).toBe(1576)
  })
  for (const [ad, izler, secim] of TABLOLAR)
    for (const kap of KAPLAR)
      it(`${ad} · ${kap} px kap: ızgara ≤ kap − ${KAYDIRMA_PAYI} (yatay kaydırma yok), ilk sütun duruyor`, () => {
        const k = kolonlar(izler)
        const g = dataTableGenislikleri(k, satirlar(izler), kap, { selectable: secim, huni: true, gizle: true })
        // null = hiçbir şey gizlenmedi ve ölçülen yok → sayfanın kendi izleri çizilir
        const cizilen = g ? g.izler : k.map((c) => c.width ?? 'minmax(120px, 1fr)')
        const sim = izToplami(secim ? ['32px', ...cizilen] : cizilen)
        expect(sim).toBeLessThanOrEqual(kap - KAYDIRMA_PAYI)
        if (g) {
          expect(g.min).toBe(sim)   // --dui-table-min yalnız görünen izlerden
          expect(g.sonuc.gizli).not.toContain(izler[0]![0])
          expect(g.izler).toHaveLength(k.length - g.sonuc.gizli.length)
        }
      })
  // Tur 63-A (KAPI canlı: başlık "Ta…"): sayfanın verdiği iz artık ALT SINIRDIR — türlü sütun içeriğe/başlığa göre
  // ölçülür (verilen izin altına inmez), türsüz esnek metin ölçülü ve üst sınırlı. Eskiden "sabit iz değişmez" idi.
  it('urunler 1207: sayfanın izi alt sınır (küçülmez); priority 3 önce gider; ilk sütun ölçülü', () => {
    const k = kolonlar(URUNLER)
    const g = dataTableGenislikleri(k, satirlar(URUNLER), 1207, { selectable: true, huni: true, gizle: true })!
    expect(g.sonuc.gizli.length).toBeGreaterThan(0)
    const p3 = URUNLER.filter((x) => x[3] === 3).length
    g.sonuc.gizli.slice(0, p3).forEach((key) => expect(URUNLER.find((x) => x[0] === key)![3]).toBe(3))
    const gorunen = k.filter((c) => !g.sonuc.gizli.includes(c.key))
    gorunen.forEach((c, i) => expect(taban(g.izler[i])).toBeGreaterThanOrEqual(taban(c.width)))
    expect(taban(g.izler[0])).toBeGreaterThanOrEqual(190)
  })
  it('korunan (açıkça açılan) elle izli sütun gizlenmez (sığmazsa son çare kaydırma — başlık kesilmez); gizleme kapalıyken hiçbir sütun gizlenmez', () => {
    const k = kolonlar(URUNLER)
    const korunan = new Set(['son', 'last_quantity', 'quantity', 'teklif_alma_orani', 'siparis'])
    const g = dataTableGenislikleri(k, satirlar(URUNLER), 1207, { selectable: true, huni: true, gizle: true, korunan })!
    for (const key of korunan) expect(g.sonuc.gizli).not.toContain(key)
    if (izToplami(['32px', ...g.izler]) > 1207 - KAYDIRMA_PAYI) expect(g.sonuc.kaydir).toBe(true)
    const kapali = dataTableGenislikleri(k, satirlar(URUNLER), 1207, { selectable: true, huni: true })
    expect(kapali?.sonuc.gizli ?? []).toEqual([])
  })
  it('karışık tablo: elle px verilen sütun ölçülenlerle birlikte gizlenebilir; sayfanın izi alt sınır (Tur 63-A)', () => {
    const k = kolonlar(TEDARIKCILER)
    const g = dataTableGenislikleri(k, satirlar(TEDARIKCILER), 1293, { selectable: true, huni: true, gizle: true })!
    expect(g.sonuc.gizli).toContain('egilim')   // elle 84px, priority 3 → ilk gidenlerden
    const yer = k.filter((c) => !g.sonuc.gizli.includes(c.key))
    yer.forEach((c, i) => c.width && expect(taban(g.izler[i])).toBeGreaterThanOrEqual(taban(c.width)))
  })
})
