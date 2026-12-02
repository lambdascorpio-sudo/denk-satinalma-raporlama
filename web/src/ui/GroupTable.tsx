import { isValidElement, useRef, type ReactNode } from 'react'
import { useMedia, useYapisikBaslik } from './useMedia'
import { hucreKesmesi, turAdi, turDavranisi, turSinifi } from './sutunTurleri'
import { YatayKaymaKabi } from './YatayKayma'

/**
 * Gruplu tablo — ekranda ve BASKIDA aynı bileşen (Denk UI 1.4 önerisi, mesaj7 A4 baskı kuralları):
 *  - `caption` satırları <thead> içinde: tarayıcı baskısında HER SAYFADA tekrarlanır (başlık + süzgeç).
 *  - her üst düzey grup ayrı <tbody>: baskıda sayfa ortasından bölünmez (print.css `break-inside: avoid`).
 *  - `foot` <tfoot> içinde: toplam + dayanak satırı her sayfanın altında da basılır.
 *  - `printChunk`: uzun blok `printChunk` satırlık parçalara bölünür (her parça ayrı <tbody>, grup içeren parça
 *    sayfada bölünmez). Parça başında o ana kadarki grup başlık satırları "(devam)" ile TEKRARLANIR — yalnız
 *    baskıda görünür (`dui-gtable__repeat`).
 *  - `keep`: baskıda bölünmeyen kısa sütunlar (tarih, kod); kalan metin sütunları A4'te satır kaydırır (print.css).
 *  - İlk sayfa boş kalmaz: tablonun İLK parçası ve grup başlığı taşımayan (grupsuz) parçalar sayfada akar
 *    (`dui-gtable__block--flow`); yalnız grup parçaları bütün tutulur.
 * Sanal liste DEĞİL (DataTable'ın aksine) — satır sayısı çağıranın sınırıyla gelir. Satır içi stil özniteliği yok (CSP);
 * ölçülü kipte genişlik colgroup'tan, tablo CSS'te %100 (sabit düzen).
 * Mesaj 35 (başlık kuralı — sistem belirteci): başlık kısa addır, ASLA kırılmaz ve "…" ile kesilmez; tam ad ipucunda
 * (`headTitle`). Başlık Mono değil (sayı sütununda da metin yazısı). `groups`: sütun grubu satırı (bitişik aynı ad tek
 * başlık); `sorted`: sıralanan sütun (başlıkta "↓", sütun kalın); `sticky`: ilk sütun sabit (geniş tablo; başlık satırı her tabloda sayfaya yapışık, Tur 49-T).
 */
export function groupSpans(groups: readonly (string | null | undefined)[]): { label: string | null; span: number }[] {
  const out: { label: string | null; span: number }[] = []
  // "" (bilerek başlıksız grup) ile null (grubu verilmemiş) ayrı gruplardır: aralarında ayraç olur, ikisi de başlıksız
  const anahtar: (string | null)[] = []
  for (const g of groups) {
    const k = g === undefined ? null : g
    const son = out[out.length - 1]
    if (son && anahtar[anahtar.length - 1] === k) son.span += 1
    else {
      out.push({ label: g || null, span: 1 })
      anahtar.push(k)
    }
  }
  return out
}
/**
 * Mesaj 37 karar 6 — grup düzeni: grup başlığı kullanan tabloda her sütun bir gruptadır. `""` = bilerek başlıksız grup
 * (yerinde kalır; ör. ilk sütun + kodu, Not), `null` = sunucu grup vermedi → başlıksız SON gruba, sondaki Not türü
 * sütunlardan önce. Eski sunucu (hiç `""` yok): ilk başlıklı gruptan önceki grupsuzlar yerinde kalır. Başlıklı grup
 * yoksa sıra değişmez. Dönen dizi: yeni sıradaki her yerin eski sırası (permütasyon).
 */
