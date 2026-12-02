/**
 * Tur 7 t7d — M9 Risk yapısal türleri, M10 Özet ek, M11 Bulgular para dışı aileleri. Fixture UYDURMA.
 * Sınananlar: veri yok ≠ 0 · türler/aileler toplanmaz · üst çubuk Risk sayacı (konuSayisi) yeni türleri SAYMAZ ·
 * kilitli türler kilit bileşeniyle · kapsam dışı "0" demez.
 */
import { describe, expect, it } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { createQueryClient } from '../api/query'
import { MeContext } from '../auth/MeContext'
import type { Me } from '../auth/session'
import { OzetEkBolumu, parseOzetEk, parseRiskTurleri, turSayisi } from '../pages/satinalma/yapisal'
import { RiskPage } from '../pages/RiskPage'
import userEvent from '@testing-library/user-event'
import { OlcuHucresi, degerMetni, paraDisiOzet, parseBulgular, type Bulgu } from '../pages/BulgularPage'
import { parseRiskData, riskIslemSayilari, riskSayaci } from '../pages/satinalma/veri'
import { ADMIN, bilgiMetni, mockServer } from './harness'

function sar(children: ReactNode) {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <MeContext.Provider value={ADMIN as Me}>{children}</MeContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const KILITLI = [
  { key: 'gercek_gecikme', baslik: 'Gerçek gecikme', gereken: 'Söz verilen teslim tarihi', sutun: 'soz_teslim_tarihi', neden: 'n1' },
  { key: 'bakiye_riski', baslik: 'Bakiye riski', gereken: 'Cari hareket ve vade', sutun: 'tedarikci_bakiye', neden: 'n2' },
  { key: 'bekleyen_talep', baslik: 'Bekleyen talep', gereken: 'Bekleyen talep', sutun: 'talep_dokumu', neden: 'n3' },
  { key: 'iade_riski', baslik: 'İade riski', gereken: 'İade irsaliyesi', sutun: null, neden: 'n4' },
]
const RISK_TURLERI = {
  turler: {
    yogunlasma: { sayi: 3, birim: 'firma × kategori', veri_yok: false, esik: 2500, satirlar: [{ company_id: 1, company_name: 'Firma A', grup: 'Kok', hhi: 6410, baskin_tedarikci: 'Ted X', en_buyuk_pay_pct: 79.6, tedarikci: 3, harcama_try: 1000 }], kural: 'k' },
    dovizli_taahhut: { sayi: 12, birim: 'sipariş', veri_yok: false, para_birimleri: [{ currency: 'EUR', tutar: 1840000, tutar_try: null, kur_yok: 2, siparis: 12 }, { currency: 'USD', tutar: 210000, tutar_try: 7000000, kur_yok: 0, siparis: 4 }], kural: 'k' },
    kilit_kisi: { sayi: null, birim: 'firma × kategori', veri_yok: true, satirlar: [], esik_pct: 90, kural: 'k' },
    oynak_tek_kaynak: { sayi: 0, birim: 'ürün', veri_yok: false, satirlar: [], esik_pct: 15, kural: 'k' },
  },
  kilitli: KILITLI,
  sayaca_girer: false,
}

describe('M9 Risk yapısal türleri', () => {
  it('veri yok türü "veri yok" der, 0 yazmaz; gerçek sıfır 0 yazar', () => {
    const r = parseRiskTurleri(RISK_TURLERI)!
    const t = Object.fromEntries(r.turler.map((x) => [x.key, x]))
    expect(turSayisi(t.kilit_kisi!)).toBeNull()
    expect(turSayisi(t.oynak_tek_kaynak!)).toBe('0 ürün')
    expect(turSayisi(t.yogunlasma!)).toBe('3 firma × kategori')
  })

  it('T10C: her yapısal tür kendi sekmesi, sayısı kendi biriminde; genel toplam yok; dövizli para birimi başına; kilitli dört tür kilit kartıyla', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/analiz/risk-turleri') return { status: 200, body: RISK_TURLERI }
      if (url.pathname === '/api/capabilities/katalog') return { status: 200, body: { sutunlar: [] } }
      return undefined
    })
    sar(<RiskPage />)
    const sekme = (ad: string) => screen.getByRole('tab', { name: new RegExp(ad) })
    await waitFor(() => expect(sekme('Yoğunlaşma')).toHaveTextContent('3 firma × kategori'))
    expect(sekme('Kilit kişi')).toHaveTextContent('veri yok')
    expect(sekme('Dövizli taahhüt')).toHaveTextContent('12 sipariş')
    expect(sekme('Oynak tek kaynak')).toHaveTextContent('0 ürün')
    expect(sekme('Kilitli')).toHaveTextContent('4 tür')
    // 3 + 12 + 0 = 15 gibi bir toplam HİÇBİR yerde yazmaz
    expect(document.body.textContent).not.toMatch(/\b15 (kayıt|risk|tür)/)
    await userEvent.click(sekme('Dövizli taahhüt'))
    const grid = await screen.findByRole('grid', { name: 'Dövizli açık taahhüt' })
    expect(grid.textContent).toMatch(/EUR[\s\S]*USD/)          // para birimi başına, kendi biriminde
    await userEvent.click(sekme('Kilitli'))
    const kilit = await screen.findByTestId('risk-kilitli')
    for (const k of KILITLI) expect(within(kilit).getByText(k.baslik)).toBeTruthy()
  })

  it('üst çubuk Risk sayacı (T10C tek tanım): işlem gerektiren sekmelerin toplamı; yapısal türler girmez; biri bilinmiyorsa çizilmez', () => {
    const risk = parseRiskData({
      totals: { single_source_products: { count: 30 }, late_invoice_suppliers: { count: 25 }, old_pending_orders: { count: 40 },
        gecikmis_kalem: { durum: 'kilitli', count: null } },
      basis: { old_pending_orders: { order_count: 40 } },
    })!
    // T15D: gecikmiş açık kalem kilitliyken (termin yok) sayaca katkısı yok — sayaç yine çizilir
    expect(riskSayaci(riskIslemSayilari(risk, { onaysiz: { siparis: 5 } }))).toBe(100)
    expect(riskSayaci(riskIslemSayilari(risk, {}))).toBeNull()        // onay kaydı boş sayısı yoksa 0 uydurulmaz
    const shell = readFileSync(resolve(__dirname, '../shell/Shell.tsx'), 'utf8')
    expect(shell).not.toContain('risk-turleri')
    expect(shell).toContain('riskSayaci(riskIslemSayilari(')
    const bek = readFileSync(resolve(__dirname, '../pages/mobil/bekleyenler.ts'), 'utf8')
    expect(bek).not.toMatch(/yogunlasma|kilit_kisi|dovizli|oynak/)
  })
})

