import { useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { apiGet, buildUrl } from '../../api/client'
import { useApiGet, useApiGetWithBasis } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import { useFilters } from '../../shell/filters'
import { firmaRenkTablosu } from '../../shell/firmaRenk'
import { formatF, readSuzgecler } from '../../shell/suzgec'
import { VERI_YOK, baslikIpucu, type Baslik } from '../../lib/kisaltmalar'
import {
  Bilgi,
  Button,
  Card,
  Checkbox,
  ACTIONS,
  DateRange,
  EmptyState,
  ErrorState,
  MoreMenu,
  SelectionBar,
  UndoNotice,
  EylemCubugu,
  PageFrame,
  RaporCercevesi,
  RaporSayfalama,
  useRaporSayfasi,
  type RaporEylemleri,
  type RaporIzinleri,
  type RaporSayfasi,
  WizardSecim,
  Dialog,
  Field,
  GroupTable,
  HBar,
  HeatGrid,
  HeatLegend,
  InfoTip,
  InlineEdit,
  LineChart,
  MQ_PHONE,
  NoData,
  NoticeCard,
  Segmented,
  SeriesLegend,
  Select,
  Skeleton,
  StackBar,
  StackRows,
  TextInput,
  YapisikPanel,
  fmtDate,
  fmtInt,
  fmtPct,
  SutunDugmesiYeriContext,
  useBaskiKipi,
  useMedia,
  type Column,
  type GroupTableBlock,
  type SeriesTone,
} from '../../ui'
import { apiSend, fmtTs, SendError } from '../yonetim/istek'
import { ApiKapsamDisi } from '../mobil/FirmaYetkisi'
import {
  basligi,
  type OlcuBirimi,
  BOS_TANIM,
  SABLONLAR,
  darTaban,
  baskiDayanakMetni,
  baskiSatirNotu,
  dayanakMetni,
  fmtHucre,
  fmtOlcu,
  fmtPara,
  karsilastirmaDayanak,
  karsilastirmaKilidi,
  birimliOlcu,
  katalogOku,
  kayitTanimi,
  sonucOku,
  suzgecMetni,
  tabanDegistir,
  tabanSecenekleri,
  tanimJson,
  tanimOku,
  type Katalog,
  type Satir,
  type Sonuc,
  type Taban,
  type Tanim,
  TALEP_VARSAYILAN_OLCU,
  pivotSatirNotu,
  pivotSutunNotu,
} from './veri'
import { GRAFIK_SECENEKLERI, grafikVerisi, payYaz, type GrafikSecim, type GrafikVeri } from './grafik'
import { indir } from '../../components/indirme'
import { MeContext } from '../../auth/MeContext'
import { baskiOneki } from '../../auth/session'
import { useExcelAcik, useRaporIzinleri } from '../../auth/yetki'
import { konularOku, motorTanimi, sayfaOku, tanimCumlesi, tanimKisaBasligi, tumRaporlar, yildizDegistir, yildizlar, type HazirOzet } from './hazir'
import { RaporSihirbazi } from './RaporSihirbazi'
import { AYIRIM_EN_COK, TABAN_KART, benzerTaban, birimliNedeni, birimliSecili, gelismisAyarlar, sadeHata, secilemeyenler, type AdimNo } from './sihirbaz'
import { PaylasDialog, ZamanlaDialog } from './PaylasZamanla'
import { IZIN_NEDENI } from './paylasim'
import { FiltreliGrupTablo, IstemciFiltreliTablo, indirmeEkiSorgusu, type TabloIndirmeEki } from '../satinalma/tabloFiltreBag'
import type { SutunTuru } from '../../ui/tabloKurali'
import {
  KURAL_AYARI,
  cikarilanlarOku,
  cikarmaKilidi,
  durumSozcugu,
  etkisizOku,
  haricOku,
  haricYetkiOku,
  hazirKapsami,
  kuralUyarisi,
  raporCikarmasi,
  satirHedefi,
  tabanDuzeyi,
  type Cikarilan,
  type HaricSatiri,
} from './haric'
import { CikarDialog, CikarmaIsareti, EtkisizNotu, HaricNotu, cikarGonder, useKuralBildirimi, type CikarGovdesi, type CikarHedef, type CikarKaynagi, type CikarSonucu } from './RaporCikarma'

const YOK = ''
/** Tur 63-H: satırın sözle adı için düzeyin ad sütunları (rapor_motoru TABANLAR sütun anahtarları) */
const ADI_SUTUNLARI: Record<string, string[]> = { urun: ['urun', 'urun_kodu'], kalem: ['urun', 'siparis_no'], siparis: ['siparis_no'], tedarikci: ['tedarikci'] }

/** Kurucudan hazır rapora dönüş adresi: kapsam (yıl, firma, süzgeç) korunur, `hazir` parametresi düşer. */
function hazirsizArama(sp: URLSearchParams): string {
  const q = new URLSearchParams(sp)
  q.delete('hazir')
  q.delete('varyant')
  const s = q.toString()
  return s ? `?${s}` : ''
}
/** "Tesise göre"den gelen kurucudan dönüş: hazır rapor aynı görünümde açılır. */
function varyantDonusu(sp: URLSearchParams): string {
  const q = new URLSearchParams(hazirsizArama(sp))
  q.set('tesise_gore', '1')
  return `?${q.toString()}`
}
/** Talep tabanında kayıt = talep kalemi (`talep_kalem_sayisi` ile aynı sayım): ölçü seçiliyse sabit kayıt sütunu aynı sayıyı
 *  aynı başlıkla ikinci kez yazar, tek sütun kalır. Öteki tabanlarda sütun durur. */
export const kayitSutunuVar = (s: Sonuc): boolean => !(s.kayitBirimi === 'talep' && s.olculer.some((m) => m.key === TALEP_VARSAYILAN_OLCU))
const kayitHucresi = (s: Sonuc, n: number | null): string[] => (kayitSutunuVar(s) ? [fmtInt(n) ?? '—'] : [])

/** Baskıda bir tbody parçası en çok bu kadar satır: A4 yatayda başlık + toplam + dayanakla birlikte sayfaya
 *  sığar; uzun grup bölünür ve başlığı parçada tekrarlanır (ilk sayfa boş kalmaz). */
export const BASKI_PARCA = 12

/** Sonucun satırları → gruplu tablo blokları (her üst düzey grup bir blok: baskıda bölünmez). Tur 78-p: PDF ekrandaki
 *  sayfayı basar, ekran ile kâğıt arasında satır farkı yok; sayfanın kaçıncı satır olduğu baskı dayanağında yazar. */
export function tabloDuzeni(s: Sonuc): { bloklar: GroupTableBlock[]; basilan: number } {
  const bloklar: GroupTableBlock[] = []
  let cur: GroupTableBlock | null = null
  let basilan = 0
  const bosluk = s.sutunlar.slice(1).map(() => '')
  s.satirlar.forEach((r, i) => {
    if (r.tur === 'grup' && r.seviye === 0) {
      cur = { key: `b${i}`, rows: [] }
      bloklar.push(cur)
    }
    if (!cur) {
      cur = { key: 'tum', rows: [] }
      bloklar.push(cur)
    }
    const olc = s.olculer.map((m) => olcuHucre(r.degerler[m.key], m.bicim, r.birimler[m.key]))
    if (r.tur === 'grup') {
      const bas = [`${r.etiket} · ${fmtInt(r.satir) ?? '—'} satır`, ...bosluk]
      cur.rows.push({ key: `g${i}`, group: r.seviye === 0 ? 0 : 1, cells: [...bas, ...olc, ...kayitHucresi(s, r.kalem)] })
    } else {
      basilan += 1
      cur.rows.push({
        key: `s${i}`,
        cells: [...s.sutunlar.map((c) => fmtHucre(r.hucreler[c.key], c.tur, r.hucreler.para_birimi)), ...olc, ...kayitHucresi(s, r.kalem)],
      })
    }
  })
  return { bloklar, basilan }
}

export function tabloBloklari(s: Sonuc): GroupTableBlock[] {
  return tabloDuzeni(s).bloklar
}

/** Seçili grafik (ekranda ve baskıda — tablodan önce, sayfada bölünmez). Çizilemiyorsa nedeni yazar, grafik uydurmaz. */
export function RaporGrafik({ g, baslik, suzgec }: { g: GrafikVeri; baslik: string; suzgec: string }) {
  const bicim = g.olcu?.bicim ?? null
  const yaz = (v: number) => fmtOlcu(v, bicim)
  const not = g.notlar.length ? `${g.notlar.join(' · ')}.` : null
  return (
    <Card className="dui-printblock dui-printchart" title={`Grafik · ${g.olcu?.title ?? ''}`} sub={`${baslik} · ${suzgec}`}>
      {g.tur === 'yok' && <NoticeCard kind="bilgi" title={g.baslik}>{g.neden}</NoticeCard>}
      {g.tur === 'cubuk' && (
        <div className="dui-stack" role="list" aria-label={`Çubuk grafik · ${g.olcu?.title ?? ''}`}>
          {g.cubuklar.map((c) => (
            <div key={c.key} role="listitem">
              <HBar label={<span title={c.etiket}>{c.etiket}</span>} value={c.deger} max={g.max} valueText={c.deger === null ? undefined : yaz(c.deger)} series={c.ton} title={`${c.etiket}: ${fmtOlcu(c.deger, bicim)}`} />
            </div>
          ))}
        </div>
      )}
      {g.tur === 'cizgi' && (
        <>
          {/* geniş kart: çizim alanı kart genişliğine yakın (yazı şişmez); seri adları uzun → uçta değil göstergede */}
          <LineChart labels={g.x} series={g.seriler} formatValue={yaz} label={`Çizgi grafik · ${g.olcu?.title ?? ''}`} width={1080} height={300} endLabels={false} />
          <SeriesLegend items={g.seriler.map((sr) => ({ key: sr.key, label: sr.label, tone: sr.tone }))} label="Çizgi grafik — gösterge" />
        </>
      )}
      {g.tur === 'yigilmis' &&
        (g.tek ? (
          <StackBar segments={g.tek} label={`Yığılmış % · ${g.olcu?.title ?? ''}`} formatShare={payYaz} />
        ) : (
          <StackRows rows={g.satirlar} series={g.seriler} label={`Yığılmış % · ${g.olcu?.title ?? ''}`} formatShare={payYaz} />
        ))}
      {g.tur === 'isi' && (
        <>
          <HeatGrid columns={g.sutunlar} rows={g.satirlar} formatCell={(v) => fmtPct(v, { signed: true }) ?? '—'} label={`Isı haritası · ${g.olcu?.title ?? ''} · önceki aya göre değişim`} />
          <HeatLegend low="azalış" high="artış" none="veri yok" />
        </>
      )}
      {not && <p className="muted">{not}</p>}
    </Card>
  )
}

/** Baskıda bölünmeyecek sütunlar: tarih ve tüm değerleri kısa olan metin (kod, para birimi, sipariş no) —
 *  uzun ad sütunları A4'te satır kaydırır, kısa kodlar harf harf bölünmez. */
export const KISA_SUTUN = 14
export function kisaSutunlar(s: Sonuc): boolean[] {
  return s.sutunlar.map((c) => c.tur === 'date' || s.satirlar.every((r) => r.tur === 'grup' || fmtHucre(r.hucreler[c.key], c.tur, r.hucreler.para_birimi).length <= KISA_SUTUN))
}

type Yaprak = { i: number; r: Satir }
const hamDeger = (v: unknown) => (typeof v === 'number' || typeof v === 'string' ? v : null)

/** Ana rapor tablosunun sütun tanımı (tablo filtresi + sütun seçici): boyut sütunları · ölçüler · kayıt birimi.
 * Anahtarlar sunucu `tf` sözleşmesiyle AYNI (app/routers/raporlar.py `_kurucu_tf`): taban `s_<anahtar>`, ölçü
 * `o_<anahtar>`, kayıt `kalem` — Excel ve yeniden hesaplanan toplamlar aynı filtreyi sunucuda uygular. */
function anaTabloKolonlari(s: Sonuc, birim: string): Column<Yaprak>[] {
  return [
    ...s.sutunlar.map(
      (c): Column<Yaprak> => ({
        key: `s_${c.key}`,
        header: basligi(c).kisa,
        info: baslikIpucu(basligi(c)) ?? undefined,
        align: c.tur === 'money' ? 'end' : 'start',
        cell: (x) => fmtHucre(x.r.hucreler[c.key], c.tur, x.r.hucreler.para_birimi),
        sortValue: (x) => hamDeger(x.r.hucreler[c.key]),
      }),
    ),
    ...s.olculer.map((m): Column<Yaprak> => {
      const b = basligi(m)
      return { key: `o_${m.key}`, header: b.kisa, info: baslikIpucu(b) ?? undefined, tur: 'sayi', cell: (x) => olcuHucre(x.r.degerler[m.key], m.bicim, x.r.birimler[m.key]), sortValue: (x) => x.r.degerler[m.key] }
    }),
    ...(kayitSutunuVar(s) ? [{ key: 'kalem', header: birim, tur: 'sayi', cell: (x) => fmtInt(x.r.kalem) ?? '—', sortValue: (x) => x.r.kalem } satisfies Column<Yaprak>] : []),
  ]
}

type PivotVeri = NonNullable<Sonuc['pivot']>
type PivotSatiri = PivotVeri['satirlar'][number] & { i: number }
function pivotKolonlari(p: PivotVeri): Column<PivotSatiri>[] {
  return [
    { key: 'etiket', header: p.satirTitle, cell: (r) => r.etiket, text: (r) => r.etiket },
    ...p.sutunlar.map(
      (c, j): Column<PivotSatiri> => ({
        key: `p${j}`,
        header: c.etiket,
        tur: 'sayi',
        cell: (r) => (r.hucreler[j] == null ? '—' : fmtOlcu(r.hucreler[j] ?? null, p.deger.bicim)),
        sortValue: (r) => r.hucreler[j] ?? null,
      }),
    ),
    { key: 'toplam', header: 'Toplam', tur: 'sayi', cell: (r) => fmtOlcu(r.toplam, p.deger.bicim), sortValue: (r) => r.toplam },
  ]
}
function pivotToplamlari(p: PivotVeri, keys: string[]): string[] {
  return keys.map((k) => (k === 'etiket' ? 'Toplam' : k === 'toplam' ? fmtOlcu(p.toplam, p.deger.bicim) : fmtOlcu(p.sutunlar[Number(k.slice(1))]?.toplam ?? null, p.deger.bicim)))
}

type KarsVeri = NonNullable<Sonuc['karsilastirma']>
type KarsSatiri = KarsVeri['satirlar'][number] & { i: number }
function karsilastirmaKolonlari(boyut: string, bicim: KarsVeri['olcu']['bicim']): Column<KarsSatiri>[] {
  return [
    { key: 'etiket', header: boyut, cell: (r) => r.etiket, text: (r) => r.etiket },
    { key: 'c1', header: 'Önceki dönem', tur: 'sayi', cell: (r) => fmtOlcu(r.c1, bicim), sortValue: (r) => r.c1 },
    { key: 'c2', header: 'Bu dönem', tur: 'sayi', cell: (r) => fmtOlcu(r.c2, bicim), sortValue: (r) => r.c2 },
    { key: 'fark', header: 'Fark', info: 'Bu dönem − önceki dönem', tur: 'sayi', cell: (r) => (r.fark === null ? '—' : fmtOlcu(r.fark, bicim)), sortValue: (r) => r.fark },
    { key: 'degisim', header: '%', tur: 'sayi', cell: (r) => (r.degisim === null ? '—' : (fmtPct(r.degisim, { signed: true }) ?? '—')), sortValue: (r) => r.degisim },
  ]
}

/** Toplam satırı hücreleri (ilk hücre etiket) — tüm sonuçta ve tablo filtresiyle yeniden hesaplanan sonuçta aynı biçim. */
function toplamHucreleri(x: Sonuc, etiket: string): ReactNode[] {
  return [etiket, ...x.sutunlar.slice(1).map(() => ''), ...x.olculer.map((m) => olcuHucre(x.toplam.degerler[m.key], m.bicim, x.toplam.birimler[m.key])), ...kayitHucresi(x, x.toplam.kalem)]
}

/** Tur 63-E (karar 2026-10-18: "hücre açıklamaları kısa, içine gelince infoda geniş açıklama"): değeri olmayan hücre
 *  YALNIZ "veri yok" yazar; nedeni (birden çok para birimi / birim…) hücrenin ipucunda, makine kodu `data-neden`de. */
export function olcuHucre(v: number | null | undefined, bicim: string | null, birim?: OlcuBirimi | null): ReactNode {
  if ((v === null || v === undefined) && birim?.neden && birim.neden !== VERI_YOK) {
    return (
      <span title={birim.neden} data-neden={birim.kod ?? ''}>
        {VERI_YOK}
      </span>
    )
  }
  return fmtOlcu(v, bicim, birim)
}

/** Tur 63-E: ana tablonun başlık alanları (taban sütunları · ölçüler · kayıt) — ekranda kisa, ipucunda ad + açıklama. */
export function tabloBasliklari(s: Sonuc, birim: string): Baslik[] {
  return [...s.sutunlar.map(basligi), ...s.olculer.map(basligi), ...(kayitSutunuVar(s) ? [{ kisa: birim, ad: `${birim} sayısı`, aciklama: 'satırın hesaplandığı kayıt sayısı' }] : [])]
}

/** Tur 63-E — baskı/PDF sayfa altı: kısaltma listesi (kısa = tam ad — açıklama) + tablodaki boş hücre nedenleri. */
export function baskiAciklamalari(s: Sonuc, bas: Baslik[]): string[] {
  const out = bas.filter((b) => baslikIpucu(b) !== null).map((b) => `${b.kisa}: ${baslikIpucu(b)}`)
  const nedenler = new Map<string, Set<string>>()
  for (const r of [...s.satirlar, s.toplam])
    for (const m of s.olculer) {
      const n = r.birimler[m.key]?.neden
      if (r.degerler[m.key] == null && n && n !== VERI_YOK) nedenler.set(n, (nedenler.get(n) ?? new Set()).add(basligi(m).kisa))
    }
  for (const [n, k] of nedenler) out.push(`veri yok (${[...k].join(', ')}): ${n}`)
  return out
}

/** Tur 50-A: sayfa durumu (sayfadan) — `sunucu`: yanıt sunucunun sayfasıysa bilgisi, değilse null (tümü elde). */
export interface KurucuSayfalama {
  sayfa: RaporSayfasi
  setSayfa: (s: RaporSayfasi) => void
  sunucu: { offset: number; limit: number; satir: number } | null
  tumunuYukle?: () => void
}

/** Motor sonucu → bir sayfa (sunucu `motor_sayfala` ile aynı kural): sayfalama TABAN satırlarında; sayfadaki satırların
 *  grup başlıkları (ara toplamları tüm grubun) sayfanın başında yeniden yazılır. */
export function motorSayfasi<T extends { tur: string; seviye?: number }>(satirlar: readonly T[], offset: number, limit: number): T[] {
  const out: T[] = []
  const yazilan = new Set<T>()
  let yol: T[] = []
  let i = 0
  for (const s of satirlar) {
    if (s.tur === 'grup') {
      yol = [...yol.slice(0, s.seviye ?? 0), s]
      continue
    }
    if (i >= offset && i < offset + limit) {
      for (const g of yol) {
        if (!yazilan.has(g)) {
          out.push(g)
          yazilan.add(g)
        }
      }
      out.push(s)
    }
    i += 1
  }
  return out
}

/** Tur 63-H: rapor tablosunun çıkarma eklentisi (sütun: son sütun ⋯ / durum; seçim: ilk görünen hücrede) */
export interface SonucCikarma {
  /** satırın sözle adı (ilk sütun) — seçim kutusunun erişilebilir adı */
  ad: (r: Satir) => string
  menu: (r: Satir) => ReactNode
  secim: { secili: (r: Satir) => boolean; degis: (r: Satir, on: boolean) => void } | null
  /** "Çıkarılanları göster" açıkken tablonun sonunda — toplama girmez, sayaç saymaz */
  cikarilanlar: { satirlar: Cikarilan[]; satir: number; durum: (c: Cikarilan) => ReactNode } | null
  /** tablo kartının sağındaki "Çıkarılanları göster" anahtarı */
  anahtar: ReactNode
  /** tüm satırlar çıkarıldı: tablo yerine "veri yok" (0 değil) */
  tumuCikti: boolean
}

/** Veri satırı hücresi (tabloDuzeni ile aynı biçim) — taralı çıkarılan satırlar da aynı sütunları yazar */
function satirHucreleri(s: Sonuc, r: Satir): ReactNode[] {
  return [...s.sutunlar.map((c) => fmtHucre(r.hucreler[c.key], c.tur, r.hucreler.para_birimi)), ...s.olculer.map((m) => olcuHucre(r.degerler[m.key], m.bicim, r.birimler[m.key])), ...kayitHucresi(s, r.kalem)]
}

/** Bloklara çıkarma sütunu: veri satırının ilk görünen hücresine seçim kutusu, sona ⋯; diğer satırlara boş hücre. */
export function cikarmaBezemesi(bloklar: GroupTableBlock[], bul: (key: string) => Satir | undefined, c: SonucCikarma): GroupTableBlock[] {
  return bloklar.map((b) => ({
    ...b,
    rows: b.rows.map((r) => {
      const sat = /^s\d+$/.test(r.key) && r.only !== 'print' ? bul(r.key) : undefined
      if (!sat || sat.tur !== 'satir') return { ...r, cells: [...r.cells, ''] }
      const [ilk, ...kalan] = r.cells
      const sec = c.secim
      const ilkH = sec ? (
        <Checkbox label={ilk} aria-label={`Seç: ${c.ad(sat)}`} checked={sec.secili(sat)} onChange={(e) => sec.degis(sat, e.currentTarget.checked)} />
      ) : (
        ilk
      )
      return { ...r, cells: [ilkH, ...kalan, c.menu(sat)] }
    }),
  }))
}

function Sonuclar({
  s,
  baslik,
  uyarilar,
  grafik,
  suz,
  onTf,
  sayfalama,
  cikarma: cikarmaEkran,
  onIndirmeEki,
  tabloKimligi = 'rapor-kurucu',
}: {
  s: Sonuc
  /** Tur 78-p: sütun seçiminin rapor başına hatırlandığı kimlik */
  tabloKimligi?: string
  /** Tur 67-A H2/H4: tablo araması + başlık sıralaması Excel adresine */
  onIndirmeEki?: (ek: TabloIndirmeEki) => void
  baslik: string
  uyarilar: string[]
  grafik: GrafikVeri | null
  /** Z5: aynı tanımın tablo filtresiyle (`tf`) sunucuda süzülmüş sonucu — grup ara toplamları ve Toplam yalnız süzülen
   * satırların kayıtlarından yeniden hesaplanmış. Yoksa (yükleniyor / eşleşmiyor) grup ve Toplam gizlenir. */
  suz?: Sonuc | null
  onTf?: (tf: string[]) => void
  /** Tur 50-A: sayfa durumu + sunucu sayfası (`sayfa`: yanıt yalnız o sayfa) + tablo filtresi için tümünü iste */
  sayfalama?: KurucuSayfalama
  /** Tur 63-H (Mesaj 41 A/E): satır ⋯ menüsü, çoklu seçim, tablonun sonunda taralı çıkarılanlar */
  cikarma?: SonucCikarma
}) {
  const telefon = useMedia(MQ_PHONE)
  // Tur 78-p: baskıda satır eylemi ve seçim kutusu çizilmez; dayanak tek satır
  const baski = useBaskiKipi()
  const cikarma = baski ? undefined : cikarmaEkran
  const [icSayfa, setIcSayfa] = useRaporSayfasi(baslik)
  const sp = sayfalama?.sayfa ?? icSayfa
  const setSp = sayfalama?.setSayfa ?? setIcSayfa
  const sunucu = sayfalama?.sunucu ?? null
  // Sütun kuralı teklifleri gizliyor: tablo, grafik ve toplam ÇİZİLMEZ ("0 teklif" iddiası yok) — tek kart, neden sunucudan
  if (s.kapsamDisi) {
    return (
      <>
        {uyarilar.length > 0 && <NoticeCard kind="kismi" title="Uygulanmayan süzgeç">{uyarilar.join(' · ')}</NoticeCard>}
        <div data-testid="rapor-kapsam-disi">
          <ApiKapsamDisi tur={s.kapsamDisi.tur === 'talep' ? 'talep' : 'teklif'} />
        </div>
      </>
    )
  }
  const birim = s.kayitBirimi === 'teklif' ? 'Teklif' : s.kayitBirimi === 'talep' ? 'Talep kalemi' : 'Kalem'
  // Tur 63-E: başlık = KISA ad; tam ad + açıklama başlığın (i) bilgisinde ve native ipucunda, baskıda sayfa altında
  const basliklar = tabloBasliklari(s, birim)
  const head = basliklar.map((b) => b.kisa)
  const headIpucu = basliklar.map(baslikIpucu)
  const baskiNotlari = baskiAciklamalari(s, basliklar)
  const turler = [...s.sutunlar.map((c) => (c.tur === 'money' ? 'tutar' : 'metin')), ...s.olculer.map(() => 'sayi'), ...(kayitSutunuVar(s) ? ['sayi'] : [])] as SutunTuru[]
  // Tur 50-A: ekranda en çok bir sayfa — sunucu sayfası geldiyse olduğu gibi; değilse taban satırları istemcide sayfalanır
  const yaprakSayisi = s.satirlar.filter((r) => r.tur !== 'grup').length
  const toplamN = sunucu ? sunucu.satir : yaprakSayisi
  const off = sunucu ? sunucu.offset : Math.min(sp.offset, Math.max(0, (Math.ceil(yaprakSayisi / sp.limit) - 1) * sp.limit))
  const sayfaS = sunucu ? s : { ...s, satirlar: motorSayfasi(s.satirlar, off, sp.limit) }
  const duzen = tabloDuzeni(sayfaS)
  const pv = s.pivot
  const ks = s.karsilastirma
  const yapraklar = s.satirlar.flatMap((r, i) => (r.tur === 'grup' ? [] : [{ i, r }]))
  const anaKolonlar = anaTabloKolonlari(s, birim)
  const anaTurler: Record<string, SutunTuru> = Object.fromEntries([
    ...s.sutunlar.map((c) => [`s_${c.key}`, c.tur === 'date' ? 'tarih' : c.tur === 'money' ? 'sayi' : 'metin'] as const),
    ...s.olculer.map((m) => [`o_${m.key}`, 'sayi'] as const),
    ['kalem', 'sayi'] as const,
  ])
  const toplamHucre = toplamHucreleri(s, `Toplam · ${fmtInt(s.toplam.satir) ?? '—'} satır`)
  const tabanNotu = s.olculer.some((m) => !m.additive)
    ? ` Oran, ortalama ve farklı sayımlar satırlardan toplanmaz; her düzeyde ${s.kayitBirimi === 'teklif' ? 'tekliflerden' : s.kayitBirimi === 'talep' ? 'talep kalemlerinden' : 'kalemlerden'} yeniden hesaplanır.`
    : ''
  return (
    <>
      {uyarilar.length > 0 && <NoticeCard kind="kismi" title="Uygulanmayan süzgeç">{uyarilar.join(' · ')}</NoticeCard>}
      {s.veriYok && <NoticeCard kind="veri-yok" title="Teklif verisi görünmüyor">{`${s.veriYok}. Sayılar “veri yok”, 0 değil.`}</NoticeCard>}
      {suz?.tabloFiltresi?.tavanAsildi && (
        <NoticeCard kind="kismi" title="Tablo filtresi kısmi">
          {`Filtre yalnız ilk ${fmtInt(suz.tabloFiltresi.tavan ?? 5000) ?? '5.000'} satırda uygulandı — raporu daralt.`}
        </NoticeCard>
      )}
      {grafik && <RaporGrafik g={grafik} baslik={baslik} suzgec={suzgecMetni(s)} />}
      {/* Tur 86-he / 88-C: "Her satır bir …" başlığı ve tablo içi ad + süzgeç satırı ekranda yok (her genişlik; süzgeç raporun
          cümle satırında, baskıda tablo başında); telefonda sütun "Tanım" yazıları yerine tanımlar "Bu sayfa hakkında"da */}
      {telefon &&
        basliklar.map((b, j) =>
          headIpucu[j] ? (
            <Bilgi key={`tanim-${j}`} label={`${b.kisa}: tanım`} title={b.ad} testId={`baslik-bilgi-tel-${j}`}>
              {b.aciklama ?? b.ad}
            </Bilgi>
          ) : null,
        )}
      <Card
        className="dui-rapor-ana-tablo"
        sub={!telefon && s.gruplar.length ? `Ayırım: ${s.gruplar.map((g) => g.title).join(' › ')}` : undefined}
        right={cikarma?.anahtar}
      >
        {cikarma?.tumuCikti ? (
          <EmptyState kind="veri-yok" title="veri yok" testId="rapor-tumu-cikti">
            Raporun tüm satırları çıkarıldı. Toplam gösterilmez — 0 değil, hesaplanacak kayıt yok. Aşağıdaki listeden Geri al.
          </EmptyState>
        ) : (
        // Mesaj 30 yayma (Z1) + Z5: tablo filtresi veri satırlarında (grup satırı değil). Süzülünce grup ve Toplam
        // satırları SUNUCUNUN aynı `tf` ile yeniden hesapladığı sonuçtan (süzülen satırların kayıtlarından; oran /
        // ortalama satırlardan toplanmaz) — o sonuç yokken / satır sayısı ekrandakiyle tutmazken gizlenir (tümün
        // toplamı süzülmüş satırların yanında durmaz).
        <IstemciFiltreliTablo
          tablo={tabloKimligi}
          rows={yapraklar}
          columns={anaKolonlar}
          turler={anaTurler}
          onTf={onTf}
          onIndirmeEki={onIndirmeEki}
          onSira={() => setSp({ ...sp, offset: 0 })}
          // Tur 69-A: telefonda kart (başlık yok) → çatıda "Sırala" menüsü, aynı `siraDegis`
          telefonSiralama
          satirKimligi={(x) => x.i}
          tamYuklu={!sunucu}
          tumunuYukle={sayfalama?.tumunuYukle}
          toplamSatir={sunucu?.satir ?? null}
          toplamMetni={(rs) => {
            // Tur 50 (KAPI ölçümü): çatı "toplam veri yok" diyordu, sunucu tüm satırların toplamını biliyor. Süzülmemişken
            // ilk TL ölçüsünün TÜM satırlardan toplamı; süzülünce toplam Toplam satırında (süzülen sonuçtan) okunur.
            const para = s.olculer.find((m) => m.bicim === 'para' && m.additive)
            if (rs.length !== yapraklar.length) return 'toplam Toplam satırında'
            if (!para) return null
            const n = s.toplam.n[para.key]
            const disarida = n !== null && n !== undefined && s.toplam.kalem !== null ? s.toplam.kalem - n : 0
            return `toplam ${fmtOlcu(s.toplam.degerler[para.key], para.bicim)} · tümünden${disarida > 0 ? ` (${fmtInt(disarida)} kalem kursuz, dışarıda)` : ''}`
          }}
        >
          {(bh, f) => {
            const idx = f.columns.map((c) => anaKolonlar.findIndex((a) => a.key === c.key))
            const sec = <X,>(xs: readonly X[]): X[] => idx.map((i) => xs[i] as X)
            // Tur 67-A H4: başlıkla sıralanınca düz liste (grup satırları sıralamayla anlamını yitirir) — süzülen gibi
            // istemcide, listenin tamamında; sunucunun gruplu yeniden hesabı (sırasız) kullanılmaz
            const duz = f.filtreli || !!f.sira
            const yeni = !f.sira && f.filtreli && suz && suz.satirlar.filter((r) => r.tur === 'satir').length === f.rows.length ? suz : null
            // süzülünce sayfalama süzülen satırlarda (liste tümüyle istendi); sayaç süzülenlerin tamamından
            const fN = duz ? f.rows.length : toplamN
            const fOff = duz ? Math.min(sp.offset, Math.max(0, (Math.ceil(fN / sp.limit) - 1) * sp.limit)) : off
            const yeniSayfa = yeni ? motorSayfasi(yeni.satirlar, fOff, sp.limit) : null
            const yeniDuzen = yeni && yeniSayfa ? tabloDuzeni({ ...yeni, satirlar: yeniSayfa }) : null
            const no = (k: string) => Number(k.slice(1))
            const bul = yeniSayfa ? (k: string) => yeniSayfa[no(k)] : duz ? (k: string) => s.satirlar[no(k)] : (k: string) => sayfaS.satirlar[no(k)]
            const sonSayfa = fOff + sp.limit >= fN
            const ekBas = cikarma ? [''] : []
            const anaBloklar: GroupTableBlock[] = yeniDuzen
              ? yeniDuzen.bloklar.map((b) => ({ ...b, rows: b.rows.map((r) => ({ ...r, cells: sec(r.cells) })) }))
              : duz
                ? [{ key: 'suz', rows: f.rows.slice(fOff, fOff + sp.limit).map((x) => ({ key: `s${x.i}`, cells: f.columns.map((c) => c.cell(x)) })) }]
                : duzen.bloklar.map((b) => ({ ...b, rows: b.rows.map((r) => ({ ...r, cells: sec(r.cells) })) }))
            const ck = cikarma?.cikarilanlar
            const cikBlok: GroupTableBlock[] =
              cikarma && ck && ck.satirlar.length > 0 && sonSayfa
                ? [
                    {
                      key: 'cikarilanlar',
                      rows: [
                        { key: 'cik-ayrac', tone: 'sep' as const, only: 'screen' as const, cells: [`Çıkarılanlar · ${fmtInt(ck.satir) ?? '—'} · toplama girmez`] },
                        ...ck.satirlar.map((c, j) => ({ key: `cik${j}`, tone: 'hatch' as const, only: 'screen' as const, cells: [...sec(satirHucreleri(s, c.satir)), ck.durum(c)] })),
                      ],
                    },
                  ]
                : []
            const tfSayac = `${fmtInt(f.rows.length) ?? '—'} / ${fmtInt(yapraklar.length) ?? '—'} satır`
            return (
              <>
                <GroupTable
                  label="Rapor tablosu"
                  // Tur 67-A H4: başlığa tıkla → sıralama (ilk tık azalan, ikinci artan), listenin tamamında
                  sorted={f.sira ? (() => { const i = f.columns.findIndex((c) => c.key === f.sira?.key); return i >= 0 ? i : null })() : null}
                  sortDir={f.sira?.dir ?? 'desc'}
                  onSort={(i) => {
                    const c = f.columns[i]
                    if (c) f.siraDegis(c.key)
                  }}
                  sortable={[...f.columns.map((c) => !!c.sortValue), ...(cikarma ? [false] : [])]}
                  head={[...sec(head), ...ekBas]}
                  headTitle={[...sec(headIpucu), ...(cikarma ? [null] : [])]}
                  turler={[...sec(turler), ...(cikarma ? (['durum'] as SutunTuru[]) : [])]}
                  keep={[...sec(kisaSutunlar(s)), ...(cikarma ? [true] : [])]}
                  // Tur 88-C2 (yazısız (i) yok, sütun başında "Tanım" yok): tanım başlığın ipucunda (headTitle, üzerine gelince)
                  basEki={(i) => bh.basEki(f.columns[i]?.key ?? '')}
                  basSinifi={(i) => bh.basSinifi(f.columns[i]?.key ?? '')}
                  blocks={cikarma ? [...cikarmaBezemesi(anaBloklar, bul, cikarma), ...cikBlok] : anaBloklar}
                  printChunk={BASKI_PARCA}
                  caption={[`${baslik} · ${suzgecMetni(s)}`]}
                  foot={{
                    cells: [
                      ...(yeni
                        ? sec(toplamHucreleri(yeni, `Toplam · tablo filtresi ${tfSayac}`))
                        : f.filtreli
                          ? f.columns.map((_, i) => (i === 0 ? `Tablo filtresi · ${tfSayac}` : ''))
                          : sec(toplamHucre)),
                      ...ekBas,
                    ],
                    // Tur 78-p: baskıda açıklama bloğu yok; kesilen satır ve filtre bilgisi tablonun altındaki tek satırda
                    note: baski ? undefined : (
                      <>
                        {`${dayanakMetni(s)}${tabanNotu}`}
                        {yeni ? (
                          ' Tablo filtresi açık: grup ara toplamları ve Toplam süzülen satırların kayıtlarından yeniden hesaplandı.'
                        ) : f.filtreli ? (
                          ' Tablo filtresi açık: grup ve Toplam satırları gizli (tümün toplamıdır).'
                        ) : f.sira ? (
                          ' Başlıkla sıralandı: grup ara toplamları gizli, satırlar listenin tamamında sıralı; Toplam tüm satırlardan.'
                        ) : null}
                        {baskiNotlari.length > 0 && (
                          <span className="dui-printonly" data-testid="baski-kisaltmalar">{` Kısaltmalar: ${baskiNotlari.join(' · ')}.`}</span>
                        )}
                      </>
                    ),
                  }}
                />
                {f.filtreli && f.rows.length === 0 && <NoData>bu filtrelerle satır yok</NoData>}
                {fN > 0 && <RaporSayfalama offset={fOff} limit={sp.limit} toplam={fN} onDegis={(x) => setSp(x)} />}
                <p className="dui-printonly dui-baski-dayanak" data-testid="rapor-baski-dayanak">
                  {baskiDayanakMetni(s, [baskiSatirNotu(duz ? Math.min(sp.limit, Math.max(0, fN - fOff)) : duzen.basilan, fN, fOff), f.filtreli ? 'tablo filtresi açık' : null])}
                </p>
              </>
            )
          }}
        </IstemciFiltreliTablo>
        )}
      </Card>
      {/* Tur 78-p: eylem çubuğundaki "Sütunlar" yalnız ana tablonun */}
      <SutunDugmesiYeriContext.Provider value={null}>
      {pv && (
        <Card className="dui-printbreak" title={`Çapraz tablo · satırda: ${pv.satirTitle} · sütunda: ${pv.sutunTitle} · sayı: ${pv.deger.title}`}>
          {/* Mesaj 31 durum "çapraz tablo kesildi · telefon": ilk sütun sabit, yana kaydırılır; kaç sütun olduğu söylenir */}
          {telefon && pv.sutunlar.length > 2 && (
            <p className="muted dui-noprint" data-testid="capraz-kaydir">
              {`${fmtInt(pv.sutunlar.length) ?? '—'} sütun · yana kaydırın. İlk sütun sabit.`}
            </p>
          )}
          {/* Tur 60-D (BORC B4): satır sınırı aşıldıysa tablonun ÜSTÜNDE açık işaret — "ilk N / toplam M" (sessiz kesme yok) */}
          {pv.kesilen > 0 && (
            <p className="muted" data-testid="capraz-kesik">
              {pivotSatirNotu(pv)}
            </p>
          )}
          <div className="dui-gtable--ilk-sabit">
          <FiltreliGrupTablo
            tablo="rapor-pivot"
            label="Çapraz tablo"
            rows={pv.satirlar.map((r, i) => ({ ...r, i }))}
            rowKey={(r) => `p${r.i}`}
            columns={pivotKolonlari(pv)}
            caption={[`${baslik} · ${suzgecMetni(s)}`]}
            printChunk={BASKI_PARCA}
            foot={(filtreli, rows, cols) => ({
              cells: filtreli
                ? cols.map((_, i) => (i === 0 ? `Tablo filtresi · ${fmtInt(rows.length) ?? '—'} / ${fmtInt(pv.satirlar.length) ?? '—'} satır` : ''))
                : pivotToplamlari(pv, cols.map((c) => c.key)),
              // "Para birimi başına" tümün toplamıdır: tablo filtresi açıkken yazılmaz (Toplam satırı gibi gizli)
              note: `— = o kesişimde veri yok (0 değil).${pv.kesilen ? ` ${pivotSatirNotu(pv)}` : ''}${pivotSutunNotu(pv)}${
                filtreli
                  ? ' Tablo filtresi açık: Toplam ve para birimi başına toplamlar gizli (tümün toplamıdır).'
                  : ` Para birimi başına: ${pv.paraBirimleri
                      .map((p) => `${fmtPara(p.tutar, p.pb)}${p.kurYok ? ` (kur yok ${fmtInt(p.kurYok)} kalem, TL toplamından hariç)` : ''}`)
                      .join(' · ')}`
              }`,
            })}
          />
          </div>
        </Card>
      )}
      {ks && (
        <Card className="dui-printbreak" title={`Karşılaştırma · ${ks.boyut} · ${ks.olcu.title}`} sub={`Önceki dönem ${fmtDate(ks.c1.bas)} – ${fmtDate(ks.c1.bit)} · Bu dönem ${fmtDate(ks.c2.bas)} – ${fmtDate(ks.c2.bit)}`}>
          {ks.kilit && <NoticeCard kind="bilgi" title="Fark çizilmez">{karsilastirmaKilidi(ks.kilit)}</NoticeCard>}
          <FiltreliGrupTablo
            tablo="rapor-karsilastirma"
            label="Karşılaştırma tablosu"
            rows={ks.satirlar.map((r, i) => ({ ...r, i }))}
            rowKey={(r) => `k${r.i}`}
            columns={karsilastirmaKolonlari(ks.boyut, ks.olcu.bicim)}
            caption={[`${baslik} · Karşılaştırma · ${ks.olcu.title} · Önceki dönem ${fmtDate(ks.c1.bas)} – ${fmtDate(ks.c1.bit)} · Bu dönem ${fmtDate(ks.c2.bas)} – ${fmtDate(ks.c2.bit)} · ${suzgecMetni(s)}`]}
            printChunk={BASKI_PARCA}
            foot={(filtreli, rows, cols) => {
              const k = ks
              const b = k.olcu.bicim
              const tum: Record<string, string> = {
                etiket: 'Toplam',
                c1: fmtOlcu(k.toplam.c1, b),
                c2: fmtOlcu(k.toplam.c2, b),
                fark: k.toplam.fark === null ? '—' : fmtOlcu(k.toplam.fark, b),
                degisim: k.toplam.degisim === null ? '—' : (fmtPct(k.toplam.degisim, { signed: true }) ?? '—'),
              }
              return {
                cells: filtreli ? cols.map((_, i) => (i === 0 ? `Tablo filtresi · ${fmtInt(rows.length) ?? '—'} / ${fmtInt(k.satirlar.length) ?? '—'} satır` : '')) : cols.map((c) => tum[c.key] ?? ''),
                note: karsilastirmaDayanak(s),
              }
            }}
          />
        </Card>
      )}
      </SutunDugmesiYeriContext.Provider>
    </>
  )
}

/** Sol panelin daraltma eşiği (mesaj8 K5): 1280 ve altında varsayılan 48 px şerit; 1023 altında tek sütun (daraltma yok). */
export const MQ_PANEL_DAR = '(max-width: 1280px)'
export const MQ_PANEL_TEK = '(max-width: 1023px)'

/**
 * Tur 39 U2: rapor motorunun dönem (bas/bit) desteği; Dayanak/Excel "dönem" yazar. Taslak iki uç geçerli ve bas ≤ bit
 * olunca tanıma yazılır (yarım giriş raporu değiştirmez). Tarih girişi geçici olarak mevcut alan — U1'in ortak tarih
 * alanı birleşmede bununla değişir. Çağıran anahtarla (donem) yeniden kurar: efektte setState yok.
 */
function DonemKarti({ tanim, set }: { tanim: Tanim; set: (t: Tanim) => void }) {
  return (
    // Tur 88-C2 (yazısız (i) yok): kartın başlığı açıklamayı açar
    <Card
      title={
        <Bilgi label="Dönem: açıklama" title="Dönem" etiket="Dönem">
          {`${TABAN_KART[tanim.taban].tarih} · uçlar dahil`}
        </Bilgi>
      }
      gap="tight"
    >
      <DateRange
        value={tanim.donem ?? null}
        onChange={(a) => set({ ...tanim, donem: a })}
        bosEtiket="Tüm dönem"
        aciklama="Dönem seçilince yıl süzgeci uygulanmaz."
        testId="rapor-donem"
      />
      <p className="muted" data-testid="rapor-donem-notu">
        {tanim.donem ? `Dönem: ${fmtDate(tanim.donem.bas)}–${fmtDate(tanim.donem.bit)} · yıl süzgeci uygulanmaz` : 'Boş = tüm dönem (yıl süzgeci geçerli)'}
      </p>
    </Card>
  )
}

function Olusturucu({
  k,
  tanim,
  set,
  bolum,
  dar = false,
  onDar,
}: {
  k: Katalog
  tanim: Tanim
  set: (t: Tanim) => void
  /** sol: taban · ölçüler · grupla/sırala — sağ: grafik · pivot · karşılaştırma (mesaj8 K5 üç bölge) */
  bolum: 'sol' | 'sag'
  dar?: boolean
  onDar?: (dar: boolean) => void
}) {
  const tabanlar = k.tabanlar.map((t) => {
    const ad = TABAN_KART[t.key as Taban]?.ad ?? t.title
    return {
      value: t.key,
      label: t.kilitli ? `${ad} · ${t.kilitli.split(' — ')[1] ?? 'henüz yok'}` : t.kapsamDisi ? `${ad} · veri yetkiniz bu kayıtları kapsamıyor` : ad,
      disabled: t.kilitli !== null,
    }
  })
  // Tabanın KENDİ beyaz listesi: teklif tabanında yalnız teklif boyut/ölçüleri seçilebilir (sipariş ölçüsü gönderilemez)
  const sec = tabanSecenekleri(k, tanim.taban)
  const teklif = darTaban(tanim.taban)
  const boyutlar = [{ value: YOK, label: '—' }, ...sec.boyutlar.map((b) => ({ value: b.key, label: b.title }))]
  const olculer = sec.olculer.filter((o) => !o.kilitli)
  const kilitli = sec.olculer.filter((o) => o.kilitli)
  // Tur 49-Q: bu türde seçilemeyen sayı/ayırım soluk + nedeniyle (seçilemez; kullanıcı "en azından görmek isterim")
  const olcuYok = secilemeyenler(k, tanim.taban, 'olcu')
  const boyutYok = secilemeyenler(k, tanim.taban, 'boyut').map((b) => ({ value: `yok:${b.key}`, label: `${b.title} · ${b.neden}`, disabled: true }))
  // birimi satıra göre değişen sayılar (miktar, ort. birim fiyat): çapraz tablo / karşılaştırma ile birlikte olmaz (sunucu 400)
  const birimli = birimliSecili(tanim, k)
  const birimliEngel = (o: { key: string; bicim?: string | null }) =>
    !tanim.olculer.includes(o.key) && birimliOlcu(o.key, o.bicim) && (tanim.pivot !== null || tanim.karsilastirma !== null)
  const grup = (i: number, v: string) => {
    const g = [...tanim.gruplar]
    if (v === YOK) g.splice(i)
    else g[i] = v
    set({ ...tanim, gruplar: g.filter((x, j) => x && g.indexOf(x) === j) })
  }
  const olcuDegis = (key: string, acik: boolean) => {
    const o = acik ? [...tanim.olculer, key] : tanim.olculer.filter((x) => x !== key)
    if (!o.length) return
    const alan = tanim.siralama.alan.startsWith('olcu:') && !o.includes(tanim.siralama.alan.slice(5)) ? `olcu:${o[0]}` : tanim.siralama.alan
    set({ ...tanim, olculer: o, siralama: { ...tanim.siralama, alan } })
  }
  const bugun = new Date().getFullYear()
  // üç bölge (mesaj8 K5; Tur 61-A3: YapisikPanel): sol ve sağ panel ekrana sığarsa üst çubuğun altında yapışık, sığmazsa
  // sayfada akar — kendi içinde kaymaz;
  // sol panel 48 px şeride daralır; baskıda paneller yok
  if (bolum === 'sol' && dar)
    return (
      <YapisikPanel ogeTuru="aside" className="dui-sidenav-layout__side dui-sidenav-layout__side--dar dui-noprint" aria-label="Kaynak ve dönem" data-dar="true">
        <Button icon="chevron-right" label="Kaynak ve dönem panelini aç" aria-expanded={false} onClick={() => onDar?.(false)} />
      </YapisikPanel>
    )
  if (bolum === 'sol')
    return (
    <YapisikPanel ogeTuru="aside" className="dui-sidenav-layout__side dui-noprint" aria-label="Kaynak ve dönem" data-dar="false">
      {onDar && (
        <span className="dui-sidenav-layout__toggle">
          <Button icon="chevron-left" label="Kaynak ve dönem panelini daralt" aria-expanded onClick={() => onDar(true)} />
        </span>
      )}
      {/* Mesaj 31 karar 11: Gelişmiş görünüm de sade kelimelerle — Kaynak ve dönem · Sayılar ve gösterim · Önizleme */}
      <Card title="Neyin raporu" sub="her satır bir" gap="tight">
        <Select aria-label="Neyin raporu" options={tabanlar} value={tanim.taban} onChange={(e) => set(tabanDegistir(tanim, e.currentTarget.value as Taban, k))} />
        {teklif && (
          <p className="muted">
            {TABAN_KART[tanim.taban].sinir}
            {tanim.taban === 'teklif' && k.teklif?.kurKurali ? ` Kur kuralı — ${k.teklif.kurKurali}` : ''}
          </p>
        )}
      </Card>
      <DonemKarti key={tanim.donem ? `${tanim.donem.bas}/${tanim.donem.bit}` : 'yok'} tanim={tanim} set={set} />
      <Card title="Sayılar" sub={`${tanim.olculer.length} / ${olculer.length} seçili`} gap="tight">
        {olculer.map((o) => (
          <Checkbox
            key={o.key}
            label={o.title}
            hint={birimliEngel(o) ? 'çapraz tablo ya da karşılaştırma açıkken seçilemez' : undefined}
            disabled={birimliEngel(o)}
            checked={tanim.olculer.includes(o.key)}
            onChange={(e) => olcuDegis(o.key, e.currentTarget.checked)}
          />
        ))}
        {/* Tur 63-D (ekran kuralı: sol panel ana alandan kat kat uzun, asimetrik): seçilemeyen sayılar tek satırlık
            açılır özette — gizlenmez, nedeniyle birlikte bir tıkta görünür */}
        {kilitli.length + olcuYok.length > 0 && (
          <details className="dui-acilir-ozet" data-testid="gelismis-secilemeyen-sayilar">
            <summary>
              Seçilemeyen <span className="dui-num">{kilitli.length + olcuYok.length}</span> sayı
            </summary>
            {kilitli.map((o) => (
              <Checkbox key={o.key} label={o.title} hint={o.kilitli ?? undefined} disabled checked={false} onChange={() => undefined} />
            ))}
            {olcuYok.map((o) => (
              <Checkbox key={`yok:${o.key}`} label={o.title} hint={o.neden} disabled checked={false} onChange={() => undefined} />
            ))}
          </details>
        )}
      </Card>
      <Card title="Ayırım ve sıralama" sub={`en çok ${AYIRIM_EN_COK}`} gap="tight">
        {Array.from({ length: Math.min(tanim.gruplar.length + 1, AYIRIM_EN_COK) }, (_, i) => (
          <Field key={i} label={`${i + 1}. ayırım`}>
            <Select aria-label={`${i + 1}. ayırım`} options={[...boyutlar, ...boyutYok]} value={tanim.gruplar[i] ?? YOK} onChange={(e) => grup(i, e.currentTarget.value)} />
          </Field>
        ))}
        <Field label="Sırala">
          <Select
            aria-label="Sırala"
            options={[...tanim.olculer.map((m) => ({ value: `olcu:${m}`, label: sec.olculer.find((o) => o.key === m)?.title ?? m })), { value: 'etiket', label: 'Ad' }]}
            value={tanim.siralama.alan}
            onChange={(e) => set({ ...tanim, siralama: { ...tanim.siralama, alan: e.currentTarget.value } })}
          />
        </Field>
        <Segmented
          label="Sıralama yönü"
          options={[
            { value: 'azalan', label: 'Büyükten küçüğe' },
            { value: 'artan', label: 'Küçükten büyüğe' },
          ]}
          value={tanim.siralama.yon}
          onChange={(v) => set({ ...tanim, siralama: { ...tanim.siralama, yon: v } })}
        />
        <Field label="Satır sınırı" hint="Boş = tüm satırlar (sayfa sayfa); 1–5.000 = en çok o kadar. Toplamlar her zaman tüm satırlardan">
          <TextInput
            aria-label="Satır sınırı"
            inputMode="numeric"
            placeholder="Tümü"
            value={tanim.limit === undefined ? '' : String(tanim.limit)}
            onChange={(e) => {
              // Tur 51-A: varsayılan sınır yok (eskiden 1.000) — boş bırakılırsa tüm satırlar
              const ham = e.currentTarget.value.trim()
              if (ham === '') {
                set({ ...tanim, limit: undefined })
                return
              }
              const n = Number(ham)
              if (Number.isInteger(n) && n >= 1 && n <= 5000) set({ ...tanim, limit: n })
            }}
          />
        </Field>
      </Card>
    </YapisikPanel>
    )
  return (
    <YapisikPanel ogeTuru="aside" className="dui-sidenav-layout__side dui-sidenav-layout__side--sag dui-noprint" aria-label="Sayılar ve gösterim">
      <Card title="Grafik" gap="tight">
        {/* Tur 88-C (karar: "liste yapamadın mı?"): dar panelde üç satıra sarkan grafik kutuları tek satır seçiciye iner
            ("Grafik türü: Yalnız tablo ▾"); sığan genişlikte çip kalır — sihirbazdaki seçimle aynı parça */}
        <WizardSecim
          ad="Grafik türü"
          secenekler={GRAFIK_SECENEKLERI.map((g) => ({ value: g.value, label: g.label, ek: g.hint }))}
          deger={tanim.grafik ?? 'tablo'}
          onSec={(v) => set({ ...tanim, grafik: v === 'tablo' ? null : (v as Exclude<GrafikSecim, 'tablo'>) })}
        />
        <p className="muted">Pasta, radar, 3B ve ikili eksen yok. Farklı para birimi aynı eksene konmaz.</p>
      </Card>
      {teklif ? (
        <Card title="Çapraz tablo ve karşılaştırma" gap="tight">
          <p className="muted">{TABAN_KART[tanim.taban].sinir} Ayırım ve grafik kullanılabilir.</p>
        </Card>
      ) : (
      <>
      <Card title="Çapraz tablo" gap="tight">
        <Checkbox
          label="Çapraz tablo ekle"
          hint={birimli.length && tanim.pivot === null ? birimliNedeni(birimli, 'çapraz tablo') : undefined}
          disabled={birimli.length > 0 && tanim.pivot === null}
          checked={tanim.pivot !== null}
          onChange={(e) => set({ ...tanim, pivot: e.currentTarget.checked ? { satir: 'firma', sutun: 'ay', deger: tanim.olculer[0] ?? 'harcama' } : null })}
        />
        {tanim.pivot && (
          <>
            <Field label="Satırda">
              <Select aria-label="Çapraz tablo satırda" options={boyutlar.slice(1)} value={tanim.pivot.satir} onChange={(e) => tanim.pivot && set({ ...tanim, pivot: { ...tanim.pivot, satir: e.currentTarget.value } })} />
            </Field>
            <Field label="Sütunda">
              <Select aria-label="Çapraz tablo sütunda" options={boyutlar.slice(1)} value={tanim.pivot.sutun} onChange={(e) => tanim.pivot && set({ ...tanim, pivot: { ...tanim.pivot, sutun: e.currentTarget.value } })} />
            </Field>
            <Field label="Hangi sayı">
              <Select aria-label="Çapraz tablo hangi sayı" options={olculer.map((o) => ({ value: o.key, label: o.title }))} value={tanim.pivot.deger} onChange={(e) => tanim.pivot && set({ ...tanim, pivot: { ...tanim.pivot, deger: e.currentTarget.value } })} />
            </Field>
          </>
        )}
      </Card>
      <Card title="Karşılaştır" sub="fark = Bu − Önceki" gap="tight">
        <Checkbox
          label="Önceki dönemle karşılaştır"
          hint={birimli.length && tanim.karsilastirma === null ? birimliNedeni(birimli, 'karşılaştırma') : undefined}
          disabled={birimli.length > 0 && tanim.karsilastirma === null}
          checked={tanim.karsilastirma !== null}
          onChange={(e) =>
            set({
              ...tanim,
              karsilastirma: e.currentTarget.checked
                ? tanim.donem
                  ? { c1: { bas: `${Number(tanim.donem.bas.slice(0, 4)) - 1}${tanim.donem.bas.slice(4)}`, bit: `${Number(tanim.donem.bit.slice(0, 4)) - 1}${tanim.donem.bit.slice(4)}` }, c2: tanim.donem }
                  : { c1: { bas: `${bugun}-01-01`, bit: `${bugun}-03-31` }, c2: { bas: `${bugun}-04-01`, bit: `${bugun}-06-30` } }
                : null,
            })
          }
        />
        {tanim.karsilastirma &&
          (['c1', 'c2'] as const).map((c) => {
            const ad = c === 'c1' ? 'Önceki dönem' : 'Bu dönem'
            // Tur 88-C: alan adı etikette; düğmede yalnız tarih (ad iki kez yazılmaz, dar panelde kesilmez)
            return (
              <Field key={c} label={ad}>
                <DateRange
                  value={tanim.karsilastirma?.[c] ?? null}
                  onChange={(a) => tanim.karsilastirma && a && set({ ...tanim, karsilastirma: { ...tanim.karsilastirma, [c]: a } })}
                  onek=""
                  bosEtiket={ad}
                  testId={`rapor-kars-${c}`}
                />
              </Field>
            )
          })}
      </Card>
      </>
      )}
    </YapisikPanel>
  )
}

/** Anahtar sırasından bağımsız biçim: nesne anahtarları sıralanır, tanımsız alan düşer; dizi sırası korunur
 *  (grup ve ölçü sırası raporu değiştirir). */
function kanonik(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(kanonik)
  if (v && typeof v === 'object') {
    const o = v as Record<string, unknown>
    return Object.fromEntries(
      Object.keys(o)
        .filter((k) => o[k] !== undefined)
        .sort()
        .map((k) => [k, kanonik(o[k])]),
    )
  }
  return v
}

/** Kayda giden gövdenin (tanım + süzgeç + grafik) normalize imzası: iki imza eşitse Kaydet aynı raporu yazar.
 *  Alan süzgeçleri adres biçimine çevrilir ve sıralanır (aynı seçimin farklı yazımı değişiklik sayılmaz). */
export function tanimImzasi(t: Tanim, sz: { firma: number | null; yil: number | null; f: string[] }): string {
  const f = readSuzgecler(sz.f).secimler.map(formatF).sort()
  return JSON.stringify(kanonik(kayitTanimi(tanimJson(t, { firma: sz.firma, yil: sz.yil, f }), t.grafik)))
}

/** Rapor adı uzunluk sınırı — sayfa satırında yerinde düzenleme ve Kaydet penceresi aynı sınırı kullanır */
const AD_SINIRI = 80

/** Canlı sayı 300 ms bekleme sonrası yeniden sayılır (Mesaj 31 not 8): yazarken her tuşta istek gitmez. */
function useGecikmeli<T>(v: T, ms = 300): T {
  const [d, setD] = useState(v)
  useEffect(() => {
    const h = window.setTimeout(() => setD(v), ms)
    return () => window.clearTimeout(h)
  }, [v, ms])
  return d
}

const adimOku = (v: string | null): AdimNo | null => {
  const n = Number(v)
  return Number.isInteger(n) && n >= 1 && n <= 6 ? (n as AdimNo) : null
}

export function RaporOlusturucuPage({ izinler: izinlerProp }: { izinler?: RaporIzinleri } = {}) {
  const me = useContext(MeContext)
  // Tur 50-M: rol izinleri (rapor.paylas/zamanla/kur, Tur 50-C) — prop verilmezse /me'den; asıl kilit sunucuda
  const rolIzni = useRaporIzinleri()
  const izinler = { paylas: izinlerProp?.paylas ?? rolIzni.paylas, zamanla: izinlerProp?.zamanla ?? rolIzni.zamanla, kur: izinlerProp?.kur ?? rolIzni.kur }
  const { id } = useParams()
  const [sp, setSp] = useSearchParams()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const { firma, yil, suzgec, setFirma } = useFilters()
  const telefon = useMedia(MQ_PHONE)
  // Tur 78-p: "Sütunlar" düğmesi eylem çubuğunda, PDF'in yanında
  const [sutunYeri, setSutunYeri] = useState<HTMLElement | null>(null)
  const raporId = id && /^\d{1,12}$/.test(id) ? Number(id) : null
  // sol panel daraltma (mesaj8 K5): 1280 ve altında varsayılan daraltılmış; kullanıcı seçimi oturum içinde kalır
  const dar1280 = useMedia(MQ_PANEL_DAR)
  const tekSutun = useMedia(MQ_PANEL_TEK)
  const [dar, setDar] = useState<boolean | null>(null)
  const panelDar = !tekSutun && (dar ?? dar1280)
  const sablon = SABLONLAR.find((s) => s.key === sp.get('sablon'))
  // Yerel düzenleme hangi rapora aitse onunla anılır; yoksa kayıtlı tanım / şablon / boş tanım gösterilir
  const [duzen, setDuzen] = useState<{ id: number | null; t?: Tanim; ad?: string; paylas?: boolean }>({ id: raporId })
  const [pencere, setPencere] = useState(false)
  // Raporlar 3/3: kayıtlı raporun sahibi paylaşır ve zamanlar (karar 7–8)
  const [paylasPencere, setPaylasPencere] = useState(false)
  const [zamanla, setZamanla] = useState(false)
  const [hata, setHata] = useState<string | null>(null)
  const yuklendi = useRef<number | null>(null)

  const katalogQ = useApiGet('/api/raporlar/katalog')
  const katalog = useMemo(() => katalogOku(katalogQ.data), [katalogQ.data])
  // Kendin kur (Mesaj 28 karar 6): `?hazir=<kimlik>` — hazır raporun motor tanımıyla başlar; kayıt KOPYA olur (hazır değişmez)
  const hazirId = raporId === null ? sp.get('hazir') : null
  const hazir = useMemo(() => (hazirId ? (tumRaporlar(konularOku(katalogQ.data)).find((r) => r.id === hazirId) ?? null) : null), [hazirId, katalogQ.data])
  // Tur 77: `&varyant=tesis` — "Tesise göre"nin motor tanımıyla başlar (kapı kapalıyken katalog vermez, hazır tanıma düşer);
  // ekranda süzülen aralık aynen gelir. Satır çıkarma hazır rapora değil bu tanımın kopyasına ait: kaynak hazır sayılmaz.
  const varyantBas = sp.get('bas')
  const varyantBit = sp.get('bit')
  const varyantTanim = useMemo(() => {
    const t = sp.get('varyant') === 'tesis' ? motorTanimi(hazir?.motorVaryant ?? null) : null
    return t && varyantBas && varyantBit ? { ...t, donem: { bas: varyantBas, bit: varyantBit } } : t
  }, [sp, hazir, varyantBas, varyantBit])
  const hazirTanim = useMemo(() => varyantTanim ?? motorTanimi(hazir?.motor ?? null), [varyantTanim, hazir])
  // Tur 79: motor tanımı olmayan hazır rapor (ör. medyan sayıları motorda yok) kopyalanamaz. Boş tanımla "<soru> (kopyam)" diye açılıp
  // Firma/Harcama göstermez: "Benzerini kur" yolu gibi konuya en yakın türden başlar, başlık ve çıkarma hazır rapora bağlanmaz.
  const hazirMotorsuz = hazir !== null && hazirTanim === null
  const hazirKaynak = varyantTanim || hazirMotorsuz ? null : hazirId
  // Mesaj 31: "Benzerini kendim kurayım" (hazır sayfadan) — konuya en yakın türle adım 2'den başlar
  const benzer = raporId !== null ? null : hazirMotorsuz ? hazir.konu : hazirId ? null : sp.get('benzer')
  const listeQ = useApiGet('/api/raporlar', undefined, { enabled: raporId !== null })
  const kayitli = useMemo(() => {
    const l = Array.isArray(listeQ.data) ? (listeQ.data as Record<string, unknown>[]) : []
    return l.find((r) => r.id === raporId) ?? null
  }, [listeQ.data, raporId])

  const kayitliTanim = useMemo(() => (kayitli ? tanimOku(kayitli.tanim) : null), [kayitli])
  const yerel = duzen.id === raporId ? duzen : { id: raporId }
  const benzerTanim = useMemo(() => (benzer ? { ...BOS_TANIM, taban: benzerTaban(benzer) } : null), [benzer])
  const tanimHam = yerel.t ?? kayitliTanim ?? hazirTanim ?? sablon?.tanim ?? benzerTanim ?? BOS_TANIM
  // Madde 5: ekranı kapalı taban katalogda yok — kayıtsız tanım (boş/şablon) ilk açık tabana iner; kayıtlı rapor
  // değiştirilmez (sunucu ekran kapısı yanıtını verir)
  const tanim = useMemo(() => {
    const ilk = katalog?.tabanlar[0]
    if (yerel.t || kayitliTanim || hazirTanim || !katalog || !ilk) return tanimHam
    if (katalog.tabanlar.some((t) => t.key === tanimHam.taban)) return benzerTanim && tanimHam === benzerTanim ? tabanDegistir(tanimHam, tanimHam.taban, katalog) : tanimHam
    return tabanDegistir(tanimHam, ilk.key as Taban, katalog)
  }, [tanimHam, yerel.t, kayitliTanim, hazirTanim, benzerTanim, katalog])
  const ad = yerel.ad ?? (kayitli ? String(kayitli.name ?? '') : hazir && !hazirMotorsuz ? (varyantTanim ? `${hazir.soru.slice(0, 56)} · tesise göre (kopyam)` : `${hazir.soru} (kopyam)`) : '')
  // ── Mesaj 31: görünüm (Sihirbaz | Gelişmiş görünüm) ve adım adreste; Gelişmiş görünüm telefonda yok (karar 5)
  const gelismisIstek = sp.get('gorunum') === 'gelismis'
  const gelismis = gelismisIstek && !telefon
  const acilisAdimi: AdimNo = raporId !== null ? 6 : hazirId || benzer ? 2 : 1
  const adim = adimOku(sp.get('adim')) ?? acilisAdimi
  const adresYaz = (f: (q: URLSearchParams) => void) =>
    setSp(
      (onceki) => {
        const q = new URLSearchParams(onceki)
        f(q)
        return q
      },
      { replace: true },
    )
  // kayıtlı rapor açılınca süzgeç adrese yazılırken görünüm ve adım korunur (efekt güncel adresi okur)
  const adresRef = useRef(sp)
  useEffect(() => {
    adresRef.current = sp
  }, [sp])
  const setAdim = (n: AdimNo) => adresYaz((q) => q.set('adim', String(n)))
  // Cevaplanan ve atlanan adımlar (raporun cümlesi + ray): kayıtlı rapor / hazır sorudan gelen rapor altı cevapla açılır (karar 10)
  const doluAcilis = raporId !== null || !!hazirId
  const [cevapDurum, setCevapDurum] = useState<{ anahtar: string; cevap: Set<number>; atlanan: Set<number>; soru: string | null }>(() => ({
    anahtar: `${raporId}|${hazirId}`,
    cevap: new Set(doluAcilis ? [1, 2, 3, 4, 5] : benzer ? [1, 2] : []),
    atlanan: new Set(),
    soru: null,
  }))
  const cd =
    cevapDurum.anahtar === `${raporId}|${hazirId}` || (raporId !== null && cevapDurum.cevap.size > 0)
      ? cevapDurum
      : { anahtar: `${raporId}|${hazirId}`, cevap: new Set(doluAcilis ? [1, 2, 3, 4, 5] : []), atlanan: new Set<number>(), soru: null }
  const cevapla = (n: number, atlandi = false) =>
    setCevapDurum((x) => {
      const c = new Set(x.anahtar === cd.anahtar ? x.cevap : cd.cevap)
      const a = new Set(x.anahtar === cd.anahtar ? x.atlanan : cd.atlanan)
      c.add(n)
      if (atlandi) a.add(n)
      else a.delete(n)
      return { anahtar: cd.anahtar, cevap: c, atlanan: a, soru: x.anahtar === cd.anahtar ? x.soru : cd.soru }
    })
  const [bildirim, setBildirim] = useState<string | null>(null)
  const gorunumDegis = (g: 'sihirbaz' | 'gelismis') => {
    if (g === 'sihirbaz') {
      const acik = gelismisAyarlar(tanim, katalog ?? ({ tabanlar: [], boyutlar: [], olculer: [], teklif: null, talep: null, yetkiNotu: null, gorunmeyen: [] } as Katalog))
      setBildirim(acik.length ? `Gelişmiş görünümde açık ayarlar duruyor: ${acik.join(' · ')}. Sihirbaz bunları silmez.` : null)
      // gelişmişte kurulan rapor sihirbazda dolu açılır (aynı rapor nesnesi)
      setCevapDurum((x) => ({ ...x, anahtar: cd.anahtar, cevap: new Set([1, 2, 3, 4, 5, ...cd.cevap]) }))
    } else setBildirim(null)
    adresYaz((q) => (g === 'gelismis' ? q.set('gorunum', 'gelismis') : q.delete('gorunum')))
  }
  const paylas = yerel.paylas ?? (kayitli ? kayitli.shared === true : false)
  const setTanim = (t: Tanim) => setDuzen({ ...yerel, t })
  const setAd = (v: string) => setDuzen({ ...yerel, ad: v })
  const setPaylas = (v: boolean) => setDuzen({ ...yerel, paylas: v })

  // Kayıtlı rapor açılınca süzgecini adrese bir kez yaz — süzgeç okuyanın kapsamında çözülmüş gelir
  useEffect(() => {
    if (!kayitli || yuklendi.current === raporId) return
    yuklendi.current = raporId
    const t = tanimOku(kayitli.tanim)
    if (!t) return
    const q = new URLSearchParams()
    // görünüm ve adım (Mesaj 31) adreste kalır; süzgeç kayıttan yazılır
    for (const k of ['gorunum', 'adim']) {
      const v = adresRef.current.get(k)
      if (v) q.set(k, v)
    }
    if (t.suzgec?.firma) q.set('firma', String(t.suzgec.firma))
    if (t.suzgec?.yil) q.set('yil', String(t.suzgec.yil))
    t.suzgec?.f.forEach((f) => q.append('f', f))
    navigate({ search: q.toString() }, { replace: true })
  }, [kayitli, raporId, navigate])

  const sz = { firma, yil, f: suzgec.f }
  const jsonAnlik = tanimJson(tanim, sz)
  const json = useGecikmeli(jsonAnlik)
  // Kayıtlı rapor açıksa rapor kimliği de gider: sunucu son çalıştırmayı YALNIZ sahibinde ve başarılı
  // çalıştırmada işler (alıcı sahibin kaydını değiştirmez)
  const calistirQ = raporId !== null ? { tanim: json, rapor_id: raporId } : { tanim: json }
  // kayıtlı rapor yüklenmeden ve 300 ms bekleme bitmeden sayılmaz (eski/yanlış tanımla istek yok)
  // Tur 50-A (Mesaj 39 karar 6): sunucudan sayfalı (50 / 100 / 500) — tüm satırlar tek seferde çizilmez (Tur 51-A:
  // varsayılan satır sınırı yok; sayfa sunucuda SQL'de kesilir, sayaç gerçek toplamı gösterir). Grafik
  // satırlardan çizildiği ve tablo filtresi listenin tamamında süzdüğü için o iki durumda liste tümüyle istenir (ekranda
  // yine bir sayfa). Toplam, KPI ve Dayanak her iki yolda TÜM satırlardan (sunucu).
  const [sayfa, setSayfa] = useRaporSayfasi(json)
  const [tumKimlik, setTumKimlik] = useState<string | null>(null)
  // Tur 63-H (Mesaj 41 E): "Çıkarılanları göster" — açıkken çalıştırma çıkarılan satırları da ayrı liste olarak döndürür
  const [cikarilanGoster, setCikarilanGoster] = useState(false)
  const cikQ = cikarilanGoster && raporId !== null ? { cikarilanlar: true } : {}
  const sayfaliIstek = { query: { ...calistirQ, ...cikQ, offset: sayfa.offset, limit: sayfa.limit } }
  // grafik: sayfalı yanıt listenin tamamıysa (tek sayfa) ikinci istek yok — grafik seçimi çalıştırmayı tekrarlamaz;
  // liste sayfadan uzunsa grafik için tümü istenir (önbellekteki sayfalı yanıttan karar: döngü yok)
  const sayfaliYanit = sayfaOku((qc.getQueryData(['api', '/api/raporlar/calistir', sayfaliIstek, json]) as { sayfa?: unknown } | undefined)?.sayfa)
  const grafikTum = tanim.grafik != null && sayfaliYanit !== null && sayfaliYanit.satir > sayfaliYanit.limit
  const tumu = tumKimlik === json || grafikTum
  const sonucIstek = tumu ? { query: { ...calistirQ, ...cikQ } } : sayfaliIstek
  // sayfa değişirken önceki sayfa ekranda kalır (tanım değişince eski sonuç tutulmaz)
  const sonucQ = useQuery({
    queryKey: ['api', '/api/raporlar/calistir', sonucIstek, json],
    queryFn: ({ signal }) => apiGet('/api/raporlar/calistir', sonucIstek, signal),
    enabled: katalog !== null && (raporId === null || listeQ.isSuccess) && json === jsonAnlik,
    placeholderData: (onceki, oncekiQ) => (oncekiQ?.queryKey[3] === json ? onceki : undefined),
  })
  const sonucVeri: unknown = sonucQ.data
  const sonuc = useMemo(() => sonucOku(sonucVeri), [sonucVeri])
  const sunucuSayfasi = useMemo(() => sayfaOku((sonucVeri as { sayfa?: unknown } | undefined)?.sayfa), [sonucVeri])
  // X7 firma renk tablosu: yalnız okuyanın görebildiği firmalardan (shell/firmaRenk)
  const firmaQ = useApiGetWithBasis('/api/analytics/companies', undefined, { enabled: tanim.grafik != null })
  const firmaRenk = useMemo<Map<string, SeriesTone>>(() => firmaRenkTablosu(firmaQ.data?.data), [firmaQ.data])
  const grafik = sonuc && tanim.grafik ? grafikVerisi(sonuc, tanim, tanim.grafik, firmaRenk) : null
  // Paylaşılan raporda okuyanın yetkisi dışında kalıp düşen süzgeç/boyut: çalıştırma uyarısı ile kayıtlı raporun
  // uyarısı birleşir (Tur 5 B1) — biri eksik gelse de alıcı süzgecin uygulandığını sanmaz
  // Teklif tabanında alan süzgeci (sipariş alanı) gönderilmez — sessiz düşmez, "Uygulanmayan süzgeç" kartında söylenir
  const alanCipi = suzgec.f.filter((x) => !x.startsWith('tesis:')).length
  const alanDusen = darTaban(tanim.taban) && alanCipi > 0 ? `${fmtInt(alanCipi)} alan çipi ${TABAN_KART[tanim.taban].ad.toLocaleLowerCase('tr-TR')} için uygulanmadı (sipariş alanı)` : null
  const uyarilar = useMemo(() => {
    const k = kayitli && Array.isArray(kayitli.warnings) ? kayitli.warnings.filter((x): x is string => typeof x === 'string') : []
    return [...new Set([...(sonuc?.uyarilar ?? []), ...k, ...(alanDusen ? [alanDusen] : [])])]
  }, [sonuc, kayitli, alanDusen])
  const baslik = ad || (kayitli ? String(kayitli.name) : sablon?.title) || 'Yeni rapor'
  // Kayıtlı raporda ad ya da tanım (taban, ölçü, grup, sıralama, süzgeç, pivot, karşılaştırma, grafik) kayıttan
  // farklıysa sunucuya henüz yazılmadı. Tanım normalize imzayla karşılaştırılır (anahtar sırası değişiklik değil).
  const kayitliImza = useMemo(
    () => (kayitliTanim ? tanimImzasi(kayitliTanim, { firma: kayitliTanim.suzgec?.firma ?? null, yil: kayitliTanim.suzgec?.yil ?? null, f: kayitliTanim.suzgec?.f ?? [] }) : null),
    [kayitliTanim],
  )
  const tanimKirli = kayitliImza !== null && tanimImzasi(tanim, { firma, yil, f: suzgec.secimler.map(formatF) }) !== kayitliImza
  const adKirli = kayitli !== null && ad !== String(kayitli.name ?? '')
  const kirli = adKirli || tanimKirli
  // Z5 (KAPI kararı 1): ekrandaki tablo filtresi Excel'e ve yeniden hesaplanan grup/Toplam'a aynı `tf` ile (sunucu
  // `tablo_filtre` kuralıyla süzer). Filtre yoksa ikinci istek atılmaz.
  const [tf, setTf] = useState<string[]>([])
  const suzQ = useApiGet('/api/raporlar/calistir', { query: { ...calistirQ, tf } }, { enabled: katalog !== null && tf.length > 0 })
  const suzulmus = useMemo(() => (tf.length ? sonucOku(suzQ.data) : null), [tf.length, suzQ.data])
  // Tur 67-A H2/H4: tablo araması + başlık sıralaması da Excel'e (indirilen satır = ekrandaki satır, aynı sırayla)
  const [indirmeEki, setIndirmeEki] = useState<TabloIndirmeEki>({})
  const excel = buildUrl('/api/raporlar/excel', null, { ...calistirQ, tf: tf.length ? tf : undefined, ...indirmeEkiSorgusu(indirmeEki) })
  // K1 (Tur 56 · Mesaj 39 karar 5): Excel yalnız eylem çubuğunun "⋯" menüsünde — tablo çatısına konmaz; adres ara/sıra taşır
  const benim = kayitli ? kayitli.mine === true : true
  const sonCalisma = kayitli && typeof kayitli.last_run_at === 'string' ? kayitli.last_run_at : null

  // Sahibin çalıştırması son çalıştırmayı günceller → listeyi tazele (kütüphane ve bu başlık aynı değeri gösterir)
  const sonucZamani = sonucQ.dataUpdatedAt
  useEffect(() => {
    if (raporId !== null && benim && sonucZamani) void qc.invalidateQueries({ queryKey: ['api', '/api/raporlar'] })
  }, [raporId, benim, sonucZamani, qc])

  // Kaydedilmemiş değişiklik (Mesaj 31 "kaydedilmedi"): sayfadan çıkarken tarayıcı sorar
  const kaydedilmemis = kirli || (raporId === null && cd.cevap.size > 1)
  useEffect(() => {
    if (!kaydedilmemis) return
    const h = (e: BeforeUnloadEvent) => {
      e.preventDefault()
    }
    window.addEventListener('beforeunload', h)
    return () => window.removeEventListener('beforeunload', h)
  }, [kaydedilmemis])

  async function kaydet(uzerine: boolean) {
    setHata(null)
    try {
      const body = { name: ad || baslik, tanim: kayitTanimi(jsonAnlik, tanim.grafik), shared: paylas }
      const r = uzerine && raporId !== null
        ? await apiSend('PUT', '/api/raporlar/{rapor_id}', { path: { rapor_id: raporId }, body })
        : // Tur 63-F2/63-H (J): kopya, kaynağın çıkarmalarını SUNUCUDA taşır — istemci `haric` göndermez, `kaynak_id` gönderir
          ((await apiSend('POST', '/api/raporlar', { body: raporId !== null ? { ...body, kaynak_id: raporId } : body })) as { id?: unknown })
      await qc.invalidateQueries({ queryKey: ['api', '/api/raporlar'] })
      setPencere(false)
      const yeni = (r as { id?: unknown } | null)?.id
      if (!uzerine && typeof yeni === 'number') {
        yuklendi.current = yeni
        setDuzen({ id: yeni, t: tanim, ad: ad || baslik, paylas })
        navigate(`/raporlar/${yeni}${window.location.search}`)
      }
    } catch (e) {
      setHata(e instanceof SendError || e instanceof Error ? sadeHata(e.message) : 'Kaydedilemedi')
    }
  }

  // ── Tur 63-H (Mesaj 41 A–F): rapordan satır çıkarma ─────────────────────────────────────────────────────────────
  const haric = useMemo(() => haricOku((sonucVeri as { haric?: unknown } | undefined)?.haric), [sonucVeri])
  // EK-H4: etkisi olmayan saklı çıkarmalar (rozete girmez; yalnız etkisiz varsa `haric` null, bölüm yine görünür)
  const etkisiz = useMemo(() => etkisizOku((sonucVeri as { haric?: unknown } | undefined)?.haric), [sonucVeri])
  const haricYetki = useMemo(() => haricYetkiOku((sonucVeri as { haric_yetki?: unknown } | undefined)?.haric_yetki), [sonucVeri])
  const cikarilanlar = useMemo(() => cikarilanlarOku((sonucVeri as { cikarilanlar?: unknown } | undefined)?.cikarilanlar), [sonucVeri])
  const kuralUyari = kuralUyarisi(sonucVeri, haric)
  const duzey = haricYetki?.duzey ?? tabanDuzeyi(tanim.taban)
  const cikarKaynagi: CikarKaynagi | null =
    raporId !== null ? { tur: 'rapor', raporId } : hazirKaynak ? { tur: 'hazir', hazirId: hazirKaynak, kapsam: hazirKapsami(sz, tanim.donem) } : null
  const genelKilit =
    cikarKaynagi === null
      ? 'Satır çıkarmak için önce raporu kaydedin'
      : tanimKirli || (raporId === null && yerel.t !== undefined)
        ? 'Önce değişiklikleri kaydedin — çıkarma kayıtlı rapora yazılır'
        : null
  const [cikar, setCikar] = useState<CikarHedef[] | null>(null)
  const [hesaplaniyorH, setHesaplaniyorH] = useState(false)
  const [notAcik, setNotAcik] = useState(false)
  const [geriBildirim, setGeriBildirim] = useState<{ mesaj: string; govde: CikarGovdesi } | null>(null)
  const [islemHata, setIslemHata] = useState<string | null>(null)
  const kuralBildirimi = useKuralBildirimi(yenidenHesapla, setIslemHata)
  const [secim, setSecim] = useState<{ anahtar: string; m: Map<number, string> }>(() => ({ anahtar: '', m: new Map() }))
  const secili = secim.anahtar === json ? secim.m : new Map<number, string>()
  // satırın sözle adı: düzeyin ad sütunları (ürün adı · kodu; kalemde ürün · sipariş no), yoksa ilk sütun
  const satirAdi = (r: Satir): string => {
    const yaz = (k: string | undefined) => {
      const v = k ? r.hucreler[k] : null
      return typeof v === 'string' || typeof v === 'number' ? String(v) : ''
    }
    const anahtarlar = (duzey ? ADI_SUTUNLARI[duzey] : undefined) ?? []
    const parca = anahtarlar.map(yaz).filter(Boolean)
    return parca.length ? parca.join(' · ') : yaz(sonuc?.sutunlar[0]?.key) || '(adsız)'
  }
  const satirKilidi = (r: Satir) =>
    genelKilit ?? cikarmaKilidi({ yetki: haricYetki, kayitsiz: raporId === null, hazir: hazirKaynak !== null, kurIzni: izinler.kur, hedef: satirHedefi(r) })
  async function yenidenHesapla() {
    // yeniden hesap bitene kadar eski sayı güncel gibi gösterilmez (Skeleton); hata olursa son tutarlı hâl + saat
    setHesaplaniyorH(true)
    try {
      await qc.invalidateQueries({ queryKey: ['api', '/api/raporlar/calistir'] })
    } finally {
      setHesaplaniyorH(false)
    }
  }
  async function cikarildi(r: CikarSonucu) {
    const ad = cikar?.length === 1 ? (cikar[0]?.ad ?? '') : `${cikar?.length ?? 0} satır`
    setCikar(null)
    setSecim({ anahtar: '', m: new Map() })
    if (r.kopya && r.raporId !== null) {
      await qc.invalidateQueries({ queryKey: ['api', '/api/raporlar'] })
      navigate(`/raporlar/${r.raporId}${window.location.search}`)
      return
    }
    await yenidenHesapla()
    kuralBildirimi.kuruldu(r, ad)
  }
  async function geriAl(x: HaricSatiri) {
    if (raporId === null) return
    setIslemHata(null)
    try {
      await apiSend('POST', '/api/raporlar/{rapor_id}/haric/{haric_id}/geri-al', { path: { rapor_id: raporId, haric_id: x.id } })
    } catch (e) {
      setIslemHata(e instanceof Error ? e.message : 'Geri alınamadı')
      return
    }
    await yenidenHesapla()
    if (x.duzey && x.hedef !== null)
      setGeriBildirim({
        mesaj: `${x.ne} rapora geri alındı · toplamlar yeniden hesaplandı`,
        govde: { duzey: x.duzey, hedefler: [x.hedef], neden: x.neden, aciklama: x.aciklama, kapsam: 'rapor' },
      })
  }
  async function yenidenCikar(g: CikarGovdesi) {
    setGeriBildirim(null)
    if (raporId === null) return
    try {
      await cikarGonder({ tur: 'rapor', raporId }, g)
    } catch (e) {
      setIslemHata(e instanceof Error ? e.message : 'Çıkarılamadı')
      return
    }
    await yenidenHesapla()
  }
  async function notDegis(gizli: boolean) {
    if (raporId === null) return
    setIslemHata(null)
    try {
      await apiSend('PUT', '/api/raporlar/{rapor_id}/haric/not', { path: { rapor_id: raporId }, body: { gizli } })
    } catch (e) {
      setIslemHata(e instanceof Error ? e.message : 'Not değiştirilemedi')
      return
    }
    await yenidenHesapla()
  }
  const cikarmaSutunu = duzey !== null && !(sonuc?.kapsamDisi ?? false) && (raporId !== null || hazirKaynak !== null)
  const satirIpucu = duzey === 'urun' ? 'ürünün tüm kalemleri' : duzey === 'tedarikci' ? 'tedarikçinin satırları' : duzey === 'siparis' ? 'siparişin kalemleri' : 'yalnız bu kalem'
  const cikarma: SonucCikarma | undefined = cikarmaSutunu
    ? {
        ad: satirAdi,
        menu: (r) => {
          const h = satirHedefi(r)
          return (
            <MoreMenu
              label={`Satır eylemleri: ${satirAdi(r)}`}
              items={[
                {
                  key: 'cikar',
                  label: 'Rapordan çıkar',
                  icon: 'circle-minus',
                  hint: satirIpucu,
                  kilit: satirKilidi(r),
                  eylem: 'rapordan-cikar',
                  onSelect: () => {
                    if (h !== null) setCikar([{ hedef: h, ad: satirAdi(r) }])
                  },
                },
              ]}
            />
          )
        },
        secim:
          genelKilit === null && (haricYetki?.cikarabilir ?? izinler.kur)
            ? {
                secili: (r) => {
                  const h = satirHedefi(r)
                  return h !== null && secili.has(h)
                },
                degis: (r, on) => {
                  const h = satirHedefi(r)
                  if (h === null) return
                  const m = new Map(secili)
                  if (on) m.set(h, satirAdi(r))
                  else m.delete(h)
                  setSecim({ anahtar: json, m })
                },
              }
            : null,
        cikarilanlar:
          cikarilanGoster && cikarilanlar
            ? {
                satirlar: cikarilanlar.satirlar,
                satir: cikarilanlar.satir,
                durum: (c: Cikarilan) => {
                  const kelime = durumSozcugu(c)
                  const rc = raporCikarmasi(haric, duzey, satirHedefi(c.satir))
                  return (
                    <span data-testid="cikarilan-durum">
                      {kelime}{' '}
                      <MoreMenu
                        label={`Çıkarılan satır: ${satirAdi(c.satir)}`}
                        items={
                          kelime === 'Kural'
                            ? [
                                { key: 'kural', label: 'kural gereği hariç', icon: 'info', kilit: 'Kalıcı kural — rapordan geri alınmaz' },
                                { key: 'ayar', label: 'Kuralı aç', icon: 'settings', hint: 'Ayarlar › Hesap kuralları', onSelect: () => navigate(KURAL_AYARI) },
                              ]
                            : rc
                              ? [{ key: 'geri', label: 'Geri al', icon: 'undo-2', onSelect: () => void geriAl(rc) }]
                              : [{ key: 'kismi', label: 'Kalemleri çıkarıldı', icon: 'info', kilit: 'Satırın bazı kalemleri çıkarıldı — Dayanak notundan geri alınır' }]
                        }
                      />
                    </span>
                  )
                },
              }
            : null,
        anahtar: haric ? (
          <Checkbox label="Çıkarılanları göster" checked={cikarilanGoster} onChange={(e) => setCikarilanGoster(e.currentTarget.checked)} data-testid="cikarilanlari-goster" />
        ) : null,
        tumuCikti: haric?.tumuCikarildi === true,
      }
    : undefined
  const seciliHedefler: CikarHedef[] = [...secili.entries()].map(([hedef, ad]) => ({ hedef, ad }))
  const sonTutarli = sonucQ.dataUpdatedAt ? new Date(sonucQ.dataUpdatedAt).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' }) : null

  const excelAcik = useExcelAcik()
  const yildizAnahtari = raporId !== null ? `kayitli:${raporId}` : null
  const [yildiz, setYildiz] = useState<{ anahtar: string | null; acik: boolean }>(() => ({ anahtar: yildizAnahtari, acik: yildizAnahtari ? yildizlar().includes(yildizAnahtari) : false }))
  const yildizli = yildiz.anahtar === yildizAnahtari ? yildiz.acik : !!yildizAnahtari && yildizlar().includes(yildizAnahtari)
  const calismadi = sonuc ? null : 'Rapor henüz çalışmadı'
  const kayitsiz = raporId === null || !kayitli
  const eylemler: RaporEylemleri = {
    excel: { onClick: () => void indir(excel), url: excel, kilit: !excelAcik ? ACTIONS.excel.kapaliNeden : calismadi, ipucu: sonuc ? `${fmtInt((suzulmus ?? sonuc).toplam.satir) ?? '—'} satır` : undefined },
    pdf: { onClick: () => window.print(), kilit: calismadi, ipucu: 'A4 yatay' },
    paylas: { onClick: () => setPaylasPencere(true), kilit: kayitsiz ? 'Paylaşmak için önce kaydedin' : !benim ? 'Yalnız raporun sahibi paylaşır' : null },
    zamanla: { onClick: () => setZamanla(true), kilit: kayitsiz ? 'Zamanlamak için önce kaydedin' : !benim ? 'Yalnız raporun sahibi zamanlar' : null },
    kaydet: {
      onClick: () => {
        setHata(null)
        setPencere(true)
      },
      ipucu: raporId !== null && !benim ? 'Kopyanız olarak kaydedilir' : kayitli && !kirli ? 'Kaydedildi · değişiklik yok' : 'Kaydet',
      // Tur 52b ölçüm: sihirbazda sayfanın tek birincili İleri/Bitir (M40: en çok 1 birincil); Kaydet birincilliği Gelişmiş'te
      birincil: gelismis,
    },
    duzenle:
      raporId !== null && !benim
        ? { ad: 'Benzerini kur', onClick: () => gorunumDegis('gelismis'), kilit: telefon ? 'Kurma masaüstünde' : gelismis ? 'Gelişmiş görünüm açık: değiştirince kopyanız olur' : null, ipucu: 'Değiştirirseniz kopyanız olarak kaydedilir' }
        : { ad: 'Düzenle', onClick: () => gorunumDegis('gelismis'), kilit: telefon ? 'Düzenleme masaüstünde' : gelismis ? 'Düzenleme açık (Gelişmiş görünüm)' : null, ipucu: 'Gelişmiş görünümde düzenle' },
    yildiz: yildizAnahtari
      ? { onClick: () => setYildiz({ anahtar: yildizAnahtari, acik: yildizDegistir(yildizAnahtari).includes(yildizAnahtari) }), basili: yildizli, ipucu: yildizli ? 'Yıldızı kaldır' : 'Yıldızla' }
      : { kilit: 'Yıldızlamak için önce kaydedin' },
  }
  const sayfalama = { sayfa, setSayfa, sunucu: sunucuSayfasi, tumunuYukle: () => setTumKimlik(json) }
  const onizleme: ReactNode = (
    <>
      {!sonuc && sonucQ.isLoading && <Skeleton label="Rapor çalışıyor" />}
      {/* Tur 63-H: yeniden hesap sürerken eski sayı gösterilmez */}
      {hesaplaniyorH && <Skeleton label="Rapor yeniden hesaplanıyor" />}
      {!hesaplaniyorH && sonuc && sonucQ.isError && (
        <NoticeCard kind="kismi" title="Son tutarlı hâl">
          {`Gösterilen ${sonTutarli ?? '—'} hâli — yeniden hesap tamamlanamadı; çıkarma yarım uygulanmaz. Tekrar deneyin.`}
        </NoticeCard>
      )}
      {islemHata && (
        <NoticeCard kind="kismi" title="İşlem tamamlanamadı">
          {`${islemHata} — rapor değişmedi.`}
        </NoticeCard>
      )}
      {kuralUyari && (
        <NoticeCard kind="kismi" title="Kural kaydı bulunamadı">
          {`${kuralUyari} — kuralın hedefi yeniden içe aktarmada değişmiş olabilir; Ayarlar › Hesap kurallarından kontrol edin.`}
        </NoticeCard>
      )}
      {haric && !hesaplaniyorH && (
        <p className="dui-printonly" data-testid="baski-cikarma-isareti">
          <strong>{haric.rozet}</strong>
          {haric.dayanak ? ` · Dayanak ${haric.dayanak.metin}` : ''}
          {haric.notGizli ? ' · ayrıntıyı rapor sahibi gizledi' : ' · toplamlar yeniden hesaplandı'}
        </p>
      )}
      {cikarma && secili.size > 0 && (
        <SelectionBar
          count={secili.size}
          unit="satır"
          onClear={() => setSecim({ anahtar: '', m: new Map() })}
          actions={[
            {
              key: 'cikar',
              label: `Rapordan çıkar (${secili.size})`,
              icon: 'circle-minus',
              primary: true,
              enabled: genelKilit === null,
              reason: genelKilit ?? undefined,
              onClick: () => setCikar(seciliHedefler),
              testId: 'secim-cikar',
            },
          ]}
        />
      )}
      {sonuc && !hesaplaniyorH && (
        <Sonuclar s={sonuc} baslik={baslik} uyarilar={uyarilar} grafik={grafik} suz={suzulmus} onTf={setTf} onIndirmeEki={setIndirmeEki} sayfalama={sayfalama} cikarma={cikarma} tabloKimligi={raporId !== null ? `rapor-kurucu-${raporId}` : hazirId ? `rapor-kurucu-hazir-${hazirId}` : 'rapor-kurucu'} />
      )}
      {haric && !hesaplaniyorH && (
        <HaricNotu
          blok={haric}
          yetki={haricYetki}
          acik={notAcik}
          setAcik={setNotAcik}
          onGeriAl={(x) => void geriAl(x)}
          onNot={(g) => void notDegis(g)}
          islem={hesaplaniyorH}
          sonuc={sonuc}
          saat={sonucQ.dataUpdatedAt || null}
          etkisiz={etkisiz}
        />
      )}
      {!haric && etkisiz && !hesaplaniyorH && <EtkisizNotu etkisiz={etkisiz} yetki={haricYetki} islem={hesaplaniyorH} onGeriAl={(x) => void geriAl(x)} />}
      {/* baskı üst/alt bilgisi: hazır raporla aynı, her sayfada (Tur 78-p) */}
      <div className="dui-printonly dui-print-ust" aria-hidden="true" data-testid="baski-ust-bilgi">
        {`${baskiOneki(me)} · ${ad.trim() || 'Rapor'}`}
      </div>
      <div className="dui-printonly dui-print-alt" aria-hidden="true" data-testid="baski-alt-bilgi">
        {`${me ? `${me.username} · ` : ''}${new Date().toLocaleString('tr-TR')}`}
      </div>
      {haric && (
        <div className="dui-printonly dui-print-alt" aria-hidden="true" data-testid="baski-altbilgi-isaret">
          {`${haric.rozet}${haric.dayanak ? ` · Dayanak ${haric.dayanak.metin}` : ''}`}
        </div>
      )}
      {cikar && cikarKaynagi && duzey && (
        <CikarDialog
          hedefler={cikar}
          duzey={duzey}
          yetki={haricYetki}
          kaynak={cikarKaynagi}
          sonuc={sonuc}
          simdiki={haric?.sonra ?? null}
          raporAdiVarsayilan={ad || baslik}
          onClose={() => setCikar(null)}
          onBitti={(r) => void cikarildi(r)}
        />
      )}
      {kuralBildirimi.eleman}
      {geriBildirim && (
        <UndoNotice message={geriBildirim.mesaj} undoLabel="Rapordan çıkar" onUndo={() => void yenidenCikar(geriBildirim.govde)} onDismiss={() => setGeriBildirim(null)} />
      )}
    </>
  )

  const hesaplaniyor = jsonAnlik !== json || sonucQ.isFetching
  const onSoru = (r: HazirOzet) => {
    const t = motorTanimi(r.motor)
    if (!t) return
    setDuzen({ id: raporId, t, ad: `${r.soru} (kopyam)` })
    setCevapDurum({ anahtar: cd.anahtar, cevap: new Set([1, 2, 3, 4, 5]), atlanan: new Set(), soru: r.soru })
    setAdim(2)
  }
  const onKendim = () => {
    setCevapDurum({ anahtar: cd.anahtar, cevap: new Set([1]), atlanan: new Set(), soru: null })
    setAdim(2)
  }
  const onBitir = () => {
    if (raporId === null || kirli || (!benim && kayitli)) {
      setHata(null)
      setPencere(true)
    } else navigate({ pathname: '/raporlar', search: hazirsizArama(sp) })
  }

  const hazirDonusu = { pathname: `/raporlar/hazir/${hazir?.id ?? ''}`, search: varyantTanim ? varyantDonusu(sp) : hazirsizArama(sp) }

  return (
    <PageFrame as="section" density="pano" className="page dui-listpage dui-listpage--pano">
      {/* Mesaj 39: tek çerçeve — eylem çubuğu (yol + rapor adı h1 + tür rozeti, 7 eylem) yapışık; açıklama ipucunda */}
      <SutunDugmesiYeriContext.Provider value={sutunYeri}>
      <RaporCercevesi
        cubuk={
          <EylemCubugu
            yol={
              <>
                <Link className="dui-noprint" to={{ pathname: '/raporlar', search: window.location.search }}>
                  Raporlar
                </Link>
                <span className="dui-noprint" aria-hidden="true">
                  {' › '}
                </span>
                {/* Sihirbazda yol satırı (2. adım dahil); gelişmiş görünümde bağ raporun cümlesinin altında */}
                {hazir && !gelismis && (
                  <>
                    <Link className="dui-noprint" data-testid="yol-hazir-rapora-don" to={hazirDonusu}>
                      Hazır rapora dön
                    </Link>
                    <span className="dui-noprint" aria-hidden="true">
                      {' › '}
                    </span>
                  </>
                )}
              </>
            }
            // Tur 6 H8: ad yerinde düzenlenir (yalnız yerel tanım); sunucuya yazma yalnız Kaydet ile
            baslik={<InlineEdit value={baslik} onCommit={setAd} label="Rapor adı" maxLength={AD_SINIRI} />}
            baslikEki={
              <>
                {haric && <CikarmaIsareti blok={haric} />}
                {kirli && (
                  <span
                    className="dui-vmenu__dot"
                    role="img"
                    aria-label="kaydedilmemiş değişiklik"
                    title={`Kaydedilmemiş değişiklik: ${[adKirli ? 'ad' : '', tanimKirli ? 'seçimler' : ''].filter(Boolean).join(' ve ')} kayıtlı rapordan farklı`}
                  />
                )}
              </>
            }
            baslikIpucu={baslik}
            tur={raporId === null ? 'kurulan' : !kayitli ? null : benim ? (paylas ? 'kayıtlı · paylaşıldı' : 'kayıtlı') : 'paylaşılan'}
            ek={
              <>
                {!telefon && (
                  <Segmented
                    label="Görünüm"
                    options={[
                      { value: 'sihirbaz', label: 'Sihirbaz' },
                      { value: 'gelismis', label: 'Gelişmiş görünüm' },
                    ]}
                    value={gelismis ? 'gelismis' : 'sihirbaz'}
                    onChange={(v) => gorunumDegis(v)}
                  />
                )}
                <InfoTip label="Bu rapor" testId="rapor-aciklama">
                  Süzgeç üst çubuktan (yıl, firma, alan süzgeçleri). {katalog?.yetkiNotu ? `Bağlantı ve paylaşım ${katalog.yetkiNotu}.` : ''}
                  {kayitli ? ` Son çalıştırma (sahibi): ${sonCalisma ? (fmtTs(sonCalisma, 'utc') ?? sonCalisma) : 'henüz yok'}.` : ''}
                </InfoTip>
                {!telefon && <span ref={setSutunYeri} className="dui-noprint" data-testid="rapor-sutun-yeri" />}
              </>
            }
            eylemler={eylemler}
            izinler={izinler}
          />
        }
      >
      {raporId !== null && kayitli && benim && (
        <>
          <PaylasDialog raporId={raporId} ad={String(kayitli.name ?? 'Rapor')} open={paylasPencere} onClose={() => setPaylasPencere(false)} izin={izinler} />
          <ZamanlaDialog kaynak={{ raporId }} ad={String(kayitli.name ?? 'Rapor')} open={zamanla} onClose={() => setZamanla(false)} ceyrek={!!kayitliTanim && !kayitliTanim.karsilastirma} izin={izinler} />
        </>
      )}
      {katalogQ.isError && <ErrorState title="Seçenekler alınamadı" message={errorText(katalogQ.error)} onRetry={() => void katalogQ.refetch()} />}
      {!katalog ? (
        <Skeleton label="Rapor seçenekleri yükleniyor" />
      ) : !gelismis ? (
        <>
          {gelismisIstek && telefon && (
            <NoticeCard kind="bilgi" title="Gelişmiş görünüm masaüstünde açın">
              Telefonda rapor sihirbazla kurulur; aynı rapor masaüstünde ve tablette Gelişmiş görünümde açılır.
            </NoticeCard>
          )}
          {bildirim && (
            <NoticeCard kind="bilgi" title="Ayarlar korundu">
              {bildirim}
            </NoticeCard>
          )}
          {raporId !== null && kayitli && !benim && (
            <NoticeCard kind="bilgi" title="Salt okunur">
              Bu rapor sizinle paylaşıldı: Excel ve PDF alabilirsiniz; değiştirirseniz kopyanız olarak kaydedilir.
            </NoticeCard>
          )}
          <RaporSihirbazi
            k={katalog}
            tanim={tanim}
            set={setTanim}
            sz={sz}
            setFirma={setFirma}
            sonuc={sonuc}
            hesaplaniyor={hesaplaniyor}
            hata={sonucQ.isError ? sonucQ.error : null}
            yenile={() => void sonucQ.refetch()}
            adim={adim}
            setAdim={setAdim}
            cevap={cd.cevap}
            atlanan={cd.atlanan}
            cevapla={cevapla}
            konular={konularOku(katalogQ.data)}
            soru={cd.soru ?? (hazirMotorsuz ? null : hazir?.soru) ?? null}
            onSoru={onSoru}
            onKendim={onKendim}
            onGelismis={() => gorunumDegis('gelismis')}
            onBitir={onBitir}
            arama={hazirsizArama(sp)}
            onizleme={onizleme}
          />
        </>
      ) : (
        <div className={`dui-sidenav-layout dui-sidenav-layout--uc${panelDar ? ' dui-sidenav-layout--dar' : ''}`}>
          <Olusturucu k={katalog} tanim={tanim} set={setTanim} bolum="sol" dar={panelDar} onDar={tekSutun ? undefined : setDar} />
          <div className="dui-sidenav-layout__main">
            {/* panel raporun cümlesini yazar; tanım değişince cümle ve önizleme birlikte değişir */}
            <div className="dui-noprint" aria-label="Raporun cümlesi" role="group">
              {/* Tur 63-D: kısa başlık (≤2 satır); ölçüleri tek tek yazan tam tarif (i) içinde, aynen */}
              {/* Tur 88-C2 (yazısız (i) yok): başlığın kendisi tam tarifi açar */}
              <p className="dui-sentence dui-sentence--kisa" data-testid="rapor-cumlesi">
                <Bilgi label={`${tanimKisaBasligi(tanim, katalog)}: tam tarif`} title="Raporun tarifi" testId="rapor-cumlesi-tam" etiket={tanimKisaBasligi(tanim, katalog)}>
                  {tanimCumlesi(tanim, katalog)}
                </Bilgi>
              </p>
              {hazir && !hazirMotorsuz && (
                <p className="muted">
                  Başlangıç: {hazir.soru} ·{' '}
                  <Link to={hazirDonusu}>hazır rapora dön</Link> · kaydedince kopyanız olur, hazır rapor değişmez
                </p>
              )}
            </div>
            {sonuc && !sonuc.kapsamDisi && !hesaplaniyorH && (
              <div className="dui-sidenav-layout__bar dui-noprint" role="status" aria-label="Sonuç özeti">
                <span className="dui-num">{haric?.tumuCikarildi ? 'veri yok' : `${fmtInt(sonuc.toplam.satir) ?? '—'} satır`}</span>
                <span className="muted">
                  {fmtInt(sonuc.toplam.kalem) ?? '—'} {sonuc.kayitBirimi === 'teklif' ? 'teklif' : sonuc.kayitBirimi === 'talep' ? 'talep kalemi' : 'kalem'}
                  {sonuc.gruplar.length ? ` · ayırım: ${sonuc.gruplar.map((g) => g.title).join(' › ')}` : ''}
                </span>
              </div>
            )}
            {sonucQ.isError && <ErrorState title="Rapor çalıştırılamadı" message={sadeHata(errorText(sonucQ.error))} onRetry={() => void sonucQ.refetch()} />}
            {onizleme}
          </div>
          <Olusturucu k={katalog} tanim={tanim} set={setTanim} bolum="sag" />
        </div>
      )}
      </RaporCercevesi>
      </SutunDugmesiYeriContext.Provider>
      <Dialog
        open={pencere}
        title={raporId !== null && benim ? 'Raporu kaydet' : raporId !== null ? 'Kopyasını kaydet' : 'Yeni rapor olarak kaydet'}
        onClose={() => setPencere(false)}
        footerNote="Paylaşılan rapor alıcının veri yetkisiyle çalışır; kısıtlı alıcı yalnız yetkisindeki satırları görür."
        actions={
          <>
            <Button onClick={() => setPencere(false)}>Vazgeç</Button>
            {raporId !== null && benim && <Button onClick={() => void kaydet(true)}>Üzerine kaydet</Button>}
            <Button variant="primary" onClick={() => void kaydet(false)}>
              Yeni kaydet
            </Button>
          </>
        }
      >
        <Field label="Rapor adı" error={hata ?? undefined}>
          <TextInput value={ad} placeholder={baslik} maxLength={AD_SINIRI} onChange={(e) => setAd(e.currentTarget.value)} aria-label="Rapor adı" />
        </Field>
        <Checkbox label="Paylaş (herkes görür, kendi yetkisiyle çalıştırır)" checked={paylas} disabled={!izinler.paylas} hint={izinler.paylas ? undefined : IZIN_NEDENI.paylas} onChange={(e) => setPaylas(e.currentTarget.checked)} />
      </Dialog>
    </PageFrame>
  )
}

/**
 * Tur 77: hazır raporun "Tesise göre" görünümü. Tanım sunucunun verdiği `motor_varyant`; sonuç Kendin kur'un tablosuyla
 * çizilir (yeni parça yok). Sayfalama ve tablo filtresi kurucuyla aynı; `not` ölçü farkını söyler.
 */
export function MotorVaryantSonucu({ json, baslik, not, uyarilar, tf, onTf, onIndirmeEki }: {
  json: string
  baslik: string
  not: string | null
  uyarilar: string[]
  tf: string[]
  onTf: (tf: string[]) => void
  onIndirmeEki: (ek: TabloIndirmeEki) => void
}) {
  const [sayfa, setSayfa] = useRaporSayfasi(json)
  const [tumKimlik, setTumKimlik] = useState<string | null>(null)
  const istek = { query: tumKimlik === json ? { tanim: json } : { tanim: json, offset: sayfa.offset, limit: sayfa.limit } }
  const q = useQuery({
    queryKey: ['api', '/api/raporlar/calistir', istek, json],
    queryFn: ({ signal }) => apiGet('/api/raporlar/calistir', istek, signal),
    placeholderData: (onceki, oncekiQ) => (oncekiQ?.queryKey[3] === json ? onceki : undefined),
  })
  const veri: unknown = q.data
  const sonuc = useMemo(() => sonucOku(veri), [veri])
  const sunucu = useMemo(() => sayfaOku((veri as { sayfa?: unknown } | undefined)?.sayfa), [veri])
  const suzQ = useApiGet('/api/raporlar/calistir', { query: { tanim: json, tf } }, { enabled: tf.length > 0 })
  const suz = useMemo(() => (tf.length ? sonucOku(suzQ.data) : null), [tf.length, suzQ.data])
  return (
    <>
      {not && (
        <p className="muted" data-testid="rapor-varyant-notu">
          {not}
        </p>
      )}
      {q.isError && (
        <NoticeCard kind="kismi" title="Tesis kırılımı açılamadı">
          {q.error instanceof Error ? q.error.message : 'Rapor çalıştırılamadı'}
        </NoticeCard>
      )}
      {!sonuc && q.isLoading && <Skeleton label="Rapor çalışıyor" />}
      {sonuc && (
        <div data-testid="rapor-varyant-sonuc">
          <Sonuclar
            s={sonuc}
            baslik={baslik}
            uyarilar={[...new Set([...sonuc.uyarilar, ...uyarilar])]}
            grafik={null}
            tabloKimligi={`rapor-tesis-${baslik}`}
            suz={suz}
            onTf={onTf}
            onIndirmeEki={onIndirmeEki}
            sayfalama={{ sayfa, setSayfa, sunucu, tumunuYukle: () => setTumKimlik(json) }}
          />
        </div>
      )}
    </>
  )
}
