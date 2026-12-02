import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { tanimImzasi } from '../pages/raporlar/RaporOlusturucuPage'
import { BOS_TANIM, type Tanim } from '../pages/raporlar/veri'

/**
 * Tur 6 H9 — (1) kayıtlı raporda "kaydedilmemiş değişiklik" işareti TANIM değişince de çıkar (normalize imza:
 * anahtar sırası değişiklik değil), kaydedince ve ilk açılışta yok; (2) telefonda kart başlığındaki sağ denetimler
 * başlığın altında soldan başlar; (3) InlineEdit düğmesinin iç odak halkası için yatay iç boşluk. Veri tamamen uydurma.
 */
const ok = (body: unknown) => ({ status: 200, body })
const BOS_SZ = { firma: null, yil: null, f: [] as string[] }
const cssOku = (d: string) => readFileSync(resolve(__dirname, d), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '')

describe('tanimImzasi (normalize tanım karşılaştırması)', () => {
  const t: Tanim = { ...BOS_TANIM, olculer: ['harcama', 'kalem_sayisi'], gruplar: ['firma'] }
  it('anahtar sırası ve tanımsız alan değişiklik sayılmaz', () => {
    const karisik = JSON.parse('{"karsilastirma":null,"pivot":null,"siralama":{"yon":"azalan","alan":"olcu:harcama"},"olculer":["harcama","kalem_sayisi"],"gruplar":["firma"],"taban":"firma"}') as Tanim
    expect(tanimImzasi({ ...karisik, limit: undefined, grafik: undefined }, BOS_SZ)).toBe(tanimImzasi(t, BOS_SZ))
  })
  it('alan süzgeci sırası değişiklik değil; değer, firma, yıl değişikliktir', () => {
    const a = tanimImzasi(t, { firma: 2, yil: 2025, f: ['birim:ADET', 'depo:D1'] })
    expect(tanimImzasi(t, { firma: 2, yil: 2025, f: ['depo:D1', 'birim:ADET'] })).toBe(a)
    expect(tanimImzasi(t, { firma: 2, yil: 2025, f: ['depo:D2', 'birim:ADET'] })).not.toBe(a)
    expect(tanimImzasi(t, { firma: 1, yil: 2025, f: ['birim:ADET', 'depo:D1'] })).not.toBe(a)
    expect(tanimImzasi(t, { firma: 2, yil: 2024, f: ['birim:ADET', 'depo:D1'] })).not.toBe(a)
  })
  it('ölçü/grup sırası, sıralama, pivot, karşılaştırma ve grafik değişikliktir', () => {
    const a = tanimImzasi(t, BOS_SZ)
    expect(tanimImzasi({ ...t, olculer: ['kalem_sayisi', 'harcama'] }, BOS_SZ)).not.toBe(a)
    expect(tanimImzasi({ ...t, gruplar: [] }, BOS_SZ)).not.toBe(a)
    expect(tanimImzasi({ ...t, siralama: { alan: 'olcu:harcama', yon: 'artan' } }, BOS_SZ)).not.toBe(a)
    expect(tanimImzasi({ ...t, pivot: { satir: 'firma', sutun: 'ay', deger: 'harcama' } }, BOS_SZ)).not.toBe(a)
    expect(tanimImzasi({ ...t, karsilastirma: { c1: { bas: '2025-01-01', bit: '2025-03-31' }, c2: { bas: '2025-04-01', bit: '2025-06-30' } } }, BOS_SZ)).not.toBe(a)
    expect(tanimImzasi({ ...t, grafik: 'cubuk' }, BOS_SZ)).not.toBe(a)
    expect(tanimImzasi({ ...t, grafik: null }, BOS_SZ)).toBe(a)
  })
})

