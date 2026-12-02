import { useLayoutEffect, useRef, type ReactNode, type RefObject } from 'react'

/**
 * Tur 85 — yatay kayan tablo kabının ortak "devamı var" parçası (iş alanı bilmez; GroupTable, MiniTable, DataTable):
 *  - Yalnız gerçekten kayma varken, kayma konumuna göre sol/sağ kenar gölgesi (dokunmatik dahil her yerde).
 *  - Fare kullanan ekranda kabın altında yapışık yatay çubuk (Tur 57 `dui-table__yatay` deseni; CSS `hover: hover` ile açar).
 *  - Baskıda hiçbiri yok (`dui-noprint`; ayrıca kurallar `@media screen` içinde).
 * Durum DOM özniteliğine yazılır (`data-kayma-var/-sol/-sag`): kaydırmada tablo yeniden çizilmez.
 */
export interface YatayKaymaSecenek {
  /** kayarken yerinde kalan hücreler: sol gölge sonuncunun sağ kenarından başlar */
  sabit?: string
  /** yapışık ikiz çubuk (verilmezse çağıranın kendi çubuğu vardır) */
  cubuk?: RefObject<HTMLElement | null>
  /** içerik genişliğini değiştiren değerler: değişince yeniden ölçülür */
  deps?: readonly unknown[]
}

function isaretle(el: HTMLElement, ad: string, var_: boolean) {
  if (var_) el.setAttribute(ad, '')
  else el.removeAttribute(ad)
}

/** `kayan` (null = bu kipte yatay kayan kap yok) kabını izler, durumu `kok` üzerine yazar. */
export function useYatayKayma(kayan: RefObject<HTMLElement | null> | null, kok: RefObject<HTMLElement | null>, { sabit, cubuk, deps = [] }: YatayKaymaSecenek = {}): void {
  useLayoutEffect(() => {
    const k = kayan?.current
    const r = kok.current
    if (!k || !r) return
    const bar = cubuk?.current ?? null
    const durum = () => {
      const genis = k.scrollWidth
      const gorunen = k.clientWidth
      const x = k.scrollLeft
      const tasiyor = genis > gorunen + 1
      isaretle(r, 'data-kayma-var', tasiyor)
      isaretle(r, 'data-kayma-sol', tasiyor && x > 1)
      isaretle(r, 'data-kayma-sag', tasiyor && x + gorunen < genis - 1)
      if (!bar) return
      const ic = bar.firstElementChild as HTMLElement | null
      if (ic) ic.style.width = `${genis}px`
      if (tasiyor && bar.scrollLeft !== x) bar.scrollLeft = x
    }
    const olc = () => {
      durum()
      if (!sabit) return
      const hucreler = r.querySelectorAll<HTMLElement>(sabit)
      const son = hucreler[hucreler.length - 1]
      r.style.setProperty('--dui-kayma-sol', son ? `${Math.max(0, Math.round(son.getBoundingClientRect().right - r.getBoundingClientRect().left))}px` : '0px')
    }
    const cubuktan = () => {
      if (bar && k.scrollLeft !== bar.scrollLeft) k.scrollLeft = bar.scrollLeft
    }
    olc()
    k.addEventListener('scroll', durum, { passive: true })
    bar?.addEventListener('scroll', cubuktan, { passive: true })
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(olc)
    ro?.observe(k)
    if (k.firstElementChild) ro?.observe(k.firstElementChild)
    return () => {
      k.removeEventListener('scroll', durum)
      bar?.removeEventListener('scroll', cubuktan)
      ro?.disconnect()
      for (const ad of ['data-kayma-var', 'data-kayma-sol', 'data-kayma-sag']) r.removeAttribute(ad)
      r.style.removeProperty('--dui-kayma-sol')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kayan, kok, cubuk, sabit, ...deps])
}

/** Kenar gölgeleri: `position: relative` kabın doğrudan çocuğu olarak çizilir. */
export function KaymaGolgeleri() {
  return (
    <>
      <span className="dui-kayma__golge dui-kayma__golge--sol dui-noprint" aria-hidden="true" />
      <span className="dui-kayma__golge dui-kayma__golge--sag dui-noprint" aria-hidden="true" />
    </>
  )
}

/** Kendi çubuğu olmayan tablo kabını sarar: `kayan` ilk çocuktur (çubuk gizleme kuralı buna bakar). */
export function YatayKaymaKabi({ kayan, sabit, deps, children }: { kayan: RefObject<HTMLElement | null>; sabit?: string; deps?: readonly unknown[]; children: ReactNode }) {
  const kok = useRef<HTMLDivElement>(null)
  const cubuk = useRef<HTMLDivElement>(null)
  useYatayKayma(kayan, kok, { sabit, cubuk, deps })
  return (
    <div ref={kok} className="dui-kayma">
      {children}
      <div ref={cubuk} className="dui-table__yatay dui-noprint" aria-hidden="true" tabIndex={-1}>
        <div />
      </div>
      <KaymaGolgeleri />
    </div>
  )
}
