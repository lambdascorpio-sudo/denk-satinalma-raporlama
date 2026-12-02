/**
 * Tur 48-U — Açık siparişler › Gelmesi gereken alt sekmeleri (karar: "ileriye dönük gelmiyor, az geldi"): Yaklaşan (N gün,
 * varsayılan — adres/istek eskisi gibi alt'sız) · Tümü · Termin yok; sayılar sunucu özetinden; seçim liste + katalog + Excel
 * isteğine `alt` taşır. Tanım satırının başında veri tarihi ibaresi (termin hesapları bugüne değil veri tarihine göre).
 * Fixture UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, menudenAl, mockServer, renderApp, type Handler } from './harness'

/** Mesaj 40 (Tur 52 P1): dört kuyruk sayılı SEKME (eskiden KPI sayacı `kpi-acik-*`) — kimlik `acik-tab-<kuyruk>`. */
const kuyrukSekmesi = (k: string) => document.getElementById(`acik-tab-${k}`) as HTMLElement

const loc = () => screen.getByTestId('location').textContent ?? ''
const g = (durum: string, sayi: number | null, ek: Record<string, unknown> = {}) => ({ durum, sayi, tutar_try: 1000, tedarikci: 2, ...ek })
const OZET = (gelecekAlt: Record<string, unknown>) => ({
  reference_date: '2026-10-03', tanim: 'x', tolerans_pct: 20, yaklasan_gun: 14,
  acik: { toplam_kalem: 3000, acik_kalem: 2874, hic_gelmedi: 2000, eksik: 874, onay_yok: 0, termin_bos: 14 },
  kuyruklar: {
    gelecek: { ...g('hesaplandi', 286), alt: gelecekAlt, varsayilan_alt: 'yaklasan' },
    gecikmis: g('hesaplandi', 2574),
    fatura: { durum: 'hesaplandi', sayi: 5, fazla_try: 10, eksik_try: 5, alt: { fiyat: { sayi: 1 }, miktar: { sayi: 2 }, faturasiz: { sayi: 1 }, fiyatsiz: { sayi: 1 } } },
    baglanti: { durum: 'hesaplandi', sayi: 0, acik_kural: 0, kapali_kural: 0, kurallar: {} },
  },
})
const SATIR = {
  item_id: 1, order_id: 1, order_no: 'PO001-26-1', supplier_id: 7, supplier_name: 'Uyd Berk', product_name: 'Uyd Bobin', quantity: 10,
  received_qty: 0, kalan: 10, unit: 'KG', tutar_try: 1000, promised_date: '2026-12-02', gecikme_gun: -60, buyer: 'EKAYA',
}
const LISTE = { durum: 'hesaplandi', toplam: 1, tutar_try: 1000, satirlar: [SATIR], gruplar: [], dayanak: {} }

function handler(ozet: unknown): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/acik-siparisler/':
        return { status: 200, body: ozet }
      case '/api/acik-siparisler/liste':
        return { status: 200, body: LISTE }
    }
    return happyHandler(url, init)
  }
}
const ALT = { yaklasan: g('hesaplandi', 286), tumu: g('hesaplandi', 300), termin_yok: g('hesaplandi', 14) }

describe('Tur 48-U — Gelmesi gereken alt sekmeleri', () => {
  it('üç alt sekme sayılarıyla; varsayılan Yaklaşan (istekte alt yok); Tümü seçilince liste · katalog · Excel alt=tumu ister', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(handler(OZET(ALT)))
    renderApp('/acik-siparisler?benim=0')
    const satir = await screen.findByTestId('acik-alt-satiri')
    const grup = within(satir).getByRole('tablist', { name: 'Gelmesi gereken' })
    await waitFor(() => expect(grup).toHaveTextContent('Yaklaşan (14 gün) 286'))
    expect(grup).toHaveTextContent('Tümü 300')
    expect(grup).toHaveTextContent('Termin yok 14')
    expect(within(grup).getByRole('tab', { name: /Yaklaşan/ })).toHaveAttribute('aria-selected', 'true')
    await waitFor(() => expect(calls.some((c) => c.path === '/api/acik-siparisler/liste')).toBe(true))
    for (const c of calls.filter((c) => c.path === '/api/acik-siparisler/liste')) expect(new URLSearchParams(c.search).has('alt')).toBe(false)
    expect(kuyrukSekmesi('gelecek')).toHaveTextContent('286')     // sayaç = varsayılan (Yaklaşan)

    await user.click(within(grup).getByRole('tab', { name: /Tümü/ }))
    await waitFor(() => expect(loc()).toContain('alt=tumu'))
    await waitFor(() =>
      expect(calls.some((c) => c.path === '/api/acik-siparisler/liste' && new URLSearchParams(c.search).get('alt') === 'tumu')).toBe(true),
    )
    await waitFor(() =>
      expect(calls.some((c) => c.path === '/api/acik-siparisler/tablo/sutunlar' && new URLSearchParams(c.search).get('alt') === 'tumu')).toBe(true),
    )
    const excel = await waitFor(() => menudenAl('acik-excel'))
    await waitFor(() => expect(new URL(excel.getAttribute('data-url') ?? '', 'http://x').searchParams.get('alt')).toBe('tumu'))
  })

  it('tanım satırı veri tarihiyle başlar: termin hesapları bugüne değil veri tarihine göre', async () => {
    mockServer(handler(OZET(ALT)))
    renderApp('/acik-siparisler?benim=0')
    // Tur 63-B: görünür yalnız kısa "veri tarihi: …"; "termin hesapları bu tarihe göre" (i) içinde
    const v = await screen.findByTestId('acik-veri-tarihi')
    expect(v.textContent).toBe('veri tarihi: 03.10.2026')
    await userEvent.setup().click(within(screen.getByTestId('acik-tanim')).getByRole('button', { name: 'Açık kalem: tanım' }))
    expect(await screen.findByTestId('acik-tanim-bilgi')).toHaveTextContent('veri tarihi: 03.10.2026 — termin hesapları bu tarihe göre')
  })

  it('termin kilidinde Yaklaşan/Tümü neden yazar (0 değil); Termin yok sayısı görünür', async () => {
    const kilit = { yaklasan: g('kilitli', null, { neden: 'termin yok' }), tumu: g('kilitli', null, { neden: 'termin yok' }), termin_yok: g('hesaplandi', 9) }
    mockServer(handler(OZET(kilit)))
    renderApp('/acik-siparisler?benim=0&alt=termin_yok')
    const grup = within(await screen.findByTestId('acik-alt-satiri')).getByRole('tablist', { name: 'Gelmesi gereken' })
    await waitFor(() => expect(grup).toHaveTextContent('Termin yok 9'))
    expect(grup).toHaveTextContent('Tümü termin yok')
    expect(grup).not.toHaveTextContent('Tümü 0')
    expect(within(grup).getByRole('tab', { name: /Termin yok/ })).toHaveAttribute('aria-selected', 'true')
  })
})
