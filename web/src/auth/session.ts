import { useQuery, type QueryClient } from '@tanstack/react-query'
import { ApiError, apiGet, apiPost } from '../api/client'

export type Role = 'admin' | 'viewer'
/** Sütun bazlı veri yetkisi kuralı (Tur 5 F): kullanıcının KENDİ izinli değerleri (sunucu /me). */
export interface VeriYetkisiKurali {
  field: string
  label: string
  values: { value: string; label: string }[]
}
export interface Me {
  id: number
  username: string
  role: Role
  must_change_password: boolean
  /** kural yoksa [] — süzgeç çubuğunda kilitli "· yetki" çipi */
  veriYetkisi?: VeriYetkisiKurali[]
  /** kural varken HİÇ görünmeyen kayıt türleri ('teklif' | 'talep' | 'cari') — ekran "yetkiniz kapsamıyor" der */
  kapsamDisi?: string[]
  /**
   * Tur 32-B (Mesaj 22) — yetki profili. Menü, kapalı ekran sayfası, kapsam çipi ve önizleme şeridi buradan kurulur.
   * `ekranlar === null`: sunucu ekran listesi bildirmedi (32-A öncesi yanıt) → arayüz eski rol davranışında kalır.
   * Arayüz yetki KARARI vermez: asıl kapı sunucuda (403 `ekran_kapali`); bu alanlar yalnız ne GÖSTERİLECEĞİNİ söyler.
   */
  profil?: { id: number | null; ad: string; tur: string | null; yonetici: boolean } | null
  ekranlar?: string[] | null
  ozelAnahtarlar?: string[] | null
  kapsam?: Kapsam | null
  /** false → kapsam çipi gizli (Tüm firmalar + tüm tipler + ek kural yok) */
  kapsamKisitli?: boolean
  kapsamSurumu?: string | null
  /** "Erişim için: …" — yalnız kullanıcı adları */
  yoneticiAdlari?: string[]
  /** Profil ya da kişi önizlemesi (Tur 60-B: kişi önizlemesinde `kullaniciId` + `kullaniciAdi` dolu) */
  onizleme?: { profilId: number | null; profilAdi: string; kullaniciId?: number | null; kullaniciAdi?: string | null } | null
  /** Tur 46 (SOZLESME): kullanıcıya bağlı döküm satınalmacı adları; [] = tanımsız ("Benim verilerim" açılamaz) */
  satinalmaciAdlari?: string[]
  /** kişi bazlı veri izni (ekip.kisi): yoksa Satınalmacı alanı ve "Benim verilerim" HİÇ görünmez */
  kisiIzni?: boolean
  /**
   * Tur 53 P2 (P6 sözleşmesi, S1=B): rolde verilebilir yönetim izinleri — ETKİN değer (tam veri kapsamı yoksa false).
   * Yalnız açıkça true izin sayılır; eski yanıtta alan yok → ikisi de false (yönetici zaten her şeyi görür).
   */
  yetkiDevri?: YetkiDevri
  /** Tur 53 P7: /me.tumunu_degistir_izni — alan yoksa (eski yanıt) tanımsız, karar etkin yöneticiye kalır */
  tumunuDegistirIzni?: boolean
  /** Tur 53 P2 (P6 sözleşmesi, S2=B): rolün sipariş kapsamı; eski yanıtta null (bugünkü davranış: tümü). */
  siparisKapsami?: SiparisKapsami | null
  /** Tur 94-C: örnek veri şeridi — `var` örnek veri yüklü, `kendiVerisi` örnek firma dışında kayıt var */
  ornekVeri?: { var: boolean; kendiVerisi: boolean }
  /** Tur 94-C: kurulumda girilen şirket adı (baskı başlığı); yoksa null */
  sirketAdi?: string | null
}

export interface YetkiDevri {
  iceriAktar: boolean
  tanimlar: boolean
}
export interface SiparisKapsami {
  secim: 'tumu' | 'kendi'
  /** "ad_bagli_degil": rol yalnız kendi + kullanıcıya bağlı ERP adı yok → veri uçları 409 (sessiz boş değil) */
  durum: 'tumu' | 'kendi' | 'ad_bagli_degil'
  neden: string | null
}

function parseSiparisKapsami(x: unknown): SiparisKapsami | null {
  if (!x || typeof x !== 'object') return null
  const o = x as Record<string, unknown>
  const secim = o.secim === 'kendi' ? 'kendi' : o.secim === 'tumu' ? 'tumu' : null
  const durum = o.durum === 'tumu' || o.durum === 'kendi' || o.durum === 'ad_bagli_degil' ? o.durum : null
  if (!secim || !durum) return null
  return { secim, durum, neden: typeof o.neden === 'string' && o.neden ? o.neden : null }
}

