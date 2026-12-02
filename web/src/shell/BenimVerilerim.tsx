import { useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useSearchParams } from 'react-router'
import { useApiGet } from '../api/query'
import { useCurrentUser } from '../auth/MeContext'
import { Button, FacetChoiceList, FacetSheet, Icon, MQ_PHONE, useMedia } from '../ui'
import { useFilters } from './filters'
import { formatF, readSuzgecler, yazSuzgecler, type AlanSecimi } from './suzgec'

/**
 * Mesaj 34 "Benim verilerim" (karar 8–10, 14; SOZLESME Tur 46): kişisel kısayol = SIRADAN bir süzgeç
 * `f=satinalmaci:<ad1>|<ad2>` (kullanıcının /me `satinalmaci_adlari`). Ayrı adres durumu yok: çip kullanıcının kendi
 * adlarına eşitse "Benim verilerim" sayılır (bant + çip); paylaşılan bağlantıda alıcının adları farklıysa sıradan
 * Satınalmacı çipi görünür, bant çıkmaz. Tur 47-L (KAPI kararı): kendi adlarıyla süzmek kişi izni (`kisi_izni`)
 * İSTEMEZ — ad tanımlıysa kısayol izinsiz kullanıcıda da çizilir (sunucu: filters.kendi_adi_suzgeci_mi). İzin yoksa ve ad
 * tanımsızsa HİÇ çizilmez; Satınalmacı alanını serbest seçme / başka ad yine kişi izniyle (süzgeç çubuğu, Gözüyle).
 */
export const SATINALMACI = 'satinalmaci'
export const TANIMSIZ_METNI = 'Profilinizde satınalmacı adı tanımlı değil — yöneticinize iletin'

function ayniKume(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((x) => b.includes(x))
}

/** Seçim, kullanıcının kendi adlarıyla kurulmuş klasik Satınalmacı süzgeci mi? */
export function benimSecimi(s: AlanSecimi, adlar: readonly string[]): boolean {
  return adlar.length > 0 && s.alan === SATINALMACI && !s.op && !s.bos && ayniKume(s.degerler, adlar)
}

/** Bantta ve çipte kod: "EKAYA" · "EKAYA +1". */
export function adKodu(adlar: readonly string[]): string {
  return adlar.length <= 1 ? (adlar[0] ?? '') : `${adlar[0]} +${adlar.length - 1}`
}

/** Satınalmacı çipini (klasik) verilen adlarla değiştirir — en başa koyar; diğer çipler ve bozuklar kalır. */
function satinalmaciYaz(prev: URLSearchParams, adlar: readonly string[] | null): URLSearchParams {
  const { secimler, bozuk } = readSuzgecler(prev.getAll('f'))
  const kalan = secimler.filter((s) => !(s.alan === SATINALMACI && !s.op))
  const yeni = adlar && adlar.length ? [{ alan: SATINALMACI, degerler: [...adlar], bos: false }, ...kalan] : kalan
  const next = yazSuzgecler(prev, yeni)
  for (const b of bozuk) next.append('f', b)
  return next
}

export function useBenimVerilerim() {
  const me = useCurrentUser()
  const { suzgec } = useFilters()
  const [, setSp] = useSearchParams()
  const kisiIzni = me.kisiIzni === true
  const adlar = me.satinalmaciAdlari ?? []
  const kullanilabilir = adlar.length > 0
  const izin = kisiIzni || kullanilabilir
  const acik = kullanilabilir && suzgec.secimler.some((s) => benimSecimi(s, adlar))
  return {
    /** kısayol çizilir mi: kişi izni VEYA kendi adı tanımlı (Tur 47-L) — ikisi de yoksa hiçbir parça çizilmez */
    izin,
    adlar,
    /** izin var ama ad tanımsız: kısayol ölü değil, nedenini söyler */
    tanimsiz: kisiIzni && adlar.length === 0,
    kullanilabilir,
    acik,
    kod: adKodu(adlar),
    ac: () => setSp((prev) => satinalmaciYaz(prev, adlar)),
    kapat: () =>
      setSp((prev) => {
        const { secimler, bozuk } = readSuzgecler(prev.getAll('f'))
        const next = yazSuzgecler(prev, secimler.filter((s) => !benimSecimi(s, adlar)))
        for (const b of bozuk) next.append('f', b)
        return next
      }),
  }
}

/**
 * "Benim verilerim" açılınca kaç sipariş kalır: firma/yıl + benim çipi + ekrandaki DİĞER çipler (açınca onlar kalır,
 * `satinalmaciYaz`; yalnız klasik Satınalmacı çipi benimkiyle değişir). Tur 90-A: eskiden diğer çipler sayılmıyordu —
 * düğme "734 sipariş" deyip açılınca başka sayı çıkıyordu.
 */
