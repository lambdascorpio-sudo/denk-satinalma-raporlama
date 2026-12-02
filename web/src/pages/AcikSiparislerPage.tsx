/**
 * Açık siparişler (Tur 47-F, Mesaj 36 · Seçenek A): sabah masası — dört kuyruk, sayaçlar aynı zamanda sekme.
 * 1 Gelmesi gereken · 2 Gecikmiş açık · 3 Fatura sapmaları · 4 Yanlış bağlanma şüphesi. Tanımlar sunucuda TEK yerde
 * (`/api/acik-siparisler`); "açık" tanımı sayaçların üstünde BİR KEZ yazılır, tolerans ve yaklaşan pencere Ayarlar'dan.
 * Süzgeç (Benim verilerim dahil) kabuktaki Süzgeç çubuğundan `apiQuery` ile gelir. Satır → kalem çekmecesi, tedarikçi →
 * tedarikçi çekmecesi. Takip notu / tedarikçiyle iletişim / baskı YOK (karar 2026-10-09). Adres:
 * `?kuyruk=gelecek|gecikmis|fatura|baglanti&alt=…&kural=…&grupla=0|1&benim=0`. Tur 47-K: varsayılan Benim verilerim
 * (`varsayilanAdres`; `benim=0` = kullanıcı kapattı). Tur 47-M: sütun başlığı filtresi (Mesaj 30, `tf` — kalem kataloğu,
 * süzme sunucuda TÜM kuyruk kümesine; liste + toplamlar + gruplar + Excel). Dört sayaç Süzgeç kapsamında kalır (Siparişler gibi).
 */
import { ayarYolu } from './ayarlar/yonlendirme'
import { createContext, useContext, useState, type ReactNode } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Link, Navigate, useLocation, useSearchParams } from 'react-router'
import { apiGet, buildUrl, type GetParams } from '../api/client'
import { useApiGet } from '../api/query'
import { VeriEskiSeridi } from './satinalma/VeriEskiSeridi'
import { AramaUyarisi, aramaSiniriMetni, errorCode, errorText } from '../components/ErrorBox'
import { useDisaAktar } from '../components/indirme'
import { useExcelEylemi } from '../components/IndirmeBildirimi'
import { useFilters } from '../shell/filters'
import { SATINALMACI, useBenimVerilerim } from '../shell/BenimVerilerim'
import { formatF } from '../shell/suzgec'
import { useCurrentUser } from '../auth/MeContext'
import { useDrawerStack } from '../drawer/drawerState'
import {
  BulguSatiri,
  Bilgi,
  MQ_TABLET_DOWN,
  useMedia,
  ActionBar,
  DataTable,
  EmptyState,
  ErrorState,
  ListFooter,
  Skeleton,
  PageFrame,
  kapsamMetni,
  useSayfalama,
  useSutunGenislik,
  Pagination,
  Segmented,
  TabStripPanel,
  Tabs,
  bosTuru,
  sayfaAraligi,
  type TabsItem,
  fmtAmount,
  fmtDate,
  fmtInt,
  fmtScaled,
  parseKatalog,
  type KpiCardProps,
  type TabloOzeti,
  TabloArama,
  useTabloArama,
} from '../ui'
import { FiltreliTablo, parseTabloOzeti } from '../ui/TabloFiltre'
import { TelefonAraci, TelefonKapsam } from '../ui/PageFrame'
import { KatalogKilidi } from './satinalma/kilit'
import { GORELI_EK, satirSayaci, useTabloAdresi } from './satinalma/tabloFiltreBag'
import {
  ALT_ADI,
  FATURA_ALT,
  GELECEK_ALT,
  KURALLAR,
  KURAL_ADI,
  KUYRUKLAR,
  KUYRUK_ADI,
  gelecekAltAdi,
  grupluSatirlar,
  parseAlt,
  parseGelecekAlt,
  parseKural,
  parseKuyruk,
  parseListe,
  parseOzet,
  varsayilanGrupla,
  type FaturaAlt,
  type GelecekAlt,
  type Kural,
  type Kuyruk,
  type Liste,
  type Ozet,
} from './acik/veri'
import { KANIT_SATIR_H, KUYRUK_TF_ONEK, acikExcelSutunlari, acikKatalogKolonlari, acikKatalogu, acikSiraDegis, acikSutunlari, acikTfKolonu, gorunenAcikSutunlari, grupSatiri, type Acicilar } from './acik/sutunlar'

const olcekli = (v: number | null) => {
  const s = fmtScaled(v)
  return s ? `${s.value}${s.scale ? ` ${s.scale}` : ''}` : null
}

/** Fazla / eksik TL çifti: ikisi de yoksa "tutar yok" (Tur 47-H — kursuz/tutarsız küme "+0 / −0 TL" yazmaz). */
export function fazlaEksik(fazla: number | null, eksik: number | null): string {
  if (fazla === null && eksik === null) return 'tutar yok'
  // Tur 52a denetim: tek taraf null = sunucuda o yönde satır yok (SUM(CASE…) boş küme) → hesaplanmış sıfır, eksik veri değil
  return `+${fmtAmount(fazla ?? 0)} / −${fmtAmount(eksik ?? 0)} TL` // gercek-sifir: o yönde satır yok
}
const netMetni = (v: number | null) => (v === null ? 'tutar yok' : `${v >= 0 ? '+' : '−'}${fmtAmount(Math.abs(v))}`)

/** Fatura fiyat/miktar sapmasında toplam = fazla / eksik çifti; diğer kuyruklarda TL karşılığı. */
const fazlaEksikKuyrugu = (k: Kuyruk, alt: FaturaAlt) => k === 'fatura' && (alt === 'fiyat' || alt === 'miktar')

/**
 * Mesaj 40 B2: tablo çatısının sonuç satırı toplamı SUNUCUNUN kuyruk toplamıdır (alt bilgiyle aynı sayı) — `tablo_ozet`
 * yalnız satır sayılarını taşır (`toplam_try` hep null); toplam liste yanıtının `tutar_try` / `fazla_try`·`eksik_try`
 * alanlarından (listenin TAMAMI, tablo filtresi dahil). Toplam gerçekten yoksa (kursuz küme) "toplam veri yok" kalır.
 */
export function acikTabloOzeti(ham: TabloOzeti | null, l: Liste | null, k: Kuyruk, alt: FaturaAlt): TabloOzeti | null {
  if (!ham) return null
  if (!l || l.durum !== 'hesaplandi') return ham
  if (fazlaEksikKuyrugu(k, alt)) {
    const toplam = l.fazla === null && l.eksik === null ? 'toplam veri yok' : `fazla / eksik ${fazlaEksik(l.fazla, l.eksik)}`
    const ayrim = k === 'fatura' && alt === 'fiyat' ? fiyatAyrimi(l) : null
    return { ...ham, toplamMetni: ayrim ? `${ayrim} · ${toplam}` : toplam }
  }
  return { ...ham, toplamTry: l.tutar }
}

