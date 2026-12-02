/**
 * Tur 19C (Mesaj 15): toplu içe aktarma paketi ekranı — haller, düğme durumları, KAPI cevapları (1: geri al kısayolu
 * yalnız tek uygulanan kaynakta · 2: Tümünü yaz varsa TEK onay penceresi), ön kontrol reddi, süre doldu, giriş kuralı.
 * Veriler uydurmadır.
 */
import { afterEach, describe, expect, it } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'
import {
  BOS_KARAR,
  geriAlKisayolu,
  kaynakHali,
  parsePaket,
  parsePaketSonuc,
  retOku,
  siraHesapla,
  sonucBirlestir,
  uygulaDurumu,
  type Karar,
  type KaynakHali,
} from '../pages/iceriAktar/paket'
import type { VeriTuru } from '../pages/iceriAktar/veri'

afterEach(() => sessionStorage.clear())

const TYPES = {
  orders: {
    label: 'Siparişler',
    fields: {
      order_no: { label: 'Sipariş No', required: true },
      company_code: { label: 'Firma Kodu', required: true },
      quantity: { label: 'Miktar', required: false },
    },
  },
  requisitions: {
    label: 'Talepler',
    fields: { req_no: { label: 'Talep No', required: true } },
  },
  quotes: {
    label: 'Teklifler',
    fields: {
      rfq_no: { label: 'Teklif No', required: true },
      unit_price: { label: 'Birim Fiyat', required: false },
    },
  },
  ledger: {
    label: 'Borç-Alacak',
    fields: {
      cari: { label: 'Cari', required: true },
      borc: { label: 'Borç', required: false },
    },
  },
}
const TURLER: VeriTuru[] = Object.entries(TYPES).map(([key, t]) => ({
  key,
  label: t.label,
  fields: Object.entries(t.fields).map(([k, f]) => ({
    key: k,
    label: f.label,
    required: f.required,
  })),
})) as unknown as VeriTuru[]

const KAPI = {
  onceki_run_id: 3,
  olculer: [],
  uyarilar: [
    {
      olcu: 'sifir_fiyat',
      onceki: 0,
      simdi: 41,
      oran: null,
      metin: '41 satırda Birim Fiyat 0 · önceki yüklemede 0 satır vardı',
    },
  ],
  metin: '1 uyarı',
}

type KaynakAyar = Partial<{
  durum: string
  nedenler: string[]
  tur: Record<string, unknown> | null
  esleme: Record<string, unknown> | null
  kapi: unknown
  satir: number
}>
function kaynak(id: string, dosyaId: string, dosya: string, sayfa: string | null, sira: number, sayi: number, a: KaynakAyar = {}) {
  return {
    kaynak: id,
    dosya_id: dosyaId,
    dosya,
    sayfa,
    sayfa_sirasi: sira,
    sayfa_sayisi: sayi,
    yukleme_belirteci: `y-${dosyaId}`,
    durum: a.durum ?? 'hazir',
    nedenler: a.nedenler ?? [],
    satir: a.satir ?? 120,
    tur:
      a.tur === undefined
        ? {
            veri_turu: 'orders',
            puan: 94,
            emin: true,
            uymuyor: false,
            kanit: ['Sipariş No ve Firma Kodu sütunları var'],
            adaylar: [{ veri_turu: 'orders', puan: 94 }],
          }
        : a.tur,
    esleme:
      a.esleme === undefined
        ? {
            veri_turu: 'orders',
            mapping: { order_no: 0, company_code: 1 },
            kaynagi: 'oneri',
            profil: null,
            eksik_zorunlu: [],
            tam: true,
            alan_sayisi: 2,
            sutun_sayisi: 3,
          }
        : a.esleme,
    kapi: a.kapi ?? null,
    baslik: null,
  }
}
const SIPARIS = kaynak('d1-s1', 'd1', 'uyd-a.xlsx', 'Siparisler', 1, 2)
const TEKLIF = kaynak('d1-s2', 'd1', 'uyd-a.xlsx', 'Teklifler', 2, 2, {
  durum: 'onay_bekler',
  nedenler: ['Güvenlik kapısı uyarısı — uygulamak için gerekçe gerekir: 41 satırda Birim Fiyat 0'],
  tur: {
    veri_turu: 'quotes',
    puan: 88,
    emin: true,
    uymuyor: false,
    kanit: ['Teklif No var'],
    adaylar: [],
  },
  esleme: {
    veri_turu: 'quotes',
    mapping: { rfq_no: 0, unit_price: 2 },
    kaynagi: 'oneri',
    profil: null,
    eksik_zorunlu: [],
    tam: true,
    alan_sayisi: 2,
    sutun_sayisi: 3,
  },
  kapi: KAPI,
})
const CARI = kaynak('d2-s1', 'd2', 'uyd-b.csv', null, 1, 1, {
  durum: 'onay_bekler',
  nedenler: ['Veri türü belirsiz — Borç ve Alacak sütunları var'],
  tur: {
    veri_turu: 'ledger',
    puan: 58,
    emin: false,
    uymuyor: false,
    kanit: ['Borç ve Alacak sütunları var'],
    adaylar: [
      { veri_turu: 'ledger', puan: 58 },
      { veri_turu: 'orders', puan: 41 },
    ],
  },
  esleme: {
    veri_turu: 'ledger',
    mapping: { cari: 0, borc: 1 },
    kaynagi: 'oneri',
    profil: null,
    eksik_zorunlu: [],
    tam: true,
    alan_sayisi: 2,
    sutun_sayisi: 2,
  },
})
const GIZLI = {
  kaynak: 'd3-s1',
  dosya_id: 'd3',
  dosya: 'gizli.xlsx',
  sayfa: null,
  sayfa_sirasi: 1,
  sayfa_sayisi: 1,
  yukleme_belirteci: null,
  durum: 'hata',
  nedenler: ['Dosya parola korumalı — açılamadı'],
  satir: null,
  tur: null,
  esleme: null,
  kapi: null,
  baslik: null,
}

