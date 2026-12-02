/**
 * Bulgular (Tur 5 Dalga 3 · tasarım mesaj7/bulgular-1440-r2). Kural × kapsam; hesap sunucuda (/api/bulgular/),
 * sıra X3 sunucuda (TRY büyükten küçüğe, endeks en sonda) — burada YENİDEN SIRALANMAZ.
 * Farklı ölçü aileleri (fırsat · kontrol dışı · maruz kalan · açık tutar) TOPLANMAZ.
 * Hesaplanamayan kural "0" göstermez: veri yok / kilitli / kapsam dışı + nedeni.
 * Durum (işaretle · ata · kapat · yeniden aç) yalnız yöneticide; ERP'ye hiçbir şey yazılmaz.
 * Kısıtlı görünüm (firma kısıtı ya da sütun kuralı; `basis.kisitli`): sunucu durum/atanan/geçmiş DÖNDÜRMEZ — sekmeler,
 * durum rozeti ve Geçmiş gizli, "Bulgu durumu yönetici görünümünde izlenir" notu (denetim D3a B2).
 * Derin bağlantı: ?bulgu=<kural> çekmeceyi açar (Kanıt · Dayanak · Geçmiş).
 */
import { FiltreliDataTable } from './satinalma/tabloFiltreBag'
import { FiltreliTotalList, type TotalListFiltresi } from '../ui/TotalList'
import { useInfiniteQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { apiGet, buildUrl } from '../api/client'
import { useApiGet } from '../api/query'
import { useCurrentUser } from '../auth/MeContext'
import { errorCode, errorText } from '../components/ErrorBox'
import { indir } from '../components/indirme'
import { useFilters } from '../shell/filters'
import { useSayfaCekmecesi } from '../drawer/cekmeceYoneticisi'
import { parseDrawerRef, useDrawerStack } from '../drawer/drawerState'
import {
  BulguSatiri,
  ActionBar,
  Button,
  Card,
  CellStack,
  Chip,
  Dialog,
  EmptyState,
  ErrorState,
  Field,
  FindingRow,
  ListFooter,
  Segmented,
  TabStripPanel,
  NoData,
  NoticeCard,
  PageFrame,
  Select,
  Skeleton,
  StatusBadge,
  TabPanel,
  Tabs,
  InfoHint,
  bosTuru,
  fmtAmount,
  fmtInt,
  fmtScaled,
  type Column,
  type SentencePart,
  Bilgi,
  DataTable,
  EntityLink,
  HBar,
  LineChart,
  fmtOne,
  MetricStrip,
  OverflowTabs,
  SectionHead,
  SekmeDizini,
  SourceLine,
  type StripItem,
} from '../ui'
import { arr, num, obj, str, type Obj } from './satinalma/kapsam'
import { BulguKuralKapsami } from './ayarlar/haric/KuralKapsami'
import { bulguKuraliOku, type BulguKurali } from './ayarlar/haric/haricVeri'
import { fmtTs, useSend } from './yonetim/istek'
import { useExcelEylemi } from '../components/IndirmeBildirimi'

export type Hesap = 'bulgu' | 'temiz' | 'veri_yok' | 'kilitli' | 'kapsam_disi'
export type Durum = 'acik' | 'isaretli' | 'kapatildi' | 'yeniden_acildi'
export type Grup = 'firsat' | 'kontrol' | 'maruz' | 'acik' | 'endeks' | 'nakit' | 'kalite'
/** Para DIŞI aileler (Tur 7 M11): değer `deger` + `degerBirim` (TL-yıl / kayıt); tutar YOK, para aileleriyle toplanmaz. */
export const PARA_DISI: readonly Grup[] = ['nakit', 'kalite']

export interface KanitSatir {
  ad: string | null
  alt: string | null
  deger: string | null
  tutar: number | null
  cekmece: { kind: string; id: number } | null
  /** m29a "En ucuz teklif seçilmedi": bilinen toplam maliyet farkı (TRY; bilinmiyorsa null) + ticari şart notu */
  toplamMaliyet: number | null
  not: string | null
}
/** m29a (Mesaj 29 · KAPI 5): "En ucuz teklif seçilmedi"nin ikinci sayısı — bilinen toplam maliyet farkı. */
export interface ToplamMaliyetFarki {
  tutar: number | null
  bilinen: number
  toplam: number
  bilinmiyor: number
  sartFarkli: number
  kural: string | null
}
export interface Bulgu {
  kural: string
  alan: string
  baslik: string
  olcu: string
  grup: Grup
  hedef: string
  hedefAd: string
  hesap: Hesap
  neden: string | null
  sayi: number | null
  birim: string | null
  alt: string | null
  tutar: number | null
  /** kardeş firma: Fiyat ekranının alt (grup ortalamasına) – üst (grup en ucuzuna) sınırı; yoksa null */
  aralik: { alt: number | null; ust: number | null } | null
  /** para dışı ailelerde değer ve birimi (TL-yıl · kayıt); para ailelerinde null */
  deger: number | null
  degerBirim: string | null
  kurYok: number
  haric: { metin: string; sayi: number }[]
  tanim: string | null
  not: string | null
  /** toplam = TAM kümenin sayısı; kesik = kanıt kesilmiş bir listeden seçildiyse neyden seçildiği (yoksa null) */
  kanit: { sutunlar: string[]; satirlar: KanitSatir[]; toplam: number; kesik: string | null }
  /** yalnız "En ucuz teklif seçilmedi": fiyat farkı (`tutar`) yanında bilinen toplam maliyet farkı; diğerlerinde null */
  toplamMaliyet: ToplamMaliyetFarki | null
  /** Tur 37-A: önce/sonra serisi (yalnız fiyat endeksi — Fiyat ekranının TL zincir endeksi); `n` = ayın eşleşen ürün
   * sayısı; null değer = o ay veri yok (çizgi kesilir). Seri yoksa null → "veri yok". */
  seri: { aylar: string[]; degerler: (number | null)[]; n: (number | null)[]; bazAy: string | null } | null
  durum: Durum
  atanan: { id: number; ad: string | null } | null
  kapanisNedeni: string | null
}
export interface BulgularVeri {
  items: Bulgu[]
  sayac: { bulgu: number; acik: number; bana_atanan: number; isaretli: number; kapatilan: number }
  nedenler: Record<string, string>
  erp: string | null
  sira: string | null
  yazabilir: boolean
  /** kısıtlı görünüm: durum alanları sunucudan gelmez (durum 'acik' varsayılanı GÖSTERİLMEZ) */
  kisitli: boolean
  durumNotu: string | null
  /** EK-H4 (F4): kalıcı kural gereği gösterilmeyen bulgu (`basis.kalici_kural`); kural etkisi yoksa null */
  kaliciKural: BulguKurali | null
}

const HESAPLAR: Hesap[] = ['bulgu', 'temiz', 'veri_yok', 'kilitli', 'kapsam_disi']
const DURUMLAR: Durum[] = ['acik', 'isaretli', 'kapatildi', 'yeniden_acildi']
const GRUPLAR: Grup[] = ['firsat', 'kontrol', 'maruz', 'acik', 'endeks', 'nakit', 'kalite']
const oneOf = <T extends string>(v: unknown, xs: readonly T[], d: T): T => (xs.includes(v as T) ? (v as T) : d)

export function parseBulgular(raw: unknown): BulgularVeri | null {
  const o = obj(raw)
  if (!o || !Array.isArray(o.items)) return null
  const s = obj(o.sayac) ?? {}
  const b = obj(o.basis) ?? {}
  const nedenler: Record<string, string> = {}
  for (const [k, v] of Object.entries(obj(b.nedenler) ?? {})) if (typeof v === 'string') nedenler[k] = v
  return {
    items: arr(o.items).map(parseBulgu),
    sayac: { bulgu: num(s.bulgu) ?? 0, acik: num(s.acik) ?? 0, bana_atanan: num(s.bana_atanan) ?? 0, isaretli: num(s.isaretli) ?? 0, kapatilan: num(s.kapatilan) ?? 0 },
    nedenler,
    erp: str(b.erp),
    sira: str(b.sira),
    yazabilir: b.yazabilir === true,
    kisitli: b.kisitli === true,
    durumNotu: str(b.durum_notu),
    kaliciKural: bulguKuraliOku(b),
  }
}

/** Kanıt satırı (`/api/bulgular/` ve sayfalı `/api/bulgular/kanit` — tek ayrıştırıcı). */
export function parseKanitSatir(r: Obj): KanitSatir {
  const c = obj(r.cekmece)
  const id = c ? num(c.id) : null
  // Sipariş kimliği = firma + tip + no ("01 · PO006 · 24"); alanlar yalnız sipariş satırında gelir
  // Tur 38: Kod sözlüğü adı varsa ad (sunucu firma_adi / siparis_tipi_adi; yoksa kod)
  const kimlik = [str(r.firma_adi) ?? str(r.firma_kodu), str(r.siparis_tipi_adi) ?? str(r.siparis_tipi)].filter(Boolean)
  return {
    ad: kimlik.length && str(r.ad) ? [...kimlik, str(r.ad)].join(' · ') : str(r.ad),
    alt: str(r.alt),
    deger: str(r.deger),
    tutar: num(r.tutar_try),
    cekmece: c && id !== null && str(c.kind) ? { kind: str(c.kind) as string, id } : null,
    toplamMaliyet: num(r.toplam_maliyet_try),
    not: str(r.not),
  }
}

function parseToplamMaliyet(v: unknown): ToplamMaliyetFarki | null {
  const t = obj(v)
  if (!t) return null
  return { tutar: num(t.tutar_try), bilinen: num(t.bilinen) ?? 0, toplam: num(t.toplam) ?? 0, bilinmiyor: num(t.bilinmiyor) ?? 0, sartFarkli: num(t.sart_farkli) ?? 0, kural: str(t.kural) }
}

/** Kanıt sözü (tasarım m29 H): "Fiyata bakınca X TL kaçmış görünüyor; nakliye hesaba katılınca bilinen fark Y TL." */
export function toplamMaliyetCumlesi(b: Pick<Bulgu, 'tutar' | 'toplamMaliyet'>): string | null {
  const t = b.toplamMaliyet
  if (!t || t.toplam === 0) return null
  const fiyat = b.tutar === null ? 'Fiyat farkı TL’ye çevrilemedi' : `Fiyata bakınca ${fmtAmount(b.tutar)} TL kaçmış görünüyor`
  const bilinen = t.tutar === null ? 'nakliye hesaba katılınca fark hiçbir kalemde bilinmiyor' : `nakliye hesaba katılınca bilinen fark ${fmtAmount(t.tutar)} TL (${fmtInt(t.bilinen)} / ${fmtInt(t.toplam)} kalem)`
  const ek = [t.sartFarkli > 0 ? `${fmtInt(t.sartFarkli)} kalemde fark ticari şarttan olabilir` : null, t.bilinmiyor > 0 && t.tutar !== null ? `${fmtInt(t.bilinmiyor)} kalemde toplam maliyet bilinmiyor` : null].filter(Boolean)
  return `${fiyat}; ${bilinen}.${ek.length ? ` ${ek.join(', ')}.` : ''}`
}

/** Seri okunur; aylar ile değerler aynı boyda değilse (bozuk yanıt) null — eksik ay 0'a çevrilmez. */
export function parseSeri(v: unknown): Bulgu['seri'] {
  const s = obj(v)
  if (!s || !Array.isArray(s.aylar) || !Array.isArray(s.degerler)) return null
  const aylar = s.aylar.filter((a): a is string => typeof a === 'string')
  const degerler = s.degerler.map((d) => num(d))
  if (aylar.length === 0 || aylar.length !== degerler.length) return null
  const n = Array.isArray(s.n) ? s.n.map((d) => num(d)) : aylar.map(() => null)
  return { aylar, degerler, n, bazAy: str(s.baz_ay) }
}

function parseBulgu(x: Obj): Bulgu {
  const k = obj(x.kanit) ?? {}
  const at = obj(x.atanan)
  const ar = obj(x.aralik)
  return {
    kural: str(x.kural) ?? '',
    alan: str(x.alan) ?? '',
    baslik: str(x.baslik) ?? '',
    olcu: str(x.olcu) ?? '',
    grup: oneOf(x.grup, GRUPLAR, 'firsat'),
    hedef: str(x.hedef) ?? '/ozet',
    hedefAd: str(x.hedef_ad) ?? '',
    hesap: oneOf(x.hesap, HESAPLAR, 'veri_yok'),
    neden: str(x.neden),
    sayi: num(x.sayi),
    birim: str(x.birim),
    alt: str(x.alt),
    tutar: num(x.tutar_try),
    aralik: ar ? { alt: num(ar.alt), ust: num(ar.ust) } : null,
    deger: num(x.deger),
    degerBirim: str(x.deger_birim),
    kurYok: num(x.kur_yok) ?? 0,
    haric: arr(x.haric).map((h) => ({ metin: str(h.metin) ?? '', sayi: num(h.sayi) ?? 0 })),
    tanim: str(x.tanim),
    not: str(x.not),
    toplamMaliyet: parseToplamMaliyet(x.toplam_maliyet),
    kanit: {
      sutunlar: Array.isArray(k.sutunlar) ? k.sutunlar.filter((c): c is string => typeof c === 'string') : [],
      toplam: num(k.toplam) ?? 0,
      kesik: str(k.kesik),
      satirlar: arr(k.satirlar).map((r) => {
        return parseKanitSatir(r)
      }),
    },
    seri: parseSeri(x.seri),
    durum: oneOf(x.durum, DURUMLAR, 'acik'),
    atanan: at && num(at.id) !== null ? { id: num(at.id) as number, ad: str(at.ad) } : null,
    kapanisNedeni: str(x.kapanis_nedeni),
  }
}

// ── Sekmeler ────────────────────────────────────────────────────────────────────────────────────

export type Sekme = 'acik' | 'bana' | 'isaretli' | 'kapatilan'
export function sekmedekiler(items: Bulgu[], sekme: Sekme, benim: number): Bulgu[] {
  const bulgu = items.filter((b) => b.hesap === 'bulgu')
  if (sekme === 'kapatilan') return items.filter((b) => b.durum === 'kapatildi')
  const acik = bulgu.filter((b) => b.durum !== 'kapatildi')
  if (sekme === 'bana') return acik.filter((b) => b.atanan?.id === benim)
  if (sekme === 'isaretli') return acik.filter((b) => b.durum === 'isaretli')
  return acik
}

const HESAP_METNI: Record<Exclude<Hesap, 'bulgu'>, string> = {
  temiz: 'bulgu yok',
  veri_yok: 'veri yok',
  kilitli: 'kilitli',
  kapsam_disi: 'kapsam dışı',
}
const DURUM_METNI: Record<Durum, string> = { acik: 'açık', isaretli: 'işaretli', kapatildi: 'kapatıldı', yeniden_acildi: 'yeniden açıldı' }

/** Ölçü: TRY ise ölçekli tutar; endeks ise "endeks · tutar değil"; tutar bilinmiyorsa (kur yok) "veri yok". */
/** Endeks alt metnindeki son değer ("100 → 112,5"): Türkçe sayı (binlik nokta, ondalık virgül). */
function trSayi(m: string | undefined): number | null {
  if (!m) return null
  const x = m.includes(',') ? m.replace(/\./g, '').replace(',', '.') : /^\d{1,3}(\.\d{3})+$/.test(m) ? m.replace(/\./g, '') : m
  const n = Number(x)
  return Number.isFinite(n) ? n : null
}

/**
 * "Ölçü" sütununun tablo filtresi değeri (hücre alt bileşende — OlcuHucresi — çizildiği için hücre metninden alınamaz):
 * hücrenin gösterdiği sayı — para dışı aile = değer, endeks = alt metindeki son değer, para ailesi = TL tutar; yoksa null.
 */
export function olcuDegeri(b: Pick<Bulgu, 'grup' | 'deger' | 'tutar' | 'alt'>): number | null {
  if (PARA_DISI.includes(b.grup)) return b.deger
  if (b.grup === 'endeks') return trSayi(b.alt?.match(/→\s*([\d.,]+)/)?.[1])
  return b.tutar
}

/**
 * Ölçü hücresi (Tur 63-C): ortak hücre yığını (CellStack) — sayı mono (dui-num) + birim tek parça; "kur yok N" ayrı rozet
 * (eskiden birimle aynı metne yapışıktı: "1,2 Mr fırsat · kur yok 1"). Ekran kendi stilini icat etmez.
 */
export function OlcuHucresi({ b }: { b: Bulgu }) {
  const olcu = (deger: string | null, testId?: string) => (
    <CellStack
      primary={
        <>
          {deger === null ? <NoData>veri yok</NoData> : <span className="dui-num" data-testid={testId}>{deger}</span>}{' '}
          <span className="dui-card__sub">{b.olcu}</span>
        </>
      }
      extra={b.kurYok ? <StatusBadge kind="kismi">kur yok {fmtInt(b.kurYok)}</StatusBadge> : undefined}
    />
  )
  if (PARA_DISI.includes(b.grup)) return olcu(degerMetni(b))
  if (b.grup === 'endeks') return olcu(b.alt?.match(/→\s*([\d.,]+)/)?.[1] ?? '—')
  if (b.tutar === null) return olcu(null)
  if (b.aralik && b.aralik.alt !== null && b.aralik.ust !== null) {
    const a = fmtScaled(b.aralik.alt)
    const u = fmtScaled(b.aralik.ust)
    const metin = a && u ? (a.scale === u.scale ? `${a.value}–${u.value} ${u.scale}` : `${a.value} ${a.scale}–${u.value} ${u.scale}`).trim() : '—'
    return <span title="alt: grup ortalamasına · üst: grup en ucuzuna (Fiyat ekranı)">{olcu(metin, 'aralik')}</span>
  }
  const s = fmtScaled(b.tutar)
  return olcu(s ? `${s.value}${s.scale ? ` ${s.scale}` : ''}` : '—')
}

/** Bulgu durumu her zaman rozet (Tur 63-C: "açık" da düz metin değil — bağlantının yanında ayrı okunur). */
export function DurumRozeti({ b }: { b: Bulgu }) {
  if (b.durum === 'kapatildi') return <StatusBadge kind="gercek-sifir">kapatıldı</StatusBadge>
  if (b.durum === 'yeniden_acildi') return <StatusBadge kind="uyari">yeniden açıldı</StatusBadge>
  if (b.durum === 'isaretli') return <StatusBadge kind="sifre">işaretli</StatusBadge>
  if (b.atanan) return <StatusBadge kind="notr">atandı · {b.atanan.ad ?? 'silinmiş kullanıcı'}</StatusBadge>
  return <StatusBadge kind="normal">açık</StatusBadge>
}

function sayiMetni(b: Bulgu): string | null {
  if (b.sayi === null) return null
  return `${fmtInt(b.sayi)} ${b.birim ?? ''}`.trim()
}

/** Para dışı değer: TL-yıl ölçekli, kayıt tam sayı. Bilinmiyorsa null (0 yazılmaz). */
export function degerMetni(b: Bulgu): string | null {
  if (b.deger === null) return null
  if (b.degerBirim === 'TL-yıl') {
    const s = fmtScaled(b.deger)
    return s ? `${s.value}${s.scale ? ` ${s.scale}` : ''} TL-yıl` : null
  }
  return `${fmtInt(b.deger)} ${b.degerBirim ?? ''}`.trim()
}

/** Para dışı aile özeti: yalnız AYNI birimdeki açık bulgular toplanır (kalite = kayıt, nakit = TL-yıl); para ile asla. */
export function paraDisiOzet(items: Bulgu[], grup: Grup): { deger: number | null; birim: string; eksik: number } {
  const uyeler = items.filter((b) => b.grup === grup)
  const acik = sekmedekiler(uyeler, 'acik', -1).filter((b) => b.deger !== null)
  const eksik = uyeler.filter((b) => b.hesap === 'veri_yok' || b.hesap === 'kilitli' || b.hesap === 'kapsam_disi').length
  return { deger: acik.length ? acik.reduce((a, b) => a + (b.deger as number), 0) : null, birim: grup === 'nakit' ? 'TL-yıl' : 'kayıt', eksik }
}

// ── Karar cümlesi + ölçü aileleri ────────────────────────────────────────────────────────────────

export function kararCumlesi(v: BulgularVeri): SentencePart[] {
  const acik = sekmedekiler(v.items, 'acik', -1)
  if (!v.items.some((b) => b.hesap === 'bulgu' || b.hesap === 'temiz')) return []
  const enBuyuk = (g: Grup) => acik.filter((b) => b.grup === g && b.tutar !== null).sort((a, b) => (b.tutar ?? 0) - (a.tutar ?? 0))[0]
  const parts: SentencePart[] = [`Bu seçimde ${fmtInt(acik.length)} ${v.kisitli ? '' : 'açık '}bulgu var.`]
  const k = enBuyuk('kontrol')
  const f = enBuyuk('firsat')
  const deger = (b: Bulgu): SentencePart => ({
    text: `${b.baslik.toLocaleLowerCase('tr')} (${fmtAmount(b.tutar, 'TL') ?? '—'})`,
    title: b.baslik,
    detail: b.tanim ?? 'Tanım API dayanağında gelmedi.',
  })
  if (k) parts.push(' En büyük kontrol açığı ', deger(k))
  if (f) parts.push(k ? '; en büyük doğrudan fırsat ' : ' En büyük doğrudan fırsat ', deger(f))
  if (k || f) parts.push('.')
  return parts
}


/**
 * Bir ailenin dürüst özeti (Tur 5 B2): "açık bulgu yok" YALNIZ üyelerin hepsi hesaplanmış (bulgu/temiz) ve açık tutarlı
 * bulgu yoksa. Kapsam dışı / veri yok / kilitli üye ya da tutarı bilinmeyen açık bulgu varsa sayısıyla söylenir —
 * görünmeyen veri "yok" okunmaz.
 */
export function aileOzeti(items: Bulgu[], grup: Grup[]): { tutarlar: number[]; eksik: string[]; bos: string | null } {
  const uyeler = items.filter((b) => grup.includes(b.grup))
  const acik = sekmedekiler(uyeler, 'acik', -1)
  const tutarlar = acik.filter((b) => b.tutar !== null).map((b) => b.tutar as number)
  const say = (h: Hesap) => uyeler.filter((b) => b.hesap === h).length
  const eksik: string[] = []
  if (say('kapsam_disi')) eksik.push(`${fmtInt(say('kapsam_disi'))} kural kapsam dışı`)
  if (say('veri_yok')) eksik.push(`${fmtInt(say('veri_yok'))} kural veri yok`)
  if (say('kilitli')) eksik.push(`${fmtInt(say('kilitli'))} kural kilitli`)
  const tutarsiz = acik.length - tutarlar.length
  if (tutarsiz) eksik.push(`${fmtInt(tutarsiz)} bulgunun tutarı veri yok`)
  const hesaplanan = uyeler.length - say('kapsam_disi') - say('veri_yok') - say('kilitli')
  let bos: string | null = null
  if (tutarlar.length === 0 && tutarsiz === 0) {
    if (uyeler.length === 0) bos = 'bu ailede kural yok'
    else if (eksik.length === 0) bos = 'açık bulgu yok'
    else if (hesaplanan > 0) bos = `hesaplanan ${fmtInt(hesaplanan)} kuralda açık bulgu yok`
  }
  return { tutarlar, eksik, bos }
}

// ── Liste ────────────────────────────────────────────────────────────────────────────────────────

function sutunlar(ac: (b: Bulgu) => void, kisitli: boolean): Column<Bulgu>[] {
  return [
    { key: 'alan', header: 'Alan', width: '96px', cell: (b) => <Chip>{b.alan}</Chip>, phoneSlot: 'badge' },
    {
      key: 'bulgu',
      header: 'Bulgu',
      width: 'minmax(260px,3fr)',
      phoneSlot: 'title',
      cell: (b) => {
        // mesaj18: tablo satırında 0 yardımcı satır — sayı/dayanak satırı (i) içinde, metin aynen
        const alt = [sayiMetni(b), b.alt].filter(Boolean).join(' · ')
        return (
          <span className="dui-cellstack__row">
            <EntityLink className="dui-truncate" onOpen={() => ac(b)} title={b.baslik}>
              {b.baslik}
            </EntityLink>
            {alt && (
              <Bilgi label={`${b.baslik}: ayrıntı`} title="Ayrıntı" align="end" telefonYazi="Ayrıntı">
                {alt}
              </Bilgi>
            )}
          </span>
        )
      },
    },
    { key: 'olcu', header: 'Ölçü', width: 'minmax(180px,1.4fr)', tur: 'sayi', cell: (b) => <OlcuHucresi b={b} />, phoneSlot: 'value' },
    {
      key: 'ekran',
      header: kisitli ? 'Ekran' : 'Ekran · durum',
      width: 'minmax(180px,1.2fr)',
      priority: 2,
      phoneSlot: 'meta',
      // Tur 63-C: bağlantı ve durum ortak hücre yığınında ayrı parça (durum rozet) — yapışık okunmaz
      cell: (b) => (
        <CellStack
          primary={
            <Link className="dui-link" to={b.hedef} onClick={(e) => e.stopPropagation()}>
              {b.hedefAd} ›
            </Link>
          }
          extra={kisitli ? undefined : <DurumRozeti b={b} />}
        />
      ),
    },
  ]
}

const uretmeyenNeden = (b: Bulgu) =>
  b.hesap === 'temiz' ? (b.grup === 'endeks' ? (b.alt ?? '—') : PARA_DISI.includes(b.grup) ? `0 ${b.degerBirim ?? b.birim ?? ''}` : `0 ${b.birim ?? ''} · ${fmtAmount(0, 'TL')}`) : (b.neden ?? '—')
const hesapMetni = (b: Bulgu) => HESAP_METNI[b.hesap as Exclude<Hesap, 'bulgu'>] ?? ''
const uretmeyenSutunlari: Column<Bulgu>[] = [
  { key: 'kural', header: 'Kural', cell: (b) => b.baslik, text: (b) => b.baslik },
  {
    key: 'hesap',
    header: 'Hesap',
    text: hesapMetni,
    cell: (b) => (
      <StatusBadge kind={b.hesap === 'temiz' ? 'normal' : b.hesap === 'kilitli' || b.hesap === 'kapsam_disi' ? 'kilitli' : 'bos'}>{hesapMetni(b)}</StatusBadge>
    ),
  },
  { key: 'neden', header: 'Neden', cell: uretmeyenNeden, text: uretmeyenNeden },
]

function Hesaplanmayanlar({ items }: { items: Bulgu[] }) {
  const xs = items.filter((b) => b.hesap !== 'bulgu' && b.durum !== 'kapatildi')
  if (!xs.length) return null
  return (
    <div className="dui-stack" data-testid="bulgu-uretmeyen">
      <span>
        <strong>Bulgu üretmeyen kurallar</strong> — bulgu yok = hesaplandı, sorun yok (gerçek sıfır) · veri yok / kilitli / kapsam dışı = hesaplanamadı, 0 değil
      </span>
      {/* Mesaj 40 K16 (Tur 52a-D): filtreli küçük tablo sarmalayıcısı yerine DataTable (sayfa kipi, tüm satırlar) */}
      <DataTable label="Bulgu üretmeyen kurallar" rows={xs} rowKey={(b) => b.kural} columns={uretmeyenSutunlari} />
    </div>
  )
}

// ── Çekmece ──────────────────────────────────────────────────────────────────────────────────────

type CekmeceSekme = 'kanit' | 'kayitlar' | 'gecmis'

function kanitSutunlari(adlar: string[], ac: (r: KanitSatir) => void): Column<KanitSatir>[] {
  const [a, b, c] = adlar.length === 3 || adlar.length === 5 ? adlar : ['Kayıt', 'Değer', 'TL']
  // m29a: "En ucuz teklif seçilmedi" iki sütun daha taşır — bilinen toplam maliyet farkı + ticari şart satır notu
  const ek: Column<KanitSatir>[] =
    adlar.length === 5
      ? [
          {
            key: 'toplam-maliyet',
            header: adlar[3] ?? 'Maliyet farkı',
            width: '120px',
            tur: 'tutar',
            cell: (r) => (r.toplamMaliyet === null ? <NoData>bilinmiyor</NoData> : <span className="dui-num">{fmtAmount(r.toplamMaliyet) ?? '—'}</span>),
          },
          { key: 'not', header: adlar[4] ?? 'Not', width: 'minmax(180px,2fr)', cell: (r) => (r.not ? <span className="dui-truncate" title={r.not}>{r.not}</span> : <NoData />) },
        ]
      : []
  return [
    {
      key: 'kayit',
      header: a ?? 'Kayıt',
      width: 'minmax(180px,2.2fr)',
      phoneSlot: 'title',
      cell: (r) => (
        <CellStack
          title={[r.ad, r.alt].filter(Boolean).join(' · ')}
          primary={
            r.cekmece ? (
              <EntityLink onOpen={() => ac(r)} title={r.ad ?? undefined}>
                {r.ad ?? '—'}
              </EntityLink>
            ) : (
              (r.ad ?? '—')
            )
          }
          secondary={r.alt ?? undefined}
        />
      ),
    },
    { key: 'deger', header: b ?? 'Değer', width: 'minmax(170px,2fr)', phoneSlot: 'meta', cell: (r) => <span className="dui-num">{r.deger ?? '—'}</span> },
    {
      key: 'try',
      header: c ?? 'TL',
      width: '96px',
      tur: 'tutar',
      phoneSlot: 'value',
      cell: (r) => (r.tutar === null ? <NoData>kur yok</NoData> : <span className="dui-num">{fmtAmount(r.tutar) ?? '—'}</span>),
    },
    ...ek,
  ]
}

/** Kanıt kayıtları tablo filtresi: ad / değer metin, TRY para (tutarsız satır "kur yok" — hücrenin yazdığı gibi). */
const KANIT_FILTRE: TotalListFiltresi<KanitSatir>['sutunlar'] = {
  kayit: { tur: 'metin', deger: (r) => [r.ad, r.alt].filter(Boolean).join(' · ') || null },
  deger: { tur: 'metin', deger: (r) => r.deger },
  try: { tur: 'para', deger: (r) => r.tutar, kurYok: (r) => r.tutar === null },
  'toplam-maliyet': { tur: 'para', deger: (r) => r.toplamMaliyet },
  not: { tur: 'metin', deger: (r) => r.not },
}

function Gecmis({ kural, query }: { kural: string; query: Record<string, unknown> }) {
  const q = useApiGet('/api/bulgular/gecmis', { query: { ...query, kural } })
  if (q.isPending) return <Skeleton layout="satirlar" satir={2} label="Geçmiş yükleniyor" />
  if (q.isError) return <NoticeCard kind="hata" title="Geçmiş alınamadı">{errorText(q.error)}</NoticeCard>
  const rows = arr(obj(q.data)?.rows).map(
    (r, i): GecmisSatir => ({
      key: String(num(r.id) ?? i),
      ts: str(r.ts),
      zaman: fmtTs(r.ts, 'utc') ?? '—',
      kim: r.sistem === true ? 'sistem' : (str(r.kullanici) ?? '—'),
      islem: [str(r.eylem_metni), str(r.neden_metni), str(r.atanan_ad) ? `→ ${str(r.atanan_ad)}` : null].filter(Boolean).join(' · '),
      durum: `${DURUM_METNI[oneOf(r.onceki_durum, DURUMLAR, 'acik')]} → ${DURUM_METNI[oneOf(r.yeni_durum, DURUMLAR, 'acik')]}`,
    }),
  )
  if (!rows.length) return <EmptyState kind="veri-yok" title="Bu bulguda henüz işlem yok" />
  return <FiltreliDataTable tablo="bulgu-gecmis" label="Bulgu geçmişi" rows={rows} rowKey={(r) => r.key} columns={gecmisSutunlari} turler={{ zaman: 'tarih' }} degerler={{ zaman: (r) => r.ts }} />
}

interface GecmisSatir {
  key: string
  ts: string | null
  zaman: string
  kim: string
  islem: string
  durum: string
}
const gecmisSutunlari: Column<GecmisSatir>[] = [
  { key: 'zaman', header: 'Zaman', cell: (r) => r.zaman },
  { key: 'kim', header: 'Kim', cell: (r) => r.kim, text: (r) => r.kim },
  { key: 'islem', header: 'İşlem', cell: (r) => r.islem, text: (r) => r.islem },
  { key: 'durum', tur: 'durum', header: 'Durum', cell: (r) => r.durum, text: (r) => r.durum },
]

/**
 * Ş15 (Tur 18E3): eylem yanıtındaki yeni durum önbellekteki bulgular yanıtına (ham gövde) yazılır — liste, aile sekmesi
 * sayısı ve çekmece HEMEN güncellenir. Kök neden: durum yazımı sunucudaki bulgular önbelleğini (veri sürümü) geçersiz
 * kılar, bir sonraki liste isteği tüm kuralları yeniden hesaplar (demo verisinde ~7 sn); diyalog bu tazelemeyi
 * BEKLİYORDU — ekran ve diyalog saniyelerce eski hâlde kalıyor, ikinci basış riski doğuyordu. Tazeleme arkada sürer.
 * Bilinmeyen gövde / kural → gövde aynen döner (uydurma yok).
 */
export function bulguDurumunuYaz(
  raw: unknown,
  kural: string,
  d: { durum: Durum; atanan?: { id: number; ad: string | null } | null; kapanisNedeni?: string | null },
): unknown {
  const o = obj(raw)
  if (!o || !Array.isArray(o.items)) return raw
  return {
    ...o,
    items: o.items.map((x) => {
      const it = obj(x)
      if (!it || it.kural !== kural) return x
      return {
        ...it,
        durum: d.durum,
        ...(d.atanan !== undefined ? { atanan: d.atanan } : {}),
        kapanis_nedeni: d.durum === 'kapatildi' ? (d.kapanisNedeni ?? it.kapanis_nedeni ?? null) : null,
      }
    }),
  }
}

const EYLEM_SONUC: Record<string, string> = {
  isaretle: 'Bulgu işaretlendi.',
  isareti_kaldir: 'İşaret kaldırıldı.',
  ata: 'Atama kaydedildi.',
  kapat: 'Bulgu kapatıldı.',
  yeniden_ac: 'Bulgu yeniden açıldı.',
}

function Eylemler({ b, v, query }: { b: Bulgu; v: BulgularVeri; query: Record<string, unknown> }) {
  const send = useSend()
  const qc = useQueryClient()
  const [hata, setHata] = useState<string | null>(null)
  const [sonuc, setSonuc] = useState<string | null>(null)
  const [pencere, setPencere] = useState<'kapat' | 'ata' | null>(null)
  const [neden, setNeden] = useState('')
  const [kisi, setKisi] = useState('')
  const kullanicilar = useApiGet('/api/auth/users', undefined, { enabled: v.yazabilir && pencere === 'ata' })
  async function yap(eylem: string, ek: Record<string, unknown> = {}) {
    setHata(null)
    setSonuc(null)
    try {
      // tazeleme listesi VERİLMEZ (send onu bekler); yanıt önbelleğe yazılır, tazeleme arkada (Ş15)
      const out = obj(await send('POST', '/api/bulgular/eylem', { query, body: { kural: b.kural, eylem, ...ek } }))
      setPencere(null)
      const durum = oneOf(out?.durum, DURUMLAR, b.durum)
      const atananId = out && 'atanan_id' in out ? num(out.atanan_id) : undefined
      const atanan =
        atananId === undefined
          ? undefined
          : atananId === null
            ? null
            : { id: atananId, ad: kisiler.find((k) => k.value === String(atananId))?.label ?? (b.atanan?.id === atananId ? b.atanan.ad : null) }
      qc.setQueriesData({ queryKey: ['api', '/api/bulgular/'] }, (eski: unknown) =>
        bulguDurumunuYaz(eski, b.kural, { durum, atanan, kapanisNedeni: str(out?.neden) }),
      )
      void qc.invalidateQueries({ queryKey: ['api', '/api/bulgular/'] })
      void qc.invalidateQueries({ queryKey: ['api', '/api/bulgular/gecmis'] })
      setSonuc(EYLEM_SONUC[eylem] ?? 'Kaydedildi.')
    } catch (e) {
      setHata(errorText(e))
    }
  }
  const bulgu = b.hesap === 'bulgu'
  const kapali = b.durum === 'kapatildi'
  const secenek = Object.entries(v.nedenler).map(([value, label]) => ({ value, label }))
  // Yalnız KISITSIZ kullanıcıya atanır (KAPI, Tur 5 küçükler): firma kısıtlı ya da sütun kurallı kullanıcı bulgu durumunu
  // göremez; sunucu da 400 verir. Kısıtsız = yönetici YA DA (tüm firmalar + sütun kuralı yok) — app.auth ile aynı ölçüt.
  const kisiler = arr(kullanicilar.data)
    .filter((u) => u.role === 'admin' || (u.all_companies === true && arr(u.veri_yetkisi).length === 0))
    .map((u) => ({ value: String(num(u.id) ?? ''), label: str(u.username) ?? '—' }))
  return (
    <Card title="Bulguyla ne yapılır" gap="tight">
      {v.yazabilir ? (
        <span>
          {!kapali && bulgu && b.durum !== 'isaretli' && <Button icon="tag" onClick={() => void yap('isaretle')}>İşaretle</Button>}
          {b.durum === 'isaretli' && <Button icon="tag" onClick={() => void yap('isareti_kaldir')}>İşareti kaldır</Button>}
          {!kapali && bulgu && <Button icon="user" onClick={() => setPencere('ata')}>Ata</Button>}
          {!kapali && bulgu && <Button icon="check" variant="primary" onClick={() => setPencere('kapat')}>Kapat</Button>}
          {kapali && <Button icon="circle-dashed" onClick={() => void yap('yeniden_ac')}>Yeniden aç</Button>}
        </span>
      ) : (
        <span className="dui-card__sub">Yalnız yönetici işaretler, atar ve kapatır; siz bulguyu okuyabilirsiniz.</span>
      )}
      {hata && <NoticeCard kind="hata" title="İşlem yapılmadı">{hata}</NoticeCard>}
      {sonuc && (
        <span className="dui-card__sub" role="status" data-testid="bulgu-eylem-sonuc">
          {sonuc}
        </span>
      )}
      <span className="dui-card__sub">
        Kapatırken neden seçilir: “beklenen (kur, sözleşme)”, “veri hatası”, “incelendi, işlem yok”. Kapatılan bulgu yeni veride tekrar oluşursa “yeniden açıldı” olarak döner. {v.erp ?? 'ERP’ye hiçbir şey yazılmaz.'}
      </span>
      <Dialog
        open={pencere === 'kapat'}
        title="Bulguyu kapat"
        sub={b.baslik}
        icon="check"
        onClose={() => setPencere(null)}
        footerNote="ERP’ye hiçbir şey yazılmaz."
        actions={
          <>
            <Button data-autofocus onClick={() => setPencere(null)}>Vazgeç</Button>
            <Button variant="primary" disabled={!neden} onClick={() => void yap('kapat', { neden })}>Kapat</Button>
          </>
        }
      >
        <Field label="Kapatma nedeni">
          <Select aria-label="Kapatma nedeni" value={neden} onChange={(e) => setNeden(e.target.value)} options={[{ value: '', label: 'Seçin' }, ...secenek]} />
        </Field>
      </Dialog>
      <Dialog
        open={pencere === 'ata'}
        title="Bulguyu ata"
        sub={b.baslik}
        icon="user"
        onClose={() => setPencere(null)}
        actions={
          <>
            <Button data-autofocus onClick={() => setPencere(null)}>Vazgeç</Button>
            <Button variant="primary" disabled={!kisi} onClick={() => void yap('ata', { atanan_id: kisi === 'yok' ? null : Number(kisi) })}>Ata</Button>
          </>
        }
      >
        <Field label="Kime">
          <Select aria-label="Atanacak kişi" value={kisi} onChange={(e) => setKisi(e.target.value)} options={[{ value: '', label: 'Seçin' }, ...(b.atanan ? [{ value: 'yok', label: 'Atamayı kaldır' }] : []), ...kisiler]} />
        </Field>
      </Dialog>
    </Card>
  )
}

/** Kayıtlar sekmesinde sunucudan bir istekte gelen kanıt satırı (ilk 20 `/api/bulgular/` yanıtında). */
export const KANIT_SAYFA = 20

/**
 * Bulgu çekmecesi (Tur 36-D · m25-bulgu-r): Kanıt (üst şerit + kanıt görseli + cümle + Eylem + sekme dizini) ·
 * Kayıtlar (gerçek toplam; ilk 20'den sonrası `/api/bulgular/kanit` ile 20'şer — sessiz kesme yok) · Geçmiş.
 * Dayanak ayrı sekme değil: Kanıt bölümünün (i) içeriği (K5 tekrar yok).
 */
function BulguCekmecesi({ b, v, query, kapsamMetni, onClose }: { b: Bulgu; v: BulgularVeri; query: Record<string, unknown>; kapsamMetni: string; onClose: () => void }) {
  const [sekme, setSekmeHam] = useState<CekmeceSekme>('kanit')
  const idBase = `bulgu-${b.kural}`
  const gq = useApiGet('/api/bulgular/gecmis', { query: { ...query, kural: b.kural } }, { enabled: !v.kisitli })
  const gecmisSayi = v.kisitli ? null : gq.data ? arr(obj(gq.data)?.rows).length : null
  const setSekme = (k: string) => setSekmeHam(k === 'kayitlar' || k === 'gecmis' ? k : 'kanit')
  // Tur 37-P2: bulgu çekmecesi KÖK kalır; kanıt kaydı ikinci yuvada açılır (bileşen çekmece ağacının dışında → açıkça `cocuk`)
  const { open: cekmeceAc } = useDrawerStack()
  const kanitAc = (r: KanitSatir) => {
    const ref = r.cekmece ? parseDrawerRef(`${r.cekmece.kind}:${r.cekmece.id}`) : null
    if (ref) cekmeceAc(ref, { cocuk: true })
  }
  const sekmeler: { key: CekmeceSekme; label: string; soru: string; count?: number | null }[] = [
    { key: 'kanit', label: 'Kanıt', soru: 'Bulgu gerçek mi, ne yapmalı?' },
    { key: 'kayitlar', label: 'Kayıtlar', soru: 'Hangi kayıtlara dayanıyor?', count: b.hesap === 'bulgu' ? b.kanit.toplam : null },
    ...(v.kisitli ? [] : [{ key: 'gecmis' as const, label: 'Geçmiş', soru: 'Bulguya ne oldu?', count: gecmisSayi }]),
  ]
  // Tur 23-B: kendi Drawer'ını sağa sabit çizmez — çekmece yüzeyine kaydolur (yan yana, örtme yok, dock)
  useSayfaCekmecesi({
    anahtar: `bulgu-${b.kural}`,
    etiket: b.baslik,
    trail: ['Bulgular', b.baslik],
    onClose,
    title: [sayiMetni(b), b.baslik].filter(Boolean).join(' · '),
    sub: (
      <span>
        {b.alan} · {b.olcu} · {kapsamMetni}
      </span>
    ),
    tabs: <OverflowTabs label="Bulgu sekmeleri" idBase={idBase} active={sekme} onChange={setSekme} items={sekmeler.map((x) => ({ key: x.key, label: x.label, count: x.count, hint: x.soru }))} />,
    content: (
      <TabPanel idBase={idBase} tabKey={sekme}>
        {sekme === 'kanit' && (
          <div className="dui-stack" data-testid="bulgu-kanit">
            <MetricStrip label="Bulgu şeridi" items={bulguSeridi(b, v)} />
            <KanitBolumu b={b} v={v} />
            {v.kisitli ? (
              <NoticeCard kind="bilgi" title={v.durumNotu ?? 'Bulgu durumu yönetici görünümünde izlenir'}>
                Veri yetkiniz kısıtlı: yalnız kendi kapsamınızın hesaplanmış bulgularını görürsünüz. {v.erp ?? 'ERP’ye hiçbir şey yazılmaz.'}
              </NoticeCard>
            ) : (
              <Eylemler b={b} v={v} query={query} />
            )}
            <SekmeDizini items={sekmeler.filter((x) => x.key !== 'kanit').map((x) => ({ key: x.key, label: x.label, desc: x.soru, count: x.count }))} onOpen={setSekme} />
            <SourceLine label={`Kural · ${b.olcu}`} file={null} info={b.tanim ?? undefined} />
          </div>
        )}
        {sekme === 'kayitlar' && <KanitKayitlari b={b} query={query} onOpen={kanitAc} />}
        {sekme === 'gecmis' && !v.kisitli && <Gecmis kural={b.kural} query={query} />}
      </TabPanel>
    ),
  })
  return null
}

/** Üst şerit: etki (TRY ya da kendi birimi) · sayı · kanıt kaydı · kur yok · durum. Bilinmeyen değer "veri yok". */
export function bulguSeridi(b: Bulgu, v: Pick<BulgularVeri, 'kisitli'>): StripItem[] {
  const paraDisi = PARA_DISI.includes(b.grup)
  const tm = b.toplamMaliyet
  const out: StripItem[] = [
    // m29a (KAPI 5): "En ucuz teklif seçilmedi"de ana sayı BİLİNEN toplam maliyet farkı, fiyat farkı yanında
    ...(tm && !paraDisi
      ? [
          { key: 'toplam-maliyet', label: 'Toplam maliyet farkı', value: tm.tutar === null ? null : fmtAmount(tm.tutar), unit: 'TL', sub: `bilinen · ${fmtInt(tm.bilinen)} / ${fmtInt(tm.toplam)} kalem`, info: tm.kural ?? undefined },
          { key: 'etki', label: 'Fiyat farkı', value: b.tutar === null ? null : fmtAmount(b.tutar), unit: 'TL', info: b.olcu },
        ]
      : [
          paraDisi
            ? { key: 'etki', label: 'Değer', value: degerMetni(b) }
            : { key: 'etki', label: 'Etki', value: b.tutar === null ? null : fmtAmount(b.tutar), unit: 'TL', info: b.olcu },
        ]),
    { key: 'sayi', label: b.birim ? `Sayı · ${b.birim}` : 'Sayı', value: b.sayi === null ? null : fmtInt(b.sayi) },
    { key: 'kayit', label: 'Kayıt', value: b.hesap === 'bulgu' ? fmtInt(b.kanit.toplam) : null, info: 'kanıt kümesinin tamamı (Kayıtlar sekmesi)' },
  ]
  if (!paraDisi) out.push({ key: 'kuryok', label: 'Kur yok', value: fmtInt(b.kurYok), mark: b.kurYok > 0 ? 'dikkat' : undefined, info: 'kuru olmayan döviz kalemi tutara girmez' })
  if (!v.kisitli) out.push({ key: 'durum', label: 'Durum', value: DURUM_METNI[b.durum], mark: b.durum === 'yeniden_acildi' ? 'dikkat' : undefined })
  return out
}

/** Kanıt bölümü: en büyük kanıt kayıtları çubukla (TRY) + bulgu cümlesi; Dayanak (i)'de. */
function KanitBolumu({ b, v }: { b: Bulgu; v: BulgularVeri }) {
  const dayanak = (
    <>
      <span>{b.tanim ?? 'Tanım API dayanağında gelmedi.'}</span>
      {b.kurYok > 0 && <span className="dui-card__sub">{`kur yok: ${fmtInt(b.kurYok)} kayıt — tutara girmedi`}</span>}
      {b.haric.map((h) => (
        <span key={h.metin} className="dui-card__sub">{`hariç: ${fmtInt(h.sayi)} · ${h.metin}`}</span>
      ))}
      {b.not && <span className="dui-card__sub">{b.not}</span>}
      {v.sira && <span className="dui-card__sub">{`sıra: ${v.sira}`}</span>}
    </>
  )
  if (b.hesap !== 'bulgu')
    return (
      <section className="dui-stack">
        <SectionHead title="Kanıt" info={dayanak} infoLabel="Kanıt: dayanak" />
        <NoticeCard kind={b.hesap === 'temiz' ? 'gercek-sifir' : 'veri-yok'} title={b.hesap === 'temiz' ? 'Hesaplandı, bulgu yok' : HESAP_METNI[b.hesap]}>
          {b.neden ?? b.alt ?? ''}
        </NoticeCard>
      </section>
    )
  const tutarli = b.kanit.satirlar.filter((r) => r.tutar !== null).slice(0, 5)
  const max = Math.max(0, ...tutarli.map((r) => r.tutar ?? 0))
  return (
    <section className="dui-stack">
      <SectionHead title="Kanıt" count={tutarli.length > 0 ? `en büyük ${fmtInt(tutarli.length)} · TL` : undefined} info={dayanak} infoLabel="Kanıt: dayanak" />
      {tutarli.length > 0 && max > 0 && (
        <div className="dui-stack" role="group" aria-label="En büyük kanıt kayıtları">
          {tutarli.map((r, i) => (
            <HBar key={i} label={r.ad ?? '—'} value={r.tutar} max={max} valueText={fmtAmount(r.tutar)} title={[r.ad, r.alt, r.deger].filter(Boolean).join(' · ')} />
          ))}
        </div>
      )}
      {b.grup === 'endeks' && <OnceSonra b={b} />}
      {toplamMaliyetCumlesi(b) && <p data-testid="bulgu-toplam-maliyet">{toplamMaliyetCumlesi(b)}</p>}
      <p>{[sayiMetni(b), b.alt].filter(Boolean).join(' · ') || b.baslik}</p>
      {b.kanit.kesik && <span className="dui-card__sub">{b.kanit.kesik}</span>}
    </section>
  )
}

/** Tur 37-A: önce/sonra — bulgunun dayandığı fiyat endeksinin aylık serisi (baz ay = 100). Değeri olan ay yoksa ya da
 * sunucu seri göndermediyse "veri yok". Kaç üründen hesaplandığı bulgu cümlesinde (sayı = ürün); ay başına `seri.n`. */
export function OnceSonra({ b }: { b: Pick<Bulgu, 'seri' | 'baslik'> }) {
  const s = b.seri
  const ciz = !!s && s.degerler.some((v) => v !== null)
  return (
    <section className="dui-stack" data-testid="bulgu-once-sonra">
      <SectionHead title="Önce / sonra" count={ciz ? `aylık endeks · baz ${s?.bazAy ?? '—'} = 100` : undefined} />
      {ciz && s ? (
        <LineChart labels={s.aylar.map((a) => (a.length >= 7 ? `${a.slice(5, 7)}.${a.slice(2, 4)}` : a))} series={[{ key: 'endeks', label: 'Fiyat endeksi', tone: 0, values: s.degerler }]} baseline={100} formatValue={(v) => fmtOne(v) ?? ''} label={`${b.baslik} · aylık fiyat endeksi`} height={150} />
      ) : (
        <NoData />
      )}
    </section>
  )
}

/** Kayıtlar sekmesi: Toplamlı liste; ilk 20 bulgu yanıtından, sonrası `/api/bulgular/kanit` (sayfa 2..) — sessiz kesme yok. */
function KanitKayitlari({ b, query, onOpen }: { b: Bulgu; query: Record<string, unknown>; onOpen: (r: KanitSatir) => void }) {
  const ilk = b.kanit.satirlar
  const dq = useInfiniteQuery({
    queryKey: ['bulgu-kanit', b.kural, query],
    initialPageParam: 2,
    enabled: false,
    queryFn: async ({ pageParam, signal }) =>
      arr(obj(await apiGet('/api/bulgular/kanit', { query: { ...query, kural: b.kural, sayfa: pageParam, sayfa_boyu: KANIT_SAYFA } }, signal))?.satirlar).map(parseKanitSatir),
    getNextPageParam: (last, pages) => (last.length === KANIT_SAYFA ? pages.length + 2 : undefined),
  })
  const rows = useMemo(() => [...ilk, ...(dq.data?.pages.flat() ?? [])], [ilk, dq.data])
  const bitti = dq.data ? !dq.hasNextPage : ilk.length < KANIT_SAYFA
  // Tablo filtresi listenin TAMAMINDA (yalnız yüklenen sayfada değil): filtre kurulunca kalan sayfalar sırayla gelir
  const [tumu, setTumu] = useState(false)
  const { isFetching, refetch, fetchNextPage } = dq
  const varVeri = !!dq.data
  useEffect(() => {
    if (!tumu || bitti || isFetching) return
    void (varVeri ? fetchNextPage({ cancelRefetch: false }) : refetch({ cancelRefetch: false }))
  }, [tumu, bitti, isFetching, varVeri, fetchNextPage, refetch, rows.length])
  if (b.hesap !== 'bulgu') return <NoticeCard kind="veri-yok" title={HESAP_METNI[b.hesap] ?? 'Kanıt yok'}>{b.neden ?? ''}</NoticeCard>
  const dahasi = () => {
    if (bitti || dq.isFetching) return
    void (dq.data ? dq.fetchNextPage({ cancelRefetch: false }) : dq.refetch({ cancelRefetch: false }))
  }
  return (
    <div className="dui-stack" data-testid="bulgu-kayitlar">
      <FiltreliTotalList
        title="Kayıtlar"
        label="Kanıt kayıtları"
        rows={rows}
        total={b.kanit.toplam}
        columns={kanitSutunlari(b.kanit.sutunlar, onOpen)}
        rowKey={(r) => `${r.cekmece?.kind ?? 'x'}-${r.cekmece?.id ?? ''}-${r.ad ?? ''}-${r.deger ?? ''}-${r.alt ?? ''}`}
        mode="sekme"
        tabLabel="Kayıtlar"
        onLoadMore={bitti ? undefined : dahasi}
        loading={dq.isFetching}
        onOpen={(r) => onOpen(r)}
        empty={<NoticeCard kind="bilgi" title="Kanıt satırı yok">{b.alt ?? ''}</NoticeCard>}
        filtre={{
          sutunlar: KANIT_FILTRE,
          tumunuYukle: bitti ? undefined : () => setTumu(true),
          toplamSutunu: 'try',
        }}
      />
      {bitti && rows.length < b.kanit.toplam && (
        <span className="dui-card__sub">{b.kanit.kesik ?? `kaynak listede ${fmtInt(rows.length)} kayıt var; ${fmtInt(b.kanit.toplam)} kuralın tam kümesidir`}</span>
      )}
    </div>
  )
}

/**
 * Aile sekmeleri (mesaj10 N3 · T10C): her ölçü ailesi bir sekme; sekme sayısı KENDİ biriminde, aileler TOPLANMAZ.
 * Para aileleri (fırsat, kontrol dışı, açık tutar, maruz kalan) içindeki kurallar çakışır ("ayrı hesaplar; toplanmaz") →
 * sekme sayısı açık bulgu adedidir; tutarlar satırda ve bulgu cümlesinde tek tek yazılır. Para dışı aileler kendi birimiyle
 * toplanabilir (TL-yıl · kayıt, `paraDisiOzet`). Sıra: tasarımdaki dört aile, ardından kodda olup tasarımda olmayanlar.
 */
export const BULGU_AILE: { key: Grup; label: string; not: string }[] = [
  { key: 'firsat', label: 'Fazla ödeme', not: 'fazla ödeme ve fırsat · kurallar çakışır, tutarlar toplanmaz' },
  { key: 'kontrol', label: 'Süreç', not: 'kontrol dışı tutar · aynı sipariş birden çok kurala girebilir, toplanmaz' },
  { key: 'nakit', label: 'Nakit', not: 'bağlanan tutar × gün ÷ 365 · TL-yıl, para değil; para ailelerine eklenmez' },
  { key: 'kalite', label: 'Veri kalitesi', not: 'düzeltilecek kayıt sayısı · tutar değil' },
  { key: 'acik', label: 'Açık tutar', not: 'geç fatura ve uzun süredir açık kalem · bugün kapanmamış' },
  { key: 'maruz', label: 'Maruz kalan', not: 'dönem harcaması, açık tutar değil' },
  { key: 'endeks', label: 'Fiyat endeksi', not: 'endeks · tutar değil' },
]

/** Durum süzgeci (sağda): Açık · Atanan · Kapalı · Tümü. Tümü = ailenin TÜM kuralları (bulgu üretmeyenler dahil). */
export type BulguDurum = 'acik' | 'atanan' | 'kapali' | 'tum'
export function durumdakiler(items: Bulgu[], durum: BulguDurum): Bulgu[] {
  if (durum === 'tum') return items
  if (durum === 'kapali') return items.filter((b) => b.durum === 'kapatildi')
  const acik = sekmedekiler(items, 'acik', -1)
  return durum === 'atanan' ? acik.filter((b) => b.atanan !== null) : acik
}

/**
 * Sekme sayısı kendi biriminde: para dışı aile toplamı (TL-yıl · kayıt), diğerlerinde açık bulgu adedi.
 * Ailenin hiçbir kuralı hesaplanamadıysa (hepsi veri yok / kilitli / kapsam dışı) null → "veri yok" (0 yazılmaz).
 */
export function aileSayisi(items: Bulgu[], grup: Grup, kisitli: boolean): string | null {
  const uyeler = items.filter((b) => b.grup === grup)
  if (!uyeler.some((b) => b.hesap === 'bulgu' || b.hesap === 'temiz')) return null
  if (PARA_DISI.includes(grup)) {
    const o = paraDisiOzet(items, grup)
    if (o.deger === null) return `0 ${o.birim}`
    const s = grup === 'nakit' ? fmtScaled(o.deger) : null
    return s ? `${s.value}${s.scale ? ` ${s.scale}` : ''} ${o.birim}` : `${fmtInt(o.deger)} ${o.birim}`
  }
  const acik = kisitli ? uyeler.filter((b) => b.hesap === 'bulgu') : sekmedekiler(uyeler, 'acik', -1)
  return `${fmtInt(acik.length)} bulgu`
}

/** Ailenin bulgu cümlesi: açık bulgu sayısı + en büyüğü; hesaplanamayan üyeler sayısıyla söylenir (görünmeyen veri "yok" okunmaz). */
function aileCumlesi(items: Bulgu[], grup: Grup, kisitli: boolean): string | null {
  const a = BULGU_AILE.find((x) => x.key === grup)
  const uyeler = items.filter((b) => b.grup === grup)
  if (!a || !uyeler.length) return null
  const acik = kisitli ? uyeler.filter((b) => b.hesap === 'bulgu') : sekmedekiler(uyeler, 'acik', -1)
  const o = aileOzeti(items, [grup])
  // para dışı ailede tutar hiç yoktur (değer TL-yıl / kayıt) → "tutarı veri yok" eksiği sayılmaz
  const eksikler = PARA_DISI.includes(grup) ? o.eksik.filter((e) => !e.includes('tutarı veri yok')) : o.eksik
  const eksik = eksikler.length ? ` · ${eksikler.join(' · ')}` : ''
  if (!acik.length) return `${a.label}: ${[...(o.bos ? [o.bos] : []), ...eksikler].join(' · ') || 'bulgu yok'}.`
  const ne = kisitli ? 'bulgu' : 'açık bulgu'
  if (PARA_DISI.includes(grup)) return `${a.label}: ${aileSayisi(items, grup, kisitli) ?? 'veri yok'} (${fmtInt(acik.length)} ${ne})${eksik} — ${a.not}.`
  const enBuyuk = acik.filter((b) => b.tutar !== null).sort((x, y) => (y.tutar ?? 0) - (x.tutar ?? 0))[0]
  const buyuk = enBuyuk ? `; en büyüğü ${enBuyuk.baslik.toLocaleLowerCase('tr')} (${fmtAmount(enBuyuk.tutar, 'TL') ?? '—'})` : ''
  return `${a.label}: ${fmtInt(acik.length)} ${ne}${buyuk}${eksik} — ${a.not}.`
}

// ── Ekran ────────────────────────────────────────────────────────────────────────────────────────

export function BulgularPage() {
  const { apiQuery, firma, yil } = useFilters()
  const me = useCurrentUser()
  const [sp, setSp] = useSearchParams()
  const [durum, setDurum] = useState<BulguDurum>('acik')
  const q = useApiGet('/api/bulgular/', { query: apiQuery })
  const v = useMemo(() => (q.data !== undefined ? parseBulgular(q.data) : null), [q.data])
  const secili = sp.get('bulgu')
  const aileParam = sp.get('aile')
  const aile: Grup = BULGU_AILE.some((a) => a.key === aileParam) ? (aileParam as Grup) : 'firsat'
  const ac = (b: Bulgu) =>
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      next.set('bulgu', b.kural)
      return next
    })
  const kapat = () =>
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      next.delete('bulgu')
      return next
    })
  const setAile = (k: Grup) =>
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      if (k === 'firsat') next.delete('aile')
      else next.set('aile', k)
      return next
    })
  const query = apiQuery as Record<string, unknown>
  const kapsamMetni = `${yil ? `${yil}` : 'tüm dönem'} · ${firma ? 'seçili firma' : 'tüm firmalar'}`
  const uyeler = v ? v.items.filter((b) => b.grup === aile) : []
  const rows = v ? (v.kisitli ? uyeler.filter((b) => b.hesap === 'bulgu') : durumdakiler(uyeler, durum)) : []
  const cekmece = v && secili ? v.items.find((b) => b.kural === secili) : undefined
  const bos =
    durum === 'acik' ? 'Bu ailede açık bulgu yok' : durum === 'atanan' ? 'Bu ailede atanmış açık bulgu yok' : durum === 'kapali' ? 'Bu ailede kapatılan bulgu yok' : 'Bu ailede kural yok'
  const hesaplanamadi = v !== null && !v.items.some((b) => b.hesap === 'bulgu' || b.hesap === 'temiz')

  // Ekranın KENDİ süzgeçleriyle (yıl, firma, alan); kısıtlı görünümde sunucu durum sütunlarını ve Geçmiş'i koymaz
  // Mesaj 40 (Tur 52 P1): Excel eylem çubuğunda; rolde kapalıysa kilit + neden (useExcelEylemi)
  const excelUrl = buildUrl('/api/bulgular/excel', null, query)
  const excel = useExcelEylemi(
    { etiket: 'Excel', secimli: false, hedef: excelUrl, calistir: () => void indir(excelUrl) },
    { sayi: 'Tüm aileler, şu anki süzgeçle', testId: 'bulgu-excel' },
  )
  const bosTur = bosTuru({ toplam: v ? uyeler.length : null, suzgecli: rows.length }) ?? 'veri-yok'
  const sekmeler = BULGU_AILE.map((a) => ({
    key: a.key,
    label: a.label,
    count: q.isPending ? '…' : v ? aileSayisi(v.items, a.key, v.kisitli) : null,
    tone: a.key === aile ? ('kritik' as const) : undefined,
    hint: a.not,
  }))
  const aileNotu = BULGU_AILE.find((a) => a.key === aile)?.not ?? ''
  const ozet = v ? aileOzeti(v.items, [aile]) : null

  return (
      <PageFrame
        density="liste"
        className="page dui-listpage dui-ritim"
        yol="İzle"
        baslik="Bulgular"
        amac="Kuralların veride bulduğu fırsat ve sorunlar; aileler toplanmaz"
        eylemler={
          <ActionBar eylemler={{ excel }} label="Bulgu eylemleri" />
        }
        sekmeler={<Tabs size="md" items={sekmeler} active={aile} onChange={setAile} label="Bulgu aileleri" idBase="bulgular" />}
        suzgec={
          <>
            {v && !v.kisitli && (
              <Segmented<BulguDurum>
                label="Bulgu durumu"
                value={durum}
                onChange={setDurum}
                options={[
                  { value: 'acik', label: 'Açık' },
                  { value: 'atanan', label: 'Atanan' },
                  { value: 'kapali', label: 'Kapalı' },
                  { value: 'tum', label: 'Tümü' },
                ]}
              />
            )}
            <InfoHint label="Sıralama kuralı" title="Sıralama kuralı" testId="bulgu-sira" nasil="TL tutarı büyükten küçüğe · farklı ölçüler toplanmaz · endeks en sonda" />
          </>
        }
      >
        <BulguSatiri>
            <FindingRow
              sentence={v ? aileCumlesi(v.items, aile, v.kisitli) : null}
              loading={q.isPending}
              storageKey={me ? `denk.bulgu.bulgular.${me.id}` : undefined}
              empty={q.isError ? 'Bulgular alınamadı.' : 'Bu ailede kural yok.'}
              detail={
                v && (
                  <div className="dui-stack">
                    <span>{aileNotu}.</span>
                    {ozet && ozet.eksik.length > 0 && <span>{ozet.eksik.join(' · ')}</span>}
                    {v.kisitli && <span>{v.durumNotu ?? 'Bulgu durumu yönetici görünümünde izlenir'}</span>}
                    <span>11 analizden otomatik · aileler toplanmaz (para, TL-yıl ve kayıt ayrı) · TL kur çevrimli (kursuz kayıt hariç, sayılır) · ERP’ye hiçbir şey yazılmaz.</span>
                    <Hesaplanmayanlar items={uyeler} />
                  </div>
                )
              }
            />
        </BulguSatiri>
        {v?.kaliciKural && <BulguKuralKapsami kk={v.kaliciKural} basliklar={Object.fromEntries(v.items.map((b) => [b.kural, b.baslik]))} />}
        {q.isError && (
          <ErrorState title="Bulgular alınamadı" message={`${errorText(q.error)} — ekranda eski sayı bırakılmaz.`} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
        )}
        {hesaplanamadi && (
          <EmptyState kind="veri-yok" title="Bu seçimde bulgu hesaplanamadı">
            Kuralların hiçbiri için veri yok — sayılar 0 değil, bilinmiyor.
          </EmptyState>
        )}
        {/* Tur 63-C: bekleme iskeleti sekme panelinin DIŞINDA — panel (TabStripPanel) `dui-fill` sınıfı taşıyor ve aynı ad
            doluluk çubuğunun `align-items: center` kuralını da alıyor; içindeki iskelet 0 px genişliğe büzülüp görünmüyordu
            (ilk hesap ~8 sn boyunca boş ekran). Kök neden ortak katmanda — ayrıntı RAPOR-63C. */}
        {q.isPending && <Skeleton layout="tablo" label="Bulgular yükleniyor" />}
        <TabStripPanel idBase="bulgular" active={aile}>
          {q.isPending ? null : v ? (
            <FiltreliDataTable
              tablo="bulgular"
              turler={{ olcu: 'sayi' }}
              degerler={{ olcu: olcuDegeri }}
              rows={rows}
              columns={sutunlar(ac, v.kisitli)}
              rowKey={(b) => b.kural}
              label="Bulgular"
              onOpen={ac}
              height="fill"
              rowHeight={64}
              minWidth={720}
              empty={<EmptyState kind={bosTur} title={v.kisitli ? 'Bu ailede bulgu yok' : bos} />}
            />
          ) : null}
        </TabStripPanel>
        <ListFooter
          hints={[
            { keys: ['j', 'k'], label: 'gezin' },
            { keys: ['↵'], label: 'aç' },
          ]}
          count={v ? `${fmtInt(rows.length)} ${durum === 'tum' && !v.kisitli ? 'kural' : 'bulgu'}` : undefined}
        />
        {v && cekmece && <BulguCekmecesi key={cekmece.kural} b={cekmece} v={v} query={query} kapsamMetni={kapsamMetni} onClose={kapat} />}
      </PageFrame>
  )
}
