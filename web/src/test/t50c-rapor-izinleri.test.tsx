import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { parseMe } from '../auth/session'
import { raporIzinleri } from '../auth/yetki'

/**
 * Tur 50-C (karar A) — rol/yetki profilinde rapor YAZMA izinleri: Paylaşabilir (`rapor.paylas`), Zamanlayabilir
 * (`rapor.zamanla`), Rapor kurabilir (`rapor.kur`). GÜVENLİK SUNUCUDA (403 `ekran_kapali` + neden); arayüz düğmeyi kilitler
 * ve nedenini söyler. Fixture UYDURMA.
 */
afterEach(() => vi.unstubAllGlobals())

const TUM_EKRAN = ['ozet', 'bulgular', 'risk', 'siparisler', 'tedarikciler', 'urunler', 'teklifler', 'analizler', 'ekip', 'raporlar', 'iceri_aktar', 'ayarlar']
const ACIK_KAPSAM = { tum_firmalar: true, firmalar: [], tum_siparis_tipleri: true, siparis_tipleri: [], ek_kurallar: [] }
const RAPOR_IZINLERI = ['rapor.paylas', 'rapor.zamanla', 'rapor.kur']

function me(ozel: string[], o: Record<string, unknown> = {}) {
  return {
    ...ADMIN,
    id: 7,
    username: 'deneme',
    role: 'viewer',
    firmalar: COMPANIES,
    tum_firmalar: true,
    profil: { id: 4, ad: 'Deneme', tur: 'normal', yonetici: false },
    ekranlar: ['ozet', 'raporlar'],
    ozel_anahtarlar: ozel,
    kapsam: ACIK_KAPSAM,
    kapsam_kisitli: false,
    kapsam_surumu: 'r1',
    yonetici_adlari: ['Uydurma Yonetici'],
    onizleme: null,
    ...o,
  }
}

const ZAMANLAMA = {
  id: 5,
  ad: 'Tedarikçi harcaması',
  hazir_id: 'tedarikci-harcama',
  rapor_id: null,
  siklik: 'gunluk',
  saat: '08:00',
  siklik_metni: 'Her gün 08:00',
  kayan_donem: 'tum',
  donem_metni: 'tüm dönem',
  bicim: 'xlsx',
  aktif: true,
  alicilar: [],
  alici_sayisi: 0,
  sahip: 'deneme',
  son_calisma: null,
  sonraki: '2026-10-14 08:00:00',
}

function raporSunucu(meYanit: unknown, ek?: Handler) {
  return mockServer((url, init) => {
    const r = ek?.(url, init)
    if (r) return r
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: meYanit }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === '/api/raporlar/katalog') return { status: 200, body: { konular: [] } }
    if (p === '/api/raporlar') return { status: 200, body: [] }
    if (p === '/api/raporlar/zamanlamalar') return { status: 200, body: [ZAMANLAMA] }
    if (p === '/api/raporlar/gelen/sayi') return { status: 200, body: { okunmamis: 0 } }
    return undefined
  })
}

describe('raporIzinleri (kanca çekirdeği)', () => {
  it('anahtar listesinden; kapalıda neden, açıkta null; eski /me (liste yok) ve oturumsuz açık', () => {
    const iz = raporIzinleri(parseMe(me(['rapor.zamanla'])))
    expect([iz.paylas, iz.zamanla, iz.kur]).toEqual([false, true, false])
    expect(iz.neden).toEqual({ paylas: 'Rolünüz paylaşmaya izin vermiyor', zamanla: null, kur: 'Rolünüz rapor kurmaya izin vermiyor' })
    const eski = raporIzinleri(parseMe({ ...ADMIN, role: 'viewer' }))
    expect([eski.paylas, eski.zamanla, eski.kur]).toEqual([true, true, true])
    expect(raporIzinleri(null).kur).toBe(true)
  })
})

