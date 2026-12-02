/**
 * Tur 16D — başlıksız dosya: "İlk satır: başlık / veri" sorusu. Motor emin değilse soru ZORUNLU (Devam kapalı);
 * eminse gösterilir ve değiştirilebilir; seçim önizlemeyi `baslik_yok` ile yeniden ister; başlıksız okumada
 * uygulamaya `baslik_yok=true` gider (1. satır kayıt). Veriler uydurmadır.
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'
import { parseDosya } from '../pages/iceriAktar/akilli'

const TYPES = {
  orders_sa: { label: 'Satınalma Siparişleri (SA)', fields: { order_no: { label: 'Sipariş No', required: true } } },
}

const DOSYA = (baslikVar: boolean | null, yok: boolean, secildi: boolean) => ({
  baslik_satiri: yok ? -1 : 0,
  baslik_satir_sayisi: yok ? 0 : 1,
  basliklar: [],
  kanit: yok ? 'başlık satırı yok' : '1. satır: 2 metin hücresi',
  ust_satirlar: [],
  ayiklanan: [],
  kontrol_toplami: [],
  uygulandi: true,
  elle: false,
  oneri_satiri: 0,
  ilk_satirlar: [{ satir: 0, metin: 'Z01 · S-100' }],
  baslik_var: baslikVar,
  baslik_kanit: [
    baslikVar === null ? '1. satırın başlık mı veri mi olduğu belirsiz — siz seçin' : baslikVar ? '1. satır başlık' : '1. satır veri — dosyada başlık satırı yok',
    "2. sütun '15.03.2025' tarih — altındaki satırlarla aynı tip",
  ],
  baslik_yok: yok,
  baslik_secildi: secildi,
  parametreler: { baslik_satiri: yok ? -1 : 0, baslik_satir_sayisi: 1, ayikla: [], ...(yok ? { baslik_yok: true } : {}) },
})

function handler(baslikVar: boolean | null, istekler: (string | null)[]): Handler {
  return (url, init) => {
    if (url.pathname === '/api/import/data-types') return { status: 200, body: TYPES }
    if (url.pathname === '/api/import/runs') return { status: 200, body: { toplam: 0, sayfa: 1, adet: 20, kayitlar: [] } }
    if (url.pathname === '/api/import/preview') {
      const fd = init.body as FormData
      const yok = fd.get('baslik_yok') as string | null
      istekler.push(yok)
      const basliksiz = yok === 'true' || (yok === null && baslikVar === false)
      return {
        status: 200,
        body: {
          headers: basliksiz ? ['Sütun 1', 'Sütun 2'] : ['Z01', 'S-100'],
          preview_rows: basliksiz ? [['Z01', 'S-100']] : [['Z01', 'S-101']],
          total_rows: basliksiz ? 3 : 2,
          uyarilar: [],
          suggested_mappings: {},
          suspect_mappings: {},
          dosya: DOSYA(baslikVar, basliksiz, yok !== null),
        },
      }
    }
    return happyHandler(url, init)
  }
}

describe('İçe aktarma: ilk satır başlık mı veri mi (16D)', () => {
  it('motor emin değil → soru zorunlu, Devam kapalı; "Veri" seçilince baslik_yok=true ile yeniden okunur', async () => {
    const istekler: (string | null)[] = []
    mockServer(handler(null, istekler))
    const user = userEvent.setup()
    renderApp('/iceri-aktar')
    await user.upload(await screen.findByLabelText('bilgisayardan seçin'), new File(['x'], 'uyd.xlsx'))
    const soru = await screen.findByTestId('ilk-satir-sorusu')
    expect(soru).toHaveAttribute('data-bekliyor', 'true')
    expect(screen.getByText('İlk satır başlık mı, veri mi? — seçin')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Devam: veri türü' })).toBeDisabled()
    const grup = within(soru).getByRole('radiogroup', { name: 'İlk satır başlık mı veri mi' })
    expect(within(grup).getByRole('radio', { name: 'Başlık' })).toHaveAttribute('aria-checked', 'false')
    await user.click(within(grup).getByRole('radio', { name: 'Veri (başlık yok)' }))
    await waitFor(() => expect(istekler).toEqual([null, 'true']))
    const yeni = await screen.findByTestId('ilk-satir-sorusu')
    await waitFor(() => expect(yeni).not.toHaveAttribute('data-bekliyor'))
    expect(within(yeni).getByRole('radio', { name: 'Veri (başlık yok)' })).toHaveAttribute('aria-checked', 'true')
    expect(yeni).toHaveTextContent('sizin seçiminiz')
    expect(yeni).toHaveTextContent('1. satır kayıt olarak yazılır')
    expect(screen.getByRole('button', { name: 'Devam: veri türü' })).toBeEnabled()
  })

  it('motor emin (başlıksız) → soru gösterilir, değiştirilebilir; başlık satırı seçici gizli', async () => {
    const istekler: (string | null)[] = []
    mockServer(handler(false, istekler))
    const user = userEvent.setup()
    renderApp('/iceri-aktar')
    await user.upload(await screen.findByLabelText('bilgisayardan seçin'), new File(['x'], 'uyd.xlsx'))
    const soru = await screen.findByTestId('ilk-satir-sorusu')
    expect(soru).not.toHaveAttribute('data-bekliyor')
    expect(soru).toHaveTextContent('dosyadan anlaşıldı')
    expect(within(soru).getByRole('radio', { name: 'Veri (başlık yok)' })).toHaveAttribute('aria-checked', 'true')
    expect(screen.queryByRole('button', { name: 'Başlık satırını değiştir' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Devam: veri türü' })).toBeEnabled()
    await user.click(within(soru).getByRole('radio', { name: 'Başlık' }))
    await waitFor(() => expect(istekler).toEqual([null, 'false']))
  })

  it('parseDosya: baslik_var / baslik_yok / parametreler.baslik_yok', () => {
    const d = parseDosya(DOSYA(false, true, false))!
    expect(d.baslikVar).toBe(false)
    expect(d.baslikYok).toBe(true)
    expect(d.parametreler).toEqual({ baslikSatiri: -1, baslikSatirSayisi: 1, ayikla: [], baslikYok: true })
    expect(parseDosya(DOSYA(null, false, false))!.baslikVar).toBeNull()
  })
})