function useBenimSayisi(enabled: boolean): number | null {
  const { firma, yil, suzgec } = useFilters()
  const me = useCurrentUser()
  const f = [
    formatF({ alan: SATINALMACI, degerler: [...(me.satinalmaciAdlari ?? [])], bos: false }),
    ...suzgec.giden.filter((s) => !(s.alan === SATINALMACI && !s.op)).map(formatF),
  ]
  const q = useApiGet('/api/filters/count', { query: { company_id: firma ?? undefined, year: yil ?? undefined, f } }, { enabled })
  const d = q.data as { orders?: unknown } | undefined
  return typeof d?.orders === 'number' ? d.orders : null
}

const sayiYaz = (n: number | null) => (n === null ? '' : ` · ${n.toLocaleString('tr-TR')} sipariş`)

/**
 * Süzgeç şeridi kısayolu (Özet, 1 dokunuş; Tur 48-K: ayrı kapsam satırından şeride taşındı). İzin yoksa hiçbir şey;
 * tanımsızsa nedeni; açıksa HİÇBİR ŞEY (şeritte "Benim verilerim" çipi ve kişi bandı zaten gösteriyor). Telefonda
 * ikon + kısa etiket ("Benim"); tam ad erişilebilir adda.
 */
export function BenimDugmesi() {
  const b = useBenimVerilerim()
  const phone = useMedia(MQ_PHONE)
  const n = useBenimSayisi(b.kullanilabilir && !b.acik)
  if (!b.izin) return null
  if (b.tanimsiz)
    return (
      <span className="dui-fbar__scope" title={TANIMSIZ_METNI} data-testid="benim-tanimsiz">
        {phone ? 'Benim: tanımsız' : 'Benim verilerim tanımsız'}
      </span>
    )
  if (b.acik) return null
  const tam = `Benim verilerim${sayiYaz(n)}`
  return (
    <Button icon="user" variant="ghost" label={tam} title={phone ? tam : undefined} onClick={b.ac}>
      {phone ? 'Benim' : tam}
    </Button>
  )
}

/** Süzgeç panelinin üstü: anahtar (aç/kapat) ya da tanımsız uyarısı. */
export function BenimPanelSatiri() {
  const b = useBenimVerilerim()
  const n = useBenimSayisi(b.kullanilabilir && !b.acik)
  if (!b.izin) return null
  if (b.tanimsiz) return <p className="dui-facet__note">{TANIMSIZ_METNI}.</p>
  return (
    <div className="dui-facet__persona">
      <Button icon="user" role="switch" aria-checked={b.acik} className={b.acik ? 'dui-btn--on' : undefined} onClick={b.acik ? b.kapat : b.ac}>
        Benim verilerim{b.acik ? '' : sayiYaz(n)}
      </Button>
      <span className="dui-facet__code dui-num">{b.kod}</span>
    </div>
  )
}

/** Profil menüsü / telefon profil alt sayfası: satınalmacı adı (salt okunur, kilitli) + anahtar. */
export function BenimAnahtari() {
  const me = useCurrentUser()
  const b = useBenimVerilerim()
  const n = useBenimSayisi(b.kullanilabilir && !b.acik)
  if (!b.izin) return null
  const yoneticiler = (me.yoneticiAdlari ?? []).join(', ')
  return (
    <span className="dui-usermenu__benim" data-testid="benim-anahtari">
      <span className="dui-facet__code">
        <Icon name="lock" size={12} /> Satınalmacı adım: <span className="dui-num">{b.tanimsiz ? 'tanımsız' : b.kod}</span>
      </span>
      {b.tanimsiz ? (
        <span className="dui-facet__note">
          {TANIMSIZ_METNI}.{yoneticiler ? ` Yönetici: ${yoneticiler}` : ''}
        </span>
      ) : (
        <Button icon="user" role="switch" aria-checked={b.acik} className={b.acik ? 'dui-btn--on' : undefined} onClick={b.acik ? b.kapat : b.ac}>
          Benim verilerim{b.acik ? '' : sayiYaz(n)}
        </Button>
      )}
    </span>
  )
}

/**
 * Yönetici "Bir satınalmacının gözüyle" (karar 10): yalnız Satınalmacı çipi ekler; oturum değişmez, bant çıkmaz
 * (bant yalnız "ben" için). Kişi izni yoksa hiç çizilmez.
 */
