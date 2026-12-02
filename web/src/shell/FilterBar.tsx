import { createContext, useCallback, useContext, useLayoutEffect, useMemo, useState, type ReactNode } from 'react'
import { useApiGetWithBasis } from '../api/query'
import { useFirmaVeriYokMetni } from '../pages/mobil/FirmaYetkisi'
import { useFilters } from './filters'
import { Chip, MoreMenu, StatusBadge, metniKopyala, type EkGorunumBolumu, type MoreMenuItem, type SeriesTone } from '../ui'
import { firmaRenkTablosu } from './firmaRenk'
import { useGorunumler } from './Gorunumler'
import { useSuzgecCubugu, type SayfaCipi } from './SuzgecCubugu'
import { useUcAcik } from '../auth/yetki'

export interface Company {
  id: number
  label: string
}

/** /api/analytics/companies cevabını çalışma anında süzer (şemada gövde tipi yok). */
export function parseCompanies(raw: unknown): Company[] {
  if (!Array.isArray(raw)) return []
  const out: Company[] = []
  for (const r of raw) {
    if (!r || typeof r !== 'object') continue
    const { id, name, code } = r as { id?: unknown; name?: unknown; code?: unknown }
    if (typeof id !== 'number') continue
    const nm = typeof name === 'string' && name ? name : `Firma #${id}`
    out.push({ id, label: typeof code === 'string' && code ? `${code} — ${nm}` : nm })
  }
  return out
}

/** Firma kimliği → X7 renk (firmaRenkTablosu ada göre kurar; çip kimlikle çalışır). */
export function firmaRengiKimlikle(raw: unknown): Map<number, SeriesTone> {
  const ada = firmaRenkTablosu(raw)
  const out = new Map<number, SeriesTone>()
  if (!Array.isArray(raw)) return out
  for (const r of raw) {
    if (!r || typeof r !== 'object') continue
    const { id, name } = r as { id?: unknown; name?: unknown }
    const t = typeof name === 'string' ? ada.get(name) : undefined
    if (typeof id === 'number' && t !== undefined) out.set(id, t)
  }
  return out
}

export function yearOptions(now: number, selected: number | null): number[] {
  const years: number[] = []
  for (let y = now; y >= now - 5; y--) years.push(y)
  if (selected !== null && !years.includes(selected)) years.push(selected)
  return years.sort((a, b) => b - a)
}

/** Aylık eğilim gövdesinden kaydı olan yıllar (ay "YYYY-AA", sipariş > 0). Okunamazsa null — karşılaştırma hâli bilinmez. */
export function dataYears(raw: unknown): Set<number> | null {
  if (!Array.isArray(raw)) return null
  const out = new Set<number>()
  for (const r of raw) {
    if (!r || typeof r !== 'object') continue
    const { month, order_count } = r as { month?: unknown; order_count?: unknown }
    if (typeof month !== 'string' || !/^\d{4}-\d{2}$/.test(month)) continue
    if (typeof order_count === 'number' && order_count > 0) out.add(Number(month.slice(0, 4)))
  }
  return out
}

/**
 * Karşılaştırma hâli (mesaj7 X1): önceki yılın kaydı yoksa KİLİTLİ — fark çizilmez (X2). Kabuk çubuğunda kilitliyken
 * Karşılaştır HİÇ görünmez (Tur 6 H6, KAPI); ekranlar aynı kararla fark çizmez (ozet/karar.tsx).
 */
export function compareState(yil: number | null, years: Set<number> | null): { locked: boolean; text: string } {
  const KILITLI = { locked: true, text: 'önceki yıl verisi yok · ay/çeyrek ya da firma seçin' }
  if (years === null) return { locked: false, text: yil !== null ? `${yil - 1}, aynı aylar` : 'yıl seçilince' }
  if (yil !== null) return years.has(yil - 1) ? { locked: false, text: `${yil - 1}, aynı aylar` } : KILITLI
  return years.size > 1 ? { locked: false, text: 'yıl seçilince' } : KILITLI
}

