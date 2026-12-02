/**
 * Tesis çekmecesi: bu tesis ne harcıyor, kimden, ne alıyor, ne gecikti? Yeni uç yok: satır `/api/analytics/tesisler` görünümünden
 * (yetkisiz tesis listede yok), öbür her şey `?f=tesis:<kimlik>` ile; sunucu yetkisiz süzgeci 403 ile reddeder. Satır gelmeden hiçbir
 * süzgeçli istek gitmez. Tutarlar kalem düzeyindedir: karışık siparişte yalnız bu tesisin kalemleri sayılır (tests/test_tesis_cekmece.py).
 * Bilinmeyen sayı `null`: ekranda "veri yok" yazar, 0 yazılmaz.
 */
import type { ReactNode } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'
import { apiGet } from '../api/client'
import { useApiGet, useApiGetWithBasis } from '../api/query'
import { useCurrentUser } from '../auth/MeContext'
import { errorCode, errorText } from '../components/ErrorBox'
import { gecikmisSutunlari, parseGecikmisKalem, type GecikmisSatir } from '../pages/satinalma/gecikmisKalem'
import { TESIS_ATANMAMIS } from '../pages/satinalma/tabloFiltreBag'
import { parseOrderRow, type OrderRow } from '../pages/satinalma/veri'
import { Card, EmptyState, EntityLink, ErrorState, HBar, MetricStrip, NoData, Skeleton, fmtAmount, fmtDate, fmtInt, fmtPct, type Column } from '../ui'
import { TotalList } from '../ui/TotalList'
import { cekmeceListeAdresi, kapsamParametresi, useCekmeceKapsami, type Kapsam } from './cekmeceYoneticisi'
import type { DrawerRef } from './drawerState'
import { parseFirmalar } from './FirmaCekmece'
import { fmtTry } from './Icgoru'
import { useSayfaliCekmeceListesi } from './TedarikciCekmece'
import { siparisCols } from './TedarikciSekmeleri'
import { karisikAdresi, tesisSuzgeci } from './TesisBaglantisi'

type OnOpen = (r: DrawerRef) => void

const KARSILASTIRMA_YOLU = '/analizler/tesis-karsilastirma'
const KARSILASTIRMA_EN_COK = 6
const SAYFA = 20
const ILK_N = 5

const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const str = (v: unknown): string | null => (typeof v === 'string' && v.trim() !== '' ? v : null)
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null)
const arr = (v: unknown): Record<string, unknown>[] => (Array.isArray(v) ? v.flatMap((x: unknown) => { const o = obj(x); return o ? [o] : [] }) : [])
const tlMetni = (v: number | null): string | null => (v === null ? null : `${fmtTry(v)} TL`)

export interface TesisOzeti {
  id: number
  firmaId: number | null
  firmaAd: string | null
  ad: string
  kalem: number | null
  siparis: number | null
  /** tutarı bilinen kalem yoksa null: toplam "0 TL" diye görünmez */
  harcama: number | null
  /** harcamaya giren kalem: iptal dışı, tutarı ve kuru olan */
  tutarliKalem: number | null
  karisik: number | null
  sonVeri: string | null
}

function parseTesisler(data: unknown): { satirlar: TesisOzeti[]; acik: boolean } {
  const kok = obj(data)
  const satirlar = arr(kok?.tesisler).flatMap((r): TesisOzeti[] => {
    const id = num(r.tesis_id)
    if (id === null) return []
    const kalem = num(r.item_count)
    const kurYok = num(r.kur_yok)
    const eksik = num(r.missing_amount)
    const tutarliKalem = kalem === null || kurYok === null || eksik === null ? null : Math.max(0, kalem - kurYok - eksik)
    return [
      {
        id,
        firmaId: num(r.company_id),
        firmaAd: str(r.company_name) ?? str(r.company_code),
        ad: str(r.tesis) ?? `Tesis #${id}`,
        kalem,
        siparis: num(r.order_count),
        harcama: tutarliKalem === 0 ? null : num(r.total_spend),
        tutarliKalem,
        karisik: num(r.karisik_order_count),
        sonVeri: str(r.son_veri),
      },
    ]
  })
  return { satirlar, acik: obj(kok?.basis)?.boyut_acik === true }
}

/** Başlıkla gövde aynı anahtarı kullanır (DrawerHost.refQuery) → tek istek. */
export const tesisParametresi = (k: Kapsam | null | undefined) => (k?.yil != null ? { query: { year: k.yil } } : undefined)

