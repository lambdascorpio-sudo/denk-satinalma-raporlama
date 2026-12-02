/**
 * Açık siparişler — kuyruk sütunları, grup başlık satırı ve kanıt hücresi (Mesaj 36 karar 5–6). Başlık en çok iki kısa
 * kelime; tam ad (i) ipucunda. Telefonda (390) satır karta döner: `phoneSlot`. Takip sütunu YOK (karar 2026-10-09).
 */
import type { ReactNode } from 'react'
import { EntityLink, Icon, NoData, TonDeger, fmtAmount, fmtAnlamli, fmtDate, fmtInt, fmtSayi, type Column } from '../../ui'
import { IndirDugmesi } from '../../components/IndirmeBildirimi'
import type { Katalog, KatalogSutun } from '../../ui/tabloKurali'
import { TESIS_SUTUNU, katalogKolonu } from '../satinalma/tabloFiltreBag'
import type { FaturaAlt, GorunenSatir, Grup, KanitKaydi, Kuyruk, Satir } from './veri'
import { KURAL_ADI, faturaNolari } from './veri'

export interface Acicilar {
  kalem: (id: number) => void
  siparis: (id: number) => void
  tedarikci: (id: number) => void
  /** grup başlığındaki "Excel · bu tedarikçi" adresi */
  tedarikciExcel: (supplierId: number) => string
}

const tl = (v: number | null) => (v !== null ? fmtAmount(v) : <NoData>tutar yok</NoData>)
const miktar = (v: number | null, unit: string | null) => (v !== null ? `${fmtSayi(v) ?? '—'}${unit ? ` ${unit}` : ''}` : <NoData />)
const kes = (t: string | null) => <span className="dui-truncate" title={t ?? undefined}>{t ?? '—'}</span>

function TedarikciAdi({ s, ac }: { s: { supplierId: number | null; supplier: string | null }; ac: Acicilar }) {
  if (s.supplierId === null) return kes(s.supplier)
  const id = s.supplierId
  return (
    <EntityLink onOpen={() => ac.tedarikci(id)} title={s.supplier ?? undefined}>
      <span className="dui-truncate">{s.supplier ?? `#${id}`}</span>
    </EntityLink>
  )
}

/** Grup başlığı (tedarikçiye göre). Tur 63-G: ortak tablonun TAM SATIRI (`DataTable tamSatir`) — sütun ızgarasına bağlı
 *  değil, tablonun görünür genişliğine yayılır: kod · ad + Excel (bu tedarikçi) · grup tutarı · özet (en erken termin / en
 *  eski gecikme · kalem · VKN). Eskiden parçalar sütunlara dağılıyordu (dar ilk sütunda taşma; sütun sırası / genişliği
 *  değişince parçalar yer değiştiriyordu). Sığmazsa sondan (VKN) kesilir, tam metin ipucunda. Gruplama satınalmacının kendi
 *  işi içindir — iletişim alanı, gönderilen liste, baskı YOK. */
export function grupKodu(g: Grup): ReactNode {
  return <span className="dui-grup-kod" data-testid="acik-grup">{g.supplierCode ?? <NoData />}</span>
}
/** Ad (uzunsa üç nokta, tam ad ipucunda) + yanında Excel (bu tedarikçi) — `dui-overflow`: ad daralır, düğme kesilmez. */
export function grupAdi(g: Grup, ac: Acicilar): ReactNode {
  return (
    <span className="dui-overflow">
      <strong>
        <TedarikciAdi s={g} ac={ac} />
      </strong>
      {grupExcel(g, ac)}
    </span>
  )
}
/** Grup özeti düz metni — tarih / gecikme ÖNDE (sığmazsa sondaki VKN kesilir); hücre, ölçü ve ipucu aynı kaynaktan. */
export function grupOzetMetni(g: Grup, kuyruk: Kuyruk): string {
  return [
    kuyruk === 'gelecek' && g.enErkenTermin ? `en erken ${fmtDate(g.enErkenTermin)}` : null,
    kuyruk === 'gecikmis' && g.enEskiGecikme !== null ? `en eski ${fmtInt(g.enEskiGecikme)} gün` : null,
    g.kalem !== null ? `${fmtInt(g.kalem)} kalem` : null,
    g.supplierVkn ? `VKN ${g.supplierVkn}` : null,
  ]
    .filter(Boolean)
    .join(' · ')
}
export function grupOzeti(g: Grup, kuyruk: Kuyruk): ReactNode {
  const metin = grupOzetMetni(g, kuyruk)
  return (
    <span className="dui-card__sub dui-truncate" data-testid="acik-grup-ozet" title={metin}>
      {metin}
    </span>
  )
}
export function grupTutari(g: Grup, kuyruk: Kuyruk): ReactNode {
  if (g.tutar === null) return null
  const ad = kuyruk === 'fatura' ? 'fark' : kuyruk === 'baglanti' ? 'tutar' : 'kalan'
  return <strong title={`grup ${ad} · TL`}>{fmtAmount(g.tutar, 'TL')}</strong>
}
export function grupSatiri(g: Grup, kuyruk: Kuyruk, ac: Acicilar): ReactNode {
  return (
    <span className="dui-overflow" data-testid="acik-grup-satiri" title={`${g.supplierCode ?? ''} ${g.supplier ?? ''} · ${grupOzetMetni(g, kuyruk)}`.trim()}>
      <span className="dui-overflow">
        {grupKodu(g)}
        {grupAdi(g, ac)}
      </span>
      {grupTutari(g, kuyruk)}
      {grupOzeti(g, kuyruk)}
    </span>
  )
}
export function grupExcel(g: Grup, ac: Acicilar): ReactNode {
  return g.supplierId !== null ? (
    <IndirDugmesi url={ac.tedarikciExcel(g.supplierId)} excel testId={`acik-grup-excel-${g.supplierId}`} grupIkonu etiket={`Excel indir: ${g.supplier ?? 'tedarikçi'}`}>
      <Icon name="download" />
      <span className="dui-grup-indir__ad">Excel</span>
    </IndirDugmesi>
  ) : null
}

