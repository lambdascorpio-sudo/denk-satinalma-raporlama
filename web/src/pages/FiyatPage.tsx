import { TesisKirilimHucresi, tesisKirilimiVar, tesisKirilimKolonu, tesisKirilimOku } from './satinalma/tabloFiltreBag'
import { useMemo, useState } from 'react'
import { FiltreliDataTable, tesisKolonu } from './satinalma/tabloFiltreBag'
import { excelSatirSuzgeci, satirAnahtari } from '../ui/tabloKurali'
import { buildUrl } from '../api/client'
import { useApiGet, useApiGetWithBasis } from '../api/query'
import { errorText } from '../components/ErrorBox'
import { useDisaAktar } from '../components/indirme'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useDrawerStack } from '../drawer/drawerState'
import { useFilters, useTesisKapisi } from '../shell/filters'
import { firmaRenkTablosu } from '../shell/firmaRenk'
import {
  Card,
  Bilgi,
  DecisionHeader,
  HBar,
  MQ_PHONE,
  useMedia,
  HeatGrid,
  HeatLegend,
  LineChart,
  LinkButton,
  NoData,
  NoticeCard,
  SeriesLegend,
  Skeleton,
  Swatch,
  fmtAmount,
  fmtDate,
  fmtInt,
  fmtOne,
  fmtPct,
  fmtSigned,
  minTableWidth,
  seriesByRank,
  type Column,
  type SentencePart,
  type SeriesTone,
  PanoSatir,
  BilgiNotu,
  fmtSayi,
  ActionBar,
  PageFrame,
  fmtAnlamli,
} from '../ui'
import { arr, num, obj, str } from './satinalma/kapsam'
import { KuralKapsamSatiri } from './ayarlar/haric/KuralKapsami'
import { kaliciKuralOku } from './ayarlar/haric/haricVeri'

// ── Veri (GET /api/analiz/fiyat) ─────────────────────────────────────────────

/** Sunucunun para birimi anahtarı 'TL' (kur kuralı) — ekranda TRY yazılır (tasarım). */
export const pbAdi = (c: string | null) => (c === null ? '—' : c === 'TRY' ? 'TL' : c)

export interface EndeksSeri {
  currency: string
  values: (number | null)[]
  products: number
  change: number | null
  broken: boolean
}
export interface IsiSatir {
  productId: number | null
  name: string | null
  currency: string | null
  cells: (number | null)[]
}
export interface Liste {
  /** Tur 77: kalemin tesis etiketi; sunucu göndermiyorsa undefined (bkz. `listeTesisli`) */
  tesis?: unknown
  itemId: number | null
  orderId: number | null
  orderNo: string | null
  product: string | null
  company: string | null
  supplier: string | null
  price: number | null
  currency: string | null
  /** Tur 41 B: kalemin miktarı + ölçü birimi */
  quantity: number | null
  unit: string | null
  median: number | null
  ratio: number | null
  date: string | null
}
export interface Fiyat {
  months: string[]
  labels: string[]
  series: EndeksSeri[]
  heat: IsiSatir[]
  heatCandidates: number | null
  prev: { items: number | null; compared: number | null; impact: number | null; noRate: number; rule: string | null }
  cons: { total: number | null; reason: string | null; rows: { productId: number | null; name: string | null; impact: number | null }[]; other: { products: number; impact: number | null } | null; noRate: number; noQty: number; rule: string | null }
  sister: { keys: number | null; upper: number | null; lower: number | null; reason: string | null; noRate: number; rows: { tesisKirilimi: Record<string, unknown>[]; productId: number | null; name: string | null; currency: string | null; unit: string | null; highQty: number | null; lowQty: number | null; high: string | null; low: string | null; diff: number | null }[]; rule: string | null }
  anomaly: { items: number | null; amount: number | null; list: Liste[]; rule: string | null }
  suspect: { items: number | null; amount: number | null; list: Liste[]; rule: string | null }
  /** 10× belirsiz (az örnek): pozitif fiyatlı alımı 3’ten az grupta en yüksek/en düşük 10×’u aşar — hangisi yanlış bilinemez, hepsi hariç */
  ambiguous: { items: number | null; amount: number | null }
  period: { months: number | null; start: string | null; end: string | null; text: string | null }
  priorYear: boolean
  unknownUnit: number | null
}

