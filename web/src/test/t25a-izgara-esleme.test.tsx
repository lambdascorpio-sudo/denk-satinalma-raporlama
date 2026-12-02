/**
 * Tur 25A (Mesaj 19) — eşleme doğrudan ızgarada: başlık üstünde alan seçici (öneriyle dolu) + tek satır işaret, zorunlu
 * şerit (eksik çip → aday sütun + seçici açılır), klavye (yazınca süzer, Enter uygular, Esc kapatır, Alt+↓ kart), hücre
 * denetimi (alan türünden, yalnız örnek satırlar), Alanlar listesi aynı durumu düzenler, geniş dosyada "Açık" görünüm +
 * şerit + sütun haritası + Eşlenmemiş süzgeci (varsayılan Sakla), başlıksız dosyada güven ≤ 2. Veriler uydurmadır.
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { alanOdakliPano, happyHandler, mockServer, renderApp, type Handler } from './harness'

const TYPES = {
  orders: {
    label: 'Uydurma Siparişler',
    fields: {
      order_no: { label: 'Sipariş No', required: true },
      supplier_name: { label: 'Tedarikçi Adı', required: true },
      quantity: { label: 'Miktar', required: false, kind: 'number' },
      order_date: { label: 'Sipariş Tarihi', required: true, kind: 'date' },
    },
  },
}
// A Sipariş No · B Poz · C Tedarikçi · D Mkt · E Tarih · F Not — E için öneri yok (zorunlu eksik), aday E (şüpheli aday)
const HEADERS = ['Sipariş No', 'Poz', 'Tedarikçi', 'Mkt', 'Tarih', 'Not']
const SATIRLAR = [
  ['S-1', '1', 'Uyd A', '12', '01.03.2025', 'x'],
  ['S-2', '2', 'Uyd B', 'on iki', 'abc', ''],
  ['S-3', '3', 'Uyd A', '8', '01.01.1975', 'y'],
]
const KART = (sutun: number, x: object) => ({ sutun, baslik: HEADERS[sutun], ortusme: null, doluluk: 100, farkli: 3, min: null, max: null, tarih_araligi: null, en_sik: [], desen: [], ...x })
const SIHIRBAZ = {
  tanima: { sutunlar: [KART(0, {}), KART(3, { min: 8, max: 12 }), KART(4, { tarih_araligi: { min: '2025-03-01', max: '2025-03-01', yer_tutucu: 1 } })], turler: {}, kesisim: null },
  ornek_satirlar: { ilk: SATIRLAR.map((d, i) => ({ sira: i + 1, degerler: d, toplam_satiri: false })), dagitik: [] },
  saglama: {
    carpim: { durum: 'yapilamadi', neden: 'Tutar sütunu yok' },
    yer_degistirme: null,
    tarih: { min: '2025-03-01', max: '2025-03-01', supheli: [{ sutun: 4, baslik: 'Tarih', deger: '1975-01-01', adet: 1, neden: 'yer_tutucu' }] },
    toplam: { dosya: 3, yazilacak: 3, dip_toplam_satiri: null, toplam_satiri: 0 },
  },
  kayit_karti: [],
  sihirbaz_veri_turu: 'orders',
}

function preview(ek: object = {}) {
  return {
    headers: HEADERS,
    preview_rows: SATIRLAR,
    total_rows: 3,
    uyarilar: [],
    baslik: { ilk_satir_baslik: true, zorlandi: false },
    suggested_mappings: { orders: { order_no: 0, supplier_name: 2, quantity: 3, order_date: null } },
    suspect_mappings: { orders: { order_date: { tur: 'kismi_eslesme', sutun: 4, baslik: 'Tarih', onerildi: false, neden: null } } },
    tur_onerisi: { tur: 'tam_kayit', data_type: 'orders', gerekce: 'x' },
    ...SIHIRBAZ,
    ...ek,
  }
}

function handler(body: object, types: object = TYPES): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/import/data-types':
        return { status: 200, body: types }
      case '/api/import/runs':
        return { status: 200, body: { toplam: 0, sayfa: 1, adet: 20, kayitlar: [] } }
      case '/api/import/paste/preview':
        return { status: 200, body }
    }
    return happyHandler(url, init)
  }
}

async function izgarayaGit(body: object, types: object = TYPES) {
  const user = userEvent.setup()
  mockServer(handler(body, types))
  renderApp('/iceri-aktar')
  await user.type(await screen.findByLabelText('Yapıştır'), 'x')
  await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
  const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
  await waitFor(() => expect(devam).toBeEnabled())
  await user.click(devam)
  await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
  await screen.findByTestId('izgara-tablo')
  return { user }
}

const secici = (i: number) => screen.getByTestId(`sutun-secici-${i}`)
const isaret = (i: number) => screen.getByTestId(`sutun-isaret-${i}`)

describe('Eşleme ızgarada (Tur 25A · Mesaj 19)', () => {
  it('seçiciler öneriyle dolu; altında kaynak + güven + tek işaret; varsayılan görünümde üç bölgeli pano kapalı', async () => {
    await izgarayaGit(preview())
    expect(secici(0)).toHaveAttribute('data-value', 'order_no')
    expect(secici(0)).toHaveTextContent('Sipariş No')
    expect(isaret(0)).toHaveTextContent('öneri')
    expect(within(isaret(0)).getByRole('img', { name: /güven [123]\/3/ })).toBeInTheDocument()
    // eşlenmemiş: kesik çerçeve "— eşleme yok —"; dolu sütun varsayılan SAKLANIR; zorunlu adayı şüpheli
    expect(secici(5)).toHaveTextContent('— eşleme yok —')
    expect(within(isaret(5)).getByText('saklanır')).toBeInTheDocument()
    expect(within(isaret(4)).getByText('şüpheli')).toHaveAttribute('data-tone', 'uyari')
    // sayı alanı (Miktar ← D): "on iki" sayı değil → kırmızı "1 hücre", hücrede köşe işareti + neden
    expect(within(isaret(3)).getByText('1 hücre')).toHaveAttribute('data-tone', 'tehlike')
    const tablo = screen.getByRole('table', { name: 'Dosya önizleme' })
    const hatali = within(tablo).getByText('on iki').closest('td')!
    expect(hatali).toHaveAttribute('data-hata', 'true')
    expect(hatali).toHaveAttribute('title', 'sayı değil')
    expect(screen.queryByTestId('pano-bolgeler')).toBeNull()
    expect(screen.getByRole('button', { name: 'Alan odaklı pano' })).toHaveAttribute('aria-expanded', 'false')
  })

  it('zorunlu şerit: eksik çip kırmızı → aday sütunun seçicisi açılır; yazınca süzer, Enter uygular; çip düzelir, Alanlar aynı durumu gösterir', async () => {
    const { user } = await izgarayaGit(preview())
    const serit = screen.getByTestId('zorunlu-serit')
    expect(serit).toHaveTextContent('Zorunlu 2/3')
    const cip = screen.getByTestId('zorunlu-cip-order_date')
    expect(cip).toHaveAttribute('data-eksik', 'true')
    expect(cip).toHaveAccessibleName(/aday E · Tarih/)
    await user.click(cip)
    const ara = await screen.findByRole('searchbox', { name: 'Alan ara' })
    expect(secici(4)).toHaveAttribute('aria-expanded', 'true')
    await user.type(ara, 'tarih')
    await user.keyboard('{Enter}')
    expect(secici(4)).toHaveAttribute('data-value', 'order_date')
    expect(screen.getByTestId('zorunlu-cip-order_date')).not.toHaveAttribute('data-eksik')
    expect(serit).toHaveTextContent('Zorunlu 3/3')
    // tarih alanı: "abc" okunamadı + yer tutucu (sunucunun saptadığı değer) → 2 hücre
    expect(within(isaret(4)).getByText('2 hücre')).toBeInTheDocument()
    const tablo = screen.getByRole('table', { name: 'Dosya önizleme' })
    expect(within(tablo).getByText('abc').closest('td')).toHaveAttribute('title', 'tarih olarak okunamadı')
    expect(within(tablo).getByText('01.01.1975').closest('td')!.getAttribute('title')).toMatch(/boş tarih yerine/)
    // iki görünüm tek durum: Alanlar listesinde aynı eşleme
    expect(within(screen.getByTestId('alan-satiri-order_date')).getByRole('combobox')).toHaveAttribute('data-value', '4')
  })

  it('Alanlar listesinden eşlemek ızgaradaki seçiciyi değiştirir; çözmek seçiciyi boşaltır', async () => {
    const { user } = await izgarayaGit(preview())
    await user.click(within(screen.getByTestId('alan-satiri-quantity')).getByRole('combobox'))
    await user.click(await screen.findByRole('option', { name: 'B · Poz' }))
    expect(secici(1)).toHaveAttribute('data-value', 'quantity')
    expect(secici(3)).toHaveTextContent('— eşleme yok —')
    await user.click(within(screen.getByTestId('alan-satiri-quantity')).getByRole('combobox'))
    await user.click(await screen.findByRole('option', { name: '— sütun yok —' }))
    expect(secici(1)).toHaveTextContent('— eşleme yok —')
  })

  it('klavye: Tab/Shift+Tab seçiciler arası, Esc kapatır, Alt+↓ kimlik kartını açar', async () => {
    const { user } = await izgarayaGit(preview())
    secici(0).focus()
    await user.tab()
    expect(secici(1)).toHaveFocus()
    await user.tab({ shift: true })
    expect(secici(0)).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(await screen.findByRole('searchbox', { name: 'Alan ara' })).toHaveFocus()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('searchbox', { name: 'Alan ara' })).toBeNull()
    expect(secici(0)).toHaveFocus()
    await user.keyboard('{Alt>}{ArrowDown}{/Alt}')
    expect(screen.getByTestId('sutun-karti')).toHaveTextContent('Sipariş No')
    expect(screen.queryByRole('searchbox', { name: 'Alan ara' })).toBeNull()
  })

  it('45 sütun: varsayılan "Açık" (eşli + şüpheli), ardışık eşlenmeyenler şeritte; harita 45 kutu; Eşlenmemiş süzgeci toplu Sakla / Yok say (Tur 35C: seçilebilir)', async () => {
    const H = Array.from({ length: 45 }, (_, i) => (i === 0 ? 'Sipariş No' : i === 2 ? 'Tedarikçi' : `Alan ${i}`))
    const satir = H.map((_, i) => `d${i}`)
    const { user } = await izgarayaGit(
      preview({ headers: H, preview_rows: [satir], tanima: { sutunlar: [], turler: {}, kesisim: null }, ornek_satirlar: { ilk: [{ sira: 1, degerler: satir }], dagitik: [] }, suspect_mappings: {}, suggested_mappings: { orders: { order_no: 0, supplier_name: 2 } } }),
    )
    const suz = screen.getByRole('radiogroup', { name: 'Sütun süzgeci' })
    // açık: A, C (eşli) + E (sunucu tarih yer tutucusu → şüpheli); arada kalanlar şerit
    expect(within(suz).getByRole('radio', { name: 'Açık 3' })).toHaveAttribute('aria-checked', 'true')
    expect(screen.getByRole('button', { name: 'B: 1 eşlenmemiş sütun — aç' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'D: 1 eşlenmemiş sütun — aç' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'F–AS: 40 eşlenmemiş sütun — aç' })).toBeInTheDocument()
    expect(screen.queryByTestId('sutun-secici-1')).toBeNull()
    expect(within(screen.getByTestId('sutun-haritasi')).getAllByRole('button')).toHaveLength(45)
    await user.click(screen.getByRole('button', { name: 'B: 1 eşlenmemiş sütun — aç' }))
    expect(screen.getByTestId('sutun-secici-1')).toBeInTheDocument()
    await user.click(within(suz).getByRole('radio', { name: 'Eşlenmemiş 43' }))
    const toplu = screen.getByTestId('toplu-eslenmemis')
    expect(within(toplu).getByRole('button', { name: /Sakla · 43/ })).toHaveAttribute('aria-pressed', 'true')
    // Tur 35C: toplu Yok say seçilebilir (sunucuya store_unmapped false); Sakla varsayılan, geri dönülebilir
    const yok = within(toplu).getByRole('button', { name: 'Yok say' })
    expect(yok).toBeEnabled()
    expect(yok).toHaveAttribute('aria-pressed', 'false')
    await user.click(yok)
    expect(within(toplu).getByRole('button', { name: 'Yok say' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(toplu).getByRole('button', { name: /Sakla · 43/ })).toHaveAttribute('aria-pressed', 'false')
    await user.click(within(toplu).getByRole('button', { name: /Sakla · 43/ }))
    expect(within(toplu).getByRole('button', { name: /Sakla · 43/ })).toHaveAttribute('aria-pressed', 'true')
  })

  it('başlıksız dosya: öneriler değerlerden, güven en çok 2 kademe', async () => {
    await izgarayaGit(preview({ baslik: { ilk_satir_baslik: false, zorlandi: false } }))
    for (const i of [0, 2, 3]) expect(Number(within(isaret(i)).getByRole('img').getAttribute('data-guven'))).toBeLessThanOrEqual(2)
    expect(screen.getByTestId('izgara-not')).toHaveTextContent('güven en çok 2')
  })
})

// Tur 25A EK (karar): hedef alanlar KAYNAĞINA göre üç grup — sayaç yalnız "Bu raporda beklenen"den; etiketler sunucudan
const TALEP_NOTU = 'Talep dökümü yüklüyse oradan gelir (dosyada varsa dosyadaki kullanılır)'
const TYPES_KAYNAK = {
  orders: {
    label: 'Uydurma Siparişler',
    fields: {
      ...TYPES.orders.fields,
      request_date: { label: 'Talep Tarihi', required: false, kaynak: 'baska_rapor', baska_rapor_turu: 'requisitions', kaynak_notu: TALEP_NOTU },
      invoice_date: { label: 'Fatura Tarihi', required: false, kaynak: 'baska_rapor', baska_rapor_turu: 'fatura_irsaliye', kaynak_notu: 'Fatura/irsaliye raporunda' },
      approval_to_order_days: { label: 'Çevirme Gün Sayısı', required: false, kaynak: 'hesaplanir', kaynak_notu: 'Tarihlerden hesaplanır; hazır sütun varsa yedek' },
    },
  },
}

describe('Alanlar listesi kaynağa göre gruplanır (Tur 25A EK)', () => {
  it('parseDataTypes: kaynak/etiket/rapor türü okunur; eksik ya da bilinmeyen kaynak "dosya" sayılır', async () => {
    const { parseDataTypes } = await import('../pages/iceriAktar/veri')
    const [t] = parseDataTypes({ ...TYPES_KAYNAK, orders: { ...TYPES_KAYNAK.orders, fields: { ...TYPES_KAYNAK.orders.fields, x: { label: 'X', kaynak: 'uydurma' } } } })
    const f = (k: string) => t!.fields.find((a) => a.key === k)!
    expect(f('order_no').kaynak).toBe('dosya')
    expect(f('x').kaynak).toBe('dosya')
    expect(f('request_date')).toMatchObject({ kaynak: 'baska_rapor', baskaRaporTuru: 'requisitions', kaynakNotu: TALEP_NOTU })
    expect(f('approval_to_order_days')).toMatchObject({ kaynak: 'hesaplanir', baskaRaporTuru: null })
  })

  it('üç grup: beklenen açık, başka rapor + hesaplanır katlanmış; "N kaldı" yalnız beklenenden; Zorunlu ve Analiz açar sayaçları değişmez', async () => {
    const { user } = await izgarayaGit(preview(), TYPES_KAYNAK)
    // eşlenmemiş: Sipariş Tarihi (beklenen) + Talep Tarihi, Fatura Tarihi (başka rapor) + Çevirme (hesaplanır) → yalnız 1 kaldı
    expect(screen.getByTestId('kalan-alan')).toHaveTextContent('1 alan kaldı')
    const liste = screen.getByTestId('alanlar-listesi')
    const beklenen = within(liste).getByTestId('alan-grubu-dosya')
    expect(beklenen).toHaveTextContent('Bu raporda beklenen')
    expect(within(beklenen).getByTestId('alan-grubu-kalan')).toHaveTextContent('1 kaldı')
    expect(within(beklenen).getByTestId('alan-satiri-order_date')).toBeInTheDocument()
    const baska = within(liste).getByRole('button', { name: /Başka rapordan gelir/ })
    const hesap = within(liste).getByRole('button', { name: /Hesaplanır/ })
    expect(baska).toHaveAttribute('aria-expanded', 'false')
    expect(baska).toHaveTextContent('2')
    expect(hesap).toHaveAttribute('aria-expanded', 'false')
    expect(hesap).toHaveTextContent('1')
    expect(within(liste).queryByTestId('alan-satiri-request_date')).toBeNull()
    await user.click(baska)
    expect(baska).toHaveAttribute('aria-expanded', 'true')
    expect(within(liste).getByTestId('alan-satiri-request_date')).toHaveTextContent(TALEP_NOTU)
    expect(within(liste).getByTestId('alan-satiri-invoice_date')).toHaveTextContent('Fatura/irsaliye raporunda')
    await user.click(hesap)
    expect(within(liste).getByTestId('alan-satiri-approval_to_order_days')).toHaveTextContent('Tarihlerden hesaplanır; hazır sütun varsa yedek')
    // başka rapordan gelen alan dosyada varsa yine eşlenebilir; sayaç değişmez
    await user.click(within(screen.getByTestId('alan-satiri-request_date')).getByRole('combobox'))
    await user.click(await screen.findByRole('option', { name: 'F · Not' }))
    expect(secici(5)).toHaveAttribute('data-value', 'request_date')
    expect(screen.getByTestId('kalan-alan')).toHaveTextContent('1 alan kaldı')
    // Zorunlu şerit ve "Analiz açar" (eski gruplama) aynen
    expect(screen.getByTestId('zorunlu-serit')).toHaveTextContent('Zorunlu 2/3')
    expect(screen.getByTestId('pano-ozet')).toHaveTextContent(/Zorunlu\s*2 \/ 3/)
    expect(screen.getByTestId('pano-ozet')).toHaveTextContent(/Analiz açar\s*2 \/ 4/)
    await alanOdakliPano(user)
    // alan odaklı panonun Hedef alanlar listesi de aynı gruplama: sayaç yalnız beklenenden, diğerleri katlanmış
    const sag = screen.getByRole('region', { name: 'Hedef alanlar' })
    expect(within(sag).getByTestId('hedef-kalan')).toHaveTextContent('1 kaldı')
    expect(within(sag).getByTestId('hedef-order_date')).toBeInTheDocument()
    expect(within(sag).queryByTestId('hedef-invoice_date')).toBeNull()
    const sagBaska = within(sag).getByRole('button', { name: /Başka rapordan gelir/ })
    expect(sagBaska).toHaveTextContent('1') // Talep Tarihi artık eşli; yalnız Fatura Tarihi kaldı
    await user.click(sagBaska)
    expect(within(sag).getByTestId('hedef-invoice_date')).toHaveTextContent('Fatura/irsaliye raporunda')
  })
})
