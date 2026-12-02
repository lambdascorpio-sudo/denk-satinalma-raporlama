import { useQuery } from '@tanstack/react-query'
import { ApiError, apiGet } from '../api/client'
import { errorText } from '../components/ErrorBox'
import { createContext, useContext, type ReactNode } from 'react'
import { kapsamli, useCekmeceKapsami, type Kapsam } from './cekmeceYoneticisi'
import { EmptyState, ErrorState, InsightBlock, LedgerSection, MQ_PHONE, StatusBadge, fmtDate, fmtDec, fmtInt, isNum, useMedia, type IconName, type InsightRow, type InsightStatus, type InsightTone, type StatusKind } from '../ui'

/**
 * Çekmece içgörü bölümü (Tur 5 E1): /api/icgoru/{tur}/{id} yanıtını Denk UI InsightBlock satırına çevirir.
 * SIRA SUNUCUNUNDUR (X3: TRY etkisi → oran/gün → olumlu en sonda → hesaplanamaz → kilitli); burada yeniden sıralanmaz,
 * hesap yapılmaz, sayı uydurulmaz. Yalnız biçim: TRY etkisi varsa büyük sayı odur, yoksa değer + birim.
 * DB'den gelen metin (cümle, dayanak, neden) React metni olarak girer — HTML olarak YORUMLANMAZ.
 */
export type IcgoruTur = 'kalem' | 'siparis' | 'urun' | 'tedarikci' | 'firma'
export type IcgoruEkran = 'kalem' | 'siparis' | 'urun' | 'tedarikci' | 'firma' | 'teklifler'
export interface IcgoruAction {
  ekran: IcgoruEkran
  id: number
}
export interface IcgoruYanit {
  rows: InsightRow[]
  /** satır anahtarı → ekranda yazılacak sayı (null → "veri yok") */
  display: Map<string, string | null>
  /** satır anahtarı → sunucunun eylemi */
  actions: Map<string, IcgoruAction>
  /** satır anahtarı → sunucunun kısa etiketi (impact_label: "onay kaydı boş", "faturası gelmemiş" …) */
  etiketler: Map<string, string>
  /** satır anahtarı → sunucunun HAM değeri ve birimi (TRY etkisi değil; ör. açık kalem yaşı, gün) */
  hamDeger: Map<string, { value: number | null; unit: string | null }>
  /** satır anahtarı → 10× birim/kayıt şüphesiyle dışarıda kalan kayıt sayısı (basis.suphe_disi / basis.dislanan) */
  suphe: Map<string, number>
  /** Tur 23-A: çekmece kapsamının UYGULANMADIĞI satırlar → sunucunun notu (kapsam_uygulandi=false, kapsam_notu).
   *  Kapsamsız istekte boş. Not satırın dayanağına (i) eklenir; bölüme toptan etiket konmaz. */
  kapsamNotu: Map<string, string>
  counts: { hesaplandi: number; toplam: number }
  donem: string | null
  referenceDate: string | null
  karsilastirma: string | null
  kurYok: number
  orderId: number | null
}

type Obj = Record<string, unknown>
const obj = (v: unknown): Obj | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Obj) : null)
const s = (v: unknown): string | null => (typeof v === 'string' && v.trim() !== '' ? v : null)
const n = (v: unknown): number | null => (isNum(v) ? v : null)
const posInt = (v: unknown): number | null => (typeof v === 'number' && Number.isInteger(v) && v > 0 ? v : null)

const TONES: readonly InsightTone[] = ['iyi', 'kotu', 'dikkat', 'notr', 'bilgi']
const STATUSES: readonly InsightStatus[] = ['hesaplandi', 'hesaplanamaz', 'kilitli']
const EKRANLAR: readonly IcgoruEkran[] = ['kalem', 'siparis', 'urun', 'tedarikci', 'firma', 'teklifler']

