/**
 * Mesaj 40 (Tur 52 P0) — eylem sözlüğü (kural B). Her eylemin TEK adı, TEK ikonu (Lucide), TEK stili, TEK yeri vardır.
 * Sayfa yalnız anahtarı ve durumunu (tıklama, kilit nedeni, sayı) verir; ad ve ikon YAZAMAZ (kayıt `ACTIONS`).
 *
 * Grup sırası hiç değişmez; olmayan grup ayırıcısıyla birlikte düşer:
 *   1 Dışa aktar (Excel · PDF) │ 2 İlet (Paylaş · Zamanla) │ 3 Sayfaya özgü (Düzenle · özel eylemler · Sil) │
 *   4 Kayıt (Geri al · Ekle · Kaydet — birincil en sağda)
 * - Sayfada en çok BİR birincil: Kaydet varsa o; yoksa `birincil` istenen ilk eylem (Ekle ya da özel). Sil asla birincil.
 * - Sil her zaman onay penceresi (Dialog) ister; onay düğmesi ne silineceğini söyler.
 * - Kapalı eylem GİZLENMEZ: kesik çizgi + kilit + neden (ipucunda; `KilitNedenleri` ile çubuğun ikinci satırında).
 * - Excel'in adı hep "Excel"; sayı ipucundadır. Seçim varsa (`secili > 0`) tıklama kapsam sorar: Tümü / Seçili.
 * - Telefonda tek "Eylemler" düğmesi → alt sayfa: aynı eylemler, aynı sıra, kapalılar nedeniyle.
 * - Tur 56 (karar: "her şey tablonun üstündeki tek araç satırında"): masaüstünde `menuAdi` taşıyan eylem (Excel) AYRI
 *   DÜĞME OLMAZ — sayfanın tek "⋯" menüsünün İLK öğesidir (`EylemMenusuContext`, `SayfaEylemleri` toplar; bağlam yoksa
 *   çubuk kendi "⋯"ını çizer). Kilit nedeni öğede yazılır; seçim varken öğe "Tümü / Seçili" alt menüsünü açar.
 * Bileşen iş alanı bilmez: kilit nedenini ve sayıyı çağıran söyler.
 */
import { createContext, useContext, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useEkrandaTut } from './ekrandaTut'
import { Icon, type IconName } from './Icon'
import { Dialog } from './Dialog'
import { useMedia, MQ_PHONE } from './useMedia'
import { fmtInt } from './format'
import { HAZIRLANIYOR, MoreMenu, useIndiriliyor, type MoreMenuItem } from './ViewMenu'
import { SAYFA_BILGI_ADI, SayfaBilgiGirisiContext } from './Bilgi'

export type ActionKey = 'excel' | 'pdf' | 'paylas' | 'zamanla' | 'kaydet' | 'ekle' | 'duzenle' | 'sil' | 'geriAl'
export type ActionStil = 'varsayilan' | 'birincil' | 'tehlikeli'
export type ActionGrup = 1 | 2 | 3 | 4

export interface ActionDef {
  ad: string
  ikon: IconName
  /** kayıttaki varsayılan stil (birincil yalnız seçilen tek eylemde çizilir) */
  stil: ActionStil
  grup: ActionGrup
  /** grup içi sıra */
  sira: number
  /** sayfa neden vermezse kapalı eylemin varsayılan nedeni */
  kapaliNeden: string
  /** Tur 56: masaüstünde ayrı düğme değil "⋯" menüsünün öğesi — menüdeki adı */
  menuAdi?: string
}

