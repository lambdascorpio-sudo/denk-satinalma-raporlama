import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router'
import { createQueryClient } from '../api/query'
import { MeContext } from '../auth/MeContext'
import type { Me } from '../auth/session'
import { SurecZamanCizelgesi, aralikMetni, parseSurec } from '../drawer/SiparisSurec'
import { FirmaProfilBolumu, parseFirmaProfil } from '../drawer/FirmaProfil'
import { ADMIN, mockServer } from './harness'

/**
 * Tur 7 T7C — sipariş Süreç zaman çizelgesi (M6) ve firma profili (M8) hâlleri. Fixture UYDURMA; gerçek ad yok.
 * Sayılar sunucunundur; istemci gün/medyan/pay hesaplamaz. Eksik = "veri yok" (0 değil), yer tutucu gösterilir.
 */
const kilit = (katalog: string, sutun: string, erp: Record<string, string | null>) => ({ katalog, sutun, ozet: `${sutun} açar`, erp })
const adim = (key: string, ad: string, over: Record<string, unknown> = {}) => ({
  key,
  ad,
  durum: 'var',
  tarih: '2026-05-13',
  tarih_son: null,
  kayit: 1,
  toplam: 1,
  yer_tutucu_tarih: null,
  kilit: null,
  ...over,
})
const aralik = (key: string, ad: string, over: Record<string, unknown> = {}) => ({
  key,
  ad,
  durum: 'hesaplandi',
  gun: 1,
  gun_min: 1,
  gun_max: 1,
  kayit: 1,
  toplam: 1,
  negatif: 0,
  aralik_disi: 0,
  acik_kalem: 0,
  acik_gun: null,
  medyan: 2.1,
  medyan_kayit: 40,
  ton: 'notr',
  ...over,
})

function surecYaniti(over: { adimlar?: unknown[]; araliklar?: unknown[]; etiketler?: unknown[]; kalem?: number } = {}) {
  return {
    surec: {
      adimlar: over.adimlar ?? [
        adim('talep', 'Talep'),
        adim('siparis_olusturma', 'Sipariş oluşturma', { durum: 'kilitli', tarih: null, kilit: kilit('siparis_olusturma_tarihi', 'Sipariş oluşturma tarihi', { logo: null }) }),
        adim('onay', 'Onay', { tarih: '2026-05-14', onay_kaydi: { durum: 'gercek', gercek_adim: 2, yer_tutucu_adim: 0, yer_tutucu_tarih: null } }),
        adim('teslim', 'Teslim', { tarih: '2026-05-14', tarih_son: '2026-05-20', kayit: 3, toplam: 4, durum: 'kismi' }),
        adim('fatura', 'Fatura', { durum: 'veri_yok', tarih: null, kayit: 0, toplam: 4 }),
        adim('odeme', 'Ödeme', { durum: 'kilitli', tarih: null, kilit: kilit('gercek_odeme_tarihi', 'Gerçek ödeme tarihi', { logo: 'PAYTRANS.DATE_', mikro: null }) }),
      ],
      araliklar: over.araliklar ?? [
        aralik('talep_onay', 'Talep → onay'),
        aralik('onay_teslim', 'Onay → teslim', { gun: null, gun_min: 0, gun_max: 6, kayit: 3, toplam: 4, medyan: 9.5 }),
        aralik('teslim_fatura', 'Teslim → fatura', { durum: 'acik', gun: null, gun_min: null, gun_max: null, kayit: 0, acik_kalem: 4, acik_gun: 131, medyan: 12, ton: 'uyari' }),
      ],
      etiketler: over.etiketler ?? [],
      kalem: over.kalem ?? 4,
      basis: { kural: 'uydurma kural', reference_date: '2026-07-23' },
    },
  }
}

function renderSurec(raw: unknown) {
  const s = parseSurec(raw)
  if (!s) throw new Error('surec yok')
  return render(<SurecZamanCizelgesi surec={s} firma="Deneme Firma" />)
}

