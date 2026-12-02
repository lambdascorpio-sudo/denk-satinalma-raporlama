import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { SurecZamanCizelgesi, parseSurec } from '../drawer/SiparisSurec'
import { Timeline, timelineSeritleri } from '../ui'

/**
 * Tur 38 (karar): "çekmecelerdeki süreç çizelgesindeki tarihler birbirine girdiği için okunmuyor".
 * (1) Yıl tekrarı yok: yıl ilk tarihte ve yıl değişince yazılır; tam tarih title + ekran okuyucu metninde (bilgi kaybı yok).
 * (2) Boşluk etiketleri (gün) yan yana sığmazsa üst şeride çıkar (iki-üç şerit). Geometri tarayıcıda ölçülür
 * (e2e/surec-cizelge.e2e.ts); burada şerit seçimi ve metin sözleşmesi. Fixture UYDURMA.
 */
type A = Record<string, unknown>
const adim = (key: string, ad: string, tarih: string | null, ek: A = {}): A => ({
  key, ad, durum: tarih ? 'var' : 'veri_yok', tarih, tarih_son: null, kayit: tarih ? 1 : 0, toplam: 1, yer_tutucu_tarih: null, kilit: null, ...ek,
})
const kilitli = (key: string, ad: string): A => ({ key, ad, durum: 'kilitli', tarih: null, tarih_son: null, kayit: 0, toplam: 0, yer_tutucu_tarih: null, kilit: null })
const ciz = (adimlar: A[]) => {
  const s = parseSurec({ surec: { adimlar, araliklar: [], etiketler: [], kalem: 4, basis: {} } })
  if (!s) throw new Error('surec yok')
  render(<SurecZamanCizelgesi surec={s} firma={null} />)
  return within(screen.getByRole('list', { name: 'Sipariş süreç adımları' })).getAllByRole('listitem')
}
/** görünen (kısa) değer ve tam metin (title = ekran okuyucu metni) */
const deger = (li: HTMLElement) => {
  const v = li.querySelector('.dui-timeline__value') as HTMLElement
  return { gorunen: v.querySelector('[aria-hidden="true"]')?.textContent ?? v.textContent, tam: v.getAttribute('title'), sr: v.querySelector('.dui-sr')?.textContent ?? null }
}

describe('Tur 38 · süreç çizelgesi tarihleri: yıl tekrarı yok, tam tarih kaybolmaz', () => {
  it('aynı gün 3 adım: yıl yalnız ilk tarihte; tam tarih title + ekran okuyucu', () => {
    const li = ciz([
      adim('talep', 'Talep', '2026-03-12'),
      adim('siparis_olusturma', 'Sipariş oluşturma', '2026-03-12'),
      adim('onay', 'Onay', '2026-03-12'),
      adim('teslim', 'Teslim', '2026-03-15'),
      adim('fatura', 'Fatura', '2026-03-15'),
      kilitli('odeme', 'Ödeme'),
    ])
    expect(li.map((x) => deger(x).gorunen)).toEqual(['12.03.2026', '12.03', '12.03', '15.03', '15.03', 'kilitli'])
    expect(li.slice(0, 5).map((x) => deger(x).tam)).toEqual(['12.03.2026', '12.03.2026', '12.03.2026', '15.03.2026', '15.03.2026'])
    expect(li.slice(0, 5).map((x) => deger(x).sr)).toEqual(['12.03.2026', '12.03.2026', '12.03.2026', '15.03.2026', '15.03.2026'])
    expect(deger(li[5]!).tam).toBeNull()
  })

  it('300 gün yayılım + kalem aralıkları: yıl yalnız değişince; aralığın tam metni iki uçta yıllı', () => {
    const li = ciz([
      adim('talep', 'Talep', '2025-03-05'),
      adim('siparis_olusturma', 'Sipariş oluşturma', '2025-03-06'),
      adim('onay', 'Onay', '2025-03-07'),
      adim('teslim', 'Teslim', '2025-06-01', { tarih_son: '2025-11-22', durum: 'kismi' }),
      adim('fatura', 'Fatura', '2025-06-02', { tarih_son: '2026-01-01', durum: 'kismi' }),
    ])
    expect(li.map((x) => deger(x).gorunen)).toEqual(['05.03.2025', '06.03', '07.03', '01.06 – 22.11', '02.06 – 01.01.2026'])
    expect(deger(li[3]!).tam).toBe('01.06.2025 – 22.11.2025')
    expect(deger(li[4]!).tam).toBe('02.06.2025 – 01.01.2026')
  })

  it('yıl dönümü: yeni yıl tam yazılır; ilk adım aralıksa yıl sonda bir kez; yer tutucu tarih hep tam ve sırayı bozmaz', () => {
    const li = ciz([
      adim('talep', 'Talep', '2025-12-01', { tarih_son: '2025-12-20' }),
      adim('siparis_olusturma', 'Sipariş oluşturma', '2025-12-31'),
      adim('onay', 'Onay', null, { durum: 'yer_tutucu', yer_tutucu_tarih: '2100-01-01' }),
      adim('teslim', 'Teslim', '2026-01-02'),
      adim('fatura', 'Fatura', '2026-01-05'),
    ])
    expect(li.map((x) => deger(x).gorunen)).toEqual(['01.12 – 20.12.2025', '31.12', '01.01.2100', '02.01.2026', '05.01'])
    expect(deger(li[0]!).tam).toBe('01.12.2025 – 20.12.2025')
  })
})

