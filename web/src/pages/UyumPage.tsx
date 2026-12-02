/**
 * Süreç ve uyum (mesaj7 uyum-1440-r2) — kaynak `/api/analytics/uyum` (kurallar app/services/analytics/uyum.py).
 * Sayı, eşik, sıra ve cümle SUNUCUDAN gelir; burada hesap yapılmaz. Eksik veri "veri yok", kilitli kart gereken
 * ayarı/tabloyu söyler (0 çizilmez). İşaret yargı değildir: "onay kaydı boş" onaysız demek değildir.
 */
import { ayarYolu } from './ayarlar/yonlendirme'
import { excelSatirSuzgeci, satirAnahtari } from '../ui/tabloKurali'
import { FiltreliDataTable, TesisKirilimHucresi, tesisKirilimiVar, tesisKirilimKolonu, tesisKolonu, tesisMetni } from './satinalma/tabloFiltreBag'
import { useState } from 'react'
import { Link } from 'react-router'
import { buildUrl } from '../api/client'
import { useApiGet } from '../api/query'
import { useCurrentUser } from '../auth/MeContext'
import { errorText } from '../components/ErrorBox'
import { useDisaAktar } from '../components/indirme'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useDrawerStack } from '../drawer/drawerState'
import { useFilters, useTesisKapisi } from '../shell/filters'
import {
  Card,
  DecisionHeader,
  HBar,
  LinkButton,
  LockedPanel,
  NoData,
  NoticeCard,
  SeriesLegend,
  Skeleton,
  StackBar,
  StatusBadge,
  fmtAmount,
  fmtDate,
  fmtDec,
  fmtInt,
  fmtPct,
  minTableWidth,
  type Column,
  PanoSatir,
  EmptyState,
  ActionBar,
  PageFrame,
  MiniTable,
} from '../ui'
import { ApiKapsamDisi, kapsamDisiTuru, useFirmaVeriYokMetni, type KapsamDisiTur } from './mobil/FirmaYetkisi'
import { arr, num, obj, str, type Obj } from './satinalma/kapsam'
import { KatalogKilidi } from './satinalma/kilit'

// ── Veri ────────────────────────────────────────────────────────────────────

export interface Bant {
  label: string
  siparis: number
  harcama: number | null
  teklifsiz: number | null
  baglanamaz: number | null
  pct: number | null
  teklifliSiparis: number
  olasiSiparis: number
}
export interface SiparisSatiri {
  orderId: number | null
  orderNo: string | null
  supplier: string | null
  company: string | null
  /** sunucunun hazır etiketi; null = tesis atanmamış. `str()`den geçmez, tesis hücresi yorumlar. */
  tesis: unknown
  tutar: number | null
  gercekAdim: number | null
  yerTutucuAdim: number | null
}
export interface Bolunmus {
  firma: string | null
  /** sunucunun hazır etiketi; null = tesis atanmamış, yoksa yazılmaz */
  tesis?: unknown
  tedarikci: string | null
  gun: string | null
  parcalar: number[]
  toplam: number | null
  siparisler: number[]
}
export interface EtiketliOlcu {
  deger: number | null
  siparis: number
  ek: number | null
}
export type EtiketliKova = EtiketliOlcu & { tesis: unknown }
export interface EtiketliSatir extends EtiketliOlcu {
  etiket: string
  /** Tur 77: kapı kapalıyken boş; kova satırla aynı alanlardan okunur, toplanmaz */
  tesisKirilimi: EtiketliKova[]
}
export interface Uyum {
  cumle: string | null
  bantlar: Bant[]
  toplam: Bant | null
  kapsamaPct: number | null
  kurYokSiparis: number
  /** tutarı boş (kur var, tutar yok) sipariş — bantlara girmez */
  tutarBosSiparis: number
  /** eksi toplamlı (iade/alacak) sipariş — bant ve eşik listelerine girmez */
  eksi: { siparis: number; toplam: number | null }
  /** teklif dökümü yok ya da hiçbir kalem bağlanamıyor: teklifsiz payı yazılmaz */
  /** kapsamDisi: sütun kuralı teklifleri gizliyor — "Teklif dökümü gerekli" DEĞİL, veri yetkisi bildirimi (Tur 5 entegre O1) */
  bantKilit: { reason: string | null; column: string | null; kapsamDisi: KapsamDisiTur | null } | null
  onaysiz: { esik: string | null; siparis: number; toplam: number | null; enKucuk: number | null; rows: SiparisSatiri[]; kurYok: number; eksi: number }
  yerTutucu: { siparis: number; yalniz: number; kismi: number; toplam: number | null; rows: SiparisSatiri[] }
  bolunmus: { kilitli: boolean; reason: string | null; cift: number | null; toplam: number | null; rows: Bolunmus[]; sinirNotu: string | null }
  onayHizi: { rows: EtiketliSatir[]; azOrnek: EtiketliSatir[]; minSiparis: number | null; not: string | null }
  talepEden: { rows: EtiketliSatir[]; bos: number | null }
  talepDokumu: { kilitli: boolean; reason: string | null; column: string | null; kapsamDisi: KapsamDisiTur | null }
}