/** Eylem kaydı (m40-kurallar-notes §12) — tek kaynak. */
export const ACTIONS: Readonly<Record<ActionKey, ActionDef>> = {
  excel: { ad: 'Excel', ikon: 'download', stil: 'varsayilan', grup: 1, sira: 0, kapaliNeden: 'Rolünüzde Excel’e aktarma kapalı', menuAdi: 'Excel indir' },
  pdf: { ad: 'PDF', ikon: 'printer', stil: 'varsayilan', grup: 1, sira: 1, kapaliNeden: 'Yazdırılacak satır yok' },
  paylas: { ad: 'Paylaş', ikon: 'share-2', stil: 'varsayilan', grup: 2, sira: 0, kapaliNeden: 'Önce kaydedin' },
  zamanla: { ad: 'Zamanla', ikon: 'calendar-clock', stil: 'varsayilan', grup: 2, sira: 1, kapaliNeden: 'Önce kaydedin' },
  duzenle: { ad: 'Düzenle', ikon: 'pencil', stil: 'varsayilan', grup: 3, sira: 0, kapaliNeden: 'Bu kayıt düzenlenemez' },
  sil: { ad: 'Sil', ikon: 'trash-2', stil: 'tehlikeli', grup: 3, sira: 99, kapaliNeden: 'Seçili satır yok' },
  geriAl: { ad: 'Geri al', ikon: 'undo-2', stil: 'varsayilan', grup: 4, sira: 0, kapaliNeden: 'Geri alınacak değişiklik yok' },
  ekle: { ad: 'Ekle', ikon: 'plus', stil: 'varsayilan', grup: 4, sira: 1, kapaliNeden: 'Ekleme kapalı' },
  kaydet: { ad: 'Kaydet', ikon: 'save', stil: 'birincil', grup: 4, sira: 2, kapaliNeden: 'Değişiklik yok' },
}

/**
 * Saf (Tur 52a-D): dışa aktarma ipucundaki kapsam metni — sayı sunucu toplamından; bilinmiyorsa "veri yok" (0 yazılmaz).
 * Ör. `kapsamMetni(1723, 'sipariş')` → "1.723 sipariş, şu anki süzgeç ve sütunlarla".
 */
export function kapsamMetni(toplam: number | null | undefined, birim: string, kapsam = 'şu anki süzgeç ve sütunlarla'): string {
  const n = fmtInt(toplam)
  return n === null ? `${birim}: veri yok · ${kapsam}` : `${n} ${birim}, ${kapsam}`
}

/** Sabit sıra (grup, grup içi sıra). */
export const ACTION_SIRASI: readonly ActionKey[] = (Object.keys(ACTIONS) as ActionKey[]).sort(
  (a, b) => ACTIONS[a].grup - ACTIONS[b].grup || ACTIONS[a].sira - ACTIONS[b].sira,
)

export interface ActionSpec {
  onClick?: () => void
  /** kapalıysa nedeni — doluysa eylem kesik çizgili + kilitli görünür, tıklama çalışmaz */
  kilit?: string | null
  /** birincil isteği (Ekle sayfanın ana işiyse). Kaydet varsayılan birincildir; `false` ile geri alınır. Sil'de yok sayılır. */
  birincil?: boolean
  /** açık eylemin ipucu */
  ipucu?: string
  /** Excel: kapsam sayısı metni (ör. "1.723 satır, şu anki süzgeç ve sütunlarla") — adda DEĞİL ipucunda */
  sayi?: string | null
  /** Excel: seçili satır sayısı; >0 ise tıklama "Tümü / Seçili" sorar */
  secili?: number
  /** Excel: tüm kapsamın sayısı (soruda "Tümü (612)") */
  tumu?: number | null
  /** Excel: kapsam seçilince (seçim varken). Verilmezse `onClick` çağrılır. */
  onKapsam?: (k: 'tumu' | 'secili') => void
  /** indirme adresi — düğmede `data-url` (denetim/test) */
  url?: string | null
  /** Sil: onay penceresinin metni; düğme sayıyı söyler (ör. "3 kaydı sil") */
  onay?: { baslik?: ReactNode; metin?: ReactNode; onayAdi?: string }
  testId?: string
}
export type Eylemler = Partial<Record<ActionKey, ActionSpec>>

/** Sayfaya özgü eylem (grup 3): ad en çok 2 kelime + Lucide ikonu. */
export interface OzelEylem {
  anahtar: string
  ad: string
  ikon: IconName
  onClick?: () => void
  kilit?: string | null
  ipucu?: string
  /** aç/kapa eylemi (ör. yıldız): basılı mı */
  basili?: boolean
  birincil?: boolean
  testId?: string
}

export interface PlanOgesi {
  anahtar: string
  ad: string
  ikon: IconName
  grup: ActionGrup
  stil: ActionStil
  kilit: string | null
  ipucu: string | null
  url: string | null
  basili?: boolean
  onClick?: () => void
  spec?: ActionSpec
  testId?: string
}

