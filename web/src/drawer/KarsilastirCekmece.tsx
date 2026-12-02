import { useQuery } from '@tanstack/react-query'
import { apiGet } from '../api/client'
import { errorCode, errorText } from '../components/ErrorBox'
import { useFilters } from '../shell/filters'
import { useContext } from 'react'
import { useNavigate } from 'react-router'
import { CekmeceKapsami } from './cekmeceYoneticisi'
import {
  Card,
  CompareGrid,
  DataTable,
  EmptyState,
  EntityLink,
  ErrorState,
  HBar,
  LineChart,
  MQ_PHONE,
  MetricStrip,
  NoData,
  OverflowTabs,
  PATTERN_DASH,
  SectionHead,
  SekmeDizini,
  Skeleton,
  Sparkline,
  fmtInt,
  fmtOne,
  isNum,
  useMedia,
  type Column,
  type CompareColumn,
  type CompareRow,
  type SeriesTone,
  type StripItem,
} from '../ui'
import { HARFLER, TUR_BIRIM, fiyatMetni, egilimDegerleri, parseKarsilastirma, satirHucreleri, sutunDeseni, type Karsilastirma, type KOrtakUrunler } from '../pages/secim/veri'
import { KARSILASTIR_EN_AZ, karsilastirRef, sameDrawer, useDrawerStack, type DrawerRef, type KarsilastirHedef } from './drawerState'

const YOL = {
  urun: '/api/karsilastir/urun',
  tedarikci: '/api/karsilastir/tedarikci',
  kalem: '/api/karsilastir/kalem',
  teklif: '/api/karsilastir/teklif',
} as const

/** Karşılaştır yanıtı — dönem süzgeci yalnız ürün/tedarikçide (kalem kimlikle, teklif grubu anahtarla). */
export function useKarsilastirma(ref: DrawerRef) {
  const { apiQuery: sayfa } = useFilters()
  // Tur 22-B: çekmece AÇILDIĞI kapsamla sorgulanır (sayfa kapsamı sonradan değişse de); "Sayfaya uy" ile güncellenir.
  const ck = useContext(CekmeceKapsami)
  const apiQuery = ck ? { ...sayfa, company_id: ck.firma ?? undefined, year: ck.yil ?? undefined } : sayfa
  const hedef: KarsilastirHedef = ref.hedef ?? 'urun'
  const anahtarlar = ref.anahtarlar ?? []
  const donemli = hedef === 'urun' || hedef === 'tedarikci'
  const query: Record<string, unknown> = hedef === 'teklif' ? { key: anahtarlar } : { ...(donemli ? apiQuery : {}), id: anahtarlar.map(Number) }
  const path = YOL[hedef]
  return useQuery({
    queryKey: ['api', path, { query }],
    queryFn: ({ signal }) => apiGet(path, { query } as never, signal),
    select: parseKarsilastirma,
    enabled: anahtarlar.length >= KARSILASTIR_EN_AZ,
  })
}

/** Sekme haritası (Tur 36-D · m25-karsilastir-r): sekme → soru. Tedarikçide Özet · Fiyat · Ortak ürünler. */
export interface KarsilastirSekme {
  key: string
  label: string
  soru: string
}
export const KARSILASTIR_SEKME: Record<KarsilastirHedef, KarsilastirSekme[]> = {
  urun: [
    { key: 'ozet', label: 'Özet', soru: 'Hangi göstergede ayrışıyorlar?' },
    { key: 'fiyat', label: 'Fiyat geçmişi', soru: 'Fiyatları nasıl değişti?' },
  ],
  tedarikci: [
    { key: 'ozet', label: 'Özet', soru: 'İkisi hangi göstergede ayrışıyor?' },
    { key: 'fiyat', label: 'Fiyat', soru: 'Ortak ürünlerde kim ucuz?' },
    { key: 'ortak', label: 'Ortak ürünler', soru: 'Hangi ürünlerde fark var?' },
  ],
  kalem: [{ key: 'ozet', label: 'Özet', soru: 'Kalemler nerede ayrışıyor?' }],
  teklif: [{ key: 'ozet', label: 'Özet', soru: 'Teklif grupları nerede ayrışıyor?' }],
}

/** Sekme sayısı: ortak ürün satırı (sunucunun TAM toplamı); bilinmiyorsa rozet yok. */
function sekmeSayisi(key: string, k: Karsilastirma | null | undefined): number | null {
  if (key === 'ortak') return k?.ortak ? (k.ortak.toplamSatir ?? k.ortak.satirlar.length) : null
  return null
}

