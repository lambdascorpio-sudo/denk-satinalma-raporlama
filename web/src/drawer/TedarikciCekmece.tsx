import { useMemo, useRef, useState, type ReactNode } from 'react'
import { FiltreliTablo, useIstemciTabloFiltresi, type IstemciFiltreSutunu } from '../ui/TabloFiltre'
import { useInfiniteQuery } from '@tanstack/react-query'
import { apiGet } from '../api/client'
import { useNavigate } from 'react-router'
import { useApiGet } from '../api/query'
import { cekmeceListeAdresi, kapsamli, kapsamParametresi, useCekmeceKapsami } from './cekmeceYoneticisi'
import { errorCode, errorText } from '../components/ErrorBox'
import { parseKpis } from '../pages/ozet/veri'
import { useUcAcik } from '../auth/yetki'
import {
  BarTrend,
  Button,
  Card,
  DataTable,
  EmptyState,
  ErrorState,
  HBar,
  LineChart,
  LinkButton,
  LockedPanel,
  Metric,
  NoData,
  NoticeCard,
  Pagination,
  Segmented,
  Skeleton,
  fmtAmount,
  fmtDate,
  fmtAnlamli,
  fmtInt,
  fmtOne,
  fmtPct,
  fmtSayi,
  type Column,
  type LineSeries,
} from '../ui'
import type { DrawerRef } from './drawerState'
import { IcgoruBolumu, OzetVurgulari, TEDARIKCI_VURGU, useOzetVurgulari, type IcgoruAction } from './Icgoru'
import { VeriYetkisiKapsamDisi, useFirmaVeriYokMetni, useKapsamDisi } from '../pages/mobil/FirmaYetkisi'
import { arr, bool, num, obj, str, type Obj } from '../pages/satinalma/kapsam'
import { tesisKirilimKolonu, tesisKirilimiVar } from '../pages/satinalma/tabloFiltreBag'
import { hamEkli } from '../pages/satinalma/hamEk'
import { bakiyeNotu, grade, monthlySeries, parseScorecards, parseSupplierDetail, urunMiktarMetni, urunSatiri, type Scorecard, type SupplierDetail } from '../pages/satinalma/veri'

const AY = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara']

const ayAdi = (m: string) => `${AY[Number(m.slice(5, 7)) - 1] ?? m.slice(5, 7)} ${m.slice(0, 4)}`

/**
 * Aylık harcama grafiğinin GERÇEK kapsamı: pencere (son N ay) içinde veri dönemine (kpis basis tarih aralığı) düşen ay
 * sayısı ve ilk/son ay. Başlık "12 ay" demez, veri 7 aysa 7 ay der (T12B). Dönem bilinmiyorsa null.
 */
export function harcamaKapsami(aylar: string[], range: { min: string | null; max: string | null }) {
  const lo = range.min?.slice(0, 7) ?? null
  const hi = range.max?.slice(0, 7) ?? null
  if (lo === null || hi === null) return null
  const ic = aylar.filter((m) => m >= lo && m <= hi)
  return { pencere: aylar.length, ay: ic.length, ilk: ic[0] ?? null, son: ic[ic.length - 1] ?? null }
}

/** Kart başlığı + erişilebilir etiket: kapsam veriden (sabit "12 ay" yazılmaz). */
export function harcamaBasligi(k: ReturnType<typeof harcamaKapsami>): { title: string; label: string } {
  if (!k) return { title: 'Aylık harcama', label: 'Aylık harcama' }
  if (k.ay === 0 || !k.ilk || !k.son) return { title: `Aylık harcama · son ${k.pencere} ayda veri yok`, label: `Son ${k.pencere} ayda veri yok` }
  const donem = k.ilk === k.son ? ayAdi(k.ilk) : `${ayAdi(k.ilk)} – ${ayAdi(k.son)}`
  const title = k.ay === k.pencere ? `${k.ay} ay harcama` : `Aylık harcama · ${k.ay} ay veri`
  return { title: `${title} (${donem})`, label: `${k.ay} ay aylık harcama, ${donem}` }
}

/** Karne satırları. Sayfada tüm dönem; çekmecede çekmecenin kapsamı (Tur 22-D — Provider dışında kapsam yok). */
export function useScorecards() {
  // Tur 32-C: tüm tedarikçilerin karne LİSTESİ yalnız Tedarikçiler / Analizler ekranına bağlı; profilde kapalıysa istek
  // yapılmaz — çekmece tedarikçinin kendi karnesine (3 boyut) düşer, hız/eğilim "veri yok".
  const acik = useUcAcik('/api/analytics/supplier-scorecard')
  const q = useApiGet('/api/analytics/supplier-scorecard', kapsamParametresi(useCekmeceKapsami()), { enabled: acik })
  return { q, map: acik && q.data ? parseScorecards(q.data) : null, acik }
}

export function GradeText({ sc }: { sc: Scorecard | null | undefined }) {
  const g = grade(sc?.total ?? null)
  if (!sc) return <span title="Karne yok: 2'den az sipariş">—</span>
  if (g === null) return <span title="Karne kısmi: 3'ten az boyutta veri var; toplam puan hesaplanmaz">kısmi</span>
  return <span title={`Karne ${sc.total}/100`}>{g}</span>
}

type OnOpen = (r: DrawerRef) => void

export function SupplierBody({ id, tab, onOpen }: { id: number; tab: string; onOpen: OnOpen }) {
  const navigate = useNavigate()
  if (tab === 'icgoru') {
    const onAction = (a: IcgoruAction) => {
      if (a.ekran === 'teklifler') navigate({ pathname: '/teklifler' })
      else if (!(a.ekran === 'tedarikci' && a.id === id)) onOpen({ kind: a.ekran, id: a.id })
    }
    return <IcgoruBolumu tur="tedarikci" id={id} onAction={onAction} />
  }
  if (tab === 'teklifler') return <TedarikciTeklifSekmesi id={id} onOpen={onOpen} />
  return <SupplierDetailBody id={id} tab={tab} onOpen={onOpen} />
}

function SupplierDetailBody({ id, tab, onOpen }: { id: number; tab: string; onOpen: OnOpen }) {
  const dq = useApiGet('/api/suppliers/{supplier_id}', kapsamli({ path: { supplier_id: id } }, useCekmeceKapsami()))
  if (dq.isPending) return <Skeleton layout="kart" label="Tedarikçi yükleniyor" />
  if (dq.isError)
    return (
      <ErrorState title="Tedarikçi alınamadı" message={errorText(dq.error)} code={errorCode(dq.error)} onRetry={() => void dq.refetch()} />
    )
  const s = parseSupplierDetail(dq.data)
  if (!s) return <EmptyState kind="veri-yok" title="Tedarikçi kaydı okunamadı" />
  if (tab === 'urunler') return <Urunler s={s} onOpen={onOpen} />
  if (tab === 'firmalar') return <Firmalar s={s} onOpen={onOpen} />
  return <Ozet s={s} onOpen={onOpen} />
}

/** Tur 47 G: süre ortalamasının alt satırı — onayı olmayıp sipariş tarihi kullanılan kalem varsa sayılır (sessiz değil). */
export function onayYokNotu(n: number | null | undefined): string {
  return n ? `ortalama · ${fmtInt(n)} kalemde onay yok, sipariş tarihi` : 'ortalama'
}

