import { TesisKirilimHucresi, tesisKirilimOku, tesisMetni } from './satinalma/tabloFiltreBag'
import { useMemo } from 'react'
import { buildUrl } from '../api/client'
import { useApiGet, useApiGetWithBasis } from '../api/query'
import { errorText } from '../components/ErrorBox'
import { useDisaAktar } from '../components/indirme'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useFilters } from '../shell/filters'
import { firmaRenkTablosu } from '../shell/firmaRenk'
import {
  BarTrend,
  Card,
  DecisionHeader,
  DotStrip,
  HBar,
  NoticeCard,
  SeriesLegend,
  Skeleton,
  StackBar,
  fmtAmount,
  fmtInt,
  fmtOne,
  fmtPct,
  seriesByRank,
  type SentencePart,
  type SeriesTone,
  PanoSatir,
  type Column,
  EmptyState,
  ActionBar,
  PageFrame,
} from '../ui'
import { FiltreliDataTable } from './satinalma/tabloFiltreBag'
import { donemMetni, kurYokBaslik, kurYokNotu, pbAdi } from './FiyatPage'
import { ApiKapsamDisi, kapsamDisiTuru, type KapsamDisiTur } from './mobil/FirmaYetkisi'
import { arr, num, obj, str } from './satinalma/kapsam'
import { KatalogKilidi } from './satinalma/kilit'
import { FirmaGostergeleri } from './satinalma/firmaGostergeleri'

/** Nakit kilidi (sunucu `kilitli[].key`) → analiz kataloğu sütunu (ERP örnek adları için; mesaj9 M12). */
const NAKIT_KILIT_SUTUNU: Record<string, string> = { odeme_tarihi: 'gercek_odeme_tarihi', cari_bakiye: 'tedarikci_bakiye' }

// ── Veri (GET /api/analiz/nakit — Mali İşler’in genişletilmesi, mesaj7 nakit-1440-r2) ─────────

export interface PesinSatir {
  company: string | null
  firms: number | null
  spend: number | null
  cash: number | null
  card: number | null
  tesisKirilimi: Record<string, unknown>[]
}
export interface VadeSatir {
  supplier: string | null
  impact: number | null
  points: { company: string | null; days: number; tesisKirilimi: Record<string, unknown>[] }[]
}
export interface Kova {
  label: string
  items: number
  amount: number | null
  noRate: number
}
export interface Nakit {
  cash: { rows: PesinSatir[]; other: PesinSatir | null; groupCash: number | null; groupCard: number | null; noRate: number; rule: string | null }
  term: { rows: VadeSatir[]; suppliers: number | null; differing: number | null; impact: number | null; extraDays: number | null; noRate: number; rule: string | null }
  fx: { rows: { currency: string; amount: number | null; amountTry: number | null; share: number | null; noRate: number }[]; fxShare: number | null; noRate: number }
  aging: { buckets: Kova[]; noDate: Kova | null; total: number | null; over30: number | null; items: number; noRate: number; noData: boolean; refDate: string | null; rule: string | null }
  invoicedUndelivered: { items: number; amount: number | null; noRate: number; noData: boolean; cash: { items: number; amount: number | null }; other: { items: number; amount: number | null }; rule: string | null }
  /** kapsamDisi: sütun kuralı bu kilidin kayıt türünü gizliyor — "sütun gerekli / içeri aktar" DEĞİL (Tur 5 entegre O2) */
  locks: { key: string; column: string; reason: string; kapsamDisi: KapsamDisiTur | null }[]   // tür sunucudan (kilitli[].tur)
  months: number | null
}

const kova = (r: Record<string, unknown>): Kova => ({ label: str(r.kova) ?? '—', items: num(r.kalem) ?? 0, amount: num(r.tutar_try), noRate: num(r.kur_yok) ?? 0 })
const pesin = (r: Record<string, unknown>): PesinSatir => ({ company: str(r.company), firms: num(r.firma), spend: num(r.harcama_try), cash: num(r.pesin_pct), card: num(r.kart_pct), tesisKirilimi: tesisKirilimOku(r.tesis_kirilimi) })


