/**
 * Tur 41 — Mesaj 31 "Rapor sihirbazı": 6 adım, raporun cümlesi (imza an), ilerleme rayı, Atla varsayılanı, canlı satır
 * sayısı. Sihirbaz ve Gelişmiş görünüm AYNI rapor nesnesini (`Tanim`) düzenler — sayfa (RaporOlusturucuPage) nesneyi,
 * sonucu, eylem çubuğunu (Mesaj 39: Excel · PDF │ Paylaş · Zamanla │ Kaydet · Düzenle │ Yıldız) ve önizleme tablosunu
 * verir; burada yalnız adımlar.
 * Ekran kelimeleri sade (sihirbaz.ts YASAK_KELIMELER — vitest tarar). Yetki = yokluk: katalogda olmayan tür/sayı/ayırım
 * burada da yoktur.
 */
import { useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useApiGet, useApiGetWithBasis } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import {
  Button,
  ChoiceCard,
  DateRange,
  EmptyState,
  Dialog,
  Icon,
  ErrorState,
  ChoiceTile,
  Field,
  MQ_PHONE,
  MQ_TABLET_DOWN,
  NoticeCard,
  Segmented,
  Select,
  SentenceLine,
  TekSatirMetin,
  TextInput,
  WizardBar,
  WizardChip,
  WizardSecim,
  WizardProgress,
  WizardQuestion,
  WizardRail,
  WizardStrip,
  fmtInt,
  useDengesizSatir,
  useMedia,
  type WizardStep,
} from '../../ui'
import { kutuphaneAra, motorTanimi, type HazirOzet, type Konu } from './hazir'
import { suzgecEtiketleri, tesisSuzgeciVar } from './paylasim'
import { useTesisListesi } from '../../shell/filters'
import {
  ADIMLAR,
  DONEM_ADI,
  GRAFIK_ADI,
  GRAFIK_TURLERI,
  AYIRIM_EN_COK,
  KARS_ADI,
  TABAN_KART,
  TABAN_SIRASI,
  adimOzeti,
  aralikMetni,
  birimliNedeni,
  birimliSecili,
  atlaVarsayilani,
  cumleParcalari,
  donemKodu,
  gelismisAyarlar,
  genisDonem,
  gorunumu,
  hazirDonemler,
  karsKipi,
  karsKur,
  kilitAdi,
  kilitNedeni,
  nedeneGore,
  olcuKarti,
  sadeHata,
  secilemeyenler,
  sinirli,
  tarifMetni,
  type AdimNo,
  type DonemKodu,
  type KarsKip,
} from './sihirbaz'
import { birimliOlcu, fmtOlcu, sonucOku, suzgecMetni, tabanDegistir, tabanSecenekleri, tanimJson, varsayilanOlcu, type Aralik, type Katalog, type OlcuBirimi, type Sonuc, type Taban, type Tanim } from './veri'
import { VERI_YOK } from '../../lib/kisaltmalar'

export interface SihirbazOzellik {
  k: Katalog
  tanim: Tanim
  set: (t: Tanim) => void
  sz: { firma: number | null; yil: number | null; f: string[] }
  setFirma: (v: number | null) => void
  sonuc: Sonuc | null
  /** istek sürüyor (tanım değişti, yeni sonuç bekleniyor): eski sayı GÖSTERİLMEZ */
  hesaplaniyor: boolean
  hata: unknown
  yenile: () => void
  adim: AdimNo
  setAdim: (n: AdimNo) => void
  cevap: ReadonlySet<number>
  atlanan: ReadonlySet<number>
  cevapla: (n: number, atlandi?: boolean) => void
  konular: Konu[]
  /** başlangıç sorusu (hazır sorudan geldiyse) */
  soru: string | null
  onSoru: (r: HazirOzet) => void
  onKendim: () => void
  onGelismis: () => void
  onBitir: () => void
  /** kabuk adresinin (yıl, firma, süzgeç) korunacağı arama metni */
  arama: string
  /** adım 6: önizleme tablosu, grafik, Dayanak (sayfanın ortak bileşeni) */
  onizleme: ReactNode
}

/** Tur 79: tesis türünde negatif anahtarlı satır tesis değil, firmanın "Tesis atanmamış" kovasıdır; tesis sayısına girmez. `null`:
 * sonucun yalnız bir parçası elde (sayfalı), kova sayılamaz. */
export function tesisSayimi(s: Sonuc): { tesis: number; kova: number } | null {
  const yaprak = s.satirlar.filter((r) => r.tur === 'satir')
  const toplam = s.toplam.satir
  if (toplam === null || yaprak.length < toplam) return null
  const kova = yaprak.filter((r) => typeof r.anahtar === 'number' && r.anahtar < 0).length
  return { tesis: toplam - kova, kova }
}
const kovaNotu = (kova: number) => `${fmtInt(kova)} firmada tesis atanmamış`

/** Canlı sayı satırı (karar 8 sözleşmesi): satır = raporun satırı, kalem ve sipariş = dayanak. */
/** Tur 86: telefon alt çubuğunda sayılar kalır, ön ek düşer ("3 firma · 1.250 kalem"). */
export function canliKisa(metin: string): string {
  return metin.replace(/^(Bu seçimle|Erişiminizde) /, '')
}

export function canliSayi(s: Sonuc | null, taban: Taban, adim: AdimNo, gruplu = false): string {
  if (!s) return '—'
  if (s.kapsamDisi) return 'Veri yetkiniz bu kayıtları kapsamıyor'
  const n = (v: number | null | undefined) => fmtInt(v ?? null) ?? '—'
  if (adim === 1) return s.kayitBirimi === 'kalem' ? `Erişiminizde ${n(s.toplam.kalem)} kalem · ${n(s.toplam.siparis)} sipariş` : '—'
  // Tesis türünde kova tesis değildir: sayım çıkmıyorsa (sayfalı sonuç) ad da "satır" kalır
  const sayim = taban === 'tesis' && !gruplu ? tesisSayimi(s) : null
  const satirSayisi = taban === 'tesis' && !gruplu && !sayim
  const birim = gruplu || satirSayisi ? 'satır' : TABAN_KART[taban].birim // ayırım seçiliyken satır o nesne değildir: 5.056 satır "5.056 tesis" yazılmaz
  if (s.kayitBirimi === 'teklif') return `Bu seçimle ${n(s.toplam.satir)} ${birim}`
  if (s.kayitBirimi === 'talep') return `Bu seçimle ${n(s.toplam.satir)} ${birim}`
  const p = [`Bu seçimle ${n(sayim ? sayim.tesis : s.toplam.satir)} ${birim}`]
  if (sayim && sayim.kova > 0) p.push(kovaNotu(sayim.kova))
  if (taban !== 'kalem') p.push(`${n(s.toplam.kalem)} kalem`)
  if (taban !== 'siparis' && s.toplam.siparis !== null) p.push(`${n(s.toplam.siparis)} sipariş`)
  return p.join(' · ')
}