/** Çekmece başlığı: uçtan gelen etiket; satır yoksa null. */
export function tesisBasligi(id: number, data: unknown): string | null {
  return parseTesisler(data).satirlar.find((t) => t.id === id)?.ad ?? null
}

export function useTesis(id: number, enabled = true) {
  const ck = useCekmeceKapsami()
  const q = useApiGet('/api/analytics/tesisler', tesisParametresi(ck), { enabled })
  const veri = q.data === undefined ? null : parseTesisler(q.data)
  return { q, satirlar: veri?.satirlar ?? [], acik: veri?.acik ?? null, tesis: veri?.satirlar.find((t) => t.id === id) ?? null }
}

/** Liste uçlarının ortak sorgusu: tesis süzgeci + çekmecenin yılı. */
function suzgecSorgusu(id: number, ck: Kapsam | null): { f: string[]; year?: number } {
  return { f: [tesisSuzgeci(id)], ...(ck?.yil != null ? { year: ck.yil } : {}) }
}

/** Özet ve sekme rozetleri aynı sorguları paylaşır: ilk 5 tedarikçi, ilk 5 ürün, gecikmiş kalem özeti. */
function useTesisOlculeri(id: number, enabled: boolean) {
  const ck = useCekmeceKapsami()
  const s = suzgecSorgusu(id, ck)
  const siralama = { page: 1, page_size: ILK_N, sort_by: 'total_spend', sort_dir: 'desc' }
  const tedarikci = useApiGet('/api/suppliers/', { query: { ...s, ...siralama } }, { enabled })
  const urun = useApiGet('/api/products/', { query: { ...s, ...siralama } }, { enabled })
  const gecikmis = useApiGet('/api/analiz/gecikmis-kalem', { query: { ...(ck?.yil != null ? { year: ck.yil } : {}), tesis_id: id, limit: 1, offset: 0 } }, { enabled })
  return {
    tedarikci,
    urun,
    gecikmisQ: gecikmis,
    gecikmis: gecikmis.data === undefined ? null : parseGecikmisKalem(gecikmis.data),
    tedarikciSayi: num(obj(tedarikci.data)?.total),
    urunSayi: num(obj(urun.data)?.total),
  }
}

/** Sekme rozetleri; yetkisiz ya da kapalıyken istek gitmez, rozet yazılmaz. */
export function useTesisSayilari(id: number, enabled: boolean): Partial<Record<string, number | null>> {
  const { tesis } = useTesis(id, enabled)
  const o = useTesisOlculeri(id, enabled && tesis !== null)
  if (!enabled || !tesis) return {}
  return {
    tedarikciler: o.tedarikciSayi,
    urunler: o.urunSayi,
    siparisler: tesis.siparis,
    gecikmis: o.gecikmis?.durum === 'hesaplandi' ? o.gecikmis.sayi : null,
  }
}

