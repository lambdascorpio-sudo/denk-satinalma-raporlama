// Tur 39 U2 — Ürünler tarih aralığı (adreste bas/bit, yıl yerine) + Rapor oluşturucu "Tarih aralığı". Uydurma fixture.
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { aralikMetni, aralikOku } from '../pages/urunler/TarihAraligi'
import { urunKartlari, type UrunFiyatOzeti } from '../pages/UrunlerPage'
import { BOS_TANIM, tanimJson, tanimOku } from '../pages/raporlar/veri'
import { hazirAralikBildir, sayfaKapsamiOf } from '../drawer/cekmeceYoneticisi'

const loc = () => screen.getByTestId('location').textContent ?? ''

describe('aralikOku / aralikMetni', () => {
  it('yalnız iki geçerli ISO uç ve bas ≤ bit aralık olur; metin GG.AA.YYYY', () => {
    expect(aralikOku('2025-01-01', '2025-02-28')).toEqual({ bas: '2025-01-01', bit: '2025-02-28' })
    expect(aralikOku('2025-01-01', null)).toBeNull()
    expect(aralikOku('2025-03-01', '2025-01-01')).toBeNull()
    expect(aralikOku('2025-02-30', '2025-03-01')).toBeNull()
    expect(aralikOku('01.01.2025', '2025-03-01')).toBeNull()
    expect(aralikMetni({ bas: '2025-01-01', bit: '2025-02-28' })).toBe('01.01.2025–28.02.2025')
  })
})

describe('urunKartlari — aralıkta fiyat kartları', () => {
  const fiyat: UrunFiyatOzeti = {
    pahaliKalem: 4, karsilastirilan: 10, pahaliEtkiTry: 100, supheKalem: 2, supheKurali: null,
    endeksPct: 5, endeksUrun: 3, endeksDegerler: [1, 2], endeksKurali: null, donem: null,
  }
  it('Tur 40 R2: aralık seçiliyken fiyat kartları aralıktan hesaplanan değeri gösterir ("hesaplanmaz" yok)', () => {
    const k = urunKartlari({ b: null, total: 3, aSinifi: 1, fiyat, loading: false, fiyatLoading: false, aralikta: true })
    const deger = (id: string) => (k.find((x) => x.id === id) as { value?: string | null; context?: string })
    expect(deger('son-alim-pahali').value).toBe('4')
    expect(deger('son-alim-pahali').context).toMatch(/önceki alım aralık içinde/)
    expect(deger('supheli').value).toBe('2')
    expect(deger('enflasyon').value).not.toBeNull()
    for (const id of ['son-alim-pahali', 'supheli', 'enflasyon']) expect(deger(id).context ?? '').not.toMatch(/hesaplanmaz/)
    const yil = urunKartlari({ b: null, total: 3, aSinifi: 1, fiyat, loading: false, fiyatLoading: false })
    expect((yil.find((x) => x.id === 'son-alim-pahali') as { value?: string | null }).value).toBe('4')
  })
})

describe('Rapor tanımı — donem', () => {
  it('aralık varsa donem gider ve yıl gönderilmez; yoksa eski biçim (donem anahtarı yok)', () => {
    const sz = { firma: 3, yil: 2025, f: [] }
    const ile = JSON.parse(tanimJson({ ...BOS_TANIM, donem: { bas: '2025-01-01', bit: '2025-03-31' } }, sz))
    expect(ile.donem).toEqual({ bas: '2025-01-01', bit: '2025-03-31' })
    expect(ile.suzgec).toEqual({ firma: 3, yil: null, f: [] })
    const eski = JSON.parse(tanimJson(BOS_TANIM, sz))
    expect('donem' in eski).toBe(false)
    expect(eski.suzgec.yil).toBe(2025)
  })
  it('kayıtlı tanımdan donem okunur; yoksa null', () => {
    expect(tanimOku({ taban: 'firma', donem: { bas: '2025-01-01', bit: '2025-03-31' } })?.donem).toEqual({ bas: '2025-01-01', bit: '2025-03-31' })
    expect(tanimOku({ taban: 'firma' })?.donem).toBeNull()
  })
})

const URUN_SAYFASI = { total: 1, data: [{ product_id: 4, code: 'U-4', name: 'Uyd Vida', total_spend: 40, currency: 'TL' }], counts: {}, basis: null }