// ── Adım 1 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
function SoruSatiri({ r, k, onSoru, arama }: { r: HazirOzet; k: Katalog; onSoru: (r: HazirOzet) => void; arama: string }) {
  const t = r.motor ? motorTanimi(r.motor) : null
  if (t && !r.kilit)
    return (
      <li>
        <WizardQuestion question={r.soru} recipe={tarifMetni(t, k)} onSelect={() => onSoru(r)} />
      </li>
    )
  return (
    <li>
      <Link className="dui-wiz__soru-satir" to={{ pathname: `/raporlar/hazir/${encodeURIComponent(r.id)}`, search: arama }}>
        <span>{r.soru}</span>
        {r.kilit ? <span className="dui-wiz__kilit">{r.kilit}</span> : <span className="dui-wiz__hazir" title={`Hazır sayfa · ${r.aciklama}`}>Hazır sayfa · {r.aciklama}</span>}
      </Link>
    </li>
  )
}

function Adim1({ p, telefon }: { p: SihirbazOzellik; telefon: boolean }) {
  const [q, setQ] = useState('')
  const konular = useMemo(() => kutuphaneAra(p.konular, q), [p.konular, q])
  const tum = p.konular.flatMap((x) => x.raporlar)
  const sik = [...tum.filter((r) => r.motor && !r.kilit), ...tum.filter((r) => !r.motor || r.kilit)].slice(0, 6)
  // Tur 86: telefonda içerik üstünde en çok iki kontrol — "Kendim kurayım" hazır soruların altına iner
  const kendim = (
    <ChoiceCard title="Kendim kurayım" desc="Boş sayfadan: neyin raporu, hangi dönem, hangi sayılar. Beş kısa soru." selected={false} onSelect={p.onKendim} testId="sihirbaz-kendim">
      <span className="dui-wiz__tarif">Başla</span>
    </ChoiceCard>
  )
  return (
    <>
      <div className="dui-wiz__grid">
        <TextInput type="search" aria-label="Soru ara" placeholder={telefon ? 'Ara · örn. nakliye, vade' : 'Ara · örn. nakliye, vade, en büyük tedarikçi'} title={telefon ? 'Ara · örn. nakliye, vade, en büyük tedarikçi' : undefined} value={q} onChange={(e) => setQ(e.currentTarget.value)} />
      </div>
      {!telefon && kendim}
      {!q && sik.length > 0 && (
        <section className="dui-wiz__bolum" aria-label="Sık sorulanlar">
          <h3 className="dui-wiz__bolum-baslik">Sık sorulanlar</h3>
          <ul className="dui-wiz__soru-liste">
            {sik.map((r) => (
              <SoruSatiri key={r.id} r={r} k={p.k} onSoru={p.onSoru} arama={p.arama} />
            ))}
          </ul>
          {!telefon && (
            <TekSatirMetin as="p" className="muted" baslik="Satır renkleri">
              Yeşil satır: sorunun tarifi; açılır, adım adım değiştirirsin. Gri satır: hazır sayfa olarak açılır.
            </TekSatirMetin>
          )}
        </section>
      )}
      {telefon && kendim}
      <section className="dui-wiz__bolum" aria-label="Tüm sorular">
        <h3 className="dui-wiz__bolum-baslik">
          Tüm sorular · <span className="dui-num">{fmtInt(tum.length)}</span> · <span className="dui-num">{fmtInt(p.konular.length)}</span> konu
        </h3>
        {konular.length === 0 && <p className="muted">Bu aramayla soru yok.</p>}
        <div className="dui-wiz__konular dui-doseme">
          {konular.map((kn) =>
            telefon && !q ? (
              <details key={kn.anahtar} className="dui-wiz__kutu">
                <summary>
                  {kn.ad} <span className="dui-num muted">{kn.raporlar.length}</span>
                </summary>
                <ul className="dui-wiz__soru-liste">
                  {kn.raporlar.map((r) => (
                    <SoruSatiri key={r.id} r={r} k={p.k} onSoru={p.onSoru} arama={p.arama} />
                  ))}
                </ul>
              </details>
            ) : (
              <section key={kn.anahtar} className="dui-wiz__kutu" aria-label={kn.ad}>
                <h4 className="dui-wiz__bolum-baslik">
                  {kn.ad} <span className="dui-num muted">{kn.raporlar.length}</span>
                </h4>
                <ul className="dui-wiz__soru-liste">
                  {kn.raporlar.map((r) => (
                    <SoruSatiri key={r.id} r={r} k={p.k} onSoru={p.onSoru} arama={p.arama} />
                  ))}
                </ul>
              </section>
            ),
          )}
        </div>
      </section>
    </>
  )
}

// ── Adım 2 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
function TurKarti({ taban, p, onSec }: { taban: Taban; p: SihirbazOzellik; onSec: (t: Taban) => void }) {
  const kart = TABAN_KART[taban]
  const kd = p.k.tabanlar.find((x) => x.key === taban)?.kapsamDisi ?? null
  // kartın kendi sayısı ve 3 satırlık örneği: aynı dönem/firma ile, türün varsayılan sayısıyla (yalnız 3 satır)
  const json = useMemo(() => {
    const t: Tanim = tabanDegistir({ ...p.tanim, gruplar: [], pivot: null, karsilastirma: null, grafik: null, limit: undefined }, taban, p.k)
    const v = varsayilanOlcu(taban)
    // Tesis türü kova sayımı için bütün satırı alır (satır = tesis + firma kovası, az sayıda); örnek yine ilk 3 satır
    const ust = taban === 'tesis' ? {} : { limit: 3 }
    return JSON.stringify({ ...JSON.parse(tanimJson({ ...t, olculer: [v], siralama: { alan: `olcu:${v}`, yon: 'azalan' } }, p.sz)), ...ust })
  }, [p.tanim, p.k, p.sz, taban])
  const q = useApiGet('/api/raporlar/calistir', { query: { tanim: json } }, { enabled: !kd })
  const s = useMemo(() => sonucOku(q.data), [q.data])
  const ornek = (s?.satirlar ?? [])
    .filter((r) => r.tur === 'satir')
    .slice(0, 3)
    .map((r, i) => {
      const ad = s?.sutunlar
        .filter((c) => c.tur === 'text')
        .slice(0, 2)
        .map((c) => r.hucreler[c.key])
        .filter((x) => x !== null && x !== undefined && x !== '')
        .join(' · ')
      const m = s?.olculer[0]
      return { key: String(i), label: ad || r.etiket, value: m ? fmtOlcu(r.degerler[m.key], m.bicim) : undefined }
    })
  const sayim = taban === 'tesis' && s ? tesisSayimi(s) : null
  const kovaSatiri = !kd && !q.isFetching && sayim && sayim.kova > 0 ? kovaNotu(sayim.kova) : null
  const sayi = kd ? 'sayı yok' : q.isFetching ? 'hesaplanıyor' : !s ? '—' : taban === 'tesis' && !sayim ? `${fmtInt(s.toplam.satir) ?? '—'} satır` : `${fmtInt(sayim ? sayim.tesis : s.toplam.satir) ?? '—'} ${kart.birim}`
  return (
    <ChoiceCard
      title={kart.ad}
      desc={kd ? 'Veri yetkiniz bu kayıtları kapsamıyor.' : kart.cumle}
      sample={kd ? undefined : ornek}
      note={kovaSatiri ? [kart.sinir, kovaSatiri].filter(Boolean).join(' · ') : kart.sinir}
      count={sayi}
      selected={p.tanim.taban === taban && p.cevap.has(2)}
      onSelect={() => onSec(taban)}
      testId={`sihirbaz-tur-${taban}`}
    />
  )
}