const nums = (v: unknown): (number | null)[] => (Array.isArray(v) ? v.map((x) => num(x)) : [])
const strs = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [])

/** Tur 41 B: kardeş satırında "5 / 20 AD"; biri yoksa "—" (birim bilinmiyor ya da miktarı boş kalem — toplanmaz). */
export function miktarCifti(a: number | null, b: number | null, birim: string | null): string {
  if (a === null && b === null) return '—'
  return `${fmtSayi(a) ?? '—'} / ${fmtSayi(b) ?? '—'}${birim ? ` ${birim}` : ''}`
}

/** Tur 77: tesis sütunu yalnız kapı açık VE alan yanıtta varsa. Alan yoksa "atanmamış" denmez, sütun çizilmez. */
export function listeTesisli(kapi: boolean, rows: readonly Liste[] | undefined): boolean {
  return kapi && !!rows?.some((r) => r.tesis !== undefined)
}

export function parseListe(v: unknown): Liste[] {
  return arr(v).map((r) => ({
    itemId: num(r.item_id),
    orderId: num(r.order_id),
    orderNo: str(r.order_no),
    product: str(r.product_name),
    company: str(r.company),
    supplier: str(r.supplier),
    price: num(r.unit_price),
    currency: str(r.currency),
    quantity: num(r.quantity),
    unit: str(r.unit),
    median: num(r.medyan),
    ratio: num(r.oran),
    tesis: r.tesis,
    date: str(r.date),
  }))
}

export function parseFiyat(raw: unknown): Fiyat | null {
  const o = obj(raw)
  if (!o) return null
  const e = obj(o.endeks) ?? {}
  const h = obj(o.isi_haritasi) ?? {}
  const p = obj(o.onceki_alim) ?? {}
  const k = obj(o.konsolidasyon) ?? {}
  const kd = obj(o.kardes) ?? {}
  const an = obj(o.anomali) ?? {}
  const su = obj(o.suphe) ?? {}
  const b = obj(o.basis) ?? {}
  const d = obj(b.donem) ?? {}
  const ks = obj(b.karsilastirma) ?? {}
  const diger = obj(k.diger)
  return {
    months: strs(e.aylar),
    labels: strs(e.etiketler),
    series: arr(e.seriler).map((s) => ({
      currency: str(s.currency) ?? '—',
      values: nums(s.degerler),
      products: num(s.urun) ?? 0,
      change: num(s.degisim_pct),
      broken: s.zincir_koptu === true,
    })),
    heat: arr(h.satirlar).map((r) => ({ productId: num(r.product_id), name: str(r.product_name), currency: str(r.currency), cells: nums(r.degisim_pct) })),
    heatCandidates: num(h.aday),
    prev: { items: num(p.kalem), compared: num(p.karsilastirilan), impact: num(p.etki_try), noRate: num(p.kur_yok) ?? 0, rule: str(p.kural) },
    cons: {
      total: num(k.toplam_try),
      reason: str(k.neden),
      rows: arr(k.satirlar).map((r) => ({ productId: num(r.product_id), name: str(r.product_name), impact: num(r.etki_try) })),
      other: diger ? { products: num(diger.urun) ?? 0, impact: num(diger.etki_try) } : null,
      noRate: num(k.kur_yok) ?? 0,
      noQty: num(k.miktar_yok) ?? 0,
      rule: str(k.kural),
    },
    sister: {
      keys: num(kd.anahtar),
      upper: num(kd.etki_ucuza_try),
      lower: num(kd.etki_ortalamaya_try),
      reason: str(kd.neden),
      noRate: num(kd.kur_yok) ?? 0,
      rows: arr(kd.satirlar).map((r) => ({
        productId: num(r.product_id),
        name: str(r.product_name),
        currency: str(r.currency),
        unit: str(r.unit),
        highQty: num(r.pahali_miktar),
        lowQty: num(r.ucuz_miktar),
        tesisKirilimi: tesisKirilimOku(r.tesis_kirilimi),
        high: str(r.pahali_firma),
        low: str(r.ucuz_firma),
        diff: num(r.fark_pct),
      })),
      rule: str(kd.kural),
    },
    anomaly: { items: num(an.kalem), amount: num(an.tutar_try), list: parseListe(an.liste), rule: str(an.kural) },
    suspect: { items: num(su.kalem), amount: num(su.tutar_try), list: parseListe(su.liste), rule: str(su.kural) },
    ambiguous: { items: num(obj(o.belirsiz)?.kalem), amount: num(obj(o.belirsiz)?.tutar_try) },
    period: { months: num(d.ay), start: str(d.baslangic), end: str(d.bitis), text: str(d.metin) },
    priorYear: ks.onceki_yil_verisi === true,
    unknownUnit: num(b.birim_bilinmeyen_kalem),
  }
}