export const ACTION_LABEL: Record<IcgoruEkran, string> = {
  kalem: 'Kalemi aç',
  siparis: 'Siparişi aç',
  urun: 'Ürünü aç',
  tedarikci: 'Tedarikçiyi aç',
  firma: 'Firmayı aç',
  teklifler: 'Teklifleri aç',
}

const NUM2 = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 2 })
const neg = (body: string, v: number) => (v < 0 ? `−${body}` : body)

/** TRY tutarı: ≥10 Mn bir ondalık, ≥10 bin iki ondalık Mn, altı tam sayı ("0,70 Mn", "43,2 Mn", "8.400"). */
export function fmtTry(v: number): string {
  const a = Math.abs(v)
  if (a >= 1e7) return neg(`${fmtDec(a / 1e6, 1)} Mn`, v)
  if (a >= 1e4) return neg(`${fmtDec(a / 1e6, 2)} Mn`, v)
  return neg(fmtInt(a) ?? '', v)
}

/** Değerin ekrandaki hâli (birim sayıyla birlikte ya da altyazıda). */
function valueDisplay(value: number, unit: string | null): { text: string; caption: string | null } {
  const a = Math.abs(value)
  switch (unit) {
    case '%':
      return { text: neg(`%${NUM2.format(a)}`, value), caption: null }
    case '%/ay':
      return { text: neg(`%${NUM2.format(a)}`, value), caption: 'aylık' }
    case '×':
      return { text: `${NUM2.format(value)}×`, caption: null }
    case 'TL':
    case 'TRY':
      return { text: fmtTry(value), caption: 'TL' }
    default:
      return { text: neg(NUM2.format(a), value), caption: unit }
  }
}

function basisText(b: unknown): string {
  const o = obj(b)
  if (!o) return typeof b === 'string' ? b : ''
  const text = s(o.text) ?? ''
  const rec = n(o.records)
  return rec === null ? text : [text, `${fmtInt(rec)} kayıt`].filter(Boolean).join(' · ')
}

function coverageText(c: unknown): string | null {
  const o = obj(c)
  if (!o) return null
  const pct = n(o.pct)
  if (pct === null) return null
  const nn = n(o.n)
  const t = n(o.total)
  return `kapsama %${NUM2.format(pct)}${nn !== null && t !== null ? ` (${fmtInt(nn)} / ${fmtInt(t)})` : ''}`
}

