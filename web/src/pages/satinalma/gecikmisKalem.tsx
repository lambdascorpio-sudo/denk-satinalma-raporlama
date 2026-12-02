/**
 * Risk › Gecikmiş açık kalem (Mesaj 14 N1 + N4, T15D). Veri `/api/analiz/gecikmis-kalem` — tanım sunucuda TEK yerde
 * (icgoru.gecikmis_kalem_ozeti); Risk sayacına giren sayı `/api/analytics/risk` → `totals.gecikmis_kalem` aynı fonksiyondan.
 * Durumlar: kilitli (termin hiç yok → sayı YOK, 0 yazılmaz) · hesaplandı + 0 (olumlu durum) · hesaplandı + liste.
 */
import { useTesisKapisi } from '../../shell/filters'
import { FiltreliDataTable, tesisKolonu } from './tabloFiltreBag'
import type { ReactNode } from 'react'
import {
  KpiStrip,
  NoData,
  NoticeCard,
  SearchSelect,
  fmtAmount,
  fmtDate,
  fmtInt,
  fmtOne,
  fmtScaled,
  TonDeger,
  type Column,
  type KpiCardProps,
} from '../../ui'
import { KatalogKilidi } from './kilit'
import { arr, num, obj, str } from './kapsam'

export interface GecikmisSatir {
  itemId: number
  orderId: number | null
  orderNo: string | null
  supplierId: number | null
  supplier: string | null
  companyId: number | null
  company: string | null
  /** Tur 77: sunucunun hazır etiketi; alan yoksa undefined ("atanmamış" denmez) */
  tesis?: string | null
  product: string | null
  termin: string | null
  gun: number | null
  teslim: string | null
  miktar: number | null
  alinan: number | null
  tutar: number | null
  kurYok: boolean
}
export interface GecikmisSecenek {
  id: number
  ad: string | null
  kalem: number | null
}
export interface GecikmisKalem {
  durum: 'kilitli' | 'hesaplandi'
  sayi: number | null
  terminliAcik: number | null
  tutar: number | null
  kurYok: number
  tutarYok: number
  ortGecikme: number | null
  enUzun: number | null
  enCok: { supplierId: number | null; supplier: string | null; kalem: number | null; tutar: number | null } | null
  iptal: number | null
  terminYok: number | null
  toplamKalem: number | null
  satirlar: GecikmisSatir[]
  tedarikciler: GecikmisSecenek[]
  firmalar: GecikmisSecenek[]
  /** kapı kapalıyken sunucu boş döner, seçici çizilmez */
  tesisler: GecikmisSecenek[]
  refDate: string | null
  kural: string | null
  tutarKurali: string | null
}

const secenekler = (v: unknown): GecikmisSecenek[] =>
  arr(v)
    .map((s) => ({ id: num(s.id) ?? -1, ad: str(s.ad), kalem: num(s.kalem) }))
    .filter((s) => s.id > 0)

export function parseGecikmisKalem(d: unknown): GecikmisKalem | null {
  const r = obj(d)
  if (!r) return null
  const ec = obj(r.en_cok_geciken)
  const sec = obj(r.secenekler)
  return {
    durum: r.durum === 'kilitli' ? 'kilitli' : 'hesaplandi',
    sayi: num(r.sayi),
    terminliAcik: num(r.terminli_acik),
    tutar: num(r.acik_tutar_try),
    kurYok: num(r.kur_yok) ?? 0,
    tutarYok: num(r.tutar_yok) ?? 0,
    ortGecikme: num(r.ort_gecikme),
    enUzun: num(r.en_uzun_gecikme),
    enCok: ec ? { supplierId: num(ec.supplier_id), supplier: str(ec.supplier_name), kalem: num(ec.kalem), tutar: num(ec.tutar_try) } : null,
    iptal: num(r.iptal_haric),
    terminYok: num(r.termin_yok),
    toplamKalem: num(r.toplam_kalem),
    satirlar: arr(r.satirlar)
      .map((s) => ({
        itemId: num(s.item_id) ?? -1,
        orderId: num(s.order_id),
        orderNo: str(s.order_no),
        supplierId: num(s.supplier_id),
        supplier: str(s.supplier_name),
        companyId: num(s.company_id),
        company: str(s.company_name),
        ...('tesis' in s ? { tesis: str(s.tesis) } : {}),
        product: str(s.product_name),
        termin: str(s.promised_date),
        gun: num(s.gecikme_gun),
        teslim: str(s.delivery_status),
        miktar: num(s.quantity),
        alinan: num(s.received_qty),
        tutar: num(s.acik_tutar_try),
        kurYok: s.kur_yok === true,
      }))
      .filter((s) => s.itemId > 0),
    tedarikciler: secenekler(sec?.tedarikciler),
    firmalar: secenekler(sec?.firmalar),
    tesisler: secenekler(sec?.tesisler),
    refDate: str(r.reference_date),
    kural: str(r.kural),
    tutarKurali: str(r.tutar_kurali),
  }
}

