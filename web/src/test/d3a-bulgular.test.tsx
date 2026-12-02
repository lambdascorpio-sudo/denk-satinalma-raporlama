/** Tur 5 Dalga 3 — Bulgular ekranı. Uydurma veri. */
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ADMIN, bilgiMetni, COMPANIES, excelOgesi, mockServer, renderApp, type Handler } from './harness'
import { parseBulgular, parseKanitSatir, sekmedekiler } from '../pages/BulgularPage'

const VIEWER = { id: 2, username: 'izleyici', role: 'viewer', must_change_password: false }

const bos = { sutunlar: ['A', 'B', 'C'], satirlar: [], toplam: 0 }
const madde = (kural: string, ek: Record<string, unknown>) => ({
  kural,
  alan: 'Fiyat',
  baslik: `Başlık ${kural}`,
  olcu: 'fırsat',
  grup: 'firsat',
  hedef: '/analizler/fiyat',
  hedef_ad: 'Fiyat',
  hesap: 'bulgu',
  neden: null,
  sayi: 3,
  birim: 'kalem',
  alt: 'alt metin',
  tutar_try: 1_000,
  kur_yok: 0,
  haric: [],
  tanim: 'tanım metni',
  not: null,
  kanit: bos,
  durum: 'acik',
  atanan: null,
  kapanis_nedeni: null,
  ...ek,
})
const BULGULAR = {
  items: [
    madde('teklifsiz', { alan: 'Uyum', baslik: 'Teklif alınmadan harcanan tutar', olcu: 'kontrol dışı tutar', grup: 'kontrol', tutar_try: 183_200_000, sayi: null }),
    madde('son-alim-pahali', {
      baslik: 'Son alıma göre pahalı alınan kalemler',
      olcu: 'fazla ödeme',
      tutar_try: 8_100_000,
      kur_yok: 2,
      durum: 'isaretli',
      kanit: {
        sutunlar: ['Ürün · tedarikçi', 'Fiyat', 'TRY'],
        satirlar: [
          { ad: 'Ürün <b>A</b>', alt: 'Ted X', deger: '3,25 → 4,85 EUR · %49,2', tutar_try: 700_000, cekmece: { kind: 'kalem', id: 7 } },
          { ad: 'Ürün B', alt: 'Ted Y', deger: '10 → 12 USD', tutar_try: null, cekmece: null },
        ],
        toplam: 516,
      },
    }),
    madde('faturasiz-30', { alan: 'Nakit', grup: 'acik', olcu: 'geç fatura tutarı', tutar_try: 36_600_000, atanan: { id: 1, ad: 'admin' } }),
    madde('en-ucuz-teklif', { tutar_try: null, kur_yok: 4 }),
    madde('fiyat-endeksi', { grup: 'endeks', olcu: 'endeks · tutar değil', tutar_try: null, alt: 'dönemde 100 → 142 · TRY ile alınanlar' }),
    madde('kardes-firma', { durum: 'kapatildi', kapanis_nedeni: 'beklenen', olcu: 'grup farkı', aralik: { alt: 1_480_000, ust: 2_950_000 } }),
    madde('bolunmus', { alan: 'Uyum', hesap: 'kilitli', sayi: null, tutar_try: null, neden: 'Onay sınırı ayarlanmamış' }),
    madde('hep-en-ucuz', { hesap: 'temiz', sayi: 0, tutar_try: 0 }),
    madde('onaysiz-buyuk', { hesap: 'kapsam_disi', sayi: null, tutar_try: null, neden: 'veri yetkiniz teklif kayıtlarını kapsamıyor' }),
  ],
  sayac: { acik: 5, bana_atanan: 1, isaretli: 1, kapatilan: 1 },
  kapsam: { year: null, company_id: null, f: [] },
  basis: {
    sira: 'TRY büyükten küçüğe',
    erp: "ERP'ye hiçbir şey yazılmaz; durum yalnız bu uygulamada tutulur.",
    nedenler: { beklenen: 'beklenen (kur, sözleşme)', veri_hatasi: 'veri hatası', incelendi_islem_yok: 'incelendi, işlem yok' },
    yazabilir: true,
  },
}

