/**
 * Tur 14G (Mesaj 13): güven seviyeli pano (kesin / öneri / aday yok + kanıt) · toplu onay · aday seç · reddedilen öneri
 * uygulamaya gider (K8) · güvenlik kapısı gerekçesi (K9) · çoklu dosyada biri açılamazsa diğeri sürer · Öğrenilen başlıklar.
 * Veriler uydurmadır.
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler, alanOdakliPano } from './harness'
import { reddedilenler, tanimaOnerileri, parseTanima } from '../pages/iceriAktar/akilli'

const TYPES = {
  orders: {
    label: 'Siparişler',
    fields: {
      order_no: { label: 'Sipariş No', required: true },
      supplier_name: { label: 'Tedarikçi Adı', required: true },
      quantity: { label: 'Miktar', required: false },
      unit_price: { label: 'Birim Fiyat', required: false },
      amount_excl_tax: { label: 'Tutar (KDV Hariç)', required: false },
    },
  },
}
const ORT = (oran: number) => ({ hedef: 'tedarikci_adi', etiket: 'kayıtlı tedarikçi adları', sayi: oran, toplam: 100, oran, metin: `%${oran} örtüşme` })
const TANIMA = {
  sutunlar: [0, 1, 2, 3, 4].map((i) => ({ sutun: i, baslik: null, ortusme: null })),
  kesisim: { durum: 'tamam', metin: null },
  turler: {
    orders: {
      order_no: {
        sutun: 0, kademe: 'KESIN', puan: 50, fark: 35, kesin_fark_esigi: 15, kanit: 'başlık birebir',
        kanitlar: [
          { tur: 'baslik', metin: "Başlık 'Sipariş No' birebir", gecti: true },
          { tur: 'ortusme', metin: "'Sipariş No' değerlerinin 6/10'u kayıtlı sipariş numaraları ile örtüşüyor (%60)", sayi: 6, toplam: 10, gecti: true },
        ],
      },
      quantity: { sutun: 3, kademe: 'KESIN', puan: 40, fark: 30, kesin_fark_esigi: 15, kanit: 'çarpım', kanitlar: [{ tur: 'kisit', metin: 'Miktar × Birim Fiyat ≈ Tutar 3/3 satırda', gecti: true }] },
      unit_price: { sutun: 4, kademe: 'ONERI', puan: 10, fark: 8, kesin_fark_esigi: 15, kanit: 'tek kanıt', kanitlar: [], oneri_nedeni: 'Tek kanıt' },
      supplier_name: {
        sutun: null, kademe: 'ADAY_YOK', puan: 5, fark: 0, kesin_fark_esigi: 15, kanit: "'Kolon5' ve 'Kolon6' eşit derecede uygun",
        kanitlar: [],
        adaylar: [
          { sutun: 1, baslik: 'Kolon5', doluluk: 100, farkli: 40, ortusme: ORT(61), puan: 5 },
          { sutun: 2, baslik: 'Kolon6', doluluk: 100, farkli: 42, ortusme: ORT(58), puan: 5 },
        ],
      },
      amount_excl_tax: { sutun: null, kademe: 'YOK', puan: 0, fark: null, kesin_fark_esigi: 15, kanit: null, kanitlar: [] },
    },
  },
}
const PREVIEW = {
  headers: ['Sipariş No', 'Kolon5', 'Kolon6', 'Miktar', 'Birim Fiyat'],
  preview_rows: [
    ['S1', 'Uyd A', 'Uyd A', '2', '10'],
    ['S2', 'Uyd B', 'Uyd B', '3', '20'],
  ],
  total_rows: 2,
  uyarilar: [],
  baslik: { ilk_satir_baslik: true, zorlandi: false },
  // başlık önerisi tedarikçiyi Kolon5'e verir; tanıma motoru "aday yok" der → pano motoru izler (sessiz seçim yok)
  suggested_mappings: { orders: { order_no: 0, supplier_name: 1, quantity: null, unit_price: null, amount_excl_tax: null } },
  suspect_mappings: {},
  tanima: TANIMA,
  veri_turu_onerisi: { tur: 'orders', veri_turleri: ['orders'], puan: 80, emin: true, fark: 40, kanit: ['4 / 5 başlık sipariş alanı'] },
  tur_onerisi: { tur: 'tam_kayit', data_type: 'orders', gerekce: 'zorunlu alanlar' },
}
const KAPI = {
  onceki_run_id: 7,
  onceki_ts: '2026-09-01 10:00:00',
  olculer: [
    { olcu: 'ort_birim_fiyat', etiket: 'ortalama birim fiyat', onceki: 312.4, simdi: 11871.2, oran: 38 },
    { olcu: 'kalem', etiket: 'kalem sayısı', onceki: 2, simdi: 2, oran: 1 },
  ],
  uyarilar: [{ olcu: 'ort_birim_fiyat', onceki: 312.4, simdi: 11871.2, oran: 38, metin: 'Ortalama birim fiyat 38× arttı (312,4 → 11.871,2) — miktar ile birim fiyat yer değiştirmiş olabilir' }],
  metin: '1 uyarı — önceki yükleme #7 ile karşılaştırıldı',
}

function handler(): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/import/data-types':
        return { status: 200, body: TYPES }
      case '/api/import/runs':
        return { status: 200, body: { toplam: 0, sayfa: 1, adet: 20, kayitlar: [] } }
      case '/api/import/paste/preview':
        return { status: 200, body: PREVIEW }
      case '/api/import/paste/apply': {
        const b = JSON.parse(String(init.body)) as { dry_run: boolean }
        return {
          status: 200,
          body: { ok: true, dry_run: b.dry_run, total_rows: 2, inserted: 2, updated: 0, skipped: 0, errors: [], kapi: KAPI, kontrol_toplami: { esit: true, uyari: null, sutunlar: [{ sutun: 4, alan: 'unit_price', dosya_toplami: 30, kayit_toplami: 30 }] } },
        }
      }
    }
    return happyHandler(url, init)
  }
}

async function panoyaGit() {
  const user = userEvent.setup()
  const srv = mockServer(handler())
  renderApp('/iceri-aktar')
  await user.type(await screen.findByLabelText('Yapıştır'), 'x')
  await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
  const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
  await waitFor(() => expect(devam).toBeEnabled())
  await user.click(devam)
  // tür önerisi kanıtıyla gelir, bir tıkla onaylanır
  expect(await screen.findByText('4 / 5 başlık sipariş alanı', { exact: false })).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Onayla: Siparişler' }))
  expect(screen.getByText('Veri türü onaylandı')).toBeInTheDocument()
  await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
  await alanOdakliPano(user)
  await screen.findByTestId('tanima-ozet')
  return { user, ...srv }
}

describe('Akıllı eşleme panosu (Mesaj 13)', () => {
  it('seviye görünümü: kesin/öneri rozeti + kanıt satırı; aday yok alanı motoru izler (başlık önerisi sessizce seçilmez)', async () => {
    await panoyaGit()
    expect(screen.getByTestId('tanima-ozet')).toHaveTextContent('2 alan kendiliğinden tanındı')
    expect(within(screen.getByTestId('seviye-Sipariş No')).getByText('kesin')).toBeInTheDocument()
    expect(within(screen.getByTestId('seviye-Birim Fiyat')).getByText('öneri')).toBeInTheDocument()
    // kanıt: masaüstünde üzerine gelince/odakta açılan ipucu; metin sayılı
    expect(screen.getByTestId('kanit-Sipariş No')).toHaveTextContent("6/10'u kayıtlı sipariş numaraları ile örtüşüyor")
    expect(screen.getByTestId('kanit-Birim Fiyat')).toHaveTextContent('Neden yalnız öneri?')
    expect(screen.queryByTestId('esli-supplier_name')).not.toBeInTheDocument()
    const ad = screen.getByTestId('adaylar-Tedarikçi Adı')
    expect(ad).toHaveTextContent('%61 (61/100)')
    expect(ad).toHaveTextContent('Fark 0 puan: kesin demek için en az 15 puan fark gerekir')
  })

  it('toplu onay: "Tümünü onayla" yalnız kesinleri, "1 öneriyi onayla" öneriyi onaylar; aday seçilir', async () => {
    const { user } = await panoyaGit()
    expect(screen.getByTestId('esli-order_no')).toHaveAttribute('data-pending', 'true')
    await user.click(screen.getByRole('button', { name: 'Tümünü onayla' }))
    expect(screen.getByTestId('esli-order_no')).not.toHaveAttribute('data-pending')
    expect(screen.getByTestId('esli-quantity')).not.toHaveAttribute('data-pending')
    expect(screen.getByTestId('esli-unit_price')).toHaveAttribute('data-pending', 'true')
    await user.click(screen.getByRole('button', { name: '1 öneriyi onayla' }))
    expect(screen.getByTestId('esli-unit_price')).not.toHaveAttribute('data-pending')
    await user.click(within(screen.getByTestId('adaylar-Tedarikçi Adı')).getByRole('button', { name: 'Kolon5’ı seç' }))
    expect(screen.getByTestId('esli-supplier_name')).toHaveTextContent('Kolon5')
    expect(screen.queryByTestId('adaylar-Tedarikçi Adı')).not.toBeInTheDocument()
  })

  it('kapı: uyarı varken Uygula gerekçe ister; gerekçe + reddedilen öneri uygulamaya gider; kontrol toplamı satırı', async () => {
    const { user, calls } = await panoyaGit()
    await user.click(screen.getByRole('button', { name: 'Tümünü onayla' }))
    await user.click(screen.getByRole('button', { name: 'Birim Fiyat eşlemesini çöz' }))           // öneri reddedildi
    await user.click(within(screen.getByTestId('adaylar-Tedarikçi Adı')).getByRole('button', { name: 'Kolon6’ı seç' }))
    await user.click(screen.getByRole('button', { name: 'Önizle ve uygula' }))
    const kart = await screen.findByTestId('kapi-kart')
    expect(kart).toHaveTextContent('Önceki yüklemeye göre olağan dışı: 1 ölçü')
    expect(kart).toHaveTextContent('38× arttı')
    expect(screen.getByTestId('kontrol-toplami')).toHaveTextContent('kayıtların toplamı = dosya toplamı')
    const uygula = screen.getByRole('button', { name: 'Yine de uygula (önce yedek alınır)' })
    expect(uygula).toBeDisabled()
    await user.type(screen.getByLabelText('Yine de uygula gerekçesi'), '   ')
    expect(uygula).toBeDisabled()                                                  // boşluk gerekçe değildir
    await user.type(screen.getByLabelText('Yine de uygula gerekçesi'), 'Palet birimine geçildi')
    expect(uygula).toBeEnabled()
    await user.click(uygula)
    await waitFor(() => expect(calls.filter((c) => c.path === '/api/import/paste/apply')).toHaveLength(2))
    const [kuru, gercek] = calls.filter((c) => c.path === '/api/import/paste/apply') as { body: Record<string, unknown> }[]
    expect(kuru!.body.gerekce).toBeUndefined()
    expect(gercek!.body).toMatchObject({ dry_run: false, gerekce: 'Palet birimine geçildi', reddedilen: { unit_price: 4 }, mapping: { order_no: 0, quantity: 3, supplier_name: 2 } })
  })

  it('kapı: Eşlemeyi aç panoya döner', async () => {
    const { user } = await panoyaGit()
    await user.click(screen.getByRole('button', { name: 'Tümünü onayla' }))
    await user.click(screen.getByRole('button', { name: '1 öneriyi onayla' }))
    await user.click(within(screen.getByTestId('adaylar-Tedarikçi Adı')).getByRole('button', { name: 'Kolon5’ı seç' }))
    await user.click(screen.getByRole('button', { name: 'Önizle ve uygula' }))
    await user.click(await screen.findByRole('button', { name: 'Eşlemeyi aç' }))
    expect(await screen.findByTestId('tanima-ozet')).toBeInTheDocument()
  })
})

describe('Çoklu dosya (Mesaj 13)', () => {
  // 19C (Mesaj 15): birden çok dosya artık toplu içe aktarma paketine gider — her dosya ayrı istekle pakete eklenir;
  // açılamayan dosya paketi düşürmez (dosya başlığında "Okunamadı" + neden), diğerinin kaynağı önizlenir.
  it('biri parola korumalıysa "Okunamadı" der, diğeri pakette önizlenir; dosya kaldırılabilir', async () => {
    const user = userEvent.setup()
    const eklenen: string[] = []
    const KAYNAK = {
      kaynak: 'd2-s1', dosya_id: 'd2', dosya: 'uyd.csv', sayfa: null, sayfa_sirasi: 1, sayfa_sayisi: 1, yukleme_belirteci: 'y2', durum: 'hazir', nedenler: [], satir: 2,
      tur: { veri_turu: 'orders', puan: 80, emin: true, uymuyor: false, kanit: ['4 / 5 başlık sipariş alanı'], adaylar: [] },
      esleme: { veri_turu: 'orders', mapping: { order_no: 0, supplier_name: 1 }, kaynagi: 'oneri', profil: null, eksik_zorunlu: [], tam: true, alan_sayisi: 2, sutun_sayisi: 5 },
      kapi: null, baslik: null,
    }
    const GIZLI = { kaynak: 'd1-s1', dosya_id: 'd1', dosya: 'gizli.xlsx', sayfa: null, sayfa_sirasi: 1, sayfa_sayisi: 1, yukleme_belirteci: null, durum: 'hata', nedenler: ['Açılamadı: dosya parola korumalı'], satir: null, tur: null, esleme: null, kapi: null, baslik: null }
    const paket = (ks: unknown[], ds: unknown[]) => ({ status: 200, body: { paket: 'p1', dosyalar: ds, kaynaklar: ks, sira: [], ozet: {}, sure_sn: 900 } })
    const D1 = { dosya_id: 'd1', ad: 'gizli.xlsx', hata: 'Açılamadı: dosya parola korumalı', kaynaklar: ['d1-s1'] }
    const D2 = { dosya_id: 'd2', ad: 'uyd.csv', hata: null, kaynaklar: ['d2-s1'] }
    mockServer((url, init) => {
      if (url.pathname === '/api/import/paket' || url.pathname === '/api/import/paket/p1/dosya') {
        eklenen.push(((init.body as FormData).get('files') as File).name)
        return eklenen.length === 1 ? paket([GIZLI], [D1]) : paket([GIZLI, KAYNAK], [D1, D2])
      }
      if (url.pathname === '/api/import/paket/p1/dosya/d1') return paket([KAYNAK], [D2])
      return handler()(url, init)
    })
    renderApp('/iceri-aktar')
    const input = await screen.findByLabelText('bilgisayardan seçin')
    await user.upload(input, [new File(['x'], 'gizli.xlsx'), new File(['a,b'], 'uyd.csv')])
    await waitFor(() => expect(screen.getAllByTestId('paket-kaynak')).toHaveLength(1))
    expect(eklenen).toEqual(['gizli.xlsx', 'uyd.csv'])
    expect(screen.getByText('Açılamadı: dosya parola korumalı')).toBeInTheDocument()
    expect(screen.getByTestId('paket-ozet')).toHaveTextContent('1 dosya okunamadı')
    expect(screen.getByRole('button', { name: /^Paketi uygula/ })).toBeEnabled()
    await user.click(screen.getByRole('button', { name: 'gizli.xlsx dosyasını kaldır' }))
    await waitFor(() => expect(screen.queryByText('Açılamadı: dosya parola korumalı')).not.toBeInTheDocument())
  })
})

describe('Öğrenilen başlıklar (Ayarlar)', () => {
  it('liste, arama, durum süzgeci ve silme', async () => {
    const user = userEvent.setup()
    const { calls } = mockServer((url, init) => {
      if (url.pathname === '/api/import/ogrenilen')
        return {
          status: 200,
          body: {
            kayitlar: [
              { id: 5, baslik: 'Belge Seri', baslik_anahtari: 'belge seri', alan: 'order_no', veri_turu: 'orders', olumlu: 1, kim: 'uyd', ne_zaman: '2026-09-28 10:00:00' },
              { id: 6, baslik: 'Malzeme Adı', baslik_anahtari: 'malzeme adi', alan: 'unit_price', veri_turu: 'orders', olumlu: 0, kim: 'uyd', ne_zaman: '2026-09-28 10:00:00' },
            ],
          },
        }
      if (url.pathname === '/api/import/ogrenilen/5' && init.method === 'DELETE') return { status: 200, body: { ok: true } }
      return handler()(url, init)
    })
    renderApp('/ayarlar?bolum=ogrenilen')
    const tablo = await screen.findByRole('grid', { name: 'Öğrenilen başlıklar' })
    expect(within(tablo).getByText('Belge Seri')).toBeInTheDocument()
    expect(within(tablo).getByText('reddedildi')).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'Reddedildi 1' }))
    expect(within(tablo).queryByText('Belge Seri')).not.toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'Tümü 2' }))
    await user.type(screen.getByLabelText('Başlık ya da alan ara'), 'belge')
    expect(within(tablo).queryByText('Malzeme Adı')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Belge Seri → Sipariş No kaydını sil' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.path === '/api/import/ogrenilen/5')).toBe(true))
    expect(await screen.findByText('1 kayıt silindi', { exact: false })).toBeInTheDocument()
  })
})

describe('akilli yardımcıları', () => {
  it('tanıma önerileri kademeye göre ayrılır; reddedilenler ilk öneride olup son eşlemede aynı sütunda olmayanlar', () => {
    const t = parseTanima(TANIMA)!
    const { kesin, oneri } = tanimaOnerileri(t, 'orders', new Set(['order_no', 'quantity', 'unit_price', 'supplier_name']))
    expect(kesin).toEqual({ 0: 'order_no', 3: 'quantity' })
    expect(oneri).toEqual({ 4: 'unit_price' })
    expect(reddedilenler({ order_no: 0, unit_price: 4, quantity: 3 }, { order_no: 0, quantity: 5 })).toEqual({ unit_price: 4, quantity: 3 })
  })
})