/** Sunucu yanıtı → InsightBlock satırları. Sıra korunur. Tanınmayan alan güvenli varsayılana düşer. */
export function parseIcgoru(raw: unknown): IcgoruYanit {
  const root = obj(raw)
  const items = Array.isArray(root?.items) ? root.items : []
  const basis = obj(root?.basis) ?? {}
  const rows: InsightRow[] = []
  const display = new Map<string, string | null>()
  const actions = new Map<string, IcgoruAction>()
  const etiketler = new Map<string, string>()
  const suphe = new Map<string, number>()
  const hamDeger = new Map<string, { value: number | null; unit: string | null }>()
  const kapsamNotu = new Map<string, string>()
  const seen = new Set<string>()
  items.forEach((it, i) => {
    const r = obj(it)
    if (!r) return
    let key = s(r.key) ?? `satir-${i}`
    if (seen.has(key)) key = `${key}-${i}`
    seen.add(key)
    const tone = TONES.includes(r.tone as InsightTone) ? (r.tone as InsightTone) : 'notr'
    const status = STATUSES.includes(r.status as InsightStatus) ? (r.status as InsightStatus) : 'hesaplanamaz'
    const impact = n(r.impact_try)
    const value = n(r.value)
    const unit = s(r.unit)
    let shown: number | null = null
    let caption: string | null = null
    let text: string | null = null
    if (status === 'hesaplandi') {
      if (impact !== null) {
        shown = impact
        text = fmtTry(impact)
        caption = `TL ${s(r.impact_label) ?? 'etkisi'}`
      } else if (value !== null) {
        shown = value
        const d = valueDisplay(value, unit)
        text = d.text
        caption = d.caption
      }
    }
    display.set(key, text)
    const a = obj(r.action)
    const ekran = a && EKRANLAR.includes(a.ekran as IcgoruEkran) ? (a.ekran as IcgoruEkran) : null
    const aid = a ? posInt(a.id) : null
    if (ekran && aid !== null) actions.set(key, { ekran, id: aid })
    hamDeger.set(key, { value, unit })
    const et = s(r.impact_label)
    if (et) etiketler.set(key, et)
    const rb = obj(r.basis)
    const sd = n(rb?.suphe_disi) ?? n(rb?.dislanan)
    if (sd !== null && sd > 0) suphe.set(key, sd)
    const kn = r.kapsam_uygulandi === false ? (s(r.kapsam_notu) ?? 'çekmecenin kapsamı bu satıra uygulanmadı') : null
    if (kn) kapsamNotu.set(key, kn)
    rows.push({
      key,
      tone,
      sentence: s(r.sentence) ?? '—',
      value: shown,
      unit: caption,
      impact_try: impact,
      ratio: n(r.ratio),
      basis: kn ? [basisText(r.basis), kn].filter(Boolean).join(' · ') : basisText(r.basis),
      coverage: coverageText(r.coverage),
      status,
      reason: s(r.reason),
      column: s(r.column),
      action: ekran && aid !== null ? { label: ACTION_LABEL[ekran] } : null,
    })
  })
  const donem = obj(basis.donem)
  const kurYok = (n(basis.order_total_missing_rate_items) ?? 0) + (n(basis.order_total_missing_amount_items) ?? 0)
  return {
    rows,
    display,
    actions,
    etiketler,
    suphe,
    hamDeger,
    kapsamNotu,
    counts: { hesaplandi: rows.filter((x) => x.status === 'hesaplandi' && x.value !== null).length, toplam: rows.length },
    donem: s(donem?.metin),
    referenceDate: s(basis.reference_date),
    karsilastirma: s(basis.karsilastirma_kurali),
    kurYok,
    orderId: posInt(basis.order_id),
  }
}

/** Tek sorgu anahtarı: useApiGet ile aynı (['api', yol, parametre]) → sekme sayısı ile gövde tek istek paylaşır.
 * Tur 23-A: sipariş · ürün · tedarikçi içgörüsü çekmecenin kapsamıyla (year/company_id) gider — kapsam değişince
 * ("Sayfaya uy") anahtar değişir, içgörü yeniden alınır. Kapsam yoksa anahtar eskisiyle birebir. */
function icgoruQuery(tur: IcgoruTur, id: number, kapsam: Kapsam | null): { queryKey: unknown[]; queryFn: (ctx: { signal: AbortSignal }) => Promise<unknown> } {
  switch (tur) {
    case 'kalem': {
      const p = { path: { item_id: id } }
      return { queryKey: ['api', '/api/icgoru/kalem/{item_id}', p], queryFn: ({ signal }: { signal: AbortSignal }) => apiGet('/api/icgoru/kalem/{item_id}', p, signal) as Promise<unknown> }
    }
    case 'siparis': {
      const p = kapsamli({ path: { order_id: id } }, kapsam)
      return { queryKey: ['api', '/api/icgoru/siparis/{order_id}', p], queryFn: ({ signal }: { signal: AbortSignal }) => apiGet('/api/icgoru/siparis/{order_id}', p, signal) as Promise<unknown> }
    }
    case 'urun': {
      const p = kapsamli({ path: { product_id: id } }, kapsam)
      return { queryKey: ['api', '/api/icgoru/urun/{product_id}', p], queryFn: ({ signal }: { signal: AbortSignal }) => apiGet('/api/icgoru/urun/{product_id}', p, signal) as Promise<unknown> }
    }
    case 'tedarikci': {
      const p = kapsamli({ path: { supplier_id: id } }, kapsam)
      return { queryKey: ['api', '/api/icgoru/tedarikci/{supplier_id}', p], queryFn: ({ signal }: { signal: AbortSignal }) => apiGet('/api/icgoru/tedarikci/{supplier_id}', p, signal) as Promise<unknown> }
    }
    case 'firma': {
      const p = { path: { company_id: id } }
      return { queryKey: ['api', '/api/icgoru/firma/{company_id}', p], queryFn: ({ signal }: { signal: AbortSignal }) => apiGet('/api/icgoru/firma/{company_id}', p, signal) as Promise<unknown> }
    }
  }
}

