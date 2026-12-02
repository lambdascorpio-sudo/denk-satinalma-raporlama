import type { ReactNode } from 'react'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { useApiGet } from '../api/query'
import { apiGet } from '../api/client'
import { useSayfaliCekmeceListesi } from './TedarikciCekmece'
import { FiltreliTotalList, type TotalListFiltresi } from '../ui/TotalList'
import { FiltreliDataTable } from '../pages/satinalma/tabloFiltreBag'
import { filtreliListeAdresi, kapsamli, useCekmeceKapsami } from './cekmeceYoneticisi'
import { errorCode, errorText } from '../components/ErrorBox'
import {
  Bilgi,
  Button,
  Card,
  Chip,
  EmptyState,
  EntityLink,
  ErrorState,
  HBar,
  LedgerSection,
  LinkButton,
  Metric,
  MetricStrip,
  NoData,
  NoticeCard,
  SectionHead,
  Skeleton,
  StatusBadge,
  daysBetween,
  fmtAmount,
  fmtDate,
  fmtDec,
  fmtInt,
  fmtOne,
  fmtPct,
  neededDigits,
  type Column,
  fmtAnlamli,
} from '../ui'
import { DegisimHucre, OrderStateBadge, SonAlimHucre } from '../pages/SiparislerPage'
import { useKodAdi } from '../pages/ayarlar/sozlukAdi'
import { VeriYetkisiKapsamDisi, useKapsamDisi } from '../pages/mobil/FirmaYetkisi'
import { TesisNotu } from '../shell/SuzgecKapsami'
import {
  countOk,
  ilkUcArtiN,
  kdvDahilToplam,
  orderState,
  parseOrderDetail,
  parseOrderProcess,
  priceDeviation,
  type OrderDetail,
  type OrderState,
  type OrderItem,
  type OrderProcess,
  type SonAlimOzeti,
  type Quote,
} from '../pages/satinalma/veri'
import type { DrawerRef } from './drawerState'
import { SiparisOnayAkisi, SurecZamanCizelgesi, parseSurec } from './SiparisSurec'
import { SiparisNakliye, parseSiparisNakliye } from './SiparisNakliye'
import { IcgoruBolumu, OzetVurgulari, SIPARIS_VURGU, TON_ROZET, useIcgoru, useOzetVurgulari, vurguTonu, type IcgoruAction, type IcgoruYanit } from './Icgoru'
import { dugmeDurumu, parseTeklifKarsilastirma, teklifPopup } from './teklifKarsilastirmaVeri'

type OnOpen = (r: DrawerRef) => void

export const ORDER_DRAWER_TABS = ['icgoru', 'ozet', 'surec', 'karne', 'teklifler', 'kalemler'] as const

/** Sipariş ham yanıtındaki firma kimliği (OrderDetail'de yok; firma çekmecesi için). */
export function orderCompanyId(data: unknown): number | null {
  const v = (data as { order?: { company_id?: unknown } } | null | undefined)?.order?.company_id
  return typeof v === 'number' && Number.isInteger(v) && v > 0 ? v : null
}

/**
 * Başlık durumu (Tur 6 takip): gecikme ve teslim bekleme SUNUCUDAN — içgörünün `acik_kalem` satırı (eşik Ayarlar'daki
 * gecikme eşiği; yaş veri tarihine göre). Tarayıcıda yaş/eşik hesabı YOK. Açık kalem yoksa fatura durumu kalem
 * durumlarından okunur (eşiksiz, hesap yok). İçgörü yüklenmeden rozet yok; alınamazsa / hesaplanamazsa "durum yok".
 */
export function siparisBaslikDurumu(o: OrderDetail, ic: IcgoruYanit | null, hata: boolean): OrderState | null {
  if (hata) return { kind: 'veri-yok' }
  if (!ic) return null
  const r = ic.rows.find((x) => x.key === 'acik_kalem')
  if (!r || r.status !== 'hesaplandi') return { kind: 'veri-yok' }
  // yaş = sunucunun HAM değeri (gün); ekrandaki büyük sayı TRY etkisi olabilir, o kullanılmaz
  const ham = ic.hamDeger.get('acik_kalem')
  const gun = ham && ham.unit === 'gün' && typeof ham.value === 'number' ? ham.value : null
  if (r.tone === 'kotu' && gun !== null) return { kind: 'gecikmis', days: gun }
  if (r.tone !== 'iyi') return { kind: 'teslim-bekliyor', days: gun }
  // açık kalem yok (sunucu: gerçek sıfır) → yalnız fatura durumu; orderState teslim tamamken yaş hesaplamaz
  return orderState({ delivery: ['OK'], invoice: o.items.map((i) => i.invoice ?? '').filter(Boolean), date: null })
}

