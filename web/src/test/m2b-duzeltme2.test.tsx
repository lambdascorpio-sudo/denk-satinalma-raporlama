/**
 * Tur 4 M2-b düzeltme turu 2 (DENETIM-m2b-2.md): Y2 "Şifremi değiştir", Y3 serbest alan adı, Y4 "0.500",
 * skipped=null / 50 hata sınırı, eşik önizlemesi, M-a veri değişince sorgu geçersizleştirme.
 */
import { describe, expect, it } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { QueryClientProvider, type QueryClient } from '@tanstack/react-query'
import { App } from '../App'
import { createQueryClient } from '../api/query'
import { ADMIN, happyHandler, mockServer, renderApp, type Handler } from './harness'
import { trSayi } from '../pages/yonetim/sayi'

const TYPES = { orders: { label: 'Siparişler', fields: { order_no: { label: 'Sipariş No', required: true } } } }
const PREVIEW = {
  headers: ['SIP_NO'], preview_rows: [['1']], total_rows: 1, uyarilar: [], baslik: { ilk_satir_baslik: true },
  suggested_mappings: { orders: { order_no: 0 } }, tur_onerisi: { tur: 'tam_kayit', data_type: 'orders', gerekce: 'x' },
}
const TEMIZ = { ok: true, inserted: 1, updated: 0, skipped: 0, errors: [], total_rows: 1, partial: false, stopped_early: false, quality: {}, free_fields: [], free_fields_dropped: [], unmapped_empty_columns: [] }

function h(extra: Handler = () => undefined): Handler {
  return (url, init) => {
    const x = extra(url, init)
    if (x) return x
    switch (url.pathname) {
      case '/api/import/data-types':
        return { status: 200, body: TYPES }
      case '/api/import/runs':
        return { status: 200, body: { toplam: 0, kayitlar: [] } }
      case '/api/import/paste/preview':
        return { status: 200, body: PREVIEW }
      case '/api/settings/':
        return { status: 200, body: {} }
      case '/api/settings/backups':
        return { status: 200, body: [{ name: 'y2.db', created_at: '2026-09-25T18:40:00', reason: 'elle', size: 1 }, { name: 'y1.db', created_at: '2026-09-15T09:12:00', reason: 'elle', size: 1 }] }
    }
    return happyHandler(url, init)
  }
}

function renderWith(path: string): QueryClient {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return qc
}

async function onceDene(user: ReturnType<typeof userEvent.setup>) {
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

describe('Y2 Şifremi değiştir (kabuk menüsü)', () => {
  it('menüden açılır; kurallar kapıyla aynı; mevcut + yeni şifreyle change-password çağrılır', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(h((url, init) => (url.pathname === '/api/auth/change-password' && init.method === 'POST' ? { status: 200, body: { ok: true } } : undefined)))
    renderApp('/ozet')
    await user.click(await screen.findByRole('button', { name: /Kullanıcı menüsü/ })) // Tur 6: kullanıcı menüsünde
    await user.click(await screen.findByRole('button', { name: 'Şifremi değiştir' }))
    const dlg = await screen.findByRole('dialog', { name: 'Şifremi değiştir' })
    expect(within(dlg).getByLabelText('Mevcut şifre')).toHaveFocus()
    expect(within(dlg).getByRole('list', { name: 'Şifre kuralları' })).toHaveTextContent('En az 8 karakter')
    await user.type(within(dlg).getByLabelText('Mevcut şifre'), 'Eski-Sifre-1')
    await user.type(within(dlg).getByLabelText('Yeni şifre'), 'kisa')
    await user.type(within(dlg).getByLabelText('Yeni şifre (tekrar)'), 'kisa')
    await user.click(within(dlg).getByRole('button', { name: 'Şifreyi değiştir' }))
    expect(await within(dlg).findByRole('alert')).toHaveTextContent('en az 8 karakter')
    expect(calls.some((c) => c.path === '/api/auth/change-password')).toBe(false)
    await user.clear(within(dlg).getByLabelText('Yeni şifre'))
    await user.clear(within(dlg).getByLabelText('Yeni şifre (tekrar)'))
    await user.type(within(dlg).getByLabelText('Yeni şifre'), 'Yeni-Sifre-2026')
    await user.type(within(dlg).getByLabelText('Yeni şifre (tekrar)'), 'Yeni-Sifre-2026')
    await user.click(within(dlg).getByRole('button', { name: 'Şifreyi değiştir' }))
    await waitFor(() =>
      expect(calls.find((c) => c.path === '/api/auth/change-password')?.body).toEqual({ old_password: 'Eski-Sifre-1', new_password: 'Yeni-Sifre-2026' }),
    )
    expect(await screen.findByText(/Şifreniz değiştirildi/)).toBeInTheDocument()
  })

  it('sunucu hatası (mevcut şifre yanlış) düz metin gösterilir', async () => {
    const user = userEvent.setup()
    mockServer(h((url) => (url.pathname === '/api/auth/change-password' ? { status: 401, body: { detail: 'Mevcut şifre hatalı' } } : undefined)))
    renderApp('/ozet')
    await user.click(await screen.findByRole('button', { name: /Kullanıcı menüsü/ })) // Tur 6: kullanıcı menüsünde
    await user.click(await screen.findByRole('button', { name: 'Şifremi değiştir' }))
    const dlg = await screen.findByRole('dialog')
    await user.type(within(dlg).getByLabelText('Mevcut şifre'), 'yanlis-sifre')
    await user.type(within(dlg).getByLabelText('Yeni şifre'), 'Yeni-Sifre-2026')
    await user.type(within(dlg).getByLabelText('Yeni şifre (tekrar)'), 'Yeni-Sifre-2026')
    await user.click(within(dlg).getByRole('button', { name: 'Şifreyi değiştir' }))
    expect(await within(dlg).findByRole('alert')).toHaveTextContent('Mevcut şifre hatalı')
  })
})

