/**
 * Tur 15C — Mesaj 13 kalanı: Veri yönetimi ilerlemesi (m13-veri-akis C) · telefonda salt okunur deneme sayımı
 * (m13-veri-390) · "Başlık satırını değiştir" ve hiçbir türe uymayan dosya (m13-tanima A/C) · anahtar çakışma satırı.
 * Sayılar yalnız sunucudan; sahte yüzde yok; "pencereyi kapatabilirsiniz" yazılmaz (PUAN karar 3). Veriler uydurmadır.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'

const DURUM = {
  firmalar: [{ id: 3, code: 'U1', name: 'Uyd Firma' }],
  turler: [
    { tur: 'siparis', etiket: 'Siparişler', satir: 12 },
    { tur: 'teklif', etiket: 'Teklifler', satir: 4 },
  ],
  son_yedek: null,
  yedek_sayisi: 0,
  ilk_yonetici: { id: 1, username: 'admin' },
}
const SAYIM = {
  islem: 'sil',
  tablolar: [
    { tablo: 'purchase_orders', etiket: 'sipariş', satir: 2 },
    { tablo: 'order_items', etiket: 'sipariş kalemi', satir: 5 },
  ],
  geri_donen: [],
  listeler: { kalem: 0, liste: 0, adlar: [] },
  uyarilar: [],
  geri_alinamaz: [],
  toplam: 7,
  toplam_geri_donen: 0,
  onay_metni: 'Uyd Firma',
  uygulandi: false,
}
const ILERLEME = {
  anahtar: 'x',
  islem: 'sil',
  durum: 'yurutuluyor',
  tablolar: [
    { tablo: 'purchase_orders', etiket: 'sipariş', beklenen: 2, islenen: 2, durum: 'tamam' },
    { tablo: 'order_items', etiket: 'sipariş kalemi', beklenen: 5, islenen: 0, durum: 'isleniyor' },
  ],
  geri_donen: [],
}

function veriHandler(ilerleme: { status: number; body: unknown }): Handler {
  return (url, init) => {
    if (url.pathname === '/api/settings/veri/durum') return { status: 200, body: DURUM }
    if (url.pathname === '/api/settings/veri/sayim') return { status: 200, body: SAYIM }
    if (url.pathname === '/api/settings/veri/ilerleme') return ilerleme
    if (url.pathname === '/api/settings/veri/uygula') return { status: 200, body: { ...SAYIM, uygulandi: true, yedek: { name: 'uyd-oncesi-sil.db', size: 10 } } }
    if (url.pathname === '/api/settings/backups') return { status: 200, body: [] }
    if (url.pathname === '/api/auth/users') return { status: 200, body: [] }
    return happyHandler(url, init)
  }
}

/** uygula isteğini elle bırakılana kadar bekletir (istek sürerken ilerleme okunur). */
function uygulaBeklet(fetchMock: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>) {
  let birak: () => void = () => {}
  const bekle = new Promise<void>((r) => {
    birak = r
  })
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).includes('/api/settings/veri/uygula')) await bekle
    return fetchMock(input, init)
  })
  return () => birak()
}

async function onayaKadar() {
  const user = userEvent.setup()
  renderApp('/ayarlar?bolum=veri-yonetimi')
  await user.click(await screen.findByRole('button', { name: 'Kapsam seç' }))
  await user.click(screen.getByRole('checkbox', { name: 'U1 · Uyd Firma' }))
  await user.click(screen.getByRole('button', { name: 'Deneme sayımı' }))
  await user.click(await screen.findByRole('button', { name: 'Devam: yedek ve onay' }))
  await user.type(screen.getByLabelText(/Onaylamak için firma adını yazın/), 'Uyd Firma')
  return user
}

afterEach(() => vi.unstubAllGlobals())

