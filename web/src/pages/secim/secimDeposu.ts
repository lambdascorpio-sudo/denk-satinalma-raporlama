/**
 * Sayfa seçimleri (mesaj12 R1/R5): seçim sayfa İÇİNDE süzgeç/sekme/sayfalama değişiminde YAŞAR; sayfadan çıkınca
 * temizlenir ve SESSİZ DEĞİL — bildirim + "Seçimi geri yükle". Siparişler başlık ↔ kalem görünümü değişince çağıran
 * `secimTemizle` ile temizler ve söyler (PUAN 3; dönüştürme yok).
 *
 * Depo modül düzeyinde (useSyncExternalStore): sayfa bileşeni yeniden kurulsa (StrictMode) seçim kaybolmaz; çıkış,
 * sökülmeden sonra aynı sayfa yeniden bağlanmadıysa anlaşılır (bir tık sonra denetlenir).
 */
import { useCallback, useEffect, useMemo, useRef, useSyncExternalStore } from 'react'
import { useLocation } from 'react-router'
import type { SecimTur } from './veri'

export type SecimSayfasi = 'urunler' | 'tedarikciler' | 'siparisler' | 'siparis-kalem' | 'teklifler'

export interface SecimBildirimi {
  sayfa: SecimSayfasi
  tur: SecimTur
  /** sayfa adı (ör. "Ürünler") */
  sayfaAdi: string
  /** geri dönülecek adres (arama parametreleriyle) */
  yol: string
  ids: string[]
}

const BOS: readonly string[] = Object.freeze([])
const secimler = new Map<SecimSayfasi, readonly string[]>()
const bagli = new Map<SecimSayfasi, number>()
const bekleyen = new Map<SecimSayfasi, readonly string[]>()
let bildirim: SecimBildirimi | null = null
const dinleyiciler = new Set<() => void>()

function yay() {
  for (const d of dinleyiciler) d()
}
function abone(d: () => void) {
  dinleyiciler.add(d)
  return () => {
    dinleyiciler.delete(d)
  }
}

export function secimAyarla(sayfa: SecimSayfasi, ids: readonly string[]) {
  const onceki = secimler.get(sayfa) ?? BOS
  if (onceki.length === ids.length && onceki.every((x, i) => x === ids[i])) return
  if (ids.length === 0) secimler.delete(sayfa)
  else secimler.set(sayfa, Object.freeze([...ids]))
  yay()
}

export function secimTemizle(sayfa: SecimSayfasi): number {
  const n = (secimler.get(sayfa) ?? BOS).length
  if (n > 0) secimAyarla(sayfa, [])
  return n
}

export function secimSayisi(sayfa: SecimSayfasi): number {
  return (secimler.get(sayfa) ?? BOS).length
}

export function bildirimKapat() {
  if (bildirim === null) return
  bildirim = null
  yay()
}

/**
 * Seçimin kendi akışında sayfadan ayrılma (ör. Toplu analiz): seçim bildirimsiz KORUNUR, sayfaya dönünce yerinde.
 * ("Kapsamı kaldır" kaynağa döner; seçim orada yaşar.)
 */
export function secimiKoru(sayfa: SecimSayfasi) {
  const ids = secimler.get(sayfa) ?? BOS
  if (ids.length > 0) bekleyen.set(sayfa, ids)
}

/** Bildirimden geri yükleme: seçim bekletilir, sayfa bağlanınca alır. Çağıran sonra `yol`a gider. */
export function seciminiGeriYukle(b: SecimBildirimi) {
  bekleyen.set(b.sayfa, b.ids)
  secimler.set(b.sayfa, Object.freeze([...b.ids]))
  bildirim = null
  yay()
}

export function useSecimBildirimi(): SecimBildirimi | null {
  return useSyncExternalStore(abone, () => bildirim)
}

/** Test yardımcı: depo sıfırlanır. */
export function _secimDeposunuSifirla() {
  secimler.clear()
  bagli.clear()
  bekleyen.clear()
  bildirim = null
  yay()
}

/**
 * Sayfa seçimi. `gorunenler` = tabloda şu an görünen satır anahtarları; tablo yalnız görünenleri değiştirir,
 * görünmeyen seçili kayıtlar korunur ve sayılır (`gizli`).
 */
export function useSecim(sayfa: SecimSayfasi, o: { tur: SecimTur; sayfaAdi: string; gorunenler: readonly string[] }) {
  const ids = useSyncExternalStore(abone, () => secimler.get(sayfa) ?? BOS)
  const { tur, sayfaAdi } = o
  const loc = useLocation()
  const yolRef = useRef('')
  useEffect(() => {
    yolRef.current = `${loc.pathname}${loc.search}`
  }, [loc.pathname, loc.search])
  useEffect(() => {
    bagli.set(sayfa, (bagli.get(sayfa) ?? 0) + 1)
    bekleyen.delete(sayfa)
    if (bildirim?.sayfa === sayfa) {
      bildirim = null
      yay()
    }
    const yolu = yolRef
    return () => {
      const yol = yolu.current
      bagli.set(sayfa, (bagli.get(sayfa) ?? 1) - 1)
      const kalan = secimler.get(sayfa) ?? BOS
      if (kalan.length === 0) return
      // StrictMode/yeniden kurulum: bir tık sonra hâlâ bağlı değilse sayfadan çıkıldı
      setTimeout(() => {
        if ((bagli.get(sayfa) ?? 0) > 0 || bekleyen.has(sayfa)) return
        const son = secimler.get(sayfa) ?? BOS
        if (son.length === 0) return
        secimler.delete(sayfa)
        bildirim = { sayfa, tur, sayfaAdi, yol: yolKisalt(yol), ids: [...son] }
        yay()
      }, 0)
    }
  }, [sayfa, tur, sayfaAdi])

  const gorunenKume = useMemo(() => new Set(o.gorunenler), [o.gorunenler])
  const secili = useMemo(() => new Set(ids), [ids])
  const gizli = useMemo(() => ids.filter((k) => !gorunenKume.has(k)).length, [ids, gorunenKume])

  /** DataTable'dan gelen küme yalnız GÖRÜNEN satırları temsil eder; görünmeyen seçililer korunur. */
  const tablodan = useCallback(
    (next: Set<string>) => {
      const cur = secimler.get(sayfa) ?? BOS
      const kalan = cur.filter((k) => !gorunenKume.has(k) || next.has(k))
      secimAyarla(sayfa, [...kalan, ...[...next].filter((k) => !cur.includes(k))])
    },
    [sayfa, gorunenKume],
  )
  const temizle = useCallback(() => secimAyarla(sayfa, []), [sayfa])
  const ayarla = useCallback((xs: readonly string[]) => secimAyarla(sayfa, xs), [sayfa])
  return { ids, secili, gizli, tablodan, temizle, ayarla }
}

/** Bildirimdeki adres: çekmece parametresi taşınmaz (seçim sayfaya döner, çekmece değil). */
function yolKisalt(yol: string): string {
  const i = yol.indexOf('?')
  if (i < 0) return yol
  const sp = new URLSearchParams(yol.slice(i + 1))
  sp.delete('cekmece')
  const q = sp.toString()
  return q ? `${yol.slice(0, i)}?${q}` : yol.slice(0, i)
}
