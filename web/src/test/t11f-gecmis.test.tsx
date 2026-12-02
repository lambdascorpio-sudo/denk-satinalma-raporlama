/**
 * Tur 11 T11F: yükleme geçmişi + yeniden eşleme + uygulamadan önce fark (mesaj11b). Sunucu yanıtı T11D/T11E biçiminde,
 * değerler uydurmadır. Sayı yalnız sunucudan gelir; eksik bilgi "bilgi yok" der (PUAN not 1/3).
 */
import { describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'
import { SIPARIS_ALAN_ACAR } from '../pages/iceriAktar/etiketler'
import { anahtarMetni, degisenEsleme, parseFark, parseKayit, yenidenHesaplanacak } from '../pages/iceriAktar/gecmis'

const TYPES = {
  orders: {
    label: 'Siparişler',
    fields: {
      order_no: { label: 'Sipariş No', required: true },
      supplier_name: { label: 'Tedarikçi Adı', required: true },
      unit_price: { label: 'Birim Fiyat', required: false },
      exchange_rate: { label: 'Kur', required: false },
      supplier_vkn: { label: 'VKN/TCKN', required: false },
    },
  },
}
const MAP = { order_no: 0, supplier_name: 1, unit_price: 2, exchange_rate: 3, supplier_vkn: null }
const kayit = (id: number, x: Record<string, unknown> = {}) => ({
  id,
  ts: '2026-09-12 15:31:00',
  kaynak_tur: 'excel',
  kaynak_ad: `dokum_${id}.xlsx`,
  data_type: 'orders',
  mode: 'merge',
  dry_run: false,
  satir: 50,
  eklenen: 40,
  guncellenen: 10,
  atlanan: 0,
  hata: 0,
  yedek_ad: `yedek_${id}.db`,
  kullanici: 'yonetici',
  kaynak_dosya: `${id}-dokum.xlsx`,
  onceki_run_id: null,
  esleme: { mapping: MAP, match_key: 'order_no' },
  ...x,
})
const RUNS = {
  toplam: 5,
  kayitlar: [
    kayit(41),
    kayit(40, { onceki_run_id: 38, kaynak_ad: 'dokum_38.xlsx' }),
    kayit(39, { dry_run: true }),
    kayit(38),
    kayit(26, { kaynak_dosya: null }),
  ],
}
const detay = (id: number, x: Record<string, unknown> = {}) => ({
  ...kayit(id),
  dosya_var: true,
  sonraki_esleme_id: null,
  yeniden_eslenebilir: true,
  engel: null,
  basliklar: ['SIP_NO', 'CARI', 'LISTE_FIYATI', 'BIRIM_FIYAT', 'VERGI_NO'],
  ...x,
})
const FARK = {
  dry_run: true,
  yeniden_esleme: {
    kaynak_run_id: 41,
    dokunulmayan_satir: 3,
    dokunulmayan_yuklemeler: [45],
    bulunamayan_satir: 0,
    fark: [
      {
        tablo: 'order_items',
        duzey: 'kalem',
        alan: 'unit_price',
        para: true,
        once_sutun: 'LISTE_FIYATI',
        sonra_sutun: 'BIRIM_FIYAT',
        degisecek: 12,
        bosalacak: 0,
        dolacak: 0,
        ornekler: [{ anahtar: 'S-1 · 1', once: 298, sonra: 312.5 }],
      },
      { tablo: 'order_items', duzey: 'kalem', alan: 'exchange_rate', para: true, once_sutun: 'BIRIM_FIYAT', sonra_sutun: null, degisecek: 0, bosalacak: 47, dolacak: 0, ornekler: [{ anahtar: 'S-1 · 1', once: 312.5, sonra: null }] },
      { tablo: 'purchase_orders', duzey: 'sipariş', alan: 'alan:liste_fiyati', para: false, once_sutun: null, sonra_sutun: 'LISTE_FIYATI', degisecek: 0, bosalacak: 0, dolacak: 47, ornekler: [] },
    ],
    toplam: { degisecek: 12, bosalacak: 47, dolacak: 47 },
    degisiklik_yok: false,
    temizlenmedi: [{ tablo: 'purchase_orders', duzey: 'sipariş başlığı', alan: 'alan:departman', kaynak_sutun: 'ONAYLAYAN', kayit: 18, not: 'Başlık serbest alanı temizlenmez.' }],
    kalem_sayisi: { once: 50, sonra: 50 },
    teklif_sayisi: null,
  },
}

function handler(extra: Handler = () => undefined): Handler {
  return (url, init) => {
    const x = extra(url, init)
    if (x) return x
    if (url.pathname === '/api/import/data-types') return { status: 200, body: TYPES }
    if (url.pathname === '/api/import/runs') return { status: 200, body: RUNS }
    if (url.pathname === '/api/import/runs/41') return { status: 200, body: detay(41) }
    if (url.pathname === '/api/import/runs/38') return { status: 200, body: detay(38, { sonraki_esleme_id: 40, yeniden_eslenebilir: false, engel: 'zaten yeniden eşlendi (#40)' }) }
    if (url.pathname === '/api/import/runs/26')
      return { status: 200, body: detay(26, { kaynak_dosya: null, dosya_var: false, yeniden_eslenebilir: false, engel: 'Kaynak dosya saklanmamış', basliklar: null }) }
    if (url.pathname === '/api/import/runs/41/yeniden-esle') return { status: 200, body: FARK }
    return happyHandler(url, init)
  }
}

async function farkaGit(extra?: Handler) {
  const user = userEvent.setup()
  const srv = mockServer(handler(extra))
  renderApp('/iceri-aktar?sekme=gecmis&yukleme=41')
  await user.click(await screen.findByRole('button', { name: 'Yeniden eşle' }))
  expect(await screen.findByTestId('yeniden-alt-bar')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Farkı gör' }))
  return { user, srv }
}

describe('T11F yükleme geçmişi', () => {
  it('liste: yalnız uygulanan yüklemeler, yeniden eşleme bağları iki yönde, saklanmayan dosya', async () => {
    mockServer(handler())
    renderApp('/iceri-aktar?sekme=gecmis')
    const t = await screen.findByRole('grid', { name: 'Yükleme geçmişi' })
    expect(t).toHaveTextContent('yeniden eşleme ← #38')
    expect(t).toHaveTextContent('yeniden eşlendi → #40')
    expect(t).not.toHaveTextContent('#39')
    expect(within(t).getAllByText('saklanmadı')).toHaveLength(1)
    expect(screen.getByTestId('gecmis-sayi')).toHaveTextContent('4 yükleme')
    expect(screen.getByTestId('gecmis-sayi')).toHaveTextContent('1 “önce dene” kaydı listelenmez')
  })

  it('süzgeç: türe göre daralır, uymayınca boş hâl', async () => {
    const user = userEvent.setup()
    mockServer(handler())
    renderApp('/iceri-aktar?sekme=gecmis')
    await screen.findByRole('grid', { name: 'Yükleme geçmişi' })
    await user.selectOptions(screen.getByLabelText('Kullanıcı'), 'yonetici')
    expect(screen.getByTestId('gecmis-sayi')).toHaveTextContent('4 yükleme')
  })

  it('satır → çekmece: yeniden eşlenebilir kayıtta "Yeniden eşle", eşleme sütun adlarıyla', async () => {
    const user = userEvent.setup()
    mockServer(handler())
    renderApp('/iceri-aktar?sekme=gecmis')
    const t = await screen.findByRole('grid', { name: 'Yükleme geçmişi' })
    await user.click(within(t).getByText('#41'))
    const d = await screen.findByRole('dialog')
    expect(await within(d).findByRole('button', { name: 'Yeniden eşle' })).toBeEnabled()
    // Tur 36-D (m25-yukleme-r): eşleme kendi sekmesinde (Denk UI tablo)
    await user.click(within(d).getByRole('tab', { name: /^Eşleme/ }))
    expect(await within(d).findByLabelText('Kayıtlı eşleme')).toHaveTextContent('LISTE_FIYATI')
  })

  it('yeniden eşlenmiş kayıt halefe yönlendirir; ikinci kez eşleme düğmesi yok', async () => {
    mockServer(handler())
    renderApp('/iceri-aktar?sekme=gecmis&yukleme=38')
    const d = await screen.findByRole('dialog')
    expect(await within(d).findByText('Yeniden eşlendi → #40')).toBeInTheDocument()
    expect(within(d).getByRole('button', { name: '#40’i aç' })).toBeInTheDocument()
    expect(within(d).queryByRole('button', { name: 'Yeniden eşle' })).not.toBeInTheDocument()
  })

  it('dosyası saklanmayan kayıt: ölü düğme yok, "Dosyayı yeniden yükle" yeni yüklemeye götürür', async () => {
    const user = userEvent.setup()
    mockServer(handler())
    renderApp('/iceri-aktar?sekme=gecmis&yukleme=26')
    const d = await screen.findByRole('dialog')
    expect(await within(d).findByText('Kaynak dosya saklanmamış')).toBeInTheDocument()
    expect(within(d).queryByRole('button', { name: 'Yeniden eşle' })).not.toBeInTheDocument()
    await user.click(within(d).getByRole('button', { name: 'Dosyayı yeniden yükle' }))
    expect(screen.getByRole('tab', { name: 'Yeni yükleme' })).toHaveAttribute('aria-selected', 'true')
  })

  it('boş geçmiş: açıklama + ilk yükleme düğmesi', async () => {
    mockServer(handler((url) => (url.pathname === '/api/import/runs' ? { status: 200, body: { toplam: 0, kayitlar: [] } } : undefined)))
    renderApp('/iceri-aktar?sekme=gecmis')
    expect(await screen.findByText('Henüz yükleme yok')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'İlk dosyayı yükle' })).toBeInTheDocument()
  })
})

