import { createContext, useContext, useRef, useState, type HTMLAttributes, type ReactNode } from 'react'
import { Bilgi } from './Bilgi'
import { Button, Chip } from './Controls'
import { turDavranisi } from './sutunTurleri'
import type { SutunTuru } from './tabloKurali'
import { MQ_PHONE, useKesikBaslik, useMedia } from './useMedia'
import { YatayKaymaKabi } from './YatayKayma'

/** Tablo satırı bağlamı (mesaj18: tablo satırında 0 yardımcı satır) — DataTable satırları sağlar. */
const TabloSatiriCtx = createContext(false)
export function TabloSatiri({ children }: { children: ReactNode }) {
  return <TabloSatiriCtx.Provider value={true}>{children}</TabloSatiriCtx.Provider>
}

/**
 * Yoğun tablo hücre yardımcıları (Denk UI 1.0.1 tablo dili — iş alanı bilmez):
 * - CellStack: iki satırlı hücre (üstte ad, altta mono kod/alt bilgi); uzun metin kırpılır, tamamı ipucunda.
 * - OverflowBadges: tek rozet + "+N" (dar sütun kuralı — rozetler kesilmez, fazlası sayılır; tam liste ipucunda).
 * - MiniTable: açılır kutu içinde küçük tablo (satır başına ayrı değer; toplam satırı çağırandan).
 * - FactStrip: sayfa başında "dayanak" şeridi — etiket + yan yana olgular.
 */
export function CellStack({ primary, secondary, extra, title }: { primary: ReactNode; secondary?: ReactNode; extra?: ReactNode; title?: string }) {
  const satirda = useContext(TabloSatiriCtx)
  if (satirda && secondary !== undefined && secondary !== null && secondary !== '') {
    // tablo satırında tek satır: alt bilgi (kod, dayanak, neden) (i) içinde — metin aynen
    const ad = title ?? (typeof primary === 'string' ? primary : typeof secondary === 'string' ? secondary : 'Hücre')
    return (
      <span className="dui-cellstack dui-cellstack--tek" title={title}>
        <span className="dui-cellstack__row">
          <span className="dui-truncate">{primary}</span>
          {extra}
          <Bilgi label={`${ad}: ayrıntı`} title="Ayrıntı" align="end">
            <span className="dui-num">{secondary}</span>
          </Bilgi>
        </span>
      </span>
    )
  }
  return (
    <span className="dui-cellstack" title={title}>
      <span className="dui-cellstack__row">
        <span className="dui-truncate">{primary}</span>
        {extra}
      </span>
      {secondary !== undefined && <span className="dui-cellstack__sub dui-num dui-truncate">{secondary}</span>}
    </span>
  )
}

export function OverflowBadges({ items, labels }: { items: ReactNode[]; labels: string[] }) {
  if (items.length === 0) return null
  const rest = items.length - 1
  return (
    <span className="dui-overflow" title={labels.join(' · ')}>
      {items[0]}
      {rest > 0 && <Chip label={`+${rest}`} />}
    </span>
  )
}

/**
 * MiniTable kendi sarmalayıcısında yatay kayar (Tur 6 H8): dar ekranda tablo sayfayı taşırmaz, sarmalayıcı klavyeyle
 * odaklanıp ok tuşlarıyla kaydırılır (role=region + ad). Sığan tabloda görünüm aynıdır.
 */