describe('M6 süreç zaman çizelgesi', () => {
  it('adımlar sırayla; kilitli adımlar kilit bileşeninden, ERP adı "örnek, teyit edin" ile', () => {
    renderSurec(surecYaniti())
    const list = screen.getByRole('list', { name: 'Sipariş süreç adımları' })
    const items = within(list).getAllByRole('listitem')
    expect(items.map((li) => li.getAttribute('data-state'))).toEqual(['done', 'locked', 'done', 'partial', 'none', 'locked'])
    expect(items[1]).toHaveTextContent('kilitli')
    expect(screen.getByTestId('surec-kilit-siparis_olusturma')).toHaveTextContent('Sipariş oluşturma adımı')
    expect(screen.getByTestId('surec-kilit-odeme')).toHaveTextContent('Logo PAYTRANS.DATE_ (örnek, teyit edin)')
    // ERP adı olmayan katalog anahtarında ERP satırı uydurulmaz
    expect(screen.getByTestId('surec-kilit-siparis_olusturma')).not.toHaveTextContent('örnek, teyit edin')
    expect(screen.getByText(/Deneme Firma medyanı/)).toBeInTheDocument()
  })

  it('eksik adım "veri yok" yazar, 0 gün yazmaz; kalemler arası tarih aralığı ve kalem sayısı', () => {
    renderSurec(surecYaniti())
    const items = within(screen.getByRole('list', { name: 'Sipariş süreç adımları' })).getAllByRole('listitem')
    expect(items[4]).toHaveTextContent('veri yok')
    expect(items[4]).not.toHaveTextContent(/\b0 gün/)
    // Tur 38: yıl tekrarı yok (yıl ilk tarihte yazıldı); tam aralık ipucu + ekran okuyucu metninde
    const v = items[3]!.querySelector('.dui-timeline__value') as HTMLElement
    expect(v.querySelector('[aria-hidden="true"]')).toHaveTextContent(/^14\.05 – 20\.05$/)
    expect(v).toHaveAttribute('title', '14.05.2026 – 20.05.2026')
    expect(v.querySelector('.dui-sr')).toHaveTextContent('14.05.2026 – 20.05.2026')
    expect(items[3]).toHaveTextContent('3 / 4 kalemde tarih')
    // çok kalemde aralık en az–en çok; açık adım "131+ · açık" uyarı tonunda
    expect(screen.getByTestId('aralik-onay_teslim')).toHaveTextContent('0 – 6')
    const acik = screen.getByTestId('aralik-teslim_fatura')
    expect(acik).toHaveTextContent('131+ · açık')
    expect(acik).toHaveAttribute('data-ton', 'uyari')
    // boşluk etiketi zaman çizelgesinde: onay → teslim, teslim → fatura
    expect(items[2]).toHaveTextContent('0 – 6 gün')
    expect(items[3]).toHaveTextContent('131+ gün')
  })

  it('aralık veri yoksa hücre "veri yok"; medyan yoksa "veri yok" (0 değil)', () => {
    renderSurec(
      surecYaniti({
        araliklar: [aralik('talep_onay', 'Talep → onay', { durum: 'veri_yok', gun: null, gun_min: null, gun_max: null, kayit: 0, medyan: null, medyan_kayit: 0 })],
      }),
    )
    const row = screen.getByText('Talep → onay').closest('tr') as HTMLElement
    expect(within(row).getAllByText('veri yok')).toHaveLength(2)
    expect(row).not.toHaveTextContent(/\b0\b/)
  })

  it('yer tutucu onay kaydı gösterilir: "onay yok sayılır"; yer tutucu tarihli adım kesikli uyarı noktası', () => {
    renderSurec(
      surecYaniti({
        adimlar: [
          adim('talep', 'Talep'),
          adim('onay', 'Onay', { onay_kaydi: { durum: 'yalniz_yer_tutucu', gercek_adim: 0, yer_tutucu_adim: 6, yer_tutucu_tarih: '2100-01-01' } }),
          adim('teslim', 'Teslim', { durum: 'yer_tutucu', tarih: null, yer_tutucu_tarih: '2100-01-01' }),
        ],
      }),
    )
    const items = within(screen.getByRole('list', { name: 'Sipariş süreç adımları' })).getAllByRole('listitem')
    expect(items[1]).toHaveAttribute('data-state', 'placeholder')
    expect(items[1]).toHaveTextContent('onay kaydı 01.01.2100 yer tutucu · onay yok sayılır')
    expect(items[2]).toHaveAttribute('data-state', 'placeholder')
    expect(items[2]).toHaveTextContent('01.01.2100')
    expect(items[2]).toHaveTextContent('yer tutucu · hesaba girmez')
  })

  it('fatura < stok girişi süreç anlamı (nötr), fatura < onay şüphe (uyarı) etiketi; negatif gün eksi işaretiyle', () => {
    renderSurec(
      surecYaniti({
        araliklar: [aralik('teslim_fatura', 'Teslim → fatura', { gun: null, gun_min: -21, gun_max: -10, kayit: 24, toplam: 24, negatif: 24, medyan: 0 })],
        etiketler: [
          { key: 'fatura_stoktan_once', ton: 'bilgi', kayit: 24, metin: 'fatura stok girişinden önce — kaynak süreç anlamı (fatura malla gelir), hata değil' },
          { key: 'fatura_onaydan_once', ton: 'dikkat', kayit: 1, metin: 'fatura onaydan önce — şüphe (sipariş sonradan açılmış olabilir)' },
        ],
        kalem: 24,
      }),
    )
    expect(screen.getByTestId('aralik-teslim_fatura')).toHaveTextContent('−21 – −10')
    const et = screen.getByTestId('surec-etiketleri')
    expect(et).toHaveTextContent('24 kalem fatura stok girişinden önce')
    expect(et).toHaveTextContent('hata değil')
    expect(et).toHaveTextContent('1 kalem fatura onaydan önce — şüphe')
  })

  it('aralikMetni: tek değer, açık kalemli değer', () => {
    const s = parseSurec(surecYaniti())
    expect(s).not.toBeNull()
    const r = s?.araliklar[0]
    if (!r) throw new Error('aralık yok')
    expect(aralikMetni(r)).toBe('1')
    expect(aralikMetni({ ...r, acikKalem: 1, acikGun: 66 })).toBe('1 · 1 kalem 66+ · açık')
    expect(aralikMetni({ ...r, durum: 'veri_yok', gun: null, gunMin: null, gunMax: null })).toBeNull()
    expect(parseSurec({})).toBeNull()
  })
})