/** Dayanak başlığından "kaç firmada veri yok" (yoksa null — rozet çıkmaz). */
function companiesWithoutData(basis: unknown): number | null {
  if (!basis || typeof basis !== 'object') return null
  const v = (basis as { companies_without_items?: unknown }).companies_without_items
  return typeof v === 'number' && v > 0 ? v : null
}

/** Kabuğun süzgeç parçaları (Mesaj 10 liste sayfası ritmi, Tur 10 T10A). */
export interface KabukSuzgeci {
  /** üst çubukta aramanın yanında: "Süzgeç" düğmesi + paneli, etkin süzgeç sayısı rozetli */
  dugme: ReactNode
  /** 40 px "Etkin süzgeç" satırı; süzgeç (ya da kilitli yetki çipi) yoksa null — satır açılmaz */
  satir: ReactNode | null
  /** sayfa satırının sağ ucundaki kabuk eylemleri: Karşılaştır · kısmi veri · "⋯" (Görünümler, Bağlantıyı kopyala).
   *  `ek`: sayfanın kendi "⋯" öğeleri — kabuğun öğelerinden ÖNCE, aynı menüde (tek "⋯"). */
  eylemler: (ek?: MoreMenuItem[]) => ReactNode
  /** her zaman çizilen parçalar (kayıtlı görünüm pencereleri + bilgi şeridi) */
  ekler: ReactNode
  /** Tur 39: sayfa görünümleri, araç satırındaki tek görünüm menüsünde bölüm olarak (üstlenilince "⋯" öğesi kalkar) */
  sayfaGorunumu: EkGorunumBolumu
}

/**
 * Süzgeç (Tur 6 K2 → Mesaj 10): Firma ve Yıl ayrı seçim kutusu DEĞİL — tek "Süzgeç" panelinin ilk iki bölümü.
 * Mesaj 10'da tek çubuk üçe ayrıldı: düğme üst çubukta, etkin çipler yalnız gerekince açılan satırda, Karşılaştır ·
 * kısmi veri · "⋯" sayfa satırının sağında (`SayfaEylemleri` yuvası). URL (`firma`, `yil`, `f`) ve API aynı.
 */
