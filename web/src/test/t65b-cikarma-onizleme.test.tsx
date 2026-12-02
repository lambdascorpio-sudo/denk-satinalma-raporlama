import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router'
import { ADMIN, COMPANIES, happyHandler, mockServer, renderApp, type Handler } from './harness'
import { farkMetni } from '../pages/raporlar/HaricAlanlari'
import { CikarDialog } from '../pages/raporlar/RaporCikarma'
import { kuralOnizlemeOku } from '../pages/ayarlar/haric/haricVeri'
import { haricYetkiOku } from '../pages/raporlar/haric'

/**
 * Tur 65-B — (1) satırı tek kayda inmeyen (toplam / oran) hazır raporda menü GİZLENMEZ: "Rapordan çıkar" kilitli +
 * nedeni yazılı; Tur 66-A: menüde kalıcı kural yönlendirmesi YOK (kalıcı kural yalnız Ayarlar › Hesap kuralları).
 * (2) Ayarlar › Hariç tutma › Ekle: kayıt seçilince kural KAYDEDİLMEDEN önce → sonra (önizleme ucu; Kuralı ekle değil),
 * fark = etkilenen kalem + tutar farkı; sayı yoksa "veri yok", zaten kurallıysa "fark yok". Sayılar uydurma.
 */
const ok = (body: unknown) => ({ status: 200, body })
const NEDEN_TOPLU = 'Bu raporda satır çıkarılamaz — satır tek kayda inmiyor (toplam / oran satırı); kalıcı kural da bu raporun sayılarını değiştirmez (rapor fiyat / tasarruf ölçüsü kullanmıyor)'

const HAZIR_AY = {
  id: 'aylik-harcama',
  konu: 'harcama',
  soru: 'Aylara göre ne kadar harcadık?',
  aciklama: 'Ay başına harcama.',
  cevap: 'Uydurma cevap.',
  sayilar: [],
  tablo: {
    sutunlar: [
      { anahtar: 'ay', baslik: 'Ay', tur: 'text' },
      { anahtar: 'harcama', baslik: 'Harcama (TL)', tur: 'money' },
    ],
    satirlar: [
      { ay: '2025-01', harcama: 1700, haric_hedef: null },
      { ay: '2025-02', harcama: 1000, haric_hedef: null },
    ],
    kayit_sutun: 'ay',
    toplam: { harcama: 2700 },
    satir_sayisi: 2,
    kesildi: false,
  },
  grafik: null,
  dayanak: { kayit: 9, kur_yok: 0, veri_yok: [], kapsam_notu: null, notlar: [], uygulanmayan_suzgecler: [] },
  kapsam: { yil: null, firma: null, f: [] },
  motor_tanimi: { taban: 'firma', olculer: ['harcama', 'siparis_sayisi'], gruplar: ['ay'] },
  kilit: null,
}
const topluYetki = (kurabilir: boolean) => ({
  cikarabilir: false,
  neden: NEDEN_TOPLU,
  kural_kurabilir: kurabilir,
  kural_neden: kurabilir ? null : 'Kalıcı kuralı yalnız yönetici kurar',
  not_degistirebilir: true,
  duzey: null,
  kalem_de: false,
  yalniz_kural: true,
  toplu: true,
  kural_etkili: false,
  kopya_notu: null,
  nedenler: [{ anahtar: 'diger', ad: 'Diğer' }],
  aciklama_sinir: [10, 160],
})
function aySunucu(yetki: unknown): Handler {
  return (url) => {
    const p = url.pathname
    if (p === '/api/auth/me') return ok(ADMIN)
    if (p === '/api/analytics/companies') return ok(COMPANIES)
    if (p === '/api/raporlar/katalog') return ok({ tabanlar: [], boyutlar: [], olculer: [], konular: [] })
    if (p === '/api/raporlar/hazir/aylik-harcama') return ok({ ...HAZIR_AY, haric_yetki: yetki })
    if (p === '/api/raporlar') return ok([])
    return p.startsWith('/api/filters') ? ok({ fields: [], hidden_empty: [] }) : undefined
  }
}

