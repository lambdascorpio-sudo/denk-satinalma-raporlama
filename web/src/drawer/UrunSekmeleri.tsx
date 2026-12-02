import { Fragment, useContext, useState } from 'react'
import { useNavigate } from 'react-router'
import { useApiGet } from '../api/query'
import { UrunKuralNotu } from '../pages/ayarlar/haric/KuralKapsami'
import { urunKuralNotuOku } from '../pages/ayarlar/haric/haricVeri'
import { errorCode, errorText } from '../components/ErrorBox'
import { MeContext } from '../auth/MeContext'
import { KategoriAta } from '../pages/ayarlar/Kategoriler'
import {
  BarTrend,
  Button,
  DataTable,
  EmptyState,
  EntityLink,
  ErrorState,
  LineChart,
  MetricStrip,
  NoData,
  SectionHead,
  SekmeDizini,
  Skeleton,
  fmtAmount,
  fmtDate,
  fmtInt,
  fmtOne,
  fmtPct,
  fmtSayi,
  type Column,
  type SekmeDiziniOgesi,
  type StripItem,
} from '../ui'
import { kapsamli, useCekmeceKapsami } from './cekmeceYoneticisi'
import type { DrawerRef } from './drawerState'
import { IcgoruBolumu, IcgoruUstSinir, OzetVurgulari, URUN_VURGU, useOzetVurgulari, vurguTonu, type IcgoruAction } from './Icgoru'
import { cekmeceTedarikciSayisi, tedarikciSayisi, tedarikciSayisiKurali } from './UrunCekmece'
import { UrunFiyatGecmisi, ayniGunNotu, birimEtiketi, oncekiEtiketi, fiyat, parseFiyatGecmisi, type FiyatGecmisi, type Seri } from './UrunFiyat'
import { num, str } from '../pages/satinalma/veri'

/**
 * Tur 36-C — Ürün çekmecesi, Mesaj 25 r2 (m25-urun-r): Özet (fiyat hikâyesi; ABC + kategori şeritte) · Fiyat geçmişi
 * (TimeScatter + DeltaBars) · Tedarikçiler (şu an en ucuz + min–max/toplam/teslim/son) · Siparişler · Yıllar.
 * Fiyat yalnız AYNI seri içinde karşılaştırılır (firma × para birimi × ölçü birimi — X6); farklı para birimi sıralanmaz.
 */
type OnOpen = (r: DrawerRef) => void
type Row = Record<string, unknown>
type Dizin = (sayilar: Partial<Record<string, number | null>>) => SekmeDiziniOgesi[]

const rows = (v: unknown): Row[] => (Array.isArray(v) ? v.filter((x): x is Row => !!x && typeof x === 'object') : [])
const pid = (v: unknown): number | null => (typeof v === 'number' && Number.isInteger(v) && v > 0 ? v : null)

/** Ürün çekmecesinin ana sorgusu (sekme çubuğu ve gövde AYNI anahtar). */
export function useUrun(id: number) {
  return useApiGet('/api/analytics/product/{product_id}', kapsamli({ path: { product_id: id } }, useCekmeceKapsami()))
}
/** Fiyat geçmişi (tüm dönem; Fiyat geçmişi sekmesiyle AYNI sorgu anahtarı). */
export function useFiyatGecmisi(id: number) {
  const q = useApiGet('/api/products/{product_id}/fiyat-gecmisi', { path: { product_id: id } })
  return { q, d: q.data ? parseFiyatGecmisi(q.data) : null }
}

export function urunSayilari(d: unknown): Partial<Record<string, number | null>> {
  const o = (d ?? null) as { supplier_comparison?: unknown; spend_by_year?: unknown } | null
  if (!o) return {}
  return { tedarikciler: tedarikciSayisi(o.supplier_comparison), yillar: rows(o.spend_by_year).length }
}