function Adim2({ p, telefon }: { p: SihirbazOzellik; telefon: boolean }) {
  const acik = TABAN_SIRASI.filter((t) => p.k.tabanlar.some((x) => x.key === t && !x.kilitli))
  const sec = (t: Taban) => {
    p.set(t === p.tanim.taban ? p.tanim : tabanDegistir(p.tanim, t, p.k))
    p.cevapla(2)
    if (telefon) p.setAdim(3) // karar 6: telefonda kart seçimi bir sonraki adıma geçer
  }
  return (
    <>
      <p className="dui-wiz__lead">Raporun her satırı ne olsun? Kartı seçince sayılar o kayıtlardan.</p>
      <div className="dui-wiz__grid" role="radiogroup" aria-label="Neyin raporu?">
        {acik.map((t) => (
          <TurKarti key={t} taban={t} p={p} onSec={sec} />
        ))}
      </div>
    </>
  )
}

// ── Adım 3 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
function OzelAralik({ deger, onDegis, ad }: { deger: Aralik | null; onDegis: (a: Aralik) => void; ad: string }) {
  return (
    <div className="dui-wiz__chips">
      <DateRange value={deger} onChange={(a) => a && onDegis(a)} onek={ad} bosEtiket={`${ad} seç`} aciklama="İki uç da dahil." testId={`sihirbaz-aralik-${ad === 'Dönem' ? 'donem' : 'kars'}`} />
    </div>
  )
}

function Daralt({ p }: { p: SihirbazOzellik }) {
  const [sp, setSp] = useSearchParams()
  const firmaQ = useApiGetWithBasis('/api/analytics/companies')
  const firmalar = useMemo(() => {
    const d = (firmaQ.data as { data?: unknown } | undefined)?.data
    return Array.isArray(d) ? (d as { id?: unknown; name?: unknown; code?: unknown }[]).filter((x) => typeof x.id === 'number' && typeof x.name === 'string') : []
  }, [firmaQ.data])
  const dar = sinirli(p.tanim.taban)
  const secili = firmalar.find((x) => x.id === p.sz.firma)
  // Tur 77: teklif ve talep tesis süzgecini alır (`tanimJson`), öteki alan çipleri gitmez. Çip tesis adını yazar; liste
  // gelmeden ya da okunamazsa ad yerine "tesis süzgeci" (süzgeç yine uygulanıyor), kapı kapalıysa tesisten söz edilmez.
  const tesisListe = useTesisListesi(null, null, dar || tesisSuzgeciVar(p.sz.f))
  const cipler = p.sz.f.flatMap((f) => suzgecEtiketleri([f], tesisListe.yuklendi ? tesisListe : { acik: true, tesisler: [] }).map((ad) => ({ f, ad })))
  const uygulanan = dar ? cipler.filter((c) => tesisSuzgeciVar([c.f])) : cipler
  const ozet = `${secili ? `${secili.code ? `${String(secili.code)} · ` : ''}${String(secili.name)}` : `Tüm firmalar · ${fmtInt(firmalar.length) ?? '—'}`} · ${uygulanan.length ? `${uygulanan.length} alan` : 'alan yok'}`
  const alanKaldir = (f: string) => {
    const q = new URLSearchParams(sp)
    const kalan = q.getAll('f').filter((x) => x !== f)
    q.delete('f')
    kalan.forEach((x) => q.append('f', x))
    setSp(q, { replace: true })
  }
  return (
    <details className="dui-wiz__kutu" data-testid="sihirbaz-daralt">
      <summary>
        <strong>Daralt</strong> <span className="muted">isteğe bağlı · {ozet}</span>
      </summary>
      <div className="dui-wiz__bolum">
        <Field label="Firma">
          <Select
            aria-label="Firma ile daralt"
            options={[{ value: '', label: `Tüm firmalar (${fmtInt(firmalar.length) ?? '—'})` }, ...firmalar.map((x) => ({ value: String(x.id), label: `${x.code ? `${String(x.code)} · ` : ''}${String(x.name)}` }))]}
            value={p.sz.firma === null ? '' : String(p.sz.firma)}
            onChange={(e) => p.setFirma(e.currentTarget.value ? Number(e.currentTarget.value) : null)}
          />
        </Field>
        {dar ? (
          <p className="muted">
            {tesisListe.acik
              ? `${TABAN_KART[p.tanim.taban].ad} firma ve tesis ile daraltılır; sayfadaki öteki alan çipleri bu türe uygulanmaz.`
              : `${TABAN_KART[p.tanim.taban].ad} yalnız firma ile daraltılır; sayfadaki alan çipleri bu türe uygulanmaz.`}
          </p>
        ) : (
          <>
            <div className="dui-wiz__chips" aria-label="Alan çipleri">
              {cipler.length === 0 && <span className="muted">Alan çipi yok.</span>}
              {cipler.map(({ f, ad }) => (
                <WizardChip key={f} onClick={() => alanKaldir(f)} label={`${ad} çipini kaldır`}>
                  {ad.split('|').join(', ')} ×
                </WizardChip>
              ))}
            </div>
            <p className="muted dui-wiz__not-uzun">Alan eklemek için sayfanın Süzgeç çubuğunu kullanın; çipler burada da geçerlidir.</p>
          </>
        )}
        <p className="muted">Sayılar yetkinizdeki {fmtInt(firmalar.length) ?? '—'} firmadan.</p>
      </div>
    </details>
  )
}

