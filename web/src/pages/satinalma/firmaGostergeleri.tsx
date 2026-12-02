/**
 * Performans / Nakit ve vade › firma göstergeleri (Mesaj 14 N3 + N4, T15D). Veri `/api/analiz/firma-gostergeleri`;
 * hesaplar sunucuda T13D tanımlarından (icgoru.termin_ozeti, kapanma_ozeti, _faturasiz, fatura_farki_ozeti,
 * mukerrer_fatura_gruplari). Her değer dayanağıyla; veri yoksa "veri yok · neden" (0 yazılmaz). Satır → firma çekmecesi.
 * Masaüstü: tablo satırı (20'şer sayfa) · tablet: tablo, ilk 5 + Tümünü göster · telefon: firma başına kompakt kart,
 * ilk 5 + Tümünü göster (Tur 60-E; aynı değerler, aynı dil).
 */
import { Fragment, useState, type ReactNode } from 'react'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import { useDrawerStack } from '../../drawer/drawerState'
import { useFilters } from '../../shell/filters'
import {
  Bilgi,
  Button,
  Card,
  CellStack,
  DataTable,
  MQ_PHONE,
  MQ_TABLET_DOWN,
  NoData,
  NoticeCard,
  Skeleton,
  TekSatirMetin,
  fmtAmount,
  fmtInt,
  fmtOne,
  fmtPct,
  fmtScaled,
  useMedia,
  type Column,
} from '../../ui'
import { arr, num, obj, str } from './kapsam'
import { TesisKirilimHucresi, tesisKirilimKolonu, tesisKirilimiVar } from './tabloFiltreBag'

export interface Deger {
  deger: number | null
  n: number | null
  neden: string | null
}
export interface FirmaGosterge {
  companyId: number
  code: string | null
  name: string | null
  zamaninda: Deger
  ortGecikme: Deger & { gecikmeYok: boolean }
  kapanma: Deger
  /** T24A: talep → sipariş, sipariş → onay — firma medyanı (gün) + sipariş sayısı (icgoru.siparis_sureleri). */
  talepSiparis: Deger
  siparisOnay: Deger
  faturasiz: Deger & { kurYok: number }
  faturaFarki: Deger & { fazla: number | null; eksik: number | null }
  mukerrer: Deger
  /** Tur 77: tesis kovaları; her kova kendi kalemleriyle hesaplı. Kapı kapalıyken boş. */
  tesisKirilimi: FirmaTesisKovasi[]
}
export type FirmaTesisKovasi = Omit<FirmaGosterge, 'tesisKirilimi'> & { tesis: unknown }

const deger = (v: unknown): Deger => {
  const o = obj(v)
  return { deger: num(o?.deger), n: num(o?.n), neden: str(o?.neden) }
}

/** Satırın ve tesis kovasının ortak ölçüleri (sunucu ikisine aynı `olcu` biçimini verir). */
function olculer(s: Record<string, unknown>) {
  const p = obj(s.performans)
  const n = obj(s.nakit)
  const ff = obj(n?.fatura_farki)
  return {
    companyId: num(s.company_id) ?? -1,
    code: str(s.company_code),
    name: str(s.company_name),
    zamaninda: deger(p?.zamaninda),
    ortGecikme: { ...deger(p?.ort_gecikme), gecikmeYok: obj(p?.ort_gecikme)?.gecikme_yok === true },
    kapanma: deger(p?.kapanma),
    talepSiparis: deger(p?.talep_siparis),
    siparisOnay: deger(p?.siparis_onay),
    faturasiz: { ...deger(n?.faturasiz), kurYok: num(obj(n?.faturasiz)?.kur_yok) ?? 0 },
    faturaFarki: { ...deger(ff), fazla: num(ff?.fazla_try), eksik: num(ff?.eksik_try) },
    mukerrer: deger(n?.mukerrer),
  }
}

