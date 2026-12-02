/**
 * Tur 77: firma satırı taşıyan tablolarda tesis kırılımı. Ortak hücre (açık, boş, kapı kapalı, satır tıklaması) ve
 * bugüne dek geçen tablolar: firma göstergeleri, yoğunlaşma.
 */
import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { firmaSutunlari, parseFirmaGostergeleri } from '../pages/satinalma/firmaGostergeleri'
import { TesisKirilimHucresi, tesisKirilimiVar, tesisKirilimOku } from '../pages/satinalma/tabloFiltreBag'
import { parsePortfoy } from '../pages/PortfoyPage'
import { yapisalSutunlar } from '../pages/satinalma/yapisal'
import { KALITE } from '../pages/iceriAktar/veri'
import { parseUyum } from '../pages/UyumPage'
import { ADMIN, COMPANIES, happyHandler, mockServer, renderApp } from './harness'

const YONETICI = {
  ...ADMIN,
  firmalar: COMPANIES,
  tum_firmalar: true,
  profil: { id: 1, ad: 'Yönetici', tur: 'yerlesik', yonetici: true },
  ekranlar: ['ozet', 'bulgular', 'risk', 'siparisler', 'tedarikciler', 'urunler', 'teklifler', 'analizler', 'ekip', 'raporlar', 'iceri_aktar', 'ayarlar', 'yonetici'],
  ozel_anahtarlar: ['ekip.kisi'],
  kapsam: { tum_firmalar: true, firmalar: [], tum_siparis_tipleri: true, siparis_tipleri: [], ek_kurallar: [] },
  kapsam_kisitli: false,
  kapsam_surumu: 'y1',
  yonetici_adlari: ['Uydurma Yonetici'],
  onizleme: null,
}

const KOVALAR = [
  { tesis: '01 / 02 - Merkez', tutar: '10 TL' },
  { tesis: 'Tesis atanmamış', tutar: '5 TL' },
]

describe('TesisKirilimHucresi', () => {
  it('"N tesis" yazar; açılınca her tesis etiketi ve değeri görünür', () => {
    render(<TesisKirilimHucresi satirlar={KOVALAR} deger={(k) => k.tutar} />)
    expect(screen.getByTestId('tesis-kirilim').textContent).toContain('2 tesis')
    expect(screen.queryByText('01 / 02 - Merkez')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '2 tesis: kırılım' }))
    expect(screen.getByText('01 / 02 - Merkez')).toBeTruthy()
    expect(screen.getByText('10 TL')).toBeTruthy()
    expect(screen.getByText('Tesis atanmamış')).toBeTruthy()
  })

  it('etiket null ise "Tesis atanmamış", 0 ya da boş yazılmaz', () => {
    render(<TesisKirilimHucresi satirlar={[{ tesis: null }]} deger={() => '1 TL'} />)
    fireEvent.click(screen.getByRole('button', { name: '1 tesis: kırılım' }))
    expect(screen.getByText('Tesis atanmamış')).toBeTruthy()
  })

  it('boş kırılım "N tesis" yazmaz, açılacak düğme yok', () => {
    render(<TesisKirilimHucresi satirlar={[]} deger={() => 'x'} />)
    expect(screen.queryByTestId('tesis-kirilim')).toBeNull()
    expect(screen.queryByRole('button')).toBeNull()
  })

  it('metne ve düğmeye tıklama satır tıklamasını tetiklemez', () => {
    const satir = vi.fn()
    render(
      <div onClick={satir}>
        <TesisKirilimHucresi satirlar={KOVALAR} deger={(k) => k.tutar} />
      </div>,
    )
    fireEvent.click(screen.getByText('2 tesis'))
    fireEvent.click(screen.getByRole('button', { name: '2 tesis: kırılım' }))
    expect(satir).not.toHaveBeenCalled()
  })

  it('kapı kapalı: hiçbir satırda kırılım yoksa sütun yok; bozuk alan boş sayılır', () => {
    expect(tesisKirilimiVar([{ k: [] }, { k: [] }], (r) => r.k)).toBe(false)
    expect(tesisKirilimiVar([{ k: [] }, { k: [{}] }], (r) => r.k)).toBe(true)
    expect(tesisKirilimOku(undefined)).toEqual([])
    expect(tesisKirilimOku('x')).toEqual([])
  })
})

