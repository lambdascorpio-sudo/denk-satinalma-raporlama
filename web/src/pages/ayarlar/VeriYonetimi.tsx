/**
 * Ayarlar · Veri yönetimi (mesaj13 m13-ayarlar-1440 B/C, m13-veri-akis-1280 A–F, m13-veri-390). YALNIZ YÖNETİCİ.
 * Dört işlem, ağırlığa göre: yüklemeyi geri al · sil · tüm veriyi sıfırla · fabrika ayarları.
 * Akış: kapsam → deneme sayımı → (yedek + onay) → sonuç. Sayılar YALNIZ sunucudan (POST /api/settings/veri/sayim —
 * işlem sunucuda yürütülüp geri sarılır, hiçbir kayıt değişmez). Uygula ucu sayımı yeniden hesaplar, onay metnini
 * sunucuda doğrular, önce yedek alır (alınamazsa işlem yok) ve tek işlemde yürütür.
 * Sapma (bilinçli): yedek ayrı bir kullanıcı adımı değildir — yedek ile işlem arasına başka yazma girmesin diye sunucu
 * ikisini aynı istekte, bakım kilidi altında yapar; ekran yedeğin adını sonuçta gösterir. İşlem isteğe bağlıdır (sunucuda
 * ayrı iş kuyruğu yok): "pencereyi kapatabilirsiniz" YAZILMAZ (PUAN karar 3).
 * İlerleme (15C, m13-veri-akis C): uygula sürerken GET /api/settings/veri/ilerleme okunur — tablo sırası + tablo başına
 * işlenen satır (tablo içi ara sayı yok; sayı yalnız tablo bitince artar). Okunamazsa sayım sırası "bekliyor" olarak
 * gösterilir, yüzde uydurulmaz.
 * Telefonda salt okunur (m13-veri-390): eylemler kapalı, neden yanında; deneme sayımı OKUNUR (kayıt değiştirmez).
 */
import { useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { apiGet } from '../../api/client'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import { Bilgi, Button, Card, Checkbox, ChoiceGrid, CoverageMeter, DateRange, Field, Icon, Metric, MQ_PHONE, NoticeCard, Num, Stepper, TextInput, fmtInt, useMedia } from '../../ui'
import { QueryBlock, ResultNote } from '../yonetim/durum'
import { SendError, arr, fmtBytes, fmtTs, num, obj, str, useInvalidateData, useSend } from '../yonetim/istek'
import { ayarYolu } from './yonlendirme'
import { TehlikeBolgesi, TehlikeOnay } from './bakim/TehlikeBolgesi'
import { YuklemelerListesi } from './bakim/Yuklemeler'
import { useAyarErisimi } from './kayit'

export type Islem = 'geri_al' | 'sil' | 'sifirla' | 'fabrika'

interface IslemTanim {
  islem: Islem
  baslik: string
  ne: string
  kalanlar: string
  dugme: string
  agir: boolean
}

export const ISLEMLER: IslemTanim[] = [
  {
    islem: 'geri_al',
    baslik: 'Yüklemeyi geri al',
    ne: 'Bir yüklemenin yazdıklarını kaldırır; güncellediği satırlar yükleme öncesi değerine döner.',
    kalanlar: 'Diğer yüklemeler, ayarlar, eşlemeler',
    dugme: 'Yükleme seç',
    agir: false,
  },
  {
    islem: 'sil',
    baslik: 'Sil',
    ne: 'Firmaya, veri türüne ve tarih aralığına göre kayıt siler.',
    kalanlar: 'Kalan firmalar ve türler, kullanıcılar, ayarlar',
    dugme: 'Kapsam seç',
    agir: false,
  },
  {
    islem: 'sifirla',
    baslik: 'Veriyi komple sil',
    ne: 'İçe aktarılan her şey gider: siparişler, talepler, teklifler, cari, tedarikçiler, ürünler, türemiş kategoriler, bulgular, kayıtlı listeler.',
    kalanlar: 'Kullanıcılar, firmalar ve firma yetkileri, ayarlar, kayıtlı eşlemeler, öğrenilen başlıklar, yükleme geçmişi',
    // T30A (kullanıcı 4): düğme başlıkla aynı dili konuşur; onay kelimesi SIFIRLA kalır (API sözleşmesi, kayıtlar)
    dugme: 'Veriyi komple sil…',
    agir: true,
  },
  {
    islem: 'fabrika',
    baslik: 'Fabrika ayarları',
    ne: 'Her şey gider: veri, eşlemeler, öğrenilen başlıklar, listeler, ayarlar, kullanıcılar.',
    kalanlar: 'Yalnız ilk yönetici · yedekler · denetim kaydı',
    dugme: 'Fabrika ayarlarına dön…',
    agir: true,
  },
]

const ADIMLAR = ['Kapsam', 'Deneme sayımı', 'Yedek ve onay', 'Sonuç']

export interface SayimSatir {
  tablo: string
  etiket: string
  satir: number
}

/** Tur 28-A: sil/geri al sonrası başka veri kullandığı için KALAN tedarikçi/ürün/firma (sayı + neden). */
export interface KalanOrtak extends SayimSatir {
  neden: string
}

export interface Sayim {
  tablolar: SayimSatir[]
  kalanOrtak: KalanOrtak[]
  /** sıfırla/fabrika sonrası dolu kalan tablolar (kullanıcı verisi) */
  kalanTablolar: SayimSatir[]
  geriDonen: SayimSatir[]
  toplam: number
  toplamGeriDonen: number
  listeKalem: number
  listeAdlar: string[]
  uyarilar: string[]
  /** bilgi (uyarı değil): ör. sıfırlamada korunan firmalar ve yetkiler */
  bilgiler: string[]
  geriAlinamaz: string[]
  sonradanDegisen: { kaynak: string; satir: number }[]
  onayMetni: string | null
  yedek: { name: string; size: number | null } | null
  yukleme: {
    id: number
    kaynakAd: string | null
    ts: string | null
    kullanici: string | null
  } | null
}

const satirlar = (x: unknown): SayimSatir[] =>
  arr(x).flatMap((r) => {
    const o = obj(r)
    const t = str(o?.tablo)
    const n = num(o?.satir)
    return o && t && n !== null ? [{ tablo: t, etiket: str(o.etiket) ?? t, satir: n }] : []
  })

export function parseSayim(raw: unknown): Sayim | null {
  const o = obj(raw)
  if (!o) return null
  const toplam = num(o.toplam)
  if (toplam === null) return null
  const liste = obj(o.listeler)
  const y = obj(o.yedek)
  const yk = obj(o.yukleme)
  return {
    tablolar: satirlar(o.tablolar),
    kalanOrtak: arr(o.kalan_ortak).flatMap((r) => {
      const k = obj(r)
      const n = num(k?.satir)
      return k && str(k.tablo) && n !== null
        ? [{ tablo: str(k.tablo)!, etiket: str(k.etiket) ?? str(k.tablo)!, satir: n, neden: str(k.neden) ?? '' }]
        : []
    }),
    kalanTablolar: satirlar(o.kalan_tablolar),
    geriDonen: satirlar(o.geri_donen),
    toplam,
    toplamGeriDonen: num(o.toplam_geri_donen) ?? 0,
    listeKalem: num(liste?.kalem) ?? 0,
    listeAdlar: arr(liste?.adlar).flatMap((a) => (str(a) ? [str(a)!] : [])),
    uyarilar: arr(o.uyarilar).flatMap((a) => (str(a) ? [str(a)!] : [])),
    bilgiler: arr(o.bilgiler).flatMap((a) => (str(a) ? [str(a)!] : [])),
    geriAlinamaz: arr(o.geri_alinamaz).flatMap((a) => (str(a) ? [str(a)!] : [])),
    sonradanDegisen: arr(o.sonradan_degisen).flatMap((r) => {
      const d = obj(r)
      const k = str(d?.kaynak)
      const n = num(d?.satir)
      return k && n !== null ? [{ kaynak: k, satir: n }] : []
    }),
    onayMetni: str(o.onay_metni),
    yedek: y && str(y.name) ? { name: str(y.name)!, size: num(y.size) } : null,
    yukleme:
      yk && num(yk.id) !== null
        ? {
            id: num(yk.id)!,
            kaynakAd: str(yk.kaynak_ad),
            ts: str(yk.ts),
            kullanici: str(yk.kullanici),
          }
        : null,
  }
}

interface Firma {
  id: number
  code: string
  name: string
}

interface Durum {
  firmalar: Firma[]
  turler: { tur: string; etiket: string; satir: number }[]
  sonYedek: {
    name: string
    createdAt: string | null
    size: number | null
  } | null
  ilkYonetici: string | null
}

function parseDurum(raw: unknown): Durum {
  const o = obj(raw)
  const sy = obj(o?.son_yedek)
  return {
    firmalar: arr(o?.firmalar).flatMap((r) => {
      const f = obj(r)
      const id = num(f?.id)
      return f && id !== null ? [{ id, code: str(f.code) ?? '', name: str(f.name) ?? '' }] : []
    }),
    turler: arr(o?.turler).flatMap((r) => {
      const t = obj(r)
      const tur = str(t?.tur)
      return t && tur ? [{ tur, etiket: str(t.etiket) ?? tur, satir: num(t.satir) ?? 0 }] : []
    }),
    sonYedek:
      sy && str(sy.name)
        ? {
            name: str(sy.name)!,
            createdAt: str(sy.created_at),
            size: num(sy.size),
          }
        : null,
    ilkYonetici: str(obj(o?.ilk_yonetici)?.username),
  }
}

// ── İlerleme (15C) ─────────────────────────────────────────────────────────

export interface IlerlemeSatir {
  tablo: string
  etiket: string
  beklenen: number
  islenen: number
  durum: string
}
export interface Ilerleme {
  durum: string
  tablolar: IlerlemeSatir[]
  geriDonen: IlerlemeSatir[]
}

const ilerlemeSatirlari = (x: unknown): IlerlemeSatir[] =>
  arr(x).flatMap((r) => {
    const o = obj(r)
    const t = str(o?.tablo)
    const b = num(o?.beklenen)
    const i = num(o?.islenen)
    return o && t && b !== null && i !== null ? [{ tablo: t, etiket: str(o.etiket) ?? t, beklenen: b, islenen: i, durum: str(o.durum) ?? 'bekliyor' }] : []
  })

export function parseIlerleme(raw: unknown): Ilerleme | null {
  const o = obj(raw)
  const d = str(o?.durum)
  if (!o || !d || d === 'yok') return null
  return { durum: d, tablolar: ilerlemeSatirlari(o.tablolar), geriDonen: ilerlemeSatirlari(o.geri_donen) }
}

const EVRE: Record<string, string> = {
  hazirlaniyor: 'Deneme sayımı yeniden hesaplanıyor',
  yedek: 'Yedek alınıyor',
  yurutuluyor: 'Siliniyor',
  kaydediliyor: 'Kaydediliyor',
  kaydedildi: 'Kaydedildi',
  bitti: 'Tamamlandı',
  geri_sarildi: 'Geri sarıldı · hiçbir değişiklik kalmadı',
  yapilmadi: 'İşlem yapılmadı',
}

/** m13-veri-akis C: "Siliniyor · 1.120 / 1.653" + tablo başına satır. Sayılar yalnız sunucudan; yoksa sayım sırası. */
export function IlerlemeKarti({ ilerleme, sayim, islem }: { ilerleme: Ilerleme | null; sayim: Sayim; islem: Islem }) {
  const satirlar: IlerlemeSatir[] = ilerleme
    ? [...ilerleme.tablolar, ...ilerleme.geriDonen.map((r) => ({ ...r, etiket: `${r.etiket} (önceki değerine)` }))]
    : [...sayim.tablolar, ...sayim.geriDonen].map((r) => ({ tablo: r.tablo, etiket: r.etiket, beklenen: r.satir, islenen: 0, durum: 'bekliyor' }))
  const beklenen = satirlar.reduce((a, r) => a + r.beklenen, 0)
  const islenen = satirlar.reduce((a, r) => a + Math.min(r.islenen, r.beklenen), 0)
  const evre = ilerleme ? (ilerleme.durum === 'yurutuluyor' && islem === 'geri_al' ? 'Geri alınıyor' : (EVRE[ilerleme.durum] ?? ilerleme.durum)) : 'İşlem sürüyor'
  return (
    <Card
      title={
        <>
          <Icon name={ilerleme && (ilerleme.durum === 'bitti' || ilerleme.durum === 'kaydedildi') ? 'circle-check' : 'refresh-cw'} size={14} /> {ilerleme ? `${evre} · ${fmtInt(islenen)} / ${fmtInt(beklenen)}` : evre}
        </>
      }
    >
      <div data-testid="veri-ilerleme" className="dui-stack">
        {ilerleme && <CoverageMeter pct={beklenen ? (100 * islenen) / beklenen : null} fullAt={100} showValue={false} label="İşlenen satır" />}
        {satirlar.map((r) => (
          <span key={`${r.tablo}-${r.etiket}`} data-durum={r.durum}>
            <Icon name={r.durum === 'tamam' ? 'circle-check' : r.durum === 'isleniyor' ? 'refresh-cw' : r.durum === 'kismi' ? 'circle' : 'circle-dashed'} size={13} /> {r.etiket} ·{' '}
            <Num>{`${fmtInt(r.islenen)} / ${fmtInt(r.beklenen)}`}</Num>
            {r.durum === 'bekliyor' ? <span className="dui-card__sub"> · bekliyor</span> : r.durum === 'isleniyor' ? <span className="dui-card__sub"> · işleniyor</span> : null}
          </span>
        ))}
        {!ilerleme && <span className="dui-card__sub">İlerleme sunucudan henüz okunamadı; tablolar sayım sırasıyla gösteriliyor.</span>}
        <span className="dui-card__sub">Tek işlemdir: yarıda kesilirse hiçbir değişiklik kalmaz. Sayılar işlem içindedir; kayıt tamamlanınca kalıcı olur. Bu sayfa açık kalmalı.</span>
      </div>
    </Card>
  )
}

/** Sayım/sonuç satırları: "412 sipariş · 1.204 sipariş kalemi". */
export const sayimMetni = (rows: SayimSatir[]) => rows.map((r) => `${fmtInt(r.satir)} ${r.etiket}`).join(' · ')

/** Tur 28-A: kalan kayıtlar tek satır; sebep (hangi veri kullanıyor) Mesaj 18 yazı bütçesiyle (i) arkasında. */
function KalanSatiri({ sayim, testId }: { sayim: Sayim; testId: string }) {
  if (sayim.kalanOrtak.length > 0)
    return (
      <span data-testid={testId}>
        {sayimMetni(sayim.kalanOrtak)} kalır — başka veride kullanılıyor{' '}
        <Bilgi label="Kalan kayıtlar: neden" title="Neden kaldı">
          {sayim.kalanOrtak.map((r) => (
            <p key={r.tablo}>
              {fmtInt(r.satir)} {r.etiket}: {r.neden}
            </p>
          ))}
          <p>Yalnız hiçbir veride kullanılmayan kayıt silinir. Hepsini kaldırmak için kullanan veri türlerini de seçin.</p>
        </Bilgi>
      </span>
    )
  if (sayim.kalanTablolar.length > 0)
    return (
      <span data-testid={testId}>
        Yalnız kullanıcı verisi kalır{' '}
        <Bilgi label="Kalan tablolar" title="Kalan">
          <p>{sayimMetni(sayim.kalanTablolar)}</p>
        </Bilgi>
      </span>
    )
  return null
}

export function VeriYonetimiBolumu() {
  const [sp, setSp] = useSearchParams()
  const phone = useMedia(MQ_PHONE)
  // Tur 53 P2 (S1=B): İçeri aktar izni devredilen kullanıcı Yüklemeler'i görür (liste + yalnız son yüklemeyi geri al);
  // veri durumu (yedek + ilk yönetici) ve tehlikeli işlemler YALNIZ yöneticide — uç istenmez, bölge çizilmez
  const { yonetici } = useAyarErisimi()
  const durumQ = useApiGet('/api/settings/veri/durum', undefined, { enabled: yonetici })
  const durum = useMemo(() => parseDurum(durumQ.data), [durumQ.data])
  const raw = sp.get('islem')
  const secili = ISLEMLER.find((i) => i.islem === raw && (yonetici || i.islem === 'geri_al')) ?? null
  const runParam = sp.get('run')

  const ac = (islem: Islem | null) => {
    const n = new URLSearchParams(sp)
    if (islem) n.set('islem', islem)
    else {
      n.delete('islem')
      n.delete('run')
    }
    setSp(n)
  }

  const geriAl = (run: number) => {
    const n = new URLSearchParams(sp)
    n.set('islem', 'geri_al')
    n.set('run', String(run))
    setSp(n)
  }
  // Mesaj 38: "Geri al" tek giriş (Yüklemeler listesinin son satırı); kart ızgarasında yalnız tehlikeli işlemler kalır
  const tehlikeli = ISLEMLER.filter((t) => t.islem !== 'geri_al')

  if (!yonetici)
    return (
      <div className="dui-stack">
        {secili ? (
          <IslemAkisi key={`${secili.islem}-${runParam ?? ''}`} tanim={secili} durum={durum} runParam={runParam} saltOkur={phone} onKapat={() => ac(null)} />
        ) : (
          <YuklemelerListesi onGeriAl={geriAl} saltOkur={phone} />
        )}
      </div>
    )

  return (
    <div className="dui-stack">
      <p className="dui-card__sub">
        {phone ? 'yönetici · salt okunur' : 'Kayıtları kaldıran işlemler. Hiçbiri yedek alınmadan çalışmaz; her biri önce ne kadar kaydı etkileyeceğini sayar.'}
      </p>
      <QueryBlock query={durumQ} what="Veri yönetimi durumu">
        {() => (
          <>
            <p className="dui-card__sub">
              <Icon name="database" size={13} /> Son yedek:{' '}
              {durum.sonYedek ? (
                <>
                  <Num>{durum.sonYedek.name}</Num> · {fmtBytes(durum.sonYedek.size) ?? '—'} · {fmtTs(durum.sonYedek.createdAt) ?? '—'}
                </>
              ) : (
                'henüz yedek yok'
              )}
            </p>
            {phone && (
              <NoticeCard kind="bilgi" title="Telefonda salt okunur">
                Kayıt kaldıran işlemler masaüstünden yapılır: onay ve yedek adımları geniş ekran ister.
              </NoticeCard>
            )}
            {secili ? (
              <IslemAkisi key={`${secili.islem}-${runParam ?? ''}`} tanim={secili} durum={durum} runParam={runParam} saltOkur={phone} onKapat={() => ac(null)} />
            ) : (
              <>
                <YuklemelerListesi onGeriAl={geriAl} saltOkur={phone} />
                <TehlikeBolgesi>
                  <div className="dui-ayar-veri-tehlike__izgara">
                    {tehlikeli.map((t) => (
                      <Card
                        key={t.islem}
                        title={
                          <>
                            {t.agir && <Icon name="triangle-alert" size={14} />} {t.baslik}
                          </>
                        }
                        gap="tight"
                      >
                        <span>{t.ne}</span>
                        <span className="dui-card__sub">
                          Kalanlar:{' '}
                          {t.islem === 'fabrika' && durum.ilkYonetici ? `Yalnız ilk yönetici: ${durum.ilkYonetici} · yedekler · denetim kaydı` : t.kalanlar}
                        </span>
                        <div className="dui-toolbar">
                          {phone ? (
                            <>
                              {/* Tur 83: iki düğme tek satır — kilit ikon düğme (ad aria-label'da), neden yanındaki notta */}
                              <Button disabled icon="lock" label="Masaüstünde" title="Masaüstünde yapılır" />
                              <Button icon="eye" onClick={() => ac(t.islem)}>
                                Deneme sayımını gör
                              </Button>
                              <span className="dui-card__sub">bu ekrandan yapılmaz; deneme sayımı okunur</span>
                            </>
                          ) : (
                            <Button icon="arrow-right" onClick={() => ac(t.islem)}>
                              {t.dugme}
                            </Button>
                          )}
                        </div>
                      </Card>
                    ))}
                  </div>
                </TehlikeBolgesi>
              </>
            )}
          </>
        )}
      </QueryBlock>
    </div>
  )
}

function IslemAkisi({
  tanim,
  durum,
  runParam,
  saltOkur = false,
  onKapat,
}: {
  tanim: IslemTanim
  durum: Durum
  runParam: string | null
  /** telefon: kapsam + deneme sayımı okunur; yedek/onay/uygula kapalı (m13-veri-390) */
  saltOkur?: boolean
  onKapat: () => void
}) {
  const send = useSend()
  const invalidate = useInvalidateData()
  const [firmalar, setFirmalar] = useState<number[]>([])
  const [turler, setTurler] = useState<string[]>(['siparis'])
  const [bas, setBas] = useState('')
  const [bit, setBit] = useState('')
  // dolu ama geçersiz/yarım tarih kutusu: değer '' olur ve istekten düşer → kapsam TÜM tarihler olurdu; bu yüzden ayrı izlenir
  const [basGecerli, setBasGecerli] = useState(true)
  const [bitGecerli, setBitGecerli] = useState(true)
  const [runId, setRunId] = useState(runParam ?? '')
  const [sonrakiler, setSonrakiler] = useState<'koru' | 'geri_al'>('koru')
  const [sayimKayit, setSayimKayit] = useState<{ anahtar: string; sayim: Sayim | null } | null>(null)
  const [onay, setOnay] = useState('')
  const [parola, setParola] = useState('')
  const [busy, setBusy] = useState<'say' | 'uygula' | null>(null)
  const [hata, setHata] = useState<{
    status: number | null
    text: string
  } | null>(null)
  const [sonuc, setSonuc] = useState<Sayim | null>(null)
  const [onayAdimiKayit, setOnayAdimi] = useState(false)
  const [ilerleme, setIlerleme] = useState<Ilerleme | null>(null)

  const kapsam = useMemo(() => {
    if (tanim.islem === 'geri_al')
      return {
        islem: 'geri_al',
        run_id: Number(runId.replace('#', '')),
        sonrakiler,
      }
    if (tanim.islem === 'sil')
      return {
        islem: 'sil',
        firmalar,
        turler,
        baslangic: bas || undefined,
        bitis: bit || undefined,
      }
    return { islem: tanim.islem }
  }, [tanim.islem, runId, sonrakiler, firmalar, turler, bas, bit])

  // Kapsam değişince eski sayım geçersiz (onay adımı bayat sayıyla açılmaz): sayım hangi kapsamla alındıysa onunla saklanır
  const kapsamAnahtari = JSON.stringify(kapsam)
  const tarihGecersiz = tanim.islem === 'sil' && (!basGecerli || !bitGecerli)
  const sayim = sayimKayit && sayimKayit.anahtar === kapsamAnahtari ? sayimKayit.sayim : null
  const onayAdimi = onayAdimiKayit && sayim !== null && !saltOkur

  async function say() {
    if (tarihGecersiz) return
    setBusy('say')
    setHata(null)
    try {
      setSayimKayit({ anahtar: kapsamAnahtari, sayim: parseSayim(await send('POST', '/api/settings/veri/sayim', { body: kapsam })) })
      setOnayAdimi(false)
      setOnay('')
    } catch (e) {
      setHata({
        status: e instanceof SendError ? e.status : null,
        text: errorText(e),
      })
    } finally {
      setBusy(null)
    }
  }

  async function uygula() {
    if (!sayim || tarihGecersiz) return
    setBusy('uygula')
    setHata(null)
    setIlerleme(null)
    const anahtar = typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`
    let bitti = false
    // İstek sürerken ilerleme okunur (sunucudaki tablo başına sayı); okunamazsa kart sayım sırasını gösterir
    const izle = async () => {
      while (!bitti) {
        try {
          const r = parseIlerleme(await apiGet('/api/settings/veri/ilerleme', { query: { anahtar } }))
          if (!bitti && r) setIlerleme(r)
        } catch {
          // okunamadı: kart "henüz okunamadı" der
        }
        await new Promise((res) => setTimeout(res, 400))
      }
    }
    void izle()
    try {
      const body = {
        ...kapsam,
        ilerleme_anahtari: anahtar,
        onay,
        parola: tanim.islem === 'fabrika' ? parola : undefined,
        beklenen_toplam: sayim.toplam,
        beklenen_geri_donen: sayim.toplamGeriDonen,
      }
      const out = parseSayim(await send('POST', '/api/settings/veri/uygula', { body }, ['/api/settings/backups', '/api/settings/veri/durum', '/api/import/runs']))
      void invalidate()
      setSonuc(out)
    } catch (e) {
      setHata({
        status: e instanceof SendError ? e.status : null,
        text: errorText(e),
      })
    } finally {
      bitti = true
      setIlerleme(null)
      setBusy(null)
    }
  }

  const adim = sonuc ? 3 : onayAdimi ? 2 : sayim ? 1 : 0
  const navigate = useNavigate()
  const yedegeDon = (ad: string) => void navigate(ayarYolu('veri', 'yedekler', { yedek: ad }))
  const kapsamGecerli = tanim.islem !== 'sil' || turler.length > 0
  const geriAlGecerli = tanim.islem !== 'geri_al' || /^#?\d+$/.test(runId.trim())

  return (
    <section className="dui-stack" aria-label={tanim.baslik}>
      <div className="dui-toolbar">
        <strong>{tanim.baslik}</strong>
        {/* telefonda adım şeridi yok (m13-veri-390): yalnız okunur, 390'a sığmaz */}
        {saltOkur ? <span className="dui-card__sub">salt okunur · deneme sayımı</span> : <Stepper steps={ADIMLAR} current={adim} label={`${tanim.baslik} adımları`} />}
      </div>

      {hata && hata.status === 507 ? (
        <NoticeCard
          kind="hata"
          title="Yedek alınamadı. İşlem çalışmadı."
          action={
            <Button icon="refresh-cw" onClick={() => void uygula()}>
              Yeniden dene
            </Button>
          }
        >
          {hata.text} Eski yedek silmek bu ekrandan yapılmaz; Yedekler sekmesinde, adını görerek yapılır.
        </NoticeCard>
      ) : hata ? (
        <ResultNote ok={false}>{hata.text}</ResultNote>
      ) : null}

      {sonuc ? (
        <SonucKarti tanim={tanim} sonuc={sonuc} onYedek={yedegeDon} onKapat={onKapat} />
      ) : (
        <>
          <Card title="Kapsam">
            {tanim.islem === 'geri_al' && (
              <>
                {runParam ? (
                  <p>
                    Geri alınacak yükleme: <Num>{`#${runParam.replace('#', '')}`}</Num> · yalnız son yükleme geri alınır (sunucu da denetler)
                  </p>
                ) : (
                  <Field label="Yükleme numarası" hint="Yalnız son yükleme geri alınır: Yüklemeler listesinin son satırındaki Geri al">
                    <TextInput value={runId} onChange={(e) => setRunId(e.target.value)} inputMode="numeric" placeholder="#214" />
                  </Field>
                )}
                <ChoiceGrid
                  label="Sonradan değişen satırlar"
                  value={sonrakiler}
                  onChange={setSonrakiler}
                  options={[
                    {
                      value: 'koru',
                      label: 'Sonraki değişiklikleri koru',
                      hint: 'Sonraki yüklemenin dokunduğu satırlar yerinde kalır. Önerilen.',
                    },
                    {
                      value: 'geri_al',
                      label: 'Onları da geri al',
                      hint: 'Sonraki yüklemelerin bu satırlardaki etkisi kaybolur.',
                    },
                  ]}
                />
              </>
            )}
            {tanim.islem === 'sil' && (
              <div className={saltOkur ? 'dui-stack' : 'dui-grid-3'}>
                <div className="dui-field" role="group" aria-label="Firma">
                  <span className="dui-field__label">Firma</span>
                  <div className="dui-stack">
                    <Checkbox label="Tümü" checked={firmalar.length === 0} onChange={() => setFirmalar([])} />
                    {durum.firmalar.map((f) => (
                      <Checkbox
                        key={f.id}
                        label={`${f.code} · ${f.name}`}
                        checked={firmalar.includes(f.id)}
                        onChange={(e) => setFirmalar(e.target.checked ? [...firmalar, f.id] : firmalar.filter((x) => x !== f.id))}
                      />
                    ))}
                  </div>
                </div>
                <div className="dui-field" role="group" aria-label="Veri türü">
                  <span className="dui-field__label">Veri türü</span>
                  <div className="dui-stack">
                    {durum.turler.map((t) => (
                      <Checkbox
                        key={t.tur}
                        label={`${t.etiket} (${fmtInt(t.satir)})`}
                        checked={turler.includes(t.tur)}
                        onChange={(e) => setTurler(e.target.checked ? [...turler, t.tur] : turler.filter((x) => x !== t.tur))}
                      />
                    ))}
                  </div>
                </div>
                <div className="dui-field" role="group" aria-label="Tarih aralığı">
                  <span className="dui-field__label">Tarih aralığı · isteğe bağlı</span>
                  {/* Tur 61-A2 (K15): ortak DateRange satır içi kipi — uçlar ayrı, biri boş kalabilir (yarı açık); geçersiz uç silmeyi kilitler */}
                  <div className="dui-toolbar">
                    <DateRange satirIci bas={bas} onBas={setBas} bit={bit} onBit={setBit} onBasGecerlilik={setBasGecerli} onBitGecerlilik={setBitGecerli} />
                  </div>
                  {tarihGecersiz && (
                    <span className="dui-field__error" role="alert">
                      Geçersiz tarih (GG.AA.YYYY)
                    </span>
                  )}
                  <span className="dui-field__hint">Borç / Alacak dönem bakiyesidir; tarih aralığıyla silinmez.</span>
                </div>
              </div>
            )}
            {(tanim.islem === 'sifirla' || tanim.islem === 'fabrika') && (
              <div className="dui-grid-2">
                <div>
                  <strong>Gidecek</strong>
                  <p>{tanim.ne}</p>
                </div>
                <div>
                  <strong>Kalacak</strong>
                  <p>
                    {tanim.islem === 'fabrika' && durum.ilkYonetici
                      ? `Yönetici: ${durum.ilkYonetici} (ilk yönetici) · yedekler silinmez · denetim kaydı`
                      : tanim.kalanlar}
                  </p>
                </div>
              </div>
            )}
            <div className="dui-toolbar">
              <Button icon="chevron-left" onClick={onKapat}>
                Vazgeç
              </Button>
              <Button variant="primary" icon="arrow-right" disabled={busy !== null || !kapsamGecerli || !geriAlGecerli || tarihGecersiz} onClick={() => void say()}>
                {busy === 'say' ? 'Sayılıyor…' : 'Deneme sayımı'}
              </Button>
            </div>
          </Card>

          {sayim && <SayimKarti sayim={sayim} islem={tanim.islem} />}

          {sayim && saltOkur && (
            <div className="dui-toolbar" data-testid="salt-okur-kilit">
              <Button disabled icon="lock">
                Masaüstünde
              </Button>
              <span className="dui-card__sub">Sayım okunabilir; kayıt kaldıran adım masaüstünden yapılır: onay ve yedek geniş ekran ister.</span>
            </div>
          )}

          {sayim && !onayAdimi && !saltOkur && (
            <div className="dui-toolbar">
              <span className="dui-card__sub">Sonraki adımda yedek alınır; yedek alınmazsa işlem çalışmaz.</span>
              <Button variant="primary" icon="arrow-right" disabled={sayim.toplam + sayim.toplamGeriDonen === 0 || tarihGecersiz} onClick={() => setOnayAdimi(true)}>
                Devam: yedek ve onay
              </Button>
            </div>
          )}

          {sayim && onayAdimi && (
            <TehlikeOnay
              sayim={{
                durum: 'tamam',
                bos: sayim.toplam + sayim.toplamGeriDonen === 0,
                metin: (
                  <span>
                    Sunucu saydı: <Num>{fmtInt(sayim.toplam)}</Num> kayıt
                    {tanim.islem === 'geri_al' ? (
                      <>
                        {' '}
                        · <Num>{fmtInt(sayim.toplamGeriDonen)}</Num> satır yükleme öncesine döner
                      </>
                    ) : (
                      ' kaldırılır'
                    )}
                  </span>
                ),
              }}
              beklenen={sayim.onayMetni}
              onay={onay}
              setOnay={setOnay}
              etiket={
                tanim.islem === 'sil'
                  ? 'Onaylamak için firma adını yazın'
                  : tanim.islem === 'geri_al'
                    ? 'Onaylamak için yükleme numarasını yazın'
                    : 'Onaylamak için SIFIRLA yazın'
              }
              yedekNotu={<>Önce yedek alınır (“öncesi-{tanim.islem === 'geri_al' ? 'geri-al' : tanim.islem}”). Yedek alınamazsa hiçbir kayıt değişmez.</>}
              ek={
                tanim.islem === 'fabrika' ? (
                  <Field label="Yönetici parolanız">
                    <TextInput type="password" value={parola} onChange={(e) => setParola(e.target.value)} autoComplete="current-password" />
                  </Field>
                ) : undefined
              }
              ekGecerli={tanim.islem !== 'fabrika' || parola.length > 0}
              mesgul={busy !== null || tarihGecersiz}
              dugmeIkon={tanim.islem === 'geri_al' ? 'undo-2' : 'circle-x'}
              dugme={
                busy === 'uygula'
                  ? 'Yürütülüyor…'
                  : tanim.islem === 'geri_al'
                    ? `Yüklemeyi geri al (${fmtInt(sayim.toplam + sayim.toplamGeriDonen)} satır)`
                    : `${fmtInt(sayim.toplam)} kaydı sil`
              }
              onUygula={() => void uygula()}
              onVazgec={() => setOnayAdimi(false)}
            >
              {busy === 'uygula' && <IlerlemeKarti ilerleme={ilerleme} sayim={sayim} islem={tanim.islem} />}
              <p className="dui-card__sub">Silme geri alınamaz; geri dönüş yalnız alınan yedekten olur.</p>
            </TehlikeOnay>
          )}
        </>
      )}
    </section>
  )
}