function parseYetkiDevri(x: unknown): YetkiDevri {
  const o = x && typeof x === 'object' ? (x as Record<string, unknown>) : {}
  // Şüphede kapalı: yalnız açıkça true
  return { iceriAktar: o.iceri_aktar === true, tanimlar: o.tanimlar === true }
}

export interface Kapsam {
  tumFirmalar: boolean
  firmalar: { id: number; ad: string | null; kod: string | null }[]
  tumSiparisTipleri: boolean
  siparisTipleri: string[]
  ekKurallar: VeriYetkisiKurali[]
  /** Tur 77: yoksa (eski yanıt) tesis kısıtı yazılmaz; çipin görünmesi zaten sunucunun `kapsamKisitli` alanından */
  tumTesisler?: boolean
  /** Etiket sunucunun; kapı kapalıyken liste boş, sayı yine gerçeği söyler */
  tesisler?: { id: number; companyId: number | null; etiket: string | null }[]
  /** null: kısıt yok ya da bilinmiyor; 0: gerçekten hiçbir tesis */
  tesisSayisi?: number | null
  tesisAtanmamis?: boolean
}

const strList = (x: unknown): string[] | null => (Array.isArray(x) ? x.filter((t): t is string => typeof t === 'string') : null)

function parseKapsam(x: unknown, firmaKodlari: Map<number, string | null>, tesisSayisi?: unknown, tesisAtanmamis?: unknown): Kapsam | null {
  if (!x || typeof x !== 'object') return null
  const k = x as Record<string, unknown>
  const firmalar = Array.isArray(k.firmalar)
    ? k.firmalar.flatMap((f) => {
        const o = f && typeof f === 'object' ? (f as Record<string, unknown>) : null
        return o && typeof o.id === 'number' ? [{ id: o.id, ad: typeof o.ad === 'string' ? o.ad : null, kod: firmaKodlari.get(o.id) ?? null }] : []
      })
    : []
  return {
    // Şüphede dar: alan bozuksa "tümü" sayılmaz (çip görünür kalır)
    tumFirmalar: k.tum_firmalar === true,
    firmalar,
    tumSiparisTipleri: k.tum_siparis_tipleri === true,
    siparisTipleri: strList(k.siparis_tipleri) ?? [],
    ekKurallar: parseKurallar(k.ek_kurallar),
    tumTesisler: k.tum_tesisler !== false,
    tesisler: Array.isArray(k.tesisler)
      ? k.tesisler.flatMap((t) => {
          const o = t && typeof t === 'object' ? (t as Record<string, unknown>) : null
          return o && typeof o.tesis_id === 'number'
            ? [{ id: o.tesis_id, companyId: typeof o.company_id === 'number' ? o.company_id : null, etiket: typeof o.tesis === 'string' ? o.tesis : null }]
            : []
        })
      : [],
    tesisSayisi: typeof tesisSayisi === 'number' ? tesisSayisi : null,
    tesisAtanmamis: tesisAtanmamis === true,
  }
}

/** Kapsam çipinin tesis parçası ("3 tesis"); kısıt yoksa null. Sayı yoksa sıfır uydurulmaz. */
export function tesisOzeti(k: Kapsam): string | null {
  if (k.tumTesisler !== false) return null
  const n = k.tesisSayisi ?? (k.tesisler?.length ? k.tesisler.length : null)
  if (n === null) return 'tesis kısıtlı'
  if (n === 0) return k.tesisAtanmamis ? 'yalnız tesisi atanmamış kayıtlar' : 'hiçbir tesis'
  return `${n.toLocaleString('tr-TR')} tesis`
}

const TESIS_AYRINTI_SINIRI = 10

/** Çip ayrıntısının tesis satırı: sunucu etiketleri (uzun liste kısalır); kapı kapalıyken etiket yok, sayı yazılır. */
export function tesisAyrintisi(k: Kapsam): string | null {
  const ozet = tesisOzeti(k)
  if (ozet === null) return null
  const etiketler = (k.tesisler ?? []).flatMap((t) => (t.etiket ? [t.etiket] : []))
  const liste = etiketler.length === 0
    ? ozet
    : etiketler.length > TESIS_AYRINTI_SINIRI
      ? `${etiketler.slice(0, TESIS_AYRINTI_SINIRI).join(', ')} ve ${(etiketler.length - TESIS_AYRINTI_SINIRI).toLocaleString('tr-TR')} tesis daha`
      : etiketler.join(', ')
  return k.tesisAtanmamis && (k.tesisSayisi ?? 0) > 0 ? `${liste}; tesisi atanmamış kayıtlar da görünür` : liste
}

