/**
 * Tur 21-B (şartname: iç kayıt): toplu içe aktarma — TÜR başına tek kart,
 * tek eşleme, mükerrer satır özeti ve seçimi, sütunları uymayan dosya (Çıkar · Ayrı eşle), türdeki tümünü geri al.
 * Sunucu sözleşmesi RAPOR-21A + ornek-yanit-21a.json. Veriler uydurmadır.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { happyHandler, mockServer, renderApp, type Handler } from './harness'
import { BOS_KARAR, ilerlemeOzeti, kaynakHali, parsePaket, parsePaketIlerleme, parsePaketSonuc, turGruplari, uygulaGovdesi, type KaynakHali } from '../pages/iceriAktar/paket'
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
    fields: { rfq_no: { label: 'Teklif No', required: true } },
  },
  ledger: {
    label: 'Borç-Alacak',
    fields: { cari: { label: 'Cari', required: true } },
  },
}
const TURLER_T: VeriTuru[] = Object.entries(TYPES).map(([key, t]) => ({
  key,
  label: t.label,
  fields: Object.entries(t.fields).map(([k, f]) => ({
    key: k,
    label: f.label,
    required: f.required,
  })),
})) as unknown as VeriTuru[]

function kaynak(id: string, dosyaId: string, dosya: string, vt: string, satir: number, mapping: Record<string, number>) {
  return {
    kaynak: id,
    dosya_id: dosyaId,
    dosya,
    sayfa: null,
    sayfa_sirasi: 1,
    sayfa_sayisi: 1,
    yukleme_belirteci: `y-${dosyaId}`,
    durum: 'hazir',
    nedenler: [],
    satir,
    tur: {
      veri_turu: vt,
      puan: 94,
      emin: true,
      uymuyor: false,
      kanit: ['uydurma kanıt'],
      adaylar: [{ veri_turu: vt, puan: 94 }],
    },
    esleme: {
      veri_turu: vt,
      mapping,
      kaynagi: 'oneri',
      profil: null,
      eksik_zorunlu: [],
      tam: true,
      alan_sayisi: 2,
      sutun_sayisi: 3,
    },
    kapi: null,
    baslik: null,
  }
}
const SIP_M = { order_no: 0, company_code: 1 }
const K1 = kaynak('d1-s1', 'd1', 'hafta1.csv', 'orders', 11, SIP_M)
const K2 = kaynak('d2-s1', 'd2', 'hafta2.csv', 'orders', 7, SIP_M)
const K3 = kaynak('d3-s1', 'd3', 'tuhaf.csv', 'orders', 3, {
  order_no: 0,
  company_code: 1,
})
const K4 = kaynak('d4-s1', 'd4', 'cari.csv', 'ledger', 5, { cari: 0 })

type Muk = {
  dosyalar_arasi: number
  veritabaninda: number | null
  dosya_ici: number
  kimlik_var: boolean
  ornek?: number
}
function sipTuru(
  m: Muk = {
    dosyalar_arasi: 6,
    veritabaninda: 1,
    dosya_ici: 1,
    kimlik_var: true,
  },
) {
  const ornek = (i: number) => ({
    dosya_id: 'd2',
    kaynak: 'd2-s1',
    dosya: 'hafta2.csv',
    sayfa: null,
    satir: 2 + i,
    tur: ['dosyalar_arasi', 'veritabaninda', 'dosya_ici'][i % 3],
  })
  return {
    veri_turu: 'orders',
    etiket: 'sipariş',
    durum: 'hazir',
    guven: 94,
    emin: true,
    profil: null,
    esleme: {
      veri_turu: 'orders',
      kaynagi: 'oneri',
      tam: true,
      mapping: SIP_M,
    },
    temsilci: 'd1-s1',
    dosyalar: [
      {
        dosya_id: 'd1',
        kaynak: 'd1-s1',
        ad: 'hafta1.csv',
        sayfa: null,
        satir: 11,
        uyumlu: true,
        durum: 'hazir',
        neden: null,
        mukerrer: { dosyalar_arasi: 0, veritabaninda: 0, dosya_ici: 1 },
      },
      {
        dosya_id: 'd2',
        kaynak: 'd2-s1',
        ad: 'hafta2.csv',
        sayfa: null,
        satir: 7,
        uyumlu: true,
        durum: 'hazir',
        neden: null,
        mukerrer: { dosyalar_arasi: 6, veritabaninda: 1, dosya_ici: 0 },
      },
      {
        dosya_id: 'd3',
        kaynak: 'd3-s1',
        ad: 'tuhaf.csv',
        sayfa: null,
        satir: 3,
        uyumlu: false,
        durum: 'farkli',
        neden: "Sütunlar farklı: 'Tutar' yok",
        mukerrer: null,
      },
    ],
    dosya_sayisi: 2,
    farkli_dosya: 1,
    toplam_satir: 18,
    saglama: { carpim: { durum: 'hesaplandi', tutan: 11, toplam: 18 } },
    saglama_dosya: [
      {
        dosya_id: 'd1',
        kaynak: 'd1-s1',
        dosya: 'hafta1.csv',
        oran: 100,
        durum: 'hesaplandi',
        tutan: 11,
        toplam: 11,
        neden: null,
      },
      {
        dosya_id: 'd2',
        kaynak: 'd2-s1',
        dosya: 'hafta2.csv',
        oran: 3,
        durum: 'hesaplandi',
        tutan: 0,
        toplam: 7,
        neden: null,
      },
    ],
    mukerrer: {
      dosyalar_arasi: m.dosyalar_arasi,
      veritabaninda: m.veritabaninda,
      dosya_ici: m.dosya_ici,
      icerik_farkli: 1,
      toplam: m.dosyalar_arasi + (m.veritabaninda ?? 0) + m.dosya_ici,
      kimlik_var: m.kimlik_var,
      kimlik_alanlari: m.kimlik_var ? ['company_code', 'order_no'] : [],
      ornekler: Array.from({ length: m.ornek ?? 3 }, (_, i) => ornek(i)),
    },
    mukerrer_secim: 'guncelle',
  }
}
const CARI_TURU = {
  veri_turu: 'ledger',
  etiket: 'borç-alacak',
  durum: 'hazir',
  guven: 94,
  emin: true,
  profil: null,
  esleme: {
    veri_turu: 'ledger',
    kaynagi: 'oneri',
    tam: true,
    mapping: { cari: 0 },
  },
  temsilci: 'd4-s1',
  dosyalar: [
    {
      dosya_id: 'd4',
      kaynak: 'd4-s1',
      ad: 'cari.csv',
      sayfa: null,
      satir: 5,
      uyumlu: true,
      durum: 'hazir',
      neden: null,
      mukerrer: null,
    },
  ],
  dosya_sayisi: 1,
  farkli_dosya: 0,
  toplam_satir: 5,
  saglama: null,
  saglama_dosya: [],
  mukerrer: null,
  mukerrer_secim: 'guncelle',
}

function yanit(kaynaklar: { kaynak: string; dosya_id: string; dosya: string }[], turler: unknown[] | undefined) {
  return {
    paket: 'pk1',
    dosyalar: kaynaklar.map((k) => ({
      dosya_id: k.dosya_id,
      ad: k.dosya,
      hata: null,
      kaynaklar: [k.kaynak],
    })),
    kaynaklar,
    sira: [],
    ozet: { tur_sayisi: turler?.length ?? 0 },
    ...(turler ? { turler, mukerrer_secimleri: ['atla', 'guncelle', 'hepsi'] } : {}),
    sure_sn: 900,
  }
}
const TAM = () => yanit([K1, K2, K3, K4], [sipTuru(), CARI_TURU])

type Govde = {
  dry_run: boolean
  kaynaklar: {
    kaynak: string
    veri_turu: string
    mapping: Record<string, number>
  }[]
  turler?: {
    veri_turu: string
    mapping: Record<string, number>
    kaynaklar?: string[]
    mukerrer_secim: string
    mode: string
    cikar?: string[]
  }[]
}

function sonuc(
  rows: {
    kaynak: string
    dosya: string
    vt: string
    run: number
    muk: number | null
    ici?: number
    atl?: number
  }[],
) {
  return {
    ok: true,
    durum: 'tamam',
    metin: 'metin',
    paket_kimligi: 'pk-abc123',
    dry_run: false,
    kaynaklar: rows.map((r, i) => ({
      kaynak: r.kaynak,
      dosya: r.dosya,
      sayfa: null,
      veri_turu: r.vt,
      sira: i + 1,
      mode: 'merge',
      durum: 'uygulandi',
      import_run_id: r.run,
      inserted: 4,
      updated: 0,
      skipped: r.atl ?? r.muk ?? 0,
      hata_sayisi: 0,
      yedek: `yedek-${i}.db`,
      replace_kapsami: null,
      uyari: null,
      hata: null,
      mukerrer_secim: r.muk === null ? null : 'atla',
      mukerrer_atlandi: r.muk,
      mukerrer: r.muk === null ? null : { dosyalar_arasi: r.muk, veritabaninda: 0, dosya_ici: r.ici ?? 0 },
    })),
    hata: null,
    uyarilar: [],
  }
}
const SONUC = sonuc([
  { kaynak: 'd1-s1', dosya: 'hafta1.csv', vt: 'orders', run: 10, muk: 1, ici: 1 },
  { kaynak: 'd2-s1', dosya: 'hafta2.csv', vt: 'orders', run: 11, muk: 6 },
  { kaynak: 'd4-s1', dosya: 'cari.csv', vt: 'ledger', run: 12, muk: null },
])

function handler(paket: () => unknown, ek?: Handler): Handler {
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
        return { status: 200, body: paket() }
      case '/api/import/paket/pk1':
        return { status: 200, body: { ok: true } }
      case '/api/import/preview':
        return {
          status: 200,
          body: {
            headers: ['Sipariş No', 'Firma Kodu', 'Tutar'],
            preview_rows: [['1', 'Z01', '10']],
            total_rows: 11,
            sheets: [],
            uyarilar: [],
            suggested_mappings: {
              orders: { order_no: 0, company_code: 1, quantity: null },
            },
          },
        }
    }
    return happyHandler(url, init)
  }
}

async function ac(paket: () => unknown = TAM, ek?: Handler) {
  const user = userEvent.setup()
  const srv = mockServer(handler(paket, ek))
  renderApp('/iceri-aktar')
  const input = await screen.findByLabelText('bilgisayardan seçin')
  await user.upload(input, [new File(['a'], 'hafta1.csv'), new File(['b'], 'hafta2.csv')])
  await screen.findByTestId('paket')
  await waitFor(() => expect(screen.getByTestId('paket-alt-bar')).not.toHaveTextContent('önizlemesi sürüyor'))
  return { user, ...srv }
}
const uygulaDugmesi = () => screen.getByRole('button', { name: /^Paketi uygula/ })
const turKarti = (vt: string) => screen.getAllByTestId('paket-tur').find((e) => e.getAttribute('data-tur') === vt)!

function haller(p: NonNullable<ReturnType<typeof parsePaket>>): Record<string, KaynakHali> {
  return Object.fromEntries(p.kaynaklar.map((k) => [k.kaynak, kaynakHali(k, BOS_KARAR, TURLER_T)]))
}

describe('Tür okuyucusu ve gövde (saf)', () => {
  it('turler[] okunur; alan yoksa boş dizi, uydurulmaz', () => {
    const p = parsePaket(TAM())!
    expect(p.turler.map((t) => [t.veriTuru, t.dosyalar.length, t.toplamSatir])).toEqual([
      ['orders', 3, 18],
      ['ledger', 1, 5],
    ])
    const s = p.turler[0]!
    expect(s.dosyalar[2]).toMatchObject({
      kaynak: 'd3-s1',
      uyumlu: false,
      durum: 'farkli',
      neden: "Sütunlar farklı: 'Tutar' yok",
    })
    expect(s.mukerrer).toMatchObject({
      dosyalarArasi: 6,
      veritabaninda: 1,
      dosyaIci: 1,
      kimlikVar: true,
    })
    expect(s.saglamaDosya.map((d) => [d.kaynak, d.oran])).toEqual([
      ['d1-s1', 100],
      ['d2-s1', 3],
    ])
    expect(s.mukerrerSecim).toBe('guncelle')
    expect(parsePaket(yanit([K1, K2], undefined))!.turler).toEqual([])
    // kimlik yoksa veritabanında null kalır (0 değil)
    const kimliksiz = parsePaket(
      yanit(
        [K1, K2],
        [
          sipTuru({
            dosyalar_arasi: 2,
            veritabaninda: null,
            dosya_ici: 0,
            kimlik_var: false,
          }),
        ],
      ),
    )!
    expect(kimliksiz.turler[0]!.mukerrer!.veritabaninda).toBeNull()
  })

  it('tür kartı yalnız 2+ uyumlu dosyalı türde; tek dosyalı tür bugünkü kart', () => {
    const p = parsePaket(TAM())!
    expect(turGruplari(p).map((t) => t.veriTuru)).toEqual(['orders'])
    const tekli = parsePaket(
      yanit(
        [K1, K3],
        [
          {
            ...sipTuru(),
            dosyalar: sipTuru().dosyalar.filter((d) => d.kaynak !== 'd2-s1'),
            dosya_sayisi: 1,
          },
        ],
      ),
    )!
    expect(turGruplari(tekli)).toEqual([])
  })

  it('gövde: türün uyumlu dosyaları turler[] ile TEK eşlemeyle; farklı dosya gitmez; ayrı eşlenen kaynaklar[]’da', () => {
    const p = parsePaket(TAM())!
    const g = uygulaGovdesi(p, haller(p), {}, false, undefined, { orders: { ...BOS_KARAR, mukerrerSecim: 'guncelle' } }, new Set())
    expect(g.kaynaklar.map((k) => k.kaynak)).toEqual(['d4-s1'])
    expect(g.turler).toHaveLength(1)
    expect(g.turler![0]).toMatchObject({
      veri_turu: 'orders',
      mapping: SIP_M,
      kaynaklar: ['d1-s1', 'd2-s1'],
      mukerrer_secim: 'guncelle',
      mode: 'merge',
    })
    const ayri = uygulaGovdesi(p, haller(p), {}, false, undefined, {}, new Set(['d3-s1']))
    expect(ayri.kaynaklar.map((k) => k.kaynak).sort()).toEqual(['d3-s1', 'd4-s1'])
    expect(ayri.turler![0]!.kaynaklar).toEqual(['d1-s1', 'd2-s1'])
    expect(ayri.turler![0]!.mukerrer_secim).toBe('guncelle') // Tur 21D Ş1: varsayılan Güncelle
  })

  it('sonuçta kaynak başına mükerrer atlanan okunur (eski yanıtta null)', () => {
    const s = parsePaketSonuc(SONUC)!
    expect(s.kaynaklar.map((k) => k.mukerrerAtlandi)).toEqual([1, 6, null])
  })
})

describe('Tür kartı ekranı (Mesaj 17)', () => {
  it('4 dosya / 2 tür: siparişler tek kart, borç-alacak bugünkü kart; özet "4 dosya · 2 tür"', async () => {
    const { user } = await ac()
    expect(screen.getAllByTestId('paket-tur')).toHaveLength(1)
    const t = turKarti('orders')
    expect(t).toHaveTextContent('Sipariş')
    expect(t).toHaveTextContent('2 dosya · 18 satır')
    expect(within(t).getByText('Hazır')).toBeInTheDocument()
    expect(t).toHaveTextContent('öneri')
    // tek dosyalı tür ve farklı dosya ayrı kart olarak ÇİZİLMEZ; tek dosyalı tür bugünkü kart
    expect(screen.getAllByTestId('paket-kaynak').map((e) => e.getAttribute('data-kaynak'))).toEqual(['d4-s1'])
    expect(screen.getByTestId('paket-ozet')).toHaveTextContent('4 dosya · 2 tür')
    // dosya listesi: kart açılınca sade liste
    expect(within(t).queryByTestId('tur-dosya')).not.toBeInTheDocument()
    await user.click(within(t).getByRole('button', { name: /Dosyaları göster/ }))
    const satirlar = within(t).getAllByTestId('tur-dosya')
    expect(satirlar.map((s) => s.getAttribute('data-kaynak'))).toEqual(['d1-s1', 'd2-s1', 'd3-s1'])
    expect(satirlar[1]).toHaveTextContent('hafta2.csv')
    expect(satirlar[1]).toHaveTextContent('7')
    // Yalnız sorunlu: farklı sütunlu dosya + sağlaması kayan dosya
    await user.click(within(t).getByRole('checkbox', { name: 'Yalnız sorunlu' }))
    expect(
      within(t)
        .getAllByTestId('tur-dosya')
        .map((s) => s.getAttribute('data-kaynak')),
    ).toEqual(['d2-s1', 'd3-s1'])
    expect(uygulaDugmesi()).toHaveTextContent('Paketi uygula (3 dosya · 2 tür)')
  })

  it('farklı sütunlu dosya: sakin uyarı + nedeni; Çıkar sunucuya gider, Ayrı eşle onu bugünkü karta çıkarır', async () => {
    const { user, calls } = await ac(TAM, (url, init) =>
      init.method === 'DELETE' && url.pathname === '/api/import/paket/pk1/kaynak/d3-s1'
        ? {
            status: 200,
            body: yanit(
              [K1, K2, K4],
              [
                {
                  ...sipTuru(),
                  dosyalar: sipTuru().dosyalar.slice(0, 2),
                  farkli_dosya: 0,
                },
                CARI_TURU,
              ],
            ),
          }
        : undefined,
    )
    const f = within(turKarti('orders')).getByTestId('tur-farkli')
    expect(f).toHaveTextContent('tuhaf.csv')
    expect(f).toHaveTextContent("Sütunlar farklı: 'Tutar' yok")
    await user.click(within(f).getByRole('button', { name: 'Ayrı eşle' }))
    // eşleme panosu tek dosya için açılır; dönünce dosya kendi kartında
    await screen.findByTestId('paket-esleme')
    await user.click(screen.getByRole('button', { name: 'Pakete dön' }))
    await waitFor(() => expect(screen.getAllByTestId('paket-kaynak').map((e) => e.getAttribute('data-kaynak'))).toEqual(['d3-s1', 'd4-s1']))
    expect(within(turKarti('orders')).queryByTestId('tur-farkli')).not.toBeInTheDocument()
    expect(uygulaDugmesi()).toHaveTextContent('(4 dosya · 2 tür)')
    // geri al: türe döndür → Çıkar
    await user.click(screen.getByRole('button', { name: 'tuhaf.csv türe döndür' }))
    await user.click(within(within(turKarti('orders')).getByTestId('tur-farkli')).getByRole('button', { name: 'Çıkar' }))
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.path === '/api/import/paket/pk1/kaynak/d3-s1')).toBe(true))
    await waitFor(() => expect(within(turKarti('orders')).queryByTestId('tur-farkli')).not.toBeInTheDocument())
  })

  it('mükerrer özeti: üç sayı, 3 örnek + başka örnek; Güncelle seçimi gövdeye; sonuçta dosya başı atlanan ve tür toplu geri al', async () => {
    let govde: Govde | null = null
    const geriAl: unknown[] = []
    const { user } = await ac(
      () =>
        yanit(
          [K1, K2, K3, K4],
          [
            sipTuru({
              dosyalar_arasi: 6,
              veritabaninda: 1,
              dosya_ici: 1,
              kimlik_var: true,
              ornek: 5,
            }),
            CARI_TURU,
          ],
        ),
      (url, init) => {
        if (url.pathname === '/api/import/paket/pk1/uygula') {
          govde = JSON.parse(String(init.body))
          return { status: 200, body: SONUC }
        }
        if (url.pathname === '/api/import/paket-kayit/pk-abc123/geri-al') {
          const b = JSON.parse(String(init.body)) as {
            uygula: boolean
            onay: string
            veri_turu: string
          }
          geriAl.push(b)
          const beklenen = [
            { run_id: 11, toplam: 7, geri_donen: 0 },
            { run_id: 10, toplam: 11, geri_donen: 0 },
          ]
          return {
            status: 200,
            body: b.uygula
              ? {
                  paket_kimligi: 'pk-abc123',
                  veri_turu: 'orders',
                  onay_metni: '#11 #10',
                  beklenen,
                  uygulandi: true,
                  ok: true,
                  hata: null,
                  kayitlar: [
                    {
                      run_id: 11,
                      kaynak: 'd2-s1',
                      dosya: 'hafta2.csv',
                      durum: 'geri_alindi',
                      toplam: 7,
                    },
                    {
                      run_id: 10,
                      kaynak: 'd1-s1',
                      dosya: 'hafta1.csv',
                      durum: 'geri_alindi',
                      toplam: 11,
                    },
                  ],
                }
              : {
                  paket_kimligi: 'pk-abc123',
                  veri_turu: 'orders',
                  onay_metni: '#11 #10',
                  beklenen,
                  uygulandi: false,
                  kayitlar: [
                    {
                      run_id: 11,
                      kaynak: 'd2-s1',
                      dosya: 'hafta2.csv',
                      toplam: 7,
                      geri_donen: 0,
                      hata: null,
                    },
                    {
                      run_id: 10,
                      kaynak: 'd1-s1',
                      dosya: 'hafta1.csv',
                      toplam: 11,
                      geri_donen: 0,
                      hata: null,
                    },
                  ],
                },
          }
        }
        return undefined
      },
    )
    const m = within(turKarti('orders')).getByTestId('tur-mukerrer')
    expect(m).toHaveTextContent('dosyalar arasında 6 · veritabanında 1 · dosya içinde 1')
    expect(m).toHaveTextContent('tekrar')
    expect(within(m).getAllByTestId('mukerrer-ornek')).toHaveLength(3)
    expect(within(m).getAllByTestId('mukerrer-ornek')[0]).toHaveTextContent('hafta2.csv · satır 2')
    await user.click(within(m).getByRole('button', { name: 'başka örnek' }))
    expect(within(m).getAllByTestId('mukerrer-ornek')).toHaveLength(5)
    // Tur 21D Ş1 (KAPI): varsayılan Güncelle; önizleme metni seçime göre dürüst
    expect(within(m).getByRole('radio', { name: 'Güncelle' })).toHaveAttribute('aria-checked', 'true')
    expect(within(m).getByTestId('tur-mukerrer-db')).toHaveTextContent('veritabanında 1 kayıt güncellenecek')
    // Tur 21D Ş2 (KAPI): dosya içi birebir satır atlanmaz — uyarı dilinde
    expect(within(m).getByTestId('tur-mukerrer-dosya-ici')).toHaveTextContent('1 birebir aynı satır var, hepsi yazılır')
    await user.click(within(m).getByRole('radio', { name: 'Atla' }))
    expect(within(m).getByTestId('tur-mukerrer-db')).toHaveTextContent('1 kayıt atlanacak (güncellenmez)')
    expect(within(m).getByTestId('tur-mukerrer-dosya-ici')).toHaveTextContent('1 birebir aynı satır var, hepsi yazılır')
    await user.click(within(m).getByRole('button', { name: 'Sipariş mükerrer: dayanak' }))
    const dayanak = await screen.findByText(/Dosya içinde birebir aynı satırlar hiçbir seçimde atlanmaz/)
    expect(dayanak).not.toHaveTextContent(/dosya içi birebir kopya atlanır/)
    await user.click(within(m).getByRole('radio', { name: 'Güncelle' }))
    await user.click(uygulaDugmesi())
    const s = await screen.findByTestId('paket-sonuc')
    expect(govde!.turler![0]).toMatchObject({
      veri_turu: 'orders',
      mukerrer_secim: 'guncelle',
      kaynaklar: ['d1-s1', 'd2-s1'],
    })
    expect(govde!.kaynaklar.map((k) => k.kaynak)).toEqual(['d4-s1'])
    // dosya başı: N yazıldı · M mükerrer atlandı
    const satir = within(s)
      .getAllByTestId('sonuc-satir')
      .find((e) => e.getAttribute('data-kaynak') === 'd2-s1')!
    expect(satir).toHaveTextContent('6 mükerrer atlandı')
    const satir1 = within(s)
      .getAllByTestId('sonuc-satir')
      .find((e) => e.getAttribute('data-kaynak') === 'd1-s1')!
    expect(satir1).toHaveTextContent('1 birebir aynı satır var, hepsi yazıldı')
    expect(satir).not.toHaveTextContent('birebir aynı satır')
    // Tur 53 P3 (BİLEREK değişti): "Türdeki tümünü geri al" ve kaynak başına Geri al kalktı — yalnız son yükleme geri
    // alınır (sunucu da zorlar); tek bağlantı Ayarlar › Veri bakımı › Yüklemeler. Toplu geri alma ucu çağrılmaz.
    expect(within(s).getAllByRole('button', { name: /geri al$/ })).toHaveLength(1)
    expect(within(s).queryByRole('button', { name: /Türdeki tümünü geri al/ })).not.toBeInTheDocument()
    expect(within(s).getByRole('button', { name: 'Yüklemeler’de geri al' })).toBeInTheDocument()
    expect(geriAl).toEqual([])
  })

  it('kimlik yoksa "olası mükerrer" der, veritabanını 0 göstermez; 2+ dosyalı türde Tümünü yaz seçilemez (21C)', async () => {
    const { user } = await ac(() =>
      yanit(
        [K1, K2, K4],
        [
          sipTuru({
            dosyalar_arasi: 2,
            veritabaninda: null,
            dosya_ici: 0,
            kimlik_var: false,
          }),
          CARI_TURU,
        ],
      ),
    )
    const t = turKarti('orders')
    const m = within(t).getByTestId('tur-mukerrer')
    expect(m).toHaveTextContent('olası mükerrer')
    expect(m).toHaveTextContent('veritabanı karşılaştırılamadı')
    expect(m).not.toHaveTextContent('veritabanında 0')
    // Tur 21C: türde 2 dosya → Tümünü yaz kapalı (sunucu çift-replace'i her zaman reddederdi); not da çıkmaz
    await user.selectOptions(within(t).getByLabelText('Sipariş yazma biçimi'), 'replace')
    expect(within(t).getByLabelText('Sipariş yazma biçimi')).toHaveValue('merge')
    expect(within(t).queryByTestId('tur-mukerrer-not')).not.toBeInTheDocument()
  })

  it('Eşlemeyi düzelt türde bir kez: birleşik sağlama üst satır + kayan dosya öne; dönen eşleme türün tüm dosyalarına', async () => {
    let govde: Govde | null = null
    const { user } = await ac(TAM, (url, init) => {
      if (url.pathname === '/api/import/paket/pk1/uygula') {
        govde = JSON.parse(String(init.body))
        return { status: 200, body: SONUC }
      }
      return undefined
    })
    await user.click(
      within(turKarti('orders')).getByRole('button', {
        name: 'Eşlemeyi düzelt',
      }),
    )
    const e = await screen.findByTestId('paket-esleme')
    expect(e).toHaveTextContent('Sipariş · 2 dosya')
    // Tur 25A (Mesaj 19 madde 8): ızgara türün İKİ dosyasından örnek satır, satır başında dosya numarası
    const tablo = within(e).getByRole('table', { name: 'Dosya önizleme' })
    await waitFor(() => expect(within(tablo).getAllByText('2/2').length).toBeGreaterThan(0))
    expect(within(tablo).getAllByText('1/2').length).toBeGreaterThan(0)
    expect(within(e).getByTestId('izgara-not')).toHaveTextContent('türün 2 dosyasından')
    const sd = within(e).getByTestId('tur-saglama')
    expect(sd).toHaveTextContent('Miktar × Birim fiyat')
    await user.click(within(sd).getByRole('button', { name: /Dosya bazlı sağlama/ }))
    const ds = within(sd).getAllByTestId('saglama-dosya')
    expect(ds[0]).toHaveTextContent('hafta2.csv')
    expect(ds[0]).toHaveTextContent('%3')
    expect(ds[0]).toHaveAttribute('data-tone', 'uyari')
    expect(ds[1]).not.toHaveAttribute('data-tone')
    await user.click(screen.getByRole('button', { name: 'Pakete dön' }))
    expect(turKarti('orders')).toHaveTextContent('öneri')
    await user.click(uygulaDugmesi())
    await screen.findByTestId('paket-sonuc')
    expect(govde!.turler![0]!.kaynaklar).toEqual(['d1-s1', 'd2-s1'])
    expect(govde!.turler![0]!.mapping).toEqual(SIP_M)
  })

  it('Tur 35C: tür eşlemesinde toplu Yok say → turler[].store_unmapped false (tek istek); Sakla varsayılanı alan göndermez', async () => {
    let govde: Govde | null = null
    const { user } = await ac(TAM, (url, init) => {
      if (url.pathname === '/api/import/paket/pk1/uygula') {
        govde = JSON.parse(String(init.body))
        return { status: 200, body: SONUC }
      }
      return undefined
    })
    await user.click(within(turKarti('orders')).getByRole('button', { name: 'Eşlemeyi düzelt' }))
    const e = await screen.findByTestId('paket-esleme')
    await user.click(within(within(e).getByRole('radiogroup', { name: 'Sütun süzgeci' })).getByRole('radio', { name: /^Eşlenmemiş/ }))
    const toplu = within(e).getByTestId('toplu-eslenmemis')
    await user.click(within(toplu).getByRole('button', { name: 'Yok say' }))
    expect(within(toplu).getByRole('button', { name: 'Yok say' })).toHaveAttribute('aria-pressed', 'true')
    await user.click(screen.getByRole('button', { name: 'Pakete dön' }))
    // yeniden açınca karar korunur (tür kararında)
    await user.click(within(turKarti('orders')).getByRole('button', { name: 'Eşlemeyi düzelt' }))
    const e2 = await screen.findByTestId('paket-esleme')
    await user.click(within(within(e2).getByRole('radiogroup', { name: 'Sütun süzgeci' })).getByRole('radio', { name: /^Eşlenmemiş/ }))
    expect(within(within(e2).getByTestId('toplu-eslenmemis')).getByRole('button', { name: 'Yok say' })).toHaveAttribute('aria-pressed', 'true')
    await user.click(screen.getByRole('button', { name: 'Pakete dön' }))
    await user.click(uygulaDugmesi())
    await screen.findByTestId('paket-sonuc')
    expect(govde!.turler).toHaveLength(1)
    expect(govde!.turler![0]).toMatchObject({ kaynaklar: ['d1-s1', 'd2-s1'], store_unmapped: false })
    // saf gövde: karar yoksa alan hiç gitmez (sunucu varsayılanı Sakla); kaynak kararında da aynı kural
    const p = parsePaket(TAM())!
    const sakla = uygulaGovdesi(p, haller(p), {}, false, undefined, {}, new Set())
    expect(sakla.turler![0]).not.toHaveProperty('store_unmapped')
    const kaynakta = uygulaGovdesi(p, haller(p), { 'd3-s1': { ...BOS_KARAR, yokSay: true } }, false, undefined, {}, new Set(['d3-s1']))
    expect(kaynakta.kaynaklar.find((k) => k.kaynak === 'd3-s1')).toMatchObject({ store_unmapped: false })
    expect(kaynakta.turler![0]).not.toHaveProperty('store_unmapped')
  })

  it('Tur 35C: ilerleme okunur; ön denetim ve yazım ayrı metin, yüzde kaynak başına; bozuk yanıt null', () => {
    const il = parsePaketIlerleme({ paket: 'pk1', ilerleme: { durum: 'yaziliyor', islenen: 3, toplam: 12, denetlenen: 12, sira: 4, dosya: 'd-04.xlsx' } })!
    expect(il).toMatchObject({ durum: 'yaziliyor', islenen: 3, toplam: 12, sira: 4, dosya: 'd-04.xlsx' })
    expect(ilerlemeOzeti(il, String)).toEqual({ metin: '3 / 12 kaynak yazıldı · şu an 4. d-04.xlsx', yuzde: 25 })
    const on = parsePaketIlerleme({ ilerleme: { durum: 'hazirlaniyor', islenen: 0, toplam: 4, denetlenen: 1 } })!
    expect(ilerlemeOzeti(on, String)).toEqual({ metin: 'ön denetim · 1 / 4 kaynak okundu', yuzde: 25 })
    expect(ilerlemeOzeti(parsePaketIlerleme({ ilerleme: { durum: 'yok', toplam: 0 } })!, String).yuzde).toBeNull()
    expect(parsePaketIlerleme({ ilerleme: { durum: 'garip', toplam: 3 } })).toBeNull()
    expect(parsePaketIlerleme(null)).toBeNull()
    // DENETIM-35C: kaynak hata verip paket durunca "N/N yazıldı" denmez — nerede durduğu ve kaç yazıldığı
    const durdu = parsePaketIlerleme({ ilerleme: { durum: 'durdu', islenen: 3, toplam: 4, yazilan: 2, hata_sira: 3, hata_dosya: 'h-2.xlsx' } })!
    expect(ilerlemeOzeti(durdu, String)).toEqual({ metin: 'durdu · 3. kaynakta (h-2.xlsx) · 2 / 4 kaynak yazıldı', yuzde: 50 })
  })

  it('uygula 409 (zaten yazılıyor): sakin mesaj, "yazılmış olabilir" alarmı yok', async () => {
    const { user } = await ac(TAM, (url) =>
      url.pathname === '/api/import/paket/pk1/uygula'
        ? {
            status: 409,
            body: {
              detail: {
                mesaj: 'Bu kaynak şu anda yazılıyor — ikinci istek reddedildi, hiçbir şey yazılmadı',
                kaynak: 'd1-s1',
              },
            },
          }
        : undefined,
    )
    await user.click(uygulaDugmesi())
    const n = await screen.findByTestId('paket-409')
    expect(n).toHaveTextContent('Paket zaten yazılıyor ya da yazıldı')
    expect(screen.queryByTestId('paket-belirsiz')).not.toBeInTheDocument()
  })

  it('turler yoksa bugünkü kartlar aynen (tür kartı yok, düğme kaynak sayar)', async () => {
    await ac(() => yanit([K1, K2], undefined))
    expect(screen.queryByTestId('paket-tur')).not.toBeInTheDocument()
    expect(screen.getAllByTestId('paket-kaynak')).toHaveLength(2)
    expect(uygulaDugmesi()).toHaveTextContent('Paketi uygula (2 kaynak)')
  })
})

describe('Tur 21-C küçük düzeltmeler', () => {
  it('2+ dosyalı türde Tümünü yaz kapalı + (i) gerekçe; tek dosyalı kartta açık kalır', async () => {
    const { user } = await ac()
    const t = turKarti('orders')
    const sec = within(t).getByLabelText('Sipariş yazma biçimi')
    expect(within(sec).getByRole('option', { name: 'Tümünü yaz' })).toBeDisabled()
    expect(within(sec).getByRole('option', { name: 'Ekle ve güncelle' })).not.toBeDisabled()
    await user.click(within(t).getByRole('button', { name: 'Sipariş: Tümünü yaz neden kapalı' }))
    expect(await screen.findByText(/Birden çok dosyada ‘ekle \/ güncelle’ kullanılır; ‘tümünü yaz’ firmanın verisini siler/)).toBeInTheDocument()
    // tek dosyalı tür (bugünkü kart) etkilenmez
    const k4 = screen.getAllByTestId('paket-kaynak').find((e) => e.getAttribute('data-kaynak') === 'd4-s1')!
    expect(within(k4).getByRole('option', { name: 'Tümünü yaz' })).not.toBeDisabled()
    expect(within(k4).queryByRole('button', { name: /Tümünü yaz neden kapalı/ })).not.toBeInTheDocument()
  })

  it('uygulama sürerken sayaç dosya sayısını ve "sayfayı kapatmayın"ı tek satırda söyler', async () => {
    const { user } = await ac()
    const asil = globalThis.fetch
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) =>
      String(input).includes('/api/import/paket/pk1/uygula') ? new Promise<Response>(() => {}) : asil(input, init),
    )
    await user.click(uygulaDugmesi())
    const s = await screen.findByTestId('paket-sayac')
    expect(s).toHaveTextContent('3 dosya · 2 tür yazılıyor')
    expect(s).toHaveTextContent('sayfayı kapatmayın')
  })
})

describe('Tur 21-D Ş1: mükerrer seçimi varsayılanı Güncelle (KAPI kararı)', () => {
  it('sunucu seçim göndermese de eski "atla" dese de arayüz varsayılan olarak guncelle gönderir; kullanıcı seçimi kazanır', () => {
    for (const sv of [undefined, 'atla']) {
      const t: Record<string, unknown> = { ...sipTuru() }
      if (sv === undefined) delete t.mukerrer_secim
      else t.mukerrer_secim = sv
      const p = parsePaket(yanit([K1, K2, K3, K4], [t, CARI_TURU]))!
      expect(uygulaGovdesi(p, haller(p), {}, false, undefined, {}, new Set()).turler![0]!.mukerrer_secim).toBe('guncelle')
      const secili = uygulaGovdesi(p, haller(p), {}, false, undefined, { orders: { ...BOS_KARAR, mukerrerSecim: 'atla' } }, new Set())
      expect(secili.turler![0]!.mukerrer_secim).toBe('atla')
    }
  })
})

describe('Tur 21-D: ayrı eşlenen kartta Tümünü yaz + aynı türde başka dosya (DENETIM-22 K1)', () => {
  it('ayrı eşlenen sipariş dosyasında Tümünü yaz → türdeki diğer dosyalar için uyarı; tek dosyalı türde uyarı yok', async () => {
    const { user } = await ac()
    await user.click(within(within(turKarti('orders')).getByTestId('tur-farkli')).getByRole('button', { name: 'Ayrı eşle' }))
    await screen.findByTestId('paket-esleme')
    await user.click(screen.getByRole('button', { name: 'Pakete dön' }))
    const kart = (id: string) => screen.getAllByTestId('paket-kaynak').find((e) => e.getAttribute('data-kaynak') === id)!
    await waitFor(() => expect(kart('d3-s1')).toBeTruthy())
    expect(within(kart('d3-s1')).queryByTestId('replace-turde-baska')).not.toBeInTheDocument()
    await user.selectOptions(within(kart('d3-s1')).getByLabelText(/yazma biçimi$/), 'replace')
    const u = within(kart('d3-s1')).getByTestId('replace-turde-baska')
    expect(kart('d3-s1')).toHaveTextContent('Bu türde pakette 2 dosya daha var')
    expect(u).toHaveTextContent('“veritabanında” sayılıp atlanmaz, yeniden yazılır — hiçbir kayıt sessizce kaybolmaz')
    // tek dosyalı tür (borç-alacak): Tümünü yaz seçilse de uyarı yok
    await user.selectOptions(within(kart('d4-s1')).getByLabelText(/yazma biçimi$/), 'replace')
    expect(within(kart('d4-s1')).queryByTestId('replace-turde-baska')).not.toBeInTheDocument()
  })
})

describe('Tur 21-E O1: Önce dene özeti tür paketinde dürüst (DENETIM-22B O1)', () => {
  const kuruIle = (rows: Parameters<typeof sonuc>[0]) => async () => {
    const { user } = await ac(TAM, (url, init) =>
      url.pathname === '/api/import/paket/pk1/uygula' && JSON.parse(String(init.body)).dry_run
        ? { status: 200, body: { ...sonuc(rows), dry_run: true } }
        : undefined,
    )
    await user.click(screen.getByRole('button', { name: /Önce dene/ }))
    return { user, ozet: await screen.findByTestId('paket-kuru') }
  }

  it('türde 2+ kaynak: eklenen/güncellenen ayrımı gösterilmez; yazılacak toplam ~N · mükerrer atlanacak M + (i) gerekçe', async () => {
    const { user, ozet } = await kuruIle([
      { kaynak: 'd1-s1', dosya: 'hafta1.csv', vt: 'orders', run: 0, muk: 0 },
      { kaynak: 'd2-s1', dosya: 'hafta2.csv', vt: 'orders', run: 0, muk: 2 },
      { kaynak: 'd4-s1', dosya: 'cari.csv', vt: 'ledger', run: 0, muk: null },
    ])()
    expect(ozet).toHaveTextContent('Önce dene · yazılacak toplam ~12 · mükerrer atlanacak 2 — hiçbir şey yazılmadı')
    expect(ozet).not.toHaveTextContent('eklenecek')
    await user.click(within(ozet).getByRole('button', { name: 'Önce dene: sayılar neden yaklaşık' }))
    expect(await screen.findByText(/eklenen \/ güncellenen ayrımı uygulamada kesinleşir/)).toBeInTheDocument()
  })

  it('her türde tek kaynak: ayrım kesin, eski metin kalır', async () => {
    const { ozet } = await kuruIle([
      { kaynak: 'd1-s1', dosya: 'hafta1.csv', vt: 'orders', run: 0, muk: null },
      { kaynak: 'd4-s1', dosya: 'cari.csv', vt: 'ledger', run: 0, muk: null },
    ])()
    expect(ozet).toHaveTextContent('Önce dene · 8 kayıt eklenecek, 0 güncellenecek — hiçbir şey yazılmadı')
    expect(within(ozet).queryByRole('button', { name: /neden yaklaşık/ })).not.toBeInTheDocument()
  })
})

describe('Tur 21-E Ş1: sonuçta "0 mükerrer atlandı" ile "Atlanan 1" çelişkisi (DENETIM-22B)', () => {
  it('motorun kendi atladığı satır mükerrerden ayrı söylenir; mükerrer = atlanan ise ek metin yok', async () => {
    const { user } = await ac(TAM, (url) =>
      url.pathname === '/api/import/paket/pk1/uygula'
        ? {
            status: 200,
            body: sonuc([
              { kaynak: 'd1-s1', dosya: 'hafta1.csv', vt: 'orders', run: 10, muk: 0, atl: 1 },
              { kaynak: 'd2-s1', dosya: 'hafta2.csv', vt: 'orders', run: 11, muk: 2 },
            ]),
          }
        : undefined,
    )
    await user.click(uygulaDugmesi())
    const s = await screen.findByTestId('paket-sonuc')
    const satir = (id: string) => within(s).getAllByTestId('sonuc-satir').find((e) => e.getAttribute('data-kaynak') === id)!
    expect(satir('d1-s1')).toHaveTextContent('0 mükerrer atlandı · 1 satırı içe aktarma kendisi atladı (değişiklik yok ya da eksik / çakışan alan)')
    expect(satir('d2-s1')).toHaveTextContent('2 mükerrer atlandı')
    expect(satir('d2-s1')).not.toHaveTextContent('kendisi atladı')
  })
})