export function SayimKarti({ sayim, islem }: { sayim: Sayim; islem: Islem }) {
  return (
    <Card title="Deneme sayımı · hiçbir kayıt değişmedi">
      <div className="dui-grid-3">
        {sayim.tablolar.map((r) => (
          <Metric key={r.tablo} label={islem === 'geri_al' ? 'Kaldırılacak' : 'Silinecek'} value={fmtInt(r.satir)} sub={r.etiket} />
        ))}
        {sayim.geriDonen.map((r) => (
          <Metric key={`g-${r.tablo}`} label="Önceki değerine dönecek" value={fmtInt(r.satir)} sub={r.etiket} />
        ))}
        {islem === 'geri_al' &&
          sayim.sonradanDegisen.map((d) => <Metric key={`s-${d.kaynak}`} label="Sonradan değişti" value={fmtInt(d.satir)} sub={d.kaynak} />)}
        <Metric
          label="Etkilenen kayıtlı liste"
          value={fmtInt(sayim.listeAdlar.length)}
          sub={sayim.listeKalem ? `${fmtInt(sayim.listeKalem)} kalem düşer` : 'kalem düşmez'}
        />
      </div>
      {sayim.tablolar.length === 0 && sayim.geriDonen.length === 0 && <NoticeCard kind="gercek-sifir" title="Bu kapsamda etkilenecek kayıt yok" />}
      {(sayim.kalanOrtak.length > 0 || sayim.kalanTablolar.length > 0) && (
        <p className="dui-card__sub">
          <KalanSatiri sayim={sayim} testId="vy-sayim-kalan" />
        </p>
      )}
      {sayim.listeAdlar.length > 0 && (
        <p className="dui-card__sub">
          Etkilenen kayıtlı listeler: {sayim.listeAdlar.map((a) => `“${a}”`).join(', ')}. Listeler kalır; bu kayıtlar listelerden düşer.
        </p>
      )}
      {sayim.uyarilar.map((u) => (
        <p key={u} className="dui-card__sub">
          <Icon name="triangle-alert" size={13} /> {u}
        </p>
      ))}
      {[...sayim.bilgiler, ...sayim.geriAlinamaz].map((u) => (
        <p key={u} className="dui-card__sub">
          <Icon name="info" size={13} /> {u}
        </p>
      ))}
    </Card>
  )
}