function parseProfil(x: unknown): Me['profil'] {
  if (!x || typeof x !== 'object') return null
  const p = x as Record<string, unknown>
  return {
    id: typeof p.id === 'number' ? p.id : null,
    ad: typeof p.ad === 'string' ? p.ad : '',
    tur: typeof p.tur === 'string' ? p.tur : null,
    yonetici: p.yonetici === true,
  }
}

function parseOnizleme(x: unknown): Me['onizleme'] {
  if (!x || typeof x !== 'object') return null
  const o = x as Record<string, unknown>
  return {
    profilId: typeof o.profil_id === 'number' ? o.profil_id : null,
    profilAdi: typeof o.profil_adi === 'string' ? o.profil_adi : '',
    kullaniciId: typeof o.kullanici_id === 'number' ? o.kullanici_id : null,
    kullaniciAdi: typeof o.kullanici_adi === 'string' ? o.kullanici_adi : null,
  }
}

function parseKurallar(x: unknown): VeriYetkisiKurali[] {
  if (!Array.isArray(x)) return []
  return x.flatMap((k) => {
    if (!k || typeof k !== 'object') return []
    const o = k as Record<string, unknown>
    if (typeof o.field !== 'string' || !Array.isArray(o.values)) return []
    const values = o.values.flatMap((v) => {
      const w = v && typeof v === 'object' ? (v as Record<string, unknown>) : null
      return w && typeof w.value === 'string' ? [{ value: w.value, label: typeof w.label === 'string' ? w.label : w.value }] : []
    })
    return [{ field: o.field, label: typeof o.label === 'string' ? o.label : o.field, values }]
  })
}

/** /me `firmalar[{id, code, name}]` → kimlik → kod (kapsam çipi "120 · PO001" kodla yazar). */
function firmaKodlari(x: unknown): Map<number, string | null> {
  const m = new Map<number, string | null>()
  if (Array.isArray(x))
    for (const f of x) {
      const o = f && typeof f === 'object' ? (f as Record<string, unknown>) : null
      if (o && typeof o.id === 'number') m.set(o.id, typeof o.code === 'string' && o.code ? o.code : null)
    }
  return m
}

export const ME_KEY = ['auth', 'me'] as const

/** /me cevabını çalışma anında doğrular — şemada gövde tipi yok (FastAPI dict döndürüyor). */
export function parseMe(raw: unknown): Me {
  if (!raw || typeof raw !== 'object') throw new ApiError(500, 'Oturum bilgisi okunamadı')
  const r = raw as Record<string, unknown>
  if (typeof r.id !== 'number' || typeof r.username !== 'string') {
    throw new ApiError(500, 'Oturum bilgisi okunamadı')
  }
  const role: Role = r.role === 'admin' ? 'admin' : 'viewer'
  return {
    id: r.id,
    username: r.username,
    role,
    // Şüphede kapı kapalı: alan yoksa/bozuksa değil, yalnız açıkça false ise geçer.
    must_change_password: r.must_change_password !== false,
    veriYetkisi: parseKurallar(r.veri_yetkisi),
    kapsamDisi: Array.isArray(r.veri_yetkisi_kapsam_disi) ? r.veri_yetkisi_kapsam_disi.filter((t): t is string => typeof t === 'string') : [],
    profil: parseProfil(r.profil),
    ekranlar: strList(r.ekranlar),
    ozelAnahtarlar: strList(r.ozel_anahtarlar),
    kapsam: parseKapsam(r.kapsam, firmaKodlari(r.firmalar), r.tesis_sayisi, r.tesis_atanmamis),
    // alan yoksa (eski yanıt) çip kararı eski çiplere kalır; varsa yalnız açıkça false gizler
    kapsamKisitli: 'kapsam_kisitli' in r ? r.kapsam_kisitli !== false : undefined,
    kapsamSurumu: typeof r.kapsam_surumu === 'string' ? r.kapsam_surumu : null,
    yoneticiAdlari: strList(r.yonetici_adlari) ?? [],
    onizleme: parseOnizleme(r.onizleme),
    // Şüphede kapalı: yalnız açıkça true izin verir; ad listesi bozuksa tanımsız sayılır
    satinalmaciAdlari: [...new Set(strList(r.satinalmaci_adlari) ?? [])].filter((a) => a !== ''),
    kisiIzni: r.kisi_izni === true,
    yetkiDevri: parseYetkiDevri(r.yetki_devri),
    siparisKapsami: parseSiparisKapsami(r.siparis_kapsami),
    tumunuDegistirIzni: typeof r.tumunu_degistir_izni === 'boolean' ? r.tumunu_degistir_izni : undefined,
    ornekVeri: parseOrnekVeri(r.ornek_veri),
    sirketAdi: typeof r.sirket_adi === 'string' && r.sirket_adi.trim() ? r.sirket_adi.trim() : null,
  }
}