function Adim3({ p }: { p: SihirbazOzellik }) {
  const bugun = useMemo(() => new Date(), [])
  const t = p.tanim
  const hazir = hazirDonemler(bugun)
  const kod = donemKodu(t.donem, bugun)
  const [ozel, setOzel] = useState(kod === 'ozel')
  const kip = karsKipi(t)
  const dar = sinirli(t.taban)
  const birimli = birimliSecili(t, p.k)
  const donemSec = (dk: DonemKodu) => {
    p.cevapla(3)
    if (dk === 'ozel') {
      setOzel(true)
      return
    }
    setOzel(false)
    const a = hazir.find((x) => x.kod === dk)?.aralik ?? null
    p.set({ ...t, donem: a, karsilastirma: a && kip ? karsKur(kip, a, t.karsilastirma?.c1) : null })
  }
  const donemYaz = (a: Aralik) => {
    p.cevapla(3)
    p.set({ ...t, donem: a, karsilastirma: kip ? karsKur(kip, a, t.karsilastirma?.c1) : null })
  }
  const karsAc = (acik: boolean) => {
    p.cevapla(3)
    if (!acik) return p.set({ ...t, karsilastirma: null })
    const bu = t.donem ?? hazir.find((x) => x.kod === 'ytd')?.aralik ?? null
    if (bu) p.set({ ...t, donem: bu, karsilastirma: karsKur('gecen_yil', bu) })
  }
  const kipSec = (k: KarsKip) => {
    p.cevapla(3)
    if (t.donem) p.set({ ...t, karsilastirma: karsKur(k, t.donem, t.karsilastirma?.c1) })
  }
  const ks = p.sonuc?.karsilastirma
  const deger = (v: number | null | undefined) => (ks ? fmtOlcu(v ?? null, ks.olcu.bicim) : '')
  return (
    <>
      <section className="dui-wiz__bolum" aria-label="Hazır dönemler">
        <h3 className="dui-wiz__bolum-baslik">Hazır dönemler</h3>
        {/* Tur 86-he: telefonda 9 çip dört satır kaplıyordu → "Dönem: Tüm dönem ▾" tek satır, seçenekler alt sayfada */}
        <WizardSecim
          ad="Dönem"
          testId="sihirbaz-donem"
          secenekler={[...hazir.map((h) => h.kod), 'ozel' as const].map((dk) => ({ value: dk, label: DONEM_ADI[dk] }))}
          deger={ozel ? 'ozel' : kod}
          onSec={(v) => donemSec(v as DonemKodu)}
        />
        {ozel && <OzelAralik key={t.donem ? `${t.donem.bas}/${t.donem.bit}` : 'bos'} deger={t.donem ?? null} onDegis={donemYaz} ad="Dönem" />}
        <p className="muted" data-testid="sihirbaz-donem-notu">
          {t.donem ? aralikMetni(t.donem) : ''}
          <span className="dui-wiz__not-uzun">
            {t.donem ? ' · ' : ''}Tarih: {TABAN_KART[t.taban].tarih}. GG.AA.YYYY, iki uç dahil. Burada seçtiğin dönem, sayfanın Yıl süzgecinin yerine geçer.
          </span>
        </p>
      </section>
      <section className={`dui-wiz__bolum dui-wiz__kutu${t.karsilastirma ? '' : ' dui-wiz__kars--kapali'}`} aria-label="Karşılaştır">
        <div className="dui-wiz__kars-bas">
          <h3 className="dui-wiz__bolum-baslik">
            Karşılaştır <span className="muted">isteğe bağlı</span>
          </h3>
          {!(dar || birimli.length > 0) && (
            <Segmented
              label="Karşılaştır"
              options={[
                { value: 'kapali', label: 'Kapalı' },
                { value: 'acik', label: 'Açık' },
              ]}
              value={t.karsilastirma ? 'acik' : 'kapali'}
              onChange={(v) => karsAc(v === 'acik')}
            />
          )}
        </div>
        {dar || birimli.length > 0 ? (
          <p className="muted" data-testid="sihirbaz-kars-kapali">
            {dar ? TABAN_KART[t.taban].sinir : birimliNedeni(birimli, 'karşılaştırma')}
          </p>
        ) : (
          <>
            {t.karsilastirma && t.donem && (
              <>
                <WizardSecim
                  ad="Kıyas"
                  testId="sihirbaz-kars-kip"
                  secenekler={(['onceki', 'gecen_yil', 'aralik'] as const).map((k) => ({ value: k, label: KARS_ADI[k], ek: k === 'aralik' ? 'iki tarih seçersin' : aralikMetni(karsKur(k, t.donem as Aralik).c1, ' – ') }))}
                  deger={kip ?? ''}
                  onSec={(v) => kipSec(v as KarsKip)}
                />
                {kip === 'aralik' && (
                  <OzelAralik
                    key={`${t.karsilastirma.c1.bas}/${t.karsilastirma.c1.bit}`}
                    deger={t.karsilastirma.c1}
                    onDegis={(a) => t.karsilastirma && p.set({ ...t, karsilastirma: { ...t.karsilastirma, c1: a } })}
                    ad="Önceki dönem"
                  />
                )}
                <p data-testid="sihirbaz-kars-ozet">
                  Önceki dönem <span className="dui-num">{aralikMetni(t.karsilastirma.c1, ' – ')}</span> {ks && !p.hesaplaniyor ? <span className="dui-num">{deger(ks.toplam.c1)}</span> : null} · Bu dönem{' '}
                  <span className="dui-num">{aralikMetni(t.karsilastirma.c2, ' – ')}</span> {ks && !p.hesaplaniyor ? <span className="dui-num">{deger(ks.toplam.c2)}</span> : null}
                </p>
                <p className="muted">Fark = Bu − Önceki.<span className="dui-wiz__not-uzun"> Her dönem kendi dayanağıyla sayılır.</span></p>
              </>
            )}
            {!t.donem && <p className="muted dui-wiz__kars-not">Karşılaştırma açılınca dönem Yılbaşından bugüne olur.</p>}
          </>
        )}
      </section>
      <Daralt p={p} />
    </>
  )
}

/** Tur 63-E EK-2: sihirbaz özeti / örnek değer — değer yoksa YALNIZ "veri yok"; neden ipucunda (`title`), makine kodu
 *  `data-neden`de (önizleme tablosunun `olcuHucre` deseni; o dosya bu dosyayı içe aktardığı için burada eşi). */
export function olcuOzeti(v: number | null | undefined, bicim: string | null, birim?: OlcuBirimi | null): ReactNode {
  if ((v === null || v === undefined) && birim?.neden && birim.neden !== VERI_YOK)
    return (
      <span title={birim.neden} data-neden={birim.kod ?? ''}>
        {VERI_YOK}
      </span>
    )
  return fmtOlcu(v, bicim, birim)
}

