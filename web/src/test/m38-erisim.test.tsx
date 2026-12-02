import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { MeContext } from '../auth/MeContext'
import { parseMe } from '../auth/session'
import { AD_BAGLI_DEGIL_BASLIK, ONIZLEME_KENDI_MESAJI, REPLACE_KILIT_NEDENI, useReplaceKilidi } from '../auth/yetki'
import { DEVIR_KILIT_NEDENI } from '../pages/ayarlar/YetkiProfilleri'
import { ERP_AD_UYARISI } from '../pages/ayarlar/Kullanicilar'

/**
 * Tur 53 P2 (Mesaj 38 m38-erisim + P6 sözleşmesi). Fixture UYDURMA. Karar sunucuda; burada arayüzün /me ve katalog
 * alanlarını doğru okuduğu sınanır: devir kilidi (tam kapsam koşulu), "yalnız kendi" gövdesi, ad bağlı değil durum
 * ekranı (sessiz boş değil), devir kullanıcısında yalnız izinli Ayarlar bölümleri, önizleme 409 mesajı.
 */
afterEach(() => vi.unstubAllGlobals())

const TUM_EKRAN = ['ozet', 'bulgular', 'siparisler', 'tedarikciler', 'raporlar', 'iceri_aktar', 'tanimlar', 'ayarlar']
const ACIK_KAPSAM = { tum_firmalar: true, firmalar: [], tum_siparis_tipleri: true, siparis_tipleri: [], ek_kurallar: [] }
const YONETICI_ME = {
  ...ADMIN,
  firmalar: COMPANIES,
  tum_firmalar: true,
  profil: { id: 1, ad: 'Yönetici', tur: 'yerlesik', yonetici: true },
  ekranlar: TUM_EKRAN,
  ozel_anahtarlar: ['export.excel', 'kisi.satinalmaci_adi'],
  kapsam: ACIK_KAPSAM,
  kapsam_kisitli: false,
  yonetici_adlari: ['Uydurma Yonetici'],
  onizleme: null,
  yetki_devri: { iceri_aktar: true, tanimlar: true },
  siparis_kapsami: { secim: 'tumu', durum: 'tumu', neden: null },
}
function izleyiciMe(o: Record<string, unknown> = {}) {
  return {
    id: 7,
    username: 'deneme',
    role: 'viewer',
    must_change_password: false,
    firmalar: COMPANIES,
    tum_firmalar: true,
    profil: { id: 4, ad: 'Deneme rol', tur: 'normal', yonetici: false },
    ekranlar: ['ozet', 'siparisler'],
    ozel_anahtarlar: ['kisi.satinalmaci_adi'],
    kapsam: ACIK_KAPSAM,
    kapsam_kisitli: false,
    yonetici_adlari: ['Uydurma Yonetici'],
    onizleme: null,
    yetki_devri: { iceri_aktar: false, tanimlar: false },
    siparis_kapsami: { secim: 'tumu', durum: 'tumu', neden: null },
    ...o,
  }
}

