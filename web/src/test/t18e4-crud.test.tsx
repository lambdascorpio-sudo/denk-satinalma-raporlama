/**
 * Tur 18E4 — CRUD boşlukları (uydurma fixture): kayıtlı liste yeniden adlandır + kayıt çıkar · kategori oluştur/sil
 * (onay metninde sayılar, "geri alınamaz") · seçimden kategori ata · "Seçimi kaydet" seçim çubuğu eylemi (teklifte kapalı
 * ve nedenli) · kayıtlı eşleme silme onayı.
 */
import { render, renderHook, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { describe, expect, it } from 'vitest'
import { SelectionBar } from '../ui'
import { createQueryClient } from '../api/query'
import { ListelerPaneli } from '../pages/secim/Listeler'
import { useSeciminKaydetEylemi } from '../pages/secim/SecimParcalari'
import { KategoriAta, KategorilerBolumu, silmeOnayMetni, type KatDugum } from '../pages/ayarlar/Kategoriler'
import { mockServer, type Handler } from './harness'

function Sar({ children }: { children: ReactNode }) {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return (
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/']}>{children}</MemoryRouter>
    </QueryClientProvider>
  )
}

function ciz(handler: Handler, ui: ReactNode) {
  const srv = mockServer(handler)
  render(<Sar>{ui}</Sar>)
  return srv
}

// ── Kayıtlı liste ───────────────────────────────────────────────────────────────────────────────────────────────

const LISTE = { id: 21, ad: 'Kurgu liste', tur: 'urun', olusturma: '2026-09-28 10:00:00', kayit: 3, silinen: 0, sahip: 'x' }

describe('Kayıtlı liste: yeniden adlandır + kayıt çıkar', () => {
  it('ad yerinde düzenlenir → PUT {ad}', async () => {
    let ad = LISTE.ad
    const srv = ciz((url, init) => {
      if (url.pathname === '/api/listeler/' && init.method === 'GET') return { status: 200, body: { data: [{ ...LISTE, ad }], basis: {} } }
      if (url.pathname === '/api/listeler/21' && init.method === 'PUT') {
        ad = (JSON.parse(String(init.body)) as { ad: string }).ad
        return { status: 200, body: { ...LISTE, ad } }
      }
      return undefined
    }, <ListelerPaneli tur="urun" />)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Kurgu liste' }))
    const kutu = screen.getByRole('textbox', { name: 'Kurgu liste listesinin yeni adı' })
    await user.clear(kutu)
    await user.type(kutu, 'Yeni ad{Enter}')
    await waitFor(() => expect(srv.calls.some((c) => c.method === 'PUT' && c.path === '/api/listeler/21')).toBe(true))
    expect(srv.calls.find((c) => c.method === 'PUT')?.body).toEqual({ ad: 'Yeni ad' })
    expect(await screen.findByTestId('liste-21')).toHaveTextContent('Yeni ad')
  })

  it('kayıt çıkar: pencere kayıtları listeler, seçilen POST /cikar ile gider; metin geri alınamaz der', async () => {
    const srv = ciz((url, init) => {
      if (url.pathname === '/api/listeler/' && init.method === 'GET') return { status: 200, body: { data: [LISTE], basis: {} } }
      if (url.pathname === '/api/listeler/21' && init.method === 'GET')
        return {
          status: 200,
          body: { ...LISTE, kayit_ids: [1, 2, 3], kayitlar: [{ id: 1, ad: 'Kurgu A', alt: 'K-1' }, { id: 2, ad: 'Kurgu B', alt: null }, { id: 3, ad: 'Kurgu C', alt: null }] },
        }
      if (url.pathname === '/api/listeler/21/cikar' && init.method === 'POST') return { status: 200, body: { ...LISTE, cikarilan: 1, cikarilamayan: 0, kayit: 2 } }
      return undefined
    }, <ListelerPaneli tur="urun" />)
    const user = userEvent.setup()
    await user.click(await screen.findByTestId('liste-cikar-21'))
    const pencere = await screen.findByRole('dialog', { name: 'Listeden kayıt çıkar' })
    expect(pencere).toHaveTextContent('Bu işlem geri alınamaz')
    expect(within(pencere).getByTestId('liste-cikar-onay')).toBeDisabled()
    await user.click(await within(pencere).findByRole('checkbox', { name: /Kurgu B/ }))
    expect(within(pencere).getByTestId('liste-cikar-onay')).toHaveTextContent('1 kaydı çıkar')
    await user.click(within(pencere).getByTestId('liste-cikar-onay'))
    await waitFor(() => expect(srv.calls.some((c) => c.method === 'POST' && c.path === '/api/listeler/21/cikar')).toBe(true))
    expect(srv.calls.find((c) => c.path === '/api/listeler/21/cikar')?.body).toEqual({ kayit_ids: [2] })
  })

  it('liste silme onayı geri alınamaz der', async () => {
    ciz((url, init) => (url.pathname === '/api/listeler/' && init.method === 'GET' ? { status: 200, body: { data: [LISTE], basis: {} } } : undefined), <ListelerPaneli tur="urun" />)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Kurgu liste listesini sil' }))
    expect(await screen.findByRole('dialog', { name: 'Liste silinsin mi?' })).toHaveTextContent('geri alınamaz')
  })
})

// ── Kategoriler ─────────────────────────────────────────────────────────────────────────────────────────────────

const AGAC = {
  tree: [
    {
      id: 1, name: 'Kurgu Kök', parent_id: null, kind: 'dis', name_source: 'elle', products: 0, total_products: 5, total_spend: 100, total_spend_pct: 50,
      children: [
        {
          id: 2, name: 'Kurgu Ara', parent_id: 1, kind: 'kod-oneki', name_source: 'kod', products: 3, total_products: 5, total_spend: 100, total_spend_pct: 50,
          children: [{ id: 3, name: 'Kurgu Yaprak', parent_id: 2, kind: 'dis', name_source: 'dis', products: 2, total_products: 2, total_spend: 20, total_spend_pct: 10, children: [] }],
        },
      ],
    },
  ],
  uncategorized: { products: 4, spend: 10, spend_pct: 5 },
  total_spend: 200, products: 9, manual_assignments: 0, pending_changes: 0, keywords_warning: null, basis: {},
}

const dugum = (o: Partial<KatDugum>): KatDugum => ({ id: 9, name: 'N', kind: 'dis', nameSource: 'dis', products: null, spend: null, pct: null, children: [], ...o })

describe('Kategori silme onay metni', () => {
  it('doğrudan ürün sayısı, alt kategori taşınması ve kural uyarısı', () => {
    const m = silmeOnayMetni(dugum({ direct: 3, kind: 'kod-oneki', children: [dugum({ id: 10 })] }), 'Üst')
    expect(m.urun).toBe('3 ürün kategorisiz’e düşer (elle atanmışların kilidi de kalkar).')
    expect(m.alt).toBe('1 alt kategori “Üst” altına taşınır; onların ürünleri yerinde kalır.')
    expect(m.kural).toMatch(/yeniden oluşabilir/)
    const bos = silmeOnayMetni(dugum({ direct: 0 }), null)
    expect(bos.urun).toBe('Bu kategoride doğrudan ürün yok.')
    expect(bos.alt).toBeNull()
    expect(bos.kural).toBeNull()
    expect(silmeOnayMetni(dugum({ direct: null }), null).urun).toMatch(/alınamadı/)
  })
})

describe('Kategoriler ekranı: oluştur / sil', () => {
  it('sil: onayda sayılar + geri alınamaz; onaylayınca DELETE', async () => {
    const srv = ciz((url, init) => {
      if (url.pathname === '/api/categories/' && init.method === 'GET') return { status: 200, body: AGAC }
      if (url.pathname === '/api/categories/2' && init.method === 'DELETE') return { status: 200, body: { ok: true, kategorisiz_kalan_urun: 3 } }
      return undefined
    }, <KategorilerBolumu />)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Kurgu Kök alt kategorilerini göster' }))
    await user.click(screen.getByRole('button', { name: 'Kurgu Ara kategorisini sil' }))
    const pencere = await screen.findByRole('dialog', { name: 'Kategori silinsin mi?' })
    expect(pencere).toHaveTextContent('3 ürün kategorisiz’e düşer')
    expect(pencere).toHaveTextContent('1 alt kategori “Kurgu Kök” altına taşınır')
    expect(pencere).toHaveTextContent('yeniden oluşabilir')
    expect(pencere).toHaveTextContent('Bu işlem geri alınamaz')
    await user.click(within(pencere).getByTestId('kategori-sil-onay'))
    await waitFor(() => expect(srv.calls.some((c) => c.method === 'DELETE' && c.path === '/api/categories/2')).toBe(true))
    expect(await screen.findByText(/“Kurgu Ara” silindi: 3 ürün kategorisiz’e düştü/)).toBeInTheDocument()
  })

  it('yeni kategori: ad + üst kategori → POST', async () => {
    const srv = ciz((url, init) => {
      if (url.pathname === '/api/categories/' && init.method === 'GET') return { status: 200, body: AGAC }
      if (url.pathname === '/api/categories/' && init.method === 'POST') return { status: 200, body: { ok: true, id: 40 } }
      return undefined
    }, <KategorilerBolumu />)
    const user = userEvent.setup()
    await user.click(await screen.findByTestId('kategori-yeni'))
    const pencere = await screen.findByRole('dialog', { name: 'Yeni kategori' })
    expect(within(pencere).getByTestId('kategori-olustur')).toBeDisabled()
    await user.type(within(pencere).getByTestId('kategori-adi'), '  Kurgu Yeni ')
    await user.selectOptions(within(pencere).getByRole('combobox', { name: 'Üst kategori' }), '2')
    await user.click(within(pencere).getByTestId('kategori-olustur'))
    await waitFor(() => expect(srv.calls.some((c) => c.method === 'POST' && c.path === '/api/categories/')).toBe(true))
    expect(srv.calls.find((c) => c.method === 'POST')?.body).toEqual({ name: 'Kurgu Yeni', parent_id: 2 })
  })

  it('KategoriAta: seçilen kategori → PUT /products; sonuç sayısı', async () => {
    const srv = ciz((url, init) => {
      if (url.pathname === '/api/categories/' && init.method === 'GET') return { status: 200, body: AGAC }
      if (url.pathname === '/api/categories/products' && init.method === 'PUT') return { status: 200, body: { ok: true, category_id: 3, atanan: 2, bulunamayan: 0 } }
      return undefined
    }, <KategoriAta open ids={['5', '6']} onClose={() => undefined} />)
    const user = userEvent.setup()
    const pencere = await screen.findByRole('dialog', { name: 'Kategori ata' })
    expect(within(pencere).getByTestId('kategori-ata-onay')).toBeDisabled()
    await user.selectOptions(await within(pencere).findByTestId('kategori-ata-secim'), '3')
    await user.click(within(pencere).getByTestId('kategori-ata-onay'))
    await waitFor(() => expect(srv.calls.some((c) => c.method === 'PUT' && c.path === '/api/categories/products')).toBe(true))
    expect(srv.calls.find((c) => c.method === 'PUT')?.body).toEqual({ product_ids: [5, 6], category_id: 3 })
    expect(await within(pencere).findByText('2 ürün atandı.')).toBeInTheDocument()
  })
})

// ── Seçimi kaydet (seçim çubuğu) ────────────────────────────────────────────────────────────────────────────────

function KaydetCubugu({ tur, ids }: { tur: 'urun' | 'teklif'; ids: string[] }) {
  const k = useSeciminKaydetEylemi(tur, ids)
  return (
    <>
      <SelectionBar count={ids.length} actions={[k.eylem]} onClear={() => undefined} />
      {k.diyalog}
    </>
  )
}

describe('"Seçimi kaydet" seçim çubuğu eylemi', () => {
  // Tur 19B: teklifte artık AÇIK (kayıtlı liste grup anahtarını metin olarak tutar) — ayrıntı t19b-teklif-liste.test.tsx
  it('teklifte açık (Tur 19B; 18E4 kapalıydı)', () => {
    const { result } = renderHook(() => useSeciminKaydetEylemi('teklif', ['1_a_2']), { wrapper: Sar })
    expect(result.current.eylem.enabled).toBe(true)
    expect(result.current.eylem.reason).toBeUndefined()
    expect(result.current.diyalog).not.toBeNull()
  })

  it('ürün seçimi: çubuktan diyalog açılır, POST /api/listeler/ gider, kaydedildi bildirimi', async () => {
    const srv = ciz((url, init) => (url.pathname === '/api/listeler/' && init.method === 'POST' ? { status: 200, body: { id: 5, kayit: 2, eklenemeyen: 0 } } : undefined), <KaydetCubugu tur="urun" ids={['1', '2']} />)
    const user = userEvent.setup()
    await user.click(screen.getByTestId('secim-kaydet'))
    await user.type(await screen.findByTestId('liste-adi'), 'Kurgu seçim')
    await user.click(screen.getByTestId('liste-kaydet'))
    await waitFor(() => expect(srv.calls.some((c) => c.method === 'POST' && c.path === '/api/listeler/')).toBe(true))
    expect(srv.calls.find((c) => c.method === 'POST')?.body).toEqual({ ad: 'Kurgu seçim', tur: 'urun', kayit_ids: [1, 2] })
    expect(await screen.findByText('“Kurgu seçim” kaydedildi')).toBeInTheDocument()
  })
})
