/**
 * Tur 62-A5 (RAPOR-62A4 kapsam dışı #1 ve #3): Denetim kaydı
 *  #1 "Sonuç" süzgeci sunucunun tek tanımıyla (`sonuc`): ekran sunucunun satır sonucunu gösterir, yerel yedek kural
 *     sunucu testiyle (tests/test_t62a5_denetim_sonuc.py DURUMLAR) AYNI tabloda aynı sonucu verir; "tamamlanmadı" ayrı seçenek.
 *  #3 Eylem sütununun süzgeç değer listesi okunur adla (ortak bileşenin genel `etiketler` girdisi); süzgeç ham kodla.
 * UYDURMA veri.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, useLocation, useNavigationType } from 'react-router'
import { createQueryClient } from '../api/query'
import { DenetimBolumu } from '../pages/ayarlar/Sistem'
import { DENETIM_SONUC_ESKI, DENETIM_SONUC_SECENEKLERI, ESKI_EVET, ESKI_HAYIR, denetimSonucu, eskiSonucTf, eylemDegerYukleyici } from '../pages/ayarlar/denetimEylemleri'
import { tfKatla } from '../ui/tabloKurali'
import { ADMIN, mockServer } from './harness'

/** Sunucu testinin durum tablosu — oradan okunur (iki taraf ayrı tablo tutarsa tanımlar sessizce ayrışır). */
function sunucuDurumlari(): { hedef: string; ok: boolean; detail: string | null; sonuc: string }[] {
  const py = readFileSync(resolve(__dirname, '../../../tests/test_t62a5_denetim_sonuc.py'), 'utf8')
  const out = [...py.matchAll(/\("(s-\d+)", ([01]), (None|'[^']*'|"[^"]*"), "(\w+)"\)/g)].map((m) => ({
    hedef: m[1]!,
    ok: m[2] === '1',
    detail: m[3] === 'None' ? null : m[3]!.slice(1, -1),
    sonuc: m[4]!,
  }))
  expect(out.length).toBeGreaterThanOrEqual(8)
  return out
}

describe('#1 Sonuç: ekran ve sunucu aynı tanım', () => {
  it('yerel yedek kural sunucunun durum tablosunda aynı sonucu verir (sunucu nesne olarak da gönderir)', () => {
    for (const d of sunucuDurumlari()) {
      expect(denetimSonucu({ ok: d.ok, detail: d.detail }), d.hedef).toBe(d.sonuc)
      let nesne: unknown = d.detail
      try {
        nesne = d.detail === null ? {} : JSON.parse(d.detail)
      } catch {
        /* sunucu geçersiz JSON'u metin olarak döner */
      }
      expect(denetimSonucu({ ok: d.ok, detail: nesne }), `${d.hedef} nesne`).toBe(d.sonuc)
    }
  })

  it('sunucunun satır sonucu (`sonuc`) varsa ekran onu gösterir', () => {
    expect(denetimSonucu({ ok: false, detail: {}, sonuc: 'tamamlanmadi' })).toBe('tamamlanmadi')
    expect(denetimSonucu({ ok: false, detail: { asama: 'basliyor' }, sonuc: 'basarisiz' })).toBe('basarisiz')
    expect(denetimSonucu({ ok: false, detail: { asama: 'basliyor' }, sonuc: 'uydurma' })).toBe('tamamlanmadi')
  })

  it('süzgeç seçenekleri: tümü · başarılı · başarısız · tamamlanmadı (değer = sunucu `sonuc`)', () => {
    expect(DENETIM_SONUC_SECENEKLERI).toEqual([
      { value: '', label: 'tümü' },
      { value: 'basarili', label: 'başarılı' },
      { value: 'basarisiz', label: 'başarısız' },
      { value: 'tamamlanmadi', label: 'tamamlanmadı' },
    ])
  })
})

