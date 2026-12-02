import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'

/** Çubukta tek çip: `pinned` çip (ör. kaldırılamaz yetki çipi) her zaman görünür, "+N"e girmez. */
export interface FilterBarChip {
  key: string
  node: ReactNode
  pinned?: boolean
}

/**
 * Saf hesap (Tur 6 H6): tek satıra sığmayan çipler. Sabitler (pinned çipler, kuyruk) önce yer alır; kalan yere
 * kaldırılabilir çipler SIRAYLA girer, sığmayanlar sondan "+N"e toplanır ("+N" gerekirse onun genişliği de ayrılır).
 * `avail` ölçülemiyorsa (≤0, ör. jsdom) hiçbir çip gizlenmez. Dönen küme: gizlenecek çiplerin sıra numaraları.
 */
export function gizlenecekCipler(o: {
  widths: number[]
  pinned: boolean[]
  avail: number
  gap: number
  moreW: number
  tailW: number
}): Set<number> {
  const { widths, pinned, avail, gap, moreW, tailW } = o
  const kaldirilabilir = widths.map((_, i) => i).filter((i) => !pinned[i])
  if (avail <= 0 || kaldirilabilir.length === 0) return new Set()
  const sabitler = widths.filter((_, i) => pinned[i])
  const toplam = (k: number) => {
    const parcalar = [
      ...sabitler,
      ...kaldirilabilir.slice(0, k).map((i) => widths[i] ?? 0),
      ...(k < kaldirilabilir.length ? [moreW] : []),
      ...(tailW > 0 ? [tailW] : []),
    ]
    return parcalar.reduce<number>((a, b) => a + b, 0) + gap * Math.max(0, parcalar.length - 1)
  }
  let k = kaldirilabilir.length
  while (k > 0 && toplam(k) > avail) k--
  return new Set(kaldirilabilir.slice(k))
}

/** Daralan çipin altına inilmeyen genişlik: etiket, en az birkaç harf değer, sayı ve kaldır düğmesi. */
export const CIP_EN_DAR = 120

/**
 * Saf hesap (Tur 77): `gizlenecekCipler` + tek güvence. Hiçbir kaldırılabilir çip tam boyuyla sığmıyorsa (telefonda uzun
 * değerli tek çip) ilki "+N"e girmez, kalan yere daralır; değeri "…" ile kısalır. Süzülmüş liste süzgeçsiz gibi görünmez.
 */
export function cipYerlesimi(o: Parameters<typeof gizlenecekCipler>[0]): { gizli: Set<number>; daralan: { i: number; px: number } | null } {
  const gizli = gizlenecekCipler(o)
  const { widths, pinned, avail, gap, moreW, tailW } = o
  const ilk = widths.findIndex((_, i) => !pinned[i])
  if (ilk < 0 || !gizli.has(ilk)) return { gizli, daralan: null }
  const oburleri = new Set(gizli)
  oburleri.delete(ilk)
  const parcalar = [...widths.filter((_, i) => pinned[i]), ...(oburleri.size > 0 ? [moreW] : []), ...(tailW > 0 ? [tailW] : [])]
  const kalan = avail - parcalar.reduce<number>((a, b) => a + b, 0) - gap * parcalar.length
  // kilitli çip ve kuyruktan sonra okunur çip sığmıyorsa eski davranış: hepsi "+N"de
  if (kalan < CIP_EN_DAR) return { gizli, daralan: null }
  return { gizli: oburleri, daralan: { i: ilk, px: Math.min(widths[ilk] ?? 0, kalan) } }
}

/**
 * Saf hesap (Tur 6 H7): düşük öncelikli not (ör. sonuç sayısı) yalnız TÜM çipler + kuyrukla birlikte sığıyorsa
 * görünür — yer daralınca önce not gizlenir, çipler "+N"e ancak ondan sonra girer. Ölçülemiyorsa (jsdom) görünür.
 */
export function notSigar(o: { widths: number[]; avail: number; gap: number; tailW: number; noteW: number }): boolean {
  const { widths, avail, gap, tailW, noteW } = o
  if (avail <= 0) return true
  const parcalar = [...widths, ...(tailW > 0 ? [tailW] : []), noteW]
  return parcalar.reduce<number>((a, b) => a + b, 0) + gap * (parcalar.length - 1) <= avail
}

/**
 * Global filtre çubuğu (tasarım: FilterBar; Tur 6 K2 + H6). Her durumda TEK SATIR, sabit yükseklik:
 * [giriş (`lead`)] [çipler…] [+N] [kuyruk (`tail`: ör. Temizle)] …… [not (`note`)] [eylemler (`end`)].
 * Sığmayan kaldırılabilir çipler tek "+N" çipinde toplanır (`onMore`); genişlik ya da görünen çipin metni değişince
 * yeniden hesaplanır (ResizeObserver + çizim sonrası genişlik denetimi, çizimden önce: titreme yok). Kaydırma yok.
 * `note`: sağa yaslı küçük mono metin (tam metin `noteTitle` ipucunda); yer darsa ÖNCE o gizlenir (`notSigar`).
 * Telefon (≤767): yalnız giriş görünür; çipler ve eylemler CSS ile gizlenir (girişin panelinde yaşarlar).
 * İş alanı bilmez: içerik çağırandan gelir.
 */
