/**
 * İçeri Aktar (mesaj2 iceri-aktar-sihirbaz · mesaj3 iceri-aktar-evrensel / iceri-aktar-yapistir / zenginlestirme-once-dene).
 * Tek sihirbaz, iki kaynak (dosya · panodan yapıştır), iki tür (tam kayıt · zenginleştirme):
 *   1 Kaynak → 2 Eşleme → 3 Önce dene (kuru çalıştırma: veri YAZILMAZ) → 4 Sonuç (uygula: önce yedek).
 * Evrensel sütun: eşlenmeyen dolu sütun ATILMAZ, serbest alan olarak saklanır (store_unmapped=true).
 * Kısmi içe aktarma B: hatalı satır atlanır, kalanı yazılır — uyarı ZORUNLU ve görünür; uygulamadan önce ayrıca onaylanır.
 * Yalnız yönetici (App.tsx RequireAdmin + sunucu require_admin).
 */
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from 'react'
import type { UseQueryResult } from '@tanstack/react-query'
import { buildUrl } from '../api/client'
import { useApiGet } from '../api/query'
import { errorText } from '../components/ErrorBox'
import { useReplaceKilidi } from '../auth/yetki'
import {
  Bilgi,
  Button,
  Card,
  Checkbox,
  Chip,
  CoverageMeter,
  Dialog,
  DialogPoint,
  DragItem,
  DropArea,
  DropZone,
  Field,
  FillMeter,
  Icon,
  InfoTip,
  Input,
  LinkButton,
  Metric,
  EmptyState,
  NoticeCard,
  PageFrame,
  Tabs,
  Num,
  SearchSelect,
  Segmented,
  MiniTable,
  Select,
  StatusBadge,
  Stepper,
  TextArea,
  TextInput,
  UndoNotice,
  fmtInt,
  katla,
  fmtPct,
  useMedia,
  MQ_PHONE,
  MQ_TABLET_DOWN,
  type SearchOption,
  type SelectOption,
  YapisikPanel,
} from '../ui'
import { useSearchParams } from 'react-router'
import { QueryBlock, ResultNote, SecHead } from './yonetim/durum'
import { FiltreliDataTable } from './satinalma/tabloFiltreBag'
import { YuklemeGecmisi, type PanoRender } from './iceriAktar/YuklemeGecmisi'
import { SendError, arr, fmtBytes, fmtTs, num, obj, useInvalidateData, useSend } from './yonetim/istek'
import {
  BAGLANTI_ALANLARI,
  BAGLANTI_KAYIP,
  SERBEST_SAKLAYAN,
  SIPARIS_ALAN_ACAR,
  TUR_KARTLARI,
  alanEtiketi,
  eskiKaynakEtiketi,
  guncelTur,
  kararEtiketi,
  turEtiketi,
  zenTurEtiketi,
} from './iceriAktar/etiketler'
import { AdayTablosu, DosyaKartlari, IlkSatirSorusu, KapiKarti, KontrolSatiri, OkumaDurumu, OkumaOzeti, ProfilSeridi, SeviyeKanit, TurOnerisiKarti, TurUymuyorKarti, ilkSatirSorusuBekliyor, type DosyaKarti } from './iceriAktar/AkilliParcalar'
import { parolaMi, reddedilenler, tanimaOnerileri, type AlanTanima } from './iceriAktar/akilli'
import {
  ANAHTARLAR,
  enUyanTur,
  hataliSatir,
  invertMapping,
  atlananBilinmiyor,
  aynenYazilan,
  gercekAtlanan,
  okunamayanHucre,
  zenginYazilmayan,
  parseDataTypes,
  parsePreview,
  parseSablonlar,
  parseSonuc,
  parseZengin,
  toMapping,
  alanKaynagi,
  type Alan,
  type Onizleme,
  type Sablon,
  type SupheliEsleme,
  type Sonuc,
  type VeriTuru,
  type Zengin,
} from './iceriAktar/veri'
import { IndirDugmesi } from '../components/IndirmeBildirimi'
import { PaketAkisi, kayitliSonuc } from './iceriAktar/PaketAkisi'
import { DosyaIzgarasi, KritikOnay, SaglamaBlogu, SaglamaSatiri, SutunKarti, YerDegistirmeOnerisi, kartOzeti } from './iceriAktar/EslemeSihirbazi'
import { AlanlarListesi, IzgaraEsleme, ZorunluSerit } from './iceriAktar/IzgaraEsleme'
import { KAYNAK_GRUPLARI, kalanBeklenen, type PaketOrnek } from './iceriAktar/izgaraKurallari'
import { kritikOtomatik, saglamaDurumu, sutunHarfi, sutunSuphesi } from './iceriAktar/sihirbaz'

const ADIMLAR = ['Kaynak', 'Veri türü', 'Eşleme', 'Önce dene', 'Sonuç']
type Tur = 'tam' | 'zengin'
/** Dosya kaynağı: `file` önizlenen baytların bellekteki KOPYASI (önizleme ve uygulama aynı baytı gönderir); `orijinal` kullanıcının seçtiği dosya. */
type Kaynak = { tur: 'dosya'; file: File; orijinal: File } | { tur: 'pano'; metin: string }

/** Diskteki dosya önizlemeden sonra değişti mi (okunamıyor ya da bayt farklı)? Değiştiyse önizleme geçersiz. */
async function dosyaDegisti(k: { file: File; orijinal: File }): Promise<boolean> {
  try {
    if (k.orijinal.size !== k.file.size || k.orijinal.lastModified !== k.file.lastModified) return true
    const [a, b] = await Promise.all([k.orijinal.arrayBuffer(), k.file.arrayBuffer()])
    if (a.byteLength !== b.byteLength) return true
    const x = new Uint8Array(a)
    const y = new Uint8Array(b)
    for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return true
    return false
  } catch {
    return true // tarayıcı değişen dosyayı okumayı reddeder (NotReadableError)
  }
}
const DOSYA_DEGISTI = 'Dosya önizlemeden sonra değişti — önizleme geçersiz. Kaynak adımında dosyayı yeniden seçip okuyun.'

type Sekme = 'yeni' | 'gecmis'
/** 18F: sihirbaz yeniden kurulurken (dosya kaldırıldı / değiştirildi) — `dosyalar`: yeni sihirbaz bunları okur;
 *  `odak`: odak Kaynak adımının dosya seçicisine döner. */
type Baslangic = { dosyalar?: File[]; odak?: boolean }
/** Geçmişteki "Yeniden eşle" sihirbazın AYNI eşleme panosunu açar (kopya değil). */
const panoCiz: PanoRender = (p) => <EslemePanosu {...p} />

export function IceriAktarPage() {
  const typesQ = useApiGet('/api/import/data-types')
  const types = useMemo(() => parseDataTypes(typesQ.data), [typesQ.data])
  const [surum, setSurum] = useState(0) // yeni aktarma = sihirbaz sıfırlanır
  const [baslangic, setBaslangic] = useState<Baslangic | null>(null)
  function yeniSihirbaz(b?: Baslangic) {
    setBaslangic(b ?? null)
    setSurum((n) => n + 1)
  }
  const [sp, setSp] = useSearchParams()
  const sekme: Sekme = sp.get('sekme') === 'gecmis' ? 'gecmis' : 'yeni'
  function sekmeSec(s: Sekme) {
    const n = new URLSearchParams(sp)
    if (s === 'gecmis') n.set('sekme', 'gecmis')
    else {
      n.delete('sekme')
      n.delete('yukleme')
    }
    setSp(n, { replace: true })
  }

  return (
    <PageFrame
      density="belge"
      className="page"
      baslik="İçeri aktar"
      // Tur 75 (karar: "en üstteki başlığı ve açıklamayı kaldır, yönetici kilidini sütun eşlemeye koy, üstten yer açılsın"):
      // başlık yalnız erişilebilir; sayfa adı üst gezinmede
      baslikSinifi="dui-pageframe__baslik dui-sr"
      sekmeler={
        <Tabs<Sekme>
          size="md"
          label="İçeri aktar görünümü"
          idBase="iceri-aktar"
          active={sekme}
          onChange={sekmeSec}
          items={[
            { key: 'yeni', label: 'Yeni yükleme' },
            { key: 'gecmis', label: 'Yükleme geçmişi' },
          ]}
        />
      }
    >
      {/* sekme değişince sihirbaz durumu kaybolmasın: iki görünüm de bağlı kalır, biri gizlenir */}
      <div hidden={sekme !== 'yeni'}>
        <QueryBlock query={typesQ} what="Veri türleri" height={320}>
          {() =>
            types.length === 0 ? (
              <NoticeCard kind="hata" title="Sunucu desteklenen veri türü döndürmedi">
                İçeri aktarma bu durumda başlatılamaz.
              </NoticeCard>
            ) : (
              <Sihirbaz key={surum} types={types} baslangic={baslangic} onNew={yeniSihirbaz} />
            )
          }
        </QueryBlock>
      </div>
      <div hidden={sekme !== 'gecmis'}>
        <YuklemeGecmisi
          types={types}
          pano={panoCiz}
          onYeniYukleme={() => {
            yeniSihirbaz()
            sekmeSec('yeni')
          }}
        />
      </div>
    </PageFrame>
  )
}