describe('tablolar', () => {
  const yanit = (tesis_kirilimi: unknown[]) => ({
    satirlar: [{ company_id: 1, company_code: 'A', company_name: 'Firma A', performans: {}, nakit: {}, tesis_kirilimi }],
  })

  it('firma göstergeleri: kırılım yanıttan okunur, kova kendi değerini taşır; kapı kapalıda sütun yok', () => {
    const acik = parseFirmaGostergeleri(yanit([{ tesis: '01 / 02 - Merkez', performans: { zamaninda: { deger: 80, n: 5 } }, nakit: {} }]))!
    expect(acik.satirlar[0]!.tesisKirilimi[0]!.tesis).toBe('01 / 02 - Merkez')
    expect(acik.satirlar[0]!.tesisKirilimi[0]!.zamaninda.deger).toBe(80)
    expect(parseFirmaGostergeleri(yanit([]))!.satirlar[0]!.tesisKirilimi).toEqual([])
    expect(firmaSutunlari('performans', false, true).map((c) => c.key)).toContain('tesis')
    expect(firmaSutunlari('performans').map((c) => c.key)).not.toContain('tesis')
  })

  it('portföy ortak tedarikçi: kırılım satıra okunur; kapı kapalıda boş', () => {
    const govde = (tesis_kirilimi: unknown[]) => ({ ortak: { tedarikci: 1, satirlar: [{ supplier_id: 1, supplier: 'T', firmalar: [], tesis_kirilimi }] } })
    expect(parsePortfoy(govde([{ tesis: 'Merkez', harcama_try: 10 }]))!.shared.rows[0]!.tesisKirilimi).toEqual([{ tesis: 'Merkez', harcama_try: 10 }])
    expect(parsePortfoy(govde([]))!.shared.rows[0]!.tesisKirilimi).toEqual([])
  })

  it('yoğunlaşma: kapı açıkta tesis sütunu, kapalıda yok', () => {
    expect(yapisalSutunlar(true).yogun.map((c) => c.key)).toContain('tesis')
    expect(yapisalSutunlar().yogun.map((c) => c.key)).not.toContain('tesis')
  })

  it('içe aktarma kalite sözlüğünde tesis eşleşme etiketi Türkçe', () => {
    expect(KALITE.tesis_kalem_eslesmedi).toBe('tesis bilgisi kaleme eşlenemedi')
  })
})

const tamam = (body: unknown) => ({ status: 200, body })
const MERKEZ = '01 / 02 - Merkez'
/** Sunucu kapı kapalıyken `tesis_kirilimi: []` ve `tesis: null` döner; fikstür bunu kapı bayrağıyla izler. */
const kirilim = (acik: boolean, kova: Record<string, unknown>) => (acik ? [{ tesis: MERKEZ, ...kova }] : [])

function sunucu(acik: boolean, yanitlar: Record<string, unknown>, me?: unknown) {
  mockServer((url) => {
    if (url.pathname === '/api/analytics/tesisler') return tamam({ tesisler: [], basis: { boyut_acik: acik } })
    if (me && url.pathname === '/api/auth/me') return tamam(me)
    if (url.pathname in yanitlar) return tamam(yanitlar[url.pathname])
    return happyHandler(url, {})
  })
}

/** "N tesis" düğmesini açar, panelde tesis etiketi ve kovanın kendi metni görünür. */
function kirilimAcilir(kapsam: HTMLElement, ad: string, metin: string) {
  fireEvent.click(within(kapsam).getByRole('button', { name: ad }))
  const satir = screen.getByTestId('tesis-kirilim-satir')
  expect(satir).toHaveTextContent(MERKEZ)
  expect(satir).toHaveTextContent(metin)
}