function SonucKarti({ tanim, sonuc, onYedek, onKapat }: { tanim: IslemTanim; sonuc: Sayim; onYedek: (ad: string) => void; onKapat: () => void }) {
  return (
    <Card
      title={
        <>
          <Icon name="circle-check" size={14} /> {tanim.islem === 'geri_al' ? 'Yükleme geri alındı' : `${fmtInt(sonuc.toplam)} kayıt silindi`}
        </>
      }
    >
      <dl className="dui-kv">
        <dt>Silinen</dt>
        <dd>{sayimMetni(sonuc.tablolar) || 'yok'}</dd>
        {(sonuc.kalanOrtak.length > 0 || sonuc.kalanTablolar.length > 0) && (
          <>
            <dt>Kalan</dt>
            <dd>
              <KalanSatiri sayim={sonuc} testId="vy-sonuc-kalan" />
            </dd>
          </>
        )}
        {sonuc.geriDonen.length > 0 && (
          <>
            <dt>Önceki değerine dönen</dt>
            <dd>{sayimMetni(sonuc.geriDonen)}</dd>
          </>
        )}
        <dt>Listeler</dt>
        <dd>{sonuc.listeAdlar.length ? `${fmtInt(sonuc.listeAdlar.length)} liste güncellendi (${fmtInt(sonuc.listeKalem)} kalem düştü)` : 'etkilenmedi'}</dd>
        <dt>Yedek</dt>
        <dd>
          <Num>{sonuc.yedek?.name ?? '—'}</Num> {sonuc.yedek?.size != null && `· ${fmtBytes(sonuc.yedek.size)}`}
        </dd>
      </dl>
      <div className="dui-toolbar">
        {sonuc.yedek && (
          <Button icon="clock" onClick={() => onYedek(sonuc.yedek!.name)}>
            Bu yedekten geri dön
          </Button>
        )}
        <Button onClick={onKapat}>Veri yönetimine dön</Button>
      </div>
      <p className="dui-card__sub">Bu yedekten geri dönüş Yedekler sekmesinde açılır; işlem denetim kaydına yazıldı.</p>
    </Card>
  )
}
