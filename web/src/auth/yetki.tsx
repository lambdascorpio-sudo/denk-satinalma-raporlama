/**
 * Tur 32-B (Mesaj 22) — yetki profilinin ARAYÜZ yansıması: menü, kapalı ekran sayfası, kapsam çipi, Excel düğmeleri.
 * GÜVENLİK SUNUCUDA: bu dosya yalnız `/api/auth/me`'nin döndüğü açık ekran listesini OKUR; karar vermez, genişletmez.
 * Kapalı ekranın ucu sunucuda 403 `ekran_kapali` döner; arayüz o ekranı menüde hiç göstermez (gri de değil) ve doğrudan
 * adreste "Bu ekran profilinize açık değil" der. Kapsam dışı kayıt sayısı ("N kayıt gizlendi") hiçbir yerde yazılmaz.
 * Sunucu ekran listesi bildirmediyse (`me.ekranlar === null`, 32-A öncesi yanıt) eski rol davranışı sürer.
 */
import { useContext, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { Bilgi, Chip, EmptyState, Icon } from '../ui'
import { MeContext, useCurrentUser } from './MeContext'
import { tesisAyrintisi, tesisOzeti, type Kapsam, type Me } from './session'
import { GIZLI_NAV, NAV, navItemOf, type NavItem } from '../nav'
import { filterSearch } from '../shell/filters'

/**
 * Adresin ilk parçası → sunucu ekran anahtarı. Ekran kapısı (`K`) ve menü bu tabloya bakar. Tabloda olmayan yol ya
 * `ORTAK_YOLLAR`'dadır (her profilde açık) ya da bilinmeyen adrestir ("Sayfa bulunamadı"). Detektör:
 * `tests/test_t35a_yetki_kucukleri.py` (App.tsx'teki her üst rota tabloda / ortak yollarda / gerekçeli istisnada).
 */
export const YOL_EKRAN: Readonly<Record<string, string>> = {
  ozet: 'ozet',
  toplanti: 'ozet',
  bulgular: 'bulgular',
  risk: 'risk',
  // Tur 47-O: Talepler kendi ekran anahtarıyla (Mesaj 30 karar 12 ezildi; eski profilde değer Siparişler'den; sunucu ESLEME aynı)
  talepler: 'talepler',
  siparisler: 'siparisler',
  // Tur 47-L: Açık siparişler kendi ekran anahtarıyla (Siparişler'den bağımsız; sunucu ESLEME aynı)
  'acik-siparisler': 'acik_siparisler',
  tedarikciler: 'tedarikciler',
  urunler: 'urunler',
  teklifler: 'teklifler',
  analizler: 'analizler',
  'toplu-analiz': 'analizler',
  ekip: 'ekip',
  raporlar: 'raporlar',
  'iceri-aktar': 'iceri_aktar',
  ayarlar: 'ayarlar',
  yonetici: 'yonetici',
}
const YALNIZ_YONETICI = new Set(['ayarlar', 'iceri_aktar'])

/**
 * Tur 37-J (Mesaj 26 karar 2–3): GİZLİ ekranlar — sunucudaki `YP.GIZLI_EKRANLAR` ile aynı küme. Kapalı oturumda menüde,
 * kısayolda, "Daha fazla"da YOK; adres her bilinmeyen adresle aynı "Sayfa bulunamadı". Profil düzenleyicisinde ayrı
 * "Gizli ekranlar" bloğunda; ekran sayısına ("… / 12") girmez. Eski /me yanıtında (ekran listesi yok = 32-A öncesi
 * sunucu, gizli ekranın ucu yok) KAPALI — fail-closed, yönetici dahil.
 */
export const GIZLI_EKRANLAR: ReadonlySet<string> = new Set(['yonetici'])

/**
 * Tur 35-A: ekran kataloğunda OLMAYAN, her profilde açık yollar. Ara (Tur 33-A kararı): sayfa herkese açık, sunucuda
 * `GET /api/ara` ORTAK; SONUÇLAR tür bazında profilin ekranlarına göre süzülür (app/services/arama.py). Profil
 * düzenleyicisinde açılıp kapanmaz, "N / 12 ekran" sayısına girmez.
 */
export const ORTAK_YOLLAR: ReadonlySet<string> = new Set(['ara'])

/** Etkin profil Yönetici mi (önizlemede önizlenen profil). Eski yanıtta rol. */
export function etkinYonetici(me: Me): boolean {
  return me.profil ? me.profil.yonetici : me.role === 'admin'
}

export function ekranAcik(me: Me, anahtar: string): boolean {
  if (me.ekranlar == null) return GIZLI_EKRANLAR.has(anahtar) ? false : YALNIZ_YONETICI.has(anahtar) ? me.role === 'admin' : true
  return me.ekranlar.includes(anahtar)
}

/**
 * Tur 37-J2 ("yokluk, gizlilik değil" kabukta): adres KAPALI bir gizli ekranın mı? Öyleyse kabuk o adresi her bilinmeyen
 * adres gibi ele alır — üst çubuk/alt çubuk/başlık/geri ipucu ekranın adını bilmez, süzgeç şeridi çizilmez.
 * Oturum yoksa kapalı (fail-closed). Tek kaynak: `GIZLI_EKRANLAR` + `ekranAcik`.
 */
export function gizliKapali(me: Me | null | undefined, pathname: string): boolean {
  const anahtar = YOL_EKRAN[pathname.split('/').filter(Boolean)[0] ?? '']
  return anahtar !== undefined && GIZLI_EKRANLAR.has(anahtar) && !(me != null && ekranAcik(me, anahtar))
}

/** Adresin GÖRÜNÜR gezinme öğesi: `navItemOf` + gizli ekran yalnız oturumda AÇIKSA (kapalıda bilinmeyen adresle aynı: null). */
export function gorunurNavItem(me: Me | null | undefined, pathname: string): NavItem | null {
  const n = navItemOf(pathname)
  if (n !== null || gizliKapali(me, pathname)) return n
  const ilk = pathname.split('/').filter(Boolean)[0] ?? ''
  return GIZLI_NAV.find((g) => g.path === ilk) ?? null
}

/** Adres açık mı (ilk yol parçasına göre). */
export function yolAcik(me: Me, path: string): boolean {
  const ilk = path.split('/').filter(Boolean)[0] ?? ''
  if (ORTAK_YOLLAR.has(ilk)) return true
  const anahtar = YOL_EKRAN[ilk]
  return anahtar === undefined ? true : ekranAcik(me, anahtar)
}

/**
 * Tur 53 P2 (Mesaj 38, S1=B sınırlı): Ayarlar erişimi. Yönetici her bölümü görür; yönetici-dışı kullanıcı yalnız rolünde
 * DEVREDİLEN izinlerin bölümlerini (İçeri aktar → Veri bakımı: düzeltme, başlıklar, yüklemeler · Tanımlar → Tanımlar).
 * Değer /me `yetki_devri`'nden (sunucunun ETKİN kararı); arayüz genişletmez. Asıl kapı sunucuda (403).
 */
export interface AyarErisimi {
  yonetici: boolean
  iceriAktar: boolean
  tanimlar: boolean
}

export function ayarErisimi(me: Me): AyarErisimi {
  const yonetici = etkinYonetici(me) && ekranAcik(me, 'ayarlar')
  return { yonetici, iceriAktar: yonetici || me.yetkiDevri?.iceriAktar === true, tanimlar: yonetici || me.yetkiDevri?.tanimlar === true }
}

/** Ayarlar menü bağlantısı ve rotası açık mı: yönetici ya da en az bir devredilmiş izin. */
export function ayarlarAcik(me: Me): boolean {
  const e = ayarErisimi(me)
  return e.yonetici || e.iceriAktar || e.tanimlar
}

/** İçeri aktar açık mı: yönetici (ekran açık) ya da rolde devredilmiş `iceri_aktar`. */
export function iceriAktarAcik(me: Me): boolean {
  return (etkinYonetici(me) && ekranAcik(me, 'iceri_aktar')) || me.yetkiDevri?.iceriAktar === true
}

/** Rolü "yalnız kendi" ve kullanıcıya bağlı ERP satınalmacı adı yok → veri sayfaları yerine açık durum ekranı. */
export function adBagliDegil(me: Me | null | undefined): boolean {
  return me?.siparisKapsami?.durum === 'ad_bagli_degil'
}

export const AD_BAGLI_DEGIL_BASLIK = 'ERP satınalmacı adınız bağlı değil — yöneticinize başvurun'
export const ONIZLEME_KENDI_MESAJI = 'Bu rol yalnız kişinin kendi siparişlerini gösterir; önizleme için kişi detayından açın'

/**
 * Tur 53 P2 (S2=B): "yalnız kendi" rol + bağlı ERP adı yok. Sunucu her veri ucunda 409 döner; arayüz sessiz boş tablo
 * çizmez, tek açık durum ekranı gösterir. Önizlemede (yönetici başka rolün gözüyle) neden farklıdır: rolün kişisi yok.
 */
export function SiparisKapsamiYok() {
  const me = useCurrentUser()
  const onizleme = me.onizleme != null
  return (
    <section className="page ekran-kapali" aria-label="Sipariş kapsamı" data-testid="siparis-kapsami-yok">
      <EmptyState kind="yetki-yok" title={onizleme ? ONIZLEME_KENDI_MESAJI : AD_BAGLI_DEGIL_BASLIK} testId="siparis-kapsami-bos">
        {onizleme
          ? 'Önizlenen rolde kişi yok; “yalnız kendi” kapsamı kişiye bağlı ERP satınalmacı adlarından kurulur.'
          : 'Rolünüz yalnız kendi siparişlerinizi gösterir. Yöneticiniz Kullanıcılar ekranında ERP satınalmacı adınızı bağlayınca veriler açılır.'}
      </EmptyState>
    </section>
  )
}

/**
 * Tur 53 P2 (KAPI hükmü, P7 arka uç): devredilen (yönetici-dışı) içeri aktarma yetkilisi "tümünü değiştir / replace"
 * kipini KULLANAMAZ; yalnız ekle-güncelle. Seçenek GİZLENMEZ, kilitli + bu neden. Karar /me.tumunu_degistir_izni'nden; alan
 * yoksa (eski yanıt) etkin yönetici bilgisinden. Oturum dışı (yalnız test) → kilit yok (sunucu karar verir).
 */
export const REPLACE_KILIT_NEDENI = 'Tümünü değiştir yalnız yöneticide'

export function useReplaceKilidi(): string | null {
  const me = useContext(MeContext)
  if (!me) return null
  const izin = me.tumunuDegistirIzni ?? etkinYonetici(me)
  return izin ? null : REPLACE_KILIT_NEDENI
}

export function ozelAcik(me: Me, anahtar: 'export.excel' | 'ekip.kisi' | 'kisi.satinalmaci_adi' | RaporIzni): boolean {
  return me.ozelAnahtarlar == null ? true : me.ozelAnahtarlar.includes(anahtar)
}

/** Sunucunun Satınalmacı rolü kilidi nedeni (app/routers/ekip.py `SATINALMACI_ADI_KAPALI`, Tur 53-P6) — birebir aynı metin */
export const SATINALMACI_ADI_KAPALI = 'Bu rol satınalmacı adlarını görmez'

/**
 * Tur 61-H: rolde "Satınalmacı adlarını görür" (`kisi.satinalmaci_adi`) kapalı mı. Kapalıysa sunucu Ekip'in Satınalmacı
 * rolü kişi uçlarını 403 + `SATINALMACI_ADI_KAPALI` verir: arayüz o uca giden her bağlantıyı (Ekip sekmesi, kişi
 * çekmecesindeki rol bağlantısı, arama/çekmece kişi bağlantısı) kilitli gösterir, uç ÇAĞRILMAZ. Oturum yoksa (test) açık.
 */
export function useSatinalmaciAdiKapali(): boolean {
  const me = useContext(MeContext)
  return me != null && !ozelAcik(me, 'kisi.satinalmaci_adi')
}

/**
 * Tur 50-C (karar A): rapor yazma izinleri — yetki profilinin özel anahtarları (`/me.ozel_anahtarlar`). Asıl kilit
 * sunucuda (paylaşım/zamanlama/kayıt uçları 403 `ekran_kapali` + aynı neden); arayüz düğmeyi kilitler ve nedenini söyler.
 * Eski /me (anahtar listesi yok) ve oturumsuz: açık sayılır (sunucu karar verir).
 */
export type RaporIzni = 'rapor.paylas' | 'rapor.zamanla' | 'rapor.kur'
export const RAPOR_IZIN_NEDENI: Readonly<Record<RaporIzni, string>> = {
  'rapor.paylas': 'Rolünüz paylaşmaya izin vermiyor',
  'rapor.zamanla': 'Rolünüz zamanlamaya izin vermiyor',
  'rapor.kur': 'Rolünüz rapor kurmaya izin vermiyor',
}
export interface RaporIzinleri {
  paylas: boolean
  zamanla: boolean
  /** sihirbaz/oluşturucu: yeni rapor, kaydet, kopyala ("Benzerini kur"), düzenle, kurulan raporun önizlemesi */
  kur: boolean
  /** izin kapalıysa kullanıcıya gösterilecek neden; açıksa null */
  neden: { paylas: string | null; zamanla: string | null; kur: string | null }
}

export function raporIzinleri(me: Me | null | undefined): RaporIzinleri {
  const ac = (k: RaporIzni) => (me ? ozelAcik(me, k) : true)
  const paylas = ac('rapor.paylas')
  const zamanla = ac('rapor.zamanla')
  const kur = ac('rapor.kur')
  return {
    paylas,
    zamanla,
    kur,
    neden: {
      paylas: paylas ? null : RAPOR_IZIN_NEDENI['rapor.paylas'],
      zamanla: zamanla ? null : RAPOR_IZIN_NEDENI['rapor.zamanla'],
      kur: kur ? null : RAPOR_IZIN_NEDENI['rapor.kur'],
    },
  }
}

/** Raporlar sayfaları bu kancayla düğme kilidini okur: `const iz = useRaporIzinleri()` → `disabled={!iz.paylas}` + `<IzinNedeni neden={iz.neden.paylas} />`. */
export function useRaporIzinleri(): RaporIzinleri {
  return raporIzinleri(useContext(MeContext))
}

/** Kilitli düğmenin yanında nedeni: izin açıksa hiçbir şey çizmez; kapalıysa (i) ipucu (telefonda dokununca açılır). */
export function IzinNedeni({ neden, testId }: { neden: string | null; testId?: string }) {
  if (!neden) return null
  return (
    <Bilgi label={`Neden kilitli: ${neden}`} title="Kilitli" testId={testId}>
      {neden}
    </Bilgi>
  )
}

/**
 * Tur 32-C: birden çok yerden (kabuk süzgeci, tedarikçi çekmecesi) istenen ama yalnız BELİRLİ ekranlara bağlı toplam/liste
 * uçları. Sunucu eşlemesiyle (`app/yetki_profili.py` ESLEME) AYNI küme — `tests/test_t32c_uc_ekran_matrisi.py` bu tabloyu
 * okuyup sunucuyla karşılaştırır. Profilde bu ekranların hiçbiri açık değilse istek YAPILMAZ (403 üretilmez), parça
 * sade çizilir. Karar yine sunucuda; bu tablo yalnız gereksiz istek atmamak içindir.
 */
export const UC_EKRANLARI = {
  '/api/analytics/kpis': ['ozet', 'analizler'],
  '/api/analytics/veri-tazeligi': ['ozet', 'acik_siparisler'],
  '/api/analytics/monthly-trend': ['ozet', 'analizler'],
  '/api/analytics/supplier-scorecard': ['tedarikciler', 'analizler'],
} as const satisfies Record<string, readonly string[]>

export type EkranaBagliUc = keyof typeof UC_EKRANLARI

/** Uç bu profilde açık mı (eski yanıtta / oturumsuz: açık sayılır — sunucu karar verir). */
export function ucAcik(me: Me | null | undefined, yol: EkranaBagliUc): boolean {
  if (!me || me.ekranlar == null) return true
  const ekranlar = me.ekranlar
  return UC_EKRANLARI[yol].some((k) => ekranlar.includes(k))
}

export function useUcAcik(yol: EkranaBagliUc): boolean {
  return ucAcik(useContext(MeContext), yol)
}

/** Excel'e aktarma açık mı — AuthGate dışında (oturumsuz) çağrılırsa açık sayılır (sunucu zaten 401). */
export function useExcelAcik(): boolean {
  const me = useContext(MeContext)
  return me ? ozelAcik(me, 'export.excel') : true
}

/** Açılış sayfası: gezinme sırasındaki ilk açık ekran (yalnız Ekip açık → Ekip); hiçbiri yoksa Ayarlar, o da yoksa null. */
export function acilisYolu(me: Me): string | null {
  const ilk = NAV.find((n) => yolAcik(me, n.path))
  if (ilk) return ilk.path
  return yolAcik(me, 'ayarlar') || ayarlarAcik(me) ? 'ayarlar' : null
}

/** Kapsam özeti — çip ve şerit metni: "120 · PO001, PO003 · +1 kural". Kısıtsız kapsamda null (çip gizli). */
export function kapsamMetni(k: Kapsam | null | undefined): string | null {
  if (!k) return null
  const parca: string[] = []
  if (!k.tumFirmalar) parca.push(k.firmalar.length ? k.firmalar.map((f) => f.kod ?? f.ad ?? `#${f.id}`).join(', ') : 'hiçbir firma')
  const tesis = tesisOzeti(k)
  if (tesis) parca.push(tesis)
  if (!k.tumSiparisTipleri) parca.push(k.siparisTipleri.join(', '))
  if (k.ekKurallar.length) parca.push(parca.length ? `+${k.ekKurallar.length} kural` : k.ekKurallar.map((r) => r.values.map((v) => v.label).join(', ')).join(' · '))
  return parca.length ? parca.join(' · ') : null
}

/**
 * Kilitli "Kapsam: …" çipi (m22-etki A, m22-cihazlar 2): süzgeç düğmesinin yanında, her ekranda. Kaldırılamaz; süzgeç
 * kapsamı DARALTIR, genişletemez. (i): profil adı + kapsam ayrıntısı + "yalnız yönetici değiştirir". Kısıtsızda yok.
 */
export function KapsamCipi() {
  const me = useCurrentUser()
  if (me.kapsamKisitli !== true) return null
  const metin = kapsamMetni(me.kapsam) ?? 'kısıtlı'
  const k = me.kapsam
  return (
    <span className="dui-chip-lock shell-kapsam" data-testid="kapsam-cipi" title="Profilinizden gelir">
      <Chip icon="lock" active>
        <span className="dui-hide-narrow">Kapsam:</span>
        <span className="dui-chip-lock__text dui-num">{metin}</span>
      </Chip>
      <Bilgi label="Kapsam: ayrıntı" title="Kapsam" align="end" testId="kapsam-bilgi">
        <span className="dui-stack">
          {me.profil?.ad && <span>Profiliniz: {me.profil.ad}.</span>}
          {k && !k.tumFirmalar && <span>Firma: {k.firmalar.length ? k.firmalar.map((f) => [f.kod, f.ad].filter(Boolean).join(' · ')).join(', ') : 'hiçbir firma'}</span>}
          {k && tesisOzeti(k) && <span>Tesis: {tesisAyrintisi(k)}</span>}
          {k && !k.tumSiparisTipleri && <span>Sipariş tipi: {k.siparisTipleri.join(', ')}</span>}
          {k?.ekKurallar.map((r) => (
            <span key={r.field}>
              {r.label}: {r.values.map((v) => v.label).join(', ')}
            </span>
          ))}
          <span>Sayılar yalnız bu kapsamdaki kayıtlardan hesaplanır.</span>
          <span>Kapsamı yalnız yönetici değiştirir.</span>
        </span>
      </Bilgi>
    </span>
  )
}

/** Doğrudan adresle açılan kapalı ekran (m22-etki B, m22-cihazlar 1). Ekran adı / sayı / kayıt bilgisi yazılmaz. */
export function EkranKapali() {
  const me = useCurrentUser()
  const { search } = useLocation()
  const acilis = acilisYolu(me)
  const hedef = acilis ? (NAV.find((n) => n.path === acilis)?.label ?? 'Ayarlar') : null
  const adlar = me.yoneticiAdlari ?? []
  return (
    <section className="page ekran-kapali" aria-labelledby="ekran-kapali-baslik" data-testid="ekran-kapali">
      <div className="ekran-kapali__govde">
        <Icon name="lock" size={28} />
        <h1 id="ekran-kapali-baslik">Bu ekran profilinize açık değil</h1>
        {adlar.length > 0 && <p className="dui-card__sub">Erişim için: {adlar.join(', ')}</p>}
        {acilis && hedef && (
          <Link className="dui-btn dui-btn--default" to={{ pathname: `/${acilis}`, search: filterSearch(new URLSearchParams(search)) }}>
            {hedef === 'Özet' ? 'Özet’e dön' : `${hedef} ekranına dön`}
          </Link>
        )}
      </div>
    </section>
  )
}

/** Rota kapısı: ekran kapalıysa içerik (ve sorguları) HİÇ bağlanmaz. Asıl kapı sunucuda (403 `ekran_kapali`). */
export function EkranKapisi({ ekran, children }: { ekran: string; children: ReactNode }) {
  const me = useCurrentUser()
  if (!ekranAcik(me, ekran)) return <EkranKapali />
  // Tur 53 P2: "yalnız kendi" + ad bağlı değil → veri sayfası kurulmaz (uçları 409), tek açık durum ekranı
  if (adBagliDegil(me)) return <SiparisKapsamiYok />
  return <>{children}</>
}