export function useIcgoru(tur: IcgoruTur, id: number, opts?: { enabled?: boolean }) {
  const q = useQuery({ ...icgoruQuery(tur, id, useCekmeceKapsami()), enabled: opts?.enabled ?? true })
  return { q, data: q.data !== undefined ? parseIcgoru(q.data) : null }
}

/** Sekme etiketi: "İçgörü N" (N = sayısı hesaplanan satır; yüklenmeden sayı yazılmaz). */
export function icgoruTabLabel(data: IcgoruYanit | null): string {
  return data ? `İçgörü ${fmtInt(data.counts.hesaplandi)}` : 'İçgörü'
}

const SUB: Record<IcgoruTur, 'fiyat' | 'tutar'> = { kalem: 'fiyat', urun: 'fiyat', siparis: 'tutar', tedarikci: 'tutar', firma: 'tutar' }

/**
 * İçgörü bölümü: yükleniyor · hata · bulunamadı/yetki yok · veri yok · dolu. Koyu tema ve telefon aynı bileşenle
 * (telefonda en çok 3 satır görünür — ds-icgoru-blogu-r2 "390 davranışı").
 */
/** Görünen satır üst sınırı (Tur 22-B: çekmece Özet'inin başında 3); yoksa telefonda 3, masaüstünde 5. */
export const IcgoruUstSinir = createContext<number | null>(null)

export function IcgoruBolumu({ tur, id, onAction }: { tur: IcgoruTur; id: number; onAction: (a: IcgoruAction) => void }) {
  const phone = useMedia(MQ_PHONE)
  const { q, data } = useIcgoru(tur, id)
  const ust = useContext(IcgoruUstSinir)
  const max = ust ?? (phone ? 3 : 5)
  if (q.isError) {
    const st = q.error instanceof ApiError ? q.error.status : null
    if (st === 404)
      return (
        <EmptyState kind="veri-yok" title="İçgörü yok: kayıt bulunamadı ya da görme yetkiniz yok">
          Kayıt silinmiş olabilir ya da bu firmanın verisi hesabınıza açık değil.
        </EmptyState>
      )
    if (st === 403) return <EmptyState kind="yetki-yok" title="Bu kaydın içgörülerini görme yetkiniz yok" />
    return (
      <ErrorState title="İçgörüler alınamadı" message={<>{errorText(q.error)} — eski sayı gösterilmez.</>} onRetry={() => void q.refetch()} />
    )
  }
  const sub = SUB[tur] === 'fiyat' && data?.karsilastirma ? `TL etkisine göre · ${data.karsilastirma}` : 'tutar etkisine göre sıralı'
  const notes = data
    ? ([
        data.donem,
        data.referenceDate ? `veri tarihi ${fmtDate(data.referenceDate) ?? data.referenceDate}` : null,
        data.kurYok > 0 ? `kur ya da tutar yok ${fmtInt(data.kurYok)} kalem (TL toplamı dışında)` : null,
        'sıra sunucudan',
      ].filter(Boolean) as string[])
    : []
  return (
    <div className="dui-stack" data-testid={`icgoru-${tur}`}>
      <InsightBlock
        rows={q.isPending ? null : (data?.rows ?? [])}
        loading={q.isPending}
        sub={sub}
        notes={notes}
        max={max}
        formatValue={(r) => data?.display.get(r.key) ?? null}
        onAction={(r) => {
          const a = data?.actions.get(r.key)
          if (a) onAction(a)
        }}
        emptyText="Sunucu bu kayıt için içgörü satırı döndürmedi."
      />
    </div>
  )
}

