/**
 * Tur 27-A — kur dayanağı dürüst metin + içe aktarma kur sağlaması (uydurma veri).
 * Eski metin "kur yok ya da 1,0 — çevrilmeden toplandı" YANLIŞTI: sunucu (metrikler.spend_sql) kur yok kalemi toplama
 * KATMAZ. Yeni metin: çevrilen N kalem (kalemin kendi kuru) + kur yok M kalem toplama girmedi + hariç tutar (kendi pb).
 */
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { render, screen } from '@testing-library/react'
import { harcamaNotlari, kurYokMetni, kurYokNotu, parseKpis, parseKurYokTutar } from '../pages/ozet/veri'
import { parseSihirbaz } from '../pages/iceriAktar/sihirbaz'
import { KurKarti, saglamaOzeti } from '../pages/iceriAktar/EslemeSihirbazi'
import { parseOrderDetail } from '../pages/satinalma/veri'

const KPIS = {
  total_spend: 507,
  basis: {
    item_count: 6,
    total_spend: {
      n: 6, missing_amount: 0, non_try_items: 4, missing_rate: 3,
      kur_yok_tutar: [{ para_birimi: 'EUR', tutar: 5, kalem: 1 }, { para_birimi: 'USD', tutar: 2061.22, kalem: 2 }],
    },
  },
}

describe('T27A Özet harcama dayanağı', () => {
  it('kur yok tutarı para birimi kırılımıyla, TL karşılığı yazılmaz', () => {
    const k = parseKpis(KPIS)
    expect(k.basis!.spend.kurYokTutar).toEqual([{ paraBirimi: 'EUR', tutar: 5, kalem: 1 }, { paraBirimi: 'USD', tutar: 2061.22, kalem: 2 }])
    expect(kurYokMetni(k.basis!.spend.kurYokTutar)).toBe('5,00 EUR · 2.061,22 USD')
    expect(kurYokNotu(k.basis!.spend)).toBe('3 kalemde kur yok ya da geçersiz/şüpheli (boş ya da ≤1,0) — toplama girmedi: 5,00 EUR · 2.061,22 USD.')
  })

  it('notlar dürüst: çevrilen = döviz − kur yok; "çevrilmeden toplandı" ve "sipariş kuru" yok', () => {
    const notlar = harcamaNotlari(parseKpis(KPIS).basis!.spend)
    expect(notlar.map((n) => n.count)).toEqual([1, 3])
    const metin = notlar.map((n) => n.text).join(' | ')
    expect(metin).toContain('kalemin kendi kuruyla')
    expect(metin).toContain('toplama GİRMEDİ')
    expect(metin).toContain('2.061,22 USD')
    expect(metin).not.toContain('çevrilmeden toplandı')
    expect(metin).not.toContain('sipariş kuru')
  })

  it('eski sunucu (alan yok) → boş liste, metin uydurulmaz', () => {
    expect(parseKurYokTutar(undefined)).toEqual([])
    expect(parseKurYokTutar([{ tutar: 3 }])).toEqual([])
  })
})

const SIH = {
  saglama: {
    carpim: { durum: 'hesaplandi', tutan: 10, toplam: 10, atlanan: 0, ornekler: [], sutunlar: {} },
    tarih: { min: null, max: null, supheli: [] },
    toplam: null,
    kur: {
      durum: 'hesaplandi', neden: null, tl_karsiligi: 1500,
      para_birimleri: [{ para_birimi: 'TL', satir: 8, tutar: 1000, tl_karsiligi: 1000, cevrilemeyen_tutar: 0, kur: null },
        { para_birimi: 'USD', satir: 2, tutar: 12.5, tl_karsiligi: 500, cevrilemeyen_tutar: 0, kur: { gecerli: 2, min: 40, medyan: 40, maks: 40 } }],
      cevrilemeyen: [] as unknown[], uyarilar: [] as unknown[],
    },
  },
  kayit_karti: [],
}

describe('T27A kur sağlaması', () => {
  it('sakin durum sessiz; uyarı varsa tek satır "kur kontrol bekliyor"', () => {
    expect(saglamaOzeti(parseSihirbaz(SIH)!, 'guncel')).toMatchObject({ durum: 'tutuyor' })
    const s = structuredClone(SIH)
    s.saglama.kur.uyarilar = [{ tur: 'doviz_kur_yok', satir: 2, metin: '2 döviz satırında kur boş, ≤0 ya da 1,0 — TL toplamına GİRMEZ' }]
    s.saglama.kur.cevrilemeyen = [{ para_birimi: 'USD', tutar: 2061.22 }]
    const sih = parseSihirbaz(s)!
    expect(saglamaOzeti(sih, 'guncel')).toEqual({ metin: 'Sağlama: kur kontrol bekliyor', ton: 'uyari', durum: 'kur' })
    render(<KurKarti kur={sih.saglama.kur!} />)
    expect(screen.getByTestId('kur-ozet').dataset.durum).toBe('uyari')
    expect(screen.getByTestId('kur-cevrilemeyen').textContent).toContain('2.061,22 USD')
    expect(screen.getAllByTestId('kur-uyari')).toHaveLength(1)
  })

  it('eski sunucu (kur bloğu yok) → null, kart gizli', () => {
    const s = structuredClone(SIH) as { saglama: Record<string, unknown> }
    delete s.saglama.kur
    expect(parseSihirbaz(s)!.saglama.kur).toBeNull()
  })
})

// Tur 29-B: TL testi sunucunun para birimi eş anlamlı listesinden (`yerel`) gelir; istemcide sabit TL listesi kalmaz
describe('T29B yerel (TL) bilgisi sunucudan', () => {
  it('sipariş + kalem: yerel, kalemin kendi para birimi ve kuru ayrıştırılır', () => {
    const o = parseOrderDetail({
      order: { id: 1, order_no: 'Y-1', currency: 'Türk Lirası', exchange_rate: null, yerel: true },
      items: [
        { id: 11, amount_excl_tax: 20, kalem_para_birimi: '€', kalem_kur: 35.5, yerel: false },
        { id: 12, amount_excl_tax: 10, kalem_para_birimi: 'Türk Lirası', kalem_kur: null, yerel: true },
        { id: 13, amount_excl_tax: 5 },
      ],
    })!
    expect(o.yerel).toBe(true)
    expect(o.items.map((i) => [i.yerel, i.currency, i.exchangeRate])).toEqual([[false, '€', 35.5], [true, 'Türk Lirası', null], [null, null, null]])
  })
  it('çekmecelerde sabit /^(TL|TRY)$/ testi yok', () => {
    const oku = (ad: string) => readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), `../drawer/${ad}`), 'utf8')
    for (const ad of ['KalemCekmece.tsx', 'SiparisCekmece.tsx']) expect(oku(ad)).not.toMatch(/\(TL\|TRY\)/)
  })
})
