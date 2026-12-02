/** Tur 60-D (BORC B4): çapraz tablo satır tavanı — ekran "ilk N / toplam M satır" der (sessiz kesme yok); kesilmediyse
 *  işaret yok. Sahte sunucu, uydurma veri. */
import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { pivotSatirNotu, sonucOku } from '../pages/raporlar/veri'
import { ADMIN, COMPANIES, mockServer, renderApp } from './harness'

const ok = (body: unknown) => ({ status: 200, body })

const KATALOG = {
  tabanlar: [{ key: 'firma', title: 'Firma', kilitli: null }],
  boyutlar: [
    { dim: 'firma', title: 'Firma', source: 'standart' },
    { dim: 'ay', title: 'Ay (sipariş onay)', source: 'standart' },
  ],
  olculer: [{ key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para', kilitli: null }],
  yetki_notu: 'alıcının veri yetkisiyle',
}

const pivot = (kesilen: number) => ({
  satir: { dim: 'firma', title: 'Firma' },
  sutun: { dim: 'ay', title: 'Ay (sipariş onay)' },
  deger: { key: 'harcama', title: 'Harcama', additive: true, bicim: 'para' },
  sutunlar: [{ etiket: '2025-01', toplam: 600 }],
  satirlar: [{ etiket: 'Firma Bir', toplam: 300, hucreler: [300] }],
  toplam: 600,
  kesilen_satir: kesilen,
  satir_toplam: 1 + kesilen,
  satir_siniri: 1,
  kesilen_sutun: 0,
  sutun_siniri: 60,
  para_birimleri: [],
})

const sonuc = (kesilen: number) => ({
  ad: 'Rapor',
  taban: { key: 'firma', title: 'Firma' },
  sutunlar: [{ key: 'firma', title: 'Firma', tur: 'text' }],
  gruplar: [],
  olculer: [{ key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para' }],
  satirlar: [{ tur: 'satir', hucreler: { firma: 'Firma Bir' }, degerler: { harcama: 300 }, kalem: 1 }],
  toplam: { degerler: { harcama: 600 }, kalem: 3, siparis: 3, satir: 3 },
  para_birimleri: [],
  pivot: pivot(kesilen),
  dayanak: { satir: 3, kesilen_satir: 0, kalem: 3, siparis: 3, kur_yok: 0, tutar_bos: 0, kalemsiz_siparis: 0, suzgec: {}, yetki: 'y' },
  uyarilar: [],
})

function sunucu(kesilen: number) {
  mockServer((url) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return ok(ADMIN)
      case '/api/analytics/companies':
        return ok(COMPANIES)
      case '/api/raporlar/katalog':
        return ok(KATALOG)
      case '/api/raporlar/calistir':
        return ok(sonuc(kesilen))
      case '/api/raporlar':
        return ok([])
    }
    return undefined
  })
}

describe('çapraz tablo satır tavanı', () => {
  it('ayrıştırma: toplam ve sınır okunur; not "İlk N / toplam M" der, kesilmediyse boş', () => {
    const pv = sonucOku({ satirlar: [], pivot: pivot(2) })?.pivot
    expect(pv?.satirToplam).toBe(3)
    expect(pv?.satirSiniri).toBe(1)
    expect(pv && pivotSatirNotu(pv)).toMatch(/^İlk 1 \/ toplam 3 satır gösteriliyor/)
    expect(pv && pivotSatirNotu(pv)).toContain('toplamlar tümünden')
    expect(pivotSatirNotu({ kesilen: 0, satirToplam: 5, satirSiniri: 500, satirlar: [] })).toBe('')
    // eski yanıt (satir_toplam yok): gösterilen + kesilen
    expect(pivotSatirNotu({ kesilen: 4, satirToplam: null, satirSiniri: null, satirlar: [1, 2] })).toMatch(/^İlk 2 \/ toplam 6 satır/)
  })

  it('ekran: kesildiyse tablonun üstünde açık işaret, kesilmediyse yok', async () => {
    sunucu(2)
    const { unmount } = renderApp('/raporlar/yeni?yil=2025&gorunum=gelismis')
    const isaret = await screen.findByTestId('capraz-kesik')
    expect(isaret).toHaveTextContent('İlk 1 / toplam 3 satır gösteriliyor')
    const tablo = screen.getByRole('table', { name: 'Çapraz tablo' })
    expect(within(tablo).getByText(/İlk 1 \/ toplam 3 satır/)).toBeInTheDocument()
    unmount()
    sunucu(0)
    renderApp('/raporlar/yeni?yil=2025&gorunum=gelismis')
    await screen.findByRole('table', { name: 'Çapraz tablo' })
    expect(screen.queryByTestId('capraz-kesik')).toBeNull()
  })
})