export function useKabukSuzgeci(sayfaCipleri: SayfaCipi[] = []): KabukSuzgeci {
  const { firma, yil } = useFilters()
  const companiesQ = useApiGetWithBasis('/api/analytics/companies')
  const companies = parseCompanies(companiesQ.data?.data)
  // X7 firma rengi (grafiklerle aynı tablo: tüm dönem harcama sırası, ilk 7 renkli, kalanı Diğer) — çipte renk karesi
  const firmaRenk = useMemo(() => firmaRengiKimlikle(companiesQ.data?.data), [companiesQ.data])
  const missing = companiesWithoutData(companiesQ.data?.basis)
  // Sütun kuralı altında görünmeyen sipariş "veri yok" diye iddia edilmez (Tur 5 entegre Ş1; metin tek kaynakta)
  const firmaVeriYok = useFirmaVeriYokMetni()
  // Hangi yıllarda kayıt var (firma süzgeciyle; yıl süzgeçsiz) — Özet ile aynı uç, önbellekten paylaşılır.
  // Tur 32-C: trend ucu Özet / Analizler ekranına bağlı; profilde kapalıysa istenmez (yıllar bilinmez → karşılaştırma kilitlenmez)
  const trendAcik = useUcAcik('/api/analytics/monthly-trend')
  const yearsQ = useApiGetWithBasis('/api/analytics/monthly-trend', { query: { company_id: firma ?? undefined } }, { enabled: trendAcik })
  const cmp = compareState(yil, yearsQ.data ? dataYears(yearsQ.data.data) : null)
  const [kopyaDurum, setKopyaDurum] = useState<string | null>(null)
  const gorunum = useGorunumler()
  // Tur 39: tablo görünüm menüsü sayfa görünümlerini üstlenince "⋯ Görünümler" öğesi çizilmez (tek menü)
  const [gorunumUstlenen, setGorunumUstlenen] = useState(0)
  const gorunumSahiplen = useCallback(() => {
    setGorunumUstlenen((n) => n + 1)
    return () => setGorunumUstlenen((n) => n - 1)
  }, [])
  const ustlenildi = gorunumUstlenen > 0
  const { dugme, satir } = useSuzgecCubugu({
    companies,
    companiesPending: companiesQ.isPending,
    companiesError: companiesQ.isError,
    firmaRenk,
    sayfaCipleri,
  })

  async function copyLink() {
    setKopyaDurum((await metniKopyala(window.location.href)) ? 'Bağlantı kopyalandı' : 'Bağlantı kopyalanamadı')
    setTimeout(() => setKopyaDurum(null), 2000)
  }

  const kabukOgeleri: MoreMenuItem[] = [
    ...(ustlenildi ? [] : [{
      key: 'gorunumler',
      label: 'Görünümler',
      icon: 'layers',
      hint: gorunum.ad ?? undefined,
      dot: gorunum.kirli,
      submenu: { title: 'Kayıtlı görünümler', render: gorunum.govde },
    } satisfies MoreMenuItem]),
    { key: 'baglanti', label: 'Bağlantıyı kopyala', icon: 'link', onSelect: () => void copyLink() },
  ]

  const kismiMetin = (m: NonNullable<typeof missing>) =>
    firmaVeriYok.kural ? firmaVeriYok.metin(m) : `kısmi veri · ${firmaVeriYok.metin(m)}`
  const eylemler = (ek: MoreMenuItem[] = []) => (
    <>
      {/* Karşılaştır yalnız YAPILABİLİRKEN görünür (kilitli çip işlevsizdi — Tur 6 H6) */}
      {!cmp.locked && (
        <Chip icon="layers" label="Karşılaştır" title={`Karşılaştır: ${cmp.text}`}>
          <span data-testid="karsilastir">{cmp.text}</span>
        </Chip>
      )}
      {missing !== null && (
        // sıkışık üst çubukta yalnız ikon kalır (ui.css .dui-sikisir); metin araç ipucunda
        <span title={kismiMetin(missing)}>
          <StatusBadge kind="kismi">
            <span className="dui-sikisir">{kismiMetin(missing)}</span>
          </StatusBadge>
        </span>
      )}
      <MoreMenu
        dot={!ustlenildi && gorunum.kirli}
        dotLabel="kaydedilmemiş görünüm değişikliği"
        status={kopyaDurum}
        onOpen={ustlenildi ? undefined : gorunum.ac}
        items={[...ek, ...kabukOgeleri]}
      />
    </>
  )

  const sayfaGorunumu: EkGorunumBolumu = { baslik: 'Sayfa görünümleri · süzgeç', govde: gorunum.govde, kirli: gorunum.kirli, ac: gorunum.ac, sahiplen: gorunumSahiplen }

  return { dugme, satir, eylemler, ekler: gorunum.ekler, sayfaGorunumu }
}

// ── Sayfa satırı eylem yuvası: Tur 52a-D'de ui/PageFrame'e taşındı (PageFrame kabuk bağını kendisi kurar) ──────
export { EylemYuvasiContext, SayfaEylemleri } from '../ui'

// ── Sayfa süzgeci çipi yuvası (Tur 10 T10B2) ──────────────────────────────────────────────────────
interface SayfaCipYuvasi {
  /** `cip` null → kaldır */
  koy: (key: string, cip: SayfaCipi | null) => void
}

export const SayfaCipContext = createContext<SayfaCipYuvasi | null>(null)

/**
 * Sayfanın kart/sekme süzgecini kabuğun "Etkin süzgeç" satırına çip olarak koyar (Mesaj 10: kart süzgeci çipi bulgu
 * satırında DEĞİL, diğer süzgeçlerle aynı satırda; rozet sayar, Temizle kaldırır). `deger` null → çip yok.
 * Kabuk dışında (yalın sayfa testi) yuva yoktur; çağrı etkisizdir.
 */
export function useSayfaCipi(key: string, label: string, deger: string | null, params: string[]) {
  const koy = useContext(SayfaCipContext)?.koy
  const p = params.join(',')
  useLayoutEffect(() => {
    if (!koy || deger === null) return undefined
    koy(key, { key, label, value: deger, params: p.split(',') })
    return () => koy(key, null)
  }, [koy, key, label, deger, p])
}
