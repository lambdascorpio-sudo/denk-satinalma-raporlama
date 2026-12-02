/**
 * Tur 4 M2-b düzeltme turu (DENETIM-m2b.md B1–B8 + test boşlukları M5–M8).
 * Her test, denetimdeki mutasyonda KIRMIZI olacak biçimde yazıldı (kanıt: RAPOR-m2b.md "Düzeltme turu").
 */
import { describe, expect, it } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { QueryClientProvider } from '@tanstack/react-query'
import { App } from '../App'
import { createQueryClient } from '../api/query'
import { ADMIN, happyHandler, mockServer, renderApp, type Handler } from './harness'
import { trSayi } from '../pages/yonetim/sayi'

const USERS = [
  { id: 1, username: 'admin', role: 'admin', is_active: 1, created_at: '2026-09-01 10:00:00', all_companies: true, firmalar: [] },
  { id: 2, username: 'veli', role: 'viewer', is_active: 1, created_at: '2026-09-20 09:30:00', all_companies: true, firmalar: [] },
]
const TYPES = {
  orders: {
    label: 'Siparişler',
    fields: {
      order_no: { label: 'Sipariş No', required: true },
      approval_date: { label: 'Sipariş Onay Tarihi', required: false },
      amount_excl_tax: { label: 'Tutar (KDV Hariç)', required: false },
    },
  },
}
const PREVIEW = {
  headers: ['SIP_NO', 'TARIH', 'TUTAR'],
  preview_rows: [['1', '31.02.2026', 'abc']],
  total_rows: 2,
  uyarilar: [],
  baslik: { ilk_satir_baslik: true },
  suggested_mappings: { orders: { order_no: 0, approval_date: 1, amount_excl_tax: 2 } },
  tur_onerisi: { tur: 'tam_kayit', data_type: 'orders', gerekce: 'x' },
}
const BASE = { ok: true, inserted: 1, updated: 0, total_rows: 2, dry_run: true, stopped_early: false, free_fields: [], free_fields_dropped: [], unmapped_empty_columns: [] }

function h(extra: Handler = () => undefined): Handler {
  return (url, init) => {
    const x = extra(url, init)
    if (x) return x
    switch (url.pathname) {
      case '/api/auth/users':
        return { status: 200, body: USERS }
      case '/api/import/data-types':
        return { status: 200, body: TYPES }
      case '/api/import/runs':
        return { status: 200, body: { toplam: 0, kayitlar: [] } }
      case '/api/import/paste/preview':
        return { status: 200, body: PREVIEW }
      case '/api/settings/':
        return { status: 200, body: {} }
    }
    return happyHandler(url, init)
  }
}

async function tamOnceDene(dry: unknown) {
  const user = userEvent.setup()
  const srv = mockServer(h((url) => (url.pathname === '/api/import/paste/apply' ? { status: 200, body: dry } : undefined)))
  renderApp('/iceri-aktar')
  await user.type(await screen.findByLabelText('Yapıştır'), 'x')
  await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
  const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
  await waitFor(() => expect(devam).toBeEnabled())
  await user.click(devam)
  await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
  // T11C: öneriler onaysız uygulanmaz — önce onaylanır
  await user.click(await screen.findByRole('button', { name: 'Tümünü onayla' }))
  await user.click(await screen.findByRole('button', { name: 'Önizle ve uygula' }))
  await screen.findByText('Önce dene · hiçbir veri değişmedi')
  return { user, ...srv }
}

// Tur 53 P1 (Mesaj 38): eşikler Hesap kurallarında; aynı Türkçe sayı kuralı satır altı düzenlemede (kuralVeri.yeniDegerDogrula)
const esikKural = (anahtar: string, ad: string, birim: string, tur: string) => ({
  anahtar, konu: 'risk', konu_adi: 'Risk', ad, aciklama: null, birim, tur, min: 0, maks: null, kullanan: [], deger: null, varsayilan: null,
  varsayilandan_farkli: null, degerler_farkli: false, okuma_hatasi: null, firma_istisnasi: null,
  son_degisiklik: { durum: 'kayit_yok', kayit_baslangic: null }, anahtarlar: [{ anahtar, depo: 'settings', deger: null, varsayilan: null, kayitli: false }],
})
const ESIK_KURALLARI = { toplam: 2, denetim_baslangic: null, konular: [{ anahtar: 'risk', ad: 'Risk', kural_sayisi: 2 }],
  kurallar: [esikKural('analiz_tek_kaynak_esik_tl', 'Tek kaynak harcama sınırı', 'TL', 'sayi'), esikKural('analiz_gecikme_esik_gun', 'Gecikme sınırı', 'gün', 'tamsayi')] }
