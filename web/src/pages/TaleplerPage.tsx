import { TelefonAraci } from '../ui/PageFrame'
import { useMemo } from 'react'
import { useSearchParams } from 'react-router'
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { apiGet, buildUrl } from '../api/client'
import { AramaSiniriNotu, AramaUyarisi, aramaSiniriHatasi, aramaSiniriMetni, errorCode, errorText } from '../components/ErrorBox'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useDisaAktar } from '../components/indirme'
import { useFilters } from '../shell/filters'
import { TesisNotu } from '../shell/SuzgecKapsami'
import { useDrawerStack } from '../drawer/drawerState'
import { VeriYetkisiKapsamDisi, useKapsamDisi } from './mobil/FirmaYetkisi'
import {
  ActionBar,
  BulguSatiri,
  DataTable,
  EmptyState,
  ErrorState,
  FiltreliTablo,
  KpiStrip,
  ListFooter,
  NoData,
  PageFrame,
  kapsamMetni,
  bosTuruOzetten,
  Skeleton,
  StatusBadge,
  TabloGorunumMenusu,
  durumEtiketi,
  fmtInt,
  minTableWidth,
  parseTabloOzeti,
  type Column,
  type KpiCardProps,
  type TabloOzeti,
  useSutunGenislik,
  TabloArama,
  useTabloArama,
  useListeSayfasi,
} from '../ui'
import {
  GORELI_EK,
  HAZIR_SETLER,
  degerYukleyici,
  excelSutunlari,
  katalogKolonu,
  satirSayaci,
  sunucuSiralamasi,
  useTabloAdresi,
  useTabloGorunumleri,
  useTabloKatalogu,
} from './satinalma/tabloFiltreBag'

/**
 * Talepler listesi (Mesaj 30 karar 12; tasarım m30-talepler-listesi). Satır = talep kalemi; durum Siparişe döndü /
 * Bekliyor, bağlı ilk sipariş, bekleme gün — kurallar sunucuda (app/routers/talepler.py), burada TEKRARLANMAZ.
 * Ekran kapısı: Siparişler ekranı (sunucu ESLEME `GET /api/talepler/` → siparisler). Talepte fiyat yok: toplam yerine
 * ortalama bekleme.
 */
const PAGE = 200

export interface TalepSatiri {
  /** tablo anahtarı: talep kalemi (yoksa talep) */
  key: string
  /** çekmece: talep kimliği */
  talepId: number
  ham: Record<string, unknown>
}

const posInt = (v: unknown) => (typeof v === 'number' && Number.isInteger(v) && v > 0 ? v : null)

export function talepOzetMetni(ortBekleme: number | null): string {
  const g = ortBekleme === null ? 'veri yok' : `${ortBekleme.toLocaleString('tr-TR', { maximumFractionDigits: 1 })} gün`
  return `tutar yok: talepte fiyat yok · ort. bekleme ${g}`
}

export function parseTalepPage(raw: unknown): {
  total: number | null
  rows: TalepSatiri[]
  tabloOzet: TabloOzeti | null
  kural: string | null
  /** Tur 77: tesisi atanmamış talep yetki dışında kaldı (`basis.atanmamis_gizli`); yalnız bit, sayı yok */
  atanmamisGizli: boolean
  /** sunucunun `tablo_ozet.ort_bekleme_gun` — yoksa null (uydurulmaz) */
  ortBekleme: number | null
  /** bekleme günü olan satır sayısı (`tablo_ozet.bekleme_n`) — yoksa null */
  beklemeN: number | null
} {
  const o = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {}
  const rows: TalepSatiri[] = []
  for (const r of Array.isArray(o.data) ? o.data : []) {
    if (!r || typeof r !== 'object') continue
    const h = r as Record<string, unknown>
    const id = posInt(h.id)
    if (id === null) continue
    const k = posInt(h.kalem_id)
    rows.push({ key: k === null ? `t${id}` : String(k), talepId: id, ham: h })
  }
  const oz = parseTabloOzeti(o.tablo_ozet)
  const ham = o.tablo_ozet && typeof o.tablo_ozet === 'object' ? (o.tablo_ozet as Record<string, unknown>) : {}
  const ort = typeof ham.ort_bekleme_gun === 'number' && Number.isFinite(ham.ort_bekleme_gun) ? ham.ort_bekleme_gun : null
  const gn = typeof ham.bekleme_n === 'number' && Number.isInteger(ham.bekleme_n) && ham.bekleme_n >= 0 ? ham.bekleme_n : null
  const b = o.basis && typeof o.basis === 'object' ? (o.basis as Record<string, unknown>) : {}
  return {
    total: typeof o.total === 'number' ? o.total : null,
    rows,
    tabloOzet: oz ? { ...oz, toplamMetni: talepOzetMetni(ort) } : null,
    kural: typeof b.kural === 'string' ? b.kural : null,
    atanmamisGizli: b.atanmamis_gizli === true,
    ortBekleme: ort,
    beklemeN: gn,
  }
}

