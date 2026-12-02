/**
 * Mesaj 30 (B — WEB): tablo sütun filtresi + sütun seçici + kayıtlı görünüm. Sözleşme: EMIR-denk-dashboard-tablo-filtre.md
 * "Ortak sözleşme". Sunucu (A) henüz yok → sahte sunucu SÖZLEŞME biçiminde yanıt verir; gerçek uç A bitince bağlanır.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { degerKacir } from '../shell/suzgec'
import { formatTf, parseTf, tfListesi, sutunlarCoz, filtreEtiketi, durumEtiketi, type Katalog } from '../ui/tabloKurali'
import { katalogKolonu } from '../pages/satinalma/tabloFiltreBag'
import { itemsExportUrl } from '../pages/SiparislerPage'
import { parseTalep } from '../drawer/TalepCekmece'

// ── Saf mantık: tf biçimi ───────────────────────────────────────────────────────────────────────────────
describe('tf biçimi (sözleşme: <anahtar>:<op>:<değer>)', () => {
  it('in: değerler | ile, (boş) kovası boş öğe, kaçış ?f= ile AYNI', () => {
    const s = formatTf({ anahtar: 'alan:renk', op: 'in', degerler: ['a|b', 'c\\d'], bos: true })
    expect(s).toBe(`alan:renk:in:${degerKacir('a|b')}|${degerKacir('c\\d')}|`)
    expect(parseTf(s)).toEqual({ anahtar: 'alan:renk', op: 'in', degerler: ['a|b', 'c\\d'], bos: true })
  })
  it('arasinda a|b · gt · göreli tarih · bos/dolu değer taşımaz', () => {
    expect(formatTf({ anahtar: 'tutar_try', op: 'arasinda', degerler: ['18200', '64500'] })).toBe('tutar_try:arasinda:18200|64500')
    expect(formatTf({ anahtar: 'tutar_try', op: 'gt', degerler: ['100000'] })).toBe('tutar_try:gt:100000')
    expect(formatTf({ anahtar: 'siparis_tarihi', op: 'bu_ay', degerler: [] })).toBe('siparis_tarihi:bu_ay:')
    expect(parseTf('teslim_durumu:dolu:')).toEqual({ anahtar: 'teslim_durumu', op: 'dolu', degerler: [] })
    expect(parseTf('x:icerir:Kraft')).toEqual({ anahtar: 'x', op: 'icerir', degerler: ['Kraft'] })
  })
  it('bozuk tf API’ye gitmez; aynı anahtar tek koşul (sonuncu)', () => {
    expect(parseTf('x:yok_op:1')).toBeNull()
    expect(parseTf('BÜYÜK:in:a')).toBeNull()
    expect(parseTf('x:gt:')).toBeNull()
    expect(tfListesi(['a:gt:1', 'a:lt:5', 'b:dolu:']).map(formatTf)).toEqual(['a:lt:5', 'b:dolu:'])
  })
  it('sütun listesi: bilinmeyen anahtar düşer, ilk sütun sabit başta', () => {
    const k: Katalog = {
      tablo: 't',
      gruplar: [{ anahtar: 'g', ad: 'G' }],
      sutunlar: ['a', 'b', 'c'].map((x, i) => ({ anahtar: x, ad: x.toUpperCase(), grup: 'g', tur: 'metin', varsayilanGorunur: i < 2, filtrelenir: true, siralanir: true, veriYok: false })),
    }
    expect(sutunlarCoz(null, k)).toEqual(['a', 'b'])
    expect(sutunlarCoz('c,zz,b', k)).toEqual(['a', 'c', 'b'])
    expect(filtreEtiketi({ anahtar: 'b', op: 'gt', degerler: ['100000'] }, { ...k.sutunlar[1]!, tur: 'para' })).toBe('B > 100.000')
    expect(filtreEtiketi({ anahtar: 'b', op: 'in', degerler: ['x', 'y', 'z'] }, k.sutunlar[1])).toBe('B: 3 seçili')
  })
  it('Excel bağlantısı tf + sutunlar taşır (ekrandaki filtre ve sütunlar)', () => {
    const u = itemsExportUrl({ tf: ['tutar_try:gt:100000', 'tedarikci_adi:in:Kuzey'], sutunlar: 'siparis_no,tutar_try' })
    expect(u).toContain('tf=tutar_try%3Agt%3A100000')
    expect(u).toContain('tf=tedarikci_adi%3Ain%3AKuzey')
    expect(u).toContain('sutunlar=siparis_no%2Ctutar_try')
  })
})

// ── Sayfa: Siparişler › Kalem, sahte sunucu sözleşmeyle ──────────────────────────────────────────────────
const KATALOG = {
  tablo: 'kalemler',
  gruplar: [
    { anahtar: 'siparis', ad: 'Sipariş' },
    { anahtar: 'tedarikci', ad: 'Tedarikçi' },
    { anahtar: 'tutar', ad: 'Tutar ve kur' },
    { anahtar: 'teslim', ad: 'Teslim' },
    { anahtar: 'diger', ad: 'Diğer içeri aktarılan alanlar' },
  ],
  sutunlar: [
    { anahtar: 'siparis_no', ad: 'Sipariş No', grup: 'siparis', tur: 'metin', varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false },
    { anahtar: 'siparis_tarihi', ad: 'Sipariş Trh.', grup: 'siparis', tur: 'tarih', varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false },
    { anahtar: 'tedarikci_adi', ad: 'Tedarikçi Adı', grup: 'tedarikci', tur: 'metin', varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false },
    { anahtar: 'tutar_try', ad: 'TL karşılığı', grup: 'tutar', tur: 'para', varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false, kural: 'sipariş günü kuru' },
    { anahtar: 'teslim_durumu', ad: 'Teslim Durumu', grup: 'teslim', tur: 'durum', varsayilan_gorunur: true, filtrelenir: true, siralanir: true, veri_yok: false },
    { anahtar: 'irsaliye_no', ad: 'İrsaliye No', grup: 'teslim', tur: 'metin', varsayilan_gorunur: true, filtrelenir: true, siralanir: false, veri_yok: true },
    { anahtar: 'alan:proje', ad: 'Proje Kodu', grup: 'diger', tur: 'metin', varsayilan_gorunur: false, filtrelenir: true, siralanir: false, veri_yok: false, kaynak_baslik: 'Proje Kodu', suzgec_anahtari: 'alan:proje' },
    { anahtar: 'odeme_kosulu', ad: 'Ödeme Koşulu', grup: 'tutar', tur: 'metin', varsayilan_gorunur: false, filtrelenir: true, siralanir: false, veri_yok: false },
  ],
}

const SATIR = (id: number, ad: string) => ({
  item_id: id,
  order_id: 100 + id,
  order_no: `S-${id}`,
  supplier_name: ad,
  siparis_no: `S-${id}`,
  siparis_tarihi: '2024-12-02',
  tedarikci_adi: ad,
  tutar_try: 221040,
  teslim_durumu: 'Açık',
  'alan:proje': 'PR-7',
})

function handler(opts: { satir?: number } = {}): Handler {
  return (url, init) => {
    const p = url.pathname
    if (p === '/api/auth/me') return { status: 200, body: ADMIN }
    if (p === '/api/analytics/companies') return { status: 200, body: COMPANIES }
    if (p === '/api/tablolar/kalemler/sutunlar') return { status: 200, body: KATALOG }
    if (p === '/api/tablolar/kalemler/degerler') {
      const s = url.searchParams.get('sutun')
      if (s === 'tutar_try') return { status: 200, body: { min: 10, max: 2_000_000, ceyrekler: [4800, 18200, 64500], esikler: [10_000, 100_000, 1_000_000, 10_000_000] } }
      return {
        status: 200,
        body: { degerler: [{ deger: 'Kuzey Çelik', sayi: 1412 }, { deger: 'Nilüfer Plastik', sayi: 1208 }], bos: 14, toplam_farkli: 2, kesik: false },
      }
    }
    if (p === '/api/orders/items') {
      const n = opts.satir ?? 2
      return {
        status: 200,
        body: {
          total: n,
          data: n ? [SATIR(1, 'Kuzey Çelik'), SATIR(2, 'Nilüfer Plastik')].slice(0, n) : [],
          totals: { by_currency: [] },
          basis: {},
          tablo_ozet: { satir: opts.satir ?? 1284, toplam_satir: 21787, toplam_try: 286418902, kural: 'TRY karşılığı, kursuz satır hariç', n: 1284 },
        },
      }
    }
    if (p === '/api/views' && init.method === 'GET') return { status: 200, body: [] }
    if (p === '/api/views' && init.method === 'POST') return { status: 200, body: { id: 9 } }
    return { status: 200, body: {} }
  }
}

const konum = () => screen.getByTestId('location').textContent ?? ''
const tfler = () => new URLSearchParams(konum().split('?')[1] ?? '').getAll('tf')

describe('Siparişler › Kalem — sütun filtresi (sahte sunucu, sözleşme biçimi)', () => {
  it('adresteki tf liste ucuna gider; "Bu tablo" şeridinde köşeli çip + sonuç satırı tablo_ozet’ten', async () => {
    const { calls } = mockServer(handler())
    renderApp('/siparisler?gorunum=kalem&tf=tedarikci_adi:in:Kuzey%20%C3%87elik')
    const serit = await screen.findByRole('region', { name: 'Bu tablo' })
    expect(await within(serit).findByRole('button', { name: 'Tedarikçi Adı: Kuzey Çelik' })).toBeInTheDocument()
    expect(await within(serit).findByTestId('tablo-ozet')).toHaveTextContent('1.284 / 21.787 satır · toplam 286,4 Mn TL')
    const liste = calls.filter((c) => c.path === '/api/orders/items')
    expect(new URLSearchParams(liste.at(-1)!.search).getAll('tf')).toEqual(['tedarikci_adi:in:Kuzey Çelik'])
  })

  it('başlık hunisi → değer listesi sunucudan (kendi sütunu hariç tf) → seç + Uygula adrese yazar', async () => {
    const { calls } = mockServer(handler())
    renderApp('/siparisler?gorunum=kalem&tf=tutar_try:gt:100000')
    fireEvent.click(await screen.findByRole('button', { name: 'Tedarikçi Adı filtresi' }))
    const pen = await screen.findByRole('dialog', { name: 'Tedarikçi Adı filtresi' })
    fireEvent.click(await within(pen).findByRole('checkbox', { name: /Nilüfer Plastik/ }))
    const istek = calls.find((c) => c.path === '/api/tablolar/kalemler/degerler')!
    const q = new URLSearchParams(istek.search)
    expect(q.get('sutun')).toBe('tedarikci_adi')
    expect(q.getAll('tf')).toEqual(['tutar_try:gt:100000'])
    fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
    await waitFor(() => expect(tfler()).toEqual(['tutar_try:gt:100000', 'tedarikci_adi:in:Nilüfer Plastik']))
  })

  it('para sütunu: işleç + değer, sabit eşikler; "> 100.000" adrese tutar_try:gt:100000', async () => {
    mockServer(handler())
    renderApp('/siparisler?gorunum=kalem')
    fireEvent.click(await screen.findByRole('button', { name: 'TL karşılığı filtresi' }))
    const pen = await screen.findByRole('dialog', { name: 'TL karşılığı filtresi' })
    fireEvent.click(await within(pen).findByRole('button', { name: '> 100.000' }))
    fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
    await waitFor(() => expect(tfler()).toEqual(['tutar_try:gt:100000']))
  })

  it('veri olmayan sütunda huni kapalı ve nedenini söyler', async () => {
    mockServer(handler())
    renderApp('/siparisler?gorunum=kalem')
    const h = await screen.findByRole('button', { name: 'İrsaliye No filtresi' })
    expect(h).toBeDisabled()
    expect(h).toHaveAttribute('title', 'bu sütunda veri yok')
  })

  // katalog 8 sütun + bu ucun hesapladığı 4 sütun (Ortalama gizli; Son alım, Değişim, Ortalamaya göre görünür) = 12
  it('sütun seçici: "N / M sütun", gizle → adres sutunlar, Varsayılana dön → parametre kalkar; ilk sütun sabit', async () => {
    mockServer(handler())
    renderApp('/siparisler?gorunum=kalem')
    fireEvent.click(await screen.findByRole('button', { name: 'Sütunlar' }))
    const pen = await screen.findByRole('dialog', { name: 'Sütunlar' })
    expect(within(pen).getByText('9 / 12 sütun')).toBeInTheDocument()
    expect(within(pen).getByRole('checkbox', { name: 'Sipariş No' })).toBeDisabled()
    fireEvent.click(within(pen).getByRole('checkbox', { name: 'Teslim Durumu' }))
    await waitFor(() => expect(konum()).toContain('sutunlar=siparis_no%2Csiparis_tarihi%2Ctedarikci_adi%2Ctutar_try%2Cirsaliye_no%2Cyerel_sonalim%2Cyerel_degisim%2Cyerel_sapma'))
    expect(screen.queryByRole('columnheader', { name: /Teslim Durumu/ })).toBeNull()
    fireEvent.click(within(pen).getByRole('button', { name: 'Varsayılana dön' }))
    await waitFor(() => expect(konum()).not.toContain('sutunlar='))
  })

  it('"+ Filtre ekle": gizli sütun dahil gruplu aranır liste → tür penceresi', async () => {
    mockServer(handler())
    renderApp('/siparisler?gorunum=kalem')
    fireEvent.click(await screen.findByRole('button', { name: 'Filtre ekle' }))
    const liste = await screen.findByRole('dialog', { name: 'Filtre ekle' })
    fireEvent.change(within(liste).getByRole('searchbox', { name: 'Alan ara' }), { target: { value: 'proje' } })
    // Tur 39: kutu sıkı — aramada grup adı yazılmaz, grup bölgesi adıyla kalır
    expect(within(liste).getByRole('region', { name: 'Diğer içeri aktarılan alanlar' })).toBeInTheDocument()
    expect(within(liste).queryByText('Diğer içeri aktarılan alanlar')).toBeNull()
    fireEvent.click(within(liste).getByRole('button', { name: /Proje Kodu/ }))
    const pen = await screen.findByRole('dialog', { name: 'Proje Kodu filtresi' })
    fireEvent.change(within(pen).getByRole('combobox', { name: 'Koşul' }), { target: { value: 'icerir' } })
    fireEvent.change(within(pen).getByRole('textbox', { name: 'Değer' }), { target: { value: 'PR' } })
    fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
    await waitFor(() => expect(tfler()).toEqual(['alan:proje:icerir:PR']))
    expect(await screen.findByText('gizli sütun')).toBeInTheDocument()
  })

  it('terfi: Süzgeç’te olan alan → "tüm sayfaya uygula" çipi f’e taşır, tabloda kalmaz; Geri al geri getirir', async () => {
    mockServer(handler())
    renderApp('/siparisler?gorunum=kalem&tf=alan:proje:in:PR-7&tf=tutar_try:gt:5')
    fireEvent.click(await screen.findByRole('button', { name: 'Proje Kodu: PR-7' }))
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Bu filtreyi tüm sayfaya uygula' }))
    await waitFor(() => expect(tfler()).toEqual(['tutar_try:gt:5']))
    expect(new URLSearchParams(konum().split('?')[1]).getAll('f')).toEqual(['alan:proje:PR-7'])
    // terfiden SONRA yapılan değişiklik Geri al'da kaybolmaz (bayat adres yeniden yazılmaz)
    fireEvent.click(screen.getByRole('button', { name: 'TL karşılığı filtresini kaldır' }))
    await waitFor(() => expect(tfler()).toEqual([]))
    fireEvent.click(await screen.findByRole('button', { name: 'Geri al' }))
    await waitFor(() => expect(tfler()).toEqual(['alan:proje:in:PR-7']))
    expect(new URLSearchParams(konum().split('?')[1]).getAll('f')).toEqual([])
  })

  it('yalnız bu tabloya indir: Süzgeç çipi tablo filtresine iner', async () => {
    mockServer(handler())
    renderApp('/siparisler?gorunum=kalem&f=alan:proje:PR-7')
    fireEvent.click(await screen.findByRole('button', { name: 'Süzgeç’ten indir' }))
    fireEvent.click(await screen.findByRole('menuitem', { name: /Proje Kodu: PR-7/ }))
    await waitFor(() => expect(tfler()).toEqual(['alan:proje:in:PR-7']))
    expect(new URLSearchParams(konum().split('?')[1]).getAll('f')).toEqual([])
  })

  it('sıfır satır: hangi çipin tek başına kaç satır açtığını yazar', async () => {
    const h = handler({ satir: 0 })
    const { calls } = mockServer((url, init) => {
      if (url.pathname === '/api/orders/items') {
        const tf = url.searchParams.getAll('tf')
        const satir = tf.length === 2 ? 0 : tf.includes('tutar_try:gt:1000000') ? 9 : 40
        return { status: 200, body: { total: satir, data: [], totals: {}, basis: {}, tablo_ozet: { satir, toplam_satir: 21787, toplam_try: null, kural: 'k', n: satir } } }
      }
      return h(url, init)
    })
    renderApp('/siparisler?gorunum=kalem&tf=tutar_try:gt:1000000&tf=tedarikci_adi:in:Kuzey%20%C3%87elik')
    expect(await screen.findByText('Bu filtrelerle satır yok.')).toBeInTheDocument()
    const satirlar = await screen.findAllByTestId('acan-cip')
    await waitFor(() => expect(satirlar[0]).toHaveTextContent(/TL karşılığı > 1\.000\.000.*40 satır/))
    expect(satirlar[1]).toHaveTextContent(/Tedarikçi Adı: Kuzey Çelik.*9 satır/)
    // sayaç bir kez sorulur: liste + çip başına bir istek; yeniden çizim istek döngüsü kurmaz
    await new Promise((r) => setTimeout(r, 300))
    expect(calls.filter((c) => c.path === '/api/orders/items').length).toBeLessThanOrEqual(4)
  })

  it('görünüm olarak kaydet: mevcut saved_views ucu, durum = {tablo, tf, siralama, sutunlar, varsayilan, yildiz}', async () => {
    const { calls } = mockServer(handler())
    renderApp('/siparisler?gorunum=kalem&tf=tutar_try:gt:100000')
    fireEvent.click(await screen.findByRole('button', { name: 'Görünüm' }))
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Bu hali yeni görünüm olarak kaydet' }))
    const dlg = await screen.findByRole('dialog', { name: 'Görünüm olarak kaydet' })
    fireEvent.change(within(dlg).getByRole('textbox', { name: 'Ad' }), { target: { value: 'Büyük kalemler' } })
    fireEvent.click(within(dlg).getByRole('checkbox', { name: /varsayılanım/ }))
    fireEvent.click(within(dlg).getByRole('button', { name: 'Kaydet' }))
    await waitFor(() => expect(calls.some((c) => c.path === '/api/views' && c.method === 'POST')).toBe(true))
    const post = calls.find((c) => c.path === '/api/views' && c.method === 'POST')!
    expect(post.body).toEqual({
      name: 'Büyük kalemler',
      screen: 'tablo-kalemler',
      shared: false,
      state: { tablo: 'kalemler', tf: ['tutar_try:gt:100000'], siralama: null, sutunlar: ['siparis_no', 'siparis_tarihi', 'tedarikci_adi', 'tutar_try', 'teslim_durumu', 'irsaliye_no', 'yerel_sonalim', 'yerel_degisim', 'yerel_sapma'], varsayilan: true, yildiz: false },
    })
  })

  it('katalog ucu yoksa (A bitmeden) eski kalem tablosu aynen çalışır, huni çıkmaz', async () => {
    mockServer((url, init) => (url.pathname.startsWith('/api/tablolar/') ? { status: 404, body: { detail: 'Yok' } } : handler()(url, init)))
    renderApp('/siparisler?gorunum=kalem')
    expect(await screen.findByRole('grid', { name: 'Sipariş kalemleri' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /filtresi$/ })).toBeNull()
  })
})

describe('durum sütunu: sunucu kodu yerine okunur etiket (değer değişmez)', () => {
  const s = { anahtar: 'line_status', ad: 'Sipariş durumu', grup: 'siparis', tur: 'durum' as const, varsayilanGorunur: false, filtrelenir: true, siralanir: false, veriYok: false }
  it('çip, hücre ve düz metin aynı etiketi gösterir; tf ham kodu taşır', () => {
    const f = parseTf('line_status:in:acik')!
    expect(filtreEtiketi(f, s)).toBe('Sipariş durumu: Açık')
    expect(formatTf(f)).toBe('line_status:in:acik')
    const k = katalogKolonu<{ ham: Record<string, unknown> }>(s)
    expect(k.text!({ ham: { line_status: 'kapandi' } })).toBe('Kapandı')
    const { container } = render(<>{k.cell({ ham: { line_status: 'iptal' } })}</>)
    expect(container.textContent).toBe('İptal')
  })
  it('sözlükte olmayan kod ve durum dışı sütun olduğu gibi kalır', () => {
    expect(durumEtiketi('line_status', 'bilinmeyen')).toBe('bilinmeyen')
    expect(durumEtiketi('currency', 'acik')).toBe('acik')
    expect(filtreEtiketi(parseTf('currency:in:acik')!, { ad: 'Para birimi', tur: 'metin', anahtar: 'currency' })).toBe('Para birimi: acik')
  })
  it('Tur 49-Z: kural dışı siparişe dönen talep/teklif "Bekliyor / bağlantı yok" değil, yetki dışı etiketi', () => {
    expect(durumEtiketi('durum', 'siparise_dondu_yetki_disi')).toBe('Siparişe döndü · yetki dışı sipariş')
    expect(durumEtiketi('link_status', 'yetki_disi')).toBe('Siparişe döndü · yetki dışı')
    expect(durumEtiketi('link_status', 'no_order')).toBe('Bağlantı yok')
    const d = { anahtar: 'durum', ad: 'Durum', grup: 'hesaplanan', tur: 'durum' as const, varsayilanGorunur: true, filtrelenir: true, siralanir: true, veriYok: false }
    const k = katalogKolonu<{ ham: Record<string, unknown> }>(d)
    expect(k.text!({ ham: { durum: 'siparise_dondu_yetki_disi' } })).toBe('Siparişe döndü · yetki dışı sipariş')
    // çekmece: VAR/YOK bayrağı okunur; sipariş satırı yoksa da bilgi kaybolmaz
    const t = parseTalep({ talep: { id: 3, talep_no: 'A-TALEP-S' }, ozet: { siparis: 0, talepten_siparise_gun: 9, yetki_disi_siparis: true }, siparis_gruplari: [{ kalem_anahtar: 'baslik', siparisler: [] }] })!
    expect(t.ozet.yetkiDisi).toBe(true)
    expect(t.ozet.talepGun).toBe(9)
    expect(parseTalep({ talep: { id: 1 }, ozet: { siparis: 1 } })!.ozet.yetkiDisi).toBe(false)
  })
})

describe('Tur 39 V1 — tarih filtresinde geçersiz giriş mevcut filtreyi kaldırmaz', () => {
  it('geçersiz tarih: Uygula kapalı, Enter (gönder) filtreyi korur', async () => {
    mockServer(handler())
    renderApp('/siparisler?gorunum=kalem&tf=siparis_tarihi:arasinda:2024-01-01|2024-12-31')
    await waitFor(() => expect(tfler()).toEqual(['siparis_tarihi:arasinda:2024-01-01|2024-12-31']))
    fireEvent.click(await screen.findByRole('button', { name: 'Sipariş Trh. filtresi' }))
    const pen = await screen.findByRole('dialog', { name: 'Sipariş Trh. filtresi' })
    const bas = within(pen).getByRole('textbox', { name: 'Başlangıç' })
    expect(bas).toHaveValue('01.01.2024')
    fireEvent.change(bas, { target: { value: '31.02.2024' } })
    expect(within(pen).getByRole('button', { name: 'Uygula' })).toBeDisabled()
    fireEvent.submit(bas.closest('form')!)
    expect(tfler()).toEqual(['siparis_tarihi:arasinda:2024-01-01|2024-12-31'])
    fireEvent.change(bas, { target: { value: '01.02.2024' } })
    expect(within(pen).getByRole('button', { name: 'Uygula' })).toBeEnabled()
    fireEvent.click(within(pen).getByRole('button', { name: 'Uygula' }))
    await waitFor(() => expect(tfler()).toEqual(['siparis_tarihi:arasinda:2024-02-01|2024-12-31']))
  })
})

