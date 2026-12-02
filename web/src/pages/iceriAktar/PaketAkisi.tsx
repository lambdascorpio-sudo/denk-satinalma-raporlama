/**
 * Tur 19C — toplu içe aktarma paketi ekranı (Mesaj 15: m15-paket-1440 · haller · sonuc · 820 · 390 + KAPI cevapları).
 * Sayfa = kaynak; dosya başlığı yalnız gruplar (Değiştir · Dosyayı kaldır), kartta Kaldır. Sıra salt okunur (sunucu uygular).
 * "Paketi uygula" onay bekleyen kaynak varken KAPALI, alt çubuk nedenini sayar. Hiçbir şey "Paketi uygula" demeden yazılmaz.
 * KAPI 1: "Uygulananı geri al" kısayolu yalnız TEK kaynak uygulandıysa. KAPI 2: "Tümünü yaz" kaynağı varsa Paketi uygula'da
 * TEK onay penceresi (kaynak başına silinecek + firmalar; sayılar kuru çalıştırmadan, sunucudan).
 * Eşleme düzeltme tek dosya akışının eşleme panosuyla (EslemePanosu — `pano` ile gelir, kopya değil); dosya yeniden yüklenmez.
 * Geri al kaynak başına; mevcut Ayarlar › Veri yönetimi geri alma akışından geçer (deneme sayımı → yedek → onay).
 * DB'den gelen metin (dosya/sayfa adı, neden) React metni olarak girer — HTML olarak değil.
 */
import { ayarYolu } from '../ayarlar/yonlendirme'
import { useReplaceKilidi } from '../../auth/yetki'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { ApiError, apiGet } from '../../api/client'
import { errorText } from '../../components/ErrorBox'
import {
  Bilgi,
  Button,
  Card,
  Checkbox,
  CoverageMeter,
  Dialog,
  DialogPoint,
  DropZone,
  Icon,
  LinkButton,
  MQ_PHONE,
  EmptyState,
  NoticeCard,
  Num,
  PhonePage,
  TouchRow,
  Segmented,
  Select,
  Skeleton,
  StatusBadge,
  fmtInt,
  useMedia,
  type SegmentOption,
  ChoiceGrid,
  MiniTable,
} from '../../ui'
import { SecHead } from '../yonetim/durum'
import { SendError, fmtBytes, useInvalidateData, useSend } from '../yonetim/istek'
import { KapiKarti } from './AkilliParcalar'
import { saglamaOzeti } from './EslemeSihirbazi'
import { parseSihirbaz } from './sihirbaz'
import type { PanoRender } from './YuklemeGecmisi'
import { paketOrnekleri } from './izgaraKurallari'
import { invertMapping, parsePreview, toMapping, type Onizleme, type VeriTuru } from './veri'
import {
  BOS_KARAR,
  MUKERRER_SECIMLERI,
  VARSAYILAN_MUKERRER,
  PAKET_TURLER,
  SAGLAMA_ESIK,
  SIRA_NOTU,
  kaynakAdi,
  kaynakHali,
  kaynakKalemKaybi,
  parsePaket,
  ilerlemeOzeti,
  parsePaketIlerleme,
  parsePaketSonuc,
  retOku,
  silinenMetni,
  sonucBirlestir,
  turEslemesi,
  turGruplari,
  turKisa,
  turUyeKarari,
  turUyelik,
  uygulaDurumu,
  uygulaGovdesi,
  type Karar,
  type KaynakHali,
  type KalemKaybi,
  type Mukerrer,
  type MukerrerSecim,
  type Paket,
  type PaketIlerleme,
  type PaketKaynak,
  type PaketSonuc,
  type PaketTur,
  type Ret,
  type SaglamaDosya,
  type SonucKaynak,
  type TurDosya,
  type TurKarar,
} from './paket'

/** Eşleme panosu (tek dosya akışınınkiyle aynı biçim; IceriAktarPage'den gelir). */
type PanoDurum = {
  onay: Record<number, string>
  oneri: Record<number, string>
  /** Tur 35C: eşlenmemiş sütunlar toplu "Yok say" */
  yokSay?: boolean
}

export const PAKET_SONUC_ANAHTARI = 'denk.paket.sonuc'
const ACCEPT = '.xlsx,.xls,.csv'
const MODLAR = [
  { value: 'merge', label: 'Ekle ve güncelle' },
  { value: 'replace', label: 'Tümünü yaz' },
]
type Gorunum = 'onizleme' | 'esleme' | 'uygulaniyor' | 'sonuc' | 'sure'

const KAYIT_OMRU_MS = 60 * 60 * 1000
function sonucKaydet(s: PaketSonuc) {
  try {
    sessionStorage.setItem(PAKET_SONUC_ANAHTARI, JSON.stringify({ zaman: Date.now(), sonuc: s }))
  } catch {
    /* özel kip: kayıt yok, sonuç ekranda */
  }
}
/** Kayıtlı sonuç (Geri al için Ayarlar'a gidip dönünce sonuç yeniden açılır; oturum içi, 1 saat). */
export function kayitliSonuc(): PaketSonuc | null {
  try {
    const s = sessionStorage.getItem(PAKET_SONUC_ANAHTARI)
    const o = s ? (JSON.parse(s) as { zaman?: unknown; sonuc?: PaketSonuc }) : null
    if (!o || typeof o.zaman !== 'number' || Date.now() - o.zaman > KAYIT_OMRU_MS) return null
    const r = o.sonuc
    return r && typeof r === 'object' && Array.isArray(r.kaynaklar) && typeof r.durum === 'string' ? r : null
  } catch {
    return null
  }
}