/** Sipariş çekmecesinin başlık altı: sipariş no · tedarikçi (yığına açar) · firma · tarih · durum. */
export function OrderSub({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const q = useApiGet('/api/orders/{order_id}', { path: { order_id: id } })
  const icgoru = useIcgoru('siparis', id)
  const o = q.data ? parseOrderDetail(q.data) : null
  if (!o) return null
  const cid = orderCompanyId(q.data)
  const st = siparisBaslikDurumu(o, icgoru.data, icgoru.q.isError)
  return (
    <span className="dui-stack">
      <span>
        {o.orderNo && (
          <>
            <span className="dui-num" data-testid="baslik-siparis-no">
              Sipariş no {o.orderNo}
            </span>
            {' · '}
          </>
        )}
        {o.supplierId !== null && o.supplier ? (
          <LinkButton onClick={() => onOpen({ kind: 'tedarikci', id: o.supplierId as number })} title="Tedarikçi çekmecesini aç">
            {o.supplier}
          </LinkButton>
        ) : (
          (o.supplier ?? <NoData />)
        )}
        {o.company && ' · '}
        {o.company &&
          (cid !== null ? (
            <LinkButton onClick={() => onOpen({ kind: 'firma', id: cid })} title="Firma çekmecesini aç">
              {o.company}
            </LinkButton>
          ) : (
            o.company
          ))}
        {o.donemDate && ` · ${fmtDate(o.donemDate)}`}
      </span>
      <span>
        {st?.kind === 'gecikmis' ? (
          // başlık rozeti = Dikkat listesindeki gecikme ile AYNI ton (sunucunun acik_kalem tonu; çekmecede en çok 2 ton)
          <span data-vurgu="acik_kalem" data-tone="kotu" data-durum="renkli" data-testid="baslik-vurgu">
            <StatusBadge kind={TON_ROZET.kotu ?? 'tehlike'} icon="clock">
              gecikmiş · {fmtInt(st.days)} gün
            </StatusBadge>
          </span>
        ) : (
          st && <OrderStateBadge state={st} />
        )}
      </span>
    </span>
  )
}

export function OrderBody({ id, tab, onOpen, onTab }: { id: number; tab: string; onOpen: OnOpen; onTab: (tab: string) => void }) {
  if (tab === 'icgoru') {
    const onAction = (a: IcgoruAction) => {
      // teklif eylemi bu siparişin Teklifler sekmesidir; kendi kaydına dönen eylem sekme değiştirir
      if (a.ekran === 'teklifler') onTab('teklifler')
      else if (a.ekran === 'siparis' && a.id === id) onTab('ozet')
      else onOpen({ kind: a.ekran, id: a.id })
    }
    return <IcgoruBolumu tur="siparis" id={id} onAction={onAction} />
  }
  return <OrderDetailBody id={id} tab={tab} onOpen={onOpen} />
}

function OrderDetailBody({ id, tab, onOpen }: { id: number; tab: string; onOpen: OnOpen }) {
  const dq = useApiGet('/api/orders/{order_id}', { path: { order_id: id } })
  const pq = useApiGet('/api/orders/{order_id}/process', { path: { order_id: id } })
  if (dq.isPending) return <Skeleton layout="kart" label="Sipariş yükleniyor" />
  if (dq.isError)
    return (
      <ErrorState title="Sipariş alınamadı" message={errorText(dq.error)} code={errorCode(dq.error)} onRetry={() => void dq.refetch()} />
    )
  const parsed = parseOrderDetail(dq.data)
  if (!parsed) return <EmptyState kind="veri-yok" title="Sipariş kaydı okunamadı" />
  const o: OrderView = { ...parsed, companyId: orderCompanyId(dq.data) }
  const proc = pq.data ? parseOrderProcess(pq.data) : null
  const procState: ReactNode = pq.isPending ? (
    <Skeleton layout="satirlar" satir={3} label="Süreç yükleniyor" />
  ) : pq.isError ? (
    <ErrorState title="Süreç bilgisi alınamadı" message={errorText(pq.error)} code={errorCode(pq.error)} onRetry={() => void pq.refetch()} />
  ) : null

  switch (tab) {
    case 'surec':
      return proc ? <Surec id={id} o={o} p={proc} raw={pq.data} /> : procState
    case 'karne':
      return <Karne o={o} onOpen={onOpen} />
    case 'teklifler':
      return proc ? <Teklifler id={id} o={o} quotes={proc.quotes} diger={proc.digerQuotes} onOpen={onOpen} /> : procState
    case 'kalemler':
      return <Kalemler o={o} p={proc} onOpen={onOpen} />
    default:
      return <Ozet id={id} o={o} p={proc} onOpen={onOpen} />
  }
}

type OrderView = OrderDetail & { companyId: number | null }

function money(v: number | null, cur: string | null): string | null {
  const s = fmtAmount(v)
  return s === null ? null : `${s} ${cur ?? ''}`.trim()
}

function Ozet({ id, o, p, onOpen }: { id: number; o: OrderView; p: OrderProcess | null; onOpen: OnOpen }) {
  const total = o.items.reduce<number | null>((a, i) => (i.amount === null ? a : (a ?? 0) + i.amount), null)
  const kodAdi = useKodAdi() // kod sözlüğü (Tur 5 F): "Ad · KOD", ad yoksa ham kod
  const del = countOk(o.items, 'delivery')
  const inv = countOk(o.items, 'invoice')
  const age = o.refDate ? daysBetween(o.donemDate, o.refDate) : null
  const matched = [total !== null, del.known > 0 && del.ok === del.total, inv.known > 0 && inv.ok === inv.total].filter(Boolean).length
  // kritik durum tonları içgörü yanıtından (aynı sorgu); burada yeniden hesaplanmaz (Tur 6 K6)
  const vz = useOzetVurgulari('siparis', id, SIPARIS_VURGU)
  const navigate = useNavigate()
  return (
    <>
      <TesisNotu kayitKismi={o.kismi} />
      <div className="dui-grid-3">
        <Metric label="Harcama" value={money(total, o.currency)} sub="KDV hariç · kur çevrimsiz" />
        <Metric label="Teslim" value={del.known ? `${del.ok} / ${del.known}` : null} sub={`kalem${del.known < del.total ? ` · ${del.total - del.known} durumsuz` : ''}`} />
        <Metric label="Fatura" value={inv.known ? `${inv.ok} / ${inv.known}` : null} sub={`kalem${inv.known < inv.total ? ` · ${inv.total - inv.known} durumsuz` : ''}`} />
        <Metric
          label="Ödeme"
          value={kodAdi('odeme_yontemi', o.paymentMethod) ?? kodAdi('odeme_kosulu', o.paymentTerms)}
          sub={o.paymentMethod && o.paymentTerms ? (kodAdi('odeme_kosulu', o.paymentTerms) ?? undefined) : undefined}
        />
        <Metric label="Onaydan beri" tone={vurguTonu(vz.vurgular, 'acik_kalem')} value={age === null ? null : `${fmtInt(age)} gün`} sub={o.refDate ? `veri tarihine göre (${fmtDate(o.refDate)})` : "veri tarihi yok"} />
        <Metric label="Kalem" value={fmtInt(o.items.length)} />
      </div>
      <OzetVurgulari {...vz} />
      <Card title="3’lü eşleşme" right={<span className="dui-qualifier">{matched} / 3 eşleşti</span>} gap="tight">
        <div className="dui-grid-3">
          <Metric label="Sipariş" value={money(total, o.currency)} sub={o.date ? 'onaylı' : 'onay tarihi yok'} />
          <Metric label="Teslim" value={del.known ? `${del.ok} / ${del.total}` : null} sub={del.ok === del.total && del.total > 0 ? 'kalem · tam' : 'kalem · bekliyor'} />
          <Metric label="Fatura" value={inv.known ? `${inv.ok} / ${inv.total}` : null} sub={inv.ok === inv.total && inv.total > 0 ? 'kalem · tam' : 'kalem · bekliyor'} />
        </div>
      </Card>
      <Card title="Sipariş bilgileri" gap="tight">
        <dl className="dui-kv">
          <dt>Tedarikçi</dt>
          <dd>
            {o.supplierId !== null && o.supplier ? (
              <LinkButton onClick={() => onOpen({ kind: 'tedarikci', id: o.supplierId as number })}>{o.supplier}</LinkButton>
            ) : (
              (o.supplier ?? <NoData />)
            )}
          </dd>
          <dt>Firma</dt>
          <dd>
            {o.company && o.companyId !== null ? (
              <LinkButton onClick={() => onOpen({ kind: 'firma', id: o.companyId as number })}>{o.company}</LinkButton>
            ) : (
              (o.company ?? <NoData />)
            )}
          </dd>
          <dt>Sipariş tipi</dt>
          <dd className="dui-num">{kodAdi('evrak_tipi', o.orderType) ?? <NoData />}</dd>
          <dt>Sipariş tarihi</dt>
          <dd className="dui-num">{fmtDate(o.orderDate) ?? <NoData />}</dd>
          <dt>Onay tarihi</dt>
          <dd className="dui-num">{fmtDate(o.date) ?? <NoData />}</dd>
          <dt>Talep tarihi</dt>
          <dd className="dui-num">{fmtDate(o.requestDate) ?? <NoData />}</dd>
          <dt>Para birimi</dt>
          <dd>
            {o.currency ?? <NoData />}
            {o.exchangeRate !== null && o.yerel === false && ` · kur ${fmtOne(o.exchangeRate)}`}
          </dd>
          <dt>Talep eden</dt>
          <dd>{o.requestor ?? <NoData />}</dd>
          {/* T12D: kalemlerdeki tüm talep no'ları (başlıktaki tek değer değil); çoksa ilk 3 + "+N", tamamı ipucunda */}
          <dt>Talep no</dt>
          <dd className="dui-num" title={o.talepNolari.length > 3 ? o.talepNolari.join(', ') : undefined}>
            {ilkUcArtiN(o.talepNolari) ?? <NoData />}
          </dd>
          <dt>Teklif no</dt>
          <dd className="dui-num">
            {o.rfqNo ? (
              <LinkButton onClick={() => navigate({ pathname: '/teklifler', search: `?ara=${encodeURIComponent(o.rfqNo as string)}` })} title="Teklifler ekranında bu teklif no ile ara">
                {o.rfqNo}
              </LinkButton>
            ) : (
              <NoData />
            )}
          </dd>
        </dl>
      </Card>
      {p && p.history.length > 0 && (
        <LedgerSection
          icon="clock"
          tone="muted"
          title="Bu tedarikçiyle son siparişler"
          total={`${fmtInt(p.history.length)} / ${fmtInt(p.historyTotal ?? p.history.length)}`}
          sub="tutarlar TL karşılığı (kur çevrimli) · satır → sipariş çekmecesi"
          items={p.history.map((h, i) => ({
            key: `${h.id ?? h.orderNo ?? i}`,
            primary: h.orderNo ?? '—',
            secondary: fmtDate(h.date) ?? undefined,
            value: fmtAmount(h.total) ?? <NoData />,
            ...(h.id !== null ? { onOpen: () => onOpen({ kind: 'siparis', id: h.id as number }) } : {}),
          }))}
        />
      )}
      {p && o.supplierId !== null && p.historyTotal !== null && p.historyTotal > p.history.length && (
        <span>
          <Button icon="layers" onClick={() => navigate({ pathname: '/siparisler', search: `?tedarikci=${o.supplierId}` })}>
            Tedarikçinin siparişlerini aç
          </Button>
        </span>
      )}
    </>
  )
}

function Surec({ id, o, p, raw }: { id: number; o: OrderDetail; p: OrderProcess; raw: unknown }) {
  const talepKapsamDisi = useKapsamDisi('talep') !== null
  const surec = parseSurec(raw)
  if (!surec) return <EmptyState kind="veri-yok" title="Süreç zaman çizelgesi alınamadı" />
  return (
    <>
      <SurecZamanCizelgesi surec={surec} firma={o.company} />
      <SiparisOnayAkisi id={id} />
      <p className="dui-sentence__rule">
        Talep:{' '}
        {p.requisitions.length
          ? `${fmtInt(p.requisitions.length)} bağlı talep`
          : talepKapsamDisi
            ? 'talep kayıtları veri yetkinizin dışında'
            : 'talep kaydı bu siparişe bağlı değil'}
        {o.talepNolari.length > 0 && ` · kalemlerdeki talep no (${fmtInt(o.talepNolari.length)}): ${ilkUcArtiN(o.talepNolari)}`}
        .
      </p>
    </>
  )
}

function Karne({ o, onOpen }: { o: OrderDetail; onOpen: OnOpen }) {
  const sid = o.supplierId
  const q = useApiGet('/api/suppliers/{supplier_id}/scorecard', kapsamli({ path: { supplier_id: sid ?? 0 } }, useCekmeceKapsami()), { enabled: sid !== null })
  if (sid === null) return <EmptyState kind="veri-yok" title="Siparişte tedarikçi yok" />
  if (q.isPending) return <Skeleton layout="satirlar" satir={3} label="Karne yükleniyor" />
  if (q.isError)
    return (
      <ErrorState title="Karne alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
    )
  const d = q.data as { scores?: Record<string, unknown> | null; basis?: Record<string, unknown> } | undefined
  const s = d?.scores ?? null
  const n = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : null)
  const b = d?.basis ?? {}
  return (
    <>
      <NoticeCard kind="bilgi" title="Sipariş düzeyinde karne hesaplanmıyor">
        Aşağıdaki puanlar tedarikçinin tüm siparişlerinden gelir ({fmtInt(n(b.item_count)) ?? '—'} kalem).{' '}
        <LinkButton onClick={() => onOpen({ kind: 'tedarikci', id: sid, tab: 'ozet' })}>5 boyutlu karne</LinkButton>
      </NoticeCard>
      {s === null ? (
        <EmptyState kind="veri-yok" title="Bu tedarikçi için karne verisi yok" />
      ) : (
        <div className="dui-stack">
          <HBar label="Tam teslim" value={n(s.delivery)} max={100} marks={[60, 80]} valueText={fmtInt(n(s.delivery))} note={`teslim durumu bilinen ${fmtInt(n(b.delivery_n)) ?? '—'} kalem`} />
          <HBar label="Fatura" value={n(s.invoice)} max={100} marks={[60, 80]} valueText={fmtInt(n(s.invoice))} note="faturası tam gelen kalem oranı" />
          <HBar label="Fiyat istikrarı" value={n(s.price_stability)} max={100} marks={[60, 80]} valueText={fmtInt(n(s.price_stability))} note="birim fiyat değişkenliği (tek fiyatta API 100 yazar)" />
        </div>
      )}
    </>
  )
}