/** Tur 54: Bekliyor sayımı için tablo filtresi (aynı uç, `durum` sütunu — sunucu kuralı; burada yeniden hesaplanmaz) */
export const TALEP_BEKLIYOR_TF = 'durum:in:bekliyor'

/**
 * Tur 54 (karar: "taleplerde KPI kutuları yok"): Talepler KPI şeridi — YALNIZ `GET /api/talepler/` yanıtındaki sayılar:
 * `total` (süzgeçteki talep kalemi), aynı uç `tf=durum:in:bekliyor` ile `total` (bekleyen), `tablo_ozet.ort_bekleme_gun` +
 * `bekleme_n`. Gelmeyen sayı "veri yok" kartıdır — 0 yazılmaz. Talepte fiyat yok: tutar kartı YOK.
 */
export function talepKpiKartlari(g: {
  toplam: number | null
  bekleyen: number | null
  ortBekleme: number | null
  beklemeN: number | null
  yukleniyor?: boolean
  bekleyenYukleniyor?: boolean
  /** katalogda `durum` sütunu yoksa bekleyen sayılamaz */
  durumYok?: boolean
}): KpiCardProps[] {
  const gun = (v: number) => v.toLocaleString('tr-TR', { maximumFractionDigits: 1 })
  const kartlar: KpiCardProps[] = []
  if (g.yukleniyor) kartlar.push({ id: 'talep-kalem', label: 'Talep kalemi', value: null, unit: 'kalem', loading: true })
  else if (g.toplam === null) kartlar.push({ id: 'talep-kalem', label: 'Talep kalemi', state: 'veri-yok', reason: 'Sunucu toplam göndermedi' })
  else kartlar.push({ id: 'talep-kalem', label: 'Talep kalemi', value: fmtInt(g.toplam) ?? String(g.toplam), unit: 'kalem', context: 'süzgeçteki tüm kalemler' })
  if (g.durumYok) kartlar.push({ id: 'talep-bekliyor', label: 'Bekliyor', state: 'veri-yok', reason: 'Durum sütunu bu tabloda yok' })
  else if (g.yukleniyor || g.bekleyenYukleniyor) kartlar.push({ id: 'talep-bekliyor', label: 'Bekliyor', value: null, unit: 'kalem', loading: true })
  else if (g.bekleyen === null) kartlar.push({ id: 'talep-bekliyor', label: 'Bekliyor', state: 'veri-yok', reason: 'Bekleyen sayısı alınamadı' })
  else
    kartlar.push({
      id: 'talep-bekliyor',
      label: 'Bekliyor',
      value: fmtInt(g.bekleyen) ?? String(g.bekleyen),
      unit: 'kalem',
      context: g.toplam !== null && g.toplam > 0 ? `kalemlerin %${gun((g.bekleyen / g.toplam) * 100)}'i siparişe dönmedi` : 'siparişe dönmedi',
    })
  if (g.yukleniyor) kartlar.push({ id: 'talep-ort-bekleme', label: 'Ort. bekleme', value: null, unit: 'gün', loading: true })
  else if (g.ortBekleme === null) kartlar.push({ id: 'talep-ort-bekleme', label: 'Ort. bekleme', state: 'veri-yok', reason: 'Bekleme günü olan kalem yok' })
  else
    kartlar.push({
      id: 'talep-ort-bekleme',
      label: 'Ort. bekleme',
      value: gun(g.ortBekleme),
      unit: 'gün',
      context: g.beklemeN !== null ? `${fmtInt(g.beklemeN) ?? g.beklemeN} kalemin ortalaması` : undefined,
    })
  return kartlar
}