describe('M10 Özet ek', () => {
  const OZET = {
    teslim: { tam_teslim: { pct: 86.4, tam_kalem: 4485, bilinen_kalem: 5191 }, zamaninda: 'kilitli' },
    acik_taahhut: { toplam_try: null, kur_yok: 3, kovalar: [{ kova: '0-30', tutar_try: null }], veri_yok: true },
    dovizli_taahhut: { para_birimleri: [] },
    kontrol: { durum: 'kapsam_disi', neden: 'veri yetkiniz teklif kayıtlarını kapsamıyor (sütun kuralı)', pct: null, parcalar: null },
    tasarruf: { durum: 'kapsam_disi', neden: 'veri yetkiniz teklif kayıtlarını kapsamıyor (sütun kuralı)', try: null, doviz: [] },
    enflasyon: { degisim_pct: 5.2, endeks_son: 105.2, urun: 418 },
    doviz: { doviz_pay_pct: 14.8, kur_yok: 0 },
    kur_sapmasi: { sayi: 37 },
    kilitli: [
      { key: 'zamaninda', baslik: 'Zamanında', gereken: 'Söz verilen teslim tarihi', sutun: 'soz_teslim_tarihi', neden: 'z' },
      { key: 'butce', baslik: 'Bütçe – gerçekleşen', gereken: 'Bütçe satırı', sutun: 'masraf_merkezi_butce', neden: 'b' },
    ],
  }

  it('kapsam dışı ve veri yok 0 göstermez; OTIF tek sayıya birleşmez; zamanında kilitli', async () => {
    expect(parseOzetEk(OZET)!.kontrol.pct).toBeNull()
    mockServer((url) => {
      if (url.pathname === '/api/analiz/ozet-ek') return { status: 200, body: OZET }
      if (url.pathname === '/api/capabilities/katalog') return { status: 200, body: { sutunlar: [] } }
      return undefined
    })
    sar(<OzetEkBolumu query={{}} />)
    await screen.findByTestId('ozet-ek')
    expect(screen.getByTestId('ozet-acik-taahhut').textContent).toContain('veri yok')
    expect(screen.getAllByText(/sütun kuralı/).length).toBe(2)
    expect(screen.queryByTestId('ozet-kontrol')).toBeNull()
    expect(screen.getByText('Zamanında')).toBeTruthy()
    expect(screen.getByText('Bütçe – gerçekleşen')).toBeTruthy()
    await waitFor(() => expect(screen.getByTestId('ozet-tam-teslim').textContent).toContain('86,4'))
    expect(document.body.textContent).not.toMatch(/OTIF\s*%/)
  })
  it('T13D: termin yüklüyse zamanında yarısı ayrı sayı olarak görünür, kilit kartı düşer', async () => {
    const acik = {
      ...OZET,
      teslim: { tam_teslim: OZET.teslim.tam_teslim, zamaninda: { pct: 50, zamaninda_kalem: 2, degerlendirilen_kalem: 4 } },
      kilitli: OZET.kilitli.filter((k) => k.key !== 'zamaninda'),
    }
    expect(parseOzetEk(acik)!.zamaninda).toEqual({ pct: 50, zamaninda: 2, degerlendirilen: 4 })
    expect(parseOzetEk(OZET)!.zamaninda).toBeNull()
    mockServer((url) => {
      if (url.pathname === '/api/analiz/ozet-ek') return { status: 200, body: acik }
      if (url.pathname === '/api/capabilities/katalog') return { status: 200, body: { sutunlar: [] } }
      return undefined
    })
    sar(<OzetEkBolumu query={{}} />)
    await waitFor(() => expect(screen.getByTestId('ozet-zamaninda').textContent).toContain('50'))
    expect(screen.getByText('2 / 4 kalem')).toBeTruthy()
    expect(document.body.textContent).not.toMatch(/OTIF\s*%/)
  })
})