const bant = (r: Obj): Bant => ({
  label: str(r.label) ?? 'Toplam',
  siparis: num(r.siparis) ?? 0,
  harcama: num(r.harcama_try),
  teklifsiz: num(r.teklifsiz_try),
  baglanamaz: num(r.baglanamaz_try),
  pct: num(r.teklifsiz_pct),
  teklifliSiparis: num(r.teklifli_siparis) ?? 0,
  olasiSiparis: num(r.olasi_siparis) ?? 0,
})
const siparis = (r: Obj): SiparisSatiri => ({
  orderId: num(r.order_id),
  orderNo: str(r.order_no),
  supplier: str(r.supplier_name),
  company: str(r.company_name),
  tesis: r.tesis,
  tutar: num(r.tutar_try),
  gercekAdim: num(r.gercek_adim),
  yerTutucuAdim: num(r.yer_tutucu_adim),
})

const etiketliSatir = (olcu: (r: Obj) => EtiketliOlcu) => (r: Obj): EtiketliSatir => ({
  etiket: str(r.etiket) ?? '—',
  ...olcu(r),
  tesisKirilimi: arr(r.tesis_kirilimi).map((k) => ({ tesis: k.tesis, ...olcu(k) })),
})
const hizSatiri = etiketliSatir((r) => ({ deger: num(r.medyan_gun), siparis: num(r.siparis) ?? 0, ek: num(r.adim) }))
const talepSatiri = etiketliSatir((r) => ({ deger: num(r.siparis), siparis: num(r.siparis) ?? 0, ek: num(r.harcama_try) }))