const PROFIL = {
  company_id: 3,
  durum: 'hesaplandi',
  harcama: { try: 83_000_000, kalem: 900, kur_yok: 2, tutar_bos: 0, siparis: 300, tedarikci: 146 },
  yogunlasma: {
    hhi: 1840,
    esik: 2500,
    yogun: false,
    tedarikci: 146,
    ilk3: [
      { supplier_id: 11, supplier: '<b>Uydurma Tarım</b>', harcama_try: 24_000_000, pay_pct: 29.5 },
      { supplier_id: 12, supplier: 'Uydurma Gıda', harcama_try: 11_000_000, pay_pct: 13.8 },
      { supplier_id: 13, supplier: 'Uydurma Plastik', harcama_try: 7_000_000, pay_pct: 9.1 },
    ],
    ilk3_pay_pct: 52.4,
    tedarikcisiz_kalem: 0,
    kur_yok: 2,
    kural: 'HHI kuralı (uydurma)',
  },
  kategoriler: {
    satirlar: [
      { grup_id: 1, kod: 'GDA', harcama_try: 54_600_000, pay_pct: 65.8, hhi: 2100, tedarikci: 40, yogun: false },
      { grup_id: 2, kod: 'ENR', harcama_try: 11_400_000, pay_pct: 13.7, hhi: 5000, tedarikci: 3, yogun: true },
    ],
    kategorisiz_try: 5_100_000,
    kategorisiz_pay_pct: 6.2,
    kategorisiz_kalem: 40,
    tedarikcisiz_try: null,
    tedarikcisiz_kalem: 0,
    kur_yok: 2,
    ad_kilidi: { katalog: 'grup_kategori_adlari', sutun: 'Grup şirketi işareti + kategori ADLARI', ozet: 'okunur kategori raporları', erp: {} },
    kural: 'uydurma',
  },
  egilim: {
    aylar: [
      { ay: '2026-01', harcama_try: 9_600_000, kalem: 100, kur_yok: 0 },
      { ay: '2026-02', harcama_try: null, kalem: 0, kur_yok: 0 },
      { ay: '2026-03', harcama_try: 12_400_000, kalem: 120, kur_yok: 2 },
    ],
    onceki_yil_verisi: false,
    tarihsiz_kalem: 0,
    donem: 'dönem (3 ay): 02.01.2026 – 30.03.2026',
    kural: 'uydurma',
  },
  basis: {},
}

