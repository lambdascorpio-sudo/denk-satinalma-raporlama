/** Tur 37-A — "veri yok" kalan üç görsel: Kişi aylık döngü süresi · Bulgu önce/sonra · Karşılaştır ortak ürün endeksi.
 * Yer tutucu yerine seri çizilir; boş seride "veri yok" (0 çizilmez). Uydurma veri. */
import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { DonguGrafigi } from '../pages/ekip/KisiCekmece'
import type { KisiDetayi } from '../pages/ekip/ekipVeri'
import { OnceSonra, parseBulgular, parseSeri } from '../pages/BulgularPage'
import { OrtakEndeks } from '../drawer/KarsilastirCekmece'
import { parseKarsilastirma } from '../pages/secim/veri'

const kaynak = (yol: string) => readFileSync(resolve(__dirname, '..', yol), 'utf8')
const AYLAR = ['01.26', '02.26', '03.26']

const kisi = (dongu: { ay: string; gun: number | null; n: number }[], neden: string | null = null) =>
  ({ ad: 'Uyd Kişi', ozet: { dongu_trend: dongu, dongu_n: 3, dongu_tanim: 'talep → sipariş', dongu_neden: neden } }) as unknown as KisiDetayi

describe('Kişi › aylık döngü süresi', () => {
  it('sunucu serisi çizilir; başlıkta kayıt sayısı (basis)', () => {
    render(<DonguGrafigi d={kisi([{ ay: '2026-01', gun: 7.5, n: 2 }, { ay: '2026-02', gun: null, n: 0 }, { ay: '2026-03', gun: 9, n: 1 }])} baslik="Döngü süresi" aylar={AYLAR} />)
    expect(screen.getByRole('img', { name: /Döngü süresi · son 12 ay · Uyd Kişi · ay medyanı/ })).toBeInTheDocument()
    expect(screen.getByText(/3 kayıt/)).toBeInTheDocument()
    expect(screen.queryByText('veri yok')).toBeNull()
  })
  it('değeri olan ay yoksa "veri yok" + sunucunun nedeni; çizgi yok', () => {
    render(<DonguGrafigi d={kisi([{ ay: '2026-01', gun: null, n: 0 }, { ay: '2026-02', gun: null, n: 0 }, { ay: '2026-03', gun: null, n: 0 }], 'Talep onay tarihi alanı yok')} baslik="İlk onaya bekleme" aylar={AYLAR} />)
    expect(screen.queryByRole('img')).toBeNull()
    expect(screen.getByText('Talep onay tarihi alanı yok')).toBeInTheDocument()
  })
  it('seri yoksa (eski yanıt) "veri yok"', () => {
    render(<DonguGrafigi d={{ ad: 'X', ozet: {} } as unknown as KisiDetayi} baslik="Döngü süresi" aylar={AYLAR} />)
    expect(screen.queryByRole('img')).toBeNull()
    expect(screen.getByText('veri yok')).toBeInTheDocument()
  })
  it('yer tutucu metni kaynakta kalmadı', () => {
    expect(kaynak('pages/ekip/KisiCekmece.tsx')).not.toMatch(/Aylık kırılım bu uçta hesaplanmıyor/)
  })
})

describe('Bulgu › önce/sonra', () => {
  it('parseSeri: aylarla boyu tutmayan seri atılır, null korunur (0 değil)', () => {
    expect(parseSeri({ aylar: ['2026-01', '2026-02'], degerler: [100, null], n: [null, 0], baz_ay: '2026-01' })).toEqual({ aylar: ['2026-01', '2026-02'], degerler: [100, null], n: [null, 0], bazAy: '2026-01' })
    expect(parseSeri({ aylar: ['2026-01'], degerler: [100, 110] })).toBeNull()
    expect(parseSeri(null)).toBeNull()
  })
  it('parseBulgular seriyi taşır; seri çizilir', () => {
    const v = parseBulgular({ items: [{ kural: 'fiyat-endeksi', grup: 'endeks', hesap: 'bulgu', baslik: 'Fiyat endeksi', seri: { aylar: ['2026-01', '2026-02', '2026-03'], degerler: [100, 112.4, 118], n: [null, 4, 3], baz_ay: '2026-01' } }] })
    const b = v?.items[0]
    expect(b?.seri?.degerler).toEqual([100, 112.4, 118])
    render(<OnceSonra b={b!} />)
    expect(screen.getByRole('img', { name: /Fiyat endeksi · aylık fiyat endeksi/ })).toBeInTheDocument()
    expect(screen.getByText(/baz 2026-01 = 100/)).toBeInTheDocument()
  })
  it('seri yoksa ya da hepsi null ise "veri yok"', () => {
    const { unmount } = render(<OnceSonra b={{ baslik: 'B', seri: null }} />)
    expect(screen.getByText('veri yok')).toBeInTheDocument()
    unmount()
    render(<OnceSonra b={{ baslik: 'B', seri: { aylar: ['2026-01'], degerler: [null], n: [null], bazAy: null } }} />)
    expect(screen.queryByRole('img')).toBeNull()
    expect(screen.getByText('veri yok')).toBeInTheDocument()
  })
})

describe('Karşılaştır › ortak ürün aylık fiyat endeksi', () => {
  const ham = (ortak_endeks: unknown) => ({ tur: 'tedarikci', sutunlar: [{ id: 1, baslik: 'Uyd Ted A' }, { id: 2, baslik: 'Uyd Ted B' }], satirlar: [], ortak_endeks })
  it('tedarikçi başına seri çizilir; kur yok çift sayısı başlıkta', () => {
    const k = parseKarsilastirma(ham({ aylar: ['2026-01', '2026-02', '2026-03'], etiketler: AYLAR, sepet_urun: 4, neden: null, kural: 'sepet', tutar_bilinmeyen_cift: 2, seriler: [{ id: 1, degerler: [100, 110, 121], tutar_bilinmeyen_cift: 1 }, { id: 2, degerler: [100, null, 110], tutar_bilinmeyen_cift: 1 }] }))!
    expect(k.ortakEndeks?.seriler.map((s) => s.degerler)).toEqual([[100, 110, 121], [100, null, 110]])
    render(<OrtakEndeks k={k} />)
    expect(screen.getByRole('img', { name: /Ortak ürün fiyat endeksi: A, B/ })).toBeInTheDocument()
    expect(screen.getByText(/4 ortak ürün · kur yok 2 çift hariç/)).toBeInTheDocument()
  })
  it('ortak ürün yoksa "veri yok" + neden; çizgi yok', () => {
    const k = parseKarsilastirma(ham({ aylar: ['2026-01'], etiketler: ['01.26'], sepet_urun: 0, neden: 'ortak ürünü yok', seriler: [{ id: 1, degerler: [null] }, { id: 2, degerler: [null] }] }))!
    render(<OrtakEndeks k={k} />)
    expect(screen.queryByRole('img')).toBeNull()
    expect(screen.getByText('ortak ürünü yok')).toBeInTheDocument()
  })
  it('alan yoksa (eski yanıt) "veri yok"; yer tutucu metni kaynakta kalmadı', () => {
    const k = parseKarsilastirma(ham(undefined))!
    expect(k.ortakEndeks).toBeNull()
    render(<OrtakEndeks k={k} />)
    expect(screen.getByText('veri yok')).toBeInTheDocument()
    expect(kaynak('drawer/KarsilastirCekmece.tsx')).not.toMatch(/bu uçta hesaplanmıyor/)
  })
})