/** Kanıt tarafının parçaları (düz metin + vurgu bayrağı) — hem görünür satır hem tam metin ipucu (`title`) aynı kaynaktan. */
interface Parca {
  metin: string
  vurgu: boolean
}
function tarafParcalari(k: KanitKaydi, cakisan: string[]) {
  const p = (alan: string | null, metin: string): Parca => ({ metin, vurgu: alan === null || cakisan.includes(alan) })
  const ayrinti: Parca[] = []
  if (k.supplierCode) ayrinti.push({ metin: k.supplierCode, vurgu: false })
  if (k.faturaNo) ayrinti.push(p('fatura_no', `fatura ${k.faturaNo}`))
  if (k.irsaliyeNo) ayrinti.push(p('irsaliye_no', `irsaliye ${k.irsaliyeNo}`))
  if (k.tur === 'siparis' && k.siparisTarihi) ayrinti.push(p('tarih', `sipariş ${fmtDate(k.siparisTarihi)}`))
  else if (k.faturaTarihi) ayrinti.push(p('tarih', fmtDate(k.faturaTarihi) ?? ''))
  if (k.tur === 'aday' && k.siparisBr !== null) ayrinti.push(p('fiyat', `sipariş ${fmtAnlamli(k.siparisBr)} ${k.pb ?? ''}`.trim()))
  if (k.tur === 'fatura' && k.faturaBr !== null) ayrinti.push(p('fiyat', `fatura br ${fmtAnlamli(k.faturaBr)}`))
  if (k.tur === 'kalem' && cakisan.includes('fiyat') && k.faturaBr !== null) ayrinti.push(p(null, `fatura ${fmtAnlamli(k.faturaBr)} · sipariş ${fmtAnlamli(k.siparisBr)}`))
  if (k.tur === 'kalem' && cakisan.includes('gelen')) ayrinti.push(p(null, `gelen ${fmtSayi(k.gelen) ?? '—'}${k.unit ? ` ${k.unit}` : ''}`))
  if (k.sapmaPct !== null) ayrinti.push({ metin: `(${k.sapmaPct > 0 ? '+' : ''}${fmtSayi(k.sapmaPct)}%)`, vurgu: false })
  return {
    bas: k.tur === 'aday' ? 'Aday · açık kalem' : k.tur === 'siparis' ? 'Sipariş' : k.tur === 'fatura' ? 'Fatura' : null,
    ad: k.orderNo ?? (k.faturaNo ? `fatura ${k.faturaNo}` : '—'),
    tedarikci: k.supplier && k.tur !== 'fatura' && k.tur !== 'siparis' ? k.supplier : null,
    ayrinti,
  }
}
function tarafMetni(k: KanitKaydi, cakisan: string[]): string {
  const t = tarafParcalari(k, cakisan)
  return [[t.bas, t.ad, t.tedarikci].filter(Boolean).join(' '), ...t.ayrinti.map((x) => x.metin)].join(' · ')
}

/** Bir kanıt kaydı — SATIR İÇİ (inline) parçalar; kesme/üç nokta dıştaki tek satırlık kapta (KanitHucresi). */
function KanitTarafi({ k, cakisan, ac }: { k: KanitKaydi; cakisan: string[]; ac: Acicilar }) {
  const ac1 = () => {
    if ((k.tur === 'kalem' || k.tur === 'aday') && k.itemId !== null) ac.kalem(k.itemId)
    else if (k.orderId !== null) ac.siparis(k.orderId)
  }
  const t = tarafParcalari(k, cakisan)
  return (
    <span data-testid="kanit-taraf">
      {t.bas && <span className="dui-card__sub">{t.bas} </span>}
      {k.itemId !== null || k.orderId !== null ? <EntityLink onOpen={ac1}>{t.ad}</EntityLink> : t.ad}
      {t.tedarikci ? <span className="dui-card__sub"> {t.tedarikci}</span> : null}
      {t.ayrinti.length > 0 && (
        <span className="dui-card__sub">
          {' · '}
          {t.ayrinti.map((x, i) => (
            <span key={i}>
              {i > 0 ? ' · ' : ''}
              {x.vurgu ? <strong>{x.metin}</strong> : x.metin}
            </span>
          ))}
        </span>
      )}
    </span>
  )
}

/** Kanıt hücresinin satır yüksekliği (px): iki SABİT satır — kayıtlar (⇄) + neden. DataTable `rowHeight` ile verilir;
 *  her satır `dui-truncate` (tek satır, üç nokta), tam metin `title`'da → hücre satır yüksekliğini asla aşmaz (Tur 47-J). */