describe('Raporlar sayfası — izinsizken kilit + neden', () => {
  // Tur 50-M: kütüphane düzeni 50-B'den (neden düğmenin yanında yazılı); izin /me'den (useRaporIzinleri), metin 50-C'nin
  it('"Rapor kurabilir" kapalı: Yeni rapor kilitli, nedeni yazılı; Şablondan menüsü yok', async () => {
    raporSunucu(me(['rapor.paylas', 'rapor.zamanla']))
    renderApp('/raporlar')
    const yeni = await screen.findByRole('button', { name: /Yeni rapor/ })
    expect(yeni).toBeDisabled()
    expect(screen.getByTestId('yeni-rapor-neden')).toHaveTextContent('Rolünüz rapor kurmaya izin vermiyor')
    expect(screen.queryByRole('link', { name: /Yeni rapor/ })).toBeNull()
    expect(screen.queryByText('Şablondan')).toBeNull()
  })

  it('izin açıkken Yeni rapor bağlantı, neden yok', async () => {
    raporSunucu(me(RAPOR_IZINLERI))
    renderApp('/raporlar')
    expect(await screen.findByRole('link', { name: /Yeni rapor/ })).toBeInTheDocument()
    expect(screen.queryByTestId('yeni-rapor-neden')).toBeNull()
  })

  it('"Zamanlayabilir" kapalı: Zamanlananlar’da Şimdi gönder ve Duraklat kilitli + neden; silme açık', async () => {
    const { calls } = raporSunucu(me(['rapor.kur']))
    renderApp('/raporlar')
    const user = userEvent.setup()
    await user.click(await screen.findByTestId('kutup-zamanlananlar'))
    const dlg = await screen.findByRole('dialog', { name: /Zamanlananlar/ })
    const simdi = await within(dlg).findByRole('button', { name: /Şimdi gönder/ })
    expect(simdi).toBeDisabled()
    expect(within(dlg).getByRole('button', { name: 'Duraklat' })).toBeDisabled()
    expect(within(dlg).getByRole('button', { name: 'Neden kilitli: Rolünüz zamanlamaya izin vermiyor' })).toBeInTheDocument()
    expect(within(dlg).getByRole('button', { name: /zamanlamayı sil/ })).toBeEnabled()
    await user.click(simdi)
    expect(calls.some((c) => c.method === 'PUT')).toBe(false)
  })
})

// ── Yetki profili düzenleyicisi ─────────────────────────────────────────────────────────────────────────────────────
const KATALOG = {
  ekranlar: TUM_EKRAN.map((anahtar) => ({
    anahtar,
    ad: anahtar === 'raporlar' ? 'Raporlar' : anahtar === 'ozet' ? 'Özet' : anahtar,
    grup: anahtar === 'iceri_aktar' || anahtar === 'ayarlar' ? 'Yönetim' : 'Analiz',
    yalniz_yonetici: anahtar === 'iceri_aktar' || anahtar === 'ayarlar',
  })),
  ozel_anahtarlar: [
    { anahtar: 'ekip.kisi', ad: 'Kişi bazlı veriyi görebilir', bagli_ekran: 'ekip', grup: null, aciklama: null, varsayilan_acik: false },
    { anahtar: 'export.excel', ad: 'Excel’e aktarma', bagli_ekran: null, grup: 'Diğer', aciklama: null, varsayilan_acik: false },
    { anahtar: 'rapor.paylas', ad: 'Paylaşabilir', bagli_ekran: null, grup: 'Diğer', aciklama: 'Raporu kişi ve rollerle paylaşır', varsayilan_acik: true },
    { anahtar: 'rapor.zamanla', ad: 'Zamanlayabilir', bagli_ekran: null, grup: 'Diğer', aciklama: 'Raporu düzenli gönderime bağlar, şimdi gönderir', varsayilan_acik: true },
    { anahtar: 'rapor.kur', ad: 'Rapor kurabilir', bagli_ekran: null, grup: 'Diğer', aciklama: 'Oluşturucuyla yeni rapor kurar, kaydeder, kopyalar, düzenler', varsayilan_acik: true },
  ],
  ekran_toplam: 12,
  siparis_tipi_alani: 'evrak_tipi',
}
const YONETICI_ME = {
  ...ADMIN,
  firmalar: COMPANIES,
  tum_firmalar: true,
  profil: { id: 1, ad: 'Yönetici', tur: 'yerlesik', yonetici: true },
  ekranlar: TUM_EKRAN,
  ozel_anahtarlar: ['ekip.kisi', 'export.excel', ...RAPOR_IZINLERI],
  kapsam: ACIK_KAPSAM,
  kapsam_kisitli: false,
  kapsam_surumu: 'y1',
  yonetici_adlari: ['Uydurma Yonetici'],
  onizleme: null,
}
function profil(o: Record<string, unknown>) {
  return {
    aciklama: null, tur: 'normal', yerlesik: null, yonetici: false, duzenlenebilir: true, silinebilir: true, kullanici_sayisi: 0,
    kullanicilar: [], tum_firmalar: true, firmalar: [], tum_siparis_tipleri: true, siparis_tipleri: [], kurallar: [], ekranlar: ['raporlar'],
    ozel_anahtarlar: [], ekran_sayisi: 1, ekran_toplam: 12, olusturma: '2026-10-01 10:00:00', ...o,
  }
}
const PROFILLER = {
  ekran_toplam: 12,
  profiller: [
    profil({ id: 1, ad: 'Yönetici', tur: 'yerlesik', yerlesik: 'yonetici', yonetici: true, duzenlenebilir: false, silinebilir: false, ekranlar: TUM_EKRAN, ekran_sayisi: 12 }),
    profil({ id: 6, ad: 'Raporcu', ozel_anahtarlar: ['rapor.paylas'] }),
  ],
}
function ayarSunucu(ek?: Handler) {
  return mockServer((url, init) => {
    const r = ek?.(url, init)
    if (r) return r
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: YONETICI_ME }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === '/api/auth/profiller' && init.method === 'GET') return { status: 200, body: PROFILLER }
    if (p === '/api/auth/ekranlar') return { status: 200, body: KATALOG }
    if (p === '/api/auth/profiller/kapsam-onizleme') return { status: 200, body: { siparis_sayisi: 1, tum_siparis: 1, firmalar: 'tum', siparis_tipleri: 'tum', tip_sayilari: [], ek_kurallar: [], ekran_sayisi: 1, ekran_toplam: 12, basis: {} } }
    if (p === '/api/auth/veri-yetkisi/alanlar') return { status: 200, body: { total: 0, fields: [] } }
    if (p === '/api/auth/users') return { status: 200, body: [] }
    return undefined
  })
}

