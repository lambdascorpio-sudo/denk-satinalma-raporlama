import { useMemo, useState } from 'react'
import { buildUrl } from '../api/client'
import { useApiGet, useApiGetWithBasis } from '../api/query'
import { errorText } from '../components/ErrorBox'
import { useDisaAktar } from '../components/indirme'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useFilters } from '../shell/filters'
import { firmaRenkTablosu } from '../shell/firmaRenk'
import {
  Card,
  DecisionHeader,
  HBar,
  NoticeCard,
  SeriesLegend,
  Skeleton,
  StackBar,
  ToneLegend,
  fmtAmount,
  fmtInt,
  fmtPct,
  type SentencePart,
  type SeriesTone,
  PanoSatir,
  ActionBar,
  Button,
  PageFrame,
  MQ_PHONE,
  useMedia,
} from '../ui'
import { donemMetni, kurYokNotu } from './FiyatPage'
import { ApiKapsamDisi, kapsamDisiTuru, type KapsamDisiTur } from './mobil/FirmaYetkisi'
import { TesisKirilimHucresi, tesisKirilimOku } from './satinalma/tabloFiltreBag'
import { arr, num, obj, str } from './satinalma/kapsam'
import { FIRMA_ILK, TumunuGoster, useIlkN } from './satinalma/firmaGostergeleri'

// ── Veri (GET /api/analiz/portfoy) ───────────────────────────────────────────

/** Segment adları — tek tanım sunucuda (metrikler.tedarikci_segmentleri; Tedarikçiler "Stratejik" sekmesiyle aynı sayı). */
export const SEGMENT_ADI: Record<string, string> = { strategic: 'Stratejik', important: 'Önemli', transactional: 'İşlemsel', routine: 'Rutin' }

export interface Portfoy {
  suppliers: number | null
  companies: number | null
  segments: { key: string; suppliers: number | null; spend: number | null; share: number | null; singleSource: number | null }[]
  segmentRule: string | null
  singleSourceNote: string | null
  noRate: number
  hhi: { rows: { id: number | null; name: string | null; hhi: number | null; suppliers: number | null; spend: number | null; dense: boolean }[]; threshold: number | null; uncategorized: number | null; noRate: number }
  /** kapsamDisi: sütun kuralı teklifleri gizliyor — liste null, "teklif yok" DEĞİL (Tur 5 entegre Y1) */
  win: { rows: { id: number | null; name: string | null; requests: number | null; won: number | null; rate: number | null; above: boolean }[]; suppliers: number | null; neverWon: number | null; minRequests: number | null; threshold: number | null; kapsamDisi: KapsamDisiTur | null }
  rise: { rows: { id: number | null; name: string | null; monthly: number | null; products: number | null }[]; suppliers: number | null; groupMedian: number | null; minDays: number | null }
  tail: { headSuppliers: number | null; headShare: number | null; tailSuppliers: number | null; tailShare: number | null; tailSpend: number | null; singleOrder: number | null; avgOrder: number | null }
  shared: { suppliers: number | null; rows: { id: number | null; name: string | null; firms: { name: string | null; spend: number | null }[]; tesisKirilimi: Record<string, unknown>[] }[] }
  months: number | null
}