const KATALOG = {
  ekranlar: [
    ['ozet', 'Özet', 'İzle'],
    ['bulgular', 'Bulgular', 'İzle'],
    ['siparisler', 'Siparişler', 'Kayıtlar'],
    ['tedarikciler', 'Tedarikçiler', 'Kayıtlar'],
    ['raporlar', 'Raporlar', 'Analiz'],
    ['iceri_aktar', 'İçeri aktar', 'Yönetim'],
    ['tanimlar', 'Tanımlar', 'Yönetim'],
    ['ayarlar', 'Ayarlar', 'Yönetim'],
  ].map(([anahtar, ad, grup]) => ({ anahtar, ad, grup, yalniz_yonetici: anahtar === 'ayarlar' })),
  ozel_anahtarlar: [
    { anahtar: 'kisi.satinalmaci_adi', ad: 'Satınalmacı adlarını görür', bagli_ekran: null, grup: 'Diğer', aciklama: null, varsayilan_acik: true },
    { anahtar: 'export.excel', ad: 'Excel’e aktarma', bagli_ekran: null, grup: 'Diğer', aciklama: null, varsayilan_acik: false },
  ],
  ekran_toplam: 8,
  siparis_tipi_alani: 'evrak_tipi',
  yetki_devri: { anahtarlar: ['iceri_aktar', 'tanimlar'], kosul: 'tam veri kapsamı' },
  siparis_kapsamlari: [
    { deger: 'tumu', ad: 'Tümü', varsayilan: true },
    { deger: 'kendi', ad: 'Yalnız kendi', varsayilan: false },
  ],
}
function profil(o: Record<string, unknown>) {
  return {
    aciklama: null,
    tur: 'normal',
    yerlesik: null,
    yonetici: false,
    duzenlenebilir: true,
    silinebilir: true,
    kullanici_sayisi: 0,
    kullanicilar: [],
    tum_firmalar: true,
    firmalar: [],
    tum_siparis_tipleri: true,
    siparis_tipleri: [],
    kurallar: [],
    ekranlar: ['ozet'],
    ozel_anahtarlar: ['kisi.satinalmaci_adi'],
    siparis_kapsami: 'tumu',
    ekran_sayisi: 1,
    ekran_toplam: 8,
    olusturma: '2026-10-01 10:00:00',
    ...o,
  }
}
const PROFILLER = {
  ekran_toplam: 8,
  profiller: [
    profil({ id: 1, ad: 'Yönetici', tur: 'yerlesik', yerlesik: 'yonetici', yonetici: true, duzenlenebilir: false, silinebilir: false, kullanici_sayisi: 1, kullanicilar: ['admin'], ekranlar: TUM_EKRAN }),
    // kapsamlı: tek firma
    profil({ id: 4, ad: 'Kapsamli rol', tum_firmalar: false, firmalar: [{ id: 3, ad: 'Üç A.Ş.' }], kullanici_sayisi: 2, kullanicilar: ['deneme', 'ornek'] }),
    // tam kapsam: devir açılabilir
    profil({ id: 5, ad: 'Tam rol', ekranlar: ['ozet', 'iceri_aktar'], kullanici_sayisi: 3, kullanicilar: ['a', 'b', 'c'] }),
    // yalnız kendi
    profil({ id: 6, ad: 'Kendi rol', siparis_kapsami: 'kendi', kullanici_sayisi: 1, kullanicilar: ['ayse'] }),
  ],
}
const USERS = [
  { id: 1, username: 'admin', role: 'admin', is_active: 1, created_at: '2026-09-01 10:00:00', all_companies: true, firmalar: [], profil: { id: 1, ad: 'Yönetici', tur: 'yerlesik', yonetici: true }, satinalmaci_adlari: [], kisi_izni: true },
  { id: 8, username: 'ayse', role: 'viewer', is_active: 1, created_at: '2026-10-01 10:00:00', all_companies: true, firmalar: [], profil: { id: 6, ad: 'Kendi rol', tur: 'normal', yonetici: false }, satinalmaci_adlari: [], kisi_izni: true },
]

function sunucu(me: unknown, ek?: Handler) {
  return mockServer((url, init) => {
    const r = ek?.(url, init)
    if (r) return r
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: me }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === '/api/auth/profiller') return { status: 200, body: PROFILLER }
    if (p === '/api/auth/ekranlar') return { status: 200, body: KATALOG }
    if (p === '/api/auth/users') return { status: 200, body: USERS }
    if (p === '/api/auth/veri-yetkisi/alanlar') return { status: 200, body: { fields: [] } }
    if (p === '/api/auth/profiller/kapsam-onizleme') return { status: 200, body: { siparis_sayisi: 10, firmalar: 'tum', siparis_tipleri: 'tum', tip_sayilari: [], ekran_sayisi: 1 } }
    if (p === '/api/ayarlar/bekleyen') return { status: 200, body: { ilk_giris_yok: { n: 1, kullanicilar: [{ id: 8, username: 'ayse', created_at: '2026-10-01 10:00:00' }], kayit_baslangic: '2026-09-01 00:00:00' } } }
    if (p === '/api/users/satinalmaci-adlari') return { status: 200, body: { adlar: [] } }
    return undefined
  })
}

