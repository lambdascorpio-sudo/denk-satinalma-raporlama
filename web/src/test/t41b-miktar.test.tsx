/**
 * Tur 41 B — miktar aşama 1 (ekran tarafı): ürün çekmecesi Özet şeridi (son alım miktarı + alım sıklığı), Son alımlar
 * listesinde miktar, Siparişler sekmesinde YUVARLAMASIZ miktar + birim, Tedarikçiler sekmesinde miktar ağırlıklı
 * ortalama (birim bazında satır); liste/çekmece okuyucuları miktar alanlarını taşır; farklı birim toplanmaz (boş).
 * Hesap sunucuda (tests/test_t41b_miktar.py); burada yalnız okunan ve yazılan. Uydurma veri.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, KPIS, mockServer, renderApp } from './harness'
import { fmtSayi } from '../ui'
import { parseFiyatGecmisi } from '../drawer/UrunFiyat'
import { urunSiparisMiktari } from '../drawer/UrunCekmece'
import { alimMiktari, siklikAlt } from '../drawer/UrunSekmeleri'
import { parseUrunRow } from '../pages/urunler/veri'
import { urunMiktarMetni, urunSatiri } from '../pages/satinalma/veri'
import { parseTedarikciTeklifleri } from '../drawer/TedarikciCekmece'
import { miktarCifti, parseFiyat } from '../pages/FiyatPage'

const ok = (body: unknown) => ({ status: 200, body })
const URUN = {
  product: { id: 78, name: 'Uyd toz', code: 'UT-1', category_id: 13, category_name: 'Uyd Alt' },
  abc_class: 'A',
  spend_by_year: [{ year: '2026', total_spend: 1000, order_count: 3 }],
  supplier_comparison: [
    { supplier_id: 1, supplier_name: 'Uyd Ted Bir', currency: 'TL', unit: 'KG', order_count: 2, total_spend: 500, min_price: 10, max_price: 12, avg_price: 10.5, avg_price_n: 2 },
    { supplier_id: 1, supplier_name: 'Uyd Ted Bir', currency: 'TL', unit: 'AD', order_count: 1, total_spend: 500, min_price: 50, max_price: 50, avg_price: 50, avg_price_n: 1 },
  ],
  recent_orders: [],
  basis: {},
}
const alim = (k: number, t: string, miktar: number | null, o: Record<string, unknown> = {}) => ({
  kalem_id: k, order_id: k, order_no: `UYD-${k}`, tarih: t, tedarikci_id: 1, tedarikci: 'Uyd Ted Bir', fiyat: 10, miktar,
  miktar_sinif: 'temiz', para_birimi: 'TL', birim: 'KG', sinif: 'temiz', ayni_gun: 1, durum: 'ilk_alim', neden: 'ilk alım · önceki yok',
  pct: null, ton: null, onceki_kalem_id: null, onceki_fiyat: null, onceki_tarih: null, onceki_tedarikci_id: null, onceki_tedarikci: null,
  onceki_ayni_gun: 0, ...o,
})
const SON = [alim(3, '2026-09-10', 2.5, { miktar_sinif: 'supheli' }), alim(2, '2026-08-01', 1200), alim(1, '2026-07-01', null)]
const FIYAT = {
  seriler: [
    {
      anahtar: '1|TL|KG', firma: 'UF', para_birimi: 'TL', birim: 'KG', grafik: true,
      ozet: {
        alim: 3, olcekte: 3, agirlikli_ort: 10, son: null, son_alim: SON[0],
        siklik: { alim_gunu: 3, ilk_alim: '2026-07-01', son_alim: '2026-09-10', ort_aralik_gun: 35.5, son_alimdan_gun: 12, referans_tarih: '2026-09-22', neden: null },
      },
      son_alimlar: SON, alimlar: [], gunler: [], degisim: [], aylik: [{ ay: '2026-09', fiyat: 10, alim: 1 }], tedarikciler: [], teklif: { durum: 'teklif_yok' },
    },
  ],
  basis: { notr_esik_pct: 2, haric: {} },
}
const SIPARIS = {
  data: [
    { item_id: 11, id: 5, order_no: 'UYD-5', donem_tarihi: '2026-09-10', supplier_id: 1, supplier_name: 'Uyd Ted Bir', quantity: 2.5, unit: 'KG', unit_price: 10, amount_excl_tax: 25, currency: 'TL' },
    { item_id: 12, id: 6, order_no: 'UYD-6', donem_tarihi: '2026-08-01', supplier_id: 1, supplier_name: 'Uyd Ted Bir', quantity: 0.125, unit: null, unit_price: 10, amount_excl_tax: 1.25, currency: 'TL' },
  ],
  total: 2,
  limit: 15,
  offset: 0,
}

function sunucu() {
  mockServer((u) => {
    switch (u.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/kpis':
        return ok(KPIS)
      case '/api/analytics/companies':
        return ok([])
      case '/api/analytics/product/78':
        return ok(URUN)
      case '/api/analytics/product/78/siparisler':
        return ok(SIPARIS)
      case '/api/products/78/fiyat-gecmisi':
        return ok(FIYAT)
    }
    return undefined
  })
}

describe('Tur 41 B: biçim ve okuyucular', () => {
  it('fmtSayi yuvarlamaz (2,5 → "2,5"; 0,125 → "0,125"; 1200 → "1.200"); veri yok null', () => {
    expect([fmtSayi(2.5), fmtSayi(0.125), fmtSayi(1200), fmtSayi(null)]).toEqual(['2,5', '0,125', '1.200', null])
  })
  it('Siparişler miktar hücresi: yuvarlamasız + birim; birim yoksa yalnız sayı', () => {
    expect(urunSiparisMiktari({ quantity: 2.5, unit: 'KG' })).toBe('2,5 KG')
    expect(urunSiparisMiktari({ quantity: 0.125, unit: null })).toBe('0,125')
    expect(urunSiparisMiktari({ quantity: null, unit: 'KG' })).toBeNull()
  })
  it('fiyat geçmişi okuyucusu son alım miktarını, 10× miktar işaretini ve alım sıklığını taşır', () => {
    const d = parseFiyatGecmisi(FIYAT)!
    const s = d.seriler[0]!
    expect(s.sonAlim?.miktar).toBe(2.5)
    expect(s.sonAlim?.miktarSinif).toBe('supheli')
    expect(s.siklik).toEqual({ alimGunu: 3, ortAralikGun: 35.5, sonAlimdanGun: 12, referansTarih: '2026-09-22', neden: null })
    expect(alimMiktari(s.sonAlimlar[0]!)).toBe('2,5 KG (10× şüpheli miktar)')
    expect(alimMiktari(s.sonAlimlar[2]!)).toBe('yok')
    expect(siklikAlt(s)).toBe('son alımdan bu yana 12 gün')
    expect(siklikAlt({ ...s, siklik: { alimGunu: 1, ortAralikGun: null, sonAlimdanGun: 4, referansTarih: null, neden: 'tek alım günü — aralık hesaplanmaz' } })).toBe(
      'tek alım günü — aralık hesaplanmaz · son alımdan bu yana 4 gün',
    )
  })
  it('Ürünler satırı miktar alanlarını okur; tedarikçi ürün satırında karışık birim boş kalır', () => {
    const r = parseUrunRow({ product_id: 5, name: 'U', quantity: null, quantity_unit: null, quantity_reason: 'birim_karisik', last_quantity: 3, last_quantity_unit: 'AD', last_quantity_class: 'temiz' })!
    expect([r.quantity, r.quantityReason, r.lastQuantity, r.lastQuantityUnit]).toEqual([null, 'birim_karisik', 3, 'AD'])
    expect(urunMiktarMetni(urunSatiri({ product_id: 1, quantity: 1200.5, quantity_unit: 'KG' }))).toBe('1.200,5 KG')
    expect(urunMiktarMetni(urunSatiri({ product_id: 1, quantity: null, quantity_unit: null, quantity_reason: 'birim_karisik' }))).toBeNull()
  })
  it('tedarikçi teklif satırı miktar + birim; Fiyat sayfası liste ve kardeş satırı miktarı', () => {
    const t = parseTedarikciTeklifleri({ data: [{ key: 'k', miktar: 4, birim: 'AD', miktar_neden: null }] })!
    expect([t.satirlar[0]!.miktar, t.satirlar[0]!.birim]).toEqual([4, 'AD'])
    const f = parseFiyat({ kardes: { satirlar: [{ product_id: 1, unit: 'AD', pahali_miktar: 5, ucuz_miktar: 20 }] }, suphe: { liste: [{ item_id: 1, quantity: 1.5, unit: 'KG' }] } })!
    expect([f.sister.rows[0]!.unit, f.sister.rows[0]!.highQty, f.sister.rows[0]!.lowQty]).toEqual(['AD', 5, 20])
    expect([f.suspect.list[0]!.quantity, f.suspect.list[0]!.unit]).toEqual([1.5, 'KG'])
    expect(miktarCifti(5, 20, 'AD')).toBe('5 / 20 AD')
    expect(miktarCifti(null, 20, 'AD')).toBe('— / 20 AD')
  })
})

describe('Tur 41 B: ürün çekmecesi ekranı', () => {
  it('Özet şeridi: son alım miktarı + birim (yuvarlanmaz, 10× işareti) ve alım sıklığı veri tarihine göre', async () => {
    sunucu()
    renderApp('/ozet?cekmece=urun:78')
    const serit = await screen.findByRole('group', { name: 'Ürün üst şerit' })
    await waitFor(() => expect(serit.textContent).toMatch(/Son alım miktarı\s*2,5\s*KG/))
    expect(serit.textContent).toMatch(/10× şüpheli miktar/)
    expect(serit.textContent).toMatch(/ortalama 35,5 günde bir/)
    expect(serit.textContent).toMatch(/son alımdan bu yana 12 gün/)
    const liste = await screen.findByRole('list', { name: 'Son alımlar' })
    const satirlar = within(liste).getAllByRole('listitem').map((li) => li.textContent ?? '')
    expect(satirlar[0]).toMatch(/miktar 2,5 KG \(10× şüpheli miktar\)/)
    expect(satirlar[1]).toMatch(/miktar 1\.200 KG/)
  })

  it('Siparişler sekmesi: miktar yuvarlanmaz ve birimiyle yazılır', async () => {
    sunucu()
    renderApp('/ozet?cekmece=urun:78')
    fireEvent.click(await screen.findByRole('tab', { name: /Siparişler/ }))
    const tablo = await screen.findByRole('grid', { name: 'Ürünün sipariş kalemleri' })
    await waitFor(() => expect(tablo.textContent).toMatch(/2,5 KG/))
    expect(tablo.textContent).toMatch(/0,125/)
  })

  it('Tedarikçiler sekmesi: ortalama birim fiyat birim bazında satır (KG ve AD ayrı)', async () => {
    sunucu()
    renderApp('/ozet?cekmece=urun:78')
    fireEvent.click(await screen.findByRole('tab', { name: /Tedarikçiler/ }))
    const tablo = await screen.findByRole('grid', { name: 'Ürünün tedarikçileri' })
    await waitFor(() => expect(tablo.textContent).toMatch(/10,50 TL \/ KG/))
    expect(tablo.textContent).toMatch(/50,00 TL \/ AD/)
  })
})