export function KarsilastirTabs({ drawerRef, onChange }: { drawerRef: DrawerRef; onChange: (t: string) => void }) {
  const q = useKarsilastirma(drawerRef)
  const items = KARSILASTIR_SEKME[drawerRef.hedef ?? 'urun'].map((x) => ({ key: x.key, label: x.label, hint: x.soru, count: sekmeSayisi(x.key, q.data) }))
  return <OverflowTabs label="Karşılaştır sekmeleri" items={items} active={drawerRef.tab ?? 'ozet'} onChange={onChange} idBase={`cekmece-karsilastir-${drawerRef.hedef}`} />
}

/** Başlık altı: "4 ürün · sütun başlığı kaydı açar". */
export function KarsilastirAlt({ drawerRef }: { drawerRef: DrawerRef }) {
  const n = drawerRef.anahtarlar?.length ?? 0
  return (
    <span className="dui-cmp__sub">
      {fmtInt(n)} {TUR_BIRIM[drawerRef.hedef ?? 'urun']}
      {drawerRef.hedef !== 'teklif' ? ' · sütun başlığı kaydın çekmecesini üstüne açar' : ''}
    </span>
  )
}

const ACILAN: Partial<Record<KarsilastirHedef, DrawerRef['kind']>> = { urun: 'urun', tedarikci: 'tedarikci', kalem: 'kalem' }

function sutunlar(k: Karsilastirma, ref: DrawerRef, onOpen: (r: DrawerRef) => void, onRemove: (i: number) => void, teklifAc?: (key: string) => void): CompareColumn[] {
  const hedef = ref.hedef ?? 'urun'
  const acilan = ACILAN[hedef]
  const kaldirilir = k.sutunlar.length > KARSILASTIR_EN_AZ
  return k.sutunlar.map((s, i) => ({
    id: `${i}-${s.id ?? 'yok'}`,
    letter: HARFLER[i] ?? String(i + 1),
    title: s.bulunamadi ? 'bulunamadı' : (s.baslik ?? `#${s.id}`),
    meta: s.bulunamadi ? 'görünmüyor ya da yok' : [s.alt, s.tedarikci].filter(Boolean).join(' · ') || undefined,
    pattern: hedef === 'urun' ? sutunDeseni(i) : undefined,
    missing: s.bulunamadi,
    // Tur 35-D: teklif sütunu → Teklifler › teklif grubu çekmecesi (?grup=<anahtar>; sayfaya ait çekmece)
    onOpen:
      acilan && s.id !== null && !s.bulunamadi
        ? () => onOpen({ kind: acilan, id: Number(s.id) })
        : hedef === 'teklif' && teklifAc && s.id !== null && !s.bulunamadi
          ? () => teklifAc(String(s.id))
          : undefined,
    onRemove: kaldirilir ? () => onRemove(i) : undefined,
  }))
}

function satirlar(k: Karsilastirma): CompareRow[] {
  return k.satirlar.map((s) => {
    if ('grup' in s) return { group: s.grup }
    if (s.anahtar === 'egilim_6_ay')
      return {
        key: s.anahtar,
        label: s.etiket,
        values: s.degerler.map((h) =>
          Array.isArray(h.deger) && h.deger.length > 0
            ? { value: <Sparkline values={egilimDegerleri(h)} label={`${s.etiket}: aylık harcama`} />, sub: h.dayanak ?? undefined }
            : { value: null, empty: h.not ?? 'veri yok' },
        ),
      }
    return { key: s.anahtar, label: s.etiket, values: satirHucreleri(s.anahtar, s.degerler) }
  })
}

