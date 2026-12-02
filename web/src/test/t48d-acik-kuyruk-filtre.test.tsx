/**
 * Tur 48-D (karar 2026-10-12 "açık siparişler ekranındaki sütun başlıkları filtrelenemiyor"): HER sütunda huni — kuyruk
 * hesabı sütunları (Kalan, Kalan/Fark TL, Termine/Gecikme, Kural, Kanıt) `kuyruk_` önekli sunucu anahtarıyla; değer
 * listesi liste ucundan (`deger_sutun`), kalem ucuna kuyruk tf'si gitmez. Excel sayfa başlığında değil tablonun çatısında
 * (KAPI karar 4). Fixture UYDURMA.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, happyHandler, menudenAl, mockServer, renderApp, type Handler } from './harness'
import { ACIK_KUYRUK_TF, acikSutunlari, acikTfKolonu, type Acicilar } from '../pages/acik/sutunlar'
import { FATURA_ALT, KUYRUKLAR } from '../pages/acik/veri'

/** Mesaj 40 (Tur 52 P1): dört kuyruk sayılı SEKME (eskiden KPI sayacı `kpi-acik-*`) — kimlik `acik-tab-<kuyruk>`. */
const kuyrukSekmesi = (k: string) => document.getElementById(`acik-tab-${k}`) as HTMLElement

const K = (anahtar: string, ad: string, grup: string, tur: string) => ({
  anahtar, ad, grup, tur, varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false,
})
const KATALOG = {
  tablo: 'kalemler',
  gruplar: [{ anahtar: 'siparis', ad: 'Sipariş' }, { anahtar: 'tedarikci', ad: 'Tedarikçi' }],
  sutunlar: [
    K('order_no', 'Sipariş No', 'siparis', 'metin'), K('supplier_name', 'Tedarikçi', 'tedarikci', 'metin'),
    K('product_name', 'Malzeme / hizmet adı', 'malzeme', 'metin'), K('quantity', 'Miktar', 'malzeme', 'sayi'),
    K('received_qty', 'Gelen miktar', 'teslim', 'sayi'), K('promised_date', 'Teslim tarihi (termin)', 'teslim', 'tarih'),
    K('stock_entry_date', 'Stok girişi', 'teslim', 'tarih'), K('buyer', 'Satınalmacı', 'organizasyon', 'metin'),
  ],
}
const OZET = {
  reference_date: '2026-09-30', tanim: 'x', tolerans_pct: 20, yaklasan_gun: 14,
  acik: { toplam_kalem: 100, acik_kalem: 10, hic_gelmedi: 8, eksik: 2, onay_yok: 0, termin_bos: 0 },
  kuyruklar: {
    gelecek: { durum: 'hesaplandi', sayi: 3, tutar_try: 3000, tedarikci: 2 },
    gecikmis: { durum: 'hesaplandi', sayi: 4, tutar_try: 4000, tedarikci: 2 },
    fatura: { durum: 'hesaplandi', sayi: 5, fazla_try: 10, eksik_try: 5, alt: { fiyat: { sayi: 1 }, miktar: { sayi: 2 }, faturasiz: { sayi: 1 }, fiyatsiz: { sayi: 1 } } },
    baglanti: { durum: 'hesaplandi', sayi: 0, acik_kural: 0, kapali_kural: 0, kurallar: {} },
  },
}
const SATIR = {
  item_id: 1, order_id: 1, order_no: 'PO001-26-1', supplier_id: 7, supplier_name: 'Uyd Berk', product_name: 'Uyd Bobin', quantity: 10,
  received_qty: 0, kalan: 10, unit: 'KG', tutar_try: 1000, promised_date: '2026-09-02', gecikme_gun: 28, buyer: 'EKAYA',
}

