import { describe, expect, it } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, KPIS, mockServer, renderApp, type Handler } from './harness'
import {
  FIRMA_VURGU,
  KALEM_VURGU,
  SIPARIS_VURGU,
  TEDARIKCI_VURGU,
  TON_ROZET,
  URUN_VURGU,
  ozetVurgulari,
  parseIcgoru,
  vurguTonu,
  type VurguTanimi,
} from '../drawer/Icgoru'
import { Metric, StatusBadge } from '../ui'
import { siparisBaslikDurumu } from '../drawer/SiparisCekmece'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

/**
 * Tur 6 K6 — çekmece Özet sekmesinde kritik durum rozetleri ve metrik tonu. Kaynak aynı çekmecenin içgörü yanıtı:
 * rozetin tonu = içgörü satırının tonu. Yalnız kötü/dikkat renkli; iyi/nötr/bilgi sade; hesaplanamaz/kilitli/kapsam
 * dışı gri. Fixture UYDURMA; gerçek firma/ürün adı yok.
 */
type Res = { status: number; body?: unknown }
const ok = (body: unknown): Res => ({ status: 200, body })

const satir = (key: string, over: Record<string, unknown> = {}) => ({
  key,
  tone: 'kotu',
  sentence: `Cümle ${key}`,
  value: 1,
  unit: 'gün',
  impact_try: null,
  impact_label: null,
  ratio: null,
  basis: { text: `dayanak ${key}`, records: 2 },
  coverage: null,
  status: 'hesaplandi',
  reason: null,
  column: null,
  action: null,
  ...over,
})
const yanit = (items: readonly unknown[], extra: Record<string, unknown> = {}) => ({ items, basis: { reference_date: '2026-07-17', ...extra } })

/** Her çekmece: kötü/dikkat satırı (renkli), iyi satırı (sade), hesaplanamaz satırı (gri). */
const FIXTURE = {
  siparis: [
    satir('acik_kalem', { tone: 'kotu', value: 45, impact_try: 1000, impact_label: 'açık tutar' }),
    satir('onay_zinciri', { tone: 'dikkat', value: 0, unit: 'kayıtlı onay adımı', impact_label: 'onay kaydı boş' }),
    satir('fiyat_etkisi', { tone: 'iyi', value: -3, unit: '%' }),
  ],
  kalem: [
    satir('teslim_fatura', { tone: 'kotu', value: 40, impact_label: 'faturası gelmemiş' }),
    satir('onceki_alim', { tone: 'iyi', value: -4, unit: '%' }),
    satir('anomali', { tone: 'notr', status: 'hesaplanamaz', value: null, reason: 'bu ürünün (aynı para birimi) alım sayısı 2 (en az 3 gerekir)' }),
  ],
  urun: [
    satir('tek_kaynak', { tone: 'dikkat', value: 1, unit: 'tedarikçi', impact_label: 'maruz kalan' }),
    satir('fiyat_egilimi', { tone: 'iyi', value: -2, unit: '%' }),
  ],
  tedarikci: [
    satir('faturasiz', { tone: 'dikkat', value: 5000, unit: 'TL', impact_label: 'faturası gelmemiş' }),
    satir('fiyat_artis_hizi', { tone: 'iyi', value: -0.5, unit: '%/ay' }),
  ],
  firma: [
    satir('acik_kalem', { tone: 'kotu', value: 90, impact_label: 'açık tutar' }),
    satir('teklifsiz_pay', { tone: 'notr', status: 'hesaplanamaz', value: null, reason: 'veri yetkiniz teklif kayıtlarını kapsamıyor (sütun kuralı)' }),
    satir('onaysiz_pay', { tone: 'dikkat', value: 40, unit: '%' }),
    satir('grup_pahali', { tone: 'iyi', value: 0, unit: 'ürün' }),
  ],
} as const

const FIRMALAR = [{ id: 3, name: 'Deneme Birinci A.Ş.', code: 'D1', order_count: 12, total_spend: 3_000_000 }]