export function parseFirmaGostergeleri(d: unknown): { satirlar: FirmaGosterge[]; veriYok: boolean; siparisTarihi: boolean; kurallar: Record<string, string> } | null {
  const r = obj(d)
  if (!r) return null
  const kur = obj(r.kurallar)
  const kurallar: Record<string, string> = {}
  for (const k of Object.keys(kur ?? {})) {
    const t = str(kur?.[k])
    if (t) kurallar[k] = t
  }
  return {
    veriYok: r.veri_yok === true,
    siparisTarihi: r.siparis_tarihi === true,
    kurallar,
    satirlar: arr(r.satirlar)
      .map((s) => ({
        ...olculer(s),
        tesisKirilimi: arr(s.tesis_kirilimi).map((k) => ({ ...olculer(k), tesis: k.tesis })),
      }))
      .filter((s) => s.companyId > 0),
  }
}

/** Fark TL: işaretli (+ fazla / − eksik faturalanan); ikisi birden varsa ayrı yazılır (netleşmiş tek sayı gizlemez). */
export function farkMetni(f: FirmaGosterge['faturaFarki']): string | null {
  if (f.deger === null) return null
  const tam = (v: number) => fmtInt(Math.round(v)) ?? '—'       // fark tam TL yazılır (tasarım: +412.600), ölçeklenmez
  if (f.fazla !== null && f.eksik !== null) return `+${tam(f.fazla)} / −${tam(f.eksik)}`
  if (f.deger === 0) return '0'
  return `${f.deger > 0 ? '+' : '−'}${tam(Math.abs(f.deger))}`
}

const olcekli = (v: number | null) => {
  const s = fmtScaled(v)
  return s ? `${s.value}${s.scale ? ` ${s.scale}` : ''}` : null
}

/** Hücre: değer (mono) + dayanak; değer yoksa "veri yok" + neden. */
function hucre(v: string | null, dayanak: string | null, neden: string | null): { deger: ReactNode; alt: string } {
  return v === null ? { deger: <NoData>veri yok</NoData>, alt: neden ?? 'veri yok' } : { deger: v, alt: dayanak ?? '' }
}

export function performansHucreleri(f: Omit<FirmaGosterge, 'tesisKirilimi'>) {
  const z = f.zamaninda
  const g = f.ortGecikme
  const k = f.kapanma
  return {
    zamaninda: hucre(z.deger !== null ? fmtPct(z.deger) : null, `${fmtInt(z.n) ?? '—'} kalemden`, z.neden),
    gecikme: g.gecikmeYok
      ? { deger: 'gecikme yok' as ReactNode, alt: 'geç kalem yok' }
      : hucre(g.deger !== null ? `${fmtOne(g.deger)} gün` : null, `${fmtInt(g.n) ?? '—'} geç kalem`, g.neden),
    kapanma: hucre(k.deger !== null ? `${fmtOne(k.deger)} gün` : null, `medyan · ${fmtInt(k.n) ?? '—'} kapanmış kalem`, k.neden),
  }
}

export function nakitHucreleri(f: Omit<FirmaGosterge, 'tesisKirilimi'>) {
  const a = f.faturasiz
  const b = f.faturaFarki
  const c = f.mukerrer
  return {
    faturasiz: hucre(a.deger !== null ? (olcekli(a.deger) ?? fmtAmount(a.deger)) : null, `${fmtInt(a.n) ?? '—'} kalem${a.kurYok ? ` · kur yok ${fmtInt(a.kurYok)}` : ''}`, a.neden),
    fark: hucre(farkMetni(b), `${fmtInt(b.n) ?? '—'} kalemde fark`, b.neden),
    mukerrer: hucre(c.deger !== null ? fmtInt(c.deger) : null, `${fmtInt(c.n) ?? '—'} faturadan`, c.neden),
  }
}

const firmaAdi = (f: FirmaGosterge) => (
  <CellStack primary={f.name ?? `#${f.companyId}`} secondary={f.code ?? undefined} />
)