const kurallarUcu: Handler = (url) => (url.pathname === '/api/ayarlar/kurallar' ? { status: 200, body: ESIK_KURALLARI } : undefined)
const duzenle = async (user: ReturnType<typeof userEvent.setup>, anahtar: string) => {
  await user.click(within(await screen.findByTestId(`kural-${anahtar}`)).getByRole('button', { name: 'Değiştir' }))
  return screen.getByTestId(`kural-onay-${anahtar}`)
}

describe('B3/B4 kısmi onay kapısı', () => {
  it('yalnız ATLANAN satır varsa yeşil "sorun yok" yok, uyarı + onay olmadan Uygula kapalı; neden uydurulmaz', async () => {
    const { user } = await tamOnceDene({ ...BASE, skipped: 1, errors: [], partial: false, quality: {} })
    expect(screen.queryByText(/satır yok$/)).not.toBeInTheDocument()
    expect(screen.getByTestId('kismi-uyari')).toHaveTextContent('1 satır yazılmayacak — 0 hatalı, 1 atlanan')
    expect(screen.queryByText(/zorunlu alanı boş/)).not.toBeInTheDocument()
    const uygula = screen.getByRole('button', { name: 'Uygula (önce yedek alınır)' })
    expect(uygula).toBeDisabled()
    await user.click(screen.getByRole('checkbox', { name: /1 satırın yazılmayacağını anladım/ }))
    expect(uygula).toBeEnabled()
  })

  it('okunamayan tarih/sayı: "satır yazılır ama alan boş kalır" yazılır ve onay ister; alan adları Türkçe', async () => {
    const q = {
      unparsed_date: { fields: { approval_date: 1 }, examples: [{ row: 2, field: 'approval_date', value: '31.02.2026' }] },
      unparsed_number: { fields: { amount_excl_tax: 1 }, examples: [] },
    }
    await tamOnceDene({ ...BASE, skipped: 0, errors: [], partial: false, quality: q })
    expect(screen.getByTestId('kismi-uyari')).toHaveTextContent('2 hücrede okunamayan değer var — bu satırlar yazılır ama o alan boş (veri yok) kalır')
    expect(screen.getByRole('button', { name: 'Uygula (önce yedek alınır)' })).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: /2 okunamayan değerin boş \(veri yok\) kalacağını anladım/ })).toBeInTheDocument()
    expect(screen.getByText(/Sipariş Onay Tarihi: 1/)).toBeInTheDocument()
    expect(screen.queryByText(/approval_date|amount_excl_tax/)).not.toBeInTheDocument()
  })

  it('hiç sorun yoksa yeşil kart ve onaysız Uygula açık', async () => {
    await tamOnceDene({ ...BASE, skipped: 0, errors: [], partial: false, quality: {} })
    expect(screen.getByText('Hatalı, atlanan ya da okunamayan satır yok')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Uygula (önce yedek alınır)' })).toBeEnabled()
  })
})

describe('B5 ham adlar', () => {
  it('yükleme geçmişinde veri türü, mod ve kaynak Türkçe etiketle', async () => {
    mockServer(
      h((url) =>
        url.pathname === '/api/import/runs'
          ? {
              status: 200,
              body: {
                toplam: 2,
                kayitlar: [
                  { id: 1, ts: '2026-09-25 10:00:00', kaynak_tur: 'excel', kaynak_ad: 'dokum.xlsx', data_type: 'orders_sa', mode: 'merge', dry_run: false },
                  { id: 2, ts: '2026-09-25 11:00:00', kaynak_tur: 'pano', kaynak_ad: 'pano', data_type: 'zenginlestirme:products', mode: 'yeniyi_al', dry_run: false },
                ],
              },
            }
          : undefined,
      ),
    )
    renderApp('/iceri-aktar?sekme=gecmis')
    const t = await screen.findByRole('grid', { name: 'Yükleme geçmişi' })
    expect(t).toHaveTextContent('Siparişler')
    expect(t).toHaveTextContent('ekle / güncelle')
    expect(t).toHaveTextContent('Excel · dokum.xlsx')
    expect(t).toHaveTextContent('Zenginleştirme · ürün')
    expect(t).toHaveTextContent('yeniyi al')
    expect(t.textContent).not.toMatch(/orders_sa|merge|zenginlestirme:|yeniyi_al|pano · pano/)
  })
})

