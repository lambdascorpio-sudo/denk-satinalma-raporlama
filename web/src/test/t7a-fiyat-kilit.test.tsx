import { describe, expect, it } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { createQueryClient } from '../api/query'
import { MeContext } from '../auth/MeContext'
import type { Me } from '../auth/session'
import { LockedPanel, DeltaBars, type DeltaBar } from '../ui'
import { deltaDuzeni } from '../ui/TimePlots'
import { KatalogKilidi } from '../pages/satinalma/kilit'
import { UrunFiyatGecmisi, parseFiyatGecmisi } from '../drawer/UrunFiyat'
import { ADMIN, mockServer, renderApp } from './harness'

/**
 * Tur 7 t7a — M12 kilit bileşeni (üç boy) + M1/M2 ürün Fiyat geçmişi hâlleri + M7 kalem fiyat dağılımı.
 * Fixture UYDURMA (gerçek firma/ürün adı yok). Hesap sunucuda; burada yalnız okuma/çizim ve hâller sınanır.
 */
type Res = { status: number; body?: unknown }
const ok = (body: unknown): Res => ({ status: 200, body })

function sar(children: ReactNode, me: Me | null = ADMIN as Me) {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <MeContext.Provider value={me}>{children}</MeContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const KATALOG = {
  adimlar: [],
  sutunlar: [
    { key: 'gercek_odeme_tarihi', label: 'Gerçek ödeme tarihi', adim: 'nakit', durum: 'yok', erp: { logo: 'ORNEK.LOGO_ALAN', mikro: 'ornek_mikro', canias: null }, analizler: [], ekranlar: [] },
  ],
  ozet: {},
  ornekler: [],
}

describe('M12 kilit bileşeni', () => {
  it('kart: ad, gereken sütun cümlesi, kaynak satırı (örnek, teyit edin), eylem', () => {
    const { container } = sar(
      <LockedPanel title="Deneme analizi" need="Örnek sütun" sources={[{ system: 'Sistem1', field: 'TABLO.ALAN' }]} action={<a href="#x">Yol</a>}>
        bugün yalnız kısmı ölçülür
      </LockedPanel>,
    )
    const k = container.querySelector('.dui-locked') as HTMLElement
    expect(k.dataset.size).toBe('card')
    expect(k.dataset.state).toBe('kilitli')
    expect(k.textContent).toContain('Deneme analizi')
    expect(k.textContent).toContain('Bu analiz için Örnek sütun gerekli')
    expect(within(k).getByText('TABLO.ALAN').tagName).toBe('CODE')
    expect(k.textContent).toContain('örnek, teyit edin')
    expect(within(k).getByText('Yol')).toBeTruthy()
  })
  it('satır: "Ad · bu analiz için X gerekli"; metrik: dar, kaynak satırı yok; kaynak yoksa uydurulmaz', () => {
    const { container } = sar(
      <>
        <LockedPanel size="row" title="Satır analizi" need="Satır sütunu" />
        <LockedPanel size="metric" title="Dar" need="Dar sütun" sources={[{ system: 'S', field: 'F' }]} action={<a href="#y">Git</a>} />
        <LockedPanel inline need="Eski satır içi" />
      </>,
    )
    const [satir, metrik, eski] = [...container.querySelectorAll<HTMLElement>('.dui-locked')] as [HTMLElement, HTMLElement, HTMLElement]
    expect(satir.dataset.size).toBe('row')
    expect(satir.textContent).toContain('Satır analizi · bu analiz için Satır sütunu gerekli')
    expect(satir.querySelector('.dui-locked__src')).toBeNull()
    expect(metrik.dataset.size).toBe('metric')
    expect(metrik.textContent).toContain('Dar sütun gerekli')
    expect(metrik.querySelector('.dui-locked__src')).toBeNull()
    expect(eski.dataset.size).toBe('row')
    expect(eski.textContent).toContain('Bu analiz için Eski satır içi gerekli')
  })
  it('katalog kilidi: ERP örnek adları katalogdan; yönetici → Veri yol haritası, izleyici → Veri kapsamı', async () => {
    mockServer((url) => (url.pathname === '/api/capabilities/katalog' ? ok(KATALOG) : undefined))
    const a = sar(<KatalogKilidi sutun="gercek_odeme_tarihi" need="gerçek ödeme tarihi sütunu">neden</KatalogKilidi>)
    await waitFor(() => expect(a.container.textContent).toContain('ORNEK.LOGO_ALAN'))
    expect(a.container.textContent).toContain('Mikro')
    expect(a.container.textContent).not.toContain('Canias')           // boş alan adı uydurulmaz
    expect(screen.getByRole('link', { name: /Veri yol haritası/ }).getAttribute('href')).toBe('/ayarlar/sistem/yol')
    a.unmount()
    sar(<KatalogKilidi sutun="gercek_odeme_tarihi" need="x sütunu" />, { ...ADMIN, role: 'viewer' } as Me)
    expect(screen.queryByRole('link', { name: /Veri yol haritası/ })).toBeNull()
    expect(screen.getByRole('link', { name: 'Nasıl içeri aktarılır' })).toBeTruthy()
  })
})

// ── M1/M2 ──────────────────────────────────────────────────────────────────────────────────────
const alim = (id: number, tarih: string, fiyat: number, over: Record<string, unknown> = {}) => ({
  kalem_id: id, order_id: id, order_no: `S-${id}`, tarih, fiyat, miktar: 10, tedarikci_id: 1, tedarikci: 'Deneme Ted', sinif: 'temiz', medyana_oran: null, ...over,
})
const degisim = (tarih: string, pct: number | null, over: Record<string, unknown> = {}) => ({
  tarih, fiyat: 3.2, ayni_gun: 1, durum: pct === null ? 'ilk_alim' : 'hesaplandi', neden: null, pct, ton: pct === null ? null : Math.abs(pct) <= 2 ? 'notr' : pct > 0 ? 'kotu' : 'iyi',
  onceki_fiyat: 3.1, onceki_tarih: '2026-01-01', icgoru_pct: pct, kalem_id: 1, ...over,
})
function seri(over: Record<string, unknown> = {}) {
  return {
    anahtar: '1|EUR|M2', firma_id: 1, firma: 'Deneme Firma', para_birimi: 'EUR', birim: 'M2', birim_bilinmiyor: false,
    ozet: { alim: 4, olcekte: 3, supheli: 1, belirsiz: 0, gun: 3, birimsiz_haric: 0, agirlikli_ort: 3.3, en_dusuk: { fiyat: 3.1, tarih: '2026-01-10', tedarikci: 'Deneme Ted' }, son: degisim('2026-07-21', 49.2) },
    grafik: true,
    alimlar: [alim(1, '2026-01-10', 3.1), alim(2, '2026-03-03', 3.2, { miktar: 40 }), alim(5, '2026-03-03', 3.3), alim(3, '2026-04-28', 32.5, { sinif: 'supheli', medyana_oran: 10.2 }), alim(4, '2026-07-21', 4.85)],
    gunler: [{ tarih: '2026-01-10', fiyat: 3.1, ayni_gun: 1, kalemler: [1] }, { tarih: '2026-03-03', fiyat: 3.22, ayni_gun: 2, kalemler: [2, 5] }, { tarih: '2026-07-21', fiyat: 4.85, ayni_gun: 1, kalemler: [4] }],
    degisim: [degisim('2026-01-10', null), degisim('2026-03-03', 2.0, { ayni_gun: 2 }), degisim('2026-07-21', 49.2)],
    aylik: [{ ay: '2026-01', fiyat: 3.1, alim: 1 }, { ay: '2026-02', fiyat: null, alim: 0 }, { ay: '2026-03', fiyat: 3.22, alim: 2 }],
    tedarikciler: [{ id: 1, ad: 'Deneme Ted', alim: 4 }],
    teklif: { durum: 'var', neden: null, noktalar: [{ kalem_id: 4, tarih: '2026-07-21', fiyat: 4.7, alim_fiyati: 4.85, pct: 3.19 }], nedenler: {} },
    ...over,
  }
}
const yanit = (seriler: unknown[]) => ({ urun: { id: 77, kod: 'U77', ad: 'Deneme ürün' }, seriler, para_birimleri: [], basis: { notr_esik_pct: 2, haric: { fiyatsiz: 0, tarihsiz: 0, birimsiz: 0 } } })

async function urun(body: unknown) {
  mockServer((url) => (url.pathname === '/api/products/77/fiyat-gecmisi' ? ok(body) : undefined))
  const r = sar(<UrunFiyatGecmisi id={77} />)
  await waitFor(() => expect(r.container.querySelector('[data-testid="urun-fiyat-gecmisi"], .dui-notice, .dui-empty-state')).not.toBeNull())
  return r
}

describe('M1/M2 ürün Fiyat geçmişi hâlleri', () => {
  it('dolu + şüpheli: ölçek dışı şerit ve uyarı; değişim çubukları, ±%2 sınır nötr, aynı gün notu; teklif cümlesi', async () => {
    const { container } = await urun(yanit([seri()]))
    expect(container.querySelector('.dui-tplot__outside')?.textContent).toContain('10× şüpheli')
    expect(container.textContent).toContain('1 alım ölçek dışı')
    expect(container.textContent).toContain('10,2 katı')
    const bars = container.querySelectorAll('.dui-dbars__bar')
    expect(bars.length).toBe(2)                                           // ilk alımın çubuğu yok
    expect(bars[0]?.classList.contains('dui-dbars__bar--notr')).toBe(true)   // +%2,0 tam sınır
    expect(bars[1]?.classList.contains('dui-dbars__bar--kotu')).toBe(true)
    expect(container.querySelector('.dui-dbars__cut')).not.toBeNull()       // +%49,2 ölçek kesik
    expect(screen.getByTestId('ayni-gun-notu').textContent).toContain('aynı gün 2 alım')
    expect(screen.getByTestId('teklif-cumle').textContent).toContain('+%3,2')
    expect(container.querySelectorAll('.dui-tplot__marker').length).toBe(1)
    expect(container.querySelectorAll('.dui-tplot__gap').length).toBe(1)    // boş ay taralı, köprü yok
    expect(container.textContent).not.toContain('NaN')
  })
  it('tek alım: grafik yok, cümle; değişim "veri yok"', async () => {
    const s = seri({ grafik: false, alimlar: [alim(1, '2026-03-12', 3.4)], gunler: [{ tarih: '2026-03-12', fiyat: 3.4, ayni_gun: 1, kalemler: [1] }], degisim: [degisim('2026-03-12', null)], aylik: [{ ay: '2026-03', fiyat: 3.4, alim: 1 }] })
    const { container } = await urun(yanit([s]))
    expect(screen.getByTestId('tek-alim')).toBeTruthy()
    expect(container.textContent).toContain('en az 2 alım gerekir')
    expect(container.querySelector('.dui-tplot')).toBeNull()
    expect(screen.getByTestId('degisim-yok')).toBeTruthy()
    expect(container.querySelector('.dui-dbars')).toBeNull()
  })
  it('çok para birimi: küçük çoklu (ayrı eksen), tek eksen yok', async () => {
    const tr = seri({ anahtar: '2|TL|', firma: 'Deneme İki', para_birimi: 'TL', birim: null, birim_bilinmiyor: true })
    const { container } = await urun(yanit([seri(), tr]))
    const kc = container.querySelectorAll('.dui-kucukcoklu__item')
    expect(kc.length).toBe(2)
    expect(kc[0]?.querySelectorAll('svg').length).toBe(1)
    expect(container.textContent).toContain('2 para birimi')
    expect(container.textContent).toContain('Kura çevrilmez, tek eksene konmaz')
  })
  it('birim bilinmiyor + birimsiz alım hariç; teklif yok ve kapsam dışı rozetleri', async () => {
    const s1 = seri({ birim: null, birim_bilinmiyor: true, teklif: { durum: 'teklif_yok', neden: 'yok', noktalar: [], nedenler: {} } })
    const r = await urun(yanit([s1]))
    expect(screen.getByTestId('birim-bilinmiyor')).toBeTruthy()
    expect(screen.getByTestId('teklif-katmani').textContent).toContain('teklif yok')
    expect(r.container.querySelector('.dui-tplot__marker')).toBeNull()
    r.unmount()
    const s2 = seri({ ozet: { ...seri().ozet, birimsiz_haric: 3 }, teklif: { durum: 'kapsam_disi', neden: 'veri yetkiniz teklif kayıtlarını kapsamıyor', noktalar: [], nedenler: {} } })
    const r2 = await urun(yanit([s2]))
    expect(r2.container.textContent).toContain('3 alımda birim boş')
    expect(screen.getByTestId('teklif-katmani').textContent).toContain('kapsam dışı')
    expect(screen.getByTestId('teklif-katmani').textContent).not.toContain('teklif yok')
  })
  it('fiyatlı alım yoksa "veri yok" kartı; parse bozuk girdide çökmez', async () => {
    const { container } = await urun(yanit([]))
    expect(container.textContent).toContain('Fiyatlı alım yok')
    expect(parseFiyatGecmisi(null)).toBeNull()
    expect(parseFiyatGecmisi({ seriler: [{ para_birimi: null }] })?.seriler).toEqual([])
  })
})

describe('DeltaBars', () => {
  it('değer yoksa çubuk çizilmez, nedeni yazılır (0 çizilmez)', () => {
    const { container } = sar(<DeltaBars bars={[{ key: 'a', label: '01.02', value: null, tone: 'notr', note: 'şüpheli' }]} neutral={2} formatTick={String} label="x" />)
    expect(container.querySelector('.dui-dbars__bar')).toBeNull()
    expect(container.textContent).toContain('şüpheli')
  })
})

// Tur 93: eksen yazıları üst üste biniyordu (7 çubuk, alt satırda uzun ad, çekmece ~840 px). Fixture UYDURMA.
describe('DeltaBars eksen yazıları çakışmaz (Tur 93)', () => {
  const UZUN = ['DENEME MATBAACILIK GIDA SAN. VE TİC.LTD.ŞTİ.', 'ÖRNEK AMBALAJ SANAYİ VE TİCARET ANONİM ŞİRKETİ', 'UYDURMA KİMYA LTD.']
  const tarih = (i: number) => `${String((i % 28) + 1).padStart(2, '0')}.${String((i % 12) + 1).padStart(2, '0')}.2026`
  const cubuklar = (n: number, sub: (i: number) => string | undefined = (i) => UZUN[i % UZUN.length]): DeltaBar[] =>
    Array.from({ length: n }, (_, i) => ({ key: `k${i}`, label: tarih(i), shortLabel: tarih(i).slice(0, 5), sub: sub(i), value: i % 2 ? 4 : -3, tone: 'notr' as const, valueText: i % 2 ? '+%4,0' : '−%3,0', title: `fiyat ${i}` }))
  /** yazıların [sol, sağ] aralıkları sırayla ve tuvalde: komşu arası ≥ 8 px */
  const ayrik = (kutular: [number, number][], genislik: number) => {
    kutular.forEach(([s, e], j) => {
      expect(s).toBeGreaterThanOrEqual(-0.01)
      expect(e).toBeLessThanOrEqual(genislik + 0.01)
      const once = kutular[j - 1]
      if (once) expect(s - once[1]).toBeGreaterThanOrEqual(8 - 0.01)
    })
  }
  const SOL = 54
  const SAG = 12
  const merkez = (n: number, w: number, i: number) => SOL + ((w - SOL - SAG) / n) * (i + 0.5)

  it.each([1, 2, 3, 5, 7, 8, 12, 20, 25, 40])('%i çubuk · telefon / çekmece genişliklerinde hiçbir etiket ve alt satır çakışmaz', (n) => {
    for (const w of [240, 330, 360, 412, 430, 600, 720, 840, 1200]) {
      const d = deltaDuzeni(cubuklar(n), w, SOL, SAG)
      ayrik(d.etiket.flatMap((e) => (e ? [[e.x - (e.metin.length * 7.2) / 2, e.x + (e.metin.length * 7.2) / 2] as [number, number]] : [])), w)
      ayrik(d.alt.flatMap((a, i) => (a ? [[merkez(n, w, i) - (a.length * 7.5) / 2, merkez(n, w, i) + (a.length * 7.5) / 2] as [number, number]] : [])), w)
      ayrik(d.deger.flatMap((p) => (p === null ? [] : [[p.x - (5 * 7.2) / 2, p.x + (5 * 7.2) / 2] as [number, number]])), w)
      expect(d.etiket[n - 1], `${n}/${w}: son çubuğun etiketi görünür`).not.toBeNull()
      // bilgi kaybolmaz: ekranda tam görünmeyen etiket / alt satır / değer ipucunda tam hâliyle
      cubuklar(n).forEach((b, i) => {
        if (d.etiket[i]?.metin !== b.label) expect(d.ipucu[i]).toContain(b.label)
        if (d.alt[i] !== b.sub) expect(d.ipucu[i]).toContain(b.sub)
        if (d.deger[i] === null) expect(d.ipucu[i]).toContain(b.valueText)
        expect(d.ipucu[i]).toContain(b.title)
      })
    }
  })

  // Ekran ölçümü (Tur 93): kesik eksi çubuğun değeri tarihin üstüne biniyordu; değersiz çubukların notları (69 çubuk /
  // 28 not) aynı yükseklikte üst üste yığılıyor, y ekseni yazısına da giriyordu.
  it.each([20, 69])('%i çubuk, notlu + kesik eksi: değer ↔ tarih, not ↔ not / değer, not ↔ y ekseni çakışmaz', (n) => {
    const DIKEY = { yukseklik: 230, ust: 22, alt: 40, clip: 20 }
    const karisik: DeltaBar[] = Array.from({ length: n }, (_, i) =>
      i % 5 === 1 || i % 5 === 3
        ? { key: `k${i}`, label: tarih(i), value: null, tone: 'notr' as const, note: i % 2 ? 'veri yok' : 'farklı pb', title: `neden ${i}` }
        : { key: `k${i}`, label: tarih(i), value: i % 3 ? -83.7 : -19, tone: 'iyi' as const, valueText: i % 3 ? '−%83,7' : '−%19,0', title: `fiyat ${i}` },
    )
    for (const w of [240, 360, 412, 600, 840, 1200]) {
      const d = deltaDuzeni(karisik, w, SOL, SAG, DIKEY)
      // x etiketi bandı: taban 208 (yükseklik − 22), yazı ~[198, 211]; değer yazısı ~[y − 10, y + 3] bu banda girmez
      for (const p of d.deger) if (p) expect(p.y + 3, `${n}/${w}`).toBeLessThan(230 - 22 - 10)
      // çubuk üstü şerit (değer + not) tek sırada ayrık ve y ekseni alanının (SOL) sağında
      const serit = karisik.flatMap((b, i) => {
        const p = d.deger[i] ?? d.not[i]
        const g = b.value === null ? (b.note ?? '').length * 7.5 : (b.valueText ?? '').length * 7.2
        return p ? [[p.x - g / 2, p.x + g / 2] as [number, number]] : []
      })
      expect(serit.length).toBeGreaterThan(0)
      for (const [s] of serit) expect(s).toBeGreaterThanOrEqual(SOL - 0.01)
      ayrik(serit, w)
      karisik.forEach((b, i) => {
        if (b.note && d.not[i] === null) expect(d.ipucu[i]).toContain(b.note)
        if (b.valueText && d.deger[i] === null) expect(d.ipucu[i]).toContain(b.valueText)
      })
    }
    expect(deltaDuzeni(karisik, 840, SOL, SAG, DIKEY).not.filter(Boolean).length).toBeLessThan(karisik.filter((b) => b.note).length)
  })

  // Ekran ölçümü (Tur 93): sağ kenardaki "±%2 nötr" yazısı son çubuğun değerine ("−%23,8") biniyordu.
  it.each([1, 3, 7, 20, 69])('%i çubuk: nötr bant yazısı hiçbir değer / not yazısına binmez; çakışmasızsa sağ kenarda', (n) => {
    const DIKEY = { yukseklik: 230, ust: 22, alt: 40, clip: 20, neutral: 2, neutralLabel: '±%2 nötr' }
    const kar: DeltaBar[] = Array.from({ length: n }, (_, i) =>
      i % 4 === 2
        ? { key: `k${i}`, label: tarih(i), value: null, tone: 'notr' as const, note: 'veri yok' }
        : { key: `k${i}`, label: tarih(i), value: i % 2 ? 4.1 : -23.8, tone: 'notr' as const, valueText: i % 2 ? '+%4,1' : '−%23,8' },
    )
    kar[n - 1] = { key: 'son', label: tarih(n - 1), value: -23.8, tone: 'iyi', valueText: '−%23,8' }
    for (const w of [240, 360, 412, 600, 840, 1200]) {
      const d = deltaDuzeni(kar, w, SOL, SAG, DIKEY)
      const nt = d.notr
      if (!nt) continue // yazılmadıysa metin nötr bandın ipucunda (çizim testinde sınanır)
      const g = 8 * 7.5
      const s = nt.anchor === 'end' ? nt.x - g : nt.x
      expect(s).toBeGreaterThanOrEqual(SOL)
      kar.forEach((b, i) => {
        const p = d.deger[i] ?? d.not[i]
        if (!p) return
        const pg = b.value === null ? (b.note ?? '').length * 7.5 : (b.valueText ?? '').length * 7.2
        const yatay = s < p.x + pg / 2 && p.x - pg / 2 < s + g
        const dikey = nt.y - 10 < p.y + 3 && p.y - 10 < nt.y + 3
        expect(yatay && dikey, `${n}/${w}: nötr yazısı ↔ çubuk ${i} yazısı`).toBe(false)
      })
      // ekran ölçümü: yazı son çubuğun altında kalıyordu — hiçbir çubuk dikdörtgenine binmez
      d.cubuk.forEach((c, i) => {
        if (!c) return
        expect(s < c.e && c.s < s + g && nt.y - 10 < c.alt && c.ust < nt.y + 3, `${n}/${w}: nötr yazısı ↔ çubuk ${i}`).toBe(false)
      })
    }
    // yalnız artı çubuklar: bandın altı boş → her genişlikte yazı bir yere yerleşir, yine çubuğa binmeden
    const arti: DeltaBar[] = Array.from({ length: Math.min(n, 7) }, (_, i) => ({ key: `a${i}`, label: tarih(i), value: 4 + i, tone: 'kotu' as const, valueText: `+%${4 + i},0` }))
    for (const w of [360, 412, 840]) {
      const d = deltaDuzeni(arti, w, SOL, SAG, DIKEY)
      const nt = d.notr
      expect(nt, `${n}/${w}`).not.toBeNull()
      if (!nt) continue
      const s = nt.anchor === 'end' ? nt.x - 60 : nt.x
      for (const c of d.cubuk) if (c) expect(s < c.e && c.s < s + 60 && nt.y - 10 < c.alt && c.ust < nt.y + 3).toBe(false)
    }
    // çubuk üstü yazı nötr yazısının yanında değilken sağ kenarda kalır
    const sade = deltaDuzeni([{ key: 'a', label: tarih(0), value: 5, tone: 'notr', valueText: '+%5,0' }], 840, SOL, SAG, DIKEY)
    expect(sade.notr?.anchor).toBe('end')
  })

  it('çizim: nötr yazısı yerinden alınsa da bandın ipucunda durur', () => {
    const { container } = sar(<DeltaBars bars={[{ key: 'a', label: '01.02.2026', value: -23.8, tone: 'iyi', valueText: '−%23,8' }]} neutral={2} neutralLabel="±%2 nötr" clip={20} formatTick={(v) => `%${v}`} label="x" width={360} />)
    expect(container.querySelector('.dui-dbars__neutral title')?.textContent).toBe('±%2 nötr')
  })

  it('7 çubuk, 840 px: uzun alt satır kısaltılır ("…"), tam ad ipucunda; tarihler tam biçimde kalır', () => {
    const d = deltaDuzeni(cubuklar(7), 840, SOL, SAG)
    expect(d.etiket.every((e) => e !== null && /^\d\d\.\d\d\.2026$/.test(e.metin))).toBe(true)
    expect(d.alt.every((a) => a === null || a.endsWith('…') || UZUN.includes(a))).toBe(true)
    expect(d.alt[0]).toMatch(/…$/)
    expect(d.ipucu[0]).toContain(UZUN[0])
  })

  it('dar yerde tarih kısa biçime (gg.aa) iner, yine sığmazsa seyreltilir', () => {
    const d = deltaDuzeni(cubuklar(7), 412, SOL, SAG)
    expect(d.etiket.every((e) => e !== null && /^\d\d\.\d\d$/.test(e.metin))).toBe(true)
    const cok = deltaDuzeni(cubuklar(40), 360, SOL, SAG)
    expect(cok.etiket.filter((e) => e !== null).length).toBeLessThan(40)
  })

  it('alt satır tüm çubuklarda aynıysa çizilmez, ipucunda kalır', () => {
    const d = deltaDuzeni(cubuklar(5, () => UZUN[0]), 840, SOL, SAG)
    expect(d.alt.every((a) => a === null)).toBe(true)
    expect(d.ipucu.every((t) => t.includes(UZUN[0] as string))).toBe(true)
  })

  it('çizim: 20 çubuk · 360 px — x etiketi seyrek, alt satırda tam uzun ad yok, gizlenen tarih çubuğun ipucunda', () => {
    const { container } = sar(<DeltaBars bars={cubuklar(20)} neutral={2} clip={20} formatTick={(v) => `%${v}`} label="x" width={360} />)
    expect(container.querySelector('svg')?.getAttribute('viewBox')).toBe('0 0 360 230')
    const x = container.querySelectorAll('.dui-plot__tick--x')
    expect(x.length).toBeGreaterThan(0)
    expect(x.length).toBeLessThan(20)
    for (const s of Array.from(container.querySelectorAll('.dui-dbars__sub'))) expect(UZUN.some((u) => s.firstChild?.textContent === u)).toBe(false)
    const ilk = container.querySelector('.dui-dbars__bar rect title')
    expect(ilk?.textContent).toContain(tarih(0))
    expect(ilk?.textContent).toContain(UZUN[0])
  })
})

// ── M7 kalem Fiyat sekmesi ─────────────────────────────────────────────────────────────────────
const ICGORU_KALEM = {
  items: [{ key: 'onceki_alim', tone: 'kotu', sentence: 'x', value: 6.8, unit: '%', impact_try: 1234.5, impact_label: 'fazla ödeme', ratio: null, basis: { text: 'b', records: 2 }, coverage: null, status: 'hesaplandi', reason: null, column: null, action: null }],
  basis: { entity: 'kalem', order_id: 123, donem: { metin: '' }, counts: {} },
}
const DAGILIM = {
  kalem_id: 901, para_birimi: 'TL', birim: null, fiyat: 312, durum: 'hesaplandi', neden: null,
  noktalar: [280, 290, 295, 297, 300, 305, 312, 322].map((f, i) => ({ kalem_id: i === 6 ? 901 : 800 + i, fiyat: f, tarih: '2026-04-08', firma: 'Deneme Firma', tedarikci: 'Deneme Ted', bu: i === 6, anomali: false })),
  diger_para_birimleri: [{ para_birimi: 'USD', alim: 2 }],
  basis: { alim: 9, olcekte: 8, supheli: 1, belirsiz: 0 },
  medyan: 298.5, q1: 293.75, q3: 306.75, en_dusuk: 280, en_yuksek: 322, sira: 7, n: 8, medyana_gore_pct: 4.52, ton: 'kotu', ust_yuzde: 25, anomali: false, daha_pahali: 1,
  en_pahali: { fiyat: 322, tarih: '2026-07-02', tedarikci: 'Deneme Ted' },
}
function kalemHandler(dagilim: unknown) {
  return (url: URL): Res | undefined => {
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/icgoru/kalem/901':
        return ok(ICGORU_KALEM)
      case '/api/icgoru/kalem/901/fiyat-dagilimi':
        return ok(dagilim)
      case '/api/orders/123':
        return ok({ order: { id: 123, order_no: 'S-DENEME', company_id: 3, currency: 'TRY' }, items: [{ id: 901, product_id: 77, product_name: 'Deneme ürün', unit_price: 312 }] })
      default:
        return undefined
    }
  }
}