function urunHandler(): Handler {
  return (url) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: ADMIN }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === '/api/products/') return { status: 200, body: URUN_SAYFASI }
    if (p === '/api/views') return { status: 200, body: [] }
    return { status: 200, body: {} }
  }
}

describe('Ürünler ekranı — tarih aralığı', () => {
  it('adresteki aralık listeye ve fiyat ucuna gider (Tur 40 R2), "Dönem" yıl yerine yazılır', async () => {
    const { calls } = mockServer(urunHandler())
    renderApp('/urunler?yil=2024&bas=2025-01-01&bit=2025-02-28')
    await waitFor(() => {
      const l = calls.filter((c) => c.path === '/api/products/')
      expect(l.length).toBeGreaterThan(0)
      const q = new URLSearchParams(l.at(-1)!.search)
      expect([q.get('bas'), q.get('bit')]).toEqual(['2025-01-01', '2025-02-28'])
    })
    expect(await screen.findByTestId('urun-donem-etiket')).toHaveTextContent('Dönem: 01.01.2025–28.02.2025')
    await waitFor(() => expect(document.body.textContent).toContain('01.01.2025–28.02.2025 (2024 yılı yerine)'))
    // Tur 40 R2: fiyat kartlarının kaynağı aralıkla çağrılır (eskiden hiç çağrılmıyordu)
    await waitFor(() => {
      const f = calls.filter((c) => c.path === '/api/analiz/fiyat')
      expect(f.length).toBeGreaterThan(0)
      const q = new URLSearchParams(f.at(-1)!.search)
      expect([q.get('bas'), q.get('bit')]).toEqual(['2025-01-01', '2025-02-28'])
    })
  })

  it('Tur 40 R2: aralık yokken fiyat ucu birebir eski sorgu (bas/bit yok)', async () => {
    const { calls } = mockServer(urunHandler())
    renderApp('/urunler?yil=2024')
    await waitFor(() => expect(calls.some((c) => c.path === '/api/analiz/fiyat')).toBe(true))
    const q = new URLSearchParams(calls.filter((c) => c.path === '/api/analiz/fiyat').at(-1)!.search)
    expect(q.get('year')).toBe('2024')
    expect(q.has('bas') || q.has('bit')).toBe(false)
  })

  it('yarım/ters aralık yok sayılır: istek aralıksız, ekran dönem iddia etmez', async () => {
    const { calls } = mockServer(urunHandler())
    renderApp('/urunler?bas=2025-03-01&bit=2025-01-01')
    await waitFor(() => expect(calls.some((c) => c.path === '/api/products/')).toBe(true))
    const q = new URLSearchParams(calls.filter((c) => c.path === '/api/products/').at(-1)!.search)
    expect(q.get('bas')).toBeNull()
    expect(await screen.findByTestId('urun-donem-etiket')).toHaveTextContent('Tarih aralığı')
  })

  it('seçici: iki uç girilip Uygula → adres bas/bit; Aralığı kaldır → silinir', async () => {
    mockServer(urunHandler())
    renderApp('/urunler')
    fireEvent.click(await screen.findByRole('button', { name: 'Tarih aralığı seç' }))
    const kutu = await screen.findByTestId('urun-donem')
    const uygula = within(kutu).getByTestId('urun-donem-uygula')
    fireEvent.change(within(kutu).getByLabelText('Başlangıç tarihi'), { target: { value: '2025-01-01' } })
    expect(uygula).toBeDisabled()
    fireEvent.change(within(kutu).getByLabelText('Bitiş tarihi'), { target: { value: '2025-03-31' } })
    fireEvent.click(uygula)
    await waitFor(() => expect(loc()).toMatch(/bas=2025-01-01&bit=2025-03-31/))
    // uygulanınca kutu kapanır (taslak adresten yeniden kurulur); yeniden açılınca kaldırılabilir
    fireEvent.click(await screen.findByRole('button', { name: 'Tarih aralığı: 01.01.2025–31.03.2025' }))
    fireEvent.click(within(await screen.findByTestId('urun-donem')).getByTestId('urun-donem-temizle'))
    await waitFor(() => expect(loc()).not.toMatch(/bas=/))
  })
})