export const KANIT_SATIR_H = 56

/** Kanıt hücresi (karar 6): iki kayıt yan yana, arada ⇄; çakışan alan kalın; altında tek cümle neden. Her biri TEK satır:
 *  eskiden kayıtlar `dui-filterline` (flex-wrap) içinde blok öğelerdi → 3–4 satıra sarıp 36 px satırın altına taşıyordu. */
export function KanitHucresi({ s, ac }: { s: Satir; ac: Acicilar }) {
  const neden = s.neden ? (
    <span className="dui-card__sub dui-truncate" data-testid="kanit-neden" title={s.neden}>
      {s.neden}
    </span>
  ) : null
  if (s.yapisal) {
    const ust = `${s.orderType ?? '(tip yok)'} · ${fmtInt(s.kalemSayisi) ?? '—'} kalem · yapısal`
    return (
      <span className="dui-stack" data-testid="kanit-yapisal">
        <span className="dui-truncate" title={ust}>
          <strong>{s.orderType ?? '(tip yok)'}</strong> · {fmtInt(s.kalemSayisi)} kalem · yapısal
        </span>
        {neden}
      </span>
    )
  }
  const tam = kanitMetni(s)
  return (
    <span className="dui-stack" data-testid="kanit">
      <span className="dui-truncate" data-testid="kanit-kayitlar" title={tam}>
        {s.sol && <KanitTarafi k={s.sol} cakisan={s.cakisan} ac={ac} />}
        <span aria-label="karşı kayıt"> ⇄ </span>
        {s.sag && <KanitTarafi k={s.sag} cakisan={s.cakisan} ac={ac} />}
      </span>
      {neden}
    </span>
  )
}

function gelenMetni(s: Satir): string {
  if (s.gelen === null || s.gelen <= 0) return 'hiç gelmedi'
  return `${fmtSayi(s.gelen)} / ${fmtSayi(s.miktar) ?? '—'} geldi`
}

/** Kanıt hücresinin düz metni (sıralama + ölçüm + ipucu): iki çakışan kayıt "sol ⇄ sağ". */
function kanitMetni(s: Satir): string {
  return [s.sol ? tarafMetni(s.sol, s.cakisan) : null, s.sag ? tarafMetni(s.sag, s.cakisan) : null].filter(Boolean).join(' ⇄ ')
}

/**
 * Satır sütunları (kuyruğa göre); `grupla` iken grup başlığı tam satırdır (`grupSatiri`) — sütunlar yalnız kalem satırını çizer.
 * Mesaj 37: hiza · Mono · genişlik sütun TÜRÜNDEN (ui/sutunTurleri, 6 adım) — burada yalnız istisna yazılır (Kanıt).
 */