export function parseUyum(raw: unknown): Uyum | null {
  const o = obj(raw)
  if (!o) return null
  const b = obj(o.bantlar) ?? {}
  const bb = obj(b.basis) ?? {}
  const on = obj(o.onaysiz) ?? {}
  const yt = obj(o.yer_tutucu) ?? {}
  const bo = obj(o.bolunmus) ?? {}
  const oh = obj(o.onay_hizi) ?? {}
  const te = obj(o.talep_eden) ?? {}
  const td = obj(o.talep_dokumu) ?? {}
  const sinirlar = arr(bo.sinirlar)
  const sinirMetni = [...new Set(sinirlar.map((s) => str(s.sinir_metin) ?? 'sınır yok'))]
  return {
    cumle: str(o.cumle),
    bantlar: arr(b.rows).map(bant),
    toplam: obj(b.toplam) ? bant(obj(b.toplam) as Obj) : null,
    kapsamaPct: num(obj(bb.kapsama)?.pct),
    kurYokSiparis: num(bb.kur_yok_siparis) ?? 0,
    tutarBosSiparis: num(bb.tutar_bos_siparis) ?? 0,
    eksi: { siparis: num(bb.eksi_tutar_siparis) ?? 0, toplam: num(bb.eksi_tutar_try) },
    bantKilit: b.status === 'kilitli' ? { reason: str(b.reason), column: str(b.column), kapsamDisi: kapsamDisiTuru(b.kapsam_disi) } : null,
    onaysiz: {
      esik: str(on.esik_metin),
      siparis: num(on.siparis) ?? 0,
      toplam: num(on.toplam_try),
      enKucuk: num(on.en_kucuk_try),
      rows: arr(on.rows).map(siparis),
      kurYok: num(obj(on.basis)?.kur_yok_siparis) ?? 0,
      eksi: num(obj(on.basis)?.eksi_tutar_siparis) ?? 0,
    },
    yerTutucu: {
      siparis: num(yt.siparis) ?? 0,
      yalniz: num(yt.yalniz_yer_tutucu) ?? 0,
      kismi: num(yt.kismi) ?? 0,
      toplam: num(yt.toplam_try),
      rows: arr(yt.rows).map(siparis),
    },
    bolunmus: {
      kilitli: bo.status === 'kilitli',
      reason: str(bo.reason),
      cift: num(bo.cift),
      toplam: num(bo.toplam_try),
      rows: arr(bo.rows).map((r) => ({
        firma: str(r.company_name),
        tesis: r.tesis,
        tedarikci: str(r.supplier_name),
        gun: str(r.gun),
        parcalar: (Array.isArray(r.parcalar_try) ? r.parcalar_try : []).filter((x): x is number => typeof x === 'number'),
        toplam: num(r.toplam_try),
        siparisler: (Array.isArray(r.siparisler) ? r.siparisler : []).filter((x): x is number => typeof x === 'number'),
      })),
      sinirNotu: sinirlar.length ? `onay sınırı: ${sinirMetni.join(' / ')}` : null,
    },
    onayHizi: {
      rows: arr(oh.rows).map(hizSatiri),
      azOrnek: arr(oh.az_ornek).map(hizSatiri),
      minSiparis: num(oh.min_siparis),
      not: str(obj(oh.basis)?.text),
    },
    talepEden: {
      rows: arr(te.rows).map(talepSatiri),
      bos: num(obj(te.basis)?.bos_alan_siparis),
    },
    talepDokumu: { kilitli: td.status === 'kilitli', reason: str(td.reason), column: str(td.column), kapsamDisi: kapsamDisiTuru(td.kapsam_disi) },
  }
}

const mn = (v: number | null) => fmtDec(v === null ? null : v / 1e6, 1)
const mn2 = (v: number | null) => fmtDec(v === null ? null : v / 1e6, 2)
const ILK = 8

// ── Kartlar ─────────────────────────────────────────────────────────────────

function BantDisi({ u }: { u: Uyum }) {
  return (
    <>
      {u.kurYokSiparis > 0 && ` Kur yok: ${fmtInt(u.kurYokSiparis)} sipariş bantlara girmedi.`}
      {u.tutarBosSiparis > 0 && ` Tutar boş: ${fmtInt(u.tutarBosSiparis)} sipariş bantlara girmedi.`}
      {u.eksi.siparis > 0 && ` Eksi tutar (iade): ${fmtInt(u.eksi.siparis)} sipariş · ${fmtAmount(u.eksi.toplam, 'TL') ?? '—'} — bantlara ve eşik listelerine girmedi.`}
    </>
  )
}