async function rolAc(user: ReturnType<typeof userEvent.setup>, ad: string) {
  const t = await screen.findByRole('grid', { name: 'Roller' })
  await user.click(within(t).getByRole('button', { name: ad }))
  return screen.findByTestId('profil-duzenleyici')
}

describe('Roller · devredilen yetkiler ve sipariş kapsamı', () => {
  it('kapsamlı rolde İçeri aktar / Tanımlar kilitli + neden; tam kapsamlı rolde açılabilir', async () => {
    const user = userEvent.setup()
    sunucu(YONETICI_ME)
    renderApp('/ayarlar/erisim/roller')
    let d = await rolAc(user, 'Kapsamli rol')
    for (const ad of ['İçeri aktar', 'Tanımlar']) expect(within(d).getByRole('checkbox', { name: new RegExp(`^${ad}`) })).toBeDisabled()
    expect(within(d).getByTestId('devir-kilit-iceri_aktar')).toHaveTextContent(DEVIR_KILIT_NEDENI)
    expect(within(d).getByTestId('devir-kilit-tanimlar')).toHaveTextContent(DEVIR_KILIT_NEDENI)
    // Kaydet kişi sayısını söyler
    expect(within(d).getByTestId('rol-kaydet')).toHaveTextContent('Kaydet · 2 kişiyi etkiler')

    await user.click(within(d).getByRole('button', { name: 'Roller' }))
    d = await rolAc(user, 'Tam rol')
    const ia = within(d).getByRole('checkbox', { name: /^İçeri aktar/ })
    expect(ia).toBeEnabled()
    expect(ia).toBeChecked()
    expect(within(d).queryByTestId('devir-kilit-iceri_aktar')).toBeNull()
  })

  it('"Yalnız kendi" seçimi gövdeye gider; kendi tam kapsam olmadığından devir izni gövdeden düşer ve kilitlenir', async () => {
    const user = userEvent.setup()
    const { calls } = sunucu(YONETICI_ME, (url, init) =>
      url.pathname === '/api/auth/profiller/5' && init.method === 'PUT' ? { status: 200, body: { ok: true } } : undefined,
    )
    renderApp('/ayarlar/erisim/roller')
    const d = await rolAc(user, 'Tam rol')
    const kapsam = within(d).getByTestId('siparis-kapsami')
    expect(within(kapsam).getByRole('radio', { name: 'Tümü' })).toHaveAttribute('aria-checked', 'true')
    expect(kapsam).toHaveTextContent('Kendi = kişiye bağlı ERP satınalmacı adları')
    await user.click(within(kapsam).getByRole('radio', { name: 'Yalnız kendi' }))
    expect(within(d).getByTestId('devir-kilit-iceri_aktar')).toHaveTextContent(DEVIR_KILIT_NEDENI)
    expect(within(d).getByTestId('profil-onizleme')).toHaveTextContent('yalnız kendi siparişleri')
    await user.click(within(d).getByTestId('rol-kaydet'))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT' && c.path === '/api/auth/profiller/5')).toBe(true))
    const put = calls.find((c) => c.method === 'PUT' && c.path === '/api/auth/profiller/5')!.body as Record<string, unknown>
    expect(put.siparis_kapsami).toBe('kendi')
    expect(put.ekranlar).not.toContain('iceri_aktar')
    expect(put.ekranlar).toContain('kisi.satinalmaci_adi')
  })

  it('tümü seçimi de açıkça gider (varsayılan); eski sunucu seçenek bildirmezse alan gönderilmez, seçim çizilmez', async () => {
    const user = userEvent.setup()
    const { calls } = sunucu(YONETICI_ME, (url, init) => {
      if (url.pathname === '/api/auth/ekranlar') return { status: 200, body: { ...KATALOG, siparis_kapsamlari: undefined, yetki_devri: undefined } }
      return url.pathname === '/api/auth/profiller/4' && init.method === 'PUT' ? { status: 200, body: { ok: true } } : undefined
    })
    renderApp('/ayarlar/erisim/roller')
    const d = await rolAc(user, 'Kapsamli rol')
    expect(within(d).queryByTestId('siparis-kapsami')).toBeNull()
    await user.clear(within(d).getByRole('textbox', { name: 'Açıklama' }))
    await user.type(within(d).getByRole('textbox', { name: 'Açıklama' }), 'x')
    await user.click(within(d).getByTestId('rol-kaydet'))
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true))
    expect(calls.find((c) => c.method === 'PUT')!.body).not.toHaveProperty('siparis_kapsami')
  })
})