function Ozet({ s, onOpen }: { s: SupplierDetail; onOpen: OnOpen }) {
  const navigate = useNavigate()
  const { q: scQ, map } = useScorecards()
  const ck = useCekmeceKapsami()
  const own = useApiGet('/api/suppliers/{supplier_id}/scorecard', kapsamli({ path: { supplier_id: s.id } }, ck))
  // Tur 32-C: veri dönemi KPI ucundan (Özet / Analizler ekranına bağlı). Profilde kapalıysa istenmez; dönem bilinmez →
  // ay değerleri olduğu gibi, alım olmayan ay "veri yok" (0 yazılmaz), başlık "Aylık harcama".
  const kpiAcik = useUcAcik('/api/analytics/kpis')
  const kq = useApiGet('/api/analytics/kpis', kapsamParametresi(ck), { enabled: kpiAcik })
  const range = !kpiAcik ? { dateMin: null, dateMax: null } : kq.data ? parseKpis(kq.data).basis : null
  const sc = map?.get(s.id) ?? null
  const ownScores = (own.data as { scores?: Record<string, unknown> | null } | undefined)?.scores ?? null
  const n = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : null)
  // 5 boyut: tüm dönem karne satırı varsa oradan; yoksa tedarikçinin kendi karnesi (3 boyut) — hız/eğilim "veri yok".
  const dims = sc
    ? { otif: sc.otif, invoice: sc.invoice, price: sc.price, speed: sc.speed, trend: sc.trend }
    : { otif: n(ownScores?.delivery), invoice: n(ownScores?.invoice), price: n(ownScores?.price_stability), speed: null, trend: null }
  const totalSpend = s.companies.reduce<number | null>((a, c) => (c.total === null ? a : (a ?? 0) + c.total), null)
  const orders = s.companies.reduce<number | null>((a, c) => (c.orders === null ? a : (a ?? 0) + c.orders), null)
  const series = range ? monthlySeries(s.monthly, { min: range.dateMin, max: range.dateMax }) : null
  const kapsam = series && range ? harcamaKapsami(series.map((m) => m.month), { min: range.dateMin, max: range.dateMax }) : null
  const hb = harcamaBasligi(kapsam)
  const topCo = Math.max(1, ...s.companies.map((c) => c.total ?? 0))
  const tone = (v: number | null) => (v === null ? 'notr' : v >= 80 ? 'iyi' : v >= 60 ? 'notr' : 'uyari')
  // kritik durum tonları içgörü yanıtından (aynı sorgu); burada yeniden hesaplanmaz (Tur 6 K6)
  const vz = useOzetVurgulari('tedarikci', s.id, TEDARIKCI_VURGU)
  return (
    <>
      <div className="dui-grid-3">
        <Metric label="Harcama" value={fmtAmount(s.totalSpend ?? totalSpend)} sub="tüm dönem · TL kur çevrimli" />
        <Metric label="Tam teslim" value={dims.otif === null ? null : fmtPct(dims.otif)} sub="termine bakmaz" />
        <Metric label="Karne" value={sc?.total != null ? `${grade(sc.total)} ${sc.total}/100` : null} sub={sc ? (sc.total === null ? 'kısmi: 3’ten az boyutta veri var' : 'A 85+ · B 70–84 · C 40–69 · D 0–39') : 'karne yok (2’den az sipariş)'} />
        <Metric label="Sipariş" value={fmtInt(orders)} />
        {/* Tur 47 G: başlangıç onay, yoksa sipariş tarihi (karne/Özet ile aynı) — yedek kullanılan kalem sayılır */}
        <Metric label="Onay → stok" value={s.leadStock === null ? null : `${fmtOne(s.leadStock)} gün`} sub={onayYokNotu(s.leadOnayYok?.stok)} />
        <Metric label="Onay → fatura" value={s.leadInvoice === null ? null : `${fmtOne(s.leadInvoice)} gün`} sub={onayYokNotu(s.leadOnayYok?.fatura)} />
        {s.bakiye && (
          // T12D: yalnız cari satırı olan tedarikçide; boş satır toplama girmez → kısmi toplam "tam" görünmez
          <Metric label="Cari bakiye" value={fmtAmount(s.bakiye.tl)} sub={bakiyeNotu(s.bakiye) ?? 'TL · tüm cari satırları'} />
        )}
      </div>
      <OzetVurgulari {...vz} />
      <Card title="Karne · 5 boyut" sub="kesikli çizgiler 60 ve 80 · tüm dönem" gap="tight">
        {scQ.isPending && own.isPending ? (
          <Skeleton layout="satirlar" satir={3} label="Karne yükleniyor" />
        ) : (
          <div className="dui-stack" data-testid="karne-boyutlar">
            <HBar label="Teslimat" value={dims.otif} max={100} marks={[60, 80]} valueText={fmtInt(dims.otif)} tone={tone(dims.otif)} note={sc?.reasons.otif_pct ?? 'OTIF: teslim durumu bilinen kalemlerde tam teslim oranı'} />
            <HBar label="Faturalama" value={dims.invoice} max={100} marks={[60, 80]} valueText={fmtInt(dims.invoice)} tone={tone(dims.invoice)} note={sc?.reasons.invoice_pct} />
            <HBar label="Fiyat istikrarı" value={dims.price} max={100} marks={[60, 80]} valueText={fmtInt(dims.price)} tone={tone(dims.price)} note={sc?.reasons.price_stability ?? 'aynı ürün + para birimi + ölçü biriminde fiyat değişimi'} />
            <HBar label="Teslim hızı" value={dims.speed} max={100} marks={[60, 80]} valueText={fmtInt(dims.speed)} tone={tone(dims.speed)} note={sc?.avgLeadDays != null ? `ort. ${fmtOne(sc.avgLeadDays)} gün` : sc?.reasons.speed_score ?? 'teslim süresi yok'} />
            <HBar label="Aktivite trendi" value={dims.trend} max={100} marks={[60, 80]} valueText={fmtInt(dims.trend)} tone={tone(dims.trend)} note={sc?.reasons.trend_score ?? 'son 6 ay OTIF, önceki döneme göre'} />
          </div>
        )}
      </Card>
      <Card
        title={hb.title}
        sub={kapsam && kapsam.ay < kapsam.pencere ? `son ${kapsam.pencere} ay gösteriliyor · TL kur çevrimli · taralı: veri dönemi dışı` : 'TL kur çevrimli · taralı: veri dönemi dışı'}
        gap="tight"
      >
        {series ? (
          <BarTrend
            label={hb.label}
            bars={series.map((m) => ({
              key: m.month,
              label: AY[Number(m.month.slice(5, 7)) - 1] ?? m.month,
              value: m.value,
              title: `${m.month}: ${m.value === null ? 'veri yok' : fmtAmount(m.value)}`,
            }))}
            formatValue={(v) => fmtAmount(v) ?? ''}
            height={120}
          />
        ) : kq.isError ? (
          <ErrorState title="Veri dönemi alınamadı" message={errorText(kq.error)} code={errorCode(kq.error)} />
        ) : (
          <Skeleton layout="satirlar" satir={3} label="Harcama yükleniyor" />
        )}
      </Card>
      <Card title={`Hizmet verdiği firmalar · ${s.companies.length}`} gap="tight">
        {s.companies.length === 0 ? (
          <NoData>firma yok</NoData>
        ) : (
          <div className="dui-stack">
            {s.companies.map((c, i) => (
              <HBar
                key={c.id ?? i}
                label={
                  c.id !== null ? (
                    <LinkButton onClick={() => onOpen({ kind: 'firma', id: c.id as number })} title="Firma çekmecesini aç">
                      {c.name ?? `Firma #${c.id}`}
                    </LinkButton>
                  ) : (
                    <span title={c.name ?? undefined}>{c.name ?? '—'}</span>
                  )
                }
                value={c.total}
                max={topCo}
                valueText={fmtAmount(c.total)}
              />
            ))}
          </div>
        )}
      </Card>
      <TedarikciZenginlik id={s.id} onOpen={onOpen} />
      <span>
        <Button icon="layers" onClick={() => navigate({ pathname: '/siparisler', search: cekmeceListeAdresi(ck, { tedarikci: s.id }) })}>
          {orders !== null ? `${fmtInt(orders)} siparişi aç` : 'Siparişlerini aç'}
        </Button>
      </span>
    </>
  )
}

