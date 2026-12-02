/**
 * Tur 17F — düşük öncelikli düzeltmeler (DENETIM-DEMO-B 9 + saat).
 * 1) Ortak BarTrend x ekseni etiketleri genişliğe göre seyrelir; 36 ayda dar ekranda da üst üste binmez.
 * 2) Saat kuralı: denetim kaydı (UTC saklanır) ile yükleme geçmişi (yerel saklanır) aynı anı aynı yerel saatle gösterir.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { render, screen, within } from '@testing-library/react'
import { happyHandler, mockServer, renderApp } from './harness'
import { BarTrend, eksenEtiketAdimi } from '../ui/Charts'
import { fmtTs } from '../pages/yonetim/istek'

const AY = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara']
const bars36 = Array.from({ length: 36 }, (_, i) => {
  const yil = 23 + Math.floor((i + 9) / 12)
  return { key: `m${i}`, label: `${AY[(i + 9) % 12]} ${yil}`, value: 1000 + i, title: `m${i}` }
})

function genislik(px: number) {
  class RO {
    cb: ResizeObserverCallback
    constructor(cb: ResizeObserverCallback) {
      this.cb = cb
    }
    observe() {
      this.cb([{ contentRect: { width: px } } as ResizeObserverEntry], this as unknown as ResizeObserver)
    }
    disconnect() {}
  }
  vi.stubGlobal('ResizeObserver', RO)
}

/** Görünen etiketlerin sütun sırası; iki komşu görünen etiket merkezleri arası ≥ etiket genişliği + boşluk olmalı. */
function gorunenler(container: HTMLElement): number[] {
  return Array.from(container.querySelectorAll('.dui-bars__lbl'))
    .map((el, i) => (el.textContent ? i : -1))
    .filter((i) => i >= 0)
}

describe('T17F 1 · x ekseni etiket seyreltme (ortak BarTrend)', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('saf hesap: sığıyorsa her sütun, sığmıyorsa adım adım; ölçüm yoksa en çok ~12 etiket', () => {
    const e = bars36.map((b) => b.label)                       // "Eki 23" = 6 karakter ≈ 56 px
    expect(eksenEtiketAdimi(e, null)).toBe(3)
    expect(eksenEtiketAdimi(e.slice(0, 12), null)).toBe(1)
    expect(eksenEtiketAdimi(e, 2016)).toBe(1)                  // 56 px / sütun → hepsi
    expect(eksenEtiketAdimi(e, 700)).toBe(3)                   // ≈ 19 px / sütun → 3'te bir
    expect(eksenEtiketAdimi(e, 360)).toBe(6)                   // telefon: 10 px / sütun → 6'da bir
    expect(eksenEtiketAdimi(e.slice(0, 12), 320)).toBe(3)      // 12 ay da dar ekranda seyrelir
  })

  for (const px of [360, 700, 1100]) {
    it(`36 ay, ${px} px: görünen etiketler üst üste binmez, son (vurgulu) ay yazılır`, () => {
      genislik(px)
      const { container } = render(<BarTrend label="t" bars={bars36} formatValue={(v) => String(v)} />)
      const g = gorunenler(container)
      expect(g[g.length - 1]).toBe(35)
      const adim = px / 36
      for (let k = 1; k < g.length; k++) {
        const arasi = (g[k]! - g[k - 1]!) * adim
        expect(arasi).toBeGreaterThanOrEqual(6 * 8 + 8)          // "Eki 23" ≈ 48 px + 8 px boşluk
      }
      // Tur 37-E: ilk ay da hep yazılır ve uçtaki etiketler kutuya kırpılır (eskiden son etiket sağdan taşıyordu) →
      // uçlardaki çakışan ara etiket düşer; yoğunluk tabanı bir eksik
      expect(g[0]).toBe(0)
      expect(g.length).toBeGreaterThanOrEqual(Math.floor(36 / Math.ceil(56 / adim)) - 1)
    })
  }
})