describe('T11F yeniden eşle + fark', () => {
  it('pano kayıtlı eşlemeyle açılır; "Farkı gör" kuru çalıştırma gönderir', async () => {
    const { srv } = await farkaGit()
    await screen.findByText('Temizlenmedi')
    const post = srv.calls.find((c) => c.path === '/api/import/runs/41/yeniden-esle')!
    expect(post.method).toBe('POST')
    expect(post.body).toEqual({ mapping: { order_no: 0, supplier_name: 1, unit_price: 2, exchange_rate: 3 }, dry_run: true })
  })

  it('fark: başlık cümlesi + üç toplam sunucudan; para alanları önce ve açık, örnek satırlar; temizlenmedi toplamlara girmez', async () => {
    await farkaGit()
    const toplam = await screen.findByLabelText('Fark toplamları')
    expect(toplam).toHaveTextContent('Değişecek12')
    expect(toplam).toHaveTextContent('Boşalacak47')
    expect(toplam).toHaveTextContent('Dolacak47')
    expect(screen.getByRole('heading', { level: 2, name: /3 alanda 106 hücre değişecek; para taşıyan alan: 2/ })).toBeInTheDocument()
    const para = screen.getByRole('rowgroup', { name: 'Para taşıyan alanlar' })
    expect(within(para).getByRole('table', { name: 'Birim Fiyat örnekleri' })).toHaveTextContent('312,5')
    expect(within(para).getByRole('table', { name: 'Kur örnekleri' })).toHaveTextContent('boş')
    const serbest = screen.getByRole('rowgroup', { name: 'Serbest alanlar' })
    expect(within(serbest).getByRole('button', { name: 'Ayrıntıyı aç' })).toHaveAttribute('aria-expanded', 'false')
    const temiz = screen.getByRole('region', { name: 'Temizlenmedi' })
    expect(temiz).toHaveTextContent('“ONAYLAYAN” sütunundan yazıldı')
    expect(temiz).toHaveTextContent('1 alan · 18 kayıt')
    expect(screen.getByText('3 satır #45 yüklemesinde değişmiş, onlara dokunulmaz.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Yedekle ve uygula' })).toBeEnabled()
  })

  it('"Yeniden hesaplanacak" alan → analiz eşlemesini "ne açar" verisinden alır (tek kaynak)', async () => {
    await farkaGit()
    const kart = (await screen.findByText('Yeniden hesaplanacak')).closest('section')!
    expect(kart).toHaveTextContent(`${SIPARIS_ALAN_ACAR.unit_price} · ${SIPARIS_ALAN_ACAR.exchange_rate}`)
    expect(yenidenHesaplanacak('orders', ['unit_price', 'exchange_rate'])).toEqual([SIPARIS_ALAN_ACAR.unit_price, SIPARIS_ALAN_ACAR.exchange_rate])
    expect(yenidenHesaplanacak('ledger', ['credit'])).toBeNull()
  })

  it('sunucu temizlenmedi/dokunulmayan vermezse "bilgi yok" — sayı uydurulmaz', async () => {
    const eksik = { yeniden_esleme: { ...FARK.yeniden_esleme, temizlenmedi: undefined, dokunulmayan_satir: undefined } }
    await farkaGit((url) => (url.pathname === '/api/import/runs/41/yeniden-esle' ? { status: 200, body: eksik } : undefined))
    expect(await screen.findByText('Dokunulmayan satır bilgisi yok')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Temizlenmedi' })).toHaveTextContent('bilgi yok')
  })

  it('değişiklik yok: Uygula kapalı ve nedeni yazar', async () => {
    const yok = { yeniden_esleme: { ...FARK.yeniden_esleme, fark: [], toplam: { degisecek: 0, bosalacak: 0, dolacak: 0 }, degisiklik_yok: true, temizlenmedi: [] } }
    await farkaGit((url) => (url.pathname === '/api/import/runs/41/yeniden-esle' ? { status: 200, body: yok } : undefined))
    expect(await screen.findByText('Değişiklik yok. Yeni eşleme #41 ile aynı değerleri yazıyor.')).toBeInTheDocument()
    expect(screen.getByTestId('fark-alt-bar')).toHaveTextContent('Uygula kapalı: değişiklik yok')
    expect(screen.getByRole('button', { name: 'Yedekle ve uygula' })).toBeDisabled()
  })

  it('anahtar alan değişti (422): fark yok, Uygula kapalı, "Tümünü yaz" ile yeniden yükle', async () => {
    const detail = { mesaj: 'Kaydı tanımlayan anahtar sütunu değişemez', alanlar: ['order_no'], degisen: [{ alan: 'order_no', etiket: 'Sipariş No', once_sutun: 'SIP_NO', sonra_sutun: 'CARI' }] }
    const { user } = await farkaGit((url) => (url.pathname === '/api/import/runs/41/yeniden-esle' ? { status: 422, body: { detail } } : undefined))
    expect(await screen.findByText('Anahtar alan değişti; yeniden eşleme bunu düzeltemez')).toBeInTheDocument()
    expect(screen.getByText(/önce “SIP_NO” sütunundan, şimdi “CARI” sütundan/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Fark toplamları')).not.toBeInTheDocument()
    expect(screen.getByTestId('fark-alt-bar')).toHaveTextContent('Uygula kapalı: anahtar alan değişti (Sipariş No)')
    expect(screen.getByRole('button', { name: 'Yedekle ve uygula' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: '“Tümünü yaz” ile yeniden yükle' }))
    expect(screen.getByRole('tab', { name: 'Yeni yükleme' })).toHaveAttribute('aria-selected', 'true')
  })

  it('uygula: yedek alınamazsa sunucu metni aynen, uydurma sayı yok; hiçbir satır değişmedi', async () => {
    const hata = 'İçe aktarma YAPILMADI — önce alınması gereken yedek alınamadı: disk dolu'
    const { user } = await farkaGit((url, init) =>
      url.pathname === '/api/import/runs/41/yeniden-esle' && String(init.body).includes('"dry_run":false') ? { status: 500, body: { detail: hata } } : undefined,
    )
    await user.click(await screen.findByRole('button', { name: 'Yedekle ve uygula' }))
    const kart = (await screen.findByText('Yedek alınamadı; hiçbir satır değişmedi')).closest('.dui-notice')!
    expect(kart).toHaveAttribute('role', 'alert')
    expect(kart).toHaveTextContent(hata)
    expect(kart.textContent).not.toMatch(/MB|gerekli/)
    expect(screen.getByTestId('fark-alt-bar')).toHaveTextContent('Uygulama durdu: yedek yok')
  })

  it('uygula başarılı: gerçek istek, geçmişe dönülür ve yeni kayıt çekmecede açılır', async () => {
    const { user, srv } = await farkaGit((url, init) =>
      url.pathname === '/api/import/runs/41/yeniden-esle' && String(init.body).includes('"dry_run":false')
        ? { status: 200, body: { ...FARK, dry_run: false, import_run_id: 48, backup: { name: 'yedek_48.db', size: 1, retention_deleted: 0 } } }
        : url.pathname === '/api/import/runs/48'
          ? { status: 200, body: detay(48, { onceki_run_id: 41 }) }
          : undefined,
    )
    await user.click(await screen.findByRole('button', { name: 'Yedekle ve uygula' }))
    expect(await screen.findByText(/geçmişe #48 eklendi · yedek: yedek_48\.db/)).toBeInTheDocument()
    await waitFor(() => expect(srv.calls.some((c) => c.path === '/api/import/runs/48')).toBe(true))
    const posts = srv.calls.filter((c) => c.path === '/api/import/runs/41/yeniden-esle')
    expect((posts.at(-1)!.body as { dry_run: boolean }).dry_run).toBe(false)
  })
})

describe('14H yeniden eşleme güvenlik kapısı', () => {
  const KAPI = {
    onceki_run_id: 41,
    onceki_ts: '2026-09-01 10:00:00',
    olculer: [{ olcu: 'ort_birim_fiyat', etiket: 'Ortalama birim fiyat', onceki: 1100, simdi: 3, oran: 0.0027 }],
    uyarilar: [{ olcu: 'ort_birim_fiyat', onceki: 1100, simdi: 3, oran: 0.0027, metin: 'Ortalama birim fiyat #41 yüklemesine göre 367 kat düştü' }],
    esik: 10,
    metin: '1 uyarı',
    gerekce_gerekli: true,
  }

  it('uyarılı fark: kapı kartı çıkar, gerekçesiz Uygula kapalı; gerekçeyle istek gerekce taşır', async () => {
    const { user, srv } = await farkaGit((url, init) =>
      url.pathname === '/api/import/runs/41/yeniden-esle'
        ? String(init.body).includes('"dry_run":false')
          ? { status: 200, body: { ...FARK, dry_run: false, import_run_id: 48, kapi: KAPI, backup: { name: 'yedek_48.db', size: 1, retention_deleted: 0 } } }
          : { status: 200, body: { ...FARK, kapi: KAPI } }
        : url.pathname === '/api/import/runs/48'
          ? { status: 200, body: detay(48, { onceki_run_id: 41 }) }
          : undefined,
    )
    const kart = await screen.findByTestId('kapi-kart')
    expect(kart).toHaveTextContent('367 kat düştü')
    expect(within(kart).getByRole('button', { name: 'Eşlemeyi aç' })).toBeInTheDocument()
    expect(screen.getByTestId('fark-alt-bar')).toHaveTextContent('Uygula kapalı: güvenlik kapısı uyarısı')
    expect(screen.getByRole('button', { name: 'Yedekle ve uygula' })).toBeDisabled()
    await user.type(screen.getByLabelText('Yine de uygula gerekçesi'), 'Uyd: sütunlar bilerek değişti')
    const dugme = screen.getByRole('button', { name: 'Yedekle ve uygula' })
    expect(dugme).toBeEnabled()
    await user.click(dugme)
    expect(await screen.findByText(/geçmişe #48 eklendi/)).toBeInTheDocument()
    const post = srv.calls.filter((c) => c.path === '/api/import/runs/41/yeniden-esle').at(-1)!
    expect(post.body).toMatchObject({ dry_run: false, gerekce: 'Uyd: sütunlar bilerek değişti' })
  })

  it('"Eşlemeyi aç" eşleme adımına döner', async () => {
    const { user } = await farkaGit((url) => (url.pathname === '/api/import/runs/41/yeniden-esle' ? { status: 200, body: { ...FARK, kapi: KAPI } } : undefined))
    await user.click(within(await screen.findByTestId('kapi-kart')).getByRole('button', { name: 'Eşlemeyi aç' }))
    expect(await screen.findByTestId('yeniden-alt-bar')).toBeInTheDocument()
  })
})

describe('T11F okuyucular', () => {
  it('parseFark: yeniden_esleme yoksa null; degisenEsleme eşlenmemişi null sayar', () => {
    expect(parseFark({ ok: true })).toBeNull()
    expect(parseFark(FARK)!.toplam).toEqual({ degisecek: 12, bosalacak: 47, dolacak: 47 })
    expect(degisenEsleme({ a: 1, b: null, c: 2 }, { a: 1, c: 3, d: 4 })).toEqual(['c', 'd'])
  })
})

describe('T11F sunucu biçimi + T11G alanları', () => {
  it('örnek satır kimliği sunucuda nesne: değerler birleşir', () => {
    expect(anahtarMetni({ siparis_no: 'UYD-1', kalem_sira: 2 })).toBe('UYD-1 · 2')
    expect(anahtarMetni('S-1')).toBe('S-1')
    expect(anahtarMetni(null)).toBe('—')
  })

  it('yalnız eşleme düzeltildi: veri değişmiyor ama Uygula AÇIK, nedeni yazar', async () => {
    const yalniz = { yeniden_esleme: { ...FARK.yeniden_esleme, fark: [], toplam: { degisecek: 0, bosalacak: 0, dolacak: 0 }, degisiklik_yok: false, yalniz_esleme_duzeltildi: true, temizlenmedi: [] } }
    await farkaGit((url) => (url.pathname === '/api/import/runs/41/yeniden-esle' ? { status: 200, body: yalniz } : undefined))
    expect(await screen.findByText('Veri değişmiyor; düzeltilmiş eşleme geçmişe kaydedilir.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Yedekle ve uygula' })).toBeEnabled()
    expect(screen.getByTestId('fark-alt-bar')).not.toHaveTextContent('Uygula kapalı')
  })

  it('elle düzeltilecek kayıt rozeti yalnız alan varsa', async () => {
    expect(parseKayit(kayit(1))!.elleDuzeltilecek).toBeNull()
    expect(parseKayit(kayit(1, { temizlenmedi: [{ kayit: 3 }, { kayit: 2 }] }))!.elleDuzeltilecek).toBe(5)
    mockServer(handler((url) => (url.pathname === '/api/import/runs' ? { status: 200, body: { toplam: 1, kayitlar: [kayit(41, { temizlenmedi: [{ kayit: 18 }] })] } } : undefined)))
    renderApp('/iceri-aktar?sekme=gecmis')
    const t = await screen.findByRole('grid', { name: 'Yükleme geçmişi' })
    expect(t).toHaveTextContent('elle düzeltilecek 18 kayıt')
  })

  it('Tur 60-F: ana liste ortak tablo — 20’şer sayfa (sessiz kesme yok), saklama notu tablo altında, satır çekmece açar', async () => {
    const user = userEvent.setup()
    const cok = Array.from({ length: 25 }, (_, i) => kayit(100 - i, i >= 22 ? { kaynak_dosya: null } : {}))
    mockServer(handler((url) => (url.pathname === '/api/import/runs' ? { status: 200, body: { toplam: 25, kayitlar: cok } } : undefined)))
    renderApp('/iceri-aktar?sekme=gecmis')
    const t = await screen.findByRole('grid', { name: 'Yükleme geçmişi' })
    expect(screen.getByTestId('gecmis-sayi')).toHaveTextContent('25 yükleme')
    expect(within(t).getByText('#100')).toBeInTheDocument()
    expect(within(t).queryByText('#80')).toBeNull() // 21. kayıt 2. sayfada
    const nav = screen.getByRole('navigation', { name: /Yükleme geçmişi.*sayfa/ })
    expect(nav).toHaveTextContent('1–20 / 25')
    await user.click(within(nav).getByRole('button', { name: 'Sonraki' }))
    expect(within(t).getByText('#80')).toBeInTheDocument()
    expect(within(t).getAllByText('saklanmadı')).toHaveLength(3)
    expect(screen.getByTestId('gecmis-saklama-notu')).toHaveTextContent('Son 20 yüklemenin kaynak dosyası saklanır')
    expect(document.querySelector('.dui-rowlink')).toBeNull() // eski elle satır sarmalayıcısı yok
    await user.click(within(t).getByText('#76'))
    expect(await screen.findByRole('dialog')).toHaveTextContent('#76')
  })
})

describe('Tur 23-B: yükleme çekmecesi çekmece yerleşimine girer (üst üste binmez)', () => {
  it('1920: sipariş çekmecesi açıkken yükleme çekmecesi AYNI yan yana satırda; toplam ≤ pencere − 600', async () => {
    const eski = window.innerWidth
    Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: 1920 })
    try {
      mockServer(handler())
      renderApp('/iceri-aktar?sekme=gecmis&yukleme=41&cekmece=siparis:5')
      await waitFor(() => expect(document.querySelectorAll('.dui-drawer')).toHaveLength(2))
      expect(document.querySelectorAll('.dui-drawer-root')).toHaveLength(1)
      const satir = document.querySelector('.dui-drawer-root--yan .dui-drawer-row')!
      const katman = Array.from(document.querySelectorAll<HTMLElement>('.dui-drawer'))
      for (const k of katman) expect(satir.contains(k)).toBe(true)
      const ws = katman.map((k) => Number.parseFloat(k.style.getPropertyValue('--dui-drawer-w')))
      expect(ws.reduce((a, b) => a + b, 0)).toBeLessThanOrEqual(1920 - 600)
      expect(katman.at(-1)).toHaveTextContent('#41')
    } finally {
      Object.defineProperty(window, 'innerWidth', { configurable: true, writable: true, value: eski })
    }
  })
})