export function acikSutunlari(kuyruk: Kuyruk, alt: FaturaAlt, ac: Acicilar): Column<GorunenSatir>[] {
  const S = (f: (s: Satir) => ReactNode) => (r: GorunenSatir) => (r.tur === 'satir' ? f(r.satir) : null)
  const V = (f: (s: Satir) => string | number | null) => (r: GorunenSatir) => (r.tur === 'satir' ? f(r.satir) : null)
  const T = (f: (s: Satir) => string) => (r: GorunenSatir) => (r.tur === 'satir' ? f(r.satir) : '')
  const ilk = (baslik: string, f: (s: Satir) => ReactNode, deger: (s: Satir) => string | null, info?: string): Column<GorunenSatir> => ({
    key: 'ilk',
    header: baslik,
    info,
    cell: S(f),
    sortValue: V(deger),
    tur: kuyruk === 'baglanti' ? 'metin' : 'kod',
    phoneSlot: 'title',
  })
  const ted: Column<GorunenSatir> = { key: 'ted', header: 'Tedarikçi', cell: S((s) => <TedarikciAdi s={s} ac={ac} />), text: T((s) => s.supplier ?? ''), sortValue: V((s) => s.supplier), tur: 'metin', phoneSlot: 'meta' }
  const urun: Column<GorunenSatir> = { key: 'urun', header: 'Ürün', cell: S((s) => kes(s.product)), text: T((s) => s.product ?? ''), sortValue: V((s) => s.product), tur: 'metin', priority: 2 }
  const alici: Column<GorunenSatir> = { key: 'alici', header: 'Satınalmacı', cell: S((s) => s.buyer ?? <NoData />), sortValue: V((s) => s.buyer), tur: 'metin', priority: 3 }
  // Tur 48-J → 48-L: fatura para birimi dökümden (gerçek) ya da tahmin (sunucu acik_siparis.FATURA_PB) — satırda hangisi
  // olduğu yazılır (pano yalan söylemez): dökümden → kod, tahmin → "kod (tahmin)"; ipucu satır başına
  const fpbMetni = (s: Satir) => (s.faturaPb === null ? '' : s.faturaPbDokumden ? s.faturaPb : `${s.faturaPb} (tahmin)`)
  const fpb: Column<GorunenSatir> = { key: 'fpb', header: 'Fatura PB', info: FATURA_PB_IPUCU, cell: S((s) => (s.faturaPb !== null ? <span title={s.faturaPbDokumden ? 'dökümden' : FATURA_PB_TAHMIN}>{fpbMetni(s)}</span> : <NoData />)), text: T(fpbMetni), sortValue: V((s) => s.faturaPb), tur: 'durum', priority: 3 }
  // Tur 48-L: KDV durumu (dökümden 1/0); dahilse düşülen oran satırda — "Dahil (%20 düşüldü)" (oran varsayım, ipucunda)
  // Tur 48-T: oran yoksa / tutarsızsa tahmin yazılmaz — 'oran yok' / 'oran tutarsız'; ipucunda aday sapmalar (sunucu kdv_ipucu)
  const kdvMetni = (s: Satir) =>
    s.kdvDahil === 1
      ? s.kdvOrani !== null
        ? `Dahil (%${String(s.kdvOrani).replace('.', ',')} düşüldü)`
        : s.kdvDurumu === 'belirsiz'
          ? 'Dahil (oran yok)'
          : s.kdvDurumu === 'tutarsiz'
            ? 'Dahil (oran tutarsız)'
            : 'Dahil'
      : s.kdvDahil === 0
        ? 'Hariç'
        : ''
  const kdv: Column<GorunenSatir> = { key: 'kdv', header: 'KDV', info: KDV_IPUCU, cell: S((s) => (kdvMetni(s) ? (s.kdvIpucu ? <span title={s.kdvIpucu} data-testid="acik-kdv-ipucu">{kdvMetni(s)}</span> : kdvMetni(s)) : <NoData />)), text: T(kdvMetni), sortValue: V((s) => s.kdvDahil), tur: 'durum', priority: 3 }
  // Tur 48-J (karar: "fatura numarasına göre muhasebeye soracağım"): çok faturalı kalemde hepsi virgülle, tam liste ipucunda
  const fnoMetni = (s: Satir) => faturaNolari(s.faturaNo) ?? ''
  const fno: Column<GorunenSatir> = { key: 'fno', header: 'Fatura no', info: 'çok faturalı kalemde tüm fatura no’ları, virgülle', cell: S((s) => (s.faturaNo !== null ? kes(faturaNolari(s.faturaNo)) : <NoData />)), text: T(fnoMetni), sortValue: V((s) => faturaNolari(s.faturaNo)), tur: 'kod', priority: 2 }
  const starih: Column<GorunenSatir> = { key: 'starih', header: 'Sipariş tarihi', cell: S((s) => fmtDate(s.siparisTarihi) ?? <NoData />), sortValue: V((s) => s.siparisTarihi), tur: 'tarih', priority: 3 }
  const sbrMetni = (s: Satir) => (s.siparisBr !== null ? `${fmtSayi(s.siparisBr)} ${s.pb ?? ''}`.trim() : '')
  const gelenOrani = (s: Satir) => `${fmtSayi(s.gelen) ?? '—'} / ${fmtSayi(s.miktar) ?? '—'}`
  if (kuyruk === 'gelecek' || kuyruk === 'gecikmis') {
    const cols: Column<GorunenSatir>[] = [
      ilk('Sipariş no', (s) => s.orderNo ?? <NoData />, (s) => s.orderNo),
      ted,
      urun,
      kuyruk === 'gelecek'
        ? { key: 'sip', header: 'Siparişte', cell: S((s) => miktar(s.miktar, s.unit)), sortValue: V((s) => s.miktar), tur: 'sayi', priority: 3 }
        : { key: 'gelen', header: 'Gelen', info: 'gelen / sipariş miktarı', cell: S((s) => gelenMetni(s)), text: T(gelenMetni), sortValue: V((s) => s.gelen), tur: 'sayi', priority: 2 },
      { key: 'kalan', header: 'Kalan', info: 'sipariş − gelen (en az 0)', cell: S((s) => miktar(s.kalan, s.unit)), sortValue: V((s) => s.kalan), tur: 'sayi', priority: 2 },
      { key: 'tl', header: 'Kalan TL', info: 'açık kısmın tutarı · TL kur çevrimli · KDV hariç', cell: S((s) => tl(s.tutar)), sortValue: V((s) => s.tutar), tur: 'tutar', phoneSlot: 'value' },
      { key: 'termin', header: 'Termin', cell: S((s) => fmtDate(s.termin) ?? <NoData />), sortValue: V((s) => s.termin), tur: 'tarih', priority: 2 },
      kuyruk === 'gelecek'
        ? { key: 'gun', header: 'Termine', info: 'termine kalan gün (veri tarihine göre)', cell: S((s) => (s.gecikmeGun !== null ? `${fmtInt(-s.gecikmeGun || 0)} gün` : <NoData />)), sortValue: V((s) => (s.gecikmeGun !== null ? -s.gecikmeGun || 0 : null)), tur: 'sayi', phoneSlot: 'badge' } // gercek-sifir: −0 → 0 (null ayrı dalda)
        : { key: 'gun', header: 'Gecikme', info: 'veri tarihi − termin', cell: S((s) => (s.gecikmeGun !== null ? <TonDeger ton={s.gecikmeGun > 0 ? 'tehlike' : null} kelime="gecikmiş">{`${fmtInt(s.gecikmeGun)} gün`}</TonDeger> : <NoData />)), /* Tur 55: eşik = termin (gecikme > 0 gün) */ sortValue: V((s) => s.gecikmeGun), tur: 'sayi', phoneSlot: 'badge' },
    ]
    if (kuyruk === 'gecikmis')
      cols.push({ key: 'giris', header: 'Son giriş', info: 'son stok girişi · boşsa giriş olmamış (veri yok değil)', cell: S((s) => fmtDate(s.stokGirisi) ?? 'giriş yok'), sortValue: V((s) => s.stokGirisi), tur: 'tarih', priority: 3 })
    return [...cols, fpb, kdv, alici]
  }
  if (kuyruk === 'fatura') {
    const fark = alt === 'fiyat' || alt === 'miktar'
    return [
      ilk('Sipariş no', (s) => s.orderNo ?? <NoData />, (s) => s.orderNo),
      ted,
      urun,
      { key: 'sbr', header: 'Sipariş fiyatı', cell: S((s) => sbrMetni(s) || <NoData />), text: T(sbrMetni), sortValue: V((s) => s.siparisBr), tur: 'tutar', priority: 2 },
      { key: 'fbr', header: 'Fatura fiyatı', cell: S((s) => (s.faturaBr !== null && s.faturaBr > 0 ? fmtAnlamli(s.faturaBr) : <NoData>yok</NoData>)), sortValue: V((s) => (s.faturaBr !== null && s.faturaBr > 0 ? s.faturaBr : null)), tur: 'tutar', priority: 2 },
      { key: 'gelen', header: 'Gelen', info: 'fatura miktarı = mal kabulde gelen', cell: S(gelenOrani), text: T(gelenOrani), sortValue: V((s) => s.gelen), tur: 'sayi', priority: 3 },
      starih,
      { key: 'ftarih', header: 'Fatura tarihi', cell: S((s) => fmtDate(s.faturaTarihi) ?? <NoData />), sortValue: V((s) => s.faturaTarihi), tur: 'tarih', priority: 3 },
      fno,
      // Tur 90-B: kur notu — tutar boşsa "kur farkı olabilir" (fatura günü kuru yok, toplama girmez), doluysa kullanılan
      // fatura günü kuru ve kaynağı ipucunda
      { key: 'tl', header: fark ? 'Fark TL' : 'Tutar TL', info: fark ? 'fazla (+) / eksik (−) faturalanan · TL' : 'teslim alınan kısmın tutarı (gelen × sipariş fiyatı) · TL', cell: S((s) => (s.kurNotu ? <span title={s.kurNotu} data-testid="acik-kur-notu">{s.tutar === null ? <NoData>kur farkı olabilir</NoData> : tl(s.tutar)}</span> : tl(s.tutar))), sortValue: V((s) => s.tutar), tur: 'tutar', phoneSlot: 'value' },
      fpb,
      kdv,
      alici,
    ]
  }
  const kuralMetni = (s: Satir) => (s.kural ? `${s.kural} · ${KURAL_ADI[s.kural]}` : null)
  return [
    ilk('Kural', (s) => kuralMetni(s) ?? '—', kuralMetni),
    // istisna (gerekçe): iki kayıt + neden satırı birleşik hücre (64 px satır) — düz metinle ölçülemez, geniş esnek iz kalır
    { key: 'kanit', header: 'Kanıt', info: 'iki çakışan kayıt; çakışan alan kalın · altında neden', cell: S((s) => <KanitHucresi s={s} ac={ac} />), text: T(kanitMetni), sortValue: V((s) => kanitMetni(s) || null), tur: 'not', width: 'minmax(360px, 4fr)', phoneSlot: 'meta' },
    starih,
    fno,
    { key: 'tl', header: 'Tutar TL', info: 'bağlı kalemin tutarı · TL', cell: S((s) => tl(s.tutar)), sortValue: V((s) => s.tutar), tur: 'tutar', phoneSlot: 'value' },
    fpb,
    kdv,
    alici,
  ]
}