describe('T17F 4 · saat kuralı: UTC ve yerel kaynak aynı yerel saatle gösterilir', () => {
  it('denetim kaydı ts (UTC) ile yükleme geçmişi ts (yerel) aynı anı aynı metinle verir', () => {
    const an = new Date(Date.UTC(2026, 8, 29, 20, 58, 0))
    const iki = (n: number) => String(n).padStart(2, '0')
    const utcMetin = `2026-09-29 20:58:00`                                           // SQLite datetime('now')
    const yerelMetin = `${an.getFullYear()}-${iki(an.getMonth() + 1)}-${iki(an.getDate())}T${iki(an.getHours())}:${iki(an.getMinutes())}:00`
    expect(fmtTs(utcMetin, 'utc')).toBe(fmtTs(yerelMetin, 'yerel'))
    expect(fmtTs(`${utcMetin}Z`)).toBe(fmtTs(yerelMetin))                              // bölge bilgisi varsa kaynak önemsiz
  })
})

describe('T17F Ek · UTC saklanan zaman yerel saatle gösterilir', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('Öğrenilen başlıklar: ne_zaman (SQLite UTC) yerel saate çevrilir', async () => {
    mockServer((url, init) => {
      if (url.pathname === '/api/import/ogrenilen')
        return {
          status: 200,
          body: { kayitlar: [{ id: 5, baslik: 'Uyd Baslik', baslik_anahtari: 'uyd baslik', alan: 'order_no', veri_turu: 'orders', olumlu: 1, kim: 'uyd', ne_zaman: '2026-09-28 21:30:00' }] },
        }
      return happyHandler(url, init)
    })
    renderApp('/ayarlar?bolum=ogrenilen')
    const tablo = await screen.findByRole('grid', { name: 'Öğrenilen başlıklar' })
    const beklenen = new Date(Date.UTC(2026, 8, 28, 21, 30)).toLocaleString('tr-TR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })
    expect(within(tablo).getByText(beklenen)).toBeInTheDocument()
  })

  it('fmtTs tarih biçimi: UTC gece yarısı öncesi kayıt yerel güne düşer', () => {
    const an = new Date(Date.UTC(2026, 8, 28, 23, 30))
    expect(fmtTs('2026-09-28 23:30:00', 'utc', 'tarih')).toBe(an.toLocaleDateString('tr-TR', { day: '2-digit', month: '2-digit', year: 'numeric' }))
  })

  // Detektör: UTC saklanan (SQLite datetime('now')) alanı gösteren her yer fmtTs(…, 'utc') ile çevirir; ham dilim
  // (.slice(11, 16)) ya da fmtDate (UTC günü) kullanmaz. Yeni UTC alan gösteren yer buraya eklenir.
  const UTC_GOSTERIM: [string, string, RegExp][] = [
    ['pages/ayarlar/OgrenilenBasliklar.tsx', "fmtTs(k.neZaman, 'utc')", /fmtTs\(k\.neZaman\)/],
    ['pages/BulgularPage.tsx', "fmtTs(r.ts, 'utc')", /fmtDate\(r\.ts\)/],
    ['pages/IceriAktarPage.tsx', "fmtTs(s.tarih, 'utc')", /fmtTs\(s\.tarih\)/],
    ['pages/raporlar/RaporlarPage.tsx', "fmtTs(r.lastRun, 'utc')", /lastRun\.slice\(/],
    ['pages/raporlar/RaporOlusturucuPage.tsx', "fmtTs(sonCalisma, 'utc')", /sonCalisma\.slice\(/],
    ['pages/secim/Listeler.tsx', "fmtTs(l.olusturma, 'utc', 'tarih')", /fmtDate\(l\.olusturma\)/],
    ['pages/ayarlar/Sistem.tsx', "fmtTs(r.ts, 'utc')", /fmtTs\(r\.ts\)/],
    ['pages/ayarlar/Kullanicilar.tsx', "fmtTs(u.createdAt, 'utc')", /fmtTs\(u\.createdAt\)/],
    ['pages/ayarlar/VeriDuzeltme.tsx', "fmtTs(x.zaman, 'utc')", /fmtTs\([a-z]\.zaman\)/],
  ]
  for (const [dosya, olmali, olmamali] of UTC_GOSTERIM) {
    it(`${dosya}: UTC zaman yerel saate çevrilir`, () => {
      const src = readFileSync(resolve(__dirname, '..', dosya), 'utf8')
      expect(src).toContain(olmali)
      expect(src).not.toMatch(olmamali)
    })
  }
})
