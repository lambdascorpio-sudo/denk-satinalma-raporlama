/**
 * Kişi çekmecesi (Tur 31-B · m21-kisi-cekmece 1-2 → Tur 36-D · m25-kisi-r): sayfaya ait çekmece (çekmece yöneticisi,
 * 560 px, yan yana yerleşim, telefonda tam ekran). Sekmeler (K2): Özet (rol göstergeleri, ekip medyanına göre) · 12 ay
 * (sipariş · tutar · döngü süresi; kesikli ekip medyanı) · İşler (gerçek toplam, sayfalı) · Portföy (tedarikçiler tam
 * liste) · Süreç. Veri `GET /api/ekip/kisi/{kisi_id}`. Karşılaştırma tabanı "Tüm ekip" ↔ "Benzer portföy · N": iki medyan
 * da sunucudan (ekip_medyan / benzer_medyan); arayüz seçileni gösterir, hesaplamaz. `ekip.kisi` izni kuralı sunucuda
 * (değişmedi). İşler satırı mevcut sipariş çekmecesini YANINA açar (Mesaj 18 düzeni).
 */
import { FiltreliTotalList } from '../../ui/TotalList'
import { FiltreliDataTable } from '../satinalma/tabloFiltreBag'
import { useMemo, useRef, useState } from 'react'
import { useInfiniteQuery } from '@tanstack/react-query'
import { apiGet } from '../../api/client'
import { useApiGet, useApiGetWithBasis } from '../../api/query'
import { SATINALMACI_ADI_KAPALI, useSatinalmaciAdiKapali } from '../../auth/yetki'
import { errorText } from '../../components/ErrorBox'
import { useSayfaCekmecesi } from '../../drawer/cekmeceYoneticisi'
import { DRAWER_KINDS, useDrawerStack, type DrawerKind } from '../../drawer/drawerState'
import {
  Bilgi,
  Chip,
  DataTable,
  EntityLink,
  LineChart,
  MetricStrip,
  NoData,
  EmptyState,
  ErrorState,
  OverflowTabs,
  RefMark,
  SectionHead,
  Segmented,
  SekmeDizini,
  Skeleton,
  SourceLine,
  StatusBadge,
  fmtAmount,
  fmtDate,
  fmtInt,
  fmtOne,
  type Column,
  type LineSeries,
  type StripItem,
} from '../../ui'
import { parseFirms } from '../ayarlar/Kullanicilar'
import { KONUM_ETIKETI, ROL_ADI, ROL_HACIM, birimEki, digerRolMetni, kpiMetni, type KisiDetayi, type KisiSatiri, type KpiTanim, type Rol } from './ekipVeri'

type Sekme = 'ozet' | 'ay12' | 'isler' | 'portfoy' | 'surec'
type Taban = 'ekip' | 'benzer'
type IsSatiri = NonNullable<KisiDetayi['isler']>['satirlar'][number]
type Kademe = NonNullable<NonNullable<KisiDetayi['surec']>['kisi']>[number]
type PortfoyTedarikci = NonNullable<KisiDetayi['portfoy']>['tedarikciler'][number]
type PortfoyGrubu = NonNullable<KisiDetayi['portfoy']>['gruplar'][number]

const SEKMELER: readonly Sekme[] = ['ozet', 'ay12', 'isler', 'portfoy', 'surec']

/** Sekme tanımı (sekme → soru); sayılar veriden, bilinmiyorsa rozet yok. */
export function kisiSekmeleri(d: KisiDetayi | undefined): { key: Sekme; label: string; soru: string; count?: number | null }[] {
  return [
    { key: 'ozet', label: 'Özet', soru: 'Rolünde ekibe göre nerede?' },
    { key: 'ay12', label: '12 ay', soru: 'Son 12 ayda nasıl gidiyor?' },
    { key: 'isler', label: 'İşler', soru: 'Hangi işleri yaptı?', count: d?.isler?.toplam ?? null },
    { key: 'portfoy', label: 'Portföy', soru: 'Hangi tedarikçilerle çalışıyor?', count: d?.portfoy ? (d.portfoy.tedarikci_toplam ?? d.portfoy.tedarikciler.length) : null },
    { key: 'surec', label: 'Süreç', soru: 'Süreçte ne kadar bekletiyor?' },
  ]
}