/** /api/auth/users biçimi: kısıtsız = yönetici YA DA (tüm firmalar + sütun kuralı yok) — yalnız onlar atanabilir */
const kural = [{ field: 'evrak_tipi', label: 'Evrak tipi', values: [{ value: 'K02', label: 'Yurtdışı' }] }]
const KULLANICILAR = [
  { id: 1, username: 'admin', role: 'admin', all_companies: false, firmalar: [], veri_yetkisi: [] },
  { id: 9, username: 'murat', role: 'viewer', all_companies: true, firmalar: [], veri_yetkisi: [] },
  { id: 10, username: 'firmali', role: 'viewer', all_companies: false, firmalar: [3], veri_yetkisi: [] },
  { id: 11, username: 'kuralli', role: 'viewer', all_companies: true, firmalar: [], veri_yetkisi: kural },
  { id: 12, username: 'ikisi', role: 'viewer', all_companies: false, firmalar: [3], veri_yetkisi: kural },
]

function handler(me: typeof ADMIN, data: unknown = BULGULAR, gecmis: unknown[] = []): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/auth/me':
        return { status: 200, body: me }
      case '/api/analytics/companies':
        return { status: 200, body: COMPANIES }
      case '/api/bulgular/':
        return { status: 200, body: me.role === 'admin' ? data : { ...(data as object), basis: { ...(data as typeof BULGULAR).basis, yazabilir: false } } }
      case '/api/bulgular/gecmis':
        return { status: 200, body: { rows: gecmis } }
      case '/api/auth/users':
        return { status: 200, body: KULLANICILAR }
      case '/api/bulgular/eylem':
        return init.method === 'POST' ? { status: 200, body: { ok: true } } : undefined
    }
    return undefined
  }
}

describe('Bulgular ayrıştırıcı ve sekmeler', () => {
  it('sekmeler: Açık kapatılanı ve hesaplanamayanı içermez; Bana atanan / İşaretli / Kapatılan', () => {
    const v = parseBulgular(BULGULAR)!
    expect(sekmedekiler(v.items, 'acik', 1).map((b) => b.kural)).toEqual(['teklifsiz', 'son-alim-pahali', 'faturasiz-30', 'en-ucuz-teklif', 'fiyat-endeksi'])
    expect(sekmedekiler(v.items, 'bana', 1).map((b) => b.kural)).toEqual(['faturasiz-30'])
    expect(sekmedekiler(v.items, 'isaretli', 1).map((b) => b.kural)).toEqual(['son-alim-pahali'])
    expect(sekmedekiler(v.items, 'kapatilan', 1).map((b) => b.kural)).toEqual(['kardes-firma'])
  })
  it('bozuk gövde: null (uydurma yok)', () => {
    expect(parseBulgular({})).toBeNull()
    expect(parseBulgular(null)).toBeNull()
  })
})