/**
 * Saf: verilen eylemlerin son düzeni (sıra sabit) + tek birincil seçimi. Verilmeyen anahtar çizilmez (sayfada o eylem
 * yoktur); verilen ama kapalı olan çizilir. Dönen listede `stil === 'birincil'` olan en çok bir öğe vardır.
 */
export function eylemPlani(eylemler: Eylemler, ozel: readonly OzelEylem[] = []): PlanOgesi[] {
  const std = (k: ActionKey): PlanOgesi | null => {
    const s = eylemler[k]
    if (!s) return null
    const d = ACTIONS[k]
    return {
      anahtar: k,
      ad: d.ad,
      ikon: d.ikon,
      grup: d.grup,
      stil: d.stil === 'tehlikeli' ? 'tehlikeli' : 'varsayilan',
      kilit: s.kilit || null,
      ipucu: s.ipucu ?? s.sayi ?? null,
      url: s.url ?? null,
      onClick: s.onClick,
      spec: s,
      testId: s.testId,
    }
  }
  const ozelOgeler: PlanOgesi[] = ozel.map((o) => ({
    anahtar: o.anahtar,
    ad: o.ad,
    ikon: o.ikon,
    grup: 3,
    stil: 'varsayilan',
    kilit: o.kilit || null,
    ipucu: o.ipucu ?? null,
    url: null,
    basili: o.basili,
    onClick: o.onClick,
    testId: o.testId,
  }))
  const plan: PlanOgesi[] = []
  for (const k of ACTION_SIRASI) {
    if (k === 'sil') plan.push(...ozelOgeler) // grup 3: Düzenle → özel eylemler → Sil
    const o = std(k)
    if (o) plan.push(o)
  }
  // tek birincil: Kaydet (geri alınmadıysa) → yoksa birincil istenen ilk eylem (Sil hariç)
  const kaydet = plan.find((o) => o.anahtar === 'kaydet' && eylemler.kaydet?.birincil !== false)
  const istek = (o: PlanOgesi) =>
    o.anahtar !== 'sil' && (o.spec ? o.spec.birincil === true : ozel.find((x) => x.anahtar === o.anahtar)?.birincil === true)
  const secilen = kaydet ?? plan.find(istek)
  if (secilen) secilen.stil = 'birincil'
  return plan
}

/** Aynı nedenli kapalı eylemler tek maddede ("Paylaş, Zamanla ve Yıldız: Önce kaydedin"). */
export function kilitNedenleri(plan: readonly { ad: string; kilit: string | null }[]): { neden: string; adlar: string }[] {
  const m = new Map<string, string[]>()
  plan.forEach((e) => {
    if (e.kilit) m.set(e.kilit, [...(m.get(e.kilit) ?? []), e.ad])
  })
  return [...m].map(([neden, adlar]) => ({
    neden,
    adlar: adlar.length > 1 ? `${adlar.slice(0, -1).join(', ')} ve ${adlar[adlar.length - 1]}` : (adlar[0] ?? ''),
  }))
}

function sinif(o: PlanOgesi): string {
  if (o.kilit) return 'dui-btn dui-btn--default dui-eylem dui-eylem--kilitli'
  const s = o.stil === 'birincil' ? 'dui-btn--primary' : o.stil === 'tehlikeli' ? 'dui-btn--default dui-eylem--tehlikeli' : 'dui-btn--default'
  return `dui-btn ${s} dui-eylem${o.basili ? ' dui-eylem--basili' : ''}`
}

/** Tek eylem düğmesi (kayıttan). `tam`: alt sayfada kapalı eylemin nedeni düğmenin içinde yazılır. */
export function EylemDugmesi({ o, tam, onCalistir }: { o: PlanOgesi; tam?: boolean; onCalistir: (o: PlanOgesi) => void }) {
  // Tur 67-A: indirme sürerken "Hazırlanıyor…" + dönen gösterge; ikinci tıklama yok sayılır (ortak `indir` yolu)
  const iniyor = useIndiriliyor(o.url)
  if (o.kilit) {
    return (
      <button
        type="button"
        className={sinif(o)}
        aria-disabled="true"
        title={`${o.ad} kilitli: ${o.kilit}`}
        data-eylem={o.anahtar}
        data-kilitli="true"
        data-url={o.url ?? undefined}
        data-testid={o.testId}
        onClick={(ev) => ev.preventDefault()}
      >
        <Icon name={o.ikon} />
        <span>{o.ad}</span>
        <Icon name="lock" />
        {tam && <small className="dui-eylem__neden">{o.kilit}</small>}
      </button>
    )
  }
  return (
    <button
      type="button"
      className={sinif(o)}
      title={o.ipucu ?? undefined}
      aria-pressed={o.basili === undefined ? undefined : o.basili}
      data-eylem={o.anahtar}
      data-stil={o.stil}
      data-url={o.url ?? undefined}
      data-testid={o.testId}
      aria-busy={iniyor ? 'true' : undefined}
      aria-disabled={iniyor ? 'true' : undefined}
      onClick={() => (iniyor ? undefined : onCalistir(o))}
    >
      {iniyor ? <Icon name="loader-circle" className="dui-spin" /> : <Icon name={o.ikon} />}
      <span>{iniyor ? HAZIRLANIYOR : o.ad}</span>
    </button>
  )
}

