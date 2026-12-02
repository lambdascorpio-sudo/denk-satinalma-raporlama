import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { OnayAkisiBolumu, parseOnayAkisi } from '../drawer/SiparisSurec'

// Tur 31-D: sipariş çekmecesi · Süreç · Onay akışı (uydurma veri). Süre/istisna sunucudan aynen; arayüz hesaplamaz.
const kademe = (k: Record<string, unknown>) => ({
  kisi: null,
  zaman: null,
  durum: 'onaylandi',
  gun: null,
  neden: null,
  bekleme_gun: null,
  istisna: null,
  ...k,
})
const yanit = (o: Record<string, unknown>) => ({
  durum: 'var',
  kademeler: [],
  ayristirilamadi: 0,
  ham_metin: null,
  en_uzun_kademe: null,
  toplam_gun: null,
  bekleyen: 0,
  uzun_bekleme_esik_gun: 7,
  veri_tarihi: '2026-03-01',
  tanim: 'Kademeler Onay Bilgileri metninden.',
  ...o,
})
const ciz = (o: Record<string, unknown>) => render(<OnayAkisiBolumu veri={parseOnayAkisi(yanit(o))!} />)

describe('T31D onay akışı', () => {
  it('kademeler sırayla: kişi, zaman, süre; en uzun kademe tek turuncu istisna; toplam sunucudan', () => {
    ciz({
      kademeler: [
        kademe({ kademe: 1, kisi: 'Uyd Onayci Bir', zaman: '2026-01-11T12:00:00', gun: 1.5 }),
        kademe({ kademe: 2, kisi: 'Uyd Onayci Iki', zaman: '2026-01-14T12:00:00', gun: 3, istisna: 'en_uzun' }),
        kademe({ kademe: 3, kisi: 'Uyd Onayci Uc', zaman: '2026-01-15T00:00:00', gun: 0.5 }),
      ],
      en_uzun_kademe: 2,
      toplam_gun: 5,
    })
    const b = screen.getByTestId('onay-akisi')
    expect(within(b).getByText('Onay akışı')).toBeTruthy()
    const k = within(b).getAllByTestId('kademe')
    expect(k).toHaveLength(3)
    expect(k[0]!.textContent).toContain('Kademe 1')
    expect(k[0]!.textContent).toContain('1,5')
    expect(k[0]!.textContent).toContain('Uyd Onayci Bir · 11.01.2026 12:00')
    expect(k.filter((x) => x.dataset.ton === 'istisna')).toEqual([k[1]])
    expect(k[1]!.textContent).toContain('en uzun')
    expect(b.textContent).toContain('toplam 5,0 gün')
  })

  it('yer tutucu kademe "bekliyor"; uzun bekleyen turuncu, sonraki kademe yalnız bekliyor', () => {
    ciz({
      kademeler: [
        kademe({ kademe: 1, kisi: 'Uyd Onayci Bir', zaman: '2026-02-02T00:00:00', gun: 1 }),
        kademe({ kademe: 2, durum: 'bekliyor', bekleme_gun: 27, istisna: 'uzun_bekleyen' }),
        kademe({ kademe: 3, durum: 'bekliyor' }),
      ],
      bekleyen: 2,
    })
    const k = screen.getAllByTestId('kademe')
    expect(k[1]!.textContent).toContain('bekliyor')
    expect(k[1]!.textContent).toContain('27 gündür')
    expect(k[1]!.dataset.ton).toBe('istisna')
    expect(k[1]!.textContent).toContain('uzun bekliyor')
    expect(k[2]!.textContent).toContain('bekliyor')
    expect(k[2]!.dataset.ton).toBeUndefined()
    expect(k[0]!.dataset.ton).toBeUndefined()
    expect(screen.getByTestId('onay-akisi').textContent).toContain('2 kademe bekliyor')
  })

  it('süresi ölçülemeyen onaylı kademe 0 değil, nedeniyle veri yok', () => {
    ciz({ kademeler: [kademe({ kademe: 2, kisi: 'Uyd Onayci', zaman: '2026-01-14T12:00:00', neden: 'onceki_onaysiz' })] })
    const k = screen.getByTestId('kademe')
    expect(k.textContent).toContain('önceki kademe onaysız')
    expect(k.textContent).not.toMatch(/\b0 gün/)
  })

  it('onay bilgisi boş: nötr durum, uydurma kademe yok', () => {
    ciz({ durum: 'bos' })
    const b = screen.getByTestId('onay-akisi')
    expect(b.textContent).toContain('Bu sipariş için onay bilgisi yok')
    expect(within(b).queryAllByTestId('kademe')).toHaveLength(0)
    expect(b.querySelector('[data-ton="istisna"]')).toBeNull()
  })

  it('çözümlenemeyen metin sessiz atılmaz: sayı ve ham metin görünür', () => {
    ciz({ durum: 'ayristirilamadi', ayristirilamadi: 1, ham_metin: 'bozuk onay metni' })
    const b = screen.getByTestId('onay-akisi')
    expect(b.textContent).toContain('Bu sipariş için onay bilgisi yok')
    expect(screen.getByTestId('onay-cozumlenemedi').textContent).toContain('1 parça çözümlenemedi')
    expect(screen.getByTestId('onay-cozumlenemedi').textContent).toContain('bozuk onay metni')
  })

  it('tanım kalıcı yazı değil, (i) içinde', () => {
    ciz({ kademeler: [kademe({ kademe: 1, kisi: 'Uyd', zaman: '2026-01-11T12:00:00', gun: 1 })] })
    expect(screen.getByTestId('onay-akisi').textContent).not.toContain('Kademeler Onay Bilgileri metninden')
  })
})
