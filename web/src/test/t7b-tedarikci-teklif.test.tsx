import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { createQueryClient } from '../api/query'
import { MeContext } from '../auth/MeContext'
import type { Me } from '../auth/session'
import { TedarikciTeklifSekmesi, TedarikciZenginlik, harcamaBasligi, harcamaKapsami, parseTedarikciTeklifleri } from '../drawer/TedarikciCekmece'
import { last12Months } from '../pages/satinalma/veri'
import { ADMIN, mockServer } from './harness'

/**
 * Tur 7 t7b — tedarikçi çekmecesi Teklifler sekmesi (M3), fiyat endeksi (M4), Özet zenginlik blokları (M5).
 * Fixture UYDURMA (gerçek firma/ürün adı yok). Hesap sunucuda; burada okuma/çizim ve dürüst hâller sınanır.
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

const satir = (o: Record<string, unknown>) => ({
  key: 'k1', tarih: '2025-03-04', product_name: 'Deneme Vida M8', product_code: 'URN-1', fiyat: 10, para_birimi: 'TRY',
  kazanan_fiyat: 9, kazanan_para_birimi: 'TRY', fark_pct: 11.11, fark_neden: null, rakip: 2, sira: 2, sonuc: 'elendi',
  sonuc_adi: 'Elendi', sonuc_neden_metni: 'sipariş başka tedarikçiye verildi', elenme_nedeni: 'bilinmiyor', ...o,
})
const TEKLIFLER = {
  supplier_id: 7, total: 3, page: 1, page_size: 500,
  data: [
    satir({ key: 'a' }),
    satir({ key: 'b', product_name: 'Deneme Somun', fark_pct: null, fark_neden: 'para_birimi_farkli', sira: null, sonuc: 'belirsiz', sonuc_adi: 'Belirsiz', elenme_nedeni: null }),
    satir({ key: 'c', product_name: 'Deneme Pul', sonuc: 'kazandi', sonuc_adi: 'Kazandı', fark_pct: 0, sira: 1, elenme_nedeni: null }),
  ],
  sayac: { tumu: 6, kazandi: 2, elendi: 2, bolundu: 0, baglanamadi: 1, belirsiz: 1 },
  ozet: { kazanim: { tumu: 6, kazandi: 2, elendi: 2, bolundu: 0, baglanamadi: 1, belirsiz: 1, payda: 4, sonucu_bilinmeyen: 2, oran_pct: 50 } },
  kimlik: { vkn_var: false, kismi: true, fiyatla_kazanilan: 1, kimlik_belirsiz: 1, kilit: { anahtar: 'teklif_vkn_no', sutun: 'Tekliflerde VKN + teklif no' } },
  elenme_nedeni: { neden: 'bilinmiyor' },
  basis: { oran_kurali: 'kazanma oranı = …' },
}
const ENDEKS_YETERSIZ = {
  aylar: ['2025-01', '2025-02'], etiketler: ['Oca 25', 'Şub 25'],
  tedarikci: { durum: 'yetersiz', degerler: [100, null], en_cok_cift: 1 }, grup: { durum: 'yetersiz', degerler: [100, null] },
  basis: { min_cift: 3 },
}

function sunucu(teklif: unknown, endeks: unknown = ENDEKS_YETERSIZ, zenginlik?: unknown) {
  return mockServer((url) => {
    if (url.pathname === '/api/suppliers/7/teklifler') return ok(teklif)
    if (url.pathname === '/api/suppliers/7/fiyat-endeksi') return ok(endeks)
    if (url.pathname === '/api/suppliers/7/zenginlik' && zenginlik) return ok(zenginlik)
    return undefined
  })
}

afterEach(() => vi.unstubAllGlobals())

describe('Teklifler sekmesi (M3)', () => {
  it('oran ve sayaç: kazanma oranı, sonucu bilinmeyen N grup, süzgeçte beş sonuç sayılı', async () => {
    sunucu(TEKLIFLER)
    sar(<TedarikciTeklifSekmesi id={7} />)
    const oz = await screen.findByTestId('teklif-ozet')
    expect(oz.textContent).toMatch(/Kazanma oranı%50/)
    expect(oz.textContent).toContain('2 / 4 grup')
    expect(oz.textContent).toContain('Sonucu bilinmeyen2 grup')
    const seg = screen.getByRole('radiogroup', { name: 'Sonuç süzgeci' })
    const adlar = within(seg).getAllByRole('radio').map((b) => b.textContent)
    expect(adlar).toEqual(['Tümü 6', 'Kazandı 2', 'Elendi 2', 'Bölündü 0', 'Siparişe bağlanamadı 1', 'Belirsiz 1'])
  })
  it('null fark ve sıra "—" (0 değil); Elendi satırı "neden: bilinmiyor"; kimlik kısmi uyarısı', async () => {
    sunucu(TEKLIFLER)
    const { container } = sar(<TedarikciTeklifSekmesi id={7} />)
    await screen.findByText('Deneme Somun')
    const somun = screen.getByText('Deneme Somun').closest('[role="row"]') as HTMLElement
    expect(somun).toBeTruthy()
    const tireler = within(somun).getAllByText('—')
    expect(tireler.length).toBeGreaterThanOrEqual(2)
    expect(tireler.some((t) => t.getAttribute('title')?.includes('farklı para birimi'))).toBe(true)
    expect(somun.textContent).not.toContain('neden:')
    const vida = screen.getByText('Deneme Vida M8').closest('[role="row"]') as HTMLElement
    expect(vida.textContent).toContain('Elendi · neden: bilinmiyor')
    expect(container.textContent).toContain('Tedarikçi kimliği kısmi')
    expect(container.textContent).toContain('Tekliflerde VKN + teklif no')
  })
  it('sonuç süzgeci sunucuya sonuc parametresiyle gider', async () => {
    const { calls } = sunucu(TEKLIFLER)
    sar(<TedarikciTeklifSekmesi id={7} />)
    fireEvent.click(await screen.findByRole('radio', { name: 'Elendi 2' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/api/suppliers/7/teklifler' && c.search.includes('sonuc=elendi'))).toBe(true))
  })
  it('boş liste: "Bu tedarikçiden teklif yok"; oran çizilmez', async () => {
    sunucu({ ...TEKLIFLER, total: 0, data: [], sayac: { tumu: 0, kazandi: 0, elendi: 0, bolundu: 0, baglanamadi: 0, belirsiz: 0 }, kimlik: { kismi: false } })
    const { container } = sar(<TedarikciTeklifSekmesi id={7} />)
    await screen.findByText('Bu tedarikçiden teklif yok')
    expect(container.querySelector('[data-testid="teklif-ozet"]')).toBeNull()
  })
  it('kapsam dışı: VeriYetkisiKapsamDisi; "teklif yok" / sayaç yazılmaz', async () => {
    sunucu({ supplier_id: 7, total: null, data: [], sayac: null, ozet: null, kimlik: null, kapsam_disi: { neden: 'sütun kuralı' } })
    const me = { ...ADMIN, kapsamDisi: ['teklif'], veriYetkisi: [{ label: 'Firma' }] } as unknown as Me
    const { container } = sar(<TedarikciTeklifSekmesi id={7} />, me)
    await waitFor(() => expect(container.textContent).toMatch(/kapsamıyor/))
    expect(container.textContent).not.toContain('Bu tedarikçiden teklif yok')
    expect(container.querySelector('[data-testid="teklif-ozet"]')).toBeNull()
  })
  it('fiyat endeksi yetersiz: tek cümle, grafik yok; hesaplandı: çizgi grafik', async () => {
    sunucu(TEKLIFLER)
    const a = sar(<TedarikciTeklifSekmesi id={7} />)
    const c = await screen.findByTestId('endeks-yetersiz')
    expect(c.textContent).toContain('en az 3 ürün çifti')
    expect(a.container.querySelector('svg.dui-line')).toBeNull()
    a.unmount()
    vi.unstubAllGlobals()
    sunucu(TEKLIFLER, {
      etiketler: ['Oca', 'Şub', 'Mar'],
      tedarikci: { durum: 'hesaplandi', degerler: [100, null, 104], degisim_pct: 4, hesaplanan_ay: 1 },
      grup: { durum: 'hesaplandi', degerler: [100, 101, 102], degisim_pct: 2, hesaplanan_ay: 2 },
    })
    const b = sar(<TedarikciTeklifSekmesi id={7} />)
    await screen.findByTestId('endeks-ozet')
    expect(b.container.querySelector('svg.dui-line')).toBeTruthy()
    expect(screen.getByTestId('endeks-ozet').textContent).toContain('+%4')
  })
  it('ayrıştırıcı: kapsam_disi yoksa false, sayac null kalır (0 uydurulmaz)', () => {
    const d = parseTedarikciTeklifleri({ data: [], sayac: null })
    expect(d?.kapsamDisi).toBe(false)
    expect(d?.sayac).toBeNull()
    expect(d?.oranPct).toBeNull()
  })
})

describe('Zenginlik blokları (M5, Özet)', () => {
  it('durum ≠ hesaplandı: sayı çizilmez — hesaplanamaz "veri yok", kilitli LockedPanel, kapsam dışı ibare', async () => {
    sunucu(TEKLIFLER, ENDEKS_YETERSIZ, {
      elenme_farki: { durum: 'hesaplanamaz', neden: 'elenen grupta fark hesaplanmadı', medyan_pct: 7.5, hesaplanan: 0, kovalar: [{ aralik: '≤ %2', grup: 9 }] },
      sadakat: { durum: 'kapsam_disi', kapsam_disi: { neden: 'x' }, olculen: null },
      kardes: { durum: 'hesaplanamaz', neden: 'aynı ürünü en az 2 firma bu tedarikçiden almadı', anahtar: 0 },
      cuzdan_payi: { durum: 'kilitli', anahtar: 'kategori', kategorisiz_kalem: 12, neden: 'tedarikçinin kalemlerinde kategori yok' },
    })
    const { container } = sar(<TedarikciZenginlik id={7} />)
    await screen.findByTestId('zenginlik')
    const t = container.textContent ?? ''
    expect(t).not.toMatch(/7,5|%7|\b9\b|\b12\b/)
    expect(t).toContain('veri yok — elenen grupta fark hesaplanmadı')
    expect(t).toContain('Kapsam dışı: veri yetkiniz teklif kayıtlarını kapsamıyor')
    const kilit = container.querySelector('.dui-locked') as HTMLElement
    expect(kilit.textContent).toContain('Cüzdan payı')
    expect(kilit.textContent).toContain('kategori sütunu')
    expect(container.querySelector('[data-state="hesaplandi"]')).toBeNull()
  })
  it('hesaplandı: blok sayı çizer', async () => {
    sunucu(TEKLIFLER, ENDEKS_YETERSIZ, {
      elenme_farki: { durum: 'hesaplandi', medyan_pct: 7.5, hesaplanan: 3, elenen_grup: 4, kazanandan_ucuz: 0, kovalar: [{ aralik: '%5–10', grup: 3 }] },
      sadakat: { durum: 'hesaplanamaz', neden: 'kimlikle kazanılan grup yok' },
      kardes: { durum: 'hesaplanamaz' },
      cuzdan_payi: { durum: 'hesaplandi', satirlar: [{ grup_id: 1, grup: 'Grup A', pay_pct: 40, harcama_try: 1000, alternatif_tedarikci: 2 }] },
    })
    const { container } = sar(<TedarikciZenginlik id={7} />)
    await screen.findByTestId('zenginlik')
    expect(container.textContent).toContain('Medyan +%7,5')
    expect(container.textContent).toContain('3 / 4 elenen grupta')
    expect(container.textContent).toContain('Grup A')
    expect(container.querySelectorAll('[data-state="hesaplandi"]').length).toBe(2)
  })
})

describe('T12B tedarikçi çekmecesi aylık harcama: başlık gerçek kapsamı söyler (sabit "12 ay" yok)', () => {
  const aylar = last12Months('2026-09-28') // 2025-10 … 2026-09
  it('veri 7 ay (Oca–Tem 2026) → "7 ay veri", dönem veriden', () => {
    const k = harcamaKapsami(aylar, { min: '2026-01-02', max: '2026-07-23' })
    expect(k).toEqual({ pencere: 12, ay: 7, ilk: '2026-01', son: '2026-07' })
    const h = harcamaBasligi(k)
    expect(h.title).toBe('Aylık harcama · 7 ay veri (Oca 2026 – Tem 2026)')
    expect(h.title).not.toMatch(/12 ay/)
    expect(h.label).toBe('7 ay aylık harcama, Oca 2026 – Tem 2026')
  })
  it('pencere tam doluysa "12 ay harcama"; veri pencere dışında → "veri yok"; dönem bilinmiyorsa uydurmaz', () => {
    expect(harcamaBasligi(harcamaKapsami(aylar, { min: '2024-01-01', max: '2026-12-31' })).title).toBe('12 ay harcama (Eki 2025 – Eyl 2026)')
    expect(harcamaBasligi(harcamaKapsami(aylar, { min: '2023-01-01', max: '2024-05-01' })).title).toBe('Aylık harcama · son 12 ayda veri yok')
    expect(harcamaKapsami(aylar, { min: null, max: '2026-07-01' })).toBeNull()
    expect(harcamaBasligi(null).title).toBe('Aylık harcama')
  })
})