describe('Y4 + eşik önizlemesi', () => {
  it('"0.500" belirsiz → hata; "1.500" bin beş yüz', () => {
    expect(trSayi('0.500').ok).toBe(false)
    expect(trSayi('0.500,5').ok).toBe(false)
    expect(trSayi('1.500')).toEqual({ ok: true, value: 1500 })
    expect(trSayi('0,5')).toEqual({ ok: true, value: 0.5 })
  })

  it('eşik ekranı ayrıştırılan değeri kaydetmeden önce gösterir', async () => {
    const user = userEvent.setup()
    mockServer(h(kurallarUcu))
    renderApp('/ayarlar?bolum=esikler')
    const satir = await duzenle(user, 'analiz_tek_kaynak_esik_tl')
    await user.type(within(satir).getByLabelText(/harcama sınırı yeni değer/), '50.000')
    expect(within(satir).getByTestId('kural-onay-ozet')).toHaveTextContent(/ayarlanmamış\s*→\s*50\.000 TL/)
  })
})

describe('İçeri aktarma kapısı: bilinmeyen / sınır', () => {
  it('skipped=null → yeşil kart yok, "bilinmiyor" uyarısı ve onay şart', async () => {
    const user = userEvent.setup()
    mockServer(h((url) => (url.pathname === '/api/import/paste/apply' ? { status: 200, body: { ...TEMIZ, skipped: null, dry_run: true } } : undefined)))
    renderApp('/iceri-aktar')
    await onceDene(user)
    expect(screen.queryByText('Hatalı, atlanan ya da okunamayan satır yok')).not.toBeInTheDocument()
    expect(screen.getByText('Atlanan satır sayısı sunucudan gelmedi — bilinmiyor')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Uygula (önce yedek alınır)' })).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: /atlanan satır sayısının bilinmediğini anladım/ })).toBeInTheDocument()
  })

  it('50 hata sınırında sayı "en az" olarak yazılır', async () => {
    const user = userEvent.setup()
    const errors = [...Array.from({ length: 50 }, (_, i) => ({ row: i + 2, error: 'x' })), { row: -1, error: '50 hata sınırına ulaşıldı' }]
    mockServer(h((url) => (url.pathname === '/api/import/paste/apply' ? { status: 200, body: { ...TEMIZ, errors, partial: true, stopped_early: true, dry_run: true } } : undefined)))
    renderApp('/iceri-aktar')
    await onceDene(user)
    expect(screen.getByTestId('kismi-uyari')).toHaveTextContent('en az 50 satır yazılmayacak')
    expect(screen.getByRole('checkbox', { name: /en az 50 satırın yazılmayacağını anladım/ })).toBeInTheDocument()
  })
})

describe('M-a veri değişince sorgu geçersizleştirme', () => {
  it('gerçek içe aktarmadan sonra başka ekranın önbelleği bayat işaretlenir', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer(h((url, init) => (url.pathname === '/api/import/paste/apply' ? { status: 200, body: { ...TEMIZ, dry_run: JSON.parse(String(init.body)).dry_run } } : undefined)))
    const qc = renderWith('/iceri-aktar')
    const key = ['api', '/api/analytics/kpis', null]
    qc.setQueryData(key, { order_count: 1 })
    await onceDene(user)
    expect(qc.getQueryState(key)?.isInvalidated).toBe(false) // kuru çalıştırma veriyi değiştirmez
    await user.click(screen.getByRole('button', { name: 'Uygula (önce yedek alınır)' }))
    await screen.findByText('Sonuç · içeri aktarıldı')
    expect(calls.filter((c) => c.path === '/api/import/paste/apply').map((c) => (c.body as { dry_run: boolean }).dry_run)).toEqual([true, false])
    await waitFor(() => expect(qc.getQueryState(key)?.isInvalidated).toBe(true))
    expect(qc.getQueryState(['auth', 'me'])?.isInvalidated).toBe(false)
  })

  it('yedeğe dönüşten sonra da önbellek bayat işaretlenir', async () => {
    const user = userEvent.setup()
    mockServer(h((url) => (url.pathname.endsWith('/restore') ? { status: 200, body: { ok: true } } : undefined)))
    const qc = renderWith('/ayarlar?bolum=yedekler')
    const key = ['api', '/api/analytics/kpis', null]
    qc.setQueryData(key, { order_count: 1 })
    await user.click((await screen.findAllByRole('button', { name: 'Geri yükle' })).at(-1)!)
    // Tur 53 P3 (BİLEREK değişti): geri yükleme tehlike bölgesinde — "anladım" + yedeğin adı yazılır
    const dlg = await screen.findByTestId('yedek-geri-yukle')
    await user.click(within(dlg).getByRole('checkbox'))
    await user.type(within(dlg).getByRole('textbox'), (within(dlg).getByRole('combobox') as HTMLSelectElement).value)
    await user.click(within(dlg).getByRole('button', { name: 'Yedeğe dön' }))
    await waitFor(() => expect(qc.getQueryState(key)?.isInvalidated).toBe(true))
  })
})