describe('#3 Eylem değer listesi okunur ad', () => {
  const ham = { degerler: [{ deger: 'giris', sayi: 3 }, { deger: 'ayar_degistir', sayi: 2 }, { deger: 'uyd_yeni', sayi: 1 }], bos: 0, toplam_farkli: 3, kesik: false }

  it('action: ad eklenir, arama ada ve koda bakar, sunucuya aramasız gider; diğer sütun aynen', async () => {
    const cagri: [string, string][] = []
    const temel = async (sutun: string, ara: string) => (cagri.push([sutun, ara]), ham)
    const y = eylemDegerYukleyici(temel, tfKatla)
    const sig = new AbortController().signal
    const hepsi = (await y('action', '', [], sig)) as { degerler: { deger: string; ad: string }[] }
    expect(hepsi.degerler.map((d) => d.ad)).toEqual(['Giriş yapıldı', 'Kural değişti', 'Diğer işlem · uyd_yeni'])
    const kural = (await y('action', 'kural', [], sig)) as typeof ham
    expect(kural.degerler.map((d) => d.deger)).toEqual(['ayar_degistir'])
    expect(kural.toplam_farkli).toBe(1)
    expect(((await y('action', 'GIRIS', [], sig)) as typeof ham).degerler.map((d) => d.deger)).toEqual(['giris'])
    await y('username', 'ali', [], sig)
    expect(cagri).toEqual([['action', ''], ['action', ''], ['action', ''], ['username', 'ali']])
  })
})

// ── Ekran: süzgeç penceresi okunur ad gösterir, seçim ham kodla gider; Sonuç süzgeci `sonuc` gönderir ──
const s = (anahtar: string, ad: string, tur: string) => ({
  anahtar, ad, grup: 'olay', tur, varsayilan_gorunur: true, filtrelenir: true, siralanir: false, veri_yok: false, suzgec_anahtari: null,
})
const KATALOG = {
  tablo: 'denetim',
  gruplar: [{ anahtar: 'olay', ad: 'Olay' }],
  sutunlar: [s('zaman', 'Zaman', 'tarih'), s('username', 'Kullanıcı', 'metin'), s('action', 'Eylem', 'durum'), s('target', 'Hedef', 'metin'),
    s('ok', 'Sonuç', 'durum')],   // Tur 62-A5 EK: sunucu tek sonuç kodu (basarili | basarisiz | tamamlanmadi)
  kural: { para: 'p', tarih: 't', metin: 'm' },
}
const KAYIT = { id: 1, ts: '2026-10-05 10:00:00', zaman: '2026-10-05 13:00:00', user_id: 1, username: 'uyd', ip: '10.0.0.1', action: 'giris', target: 't-1', detail: {}, ok: false, sonuc: 'tamamlanmadi' }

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