describe('Tur 77 · ekranlar', () => {
  afterEach(() => vi.unstubAllGlobals())

  const nakliye = (acik: boolean) => ({
    kural_tanimli: true, neden: null, veri_yok: false, kural: 'k', baglanti_kurali: 'b', pencere_gun: 15,
    toplam: { nakliye_try: 250, mal_try: 9000, harcama_payi_pct: 2.7, siparis_nakliyeli: 9, siparis_karma: 5, siparis_yalniz_nakliye: 4, kur_yok: 0 },
    tedarikci: [], tedarikci_sayisi: 0, kategori: [], egilim: [],
    firma: [{ company_id: 1, firma: 'Firma A', nakliye_try: 250, mal_try: 9000, nakliye_kalem: 3,
              tesis_kirilimi: kirilim(acik, { nakliye_try: null, mal_try: 700, nakliye_kalem: 2, mal_kalem: 4 }) }],
    teklif_yukleme: { teklif: 0, bilinen: 0, veri_yok: true, dagilim: [] },
    basis: { kalem: 20, siparis: 12, tedarikci: 4, kur_yok: 0 },
  })

  it('Nakliye: firma çubuğunda kırılım, eksik kur "kur yok" der; kapı kapalıyken çizilmez', async () => {
    sunucu(true, { '/api/analytics/nakliye': nakliye(true) })
    const { unmount } = renderApp('/analizler/nakliye')
    const liste = await screen.findByRole('list', { name: 'Firma başına nakliye' })
    kirilimAcilir(liste, '1 tesis: kırılım', 'kur yok · 2 kalem · mal 700')
    unmount()

    sunucu(false, { '/api/analytics/nakliye': nakliye(false) })
    renderApp('/analizler/nakliye')
    const kapali = await screen.findByRole('list', { name: 'Firma başına nakliye' })
    expect(within(kapali).queryByTestId('tesis-kirilim')).toBeNull()
  })

  const uyum = (acik: boolean) => ({
    onaysiz: { esik: '500 bin', siparis: 1, toplam_try: 600000, rows: [{ order_id: 1, order_no: 'S-1', supplier_name: 'Ted', company_name: 'Firma A', tesis: acik ? MERKEZ : null, tutar_try: 600000 }] },
    yer_tutucu: { siparis: 0, rows: [] },
    bolunmus: { rows: [] },
    onay_hizi: {
      rows: [{ etiket: 'Ayşe', medyan_gun: 3, siparis: 10, adim: 12, tesis_kirilimi: kirilim(acik, { medyan_gun: 4, siparis: 6, adim: 7 }) }],
      az_ornek: [{ etiket: 'Veli', medyan_gun: 8, siparis: 2, adim: 2, tesis_kirilimi: kirilim(acik, { medyan_gun: 9, siparis: 1, adim: 1 }) }],
      min_siparis: 5,
    },
    talep_eden: { rows: [{ etiket: 'Can', siparis: 5, harcama_try: 1000, tesis_kirilimi: kirilim(acik, { siparis: 3, harcama_try: 400 }) }] },
  })

  it('Uyum: onaysız tabloda düz sütun, onay hızı/talep eden/az örnekte kırılım; kapı kapalıyken hiçbiri yok', async () => {
    sunucu(true, { '/api/analytics/uyum': uyum(true) })
    const { unmount } = renderApp('/analizler/surec-uyum')
    const tablo = await screen.findByRole('grid', { name: 'Eşik üstü onay kaydı boş siparişler' })
    await within(tablo).findByText(MERKEZ)
    expect(within(tablo).getByText('Tesis')).toBeInTheDocument()
    kirilimAcilir(screen.getByLabelText('Onay hızı'), '1 tesis: kırılım', '4,0 gün · 6')
    fireEvent.keyDown(document.body, { key: 'Escape' })
    expect(parseUyum(uyum(true))!.talepEden.rows[0]!.tesisKirilimi[0]).toEqual({ tesis: MERKEZ, deger: 3, siparis: 3, ek: 400 })
    expect(within(screen.getByLabelText('Talep eden etkinliği')).getByTestId('tesis-kirilim')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'göster' }))
    const az = await screen.findByRole('grid', { name: 'Az örnekli onaylayanlar' })
    expect(within(az).getByText('Tesis')).toBeInTheDocument()
    expect(within(az).getByTestId('tesis-kirilim')).toBeInTheDocument()
    unmount()

    sunucu(false, { '/api/analytics/uyum': uyum(false) })
    renderApp('/analizler/surec-uyum')
    const kapali = await screen.findByRole('grid', { name: 'Eşik üstü onay kaydı boş siparişler' })
    expect(within(kapali).queryByText('Tesis')).toBeNull()
    expect(screen.queryByTestId('tesis-kirilim')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'göster' }))
    const azKapali = await screen.findByRole('grid', { name: 'Az örnekli onaylayanlar' })
    expect(within(azKapali).queryByText('Tesis')).toBeNull()
  })

  it('Risk: onay kaydı boş sekmesinde düz tesis sütunu; kapı kapalıyken yok', async () => {
    sunucu(true, { '/api/analytics/uyum': uyum(true) })
    const { unmount } = renderApp('/risk?tur=onay')
    const tablo = await screen.findByRole('grid', { name: 'Onay kaydı boş siparişler' })
    await within(tablo).findByText(MERKEZ)
    expect(within(tablo).getByText('Tesis')).toBeInTheDocument()
    unmount()

    sunucu(false, { '/api/analytics/uyum': uyum(false) })
    renderApp('/risk?tur=onay')
    const kapali = await screen.findByRole('grid', { name: 'Onay kaydı boş siparişler' })
    expect(within(kapali).queryByText('Tesis')).toBeNull()
  })

  const pazarlik = (acik: boolean) => ({
    tedarikci: { id: 45, ad: 'Deneme Tedarik' },
    hacim: { toplam_try: 5000, yillik: [], aylik: [], firma_kirilimi: [], basis: {} },
    fiyat_endeksi: { status: 'veri_yok', reason: 'yok' },
    teslim: { scores: {}, karne: null, basis: null },
    cuzdan_payi: null, kardes: null, elenme_farki: null, sadakat: null,
    teklifler: { sayac: {}, ozet: {}, son: [], toplam: 0, kimlik: {} },
    ekler: {
      kardes: {
        durum: 'hesaplandi', neden: null, daha_ucuz_urun: 1, kural: 'k',
        rows: [{ product_id: 5, product_name: 'Koli', currency: 'TRY', firma_id: 3, firma: 'Üç A.Ş.', son_fiyat: 110, son_tarih: '2025-04-10',
                 kardes_firma_id: 5, kardes_firma: 'Beş Ltd.', kardes_tedarikci_id: 46, kardes_tedarikci: 'Örnek', kardes_birim_fiyat: 80,
                 kardes_tarih: '2025-02-10', fark_pct: 37.5, daha_ucuz: true,
                 tesis_kirilimi: kirilim(acik, { son_fiyat: 95, son_tarih: '2025-03-01', alim: 4 }) }],
      },
    },
    basis: {},
  })
  const secenekler = { tedarikciler: [{ id: 45, ad: 'Deneme Tedarik', tutar_try: 5000, kalem: 5 }], kategoriler: [], basis: {} }

  it('Pazarlık: kardeş firma tablosunda kırılım kendi fiyat, tarih, alım sayısıyla; kapı kapalıyken sütun yok', async () => {
    const yanitlar = (acik: boolean) => ({ '/api/yonetici/pazarlik/45': pazarlik(acik), '/api/yonetici/secenekler': secenekler })
    sunucu(true, yanitlar(true), YONETICI)
    const { unmount } = renderApp('/yonetici/pazarlik?tedarikci=45')
    const tablo = await screen.findByRole('grid', { name: 'Kardeş firma fiyatları' })
    expect(within(tablo).getByText('Tesis')).toBeInTheDocument()
    kirilimAcilir(tablo, '1 tesis: kırılım', '95,00 TRY · 01.03.2025 · 4 alım')
    unmount()

    sunucu(false, yanitlar(false), YONETICI)
    renderApp('/yonetici/pazarlik?tedarikci=45')
    const kapali = await screen.findByRole('grid', { name: 'Kardeş firma fiyatları' })
    expect(within(kapali).queryByText('Tesis')).toBeNull()
    expect(screen.queryByTestId('tesis-kirilim')).toBeNull()
  })
})