export function grupDuzeni(groups: readonly (string | null | undefined)[], turler?: readonly (string | null | undefined)[]): number[] {
  const n = groups.length
  const kimlik = Array.from({ length: n }, (_, i) => i)
  const ilkBaslikli = groups.findIndex((g) => !!g)
  if (ilkBaslikli < 0) return kimlik
  const verilmis = (i: number) => groups[i] !== null && groups[i] !== undefined
  const notMu = (i: number) => i > 0 && turler?.[i] !== undefined && turler?.[i] !== null && turAdi(turler[i]) === 'not'
  // yerinde kalan: grubu verilmiş olanlar + ilk başlıklı gruptan önceki grupsuzlar; sondaki Not türleri ayrı tutulur
  const yerinde = kimlik.filter((i) => verilmis(i) || i < ilkBaslikli)
  let k = yerinde.length
  while (k > 0 && notMu(yerinde[k - 1]!)) k -= 1
  const sondakiNot = yerinde.slice(k)
  const tasinan = kimlik.filter((i) => !verilmis(i) && i > ilkBaslikli)
  const tasinanNot = tasinan.filter(notMu)
  return [...yerinde.slice(0, k), ...tasinan.filter((i) => !notMu(i)), ...tasinanNot, ...sondakiNot]
}

/** Tur 71 (karar: "isimler ortalı, sola yasla"): türden ORTAYA gelen `durum` sütunu gerçekte ad/metin taşıyorsa
 *  (veri satırlarında en uzun değer ≥ 16 harf) sola yaslanır — DataTable ile aynı kural. Açık `align` verilmişse dokunulmaz. */
const UZUN_DEGER = 16
function dugumMetni(n: ReactNode): string {
  if (n === null || n === undefined || typeof n === 'boolean') return ''
  if (typeof n === 'string' || typeof n === 'number') return String(n)
  if (Array.isArray(n)) return n.map(dugumMetni).join('')
  if (isValidElement(n)) return dugumMetni((n.props as { children?: ReactNode }).children)
  return ''
}
export function uzunDurumSutunlari(blocks: readonly GroupTableBlock[], turler: readonly (string | null | undefined)[] | undefined, align?: readonly (string | null | undefined)[]): Set<number> {
  const out = new Set<number>()
  if (!turler) return out
  const adaylar = turler.map((t, i) => (turAdi(t) === 'durum' && t && (align?.[i] === undefined || align?.[i] === null) ? i : -1)).filter((i) => i >= 0)
  if (!adaylar.length) return out
  let bakilan = 0
  for (const b of blocks) {
    for (const r of b.rows) {
      if (r.group !== undefined || r.tone === 'sep') continue
      for (const i of adaylar) if (!out.has(i) && dugumMetni(r.cells[i]).length >= UZUN_DEGER) out.add(i)
      if (++bakilan >= 300 || out.size === adaylar.length) return out
    }
  }
  return out
}

export interface GroupTableRow {
  key: string
  cells: ReactNode[]
  /** grup başlığı satırı (ara toplam taşır); düzey girinti sınıfını seçer */
  group?: 0 | 1
  /** yalnız ekranda (baskıda gizli) ya da yalnız baskıda görünen satır (ör. "ilk N + kalanı sayıyla" özeti) */
  only?: 'screen' | 'print'
  /** Tur 63-H: `hatch` = taralı satır (toplama girmeyen, hücre seçimine girmez) · `sep` = tam genişlik ayraç satırı
   *  (yalnız ilk hücre çizilir, tüm sütunları kaplar) */
  tone?: 'hatch' | 'sep'
}
export interface GroupTableBlock {
  key: string
  rows: GroupTableRow[]
}

interface Parca {
  key: string
  rows: GroupTableRow[]
  repeat: GroupTableRow[]
  /** grup başlığı taşıyor (ya da tekrarlıyor) → baskıda bütün tutulur */
  grup: boolean
}

