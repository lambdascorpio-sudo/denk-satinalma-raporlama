import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, renderHook, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, useLocation } from 'react-router'
import { ApiError } from '../api/client'
import { MeContext } from '../auth/MeContext'
import { tesisAyrintisi, tesisOzeti, type Kapsam, type Me } from '../auth/session'
import { ErrorBox } from '../components/ErrorBox'
import { tesisSayfalariniTopla } from '../pages/ayarlar/YetkiProfilleri'
import { FirmaYetkisiz, VeriYetkisiKapsamDisi, firmaYetkisizMi, useFirmaVeriYokMetni } from '../pages/mobil/FirmaYetkisi'
import { kapsamOzeti } from '../shell/SuzgecKapsami'
import userEvent from '@testing-library/user-event'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { DEVIR_KILIT_TESIS_NEDENI, TESIS_SAYFA_BOYU, TESIS_YOK_METNI, kapsamParcalari, profilKapsamOzeti, tesisGovdesi, tesisKapsamMetni, tesisParcasi } from '../pages/ayarlar/YetkiProfilleri'

/**
 * Tur 77 P4: rol düzenleyicide tesis kapsamı. Fixture UYDURMA. Karar sunucuda (`_tesis_govdesi`, sınaması pytest); burada ekranın
 * gövdeyi sunucunun anladığı biçimde kurduğu, kapı kapalıyken alan göndermediği ve firma kaldırılınca sessiz düşmediği sınanır.
 */
afterEach(() => vi.unstubAllGlobals())

const TUM_EKRAN = ['ozet', 'ayarlar']
const ME = {
  ...ADMIN,
  firmalar: COMPANIES,
  tum_firmalar: true,
  profil: { id: 1, ad: 'Yönetici', tur: 'yerlesik', yonetici: true },
  ekranlar: TUM_EKRAN,
  ozel_anahtarlar: [],
  kapsam: { tum_firmalar: true, firmalar: [], tum_siparis_tipleri: true, siparis_tipleri: [], ek_kurallar: [] },
  kapsam_kisitli: false,
  yonetici_adlari: ['admin'],
  onizleme: null,
}
const KATALOG = {
  ekranlar: [
    { anahtar: 'ozet', ad: 'Özet', grup: 'İzle', yalniz_yonetici: false },
    { anahtar: 'iceri_aktar', ad: 'İçeri aktar', grup: 'Yönetim', yalniz_yonetici: false },
  ],
  ozel_anahtarlar: [],
  ekran_toplam: 2,
  siparis_tipi_alani: 'evrak_tipi',
  yetki_devri: { anahtarlar: ['iceri_aktar'], kosul: 'tam veri kapsamı' },
  siparis_kapsamlari: [{ deger: 'tumu', ad: 'Tümü', varsayilan: true }],
  tesis_boyut_acik: true,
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
    tum_firmalar: false,
    firmalar: [{ id: 3, ad: 'Üç A.Ş.' }, { id: 5, ad: 'Beş Ltd.' }],
    tum_tesisler: true,
    tesisler: [],
    tesis_firmalari: [],
    tesis_sayisi: null,
    tesis_atanmamis: false,
    tum_siparis_tipleri: true,
    siparis_tipleri: [],
    kurallar: [],
    ekranlar: ['ozet'],
    ozel_anahtarlar: [],
    siparis_kapsami: 'tumu',
    ekran_sayisi: 1,
    ekran_toplam: 2,
    olusturma: '2026-10-01 10:00:00',
    ...o,
  }
}
const tesisSatiri = (tesis_id: number, company_id: number, company_code: string, kod: string, ad: string) => ({
  tesis_id,
  company_id,
  company_code,
  company_name: company_id === 3 ? 'Üç A.Ş.' : 'Beş Ltd.',
  tesis_kodu: kod,
  etiket: `${company_code} / ${kod} - ${ad}`,
})
const TESISLER = { tesisler: [tesisSatiri(31, 3, 'UC', '01', 'Merkez'), tesisSatiri(32, 3, 'UC', '02', 'Depo'), tesisSatiri(51, 5, 'BS', '01', 'Atolye')] }