describe('Yetki profili düzenleyicisi — üç rapor izni', () => {
  // Tur 53 P2 (Mesaj 38): Excel artık "Sütunlar" bölmesinde ("Excel indirir"); "Diğer"de yalnız üç rapor izni kalır
  it('"Diğer"de üç rapor izni (Excel Sütunlar’da), tek satır açıklamayla; kayıtlı profilde değerleri profilden', async () => {
    const user = userEvent.setup()
    ayarSunucu()
    renderApp('/ayarlar?bolum=yetki-profilleri')
    const t = await screen.findByRole('grid', { name: 'Roller' })
    await user.click(within(t).getByRole('button', { name: 'Raporcu' }))
    const d = await screen.findByTestId('profil-duzenleyici')
    const diger = within(d).getByText('Diğer').closest('fieldset')!
    const adlar = within(diger).getAllByRole('checkbox').map((c) => c.closest('label')?.textContent ?? '')
    expect(adlar).toHaveLength(3)
    expect(within(within(d).getByTestId('rol-sutunlar')).getByRole('checkbox', { name: /^Excel indirir/ })).toBeInTheDocument()
    expect(within(diger).getByRole('checkbox', { name: /^Paylaşabilir/ })).toBeChecked()
    expect(within(diger).getByRole('checkbox', { name: /^Zamanlayabilir/ })).not.toBeChecked()
    expect(within(diger).getByRole('checkbox', { name: /^Rapor kurabilir/ })).not.toBeChecked()
    expect(diger).toHaveTextContent('Oluşturucuyla yeni rapor kurar, kaydeder, kopyalar, düzenler')
  })

  it('yeni profilde üç izin AÇIK başlar; kapatılan gövdeden düşer', async () => {
    const user = userEvent.setup()
    const { calls } = ayarSunucu((url, init) => (url.pathname === '/api/auth/profiller' && init.method === 'POST' ? { status: 200, body: profil({ id: 77, ad: 'Yeni' }) } : undefined))
    renderApp('/ayarlar?bolum=yetki-profilleri')
    await user.click(await screen.findByRole('button', { name: 'Rol ekle' }))
    const d = await screen.findByTestId('profil-duzenleyici')
    for (const ad of [/^Paylaşabilir/, /^Zamanlayabilir/, /^Rapor kurabilir/]) expect(within(d).getByRole('checkbox', { name: ad })).toBeChecked()
    expect(within(d).getByRole('checkbox', { name: /^Excel/ })).not.toBeChecked()
    await user.click(within(d).getByRole('checkbox', { name: /^Zamanlayabilir/ }))
    await user.type(within(d).getByRole('textbox', { name: 'Rol adı' }), 'Yeni')
    await user.click(within(d).getByRole('checkbox', { name: /^Raporlar/ }))
    await user.click(within(within(d).getByRole('radiogroup', { name: 'Firma' })).getByRole('radio', { name: 'Tüm firmalar' }))
    await user.click(within(d).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/auth/profiller')).toBe(true))
    const govde = calls.find((c) => c.method === 'POST' && c.path === '/api/auth/profiller')!.body as { ekranlar: string[] }
    expect(govde.ekranlar).toEqual(expect.arrayContaining(['rapor.paylas', 'rapor.kur', 'raporlar']))
    expect(govde.ekranlar).not.toContain('rapor.zamanla')
  })
})