const ZEN_PREVIEW = { ...PREVIEW, headers: ['KOD', 'GRUP'], preview_rows: [['A1', 'G']], tur_onerisi: { tur: 'zenginlestirme', anahtar: { tur: 'urun_kodu', sutun: 0 }, gerekce: 'anahtar' } }
function zenSonuc(karar: string, eslesmeyen = 1) {
  return {
    anahtar: { tur: 'urun_kodu', sutun: 0, baslik: 'KOD', hedef: 'products', etiket: 'Ürün / malzeme kodu' },
    alanlar: [{ sutun: 1, baslik: 'GRUP', alan: 'malzeme_grubu', tur: 'taninan', yazilabilir: true, neden: null }],
    satir: 3, eslesen: 2, eslesme_orani_pct: 66.7,
    eslesmeyen: { sayi: eslesmeyen, liste: eslesmeyen ? [{ satir: 3, anahtar: 'ZZ', oneri: null }] : [] },
    belirsiz: { sayi: 0 }, anahtarsiz: { sayi: 0 }, ic_celiski: { sayi: 0 },
    catisma: { sayi: 1, yeniyi_alan: 0, eskiyi_koruyan: 1, liste: [{ satir: 2, anahtar: 'A1', alan: 'malzeme_grubu', eski: 'Eski', yeni: 'Yeni', kaynak: 'elle', karar }] },
    hatalar: [], degisen_kayit: 0, kapsam: null, dry_run: true,
  }
}

describe('B6/B7 zenginleştirme', () => {
  it('eşleşmeyen satır onay ister; karar "Önce dene"den sonra değişirse önizleme geçersiz ve Uygula kapalı', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(
      h((url, init) => {
        if (url.pathname === '/api/import/paste/preview') return { status: 200, body: ZEN_PREVIEW }
        if (url.pathname === '/api/import/enrich/preview') {
          const k = (init.body ? JSON.parse(String(init.body)) : {}).catismada
          return { status: 200, body: zenSonuc(k ?? 'eskiyi_koru') }
        }
        return undefined
      }),
    )
    renderApp('/iceri-aktar')
    await user.type(await screen.findByLabelText('Yapıştır'), 'x')
    await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
    const devam = await screen.findByRole('button', { name: 'Devam: sütun eşleme' })
    await waitFor(() => expect(devam).toBeEnabled())
    await user.click(devam)
    await user.click(await screen.findByRole('button', { name: 'Önce dene' }))
    const tablo = await screen.findByRole('table', { name: 'Çakışmalar' })
    expect(tablo).toHaveTextContent('Malzeme Grubu')
    expect(tablo).toHaveTextContent('eskiyi koru')
    expect(tablo.textContent).not.toMatch(/malzeme_grubu|eskiyi_koru/)
    const uygula = screen.getByRole('button', { name: 'Uygula (önce yedek alınır)' })
    expect(uygula).toBeDisabled() // 1 eşleşmeyen → onay şart (B7)
    await user.click(screen.getByRole('checkbox', { name: /1 satırın yazılmayacağını anladım/ }))
    expect(uygula).toBeEnabled()

    await user.click(screen.getByRole('radio', { name: 'tümünde yeniyi al' }))
    expect(await screen.findByText('Çakışma kararı değişti — önizleme geçersiz')).toBeInTheDocument()
    expect(uygula).toBeDisabled()
    expect(screen.queryByRole('checkbox', { name: /yazılmayacağını/ })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Kararla yeniden dene' }))
    await waitFor(() => expect(screen.queryByText('Çakışma kararı değişti — önizleme geçersiz')).not.toBeInTheDocument())
    expect(within(screen.getByRole('table', { name: 'Çakışmalar' })).getByText('yeniyi al')).toBeInTheDocument()
    expect(calls.filter((c) => c.path === '/api/import/enrich/preview').map((c) => (c.body as { catismada?: string }).catismada)).toEqual([undefined, 'yeniyi_al'])
    expect(calls.some((c) => c.path === '/api/import/enrich/apply')).toBe(false)
  })
})