/**
 * Teklif tablolarının filtre değerleri (Mesaj 30 karar 11): hücresi bağlantı/biçimli metin olan sütunlar ham değerden
 * filtrelenir (tarih göreli aralıkla, fiyat sayı); göreli tarih SUNUCUNUN veri tarihine göre (`refTarih` = basis).
 */
const TEKLIF_FILTRE = {
  turler: { tedarikci: 'metin', urun: 'metin', fiyat: 'sayi', tarih: 'tarih' },
  degerler: { tedarikci: (q: Quote) => q.supplier, urun: (q: Quote) => q.product, fiyat: (q: Quote) => q.price, tarih: (q: Quote) => q.date },
} as const
const QUOTE_COLS = (chosen: string | null, onOpen: OnOpen): Column<Quote>[] => [
  {
    key: 'tedarikci',
    header: 'Tedarikçi',
    cell: (q) => (
      <span className="dui-truncate" title={q.supplier ?? undefined}>
        {q.supplierId !== null ? (
          <LinkButton onClick={() => onOpen({ kind: 'tedarikci', id: q.supplierId as number })} title="Tedarikçi çekmecesini aç">
            {q.supplier ?? `Tedarikçi #${q.supplierId}`}
          </LinkButton>
        ) : (
          (q.supplier ?? '—')
        )}
        {chosen && q.supplier === chosen ? ' · seçilen' : ''}
      </span>
    ),
    sortValue: (q) => q.supplier,
    width: 'minmax(140px, 2fr)',
    phoneSlot: 'title',
  },
  {
    key: 'urun',
    header: 'Ürün',
    cell: (q) =>
      q.productId !== null ? (
        <LinkButton onClick={() => onOpen({ kind: 'urun', id: q.productId as number })} title="Ürün çekmecesini aç">
          {q.product ?? `Ürün #${q.productId}`}
        </LinkButton>
      ) : (
        <span className="dui-truncate" title={q.product ?? undefined}>{q.product ?? '—'}</span>
      ),
    width: 'minmax(120px, 2fr)',
    priority: 2,
  },
  {
    key: 'fiyat',
    header: 'Birim',
    // 0/boş fiyat "fiyat yok" (pano yalan söylemez; 0,0 yazmaz); küçük birim fiyat ihtiyaç kadar hane
    cell: (q) => (q.price === null ? <NoData>fiyat yok</NoData> : `${fmtAnlamli(q.price, neededDigits([q.price]))} ${q.currency ?? ''}`),
    sortValue: (q) => q.price,
    tur: 'tutar',
    width: '120px',
    mono: true,
    phoneSlot: 'value',
  },
  { key: 'tarih', header: 'Tarih', tur: 'tarih', cell: (q) => fmtDate(q.date) ?? <NoData />, priority: 3, phoneSlot: 'meta' },
]

/**
 * Teklifler sekmesi başlığı (Mesaj 20): "N teklif" + "Karşılaştırmayı göster" — karşılaştırılabilir teklif 2'den azsa
 * kapalı ve altında tek satır neden (sunucunun karşılaştırma ucundan; pop-up aynı yanıtı kullanır, tek istek).
 */
function TekliflerBasligi({ id, o, n }: { id: number; o: OrderDetail; n: number }) {
  const q = useApiGet('/api/orders/{order_id}/teklif-karsilastirma', { path: { order_id: id } })
  const d = q.data ? parseTeklifKarsilastirma(q.data) : null
  const dd = dugmeDurumu(d)
  const neden = q.isError ? 'Karşılaştırma bilgisi alınamadı' : dd.neden
  return (
    <div className="dui-stack" data-testid="teklifler-baslik">
      <div className="dui-toolbar">
        <Chip label={`${fmtInt(n)} teklif`} />
        <Button
          icon="columns-3"
          disabled={dd.kapali}
          aria-describedby={neden ? `tk-neden-${id}` : undefined}
          data-testid="karsilastirmayi-goster"
          onClick={(e) => teklifPopup.ac(id, `Teklif karşılaştırması · ${o.orderNo ?? id}`, e.currentTarget)}
        >
          Karşılaştırmayı göster
        </Button>
      </div>
      {neden && (
        <span className="dui-qualifier" id={`tk-neden-${id}`} data-testid="karsilastirma-neden">
          {neden}
        </span>
      )}
    </div>
  )
}

/**
 * Teklifler sekmesi (karar 2026-10-04): ana liste = "Karşılaştırmayı göster" pop-up'ıyla AYNI küme (sunucu tek yardımcı:
 * kalemle aynı firma + dahili no + ürün), kalem → fiyat sıralı, fiyatsız sonda. Aynı talepteki diğer ürünlerin
 * teklifleri altta katlanmış — veri kaybolmaz, karışmaz.
 */
