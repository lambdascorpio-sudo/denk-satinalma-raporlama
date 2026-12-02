/**
 * Ayarlar · Kullanıcılar (mesaj2 ayarlar-1440 + Tur 32-B mesaj22 m22-kullanicilar): liste + sağ panel (PROFİL, geçici
 * şifre, durum, sil). Ayrı rol ve firma seçicileri kalktı: kullanıcıya TEK yetki profili (rol profilden türer, Yönetici ⇔
 * yönetici). Kapsam/ekranlar profilde düzenlenir (Ayarlar › Yetki profilleri). Eski kullanıcıya özel firma/kural kümesi
 * "Özel kapsam"tır (kesik çerçeve) ve tek tıkla adlandırılıp profile çevrilir.
 * Sunucu: PUT /api/auth/users/{uid}/profil · POST /api/auth/users/{uid}/ozel-kapsam/profil-yap (docs/YETKI-API.md).
 * Son yönetici korumasının asıl kapısı sunucudadır (409); arayüz seçicide diğer profilleri kapatıp nedenini yazar.
 *
 * Tur 53 P2 (Mesaj 38 m38-erisim): Kullanıcı ekle = rol kartı tek tık + satınalmacı adı önerisi (ada benzerlikten,
 * SEÇİLMEDEN bağlanmaz) · kişi detayı: rol "yalnız kendi" ve ERP adı bağlı değilse uyarı "ERP adı bağlı değil · sipariş
 * göremez" · Özel kapsam çipi (S3=A: tam rol editörü) · Gözüyle bak (Tur 60-B kişi önizlemesi, POST /api/auth/kullanici-onizle) ·
 * "İlk giriş yok" (GET /api/ayarlar/bekleyen `ilk_giris_yok`) satırında eylem = geçici şifre (mevcut akış).
 */
import { useLayoutEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { TelefonAraci } from '../../ui/PageFrame'
import { ApiError } from '../../api/client'
import { useApiGet, useApiGetWithBasis } from '../../api/query'
import { useCurrentUser } from '../../auth/MeContext'
import { kisiOnizlemesiniBaslat } from '../../auth/session'
import { ONIZLEME_KENDI_MESAJI } from '../../auth/yetki'
import { errorText } from '../../components/ErrorBox'
import { Button, Card, Checkbox, ChoiceGrid, Dialog, DialogPoint, EmptyState, EntityLink, Field, LinkButton, MQ_PHONE, NoticeCard, Num, Select, StatusBadge, TextInput, KOPYALANAMADI, fmtInt, metniKopyala, useMedia, type Column } from '../../ui'
import { KapsamCipleri, KapsamHucresi, SATINALMACI_ADI, profilKapsamOzeti, parseKatalog, parseProfiller, tesisParcasi, type Profil } from './YetkiProfilleri'
import { QueryBlock, ResultNote } from '../yonetim/durum'
import { FiltreliDataTable } from '../satinalma/tabloFiltreBag'
import { SatinalmaciAdlariAlani, benzerMi, parseAdListesi } from './SatinalmaciAdlari'
import { arr, bool, fmtTs, num, obj, str, useSend } from '../yonetim/istek'
import { BEKLEYEN_UCU, bekleyenGetir } from './AyarlarAna'
import { ayarYolu } from './yonlendirme'

/** Mesaj 38 m38-erisim §7 (yalan riski): "yalnız kendi" rol + bağlı ERP adı yok → kişi sipariş göremez. */
export const ERP_AD_UYARISI = 'ERP adı bağlı değil · sipariş göremez'
/** Tur 60-B: kişi önizlemesi kendi hesabında anlamsız (sunucu da 400) */
const ONIZLEME_KENDI_HESAP = 'Kendi hesabınız: zaten kendi gözünüzle bakıyorsunuz'

/**
 * "İlk giriş yok" kişileri — `/api/ayarlar/bekleyen` `ilk_giris_yok.kullanicilar` (ana sayfa kartıyla aynı sorgu ve
 * önbellek). Uç yok / hata / alan yoksa null: hiçbir satıra "girmedi" yazılmaz (bilinmeyen ≠ girmedi).
 */
function useIlkGirisYok(): ReadonlySet<number> | null {
  const q = useQuery({ queryKey: ['api', BEKLEYEN_UCU], queryFn: ({ signal }) => bekleyenGetir(signal), retry: false })
  return useMemo(() => {
    if (!q.isSuccess) return null
    const ig = obj(obj(q.data)?.ilk_giris_yok)
    if (!ig || !Array.isArray(ig.kullanicilar)) return null
    return new Set(arr(ig.kullanicilar).flatMap((x) => (num(obj(x)?.id) === null ? [] : [num(obj(x)?.id)!])))
  }, [q.isSuccess, q.data])
}

export interface Kullanici {
  id: number
  username: string
  /** Görünen ad (users.display_name); boşsa ekranlarda kullanıcı adı görünür */
  gorunenAd: string | null
  role: 'admin' | 'viewer'
  active: boolean
  createdAt: string | null
  tum: boolean
  firmalar: number[]
  /** Tur 77: etkin tesis kapsamı; alan yoksa (eski sunucu) kısıt yok */
  tumTesisler: boolean
  tesisSayisi: number | null
  tesisAtanmamis: boolean
  /** Tur 32-B: kullanıcının TEK profili (sunucu her satıra koyar); eski yanıtta null */
  profil?: { id: number; ad: string; tur: string | null; yonetici: boolean } | null
  /** Tur 46-A (Mesaj 34): bağlı döküm satınalmacı adları; boş = tanımsız */
  satinalmaciAdlari: string[]
  /** Tur 46-A: profilin kişi bazlı veri izni (`ekip.kisi`); eski yanıtta null */
  kisiIzni: boolean | null
}
export interface Firma {
  id: number
  code: string | null
  name: string | null
}

export function parseUsers(raw: unknown): Kullanici[] {
  return arr(raw).flatMap((r) => {
    const o = obj(r)
    const id = num(o?.id)
    const username = str(o?.username)
    if (!o || id === null || !username) return []
    return [
      {
        id,
        username,
        gorunenAd: str(o.display_name),
        role: o.role === 'admin' ? 'admin' : 'viewer',
        active: o.is_active === 1 || o.is_active === true,
        createdAt: str(o.created_at),
        tum: bool(o.all_companies) === true,
        firmalar: arr(o.firmalar).flatMap((f) => (typeof f === 'number' ? [f] : [])),
        tumTesisler: o.tum_tesisler !== false,
        tesisSayisi: num(o.tesis_sayisi),
        tesisAtanmamis: bool(o.tesis_atanmamis) === true,
        profil: profilOku(o.profil),
        satinalmaciAdlari: arr(o.satinalmaci_adlari).flatMap((a) => (typeof a === 'string' && a ? [a] : [])),
        kisiIzni: typeof o.kisi_izni === 'boolean' ? o.kisi_izni : null,
      } satisfies Kullanici,
    ]
  })
}

function profilOku(x: unknown): Kullanici['profil'] | null {
  const p = obj(x)
  const pid = num(p?.id)
  return p && pid !== null ? { id: pid, ad: str(p.ad) ?? '', tur: str(p.tur), yonetici: bool(p.yonetici) === true } : null
}

export function parseFirms(raw: unknown): Firma[] {
  return arr(raw).flatMap((r) => {
    const o = obj(r)
    const id = num(o?.id)
    return o && id !== null ? [{ id, code: str(o.code), name: str(o.name) }] : []
  })
}

const firmName = (f: Firma) => f.name ?? f.code ?? `#${f.id}`
const ROLE: Record<Kullanici['role'], string> = { admin: 'yönetici', viewer: 'izleyici' }

/** Okunaklı geçici şifre: karışmayan harf/rakam, 3 × 4 (ör. "K7m4-pQ2x-9Lrw"). Tarayıcının kripto üreteciyle. */
export function geciciSifre(): string {
  const abc = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
  const b = new Uint32Array(12)
  crypto.getRandomValues(b)
  const c = [...b].map((x) => abc[x % abc.length]).join('')
  return `${c.slice(0, 4)}-${c.slice(4, 8)}-${c.slice(8, 12)}`
}

const yoneticiMi = (u: Kullanici) => (u.profil ? u.profil.yonetici : u.role === 'admin')

export function KullanicilarBolumu() {
  const me = useCurrentUser()
  const usersQ = useApiGet('/api/auth/users')
  const firmsQ = useApiGetWithBasis('/api/analytics/companies')
  const profQ = useApiGet('/api/auth/profiller')
  const katQ = useApiGet('/api/auth/ekranlar')
  const users = useMemo(() => parseUsers(usersQ.data), [usersQ.data])
  const firms = useMemo(() => parseFirms(firmsQ.data?.data), [firmsQ.data])
  const profiller = useMemo(() => parseProfiller(profQ.data), [profQ.data])
  const tipAlani = parseKatalog(katQ.data)?.tipAlani ?? 'evrak_tipi'
  const [sel, setSel] = useState<number | 'yeni' | null>(null)
  const [profilYap, setProfilYap] = useState<Kullanici | null>(null)
  // Tur 88-A: telefonda ayrıntı listenin altında açılır; "Kullanıcı seçin" yer tutucusu ilk ekranda boş kart olurdu
  const telefon = useMedia(MQ_PHONE)
  // "İlk giriş yok" satır eylemi: paneli geçici şifre onayı açık başlatır (mevcut akış)
  const [sifreIste, setSifreIste] = useState<number | null>(null)
  const ilkGirisYok = useIlkGirisYok()
  const selected = typeof sel === 'number' ? (users.find((u) => u.id === sel) ?? null) : null

  const nAdmin = users.filter(yoneticiMi).length
  const nPasif = users.filter((u) => !u.active).length
  const profilOf = (u: Kullanici) => (u.profil ? (profiller.find((p) => p.id === u.profil?.id) ?? null) : null)
  const profilAdi = (u: Kullanici) => (u.profil?.tur === 'ozel' ? 'Özel kapsam' : (u.profil?.ad ?? ROLE[u.role]))
  const adUyarisi = (u: Kullanici) => profilOf(u)?.siparisKapsami === 'kendi' && u.satinalmaciAdlari.length === 0
  /** Tur 76: Kapsam hücresinin tek satır özeti ("Tüm firmalar · Tüm tipler · 15 ekran"); ayrıntı sağ panelde. */
  const kapsamOzeti = (u: Kullanici) => {
    const p = profilOf(u)
    return p ? profilKapsamOzeti(p, firms, tipAlani, p.ekranSayisi) : firmaOzetiMetni(u, firms)
  }
  const panelAcik = sel === 'yeni' || selected !== null
  const kokRef = useRef<HTMLDivElement>(null)
  useYanPanelYuksekligi(kokRef, panelAcik)
  const kullaniciSutunlari: Column<Kullanici>[] = [
    {
      key: 'kullanici',
      header: 'Kullanıcı',
      text: (u) => (u.gorunenAd ? `${u.username} · ${u.gorunenAd}` : u.username),
      cell: (u) => (
        <>
          <EntityLink onOpen={() => setSel(u.id)}>{u.username}</EntityLink>
          {u.gorunenAd && <span className="dui-card__sub"> · {u.gorunenAd}</span>}
        </>
      ),
    },
    {
      key: 'profil',
      header: 'Profil',
      info: (
        <span className="dui-stack" data-testid="tek-profil-neden">
          <span>Kullanıcının ne gördüğü tek yerden okunur.</span>
          <span>İki profil birleşince kapsamın genişleyip daraldığı belirsizleşir.</span>
        </span>
      ),
      // Tur 76: tür + metin → Tur 73 genişlik ölçümüne girer (hücre tek satır, `dui-ekip-eylem--tek`)
      tur: 'metin',
      width: 'minmax(140px, 1fr)',
      text: profilAdi,
      cell: (u) => <span data-testid="profil-hucre">{profilHucresi(u)}</span>,
    },
    {
      key: 'kapsam',
      header: 'Kapsam', info: 'Kapsam ve ekranlar',
      // Tur 76 (karar: "Kapsam satır dışına taşıyor"): çip grubu sarıp 36 px satırdan taşıyordu → tek satır düz özet,
      // sığmazsa "…" + title; tür + metin verildi → Tur 73 genişlik ölçümüne girer
      tur: 'metin',
      width: 'minmax(200px, 1.4fr)',
      text: kapsamOzeti,
      cell: (u) =>
        !profilOf(u) && !yoneticiMi(u) && !u.tum && u.firmalar.length === 0 ? (
          <StatusBadge kind="uyari">hiçbir firma</StatusBadge>
        ) : (
          <KapsamHucresi metin={kapsamOzeti(u)} />
        ),
    },
    {
      key: 'satinalmaci',
      header: 'Satınalmacı adı',
      text: (u) => (u.satinalmaciAdlari.length ? u.satinalmaciAdlari.join(', ') : 'tanımsız'),
      cell: (u) => <span data-testid="satinalmaci-hucre">{satinalmaciHucresi(u)}</span>,
    },
    {
      key: 'kisi',
      header: 'Kişi verisi',
      info: <span>Profil satınalmacı adlarını görme izni veriyor mu. İzin yoksa Satınalmacı süzgeci ve başka kişilerin verisi görünmez; kullanıcı “Benim verilerim” ile yalnız kendi adıyla süzebilir.</span>,
      text: (u) => (u.kisiIzni === null ? '—' : u.kisiIzni ? 'var' : 'yok'),
      cell: (u) => (u.kisiIzni === null ? '—' : u.kisiIzni ? 'var' : <span className="dui-card__sub">yok</span>),
    },
    {
      key: 'durum',
      header: 'Durum',
      tur: 'metin',
      width: 'minmax(120px, 1fr)',
      text: (u) => (u.active ? (ilkGirisYok?.has(u.id) ? 'aktif · ilk giriş yok' : 'aktif') : 'pasif'),
      cell: (u) =>
        !u.active ? (
          <StatusBadge kind="bos">pasif</StatusBadge>
        ) : ilkGirisYok?.has(u.id) ? (
          <span className="dui-ekip-eylem dui-ekip-eylem--tek" onClick={(e) => e.stopPropagation()} data-testid="ilk-giris-yok">
            <StatusBadge kind="uyari">ilk giriş yok</StatusBadge>
            {u.id !== me.id && (
              <LinkButton
                onClick={() => {
                  setSel(u.id)
                  setSifreIste(u.id)
                }}
              >
                Geçici şifre ver
              </LinkButton>
            )}
          </span>
        ) : (
          <StatusBadge kind="normal">aktif</StatusBadge>
        ),
    },
    {
      key: 'olusturuldu',
      header: 'Oluşturuldu',
      sortValue: (u) => u.createdAt,
      cell: (u) => <Num>{fmtTs(u.createdAt, 'utc') ?? '—'}</Num>,
    },
  ]
  function profilHucresi(u: Kullanici) {
    return u.profil?.tur === 'ozel' ? (
      <span className="dui-ekip-eylem dui-ekip-eylem--tek" onClick={(e) => e.stopPropagation()}>
        <span className="dui-chip dui-yetki-ozel">Özel kapsam</span>
        <LinkButton onClick={() => setProfilYap(u)}>Profil olarak kaydet</LinkButton>
      </span>
    ) : u.profil ? (
      yoneticiMi(u) ? <strong>{u.profil.ad}</strong> : u.profil.ad
    ) : (
      ROLE[u.role]
    )
  }
  function satinalmaciHucresi(u: Kullanici) {
    return u.satinalmaciAdlari.length ? (
      <span className="dui-num" title={u.satinalmaciAdlari.join(', ')}>
        {u.satinalmaciAdlari[0]}
        {u.satinalmaciAdlari.length > 1 && <span className="dui-card__sub">{` +${fmtInt(u.satinalmaciAdlari.length - 1)}`}</span>}
      </span>
    ) : adUyarisi(u) ? (
      <StatusBadge kind="uyari">{ERP_AD_UYARISI}</StatusBadge>
    ) : (
      <StatusBadge kind="uyari">tanımsız</StatusBadge>
    )
  }

  return (
    <>
    {/* Tur 76 (karar: "sağdaki panel ekranı aşıyor"): panel açıkken ızgara ekranın kalan boyuna oturur, panel o boyda
        kalır ve kendi içinde kayar (Tur 75 `dui-gridrail--sigdir` kalıbı; geniş ekranda) — sayfa ekranı aşmaz */}
    <div ref={kokRef} className={panelAcik ? 'dui-main-side dui-gridrail--sigdir' : 'dui-main-side'} data-testid="kullanici-izgara">
      <div className="dui-stack">
        {/* Mesaj 38: başlık çerçevede (AyarFrame); burada sayılar + tek eylem */}
        <TelefonAraci className="dui-toolbar">
          {usersQ.data !== undefined && (
            <span className="dui-card__sub dui-num" data-testid="kullanici-ozet">
              {`${fmtInt(nAdmin)} yönetici · ${fmtInt(users.length - nAdmin)} diğer${nPasif ? ` · ${fmtInt(nPasif)} pasif` : ''}${ilkGirisYok?.size ? ` · ${fmtInt(ilkGirisYok.size)} ilk giriş yok` : ''}`}
            </span>
          )}
          <span className="dui-toolbar__end">
            <Button variant="primary" icon="user" onClick={() => setSel('yeni')}>
              Kullanıcı ekle
            </Button>
          </span>
        </TelefonAraci>
        <QueryBlock query={usersQ} what="Kullanıcılar">
          {() =>
            users.length === 0 ? (
              <EmptyState kind="veri-yok" title="Kullanıcı yok">
                Sunucu boş liste döndürdü.
              </EmptyState>
            ) : (
              <FiltreliDataTable
                tablo="kullanicilar"
                label="Kullanıcılar"
                rows={users}
                rowKey={(u) => String(u.id)}
                onOpen={(u) => setSel(u.id)}
                openLabel="Kullanıcıyı aç"
                seciliSatir={typeof sel === 'number' ? String(sel) : null}
                fit
                sayfaBoyu={20}
                columns={kullaniciSutunlari}
              />
            )
          }
        </QueryBlock>
      </div>
      {sel === 'yeni' ? (
        <YeniKullanici onDone={(id) => setSel(id)} onCancel={() => setSel(null)} existing={users} profiller={profiller} />
      ) : selected ? (
        <KullaniciPaneli
          key={`${selected.id}-${sifreIste === selected.id ? 's' : ''}`}
          u={selected}
          users={users}
          profiller={profiller}
          ilkGirisYok={ilkGirisYok === null ? null : ilkGirisYok.has(selected.id)}
          sifreIste={sifreIste === selected.id}
          onClose={() => {
            setSel(null)
            setSifreIste(null)
          }}
          onDeleted={() => setSel(null)}
          onProfilYap={() => setProfilYap(selected)}
        />
      ) : telefon ? null : (
        <Card title="Kullanıcı seçin" gap="tight">
          <span className="dui-card__sub">Profil, geçici şifre ve hesap durumu satıra tıklayınca burada açılır.</span>
        </Card>
      )}
    </div>
    {profilYap && <ProfilOlarakKaydet u={profilYap} p={profilOf(profilYap)} firms={firms} tipAlani={tipAlani} onClose={() => setProfilYap(null)} />}
    </>
  )
}

/** Özel kapsam → adlı profil (m22-kullanicilar B): kapsam ve ekranlar aynı kalır; kullanıcı yeni profile geçer. */
function ProfilOlarakKaydet({ u, p, firms, tipAlani, onClose }: { u: Kullanici; p: Profil | null; firms: Firma[]; tipAlani: string; onClose: () => void }) {
  const send = useSend()
  const [ad, setAd] = useState('')
  const [busy, setBusy] = useState(false)
  const [hata, setHata] = useState<string | null>(null)
  async function kaydet() {
    if (!ad.trim()) return setHata('Profil adı gerekli')
    setBusy(true)
    setHata(null)
    try {
      await send('POST', '/api/auth/users/{uid}/ozel-kapsam/profil-yap', { path: { uid: u.id }, body: { ad: ad.trim() } }, ['/api/auth/users', '/api/auth/profiller'])
      onClose()
    } catch (e) {
      setHata(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Dialog
      open
      icon="layers"
      title="Profil olarak kaydet"
      onClose={onClose}
      actions={
        <>
          <Button onClick={onClose}>Vazgeç</Button>
          <Button variant="primary" disabled={busy || !ad.trim()} onClick={() => void kaydet()}>
            Kaydet
          </Button>
        </>
      }
    >
      <Field label="Profil adı" error={hata ?? undefined}>
        <TextInput data-autofocus value={ad} maxLength={80} onChange={(e) => setAd(e.target.value)} autoComplete="off" />
      </Field>
      {p && (
        <span className="dui-ekip-eylem">
          <KapsamCipleri p={p} firms={firms} tipAlani={tipAlani} />
          <span className="dui-num dui-card__sub">{`${fmtInt(p.ekranSayisi)} ekran`}</span>
        </span>
      )}
      <DialogPoint icon="user">{u.username} bu profile geçer.</DialogPoint>
    </Dialog>
  )
}

/** Profilsiz kullanıcının firma kapsamı, tek satır: "Tüm firmalar" · "hiçbir firma" · "2 firma · A, B". */
function firmaOzetiMetni(u: Kullanici, firms: Firma[]): string {
  if (u.role === 'admin') return 'Tüm firmalar'
  const tesis = tesisParcasi(u)
  const ekle = (metin: string) => (tesis ? `${metin} · ${tesis}` : metin)
  if (u.tum) return ekle('Tüm firmalar')
  if (u.firmalar.length === 0) return ekle('hiçbir firma')
  const names = u.firmalar.map((id) => firms.find((f) => f.id === id)).map((f, i) => (f ? firmName(f) : `#${u.firmalar[i]}`))
  return ekle(`${names.length} firma · ${names.join(', ')}`)
}

/**
 * Tur 76: yan panelli ızgaranın ekrana oturan boyu — sayfa EN ÜSTTEYKEN sayfanın dibi (ızgaranın altındaki kabuk payı
 * dahil) ekranın dibine gelir (`--dui-yan-h`, `forms.css` `.dui-main-side.dui-gridrail--sigdir`). Üstteki içerik ekranı
 * neredeyse dolduruyorsa en az 320 px. Pencere/gövde boyu değişince yeniden ölçülür (SheetGrid Tur 75 ölçümünün eşi).
 */
function useYanPanelYuksekligi(ref: RefObject<HTMLDivElement | null>, etkin: boolean) {
  useLayoutEffect(() => {
    const el = ref.current
    if (!el || !etkin) return
    let son = ''
    const yaz = () => {
      const r = el.getBoundingClientRect()
      // ızgaranın altında kalan sayfa payı: kendi alt kenar boşluğu + atalarının alt iç boşluğu/kenarlığı/kenar boşluğu
      // (scrollHeight kullanılamaz: belge en az pencere boyundadır, kısa içerikte payı şişirir)
      let alt = 0
      for (let e: HTMLElement | null = el; e && e !== document.documentElement; e = e.parentElement) {
        const cs = getComputedStyle(e)
        alt += parseFloat(cs.marginBottom) || 0
        if (e !== el) alt += (parseFloat(cs.paddingBottom) || 0) + (parseFloat(cs.borderBottomWidth) || 0)
      }
      const v = `${Math.round(Math.max(320, window.innerHeight - (r.top + window.scrollY) - alt))}px`
      if (v === son) return
      son = v
      el.style.setProperty('--dui-yan-h', v)
    }
    yaz()
    window.addEventListener('resize', yaz)
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(yaz)
    ro?.observe(document.body)
    return () => {
      window.removeEventListener('resize', yaz)
      ro?.disconnect()
    }
  }, [ref, etkin])
}

/** Profil seçeneği etiketi: "Denk Ambalaj satınalma · 7 ekran" (özel kapsam kesik çerçeveli adla). */
const profilEtiketi = (p: Profil) => `${p.tur === 'ozel' ? 'Özel kapsam' : p.ad} · ${fmtInt(p.ekranSayisi)} ekran`

function KullaniciPaneli({
  u,
  users,
  profiller,
  ilkGirisYok,
  sifreIste = false,
  onClose,
  onDeleted,
  onProfilYap,
}: {
  u: Kullanici
  users: Kullanici[]
  profiller: Profil[]
  /** true: hesabı açık ama hiç girmedi · false: girdi · null: bilinmiyor (uç yok/hata) */
  ilkGirisYok: boolean | null
  /** "İlk giriş yok" eyleminden açıldı: geçici şifre onayı açık başlar */
  sifreIste?: boolean
  onClose: () => void
  onDeleted: () => void
  onProfilYap: () => void
}) {
  const me = useCurrentUser()
  const send = useSend()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const self = me.id === u.id
  const [busy, setBusy] = useState<string | null>(null)
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  const [sifre, setSifre] = useState<string | null>(null)
  const [silOnay, setSilOnay] = useState(false)
  const [sifreOnay, setSifreOnay] = useState(sifreIste && !self)
  const rol = u.profil ? (profiller.find((p) => p.id === u.profil?.id) ?? null) : null
  const kendi = rol?.siparisKapsami === 'kendi'

  /** Gözüyle bak (kişi detayından, Tur 60-B): KİŞİNİN gözü — rolü + firma kapsamı + "yalnız kendi" siparişleri onun ERP
   *  adlarıyla + ad gizleme; salt okunur. Kendi hesabınızda kapalı. */
  async function gozuyleBak() {
    if (self) return
    setBusy('onizle')
    setNote(null)
    try {
      await kisiOnizlemesiniBaslat(qc, u.id)
      navigate({ pathname: '/' })
    } catch (e) {
      setNote({ ok: false, text: e instanceof ApiError && e.status === 409 ? ONIZLEME_KENDI_MESAJI : errorText(e) })
      setBusy(null)
    }
  }
  const [gorunen, setGorunen] = useState(u.gorunenAd ?? '')
  const gorunenDegisti = gorunen.trim() !== (u.gorunenAd ?? '')

  async function run(what: string, fn: () => Promise<unknown>, okText: string) {
    setBusy(what)
    setNote(null)
    try {
      await fn()
      setNote({ ok: true, text: okText })
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
    } finally {
      setBusy(null)
    }
  }

  const refresh = ['/api/auth/users' as const]
  const put = (body: unknown) => send('PUT', '/api/auth/users/{uid}', { path: { uid: u.id }, body }, refresh)

  // Son yönetici (m22-kullanicilar C): Yönetici profilinde tek AKTİF kullanıcı kaldıysa profili değiştirilemez — diğer
  // seçenekler kapalı, neden tek satır. Kendi hesabınızı Yönetici'den çıkaramazsınız (sunucu 400). Asıl kapı sunucuda (409).
  const yonetici = yoneticiMi(u)
  const aktifYonetici = users.filter((x) => yoneticiMi(x) && x.active).length
  const sonYonetici = yonetici && u.active && aktifYonetici <= 1
  const kilitNedeni = sonYonetici ? 'Son yönetici. En az bir kullanıcı Yönetici kalmalı.' : yonetici && self ? 'Kendi hesabınızı Yönetici’den çıkaramazsınız.' : null
  // Başkasının özel kapsamı atanamaz (sunucu 400); kullanıcının kendi özel kapsamı listede kalır
  const secenekler = profiller.filter((p) => p.tur !== 'ozel' || p.id === u.profil?.id)

  function sifreVer() {
    if (self) return // kendi hesabına geçici şifre yok (sunucu da 400)
    const s = geciciSifre()
    void run(
      'sifre',
      async () => {
        await put({ password: s })
        setSifre(s)
      },
      'Geçici şifre verildi — açık oturumları kapandı',
    )
  }

  return (
    <Card
      title={
        <>
          {u.username} {!u.active && <StatusBadge kind="bos">pasif</StatusBadge>}
        </>
      }
      right={<Button variant="ghost" icon="x" label="Paneli kapat" onClick={onClose} />}
      labelledBy={`kullanici-${u.id}`}
    >
      <dl className="dui-kv">
        <dt>Oluşturuldu</dt>
        <dd className="dui-num">{fmtTs(u.createdAt, 'utc') ?? '—'}</dd>
        <dt>Son giriş</dt>
        <dd>
          {ilkGirisYok === true ? (
            <span className="dui-ekip-eylem" data-testid="panel-ilk-giris-yok">
              <StatusBadge kind="uyari">hiç girmedi</StatusBadge>
              {!self && <LinkButton onClick={() => setSifreOnay(true)}>Geçici şifre ver</LinkButton>}
            </span>
          ) : (
            <StatusBadge kind="veri-yok">sunucu vermiyor</StatusBadge>
          )}
        </dd>
      </dl>
      <span className="dui-ekip-eylem">
        <Button icon="eye" disabled={busy !== null || self} onClick={() => void gozuyleBak()} data-testid="kisi-gozuyle">
          Gözüyle bak
        </Button>
        {self && (
          <span className="dui-card__sub" data-testid="kisi-gozuyle-neden">
            {ONIZLEME_KENDI_HESAP}
          </span>
        )}
      </span>
      {kendi && u.satinalmaciAdlari.length === 0 && (
        <span data-testid="erp-ad-uyari">
          <StatusBadge kind="uyari">{ERP_AD_UYARISI}</StatusBadge>
        </span>
      )}

      <div className="dui-stack">
        <form
          className="dui-form"
          onSubmit={(e) => {
            e.preventDefault()
            if (!gorunenDegisti) return
            const yeni = gorunen.trim()
            void run('gorunen', () => put({ display_name: yeni }), yeni ? `Görünen ad: ${yeni}` : 'Görünen ad kaldırıldı — kullanıcı adı görünür')
          }}
        >
          <Field label="Görünen ad" hint="Rapor paylaşımında ve gelen raporlarda bu ad görünür; boşsa kullanıcı adı.">
            <TextInput value={gorunen} maxLength={80} onChange={(e) => setGorunen(e.target.value)} autoComplete="off" data-testid="gorunen-ad" />
          </Field>
          <span className="dui-toolbar">
            <Button type="submit" disabled={busy !== null || !gorunenDegisti}>
              {busy === 'gorunen' ? 'Kaydediliyor…' : 'Görünen adı kaydet'}
            </Button>
          </span>
        </form>
        <Field label="Profil">
          <Select
            aria-label="Profil"
            data-testid="profil-secici"
            value={u.profil ? String(u.profil.id) : ''}
            disabled={busy !== null || secenekler.length === 0}
            options={[
              ...(u.profil ? [] : [{ value: '', label: '—' }]),
              ...secenekler.map((p) => ({ value: String(p.id), label: profilEtiketi(p), disabled: kilitNedeni !== null && p.id !== u.profil?.id })),
            ]}
            onChange={(e) => {
              const pid = Number(e.target.value)
              if (!Number.isFinite(pid) || pid === u.profil?.id) return
              const ad = profiller.find((p) => p.id === pid)?.ad ?? ''
              void run('profil', () => send('PUT', '/api/auth/users/{uid}/profil', { path: { uid: u.id }, body: { profile_id: pid } }, [...refresh, '/api/auth/profiller']), `Profil: ${ad}`)
            }}
          />
        </Field>
        {kilitNedeni && (
          <span className="dui-card__sub" data-testid="son-yonetici">
            {kilitNedeni}
          </span>
        )}
        {u.profil?.tur === 'ozel' && (
          <span className="dui-ekip-eylem">
            <span className="dui-chip dui-yetki-ozel">Özel kapsam</span>
            {/* S3=A: kişiye özel fark listesi yok; özel kapsam tam rol editöründe düzenlenir */}
            <LinkButton onClick={() => u.profil && navigate(ayarYolu('erisim', 'roller', { rol: u.profil.id }))}>Kapsamı düzenle</LinkButton>
            <LinkButton onClick={onProfilYap}>Profil olarak kaydet</LinkButton>
          </span>
        )}
        <SatinalmaciAdlariAlani
          uid={u.id}
          kisiAdlari={[u.username, ...(u.gorunenAd ? [u.gorunenAd] : [])]}
          mevcut={u.satinalmaciAdlari}
          kisiIzni={u.kisiIzni}
          busy={busy !== null}
          onSave={(adlar) =>
            void run(
              'satinalmaci',
              () => send('PUT', '/api/auth/users/{uid}', { path: { uid: u.id }, body: { satinalmaci_adlari: adlar } }, [...refresh, '/api/users/satinalmaci-adlari']),
              adlar.length ? `Satınalmacı adları: ${adlar.join(', ')}` : 'Satınalmacı adı kaldırıldı — tanımsız',
            )
          }
        />
      </div>

      {sifre && (
        <NoticeCard kind="bilgi" title="Geçici şifre oluşturuldu">
          <span className="dui-stack">
            <TextInput readOnly value={sifre} aria-label="Geçici şifre" className="dui-num" onFocus={(e) => e.target.select()} />
            <span>Bu şifre yalnız şimdi görünür; ilk girişte değiştirilmesi zorunlu. Kişiye e-posta dışında bir kanaldan iletin.</span>
            <span>
              <Button icon="layers" onClick={() => void metniKopyala(sifre).then((ok) => { if (!ok) setNote({ ok: false, text: KOPYALANAMADI }) })}>
                Kopyala
              </Button>
            </span>
          </span>
        </NoticeCard>
      )}
      {note && <ResultNote ok={note.ok}>{note.text}</ResultNote>}

      <div className="dui-toolbar">
        {/* Kendi hesabına geçici şifre YOK (sunucu da 400 döner): bütün oturumları düşer, yeni şifre görünmeden dışarı atılırsınız. */}
        {self ? (
          <span className="dui-card__sub">Kendi şifrenizi kendi hesabınızdan değiştirirsiniz; buradan geçici şifre verilmez.</span>
        ) : (
          <Button icon="lock" disabled={busy !== null} onClick={() => setSifreOnay(true)}>
            Yeni geçici şifre
          </Button>
        )}
        <Button
          disabled={self || busy !== null}
          title={self ? 'Kendi hesabınızı pasifleştiremezsiniz' : undefined}
          onClick={() => void run('durum', () => put({ is_active: u.active ? 0 : 1 }), u.active ? 'Hesap pasifleştirildi' : 'Hesap etkinleştirildi')}
        >
          {u.active ? 'Hesabı pasifleştir' : 'Hesabı etkinleştir'}
        </Button>
        <span className="dui-toolbar__end">
          <Button icon="circle-x" disabled={self || busy !== null} title={self ? 'Kendi hesabınızı silemezsiniz' : undefined} onClick={() => setSilOnay(true)}>
            Sil
          </Button>
        </span>
      </div>

      <Dialog
        open={sifreOnay && !self}
        icon="lock"
        title={`${u.username} için yeni geçici şifre verilsin mi?`}
        sub={`${u.profil?.ad ?? ROLE[u.role]} · ${u.active ? 'aktif' : 'pasif'}`}
        onClose={() => setSifreOnay(false)}
        footerNote="Odak “Vazgeç”te başlar"
        actions={
          <>
            <Button data-autofocus onClick={() => setSifreOnay(false)}>
              Vazgeç
            </Button>
            <Button
              variant="primary"
              disabled={busy !== null}
              onClick={() => {
                setSifreOnay(false)
                sifreVer()
              }}
            >
              Geçici şifre ver
            </Button>
          </>
        }
      >
        <DialogPoint icon="circle-x" tone="uyari">
          <strong>Eski şifre kalıcı olarak geçersiz olur</strong>; kişinin açık oturumları kapanır. Geri alınamaz.
        </DialogPoint>
        <DialogPoint icon="lock">Yeni şifre yalnız bir kez gösterilir; kişi ilk girişte kendi şifresini belirlemek zorundadır.</DialogPoint>
      </Dialog>

      <Dialog
        open={silOnay}
        icon="circle-x"
        title={`${u.username} silinsin mi?`}
        sub={`${u.profil?.ad ?? ROLE[u.role]} · ${u.active ? 'aktif' : 'pasif'}`}
        onClose={() => setSilOnay(false)}
        footerNote="Odak “Vazgeç”te başlar"
        actions={
          <>
            <Button data-autofocus onClick={() => setSilOnay(false)}>
              Vazgeç
            </Button>
            <Button
              disabled={busy !== null}
              onClick={async () => {
                setBusy('sil')
                try {
                  await send('DELETE', '/api/auth/users/{uid}', { path: { uid: u.id } }, [...refresh, '/api/auth/profiller'])
                  setSilOnay(false)
                  onDeleted()
                } catch (e) {
                  setNote({ ok: false, text: errorText(e) })
                  setSilOnay(false)
                } finally {
                  setBusy(null)
                }
              }}
            >
              Kullanıcıyı sil
            </Button>
          </>
        }
      >
        <DialogPoint icon="circle-x" tone="uyari">
          Hesap ve açık oturumları silinir; kişi bir daha giriş yapamaz.
        </DialogPoint>
        <DialogPoint icon="check" tone="iyi">
          Denetim kaydındaki geçmiş işlemleri korunur. Silmek yerine hesabı pasifleştirmek de mümkün.
        </DialogPoint>
      </Dialog>
    </Card>
  )
}

/** Yeni kullanıcı: profil seçilir. Varsayılan fail-closed — "Özel kapsam · hiçbir firma" (sonra profile taşınır). */
function YeniKullanici({ existing, profiller, onDone, onCancel }: { existing: Kullanici[]; profiller: Profil[]; onDone: (id: number | null) => void; onCancel: () => void }) {
  const send = useSend()
  const [username, setUsername] = useState('')
  const [gorunen, setGorunen] = useState('')
  const [profilId, setProfilId] = useState<string>('')
  const [sifre] = useState(geciciSifre)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const taken = existing.some((u) => u.username === username.trim())
  const secenekler = profiller.filter((p) => p.tur !== 'ozel')
  // Satınalmacı adı önerisi (Mesaj 38 notes §4): yalnız BAĞLI OLMAYAN ve kişinin adına BENZEYEN ERP adları; hiçbiri
  // seçili başlamaz — seçilmeden bağlanmaz. Adlar sunucudan (GET /api/users/satinalmaci-adlari, yönetici).
  const adQ = useApiGet('/api/users/satinalmaci-adlari')
  const [adlar, setAdlar] = useState<string[]>([])
  const kisiAdlari = [username.trim(), gorunen.trim()].filter(Boolean)
  const oneriler = parseAdListesi(adQ.data).filter((x) => x.bagli === null && kisiAdlari.length > 0 && benzerMi(kisiAdlari, x.ad))
  const seciliRol = profilId ? (profiller.find((p) => String(p.id) === profilId) ?? null) : null
  const rolIpucu = (p: Profil) =>
    [
      `${fmtInt(p.ekranSayisi)} ekran`,
      p.siparisKapsami === 'kendi' ? 'Kendi siparişleri' : 'Tüm siparişler',
      p.yonetici || p.ozelAnahtarlar.includes(SATINALMACI_ADI) ? 'satınalmacı adlarını görür' : 'satınalmacı adları gizli',
    ].join(' · ')

  async function submit() {
    if (!username.trim()) return setError('Kullanıcı adı gerekli')
    setBusy(true)
    setError(null)
    const pid = profilId ? Number(profilId) : null
    const p = pid !== null ? profiller.find((x) => x.id === pid) : undefined
    try {
      await send(
        'POST',
        '/api/auth/users',
        {
          body: {
            username: username.trim(),
            password: sifre,
            role: p?.yonetici ? 'admin' : 'viewer',
            ...(pid !== null ? { profile_id: pid } : {}),
            ...(gorunen.trim() ? { display_name: gorunen.trim() } : {}),
            // yalnız elle seçilen öneriler bağlanır (sunucu çakışmada 409)
            ...(adlar.length ? { satinalmaci_adlari: adlar } : {}),
          },
        },
        ['/api/auth/users', '/api/auth/profiller'],
      )
      setDone(true)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card title="Yeni kullanıcı" right={<Button variant="ghost" icon="x" label="Paneli kapat" onClick={onCancel} />}>
      {done ? (
        <>
          <NoticeCard kind="bilgi" title={`${username.trim()} eklendi · geçici şifre`}>
            <span className="dui-stack">
              <TextInput readOnly value={sifre} aria-label="Geçici şifre" className="dui-num" onFocus={(e) => e.target.select()} />
              <span>Bu şifre yalnız şimdi görünür; ilk girişte değiştirilmesi zorunlu.</span>
            </span>
          </NoticeCard>
          <span>
            <Button onClick={() => onDone(null)}>Tamam</Button>
          </span>
        </>
      ) : (
        <form
          className="dui-form"
          onSubmit={(e) => {
            e.preventDefault()
            void submit()
          }}
        >
          <Field label="Kullanıcı adı" error={taken ? 'Bu kullanıcı adı zaten var' : undefined}>
            <TextInput value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" />
          </Field>
          <Field label="Görünen ad" hint="İsteğe bağlı. Boşsa kullanıcı adı görünür.">
            <TextInput value={gorunen} maxLength={80} onChange={(e) => setGorunen(e.target.value)} autoComplete="off" />
          </Field>
          {/* Mesaj 38: rol kartı tek tık (radyo grubu); varsayılan fail-closed özel kapsam · hiçbir firma */}
          <ChoiceGrid
            label="Rol"
            value={profilId}
            onChange={setProfilId}
            options={[
              { value: '', label: 'Özel kapsam', hint: 'hiçbir firma · sonra role taşınır', icon: 'lock' },
              ...secenekler.map((p) => ({ value: String(p.id), label: p.ad, hint: rolIpucu(p), icon: p.yonetici ? ('layers' as const) : ('user' as const) })),
            ]}
          />
          <fieldset className="dui-stack" data-testid="yeni-satinalmaci">
            <legend>
              <strong>Satınalmacı adı</strong>
            </legend>
            {oneriler.length > 0 ? (
              oneriler.map((x) => (
                <Checkbox
                  key={x.ad}
                  label={<span className="dui-num">{x.ad}</span>}
                  hint={`önerilen · ${fmtInt(x.siparis)} sipariş`}
                  checked={adlar.includes(x.ad)}
                  onChange={(e) => setAdlar(e.target.checked ? [...adlar, x.ad] : adlar.filter((a) => a !== x.ad))}
                />
              ))
            ) : (
              <span className="dui-card__sub">{kisiAdlari.length ? 'Ada benzeyen, bağlı olmayan ERP adı yok.' : 'Ad yazınca benzer ERP adları önerilir.'}</span>
            )}
            <span className="dui-card__sub">Öneri ada benzerlikten; seçmeden bağlanmaz.</span>
            {seciliRol?.siparisKapsami === 'kendi' && adlar.length === 0 && <StatusBadge kind="uyari">{ERP_AD_UYARISI}</StatusBadge>}
          </fieldset>
          <span className="dui-card__sub">Geçici şifre tarayıcıda rastgele üretilir, kayıttan sonra bir kez gösterilir; ilk girişte değiştirilir.</span>
          {error && <ResultNote ok={false}>{error}</ResultNote>}
          <span className="dui-toolbar">
            <Button type="submit" variant="primary" disabled={busy || taken}>
              {busy ? 'Ekleniyor…' : 'Kullanıcıyı ekle'}
            </Button>
            <Button onClick={onCancel}>Vazgeç</Button>
          </span>
        </form>
      )}
    </Card>
  )
}