function handler(): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: ADMIN }
      case '/api/acik-siparisler/tablo/sutunlar':     // Tur 48-E: sayfanın kendi kalem kataloğu
        return { status: 200, body: KATALOG }
      case '/api/acik-siparisler/tablo/degerler':
        return { status: 200, body: { degerler: [{ deger: 'Uyd Berk', sayi: 12 }], bos: 0, toplam_farkli: 1, kesik: false } }
      case '/api/acik-siparisler/':
        return { status: 200, body: OZET }
      case '/api/acik-siparisler/liste': {
        const tf = url.searchParams.getAll('tf')
        const degerler = url.searchParams.get('deger_sutun')
          ? { degerler: [{ deger: '10', sayi: 3 }, { deger: '2', sayi: 1 }], bos: 1, toplam_farkli: 2, kesik: false, min: 2, max: 10, ceyrekler: [], esikler: [], esik_ustu: [] }
          : undefined
        return {
          status: 200,
          body: { durum: 'hesaplandi', toplam: 1, tutar_try: 1000, satirlar: [SATIR], gruplar: [], dayanak: {}, ...(degerler ? { degerler } : {}),
            tablo_ozet: { satir: tf.length ? 1 : 4, toplam_satir: 4, toplam_try: null, kural: 'x', n: 0 } },
        }
      }
      case '/api/views':
        return { status: 200, body: [] }
    }
    return happyHandler(url, init)
  }
}

const loc = () => screen.getByTestId('location').textContent ?? ''
const adres = () => new URLSearchParams(loc().split('?')[1] ?? '')