function renderProfil(body: unknown, status = 200) {
  mockServer((url) => (url.pathname === '/api/icgoru/firma/3/profil' ? { status, body } : undefined))
  const qc = createQueryClient()
  qc.setDefaultOptions({ queries: { ...qc.getDefaultOptions().queries, retry: false } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        {/* çekmece AuthGate içinde çizilir; Egilim kural var mı diye /me okur (T8C, Ş1) — kuralsız yönetici */}
        <MeContext.Provider value={ADMIN as Me}>
          <FirmaProfilBolumu id={3} onOpen={() => {}} />
        </MeContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('M8 firma profili', () => {
  it('kategori dağılımı: kod + kategorisiz ayrı çubuk; ad kilidi tek bileşenden', async () => {
    renderProfil(PROFIL)
    const k = await screen.findByTestId('kategori-dagilimi')
    expect(k).toHaveTextContent('GDA')
    expect(k).toHaveTextContent('Kategorisiz')
    expect(k).toHaveTextContent('%6,2 · 40 kalem')
    expect(screen.getByText(/kur yok 2 kalem hariç\./)).toBeInTheDocument()
    expect(screen.getByText(/Grup şirketi işareti \+ kategori ADLARI/)).toBeInTheDocument()
  })

  it('HHI eşik Ayarlar’dan, ilk 3 tedarikçi; DB metni HTML olarak yorumlanmaz', async () => {
    renderProfil(PROFIL)
    const ilk3 = await screen.findByTestId('ilk3')
    expect(ilk3).toHaveTextContent('İlk 3 tedarikçi harcamanın %52,4’i')
    expect(ilk3).toHaveTextContent('<b>Uydurma Tarım</b> %29,5')
    expect(ilk3.querySelector('b')).toBeNull()
    expect(screen.getByText(/eşik 2\.500 \(Ayarlar\) · eşik altı · 146 tedarikçi/)).toBeInTheDocument()
    expect(screen.getByText('1.840')).toBeInTheDocument()
  })

  it('dönem eğilimi: boş ay "yok" (0 çizilmez), önceki yıl yok → karşılaştırma çizilmez', async () => {
    renderProfil(PROFIL)
    const fig = await screen.findByRole('figure', { name: 'Aylık harcama' })
    const cols = within(fig).getAllByRole('listitem')
    expect(cols).toHaveLength(3)
    expect(cols[1]).toHaveTextContent('yok')
    expect(cols[1]?.getAttribute('title')).toContain('veri yok (kalem yok)')
    expect(cols[0]).toHaveTextContent('9,6')
    expect(screen.getByTestId('egilim-notu')).toHaveTextContent('dönem (3 ay)')
    expect(screen.getByTestId('egilim-notu')).toHaveTextContent('Önceki yıl verisi yok: yıl karşılaştırması çizilmez.')
    expect(fig.querySelector('.dui-bars__ghost')).toBeNull()
  })

  it('firma verisi yoksa "hesaplanamaz" kartı, sıfır değil; uç hatasında hata kartı', async () => {
    renderProfil({ company_id: 3, durum: 'veri_yok', neden: 'bu dönemde firmanın siparişi yok — sıfır harcama değildir', harcama: null, yogunlasma: null, kategoriler: null, egilim: null })
    expect(await screen.findByText('Kategori, yoğunlaşma ve eğilim hesaplanamaz')).toBeInTheDocument()
    expect(screen.queryByTestId('kategori-dagilimi')).toBeNull()
    expect(parseFirmaProfil(null)).toBeNull()
  })

  it('uç hatası: hata kartı + tekrar dene', async () => {
    renderProfil({ detail: 'Kayıt bulunamadı' }, 404)
    expect(await screen.findByText('Firma profili alınamadı')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Tekrar dene/ })).toBeInTheDocument()
  })
})
