/**
 * Tur 52 P1-A (Mesaj 40 "tek tasarım dili") — Siparişler · Açık siparişler · Talepler · Teklifler PageFrame'e göç.
 * B3: Açık siparişler 50 yükle / 500 tavan kalktı → tüm satırlar sayfalı (50/100/500), sayaç ve toplamlar TÜMÜNDEN.
 * B2: tablo çatısının toplamı sunucunun kuyruk toplamıdır (alt bilgiyle aynı); yalnız toplam gerçekten yoksa "veri yok".
 * Fixture UYDURMA.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, happyHandler, menudenAl, mockServer, renderApp, type Handler } from './harness'
import { acikKuyrukSekmeleri, acikSayacMetni, acikTabloOzeti } from '../pages/AcikSiparislerPage'
import { parseListe, parseOzet, type Liste } from '../pages/acik/veri'
import { tabloOzetToplami, type TabloOzeti } from '../ui/TabloFiltre'

const HAM: TabloOzeti = { satir: 706, toplamSatir: 706, toplamTry: null, kural: 'x', n: 0 }
const liste = (o: Record<string, unknown>): Liste => parseListe({ durum: 'hesaplandi', toplam: 706, satirlar: [], gruplar: [], dayanak: {}, ...o })!

describe('B2 — çatı toplamı sunucudan (alt bilgiyle aynı sayı)', () => {
  it('tablo_ozet toplam_try null olsa da çatı sunucunun tutar_try toplamını yazar ("toplam veri yok" DEMEZ)', () => {
    const oz = acikTabloOzeti(HAM, liste({ tutar_try: 706500 }), 'gecikmis', 'fiyat')!
    expect(tabloOzetToplami(oz)).toBe('toplam 706,5 Bin TL')
    expect(acikSayacMetni(liste({ tutar_try: 706500 }), 'gecikmis', 'fiyat', 0, 50)).toBe('1–50 / 706 kalem · 706,5 Bin TL · tümünden')
  })
  it('toplam gerçekten yoksa (kursuz küme) iki yer de "veri yok" der — 0 yazılmaz', () => {
    const l = liste({ tutar_try: null })
    expect(tabloOzetToplami(acikTabloOzeti(HAM, l, 'gecikmis', 'fiyat')!)).toBe('toplam veri yok')
    expect(acikSayacMetni(l, 'gecikmis', 'fiyat', 0, 50)).toBe('1–50 / 706 kalem · veri yok · tümünden')   // 61-D: birim eklenmez
  })
  it('fatura fiyat/miktar sapması: çatı ve alt bilgi aynı fazla / eksik çiftini yazar', () => {
    const l = liste({ fazla_try: 1200, eksik_try: 300 })
    const oz = acikTabloOzeti(HAM, l, 'fatura', 'miktar')!
    expect(tabloOzetToplami(oz)).toBe('fazla / eksik +1.200 / −300 TL')
    expect(acikSayacMetni(l, 'fatura', 'miktar', 0, 50)).toContain('fazla / eksik +1.200 / −300 TL')
    expect(tabloOzetToplami(acikTabloOzeti(HAM, liste({}), 'fatura', 'fiyat')!)).toBe('toplam veri yok')
  })
  it('kuyruk hesaplanmadıysa (kilitli/veri yok) ham özet aynen; özet yoksa null', () => {
    expect(acikTabloOzeti(HAM, liste({ durum: 'veri-yok', toplam: null }), 'fatura', 'fiyat')).toBe(HAM)
    expect(acikTabloOzeti(null, liste({}), 'gecikmis', 'fiyat')).toBeNull()
    expect(acikSayacMetni(liste({ toplam: null }), 'gecikmis', 'fiyat', 0, 50)).toBeNull()
  })
})

describe('B3 — sayaç aralığı TÜM satırlardan (500 tavanı yok)', () => {
  it('2. sayfa ve 500 ötesi aralık doğru; bağlanma kuyruğunda birim kayıt', () => {
    expect(acikSayacMetni(liste({ tutar_try: 1 }), 'gelecek', 'fiyat', 50, 50)).toMatch(/^51–100 \/ 706 kalem/)
    expect(acikSayacMetni(liste({ toplam: 1234, tutar_try: 1 }), 'gecikmis', 'fiyat', 1000, 500)).toMatch(/^1\.001–1\.234 \/ 1\.234 kalem/)
    expect(acikSayacMetni(liste({ tutar_try: 1 }), 'baglanti', 'fiyat', 0, 100)).toMatch(/^1–100 \/ 706 kayıt/)
  })
})

describe('Kuyruk sekmeleri — sayılı Tabs, kilitli/veri yok kuyrukta "veri yok" (0 değil)', () => {
  it('sayılar sunucudan; veri yok kuyrukta sayı yok, neden ipucunda; gecikmiş > 0 kritik', () => {
    const o = parseOzet({
      reference_date: '2026-09-30', tolerans_pct: 20, yaklasan_gun: 14,
      acik: { toplam_kalem: 100, acik_kalem: 10, hic_gelmedi: 8, eksik: 2 },
      kuyruklar: {
        gelecek: { durum: 'hesaplandi', sayi: 3, tutar_try: 3000, tedarikci: 2 },
        gecikmis: { durum: 'hesaplandi', sayi: 4, tutar_try: 4000, tedarikci: 2 },
        fatura: { durum: 'veri-yok', sayi: null, neden: 'Fatura Birim Fiyatı sütunu yok' },
        baglanti: { durum: 'hesaplandi', sayi: 0, acik_kural: 0, kapali_kural: 0, kurallar: {} },
      },
    })
    const s = acikKuyrukSekmeleri(o, false)
    expect(s.map((x) => x.key)).toEqual(['gelecek', 'gecikmis', 'fatura', 'baglanti'])
    expect(s[0]!.count).toBe('3')
    expect(s[1]!.tone).toBe('kritik')
    expect(s[2]!.count).toBe('veri yok')
    expect(s[2]!.hint).toContain('Fatura Birim Fiyatı sütunu yok')
    expect(s[3]!.count).toBe('0')
    expect(s[3]!.tone).toBeUndefined()
  })
})

// ── ekran: sayfalı liste uçtan uca ───────────────────────────────────────────────────────────────────────────────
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
const satir = (i: number) => ({
  item_id: i, order_id: i, order_no: `PO-${i}`, supplier_id: 7, supplier_name: 'Uyd Berk', product_name: `Uyd Ürün ${i}`, quantity: 10,
  received_qty: 0, kalan: 10, unit: 'KG', tutar_try: 1000, promised_date: '2026-09-02', gecikme_gun: 28, buyer: 'EKAYA',
})
const TOPLAM = 706
const K = (anahtar: string, ad: string, grup: string, tur: string) => ({
  anahtar, ad, grup, tur, varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false,
})
const KATALOG = {
  tablo: 'kalemler',
  gruplar: [{ anahtar: 'siparis', ad: 'Sipariş' }, { anahtar: 'tedarikci', ad: 'Tedarikçi' }],
  sutunlar: [K('order_no', 'Sipariş No', 'siparis', 'metin'), K('supplier_name', 'Tedarikçi', 'tedarikci', 'metin'), K('buyer', 'Satınalmacı', 'organizasyon', 'metin')],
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
      case '/api/acik-siparisler/liste': {
        const limit = Number(url.searchParams.get('limit') ?? 50)
        const offset = Number(url.searchParams.get('offset') ?? 0)
        const n = Math.max(0, Math.min(limit, TOPLAM - offset))
        return {
          status: 200,
          body: {
            durum: 'hesaplandi', toplam: TOPLAM, tutar_try: 706500, satirlar: Array.from({ length: n }, (_, k) => satir(offset + k + 1)), gruplar: [], dayanak: {},
            tablo_ozet: { satir: TOPLAM, toplam_satir: TOPLAM, toplam_try: null, kural: 'x', n: 0 },
          },
        }
      }
      case '/api/views':
        return { status: 200, body: [] }
    }
    return happyHandler(url, init)
  }
}

describe('Açık siparişler ekranı — Mesaj 40 çerçevesi ve sayfalama', () => {
  it('B3: "Sonraki 50 yükle" ve "İlk 500 satır" yok; sayfa düğmesi offset ister; sayaç ve toplam tümünden', async () => {
    const { calls } = mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=gecikmis&grupla=0')
    await screen.findByRole('grid', { name: 'Gecikmiş açık' })
    const alt = await screen.findByTestId('liste-alt-cubuk')
    await waitFor(() => expect(alt).toHaveTextContent('1–50 / 706 kalem · 706,5 Bin TL · tümünden'))
    expect(screen.queryByRole('button', { name: /Sonraki .* satırı yükle/ })).toBeNull()
    expect(screen.queryByText(/İlk 500 satır/)).toBeNull()
    const sayfa = () => screen.getByTestId('acik-sayfalama')
    fireEvent.click(within(sayfa()).getByRole('button', { name: 'Sonraki sayfa' }))
    await waitFor(() => {
      const l = calls.filter((c) => c.path === '/api/acik-siparisler/liste').at(-1)!
      expect(new URLSearchParams(l.search).get('offset')).toBe('50')
    })
    await waitFor(() => expect(alt).toHaveTextContent('51–100 / 706 kalem · 706,5 Bin TL · tümünden'))
    // sayfa boyutu 500 → son sayfada 500 ötesi de görünür (tavan yok)
    fireEvent.change(within(sayfa()).getByRole('combobox', { name: 'Sayfa başına satır' }), { target: { value: '500' } })
    await waitFor(() => expect(alt).toHaveTextContent('1–500 / 706 kalem'))
    fireEvent.click(within(sayfa()).getByRole('button', { name: 'Sonraki sayfa' }))
    await waitFor(() => expect(alt).toHaveTextContent('501–706 / 706 kalem'))
    // son sayfa 206 satır (+ başlık) — 500'ün ötesi kesilmeden tabloda (sanal liste: satır sayısı aria-rowcount'ta)
    await waitFor(() => expect(screen.getByRole('grid', { name: 'Gecikmiş açık' })).toHaveAttribute('aria-rowcount', '207'))
  })

  it('B2: çatı sonuç satırı sunucu toplamını yazar ("toplam veri yok" değil)', async () => {
    mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=gecikmis&grupla=0')
    const ozet = await screen.findByTestId('tablo-ozet')
    await waitFor(() => expect(ozet).toHaveTextContent('706 / 706 satır · toplam 706,5 Bin TL'))
    expect(ozet).not.toHaveTextContent('veri yok')
  })

  it('PageFrame: başlık + amaç + eylem çubuğu (Excel) + kuyruk sekmeleri; sekme tıklanınca kuyruk değişir', async () => {
    mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=gecikmis&grupla=0')
    await screen.findByRole('grid', { name: 'Gecikmiş açık' })
    const cerceve = document.querySelector('.dui-pageframe--liste') as HTMLElement
    expect(cerceve).not.toBeNull()
    expect(within(cerceve).getByRole('heading', { level: 1, name: 'Açık siparişler' })).toBeInTheDocument()
    expect(cerceve.querySelector('.dui-pageframe__amac')).not.toBeNull()
    // Tur 56: Excel ayrı düğme değil — çerçevenin "⋯" menüsünün ilk öğesi
    expect(within(cerceve).queryByRole('button', { name: 'Excel' })).toBeNull()
    const excel = menudenAl('acik-excel')
    expect(cerceve.contains(excel)).toBe(true)
    expect(excel).toHaveTextContent(/^Excel indir/)
    expect(excel.closest('[role="menu"]')!.querySelector('[role="menuitem"]')).toBe(excel)
    const sekmeler = within(cerceve).getByRole('tablist', { name: 'Açık sipariş kuyrukları' })
    expect(within(sekmeler).getByRole('tab', { name: /Gecikmiş/ })).toHaveAttribute('aria-selected', 'true')
    fireEvent.click(within(sekmeler).getByRole('tab', { name: /Gelmesi gereken/ }))
    await waitFor(() => expect(within(sekmeler).getByRole('tab', { name: /Gelmesi gereken/ })).toHaveAttribute('aria-selected', 'true'))
  })
})

describe('Kaynak taraması — dört sayfa Mesaj 40 dilinde', () => {
  const SAYFALAR = ['SiparislerPage.tsx', 'AcikSiparislerPage.tsx', 'TaleplerPage.tsx', 'TekliflerPage.tsx']
  for (const dosya of SAYFALAR)
    it(dosya, () => {
      // Teklifler dosyasındaki GroupDrawer çekmecedir (kapsam dışı — P4); tarama sayfa gövdesinde
      const m = readFileSync(resolve(__dirname, '../pages', dosya), 'utf8').split('function GroupDrawer')[0]!
      expect(m).toMatch(/density="liste"/)
      expect(m, 'sayısal tablo yüksekliği yok (sayfa kayar)').not.toMatch(/<DataTable[^>]*\bheight=\{\d+\}/s)
      expect(m, 'maxHeight yok').not.toMatch(/maxHeight/)
      expect(m, 'elle yol izi yok').not.toMatch(/aria-label="Yol"/)
      expect(m, 'liste sayfasında hata kartı ErrorState').not.toMatch(/NoticeCard kind="hata"/)
      expect(m, 'eski sabit iskelet yüksekliği yok').not.toMatch(/Skeleton height=\{360\}/)
    })
  it('Açık siparişler: 500 tavanı ve "Sonraki N yükle" kalktı', () => {
    const m = readFileSync(resolve(__dirname, '../pages/AcikSiparislerPage.tsx'), 'utf8')
    expect(m).not.toMatch(/EN_COK/)
    expect(m).not.toMatch(/satırı yükle/)
    expect(m).toMatch(/offset: sayfa\.offset/)
  })
})