describe('B6 yalnız karar değişikliği', () => {
  it('onay gerektirmeyen önizlemede de karar değişince Uygula kapanır', async () => {
    const user = userEvent.setup()
    mockServer(
      h((url, init) => {
        if (url.pathname === '/api/import/paste/preview') return { status: 200, body: ZEN_PREVIEW }
        if (url.pathname === '/api/import/enrich/preview') {
          const k = (init.body ? JSON.parse(String(init.body)) : {}).catismada
          return { status: 200, body: zenSonuc(k ?? 'eskiyi_koru', 0) }
        }
        return undefined
      }),
    )
    renderApp('/iceri-aktar')
    await user.type(await screen.findByLabelText('Yapıştır'), 'x')
    await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
    const devam = await screen.findByRole('button', { name: 'Devam: sütun eşleme' })
    await waitFor(() => expect(devam).toBeEnabled())
    await user.click(devam)
    await user.click(await screen.findByRole('button', { name: 'Önce dene' }))
    await screen.findByRole('table', { name: 'Çakışmalar' })
    const uygula = screen.getByRole('button', { name: 'Uygula (önce yedek alınır)' })
    expect(uygula).toBeEnabled()
    await user.click(screen.getByRole('radio', { name: 'tümünde yeniyi al' }))
    expect(uygula).toBeDisabled()
  })
})

describe('B8 Türkçe sayı girişi', () => {
  it('ayrıştırıcı: binlik nokta, ondalık virgül, belirsiz/hatalı biçim reddedilir, tam sayıda ondalık hata', () => {
    expect(trSayi('50.000')).toEqual({ ok: true, value: 50000 })
    expect(trSayi('1.234.567,5')).toEqual({ ok: true, value: 1234567.5 })
    expect(trSayi('2,5')).toEqual({ ok: true, value: 2.5 })
    expect(trSayi(' 90 ')).toEqual({ ok: true, value: 90 })
    for (const bad of ['2.5', '1.23', 'abc', '1e3', '', '5,', ',5', '1..000', 'Infinity']) expect(trSayi(bad).ok).toBe(false)
    expect(trSayi('2,5', { tamsayi: true }).ok).toBe(false)
    expect(trSayi('-3', { min: 0 }).ok).toBe(false)
  })

  it('eşik ekranı: "50.000" elli bin olarak gider; tam sayı alanına "2,5" hata verir ve istek atılmaz', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(h((url, init) => kurallarUcu(url, init) ?? (init.method === 'PUT' ? { status: 200, body: { ok: true } } : undefined)))
    renderApp('/ayarlar?bolum=esikler')
    const tlSatir = await duzenle(user, 'analiz_tek_kaynak_esik_tl')
    await user.type(within(tlSatir).getByLabelText(/harcama sınırı yeni değer/), '50.000')
    await user.click(within(tlSatir).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')).toMatchObject({ path: '/api/settings/analiz_tek_kaynak_esik_tl', body: { value: '50000' } }))

    const row = await duzenle(user, 'analiz_gecikme_esik_gun')
    const gun = within(row).getByLabelText(/Gecikme sınırı yeni değer/)
    await user.type(gun, '2,5')
    expect(within(row).getByRole('alert')).toHaveTextContent('Tam sayı olmalı')
    expect(within(row).getByRole('button', { name: 'Kaydet' })).toBeDisabled()
    await user.clear(gun)
    await user.type(gun, 'abc')
    expect(within(row).getByRole('button', { name: 'Kaydet' })).toBeDisabled()
    expect(calls.filter((c) => c.method === 'PUT')).toHaveLength(1)
  })
})