// ─── Tur 40 R2: ürün çekmecesi Ürünler'in tarih aralığını taşır ────────────────────────────────────────────────────
function cekmeceHandler(): Handler {
  const ic = urunHandler()
  return (url, init) => {
    if (url.pathname === '/api/analytics/product/4')
      return { status: 200, body: { product: { id: 4, code: 'U-4', name: 'Uyd Vida' }, abc_class: 'A', spend_by_year: [{ year: '2025', total_spend: 40, order_count: 1 }], supplier_comparison: [], recent_orders: [], basis: {} } }
    if (url.pathname === '/api/analytics/product/4/siparisler') return { status: 200, body: { data: [], total: 0 } }
    return ic(url, init)
  }
}
const urunDetayCagrilari = (calls: { path: string; search: string }[]) => calls.filter((c) => c.path === '/api/analytics/product/4').map((c) => new URLSearchParams(c.search))

describe('Ürün çekmecesi — Ürünler tarih aralığı (Tur 40 R2)', () => {
  it('Ürünler’de aralık seçiliyken satıra tıklanınca çekmece aynı bas/bit ile hesaplar, "Dönem: …" yazar', async () => {
    const { calls } = mockServer(cekmeceHandler())
    renderApp('/urunler?yil=2024&bas=2025-01-01&bit=2025-02-28')
    fireEvent.click(await screen.findByText('Uyd Vida'))
    const dlg = await screen.findByRole('dialog', { name: /Uyd Vida/ })
    await waitFor(() => {
      const q = urunDetayCagrilari(calls).at(-1)
      expect(q && [q.get('bas'), q.get('bit')]).toEqual(['2025-01-01', '2025-02-28'])
      expect(q!.has('year')).toBe(false)                      // aralık yıl yerine geçer (satırla aynı küme)
    })
    expect(within(dlg).getByTestId('cekmece-kapsam')).toHaveTextContent('Dönem: 01.01.2025–28.02.2025')
    expect(within(dlg).getByTestId('cekmece-kapsam-tum-donem')).toHaveTextContent('içgörüler')
    expect(within(dlg).queryByTestId('cekmece-kapsam-farkli')).toBeNull()   // sayfa ile aynı kapsam: "Sayfaya uy" yok
  })

  it('derin bağlantı (Ürünler + aralık) da aralığı alır', async () => {
    const { calls } = mockServer(cekmeceHandler())
    renderApp('/urunler?bas=2025-01-01&bit=2025-02-28&cekmece=urun:4')
    const dlg = await screen.findByRole('dialog', { name: /Uyd Vida/ })
    await waitFor(() => expect(urunDetayCagrilari(calls).at(-1)?.get('bas')).toBe('2025-01-01'))
    expect(within(dlg).getByTestId('cekmece-kapsam')).toHaveTextContent('Dönem: 01.01.2025–28.02.2025')
  })

  it('Ürünler dışından açılan ürün çekmecesi eski davranış: bas/bit gitmez, yıl gider', async () => {
    const { calls } = mockServer(cekmeceHandler())
    renderApp('/siparisler?yil=2024&bas=2025-01-01&bit=2025-02-28&cekmece=urun:4')
    const dlg = await screen.findByRole('dialog', { name: /Uyd Vida/ })
    await waitFor(() => expect(urunDetayCagrilari(calls).length).toBeGreaterThan(0))
    for (const q of urunDetayCagrilari(calls)) expect(q.has('bas') || q.has('bit')).toBe(false)
    expect(urunDetayCagrilari(calls).at(-1)!.get('year')).toBe('2024')
    expect(within(dlg).getByTestId('cekmece-kapsam')).toHaveTextContent('2024 · Tüm firmalar')
  })
})

// ═══ F40 — çekmece kapsamı: aralık yalnız ürün çekmecesine; aralıklı hazır raporda da (satır = çekmece) ═══
const hazirUrun = (id: string, aralik: boolean) => ({
  id, konu: 'urun', soru: `Soru ${id}`, aciklama: '', cevap: '', aralik,
  sayilar: [],
  tablo: {
    sutunlar: [{ anahtar: 'urun', baslik: 'Ürün', tur: 'text' }],
    satirlar: [{ urun: 'Uyd Vida', kayit: { tur: 'urun', id: 4 } }],
    kayit_sutun: 'urun', toplam: null, satir_sayisi: 1, kesildi: false,
  },
  grafik: null,
  dayanak: { kayit: 1, kur_yok: 0, veri_yok: [], kapsam_notu: null, notlar: [], uygulanmayan_suzgecler: [] },
  kapsam: { yil: null, firma: null, f: [] }, motor_tanimi: null, kilit: null,
})
function hazirHandler(): Handler {
  const ic = cekmeceHandler()
  return (url, init) => {
    const m = /^\/api\/raporlar\/hazir\/(urun-aralik|fiyat-artis)$/.exec(url.pathname)
    if (m) return { status: 200, body: hazirUrun(m[1] ?? '', m[1] === 'urun-aralik') }
    return ic(url, init)
  }
}