function parseOrnekVeri(x: unknown): Me['ornekVeri'] {
  if (!x || typeof x !== 'object') return { var: false, kendiVerisi: false }
  const o = x as Record<string, unknown>
  return { var: o.var === true, kendiVerisi: o.kendi_verisi === true }
}

/** Baskı üst bilgisinin öneki: "Denk" ya da "Denk · <şirket adı>" (Tur 94-C). */
export function baskiOneki(me: Pick<Me, 'sirketAdi'> | null | undefined): string {
  return me?.sirketAdi ? `Denk · ${me.sirketAdi}` : 'Denk'
}

// ── Tur 94-C: ilk açılış (kurulum) ──────────────────────────────────────────

export interface KurulumDurumu {
  tamam: boolean
  yerel: boolean
  agAdresleri: string[]
}
export const KURULUM_KEY = ['auth', 'kurulum'] as const

export function parseKurulum(raw: unknown): KurulumDurumu {
  const o = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {}
  // Şüphede kurulum yapılmış sayılır (ilk açılış ekranı yalnız açıkça tamam=false iken)
  return { tamam: o.tamam !== false, yerel: o.yerel === true, agAdresleri: strList(o.ag_adresleri) ?? [] }
}

export function useKurulum(enabled: boolean) {
  return useQuery({
    queryKey: KURULUM_KEY,
    queryFn: async ({ signal }) => parseKurulum(await apiGet('/api/auth/kurulum', {}, signal)),
    enabled,
    staleTime: Infinity,
    retry: false,
  })
}

export type KurulumGirdisi = {
  sirket_adi: string
  kullanici_adi: string
  sifre: string
  sifre_tekrar: string
  baslangic: 'ornek' | 'excel'
}

/** Kurulum → oturum açılır; dönen: örnek veri yüklendi mi (hata varsa İçeri aktar'a gidilir). */
export async function kurulumYap(qc: QueryClient, girdi: KurulumGirdisi): Promise<{ ornekYuklendi: boolean }> {
  const raw: unknown = await apiPost('/api/auth/kurulum', girdi)
  const o = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {}
  dropDataCache(qc)
  qc.setQueryData(KURULUM_KEY, { tamam: true, yerel: false, agAdresleri: [] })
  await qc.invalidateQueries({ queryKey: ME_KEY })
  return { ornekYuklendi: girdi.baslangic === 'ornek' && !o.ornek_veri_hatasi }
}

/** Örnek veri silindi/yüklendi: veri önbelleği atılır, /me (şerit durumu) yeniden sorulur. */
export async function ornekVeriDegisti(qc: QueryClient) {
  dropDataCache(qc)
  await qc.invalidateQueries({ queryKey: ME_KEY })
}

/**
 * null = oturum yok. Yoklama biçimi (Tur 18E6): `?yokla=1` → sunucu oturum yokken 401 yerine 200 `{girisli:false}`
 * döner; girişten önce her sayfada tarayıcı konsoluna beklenen 401 hatası düşmez. Kimlik kararı aynı (sunucuda
 * get_session_user); eski sunucu/ara katman 401 verirse yine null.
 */
async function fetchMe(signal?: AbortSignal): Promise<Me | null> {
  try {
    const raw: unknown = await apiGet('/api/auth/me', { query: { yokla: true } }, signal)
    if (raw && typeof raw === 'object' && (raw as Record<string, unknown>).girisli === false) return null
    return parseMe(raw)
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return null
    throw e
  }
}

export function useMe() {
  return useQuery({
    queryKey: ME_KEY,
    queryFn: ({ signal }) => fetchMe(signal),
    staleTime: 60_000,
    retry: false,
  })
}

/** Oturum değişince (giriş/çıkış/şifre) önceki kullanıcının önbelleği tamamen atılır. */
function dropDataCache(qc: QueryClient) {
  qc.removeQueries({ predicate: (q) => q.queryKey[0] !== ME_KEY[0] })
}