function paketYaniti(
  kaynaklar: unknown[],
  dosyalar?: {
    dosya_id: string
    ad: string
    hata?: string | null
    kaynaklar: string[]
  }[],
) {
  const ks = kaynaklar as { kaynak: string; dosya_id: string; dosya: string }[]
  const ds =
    dosyalar ??
    [...new Map(ks.map((k) => [k.dosya_id, k])).values()].map((k) => ({
      dosya_id: k.dosya_id,
      ad: k.dosya,
      yukleme_belirteci: null,
      hata: k.dosya === 'gizli.xlsx' ? 'Dosya parola korumalı — açılamadı' : null,
      kaynaklar: ks.filter((x) => x.dosya_id === k.dosya_id).map((x) => x.kaynak),
    }))
  return {
    paket: 'pk1',
    dosyalar: ds,
    kaynaklar,
    sira: [],
    ozet: {},
    sure_sn: 900,
  }
}

type Uygula = (b: {
  dry_run: boolean
  kaynaklar: {
    kaynak: string
    mode: string
    veri_turu: string
    replace_onay: boolean
    gerekce: string
    mapping: Record<string, number>
  }[]
}) => { status: number; body: unknown }

function handler(kaynaklar: unknown[], uygula?: Uygula, ek?: Handler): Handler {
  return (url, init) => {
    const r = ek?.(url, init)
    if (r) return r
    switch (url.pathname) {
      case '/api/import/data-types':
        return { status: 200, body: TYPES }
      case '/api/import/runs':
        return {
          status: 200,
          body: { toplam: 0, sayfa: 1, adet: 20, kayitlar: [] },
        }
      case '/api/import/paket':
      case '/api/import/paket/pk1/dosya':
        return { status: 200, body: paketYaniti(kaynaklar) }
      case '/api/import/paket/pk1':
        return { status: 200, body: { ok: true } }
      case '/api/import/preview':
        return {
          status: 200,
          body: {
            headers: ['A', 'B', 'C'],
            preview_rows: [['1', '2', '3']],
            total_rows: 120,
            sheets: [],
            uyarilar: [],
            suggested_mappings: {
              orders: { order_no: 0, company_code: 1, quantity: null },
              ledger: { cari: 0, borc: 1 },
            },
          },
        }
      case '/api/import/paket/pk1/uygula':
        if (uygula) return uygula(JSON.parse(String(init.body)))
    }
    return happyHandler(url, init)
  }
}

function sonuc(
  durum: string,
  kaynaklar: {
    kaynak: string
    durum: string
    sayfa?: string | null
    dosya?: string
    run?: number
    uyari?: string
    hata?: unknown
    replace?: unknown
    mode?: string
  }[],
  dry = false,
) {
  return {
    ok: durum === 'tamam' || durum === 'tamam_uyarili',
    durum,
    metin: 'metin',
    paket_kimligi: dry ? 'pk-kuru' : 'pk-abc123',
    dry_run: dry,
    kaynaklar: kaynaklar.map((k, i) => ({
      kaynak: k.kaynak,
      dosya: k.dosya ?? 'uyd-a.xlsx',
      sayfa: k.sayfa === undefined ? 'Siparisler' : k.sayfa,
      veri_turu: 'orders',
      sira: i + 1,
      mode: k.mode ?? 'merge',
      durum: k.durum,
      import_run_id: k.durum === 'uygulandi' && !dry ? (k.run ?? 10 + i) : null,
      inserted: k.durum === 'uygulandi' ? 100 : null,
      updated: k.durum === 'uygulandi' ? 5 : null,
      skipped: k.durum === 'uygulandi' ? 1 : null,
      hata_sayisi: 0,
      yedek: k.durum === 'uygulandi' && !dry ? `yedek-${i}.db` : null,
      replace_kapsami: k.replace ?? null,
      uyari: k.uyari ?? null,
      hata: k.hata ?? null,
    })),
    hata: null,
    uyarilar: kaynaklar.filter((k) => k.uyari).map((k) => ({ kaynak: k.kaynak, metin: k.uyari })),
    geri_alinabilir: [],
  }
}

async function paketAc(kaynaklar: unknown[], uygula?: Uygula, ek?: Handler) {
  const user = userEvent.setup()
  const srv = mockServer(handler(kaynaklar, uygula, ek))
  renderApp('/iceri-aktar')
  const input = await screen.findByLabelText('bilgisayardan seçin')
  await user.upload(input, [new File(['x'], 'uyd-a.xlsx'), new File(['a,b'], 'uyd-b.csv')])
  await screen.findByTestId('paket')
  await waitFor(() => expect(screen.getByTestId('paket-alt-bar')).not.toHaveTextContent('önizlemesi sürüyor'))
  return { user, ...srv }
}
const uygulaDugmesi = () => screen.getByRole('button', { name: /^Paketi uygula/ })