export function parsePortfoy(raw: unknown): Portfoy | null {
  const o = obj(raw)
  if (!o) return null
  const oz = obj(o.ozet) ?? {}
  const sg = obj(o.segmentler) ?? {}
  const h = obj(o.hhi) ?? {}
  const k = obj(o.kazanim) ?? {}
  const a = obj(o.artis) ?? {}
  const t = obj(o.kuyruk) ?? {}
  const ot = obj(o.ortak) ?? {}
  const d = obj(obj(o.basis)?.donem) ?? {}
  return {
    suppliers: num(oz.tedarikci),
    companies: num(oz.firma),
    segments: arr(sg.satirlar).map((r) => ({ key: str(r.segment) ?? '—', suppliers: num(r.tedarikci), spend: num(r.harcama_try), share: num(r.pay_pct), singleSource: num(r.tek_kaynakli) })),
    segmentRule: str(sg.kural),
    singleSourceNote: str(sg.tek_kaynak_notu),
    noRate: num(sg.kur_yok) ?? 0,
    hhi: {
      rows: arr(h.satirlar).map((r) => ({ id: num(r.grup_id), name: str(r.grup), hhi: num(r.hhi), suppliers: num(r.tedarikci), spend: num(r.harcama_try), dense: r.yogun === true })),
      threshold: num(h.esik),
      uncategorized: num(h.kategorisiz_kalem),
      noRate: num(h.kur_yok) ?? 0,
    },
    win: {
      rows: arr(k.satirlar).map((r) => ({ id: num(r.supplier_id), name: str(r.supplier), requests: num(r.talep), won: num(r.kazanilan), rate: num(r.oran_pct), above: r.esik_ustu === true })),
      suppliers: num(k.tedarikci),
      neverWon: num(k.hic_kazanamayan),
      minRequests: num(k.min_talep),
      threshold: num(k.esik_pct),
      kapsamDisi: kapsamDisiTuru(k.kapsam_disi),
    },
    rise: {
      rows: arr(a.satirlar).map((r) => ({ id: num(r.supplier_id), name: str(r.supplier), monthly: num(r.aylik_pct), products: num(r.urun) })),
      suppliers: num(a.tedarikci),
      groupMedian: num(a.grup_medyan_pct),
      minDays: num(a.min_ara_gun),
    },
    tail: {
      headSuppliers: num(t.bas_tedarikci),
      headShare: num(t.bas_pay_pct),
      tailSuppliers: num(t.kuyruk_tedarikci),
      tailShare: num(t.kuyruk_pay_pct),
      tailSpend: num(t.kuyruk_harcama_try),
      singleOrder: num(t.tek_siparisli),
      avgOrder: num(t.ortalama_siparis_try),
    },
    shared: {
      suppliers: num(ot.tedarikci),
      rows: arr(ot.satirlar).map((r) => ({ id: num(r.supplier_id), name: str(r.supplier), firms: arr(r.firmalar).map((f) => ({ name: str(f.company), spend: num(f.harcama_try) })), tesisKirilimi: tesisKirilimOku(r.tesis_kirilimi) })),
    },
    months: num(d.ay),
  }
}

/** Karar cümlesi: stratejik segmentin payı, eşik üstü en büyük yoğun grup, kuyruk. Parçası olmayan cümle kurulmaz. */
export function buildPortfoySentence(p: Portfoy): SentencePart[] {
  const parts: SentencePart[] = []
  const st = p.segments.find((q) => q.key === 'strategic')
  if (st && st.share !== null && st.suppliers) {
    parts.push(`${fmtInt(st.suppliers)} stratejik tedarikçi harcamanın `, { text: fmtPct(st.share) ?? '', mono: true, title: 'Stratejik segment · dayanak', detail: `${p.segmentRule ?? ''}${kurYokNotu(p.noRate)}` }, ' payını alıyor')
  }
  const yogun = p.hhi.rows.find((r) => r.dense)
  if (yogun && yogun.hhi !== null) {
    parts.push(parts.length ? '; ' : '', `“${yogun.name ?? '—'}” grubu yoğun (HHI `, {
      text: fmtInt(yogun.hhi) ?? '',
      mono: true,
      tone: 'uyari',
      title: 'Yoğunlaşma · dayanak',
      detail: `${fmtInt(yogun.suppliers)} tedarikçi; eşik (Ayarlar) ${fmtInt(p.hhi.threshold)}.`,
    }, ')')
  }
  if (p.tail.tailSuppliers && p.tail.tailShare !== null) {
    parts.push(parts.length ? '. ' : '', `Kuyruktaki ${fmtInt(p.tail.tailSuppliers)} tedarikçinin payı yalnız `, {
      text: fmtPct(p.tail.tailShare) ?? '',
      mono: true,
      title: 'Kuyruk harcama · dayanak',
      detail: `İşlemsel ve rutin segmentteki tedarikçiler (segment kuralı).${kurYokNotu(p.noRate)}`,
    })
  }
  if (parts.length) parts.push('.')
  return parts
}

// ── Ekran ────────────────────────────────────────────────────────────────────

