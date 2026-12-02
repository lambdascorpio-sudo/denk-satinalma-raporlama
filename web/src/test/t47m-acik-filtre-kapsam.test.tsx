/**
 * Tur 47-M (karar 2026-10-12): (a) Açık siparişler sütun başlıkları filtrelenir — Mesaj 30 tablo filtresi, kalem kataloğu,
 * `tf` adrese yazılır, liste + Excel isteğine gider (süzme sunucuda, TÜM kuyruk kümesine); kuyruğa özel hesap sütunu
 * (Kalan TL, Gecikme) hunisizdir. (b) Kısıtlı kullanıcıda kapsam çipi firma / sipariş tipi değerlerini TEK TEK dökmez:
 * "6 firma · 4 sipariş tipi", tam liste (i)'de. (c) Yerleşim: kapsam metni daralabilir (`dui-truncate`), sayı yazı tipi
 * (`dui-num`) metne verilmez; bant şeridin üstünde kendi satırı (CSS kuralı). Fixture UYDURMA.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, bilgiMetni, happyHandler, menudenAl, mockServer, renderApp, type Handler } from './harness'
import { kapsamOzeti } from '../shell/SuzgecKapsami'
import { KAPSAM_LISTE_SINIRI, kisaListe } from '../shell/SuzgecCubugu'
import { ACIK_TF_KOLONU, acikKatalogu } from '../pages/acik/sutunlar'
import { parseKatalog } from '../ui/tabloKurali'

/** Mesaj 40 (Tur 52 P1): dört kuyruk sayılı SEKME (eskiden KPI sayacı `kpi-acik-*`) — kimlik `acik-tab-<kuyruk>`. */
const kuyrukSekmesi = (k: string) => document.getElementById(`acik-tab-${k}`) as HTMLElement