export type FirmaBolum = 'performans' | 'nakit'
/** İki satırlı hücre satır yüksekliği (DataTable: "iki satırlı hücre için 48") — tablo tüm firmaları kesmeden gösterir. */
const FIRMA_SATIR_H = 48
const BASLIK: Record<FirmaBolum, [string, string, string]> = {
  performans: ['Zamanında ve tam', 'Ortalama gecikme', 'Kapanma süresi'],
  nakit: ['Faturası gelmemiş (TL)', 'Fatura – sipariş farkı (TL)', 'Mükerrer fatura'],
}

function uclu(bolum: FirmaBolum, f: Omit<FirmaGosterge, 'tesisKirilimi'>) {
  if (bolum === 'performans') {
    const h = performansHucreleri(f)
    return [h.zamaninda, h.gecikme, h.kapanma]
  }
  const h = nakitHucreleri(f)
  return [h.faturasiz, h.fark, h.mukerrer]
}

/** Sipariş süresi hücresi: medyan gün + kaç siparişten; veri yoksa "veri yok · neden" (0 yazılmaz). */
export function sureHucresi(v: Deger) {
  return hucre(v.deger !== null ? `${fmtOne(v.deger)} gün` : null, `medyan · ${fmtInt(v.n) ?? '—'} sipariş`, v.neden)
}

const SURE_BASLIK: [string, string] = ['Talep → sipariş', 'Sipariş → onay']
const sureIkili = (f: Omit<FirmaGosterge, 'tesisKirilimi'>) => [sureHucresi(f.talepSiparis), sureHucresi(f.siparisOnay)]

type GostergeSatiri = [string, { deger: ReactNode; alt: string }]

/**
 * Tur 60-E: firmanın gösterge satırları (etiket + hücre). `sureler` = Performans'ta T24A sipariş süreleri aynı satıra
 * eklenir (ayrı "Sipariş süreleri" kartı aynı firma listesini ikinci kez çiziyordu; veri aynı uçtan, aynı hesap).
 */
function gostergeler(bolum: FirmaBolum, f: Omit<FirmaGosterge, 'tesisKirilimi'>, sureler: boolean): GostergeSatiri[] {
  const u = uclu(bolum, f).map((h, i): GostergeSatiri => [BASLIK[bolum][i]!, h])
  return sureler ? [...u, ...sureIkili(f).map((h, i): GostergeSatiri => [SURE_BASLIK[i]!, h])] : u
}

export function firmaSutunlari(bolum: FirmaBolum, sureler = false, tesisAcik = false): Column<FirmaGosterge>[] {
  const basliklar: string[] = sureler ? [...BASLIK[bolum], ...SURE_BASLIK] : [...BASLIK[bolum]]
  const col = (i: number, header: string): Column<FirmaGosterge> => ({
    key: `c${i}`,
    header,
    cell: (f) => {
      const h = gostergeler(bolum, f, sureler)[i]![1]
      return <CellStack primary={h.deger} secondary={h.alt} />
    },
    // iki satırlı hücre (değer + dayanak) başa hizalı: değer ve dayanağı aynı hizada (CellStack sütun düzeni)
    width: 'minmax(150px, 1fr)',
    mono: true,
  })
  const tesis = tesisKirilimKolonu<FirmaGosterge, FirmaTesisKovasi>((f) => f.tesisKirilimi, tesisGostergesi(bolum, sureler))
  return [
    { key: 'firma', header: 'Firma', cell: firmaAdi, width: 'minmax(180px, 1.4fr)', phoneSlot: 'title' },
    ...(tesisAcik ? [tesis] : []),
    ...basliklar.map((b, i) => col(i, b)),
  ]
}

/** Tesis kovasının gösterge satırları: tablo sütunu ve telefon kartı aynı metni yazar. */
function tesisGostergesi(bolum: FirmaBolum, sureler: boolean) {
  return (k: FirmaTesisKovasi) => gostergeler(bolum, k, sureler).map(([b, h]) => <span key={b} className="dui-cellstack__row">{b}: {h.deger}</span>)
}