describe('Veri yönetimi ilerlemesi (m13-veri-akis C)', () => {
  it('istek sürerken sunucudaki tablo başına sayı gösterilir; anahtar uygula ile aynı; "kapatabilirsiniz" yazılmaz', async () => {
    const { calls, fetchMock } = mockServer(veriHandler({ status: 200, body: ILERLEME }))
    const birak = uygulaBeklet(fetchMock)
    const user = await onayaKadar()
    await user.click(screen.getByRole('button', { name: '7 kaydı sil' }))
    const kart = await screen.findByTestId('veri-ilerleme')
    await waitFor(() => expect(screen.getByText('Siliniyor · 2 / 7')).toBeInTheDocument())
    expect(kart).toHaveTextContent('sipariş · 2 / 2')
    expect(kart).toHaveTextContent('sipariş kalemi · 0 / 5 · işleniyor')
    expect(kart).toHaveTextContent('yarıda kesilirse hiçbir değişiklik kalmaz')
    expect(document.body.textContent).not.toMatch(/kapatabilirsiniz/i)
    expect(kart.textContent).not.toMatch(/%/)
    birak()
    expect(await screen.findByText('7 kayıt silindi')).toBeInTheDocument()
    const sorgu = calls.find((c) => c.path === '/api/settings/veri/ilerleme')
    const uyg = calls.find((c) => c.path === '/api/settings/veri/uygula')
    expect(new URLSearchParams(sorgu?.search).get('anahtar')).toBe((uyg?.body as { ilerleme_anahtari: string }).ilerleme_anahtari)
    expect(screen.queryByTestId('veri-ilerleme')).not.toBeInTheDocument()
  })

  it('ilerleme okunamazsa: sayım sırası "bekliyor", sayı uydurulmaz', async () => {
    const { fetchMock } = mockServer(veriHandler({ status: 404, body: { detail: 'Yok' } }))
    const birak = uygulaBeklet(fetchMock)
    const user = await onayaKadar()
    await user.click(screen.getByRole('button', { name: '7 kaydı sil' }))
    const kart = await screen.findByTestId('veri-ilerleme')
    expect(screen.getByText('İşlem sürüyor')).toBeInTheDocument()
    expect(kart).toHaveTextContent('sipariş · 0 / 2 · bekliyor')
    expect(kart).toHaveTextContent('henüz okunamadı')
    expect(screen.queryByRole('meter')).not.toBeInTheDocument()
    birak()
    expect(await screen.findByText('7 kayıt silindi')).toBeInTheDocument()
  })
})

describe('Telefonda Veri yönetimi (m13-veri-390)', () => {
  it('deneme sayımı okunur; yedek/onay/uygula kapalı ve nedeni yazılı; uygula isteği atılmaz', async () => {
    const eslesen = ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)']
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: eslesen.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
    const { calls } = mockServer(veriHandler({ status: 404, body: {} }))
    const user = userEvent.setup()
    renderApp('/ayarlar?bolum=veri-yonetimi')
    const gor = await screen.findAllByRole('button', { name: 'Deneme sayımını gör' })
    expect(gor).toHaveLength(3) // Tur 53 P3: geri al kartı kalktı (Yüklemeler listesinin son satırında)
    await user.click(gor[0]!)
    await user.click(screen.getByRole('checkbox', { name: 'U1 · Uyd Firma' }))
    await user.click(screen.getByRole('button', { name: 'Deneme sayımı' }))
    expect(await screen.findByText('Deneme sayımı · hiçbir kayıt değişmedi')).toBeInTheDocument()
    const kilit = screen.getByTestId('salt-okur-kilit')
    expect(within(kilit).getByRole('button', { name: 'Masaüstünde' })).toBeDisabled()
    expect(kilit).toHaveTextContent('masaüstünden yapılır')
    expect(screen.queryByRole('button', { name: 'Devam: yedek ve onay' })).not.toBeInTheDocument()
    expect(calls.some((c) => c.path === '/api/settings/veri/sayim')).toBe(true)
    expect(calls.some((c) => c.path === '/api/settings/veri/uygula')).toBe(false)
  })
})

// ── İçe aktarma: başlık satırı + hiçbir türe uymayan dosya ────────────────────

