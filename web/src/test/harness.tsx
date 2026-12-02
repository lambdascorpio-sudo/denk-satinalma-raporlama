import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router'
import { QueryClientProvider } from '@tanstack/react-query'
import { vi } from 'vitest'
import { App } from '../App'
import { createQueryClient } from '../api/query'

export type Handler = (url: URL, init: RequestInit) => { status: number; body?: unknown; headers?: Record<string, string> } | undefined

/** Sahte sunucu: çağrılan her isteği kaydeder; eşleşmeyen istek 404 döner. */
export function mockServer(handler: Handler) {
  const calls: { method: string; path: string; search: string; body: unknown }[] = []
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), 'http://localhost')
    const method = (init.method ?? 'GET').toUpperCase()
    const body = typeof init.body === 'string' ? JSON.parse(init.body) : undefined
    calls.push({ method, path: url.pathname, search: url.search, body })
    expect(init.credentials).toBe('include')
    const res = handler(url, { ...init, method }) ?? { status: 404, body: { detail: 'Yok' } }
    return new Response(res.body === undefined ? null : JSON.stringify(res.body), {
      status: res.status,
      headers: { 'content-type': 'application/json', ...(res.headers ?? {}) },
    })
  })
  vi.stubGlobal('fetch', fetchMock)
  return { calls, fetchMock }
}

function LocationProbe() {
  const loc = useLocation()
  return <output data-testid="location">{loc.pathname + loc.search}</output>
}

export function renderApp(initialPath = '/ozet') {
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialPath]}>
        <App />
        <LocationProbe />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

export const ADMIN = { id: 1, username: 'admin', role: 'admin', must_change_password: false }
export const KPIS = {
  order_count: 12,
  supplier_count: 3,
  total_spend: 1500.5,
  otif_pct: null,
  hhi: 42.1,
  basis: { order_count: 12, item_count: 30, avg_lead_time: { n: 0, missing_stock_date: 30 } },
}
export const COMPANIES = [
  { id: 3, name: 'Üç A.Ş.', code: 'UC' },
  { id: 5, name: 'Beş Ltd.', code: 'BS' },
]

/** Oturumu açık admin için sık kullanılan uçlar. */
export const happyHandler: Handler = (url) => {
  switch (url.pathname) {
    case '/api/auth/me':
      return { status: 200, body: ADMIN }
    case '/api/analytics/kpis':
      return { status: 200, body: KPIS }
    case '/api/analytics/companies':
      return { status: 200, body: COMPANIES }
    case '/api/orders/123':
      return { status: 200, body: { order: { id: 123, supplier_id: 45, supplier_name: 'Tedarikçi <b>X</b>' }, items: [] } }
    case '/api/suppliers/45':
      return { status: 200, body: { supplier: { id: 45, name: 'Tedarikçi <b>X</b>' }, company_breakdown: [], top_products: [], monthly_trend: [] } }
  }
  return undefined
}

/**
 * mesaj18 (i) bilgi seviyesi: öğe içindeki her (i)'yi açar, panellerin metnini birleştirir, sonra kapatır.
 * Dayanak/neden artık varsayılan görünümde değil — testler kapsamı küçültmeden metni (i) içinden doğrular.
 */
export function bilgiMetni(el: Element): string {
  const out: string[] = []
  el.querySelectorAll<HTMLButtonElement>('.dui-bilgi__btn').forEach((b) => {
    if (b.getAttribute('aria-expanded') !== 'true') fireEvent.click(b)
    const id = b.getAttribute('aria-controls')
    const p = id ? document.getElementById(id) : null
    if (p) out.push(p.textContent ?? '')
    fireEvent.keyDown(document, { key: 'Escape' })
  })
  return out.join(' ')
}

/**
 * Tur 25A (Mesaj 19): eşleme ızgarada yapılır; üç bölgeli alan odaklı pano varsayılan olarak kapalıdır. Panoyu sınayan
 * testler onu bununla açar (pano AYNI durumu düzenler; kapsam aynen).
 */
export async function alanOdakliPano(user: { click: (el: Element) => Promise<void> }) {
  await user.click(await screen.findByRole('button', { name: 'Alan odaklı pano' }))
  await screen.findByTestId('pano-bolgeler')
}

/**
 * Tur 56: masaüstünde Excel ayrı düğme değil — "⋯" menüsünün ilk öğesi. Öğe görünmüyorsa (`kap` içindeki) kapalı "⋯"
 * menülerini sırayla açar, aranan öğeyi döndürür; davranış testi aynı öğeyi tıklar / adresini, kilidini okur.
 */
function menudenSec(bul: () => HTMLElement | null, kap: ParentNode = document): HTMLElement | null {
  const var_ = bul()
  if (var_) return var_
  for (const t of [...kap.querySelectorAll<HTMLElement>('.dui-vmenu__trigger[aria-expanded="false"]')]) {
    fireEvent.click(t)
    const o = bul()
    if (o) return o
    fireEvent.click(t)
  }
  return null
}

/** `testId`'li "⋯" öğesi (bulunamazsa getByTestId hatası). */
export function menudenAl(testId: string): HTMLElement {
  return menudenSec(() => screen.queryByTestId(testId)) ?? screen.getByTestId(testId)
}

/** Sayfanın (ya da `kap`ın) Excel öğesi — gelen raporda çubukta düğme (Tur 84), diğer sayfalarda "⋯" menüsünde. */
export function excelOgesi(kap: HTMLElement | Document = document): HTMLElement {
  const cubukta = kap.querySelector<HTMLElement>('[data-testid="rapor-eylem-cubugu"] button[data-eylem="excel"]')
  if (cubukta) return cubukta
  const o = menudenSec(() => kap.querySelector<HTMLElement>('[role="menuitem"][data-eylem="excel"]'), kap)
  if (!o) throw new Error('Excel öğesi "⋯" menüsünde bulunamadı')
  return o
}

/** Tur 56 EK-2: tablo hücresinin (başlık dahil) hizası türünün kuralına uymuyorsa — metin sol · sayı/tutar sağ · kısa sabit orta */
export function hizaUyumsuzlari(kok: ParentNode = document): string[] {
  const BEKLENEN: Record<string, 'sol' | 'sag' | 'orta'> = { metin: 'sol', not: 'sol', sayi: 'sag', tutar: 'sag', kod: 'orta', tarih: 'orta', durum: 'orta', evet_hayir: 'orta' }
  return [...kok.querySelectorAll<HTMLElement>('.dui-table__cell[class*="dui-tur-"]')].flatMap((c) => {
    const tur = /dui-tur-([a-z_]+)/.exec(c.className)?.[1] ?? ''
    const sag = c.classList.contains('dui-table__cell--end')
    const orta = c.classList.contains('dui-table__cell--orta')
    const gercek = sag && !orta ? 'sag' : orta && !sag ? 'orta' : !sag && !orta ? 'sol' : 'çift'
    const bas = c.closest('.dui-table__row--head') ? 'başlık' : 'hücre'
    // Tur 71 (`uzunDegerSola`): uzun değer taşıyan durum sütunu veriden sola yaslanır; başlık ve hücre birlikte `dui-hiza-sol` taşır
    const beklenen = tur === 'durum' && c.classList.contains('dui-hiza-sol') ? 'sol' : BEKLENEN[tur]
    return beklenen === gercek ? [] : [`${bas} "${(c.textContent ?? '').trim().slice(0, 30)}" tür ${tur}: ${gercek} (beklenen ${beklenen ?? '?'})`]
  })
}