describe('Ad bağlı değil → açık durum ekranı (sessiz boş tablo yok)', () => {
  it('veri sayfası yerine durum ekranı; veri ucu çağrılmaz', async () => {
    const { calls } = sunucu(izleyiciMe({ siparis_kapsami: { secim: 'kendi', durum: 'ad_bagli_degil', neden: 'ERP satınalmacı adı bağlı değil' }, kapsam_kisitli: true }))
    renderApp('/siparisler')
    const ekran = await screen.findByTestId('siparis-kapsami-yok')
    expect(ekran).toHaveTextContent(AD_BAGLI_DEGIL_BASLIK)
    expect(screen.queryByRole('table')).toBeNull()
    expect(calls.some((c) => c.path.startsWith('/api/orders'))).toBe(false)
  })

  it('ad bağlıysa ("kendi") durum ekranı yok', async () => {
    sunucu(izleyiciMe({ siparis_kapsami: { secim: 'kendi', durum: 'kendi', neden: null }, kapsam_kisitli: true }), (url) =>
      url.pathname.startsWith('/api/') && url.pathname !== '/api/auth/me' ? { status: 200, body: {} } : undefined,
    )
    renderApp('/ozet')
    await screen.findByTestId('location')
    await waitFor(() => expect(screen.queryByTestId('siparis-kapsami-yok')).toBeNull())
  })
})

describe('Devir kullanıcısı Ayarlar’da yalnız izinli bölümleri görür', () => {
  const devirMe = izleyiciMe({ ekranlar: ['ozet', 'iceri_aktar'], yetki_devri: { iceri_aktar: true, tanimlar: false } })

  it('ana sayfa: Veri bakımı (düzeltme, başlıklar, yüklemeler); Yedekler / Erişim / Kurallar / Sistem / Tanımlar yok; bekleyen uç istenmez', async () => {
    const { calls } = sunucu(devirMe)
    renderApp('/ayarlar')
    const ana = await screen.findByTestId('ayarlar-ana')
    const veri = within(ana).getByTestId('ayar-grup-veri')
    expect(within(veri).getAllByRole('link').map((a) => a.querySelector('.dui-ayar-satir__ad')?.textContent)).toEqual(['Veri düzeltme', 'Öğrenilen başlıklar', 'Yüklemeler'])
    for (const g of ['erisim', 'kurallar', 'sistem', 'tanim']) expect(within(ana).queryByTestId(`ayar-grup-${g}`)).toBeNull()
    expect(within(ana).queryByText('Yedekler')).toBeNull()
    expect(screen.queryByTestId('ayar-son-degisiklikler')).toBeNull()
    expect(calls.some((c) => c.path === '/api/ayarlar/bekleyen' || c.path === '/api/settings/denetim')).toBe(false)
    // üst menüde (kullanıcı menüsü › Yönetim) İçeri aktar ve Ayarlar
    await userEvent.setup().click(screen.getByRole('button', { name: /Kullanıcı menüsü/ }))
    const yonetim = await screen.findByRole('group', { name: 'Yönetim' })
    expect(within(yonetim).getAllByRole('link').map((a) => a.textContent)).toEqual(['İçeri Aktar', 'Ayarlar'])
  })

  it('yönetici bölümüne doğrudan adres → yetki-yok ekranı; yönetici uçları çağrılmaz', async () => {
    for (const yol of ['/ayarlar/erisim/kullanicilar', '/ayarlar/veri/yedekler', '/ayarlar/sistem/denetim', '/ayarlar/tanim/sozluk']) {
      const { calls } = sunucu(devirMe)
      const r = renderApp(yol)
      expect(await screen.findByTestId('ekran-kapali')).toHaveTextContent('Bu ekran profilinize açık değil')
      expect(calls.some((c) => ['/api/auth/users', '/api/settings/backups', '/api/settings/denetim', '/api/settings/sozluk'].includes(c.path))).toBe(false)
      r.unmount()
      vi.unstubAllGlobals()
    }
  })

  it('izinsiz izleyici Ayarlar’a giremez (eski davranış)', async () => {
    sunucu(izleyiciMe())
    renderApp('/ayarlar')
    expect(await screen.findByTestId('ekran-kapali')).toBeInTheDocument()
  })
})

