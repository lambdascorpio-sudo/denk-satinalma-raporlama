import type { ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { useApiGet } from '../api/query'
import { tesisMetni } from '../pages/satinalma/tabloFiltreBag'
import { useTesisKapisi } from '../shell/filters'
import { apiGet } from '../api/client'
import { errorCode, errorText } from '../components/ErrorBox'
import {
  Card,
  DataTable,
  DeltaBars,
  DistributionStrip,
  EmptyState,
  EntityLink,
  ErrorState,
  LinkButton,
  Metric,
  MetricStrip,
  NoData,
  SectionHead,
  Skeleton,
  StatusBadge,
  fmtDate,
  fmtDec,
  fmtInt,
  fmtOne,
  fmtPct,
  type Column,
  type DeltaBar,
  fmtAnlamli,
} from '../ui'
import { cekmeceListeAdresi, filtreliListeAdresi, kapsamli, useCekmeceKapsami } from './cekmeceYoneticisi'
import { FiltreliTotalList, type TotalListFiltresi } from '../ui/TotalList'
import { useSayfaliCekmeceListesi } from './TedarikciCekmece'
import { seritIsareti } from './SiparisCekmece'
import { arr, bool, num, obj, str } from '../pages/satinalma/kapsam'
import { fiyat } from './UrunFiyat'
import { durumEtiketi } from '../ui/tabloKurali'
import { parseOrderDetail, type OrderDetail, type OrderItem } from '../pages/satinalma/veri'
import type { DrawerRef } from './drawerState'
import { IcgoruBolumu, KALEM_VURGU, OzetVurgulari, VurguBasligi, ozetVurgulari, useIcgoru, vurguTonu, type IcgoruAction, type Vurgu } from './Icgoru'

type OnOpen = (r: DrawerRef) => void

/**
 * Kalem çekmecesi (tasarım mesaj7 icgoru-kalem-r2): sipariş çekmecesinin Kalemler sekmesinden açılır; ilk sekme
 * İçgörü. Kalemin siparişi içgörü yanıtının dayanağından (basis.order_id) bulunur, kalem verisi sipariş ucundan gelir
 * (ayrı kalem ucu yok). Firma yetkisi sunucuda: görünmeyen kalem → 404.
 */
function useKalem(id: number) {
  const { q: iq, data } = useIcgoru('kalem', id)
  const orderId = data?.orderId ?? null
  const oq = useApiGet('/api/orders/{order_id}', { path: { order_id: orderId ?? 0 } }, { enabled: orderId !== null })
  const order = oq.data ? parseOrderDetail(oq.data) : null
  const raw = (oq.data as { order?: { company_id?: unknown } } | undefined)?.order
  const companyId = typeof raw?.company_id === 'number' && Number.isInteger(raw.company_id) && raw.company_id > 0 ? raw.company_id : null
  const item = order?.items.find((i) => i.id === id) ?? null
  return { iq, oq, orderId, order, item, companyId, icgoru: data }
}

/** Başlık altı: sipariş no · tedarikçi · firma · tarih — her biri kendi çekmecesini yığına açar. */
export function KalemSub({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const { order, orderId, companyId } = useKalem(id)
  if (!order || orderId === null) return null
  return (
    <span className="dui-stack">
      <span>
      <LinkButton onClick={() => onOpen({ kind: 'siparis', id: orderId })} title="Sipariş çekmecesini aç">
        {order.orderNo ?? `Sipariş #${orderId}`}
      </LinkButton>
      {order.supplier && ' · '}
      {order.supplier &&
        (order.supplierId !== null ? (
          <LinkButton onClick={() => onOpen({ kind: 'tedarikci', id: order.supplierId as number })}>{order.supplier}</LinkButton>
        ) : (
          order.supplier
        ))}
      {order.company && ' · '}
      {order.company && (companyId !== null ? <LinkButton onClick={() => onOpen({ kind: 'firma', id: companyId })}>{order.company}</LinkButton> : order.company)}
      {order.date && ` · ${fmtDate(order.date)}`}
      </span>
      <VurguBasligi tur="kalem" id={id} tanimlar={KALEM_VURGU} />
    </span>
  )
}

export function KalemBody({ id, tab, onOpen }: { id: number; tab: string; onOpen: OnOpen }) {
  const k = useKalem(id)
  const onAction = (a: IcgoruAction) => {
    if (a.ekran === 'teklifler') {
      if (k.orderId !== null) onOpen({ kind: 'siparis', id: k.orderId, tab: 'teklifler' })
    } else onOpen({ kind: a.ekran, id: a.id })
  }
  if (tab === 'ozet') return <KalemOzet k={k} onOpen={onOpen} />
  if (tab === 'fiyat') return <KalemFiyat id={id} k={k} onOpen={onOpen} />
  // Tur 22-B: İçgörü Özet'in başında; metrikler Özet gövdesinde (KalemOzet) — burada tekrar çizilmez.
  return <IcgoruBolumu tur="kalem" id={id} onAction={onAction} />
}

function money(v: number | null, cur: string | null): string | null {
  if (v === null) return null
  return `${fmtOne(v)} ${cur ?? ''}`.trim()
}

function KalemMetrikleri({ o, i, vurgular = [] }: { o: OrderDetail; i: OrderItem; vurgular?: readonly Vurgu[] }) {
  // T29B: TL testi sunucudan (`yerel`, para birimi eş anlamlı listesi tek kaynak); kur ve birim kalemin KENDİSİ
  const cur = i.currency ?? o.currency
  const foreign = (i.yerel ?? o.yerel) === false
  const known = (v: string | null) => (v ? 1 : 0)
  return (
    <div className="dui-grid-3">
      <Metric
        label="Tutar"
        value={money(i.amount, cur)}
        sub={foreign ? (i.exchangeRate !== null ? `KDV hariç · kalemin kendi kuru ${fmtOne(i.exchangeRate)}` : 'KDV hariç · kur yok') : 'KDV hariç'}
      />
      <Metric label="Birim fiyat" tone={vurguTonu(vurgular, 'onceki_alim')} value={money(i.unitPrice, cur)} sub={i.unit ? `birim: ${i.unit}` : 'birim bilinmiyor'} />
      <Metric
        label="Teslim · fatura"
        tone={vurguTonu(vurgular, 'teslim_fatura')}
        value={`${i.delivery ?? '—'} · ${i.invoice ?? '—'}`}
        sub={`durum bilinen ${known(i.delivery) + known(i.invoice)} / 2 alan`}
      />
    </div>
  )
}

function KalemOzet({ k, onOpen }: { k: ReturnType<typeof useKalem>; onOpen: OnOpen }) {
  if (k.iq.isPending || (k.orderId !== null && k.oq.isPending)) return <Skeleton layout="kart" label="Kalem yükleniyor" />
  if (k.iq.isError)
    return (
      <EmptyState kind="veri-yok" title="Kalem bulunamadı ya da görme yetkiniz yok">
        {errorText(k.iq.error)}
      </EmptyState>
    )
  if (k.oq.isError)
    return (
      <ErrorState title="Kalemin siparişi alınamadı" message={errorText(k.oq.error)} code={errorCode(k.oq.error)} onRetry={() => void k.oq.refetch()} />
    )
  const { order: o, item: i } = k
  if (!o || !i) return <EmptyState kind="veri-yok" title="Kalem siparişte bulunamadı" />
  // kritik durum tonları içgörü yanıtından (aynı sorgu); burada yeniden hesaplanmaz (Tur 6 K6)
  const vurgular = ozetVurgulari(k.icgoru, KALEM_VURGU)
  return (
    <>
      <KalemMetrikleri o={o} i={i} vurgular={vurgular} />
      <OzetVurgulari vurgular={vurgular} />
      <dl className="dui-kv">
        <dt>Ürün</dt>
        <dd>{i.productId !== null ? <LinkButton onClick={() => onOpen({ kind: 'urun', id: i.productId as number })}>{i.product ?? `Ürün #${i.productId}`}</LinkButton> : (i.product ?? <NoData />)}</dd>
        <dt>Miktar</dt>
        <dd className="dui-num">{i.quantity === null ? <NoData /> : `${fmtOne(i.quantity)} ${i.unit ?? ''}`.trim()}</dd>
        <dt>Stok girişi</dt>
        <dd className="dui-num">{fmtDate(i.stockDate) ?? <NoData />}</dd>
        <dt>Fatura tarihi</dt>
        <dd className="dui-num">{fmtDate(i.invoiceDate) ?? <NoData />}</dd>
        <dt>Talep no</dt>
        <dd className="dui-num">{i.reqNo ?? <NoData />}</dd>
        <dt>Siparişteki kalem</dt>
        <dd className="dui-num">{fmtInt(o.items.length)} kalemden biri</dd>
      </dl>
    </>
  )
}

/** Kalem çekmecesi · Fiyat (mesaj9 M7): bu kalemin ürün fiyat dağılımındaki yeri — `/api/icgoru/kalem/{id}/fiyat-dagilimi`
 * (aynı ürün kodu · aynı para birimi · aynı ölçü birimi, tüm görünür firmalar; 10× şüpheli dağılıma girmez; medyan/anomali
 * Fiyat ekranı ve içgörüyle aynı hesap). Son alıma göre değişim içgörü satırından (onceki_alim) okunur, yeniden hesaplanmaz. */
function KalemFiyat({ id, k, onOpen, yalnizDagilim = false }: { id: number; k: ReturnType<typeof useKalem>; onOpen: OnOpen; yalnizDagilim?: boolean }) {
  const q = useApiGet('/api/icgoru/kalem/{item_id}/fiyat-dagilimi', { path: { item_id: id } })
  const tesisAcik = useTesisKapisi()
  if (q.isPending) return <Skeleton layout="satirlar" satir={3} label="Fiyat dağılımı yükleniyor" />
  if (q.isError)
    return (
      <EmptyState kind="veri-yok" title="Fiyat dağılımı alınamadı ya da görme yetkiniz yok">
        {errorText(q.error)}
      </EmptyState>
    )
  const d = obj(q.data) ?? {}
  const pb = str(d.para_birimi) ?? ''
  const birim = str(d.birim)
  const be = birim ? `${pb}/${birim}` : pb
  const durum = str(d.durum) ?? 'hesaplanamaz'
  const noktalar = arr(d.noktalar).flatMap((p) => (num(p.fiyat) === null ? [] : [{ id: num(p.kalem_id) ?? 0, fiyat: num(p.fiyat) as number, tarih: str(p.tarih), firma: str(p.firma), tedarikci: str(p.tedarikci), tesis: tesisAcik ? tesisMetni(p.tesis) : null, bu: bool(p.bu) ?? false }]))
  const oa = k.icgoru?.rows.find((r) => r.key === 'onceki_alim')
  // HAM yüzde (satırın gösterilen değeri TRY etkisi olabilir — hamDeger sunucunun kendi değeri)
  const oaPct = k.icgoru?.hamDeger.get('onceki_alim')?.value ?? null
  const oaHesap = oa && oa.status === 'hesaplandi' && oaPct !== null
  const pct = num(d.medyana_gore_pct)
  const n = num(d.n)
  const sira = num(d.sira)
  const basis = obj(d.basis) ?? {}
  const ep = obj(d.en_pahali)
  const diger = arr(d.diger_para_birimleri)
  const anomali = bool(d.anomali) ?? false
  // ton sunucudan (tek bant kuralı: ±%2 sınır dahil nötr, üstü kötü, altı iyi); anomali tonu EZMEZ — ucuz anomali "iyi"
  const tonHam = str(d.ton)
  const ton = tonHam === 'iyi' || tonHam === 'kotu' ? tonHam : 'notr'
  // medyana eşit (gösterimde %0,0) kalem "üstünde" denmez
  const esit = pct !== null && Math.abs(pct) < 0.05
  return (
    <>
      {/* Tur 36-B: Özet'te yalnız dağılım (üst şerit metrikleri zaten var — K5 tekrar yok) */}
      {!yalnizDagilim && (
      <div className="dui-grid-3">
        <Metric label="Birim fiyat" value={fiyat(num(d.fiyat))} sub={birim ? be : `${pb} · birim bilinmiyor`} />
        <Metric
          label="Son alıma göre"
          tone={oaHesap && oa.tone === 'kotu' ? 'kotu' : undefined}
          value={oaHesap ? fmtPct(oaPct, { signed: true }) : null}
          sub={oa ? (oaHesap ? 'aynı firma · aynı ürün kodu · aynı para birimi' : (oa.reason ?? 'karşılaştırılmadı')) : 'içgörü yükleniyor'}
        />
        <Metric label="Dağılımda" value={sira !== null && n !== null ? `${fmtInt(sira)}. / ${fmtInt(n)}` : null} sub={num(d.ust_yuzde) !== null ? `üst %${fmtDec(num(d.ust_yuzde), 0)} · ${fmtInt(n)} alım` : undefined} />
      </div>
      )}
      <Card title="Ürünün fiyat dağılımında bu kalem" right={<span className="dui-card__sub">{be} · tüm dönem</span>}>
        {durum === 'tek_alim' || durum === 'hesaplanamaz' || durum === 'supheli' || durum === 'belirsiz' || durum === 'iptal' ? (
          <>
            <p data-testid="dagilim-yok">
              {durum === 'tek_alim' ? 'Bu ürünün aynı para biriminde başka alımı yok; dağılım çizilmez.' : (str(d.neden) ?? 'Dağılım hesaplanamadı.')}
            </p>
            <span className="dui-badge dui-badge--hatch">karşılaştırılacak alım yok</span>
          </>
        ) : (
          <>
            <DistributionStrip
              values={noktalar.map((p) => ({ key: String(p.id), value: p.fiyat, strong: p.bu, title: `${fiyat(p.fiyat)} ${be} · ${fmtDate(p.tarih) ?? ''} · ${p.firma ?? ''} · ${p.tedarikci ?? ''}${p.tesis ? ` · ${p.tesis}` : ''}` }))}
              median={num(d.medyan)}
              q1={num(d.q1)}
              q3={num(d.q3)}
              formatValue={(v) => fiyat(v) ?? ''}
              label={`Aynı ürünün ${fmtInt(noktalar.length)} alımında bu kalemin fiyatı`}
              strongLabel={`bu kalem ${fiyat(num(d.fiyat))}`}
              strongTone={ton}
            />
            <span className="dui-card__sub">
              Nokta = aynı ürün kodunun diğer alımları, aynı para birimi, görebildiğiniz tüm firmalar. Gri kutu ortadaki yarı (çeyrekler arası).
              {num(basis.supheli) ? ` ${fmtInt(num(basis.supheli))} alım 10× şüpheli: dağılıma girmez.` : ''}
            </span>
            {durum === 'az_alim' ? (
              <span className="dui-card__sub">{str(d.neden)}</span>
            ) : (
              <span className="dui-card__sub" data-testid="dagilim-cumle">
                {esit ? (
                  'Bu kalem medyanla aynı'
                ) : (
                  <>
                    Bu kalem medyanın <strong className="dui-num">{pct !== null ? fmtPct(Math.abs(pct)) : '—'}</strong> {pct !== null && pct < 0 ? 'altında' : 'üstünde'}
                  </>
                )}
                {anomali ? ' — olağan aralığın (medyanın 1/3’ü – 3 katı) dışında' : ''}.
                {ep ? (
                  <>
                    {` Daha pahalı ${fmtInt(num(d.daha_pahali))} alım; en pahalısı ${fiyat(num(ep.fiyat))} · ${fmtDate(str(ep.tarih)) ?? ''} · `}
                    {(num(ep.tedarikci_id) ?? 0) > 0 ? (
                      <LinkButton onClick={() => onOpen({ kind: 'tedarikci', id: num(ep.tedarikci_id) as number })} title="Tedarikçi çekmecesini aç">
                        {str(ep.tedarikci) ?? `Tedarikçi #${num(ep.tedarikci_id)}`}
                      </LinkButton>
                    ) : (
                      (str(ep.tedarikci) ?? 'tedarikçi yok')
                    )}
                    .
                  </>
                ) : (
                  ' Bu, dağılımın en pahalı alımı.'
                )}
              </span>
            )}
          </>
        )}
      </Card>
      {yalnizDagilim && sira !== null && n !== null && (
        <span className="dui-qualifier" data-testid="dagilim-sira">
          Dağılımda {fmtInt(sira)}. / {fmtInt(n)}
          {num(d.ust_yuzde) !== null ? ` · üst %${fmtDec(num(d.ust_yuzde), 0)}` : ''}
        </span>
      )}
      {diger.length > 0 && (
        <Card title="Diğer para birimi">
          <span className="dui-card__sub" data-testid="diger-pb">
            Aynı üründe {diger.map((x) => `${fmtInt(num(x.alim))} alım ${str(x.para_birimi) ?? ''}`).join(', ')} ile · ayrı gösterilir, bu dağılıma girmez.
          </span>
        </Card>
      )}
    </>
  )
}

// ═══ Tur 36-B · Mesaj 25 r2 — kalem çekmecesi sekmeleri: Özet · Son alım · Teslimatlar · Aynı ürünün alımları ═══

/** Kalemin ham sipariş satırı (teslimat alanları OrderItem'da yok). */
function hamKalem(orderData: unknown, id: number): Record<string, unknown> | null {
  const items = (orderData as { items?: unknown } | null | undefined)?.items
  return arr(items).find((r) => num(r.id) === id) ?? null
}

/** Kalemin talep no'su → talep çekmecesi (kaydı görünmeyen no düz yazılır). */
function KalemTalepNo({ o, i, onOpen }: { o: OrderDetail; i: OrderItem; onOpen: OnOpen }) {
  if (!i.reqNo) return <NoData />
  const no = i.reqNo.trim()
  const t = o.talepler.find((x) => x.kalemNolari.includes(no))   // Tur 36-B2: sunucunun bağı (numara anahtarı)
  return t ? (
    <EntityLink onOpen={() => onOpen({ kind: 'talep', id: t.id })} title="Talep çekmecesini aç">
      {i.reqNo}
    </EntityLink>
  ) : (
    <>{i.reqNo}</>
  )
}

function KalemBekle({ k, children }: { k: ReturnType<typeof useKalem>; children: (o: OrderDetail, i: OrderItem) => ReactNode }) {
  if (k.iq.isPending || (k.orderId !== null && k.oq.isPending)) return <Skeleton layout="kart" label="Kalem yükleniyor" />
  if (k.iq.isError)
    return (
      <EmptyState kind="veri-yok" title="Kalem bulunamadı ya da görme yetkiniz yok">
        {errorText(k.iq.error)}
      </EmptyState>
    )
  if (k.oq.isError)
    return (
      <ErrorState title="Kalemin siparişi alınamadı" message={errorText(k.oq.error)} code={errorCode(k.oq.error)} onRetry={() => void k.oq.refetch()} />
    )
  if (!k.order || !k.item) return <EmptyState kind="veri-yok" title="Kalem siparişte bulunamadı" />
  return <>{children(k.order, k.item)}</>
}

/**
 * Tur 45-A: API'nin döndürdüğü ama Özet'te görünmeyen kalem alanları — sipariş çekmecesinin "Sipariş bilgileri"
 * kalıbı (dl.dui-kv). Değer yoksa NoData. Satır durumu sunucu kodundan okunur ada (tabloKurali.DURUM_ETIKETI, sunucu
 * KALEM_DURUMU ile aynı sözlük). Kalem kuru yalnız TL dışı kalemde (TL'de kur bilgi taşımaz).
 */
function KalemBilgileri({ o, i }: { o: OrderDetail; i: OrderItem }) {
  const cur = i.currency ?? o.currency
  const foreign = (i.yerel ?? o.yerel) === false
  return (
    <>
      <SectionHead title="Kalem bilgileri" />
      <dl className="dui-kv" data-testid="kalem-bilgileri">
        <dt>Malzeme kodu</dt>
        <dd className="dui-num">{i.productCode ?? <NoData />}</dd>
        <dt title="Söz verilen teslim tarihi">Söz teslim</dt>
        <dd className="dui-num">{fmtDate(i.promisedDate) ?? <NoData />}</dd>
        <dt>Satır durumu</dt>
        <dd>{i.lineStatus ? durumEtiketi('line_status', i.lineStatus) : <NoData />}</dd>
        <dt title="Kapanma ya da iptal tarihi">Kapanma tarihi</dt>
        <dd className="dui-num">{fmtDate(i.closedDate) ?? <NoData />}</dd>
        <dt>Fatura no</dt>
        <dd className="dui-num">{i.invoiceNo ?? <NoData />}</dd>
        {/* Tur 47 I: fatura tutarı = fatura br × gelen (sunucu fatura_tutari; Canias invoice_amount vermiyor) — fatura
            br'nin para biriminde ('tl' sınıfında TL); Tur 89: 'supheli' (birim/tutar uyumsuz) sınıfta tutar yok (veri yok),
            yanında uyarı ve sunucunun yazdığı neden */}
        <dt title={`Fatura birim fiyatı × gelen miktar (${i.faturaPb ?? cur ?? 'kalemin para birimi'})`}>Fatura tutarı</dt>
        <dd className="dui-num" data-testid="kalem-fatura-tutari">
          {money(i.faturaTutari, i.faturaPb ?? cur) ?? <NoData />}
          {i.fiyatSinifi === 'supheli' && (
            <span title={`${i.faturaUyumsuzNedeni ?? 'Fatura birimi ya da miktarı farklı olabilir'} — toplamlara girmez`} data-testid="kalem-uyumsuz-nedeni">
              {' '}
              <StatusBadge kind="uyari">birim/tutar uyumsuz</StatusBadge>
            </span>
          )}
          {i.fiyatSinifi === 'supheli' && (
            <span className="dui-qualifier" data-testid="kalem-uyumsuz-metni">
              {' '}{i.faturaUyumsuzNedeni ?? 'Fatura birimi ya da miktarı farklı olabilir'}; toplamlara girmez
            </span>
          )}
          {(i.fiyatSinifi === 'kdv_belirsiz' || i.fiyatSinifi === 'kdv_tutarsiz') && (
            <span title={i.faturaKdvIpucu ?? 'Fatura KDV dahil ama gerçek KDV oranı bilinmiyor — fark doğrulanamaz, toplamlara girmez'} data-testid="kalem-kdv-dogrulanamaz">
              {' '}
              <StatusBadge kind="uyari">{i.fiyatSinifi === 'kdv_belirsiz' ? 'KDV oranı yok' : 'KDV oranı tutarsız'}</StatusBadge>
            </span>
          )}
          {i.fiyatSinifi === 'kur_farki' && (
            <span title={i.faturaKurNotu ?? 'TL fatura, fatura günü kuru yok — kur farkı fiyat farkı sayılmaz, toplamlara girmez'} data-testid="kalem-kur-farki">
              {' '}
              <StatusBadge kind="uyari">Kur farkı olabilir</StatusBadge>
            </span>
          )}
          {i.fiyatSinifi === 'kur_yok' && (
            <span title="Fatura para birimi dökümden ama kalemin para biriminden farklı ve aralarında kur yok — fiyat farkı toplamlarına girmez, ayrı sayılır">
              {' '}
              <StatusBadge kind="uyari">kur yok</StatusBadge>
            </span>
          )}
        </dd>
        {/* Tur 47 G: fatura TL yazılmışsa (fiyat sınıfı 'tl') TL etiketiyle — sunucu fatura_para_birimi */}
        <dt title={i.faturaPb && i.faturaPb !== cur ? 'Fatura birim fiyatı (fatura TL yazılmış — kalem dövizli)' : 'Fatura birim fiyatı (kalemin para biriminde)'}>Fatura fiyatı</dt>
        <dd className="dui-num">{money(i.invoiceUnitPrice, i.faturaPb ?? cur) ?? <NoData />}</dd>
        {/* Tur 48-L: fatura PB dökümden (gerçek) ya da tahmin — hangisi olduğu yazılır; KDV dahilse düşülen oran + net fiyat */}
        <dt title={i.faturaPbDokumden ? 'Fatura para birimi — dökümden' : 'Fatura para birimi — tahmin: dökümde yok; fatura / sipariş fiyat oranı kurla tutuyorsa TL, değilse kalemin para birimi'}>Fatura PB</dt>
        <dd data-testid="kalem-fatura-pb">{i.faturaPb ? (i.faturaPbDokumden ? i.faturaPb : `${i.faturaPb} (tahmin)`) : <NoData />}</dd>
        <dt title="Dökümdeki KDV dahil (1/0). Dahilse gerçek oran düşülür: dökümdeki Fatura KDV Oranı ya da kalemin KDV tutarı ÷ KDV hariç tutar; oran yoksa ya da %20 / %10 / %1’e uymuyorsa fark doğrulanamaz (tahmin yapılmaz)">Fatura KDV</dt>
        <dd data-testid="kalem-fatura-kdv">
          {i.faturaKdvMetni ?? <NoData />}
          {i.faturaBrNet !== null && <span className="dui-num">{` · net ${money(i.faturaBrNet, i.faturaPb ?? cur) ?? ''}`}</span>}
        </dd>
        {foreign && (
          <>
            <dt>Kalem kuru</dt>
            <dd className="dui-num" title={cur ? `1 ${cur} karşılığı TL (kalemin kendi kuru)` : undefined}>{fmtDec(i.exchangeRate, 4) ?? <NoData />}</dd>
          </>
        )}
        {/* Tur 90-B: TL faturalı dövizli kalem — karşılaştırmada kullanılan kur ve KAYNAĞI (fatura günü kuru: aynı gün kaç
            siparişin kurundan) ya da "kur toleransı içinde" / "kur farkı olabilir"; ayrılan kur farkı fiyat farkına girmez */}
        {foreign && i.faturaKurNotu && (
          <>
            <dt title="TL faturada fark fatura günü kuruyla ölçülür; kur hareketi fiyat farkı sayılmaz">Fatura kuru</dt>
            <dd data-testid="kalem-kur-notu">
              {i.faturaKurNotu}
              {i.kurFarkiTry !== null && <span className="dui-num">{` · kur farkı ${money(i.kurFarkiTry, 'TL') ?? ''} (fiyat farkına girmez)`}</span>}
            </dd>
          </>
        )}
        <dt title="KDV dahil tutar (kalemin para biriminde)">KDV dahil</dt>
        <dd className="dui-num">{money(i.amountInclTax, cur) ?? <NoData />}</dd>
        <dt>Masraf merkezi</dt>
        <dd>{i.masrafMerkezi ?? <NoData />}</dd>
        <dt>Proje</dt>
        <dd>{i.proje ?? <NoData />}</dd>
        <dt>Depo</dt>
        <dd>{i.depo ?? <NoData />}</dd>
      </dl>
    </>
  )
}

/** Özet (K3): üst şerit + ana görsel (fiyat dağılımında yeri, DistributionStrip) + Sekmelerde. */
export function KalemOzet2({ id, onOpen, dizin }: { id: number; onOpen: OnOpen; dizin: ReactNode }) {
  const k = useKalem(id)
  return (
    <KalemBekle k={k}>
      {(o, i) => {
        const cur = i.currency ?? o.currency
        const ham = hamKalem(k.oq.data, id)
        const alinan = num(ham?.received_qty)
        // kritik durum tonları içgörü yanıtından (aynı sorgu); burada yeniden hesaplanmaz (Tur 6 K6)
        const vurgular = ozetVurgulari(k.icgoru, KALEM_VURGU)
        // son alıma göre: içgörü satırının HAM yüzdesi (eski Fiyat sekmesiyle aynı kaynak); yoksa kalemin son alım alanı
        const oa = k.icgoru?.rows.find((r) => r.key === 'onceki_alim')
        const oaPct = oa && oa.status === 'hesaplandi' ? (k.icgoru?.hamDeger.get('onceki_alim')?.value ?? null) : null
        const sonPct = typeof oaPct === 'number' ? oaPct : i.sonAlim.pct
        return (
          <>
            <MetricStrip
              label="Kalem özeti"
              items={[
                { key: 'miktar', label: 'Miktar', value: i.quantity === null ? null : fmtOne(i.quantity), unit: i.unit ?? undefined },
                { key: 'birim', label: 'Birim fiyat', value: i.unitPrice === null ? null : fmtAnlamli(i.unitPrice), unit: cur ? `${cur}${i.unit ? `/${i.unit}` : ''}` : undefined },
                { key: 'tutar', label: 'Tutar', value: i.amount === null ? null : fmtOne(i.amount), unit: cur ?? undefined, sub: 'KDV hariç' },
                {
                  key: 'sonalim',
                  label: 'Son alıma göre',
                  value: sonPct === null ? null : fmtPct(sonPct, { signed: true }),
                  sub: sonPct === null ? (oa?.reason ?? i.sonAlim.reason ?? undefined) : 'aynı firma · aynı ürün kodu · aynı para birimi',
                  mark: seritIsareti(vurguTonu(vurgular, 'onceki_alim')),
                },
                {
                  key: 'teslim',
                  label: 'Teslim alınan',
                  value: alinan !== null && i.quantity !== null ? `${fmtOne(alinan)} / ${fmtOne(i.quantity)}` : (i.delivery ?? null),
                  unit: alinan !== null ? (i.unit ?? undefined) : undefined,
                  info: alinan === null && !i.delivery ? 'Açan sütun: teslim alınan miktar' : undefined,
                  mark: seritIsareti(vurguTonu(vurgular, 'teslim_fatura')),
                },
                { key: 'talep', label: 'Talep no', value: i.reqNo ? <KalemTalepNo o={o} i={i} onOpen={onOpen} /> : null },
              ]}
            />
            <OzetVurgulari vurgular={vurgular} />
            <SectionHead title="Fiyat dağılımında yeri" info="Aynı ürün kodu · aynı para birimi · aynı ölçü birimi; görebildiğiniz tüm firmalar, tüm dönem" />
            <KalemFiyat id={id} k={k} onOpen={onOpen} yalnizDagilim />
            <KalemBilgileri o={o} i={i} />
            {dizin}
          </>
        )
      }}
    </KalemBekle>
  )
}

/** Son alım (soru: son alımlara göre ne değişti?): son alımla karşılaştırma + son 7 alımda değişim (DeltaBars). */
export function KalemSonAlim({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const k = useKalem(id)
  const q = useApiGet('/api/icgoru/kalem/{item_id}/fiyat-dagilimi', { path: { item_id: id } })
  const tesisAcik = useTesisKapisi()
  return (
    <KalemBekle k={k}>
      {(o, i) => {
        const s = i.sonAlim
        const d = obj(q.data) ?? {}
        const noktalar = arr(d.noktalar)
          .flatMap((p) => (num(p.fiyat) === null ? [] : [{ id: num(p.kalem_id) ?? 0, fiyat: num(p.fiyat) as number, tarih: str(p.tarih) ?? '', tedarikci: str(p.tedarikci), tesis: tesisAcik ? tesisMetni(p.tesis) : null, bu: bool(p.bu) ?? false }]))
          .sort((a, b) => a.tarih.localeCompare(b.tarih) || a.id - b.id)
        const buIdx = noktalar.findIndex((p) => p.bu)
        const pencere = (buIdx >= 0 ? noktalar.slice(0, buIdx + 1) : noktalar).slice(-8)
        const bars: DeltaBar[] = pencere.slice(1).map((p, j) => {
          const once = pencere[j] as { fiyat: number }
          const pct = once.fiyat > 0 ? ((p.fiyat - once.fiyat) / once.fiyat) * 100 : null
          return {
            key: String(p.id),
            label: fmtDate(p.tarih) ?? '',
            shortLabel: fmtDate(p.tarih)?.slice(0, 5),
            sub: p.tedarikci ?? undefined,
            value: pct,
            tone: pct === null || Math.abs(pct) <= 2 ? 'notr' : pct > 0 ? 'kotu' : 'iyi',
            valueText: pct === null ? undefined : (fmtPct(pct, { signed: true }) ?? undefined),
            title: `${fiyat(p.fiyat) ?? ''} · ${p.tedarikci ?? ''}${p.tesis ? ` · ${p.tesis}` : ''}${p.bu ? ' · bu kalem' : ''}`,
          }
        })
        const cur = i.currency ?? o.currency
        return (
          <>
            <SectionHead title="Son alımla" info="Aynı firma · aynı ürün kodu · aynı para birimi ve ölçü birimi; aynı gün sayılmaz (sunucu kuralı)" />
            {s.last ? (
              <dl className="dui-kv" data-testid="kalem-son-alim">
                <dt>Son alım</dt>
                <dd className="dui-num">
                  {fmtAnlamli(s.last.price) ?? <NoData />} {s.last.currency ?? cur ?? ''}
                  {i.unit ? `/${i.unit}` : ''}
                </dd>
                <dt>Tarih · sipariş</dt>
                <dd className="dui-num">
                  {fmtDate(s.last.date) ?? <NoData />}
                  {' · '}
                  {s.last.orderId !== null ? <EntityLink onOpen={() => onOpen({ kind: 'siparis', id: s.last?.orderId as number })}>{s.last.orderNo ?? `Sipariş #${s.last.orderId}`}</EntityLink> : (s.last.orderNo ?? <NoData />)}
                </dd>
                <dt>Fark</dt>
                <dd className="dui-num">
                  {s.pct === null ? (s.reason ?? <NoData />) : fmtPct(s.pct, { signed: true })}
                  {s.impactTry !== null && ` · ${s.impactTry > 0 ? '+' : s.impactTry < 0 ? '−' : ''}${fmtInt(Math.abs(s.impactTry)) ?? ''} TL`}
                </dd>
              </dl>
            ) : (
              <EmptyState kind="veri-yok" title="Karşılaştırılacak önceki alım yok">
                {s.reason ?? 'Bu ürünün bu firmada önceki alımı bulunamadı.'}
              </EmptyState>
            )}
            <SectionHead title="Son alımlarda değişim" count={bars.length > 0 ? `son ${fmtInt(bars.length)} alım` : null} info="Her çubuk bir önceki alıma göre birim fiyat değişimi; ±%2 nötr. Aynı para birimi ve ölçü birimi." />
            {q.isPending ? (
              <Skeleton layout="tablo" label="Alımlar yükleniyor" />
            ) : bars.length === 0 ? (
              <EmptyState kind="veri-yok" title="Değişim çizilecek kadar alım yok" />
            ) : (
              <DeltaBars bars={bars} neutral={2} neutralLabel="±%2 nötr" clip={20} formatTick={(v) => `%${fmtInt(v) ?? ''}`} label="Son alımlarda birim fiyat değişimi" />
            )}
          </>
        )
      }}
    </KalemBekle>
  )
}

interface Teslimat {
  key: string
  tarih: string | null
  miktar: number | null
  irsaliye: string | null
  fatura: string | null
}
/** Teslimatlar (soru: ne zaman, ne kadar geldi?): kalemin stok girişi kaydı (döküm kalem başına tek giriş taşır). */
export function KalemTeslimatlari({ id }: { id: number }) {
  const k = useKalem(id)
  return (
    <KalemBekle k={k}>
      {(_o, i) => {
        const ham = hamKalem(k.oq.data, id)
        const satirlar: Teslimat[] = i.stockDate
          ? [{ key: 'giris', tarih: i.stockDate, miktar: num(ham?.received_qty), irsaliye: str(ham?.waybill_no), fatura: i.invoiceDate }]
          : []
        const cols: Column<Teslimat>[] = [
          { key: 'tarih', header: 'Tarih', compact: 'id', tur: 'tarih', cell: (r) => fmtDate(r.tarih) ?? <NoData />, phoneSlot: 'title' },
          { key: 'miktar', header: 'Miktar', compact: 'value', tur: 'sayi', cell: (r) => (r.miktar === null ? <NoData /> : `${fmtOne(r.miktar)} ${i.unit ?? ''}`.trim()) },
          { key: 'irsaliye', header: 'İrsaliye', compact: 'sub', cell: (r) => r.irsaliye ?? <NoData />, width: '120px', mono: true },
          { key: 'fatura', header: 'Fatura', compact: 'status', tur: 'tarih', cell: (r) => fmtDate(r.fatura) ?? <NoData /> },
        ]
        return (
          <>
            <SectionHead title="Teslimatlar" count={satirlar.length} info="Stok giriş tarihi, teslim alınan miktar ve irsaliye kalemin kendi satırından; döküm kalem başına tek giriş taşır" />
            {satirlar.length === 0 ? (
              <EmptyState kind="veri-yok" title="Bu kalem için teslimat kaydı yok">
                Teslim durumu: {i.delivery ?? 'veri yok'}. Açan sütun: stok giriş tarihi.
              </EmptyState>
            ) : (
              <DataTable rows={satirlar} columns={cols} rowKey={(r) => r.key} label="Teslimatlar" fit />
            )}
          </>
        )
      }}
    </KalemBekle>
  )
}

type AlimSatiri = Record<string, unknown>
const ALIM_SAYFA = 20
/** Tablo filtresi (Mesaj 30 karar 11): tür + "Tümü" ile taşınırken Siparişler › Kalemler sayfasındaki sütun anahtarı */
const ALIM_FILTRE: TotalListFiltresi<AlimSatiri>['sutunlar'] = {
  no: { tur: 'metin', deger: (r) => str(r.order_no), liste: 'order_no' },
  ted: { tur: 'metin', deger: (r) => str(r.supplier_name), liste: 'supplier_name' },
  tarih: { tur: 'tarih', deger: (r) => str(r.donem_tarihi) ?? str(r.approval_date), liste: 'donem_tarihi' },
  birim: { tur: 'sayi', deger: (r) => num(r.unit_price), liste: 'unit_price' },
}
/** Aynı ürünün alımları (soru: bu ürün başka nasıl alındı?): sayfalı ürün siparişleri ucu, 20'şer, gerçek toplam. */
export function AyniUrunAlimlari({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const k = useKalem(id)
  const urunId = k.item?.productId ?? null
  const ck = useCekmeceKapsami()
  const navigate = useNavigate()
  const params = kapsamli({ path: { product_id: urunId ?? 0 } }, ck)
  const l = useSayfaliCekmeceListesi<AlimSatiri>(
    ['kalem-ayni-urun', urunId, ck?.yil ?? null, ck?.firma ?? null],
    async (limit, offset, signal) => {
      if (urunId === null) return { rows: [], total: 0 }
      const o = obj(await apiGet('/api/analytics/product/{product_id}/siparisler', { ...params, query: { ...(params as { query?: object }).query, limit, offset } }, signal))
      return { rows: arr(o?.data), total: num(o?.total) }
    },
    ALIM_SAYFA,
    ALIM_SAYFA,
  )
  const pid = (v: unknown) => {
    const n = num(v)
    return n !== null && Number.isInteger(n) && n > 0 ? n : null
  }
  const cols: Column<AlimSatiri>[] = [
    {
      key: 'no',
      header: 'Sipariş',
      compact: 'id',
      text: (r) => str(r.order_no) ?? '',
      cell: (r) => (pid(r.id) !== null ? <EntityLink onOpen={() => onOpen({ kind: 'siparis', id: pid(r.id) as number })}>{str(r.order_no) ?? `Sipariş #${String(r.id)}`}</EntityLink> : (str(r.order_no) ?? '—')),
      width: '120px',
      mono: true,
      phoneSlot: 'title',
    },
    {
      key: 'ted',
      header: 'Tedarikçi',
      compact: 'sub',
      cell: (r) => (pid(r.supplier_id) !== null ? <EntityLink onOpen={() => onOpen({ kind: 'tedarikci', id: pid(r.supplier_id) as number })}>{str(r.supplier_name) ?? `Tedarikçi #${String(r.supplier_id)}`}</EntityLink> : (str(r.supplier_name) ?? <NoData />)),
      width: 'minmax(140px, 2fr)',
    },
    { key: 'tarih', header: 'Tarih', compact: 'sub', tur: 'tarih', cell: (r) => fmtDate(str(r.donem_tarihi) ?? str(r.approval_date)) ?? <NoData /> },
    { key: 'birim', header: 'Birim fiyat', compact: 'value', tur: 'tutar', cell: (r) => (num(r.unit_price) === null ? <NoData /> : `${fmtAnlamli(num(r.unit_price))} ${str(r.currency) ?? ''}`.trim()) },
  ]
  if (k.iq.isPending || k.oq.isPending || l.q.isPending) return <Skeleton layout="tablo" label="Alımlar yükleniyor" />
  if (urunId === null) return <EmptyState kind="veri-yok" title="Kalemin ürün kaydı yok" />
  if (l.q.isError)
    return (
      <ErrorState title="Alımlar alınamadı" message={errorText(l.q.error)} code={errorCode(l.q.error)} onRetry={() => void l.q.refetch()} />
    )
  return (
    <FiltreliTotalList
      title="Aynı ürünün alımları"
      info="Bu ürünün sipariş kalemleri, çekmecenin kapsamında; sıra: tarih, yeni önce (aynı sipariş birden çok satırda olabilir)"
      label="Aynı ürünün alımları"
      rows={l.rows}
      total={l.total}
      columns={cols}
      rowKey={(r) => String(r.item_id ?? `${String(r.id)}-${str(r.order_no) ?? ''}`)}
      mode="sekme"
      tabLabel="Aynı ürünün alımları"
      pageSize={ALIM_SAYFA}
      onLoadMore={l.dahasi}
      loading={l.q.isFetchingNextPage}
      onShowAll={urunId !== null ? () => navigate({ pathname: '/siparisler', search: cekmeceListeAdresi(ck, { urun: urunId }) }) : undefined}
      empty={<EmptyState kind="veri-yok" title="Bu ürünün alım kaydı yok" />}
      filtre={{
        sutunlar: ALIM_FILTRE,
        tumunuYukle: l.tumu,
        // göreli tarih sunucunun veri tarihine göre (sipariş ucu `basis.reference_date`), bugüne göre değil
        ref: k.order?.refDate ?? undefined,
        toplamMetni: 'toplam yok (birim fiyat sipariş para biriminde)',
        tumuEtiketi: 'Siparişler › Kalemler’de',
        onTumu: urunId !== null ? (tf) => navigate({ pathname: '/siparisler', search: filtreliListeAdresi(ck, { urun: urunId }, tf, { gorunum: 'kalem' }) }) : undefined,
      }}
    />
  )
}