describe('Denetim ekranı', () => {
  it('Eylem süzgeç penceresi okunur ad; çip okunur ad; Sonuç süzgeci sunucuya `sonuc` gönderir', async () => {
    const { calls } = mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/tablolar/denetim/sutunlar') return { status: 200, body: KATALOG }
      if (url.pathname === '/api/tablolar/denetim/degerler')
        return { status: 200, body: { degerler: [{ deger: 'giris', sayi: 4 }, { deger: 'ayar_degistir', sayi: 1 }], bos: 0, toplam_farkli: 2, kesik: false } }
      if (url.pathname === '/api/settings/denetim')
        return { status: 200, body: { toplam: 1, sayfa: 1, boyut: 50, kayitlar: [KAYIT], tablo_ozet: { satir: 1, toplam_satir: 1, toplam_try: null, kural: 'k', n: 0 } } }
      return { status: 200, body: {} }
    })
    tekBolum('/ayarlar/sistem/denetim?tf=action:in:ayar_degistir')
    expect(await screen.findByText('Eylem: Kural değişti')).toBeTruthy()                 // çip okunur ad, ham kod değil
    fireEvent.click(await screen.findByRole('button', { name: 'Eylem filtresi' }))
    // sunucunun satır sonucu tablo hücresinde (ok=false ama "başarısız" değil)
    expect(document.querySelector('table')?.textContent).toContain('tamamlanmadı')
    const pen = await screen.findByRole('dialog', { name: 'Eylem filtresi' })
    await waitFor(() => expect(within(pen).getByText('Giriş yapıldı')).toBeTruthy())
    expect(within(pen).queryByText('giris')).toBeNull()
    const deger = calls.filter((c) => c.path === '/api/tablolar/denetim/degerler')
    expect(new URLSearchParams(deger.at(-1)!.search).get('sutun')).toBe('action')

    fireEvent.change(screen.getByRole('combobox', { name: 'Sonuç' }), { target: { value: 'basarisiz' } })
    fireEvent.click(screen.getByRole('button', { name: 'Süz' }))
    await waitFor(() =>
      expect(calls.some((c) => c.path === '/api/settings/denetim' && new URLSearchParams(c.search).get('sonuc') === 'basarisiz')).toBe(true),
    )
    expect(calls.every((c) => !new URLSearchParams(c.search).has('basarili'))).toBe(true)
  })

  it('Sonuç sütun süzgeci: çip ve pencere okunur ad, süzgeç sunucunun sonuç koduyla gider', async () => {
    const { calls } = mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/tablolar/denetim/sutunlar') return { status: 200, body: KATALOG }
      if (url.pathname === '/api/tablolar/denetim/degerler')
        return { status: 200, body: { degerler: [{ deger: 'basarisiz', sayi: 3 }, { deger: 'tamamlanmadi', sayi: 1 }], bos: 0, toplam_farkli: 2, kesik: false } }
      if (url.pathname === '/api/settings/denetim')
        return { status: 200, body: { toplam: 1, sayfa: 1, boyut: 50, kayitlar: [KAYIT], tablo_ozet: { satir: 1, toplam_satir: 1, toplam_try: null, kural: 'k', n: 0 } } }
      return { status: 200, body: {} }
    })
    tekBolum('/ayarlar/sistem/denetim?tf=ok:in:tamamlanmadi')
    expect(await screen.findByText('Sonuç: tamamlanmadı')).toBeTruthy()
    await waitFor(() =>
      expect(calls.some((c) => c.path === '/api/settings/denetim' && new URLSearchParams(c.search).getAll('tf').includes('ok:in:tamamlanmadi'))).toBe(true),
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Sonuç filtresi' }))
    const pen = await screen.findByRole('dialog', { name: 'Sonuç filtresi' })
    await waitFor(() => expect(within(pen).getByText('başarısız')).toBeTruthy())
    expect(within(pen).queryByText('basarisiz')).toBeNull()
    expect(within(pen).queryByText('Hayır')).toBeNull()
  })
})