function BantKarti({ u }: { u: Uyum }) {
  const max = Math.max(0, ...u.bantlar.map((b) => b.harcama ?? 0))
  const ust = [...u.bantlar].reverse().find((b) => b.siparis > 0)
  if (u.bantKilit) {
    return (
      <Card title="Teklifsiz harcama · büyüklük bandına göre" sub="bant harcaması ve teklifsiz kısmı · Mn TL">
        {u.bantKilit.kapsamDisi ? (
          <ApiKapsamDisi tur={u.bantKilit.kapsamDisi} />
        ) : (
          <KatalogKilidi sutun="teklif" need={u.bantKilit.column ?? 'Teklif dökümü'} yedek={null}>
            {u.bantKilit.reason ?? 'Teklif dökümü yüklenmedi.'} Teklif verisi olmadan “teklifsiz” denmez.
          </KatalogKilidi>
        )}
        <span className="dui-card__sub" data-testid="bant-disi">
          {u.toplam && `${fmtInt(u.toplam.siparis)} sipariş · ${mn(u.toplam.harcama) ?? '—'} Mn bantlarda.`}
          <BantDisi u={u} />
        </span>
      </Card>
    )
  }
  return (
    <Card title="Teklifsiz harcama · büyüklük bandına göre" sub="bant harcaması ve teklifsiz kısmı · Mn TL">
      <MiniTable
        tabloAdi="Teklifsiz harcama bantları"
        label="Teklifsiz harcama bantları"
        head={['bant', 'sipariş', 'bant harcaması', 'teklifsiz']}
        turler={['metin', 'sayi', 'metin', 'sayi']}
        rows={[
          ...u.bantlar.map((b) => ({
            key: b.label,
            cells: [
              b.label,
              fmtInt(b.siparis),
              b.harcama && max > 0 ? (
                <StackBar
                  genislik={Math.max(2, (b.harcama / max) * 100)}
                  legend={false}
                  label={`${b.label} bandı: teklifsiz ${fmtPct(b.pct) ?? '—'}`}
                  segments={[
                    { key: 'ts', label: 'teklifsiz', value: b.teklifsiz ?? 0, tone: 0, title: `teklifsiz ${mn(b.teklifsiz)} Mn` },
                    { key: 'bg', label: 'bağlanamadı', value: b.baglanamaz ?? 0, tone: 'yok', title: `teklife bağlanamadı ${mn(b.baglanamaz)} Mn` },
                    { key: 'tl', label: 'teklifli', value: Math.max(0, (b.harcama ?? 0) - (b.teklifsiz ?? 0) - (b.baglanamaz ?? 0)), tone: 1, title: 'teklifli' },
                  ]}
                />
              ) : (
                <NoData>bantta sipariş yok</NoData>
              ),
              b.pct === null ? <NoData /> : `${mn(b.teklifsiz)} · ${fmtPct(b.pct, { signed: false })} / ${mn(b.harcama)}`,
            ],
          })),
          ...(u.toplam
            ? [
                {
                  key: 'toplam',
                  cells: [
                    <strong key="t">Toplam</strong>,
                    fmtInt(u.toplam.siparis),
                    <span key="h" className="dui-num">{mn(u.toplam.harcama) ?? '—'}</span>,
                    u.toplam.pct === null ? <NoData /> : `${mn(u.toplam.teklifsiz)} · ${fmtPct(u.toplam.pct)}`,
                  ],
                },
              ]
            : []),
        ]}
      />
      <SeriesLegend
        label="Bant çubuğu lejantı"
        items={[
          { key: 'ts', label: 'teklifsiz', tone: 0 },
          { key: 'tl', label: 'teklifli', tone: 1 },
        ]}
      />
      <span className="dui-card__sub">
        Çubuk uzunluğu bant harcaması, ilk parça teklifsiz; taralı kısım teklife bağlanamayan (ürünü yok, kodu belirsiz ya da firmanın teklif dökümü yok) kalemler.
        {ust && ` ${ust.label} bandında ${fmtInt(ust.siparis)} siparişin ${fmtInt(ust.teklifliSiparis)}’inde teklif var.`}
        {ust && ust.olasiSiparis > 0 && ` ${fmtInt(ust.olasiSiparis)} siparişte yalnız olası teklif var (talep bağı yok, pencere eşleşmesi; teklifli sayılmaz).`}
        {` Teklif eşleşmesi ürün koduyla (kalemlerin ${fmtPct(u.kapsamaPct) ?? '—'}’i bağlı).`}
        <BantDisi u={u} />
      </span>
    </Card>
  )
}