/** "kur yok N" sayacı (0 ise boş): kur çevrimli tutarlara girmeyen kalem (Tur 5 A kuralı). */
export function kurYokNotu(n: number | null | undefined): string {
  return n ? ` Kur yok ${fmtInt(n)} kalem hariç.` : ''
}

/** Kalem var ama hepsi kursuz: neden "kalem yok" değil (B6). */
export function kurYokBaslik(n: number | null | undefined): string {
  return n === null || n === undefined ? 'Kur yok — kalem sayısı: veri yok' : `Kur yok — ${fmtInt(n)} kalem hesaplanamadı`
}

/** X4 dönem dili: "dönem (7 ay)". */
export const donemMetni = (ay: number | null) => (ay === null ? 'dönem' : `dönem (${fmtInt(ay)} ay)`)

export function buildFiyatSentence(f: Fiyat): SentencePart[] {
  const parts: SentencePart[] = []
  const tl = f.series.find((s) => s.currency === 'TL')
  if (tl && tl.change !== null) {
    const yon = Math.abs(tl.change) < 0.05 ? ' değişmedi' : tl.change > 0 ? ' arttı' : ' azaldı'
    parts.push(`Tekrar eden ürünlerde TL fiyatları ${donemMetni(f.period.months)} `, {
      text: fmtPct(Math.abs(tl.change)) ?? '',
      mono: true,
      tone: tl.change > 0 ? 'uyari' : 'notr',
      title: 'TL fiyat endeksi · dayanak',
      detail: `Zincir endeks: ardışık iki ayda da alınan ${fmtInt(tl.products)} ürünün fiyat oranları; ilk ay = 100, son ay ${fmtOne(tl.values.filter((v) => v !== null).at(-1))}.`,
    }, yon)
  }
  if (f.prev.items !== null && f.prev.items > 0) {
    parts.push(parts.length ? '. ' : '', {
      text: `${fmtInt(f.prev.items)} kalem`,
      mono: true,
      tone: 'uyari',
      title: 'Son alıma göre pahalı · dayanak',
      // eşik metni sunucudan (tek sabit, sınır dahil nötr) — ekranda eşik sayısı koda yazılmaz
      detail: `${f.prev.rule ? `Kural: ${f.prev.rule}` : 'Kural sunucudan gelmedi'}; ${fmtInt(f.prev.compared)} karşılaştırılabilir kalemden.${f.prev.noRate ? ` Kur yok ${fmtInt(f.prev.noRate)} kalem TL etkisine girmedi.` : ''}`,
    }, ' son alıma göre pahalı')
    if (f.prev.impact !== null)
      parts.push(' (', { text: fmtAmount(f.prev.impact, 'TL') ?? '', mono: true, title: 'TL etkisi', detail: 'Fark × miktar × kalemin kendi kuru.' }, ')')
  }
  if (f.cons.total !== null && f.cons.total > 0) {
    parts.push(parts.length ? '; hep en ucuzdan alınsaydı ' : 'Hep en ucuzdan alınsaydı ', {
      text: fmtAmount(f.cons.total) ?? '',
      mono: true,
      title: 'Konsolidasyon fırsatı · dayanak',
      detail: f.cons.rule ?? '',
    }, ' daha az ödenirdi')
  }
  if (parts.length) parts.push('.')
  return parts
}