export function MiniTable({
  head,
  rows,
  align: alignProp,
  turler,
  label,
  tabloAdi,
  dar,
  basEki,
  basSinifi,
  sayfaBoyu,
  testId,
}: {
  head: string[]
  /** `uyari` = satır uyarı zeminiyle; `ozellik` = satırın öznitelikleri (fare/odak olayı, test kimliği) */
  rows: { key: string; cells: ReactNode[]; uyari?: boolean; ozellik?: HTMLAttributes<HTMLTableRowElement> & { [k: `data-${string}`]: string | undefined } }[]
  /** ui içi hiza (adaptörler); sayfa `turler` verir — Tur 56: hiza YALNIZ türden */
  align?: ('start' | 'end' | 'center')[]
  /** sütun türleri (metin → sol · sayı/tutar → sağ · kod/tarih/durum/evet-hayır → orta); başlık hücreyle aynı hizada */
  turler?: readonly (SutunTuru | null | undefined)[]
  /** kaydırma bölgesinin erişilebilir adı; verilmezse sütun başlıklarından */
  label?: string
  /** tablonun kendi erişilebilir adı (`<table aria-label>`); verilmezse yalnız kaydırma bölgesi adlıdır */
  tabloAdi?: string
  /** dar kart (telefon): sabit düzen, ilk sütun kalan genişliği alır, uzun metin hücrede kırpılır — yana kaymaz */
  dar?: boolean
  /** başlık eki (sütun sırasıyla; ör. tablo filtresi hunisi) — sağa yaslı sütunda adın önünde */
  basEki?: (i: number) => ReactNode
  /** başlık hücresine ek sınıf (ör. filtreli sütun) */
  basSinifi?: (i: number) => string | undefined
  /** Tur 60: verilirse tablo SAYFALANIR (sessiz kesme yok: "1–20 / 57 · Önceki · 1 / 3 · Sonraki") */
  sayfaBoyu?: number
  testId?: string
}) {
  const ad = label ?? `Tablo: ${head.filter(Boolean).join(', ')}`
  const align = head.map((_, i) => alignProp?.[i] ?? (turler?.[i] ? turDavranisi(turler[i]).hiza : 'start'))
  const hizaCls = (i: number) => (align[i] === 'end' ? 'dui-minitable--end' : align[i] === 'center' ? 'dui-minitable--orta' : '')
  const sy = useTabloSayfasi(rows, sayfaBoyu)
  const gorunen = sy.gorunen
  const kapRef = useRef<HTMLDivElement>(null)
  // Tur 86-h: telefonda yana kayan tablo yok; `dar` olmayan tablo karta düşer, sütun adı değerin solunda (`data-sutun`)
  const kart = useMedia(MQ_PHONE) && !dar
  // Tur 64-B: dar kartta kırpılan hücre tam metnini title'da taşır (üç nokta cells.css'te)
  useKesikBaslik(kapRef, '.dui-minitable--dar td')
  const tablo = (
      <div ref={kapRef} className="dui-minitable-wrap" role="region" aria-label={ad} tabIndex={0} data-testid={testId}>
        <table className={dar ? 'dui-minitable dui-minitable--dar' : kart ? 'dui-minitable dui-minitable--kart' : 'dui-minitable'} aria-label={tabloAdi}>
          <thead>
            <tr>
              {head.map((h, i) => {
                const ek = basEki?.(i)
                const cls = [hizaCls(i), ek ? 'dui-th--ekli' : '', basSinifi?.(i) ?? ''].filter(Boolean).join(' ')
                return (
                  <th key={`${i}:${h}`} className={cls || undefined}>
                    {ek && align[i] === 'end' && ek}
                    {h}
                    {ek && align[i] !== 'end' && ek}
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {gorunen.map((r) => (
              <tr key={r.key} {...r.ozellik} className={[r.uyari ? 'dui-minitable__uyari' : '', r.ozellik?.className ?? ''].filter(Boolean).join(' ') || undefined}>
                {r.cells.map((c, i) => (
                  <td key={i} data-sutun={kart ? head[i] : undefined} className={align[i] === 'end' ? 'dui-minitable--end dui-num' : hizaCls(i) || undefined}>
                    {c}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
  )
  return (
    <>
      <YatayKaymaKabi kayan={kapRef} deps={[head.length, gorunen.length]}>
        {tablo}
      </YatayKaymaKabi>
      <TabloSayfaGezgini s={sy} ad={tabloAdi ?? ad} />
    </>
  )
}

/**
 * Tur 60: tablo sayfalaması — tek kaynak (MiniTable, DataTable `sayfaBoyu`, elle çizilen filtreli tablo). Satır sayısı
 * (ya da `sifirla`) değişince ilk sayfaya döner; çizim sırasında (efektte setState yok).
 * Tur 83: `ekleme` = liste sona eklenerek büyür ("sonraki dilimi yükle"): satır sayısının ARTMASI sayfayı sıfırlamaz
 * (okunan sayfa yerinde kalır); azalma ve `sifirla` değişimi yine 1. sayfa.
 */
export function useTabloSayfasi<R>(rows: readonly R[], sayfaBoyu: number | undefined, sifirla?: unknown, ekleme = false) {
  const [sayfaNo, setSayfaNo] = useState(1)
  const n = rows.length
  const [onceki, setOnceki] = useState<[number, unknown]>([n, sifirla])
  if (onceki[0] !== n || onceki[1] !== sifirla) {
    setOnceki([n, sifirla])
    if (onceki[1] !== sifirla || !ekleme || n < onceki[0]) setSayfaNo(1)
  }
  const son = sayfaBoyu ? Math.max(1, Math.ceil(n / sayfaBoyu)) : 1
  const sayfa = Math.min(Math.max(1, sayfaNo), son)
  const bas = sayfaBoyu ? (sayfa - 1) * sayfaBoyu : 0
  const gorunen = sayfaBoyu ? rows.slice(bas, bas + sayfaBoyu) : rows
  return { gorunen, sayfa, son, bas, n, sayfaBoyu, setSayfa: setSayfaNo }
}

/**
 * "1–20 / 200 · Önceki · 1 / 10 · Sonraki" — tek sayfaya sığan tabloda çizilmez.
 * Tur 83 (telefon ölçümü: "Sonraki" tek başına alt satıra düşüyordu): Önceki · no · Sonraki tek grup (`__gez`, sarmaz);
 * dar ekranda yalnız sayı ile grup arasında satır kırılır. Sayfa değişince tablonun başı ekranın üstünde kaldıysa
 * listenin başına kaydırılır (gezgin tablonun hemen ardından gelir).
 */
export function TabloSayfaGezgini({ s, ad }: { s: ReturnType<typeof useTabloSayfasi<unknown>>; ad: string }) {
  const ref = useRef<HTMLElement>(null)
  if (!s.sayfaBoyu || s.n <= s.sayfaBoyu) return null
  const fmt = (x: number) => x.toLocaleString('tr-TR')
  const git = (p: number) => {
    s.setSayfa(p)
    const tablo = ref.current?.previousElementSibling
    if (tablo && tablo.getBoundingClientRect().top < 0) tablo.scrollIntoView?.({ block: 'start' })
  }
  return (
    <nav ref={ref} className="dui-tablo-sayfa dui-noprint" aria-label={`${ad} sayfaları`} data-testid="tablo-sayfa">
      <span className="dui-num dui-tablo-sayfa__sayi">{`${fmt(s.bas + 1)}–${fmt(Math.min(s.n, s.bas + s.sayfaBoyu))} / ${fmt(s.n)}`}</span>
      <span className="dui-tablo-sayfa__gez">
        <Button variant="ghost" icon="chevron-left" disabled={s.sayfa <= 1} neden="İlk sayfa" onClick={() => git(s.sayfa - 1)}>
          Önceki
        </Button>
        <span className="dui-num dui-tablo-sayfa__no">{`${fmt(s.sayfa)} / ${fmt(s.son)}`}</span>
        <Button variant="ghost" icon="chevron-right" disabled={s.sayfa >= s.son} neden="Son sayfa" onClick={() => git(s.sayfa + 1)}>
          Sonraki
        </Button>
      </span>
    </nav>
  )
}

export function FactStrip({ label, children, end }: { label: string; children: ReactNode; end?: ReactNode }) {
  return (
    <div className="dui-factstrip" role="group" aria-label={label}>
      <span className="dui-factstrip__label">{label}</span>
      <span className="dui-factstrip__items">{children}</span>
      {end && <span className="dui-factstrip__end">{end}</span>}
    </div>
  )
}

export function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <span className="dui-fact">
      <span className="dui-fact__label">{label}</span>
      {children}
    </span>
  )
}
