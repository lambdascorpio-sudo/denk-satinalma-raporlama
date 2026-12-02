/**
 * Tur 61-D (BORC B2) DETEKTÖR — "pano yalan söylemez": Açık siparişler ekranında tablo çatısı (sonuç satırı) toplamı
 * "veri yok" diyorsa, AYNI ekranın alt bilgisi (ListFooter sayacı) o toplamı SAYI olarak basamaz. Hata sınıfı iki kez
 * yaşandı (kurucuda Tur 50-K, açık siparişlerde 2026-10-15 "toplam veri yok" ↔ "706,5 Bin TL · tümünden").
 * İki katman: (1) saf işlevler üzerinde tüm kuyruk × alt sekme × durum × tutar birleşimleri, (2) ekranın kendisi (DOM).
 * Fixture UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import { ADMIN, happyHandler, mockServer, renderApp, type Handler } from './harness'
import { acikSayacMetni, acikTabloOzeti } from '../pages/AcikSiparislerPage'
import { FATURA_ALT, KUYRUKLAR, parseListe } from '../pages/acik/veri'
import { tabloOzetToplami, type TabloOzeti } from '../ui/TabloFiltre'

/** "706,5 Bin TL", "+1.200 / −300 TL", "12 TL" — rakamla biten bir TL tutarı (aralık "1–50 / 706 kalem" TL değildir). */
const TUTAR_SAYISI = /\d[\d.,]*(\s*(Bin|Mn|Mr|Milyon|Milyar))?\s*TL/
const VERI_YOK = /veri yok/

/** "veri yok TL", "tutar yok TL" — bilinmeyen değerin arkasına birim eklenmiş (birim bir sayı varmış gibi okunur). */
const BIRIMLI_YOK = /(veri|tutar) yok\s*(TL|Bin|Mn|Mr)(?![A-Za-zçğıöşüÇĞİÖŞÜ])/

/** Detektör kuralı: çatı "veri yok" ise alt bilgi tutar sayısı içermez; hiçbir yerde "veri/tutar yok" arkasına birim
 * gelmez. İhlal metni döner (boş = temiz). */
function ihlal(cati: string | null, alt: string | null): string | null {
  for (const m of [cati, alt]) if (m !== null && BIRIMLI_YOK.test(m)) return `birimli "yok": "${m}"`
  if (cati === null || alt === null) return null
  return VERI_YOK.test(cati) && TUTAR_SAYISI.test(alt) ? `çatı "${cati}" ↔ alt bilgi "${alt}"` : null
}

describe('B2 detektör (saf) — çatı "veri yok" iken alt bilgi tutar basmaz', () => {
  const DURUMLAR = ['hesaplandi', 'kilitli', 'kapali', 'beklemede', 'veri-yok'] as const
  const HAMLAR: TabloOzeti[] = [
    { satir: 706, toplamSatir: 706, toplamTry: null, kural: 'x', n: 0 },      // sunucunun gerçek tablo_ozet'i
    { satir: 706, toplamSatir: 706, toplamTry: 5, kural: 'x', n: 0 },
  ]
  const TUTARLAR = [
    { tutar_try: 706500 },
    { tutar_try: null },
    { fazla_try: 1200, eksik_try: -300 },
    { fazla_try: null, eksik_try: null },
    { tutar_try: 706500, fazla_try: 1200 },
  ]
  it('tüm birleşimlerde ihlal yok', () => {
    const bulunan: string[] = []
    for (const k of KUYRUKLAR)
      for (const alt of FATURA_ALT)
        for (const durum of DURUMLAR)
          for (const toplam of [706, 0, null])
            for (const t of TUTARLAR)
              for (const ham of HAMLAR) {
                const l = parseListe({ durum, toplam, satirlar: [], gruplar: [], dayanak: {}, ...t })!
                const oz = acikTabloOzeti(ham, l, k, alt)
                const cati = oz ? tabloOzetToplami(oz) : null
                const sayac = acikSayacMetni(l, k, alt, 0, 50)
                const h = ihlal(cati, sayac)
                if (h) bulunan.push(`${k}/${alt}/${durum}/${toplam}/${JSON.stringify(t)}: ${h}`)
              }
    expect(bulunan).toEqual([])
  })
  it('kural kendi kendini sınar: bilinen kötü çift yakalanır, iyi çiftler geçer', () => {
    expect(ihlal('toplam veri yok', '1–50 / 706 kalem · 706,5 Bin TL · tümünden')).not.toBeNull()
    expect(ihlal('toplam veri yok', '1–50 / 706 kalem · fazla / eksik +1.200 / −300 TL · tümünden')).not.toBeNull()
    expect(ihlal('toplam veri yok', '1–50 / 706 kalem · tutar yok · tümünden')).toBeNull()
    expect(ihlal('toplam veri yok', '1–50 / 706 kalem · tutar yok TL · tümünden')).not.toBeNull()   // birimli "yok"
    expect(ihlal('toplam veri yok TL', null)).not.toBeNull()
    expect(ihlal('toplam veri yok', '1–50 / 706 kalem · veri yok · tümünden')).toBeNull()
    expect(ihlal('toplam 706,5 Bin TL', '1–50 / 706 kalem · 706,5 Bin TL · tümünden')).toBeNull()
  })
})