const TYPES = {
  orders: { label: 'Siparişler', fields: { order_no: { label: 'Sipariş No', required: true } } },
  quotes: { label: 'Teklifler', fields: { rfq_no: { label: 'Teklif No', required: true } } },
}
const DOSYA = (elle: boolean, bs: number) => ({
  baslik_satiri: bs,
  baslik_satir_sayisi: 1,
  basliklar: [],
  kanit: elle ? `${bs + 1}. satırı siz seçtiniz (otomatik öneri 4. satırdı)` : '4. satır: 3 metin hücresi',
  ust_satirlar: [{ satir: 0, metin: 'UYD RAPOR' }],
  ayiklanan: [],
  kontrol_toplami: [],
  uygulandi: true,
  elle,
  oneri_satiri: 3,
  ilk_satirlar: [
    { satir: 0, metin: 'UYD RAPOR' },
    { satir: 3, metin: 'Sipariş No · Tutar' },
    { satir: 4, metin: 'S-1 · 10' },
  ],
  parametreler: { baslik_satiri: bs, baslik_satir_sayisi: 1, ayikla: [] },
})
const ONIZLEME = {
  headers: ['Sipariş No', 'Tutar'],
  preview_rows: [['S-1', '10']],
  total_rows: 1,
  uyarilar: [],
  suggested_mappings: {},
  suspect_mappings: {},
  dosya: DOSYA(false, 3),
}

function iceHandler(ek: Record<string, unknown>, istekler: { otomatik: string | null; satir: string | null }[]): Handler {
  return (url, init) => {
    if (url.pathname === '/api/import/data-types') return { status: 200, body: TYPES }
    if (url.pathname === '/api/import/runs') return { status: 200, body: { toplam: 0, sayfa: 1, adet: 20, kayitlar: [] } }
    if (url.pathname === '/api/import/preview') {
      const fd = init.body as FormData
      const satir = fd.get('header_row') as string | null
      istekler.push({ otomatik: fd.get('otomatik_baslik') as string | null, satir })
      return { status: 200, body: { ...ONIZLEME, ...ek, ...(satir ? { headers: ['S-1', '10'], dosya: DOSYA(true, Number(satir)) } : {}) } }
    }
    return happyHandler(url, init)
  }
}

describe('İçe aktarma: başlık satırını değiştir (m13-tanima A/B)', () => {
  it('başka satır seçilir → önizleme otomatik_baslik=false + header_row ile yeniden istenir; seçim açıkça yazılır', async () => {
    const istekler: { otomatik: string | null; satir: string | null }[] = []
    mockServer(iceHandler({}, istekler))
    const user = userEvent.setup()
    renderApp('/iceri-aktar')
    await user.upload(await screen.findByLabelText('bilgisayardan seçin'), new File(['x'], 'uyd.xlsx'))
    const ozet = await screen.findByTestId('okuma-ozeti')
    await user.click(within(ozet).getByRole('button', { name: 'Başlık satırını değiştir' }))
    const secim = within(ozet).getByRole('combobox', { name: 'Başlık satırı' })
    expect(within(secim).queryByRole('option', { name: /^4\. satır/ })).not.toBeInTheDocument() // şu anki satır seçenek değil
    await user.selectOptions(secim, '4')
    await user.click(within(ozet).getByRole('button', { name: 'Bu satırla yeniden oku' }))
    await waitFor(() => expect(istekler).toEqual([{ otomatik: 'true', satir: null }, { otomatik: 'false', satir: '4' }]))
    const yeni = await screen.findByText('başlık satırını siz seçtiniz')
    expect(yeni).toBeInTheDocument()
    expect(screen.getByTestId('okuma-ozeti')).toHaveTextContent('5. satırı siz seçtiniz')
    await user.click(screen.getByRole('button', { name: 'Otomatik öneriye dön (4. satır)' }))
    await waitFor(() => expect(istekler.at(-1)).toEqual({ otomatik: 'true', satir: null }))
  })
})

