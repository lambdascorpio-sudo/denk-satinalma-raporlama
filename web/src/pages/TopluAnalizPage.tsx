import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { apiGet } from '../api/client'
import { useApiGet } from '../api/query'
import { errorCode, errorText } from '../components/ErrorBox'
import { karsilastirRef, useDrawerStack } from '../drawer/drawerState'
import { useFilters } from '../shell/filters'
import {
  ActionBar,
  BarTrend,
  Button,
  Card,
  CompactTable,
  EmptyState,
  EntityLink,
  ErrorState,
  HBar,
  KpiStrip,
  MQ_NAV_BOTTOM,
  MQ_PHONE,
  NoticeCard,
  PageFrame,
  ScopeBanner,
  Skeleton,
  type Eylemler,
  fmtAmount,
  fmtInt,
  fmtPct,
  type KpiCardProps,
  useMedia,
} from '../ui'
import { SeciminKaydet } from './secim/SecimParcalari'
import {
  LISTE_TURLERI,
  SECIM_EN_COK,
  TUR_BIRIM,
  TUR_SAYFA,
  karsilastirNedeni,
  parseAcikListe,
  parseTopluAnaliz,
  type ListeTur,
  type TopluAnaliz,
} from './secim/veri'

/**
 * ?tur=urun&id=1,2,3 ya da ?liste=5 — kimlikler 1–1000 (sunucu sınırı: analiz tek istekte, sayfalanamaz).
 * Mesaj 40 (Tur 52a-D): sınırı aşan adres SESSİZ kesilmez — `adresteki` (tekil kimlik sayısı) döner, sayfa
 * "adresteki N kimlikten ilk 1.000'i" işaretini çizer.
 */
export function topluAnalizParametreleri(sp: URLSearchParams): { tur: ListeTur | null; ids: number[]; liste: number | null; adresteki: number } {
  const liste = Number(sp.get('liste'))
  const turRaw = sp.get('tur')
  const tur = (LISTE_TURLERI as readonly string[]).includes(turRaw ?? '') ? (turRaw as ListeTur) : null
  const tum = [
    ...new Set(
      (sp.get('id') ?? '')
        .split(',')
        .map(Number)
        .filter((n) => Number.isInteger(n) && n > 0),
    ),
  ]
  return { tur, ids: tum.slice(0, SECIM_EN_COK), liste: Number.isInteger(liste) && liste > 0 ? liste : null, adresteki: tum.length }
}

function kesisimNotu(a: TopluAnaliz): string {
  const k = a.kapsam
  const parca: string[] = []
  // Seçim süzgeçten bağımsız (Tur 18E2/18E6 KAPI kararı): süzgeç dışı sayacı yalnız bilgi, analizden düşmez.
  if (k.gorunen !== null) parca.push(`Seçim süzgeçten bağımsız: ${fmtInt(k.gorunen)} kayıt analizde`)
  if ((k.suzgecDisi ?? 0) > 0) parca.push(`${fmtInt(k.suzgecDisi)}’i bu süzgeçte görünmüyor (seçimde kalır)`)
  if ((k.bulunamayan ?? 0) > 0) parca.push(`${fmtInt(k.bulunamayan)}’i bulunamadı ya da görünmüyor`)
  return parca.join(' · ')
}

/** KPI özeti kart satırından bağımsız: kart TÜM tedarikçileri gösterir, gösterge ilk 3'ün payını yazar. */
const KPI_ILK_TEDARIKCI = 3

