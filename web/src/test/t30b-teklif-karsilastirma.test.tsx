/**
 * Tur 30-B (Mesaj 20) — sipariş › Teklifler › "Karşılaştırmayı göster" pop-up'ı. Arayüz sıralama / en düşük / seçilene
 * göre / kur durumunu HESAPLAMAZ: sunucu çıktısını (fixture = tests/test_t30b_teklif_karsilastirma.py sipariş 1'in
 * yanıt biçimi, değerler elle hesaplı) olduğu gibi çizer. Uydurma veri.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { QueryClientProvider } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createQueryClient } from '../api/query'
import { TeklifKarsilastirmaPopup, teslimGunuHucre } from '../drawer/TeklifKarsilastirma'
import {
  dugmeDurumu,
  kurIfadesi,
  kurNotu,
  miktarNotu,
  parseTeklifKarsilastirma,
  satirSuz,
  secileneGoreMetni,
  sutunEtiketi,
  toplamMetni,
  teklifPopup,
} from '../drawer/teklifKarsilastirmaVeri'
import { mockServer } from './harness'

const sut = (o: Record<string, unknown>) => ({
  tedarikci_kodu: null,
  kur_en_az: null,
  kur_en_cok: null,
  medyan_kur: null,
  sorunlu_kur: null,
  siparis_kuru: null,
  kur_farkli: false,
  secilen: false,
  en_dusuk_sutun: false,
  termine_uyan: null,
  termin_bilinen: 0,
  odeme_vadesi: null,
  secilene_gore: null,
  secilene_gore_kalem: null,
  ...o,
})
const h = (o: Record<string, unknown>) => ({ kur: null, teklif_miktari: null, miktar_farkli: false, tarih: '2025-02-02', adet: 1, termin: null, termin_gecikme_gun: null, son_alima_gore_pct: null, ...o })
const S1 = '11|TL'
const S2 = '12|USD'
const S3 = '13|EUR'
export const YANIT = {
  siparis: { id: 1, siparis_no: 'UYD-1', para_birimi: 'TRY', kur: null, tedarikci_id: 11, tedarikci: 'Uyd Tedarikci Bir' },
  teklif_sayisi: 12,
  eslesmeyen_teklif: 1,
  kalem_sayisi: 4,
  karsilastirilabilir: 3,
  neden: null,
  tum_yerel: false,
  termin_var: false,
  secilen: S1,
  sutunlar: [
    sut({ anahtar: S2, tedarikci_id: 12, tedarikci: 'Uyd Tedarikci Iki', para_birimi: 'USD', para_birimi_ham: 'USD', yerel: false, kur_durumu: 'gecerli', kur: 30, kur_en_az: 30, kur_en_cok: 30, medyan_kur: 30, en_dusuk_sutun: true, teklif_verilen_kalem: 3, eksik_kalem: 1, toplam: 106, toplam_tl: 3180, en_dusuk_kalem: 3, secilene_gore: -20, secilene_gore_kalem: 2 }),
    sut({ anahtar: S1, tedarikci_id: 11, tedarikci: 'Uyd Tedarikci Bir', para_birimi: 'TL', para_birimi_ham: 'TRY', yerel: true, kur_durumu: 'gecerli', kur: null, secilen: true, teklif_verilen_kalem: 3, eksik_kalem: 1, toplam: 700, toplam_tl: 700, en_dusuk_kalem: 1 }),
    sut({ anahtar: S3, tedarikci_id: 13, tedarikci: 'Uyd Tedarikci Uc', para_birimi: 'EUR', para_birimi_ham: 'EUR', yerel: false, kur_durumu: 'supheli', sorunlu_kur: 0.5, teklif_verilen_kalem: 4, eksik_kalem: 0, toplam: 135, toplam_tl: null, en_dusuk_kalem: 0 }),
  ],
  satirlar: [
    {
      no: 1, kalem_id: 1, urun_id: 1, kalem: 'Uyd Urun 1', urun_kodu: 'P1', miktar: 10, birim: 'AD', istenen_termin: '2025-03-20',
      hucreler: {
        [S1]: h({ birim_fiyat: 10, para_birimi: 'TRY', tl_birim: 10, tutar: 100, tl_tutar: 100 }),
        [S2]: h({ birim_fiyat: 0.3, para_birimi: 'USD', kur: 30, tl_birim: 9, tutar: 3, tl_tutar: 90, adet: 2 }),
        [S3]: h({ birim_fiyat: 1, para_birimi: 'EUR', kur: 0.5, tl_birim: null, tutar: 10, tl_tutar: null }),
      },
      en_dusuk: [S2],
      son_alim: { birim_fiyat: 9.5, tarih: '2024-03-01', para_birimi: 'TRY', siparis_id: 7, kalem_id: 7, miktar: 13860, durum: 'hesaplandi' },
    },
    {
      no: 4, kalem_id: 4, urun_id: 4, kalem: 'Uyd Urun 4', urun_kodu: 'P4', miktar: 100, birim: 'AD', istenen_termin: null,
      hucreler: {
        [S2]: h({ birim_fiyat: 1, para_birimi: 'USD', kur: 30, tl_birim: 30, tutar: 100, tl_tutar: 3000, teklif_miktari: 1000, miktar_farkli: true }),
        [S3]: h({ birim_fiyat: 1, para_birimi: 'EUR', kur: 0.5, tl_birim: null, tutar: 100, tl_tutar: null }),
      },
      en_dusuk: [S2],
      son_alim: null,
    },
  ],
  analiz: { en_buyuk_fark: [{ kalem_id: 1, no: 1, kalem: 'Uyd Urun 1', en_dusuk_sutun: S2, en_dusuk_tl: 9, secilen_tl: 10, fark_tl: 10 }] },
  basis: { kural: { tl_karsiligi: 'TL karşılığı = birim fiyat × teklif kuru.', secilene_gore: 'Σ (tedarikçi − seçilen) × miktar, TL karşılığıyla.', en_dusuk: 'x', kur: 'y', eslesme: 'z', termin: 't' }, kur_suphe_kat: 5 },
}

afterEach(() => {
  vi.unstubAllGlobals()
  teklifPopup.kapat()
})

describe('sunucu çıktısından görünüm (hesap yok)', () => {
  const d = parseTeklifKarsilastirma(YANIT)!
  it('sıra ve işaretler sunucudan', () => {
    expect(d.sutunlar.map((c) => c.tedarikci)).toEqual(['Uyd Tedarikci Iki', 'Uyd Tedarikci Bir', 'Uyd Tedarikci Uc'])
    expect(d.sutunlar.map((c) => sutunEtiketi(c, false))).toEqual(['En düşük · TL karşılığı', 'Siparişte seçilen', null])
    expect(d.satirlar[0]!.enDusuk).toEqual([S2])
  })
  it('kur ifadesi ve (i) nedeni', () => {
    const [s2, s1, s3] = d.sutunlar
    expect(kurIfadesi(s2!)).toBe('kur 30,0000')
    expect(kurIfadesi(s1!)).toBeNull()
    expect(kurIfadesi(s3!)).toBe('kur şüpheli')
    expect(kurNotu(s3!, 5)).toMatch(/ters girilmiş olabilir \(1 TL = 0,5000 EUR\).*sıralamaya girmez/)
    expect(kurNotu({ ...s3!, kurDurumu: 'yok', sorunluKur: null }, 5)).toMatch(/^Teklifte kur değeri boş\./)
    // Tur 91-E: TL karşılığı önce sipariş günü kuruyla (teklif kuru bilgi); eski "TL karşılığı teklif kuruyla hesaplanır" metni
    // yeni kur kuralında yanlıştı — not artık kıyasta kullanılan kuru ve kaynağını yazar
    expect(kurNotu({ ...s2!, kurFarkli: true, kurKaynagi: 'siparis', kiyasKur: 31, kiyasKurEnAz: 31, kiyasKurEnCok: 31 }, 5)).toBe(
      'Teklif kuru 30,0000 (bilgi). TL karşılığı kıyas kuruyla 31,0000 hesaplandı (sipariş günü kuru: aynı firmanın aynı para birimli siparişleri, sipariş tarihine en yakın, en çok ±7 gün).',
    )
    expect(kurNotu(s2!, 5)).toBeNull()
  })
  it('alt toplamlar: TL karşılığı · kur sorunlu kendi para biriminde · seçilene göre', () => {
    const [s2, s1, s3] = d.sutunlar
    expect(toplamMetni(s2!, false)).toBe('≈ 3.180 TL')
    expect(toplamMetni(s1!, false)).toBe('700 TL')
    expect(toplamMetni(s3!, false)).toBe('kur şüpheli · 135 EUR')
    expect(secileneGoreMetni(s2!, true)).toBe('2 kalemde −20 TL')
    expect(secileneGoreMetni(s1!, true)).toBe('—')
    expect(secileneGoreMetni(s3!, true)).toBe('sıralamaya girmez')
    expect(secileneGoreMetni({ ...s2!, secileneGore: null, secileneGoreKalem: null }, true)).toBe('ortak kalem yok')
  })
  it('miktar notu, arama, düğme durumu', () => {
    expect(miktarNotu(d.satirlar[1]!.hucreler[S2]!)).toBe('1.000’den')
    expect(miktarNotu(d.satirlar[0]!.hucreler[S2]!)).toBeNull()
    expect(satirSuz(d.satirlar, 'urun 4').map((s) => s.kalemId)).toEqual([4])
    expect(satirSuz(d.satirlar, 'p1').map((s) => s.kalemId)).toEqual([1])
    expect(dugmeDurumu(d)).toEqual({ kapali: false, neden: null })
    expect(dugmeDurumu({ ...d, karsilastirilabilir: 1, neden: 'Kalemlerle eşleşen teklif tek tedarikçiden' })).toEqual({ kapali: true, neden: 'Kalemlerle eşleşen teklif tek tedarikçiden' })
    expect(dugmeDurumu(null).kapali).toBe(true)
  })
  it('kapsam dışı / bozuk yanıt okunmaz', () => {
    expect(parseTeklifKarsilastirma({ kapsam_disi: { teklif: {} } })).toBeNull()
    expect(parseTeklifKarsilastirma(null)).toBeNull()
  })
})

function ciz(yanit: unknown, props: Partial<Parameters<typeof TeklifKarsilastirmaPopup>[0]> = {}) {
  mockServer((u) => (u.pathname === '/api/orders/1/teklif-karsilastirma' ? { status: 200, body: yanit } : undefined))
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  const cb = { onKucult: vi.fn(), onKapat: vi.fn(), onTedarikci: vi.fn() }
  render(
    <QueryClientProvider client={qc}>
      <TeklifKarsilastirmaPopup orderId={1} donus={null} {...cb} {...props} />
    </QueryClientProvider>,
  )
  return cb
}

describe('pop-up çizimi', () => {
  it('sütun sırası, en düşük noktası, kur sorunlu başlık, toplamlar', async () => {
    ciz(YANIT)
    const ads = await screen.findAllByTestId('tk-sutun-ad')
    expect(ads.map((x) => x.textContent)).toEqual(['Uyd Tedarikci Iki', 'Uyd Tedarikci Bir', 'Uyd Tedarikci Uc'])
    expect(screen.getAllByTestId('tk-sutun-kur').map((x) => x.getAttribute('data-kur'))).toEqual(['gecerli', 'gecerli', 'supheli'])
    expect(screen.getAllByTestId('tk-sutun-kur')[2]!.textContent).toContain('kur şüpheli')
    const fiyat = screen.getAllByTestId('tk-fiyat')
    expect(fiyat.filter((x) => x.dataset.enDusuk).length).toBe(2)
    expect(fiyat[0]!.textContent).toContain('≈ 9,00 TL')
    expect(screen.getAllByTestId('tk-toplam').map((x) => x.textContent)).toEqual(['≈ 3.180 TL', '700 TL', 'kur şüpheli · 135 EUR'])
    expect(screen.getByText('Sipariş UYD-1 · 4 kalem · 3 tedarikçi · TL karşılığıyla')).toBeTruthy()
    expect(screen.getByText(/1\.000’den/)).toBeTruthy()
    expect(screen.getAllByText('teklif yok').length).toBe(1)
  })
  it('Esc kapatır · Küçült · tedarikçi başlığı', async () => {
    const cb = ciz(YANIT)
    await screen.findAllByTestId('tk-sutun-ad')
    fireEvent.click(screen.getByTestId('teklif-karsilastirma-kucult'))
    expect(cb.onKucult).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByTitle('Uyd Tedarikci Iki · çekmeceyi aç'))
    expect(cb.onTedarikci).toHaveBeenCalledWith(12)
    fireEvent.keyDown(screen.getByTestId('teklif-karsilastirma'), { key: 'Escape' })
    expect(cb.onKapat).toHaveBeenCalledTimes(1)
  })
  it('Tur 61: Tam ekran ↔ Pencereye dön; seçim hatırlanır, sonraki açılış tam ekran başlar', async () => {
    localStorage.removeItem('dui-modal-tam-ekran')
    ciz(YANIT)
    await screen.findAllByTestId('tk-sutun-ad')
    const pencere = screen.getByTestId('teklif-karsilastirma')
    expect(pencere.classList.contains('dui-modal--tam')).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Tam ekran' }))
    expect(pencere.classList.contains('dui-modal--tam')).toBe(true)
    expect(screen.getByRole('button', { name: 'Pencereye dön' }).getAttribute('aria-pressed')).toBe('true')
    expect(localStorage.getItem('dui-modal-tam-ekran')).toBe('1')
    cleanup()
    ciz(YANIT)
    await screen.findAllByTestId('tk-sutun-ad')
    expect(screen.getByTestId('teklif-karsilastirma').classList.contains('dui-modal--tam')).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Pencereye dön' }))
    expect(screen.getByTestId('teklif-karsilastirma').classList.contains('dui-modal--tam')).toBe(false)
    expect(localStorage.getItem('dui-modal-tam-ekran')).toBe('0')
  })
  it('tüm teklifler TL: kur bilgisi ve "TL karşılığı" ibaresi yok', async () => {
    const tl = {
      ...YANIT,
      tum_yerel: true,
      sutunlar: YANIT.sutunlar.slice(1, 2),
      satirlar: YANIT.satirlar.map((s) => ({ ...s, hucreler: { [S1]: s.hucreler[S1] }, en_dusuk: [S1] })).filter((s) => s.hucreler[S1]),
    }
    ciz(tl)
    const dlg = await screen.findByTestId('teklif-karsilastirma')
    await screen.findAllByTestId('tk-sutun-ad')
    expect(within(dlg).queryByText(/TL karşılığı/)).toBeNull()
    expect(within(dlg).queryByText(/^kur /)).toBeNull()
    expect(screen.getAllByTestId('tk-toplam').map((x) => x.textContent)).toEqual(['700 TL'])
  })
  it('Analiz sekmesi: özet ve fark tablosu', async () => {
    ciz(YANIT)
    await screen.findAllByTestId('tk-sutun-ad')
    fireEvent.click(screen.getByRole('tab', { name: /Analiz/ }))
    const an = await screen.findByTestId('tk-analiz')
    expect(within(an).getByText('Tedarikçi özeti')).toBeTruthy()
    // Tur 36-D: kalem sınırı yok — başlık toplamı yazar
    expect(within(an).getByText('Seçilenle fark · büyükten küçüğe')).toBeTruthy()
    expect(within(an).queryByRole('button', { name: /Tümünü göster/ })).toBeNull()
    expect(within(an).getByText('−20')).toBeTruthy()
  })
})

describe('ui katmanı', () => {
  it('PivotGrid ve Modal iş alanı kelimesi içermez', () => {
    for (const f of ['../ui/PivotGrid.tsx', '../ui/Dialog.tsx']) {
      const src = readFileSync(resolve(__dirname, f), 'utf8')
      expect(src).not.toMatch(/satınalma|satinalma|ürün|urun|tedarikçi|tedarikci|sipariş|siparis|firma|teklif/i)
    }
  })
})

describe('T83-C: teklif termini ve teslim günü özeti', () => {
  const terminli = () => {
    const y = structuredClone(YANIT) as typeof YANIT & Record<string, unknown>
    y.termin_var = true
    const s0 = y.satirlar[0]!.hucreler as Record<string, Record<string, unknown>>
    Object.assign(s0[S1]!, { termin: '2025-03-25', termin_gecikme_gun: 5, ticari_sartlar: { teslim_gunu: 90 } })
    Object.assign(s0[S2]!, { termin: '2025-03-11', termin_gecikme_gun: -9 })
    const dag: Record<string, [unknown[], number]> = {
      [S2]: [[{ gun: 10, kalem: 3 }], 3],
      [S1]: [[{ gun: 10, kalem: 1 }, { gun: 90, kalem: 2 }], 3],
      [S3]: [[{ gun: 20, kalem: 2 }], 4],
    }
    for (const c of y.sutunlar as Record<string, unknown>[]) {
      const [d, n] = dag[c.anahtar as string]!
      Object.assign(c, { teslim_gunu_dagilim: d, teslim_gunu_kalem: n })
    }
    return y
  }
  it('anahtar etkin · kapalıyken turuncu "+N gün" · açılınca Termin sütunu', async () => {
    ciz(terminli())
    await screen.findAllByTestId('tk-sutun-ad')
    const anahtar = screen.getByLabelText('Terminleri göster') as HTMLInputElement
    expect(anahtar.disabled).toBe(false)
    const gec = screen.getByText('+5 gün')
    expect(gec.className).toContain('dui-pivot__uyari')
    expect(screen.queryByText('-9 gün')).toBeNull()
    expect(screen.queryByText('Termin')).toBeNull()
    fireEvent.click(anahtar)
    expect(screen.getAllByText('Termin').length).toBeGreaterThan(0)
    expect(screen.queryByText('+5 gün')).toBeNull()
  })
  it('termin verisi yoksa anahtar kapalı', async () => {
    ciz(YANIT)
    await screen.findAllByTestId('tk-sutun-ad')
    expect((screen.getByLabelText('Terminleri göster') as HTMLInputElement).disabled).toBe(true)
  })
  it('teslim günü: tek değerde "N gün · x/y kalem", farklıysa "kalemlerde farklı" + dağılım ipucu', async () => {
    ciz(terminli())
    await screen.findAllByTestId('tk-sutun-ad')
    const t = screen.getAllByTestId('tk-teslim-gunu').map((x) => x.textContent)
    expect(t).toEqual(['10 gün · 3/3 kalem', 'kalemlerde farklı', '20 gün · 2/4 kalem'])
    expect(screen.getByText('kalemlerde farklı').getAttribute('title')).toBe('10 gün · 1 kalem, 90 gün · 2 kalem')
    // hangi kalemde kaç gün: fiyat hücresinin ipucu kalemin teslim gününü ve türeyen termini söyler
    const ip = screen.getAllByTestId('tk-fiyat').map((x) => x.getAttribute('title') ?? '')
    expect(ip.some((x) => /Teslim 90 gün → termin 25\.03\.2025/.test(x))).toBe(true)
    expect(ip.some((x) => x.includes('Teslim günü veri yok'))).toBe(true)
  })
  it('telefon kartı: dağılım ipucu yerine metnin içinde; kısmen boşsa veri yok kalemi sayılır', () => {
    const c = { teslimGunuDagilim: [{ gun: 10, kalem: 4 }, { gun: 90, kalem: 3 }], teslimGunuKalem: 8 } as unknown as Parameters<typeof teslimGunuHucre>[0]
    expect(teslimGunuHucre(c, true)).toBe('kalemlerde farklı: 10 gün · 4 kalem, 90 gün · 3 kalem, veri yok · 1 kalem')
    expect(teslimGunuHucre({ ...c, teslimGunuDagilim: [{ gun: 10, kalem: 6 }] }, true)).toBe('10 gün · 6/8 kalem')
    expect(teslimGunuHucre({ ...c, teslimGunuDagilim: [] })).toBeNull()
  })
})
