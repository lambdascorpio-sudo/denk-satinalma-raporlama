/**
 * karar 2026-10-04 — Ürün çekmecesi › Özet: grafik aylık ortalama kalır; altındaki liste GERÇEK alımlar ("Son alımlar":
 * her satır bir alım · tarih · tedarikçi bağlantısı · birim fiyat + para birimi/birim · önceki alıma göre). "Son fiyat ·
 * önceki alıma göre" sunucunun `ozet.son_alim` değerinden (arayüzde hesap yok). Teklif pop-up'ında en yeni teklif
 * fiyatsızsa hücre notu. Uydurma veri.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, KPIS, mockServer, renderApp } from './harness'
import { fiyatsizNotu, parseTeklifKarsilastirma } from '../drawer/teklifKarsilastirmaVeri'

const ok = (body: unknown) => ({ status: 200, body })
const URUN = {
  product: { id: 77, name: 'Uyd aroma', code: 'UA-1', category_id: 13, category_name: 'Uyd Alt' },
  abc_class: 'B',
  spend_by_year: [{ year: '2026', total_spend: 1000, order_count: 5 }],
  supplier_comparison: [],
  recent_orders: [],
  basis: {},
}
const satir = (k: number, t: string, sid: number, ad: string, f: number, o: Record<string, unknown>) => ({
  kalem_id: k, order_id: k, order_no: `UYD-${k}`, tarih: t, tedarikci_id: sid, tedarikci: ad, fiyat: f, miktar: 100,
  para_birimi: 'EUR', birim: 'KG', sinif: 'temiz', ayni_gun: 1, durum: 'hesaplandi', neden: null, pct: null, ton: null,
  onceki_kalem_id: null, onceki_fiyat: null, onceki_tarih: null, onceki_tedarikci_id: null, onceki_tedarikci: null,
  onceki_ayni_gun: 0, ...o,
})
const SON_ALIMLAR = [
  // KAPI 2026-10-04: önceki alım = önceki ALIM GÜNÜ (çok alımlı günde miktar ağırlıklı ort.); aynı gün birbiriyle kıyaslanmaz
  satir(5, '2026-09-16', 1, 'Uyd Ted Bir', 16.75, { pct: -21.6374, ton: 'iyi', onceki_fiyat: 21.375, onceki_tarih: '2026-09-09', onceki_ayni_gun: 2 }),
  satir(4, '2026-09-09', 3, 'Uyd Ted Uc', 26, { ayni_gun: 2, pct: -19.5046, ton: 'iyi', onceki_kalem_id: 2, onceki_fiyat: 32.3, onceki_tarih: '2026-05-11', onceki_ayni_gun: 1 }),
  satir(3, '2026-09-09', 1, 'Uyd Ted Bir', 16.75, { ayni_gun: 2, pct: -48.1424, ton: 'iyi', onceki_kalem_id: 2, onceki_fiyat: 32.3, onceki_tarih: '2026-05-11', onceki_ayni_gun: 1 }),
  satir(2, '2026-05-11', 2, 'Uyd Ted Iki', 32.3, { pct: 92.8358, ton: 'kotu', onceki_kalem_id: 1, onceki_fiyat: 16.75, onceki_tarih: '2026-04-28', onceki_ayni_gun: 1 }),
  satir(1, '2026-04-28', 1, 'Uyd Ted Bir', 16.75, { durum: 'ilk_alim', neden: 'ilk alım · önceki yok' }),
]
const FIYAT = {
  seriler: [
    {
      anahtar: '1|EUR|KG', firma: 'UF', para_birimi: 'EUR', birim: 'KG', grafik: true,
      ozet: { alim: 5, olcekte: 5, agirlikli_ort: 20, son: { tarih: '2026-09-16', fiyat: 16.75, durum: 'hesaplandi', pct: -21.6374, ton: 'iyi', onceki_fiyat: 21.375 }, son_alim: SON_ALIMLAR[0] },
      son_alimlar: SON_ALIMLAR,
      alimlar: [], gunler: [],
      degisim: [{ tarih: '2026-09-09', fiyat: 21.375, durum: 'hesaplandi', pct: 27.6, ton: 'kotu' }, { tarih: '2026-09-16', fiyat: 16.75, durum: 'hesaplandi', pct: -21.6374, ton: 'iyi' }],
      aylik: [{ ay: '2026-04', fiyat: 16.75, alim: 1 }, { ay: '2026-05', fiyat: 32.3, alim: 1 }, { ay: '2026-09', fiyat: 19.83, alim: 3 }],
      tedarikciler: [], teklif: { durum: 'teklif_yok' },
    },
  ],
  basis: { notr_esik_pct: 2, haric: {} },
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
      case '/api/analytics/product/77':
        return ok(URUN)
      case '/api/products/77/fiyat-gecmisi':
        return ok(FIYAT)
    }
    return undefined
  })
}

describe('Ürün Özet: Son alımlar (gerçek alımlar) + önceki alıma göre', () => {
  it('liste her satır bir alım: tarih · tedarikçi · fiyat EUR/KG · önceki alıma göre; önceki gün ortalaması açıkça yazılır', async () => {
    sunucu()
    renderApp('/ozet?cekmece=urun:77')
    const liste = await screen.findByRole('list', { name: 'Son alımlar' })
    const satirlar = within(liste).getAllByRole('listitem').map((li) => li.textContent ?? '')
    expect(satirlar).toHaveLength(3)
    expect(satirlar[0]).toMatch(/16\.09\.2026 · Uyd Ted Bir · 16,75 EUR\/KG · önceki alıma göre −%21,6 \(önceki gün 09\.09\.2026 · 2 alım ort\. 21,38\)/)
    expect(satirlar[1]).toMatch(/09\.09\.2026 · Uyd Ted Uc · 26,00 EUR\/KG · önceki alıma göre −%19,5 \(önceki alım 11\.05\.2026\)/)
    expect(satirlar[2]).toMatch(/09\.09\.2026 · Uyd Ted Bir · 16,75/)
    expect(screen.queryByRole('list', { name: 'Değişim noktaları' })).toBeNull()
    expect(screen.getByRole('heading', { name: /Son alımlar/ })).toBeInTheDocument()
  })

  it('Son fiyat kutusu sunucunun son_alim değerini yazar; önceki gün çok alımlıysa bunu söyler', async () => {
    sunucu()
    renderApp('/ozet?cekmece=urun:77')
    const serit = await screen.findByRole('group', { name: 'Ürün üst şerit' })
    await waitFor(() => expect(serit.textContent).toMatch(/önceki alıma göre −%21,6 · önceki gün 2 alım ort\./))
  })

  it('tedarikçi adı Varlık bağlantısı; "Tümü" Fiyat geçmişi sekmesine', async () => {
    sunucu()
    renderApp('/ozet?cekmece=urun:77')
    const liste = await screen.findByRole('list', { name: 'Son alımlar' })
    fireEvent.click(within(liste).getAllByRole('button', { name: 'Uyd Ted Uc' })[0]!)
    await waitFor(() => expect(screen.getByTestId('location').textContent).toMatch(/tedarikci(:|%3A)3/))
    fireEvent.click(screen.getByRole('button', { name: /Tümü/ }))
    await waitFor(() => expect(screen.getByRole('tab', { name: /Fiyat geçmişi/, selected: true })).toBeInTheDocument())
  })
})

describe('Teklif pop-up: en yeni teklif fiyatsızsa hücre notu', () => {
  it('daha_yeni_fiyatsiz → "daha yeni teklif fiyatsız"; yoksa not yok', () => {
    const h = (o: Record<string, unknown>) => ({ birim_fiyat: 9, para_birimi: 'TRY', kur: null, tl_birim: 9, tutar: 90, tl_tutar: 90, teklif_miktari: null, miktar_farkli: false, tarih: '2025-02-01', adet: 2, termin: null, termin_gecikme_gun: null, son_alima_gore_pct: null, ...o })
    const d = parseTeklifKarsilastirma({
      siparis: { id: 1 }, sutunlar: [{ anahtar: '12|TL', tedarikci_id: 12, tedarikci: 'Uyd T', para_birimi: 'TL', yerel: true, kur_durumu: 'gecerli' }],
      satirlar: [
        { no: 1, kalem_id: 1, urun_id: 1, kalem: 'Uyd Urun', miktar: 10, hucreler: { '12|TL': h({ daha_yeni_fiyatsiz: 1 }) }, en_dusuk: [] },
        { no: 2, kalem_id: 2, urun_id: 2, kalem: 'Uyd Urun 2', miktar: 5, hucreler: { '12|TL': h({ birim_fiyat: null, adet: 1 }) }, en_dusuk: [] },
      ],
    })!
    expect(fiyatsizNotu(d.satirlar[0]!.hucreler['12|TL']!)).toBe('daha yeni teklif fiyatsız')
    expect(fiyatsizNotu(d.satirlar[1]!.hucreler['12|TL']!)).toBeNull()
  })
})
