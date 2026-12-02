/**
 * Tur 19B — teklif grubunu kayıtlı listeye kaydet (uydurma fixture): Teklifler seçim çubuğunda "Seçimi kaydet" AÇIK ve
 * `anahtarlar` (grup anahtarı, metin) gönderir · Teklifler › Listeler'de teklif listesi: Excel `quotes.xlsx?keys=`,
 * Karşılaştır anahtarlarla, Toplu analiz kapalı + nedenli · kayıt çıkar `anahtarlar` ile · silinen grup sayaçla görünür.
 */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { beforeEach, describe, expect, it } from 'vitest'
import { SelectionBar } from '../ui'
import { createQueryClient } from '../api/query'
import { ListelerPaneli, parseListeKayitlari } from '../pages/secim/Listeler'
import { useSeciminKaydetEylemi } from '../pages/secim/SecimParcalari'
import { parseAcikListe } from '../pages/secim/veri'
import { mockServer, type Handler } from './harness'

function Sar({ children }: { children: ReactNode }) {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return (
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/teklifler?bolum=listeler']}>{children}</MemoryRouter>
    </QueryClientProvider>
  )
}

function ciz(handler: Handler, ui: ReactNode) {
  const srv = mockServer(handler)
  render(<Sar>{ui}</Sar>)
  return srv
}

beforeEach(() => {
  Object.assign(URL, { createObjectURL: () => 'blob:sahte', revokeObjectURL: () => undefined })
})

const K1 = '1_KTLP-1_5'
const K2 = '1_KTLP-2_6'
const LISTE = { id: 31, ad: 'Kurgu teklif listesi', tur: 'teklif', olusturma: '2026-10-01 10:00:00', kayit: 2, silinen: 1, sahip: 'x' }
const ACIK = {
  ...LISTE,
  kayit_ids: [],
  anahtarlar: [K1, K2],
  kayitlar: [
    { anahtar: K1, ad: 'KTLP-1', alt: 'Kurgu ürün · K01' },
    { anahtar: K2, ad: 'KTLP-2', alt: 'Kurgu ürün 2 · K01' },
  ],
}

function sunucu(ek?: Handler): Handler {
  return (url, init) => {
    const r = ek?.(url, init)
    if (r) return r
    if (url.pathname === '/api/listeler/' && init.method === 'GET') return { status: 200, body: { data: [LISTE], basis: {} } }
    if (url.pathname === '/api/listeler/31' && init.method === 'GET') return { status: 200, body: ACIK }
    return undefined
  }
}

describe('Ayrıştırıcılar: teklif listesi anahtar taşır', () => {
  it('parseAcikListe teklif türünü ve anahtarları okur; parseListeKayitlari üyeyi anahtardan alır', () => {
    const a = parseAcikListe(ACIK)
    expect(a?.tur).toBe('teklif')
    expect(a?.anahtarlar).toEqual([K1, K2])
    expect(a?.kayitIds).toEqual([])
    expect(parseListeKayitlari(ACIK).map((k) => k.uye)).toEqual([K1, K2])
    expect(parseListeKayitlari({ kayitlar: [{ id: 4, ad: 'U', alt: null }] })[0]?.uye).toBe('4')
  })
})

function KaydetCubugu({ ids }: { ids: string[] }) {
  const k = useSeciminKaydetEylemi('teklif', ids)
  return (
    <>
      <SelectionBar count={ids.length} unit="teklif grubu" actions={[k.eylem]} onClear={() => undefined} />
      {k.diyalog}
    </>
  )
}

describe('Teklifler: "Seçimi kaydet" açık', () => {
  it('çubuktan diyalog açılır, POST /api/listeler/ {tur: teklif, anahtarlar} gider, kaydedildi bildirimi', async () => {
    const srv = ciz(
      (url, init) => (url.pathname === '/api/listeler/' && init.method === 'POST' ? { status: 200, body: { id: 31, kayit: 2, eklenemeyen: 0 } } : undefined),
      <KaydetCubugu ids={[K1, K2]} />,
    )
    const user = userEvent.setup()
    expect(screen.getByTestId('secim-kaydet')).toBeEnabled()
    await user.click(screen.getByTestId('secim-kaydet'))
    await user.type(await screen.findByTestId('liste-adi'), 'Kurgu teklif')
    await user.click(screen.getByTestId('liste-kaydet'))
    await waitFor(() => expect(srv.calls.some((c) => c.method === 'POST' && c.path === '/api/listeler/')).toBe(true))
    expect(srv.calls.find((c) => c.method === 'POST')?.body).toEqual({ ad: 'Kurgu teklif', tur: 'teklif', anahtarlar: [K1, K2] })
    expect(await screen.findByText('“Kurgu teklif” kaydedildi')).toBeInTheDocument()
  })

  it('eklenemeyen grup sayıyla yazılır (sessiz düşmez)', async () => {
    ciz(
      (url, init) => (url.pathname === '/api/listeler/' && init.method === 'POST' ? { status: 200, body: { id: 31, kayit: 1, eklenemeyen: 1 } } : undefined),
      <KaydetCubugu ids={[K1, K2]} />,
    )
    const user = userEvent.setup()
    await user.click(screen.getByTestId('secim-kaydet'))
    await user.type(await screen.findByTestId('liste-adi'), 'Kurgu')
    await user.click(screen.getByTestId('liste-kaydet'))
    expect(await screen.findByText(/1 teklif grubu; 1 kayıt görünmediği ya da bulunmadığı için eklenemedi/)).toBeInTheDocument()
  })
})