export function FilterBar({
  label = 'Genel filtre',
  lead,
  chips = [],
  tail,
  note,
  noteTitle,
  end,
  onMore,
  moreLabel = (n) => `${n} daha`,
}: {
  label?: string
  lead?: ReactNode
  chips?: FilterBarChip[]
  /** çiplerden sonra, hep görünür (ör. "Temizle", kapsam metni) */
  tail?: ReactNode
  /** düşük öncelikli, sağa yaslı kısa metin (ör. sonuç sayısı); sığmazsa çiplerden önce gizlenir */
  note?: string
  noteTitle?: string
  end?: ReactNode
  /** "+N" tıklanınca (ör. süzgeç panelini aç) */
  onMore?: () => void
  moreLabel?: (n: number) => string
}) {
  const kap = useRef<HTMLDivElement>(null)
  const olculen = useRef<{ avail: number; widths: Map<string, number> }>({ avail: -1, widths: new Map() })
  const imza = chips.map((c) => `${c.key}${c.pinned ? '!' : ''}`).join('')
  // `surum`: genişlik ya da görünen çip metni değişince artar; yerleşim hangi imza+sürümle hesaplandıysa o geçerli
  const [surum, setSurum] = useState(0)
  const [yerlesim, setYerlesim] = useState<{ imza: string; surum: number; gizli: Set<string>; notGizli: boolean; daralan: { key: string; px: number } | null } | null>(null)
  const olcum = yerlesim === null || yerlesim.imza !== imza || yerlesim.surum !== surum
  const gizli = olcum ? new Set<string>() : yerlesim.gizli
  const notGizli = !olcum && yerlesim.notGizli
  const daralan = olcum ? null : yerlesim.daralan

  // Çizimden önce ölç (titreme yok): ölçüm evresinde tüm çipler görünür; sonra sığmayanlar "+N"e
  useLayoutEffect(() => {
    const el = kap.current
    if (!el) return
    const slotlar = [...el.querySelectorAll<HTMLElement>(':scope > [data-fbar-slot]')]
    const w = (e: Element | null) => (e ? e.getBoundingClientRect().width : 0)
    if (olcum) {
      const avail = el.clientWidth
      const widths = new Map<string, number>()
      for (const sl of slotlar) widths.set(sl.dataset.fbarSlot ?? '', w(sl))
      olculen.current = { avail, widths }
      const cipW = chips.map((c) => widths.get(c.key) ?? 0)
      const gap = parseFloat(getComputedStyle(el).columnGap) || 0
      const tailW = w(el.querySelector(':scope > .dui-fbar__tail'))
      const notEl = el.querySelector(':scope > .dui-fbar__note')
      // önce not: tüm çiplerle birlikte sığmıyorsa o gizlenir; çiplerin "+N" hesabı notsuz yapılır
      const notGizli = notEl !== null && !notSigar({ widths: cipW, avail, gap, tailW, noteW: w(notEl) })
      const y = cipYerlesimi({
        widths: cipW,
        pinned: chips.map((c) => c.pinned === true),
        avail,
        gap,
        moreW: w(el.querySelector(':scope > .dui-fbar__more')),
        tailW,
      })
      setYerlesim({
        imza,
        surum,
        gizli: new Set(chips.filter((_, i) => y.gizli.has(i)).map((c) => c.key)),
        notGizli,
        daralan: y.daralan ? { key: chips[y.daralan.i]?.key ?? '', px: y.daralan.px } : null,
      })
      return
    }
    // yerleştirilmiş hâl: görünen çipin genişliği değiştiyse (ör. etiket sunucudan geldi) yeniden ölçülür.
    // Daralan çipte beklenen genişlik tavandır: etiketi gizli olduğundan tavanın altında kalabilir, o fark ölçüm açmaz
    // (açsaydı her çizimde yeniden ölçülürdü).
    const degisti = slotlar.some((sl) => {
      const ad = sl.dataset.fbarSlot ?? ''
      if (daralan?.key === ad) return sl.offsetParent !== null && w(sl) - daralan.px > 0.5
      const onceki = olculen.current.widths.get(ad)
      return sl.offsetParent !== null && onceki !== undefined && Math.abs(onceki - w(sl)) > 0.5
    })
    if (degisti) setSurum((n) => n + 1)
  }, [chips, daralan, imza, olcum, surum])

  // Genişlik değişince yeniden ölç
  useLayoutEffect(() => {
    const el = kap.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(() => {
      if (Math.abs(el.clientWidth - olculen.current.avail) > 0.5) setSurum((n) => n + 1)
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const kaldirilabilir = chips.filter((c) => !c.pinned).length
  const gizliSayi = olcum ? kaldirilabilir : chips.filter((c) => gizli.has(c.key)).length

  return (
    <div className="dui-fbar" role="group" aria-label={label}>
      {lead && <span className="dui-fbar__lead">{lead}</span>}
      <div ref={kap} className="dui-fbar__items">
        {chips.map((c) => (
          <span
            key={c.key}
            data-fbar-slot={c.key}
            className={!olcum && gizli.has(c.key) ? 'dui-fbar__slot dui-fbar__slot--gizli' : daralan?.key === c.key ? 'dui-fbar__slot dui-fbar__slot--dar' : 'dui-fbar__slot'}
            style={daralan?.key === c.key ? { maxWidth: daralan.px } : undefined}
          >
            {c.node}
          </span>
        ))}
        {gizliSayi > 0 && (
          <button
            type="button"
            className="dui-chip dui-fbar__more"
            data-facet-trigger=""
            aria-label={moreLabel(gizliSayi)}
            aria-hidden={olcum ? true : undefined}
            tabIndex={olcum ? -1 : undefined}
            onClick={onMore}
          >
            +{gizliSayi}
          </button>
        )}
        {tail && <span className="dui-fbar__tail">{tail}</span>}
        {note && (
          <span className={notGizli ? 'dui-fbar__note dui-fbar__note--gizli' : 'dui-fbar__note'} title={noteTitle ?? note} role="status">
            {note}
          </span>
        )}
      </div>
      {end && <span className="dui-fbar__end">{end}</span>}
    </div>
  )
}
