/**
 * Tur 53 P0a (Mesaj 38) — Ayarlar adresleri: eski `/ayarlar?bolum=X&…` → `/ayarlar/:grup/:bolum` + kalan sorgu.
 * Beklenen tablo BURADA elle yazılı (iç kayıt §1) — kodun kendi tablosuyla kendini sınamaz.
 * Sahte sunucu, uydurma veri.
 */
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { screen, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { AYAR_BOLUMLERI } from '../pages/ayarlar/kayit'
import { AYAR_YOLLARI, ESKI_BOLUMLER, ayarYolu, eskiAdresiCevir } from '../pages/ayarlar/yonlendirme'
import { happyHandler, mockServer, renderApp } from './harness'

/** 17 bugünkü anahtar + eski veri-yetkisi → yeni yol (PLAN-M38 §1 tablosu) */
const BEKLENEN: [string, string][] = [
  ['kullanicilar', '/ayarlar/erisim/kullanicilar'],
  ['yetki-profilleri', '/ayarlar/erisim/roller'],
  ['veri-yetkisi', '/ayarlar/erisim/roller'],
  ['sozluk', '/ayarlar/tanim/sozluk'],
  ['kisi-esleme', '/ayarlar/tanim/kisi'],
  ['nakliye', '/ayarlar/kurallar/nakliye'],
  ['yedekler', '/ayarlar/veri/yedekler'],
  ['kategoriler', '/ayarlar/tanim/kategori'],
  ['birim-esleme', '/ayarlar/tanim/birim'],
  ['veri-duzeltme', '/ayarlar/veri/duzeltme'],
  ['ogrenilen', '/ayarlar/veri/basliklar'],
  ['veri-yonetimi', '/ayarlar/veri/yuklemeler'],
  ['yayin', '/ayarlar/sistem/yayin'],
  ['denetim', '/ayarlar/sistem/denetim'],
  ['esikler', '/ayarlar/kurallar/tumu'],
  ['surec-esikleri', '/ayarlar/kurallar/tumu'],
  ['veri-yol-haritasi', '/ayarlar/sistem/yol'],
  ['ekip-esikleri', '/ayarlar/kurallar/ekip'],
]

const konum = () => screen.getByTestId('location').textContent

describe('M38 yönlendirme — tablo', () => {
  it('17 eski anahtar + veri-yetkisi tabloda; her biri beklenen yola çevrilir', () => {
    expect(Object.keys(ESKI_BOLUMLER).sort()).toEqual(BEKLENEN.map(([k]) => k).sort())
    for (const [k, yol] of BEKLENEN) expect(eskiAdresiCevir(new URLSearchParams({ bolum: k })), k).toBe(yol)
  })

  it('kalan sorgu taşınır (sekme, islem, run, yedek, tf, sutunlar, tg); bolum düşer', () => {
    expect(eskiAdresiCevir(new URLSearchParams('bolum=veri-yonetimi&islem=geri_al&run=7'))).toBe('/ayarlar/veri/yuklemeler?islem=geri_al&run=7')
    expect(eskiAdresiCevir(new URLSearchParams('bolum=veri-duzeltme&sekme=benzer'))).toBe('/ayarlar/veri/duzeltme?sekme=benzer')
    expect(eskiAdresiCevir(new URLSearchParams('bolum=yedekler&yedek=procurement-20260929-020000.db'))).toBe('/ayarlar/veri/yedekler?yedek=procurement-20260929-020000.db')
    const d = new URL(`http://x${eskiAdresiCevir(new URLSearchParams('bolum=denetim&tf=action:in:x&sutunlar=zaman,action&tg=3'))}`)
    expect(d.pathname).toBe('/ayarlar/sistem/denetim')
    expect([...d.searchParams.entries()]).toEqual([['tf', 'action:in:x'], ['sutunlar', 'zaman,action'], ['tg', '3']])
  })

  it('bilinmeyen / boş anahtar → /ayarlar (başka bölümün sorgusu taşınmaz)', () => {
    expect(eskiAdresiCevir(new URLSearchParams('bolum=yok-boyle&sekme=elle'))).toBe('/ayarlar')
    expect(eskiAdresiCevir(new URLSearchParams('bolum='))).toBe('/ayarlar')
    expect(eskiAdresiCevir(new URLSearchParams('bolum=constructor'))).toBe('/ayarlar')
  })

  it('kayıt defteri ↔ yol listesi birebir; her eski anahtarın hedefi kayıtta, her bölümün en az bir eski anahtarı var', () => {
    const kayit = AYAR_BOLUMLERI.map((b) => `${b.grup}/${b.anahtar}`).sort()
    const yollar = Object.entries(AYAR_YOLLARI).flatMap(([g, l]) => l.map((b) => `${g}/${b}`)).sort()
    expect(kayit).toEqual(yollar)
    expect(kayit).toHaveLength(23) // Tur 63-I: + kurallar/haric (Hariç tutma) · Tur 78: + tanim/tesisler · Tur 80: + tanim/grup-vkn
    const hedefler = new Set(Object.values(ESKI_BOLUMLER).map((h) => `${h.grup}/${h.bolum}`))
    for (const h of hedefler) expect(kayit, h).toContain(h)
    // Tur 53 P1: Hesap kuralları konu sayfaları yeni; eski `?bolum=` anahtarları yok (eski eşikler Tümü'ye gider)
    const yeniKonular = ['kurallar/teslim', 'kurallar/fiyat', 'kurallar/teklif', 'kurallar/risk', 'kurallar/haric', 'tanim/tesisler', 'tanim/grup-vkn']
    expect([...hedefler].sort()).toEqual(kayit.filter((k) => !yeniKonular.includes(k)))
  })

  it('ayarYolu sorguyu kodlar, boş değeri atar', () => {
    expect(ayarYolu('veri', 'yuklemeler', { islem: 'geri_al', run: 10 })).toBe('/ayarlar/veri/yuklemeler?islem=geri_al&run=10')
    expect(ayarYolu('veri', 'yedekler', { yedek: 'a b.db', bos: '', yok: null })).toBe('/ayarlar/veri/yedekler?yedek=a+b.db')
    expect(ayarYolu('kurallar')).toBe('/ayarlar/kurallar')
  })
})

describe('M38 yönlendirme — tarayıcıda (App rotaları)', () => {
  it.each(BEKLENEN)('/ayarlar?bolum=%s → %s ve doğru bölüm çerçevesi açılır', async (k, yol) => {
    mockServer(happyHandler)
    renderApp(`/ayarlar?bolum=${k}`)
    await waitFor(() => expect(konum()).toBe(yol))
    const [, , grup, bolum] = yol.split('/')
    expect(await screen.findByTestId(`ayar-bolum-${grup}-${bolum}`)).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Ayarlar bölümleri' })).toBeInTheDocument()
  })

  it('sorgu taşınır: geri alma bağlantısı Yüklemeler’e islem/run ile iner', async () => {
    mockServer(happyHandler)
    renderApp('/ayarlar?bolum=veri-yonetimi&islem=geri_al&run=7')
    await waitFor(() => expect(konum()).toBe('/ayarlar/veri/yuklemeler?islem=geri_al&run=7'))
  })

  it('bilinmeyen anahtar → /ayarlar ana sayfa', async () => {
    mockServer(happyHandler)
    renderApp('/ayarlar?bolum=yok-boyle&sekme=elle')
    await waitFor(() => expect(konum()).toBe('/ayarlar'))
    expect(await screen.findByTestId('ayarlar-ana')).toBeInTheDocument()
  })

  it('bilinmeyen grup / bölüm → /ayarlar; geniş ekranda /ayarlar/:grup grubun ilk bölümünü açar', async () => {
    mockServer(happyHandler)
    const a = renderApp('/ayarlar/yok/boyle')
    await waitFor(() => expect(konum()).toBe('/ayarlar'))
    a.unmount()
    const b = renderApp('/ayarlar/veri/yok')
    await waitFor(() => expect(konum()).toBe('/ayarlar'))
    b.unmount()
    renderApp('/ayarlar/veri')
    await waitFor(() => expect(konum()).toBe('/ayarlar/veri/duzeltme'))
  })

  it('izleyici: yeni yolda da yönetici kapısı; ayar ucu çağrılmaz', async () => {
    const { calls } = mockServer((url, init) => (url.pathname === '/api/auth/me' ? { status: 200, body: { id: 2, username: 'iz', role: 'viewer', must_change_password: false } } : happyHandler(url, init)))
    renderApp('/ayarlar/veri/yedekler')
    expect(await screen.findByText('Bu sayfa için yönetici yetkisi gerekli.')).toBeInTheDocument()
    expect(calls.some((c) => c.path.startsWith('/api/settings') || c.path === '/api/auth/users' || c.path.startsWith('/api/ayarlar'))).toBe(false)
  })
})

describe('M38 yönlendirme — kaynak detektörü', () => {
  it('ekran kodunda eski `?bolum=` Ayarlar adresi üretilmez (yalnız yonlendirme.ts çevirir)', () => {
    const SRC = resolve(dirname(fileURLToPath(import.meta.url)), '..')
    const kotu: string[] = []
    const gez = (d: string) => {
      for (const ad of readdirSync(d)) {
        const p = join(d, ad)
        if (statSync(p).isDirectory()) {
          if (ad !== 'test') gez(p)
        } else if (/\.tsx?$/.test(ad) && !/\.test\./.test(ad)) {
          const y = relative(SRC, p).replace(/\\/g, '/')
          if (y === 'pages/ayarlar/yonlendirme.ts') continue
          readFileSync(p, 'utf8')
            .split(/\r?\n/)
            .forEach((s, i) => {
              if (/^\s*(\/\/|\*|\/\*)/.test(s)) return
              if (/\/ayarlar\?bolum=|pathname:\s*'\/ayarlar',\s*search:\s*'\?bolum=/.test(s)) kotu.push(`${y}:${i + 1}: ${s.trim()}`)
            })
        }
      }
    }
    gez(SRC)
    expect(kotu).toEqual([])
  })
})