describe('Gözüyle bak · önizleme 409 ve kişi detayı', () => {
  it('rol editöründen önizleme sunucu 409 dönerse açık mesaj', async () => {
    const user = userEvent.setup()
    sunucu(YONETICI_ME, (url, init) => (url.pathname === '/api/auth/profil-onizle' && init.method === 'POST' ? { status: 409, body: { detail: 'ERP satınalmacı adı bağlı değil' } } : undefined))
    renderApp('/ayarlar/erisim/roller')
    const d = await rolAc(user, 'Kendi rol')
    await user.click(within(d).getByTestId('profille-onizle'))
    expect(await within(d).findByText(ONIZLEME_KENDI_MESAJI)).toBeInTheDocument()
  })

  it('"kendi" rol önizlenirken (ad yok) veri sayfası yerine önizleme mesajı', async () => {
    sunucu({ ...YONETICI_ME, profil: { id: 6, ad: 'Kendi rol', tur: 'normal', yonetici: false }, onizleme: { profil_id: 6, profil_adi: 'Kendi rol' }, ekranlar: ['ozet', 'siparisler'], siparis_kapsami: { secim: 'kendi', durum: 'ad_bagli_degil', neden: 'x' } })
    renderApp('/siparisler')
    expect(await screen.findByTestId('siparis-kapsami-yok')).toHaveTextContent(ONIZLEME_KENDI_MESAJI)
  })

  it('kişi detayı: "yalnız kendi" rol + ad bağlı değil → uyarı; ilk giriş yok eylemi geçici şifre onayını açar', async () => {
    const user = userEvent.setup()
    sunucu(YONETICI_ME)
    renderApp('/ayarlar/erisim/kullanicilar')
    const t = await screen.findByRole('grid', { name: 'Kullanıcılar' })
    const satir = within(t).getByRole('button', { name: 'ayse' }).closest('[role="row"]') as HTMLElement
    expect(within(satir).getByTestId('satinalmaci-hucre')).toHaveTextContent(ERP_AD_UYARISI)
    const ilk = await within(satir).findByTestId('ilk-giris-yok')
    await user.click(within(ilk).getByRole('button', { name: 'Geçici şifre ver' }))
    expect(await screen.findByRole('dialog', { name: /ayse için yeni geçici şifre/ })).toBeInTheDocument()
    expect(screen.getByTestId('erp-ad-uyari')).toHaveTextContent(ERP_AD_UYARISI)
    // Tur 60-B: kişi önizlemesi var — "yalnız kendi" rolde de düğme açık (kilit + neden kalktı)
    expect(screen.getByTestId('kisi-gozuyle')).toBeEnabled()
    expect(screen.queryByTestId('kisi-gozuyle-neden')).toBeNull()
  })
})