function parseSort(v: string | null): { key: string; dir: 'asc' | 'desc' } | null {
  const m = /^([a-z0-9_]{1,64}):(asc|desc)$/.exec(v ?? '')
  return m ? { key: m[1] as string, dir: m[2] as 'asc' | 'desc' } : null
}

const DURUM: Record<string, { ad: string; kind: 'uyari' | 'normal' }> = {
  bekliyor: { ad: durumEtiketi('durum', 'bekliyor'), kind: 'uyari' },
  siparise_dondu: { ad: durumEtiketi('durum', 'siparise_dondu'), kind: 'normal' },
  // Tur 49-Z: bağlı sipariş veri yetkisi dışında — sipariş no/tutar/tedarikçi gelmez, bağlantı yok
  siparise_dondu_yetki_disi: { ad: durumEtiketi('durum', 'siparise_dondu_yetki_disi'), kind: 'normal' },
}

export function TaleplerPage() {
  // Tur 49-Y2: sütun kuralı talep kayıtlarının TÜMÜNÜ kapsam dışı bırakıyorsa (sunucu auth.kapsam_disi) boş liste
  // "kayıt yok" gibi görünmez — Teklifler ile aynı dürüst durum kartı (Tur 5 F "sessiz boşluk yasak").
  const kapsamDisi = useKapsamDisi('talep')
  if (kapsamDisi)
    return (
      <PageFrame density="liste" kabuk={false} className="page dui-listpage" baslik="Talepler" testId="talepler-kapsam-disi">
        <VeriYetkisiKapsamDisi tur="talep" alanlar={kapsamDisi} />
      </PageFrame>
    )
  return <TaleplerIcerik />
}