/** Ana seri: en çok alımlı (eşitlikte sunucu sırası). Seri yoksa null. */
export function anaSeri(d: FiyatGecmisi | null): Seri | null {
  if (!d) return null
  return d.seriler.reduce<Seri | null>((a, s) => (a === null || s.alim - s.iptal > a.alim - a.iptal ? s : a), null)
}

/** "Şu an en ucuz": serideki her tedarikçinin SON alımı, fiyata göre artan. Tedarikçisiz alım sıraya girmez. */
export function suAnEnUcuz(s: Seri | null): { id: number | null; ad: string | null; fiyat: number; tarih: string }[] {
  if (!s) return []
  const son = new Map<string, { id: number | null; ad: string | null; fiyat: number; tarih: string }>()
  for (const a of [...s.alimlar].sort((x, y) => x.tarih.localeCompare(y.tarih) || x.kalemId - y.kalemId)) {
    if (a.tedarikciId === null && !a.tedarikci) continue
    if (a.sinif === 'supheli') continue // 10× şüpheli alım sıraya girmez (sunucu sınıfı)
    son.set(String(a.tedarikciId ?? a.tedarikci), { id: a.tedarikciId, ad: a.tedarikci, fiyat: a.fiyat, tarih: a.tarih })
  }
  return [...son.values()].sort((x, y) => x.fiyat - y.fiyat || (x.ad ?? '').localeCompare(y.ad ?? '', 'tr'))
}

function Hata({ q, label }: { q: { error: unknown; refetch: () => unknown }; label: string }) {
  return (
    <ErrorState title={`${label} alınamadı`} message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
  )
}

// ═══ Özet — "Fiyat nasıl değişti?" · üst şerit (son fiyat, ABC, kategori…) + fiyat hikâyesi + Sekmelerde ═══════

/** Tur 41 B: "Alım sıklığı" alt satırı — aralık yoksa nedeni; son alımdan bu yana gün (veri tarihine göre). */
export function siklikAlt(seri: Seri | null): string | undefined {
  const k = seri?.siklik
  if (!k) return undefined
  const parca = [k.ortAralikGun === null ? k.neden : null, k.sonAlimdanGun !== null ? `son alımdan bu yana ${fmtInt(k.sonAlimdanGun) ?? ''} gün` : null]
  return parca.filter((x): x is string => !!x).join(' · ') || undefined
}

/** Tur 41 B: alımın miktarı (yuvarlanmaz) + birimi; 10× miktar şüphesi yalnız işaret. */
export function alimMiktari(a: { miktar: number | null; birim: string | null; miktarSinif: string | null }): string {
  const m = a.miktar === null ? 'yok' : `${fmtSayi(a.miktar) ?? ''} ${a.birim ?? 'birim bilinmiyor'}`
  return a.miktarSinif === 'supheli' ? `${m} (10× şüpheli miktar)` : m
}

/** Tur 45-B: içe aktarılan ürün serbest alanlarından (products.extra) çekmecede gösterilenler — yalnız VARSA. */
export const URUN_EK_ALANLAR: readonly (readonly [string, string])[] = [
  ['malzeme_grubu', 'Malzeme grubu'],
  ['alt_grup', 'Alt grup'],
  ['marka', 'Marka'],
]
/** products.extra (JSON metni ya da nesne) → {anahtar: değer}; okunamazsa boş (uydurma yok). */
export function urunEk(v: unknown): Record<string, string> {
  let o: unknown = v
  if (typeof v === 'string') {
    try {
      o = JSON.parse(v)
    } catch {
      return {}
    }
  }
  if (!o || typeof o !== 'object' || Array.isArray(o)) return {}
  const out: Record<string, string> = {}
  for (const [k, x] of Object.entries(o as Record<string, unknown>)) {
    if (x === null || x === undefined || x === '') continue
    if (typeof x === 'string' || typeof x === 'number') out[k] = String(x)
  }
  return out
}