export function KisiCekmece({
  kisiId,
  rol,
  tanimlar: tumTanimlar,
  satir,
  kapsamSorgusu,
  onClose,
  onRol,
}: {
  kisiId: string
  rol: Rol
  tanimlar: KpiTanim[]
  satir: KisiSatiri | null
  kapsamSorgusu: { year?: number; company_id?: number; f?: string[] }
  onClose: () => void
  onRol: (r: Rol) => void
}) {
  const tanimlar = tumTanimlar.filter((t) => t.durum !== 'hesaplanmiyor')   // sunucu hiç hesaplamıyor: "yüklenmedi" yazılmaz
  const [sekme, setSekmeHam] = useState<Sekme>('ozet')
  const setSekme = (k: string) => setSekmeHam((SEKMELER as readonly string[]).includes(k) ? (k as Sekme) : 'ozet')
  const [taban, setTaban] = useState<Taban>('ekip')
  const q = useApiGet('/api/ekip/kisi/{kisi_id}', { path: { kisi_id: kisiId }, query: { ...kapsamSorgusu, rol } })
  const firmsQ = useApiGetWithBasis('/api/analytics/companies')
  const d = q.data
  const ad = d?.ad ?? satir?.ad ?? 'Kişi'
  const firma = kapsamSorgusu.company_id === undefined ? 'Tüm firmalar' : (parseFirms(firmsQ.data?.data).find((f) => f.id === kapsamSorgusu.company_id)?.name ?? `Firma #${kapsamSorgusu.company_id}`)
  const sekmeler = kisiSekmeleri(d)

  useSayfaCekmecesi({
    anahtar: `kisi-${rol}-${kisiId}`,
    etiket: ad,
    onClose,
    title: ad,
    sub: [ROL_ADI[rol], kapsamSorgusu.year ?? 'Tüm yıllar', firma].join(' · '),
    tabs: <OverflowTabs label="Kişi sekmeleri" idBase={`kisi-${kisiId}`} active={sekme} onChange={setSekme} items={sekmeler.map((x) => ({ key: x.key, label: x.label, count: x.count, hint: x.soru }))} />,
    content: q.isPending ? (
      <Skeleton layout="satirlar" label="Kişi yükleniyor" />
    ) : q.isError ? (
      <ErrorState title="Kişi alınamadı" message={errorText(q.error)} onRetry={() => void q.refetch()} />
    ) : !d || !d.bulundu ? (
      <EmptyState kind="veri-yok" title="Kişi bulunamadı" />
    ) : (
      <div className="dui-stack" data-testid="kisi-cekmece">
        <PortfoyCipi d={d} />
        {sekme === 'ozet' && (
          <>
            <OzetSekmesi d={d} rol={rol} tanimlar={tanimlar} taban={taban} setTaban={setTaban} onRol={onRol} />
            <SekmeDizini items={sekmeler.filter((x) => x.key !== 'ozet').map((x) => ({ key: x.key, label: x.label, desc: x.soru, count: x.count }))} onOpen={setSekme} />
            <SourceLine label={`${ROL_HACIM[rol]}ler · ${(ROL_ADI[rol] ?? rol).toLowerCase()} alanı`} file={null} />
          </>
        )}
        {sekme === 'ay12' && <OnIkiAySekmesi d={d} rol={rol} tanimlar={tanimlar} />}
        {sekme === 'isler' && <IslerSekmesi d={d} kisiId={kisiId} rol={rol} kapsamSorgusu={kapsamSorgusu} />}
        {sekme === 'portfoy' && <PortfoySekmesi d={d} ad={ad} />}
        {sekme === 'surec' && <SurecSekmesi d={d} />}
      </div>
    ),
  })
  return null
}

function PortfoyCipi({ d }: { d: KisiDetayi }) {
  const p = d.portfoy
  if (!p?.portfoy_farki) return null
  const ilk = p.gruplar[0]
  return (
    <span className="dui-ekip-cip">
      <Chip>Portföy farkı</Chip>
      <Bilgi label="Portföy farkı" title="Portföy farkı">
        {ilk ? `Harcamanın ${kpiMetni(ilk.pay_pct, '%') ?? '—'}’i ${ilk.grup}; ekipte bu pay ${kpiMetni(ilk.ekip_pay_pct, '%') ?? '—'}. ` : ''}
        {`Fark ${kpiMetni(p.fark_pct, '%') ?? '—'} · eşik ${kpiMetni(p.esik_pct, '%') ?? '—'}. Göstergeler doğrudan karşılaştırılamaz. Benzer portföy: aynı ürün gruplarında çalışan ${fmtInt(p.benzer_kisi_sayisi)} kişi. ${p.tanim}`}
      </Bilgi>
    </span>
  )
}