/**
 * Tur 90-B (pano yalan söylemez): fiyat farkı listesinde görünen satırların ayrımı — "2.280 fiyat farkı · 77 kur farkı
 * olabilir (toplama girmez)". Ayrı sayılan satır yoksa null (satır sayısı zaten fiyat farkıdır). Sayılar liste yanıtından
 * (tablo filtresi dahil) — sonuç satırının "N / M satır" sayısıyla aynı küme.
 */
export function fiyatAyrimi(l: Liste | null): string | null {
  if (!l || l.toplam === null) return null
  const { kdvBelirsiz, kdvTutarsiz, kurFarki } = l.ayri
  const ayri = kdvBelirsiz + kdvTutarsiz + kurFarki
  if (ayri <= 0) return null
  return [
    `${fmtInt(l.toplam - ayri)} fiyat farkı`,
    kurFarki > 0 ? `${fmtInt(kurFarki)} kur farkı olabilir (toplama girmez)` : null,
    kdvBelirsiz > 0 ? `${fmtInt(kdvBelirsiz)} KDV oranı yok (toplama girmez)` : null,
    kdvTutarsiz > 0 ? `${fmtInt(kdvTutarsiz)} KDV oranı tutarsız (toplama girmez)` : null,
  ]
    .filter(Boolean)
    .join(' · ')
}

/**
 * Mesaj 40 B3: alt bilgi sayacı — satırlar sessiz kesilmez: "1–50 / 706 kalem · 706,5 Bin TL · tümünden". Aralık TÜM
 * satırlardan (sunucu `toplam`), toplamlar listenin tamamından. Toplam bilinmiyorsa null (sayaç yazılmaz, 0 denmez).
 */
export function acikSayacMetni(l: Liste | null, k: Kuyruk, alt: FaturaAlt, offset: number, limit: number): string | null {
  if (!l || l.toplam === null) return null
  const birim = k === 'baglanti' ? 'kayıt' : 'kalem'
  // Tur 61-D (BORC B2): hesaplanmamış küme (kilitli / kapalı / veri yok) çatıda "toplam veri yok" der (acikTabloOzeti
  // ham özeti döner) — alt bilgi de tutar basmaz. Bilinmeyen tutar ortak "veri yok" der, arkasına birim (TL) eklenmez.
  // Detektör: test/t61d-b2-cati-toplam-detektor.test.tsx
  const tl = olcekli(l.tutar)
  const toplam =
    l.durum !== 'hesaplandi'
      ? 'veri yok'
      : fazlaEksikKuyrugu(k, alt)
        ? `fazla / eksik ${fazlaEksik(l.fazla, l.eksik)}`
        : tl === null
          ? 'veri yok'
          : `${tl} TL`
  return `${sayfaAraligi(offset, limit, l.toplam)} ${birim} · ${toplam} · tümünden`
}

/** Dört sayaç = dört sekme (Mesaj 36 karar 3). Başka KPI kutusu yok. Kilitli / veri yok kuyrukta sayı yok (0 yazılmaz);
 * neden sunucudan (`neden`). Kuyruk 4 sayacı KURAL İSABETİ'dir — ayrık kalem ayrıca (i) içinde. */
export function acikSayaclari(o: Ozet | null, aktif: Kuyruk, sec: (k: Kuyruk) => void, loading: boolean): KpiCardProps[] {
  const f = (k: Kuyruk) => ({ active: aktif === k, onToggle: () => sec(k), hint: `${KUYRUK_ADI[k]} kuyruğunu aç` })
  const veriYok = (k: Kuyruk, id: string, neden: string | null): KpiCardProps => ({
    id,
    label: KUYRUK_ADI[k],
    state: 'veri-yok',
    reason: `${neden ?? 'veri yok'} — sayı hesaplanmaz`,
  })
  const g1 = o?.gelecek
  const g2 = o?.gecikmis
  const fa = o?.fatura
  const b = o?.baglanti
  return [
    g1?.durum === 'kilitli'
      ? veriYok('gelecek', 'acik-gelecek', g1.neden)
      : { id: 'acik-gelecek', label: `1 · ${KUYRUK_ADI.gelecek}`, value: fmtInt(g1?.sayi), unit: 'kalem', loading, filter: f('gelecek'),
          // Tur 48-U: sayaç = Yaklaşan (N gün); ileri terminlerin tümü ayrıca yazılır (sayaç "hepsi bu" demesin)
          context: g1
            ? [
                o?.yaklasanGun !== null && o?.yaklasanGun !== undefined ? `${fmtInt(o.yaklasanGun)} gün içinde` : null,
                (olcekli(g1.tutar) ? `${olcekli(g1.tutar)} TL kalan` : 'kalan tutar: veri yok'),
                `${fmtInt(g1.tedarikci) ?? '—'} tedarikçi`,
                o?.gelecekAlt.tumu.sayi !== null && o?.gelecekAlt.tumu.sayi !== undefined ? `tümü ${fmtInt(o.gelecekAlt.tumu.sayi)}` : null,
              ]
                .filter(Boolean)
                .join(' · ')
            : undefined },
    g2?.durum === 'kilitli'
      ? veriYok('gecikmis', 'acik-gecikmis', g2.neden)
      : { id: 'acik-gecikmis', label: `2 · ${KUYRUK_ADI.gecikmis}`, value: fmtInt(g2?.sayi), unit: 'kalem', loading, filter: f('gecikmis'),
          critical: (g2?.sayi ?? 0) > 0, context: g2 ? (olcekli(g2.tutar) ? `${olcekli(g2.tutar)} TL kalan` : 'kalan tutar: veri yok') : undefined },
    fa?.durum === 'veri-yok'
      ? veriYok('fatura', 'acik-fatura', fa.neden)
      : { id: 'acik-fatura', label: `3 · ${KUYRUK_ADI.fatura}`, value: fmtInt(fa?.sayi), unit: 'kalem', loading, filter: f('fatura'),
          context: fa ? `fiyat farkı ${fazlaEksik(fa.fazla, fa.eksik)}` : undefined },
    b?.durum === 'veri-yok'
      ? veriYok('baglanti', 'acik-baglanti', b.neden)
      : { id: 'acik-baglanti', label: `4 · ${KUYRUK_ADI.baglanti}`, value: fmtInt(b?.sayi), unit: 'kural isabeti', loading, filter: f('baglanti'),
          context: b
            ? `${fmtInt(b.sayi) ?? '—'} kural isabeti = ${fmtInt(b.ayrikKalem) ?? '—'} ayrık kalem (bir kalem birden çok kurala girebilir) + ${fmtInt(b.anahtar) ?? '—'} fatura/irsaliye no · ${fmtInt(b.acikKural)} kural açık · ${fmtInt(b.kapaliKural)} kural kapalı`
            : undefined },
  ]
}