export function PaketAkisi({
  types,
  dosyalar,
  pano,
  kayitli,
  onKapat,
}: {
  types: VeriTuru[]
  /** ilk seçilen dosyalar (paket bunlarla kurulur); boş + `kayitli` = yalnız kayıtlı sonuç */
  dosyalar: File[]
  pano: PanoRender
  kayitli?: PaketSonuc | null
  /** paket bitti / temizlendi → tek dosya sihirbazının boş Kaynak adımı */
  onKapat: () => void
}) {
  const send = useSend()
  const invalidate = useInvalidateData()
  const navigate = useNavigate()
  const telefon = useMedia(MQ_PHONE)
  const [paket, setPaket] = useState<Paket | null>(null)
  const paketRef = useRef<string | null>(null)
  const dosyaIdRef = useRef<Set<string>>(new Set())
  const [suren, setSuren] = useState<File[]>([])
  const [boyut, setBoyut] = useState<Record<string, number>>({})
  const [kararlar, setKararlar] = useState<Record<string, Karar>>({})
  const [oniz, setOniz] = useState<Record<string, Onizleme>>({})
  const [gorunum, setGorunum] = useState<Gorunum>(kayitli ? 'sonuc' : 'onizleme')
  const [esleme, setEsleme] = useState<{
    kaynak: string
    pano: PanoDurum
    /** Tur 21-B: türün TEK eşlemesi (temsilci kaynağın önizlemesiyle; dönen eşleme türün tüm dosyalarına) */
    tur?: string
  } | null>(null)
  /** Tur 21-B: tür kararları (eşleme, yazma biçimi, gerekçe, mükerrer seçimi) — türün uyumlu tüm kaynaklarına yayılır */
  const [turKararlar, setTurKararlar] = useState<Record<string, TurKarar>>({})
  /** Tur 21-B: sütunları farklı olup "Ayrı eşle" denen kaynaklar (bugünkü kartla, kendi eşlemesiyle) */
  const [ayri, setAyri] = useState<Set<string>>(new Set())
  /** Tur 21-B: uygula 409 (aynı paket yazılıyor / yazıldı) — sakin bilgi, "yazılmış olabilir" alarmı değil */
  const [cakisma, setCakisma] = useState<string | null>(null)
  /** uygulama sürerken geçen saniye */
  const [gecen, setGecen] = useState(0)
  /** Tur 35C: uygulama sürerken sunucudan okunan ilerleme (okunamazsa null: yalnız süre sayılır) */
  const [ilerleme, setIlerleme] = useState<PaketIlerleme | null>(null)
  const [ret, setRet] = useState<Ret | null>(null)
  const [kuru, setKuru] = useState<PaketSonuc | null>(null)
  const [sonuc, setSonuc] = useState<PaketSonuc | null>(kayitli ?? null)
  const [uygulanan, setUygulanan] = useState<Set<string>>(new Set())
  const [calisan, setCalisan] = useState<string[]>([])
  const [hata, setHata] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [replaceOnay, setReplaceOnay] = useState<{
    kuru: PaketSonuc
    yalniz?: string[]
  } | null>(null)
  const [turSayfasi, setTurSayfasi] = useState<string | null>(null)
  const [secilenAdlar, setSecilenAdlar] = useState<string[]>(dosyalar.map((f) => f.name))
  /** 19E B4: uygula isteğinin yanıtı belirsiz (ağ hatası / 5xx / okunamayan yanıt) — paket yazılmış olabilir */
  const [belirsiz, setBelirsiz] = useState<{ onay: boolean } | null>(null)
  /** Tur 20-D: kayıtlı sonuçta yüklemesinden panoda satır kalmamış (Ayarlar'da geri alınmış) kaynaklar — "Geri al" yok */
  const [geriAlinan, setGeriAlinan] = useState<Set<string>>(new Set())
  /** Tur 20-D: süre dolduğunda önceden UYGULANMIŞ kaynaklar (yarım paket) — "hiçbir şey yazılmadı" denmez */
  const [sureOncesi, setSureOncesi] = useState<SonucKaynak[]>([])
  const girdi = useRef<HTMLInputElement>(null)
  const degistir = useRef<string | null>(null)
  const basladi = useRef(false)
  /** 19E B1: paket nesli — paket düşünce artar; uçuştaki yanıt eski nesle aitse durum yazmaz (yeni paket aynı `d1-s1`'i alır) */
  const nesil = useRef(0)

  function paketYaz(p: Paket | null) {
    paketRef.current = p?.paket ?? null
    dosyaIdRef.current = new Set(p?.dosyalar.map((d) => d.dosyaId) ?? [])
    setPaket(p)
  }

  /** Paket düştü (süre doldu / temizlendi): kaynak kimliğine bağlı HER durum sıfırlanır — yeni paketin kimlikleri yine
   *  `d1-s1`… olur; eski tür/eşleme/tümünü yaz kararı, önizleme önbelleği ya da "uygulandı" işareti ona geçmemeli. */
  function paketiDusur() {
    nesil.current += 1
    paketYaz(null)
    setKararlar({})
    setOniz({})
    setBoyut({})
    setRet(null)
    setKuru(null)
    setUygulanan(new Set())
    setSonuc(null)
    setEsleme(null)
    setReplaceOnay(null)
    setTurSayfasi(null)
    setCalisan([])
    setTurKararlar({})
    setAyri(new Set())
    setCakisma(null)
    // `belirsiz` KALIR: yazılmış olabilecek paket, paket düşse de yükleme geçmişinde durur
  }

  function sureDoldu(e: unknown): boolean {
    if (e instanceof SendError && e.status === 410) {
      setSureOncesi((sonuc?.kaynaklar ?? []).filter((k) => k.durum === 'uygulandi'))
      paketiDusur()
      setGorunum('sure')
      return true
    }
    return false
  }

  /** Dosyalar teker teker eklenir: her yanıt paketin tamamını döndürür → kaynak başına ilerleme (iskelet kartlar). */
  async function dosyaEkle(fs: File[], yerine?: string) {
    setHata(null)
    setSuren((s) => [...s, ...fs])
    setSecilenAdlar((a) => [...a.filter((x) => !fs.some((f) => f.name === x)), ...fs.map((f) => f.name)])
    try {
      if (yerine && paketRef.current) {
        paketYaz(
          parsePaket(
            await send('DELETE', '/api/import/paket/{paket}/dosya/{dosya_id}', {
              path: { paket: paketRef.current, dosya_id: yerine },
            }),
          ),
        )
      }
      for (const f of fs) {
        const fd = new FormData()
        fd.append('files', f)
        const id = paketRef.current
        const once = new Set(dosyaIdRef.current)
        const raw = id
          ? await send('POST', '/api/import/paket/{paket}/dosya', {
              path: { paket: id },
              form: fd,
            })
          : await send('POST', '/api/import/paket', { form: fd })
        const p = parsePaket(raw)
        if (!p) throw new Error('Sunucu paketi tanınmayan biçimde gönderdi')
        const yeni = p.dosyalar.filter((d) => !once.has(d.dosyaId) && d.ad === f.name)
        setBoyut((b) => ({
          ...b,
          ...Object.fromEntries(yeni.map((d) => [d.dosyaId, f.size])),
        }))
        paketYaz(p)
        setSuren((s) => s.filter((x) => x !== f))
      }
    } catch (e) {
      if (!sureDoldu(e)) setHata(errorText(e))
    } finally {
      setSuren((s) => s.filter((x) => !fs.includes(x)))
    }
  }

  async function kaynakKaldir(k: PaketKaynak) {
    if (!paketRef.current) return
    await islem('kaldir', async () => {
      paketYaz(
        parsePaket(
          await send('DELETE', '/api/import/paket/{paket}/kaynak/{kaynak_id}', {
            path: { paket: paketRef.current!, kaynak_id: k.kaynak },
          }),
        ),
      )
    })
  }
  async function dosyaKaldir(dosyaId: string) {
    if (!paketRef.current) return
    await islem('kaldir', async () => {
      paketYaz(
        parsePaket(
          await send('DELETE', '/api/import/paket/{paket}/dosya/{dosya_id}', {
            path: { paket: paketRef.current!, dosya_id: dosyaId },
          }),
        ),
      )
    })
  }
  async function tumunuTemizle() {
    const id = paketRef.current
    paketiDusur()
    setSecilenAdlar([])
    if (id)
      await send('DELETE', '/api/import/paket/{paket}', {
        path: { paket: id },
      }).catch(() => undefined)
  }

  async function islem(ad: string, fn: () => Promise<void>) {
    setBusy(ad)
    setHata(null)
    try {
      await fn()
    } catch (e) {
      if (!sureDoldu(e)) setHata(errorText(e))
    } finally {
      setBusy(null)
    }
  }

  function kararYaz(id: string, d: Partial<Karar>) {
    setKararlar((ks) => ({ ...ks, [id]: { ...(ks[id] ?? BOS_KARAR), ...d } }))
    setKuru(null) // karar değişti: önceki deneme sonucu bayat
    if (ret?.kaynaklar[id])
      setRet((r) =>
        r
          ? {
              ...r,
              kaynaklar: Object.fromEntries(Object.entries(r.kaynaklar).filter(([k]) => k !== id)),
            }
          : r,
      )
  }

  function turKararYaz(vt: string, d: Partial<TurKarar>) {
    setTurKararlar((ks) => ({
      ...ks,
      [vt]: { ...(ks[vt] ?? BOS_KARAR), ...d },
    }))
    setKuru(null)
    const uyeler = paket?.turler.find((t) => t.veriTuru === vt)?.dosyalar.map((x) => x.kaynak) ?? []
    if (ret && uyeler.some((id) => ret.kaynaklar[id]))
      setRet((r) =>
        r
          ? {
              ...r,
              kaynaklar: Object.fromEntries(Object.entries(r.kaynaklar).filter(([k]) => !uyeler.includes(k))),
            }
          : r,
      )
  }

  /** "Ayrı eşle": sütunları farklı dosya türden ayrılır, kendi kartında kendi eşlemesiyle (eşleme panosu hemen açılır). */
  async function ayriEsle(id: string) {
    const k = paket?.kaynaklar.find((x) => x.kaynak === id)
    if (!k) return
    setAyri((s) => new Set(s).add(id))
    setKuru(null)
    await eslemeAc(k)
  }
  function tureDondur(id: string) {
    setAyri((s) => {
      const n = new Set(s)
      n.delete(id)
      return n
    })
    setKuru(null)
  }

  /** Türün TEK eşlemesi: temsilci kaynağın önizlemesiyle (dosya yeniden gönderilmez), sağlama türün birleşiminden. */
  async function turEslemeAc(g: PaketTur) {
    if (!paket) return
    const temsil =
      paket.kaynaklar.find((k) => k.kaynak === g.temsilci && g.dosyalar.some((d) => d.uyumlu && d.kaynak === k.kaynak)) ??
      paket.kaynaklar.find((k) => g.dosyalar.some((d) => d.uyumlu && d.kaynak === k.kaynak))
    if (!temsil) return
    const n = nesil.current
    const m = turKararlar[g.veriTuru]?.mapping ?? turEslemesi(g, paket.kaynaklar)
    await islem('esleme', async () => {
      await onizlemeAl(temsil)
      if (n !== nesil.current) return
      setEsleme({
        kaynak: temsil.kaynak,
        tur: g.veriTuru,
        pano: { onay: {}, oneri: invertMapping(m), ...(turKararlar[g.veriTuru]?.yokSay ? { yokSay: true } : {}) },
      })
      setTurSayfasi(null)
      setGorunum('esleme')
      // Tur 25A (madde 8): türün diğer uyumlu dosyalarının önizlemesi (sunucu önbelleğinden) arkadan gelir; gelen dosya
      // ızgaraya eklenir. Hata dosyayı yalnız örnekten düşürür — eşleme/uygula akışı etkilenmez.
      for (const d of g.dosyalar)
        if (d.uyumlu && d.kaynak !== temsil.kaynak) {
          const kk = paket.kaynaklar.find((x) => x.kaynak === d.kaynak)
          if (kk?.yukleme) void onizlemeAl(kk).catch(() => undefined)
        }
    })
  }

  /** Kaynağın tek dosya önizlemesi (eşleme panosu + başka türün önerisi): sunucu önbelleğinden, dosya yeniden gönderilmez. */
  async function onizlemeAl(k: PaketKaynak): Promise<Onizleme> {
    const var_ = oniz[k.kaynak]
    if (var_) return var_
    if (!k.yukleme) throw new Error('Kaynağın önizleme belirteci yok — dosyayı Değiştir ile yeniden seçin')
    const n = nesil.current
    const fd = new FormData()
    fd.append('yukleme', k.yukleme)
    fd.append('sheet', k.sayfa ?? '')
    fd.append('otomatik_baslik', 'true')
    const p = parsePreview(await send('POST', '/api/import/preview', { form: fd }))
    if (!p) throw new Error('Sunucu önizlemeyi tanınmayan biçimde gönderdi')
    if (n === nesil.current) setOniz((o) => ({ ...o, [k.kaynak]: p }))
    return p
  }

  async function turSec(k: PaketKaynak, tur: string) {
    if (tur === k.esleme?.veriTuru) {
      kararYaz(k.kaynak, {
        veriTuru: tur,
        turSecildi: true,
        mapping: null,
        yukleniyor: false,
      })
      return
    }
    kararYaz(k.kaynak, {
      veriTuru: tur,
      turSecildi: true,
      mapping: null,
      yukleniyor: true,
    })
    const n = nesil.current
    try {
      const p = await onizlemeAl(k)
      if (n !== nesil.current) return // paket düştü: yanıt yeni paketin aynı kimlikli kaynağına yazılmaz
      const m = Object.fromEntries(Object.entries(p.suggested[tur] ?? {}).filter((x): x is [string, number] => x[1] !== null))
      kararYaz(k.kaynak, { mapping: m, yukleniyor: false })
    } catch (e) {
      if (n === nesil.current) kararYaz(k.kaynak, { yukleniyor: false })
      if (!sureDoldu(e)) setHata(errorText(e))
    }
  }

  async function eslemeAc(k: PaketKaynak) {
    const n = nesil.current
    await islem('esleme', async () => {
      await onizlemeAl(k)
      if (n !== nesil.current) return
      const h = haller[k.kaynak]!
      setEsleme({
        kaynak: k.kaynak,
        pano: { onay: {}, oneri: invertMapping(h.mapping), ...(kararlar[k.kaynak]?.yokSay ? { yokSay: true } : {}) },
      })
      setTurSayfasi(null)
      setGorunum('esleme')
    })
  }
  function eslemeDon(kaydet: boolean) {
    const g = esleme?.tur ? paket?.turler.find((t) => t.veriTuru === esleme.tur) : undefined
    if (esleme && kaydet && g && paket) {
      const m = toMapping({ ...esleme.pano.oneri, ...esleme.pano.onay })
      turKararYaz(g.veriTuru, {
        mapping: esitEsleme(m, turEslemesi(g, paket.kaynaklar)) ? null : m,
        eslemeAcildi: true,
        yokSay: !!esleme.pano.yokSay,
      })
      const hedef = turKartId(g.veriTuru)
      setTimeout(() => document.getElementById(hedef)?.scrollIntoView?.({ block: 'center' }), 0)
    } else if (esleme && kaydet) {
      const k = paket?.kaynaklar.find((x) => x.kaynak === esleme.kaynak)
      const m = toMapping({ ...esleme.pano.oneri, ...esleme.pano.onay })
      const h = haller[esleme.kaynak]
      const ayni =
        k && h?.tur === k.esleme?.veriTuru && JSON.stringify(Object.entries(m).sort()) === JSON.stringify(Object.entries(k.esleme?.mapping ?? {}).sort())
      kararYaz(esleme.kaynak, { mapping: ayni ? null : m, eslemeAcildi: true, yokSay: !!esleme.pano.yokSay })
      const hedef = esleme.kaynak
      setTimeout(() => document.getElementById(kartId(hedef))?.scrollIntoView?.({ block: 'center' }), 0)
    }
    setEsleme(null)
    setGorunum('onizleme')
  }

  // Tur 21-B: tür kartındaki (2+ uyumlu dosya) kaynakların kararı tür kararından türer; sütunları farklı ve ayrı
  // eşlenmemiş kaynak pakete girmez (türün eşlemesiyle sessizce birleşmez)
  const gruplar = paket ? turGruplari(paket) : []
  const { uye, farkli } = paket ? turUyelik(paket, ayri) : { uye: new Map<string, string>(), farkli: new Set<string>() }
  const kararlarEtkin: Record<string, Karar> = { ...kararlar }
  for (const [id, vt] of uye) {
    const g = gruplar.find((x) => x.veriTuru === vt)
    if (g) kararlarEtkin[id] = turUyeKarari(g, turKararlar[vt])
  }
  const haller: Record<string, KaynakHali> = {}
  for (const k of paket?.kaynaklar ?? []) {
    const h = kaynakHali(k, kararlarEtkin[k.kaynak], types)
    haller[k.kaynak] = uygulanan.has(k.kaynak) || farkli.has(k.kaynak) ? { ...h, dahil: false } : h
  }
  // Tur 21D (DENETIM-22 K1): türde pakete dahil kaynak sayısı — ayrı eşlenen kartta "Tümünü yaz" seçilince aynı türün
  // diğer dosyaları için uyarı (sunucu kuralı: replace'in sildiği firma kayıtları "veritabanında" diye atlanmaz).
  const turdeDahil: Record<string, number> = {}
  for (const h of Object.values(haller)) if (h.dahil && h.tur) turdeDahil[h.tur] = (turdeDahil[h.tur] ?? 0) + 1
  const turdeBaska = (h: KaynakHali | null | undefined) => (h?.dahil && h.tur ? (turdeDahil[h.tur] ?? 1) - 1 : 0)
  const durum = paket ? uygulaDurumu(paket, haller, kararlarEtkin, suren.length) : null
  const govdeAl = (dry: boolean, yalniz?: string[]) => uygulaGovdesi(paket!, haller, kararlarEtkin, dry, yalniz, turKararlar, ayri)
  /** "Paketi uygula (N dosya · T tür)" — yalnız tür kartı varken; yoksa bugünkü "(N kaynak)" */
  const sayac = (ids: string[]) => ({
    dosya: new Set(ids.map((id) => paket?.kaynaklar.find((k) => k.kaynak === id)?.dosyaId ?? id)).size,
    tur: new Set(ids.map((id) => haller[id]?.tur ?? '')).size,
  })

  async function onceDene() {
    if (!paket) return
    await islem('dene', async () => {
      try {
        const s = parsePaketSonuc(
          await send('POST', '/api/import/paket/{paket}/uygula', {
            path: { paket: paket.paket },
            body: govdeAl(true),
          }),
        )
        if (!s) throw new Error('Sunucu deneme sonucunu tanınmayan biçimde gönderdi')
        setRet(null)
        setKuru(s)
      } catch (e) {
        if (e instanceof SendError && e.status === 400) {
          setRet(retOku(e.detail, paket))
          return
        }
        throw e
      }
    })
  }

  /** Paketi uygula. KAPI 2: "Tümünü yaz" kaynağı varsa önce kuru çalıştırma (silinecek sayılar) → TEK onay penceresi. */
  async function uygula(yalniz?: string[], onayli = false) {
    if (!paket) return
    if (belirsiz && !belirsiz.onay) return // 19E B4: önceki gönderim yazılmış olabilir — açık onay olmadan ikinci kez gitmez
    const govde = govdeAl(false, yalniz)
    const ids = [...govde.kaynaklar.map((k) => k.kaynak), ...(govde.turler ?? []).flatMap((t) => t.kaynaklar)]
    if (!ids.length) return
    setHata(null)
    setCakisma(null)
    if (!onayli && (govde.kaynaklar.some((k) => k.mode === 'replace') || (govde.turler ?? []).some((t) => t.mode === 'replace'))) {
      await islem('dene', async () => {
        try {
          const s = parsePaketSonuc(
            await send('POST', '/api/import/paket/{paket}/uygula', {
              path: { paket: paket.paket },
              body: { ...govde, dry_run: true },
            }),
          )
          if (!s) throw new Error('Sunucu deneme sonucunu tanınmayan biçimde gönderdi')
          setRet(null)
          setKuru(s)
          setReplaceOnay({ kuru: s, yalniz })
        } catch (e) {
          if (e instanceof SendError && e.status === 400) {
            setRet(retOku(e.detail, paket))
            return
          }
          throw e
        }
      })
      return
    }
    setReplaceOnay(null)
    setCalisan(durum ? durum.sira.filter((id) => ids.includes(id)) : ids)
    setGecen(0)
    setIlerleme(null)
    setGorunum('uygulaniyor')
    setBusy('uygula')
    // Tur 35C: istek sürerken ilerleme okunur (işlenen / toplam kaynak); okunamazsa ekran yalnız süreyi sayar
    let bitti = false
    const izle = async () => {
      while (!bitti) {
        await new Promise((r) => setTimeout(r, 700))
        if (bitti) break
        try {
          const il = parsePaketIlerleme(await apiGet('/api/import/paket/{paket}', { path: { paket: paket.paket }, query: { ilerleme: true } }))
          if (!bitti && il) setIlerleme(il)
        } catch {
          // okunamadı: süre sayacı kalır
        }
      }
    }
    void izle()
    try {
      const s = parsePaketSonuc(
        await send('POST', '/api/import/paket/{paket}/uygula', { path: { paket: paket.paket }, body: govde }, ['/api/import/runs', '/api/settings/backups']),
      )
      if (!s) throw new Error('Sunucu sonucu tanınmayan biçimde gönderdi')
      void invalidate()
      const birlesik = sonuc && uygulanan.size ? sonucBirlestir(sonuc, s) : s
      setSonuc(birlesik)
      setUygulanan(new Set(birlesik.kaynaklar.filter((k) => k.durum === 'uygulandi').map((k) => k.kaynak)))
      setRet(null)
      setKuru(null)
      setBelirsiz(null)
      setGorunum('sonuc')
      sonucKaydet(birlesik)
    } catch (e) {
      if (sureDoldu(e)) return
      // 19E B4: yalnız 4xx "sunucu reddetti, yazılmadı" demektir; ağ hatası / 5xx / okunamayan yanıtta paket yazılmış olabilir
      if (!(e instanceof ApiError && e.status >= 400 && e.status < 500)) setBelirsiz({ onay: false })
      setGorunum(sonuc && yalniz ? 'sonuc' : 'onizleme')
      if (e instanceof SendError && e.status === 400) setRet(retOku(e.detail, paket))
      else if (e instanceof SendError && e.status === 409) setCakisma(errorText(e))
      else setHata(errorText(e))
    } finally {
      bitti = true
      setIlerleme(null)
      setBusy(null)
    }
  }

  /** Mesaj 38 (Tur 53 P3): sonuç ekranının kendi Geri al düğmeleri kalktı — geri alma tek yerde, Ayarlar › Veri bakımı ›
   *  Yüklemeler (yalnız son yükleme; sunucu da zorlar). Daha eskisine dönüş: Yedekler › Tehlikeli işlemler. */
  function yuklemelereGit() {
    navigate(ayarYolu('veri', 'yuklemeler'))
  }

  function yeniPaket() {
    try {
      sessionStorage.removeItem(PAKET_SONUC_ANAHTARI)
    } catch {
      /* yok */
    }
    onKapat()
  }

  function kartaGit(id: string) {
    const el = document.getElementById(kartId(id)) ?? document.querySelector<HTMLElement>(`[data-uyeler~="${id.replace(/[^\w-]/g, '')}"]`)
    el?.scrollIntoView?.({ block: 'center' })
    el?.querySelector<HTMLElement>('textarea, input, select, button')?.focus()
  }

  // kuruluşta dosyaları oku; kapanışta paket sunucu belleğinden düşer (dosya baytları 15 dk beklemez — 18F kuralı)
  useEffect(() => {
    if (!basladi.current) {
      basladi.current = true
      if (dosyalar.length) void Promise.resolve().then(() => dosyaEkle(dosyalar))
    }
    return () => {
      const id = paketRef.current
      if (id)
        void send('DELETE', '/api/import/paket/{paket}', {
          path: { paket: id },
        }).catch(() => undefined)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // uygulama sürerken geçen süre (sunucu tek istekte yazar, ara ilerleme vermez)
  useEffect(() => {
    if (gorunum !== 'uygulaniyor') return
    const bas = Date.now()
    const t = window.setInterval(() => setGecen(Math.round((Date.now() - bas) / 1000)), 1000)
    return () => window.clearInterval(t)
  }, [gorunum])

  // Tur 20-D: kayıtlı sonuç (Ayarlar'dan dönüş) — kaynağın yüklemesinden panoda satır kalmadıysa geri alınmıştır; sorgu
  // düşerse düğme KALIR (sessizce gizlenmez, Ayarlar zaten "etkilenecek kayıt yok" der)
  useEffect(() => {
    if (!kayitli) return
    let iptal = false
    for (const k of kayitli.kaynaklar) {
      if (k.durum !== 'uygulandi' || k.importRunId === null) continue
      apiGet('/api/import/runs/{run_id}', {
        path: { run_id: k.importRunId },
        query: { ozet: true },
      })
        .then((d) => {
          const n = (d as { kalan_satir?: unknown } | null)?.kalan_satir
          if (!iptal && n === 0) setGeriAlinan((s) => new Set(s).add(k.kaynak))
        })
        .catch(() => undefined)
    }
    return () => {
      iptal = true
    }
  }, [kayitli])
  const gosterilen =
    sonuc && geriAlinan.size
      ? {
          ...sonuc,
          kaynaklar: sonuc.kaynaklar.map((k) => (geriAlinan.has(k.kaynak) ? { ...k, importRunId: null } : k)),
        }
      : sonuc

  // ── Görünümler ────────────────────────────────────────────────────────────────────────────────

  const ust = (
    <SecHead
      title={
        <>
          İçeri aktar <span className="dui-card__sub">Paket</span>
        </>
      }
      end={
        <span className="dui-toolbar">
          {!telefon && <span className="dui-card__sub">Dosyaları buraya da bırakabilirsiniz</span>}
          <Button icon="plus" disabled={busy === 'uygula' || gorunum === 'sonuc'} onClick={() => girdi.current?.click()}>
            Dosya ekle
          </Button>
          {paket && gorunum === 'onizleme' && (
            <Button icon="x" disabled={busy !== null} onClick={() => void tumunuTemizle()}>
              Tümünü temizle
            </Button>
          )}
          <input
            ref={girdi}
            type="file"
            accept={ACCEPT}
            multiple
            hidden
            aria-label="Pakete dosya ekle"
            onChange={(e) => {
              const fs = Array.from(e.target.files ?? [])
              e.target.value = ''
              const yerine = degistir.current ?? undefined
              degistir.current = null
              if (!fs.length) return
              if (gorunum === 'sure') setGorunum('onizleme')
              void dosyaEkle(fs, yerine)
            }}
          />
        </span>
      }
    />
  )

  if (gorunum === 'esleme' && esleme && paket) {
    const k = paket.kaynaklar.find((x) => x.kaynak === esleme.kaynak)
    const h = haller[esleme.kaynak]
    const tt = types.find((t) => t.key === h?.tur)
    const pre0 = oniz[esleme.kaynak]
    // Tur 21-B: türün eşlemesi — sağlama türün TÜM dosyalarının birleşiminden (sunucu), ızgara temsilci dosyadan
    const g = esleme.tur ? (paket.turler.find((t) => t.veriTuru === esleme.tur) ?? null) : null
    const turSih = g && g.saglama && typeof g.saglama === 'object' ? parseSihirbaz({ saglama: g.saglama }) : null
    const pre = pre0 && turSih && pre0.sihirbaz ? { ...pre0, sihirbaz: { ...pre0.sihirbaz, saglama: turSih.saglama } } : pre0
    if (k && tt && pre) {
      const kul = toMapping({ ...esleme.pano.oneri, ...esleme.pano.onay })
      const eksik = tt.fields.filter((f) => f.required && kul[f.key] === undefined).length
      const ozet = `${fmtInt(Object.keys(kul).length)} / ${fmtInt(pre.headers.length)} eşlendi${eksik ? ` · ${fmtInt(eksik)} zorunlu eksik` : ''}`
      const uyumlu = g ? g.dosyalar.filter((d) => d.uyumlu).length : 0
      const govde = (
        <div className="dui-stack" data-testid="paket-esleme">
          <SecHead
            title="Sütun eşleme"
            sub={
              g
                ? `${turKisa(g.veriTuru)} · ${fmtInt(uyumlu)} dosya · tek eşleme, yeniden yükleme yok`
                : `${k.dosya}${k.sayfa ? ` · ${k.sayfa}` : ''} · yeniden yükleme yok`
            }
            end={<Num>{ozet}</Num>}
          />
          {g && <TurSaglama g={g} sih={turSih} degisti={!esitEsleme(kul, turEslemesi(g, paket.kaynaklar))} />}
          {pano({
            pre,
            type: tt,
            pano: esleme.pano,
            // Tur 35C: tür kimliği korunur (eskiden pano değişince düşüyor, dönüş kaynak kararına yazılıyordu)
            onPano: (p) => setEsleme({ ...esleme, pano: p }),
            sablonAdi: k.esleme?.profil?.ad ?? null,
            // Tur 25A (madde 8): ızgara türün TÜM uyumlu dosyalarından örnek satır, satır başında dosya numarası
            paketOrnek: g ? paketOrnekleri(pre.headers, g.dosyalar.filter((d) => d.uyumlu).map((d) => (d.kaynak === esleme.kaynak ? pre : (oniz[d.kaynak] ?? null)))) : undefined,
          })}
          {!telefon && (
            <footer className="dui-footbar dui-footbar--sticky">
              <div className="dui-footbar__msgs">
                <span>{ozet}</span>
              </div>
              <Button onClick={() => eslemeDon(false)}>Vazgeç</Button>
              <Button variant="primary" icon="arrow-left" onClick={() => eslemeDon(true)}>
                {eksik ? `Pakete dön · ${fmtInt(eksik)} eksik` : 'Pakete dön'}
              </Button>
            </footer>
          )}
        </div>
      )
      return telefon ? (
        <PhonePage
          backLabel="Paket"
          onBack={() => eslemeDon(false)}
          actions={
            <Button variant="primary" icon="arrow-left" onClick={() => eslemeDon(true)}>
              {eksik ? `Pakete dön · ${fmtInt(eksik)} eksik` : 'Pakete dön'}
            </Button>
          }
        >
          {govde}
        </PhonePage>
      ) : (
        govde
      )
    }
  }

  const turK = paket && turSayfasi ? (paket.kaynaklar.find((x) => x.kaynak === turSayfasi) ?? null) : null
  const turH = turK ? haller[turK.kaynak]! : null
  const turAday = turK ? turAdaylari(turK) : []

  return (
    <div
      className="dui-stack"
      data-testid="paket"
      onDragOver={(e) => {
        if (gorunum === 'onizleme' && paket) e.preventDefault()
      }}
      onDrop={(e) => {
        if (gorunum !== 'onizleme' || !paket) return
        e.preventDefault()
        const fs = Array.from(e.dataTransfer.files ?? [])
        if (fs.length) void dosyaEkle(fs)
      }}
    >
      {ust}
      {hata && <NoticeCard kind="hata" title={hata} />}
      {cakisma && (
        <div role="status" data-testid="paket-409">
          <NoticeCard kind="kismi" title="Paket zaten yazılıyor ya da yazıldı — ikinci istek reddedildi, hiçbir şey ikinci kez yazılmadı">
            <span className="dui-stack dui-ia-ara-1">
              <span>{cakisma}</span>
              <span className="dui-card__sub">Sonucu İçeri aktar › Yükleme geçmişi’nde görün.</span>
            </span>
          </NoticeCard>
        </div>
      )}
      {belirsiz && (
        <div role="alert" data-testid="paket-belirsiz">
          <NoticeCard kind="kismi" title="Paket yazılmış olabilir — Yükleme geçmişini kontrol edin">
            <span className="dui-stack dui-ia-ara-2">
              <span>
                Sunucunun yanıtı alınamadı; paket yine de yazılmış olabilir. Yeniden göndermeden önce İçeri aktar › Yükleme geçmişi’nde bu dosyaların kaydına
                bakın — ikinci gönderim aynı kayıtları yeniden yazar.
              </span>
              <Checkbox
                label="Yükleme geçmişini kontrol ettim, paketi yeniden gönder"
                checked={belirsiz.onay}
                onChange={(e) => setBelirsiz({ onay: e.target.checked })}
              />
            </span>
          </NoticeCard>
        </div>
      )}

      {gorunum === 'sure' && (
        <div role="alert" data-testid="paket-sure">
          <NoticeCard kind="hata" title="Paketin süresi doldu — dosyaları yeniden seçin">
            <span className="dui-stack dui-ia-ara-2">
              {sureOncesi.length === 0 ? (
                <span>15 dakika işlem yapılmadığı için yüklemeler silindi. Hiçbir şey yazılmadı; geri alınacak bir şey yok.</span>
              ) : (
                <>
                  <span>
                    15 dakika işlem yapılmadığı için yüklemeler silindi; kalan kaynaklar yazılmadı. Önceden uygulanan {fmtInt(sureOncesi.length)} kaynak panoda
                    kaldı: {sureOncesi.map((k) => k.sayfa ?? k.dosya).join(', ')}. İstemezseniz geri alın.
                  </span>
                  <span className="dui-toolbar">
                    <Button icon="undo-2" onClick={yuklemelereGit} data-testid="yuklemelere-git">
                      Yüklemeler’de geri al
                    </Button>
                  </span>
                </>
              )}
              {secilenAdlar.length > 0 && <span className="dui-card__sub">Seçtiğiniz dosyalar: {secilenAdlar.join(', ')}</span>}
              <span>
                <Button variant="primary" icon="refresh-cw" onClick={() => girdi.current?.click()}>
                  Dosyaları yeniden seç
                </Button>
              </span>
            </span>
          </NoticeCard>
        </div>
      )}

      {(gorunum === 'uygulaniyor' || gorunum === 'sonuc') && (
        <SonucGorunumu
          gecen={gecen}
          ilerleme={ilerleme}
          sayac={gruplar.length ? sayac(calisan) : null}
          sonuc={gorunum === 'sonuc' ? gosterilen : null}
          geriAlinan={geriAlinan}
          calisan={calisan}
          paket={paket}
          types={types}
          telefon={telefon}
          canli={paket !== null}
          busy={busy !== null}
          onYuklemeler={yuklemelereGit}
          onKalanlar={(ids) => void uygula(ids)}
          onDuzelt={(id) => {
            setGorunum('onizleme')
            setTimeout(() => kartaGit(id), 0)
          }}
          onOnizleme={() => setGorunum('onizleme')}
          onYeniden={() => void uygula()}
          onYeni={yeniPaket}
        />
      )}

      {gorunum === 'onizleme' && !paket && suren.length === 0 && (
        <div data-testid="paket-bos">
          <DropZone
            accept={ACCEPT}
            multiple
            title="Dosyaları buraya bırakın"
            sub="birden çok dosya seçebilirsiniz · xlsx, xls, csv"
            pickLabel="Dosya seç"
            disabled={busy !== null}
            onFile={(f) => void dosyaEkle([f])}
            onFiles={(fs) => void dosyaEkle(fs)}
          />
          <p className="dui-card__sub">Çok sayfalı Excel’de her sayfa ayrı kaynak olur. Hiçbir şey siz “Paketi uygula” demeden yazılmaz.</p>
          <Button onClick={yeniPaket}>Tek dosya sihirbazına dön</Button>
        </div>
      )}

      {gorunum === 'onizleme' && (paket || suren.length > 0) && durum && (
        <>
          {ret && <RetKutusu ret={ret} paket={paket} onGit={kartaGit} />}
          {paket && paket.kaynaklar.length > 0 && durum.sira.length === 0 && suren.length === 0 && (
            <EmptyState kind="veri-yok" title={`Uygulanabilir kaynak yok · ${fmtInt(paket.dosyalar.length)} dosya, ${fmtInt(paket.kaynaklar.length)} sayfa`}>
              <span className="dui-stack dui-ia-ara-2">
                <span>
                  Sayfaların hiçbiri sipariş, talep, teklif ya da borç-alacak verisine benzemiyor. Yanlış atlandığını düşündüğünüz sayfaya tür seçerek dahil
                  edebilirsiniz.
                </span>
                <span>
                  <Button icon="plus" onClick={() => girdi.current?.click()}>
                    Dosya ekle
                  </Button>
                </span>
              </span>
            </EmptyState>
          )}
          {paket && durum.sira.length > 0 && <SiraSeridi paket={paket} haller={haller} sira={durum.sira} telefon={telefon} />}
          {paket && <OzetSeridi paket={paket} haller={haller} durum={durum} suren={suren.length} uygulanan={uygulanan} />}
          {kuru && <KuruOzeti kuru={kuru} />}
          {paket &&
            gruplar.map((g) => (
              <TurKarti
                key={g.veriTuru}
                g={g}
                kaynaklar={paket.kaynaklar}
                haller={haller}
                tk={turKararlar[g.veriTuru] ?? BOS_KARAR}
                ret={ret}
                uygulanan={uygulanan}
                ayri={ayri}
                busy={busy !== null}
                telefon={telefon}
                onKarar={(d) => turKararYaz(g.veriTuru, d)}
                onEsleme={() => void turEslemeAc(g)}
                onKaldir={(id) => {
                  const k = paket.kaynaklar.find((x) => x.kaynak === id)
                  if (k) void kaynakKaldir(k)
                }}
                onAyri={(id) => void ayriEsle(id)}
              />
            ))}
          {paket?.dosyalar.map((d) => {
            // tür kartındaki kaynaklar (uyumlu + ayrı eşlenmemiş farklı) burada yeniden çizilmez
            const ks = d.kaynaklar.flatMap((id) => paket.kaynaklar.filter((k) => k.kaynak === id && !uye.has(id) && !farkli.has(id)))
            if (!ks.length && !d.hata && d.kaynaklar.length > 0) return null
            return (
              <DosyaGrubu
                key={d.dosyaId}
                ad={d.ad}
                boyut={boyut[d.dosyaId] ?? null}
                sayfa={d.hata ? null : ks.length}
                hata={d.hata ?? (ks.length === 1 && ks[0]!.durum === 'hata' ? (ks[0]!.nedenler[0] ?? 'Dosya okunamadı') : null)}
                busy={busy !== null}
                ikon={telefon}
                onDegistir={() => {
                  degistir.current = d.dosyaId
                  girdi.current?.click()
                }}
                onKaldir={() => void dosyaKaldir(d.dosyaId)}
              >
                {!(d.hata || (ks.length === 1 && ks[0]!.durum === 'hata')) && (
                  <div className={telefon || ks.length === 1 ? 'dui-stack' : 'dui-grid-2'}>
                    {ks.map((k) =>
                      telefon ? (
                        <KaynakSatiri
                          key={k.kaynak}
                          k={k}
                          h={haller[k.kaynak]!}
                          ret={ret?.kaynaklar[k.kaynak] ?? null}
                          uygulandi={uygulanan.has(k.kaynak)}
                          onAc={() => setTurSayfasi(k.kaynak)}
                        />
                      ) : (
                        <KaynakKarti
                          key={k.kaynak}
                          k={k}
                          h={haller[k.kaynak]!}
                          karar={kararlar[k.kaynak] ?? BOS_KARAR}
                          types={types}
                          ret={ret?.kaynaklar[k.kaynak] ?? null}
                          kuru={kuru?.kaynaklar.find((x) => x.kaynak === k.kaynak) ?? null}
                          uygulandi={uygulanan.has(k.kaynak)}
                          busy={busy !== null}
                          turdeBaska={turdeBaska(haller[k.kaynak])}
                          kalemKaybi={kaynakKalemKaybi(paket, k.kaynak, haller[k.kaynak]?.tur ?? null)}
                          onTur={(t) => void turSec(k, t)}
                          onKarar={(d) => kararYaz(k.kaynak, d)}
                          onEsleme={() => void eslemeAc(k)}
                          onKaldir={() => void kaynakKaldir(k)}
                          onTureDondur={ayri.has(k.kaynak) ? () => tureDondur(k.kaynak) : undefined}
                        />
                      ),
                    )}
                  </div>
                )}
              </DosyaGrubu>
            )
          })}
          {suren.map((f, i) => (
            <DosyaGrubu
              key={`suren-${i}-${f.name}`}
              ad={f.name}
              boyut={f.size}
              sayfa={null}
              hata={null}
              busy
              onDegistir={() => undefined}
              onKaldir={() => undefined}
            >
              <div className={telefon ? 'dui-stack' : 'dui-grid-2'} aria-busy="true">
                <Card gap="tight">
                  <span className="dui-card__sub">okunuyor</span>
                  <Skeleton layout="satirlar" satir={2} label={`${f.name} okunuyor`} />
                </Card>
              </div>
            </DosyaGrubu>
          ))}
          <footer className="dui-footbar dui-footbar--sticky" data-testid="paket-alt-bar">
            <div className="dui-footbar__msgs">
              <span data-tone={durum.kapali && durum.bekleyen ? 'engel' : undefined}>
                {durum.kapali && durum.bekleyen > 0 && <Icon name="triangle-alert" size={14} />}{' '}
                {ret
                  ? `Ön kontrol ${fmtInt(Object.keys(ret.kaynaklar).length || 1)} kaynakta durdu`
                  : belirsiz && !belirsiz.onay
                    ? 'Paket yazılmış olabilir — önce Yükleme geçmişini kontrol edin'
                    : durum.neden}
              </span>
              {durum.not && !ret && <span>{durum.not}</span>}
            </div>
            {!telefon && (
              <Button icon="arrow-right" disabled={durum.sira.length === 0 || suren.length > 0 || busy !== null} onClick={() => void onceDene()}>
                {busy === 'dene' ? 'Deneniyor…' : 'Önce dene'}
              </Button>
            )}
            <Button variant="primary" disabled={durum.kapali || busy !== null || (belirsiz !== null && !belirsiz.onay)} onClick={() => void uygula()}>
              {`Paketi uygula${
                suren.length
                  ? ''
                  : gruplar.length
                    ? ` (${fmtInt(sayac(durum.sira).dosya)} dosya · ${fmtInt(sayac(durum.sira).tur)} tür)`
                    : ` (${fmtInt(durum.uygulanacak)} kaynak)`
              }`}
            </Button>
          </footer>
        </>
      )}

      {/* telefon: tür alt sayfası (adaylar puanıyla) + kartın kalan kararları */}
      {turK && turH && (
        <Dialog
          open
          title={`${kaynakAdi(turK)} · veri türü`}
          sub={turK.tur?.kanit[0] ?? undefined}
          onClose={() => setTurSayfasi(null)}
          actions={
            <>
              <Button icon="columns-3" disabled={!turH.tur || busy !== null} onClick={() => void eslemeAc(turK)}>
                Sütun eşlemeyi aç
              </Button>
              <Button variant="primary" onClick={() => setTurSayfasi(null)}>
                {turH.tur ? `${turKisa(turH.tur)} olarak kullan` : 'Kapat'}
              </Button>
            </>
          }
        >
          <ChoiceGrid
            label="Veri türü"
            value={turH.tur ?? ''}
            onChange={(v) => void turSec(turK, v)}
            options={turAday.map((a) => ({ value: a.tur, label: turKisa(a.tur), hint: a.puan === null ? '—' : `%${fmtInt(a.puan)}` }))}
          />
          <KaynakAyrinti
            k={turK}
            h={turH}
            karar={kararlar[turK.kaynak] ?? BOS_KARAR}
            kuru={kuru?.kaynaklar.find((x) => x.kaynak === turK.kaynak) ?? null}
            ret={ret?.kaynaklar[turK.kaynak] ?? null}
            busy={busy !== null}
            turdeBaska={turdeBaska(turH)}
            kalemKaybi={kaynakKalemKaybi(paket, turK.kaynak, turH.tur ?? null)}
            onKarar={(d) => kararYaz(turK.kaynak, d)}
            onEsleme={() => void eslemeAc(turK)}
          />
          <Button
            icon="x"
            disabled={busy !== null}
            onClick={() => {
              setTurSayfasi(null)
              void kaynakKaldir(turK)
            }}
          >
            Kaynağı kaldır
          </Button>
        </Dialog>
      )}

      {/* KAPI 2: Tümünü yaz varsa TEK onay penceresi — kaynak başına silinecek kayıt + firmalar (kuru çalıştırmadan) */}
      {replaceOnay && paket && (
        <Dialog
          open
          icon="triangle-alert"
          title="Tümünü yaz: kayıtlar silinip yeniden yazılacak"
          sub="Sayılar az önceki deneme çalıştırmasından (hiçbir şey yazılmadı)."
          onClose={() => setReplaceOnay(null)}
          footerNote="Geri alınamaz değil: her kaynak kendi yedeğiyle ayrı geri alınır."
          actions={
            <>
              <Button onClick={() => setReplaceOnay(null)}>Vazgeç</Button>
              <Button
                variant="primary"
                data-autofocus
                disabled={replaceOnay.kuru.kaynaklar.some((x) => x.mode === 'replace' && x.durum !== 'uygulandi')}
                onClick={() => void uygula(replaceOnay.yalniz, true)}
              >
                Silip paketi uygula
              </Button>
            </>
          }
        >
          <div className="dui-stack dui-ia-ara-2" data-testid="replace-onay">
            {replaceOnay.kuru.kaynaklar
              .filter((x) => x.mode === 'replace')
              .map((x) => (
                <DialogPoint key={x.kaynak} icon="triangle-alert" tone="uyari">
                  <strong>{x.sayfa ?? 'Tek sayfa'}</strong> · {x.dosya}:{' '}
                  {x.durum !== 'uygulandi'
                    ? 'silinecek kayıt sayısı hesaplanamadı — deneme bu kaynağa ulaşmadı; önce diğer kaynaklardaki sorunu giderin'
                    : x.silinen
                      ? `${silinenMetni(x.silinen, (n) => fmtInt(n) ?? String(n))} silinecek`
                      : 'silinecek kayıt yok'}
                  {x.silinen?.firmalar.length ? ` · firmalar: ${x.silinen.firmalar.join(', ')}` : ''}
                  {x.eklenen !== null ? ` · ${fmtInt(x.eklenen)} yazılacak` : ''}
                </DialogPoint>
              ))}
          </div>
        </Dialog>
      )}
    </div>
  )
}

const kartId = (kaynak: string) => `paket-kaynak-${kaynak.replace(/[^\w-]/g, '_')}`

function turAdaylari(k: PaketKaynak): { tur: string; puan: number | null }[] {
  return PAKET_TURLER.map((t) => ({
    tur: t as string,
    puan: k.tur?.adaylar.find((a) => a.veriTuru === t)?.puan ?? (k.tur?.veriTuru === t ? k.tur.puan : null),
  })).sort((a, b) => (b.puan ?? -1) - (a.puan ?? -1))
}

function DurumRozeti({ k, h, uygulandi, ret }: { k: PaketKaynak; h: KaynakHali; uygulandi: boolean; ret: string | null }) {
  if (uygulandi)
    return (
      <StatusBadge kind="iyilesiyor" icon="check">
        Uygulandı
      </StatusBadge>
    )
  if (k.durum === 'hata')
    return (
      <StatusBadge kind="tehlike" icon="x">
        Okunamadı
      </StatusBadge>
    )
  if (!h.dahil) return <StatusBadge kind="bos">Atlandı</StatusBadge>
  if (ret)
    return (
      <StatusBadge kind="tehlike" icon="x">
        Ön kontrol
      </StatusBadge>
    )
  if (h.bekleyen.length)
    return (
      <StatusBadge kind="uyari" icon="triangle-alert">
        Onay bekliyor
      </StatusBadge>
    )
  return (
    <StatusBadge kind="iyilesiyor" icon="check">
      Hazır
    </StatusBadge>
  )
}

function SiraSeridi({ paket, haller, sira, telefon }: { paket: Paket; haller: Record<string, KaynakHali>; sira: string[]; telefon: boolean }) {
  const say: Record<string, number> = {}
  for (const id of sira) {
    const t = haller[id]?.tur
    if (t) say[t] = (say[t] ?? 0) + 1
  }
  void paket
  const turler = PAKET_TURLER.filter((t) => say[t])
  if (telefon)
    return (
      <span className="dui-card__sub" data-testid="paket-sira">
        Sıra: {turler.map(turKisa).join(' → ')}
      </span>
    )
  return (
    <Card gap="tight">
      <div className="dui-toolbar" data-testid="paket-sira" aria-label="Uygulama sırası (salt okunur)">
        <Icon name="lock" size={14} className="dui-muted-icon" />
        <span className="dui-card__sub">Uygulama sırası</span>
        {turler.map((t, i) => (
          <span key={t} className="dui-toolbar">
            {i > 0 && <Icon name="arrow-right" size={14} className="dui-muted-icon" />}
            <Num>{`${i + 1}`}</Num> <strong>{turKisa(t)}</strong> <Num>{fmtInt(say[t]) ?? ''}</Num>
          </span>
        ))}
        <span className="dui-card__sub dui-ia-sag">
          {SIRA_NOTU}
        </span>
      </div>
    </Card>
  )
}

function OzetSeridi({
  paket,
  haller,
  durum,
  suren,
  uygulanan,
}: {
  paket: Paket
  haller: Record<string, KaynakHali>
  durum: NonNullable<ReturnType<typeof uygulaDurumu>>
  suren: number
  uygulanan: Set<string>
}) {
  const hazir = durum.sira.filter((id) => !haller[id]!.bekleyen.length).length
  const okunamayan = paket.dosyalar.filter(
    (d) => d.hata || (d.kaynaklar.length === 1 && paket.kaynaklar.find((k) => k.kaynak === d.kaynaklar[0])?.durum === 'hata'),
  ).length
  const atlandi = paket.kaynaklar.filter((k) => k.durum !== 'hata' && !haller[k.kaynak]?.dahil && !uygulanan.has(k.kaynak)).length
  const parca: [string, ReactNode][] = [
    [
      'dosya',
      paket.turler.length ? (
        // Tur 21-B: "100 dosya · 4 tür"
        <>
          <Num>{fmtInt(paket.dosyalar.length + suren)}</Num> dosya · <Num>{fmtInt(paket.turler.length)}</Num> tür
        </>
      ) : (
        <>
          <Num>{fmtInt(paket.dosyalar.length + suren)}</Num> dosya
        </>
      ),
    ],
    [
      'kaynak',
      <>
        <Num>{fmtInt(paket.kaynaklar.filter((k) => k.durum !== 'hata').length)}</Num> kaynak
      </>,
    ],
  ]
  if (hazir)
    parca.push([
      'hazir',
      <>
        <Num>{fmtInt(hazir)}</Num> hazır
      </>,
    ])
  if (durum.bekleyen)
    parca.push([
      'bekleyen',
      <strong key="b">
        <Num>{fmtInt(durum.bekleyen)}</Num> onay bekliyor
      </strong>,
    ])
  if (uygulanan.size)
    parca.push([
      'uygulandi',
      <>
        <Num>{fmtInt(uygulanan.size)}</Num> uygulandı
      </>,
    ])
  if (atlandi)
    parca.push([
      'atlandi',
      <>
        <Num>{fmtInt(atlandi)}</Num> atlandı
      </>,
    ])
  if (okunamayan)
    parca.push([
      'okunamadi',
      <>
        <Num>{fmtInt(okunamayan)}</Num> dosya okunamadı
      </>,
    ])
  if (suren)
    parca.push([
      'suren',
      <>
        <Num>{fmtInt(suren)}</Num> dosyanın önizlemesi sürüyor · büyük dosyalarda kaynak başına ~10 sn
      </>,
    ])
  else
    parca.push([
      'satir',
      <>
        <Num>{fmtInt(durum.satir)}</Num> satır uygulanacak
      </>,
    ])
  return (
    <div className="dui-toolbar" data-testid="paket-ozet" role="status">
      {parca.map(([k, v]) => (
        <span key={k}>{v}</span>
      ))}
    </div>
  )
}

function DosyaGrubu({
  ad,
  boyut,
  sayfa,
  hata,
  busy,
  ikon,
  onDegistir,
  onKaldir,
  children,
}: {
  ikon?: boolean
  ad: string
  boyut: number | null
  sayfa: number | null
  hata: string | null
  busy: boolean
  onDegistir: () => void
  onKaldir: () => void
  children?: ReactNode
}) {
  const bilgi = [boyut !== null ? fmtBytes(boyut) : null, sayfa !== null ? `${fmtInt(sayfa)} sayfa` : null].filter(Boolean).join(' · ')
  return (
    <section className="dui-stack dui-ia-ara-2" data-testid="paket-dosya" aria-label={ad}>
      <div className="dui-toolbar">
        <Icon name={hata ? 'file-x' : 'file-spreadsheet'} size={16} />
        <strong
          className="dui-truncate dui-ia-dosya-adi"
          title={ad}
        >
          {ad}
        </strong>
        {bilgi && <Num>{bilgi}</Num>}
        {hata && (
          <StatusBadge kind="tehlike" icon="x">
            Okunamadı
          </StatusBadge>
        )}
        <span className="dui-toolbar dui-ia-sag">
          {/* telefon/dar: dosya eylemleri ikona iner (m15-paket-820 · 390), ad aria-label'da */}
          <Button icon="refresh-cw" disabled={busy} onClick={onDegistir} label={`${ad} dosyasını değiştir`}>
            {ikon ? undefined : 'Değiştir'}
          </Button>
          <Button icon="x" disabled={busy} onClick={onKaldir} label={`${ad} dosyasını kaldır`}>
            {ikon ? undefined : 'Dosyayı kaldır'}
          </Button>
        </span>
      </div>
      {hata ? (
        <div role="alert">
          <NoticeCard kind="veri-yok" title={hata}>
            {/parola/i.test(hata) ? 'Parolayı Excel’de kaldırıp “Değiştir” ile yeniden seçin. ' : ''}
            Bu dosya pakete girmez.
          </NoticeCard>
        </div>
      ) : (
        children
      )}
    </section>
  )
}

function turSecenekleri(): SegmentOption<string>[] {
  return PAKET_TURLER.map((t) => ({ value: t, label: turKisa(t) }))
}

function GuvenMetni({ k }: { k: PaketKaynak }) {
  if (!k.tur || k.tur.puan === null) return null
  const belirsiz = k.tur.uymuyor || !k.tur.emin
  return <Num>{`%${fmtInt(k.tur.puan)}${belirsiz ? ' · belirsiz' : ' emin'}`}</Num>
}

function KaynakKarti({
  k,
  h,
  karar,
  types,
  ret,
  kuru,
  uygulandi,
  busy,
  turdeBaska = 0,
  kalemKaybi = null,
  onTur,
  onKarar,
  onEsleme,
  onKaldir,
  onTureDondur,
}: {
  k: PaketKaynak
  h: KaynakHali
  karar: Karar
  types: VeriTuru[]
  /** Tur 21-B: "Ayrı eşle" denmiş farklı sütunlu kaynak — türün listesine geri döndür */
  onTureDondur?: () => void
  ret: string | null
  kuru: SonucKaynak | null
  uygulandi: boolean
  busy: boolean
  /** Tur 21D: aynı türde pakete dahil BAŞKA kaynak sayısı */
  turdeBaska?: number
  /** Tur 31F: tek kaynaklı türün kalem kaybı önizlemesi (tür kartı yok) */
  kalemKaybi?: KalemKaybi | null
  onTur: (t: string) => void
  onKarar: (d: Partial<Karar>) => void
  onEsleme: () => void
  onKaldir: () => void
}) {
  void types
  const atlandi = !h.dahil && !uygulandi && k.durum !== 'hata'
  const tone = ret ? 'tehlike' : h.dahil && h.bekleyen.length ? 'uyari' : undefined
  return (
    <div
      id={kartId(k.kaynak)}
      data-testid="paket-kaynak"
      data-kaynak={k.kaynak}
      data-durum={uygulandi ? 'uygulandi' : !h.dahil ? 'atlandi' : h.bekleyen.length ? 'onay_bekler' : 'hazir'}
    >
      <Card
        tone={tone}
        title={
          <>
            {kaynakAdi(k)}{' '}
            <span className="dui-card__sub">
              <Num>{`${fmtInt(k.sayfaSayisi)} sayfadan ${fmtInt(k.sayfaSirasi)}.`}</Num>
            </span>{' '}
            <DurumRozeti k={k} h={h} uygulandi={uygulandi} ret={ret} />
          </>
        }
        right={
          <span className="dui-toolbar">
            {onTureDondur && <Button icon="undo-2" disabled={busy || uygulandi} onClick={onTureDondur} label={`${k.dosya} türe döndür`} />}
            <Button icon="x" disabled={busy || uygulandi} onClick={onKaldir} aria-label={`${kaynakAdi(k)} kaynağını kaldır`}>
              Kaldır
            </Button>
          </span>
        }
      >
        {atlandi ? (
          <span className="dui-stack dui-ia-ara-2">
            <span>{(k.nedenler[0] ?? 'Atlandı').replace(/ · isterseniz türünü seçip pakete katın$/, '')}. Dahil etmek için tür seçin.</span>
            <Segmented<string> label={`${kaynakAdi(k)} veri türü`} options={turSecenekleri()} value="" onChange={onTur} busy={busy} />
          </span>
        ) : (
          <>
            <span className="dui-toolbar">
              <Segmented<string> label={`${kaynakAdi(k)} veri türü`} options={turSecenekleri()} value={h.tur ?? ''} onChange={onTur} busy={busy || uygulandi} />
              {karar.turSecildi && k.tur && h.tur !== k.tur.veriTuru ? (
                <span className="dui-card__sub">Tür sizin seçiminiz · {turKisa(h.tur)}</span>
              ) : (
                <GuvenMetni k={k} />
              )}
            </span>
            {k.tur?.kanit[0] && <span className="dui-card__sub">{k.tur.kanit[0]}</span>}
            <KaynakAyrinti
              k={k}
              h={h}
              karar={karar}
              kuru={kuru}
              ret={ret}
              busy={busy || uygulandi}
              turdeBaska={turdeBaska}
              kalemKaybi={kalemKaybi}
              onKarar={onKarar}
              onEsleme={onEsleme}
            />
          </>
        )}
      </Card>
    </div>
  )
}

/** Kartın karar gövdesi (masaüstü kart + telefon alt sayfası aynı parçayı kullanır). */
function KaynakAyrinti({
  k,
  h,
  karar,
  kuru,
  ret,
  busy,
  turdeBaska = 0,
  kalemKaybi = null,
  onKarar,
  onEsleme,
}: {
  k: PaketKaynak
  h: KaynakHali
  karar: Karar
  kuru: SonucKaynak | null
  ret: string | null
  busy: boolean
  /** Tur 21D (DENETIM-22 K1): aynı türde pakete dahil BAŞKA kaynak sayısı */
  turdeBaska?: number
  /** Tur 31F: tek kaynaklı türün kalem kaybı önizlemesi */
  kalemKaybi?: KalemKaybi | null
  onKarar: (d: Partial<Karar>) => void
  onEsleme: () => void
}) {
  // Tur 53 P2: devredilen içe aktarma yetkilisinde "tümünü yaz" kilitli + neden
  const replaceKilit = useReplaceKilidi()
  if (!h.dahil && k.durum !== 'hata') return null
  const belirsiz = h.bekleyen.find((b) => b === 'Veri türü belirsiz' || b === 'Veri türü seçilmedi')
  const adaylar = (k.tur?.adaylar ?? []).filter((a) => a.puan !== null).slice(0, 3)
  const sutun = k.esleme?.sutunSayisi ?? 0
  const eslenen = Object.keys(h.mapping).length
  return (
    <>
      {belirsiz && adaylar.length > 1 && (
        <span className="dui-toolbar">
          <span className="dui-card__sub">Adaylar:</span>
          {adaylar.map((a) => (
            <span key={a.veriTuru} className="dui-chip">
              <Num>{`${turKisa(a.veriTuru)} %${fmtInt(a.puan)}`}</Num>
            </span>
          ))}
        </span>
      )}
      {belirsiz && (
        <NoticeCard kind="kismi" title={belirsiz}>
          tür seçin
        </NoticeCard>
      )}
      {karar.yukleniyor && <Skeleton layout="cumle" label="Eşleme önerisi yükleniyor" />}
      {h.eksik.length > 0 && !karar.yukleniyor && (
        <NoticeCard kind="kismi" title={`Zorunlu alan eşlenmedi: ${h.eksik.join(', ')}`}>
          <Button icon="columns-3" disabled={busy} onClick={onEsleme}>
            Eşlemeyi aç
          </Button>
        </NoticeCard>
      )}
      {k.baslikBelirsiz && !karar.eslemeAcildi && (
        <NoticeCard kind="kismi" title="İlk satırın başlık mı veri mi olduğu belirsiz">
          Başlıklı okundu; eşlemeyi açıp doğrulayın.
        </NoticeCard>
      )}
      {k.kapi && k.kapi.uyarilar.length > 0 && karar.mapping === null && h.tur === k.esleme?.veriTuru && (
        <KapiKarti kapi={k.kapi} gerekce={karar.gerekce} onGerekce={(v) => onKarar({ gerekce: v })} onEslemeyiAc={onEsleme} />
      )}
      {karar.mode === 'replace' && (
        <NoticeCard kind="kismi" title="Tümünü yaz: bu dosyadaki firmaların kayıtları silinip yeniden yazılır">
          <span className="dui-stack dui-ia-ara-6">
            {kuru?.silinen ? (
              <span data-testid="replace-sayi">
                {kuru.silinen.firmalar.length ? `${kuru.silinen.firmalar.join(', ')} ` : ''}
                {turKisa(h.tur).toLocaleLowerCase('tr')} kayıtları silinip bu dosyayla yeniden yazılır:{' '}
                {silinenMetni(kuru.silinen, (n) => fmtInt(n) ?? String(n))} silinecek
                {kuru.eklenen !== null ? `, ${fmtInt((kuru.eklenen ?? 0) + (kuru.guncellenen ?? 0))} yazılacak` : ''}.
              </span>
            ) : (
              <span>Silinecek sayıyı “Önce dene” gösterir; “Paketi uygula” da uygulamadan önce sayıları bir pencerede sorar.</span>
            )}
            <Checkbox
              label="Anladım, silip yeniden yaz"
              checked={karar.replaceOnay}
              disabled={busy}
              onChange={(e) => onKarar({ replaceOnay: e.target.checked })}
            />
            {!karar.replaceOnay && ret && <span role="alert">Onay verilmedi.</span>}
          </span>
        </NoticeCard>
      )}
      {karar.mode === 'replace' && turdeBaska > 0 && (
        <NoticeCard kind="kismi" title={`Bu türde pakette ${fmtInt(turdeBaska)} dosya daha var`}>
          <span data-testid="replace-turde-baska">
            Tümünü yaz önce çalışır ve bu dosyadaki firmaların kayıtlarını siler. Diğer dosyalardaki aynı kayıtlar
            “veritabanında” sayılıp atlanmaz, yeniden yazılır — hiçbir kayıt sessizce kaybolmaz. Türün önizlemesindeki
            “veritabanında” sayısı bu firmalar için geçerli değildir; kesin sayıyı “Önce dene” gösterir.
          </span>
        </NoticeCard>
      )}
      {/* Tur 31F (DENETIM-31E ORTA-2): tek kaynaklı türde (tek sipariş dosyası, çok sayfalı tek dosya) tür kartı yok —
          uyarı kaynak kartında; Tümünü yaz'da sayı replace kartındadır */}
      {karar.mode !== 'replace' && kalemKaybi && (kalemKaybi.kalem === null || kalemKaybi.kalem > 0) && (
        <KalemKaybiSatiri ad={kaynakAdi(k)} k={kalemKaybi} />
      )}
      {ret && (
        <span role="alert" className="dui-card__sub dui-ia-tehlike" data-testid="kart-ret">
          {ret}
        </span>
      )}
      {kuru && kuru.durum === 'uygulandi' && (
        <span className="dui-card__sub" data-testid="kart-kuru">
          Önce dene: <Num>{`+${fmtInt(kuru.eklenen) ?? '—'} · ~${fmtInt(kuru.guncellenen) ?? '—'} · atlanan ${fmtInt(kuru.atlanan) ?? '—'}`}</Num>
          {kuru.uyari ? ` · ${kuru.uyari}` : ''}
          {/* Tur 31F: tek kaynaklı türde kuru sayaç kesindir (2+ kaynakta her dosya ayrı denenir → tür kartı) */}
          {turdeBaska === 0 && kuru.kalemKaybi && kuru.kalemKaybi.kalem > 0 ? ` · ${kalemSayacMetni(kuru.kalemKaybi, true)}` : ''}
        </span>
      )}
      <span className="dui-toolbar dui-ia-ust-cizgi">
        <Num>{`${fmtInt(k.satir) ?? '—'} satır`}</Num>
        <Num>{`${fmtInt(eslenen)} / ${fmtInt(sutun)} sütun`}</Num>
        <span className="dui-card__sub">
          {karar.mapping !== null ? 'düzeltildi' : k.esleme?.kaynagi === 'profil' && k.esleme.profil?.ad ? `kayıtlı profil: ${k.esleme.profil.ad}` : 'öneri'}
        </span>
      </span>
      <span className="dui-toolbar">
        <span className="dui-card__sub">Yazma:</span>
        <span className="dui-ia-w200">
          <Select
            aria-label={`${kaynakAdi(k)} yazma biçimi`}
            options={replaceKilit ? MODLAR.map((m) => (m.value === 'replace' ? { ...m, disabled: true } : m)) : MODLAR}
            value={karar.mode}
            disabled={busy}
            onChange={(e) =>
              onKarar({
                mode: e.target.value === 'replace' && !replaceKilit ? 'replace' : 'merge',
                replaceOnay: false,
              })
            }
          />
        </span>
        {replaceKilit && (
          <span className="dui-card__sub" data-testid="replace-kilit">
            {replaceKilit}
          </span>
        )}
        {h.tur && h.eksik.length === 0 && (
          <span className="dui-ia-sag">
            <Button icon="columns-3" disabled={busy} onClick={onEsleme}>
              Eşlemeyi aç
            </Button>
          </span>
        )}
      </span>
    </>
  )
}

/** Telefon: kart yığını — ad · sayfa sırası · durum · dosya · tür + güven + satır · bekleyen neden; dokununca alt sayfa. */
function KaynakSatiri({ k, h, ret, uygulandi, onAc }: { k: PaketKaynak; h: KaynakHali; ret: string | null; uygulandi: boolean; onAc: () => void }) {
  const atlandi = !h.dahil && !uygulandi
  const neden = ret ?? h.bekleyen[0] ?? null
  return (
    <div
      id={kartId(k.kaynak)}
      data-testid="paket-kaynak"
      data-kaynak={k.kaynak}
      data-durum={uygulandi ? 'uygulandi' : atlandi ? 'atlandi' : h.bekleyen.length ? 'onay_bekler' : 'hazir'}
    >
      <Card tone={ret ? 'tehlike' : h.dahil && h.bekleyen.length ? 'uyari' : undefined} gap="tight">
        <TouchRow
          onOpen={onAc}
          tone={ret ? 'tehlike' : neden ? 'uyari' : 'notr'}
          primary={
            <>
              {kaynakAdi(k)} <Num>{`${fmtInt(k.sayfaSirasi)} / ${fmtInt(k.sayfaSayisi)}`}</Num> <DurumRozeti k={k} h={h} uygulandi={uygulandi} ret={ret} />
            </>
          }
          secondary={atlandi ? `${k.dosya} · ${(k.nedenler[0] ?? 'Atlandı').split(' — ')[0]}` : k.dosya}
          meta={
            atlandi ? undefined : (
              <>
                <Num>{`${turKisa(h.tur)}${k.tur?.puan !== null && k.tur?.puan !== undefined ? ` %${fmtInt(k.tur.puan)}` : ''} · ${fmtInt(k.satir) ?? '—'} satır`}</Num>
                {neden ? ` · ${neden}` : ''}
              </>
            )
          }
        />
      </Card>
    </div>
  )
}

function RetKutusu({ ret, paket, onGit }: { ret: Ret; paket: Paket | null; onGit: (id: string) => void }) {
  const ids = Object.keys(ret.kaynaklar)
  return (
    <div role="alert" data-testid="paket-ret">
      <NoticeCard kind="hata" title="Paket uygulanmadı · hiçbir şey yazılmadı">
        <span className="dui-stack dui-ia-ara-6">
          <span>{ids.length ? `Ön kontrol ${fmtInt(ids.length)} kaynakta durdu. Düzeltip yeniden deneyin.` : ret.mesaj}</span>
          {ids.length > 0 && <span className="dui-card__sub">{ret.mesaj}</span>}
          {ids.map((id) => {
            const k = paket?.kaynaklar.find((x) => x.kaynak === id)
            return (
              <span key={id}>
                {k ? `${kaynakAdi(k)}${k.sayfa ? '' : ` (${k.dosya})`}` : id} — {ret.kaynaklar[id]} ·{' '}
                <LinkButton onClick={() => onGit(id)}>Karta git</LinkButton>
              </span>
            )
          })}
        </span>
      </NoticeCard>
    </div>
  )
}

function KuruOzeti({ kuru }: { kuru: PaketSonuc }) {
  const ek = kuru.kaynaklar.reduce((s, k) => s + (k.eklenen ?? 0), 0)
  const gun = kuru.kaynaklar.reduce((s, k) => s + (k.guncellenen ?? 0), 0)
  const atl = kuru.kaynaklar.reduce((s, k) => s + (k.mukerrerAtlandi ?? 0), 0)
  // Tur 21-E (DENETIM-22B O1): sunucu kuru çalıştırmada her kaynağı AYRI dener (önceki dosyanın yazdığını görmez).
  // Aynı türde 2+ kaynak varsa eklenen/güncellenen ayrımı (ve motorun kendiliğinden atladığı birebir kayıtlar)
  // gerçeği tutmaz → ayrım gösterilmez, toplam "~" ile; mükerrer atlanacak sayı plandan gelir, kesindir.
  const turSay = new Map<string, number>()
  for (const k of kuru.kaynaklar) if (k.veriTuru) turSay.set(k.veriTuru, (turSay.get(k.veriTuru) ?? 0) + 1)
  const yaklasik = [...turSay.values()].some((n) => n > 1)
  // Tur 31F: tek kaynaklı türlerin kalem sayacı kesin; 2+ kaynaklı türde tür kartındaki önizleme geçerlidir
  const kalem = kuru.kaynaklar.reduce(
    (s, k) => s + (k.veriTuru && (turSay.get(k.veriTuru) ?? 0) === 1 && k.kalemKaybi ? k.kalemKaybi.kalem : 0),
    0,
  )
  return (
    <div role="status" data-testid="paket-kuru">
      <NoticeCard
        kind={kuru.ok && kuru.durum === 'tamam' ? 'gercek-sifir' : 'kismi'}
        title={
          yaklasik
            ? `Önce dene · yazılacak toplam ~${fmtInt(ek + gun)} · mükerrer atlanacak ${fmtInt(atl)} — hiçbir şey yazılmadı`
            : `Önce dene · ${fmtInt(ek)} kayıt eklenecek, ${fmtInt(gun)} güncellenecek — hiçbir şey yazılmadı`
        }
      >
        <span className="dui-toolbar">
          <span>{kuru.durum !== 'tamam' ? kuru.metin : 'Kaynak başına sayılar kartlarda.'}</span>
          {kalem > 0 && <span data-testid="paket-kuru-kalem">{`${fmtInt(kalem)} kalem dosyada yok, uygularsan silinecek.`}</span>}
          {yaklasik && (
            <Bilgi label="Önce dene: sayılar neden yaklaşık" title="Yaklaşık sayı">
              Önce dene her dosyayı ayrı dener; aynı türde önceki dosyanın yazdığını görmez. Bu yüzden eklenen / güncellenen ayrımı
              uygulamada kesinleşir; aynı kayıt birden çok dosyadaysa toplam da az farkla değişebilir. Mükerrer atlanacak sayı kesindir.
            </Bilgi>
          )}
        </span>
      </NoticeCard>
    </div>
  )
}

// ── Sonuç ───────────────────────────────────────────────────────────────────────────────────────

function SonucGorunumu({
  gecen,
  ilerleme = null,
  sayac,
  sonuc,
  geriAlinan,
  calisan,
  paket,
  types,
  telefon,
  canli,
  busy,
  onYuklemeler,
  onKalanlar,
  onDuzelt,
  onOnizleme,
  onYeniden,
  onYeni,
}: {
  /** uygulama sürerken geçen saniye */
  gecen: number
  /** Tur 35C: sunucunun ilerlemesi (null: okunamadı / henüz yok) */
  ilerleme?: PaketIlerleme | null
  /** tür kartı varken sıradaki dosya ve tür sayısı */
  sayac: { dosya: number; tur: number } | null
  sonuc: PaketSonuc | null
  /** Tur 20-D: yüklemesinden panoda satır kalmamış kaynaklar (geri alındı) — importRunId'leri boşaltılmış gelir */
  geriAlinan: Set<string>
  calisan: string[]
  paket: Paket | null
  types: VeriTuru[]
  telefon: boolean
  canli: boolean
  busy: boolean
  /** Geri alma tek yerde: Ayarlar › Veri bakımı › Yüklemeler */
  onYuklemeler: () => void
  onKalanlar: (ids: string[]) => void
  onDuzelt: (id: string) => void
  onOnizleme: () => void
  onYeniden: () => void
  onYeni: () => void
}) {
  void types
  const [yalnizSorunlu, setYalnizSorunlu] = useState(false)
  // uygulanıyor: sunucu kaynakları tek istekte sırayla yazar; ilerleme (işlenen / toplam) ayrıca okunur, sayılar sonuçta
  const satirlar: SonucKaynak[] =
    sonuc?.kaynaklar ??
    calisan.map((id, i) => {
      const k = paket?.kaynaklar.find((x) => x.kaynak === id)
      return {
        kaynak: id,
        dosya: k?.dosya ?? '',
        sayfa: k?.sayfa ?? null,
        veriTuru: null,
        sira: i + 1,
        mode: null,
        durum: 'yapilmadi',
        importRunId: null,
        eklenen: null,
        guncellenen: null,
        atlanan: null,
        hataSayisi: null,
        yedek: null,
        silinen: null,
        uyari: null,
        hata: null,
      }
    })
  const turu = (k: SonucKaynak) => k.veriTuru ?? null
  const uygulanan = satirlar.filter((k) => k.durum === 'uygulandi')
  const hatali = satirlar.find((k) => k.durum === 'hata') ?? null
  const kalan = satirlar.filter((k) => k.durum !== 'uygulandi')
  const toplam = satirlar.length
  let baslik: ReactNode
  if (!sonuc) {
    baslik = (
      <NoticeCard kind="bilgi" title={`Paket uygulanıyor · ${fmtInt(toplam)} kaynak`}>
        <span className="dui-stack dui-ia-ara-6">
          <StatusBadge kind="yukleniyor">kaynaklar sırayla yazılıyor</StatusBadge>
          <span data-testid="paket-sayac">
            {sayac ? (
              <>
                <Num>{fmtInt(sayac.dosya)}</Num> dosya · <Num>{fmtInt(sayac.tur)}</Num> tür yazılıyor
              </>
            ) : (
              <>
                <Num>{fmtInt(toplam)}</Num> kaynak yazılıyor
              </>
            )}{' '}
            · geçen süre <Num>{`${Math.floor(gecen / 60)}:${String(gecen % 60).padStart(2, '0')}`}</Num> · sayfayı kapatmayın · ikinci kez gönderilemez{' '}
            <Bilgi label="Uygulama süresi: dayanak">
              Sunucu kaynakları tek istekte sırayla yazar: önce her kaynağı denetler (ön denetim), sonra sırayla yazar. İlerleme sunucudan okunur; okunamazsa sayaç yalnız geçen süreyi sayar. 100 dosyalık paket birkaç dakika sürebilir.
              Sayfa kapanırsa sonuç bu ekranda görünmez. Her kaynak önce kendi yedeğini alır; sonuç Yükleme geçmişi’nde de görünür.
            </Bilgi>
          </span>
          {ilerleme && ilerleme.durum !== 'yok' && (
            <span className="dui-stack dui-ia-ara-1" data-testid="paket-ilerleme">
              <CoverageMeter pct={ilerlemeOzeti(ilerleme, fmtInt).yuzde} fullAt={100} showValue={false} label="İşlenen kaynak" />
              <span className="dui-card__sub">{ilerlemeOzeti(ilerleme, fmtInt).metin}</span>
            </span>
          )}
        </span>
      </NoticeCard>
    )
  } else if (sonuc.durum === 'yarim') {
    const sira = hatali ? satirlar.indexOf(hatali) + 1 : null
    baslik = (
      <Card tone="tehlike">
        <div role="alert" className="dui-stack dui-ia-ara-2">
          <strong>
            <Icon name="triangle-alert" /> Yarım paket · {fmtInt(toplam)} kaynaktan {fmtInt(uygulanan.length)}’i uygulandı
          </strong>
          <span>
            {sira !== null && hatali ? `${sira}. kaynak (${hatali.dosya}) hata verdi; ondan sonraki ${fmtInt(toplam - sira)} kaynak denenmedi. ` : ''}
            Uygulanan {fmtInt(uygulanan.length)} kaynak panoda; istemezseniz Geri al.
          </span>
          <span className="dui-toolbar">
            {canli && (
              <Button variant="primary" icon="refresh-cw" disabled={busy} onClick={() => onKalanlar(kalan.map((k) => k.kaynak))}>
                {`Kalanları yeniden dene (${fmtInt(kalan.length)} kaynak)`}
              </Button>
            )}
            {canli && hatali && (
              <Button icon="columns-3" disabled={busy} onClick={() => onDuzelt(hatali.kaynak)}>
                Hatalı kaynağı düzelt
              </Button>
            )}
            {uygulanan.length > 0 && (
              <Button icon="undo-2" disabled={busy} onClick={onYuklemeler} data-testid="yuklemelere-git">
                Yüklemeler’de geri al
              </Button>
            )}
          </span>
        </div>
      </Card>
    )
  } else if (sonuc.durum === 'hicbiri') {
    baslik = (
      <div role="alert">
        <NoticeCard kind="hata" title="Hiçbir kaynak uygulanmadı">
          <span className="dui-stack dui-ia-ara-2">
            <span>
              İlk kaynak{hatali ? ` (${hatali.sayfa ?? hatali.dosya})` : ''} hata verdi; sonraki {fmtInt(Math.max(0, toplam - 1))} kaynak denenmedi. Pano
              değişmedi, geri alınacak bir şey yok.
            </span>
            <span className="dui-toolbar">
              {canli && (
                <Button variant="primary" icon="refresh-cw" disabled={busy} onClick={onYeniden}>
                  Yeniden dene
                </Button>
              )}
              {canli && <Button onClick={onOnizleme}>Önizlemeye dön</Button>}
              {!canli && <Button onClick={onYeni}>Yeni yükleme</Button>}
            </span>
          </span>
        </NoticeCard>
      </div>
    )
  } else {
    const ek = uygulanan.reduce((s, k) => s + (k.eklenen ?? 0), 0)
    const gun = uygulanan.reduce((s, k) => s + (k.guncellenen ?? 0), 0)
    baslik = (
      <div role="status">
        <NoticeCard
          kind={sonuc.durum === 'tamam' ? 'gercek-sifir' : 'kismi'}
          title={`Paket uygulandı · ${fmtInt(uygulanan.length)} / ${fmtInt(toplam)} kaynak`}
        >
          <span className="dui-stack dui-ia-ara-2">
            <span>
              {fmtInt(ek)} kayıt eklendi, {fmtInt(gun)} güncellendi. Her kaynak ayrı geri alınabilir.
            </span>
            {sonuc.uyarilar.map((u) => (
              <span key={u.kaynak} data-testid="paket-uyari">
                <Icon name="triangle-alert" size={14} />{' '}
                {satirlar.find((k) => k.kaynak === u.kaynak)?.sayfa ?? satirlar.find((k) => k.kaynak === u.kaynak)?.dosya ?? u.kaynak}: {u.metin}
              </span>
            ))}
            <span>
              <Button icon="plus" onClick={onYeni}>
                Yeni yükleme
              </Button>
            </span>
          </span>
        </NoticeCard>
      </div>
    )
  }

  const durumRozet = (k: SonucKaynak) =>
    !sonuc ? (
      <StatusBadge kind="bos">Sırada</StatusBadge>
    ) : k.durum === 'uygulandi' ? (
      <StatusBadge kind={k.uyari ? 'uyari' : 'iyilesiyor'} icon={k.uyari ? 'triangle-alert' : 'check'}>
        Uygulandı
      </StatusBadge>
    ) : k.durum === 'hata' ? (
      <StatusBadge kind="tehlike" icon="x">
        Hata
      </StatusBadge>
    ) : (
      <StatusBadge kind="bos">Yapılmadı</StatusBadge>
    )
  const hataCumlesi = (k: SonucKaynak) =>
    k.hata ? `${k.hata.mesaj}${k.hata.http ? ` · HTTP ${k.hata.http}` : ''} · bu kaynaktan hiçbir kayıt yazılmadı` : null
  const yedekHucre = (k: SonucKaynak) =>
    k.durum === 'uygulandi' ? (
      <span className="dui-toolbar dui-ia-iki-uc">
        <span className="dui-card__sub">{k.yedek ? `Yedek ${k.yedek}` : 'yedek adı yok'}</span>
        {geriAlinan.has(k.kaynak) && <StatusBadge kind="bos">Geri alındı · panoda kaydı kalmadı</StatusBadge>}
      </span>
    ) : (
      <span className="dui-card__sub">{!sonuc ? 'bekliyor' : k.durum === 'hata' ? 'değişmedi' : 'denenmedi'}</span>
    )
  const sayi = (n: number | null, k: SonucKaynak) => (k.durum === 'uygulandi' ? <Num>{fmtInt(n) ?? '—'}</Num> : <span className="dui-card__sub">—</span>)
  // Tur 21-B: "N yazıldı · M mükerrer atlandı" (mükerrer seçimiyle uygulanan kaynakta; eski yanıtta alan yok → yazılmaz)
  const mukerrerMetni = (k: SonucKaynak) =>
    k.durum === 'uygulandi' && k.mukerrerAtlandi !== null && k.mukerrerAtlandi !== undefined
      ? `${fmtInt((k.eklenen ?? 0) + (k.guncellenen ?? 0))} yazıldı · ${fmtInt(k.mukerrerAtlandi)} mükerrer atlandı` +
        (k.mukerrerDosyaIci ? ` · ${fmtInt(k.mukerrerDosyaIci)} birebir aynı satır var, hepsi yazıldı` : '') +
        motorAtladi(k)
      : null
  // Tur 31F (DENETIM-31E ORTA-2): kaynağın kalem sayacı (dosyada karşılığı olmayan silinen kalem)
  const kalemMetni = (k: SonucKaynak) =>
    k.durum === 'uygulandi' && k.kalemKaybi && k.kalemKaybi.kalem > 0 ? kalemSayacMetni(k.kalemKaybi, sonuc?.dryRun === true) : null
  // Tur 47 G: mükerrer seçimi olmayan kaynakta da değişmeden aynı kalan teklif sayısı söylenir (atlanan sütunu bunu içerir)
  const aynenMetni = (k: SonucKaynak) =>
    k.durum === 'uygulandi' && (k.aynen ?? 0) > 0 ? `${fmtInt(k.aynen)} teklif değişmeden aynı kaldı (veritabanında birebir aynı)` : null
  const altMetin = (k: SonucKaynak) => [mukerrerMetni(k) ?? aynenMetni(k), kalemMetni(k)].filter(Boolean).join(' · ') || null
  // Tur 21-E (DENETIM-22B Ş1): "Atlanan" sütunu = mükerrer seçimiyle atlanan (boşaltılan satır) + içe aktarmanın kendi
  // atladıkları (veritabanında birebir aynı teklif, eksik zorunlu alan, numara çakışması). Fark ayrıca söylenir.
  // Tur 47 G: veritabanındakiyle birebir aynı teklif (değişmeden yeniden yazılan) ayrı söylenir — "atlandı" sayılmaz
  const motorAtladi = (k: SonucKaynak) => {
    const aynen = k.aynen ?? 0
    const n = (k.atlanan ?? 0) - (k.mukerrerAtlandi ?? 0) - aynen
    return (
      (aynen > 0 ? ` · ${fmtInt(aynen)} teklif değişmeden aynı kaldı (veritabanında birebir aynı)` : '') +
      (n > 0 ? ` · ${fmtInt(n)} satırı içe aktarma kendisi atladı (değişiklik yok ya da eksik / çakışan alan)` : '')
    )
  }
  const sorunluVar = satirlar.length > 8
  const gorunen = sorunluVar && yalnizSorunlu ? satirlar.filter((k) => k.durum !== 'uygulandi' || k.uyari) : satirlar

  return (
    <div className="dui-stack" data-testid="paket-sonuc" data-durum={sonuc?.durum ?? 'uygulaniyor'}>
      {baslik}
      {sonuc && !sonuc.dryRun && sonuc.durum !== 'yarim' && uygulanan.length > 0 && (
        <span className="dui-toolbar" data-testid="paket-geri-al-yeri">
          <span className="dui-card__sub">Geri alma tek yerde: Ayarlar › Veri bakımı › Yüklemeler · yalnız son yükleme</span>
          <Button icon="undo-2" disabled={busy} onClick={onYuklemeler} data-testid="yuklemelere-git">
            Yüklemeler’de geri al
          </Button>
        </span>
      )}
      {sorunluVar && <Checkbox label="Yalnız sorunlu" checked={yalnizSorunlu} onChange={(e) => setYalnizSorunlu(e.target.checked)} />}
      {telefon ? (
        <div className="dui-stack dui-ia-ara-2">
          {gorunen.map((k) => (
            <Card key={k.kaynak} gap="tight" tone={k.durum === 'hata' ? 'tehlike' : undefined}>
              <span className="dui-toolbar">
                <Num>{fmtInt(k.sira)}</Num>
                <strong>
                  {k.sayfa ?? 'Tek sayfa'} · {turKisa(turu(k))}
                </strong>
                {durumRozet(k)}
              </span>
              {k.durum === 'uygulandi' && <Num>{`+${fmtInt(k.eklenen) ?? '—'} · ~${fmtInt(k.guncellenen) ?? '—'} · atlanan ${fmtInt(k.atlanan) ?? '—'}`}</Num>}
              {altMetin(k) && <span className="dui-card__sub">{altMetin(k)}</span>}
              {k.durum === 'hata' && <span role="alert">{hataCumlesi(k)}</span>}
              {k.durum === 'yapilmadi' && sonuc && <span className="dui-card__sub">Önceki kaynak hata verdiği için denenmedi</span>}
              {k.uyari && <span className="dui-card__sub">{k.uyari}</span>}
              {k.durum === 'uygulandi' && yedekHucre(k)}
            </Card>
          ))}
        </div>
      ) : (
        <MiniTable
          tabloAdi="Paket sonucu"
          label="Paket sonucu"
          sayfaBoyu={20}
          head={['Sıra', 'Kaynak', 'Tür', 'Durum', 'Eklenen', 'Güncel.', 'Atlanan', 'Hata', 'Yedek']}
          turler={['sayi', 'metin', 'metin', 'durum', 'sayi', 'sayi', 'sayi', 'sayi', 'metin']}
          rows={gorunen.map((k) =>
            sonucSatiri({
              k,
              mukerrer: altMetin(k),
              tur: turKisa(turu(k) ?? paket?.kaynaklar.find((x) => x.kaynak === k.kaynak)?.tur?.veriTuru),
              rozet: durumRozet(k),
              sayi,
              hataCumlesi: hataCumlesi(k),
              uyari: k.uyari,
              yedek: yedekHucre(k),
            }),
          )}
        />
      )}
      {sonuc?.kimlik && (
        <span className="dui-card__sub">
          Paket kimliği <Num>{sonuc.kimlik}</Num>
        </span>
      )}
    </div>
  )
}

/** Paket sonucu satırı (MiniTable): hata/uyarı cümlesi kaynak hücresinin altında (eski ayrı satır yerine). */
function sonucSatiri({
  k,
  mukerrer,
  tur,
  rozet,
  sayi,
  hataCumlesi,
  uyari,
  yedek,
}: {
  k: SonucKaynak
  mukerrer: string | null
  tur: string
  rozet: ReactNode
  sayi: (n: number | null, k: SonucKaynak) => ReactNode
  hataCumlesi: string | null
  uyari: string | null
  yedek: ReactNode
}) {
  const not = hataCumlesi ?? uyari
  return {
    key: k.kaynak,
    ozellik: { 'data-testid': 'sonuc-satir', 'data-kaynak': k.kaynak, 'data-durum': k.durum },
    cells: [
      fmtInt(k.sira),
      <span key="k" className="dui-stack dui-ia-ara-0">
        <strong>{k.sayfa ?? 'Tek sayfa'}</strong>
        <span className="dui-card__sub">
          {k.dosya}
          {mukerrer ? ` · ${mukerrer}` : ''}
        </span>
        {not && (
          <span className={hataCumlesi ? 'dui-hucre-alt dui-hucre-alt--hata' : 'dui-hucre-alt'} role={hataCumlesi ? 'alert' : undefined}>
            {not}
          </span>
        )}
      </span>,
      tur,
      rozet,
      sayi(k.eklenen, k),
      sayi(k.guncellenen, k),
      sayi(k.atlanan, k),
      k.durum === 'hata' ? fmtInt(k.hataSayisi ?? 1) : sayi(k.hataSayisi, k),
      yedek,
    ],
  }
}

// ── Tur 21-B: tür kartı (Mesaj 17 şartnamesi; mevcut bileşenlerle) ─────────────────────────────────

const turKartId = (vt: string) => `paket-tur-${vt.replace(/[^\w-]/g, '_')}`
function esitEsleme(a: Record<string, number>, b: Record<string, number>): boolean {
  return JSON.stringify(Object.entries(a).sort()) === JSON.stringify(Object.entries(b).sort())
}
const oranMetni = (o: number) => `%${o.toLocaleString('tr-TR', { maximumFractionDigits: 1 })}`
const ORNEK_TURU: Record<string, string> = {
  dosyalar_arasi: 'dosyalar arası',
  veritabaninda: 'veritabanında var',
  dosya_ici: 'dosya içinde',
}

/** Tür başına TEK kart: ad · "N dosya · toplam satır" · durum · eşleme kaynağı; açılınca sade dosya listesi. */
function TurKarti({
  g,
  kaynaklar,
  haller,
  tk,
  ret,
  uygulanan,
  ayri,
  busy,
  telefon,
  onKarar,
  onEsleme,
  onKaldir,
  onAyri,
}: {
  g: PaketTur
  kaynaklar: PaketKaynak[]
  haller: Record<string, KaynakHali>
  tk: TurKarar
  ret: Ret | null
  uygulanan: Set<string>
  ayri: Set<string>
  busy: boolean
  telefon: boolean
  onKarar: (d: Partial<TurKarar>) => void
  onEsleme: () => void
  onKaldir: (kaynak: string) => void
  onAyri: (kaynak: string) => void
}) {
  const [liste, setListe] = useState(false)
  const [sorunlu, setSorunlu] = useState(false)
  const ad = turKisa(g.veriTuru)
  const uyeler = g.dosyalar.filter((d) => d.uyumlu)
  const uyeK = uyeler.flatMap((d) => kaynaklar.filter((k) => k.kaynak === d.kaynak))
  const farkliD = g.dosyalar.filter((d) => !d.uyumlu && !ayri.has(d.kaynak))
  const hs = uyeler.flatMap((d) => (haller[d.kaynak] ? [haller[d.kaynak]!] : []))
  const tumu = uyeler.length > 0 && uyeler.every((d) => uygulanan.has(d.kaynak))
  const retMetni = uyeler.map((d) => ret?.kaynaklar[d.kaynak]).find(Boolean) ?? null
  const bekleyen = [...new Set(hs.flatMap((h) => (h.dahil ? h.bekleyen : [])))]
  const eksik = [...new Set(hs.flatMap((h) => (h.dahil ? h.eksik : [])))]
  const belirsiz = !g.emin && !tk.turSecildi
  const baslik = uyeK.some((k) => k.baslikBelirsiz) && !tk.eslemeAcildi
  const kapiK = tk.mapping === null ? uyeK.find((k) => (k.kapi?.uyarilar.length ?? 0) > 0 && k.esleme?.veriTuru === g.veriTuru) : undefined
  const satir = uyeler.reduce((t, d) => t + (d.satir ?? 0), 0)
  // Tur 21C: türde 2+ dosya → "Tümünü yaz" kapalı. Sunucu aynı tür + ortak firmaya iki replace'i reddeder (sessiz veri
  // kaybı kuralı); tür kararı her dosyaya replace yayacağından seçenek kullanılamaz — sunucuya gitmeden kapatılır.
  const cokDosya = uyeler.length >= 2
  // Tur 53 P2: devredilen içe aktarma yetkilisinde "tümünü yaz" kilitli + neden (gizlenmez)
  const replaceKilit = useReplaceKilidi()
  const modlar = cokDosya || replaceKilit ? MODLAR.map((m) => (m.value === 'replace' ? { ...m, disabled: true } : m)) : MODLAR
  const kaynagi =
    tk.mapping !== null ? 'düzeltildi' : g.profil?.ad ? `kayıtlı profil: ${g.profil.ad}` : g.esleme?.kaynagi === 'profil' ? 'kayıtlı profil' : 'öneri'
  const oran = (id: string) => g.saglamaDosya.find((s) => s.kaynak === id)?.oran ?? null
  const sorunluMu = (d: TurDosya) => {
    const o = oran(d.kaynak)
    return d.durum !== 'hazir' || (o !== null && o < SAGLAMA_ESIK) || Boolean(ret?.kaynaklar[d.kaynak]) || (haller[d.kaynak]?.bekleyen.length ?? 0) > 0
  }
  const satirlar = g.dosyalar.filter((d) => !ayri.has(d.kaynak)).filter((d) => !sorunlu || sorunluMu(d))
  const rozet = tumu ? (
    <StatusBadge kind="iyilesiyor" icon="check">
      Uygulandı
    </StatusBadge>
  ) : retMetni ? (
    <StatusBadge kind="tehlike" icon="x">
      Ön kontrol
    </StatusBadge>
  ) : bekleyen.length ? (
    <StatusBadge kind="uyari" icon="triangle-alert">
      Onay bekliyor
    </StatusBadge>
  ) : (
    <StatusBadge kind="iyilesiyor" icon="check">
      Hazır
    </StatusBadge>
  )
  const dosyaRozeti = (d: TurDosya) =>
    uygulanan.has(d.kaynak) ? (
      <StatusBadge kind="iyilesiyor" icon="check">
        Uygulandı
      </StatusBadge>
    ) : !d.uyumlu ? (
      <StatusBadge kind="uyari">Sütunlar farklı</StatusBadge>
    ) : ret?.kaynaklar[d.kaynak] ? (
      <StatusBadge kind="tehlike" icon="x">
        Ön kontrol
      </StatusBadge>
    ) : (haller[d.kaynak]?.bekleyen.length ?? 0) > 0 ? (
      <StatusBadge kind="uyari">Onay bekliyor</StatusBadge>
    ) : (
      <StatusBadge kind="iyilesiyor">Hazır</StatusBadge>
    )
  const dosyaListesi = (
    <div className="dui-stack dui-ia-ara-6">
      <Checkbox label="Yalnız sorunlu" checked={sorunlu} onChange={(e) => setSorunlu(e.target.checked)} />
      {/* 100 dosyalık türde liste sınırlı yükseklikte kayar; telefonda tablo yerine satır yığını (alt sayfada) */}
      {telefon ? (
        <ul className="dui-stack dui-ia-liste dui-ia-liste--1">
          {satirlar.map((d) => {
            const o = oran(d.kaynak)
            return (
              <li key={d.kaynak} className="dui-toolbar dui-ia-tek-satir" data-testid="tur-dosya" data-kaynak={d.kaynak}>
                <span className="dui-stack dui-ia-esnek">
                  <span className="dui-truncate" title={d.ad}>
                    {d.ad}
                  </span>
                  <Num>{`${fmtInt(d.satir) ?? '—'} satır${o === null ? '' : ` · ${oranMetni(o)}`}`}</Num>
                </span>
                {dosyaRozeti(d)}
                <Button icon="x" disabled={busy || uygulanan.has(d.kaynak)} onClick={() => onKaldir(d.kaynak)} label={`${d.ad} dosyasını türden kaldır`} />
              </li>
            )
          })}
        </ul>
      ) : (
        <MiniTable
          tabloAdi={`${ad} dosyaları`}
          label={`${ad} dosyaları`}
          sayfaBoyu={20}
          head={['Dosya', 'Satır', 'Sağlama', 'Durum', '']}
          turler={['metin', 'sayi', 'sayi', 'durum', 'durum']}
          rows={satirlar.map((d) => {
            const o = oran(d.kaynak)
            return {
              key: d.kaynak,
              ozellik: { 'data-testid': 'tur-dosya', 'data-kaynak': d.kaynak },
              cells: [
                <span key="d">
                  {d.ad}
                  {d.sayfa ? <span className="dui-card__sub">{` › ${d.sayfa}`}</span> : null}
                </span>,
                fmtInt(d.satir) ?? '—',
                o === null ? '—' : oranMetni(o),
                dosyaRozeti(d),
                <Button key="x" icon="x" disabled={busy || uygulanan.has(d.kaynak)} onClick={() => onKaldir(d.kaynak)} label={`${d.ad} dosyasını türden kaldır`} />,
              ],
            }
          })}
        />
      )}
    </div>
  )
  return (
    <div
      id={turKartId(g.veriTuru)}
      data-testid="paket-tur"
      data-tur={g.veriTuru}
      data-uyeler={uyeler.map((d) => d.kaynak).join(' ')}
      data-durum={tumu ? 'uygulandi' : bekleyen.length ? 'onay_bekler' : 'hazir'}
    >
      <Card
        tone={retMetni ? 'tehlike' : !tumu && bekleyen.length ? 'uyari' : undefined}
        title={
          <>
            {ad} <Num>{`${fmtInt(uyeler.length)} dosya · ${fmtInt(g.toplamSatir ?? satir)} satır`}</Num> {rozet}
          </>
        }
        right={
          <Button icon="columns-3" disabled={busy || tumu} onClick={onEsleme}>
            Eşlemeyi düzelt
          </Button>
        }
      >
        <span className="dui-toolbar">
          {g.guven !== null && <Num>{`%${fmtInt(g.guven)}${g.emin ? ' emin' : tk.turSecildi ? ' · onayınızla' : ' · belirsiz'}`}</Num>}
          <span className="dui-card__sub">{kaynagi}</span>
          <span className="dui-card__sub">Yazma:</span>
          <span className="dui-ia-w200">
            <Select
              aria-label={`${ad} yazma biçimi`}
              options={modlar}
              value={tk.mode}
              disabled={busy || tumu}
              onChange={(e) =>
                onKarar({
                  mode: e.target.value === 'replace' && !cokDosya && !replaceKilit ? 'replace' : 'merge',
                  replaceOnay: false,
                })
              }
            />
            {replaceKilit && (
              <span className="dui-card__sub" data-testid="replace-kilit">
                {replaceKilit}
              </span>
            )}
          </span>
          {cokDosya && (
            <Bilgi label={`${ad}: Tümünü yaz neden kapalı`} title="Tümünü yaz kapalı" testId="tur-replace-kapali">
              Birden çok dosyada ‘ekle / güncelle’ kullanılır; ‘tümünü yaz’ firmanın verisini siler ve her dosya için yeniden yazar.
            </Bilgi>
          )}
          <Bilgi label={`${ad}: tek eşleme`} title="Tek eşleme">
            Bu türün sütunları aynı {fmtInt(uyeler.length)} dosyası tek eşlemeyle yazılır; her dosya yine ayrı yükleme kaydıdır ve ayrı geri alınır. Sütunları
            farklı dosya türe sessizce katılmaz: çıkarılır ya da ayrı eşlenir.
          </Bilgi>
        </span>
        {belirsiz && (
          <NoticeCard kind="kismi" title="Veri türü belirsiz">
            <Button disabled={busy} onClick={() => onKarar({ turSecildi: true })}>
              {`${ad} olarak onayla`}
            </Button>
          </NoticeCard>
        )}
        {eksik.length > 0 && (
          <NoticeCard kind="kismi" title={`Zorunlu alan eşlenmedi: ${eksik.join(', ')}`}>
            <Button icon="columns-3" disabled={busy} onClick={onEsleme}>
              Eşlemeyi aç
            </Button>
          </NoticeCard>
        )}
        {baslik && (
          <NoticeCard kind="kismi" title="İlk satırın başlık mı veri mi olduğu belirsiz">
            Eşlemeyi açıp doğrulayın.
          </NoticeCard>
        )}
        {kapiK?.kapi && <KapiKarti kapi={kapiK.kapi} gerekce={tk.gerekce} onGerekce={(v) => onKarar({ gerekce: v })} onEslemeyiAc={onEsleme} />}
        {tk.mode === 'replace' && (
          <NoticeCard kind="kismi" title="Tümünü yaz: bu dosyalardaki firmaların kayıtları silinip yeniden yazılır">
            <Checkbox
              label="Anladım, silip yeniden yaz"
              checked={tk.replaceOnay}
              disabled={busy}
              onChange={(e) => onKarar({ replaceOnay: e.target.checked })}
            />
          </NoticeCard>
        )}
        {retMetni && (
          <span role="alert" className="dui-card__sub dui-ia-tehlike" data-testid="kart-ret">
            {retMetni}
          </span>
        )}
        {g.mukerrer && (
          <MukerrerBlogu
            ad={ad}
            m={g.mukerrer}
            secim={tk.mukerrerSecim ?? VARSAYILAN_MUKERRER}
            replace={tk.mode === 'replace'}
            busy={busy || tumu}
            onSecim={(v) => onKarar({ mukerrerSecim: v })}
          />
        )}
        {/* Tur 31E: atla seçiminde kalem silinmez (uyarı yok); tür kartında Tümünü yaz kapalı (21C) */}
        {g.kalemKaybi && (g.kalemKaybi.kalem === null || g.kalemKaybi.kalem > 0) && (tk.mukerrerSecim ?? VARSAYILAN_MUKERRER) !== 'atla' && (
          <KalemKaybiSatiri ad={ad} k={g.kalemKaybi} />
        )}
        {farkliD.map((d) => (
          <span key={d.kaynak} className="dui-toolbar" data-testid="tur-farkli" data-kaynak={d.kaynak}>
            <Icon name="triangle-alert" size={14} className="dui-muted-icon" />
            <span>
              <strong>{d.ad}</strong>
              {d.sayfa ? ` › ${d.sayfa}` : ''} · {d.neden ?? 'Sütunlar farklı'} · pakete girmez
            </span>
            <span className="dui-toolbar dui-ia-sag">
              <Button disabled={busy} onClick={() => onKaldir(d.kaynak)}>
                Çıkar
              </Button>
              <Button icon="columns-3" disabled={busy} onClick={() => onAyri(d.kaynak)}>
                Ayrı eşle
              </Button>
            </span>
          </span>
        ))}
        <span className="dui-toolbar dui-ia-ust-cizgi">
          <Button icon={liste && !telefon ? 'chevron-up' : 'chevron-down'} aria-expanded={liste} onClick={() => setListe((x) => !x)}>
            {liste && !telefon ? 'Dosyaları gizle' : `Dosyaları göster (${fmtInt(g.dosyalar.filter((d) => !ayri.has(d.kaynak)).length)})`}
          </Button>
        </span>
        {liste && !telefon && dosyaListesi}
      </Card>
      {liste && telefon && (
        <Dialog open title={`${ad} · dosyalar`} onClose={() => setListe(false)} actions={<Button onClick={() => setListe(false)}>Kapat</Button>}>
          {dosyaListesi}
        </Dialog>
      )}
    </div>
  )
}

/** Mükerrer satır özeti: üç sayı (kesin / olası iki ifade), 3 örnek + "başka örnek", seçim Atla · Güncelle · Hepsini yaz. */
/** Tur 31F: kaynak sayacı metni — "N kalem dosyada yok, silindi/silinecek (M sipariş: örnek)". */
function kalemSayacMetni(k: { kalem: number; siparis: number; ornekler: string[] }, kuru: boolean): string {
  return `${fmtInt(k.kalem)} kalem dosyada yok, ${kuru ? 'silinecek' : 'silindi'} (${fmtInt(k.siparis)} sipariş${k.ornekler.length ? `: ${k.ornekler.join(', ')}` : ''})`
}

/** Tur 31E/31F: tek satır turuncu uyarı + (i) — güncelle/hepsi seçiminde dosyada karşılığı olmayan silinecek kalem.
 *  Kimlik tabanlı (ürün, ürün yoksa sıra); kaynağı veritabanı ya da paketin önceki dosyası; null = ölçülemedi. */
function KalemKaybiSatiri({ ad, k }: { ad: string; k: KalemKaybi }) {
  const dayanak = (
    <Bilgi label={`${ad} dosyada olmayan kalem: dayanak`} title="Dosyadaki sipariş = siparişin tam hâli">
      Her dosya ayrı yüklenir: sipariş her dosyada önceki kalemlerini silip o dosyadakileri yazar. Önceki kalem veritabanındaki ya da paketin önceki
      dosyasındaki kalemdir; bu dosyada karşılığı (aynı ürün, ürün yoksa aynı sıra) olmayan her önceki kalem sayılır. Kalemleri birden çok dosyaya
      bölünmüş siparişte yalnız son dosyadaki kalemler kalır
      {(k.bolunmusKalem ?? 0) > 0 ? ` (${fmtInt(k.bolunmusKalem)} kalem önceki dosyadan silinir: ${k.bolunmusOrnekler.join(', ')})` : ''}. Aynı kalemler
      yeniden gelirse ya da yalnız içerik değişirse uyarı çıkmaz. Atla seçilirse veritabanındaki ve önceki dosyadaki sipariş yerinde kalır, kalem
      silinmez.
    </Bilgi>
  )
  if (k.kalem === null) {
    return (
      <div data-testid="tur-kalem-kaybi">
        <NoticeCard kind="kismi" title="Dosyada olmayan kalem ölçülemedi: veritabanı okunamadı · sayı uygulama sonucunda görünür" action={dayanak} />
      </div>
    )
  }
  const nerede = [
    (k.veritabaniSiparis ?? 0) > 0 ? `veritabanında ${fmtInt(k.veritabaniSiparis)}` : '',
    (k.bolunmusSiparis ?? 0) > 0 ? `paketin önceki dosyasında ${fmtInt(k.bolunmusSiparis)}` : '',
  ].filter(Boolean)
  const ornek = k.ornekler.length ? ` · ${k.ornekler.join(', ')}` : ''
  return (
    <div data-testid="tur-kalem-kaybi">
      <NoticeCard
        kind="kismi"
        title={`${fmtInt(k.siparis)} siparişin ${fmtInt(k.kalem)} kalemi dosyada yok: uygularsan silinecek${nerede.length ? ` (${nerede.join(', ')} sipariş)` : ''}${ornek}`}
        action={dayanak}
      />
    </div>
  )
}

function MukerrerBlogu({
  ad,
  m,
  secim,
  replace,
  busy,
  onSecim,
}: {
  ad: string
  m: Mukerrer
  secim: MukerrerSecim
  replace: boolean
  busy: boolean
  onSecim: (v: MukerrerSecim) => void
}) {
  const [hepsi, setHepsi] = useState(false)
  const n = (x: number | null) => fmtInt(x) ?? '—'
  const yok = (m.dosyalarArasi ?? 0) + (m.veritabaninda ?? 0) + (m.dosyaIci ?? 0) === 0
  const ornekler = hepsi ? m.ornekler : m.ornekler.slice(0, 3)
  return (
    <section className="dui-stack dui-ia-ara-6 dui-ia-ust-cizgi" data-testid="tur-mukerrer">
      <span className="dui-toolbar">
        <strong>Mükerrer</strong>
        <span className="dui-card__sub">{m.kimlikVar ? 'kesin tekrar (kimlikten)' : 'olası mükerrer (kimlik yok, birebir satır)'}</span>
        <Bilgi label={`${ad} mükerrer: dayanak`} title="Mükerrer satır">
          Kesin: kimlik (ör. firma + sipariş no) eşlendi, aynı kayıt sayılır. Olası: kimlik eşlenmedi, birebir aynı satır aranır; veritabanıyla
          karşılaştırılamaz. Güncelle (varsayılan): son gelen kazanır, veritabanındaki kayıt güncellenir. Atla: ilk görülen kalır, veritabanındaki
          kayıt güncellenmez. Hepsini yaz: hiçbir satır atlanmaz. Dosya içinde birebir aynı satırlar hiçbir seçimde atlanmaz (aynı kalem iki kez
          sipariş edilmiş olabilir); sayılır ve uyarı olarak gösterilir. Hiçbir satır sessizce silinmez.
        </Bilgi>
      </span>
      {yok ? (
        <span className="dui-card__sub">Tekrar eden satır bulunmadı.</span>
      ) : (
        <>
          <span>
            dosyalar arasında <Num>{n(m.dosyalarArasi)}</Num> ·{' '}
            {m.veritabaninda === null ? (
              'veritabanı karşılaştırılamadı'
            ) : (
              <>
                veritabanında <Num>{n(m.veritabaninda)}</Num>
              </>
            )}{' '}
            · dosya içinde <Num>{n(m.dosyaIci)}</Num>
          </span>
          {ornekler.length > 0 && (
            <ul className="dui-stack dui-ia-liste">
              {ornekler.map((o, i) => (
                <li key={`${o.kaynak}-${o.satir}-${i}`} className="dui-card__sub" data-testid="mukerrer-ornek">
                  {o.dosya}
                  {o.sayfa ? ` › ${o.sayfa}` : ''} · satır {n(o.satir)}
                  {o.tur ? ` · ${ORNEK_TURU[o.tur] ?? o.tur}` : ''}
                </li>
              ))}
            </ul>
          )}
          {!hepsi && m.ornekler.length > 3 && <LinkButton onClick={() => setHepsi(true)}>başka örnek</LinkButton>}
          <Segmented<MukerrerSecim> label={`${ad} mükerrer seçimi`} options={MUKERRER_SECIMLERI} value={secim} onChange={onSecim} busy={busy} />
          {/* Tur 21D Ş1: seçime göre dürüst sonuç (tümünü yaz kipinde aşağıdaki not geçerli) */}
          {!replace && (m.veritabaninda ?? 0) > 0 && (
            <span className="dui-card__sub" data-testid="tur-mukerrer-db">
              {secim === 'atla'
                ? `${n(m.veritabaninda)} kayıt atlanacak (güncellenmez)`
                : `veritabanında ${n(m.veritabaninda)} kayıt güncellenecek`}
            </span>
          )}
          {/* Tur 21D Ş2 (KAPI): dosya içi birebir aynı satır atlanmaz — yalnız uyarı */}
          {(m.dosyaIci ?? 0) > 0 && (
            <span className="dui-card__sub" data-tone="uyari" data-testid="tur-mukerrer-dosya-ici">
              {`${n(m.dosyaIci)} birebir aynı satır var, hepsi yazılır`}
            </span>
          )}
          {replace && secim !== 'hepsi' && (
            <span className="dui-card__sub" data-testid="tur-mukerrer-not">
              Tümünü yaz kipinde veritabanındaki tekrarlar atlanmaz: eski kayıtlar silinip bu dosyalarla yeniden yazılır.
            </span>
          )}
        </>
      )}
    </section>
  )
}

/** Eşleme ekranında türün birleşik sağlaması: üst satır + katlanır dosya bazlı liste (kayan dosya öne çıkar). */
function TurSaglama({ g, sih, degisti }: { g: PaketTur; sih: ReturnType<typeof parseSihirbaz>; degisti: boolean }) {
  const [acik, setAcik] = useState(false)
  const o = sih ? saglamaOzeti(sih, degisti ? 'degisti' : 'guncel') : null
  const liste: SaglamaDosya[] = [...g.saglamaDosya].sort((a, b) => (a.oran ?? Number.POSITIVE_INFINITY) - (b.oran ?? Number.POSITIVE_INFINITY))
  const kayan = liste.filter((d) => d.oran !== null && d.oran < SAGLAMA_ESIK).length
  return (
    <section className="dui-stack dui-ia-ara-6" data-testid="tur-saglama">
      <span className="dui-toolbar">
        <strong>Birleşik sağlama</strong>
        <span data-tone={o?.ton === 'uyari' ? 'uyari' : undefined}>{o ? o.metin : 'Sağlama: veri yok'}</span>
        {kayan > 0 && (
          <span className="dui-card__sub">
            <Num>{fmtInt(kayan)}</Num> dosyada kayma
          </span>
        )}
        <Bilgi label="Birleşik sağlama: dayanak" title="Birleşik sağlama">
          Türün tüm dosyaları birlikte hesaplanır (önerilen eşlemeyle). Dosya bazlı oran her dosyanın kendi çarpım tutma oranıdır; %{SAGLAMA_ESIK} altı
          işaretlenir. Tek dosyadaki sorun türü durdurmaz, o dosyayı işaretler.
        </Bilgi>
      </span>
      {liste.length > 0 && (
        <span>
          <Button icon={acik ? 'chevron-up' : 'chevron-down'} aria-expanded={acik} onClick={() => setAcik((x) => !x)}>
            {`Dosya bazlı sağlama (${fmtInt(liste.length)})`}
          </Button>
        </span>
      )}
      {acik && (
        <ul className="dui-stack dui-ia-liste">
          {liste.map((d) => {
            const uyari = d.oran !== null && d.oran < SAGLAMA_ESIK
            return (
              <li key={d.kaynak} className="dui-toolbar" data-testid="saglama-dosya" data-tone={uyari ? 'uyari' : undefined}>
                {uyari && <Icon name="triangle-alert" size={14} />}
                <span>{d.dosya}</span>
                <Num>{d.oran === null ? '—' : oranMetni(d.oran)}</Num>
                {uyari ? (
                  <span className="dui-card__sub">sütun kaymış olabilir</span>
                ) : d.oran === null && d.neden ? (
                  <span className="dui-card__sub">{d.neden}</span>
                ) : null}
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