/** Üst şerit: hacim (adet, 12 ay eğilimi) · tutar · rol göstergeleri (kişi değeri; alt satır ekip medyanı). */
export function kisiSeridi(d: KisiDetayi, rol: Rol, tanimlar: KpiTanim[]): StripItem[] {
  const o = d.ozet
  if (!o) return []
  const out: StripItem[] = [
    { key: 'hacim', label: ROL_HACIM[rol], value: fmtInt(o.hacim_adet), spark: o.trend.map((p) => p.adet) },
  ]
  if (rol !== 'talepci') out.push({ key: 'tutar', label: 'Tutar', value: o.hacim_tutar_tl === null || o.hacim_tutar_tl === undefined ? null : fmtAmount(o.hacim_tutar_tl, 'TL'), spark: o.trend.map((p) => p.tutar_tl ?? null) })
  for (const t of tanimlar.slice(0, 6 - out.length)) {
    const k = o.kpi[t.anahtar]
    out.push({ key: t.anahtar, label: t.ad, value: kpiMetni(k?.deger, t.birim), unit: birimEki(t.birim) ?? undefined, sub: kpiMetni(k?.ekip_medyan, t.birim) === null ? undefined : `ekip medyanı ${kpiMetni(k?.ekip_medyan, t.birim)}`, info: `${t.tanim} ${fmtInt(k?.n) ?? 'veri yok'} kayıttan.` })
  }
  return out
}

interface GostergeSatiri {
  t: KpiTanim
  k: NonNullable<KisiDetayi['ozet']>['kpi'][string] | undefined
}

