import { useContext, useState } from 'react'
import { useNavigate } from 'react-router'
import { useApiGet } from '../api/query'
import { kapsamli, useCekmeceKapsami } from './cekmeceYoneticisi'
import { errorCode, errorText } from '../components/ErrorBox'
import { Button, DataTable, EmptyState, ErrorState, LinkButton, Metric, NoData, NoticeCard, Skeleton, fmtAmount, fmtAnlamli, fmtDate, fmtInt, fmtOne, fmtPct, fmtSayi, type Column } from '../ui'
import { apiGet } from '../api/client'
import { useSayfaliCekmeceListesi } from './TedarikciCekmece'
import { FiltreliTablo, useIstemciTabloFiltresi, type IstemciFiltreSutunu } from '../ui/TabloFiltre'
import { num, str } from '../pages/satinalma/veri'
import { TESIS_SUTUNU, tesisKolonu, tesisMetni } from '../pages/satinalma/tabloFiltreBag'
import { useTesisKapisi } from '../shell/filters'
import type { DrawerRef } from './drawerState'
import { UrunFiyatGecmisi } from './UrunFiyat'
import { IcgoruBolumu, OzetVurgulari, URUN_VURGU, useIcgoru, useOzetVurgulari, vurguTonu, type IcgoruAction } from './Icgoru'
import { MeContext } from '../auth/MeContext'
import { KategoriAta } from '../pages/ayarlar/Kategoriler'
import { aralikMetni } from '../pages/urunler/TarihAraligi'

type OnOpen = (r: DrawerRef) => void
type Row = Record<string, unknown>

function rows(v: unknown): Row[] {
  return Array.isArray(v) ? v.filter((x): x is Row => !!x && typeof x === 'object') : []
}
/** Tedarikçi karşılaştırması satırları tedarikçi × para birimidir (X6): tedarikçi sayısı ayrı kimliklerden sayılır. */
export function tedarikciSayisi(v: unknown): number {
  return new Set(rows(v).map((r) => (pid(r.supplier_id) ?? `yok:${String(r.supplier_name ?? '')}`))).size
}
/**
 * Tur 90 (KAPI): çekmecenin "Tedarikçi" sayısı şirket genelinden (yetki dahilinde) — alan süzgeci varken sunucu
 * `supplier_count` verir (Ürünler satırıyla aynı hesap); süzgeç yalnız tedarikçi LİSTESİNİ daraltır. Yoksa listedeki sayı.
 */
export function cekmeceTedarikciSayisi(d: Row): number {
  return num(d.supplier_count) ?? tedarikciSayisi(d.supplier_comparison)
}
/** Tedarikçi sayısının dayanak metni (sunucu basis.tedarikci_sayisi_kurali); gelmezse null — uydurulmaz. */
export function tedarikciSayisiKurali(d: Row): string | null {
  const b = d.basis
  return b && typeof b === 'object' ? str((b as Row).tedarikci_sayisi_kurali) : null
}
function pid(v: unknown): number | null {
  return typeof v === 'number' && Number.isInteger(v) && v > 0 ? v : null
}

export function ProductBody({ id, tab, onOpen }: { id: number; tab: string; onOpen: OnOpen }) {
  const navigate = useNavigate()
  if (tab === 'icgoru') {
    const onAction = (a: IcgoruAction) => {
      // ürün bağlamında teklif eylemi ürün kimliği taşır; Teklifler ekranı ürün süzgeci almıyor → ekrana gider
      if (a.ekran === 'teklifler') navigate({ pathname: '/teklifler' })
      else if (!(a.ekran === 'urun' && a.id === id)) onOpen({ kind: a.ekran, id: a.id })
    }
    return <IcgoruBolumu tur="urun" id={id} onAction={onAction} />
  }
  return <ProductDetailBody id={id} tab={tab} onOpen={onOpen} />
}