/**
 * Tur 48-J (kullanıcı "sütunlar hâlâ yetersiz"): kuyruğun ekran sütunlarında OLMAYAN kalem kataloğu sütunları (sipariş / onay
 * tarihi, talep eden, talep no, sipariş tipi, tedarikçi kodu, ürün kodu, birim, PB, kur, irsaliye no, serbest `alan:*` …) —
 * değer satırın `ham`ından (sunucu `ham_ekle` = kalem kataloğunun kendi gövdesi; Siparişler kalem tablosuyla aynı okuma
 * `katalogKolonu`). Sütun anahtarı = katalog anahtarı; görünürlüğü sütun seçicisi belirler (`gorunenAcikSutunlari`).
 */
export function acikKatalogKolonlari(katalog: Katalog | null, kuyruk: Kuyruk): Column<GorunenSatir>[] {
  if (!katalog) return []
  const ekranda = new Set(Object.values(acikTfKolonu(kuyruk)))
  const bos = { ham: {} as Record<string, unknown> }
  return katalog.sutunlar
    .filter((k) => k.grup !== 'kuyruk' && !ekranda.has(k.anahtar))
    .map((k): Column<GorunenSatir> => {
      const a = k.anahtar
      const temel = katalogKolonu<{ ham: Record<string, unknown> }>(k)
      const ham = (r: GorunenSatir) => (r.tur === 'satir' ? r.satir : bos)
      const fatura = a === 'invoice_no'
      return {
        ...temel,
        cell: (r) => (r.tur !== 'satir' ? null : fatura ? kes(faturaNolari(typeof r.satir.ham[a] === 'string' ? (r.satir.ham[a] as string) : null)) : temel.cell(ham(r))),
        text: (r) => (r.tur !== 'satir' ? '' : fatura ? (faturaNolari(typeof r.satir.ham[a] === 'string' ? (r.satir.ham[a] as string) : null) ?? '') : (temel.text?.(ham(r)) ?? '')),
        sortValue: (r) => {
          const v = r.tur === 'satir' ? r.satir.ham[a] : null
          return typeof v === 'number' || typeof v === 'string' ? v : null
        },
        // Tur 77: tesis tablet ve telefonda da görünür (telefon kartında alt satır); diğer katalog sütunları dar ekranda düşer
        ...(a === TESIS_SUTUNU ? {} : { priority: 3 as const }),
      }
    })
}

