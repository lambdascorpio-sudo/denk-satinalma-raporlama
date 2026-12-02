/**
 * Tur 53 P0a (Mesaj 38 ayarlar-ana-notes §2, §5) — Ayarlar ana sayfası: önce iş (bekleyen kartlar), sonra 4 dengeli
 * sütun (Veri bakımı + Erişim · Tanımlar + Sistem · Hesap kuralları · Son değişiklikler). Telefon: grup listesi.
 * Sayılar YALNIZ uçtan: `GET /api/ayarlar/bekleyen` (P0b) ve `GET /api/settings/denetim?eylem=a,b,c`.
 * Uç yoksa / hata → kart "veri yok"; alan "hesaplanamadi" → "hesaplanamadı"; ASLA 0 uydurulmaz.
 */
import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { apiGet, type GetPath } from '../../api/client'
import { useApiGet } from '../../api/query'
import { Icon, InfoTip, MQ_PHONE, useMedia } from '../../ui'
import { arr, fmtTs, obj, str } from '../yonetim/istek'
import { eylemAdi } from './denetimEylemleri'
import { AYAR_GRUPLARI, bolumYolu, gorunurGruplar, grubunBolumleri, useAyarErisimi, type AyarGrubu } from './kayit'
import { ayarYolu, type AyarGrubuAnahtari } from './yonlendirme'

// ── API istemcisi (P0b uçları) ────────────────────────────────────────────────────────────────────────────────────
/** P0b ucu; şema (schema.d.ts) P0b birleşince üretilir — o güne kadar tipsiz GET. */
export const BEKLEYEN_UCU = '/api/ayarlar/bekleyen'

export function bekleyenGetir(signal?: AbortSignal): Promise<unknown> {
  return apiGet(BEKLEYEN_UCU as unknown as GetPath, undefined, signal) as Promise<unknown>
}

/** Son değişiklikler sütununun denetim eylemleri (virgüllü `eylem`, P0b). */
export const SON_DEGISIKLIK_EYLEMLERI = [
  'ayar_degistir',
  'ekip_ayar',
  'yayin_profili',
  'profil_olustur',
  'profil_duzenle',
  'profil_kopyala',
  'profil_sil',
  'kullanici_ekle',
  'kullanici_sil',
  'kullanici_rol',
  'kullanici_profil',
  'kullanici_durum',
  'yedek_elle',
  'yedek_sil',
  'sozluk_kaydet',
  'sozluk_sil',
] as const

// Eylem adları: ortak sözlük (./denetimEylemleri — Denetim kaydı tablosuyla aynı kaynak, Tur 62-A EK)

const SON_DEGISIKLIK_SAYISI = 7

// ── Bekleyen kartlar: yanıt çözümü ────────────────────────────────────────────────────────────────────────────────
export type KartDegeri =
  | { tur: 'sayi'; n: number; alt?: string | null; bilgi?: string | null }
  | { tur: 'zaman'; ts: string; alt?: string | null; bilgi?: string | null }
  /** sayı bilinmiyor: "veri yok" (ya da daha doğru bir ad: "kayıt yok") */
  | { tur: 'yok'; metin?: string; bilgi?: string | null }
  /** sunucu hesaplayamadı */
  | { tur: 'hata'; ts?: string | null }

export interface Bekleyen {
  veriDuzeltme: KartDegeri
  kategorisiz: KartDegeri
  ilkGiris: KartDegeri
  sonYedek: KartDegeri
  sonYukleme: KartDegeri
}

const YOK: KartDegeri = { tur: 'yok' }
export const BEKLEYEN_YOK: Bekleyen = { veriDuzeltme: YOK, kategorisiz: YOK, ilkGiris: YOK, sonYedek: YOK, sonYukleme: YOK }

const HESAPLANAMADI = 'hesaplanamadi'
const sayi = (x: unknown): number | null => (typeof x === 'number' && Number.isFinite(x) ? x : null)
const SEKME_ADI: Record<string, string> = { elle: 'Elle', benzer: 'Benzer adlar', kayit: 'Kayıt' }

function sekmeMetni(x: unknown): string | null {
  const parca: string[] = []
  const o = obj(x)
  if (o && !Array.isArray(x)) {
    for (const [k, v] of Object.entries(o)) {
      const n = sayi(v) ?? sayi(obj(v)?.n) ?? sayi(obj(v)?.toplam)
      if (n !== null) parca.push(`${SEKME_ADI[k] ?? k} ${n.toLocaleString('tr-TR')}`)
    }
  } else
    for (const s of arr(x)) {
      const so = obj(s)
      const ad = str(so?.ad) ?? str(so?.anahtar)
      const n = sayi(so?.n) ?? sayi(so?.toplam)
      if (ad && n !== null) parca.push(`${SEKME_ADI[ad] ?? ad} ${n.toLocaleString('tr-TR')}`)
    }
  return parca.length ? parca.join(' · ') : null
}