/* ═══ Özet vurguları (Tur 6 K6 · tasarım mesaj8 kabuk-cekmece-r3) ════════════════════════════════════
 * Renk YALNIZ üç yerde: başlık rozeti · kritik metriğin DEĞERİ + 2 px üst çizgi · "Dikkat" listesi. Kaynak aynı
 * çekmecenin içgörü yanıtı; burada hesap YOK, yalnız eşleme: içgörü satırının tonu = rozetin tonu. Renkli olan
 * yalnız 'kotu' (tehlike) ve 'dikkat' (uyarı) → çekmece başına en çok 2 ton. 'iyi' · 'notr' · 'bilgi' sade (mürekkep).
 * Hesaplanamaz / kilitli / kapsam dışı: RENKSİZ taralı "veri yok" ya da kapsam dışı metni — Dikkat listesine girmez.
 * 10× kuralı: sunucu fiyat satırını "birim/kayıt şüphesi" nedeniyle hesaplamadıysa (ya da basis.suphe_disi > 0) bu
 * veri eksikliği değil tespit edilmiş kayıt şüphesidir → 'dikkat' tonlu tek "10× fiyat şüphesi" (KAPI: 10× her yerde dikkat).
 * Sıra SUNUCUNUN (tutar etkisine göre, X3); istemci yeniden sıralamaz.
 */
export interface VurguTanimi {
  /** içgörü satır anahtarı (sunucu) */
  key: string
  /** rozetin kısa adı (renkli durumda); işlev verilirse sunucunun kısa etiketiyle (impact_label: "onay kaydı boş",
   *  "faturası gelmemiş" …) seçilir — cümle metni ayrıştırılmaz */
  etiket: string | ((sunucuEtiketi: string | null) => string)
  /** gri durumda rozet adı */
  konu: string
  /** renkli rozetin ikonu (verilmezse rozet türünün ikonu) — renk tek başına anlam taşımaz */
  ikon?: IconName
}
export type VurguDurum = 'renkli' | 'sade' | 'gri'
export interface Vurgu {
  key: string
  /** içgörü satırının tonu (renkli ve sade için AYNEN; gri için 'notr') */
  tone: InsightTone
  durum: VurguDurum
  kind: StatusKind | null
  metin: string
  /** açıklama (sunucu cümlesi ya da hesaplanamama nedeni) — React metni */
  aciklama: string | null
  ikon?: IconName
  /** ekrandaki sayı (içgörüyle aynı biçim) ve altyazısı */
  deger?: string | null
  birim?: string | null
}

/** Ton → rozet türü (StatusBadge'in mevcut genel tonları; yeni renk yok). */
export const TON_ROZET: Partial<Record<InsightTone, StatusKind>> = { kotu: 'tehlike', dikkat: 'uyari' }

const SUPHE_NEDEN = /birim\/kayıt şüphesi|10×/
const KAPSAM_NEDEN = /^veri yetkiniz /

