/**
 * Tur 17A — İçe aktar ekranı: sipariş sayacı tekil sipariştir (kalem ayrı) · "tümünü yaz" silinecek sipariş/kalem sayısını
 * gösterir ve açık onay olmadan uygulanmaz. Veri UYDURMA.
 */
import { describe, expect, it } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'
import { KapiKarti } from '../pages/iceriAktar/AkilliParcalar'
import { parseKapi } from '../pages/iceriAktar/akilli'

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
  preview_rows: [['1', '10']],
  total_rows: 2,
  uyarilar: [],
  baslik: { ilk_satir_baslik: true },
  suggested_mappings: { orders: { order_no: 0, amount_excl_tax: 1 } },
  tur_onerisi: { tur: 'tam_kayit', data_type: 'orders', gerekce: 'x' },
}
const BASE = {
  ok: true, inserted: 4, updated: 0, skipped: 0, errors: [], partial: false, quality: {}, total_rows: 5, dry_run: true,
  stopped_early: false, free_fields: [], free_fields_dropped: [], unmapped_empty_columns: [], sayac_birimi: 'siparis',
  items_replaced_orders: 0, items_deleted: 0, items_inserted: 5, items_alan_korunamadi: 0,
}

function h(extra: Handler): Handler {
  return (url, init) => {
    const x = extra(url, init)
    if (x) return x
    switch (url.pathname) {
      case '/api/import/data-types':
        return { status: 200, body: TYPES }
      case '/api/import/runs':
        return { status: 200, body: { toplam: 0, kayitlar: [] } }
      case '/api/import/paste/preview':
        return { status: 200, body: PREVIEW }
      case '/api/settings/':
        return { status: 200, body: {} }
    }
    return happyHandler(url, init)
  }
}

async function onceDene(dry: unknown, replace: boolean) {
  const user = userEvent.setup()
  const srv = mockServer(h((url) => (url.pathname === '/api/import/paste/apply' ? { status: 200, body: dry } : undefined)))
  renderApp('/iceri-aktar')
  await user.type(await screen.findByLabelText('Yapıştır'), 'x')
  await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
  const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
  await waitFor(() => expect(devam).toBeEnabled())
  await user.click(devam)
  await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
  await user.click(await screen.findByRole('button', { name: 'Tümünü onayla' }))
  // Tur 22C: yazma biçimi eşleme adımında değil, "Önce dene" adımında
  expect(screen.queryByRole('radiogroup', { name: 'Yazma biçimi' })).not.toBeInTheDocument()
  await user.click(await screen.findByRole('button', { name: 'Önizle ve uygula' }))
  await screen.findByText('Önce dene · hiçbir veri değişmedi')
  const ilk = srv.calls.filter((c) => c.path === '/api/import/paste/apply')
  expect((ilk.at(-1)?.body as Record<string, unknown>).mode).toBe('merge') // varsayılan: ekle / güncelle
  if (replace) {
    // biçim değişince aynı eşlemeyle yeniden denenir; silinecek sayı yeni denemeden gelir
    await user.click(within(screen.getByRole('radiogroup', { name: 'Yazma biçimi' })).getByRole('radio', { name: 'dosyadaki firmaların verisini sil, tümünü yaz' }))
    await waitFor(() => expect(srv.calls.filter((c) => c.path === '/api/import/paste/apply')).toHaveLength(ilk.length + 1))
    const b = srv.calls.filter((c) => c.path === '/api/import/paste/apply').at(-1)?.body as Record<string, unknown>
    expect(b).toMatchObject({ mode: 'replace', dry_run: true })
    await screen.findByText('Önce dene · hiçbir veri değişmedi')
  }
  return { user, calls: srv.calls }
}