function OnaysizKarti({ u, onSuz }: { u: Uyum; onSuz?: (rows: SiparisSatiri[] | null, etiketler: string[]) => void }) {
  const { open } = useDrawerStack()
  const [ytAcik, setYtAcik] = useState(false)
  const tesisAcik = useTesisKapisi()
  const cols: Column<SiparisSatiri>[] = [
    { key: 'no', header: 'Sipariş', cell: (r) => r.orderNo ?? <NoData />, width: '130px', mono: true, phoneSlot: 'meta' },
    { key: 'ted', header: 'Tedarikçi', cell: (r) => <span className="dui-truncate" title={r.supplier ?? undefined}>{r.supplier ?? <NoData />}</span>, width: 'minmax(120px, 2fr)', phoneSlot: 'title' },
    { key: 'firma', header: 'Firma', cell: (r) => <span className="dui-truncate" title={r.company ?? undefined}>{r.company ?? <NoData />}</span>, width: 'minmax(100px, 1fr)', priority: 2 },
    ...(tesisAcik ? [tesisKolonu<SiparisSatiri>((r) => r.tesis)] : []),
    { key: 'tutar', header: 'Mn TL', tur: 'tutar', cell: (r) => mn2(r.tutar) ?? <NoData />, phoneSlot: 'value' },
  ]
  const ytCols: Column<SiparisSatiri>[] = [
    ...cols.filter((c) => c.key !== 'ted' && c.key !== 'tutar'),
    { key: 'adim', header: 'Adım', info: 'Gerçek / yer tutucu adım', cell: (r) => `${fmtInt(r.gercekAdim) ?? '—'} / ${fmtInt(r.yerTutucuAdim) ?? '—'}`, width: '170px', mono: true },
    cols[cols.length - 1] as Column<SiparisSatiri>,
  ]
  const ac = (r: SiparisSatiri) => {
    if (r.orderId !== null) open({ kind: 'siparis', id: r.orderId })
  }
  return (
    <Card
      title={`${u.onaysiz.esik ?? 'Eşik'} üstü, onay kaydı boş`}
      right={<span className="dui-num">{`${fmtInt(u.onaysiz.siparis)} sipariş · ${u.onaysiz.toplam !== null ? `${mn(u.onaysiz.toplam)} Mn` : '—'}`}</span>}
    >
      <FiltreliDataTable
        tablo="uyum-onaysiz"
        onSuz={onSuz}
        rows={u.onaysiz.rows}
        columns={cols}
        rowKey={(r) => String(r.orderId ?? r.orderNo)}
        label="Eşik üstü onay kaydı boş siparişler"
        sayfaBoyu={20}
        onOpen={ac}
        minWidth={minTableWidth(cols)}
        empty={<NoticeCard kind="gercek-sifir" title="Eşik üstünde onay kaydı boş sipariş yok" />}
      />
      <span className="dui-card__sub">
        {u.onaysiz.enKucuk !== null && `en küçüğü ${mn2(u.onaysiz.enKucuk)} Mn · `}sıra tutara göre · eşik Ayarlar’dan · onay kaydı boş, onaysız demek değildir
        {u.onaysiz.kurYok > 0 && ` · kur yok ${fmtInt(u.onaysiz.kurYok)} sipariş değerlendirilemedi`}
        {u.onaysiz.eksi > 0 && ` · eksi tutar (iade) ${fmtInt(u.onaysiz.eksi)} sipariş listeye girmez`}
      </span>
      <NoticeCard
        kind="bilgi"
        title="Yer tutucu onaylar ayrı sayılır"
        action={
          u.yerTutucu.siparis > 0 ? (
            <LinkButton onClick={() => setYtAcik((v) => !v)}>{ytAcik ? 'Listeyi kapat' : `${fmtInt(u.yerTutucu.siparis)} siparişi aç`}</LinkButton>
          ) : undefined
        }
      >
        Onay tarihi 01.01.2100 olan (ERP yer tutucusu) ya da onaylayanı boş adım onay sayılmaz: {fmtInt(u.yerTutucu.siparis)} sipariş ({fmtInt(u.yerTutucu.yalniz)} hiç gerçek onayı yok,{' '}
        {fmtInt(u.yerTutucu.kismi)} kısmi){u.yerTutucu.toplam !== null && `, ${mn(u.yerTutucu.toplam)} Mn`}.
      </NoticeCard>
      {ytAcik && (
        <FiltreliDataTable tablo="uyum-yer-tutucu" rows={u.yerTutucu.rows} columns={ytCols} rowKey={(r) => String(r.orderId ?? r.orderNo)} label="Yer tutucu onaylı siparişler" onOpen={ac} minWidth={minTableWidth(ytCols)} />
      )}
    </Card>
  )
}