/** "Açık" tanımı — sayaçların üstünde TEK satır (karar 2). Tur 63-B (karar: "açıklama satırları fazla"): görünür yalnız
 *  kısa "veri tarihi: …"; tanım + sayılar + tolerans/yaklaşan (Ayarlar'dan) + onay yok uyarısı (i) içinde. `ek`: aynı
 *  satırdaki kısa notlar (Benim verilerim tanımsız · kuyruk notu) — her biri birkaç kelime + (i).
 *  Tur 63-B2 (telefonda notlar sondan kırpılıyordu): <1280 px notlar ayrı (i) değil, TEK (i) panelinin içinde bölüm —
 *  görünür yalnız "veri tarihi (i)"; kırpılan bilgi yok. */
export function TanimSatiri({ o, ek }: { o: Ozet | null; ek?: ReactNode }) {
  const toplu = useMedia(MQ_TABLET_DOWN)
  if (!o) return null
  const a = o.acik
  const p = [
    `${fmtInt(a.acik) ?? '—'} / ${fmtInt(a.toplam) ?? '—'} kalem açık`,
    `${fmtInt(a.hicGelmedi) ?? '—'} hiç gelmedi`,
    `${fmtInt(a.eksik) ?? '—'} eksik`,
    o.toleransPct !== null ? `tolerans %${fmtInt(o.toleransPct)}` : null,
    o.yaklasanGun !== null ? `yaklaşan ${fmtInt(o.yaklasanGun)} gün` : null,
    'eşikler Ayarlar\'dan',
  ].filter(Boolean)
  const onay = a.onayYok ? ` · onay tarihi yok — sipariş tarihi kullanıldı · ${fmtInt(a.onayYok)} kalem` : ''
  // Tur 48-U: veri tarihi satırın BAŞINDA (kesilmez) — termin hesapları bugüne değil veri tarihine göre (pano yalan söylemez)
  const veri = o.refDate ? `veri tarihi: ${fmtDate(o.refDate)}` : 'veri tarihi yok'
  const veriNotu = o.refDate ? 'termin hesapları bu tarihe göre' : 'termin hesaplanmaz'
  // Tur 47-J: 36 px sayfa satırında TEK satır (sarmaz) — veri tarihi başta, sığmazsa sondaki kısa not kesilir
  return (
    <div className="dui-card__sub dui-truncate" data-testid="acik-tanim">
      <strong data-testid="acik-veri-tarihi">{veri}</strong>
      <Bilgi label="Açık kalem: tanım" title={toplu ? 'Bilgi' : 'Açık kalem'} testId="acik-tanim-bilgi">
        <p>
          {veri} — {veriNotu}
        </p>
        <p>
          <strong>Açık kalem</strong> = iptal değil · kapanmamış · gelmemiş ya da eksik gelmiş — {p.join(' · ')}
          {onay}
        </p>
        {o.tanim && <p>{o.tanim}</p>}
        {toplu && <NotKipi.Provider value="bolum">{ek}</NotKipi.Provider>}
      </Bilgi>
      {!toplu && ek}
    </div>
  )
}

/** KisaNot kipi: 'satir' = satırda kısa ad + kendi (i) · 'bolum' = tanım (i) panelinin içinde başlıklı paragraf. */
const NotKipi = createContext<'satir' | 'bolum'>('satir')

/** Tur 63-B: tablo üstü kısa not — görünür birkaç kelime, açıklama (i) içinde (ortak `Bilgi`). */
function KisaNot({ ad, testId, children }: { ad: string; testId: string; children: ReactNode }) {
  if (useContext(NotKipi) === 'bolum')
    return (
      <p data-testid={testId}>
        <strong>{ad}</strong> — {children}
      </p>
    )
  return (
    <span data-testid={testId}>
      {' · '}
      {ad}
      <Bilgi label={`${ad}: açıklama`} title={ad} testId={`${testId}-bilgi`}>
        {children}
      </Bilgi>
    </span>
  )
}

function bosMetni(k: Kuyruk, alt: FaturaAlt, kural: Kural | null, o: Ozet | null, galt: GelecekAlt = 'yaklasan'): { title: string; govde: string } {
  if (k === 'gelecek' && galt === 'tumu')
    return { title: 'Termini ileride açık kalem yok', govde: `Termini veri tarihinde ya da sonrasında olan açık kalem yok.${o?.acik.terminBos ? ` Termini boş ${fmtInt(o.acik.terminBos)} açık kalem "Termin yok" sekmesinde.` : ''}` }
  if (k === 'gelecek' && galt === 'termin_yok')
    return { title: 'Termini boş açık kalem yok', govde: 'Açık kalemlerin hepsinde termin dolu.' }
  if (k === 'gelecek')
    return { title: 'Termini yaklaşan açık kalem yok', govde: `Önümüzdeki ${fmtInt(o?.yaklasanGun) ?? '—'} günde termini dolan açık kalem yok. Daha ileri terminler "Tümü", termini boş kalemler "Termin yok" sekmesinde.` }
  if (k === 'gecikmis')
    return { title: 'Gecikmiş açık kalem yok', govde: `Termini geçmiş, teslimi tamamlanmamış kalem yok.${o?.acik.terminBos ? ` Termini boş ${fmtInt(o.acik.terminBos)} açık kalem bu hesaba girmez.` : ''}` }
  if (k === 'fatura') return { title: `${ALT_ADI[alt]} yok`, govde: 'Bu süzgeçte bu sapmaya giren kalem yok.' }
  return { title: kural ? `${KURAL_ADI[kural]} kuralına giren kayıt yok` : 'Yanlış bağlanma şüphesi yok', govde: 'Açık kuralların hiçbiri tetiklenmedi.' }
}

/** Dayanak: kuyruğun kuralı + tolerans + termin onaydan önce / termin boş / kur yok sayıları (0 yazılmaz). Tur 63-B:
 *  tablonun altındaki uzun satır yerine tanım satırında kısa "Dayanak" + (i). */
