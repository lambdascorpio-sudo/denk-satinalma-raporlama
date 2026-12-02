/**
 * Tur 82 — Ayarlar › Grup VKN: aday cari kod önekleri alanı (settings.aday_cari_onekleri) ve yükleme sonucu sayacı.
 * Fikstürler uydurma; değerler yalnız sahte uç yanıtından.
 */
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { parseSonuc } from '../pages/iceriAktar/veri'
import { ADMIN, mockServer, renderApp } from './harness'

afterEach(() => vi.unstubAllGlobals())

const YOL = '/api/settings/grup-vkn'

function sunucu(ayarlar: Record<string, string>) {
  return mockServer((url, init) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: ADMIN }
    if (p === YOL && init.method === 'GET') return { status: 200, body: { toplam: 0, sayfa: 1, boyut: 500, vknler: [], ozet: null } }
    if (p === '/api/settings/' && init.method === 'GET') return { status: 200, body: ayarlar }
    if (p === '/api/settings/aday_cari_onekleri' && init.method === 'PUT') return { status: 200, body: { ok: true } }
    return undefined
  })
}

describe('Ayarlar › aday cari kod önekleri', () => {
  it('ayar yoksa varsayılan A görünür; değişiklik PUT gövdesiyle kaydedilir', async () => {
    const s = sunucu({})
    renderApp('/ayarlar/tanim/grup-vkn')
    const giris = (await screen.findByLabelText('Aday cari kod önekleri')) as HTMLInputElement
    await waitFor(() => expect(giris.value).toBe('A'))
    expect(screen.getByText('Bu öneklerle başlayan cari kodlar tedarikçi eşlemesinde kullanılmaz (ör. A)')).toBeInTheDocument()
    const kaydet = screen.getByRole('button', { name: 'Kaydet' })
    expect(kaydet).toBeDisabled()
    fireEvent.change(giris, { target: { value: ' A, X ' } })
    fireEvent.click(kaydet)
    await waitFor(() => expect(s.calls.some((c) => c.path === '/api/settings/aday_cari_onekleri' && c.method === 'PUT')).toBe(true))
    expect(s.calls.find((c) => c.path === '/api/settings/aday_cari_onekleri' && c.method === 'PUT')?.body).toEqual({ value: 'A, X' })
    expect(await screen.findByText(/Aday cari kod önekleri kaydedildi/)).toBeInTheDocument()
  })

  it('sunucu 422 verirse Türkçe mesaj gösterilir, taslak korunur (D8)', async () => {
    const mesaj = 'Aday cari kod önekleri: boş önek olamaz (virgüller arasında önek yazın, ör. A, X)'
    mockServer((url, init) => {
      const p = url.pathname
      if (p === '/api/auth/me') return { status: 200, body: ADMIN }
      if (p === YOL && init.method === 'GET') return { status: 200, body: { toplam: 0, sayfa: 1, boyut: 500, vknler: [], ozet: null } }
      if (p === '/api/settings/' && init.method === 'GET') return { status: 200, body: {} }
      if (p === '/api/settings/aday_cari_onekleri' && init.method === 'PUT') return { status: 422, body: { detail: mesaj } }
      return undefined
    })
    renderApp('/ayarlar/tanim/grup-vkn')
    const giris = (await screen.findByLabelText('Aday cari kod önekleri')) as HTMLInputElement
    await waitFor(() => expect(giris.value).toBe('A'))
    fireEvent.change(giris, { target: { value: '  ,  ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Kaydet' }))
    expect(await screen.findByText(mesaj)).toBeInTheDocument()
    expect(screen.queryByText(/kaydedildi/)).not.toBeInTheDocument()
    expect(giris.value).toBe('  ,  ')
  })

  it('kayıtlı boş değer (kural kapalı) boş görünür, A ile doldurulmaz', async () => {
    sunucu({ aday_cari_onekleri: '' })
    renderApp('/ayarlar/tanim/grup-vkn')
    const giris = (await screen.findByLabelText('Aday cari kod önekleri')) as HTMLInputElement
    await waitFor(() => expect(giris.value).toBe(''))
  })
})

describe('Yükleme sonucu: aday cari kod sayacı', () => {
  const taban = { ok: true, inserted: 1, updated: 0, skipped: 0, total_rows: 1, errors: [] }
  it('sayaç ve önekler uçtan okunur; anahtar yoksa null', () => {
    expect(parseSonuc({ ...taban, aday_cari_kod: 3, aday_cari_onekleri: ['A', 'X'] })?.adayCari).toEqual({ sayi: 3, onekler: ['A', 'X'] })
    expect(parseSonuc(taban)?.adayCari).toBeNull()
  })
})
