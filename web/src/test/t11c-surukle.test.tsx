/**
 * Tur 11 T11C: sürükle-bırak eşleme panosu (mesaj11). Tür seçimi · öneri onaysız uygulanmaz (DAVRANIŞ DEĞİŞİKLİĞİ:
 * önceden başlık önerisi doğrudan eşlemeye konuyordu) · çakışma + Geri al · tıkla-tıkla · klavye · saklanmayan sütun
 * adıyla · kayıtlı eşleme (başlık uyumu, Kullan, kaydet). Veriler uydurmadır.
 */
import { describe, expect, it } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler, alanOdakliPano } from './harness'
import { UndoNotice } from '../ui'
import { panoAta, panoBaslat, panoOnayla, sablonUyumu } from '../pages/IceriAktarPage'
import { enUyanTur, parseDataTypes, parsePreview, parseSablonlar } from '../pages/iceriAktar/veri'

const TYPES = {
  orders: {
    label: 'Siparişler',
    fields: {
      order_no: { label: 'Sipariş No', required: true },
      supplier_name: { label: 'Tedarikçi Adı', required: true },
      supplier_vkn: { label: 'VKN/TCKN', required: false },
      amount_excl_tax: { label: 'Tutar (KDV Hariç)', required: false },
      currency: { label: 'Para Birimi', required: false },
      proje: { label: 'Proje', required: false, extra: 'order_items' },
    },
  },
  requisitions: {
    label: 'Talepler (TLD)',
    fields: { req_no: { label: 'Talep No', required: true }, company_code: { label: 'Firma Kodu', required: true } },
  },
}
const PREVIEW = {
  headers: ['SIP_NO', 'CARI', 'NET', 'DOVIZ', '', 'BOS', 'ACIKLAMA'],
  preview_rows: [
    ['1', 'A', '10', 'TL', 'x', '', 'acil'],
    ['2', 'B', '20', 'TL', '', '', ''],
  ],
  total_rows: 2,
  uyarilar: [],
  baslik: { ilk_satir_baslik: true, zorlandi: false },
  suggested_mappings: { orders: { order_no: 0, supplier_name: 1, amount_excl_tax: 2, currency: null }, requisitions: { req_no: null } },
  // NET → Tutar önerildi ama başlık birebir değil: toplu onaya girmez
  suspect_mappings: { orders: { amount_excl_tax: { tur: 'kismi_eslesme', sutun: 2, baslik: 'NET', onerildi: true, neden: null } } },
  tur_onerisi: { tur: 'tam_kayit', data_type: 'orders', gerekce: 'x' },
}
const SABLONLAR = [
  { id: 7, name: 'ERP dökümü', data_type: 'orders', mapping: { order_no: 'sip_no', currency: 'DOVIZ', supplier_vkn: 'VERGI NO' }, header_row: 0, skip_rows: 0, created_at: '2026-09-01 10:00:00' },
  { id: 8, name: 'Eski kayıt', data_type: 'orders', mapping: { order_no: 0 }, header_row: 0, skip_rows: 0, created_at: '2026-06-01 10:00:00' },
]
const DRY = { dry_run: true, total_rows: 2, inserted: 2, updated: 0, skipped: 0, errors: [], quality: {}, free_fields: [], free_fields_dropped: [], unmapped_empty_columns: [] }

function handler(preview: unknown = PREVIEW): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/import/data-types':
        return { status: 200, body: TYPES }
      case '/api/import/runs':
        return { status: 200, body: { toplam: 0, sayfa: 1, adet: 20, kayitlar: [] } }
      case '/api/import/paste/preview':
        return { status: 200, body: preview }
      case '/api/import/paste/apply':
        return { status: 200, body: DRY }
      case '/api/settings/templates':
        return init.method === 'POST' ? { status: 200, body: { ok: true } } : { status: 200, body: SABLONLAR }
    }
    return happyHandler(url, init)
  }
}