function OzetSekmesi({ d, rol, tanimlar, taban, setTaban, onRol }: { d: KisiDetayi; rol: Rol; tanimlar: KpiTanim[]; taban: Taban; setTaban: (t: Taban) => void; onRol: (r: Rol) => void }) {
  // Tur 61-H: satınalmacı adı kapalı rolde Satınalmacı rolüne bağlantı yok (Ekip sekmesiyle aynı kilit + neden)
  const adKapali = useSatinalmaciAdiKapali()
  const o = d.ozet
  if (!o) return <EmptyState kind="veri-yok" title="Özet yok" />
  const benzerN = d.portfoy?.benzer_kisi_sayisi ?? 0
  const benzer = taban === 'benzer' && benzerN > 0
  const roller = digerRolMetni(d.roller, rol)
  const satirlar: GostergeSatiri[] = tanimlar.map((t) => ({ t, k: o.kpi[t.anahtar] }))
  const cols: Column<GostergeSatiri>[] = [
    {
      key: 'ad',
      header: 'Gösterge',
      width: 'minmax(140px, 2fr)',
      phoneSlot: 'title',
      compact: 'id',
      text: (s) => s.t.ad,
      cell: (s) => (
        <span>
          {s.t.ad}
          <Bilgi label={`${s.t.ad}: dayanak`}>{`${s.t.tanim} ${fmtInt(s.k?.n) ?? 'veri yok'} kayıttan.${s.t.durum === 'veri_yok' ? ` Veri yok: ${s.t.gerekli_alan ?? 'gerekli alan'} yüklenmedi.` : ''}`}</Bilgi>
        </span>
      ),
    },
    {
      key: 'kisi',
      header: d.ad ?? 'Kişi',
      width: '112px',
      tur: 'sayi',
      mono: true,
      compact: 'value',
      phoneSlot: 'value',
      cell: (s) => {
        const v = kpiMetni(s.k?.deger, s.t.birim)
        return v === null ? <NoData /> : `${v}${birimEki(s.t.birim) ? ` ${birimEki(s.t.birim)}` : ''}`
      },
    },
    {
      key: 'taban',
      header: benzer ? 'benzer portföy' : 'ekip medyanı',
      width: '132px',
      tur: 'sayi',
      mono: true,
      compact: 'value',
      phoneSlot: 'meta',
      cell: (s) => (
        <>
          {o.medyan_cizgisi && !d.az_veri && !benzer && <RefMark konum={s.k?.konum} label={KONUM_ETIKETI} />} {kpiMetni(benzer ? s.k?.benzer_medyan : s.k?.ekip_medyan, s.t.birim) ?? <NoData />}
        </>
      ),
    },
  ]
  return (
    <div className="dui-stack">
      <MetricStrip label="Kişi şeridi" items={kisiSeridi(d, rol, tanimlar)} />
      <section className="dui-stack">
        <SectionHead
          title="Rol göstergeleri"
          count={benzer ? 'benzer portföye göre' : 'ekip medyanına göre'}
          info="Kişinin değeri ile karşılaştırma tabanının medyanı yan yana; medyanlar sunucudan, arayüz hesaplamaz."
          actions={
            <Segmented<Taban>
              label="Karşılaştırma tabanı"
              value={benzerN > 0 ? taban : 'ekip'}
              onChange={setTaban}
              options={[
                { value: 'ekip', label: 'Tüm ekip' },
                { value: 'benzer', label: `Benzer portföy · ${fmtInt(benzerN)}`, disabled: benzerN === 0, reason: 'benzer portföylü, yeterli verili kişi yok' },
              ]}
            />
          }
        />
        {d.az_veri && <StatusBadge kind="veri-yok">{`az veri · ${fmtInt(d.n)} kayıt`}</StatusBadge>}
        <DataTable rows={satirlar} columns={cols} rowKey={(s) => s.t.anahtar} label="Kişi göstergeleri" fit />
      </section>
      {roller.length > 0 && (
        <p className="dui-ekip-rolbag-satir">
          {'Bu kişi ayrıca '}
          {Object.entries(d.roller)
            .filter(([r, n]) => r !== rol && n > 0 && (r === 'satinalmaci' || r === 'talepci' || r === 'onayci'))
            .map(([r, n]) =>
              r === 'satinalmaci' && adKapali ? (
                <StatusBadge key={r} kind="kilitli">{`${ROL_ADI[r]} olarak ${fmtInt(n)} kayıtta · ${SATINALMACI_ADI_KAPALI}`}</StatusBadge>
              ) : (
                <EntityLink key={r} onOpen={() => onRol(r as Rol)}>{`${ROL_ADI[r]} olarak ${fmtInt(n)} kayıtta`}</EntityLink>
              ),
            )}
        </p>
      )}
    </div>
  )
}

/** "2026-01" → "01.26" (x ekseni) */
const ayEtiketi = (a: string) => (a.length >= 7 ? `${a.slice(5, 7)}.${a.slice(2, 4)}` : a)

/** 12 ay: kişi çizgisi + kesikli ekip medyanı (aylık, sunucudan `ekip_trend`) + aylık döngü süresi (Tur 37-A). */
export function OnIkiAySekmesi({ d, rol, tanimlar }: { d: KisiDetayi; rol: Rol; tanimlar: KpiTanim[] }) {
  const o = d.ozet
  if (!o || o.trend.length === 0) return <EmptyState kind="veri-yok" title="Son 12 ay için kayıt yok" />
  const aylar = o.trend.map((p) => ayEtiketi(p.ay))
  // DENETIM-36D B1: ekip medyanı ekip eşiğine uyar — `medyan_cizgisi` false ise kesikli çizgi çizilmez (Özet "medyan yok"
  // ile tutarlı); sunucunun nedeni (`ekip_trend_neden`) bölüm notunda yazılır
  const ekip = o.medyan_cizgisi ? (o.ekip_trend ?? []) : []
  const medyanNotu = o.ekip_trend_neden ?? null
  const grafik = (baslik: string, kisi: (number | null)[], med: (number | null)[], fmt: (v: number) => string, birim: string) => {
    const series: LineSeries[] = [{ key: 'kisi', label: d.ad ?? 'Kişi', tone: 0, values: kisi }]
    if (med.some((v) => v !== null)) series.push({ key: 'ekip', label: 'Ekip medyanı', tone: 'diger', values: med, dash: '6 4' })
    return (
      <section className="dui-stack" key={baslik}>
        <SectionHead title={baslik} count={birim} />
        {kisi.some((v) => v !== null) ? <LineChart labels={aylar} series={series} formatValue={fmt} label={`${baslik} · son 12 ay · ${d.ad ?? 'kişi'} ve ekip medyanı`} height={150} /> : <NoData />}
      </section>
    )
  }
  const dongu = tanimlar.find((t) => t.birim === 'gün')
  return (
    <div className="dui-stack" data-testid="kisi-12ay">
      <SectionHead title="Son 12 ay" info="Kesikli çizgi: ekip medyanı — her ay, kapsamdaki (az verili olmayan) kişilerin o ayki değerinin medyanı." />
      {medyanNotu && <EmptyState kind="veri-yok" title="Ekip medyanı yok">{medyanNotu}</EmptyState>}
      {grafik(ROL_HACIM[rol], o.trend.map((p) => p.adet), ekip.map((p) => p.adet ?? null), (v) => fmtOne(v) ?? '', 'adet · ay')}
      {rol !== 'talepci' && grafik('Tutar', o.trend.map((p) => p.tutar_tl ?? null), ekip.map((p) => p.tutar_tl ?? null), (v) => fmtAmount(v, 'TL') ?? '', 'TL · ay')}
      {dongu && <DonguGrafigi d={d} baslik={dongu.ad} aylar={aylar} />}
    </div>
  )
}