// ── ekran (DOM): çatı ve alt bilgi aynı ekranda ──────────────────────────────────────────────────────────────────────
const OZET = {
  reference_date: '2026-09-30', tanim: 'x', tolerans_pct: 20, yaklasan_gun: 14,
  acik: { toplam_kalem: 900, acik_kalem: 706, hic_gelmedi: 600, eksik: 106, onay_yok: 0, termin_bos: 0 },
  kuyruklar: {
    gelecek: { durum: 'hesaplandi', sayi: 3, tutar_try: 3000, tedarikci: 2 },
    gecikmis: { durum: 'hesaplandi', sayi: 706, tutar_try: 706500, tedarikci: 40 },
    fatura: { durum: 'hesaplandi', sayi: 5, fazla_try: 10, eksik_try: 5, alt: { fiyat: { sayi: 1 }, miktar: { sayi: 2 }, faturasiz: { sayi: 1 }, fiyatsiz: { sayi: 1 } } },
    baglanti: { durum: 'hesaplandi', sayi: 0, acik_kural: 0, kapali_kural: 0, kurallar: {} },
  },
}
const K = (anahtar: string, ad: string, grup: string) => ({
  anahtar, ad, grup, tur: 'metin', varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false,
})
const KATALOG = {
  tablo: 'kalemler',
  gruplar: [{ anahtar: 'siparis', ad: 'Sipariş' }, { anahtar: 'tedarikci', ad: 'Tedarikçi' }],
  sutunlar: [K('order_no', 'Sipariş No', 'siparis'), K('supplier_name', 'Tedarikçi', 'tedarikci')],
}
const satir = (i: number) => ({
  item_id: i, order_id: i, order_no: `PO-${i}`, supplier_id: 7, supplier_name: 'Uyd Berk', product_name: `Uyd Ürün ${i}`, quantity: 10,
  received_qty: 0, kalan: 10, unit: 'KG', tutar_try: 1000, promised_date: '2026-09-02', gecikme_gun: 28, buyer: 'EKAYA',
})
function handler(liste: Record<string, unknown>): Handler {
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
            durum: 'hesaplandi', toplam: 706, satirlar: Array.from({ length: 50 }, (_, k) => satir(k + 1)), gruplar: [], dayanak: {},
            tablo_ozet: { satir: 706, toplam_satir: 706, toplam_try: null, kural: 'x', n: 0 },     // sunucu toplam_try'yi hep null yollar
            ...liste,
          },
        }
      case '/api/views':
        return { status: 200, body: [] }
    }
    return happyHandler(url, init)
  }
}

describe('B2 detektör (ekran) — aynı ekranda çatı "veri yok" ↔ alt bilgi sayısı yok', () => {
  for (const [ad, liste] of [
    ['tutar biliniyor (2026-10-15 vakası: tutar_try 706500, tablo_ozet.toplam_try null)', { tutar_try: 706500 }],
    ['tutar bilinmiyor (kursuz küme)', { tutar_try: null }],
  ] as const) {
    it(ad, async () => {
      mockServer(handler(liste))
      renderApp('/acik-siparisler?kuyruk=gecikmis&grupla=0')
      await screen.findByRole('grid', { name: 'Gecikmiş açık' })
      const cati = await screen.findByTestId('tablo-ozet')
      const alt = await screen.findByTestId('liste-alt-cubuk')
      await waitFor(() => expect(alt).toHaveTextContent('1–50 / 706 kalem'))
      await waitFor(() => expect(cati).not.toHaveAttribute('aria-busy'))
      expect(ihlal(cati.textContent, alt.textContent)).toBeNull()
      if (liste.tutar_try === null) {
        expect(cati).toHaveTextContent('toplam veri yok')
        expect(alt).toHaveTextContent('1–50 / 706 kalem · veri yok · tümünden')
      }
      else expect(cati).toHaveTextContent('706,5 Bin TL')
    })
  }
})
