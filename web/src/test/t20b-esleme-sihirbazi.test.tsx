/**
 * Tur 20B (Mesaj 16) — eşleme sihirbazı: dosya ızgarası (örnekleme, süzgeç, çift yönlü vurgu), sütun kimlik kartı,
 * eşleme sağlaması (çarpım, yer değiştirme önerisi, tarih, satır toplamı, kayıt kartı), "Kritik alanları gördüm" kapısı.
 * Sunucu sihirbaz verisi vermezse (sihirbaz_hata) bölümler gizlenir, eski akış aynen sürer. Veriler uydurmadır.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler, alanOdakliPano } from './harness'
import { parseSihirbaz, saglamaDurumu, sutunHarfi } from '../pages/iceriAktar/sihirbaz'
import { panoDegistir } from '../pages/IceriAktarPage'
import { saglamaOzeti } from '../pages/iceriAktar/EslemeSihirbazi'

const TYPES = {
  orders_sa: {
    label: 'Satınalma Siparişleri (SA)',
    fields: {
      order_no: { label: 'Sipariş No', required: true },
      supplier_name: { label: 'Tedarikçi Adı', required: true },
      quantity: { label: 'Miktar', required: false },
      unit_price: { label: 'Birim Fiyat', required: false },
      amount_excl_tax: { label: 'Tutar (KDV Hariç)', required: false },
      approval_date: { label: 'Sipariş Onay Tarihi', required: false },
    },
  },
}
// A Sipariş No · B Poz · C Tedarikçi · D Mkt · E Br. Fiyat · F Tutar · G Onay Tarihi — motor Miktar'ı yanlışlıkla B'ye önerdi
const HEADERS = ['Sipariş No', 'Poz', 'Tedarikçi', 'Mkt', 'Br. Fiyat', 'Tutar', 'Onay Tarihi']
const SATIR = (n: number, poz: string, mkt: string) => [`S-${n}`, poz, 'Uyd A', mkt, '45,00', '540,00', '2025-03-01']
const SUGGESTED = { orders_sa: { order_no: 0, supplier_name: 2, quantity: 1, unit_price: 4, amount_excl_tax: 5, approval_date: 6 } }

const KART = (sutun: number, x: object) => ({ sutun, baslik: HEADERS[sutun], ortusme: null, doluluk: 100, farkli: 15, min: null, max: null, tarih_araligi: null, en_sik: [], desen: [], ...x })
const SIHIRBAZ = {
  tanima: {
    sutunlar: [
      KART(0, { desen: ['tekrarsiz'] }),
      KART(1, { min: 1, max: 15, en_sik: [{ deger: '1', adet: 28 }, { deger: '2', adet: 12 }], desen: ['sirali', 'tamsayi'] }),
      KART(3, { min: 1, max: 2400, farkli: 312, doluluk: 99, desen: ['tamsayi'] }),
      KART(6, { tarih_araligi: { min: '2025-03-01', max: '2025-03-28', yer_tutucu: 4 }, desen: ['yer_tutucu_tarih'] }),
    ],
    turler: {},
    kesisim: null,
  },
  ornek_satirlar: {
    ilk: [1, 2, 3].map((n) => ({ sira: n, degerler: SATIR(n, '1', '12'), toplam_satiri: false })),
    dagitik: [
      { sira: 30, degerler: SATIR(30, '4', '2400'), bolge: 'orta', uc: [{ sutun: 3, yon: 'max' }] },
      { sira: 60, degerler: SATIR(60, '2', '5'), bolge: 'son', uc: [] },
    ],
  },
  saglama: {
    carpim: {
      durum: 'hesaplandi',
      neden: null,
      sutunlar: { miktar: 1, fiyat: 4, tutar: 5 },
      kdv_dahil: false,
      tolerans: '±%1 (en az 0,02)',
      tutan: 2,
      toplam: 60,
      atlanan: 0,
      ornekler: [{ sira: 2, miktar: 1, fiyat: 45, tutar: 540, beklenen: 45, fark: 495, tutuyor: false }],
    },
    yer_degistirme: {
      a_sutun: 1,
      b_sutun: 3,
      rol: 'miktar',
      a_alan: 'quantity',
      b_alan: null,
      a_baslik: 'Poz',
      b_baslik: 'Mkt',
      onceki_oran: 3.3,
      sonraki_oran: 98.3,
      tutan: 59,
      toplam: 60,
      metin: "'Poz' ile 'Mkt' yer değiştirmiş olabilir: değiştirince çarpım uyumu %3 → %98",
    },
    tarih: { min: '2025-03-01', max: '2025-03-28', supheli: [{ sutun: 6, baslik: 'Onay Tarihi', deger: '1975-01-01', adet: 4, neden: 'yer_tutucu' }] },
    toplam: { dosya: 61, yazilacak: 60, dip_toplam_satiri: { sira: 61, dosya_satiri: null, metin: 'Genel Toplam · 25350', tur: 'toplam', genel: true, ayiklandi: false }, toplam_satiri: 1 },
  },
  kayit_karti: [
    { sira: 1, veri_turu: 'orders_sa', alanlar: [{ alan: 'quantity', etiket: 'Miktar', sutun: 1, baslik: 'Poz', ham: '1', deger: 1, not: null }], serbest: [] },
    { sira: 2, veri_turu: 'orders_sa', alanlar: [{ alan: 'quantity', etiket: 'Miktar', sutun: 1, baslik: 'Poz', ham: '2', deger: 2, not: null }], serbest: [] },
  ],
  sihirbaz_veri_turu: 'orders_sa',
}

function preview(ek: object) {
  return {
    headers: HEADERS,
    preview_rows: [SATIR(1, '1', '12'), SATIR(2, '1', '8')],
    total_rows: 60,
    uyarilar: [],
    baslik: { ilk_satir_baslik: true, zorlandi: false },
    suggested_mappings: SUGGESTED,
    suspect_mappings: {},
    tur_onerisi: { tur: 'tam_kayit', data_type: 'orders_sa', gerekce: 'x' },
    ...ek,
  }
}

function handler(body: object, types: object = TYPES): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/import/data-types':
        return { status: 200, body: types }
      case '/api/import/runs':
        return { status: 200, body: { toplam: 0, sayfa: 1, adet: 20, kayitlar: [] } }
      case '/api/import/paste/preview':
        return { status: 200, body }
    }
    return happyHandler(url, init)
  }
}

async function panoyaGit(body: object, types: object = TYPES) {
  const user = userEvent.setup()
  mockServer(handler(body, types))
  renderApp('/iceri-aktar')
  await user.type(await screen.findByLabelText('Yapıştır'), 'x')
  await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
  const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
  await waitFor(() => expect(devam).toBeEnabled())
  await user.click(devam)
  await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
  await alanOdakliPano(user)
  await screen.findByTestId('pano-bolgeler')
  return { user }
}

const uygula = () => screen.getByRole('button', { name: 'Önizle ve uygula' })

describe('Eşleme sihirbazı (Tur 20B · Mesaj 16)', () => {
  it('ızgara: varsayılan "Dosyanın her yerinden", satır yanında neden; süzgeç; eşleme satırı ↔ sütun vurgusu ve kimlik kartı', async () => {
    const { user } = await panoyaGit(preview(SIHIRBAZ))
    const izgara = screen.getByTestId('dosya-izgarasi')
    const ornek = within(izgara).getByRole('radiogroup', { name: 'Örnek satırlar' })
    expect(within(ornek).getByRole('radio', { name: 'Dosyanın her yerinden' })).toHaveAttribute('aria-checked', 'true')
    const tablo = within(izgara).getByRole('table', { name: 'Dosya önizleme' })
    expect(tablo).toHaveTextContent('en büyük Mkt')
    // Tur 25A: başlık iki satır (seçici satırı + başlık) + ilk 3 + dağıtık 2
    expect(within(tablo).getAllByRole('row')).toHaveLength(2 + 5)
    await user.click(within(ornek).getByRole('radio', { name: 'İlk satırlar' }))
    expect(within(tablo).getAllByRole('row')).toHaveLength(2 + 3)
    expect(tablo).not.toHaveTextContent('en büyük Mkt')
    expect(screen.getByTestId('izgara-not')).toHaveTextContent('60 satır')
    expect(screen.getByTestId('izgara-not')).toHaveTextContent('yazılırken ayıklanır') // Tur 20C: "tabloda kaldı" değil
    // süzgeç: Şüpheli = yer değiştirme (B, D) + tarih yer tutucusu (G)
    const suz = within(izgara).getByRole('radiogroup', { name: 'Sütun süzgeci' })
    await user.click(within(suz).getByRole('radio', { name: 'Şüpheli 3' }))
    expect(within(izgara).getAllByRole('columnheader')).toHaveLength(1 + 3)
    await user.click(within(suz).getByRole('radio', { name: 'Tümü 7' }))
    // eşleme satırına gelince: ızgarada sütun vurgulu + kimlik kartı (dosyanın tamamından)
    fireEvent.mouseEnter(screen.getByTestId('esli-quantity'))
    expect(screen.getByTestId('izgara-sutun-1')).toHaveAttribute('data-vurgu', 'true')
    expect(screen.getByTestId('esli-quantity')).toHaveAttribute('data-vurgu', 'true')
    const kart = screen.getByTestId('sutun-karti')
    expect(kart).toHaveTextContent('1 – 15')
    expect(kart).toHaveTextContent('Sıralı artıyor')
    expect(kart).toHaveTextContent('dosyanın tamamından')
    expect(within(kart).getByRole('group', { name: 'En sık değerler' })).toHaveTextContent('28')
    expect(screen.getByTestId('suphe-cipi-quantity')).toHaveTextContent('şüpheli')
    // Tur 25A: alan seçici başlığın ÜSTÜNDE (eşlenmemiş D boş: "— eşleme yok —"); başlığa tıklamak sütunu vurgular + kart
    expect(screen.getByTestId('sutun-secici-3')).toHaveTextContent('— eşleme yok —')
    expect(screen.getByTestId('sutun-secici-1')).toHaveAttribute('data-value', 'quantity')
    await user.click(within(screen.getByTestId('izgara-sutun-3')).getByRole('button', { name: /sütun kartı/ }))
    expect(screen.getByTestId('izgara-sutun-3')).toHaveAttribute('data-vurgu', 'true')
    expect(screen.getByTestId('sutun-karti')).toHaveTextContent('Mkt')
  })

  it('sağlama: çarpım tutmuyor → "B ile D’yi değiştir" eşlemeyi değiştirir; tarih yer tutucusu, satır toplamı, kayıt kartı', async () => {
    const { user } = await panoyaGit(preview(SIHIRBAZ))
    // Tur 22C (Mesaj 18 §C3): dört kutu varsayılan görünümde yok — alt çubukta TEK satır + (i)
    const satir = () => within(screen.getByTestId('pano-alt-bar')).getByTestId('saglama-satiri')
    expect(satir()).toHaveAttribute('data-durum', 'tutmuyor')
    expect(satir()).toHaveAttribute('data-tone', 'uyari')
    expect(satir()).toHaveTextContent('Sağlama: Miktar × Birim fiyat %3') // 2 / 60 satır, aşağı yuvarlanır
    expect(screen.queryByTestId('esleme-saglamasi')).not.toBeInTheDocument()
    const ac = within(satir()).getByRole('button', { name: 'Eşleme sağlaması: ayrıntı' })
    expect(ac).toHaveAttribute('aria-expanded', 'false')
    await user.click(ac)
    expect(ac).toHaveAttribute('aria-expanded', 'true')
    const blok = screen.getByTestId('esleme-saglamasi')
    expect(ac).toHaveAttribute('aria-controls', blok.id)
    // ayrıntı: 20B ile aynı değerler
    expect(within(blok).getByTestId('carpim-durum')).toHaveAttribute('data-durum', 'tutmuyor')
    expect(blok).toHaveTextContent('2 / 60 satır')
    expect(screen.getByTestId('yer-degistirme')).toHaveTextContent('%3 → %98') // istisna: öneri görünür kalır
    expect(within(blok).getByTestId('tarih-supheli')).toHaveTextContent('01.01.1975')
    expect(within(blok).getByTestId('toplam-satir')).toHaveTextContent('dosyada 61 · yazılacak 60')
    expect(blok).toHaveTextContent('Genel Toplam')
    // Tur 20C (DENETIM-20 şüphe 4): tabloda kalan toplam satırını Uygula yine ayıklar — metin bunu söyler
    expect(blok).toHaveTextContent('yazılırken ayıklanır')
    expect(blok).not.toHaveTextContent('tabloda kaldı')
    expect(within(blok).getByTestId('kayit-karti')).toHaveTextContent('1')
    await user.click(within(blok).getByRole('button', { name: 'Başka örnek' }))
    expect(blok).toHaveTextContent('2 / 2')
    await user.click(within(blok).getByRole('button', { name: 'Tutmayan satırlardan 1 örnek' }))
    expect(screen.getByTestId('tutmayan-satirlar')).toHaveTextContent('540')
    await user.click(screen.getByRole('button', { name: 'B ile D’yi değiştir' }))
    expect(screen.getByTestId('esli-quantity')).toHaveTextContent('Mkt')
    expect(within(screen.getByTestId('esleme-saglamasi')).getByTestId('carpim-durum')).toHaveAttribute('data-durum', 'takas')
    expect(satir()).toHaveAttribute('data-durum', 'takas')
    expect(satir()).toHaveTextContent('Sağlama: değiştirince %98 tutuyor')
    expect(screen.queryByTestId('yer-degistirme')).not.toBeInTheDocument()
    // elle değiştirilen Miktar artık "otomatik eşlenen kritik" değil
    expect(screen.getByTestId('kritik-onay')).not.toHaveTextContent('Miktar ←')
    expect(screen.queryByTestId('kritik-rozet-quantity')).not.toBeInTheDocument()
    // (i) ikinci kez: ayrıntı kapanır
    await user.click(within(satir()).getByRole('button', { name: 'Eşleme sağlaması: ayrıntı' }))
    expect(screen.queryByTestId('esleme-saglamasi')).not.toBeInTheDocument()
  })

  it('"Böyle bırak" öneriyi kapatır; eşleme değişmez', async () => {
    const { user } = await panoyaGit(preview(SIHIRBAZ))
    await user.click(screen.getByRole('button', { name: 'Böyle bırak' }))
    expect(screen.queryByTestId('yer-degistirme')).not.toBeInTheDocument()
    expect(screen.getByTestId('esli-quantity')).toHaveTextContent('Poz')
  })

  it('Kritik alanları gördüm: yalnız otomatik eşlenen kritik alanlar; işaretlenmeden Uygula kapalı, uyarılar durdurmaz', async () => {
    const { user } = await panoyaGit(preview(SIHIRBAZ))
    await user.click(screen.getByRole('button', { name: 'Tümünü onayla' }))
    const k = screen.getByTestId('kritik-onay')
    for (const t of ['Miktar ← B', 'Tedarikçi Adı ← C', 'Birim Fiyat ← E', 'Tutar (KDV Hariç) ← F', 'Sipariş Onay Tarihi ← G']) expect(k).toHaveTextContent(t)
    expect(k).not.toHaveTextContent('Sipariş No ←')
    // Tur 22C: işaret alt çubukta, Uygula'nın hemen solunda; hangi alanlar — satırda "kritik" rozeti + işaretin açıklaması
    const bar = screen.getByTestId('pano-alt-bar')
    expect(bar).toContainElement(k)
    expect(k.compareDocumentPosition(uygula()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(within(k).getByRole('checkbox', { name: 'Kritik alanları gördüm' })).toHaveAccessibleDescription(/Miktar ← B/)
    expect(screen.getByTestId('kritik-rozet-quantity')).toHaveTextContent('kritik')
    expect(screen.queryByTestId('kritik-rozet-order_no')).not.toBeInTheDocument()
    expect(uygula()).toHaveAttribute('aria-disabled', 'true') // Tur 22C: kapalı ama odaklanır (neden ipucunda)
    expect(screen.getByTestId('uygula-engel')).toHaveTextContent('Kritik alanları gördüm')
    await user.click(within(k).getByRole('checkbox', { name: 'Kritik alanları gördüm' }))
    expect(uygula()).not.toHaveAttribute('aria-disabled') // çarpım uyarısı ve tarih şüphesi durdurmaz
  })

  // Tur 20C (DENETIM-20 şüphe 1): işaret görülen eşlemeye bağlı — eşleme ya da veri türü değişince sıfırlanır
  const gordum = () => within(screen.getByTestId('kritik-onay')).getByRole('checkbox', { name: 'Kritik alanları gördüm' })

  it('Kritik alanları gördüm: eşleme değişince sıfırlanır, Uygula yeniden kapanır', async () => {
    const { user } = await panoyaGit(preview(SIHIRBAZ))
    await user.click(screen.getByRole('button', { name: 'Tümünü onayla' }))
    await user.click(gordum())
    expect(uygula()).not.toHaveAttribute('aria-disabled')
    await user.click(screen.getByRole('button', { name: 'B ile D’yi değiştir' }))
    expect(gordum()).not.toBeChecked()
    expect(uygula()).toHaveAttribute('aria-disabled', 'true') // Tur 22C: kapalı ama odaklanır (neden ipucunda)
    expect(screen.getByTestId('uygula-engel')).toHaveTextContent('Kritik alanları gördüm')
  })

  it('Kritik alanları gördüm: veri türü değişince sıfırlanır', async () => {
    const types = { ...TYPES, uyd_tur: { ...TYPES.orders_sa, label: 'Uydurma Tür' } }
    const { user } = await panoyaGit(preview({ ...SIHIRBAZ, suggested_mappings: { ...SUGGESTED, uyd_tur: SUGGESTED.orders_sa } }), types)
    await user.click(screen.getByRole('button', { name: 'Tümünü onayla' }))
    await user.click(gordum())
    expect(uygula()).not.toHaveAttribute('aria-disabled')
    await user.click(within(screen.getByTestId('pano-alt-bar')).getByRole('button', { name: 'Geri' }))
    await user.click(within(screen.getByRole('radiogroup', { name: 'Veri türü' })).getByRole('checkbox', { name: 'Uydurma Tür' }))
    await user.click(screen.getByRole('button', { name: 'Sütunları eşle' }))
    await alanOdakliPano(user)
    await user.click(screen.getByRole('button', { name: 'Tümünü onayla' }))
    expect(gordum()).not.toBeChecked()
    expect(uygula()).toHaveAttribute('aria-disabled', 'true') // Tur 22C: kapalı ama odaklanır (neden ipucunda)
  })

  it('Tutar sütunu yoksa çarpım "yapılamadı" (gri, hata değil)', async () => {
    const s = structuredClone(SIHIRBAZ)
    Object.assign(s.saglama, {
      carpim: { durum: 'yapilamadi', neden: 'Tutar sütunu eşlenmedi — çarpım sağlaması yapılamadı', sutunlar: { miktar: 1, fiyat: 4, tutar: null }, tutan: null, toplam: null, atlanan: null, ornekler: [] },
      yer_degistirme: null,
    })
    const { user } = await panoyaGit(preview(s))
    // tek satır: çarpım yapılamadı ama tarih şüphesi var → satır tarihi söyler (uydurma oran yok)
    const satir = screen.getByTestId('saglama-satiri')
    expect(satir).toHaveAttribute('data-durum', 'tarih')
    expect(satir).not.toHaveTextContent('%')
    await user.click(within(satir).getByRole('button', { name: 'Eşleme sağlaması: ayrıntı' }))
    const c = within(screen.getByTestId('esleme-saglamasi')).getByTestId('carpim-durum')
    expect(c).toHaveAttribute('data-durum', 'yapilamadi')
    expect(c).toHaveTextContent('yapılamadı')
    expect(screen.getByTestId('esleme-saglamasi')).toHaveTextContent('Tutar sütunu eşlenmedi')
  })

  it('sunucu sihirbaz_hata verdiyse sihirbaz bölümleri gizlenir, eski akış bozulmaz', async () => {
    const { user } = await panoyaGit(preview({ ...SIHIRBAZ, sihirbaz_hata: 'ValueError: uydurma' }))
    expect(screen.queryByTestId('esleme-saglamasi')).not.toBeInTheDocument()
    expect(screen.queryByTestId('saglama-satiri')).not.toBeInTheDocument()
    expect(screen.queryByTestId('kritik-onay')).not.toBeInTheDocument()
    expect(screen.queryByRole('radiogroup', { name: 'Örnek satırlar' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Tümünü onayla' }))
    expect(uygula()).not.toHaveAttribute('aria-disabled')
  })
})

describe('sihirbaz yardımcıları', () => {
  it('sütun harfi, hata → null, sağlama durumu, yer değiştirme', () => {
    expect([0, 1, 25, 26, 44].map(sutunHarfi)).toEqual(['A', 'B', 'Z', 'AA', 'AS'])
    expect(parseSihirbaz({ sihirbaz_hata: 'x', saglama: {} })).toBeNull()
    expect(parseSihirbaz({ headers: [] })).toBeNull()
    const sih = parseSihirbaz(SIHIRBAZ)!
    expect(sih.kartlar[1]!.min).toBe(1)
    const oneri = SUGGESTED.orders_sa
    const k0: Record<number, string> = { 0: 'order_no', 1: 'quantity', 2: 'supplier_name', 4: 'unit_price', 5: 'amount_excl_tax', 6: 'approval_date' }
    expect(saglamaDurumu(sih, 'orders_sa', k0, oneri)).toBe('guncel')
    const p = panoDegistir({ onay: {}, oneri: k0 }, 1, 3)
    expect(p.onay).toEqual({ 3: 'quantity' })
    expect(p.oneri[1]).toBeUndefined()
    expect(saglamaDurumu(sih, 'orders_sa', { ...p.oneri, ...p.onay }, oneri)).toBe('takas')
    expect(saglamaDurumu(sih, 'orders_sa', { ...k0, 4: 'quantity', 1: 'unit_price' }, oneri)).toBe('degisti')
    expect(saglamaDurumu(sih, 'quotes', k0, oneri)).toBe('degisti')
  })

  it('22C tek satır özeti: normal durumda yalnız "Sağlama tutuyor" (uyarı yok); istisnada uyarı tonu, oran ayrıntıyla aynı', () => {
    const sih = parseSihirbaz(SIHIRBAZ)!
    // fikstür: 2 / 60 tutuyor + tarih yer tutucusu
    expect(saglamaOzeti(sih, 'guncel')).toEqual({ metin: 'Sağlama: Miktar × Birim fiyat %3', ton: 'uyari', durum: 'tutmuyor' })
    expect(saglamaOzeti(sih, 'takas')).toEqual({ metin: 'Sağlama: değiştirince %98 tutuyor', ton: 'iyi', durum: 'takas' })
    expect(saglamaOzeti(sih, 'degisti')).toMatchObject({ ton: 'notr', durum: 'degisti' })
    const iyi = structuredClone(SIHIRBAZ)
    Object.assign(iyi.saglama.carpim, { tutan: 59, toplam: 60 })
    expect(saglamaOzeti(parseSihirbaz(iyi)!, 'guncel')).toEqual({ metin: 'Sağlama: tarih kontrol bekliyor', ton: 'uyari', durum: 'tarih' })
    Object.assign(iyi.saglama, { tarih: { ...iyi.saglama.tarih, supheli: [] } })
    expect(saglamaOzeti(parseSihirbaz(iyi)!, 'guncel')).toEqual({ metin: 'Sağlama tutuyor', ton: 'iyi', durum: 'tutuyor' })
    // %89,9 "tutuyor" sayılmaz (eşik %90, aşağı yuvarlanır)
    Object.assign(iyi.saglama.carpim, { tutan: 539, toplam: 600 })
    expect(saglamaOzeti(parseSihirbaz(iyi)!, 'guncel')).toEqual({ metin: 'Sağlama: Miktar × Birim fiyat %89', ton: 'uyari', durum: 'tutmuyor' })
    Object.assign(iyi.saglama.carpim, { durum: 'yapilamadi', tutan: null, toplam: null })
    expect(saglamaOzeti(parseSihirbaz(iyi)!, 'guncel')).toEqual({ metin: 'Sağlama: çarpım yapılamadı', ton: 'notr', durum: 'yapilamadi' })
  })
})