function FiyatGecmisi({ k }: { k: Karsilastirma }) {
  if (k.fiyatSerileri.length === 0)
    return (
      <EmptyState kind="veri-yok" title="Fiyat geçmişi yok">
        Seçili kayıtlarda son 12 ayda fiyatlı alım yok — çizgi uydurulmaz.
      </EmptyState>
    )
  const sira = new Map(k.sutunlar.map((s, i) => [s.id, i]))
  return (
    <div className="dui-grid-2" data-testid="karsilastir-fiyat">
      {k.fiyatSerileri.map((p) => {
        const aylar = [...new Set(p.seriler.flatMap((s) => s.aylik.map((a) => a.ay)))].sort()
        const series = p.seriler.map((s) => {
          const i = sira.get(s.id) ?? 0
          const m = new Map(s.aylik.map((a) => [a.ay, a.fiyat]))
          return { key: s.id, label: HARFLER[i] ?? String(i + 1), tone: (i % 8) as SeriesTone, dash: PATTERN_DASH[sutunDeseni(i)], values: aylar.map((a) => m.get(a) ?? null) }
        })
        const yok = k.sutunlar.map((s, i) => ({ s, i })).filter(({ s }) => !s.bulunamadi && !p.seriler.some((x) => x.id === s.id))
        const birim = [p.paraBirimi, p.birim].filter(Boolean).join(' / ')
        return (
          <Card
            key={`${p.paraBirimi}-${p.birim ?? ''}`}
            title={`Birim fiyat · ${birim}`}
            sub={`${series.map((s) => s.label).join(', ')} aynı eksende${yok.length ? ` · ${yok.map(({ i }) => HARFLER[i]).join(', ')} bu panelde yok` : ''} · farklı para birimi ayrı panel`}
          >
            <LineChart labels={aylar} series={series} formatValue={(v) => fiyatMetni(v) ?? ''} label={`Birim fiyat ${birim}: ${series.map((s) => s.label).join(', ')}`} />
          </Card>
        )
      })}
    </div>
  )
}

type OrtakSatir = KOrtakUrunler['satirlar'][number]

/**
 * Ortak üründe kim ucuz: sunucunun `en_iyi` işaretinin (aynı pb + birimde en düşük son fiyat) tedarikçi başına sayımı.
 * İşaret burada hesaplanmaz, yalnız sayılır; birden çok tedarikçi işaretliyse satır "eşit".
 */
export function kimUcuzSayimi(k: Karsilastirma): { ucuz: number[]; esit: number; toplam: number } {
  const ucuz = k.sutunlar.map(() => 0)
  let esit = 0
  const rows = k.ortak?.satirlar ?? []
  for (const r of rows) {
    const enIyi = r.fiyatlar.map((h, i) => (h.isaret === 'best' ? i : -1)).filter((i) => i >= 0)
    if (enIyi.length === 1) ucuz[enIyi[0] as number] = (ucuz[enIyi[0] as number] ?? 0) + 1
    else if (enIyi.length > 1) esit++
  }
  return { ucuz, esit, toplam: rows.length }
}

/** Üst şerit (yalnız tedarikçi karşılaştırmasında ortak ürün bilgisi var): ortak ürün · hepsinde · en çok ucuz olan. */
export function karsilastirSeridi(k: Karsilastirma): StripItem[] {
  const o = k.ortak
  if (!o) return []
  const { ucuz, esit } = kimUcuzSayimi(k)
  const enCok = ucuz.reduce((m, v, i) => (v > (ucuz[m] ?? 0) ? i : m), 0)
  const baslik = (i: number) => k.sutunlar[i]?.baslik ?? HARFLER[i] ?? String(i + 1)
  return [
    { key: 'ortak', label: 'Ortak ürün', value: fmtInt(o.enAzIki), info: 'en az iki tedarikçinin fiyatlı sattığı ürün' },
    { key: 'hepsinde', label: 'Hepsinde', value: fmtInt(o.hepsinde) },
    { key: 'satir', label: 'Fiyat satırı', value: fmtInt(o.toplamSatir ?? o.satirlar.length), info: 'farklı para birimi / birim ayrı satır' },
    { key: 'ucuz', label: 'Çoğunlukla ucuz', value: (ucuz[enCok] ?? 0) > 0 ? baslik(enCok) : null, sub: (ucuz[enCok] ?? 0) > 0 ? `${fmtInt(ucuz[enCok])} satırda · eşit ${fmtInt(esit)}` : undefined },
  ]
}

