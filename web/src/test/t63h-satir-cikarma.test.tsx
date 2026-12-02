import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { ADMIN, COMPANIES, mockServer, renderApp, type Handler } from './harness'
import { ChangeTotals } from '../ui'
import { aciklamaHatasi, cikarmaKilidi, etkiHucreleri, haricOku, haricYetkiOku, satirHedefi, type HaricOlcum } from '../pages/raporlar/haric'

/**
 * Tur 63-H (Mesaj 41 A–F) — rapordan satır çıkarma arayüzü: işaret HER ZAMAN (başlık + Dayanak), not önce → sonra +
 * 8'er sayfa liste, Geri al + UndoNotice, diyalog doğrulaması, yetki kilitleri (kapalı eylem gizlenmez), gizli not izleyici
 * görünümü, tüm satırlar çıkınca "veri yok" (0 ASLA). Sayılar uydurma fixture.
 */
const ok = (body: unknown) => ({ status: 200, body })

const KATALOG = {
  tabanlar: [{ key: 'urun', title: 'Ürün', kilitli: null }],
  boyutlar: [{ dim: 'firma', title: 'Firma', source: 'standart' }],
  olculer: [
    { key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para', kilitli: null },
    { key: 'kalem_sayisi', title: 'Kalem sayısı', additive: true, bicim: 'sayi', kilitli: null },
  ],
  yetki_notu: 'alıcının veri yetkisiyle',
}
const OLCUM = (k: number, s: number, t: number | null) => ({
  kalem: k,
  siparis: s,
  tutar: t,
  agirlik_kg: t === null ? null : 312400,
  miktar: [
    { birim: 'ADET', deger: t === null ? null : 31250, n: 3, kalem: 3 },
    { birim: 'KG', deger: 48200, n: 1, kalem: 1 },
  ],
  olculer: { harcama: t },
})
const satirH = (id: string, ne: string, kaynak: 'rapor' | 'kural' = 'rapor') => ({
  id,
  kaynak,
  ne,
  duzey: 'urun',
  duzey_adi: 'ürün',
  hedef: Number(id.replace(/\D/g, '')) || 99,
  neden: 'yillik_anlasma',
  neden_adi: 'Yıllık anlaşma',
  aciklama: 'Yıllık anlaşmayla alınıyor, teklif toplanmıyor.',
  kim: 'Uydurma Kişi',
  ne_zaman: '2026-10-15 09:05:00',
  kapsam: kaynak === 'kural' ? 'Kalıcı kural' : 'Yalnız bu rapor',
  geri_alinabilir: kaynak !== 'kural',
  etki: { kalem: 64, siparis: 22, siparis_kismi: 0, tutar: 2140000, agirlik_kg: 195000 },
})
function blok(o: { adet?: number; satirlar?: unknown[] | null; gizli?: boolean; tumu?: boolean; ipucu?: string } = {}) {
  const satirlar = o.satirlar === undefined ? [satirH('h14', 'E-PAL palet 1200×800')] : o.satirlar
  return {
    adet: o.adet ?? (satirlar ? satirlar.length : 3),
    rozet: `${o.adet ?? (satirlar ? satirlar.length : 3)} satır çıkarıldı`,
    rapor_adet: 1,
    kural_adet: 0,
    not_gizli: o.gizli ?? false,
    kayit: { kalem: o.tumu ? 0 : 329, siparis: o.tumu ? 0 : 140 },
    dayanak: { kalem: { once: 412, sonra: o.tumu ? 0 : 329 }, siparis: { once: 168, sonra: o.tumu ? 0 : 140 }, metin: o.tumu ? '0 / 412 kalem · 0 / 168 sipariş' : '329 / 412 kalem · 140 / 168 sipariş' },
    tumu_cikarildi: o.tumu ?? false,
    veri_yok: o.tumu ? 'Tüm satırlar rapordan çıkarıldı — veri yok (0 değil).' : null,
    ...(satirlar ? { once: OLCUM(412, 168, 18420000), sonra: o.tumu ? OLCUM(0, 0, null) : OLCUM(329, 140, 15684000), satirlar } : {}),
    ...(o.ipucu ? { ipucu: o.ipucu } : {}),
    kural: 'çıkarılan satırlar hesaba girmeden önce süzülür',
  }
}
const YETKI = (p: Partial<{ cikarabilir: boolean; neden: string | null; kural_kurabilir: boolean; kural_neden: string | null; not_degistirebilir: boolean }> = {}) => ({
  cikarabilir: true,
  neden: null,
  kural_kurabilir: false,
  kural_neden: 'Kalıcı kuralı yalnız yönetici kurar',
  not_degistirebilir: true,
  duzey: 'urun',
  kalem_de: true,
  nedenler: [
    { anahtar: 'yillik_anlasma', ad: 'Yıllık anlaşma' },
    { anahtar: 'depozitolu_iade', ad: 'Depozitolu iade' },
    { anahtar: 'ek_maliyet', ad: 'Ek maliyet (nakliye/gümrük)' },
    { anahtar: 'diger', ad: 'Diğer' },
  ],
  aciklama_sinir: [10, 160],
  ...p,
})
function sonuc(h: unknown, yetki: unknown, tumu = false) {
  return {
    ad: 'Rapor',
    taban: { key: 'urun', title: 'Ürün' },
    sutunlar: [{ key: 'urun', title: 'Ürün', tur: 'text' }],
    gruplar: [],
    olculer: [{ key: 'harcama', title: 'Harcama (TRY, kur çevrimli)', additive: true, bicim: 'para' }],
    satirlar: tumu
      ? []
      : [
          { tur: 'satir', anahtar: 11, hucreler: { urun: 'Uydurma streç film' }, degerler: { harcama: 1_265_000 }, kalem: 31 },
          { tur: 'satir', anahtar: 12, hucreler: { urun: 'Uydurma koli' }, degerler: { harcama: 988_000 }, kalem: 27 },
        ],
    toplam: tumu ? { degerler: { harcama: null }, kalem: 0, siparis: 0, satir: 0 } : { degerler: { harcama: 15_684_000 }, kalem: 329, siparis: 140, satir: 2 },
    para_birimleri: [],
    uyarilar: [],
    haric: h,
    haric_yetki: yetki,
  }
}
function sunucu(o: { h: unknown; yetki: unknown; tumu?: boolean; mine?: boolean }): Handler {
  return (url, init) => {
    const p = url.pathname
    if (p === '/api/auth/me') return ok(ADMIN)
    if (p === '/api/analytics/companies') return ok(COMPANIES)
    if (p === '/api/raporlar/katalog') return ok(KATALOG)
    if (p === '/api/raporlar/calistir') return ok(sonuc(o.h, o.yetki, o.tumu))
    if (p === '/api/raporlar' && (init.method ?? 'GET') === 'GET')
      return ok([{ id: 7, name: 'Uydurma ürün raporu', taban: 'urun', owner: 'admin', mine: o.mine ?? true, shared: false, last_run_at: null, dropped: 0, tanim: { suzgec: { f: [], yil: null, firma: null }, siralama: { yon: 'azalan', alan: 'olcu:harcama' }, olculer: ['harcama'], gruplar: [], taban: 'urun' } }])
    if (p === '/api/raporlar/7/haric/onizleme') return ok({ kaydedilmedi: true, gidenler: [{ id: 'x', ne_gider: 'Uydurma koli ürününün bu rapordaki 27 kalemi' }], haric: blok({ satirlar: [{ ...satirH('x', 'Uydurma koli'), yeni: true }, satirH('h14', 'E-PAL palet 1200×800')] }) })
    if (p === '/api/raporlar/7/haric') return ok({ rapor_id: 7, eklenen: ['x'], kapsam: 'Yalnız bu rapor', adet: 2 })
    if (p.startsWith('/api/raporlar/7/haric/') && p.endsWith('/geri-al')) return ok({ rapor_id: 7, geri_alinan: 'h14', adet: 0 })
    if (p === '/api/raporlar/7/haric/not') return ok({ rapor_id: 7, not_gizli: true })
    return p.startsWith('/api/filters') ? ok({ fields: [], hidden_empty: [] }) : undefined
  }
}
const ac = async (yol = '/raporlar/7?gorunum=gelismis') => {
  renderApp(yol)
  await screen.findByRole('heading', { level: 1, name: 'Uydurma ürün raporu' })
}

describe('t63h saf okuma kuralları', () => {
  it('çıkarma yoksa blok yok; tümü çıktıysa sonra "veri yok" (null), asla 0', () => {
    expect(haricOku(null)).toBeNull()
    expect(haricOku({ adet: 0 })).toBeNull()
    const b = haricOku(blok({ tumu: true }))
    expect(b?.tumuCikarildi).toBe(true)
    const h = etkiHucreleri(b!.once, b!.sonra, null, true)
    for (const x of h) {
      if (x.lines) x.lines.forEach((l) => expect(l.value).toBeNull())
      else expect(x.value).toBeNull()
    }
  })
  it('açıklama 10–160 (boşluklar tekleşir), hedef tamsayı, kilit nedenli', () => {
    expect(aciklamaHatasi('kısa')).toMatch(/En az 10/)
    expect(aciklamaHatasi('   on   karakter tam   ')).toBeNull()
    expect(aciklamaHatasi('x'.repeat(161))).toMatch(/En çok 160/)
    expect(satirHedefi({ tur: 'satir', anahtar: 12 })).toBe(12)
    expect(satirHedefi({ tur: 'satir', anahtar: null })).toBeNull()
    expect(satirHedefi({ tur: 'grup', anahtar: 5 })).toBeNull()
    const y = haricYetkiOku(YETKI({ cikarabilir: false, neden: 'İzleyici rapordan satır çıkaramaz' }))
    expect(cikarmaKilidi({ yetki: y, kayitsiz: false, hazir: false, kurIzni: true, hedef: 3 })).toBe('İzleyici rapordan satır çıkaramaz')
    expect(cikarmaKilidi({ yetki: haricYetkiOku(YETKI()), kayitsiz: false, hazir: false, kurIzni: true, hedef: null })).toMatch(/kaydı yok/)
    expect(cikarmaKilidi({ yetki: null, kayitsiz: true, hazir: false, kurIzni: true, hedef: 3 })).toMatch(/önce raporu kaydedin/)
  })
  it('ChangeTotals: önce → sonra hücresi ve birim başına çok satırlı hücre; bilinmeyen "veri yok"', () => {
    const o: HaricOlcum = { kalem: 412, siparis: 168, tutar: 100, agirlikKg: null, miktar: [{ birim: 'ADET', deger: 10 }], olculer: {} }
    const s: HaricOlcum = { ...o, kalem: 329, miktar: [{ birim: 'ADET', deger: 7 }] }
    render(<ChangeTotals layout="grid" label="Etki" items={etkiHucreleri(o, s, null)} />)
    const dl = screen.getByLabelText('Etki')
    expect(dl.textContent).toContain('412')
    expect(dl.textContent).toContain('329')
    expect(within(dl).getByText('ADET')).toBeInTheDocument()
    expect(dl.textContent).toContain('veri yok') // ağırlık bilinmiyor
  })
})

describe('t63h kayıtlı rapor: işaret, not, geri al', () => {
  it('işaret başlıkta ve Dayanak satırında; Dayanak gerçek sayıları yazar; not açılınca önce → sonra + liste', async () => {
    mockServer(sunucu({ h: blok(), yetki: YETKI() }))
    await ac()
    expect(await screen.findByTestId('cikarma-isareti')).toHaveTextContent('1 satır çıkarıldı')
    expect(screen.getByTestId('cikarma-isareti-dayanak')).toHaveTextContent('1 satır çıkarıldı')
    expect(screen.getByTestId('haric-dayanak')).toHaveTextContent('329 / 412 kalem · 140 / 168 sipariş')
    expect(screen.queryByTestId('haric-not-acik')).toBeNull()
    fireEvent.click(screen.getByTestId('not-goster'))
    const acik = await screen.findByTestId('haric-not-acik')
    expect(within(acik).getByLabelText('Çıkarma etkisi · önce → sonra').textContent).toMatch(/18\.420\.000.*15\.684\.000/)
    expect(within(acik).getByText('E-PAL palet 1200×800')).toBeInTheDocument()
  })

  it('Geri al → geri-al ucu + yeniden hesap + UndoNotice "Rapordan çıkar" aynı kararı geri koyar', async () => {
    const { calls } = mockServer(sunucu({ h: blok(), yetki: YETKI() }))
    await ac()
    fireEvent.click(await screen.findByTestId('not-goster'))
    fireEvent.click(await screen.findByTestId('not-geri-al-h14'))
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/raporlar/7/haric/h14/geri-al')).toBe(true))
    const geri = await screen.findByRole('button', { name: /Rapordan çıkar/ })
    fireEvent.click(geri)
    await waitFor(() => {
      const c = calls.find((x) => x.method === 'POST' && x.path === '/api/raporlar/7/haric')
      expect(c?.body).toMatchObject({ duzey: 'urun', hedefler: [14], neden: 'yillik_anlasma', kapsam: 'rapor' })
    })
  })

  it('kalıcı kural satırında Geri al YOK, Ayarlar bağlantısı var', async () => {
    mockServer(sunucu({ h: blok({ satirlar: [satirH('kural-3', 'Uydurma palet', 'kural')] }), yetki: YETKI() }))
    await ac()
    fireEvent.click(await screen.findByTestId('not-goster'))
    expect(await screen.findByTestId('not-kural-ayar')).toHaveAttribute('href', '/ayarlar/kurallar/haric')
    expect(screen.queryByRole('button', { name: 'Geri al' })).toBeNull()
  })

  it('40 çıkarma: liste 8 er sayfa, iç kaydırma yok', async () => {
    const kirk = Array.from({ length: 40 }, (_, i) => satirH(`h${i + 1}`, `Uydurma ürün ${i + 1}`))
    mockServer(sunucu({ h: blok({ satirlar: kirk }), yetki: YETKI() }))
    await ac()
    fireEvent.click(await screen.findByTestId('not-goster'))
    const liste = await screen.findByTestId('haric-liste')
    expect(within(liste).getAllByRole('row').length).toBe(9) // başlık + 8
    expect(screen.getByTestId('haric-sayfalama')).toHaveTextContent('/ 5')
  })
})

describe('t63h çıkarma diyaloğu ve yetki kilitleri', () => {
  it('⋯ → Rapordan çıkar: neden + açıklama zorunlu (gönderim yok), kapsam yalnız bu rapor (kalıcı kural seçeneği yok); geçerli onay POST eder', async () => {
    const { calls } = mockServer(sunucu({ h: blok(), yetki: YETKI() }))
    await ac()
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    fireEvent.click(within(tablo).getByRole('button', { name: 'Satır eylemleri: Uydurma koli' }))
    fireEvent.click(await screen.findByRole('menuitem', { name: /Rapordan çıkar/ }))
    const dlg = await screen.findByTestId('cikar-dialog')
    expect(await within(dlg).findByText(/Uydurma koli ürününün bu rapordaki 27 kalemi/)).toBeInTheDocument()
    expect(within(dlg).getByTestId('cikar-aciklama')).toHaveValue('')
    // Tur 66-A: kapsam seçimi yok — yalnız bu rapor; kalıcı kural yalnız Ayarlar › Hesap kuralları
    expect(within(dlg).queryByRole('radio', { name: /Kalıcı kural/ })).toBeNull()
    expect(within(dlg).getByTestId('cikar-kapsam')).toHaveTextContent('Yalnız bu rapor')
    expect(within(dlg).getByText('Kayıtlar değişmez · veri düzeltme değildir')).toBeInTheDocument()
    fireEvent.click(within(dlg).getByRole('button', { name: 'Rapordan çıkar' }))
    expect(await within(dlg).findByText('Neden seçin')).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'POST' && c.path === '/api/raporlar/7/haric')).toBe(false)
    fireEvent.click(within(dlg).getByRole('radio', { name: /Depozitolu iade/ }))
    fireEvent.change(within(dlg).getByTestId('cikar-aciklama'), { target: { value: 'Depozitolu kiralanıyor, alış değil.' } })
    expect(within(dlg).getByTestId('cikar-sayac')).toHaveTextContent('35 / 160')
    fireEvent.click(within(dlg).getByRole('button', { name: 'Rapordan çıkar' }))
    await waitFor(() => {
      const c = calls.find((x) => x.method === 'POST' && x.path === '/api/raporlar/7/haric')
      expect(c?.body).toEqual({ duzey: 'urun', hedefler: [12], neden: 'depozitolu_iade', aciklama: 'Depozitolu kiralanıyor, alış değil.', kapsam: 'rapor' })
    })
  })

  it('izleyici: eylem GİZLENMEZ, kilitli + nedenli; gizli not → yalnız işaret + (i), Göster/Notu gizle yok', async () => {
    mockServer(
      sunucu({
        h: blok({ satirlar: null, adet: 3, gizli: true, ipucu: 'Ayrıntıyı rapor sahibi gizledi · toplamlar 329 kalemden' }),
        yetki: YETKI({ cikarabilir: false, neden: 'İzleyici rapordan satır çıkaramaz, not gizleyemez, kural kuramaz', not_degistirebilir: false }),
        mine: false,
      }),
    )
    await ac()
    expect(await screen.findByTestId('cikarma-isareti')).toHaveTextContent('3 satır çıkarıldı')
    expect(screen.getByTestId('cikarma-isareti-dayanak')).toHaveTextContent('3 satır çıkarıldı')
    expect(screen.queryByTestId('not-goster')).toBeNull()
    expect(screen.queryByTestId('not-gizle')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Çıkarma ayrıntısı' }))
    expect(await screen.findByText('Ayrıntıyı rapor sahibi gizledi · toplamlar 329 kalemden')).toBeInTheDocument()
    const tablo = screen.getByRole('table', { name: 'Rapor tablosu' })
    fireEvent.click(within(tablo).getByRole('button', { name: 'Satır eylemleri: Uydurma koli' }))
    const oge = await screen.findByRole('menuitem', { name: /Rapordan çıkar/ })
    expect(oge).toHaveAttribute('aria-disabled', 'true')
    expect(oge).toHaveTextContent('İzleyici rapordan satır çıkaramaz')
    expect(within(tablo).queryByRole('checkbox')).toBeNull()
  })

  it('başkasının raporu: kilit nedeni sunucudan', async () => {
    mockServer(sunucu({ h: blok(), yetki: YETKI({ cikarabilir: false, neden: 'Yalnız rapor sahibi ve yönetici çıkarır', not_degistirebilir: false }), mine: false }))
    await ac()
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    fireEvent.click(within(tablo).getByRole('button', { name: 'Satır eylemleri: Uydurma streç film' }))
    expect(await screen.findByRole('menuitem', { name: /Rapordan çıkar/ })).toHaveTextContent('Yalnız rapor sahibi ve yönetici çıkarır')
  })
})

