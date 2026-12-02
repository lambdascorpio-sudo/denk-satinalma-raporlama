/**
 * Z4 — Mesaj 30 yayma kalanları: Denetim kaydı sunucu `tf` (katalog `denetim`, sayfa tf'ye bağlı) · Öğrenilen başlıklar
 * gizli seçili satırı silmez · yükleme çekmecesinin iki tablosu filtreli. UYDURMA veri.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router'
import { createQueryClient } from '../api/query'
import { DenetimBolumu } from '../pages/ayarlar/Sistem'
import userEvent from '@testing-library/user-event'
import { ADMIN, mockServer, renderApp } from './harness'

const kaynak = (yol: string) => readFileSync(resolve(__dirname, '..', yol), 'utf8')

const s = (anahtar: string, ad: string, tur: string) => ({
  anahtar, ad, grup: 'olay', tur, varsayilan_gorunur: true, filtrelenir: true, siralanir: false, veri_yok: false, suzgec_anahtari: null,
})
const KATALOG = {
  tablo: 'denetim',
  gruplar: [{ anahtar: 'olay', ad: 'Olay' }],
  sutunlar: [s('zaman', 'Zaman', 'tarih'), s('username', 'Kullanıcı', 'metin'), s('action', 'Eylem', 'durum'), s('target', 'Hedef', 'metin'),
    s('ip', 'IP', 'metin'), s('ok', 'Sonuç', 'evet_hayir'), s('detail', 'Ayrıntı', 'metin')],
  kural: { para: 'p', tarih: 't', metin: 'm' },
}
const KAYIT = (id: number, action: string) => ({
  id, ts: '2026-10-05 10:00:00', zaman: '2026-10-05 13:00:00', user_id: 1, username: 'uyd', ip: '10.0.0.1', action, target: `t-${id}`, detail: {}, ok: true,
})

/** Yalnız Denetim bölümü (uygulama açılışı yok): adres + sorgu istemcisi; yeniden deneme yok (harness ile aynı). */
function tekBolum(adres: string) {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[adres]}>
        <DenetimBolumu />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Z4 · Denetim kaydı sunucu tablo filtresi', () => {
  it('katalog denetim + tf adresten sunucuya gider; tf değişince sayfa 1’e döner', async () => {
    const { calls } = mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/tablolar/denetim/sutunlar') return { status: 200, body: KATALOG }
      if (url.pathname === '/api/settings/denetim') {
        const sayfa = Number(url.searchParams.get('sayfa') ?? 1)
        return {
          status: 200,
          body: { toplam: 120, sayfa, boyut: 50, kayitlar: [KAYIT(sayfa, 'uyd_giris')], tablo_ozet: { satir: 120, toplam_satir: 300, toplam_try: null, kural: 'k', n: 0 } },
        }
      }
      return { status: 200, body: {} }
    })
    // Tur 61-H kök neden (tam paralel koşuda 2 kez kırmızı): test eskiden TÜM uygulamayı açıyordu (`renderApp`: oturum, kabuk,
    // Ayarlar grubu — huniden önce 14 istek ve bunlara bağlı çizimler). İlk bekleme bu açılışın tamamını kapsıyordu: tek
    // başına ~0,4–0,7 sn, işlemci aşırı yüklüyken (12 işçi + eşzamanlı e2e) ~5 sn → 5 sn bekleme sınırı aşılıyordu.
    // Ölçülen davranış Denetim bölümünündür: bölüm kendi yönlendirici + sorgu istemcisiyle, kendi adresinde çizilir (2 istek).
    tekBolum('/ayarlar/sistem/denetim?tf=action:in:uyd_giris')
    expect(await screen.findByRole('button', { name: 'Eylem filtresi' })).toBeInTheDocument()
    const denetim = () => calls.filter((c) => c.path === '/api/settings/denetim')
    await waitFor(() => expect(denetim().some((c) => new URLSearchParams(c.search).getAll('tf').includes('action:in:uyd_giris'))).toBe(true))
    // katalog gelmeden filtresiz istek atılmaz (filtresiz küme bir an filtreli gibi görünmez)
    expect(denetim().every((c) => new URLSearchParams(c.search).getAll('tf').length === 1)).toBe(true)
    fireEvent.click(await screen.findByRole('button', { name: 'Sonraki' }))
    await waitFor(() => expect(denetim().some((c) => new URLSearchParams(c.search).get('sayfa') === '2')).toBe(true))
    fireEvent.click(screen.getByRole('button', { name: 'Eylem filtresini kaldır' }))
    await waitFor(() => {
      const son = new URLSearchParams(denetim().at(-1)!.search)
      expect(son.getAll('tf')).toEqual([])
      expect(son.get('sayfa')).toBe('1')
    })
  })

  it('bölüm değişince tablo filtresi adresten silinir', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/tablolar/denetim/sutunlar') return { status: 200, body: KATALOG }
      if (url.pathname === '/api/settings/denetim') return { status: 200, body: { toplam: 1, sayfa: 1, boyut: 50, kayitlar: [KAYIT(1, 'x')] } }
      return { status: 200, body: {} }
    })
    renderApp('/ayarlar?bolum=denetim&tf=action:in:x&sutunlar=zaman,action&tg=3')
    await screen.findByRole('button', { name: 'Eylem filtresi' })
    // Tur 53 P0a (Mesaj 38): Analiz eşikleri artık Hesap kuralları › Tümü; akordeonda grup açılır, bölüm bağlantısı tıklanır
    const nav = screen.getByRole('navigation', { name: 'Ayarlar bölümleri' })
    fireEvent.click(within(nav).getByRole('button', { name: /Hesap kuralları/ }))
    fireEvent.click(within(nav).getByRole('link', { name: 'Tümü' }))
    await waitFor(() => expect(screen.getByTestId('location').textContent).toBe('/ayarlar/kurallar/tumu'))
  })
})