type DovizSatiri = Nakit['fx']['rows'][number]
/** Döviz payı küçük tablosu (Mesaj 30 karar 11: filtre yalnız bu kartı daraltır). TRY karşılığı kuru yoksa "kur yok". */
const DOVIZ_SUTUNLARI: Column<DovizSatiri>[] = [
  { key: 'pb', header: 'Para birimi', cell: (r) => pbAdi(r.currency), text: (r) => pbAdi(r.currency) },
  { key: 'tutar', header: 'Kendi tutarı', tur: 'tutar', cell: (r) => `${fmtInt(r.amount) ?? '—'} ${pbAdi(r.currency)}`, sortValue: (r) => r.amount },
  { key: 'try', header: 'TL karşılığı', tur: 'tutar', cell: (r) => (r.amountTry !== null ? fmtAmount(r.amountTry, 'TL') : 'kur yok, hariç'), sortValue: (r) => r.amountTry },
  { key: 'pay', header: 'Pay', tur: 'sayi', cell: (r) => fmtPct(r.share) ?? '—', sortValue: (r) => r.share },
]

export function parseNakit(raw: unknown): Nakit | null {
  const o = obj(raw)
  if (!o) return null
  const pk = obj(o.pesin_kart) ?? {}
  const v = obj(o.vade) ?? {}
  const dv = obj(o.doviz) ?? {}
  const y = obj(o.yaslandirma) ?? {}
  const ft = obj(o.faturali_teslimsiz) ?? {}
  const ftp = obj(ft.pesin) ?? {}
  const ftd = obj(ft.vadeli_ya_da_bilinmeyen) ?? {}
  const diger = obj(pk.diger)
  const ty = obj(y.tarih_yok)
  return {
    cash: { rows: arr(pk.satirlar).map(pesin), other: diger ? pesin(diger) : null, groupCash: num(pk.grup_pesin_pct), groupCard: num(pk.grup_kart_pct), noRate: num(pk.kur_yok) ?? 0, rule: str(pk.kural) },
    term: {
      rows: arr(v.satirlar).map((r) => ({
        supplier: str(r.supplier),
        impact: num(r.etki_try),
        points: arr(r.noktalar).flatMap((n) => (num(n.gun) === null ? [] : [{ company: str(n.company), days: num(n.gun) as number, tesisKirilimi: tesisKirilimOku(n.tesis_kirilimi) }])),
      })),
      suppliers: num(v.tedarikci),
      differing: num(v.farkli_vadeli),
      impact: num(v.etki_try),
      extraDays: num(v.ortalama_ek_gun),
      noRate: num(v.kur_yok) ?? 0,
      rule: str(v.kural),
    },
    fx: {
      rows: arr(dv.satirlar).map((r) => ({ currency: str(r.currency) ?? '—', amount: num(r.tutar), amountTry: num(r.tutar_try), share: num(r.pay_pct), noRate: num(r.kur_yok) ?? 0 })),
      fxShare: num(dv.doviz_pay_pct),
      noRate: num(dv.kur_yok) ?? 0,
    },
    aging: { buckets: arr(y.kovalar).map(kova), noDate: ty ? kova(ty) : null, total: num(y.toplam_try), over30: num(y.otuz_ustu_try), items: num(y.kalem) ?? 0, noRate: num(y.kur_yok) ?? 0, noData: y.veri_yok === true, refDate: str(y.reference_date), rule: str(y.kural) },
    invoicedUndelivered: {
      items: num(ft.kalem) ?? 0,
      amount: num(ft.tutar_try),
      noRate: num(ft.kur_yok) ?? 0,
      noData: ft.veri_yok === true,
      cash: { items: num(ftp.kalem) ?? 0, amount: num(ftp.tutar_try) },
      other: { items: num(ftd.kalem) ?? 0, amount: num(ftd.tutar_try) },
      rule: str(ft.kural),
    },
    locks: arr(o.kilitli).map((r) => {
      const kd = kapsamDisiTuru(o.kapsam_disi)
      return { key: str(r.key) ?? '', column: str(r.sutun) ?? '', reason: str(r.neden) ?? '', kapsamDisi: kd !== null && r.tur === kd ? kd : null }
    }),
    months: num(obj(obj(o.basis)?.donem)?.ay),
  }
}