describe('Paket kararları (saf)', () => {
  const P = parsePaket(paketYaniti([SIPARIS, TEKLIF, CARI, GIZLI]))!
  const hal = (kr: Record<string, Karar> = {}) =>
    Object.fromEntries(P.kaynaklar.map((k) => [k.kaynak, kaynakHali(k, kr[k.kaynak], TURLER)])) as Record<string, KaynakHali>

  it('belirsiz tür ve gerekçesiz kapı bekletir; tür seçilip gerekçe yazılınca hazır', () => {
    const h = hal()
    expect(h['d1-s1']!.bekleyen).toEqual([])
    expect(h['d1-s2']!.bekleyen).toEqual(['Güvenlik kapısı uyarısı — gerekçe gerekir'])
    expect(h['d2-s1']!.bekleyen).toEqual(['Veri türü belirsiz'])
    expect(h['d3-s1']!.dahil).toBe(false)
    const d = uygulaDurumu(P, h, {}, 0)
    expect(d).toMatchObject({
      kapali: true,
      bekleyen: 2,
      uygulanacak: 3,
      neden: '2 kaynak kararınızı bekliyor.',
    })
    const kr = {
      'd1-s2': { ...BOS_KARAR, gerekce: 'numune teklifleri 0 TL' },
      'd2-s1': { ...BOS_KARAR, veriTuru: 'ledger', turSecildi: true },
    }
    expect(uygulaDurumu(P, hal(kr), kr, 0)).toMatchObject({
      kapali: false,
      bekleyen: 0,
      neden: '3 kaynak hazır',
    })
    // önizlemesi süren dosya varken kapalı
    expect(uygulaDurumu(P, hal(kr), kr, 2)).toMatchObject({
      kapali: true,
      neden: '2 dosyanın önizlemesi sürüyor · bitmeden uygulanamaz',
    })
  })

  it('Tümünü yaz onaysız bekletir; eksik zorunlu alan adıyla; atlanan kaynak tür seçilince pakete girer', () => {
    const kr = { 'd1-s1': { ...BOS_KARAR, mode: 'replace' as const } }
    expect(hal(kr)['d1-s1']!.bekleyen).toEqual(['“Tümünü yaz” onayı verilmedi'])
    const eksik = parsePaket(
      paketYaniti([
        kaynak('x', 'd9', 'e.csv', null, 1, 1, {
          esleme: {
            veri_turu: 'orders',
            mapping: { order_no: 0 },
            kaynagi: 'oneri',
            eksik_zorunlu: [],
          },
        }),
      ]),
    )!
    expect(kaynakHali(eksik.kaynaklar[0]!, undefined, TURLER).bekleyen).toEqual(['Zorunlu alan eşlenmedi: Firma Kodu'])
    const atl = parsePaket(
      paketYaniti([
        kaynak('o', 'd9', 'e.xlsx', 'Ozet', 2, 2, {
          durum: 'atlandi',
          nedenler: ['Boş sayfa — veri satırı yok'],
          tur: null,
          esleme: null,
        }),
      ]),
    )!
    expect(kaynakHali(atl.kaynaklar[0]!, undefined, TURLER).dahil).toBe(false)
    const secili = kaynakHali(
      atl.kaynaklar[0]!,
      {
        ...BOS_KARAR,
        veriTuru: 'ledger',
        turSecildi: true,
        mapping: { cari: 0 },
      },
      TURLER,
    )
    expect(secili).toMatchObject({ dahil: true, bekleyen: [] })
    expect(uygulaDurumu(atl, { o: kaynakHali(atl.kaynaklar[0]!, undefined, TURLER) }, {}, 0)).toMatchObject({ kapali: true, neden: 'Uygulanacak kaynak yok' })
  })

  it('sıra sunucu kuralıyla: tür sırası, tür içinde önce tümünü yaz, eşitlikte istek sırası', () => {
    const p = parsePaket(paketYaniti([CARI, TEKLIF, SIPARIS, kaynak('d4-s1', 'd4', 'c.csv', null, 1, 1)]))!
    const kr = { 'd4-s1': { ...BOS_KARAR, mode: 'replace' as const } }
    const h = Object.fromEntries(p.kaynaklar.map((k) => [k.kaynak, kaynakHali(k, kr[k.kaynak as 'd4-s1'], TURLER)]))
    expect(siraHesapla(p.kaynaklar, h, kr)).toEqual(['d4-s1', 'd1-s1', 'd1-s2', 'd2-s1'])
  })

  it('KAPI 1: "Uygulananı geri al" kısayolu yalnız tek kaynak uygulandıysa', () => {
    const bir = parsePaketSonuc(
      sonuc('yarim', [
        { kaynak: 'a', durum: 'uygulandi' },
        { kaynak: 'b', durum: 'hata' },
        { kaynak: 'c', durum: 'yapilmadi' },
      ]),
    )!
    expect(geriAlKisayolu(bir)?.kaynak).toBe('a')
    const iki = parsePaketSonuc(
      sonuc('yarim', [
        { kaynak: 'a', durum: 'uygulandi' },
        { kaynak: 'b', durum: 'uygulandi' },
        { kaynak: 'c', durum: 'hata' },
      ]),
    )!
    expect(geriAlKisayolu(iki)).toBeNull()
    const tamam = parsePaketSonuc(sonuc('tamam', [{ kaynak: 'a', durum: 'uygulandi' }]))!
    expect(geriAlKisayolu(tamam)).toBeNull()
  })

  it('yeniden deneme sonucu öncekiyle birleşir; ret kaynakları adıyla işaretler', () => {
    const once = parsePaketSonuc(
      sonuc('yarim', [
        { kaynak: 'a', durum: 'uygulandi' },
        { kaynak: 'b', durum: 'hata' },
      ]),
    )!
    const sonra = parsePaketSonuc(sonuc('tamam', [{ kaynak: 'b', durum: 'uygulandi' }]))!
    const b = sonucBirlestir(once, sonra)
    expect(b.durum).toBe('tamam')
    expect(b.kaynaklar.map((k) => [k.kaynak, k.sira])).toEqual([
      ['a', 1],
      ['b', 2],
    ])
    const r = retOku(
      {
        mesaj: 'Aynı firmaya iki tümünü yaz',
        alan: 'mode',
        cakismalar: [
          {
            veri_turu: 'orders',
            firmalar: ['F1'],
            kaynaklar: [{ kaynak: 'd1-s1' }, { kaynak: 'd2-s1' }],
          },
        ],
      },
      P,
    )
    expect(Object.keys(r.kaynaklar)).toEqual(['d1-s1', 'd2-s1'])
    expect(retOku({ mesaj: 'gerekçesiz', kaynaklar: [{ kaynak: 'd1-s2', kapi: KAPI }] }, P).kaynaklar['d1-s2']).toMatch(/Gerekçe yazılmadı/)
  })
})