function Sihirbaz({ types, baslangic, onNew }: { types: VeriTuru[]; baslangic: Baslangic | null; onNew: (b?: Baslangic) => void }) {
  const send = useSend()
  const [adim, setAdim] = useState(0)
  const [kaynak, setKaynak] = useState<Kaynak | null>(null)
  const [metin, setMetin] = useState('')
  const [pre, setPre] = useState<Onizleme | null>(null)
  const [tur, setTur] = useState<Tur>('tam')
  const [dt, setDt] = useState<string>('')
  // Eşleme: `onay` sunucuya giden TEK eşleme; `oneri` başlıktan tahmin — onaylanmadan uygulanmaz (mesaj11 M5)
  const [pano, setPano] = useState<Pano>(BOS_PANO)
  const [kritikPre, setKritikPre] = useState<{ pre: Onizleme; imza: string } | null>(null)
  const [panoAnahtari, setPanoAnahtari] = useState<string | null>(null)
  const [sablonId, setSablonId] = useState<number | null>(null)
  const [kaydet, setKaydet] = useState(false)
  const [kayitAdi, setKayitAdi] = useState('')
  const [mode, setMode] = useState<'merge' | 'replace'>('merge')
  // Tur 22C: yazma biçimi "Önce dene" adımında seçilir — deneme sonucu hangi biçimle alındıysa o tutulur; biçim
  // değişip yeni deneme gelmediyse sonuç bayattır ve Uygula kapanır (silinecek sayı başka biçimden gösterilmez)
  const [kuruMod, setKuruMod] = useState<'merge' | 'replace' | null>(null)
  const [saglamaAcik, setSaglamaAcik] = useState(false)
  const [ilkBaslik, setIlkBaslik] = useState(true)
  const [binlik, setBinlik] = useState<boolean | null>(null)
  const [belirsizSutun, setBelirsizSutun] = useState<number[] | null>(null)
  const [anahtarTur, setAnahtarTur] = useState('')
  const [anahtarSutun, setAnahtarSutun] = useState<number>(0)
  const [zAlan, setZAlan] = useState<Record<number, '' | 'serbest' | 'atla'>>({})
  const [catismada, setCatismada] = useState<'varsayilan' | 'yeniyi_al' | 'eskiyi_koru'>('varsayilan')
  const [kuru, setKuru] = useState<Sonuc | null>(null)
  const [zKuru, setZKuru] = useState<Zengin | null>(null)
  const [son, setSon] = useState<Sonuc | null>(null)
  const [zSon, setZSon] = useState<Zengin | null>(null)
  const [onay, setOnay] = useState(false)
  const [zKuruKarar, setZKuruKarar] = useState<typeof catismada | null>(null)
  const invalidate = useInvalidateData()
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  // Mesaj 13: çoklu dosya kartları (her dosya ayrı denenir/uygulanır) · tür onayı · ilk öneriler (reddedilen → K8) · kapı gerekçesi
  const [kartlar, setKartlar] = useState<DosyaKarti[]>([])
  const [aktifKart, setAktifKart] = useState<number | null>(null)
  const [hazirlar, setHazirlar] = useState<Record<number, { p: Onizleme; k: Kaynak }>>({})
  const [turOnay, setTurOnay] = useState(false)
  const [ilkOneri, setIlkOneri] = useState<Record<string, number>>({})
  const [gerekce, setGerekce] = useState('')
  // 16F: başlık seçimi isteği (iptal edilebilir) + yanıtı beklenen "İlk satır" seçimi (true = veri)
  const okumaRef = useRef<AbortController | null>(null)
  const [bekleyenIlk, setBekleyenIlk] = useState<boolean | null>(null)
  // 18F: dosya kaldırma / değiştirme. Sunucudaki önizleme belirteçleri (16F önbelleği) sihirbaz kapanınca (kaldır,
  // değiştir, yeni aktarma, sayfadan çıkış) serbest bırakılır — dosya baytları sunucu belleğinde 15 dk beklemez.
  const belirtecler = useRef(new Set<string>())
  const canli = useRef(true)
  const basladi = useRef(false)
  const kaynakRef = useRef<HTMLDivElement>(null)
  const odak = useRef<'dosya' | 'degistir' | null>(baslangic?.dosyalar?.length ? 'degistir' : baslangic?.odak ? 'dosya' : null)
  const [degistirOnay, setDegistirOnay] = useState(false)
  // 19C (Mesaj 15): birden çok dosya ya da çok sayfalı dosya → toplu içe aktarma paketi (tek dosya tek sayfa: bu sihirbaz).
  // Kayıtlı sonuç: paket uygulandıktan sonra Geri al için Ayarlar'a gidip dönünce sonuç yeniden açılır.
  const [paketDosyalar, setPaketDosyalar] = useState<File[] | null>(null)
  const [paketKayit] = useState(() => (baslangic ? null : kayitliSonuc()))
  function birak(belirtec: string) {
    belirtecler.current.delete(belirtec)
    void send('DELETE', '/api/import/yukleme/{belirtec}', { path: { belirtec } }).catch(() => undefined)
  }
  useEffect(() => {
    canli.current = true
    if (!basladi.current) {
      basladi.current = true
      if (baslangic?.dosyalar?.length) void dosyalarOku(baslangic.dosyalar)
    }
    const acik = belirtecler.current
    return () => {
      canli.current = false
      okumaRef.current?.abort()
      for (const b of [...acik]) birak(b)
    }
    // yalnız kuruluşta / kapanışta (sihirbaz `key` ile yeniden kurulur)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const sablonQ = useApiGet('/api/settings/templates')
  const sablonlar = useMemo(() => parseSablonlar(sablonQ.data), [sablonQ.data])

  const type = types.find((t) => t.key === dt) ?? null
  const sablon = sablonlar.find((s) => s.id === sablonId) ?? null

  async function go(what: string, fn: () => Promise<void>) {
    setBusy(what)
    setError(null)
    try {
      await fn()
    } catch (e) {
      if (e instanceof SendError && e.status === 422) {
        const s = arr(obj(e.detail)?.sutunlar).flatMap((u) => (num(obj(u)?.sutun) !== null ? [num(obj(u)?.sutun)!] : []))
        if (s.length) setBelirsizSutun(s)
      }
      setError(errorText(e))
    } finally {
      setBusy(null)
    }
  }

  function applyPreview(p: Onizleme, k: Kaynak) {
    setPre(p)
    setKaynak(k)
    setKuru(null)
    setZKuru(null)
    const oneri = p.turOnerisi
    const zengin = k.tur === 'pano' && oneri?.tur === 'zenginlestirme'
    setTur(zengin ? 'zengin' : 'tam')
    const k3 = p.akilli?.turOnerisi
    const k3Tur = k3?.veriTurleri.find((v) => types.some((t) => t.key === v)) ?? null
    // 15C: hiçbir türe uymayan dosyada tür ÖNCEDEN SEÇİLMEZ — kullanıcı elle seçer (m13-tanima C)
    const d = k3?.uymuyor ? '' : (oneri?.tur === 'tam_kayit' && oneri.dataType) || k3Tur || enUyanTur(types, p.suggested) || ''
    setDt(d)
    setPano(BOS_PANO)
    setPanoAnahtari(null) // yeni önizleme: eşleme panosu tür adımından sonra yeniden kurulur
    setTurOnay(false)
    setGerekce('')
    setIlkOneri({})
    // K2: profil tanındıysa kayıtlı eşleme KENDİLİĞİNDEN seçilir (uygulanmaz; eşleme panosunda görünür, Önce dene'den geçer)
    const pr = p.akilli?.profil
    const prSablon = pr ? sablonlar.find((s) => s.id === pr.sablonId) : undefined
    setSablonId(prSablon?.id ?? null)
    if (prSablon && types.some((t) => t.key === prSablon.dataType)) setDt(prSablon.dataType)
    setKayitAdi(k.tur === 'dosya' ? k.orijinal.name.replace(/\.[^.]+$/, '') : '')
    if (p.ilkSatirBaslik !== null) setIlkBaslik(p.ilkSatirBaslik)
    setAnahtarTur(oneri?.anahtarTur ?? ANAHTARLAR[0]!.value)
    setAnahtarSutun(oneri?.anahtarSutun ?? 0)
  }

  /** Tür adımından eşlemeye: tür ya da kayıtlı eşleme değiştiyse pano yeniden kurulur; değişmediyse kullanıcının işi korunur. */
  function eslemeyeGec() {
    if (!pre || !type) return
    const anahtar = `${type.key}|${sablon?.id ?? ''}`
    if (anahtar !== panoAnahtari) {
      const b = panoBaslat(pre, type, sablon && sablon.dataType === type.key ? sablon : null)
      setPano(b)
      setIlkOneri(Object.fromEntries(Object.entries(b.oneri).map(([c, f]) => [f, Number(c)])))
      setPanoAnahtari(anahtar)
    }
    setAdim(2)
  }

  /** Önizleme: başlık satırı / toplam satırı tanıması AÇIK (otomatik_baslik) — uygulamaya aynı parametreler gider.
   *  baslik (15C): kullanıcının seçtiği başlık satırı (0 tabanlı) → otomatik_baslik=false + header_row.
   *  baslikYok (16D "İlk satır: başlık / veri"): true = başlık satırı yok, false = başlıklı (otomatik başlık satırı).
   *  yeniden (16F): aynı dosyanın yeniden önizlemesi — `yukleme` (sunucu önbelleği) varsa dosya YENİDEN GÖNDERİLMEZ;
   *  önbellek süresi dolduysa (410) dosya bir kez daha gönderilir. `signal`: yeni seçim eski isteği keser. */
  async function onizle(
    file: File,
    sheet?: string,
    baslik?: number | null,
    baslikYok?: boolean,
    yeniden?: { yukleme?: string | null; onceki?: File; signal?: AbortSignal },
  ): Promise<{ p: Onizleme; k: Kaynak }> {
    const fd = new FormData()
    const yukleme = yeniden?.yukleme ?? null
    const onceki = yeniden?.onceki ?? null
    const snap = yukleme && onceki ? onceki : new File([await file.arrayBuffer()], file.name, { type: file.type, lastModified: file.lastModified })
    if (yukleme && onceki) fd.append('yukleme', yukleme)
    else fd.append('file', snap)
    fd.append('sheet', sheet ?? '')
    if (baslik !== undefined && baslik !== null) {
      fd.append('otomatik_baslik', 'false')
      fd.append('header_row', String(baslik))
    } else fd.append('otomatik_baslik', 'true')
    if (baslikYok !== undefined && (baslik === undefined || baslik === null)) fd.append('baslik_yok', baslikYok ? 'true' : 'false')
    let govde: unknown
    try {
      govde = await send('POST', '/api/import/preview', { form: fd, signal: yeniden?.signal })
    } catch (e) {
      if (yukleme && onceki && e instanceof SendError && e.status === 410) return onizle(file, sheet, baslik, baslikYok, { signal: yeniden?.signal })
      throw e
    }
    const p = parsePreview(govde)
    if (!p) throw new Error('Sunucu önizlemeyi tanınmayan biçimde gönderdi')
    if (p.yukleme) {
      if (canli.current) belirtecler.current.add(p.yukleme)
      else birak(p.yukleme) // sihirbaz yanıt gelmeden kapandı (dosya kaldırıldı): belirteç beklemez
    }
    return { p, k: { tur: 'dosya', file: snap, orijinal: file } }
  }

  const dosyaOku = (file: File, sheet?: string) =>
    go('oku', async () => {
      const { p, k } = await onizle(file, sheet)
      applyPreview(p, k)
    })

  /** Çoklu bırakma: her dosya sırayla okunur; biri açılamazsa (ör. parola korumalı) diğerleri sürer. İlk okunan seçilir.
   *  18F: kaynak zaten okunmuşsa yeni dosya(lar) ÖNCEKİNİN YERİNE geçer — sihirbaz sıfırdan kurulur (eşleme, tür,
   *  sayfa / başlık kararı, deneme sonucu kalmaz), yeni sihirbaz dosyaları okur. */
  const dosyalarOku = (files: File[]) => {
    if (pre || kartlar.length) {
      onNew({ dosyalar: files })
      return Promise.resolve()
    }
    if (files.length > 1) {
      setPaketDosyalar(files)
      return Promise.resolve()
    }
    return go('oku', async () => {
      const taban = Date.now()
      const yeni: DosyaKarti[] = files.map((f, i) => ({ id: taban + i, ad: f.name, durum: 'okunuyor', hata: null, parola: false, satir: null, sutun: null, turOnerisi: null, profil: null, dosya: null }))
      setKartlar(yeni)
      setHazirlar({})
      setAktifKart(null)
      const guncelle = (id: number, d: Partial<DosyaKarti>) => setKartlar((ks) => ks.map((k) => (k.id === id ? { ...k, ...d } : k)))
      let secildi = false
      let sonHata: unknown = null
      for (const [i, f] of files.entries()) {
        const id = taban + i
        try {
          const r = await onizle(f)
          if (files.length === 1 && r.p.sheets.length > 1) {
            // çok sayfalı dosya: her sayfa ayrı kaynak — paket akışı (tek dosya önizleme belirteci bırakılır)
            if (r.p.yukleme) birak(r.p.yukleme)
            setKartlar([])
            setPaketDosyalar([f])
            return
          }
          const ak = r.p.akilli
          guncelle(id, { durum: 'hazir', satir: r.p.total, sutun: r.p.headers.length, turOnerisi: ak?.turOnerisi ?? null, profil: ak?.profil ?? null, dosya: ak?.dosya ?? null })
          setHazirlar((h) => ({ ...h, [id]: r }))
          if (!secildi) {
            secildi = true
            setAktifKart(id)
            applyPreview(r.p, r.k)
          }
        } catch (e) {
          sonHata = e
          const m = errorText(e)
          guncelle(id, { durum: 'hata', hata: m, parola: parolaMi(m) })
        }
      }
      if (!secildi && files.length === 1 && sonHata) throw sonHata
    })
  }

  /** 18F: kaynağı kaldır. `id`: dosya kartı (null = seçili kaynak). Seçili olmayan kart yalnız listeden düşer; seçili
   *  dosya kaldırılınca okunmuş başka dosya varsa o seçilir, yoksa sihirbaz boş Kaynak adımıyla yeniden kurulur. */
  function kaynakKaldir(id: number | null) {
    const hedef = id ?? (kaynak?.tur === 'dosya' ? aktifKart : null)
    const kalan = kartlar.filter((k) => k.id !== hedef)
    const sonraki = kalan.find((k) => hazirlar[k.id])
    if (hedef !== null && (hedef !== aktifKart || sonraki)) {
      const tok = hazirlar[hedef]?.p.yukleme
      if (tok) birak(tok)
      setKartlar(kalan)
      setHazirlar((h) => Object.fromEntries(Object.entries(h).filter(([k]) => Number(k) !== hedef)))
      if (hedef === aktifKart && sonraki) kartSec(sonraki.id)
      return
    }
    onNew({ odak: true })
  }

  /** "Başka dosya seç": Kaynak adımının dosya seçicisini açar; seçilen dosya öncekinin yerine geçer (dosyalarOku). */
  function baskaDosyaSec() {
    kaynakRef.current?.querySelector<HTMLInputElement>('input[type="file"]')?.click()
  }

  // 18F: odak — kaldırınca dosya seçicisine; değiştirince (yeni dosya okununca) "Başka dosya seç"e döner
  useEffect(() => {
    const o = odak.current
    if (!o || busy !== null || (o === 'degistir' && kartlar.length === 0)) return
    const kok = kaynakRef.current
    const hedef = (o === 'degistir' ? kok?.querySelector<HTMLElement>('[data-odak="degistir"]') : null) ?? kok?.querySelector<HTMLElement>('input[type="file"]')
    hedef?.focus()
    odak.current = null
  }, [busy, kartlar.length])

  /** "Başlık satırını değiştir" (15C) ve "İlk satır: başlık / veri" (16D): önizleme seçimle yeniden istenir
   *  (satir null → otomatik öneriye dön). 16F: dosya yeniden yüklenmez (sunucu önbelleği); istek iptal edilebilir —
   *  yeni seçim eskisini keser, eski yanıt yeniyi ezmez; seçilen seçenek yanıt gelene kadar seçili görünür. */
  async function baslikSec(satir: number | null, baslikYok?: boolean) {
    if (kaynak?.tur !== 'dosya') return
    okumaRef.current?.abort()
    const ac = new AbortController()
    okumaRef.current = ac
    setBusy('baslik')
    setError(null)
    setBekleyenIlk(satir === null && baslikYok !== undefined ? baslikYok : null)
    try {
      const r = await onizle(kaynak.orijinal, pre?.sheet ?? undefined, satir, baslikYok, { yukleme: pre?.yukleme, onceki: kaynak.file, signal: ac.signal })
      if (okumaRef.current !== ac) return
      applyPreview(r.p, r.k)
      if (aktifKart !== null) {
        const id = aktifKart
        setHazirlar((h) => ({ ...h, [id]: r }))
        setKartlar((ks) => ks.map((k) => (k.id === id ? { ...k, satir: r.p.total, sutun: r.p.headers.length, turOnerisi: r.p.akilli?.turOnerisi ?? null, profil: r.p.akilli?.profil ?? null, dosya: r.p.akilli?.dosya ?? null } : k)))
      }
    } catch (e) {
      if (okumaRef.current !== ac || (e instanceof DOMException && e.name === 'AbortError')) return
      setError(errorText(e))
    } finally {
      if (okumaRef.current === ac) {
        okumaRef.current = null
        setBusy(null)
        setBekleyenIlk(null)
      }
    }
  }

  function kartSec(id: number) {
    const r = hazirlar[id]
    if (!r) return
    setAktifKart(id)
    setAdim(0)
    applyPreview(r.p, r.k)
  }

  const panoOku = (ilk?: boolean) =>
    go('pano', async () => {
      const p = parsePreview(await send('POST', '/api/import/paste/preview', { body: { metin, ...(ilk === undefined ? {} : { ilk_satir_baslik: ilk }) } }))
      if (!p) throw new Error('Sunucu önizlemeyi tanınmayan biçimde gönderdi')
      applyPreview(p, { tur: 'pano', metin })
    })

  // sunucuya YALNIZ onaylı eşleme gider; öneri beklerken "Önce dene" kapalı
  const mapping = toMapping(pano.onay)
  const eksik = type ? type.fields.filter((f) => f.required && mapping[f.key] === undefined) : []
  // Tur 20B: "Kritik alanları gördüm" — önizlemeye bağlı (yeni önizleme işareti sıfırlar); yalnız sihirbaz verisi varsa.
  // Tur 20C: işaret görülen eşlemeye de bağlı — veri türü ya da sütun eşlemesi değişince sıfırlanır (DENETIM-20 şüphe 1)
  const kritikAlanlar = pre?.sihirbaz && type ? kritikOtomatik(type.fields, panoKullanim(pano), pre.suggested[type.key]) : []
  const kritikImza = `${dt}|${Object.entries(panoKullanim(pano))
    .sort(([a], [b]) => Number(a) - Number(b))
    .map(([c, f]) => `${c}:${f}`)
    .join(',')}`
  const [kritikSonImza, setKritikSonImza] = useState(kritikImza)
  if (kritikSonImza !== kritikImza) {
    // değişince işaret SİLİNİR (A→B→A dönüşünde de geri gelmez); React'in "önceki render'dan bilgi" kalıbı
    setKritikSonImza(kritikImza)
    if (kritikPre !== null) setKritikPre(null)
  }
  const kritikGordum = kritikPre !== null && kritikPre.pre === pre && kritikPre.imza === kritikImza
  const bekleyen = Object.keys(pano.oneri).length

  // K2 profil: kapı (K9) bu profilin önceki yüklemesiyle karşılaştırır · K8: önerilip kabul edilmeyen eşleme
  const profilId = sablon && sablon.dataType === dt ? sablon.id : null
  const red = reddedilenler(ilkOneri, mapping)

  function tamGovde(dry: boolean, mode: 'merge' | 'replace') {
    if (!kaynak) throw new Error('Kaynak yok')
    if (kaynak.tur === 'dosya') {
      const fd = new FormData()
      fd.append('file', kaynak.file)
      fd.append('mapping_json', JSON.stringify(mapping))
      fd.append('data_type', dt)
      fd.append('mode', mode)
      fd.append('dry_run', dry ? 'true' : 'false')
      fd.append('store_unmapped', pano.yokSay ? 'false' : 'true')
      fd.append('sheet', pre?.sheet ?? '')
      const prm = pre?.akilli?.dosya?.uygulandi ? pre.akilli.dosya.parametreler : null
      if (prm) {
        fd.append('header_row', String(prm.baslikSatiri))
        fd.append('baslik_satir_sayisi', String(prm.baslikSatirSayisi))
        fd.append('ayikla_json', JSON.stringify(prm.ayikla))
        if (prm.baslikYok) fd.append('baslik_yok', 'true')
      }
      if (profilId !== null) fd.append('sablon_id', String(profilId))
      if (Object.keys(red).length) fd.append('reddedilen_json', JSON.stringify(red))
      if (!dry && gerekce.trim()) fd.append('gerekce', gerekce.trim())
      if (!dry && mode === 'replace' && onay) fd.append('replace_onay', 'true') // 17A H3: sunucu açık onay ister
      return send('POST', '/api/import/apply', { form: fd }, dry ? ['/api/import/runs'] : ['/api/import/runs', '/api/settings/backups'])
    }
    return send(
      'POST',
      '/api/import/paste/apply',
      {
        body: {
          metin: kaynak.metin,
          ilk_satir_baslik: ilkBaslik,
          ...(binlik === null ? {} : { binlik_nokta: binlik }),
          data_type: dt,
          mapping,
          mode,
          dry_run: dry,
          store_unmapped: !pano.yokSay,
          ...(profilId !== null ? { sablon_id: profilId } : {}),
          ...(Object.keys(red).length ? { reddedilen: red } : {}),
          ...(!dry && gerekce.trim() ? { gerekce: gerekce.trim() } : {}),
          ...(!dry && mode === 'replace' && onay ? { replace_onay: true } : {}),
        },
      },
      ['/api/import/runs'],
    )
  }

  function zenginGovde() {
    const alanlar: Record<string, string> = {}
    for (const [c, v] of Object.entries(zAlan)) if (v) alanlar[c] = v
    return {
      metin: kaynak?.tur === 'pano' ? kaynak.metin : '',
      ilk_satir_baslik: ilkBaslik,
      anahtar_tur: anahtarTur,
      anahtar_sutun: anahtarSutun,
      alanlar,
      ...(catismada === 'varsayilan' ? {} : { catismada }),
    }
  }

  /** `yeniMod` verilirse yazma biçimi "Önce dene" adımında değişmiştir: aynı eşlemeyle yeniden denenir (eşleme yeniden kaydedilmez). */
  const onceDene = (yeniMod?: 'merge' | 'replace') =>
    go('dene', async () => {
      const m = yeniMod ?? mode
      setOnay(false)
      if (tur === 'zengin') {
        const z = parseZengin(await send('POST', '/api/import/enrich/preview', { body: zenginGovde() }))
        if (!z) throw new Error('Sunucu deneme sonucunu tanınmayan biçimde gönderdi')
        setZKuru(z)
        setZKuruKarar(catismada)
      } else {
        if (kaynak?.tur === 'dosya' && (await dosyaDegisti(kaynak))) throw new Error(DOSYA_DEGISTI)
        if (kaydet && pre && yeniMod === undefined) {
          // kayıtlı eşleme: alan → BAŞLIK metni (başlıksız sütun kaydedilmez); sunucuda aynı ad + tür varsa güncellenir
          const ad = kayitAdi.trim()
          if (!ad) throw new Error('Kayıtlı eşleme için bir ad yazın')
          await send('POST', '/api/settings/templates', { body: { name: ad, data_type: dt, mapping: sablonEslemi(pre, pano.onay) } }, ['/api/settings/templates'])
        }
        const s = parseSonuc(await tamGovde(true, m))
        if (!s) throw new Error('Sunucu deneme sonucunu tanınmayan biçimde gönderdi')
        setBelirsizSutun(null)
        setGerekce('')
        setKuru(s)
        setKuruMod(m)
      }
      setAdim(3)
    })

  const uygula = () =>
    go('uygula', async () => {
      if (tur === 'zengin' && zKuruKarar !== catismada) throw new Error('Çakışma kararı değişti — önce yeniden deneyin')
      if (tur === 'tam' && kaynak?.tur === 'dosya' && (await dosyaDegisti(kaynak))) {
        setKuru(null)
        setAdim(0)
        throw new Error(DOSYA_DEGISTI)
      }
      if (tur === 'zengin') {
        const z = parseZengin(await send('POST', '/api/import/enrich/apply', { body: { ...zenginGovde(), dry_run: false } }, ['/api/import/runs', '/api/settings/backups']))
        setZSon(z)
      } else {
        if (kuruMod !== mode) throw new Error('Yazma biçimi değişti — önce yeniden deneyin')
        setSon(parseSonuc(await tamGovde(false, mode)))
      }
      void invalidate() // veri değişti: analiz ekranları eski rakam göstermesin
      setAdim(4)
    })

  // Onay kapısı (denetim B3/B4/B7): yazılmayacak satır ya da boş kalacak (okunamayan) değer varsa zorunlu.
  // K1: toplam/alt bilgi satırları bilerek ayıklanır (okuma özetinde gri) — "yazılmayacak" onayına girmez
  // Tur 47 E: teklif birleştirmede değişmeden yeniden yazılan teklif "atlanan" değildir — onay kapısına girmez
  const yazilmayan = tur === 'tam' ? (kuru ? hataliSatir(kuru) + Math.max(0, gercekAtlanan(kuru) - kuru.ayiklanan) : 0) : zKuru ? zenginYazilmayan(zKuru) : 0
  const okunamayan = tur === 'tam' && kuru ? okunamayanHucre(kuru) : 0
  const bilinmeyen = tur === 'tam' && kuru !== null && atlananBilinmiyor(kuru)
  const enAz = tur === 'tam' && (kuru?.stoppedEarly ?? false) // 50 hata sınırı: gerçek sayı bundan büyük olabilir
  // Tur 17A H3: 'tümünü yaz' silme yapar — Önce dene'deki silinecek sayı açıkça onaylanmadan uygulanmaz
  const replaceOnay = tur === 'tam' && mode === 'replace' && kuru !== null
  const rk = kuru?.replaceKapsami ?? null
  const onayGerekli = yazilmayan > 0 || okunamayan > 0 || bilinmeyen || enAz || replaceOnay
  // K9: kapı uyarısı varken Uygula gerekçe ister (sunucu da boş gerekçeyi 400 ile reddeder)
  const kapiEngel = tur === 'tam' && (kuru?.kapi?.uyarilar.length ?? 0) > 0 && !gerekce.trim()
  const zBayat = tur === 'zengin' && zKuru !== null && zKuruKarar !== catismada
  const modBayat = tur === 'tam' && kuru !== null && kuruMod !== mode
  const onayMetni = [
    yazilmayan > 0 ? `${enAz ? 'en az ' : ''}${fmtInt(yazilmayan)} satırın yazılmayacağını` : null,
    bilinmeyen ? 'atlanan satır sayısının bilinmediğini' : null,
    okunamayan > 0 ? `${fmtInt(okunamayan)} okunamayan değerin boş (veri yok) kalacağını` : null,
    replaceOnay ? (rk ? `${silinecekMetni(rk)} silineceğini` : 'bu türün mevcut verisinin silineceğini') : null,
  ]
    .filter(Boolean)
    .join(' ve ')

  const headers = pre?.headers ?? []
  const colOptions: SelectOption[] = headers.map((h, i) => ({ value: String(i), label: h || `${i + 1}. sütun` }))
  const panoAdimi = adim === 2 && tur === 'tam' && pre !== null && type !== null
  const genis = panoAdimi || (adim === 1 && tur === 'tam') // tür kartları ve pano tam genişlik
  const kaynakSatiri = pre ? `${kaynak?.tur === 'dosya' ? kaynak.file.name : 'panodan'} · ${fmtInt(pre.total) ?? '—'} satır · ${fmtInt(headers.length)} sütun` : null

  if (paketDosyalar || paketKayit) {
    return <PaketAkisi types={types} dosyalar={paketDosyalar ?? []} pano={panoCiz} kayitli={paketDosyalar ? null : paketKayit} onKapat={() => onNew()} />
  }

  return (
    <div className={genis ? 'dui-stack' : 'dui-main-side'}>
      <Card
        title={<Stepper steps={ADIMLAR} current={adim} label="İçeri aktarma adımları" />}
        right={
          kaynakSatiri ? (
            <span className="dui-toolbar">
              <span className="dui-card__sub">
                <Num>{kaynakSatiri}</Num>
                {adim >= 2 && tur === 'tam' && type ? ` · ${type.label}` : ''}
              </span>
              {adim >= 1 && adim <= 3 && (
                <Button icon="x" disabled={busy === 'uygula'} onClick={() => setDegistirOnay(true)}>
                  {kaynak?.tur === 'dosya' ? 'Dosyayı değiştir' : 'Kaynağı değiştir'}
                </Button>
              )}
            </span>
          ) : undefined
        }
      >
        {adim === 0 && (
          <div className="dui-stack" ref={kaynakRef}>
            <SecHead title="Kaynak · dosya veya yapıştırma" sub="Aynı sihirbaz; hiçbir şey “Önce dene” adımına kadar yazılmaz." />
            <div className="dui-grid-2">
              <div className="dui-stack">
                <DropZone
                  accept=".xlsx,.xls,.csv"
                  pickLabel="bilgisayardan seçin"
                  title="Dosyaları buraya bırakın"
                  sub="Birden çok dosya olur · .xlsx, .xls veya .csv · tam kayıt"
                  disabled={busy !== null}
                  multiple
                  onFile={(f) => void dosyalarOku([f])}
                  onFiles={(fs) => void dosyalarOku(fs)}
                />
                <BosSablon types={types} dt={dt} />
              </div>
              <div className="dui-stack">
                <Field label="Yapıştır" hint="Excel’de hücreleri seçip kopyalayın; buraya yapıştırın. Biçim, formül ve gizli sütunlar gelmez, yalnız değerler. 20 MB üstü dosya olarak yüklenir.">
                  <TextArea value={metin} onChange={(e) => setMetin(e.target.value)} placeholder="Ctrl V" rows={6} spellCheck={false} />
                </Field>
                <span className="dui-toolbar">
                  <Button disabled={!metin.trim() || busy !== null} neden={!metin.trim() ? 'Önce metni yapıştırın' : undefined} onClick={() => void panoOku()}>
                    {busy === 'pano' ? 'Okunuyor…' : 'Yapıştırılanı oku'}
                  </Button>
                </span>
              </div>
            </div>
            {(kartlar.length > 1 || kartlar.some((k) => k.durum === 'hata')) && (
              <DosyaKartlari kartlar={kartlar} aktif={aktifKart} types={types} onSec={kartSec} onKaldir={kaynakKaldir} />
            )}
            {pre?.akilli?.dosya && kaynak?.tur === 'dosya' && pre.akilli.dosya.baslikSatiri !== null && pre.akilli.dosya.baslikKanit.length > 0 && (
              <IlkSatirSorusu dosya={pre.akilli.dosya} busy={busy !== null} bekleyen={bekleyenIlk} onSec={(yok) => void baslikSec(null, yok)} />
            )}
            {pre?.akilli?.dosya?.uygulandi && (
              <OkumaOzeti dosya={pre.akilli.dosya} basliklar={pre.headers} busy={busy !== null} onBaslikSec={kaynak?.tur === 'dosya' ? (s) => void baslikSec(s) : undefined} />
            )}
            {pre && kaynak && (
              <KaynakOzeti
                pre={pre}
                kaynak={kaynak}
                tur={tur}
                ilkBaslik={ilkBaslik}
                busy={busy !== null}
                onTur={setTur}
                onKaldir={() => kaynakKaldir(null)}
                onDegistir={kaynak.tur === 'dosya' ? baskaDosyaSec : undefined}
                onSheet={(s) => kaynak.tur === 'dosya' && void dosyaOku(kaynak.orijinal, s)}
                onIlkBaslik={(v) => {
                  setIlkBaslik(v)
                  void panoOku(v)
                }}
              />
            )}
          </div>
        )}

        {adim === 1 && pre && tur === 'tam' && pre.akilli?.turOnerisi?.uymuyor && (
          <TurUymuyorKarti
            oneri={pre.akilli.turOnerisi}
            types={types}
            dt={dt}
            onayli={turOnay}
            onSec={(d) => {
              setDt(d)
              setTurOnay(true)
              if (sablon && sablon.dataType !== d) setSablonId(null)
            }}
          />
        )}
        {adim === 1 && pre && tur === 'tam' && pre.akilli?.turOnerisi && !pre.akilli.turOnerisi.uymuyor && (
          <TurOnerisiKarti
            oneri={pre.akilli.turOnerisi}
            types={types}
            dt={dt}
            onayli={turOnay}
            onOnayla={(d) => {
              setDt(d)
              setTurOnay(true)
              if (sablon && sablon.dataType !== d) setSablonId(null)
            }}
          />
        )}
        {adim === 1 && pre && tur === 'tam' && pre.akilli?.profil && <ProfilSeridi profil={pre.akilli.profil} uygulandi={profilId !== null} />}
        {adim === 1 && pre && tur === 'tam' && (
          <TurSecimi
            pre={pre}
            types={types}
            dt={dt}
            onDt={(d) => {
              setDt(d)
              if (sablon && sablon.dataType !== d) setSablonId(null)
            }}
            sablonQ={sablonQ}
            sablonlar={sablonlar}
            sablonId={sablonId}
            onSablon={(s) => {
              setSablonId(s?.id ?? null)
              if (s) setDt(s.dataType)
            }}
          />
        )}

        {panoAdimi && (
          <>
            <EslemePanosu
              pre={pre}
              type={type}
              pano={pano}
              onPano={setPano}
              sablonAdi={sablon && sablon.dataType === type.key ? sablon.ad : null}
              onBaslikSatiri={kaynak?.tur === 'dosya' && pre.akilli?.dosya ? (s) => void baslikSec(s) : undefined}
            />
            {/* Tur 22C: sağlamanın ayrıntısı (dört kontrol, veri aynen) alt çubuktaki tek satırın (i)'si ile açılır */}
            {pre.sihirbaz && saglamaAcik && (
              <SaglamaBlogu
                id="saglama-ayrinti"
                sih={pre.sihirbaz}
                durum={saglamaDurumu(pre.sihirbaz, type.key, panoKullanim(pano), pre.suggested[type.key])}
                ad={(i) => pre.headers[i] || `${i + 1}. sütun`}
              />
            )}
          </>
        )}
        {adim === 2 && pre && tur === 'zengin' && (
          <ZenginEsleme
            pre={pre}
            anahtarTur={anahtarTur}
            anahtarSutun={anahtarSutun}
            colOptions={colOptions}
            zAlan={zAlan}
            onAnahtarTur={setAnahtarTur}
            onAnahtarSutun={setAnahtarSutun}
            onAlan={(c, v) => setZAlan({ ...zAlan, [c]: v })}
          />
        )}

        {adim === 3 && tur === 'tam' && kuru && (
          <YazmaBicimi
            mode={mode}
            busy={busy !== null}
            onChange={(m) => {
              setMode(m)
              void onceDene(m) // aynı eşlemeyle yeni biçimin deneme sonucu (silinecek sayı dahil) gelir
            }}
          />
        )}
        {adim === 3 && modBayat && (
          <div role="alert">
            <NoticeCard
              kind="kismi"
              title="Yazma biçimi değişti — önizleme geçersiz"
              action={
                <Button icon="eye" disabled={busy !== null} onClick={() => void onceDene(mode)}>
                  Bu biçimle yeniden dene
                </Button>
              }
            >
              Uygulamadan önce yeni biçimin deneme sonucunu görün.
            </NoticeCard>
          </div>
        )}
        {adim === 3 && tur === 'tam' && kuru?.kontrol && <KontrolSatiri k={kuru.kontrol} />}
        {adim === 3 && tur === 'tam' && kuru?.kapi && <KapiKarti kapi={kuru.kapi} gerekce={gerekce} onGerekce={setGerekce} onEslemeyiAc={() => setAdim(2)} />}
        {adim === 3 && tur === 'tam' && kuru && <SonucGorunumu s={kuru} types={types} />}
        {adim === 3 && tur === 'zengin' && zKuru && (
          <ZenginGorunumu
            z={zKuru}
            types={types}
            catismada={catismada}
            onCatismada={(v) => {
              setCatismada(v)
              setOnay(false)
            }}
          />
        )}

        {adim === 4 && tur === 'tam' && son && <SonucGorunumu s={son} types={types} />}
        {adim === 4 && tur === 'zengin' && zSon && <ZenginGorunumu z={zSon} types={types} />}

        {belirsizSutun && adim === 2 && (
          <NoticeCard kind="kismi" title="“1.234” biçimi belirsiz — karar verin">
            <span className="dui-stack">
              <span>{belirsizSutun.map((c) => headers[c] ?? `${c + 1}. sütun`).join(', ')}: nokta binlik ayracı mı, ondalık mı?</span>
              <Segmented
                label="Nokta"
                value={binlik === null ? 'sor' : binlik ? 'binlik' : 'ondalik'}
                options={[
                  { value: 'sor', label: 'seçilmedi' },
                  { value: 'binlik', label: 'binlik (1.234 = bin iki yüz…)' },
                  { value: 'ondalik', label: 'ondalık (1.234 = bir virgül…)' },
                ]}
                onChange={(v) => setBinlik(v === 'sor' ? null : v === 'binlik')}
              />
            </span>
          </NoticeCard>
        )}
        {error && <ResultNote ok={false}>{error}</ResultNote>}

        {adim === 3 && zBayat && (
          <div role="alert">
            <NoticeCard kind="kismi" title="Çakışma kararı değişti — önizleme geçersiz">
              Uygulamadan önce “Kararla yeniden dene” ile yeni kararın sonucunu görün.
            </NoticeCard>
          </div>
        )}
        {adim === 3 && onayGerekli && !zBayat && !modBayat && (
          <Checkbox label={`${onayMetni} anladım`} checked={onay} onChange={(e) => setOnay(e.target.checked)} />
        )}

        {panoAdimi ? (
          <PanoAltBar
            pre={pre}
            type={type}
            pano={pano}
            eksik={eksik}
            bekleyen={bekleyen}
            kritikEksik={kritikAlanlar.length > 0 && !kritikGordum}
            saglama={
              pre.sihirbaz ? (
                <SaglamaSatiri
                  sih={pre.sihirbaz}
                  durum={saglamaDurumu(pre.sihirbaz, type.key, panoKullanim(pano), pre.suggested[type.key])}
                  acik={saglamaAcik}
                  detayId="saglama-ayrinti"
                  onAc={() => {
                    const ac = !saglamaAcik
                    setSaglamaAcik(ac)
                    if (ac) requestAnimationFrame(() => document.getElementById('saglama-ayrinti')?.scrollIntoView?.({ block: 'nearest' }))
                  }}
                />
              ) : null
            }
            kritik={pre.sihirbaz ? <KritikOnay alanlar={kritikAlanlar} checked={kritikGordum} onChange={(v) => setKritikPre(v ? { pre, imza: kritikImza } : null)} /> : null}
            kaydet={kaydet}
            kayitAdi={kayitAdi}
            busy={busy}
            onKaydet={setKaydet}
            onKayitAdi={setKayitAdi}
            onGeri={() => setAdim(1)}
            onDene={() => void onceDene()}
          />
        ) : (
          <footer className="dui-toolbar">
            {adim === 0 && <span className="dui-card__sub">Önce kaynağı okuyun; veri türü ve eşleme sonraki adımlarda.</span>}
            {(adim === 1 || adim === 2) && (
              <Button icon="chevron-left" onClick={() => setAdim(adim === 2 && tur === 'zengin' ? 0 : adim - 1)}>
                Geri
              </Button>
            )}
            {adim === 3 && (
              <Button icon="chevron-left" onClick={() => setAdim(2)}>
                Geri
              </Button>
            )}
            {adim === 1 && type && (
              <span className="dui-card__sub">
                {type.label}
                {sablon ? ` · kayıtlı eşleme: ${sablon.ad}` : ''}
              </span>
            )}
            <span className="dui-toolbar__end">
              {adim === 0 && (
                <Button variant="primary" disabled={!pre || busy !== null || (kaynak?.tur === 'dosya' && ilkSatirSorusuBekliyor(pre.akilli?.dosya))} onClick={() => setAdim(tur === 'zengin' ? 2 : 1)}>
                  {tur === 'zengin' ? 'Devam: sütun eşleme' : 'Devam: veri türü'}
                </Button>
              )}
              {adim === 1 && (
                <Button variant="primary" icon="arrow-right" disabled={!type} onClick={eslemeyeGec}>
                  Sütunları eşle
                </Button>
              )}
              {adim === 2 && tur === 'zengin' && (
                <Button variant="primary" icon="eye" disabled={busy !== null} onClick={() => void onceDene()}>
                  {busy === 'dene' ? 'Deneniyor…' : 'Önce dene'}
                </Button>
              )}
              {adim === 3 && tur === 'zengin' && (zKuru?.catisma.sayi ?? 0) > 0 && (
                <Button icon="eye" disabled={busy !== null} onClick={() => void onceDene()}>
                  Kararla yeniden dene
                </Button>
              )}
              {adim === 3 && (
                <Button variant="primary" icon="database" disabled={busy !== null || zBayat || modBayat || (onayGerekli && !onay) || kapiEngel} onClick={() => void uygula()}>
                  {busy === 'uygula' ? 'Uygulanıyor…' : kuru?.kapi?.uyarilar.length ? 'Yine de uygula (önce yedek alınır)' : 'Uygula (önce yedek alınır)'}
                </Button>
              )}
              {adim === 4 && (
                <Button variant="primary" onClick={() => onNew()}>
                  Yeni içeri aktarma
                </Button>
              )}
            </span>
          </footer>
        )}
      </Card>
      <Dialog
        open={degistirOnay}
        icon="triangle-alert"
        title={kaynak?.tur === 'dosya' ? `“${kaynak.file.name}” kaldırılsın mı?` : 'Yapıştırılan metin kaldırılsın mı?'}
        sub="Kaynak adımına dönülür; yeni dosya seçin ya da yapıştırın."
        onClose={() => setDegistirOnay(false)}
        footerNote="Odak “Vazgeç”te başlar"
        actions={
          <>
            <Button data-autofocus onClick={() => setDegistirOnay(false)}>
              Vazgeç
            </Button>
            <Button
              variant="primary"
              icon="x"
              onClick={() => {
                setDegistirOnay(false)
                onNew({ odak: true })
              }}
            >
              {kaynak?.tur === 'dosya' ? 'Dosyayı kaldır' : 'Kaynağı kaldır'}
            </Button>
          </>
        }
      >
        <DialogPoint icon="circle-x" tone="uyari">
          <strong>Yaptığınız eşleme kaybolur</strong>: veri türü seçimi, sütun eşlemesi, sayfa / başlık kararı ve “Önce dene” sonucu silinir.
        </DialogPoint>
        <DialogPoint icon="check" tone="iyi">
          Veritabanına hiçbir şey yazılmadı; yalnız bu sihirbaz sıfırlanır.
        </DialogPoint>
      </Dialog>
      {!genis && (
        <div className="dui-stack">
          <Card title={<><Icon name="info" /> Hiçbir şey değişmedi</>} gap="tight">
            <span>“Önce dene” adımına kadar veri yazılmaz. Deneme de yalnız yükleme kaydına düşer.</span>
          </Card>
          <Card title={<><Icon name="database" /> Yedek</>} gap="tight">
            <span>Uygularken önce otomatik yedek alınır; yedek alınamazsa içeri aktarma yapılmaz. Geri dönüş Ayarlar → Yedekler’den.</span>
          </Card>
          <Card title={<><Icon name="layers" /> Serbest alan</>} gap="tight">
            <span>Siparişler ve Tekliflerde eşlenmeyen dolu her sütun serbest alan olarak saklanır. Talepler ve Borç / Alacak’ta saklanmaz; eşleme ekranı bunu sütun adıyla söyler.</span>
          </Card>
        </div>
      )}
    </div>
  )
}

/** Boş şablon indir (T11A): sade şablon seti ("Siparişler" tek şablon). Dosya adını sunucu verir. */
function BosSablon({ types, dt }: { types: VeriTuru[]; dt: string }) {
  const id = useId()
  const [secim, setSecim] = useState<string | null>(null)
  const tur = secim ?? (dt || types[0]?.key || '')
  if (!types.length) return null
  return (
    <span className="dui-toolbar" role="group" aria-label="Boş şablon" data-testid="bos-sablon">
      <Chip icon="layers">
        <label htmlFor={id} className="dui-chip__label">
          Şablon
        </label>
        <select id={id} aria-label="Şablonun veri türü" value={tur} onChange={(e) => setSecim(e.target.value)}>
          {types.map((t) => (
            <option key={t.key} value={t.key}>
              {t.label}
            </option>
          ))}
        </select>
        <Icon name="chevron-down" className="dui-chip__caret" />
      </Chip>
      <IndirDugmesi url={buildUrl('/api/import/template/{data_type}', { data_type: tur })}>
        <Icon name="download" /> Boş şablon indir
      </IndirDugmesi>
    </span>
  )
}

function KaynakOzeti({
  pre,
  kaynak,
  tur,
  ilkBaslik,
  busy,
  onTur,
  onKaldir,
  onDegistir,
  onSheet,
  onIlkBaslik,
}: {
  pre: Onizleme
  kaynak: Kaynak
  tur: Tur
  ilkBaslik: boolean
  busy: boolean
  onTur: (t: Tur) => void
  /** 18F: kaynağı kaldır (sihirbaz boş Kaynak adımına döner) */
  onKaldir: () => void
  /** 18F: dosya seçicisini açar; seçilen dosya bunun yerine geçer (yalnız dosya kaynağında) */
  onDegistir?: () => void
  onSheet: (s: string) => void
  onIlkBaslik: (v: boolean) => void
}) {
  const o = pre.turOnerisi
  return (
    <div className="dui-stack">
      <Card
        title={
          <>
            <Icon name="file-x" /> {kaynak.tur === 'dosya' ? kaynak.file.name : 'Yapıştırılan metin'}
          </>
        }
        sub={[kaynak.tur === 'dosya' ? fmtBytes(kaynak.file.size) : null, `${fmtInt(pre.total) ?? '—'} satır`, `${fmtInt(pre.headers.length)} sütun`].filter(Boolean).join(' · ')}
        right={
          <span className="dui-toolbar">
            <OkumaDurumu busy={busy} />
            {onDegistir && (
              <Button icon="file-spreadsheet" data-odak="degistir" disabled={busy} onClick={onDegistir}>
                Başka dosya seç
              </Button>
            )}
            <Button icon="x" onClick={onKaldir}>
              {kaynak.tur === 'dosya' ? 'Dosyayı kaldır' : 'Yapıştırılanı kaldır'}
            </Button>
          </span>
        }
        gap="tight"
      >
        <div className="dui-form-row">
          {pre.sheets.length > 1 && (
            <Field label="Sayfa">
              <Select value={pre.sheet ?? ''} disabled={busy} onChange={(e) => onSheet(e.target.value)} options={pre.sheets.map((s) => ({ value: s, label: s }))} />
            </Field>
          )}
        </div>
        {kaynak.tur === 'pano' && (
          <Checkbox label="İlk satır başlık" hint={pre.ilkSatirBaslik !== null ? 'program tahmin etti — yanlışsa değiştirin' : undefined} checked={ilkBaslik} disabled={busy} onChange={(e) => onIlkBaslik(e.target.checked)} />
        )}
        {pre.uyarilar.map((u, i) => (
          <NoticeCard key={i} kind="kismi" title={u.text} />
        ))}
        <OnizlemeTablosu pre={pre} />
      </Card>
      {kaynak.tur === 'pano' && (
        <fieldset className="dui-stack">
          <legend>
            <strong>Bu yapıştırma ne?</strong>
          </legend>
          <div className="dui-grid-2">
            <TurKarti
              on={tur === 'zengin'}
              title="Zenginleştirme"
              text="Mevcut kayıtlara bilgi ekler; yeni sipariş oluşturmaz."
              oneri={o?.tur === 'zenginlestirme' ? o.gerekce : null}
              onPick={() => onTur('zengin')}
            />
            <TurKarti
              on={tur === 'tam'}
              title="Tam kayıt"
              text="Satırlar yeni kayıt olarak eklenir ya da günceller."
              oneri={o?.tur === 'tam_kayit' ? o.gerekce : null}
              onPick={() => onTur('tam')}
            />
          </div>
          {o?.tur === 'belirsiz' && o.gerekce && <NoticeCard kind="kismi" title="Tür önerilemedi">{o.gerekce}</NoticeCard>}
        </fieldset>
      )}
    </div>
  )
}

function TurKarti({ on, title, text, oneri, onPick }: { on: boolean; title: string; text: string; oneri: string | null; onPick: () => void }) {
  return (
    <Card title={<Checkbox label={<strong>{title}</strong>} checked={on} onChange={onPick} />} right={oneri ? <StatusBadge kind="normal">önerilen</StatusBadge> : undefined} gap="tight" className={on ? 'dui-card--on' : undefined}>
      <span>{text}</span>
      {oneri && <span className="dui-card__sub">{oneri}</span>}
    </Card>
  )
}

function OnizlemeTablosu({ pre }: { pre: Onizleme }) {
  if (pre.rows.length === 0) return <EmptyState kind="veri-yok" title="Okunan satır yok" />
  return (
    <div className="dui-stack dui-ia-ara-2">
      <MiniTable
        tabloAdi="İlk satırlar"
        label="İlk satırlar"
        head={['#', ...pre.headers]}
        turler={['sayi']}
        rows={pre.rows.map((r, i) => ({ key: String(i), cells: [fmtInt(i + 1), ...pre.headers.map((_, c) => <Num key={c}>{r[c] ?? ''}</Num>)] }))}
      />
      {pre.total !== null && pre.total > pre.rows.length && <p className="dui-card__sub">… {fmtInt(pre.total - pre.rows.length)} satır daha</p>}
    </div>
  )
}

const SUPHE_METNI: Record<string, string> = {
  kismi_eslesme: 'başlık alan adıyla birebir değil',
  tur_celiskisi: 'sütundaki değerler bu alanın türüne uymuyor',
  belirsiz_baslik: 'başlık birden çok anlama gelebilir',
}

/**
 * Satırın seçenekleri (T11A): başka satırda KULLANILAN alan düşer — liste eşledikçe kısalır. "Serbest alan olarak sakla"
 * hep vardır; satırın kendi seçimi en üstte; ardından eşlenmemiş zorunlu alanlar, sonra diğerleri.
 */
export function eslemeSecenekleri(type: VeriTuru, byCol: Record<number, string>, col: number, bosEtiket = 'serbest alan olarak sakla'): SearchOption[] {
  const own = byCol[col] ?? ''
  const used = new Set(Object.entries(byCol).filter(([c, v]) => v && Number(c) !== col).map(([, v]) => v))
  const free = type.fields.filter((f) => !used.has(f.key) && f.key !== own)
  const ownField = type.fields.find((f) => f.key === own)
  return [
    { value: '', label: bosEtiket },
    ...(ownField ? [{ value: ownField.key, label: ownField.required ? `${ownField.label} (zorunlu)` : ownField.label, group: 'Seçili' }] : []),
    ...free.filter((f) => f.required).map((f) => ({ value: f.key, label: f.label, group: 'Zorunlu (eşlenmemiş)' })),
    ...free.filter((f) => !f.required).map((f) => ({ value: f.key, label: f.label, group: 'Diğer alanlar' })),
  ]
}

/**
 * Eşleme ataması (tek kaynak): `col` sütununu `f` alanına eşler. Bir alan TEK sütuna eşlenir — aynı alanı taşıyan
 * öteki sütun serbest alana döner (seçenek listesindeki "kullanılan alan düşer" süzgecinin arkasındaki ikinci hat).
 */
export function eslemeAta(byCol: Record<number, string>, col: number, f: string): Record<number, string> {
  const n: Record<number, string> = {}
  for (const [c, v] of Object.entries(byCol)) if (v && Number(c) !== col && v !== f) n[Number(c)] = v
  if (f) n[col] = f
  return n
}

/**
 * Önizleme satırlarında dolu olup eşlenmemiş (serbest alana gidecek) sütunlar. `alan`: sunucunun bu sütun için ÖNERDİĞİ
 * ve şüpheli saymadığı alan (tek tıkla eşlenir). `kontrol`: sunucunun şüpheli işaretlediği aday (tür çelişkisi, belirsiz
 * başlık, kısmi eşleşme) — tek tıkla SUNULMAZ, yalnız "kontrol edin: X olabilir (neden)" metni (T11B, DENETIM-T11 Ş1).
 */
export function kacanSutunlar(pre: Onizleme, type: VeriTuru, byCol: Record<number, string>) {
  const used = new Set(Object.values(byCol).filter(Boolean))
  const sug = pre.suggested[type.key] ?? {}
  const sup = pre.supheli[type.key] ?? []
  const supheliAlan = new Set(sup.map((x) => x.alan))
  const n = pre.rows.length
  return pre.headers
    .map((h, i) => {
      if (byCol[i]) return null
      if (pre.basliksiz[i]) return null // başlıksız sütun saklanmaz: alt barda adıyla söylenir, "saklanacak" listesine girmez
      const degerler = pre.rows.map((r) => String(r[i] ?? '').trim())
      const dolu = degerler.filter(Boolean).length
      if (!dolu) return null
      // öneri yalnız sunucunun eşleme verisinden (suggested_mappings / suspect_mappings) — yeni eşleştirme kuralı yok
      const aday = Object.entries(sug).find(([f, c]) => c === i && !used.has(f) && !supheliAlan.has(f))?.[0] ?? null
      const alan = aday ? (type.fields.find((f) => f.key === aday) ?? null) : null
      const s = alan ? undefined : sup.find((x) => x.sutun === i && !used.has(x.alan))
      const sAlan = s ? type.fields.find((f) => f.key === s.alan) : undefined
      const kontrol = s && sAlan ? { alan: sAlan, neden: [SUPHE_METNI[s.tur] ?? 'şüpheli eşleme', s.neden].filter(Boolean).join(' · ') } : null
      return { i, h: h || `${i + 1}. sütun`, dolu, oran: n ? dolu / n : 0, ornek: degerler.find(Boolean) ?? '', alan, kontrol }
    })
    .filter((x): x is NonNullable<typeof x> => x !== null)
    .sort((x, y) => Number(!!y.alan) - Number(!!x.alan) || Number(!!y.kontrol) - Number(!!x.kontrol) || y.oran - x.oran || x.i - y.i)
}

const KACAN_EN_COK = 8

// ── Eşleme panosu modeli (mesaj11 M1/M2/M5) ────────────────────────────────────
/** `onay`: kullanıcının onayladığı ya da kendisinin kurduğu eşleme (sütun → alan) — sunucuya YALNIZ bu gider.
 *  `oneri`: başlıktan tahmin; "öneri · onaylayın" diye görünür, onaylanmadan uygulanmaz. Bir sütun ve bir alan ikisinden
 *  yalnız birinde, yalnız bir kez bulunur. */
export interface Pano {
  onay: Record<number, string>
  oneri: Record<number, string>
  /** Tur 35C: eşlenmemiş dolu sütunlar toplu "Yok say" (store_unmapped false); yoksa Sakla */
  yokSay?: boolean
}
const BOS_PANO: Pano = { onay: {}, oneri: {} }

/** Sütun ya da alan kullanımda mı (onaylı + öneri birlikte). */
export const panoKullanim = (p: Pano): Record<number, string> => ({ ...p.oneri, ...p.onay })

/**
 * Panonun ilk hâli. Kayıtlı eşleme verilirse başlığı BİREBİR (Türkçe katlamayla) uyan sütunlar "onaylı" gelir
 * (kullanıcı o eşlemeyi daha önce kurdu); kalan sütunlara sunucunun başlık önerisi "öneri" olarak eklenir.
 */
/**
 * Tur 16A: önerilerin kaynağı — tanıma motorunun geçen kanıtlarına göre (başlık adı / sütun içeriği). Motor yoksa öneri
 * başlık adı benzerliğindendir. Metin önerinin gerçekte nereden geldiğini söyler; başlığı veri satırı olan dosyada
 * "başlık adına göre" yazmaz.
 */
export function oneriKaynagi(pano: Pano, tanima: Record<string, AlanTanima> | null): string {
  if (!tanima) return 'başlık adına göre'
  let baslik = false
  let icerik = false
  for (const [c, f] of Object.entries(pano.oneri)) {
    const a = tanima[f]
    if (!a || a.sutun !== Number(c)) continue
    for (const k of a.kanitlar) {
      if (!k.gecti) continue
      if (k.tur === 'baslik') baslik = true
      else icerik = true
    }
  }
  if (baslik && icerik) return 'başlık adına ve sütun içeriğine göre'
  if (icerik) return 'sütun içeriğine göre'
  if (baslik) return 'başlık adına göre'
  return 'tanıma kanıtlarına göre'
}

const PANO_EN_AZ = 280
const PANO_ALT_PAY = 24
/**
 * Tur 16A: üç bölgeli pano görünür alana sığar — bölge yüksekliği = pencere − panonun sayfadaki üst konumu − sabit alt
 * çubuk (en az 280 px). Üstteki içerik (geri al bildirimi, tanıma özeti) değişince yeniden hesaplanır.
 */
function usePanoSigdir(ref: RefObject<HTMLDivElement | null>, acik = true) {
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const hesapla = () => {
      const ust = el.getBoundingClientRect().top + window.scrollY
      const alt = document.querySelector<HTMLElement>('[data-testid="pano-alt-bar"]')?.offsetHeight ?? 0
      const h = Math.max(PANO_EN_AZ, Math.round(window.innerHeight - ust - alt - PANO_ALT_PAY))
      el.style.setProperty('--dui-lanes-h', `${h}px`)
    }
    hesapla()
    window.addEventListener('resize', hesapla)
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(hesapla)
    if (ro && el.parentElement) ro.observe(el.parentElement)
    return () => {
      window.removeEventListener('resize', hesapla)
      ro?.disconnect()
    }
  }, [ref, acik])
}