/** Excel kapsam sorusu (seçim varken): Tümü (N) / Seçili (M). */
function KapsamSorusu({ spec, onKapat }: { spec: ActionSpec; onKapat: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  const tut = useEkrandaTut<HTMLDivElement>(undefined, ref)
  useEffect(() => {
    ref.current?.querySelector<HTMLButtonElement>('[role=menuitem]')?.focus()
    const esc = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      onKapat()
    }
    const disari = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onKapat()
    }
    document.addEventListener('keydown', esc, true)
    document.addEventListener('mousedown', disari)
    return () => {
      document.removeEventListener('keydown', esc, true)
      document.removeEventListener('mousedown', disari)
    }
  }, [onKapat])
  const sec = (k: 'tumu' | 'secili') => {
    onKapat()
    if (spec.onKapsam) spec.onKapsam(k)
    else spec.onClick?.()
  }
  return (
    <div ref={tut} className="dui-vmenu__panel dui-vmenu__panel--menu dui-actionbar__kapsam" role="menu" aria-label="Excel kapsamı" data-testid="excel-kapsam">
      <button type="button" role="menuitem" className="dui-vmenu__pick dui-vmenu__pick--row" onClick={() => sec('tumu')}>
        Tümü{spec.tumu !== undefined && spec.tumu !== null ? ` (${spec.tumu.toLocaleString('tr-TR')})` : ''}
      </button>
      <button type="button" role="menuitem" className="dui-vmenu__pick dui-vmenu__pick--row" onClick={() => sec('secili')}>
        Seçili ({(spec.secili ?? 0).toLocaleString('tr-TR')})
      </button>
    </div>
  )
}

/** Sil onayı: güvenli seçenek (Vazgeç) odakta başlar; onay düğmesi ne silineceğini söyler. */
function SilOnayi({ spec, onKapat }: { spec: ActionSpec; onKapat: () => void }) {
  return (
    <Dialog
      open
      icon="trash-2"
      title={spec.onay?.baslik ?? 'Silinsin mi?'}
      onClose={onKapat}
      actions={
        <>
          <button type="button" className="dui-btn dui-btn--default" data-autofocus onClick={onKapat}>
            Vazgeç
          </button>
          <button
            type="button"
            className="dui-btn dui-btn--default dui-eylem--tehlikeli"
            data-testid="sil-onay"
            onClick={() => {
              onKapat()
              spec.onClick?.()
            }}
          >
            {spec.onay?.onayAdi ?? 'Sil'}
          </button>
        </>
      }
    >
      {spec.onay?.metin}
    </Dialog>
  )
}

/** Çubuğun ikinci satırı: kapalı eylemlerin nedenleri. */
export function KilitNedenleri({ plan, testId = 'eylem-kilit-nedenleri' }: { plan: readonly PlanOgesi[]; testId?: string }) {
  const k = kilitNedenleri(plan)
  if (k.length === 0) return null
  return (
    <span className="dui-eylem-cubugu__kilitler dui-noprint" data-testid={testId}>
      {k.map((x) => (
        <span key={x.neden}>
          <strong>{x.adlar}</strong>: {x.neden}
        </span>
      ))}
    </span>
  )
}