describe('t63h hepsi çıkarıldı', () => {
  it('EmptyState "veri yok", özet "veri yok" — 0 ASLA; Geri al aynı ekranda', async () => {
    mockServer(sunucu({ h: blok({ tumu: true }), yetki: YETKI(), tumu: true }))
    await ac()
    const bos = await screen.findByTestId('rapor-tumu-cikti')
    expect(bos).toHaveTextContent('veri yok')
    const ozet = screen.getByRole('status', { name: 'Sonuç özeti' })
    expect(ozet).toHaveTextContent('veri yok')
    expect(ozet.textContent).not.toMatch(/\b0 satır/)
    const acik = await screen.findByTestId('haric-not-acik')
    const etki = within(acik).getByLabelText('Çıkarma etkisi · önce → sonra')
    expect(etki.textContent).toContain('veri yok')
    expect(within(acik).getByRole('button', { name: 'Geri al' })).toBeInTheDocument()
  })
})

// ── EK-H2: hazır rapor sayfasında satır çıkarma (motor tanımlı hazır rapor; kopya Raporlarım'a → kopyaya gidilir) ──
const HAZIR_T = {
  id: 'tedarikci-harcama',
  konu: 'harcama',
  soru: 'Hangi tedarikçiye ne kadar sipariş verdik?',
  aciklama: 'Tedarikçi başına harcama.',
  cevap: 'Uydurma cevap.',
  sayilar: [],
  tablo: {
    sutunlar: [
      { anahtar: 'tedarikci', baslik: 'Tedarikçi', tur: 'text' },
      { anahtar: 'harcama', baslik: 'Harcama (TL)', tur: 'money' },
    ],
    satirlar: [
      { tedarikci: 'Uydurma Palet', harcama: 1700, kayit: { tur: 'tedarikci', id: 1 }, haric_hedef: 1 },
      { tedarikci: 'Uydurma Filtre', harcama: 1000, kayit: { tur: 'tedarikci', id: 2 }, haric_hedef: 2 },
      { tedarikci: 'Kimliksiz satır', harcama: 50, kayit: null, haric_hedef: null },
    ],
    kayit_sutun: 'tedarikci',
    toplam: { harcama: 2750 },
    satir_sayisi: 3,
    kesildi: false,
  },
  grafik: null,
  dayanak: { kayit: 9, kur_yok: 0, veri_yok: [], kapsam_notu: null, notlar: [], uygulanmayan_suzgecler: [] },
  kapsam: { yil: null, firma: null, f: [] },
  motor_tanimi: { taban: 'tedarikci', olculer: ['harcama'] },
  kilit: null,
}
const hazirYetki = (o: Partial<{ cikarabilir: boolean; neden: string | null }> = {}) => ({
  cikarabilir: o.cikarabilir ?? true,
  neden: o.neden ?? null,
  kural_kurabilir: false,
  kural_neden: 'Kalıcı kural yalnız ürün ya da kalem satırında kurulur',
  not_degistirebilir: true,
  duzey: 'tedarikci',
  kalem_de: true,
  nedenler: [
    { anahtar: 'yillik_anlasma', ad: 'Yıllık anlaşma' },
    { anahtar: 'diger', ad: 'Diğer' },
  ],
  aciklama_sinir: [10, 160],
})
function hazirSunucu(yetki: unknown): Handler {
  return (url) => {
    const p = url.pathname
    if (p === '/api/auth/me') return ok(ADMIN)
    if (p === '/api/analytics/companies') return ok(COMPANIES)
    if (p === '/api/raporlar/katalog') return ok({ ...KATALOG, konular: [] })
    if (p === '/api/raporlar/hazir/tedarikci-harcama') return ok(yetki === undefined ? HAZIR_T : { ...HAZIR_T, haric_yetki: yetki })
    if (p === '/api/raporlar/hazir/tedarikci-harcama/haric/onizleme')
      return ok({ kaydedilmedi: true, kopya_gerekir: true, gidenler: [{ id: 'y', ne_gider: 'Uydurma Palet tedarikçisinin bu rapordaki 3 kalemi' }], haric: blok({ satirlar: [{ ...satirH('y', 'Uydurma Palet'), duzey: 'tedarikci', yeni: true }] }) })
    if (p === '/api/raporlar/hazir/tedarikci-harcama/haric') return ok({ rapor_id: 31, eklenen: ['y'], kapsam: 'Yalnız bu rapor', kopya: true, rapor_adi: 'x' })
    if (p === '/api/raporlar') return ok([])
    return p.startsWith('/api/filters') ? ok({ fields: [], hidden_empty: [] }) : undefined
  }
}