function kartlar(a: TopluAnaliz | null, loading: boolean): KpiCardProps[] {
  const o = a?.ozet
  const kpiIlk = a?.yogunlasma.ilk.slice(0, KPI_ILK_TEDARIKCI) ?? []
  const tas = o?.tasarruf ? Object.entries(o.tasarruf) : []
  const tl = tas.find(([c]) => c === 'TL' || c === 'TRY')
  return [
    {
      id: 'harcama',
      label: 'Harcama',
      value: o ? fmtAmount(o.harcamaTry) : null,
      unit: 'TL',
      context: o ? `${fmtInt(o.siparis) ?? '—'} siparişten · ${fmtInt(o.kalem) ?? '—'} kalem` : undefined,
      loading,
    },
    {
      id: 'tedarikci',
      label: 'Tedarikçi',
      value: o ? fmtInt(o.tedarikci) : null,
      unit: 'tedarikçi',
      context:
        kpiIlk.length
          ? `ilk ${fmtInt(kpiIlk.length)} tedarikçi harcamanın ${fmtPct(kpiIlk.reduce((n, x) => n + (x.payPct ?? 0), 0))}’i`
          : undefined,
      loading,
    },
    {
      id: 'tasarruf',
      label: 'Tasarruf fırsatı',
      value: tl ? fmtAmount(tl[1]) : null,
      unit: tl ? tl[0] : 'TL',
      context: o
        ? o.tasarrufKapsamDisi
          ? 'kapsam dışı'
          : tas.length
            ? `${fmtInt(o.tasarrufUrun) ?? '—'} üründe${tas.filter(([c]) => c !== 'TL' && c !== 'TRY').map(([c, v]) => ` · ${fmtAmount(v)} ${c}`).join('')}`
            : 'teklif bağı yok — 0 değil, hesaplanamadı'
        : undefined,
      loading,
    },
    {
      id: 'kur-yok',
      label: 'Kur yok',
      value: o ? fmtInt(o.kurYokKalem) : null,
      unit: 'kalem',
      context: 'TL toplamından hariç',
      critical: (o?.kurYokKalem ?? 0) > 0,
      loading,
    },
  ]
}

function dayanak(x: TopluAnaliz['fiyat']['enCokArtan'][number]): string {
  return `${[x.paraBirimi, x.birim].filter(Boolean).join(' / ')} · ${fmtInt(x.alim) ?? '—'} alımdan`
}

/** Bu sayının altında tedarikçi satırı varsa Risk sağ sütuna iner, Eğilim sol sütunu tek başına doldurur. */
const AZ_TEDARIKCI_SATIRI = 10
const EGILIM_ALT_PX = 180
const EGILIM_UST_PX = 480

/**
 * Kabın kalan yüksekliğini grafiğe verir: BarTrend sayısal yükseklik ister. Grafik kapta mutlak durur, satır yüksekliğini
 * belirlemez (geri besleme yok); sütunlar hizalanır, grafik sınırlar içinde büyür.
 */
