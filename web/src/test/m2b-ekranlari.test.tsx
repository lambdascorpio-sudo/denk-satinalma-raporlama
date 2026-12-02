/**
 * Tur 4 M2-b: Giriş / şifre kapısı · Ayarlar (kullanıcı, firma yetkisi, yedek, eşik, kategori, denetim) · İçeri Aktar.
 * Sahte sunucu (harness.mockServer): eşleşmeyen istek 404; her istek kaydedilir.
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, happyHandler, mockServer, renderApp, type Handler, alanOdakliPano } from './harness'
import { fmtTs } from '../pages/yonetim/istek'
import { parseBackups, silmeOzeti } from '../pages/ayarlar/Yedekler'

const dataCalls = (calls: { path: string }[]) => calls.filter((c) => !c.path.startsWith('/api/auth/'))

const USERS = [
  { id: 1, username: 'admin', role: 'admin', is_active: 1, created_at: '2026-09-01 10:00:00', all_companies: true, firmalar: [] },
  { id: 2, username: 'veli', role: 'viewer', is_active: 1, created_at: '2026-09-20 09:30:00', all_companies: true, firmalar: [] },
]
const BACKUPS = [
  { name: 'yedek-2026-09-25.db', created_at: '2026-09-25T18:40:00', reason: 'elle', size: 3_100_000 },
  { name: 'yedek-2026-09-15.db', created_at: '2026-09-15T09:12:00', reason: 'ice-aktarma-orders', size: 3_000_000 },
]
const TREE = {
  tree: [
    {
      id: 10, name: 'GA', parent_id: null, kind: 'kod-oneki', name_source: 'kod', total_products: 5, total_spend: 600, total_spend_pct: 60,
      children: [{ id: 11, name: 'Taze <b>ürün</b>', parent_id: 10, kind: 'veri', name_source: 'veri', total_products: 3, total_spend: 400, total_spend_pct: 40, children: [] }],
    },
  ],
  uncategorized: { products: 2, spend: 400, spend_pct: 40 },
  total_spend: 1000, products: 7, manual_assignments: 0, pending_changes: 1, keywords_warning: null,
  basis: { missing_amount_items: 0 },
}

function adminHandler(extra: Handler = () => undefined): Handler {
  return (url, init) => {
    const x = extra(url, init)
    if (x) return x
    switch (url.pathname) {
      case '/api/auth/users':
        return { status: 200, body: USERS }
      case '/api/settings/backups':
        return { status: 200, body: BACKUPS }
      case '/api/settings/':
        return { status: 200, body: { analiz_gecikme_esik_gun: '90' } }
      case '/api/categories/':
        return { status: 200, body: TREE }
      case '/api/settings/denetim':
        return { status: 200, body: { toplam: 1, sayfa: 1, boyut: 50, kayitlar: [{ id: 1, ts: '2026-09-25 10:00:00', username: 'admin', ip: '127.0.0.1', action: 'giris', target: null, detail: { a: '<img src=x>' }, ok: true }] } }
    }
    return happyHandler(url, init)
  }
}

describe('Giriş ve şifre kapısı', () => {
  it('must_change_password=true: Ayarlar ve İçeri Aktar adresinde de hiçbir veri ucu istenmez', async () => {
    for (const path of ['/ayarlar', '/iceri-aktar', '/ozet']) {
      const { calls } = mockServer((url) =>
        url.pathname === '/api/auth/me' ? { status: 200, body: { ...ADMIN, must_change_password: true } } : undefined,
      )
      const view = renderApp(path)
      expect(await screen.findByRole('heading', { name: 'Şifrenizi değiştirin' })).toBeInTheDocument()
      expect(screen.getByRole('list', { name: 'Şifre kuralları' })).toBeInTheDocument()
      expect(screen.queryByRole('navigation', { name: 'Ana gezinme' })).not.toBeInTheDocument()
      expect(dataCalls(calls)).toEqual([])
      view.unmount()
    }
  })

  it('şifre kuralları canlı işaretlenir', async () => {
    const user = userEvent.setup()
    mockServer((url) => (url.pathname === '/api/auth/me' ? { status: 200, body: { ...ADMIN, must_change_password: true } } : undefined))
    renderApp('/ozet')
    await user.type(await screen.findByLabelText('Mevcut şifre'), 'eski-sifre')
    await user.type(screen.getByLabelText('Yeni şifre'), 'Yeni-Sifre-2026')
    const rules = screen.getByRole('list', { name: 'Şifre kuralları' })
    expect(within(rules).getByText('En az 8 karakter').closest('li')).toHaveAttribute('data-ok', 'true')
    expect(within(rules).getByText('İki alan aynı').closest('li')).toHaveAttribute('data-ok', 'false')
    await user.type(screen.getByLabelText('Yeni şifre (tekrar)'), 'Yeni-Sifre-2026')
    expect(within(rules).getByText('İki alan aynı').closest('li')).toHaveAttribute('data-ok', 'true')
  })

  it('kilit (429): sunucunun metni kilit durumuyla gösterilir, veri ucu çağrılmaz', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 401, body: { detail: 'x' } }
      if (url.pathname === '/api/auth/login') return { status: 429, body: { detail: 'Çok fazla hatalı deneme — bu hesap bu cihazdan 15 dakika kilitli' } }
      return undefined
    })
    renderApp('/ozet')
    await user.type(await screen.findByLabelText('Kullanıcı adı'), 'admin')
    await user.type(screen.getByLabelText('Şifre'), 'yanlis')
    await user.click(screen.getByRole('button', { name: 'Giriş yap' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('15 dakika kilitli')
    expect(alert).toHaveAttribute('data-state', 'kilitli')
    expect(dataCalls(calls)).toEqual([])
  })

  it('boş form: istek atılmadan uyarı', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer((url) => (url.pathname === '/api/auth/me' ? { status: 401, body: { detail: 'x' } } : undefined))
    renderApp('/ozet')
    await user.click(await screen.findByRole('button', { name: 'Giriş yap' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Kullanıcı adı ve şifre gerekli')
    expect(calls.some((c) => c.path === '/api/auth/login')).toBe(false)
  })
})

describe('Ayarlar', () => {
  it('izleyici: Ayarlar ekranı görünmez, ayar/kullanıcı/yedek ucu çağrılmaz', async () => {
    const { calls } = mockServer((url, init) =>
      url.pathname === '/api/auth/me' ? { status: 200, body: { ...ADMIN, role: 'viewer' } } : adminHandler()(url, init),
    )
    renderApp('/ayarlar?bolum=yedekler')
    expect(await screen.findByText('Bu sayfa için yönetici yetkisi gerekli.')).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Ayarlar bölümleri' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Ayarlar' })).not.toBeInTheDocument()
    expect(calls.some((c) => c.path.startsWith('/api/settings') || c.path === '/api/auth/users' || c.path.startsWith('/api/categories'))).toBe(false)
  })

  // Tur 32-B (mesaj22): firma erişimi kullanıcı panelinden yetki PROFİLİNE taşındı. Panelde ayrı firma seçicisi yok;
  // kapsam tek profil seçimiyle değişir (PUT /users/{id}/profil, açık profile_id). Firma kapsamı testi: t32b-yetki-profilleri.
  it('firma yetkisi: panelde firma seçicisi yok; profil seçimi açık profile_id gövdesiyle doğru kullanıcıya gider', async () => {
    const user = userEvent.setup()
    const PROFILLER = {
      ekran_toplam: 12,
      profiller: [
        { id: 1, ad: 'Yönetici', tur: 'yerlesik', yerlesik: 'yonetici', yonetici: true, kullanicilar: [], ekranlar: [], ozel_anahtarlar: [], kurallar: [], firmalar: [], tum_firmalar: true, tum_siparis_tipleri: true, siparis_tipleri: [], ekran_sayisi: 12 },
        { id: 2, ad: 'İzleyici', tur: 'yerlesik', yerlesik: 'izleyici', yonetici: false, kullanicilar: [], ekranlar: [], ozel_anahtarlar: [], kurallar: [], firmalar: [], tum_firmalar: true, tum_siparis_tipleri: true, siparis_tipleri: [], ekran_sayisi: 10 },
        { id: 7, ad: 'Beş firması', tur: 'normal', yerlesik: null, yonetici: false, kullanicilar: [], ekranlar: [], ozel_anahtarlar: [], kurallar: [], firmalar: [{ id: 5, ad: 'Beş Ltd.' }], tum_firmalar: false, tum_siparis_tipleri: true, siparis_tipleri: [], ekran_sayisi: 3 },
      ],
    }
    const { calls } = mockServer(
      adminHandler((url, init) =>
        url.pathname === '/api/auth/profiller'
          ? { status: 200, body: PROFILLER }
          : url.pathname === '/api/auth/users/2/profil' && init.method === 'PUT'
            ? { status: 200, body: { ok: true, profile_id: 7, role: 'viewer' } }
            : undefined,
      ),
    )
    renderApp('/ayarlar/erisim/kullanicilar')
    const table = await screen.findByRole('grid', { name: 'Kullanıcılar' })
    await user.click(within(table).getByRole('button', { name: 'veli' }))
    const secici = await screen.findByRole('combobox', { name: 'Profil' })
    expect(screen.queryByRole('button', { name: 'Firma erişimini kaydet' })).not.toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: /Tüm firmalar/ })).not.toBeInTheDocument()
    await waitFor(() => expect(within(secici).getAllByRole('option').length).toBeGreaterThan(2))
    await user.selectOptions(secici, '7')
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    expect(calls.filter((c) => c.method === 'PUT')).toEqual([expect.objectContaining({ path: '/api/auth/users/2/profil', body: { profile_id: 7 } })])
    expect(await screen.findByText('Profil: Beş firması')).toBeInTheDocument()
  })

  it('kullanıcılar: boş liste ve hata durumu', async () => {
    mockServer(adminHandler((url) => (url.pathname === '/api/auth/users' ? { status: 200, body: [] } : undefined)))
    const v = renderApp('/ayarlar/erisim/kullanicilar')
    expect(await screen.findByText('Kullanıcı yok')).toBeInTheDocument()
    v.unmount()
    mockServer(adminHandler((url) => (url.pathname === '/api/auth/users' ? { status: 500, body: { detail: 'veritabanı kilitli' } } : undefined)))
    renderApp('/ayarlar/erisim/kullanicilar')
    const err = await screen.findByText('Kullanıcılar alınamadı')
    expect(err.closest('[data-state="hata"]')).toHaveTextContent('veritabanı kilitli')
    expect(screen.getByRole('button', { name: 'Tekrar dene' })).toBeInTheDocument()
  })

  // Tur 53 P3 (BİLEREK değişti): geri yükleme diyalogda değil Tehlikeli işlemler bölgesinde; "anladım" + yedeğin adını
  // yazmak zorunlu (Mesaj 38: seç → sunucu kaydı → ad yaz → otomatik yedek + işlem). Odak diyaloğu yok.
  it('yedek geri yükleme: tehlike bölgesinde, ad + "anladım" olmadan düğme kapalı; Vazgeç istek atmaz', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(adminHandler())
    renderApp('/ayarlar?bolum=yedekler')
    const table = await screen.findByRole('grid', { name: 'Yedekler' })
    expect(within(table).getByText('en yeni')).toBeInTheDocument()
    // Tur 18E3: en yeni yedek de geri yüklenir — her satırda bir düğme; burada daha eski yedek
    expect(within(table).getAllByRole('button', { name: 'Geri yükle' })).toHaveLength(within(table).getAllByRole('row').length - 1)
    await user.click(within(table).getAllByRole('button', { name: 'Geri yükle' }).at(-1)!)
    const dlg = await screen.findByTestId('yedek-geri-yukle')
    expect(dlg.closest('[aria-label="Tehlikeli işlemler"]')).not.toBeNull()
    const ad = (within(dlg).getByRole('combobox') as HTMLSelectElement).value
    expect(ad).not.toBe('')
    expect(within(dlg).getByRole('button', { name: 'Yedeğe dön' })).toBeDisabled()
    expect(dlg).toHaveTextContent('Kullanıcılar, oturumlar ve denetim kaydı korunur')
    await user.click(within(dlg).getByRole('checkbox'))
    expect(within(dlg).getByRole('button', { name: 'Yedeğe dön' })).toBeDisabled() // ad yazılmadı
    await user.type(within(dlg).getByRole('textbox'), ad)
    expect(within(dlg).getByRole('button', { name: 'Yedeğe dön' })).toBeEnabled()
    await user.click(within(dlg).getByRole('button', { name: 'Vazgeç' }))
    expect(within(dlg).queryByRole('button', { name: 'Yedeğe dön' })).not.toBeInTheDocument()
    expect(calls.some((c) => c.path.includes('/restore'))).toBe(false)
  })

  it('yedekler: boş ve hata durumu', async () => {
    mockServer(adminHandler((url) => (url.pathname === '/api/settings/backups' ? { status: 200, body: [] } : undefined)))
    const v = renderApp('/ayarlar?bolum=yedekler')
    expect(await screen.findByText('Henüz yedek yok')).toBeInTheDocument()
    v.unmount()
    mockServer(adminHandler((url) => (url.pathname === '/api/settings/backups' ? { status: 500, body: { detail: 'disk' } } : undefined)))
    renderApp('/ayarlar?bolum=yedekler')
    expect(await screen.findByText('Yedekler alınamadı')).toBeInTheDocument()
  })

  // Tur 53 P1 (Mesaj 38): Analiz eşikleri → Hesap kuralları; değer ve varsayılan uçtan (GET /api/ayarlar/kurallar), eski
  // "ayarlanmamış · sunucu varsayılanı" belirsizliği yerine varsayılan sayı olarak; kayıt satır altı onayla aynı PUT.
  it('analiz eşikleri (Hesap kuralları): değer/varsayılan uçtan, okunamayan değer uydurulmaz; kayıt PUT /api/settings/{key} {value}', async () => {
    const user = userEvent.setup()
    const k = (anahtar: string, ad: string, deger: unknown, varsayilan: unknown, ek: Record<string, unknown> = {}) => ({
      anahtar, konu: 'teslim', konu_adi: 'Teslim', ad, aciklama: null, birim: 'gün', tur: 'tamsayi', min: 0, maks: null, kullanan: [],
      deger, varsayilan, varsayilandan_farkli: deger === null ? null : deger !== varsayilan, degerler_farkli: false, okuma_hatasi: null,
      firma_istisnasi: null, son_degisiklik: { durum: 'kayit_yok', kayit_baslangic: null },
      anahtarlar: [{ anahtar, depo: 'settings', deger, varsayilan, kayitli: false }], ...ek,
    })
    const KR = { toplam: 2, denetim_baslangic: null, konular: [{ anahtar: 'teslim', ad: 'Teslim', kural_sayisi: 2 }],
      kurallar: [k('analiz_gecikme_esik_gun', 'Gecikme sınırı', 90, 90), k('analiz_gec_fatura_esik_gun', 'Geç fatura sınırı', null, 30, { okuma_hatasi: 'bozuk değer' })] }
    const { calls } = mockServer(adminHandler((url, init) =>
      url.pathname === '/api/ayarlar/kurallar' ? { status: 200, body: KR }
        : url.pathname.startsWith('/api/settings/analiz_') && init.method === 'PUT' ? { status: 200, body: { ok: true } } : undefined))
    renderApp('/ayarlar?bolum=esikler')
    const g = await screen.findByTestId('kural-analiz_gecikme_esik_gun')
    expect(within(g).getByTestId('kural-deger')).toHaveTextContent('90 gün')
    const f = screen.getByTestId('kural-analiz_gec_fatura_esik_gun')
    expect(within(f).getByTestId('kural-deger')).toHaveTextContent('okunamadı')
    expect(within(f).getByTestId('kural-deger').textContent).not.toMatch(/\d/)
    await user.click(within(f).getByRole('button', { name: 'Değiştir' }))
    await user.type(screen.getByLabelText(/Geç fatura sınırı yeni değer/), '45')
    await user.click(within(screen.getByTestId('kural-onay-analiz_gec_fatura_esik_gun')).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')).toMatchObject({ path: '/api/settings/analiz_gec_fatura_esik_gun', body: { value: '45' } }))
  })

  it('kategoriler: karar cümlesi + ağaç, ad HTML basılmaz; hata durumu', async () => {
    const user = userEvent.setup()
    mockServer(adminHandler())
    const v = renderApp('/ayarlar?bolum=kategoriler')
    expect(await screen.findByTestId('karar-cumlesi')).toHaveTextContent('%60,0’i 2 kategoride')
    const table = screen.getByRole('table', { name: 'Kategori ağacı' })
    expect(within(table).getByText('ad verilmedi')).toBeInTheDocument()
    await user.click(within(table).getByRole('button', { name: 'GA alt kategorilerini göster' }))
    expect(within(table).getByText('Taze <b>ürün</b>')).toBeInTheDocument()
    expect(table.querySelector('b')).toBeNull()
    // Tur 53 P4: sağ bölme artık kategorisiz ürün LİSTESİ (P0b ucu); uç yanıt vermezse "veri yok", 0 değil (ayrıntı m38-tanim)
    expect(await screen.findByText('Kategorisiz ürün listesi alınamadı · veri yok')).toBeInTheDocument()
    v.unmount()
    mockServer(adminHandler((url) => (url.pathname === '/api/categories/' ? { status: 503, body: { detail: 'meşgul' } } : undefined)))
    renderApp('/ayarlar?bolum=kategoriler')
    expect(await screen.findByText('Kategoriler alınamadı')).toBeInTheDocument()
  })

  it('denetim kaydı: ayrıntı düz metin, boş süzgeç durumu', async () => {
    mockServer(adminHandler())
    const v = renderApp('/ayarlar?bolum=denetim')
    const table = await screen.findByRole('table', { name: 'Denetim kaydı' })
    expect(within(table).getByText('{"a":"<img src=x>"}')).toBeInTheDocument()
    expect(table.querySelector('img')).toBeNull()
    v.unmount()
    mockServer(adminHandler((url) => (url.pathname === '/api/settings/denetim' ? { status: 200, body: { toplam: 0, kayitlar: [] } } : undefined)))
    renderApp('/ayarlar?bolum=denetim')
    expect(await screen.findByText('Bu süzgeçle kayıt yok')).toBeInTheDocument()
  })
})

const TYPES = {
  orders: {
    label: 'Siparişler',
    fields: {
      order_no: { label: 'Sipariş No', required: true },
      supplier_name: { label: 'Tedarikçi Adı', required: true },
      amount_excl_tax: { label: 'Tutar (KDV Hariç)', required: false },
    },
  },
}
const PASTE_PREVIEW = {
  headers: ['SIP_NO', 'TEDARIKCI', 'TUTAR', 'NOT'],
  preview_rows: [['1', 'A', '10', 'acil']],
  total_rows: 3,
  uyarilar: [],
  baslik: { ilk_satir_baslik: true, zorlandi: false },
  suggested_mappings: { orders: { order_no: 0, supplier_name: 1, amount_excl_tax: 2 } },
  tur_onerisi: { tur: 'tam_kayit', data_type: 'orders', gerekce: 'zorunlu alanların hepsi eşlendi' },
}
const DRY_PARTIAL = {
  ok: true, inserted: 1, updated: 0, skipped: 0, total_rows: 3, dry_run: true, partial: true, stopped_early: false,
  errors: [{ row: 2, error: 'Tarih okunamadı' }, { row: 3, error: 'Tutar okunamadı' }],
  quality: { unparsed_date: { fields: { approval_date: 1 }, examples: [{ row: 2, field: 'approval_date', value: '31.02.2026' }] } },
  free_fields: [{ key: 'not', label: 'NOT' }], free_fields_dropped: [], unmapped_empty_columns: [],
}

function importHandler(extra: Handler = () => undefined): Handler {
  return (url, init) => {
    const x = extra(url, init)
    if (x) return x
    switch (url.pathname) {
      case '/api/import/data-types':
        return { status: 200, body: TYPES }
      case '/api/import/runs':
        return { status: 200, body: { toplam: 0, sayfa: 1, adet: 20, kayitlar: [] } }
      case '/api/import/paste/preview':
        return { status: 200, body: PASTE_PREVIEW }
      case '/api/import/paste/apply':
        return { status: 200, body: DRY_PARTIAL }
    }
    return happyHandler(url, init)
  }
}

describe('İçeri Aktar', () => {
  it('kısmi içe aktarma: önce dene sonucunda uyarı görünür; onaysız uygulanamaz; gerçek yazma isteği atılmaz', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(importHandler())
    renderApp('/iceri-aktar')
    expect(await screen.findByText('Henüz yükleme yok')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Yapıştır'), 'SIP_NO TEDARIKCI TUTAR NOT')
    await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
    const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
    await waitFor(() => expect(devam).toBeEnabled())
    await user.click(devam)
    await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
    await alanOdakliPano(user)
    const sol = await screen.findByRole('region', { name: 'Eşlemeyi çözmek için buraya bırakın' })
    expect(within(sol).getByRole('combobox', { name: 'NOT alanı' })).toHaveAttribute('data-value', '')
    // T11C: öneriler onaylanmadan "Önizle ve uygula" kapalı
    expect(screen.getByRole('button', { name: 'Önizle ve uygula' })).toHaveAttribute('aria-disabled', 'true') // Tur 22C: kapalı ama odaklanır (neden ipucunda)
    await user.click(screen.getByRole('button', { name: 'Tümünü onayla' }))
    await user.click(screen.getByRole('button', { name: 'Önizle ve uygula' }))

    const warn = await screen.findByTestId('kismi-uyari')
    expect(warn).toBeVisible()
    expect(warn).toHaveTextContent('2 satır yazılmayacak — 2 hatalı, 0 atlanan')
    expect(warn).toHaveTextContent('ATLANIR')
    expect(within(warn).getByRole('grid', { name: 'Hatalı satırlar' })).toHaveTextContent('Tutar okunamadı')
    expect(screen.getByText(/okunamayan tarih/)).toBeInTheDocument()

    const uygula = screen.getByRole('button', { name: 'Uygula (önce yedek alınır)' })
    expect(uygula).toBeDisabled()
    await user.click(screen.getByRole('checkbox', { name: /2 satırın yazılmayacağını ve 1 okunamayan değerin/ }))
    expect(uygula).toBeEnabled()

    const applies = calls.filter((c) => c.path === '/api/import/paste/apply')
    expect(applies).toHaveLength(1)
    expect(applies[0]!.body).toMatchObject({
      dry_run: true,
      ilk_satir_baslik: true,
      data_type: 'orders',
      mapping: { order_no: 0, supplier_name: 1, amount_excl_tax: 2 },
      store_unmapped: true,
    })
  })

  it('zorunlu alan eşlenmezse "Önizle ve uygula" kapalı ve nedeni yazılı', async () => {
    const user = userEvent.setup()
    mockServer(importHandler())
    renderApp('/iceri-aktar')
    await user.type(await screen.findByLabelText('Yapıştır'), 'a b')
    await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
    const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
    await waitFor(() => expect(devam).toBeEnabled())
    await user.click(devam)
    await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
    await alanOdakliPano(user)
    await user.click(await screen.findByRole('button', { name: 'Tümünü onayla' }))
    await user.click(screen.getByRole('button', { name: 'Sipariş No eşlemesini çöz' }))
    expect(screen.getByRole('button', { name: 'Önizle ve uygula' })).toHaveAttribute('aria-disabled', 'true') // Tur 22C: kapalı ama odaklanır (neden ipucunda)
    expect(screen.getByTestId('uygula-engel')).toHaveTextContent('Uygula kapalı: Sipariş No eşlenmedi')
    // Tur 22C: neden paragraf değil düğmenin ipucu — ekran okuyucu açıklama olarak okur; kapalıyken tıklama deneme başlatmaz
    const onizle = screen.getByRole('button', { name: 'Önizle ve uygula' })
    expect(onizle).toHaveAccessibleDescription(/Uygula kapalı: Sipariş No eşlenmedi/)
    expect(screen.getByTestId('uygula-engel')).toHaveAttribute('role', 'tooltip')
    expect(onizle).not.toBeDisabled() // klavyeyle odaklanır: neden ipucu odakta da açılır
    onizle.focus()
    expect(onizle).toHaveFocus()
    await user.click(onizle)
    expect(screen.queryByText('Önce dene · hiçbir veri değişmedi')).not.toBeInTheDocument()
  })

  it('veri türleri alınamazsa sihirbaz açılmaz; yükleme geçmişi hatası ayrı gösterilir', async () => {
    mockServer(
      importHandler((url) => {
        if (url.pathname === '/api/import/data-types') return { status: 500, body: { detail: 'sunucu' } }
        if (url.pathname === '/api/import/runs') return { status: 500, body: { detail: 'sunucu' } }
        return undefined
      }),
    )
    renderApp('/iceri-aktar')
    expect(await screen.findByText('Veri türleri alınamadı')).toBeInTheDocument()
    expect(await screen.findByText('Yükleme geçmişi alınamadı')).toBeInTheDocument()
    expect(screen.queryByLabelText('Yapıştır')).not.toBeInTheDocument()
  })

  it('yükleme geçmişi: “önce dene” kaydı listelenmez, sayısı söylenir (mesaj11b: satır = uygulanmış yükleme)', async () => {
    mockServer(
      importHandler((url) =>
        url.pathname === '/api/import/runs'
          ? { status: 200, body: { toplam: 1, kayitlar: [{ id: 7, ts: '2026-09-25 10:00:00', kaynak_tur: 'pano', kaynak_ad: 'pano', data_type: 'orders', mode: 'merge', dry_run: true, satir: 3, eklenen: 1, guncellenen: 0, atlanan: 0, hata: 2, yedek_ad: null, kullanici: 'admin' }] } }
          : undefined,
      ),
    )
    renderApp('/iceri-aktar?sekme=gecmis')
    expect(await screen.findByText('Henüz yükleme yok')).toBeInTheDocument()
    expect(screen.getByTestId('gecmis-sayi')).toHaveTextContent('1 “önce dene” kaydı listelenmez')
    expect(screen.queryByRole('grid', { name: 'Yükleme geçmişi' })).not.toBeInTheDocument()
  })
})

describe('zaman gösterimi', () => {
  it('SQLite UTC metni ile yerel metin ayrı çözülür (saat kayması yok)', () => {
    const opts: Intl.DateTimeFormatOptions = { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }
    expect(fmtTs('2026-09-25 10:00:00', 'utc')).toBe(new Date(Date.UTC(2026, 8, 25, 10, 0)).toLocaleString('tr-TR', opts))
    expect(fmtTs('2026-09-25 10:00:00')).toBe(new Date(2026, 8, 25, 10, 0).toLocaleString('tr-TR', opts))
    expect(fmtTs('2026-09-25T10:00:00+00:00', 'yerel')).toBe(new Date(Date.UTC(2026, 8, 25, 10, 0)).toLocaleString('tr-TR', opts))
    expect(fmtTs(null)).toBeNull()
  })
})

// ── Tur 18A: yedek silme ──────────────────────────────────────────────────────────────────────
const Y_YENI = { name: 'procurement-20260925-184000-elle.db', created_at: '2026-09-25T18:40:00', reason: 'elle', size: 3_145_728, bagli_yuklemeler: [] }
const Y_BAGLI = {
  name: 'procurement-20260920-100000-ice-aktarma-orders.db',
  created_at: '2026-09-20T10:00:00',
  reason: 'ice-aktarma-orders',
  size: 2_097_152,
  bagli_yuklemeler: [
    { run_id: 7, ts: '2026-09-20 07:00:00', kaynak_ad: 'uydurma-siparis.xlsx', data_type: 'orders', etki: 'geri_alinamaz' },
    { run_id: 6, ts: '2026-09-19 07:00:00', kaynak_ad: 'uydurma-eski.xlsx', data_type: 'orders', etki: 'kismi' },
  ],
}
const Y_ESKI = { name: 'procurement-20260915-091200-elle.db', created_at: '2026-09-15T09:12:00', reason: 'elle', size: 1_048_576, bagli_yuklemeler: [] }
const YEDEK3 = [Y_YENI, Y_BAGLI, Y_ESKI]

function silmeHandler(): Handler {
  return adminHandler((url, init) => {
    if (url.pathname === '/api/settings/backups' && init.method === 'GET') return { status: 200, body: YEDEK3 }
    if (url.pathname.startsWith('/api/settings/backups') && init.method === 'DELETE')
      return { status: 200, body: { silinen: [], adet: 2, bosalan_bayt: 3_145_728, silinemeyen: [], geri_alinamaz: [], uyari: 'Şu yüklemeler artık geri alınamaz: #7 (uydurma-siparis.xlsx).' } }
    return undefined
  })
}

describe('Yedek silme (Tur 18A)', () => {
  it('silmeOzeti: adet, toplam boyut, bilinmeyen boyut ayrı, bağlı yüklemeler tekil', () => {
    const y = parseBackups([...YEDEK3, { ...Y_BAGLI, name: 'x.db', size: null }])
    const o = silmeOzeti(y.slice(1))
    expect(o).toMatchObject({ adet: 3, toplam: 3_145_728, boyutsuz: 1 })
    expect(o.geriAlinamaz.map((b) => b.runId)).toEqual([7])
    expect(o.kismi.map((b) => b.runId)).toEqual([6])
  })

  it('seçim: en yeni seçilemez; seçim çubuğu adet + toplam boyut; tümünü seç en yeniyi almaz', async () => {
    const user = userEvent.setup()
    mockServer(silmeHandler())
    renderApp('/ayarlar?bolum=yedekler')
    const table = await screen.findByRole('grid', { name: 'Yedekler' })
    expect(within(table).getByRole('checkbox', { name: /en yeni yedek, seçilemez/ })).toBeDisabled()
    expect(within(table).queryByRole('button', { name: `${Y_YENI.name}: sil` })).not.toBeInTheDocument()
    expect(screen.queryByTestId('secim-cubugu')).not.toBeInTheDocument()
    await user.click(within(table).getByRole('checkbox', { name: `${Y_ESKI.name} seç` }))
    expect(screen.getByTestId('secim-cubugu')).toHaveTextContent('1 yedek seçili')
    expect(screen.getByTestId('secim-ozet')).toHaveTextContent('Toplam 1 MB')
    await user.click(screen.getByRole('checkbox', { name: 'Silinebilir yedeklerin tümünü seç' }))
    expect(screen.getByTestId('secim-cubugu')).toHaveTextContent('2 yedek seçili')
    expect(screen.getByTestId('secim-ozet')).toHaveTextContent('Toplam 3 MB')
    await user.keyboard('{Escape}')
    expect(screen.queryByTestId('secim-cubugu')).not.toBeInTheDocument()
  })

  it('toplu sil: onayda adet + toplam boyut + geri al uyarısı; "anladım"sız düğme kapalı; Vazgeç istek atmaz; onay DELETE gövdesi', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(silmeHandler())
    renderApp('/ayarlar?bolum=yedekler')
    await screen.findByRole('grid', { name: 'Yedekler' })
    await user.click(screen.getByRole('checkbox', { name: 'Silinebilir yedeklerin tümünü seç' }))
    await user.click(screen.getByTestId('yedek-toplu-sil'))
    let dlg = await screen.findByRole('dialog')
    expect(dlg).toHaveTextContent('2 yedek silinsin mi?')
    expect(dlg).toHaveTextContent('2 yedek · toplam 3 MB')
    expect(dlg).toHaveTextContent('Şu yüklemeler artık geri alınamaz: #7 (uydurma-siparis.xlsx)')
    expect(dlg).toHaveTextContent('#6 (uydurma-eski.xlsx)')
    expect(within(dlg).getByRole('button', { name: 'Vazgeç' })).toHaveFocus()
    expect(within(dlg).getByRole('button', { name: '2 yedeği sil' })).toBeDisabled()
    await user.click(within(dlg).getByRole('button', { name: 'Vazgeç' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false)

    await user.click(screen.getByTestId('yedek-toplu-sil'))
    dlg = await screen.findByRole('dialog')
    expect(within(dlg).getByRole('button', { name: '2 yedeği sil' })).toBeDisabled()   // anladım her açılışta sıfırlanır
    await user.click(within(dlg).getByRole('checkbox', { name: /artık geri alınamayacağını anladım/ }))
    await user.click(within(dlg).getByRole('button', { name: '2 yedeği sil' }))
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'DELETE')).toMatchObject({
        path: '/api/settings/backups',
        body: { adlar: [Y_BAGLI.name, Y_ESKI.name] },
      }),
    )
    expect(await screen.findByText(/2 yedek silindi · 3 MB boşaldı\. Şu yüklemeler artık geri alınamaz: #7/)).toBeInTheDocument()
  })

  it('tekli sil: bağlı yükleme yoksa "anladım" istenmez; DELETE /api/settings/backups/{ad}', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(silmeHandler())
    renderApp('/ayarlar?bolum=yedekler')
    const table = await screen.findByRole('grid', { name: 'Yedekler' })
    await user.click(within(table).getByRole('button', { name: `${Y_ESKI.name}: sil` }))
    const dlg = await screen.findByRole('dialog')
    expect(dlg).toHaveTextContent('1 yedek · toplam 1 MB')
    expect(dlg).not.toHaveTextContent('geri alınamaz:')
    expect(within(dlg).queryByRole('checkbox')).not.toBeInTheDocument()
    await user.click(within(dlg).getByRole('button', { name: 'Yedeği sil' }))
    await waitFor(() => expect(calls.find((c) => c.method === 'DELETE')?.path).toBe(`/api/settings/backups/${Y_ESKI.name}`))
  })
})