function handler(icgoru: Partial<Record<keyof typeof FIXTURE, readonly unknown[]>> = {}): Handler {
  const ic = { ...FIXTURE, ...icgoru }
  return (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/kpis':
        return ok(KPIS)
      case '/api/analytics/companies':
        return ok(FIRMALAR)
      case '/api/orders/123':
        return ok({
          order: { id: 123, order_no: 'PO-DENEME-1', supplier_id: 45, supplier_name: 'Ted A', company_id: 3, company_name: 'Deneme Birinci A.Ş.', approval_date: '2026-03-01', currency: 'TRY' },
          items: [{ id: 901, product_id: 77, product_name: 'Deneme vida M8', quantity: 10, unit: 'AD', unit_price: 5, amount_excl_tax: 50, delivery_status: 'OK', invoice_status: 'Hiç' }],
          basis: { reference_date: '2026-07-17' },
        })
      case '/api/suppliers/45':
        return ok({ supplier: { id: 45, name: 'Ted A' }, company_breakdown: [{ company_id: 3, company_name: 'Deneme Birinci A.Ş.', total: 50 }], top_products: [], monthly_trend: [] })
      case '/api/analytics/product/77':
        return ok({ product: { id: 77, name: 'Deneme vida M8' }, supplier_comparison: [{ supplier_id: 45, supplier_name: 'Ted A' }], recent_orders: [], spend_by_year: [] })
      case '/api/icgoru/siparis/123':
        return ok(yanit(ic.siparis))
      case '/api/icgoru/kalem/901':
        return ok(yanit(ic.kalem, { order_id: 123 }))
      case '/api/icgoru/urun/77':
        return ok(yanit(ic.urun))
      case '/api/icgoru/tedarikci/45':
        return ok(yanit(ic.tedarikci))
      case '/api/icgoru/firma/3':
        return ok(yanit(ic.firma))
    }
    return undefined
  }
}

const CEKMECE: Record<keyof typeof FIXTURE, string> = {
  siparis: '/ozet?cekmece=siparis:123:ozet',
  kalem: '/ozet?cekmece=kalem:901:ozet',
  urun: '/ozet?cekmece=urun:77:ozet',
  tedarikci: '/ozet?cekmece=tedarikci:45:ozet',
  firma: '/ozet?cekmece=firma:3:ozet',
}

const dikkat = () => screen.findByTestId('ozet-vurgu')
const renkliler = () => Array.from(document.querySelectorAll<HTMLElement>('[data-vurgu][data-durum="renkli"]'))

