/**
 * Tur 53 P3 — Mesaj 38 Veri bakımı: ortak Tehlikeli işlemler bölgesi (sayım yoksa düğme kapalı) · Yüklemeler (son 5,
 * Geri al yalnız son gerçek yüklemede) · sunucunun "yalnız son yükleme" 409'u ekranda nedeniyle · Benzer adlar
 * Tür: Kişi · çerçevenin altında eski bölüm başlığı yok. Sayılar yalnız sunucudan; okunamayan sayı 0 yazılmaz.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'
import { TehlikeOnay, tehlikeAcik, type TehlikeSayim } from '../pages/ayarlar/bakim/TehlikeBolgesi'
import { parseYuklemeler, sonGeriAlinabilir } from '../pages/ayarlar/bakim/Yuklemeler'

afterEach(() => vi.unstubAllGlobals())

function Onay({ sayim, beklenen = 'Uyd Firma', onUygula = () => {} }: { sayim: TehlikeSayim; beklenen?: string | null; onUygula?: () => void }) {
  const [onay, setOnay] = useState('')
  return (
    <TehlikeOnay sayim={sayim} beklenen={beklenen} onay={onay} setOnay={setOnay} etiket="Onaylamak için adı yazın" yedekNotu="Önce yedek alınır." dugme="Sil" onUygula={onUygula} />
  )
}

describe('TehlikeBolgesi — sayım yoksa düğme kapalı', () => {
  it('sayılamadı: neden yazılı, ad yazılamaz, düğme kapalı (0 sayılmaz)', () => {
    render(<Onay sayim={{ durum: 'hata', neden: 'sunucu hatası' }} />)
    expect(screen.getByTestId('tehlike-sayim')).toHaveTextContent('Sayılamadı: sunucu hatası')
    expect(screen.getByTestId('tehlike-sayim')).not.toHaveTextContent(/\d/)
    expect(screen.getByRole('textbox')).toBeDisabled()
    expect(screen.getByTestId('tehlike-uygula')).toBeDisabled()
  })

  it('sayılıyor: düğme kapalı', () => {
    render(<Onay sayim={{ durum: 'okunuyor' }} />)
    expect(screen.getByTestId('tehlike-sayim')).toHaveTextContent('Sunucu sayıyor')
    expect(screen.getByTestId('tehlike-uygula')).toBeDisabled()
  })

  it('sayım tamam: yalnız ad birebir yazılınca açılır; yanlış adda "Ad eşleşmedi"', async () => {
    const user = userEvent.setup()
    const uygula = vi.fn()
    render(<Onay sayim={{ durum: 'tamam', metin: 'Sunucu saydı: 7 kayıt' }} onUygula={uygula} />)
    const dugme = screen.getByTestId('tehlike-uygula')
    expect(dugme).toBeDisabled()
    await user.type(screen.getByRole('textbox'), 'uyd firma')
    expect(dugme).toBeDisabled()
    expect(screen.getByText('Ad eşleşmedi')).toBeInTheDocument()
    await user.clear(screen.getByRole('textbox'))
    await user.type(screen.getByRole('textbox'), '  Uyd   Firma ')
    expect(dugme).toBeEnabled()
    await user.click(dugme)
    expect(uygula).toHaveBeenCalledTimes(1)
  })

  it('sunucu "etkilenecek kayıt yok" dediyse ya da onay adı yoksa düğme kapalı', () => {
    const tamam: TehlikeSayim = { durum: 'tamam', metin: 'x' }
    expect(tehlikeAcik({ sayim: tamam, beklenen: 'A', onay: 'A' })).toBe(true)
    expect(tehlikeAcik({ sayim: { ...tamam, bos: true }, beklenen: 'A', onay: 'A' })).toBe(false)
    expect(tehlikeAcik({ sayim: tamam, beklenen: null, onay: '' })).toBe(false)
    expect(tehlikeAcik({ sayim: tamam, beklenen: 'A', onay: 'A', ekGecerli: false })).toBe(false)
    expect(tehlikeAcik({ sayim: { durum: 'hata', neden: 'x' }, beklenen: 'A', onay: 'A' })).toBe(false)
  })
})

const RUNS = {
  toplam: 12,
  sayfa: 1,
  adet: 5,
  kayitlar: [
    { id: 14, ts: '2026-10-10 10:00:00', kaynak_tur: 'excel', kaynak_ad: 'uyd-kuru.xlsx', data_type: 'orders', dry_run: true, satir: 3, eklenen: 3, guncellenen: 0 },
    { id: 13, ts: '2026-10-10 09:30:00', kaynak_tur: 'excel', kaynak_ad: 'uyd-bos.xlsx', data_type: 'requisitions', dry_run: false, satir: 0, eklenen: 0, guncellenen: 0 },
    { id: 12, ts: '2026-10-10 09:00:00', kaynak_tur: 'excel', kaynak_ad: 'uyd-son.xlsx', data_type: 'orders', dry_run: false, satir: null, eklenen: 4, guncellenen: 1 },
    { id: 11, ts: '2026-10-09 09:00:00', kaynak_tur: 'excel', kaynak_ad: 'uyd-eski.xlsx', data_type: 'orders', dry_run: false, satir: 4, eklenen: 4, guncellenen: 0 },
  ],
}

function veriHandler(ek?: Handler): Handler {
  return (url, init) => {
    const e = ek?.(url, init)
    if (e) return e
    if (url.pathname === '/api/import/runs') return { status: 200, body: RUNS }
    if (url.pathname === '/api/settings/veri/durum') return { status: 200, body: { firmalar: [], turler: [], son_yedek: null, yedek_sayisi: 0, ilk_yonetici: null } }
    return happyHandler(url, init)
  }
}

describe('Yüklemeler — son 5, Geri al yalnız son yüklemede', () => {
  it('deneme ve hiçbir şey yazmayan kayıt atlanır; son gerçek yükleme seçilir', () => {
    const { kayitlar, toplam } = parseYuklemeler(RUNS)
    expect(toplam).toBe(12)
    expect(sonGeriAlinabilir(kayitlar)).toBe(12)
    expect(sonGeriAlinabilir(kayitlar.filter((k) => k.id !== 12 && k.id !== 11))).toBeNull()
  })

  it('tek Geri al son satırda; sayım "4 / 12"; bilinmeyen satır sayısı "—" (0 değil); tık geri alma akışını açar', async () => {
    const user = userEvent.setup()
    mockServer(veriHandler())
    renderApp('/ayarlar/veri/yuklemeler')
    const geri = await screen.findAllByTestId('yukleme-geri-al')
    expect(geri).toHaveLength(1)
    const satir = geri[0]!.closest('tr')!
    expect(within(satir).getByText('#12')).toBeInTheDocument()
    expect(within(satir).getAllByText('—').length).toBeGreaterThanOrEqual(1) // satır sayısı bilinmiyor: "—", 0 değil
    expect(within(satir).queryByText('0')).not.toBeInTheDocument()
    expect(screen.getByTestId('son-yuklemeler-tablo-alt')).toHaveTextContent('4 / 12')
    const bos = screen.getByText('#13').closest('tr')!
    expect(bos).toHaveTextContent('veri yazmadı')
    await user.click(geri[0]!)
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('islem=geri_al&run=12'))
  })

  it('sunucu "yalnız son yükleme" 409 verirse neden ekranda; onay adımı açılmaz', async () => {
    const user = userEvent.setup()
    const neden = 'Yalnız son yükleme geri alınır: #11 en son yükleme değil (son yükleme #12 — uyd-son.xlsx · orders).'
    mockServer(veriHandler((url) => (url.pathname === '/api/settings/veri/sayim' ? { status: 409, body: { detail: neden } } : undefined)))
    renderApp('/ayarlar/veri/yuklemeler?islem=geri_al&run=11')
    await user.click(await screen.findByRole('button', { name: 'Deneme sayımı' }))
    expect(await screen.findByText(/Yalnız son yükleme geri alınır: #11/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Devam: yedek ve onay' })).not.toBeInTheDocument()
    expect(screen.queryByTestId('tehlike-uygula')).not.toBeInTheDocument()
  })

  it('tehlikeli işlemler ayrı bölgede; çerçevenin altında eski "Veri yönetimi" başlığı yok', async () => {
    mockServer(veriHandler())
    renderApp('/ayarlar/veri/yuklemeler')
    const bolge = await screen.findByRole('region', { name: 'Tehlikeli işlemler' })
    expect(within(bolge).getByRole('button', { name: 'Kapsam seç' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Veri yönetimi' })).not.toBeInTheDocument()
    expect(screen.getAllByRole('heading', { name: 'Yüklemeler' })).toHaveLength(1)
  })
})

const ESLEME = {
  oneriler: [{ tur: 'bitisik', otomatik: false, guven: 0.7, anahtarlar: ['UYD BIR', 'UBIR'], yazimlar: ['Uyd Bir', 'UBIR'], kayit: 12, neden: 'baş harf ile soyad bitişik yazılmış' }],
  olasi_tekrar: 1,
  gruplar: [],
  kodlar: {},
  kisiler: [],
  tanim: 'Birleştirme kayıtları değiştirmez.',
}

describe('Veri düzeltme › Benzer adlar — Tür: Tedarikçi · Ürün · Kişi', () => {
  it('Kişi türü kişi tekrarlarını /api/ekip/kisi-esleme ucundan gösterir', async () => {
    const user = userEvent.setup()
    mockServer((url, init) => {
      if (url.pathname === '/api/ekip/kisi-esleme') return { status: 200, body: ESLEME }
      if (url.pathname === '/api/veri-duzeltme/benzer') return { status: 200, body: { kumeler: [] } }
      return happyHandler(url, init)
    })
    renderApp('/ayarlar/veri/duzeltme?sekme=benzer')
    await user.click(await screen.findByRole('radio', { name: 'Kişi 1' }))
    const k = await screen.findByTestId('kisi-tekrarlari')
    expect(await within(k).findByRole('checkbox', { name: 'UBIR' })).toBeChecked()
    expect(within(k).getByRole('button', { name: 'Birleştir' })).toBeEnabled()
  })

  it('kişi sayısı okunamazsa "Kişi" yazar, 0 yazmaz; eski "Veri düzeltme" alt başlığı yok', async () => {
    mockServer((url, init) => {
      if (url.pathname === '/api/ekip/kisi-esleme') return { status: 500, body: { detail: 'x' } }
      if (url.pathname === '/api/veri-duzeltme/benzer') return { status: 200, body: { kumeler: [] } }
      return happyHandler(url, init)
    })
    renderApp('/ayarlar/veri/duzeltme?sekme=benzer')
    expect(await screen.findByRole('radio', { name: 'Kişi' })).toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: 'Kişi 0' })).not.toBeInTheDocument()
    expect(screen.getAllByRole('heading', { name: 'Veri düzeltme' })).toHaveLength(1)
  })
})

// KAPI notu (P4): "belirsiz" rozeti ve birleştirme/geri alma testleri Kişi eşleme'den buraya taşındı
// (eski yerleri: t32b "kişi önerisinde belirsiz=true", t31b "öneri birleştirilir, geri alınır")
describe('Benzer adlar › Kişi — belirsiz rozet ve birleştirme (Kişi eşleme’den taşındı)', () => {
  const ONERILI = {
    ...ESLEME,
    oneriler: [
      { tur: 'bas_harf_soyad', otomatik: false, guven: 0.5, anahtarlar: ['A KURT', 'AHMET KURT'], yazimlar: ['A. Kurt', 'Uyd Kurt'], kayit: 12, neden: 'baş harf + soyad; kısa biçim birden çok kişiye uyuyor', belirsiz: true },
      { tur: 'harf_katlama', otomatik: true, guven: 0.95, anahtarlar: ['UYD BIR'], yazimlar: ['Uyd Bir', 'UYD BIR'], kayit: 9, neden: 'büyük/küçük harf', belirsiz: false },
    ],
    olasi_tekrar: 2,
  }

  it('belirsiz=true → "belirsiz eşleşme" sessiz rozeti; belirsiz olmayanda yok', async () => {
    const user = userEvent.setup()
    mockServer((url, init) => {
      if (url.pathname === '/api/ekip/kisi-esleme') return { status: 200, body: ONERILI }
      if (url.pathname === '/api/veri-duzeltme/benzer') return { status: 200, body: { kumeler: [] } }
      return happyHandler(url, init)
    })
    renderApp('/ayarlar/veri/duzeltme?sekme=benzer')
    await user.click(await screen.findByRole('radio', { name: 'Kişi 2' }))
    const kartlar = await screen.findAllByTestId('esleme-oneri')
    expect(kartlar).toHaveLength(2)
    expect(kartlar[0]).toHaveTextContent('belirsiz eşleşme')
    expect(kartlar[1]).not.toHaveTextContent('belirsiz eşleşme')
  })

  it('öneri birleştirilir (gövde: görünen ad + seçili yazımlar), geri alınır', async () => {
    const user = userEvent.setup()
    const s = mockServer((url, init) => {
      if (url.pathname === '/api/ekip/kisi-esleme' && init.method === 'POST')
        return { status: 200, body: { grup: { id: 'g1', kanonik: 'Uyd Bir', anahtarlar: ['UYD BIR', 'UBIR'], yazimlar: ['Uyd Bir', 'UBIR'], geri_alindi: false, etkilenen_kayit: 12 }, etkilenen_kayit: 12 } }
      if (url.pathname === '/api/ekip/kisi-esleme/g1/geri-al')
        return { status: 200, body: { id: 'g1', kanonik: 'Uyd Bir', anahtarlar: [], yazimlar: [], geri_alindi: true, etkilenen_kayit: 12 } }
      if (url.pathname === '/api/ekip/kisi-esleme') return { status: 200, body: ESLEME }
      if (url.pathname === '/api/veri-duzeltme/benzer') return { status: 200, body: { kumeler: [] } }
      return happyHandler(url, init)
    })
    renderApp('/ayarlar/veri/duzeltme?sekme=benzer')
    await user.click(await screen.findByRole('radio', { name: 'Kişi 1' }))
    const oneri = await screen.findByTestId('esleme-oneri')
    expect(oneri.textContent).toMatch(/12 kayıt/)
    fireEvent.click(within(oneri).getByRole('button', { name: 'Birleştir' }))
    await waitFor(() => expect(s.calls.find((c) => c.method === 'POST' && c.path === '/api/ekip/kisi-esleme')?.body).toEqual({ kanonik: 'Uyd Bir', yazimlar: ['Uyd Bir', 'UBIR'] }))
    const geri = await screen.findAllByRole('button', { name: /Geri al/ })
    fireEvent.click(geri[0]!)
    await waitFor(() => expect(s.calls.some((c) => c.method === 'POST' && c.path === '/api/ekip/kisi-esleme/g1/geri-al')).toBe(true))
  })
})

// KAPI ek (adım adım geri alma): geri alınan satır "geri alındı" der; Geri al bir sonraki uygun satıra geçer
describe('Yüklemeler — adım adım geri alma', () => {
  const GERI = {
    toplam: 3,
    sayfa: 1,
    adet: 5,
    son_geri_alinabilir: 11,
    kayitlar: [
      { id: 12, ts: '2026-10-10 09:00:00', kaynak_tur: 'excel', kaynak_ad: 'uyd-son.xlsx', data_type: 'orders', dry_run: false, satir: 5, eklenen: 5, guncellenen: 0, geri_alindi: true },
      { id: 11, ts: '2026-10-09 09:00:00', kaynak_tur: 'excel', kaynak_ad: 'uyd-onceki.xlsx', data_type: 'orders', dry_run: false, satir: 4, eklenen: 4, guncellenen: 0, geri_alindi: false },
      { id: 10, ts: '2026-10-08 09:00:00', kaynak_tur: 'excel', kaynak_ad: 'uyd-eski.xlsx', data_type: 'orders', dry_run: false, satir: 3, eklenen: 3, guncellenen: 0, geri_alindi: false },
    ],
  }

  it('geri alınmış satır "geri alındı" etiketli; Geri al sunucunun seçtiği bir önceki satırda', async () => {
    mockServer(veriHandler((url) => (url.pathname === '/api/import/runs' ? { status: 200, body: GERI } : undefined)))
    renderApp('/ayarlar/veri/yuklemeler')
    const geri = await screen.findAllByTestId('yukleme-geri-al')
    expect(geri).toHaveLength(1)
    expect(geri[0]!.closest('tr')).toHaveTextContent('#11')
    const ilk = screen.getByText('#12').closest('tr')!
    expect(ilk).toHaveTextContent('geri alındı')
    expect(within(ilk).queryByTestId('yukleme-geri-al')).not.toBeInTheDocument()
    expect(screen.getByText('#11').closest('tr')).not.toHaveTextContent('geri alındı')
  })

  it('sunucu alanı yoksa istemci aynası geri alınmış satırı atlar; sunucu null derse düğme yok', () => {
    const eski: Record<string, unknown> = { ...GERI }
    delete eski.son_geri_alinabilir
    const a = parseYuklemeler(eski)
    expect(a.sunucuSon).toBeUndefined()
    expect(sonGeriAlinabilir(a.kayitlar)).toBe(11)
    expect(parseYuklemeler({ ...GERI, son_geri_alinabilir: null }).sunucuSon).toBeNull()
  })
})