describe('Paket ekranı (Mesaj 15)', () => {
  it('çok dosya → paket: dosya başlığı gruplar, kaynak kartı, okunamayan dosya, salt okunur sıra, kapalı düğmenin nedeni', async () => {
    const { calls } = await paketAc([SIPARIS, TEKLIF, CARI, GIZLI])
    // dosyalar teker teker: ilk POST /paket, sonraki POST /paket/{id}/dosya
    expect(calls.filter((c) => c.method === 'POST').map((c) => c.path)).toEqual(['/api/import/paket', '/api/import/paket/pk1/dosya'])
    const kartlar = screen.getAllByTestId('paket-kaynak')
    expect(kartlar.map((k) => k.getAttribute('data-durum'))).toEqual(['hazir', 'onay_bekler', 'onay_bekler'])
    expect(within(kartlar[0]!).getByText('2 sayfadan 1.')).toBeInTheDocument()
    expect(screen.getByText('Dosya parola korumalı — açılamadı')).toBeInTheDocument()
    expect(screen.getByTestId('paket-sira')).toHaveTextContent('Sipariş')
    expect(screen.getByTestId('paket-sira')).toHaveTextContent('Borç-Alacak')
    expect(screen.getByTestId('paket-ozet')).toHaveTextContent('2 onay bekliyor')
    expect(screen.getByTestId('paket-ozet')).toHaveTextContent('1 dosya okunamadı')
    expect(uygulaDugmesi()).toBeDisabled()
    expect(uygulaDugmesi()).toHaveTextContent('Paketi uygula (3 kaynak)')
    expect(screen.getByTestId('paket-alt-bar')).toHaveTextContent('2 kaynak kararınızı bekliyor.')
    // kart kenarı bekleyen kararda uyarı tonu
    expect(kartlar[1]!.querySelector('.dui-card')).toHaveAttribute('data-tone', 'uyari')
  })

  it('tür onayı + gerekçe → uygula; gövde tür ve eşlemeyi açıkça taşır; tamam_uyarili sonucu ve kaynak başına Geri al', async () => {
    let govde: Parameters<Uygula>[0] | null = null
    const { user } = await paketAc([SIPARIS, TEKLIF, CARI], (b) => {
      govde = b
      return {
        status: 200,
        body: sonuc('tamam_uyarili', [
          { kaynak: 'd1-s1', durum: 'uygulandi' },
          { kaynak: 'd1-s2', durum: 'uygulandi', sayfa: 'Teklifler' },
          {
            kaynak: 'd2-s1',
            durum: 'uygulandi',
            sayfa: null,
            dosya: 'uyd-b.csv',
            uyari: 'uyarı: 0 kayıt yazıldı',
          },
        ]),
      }
    })
    const cari = screen.getAllByTestId('paket-kaynak')[2]!
    await user.click(within(cari).getByRole('radio', { name: 'Borç-Alacak' }))
    await user.type(screen.getByLabelText('Yine de uygula gerekçesi'), 'numune teklifleri')
    await waitFor(() => expect(uygulaDugmesi()).toBeEnabled())
    await user.click(uygulaDugmesi())
    const s = await screen.findByTestId('paket-sonuc')
    expect(s).toHaveAttribute('data-durum', 'tamam_uyarili')
    expect(govde!.dry_run).toBe(false)
    expect(govde!.kaynaklar.map((k) => [k.kaynak, k.veri_turu])).toEqual([
      ['d1-s1', 'orders'],
      ['d1-s2', 'quotes'],
      ['d2-s1', 'ledger'],
    ])
    expect(govde!.kaynaklar[1]!.gerekce).toBe('numune teklifleri')
    expect(govde!.kaynaklar[0]!.mapping).toEqual({
      order_no: 0,
      company_code: 1,
    })
    expect(within(s).getByText('Paket uygulandı · 3 / 3 kaynak')).toBeInTheDocument()
    expect(within(s).getByTestId('paket-uyari')).toHaveTextContent('0 kayıt yazıldı')
    // Tur 53 P3 (BİLEREK değişti): kaynak başına Geri al kalktı — tek bağlantı Ayarlar › Veri bakımı › Yüklemeler'e
    // (geri al yalnız son yüklemede; sunucu da zorlar)
    expect(within(s).getAllByRole('button', { name: /geri al$/ })).toHaveLength(1)
    expect(within(s).getByText('pk-abc123')).toBeInTheDocument()
    await user.click(within(s).getByRole('button', { name: 'Yüklemeler’de geri al' }))
    expect(screen.getByTestId('location')).toHaveTextContent('/ayarlar/veri/yuklemeler')
    expect(screen.getByTestId('location')).not.toHaveTextContent('islem=geri_al')
  })

  it('KAPI 2: Tümünü yaz kaynağı varsa Paketi uygula önce dener ve TEK onay penceresi açar (silinecek + firmalar)', async () => {
    const istekler: boolean[] = []
    const { user } = await paketAc([SIPARIS], (b) => {
      istekler.push(b.dry_run)
      expect(b.kaynaklar[0]!.mode).toBe('replace')
      if (b.dry_run)
        return {
          status: 200,
          body: sonuc(
            'tamam',
            [
              {
                kaynak: 'd1-s1',
                durum: 'uygulandi',
                mode: 'replace',
                replace: {
                  birim: 'siparis',
                  kayit_silinen: 2874,
                  kalem_silinen: 9000,
                  firmalar: ['Uyd Ambalaj (120)'],
                },
              },
            ],
            true,
          ),
        }
      expect(b.kaynaklar[0]!.replace_onay).toBe(true)
      return {
        status: 200,
        body: sonuc('tamam', [{ kaynak: 'd1-s1', durum: 'uygulandi', mode: 'replace' }]),
      }
    })
    await user.selectOptions(screen.getByLabelText('Siparisler yazma biçimi'), 'replace')
    expect(uygulaDugmesi()).toBeDisabled()
    await user.click(screen.getByLabelText('Anladım, silip yeniden yaz'))
    await user.click(uygulaDugmesi())
    const pencere = await screen.findByRole('dialog')
    expect(within(pencere).getByTestId('replace-onay')).toHaveTextContent('2.874 sipariş ve 9.000 kalem silinecek · firmalar: Uyd Ambalaj (120)')
    expect(pencere).toHaveTextContent('Geri alınamaz değil: her kaynak kendi yedeğiyle ayrı geri alınır.')
    expect(istekler).toEqual([true])
    await user.click(within(pencere).getByRole('button', { name: 'Silip paketi uygula' }))
    await screen.findByTestId('paket-sonuc')
    expect(istekler).toEqual([true, false])
  })

  it('Tümünü yaz yoksa onay penceresi yok: tek istek', async () => {
    const istekler: boolean[] = []
    const { user } = await paketAc([SIPARIS], (b) => {
      istekler.push(b.dry_run)
      return {
        status: 200,
        body: sonuc('tamam', [{ kaynak: 'd1-s1', durum: 'uygulandi' }]),
      }
    })
    await user.click(uygulaDugmesi())
    await screen.findByTestId('paket-sonuc')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(istekler).toEqual([false])
  })

  it('yarım paket: tek uygulanan → "Uygulananı geri al" görünür; iki uygulanan → gizli; kalanlar yeniden denenir', async () => {
    let tur = 0
    const { user } = await paketAc([SIPARIS, kaynak('d2-s1', 'd2', 'uyd-b.csv', null, 1, 1)], () => {
      tur += 1
      return tur === 1
        ? {
            status: 200,
            body: sonuc('yarim', [
              { kaynak: 'd1-s1', durum: 'uygulandi' },
              {
                kaynak: 'd2-s1',
                durum: 'hata',
                sayfa: null,
                dosya: 'uyd-b.csv',
                hata: {
                  kaynak: 'd2-s1',
                  http: 409,
                  mesaj: 'Sipariş No bu dosyada iki kez',
                },
              },
            ]),
          }
        : {
            status: 200,
            body: sonuc('tamam', [
              {
                kaynak: 'd2-s1',
                durum: 'uygulandi',
                sayfa: null,
                dosya: 'uyd-b.csv',
              },
            ]),
          }
    })
    await user.click(uygulaDugmesi())
    const s = await screen.findByTestId('paket-sonuc')
    expect(s).toHaveAttribute('data-durum', 'yarim')
    expect(within(s).getByText(/Yarım paket · 2 kaynaktan 1’i uygulandı/)).toBeInTheDocument()
    expect(within(s).getByText(/Sipariş No bu dosyada iki kez · HTTP 409/)).toBeInTheDocument()
    expect(within(s).getByRole('button', { name: 'Yüklemeler’de geri al' })).toBeInTheDocument() // Tur 53 P3: kısayol yerine
    await user.click(
      within(s).getByRole('button', {
        name: 'Kalanları yeniden dene (1 kaynak)',
      }),
    )
    await waitFor(() => expect(screen.getByTestId('paket-sonuc')).toHaveAttribute('data-durum', 'tamam'))
    expect(within(screen.getByTestId('paket-sonuc')).getAllByTestId('sonuc-satir')).toHaveLength(2)
    expect(screen.queryByRole('button', { name: 'Uygulananı geri al' })).not.toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Yüklemeler’de geri al' })).toHaveLength(1)
  })

  it('yarım pakette iki kaynak uygulandıysa kısayol gizli, her satır kendi Geri al’ını taşır', async () => {
    const { user } = await paketAc([SIPARIS, CARI, kaynak('d4-s1', 'd4', 'c.csv', null, 1, 1)], () => ({
      status: 200,
      body: sonuc('yarim', [
        { kaynak: 'd1-s1', durum: 'uygulandi' },
        { kaynak: 'd4-s1', durum: 'uygulandi' },
        {
          kaynak: 'd2-s1',
          durum: 'hata',
          hata: { http: 503, mesaj: 'Veritabanına bağlanılamadı' },
        },
      ]),
    }))
    await user.click(
      within(screen.getAllByTestId('paket-kaynak')[1]!).getByRole('radio', {
        name: 'Borç-Alacak',
      }),
    )
    await user.click(uygulaDugmesi())
    const s = await screen.findByTestId('paket-sonuc')
    expect(within(s).queryByRole('button', { name: 'Uygulananı geri al' })).not.toBeInTheDocument()
    // Tur 53 P3 (BİLEREK değişti): satır başına Geri al yok; tek bağlantı Yüklemeler'e
    expect(within(s).getAllByRole('button', { name: /geri al$/ })).toHaveLength(1)
    expect(within(s).getByRole('button', { name: 'Yüklemeler’de geri al' })).toBeInTheDocument()
  })

  it('hiçbiri: başlık ve "Önizlemeye dön"', async () => {
    const { user } = await paketAc([SIPARIS], () => ({
      status: 200,
      body: sonuc('hicbiri', [
        {
          kaynak: 'd1-s1',
          durum: 'hata',
          hata: { http: 503, mesaj: 'Veritabanına bağlanılamadı' },
        },
      ]),
    }))
    await user.click(uygulaDugmesi())
    expect(await screen.findByText('Hiçbir kaynak uygulanmadı')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Önizlemeye dön' }))
    expect(screen.getAllByTestId('paket-kaynak')).toHaveLength(1)
  })

  it('ön kontrol reddi (çift Tümünü yaz): hiçbir şey yazılmadı, eksikler adıyla, kart kırmızı çerçeve', async () => {
    const { user } = await paketAc([SIPARIS, kaynak('d2-s1', 'd2', 'uyd-b.csv', null, 1, 1)], () => ({
      status: 400,
      body: {
        detail: {
          mesaj: 'Aynı türde ortak firmaya birden çok tümünü yaz',
          alan: 'mode',
          cakismalar: [
            {
              veri_turu: 'orders',
              firmalar: ['F1'],
              kaynaklar: [{ kaynak: 'd1-s1' }, { kaynak: 'd2-s1' }],
            },
          ],
        },
      },
    }))
    await user.click(uygulaDugmesi())
    const ret = await screen.findByTestId('paket-ret')
    expect(ret).toHaveTextContent('Paket uygulanmadı · hiçbir şey yazılmadı')
    expect(ret).toHaveTextContent('Ön kontrol 2 kaynakta durdu.')
    expect(within(ret).getAllByRole('button', { name: 'Karta git' })).toHaveLength(2)
    for (const k of screen.getAllByTestId('paket-kaynak')) expect(k.querySelector('.dui-card')).toHaveAttribute('data-tone', 'tehlike')
    expect(screen.queryByTestId('paket-sonuc')).not.toBeInTheDocument()
  })

  it('süre doldu (410): dosyaları yeniden seç', async () => {
    const { user } = await paketAc([SIPARIS], () => ({
      status: 410,
      body: { detail: 'Paket bulunamadı ya da süresi doldu' },
    }))
    await user.click(uygulaDugmesi())
    const s = await screen.findByTestId('paket-sure')
    expect(s).toHaveTextContent('Paketin süresi doldu — dosyaları yeniden seçin')
    expect(s).toHaveTextContent('uyd-a.xlsx, uyd-b.csv')
    expect(within(s).getByRole('button', { name: 'Dosyaları yeniden seç' })).toBeInTheDocument()
  })

  it('hepsi atlandı: uygulanabilir kaynak yok, düğme kapalı (0 kaynak); tür seçilince pakete girer', async () => {
    const atl = (id: string, sayfa: string, n: number) =>
      kaynak(id, 'd1', 'uyd-a.xlsx', sayfa, n, 2, {
        durum: 'atlandi',
        nedenler: ['Boş sayfa — veri satırı yok'],
        tur: null,
        esleme: null,
      })
    const { user } = await paketAc([atl('d1-s1', 'Kapak', 1), atl('d1-s2', 'Pivot', 2)])
    expect(screen.getByText(/Uygulanabilir kaynak yok/)).toBeInTheDocument()
    expect(uygulaDugmesi()).toBeDisabled()
    expect(uygulaDugmesi()).toHaveTextContent('Paketi uygula (0 kaynak)')
    await user.click(
      within(screen.getAllByTestId('paket-kaynak')[0]!).getByRole('radio', {
        name: 'Sipariş',
      }),
    )
    await waitFor(() => expect(uygulaDugmesi()).toHaveTextContent('Paketi uygula (1 kaynak)'))
  })

  it('kaynak ve dosya kaldırma sunucuya gider', async () => {
    const { user, calls } = await paketAc([SIPARIS, TEKLIF], undefined, (url, init) =>
      init.method === 'DELETE' && url.pathname.startsWith('/api/import/paket/pk1/') ? { status: 200, body: paketYaniti([SIPARIS]) } : undefined,
    )
    await user.click(screen.getByRole('button', { name: 'Teklifler kaynağını kaldır' }))
    await waitFor(() => expect(screen.getAllByTestId('paket-kaynak')).toHaveLength(1))
    await user.click(screen.getByRole('button', { name: 'uyd-a.xlsx dosyasını kaldır' }))
    expect(calls.filter((c) => c.method === 'DELETE').map((c) => c.path)).toEqual(['/api/import/paket/pk1/kaynak/d1-s2', '/api/import/paket/pk1/dosya/d1'])
  })

  async function tekDosya(ad: string, sayfalar: string[]) {
    const user = userEvent.setup()
    const srv = mockServer(
      handler([SIPARIS, TEKLIF], undefined, (url) =>
        url.pathname === '/api/import/preview'
          ? {
              status: 200,
              body: {
                headers: ['A', 'B'],
                preview_rows: [],
                total_rows: 3,
                sheets: sayfalar,
                uyarilar: [],
                suggested_mappings: {},
                yukleme_belirteci: 'tek-1',
              },
            }
          : undefined,
      ),
    )
    renderApp('/iceri-aktar')
    await user.upload(await screen.findByLabelText('bilgisayardan seçin'), new File(['a,b'], ad))
    return srv
  }

  it('giriş: tek dosya tek sayfa → bugünkü akış aynen (paket isteği yok)', async () => {
    const { calls } = await tekDosya('tek.csv', [])
    expect(await screen.findByRole('button', { name: 'Devam: veri türü' })).toBeInTheDocument()
    expect(calls.some((c) => c.path.startsWith('/api/import/paket'))).toBe(false)
    expect(screen.queryByTestId('paket')).not.toBeInTheDocument()
  })

  it('giriş: çok sayfalı tek dosya → paket akışı; tek dosya önizleme belirteci bırakılır', async () => {
    const { calls } = await tekDosya('cok.xlsx', ['Siparisler', 'Teklifler'])
    await screen.findByTestId('paket')
    await waitFor(() => expect(screen.getAllByTestId('paket-kaynak')).toHaveLength(2))
    expect(calls.some((c) => c.method === 'DELETE' && c.path === '/api/import/yukleme/tek-1')).toBe(true)
    expect(calls.filter((c) => c.method === 'POST').map((c) => c.path)).toEqual(['/api/import/preview', '/api/import/paket'])
  })
})

// ─── Tur 19E: DENETIM-19C bulguları B1 · B3 · B4 · B8 ──────────────────────────────────────────────────────────────
describe('Tur 19E (DENETIM-19C)', () => {
  /** Paket kurulur; süre dolmadan önceki uygula/dene istekleri `ilk` ile yanıtlanır; 410'dan sonra yeni paket `yeniKaynaklar`. */
  async function sureliPaket(ilkKaynaklar: unknown[], yeniKaynaklar: unknown[], ilk: Uygula) {
    let sure = false
    let yeni = false
    const govdeler: Parameters<Uygula>[0][] = []
    const user = userEvent.setup()
    const srv = mockServer(
      handler(
        ilkKaynaklar,
        (b) => {
          govdeler.push(b)
          if (!yeni) {
            const r = ilk(b)
            if (r.status === 410) sure = true
            return r
          }
          return {
            status: 200,
            body: sonuc(
              'tamam',
              b.kaynaklar.map((k) => ({ kaynak: k.kaynak, durum: 'uygulandi', mode: k.mode })),
              b.dry_run,
            ),
          }
        },
        (url) => {
          if (sure && url.pathname === '/api/import/paket') {
            yeni = true
            return { status: 200, body: paketYaniti(yeniKaynaklar) }
          }
          return undefined
        },
      ),
    )
    renderApp('/iceri-aktar')
    await user.upload(await screen.findByLabelText('bilgisayardan seçin'), [new File(['x'], 'uyd-a.xlsx'), new File(['a,b'], 'uyd-b.csv')])
    await screen.findByTestId('paket')
    await waitFor(() => expect(screen.getByTestId('paket-alt-bar')).not.toHaveTextContent('önizlemesi sürüyor'))
    return { user, govdeler, ...srv }
  }
  const BASKA = kaynak('d1-s1', 'd1', 'baska-dosya.csv', null, 1, 1)
  const kart0 = () => screen.getAllByTestId('paket-kaynak')[0]!

  it('B1: süre dolunca (410) eski kararlar (tür, eşleme, tümünü yaz, onay) aynı kimlikli yeni kaynağa geçmez', async () => {
    const { user, govdeler } = await sureliPaket([SIPARIS], [BASKA], () => ({ status: 410, body: { detail: 'Paketin süresi doldu' } }))
    await user.click(within(kart0()).getByRole('radio', { name: 'Borç-Alacak' }))
    await waitFor(() => expect(within(kart0()).getByLabelText('Siparisler yazma biçimi')).toBeEnabled())
    await user.selectOptions(within(kart0()).getByLabelText('Siparisler yazma biçimi'), 'replace')
    await user.click(within(kart0()).getByLabelText('Anladım, silip yeniden yaz'))
    await user.click(screen.getByRole('button', { name: /Önce dene/ }))
    await screen.findByTestId('paket-sure')
    await user.upload(screen.getByLabelText('Pakete dosya ekle'), [new File(['q'], 'baska-dosya.csv')])
    await waitFor(() => expect(kart0()).toHaveTextContent('Tek sayfa'))
    expect(kart0()).not.toHaveTextContent('Tür sizin seçiminiz')
    expect(kart0()).not.toHaveTextContent('düzeltildi')
    expect(within(kart0()).getByLabelText('Tek sayfa yazma biçimi')).toHaveValue('merge')
    await user.click(uygulaDugmesi())
    await screen.findByTestId('paket-sonuc')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    const son = govdeler[govdeler.length - 1]!
    expect(son.dry_run).toBe(false)
    expect(son.kaynaklar[0]).toMatchObject({ kaynak: 'd1-s1', veri_turu: 'orders', mode: 'merge', mapping: { order_no: 0, company_code: 1 } })
    expect(son.kaynaklar[0]!.replace_onay).not.toBe(true)
  })

  it('B1: önizleme önbelleği ve "uygulandı" işareti de sıfırlanır (yarım paketten sonra süre dolması)', async () => {
    let tur = 0
    const { user, calls } = await sureliPaket([SIPARIS, kaynak('d2-s1', 'd2', 'uyd-b.csv', null, 1, 1)], [BASKA], () => {
      tur += 1
      if (tur === 1)
        return {
          status: 200,
          body: sonuc('yarim', [
            { kaynak: 'd1-s1', durum: 'uygulandi' },
            { kaynak: 'd2-s1', durum: 'hata', sayfa: null, dosya: 'uyd-b.csv', hata: { http: 409, mesaj: 'iki kez' } },
          ]),
        }
      return { status: 410, body: { detail: 'Paketin süresi doldu' } }
    })
    const onizleme = () => calls.filter((c) => c.path === '/api/import/preview').length
    // önizleme önbelleğini doldur (başka tür → /preview), sonra öneriye dön
    await user.click(within(kart0()).getByRole('radio', { name: 'Borç-Alacak' }))
    await waitFor(() => expect(onizleme()).toBe(1))
    await user.click(within(kart0()).getByRole('radio', { name: 'Sipariş' }))
    await user.click(uygulaDugmesi())
    const s = await screen.findByTestId('paket-sonuc')
    await user.click(within(s).getByRole('button', { name: /Kalanları yeniden dene/ }))
    await screen.findByTestId('paket-sure')
    await user.upload(screen.getByLabelText('Pakete dosya ekle'), [new File(['q'], 'baska-dosya.csv')])
    await waitFor(() => expect(kart0()).toHaveTextContent('Tek sayfa'))
    expect(kart0()).toHaveAttribute('data-durum', 'hazir')
    expect(uygulaDugmesi()).toHaveTextContent('Paketi uygula (1 kaynak)')
    await user.click(within(kart0()).getByRole('radio', { name: 'Borç-Alacak' }))
    await waitFor(() => expect(onizleme()).toBe(2))
  })

  it('B3: deneme replace kaynağına ulaşmadıysa pencere "silinecek kayıt yok" demez, "hesaplanamadı" der ve onay kapalı', async () => {
    const istekler: boolean[] = []
    const { user } = await paketAc([SIPARIS, CARI], (b) => {
      istekler.push(b.dry_run)
      return {
        status: 200,
        body: sonuc(
          'hicbiri',
          [
            { kaynak: 'd1-s1', durum: 'hata', hata: { http: 422, mesaj: 'Başlık belirsiz' } },
            { kaynak: 'd2-s1', durum: 'yapilmadi', sayfa: null, dosya: 'uyd-b.csv', mode: 'replace' },
          ],
          b.dry_run,
        ),
      }
    })
    const kart = screen.getAllByTestId('paket-kaynak')[1]!
    await user.click(within(kart).getByRole('radio', { name: 'Borç-Alacak' }))
    await user.selectOptions(within(kart).getByLabelText('Tek sayfa yazma biçimi'), 'replace')
    await user.click(within(kart).getByLabelText('Anladım, silip yeniden yaz'))
    await user.click(uygulaDugmesi())
    const pencere = await screen.findByRole('dialog')
    const metin = within(pencere).getByTestId('replace-onay')
    expect(metin).not.toHaveTextContent('silinecek kayıt yok')
    expect(metin).toHaveTextContent('hesaplanamadı')
    expect(within(pencere).getByRole('button', { name: 'Silip paketi uygula' })).toBeDisabled()
    expect(istekler).toEqual([true])
  })

  for (const [ad, yanit] of [
    ['504', { status: 504, body: undefined }],
    ['ağ hatası', null],
  ] as const) {
    it(`B4: uygula isteğinde ${ad}: "yazılmış olabilir" uyarısı; ikinci gönderim açık onaysız gitmez`, async () => {
      const istekler: boolean[] = []
      const { user } = await paketAc([SIPARIS], (b) => {
        istekler.push(b.dry_run)
        if (istekler.length === 1) {
          if (yanit === null) throw new TypeError('Failed to fetch')
          return yanit
        }
        return { status: 200, body: sonuc('tamam', [{ kaynak: 'd1-s1', durum: 'uygulandi' }]) }
      })
      await user.click(uygulaDugmesi())
      const uyari = await screen.findByTestId('paket-belirsiz')
      expect(uyari).toHaveTextContent('Paket yazılmış olabilir — Yükleme geçmişini kontrol edin')
      expect(uygulaDugmesi()).toBeDisabled()
      await user.click(uygulaDugmesi())
      expect(istekler).toEqual([false])
      await user.click(within(uyari).getByLabelText(/kontrol ettim/))
      await waitFor(() => expect(uygulaDugmesi()).toBeEnabled())
      await user.click(uygulaDugmesi())
      await screen.findByTestId('paket-sonuc')
      expect(istekler).toEqual([false, false])
    })
  }

  it('B4: 4xx (sunucu reddetti) "yazılmış olabilir" uyarısı vermez', async () => {
    await paketAc([SIPARIS], () => ({ status: 409, body: { detail: 'Başka bir içe aktarma sürüyor' } }))
    await userEvent.setup().click(uygulaDugmesi())
    await screen.findByText('Başka bir içe aktarma sürüyor')
    expect(screen.queryByTestId('paket-belirsiz')).not.toBeInTheDocument()
  })

  it('B8: çakışma reddinde alt çubuk "eksik" demez', async () => {
    const { user } = await paketAc([SIPARIS, kaynak('d2-s1', 'd2', 'uyd-b.csv', null, 1, 1)], () => ({
      status: 400,
      body: {
        detail: {
          mesaj: 'Aynı türde ortak firmaya birden çok tümünü yaz',
          alan: 'mode',
          cakismalar: [{ veri_turu: 'orders', firmalar: ['F1'], kaynaklar: [{ kaynak: 'd1-s1' }, { kaynak: 'd2-s1' }] }],
        },
      },
    }))
    await user.click(uygulaDugmesi())
    await screen.findByTestId('paket-ret')
    const bar = screen.getByTestId('paket-alt-bar')
    expect(bar).not.toHaveTextContent('eksik')
    expect(bar).toHaveTextContent('Ön kontrol 2 kaynakta durdu')
  })
})

// ─── Tur 20-D: paket sonucu geri alınan kaynak · yarım paketten sonra süre dolması ─────────────────────────────────
describe('Tur 20-D (paket sonucu)', () => {
  function kayitliKur() {
    const s = parsePaketSonuc(
      sonuc('tamam', [
        { kaynak: 'd1-s1', durum: 'uygulandi', run: 10, sayfa: 'Siparisler' },
        { kaynak: 'd1-s2', durum: 'uygulandi', run: 11, sayfa: 'Teklifler' },
      ]),
    )!
    sessionStorage.setItem('denk.paket.sonuc', JSON.stringify({ zaman: Date.now(), sonuc: s }))
  }

  // Tur 53 P3 (BİLEREK değişti): kaynak başına Geri al düğmesi yok; "Geri alındı" rozeti kalır
  it('Ayarlar’da geri alınan kaynak dönüşte "Geri alındı" der; kaynak başına Geri al yok', async () => {
    kayitliKur()
    const { calls } = mockServer(
      handler([SIPARIS], undefined, (url) => {
        const m = /^\/api\/import\/runs\/(\d+)$/.exec(url.pathname)
        if (!m) return undefined
        return { status: 200, body: { id: Number(m[1]), kalan_satir: m[1] === '10' ? 0 : 42 } }
      }),
    )
    renderApp('/iceri-aktar')
    const s = await screen.findByTestId('paket-sonuc')
    await waitFor(() => expect(s).toHaveTextContent('Geri alındı'))
    expect(within(s).queryByRole('button', { name: 'Siparisler geri al' })).not.toBeInTheDocument()
    expect(within(s).queryByRole('button', { name: 'Teklifler geri al' })).not.toBeInTheDocument()
    expect(calls.filter((c) => c.path.startsWith('/api/import/runs/')).every((c) => c.search.includes('ozet=true'))).toBe(true)
  })

  // Tur 53 P3 (BİLEREK değişti): düğme yerine "Geri alındı" rozeti — sorgu düşerse rozet uydurulmaz, bağlantı kalır
  it('durum sorgusu düşerse "Geri alındı" denmez; Yüklemeler bağlantısı kalır', async () => {
    kayitliKur()
    mockServer(
      handler([SIPARIS], undefined, (url) => (url.pathname.startsWith('/api/import/runs/') ? { status: 500, body: { detail: 'x' } } : undefined)),
    )
    renderApp('/iceri-aktar')
    const s = await screen.findByTestId('paket-sonuc')
    await new Promise((r) => setTimeout(r, 50))
    expect(s).not.toHaveTextContent('Geri alındı')
    expect(within(s).getByRole('button', { name: 'Yüklemeler’de geri al' })).toBeInTheDocument()
  })

  it('yarım paketten sonra süre dolunca "Hiçbir şey yazılmadı" demez; uygulanan kaynak panoda kaldı der ve geri al sunar', async () => {
    let tur = 0
    const { user } = await paketAc([SIPARIS, kaynak('d2-s1', 'd2', 'uyd-b.csv', null, 1, 1)], () => {
      tur += 1
      if (tur === 1)
        return {
          status: 200,
          body: sonuc('yarim', [
            { kaynak: 'd1-s1', durum: 'uygulandi', run: 21 },
            { kaynak: 'd2-s1', durum: 'hata', sayfa: null, dosya: 'uyd-b.csv', hata: { http: 409, mesaj: 'iki kez' } },
          ]),
        }
      return { status: 410, body: { detail: 'Paketin süresi doldu' } }
    })
    await user.click(uygulaDugmesi())
    const s = await screen.findByTestId('paket-sonuc')
    await user.click(within(s).getByRole('button', { name: /Kalanları yeniden dene/ }))
    const sure = await screen.findByTestId('paket-sure')
    expect(sure).not.toHaveTextContent('Hiçbir şey yazılmadı')
    expect(sure).toHaveTextContent('Önceden uygulanan 1 kaynak panoda kaldı')
    expect(sure).toHaveTextContent('Siparisler')
    expect(within(sure).getByRole('button', { name: 'Yüklemeler’de geri al' })).toBeInTheDocument() // Tur 53 P3
  })

  it('hiçbir kaynak uygulanmadan süre dolarsa metin aynen: hiçbir şey yazılmadı', async () => {
    const { user } = await paketAc([SIPARIS], () => ({ status: 410, body: { detail: 'Paket bulunamadı ya da süresi doldu' } }))
    await user.click(uygulaDugmesi())
    expect(await screen.findByTestId('paket-sure')).toHaveTextContent('Hiçbir şey yazılmadı; geri alınacak bir şey yok.')
  })
})