describe('Özet vurguları (mesaj8 K6) — içgörü tonu = rozet tonu; renk yalnız başlık · metrik · Dikkat', () => {
  for (const tur of Object.keys(FIXTURE) as (keyof typeof FIXTURE)[]) {
    it(`${tur}: kötü/dikkat Dikkat listesinde (ton aynı), iyi sade, hesaplanamaz renksiz; en çok 2 ton`, async () => {
      mockServer(handler())
      renderApp(CEKMECE[tur])
      const liste = await dikkat()
      const gri = screen.queryByTestId('ozet-vurgu-gri')
      for (const r of FIXTURE[tur] as readonly ReturnType<typeof satir>[]) {
        const el = liste.querySelector<HTMLElement>(`[data-vurgu="${r.key}"]`)
        const g = gri?.querySelector<HTMLElement>(`[data-vurgu="${r.key}"]`) ?? null
        if (r.status !== 'hesaplandi') {
          // renksiz: "veri yok" ya da kapsam dışı metni; Dikkat listesine GİRMEZ
          expect(el).toBeNull()
          expect(g?.dataset.durum).toBe('gri')
          expect(g?.querySelector('[data-state]')?.getAttribute('data-state')).toBe('veri-yok')
          expect(g?.textContent).toMatch(/veri yok|veri yetkiniz dışında/)
        } else if (r.tone === 'kotu' || r.tone === 'dikkat') {
          expect(el?.dataset.tone).toBe(r.tone) // içgörüdeki ton ile özet rozeti AYNI
          expect(el?.querySelector('[data-state]')?.getAttribute('data-state')).toBe(r.tone === 'kotu' ? 'tehlike' : 'uyari')
        } else {
          expect(el).toBeNull() // iyi / nötr / bilgi: sade
          expect(g).toBeNull()
        }
      }
      // gökkuşağı yok: çekmecede renkli olan her şey kötü ya da dikkat — en çok 2 ton
      const tonlar = new Set(renkliler().map((x) => x.dataset.tone))
      expect(tonlar.size).toBeLessThanOrEqual(2)
      for (const t of tonlar) expect(['kotu', 'dikkat']).toContain(t)
      expect(document.querySelector('.dui-badge--iyilesiyor, .dui-badge--gercek-sifir')).toBeNull()
      // gri durum renksiz: taralı rozet, uyarı/tehlike değil
      expect(gri?.querySelector('.dui-badge--uyari, .dui-badge--tehlike') ?? null).toBeNull()
    })
  }

  it('sipariş: Dikkat listesi sunucu sırasında, tutar ve etiket; gecikme metriği aynı tonda; rozet ikonlu', async () => {
    mockServer(handler())
    renderApp(CEKMECE.siparis)
    const liste = await dikkat()
    expect(liste).toHaveTextContent('Dikkat')
    expect(Array.from(liste.querySelectorAll<HTMLElement>('[data-vurgu]')).map((x) => x.dataset.vurgu)).toEqual(['acik_kalem', 'onay_zinciri'])
    expect(within(liste).getByText('gecikme')).toBeInTheDocument()
    expect(liste).toHaveTextContent('Cümle acik_kalem')
    expect(within(liste).getByText('TL açık tutar')).toBeInTheDocument()
    expect(within(liste).getByText('onay kaydı boş')).toBeInTheDocument() // sunucunun kısa etiketi
    const ref = render(<StatusBadge kind="uyari" icon="file-x">onay kaydı boş</StatusBadge>).container.querySelector('.dui-badge')
    expect(ref).not.toBeNull()
    expect(liste.querySelector('[data-vurgu="onay_zinciri"] .dui-badge')?.isEqualNode(ref)).toBe(true)
    // T36B (Mesaj 25 üst şerit): gecikme tonu "Teslim alınan" hücresinde 8 px işaret, aynı ton
    const hucre = screen.getByText('Teslim alınan', { selector: '.dui-mstrip__labeltext' }).closest('.dui-mstrip__cell') as HTMLElement
    expect(hucre.querySelector('.dui-mstrip__mark--kotu')).not.toBeNull()
    // tamam olan gösterge işaretsiz
    expect(screen.getByText('Tutar', { selector: '.dui-mstrip__labeltext' }).closest('.dui-mstrip__cell')?.querySelector('.dui-mstrip__mark')).toBeNull()
  })

  it('sipariş: kritik yoksa Dikkat listesi çizilmez ("Dikkat yok" da yazılmaz), metrik mürekkep', async () => {
    mockServer(handler({ siparis: [satir('acik_kalem', { tone: 'bilgi', value: 5 }), satir('onay_zinciri', { tone: 'bilgi', value: 2 })] }))
    renderApp(CEKMECE.siparis)
    await screen.findByText('Teslim alınan', { selector: '.dui-mstrip__labeltext' })
    // T36B: İçgörü Özet'in en altında — iki satır yüklendi
    await waitFor(() => expect(within(screen.getByTestId('icgoru-siparis')).getAllByRole('listitem')).toHaveLength(2))
    expect(screen.queryByTestId('ozet-vurgu')).toBeNull()
    expect(screen.queryByText(/Dikkat yok/)).toBeNull()
    expect(screen.getByText('Teslim alınan', { selector: '.dui-mstrip__labeltext' }).closest('.dui-mstrip__cell')?.querySelector('.dui-mstrip__mark')).toBeNull()
  })

  it('sipariş başlığı: gecikme SUNUCUDAN (acik_kalem), tarayıcı yaşı/eşiği kullanılmaz', async () => {
    // sipariş 01.03.2026, veri tarihi 17.07.2026 → tarayıcı 138 gün derdi; sunucu 45 diyor
    mockServer(handler())
    renderApp(CEKMECE.siparis)
    expect(await screen.findByText('gecikmiş · 45 gün')).toBeInTheDocument()
    // başlık rozeti tonu = Dikkat listesindeki gecikme tonu (kötü → tehlike)
    const bas = screen.getByTestId('baslik-vurgu')
    expect(bas.dataset.tone).toBe('kotu')
    expect(bas.querySelector('[data-state]')?.getAttribute('data-state')).toBe('tehlike')
    expect((await dikkat()).querySelector('[data-vurgu="acik_kalem"]')?.getAttribute('data-tone')).toBe('kotu')
    expect(Array.from(document.querySelectorAll('.dui-badge')).filter((b) => /gecikmiş/.test(b.textContent ?? '')).map((b) => b.textContent)).toEqual(['gecikmiş · 45 gün'])
  })

  it('sipariş başlığı: eşik altı açık kalem "teslim bekliyor"; açık yoksa fatura durumu; hesaplanamazsa "durum yok"', () => {
    const o = { items: [{ invoice: 'Hiç' }] } as unknown as Parameters<typeof siparisBaslikDurumu>[0]
    const d = (rows: unknown[]) => parseIcgoru(yanit(rows))
    expect(siparisBaslikDurumu(o, d([satir('acik_kalem', { tone: 'bilgi', value: 5 })]), false)).toEqual({ kind: 'teslim-bekliyor', days: 5 })
    expect(siparisBaslikDurumu(o, d([satir('acik_kalem', { tone: 'kotu', value: 90 })]), false)).toEqual({ kind: 'gecikmis', days: 90 })
    expect(siparisBaslikDurumu(o, d([satir('acik_kalem', { tone: 'iyi', value: 0 })]), false)).toEqual({ kind: 'faturasiz' })
    expect(siparisBaslikDurumu(o, d([satir('acik_kalem', { status: 'hesaplanamaz', reason: 'kalemlerin teslim durumu boş' })]), false)).toEqual({ kind: 'veri-yok' })
    expect(siparisBaslikDurumu(o, null, true)).toEqual({ kind: 'veri-yok' })
    expect(siparisBaslikDurumu(o, null, false)).toBeNull()
  })

  it('başlık rozeti: en kritik (sunucu sırasında ilk) renkli durum — ürün', async () => {
    mockServer(handler())
    renderApp(CEKMECE.urun)
    const b = await screen.findByTestId('baslik-vurgu')
    expect(b).toHaveTextContent('tek kaynak')
    expect(b.querySelector('[data-tone]')?.getAttribute('data-tone')).toBe('dikkat')
  })

  it('firma: başlık rozeti gecikme; kapsam dışı satır renksiz ve kapsam dışı metniyle', async () => {
    mockServer(handler())
    renderApp(CEKMECE.firma)
    expect(await screen.findByTestId('baslik-vurgu')).toHaveTextContent('gecikme')
    await dikkat()
    const el = screen.getByTestId('ozet-vurgu-gri').querySelector('[data-vurgu="teklifsiz_pay"]') as HTMLElement
    expect(el).toHaveTextContent('teklifsiz harcama: veri yetkiniz dışında')
    expect(el.dataset.tone).toBe('notr')
    expect(el.querySelector('.dui-badge--hatch')).not.toBeNull()
  })

  it('kalem: faturasız + "Teslim · fatura" kötü; 10× şüphesi dikkat tonunda tek satır', async () => {
    mockServer(
      handler({
        kalem: [
          satir('teslim_fatura', { tone: 'kotu', value: 40, impact_label: 'faturası gelmemiş' }),
          satir('onceki_alim', { tone: 'notr', status: 'hesaplanamaz', value: null, reason: 'birim/kayıt şüphesi: önceki alıma oran 12,0× — farka katılmaz' }),
          satir('anomali', { tone: 'notr', status: 'hesaplanamaz', value: null, reason: 'birim/kayıt şüphesi: medyana oran 11,0×' }),
        ],
      }),
    )
    renderApp(CEKMECE.kalem)
    const liste = await dikkat()
    expect(within(liste).getByText('faturasız')).toBeInTheDocument()
    const suphe = liste.querySelectorAll('[data-vurgu="suphe_10x"]')
    expect(suphe).toHaveLength(1)
    expect((suphe[0] as HTMLElement).dataset.tone).toBe('dikkat')
    expect(suphe[0]).toHaveTextContent('10× fiyat şüphesi')
    // T36B: faturasız tonu üst şeridin "Teslim alınan" hücresinde; birim fiyat işaretsiz
    const serit = screen.getByRole('group', { name: 'Kalem özeti' })
    expect(within(serit).getByText('Teslim alınan').closest('.dui-mstrip__cell')?.querySelector('.dui-mstrip__mark--kotu')).not.toBeNull()
    expect(within(serit).getByText('Birim fiyat').closest('.dui-mstrip__cell')?.querySelector('.dui-mstrip__mark--kotu')).toBeNull()
  })

  it('ürün: "Tedarikçi" şerit hücresi dikkat işaretli (Tur 36-C: renk yalnız 8 px işarette); alt yazı kuralı iddia etmez', async () => {
    mockServer(handler())
    renderApp(CEKMECE.urun)
    await dikkat()
    const m = screen.getByText('Tedarikçi', { selector: '.dui-mstrip__labeltext' }).closest('.dui-mstrip__cell') as HTMLElement
    expect(m.querySelector('.dui-mstrip__mark--dikkat')).not.toBeNull()
    expect(m).toHaveTextContent('tüm dönemde tek tedarikçi')
  })

  it('ürün Tedarikçiler (X6): satır tedarikçi × para birimi; sekme sayısı tedarikçi; karışıkta fiyat sıralaması yok', async () => {
    const h = handler()
    mockServer((url, init) =>
      url.pathname === '/api/analytics/product/77'
        ? ok({
            product: { id: 77, name: 'Deneme vida M8' },
            supplier_comparison: [
              { supplier_id: 45, supplier_name: 'Ted A', currency: 'TL', avg_price: 40000, min_price: 40000, max_price: 40000, order_count: 1 },
              { supplier_id: 45, supplier_name: 'Ted A', currency: 'EUR', avg_price: 55, min_price: 50, max_price: 60, order_count: 2 },
            ],
            recent_orders: [],
            spend_by_year: [],
          })
        : h(url, init),
    )
    renderApp('/ozet?cekmece=urun:77:tedarikciler')
    expect(await screen.findByRole('tab', { name: 'Tedarikçiler 1' })).toBeInTheDocument()
    // Tur 36-C: fiyat aralığı (en düşük–en yüksek) kendi para biriminde; çevrilmiş ortak fiyat yok
    expect(await screen.findByText(/^50,00–60,00 EUR$/)).toBeInTheDocument()
    expect(screen.getByText(/^40\.000,00–40\.000,00 TL$/)).toBeInTheDocument()
    expect(screen.getByText(/farklı para\s+birimleri\s+karşılaştırılmaz/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /En düşük/ })).toBeNull()
  })

  it('içgörü alınamazsa: renkli rozet yok, renksiz not', async () => {
    const h = handler()
    mockServer((url, init) => (url.pathname === '/api/icgoru/tedarikci/45' ? { status: 500, body: { detail: 'x' } } : h(url, init)))
    renderApp(CEKMECE.tedarikci)
    const not = await screen.findByTestId('ozet-vurgu-gri', {}, { timeout: 8000 })
    expect(not).toHaveTextContent('içgörü alınamadı')
    expect(screen.queryByTestId('ozet-vurgu')).toBeNull()
    expect(renkliler()).toHaveLength(0)
  }, 15000)
})