describe('17A içe aktarma sonucu', () => {
  it('sipariş türünde sayaç "Sipariş eklenecek", kalem ayrı yazılır', async () => {
    const { calls } = await onceDene({ ...BASE, replace_kapsami: null }, false)
    expect((calls.filter((c) => c.path === '/api/import/paste/apply').at(-1)?.body as Record<string, unknown>).replace_onay).toBeUndefined()
    expect(screen.getByText('Sipariş eklenecek')).toBeInTheDocument()
    expect(screen.getByText('Sipariş güncellenecek')).toBeInTheDocument()
    expect(screen.getByText('yazılan kalem: 5')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Uygula (önce yedek alınır)' })).toBeEnabled()
  })

  it('17I: talep türünde sayaç "Talep eklenecek", talep kalemi ayrı yazılır', async () => {
    await onceDene({ ...BASE, sayac_birimi: 'talep', items_replaced_orders: null, items_deleted: null,
      items_inserted: null, items_alan_korunamadi: null, req_items_inserted: 9, req_items_deleted: 0, replace_kapsami: null }, false)
    expect(screen.getByText('Talep eklenecek')).toBeInTheDocument()
    expect(screen.getByText('Talep güncellenecek')).toBeInTheDocument()
    expect(screen.getByText('yazılan kalem: 9')).toBeInTheDocument()
    expect(screen.getByText('önceden kayıtlı talep')).toBeInTheDocument()
  })

  it('tümünü yaz: silinecek sipariş/kalem + firma kapsamı görünür; onay olmadan Uygula kapalı', async () => {
    const { user, calls } = await onceDene({ ...BASE, replace_kapsami: { firmalar: ['01'], birim: 'siparis', kayit_silinen: 2, kalem_silinen: 3 } }, true)
    expect(screen.getByText('Tümünü yaz: 2 sipariş ve 3 kalem silinecek')).toBeInTheDocument()
    expect(screen.getByText(/Kapsam yalnız dosyadaki firma\(lar\): 01/)).toBeInTheDocument()
    const uygula = screen.getByRole('button', { name: 'Uygula (önce yedek alınır)' })
    expect(uygula).toBeDisabled()
    await user.click(screen.getByRole('checkbox', { name: /2 sipariş ve 3 kalem silineceğini anladım/ }))
    expect(uygula).toBeEnabled()
    expect((calls.filter((c) => c.path === '/api/import/paste/apply').at(-1)?.body as Record<string, unknown>).replace_onay).toBeUndefined() // Önce dene onay göndermez
    await user.click(uygula)
    await waitFor(() => expect((calls.filter((c) => c.path === '/api/import/paste/apply').at(-1)?.body as Record<string, unknown>).replace_onay).toBe(true))
    expect((calls.filter((c) => c.path === '/api/import/paste/apply').at(-1)?.body as Record<string, unknown>).mode).toBe('replace')
  })

  it('22C: yazma biçimi değişip yeni deneme gelmezse önizleme geçersiz, Uygula kapalı (eski biçimin sonucu uygulanmaz)', async () => {
    const user = userEvent.setup()
    let n = 0
    const srv = mockServer(
      h((url) => {
        if (url.pathname !== '/api/import/paste/apply') return undefined
        n += 1
        return n === 1 ? { status: 200, body: { ...BASE, replace_kapsami: null } } : { status: 500, body: { detail: 'uydurma hata' } }
      }),
    )
    renderApp('/iceri-aktar')
    await user.type(await screen.findByLabelText('Yapıştır'), 'x')
    await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
    const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
    await waitFor(() => expect(devam).toBeEnabled())
    await user.click(devam)
    await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
    await user.click(await screen.findByRole('button', { name: 'Tümünü onayla' }))
    await user.click(await screen.findByRole('button', { name: 'Önizle ve uygula' }))
    await screen.findByText('Önce dene · hiçbir veri değişmedi')
    const uygula = screen.getByRole('button', { name: 'Uygula (önce yedek alınır)' })
    expect(uygula).toBeEnabled()
    await user.click(within(screen.getByRole('radiogroup', { name: 'Yazma biçimi' })).getByRole('radio', { name: 'dosyadaki firmaların verisini sil, tümünü yaz' }))
    expect(await screen.findByText('Yazma biçimi değişti — önizleme geçersiz')).toBeInTheDocument()
    expect(uygula).toBeDisabled()
    expect(srv.calls.filter((c) => c.path === '/api/import/paste/apply').every((c) => (c.body as Record<string, unknown>).dry_run === true)).toBe(true)
    // eski biçime dönünce önceki deneme yeniden geçerli (aynı biçimin sonucu)
    await user.click(within(screen.getByRole('radiogroup', { name: 'Yazma biçimi' })).getByRole('radio', { name: 'ekle / güncelle' }))
    await waitFor(() => expect(screen.queryByText('Yazma biçimi değişti — önizleme geçersiz')).not.toBeInTheDocument())
  })
})

describe('17A kapı kartı', () => {
  it('uyarı varken de kapı metni ve "yapılamadı" notu görünür', () => {
    const kapi = parseKapi({
      onceki_run_id: null, olculer: [], esik: 10,
      uyarilar: [{ olcu: 'miktar_fiyat_rolu', onceki: null, simdi: null, oran: null, metin: 'Miktar ile birim fiyat yer değiştirmiş olabilir' }],
      metin: 'Karşılaştırılacak önceki yükleme yok — 1 uyarı · Satır tutarlılığı yapılamadı: tutar sütunu eşlenmemiş',
    })!
    render(<KapiKarti kapi={kapi} gerekce="" onGerekce={() => undefined} onEslemeyiAc={() => undefined} />)
    expect(screen.getByText('Miktar ile birim fiyat yer değiştirmiş olabilir')).toBeInTheDocument()
    expect(screen.getByTestId('kapi-metin')).toHaveTextContent('Satır tutarlılığı yapılamadı: tutar sütunu eşlenmemiş')
  })
})
