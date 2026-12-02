/**
 * Tur 18F — içe aktarmada dosya kaldırma: seçilen dosya (ya da yapıştırılan metin) sayfadan çıkıp girmeden kaldırılır
 * ya da değiştirilir. Kaldırınca sihirbaz boş Kaynak adımına döner (eşleme, tür, önizleme sıfır), odak dosya seçicisine
 * gelir, yeni dosya seçilebilir; sunucudaki önizleme belirteci serbest bırakılır (DELETE /api/import/yukleme/{belirtec}).
 * Eşleme adımından değiştirmek eşleme kaybı uyarısıyla (onay diyaloğu) olur. Veriler uydurmadır.
 */
import { describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'

const TYPES = {
  orders: {
    label: 'Siparişler',
    fields: {
      order_no: { label: 'Sipariş No', required: true },
      amount_excl_tax: { label: 'Tutar (KDV Hariç)', required: false },
    },
  },
}
const PREVIEW = {
  headers: ['SIP_NO', 'TUTAR'],
  preview_rows: [['S-1', '10']],
  total_rows: 2,
  uyarilar: [],
  baslik: { ilk_satir_baslik: true },
  suggested_mappings: { orders: { order_no: 0, amount_excl_tax: 1 } },
  tur_onerisi: { tur: 'tam_kayit', data_type: 'orders', gerekce: 'x' },
}

function handler(): Handler {
  let n = 0
  return (url, init) => {
    switch (url.pathname) {
      case '/api/import/data-types':
        return { status: 200, body: TYPES }
      case '/api/import/runs':
        return { status: 200, body: { toplam: 0, kayitlar: [] } }
      case '/api/import/preview':
        n += 1
        return { status: 200, body: { ...PREVIEW, yukleme_belirteci: `uyd-belirtec-${n}` } }
      case '/api/import/paste/preview':
        return { status: 200, body: PREVIEW }
    }
    if (init.method === 'DELETE' && url.pathname.startsWith('/api/import/yukleme/')) return { status: 200, body: { kaldirildi: true } }
    return happyHandler(url, init)
  }
}

const silinen = (calls: { method: string; path: string }[]) =>
  calls.filter((c) => c.method === 'DELETE' && c.path.startsWith('/api/import/yukleme/')).map((c) => c.path.split('/').pop())
const onizlemeSayisi = (calls: { method: string; path: string }[]) => calls.filter((c) => c.path === '/api/import/preview').length

async function dosyaSec(user: ReturnType<typeof userEvent.setup>, ad: string) {
  await user.upload(await screen.findByLabelText('bilgisayardan seçin'), new File(['x'], ad))
  await screen.findByRole('button', { name: 'Dosyayı kaldır' })
  await waitFor(() => expect(screen.getByRole('button', { name: 'Devam: veri türü' })).toBeEnabled())
}

describe('İçe aktarma: dosya eşlemeden önce kaldırılır / değiştirilir (18F)', () => {
  it('dosya seç → kaldır: boş Kaynak adımı, odak dosya seçicisinde, belirteç bırakılır; yeniden seçilebilir', async () => {
    const { calls } = mockServer(handler())
    const user = userEvent.setup()
    renderApp('/iceri-aktar')
    await dosyaSec(user, 'uyd-ilk.xlsx')
    expect(screen.getByText('uyd-ilk.xlsx')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Dosyayı kaldır' }))
    await waitFor(() => expect(screen.queryByText('uyd-ilk.xlsx')).not.toBeInTheDocument())
    expect(screen.queryByRole('button', { name: 'Dosyayı kaldır' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Devam: veri türü' })).toBeDisabled()
    const secici = screen.getByLabelText('bilgisayardan seçin')
    await waitFor(() => expect(secici).toHaveFocus())
    await waitFor(() => expect(silinen(calls)).toEqual(['uyd-belirtec-1']))

    // aynı sayfada yeni dosya: yeniden okunur, eski dosyanın izi yok
    await dosyaSec(user, 'uyd-ikinci.csv')
    expect(screen.getByText('uyd-ikinci.csv')).toBeInTheDocument()
    expect(screen.queryByText('uyd-ilk.xlsx')).not.toBeInTheDocument()
    expect(onizlemeSayisi(calls)).toBe(2)
  })

  it('"Başka dosya seç": yeni dosya öncekinin yerine geçer, eski belirteç bırakılır, odak düğmeye döner', async () => {
    const { calls } = mockServer(handler())
    const user = userEvent.setup()
    renderApp('/iceri-aktar')
    await dosyaSec(user, 'uyd-ilk.xlsx')
    // "Başka dosya seç" aynı dosya seçicisini açar; seçim onun üstünden gelir
    const secici = screen.getByLabelText('bilgisayardan seçin')
    const tik = vi.spyOn(secici, 'click').mockImplementation(() => undefined)
    await user.click(screen.getByRole('button', { name: 'Başka dosya seç' }))
    expect(tik).toHaveBeenCalledTimes(1)
    tik.mockRestore()
    await dosyaSec(user, 'uyd-yeni.xls')
    expect(screen.getByText('uyd-yeni.xls')).toBeInTheDocument()
    expect(screen.queryByText('uyd-ilk.xlsx')).not.toBeInTheDocument()
    await waitFor(() => expect(silinen(calls)).toEqual(['uyd-belirtec-1']))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Başka dosya seç' })).toHaveFocus())
  })

  it('eşleme adımından değiştir: eşleme kaybı uyarısı; Vazgeç korur, onay sihirbazı boş Kaynak adımına döndürür', async () => {
    const { calls } = mockServer(handler())
    const user = userEvent.setup()
    renderApp('/iceri-aktar')
    await dosyaSec(user, 'uyd-ilk.xlsx')
    await user.click(screen.getByRole('button', { name: 'Devam: veri türü' }))
    await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
    await user.click(await screen.findByRole('button', { name: 'Tümünü onayla' }))

    await user.click(screen.getByRole('button', { name: 'Dosyayı değiştir' }))
    let dlg = await screen.findByRole('dialog')
    expect(dlg).toHaveTextContent('eşleme kaybolur')
    expect(within(dlg).getByRole('button', { name: 'Vazgeç' })).toHaveFocus()
    await user.click(within(dlg).getByRole('button', { name: 'Vazgeç' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Önizle ve uygula' })).toBeInTheDocument() // eşleme yerinde
    expect(silinen(calls)).toEqual([])

    await user.click(screen.getByRole('button', { name: 'Dosyayı değiştir' }))
    dlg = await screen.findByRole('dialog')
    await user.click(within(dlg).getByRole('button', { name: 'Dosyayı kaldır' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Önizle ve uygula' })).not.toBeInTheDocument())
    expect(screen.queryByText('uyd-ilk.xlsx')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Devam: veri türü' })).toBeDisabled()
    await waitFor(() => expect(screen.getByLabelText('bilgisayardan seçin')).toHaveFocus())
    await waitFor(() => expect(silinen(calls)).toEqual(['uyd-belirtec-1']))

    // yeni dosya seçilir, eski eşleme taşınmaz: tür adımından yeniden başlanır
    await dosyaSec(user, 'uyd-ikinci.csv')
    await user.click(screen.getByRole('button', { name: 'Devam: veri türü' }))
    await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
    expect(await screen.findByRole('button', { name: 'Tümünü onayla' })).toBeInTheDocument()
  })

  it('yapıştırma da kaldırılır: metin ve önizleme temizlenir', async () => {
    mockServer(handler())
    const user = userEvent.setup()
    renderApp('/iceri-aktar')
    await user.type(await screen.findByLabelText('Yapıştır'), 'x')
    await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
    await user.click(await screen.findByRole('button', { name: 'Yapıştırılanı kaldır' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Yapıştırılanı kaldır' })).not.toBeInTheDocument())
    expect(screen.getByLabelText('Yapıştır')).toHaveValue('')
    expect(screen.getByRole('button', { name: 'Devam: veri türü' })).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Başka dosya seç' })).not.toBeInTheDocument()
  })
})