export function panoBaslat(pre: Onizleme, type: VeriTuru, sablon: Sablon | null): Pano {
  const onay: Record<number, string> = {}
  if (sablon) {
    const alanlar = new Set(type.fields.map((f) => f.key))
    for (const [f, baslik] of Object.entries(sablon.eslem)) {
      if (!alanlar.has(f)) continue
      const b = katla(baslik.trim())
      const col = pre.headers.findIndex((h, i) => !pre.basliksiz[i] && onay[i] === undefined && katla(h.trim()) === b)
      if (col >= 0) onay[col] = f
    }
  }
  const tutulan = new Set(Object.values(onay))
  const oneri: Record<number, string> = {}
  // Mesaj 13: tanıma motoru varsa kesin + öneri ondan (kanıtlı); yoksa başlık önerisi. Hepsi onay bekler (sessiz uygulama yok).
  const tn = pre.akilli?.tanima
  const kaynakOneri: Record<string, string> = tn?.turler[type.key]
    ? (() => {
        const t = tanimaOnerileri(tn, type.key, new Set(type.fields.map((f) => f.key)))
        return { ...t.oneri, ...t.kesin }
      })()
    : invertMapping(pre.suggested[type.key])
  for (const [c, f] of Object.entries(kaynakOneri)) {
    if (onay[Number(c)] === undefined && !tutulan.has(f)) oneri[Number(c)] = f
  }
  return { onay, oneri }
}