/** Tur 37-A: kişinin aylık döngü süresi (gün, ay medyanı; sunucudan `dongu_trend`). Değeri olan ay yoksa "veri yok" +
 * sunucunun nedeni — sayı uydurulmaz; kaydı olmayan ay null → çizgi kesilir, 0'a inmez. Kayıt sayısı (n) başlıkta. */
export function DonguGrafigi({ d, baslik, aylar }: { d: KisiDetayi; baslik: string; aylar: string[] }) {
  const seri = d.ozet?.dongu_trend ?? []
  const degerler = seri.map((p) => p.gun ?? null)
  const n = d.ozet?.dongu_n ?? 0
  const ciz = degerler.length === aylar.length && degerler.some((v) => v !== null)
  const neden = d.ozet?.dongu_neden ?? null
  return (
    <section className="dui-stack" data-testid="kisi-dongu-12ay">
      <SectionHead title={baslik} count={ciz ? `gün · ay · ${fmtInt(n)} kayıt` : 'gün · ay'} info={d.ozet?.dongu_tanim ?? neden ?? undefined} />
      {ciz ? (
        <LineChart labels={aylar} series={[{ key: 'dongu', label: d.ad ?? 'Kişi', tone: 0, values: degerler }]} formatValue={(v) => `${fmtOne(v) ?? ''} gün`} label={`${baslik} · son 12 ay · ${d.ad ?? 'kişi'} · ay medyanı`} height={150} />
      ) : (
        <NoData>{neden ?? 'veri yok'}</NoData>
      )}
    </section>
  )
}

/** Talep çekmecesi türü (Tur 36-B'de eklenir): tür listesinde varsa talep no bağlantıdır, yoksa düz metin (kırık bağlantı yok). */
const TALEP_TURU: DrawerKind | null = (DRAWER_KINDS as readonly string[]).includes('talep') ? ('talep' as string as DrawerKind) : null