/** Tur 56: sayfanın tek "⋯" menüsü — çubuk menüye giden eylemlerini buraya koyar (`null` → kaldırır). */
export interface EylemMenusu {
  koy: (anahtar: string, oge: MoreMenuItem | null) => void
}
export const EylemMenusuContext = createContext<EylemMenusu | null>(null)
/**
 * KAPI Tur 56 ölçümü (panolarda iki "⋯"): kabuğun üst çubuktaki "Daha fazla" menüsü ÇİZİLİYORSA (sayfa eylem yuvasını
 * üstlenmediyse) kabuk bunu sağlar; sayfa çerçevesi dışındaki çubuk Excel'ini oraya koyar, ikinci "⋯" çizilmez.
 */
export const KabukMenusuContext = createContext<EylemMenusu | null>(null)

/** Toplayıcı: çubukların menüye koyduğu öğeler, eylem sözlüğü sırasıyla (Excel önce). `SayfaEylemleri` ve kabuk kullanır. */
export function useEylemMenusuToplayici(): { menu: EylemMenusu; ogeler: MoreMenuItem[] } {
  const [tasinan, setTasinan] = useState<Readonly<Record<string, MoreMenuItem>>>({})
  const menu = useMemo<EylemMenusu>(
    () => ({
      koy: (k, o) =>
        setTasinan((m) => {
          if (o) return { ...m, [k]: o }
          if (!(k in m)) return m
          const kalan = { ...m }
          delete kalan[k]
          return kalan
        }),
    }),
    [],
  )
  const sira = (o: MoreMenuItem) => ACTION_SIRASI.indexOf(o.eylem as ActionKey)
  const ogeler = useMemo(() => Object.values(tasinan).sort((a, b) => sira(a) - sira(b)), [tasinan])
  return { menu, ogeler }
}

/** Masaüstünde menüye giden eylem mi (kayıtta `menuAdi`). */
const menuyeGider = (o: PlanOgesi) => !!(ACTIONS as Readonly<Record<string, ActionDef | undefined>>)[o.anahtar]?.menuAdi

/** Excel kapsam seçenekleri "⋯" alt menüsünde (seçim varken): Tümü (N) / Seçili (M). */
function KapsamSecenekleri({ spec, onKapat }: { spec: ActionSpec; onKapat: () => void }) {
  const sec = (k: 'tumu' | 'secili') => {
    onKapat()
    if (spec.onKapsam) spec.onKapsam(k)
    else spec.onClick?.()
  }
  return (
    <div className="dui-actionbar__kapsam-govde" role="menu" aria-label="Excel kapsamı" data-testid="excel-kapsam">
      <button type="button" role="menuitem" className="dui-vmenu__pick dui-vmenu__pick--row" onClick={() => sec('tumu')}>
        Tümü{spec.tumu !== undefined && spec.tumu !== null ? ` (${spec.tumu.toLocaleString('tr-TR')})` : ''}
      </button>
      <button type="button" role="menuitem" className="dui-vmenu__pick dui-vmenu__pick--row" onClick={() => sec('secili')}>
        Seçili ({(spec.secili ?? 0).toLocaleString('tr-TR')})
      </button>
    </div>
  )
}

/** Plan öğesinden "⋯" öğesi; `guncel` tıklama anındaki son öğeyi verir (kayıtlı öğe her çizimde yenilenmez). */
function menuOgesi(o: PlanOgesi, anahtar: string, guncel: () => PlanOgesi | undefined): MoreMenuItem {
  const d = ACTIONS[o.anahtar as ActionKey]
  const kapsamli = !o.kilit && (o.spec?.secili ?? 0) > 0
  return {
    key: anahtar,
    label: d?.menuAdi ?? o.ad,
    icon: o.ikon,
    kilit: o.kilit,
    eylem: o.anahtar,
    url: o.url,
    ipucu: o.ipucu,
    testId: o.testId,
    ...(kapsamli
      ? {
          submenu: {
            title: d ? `${d.ad} kapsamı` : o.ad,
            render: (kapat: () => void) => {
              const g = guncel()
              return g?.spec ? <KapsamSecenekleri spec={g.spec} onKapat={kapat} /> : null
            },
          },
        }
      : { onSelect: () => guncel()?.onClick?.() }),
  }
}

/** Kayıt imzası: menü öğesi yalnız görünen alanı değişince yeniden konur. */
const imza = (o: PlanOgesi) => [o.anahtar, o.kilit, o.url, o.ipucu, o.testId, o.spec?.secili ?? 0, o.spec?.tumu ?? ''].join('|')

