/** m29c: Nakliye analizi — malın yüzdesi TEK tanım (başlık = şerit = tablo satırları + Diğer = Toplam) ve 390 dar kart. */
import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { nakliyeCumlesi, oranDetay, tedarikciSatirlari } from '../pages/NakliyePage'
import { parseNakliyeAnalizi } from '../pages/satinalma/nakliye'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'

const ok = (body: unknown) => ({ status: 200, body })

// Uydurma: iki satır + "Diğer 1" = Toplam (kesin 100 + 50 + 30 = 180 · mal 1.000 + 2.000 + 3.000 = 6.000 → %3,0)
const A = {
  kural_tanimli: true, neden: null, veri_yok: false, kural: 'k', baglanti_kurali: 'b', pencere_gun: 15,
  toplam: { nakliye_try: 250, mal_try: 9000, harcama_payi_pct: 2.7, siparis_nakliyeli: 9, siparis_karma: 5, siparis_yalniz_nakliye: 4, kur_yok: 0 },
  baglanti: { kesin: { siparis: 5, nakliye_try: 180, kur_yok: 0 }, olasi: { siparis: 2, nakliye_try: 40, kur_yok: 0 }, baglanamayan: { siparis: 2, nakliye_try: 30, kur_yok: 0 } },
  ayri_odenen: { nakliyeli: { tedarikci: 3, mal_try: 6000, pay_pct: 66.67 }, nakliyesiz: { tedarikci: 1, mal_try: 3000, pay_pct: 33.33 }, kural: 'pay' },
  malin_yuzdesi: { tedarikci: 3, nakliye_try: 180, mal_try: 6000, oran_pct: 3, olasi_try: 40, baglanamayan_try: 30, kur_yok: 0, kural: 'malın yüzdesi = kesin / mal' },
  tedarikci_diger: { tedarikci: 1, nakliye_try: 30, mal_try: 3000, oran_pct: 1, olasi_try: 0, baglanamayan_try: 30, kur_yok: 0, kural: 'malın yüzdesi = kesin / mal' },
  tedarikci: [
    { supplier_id: 1, tedarikci: 'Uyd Bir', nakliye_try: 140, nakliye_kesin_try: 100, nakliye_olasi_try: 40, nakliye_baglanamayan_try: null, mal_try: 1000, oran_pct: 10, nakliye_kalem: 3, siparis_kesin: 2, siparis_olasi: 2, siparis_baglanamayan: 0 },
    { supplier_id: 2, tedarikci: 'Uyd İki', nakliye_try: 50, nakliye_kesin_try: 50, nakliye_olasi_try: null, nakliye_baglanamayan_try: null, mal_try: 2000, oran_pct: 2.5, nakliye_kalem: 2, siparis_kesin: 2, siparis_olasi: 0, siparis_baglanamayan: 0 },
  ],
  tedarikci_sayisi: 3,
  ayri_nakliyesiz_tedarikci: { sayi: 1, ilk: [{ supplier_id: 9, tedarikci: 'Uyd Dokuz', mal_try: 3000, nakliye_kalem: 0, teklif_yukleme: { nakliye_dahil: 2 } }] },
  firma: [], kategori: [], egilim: [],
  teklif_yukleme: { teklif: 0, bilinen: 0, veri_yok: true, dagilim: [] },
  basis: { kalem: 20, siparis: 12, tedarikci: 4, kur_yok: 0 },
}

const metin = (n: unknown) => {
  const { container } = render(<>{n as never}</>)
  return container.textContent ?? ''
}

describe('m29c · malın yüzdesi tek tanım', () => {
  it('başlık oranı = malin_yuzdesi; (i) payı ve paydayı ve paya girmeyenleri söyler', () => {
    const a = parseNakliyeAnalizi(A)!
    const cumle = nakliyeCumlesi(a, null, null)
    const p = cumle.find((x) => typeof x !== 'string' && x.title === 'Malın yüzdesi')
    expect(typeof p !== 'string' && p?.text).toBe('%3,0')
    expect(oranDetay(a.malinYuzdesi!)).toMatch(/kesin \/ mal · 180 \/ 6\.000 TL · olası 40 ve bağlanamayan 30 TL paya girmez/)
  })

  it('masaüstü: satırlar + Diğer = Toplam; olası ve bağlanamayan Toplam altında, oran sütunu boş', () => {
    const a = parseNakliyeAnalizi(A)!
    const s = tedarikciSatirlari(a, (r) => r.ad, 15, false)
    expect(s.map((r) => r.key)).toEqual(['1-0', '2-1', 'diger', 'toplam', 'olasi', 'bag', 'tum'])
    const kesin = [...a.tedarikci.map((r) => r.nakliyeKesin ?? 0), a.diger!.nakliye ?? 0].reduce((x, y) => x + y, 0)
    const mal = [...a.tedarikci.map((r) => r.mal ?? 0), a.diger!.mal ?? 0].reduce((x, y) => x + y, 0)
    expect([kesin, mal]).toEqual([a.malinYuzdesi!.nakliye, a.malinYuzdesi!.mal])
    const toplam = s.find((r) => r.key === 'toplam')!
    expect(toplam.cells.map(metin)).toEqual(['Toplam · 3 tedarikçi', '5 karışık sipariş', '6.000', '180', '%3,0'])
    expect(s[0]!.cells.map(metin).slice(2)).toEqual(['1.000', '100', '%10,0'])          // kesin 100, tümü 140 değil
    expect(s.find((r) => r.key === 'olasi')!.cells.map(metin).slice(2)).toEqual(['—', '40', '—'])
    expect(s.find((r) => r.key === 'tum')!.cells.map(metin)[3]).toBe('250')            // başlıktaki "ödedik" tutarı
  })

  it('390: her satır iki hücreli dar kart (ad · bağlantı | nakliye · % · mal) — tablo yana kaymaz', () => {
    const a = parseNakliyeAnalizi(A)!
    const s = tedarikciSatirlari(a, (r) => r.ad, 15, true)
    expect(s.every((r) => r.cells.length === 2)).toBe(true)
    expect(metin(s[0]!.cells[1])).toBe('100%10,0 · mal 1.000')
    expect(metin(s.find((r) => r.key === 'olasi')!.cells[1])).toBe('40paya girmez')
  })

  it('ekran: şerit "Malın yüzdesi" = başlık = Toplam satırı', async () => {
    const h: Handler = (url) => (url.pathname === '/api/analytics/nakliye' ? ok(A) : happyHandler(url, {}))
    mockServer(h)
    renderApp('/analizler/nakliye')
    const t = await screen.findByRole('region', { name: 'Tedarikçi başına nakliye' })
    const satir = within(t).getByText('Toplam · 3 tedarikçi').closest('tr')!
    expect(satir).toHaveTextContent('%3,0')
    expect(within(t).getByText('Diğer 1 tedarikçi')).toBeInTheDocument()
    const serit = within(screen.getByRole('group', { name: 'Nakliye özeti' })).getByText('Malın yüzdesi').closest('.dui-mstrip__cell')!
    expect(serit).toHaveTextContent(/Malın yüzdesi.*%3,0.*kesin nakliye · ayrı ödenenlerde/)
  })
})