export function BolunmusKarti({ u, admin }: { u: Uyum; admin: boolean }) {
  const b = u.bolunmus
  const tesisAcik = useTesisKapisi()
  const tesisEki = (v: unknown) => {
    const t = tesisAcik ? tesisMetni(v) : null
    return t ? ` · ${t}` : ''
  }
  return (
    <Card title="Onay sınırı altı bölünmüş sipariş" sub="aynı gün grubu (firma + tedarikçi) · parçalar onay sınırının altında, toplamı üstünde">
      {b.kilitli ? (
        <LockedPanel
          need="onay sınırı"
          action={admin ? <Link className="dui-link" to={ayarYolu('kurallar', 'ekip', { vurgu: 'onay_siniri' })}>Ayarlar’dan sınır girin</Link> : 'Yönetici Ayarlar’dan sınır girer.'}
        >
          {b.reason ?? 'Onay sınırı ayarlanmamış.'} Sınır olmadan bölünme iddia edilmez.
        </LockedPanel>
      ) : (
        <>
          <span className="dui-num" data-testid="bolunmus-ozet">
            {fmtInt(b.cift)} çift{b.toplam !== null && ` · ${mn(b.toplam)} Mn`}
          </span>
          {b.rows.length === 0 ? (
            <NoticeCard kind="gercek-sifir" title="Sınırı parçalayarak aşan grup yok" />
          ) : (
            <div className="dui-stack" aria-label="Bölünmüş sipariş grupları">
              {b.rows.slice(0, ILK).map((r) => (
                <HBar
                  key={`${r.gun}-${r.siparisler.join('-')}`}
                  label={
                    <span className="dui-truncate" title={`${r.tedarikci ?? '—'} · ${r.firma ?? '—'}${tesisEki(r.tesis)}`}>
                      <strong>{r.tedarikci ?? '—'}</strong> · {r.firma ?? '—'}{tesisEki(r.tesis)}
                    </span>
                  }
                  value={r.toplam}
                  max={Math.max(0, ...b.rows.map((x) => x.toplam ?? 0))}
                  tone="uyari"
                  valueText={mn2(r.toplam)}
                  note={`${fmtDate(r.gun) ?? '—'} · ${r.parcalar.map((p) => mn2(p)).join(' + ')}`}
                />
              ))}
            </div>
          )}
          <span className="dui-card__sub">
            Mn TL · {b.sinirNotu ?? ''} · sınır Ayarlar’dan (firma başına){b.rows.length > ILK && ` · ilk ${ILK} grup gösterildi (toplam ${fmtInt(b.rows.length)})`}
          </span>
        </>
      )}
    </Card>
  )
}

function SiraliCubuk({ rows, bicim, bos, ad }: { rows: EtiketliSatir[]; bicim: (r: EtiketliOlcu) => string; bos: string; ad: string }) {
  const [hepsi, setHepsi] = useState(false)
  const max = Math.max(0, ...rows.map((r) => r.deger ?? 0))
  const gorunen = hepsi ? rows : rows.slice(0, ILK)
  if (rows.length === 0) return <EmptyState kind="veri-yok" title={bos} />
  return (
    <div className="dui-stack" aria-label={ad}>
      {gorunen.map((r) => (
        <HBar key={r.etiket} label={<span className="dui-truncate" title={r.etiket}>{r.etiket}</span>} value={r.deger} max={max} valueText={bicim(r)} note={r.tesisKirilimi.length ? <TesisKirilimHucresi satirlar={r.tesisKirilimi} deger={bicim} /> : undefined} />
      ))}
      {rows.length > ILK && (
        <LinkButton onClick={() => setHepsi((v) => !v)}>{hepsi ? `ilk ${ILK}’i göster` : `tümünü göster (${fmtInt(rows.length)})`}</LinkButton>
      )}
    </div>
  )
}