export interface ActionBarProps {
  eylemler: Eylemler
  /** sayfaya özgü eylemler (grup 3) */
  ozel?: readonly OzelEylem[]
  /** araç çubuğunun erişilebilir adı */
  label?: string
  /** telefonda alt sayfa düğmesi/sayfası test kimlikleri (adaptörler eski kimlikleri korur) */
  testIds?: { dugme?: string; menu?: string }
  className?: string
  /** Excel "⋯" menüsüne gitmez, çubukta düğmedir. Varsayılan kapalı; yalnız gelen rapor açar (Tur 84, gelen kaydın eki) */
  excelCubukta?: boolean
}

/** Eylem çubuğu (sağ yuva). Telefonda tek "Eylemler" düğmesi + alt sayfa. */
export function ActionBar({ eylemler, ozel, label = 'Sayfa eylemleri', testIds, className, excelCubukta = false }: ActionBarProps) {
  const telefon = useMedia(MQ_PHONE)
  const tumPlan = eylemPlani(eylemler, ozel)
  // Tur 56: masaüstünde Excel "⋯" menüsünde — çubukta ayrı düğme yok (telefonda alt sayfa aynen; istisna: gelen raporda `excelCubukta`)
  const hepsiCubukta = telefon || excelCubukta
  const menuye = hepsiCubukta ? [] : tumPlan.filter(menuyeGider)
  const plan = hepsiCubukta ? tumPlan : tumPlan.filter((o) => !menuyeGider(o))
  const sayfaMenusu = useContext(EylemMenusuContext)
  const kabukMenusu = useContext(KabukMenusuContext)
  const menu = sayfaMenusu ?? kabukMenusu
  const kimlik = useId()
  const son = useRef<PlanOgesi[]>(menuye)
  useLayoutEffect(() => {
    son.current = menuye
  })
  const menuImza = menuye.map(imza).join('¦')
  useLayoutEffect(() => {
    if (!menu) return
    const anahtarlar = son.current.map((o) => {
      const a = `eylem-${o.anahtar}-${kimlik}`
      menu.koy(a, menuOgesi(o, a, () => son.current.find((x) => x.anahtar === o.anahtar)))
      return a
    })
    return () => anahtarlar.forEach((a) => menu.koy(a, null))
  }, [menu, menuImza, kimlik])
  const [kapsam, setKapsam] = useState(false)
  const [silAcik, setSilAcik] = useState(false)
  const [sayfa, setSayfa] = useState(false)
  const calistir = (o: PlanOgesi) => {
    if (o.anahtar === 'sil' && o.spec) return setSilAcik(true)
    if (o.anahtar === 'excel' && o.spec && (o.spec.secili ?? 0) > 0) return setKapsam(true)
    o.onClick?.()
  }
  // bağlam yoksa (ör. çerçevesiz kullanım) çubuk kendi "⋯"ını çizer — Excel yine menüde
  const kendiMenusu = !menu && menuye.length > 0 ? menuye.map((o) => menuOgesi(o, `eylem-${o.anahtar}`, () => o)) : null
  if (plan.length === 0 && !kendiMenusu) return null
  const excel = eylemler.excel
  const sil = eylemler.sil
  return (
    <span className={['dui-actionbar', 'dui-eylem-cubugu__eylemler', 'dui-noprint', className].filter(Boolean).join(' ')} role="toolbar" aria-label={label}>
      {/* bağlamsız çubuğun kendi "⋯"ı Dışa aktar grubunun yerinde (ilk) — birincil yine en sağda */}
      {kendiMenusu && <MoreMenu label="Daha fazla eylem" items={kendiMenusu} />}
      {telefon ? (
        <EylemSayfasi
          plan={plan}
          acik={sayfa}
          setAcik={setSayfa}
          testIds={testIds}
          calistir={(o) => {
            setSayfa(false)
            calistir(o)
          }}
        />
      ) : (
        plan.map((o, i) => {
          const sonraki = plan[i + 1]
          return (
            <span key={o.anahtar} className="dui-eylem-cubugu__yuva" data-grup={o.grup}>
              <EylemDugmesi o={o} onCalistir={calistir} />
              {o.anahtar === 'excel' && kapsam && excel && <KapsamSorusu spec={excel} onKapat={() => setKapsam(false)} />}
              {sonraki && sonraki.grup !== o.grup && <span className="dui-eylem-cubugu__ayrac" aria-hidden="true" />}
            </span>
          )
        })
      )}
      {telefon && kapsam && excel && <KapsamSorusu spec={excel} onKapat={() => setKapsam(false)} />}
      {silAcik && sil && <SilOnayi spec={sil} onKapat={() => setSilAcik(false)} />}
    </span>
  )
}