describe('t63h EK-H2 hazır rapor sayfası', () => {
  it('⋯ → Rapordan çıkar: kopya adıyla hazır uca POST, kopyaya gidilir; hedefsiz satırda eylem kilitli + nedenli', async () => {
    const { calls } = mockServer(hazirSunucu(hazirYetki()))
    renderApp('/raporlar/hazir/tedarikci-harcama')
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    fireEvent.click(within(tablo).getByRole('button', { name: 'Satır eylemleri: Kimliksiz satır' }))
    expect(await screen.findByRole('menuitem', { name: /Rapordan çıkar/ })).toHaveAttribute('aria-disabled', 'true')
    fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' })
    fireEvent.click(within(tablo).getByRole('button', { name: 'Satır eylemleri: Uydurma Palet' }))
    fireEvent.click(await screen.findByRole('menuitem', { name: /Rapordan çıkar/ }))
    const dlg = await screen.findByTestId('cikar-dialog')
    expect(await within(dlg).findByText(/Uydurma Palet tedarikçisinin bu rapordaki 3 kalemi/)).toBeInTheDocument()
    expect(within(dlg).queryByRole('radio', { name: /Kalıcı kural/ })).toBeNull()
    expect(within(dlg).getByRole('textbox', { name: 'Rapor adı' })).toHaveValue('Hangi tedarikçiye ne kadar sipariş verdik? (kopyam)')
    fireEvent.click(within(dlg).getByRole('radio', { name: /Yıllık anlaşma/ }))
    fireEvent.change(within(dlg).getByTestId('cikar-aciklama'), { target: { value: 'Uydurma: yıllık anlaşmalı tedarikçi.' } })
    fireEvent.click(within(dlg).getByRole('button', { name: 'Rapordan çıkar' }))
    await waitFor(() => {
      const c = calls.find((x) => x.method === 'POST' && x.path === '/api/raporlar/hazir/tedarikci-harcama/haric')
      expect(c?.body).toMatchObject({ duzey: 'tedarikci', hedefler: [1], neden: 'yillik_anlasma', kapsam: 'rapor', rapor_adi: 'Hangi tedarikçiye ne kadar sipariş verdik? (kopyam)' })
    })
    await waitFor(() => expect(screen.getByTestId('location').textContent).toMatch(/^\/raporlar\/31(\?|$)/))
  })

  it('çoklu seçim → "Rapordan çıkar (2)"; yetkisizde eylem gizlenmez (kilitli + sunucu nedeni); alan yoksa sütun yok', async () => {
    mockServer(hazirSunucu(hazirYetki()))
    const { unmount } = renderApp('/raporlar/hazir/tedarikci-harcama')
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    fireEvent.click(within(tablo).getByRole('checkbox', { name: 'Seç: Uydurma Palet' }))
    fireEvent.click(within(tablo).getByRole('checkbox', { name: 'Seç: Uydurma Filtre' }))
    expect(within(tablo).queryByRole('checkbox', { name: 'Seç: Kimliksiz satır' })).toBeNull()
    fireEvent.click(await screen.findByTestId('secim-cikar'))
    expect(await screen.findByTestId('cikar-dialog')).toHaveTextContent('2 satır')
    unmount()
    mockServer(hazirSunucu(hazirYetki({ cikarabilir: false, neden: 'Rolünüz rapor kurmaya izin vermiyor — rapordan satır çıkaramazsınız' })))
    const r2 = renderApp('/raporlar/hazir/tedarikci-harcama')
    const t2 = await screen.findByRole('table', { name: 'Rapor tablosu' })
    expect(within(t2).queryByRole('checkbox')).toBeNull()
    fireEvent.click(within(t2).getByRole('button', { name: 'Satır eylemleri: Uydurma Palet' }))
    const m = await screen.findByRole('menuitem', { name: /Rapordan çıkar/ })
    expect(m).toHaveAttribute('aria-disabled', 'true')
    expect(document.body).toHaveTextContent('Rolünüz rapor kurmaya izin vermiyor')
    r2.unmount()
    mockServer(hazirSunucu(undefined))
    renderApp('/raporlar/hazir/tedarikci-harcama')
    const t3 = await screen.findByRole('table', { name: 'Rapor tablosu' })
    expect(within(t3).queryByRole('button', { name: /Satır eylemleri/ })).toBeNull()
  })
})