// ── Adım 4 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
function useOrnekDegerler(p: SihirbazOzellik, keys: string[]): Map<string, ReactNode> {
  // Tur 49-Q: sayı sınırı kalktı (sunucu tabanın tüm sayılarını tek sorguda alır) — eskiden 4'lük 3 parça, 12 üstü örneksizdi
  const tanim = keys.length
    ? JSON.stringify({
        ...JSON.parse(tanimJson({ ...p.tanim, gruplar: [], pivot: null, karsilastirma: null, olculer: keys, siralama: { alan: `olcu:${keys[0]}`, yon: 'azalan' } }, p.sz)),
        limit: 1,
      })
    : ''
  const q = useApiGet('/api/raporlar/calistir', { query: { tanim } }, { enabled: keys.length > 0 })
  return useMemo(() => {
    const m = new Map<string, ReactNode>()
    if (q.isFetching) return m
    const s = sonucOku(q.data)
    s?.olculer.forEach((o) => m.set(o.key, olcuOzeti(s.toplam.degerler[o.key], o.bicim, s.toplam.birimler[o.key])))
    return m
  }, [q])
}

function Adim4({ p }: { p: SihirbazOzellik }) {
  const t = p.tanim
  const sec = tabanSecenekleri(p.k, t.taban).olculer
  const acik = sec.filter((o) => !o.kilitli)
  const kilitli = sec.filter((o) => o.kilitli)
  const yok = nedeneGore(secilemeyenler(p.k, t.taban, 'olcu'))
  const ornek = useOrnekDegerler(
    p,
    acik.map((o) => o.key),
  )
  const degis = (key: string) => {
    p.cevapla(4)
    const var_ = t.olculer.includes(key)
    const o = var_ ? t.olculer.filter((x) => x !== key) : [...t.olculer, key]
    if (!o.length) return
    const alan = t.siralama.alan.startsWith('olcu:') && !o.includes(t.siralama.alan.slice(5)) ? `olcu:${o[0]}` : t.siralama.alan
    const pivot = t.pivot && !o.includes(t.pivot.deger) ? { ...t.pivot, deger: o[0] as string } : t.pivot
    p.set({ ...t, olculer: o, siralama: { ...t.siralama, alan }, pivot })
  }
  return (
    <>
      {/* Tur 63-G2: tek satır (telefonda 2 satıra sarılıyordu); canlı sayı başta kalır, cümlenin tamamı (i) ipucunda */}
      <TekSatirMetin as="p" className="dui-wiz__lead" baslik="Sayı seçimi">
        <span className="dui-num">{t.olculer.length} / {acik.length}</span> seçildi<span className="dui-wiz__not-uzun"> · İstediğin kadar sayı seç. Her biri tabloda bir sütun olur; örnek değerler bu seçimden.</span>
      </TekSatirMetin>
      <div className="dui-wiz__grid dui-wiz__grid--sayi" aria-label="Sayılar">
        {acik.map((o) => {
          const kart = olcuKarti(o.key, o.title)
          const secili = t.olculer.includes(o.key)
          const engel = !secili && birimliOlcu(o.key, o.bicim) && (t.karsilastirma !== null || t.pivot !== null)
          return (
            <ChoiceTile
              key={o.key}
              title={kart.ad}
              desc={engel ? `${kart.anlam} · karşılaştırma ya da çapraz tablo açıkken seçilemez` : kart.anlam}
              value={ornek.get(o.key) ?? (p.hesaplaniyor ? 'hesaplanıyor' : undefined)}
              checked={secili}
              disabled={engel}
              onToggle={() => degis(o.key)}
              testId={`sihirbaz-sayi-${o.key}`}
            />
          )
        })}
      </div>
      {kilitli.length > 0 && (
        <section className="dui-wiz__bolum" aria-label="Henüz hesaplanmıyor">
          <h3 className="dui-wiz__bolum-baslik">Henüz hesaplanmıyor</h3>
          <div className="dui-wiz__grid dui-wiz__grid--sayi">
            {kilitli.map((o) => (
              <ChoiceTile key={o.key} title={kilitAdi(o.title)} desc={`Henüz hesaplanmıyor · ${kilitNedeni(o.key)}`} checked={false} disabled onToggle={() => undefined} />
            ))}
          </div>
        </section>
      )}
      {yok.length > 0 && (
        <section className="dui-wiz__bolum" aria-label="Bu raporda seçilemeyen sayılar" data-testid="sihirbaz-sayi-secilemeyen">
          <h3 className="dui-wiz__bolum-baslik">Bu raporda seçilemeyen sayılar</h3>
          {yok.map((g) => (
            <div key={g.neden} className="dui-wiz__bolum">
              <p className="muted">{g.neden}</p>
              <div className="dui-wiz__grid dui-wiz__grid--sayi">
                {g.ogeler.map((o) => (
                  <ChoiceTile key={o.key} title={olcuKarti(o.key, o.title).ad} checked={false} disabled onToggle={() => undefined} testId={`sihirbaz-sayi-yok-${o.key}`} />
                ))}
              </div>
            </div>
          ))}
        </section>
      )}
    </>
  )
}

// ── Adım 5 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
function Ayirim({ p, sira }: { p: SihirbazOzellik; sira: number }) {
  const t = p.tanim
  const boy = tabanSecenekleri(p.k, t.taban).boyutlar
  const standart = boy.filter((b) => !b.kaynak || b.kaynak === 'standart')
  const diger = boy.filter((b) => b.kaynak && b.kaynak !== 'standart')
  const deger = t.gruplar[sira] ?? ''
  const yaz = (v: string) => {
    p.cevapla(5)
    const g = [...t.gruplar]
    if (!v) g.splice(sira)
    else g[sira] = v
    p.set({ ...t, gruplar: g.filter((x, j) => x && g.indexOf(x) === j) })
  }
  // başka sırada seçili ayırım bu sırada yeniden seçilemez (sunucu: aynı ayırımla iki kez 400)
  const haric = new Set(t.gruplar.filter((_, j) => j !== sira))
  const ad = `${sira + 1}. ayırım`
  return (
    <div className="dui-wiz__bolum">
      <span className="muted dui-wiz__secim-ad">{ad}</span>
      <WizardSecim
        ad={ad}
        testId={`sihirbaz-ayirim-${sira + 1}`}
        secenekler={[{ value: '', label: 'Ayırma' }, ...standart.filter((b) => !haric.has(b.key)).map((b) => ({ value: b.key, label: b.title }))]}
        deger={deger}
        onSec={yaz}
      />
      {diger.length > 0 && (
        <Field label={`Dosyanızdaki diğer alanlar · ${diger.length}`}>
          <Select
            aria-label={`${ad} · dosyanızdaki diğer alanlar`}
            options={[{ value: '', label: '—' }, ...diger.filter((b) => !haric.has(b.key)).map((b) => ({ value: b.key, label: b.title }))]}
            value={diger.some((b) => b.key === deger) ? deger : ''}
            onChange={(e) => e.currentTarget.value && yaz(e.currentTarget.value)}
          />
        </Field>
      )}
    </div>
  )
}