/**
 * `col` sütununu `f` alanına ONAYLI eşler (`f` boşsa çözer). Alanı tutan öteki sütun (onaylı ya da öneri) serbest kalır —
 * çakışmada "yerini alır" kuralı; `serbest` o sütundur. `col`un kendi önerisi düşer.
 */
/** Tur 35C: eşleme değişse de toplu "Yok say" kararı panoda kalır. */
const yokSayKalir = (p: Pano): Pick<Pano, 'yokSay'> => (p.yokSay ? { yokSay: true } : {})

export function panoAta(p: Pano, col: number, f: string): { pano: Pano; serbest: number | null } {
  let serbest: number | null = null
  if (f) for (const [c, v] of Object.entries(panoKullanim(p))) if (v === f && Number(c) !== col) serbest = Number(c)
  const oneri: Record<number, string> = {}
  for (const [c, v] of Object.entries(p.oneri)) if (Number(c) !== col && v !== f) oneri[Number(c)] = v
  return { pano: { onay: eslemeAta(p.onay, col, f), oneri, ...yokSayKalir(p) }, serbest }
}

/** Önerileri onaylar (öneriden onaya taşır). */
/** Tur 20B: iki sütunun alanlarını yer değiştirir (B ↔ E önerisi); kullanıcı kararı olduğundan ikisi de onaylı olur. */
export function panoDegistir(p: Pano, a: number, b: number): Pano {
  const k = panoKullanim(p)
  const sil = (m: Record<number, string>) => Object.fromEntries(Object.entries(m).filter(([c]) => Number(c) !== a && Number(c) !== b)) as Record<number, string>
  const onay = sil(p.onay)
  const oneri = sil(p.oneri)
  if (k[a]) onay[b] = k[a]!
  if (k[b]) onay[a] = k[b]!
  return { onay, oneri, ...yokSayKalir(p) }
}

export function panoOnayla(p: Pano, cols: number[]): Pano {
  const onay = { ...p.onay }
  const oneri = { ...p.oneri }
  for (const c of cols) {
    if (oneri[c] === undefined) continue
    onay[c] = oneri[c]!
    delete oneri[c]
  }
  return { onay, oneri, ...yokSayKalir(p) }
}

/** Kaydedilecek eşleme: alan → başlık metni. Başlıksız sütun kaydedilmez (başlıkla yeniden bulunamaz). */
export function sablonEslemi(pre: Onizleme, onay: Record<number, string>): Record<string, string> {
  const out: Record<string, string> = {}
  for (const [c, f] of Object.entries(onay)) if (f && !pre.basliksiz[Number(c)]) out[f] = pre.headers[Number(c)] ?? ''
  return out
}

/** Kayıtlı eşlemenin bu dosyaya başlık uyumu: kayıttaki başlıklardan kaçı dosyada birebir var (oran değil sayı). */
export function sablonUyumu(pre: Onizleme, s: Sablon): { bulunan: number; toplam: number } {
  const basliklar = new Set(pre.headers.map((h, i) => (pre.basliksiz[i] ? null : katla(h.trim()))).filter((x): x is string => x !== null))
  const degerler = Object.values(s.eslem)
  return { bulunan: degerler.filter((b) => basliklar.has(katla(b.trim()))).length, toplam: degerler.length + s.eskiBicim }
}

type PanoGrup = 'zorunlu' | 'baglanti' | 'analiz'
const GRUP_AD: Record<PanoGrup, string> = { zorunlu: 'Zorunlu', baglanti: 'Bağlantı', analiz: 'Analiz açar' }
const GRUPLAR: PanoGrup[] = ['zorunlu', 'baglanti', 'analiz']
const alanGrubu = (f: Alan): PanoGrup => (f.required ? 'zorunlu' : BAGLANTI_ALANLARI.has(f.key) ? 'baglanti' : 'analiz')
const alanIpucu = (dt: string, f: Alan): string | null => (guncelTur(dt) === 'orders' ? (SIPARIS_ALAN_ACAR[f.key] ?? null) : null)
const ARAMA_ESIGI = 60

/** Sütun özeti önizleme satırlarından (tüm dosya değil): doluluk yüzdesi ve ilk dolu örnek. */
function sutunOzeti(pre: Onizleme, i: number) {
  const degerler = pre.rows.map((r) => String(r[i] ?? '').trim())
  const dolu = degerler.filter(Boolean).length
  return { pct: pre.rows.length ? (dolu / pre.rows.length) * 100 : null, ornek: degerler.find(Boolean) ?? null, dolu }
}

type Secim = { tur: 'sutun'; i: number } | { tur: 'alan'; key: string } | null
const yukCoz = (y: string): Secim => {
  if (y.startsWith('sutun:')) {
    const i = Number(y.slice(6))
    return Number.isInteger(i) ? { tur: 'sutun', i } : null
  }
  return y.startsWith('alan:') ? { tur: 'alan', key: y.slice(5) } : null
}

