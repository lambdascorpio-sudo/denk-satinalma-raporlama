/**
 * Tur 48-J (kullanıcı "sütunlar hâlâ yetersiz" + "sapmada ilgili fatura no da gelmiyor"): Açık siparişler Sütunlar menüsünde
 * kalem kataloğunun TÜM alanları (varsayılan gizli) — hücre satırın `ham`ından; fatura kuyruğunda Sipariş tarihi + Fatura no
 * VARSAYILAN görünür (çok faturalı kalemde hepsi virgülle, tam liste ipucunda); Excel'e görünür sütunlar gider. Fixture UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import { ADMIN, menudenAl, mockServer, renderApp, type Handler } from './harness'
import { acikExcelSutunlari, acikKatalogKolonlari, acikKatalogu, acikSutunlari, acikTfKolonu, gorunenAcikSutunlari } from '../pages/acik/sutunlar'
import { faturaNolari } from '../pages/acik/veri'
import { parseKatalog } from '../ui/tabloKurali'

const K = (anahtar: string, ad: string, grup: string, tur: string, filtrelenir = true) => ({
  anahtar, ad, grup, tur, varsayilan_gorunur: false, filtrelenir, siralanir: true, veri_yok: false,
})
const KATALOG = {
  tablo: 'kalemler',
  gruplar: [{ anahtar: 'siparis', ad: 'Sipariş' }, { anahtar: 'organizasyon', ad: 'Organizasyon' }],
  sutunlar: [
    K('order_no', 'Sipariş No', 'siparis', 'metin'), K('order_type', 'Sipariş tipi', 'siparis', 'durum'),
    K('order_date', 'Sipariş tarihi', 'siparis', 'tarih'), K('supplier_name', 'Tedarikçi', 'tedarikci', 'metin'),
    K('supplier_code', 'Tedarikçi kodu (cari)', 'tedarikci', 'metin'), K('product_code', 'Malzeme kodu', 'malzeme', 'metin'),
    K('product_name', 'Malzeme / hizmet adı', 'malzeme', 'metin'), K('quantity', 'Miktar', 'malzeme', 'sayi'),
    K('unit_price', 'Birim fiyat', 'tutar', 'sayi'), K('currency', 'Para birimi', 'tutar', 'durum'),
    K('received_qty', 'Gelen miktar', 'teslim', 'sayi'), K('promised_date', 'Teslim tarihi (termin)', 'teslim', 'tarih'),
    K('waybill_no', 'İrsaliye no', 'teslim', 'metin'), K('invoice_date', 'Fatura tarihi', 'fatura', 'tarih'),
    K('invoice_no', 'Fatura no', 'fatura', 'metin'), K('invoice_unit_price', 'Fatura birim fiyatı', 'fatura', 'sayi'),
    K('approval_date', 'Sipariş onay tarihi', 'onay', 'tarih'), K('req_no', 'Talep no', 'bag', 'metin'),
    K('buyer', 'Satınalmacı', 'organizasyon', 'metin'), K('requestor', 'Talep eden', 'organizasyon', 'metin'),
    K('alan:proje', 'Proje', 'diger', 'metin'),
    K('son_alima_gore_pct', 'Son alıma göre %', 'hesaplanan', 'sayi', false),
  ],
}
const OZET = {
  reference_date: '2026-09-30', tanim: 'x', tolerans_pct: 20, yaklasan_gun: 14,
  acik: { toplam_kalem: 100, acik_kalem: 10, hic_gelmedi: 8, eksik: 2, onay_yok: 0, termin_bos: 0 },
  kuyruklar: {
    gelecek: { durum: 'hesaplandi', sayi: 3, tutar_try: 3000, tedarikci: 2 },
    gecikmis: { durum: 'hesaplandi', sayi: 4, tutar_try: 4000, tedarikci: 2 },
    fatura: { durum: 'hesaplandi', sayi: 5, fazla_try: 10, eksik_try: 5, alt: { fiyat: { sayi: 1 }, miktar: { sayi: 2 }, faturasiz: { sayi: 1 }, fiyatsiz: { sayi: 1 } } },
    baglanti: { durum: 'hesaplandi', sayi: 0, acik_kural: 0, kapali_kural: 0, kurallar: {} },
  },
}
const SATIR = {
  item_id: 1, order_id: 1, order_no: 'PO001-26-1', supplier_id: 7, supplier_name: 'Uyd Berk', product_name: 'Uyd Bobin', quantity: 10,
  received_qty: 10, unit: 'KG', unit_price: 5, invoice_unit_price: 6, pb: 'EUR', tutar_try: 1000, invoice_date: '2026-09-10',
  invoice_no: 'UF-1;UF-2', order_date: '2026-08-01', fatura_pb: 'EUR', buyer: 'EKAYA',
  ham: { order_no: 'PO001-26-1', requestor: 'Uyd Talepçi', req_no: 'T-77', approval_date: '2026-08-02', 'alan:proje': 'Uyd Proje', invoice_no: 'UF-1;UF-2' },
}

function handler(): Handler {
  return (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/acik-siparisler/tablo/sutunlar':
        return { status: 200, body: KATALOG }
      case '/api/acik-siparisler/':
        return { status: 200, body: OZET }
      case '/api/acik-siparisler/liste':
        return { status: 200, body: { durum: 'hesaplandi', alt: 'fiyat', toplam: 1, tutar_try: 1000, satirlar: [SATIR], gruplar: [], dayanak: {},
          tablo_ozet: { satir: 1, toplam_satir: 1, toplam_try: null, kural: 'x', n: 0 } } }
      case '/api/views':
        return { status: 200, body: [] }
    }
  }
}

describe('Tur 48-J — Açık siparişler: kalemin tüm alanları + fatura no', () => {
  it('katalog: kalan tüm kalem sütunları seçilebilir ve varsayılan gizli; fatura kuyruğunda Sipariş tarihi + Fatura no görünür', () => {
    const k = parseKatalog(KATALOG)!
    const f = acikKatalogu(k, 'fatura', 'fiyat')
    const gorunen = f.sutunlar.filter((s) => s.varsayilanGorunur).map((s) => s.anahtar)
    expect(gorunen).toEqual(['order_no', 'supplier_name', 'product_name', 'unit_price', 'invoice_unit_price', 'received_qty', 'order_date', 'invoice_date', 'invoice_no', 'kuyruk_tutar', 'kuyruk_kdv', 'buyer'])
    const gizli = f.sutunlar.filter((s) => !s.varsayilanGorunur).map((s) => s.anahtar)
    for (const a of ['requestor', 'req_no', 'approval_date', 'order_type', 'supplier_code', 'product_code', 'currency', 'waybill_no', 'alan:proje', 'kuyruk_fatura_pb'])
      expect(gizli, a).toContain(a)
    // kalem gövdesinde olmayan (filtrelenmeyen, başka ekranın hesabı) sütun alınmaz
    expect(f.sutunlar.map((s) => s.anahtar)).not.toContain('son_alima_gore_pct')
    // gelecek kuyruğunda fatura no / sipariş tarihi varsayılan değil ama seçilebilir
    const g = acikKatalogu(k, 'gelecek')
    expect(g.sutunlar.find((s) => s.anahtar === 'invoice_no')?.varsayilanGorunur).toBe(false)
    expect(g.sutunlar.find((s) => s.anahtar === 'kuyruk_fatura_pb')?.ad).toBe('Fatura PB')
    // bağlanma: Sipariş tarihi + Fatura no varsayılan görünür
    expect(acikKatalogu(k, 'baglanti').sutunlar.filter((s) => s.varsayilanGorunur).map((s) => s.anahtar)).toEqual(['kuyruk_kural', 'kuyruk_kanit', 'order_date', 'invoice_no', 'kuyruk_tutar', 'buyer'])
  })

  it('çok faturalı kalem: tekrarsız, virgülle', () => {
    expect(faturaNolari('UF-1;UF-2; UF-1\nUF-3')).toBe('UF-1, UF-2, UF-3')
    expect(faturaNolari('UF-9')).toBe('UF-9')
    expect(faturaNolari(null)).toBeNull()
  })

  it('Excel sütun listesi = görünür sütunlar, SEÇİM sırasıyla (Tur 63-B — ekranla aynı); katalogda olmayan anahtar düşer', () => {
    const k = acikKatalogu(parseKatalog(KATALOG)!, 'fatura', 'fiyat')
    expect(acikExcelSutunlari('fatura', ['order_no', 'buyer', 'requestor', 'invoice_no', 'yok_boyle'], k)).toBe('order_no,buyer,requestor,invoice_no')
    expect(acikExcelSutunlari('fatura', [], null)).toBeUndefined()
  })

  it('Tur 63-B: Sütunlar sırası tabloya uygulanır (sabit sıra değil) — kalem + kuyruk hesabı + katalog sütunu aynı sırada; Excel aynı sırayla', () => {
    const k = acikKatalogu(parseKatalog(KATALOG)!, 'fatura', 'fiyat')
    const ac = { kalem: () => undefined, siparis: () => undefined, tedarikci: () => undefined, tedarikciExcel: () => '' }
    const cols = [...acikSutunlari('fatura', 'fiyat', ac), ...acikKatalogKolonlari(k, 'fatura')]
    const secim = ['order_no', 'buyer', 'requestor', 'kuyruk_tutar', 'supplier_name', 'invoice_no']
    const tf = acikTfKolonu('fatura')
    const sira = gorunenAcikSutunlari(cols, 'fatura', secim, k).map((c) => tf[c.key] ?? c.key)
    expect(sira).toEqual(secim)
    expect(acikExcelSutunlari('fatura', secim, k)).toBe(secim.join(','))
    // katalogda eşi olmayan sütun (seçilemez) yerinde kalır, seçilenler kendi yuvalarına sırayla dolar
    const kisa = { ...k, sutunlar: k.sutunlar.filter((s) => s.anahtar !== 'buyer') }
    const sira2 = gorunenAcikSutunlari(cols, 'fatura', ['order_no', 'kuyruk_tutar', 'supplier_name'], kisa).map((c) => c.key)
    expect(sira2).toEqual(['ilk', 'tl', 'ted', 'alici'])
  })

  it('Tur 63-B ekran: adresteki sütun sırası başlık sırasıdır; Excel adresi aynı sıra', async () => {
    mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=fatura&alt=fiyat&grupla=0&sutunlar=order_no,buyer,invoice_no,requestor,supplier_name')
    const tablo = await screen.findByRole('grid', { name: /^Fatura sapmaları/ })
    await within(tablo).findByText('Uyd Talepçi')
    const basliklar = within(tablo).getAllByRole('columnheader').map((h) => h.textContent ?? '')
    const yer = (ad: string) => basliklar.findIndex((b) => b.includes(ad))
    const beklenen = ['Sipariş no', 'Satınalmacı', 'Fatura no', 'Talep eden', 'Tedarikçi']
    for (const ad of beklenen) expect(yer(ad), ad).toBeGreaterThanOrEqual(0)
    expect(beklenen.map(yer)).toEqual([...beklenen.map(yer)].sort((a, b) => a - b))
    const excel = await waitFor(() => menudenAl('acik-excel'))
    const q = new URL(excel.getAttribute('data-url') ?? '', 'http://x').searchParams
    expect(q.get('sutunlar')).toBe('order_no,buyer,invoice_no,requestor,supplier_name')
  })

  it('ekran: fatura kuyruğunda Fatura no (hepsi, ipucunda tam liste) + Sipariş tarihi; seçilen Talep eden / serbest alan ham’dan; Excel adresinde sutunlar', async () => {
    mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=fatura&alt=fiyat&grupla=0')
    const tablo = await screen.findByRole('grid', { name: /^Fatura sapmaları/ })
    const fno = await within(tablo).findByText('UF-1, UF-2')
    expect(fno).toHaveAttribute('title', 'UF-1, UF-2')
    expect(within(tablo).getByRole('columnheader', { name: /Sipariş tarihi/ })).toBeInTheDocument()
    expect(within(tablo).getByRole('columnheader', { name: /Fatura no/ })).toBeInTheDocument()
    expect(within(tablo).queryByText('Uyd Talepçi')).toBeNull()      // varsayılan gizli
    const excel = await waitFor(() => menudenAl('acik-excel'))
    const q = new URL(excel.getAttribute('data-url') ?? '', 'http://x').searchParams
    expect(q.get('sutunlar')?.split(',')).toEqual(['order_no', 'supplier_name', 'product_name', 'unit_price', 'invoice_unit_price', 'received_qty', 'order_date', 'invoice_date', 'invoice_no', 'kuyruk_tutar', 'kuyruk_kdv', 'buyer'])
  })

  it('ekran: Sütunlar seçimi (adres) Talep eden + Proje + Fatura PB → hücreler ham’dan / satırdan, Excel’e aynı sırayla', async () => {
    mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=fatura&alt=fiyat&grupla=0&sutunlar=order_no,invoice_no,requestor,alan:proje,kuyruk_fatura_pb')
    const tablo = await screen.findByRole('grid', { name: /^Fatura sapmaları/ })
    expect(await within(tablo).findByText('Uyd Talepçi')).toBeInTheDocument()
    expect(within(tablo).getByText('Uyd Proje')).toBeInTheDocument()
    expect(within(tablo).getByText('EUR (tahmin)')).toBeInTheDocument()   // Tur 48-L: dökümde yok → tahmin yazılır
    expect(within(tablo).queryByText('EKAYA')).toBeNull()             // Satınalmacı seçilmedi
    const excel = await waitFor(() => menudenAl('acik-excel'))
    const q = new URL(excel.getAttribute('data-url') ?? '', 'http://x').searchParams
    expect(q.get('sutunlar')).toBe('order_no,invoice_no,requestor,alan:proje,kuyruk_fatura_pb')
  })
})
