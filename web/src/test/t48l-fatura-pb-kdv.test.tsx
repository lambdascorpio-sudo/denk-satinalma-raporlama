/**
 * Tur 48-L (kullanıcı → ERP ekibi: dökümde "Fatura PB" + "KDV dahil 0/1"): Açık siparişler fatura kuyruğunda KDV sütunu
 * varsayılan görünür ("Dahil (%20 düşüldü)" / "Hariç"); Fatura PB dökümden geliyorsa kod, gelmiyorsa "(tahmin)" ekli.
 * Diğer kuyruklarda KDV Sütunlar menüsünden seçilir (varsayılan gizli). Fixture UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, menudenAl, mockServer, renderApp, type Handler } from './harness'
import { acikKatalogu } from '../pages/acik/sutunlar'
import { parseKatalog } from '../ui/tabloKurali'

const K = (anahtar: string, ad: string, grup: string, tur: string) => ({
  anahtar, ad, grup, tur, varsayilan_gorunur: false, filtrelenir: true, siralanir: true, veri_yok: false,
})
const KATALOG = {
  tablo: 'kalemler',
  gruplar: [{ anahtar: 'siparis', ad: 'Sipariş' }],
  sutunlar: [
    K('order_no', 'Sipariş No', 'siparis', 'metin'), K('order_date', 'Sipariş tarihi', 'siparis', 'tarih'),
    K('supplier_name', 'Tedarikçi', 'tedarikci', 'metin'), K('product_name', 'Malzeme / hizmet adı', 'malzeme', 'metin'),
    K('unit_price', 'Birim fiyat', 'tutar', 'sayi'), K('received_qty', 'Gelen miktar', 'teslim', 'sayi'),
    K('invoice_date', 'Fatura tarihi', 'fatura', 'tarih'), K('invoice_no', 'Fatura no', 'fatura', 'metin'),
    K('invoice_unit_price', 'Fatura birim fiyatı', 'fatura', 'sayi'), K('buyer', 'Satınalmacı', 'organizasyon', 'metin'),
  ],
}
const OZET = {
  reference_date: '2026-09-30', tanim: 'x', tolerans_pct: 20, yaklasan_gun: 14,
  acik: { toplam_kalem: 10, acik_kalem: 1, hic_gelmedi: 1, eksik: 0, onay_yok: 0, termin_bos: 0 },
  kuyruklar: {
    gelecek: { durum: 'hesaplandi', sayi: 0, tutar_try: 0, tedarikci: 0 },
    gecikmis: { durum: 'hesaplandi', sayi: 0, tutar_try: 0, tedarikci: 0 },
    fatura: { durum: 'hesaplandi', sayi: 2, fazla_try: 10, eksik_try: 5, alt: { fiyat: { sayi: 2 }, miktar: { sayi: 0 }, faturasiz: { sayi: 0 }, fiyatsiz: { sayi: 0 } } },
    baglanti: { durum: 'hesaplandi', sayi: 0, acik_kural: 0, kapali_kural: 0, kurallar: {} },
  },
}
const satir = (id: number, ek: Record<string, unknown>) => ({
  item_id: id, order_id: id, order_no: `PO-${id}`, supplier_id: 7, supplier_name: 'Uyd Ted', product_name: `Uyd Urun ${id}`,
  quantity: 10, received_qty: 10, unit: 'AD', unit_price: 10, invoice_unit_price: 11.5, pb: 'TL', tutar_try: 100,
  invoice_date: '2026-09-10', invoice_no: `UF-${id}`, order_date: '2026-08-01', buyer: 'EKAYA', ham: {}, ...ek,
})
const SATIRLAR = [
  satir(1, { fatura_pb: 'TL', fatura_pb_dokumden: 1, kdv_dahil: 1, kdv_orani: 20 }),
  satir(2, { fatura_pb: 'USD', fatura_pb_dokumden: 0, kdv_dahil: 0, kdv_orani: null }),
]

function handler(satirlar: unknown[] = SATIRLAR, dayanak: Record<string, unknown> = {}): Handler {
  return (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/acik-siparisler/tablo/sutunlar':
        return { status: 200, body: KATALOG }
      case '/api/acik-siparisler/':
        return { status: 200, body: OZET }
      case '/api/acik-siparisler/liste':
        return { status: 200, body: { durum: 'hesaplandi', alt: 'fiyat', toplam: satirlar.length, tutar_try: 200, satirlar, gruplar: [], dayanak,
          tablo_ozet: { satir: 2, toplam_satir: 2, toplam_try: null, kural: 'x', n: 0 } } }
      case '/api/views':
        return { status: 200, body: [] }
    }
  }
}

describe('Tur 48-L — Açık siparişler: Fatura PB (dökümden / tahmin) + KDV', () => {
  it('katalog: KDV fatura kuyruğunda varsayılan görünür, diğer kuyruklarda gizli; Fatura PB gizli ve "(tahmin)" adı yok', () => {
    const k = parseKatalog(KATALOG)!
    const f = acikKatalogu(k, 'fatura', 'fiyat')
    expect(f.sutunlar.find((s) => s.anahtar === 'kuyruk_kdv')?.varsayilanGorunur).toBe(true)
    expect(f.sutunlar.find((s) => s.anahtar === 'kuyruk_kdv')?.ad).toBe('KDV')
    expect(f.sutunlar.find((s) => s.anahtar === 'kuyruk_fatura_pb')).toMatchObject({ ad: 'Fatura PB', varsayilanGorunur: false })
    for (const q of ['gelecek', 'gecikmis', 'baglanti'] as const)
      expect(acikKatalogu(k, q).sutunlar.find((s) => s.anahtar === 'kuyruk_kdv')?.varsayilanGorunur, q).toBe(false)
  })

  it('ekran: KDV hücresi düşülen oranla; Fatura PB dökümden kod, tahmin "(tahmin)" ekli; Excel adresine gider', async () => {
    mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=fatura&alt=fiyat&grupla=0&sutunlar=order_no,kuyruk_fatura_pb,kuyruk_kdv')
    const tablo = await screen.findByRole('grid', { name: /^Fatura sapmaları/ })
    expect(await within(tablo).findByText('Dahil (%20 düşüldü)')).toBeInTheDocument()
    expect(within(tablo).getByText('Hariç')).toBeInTheDocument()
    expect(within(tablo).getByText('TL')).toHaveAttribute('title', 'dökümden')
    expect(within(tablo).getByText('USD (tahmin)')).toBeInTheDocument()
    const excel = await waitFor(() => menudenAl('acik-excel'))
    const q = new URL(excel.getAttribute('data-url') ?? '', 'http://x').searchParams
    expect(q.get('sutunlar')).toBe('order_no,kuyruk_fatura_pb,kuyruk_kdv')
  })

  it('Tur 48-T: oran yok / tutarsız → tahmin yazılmaz, ipucunda aday sapmalar; dayanakta ayrı sayaç', async () => {
    const IPUCU = 'KDV dahil fatura, oran dökümde yok — fark doğrulanamadı; adaylar: %20 → −%0,08, %10 → +%9,00, %1 → +%18,71'
    mockServer(handler([
      satir(3, { fatura_pb: 'TL', fatura_pb_dokumden: 1, kdv_dahil: 1, kdv_orani: null, kdv_durumu: 'belirsiz', kdv_ipucu: IPUCU, tutar_try: null, fiyat_sinifi: 'kdv_belirsiz' }),
      satir(4, { fatura_pb: 'TL', fatura_pb_dokumden: 1, kdv_dahil: 1, kdv_orani: null, kdv_durumu: 'tutarsiz', kdv_ipucu: 'x', tutar_try: null, fiyat_sinifi: 'kdv_tutarsiz' }),
      satir(5, { fatura_pb: 'TL', fatura_pb_dokumden: 1, kdv_dahil: 1, kdv_orani: 18.5 }),
    ], { kdv_belirsiz: 1, kdv_tutarsiz: 1 }))
    renderApp('/acik-siparisler?kuyruk=fatura&alt=fiyat&grupla=0&sutunlar=order_no,kuyruk_kdv')
    const tablo = await screen.findByRole('grid', { name: /^Fatura sapmaları/ })
    expect(await within(tablo).findByText('Dahil (oran yok)')).toHaveAttribute('title', IPUCU)
    expect(within(tablo).getByText('Dahil (oran tutarsız)')).toHaveAttribute('title', 'x')
    expect(within(tablo).getByText('Dahil (%18,5 düşüldü)')).toBeInTheDocument()
    expect(within(tablo).queryByText(/%20 düşüldü/)).toBeNull()
    // Tur 63-B: görünür kısa "Dayanak", sayılar (i) içinde
    const dn = await screen.findByTestId('acik-dayanak')
    await userEvent.setup().click(within(dn).getByRole('button', { name: 'Dayanak: açıklama' }))
    const d = await screen.findByTestId('acik-dayanak-bilgi')
    expect(d).toHaveTextContent('KDV oranı yok 1 kalem — fark doğrulanamadı, toplama girmez')
    expect(d).toHaveTextContent('KDV oranı tutarsız 1 kalem — fark doğrulanamadı, toplama girmez')
  })

  it('Tur 89: dayanakta birim/tutar uyumsuz ve satır toplamı yazılmış sayaçları', async () => {
    mockServer(handler([satir(5, { fatura_pb: 'TL', fatura_pb_dokumden: 1, kdv_dahil: 0 })], { birim_tutar_uyumsuz: 3, satir_toplami: 2 }))
    renderApp('/acik-siparisler?kuyruk=fatura&alt=fiyat&grupla=0&sutunlar=order_no,kuyruk_kdv')
    const dn = await screen.findByTestId('acik-dayanak')
    await userEvent.setup().click(within(dn).getByRole('button', { name: 'Dayanak: açıklama' }))
    const d = await screen.findByTestId('acik-dayanak-bilgi')
    expect(d).toHaveTextContent('birim/tutar uyumsuz 3 kalem — toplama girmez')
    expect(d).toHaveTextContent('faturaya satır toplamı yazılmış 2 kalem')
  })

  it('Tur 90-B: kur farkı olabilir satırı tutarsız, Fark TL hücresinde kur notu; dayanakta kur farkı sayaçları', async () => {
    const NOT = 'Kur farkı olabilir — fatura günü kuru yok: kalem kuruyla oran ×1,11 (tolerans ±%3 dışında) — fiyat farkına girmez'
    const NOT_FK = 'Fatura günü kuru 50,00 (aynı gün 2 siparişin kurundan); kalem kuru 45,00 · kur farkı 200,00 TL (fiyat farkına girmez)'
    mockServer(handler([
      satir(6, { fatura_pb: 'TL', fatura_pb_dokumden: 0, kdv_dahil: 0, tutar_try: null, fiyat_sinifi: 'kur_farki', kur_notu: NOT }),
      satir(7, { fatura_pb: 'TL', fatura_pb_dokumden: 0, kdv_dahil: 0, tutar_try: 500, fiyat_sinifi: 'tl', kur_notu: NOT_FK }),
    ], { fatura_kur_farki: 1, kur_farki_kalem: 2, kur_farki_try: 400 }))
    renderApp('/acik-siparisler?kuyruk=fatura&alt=fiyat&grupla=0')
    const tablo = await screen.findByRole('grid', { name: /^Fatura sapmaları/ })
    const notlar = await within(tablo).findAllByTestId('acik-kur-notu')
    expect(notlar.map((n) => n.getAttribute('title'))).toEqual([NOT, NOT_FK])
    const [n1, n2] = notlar as [HTMLElement, HTMLElement]
    expect(within(n1).getByText('kur farkı olabilir')).toBeInTheDocument()
    expect(within(n2).queryByText('kur farkı olabilir')).toBeNull()
    const dn = await screen.findByTestId('acik-dayanak')
    await userEvent.setup().click(within(dn).getByRole('button', { name: 'Dayanak: açıklama' }))
    const d = await screen.findByTestId('acik-dayanak-bilgi')
    expect(d).toHaveTextContent('kur farkı olabilir 1 kalem — fatura günü kuru yok, toplama girmez')
    expect(d).toHaveTextContent(/fatura günü kuruyla ayrılan kur farkı 2 kalem · 400(,00)? TL — fiyat farkına girmez/)
  })
})