export function ozetVurgulari(data: IcgoruYanit | null, tanimlar: readonly VurguTanimi[]): Vurgu[] {
  if (!data) return []
  const out: Vurgu[] = []
  let suphe = false
  const supheEkle = (aciklama: string | null) => {
    if (suphe) return
    suphe = true
    out.push({ key: 'suphe_10x', tone: 'dikkat', durum: 'renkli', kind: TON_ROZET.dikkat ?? null, metin: '10× fiyat şüphesi', aciklama, ikon: 'help' })
  }
  const tanim = new Map(tanimlar.map((t) => [t.key, t]))
  for (const r of data.rows) {
    const t = tanim.get(r.key)
    if (!t) continue
    if (r.status === 'hesaplanamaz' && r.reason && SUPHE_NEDEN.test(r.reason)) {
      supheEkle(r.reason)
      continue
    }
    if (r.status !== 'hesaplandi') {
      const kapsam = r.status === 'hesaplanamaz' && !!r.reason && KAPSAM_NEDEN.test(r.reason)
      out.push({
        key: r.key,
        tone: 'notr',
        durum: 'gri',
        kind: 'veri-yok',
        metin: `${t.konu}: ${kapsam ? 'veri yetkiniz dışında' : 'veri yok'}`,
        aciklama: r.status === 'kilitli' ? (r.column ? `${r.column} sütunu gelince açılır` : null) : (r.reason ?? null),
      })
      continue
    }
    const kind = TON_ROZET[r.tone] ?? null
    const metin = typeof t.etiket === 'function' ? t.etiket(data.etiketler.get(r.key) ?? null) : t.etiket
    out.push({
      key: r.key,
      tone: r.tone,
      durum: kind ? 'renkli' : 'sade',
      kind,
      metin,
      aciklama: r.sentence,
      deger: data.display.get(r.key) ?? null,
      birim: r.unit ?? null,
      ...(kind && t.ikon ? { ikon: t.ikon } : {}),
    })
    const sd = data.suphe.get(r.key)
    if (sd) supheEkle(`${fmtInt(sd)} kayıt 10× birim/kayıt şüphesiyle karşılaştırma dışında`)
  }
  return out
}

/** Metriğe verilecek ton: yalnız renkli vurgu (kötü/dikkat) varsa onun tonu; yoksa ton yok (mürekkep). */
export function vurguTonu(vs: readonly Vurgu[], key: string): InsightTone | undefined {
  const v = vs.find((x) => x.key === key && x.durum === 'renkli')
  return v ? v.tone : undefined
}

/** Özet sekmesi için vurgular — içgörü sekmesiyle AYNI sorgu (tek istek, önbellek paylaşılır). */
export function useOzetVurgulari(tur: IcgoruTur, id: number, tanimlar: readonly VurguTanimi[]): { vurgular: Vurgu[]; yukleniyor: boolean; hata: boolean } {
  const { q, data } = useIcgoru(tur, id)
  return { vurgular: ozetVurgulari(data, tanimlar), yukleniyor: q.isPending, hata: q.isError }
}

function VurguRozet({ v, children }: { v: Vurgu; children?: ReactNode }) {
  return (
    <span data-vurgu={v.key} data-tone={v.tone} data-durum={v.durum} title={v.aciklama ?? undefined}>
      <StatusBadge kind={v.kind as StatusKind} icon={v.ikon}>
        {children ?? v.metin}
      </StatusBadge>
    </span>
  )
}

/**
 * Özet'in "Dikkat · N" listesi (renkli durumlar, sunucu sırası = tutar etkisine göre) ve altında RENKSİZ
 * "hesaplanamadı" satırı. Dikkat yoksa liste çizilmez ("Dikkat yok" da yazılmaz — metrikler söyler).
 */
export function OzetVurgulari({ vurgular, yukleniyor, hata }: { vurgular: readonly Vurgu[]; yukleniyor?: boolean; hata?: boolean }) {
  if (yukleniyor) return null
  if (hata)
    return (
      <div className="dui-badges" data-testid="ozet-vurgu-gri">
        <StatusBadge kind="veri-yok">durum vurguları: içgörü alınamadı</StatusBadge>
      </div>
    )
  const renkli = vurgular.filter((v) => v.durum === 'renkli' && v.kind)
  const gri = vurgular.filter((v) => v.durum === 'gri')
  return (
    <>
      {renkli.length > 0 && (
        <div data-testid="ozet-vurgu">
          <LedgerSection
            icon="octagon-alert"
            tone="muted"
            title="Dikkat"
            total={fmtInt(renkli.length)}
            sub="tutar etkisine göre (sıra sunucudan)"
            items={renkli.map((v) => ({
              key: v.key,
              primary: <VurguRozet v={v} />,
              secondary: v.aciklama ?? undefined,
              value: v.deger ? (
                <span className="dui-stack">
                  <span>{v.deger}</span>
                  {v.birim && <span className="dui-metric__sub">{v.birim}</span>}
                </span>
              ) : (
                ''
              ),
            }))}
          />
        </div>
      )}
      {gri.length > 0 && (
        <div className="dui-badges" role="group" aria-label="Hesaplanamayan durumlar" data-testid="ozet-vurgu-gri">
          {gri.map((v) => (
            <VurguRozet key={v.key} v={v} />
          ))}
        </div>
      )}
    </>
  )
}