type UrunSatiri = SupplierDetail['topProducts'][number]
const URUN_ILK = 10
const KARDES_ILK = 8
const URUN_SAYFA = 50

/**
 * Tur 35-D — sayfalı çekmece listesi (sessiz kesme yok): ilk sayfa `ilk` satır, sonra `sayfa`'lık dilimler;
 * `toplam` sunucunun GERÇEK toplamı. Kalan, tablo sona kaydırılınca (ya da "Sonraki N … yükle") yüklenir.
 */
export function useSayfaliCekmeceListesi<T>(
  anahtar: readonly unknown[],
  getir: (limit: number, offset: number, signal: AbortSignal) => Promise<{ rows: T[]; total: number | null }>,
  ilk: number,
  sayfa: number,
) {
  const q = useInfiniteQuery({
    queryKey: ['cekmece-sayfali', ...anahtar],
    initialPageParam: 0,
    queryFn: ({ pageParam, signal }) => getir(pageParam === 0 ? ilk : sayfa, pageParam, signal),
    getNextPageParam: (last, pages) => {
      const yuklu = pages.reduce((n, p) => n + p.rows.length, 0)
      return last.total !== null && yuklu < last.total && last.rows.length > 0 ? yuklu : undefined
    },
  })
  const rows = useMemo(() => q.data?.pages.flatMap((p) => p.rows) ?? [], [q.data])
  const total = q.data?.pages[q.data.pages.length - 1]?.total ?? null
  // DENETIM-35D: aynı anda TEK sonraki-sayfa isteği. Hızlı kaydırma aynı tikte çok olay üretir; render kapanışındaki
  // isFetchingNextPage bayattır → uçuştaki isteği ref ile kilitle (react-query'ye de iptal-yenile yaptırma).
  const ucusta = useRef(false)
  const dahasi = () => {
    if (ucusta.current || !q.hasNextPage || q.isFetchingNextPage) return
    ucusta.current = true
    void q.fetchNextPage({ cancelRefetch: false }).finally(() => {
      ucusta.current = false
    })
  }
  // Mesaj 30 karar 11: tablo filtresi listenin TAMAMINDA çalışır → kalan sayfalar sırayla yüklenir (tek döngü).
  const tumuUcusta = useRef(false)
  const tumu = () => {
    if (tumuUcusta.current || !q.hasNextPage) return
    tumuUcusta.current = true
    void (async () => {
      let r = await q.fetchNextPage({ cancelRefetch: false })
      while (r.hasNextPage && !r.isError) r = await r.fetchNextPage({ cancelRefetch: false })
    })().finally(() => {
      tumuUcusta.current = false
    })
  }
  return { q, rows, total, dahasi, tumu }
}

const URUN_COLS: Column<UrunSatiri>[] = [
  { key: 'urun', header: 'Ürün', cell: (p) => <span className="dui-truncate" title={p.name ?? undefined}>{p.name ?? '—'}</span>, width: 'minmax(160px, 2fr)', phoneSlot: 'title' },
  { key: 'kalem', header: 'Kalem', tur: 'sayi', cell: (p) => fmtInt(p.count) ?? <NoData />, phoneSlot: 'meta' },
  // Tur 41 B: miktar + birim (farklı birim toplanmaz → boş, nedeni ipucunda)
  { key: 'miktar', header: 'Miktar', tur: 'sayi', cell: (p) => urunMiktarMetni(p) ?? <span title={p.quantityReason ?? undefined}><NoData /></span> },
  { key: 'tutar', header: 'Harcama', tur: 'tutar', cell: (p) => fmtAmount(p.total) ?? <NoData />, phoneSlot: 'value' },
]

/** Tablo filtresi (Mesaj 30 karar 11): sütun başlıklarıyla aynı; süzme listenin TAMAMINDA (önce kalan sayfalar). */
const URUN_FILTRE: IstemciFiltreSutunu<UrunSatiri>[] = [
  { anahtar: 'urun', ad: 'Ürün', tur: 'metin', deger: (p) => p.name },
  { anahtar: 'kalem', ad: 'Kalem', tur: 'sayi', deger: (p) => p.count },
  { anahtar: 'miktar', ad: 'Miktar', tur: 'sayi', deger: (p) => p.quantity },
  { anahtar: 'tutar', ad: 'Harcama', tur: 'para', deger: (p) => p.total },
]

function Urunler({ s, onOpen }: { s: SupplierDetail; onOpen: OnOpen }) {
  const ck = useCekmeceKapsami()
  const params = kapsamli({ path: { supplier_id: s.id } }, ck)
  const l = useSayfaliCekmeceListesi<UrunSatiri>(
    ['tedarikci-urunler', s.id, ck?.yil ?? null, ck?.firma ?? null],
    async (limit, offset, signal) => {
      const o = obj(await apiGet('/api/suppliers/{supplier_id}/urunler', { ...params, query: { ...(params as { query?: object }).query, limit, offset } }, signal))
      return { rows: arr(o?.data).map(urunSatiri), total: num(o?.total) }
    },
    URUN_ILK,
    URUN_SAYFA,
  )
  const tf = useIstemciTabloFiltresi({
    tablo: 'tedarikci-urunler',
    rows: l.rows,
    sutunlar: URUN_FILTRE,
    tamYuklu: !l.q.hasNextPage,
    tumunuYukle: l.tumu,
    toplamSatir: l.total ?? s.topProductsTotal,
    toplamSutunu: 'tutar',
  })
  if (s.topProducts.length === 0) return <EmptyState kind="veri-yok" title="Bu tedarikçiden ürün kaydı yok" />
  if (l.q.isPending) return <Skeleton layout="tablo" label="Ürünler yükleniyor" />
  if (l.q.isError)
    return (
      <ErrorState title="Ürünler alınamadı" message={errorText(l.q.error)} code={errorCode(l.q.error)} onRetry={() => void l.q.refetch()} />
    )
  const toplam = l.total ?? s.topProductsTotal
  return (
    <>
      <p className="dui-sentence__rule" data-testid="urun-sayac">
        En çok harcanan ürünler · {fmtInt(l.rows.length)} / {toplam === null ? '—' : fmtInt(toplam)} · TL kur çevrimli · satır → ürün çekmecesi
        {l.q.hasNextPage ? ' · kalanı kaydırınca yüklenir' : ''}
      </p>
      <div className="dui-tf-kucuk">
        <FiltreliTablo {...tf.denetim}>
          {(h) => (
            <DataTable
              rows={tf.filtreler.length ? tf.suzulmus : l.rows}
              columns={tf.gorunen.flatMap((k) => URUN_COLS.filter((c) => c.key === k))}
              rowKey={(p) => String(p.id ?? `bos-${p.name ?? ''}`)}
              label="Tedarikçinin ürünleri"
              minWidth={420}
              onOpen={(p) => {
                if (p.id !== null) onOpen({ kind: 'urun', id: p.id })
              }}
              onNearEnd={tf.filtreler.length ? undefined : l.dahasi}
              headerExtra={h.basEki}
              headerClass={h.basSinifi}
            />
          )}
        </FiltreliTablo>
      </div>
      {l.q.hasNextPage && !tf.filtreler.length && (
        <span>
          <Button onClick={l.dahasi} disabled={l.q.isFetchingNextPage}>
            {`Sonraki ${fmtInt(Math.min(URUN_SAYFA, (toplam ?? 0) - l.rows.length))} ürünü yükle`}
          </Button>
        </span>
      )}
    </>
  )
}