export function PortfoyPage() {
  const { apiQuery } = useFilters()
  const q = useApiGet('/api/analiz/portfoy', { query: apiQuery })
  const compQ = useApiGetWithBasis('/api/analytics/companies')
  const firmaRenk = useMemo(() => firmaRenkTablosu(compQ.data?.data), [compQ.data])
  const p = useMemo(() => (q.data !== undefined ? parsePortfoy(q.data) : null), [q.data])
  // Tur 60-E (telefonda sayfa ~3.800 px): telefonda her liste kartı ilk FIRMA_ILK satırla açılır, kalan sessiz kesilmez —
  // "Tümünü göster (N)". Masaüstü/tablette sunucunun verdiği liste tam çizilir (HHI kendi ilk-12 kuralıyla).
  const telefon = useMedia(MQ_PHONE)
  const winN = useIlkN(p?.win.rows ?? [], FIRMA_ILK, telefon)
  const riseN = useIlkN(p?.rise.rows ?? [], FIRMA_ILK, telefon)
  const sharedN = useIlkN(p?.shared.rows ?? [], FIRMA_ILK, telefon)
  // Tur 19A2: pano — ekrandaki her kart tablosu ayrı sayfa (ana: Segmentler), ekrandaki süzgeçle
  const disaAktar = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: buildUrl('/api/export/portfoy.xlsx', null, apiQuery) })
  const excelE = useExcelEylemi(disaAktar, { sayi: 'Tüm tablolar tek dosyada', testId: 'portfoy-excel' })
  const tone = (ad: string | null): SeriesTone => (ad ? firmaRenk.get(ad) ?? 'diger' : 'diger')
  const ortakFirmalar = useMemo(() => {
    const ads = new Set<string>()
    for (const r of p?.shared.rows ?? []) for (const f of r.firms) if (f.name) ads.add(f.name)
    return [...ads]
  }, [p])

  return (
    <PageFrame density="pano" className="page dui-listpage dui-listpage--pano dui-pano" eylemler={<ActionBar eylemler={{ excel: excelE }} label="Portföy eylemleri" />}>
      <DecisionHeader
        title="Tedarikçi portföyü"
        parts={p ? buildPortfoySentence(p) : []}
        rule={p ? `${fmtInt(p.suppliers)} tedarikçi · ${fmtInt(p.companies)} firma · ${donemMetni(p.months)} · tutarlar kur çevrimli TL` : undefined}
        status={
          q.isPending ? (
            <Skeleton layout="cumle" label="Karar cümlesi yükleniyor" />
          ) : q.isError ? (
            <NoticeCard kind="hata" title="Portföy analizi alınamadı">
              {errorText(q.error)} — ekranda eski sayı bırakılmaz.
            </NoticeCard>
          ) : undefined
        }
      />
      {q.isPending ? (
        <Skeleton layout="kart" adet={1} label="Portföy grafikleri yükleniyor" />
      ) : p ? (
        <>
          {/* Tur 70-B (karar: "kartlar yan yanaydı, bozuldu"): eski eşler boyca uyuşmuyordu (Segmentler 330 ↔ HHI 490,
              Kazanım 640 ↔ Fiyat artış 400, Kuyruk 150 ↔ Ortak tedarikçi 535 px) → denge kuralı üç satırı da alt alta yığıyordu.
              Boyu yakın olanlar eşlendi; kısa Kuyruk, Ortak tedarikçinin üstünde aynı sütunda; HHI kendi tam genişlik satırında. */}
          <PanoSatir>
            <Card title="Segmentler" sub="harcama payı ve tedarikçi sayısı">
              {p.segments.map((k) => (
                <HBar
                  key={k.key}
                  label={SEGMENT_ADI[k.key] ?? k.key}
                  value={k.share}
                  max={100}
                  valueText={fmtPct(k.share)}
                  note={`${fmtInt(k.suppliers)} tedarikçi · ${fmtAmount(k.spend, 'TL') ?? '—'}${k.singleSource ? ` · ${fmtInt(k.singleSource)} tek kaynaklı` : ''}`}
                />
              ))}
              <span className="dui-card__sub">
                Segment: {p.segmentRule}. Tedarikçiler › Stratejik sekmesiyle aynı tanım.{p.singleSourceNote ? ` ${p.singleSourceNote}.` : ''}
                {kurYokNotu(p.noRate)}
              </span>
            </Card>
            <Card title="Fiyat artış hızı" sub={`aynı ürün, ${fmtInt(p.rise.minDays)}+ gün arayla · aylık medyan · grup ${fmtPct(p.rise.groupMedian, { signed: true }) ?? '—'}`}>
              {p.rise.rows.length === 0 ? (
                <NoticeCard kind="veri-yok" title="Hesaplanamadı">
                  Aynı ürün aynı tedarikçiden {fmtInt(p.rise.minDays)}+ gün arayla iki kez alınmadı.
                </NoticeCard>
              ) : (
                <>
                  {riseN.gorunen.map((r) => (
                    <HBar
                      key={r.id ?? r.name}
                      label={<span title={r.name ?? undefined}>{r.name ?? '—'}</span>}
                      value={Math.max(0, r.monthly ?? 0)}
                      max={Math.max(...p.rise.rows.map((x) => Math.abs(x.monthly ?? 0)), 1)}
                      tone={(r.monthly ?? 0) > (p.rise.groupMedian ?? 0) ? 'uyari' : 'notr'}
                      valueText={`${fmtPct(r.monthly, { signed: true }) ?? '—'}/ay`}
                      note={`${fmtInt(r.products)} ürün`}
                    />
                  ))}
                  {riseN.fazla && <TumunuGoster toplam={p.rise.rows.length} ilk={FIRMA_ILK} tum={riseN.tum} onClick={riseN.degistir} birim="tedarikçiyi" testId="portfoy-fiyat-tumu" />}
                  <span className="dui-card__sub">Hesaplanabilen {fmtInt(p.rise.suppliers)} tedarikçi · diğerlerinde aynı ürün iki kez alınmadı. Yıllığa çevrilmez.</span>
                </>
              )}
            </Card>
          </PanoSatir>
          <PanoSatir>
            <Card title="Kazanım oranı" sub={`≥ ${fmtInt(p.win.minRequests)} talebe teklif verenler (Ayarlar)`}>
              {p.win.kapsamDisi ? (
                <ApiKapsamDisi tur={p.win.kapsamDisi} />
              ) : p.win.rows.length === 0 ? (
                <NoticeCard kind="veri-yok" title="Yeterli teklif yok">
                  En az {fmtInt(p.win.minRequests)} talebe teklif veren tedarikçi yok.
                </NoticeCard>
              ) : (
                <>
                  <ToneLegend
                    label="Kazanım eşiği"
                    items={[
                      { key: 'ust', label: `kazanım ≥ ${fmtPct(p.win.threshold)}`, tone: 'iyi' },
                      { key: 'alt', label: `kazanım < ${fmtPct(p.win.threshold)}`, tone: 'uyari' },
                    ]}
                  />
                  {winN.gorunen.map((r) => (
                    <HBar
                      key={r.id ?? r.name}
                      label={<span title={r.name ?? undefined}>{r.name ?? '—'}</span>}
                      value={r.rate}
                      max={100}
                      marks={p.win.threshold !== null ? [p.win.threshold] : undefined}
                      tone={r.above ? 'iyi' : 'uyari'}
                      valueText={fmtPct(r.rate)}
                      note={`${fmtInt(r.won)} / ${fmtInt(r.requests)} talep`}
                    />
                  ))}
                  {winN.fazla && <TumunuGoster toplam={p.win.rows.length} ilk={FIRMA_ILK} tum={winN.tum} onClick={winN.degistir} birim="tedarikçiyi" testId="portfoy-kazanim-tumu" />}
                  <span className="dui-card__sub">
                    Talep sayısına göre ilk {fmtInt(p.win.rows.length)} / {fmtInt(p.win.suppliers)} tedarikçi; {fmtInt(p.win.neverWon)} tanesi hiç kazanamadı.
                  </span>
                </>
              )}
            </Card>
            <div className="dui-stack">
              <Card title="Kuyruk harcama" sub="çok sayıda küçük tedarikçi">
                {p.tail.headShare === null ? (
                  <NoticeCard kind="veri-yok" title="Harcama yok" />
                ) : (
                  <>
                    <StackBar
                      label="Baş ve kuyruk payı"
                      segments={[
                        { key: 'bas', label: `ilk ${fmtInt(p.tail.headSuppliers)} tedarikçi · ${fmtPct(p.tail.headShare)}`, value: p.tail.headShare, tone: 0, title: 'baş' },
                        { key: 'kuyruk', label: `${fmtInt(p.tail.tailSuppliers)} tedarikçi · ${fmtPct(p.tail.tailShare)} · ${fmtAmount(p.tail.tailSpend) ?? '—'}`, value: p.tail.tailShare ?? 0, tone: 'diger', title: 'kuyruk' },
                      ]}
                    />
                    <span className="dui-card__sub">
                      Kuyrukta {fmtInt(p.tail.singleOrder)} tedarikçiden {donemMetni(p.months)} tek sipariş verildi; ortalama sipariş {fmtAmount(p.tail.avgOrder, 'TL') ?? '—'}. Baş: stratejik + önemli segment.
                      {kurYokNotu(p.noRate)}
                    </span>
                  </>
                )}
              </Card>
              <Card title="Firmalar arası ortak tedarikçi" sub={`≥ 2 firmaya satan · ${fmtInt(p.shared.suppliers)} tedarikçi`}>
                {p.shared.rows.length === 0 ? (
                  <NoticeCard kind="veri-yok" title="Ortak tedarikçi yok">
                    Bu seçimde birden çok firmaya satan tedarikçi yok.
                  </NoticeCard>
                ) : (
                  <>
                    <SeriesLegend label="Firmalar" items={ortakFirmalar.map((ad) => ({ key: ad, label: ad, tone: tone(ad) }))} />
                    {sharedN.gorunen.map((r) => (
                      <div key={r.id ?? r.name} className="dui-stack">
                        <span className="dui-truncate" title={r.name ?? undefined}>
                          {r.name ?? '—'}
                        </span>
                        {r.tesisKirilimi.length > 0 && <TesisKirilimHucresi satirlar={r.tesisKirilimi} deger={(k) => fmtAmount(num(k.harcama_try), 'TL') ?? 'veri yok'} />}
                        <StackBar
                          legend={false}
                          label={`${r.name ?? '—'} firma dağılımı`}
                          segments={r.firms.map((f, i) => ({ key: `${f.name ?? i}`, label: f.name ?? '—', value: f.spend ?? 0, tone: tone(f.name), title: `${f.name ?? '—'}: ${fmtAmount(f.spend, 'TL') ?? 'veri yok'}` }))}
                        />
                      </div>
                    ))}
                    {sharedN.fazla && <TumunuGoster toplam={p.shared.rows.length} ilk={FIRMA_ILK} tum={sharedN.tum} onClick={sharedN.degistir} birim="tedarikçiyi" testId="portfoy-ortak-tumu" />}
                    <span className="dui-card__sub">Ortak tedarikçilerde firmalar farklı fiyat ve vadeyle alıyor: toplu pazarlık için bkz. Fiyat › kardeş firma farkı.</span>
                  </>
                )}
              </Card>
            </div>
          </PanoSatir>
          <Card title="Yoğunlaşma (HHI)" sub={`kategori grubuna göre · 0–10.000 · ${fmtInt(p.hhi.threshold)} üstü yoğun (eşik: Ayarlar)`}>
            {p.hhi.rows.length === 0 ? (
              <NoticeCard kind="veri-yok" title="Kategori grubu yok">
                Kalemlerin ürün kategorisi yok; yoğunlaşma hesaplanmaz.
              </NoticeCard>
            ) : (
              <>
                <HhiListesi rows={p.hhi.rows} threshold={p.hhi.threshold} ilk={telefon ? FIRMA_ILK : HHI_ILK} />
                <span className="dui-card__sub">
                  Harcamaya göre sıralı; çubuk uzunluğu = HHI.{p.hhi.uncategorized ? ` Kategorisi olmayan ${fmtInt(p.hhi.uncategorized)} kalem hariç.` : ''}
                  {kurYokNotu(p.hhi.noRate)}
                </span>
              </>
            )}
          </Card>
        </>
      ) : null}
    </PageFrame>
  )
}

