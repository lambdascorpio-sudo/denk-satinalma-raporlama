import { useCallback, useEffect, useRef, type RefObject } from 'react'

/**
 * Tur 63-A (karar: takvim ekranın solundan dışarı açılıyordu) — ortak katmandaki TÜM açılır öğeler (tarih aralığı,
 * açılır menüler, "⋯", süzgeç/sütun panelleri, aranabilir seçim, (i) balonları) ekranın İÇİNDE kalır: sığmazsa yön
 * değiştirir (alta sığmıyor, tetiğin üstünde yer varsa yukarı açılır) ya da kaydırılır; ekrandan büyükse ekran boyuna
 * sınırlanır (içi kayar). Pay 8 px. Tek yardımcı: saf hesap `ekrandaKonum` + bağlama kancası `useEkrandaTut`.
 */

export interface Kutu {
  left: number
  top: number
  width: number
  height: number
}

export interface EkrandaKonum {
  /** panelin kayması (px) */
  dx: number
  dy: number
  /** ekrandan genişse en çok genişlik / yükseklik (px) */
  maxW?: number
  maxH?: number
  /** tetiğin üstüne çevrildi */
  yukari: boolean
}

export const EKRAN_PAYI = 8

/** Saf hesap: panelin doğal kutusu (+ tetik) → ekranın içinde kalması için kayma ve sınırlar. */
export function ekrandaKonum(panel: Kutu, tetik: Kutu | null, ekran: { w: number; h: number }, pay = EKRAN_PAYI): EkrandaKonum {
  const enW = Math.max(0, ekran.w - 2 * pay)
  const enH = Math.max(0, ekran.h - 2 * pay)
  const W = Math.min(panel.width, enW)
  const H = Math.min(panel.height, enH)
  let left = panel.left
  if (left + W > ekran.w - pay) left = ekran.w - pay - W
  if (left < pay) left = pay
  let top = panel.top
  let yukari = false
  if (top + H > ekran.h - pay) {
    // alta sığmıyor: panel tetiğin altında açılmışsa ve üstte yer varsa yukarı çevrilir (aynı aralıkla)
    const aralik = tetik ? Math.max(4, panel.top - (tetik.top + tetik.height)) : 0
    if (tetik && panel.top >= tetik.top + tetik.height - 1 && tetik.top - aralik - H >= pay) {
      top = tetik.top - aralik - H
      yukari = true
    } else top = ekran.h - pay - H
  }
  if (top < pay) top = pay
  return {
    dx: Math.round(left - panel.left),
    dy: Math.round(top - panel.top),
    ...(panel.width > enW ? { maxW: enW } : {}),
    ...(panel.height > enH ? { maxH: enH } : {}),
    yukari,
  }
}

const kutu = (r: DOMRect): Kutu => ({ left: r.left, top: r.top, width: r.width, height: r.height })

/** Öğeye uygular: önce doğal yerine döner (ölçüm), sonra kayma (`translate`) ve gerekirse sınırlar yazılır. */
export function ekrandaTutUygula(el: HTMLElement, tetik: Element | null): EkrandaKonum | null {
  el.style.translate = ''
  el.style.maxWidth = ''
  el.style.maxHeight = ''
  el.style.overflowY = ''
  const r = el.getBoundingClientRect()
  if (!r.width && !r.height) return null
  const ekran = { w: document.documentElement.clientWidth || window.innerWidth, h: window.innerHeight }
  const k = ekrandaKonum(kutu(r), tetik ? kutu(tetik.getBoundingClientRect()) : null, ekran)
  if (k.maxW !== undefined) el.style.maxWidth = `${k.maxW}px`
  if (k.maxH !== undefined) {
    el.style.maxHeight = `${k.maxH}px`
    el.style.overflowY = 'auto'
  }
  if (k.dx || k.dy) el.style.translate = `${k.dx}px ${k.dy}px`
  return k
}

/** Panelin kendi ref nesnesine öğeyi yazar (birleşik ref). */
function refeYaz<T>(r: RefObject<T> | undefined, el: T | null): void {
  if (r) (r as { current: T | null }).current = el
}

/**
 * Açılır panelin ref'ine bağlanır: panel çizilince, boyutu değişince ve pencere değişince ekranın içine alınır.
 * `tetik`: panelin açıldığı öğe (yukarı çevirme için); verilmezse panelin ebeveyni.
 */
export function useEkrandaTut<T extends HTMLElement>(tetik?: () => Element | null, hedefRef?: RefObject<T>): (el: T | null) => void {
  const temizle = useRef<(() => void) | null>(null)
  const tetikRef = useRef(tetik)
  useEffect(() => {
    tetikRef.current = tetik
  })
  return useCallback((el: T | null) => {
    // panelin kendi ref'i (odak, dışarı tıklama) de beslenir
    refeYaz(hedefRef, el)
    temizle.current?.()
    temizle.current = null
    if (!el || typeof window === 'undefined') return
    const uygula = () => {
      if (el.isConnected) ekrandaTutUygula(el, tetikRef.current?.() ?? el.parentElement)
    }
    uygula()
    const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(uygula) : null
    ro?.observe(el)
    window.addEventListener('resize', uygula)
    temizle.current = () => {
      ro?.disconnect()
      window.removeEventListener('resize', uygula)
    }
  }, [hedefRef])
}