describe('Tur 48-D — Açık siparişler: her sütunda huni', () => {
  it('her kuyrukta her ekran sütununun tablo filtresi anahtarı var (hunisiz sütun yok)', () => {
    const ac: Acicilar = { kalem: () => {}, siparis: () => {}, tedarikci: () => {}, tedarikciExcel: () => '' }
    for (const k of KUYRUKLAR)
      for (const alt of FATURA_ALT) {
        const m = acikTfKolonu(k)
        const eksik = acikSutunlari(k, alt, ac).filter((c) => !m[c.key]).map((c) => c.key)
        expect(eksik, `${k}/${alt}`).toEqual([])
      }
    expect(Object.values(ACIK_KUYRUK_TF.baglanti).map(([a]) => a)).toEqual(['kuyruk_kural', 'kuyruk_kanit', 'kuyruk_tutar', 'kuyruk_fatura_pb', 'kuyruk_kdv'])
  })

  it('Kalan hunisi: değer listesi liste ucundan (deger_sutun, diğer tf ile), "boş" ayrı; seçim tf olarak liste + Excel’e gider', async () => {
    const { calls } = mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=gecikmis&grupla=0&tf=buyer:in:EKAYA')
    const tablo = await screen.findByRole('grid', { name: 'Gecikmiş açık' })
    fireEvent.click(within(tablo).getByRole('button', { name: 'Kalan filtresi' }))
    const pen = await screen.findByRole('dialog', { name: 'Kalan filtresi' })
    await waitFor(() => expect(calls.some((c) => c.path === '/api/acik-siparisler/liste' && new URLSearchParams(c.search).get('deger_sutun'))).toBe(true))
    const d = calls.filter((c) => c.path === '/api/acik-siparisler/liste' && new URLSearchParams(c.search).get('deger_sutun')).at(-1)!
    const q = new URLSearchParams(d.search)
    expect(q.get('deger_sutun')).toBe('kuyruk_kalan')
    expect(q.get('kuyruk')).toBe('gecikmis')
    expect(q.getAll('tf')).toEqual(['buyer:in:EKAYA'])
    // kalem değer ucu bu sütun için çağrılmadı
    expect(calls.some((c) => c.path === '/api/acik-siparisler/tablo/degerler' && new URLSearchParams(c.search).get('sutun') === 'kuyruk_kalan')).toBe(false)
    fireEvent.change(within(pen).getByRole('textbox', { name: 'Değer' }), { target: { value: '5' } })
    fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
    await waitFor(() => expect(adres().getAll('tf')).toEqual(['buyer:in:EKAYA', 'kuyruk_kalan:gt:5']))
    await waitFor(() => {
      const l = calls.filter((c) => c.path === '/api/acik-siparisler/liste' && !new URLSearchParams(c.search).get('deger_sutun')).at(-1)!
      expect(new URLSearchParams(l.search).getAll('tf')).toEqual(['buyer:in:EKAYA', 'kuyruk_kalan:gt:5'])
    })
    const excel = await waitFor(() => menudenAl('acik-excel'))
    expect(new URL(excel.getAttribute('data-url') ?? '', 'http://x').searchParams.getAll('tf')).toEqual(['buyer:in:EKAYA', 'kuyruk_kalan:gt:5'])
  })

  it('Kural (durum) hunisi: değerler liste ucundan, "(boş)" = veri yok ayrı seçenek', async () => {
    mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=baglanti&grupla=0')
    const tablo = await screen.findByRole('grid', { name: 'Yanlış bağlanma şüphesi' })
    fireEvent.click(within(tablo).getByRole('button', { name: 'Kural filtresi' }))
    const pen = await screen.findByRole('dialog', { name: 'Kural filtresi' })
    expect(await within(pen).findByRole('checkbox', { name: /^10/ })).toBeInTheDocument()
    expect(within(pen).getByRole('checkbox', { name: /\(boş\)/ })).toBeInTheDocument()
  })

  // Tur 48-E: kalem sütunu değer listesi sayfanın kendi ucundan — kuyruk tf'si de gider (sunucu ayırır: kuyruk kümesine
  // uygular), kuyruk bağlamıyla; Siparişler'e bağlı ortak uca hiç gidilmez (48-D'de kuyruk tf'si süzülüp ortak uca gidiyordu)
  it('kalem sütununun değer listesi Açık siparişler ucundan: kuyruk + tüm diğer tf’ler, ortak uç çağrılmaz', async () => {
    const { calls } = mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=gecikmis&grupla=0&tf=kuyruk_gecikme:gt:5&tf=buyer:in:EKAYA')
    const tablo = await screen.findByRole('grid', { name: 'Gecikmiş açık' })
    fireEvent.click(within(tablo).getByRole('button', { name: 'Tedarikçi filtresi' }))
    await screen.findByRole('dialog', { name: 'Tedarikçi filtresi' })
    await waitFor(() => expect(calls.some((c) => c.path === '/api/acik-siparisler/tablo/degerler')).toBe(true))
    const q = new URLSearchParams(calls.filter((c) => c.path === '/api/acik-siparisler/tablo/degerler').at(-1)!.search)
    expect(q.get('sutun')).toBe('supplier_name')
    expect(q.get('kuyruk')).toBe('gecikmis')
    expect(q.getAll('tf')).toEqual(['kuyruk_gecikme:gt:5', 'buyer:in:EKAYA'])
    const k = calls.filter((c) => c.path === '/api/acik-siparisler/tablo/sutunlar').at(-1)!
    expect(new URLSearchParams(k.search).get('kuyruk')).toBe('gecikmis')
    expect(calls.some((c) => c.path.startsWith('/api/tablolar/'))).toBe(false)
  })

  it('Tur 48-E: Kural çipi değerin okunur adını gösterir ("a · Aynı fatura no", "a" değil)', async () => {
    mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=baglanti&grupla=0&tf=kuyruk_kural:in:a')
    const serit = await screen.findByRole('region', { name: 'Bu tablo' })
    expect(await within(serit).findByText('Kural: a · Aynı fatura no')).toBeInTheDocument()
    expect(within(serit).queryByText('Kural: a')).toBeNull()
  })

  it('Mesaj 40 (Tur 52 P1, KAPI): Excel eylem çubuğunda, adı "Excel", sayı ipucunda; tablo çatısında Excel yok', async () => {
    mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=gecikmis&grupla=0')
    const serit = await screen.findByRole('region', { name: 'Bu tablo' })
    // Tur 56: Excel ayrı düğme değil — sayfanın "⋯" menüsünün ilk öğesi
    const excel = await waitFor(() => menudenAl('acik-excel'))
    expect(excel.closest('[role="menu"]')!.querySelector('[role="menuitem"]')).toBe(excel)
    expect(excel).toHaveTextContent(/^Excel indir$/)
    expect(excel.getAttribute('title') ?? '').toMatch(/kalem, şu anki kuyruk/)
    expect(within(serit).queryByTestId('acik-excel')).toBeNull()
    expect(within(serit).getByRole('button', { name: 'Sütunlar' })).toHaveClass('dui-btn--ghost')
  })

  it('kuyruk değişince kuyruk hesabı filtresi düşer, kalem filtresi kalır', async () => {
    const user = userEvent.setup()
    mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=gecikmis&tf=buyer:in:EKAYA&tf=kuyruk_gecikme:gt:5')
    await screen.findByRole('grid', { name: 'Gecikmiş açık' })
    await user.click(kuyrukSekmesi('gelecek'))
    await waitFor(() => expect(adres().get('kuyruk')).toBeNull())
    expect(adres().getAll('tf')).toEqual(['buyer:in:EKAYA'])
  })

  it('Mesaj 40: Excel tek yerde — eylem çubuğunda (tablo çatısında değil)', async () => {
    mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=gecikmis&grupla=0')
    const serit = await screen.findByRole('region', { name: 'Bu tablo' })
    expect(await waitFor(() => menudenAl('acik-excel'))).toBeInTheDocument()
    expect(within(serit).queryByTestId('acik-excel')).toBeNull()
    expect(screen.getAllByTestId('acik-excel')).toHaveLength(1)
  })
})