/** Başlık rozeti: en kritik (sunucu sırasında ilk) renkli durum; yoksa rozet yok. */
export function VurguBasligi({ tur, id, tanimlar }: { tur: IcgoruTur; id: number; tanimlar: readonly VurguTanimi[] }) {
  const { vurgular } = useOzetVurgulari(tur, id, tanimlar)
  const ilk = vurgular.find((v) => v.durum === 'renkli' && v.kind)
  if (!ilk) return null
  return (
    <span data-testid="baslik-vurgu">
      <VurguRozet v={ilk} />
    </span>
  )
}

/* Çekmece başına izlenen kritik durumlar (satır anahtarları sunucunun: app/services/analytics/icgoru.py). */
export const SIPARIS_VURGU: readonly VurguTanimi[] = [
  // gecikme: açık kalem yaşı Ayarlar'daki gecikme eşiğini aştıysa sunucu 'kotu' der (eşik altı 'bilgi' → sade)
  { key: 'acik_kalem', etiket: 'gecikme', konu: 'açık kalem yaşı', ikon: 'clock' },
  { key: 'onay_zinciri', etiket: (e) => e ?? 'onay zinciri uzun', konu: 'onay kaydı', ikon: 'file-x' },
  { key: 'fiyat_etkisi', etiket: 'son alıma göre pahalı', konu: 'son alıma göre fiyat', ikon: 'arrow-up-right' },
]
export const KALEM_VURGU: readonly VurguTanimi[] = [
  {
    key: 'teslim_fatura',
    etiket: (e) => (e === 'açık tutar' ? 'gecikme' : e === 'faturası gelmemiş' ? 'faturasız' : (e ?? 'teslim / fatura')),
    konu: 'teslim / fatura',
    ikon: 'file-x',
  },
  { key: 'onceki_alim', etiket: 'son alıma göre pahalı', konu: 'son alıma göre fiyat', ikon: 'arrow-up-right' },
  { key: 'anomali', etiket: 'olağan dışı fiyat', konu: 'ürün medyanına göre fiyat', ikon: 'arrow-up-down' },
]
export const URUN_VURGU: readonly VurguTanimi[] = [
  { key: 'tek_kaynak', etiket: 'tek kaynak', konu: 'tek kaynak', ikon: 'link' },
  { key: 'fiyat_egilimi', etiket: 'fiyat artıyor', konu: 'fiyat eğilimi', ikon: 'arrow-up-right' },
]
export const TEDARIKCI_VURGU: readonly VurguTanimi[] = [
  { key: 'faturasiz', etiket: 'faturasız', konu: 'faturasız tutar', ikon: 'file-x' },
  { key: 'fiyat_artis_hizi', etiket: 'fiyat artışı grubun üstünde', konu: 'fiyat artış hızı', ikon: 'arrow-up-right' },
]
export const FIRMA_VURGU: readonly VurguTanimi[] = [
  // gecikme: firmanın açık kalemlerinden Ayarlar eşiğini aşan varsa sunucu 'kotu' der
  { key: 'acik_kalem', etiket: 'gecikme', konu: 'açık kalem yaşı', ikon: 'clock' },
  { key: 'teklifsiz_pay', etiket: 'teklifsiz harcama grubun üstünde', konu: 'teklifsiz harcama' },
  { key: 'onaysiz_pay', etiket: 'onay kaydı boş payı grubun üstünde', konu: 'onay kaydı boş payı', ikon: 'file-x' },
  { key: 'grup_pahali', etiket: 'grup ortalamasından pahalı', konu: 'grup fiyatı', ikon: 'arrow-up-right' },
]