/** Başlık altı: firma · son veri · karşılaştırmaya ekle. Dönem çekmecenin kapsam satırında yazar. */
export function TesisSub({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const ck = useCekmeceKapsami()
  const { tesis } = useTesis(id)
  const [sp] = useSearchParams()
  const { pathname } = useLocation()
  if (!tesis) return null
  const secili = pathname.endsWith(KARSILASTIRMA_YOLU) ? sp.getAll('tesis') : []
  const icinde = secili.includes(String(id))
  const dolu = !icinde && secili.length >= KARSILASTIRMA_EN_COK
  const adres = new URLSearchParams()
  for (const x of secili) adres.append('tesis', x)
  if (!icinde) adres.append('tesis', String(id))
  if (ck?.yil != null) adres.set('yil', String(ck.yil))
  return (
    <span className="dui-stack" data-testid="tesis-alt">
      <span>
        {tesis.firmaId !== null && tesis.firmaAd ? <EntityLink className="dui-truncate" title={tesis.firmaAd} onOpen={() => onOpen({ kind: 'firma', id: tesis.firmaId! })}>{tesis.firmaAd}</EntityLink> : (tesis.firmaAd ?? <NoData />)} · son veri <span className="dui-num">{fmtDate(tesis.sonVeri) ?? 'veri yok'}</span>
      </span>
      <span>
        {icinde ? (
          'Karşılaştırmada'
        ) : dolu ? (
          `Karşılaştırma dolu, en çok ${KARSILASTIRMA_EN_COK} tesis`
        ) : (
          <Link className="dui-link" to={{ pathname: KARSILASTIRMA_YOLU, search: `?${adres.toString()}` }} data-testid="tesis-karsilastir">
            Karşılaştırmaya ekle
          </Link>
        )}
      </span>
    </span>
  )
}

/** Kapı, yetki ve veri durumları: gövdeler buradan geçer, satır yokken süzgeçli istek gitmez. */
function TesisKapisi({ id, children }: { id: number; children: (t: TesisOzeti) => ReactNode }) {
  const ck = useCekmeceKapsami()
  const { q, tesis, acik } = useTesis(id)
  if (q.isPending) return <Skeleton layout="kart" label="Tesis yükleniyor" />
  if (q.isError) return <ErrorState title="Tesis alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
  if (acik === false)
    return (
      <EmptyState kind="veri-yok" title="Tesis boyutu kapalı">
        Tesis verisi bu kurulumda kullanılmıyor.
      </EmptyState>
    )
  if (!tesis)
    return (
      <EmptyState kind="veri-yok" title="Tesis bulunamadı ya da görme yetkiniz yok">
        {ck?.yil != null ? 'Bu dönemde bu tesisin kalemi olmayabilir ya da tesis hesabınıza açık değil.' : 'Bu tesisin verisi hesabınıza açık değil ya da kayıt artık yok.'}
      </EmptyState>
    )
  if (!tesis.kalem)
    return (
      <EmptyState kind="veri-yok" title="Bu dönemde bu tesiste kalem yok">
        Harcama, sipariş ve teslim hesaplanamaz.
      </EmptyState>
    )
  return <>{children(tesis)}</>
}

// ═══ Özet ═══

export function TesisOzetSekmesi({ id, onOpen, onTab }: { id: number; onOpen: OnOpen; onTab: (t: string) => void }) {
  return <TesisKapisi id={id}>{(t) => <TesisOzetGovde tesis={t} onOpen={onOpen} onTab={onTab} />}</TesisKapisi>
}

function TesisOzetGovde({ tesis, onOpen, onTab }: { tesis: TesisOzeti; onOpen: OnOpen; onTab: (t: string) => void }) {
  const ck = useCekmeceKapsami()
  const me = useCurrentUser()
  const o = useTesisOlculeri(tesis.id, true)
  const kpi = useApiGet('/api/analytics/kpis', { query: suzgecSorgusu(tesis.id, ck) })
  const k = obj(kpi.data)
  const teslimN = num(obj(obj(k?.basis)?.avg_lead_time)?.n)
  const teslim = teslimN ? num(k?.avg_lead_time) : null
  const g = o.gecikmis
  const gKilitli = g?.durum === 'kilitli'
  const adres = cekmeceListeAdresi(ck, {}, [tesisSuzgeci(tesis.id)])
  return (
    <div className="dui-stack" data-testid="tesis-ozet">
      <MetricStrip
        label="Temel göstergeler"
        items={[
          { key: 'harcama', label: 'Harcama', value: tlMetni(tesis.harcama), sub: tesis.tutarliKalem === null ? undefined : `${fmtInt(tesis.tutarliKalem)} tutarlı kalem` },
          {
            key: 'siparis',
            label: 'Sipariş',
            value: tesis.siparis === null ? null : fmtInt(tesis.siparis),
            sub: tesis.karisik ? (
              <Link className="dui-link" data-testid="tesis-karisik" to={{ pathname: '/siparisler', search: karisikAdresi([tesis.id], ck?.yil ?? null, null) }}>
                {fmtInt(tesis.karisik)} karışık dahil
              </Link>
            ) : tesis.karisik === 0 ? (
              'karışık yok'
            ) : undefined,
          },
          { key: 'teslim', label: 'Ortalama teslim', value: teslim === null ? null : `${fmtInt(Math.round(teslim))} gün`, sub: teslimN ? `${fmtInt(teslimN)} teslim kalemi` : undefined },
          {
            key: 'gecikmis',
            label: 'Gecikmiş',
            value: g?.durum === 'hesaplandi' && g.sayi !== null ? `${fmtInt(g.sayi)} kalem` : null,
            sub: gKilitli ? 'Termin sütunu gerekli' : g?.terminliAcik != null ? `${fmtInt(g.terminliAcik)} açık kalemden` : undefined,
          },
        ]}
      />
      <FirmadaPayi tesis={tesis} onOpen={onOpen} />
      <IlkBes
        baslik="İlk 5 tedarikçi"
        ad="tedarikçi"
        tesis={tesis}
        q={o.tedarikci}
        satir={(r) => {
          const sid = num(r.id)
          const ad = str(r.name) ?? (sid !== null ? `Tedarikçi #${sid}` : null)
          return sid !== null && sid > 0 && ad ? { key: sid, ad, tutar: num(r.total_spend), acik: () => onOpen({ kind: 'tedarikci', id: sid }) } : null
        }}
        onTumu={() => onTab('tedarikciler')}
      />
      <IlkBes
        baslik="İlk 5 ürün"
        ad="ürün"
        tesis={tesis}
        q={o.urun}
        satir={(r) => {
          const pid = num(r.product_id)
          const ad = str(r.name) ?? (pid !== null ? `Ürün #${pid}` : null)
          return pid !== null && pid > 0 && ad ? { key: pid, ad, tutar: num(r.total_spend), acik: () => onOpen({ kind: 'urun', id: pid }) } : null
        }}
        onTumu={() => onTab('urunler')}
      />
      <span>
        <Link className="dui-link" data-testid="tesis-siparislerde" to={{ pathname: '/siparisler', search: adres }}>
          Siparişler’de bu tesisle aç
        </Link>
      </span>
      {me.kapsamKisitli === true && <span data-testid="tesis-kapsam-notu">Kapsamınızdaki veriler. Tutarlar, paylar ve firma toplamı yalnız yetkili olduğunuz kalemlerden hesaplanır.</span>}
    </div>
  )
}

/** Firmanın harcamasında bu tesis. Atanmamış = firma toplamı − tesislerin toplamı; eksiye düşerse yazılmaz. */
function FirmadaPayi({ tesis, onOpen }: { tesis: TesisOzeti; onOpen: OnOpen }) {
  const ck = useCekmeceKapsami()
  const { satirlar } = useTesis(tesis.id)
  const fq = useApiGetWithBasis('/api/analytics/companies', kapsamParametresi(ck ? { ...ck, firma: null } : ck))
  const firma = fq.data ? (parseFirmalar(fq.data.data).find((f) => f.id === tesis.firmaId) ?? null) : null
  const toplam = firma?.spend ?? null
  if (fq.isPending) return <Skeleton layout="kart" label="Firma payı yükleniyor" />
  if (toplam === null || toplam <= 0)
    return (
      <Card title="Firmada payı" gap="tight">
        <NoData />
      </Card>
    )
  const kardes = satirlar.filter((t) => t.firmaId === tesis.firmaId && t.harcama !== null).sort((a, b) => (b.harcama ?? 0) - (a.harcama ?? 0))
  const ilk = kardes.slice(0, ILK_N)
  const gorunen = ilk.some((t) => t.id === tesis.id) || tesis.harcama === null ? ilk : [...ilk.slice(0, ILK_N - 1), tesis]
  const atanmamis = toplam - kardes.reduce((a, t) => a + (t.harcama ?? 0), 0)
  const payMetni = (v: number) => `${tlMetni(v)} · ${fmtPct((v / toplam) * 100)}`
  return (
    <Card title="Firmada payı" sub={<>harcama, toplam <span className="dui-num">{tlMetni(toplam)}</span></>} gap="tight">
      <div className="dui-stack" data-testid="tesis-paylar">
        {gorunen.map((t) => (
          <HBar
            key={t.id}
            label={t.id === tesis.id ? <strong>{t.ad}</strong> : <EntityLink className="dui-truncate" title={t.ad} onOpen={() => onOpen({ kind: 'tesis', id: t.id })}>{t.ad}</EntityLink>}
            value={t.harcama}
            max={toplam}
            valueText={t.harcama === null ? 'veri yok' : payMetni(t.harcama)}
          />
        ))}
        {atanmamis >= 1 && <HBar label={TESIS_ATANMAMIS} value={atanmamis} max={toplam} valueText={payMetni(atanmamis)} />}
      </div>
    </Card>
  )
}

interface IlkBesSatiri {
  key: number
  ad: string
  tutar: number | null
  acik: () => void
}

/** Pay bu tesisin harcamasına göre, tutarların kendisi kalem düzeyinde süzülmüş uçtan. */
function IlkBes({ baslik, ad, tesis, q, satir, onTumu }: {
  baslik: string
  ad: string
  tesis: TesisOzeti
  q: { isPending: boolean; isError: boolean; error: unknown; data: unknown; refetch: () => unknown }
  satir: (r: Record<string, unknown>) => IlkBesSatiri | null
  onTumu: () => void
}) {
  if (q.isPending) return <Skeleton layout="kart" label={`${baslik} yükleniyor`} />
  if (q.isError) return <ErrorState title={`${baslik} alınamadı`} message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
  const o = obj(q.data)
  const satirlar = arr(o?.data).flatMap((r) => satir(r) ?? [])
  const toplam = num(o?.total)
  const harcama = tesis.harcama
  const pay = (v: number | null) => (v === null || harcama === null || harcama <= 0 ? null : (v / harcama) * 100)
  const enCok = Math.max(0, ...satirlar.map((s) => s.tutar ?? 0))
  const ilkToplam = satirlar.reduce((a, s) => a + (s.tutar ?? 0), 0)
  const ilkPay = pay(ilkToplam)
  return (
    <Card
      title={baslik}
      sub={toplam === null ? undefined : <>{ilkPay === null ? '' : `harcamanın ${fmtPct(ilkPay)} kadarı · `}<span className="dui-num">{fmtInt(toplam)}</span> {ad} içinde</>}
      gap="tight"
    >
      {satirlar.length === 0 ? (
        <NoData />
      ) : (
        <div className="dui-stack" data-testid={`tesis-ilk-${ad}`}>
          {satirlar.map((s, i) => (
            <HBar
              key={s.key}
              label={<EntityLink className="dui-truncate" onOpen={s.acik} title={s.ad}>{`${i + 1}. ${s.ad}`}</EntityLink>}
              value={s.tutar}
              max={enCok}
              valueText={s.tutar === null ? 'veri yok' : [tlMetni(s.tutar), fmtPct(pay(s.tutar))].filter(Boolean).join(' · ')}
            />
          ))}
          <span>
            <button type="button" className="dui-link" onClick={onTumu}>
              Tümünü gör
            </button>
          </span>
        </div>
      )}
    </Card>
  )
}

// ═══ Liste sekmeleri ═══

interface TedSatiri {
  id: number
  ad: string
  harcama: number | null
}
interface UrunSatiri {
  id: number
  ad: string
  kalem: number | null
  harcama: number | null
}

function ListeHatasi({ baslik, q }: { baslik: string; q: { error: unknown; refetch: () => unknown } }) {
  return <ErrorState title={`${baslik} alınamadı`} message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
}

function TedarikcilerGovde({ tesis, onOpen }: { tesis: TesisOzeti; onOpen: OnOpen }) {
  const navigate = useNavigate()
  const ck = useCekmeceKapsami()
  const l = useSayfaliCekmeceListesi<TedSatiri>(
    ['tesis-tedarikciler', tesis.id, ck?.yil ?? null],
    async (limit, offset, signal) => {
      const query = { ...suzgecSorgusu(tesis.id, ck), page: Math.floor(offset / limit) + 1, page_size: limit, sort_by: 'total_spend', sort_dir: 'desc' }
      const o = obj(await apiGet('/api/suppliers/', { query }, signal))
      const rows = arr(o?.data).flatMap((r) => {
        const sid = num(r.id)
        return sid !== null && sid > 0 ? [{ id: sid, ad: str(r.name) ?? `Tedarikçi #${sid}`, harcama: num(r.total_spend) }] : []
      })
      return { rows, total: num(o?.total) }
    },
    SAYFA,
    SAYFA,
  )
  if (l.q.isPending) return <Skeleton layout="tablo" label="Tedarikçiler yükleniyor" />
  if (l.q.isError) return <ListeHatasi baslik="Tedarikçiler" q={l.q} />
  const cols: Column<TedSatiri>[] = [
    { key: 'ad', header: 'Tedarikçi', cell: (t) => <EntityLink className="dui-truncate" onOpen={() => onOpen({ kind: 'tedarikci', id: t.id })} title={t.ad}>{t.ad}</EntityLink>, text: (t) => t.ad, width: 'minmax(160px, 2fr)', phoneSlot: 'title' },
    { key: 'pay', header: 'Pay', tur: 'sayi', cell: (t) => (t.harcama !== null && tesis.harcama ? fmtPct((t.harcama / tesis.harcama) * 100) : <NoData />), compact: 'sub' },
    { key: 'harcama', header: 'Harcama · TL', tur: 'tutar', cell: (t) => fmtAmount(t.harcama) ?? <NoData />, phoneSlot: 'value', compact: 'value' },
  ]
  return (
    <TotalList
      title="Tedarikçiler"
      label="Tesisin tedarikçileri"
      info="Harcamaya göre azalan; tutar yalnız bu tesisin kalemlerinden, pay tesisin harcamasına göre. Satır → tedarikçi çekmecesi."
      rows={l.rows}
      total={l.total}
      columns={cols}
      rowKey={(t) => String(t.id)}
      mode="sekme"
      tabLabel="Tedarikçiler, bu tesisle"
      onLoadMore={l.dahasi}
      loading={l.q.isFetchingNextPage}
      onOpen={(t) => onOpen({ kind: 'tedarikci', id: t.id })}
      openLabel="Tedarikçi çekmecesini aç"
      onShowAll={() => navigate({ pathname: '/tedarikciler', search: cekmeceListeAdresi(ck, {}, [tesisSuzgeci(tesis.id)]) })}
      empty={<EmptyState kind="veri-yok" title="Tedarikçi kaydı yok" />}
    />
  )
}

function UrunlerGovde({ tesis, onOpen }: { tesis: TesisOzeti; onOpen: OnOpen }) {
  const navigate = useNavigate()
  const ck = useCekmeceKapsami()
  const l = useSayfaliCekmeceListesi<UrunSatiri>(
    ['tesis-urunler', tesis.id, ck?.yil ?? null],
    async (limit, offset, signal) => {
      const query = { ...suzgecSorgusu(tesis.id, ck), page: Math.floor(offset / limit) + 1, page_size: limit, sort_by: 'total_spend', sort_dir: 'desc' }
      const o = obj(await apiGet('/api/products/', { query }, signal))
      const rows = arr(o?.data).flatMap((r) => {
        const pid = num(r.product_id)
        return pid !== null && pid > 0 ? [{ id: pid, ad: str(r.name) ?? `Ürün #${pid}`, kalem: num(r.item_count), harcama: num(r.total_spend) }] : []
      })
      return { rows, total: num(o?.total) }
    },
    SAYFA,
    SAYFA,
  )
  if (l.q.isPending) return <Skeleton layout="tablo" label="Ürünler yükleniyor" />
  if (l.q.isError) return <ListeHatasi baslik="Ürünler" q={l.q} />
  const cols: Column<UrunSatiri>[] = [
    { key: 'ad', header: 'Ürün', cell: (u) => <EntityLink className="dui-truncate" onOpen={() => onOpen({ kind: 'urun', id: u.id })} title={u.ad}>{u.ad}</EntityLink>, text: (u) => u.ad, width: 'minmax(160px, 2fr)', phoneSlot: 'title' },
    { key: 'kalem', header: 'Kalem', tur: 'sayi', cell: (u) => fmtInt(u.kalem) ?? <NoData />, compact: 'sub' },
    { key: 'harcama', header: 'Harcama · TL', tur: 'tutar', cell: (u) => fmtAmount(u.harcama) ?? <NoData />, phoneSlot: 'value', compact: 'value' },
  ]
  return (
    <TotalList
      title="Ürünler"
      label="Tesisin ürünleri"
      info="Harcamaya göre azalan; tutar ve kalem yalnız bu tesisin kalemlerinden. Satır → ürün çekmecesi."
      rows={l.rows}
      total={l.total}
      columns={cols}
      rowKey={(u) => String(u.id)}
      mode="sekme"
      tabLabel="Ürünler, bu tesisle"
      onLoadMore={l.dahasi}
      loading={l.q.isFetchingNextPage}
      onOpen={(u) => onOpen({ kind: 'urun', id: u.id })}
      openLabel="Ürün çekmecesini aç"
      onShowAll={() => navigate({ pathname: '/urunler', search: cekmeceListeAdresi(ck, {}, [tesisSuzgeci(tesis.id)]) })}
      empty={<EmptyState kind="veri-yok" title="Ürün kaydı yok" />}
    />
  )
}

function SiparislerGovde({ tesis, onOpen }: { tesis: TesisOzeti; onOpen: OnOpen }) {
  const navigate = useNavigate()
  const ck = useCekmeceKapsami()
  const l = useSayfaliCekmeceListesi<OrderRow>(
    ['tesis-siparisler', tesis.id, ck?.yil ?? null],
    async (limit, offset, signal) => {
      const query = { ...suzgecSorgusu(tesis.id, ck), page: Math.floor(offset / limit) + 1, page_size: limit }
      const o = obj(await apiGet('/api/orders/', { query }, signal))
      return { rows: arr(o?.data).map(parseOrderRow).filter((x): x is OrderRow => x !== null), total: num(o?.total) }
    },
    SAYFA,
    SAYFA,
  )
  if (l.q.isPending) return <Skeleton layout="tablo" label="Siparişler yükleniyor" />
  if (l.q.isError) return <ListeHatasi baslik="Siparişler" q={l.q} />
  return (
    <TotalList
      title="Siparişler"
      label="Tesisin siparişleri"
      info="Sıra: tarih, yeni önce. Karışık siparişin tutarı yalnız bu tesisin kalemlerinden. Satır → sipariş çekmecesi."
      rows={l.rows}
      total={l.total}
      columns={siparisCols(onOpen, true)}
      rowKey={(r) => String(r.id)}
      mode="sekme"
      tabLabel="Siparişler, bu tesisle"
      onLoadMore={l.dahasi}
      loading={l.q.isFetchingNextPage}
      onOpen={(r) => onOpen({ kind: 'siparis', id: r.id })}
      openLabel="Sipariş çekmecesini aç"
      onShowAll={() => navigate({ pathname: '/siparisler', search: cekmeceListeAdresi(ck, {}, [tesisSuzgeci(tesis.id)]) })}
      empty={<EmptyState kind="veri-yok" title="Sipariş kaydı yok" />}
    />
  )
}

function GecikmisGovde({ tesis, onOpen }: { tesis: TesisOzeti; onOpen: OnOpen }) {
  const ck = useCekmeceKapsami()
  const o = useTesisOlculeri(tesis.id, true)
  const l = useSayfaliCekmeceListesi<GecikmisSatir>(
    ['tesis-gecikmis', tesis.id, ck?.yil ?? null],
    async (limit, offset, signal) => {
      const d = parseGecikmisKalem(await apiGet('/api/analiz/gecikmis-kalem', { query: { ...(ck?.yil != null ? { year: ck.yil } : {}), tesis_id: tesis.id, limit, offset } }, signal))
      return { rows: d?.satirlar ?? [], total: d?.sayi ?? null }
    },
    SAYFA,
    SAYFA,
  )
  if (o.gecikmis?.durum === 'kilitli')
    return (
      <EmptyState kind="veri-yok" title="Gecikme hesaplanamaz">
        Termin ya da teslim sütunu yüklenince hesaplanır.
      </EmptyState>
    )
  if (l.q.isPending) return <Skeleton layout="tablo" label="Gecikmiş kalemler yükleniyor" />
  if (l.q.isError) return <ListeHatasi baslik="Gecikmiş kalemler" q={l.q} />
  return (
    <TotalList
      title="Gecikmiş kalemler"
      label="Tesisin gecikmiş kalemleri"
      info="Termini geçmiş, teslimi tamamlanmamış kalemler. Satır → kalem çekmecesi."
      rows={l.rows}
      total={l.total}
      columns={gecikmisSutunlari(true)}
      rowKey={(r) => String(r.itemId)}
      mode="sekme"
      tabLabel="Gecikmiş kalemler, bu tesisle"
      onLoadMore={l.dahasi}
      loading={l.q.isFetchingNextPage}
      onOpen={(r) => onOpen({ kind: 'kalem', id: r.itemId })}
      openLabel="Kalem çekmecesini aç"
      empty={<EmptyState kind="veri-yok" title="Gecikmiş kalem yok" />}
    />
  )
}

export function TesisCekmecesi({ id, tab, onOpen, onTab }: { id: number; tab: string; onOpen: OnOpen; onTab: (t: string) => void }) {
  return (
    <TesisKapisi id={id}>
      {(t) => {
        switch (tab) {
          case 'tedarikciler':
            return <TedarikcilerGovde tesis={t} onOpen={onOpen} />
          case 'urunler':
            return <UrunlerGovde tesis={t} onOpen={onOpen} />
          case 'siparisler':
            return <SiparislerGovde tesis={t} onOpen={onOpen} />
          case 'gecikmis':
            return <GecikmisGovde tesis={t} onOpen={onOpen} />
          default:
            return <TesisOzetGovde tesis={t} onOpen={onOpen} onTab={onTab} />
        }
      }}
    </TesisKapisi>
  )
}