/**
 * Tur 47-M (karar 2026-10-12 "sütun başlıkları filtrelenemiyor"): kuyruk sütunu → sunucu KALEM kataloğu anahtarı (Mesaj 30
 * tablo filtresi; süzme sunucuda, TÜM kuyruk kümesine).
 */
export const ACIK_TF_KOLONU: Record<Kuyruk, Readonly<Record<string, string>>> = {
  gelecek: { ilk: 'order_no', ted: 'supplier_name', urun: 'product_name', sip: 'quantity', termin: 'promised_date', alici: 'buyer' },
  gecikmis: { ilk: 'order_no', ted: 'supplier_name', urun: 'product_name', gelen: 'received_qty', termin: 'promised_date', giris: 'stock_entry_date', alici: 'buyer' },
  fatura: { ilk: 'order_no', ted: 'supplier_name', urun: 'product_name', sbr: 'unit_price', fbr: 'invoice_unit_price', gelen: 'received_qty', starih: 'order_date', ftarih: 'invoice_date', fno: 'invoice_no', alici: 'buyer' },
  baglanti: { starih: 'order_date', fno: 'invoice_no', alici: 'buyer' },
}

/** Tur 48-D: kuyruk sunucu anahtarlarının öneki (kalem kataloğuna değil kuyruğun whitelist'ine gider). */
/** Tur 48-L: fatura PB / KDV ipuçları (sunucu metrikler.TANIM_FATURA_PB / TANIM_FATURA_KDV ile aynı anlam). */
const FATURA_PB_TAHMIN = 'tahmin — dökümde fatura para birimi yok: fatura / sipariş fiyat oranı kurla tutuyorsa TL, değilse kalemin para birimi'
const FATURA_PB_IPUCU = 'dökümdeki Fatura PB sütunundan; boşsa tahmin (satırda “tahmin” yazar): fatura / sipariş fiyat oranı kurla tutuyorsa TL, değilse kalemin para birimi; fatura fiyatı yoksa boş'
const KDV_IPUCU = 'dökümdeki KDV dahil (1 = fatura fiyatı KDV dahil, 0 = hariç); dahilse GERÇEK oran düşülür — dökümdeki Fatura KDV Oranı ya da kalemin KDV tutarı ÷ KDV hariç tutar (%20 / %10 / %1); oran yoksa “oran yok”, uymuyorsa “oran tutarsız” — fark doğrulanamaz, toplama girmez (tahmin yapılmaz); boş = bilinmiyor'
export const KUYRUK_TF_ONEK = 'kuyruk_'
/**
 * Tur 48-D: kuyruğa özel HESAP sütunları (Kalan, Kalan/Fark TL, Termine/Gecikme, Kural, Kanıt) → sunucu whitelist anahtarı +
 * filtre türü. Sunucu `app/services/analytics/acik_siparis.py` `kuyruk_sutunlari` ile AYNI (sapmayı
 * tests/test_t48d_acik_kuyruk_filtre.py yakalar). Süzme sunucuda, gövdenin kendi hesap sütununda (görünen = süzülen).
 */
export const ACIK_KUYRUK_TF: Record<Kuyruk, Readonly<Record<string, readonly [string, 'sayi' | 'durum' | 'metin']>>> = {
  gelecek: { kalan: ['kuyruk_kalan', 'sayi'], tl: ['kuyruk_tutar', 'sayi'], gun: ['kuyruk_termine', 'sayi'], fpb: ['kuyruk_fatura_pb', 'durum'], kdv: ['kuyruk_kdv', 'durum'] },
  gecikmis: { kalan: ['kuyruk_kalan', 'sayi'], tl: ['kuyruk_tutar', 'sayi'], gun: ['kuyruk_gecikme', 'sayi'], fpb: ['kuyruk_fatura_pb', 'durum'], kdv: ['kuyruk_kdv', 'durum'] },
  fatura: { tl: ['kuyruk_tutar', 'sayi'], fpb: ['kuyruk_fatura_pb', 'durum'], kdv: ['kuyruk_kdv', 'durum'] },
  baglanti: { ilk: ['kuyruk_kural', 'durum'], kanit: ['kuyruk_kanit', 'metin'], tl: ['kuyruk_tutar', 'sayi'], fpb: ['kuyruk_fatura_pb', 'durum'], kdv: ['kuyruk_kdv', 'durum'] },
}
/** Ekrandaki sütun sırası (katalog = sütun seçici sırası). */
const ACIK_SIRA: Record<Kuyruk, readonly string[]> = {
  gelecek: ['ilk', 'ted', 'urun', 'sip', 'kalan', 'tl', 'termin', 'gun', 'fpb', 'kdv', 'alici'],
  gecikmis: ['ilk', 'ted', 'urun', 'gelen', 'kalan', 'tl', 'termin', 'gun', 'giris', 'fpb', 'kdv', 'alici'],
  fatura: ['ilk', 'ted', 'urun', 'sbr', 'fbr', 'gelen', 'starih', 'ftarih', 'fno', 'tl', 'fpb', 'kdv', 'alici'],
  baglanti: ['ilk', 'kanit', 'starih', 'fno', 'tl', 'fpb', 'kdv', 'alici'],
}