function Adim5({ p }: { p: SihirbazOzellik }) {
  const t = p.tanim
  const sec = tabanSecenekleri(p.k, t.taban)
  const dar = sinirli(t.taban)
  const gor = gorunumu(t)
  const gelismis = gelismisAyarlar(t, p.k)
  const birimli = birimliSecili(t, p.k)
  const ayirimYok = nedeneGore(secilemeyenler(p.k, t.taban, 'boyut'))
  const boyutlar = sec.boyutlar.map((b) => ({ value: b.key, label: b.title }))
  const sayilar = t.olculer.map((m) => ({ value: m, label: olcuKarti(m, sec.olculer.find((o) => o.key === m)?.title ?? m).ad }))
  const yaz = (x: Tanim) => {
    p.cevapla(5)
    p.set(x)
  }
  const gorunumSec = (g: 'liste' | 'capraz' | 'grafik') => {
    if (g === 'liste') yaz({ ...t, pivot: null, grafik: null })
    if (g === 'capraz') {
      const satir = t.gruplar[0] ?? (sec.boyutlar.find((b) => b.key === t.taban)?.key ?? sec.boyutlar[0]?.key ?? 'firma')
      const sutun = sec.boyutlar.find((b) => b.key === 'ay' && b.key !== satir)?.key ?? sec.boyutlar.find((b) => b.key !== satir)?.key ?? 'ay'
      yaz({ ...t, pivot: t.pivot ?? { satir, sutun, deger: t.olculer[0] ?? 'harcama' }, grafik: null })
    }
    if (g === 'grafik') yaz({ ...t, pivot: null, grafik: t.grafik ?? 'cubuk' })
  }
  return (
    <>
      {gelismis.length > 0 && (
        <div className="dui-wiz__kutu dui-wiz__kutu--uyari" data-testid="sihirbaz-gelismis-ayar">
          <p>
            <strong>Bu raporda açık gelişmiş ayarlar:</strong> {gelismis.join(' · ')}. Sihirbaz bunları silmez; değiştirmek için Gelişmiş görünüm.
          </p>
          <Button onClick={p.onGelismis}>Gelişmiş görünümde aç</Button>
        </div>
      )}
      <section className="dui-wiz__bolum" aria-label="Neye göre ayıralım?">
        <h3 className="dui-wiz__bolum-baslik">
          Neye göre ayıralım? <span className="muted">en çok {AYIRIM_EN_COK}</span>
        </h3>
        {/* Tur 88-C: "Her satır zaten bir …" 2. adımın seçimini yineliyordu (kural A5); yalnız ipucu kalır, telefonda o da yok */}
        <p className="muted dui-wiz__not-uzun">İstersen gruplara ayır; ara toplam kendiliğinden gelir.</p>
        {Array.from({ length: Math.min(t.gruplar.length + 1, AYIRIM_EN_COK) }, (_, i) => (
          <Ayirim key={i} p={p} sira={i} />
        ))}
        {t.gruplar.length + 1 < AYIRIM_EN_COK && (
          <p className="muted">
            {t.gruplar.length + 2}. ayırım: {t.gruplar.length + 1}. ayırımı seçince açılır.
          </p>
        )}
        {ayirimYok.length > 0 && (
          // Tur 88-C: seçilemeyen alanlar ilk ekranı kaplamaz (kural A7) — kapalı bölümde, sayısıyla
          <details className="dui-wiz__bolum dui-wiz__kutu" role="group" aria-label="Bu raporda ayrılamayanlar" data-testid="sihirbaz-ayirim-secilemeyen">
            <summary className="muted">Bu raporda ayrılamayanlar · {ayirimYok.reduce((n, g) => n + g.ogeler.length, 0)}</summary>
            {ayirimYok.map((g) => (
              <div key={g.neden} className="dui-wiz__chips">
                {g.ogeler.map((b) => (
                  <WizardChip key={b.key} disabled title={g.neden}>
                    {b.title}
                  </WizardChip>
                ))}
                <span className="muted">{g.neden}</span>
              </div>
            ))}
          </details>
        )}
      </section>
      <section className="dui-wiz__bolum" aria-label="Sırala">
        <h3 className="dui-wiz__bolum-baslik">Sırala</h3>
        <div className="dui-wiz__chips">
          <Select aria-label="Sırala" options={[...sayilar.map((x) => ({ value: `olcu:${x.value}`, label: x.label })), { value: 'etiket', label: 'Ad' }]} value={t.siralama.alan} onChange={(e) => yaz({ ...t, siralama: { ...t.siralama, alan: e.currentTarget.value } })} />
          <Segmented
            label="Sıralama yönü"
            options={[
              { value: 'azalan', label: 'Büyükten küçüğe' },
              { value: 'artan', label: 'Küçükten büyüğe' },
            ]}
            value={t.siralama.yon}
            onChange={(v) => yaz({ ...t, siralama: { ...t.siralama, yon: v } })}
          />
        </div>
      </section>
      <section className="dui-wiz__bolum" aria-label="Görünüm">
        <h3 className="dui-wiz__bolum-baslik">Görünüm</h3>
        <div className="dui-wiz__grid" role="radiogroup" aria-label="Görünüm">
          <ChoiceCard title="Liste" desc="satır satır, toplamıyla" selected={gor === 'liste'} onSelect={() => gorunumSec('liste')} testId="sihirbaz-gorunum-liste" />
          <ChoiceCard
            title="Çapraz tablo"
            desc="satırda bir şey, sütunda başka · en çok 500 × 60"
            note={dar ? TABAN_KART[t.taban].sinir : birimli.length ? birimliNedeni(birimli, 'çapraz tablo') : undefined}
            disabled={dar || birimli.length > 0}
            selected={gor === 'capraz'}
            onSelect={() => gorunumSec('capraz')}
            testId="sihirbaz-gorunum-capraz"
          />
          <ChoiceCard title="Grafik" desc="4 tür" selected={gor === 'grafik'} onSelect={() => gorunumSec('grafik')} testId="sihirbaz-gorunum-grafik" />
        </div>
        {gor === 'capraz' && t.pivot && (
          <div className="dui-wiz__chips">
            <Field label="Satırda">
              <Select aria-label="Çapraz tablo satırda" options={boyutlar} value={t.pivot.satir} onChange={(e) => t.pivot && yaz({ ...t, pivot: { ...t.pivot, satir: e.currentTarget.value } })} />
            </Field>
            <Field label="Sütunda">
              <Select aria-label="Çapraz tablo sütunda" options={boyutlar} value={t.pivot.sutun} onChange={(e) => t.pivot && yaz({ ...t, pivot: { ...t.pivot, sutun: e.currentTarget.value } })} />
            </Field>
            <Field label="Hangi sayı">
              <Select aria-label="Çapraz tablo hangi sayı" options={sayilar} value={t.pivot.deger} onChange={(e) => t.pivot && yaz({ ...t, pivot: { ...t.pivot, deger: e.currentTarget.value } })} />
            </Field>
            {t.pivot.satir === t.pivot.sutun && <p className="dui-wiz__kilit">Satır ve sütun aynı olamaz.</p>}
          </div>
        )}
        {gor === 'grafik' && (
          <WizardSecim
            ad="Grafik türü"
            testId="sihirbaz-grafik-turu"
            secenekler={GRAFIK_TURLERI.map((g) => ({ value: g, label: GRAFIK_ADI[g] }))}
            deger={t.grafik ?? ''}
            onSec={(g) => yaz({ ...t, grafik: GRAFIK_TURLERI.find((x) => x === g) ?? t.grafik })}
          />
        )}
      </section>
    </>
  )
}

