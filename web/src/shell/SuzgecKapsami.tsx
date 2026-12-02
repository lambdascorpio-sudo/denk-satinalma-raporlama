import { useMemo, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { useApiGet, useApiGetWithBasis } from '../api/query'
import { useCurrentUser } from '../auth/MeContext'
import { Bilgi, Chip, EmptyResult, ScopeNoteProvider, type ScopeNote } from '../ui'
import { tesisAyrintisi, tesisOzeti, type Kapsam } from '../auth/session'
import { benimSecimi } from './BenimVerilerim'
import { useFilters } from './filters'
import { parseCompanies } from './FilterBar'
import { kapsamCumlesi, kisaListe, parseCount, parseFields, useSuzgecSayimi } from './SuzgecCubugu'
import { secimAnahtari, yazSuzgecler } from './suzgec'

/**
 * Tur 77: tesis yetkisi sayıyı daralttığında sayfa bunu söyler (sayılar sessizce küçülmez). Sunucu yalnız bit gönderir,
 * adet ve tutar yoktur: `kismi` liste satırında, `atanmamis_gizli` liste dayanağında (`tesis_atanmamis_gizli`).
 * `kural`: sunucunun tesis süzgeci dayanak cümlesi (`basis.tesis_suzgeci`). Gösterilecek bilgi yoksa satır açılmaz.
 */
export function TesisNotu({ kismi, kayitKismi, atanmamisGizli, kural }: { kismi?: boolean; kayitKismi?: boolean; atanmamisGizli?: boolean; kural?: string | null }) {
  if (!kismi && !kayitKismi && !atanmamisGizli && !kural) return null
  return (
    <p className="dui-scope-strip dui-scope-strip--warn" role="status" data-testid="tesis-notu">
      {kismi && <span>Bu listede bir kısmı yetkiniz dışında olan kayıtlar var; o satırlar Tesis sütununda işaretli.</span>}
      {kayitKismi && <span>Bu kaydın bir kısmı yetkiniz dışında; kalemler ve tutarlar yalnız yetkili olduğunuz tesislerden.</span>}
      {atanmamisGizli && <span>Tesisi atanmamış kayıtlar yetkiniz dışında; bu listede gösterilmiyor.</span>}
      {kural && <span>Tesis süzgeci: {kural}</span>}
    </p>
  )
}

/**
 * Alan süzgeci aktifken sayfanın çevresi (mesaj7 filtre-gelismis 2 ve 3 → Mesaj 34):
 * - Tur 48-K: ayrı kapsam satırı YOK (karar: içerik aşağı kayıyordu, kapsam çiplerden okunuyor). "Benim verilerim" ve
 *   "Bir satınalmacının gözüyle" kısayolları + kapsam cümlesi/kalem düzeyi (i) süzgeç şeridinde (SuzgecCubugu);
 * - sonuç sayısı süzgeç çubuğunun sağ ucunda (SuzgecCubugu), her KPI ve dayanak süzgeci adlandırır (ScopeNoteProvider);
 * - 0 kayıt: sayfa (ve grafikleri) ÇİZİLMEZ — boşaltan çip ve hangi süzgeç kaldırılınca kaç kayıt geleceği yazılır.
 * Uyarı şeridi YALNIZ sayı dışı bilgi varken çizilir (pano yalan söylemez): uygulanmayan / okunamayan süzgeç, bu
 * sayfanın uygulayamadığı çip (karar 13: tek satır + çipsiz sayı) ve `kismi`.
 */
export function SuzgecKapsami({ children, kismi }: { children: ReactNode; kismi?: string }) {
  const { firma, yil, suzgec, setFirma, setYil } = useFilters()
  const me = useCurrentUser()
  const [, setSp] = useSearchParams()
  const aktif = suzgec.secimler.length > 0
  const sayiQ = useSuzgecSayimi() // çubukla ortak anahtar → tek /count isteği
  const sayi = useMemo(() => parseCount(sayiQ.data), [sayiQ.data])
  const alanlarQ = useApiGet('/api/filters/fields', { query: { company_id: firma ?? undefined, year: yil ?? undefined } }, { enabled: aktif })
  const alanlar = useMemo(() => parseFields(alanlarQ.data), [alanlarQ.data])
  const alanAdi = (a: string) => alanlar.fields.find((f) => f.field === a)?.label ?? alanlar.hidden.find((f) => f.field === a)?.label ?? a.replace(/^alan:/, '')
  const turu = (a: string) => alanlar.fields.find((f) => f.field === a)?.tur ?? 'liste'

  const firmalarQ = useApiGetWithBasis('/api/analytics/companies', undefined, { enabled: aktif && firma !== null })
  const firmaAdi = firma !== null ? (parseCompanies(firmalarQ.data?.data).find((c) => c.id === firma)?.label ?? `Firma #${firma}`) : null
  const cumle = kapsamCumlesi(suzgec.giden, sayi, alanAdi, turu)
  const note: ScopeNote | null = suzgec.giden.length ? { text: cumle } : null

  // Tur 48-K: ayrı kapsam satırı KALKTI — kapsam süzgeç çiplerinden okunur; Benim verilerim / Gözüyle kısayolları ve
  // şeritte görünmeyen bilgi (kalem düzeyi, uygulanamayan çip, kısmi) süzgeç şeridinde (SuzgecCubugu, (i))
  const benimAdlari = me.satinalmaciAdlari ?? []

  const uygulanmayan = suzgec.uygulanmayan.length + suzgec.bozuk.length
  const uygulanamaz = suzgec.uygulanamaz.map((s) => alanAdi(s.alan))
  const uyari = uygulanmayan > 0 || uygulanamaz.length > 0 || (aktif && !!kismi)
  const serit = uyari ? (
    <p className="dui-scope-strip dui-scope-strip--warn" role="status" data-testid="suzgec-serit">
      {uygulanmayan > 0 && <span>{uygulanmayan} süzgeç bu kapsamda yok, uygulanmadı (çizgili çip)</span>}
      {uygulanamaz.length > 0 && (
        <span data-testid="uygulanamaz-satiri">
          Bu sayfa {uygulanamaz.join(', ')} çipini uygulayamaz; sayılar bu çip olmadan
          {suzgec.f.length > 0 && sayi ? `: ${sayi.orders.toLocaleString('tr-TR')} sipariş` : ''}.
        </span>
      )}
      {aktif && kismi && <span>{kismi}</span>}
    </p>
  ) : null

  if (aktif && suzgec.f.length > 0 && sayi && sayi.orders === 0) {
    const firmaMetni = firmaAdi !== null ? ` · Firma = ${firmaAdi}` : ''
    // Boşaltan çip (durumlar "boş"): kaldırılınca kayıt geri gelen ilk alan çipi
    const bosaltan = sayi.without.find((w) => w.kind === 'alan' && w.orders > 0)
    // Tur 46-D (KAPI eki): Benim verilerim + başka bir Satınalmacı süzgeci VE ile birleşir → çoğu zaman kesişim boş
    const benimKesisim =
      suzgec.giden.some((s) => benimSecimi(s, benimAdlari)) &&
      suzgec.giden.some((s) => s.alan === 'satinalmaci' && !benimSecimi(s, benimAdlari))
    return (
      <ScopeNoteProvider note={note}>
        <EmptyResult
          title={`0 kayıt — süzgeç: ${cumle}${firmaMetni}${yil !== null ? ` · Yıl ${yil}` : ''}`}
          reason={
            <>
              {benimKesisim && <span data-testid="benim-kesisim">Benim verilerim ile Satınalmacı süzgeci birlikte — kesişim boş. </span>}
              {bosaltan && (
                <span data-testid="bosaltan-cip">
                  Boşaltan çip: {bosaltan.label}. Diğer çiplerle {bosaltan.orders.toLocaleString('tr-TR')} sipariş var.{' '}
                </span>
              )}
              Grafik çizilmez; boş grafik “sıfır” gibi okunurdu. Bir süzgeci kaldırınca gelecek kayıt sayısı:
            </>
          }
          actions={sayi.without.map((w) => ({
            key: `${w.kind}-${w.field}`,
            label: `${w.kind === 'alan' ? `${w.label} süzgecini` : w.kind === 'firma' ? 'Firma süzgecini' : 'Yıl süzgecini'} kaldır`,
            count: w.orders,
            unit: 'sipariş',
            onClick: () => {
              // sayı tesis süzgeciyle hesaplandı: tesis düşerse düğmenin vaat ettiği sayı gelmez
              if (w.kind === 'firma') setFirma(null, { tesisKalsin: true })
              else if (w.kind === 'yil') setYil(null)
              else
                setSp((prev) => {
                  const kalan = suzgec.secimler.filter((s) => s.alan !== w.field).map(secimAnahtari)
                  const next = yazSuzgecler(prev, suzgec.secimler.filter((s) => kalan.includes(secimAnahtari(s))))
                  for (const b of suzgec.bozuk) next.append('f', b)
                  return next
                })
            },
          }))}
        />
      </ScopeNoteProvider>
    )
  }

  // Ağaç biçimi süzgeç açılıp kapanınca DEĞİŞMEZ: sayfa yeniden kurulmaz (sıralama, sekme gibi yerel durum kalır)
  return (
    <ScopeNoteProvider note={note}>
      {serit}
      {children}
    </ScopeNoteProvider>
  )
}

/**
 * Tur 47-M (karar 2026-10-12 "atadığım kullanıcılarda tüm firmalar, sipariş tipleri tek tek listeleniyor; süzgeç kısmı çok
 * yer kapladı, tıklayınca ekran genişliyor"): profil kapsamı çipinin KISA metni — firma ve sipariş tipi en çok iki değer
 * adıyla, fazlası sayı ("6 firma · 4 sipariş tipi"); ek kurallar "+N kural". Tam liste (i) içinde (değişmedi).
 */
export function kapsamOzeti(k: Kapsam | null | undefined): string | null {
  if (!k) return null
  const parca: string[] = []
  if (!k.tumFirmalar) parca.push(k.firmalar.length ? kisaListe(k.firmalar.map((f) => f.kod ?? f.ad ?? `#${f.id}`), 'firma') : 'hiçbir firma')
  const tesis = tesisOzeti(k)
  if (tesis) parca.push(tesis)
  if (!k.tumSiparisTipleri) parca.push(kisaListe(k.siparisTipleri, 'sipariş tipi'))
  if (k.ekKurallar.length)
    parca.push(parca.length ? `+${k.ekKurallar.length} kural` : k.ekKurallar.map((r) => `${r.label}: ${kisaListe(r.values.map((v) => v.label), 'değer')}`).join(' · '))
  return parca.length ? parca.join(' · ') : null
}

/**
 * Kilitli "Kapsam: …" çipi (m22-etki A) — üst çubukta süzgeç düğmesinin yanında. Tur 47-M kök neden: eski çip tüm firma
 * kodlarını + sipariş tiplerini `.dui-chip` (white-space: nowrap) içinde yazıyordu; üst çubuk sonundaki öğeler
 * `flex-shrink: 0` (yalnız `.dui-truncate` zinciri daralır) olduğundan çip daralamadı → üst çubuk pencereden geniş, sayfa
 * yatay kaydı. Şimdi: kısa metin + metin `.dui-truncate` (çubuk sığmazsa "…" ile kısalır, tam metin title'da); etiket düz
 * yazı (sayı yazısı `dui-num` yalnız sayıda değil, tüm metinde idi — hizası/ yazı tipi karışık görünüyordu).
 */
export function KapsamOzetCipi() {
  const me = useCurrentUser()
  if (me.kapsamKisitli !== true) return null
  const k = me.kapsam
  const metin = kapsamOzeti(k) ?? 'kısıtlı'
  const firmaTam = k && !k.tumFirmalar ? (k.firmalar.length ? k.firmalar.map((f) => [f.kod, f.ad].filter(Boolean).join(' · ')).join(', ') : 'hiçbir firma') : null
  const tesisTam = k ? tesisAyrintisi(k) : null
  const tipTam = k && !k.tumSiparisTipleri ? k.siparisTipleri.join(', ') : null
  return (
    <span className="dui-chip-lock shell-kapsam" data-testid="kapsam-cipi">
      <Chip icon="lock" active>
        <span className="dui-hide-narrow">Kapsam:</span>
        <span className="dui-chip-lock__text dui-truncate" data-testid="kapsam-metni" title={`Kapsam: ${metin} — profilinizden gelir`}>
          {metin}
        </span>
      </Chip>
      <Bilgi label="Kapsam: ayrıntı" title="Kapsam" align="end" testId="kapsam-bilgi">
        <span className="dui-stack">
          {me.profil?.ad && <span>Profiliniz: {me.profil.ad}.</span>}
          {firmaTam !== null && <span>Firma: {firmaTam}</span>}
          {tesisTam !== null && <span>Tesis: {tesisTam}</span>}
          {tipTam !== null && <span>Sipariş tipi: {tipTam}</span>}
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