/** Özet "Son alımlar" listesinde gösterilen satır sayısı (eski değişim noktaları listesiyle aynı); tümü Fiyat geçmişi. */
export const SON_ALIM_N = 3

export function UrunOzet({ id, onTab, onOpen, dizin }: { id: number; onTab: (t: string) => void; onOpen: OnOpen; dizin: Dizin }) {
  const q = useUrun(id)
  const { q: fq, d: fg } = useFiyatGecmisi(id)
  const yonetici = useContext(MeContext)?.role === 'admin'
  const [katAta, setKatAta] = useState(false)
  // kritik durum tonları içgörü yanıtından (aynı sorgu); şeritte YALNIZ 8 px işaret (Tur 6 K6 + Mesaj 25)
  const vz = useOzetVurgulari('urun', id, URUN_VURGU)
  const isaret = (k: string) => {
    const t = vurguTonu(vz.vurgular, k)
    return t === 'kotu' ? 'kotu' : t === 'dikkat' ? 'dikkat' : undefined
  }
  if (q.isPending) return <Skeleton layout="kart" label="Ürün yükleniyor" />
  if (q.isError) return <Hata q={q} label="Ürün" />
  const d = (q.data ?? {}) as Row
  const p = (d.product ?? {}) as Row
  const ek = urunEk(p.extra)
  const yil = rows(d.spend_by_year)
  const harcama = yil.reduce<number | null>((a, r) => (num(r.total_spend) === null ? a : (a ?? 0) + (num(r.total_spend) as number)), null)
  const seri = anaSeri(fg)
  // karar 2026-10-04: son ALIM ve önceki alım (sunucu ozet.son_alim; TEK tanım icgoru.onceki_alim: önceki alım günü,
  // çok alımlı günde miktar ağırlıklı ortalama — etiket bunu açıkça yazar)
  const sonAlim = seri?.sonAlim ?? null
  const sonFiyat = sonAlim?.fiyat ?? null
  const birim = seri ? birimEtiketi(seri) : undefined
  const sonAlimlar = seri ? seri.sonAlimlar.slice(0, SON_ALIM_N) : []
  const ayniGun = ayniGunNotu(sonAlim)
  const items: StripItem[] = [
    {
      key: 'son',
      label: 'Son fiyat',
      value: sonFiyat === null ? null : fiyat(sonFiyat),
      unit: birim,
      sub: sonAlim?.pct != null ? `önceki alıma göre ${fmtPct(sonAlim.pct, { signed: true })}${sonAlim.oncekiAyniGun > 1 ? ` · önceki gün ${fmtInt(sonAlim.oncekiAyniGun)} alım ort.` : ''}` : (sonAlim?.neden ?? undefined),
      spark: seri ? seri.aylik.map((a) => a.fiyat) : undefined,
      mark: isaret('fiyat_egilimi'),
      info: `En çok alımlı seride (firma · para birimi · ölçü birimi) son alımın birim fiyatı; değişim önceki alım gününe göre (aynı para birimi ve ölçü birimi; o gün birden çok alım varsa günün miktar ağırlıklı ortalaması; aynı gündeki alımlar birbiriyle kıyaslanmaz).${ayniGun ? ` ${ayniGun}` : ''}`,
    },
    // Tur 41 B: son alımın KENDİ miktarı (yuvarlanmaz) + alım sıklığı (veri tarihine göre) — aynı ana seri
    {
      key: 'miktar',
      label: 'Son alım miktarı',
      value: fmtSayi(sonAlim?.miktar ?? null),
      unit: sonAlim?.miktar != null ? (sonAlim.birim ?? 'birim bilinmiyor') : undefined,
      sub: sonAlim?.miktarSinif === 'supheli' ? '10× şüpheli miktar (yalnız işaret)' : sonAlim?.miktarSinif === 'belirsiz' ? 'miktar 10× belirsiz (az örnek)' : undefined,
      mark: sonAlim?.miktarSinif === 'supheli' ? 'dikkat' : undefined,
      info: 'Son fiyatla aynı alımın (sipariş kalemi) miktarı ve ölçü birimi; toplanmaz. 10× işareti: serinin miktarları fiyattaki grup kuralıyla sınıflanır — yalnız işaret, sayı değişmez.',
    },
    {
      key: 'siklik',
      label: 'Alım sıklığı',
      value: seri?.siklik?.ortAralikGun != null ? `ortalama ${fmtSayi(seri.siklik.ortAralikGun, 1) ?? ''} günde bir` : null,
      sub: siklikAlt(seri),
      info: `Ana seride (firma · para birimi · ölçü birimi) iptal dışı alım günleri arası ortalama gün; aynı gün tek sayılır, en az 2 alım günü gerekir. "Son alımdan bu yana" bugüne değil veri tarihine göre${seri?.siklik?.referansTarih ? ` (${fmtDate(seri.siklik.referansTarih) ?? ''})` : ''}.`,
    },
    { key: 'abc', label: 'ABC sınıfı', value: str(d.abc_class), info: 'Harcama pareto sıralaması (süzgeç kapsamında).' },
    { key: 'kategori', label: 'Kategori', value: str(p.category_name), info: 'Açan sütun: ürün kategorisi (ürün grubu).' },
    { key: 'harcama', label: 'Harcama', value: fmtAmount(harcama), unit: 'TL' },
    // "tek kaynak" bir KURALDIR (pencere, sipariş ve harcama eşiği — sunucu); tek satır tedarikçi sayısı onu iddia etmez
    // Tur 90: sayı şirket genelinden (yetki dahilinde); süzgeç yalnız Tedarikçiler sekmesindeki listeyi daraltır
    { key: 'tedarikci', label: 'Tedarikçi', value: fmtInt(cekmeceTedarikciSayisi(d)), mark: isaret('tek_kaynak'), sub: cekmeceTedarikciSayisi(d) === 1 ? 'tüm dönemde tek tedarikçi' : undefined, info: tedarikciSayisiKurali(d) ?? undefined },
  ]
  return (
    <>
      {/* Tur 63-I (Mesaj 41 G): kalıcı hariç tutma kuralı notu — çekmecenin en üstünde (kural yoksa çizilmez) */}
      <UrunKuralNotu not={urunKuralNotuOku(fq.data)} />
      <MetricStrip items={items} label="Ürün üst şerit" />
      {/* Tur 45-B: ürün kodu + içe aktarılan grup/marka (varsa) */}
      <dl className="dui-kv" data-testid="urun-kimlik">
        <dt>Ürün kodu</dt>
        <dd className="dui-num">{str(p.code) ?? <NoData />}</dd>
        {URUN_EK_ALANLAR.filter(([k]) => ek[k] !== undefined).map(([k, ad]) => (
          <Fragment key={k}>
            <dt>{ad}</dt>
            <dd>{ek[k]}</dd>
          </Fragment>
        ))}
      </dl>
      <OzetVurgulari {...vz} />
      <section>
        <SectionHead title="Fiyat hikâyesi" count={birim ? `aylık ort. · ${birim}` : undefined} info="Ana seride aylık ağırlıklı ortalama fiyat (aynı ayın alımları ortalanır). Tek tek alımlar aşağıda: Son alımlar." />
        {fq.isPending ? (
          <Skeleton layout="satirlar" satir={3} label="Fiyat hikâyesi yükleniyor" />
        ) : fq.isError ? (
          <Hata q={fq} label="Fiyat geçmişi" />
        ) : !seri || seri.aylik.length === 0 ? (
          <NoData>fiyat geçmişi yok</NoData>
        ) : (
          <LineChart
            label={`Fiyat hikâyesi · ${birimEtiketi(seri)}`}
            labels={seri.aylik.map((a) => a.ay)}
            series={[{ key: seri.anahtar, label: seri.firma ?? seri.paraBirimi, tone: 0, values: seri.aylik.map((a) => a.fiyat) }]}
            formatValue={(v) => fiyat(v) ?? ''}
            height={150}
            endLabels={false}
          />
        )}
      </section>
      {seri && sonAlimlar.length > 0 && (
        <section>
          <SectionHead
            title="Son alımlar"
            count={`${fmtInt(sonAlimlar.length)} / ${fmtInt(seri.sonAlimlar.length)} alım`}
            info="Her satır bir alım (sipariş kalemi), yeniden eskiye; iptal kalem işaretli ve yüzdesiz; fiyat alımın kendi birim fiyatı. Değişim önceki alım gününe göre (aynı para birimi ve ölçü birimi): o gün birden çok alım varsa günün miktar ağırlıklı ortalaması, parantezde yazar. Aynı gündeki alımlar birbiriyle kıyaslanmaz. 10× şüpheli alım kıyaslanmaz."
          />
          <ul className="dui-stack" aria-label="Son alımlar">
            {sonAlimlar.map((a) => (
              <li key={a.kalemId} className="dui-num">
                {`${fmtDate(a.tarih) ?? a.tarih} · `}
                {a.tedarikciId !== null ? (
                  <EntityLink onOpen={() => onOpen({ kind: 'tedarikci', id: a.tedarikciId as number })} title="Tedarikçi çekmecesini aç">
                    {a.tedarikci ?? `Tedarikçi #${a.tedarikciId}`}
                  </EntityLink>
                ) : (
                  (a.tedarikci ?? 'tedarikçi yok')
                )}
                {` · ${fiyat(a.fiyat) ?? '—'} ${birimEtiketi(a)} · `}
                {a.iptal ? 'iptal · ' : ''}
                {a.pct !== null && !a.iptal ? `önceki alıma göre ${fmtPct(a.pct, { signed: true }) ?? ''} (${oncekiEtiketi(a) ?? ''})` : (a.neden ?? 'karşılaştırılmadı')}
                {` · miktar ${alimMiktari(a)}`}
                {a.ayniGun > 1 ? ` · aynı gün ${fmtInt(a.ayniGun)} alım` : ''}
              </li>
            ))}
          </ul>
          {seri.sonAlimlar.length > sonAlimlar.length && (
            <div className="dui-toolbar">
              <Button icon="chevron-right" onClick={() => onTab('fiyat')}>
                {`Tümü (${fmtInt(seri.sonAlimlar.length)}) · Fiyat geçmişi`}
              </Button>
            </div>
          )}
        </section>
      )}
      <SekmeDizini items={dizin(urunSayilari(q.data))} onOpen={onTab} />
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

// ═══ Fiyat geçmişi — "Her alım nerede, hangi alımda sıçradı?" (+ İçgörüler, tek yer) ═══════════════════════════

export function UrunFiyatSekmesi({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const navigate = useNavigate()
  const [acik, setAcik] = useState(false)
  const onAction = (a: IcgoruAction) => {
    if (a.ekran === 'teklifler') navigate({ pathname: '/teklifler' })
    else if (!(a.ekran === 'urun' && a.id === id)) onOpen({ kind: a.ekran, id: a.id })
  }
  return (
    <>
      <UrunFiyatGecmisi id={id} onOpen={onOpen} />
      <section>
        <SectionHead
          title={
            <Button icon={acik ? 'chevron-down' : 'chevron-right'} onClick={() => setAcik((v) => !v)} aria-expanded={acik}>
              İçgörüler
            </Button>
          }
        />
        {acik && (
          <IcgoruUstSinir.Provider value={3}>
            <IcgoruBolumu tur="urun" id={id} onAction={onAction} />
          </IcgoruUstSinir.Provider>
        )}
      </section>
    </>
  )
}

// ═══ Tedarikçiler — "Şu an kim en ucuz?" ═════════════════════════════════════════════════════════════════════

export function UrunTedarikcilerSekmesi({ id, onOpen }: { id: number; onOpen: OnOpen }) {
  const q = useUrun(id)
  const { q: fq, d: fg } = useFiyatGecmisi(id)
  if (q.isPending) return <Skeleton layout="tablo" label="Tedarikçiler yükleniyor" />
  if (q.isError) return <Hata q={q} label="Tedarikçiler" />
  const sup = rows((q.data as Row | undefined)?.supplier_comparison)
  const seri = anaSeri(fg)
  const sira = suAnEnUcuz(seri)
  const cols: Column<Row>[] = [
    {
      key: 'ad',
      header: 'Tedarikçi',
      cell: (r) => {
        const s = pid(r.supplier_id)
        const ad = str(r.supplier_name)
        return s !== null ? (
          <EntityLink onOpen={() => onOpen({ kind: 'tedarikci', id: s })} title={ad ?? undefined}>
            {ad ?? `Tedarikçi #${s}`}
          </EntityLink>
        ) : (
          <span className="dui-truncate" title={ad ?? undefined}>{ad ?? '—'}</span>
        )
      }, text: (r) => str(r.supplier_name) ?? '', width: 'minmax(150px, 2fr)', phoneSlot: 'title', compact: 'id' },
    {
      key: 'ort',
      header: 'Ort. birim',
      // Tur 41 B: miktar ağırlıklı, satırın para birimi ve ölçü biriminde (satır = tedarikçi × para birimi × birim)
      cell: (r) => (num(r.avg_price) === null ? <NoData /> : `${fiyat(num(r.avg_price)) ?? ''} ${str(r.currency) ?? ''}${str(r.unit) ? ` / ${str(r.unit) ?? ''}` : ''}`.trim()),
      width: '150px',
      mono: true,
      compact: 'sub',
    },
    {
      key: 'aralik',
      header: 'Aralık', info: 'En düşük – en yüksek',
      cell: (r) => (num(r.min_price) === null || num(r.max_price) === null ? <NoData /> : `${fiyat(num(r.min_price))}–${fiyat(num(r.max_price))} ${str(r.currency) ?? ''}`.trim()),
      width: '160px',
      mono: true,
      compact: 'sub',
    },
    { key: 'toplam', header: 'Toplam · TL', tur: 'tutar', cell: (r) => fmtAmount(num(r.total_spend)) ?? <NoData />, sortValue: (r) => num(r.total_spend), phoneSlot: 'value', compact: 'value' },
    { key: 'teslim', header: 'Teslim', tur: 'sayi', cell: (r) => (num(r.avg_lead_days) === null ? <NoData /> : `${fmtOne(num(r.avg_lead_days))} gün`), compact: 'sub' },
    { key: 'son', header: 'Son', tur: 'tarih', cell: (r) => fmtDate(r.last_order_date) ?? <NoData />, compact: 'status' },
  ]
  return (
    <>
      <section data-testid="su-an-en-ucuz">
        <SectionHead
          title="Şu an en ucuz"
          count={seri ? `son alım · ${birimEtiketi(seri)}` : undefined}
          info="Her tedarikçinin ana serideki (aynı firma · para birimi · ölçü birimi) SON alım fiyatı, artan. Farklı para birimi karşılaştırılmaz; diğer seriler Fiyat geçmişi’nde."
        />
        {fq.isPending ? (
          <Skeleton layout="tablo" label="Son fiyatlar yükleniyor" />
        ) : fq.isError ? (
          <Hata q={fq} label="Fiyat geçmişi" />
        ) : sira.length === 0 ? (
          <NoData>son alım fiyatı yok</NoData>
        ) : (
          <ol className="dui-stack">
            {sira.map((t, i) => (
              <li key={`${t.id ?? t.ad}`} className="dui-toolbar">
                <span className="dui-num">{i + 1}</span>
                {t.id !== null ? (
                  <EntityLink onOpen={() => onOpen({ kind: 'tedarikci', id: t.id as number })} title="Tedarikçi çekmecesini aç">
                    {t.ad ?? `Tedarikçi #${t.id}`}
                  </EntityLink>
                ) : (
                  <span>{t.ad}</span>
                )}
                <span className="dui-num">{`${fiyat(t.fiyat)} ${seri?.paraBirimi ?? ''}`.trim()}</span>
                <span className="dui-num">{fmtDate(t.tarih)}</span>
              </li>
            ))}
          </ol>
        )}
      </section>
      <section>
        <SectionHead title="Tedarikçiler" count={`${fmtInt(tedarikciSayisi(sup))} / ${fmtInt(tedarikciSayisi(sup))}`} info="Satır = tedarikçi × para birimi × ölçü birimi (X6). Satır → tedarikçi çekmecesi." />
        <p className="dui-sentence__rule">
          Fiyat aynı ürün, aynı para birimi ve aynı ölçü biriminde; birden çok para birimi ya da birimle alınan tedarikçi her biri için ayrı satırdır, farklı para
          birimleri karşılaştırılmaz ve çevrilmiş ortak fiyat yoktur. Ortalama birim fiyat miktar ağırlıklıdır (iptal dışı). Toplam TL kur çevrimli harcamadır.
        </p>
        {sup.length === 0 ? (
          <EmptyState kind="veri-yok" title="Tedarikçi kaydı yok" />
        ) : (
          <DataTable
            rows={sup}
            columns={cols}
            rowKey={(r) => `${String(r.supplier_id)}-${str(r.currency) ?? ''}-${str(r.unit) ?? ''}`}
            label="Ürünün tedarikçileri"
            fit
            openLabel="Tedarikçi çekmecesini aç"
            onOpen={(r) => {
              const s = pid(r.supplier_id)
              if (s !== null) onOpen({ kind: 'tedarikci', id: s })
            }}
          />
        )}
      </section>
    </>
  )
}

// ═══ Yıllar — "Yıldan yıla ne kadar alındı?" ═════════════════════════════════════════════════════════════════

const YIL_COLS: Column<Row>[] = [
  { key: 'yil', header: 'Yıl', cell: (r) => str(r.year) ?? '—', width: '80px', mono: true, phoneSlot: 'title', compact: 'id' },
  { key: 'harcama', header: 'Harcama · TL', tur: 'tutar', cell: (r) => fmtAmount(num(r.total_spend)) ?? <NoData />, phoneSlot: 'value', compact: 'value' },
  { key: 'siparis', header: 'Sipariş', tur: 'sayi', cell: (r) => fmtInt(num(r.order_count)) ?? <NoData />, compact: 'sub' },
]

export function UrunYillarSekmesi({ id }: { id: number }) {
  const q = useUrun(id)
  if (q.isPending) return <Skeleton layout="tablo" label="Yıllar yükleniyor" />
  if (q.isError) return <Hata q={q} label="Yıllar" />
  const yil = rows((q.data as Row | undefined)?.spend_by_year)
  if (yil.length === 0) return <EmptyState kind="veri-yok" title="Yıl kırılımı yok" />
  return (
    <section>
      <SectionHead title="Yıllara göre" count={fmtInt(yil.length)} info="TL kur çevrimli harcama ve sipariş sayısı (iptal dışı)." />
      <BarTrend
        label="Yıllara göre harcama"
        bars={yil.map((r) => ({ key: str(r.year) ?? '', label: str(r.year) ?? '', value: num(r.total_spend), title: `${str(r.year) ?? ''}: ${fmtAmount(num(r.total_spend)) ?? 'veri yok'}` }))}
        formatValue={(v) => fmtAmount(v) ?? ''}
        height={120}
      />
      <DataTable rows={yil} columns={YIL_COLS} rowKey={(r) => str(r.year) ?? ''} label="Yıllara göre" fit />
    </section>
  )
}