function Teklifler({ id, o, quotes, diger, onOpen }: { id: number; o: OrderDetail; quotes: Quote[]; diger: Quote[]; onOpen: OnOpen }) {
  const kapsamDisi = useKapsamDisi('teklif')
  const [digerAcik, setDigerAcik] = useState(false)
  if (kapsamDisi) return <VeriYetkisiKapsamDisi tur="teklif" alanlar={kapsamDisi} />
  if (quotes.length === 0 && diger.length === 0)
    return (
      <EmptyState kind="veri-yok" title="Bu siparişe bağlı teklif kaydı yok">
        Teklifler sipariş teklif no ya da dahili talep no ile eşlenir; ikisinde de kayıt bulunamadı.
      </EmptyState>
    )
  return (
    <>
      {quotes.length > 0 ? (
        <>
          <TekliflerBasligi id={id} o={o} n={quotes.length} />
          <p className="dui-sentence__rule">
            Eşleşme: {o.rfqNo ? 'teklif no ya da kalemin dahili talep no' : 'kalemin dahili talep no'} · aynı firma · aynı ürün · ürüne, sonra fiyata göre sıralı (fiyatı olmayan sonda)
          </p>
          <FiltreliDataTable tablo="siparis-teklifler" {...TEKLIF_FILTRE} refTarih={o.refDate} rows={quotes} columns={QUOTE_COLS(o.supplier, onOpen)} rowKey={(q) => String(q.id)} label="Teklifler" minWidth={420} />
        </>
      ) : (
        <EmptyState kind="veri-yok" title="Sipariş kalemleriyle eşleşen teklif yok">
          Aynı talepteki teklifler siparişin kalemlerindeki ürünlerden başka ürünlere ait.
        </EmptyState>
      )}
      {diger.length > 0 && (
        <section data-testid="teklifler-diger">
          <SectionHead
            title={
              <Button icon={digerAcik ? 'chevron-down' : 'chevron-right'} onClick={() => setDigerAcik((v) => !v)} aria-expanded={digerAcik}>
                {`Aynı talepteki diğer ürünler (${fmtInt(diger.length)})`}
              </Button>
            }
          />
          {digerAcik && (
            <FiltreliDataTable
              tablo="siparis-teklifler-diger"
              {...TEKLIF_FILTRE}
              refTarih={o.refDate}
              rows={diger}
              columns={QUOTE_COLS(o.supplier, onOpen)}
              rowKey={(q) => String(q.id)}
              label="Aynı talepteki diğer ürünler"
              minWidth={420}
            />
          )}
        </section>
      )}
    </>
  )
}

function Kalemler({ o, p, onOpen }: { o: OrderDetail; p: OrderProcess | null; onOpen: OnOpen }) {
  const cols: Column<OrderItem>[] = [
    { key: 'urun', header: 'Ürün', cell: (i) => <span className="dui-truncate" title={i.product ?? undefined}>{i.product ?? <NoData />}</span>, sortValue: (i) => i.product, width: 'minmax(130px, 2fr)', phoneSlot: 'title' },
    {
      key: 'birim',
      header: 'Birim',
      cell: (i) => (i.unitPrice === null ? <NoData /> : fmtAnlamli(i.unitPrice, neededDigits([i.unitPrice, i.sonAlim.last?.price]))),
      sortValue: (i) => i.unitPrice,
      tur: 'sayi',
      width: '88px',
      mono: true,
      priority: 2,
    },
    {
      key: 'sonalim',
      header: 'Son alım',
      cell: (i) => <SonAlimHucre s={i.sonAlim} rowDate={o.donemDate} onOpenOrder={(id) => onOpen({ kind: 'siparis', id })} />,
      sortValue: (i) => i.sonAlim.last?.date ?? null,
      tur: 'sayi',
      width: '112px',
      priority: 2,
    },
    {
      key: 'degisim',
      header: 'Değişim',
      cell: (i) => <DegisimHucre s={i.sonAlim} />,
      sortValue: (i) => i.sonAlim.pct,
      tur: 'sayi',
      width: '92px',
      phoneSlot: 'badge',
    },
    { key: 'tutar', header: 'Tutar', tur: 'tutar', cell: (i) => (i.amount === null ? <NoData /> : `${fmtInt(i.amount)} ${o.currency ?? ''}`), sortValue: (i) => i.amount, phoneSlot: 'value' },
    { key: 'miktar', header: 'Miktar', tur: 'sayi', cell: (i) => (i.quantity === null ? <NoData /> : `${fmtOne(i.quantity)} ${i.unit ?? ''}`), priority: 2 },
    {
      key: 'sapma',
      header: 'Ortalamaya göre',
      cell: (i) => {
        const d = p ? priceDeviation(i, p.priceAvg) : null
        return d === null ? (
          <NoData />
        ) : (
          <span title="Ürünün tüm siparişlerdeki ortalama birim fiyatına göre. API ortalaması para birimi ayırmaz.">{fmtPct(d, { signed: true })}</span>
        )
      },
      tur: 'sayi',
      width: '76px',
      mono: true,
      priority: 3,
    },
    { key: 'durum', header: 'Teslim · fatura', cell: (i) => `${i.delivery ?? '—'} · ${i.invoice ?? '—'}`, width: '96px', phoneSlot: 'meta' },
  ]
  if (o.items.length === 0) return <EmptyState kind="veri-yok" title="Siparişte kalem yok" />
  return (
    <>
      <p className="dui-sentence__rule">
        Satıra tıklayınca kalem çekmecesi açılır (içgörü, ürün bağlantısı); son alım fiyatına tıklayınca önceki sipariş açılır. Değişim = son alıma göre (son alım · dönemden bağımsız:
        aynı firma, aynı ürün kodu + para birimi + ölçü birimi, aynı gün sayılmaz, o gün birden çok alım varsa miktar ağırlıklı ortalama; ±%2 nötr, sınır dahil); ilk alım: önceki alım yok; karşılaştırılmaz: farklı para birimi, farklı ölçü birimi ya da 10× şüphe. "Ortalamaya göre" ürün ortalamasına göre; ortalama para birimi ayırmadığı için
        yabancı paralı siparişlerde yorumlanmamalı.
      </p>
      <FiltreliDataTable
        tablo="siparis-kalemler"
        refTarih={o.refDate}
        turler={{ miktar: 'sayi', sapma: 'sayi' }}
        degerler={{ miktar: (i) => i.quantity, sapma: (i) => (p ? priceDeviation(i, p.priceAvg) : null) }}
        rows={o.items}
        columns={cols}
        rowKey={(i) => String(i.id)}
        label="Kalemler"
        minWidth={500}
        onOpen={(i) => onOpen({ kind: 'kalem', id: i.id })}
      />
      {o.sonAlimOzeti && <SonAlimToplami z={o.sonAlimOzeti} />}
    </>
  )
}

/** Kalemler toplam satırı (mesaj8 r3 K7; KAPI Tur 6 denetim düzeltmesi): TUTAR ağırlıklı değişim (miktar değil — farklı
 * ölçü birimleri karışmaz) + fark × miktar TL etkisi — yalnız karşılaştırılan kalemler; dışarıda kalan her grup sayılır
 * (0 sayılmaz). Ton liste ile aynı bant (DegisimHucre / Ürünler sapması). */
function SonAlimToplami({ z }: { z: SonAlimOzeti }) {
  const haric = [
    z.firstPurchase ? `ilk alım ${fmtInt(z.firstPurchase)}` : null,
    z.notComparable ? `karşılaştırılmaz ${fmtInt(z.notComparable)}` : null,
    z.noAmount ? `tutar yok ${fmtInt(z.noAmount)} (ortalamaya girmedi)` : null,
    z.noQuantity ? `miktar yok ${fmtInt(z.noQuantity)} (TL etkisine girmedi)` : null,
    z.noRate ? `kur yok ${fmtInt(z.noRate)} (TL etkisine girmedi)` : null,
    z.noData ? `veri yok ${fmtInt(z.noData)}` : null,
  ].filter(Boolean)
  const pct = z.weightedPct
  const ton = z.weightedTone
  const etki = z.impactTry
  return (
    <div className="dui-grid-4" data-testid="son-alim-toplami" title={z.rule ?? undefined}>
      <Metric label="Karşılaştırılan kalem" value={`${fmtInt(z.compared) ?? '—'} / ${fmtInt(z.total) ?? '—'}`} sub={haric.length ? `hariç: ${haric.join(' · ')}` : 'hariç kalem yok'} />
      <Metric
        label="Son alıma göre (tutar ağırlıklı)"
        value={pct === null ? null : <DegisimHucre s={{ last: null, pct, state: 'hesaplandi', reason: null, tone: ton, impactTry: null }} />}
      />
      <Metric
        label="Fark × miktar"
        value={etki === null ? null : `${etki > 0 ? '+' : etki < 0 ? '−' : ''}${fmtAmount(Math.abs(etki)) ?? ''} TL`}
        sub={etki === null ? 'kur/miktar yok' : `${fmtInt(z.impactItems) ?? '—'} kalemin toplamı`}
      />
    </div>
  )
}