type CoSatir = SupplierDetail['companies'][number]
/** Tur 77: firma satırının tesis kovası; sipariş sayısı tesisler arasında toplanmaz (karışık sipariş her tesisinde sayılır). */
export const firmaTesisDegeri = (k: Record<string, unknown>): string =>
  `${fmtAmount(num(k.total_spend), 'TL') ?? '—'} · ${fmtInt(num(k.order_count)) ?? '—'} sipariş`

const CO_COLS: Column<CoSatir>[] = [
  { key: 'firma', header: 'Firma', cell: (c) => <span className="dui-truncate" title={c.name ?? undefined}>{c.name ?? '—'}</span>, sortValue: (c) => c.name, width: 'minmax(160px, 2fr)', phoneSlot: 'title' },
  { key: 'siparis', header: 'Sipariş', tur: 'sayi', cell: (c) => fmtInt(c.orders) ?? <NoData />, sortValue: (c) => c.orders, phoneSlot: 'meta' },
  { key: 'tutar', header: 'Harcama', tur: 'tutar', cell: (c) => fmtAmount(c.total) ?? <NoData />, sortValue: (c) => c.total, phoneSlot: 'value' },
  { key: 'otif', header: 'Tam teslim', tur: 'sayi', cell: (c) => fmtPct(c.otif) ?? <NoData />, sortValue: (c) => c.otif, phoneSlot: 'badge' },
]

/** Tur 77: kırılım `company_breakdown[].tesis_kirilimi`; kapı kapalıyken sunucu [] döner, sütun çizilmez. */
export function firmalarSutunlari(rows: readonly CoSatir[]): Column<CoSatir>[] {
  if (!tesisKirilimiVar(rows, (c) => c.tesisKirilimi)) return CO_COLS
  const tesis = tesisKirilimKolonu<CoSatir, Record<string, unknown>>((c) => c.tesisKirilimi, firmaTesisDegeri)
  return [CO_COLS[0]!, tesis, ...CO_COLS.slice(1)]
}

function Firmalar({ s, onOpen }: { s: SupplierDetail; onOpen: OnOpen }) {
  if (s.companies.length === 0) return <EmptyState kind="veri-yok" title="Firma kırılımı yok" />
  const kolonlar = firmalarSutunlari(s.companies)
  return (
    <>
      <p className="dui-sentence__rule">Satır → firma çekmecesi.</p>
      <DataTable
        rows={s.companies}
        columns={kolonlar}
        rowKey={(c) => String(c.id ?? c.name)}
        label="Firmalar"
        minWidth={kolonlar.length > CO_COLS.length ? 530 : 420}
        initialSort={{ key: 'tutar', dir: 'desc' }}
        onOpen={(c) => {
          if (c.id !== null) onOpen({ kind: 'firma', id: c.id })
        }}
      />
    </>
  )
}

// ═══ Tur 7 t7b — Teklifler sekmesi (M3) · fiyat endeksi (M4) · zenginlik blokları (M5) ═══════════════════════
// Hesap SUNUCUDA (quotes._sonuc, analiz_ekranlari.sepet_endeksi / tedarikci_zenginlik); burada yalnız okunur ve çizilir.
// Pano yalan söylemez: null fark/sıra "—", hesaplanmayan blok sayı çizmez, kapsam dışı "yok" demez.

export type TeklifSonuc = 'kazandi' | 'elendi' | 'bolundu' | 'baglanamadi' | 'belirsiz'
export const TEKLIF_SONUCLARI: readonly { key: TeklifSonuc; label: string }[] = [
  { key: 'kazandi', label: 'Kazandı' },
  { key: 'elendi', label: 'Elendi' },
  { key: 'bolundu', label: 'Bölündü' },
  { key: 'baglanamadi', label: 'Siparişe bağlanamadı' },
  { key: 'belirsiz', label: 'Belirsiz' },
]
const sonucKod = (v: unknown): TeklifSonuc | null => TEKLIF_SONUCLARI.find((s) => s.key === v)?.key ?? null

export interface TeklifSatiri {
  key: string
  tarih: string | null
  urun: string | null
  urunKod: string | null
  /** Tur 35-D: satır → ürün çekmecesi (kimlik yoksa satır açılmaz) */
  urunId: number | null
  fiyat: number | null
  para: string | null
  /** Tur 41 B: bu tedarikçinin teklif miktarı + birimi (farklı miktarlı birden çok satırda null + neden) */
  miktar: number | null
  birim: string | null
  miktarNeden: string | null
  kazananFiyat: number | null
  kazananPara: string | null
  /** Tur 91-C: TL karşılığıyla çevrilen teklifin orijinali + kur notu (aynı para biriminde sunucu null döner) */
  buHam: number | null
  buHamPb: string | null
  buKurNotu: string | null
  kazananHam: number | null
  kazananHamPb: string | null
  kazananKurNotu: string | null
  farkPct: number | null
  farkNeden: string | null
  rakip: number | null
  sira: number | null
  sonuc: TeklifSonuc | null
  sonucAdi: string | null
  sonucMetni: string | null
  elenmeNedeni: string | null
}
export interface TedarikciTeklifleri {
  total: number | null
  satirlar: TeklifSatiri[]
  sayac: Partial<Record<TeklifSonuc | 'tumu', number | null>> | null
  kazandi: number | null
  payda: number | null
  oranPct: number | null
  bilinmeyen: number | null
  kimlik: { kismi: boolean; vknVar: boolean | null; fiyatlaKazanilan: number | null; belirsiz: number | null; kilitSutun: string | null } | null
  kapsamDisi: boolean
  oranKurali: string | null
}

export function parseTedarikciTeklifleri(raw: unknown): TedarikciTeklifleri | null {
  const o = obj(raw)
  if (!o) return null
  const sy = obj(o.sayac)
  const kz = obj(obj(o.ozet)?.kazanim)
  const km = obj(o.kimlik)
  const sayac: TedarikciTeklifleri['sayac'] = sy ? { tumu: num(sy.tumu) } : null
  if (sayac && sy) for (const t of TEKLIF_SONUCLARI) sayac[t.key] = num(sy[t.key])
  return {
    total: num(o.total),
    satirlar: arr(o.data).map((r, i) => ({
      key: r.key === undefined || r.key === null ? `satir-${i}` : String(r.key),
      tarih: str(r.tarih),
      urun: str(r.product_name),
      urunKod: str(r.product_code),
      urunId: num(r.product_id) !== null && (num(r.product_id) as number) > 0 ? num(r.product_id) : null,
      fiyat: num(r.fiyat),
      para: str(r.para_birimi),
      miktar: num(r.miktar),
      birim: str(r.birim),
      miktarNeden: str(r.miktar_neden),
      kazananFiyat: num(r.kazanan_fiyat),
      kazananPara: str(r.kazanan_para_birimi),
      buHam: num(r.bu_ham_fiyat),
      buHamPb: str(r.bu_ham_pb),
      buKurNotu: str(r.bu_kur_notu),
      kazananHam: num(r.kazanan_ham_fiyat),
      kazananHamPb: str(r.kazanan_ham_pb),
      kazananKurNotu: str(r.kazanan_kur_notu),
      farkPct: num(r.fark_pct),
      farkNeden: str(r.fark_neden),
      rakip: num(r.rakip),
      sira: num(r.sira),
      sonuc: sonucKod(r.sonuc),
      sonucAdi: str(r.sonuc_adi),
      sonucMetni: str(r.sonuc_neden_metni),
      elenmeNedeni: str(r.elenme_nedeni),
    })),
    sayac,
    kazandi: num(kz?.kazandi),
    payda: num(kz?.payda),
    oranPct: num(kz?.oran_pct),
    bilinmeyen: num(kz?.sonucu_bilinmeyen),
    kimlik: km
      ? {
          kismi: bool(km.kismi) === true,
          vknVar: bool(km.vkn_var),
          fiyatlaKazanilan: num(km.fiyatla_kazanilan),
          belirsiz: num(km.kimlik_belirsiz),
          kilitSutun: str(obj(km.kilit)?.sutun),
        }
      : null,
    kapsamDisi: o.kapsam_disi !== undefined && o.kapsam_disi !== null && o.kapsam_disi !== false,
    oranKurali: str(obj(o.basis)?.oran_kurali),
  }
}