/** Bloğu en çok `n` BASILAN satırlık parçalara böler (yalnız ekran satırları sayılmaz, bulundukları parçaya eklenir);
 *  her parçaya önceki grup başlıklarını (düzey sırasıyla) ekler. */
export function printChunks(b: GroupTableBlock, n?: number): Parca[] {
  const grupMu = (p: Omit<Parca, 'grup'>) => p.repeat.length > 0 || p.rows.some((r) => r.group !== undefined)
  const basilan = b.rows.filter((r) => r.only !== 'screen').length
  if (!n || n < 1 || basilan <= n) return [{ key: b.key, rows: b.rows, repeat: [], grup: grupMu({ key: b.key, rows: b.rows, repeat: [] }) }]
  const out: Parca[] = []
  const bas: (GroupTableRow | undefined)[] = []
  let i = 0
  b.rows.forEach((r, j) => {
    const gorunur = r.only !== 'screen'
    if ((gorunur && i % n === 0) || out.length === 0) {
      const ilk = r.group ?? 2 // parça bir başlıkla açılıyorsa o düzey ve altı tekrarlanmaz
      out.push({ key: `${b.key}-${j}`, rows: [], repeat: bas.filter((h, d): h is GroupTableRow => !!h && d < ilk), grup: false })
    }
    if (r.group !== undefined) {
      bas[r.group] = r
      bas.length = r.group + 1
    }
    out[out.length - 1]?.rows.push(r)
    if (gorunur) i += 1
  })
  return out.map((p) => ({ ...p, grup: grupMu(p) }))
}