/** Tur 59 (karar: "analizler sayfası sonsuza kadar uzuyor"): HHI listesi ilk HHI_ILK grupla açılır (harcamaya göre sıralı);
 *  kalanı sessiz kesilmez — "Tümünü göster (N)" ile açılır. Tur 60-E: telefonda ilk FIRMA_ILK (`ilk`). */
export const HHI_ILK = 12
function HhiListesi({ rows, threshold, ilk = HHI_ILK }: { rows: Portfoy['hhi']['rows']; threshold: number | null; ilk?: number }) {
  const [tum, setTum] = useState(false)
  const gorunen = tum ? rows : rows.slice(0, ilk)
  return (
    <>
      {gorunen.map((r) => (
        <HBar
          key={r.id ?? r.name}
          label={r.name ?? '—'}
          value={r.hhi}
          max={10000}
          marks={threshold !== null ? [threshold] : undefined}
          tone={r.dense ? 'uyari' : 'notr'}
          valueText={fmtInt(r.hhi)}
          title={`${r.name ?? '—'}: ${fmtInt(r.suppliers)} tedarikçi · ${fmtAmount(r.spend, 'TL') ?? '—'}`}
        />
      ))}
      {rows.length > ilk && (
        <Button variant="ghost" icon={tum ? 'chevron-up' : 'chevron-down'} onClick={() => setTum(!tum)} data-testid="hhi-tumu">
          {tum ? `İlk ${fmtInt(ilk)} grubu göster` : `Tümünü göster (${fmtInt(rows.length)})`}
        </Button>
      )}
    </>
  )
}