const hizMetni = (r: EtiketliOlcu) => fmtDec(r.deger, 1) ?? '—'
const AZ_ORNEK_SUTUNLARI: Column<EtiketliSatir>[] = [
  { key: 'onaylayan', header: 'onaylayan', cell: (r) => r.etiket, text: (r) => r.etiket },
  { key: 'siparis', header: 'sipariş', tur: 'sayi', cell: (r) => fmtInt(r.siparis), sortValue: (r) => r.siparis },
  { key: 'medyan', header: 'medyan gün', tur: 'sayi', cell: hizMetni, sortValue: (r) => r.deger },
]

function AzOrnek({ u }: { u: Uyum }) {
  const [acik, setAcik] = useState(false)
  const az = u.onayHizi.azOrnek
  if (az.length === 0) return null
  const sutunlar = tesisKirilimiVar(az, (r) => r.tesisKirilimi)
    ? [...AZ_ORNEK_SUTUNLARI, tesisKirilimKolonu<EtiketliSatir, EtiketliKova>((r) => r.tesisKirilimi, (k) => `${hizMetni(k)} gün · ${fmtInt(k.siparis)} sipariş`)]
    : AZ_ORNEK_SUTUNLARI
  return (
    <>
      <span className="dui-card__sub" data-testid="az-ornek">
        az örnek ({fmtInt(u.onayHizi.minSiparis) ?? '—'} siparişten az): {fmtInt(az.length)} onaylayan · sıralamaya girmez, eşik Ayarlar’dan{' '}
        <LinkButton onClick={() => setAcik((v) => !v)}>{acik ? 'gizle' : 'göster'}</LinkButton>
      </span>
      {acik && (
        <FiltreliDataTable tablo="uyum-az-ornek" label="Az örnekli onaylayanlar" rows={az} rowKey={(r) => r.etiket} columns={sutunlar} />
      )}
    </>
  )
}

// ── Ekran ──────────────────────────────────────────────────────────────────

