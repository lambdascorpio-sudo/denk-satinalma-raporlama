import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from 'react'
import { useQueries, useQueryClient } from '@tanstack/react-query'
import { useLocation, useSearchParams } from 'react-router'
import { apiGet, apiGetWithBasis } from '../api/client'
import { useApiGetWithBasis } from '../api/query'
import { Button, DrawerDock, DrawerStack, Icon, KOPYALANAMADI, MQ_PHONE, NoticeCard, TabPanel, metniKopyala, useMedia, type DockItem, type DrawerLayerSpec, type IconName } from '../ui'
import { useFilters } from '../shell/filters'
import { parseSupplierDetail } from '../pages/satinalma/veri'
import { CekmeceIci, cekmeceAnahtari, drawerRefToParam, useDrawerStack, type DrawerRef } from './drawerState'
import { KarsilastirAlt, KarsilastirTabs } from './KarsilastirCekmece'
import { DrawerBody, DrawerTabs, TUR_ETIKET, TUR_SIMGE, aktifSekme, kalemLabel, labelFromData } from './DrawerBody'
import { OrderSub } from './SiparisCekmece'
import { KalemSub } from './KalemCekmece'
import { TalepSub } from './TalepCekmece'
import { TesisSub, tesisParametresi } from './TesisCekmecesi'
import { parseIcgoru } from './Icgoru'
import { FirmaSub, firmaLabel, parseFirmalar } from './FirmaCekmece'
import { TeklifKarsilastirmaPopup } from './TeklifKarsilastirma'
import { teklifPopup, useTeklifPopup } from './teklifKarsilastirmaVeri'
import { TEDARIKCI_VURGU, URUN_VURGU, VurguBasligi } from './Icgoru'
import {
  CekmeceKapsami,
  DOCK_EN_COK,
  ayniKapsam,
  sayfaKapsamiOf,
  kapsamMetni,
  kapsamParametresi,
  kapsamli,
  genisletHedefi,
  genisMi,
  kokDuzeni,
  tumDonemParcalari,
  yanYerlesim,
  useCekmeceYoneticisi,
  yonetici,
  type Cip,
  type Kapsam,
} from './cekmeceYoneticisi'

/** Başlık sorgusu: gövdeyle AYNI anahtar ve AYNI kapsam (çekmecenin açıldığı yıl + firma; Tur 22-D). */
function refQuery(ref: DrawerRef, kapsam: Kapsam) {
  if (ref.kind === 'karsilastir') {
    // başlık sabit ("Karşılaştır"); veri gövdede (useKarsilastirma) — burada istek yok
    return { queryKey: ['cekmece-baslik-yok', drawerRefToParam(ref)], queryFn: async () => null, enabled: false }
  }
  // Anahtarlar useApiGet ile AYNI (['api', yol, parametreler]) → gövde ile başlık tek istek paylaşır.
  if (ref.kind === 'siparis') {
    const params = { path: { order_id: ref.id } }
    return { queryKey: ['api', '/api/orders/{order_id}', params], queryFn: ({ signal }: { signal: AbortSignal }) => apiGet('/api/orders/{order_id}', params, signal) }
  }
  if (ref.kind === 'tedarikci') {
    const params = kapsamli({ path: { supplier_id: ref.id } }, kapsam)
    return { queryKey: ['api', '/api/suppliers/{supplier_id}', params], queryFn: ({ signal }: { signal: AbortSignal }) => apiGet('/api/suppliers/{supplier_id}', params, signal) }
  }
  if (ref.kind === 'kalem') {
    // Kalem başlığı KalemTitle'dan gelir; burada içgörü yanıtı (gövdeyle aynı anahtar → tek istek)
    const params = { path: { item_id: ref.id } }
    return { queryKey: ['api', '/api/icgoru/kalem/{item_id}', params], queryFn: ({ signal }: { signal: AbortSignal }) => apiGet('/api/icgoru/kalem/{item_id}', params, signal) }
  }
  if (ref.kind === 'firma') {
    // Özet ile aynı anahtar (useApiGetWithBasis) → firma listesi tek istek
    const params = kapsamParametresi(kapsam)
    return { queryKey: ['api+basis', '/api/analytics/companies', params ?? null], queryFn: ({ signal }: { signal: AbortSignal }) => apiGetWithBasis('/api/analytics/companies', params, signal) }
  }
  if (ref.kind === 'talep') {
    // Tur 36-B: gövdeyle aynı anahtar (useTalep) → tek istek
    const params = { path: { req_id: ref.id } }
    return { queryKey: ['api', '/api/talepler/{req_id}', params], queryFn: ({ signal }: { signal: AbortSignal }) => apiGet('/api/talepler/{req_id}', params, signal) }
  }
  if (ref.kind === 'tesis') {
    // gövdeyle aynı anahtar (useTesis) → tek istek
    const params = tesisParametresi(kapsam)
    return { queryKey: ['api', '/api/analytics/tesisler', params ?? null], queryFn: ({ signal }: { signal: AbortSignal }) => apiGet('/api/analytics/tesisler', params, signal) }
  }
  const params = kapsamli({ path: { product_id: ref.id } }, kapsam)
  return { queryKey: ['api', '/api/analytics/product/{product_id}', params], queryFn: ({ signal }: { signal: AbortSignal }) => apiGet('/api/analytics/product/{product_id}', params, signal) }
}

