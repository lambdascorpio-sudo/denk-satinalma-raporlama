/**
 * Tur 31E — içe aktarmada dosyada olmayan kalemin silinmesi görünür: tek dosya "Önce dene" sonucunda ve paket tür
 * kartında tek satır turuncu uyarı + (i). Sayı 0 / alan yoksa uyarı YOK; replace'te ayrı uyarı yok (sayı mevcut uyarıda);
 * pakette "Atla" seçilince uyarı kalkar (kalem silinmez). Veri UYDURMA.
 */
import { afterEach, describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'
import { parseSonuc } from '../pages/iceriAktar/veri'

afterEach(() => sessionStorage.clear())

// ── tek dosya (yapıştır akışı; aynı SonucGorunumu) ─────────────────────────────────────────────────────────────

const TYPES = {
  orders: {
    label: 'Siparişler',
    fields: {
      order_no: { label: 'Sipariş No', required: true },
      company_code: { label: 'Firma Kodu', required: true },
      amount_excl_tax: { label: 'Tutar (KDV Hariç)', required: false },
    },
  },
}
const PREVIEW = {
  headers: ['SIP_NO', 'FIRMA', 'TUTAR'],
  preview_rows: [['1', '01', '10']],
  total_rows: 2,
  uyarilar: [],
  baslik: { ilk_satir_baslik: true },
  suggested_mappings: { orders: { order_no: 0, company_code: 1, amount_excl_tax: 2 } },
  tur_onerisi: { tur: 'tam_kayit', data_type: 'orders', gerekce: 'x' },
}
const BASE = {
  ok: true, inserted: 0, updated: 1, skipped: 0, errors: [], partial: false, quality: {}, total_rows: 1, dry_run: true,
  stopped_early: false, free_fields: [], free_fields_dropped: [], unmapped_empty_columns: [], sayac_birimi: 'siparis',
  items_replaced_orders: 1, items_deleted: 3, items_inserted: 1, items_alan_korunamadi: 0, replace_kapsami: null,
}
const KAYIP = { kalem_silinen_dosyada_yok: 2, kalem_azalan_siparis: 1, kalem_azalan_ornekler: ['UYD-A'] }

function h(dry: unknown): Handler {
  return (url, init) => {
    switch (url.pathname) {
      case '/api/import/paste/apply':
        return { status: 200, body: dry }
      case '/api/import/data-types':
        return { status: 200, body: TYPES }
      case '/api/import/runs':
        return { status: 200, body: { toplam: 0, kayitlar: [] } }
      case '/api/import/paste/preview':
        return { status: 200, body: PREVIEW }
      case '/api/settings/':
        return { status: 200, body: {} }
    }
    return happyHandler(url, init)
  }
}

async function onceDene(dry: unknown) {
  const user = userEvent.setup()
  mockServer(h(dry))
  renderApp('/iceri-aktar')
  await user.type(await screen.findByLabelText('Yapıştır'), 'x')
  await user.click(screen.getByRole('button', { name: 'Yapıştırılanı oku' }))
  const devam = await screen.findByRole('button', { name: 'Devam: veri türü' })
  await waitFor(() => expect(devam).toBeEnabled())
  await user.click(devam)
  await user.click(await screen.findByRole('button', { name: 'Sütunları eşle' }))
  await user.click(await screen.findByRole('button', { name: 'Tümünü onayla' }))
  await user.click(await screen.findByRole('button', { name: 'Önizle ve uygula' }))
  await screen.findByText('Önce dene · hiçbir veri değişmedi')
  return user
}

describe('31E tek dosya: dosyada olmayan kalem', () => {
  it('okuyucu: alan yoksa null (eski yanıt), varsa sayı + örnekler', () => {
    expect(parseSonuc({ ...BASE })!.kalemKaybi).toBeNull()
    expect(parseSonuc({ ...BASE, ...KAYIP })!.kalemKaybi).toEqual({ kalem: 2, siparis: 1, ornekler: ['UYD-A'] })
  })

  it('azalan kalem: tek satır turuncu uyarı + (i)', async () => {
    const user = await onceDene({ ...BASE, ...KAYIP })
    const u = screen.getByTestId('kalem-kaybi-uyari')
    expect(u).toHaveTextContent('1 siparişin 2 kalemi veritabanında var, dosyada yok: uygularsan silinecek · UYD-A')   // T31F metni
    expect(u.querySelector('[data-state="kismi"]')).not.toBeNull()
    await user.click(within(u).getByRole('button', { name: 'Dosyada olmayan kalem: dayanak' }))
    expect(await screen.findByText(/son yükleme öncekinin kalemlerini siler/)).toBeInTheDocument()
  })

  it('aynı/fazla kalem (sayı 0): uyarı YOK', async () => {
    await onceDene({ ...BASE, kalem_silinen_dosyada_yok: 0, kalem_azalan_siparis: 0, kalem_azalan_ornekler: [] })
    expect(screen.queryByTestId('kalem-kaybi-uyari')).not.toBeInTheDocument()
  })

  it('tümünü yaz: ayrı uyarı yok, sayı mevcut uyarıda', async () => {
    await onceDene({
      ...BASE, ...KAYIP,
      replace_kapsami: { firmalar: ['01'], birim: 'siparis', kayit_silinen: 2, kalem_silinen: 4 },
    })
    expect(screen.queryByTestId('kalem-kaybi-uyari')).not.toBeInTheDocument()
    expect(screen.getByText(/Bunların 2 kalemi dosyadaki 1 siparişe ait ama dosyada yok/)).toBeInTheDocument()
  })
})

// ── paket tür kartı ─────────────────────────────────────────────────────────────────────────────────────────────

const SIP_M = { order_no: 0, company_code: 1 }
function kaynak(id: string, dosyaId: string, dosya: string) {
  return {
    kaynak: id, dosya_id: dosyaId, dosya, sayfa: null, sayfa_sirasi: 1, sayfa_sayisi: 1, yukleme_belirteci: `y-${dosyaId}`,
    durum: 'hazir', nedenler: [], satir: 3,
    tur: { veri_turu: 'orders', puan: 94, emin: true, uymuyor: false, kanit: ['uydurma'], adaylar: [{ veri_turu: 'orders', puan: 94 }] },
    esleme: { veri_turu: 'orders', mapping: SIP_M, kaynagi: 'oneri', profil: null, eksik_zorunlu: [], tam: true, alan_sayisi: 2, sutun_sayisi: 2 },
    kapi: null, baslik: null,
  }
}
const K1 = kaynak('d1-s1', 'd1', 'hafta1.csv')
const K2 = kaynak('d2-s1', 'd2', 'hafta2.csv')
const dosya = (k: typeof K1) => ({
  dosya_id: k.dosya_id, kaynak: k.kaynak, ad: k.dosya, sayfa: null, satir: 3, uyumlu: true, durum: 'hazir', neden: null,
  mukerrer: { dosyalar_arasi: 1, veritabaninda: 1, dosya_ici: 0 },
})
// T31F: tek = sipariş türünde TEK kaynak (ikinci dosya başka tür — tek dosya pakete gitmez, iki dosya gider)
const K2_CARI = {
  ...kaynak('d2-s1', 'd2', 'cari.csv'),
  tur: { veri_turu: 'ledger', puan: 90, emin: true, uymuyor: false, kanit: ['uydurma'], adaylar: [{ veri_turu: 'ledger', puan: 90 }] },
  esleme: null,
}
function paket(kalemKaybi: unknown, tek = false) {
  const ks = tek ? [K1] : [K1, K2]
  const hepsi = tek ? [K1, K2_CARI] : [K1, K2]
  return {
    paket: 'pk1',
    dosyalar: hepsi.map((k) => ({ dosya_id: k.dosya_id, ad: k.dosya, hata: null, kaynaklar: [k.kaynak] })),
    kaynaklar: hepsi,
    sira: [],
    ozet: { tur_sayisi: 1 },
    turler: [{
      veri_turu: 'orders', etiket: 'sipariş', durum: 'hazir', guven: 94, emin: true, profil: null,
      esleme: { veri_turu: 'orders', kaynagi: 'oneri', tam: true, mapping: SIP_M }, temsilci: 'd1-s1',
      dosyalar: ks.map(dosya), dosya_sayisi: ks.length, farkli_dosya: 0, toplam_satir: 6, saglama: null, saglama_dosya: [],
      mukerrer: { dosyalar_arasi: 1, veritabaninda: 1, dosya_ici: 0, icerik_farkli: 1, toplam: 2, kimlik_var: true,
        kimlik_alanlari: ['company_code', 'order_no'], ornekler: [] },
      mukerrer_secim: 'guncelle',
      kalem_kaybi: kalemKaybi,
    }],
    mukerrer_secimleri: ['atla', 'guncelle', 'hepsi'],
    sure_sn: 900,
  }
}
const KK = { secim: 'guncelle', siparis: 2, kalem: 3, ornekler: ['UYD-A', 'UYD-N'], bolunmus_siparis: 2, bolunmus_kalem: 2,
  bolunmus_ornekler: ['UYD-A', 'UYD-N'], veritabani_siparis: 1, veritabani_kalem: 1 }

async function paketAc(kalemKaybi: unknown, tek = false, uygula?: (dry: boolean) => unknown) {
  const user = userEvent.setup()
  mockServer((url, init) => {
    if (uygula && url.pathname === '/api/import/paket/pk1/uygula') {
      return { status: 200, body: uygula(JSON.parse(String(init.body)).dry_run === true) }
    }
    switch (url.pathname) {
      case '/api/import/data-types':
        return { status: 200, body: TYPES }
      case '/api/import/runs':
        return { status: 200, body: { toplam: 0, sayfa: 1, adet: 20, kayitlar: [] } }
      case '/api/import/paket':
        return { status: 200, body: paket(kalemKaybi, tek) }
    }
    return happyHandler(url, init)
  })
  renderApp('/iceri-aktar')
  await user.upload(
    await screen.findByLabelText('bilgisayardan seçin'),
    [new File(['a'], 'hafta1.csv'), new File(['b'], tek ? 'cari.csv' : 'hafta2.csv')],
  )
  await screen.findByTestId('paket')
  await waitFor(() => expect(screen.getByTestId('paket-alt-bar')).not.toHaveTextContent('önizlemesi sürüyor'))
  return user
}
const turKarti = () => screen.getAllByTestId('paket-tur').find((e) => e.getAttribute('data-tur') === 'orders')!

describe('31E paket tür kartı: bölünmüş sipariş', () => {
  it('güncelle (varsayılan): uyarı görünür, bölünmüş sayı + (i); Atla seçilince kalkar', async () => {
    const user = await paketAc(KK)
    const t = turKarti()
    const u = within(t).getByTestId('tur-kalem-kaybi')
    // T31F (DÜŞÜK-3): kayıp veritabanından ve/veya paketin önceki dosyasından — ikisi ayrı söylenir
    expect(u).toHaveTextContent('2 siparişin 3 kalemi dosyada yok: uygularsan silinecek (veritabanında 1, paketin önceki dosyasında 2 sipariş) · UYD-A, UYD-N')
    expect(within(u).getByRole('button', { name: /dosyada olmayan kalem: dayanak/ })).toBeInTheDocument()
    await user.click(within(within(t).getByTestId('tur-mukerrer')).getByRole('radio', { name: 'Atla' }))
    expect(within(turKarti()).queryByTestId('tur-kalem-kaybi')).not.toBeInTheDocument()
  })

  it('kayıp 0 ya da alan yok (eski yanıt): uyarı YOK', async () => {
    await paketAc({ ...KK, siparis: 0, kalem: 0, ornekler: [], bolunmus_siparis: 0, bolunmus_kalem: 0, bolunmus_ornekler: [] })
    expect(within(turKarti()).queryByTestId('tur-kalem-kaybi')).not.toBeInTheDocument()
  })

  it('veritabanı okunamadı (null): "ölçülemedi" yazar, 0 uydurulmaz (T31F)', async () => {
    await paketAc({ ...KK, siparis: null, kalem: null, veritabani_siparis: null, veritabani_kalem: null })
    const u = within(turKarti()).getByTestId('tur-kalem-kaybi')
    expect(u).toHaveTextContent('Dosyada olmayan kalem ölçülemedi: veritabanı okunamadı')
    expect(u).not.toHaveTextContent('0 kalem')
  })

  it('yalnız paketin önceki dosyasından (yeni sipariş): veritabanı denmez (T31F DÜŞÜK-3)', async () => {
    await paketAc({ ...KK, siparis: 1, kalem: 2, ornekler: ['UYD-H'], bolunmus_siparis: 1, bolunmus_kalem: 2,
      bolunmus_ornekler: ['UYD-H'], veritabani_siparis: 0, veritabani_kalem: 0 })
    const u = within(turKarti()).getByTestId('tur-kalem-kaybi')
    expect(u).toHaveTextContent('1 siparişin 2 kalemi dosyada yok: uygularsan silinecek (paketin önceki dosyasında 1 sipariş) · UYD-H')
    expect(u).not.toHaveTextContent('veritabanında')
  })
})

// ── Tur 31F (DENETIM-31E ORTA-2): tek kaynaklı paket — tür kartı yok, uyarı kaynak kartında + kuru/sonuç sayaçları ──

const TEK_KK = { ...KK, siparis: 1, kalem: 2, ornekler: ['UYD-A'], bolunmus_siparis: 0, bolunmus_kalem: 0, bolunmus_ornekler: [],
  veritabani_siparis: 1, veritabani_kalem: 2 }
function tekSonuc(dry: boolean) {
  return {
    ok: true, durum: 'tamam', metin: 'metin', paket_kimligi: 'pk-abc123', dry_run: dry,
    kaynaklar: [{
      kaynak: 'd1-s1', dosya: 'hafta1.csv', sayfa: null, veri_turu: 'orders', sira: 1, mode: 'merge', durum: 'uygulandi',
      import_run_id: dry ? null : 7, inserted: 0, updated: 1, skipped: 0, hata_sayisi: 0, yedek: dry ? null : 'y.db',
      replace_kapsami: null, uyari: null, kalem_silinen_dosyada_yok: 2, kalem_azalan_siparis: 1, kalem_azalan_ornekler: ['UYD-A'],
    }],
    uyarilar: [],
  }
}
const kaynakKarti = () => screen.getAllByTestId('paket-kaynak').find((e) => e.getAttribute('data-kaynak') === 'd1-s1')!

describe('31F tek kaynaklı paket: uyarı kaynak kartında, kuru ve sonuç sayaçlarında', () => {
  it('önizleme: tür kartı yok, kaynak kartında uyarı', async () => {
    await paketAc(TEK_KK, true)
    expect(screen.queryAllByTestId('paket-tur')).toHaveLength(0)
    expect(within(kaynakKarti()).getByTestId('tur-kalem-kaybi')).toHaveTextContent(
      '1 siparişin 2 kalemi dosyada yok: uygularsan silinecek (veritabanında 1 sipariş) · UYD-A',
    )
  })

  it('kayıp 0: kaynak kartında uyarı YOK', async () => {
    await paketAc({ ...TEK_KK, siparis: 0, kalem: 0, ornekler: [], veritabani_siparis: 0, veritabani_kalem: 0 }, true)
    expect(within(kaynakKarti()).queryByTestId('tur-kalem-kaybi')).not.toBeInTheDocument()
  })

  it('Önce dene: kuru özet ve kart sayacı', async () => {
    const user = await paketAc(TEK_KK, true, tekSonuc)
    await user.click(screen.getByRole('button', { name: /Önce dene/ }))
    expect(await screen.findByTestId('paket-kuru-kalem')).toHaveTextContent('2 kalem dosyada yok, uygularsan silinecek.')
    expect(within(kaynakKarti()).getByTestId('kart-kuru')).toHaveTextContent('2 kalem dosyada yok, silinecek (1 sipariş: UYD-A)')
  })

  it('Paketi uygula: sonuç satırında sayaç', async () => {
    const user = await paketAc(TEK_KK, true, tekSonuc)
    await user.click(screen.getByRole('button', { name: /^Paketi uygula/ }))
    const s = await screen.findByTestId('paket-sonuc')
    const satir = within(s).getAllByTestId('sonuc-satir').find((e) => e.getAttribute('data-kaynak') === 'd1-s1')!
    expect(satir).toHaveTextContent('2 kalem dosyada yok, silindi (1 sipariş: UYD-A)')
  })
})