describe('Bulgular ekranı', () => {
  it('T10C: aile = sekme (sayı kendi biriminde, aileler toplanmaz); liste sunucu sırasında; tutarsız bulgu "veri yok" + kur yok; endeks tutar değil; hesaplanamayan 0 demez', async () => {
    mockServer(handler(ADMIN))
    renderApp('/bulgular')
    const satir = await screen.findByTestId('sekme-satiri')
    const sekme = (ad: string) => within(satir).getByRole('tab', { name: new RegExp(`^${ad}`) })
    await waitFor(() => expect(sekme('Fazla ödeme')).toHaveTextContent('2 bulgu'))
    expect(sekme('Fazla ödeme')).toHaveAttribute('aria-selected', 'true')
    expect(sekme('Süreç')).toHaveTextContent('1 bulgu')
    expect(sekme('Açık tutar')).toHaveTextContent('1 bulgu')
    expect(sekme('Nakit')).toHaveTextContent('veri yok')        // bu ailede kural yok → 0 yazılmaz
    expect(screen.getByRole('radio', { name: 'Açık' })).toHaveAttribute('aria-checked', 'true')
    // Fazla ödeme: açık bulgular sunucu sırasında; tutarı bilinmeyen "veri yok" + kur yok
    // (i) düğmeleri (mesaj18 satır dayanağı) ve sütun filtresi hunileri (Mesaj 30) başlık değildir
    const basliklar = () =>
      within(screen.getByRole('grid', { name: 'Bulgular' }))
        .getAllByRole('button')
        .filter((b) => !b.classList.contains('dui-bilgi__btn') && !b.classList.contains('dui-tf-huni'))
        .map((b) => b.textContent)
    expect(basliklar()).toEqual(['Son alıma göre pahalı alınan kalemler', 'Başlık en-ucuz-teklif'])
    expect(screen.getByText(/kur yok 4/)).toBeInTheDocument()
    expect(screen.getByTestId('bulgu-cumle')).toHaveTextContent('Fazla ödeme: 2 açık bulgu')
    // ailenin hesaplanamayan kuralları bulgu ayrıntısında: neden yazılı, sayı yok
    await userEvent.click(screen.getByTestId('bulgu-ayrinti'))
    const kart = await screen.findByTestId('bulgu-uretmeyen')
    expect(within(kart).getByText('Onay sınırı ayarlanmamış')).toBeInTheDocument()
    expect(within(kart).getByText('kapsam dışı')).toBeInTheDocument()
    expect(within(kart).getByText('kilitli')).toBeInTheDocument()
    // Süreç: kontrol dışı tutar ayrı aile, kendi cümlesi
    await userEvent.click(sekme('Süreç'))
    await waitFor(() => expect(basliklar()).toEqual(['Teklif alınmadan harcanan tutar']))
    expect(screen.getByTestId('bulgu-cumle')).toHaveTextContent('183,2')
    // Fiyat endeksi: endeks tutar değil
    await userEvent.click(sekme('Fiyat endeksi'))
    expect(await screen.findByText('endeks · tutar değil')).toBeInTheDocument()
  })

  it('Kapalı durumu yalnız kapatılanı gösterir; Tümü bulgu üretmeyen kuralı da listeler', async () => {
    mockServer(handler(ADMIN))
    renderApp('/bulgular')
    fireEvent.click(await screen.findByRole('radio', { name: 'Kapalı' }))
    expect(await screen.findByRole('button', { name: 'Başlık kardes-firma' })).toBeInTheDocument()
    expect(screen.getByTestId('aralik')).toHaveTextContent('1,5–3,0 Mn')   // Fiyat ekranının alt–üst sınırı
    expect(screen.queryByRole('button', { name: 'Başlık faturasiz-30' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Son alıma göre pahalı alınan kalemler' })).toBeNull()
    fireEvent.click(screen.getByRole('radio', { name: 'Tümü' }))
    expect(await screen.findByRole('button', { name: 'Başlık hep-en-ucuz' })).toBeInTheDocument()
  })

  it('?bulgu= çekmeceyi açar: Kanıt kaçışlı metin, kur yok satırı, ERP notu; kapatma nedeni zorunlu ve POST kapsamla', async () => {
    const { calls } = mockServer(handler(ADMIN))
    renderApp('/bulgular?yil=2025&bulgu=son-alim-pahali')
    const cek = await screen.findByRole('dialog')
    // Tur 36-D (m25-bulgu-r): kanıt kayıtları Kayıtlar sekmesinde, başlıkta gerçek toplam (sessiz "N kayıt daha" yok)
    const kayitlar = within(cek).getByRole('tab', { name: /^Kayıtlar/ })
    expect(kayitlar).toHaveTextContent('516')
    expect(within(cek).getByText(/ERP'ye hiçbir şey yazılmaz/)).toBeInTheDocument()
    fireEvent.click(kayitlar)
    expect(within(cek).getByRole('button', { name: 'Ürün <b>A</b>' })).toBeInTheDocument()   // HTML olarak basılmaz
    // mesaj18: tablo satırında alt bilgi (i) içinde — metin aynen
    expect(bilgiMetni(cek)).toContain('Ted X')
    expect(cek.querySelector('b')).toBeNull()
    expect(within(cek).getByText('kur yok')).toBeInTheDocument()
    expect(within(cek).getAllByText('516').length).toBeGreaterThanOrEqual(2)   // sekme rozeti + liste başlığı (2 / 516)
    expect(within(cek).queryByText(/kayıt daha/)).toBeNull()
    fireEvent.click(within(cek).getByRole('tab', { name: /^Kanıt/ }))
    fireEvent.click(within(cek).getByRole('button', { name: 'İşareti kaldır' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
    const post = calls.find((c) => c.method === 'POST')!
    expect(post.path).toBe('/api/bulgular/eylem')
    expect(post.search).toContain('year=2025')
    expect(post.body).toEqual({ kural: 'son-alim-pahali', eylem: 'isareti_kaldir' })
    fireEvent.click(within(cek).getByRole('button', { name: 'Kapat' }))
    const dlg = await screen.findByRole('dialog', { name: 'Bulguyu kapat' })
    const onay = within(dlg).getAllByRole('button', { name: 'Kapat' }).at(-1)!
    expect(onay).toBeDisabled()
    const sec = within(dlg).getByLabelText('Kapatma nedeni')
    expect([...(sec as HTMLSelectElement).options].map((o) => o.textContent)).toEqual(['Seçin', 'beklenen (kur, sözleşme)', 'veri hatası', 'incelendi, işlem yok'])
    fireEvent.change(sec, { target: { value: 'veri_hatasi' } })
    fireEvent.click(onay)
    await waitFor(() => expect(calls.filter((c) => c.method === 'POST')).toHaveLength(2))
    expect(calls.filter((c) => c.method === 'POST')[1]!.body).toEqual({ kural: 'son-alim-pahali', eylem: 'kapat', neden: 'veri_hatasi' })
  })

  it('Ata: listede yalnız kısıtsız kullanıcılar (firma kısıtlı / sütun kurallı yok); POST seçilen kimlikle', async () => {
    const { calls } = mockServer(handler(ADMIN))
    renderApp('/bulgular?yil=2025&bulgu=son-alim-pahali')
    const cek = await screen.findByRole('dialog')
    fireEvent.click(within(cek).getByRole('button', { name: 'Ata' }))
    const dlg = await screen.findByRole('dialog', { name: 'Bulguyu ata' })
    const sec = within(dlg).getByLabelText('Atanacak kişi') as HTMLSelectElement
    await waitFor(() => expect([...sec.options].map((o) => o.textContent)).toEqual(['Seçin', 'admin', 'murat']))
    fireEvent.change(sec, { target: { value: '9' } })
    fireEvent.click(within(dlg).getAllByRole('button', { name: 'Ata' }).at(-1)!)
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
    expect(calls.find((c) => c.method === 'POST')!.body).toEqual({ kural: 'son-alim-pahali', eylem: 'ata', atanan_id: 9 })
  })

  it('kanıt satırı ilgili çekmeceyi İKİNCİ YUVADA açar — bulgu çekmecesi kök kalır (Tur 37-P2)', async () => {
    mockServer(handler(ADMIN))
    renderApp('/bulgular?bulgu=son-alim-pahali')
    const cek = await screen.findByRole('dialog')
    fireEvent.click(within(cek).getByRole('tab', { name: /^Kayıtlar/ }))
    fireEvent.click(within(cek).getByRole('button', { name: 'Ürün <b>A</b>' }))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('cekmece=kalem%3A7'))
    expect(screen.getByTestId('location')).toHaveTextContent('bulgu=son-alim-pahali')
    await waitFor(() => expect(document.querySelectorAll('.dui-drawer')).toHaveLength(2))
    // kök (DOM başında) bulgu çekmecesi
    expect(within(document.querySelectorAll<HTMLElement>('.dui-drawer')[0]!).getByRole('tablist', { name: 'Bulgu sekmeleri' })).toBeInTheDocument()
  })

  it('Geçmiş sekmesi: sistem kaydı ve silinmiş kullanıcı adı', async () => {
    mockServer(
      handler(ADMIN, BULGULAR, [
        { id: 2, ts: '2025-03-02 10:00:00', kullanici: null, sistem: true, eylem: 'yeni_veri', eylem_metni: 'yeni veride tekrar oluştu — yeniden açıldı', onceki_durum: 'kapatildi', yeni_durum: 'yeniden_acildi' },
        { id: 1, ts: '2025-03-01 10:00:00', kullanici: 'eski-kullanici', sistem: false, eylem: 'kapat', eylem_metni: 'kapattı', neden_metni: 'veri hatası', onceki_durum: 'acik', yeni_durum: 'kapatildi' },
      ]),
    )
    renderApp('/bulgular?bulgu=son-alim-pahali')
    const cek = await screen.findByRole('dialog')
    fireEvent.click(within(cek).getByRole('tab', { name: 'Geçmiş' }))
    expect(await within(cek).findByText('sistem')).toBeInTheDocument()
    expect(within(cek).getByText('eski-kullanici')).toBeInTheDocument()
    expect(within(cek).getByText('kapattı · veri hatası')).toBeInTheDocument()
    expect(within(cek).getByText('kapatıldı → yeniden açıldı')).toBeInTheDocument()
  })

  it('izleyici salt okur: eylem düğmesi yok', async () => {
    const { calls } = mockServer(handler(VIEWER as typeof ADMIN))
    renderApp('/bulgular?bulgu=son-alim-pahali')
    const cek = await screen.findByRole('dialog')
    expect(within(cek).getByText(/Yalnız yönetici işaretler/)).toBeInTheDocument()
    for (const ad of ['İşaretle', 'İşareti kaldır', 'Ata', 'Kapat', 'Yeniden aç']) expect(within(cek).queryByRole('button', { name: ad })).toBeNull()
    expect(calls.some((c) => c.method === 'POST')).toBe(false)
  })

  it('kısıtlı görünüm (denetim D3a B2): sekme, durum rozeti ve Geçmiş yok; not yazılı; geçmiş istenmez', async () => {
    const DURUM_NOTU = 'Bulgu durumu yönetici görünümünde izlenir'
    const kisitli = {
      ...BULGULAR,
      // sunucu kısıtlı görünümde durum alanlarını hiç döndürmez
      items: BULGULAR.items.map((x) => Object.fromEntries(Object.entries(x).filter(([k]) => !['durum', 'atanan', 'kapanis_nedeni'].includes(k)))),
      sayac: { bulgu: 6 },
      basis: { ...BULGULAR.basis, yazabilir: false, kisitli: true, durum_notu: DURUM_NOTU },
    }
    const v = parseBulgular(kisitli)!
    expect(v.kisitli).toBe(true)
    expect(v.durumNotu).toBe(DURUM_NOTU)
    const { calls } = mockServer(handler(VIEWER as typeof ADMIN, kisitli))
    renderApp('/bulgular?bulgu=son-alim-pahali')
    const cek = await screen.findByRole('dialog')
    expect(within(cek).getByText(DURUM_NOTU)).toBeInTheDocument()
    expect(within(cek).queryByRole('tab', { name: 'Geçmiş' })).toBeNull()
    for (const ad of ['İşaretle', 'İşareti kaldır', 'Ata', 'Kapat', 'Yeniden aç']) expect(within(cek).queryByRole('button', { name: ad })).toBeNull()
    // T10C: aile sekmeleri var, durum süzgeci (Açık · Atanan · Kapalı · Tümü) yok
    for (const ad of ['Açık', 'Atanan', 'Kapalı', 'Tümü']) expect(screen.queryByRole('radio', { name: ad })).toBeNull()
    expect(screen.getByRole('tab', { name: /^Fazla ödeme/ })).toHaveTextContent('3 bulgu')
    expect(screen.getByTestId('liste-alt-cubuk')).toHaveTextContent('3 bulgu')
    await userEvent.click(screen.getByTestId('bulgu-ayrinti'))
    expect(screen.getAllByText(new RegExp(DURUM_NOTU)).length).toBeGreaterThanOrEqual(2)   // bulgu ayrıntısı + çekmece
    expect(screen.queryByText('işaretli')).toBeNull()
    expect(screen.queryByText(/atandı/)).toBeNull()
    expect(screen.queryByText('açık')).toBeNull()
    expect(screen.getByTestId('bulgu-cumle')).not.toHaveTextContent('açık bulgu')
    // kapatılmış görünen bulgu kısıtlıda listede (durum bilinmez): kardeş firma da görünür
    expect(screen.getByRole('button', { name: 'Başlık kardes-firma' })).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/api/bulgular/gecmis')).toBe(false)
  })

  it('kanıt kesilmiş listeden seçildiyse yazılı (denetim D3a B1/B5)', async () => {
    const kesik = {
      ...BULGULAR,
      items: BULGULAR.items.map((b) =>
        b.kural === 'son-alim-pahali' ? { ...b, kanit: { ...b.kanit, toplam: 674, liste: 500, kesik: 'kanıt en eski 500 siparişten seçildi (Risk ekranı listesi)' } } : b,
      ),
    }
    mockServer(handler(ADMIN, kesik))
    renderApp('/bulgular?bulgu=son-alim-pahali')
    const cek = await screen.findByRole('dialog')
    expect(within(cek).getByRole('tab', { name: /^Kayıtlar/ })).toHaveTextContent('674')
    // Kanıt sekmesinde kesik notu yazılı
    expect(within(cek).getByText('kanıt en eski 500 siparişten seçildi (Risk ekranı listesi)')).toBeInTheDocument()
  })

  it('G4: "Excel’e aktar" /api/bulgular/excel — ekranın süzgeçleriyle birebir; kısıtlı görünümde de var', async () => {
    for (const [me, veri] of [
      [ADMIN, BULGULAR],
      [VIEWER as typeof ADMIN, { ...BULGULAR, basis: { ...BULGULAR.basis, yazabilir: false, kisitli: true } }],
    ] as const) {
      const { calls } = mockServer(handler(me, veri))
      const { unmount } = renderApp('/bulgular?yil=2025&firma=1')
      // Mesaj 40 (Tur 52 P1): Excel eylem çubuğunda, adı hep "Excel"
      const a = await waitFor(() => excelOgesi())
      const u = new URL(a.getAttribute('data-url') ?? '', 'http://localhost')
      expect(u.pathname).toBe('/api/bulgular/excel')
      expect(u.searchParams.get('year')).toBe('2025')
      const ekran = calls.find((c) => c.path === '/api/bulgular/')
      expect(u.search).toBe(ekran?.search)          // ekranla AYNI süzgeç (yıl, firma, alan)
      unmount()
    }
  })

  it('hiç hesaplanamayan seçim: "veri yok" uyarısı, 0 yazılmaz', async () => {
    const hepsi = {
      ...BULGULAR,
      items: BULGULAR.items.map((b) => ({ ...b, hesap: 'veri_yok', sayi: null, tutar_try: null, neden: 'bu seçimde sipariş yok' })),
      sayac: { acik: 0, bana_atanan: 0, isaretli: 0, kapatilan: 0 },
    }
    mockServer(handler(ADMIN, hepsi))
    renderApp('/bulgular?yil=2030')
    expect(await screen.findByText('Bu seçimde bulgu hesaplanamadı')).toBeInTheDocument()
  })
})

describe('Tur 23-B: bulgu çekmecesi çekmece yerleşimine girer (üst üste binmez)', () => {
  it('1920: sipariş çekmecesi açıkken bulgu çekmecesi AYNI yan yana satırda; toplam ≤ pencere − 600', async () => {
    const eski = window.innerWidth
    Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: 1920 })
    try {
      mockServer(handler(ADMIN))
      renderApp('/bulgular?bulgu=son-alim-pahali&cekmece=siparis:5')
      await waitFor(() => expect(document.querySelectorAll('.dui-drawer')).toHaveLength(2))
      expect(document.querySelectorAll('.dui-drawer-root')).toHaveLength(1)
      const satir = document.querySelector('.dui-drawer-root--yan .dui-drawer-row')!
      const katman = Array.from(document.querySelectorAll<HTMLElement>('.dui-drawer'))
      for (const k of katman) expect(satir.contains(k)).toBe(true)
      const ws = katman.map((k) => Number.parseFloat(k.style.getPropertyValue('--dui-drawer-w')))
      expect(ws.reduce((a, b) => a + b, 0)).toBeLessThanOrEqual(1920 - 600)
      // Tur 37-P: bulgu çekmecesi sayfadan açılır → KÖK (DOM başında, sağda sabit); bağlantıdaki sipariş ikinci yuvada
      expect(within(katman[0]!).getByRole('tablist', { name: 'Bulgu sekmeleri' })).toBeInTheDocument()
    } finally {
      Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: eski })
    }
  })
})

describe('kanıt satırı sipariş kimliği (firma + tip + no)', () => {
  it('sipariş satırı "firma · tip · no" gösterir, diğer satır değişmez', () => {
    const s = parseKanitSatir({ ad: '24', firma_kodu: '01', siparis_tipi: 'PO006', cekmece: { kind: 'siparis', id: 5 } })
    expect(s.ad).toBe('01 · PO006 · 24')
    expect(parseKanitSatir({ ad: 'Uyd Urun', cekmece: { kind: 'urun', id: 1 } }).ad).toBe('Uyd Urun')
  })
})

describe('Tur 63-C · Bulgular bekleme iskeleti ve tablo hücreleri', () => {
  it('ilk yanıt beklenirken ortak tablo iskeleti sekme panelinin DIŞINDA (panel içinde 0 px genişliğe büzülüyordu)', async () => {
    const { fetchMock } = mockServer(handler(ADMIN))
    // /api/bulgular/ hiç dönmez: ekran bekleme durumunda kalır
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) =>
      new URL(String(input), 'http://localhost').pathname === '/api/bulgular/' ? new Promise(() => {}) : fetchMock(input, init),
    )
    renderApp('/bulgular')
    const sk = (await screen.findByText('Bulgular yükleniyor')).closest('[data-layout="tablo"]')
    expect(sk).not.toBeNull()
    expect(sk!.closest('[role="tabpanel"]')).toBeNull()
    expect(screen.queryByRole('grid', { name: 'Bulgular' })).toBeNull()
  })

  it('Ölçü: sayı mono + birim bir parça, "kur yok N" ayrı rozet; Ekran · durum: bağlantı ve durum rozeti ayrı', async () => {
    mockServer(handler(ADMIN))
    renderApp('/bulgular')
    const grid = await screen.findByRole('grid', { name: 'Bulgular' })
    const satir = within(grid).getByRole('button', { name: 'Son alıma göre pahalı alınan kalemler' }).closest('[role="row"]') as HTMLElement
    const rozet = within(satir).getByText('kur yok 2').closest('.dui-badge')
    expect(rozet).not.toBeNull()
    const birim = within(satir).getByText('fazla ödeme')
    expect(birim.textContent).toBe('fazla ödeme')                       // birim metnine kur yok yapışmaz
    expect(within(satir).getByText('8,1 Mn')).toHaveClass('dui-num')
    expect(within(satir).getByRole('link', { name: 'Fiyat ›' })).toBeInTheDocument()
    expect(within(satir).getByText('işaretli').closest('.dui-badge')).not.toBeNull()
    // açık durum da düz metin değil, rozet
    const acik = within(grid).getByRole('button', { name: 'Başlık en-ucuz-teklif' }).closest('[role="row"]') as HTMLElement
    expect(within(acik).getByText('açık').closest('.dui-badge')).not.toBeNull()
  })
})