describe('F40 — çekmece kapsamı ve tarih aralığı', () => {
  it('Ürünler’de aralık seçiliyken tedarikçi/sipariş çekmecesine aralık SIZMAZ (yalnız ürün çekmecesi alır)', () => {
    const sp = new URLSearchParams('bas=2025-01-01&bit=2025-02-28')
    expect(sayfaKapsamiOf('tedarikci', '/urunler', sp, 2024, 1)).toEqual({ yil: 2024, firma: 1 })
    expect(sayfaKapsamiOf('siparis', '/urunler', sp, 2024, 1)).toEqual({ yil: 2024, firma: 1 })
    expect(sayfaKapsamiOf('kalem', '/urunler', sp, null, null)).toEqual({ yil: null, firma: null })
    expect(sayfaKapsamiOf('urun', '/urunler', sp, 2024, 1)).toMatchObject({ yil: null, firma: 1, aralik: { bas: '2025-01-01', bit: '2025-02-28' } })
  })

  it('hazır rapor: aralığı uygulayan raporda aralık ürün çekmecesine gider; uygulamayanda gitmez', () => {
    const sp = new URLSearchParams('bas=2025-01-01&bit=2025-02-28')
    expect(sayfaKapsamiOf('urun', '/raporlar/hazir/x-bilinmeyen', sp, 2024, null)).toEqual({ yil: 2024, firma: null })
    hazirAralikBildir('x-aralikli', true)
    hazirAralikBildir('x-araliksiz', false)
    expect(sayfaKapsamiOf('urun', '/raporlar/hazir/x-aralikli', sp, 2024, null)).toMatchObject({ yil: null, aralik: { bas: '2025-01-01' } })
    expect(sayfaKapsamiOf('tedarikci', '/raporlar/hazir/x-aralikli', sp, 2024, null)).toEqual({ yil: 2024, firma: null })
    expect(sayfaKapsamiOf('urun', '/raporlar/hazir/x-araliksiz', sp, 2024, null)).toEqual({ yil: 2024, firma: null })
  })

  it('aralıklı hazır rapor satırından açılan ürün çekmecesi aynı bas/bit ile hesaplar (satır = çekmece)', async () => {
    const { calls } = mockServer(hazirHandler())
    renderApp('/raporlar/hazir/urun-aralik?yil=2024&bas=2025-01-01&bit=2025-02-28')
    fireEvent.click(await screen.findByText('Uyd Vida'))
    const dlg = await screen.findByRole('dialog', { name: /Uyd Vida/ })
    await waitFor(() => {
      const q = urunDetayCagrilari(calls).at(-1)
      expect(q && [q.get('bas'), q.get('bit'), q.has('year')]).toEqual(['2025-01-01', '2025-02-28', false])
    })
    expect(within(dlg).getByTestId('cekmece-kapsam')).toHaveTextContent('Dönem: 01.01.2025–28.02.2025')
  })

  it('aralığı uygulamayan hazır raporda adresteki bas/bit çekmeceye gitmez (tablo da aralıksız)', async () => {
    const { calls } = mockServer(hazirHandler())
    renderApp('/raporlar/hazir/fiyat-artis?yil=2024&bas=2025-01-01&bit=2025-02-28')
    fireEvent.click(await screen.findByText('Uyd Vida'))
    await screen.findByRole('dialog', { name: /Uyd Vida/ })
    await waitFor(() => expect(urunDetayCagrilari(calls).length).toBeGreaterThan(0))
    for (const q of urunDetayCagrilari(calls)) expect(q.has('bas') || q.has('bit')).toBe(false)
    expect(urunDetayCagrilari(calls).at(-1)!.get('year')).toBe('2024')
  })
})
