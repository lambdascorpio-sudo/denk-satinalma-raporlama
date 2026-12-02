/**
 * Tur 16A: içe aktarma eşleme panosu yerleşimi — üç bölge görünür alana sığar (sol/orta/sağ kendi içinde kayar, alt
 * çubuk yapışkan), eşlenen satırda durum rozeti ile onay eylemi ayrı hücrelerde, öneri kaynağı metni tanıma kanıtına
 * göre. Veriler uydurmadır.
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler, alanOdakliPano } from './harness'
import { oneriKaynagi } from '../pages/IceriAktarPage'
import type { AlanTanima } from '../pages/iceriAktar/akilli'

const TYPES = {
  orders_sa: {
    label: 'Satınalma Siparişleri (SA)',
    fields: {
      order_no: { label: 'Sipariş No', required: true },
      supplier_name: { label: 'Tedarikçi Adı', required: true },
      quantity: { label: 'Miktar', required: false },
      unit_price: { label: 'Birim Fiyat', required: false },
    },
  },
}
const TANIMA = {
  sutunlar: [0, 1, 2, 3].map((i) => ({ sutun: i, baslik: null, ortusme: null })),
  kesisim: { durum: 'tamam', metin: null },
  turler: {
    orders_sa: {
      order_no: { sutun: 0, kademe: 'KESIN', puan: 50, fark: 35, kesin_fark_esigi: 15, kanit: 'içerik', kanitlar: [{ tur: 'icerik', metin: 'değerler sipariş numarası biçiminde 2/2', gecti: true }] },
      quantity: { sutun: 2, kademe: 'ONERI', puan: 10, fark: 8, kesin_fark_esigi: 15, kanit: 'çarpım', kanitlar: [{ tur: 'kisit', metin: 'Miktar × Birim Fiyat ≈ Tutar 2/2', gecti: true }] },
      supplier_name: { sutun: null, kademe: 'YOK', puan: 0, fark: null, kesin_fark_esigi: 15, kanit: null, kanitlar: [] },
      unit_price: { sutun: null, kademe: 'YOK', puan: 0, fark: null, kesin_fark_esigi: 15, kanit: null, kanitlar: [] },
    },
  },
}
// başlık satırı veri satırı (başlıksız dosya): öneriler içerikten gelir
const PREVIEW = {
  headers: ['S0', 'Uyd Ltd', '2', '10'],
  preview_rows: [
    ['S1', 'Uyd A', '2', '10'],
    ['S2', 'Uyd B', '3', '20'],
  ],
  total_rows: 2,
  uyarilar: [],
  baslik: { ilk_satir_baslik: true, zorlandi: false },
  suggested_mappings: { orders_sa: { order_no: null, supplier_name: null, quantity: null, unit_price: null } },
  suspect_mappings: {},
  tanima: TANIMA,
  tur_onerisi: { tur: 'tam_kayit', data_type: 'orders_sa', gerekce: 'x' },
}

function handler(): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/import/data-types':
        return { status: 200, body: TYPES }
      case '/api/import/runs':
        return { status: 200, body: { toplam: 0, sayfa: 1, adet: 20, kayitlar: [] } }
      case '/api/import/paste/preview':
        return { status: 200, body: PREVIEW }
    }
    return happyHandler(url, init)
  }
}

async function panoyaGit() {
  const user = userEvent.setup()
  mockServer(handler())
  renderApp('/iceri-aktar')
  await user.type(await screen.findByLabelText('Yapıştır'), 'x')
  await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
  const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
  await waitFor(() => expect(devam).toBeEnabled())
  await user.click(devam)
  await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
  await alanOdakliPano(user)
  await screen.findByTestId('pano-bolgeler')
  return { user }
}

const A = (sutun: number, turler: string[]): AlanTanima => ({
  sutun,
  kademe: 'ONERI',
  puan: 1,
  fark: 1,
  esik: 15,
  kanit: null,
  kanitlar: turler.map((tur) => ({ tur, metin: tur, sayi: null, toplam: null, gecti: true })),
  oneriNedeni: null,
  adaylar: [],
})

describe('T16A öneri kaynağı', () => {
  it('motor yoksa başlık adı; kanıt türüne göre başlık / içerik / ikisi', () => {
    const pano = { onay: {}, oneri: { 0: 'a', 1: 'b' } }
    expect(oneriKaynagi(pano, null)).toBe('başlık adına göre')
    expect(oneriKaynagi(pano, { a: A(0, ['icerik']), b: A(1, ['kisit']) })).toBe('sütun içeriğine göre')
    expect(oneriKaynagi(pano, { a: A(0, ['baslik']), b: A(1, ['baslik']) })).toBe('başlık adına göre')
    expect(oneriKaynagi(pano, { a: A(0, ['baslik']), b: A(1, ['ortusme']) })).toBe('başlık adına ve sütun içeriğine göre')
  })
})

describe('T16A eşleme panosu yerleşimi', () => {
  it('üç bölge görünür alana sığar: sol/orta/sağ kendi kaydırma kabında, başlıklar dışarıda; alt çubuk yapışkan', async () => {
    await panoyaGit()
    const bolgeler = screen.getByTestId('pano-bolgeler')
    expect(bolgeler).toHaveClass('dui-lanes--fit')
    expect(bolgeler.style.getPropertyValue('--dui-lanes-h')).toMatch(/^\d+px$/)
    const sol = screen.getByRole('region', { name: 'Dosya sütunları' })
    const orta = screen.getByRole('region', { name: 'Eşlenenler' })
    const sag = screen.getByRole('region', { name: 'Hedef alanlar' })
    for (const b of [sol, orta, sag]) {
      const kab = b.querySelector('.dui-lane__scroll')
      expect(kab).not.toBeNull()
      // bölge başlığı kaydırma kabının dışında (sabit kalır)
      expect(kab!.contains(b.querySelector('.dui-lane__head'))).toBe(false)
    }
    // sol kap bırakma alanının kendisi (sürükle-bırak kaydırılan listede çalışır)
    expect(sol.querySelector('.dui-lane__scroll')).toHaveClass('dui-lane__drop')
    expect(within(orta).getByTestId('orta-kaydirma')).toContainElement(screen.getByTestId('esli-order_no'))
    expect(within(sag).getByTestId('sag-kaydirma')).toContainElement(screen.getByTestId('hedef-supplier_name'))
    expect(screen.getByTestId('pano-alt-bar')).toHaveClass('dui-footbar--sticky')
  })

  it('eşlenen satır: tek durum rozeti + ayrı onay eylemi (7 hücre, üst üste binmez); öneri metni kaynağı söyler', async () => {
    const { user } = await panoyaGit()
    const satir = screen.getByTestId('esli-quantity')
    expect(satir.children).toHaveLength(7)
    const durum = within(satir).getByTestId('seviye-Miktar')
    expect(durum).toHaveTextContent('öneri')
    expect(durum).not.toHaveTextContent('onaylayın')
    // eylem düğmesi durum hücresinin içinde değil, kendi hücresinde
    const onay = within(satir).getByRole('button', { name: 'Miktar önerisini onayla' })
    expect(durum).not.toContainElement(onay)
    expect(onay.parentElement).toBe(satir)
    // başlıksız dosyada öneri içerikten geldi: "başlık adına göre" yazılmaz
    // Tur 22C: kural cümlesi normal durumda yazılmaz, "Eşlenenler" başlığının (i)'sinde (yazı aynen)
    expect(screen.queryByText('Öneriler sütun içeriğine göre yapıldı; onaylamadan uygulanmaz.')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Öneriler: kural' }))
    expect(screen.getByTestId('oneri-kurali')).toHaveTextContent('Öneriler sütun içeriğine göre yapıldı; onaylamadan uygulanmaz.')
    expect(screen.queryByText(/başlık adına göre/)).not.toBeInTheDocument()
  })
})