const FARK_NEDENI: Record<string, string> = {
  kazanan_yok: 'kazanan teklif yok',
  gecerli_teklif_yok: 'geçerli teklif yok',
  para_birimi_farkli: 'farklı para birimi, kur bulunamadı',
  suphe_10x: '10× şüpheli fiyat',
}
const fiyatMetni = (v: number | null, para: string | null) => (v === null ? null : `${fmtAnlamli(v) ?? ''}${para ? ` ${para}` : ''}`)
const tire = (v: string | null, title?: string) => (v === null ? <span title={title}>—</span> : v)

const TEKLIF_COLS: Column<TeklifSatiri>[] = [
  { key: 'tarih', header: 'Tarih', tur: 'tarih', cell: (r) => tire(fmtDate(r.tarih)), sortValue: (r) => r.tarih, phoneSlot: 'meta' },
  { key: 'urun', header: 'Ürün', cell: (r) => <span className="dui-truncate" title={r.urunKod ?? r.urun ?? undefined}>{r.urun ?? r.urunKod ?? '—'}</span>, sortValue: (r) => r.urun, width: 'minmax(160px, 2fr)', phoneSlot: 'title' },
  { key: 'fiyat', header: 'Bu tedarikçi', tur: 'sayi', cell: (r) => (r.fiyat === null ? tire(null) : hamEkli(fiyatMetni(r.fiyat, r.para), r.buHam, r.buHamPb, r.buKurNotu)), sortValue: (r) => r.fiyat, phoneSlot: 'value' },
  {
    key: 'miktar',
    header: 'Miktar',
    cell: (r) => tire(r.miktar === null ? null : `${fmtSayi(r.miktar) ?? ''}${r.birim ? ` ${r.birim}` : ''}`, r.miktarNeden ?? undefined),
    sortValue: (r) => r.miktar,
    tur: 'sayi',
    width: '96px',
    mono: true,
  },
  { key: 'kazanan', header: 'Kazanan', tur: 'sayi', cell: (r) => (r.kazananFiyat === null ? tire(null) : hamEkli(fiyatMetni(r.kazananFiyat, r.kazananPara), r.kazananHam, r.kazananHamPb, r.kazananKurNotu)), sortValue: (r) => r.kazananFiyat },
  { key: 'fark', header: 'Fark %', tur: 'sayi', cell: (r) => tire(fmtPct(r.farkPct, { signed: true }), r.farkNeden ? FARK_NEDENI[r.farkNeden] ?? r.farkNeden : undefined), sortValue: (r) => r.farkPct },
  { key: 'rakip', header: 'Rakip', tur: 'sayi', cell: (r) => tire(fmtInt(r.rakip)), sortValue: (r) => r.rakip },
  { key: 'sira', header: 'Sıra', tur: 'sayi', cell: (r) => tire(fmtInt(r.sira), 'sıra hesaplanmadı (kur bulunamadı ya da 10× şüpheli)'), sortValue: (r) => r.sira },
  {
    key: 'sonuc',
    header: 'Sonuç',
    cell: (r) => (
      <span title={r.sonucMetni ?? undefined}>
        {r.sonucAdi ?? TEKLIF_SONUCLARI.find((t) => t.key === r.sonuc)?.label ?? '—'}
        {r.sonuc === 'elendi' && ` · neden: ${r.elenmeNedeni ?? 'bilinmiyor'}`}
      </span>
    ),
    sortValue: (r) => r.sonuc,
    width: 'minmax(150px, 1fr)',
    phoneSlot: 'badge',
  },
]

type SonucSecim = TeklifSonuc | 'tumu'
const SAYFA = 500

/** Teklifler sekmesi: kazanma oranı + sonucu bilinmeyen, sonuç süzgeci, grup tablosu; altında fiyat endeksi. */
export function TedarikciTeklifSekmesi({ id, onOpen }: { id: number; onOpen?: OnOpen }) {
  const [secim, setSecim] = useState<SonucSecim>('tumu')
  const kd = useKapsamDisi('teklif')
  const path = { supplier_id: id }
  const ck = useCekmeceKapsami()
  const base = useApiGet('/api/suppliers/{supplier_id}/teklifler', kapsamli({ path, query: { page_size: SAYFA } }, ck))
  const suzulu = useApiGet('/api/suppliers/{supplier_id}/teklifler', kapsamli({ path, query: { sonuc: secim, page_size: SAYFA } }, ck), { enabled: secim !== 'tumu' })
  if (base.isPending) return <Skeleton layout="tablo" label="Teklifler yükleniyor" />
  if (base.isError)
    return (
      <ErrorState title="Teklifler alınamadı" message={errorText(base.error)} code={errorCode(base.error)} onRetry={() => void base.refetch()} />
    )
  const d = parseTedarikciTeklifleri(base.data)
  if (!d) return <EmptyState kind="veri-yok" title="Teklif yanıtı okunamadı" />
  // Teklif kapsam dışı: bildirim yalnız teklif bölümünü kapatır; fiyat endeksi SİPARİŞ dayanaklı, görünür kalır (T8C)
  if (d.kapsamDisi)
    return (
      <>
        <VeriYetkisiKapsamDisi tur="teklif" alanlar={kd ?? []} />
        <TedarikciFiyatEndeksi id={id} />
      </>
    )
  const liste = secim === 'tumu' ? d : suzulu.data ? parseTedarikciTeklifleri(suzulu.data) : null
  const k = d.kimlik
  return (
    <>
      {d.sayac?.tumu === 0 ? (
        <EmptyState kind="veri-yok" title="Bu tedarikçiden teklif yok" />
      ) : (
        <>
          <div className="dui-grid-3" data-testid="teklif-ozet">
            <Metric
              label="Kazanma oranı"
              value={fmtPct(d.oranPct)}
              sub={d.oranPct === null ? 'sonucu belli grup yok' : `${fmtInt(d.kazandi) ?? '—'} / ${fmtInt(d.payda) ?? '—'} grup · Kazandı ÷ (Kazandı + Elendi + Bölündü)`}
            />
            <Metric label="Teklif grubu" value={fmtInt(d.sayac?.tumu)} sub="firma + talep no + ürün" />
            <Metric label="Sonucu bilinmeyen" value={d.bilinmeyen === null ? null : `${fmtInt(d.bilinmeyen)} grup`} sub="Belirsiz + Siparişe bağlanamadı · orana girmez" />
          </div>
          {k?.kismi && (
            <NoticeCard kind="kismi" title="Tedarikçi kimliği kısmi">
              {k.vknVar === false ? 'Bu tedarikçinin VKN’si yok; teklifler adla eşlendi. ' : ''}
              {k.fiyatlaKazanilan ? `${fmtInt(k.fiyatlaKazanilan)} kazanım fiyatla eşleşti (teklif kaydı ≠ sipariş kaydı). ` : ''}
              {k.belirsiz ? `${fmtInt(k.belirsiz)} grupta kimlik belirsiz. ` : ''}
              Kesin eşleşme için gereken: {k.kilitSutun ?? 'tekliflerde VKN + teklif no'}.
            </NoticeCard>
          )}
          <Segmented<SonucSecim>
            label="Sonuç süzgeci"
            value={secim}
            onChange={setSecim}
            options={[
              { value: 'tumu', label: `Tümü ${fmtInt(d.sayac?.tumu) ?? ''}`.trim() },
              ...TEKLIF_SONUCLARI.map((t) => ({ value: t.key, label: `${t.label} ${fmtInt(d.sayac?.[t.key]) ?? ''}`.trim() })),
            ]}
          />
          {secim !== 'tumu' && suzulu.isError ? (
            <ErrorState title="Teklifler alınamadı" message={errorText(suzulu.error)} code={errorCode(suzulu.error)} />
          ) : !liste ? (
            <Skeleton layout="tablo" label="Teklifler yükleniyor" />
          ) : liste.satirlar.length === 0 ? (
            <EmptyState kind="veri-yok" title="Bu sonuçta teklif yok" />
          ) : (
            <>
              <DataTable
                rows={liste.satirlar}
                columns={TEKLIF_COLS}
                rowKey={(r) => r.key}
                label="Teklif grupları"
                minWidth={760}
                onOpen={
                  onOpen
                    ? (r) => {
                        if (r.urunId !== null) onOpen({ kind: 'urun', id: r.urunId })
                      }
                    : undefined
                }
              />
              {liste.total !== null && liste.total > liste.satirlar.length && (
                <p className="dui-sentence__rule">
                  İlk {fmtInt(liste.satirlar.length)} grup gösteriliyor (toplam {fmtInt(liste.total)}).
                </p>
              )}
            </>
          )}
        </>
      )}
      <TedarikciFiyatEndeksi id={id} />
    </>
  )
}

