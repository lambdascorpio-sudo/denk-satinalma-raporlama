/**
 * D1 (denetim bulgu 5): Tasarruf değer listesi isteği ekrandaki para birimi seçimini (`currency`) taşır — sayılar
 * tablodaki satırlarla aynı kapsamda. Sunucu parametresi D2'de (`/api/tablolar/tasarruf/degerler?currency=`).
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { degerYukleyici } from '../pages/satinalma/tabloFiltreBag'

describe('Tasarruf değer listesi para birimini gönderir (D1 bulgu 5)', () => {
  afterEach(() => vi.unstubAllGlobals())

  async function istekAdresi(ek?: { currency?: string | null }): Promise<URL> {
    let adres = ''
    vi.stubGlobal(
      'fetch',
      vi.fn(async (u: string | URL) => {
        adres = String(u)
        return new Response(JSON.stringify({ degerler: [] }), { status: 200, headers: { 'content-type': 'application/json' } })
      }),
    )
    await degerYukleyici('tasarruf', { year: 2026 }, ek)('urun', '', [], new AbortController().signal)
    return new URL(adres, 'http://x')
  }

  it('para birimi seçiliyse currency parametresi gider; seçili değilse gitmez', async () => {
    expect((await istekAdresi({ currency: 'EUR' })).searchParams.get('currency')).toBe('EUR')
    expect((await istekAdresi({ currency: null })).searchParams.has('currency')).toBe(false)
    expect((await istekAdresi()).searchParams.has('currency')).toBe(false)
  })

  it('Denetim: eski süzgeçler (eylem / kullanıcı / sonuç) değer listesine gider; boş olan gitmez', async () => {
    let adres = ''
    vi.stubGlobal(
      'fetch',
      vi.fn(async (u: string | URL) => {
        adres = String(u)
        return new Response(JSON.stringify({ degerler: [] }), { status: 200, headers: { 'content-type': 'application/json' } })
      }),
    )
    await degerYukleyici('denetim', {}, { eylem: 'giris', kullanici: undefined, basarili: false })('eylem', '', [], new AbortController().signal)
    const q = new URL(adres, 'http://x').searchParams
    expect(q.get('eylem')).toBe('giris')
    expect(q.get('basarili')).toBe('false')
    expect(q.has('kullanici')).toBe(false)
  })

  it('Sistem › Denetim tablosu değer yükleyicisine sayfanın eski süzgeçlerini verir', () => {
    const kaynak = readFileSync(resolve(__dirname, '../pages/ayarlar/Sistem.tsx'), 'utf8')
    expect(kaynak).toMatch(/degerYukleyici\('denetim', BOS_KAPSAM, \{ kullanici: sorgu\.kullanici, eylem: sorgu\.eylem, sonuc: sorgu\.sonuc \}\)/) // Tur 62-A5: tek sonuç tanımı
  })

  it('TekliflerPage Tasarruf tablosu değer yükleyicisine tCur verir', () => {
    const kaynak = readFileSync(resolve(__dirname, '../pages/TekliflerPage.tsx'), 'utf8')
    expect(kaynak).toMatch(/degerYukleyici\('tasarruf', apiQuery, \{ currency: tCur \}\)/)
  })
})
