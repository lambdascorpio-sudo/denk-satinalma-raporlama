/**
 * Tur 16F — "İlk satır: başlık / veri" seçimi: dosya yeniden yüklenmez (sunucu önbelleği `yukleme`), okuma sürerken
 * seçenekler üstü çizili (disabled) görünmez, seçilen seçenek hemen seçili görünür + "okunuyor", yanıtla "okundu".
 * Önbellek süresi dolduysa (410) dosya bir kez daha gönderilir. Veriler uydurmadır.
 */
import { describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'

const TYPES = {
  orders_sa: { label: 'Satınalma Siparişleri (SA)', fields: { order_no: { label: 'Sipariş No', required: true } } },
}

const DOSYA = (yok: boolean, secildi: boolean) => ({
  baslik_satiri: yok ? -1 : 0,
  baslik_satir_sayisi: yok ? 0 : 1,
  basliklar: [],
  kanit: yok ? 'başlık satırı yok' : '1. satır',
  ust_satirlar: [],
  ayiklanan: [],
  kontrol_toplami: [],
  uygulandi: true,
  elle: false,
  oneri_satiri: 0,
  ilk_satirlar: [{ satir: 0, metin: 'Z01 · S-100' }],
  baslik_var: false,
  baslik_kanit: ['1. satır veri — dosyada başlık satırı yok', "2. sütun '15.03.2025' tarih"],
  baslik_yok: yok,
  baslik_secildi: secildi,
  parametreler: { baslik_satiri: yok ? -1 : 0, baslik_satir_sayisi: 1, ayikla: [], ...(yok ? { baslik_yok: true } : {}) },
})

type Istek = { dosya: boolean; yukleme: string | null; yok: string | null }

function handler(istekler: Istek[], ilkYanit410 = false): Handler {
  let red = ilkYanit410
  return (url, init) => {
    if (url.pathname === '/api/import/data-types') return { status: 200, body: TYPES }
    if (url.pathname === '/api/import/runs') return { status: 200, body: { toplam: 0, sayfa: 1, adet: 20, kayitlar: [] } }
    if (url.pathname === '/api/import/preview') {
      const fd = init.body as FormData
      const yukleme = fd.get('yukleme') as string | null
      const yok = fd.get('baslik_yok') as string | null
      istekler.push({ dosya: fd.get('file') !== null, yukleme, yok })
      if (yukleme && red) {
        red = false
        return { status: 410, body: { detail: 'Yükleme önbellekte yok' } }
      }
      const basliksiz = yok === null || yok === 'true'
      return {
        status: 200,
        body: {
          headers: basliksiz ? ['Sütun 1', 'Sütun 2'] : ['Z01', 'S-100'],
          preview_rows: basliksiz ? [['Z01', 'S-100']] : [['Z01', 'S-101']],
          total_rows: basliksiz ? 3 : 2,
          uyarilar: [],
          suggested_mappings: {},
          suspect_mappings: {},
          dosya: DOSYA(basliksiz, yok !== null),
          yukleme_belirteci: 'uyd-belirtec-1',
        },
      }
    }
    return happyHandler(url, init)
  }
}

describe('İçe aktarma: ilk satır seçimi hızlı ve okunaklı (16F)', () => {
  it('seçim dosyayı yeniden göndermez; sürerken seçenek üstü çizili değil, seçilen seçili + okunuyor; sonra okundu', async () => {
    const istekler: Istek[] = []
    mockServer(handler(istekler))
    // ikinci önizleme yanıtını elde tut: ara durum (okunuyor) görülebilsin
    const asil = globalThis.fetch
    let birak: () => void = () => {}
    const kapi = new Promise<void>((r) => (birak = r))
    vi.stubGlobal('fetch', async (i: RequestInfo | URL, init: RequestInit = {}) => {
      if (String(i).includes('/api/import/preview') && (init.body as FormData).get('yukleme')) await kapi
      return asil(i, init)
    })
    const user = userEvent.setup()
    renderApp('/iceri-aktar')
    await user.upload(await screen.findByLabelText('bilgisayardan seçin'), new File(['x'], 'uyd.xlsx'))
    const soru = await screen.findByTestId('ilk-satir-sorusu')
    await waitFor(() => expect(screen.getAllByTestId('okuma-durumu').every((d) => d.dataset.durum === 'okundu')).toBe(true))
    const grup = within(soru).getByRole('radiogroup', { name: 'İlk satır başlık mı veri mi' })
    await user.click(within(grup).getByRole('radio', { name: 'Başlık' }))
    // ara durum: seçilen seçili, hiçbir seçenek disabled değil, tıklama alınmıyor, "okunuyor"
    const araGrup = within(await screen.findByTestId('ilk-satir-sorusu')).getByRole('radiogroup')
    expect(within(araGrup).getByRole('radio', { name: 'Başlık' })).toHaveAttribute('aria-checked', 'true')
    for (const r of within(araGrup).getAllByRole('radio')) {
      expect(r).not.toBeDisabled()
      expect(r).toHaveAttribute('aria-disabled', 'true')
    }
    expect(araGrup).toHaveAttribute('aria-busy', 'true')
    expect(screen.getAllByTestId('okuma-durumu').some((d) => d.dataset.durum === 'okunuyor')).toBe(true)
    expect(screen.queryByRole('button', { name: 'Okunuyor…' })).not.toBeInTheDocument() // yapıştır düğmesi dosya okumasında değişmez
    birak()
    await waitFor(() => expect(screen.getAllByTestId('okuma-durumu').every((d) => d.dataset.durum === 'okundu')).toBe(true))
    const son = await screen.findByTestId('ilk-satir-sorusu')
    expect(within(son).getByRole('radio', { name: 'Başlık' })).toHaveAttribute('aria-checked', 'true')
    expect(son).toHaveTextContent('sizin seçiminiz')
    expect(son).toHaveTextContent('1. satır sütun adı olarak okunur')
    expect(istekler).toEqual([
      { dosya: true, yukleme: null, yok: null },
      { dosya: false, yukleme: 'uyd-belirtec-1', yok: 'false' },
    ])
  })

  it('önbellek süresi dolduysa (410) dosya bir kez daha gönderilir, seçim kaybolmaz', async () => {
    const istekler: Istek[] = []
    mockServer(handler(istekler, true))
    const user = userEvent.setup()
    renderApp('/iceri-aktar')
    await user.upload(await screen.findByLabelText('bilgisayardan seçin'), new File(['x'], 'uyd.xlsx'))
    const soru = await screen.findByTestId('ilk-satir-sorusu')
    await user.click(within(soru).getByRole('radio', { name: 'Başlık' }))
    await waitFor(() => expect(istekler).toHaveLength(3))
    expect(istekler[1]).toEqual({ dosya: false, yukleme: 'uyd-belirtec-1', yok: 'false' })
    expect(istekler[2]).toEqual({ dosya: true, yukleme: null, yok: 'false' })
    await waitFor(() => expect(within(screen.getByTestId('ilk-satir-sorusu')).getByRole('radio', { name: 'Başlık' })).toHaveAttribute('aria-checked', 'true'))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