describe('Ürünsüz teklif grubu (Tur 19B ek)', () => {
  it('ürünü olmayan grup ayrı nedenle sayılır, görünmeyenle karışmaz', async () => {
    ciz(
      (url, init) => (url.pathname === '/api/listeler/' && init.method === 'POST' ? { status: 200, body: { id: 31, kayit: 1, eklenemeyen: 2, urunsuz: 1 } } : undefined),
      <KaydetCubugu ids={[K1, K2, '1_KTLP-5_None']} />,
    )
    const user = userEvent.setup()
    await user.click(screen.getByTestId('secim-kaydet'))
    await user.type(await screen.findByTestId('liste-adi'), 'Kurgu')
    await user.click(screen.getByTestId('liste-kaydet'))
    expect(await screen.findByText(/1 kayıt görünmediği ya da bulunmadığı için eklenemedi; 1 teklif grubunun ürünü olmadığı için eklenemedi/)).toBeInTheDocument()
  })
})

describe('Teklifler › Listeler: teklif listesi', () => {
  it('satır: kayıt sayısı + silinen sayaç; Toplu analiz kapalı ve nedenli', async () => {
    ciz(sunucu(), <ListelerPaneli tur="teklif" />)
    const satir = (await screen.findByTestId('liste-31')).closest('tr') as HTMLElement
    expect(satir).toHaveTextContent('2 teklif grubu')
    expect(screen.getByTestId('liste-silinen-31')).toHaveTextContent('1 teklif grubu artık bulunmuyor')
    const toplu = within(satir).getByRole('button', { name: 'Toplu analiz' })
    expect(toplu).toBeDisabled()
    expect(toplu).toHaveAttribute('title', 'Teklif gruplarında toplu analiz yok')
    expect(within(satir).getByRole('button', { name: 'Karşılaştır' })).toBeEnabled()
  })

  it('Excel: liste açılır, quotes.xlsx ?keys= ile listedeki anahtarlar iner', async () => {
    const srv = ciz(
      sunucu((url) => (url.pathname === '/api/export/quotes.xlsx' ? { status: 200, body: {}, headers: { 'content-type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' } } : undefined)),
      <ListelerPaneli tur="teklif" />,
    )
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Excel: Kurgu teklif listesi listesi' }))
    await waitFor(() => expect(srv.calls.some((c) => c.path === '/api/export/quotes.xlsx')).toBe(true))
    const cagri = srv.calls.find((c) => c.path === '/api/export/quotes.xlsx')
    expect(new URLSearchParams(cagri?.search).getAll('keys')).toEqual([K1, K2])
  })

  it('kayıt çıkar: grup anahtarıyla POST /cikar {anahtarlar}', async () => {
    const srv = ciz(
      sunucu((url, init) => (url.pathname === '/api/listeler/31/cikar' && init.method === 'POST' ? { status: 200, body: { ...LISTE, cikarilan: 1, cikarilamayan: 0, kayit: 1 } } : undefined)),
      <ListelerPaneli tur="teklif" />,
    )
    const user = userEvent.setup()
    await user.click(await screen.findByTestId('liste-cikar-31'))
    const pencere = await screen.findByRole('dialog', { name: 'Listeden kayıt çıkar' })
    await user.click(await within(pencere).findByRole('checkbox', { name: /KTLP-2/ }))
    await user.click(within(pencere).getByTestId('liste-cikar-onay'))
    await waitFor(() => expect(srv.calls.some((c) => c.method === 'POST' && c.path === '/api/listeler/31/cikar')).toBe(true))
    expect(srv.calls.find((c) => c.path === '/api/listeler/31/cikar')?.body).toEqual({ anahtarlar: [K2] })
  })

  it('boş durum metni teklife özgü', async () => {
    ciz((url, init) => (url.pathname === '/api/listeler/' && init.method === 'GET' ? { status: 200, body: { data: [], basis: {} } } : undefined), <ListelerPaneli tur="teklif" />)
    expect(await screen.findByText(/Teklif grubu seçip seçim çubuğunda “Seçimi kaydet” deyin/)).toBeInTheDocument()
  })
})