describe('Kullanıcılar: B1/B2 + silme', () => {
  it('kendi satırı: geçici şifre düğmesi YOK, sil ve pasifleştir kapalı', async () => {
    const user = userEvent.setup()
    mockServer(h())
    renderApp('/ayarlar/erisim/kullanicilar')
    await user.click(within(await screen.findByRole('grid', { name: 'Kullanıcılar' })).getByRole('button', { name: 'admin' }))
    // Tur 32-B: rol/firma seçicileri yerine tek Profil seçicisi (mesaj22) — panel yüklendi göstergesi
    await screen.findByRole('combobox', { name: 'Profil' })
    expect(screen.queryByRole('button', { name: 'Yeni geçici şifre' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sil' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Hesabı pasifleştir' })).toBeDisabled()
  })

  it('başkasına geçici şifre: onay diyaloğu (eski şifre kalıcı geçersiz), onaysız istek yok', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(h((_url, init) => (init.method === 'PUT' ? { status: 200, body: { ok: true } } : undefined)))
    renderApp('/ayarlar/erisim/kullanicilar')
    await user.click(within(await screen.findByRole('grid', { name: 'Kullanıcılar' })).getByRole('button', { name: 'veli' }))
    await user.click(await screen.findByRole('button', { name: 'Yeni geçici şifre' }))
    const dlg = await screen.findByRole('dialog')
    expect(dlg).toHaveTextContent('Eski şifre kalıcı olarak geçersiz olur')
    expect(within(dlg).getByRole('button', { name: 'Vazgeç' })).toHaveFocus()
    expect(calls.some((c) => c.method === 'PUT')).toBe(false)
    await user.click(within(dlg).getByRole('button', { name: 'Geçici şifre ver' }))
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.path).toBe('/api/auth/users/2'))
    expect((calls.find((c) => c.method === 'PUT')!.body as { password: string }).password).toMatch(/^[A-Za-z0-9]{4}-[A-Za-z0-9]{4}-[A-Za-z0-9]{4}$/)
    expect(await screen.findByLabelText('Geçici şifre')).toBeInTheDocument()
  })

  it('silme: diyalog olmadan DELETE atılmaz; onayla tek DELETE', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(h((_url, init) => (init.method === 'DELETE' ? { status: 200, body: { ok: true } } : undefined)))
    renderApp('/ayarlar/erisim/kullanicilar')
    await user.click(within(await screen.findByRole('grid', { name: 'Kullanıcılar' })).getByRole('button', { name: 'veli' }))
    await user.click(await screen.findByRole('button', { name: 'Sil' }))
    const dlg = await screen.findByRole('dialog')
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false)
    await user.click(within(dlg).getByRole('button', { name: 'Kullanıcıyı sil' }))
    await waitFor(() => expect(calls.filter((c) => c.method === 'DELETE').map((c) => c.path)).toEqual(['/api/auth/users/2']))
  })
})

describe('Çıkışta önbellek', () => {
  it('çıkıştan hemen sonra (yeni girişten ÖNCE) bellekte önceki kullanıcının veri sorgusu kalmaz', async () => {
    const user = userEvent.setup()
    let giris = true
    mockServer((url, init) => {
      if (url.pathname === '/api/auth/logout') {
        giris = false
        return { status: 200, body: { ok: true } }
      }
      if (url.pathname === '/api/auth/me') return giris ? { status: 200, body: ADMIN } : { status: 401, body: { detail: 'yok' } }
      return happyHandler(url, init)
    })
    const qc = createQueryClient()
    qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={['/ozet']}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await screen.findByTestId('kpi-list')
    expect(qc.getQueryCache().getAll().some((q) => q.queryKey[0] !== 'auth')).toBe(true)
    await user.click(screen.getByRole('button', { name: /Kullanıcı menüsü/ })) // Tur 6: Çıkış kullanıcı menüsünde
    await user.click(screen.getByRole('button', { name: 'Çıkış' }))
    await screen.findByRole('heading', { name: 'Giriş' })
    expect(qc.getQueryCache().getAll().filter((q) => q.queryKey[0] !== 'auth')).toEqual([])
  })
})