/** Teslim durumu metni: kısmi teslimde alınan / sipariş miktarı; hiç teslim yoksa "Teslim edilmedi". */
export function teslimMetni(s: Pick<GecikmisSatir, 'teslim' | 'miktar' | 'alinan'>): string {
  if (s.teslim === 'Kısmen') return s.alinan !== null && s.miktar !== null ? `Kısmi · ${fmtInt(s.alinan)} / ${fmtInt(s.miktar)}` : 'Kısmi'
  return s.teslim && s.teslim !== 'Hiç' ? s.teslim : 'Teslim edilmedi'
}

const olcekli = (v: number | null) => {
  const s = fmtScaled(v)
  return s ? `${s.value}${s.scale ? ` ${s.scale}` : ''}` : null
}

export function gecikmisKartlari(g: GecikmisKalem | null, loading: boolean): KpiCardProps[] {
  const kurNotu = g && (g.kurYok || g.tutarYok) ? ` · ${[g.kurYok ? `kur yok ${fmtInt(g.kurYok)}` : null, g.tutarYok ? `tutar yok ${fmtInt(g.tutarYok)}` : null].filter(Boolean).join(' · ')} kalem girmedi` : ''
  return [
    { id: 'gk-sayi', label: 'Gecikmiş açık kalem', value: fmtInt(g?.sayi), unit: 'kalem', loading, critical: (g?.sayi ?? 0) > 0,
      context: g?.terminliAcik !== null && g?.terminliAcik !== undefined ? `${fmtInt(g.terminliAcik)} terminli açık kalemden` : undefined },
    { id: 'gk-tutar', label: 'Açık tutar', value: olcekli(g?.tutar ?? null), unit: 'TL', loading,
      context: `TL · KDV hariç · yalnız teslim edilmemiş kısım${kurNotu}` },
    { id: 'gk-ort', label: 'Ortalama gecikme', value: g?.ortGecikme !== null && g?.ortGecikme !== undefined ? fmtOne(g.ortGecikme) : null, unit: 'gün', loading,
      context: g?.enUzun !== null && g?.enUzun !== undefined ? `en uzun ${fmtInt(g.enUzun)} gün` : undefined },
    g?.enCok
      ? { id: 'gk-ted', label: 'En çok geciken', value: g.enCok.supplier ?? '—', unit: 'tedarikçi', loading,
          context: `${fmtInt(g.enCok.kalem)} kalem · ${fmtAmount(g.enCok.tutar, 'TL') ?? 'tutar veri yok'}` }
      : { id: 'gk-ted', label: 'En çok geciken', value: null, unit: 'tedarikçi', loading, context: 'gecikmiş kalem yok' },
  ]
}

export function gecikmisSutunlari(tesisAcik = false): Column<GecikmisSatir>[] {
  return [
    { key: 'no', header: 'Sipariş', cell: (s) => s.orderNo ?? <NoData />, sortValue: (s) => s.orderNo, width: '130px', mono: true, priority: 2 },
    { key: 'ted', header: 'Tedarikçi', cell: (s) => <span className="dui-truncate" title={s.supplier ?? undefined}>{s.supplier ?? '—'}</span>, sortValue: (s) => s.supplier, width: 'minmax(170px, 2fr)', phoneSlot: 'title' },
    { key: 'urun', header: 'Kalem', cell: (s) => <span className="dui-truncate" title={s.product ?? undefined}>{s.product ?? '—'}</span>, sortValue: (s) => s.product, width: 'minmax(180px, 2fr)', phoneSlot: 'meta' },
    { key: 'termin', header: 'Termin', tur: 'tarih', cell: (s) => fmtDate(s.termin) ?? <NoData />, sortValue: (s) => s.termin, priority: 2 },
    { key: 'gun', header: 'Gecikme', tur: 'sayi', cell: (s) => (s.gun !== null ? <TonDeger ton={s.gun > 0 ? 'tehlike' : null} kelime="gecikmiş">{`${fmtInt(s.gun)} gün`}</TonDeger> : <NoData />), sortValue: (s) => s.gun, phoneSlot: 'badge' }, // Tur 55: eşik = termin (gecikme > 0 gün)
    { key: 'tutar', header: 'Tutar (TL)', tur: 'tutar', cell: (s) => (s.tutar !== null ? fmtAmount(s.tutar) : <NoData>{s.kurYok ? 'kur yok' : 'tutar yok'}</NoData>), sortValue: (s) => s.tutar, phoneSlot: 'value' },
    { key: 'teslim', header: 'Teslim durumu', cell: (s) => <span className="dui-truncate">{teslimMetni(s)}</span>, width: 'minmax(140px, 1.2fr)', priority: 2 },
    { key: 'firma', header: 'Firma', cell: (s) => <span className="dui-truncate">{s.company ?? '—'}</span>, sortValue: (s) => s.company, width: 'minmax(110px, 1fr)', priority: 3 },
    ...(tesisAcik ? [tesisKolonu<GecikmisSatir>((s) => s.tesis)] : []),
  ]
}