describe('t65b toplu satırlı hazır rapor: menü gizlenmez', () => {
  it('okuma: toplu bayrağı ve null düzey', () => {
    const y = haricYetkiOku(topluYetki(true))
    expect(y?.toplu).toBe(true)
    expect(y?.duzey).toBeNull()
    expect(haricYetkiOku({ cikarabilir: true, duzey: 'urun' })?.toplu).toBe(false)
  })

  it('Rapordan çıkar kilitli + düz neden; seçim kutusu yok; menüde kalıcı kural yönlendirmesi yok (Tur 66-A)', async () => {
    const { calls } = mockServer(aySunucu(topluYetki(true)))
    renderApp('/raporlar/hazir/aylik-harcama')
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    expect(within(tablo).queryByRole('checkbox')).toBeNull()
    fireEvent.click(within(tablo).getAllByRole('button', { name: /^Satır eylemleri: / })[0]!)
    expect(await screen.findByRole('menuitem', { name: /Rapordan çıkar/ })).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getAllByRole('menuitem')).toHaveLength(1)
    expect(document.body).toHaveTextContent('Bu raporda satır çıkarılamaz — satır tek kayda inmiyor (toplam / oran satırı)')
    expect(document.body).not.toHaveTextContent('kalıcı kural da bu raporun sayılarını değiştirmez')
    expect(screen.queryByRole('menuitem', { name: /Kalıcı kural/ })).toBeNull()
    expect(calls.some((x) => x.method === 'POST')).toBe(false)
  })

  it('yönetici değilse de menüde yalnız kilitli Rapordan çıkar (kalıcı kural yok)', async () => {
    mockServer(aySunucu(topluYetki(false)))
    renderApp('/raporlar/hazir/aylik-harcama')
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    fireEvent.click(within(tablo).getAllByRole('button', { name: /^Satır eylemleri: / })[0]!)
    expect(await screen.findByRole('menuitem', { name: /Rapordan çıkar/ })).toHaveAttribute('aria-disabled', 'true')
    expect(screen.queryByRole('menuitem', { name: /Kalıcı kural/ })).toBeNull()
  })
})

const OLCUM = (k: number, s: number, t: number | null) => ({ kalem: k, siparis: s, tutar: t, agirlik_kg: null, miktar: [], olculer: {} })
const ONIZLEME = { once: OLCUM(412, 168, 18420000), sonra: OLCUM(348, 146, 16280000), fark: { kalem: 64, siparis: 22, tutar: 2140000 }, zaten_kural: false, kapsam: 'Fiyat ve tasarruf hesabına giren kalemler' }