describe('İçe aktarma: hiçbir türe uymayan dosya (m13-tanima C)', () => {
  it('"bilinen bir türe uymuyor" + her türün puanı ve nedeni; tür önceden seçilmez, elle seçilir', async () => {
    const oneri = {
      tur: 'orders',
      veri_turleri: ['orders'],
      puan: 12.5,
      emin: false,
      fark: 4,
      uymuyor: true,
      uyum_esigi: 20,
      kanit: ['dosyadaki 13 dolu sütunun 1\'i sipariş alanına düştü'],
      puanlar: { orders: 12.5, quotes: 8.5 },
      adaylar: [
        { tur: 'orders', veri_turleri: ['orders'], puan: 12.5, kanit: ['Uyd Grup → supplier_name (öneri)'] },
        { tur: 'quotes', veri_turleri: ['quotes'], puan: 8.5, kanit: ['dosyadaki 13 dolu sütunun 0\'i teklif alanına düştü'] },
      ],
    }
    mockServer(iceHandler({ veri_turu_onerisi: oneri, suggested_mappings: { orders: { order_no: 0 } } }, []))
    const user = userEvent.setup()
    renderApp('/iceri-aktar')
    await user.upload(await screen.findByLabelText('bilgisayardan seçin'), new File(['x'], 'uyd-ozet.xlsx'))
    await user.click(await screen.findByRole('button', { name: 'Devam: veri türü' }))
    const kart = await screen.findByTestId('tur-uymuyor')
    expect(screen.getByText('Bu dosya bilinen bir türe uymuyor')).toBeInTheDocument()
    expect(kart).toHaveTextContent('En yakın tür 13 puan; tür önerisi için en az 20 puan gerekir')
    const tablo = within(kart).getByRole('table', { name: 'Türlere uyum' })
    expect(tablo).toHaveTextContent('Uyd Grup → supplier_name (öneri)')
    expect(tablo).toHaveTextContent('Teklifler')
    expect(screen.queryByRole('button', { name: /^Onayla:/ })).not.toBeInTheDocument()
    expect(screen.getByText(/Başlıklardan tür önerilemedi/)).toBeInTheDocument() // başlık benzerliği de "önerilen" demez
    const sec = within(kart).getByRole('button', { name: 'Teklifler' })
    await user.click(sec)
    await waitFor(() => expect(sec.className).toMatch(/primary/))
  })
})

describe('Anahtar çakışması (T13K)', () => {
  const H = (body: unknown): Handler => (url, init) => (url.pathname === '/api/settings/anahtar-cakisma' ? { status: 200, body } : happyHandler(url, init))

  it('sayı > 0 → görünür satır + salt okur liste', async () => {
    mockServer(
      H({
        toplam: 1,
        ozet: { toplam: 1, tablolar: { purchase_orders: 1 } },
        kesildi: false,
        sinir: 200,
        kayitlar: [{ tur: 'Sipariş', tablo: 'purchase_orders', id: 12, numara: 'UYD-0012', anahtar: 'UYD12', firma_kod: 'U1', firma_ad: 'Uyd Firma', sahip_id: 5 }],
      }),
    )
    const user = userEvent.setup()
    renderApp('/ayarlar?bolum=veri-duzeltme')
    expect(await screen.findByText('Numarası çakışan 1 eski kayıt — anahtarsız bırakıldı')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Listeyi göster' }))
    const liste = screen.getByTestId('anahtar-cakisma-listesi')
    expect(liste).toHaveTextContent('UYD-0012')
    expect(liste).toHaveTextContent('#5')
    expect(within(liste).queryByRole('button')).not.toBeInTheDocument()
  })

  it('sayı 0 → satır yok', async () => {
    mockServer(H({ toplam: 0, ozet: null, kesildi: false, sinir: 200, kayitlar: [] }))
    renderApp('/ayarlar?bolum=veri-duzeltme')
    await screen.findAllByText('Veri düzeltme')
    expect(screen.queryByText(/anahtarsız bırakıldı/)).not.toBeInTheDocument()
  })

  it('Tur 15H: uyumsuz anahtar sayısı satıra ek metin olarak düşer', async () => {
    mockServer(H({ toplam: 1, uyumsuz: 3, ozet: null, kesildi: false, sinir: 200, kayitlar: [] }))
    renderApp('/ayarlar?bolum=veri-duzeltme')
    expect(await screen.findByTestId('anahtar-uyumsuz')).toHaveTextContent('Ayrıca 3 kaydın numara anahtarı')
  })

  it('Tur 15H: çakışma 0, uyumsuz > 0 → satır uyumsuz başlıkla görünür', async () => {
    mockServer(H({ toplam: 0, uyumsuz: 2, ozet: null, kesildi: false, sinir: 200, kayitlar: [] }))
    renderApp('/ayarlar?bolum=veri-duzeltme')
    expect(await screen.findByText('Numara anahtarı ham numarayla uyuşmayan 2 kayıt')).toBeInTheDocument()
  })
})