// ── EK-H3: motor tanımı OLMAYAN ürün satırlı hazır rapor — "Rapordan çıkar" kilitli + neden, yönetici kalıcı kural kurar
// (Ayarlar ucu); kural bu raporu değiştirmiyorsa söylenir. Motorlu raporda kopyaya geçmeyen sütun diyalogda yazılır.
const HAZIR_U = {
  ...HAZIR_T,
  id: 'tek-kaynak',
  soru: 'Hangi ürünleri tek kaynaktan alıyoruz?',
  tablo: {
    ...HAZIR_T.tablo,
    sutunlar: [
      { anahtar: 'urun', baslik: 'Ürün', tur: 'text' },
      { anahtar: 'harcama', baslik: 'Harcama (TL)', tur: 'money' },
    ],
    satirlar: [
      { urun: 'Uydurma E-PAL palet', harcama: 1700, kayit: { tur: 'urun', id: 1 }, haric_hedef: 1 },
      { urun: 'Uydurma Filtre', harcama: 500, kayit: { tur: 'urun', id: 2 }, haric_hedef: 2 },
    ],
    kayit_sutun: 'urun',
  },
  motor_tanimi: null,
}
const NEDEN_ETKISIZ = 'Bu raporda satır çıkarılamaz — kendin-kur tanımı yok; kalıcı kural da bu raporun sayılarını değiştirmez (rapor fiyat / tasarruf ölçüsü kullanmıyor)'
const NEDEN_KURAL = 'Bu raporda yalnız kalıcı kural kurulabilir — kendin-kur tanımı yok, kopya çıkarılamaz'
const kuralYetki = (o: Partial<{ etkili: boolean; kurabilir: boolean }> = {}) => ({
  ...hazirYetki({ cikarabilir: false, neden: o.etkili ? NEDEN_KURAL : NEDEN_ETKISIZ }),
  kural_kurabilir: o.kurabilir ?? true,
  kural_neden: o.kurabilir === false ? 'Kalıcı kuralı yalnız yönetici kurar' : null,
  duzey: 'urun',
  kalem_de: false,
  yalniz_kural: true,
  kural_etkili: o.etkili ?? false,
  kopya_notu: null,
})
function urunSunucu(yetki: unknown): Handler {
  return (url) => {
    const p = url.pathname
    if (p === '/api/auth/me') return ok(ADMIN)
    if (p === '/api/analytics/companies') return ok(COMPANIES)
    if (p === '/api/raporlar/katalog') return ok({ ...KATALOG, konular: [] })
    if (p === '/api/raporlar/hazir/tek-kaynak') return ok({ ...HAZIR_U, haric_yetki: yetki })
    if (p === '/api/ayarlar/haric-tutma') return ok({ kural_id: [5] })
    if (p.includes('/haric')) return { status: 400, body: { detail: 'kendin-kur tanımı yok' } }
    if (p === '/api/raporlar') return ok([])
    return p.startsWith('/api/filters') ? ok({ fields: [], hidden_empty: [] }) : undefined
  }
}