// ═══ Tur 36-B · Mesaj 25 r2 — sipariş çekmecesi sekmeleri: Özet · Kalemler · Süreç · Teklifler · Tedarikçi geçmişi ═══

/** Sunucunun talep → sipariş olağan süresi (aynı tedarikçi + kategori medyanı; eşik katı Ayarlar'dan). */
export interface Olagan {
  gun: number | null
  /** Tur 36-B2: 'siparis_tarihi' | 'onay_tarihi' (dönem tarihi kuralı) */
  gunTarihi: string | null
  /** Tur 36-B2: negatif süre = tutarsız tarih (hesap dışı) */
  tutarsiz: boolean
  medyan: number | null
  kayit: number
  kapsam: string | null
  esikKat: number | null
  ton: 'dikkat' | 'notr'
  kural: string | null
}
export function parseOlagan(raw: unknown): Olagan | null {
  const o = (raw as { talep_siparis_olagan?: Record<string, unknown> } | null | undefined)?.talep_siparis_olagan
  if (!o || typeof o !== 'object') return null
  const n = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : null)
  const gun = n(o.gun)
  return {
    gun: gun !== null && gun >= 0 ? gun : null,
    gunTarihi: typeof o.gun_tarihi === 'string' ? o.gun_tarihi : null,
    tutarsiz: o.tutarsiz_tarih === true || (gun !== null && gun < 0),
    medyan: n(o.medyan),
    kayit: n(o.kayit) ?? 0,
    kapsam: typeof o.kapsam === 'string' ? o.kapsam : null,
    esikKat: n(o.esik_kat),
    ton: o.ton === 'dikkat' ? 'dikkat' : 'notr',
    kural: typeof o.kural === 'string' ? o.kural : null,
  }
}
/** İçgörü vurgu tonu → üst şerit işareti (renk yalnız 8 px işarette; iyi/nötr işaretsiz). */
export function seritIsareti(t: string | undefined): 'dikkat' | 'kotu' | undefined {
  return t === 'kotu' ? 'kotu' : t === 'dikkat' ? 'dikkat' : undefined
}
const OLAGAN_KAPSAM: Record<string, string> = { tedarikci_kategori: 'aynı tedarikçi ve kategori', tedarikci: 'aynı tedarikçi' }

/** Talep no → talep çekmecesi (kaydı görünmeyen no bağlantısız yazılır; sessiz düşürme yok). */
export function TalepNolari({ o, onOpen, enCok = 3 }: { o: OrderDetail; onOpen: OnOpen; enCok?: number }) {
  if (o.talepNolari.length === 0) return <NoData />
  // Tur 36-B2: eşleme sunucunun numara anahtarıyla kurduğu bağdan (kalemNolari) — ham metin karşılaştırması YOK
  const id = new Map(o.talepler.flatMap((t) => t.kalemNolari.map((no) => [no, t.id] as const)))
  const gorunen = o.talepNolari.slice(0, enCok)
  return (
    <span title={o.talepNolari.length > enCok ? o.talepNolari.join(', ') : undefined} data-testid="talep-nolari">
      {gorunen.map((no, i) => {
        const tid = id.get(no)
        return (
          <span key={no}>
            {i > 0 && ', '}
            {tid !== undefined ? (
              <EntityLink onOpen={() => onOpen({ kind: 'talep', id: tid })} title="Talep çekmecesini aç">
                {no}
              </EntityLink>
            ) : (
              no
            )}
          </span>
        )
      })}
      {o.talepNolari.length > enCok && ` +${fmtInt(o.talepNolari.length - enCok)}`}
    </span>
  )
}

function useSiparis(id: number) {
  const dq = useApiGet('/api/orders/{order_id}', { path: { order_id: id } })
  const pq = useApiGet('/api/orders/{order_id}/process', { path: { order_id: id } })
  const parsed = dq.data ? parseOrderDetail(dq.data) : null
  const o: OrderView | null = parsed ? { ...parsed, companyId: orderCompanyId(dq.data) } : null
  return { dq, pq, o, p: pq.data ? parseOrderProcess(pq.data) : null }
}

function SiparisDurumu({ s, children }: { s: ReturnType<typeof useSiparis>; children: (o: OrderView) => ReactNode }) {
  if (s.dq.isPending) return <Skeleton layout="kart" label="Sipariş yükleniyor" />
  if (s.dq.isError)
    return (
      <ErrorState title="Sipariş alınamadı" message={errorText(s.dq.error)} code={errorCode(s.dq.error)} onRetry={() => void s.dq.refetch()} />
    )
  if (!s.o) return <EmptyState kind="veri-yok" title="Sipariş kaydı okunamadı" />
  return <>{children(s.o)}</>
}

function SurecBekle({ s, children }: { s: ReturnType<typeof useSiparis>; children: (p: OrderProcess) => ReactNode }) {
  if (s.pq.isPending) return <Skeleton layout="satirlar" satir={3} label="Süreç yükleniyor" />
  if (s.pq.isError || !s.p)
    return (
      <ErrorState title="Süreç bilgisi alınamadı" message={errorText(s.pq.error)} code={errorCode(s.pq.error)} onRetry={() => void s.pq.refetch()} />
    )
  return <>{children(s.p)}</>
}