const IKON: Record<DrawerRef['kind'], IconName> = {
  siparis: 'clipboard-list',
  tedarikci: 'building',
  urun: 'tag',
  kalem: 'layers',
  firma: 'building',
  karsilastir: 'columns-3',
  talep: 'file-text',
  tesis: 'building',
}

/** Çekmecenin kimlik parametresi: "Sayfaya uy" sonrası yalnız BU çekmecenin sorguları yenilenir. */
const KIMLIK_PARAM: Record<Exclude<DrawerRef['kind'], 'karsilastir'>, string> = {
  siparis: 'order_id',
  tedarikci: 'supplier_id',
  urun: 'product_id',
  kalem: 'item_id',
  firma: 'company_id',
  talep: 'req_id',
  tesis: 'tesis_id',
}
function cekmeceSorgusu(key: readonly unknown[], ref: DrawerRef): boolean {
  if (ref.kind === 'karsilastir') return typeof key[1] === 'string' && key[1].startsWith('/api/karsilastir')
  const p = (key[2] as { path?: Record<string, unknown> } | null | undefined)?.path
  return !!p && p[KIMLIK_PARAM[ref.kind]] === ref.id
}

function pencereAbone(cb: () => void) {
  window.addEventListener('resize', cb)
  return () => window.removeEventListener('resize', cb)
}
const pencereGenisligi = () => window.innerWidth

/**
 * Çekmece çalışma yüzeyi (Tur 22-B, mesaj18 §B). Açık çekmeceler URL'de (?cekmece=tur:id[:sekme], eskiden yeniye);
 * kapsam · zincir · dock · odak · ORTAK genişlik (Tur 37-E) çekmece yöneticisinde (tek durum merkezi).
 * Tur 37-P: en çok İKİ çekmece — KÖK (sayfadan açılan ya da sayfa çekmecesi; hep sağda, yerinde) + İKİNCİ YUVA (içten
 * açılanlar üst üste; "<" yuvanın kendi geçmişinde geri). Yan yana eşit (yanYerlesim, 37-N); tek yuva sığarsa ikinci yuva
 * görünür, kök dock çipine iner, çipten köke dönülür. Her yan yana katman sol kenarından sürüklenir ve Genişlet / Daralt
 * taşır (Tur 26-A). Telefonda tek çekmece tam ekran + geri oku.
 */