export function buildNakitSentence(n: Nakit): SentencePart[] {
  const parts: SentencePart[] = []
  if (n.cash.groupCash !== null) {
    parts.push('Peşin ödeme payı ', { text: fmtPct(n.cash.groupCash) ?? '', mono: true, title: 'Peşin pay · dayanak', detail: n.cash.rule ?? '' })
  }
  if (n.fx.fxShare !== null) {
    parts.push(parts.length ? ', döviz payı ' : 'Döviz payı ', {
      text: fmtPct(n.fx.fxShare) ?? '',
      mono: true,
      title: 'Döviz payı · dayanak',
      detail: `TL karşılığı kalemin kendi kuruyla.${n.fx.noRate ? ` Kur yok ${fmtInt(n.fx.noRate)} kalem paya girmedi.` : ''}`,
    })
  }
  if (n.term.impact !== null && n.term.impact > 0 && n.term.differing) {
    parts.push(parts.length ? '. ' : '', 'Aynı tedarikçiye firmalar farklı vadeyle ödüyor: en uzun vadeye çekmek ≈ ', {
      text: fmtAmount(n.term.impact, 'TL') ?? '',
      mono: true,
      title: 'İşletme sermayesi etkisi · dayanak',
      detail: n.term.rule ?? '',
    }, ' işletme sermayesi açar')
  }
  if (parts.length) parts.push('.')
  return parts
}

// ── Ekran ────────────────────────────────────────────────────────────────────