/** Ekran sütunu → tablo filtresi anahtarı (kalem kataloğu + kuyruk hesabı). Her sütunun hunisi bu eşlemeden çizilir. */
export function acikTfKolonu(kuyruk: Kuyruk): Readonly<Record<string, string>> {
  return { ...ACIK_TF_KOLONU[kuyruk], ...Object.fromEntries(Object.entries(ACIK_KUYRUK_TF[kuyruk]).map(([k, [a]]) => [k, a])) }
}

/** Filtre çipi / pencere adı = ekrandaki başlık (kataloğun uzun adı değil — başlıkla çip aynı dili konuşur). */
const ACIK_TF_ADI: Readonly<Record<string, string>> = {
  order_no: 'Sipariş no', supplier_name: 'Tedarikçi', product_name: 'Ürün', quantity: 'Siparişte', received_qty: 'Gelen',
  promised_date: 'Termin', stock_entry_date: 'Son giriş', unit_price: 'Sipariş fiyatı', invoice_unit_price: 'Fatura fiyatı',
  invoice_date: 'Fatura tarihi', buyer: 'Satınalmacı', order_date: 'Sipariş tarihi', invoice_no: 'Fatura no',
  kuyruk_kalan: 'Kalan', kuyruk_termine: 'Termine', kuyruk_gecikme: 'Gecikme', kuyruk_kural: 'Kural', kuyruk_kanit: 'Kanıt',
  kuyruk_fatura_pb: 'Fatura PB', kuyruk_kdv: 'KDV',
}
function kuyrukTlAdi(kuyruk: Kuyruk, alt: FaturaAlt): string {
  if (kuyruk === 'fatura') return alt === 'fiyat' || alt === 'miktar' ? 'Fark TL' : 'Tutar TL'
  return kuyruk === 'baglanti' ? 'Tutar TL' : 'Kalan TL'
}
const KUYRUK_KURALI: Readonly<Record<string, string>> = {
  kuyruk_kalan: 'sipariş − gelen (en az 0)',
  kuyruk_termine: 'termine kalan gün (veri tarihine göre)',
  kuyruk_gecikme: 'veri tarihi − termin (gün)',
  kuyruk_kural: 'bağlanma kuralı a–f',
  kuyruk_kanit: 'iki çakışan kaydın no’ları, tedarikçisi ve neden cümlesi içinde arar',
  kuyruk_tutar: 'TL (kur çevrimli) · tutarı olmayan satır “boş” — 0 değil',
  kuyruk_fatura_pb: FATURA_PB_IPUCU,
  kuyruk_kdv: KDV_IPUCU,
}
/** Tur 48-J: varsayılan GİZLİ kuyruk hesabı sütunları (Sütunlar menüsünden seçilir). Tur 48-L: KDV fatura kuyruğunda
 *  varsayılan GÖRÜNÜR, diğer kuyruklarda gizli. */
const GIZLI_HESAP: ReadonlySet<string> = new Set(['kuyruk_fatura_pb', 'kuyruk_kdv'])
const gizliHesap = (kuyruk: Kuyruk, a: string) => GIZLI_HESAP.has(a) && !(kuyruk === 'fatura' && a === 'kuyruk_kdv')
/** Tur 48-E: Kural çipi / değeri "a · Aynı fatura no" (sunucu acik_siparis.KURAL_ETIKETI ile aynı biçim; çip "a" değil). */
export const KURAL_ETIKETI: Readonly<Record<string, string>> = Object.fromEntries(
  Object.entries(KURAL_ADI).map(([k, ad]) => [k, `${k} · ${ad}`]),
)
const HESAP_ETIKETI: Readonly<Record<string, Readonly<Record<string, string>>>> = { kuyruk_kural: KURAL_ETIKETI }

/** Sunucu kalem kataloğu → Açık siparişler kataloğu: kuyruğun sütunları (kalem + kuyruk hesabı, ekran sırasıyla) önce ve
 *  varsayılan görünür (GIZLI_HESAP hariç); Tur 48-J: kalem kataloğunun KALAN tüm sütunları (katalog sırasıyla) varsayılan
 *  gizli — Sütunlar menüsünden seçilir, hücre satırın `ham`ından (acikKatalogKolonlari). Kalem gövdesinde olmayan sütun
 *  (filtrelenmez — başka ekranın hesabı, ör. son alıma göre %) alınmaz. Kuyruk hesabı sütunları yalnız kendi kuyruğunda. */