// ── Adım 6 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
function Adim6({ p, cumle }: { p: SihirbazOzellik; cumle: string }) {
  const s = p.sonuc
  const bugun = useMemo(() => new Date(), [])
  const t = p.tanim
  const kod = donemKodu(t.donem, bugun)
  const genis = genisDonem(kod)
  const dayanak = s?.dayanak ?? {}
  const kesilen = typeof dayanak.kesilen_satir === 'number' ? dayanak.kesilen_satir : 0
  const teslimYok = typeof dayanak.teslim_durumu_yok === 'number' ? dayanak.teslim_durumu_yok : 0
  const ks = s?.karsilastirma
  const donemYaz = (dk: DonemKodu) => p.set({ ...t, donem: hazirDonemler(bugun).find((x) => x.kod === dk)?.aralik ?? null, karsilastirma: null })
  return (
    <>
      <h3 className="dui-wiz__bolum-baslik" data-testid="sihirbaz-baslik">
        {/* Tur 86-he / 88-C: raporun cümlesi + süzgeç tek satır (tablo içindeki ad + süzgeç satırı ekranda çizilmez) */}
        {s && !s.kapsamDisi ? (
          <TekSatirMetin baslik="Rapor">{`${cumle || 'Raporun cümlesi cevaplarla oluşur'} · ${suzgecMetni(s).replace('Süzgeç: yok (yetkinizdeki tüm kayıtlar)', 'süzgeç yok')}`}</TekSatirMetin>
        ) : (
          cumle || 'Raporun cümlesi cevaplarla oluşur'
        )}
      </h3>
      {Boolean(p.hata) && (
        <>
          <ErrorState title="Önizleme alınamadı" message={`${sadeHata(errorText(p.hata))}. Seçimlerin duruyor; hiçbir şey kaybolmadı.`} onRetry={p.yenile} />
          <Button variant="ghost" onClick={p.onGelismis}>
            Gelişmiş görünümde aç
          </Button>
        </>
      )}
      {s && !p.hesaplaniyor && !s.kapsamDisi && s.toplam.satir === 0 && (
        <EmptyState kind="suzgecle-bos" title="Bu seçimle kayıt yok">
          {`Boşaltan seçim: ${[t.donem ? `${DONEM_ADI[kod]} (${aralikMetni(t.donem)})` : '', p.sz.firma !== null ? 'firma süzgeci' : '', p.sz.f.length ? `${p.sz.f.length} alan çipi` : ''].filter(Boolean).join(' ile ') || 'seçilen kayıt türü'}.`}{' '}
          {genis && <Button onClick={() => donemYaz(genis)}>Dönemi genişlet · {DONEM_ADI[genis]}</Button>} {p.sz.firma !== null && <Button onClick={() => p.setFirma(null)}>Firmayı kaldır</Button>}
        </EmptyState>
      )}
      {s && !p.hesaplaniyor && kesilen > 0 && (
        <NoticeCard kind="kismi" title="Liste kısaltıldı">
          {`İlk ${fmtInt(dayanak.gosterilen_satir as number) ?? '—'} satır gösteriliyor; toplamlar tüm ${fmtInt(s.toplam.satir) ?? '—'} satırdan. Daraltmak için:`}{' '}
          {kod !== 'son12' && kod !== 'bu_ay' && kod !== 'gecen_ay' && kod !== 'bu_ceyrek' && <Button onClick={() => donemYaz('son12')}>Son 12 ay</Button>}{' '}
          {(t.taban === 'kalem' || t.taban === 'siparis' || t.taban === 'urun') && <Button onClick={() => p.set(tabanDegistir(t, 'tedarikci', p.k))}>Tedarikçilere göre</Button>}
        </NoticeCard>
      )}
      {s && !p.hesaplaniyor && !s.kapsamDisi && s.toplam.satir !== 0 && (
        <div className="dui-wiz__ozet" aria-label="Özet sayılar">
          {s.olculer.map((m) => {
            const v = s.toplam.degerler[m.key]
            const n = s.toplam.n[m.key]
            const ad = olcuKarti(m.key, m.title).ad
            const k = ks && ks.olcu.key === m.key ? ks : null
            return (
              <div key={m.key} className="dui-wiz__kutu" data-testid={`sihirbaz-ozet-${m.key}`}>
                <span className="muted">
                  {ad}
                  {k ? ' · bu dönem' : ''}
                </span>
                <div className={`dui-wiz__ozet-deger${v === null || v === undefined ? ' dui-wiz__veriyok' : ''}`}>{olcuOzeti(v, m.bicim, s.toplam.birimler[m.key])}</div>
                <span className="muted">
                  {n === null || n === undefined ? 'veri yok' : `${fmtInt(n)} kayıttan`}
                  {m.key === 'otif' && teslimYok ? ` · ${fmtInt(teslimYok)} kalemde veri yok` : ''}
                </span>
                {k && (
                  <span className="muted">
                    {' '}
                    · önceki dönem <span className="dui-num">{fmtOlcu(k.toplam.c1, k.olcu.bicim)}</span> · fark{' '}
                    <span className="dui-num">{k.toplam.fark === null ? '—' : fmtOlcu(k.toplam.fark, k.olcu.bicim)}</span>
                  </span>
                )}
              </div>
            )
          })}
        </div>
      )}
      {/* Mesaj 39 (Tur 50-A): eylemler (Excel · PDF │ Paylaş · Zamanla │ Kaydet · Düzenle │ Yıldız) sayfanın eylem
          çubuğunda — her rapor türünde aynı yer, aynı ad, aynı sıra */}
      {p.onizleme}
    </>
  )
}

