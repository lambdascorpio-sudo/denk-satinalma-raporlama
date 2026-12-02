/** Tur 42 K2: Ayarlar › Birim eşleme (öneri uygulanmaz, POST gövdesi, kaldırma), çapraz tablo sütun kesme notu, Teklifler
 *  miktar nedeni tek sözlükten — sahte sunucu, uydurma veri. */
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { birimDurumu, parseBirimEsleme } from '../pages/ayarlar/BirimEsleme'
import { MIKTAR_NEDEN_METNI, miktarNedenMetni, pivotSutunNotu, sonucOku } from '../pages/raporlar/veri'
import * as ortak from '../pages/satinalma/miktarNedeni'
import { ADMIN, COMPANIES, mockServer, renderApp } from './harness'

afterEach(() => vi.unstubAllGlobals())

const ESLEME = {
  birimler: [
    { birim: 'AD', kalem: 40, teklif: 12, kanonik: null, esler: ['ADT'] },
    { birim: 'ADET', kalem: 3, teklif: 2, kanonik: null, esler: [] },
    { birim: 'ADT', kalem: 1, teklif: 0, kanonik: 'AD', esler: [] },
    { birim: 'KG', kalem: 9, teklif: 0, kanonik: null, esler: [] },
  ],
  eslemeler: [{ birim: 'ADT', kanonik: 'AD' }],
  oneriler: [{ birimler: ['AD', 'ADET'], kanonik: 'AD', neden: 'kısaltma benzerliği' }],
  birimsiz: { kalem: 5, teklif: 1 },
  basis: { kural: 'ölçü birimi kuralı · eşleme kuralı' },
}

function server() {
  return mockServer((url) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: ADMIN }
    if (p === '/api/settings/birim-esleme') return { status: 200, body: ESLEME }
    if (p === '/api/settings/birim-esleme/sil') return { status: 200, body: { ok: true } }
    if (p === '/api/auth/users') return { status: 200, body: [] }
    if (p === '/api/settings/backups') return { status: 200, body: [] }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    return undefined
  })
}

describe('birim eşleme yardımcıları', () => {
  it('ayrıştırma: bozuk satır atılır, öneri kanoniği çiftin dışındaysa ilk birim', () => {
    const v = parseBirimEsleme({
      ...ESLEME,
      birimler: [...ESLEME.birimler, { kalem: 3 }],
      oneriler: [...ESLEME.oneriler, { birimler: ['MT', 'M'], kanonik: 'X', neden: 'yazım farkı' }, { birimler: ['A'] }],
    })
    expect(v.birimler).toHaveLength(4)
    expect(v.oneriler).toHaveLength(2)
    expect(v.oneriler[1]?.kanonik).toBe('MT')
    expect(v.birimsiz).toEqual({ kalem: 5, teklif: 1 })
    expect(parseBirimEsleme(null).birimler).toEqual([])
  })
  it('durum metni: eşli, kanonik, tek başına', () => {
    const v = parseBirimEsleme(ESLEME)
    expect(birimDurumu(v.birimler[2]!)).toBe('ADT → AD')
    expect(birimDurumu(v.birimler[0]!)).toBe('kanonik · 1 eş (ADT)')
    expect(birimDurumu(v.birimler[3]!)).toBe('tek başına')
  })
})

describe('Ayarlar · Birim eşleme', () => {
  it('birimler sayılarıyla, öneri yalnız tıklanınca POST edilir; kaldırma /sil gövdesiyle', async () => {
    const { calls } = server()
    renderApp('/ayarlar?bolum=birim-esleme')
    const tablo = await screen.findByRole('grid', { name: 'Verideki birimler' })
    expect(within(tablo).getByText('ADT → AD')).toBeInTheDocument()
    expect(within(tablo).getByText('40')).toBeInTheDocument()
    const oneri = screen.getByRole('grid', { name: 'Olası eş birimler' })
    expect(within(oneri).getByText('kısaltma benzerliği')).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'POST')).toBe(false)              // öneri kendiliğinden uygulanmaz
    expect(screen.getByText(/5 sipariş kalemi ve 1 teklif satırında birim boş/)).toBeInTheDocument()
    fireEvent.click(within(oneri).getByRole('button', { name: 'ADET → AD' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/settings/birim-esleme')).toBe(true))
    expect(calls.find((c) => c.method === 'POST' && c.path === '/api/settings/birim-esleme')?.body).toEqual({ birim: 'ADET', kanonik: 'AD' })
    fireEvent.click(within(tablo).getByRole('button', { name: 'Eşlemeyi kaldır' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/api/settings/birim-esleme/sil')).toBe(true))
    expect(calls.find((c) => c.path === '/api/settings/birim-esleme/sil')?.body).toEqual({ birim: 'ADT' })
  })
  it('menüde "Birim eşleme" bölümü var', async () => {
    server()
    renderApp('/ayarlar?bolum=birim-esleme')
    expect(await screen.findByRole('heading', { name: 'Birim eşleme', level: 1 })).toBeInTheDocument()
  })
})

describe('çapraz tablo sütun kesme', () => {
  it('kesilen sütun sayısı ve sınır okunur; not "N sütun daha" der, kesilmediyse boş', () => {
    const s = sonucOku({
      satirlar: [],
      pivot: {
        satir: { dim: 'firma', title: 'Firma' }, sutun: { dim: 'ay', title: 'Ay' },
        deger: { key: 'harcama', title: 'Harcama', additive: true, bicim: 'para' },
        sutunlar: [{ etiket: 'Oca', toplam: 1 }], satirlar: [], toplam: 9, kesilen_satir: 0,
        kesilen_sutun: 12, sutun_siniri: 60, para_birimleri: [],
      },
    })
    const pv = s?.pivot
    expect(pv?.kesilenSutun).toBe(12)
    expect(pv && pivotSutunNotu(pv)).toContain('12 sütun daha (ilk 60 sütun gösteriliyor)')
    expect(pv && pivotSutunNotu(pv)).toContain('toplamlar tümünden')
    expect(pivotSutunNotu({ kesilenSutun: 0, sutunSiniri: 60 })).toBe('')
  })
})

describe('miktar nedeni tek sözlük', () => {
  it('rapor ekranları ve Teklifler aynı nesneyi okur', () => {
    expect(MIKTAR_NEDEN_METNI).toBe(ortak.MIKTAR_NEDEN_METNI)
    expect(miktarNedenMetni).toBe(ortak.miktarNedenMetni)
    expect(ortak.miktarNedenMetni('birim_karisik')).toBe('birden çok birim — toplanmaz')
    expect(ortak.miktarNedenMetni('bilinmeyen')).toBe('veri yok')
  })
})