function ProductDetailBody({ id, tab, onOpen }: { id: number; tab: string; onOpen: OnOpen }) {
  const ck = useCekmeceKapsami()
  const q = useApiGet('/api/analytics/product/{product_id}', kapsamli({ path: { product_id: id } }, ck))
  // Tur 40 R2: Ürünler'in tarih aralığıyla açıldıysa sayılar o aralıktan (sunucu bas/bit) — metin "tüm dönem" demez
  const donem = ck?.aralik ? aralikMetni(ck.aralik) : null
  // kritik durum tonları içgörü yanıtından (aynı sorgu); burada yeniden hesaplanmaz (Tur 6 K6)
  const vz = useOzetVurgulari('urun', id, URUN_VURGU)
  const yonetici = useContext(MeContext)?.role === 'admin'
  const [katAta, setKatAta] = useState(false)
  if (q.isPending) return <Skeleton layout="kart" label="Ürün yükleniyor" />
  if (q.isError)
    return (
      <ErrorState title="Ürün alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
    )
  const d = (q.data ?? {}) as Row
  const sup = rows(d.supplier_comparison)
  const supN = cekmeceTedarikciSayisi(d)
  const byYear = rows(d.spend_by_year)

  if (tab === 'tedarikciler') {
    const cols: Column<Row>[] = [
      { key: 'ad', header: 'Tedarikçi', cell: (r) => <span className="dui-truncate" title={str(r.supplier_name) ?? undefined}>{str(r.supplier_name) ?? '—'}</span>, width: 'minmax(160px, 2fr)', phoneSlot: 'title' },
      {
        key: 'ort',
        header: 'Ort. birim',
        // Tur 41 B: miktar ağırlıklı; satır = tedarikçi × para birimi × ölçü birimi
        cell: (r) => (num(r.avg_price) === null ? <NoData /> : `${fmtAnlamli(num(r.avg_price)) ?? ''} ${str(r.currency) ?? ''}${str(r.unit) ? ` / ${str(r.unit) ?? ''}` : ''}`.trim()),
        // farklı para birimleri karşılaştırılmaz: karışık listede fiyata göre sıralama kapalı
        ...(new Set(sup.map((r) => str(r.currency))).size <= 1 ? { sortValue: (r: Row) => num(r.avg_price) } : {}),
        tur: 'sayi',
        width: '120px',
        mono: true,
        phoneSlot: 'value',
      },
      { key: 'siparis', header: 'Sipariş', tur: 'sayi', cell: (r) => fmtInt(num(r.order_count)) ?? <NoData />, priority: 2 },
      { key: 'otif', header: 'Tam teslim', tur: 'sayi', cell: (r) => fmtPct(num(r.otif_pct)) ?? <NoData />, phoneSlot: 'badge' },
    ]
    return sup.length === 0 ? (
      <EmptyState kind="veri-yok" title="Tedarikçi kaydı yok" />
    ) : (
      <>
        <p className="dui-sentence__rule">
          Ortalama birim fiyat miktar ağırlıklıdır, aynı ürün, aynı para birimi ve aynı ölçü biriminde; birden çok para birimi ya da birimle alınan tedarikçi
          her biri için ayrı satırdır, farklı para birimleri karşılaştırılmaz ve çevrilmiş ortak ortalama yoktur. Satır → tedarikçi çekmecesi.
        </p>
        <DataTable
          rows={sup}
          columns={cols}
          rowKey={(r) => `${String(r.supplier_id)}-${str(r.currency) ?? ''}-${str(r.unit) ?? ''}`}
          label="Ürünün tedarikçileri"
          minWidth={440}
          onOpen={(r) => {
            const s = pid(r.supplier_id)
            if (s !== null) onOpen({ kind: 'tedarikci', id: s })
          }}
        />
      </>
    )
  }
  if (tab === 'siparisler') return <UrunSiparisleri id={id} onOpen={onOpen} />
  if (tab === 'fiyat') return <UrunFiyatGecmisi id={id} onOpen={onOpen} />
  const total = byYear.reduce<number | null>((a, r) => (num(r.total_spend) === null ? a : (a ?? 0) + (num(r.total_spend) as number)), null)
  const orders = byYear.reduce<number | null>((a, r) => (num(r.order_count) === null ? a : (a ?? 0) + (num(r.order_count) as number)), null)
  return (
    <>
      <div className="dui-grid-3">
        <Metric label="Harcama" value={fmtAmount(total)} sub={donem ? `Dönem: ${donem} · TL karşılığı` : 'tüm dönem · TL karşılığı'} />
        <Metric label="Sipariş" value={fmtInt(orders)} />
        {/* "tek kaynak" bir KURALDIR (pencere, sipariş ve harcama eşiği — sunucu); tek satır tedarikçi sayısı onu iddia etmez */}
        <Metric label="Tedarikçi" tone={vurguTonu(vz.vurgular, 'tek_kaynak')} value={fmtInt(supN)} sub={supN === 1 ? (donem ? 'dönemde tek tedarikçi' : 'tüm dönemde tek tedarikçi') : undefined} />
      </div>
      <OzetVurgulari {...vz} />
      {donem ? (
        <NoticeCard kind="bilgi" title={`Dönem: ${donem}`}>
          Ürünler’deki tarih aralığıyla açıldı: harcama, sipariş ve tedarikçiler bu aralığın kalemlerinden (satırdaki tutarla aynı). En ucuz teklifle
          karşılaştırma Teklifler › Tasarruf bulucu’da (para birimi başına).
        </NoticeCard>
      ) : (
        <NoticeCard kind="bilgi" title="Bu uç firma/yıl süzgeci almaz">
          Ürün çekmecesi ürünün tüm dönemini gösterir. En ucuz teklifle karşılaştırma Teklifler › Tasarruf bulucu’da (para birimi başına).
        </NoticeCard>
      )}
      {/* Tur 18E4: tekli elle kategori atama — yalnız yönetici (sunucu da require_admin) */}
      {yonetici && (
        <>
          <div className="dui-toolbar">
            <Button icon="tag" onClick={() => setKatAta(true)} data-testid="urun-kategori-ata">
              Kategori ata
            </Button>
          </div>
          <KategoriAta open={katAta} ids={[id]} onClose={() => setKatAta(false)} />
        </>
      )}
    </>
  )
}