async function turAdiminaGit(preview?: unknown) {
  const user = userEvent.setup()
  const srv = mockServer(handler(preview))
  renderApp('/iceri-aktar')
  await user.type(await screen.findByLabelText('Yapıştır'), 'x')
  await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
  const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
  await waitFor(() => expect(devam).toBeEnabled())
  await user.click(devam)
  await screen.findByRole('radiogroup', { name: 'Veri türü' })
  return { user, ...srv }
}
async function panoyaGit(preview?: unknown) {
  const r = await turAdiminaGit(preview)
  await r.user.click(screen.getByRole('button', { name: 'Sütunları eşle' }))
  await alanOdakliPano(r.user)
  await screen.findByRole('region', { name: 'Eşlemeyi çözmek için buraya bırakın' })
  return r
}
const sol = () => screen.getByRole('region', { name: 'Eşlemeyi çözmek için buraya bırakın' })
const onizle = () => screen.getByRole('button', { name: 'Önizle ve uygula' })

/** jsdom'da DataTransfer yok: sürükleme olaylarına düz nesne verilir. */
function dt() {
  const data: Record<string, string> = {}
  return {
    data,
    setData: (k: string, v: string) => void (data[k] = v),
    getData: (k: string) => data[k] ?? '',
    get types() {
      return Object.keys(data)
    },
    effectAllowed: 'all',
    dropEffect: 'move',
  }
}
function surukle(kaynak: HTMLElement, hedef: HTMLElement) {
  const d = dt()
  fireEvent.dragStart(kaynak, { dataTransfer: d })
  fireEvent.dragEnter(hedef, { dataTransfer: d })
  fireEvent.dragOver(hedef, { dataTransfer: d })
  fireEvent.drop(hedef, { dataTransfer: d })
  fireEvent.dragEnd(kaynak, { dataTransfer: d })
}

describe('T11C saf model', () => {
  const type = parseDataTypes(TYPES)[0]!
  const pre = parsePreview(PREVIEW)!

  it('panoBaslat: öneri onaysız gelir; kayıtlı eşlemeden başlığı birebir uyanlar onaylı, kalanlar öneri', () => {
    expect(panoBaslat(pre, type, null)).toEqual({ onay: {}, oneri: { 0: 'order_no', 1: 'supplier_name', 2: 'amount_excl_tax' } })
    const s = parseSablonlar(SABLONLAR)[0]!
    // "sip_no" katlamayla SIP_NO'ya uyar; VERGI NO dosyada yok
    expect(panoBaslat(pre, type, s)).toEqual({ onay: { 0: 'order_no', 3: 'currency' }, oneri: { 1: 'supplier_name', 2: 'amount_excl_tax' } })
    expect(type.fields.find((f) => f.key === 'proje')?.taninan).toBe(true)
    expect(pre.basliksiz).toEqual([false, false, false, false, true, false, false])
  })

  it('panoAta: dolu alana bırakılan sütun yerini alır, önceki serbest kalır; öneri ve onay çakışmaz', () => {
    const p = { onay: { 0: 'order_no' }, oneri: { 1: 'supplier_name' } }
    expect(panoAta(p, 3, 'supplier_name')).toEqual({ pano: { onay: { 0: 'order_no', 3: 'supplier_name' }, oneri: {} }, serbest: 1 })
    expect(panoAta(p, 3, 'order_no')).toEqual({ pano: { onay: { 3: 'order_no' }, oneri: { 1: 'supplier_name' } }, serbest: 0 })
    expect(panoAta(p, 1, '')).toEqual({ pano: { onay: { 0: 'order_no' }, oneri: {} }, serbest: null })
    expect(panoOnayla(p, [1])).toEqual({ onay: { 0: 'order_no', 1: 'supplier_name' }, oneri: {} })
  })

  it('enUyanTur: en çok alanı önerilen tür, zorunlusu eksik olsa da; öneri yoksa bestType', () => {
    const types = parseDataTypes(TYPES)
    // SA'da Tedarikçi Adı önerilmedi ama 2 alan önerildi; Talepler'in 2 zorunlusu tam ama 1'i önerildi
    expect(enUyanTur(types, { orders: { order_no: 0, amount_excl_tax: 2 }, requisitions: { req_no: 0, company_code: 1 } })).toBe('requisitions')
    expect(enUyanTur(types, { orders: { order_no: 0, amount_excl_tax: 2, currency: 3 }, requisitions: { req_no: 0, company_code: 1 } })).toBe('orders')
    expect(enUyanTur(types, {})).toBe('orders')
  })

  it('başlık uyumu sayıdır: kayıttaki başlıklardan dosyada birebir bulunanlar / kayıttaki eşleme sayısı', () => {
    const [yeni, eski] = parseSablonlar(SABLONLAR)
    expect(sablonUyumu(pre, yeni!)).toEqual({ bulunan: 2, toplam: 3 })
    expect(eski!.eskiBicim).toBe(1)
    expect(sablonUyumu(pre, eski!)).toEqual({ bulunan: 0, toplam: 1 })
  })
})