describe('Y3 zenginleştirme çakışmasında serbest alan adı', () => {
  it('serbest alanın başlığı gösterilir, "tanımsız alan" yazılmaz', async () => {
    const user = userEvent.setup()
    const zp = { ...PREVIEW, headers: ['KOD', 'SEVK NOTU'], preview_rows: [['A1', 'n']], tur_onerisi: { tur: 'zenginlestirme', anahtar: { tur: 'urun_kodu', sutun: 0 }, gerekce: 'x' } }
    const sonuc = {
      anahtar: { tur: 'urun_kodu', sutun: 0, baslik: 'KOD', hedef: 'products', etiket: 'Ürün / malzeme kodu' },
      alanlar: [{ sutun: 1, baslik: 'SEVK NOTU', alan: 'sevk_notu', tur: 'serbest', yazilabilir: true, neden: null }],
      satir: 1, eslesen: 1, eslesme_orani_pct: 100, eslesmeyen: { sayi: 0, liste: [] }, belirsiz: { sayi: 0 }, anahtarsiz: { sayi: 0 }, ic_celiski: { sayi: 0 },
      catisma: { sayi: 1, yeniyi_alan: 1, eskiyi_koruyan: 0, liste: [{ satir: 2, anahtar: 'A1', alan: 'sevk_notu', eski: 'a', yeni: 'b', kaynak: 'veri', karar: 'yeniyi_al' }] },
      hatalar: [], degisen_kayit: 0, kapsam: null, dry_run: true,
    }
    mockServer(h((url) => (url.pathname === '/api/import/paste/preview' ? { status: 200, body: zp } : url.pathname === '/api/import/enrich/preview' ? { status: 200, body: sonuc } : undefined)))
    renderApp('/iceri-aktar')
    await user.type(await screen.findByLabelText('Yapıştır'), 'x')
    await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
    const devam = await screen.findByRole('button', { name: 'Devam: sütun eşleme' })
    await waitFor(() => expect(devam).toBeEnabled())
    await user.click(devam)
    await user.click(await screen.findByRole('button', { name: 'Önce dene' }))
    const t = await screen.findByRole('table', { name: 'Çakışmalar' })
    expect(t).toHaveTextContent('SEVK NOTU (serbest alan)')
    expect(t).not.toHaveTextContent('tanımsız alan')
    expect(ADMIN.role).toBe('admin')
  })
})