const KATALOG = {
  tabanlar: [{ key: 'firma', title: 'Firma', kilitli: null }, { key: 'tedarikci', title: 'Tedarikçi', kilitli: null }],
  boyutlar: [{ dim: 'firma', title: 'Firma', source: 'standart' }, { dim: 'ay', title: 'Ay', source: 'standart' }],
  olculer: [
    { key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para', kilitli: null },
    { key: 'kalem_sayisi', title: 'Kalem sayısı', additive: true, bicim: 'sayi', kilitli: null },
  ],
  yetki_notu: 'alıcının veri yetkisiyle',
}
const SONUC = {
  ad: 'Rapor',
  taban: { key: 'firma', title: 'Firma' },
  sutunlar: [{ key: 'firma', title: 'Firma', tur: 'text' }],
  gruplar: [],
  olculer: [{ key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para' }],
  satirlar: [{ tur: 'satir', hucreler: { firma: 'Uydurma Kuzey' }, degerler: { harcama: 1_000_000 }, kalem: 9 }],
  toplam: { degerler: { harcama: 1_000_000 }, kalem: 9, siparis: 4, satir: 1 },
  para_birimleri: [{ para_birimi: 'TL', tutar: 1_000_000, tl: 1_000_000, kalem: 9, kur_yok: 0 }],
  uyarilar: [],
}

/** Sunucu kaydı: tanım anahtarları sunucunun kendi sırasıyla (ekranın kurduğu sıradan farklı) döner; PUT kaydı günceller. */
function kayitSunucusu() {
  const kayit: Record<string, unknown> = {
    id: 7, name: 'Uydurma çeyrek raporu', taban: 'firma', owner: 'admin', mine: true, shared: false, last_run_at: null, dropped: 0,
    tanim: { suzgec: { f: [], yil: 2025, firma: null }, siralama: { yon: 'azalan', alan: 'olcu:harcama' }, olculer: ['harcama'], gruplar: [], taban: 'firma' },
  }
  const handler: Handler = (url, init) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/raporlar/katalog':
        return ok(KATALOG)
      case '/api/raporlar/calistir':
        return ok(SONUC)
      case '/api/raporlar':
        return init.method === 'GET' ? ok([kayit]) : ok({ id: 8 })
      case '/api/raporlar/7': {
        const b = typeof init.body === 'string' ? (JSON.parse(init.body) as { name: string; tanim: unknown; shared: boolean }) : null
        if (b) Object.assign(kayit, { name: b.name, tanim: b.tanim, shared: b.shared })
        return ok({ id: 7 })
      }
    }
    return url.pathname.startsWith('/api/filters') ? ok({ fields: [], hidden_empty: [] }) : undefined
  }
  return handler
}
const nokta = () => screen.queryByRole('img', { name: 'kaydedilmemiş değişiklik' })

describe('Kayıtlı rapor: tanım değişikliği "kaydedilmemiş" işareti', () => {
  it('ilk açılışta yok (adresteki farklı süzgeç kayıtlı olanla değişir); ölçü/pivot/karşılaştırma/grafik değişince var, geri alınınca yok', async () => {
    mockServer(kayitSunucusu())
    renderApp('/raporlar/7?yil=2024&firma=2&gorunum=gelismis')
    await screen.findByRole('heading', { level: 1, name: 'Uydurma çeyrek raporu' })
    await screen.findByRole('table', { name: 'Rapor tablosu' })
    await waitFor(() => expect(nokta()).toBeNull())

    const olcu = screen.getByRole('checkbox', { name: /Kalem sayısı/ })
    fireEvent.click(olcu)
    expect(nokta()).toBeInTheDocument()
    expect(nokta()).toHaveAttribute('title', 'Kaydedilmemiş değişiklik: seçimler kayıtlı rapordan farklı')
    fireEvent.click(olcu)
    expect(nokta()).toBeNull()

    for (const ad of ['Çapraz tablo ekle', 'Önceki dönemle karşılaştır']) {
      fireEvent.click(screen.getByRole('checkbox', { name: ad }))
      expect(nokta()).toBeInTheDocument()
      fireEvent.click(screen.getByRole('checkbox', { name: ad }))
      expect(nokta()).toBeNull()
    }

    const grup = screen.getByRole('radiogroup', { name: 'Grafik türü' })
    fireEvent.click(within(grup).getByRole('radio', { name: /Çubuk/ }))
    expect(nokta()).toBeInTheDocument()
    fireEvent.click(within(grup).getByRole('radio', { name: /Yalnız tablo/ }))
    expect(nokta()).toBeNull()

    fireEvent.change(screen.getByRole('combobox', { name: 'Neyin raporu' }), { target: { value: 'tedarikci' } })
    expect(nokta()).toBeInTheDocument()
  })

  it('Üzerine kaydet sonrası işaret kalkar (sunucu yeni tanımı döndürür)', async () => {
    const { calls } = mockServer(kayitSunucusu())
    renderApp('/raporlar/7?gorunum=gelismis')
    await screen.findByRole('heading', { level: 1, name: 'Uydurma çeyrek raporu' })
    await screen.findByRole('table', { name: 'Rapor tablosu' })
    await waitFor(() => expect(nokta()).toBeNull())
    fireEvent.click(screen.getByRole('checkbox', { name: /Kalem sayısı/ }))
    expect(nokta()).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Kaydet' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Üzerine kaydet' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    await waitFor(() => expect(nokta()).toBeNull())
  })
})

describe('Denk UI CSS düzeltmeleri', () => {
  it('telefonda kart başlığının sağ denetimleri başlığın altında soldan, tam genişlik (sayfa başlığı kuralıyla aynı)', () => {
    const css = cssOku('../ui/ui.css')
    const telefon = [...css.matchAll(/@media \(max-width: 767px\)\s*\{([\s\S]*?)\n\}/g)].map((m) => m[1]).join('\n')
    const kural = telefon.match(/\.dui-card__right\s*\{([^}]*)\}/)?.[1] ?? ''
    expect(kural).toMatch(/margin-left:\s*0/)
    expect(kural).toMatch(/width:\s*100%/)
  })

  it('InlineEdit düğmesi: iç odak halkası (-2px) için yatay iç boşluk ≥ halka genişliği', () => {
    const css = cssOku('../ui/forms.css')
    const kural = css.match(/\n\.dui-inlineedit\s*\{([^}]*)\}/)?.[1] ?? ''
    const yatay = Number(kural.match(/padding:\s*0 (\d+)px/)?.[1] ?? 0)
    expect(yatay).toBeGreaterThanOrEqual(4)
    expect(css).toMatch(/\.dui-inlineedit:focus-visible\s*\{\s*outline-offset:\s*-2px/)
  })
})