export function UyumPage() {
  const { apiQuery } = useFilters()
  const me = useCurrentUser()
  const q = useApiGet('/api/analytics/uyum', { query: apiQuery })
  const u = q.data !== undefined ? parseUyum(q.data) : null
  const admin = me.role === 'admin'
  // Sütun kuralı altında görünmeyen sipariş "yok" diye iddia edilmez (useFirmaVeriYokMetni deseni, KAPI Tur 5 küçükler)
  const { kisitli, neden: kisitNedeni } = useFirmaVeriYokMetni()
  // Tur 19A1: pano — ekrandaki kart tabloları tek dosyada (ana sayfa: Onay kaydı boş), ekrandaki süzgeçle
  // ana tablonun (Onay kaydı boş) ekran filtresi → Excel satırları (sunucu `ana.anahtar` = sipariş kimliği); kartlar ayrı daralır
  const [suz, setSuz] = useState<{ anahtarlar: string[]; etiketler: string[] } | null>(null)
  const disaAktar = useDisaAktar({ secimSayisi: 0, secimUrl: null, listeUrl: buildUrl('/api/export/uyum.xlsx', null, { ...apiQuery, ...excelSatirSuzgeci(suz?.anahtarlar ?? null, suz?.etiketler) }) })
  // Tur 48-H (KAPI karar 4): Excel sayfa başlığında değil ana tablonun (Onay kaydı boş) çatısında
  const excelE = useExcelEylemi(disaAktar, { sayi: 'Tüm tablolar tek dosyada', testId: 'uyum-excel' })

  return (
    <PageFrame density="pano" className="page dui-listpage dui-listpage--pano dui-pano" eylemler={<ActionBar eylemler={{ excel: excelE }} label="Uyum eylemleri" />}>
      <DecisionHeader
        title="Süreç ve uyum"
        parts={u?.cumle ? [u.cumle] : []}
        rule="kurallar Ayarlar’da · işaret yargı değildir · tutarlar KDV hariç, TL (kur çevrimli; kursuz sipariş hariç)"
        status={
          q.isPending ? (
            <Skeleton layout="kart" adet={1} label="Süreç ve uyum yükleniyor" />
          ) : q.isError ? (
            <NoticeCard kind="hata" title="Süreç ve uyum alınamadı">
              {errorText(q.error)} — ekranda eski sayı bırakılmaz.
            </NoticeCard>
          ) : u && !u.cumle && (u.toplam?.siparis ?? 0) === 0 ? (
            <EmptyState kind={kisitli ? 'yetki-yok' : 'veri-yok'}
              title={kisitli ? `Veri yetkinizde bu seçimde tutarı bilinen sipariş yok (${kisitNedeni})` : 'Bu seçimde tutarı bilinen sipariş yok'}
            />
          ) : undefined
        }
      >
      </DecisionHeader>
      {u && (
        <>
          {/* Tur 70-B (karar: kartlar yan yana): boyu yakın üç kart bir satırda (bant ~406 · onay hızı ~369 · talep eden
              ~375); uzun onaysız tablosu ve kısa bölünmüş kartı kendi tam genişlik satırlarında — denge kuralı yığmaz. */}
          <PanoSatir>
            <BantKarti u={u} />
            <Card title="Onay hızı · onaylayana göre" sub="medyan gün · sipariş sayısı">
              <SiraliCubuk
                rows={u.onayHizi.rows}
                ad="Onay hızı"
                bos="Onay zaman damgası olan adım yok"
                bicim={(r) => `${hizMetni(r)} gün · ${fmtInt(r.siparis)}`}
              />
              <AzOrnek u={u} />
              <span className="dui-card__sub">Rol verisi yok: etiket ad · firma. Yer tutucu (2100) ya da adsız adım sayılmaz.</span>
            </Card>
            <Card title="Talep eden etkinliği" sub="siparişteki “talep eden” alanından">
              <SiraliCubuk rows={u.talepEden.rows} ad="Talep eden etkinliği" bos="Talep eden alanı dolu sipariş yok" bicim={(r) => `${fmtInt(r.siparis)} sipariş${r.ek !== null ? ` · ${fmtAmount(r.ek, 'TL')}` : ''}`} />
              {u.talepEden.bos !== null && u.talepEden.bos > 0 && (
                <span className="dui-card__sub">talep eden alanı boş: {fmtInt(u.talepEden.bos)} sipariş (ayrı sayılır, sıralamaya girmez)</span>
              )}
              {u.talepDokumu.kapsamDisi ? (
                <ApiKapsamDisi tur={u.talepDokumu.kapsamDisi} />
              ) : u.talepDokumu.kilitli ? (
                <KatalogKilidi sutun="talep_dokumu" need={u.talepDokumu.column ?? 'Talep dökümü'} yedek={null}>
                  {u.talepDokumu.reason}
                </KatalogKilidi>
              ) : (
                <span className="dui-card__sub">{/* Tur 52b ölçüm: cümle rozete sığmaz (1366'da sayfa taşıyordu) — rozet kısa, cümle alt metin */}<StatusBadge kind="kismi">kısmi</StatusBadge> {u.talepDokumu.reason ?? 'talep dökümü yüklü'}</span>
              )}
            </Card>
          </PanoSatir>
          <BolunmusKarti u={u} admin={admin} />
          <OnaysizKarti u={u} onSuz={(rows, etiketler) => setSuz(rows ? { anahtarlar: rows.map((r) => satirAnahtari(r.orderId)), etiketler } : null)} />
        </>
      )}
    </PageFrame>
  )
}
