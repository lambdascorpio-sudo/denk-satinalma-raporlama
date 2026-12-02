/**
 * Tur 14F — Ayarlar › Veri yönetimi (mesaj13 m13-ayarlar-1440 B, m13-veri-akis-1280, m13-veri-390).
 * Sayılar yalnız sunucudan; onay metni sunucunun verdiği metin; yedek hatasında işlem yok; telefonda salt okunur.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'

const DURUM = {
  firmalar: [{ id: 3, code: 'U1', name: 'Uyd Firma' }],
  turler: [
    { tur: 'siparis', etiket: 'Siparişler', satir: 12 },
    { tur: 'talep', etiket: 'Talepler', satir: 0 },
    { tur: 'teklif', etiket: 'Teklifler', satir: 4 },
    { tur: 'cari', etiket: 'Borç / Alacak', satir: 0 },
  ],
  son_yedek: { name: 'procurement-20260929-010000-elle.db', created_at: '2026-09-29T01:00:00', size: 2048 },
  yedek_sayisi: 1,
  ilk_yonetici: { id: 1, username: 'admin' },
}
const SAYIM = {
  islem: 'sil',
  tablolar: [
    { tablo: 'purchase_orders', etiket: 'sipariş', satir: 2 },
    { tablo: 'order_items', etiket: 'sipariş kalemi', satir: 5 },
  ],
  geri_donen: [],
  listeler: { kalem: 1, liste: 1, adlar: ['Uyd liste'] },
  uyarilar: [],
  geri_alinamaz: [],
  toplam: 7,
  toplam_geri_donen: 0,
  onay_metni: 'Uyd Firma',
  uygulandi: false,
}

// Tur 53 P3: Yüklemeler listesi (son 5) — en yeni önce; #12 deneme, #11 son gerçek yükleme
const RUNS = {
  toplam: 12,
  sayfa: 1,
  adet: 5,
  kayitlar: [
    { id: 12, ts: '2026-09-29 10:00:00', kaynak_tur: 'excel', kaynak_ad: 'uyd-c.xlsx', data_type: 'orders', dry_run: true, satir: 3, eklenen: 3, guncellenen: 0 },
    { id: 11, ts: '2026-09-29 09:00:00', kaynak_tur: 'excel', kaynak_ad: 'uyd-b.xlsx', data_type: 'orders', dry_run: false, satir: 5, eklenen: 5, guncellenen: 0 },
    { id: 10, ts: '2026-09-28 09:00:00', kaynak_tur: 'excel', kaynak_ad: 'uyd-a.xlsx', data_type: 'orders', dry_run: false, satir: 4, eklenen: 4, guncellenen: 0 },
  ],
}

function handler(uygula: (body: unknown) => { status: number; body: unknown }): Handler {
  return (url, init) => {
    if (url.pathname === '/api/settings/veri/durum') return { status: 200, body: DURUM }
    if (url.pathname === '/api/settings/veri/sayim') return { status: 200, body: SAYIM }
    if (url.pathname === '/api/settings/veri/uygula') return uygula(JSON.parse(String(init.body)))
    if (url.pathname === '/api/settings/backups') return { status: 200, body: [] }
    if (url.pathname === '/api/auth/users') return { status: 200, body: [] }
    if (url.pathname === '/api/import/runs') return { status: 200, body: RUNS }
    return happyHandler(url, init)
  }
}

afterEach(() => vi.unstubAllGlobals())

async function sayimaKadar() {
  const user = userEvent.setup()
  renderApp('/ayarlar?bolum=veri-yonetimi')
  await user.click(await screen.findByRole('button', { name: 'Kapsam seç' }))
  await user.click(screen.getByRole('checkbox', { name: 'U1 · Uyd Firma' }))
  await user.click(screen.getByRole('button', { name: 'Deneme sayımı' }))
  expect(await screen.findByText('Deneme sayımı · hiçbir kayıt değişmedi')).toBeInTheDocument()
  return user
}

describe('Veri yönetimi', () => {
  // Tur 53 P3 (BİLEREK değişti): "Yükleme seç" kartı kalktı — geri al tek giriş, Yüklemeler listesinin son satırında;
  // kalan üç işlem Tehlikeli işlemler bölgesinde
  it('üç tehlikeli işlem ağırlık sırasıyla bölgede; her birinin kalanları yazılı; Geri al yalnız son gerçek yüklemede', async () => {
    mockServer(handler(() => ({ status: 500, body: {} })))
    renderApp('/ayarlar?bolum=veri-yonetimi')
    const bolge = await screen.findByRole('region', { name: 'Tehlikeli işlemler' })
    for (const ad of ['Kapsam seç', 'Veriyi komple sil…', 'Fabrika ayarlarına dön…']) {
      expect(await within(bolge).findByRole('button', { name: ad })).toBeEnabled()
    }
    expect(screen.queryByRole('button', { name: 'Yükleme seç' })).not.toBeInTheDocument()
    const geri = await screen.findAllByTestId('yukleme-geri-al')
    expect(geri).toHaveLength(1)
    expect(geri[0]!.closest('tr')).toHaveTextContent('#11')
    expect(screen.getByText(/Yalnız ilk yönetici: admin/)).toBeInTheDocument()
  })

  it('sil: sayım sunucudan → firma adıyla onay → uygula sayımı ve onayı gönderir → sonuçta "Bu yedekten geri dön"', async () => {
    const { calls } = mockServer(
      handler(() => ({ status: 200, body: { ...SAYIM, uygulandi: true, yedek: { name: 'procurement-20260929-020000-oncesi-sil.db', size: 4096 } } })),
    )
    const user = await sayimaKadar()
    const sayimCagrisi = calls.find((c) => c.path === '/api/settings/veri/sayim')
    expect(sayimCagrisi?.body).toEqual({ islem: 'sil', firmalar: [3], turler: ['siparis'] })
    expect(screen.getByText(/“Uyd liste”/)).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/api/settings/veri/uygula')).toBe(false)
    await user.click(screen.getByRole('button', { name: 'Devam: yedek ve onay' }))
    const sil = screen.getByRole('button', { name: '7 kaydı sil' })
    expect(sil).toBeDisabled()
    await user.type(screen.getByLabelText(/Onaylamak için firma adını yazın/), 'Uyd Firm')
    expect(sil).toBeDisabled()
    await user.type(screen.getByLabelText(/Onaylamak için firma adını yazın/), 'a')
    expect(sil).toBeEnabled()
    await user.click(sil)
    expect(await screen.findByText('7 kayıt silindi')).toBeInTheDocument()
    const u = calls.find((c) => c.path === '/api/settings/veri/uygula')
    expect(u?.body).toMatchObject({ islem: 'sil', onay: 'Uyd Firma', beklenen_toplam: 7, beklenen_geri_donen: 0 })
    await user.click(screen.getByRole('button', { name: 'Bu yedekten geri dön' }))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/ayarlar/veri/yedekler?yedek=procurement-20260929-020000-oncesi-sil.db'))
  })

  it('Tur 28-A: sil sonrası kalan tedarikçi sayıyla ve "başka veride kullanılıyor" diye söylenir (sayımda ve sonuçta)', async () => {
    const kalan = {
      ...SAYIM,
      kalan_ortak: [{ tablo: 'suppliers', etiket: 'tedarikçi', satir: 2, neden: 'başka veride kullanıldığı için kaldı (teklif 2)' }],
    }
    mockServer((url, init) =>
      url.pathname === '/api/settings/veri/sayim'
        ? { status: 200, body: kalan }
        : url.pathname === '/api/settings/veri/uygula'
          ? { status: 200, body: { ...kalan, uygulandi: true, yedek: { name: 'procurement-20261002-020000-oncesi-sil.db', size: 1 } } }
          : handler(() => ({ status: 500, body: {} }))(url, init),
    )
    const user = await sayimaKadar()
    expect(screen.getByTestId('vy-sayim-kalan')).toHaveTextContent('2 tedarikçi kalır — başka veride kullanılıyor')
    await user.click(screen.getByRole('button', { name: 'Devam: yedek ve onay' }))
    await user.type(screen.getByLabelText(/Onaylamak için firma adını yazın/), 'Uyd Firma')
    await user.click(screen.getByRole('button', { name: '7 kaydı sil' }))
    expect(await screen.findByTestId('vy-sonuc-kalan')).toHaveTextContent('2 tedarikçi kalır')
  })

  it('yedek alınamazsa: "Yedek alınamadı. İşlem çalışmadı." ve neden', async () => {
    mockServer(handler(() => ({ status: 507, body: { detail: 'Yedek alınamadı, işlem çalışmadı. Hiçbir kayıt değişmedi. Neden: disk dolu' } })))
    const user = await sayimaKadar()
    await user.click(screen.getByRole('button', { name: 'Devam: yedek ve onay' }))
    await user.type(screen.getByLabelText(/Onaylamak için firma adını yazın/), 'Uyd Firma')
    await user.click(screen.getByRole('button', { name: '7 kaydı sil' }))
    const kart = await screen.findByText('Yedek alınamadı. İşlem çalışmadı.')
    expect(kart.closest('[data-state="hata"]')).toHaveTextContent('disk dolu')
  })

  it('telefonda salt okunur: eylemler kapalı, nedeni yazılı; hiçbir sayım isteği atılmaz', async () => {
    const eslesen = ['(max-width: 767px)', '(max-width: 1023px)', '(max-width: 1279px)']
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: eslesen.includes(q), media: q, addEventListener: () => {}, removeEventListener: () => {} }))
    const { calls } = mockServer(handler(() => ({ status: 500, body: {} })))
    // 15C: işlem adresle açılırsa telefonda salt okunur deneme sayımı açılır (t15c testi); kart görünümü adressiz
    renderApp('/ayarlar?bolum=veri-yonetimi')
    expect(await screen.findByText('Telefonda salt okunur')).toBeInTheDocument()
    const dugmeler = screen.getAllByRole('button', { name: 'Masaüstünde' })
    expect(dugmeler).toHaveLength(3) // Tur 53 P3: geri al kartı kalktı (Yüklemeler listesinde)
    dugmeler.forEach((d) => expect(d).toBeDisabled())
    expect(screen.queryByRole('button', { name: 'Deneme sayımı' })).not.toBeInTheDocument()
    expect(calls.some((c) => c.path.startsWith('/api/settings/veri/sayim'))).toBe(false)
  })
})

describe('Tur 39 V1 — geçersiz tarih silme kapsamını genişletmez', () => {
  it('dolu ama geçersiz tarih: alan hatası, Deneme sayımı kapalı, sayım isteği gitmez', async () => {
    const { calls } = mockServer(handler(() => ({ status: 500, body: {} })))
    const user = userEvent.setup()
    renderApp('/ayarlar?bolum=veri-yonetimi')
    await user.click(await screen.findByRole('button', { name: 'Kapsam seç' }))
    await user.click(screen.getByRole('checkbox', { name: 'U1 · Uyd Firma' }))
    await user.type(screen.getByRole('textbox', { name: 'Başlangıç' }), '31022025')
    expect(screen.getByText('Geçersiz tarih (GG.AA.YYYY)')).toBeInTheDocument()
    const say = screen.getByRole('button', { name: 'Deneme sayımı' })
    expect(say).toBeDisabled()
    await user.click(say)
    expect(calls.some((c) => c.path === '/api/settings/veri/sayim')).toBe(false)
    await user.clear(screen.getByRole('textbox', { name: 'Başlangıç' }))
    expect(screen.queryByText('Geçersiz tarih (GG.AA.YYYY)')).toBeNull()
    expect(screen.getByRole('button', { name: 'Deneme sayımı' })).toBeEnabled()
  })

  it('tarihsiz sayımdan sonra yarım tarih yazılırsa Devam ve silme kapalı (tüm tarihler silinmez)', async () => {
    const { calls } = mockServer(handler(() => ({ status: 200, body: { ...SAYIM, uygulandi: true } })))
    const user = await sayimaKadar()
    await user.click(screen.getByRole('button', { name: 'Devam: yedek ve onay' }))
    await user.type(screen.getByLabelText(/Onaylamak için firma adını yazın/), 'Uyd Firma')
    expect(screen.getByRole('button', { name: '7 kaydı sil' })).toBeEnabled()
    await user.type(screen.getByRole('textbox', { name: 'Bitiş' }), '1501')
    expect(screen.getByText('Geçersiz tarih (GG.AA.YYYY)')).toBeInTheDocument()
    const sil = screen.getByRole('button', { name: '7 kaydı sil' })
    expect(sil).toBeDisabled()
    await user.click(sil)
    expect(calls.some((c) => c.path === '/api/settings/veri/uygula')).toBe(false)
  })
})