// ── Kabuk ───────────────────────────────────────────────────────────────────────────────────────────────────────────
export function RaporSihirbazi(p: SihirbazOzellik) {
  const telefon = useMedia(MQ_PHONE)
  const tablet = useMedia(MQ_TABLET_DOWN) && !telefon
  const [dahaAcik, setDahaAcik] = useState(false)
  // Tur 63-G2 (ekran kuralı: yan yana dengesizse tek sütun, kısa kutu uzatılmaz): adım rayı ile ana alanın doğal boyları
  // dengesizse (adım 4 @1920: kısa ray ↔ uzun sayı listesi) ray ana alanın ÜSTÜNE yatay dizilir (wizard.css `dui-yigin`)
  const wizRef = useRef<HTMLDivElement>(null)
  const yigin = useDengesizSatir(wizRef) && !telefon && !tablet
  const bugun = useMemo(() => new Date(), [])
  const { adim, tanim: t, k } = p
  const gelismis = gelismisAyarlar(t, k)
  const satirSayisi = p.sonuc && !p.hesaplaniyor && !p.sonuc.kapsamDisi ? (fmtInt(p.sonuc.toplam.satir) ?? null) : null
  const sayi = satirSayisi && t.gruplar.length > 0 ? `${satirSayisi} satır` : satirSayisi
  const steps: WizardStep[] = ADIMLAR.map((a) => {
    const cevapli = p.cevap.has(a.no)
    const ozet = cevapli ? adimOzeti(a.no, t, k, p.sz.yil, { soru: p.soru, sayi }) : undefined
    return {
      no: a.no,
      label: a.soru,
      short: a.kisa,
      state: a.no === adim ? 'on' : p.atlanan.has(a.no) ? 'skipped' : cevapli ? 'done' : 'next',
      answer: ozet ? (p.atlanan.has(a.no) ? `Atlandı · ${ozet}` : ozet) : undefined,
      note: a.no === 5 && gelismis.length ? `gelişmiş ayar açık · ${gelismis.length}` : undefined,
    }
  })
  const parcalar = cumleParcalari(t, k, p.cevap, p.sz.yil)
  const cumle = parcalar.map((x) => x.metin).join(' · ')
  const git = (n: number) => p.setAdim(Math.min(6, Math.max(1, n)) as AdimNo)
  const atla = adim > 1 && adim < 6 ? atlaVarsayilani(adim, t, k, bugun, p.cevap.has(adim)) : null
  const ileri = () => {
    if (adim === 1) return p.onKendim()
    p.cevapla(adim)
    git(adim + 1)
  }
  const atlaUygula = () => {
    if (!atla) return
    const yeni = atla.uygula(t)
    if (yeni !== t) p.set(yeni)
    p.cevapla(adim, !p.cevap.has(adim))
    git(adim + 1)
  }
  const soru = ADIMLAR[adim - 1]
  const canli = canliSayi(p.sonuc, t.taban, adim, t.gruplar.length > 0)
  const onizleBu = adim < 6 && adim > 1
  // Tur 86 (onaylı telefon düzeni): alt çubukta tek satır kısa özet ve Geri + İleri; Atla ile Önizle ⋯ alt penceresinde
  const ikincil = telefon && (atla !== null || onizleBu)
  const atlaDugmesi = atla && (
    <Button onClick={() => { setDahaAcik(false); atlaUygula() }} aria-label={`Atla · ${atla.cumle}`} title={atla.cumle}>
      <span className="dui-wiz-bar__atla">
        Atla
        <small className="dui-wiz-bar__atla-not">{atla.cumle}</small>
      </span>
    </Button>
  )
  const onizleDugmesi = onizleBu && <Button onClick={() => { setDahaAcik(false); git(6) }}>Önizle</Button>
  return (
    <div ref={wizRef} className={yigin ? 'dui-wiz dui-yigin' : 'dui-wiz'} data-testid="rapor-sihirbazi" data-yigin={yigin || undefined}>
      {!telefon && !tablet && <WizardRail steps={steps} onGo={git} foot="Her adım 1’den sonra atlanabilir. Geri dönünce seçimler kalır." />}
      <div className="dui-wiz__main" data-adim={adim}>
        {tablet && <WizardStrip steps={steps} onGo={git} />}
        {telefon && <WizardProgress current={adim} total={6} short={soru?.kisa ?? ''} />}
        <SentenceLine
          title="Raporun cümlesi"
          empty="Cevap verdikçe raporun cümlesi burada büyür."
          testId="rapor-cumlesi"
          pieces={parcalar.map((x, i) => ({ key: `${x.adim}-${i}`, text: x.metin, onClick: () => git(x.adim), label: `${ADIMLAR[x.adim - 1]?.soru ?? ''} adımına dön` }))}
        />
        <h2 className="dui-wiz__soru" data-testid="sihirbaz-soru">
          <span className="dui-wiz__soru-no">{adim} / 6</span>
          {soru?.soru}
        </h2>
        {adim === 1 && <Adim1 p={p} telefon={telefon} />}
        {adim === 2 && <Adim2 p={p} telefon={telefon} />}
        {adim === 3 && <Adim3 p={p} />}
        {adim === 4 && <Adim4 p={p} />}
        {adim === 5 && <Adim5 p={p} />}
        {adim === 6 && <Adim6 p={p} cumle={cumle} />}
        <WizardBar busy={p.hesaplaniyor} count={<span data-testid="sihirbaz-canli-sayi">{telefon ? canliKisa(canli) : canli}</span>}>
          {adim > 1 && <Button onClick={() => git(adim - 1)}>Geri</Button>}
          {!telefon && atlaDugmesi}
          {!telefon && onizleDugmesi}
          {adim < 6 ? (
            <Button variant="primary" onClick={ileri}>
              İleri
            </Button>
          ) : (
            <Button variant="primary" onClick={p.onBitir}>
              Bitir
            </Button>
          )}
          {ikincil && (
            <Button variant="ghost" className="dui-wiz-bar__daha" aria-label="Diğer: Atla, Önizle" aria-haspopup="dialog" title="Diğer" onClick={() => setDahaAcik(true)} data-testid="sihirbaz-diger">
              <Icon name="ellipsis" size={20} />
            </Button>
          )}
        </WizardBar>
        {ikincil && (
          <Dialog open={dahaAcik} title="Diğer" altSayfa onClose={() => setDahaAcik(false)}>
            <div className="dui-wiz-daha">
              {atlaDugmesi}
              {onizleDugmesi}
            </div>
          </Dialog>
        )}
      </div>
    </div>
  )
}