export function IslerSekmesi({ d, kisiId, rol, kapsamSorgusu }: { d: KisiDetayi; kisiId: string; rol: Rol; kapsamSorgusu: { year?: number; company_id?: number; f?: string[] } }) {
  const { open } = useDrawerStack()
  // Tur 35-D: sessiz kesme yok — ilk sayfa çekmece yanıtından; kalan sayfalar aynı uçtan (sayfa=2..), sona kaydırınca
  const ilk = d.isler
  const boy = ilk?.sayfa_boyu ?? 50
  const dq = useInfiniteQuery({
    queryKey: ['kisi-isler', kisiId, rol, kapsamSorgusu],
    initialPageParam: 2,
    enabled: false,
    queryFn: async ({ pageParam, signal }) =>
      ((await apiGet('/api/ekip/kisi/{kisi_id}', { path: { kisi_id: kisiId }, query: { ...kapsamSorgusu, rol, sayfa: pageParam, sayfa_boyu: boy } }, signal)) as KisiDetayi).isler?.satirlar ?? [],
    getNextPageParam: (last, pages) => (last.length > 0 && boy * (pages.length + 1) < (ilk?.toplam ?? 0) ? pages.length + 2 : undefined),
  })
  const satirlar = useMemo(() => [...(ilk?.satirlar ?? []), ...(dq.data?.pages.flat() ?? [])], [ilk, dq.data])
  const kalan = (ilk?.toplam ?? 0) - satirlar.length
  // DENETIM-35D: uçuşta istek varken yenisi başlamaz (hızlı kaydırmada bayat isFetching'e güvenilmez)
  const ucusta = useRef(false)
  const dahasi = () => {
    if (ucusta.current || kalan <= 0 || dq.isFetching) return
    ucusta.current = true
    void (dq.data ? dq.fetchNextPage({ cancelRefetch: false }) : dq.refetch({ cancelRefetch: false })).finally(() => {
      ucusta.current = false
    })
  }
  // Mesaj 30 karar 11: tablo filtresi listenin TAMAMINDA → kalan sayfalar sırayla (tek döngü)
  const tumuUcusta = useRef(false)
  const tumu = () => {
    if (tumuUcusta.current || kalan <= 0) return
    tumuUcusta.current = true
    void (async () => {
      if (!dq.data) await dq.refetch({ cancelRefetch: false })
      let r = await dq.fetchNextPage({ cancelRefetch: false })
      while (r.hasNextPage && !r.isError) r = await r.fetchNextPage({ cancelRefetch: false })
    })().finally(() => {
      tumuUcusta.current = false
    })
  }
  if (!ilk || satirlar.length === 0) return <EmptyState kind="veri-yok" title="Bu dönemde iş yok" />
  const talep = satirlar.some((s) => s.tur === 'talep')
  const cols: Column<IsSatiri>[] = [
    {
      key: 'no',
      header: talep ? 'Talep' : 'Sipariş',
      width: 'minmax(96px, 1fr)',
      mono: true,
      phoneSlot: 'title',
      compact: 'id',
      text: (s) => s.no ?? `#${s.kimlik}`,
      sortValue: (s) => s.no,
      cell: (s) =>
        s.tur === 'siparis' ? (
          <EntityLink onOpen={() => open({ kind: 'siparis', id: s.kimlik })} title="Sipariş çekmecesini aç">{s.no ?? `#${s.kimlik}`}</EntityLink>
        ) : TALEP_TURU ? (
          // Tur 36-D2: talep no → talep çekmecesi (tür `talep`, kimlik = requisitions.id; çekmece tur36b'den)
          <EntityLink onOpen={() => open({ kind: TALEP_TURU, id: s.kimlik })} title="Talep çekmecesini aç">{s.no ?? `#${s.kimlik}`}</EntityLink>
        ) : (
          (s.no ?? <NoData />)
        ),
    },
    talep
      ? { key: 'don', header: 'Siparişe döndü', info: 'Siparişe dönüştü mü', width: '120px', compact: 'status', cell: (s) => (s.siparise_donustu === null || s.siparise_donustu === undefined ? <NoData /> : s.siparise_donustu ? 'evet' : 'hayır'), phoneSlot: 'badge' }
      : {
          key: 'ted',
          header: 'Tedarikçi',
          width: 'minmax(140px, 2fr)',
          compact: 'sub',
          text: (s) => s.tedarikci ?? '',
          cell: (s) =>
            s.tedarikci_id ? (
              <EntityLink onOpen={() => open({ kind: 'tedarikci', id: s.tedarikci_id as number })} title="Tedarikçi çekmecesini aç">
                {s.tedarikci ?? `Tedarikçi #${s.tedarikci_id}`}
              </EntityLink>
            ) : s.tedarikci ? (
              <span className="dui-truncate" title={s.tedarikci}>{s.tedarikci}</span>
            ) : (
              <NoData />
            ),
          sortValue: (s) => s.tedarikci,
          priority: 2,
        },
    { key: 'tarih', header: 'Tarih', compact: 'sub', tur: 'tarih', cell: (s) => fmtDate(s.tarih) ?? <NoData />, sortValue: (s) => s.tarih, phoneSlot: 'meta' },
    { key: 'tutar', header: 'Tutar · TL', compact: 'value', tur: 'tutar', cell: (s) => fmtInt(s.tutar_tl) ?? <NoData />, sortValue: (s) => s.tutar_tl, phoneSlot: 'value' },
    { key: 'gun', header: 'Gün', compact: 'value', tur: 'sayi', cell: (s) => fmtOne(s.gun) ?? <NoData />, sortValue: (s) => s.gun, priority: 2 },
  ]
  return (
    <div data-testid="kisi-isler">
      <FiltreliTotalList
        title="İşler"
        label="Kişinin işleri"
        rows={satirlar}
        total={ilk.toplam}
        filtre={{
          sutunlar: {
            no: { tur: 'metin', deger: (s) => s.no },
            don: { tur: 'evet_hayir', deger: (s) => s.siparise_donustu },
            ted: { tur: 'metin', deger: (s) => s.tedarikci },
            tarih: { tur: 'tarih', deger: (s) => s.tarih },
            tutar: { tur: 'para', deger: (s) => s.tutar_tl },
            gun: { tur: 'sayi', deger: (s) => s.gun },
          },
          tumunuYukle: tumu,
          // göreli tarih (Son 30 gün…) sunucunun veri tarihine göre — kişi ucu `reference_date` (tedarikçi ucuyla aynı hesap)
          ref: d.reference_date ?? undefined,
          ...(talep ? { toplamMetni: 'tutar yok (talepte fiyat yok)' } : { toplamSutunu: 'tutar' }),
        }}
        columns={cols}
        rowKey={(s) => `${s.tur}:${s.kimlik}`}
        mode="sekme"
        tabLabel="İşler"
        pageSize={20}
        onLoadMore={dahasi}
        loading={dq.isFetching}
        onOpen={(s) => (s.tur === 'siparis' ? open({ kind: 'siparis', id: s.kimlik }) : TALEP_TURU ? open({ kind: TALEP_TURU, id: s.kimlik }) : undefined)}
        openLabel={talep ? 'Talep çekmecesini aç' : 'Sipariş çekmecesini aç'}
        info="Sıra: tarih, yeni önce. Kaydırınca 20'şer yüklenir; toplam sunucudan."
      />
    </div>
  )
}