describe('t63h EK-H3 motorsuz hazır rapor: satır menüsünde kalıcı kural yok (Tur 66-A)', () => {
  it('menü yalnız Rapordan çıkar: kilitli + düz neden (kalıcı kural yönlendirmesi yok); hiçbir uç çağrılmaz', async () => {
    const { calls } = mockServer(urunSunucu(kuralYetki()))
    renderApp('/raporlar/hazir/tek-kaynak')
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    expect(within(tablo).queryByRole('checkbox')).toBeNull()
    fireEvent.click(within(tablo).getByRole('button', { name: 'Satır eylemleri: Uydurma E-PAL palet' }))
    expect(await screen.findByRole('menuitem', { name: /Rapordan çıkar/ })).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getAllByRole('menuitem')).toHaveLength(1)
    expect(screen.queryByRole('menuitem', { name: /Kalıcı kural/ })).toBeNull()
    expect(document.body).toHaveTextContent('Bu raporda satır çıkarılamaz — kendin-kur tanımı yok, kopya çıkarılamaz')
    expect(document.body).not.toHaveTextContent('kalıcı kural da bu raporun sayılarını değiştirmez')
    expect(calls.some((x) => x.method === 'POST')).toBe(false)
  })

  it('kural etkili raporda da menüde kalıcı kural yok; neden düz yazılır', async () => {
    mockServer(urunSunucu(kuralYetki({ etkili: true, kurabilir: false })))
    renderApp('/raporlar/hazir/tek-kaynak')
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    fireEvent.click(within(tablo).getByRole('button', { name: 'Satır eylemleri: Uydurma Filtre' }))
    expect(await screen.findByRole('menuitem', { name: /Rapordan çıkar/ })).toHaveAttribute('aria-disabled', 'true')
    expect(screen.queryByRole('menuitem', { name: /Kalıcı kural/ })).toBeNull()
    expect(document.body).not.toHaveTextContent(NEDEN_KURAL)
  })

  it('motorlu hazır raporda kopyaya geçmeyen sütun diyalogda yazılır', async () => {
    mockServer(hazirSunucu({ ...hazirYetki(), yalniz_kural: false, kural_etkili: null, kopya_notu: 'Kategori, Pay % ve ABC sütunları kopyada yok (uydurma)' }))
    renderApp('/raporlar/hazir/tedarikci-harcama')
    const tablo = await screen.findByRole('table', { name: 'Rapor tablosu' })
    fireEvent.click(within(tablo).getByRole('button', { name: 'Satır eylemleri: Uydurma Palet' }))
    fireEvent.click(await screen.findByRole('menuitem', { name: /Rapordan çıkar/ }))
    expect(await screen.findByTestId('cikar-kopya-notu')).toHaveTextContent('Kategori, Pay % ve ABC sütunları kopyada yok')
  })
})