function EylemSayfasi({
  plan,
  acik,
  setAcik,
  calistir,
  testIds,
}: {
  plan: PlanOgesi[]
  acik: boolean
  setAcik: (a: boolean) => void
  calistir: (o: PlanOgesi) => void
  testIds?: { dugme?: string; menu?: string }
}) {
  const baslikId = useId()
  const kutu = useRef<HTMLDivElement>(null)
  // Tur 89: telefonda görünür "⋯ Eylemler" sayfası "Bu sayfa hakkında" girişini üstlenir (kabuk ikinci kez çizmez)
  const bilgiGirisi = useContext(SayfaBilgiGirisiContext)
  const girisSahiplen = bilgiGirisi?.sahiplen
  useLayoutEffect(() => (girisSahiplen ? girisSahiplen() : undefined), [girisSahiplen])
  const bilgiAc = bilgiGirisi && bilgiGirisi.n > 0 ? bilgiGirisi.ac : null
  useEffect(() => {
    if (!acik) return
    kutu.current?.focus()
    const k = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setAcik(false)
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [acik, setAcik])
  // Tur 85: sayfa gövdeye çizildiği için kapanınca odak BODY'ye düşüyordu; üç kapatma yolu da (düğme, Esc, perde) buradan geçer
  const dugme = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!acik) return
    const acan = dugme.current
    return () => {
      if (acan?.isConnected) acan.focus({ preventScroll: true })
    }
  }, [acik])
  return (
    <>
      <button
        ref={dugme}
        type="button"
        className="dui-btn dui-btn--default"
        aria-haspopup="dialog"
        aria-expanded={acik}
        onClick={() => setAcik(true)}
        data-testid={testIds?.dugme ?? 'eylemler-dugmesi'}
      >
        <Icon name="ellipsis" />
        <span>Eylemler</span>
      </button>
      {/* Tur 85: alt sayfa gövdeye çizilir. Yerinde çizilince yapışık rapor çubuğunun yığın bağlamında (z-index: 4) kalıyor,
          kendi z-index'i alt menüyü (30) geçemiyordu: son eylemler alt menünün arkasındaydı. Baskıda da yok (`dui-noprint`). */}
      {acik && createPortal(
        <>
          <div className="dui-sheet__scrim dui-noprint" onClick={() => setAcik(false)} aria-hidden="true" />
          <div ref={kutu} className="dui-sheet dui-eylem-sayfasi dui-noprint" role="dialog" aria-modal="true" aria-labelledby={baslikId} tabIndex={-1} data-testid={testIds?.menu ?? 'eylemler-menusu'}>
            <div className="dui-sheet__head">
              <span id={baslikId} className="dui-sheet__title">
                Eylemler
              </span>
              <button type="button" className="dui-btn dui-btn--ghost dui-btn--icon" aria-label="Kapat" onClick={() => setAcik(false)}>
                <Icon name="x" />
              </button>
            </div>
            <div className="dui-sheet__body" role="group" aria-label="Eylemler">
              {plan.map((o, i) => {
                const sonraki = plan[i + 1]
                const ayrac = sonraki ? sonraki.grup !== o.grup : !!bilgiAc
                return (
                  <div key={o.anahtar} className={ayrac ? 'dui-eylem-sayfasi__satir dui-eylem-sayfasi__satir--ayrac' : 'dui-eylem-sayfasi__satir'}>
                    <EylemDugmesi tam o={o} onCalistir={calistir} />
                  </div>
                )
              })}
              {bilgiAc && (
                <div className="dui-eylem-sayfasi__satir">
                  <button
                    type="button"
                    className="dui-btn dui-btn--default dui-eylem"
                    data-testid="eylem-sayfa-bilgi"
                    onClick={() => {
                      setAcik(false)
                      bilgiAc()
                    }}
                  >
                    <Icon name="info" />
                    <span>{SAYFA_BILGI_ADI}</span>
                  </button>
                </div>
              )}
            </div>
          </div>
        </>,
        document.body,
      )}
    </>
  )
}