const signedInt = (v: number) => (Math.abs(v) < 0.5 ? '0' : fmtSigned(v, 0) ?? '')

// ── Ekran ────────────────────────────────────────────────────────────────────

export function FiyatPage() {
  const telefon = useMedia(MQ_PHONE)
  const { apiQuery } = useFilters()
  const tesisAcik = useTesisKapisi()
  const { open } = useDrawerStack()
  const q = useApiGet('/api/analiz/fiyat', { query: apiQuery })
  const compQ = useApiGetWithBasis('/api/analytics/companies')
  const firmaRenk = useMemo(() => firmaRenkTablosu(compQ.data?.data), [compQ.data])
  const f = useMemo(() => (q.data !== undefined ? parseFiyat(q.data) : null), [q.data])
  // Tur 63-I (Mesaj 41 G): kalıcı hariç tutma kuralı varsa kapsam satırı "N ürün kural gereği hariç" + "N kalemden"
  const kk = useMemo(() => kaliciKuralOku(obj(q.data)?.basis), [q.data])
  // X7 benzeri kararlılık: TRY her zaman ilk renk (tasarım), diğerleri eşleşen ürün sayısına göre; eşleşmesi olmayan seri çizilmez
  const seriler = useMemo(
    () => (f ? [...f.series].filter((s) => s.products > 0).sort((a, b) => Number(b.currency === 'TL') - Number(a.currency === 'TL') || b.products - a.products || a.currency.localeCompare(b.currency)) : []),
    [f],
  )
  const [liste, setListe0] = useState<'suphe' | 'anomali' | null>(null)
  // Mesaj 30 yayma (Z1): ekrandaki tablo filtresi Excel'e — ana sayfa (kardeş) `satir`, açık liste ek sayfası `liste_satir`
  type Suz = { anahtarlar: string[]; etiketler: string[] } | null
  const [kardesSuz, setKardesSuz] = useState<Suz>(null)
  const [listeSuz, setListeSuz] = useState<Suz>(null)
  const setListe = (x: 'suphe' | 'anomali' | null) => {
    setListeSuz(null)
    setListe0(x)
  }
  const listeExcel = Object.fromEntries(
    Object.entries(excelSatirSuzgeci(liste ? (listeSuz?.anahtarlar ?? null) : null, listeSuz?.etiketler)).map(([k, v]) => [`liste_${k}`, v]),
  )
  // Tur 19A2: pano — ana sayfa Kardeş firma fiyat farkı; kart tabloları ayrı sayfa; Anomaliler'de AÇIK liste de iner
  const disaAktar = useDisaAktar({
    secimSayisi: 0,
    secimUrl: null,
    listeUrl: buildUrl('/api/export/fiyat.xlsx', null, { ...apiQuery, liste, ...excelSatirSuzgeci(kardesSuz?.anahtarlar ?? null, kardesSuz?.etiketler), ...listeExcel }),
  })
  // Mesaj 40 (Tur 52b): Excel eylem çubuğunda (tablo çatısında değil) — dosya tüm tabloları verir
  const excelE = useExcelEylemi(disaAktar, { sayi: 'Tüm tablolar tek dosyada', testId: 'fiyat-excel' })
  const ay = f?.period.months ?? null
  const donem = f && f.period.start ? `${fmtDate(f.period.start)} – ${fmtDate(f.period.end) ?? '—'}, ${fmtInt(ay)} ay` : null

  type Kardes = Fiyat['sister']['rows'][number]
  const kardesCols: Column<Kardes>[] = [
    { key: 'urun', header: 'Ürün', cell: (r) => <span className="dui-truncate" title={r.name ?? undefined}>{r.name ?? <NoData />}</span>, width: 'minmax(120px, 2fr)', phoneSlot: 'title' },
    { key: 'pahali', header: 'Pahalı alan', cell: (r) => <FirmaAd ad={r.high} tone={r.high ? firmaRenk.get(r.high) : undefined} />, width: 'minmax(90px, 1.3fr)', phoneSlot: 'meta' },
    { key: 'ucuz', header: 'Ucuz alan', cell: (r) => <FirmaAd ad={r.low} tone={r.low ? firmaRenk.get(r.low) : undefined} />, width: 'minmax(90px, 1.3fr)', priority: 2 },
    { key: 'fark', header: 'Fark', tur: 'sayi', cell: (r) => fmtPct(r.diff) ?? <NoData />, phoneSlot: 'value' },
    // Tur 41 B: pahalı / ucuz firmanın dönem miktarı (aynı ürün · para birimi · ölçü birimi; iptal dışı)
    { key: 'miktar', header: 'Miktar', info: 'Pahalı / ucuz alımdaki miktar', tur: 'sayi', cell: (r) => miktarCifti(r.highQty, r.lowQty, r.unit), priority: 2 },
    // Tur 77: tesis başına son fiyat (satırın para biriminde) ve alım sayısı; kapı kapalıyken kırılım boş, sütun yok
    ...(tesisKirilimiVar(f?.sister.rows ?? [], (r) => r.tesisKirilimi)
      ? [{
          ...tesisKirilimKolonu<Kardes, Record<string, unknown>>((r) => r.tesisKirilimi, () => null),
          cell: (r: Kardes) => <TesisKirilimHucresi satirlar={r.tesisKirilimi} deger={(k) => `${fmtAnlamli(num(k.son_fiyat)) ?? 'veri yok'} ${r.currency ?? ''} · ${fmtSayi(num(k.alim)) ?? '—'} alım`} />,
        }]
      : []),
  ]
  const listeCols: Column<Liste>[] = [
    { key: 'urun', header: 'Ürün', cell: (r) => <span className="dui-truncate" title={r.product ?? undefined}>{r.product ?? <NoData />}</span>, width: 'minmax(180px, 3fr)', phoneSlot: 'title' },
    { key: 'firma', header: 'Firma', cell: (r) => <span className="dui-truncate" title={r.company ?? undefined}>{r.company ?? <NoData />}</span>, width: 'minmax(120px, 2fr)', priority: 2 },
    ...(listeTesisli(tesisAcik, liste === 'suphe' ? f?.suspect.list : f?.anomaly.list) ? [tesisKolonu<Liste>((r) => r.tesis)] : []),
    { key: 'fiyat', header: 'Birim fiyat', tur: 'tutar', cell: (r) => (r.price !== null ? `${fmtAnlamli(r.price)} ${pbAdi(r.currency)}` : <NoData />), phoneSlot: 'value' },
    { key: 'miktar', header: 'Miktar', tur: 'sayi', cell: (r) => (r.quantity !== null ? `${fmtSayi(r.quantity) ?? ''}${r.unit ? ` ${r.unit}` : ''}` : <NoData />), priority: 2 },
    { key: 'medyan', header: 'Medyan', tur: 'sayi', cell: (r) => fmtAnlamli(r.median) ?? <NoData />, priority: 3 },
    { key: 'oran', header: 'Oran', tur: 'sayi', cell: (r) => (r.ratio !== null ? `${fmtOne(r.ratio)}×` : <NoData />), phoneSlot: 'meta' },
  ]

  return (
    <PageFrame density="pano" className="page dui-listpage dui-listpage--pano dui-pano" eylemler={<ActionBar eylemler={{ excel: excelE }} label="Fiyat eylemleri" />}>
      <DecisionHeader
        title="Fiyat"
        parts={f ? buildFiyatSentence(f) : []}
        rule={
          <span data-testid="karsilastirma-kurali">
            <b>Karşılaştırma kuralı (bu ekranın tümü):</b> aynı dönem{donem ? ` (${donem})` : ''}, aynı ürün kodu, aynı para birimi. Birim bilinmediği için aynı kod = aynı birim varsayılır.
          </span>
        }
        status={
          q.isPending ? (
            <Skeleton layout="cumle" label="Karar cümlesi yükleniyor" />
          ) : q.isError ? (
            <NoticeCard kind="hata" title="Fiyat analizi alınamadı">
              {errorText(q.error)} — ekranda eski sayı bırakılmaz.
            </NoticeCard>
          ) : undefined
        }
      >
        {/* Tur 86: telefonda not satır açmaz; "Bu sayfa hakkında"da kalır */}
        {f && !f.priorYear &&
          (telefon ? (
            <Bilgi label="Yıl karşılaştırması" title="Yıl karşılaştırması" testId="fiyat-yil-notu">
              yıl karşılaştırması henüz yok · önceki yıl verisi yok
            </Bilgi>
          ) : (
            <span className="dui-card__sub">yıl karşılaştırması henüz yok · önceki yıl verisi yok</span>
          ))}
      </DecisionHeader>
      <KuralKapsamSatiri kk={kk} testId="fiyat-kural-kapsam" />
      {q.isPending ? (
        <Skeleton layout="kart" adet={1} label="Fiyat grafikleri yükleniyor" />
      ) : f ? (
        <>
          {/* Tur 70-B (karar: "kartlar yan yanaydı, bozuldu"): endeks (~355 px) ısı haritasından (~550 px) kısaydı, kardeş
              tablosu (~440 px) konsolidasyondan (~270 px) çok uzundu → denge kuralı iki satırı da alt alta yığıyordu. Kısa iki kart
              tek sütunda üst üste, ısı haritasının yanında; kardeş tablosu kendi tam genişlik satırında (Harcama ürün listesi gibi). */}
          <PanoSatir>
            <div className="dui-stack">
              <Card title="Tekrar eden ürünlerde fiyat endeksi" sub="zincir endeks · ilk ay = 100 · para birimi başına, kendi para biriminde">
                {seriler.length ? (
                  <>
                    <SeriesLegend label="Para birimleri" items={seriler.map((s, i) => ({ key: s.currency, label: pbAdi(s.currency), tone: seriesByRank(i) }))} />
                    <LineChart
                      label="Fiyat endeksi"
                      labels={f.labels}
                      baseline={100}
                      formatValue={(v) => fmtInt(v) ?? ''}
                      series={seriler.map((s, i) => ({ key: s.currency, label: pbAdi(s.currency), tone: seriesByRank(i), values: s.values }))}
                    />
                    <BilgiNotu label="Eşleşen ürünler" testId="endeks-not">
                      {fmtInt(seriler.reduce((a, s) => a + s.products, 0))} ürün ardışık aylarda eşleşti (
                      {seriler.map((s) => `${pbAdi(s.currency)} ${fmtInt(s.products)}`).join(' · ')}). Endeksler birleştirilmez.
                      {f.series.some((s) => s.broken) ? ' Eşleşen ürün olmayan ayda zincir kopar; sonrası çizilmez.' : ''}
                    </BilgiNotu>
                  </>
                ) : (
                  <NoticeCard kind="veri-yok" title="Endeks kurulamadı">
                    Ardışık iki ayda aynı ürün (aynı kod, aynı para birimi) alınmadı.
                  </NoticeCard>
                )}
              </Card>
              <Card
                title="Konsolidasyon fırsatı"
                sub="hep en ucuz tedarikçiden alınsaydı"
                right={f.cons.total !== null ? <span className="dui-num">{fmtAmount(f.cons.total, 'TL')}</span> : undefined}
              >
                {f.cons.reason === 'kur_yok' ? (
                  <NoticeCard kind="veri-yok" title={f.cons.noRate ? kurYokBaslik(f.cons.noRate) : `Miktar yok — ${fmtInt(f.cons.noQty)} kalem hesaplanamadı`}>
                    İki tedarikçiden alınan kalem var; fiyat farkı TL’ye çevrilemedi (kalemin kendi kuru ya da miktar yok).
                  </NoticeCard>
                ) : f.cons.reason === 'fark_yok' ? (
                  <NoticeCard kind="gercek-sifir" title="Fiyat farkı yok">
                    Aynı ürünü birden çok tedarikçiden alan kalemlerde en ucuz ortalamanın üstünde alım yok.
                  </NoticeCard>
                ) : f.cons.total === null ? (
                  <NoticeCard kind="veri-yok" title="Hesaplanamadı">
                    Aynı ürünü (aynı kod, aynı para birimi) en az iki tedarikçiden alan kalem yok.
                  </NoticeCard>
                ) : (
                  <>
                    {f.cons.rows.map((r) => (
                      <HBar key={r.productId ?? r.name} label={<span title={r.name ?? undefined}>{r.name ?? '—'}</span>} value={r.impact} max={f.cons.rows[0]?.impact ?? 1} valueText={fmtAmount(r.impact)} />
                    ))}
                    {f.cons.other && (
                      <HBar label={`Diğer ${fmtInt(f.cons.other.products)} ürün`} value={f.cons.other.impact} max={Math.max(f.cons.other.impact ?? 0, f.cons.rows[0]?.impact ?? 1)} valueText={fmtAmount(f.cons.other.impact)} />
                    )}
                    <BilgiNotu label="Hesaba girmeyenler">
                      Teslim süresi, vade, kalite ve kapasite hesaba girmez; üst sınırdır.{kurYokNotu(f.cons.noRate)}
                    </BilgiNotu>
                  </>
                )}
              </Card>
            </div>
            <Card title="İlk alım ayına göre fiyat değişimi · %" sub="ısı haritası · yeşil ucuzladı, kırmızı pahalandı · taralı: o ay alım yok">
              {f.heat.length ? (
                <>
                  <HeatGrid
                    label="Fiyat değişimi ısı haritası"
                    columns={f.labels}
                    formatCell={signedInt}
                    rows={f.heat.map((r, i) => ({
                      key: `${r.productId ?? i}-${r.currency ?? ''}`,
                      label: r.name ?? '—',
                      sub: pbAdi(r.currency),
                      cells: r.cells,
                      titles: r.cells.map((c, j) => `${f.labels[j] ?? ''}: ${c === null ? 'alım yok' : fmtPct(c, { signed: true })}`),
                    }))}
                  />
                  <HeatLegend low="−%20" high="+%20 ve üstü" none="o ay alım yok" />
                  <BilgiNotu label="Seçim kuralı">
                    En az 3 ayda alınan {fmtInt(f.heatCandidates)} üründen harcamaya göre ilk {fmtInt(f.heat.length)}.
                  </BilgiNotu>
                </>
              ) : (
                <NoticeCard kind="veri-yok" title="Isı haritası için yeterli alım yok">
                  En az 3 farklı ayda alınan ürün yok.
                </NoticeCard>
              )}
            </Card>
          </PanoSatir>
          <Card
            title="Kardeş firma fiyat farkı"
            sub="alt: grup ortalaması · üst: grup en ucuzu"
            right={f.sister.upper !== null ? <span className="dui-num">{`${fmtAmount(f.sister.lower) ?? '—'}–${fmtAmount(f.sister.upper, 'TL') ?? '—'}`}</span> : undefined}
          >
            {f.sister.reason === 'kur_yok' ? (
              <NoticeCard kind="veri-yok" title={kurYokBaslik(f.sister.noRate)}>
                Aynı ürünü iki firma aldı; fiyat farkı TL’ye çevrilemedi (kalemin kendi kuru yok).
              </NoticeCard>
            ) : f.sister.rows.length === 0 ? (
              <NoticeCard kind="veri-yok" title="Karşılaştırılacak kardeş alım yok">
                Aynı ürünü (aynı kod, aynı para birimi) en az iki firma almadı.
              </NoticeCard>
            ) : (
              <>
                <FiltreliDataTable
                  tablo="fiyat-kardes"
                  onSuz={(rows, etiketler) => setKardesSuz(rows ? { anahtarlar: rows.map((r) => satirAnahtari(r.productId ?? r.name, r.currency)), etiketler } : null)}
                  rows={f.sister.rows}
                  columns={kardesCols}
                  rowKey={(r) => `${r.productId ?? r.name}-${r.currency ?? ''}`}
                  label="Kardeş firma fiyat farkı"
                  minWidth={minTableWidth(kardesCols)}
                />
                {f.sister.noRate ? <span className="dui-card__sub">{kurYokNotu(f.sister.noRate).trim()}</span> : null}
              </>
            )}
          </Card>
          <Card title="Anomaliler" sub="medyanın 1/3’ünden az veya 3 katından fazla">
            <div className="dui-grid-2">
              <div className="dui-stack">
                <HBar label="Fiyat anomalisi" value={f.anomaly.items} max={Math.max(f.anomaly.items ?? 0, f.suspect.items ?? 0, 1)} tone="uyari" valueText={`${fmtInt(f.anomaly.items)} kalem`} note="tutarlara dahil, işaretli" />
                <HBar label="Birim/kayıt şüphesi" value={f.suspect.items} max={Math.max(f.anomaly.items ?? 0, f.suspect.items ?? 0, 1)} tone="uyari" valueText={`${fmtInt(f.suspect.items)} kalem`} note="oran > 10× · toplamlardan hariç" />
                {f.ambiguous.items !== null && <HBar label="10× belirsiz (az örnek)" value={f.ambiguous.items} max={Math.max(f.anomaly.items ?? 0, f.suspect.items ?? 0, f.ambiguous.items, 1)} tone="uyari" valueText={`${fmtInt(f.ambiguous.items)} kalem`} note="pozitif fiyatlı alımı 3’ten az grupta 10×’u aşan fark · hangisi yanlış bilinemez · toplamlardan hariç" />}
              </div>
              <NoticeCard kind="bilgi" title="Birim bilinmiyor">
                Aynı kod = aynı birim varsayılır ({fmtInt(f.unknownUnit)} kalemde ölçü birimi yok). 10× üstü oranlar büyük olasılıkla birim farkıdır (kg / ton); para toplamlarına girmez.{' '}
                {(f.suspect.items ?? 0) > 0 && <LinkButton onClick={() => setListe(liste === 'suphe' ? null : 'suphe')}>{`${fmtInt(f.suspect.items)} kalemi listele`}</LinkButton>}{' '}
                {(f.anomaly.items ?? 0) > 0 && <LinkButton onClick={() => setListe(liste === 'anomali' ? null : 'anomali')}>{`${fmtInt(f.anomaly.items)} anomaliyi listele`}</LinkButton>}
              </NoticeCard>
            </div>
            {liste && (
              <FiltreliDataTable
                tablo={`fiyat-${liste}`}
                onSuz={(rows, etiketler) => setListeSuz(rows ? { anahtarlar: rows.map((r) => satirAnahtari(r.itemId)), etiketler } : null)}
                rows={liste === 'suphe' ? f.suspect.list : f.anomaly.list}
                columns={listeCols}
                rowKey={(r) => String(r.itemId)}
                label={liste === 'suphe' ? 'Birim/kayıt şüphesi kalemleri' : 'Fiyat anomalisi kalemleri'}
                onOpen={(r) => {
                  if (r.orderId !== null) open({ kind: 'siparis', id: r.orderId })
                }}
                minWidth={minTableWidth(listeCols)}
              />
            )}
          </Card>
        </>
      ) : null}
    </PageFrame>
  )
}

/** Firma adı + X7 renk karesi (renk tablosunda yoksa kare çizilmez). */
export function FirmaAd({ ad, tone }: { ad: string | null; tone?: SeriesTone }) {
  if (!ad) return <NoData />
  return (
    <span className="dui-legend-item" title={ad}>
      {tone !== undefined && <Swatch tone={tone} />}
      <span className="dui-truncate">{ad}</span>
    </span>
  )
}