function adlar(x: unknown): string | null {
  const l = arr(x).flatMap((k) => {
    const o = obj(k)
    const ad = typeof k === 'string' ? k : (str(o?.gorunen_ad) ?? str(o?.ad) ?? str(o?.username))
    return ad ? [ad] : []
  })
  return l.length ? l.join(', ') : null
}

/** Sunucu yanıtı → kart değerleri. Her alan ayrı çözülür; tanınmayan biçim "veri yok" olur, 0 olmaz. */
export function bekleyenCoz(x: unknown): Bekleyen {
  const d = obj(x)
  if (!d) return BEKLEYEN_YOK
  const hata = (v: unknown) => v === HESAPLANAMADI

  const vd = d.veri_duzeltme
  const vdo = obj(vd)
  const vdTs = str(vdo?.hesap_ts)
  const veriDuzeltme: KartDegeri = hata(vd)
    ? { tur: 'hata' }
    : hata(vdo?.toplam)
      ? { tur: 'hata', ts: vdTs }
      : sayi(vdo?.toplam) !== null
        ? { tur: 'sayi', n: sayi(vdo?.toplam) as number, alt: sekmeMetni(vdo?.sekmeler), bilgi: vdTs ? `Son hesap: ${fmtTs(vdTs) ?? vdTs}` : null }
        : YOK

  const ku = d.kategorisiz_urun
  const kuN = sayi(ku) ?? sayi(obj(ku)?.n) ?? sayi(obj(ku)?.toplam)
  const kategorisiz: KartDegeri = hata(ku) ? { tur: 'hata' } : kuN !== null ? { tur: 'sayi', n: kuN } : YOK

  const ig = d.ilk_giris_yok
  const igo = obj(ig)
  const igN = sayi(igo?.n)
  const bas = str(igo?.kayit_baslangic)
  const basBilgi = bas ? `Giriş kaydı ${fmtTs(bas, 'yerel', 'tarih') ?? bas} tarihinde başladı; daha önce açılan kullanıcılar sayılmaz.` : null
  const ilkGiris: KartDegeri = hata(ig)
    ? { tur: 'hata' }
    : igN !== null
      ? { tur: 'sayi', n: igN, alt: adlar(igo?.kullanicilar), bilgi: basBilgi }
      : igo
        ? { tur: 'yok', metin: 'kayıt yok', bilgi: basBilgi }
        : YOK

  const sy = d.son_yedek
  const syo = obj(sy)
  const syTs = str(syo?.ts)
  const basarisiz = str(syo?.son_basarisiz) ?? str(obj(syo?.son_basarisiz)?.ts)
  const basarisizMetni = basarisiz ? `Son başarısız deneme: ${fmtTs(basarisiz) ?? basarisiz}` : null
  const sonYedek: KartDegeri = hata(sy)
    ? { tur: 'hata' }
    : syTs
      ? { tur: 'zaman', ts: syTs, alt: basarisizMetni }
      : syo
        ? { tur: 'yok', metin: 'başarılı yedek yok', bilgi: basarisizMetni }
        : YOK

  const yk = d.son_yukleme
  const yko = obj(yk)
  const ykTs = str(yko?.ts)
  const satir = sayi(yko?.satir)
  const sonYukleme: KartDegeri = hata(yk)
    ? { tur: 'hata' }
    : ykTs
      ? { tur: 'zaman', ts: ykTs, alt: satir !== null ? `${satir.toLocaleString('tr-TR')} satır` : null }
      : YOK

  return { veriDuzeltme, kategorisiz, ilkGiris, sonYedek, sonYukleme }
}

/** "bugün" · "dün" · "N gün önce" (gelecek tarih → tarih yazılır) */
export function goreliGun(ts: string, simdi: Date = new Date()): string {
  const t = new Date(ts.replace(' ', 'T'))
  if (Number.isNaN(t.getTime())) return ts
  const gun = Math.floor((Date.UTC(simdi.getFullYear(), simdi.getMonth(), simdi.getDate()) - Date.UTC(t.getFullYear(), t.getMonth(), t.getDate())) / 86_400_000)
  if (gun < 0) return fmtTs(ts, 'yerel', 'tarih') ?? ts
  if (gun === 0) return 'bugün'
  if (gun === 1) return 'dün'
  return `${gun.toLocaleString('tr-TR')} gün önce`
}