function DolanGrafik({ children }: { children: (yukseklik: number) => ReactNode }) {
  const kap = useRef<HTMLDivElement>(null)
  const [yukseklik, setYukseklik] = useState(EGILIM_ALT_PX)
  useEffect(() => {
    const el = kap.current
    const cizim = el?.firstElementChild
    if (!el || !(cizim instanceof HTMLElement) || typeof ResizeObserver === 'undefined') return
    // ilk çizim alt sınırda: kalan = eksen + üst pay
    const pay = cizim.offsetTop + cizim.offsetHeight - EGILIM_ALT_PX
    const ro = new ResizeObserver(() => setYukseklik(Math.min(EGILIM_UST_PX, Math.max(EGILIM_ALT_PX, Math.round(el.clientHeight - pay)))))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  return (
    <div ref={kap} className="dui-grafik-dolgu">
      {children(yukseklik)}
    </div>
  )
}

function Govde({ a }: { a: TopluAnaliz }) {
  const { open } = useDrawerStack()
  const telefon = useMedia(MQ_PHONE)
  const tekSutun = useMedia(MQ_NAV_BOTTOM)
  const y = a.yogunlasma
  const f = a.fiyat
  const r = a.risk
  const azTedarikci = y.ilk.length + ((y.diger.tedarikci ?? 0) > 0 ? 1 : 0) + (y.tedarikcisiz.payPct !== null ? 1 : 0) < AZ_TEDARIKCI_SATIRI
  const egilimGrafik = (height?: number) => (
    <BarTrend
      label="Seçimin aylık TL harcaması"
      formatValue={(v) => fmtAmount(v) ?? ''}
      height={height}
      bars={a.egilim.map((e) => ({ key: e.ay, label: e.ay.slice(5), value: e.harcamaTry, title: `${e.ay}: ${e.harcamaTry === null ? 'veri yok' : `${fmtAmount(e.harcamaTry)} TL`} · ${fmtInt(e.siparis)} sipariş${e.kurYok ? ` · kur yok ${fmtInt(e.kurYok)}` : ''}` }))}
    />
  )
  const egilim = (
    <Card title="Harcama eğilimi · TL" sub="son 12 ay · yalnız seçim">
      {!tekSutun && azTedarikci ? <DolanGrafik>{egilimGrafik}</DolanGrafik> : egilimGrafik()}
    </Card>
  )
  const tedarikci = (
    <Card
      title="Tedarikçi yoğunlaşması"
      sub={y.genelIlkPayPct !== null ? `panonun geneli: ilk tedarikçi ${fmtPct(y.genelIlkPayPct)}` : 'seçim içinde'}
      info="Pay = tedarikçinin TL harcaması ÷ seçimin TL harcaması; çubuk boyu payın kendisidir. İptal kalem girmez, kuru olmayan kalem TL toplamından hariçtir."
    >
      <div className="dui-hbar-liste" data-testid="toplu-yogunlasma">
        {y.ilk.length === 0 && y.tedarikcisiz.payPct === null ? (
          <EmptyState kind="veri-yok" title="Tedarikçi harcaması yok" />
        ) : (
          <>
            {y.ilk.map((x) => (
              <HBar
                key={x.id ?? x.ad ?? ''}
                label={
                  x.id !== null ? (
                    <EntityLink className="dui-truncate" title={x.ad ?? undefined} onOpen={() => open({ kind: 'tedarikci', id: x.id as number })}>
                      {x.ad ?? `#${x.id}`}
                    </EntityLink>
                  ) : (
                    x.ad ?? 'veri yok'
                  )
                }
                value={x.payPct}
                max={100}
                valueText={fmtPct(x.payPct) ?? 'veri yok'}
              />
            ))}
            {(y.diger.tedarikci ?? 0) > 0 && (
              <HBar label={`Diğer ${fmtInt(y.diger.tedarikci)} tedarikçi`} value={y.diger.payPct} max={100} valueText={fmtPct(y.diger.payPct) ?? 'veri yok'} />
            )}
            {y.tedarikcisiz.payPct !== null && (
              <HBar label="Tedarikçisi boş kalem" value={y.tedarikcisiz.payPct} max={100} valueText={fmtPct(y.tedarikcisiz.payPct) ?? 'veri yok'} />
            )}
          </>
        )}
        <p className="dui-cmp__foot" data-testid="toplu-dayanak">
          Çubuk boyu = harcama payı{y.genelIlkPayPct !== null ? ` · panonun geneli: ilk tedarikçi ${fmtPct(y.genelIlkPayPct)}` : ''}
        </p>
        {(y.harcamasizTedarikci ?? 0) > 0 && (
          <p className="dui-cmp__foot" data-testid="toplu-harcamasiz">
            {fmtInt(y.harcamasizTedarikci)} tedarikçinin TL harcaması hesaplanamadı (kur yok ya da tutar boş); paya girmez.
          </p>
        )}
      </div>
    </Card>
  )
  const fiyat = (
    <Card
      title="Fiyat değişimi · 12 ay"
      sub={`medyan ${fmtPct(f.medyanPct, { signed: true }) ?? 'veri yok'}${f.genelMedyanPct !== null ? ` · panonun geneli ${fmtPct(f.genelMedyanPct, { signed: true })}` : ''} · ${fmtInt(f.hesaplanan) ?? '—'} üründen${(f.alimsiz ?? 0) > 0 ? ` · ${fmtInt(f.alimsiz)}’inde alım yok` : ''}${(f.hesaplanamayan ?? 0) > 0 ? ` · ${fmtInt(f.hesaplanamayan)} hesaplanamadı` : ''}`}
    >
      {f.enCokArtan.length === 0 ? (
        <EmptyState kind="veri-yok" title="Hesaplanan fiyat değişimi yok" />
      ) : (
        <CompactTable
          label="En çok artan"
          testId="toplu-fiyat"
          birim="ürün"
          toplam={f.hesaplanan}
          rows={f.enCokArtan.map((x, i) => ({ ...x, sira: i }))}
          rowKey={(x) => `${x.id}-${x.sira}`}
          columns={[
            {
              key: 'urun',
              header: 'Ürün',
              // telefonda dayanak ürünün altına iner: tablo kart içinde yatay kaymaz
              render: (x) =>
                telefon ? (
                  <>
                    <span className="dui-truncate">{x.urun ?? `#${x.id}`}</span>
                    <span className="dui-qualifier">{dayanak(x)}</span>
                  </>
                ) : (
                  x.urun ?? `#${x.id}`
                ),
            },
            { key: 'pct', header: 'Değişim', tur: 'sayi', render: (x) => <span className="dui-num">{fmtPct(x.pct, { signed: true }) ?? 'veri yok'}</span> },
            ...(telefon ? [] : [{ key: 'dayanak', header: 'Dayanak', render: (x: TopluAnaliz['fiyat']['enCokArtan'][number]) => dayanak(x) }]),
          ]}
        />
      )}
    </Card>
  )
  const riskKart = (
    <Card title="Risk" sub="seçim içinde">
      <CompactTable
        label="Risk"
        testId="toplu-risk"
        birim="gösterge"
        rowKey={(x) => x.key}
        rows={[
          { key: 'tek', ad: 'Tek kaynak', sayi: r.tekKaynakUrun, birim: 'ürün' },
          { key: 'gec', ad: 'Gecikmiş kalem', sayi: r.gecikmisKalem, birim: `${fmtInt(r.gecikmisTedarikci) ?? '—'} tedarikçide` },
          { key: 'pah', ad: 'Son alıma göre pahalı', sayi: r.pahaliKalem, birim: r.pahaliEtkiTry !== null ? `kalem · +${fmtAmount(r.pahaliEtkiTry)} TL` : 'kalem' },
          { key: 'kur', ad: 'Kur yok', sayi: r.kurYokKalem, birim: 'kalem' },
        ]}
        columns={[
          { key: 'ad', header: 'Gösterge', render: (x) => x.ad },
          { key: 'sayi', header: 'Sayı', tur: 'sayi', render: (x) => <span className="dui-num">{fmtInt(x.sayi) ?? 'veri yok'}</span> },
          { key: 'birim', tur: 'kod', header: 'Birim', render: (x) => x.birim },
        ]}
      />
    </Card>
  )
  // Tek sütunda (<1024) okuma sırası: Eğilim, Tedarikçi, Fiyat, Risk
  if (tekSutun)
    return (
      <>
        {egilim}
        {tedarikci}
        {fiyat}
        {riskKart}
      </>
    )
  // ≥1024, az tedarikçi: solda yalnız Eğilim (grafik kalan yüksekliği alır), sağda Tedarikçi + Risk; alt kenarlar hizalı
  if (azTedarikci)
    return (
      <>
        <div className="dui-pano__satir">
          {egilim}
          <div className="dui-stack dui-stack--son-dolar">
            {tedarikci}
            {riskKart}
          </div>
        </div>
        {fiyat}
      </>
    )
  // ≥1024: solda Eğilim + Risk, sağda Tedarikçi (alt kenar hizalı); Fiyat tam genişlik. PanoSatir dengesizlikte yığar, düz satır kalır
  return (
    <>
      <div className="dui-pano__satir">
        <div className="dui-stack">
          {egilim}
          {riskKart}
        </div>
        {tedarikci}
      </div>
      {fiyat}
    </>
  )
}

/** Toplu analiz (mesaj12 R3): seçim geçici kapsam olur, süzgeçten BAĞIMSIZ (Tur 18E6); aynı analiz bileşenleri, yeni grafik yok. */
export function TopluAnalizPage() {
  const [sp] = useSearchParams()
  const navigate = useNavigate()
  const { open } = useDrawerStack()
  const { apiQuery } = useFilters()
  const p = topluAnalizParametreleri(sp)
  const [kaydet, setKaydet] = useState(false)
  const [kaydedilen, setKaydedilen] = useState<string | null>(null)
  const lq = useApiGet('/api/listeler/{liste_id}', { path: { liste_id: p.liste ?? 0 } }, { enabled: p.liste !== null })
  const liste = p.liste !== null && lq.data !== undefined ? parseAcikListe(lq.data) : null
  // Teklif listesinde toplu analiz yok (Tur 19B): liste ekranında eylem kapalı; doğrudan adres de analiz açmaz
  const teklifListesi = liste?.tur === 'teklif'
  const tur: ListeTur | null = liste ? (liste.tur === 'teklif' ? null : liste.tur) : p.tur
  const ids = liste ? liste.kayitIds : p.ids
  const query = { ...apiQuery, tur: tur ?? undefined, id: ids }
  const aq = useQuery({
    queryKey: ['api', '/api/secim/analiz', { query }],
    queryFn: ({ signal }) => apiGet('/api/secim/analiz', { query } as never, signal),
    select: parseTopluAnaliz,
    enabled: tur !== null && ids.length > 0,
  })
  const birim = tur ? TUR_BIRIM[tur] : 'kayıt'
  const a = aq.data ?? null

  if (p.liste === null && (tur === null || ids.length === 0))
    return (
      <PageFrame density="pano" className="page dui-stack" yol="Analiz" baslik="Toplu analiz" amac="Panodaki analizler, yalnız seçim üzerinden">
        <EmptyState kind="veri-yok" title="Seçim yok" action={{ label: 'Ürünlere git', onClick: () => navigate('/urunler') }}>
          Ürünler, Tedarikçiler ya da Siparişler’de satır seçip “Toplu analiz” deyin; kapsam burada açılır.
        </EmptyState>
      </PageFrame>
    )

  const kNeden = tur === 'siparis' ? 'Sipariş başlıkları karşılaştırılmaz' : karsilastirNedeni(ids.length, tur)
  const ad = liste?.ad ?? kaydedilen ?? undefined
  // Mesaj 40 (Tur 52 P1): sayfa eylemleri tek çubukta — Kaydet (birincil; kayıtlıysa kilitli + neden) · Karşılaştır (özel)
  const eylemler: Eylemler = tur ? { kaydet: { onClick: () => setKaydet(true), kilit: ad ? `Seçim “${ad}” adıyla kayıtlı` : null, testId: 'secimi-kaydet' } } : {}
  const karsilastirEylemi = {
    anahtar: 'karsilastir',
    ad: 'Karşılaştır',
    ikon: 'layers' as const,
    kilit: kNeden ?? null,
    onClick: () => {
      if (tur && tur !== 'siparis') open(karsilastirRef(tur, ids))
    },
  }
  return (
    <PageFrame
      density="pano"
      className="page dui-stack"
      testId="toplu-analiz"
      yol="Analiz"
      baslik="Toplu analiz"
      amac="Panodaki analizler, yalnız seçim üzerinden"
      eylemler={<ActionBar eylemler={eylemler} ozel={[karsilastirEylemi]} label="Toplu analiz eylemleri" />}
      suzgec={
      <ScopeBanner
        label="Seçim"
        count={`${fmtInt(ids.length)} ${birim}`}
        name={ad}
        intersectionNote={
          <>
            {a ? kesisimNotu(a) : aq.isPending && tur ? 'kapsam hesaplanıyor…' : null}
            {(liste?.silinen ?? 0) > 0 ? ` · listeden ${fmtInt(liste?.silinen)} kayıt silinmiş ya da artık görünmüyor` : ''}
          </>
        }
        actions={
          <Button icon="x" onClick={() => navigate(tur ? TUR_SAYFA[tur] : '/urunler')}>
            Kapsamı kaldır
          </Button>
        }
      />
      }
    >
      {p.liste !== null && lq.isError && (
        <ErrorState title="Liste açılamadı" message={errorText(lq.error)} code={errorCode(lq.error)} onRetry={() => void lq.refetch()} />
      )}
      {p.liste === null && p.adresteki > p.ids.length && (
        <NoticeCard kind="bilgi" title={`Kapsam kesildi: adresteki ${fmtInt(p.adresteki)} kimlikten ilk ${fmtInt(p.ids.length)}’i`}>
          <span data-testid="toplu-kesildi">
            Toplu analiz en çok {fmtInt(SECIM_EN_COK)} kayıt alır (sunucu sınırı); kalan {fmtInt(p.adresteki - p.ids.length)} {birim} analize girmedi.
            Seçimi daraltın ya da kayıtlı listeyi parçalara bölün.
          </span>
        </NoticeCard>
      )}
      {teklifListesi && (
        <NoticeCard kind="bilgi" title="Teklif listelerinde toplu analiz yok">
          Teklif listesini Teklifler › Listeler’den açın: karşılaştırma ve Excel orada.
        </NoticeCard>
      )}
      {liste && !teklifListesi && liste.kayitIds.length === 0 && (
        <EmptyState kind="veri-yok" title="Listede görünen kayıt kalmadı">
          Kayıtlar silinmiş ya da veri yetkiniz dışında — analiz boş kapsamla açılmaz.
        </EmptyState>
      )}
      {aq.isError && (
        <ErrorState title="Toplu analiz alınamadı" message={errorText(aq.error)} code={errorCode(aq.error)} onRetry={() => void aq.refetch()} />
      )}
      <KpiStrip cards={kartlar(a, aq.isPending && ids.length > 0)} label="Seçim göstergeleri" />
      {a && a.kapsam.not && <p className="dui-cmp__foot">{a.kapsam.not}</p>}
      {a ? <Govde a={a} /> : aq.isPending && ids.length > 0 ? <Skeleton layout="kart" adet={4} label="Toplu analiz yükleniyor" /> : null}
      {tur && (
        <SeciminKaydet open={kaydet} tur={tur} ids={ids} onClose={() => setKaydet(false)} onSaved={(_id, ad) => setKaydedilen(ad)} />
      )}
    </PageFrame>
  )
}