export function acikKatalogu(k: Katalog, kuyruk: Kuyruk, alt: FaturaAlt = 'fiyat'): Katalog {
  const kalem = ACIK_TF_KOLONU[kuyruk]
  const hesap = ACIK_KUYRUK_TF[kuyruk]
  const bu = ACIK_SIRA[kuyruk].flatMap((c) => (kalem[c] ? [kalem[c]] : hesap[c] ? [hesap[c][0]] : []))
  // Tur 77: tesis katalogdaysa (kapı açık) kuyruğun sütunlarının hemen ardında ve varsayılan görünür; kapı kapalıyken katalogda yok
  const tesisVar = k.sutunlar.some((s) => s.anahtar === TESIS_SUTUNU)
  const diger = k.sutunlar.filter((s) => s.filtrelenir && !bu.includes(s.anahtar) && s.anahtar !== TESIS_SUTUNU).map((s) => s.anahtar)
  const byKey = new Map(k.sutunlar.map((s) => [s.anahtar, s]))
  const hesapSutunu = new Map(
    Object.values(hesap).map(([a, tur]): [string, KatalogSutun] => [
      a,
      { anahtar: a, ad: a === 'kuyruk_tutar' ? kuyrukTlAdi(kuyruk, alt) : (ACIK_TF_ADI[a] ?? a), grup: 'kuyruk', tur, varsayilanGorunur: !gizliHesap(kuyruk, a), filtrelenir: true, siralanir: false, veriYok: false, kural: KUYRUK_KURALI[a], ...(HESAP_ETIKETI[a] ? { etiketler: HESAP_ETIKETI[a] } : {}) },
    ]),
  )
  const sutunlar = [...bu, ...(tesisVar ? [TESIS_SUTUNU] : []), ...diger].flatMap((a) => {
    const h = hesapSutunu.get(a)
    if (h) return [h]
    const s = byKey.get(a)
    return s ? [{ ...s, ad: ACIK_TF_ADI[a] ?? s.ad, varsayilanGorunur: bu.includes(a) || a === TESIS_SUTUNU }] : []
  })
  const gruplar = k.gruplar.some((g) => g.anahtar === 'kuyruk') ? k.gruplar : [...k.gruplar, { anahtar: 'kuyruk', ad: 'Kuyruk hesabı' }]
  return { ...k, gruplar, sutunlar }
}

/** Sütun seçici: eşi katalogda olan sütun yalnız seçiliyse görünür; eşi katalogda olmayan hep görünür (sessiz kayıp yok).
 *  Tur 48-J: katalog sütunu (acikKatalogKolonlari — anahtarı katalog anahtarı) yalnız seçiliyse.
 *  Tur 63-B (karar: "sıraladım, Bitti dedim, tablo değişmedi"): SIRA = seçim sırası (`secili` — Sütunlar panelinin
 *  sırası). Eşi katalogda olmayan (seçilemeyen) sütun yerinde kalır; seçilebilen sütunların yuvaları seçim sırasıyla dolar. */
export function gorunenAcikSutunlari<T>(cols: Column<T>[], kuyruk: Kuyruk, secili: readonly string[], katalog?: Katalog | null): Column<T>[] {
  const m = acikTfKolonu(kuyruk)
  const var_ = katalog ? new Set(katalog.sutunlar.map((s) => s.anahtar)) : null
  // sütunun katalog anahtarı: ekran sütunu → eşlemesi; katalog sütunu → kendi anahtarı
  const anahtar = (c: Column<T>) => m[c.key] ?? c.key
  const secilebilir = (c: Column<T>) => var_ !== null && var_.has(anahtar(c))
  const gorunen = cols.filter((c) => !secilebilir(c) || secili.includes(anahtar(c)))
  const sirali = gorunen.filter(secilebilir).sort((a, b) => secili.indexOf(anahtar(a)) - secili.indexOf(anahtar(b)))
  let i = 0
  return gorunen.map((c) => (secilebilir(c) ? sirali[i++]! : c))
}

/** Tur 48-J: Excel'e giden görünür sütunlar — sunucu `sutunlar=` (kalem kataloğu + `kuyruk_` anahtarları).
 *  Tur 63-B: ekranla AYNI sıra = seçim sırası (`gorunenAcikSutunlari`), sabit ekran sırası değil. */
export function acikExcelSutunlari(_kuyruk: Kuyruk, secili: readonly string[], katalog: Katalog | null): string | undefined {
  if (!katalog) return undefined
  const var_ = new Set(katalog.sutunlar.map((s) => s.anahtar))
  const l = secili.filter((a) => var_.has(a))
  return l.length ? l.join(',') : undefined
}

/** Tur 63-G: başlıktan sürükle-bırak → sütun SEÇİMİNİN sırası (`sutunlar=`, panel ve Excel aynı listeyi okur — 63-B
 *  birebirliği). `yeni`: tablonun yeni ekran sırası (ekran anahtarları); ekran anahtarı kataloğa çevrilir. Yalnız seçili
 *  (görünür) sütunların sırası değişir; seçimde olup bu tabloda çizilmeyen anahtar yerinde (sonda) kalır. */
export function acikSiraDegis(yeni: readonly string[], kuyruk: Kuyruk, secili: readonly string[]): string[] {
  const m = acikTfKolonu(kuyruk)
  const sirali = [...new Set(yeni.map((k) => m[k] ?? k))].filter((a) => secili.includes(a))
  return [...sirali, ...secili.filter((a) => !sirali.includes(a))]
}
