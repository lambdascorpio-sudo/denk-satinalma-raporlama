/**
 * Tur 90-B (pano yalan söylemez, ekran ölçümü): Fatura sapmaları › Fiyat farkı sekme rozeti 2.280, listenin altı
 * "2.357 / 2.357 satır" — fark listede görünen ama fiyat farkına girmeyen 77 "kur farkı olabilir" kalemi.
 * - Sekme rozeti listede görünen satır sayısını yazar (sapma + ayrı sayılanlar).
 * - Sonuç satırı ayrımı açık yazar: "2.280 fiyat farkı · 77 kur farkı olabilir (toplama girmez)".
 * - Sonuç satırı (i) "… 0 kayıttan" demez: sayı sunucunun `n`'i; bilinmiyorsa "veri yok".
 * Fixture UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, happyHandler, mockServer, renderApp, type Handler } from './harness'
import { acikTabloOzeti, fiyatAyrimi } from '../pages/AcikSiparislerPage'
import { parseListe, parseOzet, type Liste } from '../pages/acik/veri'
import { sonucKayitMetni, tabloOzetToplami, type TabloOzeti } from '../ui/TabloFiltre'

const HAM: TabloOzeti = { satir: 2357, toplamSatir: 2357, toplamTry: null, kural: 'x', n: 2280 }
const liste = (o: Record<string, unknown>): Liste =>
  parseListe({ durum: 'hesaplandi', toplam: 2357, satirlar: [], gruplar: [], dayanak: {}, fazla_try: 1000, eksik_try: 200, ...o })!

describe('Fiyat farkı ayrımı (sonuç satırı)', () => {
  it('kur farkı olabilir ayrı yazılır; fiyat farkı = liste − ayrı', () => {
    const l = liste({ fatura_kur_farki: 77 })
    expect(fiyatAyrimi(l)).toBe('2.280 fiyat farkı · 77 kur farkı olabilir (toplama girmez)')
    expect(tabloOzetToplami(acikTabloOzeti(HAM, l, 'fatura', 'fiyat')!)).toBe(
      '2.280 fiyat farkı · 77 kur farkı olabilir (toplama girmez) · fazla / eksik +1.000 / −200 TL',
    )
  })
  it('KDV doğrulanamaz satırlar da ayrı; ayrı satır yoksa ayrım yazılmaz', () => {
    expect(fiyatAyrimi(liste({ fatura_kur_farki: 7, kdv_belirsiz: 3, kdv_tutarsiz: 1 }))).toBe(
      '2.346 fiyat farkı · 7 kur farkı olabilir (toplama girmez) · 3 KDV oranı yok (toplama girmez) · 1 KDV oranı tutarsız (toplama girmez)',
    )
    expect(fiyatAyrimi(liste({}))).toBeNull()
    expect(tabloOzetToplami(acikTabloOzeti(HAM, liste({}), 'fatura', 'fiyat')!)).toBe('fazla / eksik +1.000 / −200 TL')
    // miktar farkında ayrı sayılan satır yok: ayrım yazılmaz
    expect(tabloOzetToplami(acikTabloOzeti(HAM, liste({ fatura_kur_farki: 77 }), 'fatura', 'miktar')!)).toBe('fazla / eksik +1.000 / −200 TL')
  })
})

describe('Sekme rozeti = listede görünen satır', () => {
  it('fiyat: sapma + ayrı sayılanlar; diğer alt sekmeler sapma sayısı; veri yok null', () => {
    const o = parseOzet({
      kuyruklar: {
        fatura: {
          durum: 'hesaplandi', sayi: 2400,
          alt: {
            fiyat: { durum: 'hesaplandi', sayi: 2280, fatura_kur_farki: 77, kdv_belirsiz: 0, kdv_tutarsiz: 0 },
            miktar: { durum: 'hesaplandi', sayi: 40, fatura_kur_farki: 9 },
            faturasiz: { durum: 'veri-yok', sayi: null },
          },
        },
      },
    })!
    expect(o.fatura.alt.fiyat.sayi).toBe(2280)
    expect(o.fatura.alt.fiyat.listede).toBe(2357)
    expect(o.fatura.alt.miktar.listede).toBe(40)
    expect(o.fatura.alt.faturasiz.listede).toBeNull()
  })
})

describe('Sonuç satırı (i): kaç kayıttan', () => {
  it('sayı yazılır; bilinmiyorsa "veri yok", toplama giren yoksa açık söylenir — "0 kayıttan" yok', () => {
    expect(sonucKayitMetni(2280)).toBe('2.280 kayıttan')
    expect(sonucKayitMetni(null)).toBe('kaç kayıttan: veri yok')
    expect(sonucKayitMetni(0)).toBe('toplama giren kayıt yok')
  })
})

// ── ekran: rozet, sonuç satırı ve (i) aynı sayıyı yazar ─────────────────────────────────────────────────────────
const OZET = {
  reference_date: '2026-09-30', tanim: 'x', tolerans_pct: 20, yaklasan_gun: 14,
  acik: { toplam_kalem: 9000, acik_kalem: 706, hic_gelmedi: 600, eksik: 106, onay_yok: 0, termin_bos: 0 },
  kuyruklar: {
    gelecek: { durum: 'hesaplandi', sayi: 3, tutar_try: 3000, tedarikci: 2 },
    gecikmis: { durum: 'hesaplandi', sayi: 6, tutar_try: 6000, tedarikci: 2 },
    fatura: {
      durum: 'hesaplandi', sayi: 2400, fazla_try: 1000, eksik_try: 200,
      alt: {
        fiyat: { durum: 'hesaplandi', sayi: 2280, fazla_try: 1000, eksik_try: 200, fatura_kur_farki: 77, kdv_belirsiz: 0, kdv_tutarsiz: 0 },
        miktar: { durum: 'hesaplandi', sayi: 40 },
        faturasiz: { durum: 'hesaplandi', sayi: 50 },
        fiyatsiz: { durum: 'hesaplandi', sayi: 30 },
      },
    },
    baglanti: { durum: 'hesaplandi', sayi: 0, acik_kural: 0, kapali_kural: 0, kurallar: {} },
  },
}
const satir = (i: number, kurFarki: boolean) => ({
  item_id: i, order_id: i, order_no: `PO-${i}`, supplier_id: 7, supplier_name: 'Uyd Berk', product_name: `Uyd Ürün ${i}`,
  quantity: 10, received_qty: 10, unit: 'KG', unit_price: 4, invoice_unit_price: kurFarki ? 200 : 5,
  tutar_try: kurFarki ? null : 10, fiyat_sinifi: kurFarki ? 'kur_farki' : 'ayni', birim_fark: 1, karsilastirilan_br: 4,
})
const K = (anahtar: string, ad: string, grup: string, tur: string) => ({
  anahtar, ad, grup, tur, varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false,
})
const KATALOG = {
  tablo: 'kalemler',
  gruplar: [{ anahtar: 'siparis', ad: 'Sipariş' }, { anahtar: 'tedarikci', ad: 'Tedarikçi' }],
  sutunlar: [K('order_no', 'Sipariş No', 'siparis', 'metin'), K('supplier_name', 'Tedarikçi', 'tedarikci', 'metin')],
}
function handler(): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/acik-siparisler/':
        return { status: 200, body: OZET }
      case '/api/acik-siparisler/tablo/sutunlar':
        return { status: 200, body: KATALOG }
      case '/api/acik-siparisler/liste':
        return {
          status: 200,
          body: {
            durum: 'hesaplandi', kuyruk: 'fatura', alt: 'fiyat', toplam: 2357, tutar_try: 800, fazla_try: 1000, eksik_try: 200,
            tutar_yok: 0, kdv_belirsiz: 0, kdv_tutarsiz: 0, fatura_kur_farki: 77, satirlar: [satir(1, false), satir(2, true)], gruplar: [],
            dayanak: { fatura_kur_farki: 77 },
            tablo_ozet: { satir: 2357, toplam_satir: 2357, toplam_try: null, kural: 'satır = tablo filtresi uygulanmış', n: 2280 },
          },
        }
      case '/api/views':
        return { status: 200, body: [] }
    }
    return happyHandler(url, init)
  }
}

describe('Açık siparişler › Fatura sapmaları ekranı', () => {
  it('Fiyat farkı rozeti 2.357 (liste ile aynı); sonuç satırı ayrımı ve (i) "2.280 kayıttan"', async () => {
    mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=fatura&grupla=0')
    const sekmeler = await screen.findByRole('tablist', { name: 'Fatura sapması türü' })
    await waitFor(() => expect(within(sekmeler).getByRole('tab', { name: /Fiyat farkı/ })).toHaveTextContent('2.357'))
    expect(within(sekmeler).getByRole('tab', { name: /Fiyat farkı/ })).not.toHaveTextContent('2.280')
    const ozet = await screen.findByTestId('tablo-ozet')
    await waitFor(() =>
      expect(ozet).toHaveTextContent('2.357 / 2.357 satır · 2.280 fiyat farkı · 77 kur farkı olabilir (toplama girmez) · fazla / eksik +1.000 / −200 TL'),
    )
    fireEvent.click(within(ozet).getByRole('button', { name: 'Sonuç satırı: kural' }))
    const pencere = await screen.findByRole('dialog')
    expect(pencere).toHaveTextContent('2.280 kayıttan')
    expect(pencere.textContent).not.toMatch(/(^|[^\d.])0 kayıttan/)
  })
})
