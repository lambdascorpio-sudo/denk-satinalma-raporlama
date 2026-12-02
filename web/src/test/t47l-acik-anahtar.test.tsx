/**
 * Tur 47-L — Açık siparişler kendi ekran anahtarıyla (`acik_siparisler`; karar 2026-10-12: "bazı izleyicilere
 * gözükmemesini istiyorum"). Kapalı profilde: menüde yok, adres "Bu ekran profilinize açık değil", Siparişler › Gecikmiş
 * kartı bağlantı DEĞİL (ölü bağlantı yok), eski `?sekme=gecikmis` adresi yönlenmez. Siparişler ↔ Açık siparişler bağımsız.
 * Fixture UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import { mockServer, renderApp, type Handler } from './harness'
import { YOL_EKRAN, yolAcik } from '../auth/yetki'
import type { Me } from '../auth/session'

const loc = () => screen.getByTestId('location').textContent ?? ''

function me(ekranlar: string[]) {
  return {
    id: 7, username: 'izleyici', role: 'viewer', must_change_password: false,
    profil: { id: 9, ad: 'Uyd izleyici', tur: 'normal', yonetici: false },
    ekranlar, ozel_anahtarlar: ['export.excel'], kapsam_kisitli: false, kapsam_surumu: 'l47', onizleme: null,
  }
}

const OZET = { durum: 'hesaplandi', kuyruklar: {}, tanim: '', baglanti: { kurallar: {} } }

function sunucu(body: unknown): Handler {
  return (url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body }
      case '/api/acik-siparisler/':
        return { status: 200, body: OZET }
      case '/api/acik-siparisler/liste':
        return { status: 200, body: { durum: 'hesaplandi', toplam: 0, satirlar: [], gruplar: [], dayanak: {} } }
      case '/api/orders/':
        return { status: 200, body: { total: 0, page: 1, page_size: 1, data: [], basis: { suzgecler: {} }, ozet: { siparis: 0, kalem: 0, aylik: [] } } }
    }
    return undefined
  }
}

const linkAdlari = () => screen.queryAllByRole('link').map((a) => a.textContent?.trim() ?? '')

describe('Açık siparişler ekran anahtarı (Tur 47-L)', () => {
  it('yol tablosu: /acik-siparisler → acik_siparisler (Siparişler anahtarı değil)', () => {
    expect(YOL_EKRAN['acik-siparisler']).toBe('acik_siparisler')
    const m = { ...me(['siparisler']), ekranlar: ['siparisler'] } as unknown as Me
    expect(yolAcik(m, '/acik-siparisler')).toBe(false)
    expect(yolAcik(m, '/siparisler')).toBe(true)
  })

  it('kapalı profil: menüde yok, adres kapalı ekran der', async () => {
    mockServer(sunucu(me(['ozet', 'siparisler'])))
    renderApp('/ozet')
    await screen.findByRole('navigation', { name: 'Ana gezinme' })
    expect(linkAdlari().some((a) => a.startsWith('Siparişler'))).toBe(true)
    expect(linkAdlari().some((a) => a.startsWith('Açık siparişler'))).toBe(false)
  })

  it('kapalı profil: doğrudan adres "Bu ekran profilinize açık değil"', async () => {
    mockServer(sunucu(me(['ozet', 'siparisler'])))
    renderApp('/acik-siparisler')
    expect(await screen.findByTestId('ekran-kapali')).toHaveTextContent('Bu ekran profilinize açık değil')
  })

  it('kapalı profil: Siparişler › Gecikmiş kartı bağlantı değil; eski ?sekme=gecikmis adresi yönlenmez', async () => {
    mockServer(sunucu(me(['ozet', 'siparisler'])))
    renderApp('/siparisler?firma=4&sekme=gecikmis')
    // kart yüklenene dek bekle (yüklenirken hiçbir kart düğme değildir — erken bakış yanlış yeşil verir)
    await waitFor(() => expect(screen.getByTestId('kpi-gecikmis').querySelector('.dui-kpicard__row')).not.toBeNull())
    expect(loc()).toContain('/siparisler')
    expect(screen.getByTestId('kpi-gecikmis').tagName).not.toBe('BUTTON')
    expect(screen.getByTestId('kpi-gecikmis').querySelector('.dui-kpicard__filtericon')).toBeNull()
    expect(screen.queryByText(/Açık siparişler › Gecikmiş/)).toBeNull()
  })

  it('açık profil (Siparişler açık): kart Açık siparişler › Gecikmiş kuyruğuna gider', async () => {
    mockServer(sunucu(me(['ozet', 'siparisler', 'acik_siparisler'])))
    renderApp('/siparisler?firma=4')
    await waitFor(() => expect(screen.getByTestId('kpi-gecikmis').tagName).toBe('BUTTON'))
  })

  it('bağımsız: yalnız Açık siparişler açık → menüde Açık siparişler var, Siparişler yok; sayfa açılır', async () => {
    mockServer(sunucu(me(['acik_siparisler'])))
    renderApp('/acik-siparisler')
    await screen.findByRole('navigation', { name: 'Ana gezinme' })
    expect(linkAdlari().some((a) => a.startsWith('Açık siparişler'))).toBe(true)
    expect(linkAdlari().some((a) => a.startsWith('Siparişler'))).toBe(false)
    expect(screen.queryByTestId('ekran-kapali')).toBeNull()
  })
})