/** Tur 60-E: dar ekranda (telefon + tablet) firma listesi ilk FIRMA_ILK firmayla açılır (sunucu sırası: firma kodu);
 *  kalan sessiz kesilmez — "Tümünü göster (N)". Masaüstü tablo FIRMA_SAYFA'şar sayfalanır. */
export const FIRMA_ILK = 5
/** Tur 83: telefonda firma kartı ~380 px (5 kart 2.700 px sayfa) — telefon ilk 3 kartla açılır, kalan "Tümünü göster". */
export const FIRMA_ILK_TELEFON = 3
export const FIRMA_SAYFA = 20

/** İlk N + "Tümünü göster": `etkin` değilse (ör. masaüstü) tüm satırlar döner. */
export function useIlkN<T>(rows: readonly T[], ilk: number, etkin = true) {
  const [tum, setTum] = useState(false)
  const fazla = etkin && rows.length > ilk
  return { gorunen: fazla && !tum ? rows.slice(0, ilk) : rows, fazla, tum, degistir: () => setTum((t) => !t) }
}

/** "Tümünü göster (N)" / "İlk N … göster" düğmesi (useIlkN ile). */
export function TumunuGoster({ toplam, ilk, tum, onClick, birim, testId }: { toplam: number; ilk: number; tum: boolean; onClick: () => void; birim: string; testId: string }) {
  return (
    <Button variant="ghost" icon={tum ? 'chevron-up' : 'chevron-down'} onClick={onClick} aria-expanded={tum} data-testid={testId}>
      {tum ? `İlk ${fmtInt(ilk)} ${birim} göster` : `Tümünü göster (${fmtInt(toplam)})`}
    </Button>
  )
}

/**
 * Performans ya da Nakit ve vade ekranına yerleşen firma bölümü (aynı satır bileşeni, KAPI 4).
 * Telefon: firma başına KOMPAKT kart (gösterge başına tek satır: ad · değer, dayanak (i) içinde) · tablet: tablo ·
 * ikisinde de ilk FIRMA_ILK firma + "Tümünü göster" · masaüstü: tablo 20'şer sayfa.
 */