/** Sekme gövdesi: kilitli kart · olumlu durum · (KPI şeridi + süzgeç + liste). */
export function GecikmisKalemGovde({
  g,
  tedarikci,
  firma,
  tesis = null,
  onTedarikci,
  onFirma,
  onTesis,
  onOpen,
  onSuz,
  tamYuklu,
  tumunuYukle,
}: {
  g: GecikmisKalem
  tedarikci: number | null
  firma: number | null
  tesis?: number | null
  onTedarikci: (id: number | null) => void
  onFirma: (id: number | null) => void
  onTesis?: (id: number | null) => void
  onOpen: (s: GecikmisSatir) => void
  /** ekrandaki tablo filtresi → süzülmüş satırlar (Excel) */
  onSuz?: (rows: GecikmisSatir[] | null, etiketler: string[]) => void
  /** sayfalı liste: eldeki satırlar listenin tamamı mı; değilse tablo filtresi önce `tumunuYukle` ister */
  tamYuklu?: boolean
  tumunuYukle?: () => void
}): ReactNode {
  const tesisAcik = useTesisKapisi()
  if (g.durum === 'kilitli')
    return (
      <div data-testid="gecikmis-kilitli">
        <KatalogKilidi sutun="soz_teslim_tarihi" need="Söz verilen teslim tarihi sütunu" title="Söz verilen teslim tarihi sütununu yükleyin">
          Yüklü {fmtInt(g.toplamKalem) ?? '—'} kalemin hiçbirinde termin yok. Gecikme hesaplanamadığı için sayı gösterilmez; 0 gecikmiş kalem demek değildir.
        </KatalogKilidi>
      </div>
    )
  const suzgecli = tedarikci !== null || firma !== null || tesis !== null
  const secim = (xs: GecikmisSecenek[], tum: string) => [
    { value: '', label: tum },
    ...xs.map((x) => ({ value: String(x.id), label: `${x.ad ?? `#${x.id}`} · ${fmtInt(x.kalem)} kalem` })),
  ]
  return (
    <div className="dui-stack" data-testid="gecikmis-kalem">
      <KpiStrip cards={gecikmisKartlari(g, false)} label="Gecikmiş açık kalem göstergeleri" />
      <div className="dui-filterline" role="group" aria-label="Gecikmiş kalem süzgeci">
        <SearchSelect label="Tedarikçi" value={tedarikci === null ? '' : String(tedarikci)} options={secim(g.tedarikciler, 'Tüm tedarikçiler')} onChange={(v) => onTedarikci(v ? Number(v) : null)} />
        <SearchSelect label="Firma" value={firma === null ? '' : String(firma)} options={secim(g.firmalar, 'Tüm firmalar')} onChange={(v) => onFirma(v ? Number(v) : null)} />
        {tesisAcik && onTesis && (g.tesisler.length > 0 || tesis !== null) && (
          <SearchSelect label="Tesis" value={tesis === null ? '' : String(tesis)} options={secim(g.tesisler, 'Tüm tesisler')} onChange={(v) => onTesis(v ? Number(v) : null)} />
        )}
        {g.iptal !== null && g.iptal > 0 && <span className="dui-card__sub">İptal edilen {fmtInt(g.iptal)} kalem sayılmadı</span>}
      </div>
      {g.sayi === 0 ? (
        <NoticeCard kind="gercek-sifir" title={suzgecli ? 'Bu süzgeçte gecikmiş açık kalem yok' : `Gecikmiş açık kalem yok · ${fmtInt(g.terminliAcik)} terminli açık kalem süresi içinde`}>
          Terminli açık kalemlerin hepsi süresi içinde.{g.terminYok ? ` Termini olmayan ${fmtInt(g.terminYok)} kalem bu hesaba girmez.` : ''}
        </NoticeCard>
      ) : (
        <FiltreliDataTable tablo="gecikmis-kalem" onSuz={onSuz} rows={g.satirlar} refTarih={g.refDate} toplamSatir={g.sayi} tamYuklu={tamYuklu} tumunuYukle={tumunuYukle} columns={gecikmisSutunlari(tesisAcik)} rowKey={(s) => String(s.itemId)} label="Gecikmiş açık kalemler"
          onOpen={onOpen} height="fill" minWidth={860} empty={<NoticeCard kind="gercek-sifir" title="Gecikmiş açık kalem yok" />} />
      )}
    </div>
  )
}