describe('T8B — Özet ek kartları (denetim T7D B1, B2, B4)', () => {
  const OZET = {
    teslim: { tam_teslim: { pct: 80, tam_kalem: 8, bilinen_kalem: 10 }, zamaninda: 'kilitli' },
    acik_taahhut: {
      toplam_try: 1_470_000,
      kur_yok: 0,
      veri_yok: false,
      kovalar: [
        { kova: '0-30', tutar_try: 1_000_000 },
        { kova: '31-60', tutar_try: 0 },
        { kova: '61-90', tutar_try: 0 },
        { kova: '90+', tutar_try: 0 },
      ],
      tarih_yok: { kova: 'tarih yok', tutar_try: 470_000 },
    },
    dovizli_taahhut: { para_birimleri: [] },
    kontrol: {
      durum: 'hesaplandi', neden: null, pct: 37.5, kur_yok: 192, tutar_yok: 0,
      parcalar: { teklifli_onayli: { tutar_try: 3_000_000 }, yalniz_onayli: { tutar_try: 5_000_000 }, yalniz_teklifli: { tutar_try: 0 }, ikisi_yok: { tutar_try: 0 }, baglanamaz: { tutar_try: 0 } },
    },
    tasarruf: { durum: 'veri_yok', neden: 'yok', try: null, doviz: [] },
    enflasyon: { degisim_pct: null, endeks_son: null, urun: null },
    doviz: { doviz_pay_pct: 10, kur_yok: 0 },
    kur_sapmasi: { sayi: null, birim: 'sipariş', veri_yok: true },
    kilitli: [],
  }

  it('kontrol kartı kur yok N yazar; kur sapması veri yokta 0 demez; tarih yok kovası çizilir, kovalar başlığı tutar', async () => {
    const v = parseOzetEk(OZET)!
    expect(v.kontrol.kurYok).toBe(192)
    expect(v.acik.kovalar.map((k) => k.kova)).toEqual(['0-30', '31-60', '61-90', '90+', 'tarih yok'])
    expect(v.acik.kovalar.reduce((t, k) => t + (k.tutar ?? 0), 0)).toBe(v.acik.toplam)
    mockServer((url) => {
      if (url.pathname === '/api/analiz/ozet-ek') return { status: 200, body: OZET }
      if (url.pathname === '/api/capabilities/katalog') return { status: 200, body: { sutunlar: [] } }
      return undefined
    })
    sar(<OzetEkBolumu query={{}} />)
    await screen.findByTestId('ozet-ek')
    expect(screen.getByTestId('ozet-kontrol-eksik').textContent).toContain('kur yok 192 kalem')
    // mesaj18: kart dayanağı (i) içinde
    const bilgi = bilgiMetni(document.body)
    expect(bilgi).toContain('kur sapması veri yok')
    expect(bilgi + document.body.textContent).not.toMatch(/kur sapması 0/)
    expect(screen.getByText('tarih yok')).toBeTruthy()
    expect(document.body.textContent).not.toContain('tarih yok gün')
  })

  it('kur yok 0 iken kontrol kartında eksik satırı yok', async () => {
    const temiz = { ...OZET, kontrol: { ...OZET.kontrol, kur_yok: 0 }, kur_sapmasi: { sayi: 0, birim: 'sipariş', veri_yok: false } }
    mockServer((url) => {
      if (url.pathname === '/api/analiz/ozet-ek') return { status: 200, body: temiz }
      if (url.pathname === '/api/capabilities/katalog') return { status: 200, body: { sutunlar: [] } }
      return undefined
    })
    sar(<OzetEkBolumu query={{}} />)
    await screen.findByTestId('ozet-ek')
    expect(screen.queryByTestId('ozet-kontrol-eksik')).toBeNull()
    expect(bilgiMetni(document.body)).toContain('kur sapması 0 kayıt')
  })
})