function TaleplerIcerik() {
  const [tabloSayfasi, setTabloSayfasi] = useListeSayfasi()
  const { apiQuery } = useFilters()
  const [sp, setSp] = useSearchParams()
  const { open } = useDrawerStack()
  // Tur 64-A: ortak tablo araması (URL `ara`; sunucuda tüm talepler — görünen her sütun, tarih/miktar Türkçe yazımla)
  const arama = useTabloArama('ara', { gecerli: (q) => !aramaSiniriMetni(q) })
  const ara = arama.deger
  const sort = parseSort(sp.get('siralama'))
  const katalog = useTabloKatalogu('talepler', apiQuery)
  const adres = useTabloAdresi(katalog)
  const { genislikler: genislik, onResize: genislikYaz } = useSutunGenislik('talepler')

  function setParam(key: string, value: string | null) {
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      if (value === null || value === '') next.delete(key)
      else next.set(key, value)
      return next
    })
  }

  const query = useMemo(
    () => ({
      ...apiQuery,
      search: ara || undefined,
      tf: katalog && adres.tf.length ? adres.tf : undefined,
      siralama: sunucuSiralamasi(katalog, sort),
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [apiQuery, ara, katalog, adres.tf, sort?.key, sort?.dir],
  )
  const gorunum = useTabloGorunumleri({ tablo: 'talepler', katalog, adres, siralama: sp.get('siralama'), setSiralama: (v) => setParam('siralama', v), siralamaParam: 'siralama' })
  const list = useInfiniteQuery({
    queryKey: ['talepler-pages', query],
    initialPageParam: 1,
    enabled: katalog !== null,
    queryFn: async ({ pageParam, signal }) => parseTalepPage(await apiGet('/api/talepler/', { query: { ...query, page: pageParam, page_size: PAGE } }, signal)),
    getNextPageParam: (last, pages) => {
      const n = pages.reduce((a, p) => a + p.rows.length, 0)
      return last.total !== null && n < last.total && last.rows.length > 0 ? pages.length + 1 : undefined
    },
  })
  const rows = useMemo(() => list.data?.pages.flatMap((p) => p.rows) ?? [], [list.data])
  const first = list.data?.pages[0] ?? null
  // Tur 54: KPI — bekleyen kalem sayısı aynı uçtan (tek satırlık sayfa, yalnız `total` okunur)
  const durumVar = !!katalog?.sutunlar.some((s) => s.anahtar === 'durum')
  const bekleyenQ = useQuery({
    queryKey: ['talepler-bekliyor', query],
    enabled: durumVar,
    queryFn: async ({ signal }) =>
      parseTalepPage(await apiGet('/api/talepler/', { query: { ...query, tf: [...(query.tf ?? []), TALEP_BEKLIYOR_TF], page: 1, page_size: 1 } }, signal)).total,
  })
  const kpiKartlari = talepKpiKartlari({
    toplam: first?.total ?? null,
    bekleyen: bekleyenQ.data ?? null,
    ortBekleme: first?.ortBekleme ?? null,
    beklemeN: first?.beklemeN ?? null,
    yukleniyor: !katalog || list.isPending,
    bekleyenYukleniyor: bekleyenQ.isPending,
    durumYok: katalog !== null && !durumVar,
  })
  const exportUrl = buildUrl('/api/export/talepler.xlsx', null, { ...query, sutunlar: excelSutunlari(adres.sutunlar, katalog) })
  const disaAktar = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: katalog ? exportUrl : null })
  // Mesaj 40: Excel eylem çubuğunda (tablo çatısında değil); adı "Excel", sayı ipucunda; rolde kapalıysa kilit + neden
  const excel = useExcelEylemi(disaAktar, { sayi: kapsamMetni(first?.total ?? null, 'talep kalemi'), testId: 'talep-excel' })

  const kolonlar = useMemo(() => {
    if (!katalog) return []
    const byKey = new Map(katalog.sutunlar.map((s) => [s.anahtar, s]))
    return adres.sutunlar
      .map((a): Column<TalepSatiri> | null => {
        const s = byKey.get(a)
        if (!s) return null
        const c = katalogKolonu<TalepSatiri>(s, genislik[a])
        if (a === 'durum')
          return {
            ...c,
            cell: (r) => {
              const d = DURUM[String(r.ham.durum)]
              return d ? <StatusBadge kind={d.kind}>{d.ad}</StatusBadge> : <NoData />
            },
            phoneSlot: 'badge',
          }
        if (a === 'siparis_no')
          return {
            ...c,
            mono: true,
            // bağlı sipariş yoksa "yok" (bilinen boşluk — veri yok değil, bağ yok)
            // Tur 49-Z: kural dışı siparişe döndüyse "yok" değil "yetki dışı" (no gelmez, tıklanmaz)
            cell: (r) =>
              typeof r.ham.siparis_no === 'string' && r.ham.siparis_no ? (
                r.ham.siparis_no
              ) : (
                <span className="dui-card__sub">{r.ham.durum === 'siparise_dondu_yetki_disi' ? 'yetki dışı' : 'yok'}</span>
              ),
          }
        if (a === 'talep_no') return { ...c, mono: true, phoneSlot: 'meta' }
        if (a === 'product_name') return { ...c, phoneSlot: 'title' }
        return c
      })
      .filter((c): c is Column<TalepSatiri> => c !== null)
  }, [katalog, adres.sutunlar, genislik])

  return (
    <PageFrame
      density="liste"
      className="page dui-listpage dui-ritim"
      baslik="Talepler"
      amac="Talep kalemleri: siparişe dönüp dönmediği, bağlı sipariş ve bekleme süresi."
      eylemler={
        <ActionBar eylemler={{ excel }} label="Talepler eylemleri" />
      }
    >
      {!list.isError && (
        <TelefonAraci className="dui-ritim__kpi">
          <KpiStrip cards={kpiKartlari} label="Talep göstergeleri" />
        </TelefonAraci>
      )}
      {/* Tur 56: tek araç satırı — arama solda, tablo çatısı ve "⋯" sağda (bulgu cümlesi yok) */}
      <TesisNotu kismi={rows.some((r) => r.ham.kismi === true)} atanmamisGizli={first?.atanmamisGizli} />
      <BulguSatiri />
      <TabloArama
        arama={arama}
        etiket="Taleplerde ara"
        yer="Talep no, malzeme, talepçi, sipariş, tarih…"
        yerKisa="Talep no, malzeme"
        bos={!!ara && first?.total === 0 && !list.isFetching}
        testId="talep-ara"
        ek={<AramaUyarisi q={arama.taslak} />}
      >
      {!katalog ? (
        <Skeleton layout="tablo" label="Talepler yükleniyor" />
      ) : aramaSiniriHatasi(list.error) ? (
        <AramaSiniriNotu error={list.error} />
      ) : list.isError ? (
        <ErrorState title="Talepler alınamadı" message={`${errorText(list.error)} — eski liste gösterilmez.`} code={errorCode(list.error)} onRetry={() => void list.refetch()} />
      ) : (
        <FiltreliTablo
          katalog={katalog}
          filtreler={adres.filtreler}
          onFiltreler={adres.setFiltreler}
          sutunlar={adres.sutunlar}
          onSutunlar={adres.setSutunlar}
          degerYukle={degerYukleyici('talepler', apiQuery)}
          ozet={first?.tabloOzet ?? null}
          ozetBekliyor={list.isFetching && !list.isFetchingNextPage}
          hazirSetler={HAZIR_SETLER}
          goreliEk={GORELI_EK}
          terfi={adres.terfi}
          terfiNotu={adres.terfiNotu}
          indir={adres.indir}
          birakilincaSay={satirSayaci('/api/talepler/', { ...query, tf: undefined })}
          gorunum={
            <TabloGorunumMenusu
              tabloAdi="Talepler"
              gorunumler={gorunum.gorunumler}
              aktifId={gorunum.aktifId}
              degisti={gorunum.degisti}
              hata={gorunum.hata}
              onAc={gorunum.onAc}
              onKaydet={() => void gorunum.onKaydet()}
              onYeni={gorunum.onYeni}
              onGeriAl={gorunum.onGeriAl}
            />
          }
        >
          {(h) =>
            list.isPending ? (
              <Skeleton layout="tablo" label="Talepler yükleniyor" />
            ) : (
              <DataTable
                rows={rows}
                columns={kolonlar}
                rowKey={(r) => r.key}
                label="Talepler"
                onOpen={(r) => open({ kind: 'talep', id: r.talepId })}
                sort={sort}
                onSortChange={(s) => setParam('siralama', s ? `${s.key}:${s.dir}` : null)}
                height="fill"
                onSayfa={setTabloSayfasi}
                minWidth={minTableWidth(kolonlar, {})}
                headerExtra={h.basEki}
                headerClass={h.basSinifi}
                pinFirst
                onResize={genislikYaz}
                elleGenislik={genislik}
                onSiraDegis={katalog ? adres.setSutunlar : undefined}
                empty={
                  <EmptyState
                    kind={bosTuruOzetten(first?.tabloOzet ?? null, adres.filtreler.length > 0 || !!ara)}
                    title={adres.filtreler.length ? 'Bu filtrelerle talep yok' : ara ? 'Bu aramayla talep yok' : 'Bu süzgeçte talep yok'}
                    testId="talep-bos"
                  />
                }
              />
            )
          }
        </FiltreliTablo>
      )}
      </TabloArama>
      <ListFooter sayfa={tabloSayfasi}
        hints={[
          { keys: ['j', 'k'], label: 'satır' },
          { keys: ['↵'], label: 'aç' },
          { keys: ['e'], label: 'dışa aktar' },
        ]}
        count={first?.total !== null && first?.total !== undefined ? `${fmtInt(rows.length)} / ${fmtInt(first.total)} talep kalemi yüklendi` : `${fmtInt(rows.length)} talep kalemi`}
        more={list.hasNextPage ? { label: `Sonraki ${fmtInt(PAGE)} talep kalemini yükle`, busy: list.isFetchingNextPage, onLoad: () => void list.fetchNextPage() } : null}
      />
    </PageFrame>
  )
}