/** Tur 41 B: Siparişler sekmesi miktar hücresi — yuvarlamasız + birim (birim bilinmiyorsa yalnız sayı). */
export function urunSiparisMiktari(r: Row): string | null {
  const m = fmtSayi(num(r.quantity))
  return m === null ? null : `${m}${str(r.unit) ? ` ${str(r.unit) ?? ''}` : ''}`
}

const SIPARIS_ILK = 15
const SIPARIS_SAYFA = 50

/**
 * Tur 35-D — Ürün › Siparişler: sessiz kesme yok. Sayfalı uç /api/analytics/product/{id}/siparisler (ürün çekmecesiyle
 * aynı kapsam ve sıra): ilk 15, sona kaydırınca 50'şer; başlıkta "yüklenen / GERÇEK toplam".
 * Satır → sipariş çekmecesi; tedarikçi adı → tedarikçi çekmecesi.
 */
/** Tablo filtresi (Mesaj 30 karar 11): sütun başlıklarıyla aynı; süzme listenin TAMAMINDA (önce kalan sayfalar). */
const URUN_SIPARIS_FILTRE: IstemciFiltreSutunu<Row>[] = [
  { anahtar: 'no', ad: 'Sipariş', tur: 'metin', deger: (r) => str(r.order_no) },
  { anahtar: 'tarih', ad: 'Tarih', tur: 'tarih', deger: (r) => r.donem_tarihi ?? r.approval_date },
  { anahtar: 'ted', ad: 'Tedarikçi', tur: 'metin', deger: (r) => str(r.supplier_name) },
  { anahtar: 'birim', ad: 'Birim', tur: 'sayi', deger: (r) => num(r.unit_price) },
  { anahtar: 'firma', ad: 'Firma', tur: 'durum', deger: (r) => str(r.company_name) ?? str(r.company_code) },
  { anahtar: 'miktar', ad: 'Miktar', tur: 'sayi', deger: (r) => num(r.quantity) },
  { anahtar: 'tutar', ad: 'Tutar', tur: 'sayi', deger: (r) => num(r.amount_excl_tax) },
  { anahtar: 'durum', ad: 'Teslim / fatura', tur: 'metin', deger: (r) => `teslim ${str(r.delivery_status) ?? 'veri yok'} · fatura ${str(r.invoice_status) ?? 'veri yok'}` },
]