export function GozuyleSecici() {
  const me = useCurrentUser()
  const { firma, yil, suzgec } = useFilters()
  const [, setSp] = useSearchParams()
  const [acik, setAcik] = useState(false)
  const phone = useMedia(MQ_PHONE)
  const capa = useRef<HTMLSpanElement>(null)
  const [yer, setYer] = useState<{ top: number; left: number; height: number } | null>(null)
  const yonetici = me.role === 'admin' || me.profil?.yonetici === true
  const izin = me.kisiIzni === true
  // Tur 90-A: ad ve sayılar ekrandaki DİĞER çiplerle (sunucu Satınalmacı çipini kendi listesinden düşer, /values kuralı)
  const q = useApiGet(
    '/api/filters/values',
    { query: { field: SATINALMACI, company_id: firma ?? undefined, year: yil ?? undefined, f: suzgec.f.length ? suzgec.f : undefined } },
    { enabled: acik && yonetici && izin },
  )
  // Tur 48-C: panel düğmeye bağlı kalır — açıkken sayfa (ya da içteki kaydırma kabı) kayınca / pencere boyu değişince çapa
  // yeniden ölçülür (sabit konum açılış anında donuyordu, sayfa kayınca panel düğmeden kopuyordu). Yetki koşulu değişmez.
  useLayoutEffect(() => {
    if (!acik || typeof window === 'undefined') return
    const yenile = () => {
      const r = capa.current?.getBoundingClientRect()
      if (!r) return
      const panelW = Math.min(420, window.innerWidth - 32)
      setYer({ top: r.top, left: Math.max(16, Math.min(r.left, window.innerWidth - panelW - 16)), height: r.height })
    }
    window.addEventListener('scroll', yenile, true)
    window.addEventListener('resize', yenile)
    return () => {
      window.removeEventListener('scroll', yenile, true)
      window.removeEventListener('resize', yenile)
    }
  }, [acik])
  if (!yonetici || !izin) return null
  const d = q.data as { values?: { value?: unknown; label?: unknown; count?: unknown }[] } | undefined
  const secenekler = (Array.isArray(d?.values) ? d.values : []).flatMap((v) =>
    typeof v.value === 'string' && typeof v.count === 'number'
      ? [{ key: v.value, label: typeof v.label === 'string' && v.label !== v.value ? `${v.value} · ${v.label}` : v.value, meta: v.count.toLocaleString('tr-TR') }]
      : [],
  )
  const mevcut = suzgec.secimler.find((s) => s.alan === SATINALMACI && !s.op && s.degerler.length === 1)?.degerler[0] ?? ''
  // Tur 48-K: düğme süzgeç şeridinde (`.dui-fbar__items` overflow: hidden) — panel orada kırpılırdı; düğmenin konumuna
  // sabitlenmiş bir çapa ile body'ye çizilir (sağ kenarda taşmasın diye pencere içine kaydırılır)
  const olc = () => {
    const r = capa.current?.getBoundingClientRect()
    if (r && typeof window !== 'undefined') {
      const panelW = Math.min(420, window.innerWidth - 32)
      setYer({ top: r.top, left: Math.max(16, Math.min(r.left, window.innerWidth - panelW - 16)), height: r.height })
    }
  }
  const ac = () => {
    olc()
    setAcik((x) => !x)
  }
  const panel = (
    <FacetSheet open={acik} title="Bir satınalmacının gözüyle" onClose={() => setAcik(false)}>
        <p className="dui-facet__sub">Satınalmacı çipi ekler, oturum değişmez.</p>
        {q.isPending ? (
          <p className="dui-facet__note">Adlar yükleniyor…</p>
        ) : q.isError ? (
          <p role="alert" className="dui-field__error">
            Satınalmacı listesi alınamadı
          </p>
        ) : (
          <FacetChoiceList
            name="Satınalmacı"
            options={secenekler}
            selected={mevcut}
            searchLabel="Satınalmacı ara"
            onPick={(k) => {
              setSp((prev) => satinalmaciYaz(prev, [k]))
              setAcik(false)
            }}
          />
        )}
    </FacetSheet>
  )
  return (
    <span className="dui-facet-anchor" ref={capa}>
      {/* Tur 48-K: süzgeç şeridinde; telefonda ikon + kısa etiket, tam ad erişilebilir adda */}
      <Button
        icon="eye"
        variant="ghost"
        label="Bir satınalmacının gözüyle"
        title={phone ? 'Bir satınalmacının gözüyle' : undefined}
        data-facet-trigger=""
        aria-expanded={acik}
        onClick={ac}
      >
        {phone ? 'Gözüyle' : 'Bir satınalmacının gözüyle'}
      </Button>
      {acik && typeof document !== 'undefined'
        ? createPortal(
            <span
              className="dui-facet-anchor"
              style={{ position: 'fixed', zIndex: 60, top: yer?.top ?? 0, left: yer?.left ?? 0, height: yer?.height ?? 0 }}
            >
              {panel}
            </span>,
            document.body,
          )
        : null}
    </span>
  )
}