/** Özet (K3): kimlik · üst şerit · ana görsel (süreç zaman çizelgesi, talep → sipariş olağana göre) · Sekmelerde. */
export function SiparisOzet2({ id, onOpen, dizin }: { id: number; onOpen: OnOpen; dizin: ReactNode }) {
  const s = useSiparis(id)
  const kodAdi = useKodAdi()
  const navigate = useNavigate()
  // kritik durum tonları içgörü yanıtından (aynı sorgu); burada yeniden hesaplanmaz (Tur 6 K6)
  const vz = useOzetVurgulari('siparis', id, SIPARIS_VURGU)
  return (
    <SiparisDurumu s={s}>
      {(o) => {
        const total = o.items.reduce<number | null>((a, i) => (i.amount === null ? a : (a ?? 0) + i.amount), null)
        const kdv = kdvDahilToplam(o.items)
        const del = countOk(o.items, 'delivery')
        const inv = countOk(o.items, 'invoice')
        const z = o.sonAlimOzeti
        const ol = parseOlagan(s.pq.data)
        const surec = s.pq.data ? parseSurec(s.pq.data) : null
        const nakliye = parseSiparisNakliye(s.dq.data)
        return (
          <>
            <TesisNotu kayitKismi={o.kismi} />
            <MetricStrip
              label="Sipariş özeti"
              items={[
                { key: 'tutar', label: 'Tutar', value: fmtAmount(total), unit: o.currency ?? undefined, sub: 'KDV hariç' },
                { key: 'kalem', label: 'Kalem', value: fmtInt(o.items.length) },
                // açık kalem / gecikme tonu içgörüden (acik_kalem; eşik Ayarlar'da, yaş veri tarihine göre) — tarayıcı hesaplamaz
                {
                  key: 'teslim',
                  label: 'Teslim alınan',
                  value: del.known ? `${fmtInt(del.ok)} / ${fmtInt(del.total)}` : null,
                  sub: 'kalem',
                  info: del.known ? undefined : 'Açan sütun: teslim durumu',
                  mark: seritIsareti(vurguTonu(vz.vurgular, 'acik_kalem')),
                },
                { key: 'fatura', label: 'Faturalanan', value: inv.known ? `${fmtInt(inv.ok)} / ${fmtInt(inv.total)}` : null, sub: 'kalem', info: inv.known ? undefined : 'Açan sütun: fatura durumu' },
                {
                  key: 'sonalim',
                  label: 'Son alıma göre',
                  value: z && z.weightedPct !== null ? fmtPct(z.weightedPct, { signed: true }) : null,
                  sub: z ? `${fmtInt(z.compared) ?? '—'} / ${fmtInt(z.total) ?? '—'} kalem` : undefined,
                  mark: z?.weightedTone === 'yukari' || z?.weightedTone === 'sapan' ? 'dikkat' : undefined,
                },
                {
                  key: 'olagan',
                  label: 'Talepten siparişe',
                  value: ol === null || ol.gun === null ? null : fmtInt(ol.gun),
                  unit: 'gün',
                  sub: ol?.tutarsiz ? 'tutarsız tarih' : ol !== null && ol.medyan !== null ? `olağan ${fmtOne(ol.medyan)}` : 'olağan hesaplanmadı',
                  mark: ol?.ton === 'dikkat' ? 'dikkat' : undefined,
                  info: ol?.kural ?? undefined,
                },
              ]}
            />
            <OzetVurgulari {...vz} />
            <SectionHead title="Süreç zaman çizelgesi" info="talep → sipariş → onay → teslim → fatura; aralıklar firma medyanıyla" />
            {surec ? <SurecZamanCizelgesi surec={surec} firma={o.company} /> : s.pq.isPending ? <Skeleton layout="satirlar" satir={3} label="Süreç yükleniyor" /> : <EmptyState kind="veri-yok" title="Süreç zaman çizelgesi alınamadı" />}
            {ol && (
              <p className="dui-sentence__rule" data-testid="olagan-cumle" data-ton={ol.ton}>
                Talepten siparişe <span className="dui-num">{ol.gun === null ? (ol.tutarsiz ? 'tutarsız tarih' : 'veri yok') : `${fmtInt(ol.gun)} gün`}</span>
                {ol.gun !== null && ol.gunTarihi === 'onay_tarihi' && ' (sipariş tarihi yok: onay tarihinden)'}
                {ol.tutarsiz && ' (sipariş talepten önce; hesaba girmez)'}
                {ol.medyan !== null ? (
                  <>
                    {' · olağan '}
                    <span className="dui-num">{fmtOne(ol.medyan)} gün</span> ({OLAGAN_KAPSAM[ol.kapsam ?? ''] ?? 'medyan'}, {fmtInt(ol.kayit)} sipariş)
                    {ol.ton === 'dikkat' && ol.esikKat !== null && ` · olağanın ${fmtOne(ol.esikKat)} katından uzun`}
                  </>
                ) : (
                  ' · olağan hesaplanmadı (yeterli geçmiş sipariş yok)'
                )}
                {ol.kural && (
                  <>
                    {' '}
                    <Bilgi label="Olağan süre kuralı">{ol.kural}</Bilgi>
                  </>
                )}
              </p>
            )}
            {nakliye && <SiparisNakliye v={nakliye} onOpen={onOpen} tedarikci={o.supplier} />}
            <SectionHead title="Sipariş bilgileri" />
            <dl className="dui-kv">
              <dt>Sipariş no</dt>
              <dd className="dui-num">{o.orderNo ?? <NoData />}</dd>
              <dt>Sipariş tipi</dt>
              <dd className="dui-num">{kodAdi('evrak_tipi', o.orderType) ?? <NoData />}</dd>
              <dt>Sipariş tarihi</dt>
              <dd className="dui-num">{fmtDate(o.orderDate) ?? <NoData />}</dd>
              <dt>Onay tarihi</dt>
              <dd className="dui-num">{fmtDate(o.date) ?? <NoData />}</dd>
              <dt>Talep tarihi</dt>
              <dd className="dui-num">{fmtDate(o.requestDate) ?? <NoData />}</dd>
              <dt>Talep eden</dt>
              <dd>{o.requestor ?? <NoData />}</dd>
              <dt>Talep no</dt>
              <dd className="dui-num">
                <TalepNolari o={o} onOpen={onOpen} />
              </dd>
              <dt>Teklif no</dt>
              <dd className="dui-num">
                {o.rfqNo ? (
                  <EntityLink onOpen={() => navigate({ pathname: '/teklifler', search: `?ara=${encodeURIComponent(o.rfqNo as string)}` })} title="Teklifler ekranında bu teklif no ile ara">
                    {o.rfqNo}
                  </EntityLink>
                ) : (
                  <NoData />
                )}
              </dd>
              <dt>Satınalmacı</dt>
              <dd>{o.buyer ?? <NoData />}</dd>
              <dt>Departman</dt>
              <dd>{o.departman ?? <NoData />}</dd>
              <dt title="Dahili sipariş no">Dahili no</dt>
              <dd className="dui-num">{o.internalReqNo ?? <NoData />}</dd>
              <dt title="Onaydan siparişe geçen gün (dosya değeri)">Çevirme süresi</dt>
              <dd className="dui-num">{o.approvalToOrderDays === null ? <NoData /> : `${fmtInt(o.approvalToOrderDays)} gün`}</dd>
              <dt>Tedarikçi kodu</dt>
              <dd className="dui-num">{o.supplierCode ?? <NoData />}</dd>
              <dt>Tedarikçi VKN</dt>
              <dd className="dui-num">{o.supplierVkn ?? <NoData />}</dd>
              {/* Tur 45-A: kur yalnız TL dışı siparişte (sunucunun `yerel` alanı; TL'de kur 1 bilgi taşımaz) */}
              {o.yerel === false && (
                <>
                  <dt>Kur</dt>
                  <dd className="dui-num" title={o.currency ? `1 ${o.currency} karşılığı TL` : undefined}>{fmtDec(o.exchangeRate, 4) ?? <NoData />}</dd>
                </>
              )}
              <dt title="KDV dahil sipariş toplamı (kalemlerin KDV dahil tutarı; değeri olmayan kalem toplama girmez)">KDV dahil</dt>
              <dd className="dui-num" data-testid="kdv-dahil-toplam" title={kdv.bilinen < kdv.toplam ? `${fmtInt(kdv.bilinen)} / ${fmtInt(kdv.toplam)} kalemde değer var` : undefined}>
                {kdv.tutar === null ? (
                  <NoData />
                ) : (
                  <>
                    {fmtAmount(kdv.tutar, o.currency ?? undefined)}
                    {kdv.bilinen < kdv.toplam && ` (${fmtInt(kdv.bilinen)} / ${fmtInt(kdv.toplam)} kalem)`}
                  </>
                )}
              </dd>
              {/* Tur 45-A: ödeme şekli ve ödeme koşulu ayrı alanlar (eskiden koşul yalnız şekil boşken yedekti) */}
              <dt>Ödeme şekli</dt>
              <dd>{kodAdi('odeme_yontemi', o.paymentMethod) ?? <NoData />}</dd>
              <dt>Ödeme koşulu</dt>
              <dd>{kodAdi('odeme_kosulu', o.paymentTerms) ?? <NoData />}</dd>
            </dl>
            {dizin}
          </>
        )
      }}
    </SiparisDurumu>
  )
}