// ── Teklif satırları (Tur 79-B) ─────────────────────────────────────────────────────────────────
export interface TeklifKalemi {
  id: number
  tarih: string | null
  urun: string | null
  urunKod: string | null
  urunId: number | null
  talepNo: string | null
  miktar: number | null
  birim: string | null
  fiyat: number | null
  para: string | null
  durum: 'kazandi' | 'kaybetti' | 'karar_yok'
  durumNeden: string | null
  farkPct: number | null
  secilen: string | null
  grupKey: string | null
  kapsamDisiEvrak: boolean
}
export function parseTeklifKalemleri(raw: unknown) {
  const o = obj(raw)
  if (!o) return null
  const oz = obj(o.ozet)
  const satirlar: TeklifKalemi[] = arr(o.data).map((r) => {
    const d = str(r.durum)
    return {
      id: num(r.id) ?? 0, tarih: str(r.tarih), urun: str(r.product_name), urunKod: str(r.product_code), urunId: num(r.product_id),
      talepNo: str(r.internal_req_no), miktar: num(r.miktar), birim: str(r.birim), fiyat: num(r.fiyat), para: str(r.para_birimi),
      durum: d === 'kazandi' || d === 'kaybetti' ? d : 'karar_yok', durumNeden: str(r.durum_neden), farkPct: num(r.fark_en_dusuk_pct),
      secilen: str(r.secilen_tedarikci), grupKey: str(r.grup_key), kapsamDisiEvrak: bool(r.kapsam_disi_evrak) === true,
    }
  })
  return {
    satirlar, total: num(o.total), kapsamDisi: o.kapsam_disi !== undefined && o.kapsam_disi !== null && o.kapsam_disi !== false,
    ozet: oz ? { toplam: num(oz.toplam), kazanilan: num(oz.kazanilan), kaybedilen: num(oz.kaybedilen), kararYok: num(oz.karar_yok) } : null,
  }
}
const TEKLIF_KALEM_COLS: Column<TeklifKalemi>[] = [
  { key: 'tarih', header: 'Tarih', tur: 'tarih', cell: (r) => tire(fmtDate(r.tarih)), phoneSlot: 'meta', compact: 'sub' },
  { key: 'urun', header: 'Ürün', cell: (r) => <span className="dui-truncate" title={r.urunKod ?? r.urun ?? undefined}>{r.urun ?? r.urunKod ?? '—'}</span>, text: (r) => r.urun ?? r.urunKod ?? '', width: 'minmax(160px, 2fr)', phoneSlot: 'title', compact: 'id' },
  { key: 'talep', header: 'Talep no', tur: 'kod', cell: (r) => tire(r.talepNo), compact: 'detail' },
  { key: 'miktar', header: 'Miktar', tur: 'sayi', cell: (r) => tire(r.miktar === null ? null : `${fmtSayi(r.miktar) ?? ''}${r.birim ? ` ${r.birim}` : ''}`), compact: 'detail' },
  { key: 'fiyat', header: 'Fiyat', tur: 'sayi', cell: (r) => tire(fiyatMetni(r.fiyat, r.para)), phoneSlot: 'value', compact: 'value' },
  {
    key: 'durum', header: 'Durum', tur: 'durum', width: 'minmax(110px, 1fr)', phoneSlot: 'badge', compact: 'status',
    cell: (r) => (
      <span title={r.durumNeden ?? undefined}>
        {r.durum === 'kazandi' ? 'Kazandı' : r.durum === 'kaybetti' ? 'Kaybetti' : 'Karar yok'}
        {r.kapsamDisiEvrak && ' · kapsam dışı evrak'}
      </span>
    ),
  },
  { key: 'fark', header: 'Düşüğe fark %', info: 'En düşüğe fark %', tur: 'sayi', cell: (r) => tire(fmtPct(r.farkPct, { signed: true })), compact: 'detail' },
  { key: 'secilen', header: 'Seçilen ted.', info: 'Seçilen tedarikçi', cell: (r) => tire(r.secilen), text: (r) => r.secilen ?? '', width: 'minmax(120px, 1.5fr)', phoneSlot: 'alt', compact: 'detail' },
]
const KALEM_SAYFA = 50