function EslemePanosu({
  pre,
  type,
  pano,
  onPano,
  sablonAdi,
  yeniden = false,
  onBaslikSatiri,
  paketOrnek,
}: {
  pre: Onizleme
  type: VeriTuru
  pano: Pano
  onPano: (p: Pano) => void
  sablonAdi: string | null
  /** Tur 25A: yeniden eşleme — seçici altında önceki → yeni fark çipi */
  yeniden?: boolean
  /** Tur 25A: ızgarada satır numarasından "Başlık satırı yap" (dosya satırı, 0 tabanlı); verilmezse eylem yok */
  onBaslikSatiri?: (satir: number) => void
  /** Tur 25A: paket (tür kartı → "Eşlemeyi düzelt") — türün tüm dosyalarından örnek satırlar */
  paketOrnek?: PaketOrnek[]
}) {
  const [secim, setSecim] = useState<Secim>(null)
  // Tur 25A (Mesaj 19): ızgarada eşleme — panonun ilk hâli (kaynak işareti, fark çipi); tür değişince yeniden alınır
  const [bas, setBas] = useState<{ tur: string; pano: Pano }>({ tur: type.key, pano })
  if (bas.tur !== type.key) setBas({ tur: type.key, pano })
  const [acSinyal, setAcSinyal] = useState<Record<number, number>>({})
  const [gorunumAc, setGorunumAc] = useState<number | null>(null)
  const [panoAcik, setPanoAcik] = useState(false)
  const [alanlarAcik, setAlanlarAcik] = useState(false)
  const dar = useMedia(MQ_TABLET_DOWN)
  // Tur 20B (Mesaj 16): dosya ızgarası <-> eşleme satırı vurgusu, sütun kimlik kartı, telefonda alt sayfa
  const sih = pre.sihirbaz ?? null
  const [vurgu, setVurgu] = useState<number | null>(null)
  const [sayfa, setSayfa] = useState<'kart' | 'izgara' | null>(null)
  const telefon = useMedia(MQ_PHONE)
  const [ara, setAra] = useState('')
  const [serbestKalan, setSerbestKalan] = useState<number[]>([])
  const [geri, setGeri] = useState<{ mesaj: string; onceki: Pano; n: number } | null>(null)
  const kullanim = panoKullanim(pano)
  const alanSutunu = new Map(Object.entries(kullanim).map(([c, f]) => [f, Number(c)]))
  const sup = pre.supheli[type.key] ?? []
  const saklar = SERBEST_SAKLAYAN.has(type.key)
  const ad = (i: number) => pre.headers[i] || `${i + 1}. sütun`
  const alan = (k: string) => type.fields.find((f) => f.key === k)
  const supheliOneri = (col: number, f: string) => sup.find((s) => s.sutun === col && s.alan === f) ?? null
  // Mesaj 13: güven seviyesi (kesin / öneri / aday yok) — motor kararı; yalnız aynı sütuna bakıyorsa gösterilir
  const tanima = pre.akilli?.tanima?.turler[type.key] ?? null
  const kesisim = pre.akilli?.tanima?.kesisim ?? null
  const seviye = (f: string, c: number) => (tanima?.[f]?.sutun === c ? tanima[f]! : null)
  const bekleyenKademe = (k: 'KESIN' | 'ONERI') =>
    Object.entries(pano.oneri).flatMap(([c, f]) => (seviye(f, Number(c))?.kademe === k ? [Number(c)] : []))

  useEffect(() => {
    if (!secim) return
    const esc = (e: globalThis.KeyboardEvent) => e.key === 'Escape' && setSecim(null)
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [secim])

  function ata(col: number, f: string) {
    const { pano: yeni, serbest } = panoAta(pano, col, f)
    setSerbestKalan((s) => [...s.filter((x) => x !== col && x !== serbest), ...(serbest !== null ? [serbest] : [])])
    if (serbest !== null) setGeri({ mesaj: `“${ad(col)}” → ${alan(f)?.label ?? f} eşlendi; önceki “${ad(serbest)}” serbest kaldı.`, onceki: pano, n: (geri?.n ?? 0) + 1 })
    setSecim(null)
    onPano(yeni)
  }
  const coz = (col: number) => {
    setSerbestKalan((s) => s.filter((x) => x !== col))
    onPano(panoAta(pano, col, '').pano)
  }
  /** tıkla-tıkla / Enter: sütun seçiliyken alana (ya da alan seçiliyken sütuna) dokunmak eşler; aynısına dokunmak bırakır. */
  function dokun(h: NonNullable<Secim>) {
    if (secim?.tur === 'sutun' && h.tur === 'alan') return ata(secim.i, h.key)
    if (secim?.tur === 'alan' && h.tur === 'sutun') return ata(h.i, secim.key)
    setSecim(secim && JSON.stringify(secim) === JSON.stringify(h) ? null : h)
  }
  const birak = (hedefAlan: string) => (y: string) => {
    const s = yukCoz(y)
    if (s?.tur === 'sutun') ata(s.i, hedefAlan)
  }

  // sol: eşlenmemiş dosya sütunları
  const solHepsi = pre.headers.map((_, i) => i).filter((i) => kullanim[i] === undefined)
  const q = katla(ara.trim())
  const sol = q ? solHepsi.filter((i) => katla(ad(i)).includes(q)) : solHepsi
  // orta: eşlenen alanlar (onaylı + öneri) gruplarla; sağ: boş alanlar
  const esli = (g: PanoGrup) => type.fields.filter((f) => alanGrubu(f) === g && alanSutunu.has(f.key))
  const bos = (g: PanoGrup) => type.fields.filter((f) => alanGrubu(f) === g && !alanSutunu.has(f.key))
  const toplu = (fs: Alan[]) => fs.map((f) => alanSutunu.get(f.key)!).filter((c) => pano.oneri[c] !== undefined && !supheliOneri(c, pano.oneri[c]!))
  const onayliSay = Object.keys(pano.onay).length
  const bekleyen = Object.keys(pano.oneri).length
  const topluHepsi = toplu(type.fields)
  // Tur 25A EK: "N kaldı" yalnız bu raporda beklenen alanlardan (başka rapordan gelen / hesaplanan alan eksik sayılmaz)
  const kalan = kalanBeklenen(type.fields, (k) => alanSutunu.has(k))
  const [hedefAcik, setHedefAcik] = useState<Record<string, boolean>>({})
  const kacan = kacanSutunlar(pre, type, kullanim)
  const sk = serbestKalanlar(pre, type, kullanim)
  // şüphe satırında görünüyorsa (öneri satırı ya da soldaki sütun) ayrı kartta tekrarlanmaz
  const supAcikta = sup.filter((s) => (s.sutun === null ? true : s.onerildi ? pano.oneri[s.sutun] !== s.alan : kullanim[s.sutun] !== undefined))
  const secili = secim?.tur === 'sutun' ? secim.i : null
  const kesinBekleyen = bekleyenKademe('KESIN')
  const oneriBekleyen = bekleyenKademe('ONERI')
  const kesinSay = type.fields.filter((f) => tanima?.[f.key]?.kademe === 'KESIN' && alanSutunu.get(f.key) === tanima[f.key]!.sutun).length
  const adayYok = type.fields.filter((f) => tanima?.[f.key]?.kademe === 'ADAY_YOK' && !alanSutunu.has(f.key))
  const kaynak = oneriKaynagi(pano, tanima)
  const lanesRef = useRef<HTMLDivElement>(null)
  usePanoSigdir(lanesRef, panoAcik)
  const supheMap = sutunSuphesi(sih, sup.map((s) => ({ sutun: s.sutun, neden: SUPHE_METNI[s.tur] ?? 'şüpheli eşleme' })))
  const kritikAlanlar = sih ? kritikOtomatik(type.fields, kullanim, pre.suggested[type.key]) : []
  const saglamaDrm = sih ? saglamaDurumu(sih, type.key, kullanim, pre.suggested[type.key]) : 'guncel'
  const alanAdi = (k: string) => alan(k)?.label ?? k
  const benzerlik = (i: number) => {
    const f = kullanim[i]
    if (!f) return <span className="dui-card__sub">Eşlenmedi</span>
    const sv = seviye(f, i)
    return (
      <span>
        <strong>{alanAdi(f)}</strong>
        {sv?.puan != null ? (
          <>
            {' · puan '}
            <Num>{fmtInt(Math.round(sv.puan))}</Num>
          </>
        ) : (
          ' · motor puanı yok'
        )}
        {sv?.kanit ? <span className="dui-card__sub">{` · ${sv.kanit}`}</span> : null}
      </span>
    )
  }
  /** satıra gelince/odaklanınca ızgarada sütun vurgulanır; karta dokununca telefonda alt sayfa açılır */
  const satirOdak = (c: number) => ({ onMouseEnter: () => setVurgu(c), onFocus: () => setVurgu(c) })
  function kartAc(c: number) {
    setVurgu(c)
    if (telefon) setSayfa('kart')
    else document.querySelector(`[data-testid="izgara-sutun-${c}"]`)?.scrollIntoView?.({ block: 'nearest', inline: 'center' })
  }
  /** zorunlu çip / harita: sütuna kaydır (şeritteyse aç), istenirse seçicisini aç */
  function sutunaGit(c: number, ac: boolean) {
    setGorunumAc(c)
    setVurgu(c)
    if (ac) setAcSinyal((s) => ({ ...s, [c]: (s[c] ?? 0) + 1 }))
    else requestAnimationFrame(() => document.querySelector(`[data-testid="izgara-sutun-${c}"]`)?.scrollIntoView?.({ block: 'nearest', inline: 'center' }))
  }
  const ortak = { pre, type, pano, kullanim, ata, coz }
  const kacanAlan = new Set(kacan.filter((k) => k.alan || k.kontrol).map((k) => k.i))
  // Tur 35C: toplu "Yok say" seçiliyse eşlenmeyen sütun saklanmaz — liste ve seçici metni buna göre
  const saklarEtkin = saklar && !pano.yokSay
  const alanlarListesi = <AlanlarListesi o={ortak} grup={alanGrubu} grupAd={GRUP_AD} ipucu={(f) => alanIpucu(type.key, f)} saklar={saklarEtkin} />
  const izgaraOl = (ust?: ReactNode) => (
    <IzgaraEsleme
      bas={ust}
      o={ortak}
      sih={sih}
      baslangic={bas.pano}
      sablonAdi={sablonAdi}
      yeniden={yeniden}
      saklar={saklar}
      supheMap={supheMap}
      seviye={seviye}
      vurgu={vurgu}
      onVurgu={setVurgu}
      onKart={kartAc}
      secenekler={(i) => eslemeSecenekleri(type, kullanim, i, saklarEtkin ? 'serbest alan olarak sakla' : saklar ? 'eşlenmedi (yok sayılır)' : 'eşlenmedi (bu türde saklanmaz)')}
      acSinyal={acSinyal}
      gorunumAc={gorunumAc}
      onBaslikSatiri={onBaslikSatiri}
      kacanAlan={kacanAlan}
      paketSatirlari={paketOrnek}
      yokSay={!!pano.yokSay}
      onYokSay={yeniden ? undefined : (v) => onPano({ ...pano, yokSay: v })}
    />
  )
  const izgara = izgaraOl()
  const izgaraBasli = izgaraOl(
    <span className="dui-toolbar">
      <h2 className="dui-card__title">Dosya</h2>
      {sih ? (
        <Bilgi label="Dosya: açıklama" title="Dosya">
          Kimlik kartı ve sağlama dosyanın tamamından; hücre denetimi örnek satırlardan.
        </Bilgi>
      ) : (
        <span className="dui-card__sub">{`önizlemedeki ${fmtInt(pre.rows.length)} satır`}</span>
      )}
    </span>,
  )
  /** Hedef alanlar listesinin bir alanı (Tur 25A EK: `not` = katlanmış gruplarda sunucunun kaynak etiketi) */
  const hedefSatiri = (f: Alan, not: boolean) => {
    const ip = alanIpucu(type.key, f)
    return (
      <DropArea key={f.key} className={f.required ? 'dui-droparea--req' : undefined} accepts={(y) => yukCoz(y)?.tur === 'sutun'} onDrop={birak(f.key)} testId={`hedef-${f.key}`}>
        <DragItem payload={`alan:${f.key}`} label={`${f.label} alanı`} className="dui-dragitem--flat" selected={secim?.tur === 'alan' && secim.key === f.key} onActivate={() => dokun({ tur: 'alan', key: f.key })}>
          <span className="dui-dragitem__row">
            <strong>
              {f.label} {BAGLANTI_ALANLARI.has(f.key) && <Icon name="link" size={13} label="bağlantı alanı" />}
            </strong>
            {f.required && <StatusBadge kind="uyari">zorunlu</StatusBadge>}
            {f.taninan && <Chip label="tanınan" />}
            {(ip || BAGLANTI_KAYIP[f.key]) && (
              <InfoTip label={`${f.label} ne açar`} align="end">
                {ip ? `${f.label} → ${ip}.` : ''}
                {BAGLANTI_KAYIP[f.key] ? ` Eşlenmezse uyarı verir, engellemez: ${BAGLANTI_KAYIP[f.key]}.` : ''}
              </InfoTip>
            )}
          </span>
          {not && f.kaynakNotu && <span className="dui-dragitem__note">{f.kaynakNotu}</span>}
          {secili !== null ? (
            <LinkButton onClick={() => ata(secili, f.key)}>Seçili sütunu buraya eşle</LinkButton>
          ) : (
            <span className="dui-dragitem__note">sütunu buraya bırakın</span>
          )}
        </DragItem>
        {tanima?.[f.key]?.kademe === 'ADAY_YOK' && (tanima[f.key]!.adaylar.length ?? 0) > 0 && (
          <AdayTablosu alanAdi={f.label} a={tanima[f.key]!} basliklar={pre.headers} onSec={(c) => ata(c, f.key)} />
        )}
      </DropArea>
    )
  }
  const kart =
    vurgu !== null ? (
      <SutunKarti pre={pre} sih={sih} i={vurgu} alanAdi={kullanim[vurgu] ? alanAdi(kullanim[vurgu]!) : null} benzerlik={benzerlik(vurgu)} />
    ) : null

  return (
    <div className="dui-stack">
      <SecHead
        title="Sütun eşleme"
        sub={sablonAdi ? `${type.label} · kayıtlı eşleme (öğrenilmiş): ${sablonAdi} · öneriler ${kaynak}; siz onaylayın` : `${type.label} · öneriler ${kaynak}; siz onaylayın`}
        end={
          <span className="dui-toolbar">
            <Chip icon="lock" label="yalnız yönetici" />
            <span className="dui-card__sub" data-testid="kalan-alan">
              <Num>{fmtInt(kalan)}</Num> alan kaldı
            </span>
            {/* Tur 22C: kullanım ve doluluk kapsamı (eskiden sayfa altında yardımcı satır) — yazı aynen, (i) arkasında */}
            <Bilgi label="Sütun eşleme: kullanım" title="Kullanım" align="end" testId="esleme-kullanim">
              {pre.rows.length ? (
                <>
                  Doluluk ve örnek önizlemedeki <Num>{fmtInt(pre.rows.length)}</Num> satırdan; tüm dosya için değil.{' '}
                </>
              ) : (
                'Örnek satır yok: saklanan dosyadan yalnız başlıklar okundu. '
              )}
              Sütunu sürükleyin ya da seçip alana tıklayın; Tab gezer, Enter seçer, Esc vazgeçer.
            </Bilgi>
          </span>
        }
      />
      <ZorunluSerit o={ortak} tanima={tanima} telefon={telefon} onGit={sutunaGit} alanlar={alanlarListesi} />
      {tanima && (
        <div className="dui-toolbar" data-testid="tanima-ozet" role="group" aria-label="Tanıma özeti">
          <span>
            <Num>{fmtInt(kesinSay)}</Num> alan kendiliğinden tanındı <span className="dui-card__sub">iki bağımsız kanıtla</span>
          </span>
          <LinkButton onClick={() => document.getElementById('esli-alanlar')?.scrollIntoView({ block: 'start' })}>Gözden geçir</LinkButton>
          <Button icon="check" disabled={!kesinBekleyen.length} onClick={() => onPano(panoOnayla(pano, kesinBekleyen))}>
            Tümünü onayla
          </Button>
          {oneriBekleyen.length > 0 && (
            <>
              <span>
                <Num>{fmtInt(oneriBekleyen.length)}</Num> öneri tıklamanızı bekliyor
              </span>
              <Button icon="check" onClick={() => onPano(panoOnayla(pano, oneriBekleyen))}>{`${fmtInt(oneriBekleyen.length)} öneriyi onayla`}</Button>
            </>
          )}
          {adayYok.length > 0 && <StatusBadge kind="tehlike">{`${fmtInt(adayYok.length)} alan: aday yok`}</StatusBadge>}
          {kesisim?.durum === 'veri_yok' && <span className="dui-card__sub">{kesisim.metin ?? 'Veritabanı boş: örtüşme kanıtı yok'}</span>}
        </div>
      )}
      <div className="dui-meterbar" data-testid="pano-ozet">
        {GRUPLAR.map((g) => {
          const fs = type.fields.filter((f) => alanGrubu(f) === g)
          if (!fs.length) return null
          return (
            <span key={g} className="dui-meterbar__item">
              <span>
                {GRUP_AD[g]}{' '}
                <Num>
                  {fmtInt(esli(g).length)} / {fmtInt(fs.length)}
                </Num>
              </span>
              <span className="dui-segbar" aria-hidden="true">
                {fs.map((f) => {
                  const c = alanSutunu.get(f.key)
                  return <span key={f.key} data-on={c === undefined ? undefined : pano.onay[c] !== undefined ? 'true' : 'pending'} />
                })}
              </span>
            </span>
          )
        })}
        <span className="dui-meterbar__end">
          {bekleyen > 0 ? (
            <>
              <StatusBadge kind="uyari">{`${fmtInt(bekleyen)} öneri onay bekliyor`}</StatusBadge>
              {!tanima && (
                <Button icon="check" disabled={!topluHepsi.length} onClick={() => onPano(panoOnayla(pano, topluHepsi))}>
                  Tümünü onayla
                </Button>
              )}
            </>
          ) : (
            <span className="dui-card__sub">
              <Num>{fmtInt(onayliSay)}</Num> onaylı eşleme
            </span>
          )}
          <span className="dui-card__sub">
            <Icon name="bookmark" /> Kayıtlı eşleme: {sablonAdi ?? 'yok'}
          </span>
        </span>
      </div>
      {geri && (
        <UndoNotice
          key={geri.n}
          message={geri.mesaj}
          onUndo={() => {
            onPano(geri.onceki)
            setSerbestKalan([])
            setGeri(null)
          }}
          onDismiss={() => setGeri(null)}
        />
      )}
      {/* istisna: yer değiştirme önerisi yalnız sunucu önerdiyse görünür; sağlamanın kendisi alt çubukta tek satır */}
      {sih && <YerDegistirmeOnerisi sih={sih} durum={saglamaDrm} onDegistir={(a, b) => onPano(panoDegistir(pano, a, b))} />}
      {/* Tur 25A (Mesaj 19): varsayılan görünüm = seçiciler + ızgara + zorunlu şerit; alan odaklı bakış 1440'ta sağ ray,
          dar ekranda üstte katlanır, telefonda zorunlu çipinin alt sayfası. İkisi de AYNI panoyu düzenler. */}
      {telefon ? (
        izgara
      ) : (
        <div className="dui-gridrail dui-gridrail--sigdir" data-testid="izgara-ve-kart">
          {/* Tur 75: kart başlığı ızgaranın araç satırının başında — ayrı başlık satırı yok, ızgara ekrana sığsın */}
          <Card>{izgaraBasli}</Card>
          <YapisikPanel className="dui-stack" testId="alanlar-ray">
            {kart && (
              <Card title="Sütun kartı" gap="tight" right={<Button icon="x" variant="ghost" label="Sütun kartını kapat" onClick={() => setVurgu(null)} />}>
                {kart}
              </Card>
            )}
            <Card
              title="Alanlar"
              gap="tight"
              right={
                dar ? (
                  <Button icon={alanlarAcik ? 'chevron-up' : 'chevron-down'} variant="ghost" aria-expanded={alanlarAcik} onClick={() => setAlanlarAcik((a) => !a)}>
                    {alanlarAcik ? 'Alanları gizle' : 'Alanları göster'}
                  </Button>
                ) : undefined
              }
            >
              {(!dar || alanlarAcik) && alanlarListesi}
            </Card>
          </YapisikPanel>
        </div>
      )}
      <div className="dui-toolbar">
        <Button icon={panoAcik ? 'chevron-up' : 'chevron-down'} variant="ghost" aria-expanded={panoAcik} aria-controls="alan-odakli-pano" onClick={() => setPanoAcik((a) => !a)}>
          {panoAcik ? 'Alan odaklı panoyu gizle' : 'Alan odaklı pano'}
        </Button>
      </div>
      {panoAcik && (
      <div className="dui-lanes dui-lanes--fit" ref={lanesRef} data-testid="pano-bolgeler" id="alan-odakli-pano">
        <section className="dui-lane" aria-label="Dosya sütunları">
          <div className="dui-lane__head">
            <strong>Dosya sütunları</strong>
            <span className="dui-card__sub">
              <Num>{fmtInt(solHepsi.length)}</Num> eşlenmemiş{bekleyen > 0 ? ` · ${fmtInt(bekleyen)} öneri ortada` : ''}
            </span>
            <Bilgi label="Eşlenmeyen sütunlar: ne olur" title="Eşlenmeyen sütunlar" testId="serbest-bilgi">
              {`Eşlenmeyen ${fmtInt(sk.doluSerbest.length)} dolu sütun ${saklar ? 'serbest alan olarak saklanır' : 'bu türde saklanmaz'}`}
              {sk.basliksiz.length > 0 ? ` · ${fmtInt(sk.basliksiz.length)} başlıksız sütun saklanmaz (${sk.basliksiz.map((i) => pre.headers[i]).join(', ')})` : ''}
              {sk.bos.length > 0 ? ` · ${fmtInt(sk.bos.length)} sütun önizlemede boş` : ''}
            </Bilgi>
          </div>
          {pre.headers.length >= ARAMA_ESIGI && <Input icon="search" label="Sütun ara" placeholder="Sütun ara" value={ara} onChange={(e) => setAra(e.target.value)} />}
          {secili !== null && (
            <span className="dui-card__sub" role="status">
              Seçili: <strong>{ad(secili)}</strong> · sağdan bir alana tıklayın ya da Enter · Esc vazgeçer
            </span>
          )}
          <DropArea className="dui-lane__drop dui-lane__scroll" label="Eşlemeyi çözmek için buraya bırakın" accepts={(y) => yukCoz(y)?.tur === 'sutun'} onDrop={(y) => {
            const s = yukCoz(y)
            if (s?.tur === 'sutun' && kullanim[s.i] !== undefined) coz(s.i)
          }}>
            {sol.length === 0 && <span className="dui-card__sub">{q ? 'Aramaya uyan sütun yok.' : 'Tüm sütunlar eşlendi.'}</span>}
            {sol.map((i) => (
              <div key={i} className="dui-ia-icerik" {...satirOdak(i)}>
              <SolSutun
                pre={pre}
                type={type}
                i={i}
                ad={ad(i)}
                saklar={saklar}
                secili={secili === i}
                serbestKaldi={serbestKalan.includes(i)}
                supheli={sup.find((s) => s.sutun === i && !s.onerildi) ?? null}
                secenekler={eslemeSecenekleri(type, kullanim, i, saklar ? 'serbest alan olarak sakla' : 'eşlenmedi (bu türde saklanmaz)')}
                onDokun={() => dokun({ tur: 'sutun', i })}
                onAlanBirak={(y) => {
                  const s = yukCoz(y)
                  if (s?.tur === 'alan') ata(i, s.key)
                }}
                onSec={(f) => f && ata(i, f)}
                ozet={kartOzeti(sih?.kartlar[i] ?? null)}
                onKart={sih ? () => kartAc(i) : undefined}
              />
              </div>
            ))}
          </DropArea>
        </section>

        <section className="dui-lane" aria-label="Eşlenenler" id="esli-alanlar">
          <div className="dui-lane__head">
            <strong>Eşlenenler</strong>
            <span className="dui-card__sub">
              <Num>{fmtInt(onayliSay)}</Num> onaylı · <Num>{fmtInt(bekleyen)}</Num> öneri
            </span>
            {/* Tur 22C: öneri kuralı (eskiden bilgi kartı) — normal durumda yazı yok, (i) arkasında */}
            {bekleyen > 0 && (
              <Bilgi label="Öneriler: kural" title="Öneriler" align="end" testId="oneri-kurali">
                {`Öneriler ${kaynak} yapıldı; onaylamadan uygulanmaz.`}
              </Bilgi>
            )}
          </div>
          <div className="dui-lane__scroll" data-testid="orta-kaydirma">
          {GRUPLAR.map((g) => {
            const fs = esli(g)
            const hepsi = type.fields.filter((f) => alanGrubu(f) === g)
            if (!hepsi.length) return null
            const t = toplu(fs)
            return (
              <div key={g} className="dui-pairlist" role="group" aria-label={`${GRUP_AD[g]} eşlemeleri`}>
                <div className="dui-pairlist__head">
                  <strong>{GRUP_AD[g]}</strong>
                  <Num>
                    {fmtInt(fs.length)} / {fmtInt(hepsi.length)}
                  </Num>
                  {t.length > 0 ? <LinkButton onClick={() => onPano(panoOnayla(pano, t))}>{`Bu gruptaki ${fmtInt(t.length)} öneriyi onayla`}</LinkButton> : <span />}
                </div>
                {fs.length === 0 && <div className="dui-pairrow dui-card__sub">Bu grupta eşlenen alan yok.</div>}
                {fs.map((f) => {
                  const c = alanSutunu.get(f.key)!
                  const oneri = pano.oneri[c] !== undefined
                  const sp = oneri ? supheliOneri(c, f.key) : null
                  const oz = sutunOzeti(pre, c)
                  const ip = alanIpucu(type.key, f)
                  const sv = seviye(f.key, c)
                  // Tur 22C istisna hali: şüpheli satır amber + (i) — nedenler (i) içinde, satırda tek rozet
                  const supheNedeni = [
                    ...(sih ? (supheMap.get(c) ?? []) : []),
                    ...(sp ? [`${SUPHE_METNI[sp.tur] ?? 'şüpheli eşleme'} (önerildi — toplu onaya girmez, satırından onaylayın)${sp.neden ? ` · ${sp.neden}` : ''}`] : []),
                  ]
                  const kritikAlan = kritikAlanlar.some((k) => k.key === f.key)
                  return (
                    <div key={f.key} className="dui-ia-icerik" {...satirOdak(c)}>
                    <DropArea className="dui-droparea--row" accepts={(y) => yukCoz(y)?.tur === 'sutun'} onDrop={birak(f.key)}>
                      <DragItem payload={`sutun:${c}`} label={`${f.label} ← ${ad(c)}`} className="dui-dragitem--flat" selected={false} onActivate={secili !== null ? () => ata(secili, f.key) : undefined}>
                        <div
                          className="dui-pairrow"
                          data-pending={oneri ? 'true' : undefined}
                          data-tone={supheNedeni.length ? 'uyari' : undefined}
                          data-testid={`esli-${f.key}`}
                          data-vurgu={vurgu === c ? 'true' : undefined}
                        >
                          <span className="dui-pairrow__cell">
                            <strong>
                              {f.label} {BAGLANTI_ALANLARI.has(f.key) && <Icon name="link" size={13} label="bağlantı alanı" />}
                              {kritikAlan && (
                                <span data-testid={`kritik-rozet-${f.key}`}>
                                  {' '}
                                  <Chip label="kritik" />
                                </span>
                              )}
                            </strong>
                            <span className="dui-card__sub">{f.taninan ? 'tanınan alan' : (ip ?? '')}</span>
                          </span>
                          <Icon name="arrow-left" size={15} />
                          <span className="dui-pairrow__cell">
                            <span>
                              {sih && <Num className="dui-card__sub">{`${sutunHarfi(c)} · `}</Num>}
                              {ad(c)}
                              {supheNedeni.length > 0 && (
                                <span data-testid={`suphe-cipi-${f.key}`}>
                                  {' '}
                                  <StatusBadge kind="uyari">şüpheli</StatusBadge>
                                  <Bilgi label={`${f.label}: neden şüpheli`} title={`${sutunHarfi(c)} · ${ad(c)}`} testId={`suphe-bilgi-${f.key}`}>
                                    {supheNedeni.join(' · ')}
                                  </Bilgi>
                                </span>
                              )}
                              {sih && (
                                <>
                                  {' '}
                                  <Button icon="eye" variant="ghost" label={`${ad(c)} sütun kartı`} onClick={() => kartAc(c)} />
                                </>
                              )}
                            </span>
                            <Num className="dui-card__sub">{kartOzeti(sih?.kartlar[c] ?? null) ?? oz.ornek ?? (pre.rows.length ? 'boş' : 'örnek yok')}</Num>
                          </span>
                          <FillMeter pct={oz.pct} title="önizlemede dolu satır oranı" />
                          {/* Tur 16A: tek durum hücresi (motor seviyesi varsa onun rozeti) + ayrı eylem hücresi — üst üste binmez */}
                          {sv ? (
                            <SeviyeKanit a={sv} alanAdi={f.label} />
                          ) : oneri ? (
                            <span className="dui-pairrow__state" data-tone="uyari">
                              öneri · onaylayın
                            </span>
                          ) : (
                            <span className="dui-pairrow__state" data-tone="iyi">
                              <Icon name="check" size={14} /> onaylı
                            </span>
                          )}
                          {oneri ? (
                            <Button icon="check" label={`${f.label} önerisini onayla`} onClick={() => onPano(panoOnayla(pano, [c]))} />
                          ) : sv ? (
                            <span className="dui-pairrow__state" data-tone="iyi">
                              <Icon name="check" size={14} label="onaylı" />
                            </span>
                          ) : (
                            <span />
                          )}
                          <Button icon="x" variant="ghost" label={`${f.label} eşlemesini çöz`} onClick={() => coz(c)} />
                        </div>
                      </DragItem>
                    </DropArea>
                    </div>
                  )
                })}
              </div>
            )
          })}
          </div>
        </section>

        <section className="dui-lane" aria-label="Hedef alanlar">
          <div className="dui-lane__head">
            <strong>Hedef alanlar</strong>
            <span className="dui-card__sub">
              <span data-testid="hedef-kalan">
                <Num>{fmtInt(kalan)}</Num> kaldı
              </span>{' '}
              · <Num>{fmtInt(alanSutunu.size)}</Num> alan eşlendi
            </span>
          </div>
          <div className="dui-lane__scroll" data-testid="sag-kaydirma">
          {GRUPLAR.map((g) => {
            const fs = bos(g).filter((f) => alanKaynagi(f) === 'dosya')
            if (!fs.length) return null
            return (
              <div key={g} className="dui-stack dui-ia-ara-2">
                <span className="dui-lane__group">{GRUP_AD[g]}</span>
                {fs.map((f) => hedefSatiri(f, false))}
              </div>
            )
          })}
          {KAYNAK_GRUPLARI.filter((k) => k.kaynak !== 'dosya').map(({ kaynak: kk, ad: kAd }) => {
            const fs = type.fields.filter((f) => alanKaynagi(f) === kk && !alanSutunu.has(f.key))
            if (!fs.length) return null
            const ac = hedefAcik[kk] === true
            return (
              <div key={kk} className="dui-stack dui-ia-ara-2" role="group" aria-label={kAd}>
                <Button variant="ghost" icon={ac ? 'chevron-up' : 'chevron-down'} aria-expanded={ac} onClick={() => setHedefAcik((a) => ({ ...a, [kk]: !ac }))}>
                  {kAd} <Num>{fmtInt(fs.length)}</Num>
                </Button>
                {ac && fs.map((f) => hedefSatiri(f, true))}
              </div>
            )
          })}
          {kalan === 0 && <span className="dui-card__sub">Bu raporda beklenen tüm alanlar eşlendi.</span>}
          </div>
        </section>
      </div>
      )}
      {telefon && sayfa !== null && (
        <Dialog
          open
          title={sayfa === 'kart' && vurgu !== null ? `${sutunHarfi(vurgu)} · ${ad(vurgu)}` : 'Dosya önizleme'}
          onClose={() => setSayfa(null)}
          actions={
            <>
              {sayfa === 'kart' && vurgu !== null && (
                <Button
                  icon="file-spreadsheet"
                  onClick={() => {
                    setSayfa(null)
                    sutunaGit(vurgu, false)
                  }}
                >
                  Sütunu dosyada gör
                </Button>
              )}
              <Button variant="primary" onClick={() => setSayfa(null)}>
                Kapat
              </Button>
            </>
          }
        >
          {sayfa === 'kart' && vurgu !== null ? (
            <SutunKarti pre={pre} sih={sih} i={vurgu} alanAdi={kullanim[vurgu] ? alanAdi(kullanim[vurgu]!) : null} benzerlik={benzerlik(vurgu)} />
          ) : (
            izgara
          )}
        </Dialog>
      )}
      {/* Tur 22C: yalnız istisnada (veri saklanmayacak ya da bir alana benziyor) — yalnız "serbest alan olarak saklanır" ise
          bilgi Dosya sütunları başlığının (i)'sinde, sütunlar solda kendi doluluk/örnekleriyle */}
      {kacan.length > 0 && (!saklar || kacan.some((k) => k.alan || k.kontrol)) && (
        <div data-testid="kacan-sutunlar">
          <NoticeCard kind="kismi" title={`Gözden kaçmasın: ${fmtInt(kacan.length)} dolu sütun eşlenmedi — ${saklar ? 'serbest alan olarak saklanacak' : 'bu türde saklanmaz'}`}>
            <span className="dui-card__sub">Doluluk önizlemedeki {fmtInt(pre.rows.length)} satıra göre; tüm dosya için değil.</span>
            <ul className="dui-stack dui-ia-madde">
              {kacan.slice(0, KACAN_EN_COK).map((k) => (
                <li key={k.i}>
                  <strong>{k.h}</strong> · <Num>{fmtPct(k.oran * 100)}</Num> dolu · örnek: <Num>{k.ornek}</Num>
                  {k.alan && (
                    <>
                      {' · şu alan olabilir: '}
                      <strong>{k.alan.label}</strong> <LinkButton onClick={() => ata(k.i, k.alan!.key)}>{`${k.alan.label} alanına eşle`}</LinkButton>
                    </>
                  )}
                  {k.kontrol && (
                    <>
                      {' · kontrol edin: '}
                      <strong>{k.kontrol.alan.label}</strong>
                      {` olabilir (${k.kontrol.neden}) — gerekiyorsa elle seçin`}
                    </>
                  )}
                </li>
              ))}
            </ul>
            {kacan.length > KACAN_EN_COK && <span className="dui-card__sub">+{fmtInt(kacan.length - KACAN_EN_COK)} sütun daha (soldaki “Dosya sütunları” listesinde)</span>}
          </NoticeCard>
        </div>
      )}
      {/* Tur 22C: şüphe kendi satırında (amber + (i)); yalnız hiçbir satırda görünmeyen şüphe burada kalır */}
      {supAcikta.length > 0 && (
        <NoticeCard kind="kismi" title="Bu eşlemeleri kontrol edin">
          <ul className="dui-stack dui-ia-madde">
            {supAcikta.map((s) => (
              <li key={`${s.alan}-${s.sutun ?? 'x'}`}>
                <strong>{s.baslik ?? (s.sutun !== null ? pre.headers[s.sutun] : null) ?? 'sütun'}</strong>
                {' → '}
                {alanEtiketi(s.alan, [type])}: {SUPHE_METNI[s.tur] ?? 'şüpheli eşleme'}
                {s.onerildi ? ' (önerildi — toplu onaya girmez, satırından onaylayın)' : ' (önerilmedi — gerekiyorsa elle seçin)'}
                {s.neden ? ` · ${s.neden}` : ''}
              </li>
            ))}
          </ul>
        </NoticeCard>
      )}
    </div>
  )
}

function SolSutun({
  pre,
  type,
  i,
  ad,
  saklar,
  secili,
  serbestKaldi,
  supheli,
  secenekler,
  onDokun,
  onAlanBirak,
  onSec,
  ozet,
  onKart,
}: {
  pre: Onizleme
  type: VeriTuru
  i: number
  ad: string
  saklar: boolean
  secili: boolean
  serbestKaldi: boolean
  supheli: SupheliEsleme | null
  secenekler: SearchOption[]
  onDokun: () => void
  onAlanBirak: (y: string) => void
  onSec: (f: string) => void
  /** Tur 20B: kart özeti (dosyanın tamamından) ve kart düğmesi — sihirbaz verisi yoksa verilmez */
  ozet?: string | null
  onKart?: () => void
}) {
  const oz = sutunOzeti(pre, i)
  const basliksiz = pre.basliksiz[i] ?? false
  // not satırı: saklanmayan sütun ADIYLA söylenir; boş sütun 0'a çevrilmez
  const not: { t: string; uyari: boolean } = basliksiz
    ? { t: `başlıksız: saklanmaz · önizlemede ${fmtInt(oz.dolu)} satır dolu`, uyari: true }
    : pre.rows.length === 0
      ? { t: 'örnek satır yok: yalnız başlık okundu', uyari: false }
      : oz.dolu === 0
      ? { t: 'önizlemede boş · tamamen boşsa yazılmaz', uyari: false }
      : supheli
        ? { t: `${SUPHE_METNI[supheli.tur] ?? 'şüpheli eşleme'}; öneri yapılmadı`, uyari: true }
        : saklar
          ? { t: 'serbest alan olarak saklanır', uyari: false }
          : { t: 'bu türde saklanmaz', uyari: true }
  return (
    <DropArea className="dui-droparea--plain" accepts={(y) => y.startsWith('alan:')} onDrop={onAlanBirak}>
      <DragItem payload={`sutun:${i}`} label={`${ad} sütunu`} selected={secili} muted={basliksiz} onActivate={onDokun} testId={`sutun-${i}`}>
        <span className="dui-dragitem__row">
          <strong>{basliksiz ? <em>{ad}</em> : ad}</strong>
          <FillMeter pct={oz.pct} title="önizlemede dolu satır oranı" />
        </span>
        <Num>{oz.ornek ?? (pre.rows.length ? '(boş)' : '(örnek yok)')}</Num>
        {ozet && <span className="dui-dragitem__note">{`${sutunHarfi(i)} · ${ozet}`}</span>}
        {onKart && <LinkButton onClick={onKart}>Sütun kartı</LinkButton>}
        {serbestKaldi && <span className="dui-dragitem__note" data-tone="uyari">az önce serbest kaldı</span>}
        <span className="dui-dragitem__note" data-tone={not.uyari ? 'uyari' : undefined}>
          {not.t}
          {supheli && !basliksiz && pre.rows.length > 0 && oz.dolu > 0 && (
            <Bilgi label={`${ad}: neden şüpheli`} title={ad} testId={`sol-suphe-bilgi-${i}`}>
              {`${alanEtiketi(supheli.alan, [type])}: ${SUPHE_METNI[supheli.tur] ?? 'şüpheli eşleme'} (önerilmedi — gerekiyorsa elle seçin)${supheli.neden ? ` · ${supheli.neden}` : ''}`}
            </Bilgi>
          )}
        </span>
        {!basliksiz && <SearchSelect label={`${ad} alanı`} value="" dashed onChange={onSec} options={secenekler} searchLabel="Alan ara" />}
      </DragItem>
    </DropArea>
  )
}

/**
 * Eşleme adımının alt barı (Tur 22C · Mesaj 18 §C3): sağlama TEK satır + (i) · bağlantı eksikse sarı uyarı (yalnız
 * istisnada, engellemez) · "Kritik alanları gördüm" Uygula'nın hemen solunda · kaydet · Geri · Önizle. Uygula kapalıysa
 * NEDENİ paragraf değil düğmenin ipucudur: üzerine gelince / odakta görünür, ekran okuyucu aria-describedby ile okur.
 * Düğme kapalıyken de odaklanabilir (aria-disabled) — klavye kullanıcısı nedeni görebilsin; tıklama hiçbir şey yapmaz.
 */
function PanoAltBar({
  pre,
  type,
  pano,
  eksik,
  bekleyen,
  kritikEksik = false,
  saglama,
  kritik,
  kaydet,
  kayitAdi,
  busy,
  onKaydet,
  onKayitAdi,
  onGeri,
  onDene,
}: {
  pre: Onizleme
  type: VeriTuru
  pano: Pano
  eksik: Alan[]
  bekleyen: number
  /** Tur 20B: otomatik eşlenen kritik alanlar var ve "Kritik alanları gördüm" işaretlenmedi */
  kritikEksik?: boolean
  /** Tur 22C: sağlamanın tek satırı (sihirbaz verisi yoksa verilmez) */
  saglama?: ReactNode
  /** Tur 22C: "Kritik alanları gördüm" işareti — Uygula'nın hemen solunda */
  kritik?: ReactNode
  kaydet: boolean
  kayitAdi: string
  busy: string | null
  onKaydet: (v: boolean) => void
  onKayitAdi: (v: string) => void
  onGeri: () => void
  onDene: () => void
}) {
  const ipucuId = useId()
  const kullanim = panoKullanim(pano)
  const tutulan = new Set(Object.values(kullanim))
  const hicYok = eksik.filter((f) => !tutulan.has(f.key))
  const engel = [hicYok.length ? `${hicYok.map((f) => f.label).join(', ')} eşlenmedi` : null, bekleyen ? `${fmtInt(bekleyen)} öneri onay bekliyor` : null, kritikEksik ? '“Kritik alanları gördüm” işaretlenmedi' : null].filter(Boolean)
  const kapali = engel.length > 0
  const baglantiEksik = type.fields.filter((f) => !f.required && BAGLANTI_ALANLARI.has(f.key) && !tutulan.has(f.key))
  const baglantiMetni = baglantiEksik.map((f) => (BAGLANTI_KAYIP[f.key] ? `${f.label} eşlenmedi: ${BAGLANTI_KAYIP[f.key]}` : `${f.label} eşlenmedi`)).join(' · ')
  // normal durum ("serbest alan olarak saklanır") Dosya sütunları başlığının (i)'sinde; burada yalnız SAKLANMAYAN veri (istisna)
  const sk = serbestKalanlar(pre, type, kullanim)
  const saklanmaz = [
    !sk.saklar && sk.doluSerbest.length > 0 ? `Eşlenmeyen ${fmtInt(sk.doluSerbest.length)} dolu sütun bu türde saklanmaz` : null,
    sk.basliksiz.length > 0 ? `${fmtInt(sk.basliksiz.length)} başlıksız sütun saklanmaz (${sk.basliksiz.map((i) => pre.headers[i]).join(', ')})` : null,
  ].filter(Boolean)
  return (
    <footer className="dui-footbar dui-footbar--sticky" data-testid="pano-alt-bar">
      <div className="dui-footbar__msgs">
        {saglama}
        {baglantiEksik.length === 1 && (
          <span data-tone="uyari" data-testid="baglanti-uyari">
            <Icon name="triangle-alert" /> {baglantiMetni}
          </span>
        )}
        {/* Tur 22C: birden çok bağlantı alanı eksikse tek satır; liste (yazı aynen) ipucunda — yukarı açılır, klavyeyle de */}
        {baglantiEksik.length > 1 && (
          <span data-tone="uyari" data-testid="baglanti-uyari" className="dui-toolbar">
            <span>
              <Icon name="triangle-alert" /> {`${fmtInt(baglantiEksik.length)} bağlantı alanı eşlenmedi · engellemez`}
            </span>
            <InfoTip label="Eşlenmeyen bağlantı alanları">{baglantiMetni}</InfoTip>
          </span>
        )}
        {saklanmaz.length > 0 && (
          <span data-tone="uyari" data-testid="saklanmaz-uyari">
            <Icon name="triangle-alert" /> {saklanmaz.join(' · ')}
          </span>
        )}
      </div>
      {kritik}
      <Checkbox label="Eşlemeyi kaydet" checked={kaydet} onChange={(e) => onKaydet(e.target.checked)} />
      {kaydet && <TextInput aria-label="Kayıtlı eşleme adı" placeholder="ör. ERP sipariş dökümü" value={kayitAdi} onChange={(e) => onKayitAdi(e.target.value)} />}
      <Button icon="chevron-left" onClick={onGeri}>
        Geri
      </Button>
      <span className="dui-tip dui-tip--end dui-tip--ust" data-testid="uygula-ipucu">
        <Button
          variant="primary"
          icon="arrow-right"
          disabled={busy !== null}
          aria-disabled={kapali || undefined}
          aria-describedby={kapali ? ipucuId : undefined}
          onClick={() => {
            if (!kapali) onDene()
          }}
        >
          {busy === 'dene' ? 'Deneniyor…' : 'Önizle ve uygula'}
        </Button>
        {kapali && (
          <span role="tooltip" id={ipucuId} className="dui-tip__body" data-testid="uygula-engel">
            <Icon name="lock" size={14} /> Uygula kapalı: {engel.join(' · ')}
          </span>
        )}
      </span>
    </footer>
  )
}

/** eşlenmeyen sütunların dökümü: dolu (serbest alan adayı) · başlıksız (saklanmaz) · önizlemede boş */
function serbestKalanlar(pre: Onizleme, type: VeriTuru, kullanim: Record<number, string>) {
  const serbest = pre.headers.map((_, i) => i).filter((i) => kullanim[i] === undefined)
  return {
    saklar: SERBEST_SAKLAYAN.has(type.key),
    doluSerbest: serbest.filter((i) => !pre.basliksiz[i] && sutunOzeti(pre, i).dolu > 0),
    basliksiz: serbest.filter((i) => pre.basliksiz[i] && sutunOzeti(pre, i).dolu > 0),
    bos: serbest.filter((i) => sutunOzeti(pre, i).dolu === 0),
  }
}

/** Tur 22C: yazma biçimi "Önce dene" adımında (Mesaj 18 §C3) — seçim değişince aynı eşlemeyle yeniden denenir. */
function YazmaBicimi({ mode, busy, onChange }: { mode: 'merge' | 'replace'; busy: boolean; onChange: (m: 'merge' | 'replace') => void }) {
  // Tur 53 P2: devredilen içe aktarma yetkilisinde "tümünü yaz" kilitli + neden (gizlenmez; asıl kapı sunucuda 403)
  const replaceKilit = useReplaceKilidi()
  return (
    <div className="dui-stack" data-testid="yazma-bicimi">
      <div className="dui-toolbar">
        <strong>Yazma biçimi</strong>
        <Segmented
          label="Yazma biçimi"
          value={mode}
          options={[
            { value: 'merge', label: 'ekle / güncelle', disabled: busy && mode !== 'merge', reason: 'deneme sürüyor' },
            {
              value: 'replace',
              label: 'dosyadaki firmaların verisini sil, tümünü yaz',
              disabled: replaceKilit !== null || (busy && mode !== 'replace'),
              reason: replaceKilit ?? 'deneme sürüyor',
            },
          ]}
          onChange={(v) => v !== mode && !(v === 'replace' && replaceKilit) && onChange(v)}
        />
        {replaceKilit && (
          <span className="dui-card__sub" data-testid="replace-kilit">
            <Icon name="lock" size={12} /> {replaceKilit}
          </span>
        )}
      </div>
      {mode === 'replace' && (
        <NoticeCard kind="kismi" title="Dosyadaki firmaların bu türdeki verisi silinip bu dosyayla değiştirilir">
          Uygulamadan önce yedek alınır; silinecek sayı bu “Önce dene” sonucunda görünür ve uygulamak için onay istenir.
        </NoticeCard>
      )}
    </div>
  )
}

/** Tür seçimi (m11-tur-secimi): 4 kart + kayıtlı eşleme tablosu. Başlık benzerliği türü ÖNERİR, seçmez. */
function TurSecimi({
  pre,
  types,
  dt,
  onDt,
  sablonQ,
  sablonlar,
  sablonId,
  onSablon,
}: {
  pre: Onizleme
  types: VeriTuru[]
  dt: string
  onDt: (d: string) => void
  sablonQ: UseQueryResult<unknown>
  sablonlar: Sablon[]
  sablonId: number | null
  onSablon: (s: Sablon | null) => void
}) {
  const bilinen = new Set(TUR_KARTLARI.flatMap((k) => k.turler))
  const kartlar = [
    ...TUR_KARTLARI.map((k) => ({ ...k, turler: k.turler.filter((t) => types.some((x) => x.key === t)) })).filter((k) => k.turler.length),
    ...types.filter((t) => !bilinen.has(t.key)).map((t) => ({ id: t.key, ad: t.label, turler: [t.key], acar: '', not: undefined as string | undefined })),
  ]
  // 15C: motor "hiçbir türe uymuyor" dediyse başlık benzerliğinden de "önerilen" rozeti çıkmaz (çelişkili sinyal yok)
  const onerilenTur = pre.akilli?.turOnerisi?.uymuyor ? null : (pre.turOnerisi?.tur === 'tam_kayit' && pre.turOnerisi.dataType) || enUyanTur(types, pre.suggested)
  const onerilen = kartlar.find((k) => onerilenTur && k.turler.includes(onerilenTur)) ?? null
  const uyan = onerilenTur ? Object.values(pre.suggested[onerilenTur] ?? {}).filter((v) => v != null).length : 0
  const tablo = sablonlar
    .filter((s) => types.some((t) => t.key === s.dataType))
    .map((s) => ({ s, u: sablonUyumu(pre, s) }))
    .sort((a, b) => b.u.bulunan - a.u.bulunan || a.s.ad.localeCompare(b.s.ad, 'tr'))
  const enUygun = tablo[0] && tablo[0].u.bulunan > 0 ? tablo[0].s.id : null
  // Tur 18E4: kayıtlı eşleme silme (DELETE /api/settings/templates/{id}, yalnız yönetici — ekranın kendisi yönetici)
  const send = useSend()
  const [silinecek, setSilinecek] = useState<Sablon | null>(null)
  const [silBusy, setSilBusy] = useState(false)
  const [silHata, setSilHata] = useState<string | null>(null)
  async function sablonSil(x: Sablon) {
    setSilBusy(true)
    setSilHata(null)
    try {
      await send('DELETE', '/api/settings/templates/{template_id}', { path: { template_id: x.id } }, ['/api/settings/templates'])
      if (sablonId === x.id) onSablon(null)
      setSilinecek(null)
    } catch (e) {
      setSilHata(errorText(e))
    } finally {
      setSilBusy(false)
    }
  }
  return (
    <div className="dui-stack">
      <SecHead
        title="Bu dosya hangi veri?"
        sub={
          onerilen
            ? `Başlıklara en çok uyan: ${onerilen.ad} — ${fmtInt(pre.headers.length)} başlıktan ${fmtInt(uyan)} tanesi bu türün alanlarına uydu. Tür seçimi hangi alanların zorunlu olduğunu belirler.`
            : 'Başlıklardan tür önerilemedi. Tür seçimi hangi alanların zorunlu olduğunu belirler.'
        }
      />
      <div className="dui-grid-4" role="radiogroup" aria-label="Veri türü">
        {kartlar.map((k) => {
          const on = k.turler.includes(dt)
          const t = types.find((x) => x.key === (on ? dt : k.turler[0]))!
          const zorunlu = t.fields.filter((f) => f.required)
          const saklar = SERBEST_SAKLAYAN.has(t.key)
          return (
            <Card
              key={k.id}
              title={<Checkbox label={<strong>{k.ad}</strong>} checked={on} onChange={() => onDt(on ? dt : k.turler[0]!)} />}
              right={onerilen?.id === k.id ? <StatusBadge kind="normal">önerilen</StatusBadge> : undefined}
              gap="tight"
              className={on ? 'dui-card--on' : undefined}
            >
              <Num>{`${fmtInt(t.fields.length)} alan kabul eder · ${fmtInt(zorunlu.length)} zorunlu`}</Num>
              <span className="dui-card__sub">Zorunlu</span>
              <span className="dui-toolbar dui-ia-ara-1">
                {zorunlu.map((f) => (
                  <Chip key={f.key} label={f.label} />
                ))}
              </span>
              {k.acar && (
                <>
                  <span className="dui-card__sub">Açtığı yerler</span>
                  <span>{k.acar}</span>
                </>
              )}
              {k.turler.length > 1 && (
                <>
                  <span className="dui-card__sub">Tür yüklemede seçilir · aynı şablon</span>
                  <Segmented label={`${k.ad} türü`} value={on ? dt : k.turler[0]!} options={k.turler.map((x) => ({ value: x, label: (types.find((y) => y.key === x)?.label ?? x).replace(/\s*Sipariş(leri|ler)\s*/, ' ') }))} onChange={onDt} />
                </>
              )}
              {k.not && (
                <span className="dui-card__sub">
                  <Icon name="link" size={13} /> {k.not}
                </span>
              )}
              {saklar ? <span className="dui-card__sub">Eşlenmeyen sütunlar serbest alan olarak saklanır</span> : <NoticeCard kind="kismi" title="Eşlenmeyen sütunlar bu türde saklanmaz" />}
              <IndirDugmesi url={buildUrl('/api/import/template/{data_type}', { data_type: t.key })}>
                <Icon name="download" /> Boş şablon indir
              </IndirDugmesi>
            </Card>
          )
        })}
      </div>
      <SecHead title="Kayıtlı eşleme kullan" sub="aynı başlıklarla gelen dosya tek tıkla eşlenir · sunucuda saklanır" />
      <QueryBlock query={sablonQ} what="Kayıtlı eşlemeler">
        {() =>
          tablo.length === 0 ? (
            <EmptyState kind="veri-yok" title="Kayıtlı eşleme yok">
              Eşleme adımında “Eşlemeyi kaydet” ile oluşturulur.
            </EmptyState>
          ) : (
            <FiltreliDataTable
              tablo="kayitli_eslemeler"
              label="Kayıtlı eşlemeler"
              sayfaBoyu={20}
              filtrelenmez={['eylem']}
              rows={tablo}
              rowKey={({ s }) => String(s.id)}
              columns={[
                {
                  key: 'ad',
                  header: 'Kayıtlı eşleme',
                  tur: 'metin',
                  text: ({ s }) => s.ad,
                  cell: ({ s }) => (
                    <>
                      <Icon name="bookmark" /> <strong>{s.ad}</strong> {s.id === enUygun && <StatusBadge kind="normal">en uygun</StatusBadge>}
                    </>
                  ),
                },
                { key: 'tur', header: 'Veri türü', tur: 'metin', text: ({ s }) => turEtiketi(s.dataType, types), cell: ({ s }) => turEtiketi(s.dataType, types) },
                {
                  key: 'uyum',
                  header: 'Başlık uyumu',
                  tur: 'sayi',
                  sortValue: ({ u }) => u.bulunan,
                  text: ({ u }) => `${fmtInt(u.bulunan)} / ${fmtInt(u.toplam)}`,
                  cell: ({ s, u }) => (
                    <>
                      <Num>
                        {fmtInt(u.bulunan)} / {fmtInt(u.toplam)}
                      </Num>
                      {s.eskiBicim > 0 && <span className="dui-hucre-alt">{`${fmtInt(s.eskiBicim)} eşleme eski biçimde (başlıksız)`}</span>}
                    </>
                  ),
                },
                { key: 'tarih', header: 'Kaydedildi', tur: 'tarih', sortValue: ({ s }) => s.tarih, cell: ({ s }) => <Num>{fmtTs(s.tarih, 'utc') ?? '—'}</Num> },
                {
                  key: 'eylem',
                  header: 'Eylem',
                  tur: 'durum',
                  cell: ({ s, u }) => (
                    <>
                      {sablonId === s.id ? (
                        <Button variant="primary" icon="check" onClick={() => onSablon(null)}>
                          Kullanılıyor
                        </Button>
                      ) : (
                        <Button disabled={u.bulunan === 0} onClick={() => onSablon(s)}>
                          Kullan
                        </Button>
                      )}
                      <Button variant="ghost" icon="x" label={`${s.ad} kayıtlı eşlemesini sil`} onClick={() => setSilinecek(s)} data-testid={`sablon-sil-${s.id}`} />
                    </>
                  ),
                },
              ]}
            />
          )
        }
      </QueryBlock>
      <span className="dui-card__sub">
        Başlık uyumu: kayıttaki başlıklardan kaçının bu dosyada birebir bulunduğu. Uymayan başlıklar sonraki adımda eşlenmemiş görünür. Kayıttan gelenler “onaylı”, başlıktan tahmin edilenler “öneri”
        olarak gelir; hiçbir öneri onaysız uygulanmaz.
      </span>
      <Dialog
        open={silinecek !== null}
        icon="triangle-alert"
        title="Kayıtlı eşleme silinsin mi?"
        sub={silinecek ? `${silinecek.ad} · ${turEtiketi(silinecek.dataType, types)}` : undefined}
        onClose={() => {
          setSilinecek(null)
          setSilHata(null)
        }}
        footerNote="Odak “Vazgeç”te başlar"
        actions={
          <>
            <Button
              data-autofocus
              onClick={() => {
                setSilinecek(null)
                setSilHata(null)
              }}
            >
              Vazgeç
            </Button>
            <Button disabled={silBusy} onClick={() => silinecek && void sablonSil(silinecek)} data-testid="sablon-sil-onay">
              {silBusy ? 'Siliniyor…' : 'Eşlemeyi sil'}
            </Button>
          </>
        }
      >
        <DialogPoint icon="info">Yalnız kayıtlı eşleme silinir; bununla yapılmış yüklemelere ve verilere dokunulmaz.</DialogPoint>
        <DialogPoint icon="circle-x" tone="uyari">
          <strong>Bu işlem geri alınamaz;</strong> gerekirse eşleme adımında “Eşlemeyi kaydet” ile yeniden oluşturun.
        </DialogPoint>
        {silHata && <ResultNote ok={false}>{silHata}</ResultNote>}
      </Dialog>
    </div>
  )
}

const BIRIM: Record<string, string> = { siparis: 'sipariş', talep: 'talep', teklif: 'teklif', cari: 'cari kayıt' }

/** Tur 31E: tek satır turuncu uyarı + (i) — dosyada olmayan kalem silinecek/silindi (Mesaj 18 yazı bütçesi). */
function KalemKaybiUyarisi({ k, dryRun }: { k: NonNullable<Sonuc['kalemKaybi']>; dryRun: boolean }) {
  return (
    <div data-testid="kalem-kaybi-uyari">
      <NoticeCard
        kind="kismi"
        title={`${fmtInt(k.siparis)} siparişin ${fmtInt(k.kalem)} kalemi veritabanında var, dosyada yok: ${dryRun ? 'uygularsan silinecek' : 'silindi'}${k.ornekler.length ? ` · ${k.ornekler.join(', ')}` : ''}`}
        action={
          <Bilgi label="Dosyada olmayan kalem: dayanak" title="Dosyadaki sipariş = siparişin tam hâli">
            Yüklenen siparişin eski kalemleri silinir, dosyadakiler yazılır. Kalemleri birden çok dosyaya bölünmüş siparişte (haftalık döküm, sonradan
            eklenen kalem) son yükleme öncekinin kalemlerini siler. Dosyada karşılığı (aynı ürün, ürün yoksa aynı sıra) olmayan her eski kalem sayılır;
            aynı kalemler yeniden gelirse ya da yalnız içerik değiştiyse uyarı çıkmaz. Örnek en çok 3 sipariş no (tipli siparişte no · tip).
          </Bilgi>
        }
      />
    </div>
  )
}
/** 17A H3: "2 sipariş ve 3 kalem" · "4 cari kayıt" (kalem yalnız başlık+kalem türlerinde) */
function silinecekMetni(rk: NonNullable<Sonuc['replaceKapsami']>): string {
  const b = `${fmtInt(rk.kayit)} ${BIRIM[rk.birim] ?? 'kayıt'}`
  return rk.kalem === null ? b : `${b} ve ${fmtInt(rk.kalem)} kalem`
}

/**
 * Kuru çalıştırma / uygulama sonucu. Onay kapısı (denetim B3/B4): hatalı + atlanan satır ya da okunamayan değer varsa
 * yeşil "sorun yok" GÖSTERİLMEZ; uyarı her zaman görünür. Atlanan satırın nedenini sunucu kırmıyor → "atlanan satır".
 */
function SonucGorunumu({ s, types }: { s: Sonuc; types: VeriTuru[] }) {
  const hatali = hataliSatir(s)
  const atlanan = gercekAtlanan(s)
  const aynen = aynenYazilan(s)
  const okunamayan = okunamayanHucre(s)
  const bilinmiyor = atlananBilinmiyor(s)
  const temiz = hatali === 0 && atlanan === 0 && okunamayan === 0 && !bilinmiyor && !s.stoppedEarly
  const siparisBirimi = s.sayacBirimi === 'siparis'
  const talepBirimi = s.sayacBirimi === 'talep'   // 17I: talep sayacı da tekil talep (kalem ayrı)
  const birim = siparisBirimi ? 'Sipariş ' : talepBirimi ? 'Talep ' : ''
  const yazilanKalem = siparisBirimi ? s.kalem?.eklenen : talepBirimi ? s.talepKalem?.eklenen : undefined
  const rk = s.replaceKapsami
  return (
    <div className="dui-stack">
      <SecHead title={s.dryRun ? 'Önce dene · hiçbir veri değişmedi' : 'Sonuç · içeri aktarıldı'} sub={s.dryRun ? 'kuru çalıştırma: aynı hat, veri yazılmadı' : s.backup ? `önce yedek alındı: ${s.backup}` : undefined} />
      <div className="dui-grid-4">
        <Metric label="Satır" value={<Num>{fmtInt(s.total)}</Num>} />
        {/* Tur 17A: sipariş türünde sayaç tekil sipariştir; kalem ayrı (eskiden satır sayılıyordu) */}
        <Metric label={`${birim}${s.dryRun ? 'eklenecek' : 'eklendi'}`} value={<Num>{fmtInt(s.inserted)}</Num>} sub={(siparisBirimi && s.kalem) || (talepBirimi && s.talepKalem) ? `yazılan kalem: ${fmtInt(yazilanKalem ?? null) ?? 'bilinmiyor'}` : undefined} />
        <Metric label={`${birim}${s.dryRun ? 'güncellenecek' : 'güncellendi'}`} value={<Num>{fmtInt(s.updated)}</Num>} sub={siparisBirimi ? 'önceden kayıtlı sipariş' : talepBirimi ? 'önceden kayıtlı talep' : undefined} />
        <Metric label={s.dryRun ? 'Atlanacak' : 'Atlanan'} value={<Num>{fmtInt(s.skipped === null ? null : atlanan)}</Num>} sub={aynen > 0 ? `atlanan satır · ayrıca ${fmtInt(aynen)} teklif değişmeden yeniden yazıl${s.dryRun ? 'ır' : 'dı'}` : 'atlanan satır (neden sunucudan gelmiyor)'} />
      </div>
      {/* Tur 17A H3: tümünü yaz yalnız dosyadaki firma(lar)ın siparişini siler — sayı Önce dene'de görünür */}
      {rk && (
        <NoticeCard kind="kismi" title={`Tümünü yaz: ${silinecekMetni(rk)} silin${s.dryRun ? 'ecek' : 'di'}`}>
          {rk.firmalar.length > 0
            ? `Kapsam yalnız dosyadaki firma(lar): ${rk.firmalar.join(', ')}. Diğer firmaların kayıtlarına dokunulmaz.`
            : 'Dosyadaki firmaların silinecek kaydı yok.'}
          {/* Tur 31E: replace'te ayrı uyarı yok (her şey zaten yenilenir) — yalnız sayı */}
          {(s.kalemKaybi?.kalem ?? 0) > 0 &&
            ` Bunların ${fmtInt(s.kalemKaybi!.kalem)} kalemi dosyadaki ${fmtInt(s.kalemKaybi!.siparis)} siparişe ait ama dosyada yok.`}
        </NoticeCard>
      )}
      {/* Tur 31E: dosyadaki sipariş veritabanındakinden az kalemli → fark sessizce silinmesin (kural değişmedi) */}
      {!rk && s.kalemKaybi && s.kalemKaybi.kalem > 0 && <KalemKaybiUyarisi k={s.kalemKaybi} dryRun={s.dryRun} />}
      {s.kalem && s.kalem.siparis > 0 && (
        <NoticeCard
          kind="bilgi"
          title={`${fmtInt(s.kalem.siparis)} siparişin kalemleri dosyadakiyle değiştiril${s.dryRun ? 'ecek' : 'di'}`}
        >
          {`Eski kalem: ${fmtInt(s.kalem.silinen) ?? 'bilinmiyor'} silin${s.dryRun ? 'ecek' : 'di'} · dosyadan yazılan kalem: ${fmtInt(s.kalem.eklenen) ?? 'bilinmiyor'}. Dosyada olmayan siparişlere dokunulmaz. Dosyada eşlenmeyen alanlar (termin, fatura no…) eski kalemden korunur.`}
          {(s.kalem.korunamadi ?? 0) > 0 &&
            ` Eşlenmeyen alanlar ${fmtInt(s.kalem.korunamadi)} kalemde eski kalemle eşleştirilemedi; bu kalemlerde o alanlar boş.`}
        </NoticeCard>
      )}
      {/* T12D: teklif birleştirme özeti — kalem yenileme ile aynı dil */}
      {s.teklif && s.teklif.grup > 0 && (
        <NoticeCard
          kind="bilgi"
          title={`${fmtInt(s.teklif.grup)} teklif grubu dosyadakiyle değiştiril${s.dryRun ? 'ecek' : 'di'}`}
        >
          {`Eski teklif: ${fmtInt(s.teklif.silinen) ?? 'bilinmiyor'} silin${s.dryRun ? 'ecek' : 'di'} · dosyadan yazılan teklif: ${fmtInt(s.teklif.eklenen) ?? 'bilinmiyor'}. Dosyada olmayan tekliflere dokunulmaz.`}
          {aynen > 0 && ` ${fmtInt(aynen)} teklif değişmeden yeniden yazıl${s.dryRun ? 'ır' : 'dı'} (aynı fiyat ve para birimi — atlanmaz).`}
          {(s.teklif.korunamadi ?? 0) > 0 &&
            ` Dosyada olmayan alanlar (miktar, tarih, not…) ${fmtInt(s.teklif.korunamadi)} satırda eski teklifle eşleştirilemedi; bu satırlarda o alanlar boş.`}
        </NoticeCard>
      )}
      {/* T12D: boş tedarikçi VKN/kodu dosyadan dolduruldu; dolu değer farklıysa üzerine yazılmaz (çatışma) */}
      {s.tedarikci && s.tedarikci.doldurulan > 0 && (
        <NoticeCard kind="bilgi" title={`${fmtInt(s.tedarikci.doldurulan)} boş tedarikçi VKN/kodu dosyadan dolduru${s.dryRun ? 'lacak' : 'ldu'}`}>
          Yalnız boş alan doldurulur; dolu VKN/kod değiştirilmez.
        </NoticeCard>
      )}
      {s.tedarikci && s.tedarikci.catisma > 0 && (
        <NoticeCard kind="kismi" title={`Dolu VKN/kod üzerine yazılmadı: ${fmtInt(s.tedarikci.catisma)}`}>
          Dosyadaki VKN/kod tedarikçide kayıtlı değerden farklı ya da başka tedarikçide kayıtlı; kayıtlı değer korundu.
        </NoticeCard>
      )}
      {/* Tur 82: aday önekli cari kodu (settings.aday_cari_onekleri) kimlik sayılmadı — tedarikçi VKN → ad ile bağlandı */}
      {s.adayCari && s.adayCari.sayi > 0 && (
        <NoticeCard
          kind="bilgi"
          title={`Aday cari kodu (${s.adayCari.onekler.join(', ')}…): ${fmtInt(s.adayCari.sayi)} satır — tedarikçi eşlemesinde kullanılmadı`}
        />
      )}
      {temiz ? (
        <NoticeCard kind="gercek-sifir" title="Hatalı, atlanan ya da okunamayan satır yok" />
      ) : (
        <div role="alert" data-testid="kismi-uyari" className="dui-stack">
          {(hatali + atlanan > 0 || s.stoppedEarly) && (
            <NoticeCard
              kind="kismi"
              title={`${s.stoppedEarly ? 'en az ' : ''}${fmtInt(hatali + atlanan)} satır yazıl${s.dryRun ? 'mayacak' : 'madı'} — ${fmtInt(hatali)} hatalı, ${fmtInt(atlanan)} atlanan${s.dryRun ? '; uygulanırsa bu satırlar ATLANIR, kalanı yazılır' : ''}`}
            >
              {s.stoppedEarly && <strong>50 hata sınırına ulaşıldı; okuma durduruldu — dosyanın geri kalanı değerlendirilmedi. </strong>}
              Kısmi içe aktarma: bu satırlar yazılmaz; düzeltip aynı dosyayı yeniden yükleyebilirsiniz.
            </NoticeCard>
          )}
          {bilinmiyor && (
            <NoticeCard kind="veri-yok" title="Atlanan satır sayısı sunucudan gelmedi — bilinmiyor">
              Sıfır sayılmaz; uygulamadan önce onay istenir.
            </NoticeCard>
          )}
          {okunamayan > 0 && (
            <NoticeCard kind="kismi" title={`${fmtInt(okunamayan)} hücrede okunamayan değer var — bu satırlar ${s.dryRun ? 'yazılır' : 'yazıldı'} ama o alan boş (veri yok) kalır`}>
              Tarih ya da sayı okunamadıysa değer uydurulmaz; ayrıntı aşağıdaki kalite raporunda.
            </NoticeCard>
          )}
          {s.errors.length > 0 && (
            <FiltreliDataTable
              tablo="hatali_satirlar"
              label="Hatalı satırlar"
              sayfaBoyu={20}
              rows={s.errors.map((e, i) => ({ ...e, i }))}
              rowKey={(e) => String(e.i)}
              columns={[
                { key: 'satir', header: 'Satır', tur: 'sayi', sortValue: (e) => (e.row === -1 ? null : e.row), cell: (e) => <Num>{e.row === -1 ? '—' : (fmtInt(e.row) ?? '—')}</Num> },
                { key: 'hata', header: 'Hata', tur: 'metin', text: (e) => e.error, cell: (e) => e.error },
              ]}
            />
          )}
        </div>
      )}
      <Card title="Kalite raporu" sub="değer yazılmadıysa “veri yok” sayılır, 0 sayılmaz" gap="tight">
        {s.quality.length === 0 ? (
          <span className="dui-card__sub">Tarih/sayı sorunu bulunmadı.</span>
        ) : (
          <dl className="dui-kv">
            {s.quality.map((q) => (
              <QualityRow key={q.cat} q={q} types={types} />
            ))}
          </dl>
        )}
      </Card>
      {(s.freeFields.length > 0 || s.freeDropped.length > 0 || s.emptyUnmapped.length > 0) && (
        <Card title="Serbest alanlar" gap="tight">
          {s.freeFields.length > 0 && <span>Saklanacak: {s.freeFields.join(', ')}</span>}
          {s.emptyUnmapped.length > 0 && <span className="dui-card__sub">Tamamen boş, atlanan: {s.emptyUnmapped.join(', ')}</span>}
          {s.freeDropped.length > 0 && <NoticeCard kind="kismi" title={`Saklanamayan: ${s.freeDropped.join(', ')}`} />}
        </Card>
      )}
      {s.ayniDosya && <NoticeCard kind="kismi" title={s.ayniDosya} />}
      {s.runError && <NoticeCard kind="hata" title={s.runError} />}
    </div>
  )
}

function QualityRow({ q, types }: { q: Sonuc['quality'][number]; types: VeriTuru[] }) {
  return (
    <>
      <dt>{q.label}</dt>
      <dd>
        <span>{q.fields.map((f) => `${alanEtiketi(f.field, types)}: ${fmtInt(f.n)}`).join(' · ')}</span>
        {q.examples.length > 0 && <span className="dui-hucre-alt">örnek: {q.examples.join(' | ')}</span>}
      </dd>
    </>
  )
}

function ZenginEsleme({
  pre,
  anahtarTur,
  anahtarSutun,
  colOptions,
  zAlan,
  onAnahtarTur,
  onAnahtarSutun,
  onAlan,
}: {
  pre: Onizleme
  anahtarTur: string
  anahtarSutun: number
  colOptions: SelectOption[]
  zAlan: Record<number, '' | 'serbest' | 'atla'>
  onAnahtarTur: (v: string) => void
  onAnahtarSutun: (v: number) => void
  onAlan: (c: number, v: '' | 'serbest' | 'atla') => void
}) {
  // Tur 20B: dosya ızgarası + sütun kimlik kartı (zenginleştirmede sağlama yok: çarpım/kayıt kartı tam kayıt içindir)
  const [vurgu, setVurgu] = useState<number | null>(null)
  const sih = pre.sihirbaz ?? null
  const zKullanim: Record<number, string> = Object.fromEntries(
    pre.headers.flatMap((_, i) => (i === anahtarSutun ? [[i, 'anahtar']] : zAlan[i] === 'atla' ? [] : [[i, zAlan[i] === 'serbest' ? 'serbest' : 'otomatik']])),
  )
  const zAd: Record<string, string> = { anahtar: 'anahtar', serbest: 'serbest alan', otomatik: 'otomatik' }
  return (
    <div className="dui-stack">
      <SecHead title="Anahtar ve bilgi sütunları" sub="anahtar tek başına eşsiz olmalı; tekrarlar “Önce dene”de listelenir" />
      <div className="dui-form-row">
        <Field label="Anahtar türü">
          <Select value={anahtarTur} onChange={(e) => onAnahtarTur(e.target.value)} options={ANAHTARLAR} />
        </Field>
        <Field label="Anahtar sütunu">
          <SearchSelect label="Anahtar sütunu" value={String(anahtarSutun)} onChange={(v) => onAnahtarSutun(Number(v))} options={colOptions} searchLabel="Sütun ara" />
        </Field>
      </div>
      <MiniTable
        tabloAdi="Bilgi sütunları"
        label="Bilgi sütunları"
        sayfaBoyu={20}
        head={['Sütun', 'Ne olsun', '1. satır']}
        turler={['metin', 'metin', 'metin']}
        rows={pre.headers.flatMap((h, i) =>
          i === anahtarSutun
            ? []
            : [
                {
                  key: String(i),
                  ozellik: { onMouseEnter: () => setVurgu(i), onFocus: () => setVurgu(i) },
                  cells: [
                    <Num key="s">{h || `${i + 1}. sütun`}</Num>,
                    <Select
                      key="n"
                      aria-label={`${h || `${i + 1}. sütun`} ne olsun`}
                      value={zAlan[i] ?? ''}
                      dashed={zAlan[i] === 'atla'}
                      onChange={(e) => onAlan(i, e.target.value as '' | 'serbest' | 'atla')}
                      options={[
                        { value: '', label: 'otomatik (tanınan alan ya da serbest)' },
                        { value: 'serbest', label: 'serbest alan olarak sakla' },
                        { value: 'atla', label: 'atla' },
                      ]}
                    />,
                    <span key="b">
                      <Num>{pre.rows[0]?.[i] || '(boş)'}</Num>
                      {sih?.kartlar[i] && <span className="dui-hucre-alt">{kartOzeti(sih.kartlar[i]!)}</span>}
                    </span>,
                  ],
                },
              ],
        )}
      />
      <div className="dui-main-side" data-testid="izgara-ve-kart">
        <DosyaIzgarasi pre={pre} sih={sih} kullanim={zKullanim} alanAdi={(k) => zAd[k] ?? k} supheli={sutunSuphesi(sih, [])} vurgu={vurgu} onVurgu={setVurgu} />
        {vurgu !== null ? (
          <SutunKarti pre={pre} sih={sih} i={vurgu} alanAdi={zKullanim[vurgu] ? zAd[zKullanim[vurgu]!]! : null} benzerlik={null} />
        ) : (
          <span className="dui-card__sub">Bir satıra gelin ya da ızgarada bir sütun başlığına tıklayın: sütunun kimlik kartı burada açılır.</span>
        )}
      </div>
    </div>
  )
}

function ZenginGorunumu({ z, types, catismada, onCatismada }: { z: Zengin; types: VeriTuru[]; catismada?: 'varsayilan' | 'yeniyi_al' | 'eskiyi_koru'; onCatismada?: (v: 'varsayilan' | 'yeniyi_al' | 'eskiyi_koru') => void }) {
  const dry = z.backup === null && z.degisen === 0
  // serbest alanın anahtarı başlıktan türetilir (data-types'ta yok) → planın başlığı gösterilir (denetim 2 · Y3)
  const cakismaAlani = (k: string) => {
    const p = z.alanlar.find((a) => a.tur === 'serbest' && a.alan === k)
    return p ? `${p.baslik || 'başlıksız sütun'} (serbest alan)` : alanEtiketi(k, types)
  }
  return (
    <div className="dui-stack">
      <SecHead
        title={dry ? 'Önce dene · zenginleştirme' : 'Sonuç · zenginleştirildi'}
        sub={`${dry ? 'Hiçbir veri değişmedi · ' : ''}anahtar: ${z.anahtar.etiket ?? '—'} (${z.anahtar.baslik ?? '—'})${z.backup ? ` · önce yedek: ${z.backup}` : ''}`}
      />
      <div className="dui-grid-4">
        <Metric label="Yapıştırılan" value={<Num>{fmtInt(z.satir)}</Num>} sub="satır" />
        <Metric label="Eşleşti" value={<Num>{fmtInt(z.eslesen)}</Num>} sub={z.eslesmeOrani !== null ? `${fmtPct(z.eslesmeOrani)} eşleşme` : undefined} />
        <Metric label="Eşleşmedi" value={<Num>{fmtInt(z.eslesmeyen.sayi)}</Num>} sub="hiçbir kayda yazılmaz" />
        <Metric label="Çakışma" value={<Num>{fmtInt(z.catisma.sayi)}</Num>} sub="eski ≠ yeni" />
      </div>
      <CoverageMeter pct={z.eslesmeOrani} label="Eşleşme oranı" />
      {(z.belirsiz || z.anahtarsiz || z.icCeliski) ? (
        <NoticeCard kind="kismi" title="Yazılmayacak satırlar">
          {[z.belirsiz ? `${fmtInt(z.belirsiz)} anahtar birden çok kayda uyuyor` : null, z.anahtarsiz ? `${fmtInt(z.anahtarsiz)} satırda anahtar boş` : null, z.icCeliski ? `${fmtInt(z.icCeliski)} anahtar yapıştırmada çelişiyor` : null]
            .filter(Boolean)
            .join(' · ')}
        </NoticeCard>
      ) : null}
      {z.hatalar.length > 0 && (
        <div role="alert">
          <NoticeCard kind="kismi" title={`${fmtInt(z.hatalar.length)} satır hatalı — bu satırlar yazılmaz`}>
            {z.hatalar.slice(0, 5).map((h) => `satır ${h.satir ?? '?'}: ${h.hata}`).join(' · ')}
          </NoticeCard>
        </div>
      )}
      <Card title="Alanlar" gap="tight">
        <dl className="dui-kv">
          {z.alanlar.map((a, i) => (
            <FieldPlan key={i} a={a} types={types} />
          ))}
        </dl>
      </Card>
      {z.catisma.liste.length > 0 && (
        <Card
          title={`Çakışmalar · ${fmtInt(z.catisma.sayi)}`}
          sub="alan zaten dolu ve farklı"
          right={
            onCatismada && catismada ? (
              <Segmented
                label="Çakışmada"
                value={catismada}
                options={[
                  { value: 'varsayilan', label: 'varsayılan' },
                  { value: 'eskiyi_koru', label: 'tümünde eskiyi koru' },
                  { value: 'yeniyi_al', label: 'tümünde yeniyi al' },
                ]}
                onChange={onCatismada}
              />
            ) : undefined
          }
          gap="tight"
        >
          <MiniTable
            tabloAdi="Çakışmalar"
            label="Çakışmalar"
            sayfaBoyu={20}
            head={['Anahtar', 'Alan', 'Eski · kaynak', 'Yeni', 'Seçim']}
            turler={['kod', 'metin', 'metin', 'metin', 'durum']}
            rows={z.catisma.liste.map((c, i) => ({
              key: String(i),
              cells: [
                <Num key="a">{c.anahtar}</Num>,
                cakismaAlani(c.alan),
                <span key="e">
                  {c.eski} {c.kaynak && <Chip label={eskiKaynakEtiketi(c.kaynak)} />}
                </span>,
                c.yeni,
                <strong key="k">{kararEtiketi(c.karar)}</strong>,
              ],
            }))}
          />
          {z.kural && <span className="dui-card__sub">Kural: {z.kural}</span>}
        </Card>
      )}
      {z.eslesmeyen.liste.length > 0 && (
        <Card title={`Eşleşmeyenler · ${fmtInt(z.eslesmeyen.sayi)}`} gap="tight">
          <MiniTable
            tabloAdi="Eşleşmeyenler"
            label="Eşleşmeyenler"
            sayfaBoyu={20}
            head={['Yapıştırılan anahtar', 'Öneri']}
            turler={['kod', 'metin']}
            rows={z.eslesmeyen.liste.map((e, i) => ({
              key: String(i),
              cells: [<Num key="a">{e.anahtar}</Num>, e.oneri ?? <span key="o" className="dui-card__sub">öneri yok</span>],
            }))}
          />
        </Card>
      )}
      {z.kapsam && (z.kapsam.analizler.length > 0 || z.kapsam.alanlar.length > 0) && (
        <Card title={<><Icon name="lock" /> Bu yapıştırma neyi açar</>} gap="tight">
          {z.kapsam.analizler.map((a, i) => (
            <span key={i}>
              <strong>{a.title}</strong> · {a.once ?? '—'} → {a.sonra ?? '—'}
            </span>
          ))}
          <dl className="dui-kv">
            {z.kapsam.alanlar.map((a, i) => (
              <KapsamRow key={i} a={a} />
            ))}
          </dl>
        </Card>
      )}
    </div>
  )
}

function FieldPlan({ a, types }: { a: Zengin['alanlar'][number]; types: VeriTuru[] }) {
  return (
    <>
      <dt>
        <span className="dui-num">{a.baslik || `${(a.sutun ?? 0) + 1}. sütun`}</span>
      </dt>
      <dd>
        {a.yazilabilir ? (
          <>
            {a.tur === 'serbest' ? `ad: ${a.baslik}` : alanEtiketi(a.alan, types)} <span className="dui-card__sub">({zenTurEtiketi(a.tur)})</span>
          </>
        ) : (
          <span className="dui-card__sub">yazılmaz · {a.neden ?? '—'}</span>
        )}
      </dd>
    </>
  )
}

function KapsamRow({ a }: { a: { label: string; once: number | null; sonra: number | null } }) {
  return (
    <>
      <dt>{a.label}</dt>
      <dd className="dui-num">
        {fmtPct(a.once) ?? 'veri yok'} → {fmtPct(a.sonra) ?? 'veri yok'}
      </dd>
    </>
  )
}