describe('Özet vurguları — eşleme birimi', () => {
  const TUM: readonly VurguTanimi[] = [...new Map([...SIPARIS_VURGU, ...KALEM_VURGU, ...URUN_VURGU, ...TEDARIKCI_VURGU, ...FIRMA_VURGU].map((t) => [t.key, t])).values()]

  it('ton → rozet türü: kötü tehlike, dikkat uyarı; iyi/nötr/bilgi rozet üretmez', () => {
    expect(TON_ROZET).toEqual({ kotu: 'tehlike', dikkat: 'uyari' })
    for (const tone of ['iyi', 'notr', 'bilgi', 'kotu', 'dikkat'] as const) {
      const d = parseIcgoru(yanit(TUM.map((t) => satir(t.key, { tone }))))
      const vs = ozetVurgulari(d, TUM)
      expect(vs).toHaveLength(TUM.length)
      for (const v of vs) {
        expect(v.tone).toBe(tone)
        expect(v.durum).toBe(tone === 'kotu' || tone === 'dikkat' ? 'renkli' : 'sade')
        expect(vurguTonu(vs, v.key)).toBe(v.durum === 'renkli' ? tone : undefined)
      }
    }
  })

  it('hesaplanamaz ve kilitli gri ("veri yok"); yanıt yoksa vurgu yok', () => {
    const d = parseIcgoru(
      yanit([
        satir('acik_kalem', { tone: 'kotu', status: 'hesaplanamaz', reason: 'kalemlerin teslim durumu boş' }),
        satir('onay_zinciri', { tone: 'kotu', status: 'kilitli', column: 'onay bilgisi' }),
      ]),
    )
    const vs = ozetVurgulari(d, SIPARIS_VURGU)
    expect(vs.map((v) => [v.key, v.durum, v.kind, v.tone])).toEqual([
      ['acik_kalem', 'gri', 'veri-yok', 'notr'],
      ['onay_zinciri', 'gri', 'veri-yok', 'notr'],
    ])
    expect(vs[0]?.metin).toBe('açık kalem yaşı: veri yok')
    expect(vurguTonu(vs, 'acik_kalem')).toBeUndefined()
    expect(ozetVurgulari(null, SIPARIS_VURGU)).toEqual([])
  })

  it('10× (basis.suphe_disi) dikkat satırı kaynağının hemen ardından; sıra SUNUCUNUN (yeniden sıralama yok)', () => {
    const d = parseIcgoru(
      yanit([
        satir('onay_zinciri', { tone: 'notr', status: 'hesaplanamaz', reason: 'onay bilgisi okunamadı' }),
        satir('fiyat_etkisi', { tone: 'dikkat', basis: { text: 'x', suphe_disi: 2 } }),
        satir('acik_kalem', { tone: 'kotu' }),
      ]),
    )
    const vs = ozetVurgulari(d, SIPARIS_VURGU)
    expect(vs.map((v) => v.key)).toEqual(['onay_zinciri', 'fiyat_etkisi', 'suphe_10x', 'acik_kalem'])
    expect(vs.find((v) => v.key === 'suphe_10x')?.aciklama).toContain('2 kayıt')
  })

  // Tur 55 vurgu dili (bilerek değişti): üst çizgi artık renklenmez (kenarlık = gürültü); değer rengi + işaret kalır.
  it('metrik vurgusu: değer rengi (+ işaret), üst çizgi/zemin boyanmaz (ui.css)', () => {
    const css = readFileSync(resolve(__dirname, '../ui/ui.css'), 'utf8')
    expect(css).toMatch(/\.dui-metric\s*{[^}]*border-top:\s*2px solid transparent/)
    expect(css).not.toMatch(/border-top-color:\s*var\(--dui-metric-tone\)/)
    expect(css).toMatch(/\.dui-metric--kotu \.dui-metric__value,\s*\.dui-metric--dikkat \.dui-metric__value\s*{\s*color:\s*var\(--dui-metric-tone\)/)
    const blok = css.slice(css.indexOf('.dui-metric--kotu,'), css.indexOf('.dui-badges'))
    expect(blok).not.toMatch(/background/)
  })
})

describe('Metric tonu (ui, iş alanı kelimesi yok)', () => {
  it('yalnız kötü ve dikkat vurgulanır; iyi/nötr/bilgi sade; değer yoksa gri "veri yok"', () => {
    const { container } = render(
      <>
        <Metric label="a" value="1" tone="kotu" />
        <Metric label="b" value="1" tone="dikkat" />
        <Metric label="c" value="1" tone="iyi" />
        <Metric label="d" value="1" tone="bilgi" />
        <Metric label="e" value={null} tone="kotu" />
      </>,
    )
    const m = Array.from(container.querySelectorAll<HTMLElement>('.dui-metric'))
    expect(m.map((x) => x.className)).toEqual(['dui-metric dui-metric--kotu', 'dui-metric dui-metric--dikkat', 'dui-metric', 'dui-metric', 'dui-metric'])
    expect(m[4]).toHaveTextContent('veri yok')
    expect(m[4]?.querySelector('.dui-nodata')).not.toBeNull()
  })
})
