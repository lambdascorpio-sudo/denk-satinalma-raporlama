/**
 * Tur 80-A — Ayarlar › Grup VKN ve aynı dosya uyarısı. Fikstürler uydurma; sayılar yalnız sahte uç yanıtından.
 */
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { parseSonuc } from '../pages/iceriAktar/veri'
import { ADMIN, mockServer, renderApp } from './harness'

afterEach(() => vi.unstubAllGlobals())

const YOL = '/api/settings/grup-vkn'
const OZET = { tedarikci: 40, vkn_li_tedarikci: 30, isaretli_tedarikci: 3 }

function sunucu(vknler: { vkn: string; eslesen_tedarikci: number | null; created_at: string | null }[], post?: { status: number; body: unknown }) {
  return mockServer((url, init) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: ADMIN }
    if (p === YOL && init.method === 'GET') {
      return { status: 200, body: { toplam: vknler.length, sayfa: 1, boyut: 500, vknler, ozet: OZET } }
    }
    if (p === YOL && init.method === 'POST') return post ?? { status: 200, body: { vkn: 'x', degisen_tedarikci: 1 } }
    if (p.startsWith(`${YOL}/`) && init.method === 'DELETE') return { status: 200, body: { vkn: 'x', degisen_tedarikci: 1 } }
    return undefined
  })
}

describe('Ayarlar › Grup VKN', () => {
  it('boş liste "ölçülemiyor" der, 0 göstermez', async () => {
    sunucu([])
    renderApp('/ayarlar/tanim/grup-vkn')
    expect(await screen.findByText('Henüz grup VKN girilmedi, grup içi alım ölçülemiyor')).toBeInTheDocument()
  })

  it('satır ve özet uçtan gelir; ekle POST gövdesi, çıkar DELETE yolu', async () => {
    const s = sunucu([{ vkn: '1234567801', eslesen_tedarikci: 2, created_at: '2026-10-01 10:00:00' }])
    renderApp('/ayarlar/tanim/grup-vkn')
    expect(await screen.findByText('1234567801')).toBeInTheDocument()
    fireEvent.change(screen.getByTestId('grup-vkn-giris'), { target: { value: ' 1234567802 ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ekle' }))
    await waitFor(() => expect(s.calls.some((c) => c.path === YOL && c.method === 'POST')).toBe(true))
    expect(s.calls.find((c) => c.path === YOL && c.method === 'POST')?.body).toEqual({ vkn: '1234567802' })
    fireEvent.click(await screen.findByRole('button', { name: '1234567801 listeden çıkar' }))
    await waitFor(() => expect(s.calls.some((c) => c.path === `${YOL}/1234567801` && c.method === 'DELETE')).toBe(true))
  })

  it('sunucunun 400 mesajı ekranda', async () => {
    sunucu([], { status: 400, body: { detail: 'VKN 10 ya da 11 haneli rakam olmalı' } })
    renderApp('/ayarlar/tanim/grup-vkn')
    fireEvent.change(await screen.findByTestId('grup-vkn-giris'), { target: { value: '12' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ekle' }))
    expect(await screen.findByText(/VKN 10 ya da 11 haneli rakam olmalı/)).toBeInTheDocument()
  })
})

describe('Aynı dosya uyarısı', () => {
  it('sonuç özeti uyarı metnini uçtan okur; yoksa null', () => {
    const taban = { ok: true, inserted: 1, updated: 0, skipped: 0, total_rows: 1, errors: [] }
    expect(parseSonuc({ ...taban, ayni_dosya: { tarih: '2026-10-01 10:00:00', mesaj: 'Bu dosya daha önce yüklendi: 01.10.2026 10:00' } })?.ayniDosya).toBe(
      'Bu dosya daha önce yüklendi: 01.10.2026 10:00',
    )
    expect(parseSonuc(taban)?.ayniDosya).toBeNull()
  })
})