/** Tur 77: kapı açıkken tesis sütunu (görünür sütunlar filtre tanımından gelir). */
const URUN_SIPARIS_FILTRE_TESIS: IstemciFiltreSutunu<Row>[] = URUN_SIPARIS_FILTRE.flatMap((s) =>
  s.anahtar === 'firma' ? [s, { anahtar: TESIS_SUTUNU, ad: 'Tesis', tur: 'durum' as const, deger: (r: Row) => tesisMetni(r.tesis) }] : [s],
)

export function UrunSiparisleri({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const ck = useCekmeceKapsami()
  const veriTarihi = useIcgoru('urun', id).data?.referenceDate ?? undefined
  const tesisAcik = useTesisKapisi()
  const params = kapsamli({ path: { product_id: id } }, ck)
  const l = useSayfaliCekmeceListesi<Row>(
    // Tur 40 R2: aralık anahtarda — aralıklı ve aralıksız liste aynı önbelleği paylaşmaz
    ['urun-siparisler', id, ck?.yil ?? null, ck?.firma ?? null, ck?.aralik?.bas ?? null, ck?.aralik?.bit ?? null],
    async (limit, offset, signal) => {
      const o = (await apiGet('/api/analytics/product/{product_id}/siparisler', { ...params, query: { ...(params as { query?: object }).query, limit, offset } }, signal)) as Row | null
      return { rows: rows(o?.data), total: num(o?.total) }
    },
    SIPARIS_ILK,
    SIPARIS_SAYFA,
  )
  const tf = useIstemciTabloFiltresi({
    tablo: 'urun-siparisler',
    rows: l.rows,
    sutunlar: tesisAcik ? URUN_SIPARIS_FILTRE_TESIS : URUN_SIPARIS_FILTRE,
    // göreli tarih sunucunun veri tarihine göre: ürün içgörüsü aynı kapsamla `basis.reference_date` verir (Özet'te yüklü)
    ref: veriTarihi,
    tamYuklu: !l.q.hasNextPage,
    tumunuYukle: l.tumu,
    toplamSatir: l.total,
    toplamMetni: 'toplam yok (tutar sipariş para biriminde)',
  })
  if (l.q.isPending) return <Skeleton layout="tablo" label="Siparişler yükleniyor" />
  if (l.q.isError)
    return (
      <ErrorState title="Siparişler alınamadı" message={errorText(l.q.error)} code={errorCode(l.q.error)} onRetry={() => void l.q.refetch()} />
    )
  if (l.rows.length === 0) return <EmptyState kind="veri-yok" title="Sipariş kaydı yok" />
  const cols: Column<Row>[] = [
    { key: 'no', header: 'Sipariş', cell: (r) => str(r.order_no) ?? '—', width: '120px', mono: true, phoneSlot: 'meta' },
    { key: 'tarih', header: 'Tarih', tur: 'tarih', cell: (r) => fmtDate(r.donem_tarihi ?? r.approval_date) ?? <NoData />, priority: 2 },
    {
      key: 'ted',
      header: 'Tedarikçi',
      cell: (r) => {
        const s = pid(r.supplier_id)
        const ad = str(r.supplier_name)
        return s !== null ? (
          // satır tıklaması (sipariş) bağlantıyı yutmasın — SonAlimHucre ile aynı kalıp
          <span onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()} role="presentation">
            <LinkButton onClick={() => onOpen({ kind: 'tedarikci', id: s })} title="Tedarikçi çekmecesini aç">
              {ad ?? `Tedarikçi #${s}`}
            </LinkButton>
          </span>
        ) : (
          <span className="dui-truncate" title={ad ?? undefined}>{ad ?? '—'}</span>
        )
      },
      width: 'minmax(140px, 2fr)',
      phoneSlot: 'title',
    },
    { key: 'birim', header: 'Birim', tur: 'sayi', cell: (r) => (num(r.unit_price) === null ? <NoData /> : `${fmtAnlamli(num(r.unit_price))} ${str(r.currency) ?? ''}`.trim()), phoneSlot: 'value' },
    // Tur 36-C (Mesaj 25 r2): firma, miktar, tutar, teslim/fatura durumu — uç zaten gönderiyordu (CEKMECE-ENVANTER)
    // Tur 38: firma ADI (Kod sözlüğü; yoksa kod), kod ipucunda
    { key: 'firma', header: 'Firma', cell: (r) => (str(r.company_name) ?? str(r.company_code)) !== null ? <span className="dui-truncate" title={str(r.company_code) ?? undefined}>{str(r.company_name) ?? str(r.company_code)}</span> : <NoData />, width: '110px', priority: 2 },
    ...(tesisAcik ? [tesisKolonu<Row>((r) => r.tesis)] : []),
    // Tur 41 B: miktar yuvarlanmaz (2,5 KG "3" olmaz) + ölçü birimi (sunucu BIRIM_KURALI; bilinmiyorsa yazılmaz)
    { key: 'miktar', header: 'Miktar', tur: 'sayi', cell: (r) => urunSiparisMiktari(r) ?? <NoData />, priority: 2 },
    { key: 'tutar', header: 'Tutar', tur: 'tutar', cell: (r) => (num(r.amount_excl_tax) === null ? <NoData /> : `${fmtOne(num(r.amount_excl_tax))} ${str(r.currency) ?? ''}`.trim()), priority: 2 },
    {
      key: 'durum',
      header: 'Teslim / fatura',
      cell: (r) => `teslim ${str(r.delivery_status) ?? 'veri yok'} · fatura ${str(r.invoice_status) ?? 'veri yok'}`,
      width: '170px',
      priority: 2,
    },
  ]
  return (
    <>
      <p className="dui-sentence__rule" data-testid="urun-siparis-sayac">
        Sipariş kalemleri · {fmtInt(l.rows.length)} / {l.total === null ? '—' : fmtInt(l.total)} · yeniden eskiye (aynı sipariş birden çok satırda görünebilir) · satır → sipariş
        çekmecesi{l.q.hasNextPage ? ' · kalanı kaydırınca yüklenir' : ''}
      </p>
      <div className="dui-tf-kucuk">
        <FiltreliTablo {...tf.denetim}>
          {(h) => (
            <DataTable
              rows={tf.filtreler.length ? tf.suzulmus : l.rows}
              columns={tf.gorunen.flatMap((k) => cols.filter((c) => c.key === k))}
              rowKey={(r) => String(r.item_id ?? `${String(r.id)}-${str(r.order_no) ?? ''}`)}
              label="Ürünün sipariş kalemleri"
              minWidth={480}
              onOpen={(r) => {
                const o = pid(r.id)
                if (o !== null) onOpen({ kind: 'siparis', id: o })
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
            {`Sonraki ${fmtInt(Math.min(SIPARIS_SAYFA, (l.total ?? 0) - l.rows.length))} kalemi yükle`}
          </Button>
        </span>
      )}
    </>
  )
}