export function SurecSekmesi({ d }: { d: KisiDetayi }) {
  const s = d.surec
  if (!s) return <EmptyState kind="veri-yok" title="Süreç verisi yok" />
  const baslik = s.tur === 'kademe' ? 'Kuyrukta bekleme' : s.tur === 'dongu' ? 'Döngü süresi dağılımı' : 'İstenen süre ve olağan teslim'
  const kademeCols: Column<Kademe>[] = [
    { key: 'kademe', header: 'Kademe', width: '96px', compact: 'id', text: (k) => `Kademe ${k.kademe}`, cell: (k) => `Kademe ${k.kademe}` },
    { key: 'onay', header: 'Onay', compact: 'value', tur: 'sayi', cell: (k) => fmtInt(k.onay) },
    { key: 'medyan', header: 'Medyan · gün', compact: 'value', tur: 'sayi', cell: (k) => fmtOne(k.medyan_gun) ?? <NoData /> },
    { key: 'ort', header: 'Ortalama · gün', compact: 'sub', tur: 'sayi', cell: (k) => fmtOne(k.ortalama_gun) ?? <NoData /> },
    { key: 'ekip', header: 'Ekip ort.', info: 'Ekip ortalaması (gün)', compact: 'status', tur: 'sayi', cell: (k) => fmtOne((s.ekip ?? []).find((x) => x.kademe === k.kademe)?.ortalama_gun) ?? <NoData /> },
  ]
  return (
    <div className="dui-stack">
      <SectionHead title={baslik} />
      {s.veri_yok ? (
        <EmptyState kind="veri-yok" title={s.veri_yok} />
      ) : s.tur === 'kademe' ? (
        s.kisi && s.kisi.length > 0 ? (
          <FiltreliDataTable
            tablo="kisi-kademe"
            turler={{ kademe: 'metin', onay: 'sayi', medyan: 'sayi', ort: 'sayi', ekip: 'sayi' }}
            degerler={{
              onay: (k) => k.onay,
              medyan: (k) => k.medyan_gun,
              ort: (k) => k.ortalama_gun,
              ekip: (k) => (s.ekip ?? []).find((x) => x.kademe === k.kademe)?.ortalama_gun ?? null,
            }}
            rows={s.kisi}
            columns={kademeCols}
            rowKey={(k) => String(k.kademe)}
            label="Kuyrukta bekleme"
            fit
          />
        ) : (
          <EmptyState kind="veri-yok" title="Bu dönemde onay yok" />
        )
      ) : (
        <EmptyState kind="veri-yok" title="Bu dönemde kayıt yok" />
      )}
    </div>
  )
}

