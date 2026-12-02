/**
 * Tur 94-C son paket (arayüz): B1 Şirket adı tek satır · B2 "Tüm dönemler"de önceki dönem rozeti/cümle eki yok ·
 * B3 dönem isteyen hazır rapor "Tüm dönemler"de boş tablo yerine dönem seçtiren boş durum ·
 * A5 Siparişler "Zamanında ve tam" / Tedarikçiler "Teslim güvenilirliği" sunucu OTIF değerine bağlı.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { bilgiMetni, happyHandler, mockServer, renderApp, type Handler } from './harness'
import { KpiCard, KpiTile } from '../ui'
import { buildComparison, buildDecision, donemsizKiyas } from '../pages/ozet/karar'
import { donemGerekliNedeni, hazirOku } from '../pages/raporlar/hazir'
import type { Kpis } from '../pages/ozet/veri'
import { otifKarti, siparisKartlari, type OtifDurumu } from '../pages/SiparislerPage'
import { tedarikciKartlari } from '../pages/TedarikcilerPage'
import { parseOzetEk } from '../pages/satinalma/yapisal'

const metin = (parts: ReturnType<typeof buildDecision>) => parts.map((p) => (typeof p === 'string' ? p : p.text)).join('')

describe('B1 — Ayarlar › Sistem: Şirket adı kutusu + Kaydet tek satır', () => {
  it('form sayfa sınıfını taşır; sınıf satır kırmaz, kutu esner, düğme daralmaz', () => {
    const tsx = readFileSync(resolve(__dirname, '../pages/ayarlar/Sistem.tsx'), 'utf8')
    expect(tsx).toContain('className="dui-toolbar dui-ayar-sirket-adi"')
    const css = readFileSync(resolve(__dirname, '../styles/app.css'), 'utf8')
    const kural = (sel: string) => new RegExp(`${sel.replace(/[.>]/g, (c) => `\\${c}`)}\\s*\\{([^}]*)\\}`).exec(css)?.[1] ?? ''
    expect(kural('.dui-ayar-sirket-adi')).toMatch(/flex-wrap:\s*nowrap/)
    expect(kural('.dui-ayar-sirket-adi > .dui-textinput')).toMatch(/width:\s*auto/)
    expect(kural('.dui-ayar-sirket-adi > .dui-btn')).toMatch(/flex:\s*none/)
  })
})

describe('B2 — "Tüm dönemler"de önceki dönem kavramı yok', () => {
  const kpis = { spend: 1_000_000 } as unknown as Kpis

  it('yıl seçili değil → donemsiz; rozet gizli, cümlede "(önceki dönem: veri yok)" yok', () => {
    const cmp = buildComparison(null, null, null, null, null)
    expect(cmp.donemsiz).toBe(true)
    expect(donemsizKiyas(cmp, { available: false, reason: cmp.reason })).toEqual({ available: false, reason: cmp.reason, gizli: true })
    const s = metin(buildDecision({ yil: null, kpis, comparison: cmp, flows: null, risk: null, filtered: false }))
    expect(s).toContain('Tüm dönemler harcaması')
    expect(s).not.toMatch(/önceki (dönem|yıl)/)
  })

  it('yıl seçili değil + tek yıl verisi (kilitli) → yine donemsiz, cümle eki yok', () => {
    const cmp = buildComparison(null, null, null, null, null, true)
    expect(cmp.donemsiz).toBe(true)
    expect(metin(buildDecision({ yil: null, kpis, comparison: cmp, flows: null, risk: null, filtered: false }))).not.toMatch(/önceki (dönem|yıl)/)
  })

  it('dönem seçili ve önceki dönemde veri yok → rozet ve cümle eki KALIR (eski davranış)', () => {
    const cmp = buildComparison(2026, [{ month: '2026-02', spend: 5, orders: 2 }] as never, [], null, null)
    expect(cmp.donemsiz).toBeFalsy()
    const c = donemsizKiyas(cmp, { available: false, reason: cmp.reason })
    expect(c).toEqual({ available: false, reason: cmp.reason })
    expect(metin(buildDecision({ yil: 2026, kpis, comparison: cmp, flows: null, risk: null, filtered: false }))).toContain('(önceki dönem: veri yok)')
    const { container } = render(<KpiTile label="Harcama" value="5" compare={c} />)
    expect(container).toHaveTextContent('önceki dönem: veri yok')
  })

  it('KpiTile gizli → "önceki dönem: veri yok" rozeti çizilmez', () => {
    const { container } = render(<KpiTile label="Harcama" value="5" compare={{ available: false, reason: 'x', gizli: true }} />)
    expect(container).not.toHaveTextContent('önceki dönem: veri yok')
    expect(container.querySelector('.dui-kpi__prev')).toBeNull()
  })
})

// ── B3 ───────────────────────────────────────────────────────────────────────
const DONEM_SECIN = 'yıl ya da tarih aralığı seçilmedi — iki dönemi karşılaştırmak için birini seçin'
const hazirRapor = (yil: number | null) => ({
  id: 'kategori-degisim', konu: 'harcama', soru: 'Hangi kategoride harcama arttı ya da azaldı?', aciklama: '', cevap: '', aralik: true,
  sayilar: yil
    ? [{ anahtar: 'simdi', ad: 'Seçili dönem harcaması', deger: 120, birim: 'TL', kural: null, n: 3, neden: null }]
    : [{ anahtar: 'simdi', ad: 'Seçili dönem harcaması', deger: null, birim: 'TL', kural: null, n: null, neden: DONEM_SECIN }],
  tablo: {
    sutunlar: [{ anahtar: 'kategori', baslik: 'Kategori', tur: 'text' }],
    satirlar: yil ? [{ kategori: 'Hammadde', kayit: null }] : [],
    kayit_sutun: null, toplam: null, satir_sayisi: yil ? 1 : 0, kesildi: false,
  },
  grafik: null,
  dayanak: {
    kayit: 0, kur_yok: 0, kapsam_notu: null, notlar: [], uygulanmayan_suzgecler: [],
    veri_yok: yil ? [] : [{ anahtar: 'simdi', ad: 'Seçili dönem harcaması', neden: DONEM_SECIN }, { anahtar: 'tablo', ad: 'Tablo', neden: 'veri yok' }],
  },
  kapsam: { yil, firma: null, f: [] }, motor_tanimi: null, kilit: null,
})
const b3Handler: Handler = (url, init) => {
  if (url.pathname === '/api/raporlar/hazir/kategori-degisim') {
    const y = url.searchParams.get('year')
    return { status: 200, body: hazirRapor(y ? Number(y) : null) }
  }
  if (url.pathname === '/api/analytics/monthly-trend')
    return { status: 200, body: [{ month: '2025-05', total_spend: 5, order_count: 2 }, { month: '2026-02', total_spend: 5, order_count: 2 }] }
  return happyHandler(url, init)
}

describe('B3 — dönem isteyen hazır rapor "Tüm dönemler"de dönem seçtirir', () => {
  it('saf: neden yalnız tablo boş + hiçbir sayı yok + sunucu "seçilmedi" dediğinde döner', () => {
    const tum = hazirOku(hazirRapor(null))
    const secili = hazirOku(hazirRapor(2026))
    expect(tum && donemGerekliNedeni(tum)).toBe(DONEM_SECIN)
    expect(secili && donemGerekliNedeni(secili)).toBeNull()
    const gercekBos = hazirOku({ ...hazirRapor(null), dayanak: { ...hazirRapor(null).dayanak, veri_yok: [{ anahtar: 'simdi', ad: 'x', neden: 'veri yok' }] } })
    expect(gercekBos && donemGerekliNedeni(gercekBos)).toBeNull()
  })

  it('ekran: boş tablo yerine "Dönem seçin" + sunucu nedeni + son yılı açan düğme; düğme yılı seçer, tablo gelir', async () => {
    const { calls } = mockServer(b3Handler)
    renderApp('/raporlar/hazir/kategori-degisim')
    const bos = await screen.findByTestId('donem-secin')
    expect(bos).toHaveTextContent('Dönem seçin')
    expect(bos).toHaveTextContent(DONEM_SECIN)
    expect(screen.queryByText('Tablo için veri yok')).toBeNull()
    fireEvent.click(await screen.findByRole('button', { name: '2026 yılını göster' }))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('yil=2026'))
    await waitFor(() => expect(calls.some((c) => c.path === '/api/raporlar/hazir/kategori-degisim' && c.search.includes('year=2026'))).toBe(true))
    expect(await screen.findByText('Hammadde')).toBeInTheDocument()
    expect(screen.queryByTestId('donem-secin')).toBeNull()
  })
})

describe('A5 — Zamanında ve tam / Teslim güvenilirliği kartı sunucu değerine bağlı (kilit yalnız termin yoksa)', () => {
  const ek = (zamaninda: unknown) => parseOzetEk({ teslim: { zamaninda }, acik_taahhut: {} })!.zamaninda
  const durum = (z: OtifDurumu['zamaninda'], ek2: Partial<OtifDurumu> = {}): OtifDurumu => ({ yukleniyor: false, hata: false, zamaninda: z, daraltma: null, ...ek2 })
  const DEGER = ek({ pct: 87.5, zamaninda_kalem: 35, degerlendirilen_kalem: 40 })
  const sip = (otif?: OtifDurumu) => siparisKartlari({ tum: null, late: null, inv: null, loading: false, tab: 'tum', onFilter: () => {}, lock: 'KILIT', otif }).find((c) => c.id === 'zamaninda')!
  const ted = (otif?: OtifDurumu) => tedarikciKartlari({ oz: null, loading: false, tekKaynakEtkin: false, onTekKaynak: () => {}, lock: 'KILIT', otif }).find((c) => c.id === 'teslim-guvenilirligi')!

  it('değer varken sayı + kaç kalemden hesaplandığı; iki sayfa aynı kart', () => {
    for (const kart of [sip(durum(DEGER)), ted(durum(DEGER))]) {
      expect(kart.state).toBeUndefined()
      const { container, unmount } = render(<KpiCard {...kart} />)
      expect(screen.getByRole('article')).toHaveTextContent('%87,5kalem')
      expect(bilgiMetni(container)).toContain('35 / 40 kalem · termininde ve tam')
      expect(container).not.toHaveTextContent('KILIT')
      unmount()
    }
  })

  it('söz verilen tarih yoksa (sunucu "kilitli") ve eski çağıranda kilit; sayı yok', () => {
    expect(ek('kilitli')).toBeNull()
    for (const kart of [sip(durum(null)), ted(durum(null)), sip(), ted()]) expect(kart).toMatchObject({ state: 'kilitli', lock: 'KILIT' })
  })

  it('değerlendirilen kalem yoksa veri yok (0 yazılmaz); uç hatası ve arama daraltması sayı göstermez', () => {
    const bos = otifKarti('z', 'Zamanında ve tam', durum(ek({ pct: null, zamaninda_kalem: null, degerlendirilen_kalem: 0 })), 'KILIT')
    expect(bos).toMatchObject({ value: null })
    render(<KpiCard {...bos} />)
    expect(screen.getByRole('article')).not.toHaveTextContent('%')
    expect(otifKarti('z', 'Z', durum(undefined, { hata: true }), 'KILIT')).toMatchObject({ state: 'veri-yok', reason: 'teslim göstergesi alınamadı' })
    expect(otifKarti('z', 'Z', durum(DEGER, { daraltma: 'aramada hesaplanmaz' }), 'KILIT')).toMatchObject({ state: 'veri-yok', reason: 'aramada hesaplanmaz' })
    expect(otifKarti('z', 'Z', durum(undefined, { yukleniyor: true }), 'KILIT')).toMatchObject({ value: null, loading: true })
  })

  it('sayfalar sunucu ucunu kullanır; sabit kilit kalmadı', () => {
    for (const f of ['SiparislerPage.tsx', 'TedarikcilerPage.tsx']) {
      const src = readFileSync(resolve(__dirname, `../pages/${f}`), 'utf8')
      expect(src).not.toMatch(/state: 'kilitli', lock: o\.lock/)
    }
    expect(readFileSync(resolve(__dirname, '../pages/SiparislerPage.tsx'), 'utf8')).toContain("useApiGet('/api/analiz/ozet-ek'")
  })
})