describe('t65b Ayarlar › Hariç tutma › Ekle: önce → sonra önizleme', () => {
  it('okuma ve özet metni: fark kalem + tutar; sayı yoksa "veri yok"; zaten kurallıysa "fark yok"', () => {
    const e = kuralOnizlemeOku(ONIZLEME)!
    expect(e.farkKalem).toBe(64)
    expect(e.once?.kalem).toBe(412)
    expect(farkMetni(e)).toMatch(/^64 kalem hesaptan çıkar · tutar farkı /)
    expect(farkMetni({ ...e, farkTutar: null, farkKalem: null })).toContain('kalem: veri yok · tutar: veri yok')
    expect(farkMetni({ ...e, zatenKural: true })).toContain('fark yok')
    expect(kuralOnizlemeOku(null)).toBeNull()
  })

  it('kayıt seçilince önizleme ucu çağrılır (kural yazılmaz), önce → sonra şeridi + fark; firma değişince yeniden', async () => {
    const { calls } = mockServer((url, init) => {
      if (url.pathname === '/api/ayarlar/haric-tutma' && init.method === 'GET') return ok({ kurallar: [], etkin: 0, geri_alinan: 0, bos: 'Hariç tutma kuralı yok' })
      if (url.pathname === '/api/ara') return ok({ gruplar: [{ tur: 'urun', sonuclar: [{ kimlik: 41, baslik: 'Uydurma palet', alt: 'Kod UP' }] }] })
      if (url.pathname === '/api/orders/items') return ok({ data: [] })
      if (url.pathname === '/api/ayarlar/haric-tutma/onizleme' && init.method === 'POST') return ok(ONIZLEME)
      return happyHandler(url, init)
    })
    renderApp('/ayarlar/kurallar/haric')
    fireEvent.click(within(await screen.findByTestId('haric-bos')).getByRole('button', { name: 'Ekle' }))
    const dlg = await screen.findByTestId('haric-ekle')
    expect(within(dlg).getByTestId('haric-ekle-onizleme')).toHaveTextContent('Kayıt seçilince etki burada hesaplanır')
    fireEvent.change(within(dlg).getByTestId('haric-ekle-ara'), { target: { value: 'uyd' } })
    const sec = within(dlg).getByTestId('haric-ekle-secim')
    await waitFor(() => expect(sec).not.toBeDisabled())
    fireEvent.click(sec)
    fireEvent.click(await screen.findByRole('option', { name: /^Uydurma palet/ }))
    const fark = await within(dlg).findByTestId('haric-ekle-fark')
    expect(fark.textContent).toMatch(/^64 kalem hesaptan çıkar · tutar farkı /)
    expect(within(dlg).getByLabelText('Etki · önce → sonra')).toBeInTheDocument()
    const ilk = calls.filter((x) => x.path === '/api/ayarlar/haric-tutma/onizleme')
    expect(ilk.at(-1)?.body).toEqual({ duzey: 'urun', hedefler: [41] })
    expect(calls.some((x) => x.method === 'POST' && x.path === '/api/ayarlar/haric-tutma')).toBe(false)
    const firma = await within(dlg).findByTestId('haric-ekle-firma')
    fireEvent.change(firma, { target: { value: '5' } })
    await waitFor(() => expect(calls.filter((x) => x.path === '/api/ayarlar/haric-tutma/onizleme').at(-1)?.body).toHaveProperty('firma_id'))
  })
})

// ── Ek (Tur 66-A): motorsuz hazır raporda diyalog açılsa bile kalıcı kural yolu YOK — yalnız bu rapor, düğme kilitli ──
function motorsuzDiyalog() {
  const y = haricYetkiOku({ ...topluYetki(true), toplu: false, duzey: 'urun', neden: 'Bu raporda satır çıkarılamaz — kendin-kur tanımı yok' })
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <CikarDialog
          hedefler={[{ hedef: 41, ad: 'Uydurma palet' }]}
          duzey="urun"
          yetki={y}
          kaynak={{ tur: 'hazir', hazirId: 'tek-kaynak', kapsam: {} }}
          sonuc={null}
          simdiki={null}
          raporAdiVarsayilan="x"
          onClose={() => {}}
          onBitti={() => {}}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('t65b/66-A çıkarma diyaloğu: kapsam yalnız bu rapor', () => {
  it('başlık Rapordan çıkar, kalıcı kural seçeneği/şeridi yok, Ayarlar ucu çağrılmaz, düğme kilitli', async () => {
    const { calls } = mockServer(() => undefined)
    motorsuzDiyalog()
    const dlg = await screen.findByTestId('cikar-dialog')
    expect(within(dlg).getByRole('heading', { name: 'Rapordan çıkar' })).toBeInTheDocument()
    expect(within(dlg).queryByRole('radio', { name: /Kalıcı kural/ })).toBeNull()
    expect(within(dlg).getByTestId('cikar-kapsam')).toHaveTextContent('Yalnız bu rapor')
    expect(screen.queryByTestId('cikar-kural-etki')).toBeNull()
    expect(within(dlg).getByRole('button', { name: 'Rapordan çıkar' })).toBeDisabled()
    expect(calls.some((x) => x.path.startsWith('/api/ayarlar/haric-tutma'))).toBe(false)
  })
})