const K = (anahtar: string, ad: string, grup: string, tur: string) => ({
  anahtar, ad, grup, tur, varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false,
})
const KATALOG = {
  tablo: 'kalemler',
  gruplar: [{ anahtar: 'siparis', ad: 'Sipariş' }, { anahtar: 'tedarikci', ad: 'Tedarikçi' }, { anahtar: 'malzeme', ad: 'Malzeme' }],
  sutunlar: [
    K('order_no', 'Sipariş No', 'siparis', 'metin'), K('supplier_name', 'Tedarikçi', 'tedarikci', 'metin'),
    K('product_name', 'Malzeme / hizmet adı', 'malzeme', 'metin'), K('quantity', 'Miktar', 'malzeme', 'sayi'),
    K('received_qty', 'Gelen miktar', 'teslim', 'sayi'), K('promised_date', 'Teslim tarihi (termin)', 'teslim', 'tarih'),
    K('stock_entry_date', 'Stok girişi', 'teslim', 'tarih'), K('unit_price', 'Birim fiyat', 'tutar', 'sayi'),
    K('invoice_unit_price', 'Fatura birim fiyatı', 'fatura', 'sayi'), K('invoice_date', 'Fatura tarihi', 'fatura', 'tarih'),
    K('buyer', 'Satınalmacı', 'organizasyon', 'metin'), K('amount_try', 'TL karşılığı', 'hesaplanan', 'para'),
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
      case '/api/acik-siparisler/tablo/sutunlar':
        return { status: 200, body: KATALOG }
      case '/api/acik-siparisler/tablo/degerler':
        return { status: 200, body: { degerler: [{ deger: 'Uyd Berk', sayi: 12 }, { deger: 'Uyd Kuzey', sayi: 4 }], bos: 0, toplam_farkli: 2, kesik: false } }
      case '/api/acik-siparisler/':
        return { status: 200, body: OZET }
      case '/api/acik-siparisler/liste': {
        const tf = url.searchParams.getAll('tf')
        return {
          status: 200,
          body: { durum: 'hesaplandi', toplam: 1, tutar_try: 1000, satirlar: [SATIR], gruplar: [], dayanak: {},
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

describe('Tur 47-M (a) — Açık siparişler sütun başlığı filtresi', () => {
  it('Tedarikçi hunisi → değer seç + Uygula: tf adrese yazılır, liste ucu ve Excel aynı tf ile; hesap sütununda huni yok', async () => {
    const { calls } = mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=gecikmis&grupla=0')
    const tablo = await screen.findByRole('grid', { name: 'Gecikmiş açık' })
    // Tur 48-D (karar): hesap sütunları da filtrelenir — 47-M'deki "hunisiz" beklentisi bu isteğin TERSİYDİ
    expect(within(tablo).getByRole('button', { name: 'Kalan TL filtresi' })).toBeInTheDocument()
    expect(within(tablo).getByRole('button', { name: 'Gecikme filtresi' })).toBeInTheDocument()
    fireEvent.click(within(tablo).getByRole('button', { name: 'Tedarikçi filtresi' }))
    const pen = await screen.findByRole('dialog', { name: 'Tedarikçi filtresi' })
    fireEvent.click(await within(pen).findByRole('checkbox', { name: /Uyd Berk/ }))
    fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
    await waitFor(() => expect(adres().getAll('tf')).toEqual(['supplier_name:in:Uyd Berk']))
    await waitFor(() => {
      const l = calls.filter((c) => c.path === '/api/acik-siparisler/liste').at(-1)!
      expect(new URLSearchParams(l.search).getAll('tf')).toEqual(['supplier_name:in:Uyd Berk'])
    })
    // kuyruk sayaçları Süzgeç kapsamında kalır (tf almaz)
    for (const c of calls.filter((x) => x.path === '/api/acik-siparisler/')) expect(new URLSearchParams(c.search).getAll('tf')).toEqual([])
    const excel = await waitFor(() => menudenAl('acik-excel'))
    expect(new URL(excel.getAttribute('data-url') ?? '', 'http://x').searchParams.getAll('tf')).toEqual(['supplier_name:in:Uyd Berk'])
    const serit = await screen.findByRole('region', { name: 'Bu tablo' })
    expect(within(serit).getByRole('button', { name: 'Tedarikçi: Uyd Berk' })).toBeInTheDocument()
    expect(await within(serit).findByTestId('tablo-ozet')).toHaveTextContent('1 / 4 satır')
  })

  it('kuyruk değişince tablo filtresi kalır, sütun seçimi kuyruğa özel olduğu için düşer', async () => {
    const user = userEvent.setup()
    mockServer(handler())
    renderApp('/acik-siparisler?kuyruk=gecikmis&tf=buyer:in:EKAYA&sutunlar=order_no,buyer')
    await screen.findByRole('grid', { name: 'Gecikmiş açık' })
    await user.click(kuyrukSekmesi('gelecek'))
    await waitFor(() => expect(adres().get('kuyruk')).toBeNull())
    expect(adres().getAll('tf')).toEqual(['buyer:in:EKAYA'])
    expect(adres().get('sutunlar')).toBeNull()
  })

  it('katalog eşlemesi: kuyruğun sütunları önce ve görünür; kalan kalem sütunları gizli (Tur 48-J); başlık adıyla', () => {
    const k = parseKatalog(KATALOG)!
    const g = acikKatalogu(k, 'gecikmis')
    // Tur 48-D: kuyruğun kalem sütunları + kuyruk hesabı sütunları, ekran sırasıyla
    expect(g.sutunlar.filter((s) => s.varsayilanGorunur).map((s) => s.anahtar)).toEqual([
      'order_no', 'supplier_name', 'product_name', 'received_qty', 'kuyruk_kalan', 'kuyruk_tutar', 'promised_date', 'kuyruk_gecikme', 'stock_entry_date', 'buyer',
    ])
    expect(g.sutunlar.filter((s) => s.varsayilanGorunur && !s.anahtar.startsWith('kuyruk_')).map((s) => s.anahtar)).toEqual(Object.values(ACIK_TF_KOLONU.gecikmis))
    // Tur 48-J (kullanıcı "sütunlar hâlâ yetersiz"): kalem kataloğunun kalan sütunları seçilebilir, varsayılan GİZLİ
    expect(g.sutunlar.find((s) => s.anahtar === 'amount_try')?.varsayilanGorunur).toBe(false)
    expect(g.sutunlar.find((s) => s.anahtar === 'product_name')?.ad).toBe('Ürün')
    expect(acikKatalogu(k, 'baglanti').sutunlar.filter((s) => s.varsayilanGorunur).map((s) => s.anahtar)).toEqual(['kuyruk_kural', 'kuyruk_kanit', 'kuyruk_tutar', 'buyer'])
  })
})

// ── (b) kısıtlı kullanıcı kapsam çipi ──
const FIRMALAR = Array.from({ length: 6 }, (_, i) => ({ id: i + 1, name: `Uyd Firma ${i + 1}`, code: `UF${i + 1}` }))
const KISITLI = {
  id: 7, username: 'deneme', role: 'viewer', must_change_password: false,
  firmalar: FIRMALAR, tum_firmalar: false,
  veri_yetkisi: [{ field: 'evrak_tipi', label: 'Evrak tipi', values: ['PO001', 'PO002', 'PO003', 'PO006'].map((v) => ({ value: v, label: v })) }],
  veri_yetkisi_kapsam_disi: [],
  profil: { id: 4, ad: 'Deneme satınalma', tur: 'normal', yonetici: false },
  ekranlar: ['ozet', 'siparisler'],
  ozel_anahtarlar: [],
  kapsam: {
    tum_firmalar: false, firmalar: FIRMALAR.map((f) => ({ id: f.id, ad: f.name })),
    tum_siparis_tipleri: false, siparis_tipleri: ['PO001', 'PO002', 'PO003', 'PO006'], ek_kurallar: [],
  },
  kapsam_kisitli: true, kapsam_surumu: 'k1', yonetici_adlari: ['Uydurma Yonetici'], onizleme: null,
}

describe('Tur 47-M (b, c) — kısıtlı kullanıcıda kapsam çipi kısa', () => {
  it('6 firma + 4 sipariş tipi: çip "6 firma · 4 sipariş tipi" (tek tek kod yok), tam liste (i) içinde', async () => {
    mockServer((url, init) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: KISITLI }
      if (url.pathname === '/api/analytics/companies') return { status: 200, body: FIRMALAR }
      return happyHandler(url, init)
    })
    renderApp('/ozet')
    const cip = await screen.findByTestId('kapsam-cipi')
    const metin = within(cip).getByTestId('kapsam-metni')
    expect(metin).toHaveTextContent(/^6 firma · 4 sipariş tipi$/)
    expect(metin.textContent).not.toMatch(/UF\d|PO00/)
    // (c) daralabilir metin: üst çubukta "…" ile kısalır (dui-truncate zinciri); sayı yazı tipi metne verilmez
    expect(metin).toHaveClass('dui-truncate')
    expect(metin).not.toHaveClass('dui-num')
    const bilgi = bilgiMetni(cip)
    expect(bilgi).toContain('Firma: UF1 · Uyd Firma 1, UF2 · Uyd Firma 2')
    expect(bilgi).toContain('Sipariş tipi: PO001, PO002, PO003, PO006')
  })

  it('özet kuralı: en çok iki değer adıyla, fazlası sayı; ek kural "+N kural"', () => {
    expect(KAPSAM_LISTE_SINIRI).toBe(2)
    expect(kisaListe(['A', 'B'], 'firma')).toBe('A, B')
    expect(kisaListe(['A', 'B', 'C'], 'firma')).toBe('3 firma')
    const k = { tumFirmalar: false, firmalar: [{ id: 1, ad: 'X', kod: 'X1' }], tumSiparisTipleri: false, siparisTipleri: ['P1', 'P2', 'P3'], ekKurallar: [{ field: 'g', label: 'Grup', values: [{ value: 'a', label: 'a' }] }] }
    expect(kapsamOzeti(k)).toBe('X1 · 3 sipariş tipi · +1 kural')
    expect(kapsamOzeti({ ...k, tumFirmalar: true, tumSiparisTipleri: true, ekKurallar: [{ field: 'g', label: 'Grup', values: ['a', 'b', 'c'].map((v) => ({ value: v, label: v })) }] })).toBe('Grup: 3 değer')
  })

  it('(c) CSS: kapsam çipi üst çubukta en çok genişlikli; Benim verilerim bandı süzgeç şeridinin üstünde kendi satırı', () => {
    const app = readFileSync(resolve(__dirname, '../styles/app.css'), 'utf8')
    expect(app).toMatch(/\.shell-kapsam > \.dui-chip \{[^}]*max-width: 260px/)
    const facets = readFileSync(resolve(__dirname, '../ui/facets.css'), 'utf8')
    expect(facets).toMatch(/\.dui-filterbar:has\(> \.dui-persona\) \{[^}]*flex-wrap: wrap/)
    expect(facets).toMatch(/\.dui-filterbar > \.dui-persona \{[^}]*flex: 1 0 calc\(100% \+ 2 \* var\(--dui-page-pad\)\)/)
  })
})