describe('M7 kalem Fiyat sekmesi', () => {
  it('dağılım şeridi, bu kalem vurgulu, sıra, medyana göre, diğer para birimi ayrı', async () => {
    mockServer(kalemHandler(DAGILIM))
    renderApp('/ozet?cekmece=kalem:901:fiyat')
    await waitFor(() => expect(screen.getByTestId('dagilim-cumle')).toBeTruthy())
    expect(screen.getByTestId('dagilim-cumle').textContent).toContain('%4,5')
    expect(screen.getByTestId('dagilim-cumle').textContent).toContain('üstünde')
    expect(document.querySelector('.dui-dstrip__strong--kotu')).not.toBeNull()
    expect(document.querySelectorAll('.dui-dstrip__dot').length).toBe(7)
    expect(document.body.textContent).toContain('7. / 8')   // T36B: eski kalem Fiyat bağlantısı Özet'e düşer (dağılım ana görsel)
    expect(screen.getByTestId('diger-pb').textContent).toContain('2 alım USD')
    expect(document.body.textContent).toContain('+%6,8')                       // içgörü satırının HAM yüzdesi (TRY etkisi değil), yeniden hesap yok
  })
  it('tek alım: dağılım çizilmez', async () => {
    mockServer(kalemHandler({ ...DAGILIM, durum: 'tek_alim', neden: 'x', noktalar: [], medyan: null, sira: null, n: null, diger_para_birimleri: [] }))
    renderApp('/ozet?cekmece=kalem:901:fiyat')
    await waitFor(() => expect(screen.getByTestId('dagilim-yok')).toBeTruthy())
    expect(document.querySelector('.dui-dstrip')).toBeNull()
    expect(document.body.textContent).toContain('karşılaştırılacak alım yok')
  })
  // Denetim düzeltmesi (KAPI Tur 7): ton sunucudan (tek bant); ucuz anomali kırmızı DEĞİL; medyana eşit "üstünde" denmez
  it('medyanın altındaki anomali (ucuz): vurgu "iyi", kırmızı değil', async () => {
    mockServer(kalemHandler({ ...DAGILIM, fiyat: 60, medyana_gore_pct: -80, ton: 'iyi', anomali: true, sira: 1, ust_yuzde: 100 }))
    renderApp('/ozet?cekmece=kalem:901:fiyat')
    await waitFor(() => expect(screen.getByTestId('dagilim-cumle')).toBeTruthy())
    expect(document.querySelector('.dui-dstrip__strong--iyi')).not.toBeNull()
    expect(document.querySelector('.dui-dstrip__strong--kotu')).toBeNull()
    expect(screen.getByTestId('dagilim-cumle').textContent).toContain('%80,0')
    expect(screen.getByTestId('dagilim-cumle').textContent).toContain('altında')
  })
  it('medyana eşit: "medyanla aynı", "%0 üstünde" değil; nötr', async () => {
    mockServer(kalemHandler({ ...DAGILIM, fiyat: 298.5, medyana_gore_pct: 0, ton: 'notr' }))
    renderApp('/ozet?cekmece=kalem:901:fiyat')
    await waitFor(() => expect(screen.getByTestId('dagilim-cumle')).toBeTruthy())
    const c = screen.getByTestId('dagilim-cumle').textContent ?? ''
    expect(c).toContain('Bu kalem medyanla aynı')
    expect(c).not.toContain('üstünde')
    expect(c).not.toContain('altında')
    expect(document.querySelector('.dui-dstrip__strong--notr')).not.toBeNull()
  })
})