describe('Mesaj 40 (Tur 52 P1, KAPI): liste sayfalarında Excel eylem çubuğunda — çatıda değil', () => {
  const SAYFA: [string, string[]][] = [
    ['SiparislerPage.tsx', ['siparis-excel', 'kalem-excel']], ['TaleplerPage.tsx', ['talep-excel']],
    ['TekliflerPage.tsx', ['teklif-excel', 'tasarruf-excel']], ['AcikSiparislerPage.tsx', ['acik-excel']],
  ]
  for (const [dosya, idler] of SAYFA)
    it(dosya, () => {
      const m = readFileSync(resolve(__dirname, '../pages', dosya), 'utf8')
      expect(m, 'çatıya Excel verilmez').not.toMatch(/\bexcel=\{/)
      expect(m, 'eski düğme yok').not.toMatch(/DisaAktarDugmesi/)
      expect(m).toMatch(/<ActionBar\b/)
      expect(m).toMatch(/<PageFrame\b/)
      expect(m).not.toMatch(/<ListeSayfasi\b/)
      for (const id of idler) expect(m, id).toMatch(new RegExp(`testId: [^\n]*'${id}'`))
    })
})

describe('Mesaj 40 (Tur 52 P1-B) — Excel eylem çubuğunda: liste sayfaları', () => {
  // KAPI kararı: tablo çatısında Excel yok; tek Excel ActionBar'da (useExcelEylemi), başlıkta yedek düğme de yok
  for (const [dosya, id] of [['UrunlerPage.tsx', 'urun-excel'], ['TedarikcilerPage.tsx', 'tedarikci-excel']] as const)
    it(dosya, () => {
      const m = readFileSync(resolve(__dirname, '../pages', dosya), 'utf8')
      expect(m).not.toMatch(/DisaAktarDugmesi|excel=\{/)
      expect(m).toMatch(/useExcelEylemi\(/)
      expect(m).toContain(`testId: '${id}'`)
      expect(m).toMatch(/<ActionBar[\s\S]*?eylemler=\{\{ excel/)
    })
})