describe('Tur 38 · boşluk etiketi şeritleri', () => {
  it('saf seçim: yan yana sığan etiket şeritte kalır, binen üst şeride çıkar, en çok 3 şerit', () => {
    expect(timelineSeritleri([{ sol: 0, sag: 40 }, { sol: 80, sag: 120 }, null])).toEqual([0, 0, 0])
    expect(timelineSeritleri([{ sol: 0, sag: 94 }, { sol: 88, sag: 180 }])).toEqual([0, 1])
    // en az 8 px boşluk: bitişik (2 px) etiketler de ayrılır
    expect(timelineSeritleri([{ sol: 0, sag: 78 }, { sol: 80, sag: 150 }])).toEqual([0, 1])
    expect(timelineSeritleri([null, { sol: 0, sag: 100 }, { sol: 60, sag: 160 }, { sol: 120, sag: 220 }])).toEqual([0, 0, 1, 0])
    expect(timelineSeritleri([{ sol: 0, sag: 200 }, { sol: 10, sag: 210 }, { sol: 20, sag: 220 }, { sol: 30, sag: 230 }])).toEqual([0, 1, 2, 2])
  })

  afterEach(() => vi.restoreAllMocks())

  it('ölçülen etiketler binerse ikincisi üst şeride çıkar (data-serit, çizelge üst payı)', () => {
    const kutu: Record<string, [number, number]> = { a: [100, 194], b: [180, 274] }
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
      const k = kutu[this.textContent ?? '']
      return { left: k?.[0] ?? 0, right: k?.[1] ?? 0, top: 0, bottom: 0, width: k ? k[1] - k[0] : 0, height: 0, x: 0, y: 0, toJSON: () => ({}) } as DOMRect
    })
    render(
      <Timeline
        label="Çizelge"
        steps={['1', '2', '3'].map((k) => ({ key: k, label: k, state: 'done' as const }))}
        gaps={[{ text: 'a' }, { text: 'b' }]}
      />,
    )
    const gaps = Array.from(document.querySelectorAll('.dui-timeline__gap'))
    expect(gaps.map((g) => g.getAttribute('data-serit'))).toEqual(['0', '1'])
    expect((screen.getByRole('list', { name: 'Çizelge' }) as HTMLElement).style.getPropertyValue('--dui-timeline-seritler')).toBe('1')
  })

  it('ölçüm yoksa (yerleşim yok) hepsi tek şeritte', () => {
    render(<Timeline label="Çizelge" steps={['1', '2', '3'].map((k) => ({ key: k, label: k, state: 'done' as const }))} gaps={[{ text: 'a' }, { text: 'b' }]} />)
    expect(Array.from(document.querySelectorAll('.dui-timeline__gap')).map((g) => g.getAttribute('data-serit'))).toEqual(['0', '0'])
  })
})