describe('T11C tür seçimi', () => {
  it('kartlar zorunluları ve serbest alan davranışını söyler; önerilen tür işaretli; kayıtlı eşleme uyumu mono sayı', async () => {
    await turAdiminaGit()
    const grup = screen.getByRole('radiogroup', { name: 'Veri türü' })
    expect(grup).toHaveTextContent('Siparişler')
    expect(grup).toHaveTextContent('önerilen')
    expect(grup).toHaveTextContent('6 alan kabul eder · 2 zorunlu')
    expect(grup).toHaveTextContent('Eşlenmeyen sütunlar bu türde saklanmaz') // Talepler
    const linkler = within(grup).getAllByRole('button', { name: /Boş şablon indir/ }).map((a) => a.getAttribute('data-url'))
    expect(linkler).toEqual(['/api/import/template/orders', '/api/import/template/requisitions'])
    const tablo = await screen.findByRole('grid', { name: 'Kayıtlı eşlemeler' })
    const satirlar = within(tablo).getAllByRole('row').slice(1)
    expect(satirlar[0]).toHaveTextContent('ERP dökümü')
    expect(satirlar[0]).toHaveTextContent('en uygun')
    expect(satirlar[0]).toHaveTextContent('2 / 3')
    expect(satirlar[1]).toHaveTextContent('0 / 1')
    expect(satirlar[1]).toHaveTextContent('eski biçimde')
    expect(within(satirlar[1]!).getByRole('button', { name: 'Kullan' })).toBeDisabled()
  })

  it('Kullan: kayıttan gelenler onaylı, başlık tahmini öneri olarak gelir', async () => {
    const { user } = await turAdiminaGit()
    const tablo = await screen.findByRole('grid', { name: 'Kayıtlı eşlemeler' })
    await user.click(within(tablo).getAllByRole('button', { name: 'Kullan' })[0]!)
    expect(within(tablo).getByRole('button', { name: 'Kullanılıyor' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Sütunları eşle' }))
    await alanOdakliPano(user)
    expect(await screen.findByTestId('esli-order_no')).toHaveTextContent('onaylı')
    expect(screen.getByTestId('esli-currency')).toHaveTextContent('onaylı')
    expect(screen.getByTestId('esli-supplier_name')).toHaveTextContent('öneri · onaylayın')
    expect(screen.getByTestId('pano-ozet')).toHaveTextContent('Kayıtlı eşleme: ERP dökümü')
  })

  it('serbest alan saklamayan tür: sütunlar "bu türde saklanmaz" diye adıyla', async () => {
    const { user } = await turAdiminaGit()
    await user.click(screen.getByRole('checkbox', { name: 'Talepler' }))
    await user.click(screen.getByRole('button', { name: 'Sütunları eşle' }))
    await alanOdakliPano(user)
    const s = await screen.findByTestId('sutun-6')
    expect(s).toHaveTextContent('ACIKLAMA')
    expect(s).toHaveTextContent('bu türde saklanmaz')
    expect(screen.getByTestId('pano-alt-bar')).toHaveTextContent('dolu sütun bu türde saklanmaz')
  })
})

describe('T11C eşleme panosu', () => {
  it('DAVRANIŞ: öneri onaysız uygulanmaz — Uygula kapalı ve nedeni yazılı; sunucuya yalnız onaylı eşleme gider', async () => {
    const { user, calls } = await panoyaGit()
    expect(screen.getByTestId('esli-order_no')).toHaveTextContent('öneri · onaylayın')
    expect(onizle()).toHaveAttribute('aria-disabled', 'true') // Tur 22C: kapalı ama odaklanır (neden ipucunda)
    expect(screen.getByTestId('uygula-engel')).toHaveTextContent('Uygula kapalı: 3 öneri onay bekliyor')
    await user.click(screen.getByRole('button', { name: 'Sipariş No önerisini onayla' }))
    await user.click(screen.getByRole('button', { name: 'Tedarikçi Adı önerisini onayla' }))
    await user.click(screen.getByRole('button', { name: 'Tutar (KDV Hariç) eşlemesini çöz' }))
    expect(onizle()).not.toHaveAttribute('aria-disabled')
    await user.click(onizle())
    await screen.findByText('Önce dene · hiçbir veri değişmedi')
    const apply = calls.filter((c) => c.path === '/api/import/paste/apply')
    expect(apply).toHaveLength(1)
    expect((apply[0]!.body as { mapping: unknown }).mapping).toEqual({ order_no: 0, supplier_name: 1 })
  })

  it('Tümünü onayla şüpheli öneriyi (başlık birebir değil) atlar; o satırdan tek tek onaylanır; grup düğmesi sayıyı yazar', async () => {
    const { user } = await panoyaGit()
    // Tur 22C istisna hali: şüpheli satır amber + rozet; neden (i) içinde (yazı aynen)
    const supheli = screen.getByTestId('esli-amount_excl_tax')
    expect(supheli).toHaveAttribute('data-tone', 'uyari')
    expect(within(supheli).getByTestId('suphe-cipi-amount_excl_tax')).toHaveTextContent('şüpheli')
    expect(screen.getByTestId('esli-order_no')).not.toHaveAttribute('data-tone') // normal satırda uyarı yok
    await user.click(within(supheli).getByRole('button', { name: 'Tutar (KDV Hariç): neden şüpheli' }))
    expect(screen.getByTestId('suphe-bilgi-amount_excl_tax')).toHaveTextContent('başlık alan adıyla birebir değil')
    await user.keyboard('{Escape}')
    expect(screen.getByRole('button', { name: 'Bu gruptaki 2 öneriyi onayla' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Tümünü onayla' }))
    expect(screen.getByTestId('esli-order_no')).toHaveTextContent('onaylı')
    expect(screen.getByTestId('esli-amount_excl_tax')).toHaveTextContent('öneri · onaylayın')
    expect(screen.getByTestId('uygula-engel')).toHaveTextContent('1 öneri onay bekliyor')
    await user.click(screen.getByRole('button', { name: 'Tutar (KDV Hariç) önerisini onayla' }))
    expect(screen.queryByTestId('uygula-engel')).not.toBeInTheDocument()
  })

  it('sürükle: sütun boş alana eşlenir; dolu alana bırakılan yerini alır, önceki "az önce serbest kaldı" ile döner; Geri al', async () => {
    const { user } = await panoyaGit()
    const doviz = screen.getByRole('group', { name: 'DOVIZ sütunu' })
    surukle(doviz, screen.getByTestId('hedef-currency'))
    expect(screen.getByTestId('esli-currency')).toHaveTextContent('onaylı')
    // ACIKLAMA'yı Sipariş No satırına (SIP_NO önerisi) bırak → SIP_NO serbest
    surukle(screen.getByRole('group', { name: 'ACIKLAMA sütunu' }), screen.getByTestId('esli-order_no'))
    expect(screen.getByTestId('esli-order_no')).toHaveTextContent('ACIKLAMA')
    const sip = within(sol()).getByRole('group', { name: 'SIP_NO sütunu' })
    expect(sip).toHaveTextContent('az önce serbest kaldı')
    const bildirim = screen.getByText(/→ Sipariş No eşlendi/).closest('[role="status"]')
    expect(bildirim).toHaveTextContent('“ACIKLAMA” → Sipariş No eşlendi; önceki “SIP_NO” serbest kaldı.')
    await user.click(screen.getByRole('button', { name: /Geri al/ }))
    expect(screen.getByTestId('esli-order_no')).toHaveTextContent('SIP_NO')
    expect(screen.getByTestId('esli-order_no')).toHaveTextContent('öneri · onaylayın')
    expect(screen.queryByText(/serbest kaldı\.$/)).not.toBeInTheDocument()
    // ters yön: eşlenen satırı sola sürüklemek eşlemeyi çözer
    surukle(screen.getByRole('group', { name: 'Para Birimi ← DOVIZ' }), sol())
    expect(screen.queryByTestId('esli-currency')).not.toBeInTheDocument()
    expect(screen.getByTestId('hedef-currency')).toBeInTheDocument()
  })

  it('Ctrl+Z çakışmayı geri alır; alanı sütunun üstüne sürüklemek de eşler (iki yön)', async () => {
    const { user } = await panoyaGit()
    surukle(screen.getByRole('group', { name: 'DOVIZ sütunu' }), screen.getByTestId('esli-supplier_name'))
    expect(within(sol()).getByRole('group', { name: 'CARI sütunu' })).toHaveTextContent('az önce serbest kaldı')
    await user.keyboard('{Control>}z{/Control}')
    expect(screen.getByTestId('esli-supplier_name')).toHaveTextContent('CARI')
    surukle(screen.getByRole('group', { name: 'Para Birimi alanı' }), within(sol()).getByRole('group', { name: 'DOVIZ sütunu' }))
    expect(screen.getByTestId('esli-currency')).toHaveTextContent('DOVIZ')
  })

  it('tıkla-tıkla: sütunu seç → sağda "Seçili sütunu buraya eşle" → alana tıkla; Esc vazgeçer', async () => {
    const { user } = await panoyaGit()
    await user.click(screen.getByRole('group', { name: 'DOVIZ sütunu' }))
    expect(screen.getByRole('group', { name: 'DOVIZ sütunu' })).toHaveAttribute('data-selected', 'true')
    expect(within(screen.getByTestId('hedef-currency')).getByRole('button', { name: 'Seçili sütunu buraya eşle' })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.getByRole('group', { name: 'DOVIZ sütunu' })).not.toHaveAttribute('data-selected')
    expect(screen.queryByRole('button', { name: 'Seçili sütunu buraya eşle' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('group', { name: 'DOVIZ sütunu' }))
    await user.click(within(screen.getByTestId('hedef-currency')).getByRole('button', { name: 'Seçili sütunu buraya eşle' }))
    expect(screen.getByTestId('esli-currency')).toHaveTextContent('onaylı')
  })

  it('klavye: sütuna odaklan + Enter seçer, alana odaklan + Enter eşler', async () => {
    const { user } = await panoyaGit()
    const doviz = screen.getByRole('group', { name: 'DOVIZ sütunu' })
    act(() => doviz.focus())
    await user.keyboard('{Enter}')
    expect(doviz).toHaveAttribute('data-selected', 'true')
    act(() => screen.getByRole('group', { name: 'Para Birimi alanı' }).focus())
    await user.keyboard('{Enter}')
    expect(screen.getByTestId('esli-currency')).toHaveTextContent('DOVIZ')
  })

  it('başlıksız sütun "saklanmaz" diye adıyla, boş sütun 0 değil "boş"; bağlantı eksikse sarı uyarı engellemez; ne açar ipucu', async () => {
    const { user } = await panoyaGit()
    const b = screen.getByTestId('sutun-4')
    expect(b).toHaveTextContent('5. sütun')
    expect(b).toHaveTextContent('başlıksız: saklanmaz · önizlemede 1 satır dolu')
    expect(within(b).queryByRole('combobox')).not.toBeInTheDocument()
    expect(screen.getByTestId('sutun-5')).toHaveTextContent('önizlemede boş')
    expect(screen.getByTestId('pano-alt-bar')).toHaveTextContent('1 başlıksız sütun saklanmaz (5. sütun)')
    await user.click(screen.getByRole('button', { name: 'Tümünü onayla' }))
    await user.click(screen.getByRole('button', { name: 'Tutar (KDV Hariç) önerisini onayla' }))
    expect(screen.getByTestId('baglanti-uyari')).toHaveTextContent('VKN/TCKN eşlenmedi: aynı tedarikçinin farklı adları birleşmez')
    expect(onizle()).not.toHaveAttribute('aria-disabled')
    const ipucu = within(screen.getByTestId('hedef-supplier_vkn')).getByRole('button', { name: 'VKN/TCKN ne açar' })
    expect(ipucu).toHaveAccessibleDescription(/kimlik tekrarını çözer/)
    expect(within(screen.getByTestId('hedef-proje')).getByText('tanınan')).toBeInTheDocument()
  })

  it('"Eşlemeyi kaydet": alan → başlık metniyle sunucuya kaydedilir (başlıksız sütun yok), sonra kuru çalıştırma', async () => {
    const { user, calls } = await panoyaGit()
    await user.click(screen.getByRole('button', { name: 'Tümünü onayla' }))
    await user.click(screen.getByRole('button', { name: 'Tutar (KDV Hariç) önerisini onayla' }))
    await user.click(screen.getByRole('checkbox', { name: 'Eşlemeyi kaydet' }))
    await user.type(screen.getByRole('textbox', { name: 'Kayıtlı eşleme adı' }), 'Deneme dökümü')
    await user.click(onizle())
    await screen.findByText('Önce dene · hiçbir veri değişmedi')
    const kayit = calls.filter((c) => c.path === '/api/settings/templates' && c.method === 'POST')
    expect(kayit).toHaveLength(1)
    expect(kayit[0]!.body).toEqual({ name: 'Deneme dökümü', data_type: 'orders', mapping: { order_no: 'SIP_NO', supplier_name: 'CARI', amount_excl_tax: 'NET' } })
  })

  it('60+ sütunda sol liste aranır', async () => {
    const headers = Array.from({ length: 64 }, (_, i) => (i === 0 ? 'SIP_NO' : `ALAN_${i}`))
    const genis = { ...PREVIEW, headers, preview_rows: [headers.map((_, i) => String(i))], suspect_mappings: {} }
    const { user } = await panoyaGit(genis)
    const ara = screen.getByRole('textbox', { name: 'Sütun ara' })
    await user.type(ara, 'alan_6')
    const adlar = within(sol()).getAllByRole('group').map((g) => g.getAttribute('aria-label'))
    expect(adlar).toEqual(['ALAN_6 sütunu', 'ALAN_60 sütunu', 'ALAN_61 sütunu', 'ALAN_62 sütunu', 'ALAN_63 sütunu'])
  })
})

describe('UndoNotice', () => {
  it('süre dolunca kapanır; Ctrl+Z metin kutusundayken tetiklenmez', async () => {
    let geri = 0
    let kapandi = 0
    const { unmount } = render(
      <>
        <input aria-label="kutu" />
        <UndoNotice message="bitti" seconds={0.05} onUndo={() => geri++} onDismiss={() => kapandi++} />
      </>,
    )
    const kutu = screen.getByRole('textbox', { name: 'kutu' })
    act(() => kutu.focus())
    fireEvent.keyDown(kutu, { key: 'z', ctrlKey: true })
    expect(geri).toBe(0)
    fireEvent.keyDown(document.body, { key: 'z', ctrlKey: true })
    expect(geri).toBe(1)
    await waitFor(() => expect(kapandi).toBe(1))
    unmount()
  })
})

describe('Tur 18E4: kayıtlı eşleme silme', () => {
  it('sil düğmesi → onay (geri alınamaz) → DELETE; liste yenilenir', async () => {
    let silindi = false
    const temel = handler()
    const user = userEvent.setup()
    const { calls } = mockServer((url, init) => {
      if (url.pathname === '/api/settings/templates/7' && init.method === 'DELETE') {
        silindi = true
        return { status: 200, body: { ok: true } }
      }
      if (url.pathname === '/api/settings/templates' && init.method === 'GET' && silindi) return { status: 200, body: SABLONLAR.slice(1) }
      return temel(url, init)
    })
    renderApp('/iceri-aktar')
    await user.type(await screen.findByLabelText('Yapıştır'), 'x')
    await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
    const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
    await waitFor(() => expect(devam).toBeEnabled())
    await user.click(devam)
    const tablo = await screen.findByRole('grid', { name: 'Kayıtlı eşlemeler' })
    await user.click(within(tablo).getByRole('button', { name: 'ERP dökümü kayıtlı eşlemesini sil' }))
    const pencere = await screen.findByRole('dialog', { name: 'Kayıtlı eşleme silinsin mi?' })
    expect(pencere).toHaveTextContent('Bu işlem geri alınamaz')
    expect(pencere).toHaveTextContent('yüklemelere ve verilere dokunulmaz')
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false)
    await user.click(within(pencere).getByTestId('sablon-sil-onay'))
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.path === '/api/settings/templates/7')).toBe(true))
    await waitFor(() => expect(within(screen.getByRole('grid', { name: 'Kayıtlı eşlemeler' })).queryByText('ERP dökümü')).toBeNull())
  })
})