export function MaliIslerPage() {
  const { apiQuery } = useFilters()
  const q = useApiGet('/api/analiz/nakit', { query: apiQuery })
  const compQ = useApiGetWithBasis('/api/analytics/companies')
  const firmaRenk = useMemo(() => firmaRenkTablosu(compQ.data?.data), [compQ.data])
  const n = useMemo(() => (q.data !== undefined ? parseNakit(q.data) : null), [q.data])
  const tone = (ad: string | null): SeriesTone => (ad ? firmaRenk.get(ad) ?? 'diger' : 'diger')
  const vadeFirmalar = useMemo(() => {
    const s = new Set<string>()
    for (const r of n?.term.rows ?? []) for (const p of r.points) if (p.company) s.add(p.company)
    return [...s]
  }, [n])
  // Tur 77: nokta başına kırılım (DotStrip etiketi yalnız metin alır): tedarikçi satırının altında, firma adıyla; kapı kapalı → yok
  const vadeKirilimi = useMemo(
    () =>
      (n?.term.rows ?? []).flatMap((r, i) => {
        const satirlar = r.points.flatMap((p) => p.tesisKirilimi.map((k): Record<string, unknown> => ({ ...k, tesis: `${p.company ?? '—'} · ${tesisMetni(k.tesis) ?? ''}` })))
        return satirlar.length ? [{ key: `${r.supplier ?? i}`, supplier: r.supplier ?? '—', satirlar }] : []
      }),
    [n],
  )
  const vadeMax = Math.max(120, ...(n?.term.rows.flatMap((r) => r.points.map((p) => p.days)) ?? [0]))
  // Tur 19A1: pano — ekrandaki kart tabloları tek dosyada (her kart bir sayfa), ekrandaki süzgeçle
  const disaAktar = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: buildUrl('/api/export/mali-isler.xlsx', null, apiQuery) })
  // Tur 48-H (KAPI karar 4): Excel sayfa başlığında değil sayfanın ilk çatılı tablosunda (Döviz payı); dosya tüm kartları verir
  const excelE = useExcelEylemi(disaAktar, { sayi: 'Tüm tablolar tek dosyada', testId: 'mali-isler-excel' })
  const vadeTicks = Array.from({ length: Math.floor(vadeMax / 30) + 1 }, (_, i) => i * 30)

  return (
    <PageFrame density="pano" className="page dui-listpage dui-listpage--pano dui-pano" eylemler={<ActionBar eylemler={{ excel: excelE }} label="Mali İşler eylemleri" />}>
      <DecisionHeader
        title="Nakit ve vade"
        parts={n ? buildNakitSentence(n) : []}
        rule={`Mali İşler’in genişletilmesi · ödeme tarihi verisi yok · ${donemMetni(n?.months ?? null)} · tutarlar KDV hariç, kur çevrimli TL`}
        status={
          q.isPending ? (
            <Skeleton layout="cumle" label="Karar cümlesi yükleniyor" />
          ) : q.isError ? (
            <NoticeCard kind="hata" title="Nakit ve vade alınamadı">
              {errorText(q.error)} — ekranda eski sayı bırakılmaz.
            </NoticeCard>
          ) : undefined
        }
      >
      </DecisionHeader>
      {q.isPending ? (
        <Skeleton layout="kart" adet={1} label="Nakit grafikleri yükleniyor" />
      ) : n ? (
        <>
          <PanoSatir>
            <Card title="Peşin ve kartla ödeme payı" sub="firmaya göre · kesikli çizgi: grup peşin payı">
              {n.cash.rows.length === 0 ? (
                <EmptyState kind="veri-yok" title="Bu seçimde harcama yok" />
              ) : (
                <>
                  {[...n.cash.rows, ...(n.cash.other ? [n.cash.other] : [])].map((r, i) => (
                    <HBar
                      key={r.company ?? `diger-${i}`}
                      label={<span title={r.company ?? undefined}>{r.company ?? `Diğer ${fmtInt(r.firms)} firma`}</span>}
                      value={r.cash}
                      max={100}
                      marks={n.cash.groupCash !== null ? [n.cash.groupCash] : undefined}
                      valueText={`${fmtPct(r.cash) ?? '—'} · kart ${fmtPct(r.card) ?? '—'}`}
                      title={`${r.company ?? 'Diğer'}: ${fmtAmount(r.spend, 'TL') ?? '—'}`}
                      note={r.tesisKirilimi.length ? <TesisKirilimHucresi satirlar={r.tesisKirilimi} deger={(k) => `${fmtPct(num(k.pesin_pct)) ?? 'veri yok'} · kart ${fmtPct(num(k.kart_pct)) ?? 'veri yok'} · ${fmtAmount(num(k.harcama_try), 'TL') ?? 'veri yok'}`} /> : undefined}
                    />
                  ))}
                  <span className="dui-card__sub">
                    Peşin · grup {fmtPct(n.cash.groupCash) ?? '—'} · kredi kartı · grup {fmtPct(n.cash.groupCard) ?? '—'}. Peşin: vade “PEŞİN/NAKİT”; kart: ödeme şeklinde “KART” geçen.
                    {n.cash.noRate ? ` Kur yok ${fmtInt(n.cash.noRate)} kalem hariç.` : ''}
                  </span>
                </>
              )}
            </Card>
            <Card title="Vade dağılımı" sub="aynı tedarikçi, farklı firmalar · nokta: firma · gün">
              {n.term.rows.length === 0 ? (
                <NoticeCard kind="veri-yok" title="Karşılaştırılacak vade yok">
                  Bu seçimde en az iki firmanın okunur vadeyle aldığı tedarikçi yok.
                </NoticeCard>
              ) : (
                <>
                  <DotStrip
                    label="Tedarikçiye göre firma vadeleri"
                    max={vadeMax}
                    ticks={vadeTicks}
                    formatTick={(v) => fmtInt(v) ?? ''}
                    rows={n.term.rows.map((r, i) => ({
                      key: `${r.supplier ?? i}`,
                      label: r.supplier ?? '—',
                      points: r.points.map((p, j) => ({ key: `${p.company ?? j}`, value: p.days, tone: tone(p.company), title: `${p.company ?? '—'}: ${fmtOne(p.days)} gün` })),
                    }))}
                  />
                  <SeriesLegend label="Firmalar" items={vadeFirmalar.map((ad) => ({ key: ad, label: ad, tone: tone(ad) }))} />
                  {vadeKirilimi.length > 0 && (
                    <ul className="dui-serilegend" aria-label="Tedarikçiye göre tesis kırılımı" data-testid="vade-tesis-kirilimi">
                      {vadeKirilimi.map((r) => (
                        <li key={r.key}>
                          <span>{r.supplier}</span>
                          <TesisKirilimHucresi satirlar={r.satirlar} deger={(k) => `${fmtOne(num(k.gun)) ?? 'veri yok'} gün · ${fmtInt(num(k.siparis)) ?? 'veri yok'} sipariş`} />
                        </li>
                      ))}
                    </ul>
                  )}
                  <span className="dui-card__sub">
                    Her tedarikçide kısa vadeler grubun en uzun vadesine çekilse işletme sermayesi etkisi ≈ {fmtAmount(n.term.impact, 'TL') ?? '—'}
                    {n.term.extraDays !== null ? ` (ortalama ${fmtOne(n.term.extraDays)} gün daha geç ödeme)` : ''}; {fmtInt(n.term.differing)} / {fmtInt(n.term.suppliers)} ortak tedarikçide vade farklı. Varsayım: vadeler sipariş kaydındaki koşul; gerçek ödeme tarihi yok.{kurYokNotu(n.term.noRate)}
                  </span>
                </>
              )}
            </Card>
          </PanoSatir>
          <PanoSatir>
            <Card title="Döviz payı" sub={`döviz payı ${fmtPct(n.fx.fxShare) ?? '—'} · her para birimi kendi tutarıyla`}>
              {n.fx.rows.length === 0 ? (
                <EmptyState kind="veri-yok" title="Bu seçimde harcama yok" />
              ) : (
                <>
                  <StackBar
                    label="Para birimi payları"
                    formatShare={(v) => fmtPct(v) ?? ''}
                    segments={n.fx.rows.filter((r) => r.share !== null).map((r, i) => ({ key: r.currency, label: pbAdi(r.currency), value: r.share ?? 0, tone: seriesByRank(i), title: `${pbAdi(r.currency)}: ${fmtPct(r.share)}` }))}
                  />
                  <FiltreliDataTable tablo="mali-doviz" label="Döviz payı" rows={n.fx.rows} rowKey={(r) => r.currency} columns={DOVIZ_SUTUNLARI} turler={{ try: 'para' }} kurYok={{ try: (r) => r.amountTry === null }} />
                  <span className="dui-card__sub">TL karşılıkları sipariş günü kuruyla, yalnız pay hesabı için. Tutarlar toplanmaz.</span>
                </>
              )}
            </Card>
            <Card title="Teslim alındı, fatura gelmedi · yaşlandırma" sub="açık tutar · teslimden bu yana gün" right={<span className="dui-num">{fmtAmount(n.aging.total, 'TL') ?? '—'}</span>}>
              {n.aging.noData ? (
                <NoticeCard kind="veri-yok" title="Bu seçimde sipariş kalemi yok" />
              ) : n.aging.items === 0 ? (
                <NoticeCard kind="gercek-sifir" title="Faturası gelmemiş kalem yok" />
              ) : n.aging.total === null ? (
                <NoticeCard kind="veri-yok" title={n.aging.noRate ? kurYokBaslik(n.aging.noRate) : `Tutar yok — ${fmtInt(n.aging.items)} kalem hesaplanamadı`}>
                  Faturası gelmemiş {fmtInt(n.aging.items)} kalem var; tutarı TL’ye çevrilemedi.
                </NoticeCard>
              ) : (
                <>
                  <BarTrend
                    label="Faturası gelmemiş tutar yaşa göre"
                    highlightLast={false}
                    formatValue={(v) => fmtOne(v / 1e6) ?? ''}
                    bars={n.aging.buckets.map((b) => ({ key: b.label, label: b.label, value: b.amount, title: `${b.label} gün: ${fmtInt(b.items)} kalem · ${fmtAmount(b.amount, 'TL') ?? 'veri yok'}` }))}
                  />
                  <span className="dui-card__sub">
                    Mn TL · 30 günü aşan: {fmtAmount(n.aging.over30, 'TL') ?? '—'}
                    {n.aging.buckets.filter((b) => b.items === 0).map((b) => ` · ${b.label} gerçek sıfır`).join('')}
                    {n.aging.noDate && n.aging.noDate.items > 0 ? ` · stok tarihi olmayan ${fmtInt(n.aging.noDate.items)} kalem (${fmtAmount(n.aging.noDate.amount, 'TL') ?? '—'}) kovalara girmedi` : ''}. Yaş veri tarihine göre.{kurYokNotu(n.aging.noRate)}
                  </span>
                </>
              )}
            </Card>
          </PanoSatir>
          <PanoSatir>
            <Card title="Faturalandı, teslim yok" sub={`${fmtInt(n.invoicedUndelivered.items)} kalem`} right={<span className="dui-num">{fmtAmount(n.invoicedUndelivered.amount, 'TL') ?? '—'}</span>}>
              {n.invoicedUndelivered.noData ? (
                <NoticeCard kind="veri-yok" title="Bu seçimde sipariş kalemi yok" />
              ) : n.invoicedUndelivered.items === 0 ? (
                <NoticeCard kind="gercek-sifir" title="Faturası gelip teslim alınmayan kalem yok" />
              ) : n.invoicedUndelivered.amount === null ? (
                <NoticeCard kind="veri-yok" title={n.invoicedUndelivered.noRate ? kurYokBaslik(n.invoicedUndelivered.noRate) : `Tutar yok — ${fmtInt(n.invoicedUndelivered.items)} kalem hesaplanamadı`}>
                  Faturalı, teslim alınmamış {fmtInt(n.invoicedUndelivered.items)} kalem var; tutarı TL’ye çevrilemedi.
                </NoticeCard>
              ) : (
                <>
                  <HBar label={`Peşin · ${fmtInt(n.invoicedUndelivered.cash.items)} kalem`} value={n.invoicedUndelivered.cash.amount} max={Math.max(n.invoicedUndelivered.cash.amount ?? 0, n.invoicedUndelivered.other.amount ?? 0, 1)} valueText={fmtAmount(n.invoicedUndelivered.cash.amount)} />
                  <HBar label={`Vadeli / bilinmeyen · ${fmtInt(n.invoicedUndelivered.other.items)} kalem`} value={n.invoicedUndelivered.other.amount} max={Math.max(n.invoicedUndelivered.cash.amount ?? 0, n.invoicedUndelivered.other.amount ?? 0, 1)} valueText={fmtAmount(n.invoicedUndelivered.other.amount)} />
                  <span className="dui-card__sub">
                    {n.invoicedUndelivered.rule}
                    {kurYokNotu(n.invoicedUndelivered.noRate)}
                  </span>
                </>
              )}
            </Card>
            {n.locks.length > 0 && (
              <div className="dui-stack">
                {n.locks.map((l) =>
                  l.kapsamDisi ? (
                    <ApiKapsamDisi key={l.key} tur={l.kapsamDisi} />
                  ) : (
                    <KatalogKilidi key={l.key} sutun={NAKIT_KILIT_SUTUNU[l.key]} need={`${l.column} sütunu`}>
                      {l.reason}
                    </KatalogKilidi>
                  ),
                )}
              </div>
            )}
          </PanoSatir>
        </>
      ) : null}
      {/* Mesaj 14 N3: firma göstergeleri (faturası gelmemiş · fatura–sipariş farkı · mükerrer fatura) */}
      <FirmaGostergeleri bolum="nakit" />
    </PageFrame>
  )
}