describe('M11 Bulgular para dışı aileler', () => {
  const b = (x: Partial<Record<string, unknown>>) => ({
    kural: 'k', alan: 'Veri', baslik: 'B', olcu: 'kayıt · para değil', grup: 'kalite', hedef: '/', hedef_ad: '', hesap: 'bulgu',
    neden: null, sayi: 3, birim: 'kayıt', alt: null, tutar_try: null, aralik: null, kur_yok: 0, haric: [], tanim: null, not: null,
    kanit: { sutunlar: [], satirlar: [], toplam: 0 }, durum: 'acik', atanan: null, deger: 3, deger_birim: 'kayıt', ...x,
  })
  const v = parseBulgular({
    items: [
      b({ kural: 'yer-tutucu-tarih', deger: 112, sayi: 112 }),
      b({ kural: 'kur-sapmasi', deger: 37, sayi: 37 }),
      b({ kural: 'tedarikci-tekrar', hesap: 'veri_yok', deger: null, sayi: null }),
      b({ kural: 'acik-taahhut-tlyil', grup: 'nakit', deger: 4_900_000, deger_birim: 'TL-yıl', olcu: 'TL-yıl · para değil' }),
      b({ kural: 'teklifsiz', grup: 'kontrol', deger: null, deger_birim: null, tutar_try: 27_700_000, olcu: 'kontrol dışı tutar' }),
    ],
    sayac: {},
    basis: {},
  })!

  it('aile özeti yalnız kendi biriminde toplar (kayıt ayrı, TL-yıl ayrı, para hiç)', () => {
    expect(paraDisiOzet(v.items, 'kalite')).toEqual({ deger: 149, birim: 'kayıt', eksik: 1 })
    expect(paraDisiOzet(v.items, 'nakit')).toEqual({ deger: 4_900_000, birim: 'TL-yıl', eksik: 0 })
  })

  it('ölçü hücresi TRY yazmaz; veri yok 0 yazmaz', () => {
    const [yt, , tekrar, nakit] = v.items as Bulgu[]
    expect(degerMetni(nakit!)).toBe('4,9 Mn TL-yıl')
    const { container, rerender } = render(<OlcuHucresi b={yt!} />)
    expect(container.textContent).toContain('112 kayıt')
    expect(container.textContent).not.toMatch(/TRY|TL\b/)
    rerender(<OlcuHucresi b={tekrar!} />)
    expect(container.textContent).toContain('veri yok')
    expect(container.textContent).not.toMatch(/\b0\b/)
  })
})