describe('Z4 · Öğrenilen başlıklar: gizli seçili satır silinmez', () => {
  it('silinecek = görünen ∩ seçili; düğme sayısı da bunu sayar', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer((url, init) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/import/ogrenilen')
        return {
          status: 200,
          body: {
            kayitlar: [
              { id: 5, baslik: 'Belge Seri', baslik_anahtari: 'belge seri', alan: 'order_no', veri_turu: 'orders', olumlu: 1, kim: 'uyd', ne_zaman: '2026-09-28 10:00:00' },
              { id: 6, baslik: 'Malzeme Adı', baslik_anahtari: 'malzeme adi', alan: 'unit_price', veri_turu: 'orders', olumlu: 0, kim: 'uyd', ne_zaman: '2026-09-28 10:00:00' },
            ],
          },
        }
      if (url.pathname.startsWith('/api/import/ogrenilen/') && init.method === 'DELETE') return { status: 200, body: { ok: true } }
      return { status: 200, body: {} }
    })
    renderApp('/ayarlar?bolum=ogrenilen')
    const tablo = await screen.findByRole('grid', { name: 'Öğrenilen başlıklar' })
    for (const c of within(tablo).getAllByRole('checkbox')) await user.click(c)
    expect(screen.getByRole('button', { name: 'Seçilenleri sil (2)' })).toBeInTheDocument()
    await user.type(screen.getByLabelText('Başlık ya da alan ara'), 'belge')
    const dugme = screen.getByRole('button', { name: 'Seçilenleri sil (1)' })
    await user.click(dugme)
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.path === '/api/import/ogrenilen/5')).toBe(true))
    expect(calls.some((c) => c.method === 'DELETE' && c.path === '/api/import/ogrenilen/6')).toBe(false)
  })
})

describe('Z4 · Yükleme çekmecesi tabloları filtreli', () => {
  it('Okunamayan alanlar ve Kayıtlı eşleme FiltreliDataTable (ham DataTable değil)', () => {
    const src = kaynak('pages/iceriAktar/YuklemeGecmisi.tsx')
    expect(src).toMatch(/<FiltreliDataTable\s+tablo="yukleme-atlanan".*label="Okunamayan alanlar"/)
    expect(src).toMatch(/<FiltreliDataTable\s+tablo="yukleme-esleme"\s+rows={esli}.*label="Kayıtlı eşleme"/)
    expect(src).not.toMatch(/<DataTable\s/)
  })
})