// ── Kart ──────────────────────────────────────────────────────────────────────────────────────────────────────────
function BekleyenKart({
  anahtar,
  ad,
  neyi,
  deger,
  eylem,
  genis,
}: {
  anahtar: string
  ad: string
  /** kartın neyi saydığı ((i) metni) */
  neyi: string
  deger: KartDegeri
  eylem: { ad: string; to: string }
  /** yalnız geniş ekranda (1920) görünen 5. kart */
  genis?: boolean
}) {
  let ana: ReactNode
  let alt: ReactNode = null
  let bilgi: string | null = null
  if (deger.tur === 'sayi') {
    ana = deger.n.toLocaleString('tr-TR')
    alt = deger.alt ?? null
    bilgi = deger.bilgi ?? null
  } else if (deger.tur === 'zaman') {
    ana = goreliGun(deger.ts)
    alt = deger.alt ?? fmtTs(deger.ts)
    bilgi = deger.bilgi ?? `Zaman: ${fmtTs(deger.ts) ?? deger.ts}`
  } else if (deger.tur === 'hata') {
    ana = 'hesaplanamadı'
    alt = deger.ts ? `son deneme ${fmtTs(deger.ts) ?? deger.ts}` : null
  } else {
    ana = deger.metin ?? 'veri yok'
    bilgi = deger.bilgi ?? null
  }
  const sayiYok = deger.tur === 'yok' || deger.tur === 'hata'
  // Tur 94-E: telefonda kart tek satır (ad · değer · eylem); alt satır (i) ipucuna taşınır
  const telefon = useMedia(MQ_PHONE)
  return (
    <li className={genis ? 'dui-ayar-kart dui-ayar-kart--genis' : 'dui-ayar-kart'} data-testid={`bekleyen-${anahtar}`} data-durum={deger.tur}>
      <span className="dui-ayar-kart__bas">
        <span className="dui-ayar-kart__ad">{ad}</span>
        <InfoTip label={`${ad}: neyi sayar`} align="end">
          {neyi}
          {bilgi ? ` ${bilgi}` : ''}
          {telefon && alt ? <> · {alt}</> : null}
        </InfoTip>
      </span>
      <span className={sayiYok ? 'dui-ayar-kart__deger dui-ayar-kart__deger--yok' : 'dui-ayar-kart__deger dui-num'} data-testid={`bekleyen-${anahtar}-deger`}>
        {ana}
      </span>
      {!telefon && <span className="dui-ayar-kart__alt">{alt}</span>}
      <Link className="dui-link dui-ayar-kart__eylem" to={eylem.to}>
        {eylem.ad}
      </Link>
    </li>
  )
}

function BekleyenKartlar() {
  const q = useQuery({ queryKey: ['api', BEKLEYEN_UCU], queryFn: ({ signal }) => bekleyenGetir(signal), retry: false })
  // yükleniyor / uç yok / hata → hepsi "veri yok"; sayı yalnız yanıttan
  const b = q.isSuccess ? bekleyenCoz(q.data) : BEKLEYEN_YOK
  return (
    <ul className="dui-ayar-kartlar" aria-label="Bekleyen işler" aria-busy={q.isPending || undefined}>
      <BekleyenKart anahtar="veri-duzeltme" ad="Veri düzeltme" neyi="Elle düzeltme, benzer ad ve kayıt sekmelerinde bekleyen iş sayısı." deger={b.veriDuzeltme} eylem={{ ad: 'Düzelt', to: ayarYolu('veri', 'duzeltme') }} />
      <BekleyenKart anahtar="kategorisiz" ad="Kategorisiz ürün" neyi="Hiçbir kategoriye atanmamış ürün sayısı." deger={b.kategorisiz} eylem={{ ad: 'Kategori ata', to: ayarYolu('tanim', 'kategori') }} />
      <BekleyenKart anahtar="ilk-giris" ad="İlk giriş yok" neyi="Hesabı açılmış ama hiç giriş yapmamış kullanıcı sayısı." deger={b.ilkGiris} eylem={{ ad: 'Kullanıcılar', to: ayarYolu('erisim', 'kullanicilar') }} />
      <BekleyenKart anahtar="son-yedek" ad="Son yedek" neyi="Son başarılı yedeğin üzerinden geçen süre." deger={b.sonYedek} eylem={{ ad: 'Yedekler', to: ayarYolu('veri', 'yedekler') }} />
      <BekleyenKart anahtar="son-yukleme" ad="Son yükleme" neyi="Son içeri aktarmanın zamanı ve satır sayısı." deger={b.sonYukleme} eylem={{ ad: 'Yüklemeler', to: ayarYolu('veri', 'yuklemeler') }} genis />
    </ul>
  )
}