export function FirmaGostergeleri({ bolum, sureler = false }: { bolum: FirmaBolum; sureler?: boolean }) {
  const { apiQuery } = useFilters()
  const q = useApiGet('/api/analiz/firma-gostergeleri', { query: apiQuery })
  const { open } = useDrawerStack()
  const telefon = useMedia(MQ_PHONE)
  const dar = useMedia(MQ_TABLET_DOWN)
  const d = q.data !== undefined ? parseFirmaGostergeleri(q.data) : null
  // T24A sipariş süreleri yalnız sipariş tarihi yüklüyse sütun olur (yoksa boş sütun çizilmez, notu yazılır)
  const sure = sureler && bolum === 'performans' && d !== null && d.siparisTarihi
  const ilk = telefon ? FIRMA_ILK_TELEFON : FIRMA_ILK
  const ilkN = useIlkN(d?.satirlar ?? [], ilk, dar)
  const baslik = bolum === 'performans' ? 'Performans · firma göstergeleri' : 'Nakit ve vade · firma göstergeleri'
  const kural = d
    ? (bolum === 'performans'
        ? [d.kurallar.zamaninda, d.kurallar.kapanma, sure ? d.kurallar.siparis_onay : undefined]
        : [d.kurallar.faturasiz, d.kurallar.fatura_farki]
      ).filter(Boolean).join(' · ')
    : ''
  let govde: ReactNode
  if (q.isPending) govde = <Skeleton layout="kart" adet={1} label="Firma göstergeleri yükleniyor" />
  else if (q.isError || !d)
    govde = (
      <NoticeCard kind="hata" title="Firma göstergeleri alınamadı" action={<Button onClick={() => void q.refetch()}>Tekrar dene</Button>}>
        {errorText(q.error)} — ekranda eski sayı bırakılmaz.
      </NoticeCard>
    )
  else if (d.veriYok || d.satirlar.length === 0) govde = <NoticeCard kind="veri-yok" title="Bu seçimde sipariş kalemi yok" />
  else if (telefon)
    govde = (
      <div className="dui-stack" data-testid={`firma-kartlari-${bolum}`}>
        {ilkN.gorunen.map((f) => (
          <Card key={f.companyId} gap="tight" title={firmaBasligi(f)} right={<Button onClick={() => open({ kind: 'firma', id: f.companyId })}>Aç</Button>}>
            <dl className="dui-kv" data-testid="firma-kart-gostergeleri">
              {gostergeler(bolum, f, sure).map(([etiket, h]) => (
                <Fragment key={etiket}>
                  <dt>{etiket}</dt>
                  <dd>
                    <span className="dui-num">{h.deger}</span>
                    {h.alt && (
                      <>
                        {' '}
                        <Bilgi label={`${etiket}: dayanak`} title="Dayanak" align="end">
                          <span className="dui-num">{h.alt}</span>
                        </Bilgi>
                      </>
                    )}
                  </dd>
                </Fragment>
              ))}
              {f.tesisKirilimi.length > 0 && (
                <>
                  <dt>Tesis</dt>
                  <dd>
                    <TesisKirilimHucresi satirlar={f.tesisKirilimi} deger={tesisGostergesi(bolum, sure)} />
                  </dd>
                </>
              )}
            </dl>
          </Card>
        ))}
      </div>
    )
  else
    govde = (
      <DataTable rows={ilkN.gorunen} columns={firmaSutunlari(bolum, sure, tesisKirilimiVar(ilkN.gorunen, (f) => f.tesisKirilimi))} rowKey={(f) => String(f.companyId)} label={baslik}
        onOpen={(f) => open({ kind: 'firma', id: f.companyId })} minWidth={sure ? 940 : 640}
        rowHeight={FIRMA_SATIR_H} sayfaBoyu={FIRMA_SAYFA} />
    )
  const sub = sure
    ? 'firma başına tek satır · süreler firma medyanı, gün · satır firma çekmecesini açar · iptal edilen kalem girmez'
    : 'firma başına tek satır · satır firma çekmecesini açar · iptal edilen kalem girmez'
  return (
    <Card title={baslik} sub={sub}>
      <div className="dui-stack" data-testid={`firma-gostergeleri-${bolum}`}>
        {govde}
        {d && !q.isPending && ilkN.fazla && (
          <TumunuGoster toplam={d.satirlar.length} ilk={ilk} tum={ilkN.tum} onClick={ilkN.degistir} birim="firmayı" testId={`firma-tumu-${bolum}`} />
        )}
        {sureler && bolum === 'performans' && d && !d.veriYok && d.satirlar.length > 0 && !d.siparisTarihi && (
          <span className="dui-card__sub" data-testid="siparis-sureleri-yok">
            Sipariş süreleri (talep → sipariş · sipariş → onay): bu seçimde sipariş tarihi yok — sütun yüklenince açılır.
          </span>
        )}
        {/* Tur 83: kural metni telefonda 12 satıra sarıyordu — tek satır, tamamı (i) içinde */}
        {kural && (
          <TekSatirMetin className="dui-card__sub" baslik="Hesap kuralı">
            {kural}
          </TekSatirMetin>
        )}
      </div>
    </Card>
  )
}

/** Tur 38: kart başlığı — ad koddan farklıysa "01 · Ad" (ad Kod sözlüğünden), değilse yalnız kod ("01 01" tekrarı yok). */
export function firmaBasligi(f: { code: string | null; name: string | null }): string {
  if (f.name && f.code && f.name !== f.code) return `${f.code} · ${f.name}`
  return f.code ?? f.name ?? ''
}