export function DrawerHost() {
  const { stack, open, closeTop, ciptenAc, setTab, kokuKapat, ikinciyiKapat, closeMany } = useDrawerStack()
  const y = useCekmeceYoneticisi()
  // Mesaj 20: sipariş teklif karşılaştırması pop-up'ı (çekmecelerin üstünde; küçültülünce dock'ta çip)
  const tk = useTeklifPopup()
  // Şifresiz bağlantıda pano yoksa ve geri dönüş de olmadıysa: o çekmecede kısa uyarı (birkaç saniye)
  const [kopyaOlmadi, setKopyaOlmadi] = useState<string | null>(null)
  useEffect(() => {
    if (kopyaOlmadi === null) return
    const t = setTimeout(() => setKopyaOlmadi(null), 4000)
    return () => clearTimeout(t)
  }, [kopyaOlmadi])
  const copyLink = (anahtar: string) => void metniKopyala(window.location.href).then((ok) => setKopyaOlmadi(ok ? null : anahtar))
  const { firma, yil } = useFilters()
  const [sp] = useSearchParams()
  const { key: konum, pathname } = useLocation()
  // Tur 40 R2: türe göre sayfa kapsamı — Ürünler'de aralık seçiliyken ürün çekmecesi aralığı taşır (yıl yerine)
  const sayfaKapsamiOfTur = (kind: DrawerRef['kind']): Kapsam => sayfaKapsamiOf(kind, pathname, sp, yil, firma)
  const pencere = useSyncExternalStore(pencereAbone, pencereGenisligi, () => 1440)
  const phone = useMedia(MQ_PHONE)
  const qc = useQueryClient()
  const firmalarQ = useApiGetWithBasis('/api/analytics/companies')
  const firmaListesi = firmalarQ.data ? parseFirmalar(firmalarQ.data.data) : []
  const firmaAdi = (id: number) => firmaLabel(firmaListesi.find((f) => f.id === id) ?? null)

  // derin bağlantıyla gelen (kaydı olmayan) çekmece: o anki sayfa kapsamı (kayıt aşağıdaki etkide yazılır)
  const kapsamOf = (k: string): Kapsam => y.meta[k]?.kapsam ?? sayfaKapsamiOfTur(stack.find((r) => cekmeceAnahtari(r) === k)?.kind ?? 'siparis')

  const refQs = useQueries({ queries: stack.map((ref) => refQuery(ref, kapsamOf(cekmeceAnahtari(ref)))) })
  // Kalem katmanı: başlık ve kırıntı ürün adıdır; ürün adı kalemin siparişinden gelir (sipariş kimliği içgörü dayanağında).
  // Anahtar sipariş çekmecesiyle aynı → aynı sipariş zaten açıksa yeni istek yok.
  const kalemOrder = stack.map((ref, i) => (ref.kind === 'kalem' && refQs[i]?.data !== undefined ? parseIcgoru(refQs[i]?.data).orderId : null))
  const orderQs = useQueries({
    queries: kalemOrder.map((oid) => {
      const params = { path: { order_id: oid ?? 0 } }
      return {
        queryKey: ['api', '/api/orders/{order_id}', params],
        queryFn: ({ signal }: { signal: AbortSignal }) => apiGet('/api/orders/{order_id}', params, signal),
        enabled: oid !== null,
      }
    }),
  })
  const labels = stack.map((ref, i) => (ref.kind === 'kalem' ? kalemLabel(ref, orderQs[i]?.data) : labelFromData(ref, refQs[i]?.data)))
  const anahtarlar = stack.map(cekmeceAnahtari)
  const zincirOf = (k: string) => y.meta[k]?.zincir ?? null

  // Tur 37-P: KÖK + İKİNCİ YUVA. Sayfaya ait çekmece (Tur 23-B, ör. teklif grubu) sayfadan açıldığı için KÖKtür.
  // `sira` görünür adaylar (kök önce): host indeksi, −1 = sayfa çekmecesi. Geçmiş girişler çizilmez, dock'a da inmez.
  const sayfa = y.sayfa
  const duzen = kokDuzeni(anahtarlar.map((k) => y.meta[k]), sayfa?.sira ?? null, sayfa?.konum)
  const sayfaKok = duzen.kok === -1
  const sira: number[] = [duzen.kok, duzen.ikinci].filter((x): x is number => x !== null)
  // Tur 37-E/N: iki yuva tek ORTAK genişlikte, yan yana eşit; tek yuva sığarsa varsayılan ikinci yuva görünür (kök dock'ta),
  // kök çipine basılınca kök öne gelir (adres değişmez).
  const yer0 = yanYerlesim(pencere, sira.length, y.genislik, phone)
  const yer = sira.length === 2 && yer0.gorunen.length === 1 && y.kokOnde ? { ...yer0, gorunen: [0], gizli: [1] } : yer0
  const gizli = yer.gizli.map((j) => sira[j]!).filter((i) => i >= 0)
  const sayfaGizli = !!sayfa && yer.gizli.some((j) => sira[j] === -1)
  const etiketOf = (j: number) => (sira[j] === -1 ? (sayfa?.govde.etiket ?? '') : (labels[sira[j]!] ?? ''))
  const gizliCipler: Cip[] = gizli.map((i) => ({ anahtar: anahtarlar[i]!, ref: stack[i]!, etiket: labels[i] ?? '', kapsam: kapsamOf(anahtarlar[i]!), zincir: zincirOf(anahtarlar[i]!) }))

  const anahtarKey = anahtarlar.join('|')
  const labelKey = labels.join('|')
  const gizliKey = gizliCipler.map((c) => `${c.anahtar}=${c.etiket}`).join('|')
  useEffect(() => {
    yonetici.eksikleriKaydet(anahtarlar, (k) => sayfaKapsamiOfTur(stack[anahtarlar.indexOf(k)]?.kind ?? 'siparis'), konum)
    yonetici.etiketBildir(Object.fromEntries(anahtarlar.map((k, i) => [k, labels[i] ?? ''])))
    yonetici.tasmaBildir(gizliCipler, anahtarlar)
    // anahtar/etiket/gizli listesi değişince (dizi kimliği her çizimde yeni)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [anahtarKey, labelKey, gizliKey])

  // Tur 37-P: sayfa çekmecesinin ilk çizildiği adres girişi (adresle gelen çekmece onunla aynı girişteyse ikinci yuva)
  const sayfaAnahtari = sayfa?.govde.anahtar ?? null
  useEffect(() => {
    if (sayfaAnahtari !== null) yonetici.sayfaKonumu(konum)
  }, [sayfaAnahtari, konum])
  // Tur 37-P: sayfa çekmecesi (kök) açıldı → ondan ÖNCE açılmış adres yığını bayattır, kapanır (adres replace)
  const bayatKey = duzen.bayat.map((i) => anahtarlar[i]!).join('|')
  useEffect(() => {
    if (bayatKey) closeMany(bayatKey.split('|'))
  }, [bayatKey, closeMany])
  // Tur 37-P: sayfadan daha yeni bir kök açıldı → sayfa çekmecesi kapanır (en çok bir kök)
  const sayfaBayat = duzen.sayfaBayat && !!sayfa
  useEffect(() => {
    if (sayfaBayat) yonetici.durum().sayfa?.govde.onClose()
  }, [sayfaBayat, sayfaAnahtari])
  // Tur 37-P: KÖK olan sayfa çekmecesi kapandı → onun ikinci yuvası da kapanır. Sayfa çekmecesi kendi parametresini
  // kaldırır; yuva bir sonraki çizimde kapanır (aynı anda iki adres yazımı birbirini ezer). Yalnız kapanmadan ÖNCE onun
  // çocuğu olan girişler kapanır: aynı adımda yeni kök açan sayfa (ör. bulgu kanıtı → kayıt çekmecesi) korunur; daha
  // yeni kök yüzünden kapanan sayfa çekmecesi zaten kök değildi (sayfaBayat).
  const sayfayiKapat = () => sayfa?.govde.onClose()
  const sayfaCocuklari = useRef<string[]>([])
  // çocuk = sayfa çekmecesinden SONRA açılan ya da onunla aynı adres girişinde gelen giriş (kaydı henüz olmayan, aynı adımda
  // açılmış kök sayılmaz)
  const cocukKey = sayfaKok && sayfa
    ? anahtarlar
        .filter((k) => {
          const m = y.meta[k]
          return (m?.sira !== undefined && m.sira > sayfa.sira) || (m?.konum !== undefined && m.konum === sayfa.konum)
        })
        .join('|')
    : ''
  const sayfaVar = !!sayfa
  useEffect(() => {
    const onceki = sayfaCocuklari.current
    sayfaCocuklari.current = cocukKey ? cocukKey.split('|') : []
    if (sayfaVar) return
    const kapat = onceki.filter((k) => anahtarKey.split('|').includes(k))
    if (kapat.length > 0) closeMany(kapat)
  }, [sayfaVar, cocukKey, anahtarKey, closeMany])

  // Tur 37-P2 (KAPI ekran incelemesi: "kullanıcı nerede olduğunu kaybediyor"): kök yalnız KENDİNİ gösterir; ikinci yuvanın
  // kırıntısı kök adı (tıklanır: ikinci yuva kapanır, kök kalır) › yuvanın geçmişi › kendisi — tek satır, tekrar yok.
  const kokKirintisi = (etiket: string): ReactNode => (
    <button type="button" className="dui-link" onClick={() => ikinciyiKapat(sayfaKok)} title="İkinci çekmeceyi kapat, köke dön">
      {etiket}
    </button>
  )
  const ikinciIzi = (i: number): ReactNode[] => [kokKirintisi(etiketOf(0)), ...duzen.gecmis.map((g) => labels[g] ?? ''), labels[i] ?? '']
  const renk = (z: number | null) => (z === null ? undefined : y.zincirler[z])

  // Dock: URL'de olup sığmayanlar (eskiden yeniye) + URL'den düşmüş kalıcı çipler; toplam ≤6.
  const tkCip = tk?.kucuk ? 1 : 0
  const kalici = y.cipler.filter((c) => !anahtarlar.includes(c.anahtar)).slice(-Math.max(0, DOCK_EN_COK - gizliCipler.length - (sayfaGizli ? 1 : 0) - tkCip))
  const farkliNot = (k: Kapsam, kind: DrawerRef['kind']) => (ayniKapsam(k, sayfaKapsamiOfTur(kind)) ? undefined : kapsamMetni(k, firmaAdi))
  const dockItems: DockItem[] = [
    ...kalici.map((c) => ({
      key: `k-${c.anahtar}`,
      icon: IKON[c.ref.kind],
      label: c.etiket,
      note: farkliNot(c.kapsam, c.ref.kind),
      chain: renk(c.zincir),
      onOpen: () => ciptenAc(c.anahtar),
      onClose: () => yonetici.unut(c.anahtar),
    })),
    // Tur 37-P: dar pencerede gizli yuva (kök ya da ikinci): çip o yuvayı öne alır, adres değişmez
    ...gizli.map((i) => ({
      key: `g-${anahtarlar[i]}`,
      icon: IKON[stack[i]!.kind],
      label: labels[i] ?? '',
      note: farkliNot(kapsamOf(anahtarlar[i]!), stack[i]!.kind),
      chain: renk(zincirOf(anahtarlar[i]!)),
      onOpen: () => yonetici.kokOndeAyarla(i === duzen.kok),
      onClose: () => (i === duzen.kok ? kokuKapat() : ikinciyiKapat(sayfaKok)),
    })),
    ...(sayfa && sayfaGizli
      ? [{ key: `s-${sayfa.govde.anahtar}`, icon: 'columns-3' as IconName, label: sayfa.govde.etiket, onOpen: () => yonetici.kokOndeAyarla(true), onClose: sayfayiKapat }]
      : []),
    ...(tk?.kucuk ? [{ key: `tk-${tk.orderId}`, icon: 'columns-3' as IconName, label: tk.etiket, onOpen: () => teklifPopup.geriAc(), onClose: () => teklifPopup.kapat() }] : []),
  ].slice(-DOCK_EN_COK)

  // Esc: ikinci yuva varsa onun geçmişinde bir geri (son giriş kapanır); yalnız sayfa çekmecesi (kök) varsa onu kapatır.
  const enYeniSayfa = duzen.ikinci === null && sayfaKok
  const enYeniyiKapat = () => (enYeniSayfa && sayfa ? sayfayiKapat() : closeTop())

  // Tur 22-D: odak SAYFADAYKEN de Esc en yeni (en soldaki) çekmeceyi kapatır (a11y). Odak çekmecedeyken Drawer kendi
  // dinleyicisiyle kapatır (preventDefault). Pencere düzeyinde ve kabarcık evresinde dinlenir: sayfadaki açık menü/
  // açılır pencere/diyalog Esc'i önce alır (defaultPrevented) — onların Esc'i çalınmaz.
  const kapatRef = useRef(enYeniyiKapat)
  useEffect(() => {
    kapatRef.current = enYeniyiKapat
  })
  const escSayfada = sira.length > 0 && !y.odak
  useEffect(() => {
    if (!escSayfada) return
    function onKey(e: KeyboardEvent) {
      if (e.key !== 'Escape' || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return
      e.preventDefault()
      kapatRef.current()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [escSayfada])

  function sayfayaUy(ref: DrawerRef, k: string) {
    yonetici.kapsamUydur(k, sayfaKapsamiOfTur(ref.kind))
    void qc.invalidateQueries({ predicate: (q) => cekmeceSorgusu(q.queryKey, ref) })
  }

  const yan = yer.kip === 'yan'
  // genişlikler yanYerlesim'den: her katmanın gerçek px'i toplanır, toplam pencereyi aşmaz (örtme yok; Tur 37-N ikilisinde
  // sayfa payı 480'in altına inebilir, iki çekmece hep eşit)
  /**
   * Tur 37-E: sürükleme ve "Genişlet / Daralt" ORTAK genişliği değiştirir — açık tüm çekmeceler aynı değere geçer.
   * Ekrandaki genişlik dar pencerede alana kırpılmış olabilir → sürükleme FARK olarak uygulanır (ortak + (yeni px −
   * ekrandaki px)); kırpma ortak değeri kalıcı olarak küçültmez.
   */
  const boyut = (j: number): Pick<DrawerLayerSpec, 'onResize' | 'actions'> & { genisAc: ReactNode } => {
    if (!yan) return { genisAc: null }
    const ortak = y.genislik
    const ekranda = yer.genislik[j] ?? ortak
    const genis = genisMi(ortak)
    return {
      onResize: (px) => yonetici.genislikAyarla(ortak + (px - ekranda)),
      genisAc: (
        // Tur 37-P2: yazılı düğme — "<" simgesi geri oku sanılıyordu (çekmecede tek geri denetimi: geçmiş geri oku)
        <Button label={genis ? 'Daralt' : 'Genişlet'} aria-pressed={genis} onClick={() => yonetici.genislikAyarla(genisletHedefi(ortak))}>
          {genis ? 'Daralt' : 'Genişlet'}
        </Button>
      ),
    }
  }
  const layers = yer.gorunen.map((j, p): DrawerLayerSpec => {
    const w = yan ? yer.genislik[j] : undefined
    // Tur 37-P: ikinci yuvanın "<" düğmesi kendi geçmişinde bir geri (geçmiş yoksa köke: yuva kapanır); kökte geri yok
    const ikinciMi = j === 1
    const backLabel = ikinciMi ? (duzen.gecmis.length > 0 ? (labels[duzen.gecmis.at(-1)!] ?? '') : etiketOf(0)) : undefined
    // masaüstünde yan yana: geri oku yalnız yuvanın geçmişi varken (geçmiş yoksa kapat düğmesi yeter); tek yuvada her zaman
    const onBack = ikinciMi && (duzen.gecmis.length > 0 || !yan) ? closeTop : undefined
    const kapat = ikinciMi ? () => ikinciyiKapat(sayfaKok) : sira[j] === -1 ? sayfayiKapat : kokuKapat
    const { genisAc, onResize } = boyut(j)
    if (sira[j] === -1 && sayfa) {
      const g = sayfa.govde
      return { key: `sayfa-${g.anahtar}`, title: g.title, crumb: g.etiket, trail: g.trail ?? [g.etiket], sub: g.sub, tabs: g.tabs, content: g.content, width: w, onClose: kapat, backLabel, onBack, onResize, actions: genisAc ?? undefined }
    }
    const i = sira[j]!
    const ref = stack[i]!
    const k = anahtarlar[i]!
    const tab = aktifSekme(ref)
    const idBase = ref.kind === 'karsilastir' ? `cekmece-karsilastir-${ref.hedef}` : `cekmece-${ref.kind}-${ref.id}`
    const onOpen = (r: DrawerRef) => open(r, { stack: true, ebeveyn: ref })
    const kapsam = kapsamOf(k)
    const z = zincirOf(k)
    const oncekiI = p > 0 ? sira[yer.gorunen[p - 1]!]! : -1
    const onceki = oncekiI >= 0 ? anahtarlar[oncekiI] : undefined
    const tedarikciFirmalari =
      ref.kind === 'tedarikci' && refQs[i]?.data !== undefined
        ? (parseSupplierDetail(refQs[i]?.data)?.companies.map((c) => c.name).filter((x): x is string => !!x) ?? [])
        : []
    const sayfaninki = sayfaKapsamiOfTur(ref.kind)
    const farkli = !ayniKapsam(kapsam, sayfaninki)
    // Tur 22-D: kapsamın uygulanmadığı parçalar çipte açıkça "Tüm dönem" (etiket ile sayı çelişmez)
    const tumDonem = tumDonemParcalari(ref.kind, kapsam)
    return {
      key: `${k}`,
      title: labels[i],
      // Tur 36-A (Mesaj 25 bölge 1): tür etiketi + simge, adın üstünde
      kind: (
        <>
          <Icon name={TUR_SIMGE[ref.kind]} size={14} />
          {TUR_ETIKET[ref.kind]}
        </>
      ),
      crumb: labels[i] ?? '',
      trail: ikinciMi ? ikinciIzi(i) : [labels[i] ?? ''],
      chain: renk(z),
      linkRight: z !== null && onceki !== undefined && zincirOf(onceki) === z,
      width: w,
      onResize,
      onClose: kapat,
      backLabel,
      onBack,
      scope: (
        <span data-testid="cekmece-kapsam">
          <span className="dui-num">{kapsamMetni(kapsam, firmaAdi)}</span>
          {tumDonem.length > 0 && <span data-testid="cekmece-kapsam-tum-donem"> · Tüm dönem: {tumDonem.join(', ')}</span>}
          {tedarikciFirmalari.length > 0 && <span className="dui-drawer__scope-firmalar"> · Firmalar: {tedarikciFirmalari.join(', ')}</span>}
        </span>
      ),
      notice: farkli || kopyaOlmadi === `${k}` ? (
        <>
          {farkli && (
            <div className="dui-drawer__farkli" data-testid="cekmece-kapsam-farkli" role="status">
              <span>
                Bu çekmece <span className="dui-num">{kapsamMetni(kapsam, firmaAdi)}</span> kapsamında açıldı ·{' '}
                <span className="dui-num">Sayfa: {kapsamMetni(sayfaninki, firmaAdi)}</span>
              </span>
              <Button onClick={() => sayfayaUy(ref, k)}>Sayfaya uy</Button>
            </div>
          )}
          {kopyaOlmadi === `${k}` && <NoticeCard kind="hata" title={KOPYALANAMADI} />}
        </>
      ) : undefined,
      sub: (
        <CekmeceKapsami.Provider value={kapsam}>
          {ref.kind === 'siparis' ? (
          <OrderSub id={ref.id} onOpen={onOpen} />
        ) : ref.kind === 'kalem' ? (
          <KalemSub id={ref.id} onOpen={onOpen} />
        ) : ref.kind === 'firma' ? (
          <FirmaSub id={ref.id} />
        ) : ref.kind === 'urun' ? (
          <VurguBasligi tur="urun" id={ref.id} tanimlar={URUN_VURGU} />
        ) : ref.kind === 'karsilastir' ? (
          <KarsilastirAlt drawerRef={ref} />
        ) : ref.kind === 'tedarikci' ? (
          <VurguBasligi tur="tedarikci" id={ref.id} tanimlar={TEDARIKCI_VURGU} />
        ) : ref.kind === 'talep' ? (
          <TalepSub id={ref.id} onOpen={onOpen} />
        ) : ref.kind === 'tesis' ? (
          <TesisSub id={ref.id} onOpen={onOpen} />
        ) : undefined}
        </CekmeceKapsami.Provider>
      ),
      tabs: (
        <CekmeceKapsami.Provider value={kapsam}>
          {ref.kind === 'karsilastir' ? <KarsilastirTabs drawerRef={ref} onChange={(t) => setTab(i, t)} /> : <DrawerTabs drawerRef={ref} onChange={(t) => setTab(i, t)} />}
        </CekmeceKapsami.Provider>
      ),
      actions: (
        <>
          {genisAc}
          <Button icon="link" label="Bağlantıyı kopyala" onClick={() => copyLink(`${k}`)} />
        </>
      ),
      content: (
        <CekmeceKapsami.Provider value={kapsam}>
          <TabPanel idBase={idBase} tabKey={tab}>
            <DrawerBody drawerRef={ref} onOpen={onOpen} onTab={(t) => setTab(i, t)} />
          </TabPanel>
        </CekmeceKapsami.Provider>
      ),
    }
  })

  // Tur 37-P: katmanların ve teklif pop-up'ının içinden yapılan HER açılış ikinci yuvaya gider (CekmeceIci)
  return (
    <CekmeceIci.Provider value={true}>
      <DrawerStack
        mode={yer.kip}
        focus={y.odak}
        onCloseTop={enYeniyiKapat}
        onPageFocus={() => yonetici.odakAyarla(false)}
        onDrawerFocus={() => yonetici.odakAyarla(true)}
        layers={layers}
      />
      <DrawerDock items={dockItems} />
      {tk && !tk.kucuk && (
        <TeklifKarsilastirmaPopup
          key={tk.orderId}
          orderId={tk.orderId}
          donus={teklifPopup.donus()}
          onKucult={() => teklifPopup.kucult()}
          onKapat={() => teklifPopup.kapat()}
          onTedarikci={(id) => {
            // tedarikçi başlığı: pop-up çipe iner, tedarikçi çekmecesi açılır (Mesaj 20)
            teklifPopup.kucult()
            open({ kind: 'tedarikci', id }, { stack: true, cocuk: true })
          }}
        />
      )}
    </CekmeceIci.Provider>
  )
}