/** Tedarikçi çekmecesi › Teklifler: bu tedarikçinin TÜM teklif satırları (talep nosuz, kapsam dışı evrak dahil), tarih yeni→eski. */
export function TedarikciTeklifSatirlari({ id, onOpen }: { id: number; onOpen?: OnOpen }) {
  const [offset, setOffset] = useState(0)
  const navigate = useNavigate()
  const kd = useKapsamDisi('teklif')
  const ck = useCekmeceKapsami()
  const q = useApiGet('/api/suppliers/{supplier_id}/quotes', kapsamli({ path: { supplier_id: id }, query: { page: Math.floor(offset / KALEM_SAYFA) + 1, page_size: KALEM_SAYFA } }, ck), { enabled: kd === null })
  const kimlikQ = useApiGet('/api/suppliers/{supplier_id}/teklifler', kapsamli({ path: { supplier_id: id }, query: { page_size: 1 } }, ck), { enabled: kd === null })
  // Teklif kapsam dışı: bildirim yalnız teklif bölümünü kapatır; fiyat endeksi SİPARİŞ dayanaklı, görünür kalır (T8C)
  const kapsamDisiBolumu = (
    <>
      <VeriYetkisiKapsamDisi tur="teklif" alanlar={kd ?? []} />
      <TedarikciFiyatEndeksi id={id} />
    </>
  )
  if (kd !== null) return kapsamDisiBolumu
  if (q.isPending) return <Skeleton layout="tablo" label="Teklifler yükleniyor" />
  if (q.isError) return <ErrorState title="Teklifler alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
  const d = parseTeklifKalemleri(q.data)
  if (!d) return <EmptyState kind="veri-yok" title="Teklif yanıtı okunamadı" />
  if (d.kapsamDisi) return kapsamDisiBolumu
  const k = kimlikQ.data ? parseTedarikciTeklifleri(kimlikQ.data)?.kimlik : null
  if (d.total === 0) return <EmptyState kind="veri-yok" title="Bu tedarikçinin teklifi yok" />
  return (
    <>
      <div className="dui-grid-2" data-testid="teklif-satir-ozet">
        <Metric label="Toplam teklif" value={fmtInt(d.ozet?.toplam)} />
        <Metric label="Kazanılan" value={fmtInt(d.ozet?.kazanilan)} />
        <Metric label="Kaybedilen" value={fmtInt(d.ozet?.kaybedilen)} />
        <Metric label="Karar yok" value={fmtInt(d.ozet?.kararYok)} sub="talep nosuz, kapsam dışı, sipariş belirsiz · kaybetti sayılmaz" />
      </div>
      {k?.kismi && (
        <NoticeCard kind="kismi" title="Tedarikçi kimliği kısmi">
          {k.vknVar === false ? 'Bu tedarikçinin VKN’si yok; teklifler adla eşlendi. ' : ''}
          Kesin eşleşme için gereken: {k.kilitSutun ?? 'tekliflerde VKN + teklif no'}.
        </NoticeCard>
      )}
      <DataTable
        rows={d.satirlar}
        columns={TEKLIF_KALEM_COLS}
        rowKey={(r) => String(r.id)}
        label="Tedarikçinin teklifleri"
        fit
        minWidth={820}
        onOpen={(r) => {
          if (r.grupKey) navigate({ pathname: '/teklifler', search: `?grup=${encodeURIComponent(r.grupKey)}` })
          else if (r.urunId !== null) onOpen?.({ kind: 'urun', id: r.urunId })
        }}
      />
      {d.total !== null && d.total > KALEM_SAYFA && (
        <Pagination offset={offset} limit={KALEM_SAYFA} toplam={d.total} birim="teklif" sabitBoyut onDegis={(s) => setOffset(s.offset)} testId="teklif-satir-sayfa" />
      )}
    </>
  )
}

// ── Fiyat endeksi (M4) ──────────────────────────────────────────────────────────────────────────
interface EndeksSeri {
  durum: string | null
  degerler: (number | null)[]
  degisimPct: number | null
  hesaplananAy: number | null
  enCokCift: number | null
}
export interface FiyatEndeksi {
  etiketler: string[]
  tedarikci: EndeksSeri
  grup: EndeksSeri
  minCift: number | null
}
const endeksSeri = (v: unknown): EndeksSeri => {
  const o = obj(v)
  const dg = o?.degerler
  return {
    durum: str(o?.durum),
    degerler: Array.isArray(dg) ? dg.map(num) : [],
    degisimPct: num(o?.degisim_pct),
    hesaplananAy: num(o?.hesaplanan_ay),
    enCokCift: num(o?.en_cok_cift),
  }
}
export function parseFiyatEndeksi(raw: unknown): FiyatEndeksi | null {
  const o = obj(raw)
  if (!o) return null
  const et: unknown[] = Array.isArray(o.etiketler) ? o.etiketler : Array.isArray(o.aylar) ? o.aylar : []
  return {
    etiketler: et.map((x) => str(x) ?? ''),
    tedarikci: endeksSeri(o.tedarikci),
    grup: endeksSeri(o.grup),
    minCift: num(obj(o.basis)?.min_cift),
  }
}

export function TedarikciFiyatEndeksi({ id }: { id: number }) {
  const { kisitli, neden: kisitNedeni } = useFirmaVeriYokMetni()   // sütun kuralı ya da tesis kısıtı (Ş1 tek kaynağı)
  const q = useApiGet('/api/suppliers/{supplier_id}/fiyat-endeksi', kapsamli({ path: { supplier_id: id } }, useCekmeceKapsami()))
  const sub = 'ilk alım ayı = 100 · TL tutar ağırlıklı sepet · boş ay: yetersiz ürün çifti, köprülenmez'
  if (q.isPending) return <Skeleton layout="satirlar" satir={3} label="Fiyat endeksi yükleniyor" />
  if (q.isError) return <ErrorState title="Fiyat endeksi alınamadı" message={errorText(q.error)} code={errorCode(q.error)} />
  const e = parseFiyatEndeksi(q.data)
  if (!e) return <EmptyState kind="veri-yok" title="Fiyat endeksi yanıtı okunamadı" />
  const t = e.tedarikci
  let govde: ReactNode
  if (t.durum === 'hesaplandi') {
    const seriler: LineSeries[] = [{ key: 'tedarikci', label: 'Tedarikçi', tone: 0, values: t.degerler }]
    if (e.grup.durum === 'hesaplandi') seriler.push({ key: 'grup', label: 'Grup', tone: 1, values: e.grup.degerler })
    govde = (
      <>
        <LineChart labels={e.etiketler} series={seriler} baseline={100} formatValue={(v) => fmtOne(v) ?? ''} label="Tedarikçi ve grup fiyat endeksi" height={180} />
        <p className="dui-sentence__rule" data-testid="endeks-ozet">
          Tedarikçi {fmtPct(t.degisimPct, { signed: true }) ?? '—'} ({fmtInt(t.hesaplananAy) ?? '—'} ay hesaplandı)
          {e.grup.durum === 'hesaplandi' ? ` · aynı ürünlerde grup ${fmtPct(e.grup.degisimPct, { signed: true }) ?? '—'}` : ' · grup endeksi hesaplanamadı'}
        </p>
      </>
    )
  } else if (t.durum === 'yetersiz') {
    govde = (
      <p className="dui-sentence__rule" data-testid="endeks-yetersiz">
        Endeks çizilmedi: hiçbir ayda en az {fmtInt(e.minCift) ?? '3'} ürün çifti yok (en çok {fmtInt(t.enCokCift) ?? '—'}).
      </p>
    )
  } else {
    // Ş1: kural altında görünmeyen alım "bulunmadı" diye iddia edilmez (icgoru `_siparis_yok` ile aynı ilke)
    govde = (
      <NoData>
        {kisitli
          ? `veri yok — veri yetkinizde dönemde bu tedarikçiden fiyatlı alım yok (${kisitNedeni})`
          : 'veri yok — dönemde bu tedarikçiden fiyatlı alım bulunmadı'}
      </NoData>
    )
  }
  return (
    <Card title="Fiyat endeksi" sub={sub} gap="tight">
      {govde}
    </Card>
  )
}

// ── Zenginlik blokları (M5, Özet sekmesi) ──────────────────────────────────────────────────────────
const KILIT_ADI: Record<string, string> = { teklif: 'teklif dökümü', kategori: 'kategori sütunu', teklif_durumu: 'teklif durumu sütunu' }