export function DayanakSatiri({ l }: { l: Liste | null }) {
  if (!l) return null
  const d = l.dayanak
  const n = (k: string) => (typeof d[k] === 'number' && (d[k] as number) > 0 ? (d[k] as number) : null)
  const p = [
    typeof d.kural === 'string' ? d.kural : null,
    typeof d.tolerans_metni === 'string' ? d.tolerans_metni : null,
    n('termin_onaydan_once_kalem') !== null ? `termin onaydan önce ${fmtInt(n('termin_onaydan_once_kalem'))} kalem` : null,
    n('onay_yok_kalem') !== null ? `onay yok — sipariş tarihi ${fmtInt(n('onay_yok_kalem'))} kalem` : null,
    n('termin_bos') !== null ? `termin boş ${fmtInt(n('termin_bos'))} kalem hariç` : null,
    n('kur_yok') !== null ? `kur yok ${fmtInt(n('kur_yok'))} kalem TL dışı` : null,
    l.tutarYok > 0 ? `tutarı bilinmeyen ${fmtInt(l.tutarYok)} satır toplama girmedi` : null,
    // Tur 48-T: KDV dahil ama gerçek oran yok / tutarsız — listede görünür, sapma sayısına ve toplama girmez
    n('kdv_belirsiz') !== null ? `KDV oranı yok ${fmtInt(n('kdv_belirsiz'))} kalem — fark doğrulanamadı, toplama girmez` : null,
    n('kdv_tutarsiz') !== null ? `KDV oranı tutarsız ${fmtInt(n('kdv_tutarsiz'))} kalem — fark doğrulanamadı, toplama girmez` : null,
    // Tur 89: fark bandı dışı (birim/tutar uyumsuz) ve alt kümesi satır toplamı yazılmış — sapma sayısına ve toplama girmez
    n('birim_tutar_uyumsuz') !== null ? `birim/tutar uyumsuz ${fmtInt(n('birim_tutar_uyumsuz'))} kalem — toplama girmez` : null,
    n('satir_toplami') !== null ? `faturaya satır toplamı yazılmış ${fmtInt(n('satir_toplami'))} kalem` : null,
    // Tur 90-B: TL fatura, fatura günü kuru yok — kur farkı olabilir (listede görünür, sapma sayısına ve toplama girmez);
    // fatura günü kuruyla ayrılan kur farkı (kalem + TL) fiyat farkına girmez
    n('fatura_kur_farki') !== null ? `kur farkı olabilir ${fmtInt(n('fatura_kur_farki'))} kalem — fatura günü kuru yok, toplama girmez` : null,
    n('kur_farki_kalem') !== null
      ? `fatura günü kuruyla ayrılan kur farkı ${fmtInt(n('kur_farki_kalem'))} kalem${typeof d.kur_farki_try === 'number' ? ` · ${fmtAmount(d.kur_farki_try)} TL` : ''} — fiyat farkına girmez`
      : null,
  ].filter(Boolean)
  if (!p.length) return null
  return (
    <KisaNot ad="Dayanak" testId="acik-dayanak">
      {p.join(' · ')}
    </KisaNot>
  )
}

/** Tur 47-K: kullanıcı Benim verilerim'i kapattı — adres süzgeçsiz ama "tümü" bilinçli (paylaşılan/yenilenen adres kapalı kalır). */
export const BENIM_KAPALI = 'benim'

/**
 * Tur 47-K (karar 2026-10-12 "satınalmacıya özel olsun, milleti ifşalamak değil"): ekranın VARSAYILANI Benim verilerim.
 * Adreste hiç `f` yokken ve `benim=0` işareti yokken: ilk açılışta (`ilk`) kullanıcının satınalmacı adlarıyla Tur 46 süzgeci
 * `f=satinalmaci:<ad1>|<ad2>` eklenir (yeni kavram yok — Benim anahtarı/çipi aynısıdır); sayfa içindeyken son süzgeç
 * kaldırılırsa `benim=0` yazılır (yeniden açılmaz); süzgeç varken işaret silinir. Adı tanımsız → null (tüm satınalmacılar).
 * Dönüş: gidilecek sorgu ya da null (değişiklik yok). YETKİ ZORLAMASI DEĞİLDİR (Tur 48) — yalnız varsayılan.
 */
export function varsayilanAdres(sp: URLSearchParams, adlar: readonly string[], ilk: boolean): URLSearchParams | null {
  if (!adlar.length) return null
  const fVar = sp.getAll('f').length > 0
  const kapali = sp.get(BENIM_KAPALI) === '0'
  if (!fVar && !kapali) {
    const n = new URLSearchParams(sp)
    if (ilk) n.append('f', formatF({ alan: SATINALMACI, degerler: [...adlar], bos: false }))
    else n.set(BENIM_KAPALI, '0')
    return n
  }
  if (fVar && sp.has(BENIM_KAPALI)) {
    const n = new URLSearchParams(sp)
    n.delete(BENIM_KAPALI)
    return n
  }
  return null
}

/** Giriş: varsayılan süzgeci adrese yazar. Varsayılan uygulanırken içerik çizilmez (süzgeçsiz — herkesin verisi — istek atılmaz). */
export function AcikSiparislerPage() {
  const b = useBenimVerilerim()
  const [sp] = useSearchParams()
  const loc = useLocation()
  // "ilk açılış" = bu ekranın açıldığı adres (konum anahtarı); ekran içindeki her gezinme yeni anahtar alır
  const [ilkAnahtar] = useState(loc.key)
  const hedef = varsayilanAdres(sp, b.kullanilabilir ? b.adlar : [], loc.key === ilkAnahtar)
  const uygulaniyor = hedef !== null && hedef.getAll('f').length > sp.getAll('f').length
  return (
    <>
      {hedef && <Navigate replace state={loc.state} to={{ pathname: loc.pathname, search: `?${hedef.toString()}`, hash: loc.hash }} />}
      {!uygulaniyor && <AcikSiparislerIcerik />}
    </>
  )
}

/** Adı tanımsız kullanıcı (yönetici/müdür): tüm satınalmacılar görünür. Tur 63-B: kendi satırı yerine tanım satırında
 *  kısa "Tüm satınalmacılar" + (i) — neden ve (admin'e) Ayarlar › Kullanıcılar bağlantısı (i) içinde. */
function BenimTanimsizNotu() {
  const b = useBenimVerilerim()
  const me = useCurrentUser()
  const { suzgec } = useFilters()
  if (!b.tanimsiz || suzgec.secimler.some((s) => s.alan === SATINALMACI)) return null
  return (
    <KisaNot ad="Tüm satınalmacılar" testId="acik-benim-tanimsiz">
      Satınalmacı adınız tanımlı değil — tüm satınalmacılar gösteriliyor
      {me.role === 'admin' && (
        <>
          {' · '}
          <Link to={ayarYolu('erisim', 'kullanicilar')}>Ayarlar › Kullanıcılar</Link>
        </>
      )}
    </KisaNot>
  )
}