function sunucu(p: Record<string, unknown>, o: { katalog?: unknown; tesisler?: unknown; ek?: Handler } = {}) {
  const profiller = { ekran_toplam: 2, profiller: [profil({ id: 9, ad: 'Deneme rol', ...p })] }
  return mockServer((url, init) => {
    const r = o.ek?.(url, init)
    if (r) return r
    const yol = url.pathname
    if (yol === '/api/auth/me') return { status: 200, body: ME }
    if (yol === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (yol === '/api/auth/profiller') return { status: 200, body: profiller }
    if (yol === '/api/auth/ekranlar') return { status: 200, body: o.katalog ?? KATALOG }
    if (yol === '/api/settings/tesisler') return { status: 200, body: o.tesisler ?? TESISLER }
    if (yol === '/api/auth/veri-yetkisi/alanlar') return { status: 200, body: { fields: [] } }
    if (yol === '/api/auth/users') return { status: 200, body: [] }
    if (yol === '/api/auth/profiller/kapsam-onizleme') return { status: 200, body: { siparis_sayisi: 10, firmalar: 'tum', siparis_tipleri: 'tum', tip_sayilari: [], ekran_sayisi: 1 } }
    if (yol === '/api/auth/profiller/9' && init.method === 'PUT') return { status: 200, body: { ok: true } }
    return undefined
  })
}

async function rolAc(user: ReturnType<typeof userEvent.setup>) {
  renderApp('/ayarlar/erisim/roller')
  const t = await screen.findByRole('grid', { name: 'Roller' })
  await user.click(within(t).getByRole('button', { name: 'Deneme rol' }))
  return screen.findByTestId('profil-duzenleyici')
}

async function kaydet(user: ReturnType<typeof userEvent.setup>, d: HTMLElement, calls: { method: string; path: string; body: unknown }[]) {
  await user.click(within(d).getByTestId('rol-kaydet'))
  await waitFor(() => expect(calls.some((c) => c.method === 'PUT' && c.path === '/api/auth/profiller/9')).toBe(true))
  return calls.find((c) => c.method === 'PUT' && c.path === '/api/auth/profiller/9')!.body as Record<string, unknown>
}

describe('Tur 77 P4 · rol düzenleyici tesis kapsamı', () => {
  it('tüm tesisler açıkken liste kapalı; Seçili açınca firmaya göre gruplu, etiket sunucudan; tesis seçimi gövdeye kimlikle gider', async () => {
    const user = userEvent.setup()
    const { calls } = sunucu({})
    const d = await rolAc(user)
    const alan = await within(d).findByTestId('tesis-kapsami')
    expect(within(alan).getByRole('radio', { name: 'Tüm tesisler' })).toHaveAttribute('aria-checked', 'true')
    expect(within(alan).queryByTestId('tesis-liste')).toBeNull()

    await user.click(within(alan).getByRole('radio', { name: 'Seçili' }))
    const uc = within(alan).getByRole('group', { name: 'UC · Üç A.Ş. tesisleri' })
    expect(uc).toBeInTheDocument()
    expect(within(alan).getByRole('group', { name: 'BS · Beş Ltd. tesisleri' })).toBeInTheDocument()
    // boş seçim dürüst söylenir, kaydedilebilir (sunucu: boş = hiçbir kalem)
    expect(alan).toHaveTextContent('hiçbir tesis')
    await user.click(within(alan).getByRole('checkbox', { name: 'UC / 01 - Merkez' }))
    await user.click(within(alan).getByRole('checkbox', { name: 'BS / 01 - Atolye' }))
    expect(within(d).getByTestId('onizleme-tesis')).toHaveTextContent('2 tesis')

    const put = await kaydet(user, d, calls)
    expect(put.tum_tesisler).toBe(false)
    expect(put.tesisler).toEqual([31, 51])
    expect(put.tesis_firmalari).toEqual([])
  })

  it('Tüm tesislere dönünce liste kapanır, gövdede yalnız tum_tesisler gider (sunucu listeyi tümle kabul etmez)', async () => {
    const user = userEvent.setup()
    const { calls } = sunucu({ tum_tesisler: false, tesisler: [{ id: 31, ad: 'Merkez', company_id: 3 }], tesis_sayisi: 1 })
    const d = await rolAc(user)
    const alan = await within(d).findByTestId('tesis-kapsami')
    expect(within(alan).getByRole('checkbox', { name: 'UC / 01 - Merkez' })).toBeChecked()
    await user.click(within(alan).getByRole('radio', { name: 'Tüm tesisler' }))
    expect(within(alan).queryByTestId('tesis-liste')).toBeNull()
    expect(within(d).queryByTestId('onizleme-tesis')).toBeNull()
    const put = await kaydet(user, d, calls)
    expect(put.tum_tesisler).toBe(true)
    expect(put).not.toHaveProperty('tesisler')
    expect(put).not.toHaveProperty('tesis_firmalari')
  })

  it('firma kaldırılınca o firmanın tesisleri seçimden düşer, görünür söylenir, gövdede yok; kalan firma durur', async () => {
    const user = userEvent.setup()
    const { calls } = sunucu({
      tum_tesisler: false,
      tesisler: [{ id: 31, ad: 'Merkez', company_id: 3 }, { id: 51, ad: 'Atolye', company_id: 5 }],
      tesis_firmalari: [{ company_id: 5, tum: false, atanmamis: true }],
      tesis_sayisi: 2,
      tesis_atanmamis: true,
    })
    const d = await rolAc(user)
    const alan = await within(d).findByTestId('tesis-kapsami')
    expect(within(alan).queryByTestId('tesis-dusen')).toBeNull()
    await user.click(within(d).getByRole('checkbox', { name: /Beş Ltd\./ }))
    const not = within(alan).getByTestId('tesis-dusen')
    expect(not).toHaveTextContent('BS / 01 - Atolye')
    expect(not).toHaveTextContent('BS firmasının tesisi atanmamış kayıtları')
    expect(within(alan).queryByRole('checkbox', { name: 'BS / 01 - Atolye' })).toBeNull()
    expect(within(alan).getByRole('checkbox', { name: 'UC / 01 - Merkez' })).toBeChecked()
    const put = await kaydet(user, d, calls)
    expect(put.firmalar).toEqual([3])
    expect(put.tesisler).toEqual([31])
    expect(put.tesis_firmalari).toEqual([])
  })

  it('"Bu firmanın tüm tesisleri" tesis_firmalari.tum olur, satırlar işaretli ve kilitli, tek tek seçim gitmez; atanmamış ayrı satır', async () => {
    const user = userEvent.setup()
    const { calls } = sunucu({ tum_tesisler: false, tesisler: [{ id: 31, ad: 'Merkez', company_id: 3 }], tesis_sayisi: 1 })
    const d = await rolAc(user)
    const alan = await within(d).findByTestId('tesis-kapsami')
    const uc = within(alan).getByRole('group', { name: 'UC · Üç A.Ş. tesisleri' })
    await user.click(within(uc).getByRole('checkbox', { name: /Bu firmanın tüm tesisleri/ }))
    expect(within(alan).getByRole('checkbox', { name: 'UC / 02 - Depo' })).toBeChecked()
    expect(within(alan).getByRole('checkbox', { name: 'UC / 02 - Depo' })).toBeDisabled()
    expect(within(uc).getByRole('checkbox', { name: /Tesisi atanmamış/ })).toBeChecked()
    expect(within(uc).getByRole('checkbox', { name: /Tesisi atanmamış/ })).toBeDisabled()
    const bs = within(alan).getByRole('group', { name: 'BS · Beş Ltd. tesisleri' })
    await user.click(within(bs).getByRole('checkbox', { name: /Tesisi atanmamış/ }))
    expect(within(d).getByTestId('onizleme-tesis')).toHaveTextContent('2 tesis + atanmamış kayıtlar')
    const put = await kaydet(user, d, calls)
    expect(put.tesisler).toEqual([])
    expect(put.tesis_firmalari).toEqual([
      { company_id: 3, tum: true, atanmamis: false },
      { company_id: 5, tum: false, atanmamis: true },
    ])
  })

  it('kapı kapalı: bölüm yok, liste istenmez, gövdede tesis alanı yok; kayıtlı kısıt özette söylenir', async () => {
    const user = userEvent.setup()
    const { calls } = sunucu({ tum_tesisler: false, tesisler: [{ id: 31, ad: 'Merkez', company_id: 3 }], tesis_sayisi: 1 }, { katalog: { ...KATALOG, tesis_boyut_acik: false } })
    const d = await rolAc(user)
    expect(within(d).queryByTestId('tesis-kapsami')).toBeNull()
    expect(calls.some((c) => c.path === '/api/settings/tesisler')).toBe(false)
    expect(within(d).getByTestId('onizleme-tesis')).toHaveTextContent('1 tesis')
    await user.clear(within(d).getByRole('textbox', { name: 'Rol adı' }))
    await user.type(within(d).getByRole('textbox', { name: 'Rol adı' }), 'Yeni ad')
    const put = await kaydet(user, d, calls)
    for (const alan of ['tum_tesisler', 'tesisler', 'tesis_firmalari']) expect(put).not.toHaveProperty(alan)
  })

  it('hiç tesis yok: bölüm yok, neden metni yok, gövdede tesis alanı yok', async () => {
    const user = userEvent.setup()
    const a = sunucu({}, { tesisler: { tesisler: [] } })
    const d = await rolAc(user)
    await waitFor(() => expect(a.calls.some((c) => c.path === '/api/settings/tesisler')).toBe(true))
    expect(within(d).queryByTestId('tesis-kapsami')).toBeNull()
    expect(within(d).queryByText('Tesis listesi alınamadı')).toBeNull()
    await user.clear(within(d).getByRole('textbox', { name: 'Rol adı' }))
    await user.type(within(d).getByRole('textbox', { name: 'Rol adı' }), 'Yeni ad')
    const put = await kaydet(user, d, a.calls)
    expect(put).not.toHaveProperty('tum_tesisler')
    expect(put).not.toHaveProperty('tesisler')
    expect(put).not.toHaveProperty('tesis_firmalari')
  })

  it('düşen seçim sunucu etiketiyle yazılır, liste dışındaki de; uzun not kısalır ve kalanı sayar', async () => {
    const user = userEvent.setup()
    sunucu({
      tum_tesisler: false,
      tesisler: Array.from({ length: 8 }, (_, i) => ({ id: 900 + i, ad: 'Yanlis', company_id: 5, tesis: `BS / 9${i} - Eski` })),
      tesis_sayisi: 8,
    })
    const d = await rolAc(user)
    const alan = await within(d).findByTestId('tesis-kapsami')
    await user.click(within(d).getByRole('checkbox', { name: /Beş Ltd\./ }))
    const not = within(alan).getByTestId('tesis-dusen')
    expect(not).toHaveTextContent('BS / 90 - Eski')
    expect(not).toHaveTextContent('ve 2 seçim daha')
    expect(not).not.toHaveTextContent('Yanlis')
  })

  it('tesis listesi hatası: kayıtlı ayar korunur denir, bölüm çizilmez', async () => {
    const user = userEvent.setup()
    const { calls } = sunucu({}, { ek: (url) => (url.pathname === '/api/settings/tesisler' ? { status: 500, body: { detail: 'Uydurma hata' } } : undefined) })
    const d = await rolAc(user)
    expect(await within(d).findByText('Tesis listesi alınamadı')).toBeInTheDocument()
    expect(within(d).queryByTestId('tesis-kapsami')).toBeNull()
    await user.clear(within(d).getByRole('textbox', { name: 'Rol adı' }))
    await user.type(within(d).getByRole('textbox', { name: 'Rol adı' }), 'Yeni ad')
    const put = await kaydet(user, d, calls)
    expect(put).not.toHaveProperty('tum_tesisler')
  })

  it('tesisi olmayan seçili firma hazır boş metni söyler, sıfır ya da boş satır yok', async () => {
    const user = userEvent.setup()
    sunucu({ tum_tesisler: false, tesis_sayisi: 0 }, { tesisler: { tesisler: [tesisSatiri(31, 3, 'UC', '01', 'Merkez')] } })
    const d = await rolAc(user)
    const alan = await within(d).findByTestId('tesis-kapsami')
    const bs = within(alan).getByRole('group', { name: 'BS · Beş Ltd. tesisleri' })
    expect(within(bs).getByTestId('tesis-bos')).toHaveTextContent(TESIS_YOK_METNI)
    expect(within(alan).getAllByTestId('tesis-bos')).toHaveLength(1)
  })

  it('uzun liste sayfalanır: tek sayfada en çok TESIS_SAYFA_BOYU satır, fazlası sessizce kesilmez, grup ortası sayfada firma adı kalır', async () => {
    const user = userEvent.setup()
    const liste = Array.from({ length: 24 }, (_, i) => tesisSatiri(100 + i, 3, 'UC', String(i + 1).padStart(2, '0'), `Yer ${i + 1}`))
    sunucu({ tum_tesisler: false, firmalar: [{ id: 3, ad: 'Üç A.Ş.' }], tesis_sayisi: 0 }, { tesisler: { tesisler: liste } })
    const d = await rolAc(user)
    const alan = await within(d).findByTestId('tesis-kapsami')
    const satirlar = () => within(alan).getAllByRole('checkbox', { name: /^UC \/ / })
    expect(satirlar().length).toBe(TESIS_SAYFA_BOYU - 1)
    const gezgin = within(alan).getByTestId('tablo-sayfa')
    expect(gezgin).toHaveTextContent(`1–${TESIS_SAYFA_BOYU} / 25`)
    await user.click(within(gezgin).getByRole('button', { name: 'Sonraki' }))
    expect(satirlar().length).toBe(TESIS_SAYFA_BOYU)
    expect(within(alan).getByRole('checkbox', { name: 'UC / 10 - Yer 10' })).toBeInTheDocument()
    expect(within(alan).getByText('UC · Üç A.Ş.')).toBeInTheDocument()
  })

  it('tesis kısıtlı rolde devredilebilen izin kilitli, neden tesisi de söyler (sunucu tam kapsam kuralı)', async () => {
    const user = userEvent.setup()
    sunucu({ tum_firmalar: true, firmalar: [], tum_tesisler: false, tesisler: [{ id: 31, ad: 'Merkez', company_id: 3 }], tesis_sayisi: 1 })
    const d = await rolAc(user)
    expect(within(d).getByTestId('devir-kilit-iceri_aktar')).toHaveTextContent(DEVIR_KILIT_TESIS_NEDENI)
  })

  it('yerleşik rol: tesis bölümü salt okunur (fieldset kapalı)', async () => {
    const user = userEvent.setup()
    sunucu({ tur: 'yerlesik', yerlesik: 'izleyici', duzenlenebilir: false, silinebilir: false })
    const d = await rolAc(user)
    expect(await within(d).findByTestId('tesis-kapsami')).toBeDisabled()
  })
})

describe('Tur 77 P4 · kapsam metni', () => {
  const taban = { tumFirmalar: false, firmalar: [{ id: 3, ad: null }, { id: 5, ad: null }], tumSiparisTipleri: true, siparisTipleri: [], kurallar: [] }
  it('kısıtta firma parçasının hemen ardından tesis sayısı; tüm tesisse fazladan metin yok', () => {
    expect(profilKapsamOzeti({ ...taban, tumTesisler: false, tesisSayisi: 3 }, COMPANIES, 'evrak_tipi')).toBe('Firma UC, BS · 3 tesis · Tüm tipler')
    expect(profilKapsamOzeti({ ...taban, tumTesisler: true, tesisSayisi: null }, COMPANIES, 'evrak_tipi')).toBe('Firma UC, BS · Tüm tipler')
    expect(kapsamParcalari(taban, COMPANIES, 'evrak_tipi')).toEqual(['Firma UC, BS', 'Tüm tipler'])
  })
  it('0 yazılmaz, ne gördüğü söylenir', () => {
    expect(tesisKapsamMetni(0, false)).toBe('hiçbir tesis')
    expect(tesisKapsamMetni(0, true)).toBe('yalnız tesisi atanmamış kayıtlar')
    expect(tesisKapsamMetni(2, true)).toBe('2 tesis + atanmamış kayıtlar')
    expect(tesisParcasi({ tumTesisler: undefined })).toBeNull()
  })
  it('gövde: firması kapsam dışı seçim gitmez, anlamsız firma satırı gitmez', () => {
    const t = {
      tumFirmalar: false,
      firmalar: [3],
      tumTesisler: false,
      tesisler: [{ id: 32, companyId: 3 }, { id: 31, companyId: 3 }, { id: 51, companyId: 5 }],
      tesisFirmalari: [{ companyId: 3, tum: false, atanmamis: false }, { companyId: 5, tum: true, atanmamis: false }],
    }
    expect(tesisGovdesi(t)).toEqual({ tum_tesisler: false, tesisler: [31, 32], tesis_firmalari: [] })
  })
  it('profilsiz kullanıcı satırı: "2 firma · ... · 3 tesis"; tüm tesiste yok', async () => {
    const adlar = (o: Record<string, unknown>) => ({ role: 'viewer', is_active: 1, created_at: '2026-01-02 00:00:00', all_companies: false, firmalar: [3, 5], satinalmaci_adlari: [], kisi_izni: true, ...o })
    sunucu({}, {
      ek: (url) =>
        url.pathname === '/api/auth/users'
          ? { status: 200, body: [adlar({ id: 2, username: 'elif', tum_tesisler: false, tesis_sayisi: 3 }), adlar({ id: 4, username: 'deniz', tum_tesisler: true, tesis_sayisi: null })] }
          : url.pathname === '/api/ayarlar/bekleyen'
            ? { status: 200, body: { ilk_giris_yok: { kullanicilar: [] } } }
            : undefined,
    })
    renderApp('/ayarlar/erisim/kullanicilar')
    const hucreler = async () => (await screen.findAllByTestId('kapsam-hucre')).map((h) => h.textContent)
    await waitFor(async () => expect(await hucreler()).toHaveLength(2))
    const [elif, deniz] = await hucreler()
    expect(elif).toContain('2 firma')
    expect(elif).toContain('3 tesis')
    expect(deniz).toContain('2 firma')
    expect(deniz).not.toContain('tesis')
  })
})

const TAM: Kapsam = { tumFirmalar: true, firmalar: [], tumSiparisTipleri: true, siparisTipleri: [], ekKurallar: [] }

describe('Tur 77 kapsam çipi tesis kısıtında', () => {
  const meIle = (me: unknown) => sunucu({}, { ek: (url) => (url.pathname === '/api/auth/me' ? { status: 200, body: me } : undefined) })
  const tesisMe = {
    ...ME,
    kapsam: { ...ME.kapsam, tum_tesisler: false, tesisler: [{ tesis_id: 31, company_id: 3, tesis: 'UC / 01 - Merkez' }] },
    kapsam_kisitli: true,
    tum_tesisler: false,
    tesis_sayisi: 3,
    tesis_atanmamis: false,
  }

  it('tüm firmalı, tesis kısıtlı kullanıcıda çip görünür; sayı sunucudan', async () => {
    meIle(tesisMe)
    renderApp('/ayarlar/erisim/roller')
    expect(await screen.findByTestId('kapsam-metni')).toHaveTextContent('3 tesis')
  })

  it('kısıt yoksa çip yok', async () => {
    meIle({ ...ME, kapsam: { ...ME.kapsam, tum_tesisler: true, tesisler: [] }, tum_tesisler: true, tesis_sayisi: null })
    renderApp('/ayarlar/erisim/roller')
    await screen.findByRole('grid', { name: 'Roller' })
    expect(screen.queryByTestId('kapsam-cipi')).toBeNull()
  })

  it('metin: sayı, sıfır, bilinmeyen ve kısıtsız birbirine karışmaz', () => {
    expect(tesisOzeti(TAM)).toBeNull()
    expect(tesisOzeti({ ...TAM, tumTesisler: true, tesisSayisi: null })).toBeNull()
    expect(tesisOzeti({ ...TAM, tumTesisler: false, tesisSayisi: 3 })).toBe('3 tesis')
    expect(tesisOzeti({ ...TAM, tumTesisler: false, tesisSayisi: 0 })).toBe('hiçbir tesis')
    expect(tesisOzeti({ ...TAM, tumTesisler: false, tesisSayisi: 0, tesisAtanmamis: true })).toBe('yalnız tesisi atanmamış kayıtlar')
    expect(tesisOzeti({ ...TAM, tumTesisler: false, tesisSayisi: null, tesisler: [] })).toBe('tesis kısıtlı')
  })

  it('firma ve tesis yan yana; ayrıntı sunucu etiketini yazar, kapı kapalıyken sayıyı', () => {
    const firmalar = [{ id: 3, ad: 'Üç', kod: 'UC' }, { id: 5, ad: 'Beş', kod: 'BS' }]
    expect(kapsamOzeti({ ...TAM, tumFirmalar: false, firmalar, tumTesisler: false, tesisSayisi: 3 })).toMatch(/ · 3 tesis$/)
    expect(kapsamOzeti({ ...TAM, tumTesisler: false, tesisSayisi: 3 })).toBe('3 tesis')
    const tesisler = [{ id: 31, companyId: 3, etiket: 'UC / 01 - Merkez' }]
    expect(tesisAyrintisi({ ...TAM, tumTesisler: false, tesisSayisi: 1, tesisler })).toBe('UC / 01 - Merkez')
    expect(tesisAyrintisi({ ...TAM, tumTesisler: false, tesisSayisi: 1, tesisler, tesisAtanmamis: true })).toContain('atanmamış')
    expect(tesisAyrintisi({ ...TAM, tumTesisler: false, tesisSayisi: 3, tesisler: [] })).toBe('3 tesis')
  })
})

describe('Tur 77 tesis yetki metinleri', () => {
  const TESIS_METNI = 'Bu tesisin verisini görme yetkiniz yok'
  const meli = (kapsam: Kapsam | null, ui: React.ReactNode) =>
    render(<MeContext.Provider value={{ kapsam, veriYetkisi: [] } as unknown as Me}>{ui}</MeContext.Provider>)

  it('firmaYetkisizMi tesis reddini firma süzgeci olmadan da tanır, başka 403 ve 500 ayrı kalır', () => {
    expect(firmaYetkisizMi(new ApiError(403, TESIS_METNI), false)).toBe(true)
    expect(firmaYetkisizMi(new ApiError(403, 'Başka neden'), false)).toBe(false)
    expect(firmaYetkisizMi(new ApiError(500, TESIS_METNI), false)).toBe(false)
  })

  it('tesis reddinde ekran tesis der, firma demez', () => {
    render(
      <QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={['/ozet?firma=3']}>
        <FirmaYetkisiz hata={new ApiError(403, TESIS_METNI)} />
      </MemoryRouter></QueryClientProvider>,
    )
    expect(screen.getByTestId('tesis-yetkisiz')).toHaveTextContent('Bu tesis için yetkiniz yok')
    expect(screen.queryByText(/firmayı/)).toBeNull()
    expect(screen.queryByRole('button', { name: 'Yetkili olduğum firmalarla aç' })).toBeNull()
  })

  it('firma reddi eski metniyle kalır', () => {
    render(
      <QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={['/ozet?firma=3']}>
        <FirmaYetkisiz hata={new ApiError(403, 'Bu firmanın verisini görme yetkiniz yok')} />
      </MemoryRouter></QueryClientProvider>,
    )
    expect(screen.getByTestId('firma-yetkisiz')).toBeInTheDocument()
  })

  it.each(['teklif', 'talep', 'cari'] as const)('yalnız tesis kısıtında %s kapsam dışı: sütun kuralı denmez', (tur) => {
    const { container } = meli({ ...TAM, tumTesisler: false, tesisSayisi: 1 }, <VeriYetkisiKapsamDisi tur={tur} alanlar={[]} />)
    expect(container).toHaveTextContent(`Tesis yetkiniz ${tur} kayıtlarını kapsamıyor`)
    expect(container).not.toHaveTextContent('sütun kuralı')
  })

  it('cari tesis kısıtında, kural olsa da tesis der; teklifte neden belirsizse ikisini de söyler; kısıtsızda eski metin', () => {
    const kisit = { ...TAM, tumTesisler: false, tesisSayisi: 1 }
    const a = meli(kisit, <VeriYetkisiKapsamDisi tur="cari" alanlar={['Evrak tipi']} />)
    expect(a.container).toHaveTextContent('Tesis yetkiniz cari kayıtlarını kapsamıyor')
    a.unmount()
    const b = meli(kisit, <VeriYetkisiKapsamDisi tur="teklif" alanlar={['Evrak tipi']} />)
    expect(b.container).toHaveTextContent('tesis kısıtı ya da sütun kuralı: evrak tipi')
    b.unmount()
    const c = meli(TAM, <VeriYetkisiKapsamDisi tur="teklif" alanlar={['Evrak tipi']} />)
    expect(c.container).toHaveTextContent('kapsamıyor (sütun kuralı: evrak tipi)')
  })
})


describe('Tur 77: tesis reddi eylemi, kısıt gerekçesi, sayfalı tesis listesi', () => {
  const RED = 'Bu tesisin verisini görme yetkiniz yok'
  const Adres = () => <output data-testid="adres">{useLocation().search}</output>
  const ciz = (adres: string, hata: unknown) =>
    render(
      <QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[adres]}>
        <ErrorBox error={hata} />
        <Adres />
      </MemoryRouter></QueryClientProvider>,
    )

  it('masaüstü ErrorBox tesis reddinde telefonla aynı durumu çizer; eylem yalnız tesis süzgecini kaldırır', async () => {
    ciz('/ozet?firma=3&f=tesis:7', new ApiError(403, RED))
    expect(screen.getByTestId('tesis-yetkisiz')).toHaveTextContent('Bu tesis için yetkiniz yok')
    expect(screen.queryByRole('button', { name: /tekrar dene/i })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Tesis süzgecini kaldır' }))
    await waitFor(() => expect(screen.getByTestId('adres').textContent).not.toContain('tesis'))
    expect(screen.getByTestId('adres')).toHaveTextContent('firma=3')
  })

  it('adreste tesis süzgeci yoksa kaldırma eylemi çıkmaz; başka 403 ErrorBox olarak kalır', () => {
    ciz('/ozet?firma=3', new ApiError(403, RED))
    expect(screen.getByTestId('tesis-yetkisiz')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Tesis süzgecini kaldır' })).toBeNull()
    ciz('/ozet', new ApiError(403, 'Başka uydurma red'))
    expect(screen.getByText('Başka uydurma red')).toBeInTheDocument()
  })

  it.each([
    [{ tumTesisler: false }, [], true, 'tesis kapsamı'],
    [{ tumTesisler: true }, [{ label: 'Uydurma' }], true, 'sütun kuralı'],
    [{ tumTesisler: false }, [{ label: 'Uydurma' }], true, 'sütun kuralı ve tesis kapsamı'],
    [{ tumTesisler: true }, [], false, 'sütun kuralı'],
  ])('kısıt bayrağı tesis kısıtını da görür (%#)', (kapsam, veriYetkisi, kisitli, neden) => {
    const { result } = renderHook(() => useFirmaVeriYokMetni(), {
      wrapper: ({ children }) => <MeContext.Provider value={{ kapsam, veriYetkisi } as unknown as Me}>{children}</MeContext.Provider>,
    })
    expect(result.current.kisitli).toBe(kisitli)
    expect(result.current.neden).toBe(neden)
  })

  it('tesis listesi sayfaları toplama kadar gezilir, `toplam` yoksa tek sayfa', async () => {
    const sayfalar = [{ toplam: 3, tesisler: [1, 2] }, { toplam: 3, tesisler: [3] }]
    const getir = vi.fn(async (s: number) => sayfalar[s - 1])
    await expect(tesisSayfalariniTopla(getir)).resolves.toEqual({ tesisler: [1, 2, 3] })
    expect(getir).toHaveBeenCalledTimes(2)
    await expect(tesisSayfalariniTopla(async () => ({ tesisler: [9] }))).resolves.toEqual({ tesisler: [9] })
  })
})