/** Blok yalnız durum = hesaplandi iken sayı çizer; kilitli → LockedPanel, kapsam dışı → ibare, diğer → "veri yok". */
export function ZenginlikBlok({ title, b, children }: { title: string; b: Obj | null; children: (b: Obj) => ReactNode }) {
  const durum = str(b?.durum)
  if (b && durum === 'hesaplandi')
    return (
      <Card title={title} sub={str(b.kural) ?? undefined} gap="tight">
        <div data-state="hesaplandi">{children(b)}</div>
      </Card>
    )
  if (b && durum === 'kilitli') {
    const a = str(b.anahtar)
    return (
      <LockedPanel size="row" title={title} need={(a && KILIT_ADI[a]) ?? a ?? 'eksik sütun'}>
        {str(b.neden)}
      </LockedPanel>
    )
  }
  const neden = str(b?.neden)
  return (
    <Card title={title} gap="tight">
      <div data-state={durum ?? 'veri-yok'}>
        {durum === 'kapsam_disi' ? (
          <p className="dui-sentence__rule">Kapsam dışı: veri yetkiniz teklif kayıtlarını kapsamıyor.</p>
        ) : (
          <NoData>{neden ? `veri yok — ${neden}` : 'veri yok'}</NoData>
        )}
      </div>
    </Card>
  )
}

/** `cuzdanYok`: Tur 36-C — cüzdan payı tedarikçi › Ürünler "Ne alıyoruz"da (K5: aynı blok iki yerde durmaz). */
export function TedarikciZenginlik({ id, onOpen, cuzdanYok = false }: { id: number; onOpen?: OnOpen; cuzdanYok?: boolean }) {
  const [kardesTumu, setKardesTumu] = useState(false)
  const q = useApiGet('/api/suppliers/{supplier_id}/zenginlik', kapsamli({ path: { supplier_id: id } }, useCekmeceKapsami()))
  if (q.isPending) return <Skeleton layout="satirlar" satir={3} label="Teklif ve fiyat ayrıntıları yükleniyor" />
  if (q.isError) return <ErrorState title="Teklif ve fiyat ayrıntıları alınamadı" message={errorText(q.error)} code={errorCode(q.error)} />
  const o = obj(q.data)
  if (!o) return <EmptyState kind="veri-yok" title="Yanıt okunamadı" />
  return (
    <div className="dui-stack" data-testid="zenginlik">
      <ZenginlikBlok title="Elenme farkı" b={obj(o.elenme_farki)}>
        {(b) => {
          const kov = arr(b.kovalar)
          const top = Math.max(1, ...kov.map((k) => num(k.grup) ?? 0))
          return (
            <div className="dui-stack">
              <p className="dui-sentence__rule">
                Medyan {fmtPct(num(b.medyan_pct), { signed: true }) ?? '—'} · {fmtInt(num(b.hesaplanan)) ?? '—'} / {fmtInt(num(b.elenen_grup)) ?? '—'} elenen grupta hesaplandı · kazanandan ucuz{' '}
                {fmtInt(num(b.kazanandan_ucuz)) ?? '—'} grup · elenme nedeni bilinmiyor
              </p>
              {kov.map((k, i) => (
                <HBar key={str(k.aralik) ?? i} label={str(k.aralik) ?? '—'} value={num(k.grup)} max={top} valueText={fmtInt(num(k.grup))} />
              ))}
            </div>
          )
        }}
      </ZenginlikBlok>
      <ZenginlikBlok title="Teklif → sipariş fiyatı" b={obj(o.sadakat)}>
        {(b) => (
          <p className="dui-sentence__rule">
            {fmtInt(num(b.olculen)) ?? '—'} / {fmtInt(num(b.kazanilan_grup)) ?? '—'} kazanılan grup ölçüldü: teklif fiyatıyla {fmtInt(num(b.teklif_fiyatiyla)) ?? '—'} · teklifin üstünde{' '}
            {fmtInt(num(b.teklif_ustu)) ?? '—'} · altında {fmtInt(num(b.teklif_alti)) ?? '—'} · fiyatla eşleşen {fmtInt(num(obj(b.olculemeyen)?.fiyatla_eslesen)) ?? '—'} grup ölçülemez
          </p>
        )}
      </ZenginlikBlok>
      <ZenginlikBlok title="Kardeş firmaya farklı fiyat" b={obj(o.kardes)}>
        {(b) => {
          // Tur 35-D: sessiz kesme yok — ilk 8 + GERÇEK toplam; "Tümünü göster" kalanı aynı blokta açar
          const tum = arr(b.satirlar)
          const toplam = num(b.satir_toplam) ?? tum.length
          const rows = kardesTumu ? tum : tum.slice(0, KARDES_ILK)
          const top = Math.max(1, ...rows.map((r) => num(r.fark_pct) ?? 0))
          const firma = (fid: unknown, ad: string | null) => {
            const f = num(fid)
            return f !== null && f > 0 && onOpen ? (
              <LinkButton onClick={() => onOpen({ kind: 'firma', id: f })} title="Firma çekmecesini aç">
                {ad ?? `Firma #${f}`}
              </LinkButton>
            ) : (
              (ad ?? '—')
            )
          }
          return (
            <div className="dui-stack">
              <p className="dui-sentence__rule">
                {fmtInt(num(b.anahtar)) ?? '—'} üründe en az 2 firma · en ucuz firmaya çekilse etki {fmtAmount(num(b.etki_ucuza_try), 'TL') ?? '—'} · {fmtInt(rows.length)} /{' '}
                {fmtInt(toplam)} ürün
              </p>
              {rows.map((r, i) => {
                const pid = num(r.product_id)
                const ad = str(r.product_name)
                return (
                  <HBar
                    key={`${pid ?? ad ?? ''}-${str(r.currency) ?? ''}-${i}`}
                    label={
                      pid !== null && pid > 0 && onOpen ? (
                        <LinkButton onClick={() => onOpen({ kind: 'urun', id: pid })} title="Ürün çekmecesini aç">
                          {ad ?? `Ürün #${pid}`}
                        </LinkButton>
                      ) : (
                        <span className="dui-truncate" title={ad ?? undefined}>{ad ?? '—'}</span>
                      )
                    }
                    value={num(r.fark_pct)}
                    max={top}
                    valueText={fmtPct(num(r.fark_pct))}
                    note={
                      <>
                        {firma(r.pahali_firma_id, str(r.pahali_firma))} {'>'} {firma(r.ucuz_firma_id, str(r.ucuz_firma))}
                      </>
                    }
                  />
                )
              })}
              {tum.length > KARDES_ILK && (
                <span>
                  <Button onClick={() => setKardesTumu((v) => !v)}>{kardesTumu ? `İlk ${fmtInt(KARDES_ILK)} ürünü göster` : `Tümünü göster (${fmtInt(toplam)})`}</Button>
                </span>
              )}
            </div>
          )
        }}
      </ZenginlikBlok>
      {!cuzdanYok && <ZenginlikBlok title="Cüzdan payı" b={obj(o.cuzdan_payi)}>
        {(b) => (
          <div className="dui-stack">
            {arr(b.satirlar).map((r, i) => (
              <HBar
                key={String(r.grup_id ?? i)}
                label={<span className="dui-truncate" title={str(r.grup) ?? undefined}>{str(r.grup) ?? '—'}</span>}
                value={num(r.pay_pct)}
                max={100}
                valueText={fmtPct(num(r.pay_pct))}
                note={`${fmtAmount(num(r.harcama_try), 'TL') ?? '—'} · alternatif ${fmtInt(num(r.alternatif_tedarikci)) ?? '—'} tedarikçi`}
              />
            ))}
          </div>
        )}
      </ZenginlikBlok>}
    </div>
  )
}