describe('Tur 60-B · Gözüyle bak (kişi)', () => {
  it('kişi detayından kişi önizlemesi başlar: POST /api/auth/kullanici-onizle { user_id }', async () => {
    const user = userEvent.setup()
    const govdeler: unknown[] = []
    sunucu(YONETICI_ME, (url, init) => {
      if (url.pathname === '/api/auth/kullanici-onizle' && init.method === 'POST') {
        govdeler.push(JSON.parse(String(init.body)))
        return { status: 200, body: { ok: true, onizleme: { profil_id: 6, profil_adi: 'Kendi rol', kullanici_id: 8 } } }
      }
      if (url.pathname === '/api/auth/profil-onizle') return { status: 500, body: { detail: 'profil önizlemesi çağrılmamalı' } }
      return undefined
    })
    renderApp('/ayarlar/erisim/kullanicilar')
    const t = await screen.findByRole('grid', { name: 'Kullanıcılar' })
    await user.click(within(t).getByRole('button', { name: 'ayse' }))
    const d = await screen.findByTestId('kisi-gozuyle')
    expect(d).toBeEnabled()
    await user.click(d)
    await waitFor(() => expect(govdeler).toEqual([{ user_id: 8 }]))
  })

  it('kendi hesabında düğme kilitli + neden', async () => {
    const user = userEvent.setup()
    sunucu(YONETICI_ME)
    renderApp('/ayarlar/erisim/kullanicilar')
    const t = await screen.findByRole('grid', { name: 'Kullanıcılar' })
    await user.click(within(t).getByRole('button', { name: 'admin' }))
    expect(await screen.findByTestId('kisi-gozuyle')).toBeDisabled()
    expect(screen.getByTestId('kisi-gozuyle-neden')).toHaveTextContent('Kendi hesabınız')
  })

  it('önizleme bandı kişinin adını ve rolünü yazar; çıkış tek tık', async () => {
    const user = userEvent.setup()
    let cikti = 0
    sunucu(
      { ...YONETICI_ME, profil: { id: 6, ad: 'Kendi rol', tur: 'normal', yonetici: false }, ekranlar: ['ozet', 'siparisler'], onizleme: { profil_id: 6, profil_adi: 'Kendi rol', kullanici_id: 8, kullanici_adi: 'ayse' } },
      (url, init) => {
        if (url.pathname === '/api/auth/profil-onizle/cik' && init.method === 'POST') {
          cikti += 1
          return { status: 200, body: { ok: true, onizleme_vardi: true } }
        }
        return undefined
      },
    )
    renderApp('/')
    const serit = await screen.findByTestId('onizleme-seridi')
    expect(within(serit).getByTestId('onizleme-kisi')).toHaveTextContent('ayse gözüyle · Kendi rol · salt okunur')
    await user.click(within(serit).getByRole('button', { name: /Önizlemeden çık/ }))
    await waitFor(() => expect(cikti).toBe(1))
  })
})

describe('İçeri aktar: devredilen yetkilide "tümünü yaz" kilidi (KAPI hükmü, P7 öncesi)', () => {
  function Kilit() {
    return <output data-testid="kilit">{useReplaceKilidi() ?? 'acik'}</output>
  }
  it('yönetici değilse kilit nedeni; yöneticide kilit yok', () => {
    const r = render(
      <MeContext.Provider value={parseMe(izleyiciMe({ yetki_devri: { iceri_aktar: true, tanimlar: false } }))}>
        <Kilit />
      </MeContext.Provider>,
    )
    expect(screen.getByTestId('kilit')).toHaveTextContent(REPLACE_KILIT_NEDENI)
    r.unmount()
    render(
      <MeContext.Provider value={parseMe(YONETICI_ME)}>
        <Kilit />
      </MeContext.Provider>,
    )
    expect(screen.getByTestId('kilit')).toHaveTextContent('acik')
  })
})