interface UcYonlu {
  i: OrderItem
}
/** Kalemler (soru: ne sipariş edildi, ne geldi, ne faturalandı?): üç yönlü eşleşme kalem kalem + Kalemler listesi. */
export function SiparisKalemleri2({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const s = useSiparis(id)
  return (
    <SiparisDurumu s={s}>
      {(o) => {
        const cols: Column<UcYonlu>[] = [
          {
            key: 'kalem',
            header: 'Kalem',
            compact: 'id',
            text: (r) => r.i.product ?? '',
            cell: (r) => <EntityLink onOpen={() => onOpen({ kind: 'kalem', id: r.i.id })}>{r.i.product ?? `Kalem #${r.i.id}`}</EntityLink>,
            width: 'minmax(160px, 2fr)',
            phoneSlot: 'title',
          },
          { key: 'siparis', header: 'Sipariş', compact: 'value', tur: 'sayi', cell: (r) => (r.i.quantity === null ? <NoData /> : `${fmtOne(r.i.quantity)} ${r.i.unit ?? ''}`.trim()) },
          // Tur 73 (karar: "gelen miktarı ve stok kabul tarihini de burada gösterebilirdik"): gelen miktar + stok giriş
          // tarihi TEK hücrede (tablo genişlemez); gelmediyse tarih yok
          {
            key: 'gelen',
            header: 'Gelen · stok',
            compact: 'value',
            tur: 'sayi',
            text: (r) => [r.i.receivedQty === null ? '' : fmtOne(r.i.receivedQty), fmtDate(r.i.stockDate) ?? ''].filter(Boolean).join(' · '),
            cell: (r) =>
              r.i.receivedQty === null && !r.i.stockDate ? (
                <NoData />
              ) : (
                <span title={`Gelen ${r.i.receivedQty === null ? 'veri yok' : `${fmtOne(r.i.receivedQty)} ${r.i.unit ?? ''}`.trim()} · stok girişi ${fmtDate(r.i.stockDate) ?? 'yok'}`}>
                  {r.i.receivedQty === null ? '—' : fmtOne(r.i.receivedQty)}
                  {r.i.stockDate && <span className="dui-card__sub">{` · ${(fmtDate(r.i.stockDate) ?? '').slice(0, 5)}`}</span>}
                </span>
              ),
          },
          { key: 'durum', header: 'Teslim · fatura', compact: 'status', text: (r) => `${r.i.delivery ?? '—'} · ${r.i.invoice ?? '—'}`, cell: (r) => `${r.i.delivery ?? '—'} · ${r.i.invoice ?? '—'}` },
          // Tur 73: birim fiyat ve son alım fiyatı — dar çekmecede kalem adının altındaki gri satırda
          {
            key: 'fiyat',
            header: 'Br fiyat',
            compact: 'sub',
            tur: 'sayi',
            cell: (r) => (r.i.unitPrice === null ? <NoData /> : `${fmtAnlamli(r.i.unitPrice, neededDigits([r.i.unitPrice, r.i.sonAlim.last?.price]))}${r.i.currency && r.i.yerel === false ? ` ${r.i.currency}` : ''}`),
          },
          // alt satırda TEK satır düz metin (fiyat · tarih); tıklanır son alım hücresi aşağıdaki Kalemler tablosunda
          {
            key: 'sonalim',
            header: 'Son alım',
            compact: 'sub',
            tur: 'sayi',
            text: (r) => (r.i.sonAlim.last?.price == null ? '' : fmtAnlamli(r.i.sonAlim.last.price, neededDigits([r.i.unitPrice, r.i.sonAlim.last.price])) ?? ''),
            cell: (r) => {
              const l = r.i.sonAlim.last
              if (!l || l.price === null) return <span title={r.i.sonAlim.reason ?? 'önceki alım yok'}>—</span>
              const pb = l.currency && r.i.yerel === false ? ` ${l.currency}` : ''
              return (
                <span title={`Son alım (dönemden bağımsız): ${l.orderNo ?? 'sipariş'} · ${fmtDate(l.date) ?? 'tarih yok'}`}>
                  {`${fmtAnlamli(l.price, neededDigits([r.i.unitPrice, l.price]))}${pb}`}
                  {l.date && ` (${(fmtDate(l.date) ?? '').slice(0, 5)})`}
                </span>
              )
            },
          },
        ]
        return (
          <>
            <SectionHead title="Üç yönlü eşleşme" count={o.items.length} info="sipariş · gelen (stok giriş tarihiyle) · teslim ve fatura durumu, kalem kalem; durum ERP'nin teslim ve fatura durum sütunlarından · birim fiyat ve son alım fiyatı kalem adının altında (geniş çekmecede ayrı sütun)" />
            {o.items.length === 0 ? (
              <EmptyState kind="veri-yok" title="Siparişte kalem yok" />
            ) : (
              <FiltreliDataTable
                tablo="siparis-uc-yonlu"
                refTarih={o.refDate}
                turler={{ siparis: 'sayi', gelen: 'sayi', fiyat: 'sayi', sonalim: 'sayi' }}
                degerler={{ siparis: (r) => r.i.quantity, gelen: (r) => r.i.receivedQty, durum: (r) => r.i.delivery, fiyat: (r) => r.i.unitPrice, sonalim: (r) => r.i.sonAlim.last?.price ?? null }}
                rows={o.items.map((i) => ({ i }))}
                columns={cols}
                rowKey={(r) => String(r.i.id)}
                label="Üç yönlü eşleşme"
                fit
              />
            )}
            <Kalemler o={o} p={s.p} onOpen={onOpen} />
          </>
        )
      }}
    </SiparisDurumu>
  )
}

interface KarneSatiri {
  key: string
  ad: string
  birim: string
  bu: number | null
  ted: number | null
  genel: number | null
}
const SUREC_GOSTERGELERI = [
  { key: 'avg_req_to_order_days', ad: 'Talep → sipariş', birim: 'gün' },
  { key: 'avg_delivery_days', ad: 'Onay → teslim', birim: 'gün' },
  { key: 'avg_invoice_days', ad: 'Onay → fatura', birim: 'gün' },
  { key: 'otif_pct', ad: 'Tam ve zamanında', birim: '%' },
]
/** Süreç (soru: süreç nerede takıldı?): onay akışı + sipariş düzeyi süreler (bu sipariş · tedarikçi · genel) + bağlı talepler. */
export function SiparisSureci2({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const s = useSiparis(id)
  const talepKapsamDisi = useKapsamDisi('talep') !== null
  return (
    <SiparisDurumu s={s}>
      {(o) => (
        <SurecBekle s={s}>
          {(p) => {
            const sc = (s.pq.data as { order_scorecard?: Record<string, Record<string, unknown> | null> } | undefined)?.order_scorecard ?? {}
            const n = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : null)
            const satirlar: KarneSatiri[] = SUREC_GOSTERGELERI.map((r) => ({ ...r, bu: n(sc.order?.[r.key]), ted: n(sc.supplier?.[r.key]), genel: n(sc.global?.[r.key]) }))
            const deger = (v: number | null, b: string) => (v === null ? <NoData /> : b === '%' ? `%${fmtOne(v)}` : fmtOne(v))
            const cols: Column<KarneSatiri>[] = [
              { key: 'ad', header: 'Gösterge', compact: 'id', cell: (r) => `${r.ad} · ${r.birim}`, width: 'minmax(140px, 2fr)', phoneSlot: 'title' },
              { key: 'bu', header: 'Bu sipariş', compact: 'value', tur: 'sayi', cell: (r) => deger(r.bu, r.birim) },
              { key: 'ted', header: 'Tedarikçi', compact: 'value', tur: 'sayi', cell: (r) => deger(r.ted, r.birim) },
              { key: 'genel', header: 'Genel', compact: 'sub', tur: 'sayi', cell: (r) => deger(r.genel, r.birim) },
            ]
            const talepler = [...new Map(p.requisitions.map((r) => [r.reqNo, r])).values()]
            return (
              <>
                <SiparisOnayAkisi id={id} />
                <SectionHead title="Sipariş düzeyi süreler" info="Bu siparişin süreleri; tedarikçinin ve görünür tüm siparişlerin ortalamasıyla (ortak süre kuralı 0–365 gün)" />
                <FiltreliDataTable
                  tablo="siparis-sureler"
                  refTarih={o.refDate}
                  turler={{ ad: 'metin', bu: 'sayi', ted: 'sayi', genel: 'sayi' }}
                  degerler={{ ad: (r) => `${r.ad} · ${r.birim}`, bu: (r) => r.bu, ted: (r) => r.ted, genel: (r) => r.genel }}
                  rows={satirlar}
                  columns={cols}
                  rowKey={(r) => r.key}
                  label="Sipariş düzeyi süreler"
                  fit
                />
                {o.supplierId !== null && (
                  <span className="dui-qualifier">
                    Tedarikçinin 5 boyutlu karnesi:{' '}
                    <EntityLink onOpen={() => onOpen({ kind: 'tedarikci', id: o.supplierId as number })}>{o.supplier ?? `Tedarikçi #${o.supplierId}`}</EntityLink>
                  </span>
                )}
                <SectionHead title="Bağlı talepler" count={talepler.length > 0 ? talepler.length : null} />
                <p className="dui-sentence__rule" data-testid="surec-talepler">
                  Talep:{' '}
                  {talepler.length > 0 ? (
                    talepler.map((r, i) => (
                      <span key={r.reqNo ?? i}>
                        {i > 0 && ' · '}
                        {r.reqId !== null ? <EntityLink onOpen={() => onOpen({ kind: 'talep', id: r.reqId as number })}>{r.reqNo ?? `Talep #${r.reqId}`}</EntityLink> : (r.reqNo ?? '—')}
                        {r.date && ` (${fmtDate(r.date) ?? ''})`}
                      </span>
                    ))
                  ) : talepKapsamDisi ? (
                    'talep kayıtları veri yetkinizin dışında'
                  ) : (
                    <>
                      talep kaydı bu siparişe bağlı değil{o.talepNolari.length > 0 && ' · kalemlerdeki talep no: '}
                      {o.talepNolari.length > 0 && <TalepNolari o={o} onOpen={onOpen} />}
                    </>
                  )}
                </p>
              </>
            )
          }}
        </SurecBekle>
      )}
    </SiparisDurumu>
  )
}

interface RfqSiparisi {
  id: number | null
  no: string | null
  ted: string | null
  tarih: string | null
  tutar: number | null
}
/** Teklifler (soru: en iyi teklif seçildi mi?): teklif sonucu + aynı teklif no'lu diğer siparişler (rfq_comparison). */
export function SiparisTeklifleri2({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const s = useSiparis(id)
  return (
    <SiparisDurumu s={s}>
      {(o) => (
        <SurecBekle s={s}>
          {(p) => {
            const raw = (s.pq.data as { rfq_comparison?: Record<string, unknown>[] } | undefined)?.rfq_comparison ?? []
            const rfq: RfqSiparisi[] = raw
              .map((r) => ({
                id: typeof r.id === 'number' ? r.id : null,
                no: typeof r.order_no === 'string' ? r.order_no : null,
                ted: typeof r.supplier_name === 'string' ? r.supplier_name : null,
                tarih: typeof r.donem_tarihi === 'string' ? r.donem_tarihi : typeof r.approval_date === 'string' ? r.approval_date : null,
                tutar: typeof r.total_spend === 'number' ? r.total_spend : null,
              }))
              .filter((r) => r.id !== id)
            const cols: Column<RfqSiparisi>[] = [
              { key: 'no', header: 'Sipariş', compact: 'id', cell: (r) => (r.id !== null ? <EntityLink onOpen={() => onOpen({ kind: 'siparis', id: r.id as number })}>{r.no ?? `Sipariş #${r.id}`}</EntityLink> : (r.no ?? '—')), width: '120px', mono: true, phoneSlot: 'title' },
              { key: 'ted', header: 'Tedarikçi', compact: 'sub', cell: (r) => r.ted ?? <NoData />, width: 'minmax(140px, 2fr)' },
              { key: 'tarih', header: 'Tarih', compact: 'sub', tur: 'tarih', cell: (r) => fmtDate(r.tarih) ?? <NoData /> },
              { key: 'tutar', header: 'Tutar · TL', compact: 'value', tur: 'tutar', cell: (r) => fmtAmount(r.tutar) ?? <NoData /> },
            ]
            return (
              <>
                <Teklifler id={id} o={o} quotes={p.quotes} diger={p.digerQuotes} onOpen={onOpen} />
                {rfq.length > 0 && (
                  <>
                    <SectionHead title="Aynı teklif no’lu siparişler" count={rfq.length} info="Aynı teklif no + aynı firma; tutar kur çevrimli TL" />
                    <FiltreliDataTable
                      tablo="siparis-ayni-teklif-no"
                      refTarih={o.refDate}
                      turler={{ no: 'metin', ted: 'metin', tarih: 'tarih', tutar: 'para' }}
                      degerler={{ no: (r) => r.no, ted: (r) => r.ted, tarih: (r) => r.tarih, tutar: (r) => r.tutar }}
                      rows={rfq}
                      columns={cols}
                      rowKey={(r) => String(r.id ?? r.no)}
                      label="Aynı teklif no’lu siparişler"
                      fit
                    />
                  </>
                )}
              </>
            )
          }}
        </SurecBekle>
      )}
    </SiparisDurumu>
  )
}

interface GecmisSatiri {
  id: number | null
  no: string | null
  urun: string | null
  tarih: string | null
  tutar: number | null
  kurYok: number
  /** Tur 94-E: tüm kalemleri iptal — TL tutarı boş ama "veri yok" değil */
  iptal: boolean
}
const GECMIS_SAYFA = 20
/** Tablo filtresi (Mesaj 30 karar 11): tür + "Tümü" ile taşınırken Siparişler sayfasındaki sütun anahtarı */
const GECMIS_FILTRE: TotalListFiltresi<GecmisSatiri>['sutunlar'] = {
  no: { tur: 'metin', deger: (r) => r.no, liste: 'order_no' },
  urun: { tur: 'metin', deger: (r) => r.urun },
  tarih: { tur: 'tarih', deger: (r) => r.tarih, liste: 'donem_tarihi' },
  tutar: { tur: 'para', deger: (r) => r.tutar, kurYok: (r) => r.kurYok > 0, liste: 'total_try' },
}
/** Tedarikçi geçmişi (soru: bu tedarikçiden başka ne aldık?): tam liste, tablo içinde kaydırma, 20'şer; gerçek toplam. */
export function TedarikciGecmisi({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const s = useSiparis(id)
  const navigate = useNavigate()
  const l = useSayfaliCekmeceListesi<GecmisSatiri>(
    ['siparis-tedarikci-gecmisi', id],
    async (limit, offset, signal) => {
      const o = (await apiGet('/api/orders/{order_id}/tedarikci-gecmisi', { path: { order_id: id }, query: { limit, offset } }, signal)) as { data?: Record<string, unknown>[]; total?: unknown } | null
      const rows = (o?.data ?? []).map((r) => ({
        id: typeof r.id === 'number' ? r.id : null,
        no: typeof r.order_no === 'string' ? r.order_no : null,
        urun: typeof r.ana_urun === 'string' ? r.ana_urun : null,
        tarih: typeof r.donem_tarihi === 'string' ? r.donem_tarihi : typeof r.approval_date === 'string' ? r.approval_date : null,
        tutar: typeof r.total_spend === 'number' ? r.total_spend : null,
        kurYok: typeof r.missing_rate_items === 'number' ? r.missing_rate_items : 0,
        iptal: typeof r.iptal_kalem === 'number' && r.iptal_kalem > 0 && r.iptal_kalem === r.item_count,
      }))
      return { rows, total: typeof o?.total === 'number' ? o.total : null }
    },
    GECMIS_SAYFA,
    GECMIS_SAYFA,
  )
  const cols: Column<GecmisSatiri>[] = [
    { key: 'no', header: 'Sipariş', compact: 'id', text: (r) => r.no ?? '', cell: (r) => (r.id !== null ? <EntityLink onOpen={() => onOpen({ kind: 'siparis', id: r.id as number })}>{r.no ?? `Sipariş #${r.id}`}</EntityLink> : (r.no ?? '—')), width: '120px', mono: true, phoneSlot: 'title' },
    { key: 'urun', header: 'Ürün', compact: 'sub', cell: (r) => r.urun ?? <NoData />, width: 'minmax(140px, 2fr)' },
    { key: 'tarih', header: 'Tarih', compact: 'sub', tur: 'tarih', cell: (r) => fmtDate(r.tarih) ?? <NoData /> },
    { key: 'tutar', header: 'Tutar · TL', compact: 'value', tur: 'tutar', cell: (r) => (r.tutar === null ? (r.iptal ? 'iptal' : r.kurYok ? 'kur yok' : <NoData />) : (fmtAmount(r.tutar) ?? <NoData />)) },
  ]
  if (l.q.isPending) return <Skeleton layout="tablo" label="Tedarikçi geçmişi yükleniyor" />
  if (l.q.isError)
    return (
      <ErrorState title="Tedarikçi geçmişi alınamadı" message={errorText(l.q.error)} code={errorCode(l.q.error)} onRetry={() => void l.q.refetch()} />
    )
  const sid = s.o?.supplierId ?? null
  return (
    <FiltreliTotalList
      title="Tedarikçi geçmişi"
      info="Aynı tedarikçinin bu sipariş dışındaki siparişleri · sıra: tarih, yeni önce · tutar kur çevrimli TL · ürün = en yüksek tutarlı kalem"
      label="Tedarikçi geçmişi"
      rows={l.rows}
      total={l.total}
      columns={cols}
      rowKey={(r) => String(r.id ?? r.no)}
      mode="sekme"
      tabLabel="Tedarikçi geçmişi"
      pageSize={GECMIS_SAYFA}
      onLoadMore={l.dahasi}
      loading={l.q.isFetchingNextPage}
      onShowAll={sid !== null ? () => navigate({ pathname: '/siparisler', search: `?tedarikci=${sid}` }) : undefined}
      empty={<EmptyState kind="veri-yok" title="Bu tedarikçiden başka sipariş yok" />}
      filtre={{
        sutunlar: GECMIS_FILTRE,
        tumunuYukle: l.tumu,
        ref: s.o?.refDate ?? undefined,
        toplamSutunu: 'tutar',
        tumuEtiketi: 'Siparişler’de',
        onTumu: sid !== null ? (tf) => navigate({ pathname: '/siparisler', search: filtreliListeAdresi(null, { tedarikci: sid }, tf) }) : undefined,
      }}
    />
  )
}