// ── Grup kartları ─────────────────────────────────────────────────────────────────────────────────────────────────
function GrupKarti({ grup, ikiSutun = false }: { grup: AyarGrubu; ikiSutun?: boolean }) {
  const er = useAyarErisimi()
  const bolumler = grubunBolumleri(grup.anahtar, er)
  // Tur 53 P2: izinli bölümü olmayan grup yönetici-dışı kullanıcıda hiç çizilmez
  if (bolumler.length === 0) return null
  return (
    <section className="dui-ayar-grup" aria-labelledby={`ayar-grup-${grup.anahtar}`} data-testid={`ayar-grup-${grup.anahtar}`}>
      <h2 className="dui-ayar-grup__bas" id={`ayar-grup-${grup.anahtar}`}>
        <Icon name={grup.ikon} size={16} />
        <span className="dui-ayar-grup__ad">{grup.ad}</span>
        <span className="dui-ayar-grup__siklik">{grup.siklik}</span>
      </h2>
      <ul className={ikiSutun ? 'dui-ayar-grup__liste dui-ayar-grup__liste--2' : 'dui-ayar-grup__liste'}>
        {bolumler.map((b) => (
          <li key={b.anahtar}>
            <Link className="dui-ayar-satir" to={bolumYolu(b)} title={b.amac}>
              <span className="dui-ayar-satir__ad">{b.ad}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  )
}

function SonDegisiklikler() {
  const q = useApiGet('/api/settings/denetim', { query: { eylem: SON_DEGISIKLIK_EYLEMLERI.join(','), sayfa: 1, boyut: SON_DEGISIKLIK_SAYISI } })
  const kayitlar = q.isSuccess ? arr(obj(q.data)?.kayitlar).flatMap((r) => (obj(r) ? [obj(r)!] : [])) : null
  let govde: ReactNode
  if (kayitlar === null)
    govde = (
      <p className="dui-ayar-grup__bos" data-testid="son-degisiklik-durum">
        {q.isPending ? 'Yükleniyor…' : 'veri yok'}
      </p>
    )
  else if (kayitlar.length === 0)
    govde = (
      <p className="dui-ayar-grup__bos" data-testid="son-degisiklik-durum">
        Denetim kaydında ayar değişikliği yok.
      </p>
    )
  else
    govde = (
      <ul className="dui-ayar-grup__liste">
        {kayitlar.slice(0, SON_DEGISIKLIK_SAYISI).map((r, i) => {
          const eylem = str(r.action) ?? ''
          return (
            <li key={String(r.id ?? i)} className="dui-ayar-degisiklik">
              <span className="dui-ayar-degisiklik__ne">
                {eylemAdi(eylem)}
                {str(r.target) ? ` · ${str(r.target)}` : ''}
              </span>
              <span className="dui-ayar-degisiklik__kim">
                {str(r.username) ?? 'kim: veri yok'} · <span className="dui-num">{fmtTs(r.zaman) ?? fmtTs(r.ts, 'utc') ?? 'zaman: veri yok'}</span>
              </span>
            </li>
          )
        })}
      </ul>
    )
  return (
    <section className="dui-ayar-grup" aria-labelledby="ayar-son-degisiklik" data-testid="ayar-son-degisiklikler">
      <h2 className="dui-ayar-grup__bas" id="ayar-son-degisiklik">
        <Icon name="clock" size={16} />
        <span className="dui-ayar-grup__ad">Son değişiklikler</span>
        <Link className="dui-link dui-ayar-grup__siklik" to={ayarYolu('sistem', 'denetim')}>
          Denetim kaydı
        </Link>
      </h2>
      {govde}
    </section>
  )
}

const grup = (g: AyarGrubuAnahtari) => AYAR_GRUPLARI.find((x) => x.anahtar === g)!

/** Telefon: grup listesi (390 akışı: liste → grup → bölüm). */
function TelefonGruplari() {
  const er = useAyarErisimi()
  return (
    <ul className="dui-ayar-grup__liste dui-ayar-telefon" aria-label="Ayar grupları">
      {gorunurGruplar(er).map((g) => (
        <li key={g.anahtar}>
          <Link className="dui-ayar-satir" to={ayarYolu(g.anahtar)} title={g.amac}>
            <span className="dui-ayar-satir__ad">
              <Icon name={g.ikon} size={16} /> {g.ad}
            </span>
            <span className="dui-ayar-satir__sayi dui-num">{grubunBolumleri(g.anahtar, er).length}</span>
          </Link>
        </li>
      ))}
    </ul>
  )
}

export function AyarlarAna() {
  const telefon = useMedia(MQ_PHONE)
  const er = useAyarErisimi()
  // Tur 53 P2: devir kullanıcısı (yönetici-dışı) — bekleyen kartlar ve son değişiklikler yönetici-yalnız uçlardan
  // (`/api/ayarlar/bekleyen`, denetim kaydı): istenmez, çizilmez; yalnız izinli grupların bölüm listesi
  if (!er.yonetici)
    return (
      <div className="dui-ayar-ana" data-testid="ayarlar-ana">
        {telefon ? (
          <TelefonGruplari />
        ) : (
          <div className="dui-ayar-ana__sutunlar">
            {gorunurGruplar(er).map((g) => (
              <div key={g.anahtar} className="dui-ayar-ana__sutun">
                <GrupKarti grup={g} />
              </div>
            ))}
          </div>
        )}
      </div>
    )
  return (
    <div className="dui-ayar-ana" data-testid="ayarlar-ana">
      <BekleyenKartlar />
      {telefon ? (
        <>
          <TelefonGruplari />
          <SonDegisiklikler />
        </>
      ) : (
        <>
          {/* Tur 63-D: üç grup sütunu (doğal boyları yakın) + son değişiklikler tam genişlik şerit. Dördüncü sütun olarak
              son değişiklik listesi kayıt sayısı kadar kısa kalıp sütunun altında boşluk bırakıyordu (ekran kuralı).
              Tur 94-E: Tanımlar (6) iki iç sütunda → sütun boyları 6/6/8 satır dengede; Erişim ve Kurallar altı boş kalmaz */}
          <div className="dui-ayar-ana__sutunlar dui-ayar-ana__sutunlar--3">
            <div className="dui-ayar-ana__sutun">
              <GrupKarti grup={grup('veri')} />
              <GrupKarti grup={grup('erisim')} />
            </div>
            <div className="dui-ayar-ana__sutun">
              <GrupKarti grup={grup('tanim')} ikiSutun />
              <GrupKarti grup={grup('sistem')} />
            </div>
            <div className="dui-ayar-ana__sutun">
              <GrupKarti grup={grup('kurallar')} />
            </div>
          </div>
          <div className="dui-ayar-ana__serit">
            <SonDegisiklikler />
          </div>
        </>
      )}
    </div>
  )
}

/**
 * Telefon `/ayarlar/:grup`: seçili grubun bölümleri başta (grup adı başlıkta), ardından öbür grupların bölümleri —
 * Tur 94-E: üç bölümlük grup ekranın altını boş bırakıyordu; boşluk daha çok öğeyle dolar. Her bölüm tek satır.
 */
export function AyarGrupListesi({ grup: g }: { grup: AyarGrubu }) {
  const er = useAyarErisimi()
  const gruplar = [g, ...gorunurGruplar(er).filter((x) => x.anahtar !== g.anahtar)]
  return (
    <div className="dui-ayar-telefon-gruplar">
      {gruplar.map((x) => {
        const bolumler = grubunBolumleri(x.anahtar, er)
        if (bolumler.length === 0) return null
        const secili = x.anahtar === g.anahtar
        return (
          <section key={x.anahtar} aria-labelledby={`ayar-tel-grup-${x.anahtar}`}>
            <h2 className="dui-ayar-grup__bas dui-ayar-telefon__bas" id={`ayar-tel-grup-${x.anahtar}`}>
              <Icon name={x.ikon} size={16} />
              <span className="dui-ayar-grup__ad">{x.ad}</span>
            </h2>
            <ul
              className="dui-ayar-grup__liste dui-ayar-telefon"
              aria-label={`${x.ad} bölümleri`}
              data-testid={secili ? `ayar-grup-liste-${x.anahtar}` : undefined}
            >
              {bolumler.map((b) => (
                <li key={b.anahtar}>
                  <Link className="dui-ayar-satir" to={bolumYolu(b)} title={b.amac}>
                    <span className="dui-ayar-satir__ad">
                      <Icon name={b.ikon} size={16} /> {b.ad}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )
      })}
    </div>
  )
}