export async function login(qc: QueryClient, username: string, password: string) {
  await apiPost('/api/auth/login', { username, password })
  dropDataCache(qc)
  await qc.invalidateQueries({ queryKey: ME_KEY })
}

export async function changePassword(qc: QueryClient, oldPassword: string, newPassword: string) {
  await apiPost('/api/auth/change-password', {
    old_password: oldPassword,
    new_password: newPassword,
  })
  dropDataCache(qc)
  await qc.invalidateQueries({ queryKey: ME_KEY })
}

export async function logout(qc: QueryClient) {
  try {
    await apiPost('/api/auth/logout')
  } finally {
    await qc.cancelQueries()
    dropDataCache(qc)
    yerelKullaniciVerisiniSil()
    qc.setQueryData(ME_KEY, null)
  }
}

/**
 * Tur 33-B: kullanıcıya ait YEREL kayıtlar (localStorage) — bugün Ara ekranının son aramaları. Paylaşılan tarayıcıda
 * başkası okumasın: çıkışta ve cihazın sahibi (oturumdaki kullanıcı) değişince silinir — PWA veri önbelleğinin sahip
 * değişimi kuralıyla aynı an (Shell `denk-sahip`).
 */
export const SON_ARAMA_ONEKI = 'denk.ara.son.'
/** Tur 37-J2: Yönetici Göstergeleri'nin son bakılan tedarikçi/kategori kayıtları (pages/yonetici) — aynı kural. */
export const YONETICI_SON_ONEKI = 'denk-yonetici-son-'
const YEREL_KULLANICI_ONEKLERI = [SON_ARAMA_ONEKI, YONETICI_SON_ONEKI]
const YEREL_SAHIP = 'denk.yerel.sahip'

export function yerelKullaniciVerisiniSil() {
  try {
    const ls = window.localStorage
    const silinecek: string[] = []
    for (let i = 0; i < ls.length; i++) {
      const k = ls.key(i)
      if (k !== null && YEREL_KULLANICI_ONEKLERI.some((o) => k.startsWith(o))) silinecek.push(k)
    }
    for (const k of silinecek) ls.removeItem(k)
    ls.removeItem(YEREL_SAHIP)
  } catch {
    /* depolama kapalı: silinecek bir şey yok */
  }
}

/** Oturumdaki kullanıcı önceki yerel sahipten farklıysa önceki kullanıcının yerel kayıtları silinir. */
export function yerelSahipDenetle(kullaniciId: number) {
  try {
    const onceki = window.localStorage.getItem(YEREL_SAHIP)
    if (onceki !== null && onceki !== String(kullaniciId)) yerelKullaniciVerisiniSil()
    window.localStorage.setItem(YEREL_SAHIP, String(kullaniciId))
  } catch {
    /* depolama kapalı */
  }
}

/**
 * Tur 32-B (Mesaj 22): "Bu profille önizle" — oturum o profilin kapsamı + ekranlarıyla, SALT OKUNUR çalışır (sunucu
 * GET dışı her isteğe 403 `onizleme:true`). Kip değişince önceki kipin veri önbelleği atılır (başka kapsamın sayısı
 * ekranda kalmaz).
 */
export async function onizlemeyiBaslat(qc: QueryClient, profileId: number) {
  await apiPost('/api/auth/profil-onizle', { profile_id: profileId })
  await qc.cancelQueries()
  dropDataCache(qc)
  await qc.invalidateQueries({ queryKey: ME_KEY })
}

/**
 * Tur 60-B: "Gözüyle bak" (kişi) — oturum o KİŞİNİN yetkisiyle (rol + firma kapsamı + "yalnız kendi" siparişleri onun
 * ERP adlarıyla + ad gizleme), salt okunur. Çıkış profil önizlemesiyle ortak (`onizlemedenCik`).
 */
export async function kisiOnizlemesiniBaslat(qc: QueryClient, userId: number) {
  await apiPost('/api/auth/kullanici-onizle', { user_id: userId })
  await qc.cancelQueries()
  dropDataCache(qc)
  await qc.invalidateQueries({ queryKey: ME_KEY })
}

export async function onizlemedenCik(qc: QueryClient) {
  try {
    await apiPost('/api/auth/profil-onizle/cik')
  } finally {
    await qc.cancelQueries()
    dropDataCache(qc)
    await qc.invalidateQueries({ queryKey: ME_KEY })
  }
}