function PortfoySekmesi({ d, ad }: { d: KisiDetayi; ad: string }) {
  const { open } = useDrawerStack()
  const p = d.portfoy
  if (!p || p.gruplar.length === 0) return <EmptyState kind="veri-yok" title="Ürün grubu dağılımı yok" />
  const tl = p.birim === 'TL'
  const grupCols: Column<PortfoyGrubu>[] = [
    { key: 'grup', header: 'Ürün grubu', width: 'minmax(140px, 2fr)', compact: 'id', text: (g) => g.grup, cell: (g) => g.grup },
    { key: 'pay', header: `${ad} · pay`, compact: 'value', tur: 'sayi', cell: (g) => kpiMetni(g.pay_pct, '%') ?? <NoData /> },
    { key: 'ekip', header: 'Ekip · pay', compact: 'value', tur: 'sayi', cell: (g) => kpiMetni(g.ekip_pay_pct, '%') ?? <NoData /> },
    { key: 'deger', header: tl ? 'Tutar · TL' : p.birim, compact: 'sub', tur: 'sayi', cell: (g) => (tl ? fmtAmount(g.deger, 'TL') : fmtInt(g.deger)) },
  ]
  const tedCols: Column<PortfoyTedarikci>[] = [
    {
      key: 'ted',
      header: 'Tedarikçi',
      width: 'minmax(160px, 2fr)',
      compact: 'id',
      text: (t) => t.tedarikci,
      cell: (t) =>
        t.tedarikci_id ? (
          <EntityLink onOpen={() => open({ kind: 'tedarikci', id: t.tedarikci_id as number })} title="Tedarikçi çekmecesini aç">
            {t.tedarikci}
          </EntityLink>
        ) : (
          t.tedarikci
        ),
    },
    { key: 'pay', header: 'Pay', compact: 'value', tur: 'sayi', cell: (t) => kpiMetni(t.pay_pct, '%') ?? <NoData /> },
    { key: 'tutar', header: 'Harcama · TL', compact: 'value', tur: 'tutar', cell: (t) => fmtAmount(t.tutar_tl, 'TL') },
  ]
  return (
    <div className="dui-stack">
      <section className="dui-stack">
        <SectionHead title="Ürün grupları" count={fmtInt(p.gruplar.length)} />
        <FiltreliDataTable
          tablo="kisi-urun-gruplari"
          turler={{ grup: 'metin', pay: 'sayi', ekip: 'sayi', deger: tl ? 'para' : 'sayi' }}
          degerler={{ grup: (g) => g.grup, pay: (g) => g.pay_pct, ekip: (g) => g.ekip_pay_pct, deger: (g) => g.deger }}
          rows={p.gruplar}
          columns={grupCols}
          rowKey={(g) => g.grup}
          label="Ürün grupları"
          fit
        />
      </section>
      {tl && (
        <FiltreliTotalList
          title="Tedarikçiler"
          label="Tedarikçiler"
          rows={p.tedarikciler}
          total={p.tedarikci_toplam ?? p.tedarikciler.length}
          columns={tedCols}
          rowKey={(t) => `${t.tedarikci_id ?? ''}-${t.tedarikci}`}
          mode="sekme"
          tabLabel="Portföy"
          onOpen={(t) => (t.tedarikci_id ? open({ kind: 'tedarikci', id: t.tedarikci_id }) : undefined)}
          openLabel="Tedarikçi çekmecesini aç"
          filtre={{
            sutunlar: {
              ted: { tur: 'metin', deger: (t) => t.tedarikci },
              pay: { tur: 'sayi', deger: (t) => t.pay_pct },
              tutar: { tur: 'para', deger: (t) => t.tutar_tl },
            },
            toplamSutunu: 'tutar',
          }}
        />
      )}
    </div>
  )
}