/** Tur 48-E: kalem kataloğu sayfanın KENDİ ucundan (`/api/acik-siparisler/tablo/sutunlar`, ekran izni
 * `acik_siparisler`) — satır kümesi yalnız kuyruğun kalemleri; Siparişler ekranı kapalı profilde de çizilir. Kuyruk
 * değişirken önceki katalog tutulur (katman titremez); uç yoksa / bozuksa null → eski tablo. */
type TabloKapsami = NonNullable<GetParams<'/api/acik-siparisler/tablo/sutunlar'>['query']>
function useAcikKatalogu(kapsam: TabloKapsami) {
  const q = useQuery({
    queryKey: ['acik-tablo-katalog', kapsam],
    queryFn: async ({ signal }) => parseKatalog(await apiGet('/api/acik-siparisler/tablo/sutunlar', { query: kapsam }, signal)),
    retry: false,
    staleTime: 60_000,
    placeholderData: keepPreviousData,
  })
  return q.data ?? null
}

function AcikSiparislerIcerik() {
  const { apiQuery } = useFilters()
  const [sp, setSp] = useSearchParams()
  const kuyruk = parseKuyruk(sp.get('kuyruk'))
  const alt = parseAlt(sp.get('alt'))
  const galt = parseGelecekAlt(sp.get('alt'))
  // Tur 48-U: kuyruk 1 alt sekmesi — varsayılan (Yaklaşan) adrese / isteğe yazılmaz (eski adres ve istek aynı kalır)
  const gAltSorgu = kuyruk === 'gelecek' && galt !== 'yaklasan' ? { alt: galt } : {}
  const kural = parseKural(sp.get('kural'))
  const gp = sp.get('grupla')
  const grupla = gp === null ? varsayilanGrupla(kuyruk) : gp === '1'
  const { open } = useDrawerStack()

  // Tur 47-M: tablo filtresi — sunucu kalem kataloğu gelirse (uç yoksa eski tablo, tf gönderilmez: görünmeyen filtre daraltmaz)
  const tabloKapsami: TabloKapsami = {
    ...apiQuery,
    kuyruk,
    ...(kuyruk === 'fatura' ? { alt } : {}),
    ...gAltSorgu,
    ...(kuyruk === 'baglanti' && kural ? { kural } : {}),
  }
  const katalogHam = useAcikKatalogu(tabloKapsami)
  const katalogAday = katalogHam ? acikKatalogu(katalogHam, kuyruk, alt) : null
  const katalog = katalogAday && katalogAday.sutunlar.length ? katalogAday : null
  const tAdres = useTabloAdresi(katalog)
  const tf = katalog && tAdres.tf.length ? tAdres.tf : undefined

  // Mesaj 40 B3: sayfalı liste (50 / 100 / 500 satır) — kuyruk / süzgeç / filtre değişince ilk sayfa, boyut korunur.
  // Eski "50 yükle / 500 tavan" kalktı: 500'den sonrası da sayfalarla görünür, satır sessiz kesilmez.
  // Tur 64-A: ortak tablo araması (URL `ara`; sunucuda kuyruğun TÜM kalemlerinde — Siparişler kalem aramasıyla aynı kural)
  const arama = useTabloArama('ara', { gecerli: (q) => !aramaSiniriMetni(q) })
  const search = arama.deger || undefined
  const anahtar = JSON.stringify([apiQuery, kuyruk, alt, galt, kural, grupla, tf ?? null, search ?? null])
  const [sayfa, setSayfa] = useSayfalama(anahtar)

  // Tur 48-D: `kuyrukTfDus` — kuyruk hesabı filtreleri (Kalan, Kalan/Fark TL, Termine/Gecikme, Kural, Kanıt) kuyruğa ve
  // fatura alt sekmesine ÖZELDİR (ör. Fark TL ≠ Tutar TL): kuyruk / alt sekme değişince düşer; kalem filtreleri kalır
  const set = (deg: Record<string, string | null>, kuyrukTfDus = false) =>
    setSp((prev) => {
      const n = new URLSearchParams(prev)
      for (const [k, v] of Object.entries(deg)) {
        if (v === null) n.delete(k)
        else n.set(k, v)
      }
      if (kuyrukTfDus) {
        const kalan = n.getAll('tf').filter((x) => !x.startsWith(KUYRUK_TF_ONEK))
        n.delete('tf')
        for (const x of kalan) n.append('tf', x)
      }
      return n
    })
  // sütun seçimi (görünürlük + SIRA) kuyruğa özeldir (sütunlar farklı) → kuyruk değişince varsayılana döner; kalem tablo
  // filtresi (tf) KALIR. Tur 63-B: bilerek korunmadı — bir kuyruğun listesi ötekinde kendi varsayılan sütunlarını gizlerdi
  // (ör. Gelmesi gereken seçimi Yanlış bağlanma'da Kural / Kanıt'ı düşürür: anahtarları o listede yok)
  const secKuyruk = (k: Kuyruk) => set({ kuyruk: k === 'gelecek' ? null : k, alt: null, kural: null, grupla: null, sutunlar: null }, true)

  const ozQ = useApiGet('/api/acik-siparisler/', { query: apiQuery })
  const o = ozQ.data !== undefined ? parseOzet(ozQ.data) : null
  const listeSorgu = {
    ...apiQuery,
    kuyruk,
    ...(kuyruk === 'fatura' ? { alt } : {}),
    ...gAltSorgu,
    ...(kuyruk === 'baglanti' && kural ? { kural } : {}),
    grupla,
    tf,
    search,
    limit: sayfa.limit,
    offset: sayfa.offset,
  }
  // B3: sayfa değişirken (aynı kuyruk / süzgeç / filtre — `anahtar`) önceki sayfa görünür kalır: tablo, toplamlar ve
  // sayfalama çubuğu titremez. Kuyruk / süzgeç değişince eski satır gösterilmez (başka kümenin satırı yanıltır).
  const lQ = useQuery({
    queryKey: ['api', '/api/acik-siparisler/liste', { query: listeSorgu }, anahtar],
    queryFn: ({ signal }) => apiGet('/api/acik-siparisler/liste', { query: listeSorgu }, signal),
    placeholderData: (onceki, oncekiQ) => (oncekiQ?.queryKey[3] === anahtar ? onceki : undefined),
  })
  const l: Liste | null = lQ.data !== undefined ? parseListe(lQ.data) : null

  // Tur 48-J: Excel = görünür sütunlar (sütun seçicinin seçimi, ekran sırası); katalog yoksa kuyruğun varsayılanı
  const excelSorgu = { ...apiQuery, kuyruk, ...(kuyruk === 'fatura' ? { alt } : {}), ...gAltSorgu, ...(kuyruk === 'baglanti' && kural ? { kural } : {}), grupla, tf, search, sutunlar: acikExcelSutunlari(kuyruk, tAdres.sutunlar, katalog) }
  // React Compiler belleğe alır (elle useMemo yok — derleyici kuralı)
  const ac: Acicilar = {
    kalem: (id) => open({ kind: 'kalem', id }),
    siparis: (id) => open({ kind: 'siparis', id }),
    tedarikci: (id) => open({ kind: 'tedarikci', id }),
    tedarikciExcel: (sid) => buildUrl('/api/acik-siparisler/excel', null, { ...excelSorgu, supplier_id: sid }),
  }
  const tumSutunlar = [...acikSutunlari(kuyruk, alt, ac), ...acikKatalogKolonlari(katalog, kuyruk)]
  const columns = katalog ? gorunenAcikSutunlari(tumSutunlar, kuyruk, tAdres.sutunlar, katalog) : tumSutunlar
  const tfKolon = acikTfKolonu(kuyruk)
  // Tur 63-G: ortak tablo davranışı — genişlik tutamağı (kişisel, bu tarayıcıda; kuyruk başına: sütunlar farklı) ve
  // başlıktan sürükle-sırala (seçimin sırası → Sütunlar paneli + Excel aynı sırayı okur). Katalog yoksa sıra sabit.
  const { genislikler, onResize: genislikYaz } = useSutunGenislik(`acik:${kuyruk}`)
  const siraDegis = katalog ? (yeni: string[]) => tAdres.setSutunlar(acikSiraDegis(yeni, kuyruk, tAdres.sutunlar)) : undefined
  // Tur 48-D: değer listesi — kuyruk hesabı sütunu liste ucundan (`deger_sutun`, aynı kuyruk / alt / kural / diğer tf ile —
  // süzmeyle AYNI ifade). Tur 48-E: kalem sütunu sayfanın kendi değer ucundan (yalnız kuyruğun kalemleri; diğer kalem VE
  // kuyruk tf'leri uygulanır — sunucu ikisini ayırır)
  const kalemDegeri = (sutun: string, ara: string, digerTf: string[], signal: AbortSignal): Promise<unknown> =>
    apiGet('/api/acik-siparisler/tablo/degerler', { query: { ...tabloKapsami, sutun, ara: ara || undefined, tf: digerTf } }, signal)
  const degerYukle = (sutun: string, ara: string, digerTf: string[], signal: AbortSignal): Promise<unknown> =>
    sutun.startsWith(KUYRUK_TF_ONEK)
      ? apiGet('/api/acik-siparisler/liste', { query: { ...listeSorgu, limit: 1, tf: digerTf, deger_sutun: sutun, deger_ara: ara || undefined } }, signal).then(
          (o) => (o as { degerler?: unknown } | null)?.degerler ?? null,
        )
      : kalemDegeri(sutun, ara, digerTf, signal)
  const rows = l ? grupluSatirlar(l.satirlar, l.gruplar, grupla) : []

  const tablo = l?.durum === 'hesaplandi'
  const disaAktar = useDisaAktar({
    secimSayisi: 0,
    secimUrl: null,
    listeUrl: tablo ? buildUrl('/api/acik-siparisler/excel', null, excelSorgu) : null,
    kisayol: tablo,
  })
  // Mesaj 40: Excel eylem çubuğunda (çatıda değil); kuyruk hesaplanmadıysa kilit + neden ("İndirilecek satır yok")
  const excel = useExcelEylemi(disaAktar, {
    sayi: kapsamMetni(l?.toplam, kuyruk === 'baglanti' ? 'kayıt' : 'kalem', 'şu anki kuyruk, süzgeç ve sütunlarla'),
    testId: 'acik-excel',
  })

  // ── kuyruk içi seçici: fatura alt sekmeleri · bağlanma kural çipleri (b kapalıyken "kapalı" — asla 0) ──
  // Mesaj 40 (Tur 52a-D): "hangi satırlar" = sekme → `Tabs size="sm"` (Segmented yalnız "nasıl gösterilir"); taşma yok —
  // dar ekranda satır kendi içinde kayar
  let secici: ReactNode = null
  if (kuyruk === 'gelecek')
    // Tur 48-U: Yaklaşan (N gün) · Tümü · Termin yok — sütunlar aynı, kuyruk sütunu filtreleri kalır
    secici = (
      <Tabs
        size="sm"
        overflow={false}
        idBase="acik-gelecek"
        label="Gelmesi gereken"
        active={galt}
        onChange={(v) => set({ alt: v === 'yaklasan' ? null : v })}
        items={GELECEK_ALT.map((x) => {
          const a = o?.gelecekAlt[x]
          return { key: x, label: gelecekAltAdi(x, o?.yaklasanGun ?? null), count: a?.durum === 'kilitli' ? (a.neden ?? 'kilitli') : (a?.sayi ?? null) }
        })}
      />
    )
  else if (kuyruk === 'fatura')
    secici = (
      <Tabs
        size="sm"
        overflow={false}
        idBase="acik-fatura"
        label="Fatura sapması türü"
        active={alt}
        onChange={(v) => set({ alt: v === 'fiyat' ? null : v }, true)}
        items={FATURA_ALT.map((x) => {
          const a = o?.fatura.alt[x]
          // Tur 90-B: rozet = listede görünen satır (fiyat farkında ayrı sayılanlar dahil; ayrım sonuç satırında)
          return { key: x, label: ALT_ADI[x], count: a?.durum === 'veri-yok' ? 'veri yok' : (a?.listede ?? null) }
        })}
      />
    )
  else if (kuyruk === 'baglanti') {
    const kr = o?.baglanti.kurallar
    secici = (
      <Tabs<string>
        size="sm"
        overflow={false}
        idBase="acik-kural"
        label="Bağlanma kuralı"
        active={kural ?? 'tum'}
        onChange={(v) => set({ kural: v === 'tum' ? null : v })}
        items={[
          { key: 'tum', label: 'Tümü', count: o?.baglanti.sayi ?? null },
          ...KURALLAR.map((x) => {
            const d = kr?.[x]
            return { key: x as string, label: `${x} · ${KURAL_ADI[x]}`, count: d?.durum === 'kapali' ? 'kapalı' : d?.durum === 'beklemede' ? 'yakında' : (d?.sayi ?? null) }
          }),
        ]}
      />
    )
  }
  const telefonKapsami =
    kuyruk === 'fatura' ? ALT_ADI[alt] : kuyruk === 'gelecek' ? gelecekAltAdi(galt, o?.yaklasanGun ?? null) : kuyruk === 'baglanti' && kural ? `${kural} · ${KURAL_ADI[kural]}` : KUYRUK_ADI[kuyruk]
  // Mesaj 40: "nasıl gösterilir" = segment → tablonun görünüm yuvası (çatı yoksa genel süzgeç yuvası)
  const grupSecici =
    kuyruk === 'gelecek' || kuyruk === 'gecikmis' ? (
      <Segmented
        label="Görünüm"
        gorunumSecici
        value={grupla ? 'grup' : 'duz'}
        onChange={(v) => set({ grupla: (v === 'grup') === varsayilanGrupla(kuyruk) ? null : v === 'grup' ? '1' : '0' })}
        options={[
          { value: 'duz', label: 'Düz liste' },
          { value: 'grup', label: 'Tedarikçiye göre' },
        ]}
      />
    ) : null

  // ── gövde (tablo filtresi katmanı açıkken boş / sıfır sonuçta da şerit kalır — filtre kaldırılabilsin) ──
  let govde: ReactNode | ((h?: { basEki: (key: string) => ReactNode; basSinifi: (key: string) => string | undefined }) => ReactNode)
  if (ozQ.isError || lQ.isError)
    govde = (
      <ErrorState
        title="Açık siparişler alınamadı"
        message={errorText(ozQ.error ?? lQ.error)}
        code={errorCode(ozQ.error ?? lQ.error)}
        onRetry={() => {
          if (ozQ.isError) void ozQ.refetch()
          if (lQ.isError) void lQ.refetch()
        }}
      />
    )
  else if (l?.durum === 'kilitli' && l.neden === 'veri yok')
    govde = (
      <EmptyState kind="veri-yok" title="Veri yok">
        <span data-testid="acik-kilitli">Bu kapsamda sipariş verisi yok. Kuyruk hesaplanamadığı için sayı gösterilmez; 0 kalem demek değildir.</span>
      </EmptyState>
    )
  else if (l?.durum === 'kilitli')
    govde = (
      <div data-testid="acik-kilitli">
        <KatalogKilidi sutun="soz_teslim_tarihi" need="Söz verilen teslim tarihi sütunu" title="Söz verilen teslim tarihi sütununu yükleyin">
          Kalemlerin hiçbirinde termin yok. Kuyruk hesaplanamadığı için sayı gösterilmez; 0 kalem demek değildir.
        </KatalogKilidi>
      </div>
    )
  else if (l?.durum === 'veri-yok')
    govde = (
      <EmptyState kind="veri-yok" title={`${kuyruk === 'fatura' ? ALT_ADI[alt] : KUYRUK_ADI[kuyruk]} · veri yok`}>
        <span data-testid="acik-veri-yok">{l.neden ?? 'Gereken sütun veride yok.'} Sayı gösterilmez; 0 demek değildir.</span>
      </EmptyState>
    )
  else if (l?.durum === 'kapali' || l?.durum === 'beklemede')
    govde = (
      <EmptyState kind="veri-yok" title={`${kural ? KURAL_ADI[kural] : ''} · ${l.durum === 'kapali' ? 'kural kapalı' : 'kural henüz açık değil'}`}>
        <span data-testid="acik-kural-kapali">{l.neden ?? 'Bu kural için gereken veri yok.'} Sayı gösterilmez; 0 kayıt demek değildir.</span>
      </EmptyState>
    )
  // Tur 94-E: liste gelmeden boş tablo "kayıt yok" demez (sayaç 473 iken) — yükleniyor iskeleti
  else if (l === null) govde = <Skeleton layout="tablo" label="Liste yükleniyor" />
  else if (l && l.toplam === 0 && tf)
    govde = (
      <EmptyState kind="suzgecle-bos" title="Bu tablo filtresiyle kalem yok">
        <span data-testid="acik-tf-bos">Kuyrukta kalem var; tablo filtresi hepsini dışarıda bıraktı. Filtreyi kaldırın ya da gevşetin.</span>
      </EmptyState>
    )
  else if (l && l.toplam === 0) {
    const b = bosMetni(kuyruk, alt, kural, o, galt)
    // gerçek sıfır: kuyruk hesaplandı, giren kalem yok (veri var — süzgeç/kural boş bıraktı)
    govde = (
      <EmptyState kind={bosTuru({ toplam: o?.acik.toplam, suzgecli: l.toplam }) ?? 'suzgecle-bos'} title={b.title}>
        <span data-testid="acik-bos">{b.govde}</span>
      </EmptyState>
    )
  } else
    govde = (h?: { basEki: (key: string) => ReactNode; basSinifi: (key: string) => string | undefined }) => (
      <DataTable
        rows={rows}
        columns={columns}
        rowKey={(r) => r.anahtar}
        label={`${KUYRUK_ADI[kuyruk]}${kuyruk === 'fatura' ? ` · ${ALT_ADI[alt]}` : kuyruk === 'gelecek' && galt !== 'yaklasan' ? ` · ${gelecekAltAdi(galt, null)}` : ''}`}
        onOpen={(r) => {
          if (r.tur === 'grup') {
            if (r.grup.supplierId !== null) ac.tedarikci(r.grup.supplierId)
          } else if (r.satir.itemId !== null) ac.kalem(r.satir.itemId)
        }}
        height="fill"
        rowHeight={kuyruk === 'baglanti' ? KANIT_SATIR_H : undefined}
        minWidth={kuyruk === 'baglanti' ? 720 : 900}
        headerExtra={h ? (key) => (tfKolon[key] ? h.basEki(tfKolon[key]) : null) : undefined}
        headerClass={h ? (key) => (tfKolon[key] ? h.basSinifi(tfKolon[key]) : undefined) : undefined}
        pinFirst
        onResize={genislikYaz}
        elleGenislik={genislikler}
        onSiraDegis={siraDegis}
        tamSatir={(r) => (r.tur === 'grup' ? grupSatiri(r.grup, kuyruk, ac) : null)}
      />
    )

  // ── kuyruk 3 plan şeridi (aylık fazla/eksik + tedarikçi net) · kuyruk 4 kural c kırılımı ──
  let ek: ReactNode = null
  if (kuyruk === 'fatura' && alt === 'fiyat' && l?.plan && l.plan.aylik.length > 0)
    ek = (
      <KisaNot ad="Aylık fark" testId="acik-plan">
        <strong>Fiyat farkı · aylık</strong> (fatura tarihine göre) —{' '}
        {l.plan.aylik
          .slice(-6)
          .map((a) => `${a.ay ?? 'tarih yok'} ${fazlaEksik(a.fazla, a.eksik)}`)
          .join(' · ')}
        {' · '}
        <strong>Tedarikçi başına net</strong> — {l.plan.tedarikci.slice(0, 5).map((t) => `${t.supplier ?? '—'} ${netMetni(t.net)}`).join(' · ')}
        {l.plan.net !== null ? ` · net ${netMetni(l.plan.net)} TL` : ''}
      </KisaNot>
    )
  else if (kuyruk === 'baglanti' && (kural === 'c' || kural === null) && o) {
    const kir = o.baglanti.kurallar.c.kirilim
    if (kir.length)
      ek = (
        <KisaNot ad="Evrak tipi" testId="acik-kirilim">
          <strong>Tarih sırası · evrak tipi</strong> —{' '}
          {kir.map((x) => `${x.tip ?? '(tip yok)'} ${fmtInt(x.sayi)} / ${fmtInt(x.payda)}${x.yapisal ? ' (yapısal — peşin fatura olabilir)' : ''}`).join(' · ')}
          {' · '}stok girişinden önce kesilen fatura kural değildir
        </KisaNot>
      )
  }

  const toplamMetni = acikSayacMetni(l, kuyruk, alt, sayfa.offset, sayfa.limit) ?? undefined
  const katalogCatisi = !!katalog && !ozQ.isError && !lQ.isError
  const tabloOzeti = lQ.data !== undefined ? acikTabloOzeti(parseTabloOzeti((lQ.data as { tablo_ozet?: unknown }).tablo_ozet), l, kuyruk, alt) : null
  const sayfalama =
    tablo && l && l.toplam !== null && l.toplam > 0 ? (
      <Pagination offset={sayfa.offset} limit={sayfa.limit} toplam={l.toplam} birim={kuyruk === 'baglanti' ? 'kayıt' : 'kalem'} onDegis={setSayfa} testId="acik-sayfalama" />
    ) : null
  return (
      <PageFrame
        density="liste"
        className="page dui-listpage dui-ritim"
        baslik="Açık siparişler"
        amac="Sabah masası: gelmesi gereken, gecikmiş, fatura sapması ve yanlış bağlanma kuyrukları."
        eylemler={
          <ActionBar eylemler={{ excel }} label="Açık siparişler eylemleri" />
        }
        sekmeler={<Tabs size="md" items={acikKuyrukSekmeleri(o, ozQ.isPending)} active={kuyruk} onChange={secKuyruk} label="Açık sipariş kuyrukları" idBase="acik" />}
        suzgec={katalogCatisi ? undefined : (grupSecici ?? undefined)}
      >
        <VeriEskiSeridi />
        {/* Tur 86: kuyruk ve alt seçici telefonda ⋯ içinde; liste neyi gösterdiğini etiket satırında söyler */}
        <TelefonKapsam>{telefonKapsami}</TelefonKapsam>
        {/* Tur 63-B: tablo üstü tek kısa satır — veri tarihi · Tüm satınalmacılar · Dayanak · kuyruk notu; açıklamalar (i).
            Sığmazsa sondan kesilir (önem sırası) */}
        <BulguSatiri>
          <TanimSatiri
            o={o}
            ek={
              <>
                <BenimTanimsizNotu />
                <DayanakSatiri l={l} />
                {ek}
              </>
            }
          />
        </BulguSatiri>
        {/* Tur 47-J: kuyruk 4'ün 7 kural çipi sayfa satırına (tanım + eylemler) sığmıyordu → kendi satırında; Tur 47-K: kuyruk 3
            fatura alt sekmeleri de (1280/820'de tanım satırıyla çakışıyordu). Dar ekranda yalnız bu satır yatay kayar */}
        {secici && (
          <TelefonAraci className="dui-minitable-wrap" data-testid={kuyruk === 'baglanti' ? 'acik-kural-satiri' : 'acik-alt-satiri'}>
            {secici}
          </TelefonAraci>
        )}
        <TabStripPanel idBase="acik" active={kuyruk}>
          <TabloArama
            arama={arama}
            etiket="Açık siparişlerde ara"
            yer="Sipariş no, tedarikçi, ürün, tutar, tarih…"
            yerKisa="No, tedarikçi, ürün"
            bos={!!search && l !== null && l.toplam === 0 && !lQ.isFetching}
            testId="acik-ara"
            ek={<AramaUyarisi q={arama.taslak} />}
          >
          {katalogCatisi ? (
            <FiltreliTablo
              gorunum={grupSecici ?? undefined}
              katalog={katalog}
              filtreler={tAdres.filtreler}
              onFiltreler={tAdres.setFiltreler}
              sutunlar={tAdres.sutunlar}
              onSutunlar={tAdres.setSutunlar}
              degerYukle={degerYukle}
              ozet={tabloOzeti}
              ozetBekliyor={lQ.isFetching}
              goreliEk={GORELI_EK}
              terfi={tAdres.terfi}
              terfiNotu={tAdres.terfiNotu}
              indir={tAdres.indir}
              birakilincaSay={satirSayaci('/api/acik-siparisler/liste', { ...listeSorgu, tf: undefined, offset: undefined })}
            >
              {(h) => (typeof govde === 'function' ? govde(h) : govde)}
            </FiltreliTablo>
          ) : typeof govde === 'function' ? (
            govde()
          ) : (
            govde
          )}
          </TabloArama>
          {sayfalama}
        </TabStripPanel>
        <ListFooter
          hints={[
            { keys: ['j', 'k'], label: 'satır' },
            { keys: ['↵'], label: 'aç' },
            { keys: ['e'], label: 'dışa aktar' },
          ]}
          count={toplamMetni}
        />
      </PageFrame>
  )
}

/**
 * Mesaj 40: dört kuyruk = dört SAYILI SEKME (kuyruk satır kümesini değiştirir). Sayılar ve nedenler `acikSayaclari` ile
 * aynı kaynaktan (sunucu); kilitli / veri yok kuyrukta sayı yerine "veri yok" (0 yazılmaz), neden ve bağlam ipucunda.
 */
export function acikKuyrukSekmeleri(o: Ozet | null, loading: boolean): TabsItem<Kuyruk>[] {
  return acikSayaclari(o, 'gelecek', () => undefined, loading).map((c, i) => {
    const key = KUYRUKLAR[i] as Kuyruk
    if (c.state === 'veri-yok') return { key, label: KUYRUK_ADI[key], count: 'veri yok', hint: typeof c.reason === 'string' ? c.reason : undefined }
    if (c.state === 'kilitli') return { key, label: KUYRUK_ADI[key], count: 'veri yok' }
    const sayi = loading ? '…' : (c.value ?? 'veri yok')
    const ipucu = [c.unit, typeof c.context === 'string' ? c.context : null].filter(Boolean).join(' · ')
    return { key, label: KUYRUK_ADI[key], count: sayi, tone: c.critical ? 'kritik' : undefined, hint: ipucu || undefined }
  })
}