// ── Tur 62-A8: eski adres (tf=ok:in:0|1) yüklemede yeni koda çevrilir, adres yerinde değişir ──
describe('Eski Sonuç adresi', () => {
  it('çeviri tablosu sunucudakiyle aynı (tablo_filtre.DENETIM_SONUCU_ESKI)', () => {
    const py = readFileSync(resolve(__dirname, '../../../app/services/tablo_filtre.py'), 'utf8')
    const satir = /^DENETIM_SONUCU_ESKI = (.*)$/m.exec(py)![1]!
    const sunucu = Object.fromEntries(
      [...satir.matchAll(/\("(\w+)", \(([^)]*)\)\)/g)].map((m) => [m[1]!, [...m[2]!.matchAll(/"(\w+)"/g)].map((x) => x[1]!)]),
    )
    expect(Object.keys(sunucu).length).toBe(2)
    expect(sunucu).toEqual(DENETIM_SONUC_ESKI)
    // Tur 62-A9: elle yazılmış evet/hayır biçimleri de sunucuyla aynı
    const kume = (ad: string) => [...new RegExp(`^${ad} = \\((.*)\\)$`, 'm').exec(py)![1]!.matchAll(/"(\w+)"/g)].map((x) => x[1]!)
    expect(kume('ESKI_EVET')).toEqual([...ESKI_EVET])
    expect(kume('ESKI_HAYIR')).toEqual([...ESKI_HAYIR])
  })

  it('eskiSonucTf sunucunun eski_tf_cevir kuralıyla aynı sonucu verir', () => {
    const durumlar: [string, string][] = [
      ['ok:in:0', 'ok:in:basarisiz|tamamlanmadi'],
      ['ok:in:1', 'ok:in:basarili'],
      ['ok:esit:1', 'ok:esit:basarili'],
      ['ok:esit:0', 'ok:in:basarisiz|tamamlanmadi'],
      ['ok:nin:0', 'ok:nin:basarisiz|tamamlanmadi'],
      ['ok:esit_degil:0', 'ok:nin:basarisiz|tamamlanmadi'],
      ['ok:in:1|tamamlanmadi', 'ok:in:basarili|tamamlanmadi'],
      ['ok:in:0|1', 'ok:in:basarisiz|tamamlanmadi|basarili'],
      ['ok:in:basarisiz', 'ok:in:basarisiz'],
      ['ok:in:belki', 'ok:in:belki'],
      ['ok:in:evet|hayir', 'ok:in:basarili|basarisiz|tamamlanmadi'],
      ['ok:esit:Hayır', 'ok:in:basarisiz|tamamlanmadi'],
      ['ok:esit:TRUE', 'ok:esit:basarili'],
      ['ok:in:2', 'ok:in:basarili'],
      ['ok:nin:yok', 'ok:nin:basarisiz|tamamlanmadi'],
      ['ok:bos:', 'ok:bos:'],
      ['username:in:0', 'username:in:0'],
    ]
    for (const [eski, yeni] of durumlar) expect(eskiSonucTf(eski), eski).toBe(yeni)
  })

  function Konum() {
    const l = useLocation()
    return <output data-testid="konum">{`${useNavigationType()} ${decodeURIComponent(l.search)}`}</output>
  }

  it('yüklemede adres REPLACE ile yeni biçime geçer, çip okunur ad, istek yeni tf ile', async () => {
    const { calls } = mockServer((url) => {
      if (url.pathname === '/api/auth/me') return { status: 200, body: ADMIN }
      if (url.pathname === '/api/tablolar/denetim/sutunlar') return { status: 200, body: KATALOG }
      if (url.pathname === '/api/settings/denetim')
        return { status: 200, body: { toplam: 1, sayfa: 1, boyut: 50, kayitlar: [KAYIT], tablo_ozet: { satir: 1, toplam_satir: 1, toplam_try: null, kural: 'k', n: 0 } } }
      return { status: 200, body: {} }
    })
    const qc = createQueryClient()
    qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={['/ayarlar/sistem/denetim?tf=ok:in:1&tf=username:in:uyd']}>
          <DenetimBolumu />
          <Konum />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await waitFor(() => expect(screen.getByTestId('konum').textContent).toBe('REPLACE ?tf=ok:in:basarili&tf=username:in:uyd'))
    expect(await screen.findByText('Sonuç: başarılı')).toBeTruthy()
    expect(screen.queryByText('Sonuç: 1')).toBeNull()
    await waitFor(() =>
      expect(calls.some((c) => c.path === '/api/settings/denetim' && new URLSearchParams(c.search).getAll('tf').includes('ok:in:basarili'))).toBe(true),
    )
  })

  it('yeni biçimli adres yerinde kalır (gereksiz yazım yok)', async () => {
    mockServer((url) => {
      if (url.pathname === '/api/tablolar/denetim/sutunlar') return { status: 200, body: KATALOG }
      if (url.pathname === '/api/settings/denetim') return { status: 200, body: { toplam: 0, sayfa: 1, boyut: 50, kayitlar: [] } }
      return { status: 200, body: {} }
    })
    const qc = createQueryClient()
    qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={['/ayarlar/sistem/denetim?tf=ok:in:basarisiz']}>
          <DenetimBolumu />
          <Konum />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByText('Sonuç: başarısız')).toBeTruthy()
    expect(screen.getByTestId('konum').textContent).toBe('POP ?tf=ok:in:basarisiz')
  })
})