export function GroupTable({
  label,
  head,
  align,
  blocks,
  caption,
  foot,
  printChunk,
  keep,
  basEki,
  basSinifi,
  headTitle,
  groups,
  sorted,
  sortDir,
  onSort,
  sortable,
  sticky,
  turler,
  genislikler,
  ortala,
  duzenli,
}: {
  label: string
  head: string[]
  align?: ('start' | 'end' | 'center')[]
  /** baskıda satır kaydırmayan sütunlar (sayı sütunları `align='end'` ile zaten bölünmez) */
  keep?: boolean[]
  blocks: GroupTableBlock[]
  caption?: ReactNode[]
  foot?: { cells: ReactNode[]; note?: ReactNode }
  printChunk?: number
  /** başlık eki (sütun sırasıyla; ör. tablo filtresi hunisi) — baskıda gizli (`dui-noprint` çağıranda) */
  basEki?: (i: number) => ReactNode
  /** başlık hücresine ek sınıf (ör. filtreli sütun) */
  basSinifi?: (i: number) => string | undefined
  /** başlık ipucu (sütun sırasıyla): kısa başlığın uzun açıklaması — başlık metnine yazılmaz */
  headTitle?: (string | null | undefined)[]
  /** sütun grubu adı (sütun sırasıyla; null = grupsuz) — en az bir ad varsa başlığın üstünde grup satırı çizilir */
  groups?: (string | null | undefined)[]
  /** sıralanan sütunun sırası: başlıkta ok + aria-sort, hücreler kalın (yön `sortDir`, verilmezse azalan) */
  sorted?: number | null
  /** Tur 67-A H4: sıralanan sütunun yönü */
  sortDir?: 'asc' | 'desc'
  /** Tur 67-A H4: başlığa tıklayınca sıralama (sütun sırası) — verilirse başlık adı düğme olur; huni ayrı kalır */
  onSort?: (i: number) => void
  /** sıralanabilen sütunlar (sütun sırasıyla; verilmezse hepsi) */
  sortable?: (boolean | null | undefined)[]
  /** ilk sütun sabit (yatay kaydırmada; yalnız ekranda). Başlık satırı her tabloda sayfaya göre yapışık (Tur 49-T). */
  sticky?: boolean
  /** Mesaj 37 sütun türü (sütun sırasıyla): hiza, yazı, kesme, baskıda bölünmezlik türden (açık `align`/`keep` önceliklidir).
   *  Grup satırı varsa grupsuz sütunlar başlıksız son gruba yerleşir (`grupDuzeni`). */
  turler?: (string | null | undefined)[]
  /** 6 adımla ölçülen sütun genişlikleri (px, sütun sırasıyla) — verilirse sabit düzen (`table-layout: fixed`).
   *  colgroup `width` özniteliği; tablo CSS'te `width:100%` + `table-layout:fixed` (sabit düzen ancak tablo genişliği
   *  otomatik değilken uygulanır — `auto` olunca içerik colları ezer). */
  genislikler?: (number | null | undefined)[]
  /** tüm sütunlar tavanında / 2.200 px'te: tablo durur, kabın ortasında */
  ortala?: boolean
  /** iç: grup düzeni zaten uygulandı (permütasyon bir kez) */
  duzenli?: boolean
}) {
  // Tur 49-T: tablo kendi içinde dikey KAYMAZ; başlık satırı sayfaya göre yapışık (CSS). Yatayda taşarsa kap yalnız yatay
  // kayar ve başlık kabın `--dui-tasar-dy` değişkeniyle tutulur (useYapisikBaslik). Kancalar dallanmadan ÖNCE (kanca sırası sabit).
  const kapRef = useRef<HTMLDivElement>(null)
  const baski = useMedia('print')
  const tasar = useYapisikBaslik(kapRef, !baski, [head.length, blocks.length, genislikler?.join(',')])
  // Mesaj 37: grupsuz sütunlar başlıksız son gruba — tüm sütun dizileri (başlık, hücre, toplam) aynı permütasyonla
  const sira = groups && turler && !duzenli ? grupDuzeni(groups, turler) : null
  if (sira && sira.some((x, i) => x !== i)) {
    const p = <X,>(a: readonly X[] | undefined) => (a ? sira.map((i) => a[i] as X) : undefined)
    const ic = (r: GroupTableRow): GroupTableRow => ({ ...r, cells: p(r.cells) ?? r.cells })
    return (
      <GroupTable
        label={label}
        head={p(head)!}
        align={p(align)}
        blocks={blocks.map((b) => ({ ...b, rows: b.rows.map(ic) }))}
        caption={caption}
        foot={foot ? { ...foot, cells: p(foot.cells)! } : undefined}
        printChunk={printChunk}
        keep={p(keep)}
        basEki={basEki ? (i) => basEki(sira[i]!) : undefined}
        basSinifi={basSinifi ? (i) => basSinifi(sira[i]!) : undefined}
        headTitle={p(headTitle)}
        groups={p(groups)}
        sorted={sorted === null || sorted === undefined ? sorted : sira.indexOf(sorted)}
        sortDir={sortDir}
        onSort={onSort ? (i) => onSort(sira[i]!) : undefined}
        sortable={p(sortable)}
        sticky={sticky}
        turler={p(turler)}
        genislikler={p(genislikler)}
        ortala={ortala}
        duzenli
      />
    )
  }
  const turlerS = turler
  const uzun = uzunDurumSutunlari(blocks, turlerS, align)
  const hizaOf = (i: number) => align?.[i] ?? (uzun.has(i) ? 'start' : turlerS?.[i] !== undefined && turlerS?.[i] !== null ? turDavranisi(turlerS[i]).hiza : undefined)
  const keepOf = (i: number) => keep?.[i] ?? (turlerS?.[i] ? ['tarih', 'kod', 'evet_hayir'].includes(turAdi(turlerS[i])) : undefined)
  const turCls = (i: number) => (turlerS?.[i] ? turSinifi(turlerS[i]) : '')
  const monoOf = (i: number) => hizaOf(i) === 'end' || (!!turlerS?.[i] && turDavranisi(turlerS[i]).mono)
  // grup başlığı ve baskı özeti etiketi ilk sütuna yazılır ve uzundur: `keep` yalnız veri satırlarında (onlar kayar)
  const spans = groups && groups.some(Boolean) ? groupSpans(groups) : null
  // grup sınırı: her grubun (başlıksız dahil) ilk sütununda 1 px ayraç
  const grupBasi = new Set<number>()
  if (spans) spans.reduce((i, g) => (i > 0 && grupBasi.add(i), i + g.span), 0)
  const cls0 = (i: number, veri = false) =>
    [
      hizaOf(i) === 'end' ? 'dui-gtable__end' : hizaOf(i) === 'center' ? 'dui-gtable__orta' : uzun.has(i) ? 'dui-hiza-sol' : '',
      hizaOf(i) !== 'end' && veri && keepOf(i) ? 'dui-gtable__keep' : '',
      monoOf(i) ? 'dui-num' : '',
      turCls(i),
      grupBasi.has(i) ? 'dui-gtable__grupbas' : '',
    ]
      .filter(Boolean)
      .join(' ') || undefined
  const cls = (i: number, veri = false) => (sorted === i ? [cls0(i, veri), 'dui-gtable__sorted'].filter(Boolean).join(' ') : cls0(i, veri))
  const olculu = !!genislikler && genislikler.length === head.length && genislikler.every((w) => typeof w === 'number' && w > 0)
  const toplamW = olculu ? genislikler!.reduce<number>((a, w) => a + (w ?? 0), 0) : 0
  const grupCls = (r: GroupTableRow) =>
    [r.group === undefined ? '' : `dui-gtable__group dui-gtable__group--${r.group}`, r.only ? `dui-${r.only}only` : '', r.tone ? `dui-gtable__row--${r.tone}` : '']
      .filter(Boolean)
      .join(' ') || undefined
  const tablo = (
    <div ref={kapRef} className={['dui-gtable__wrap', sticky ? 'dui-gtable--ilk-sabit dui-gtable--sabit-bas' : '', ortala ? 'dui-gtable__wrap--ortala' : '', tasar ? 'dui-gtable__wrap--tasar' : ''].filter(Boolean).join(' ')}>
      {/* baskıda sütun çoksa yazı küçülür (print.css): tablo sayfa genişliğine sığar, sağdan kırpılmaz */}
      <table className={[olculu ? 'dui-gtable dui-gtable--olculu' : 'dui-gtable', head.length >= 24 ? 'dui-gtable--en-sik' : head.length >= 16 ? 'dui-gtable--cok-sik' : head.length >= 12 ? 'dui-gtable--sik' : ''].filter(Boolean).join(' ')} aria-label={label} width={olculu ? toplamW : undefined}>
        {olculu && (
          <colgroup>
            {genislikler!.map((w, i) => (
              <col key={i} width={w ?? undefined} />
            ))}
          </colgroup>
        )}
        <thead>
          {caption?.map((c, i) => (
            <tr key={`c${i}`} className="dui-gtable__caption">
              <th colSpan={head.length} scope="colgroup">
                {c}
              </th>
            </tr>
          ))}
          {spans && (
            <tr className="dui-gtable__groups">
              {spans.map((g, i) => (
                // Tur 88-P: başlıklı grubun SIRASI (1–3, döner) baskıda bant rengini seçer — grup adına bakılmaz
                <th key={`g${i}`} scope={g.label ? 'colgroup' : undefined} colSpan={g.span} className={g.label ? `dui-gtable__grouphead dui-gtable__grouphead--${(spans.slice(0, i).filter((x) => x.label).length % 3) + 1}` : undefined}>
                  {g.label ?? ''}
                </th>
              ))}
            </tr>
          )}
          <tr className={spans ? 'dui-gtable__headrow dui-gtable__headrow--grouped' : 'dui-gtable__headrow'}>
            {head.map((h, i) => {
              const ek = basEki?.(i)
              // başlık sayı sütununda da Mono DEĞİL (Mesaj 35 karar 2): yalnız hizalama sınıfı
              const hiza = hizaOf(i) === 'end' ? 'dui-gtable__end' : hizaOf(i) === 'center' ? 'dui-gtable__orta' : uzun.has(i) ? 'dui-hiza-sol' : ''
              const c = [hiza, sorted === i ? 'dui-gtable__sorted' : '', ek ? 'dui-th--ekli' : '', grupBasi.has(i) ? 'dui-gtable__grupbas' : '', basSinifi?.(i) ?? ''].filter(Boolean).join(' ')
              const tam = headTitle?.[i] ?? undefined
              return (
                <th key={`${h}-${i}`} scope="col" className={c || undefined} title={tam} aria-sort={sorted === i ? (sortDir === 'asc' ? 'ascending' : 'descending') : onSort && sortable?.[i] !== false ? 'none' : undefined}>
                  {ek && hizaOf(i) === 'end' && ek}
                  {onSort && sortable?.[i] !== false && h ? (
                    // Tur 67-A H4: ad + ok tek düğme (huni `ek` düğmenin DIŞINDA — tıklaması sıralamaya karışmaz)
                    <button type="button" className={sorted === i ? 'dui-table__sort dui-table__sort--on' : 'dui-table__sort'} onClick={() => onSort(i)} data-testid={`gtable-sirala-${i}`}>
                      {tam ? <span className="dui-gtable__headtext">{h}</span> : h}
                      {sorted === i && <span aria-hidden="true">{sortDir === 'asc' ? '↑' : '↓'}</span>}
                    </button>
                  ) : (
                    <>
                      {tam ? <span className="dui-gtable__headtext">{h}</span> : h}
                      {sorted === i && <span aria-hidden="true">{sortDir === 'asc' ? ' ↑' : ' ↓'}</span>}
                    </>
                  )}
                  {ek && hizaOf(i) !== 'end' && ek}
                </th>
              )
            })}
          </tr>
        </thead>
        {blocks.flatMap((b) => printChunks(b, printChunk)).map((p, i) => (
          <tbody key={p.key} className={i === 0 || !p.grup ? 'dui-gtable__block dui-gtable__block--flow' : 'dui-gtable__block'}>
            {p.repeat.map((r) => (
              <tr key={`${r.key}-tekrar`} className={`${grupCls(r) ?? ''} dui-gtable__repeat`} data-hucre-ozet="">
                {r.cells.map((c, i) => (
                  <td key={i} className={cls(i)}>
                    {c}
                    {i === 0 ? ' (devam)' : null}
                  </td>
                ))}
              </tr>
            ))}
            {p.rows.map((r) => (
              // U43: grup (ara toplam) satırı sütun seçimine girmez — veri iki kez toplanmasın (data-hucre-ozet)
              <tr key={r.key} className={grupCls(r)} data-hucre-ozet={r.group !== undefined || r.tone ? '' : undefined}>
                {r.tone === 'sep' ? (
                  <td colSpan={head.length}>{r.cells[0]}</td>
                ) : (
                  r.cells.map((c, i) => (
                    <td key={i} className={cls(i, r.group === undefined && r.only !== 'print')}>
                      {r.group === undefined && r.only !== 'print' ? hucreKesmesi(turlerS?.[i], c) : c}
                    </td>
                  ))
                )}
              </tr>
            ))}
          </tbody>
        ))}
        {foot && (
          <tfoot>
            <tr className="dui-gtable__total">
              {foot.cells.map((c, i) => (
                <td key={i} className={cls(i)}>
                  {c}
                </td>
              ))}
            </tr>
            {foot.note && (
              <tr className="dui-gtable__note">
                <td colSpan={head.length}>{foot.note}</td>
              </tr>
            )}
          </tfoot>
        )}
      </table>
    </div>
  )
  return (
    <YatayKaymaKabi kayan={kapRef} sabit={sticky ? '.dui-gtable__headrow th:first-child' : undefined} deps={[tasar, head.length, blocks.length, genislikler?.join(',')]}>
      {tablo}
    </YatayKaymaKabi>
  )
}