/** Fiyat (tedarikçi): ortak ürünlerde kim ucuz — çubuk (sunucu işaretinin sayımı). */
function KimUcuz({ k }: { k: Karsilastirma }) {
  const o = k.ortak
  if (!o || o.satirlar.length === 0)
    return (
      <EmptyState kind="veri-yok" title="Ortak ürün yok">
        Bu süzgeçte en az iki tedarikçinin fiyatlı sattığı ürün yok.
      </EmptyState>
    )
  const { ucuz, esit, toplam } = kimUcuzSayimi(k)
  const max = Math.max(1, ...ucuz, esit)
  return (
    <div className="dui-stack" data-testid="karsilastir-kim-ucuz">
      <section className="dui-stack">
        <SectionHead title="Ortak ürünlerde kim ucuz" count={`${fmtInt(toplam)} satır`} info="Satır başına en düşük son birim fiyat; yalnız aynı para birimi ve birimde (sunucu işareti)." />
        {k.sutunlar.map((s, i) => {
          const n = ucuz[i] ?? 0 // gercek-sifir: sütun başına sayaç 0'dan sayılır (kimUcuzSayimi)
          return <HBar key={`${s.id ?? i}`} label={`${HARFLER[i] ?? ''} · ${s.baslik ?? `#${s.id}`} daha ucuz`} value={n} max={max} valueText={fmtInt(n)} series={(i % 8) as SeriesTone} />
        })}
        <HBar label="Eşit" value={esit} max={max} valueText={fmtInt(esit)} series="diger" />
      </section>
      <OrtakEndeks k={k} />
    </div>
  )
}

/** Tur 37-A: ortak ürünlerde aylık fiyat endeksi — tedarikçi başına seri, ORTAK sepet (sunucu: sepet endeksi, tutar
 * ağırlıklı; kur yoksa çift hariç). Değeri olan seri yoksa "veri yok" + sunucunun nedeni; çizgi uydurulmaz. */
export function OrtakEndeks({ k }: { k: Pick<Karsilastirma, 'sutunlar' | 'ortakEndeks'> }) {
  const e = k.ortakEndeks
  const sira = new Map(k.sutunlar.map((s, i) => [s.id, i]))
  const series = (e?.seriler ?? [])
    .filter((s) => s.degerler.some((v) => v !== null))
    .map((s) => {
      const i = sira.get(s.id) ?? 0
      return { key: s.id, label: HARFLER[i] ?? String(i + 1), tone: (i % 8) as SeriesTone, dash: PATTERN_DASH[sutunDeseni(i)], values: s.degerler }
    })
  const kursuz = e?.tutarBilinmeyenCift ?? 0
  return (
    <section className="dui-stack" data-testid="karsilastir-ortak-endeks">
      <SectionHead
        title="Ortak ürünlerde fiyat"
        count={e && series.length > 0 ? `aylık endeks · ${isNum(e.sepetUrun) ? fmtInt(e.sepetUrun) : 'veri yok'} ortak ürün${kursuz ? ` · kur yok ${fmtInt(kursuz)} çift hariç` : ''}` : undefined}
        info={e?.kural ?? undefined}
      />
      {e && series.length > 0 ? (
        <LineChart labels={e.etiketler} series={series} baseline={100} formatValue={(v) => fmtOne(v) ?? ''} label={`Ortak ürün fiyat endeksi: ${series.map((s) => s.label).join(', ')}`} height={180} />
      ) : (
        <NoData>{e?.neden ?? 'veri yok'}</NoData>
      )}
    </section>
  )
}

/** Ortak ürünler (K7 matris): tam liste — sessiz kesme yok; ilk sütun sabit, yatay kaydırma; ürün → ürün çekmecesi. */
function OrtakUrunler({ k, onOpen }: { k: Karsilastirma; onOpen: (r: DrawerRef) => void }) {
  const o = k.ortak
  if (!o || o.satirlar.length === 0)
    return (
      <EmptyState kind="veri-yok" title="Ortak ürün yok">
        Bu süzgeçte en az iki tedarikçinin fiyatlı sattığı ürün yok.
      </EmptyState>
    )
  const ad = new Map(k.sutunlar.map((s, i) => [s.id, HARFLER[i]]))
  const ciftler = o.ciftler.filter((c) => c.ortak > 0).map((c) => `${ad.get(String(c.a)) ?? '?'}+${ad.get(String(c.b)) ?? '?'} ${fmtInt(c.ortak)}`)
  const cols: Column<OrtakSatir>[] = [
    {
      key: 'urun',
      header: 'Ürün',
      width: 'minmax(180px, 2fr)',
      text: (r) => r.urun ?? `#${r.urunId}`,
      cell: (r) =>
        Number(r.urunId) > 0 ? (
          <EntityLink onOpen={() => onOpen({ kind: 'urun', id: Number(r.urunId) })} title="Ürün çekmecesini aç">
            {r.urun ?? `#${r.urunId}`}
          </EntityLink>
        ) : (
          (r.urun ?? `#${r.urunId}`)
        ),
    },
    { key: 'birim', header: 'Birim', tur: 'kod', cell: (r) => [r.paraBirimi, r.birim].filter(Boolean).join(' / ') || <NoData /> },
    ...k.sutunlar.map(
      (s, i): Column<OrtakSatir> => ({
        key: `t${i}`,
        header: `${HARFLER[i] ?? i + 1} · ${s.baslik ?? `#${s.id}`}`,
        width: '128px',
        tur: 'sayi',
        mono: true,
        cell: (r) => {
          const h = r.fiyatlar[i]
          if (!h || h.deger === null) return <NoData>{h?.not ?? 'veri yok'}</NoData>
          return (
            <span title={h.dayanak ?? undefined}>
              {fiyatMetni(h.deger)}
              {h.isaret === 'best' && <span className="dui-card__sub"> en ucuz</span>}
            </span>
          )
        },
      }),
    ),
  ]
  const toplam = o.toplamSatir ?? o.satirlar.length
  return (
    <section className="dui-stack" data-testid="karsilastir-ortak">
      <SectionHead
        title="Ortak ürünler"
        count={`${fmtInt(o.satirlar.length)} / ${fmtInt(toplam)}`}
        info={`Hepsinde ortak ${fmtInt(o.hepsinde) ?? '—'} ürün · en az ikisinde ${fmtInt(o.enAzIki) ?? '—'}${ciftler.length ? ` · ikili: ${ciftler.join(', ')}` : ''}. Fiyat: tedarikçinin son birim fiyatı; en ucuz işareti yalnız aynı para birimi ve birimde (sunucu).`}
      />
      <DataTable
        rows={o.satirlar}
        columns={cols}
        rowKey={(r) => `${r.urunId}-${r.paraBirimi}-${r.birim ?? ''}`}
        label="Ortak ürünler"
        matrix
        onOpen={(r) => (Number(r.urunId) > 0 ? onOpen({ kind: 'urun', id: Number(r.urunId) }) : undefined)}
        openLabel="Ürün çekmecesini aç"
      />
    </section>
  )
}

/** Karşılaştır çekmecesi gövdesi (mesaj12 R2). */
export function KarsilastirBody({ drawerRef, onOpen, onTab }: { drawerRef: DrawerRef; onOpen: (r: DrawerRef) => void; onTab?: (tab: string) => void }) {
  const q = useKarsilastirma(drawerRef)
  const navigate = useNavigate()
  const { stack, replaceAt } = useDrawerStack()
  const phone = useMedia(MQ_PHONE)
  const layout = phone ? 'cards' : 'grid'
  const tab = drawerRef.tab ?? 'ozet'
  if (q.isPending) return <Skeleton layout="kart" label="Karşılaştırma yükleniyor" />
  if (q.isError)
    return (
      <ErrorState title="Karşılaştırma alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
    )
  const k = q.data
  if (!k) return <EmptyState kind="veri-yok" title="Karşılaştırma yanıtı okunamadı" />
  const kaldir = (i: number) => {
    const idx = stack.findIndex((r) => sameDrawer(r, drawerRef))
    const kalan = (drawerRef.anahtarlar ?? []).filter((_, j) => j !== i)
    if (idx >= 0 && kalan.length >= KARSILASTIR_EN_AZ) replaceAt(idx, karsilastirRef(drawerRef.hedef ?? 'urun', kalan, drawerRef.tab))
  }
  const hedef = drawerRef.hedef ?? 'urun'
  if (tab === 'fiyat') return hedef === 'tedarikci' ? <KimUcuz k={k} /> : <FiyatGecmisi k={k} />
  if (tab === 'ortak') return <OrtakUrunler k={k} onOpen={onOpen} />
  const kural = typeof k.basis.isaret_kurali === 'string' ? k.basis.isaret_kurali : null
  const gosterge = k.satirlar.filter((r) => !('grup' in r)).length
  const serit = karsilastirSeridi(k)
  const sekmeler = KARSILASTIR_SEKME[hedef].filter((x) => x.key !== 'ozet')
  return (
    <div className="dui-stack" data-testid="karsilastir-ozet">
      {serit.length > 0 && <MetricStrip label="Karşılaştırma şeridi" items={serit} />}
      <section className="dui-stack">
        <SectionHead title="Yan yana" count={`${fmtInt(gosterge)} gösterge`} info={kural ?? undefined} />
        <CompareGrid
          columns={sutunlar(k, drawerRef, onOpen, kaldir, (key) => navigate({ pathname: '/teklifler', search: `?grup=${encodeURIComponent(key)}` }))}
          rows={satirlar(k)}
          label={`Karşılaştırma: ${fmtInt(k.sutunlar.length)} ${TUR_BIRIM[hedef]}`}
          layout={layout}
          footer={kural ?? '“en iyi / en kötü” yalnız aynı birimde karşılaştırılabilen satırda işaretlenir.'}
        />
      </section>
      {onTab && sekmeler.length > 0 && <SekmeDizini items={sekmeler.map((x) => ({ key: x.key, label: x.label, desc: x.soru, count: sekmeSayisi(x.key, k) }))} onOpen={onTab} />}
    </div>
  )
}
