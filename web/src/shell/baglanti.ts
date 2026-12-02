import { useSyncExternalStore } from 'react'

/**
 * Bağlantı durumu (PWA, Tur 4 M3). Kaynak: tarayıcının çevrim durumu (online/offline) ve servis
 * çalışanının bildirimleri (web/public/sw.js `denk-baglanti`).
 * KURAL (KAPI S1): şerit, son kopyadan gelen HER veri adresi ağdan yeniden alınana kadar kalır; başka bir
 * adresin ağdan gelmesi şeridi kaldırmaz. "Tekrar dene" tüm sorguları yeniden ister ve listeyi sıfırlar
 * (ağ hâlâ yoksa servis çalışanı aynı adresleri yeniden bildirir).
 * Durum modül düzeyinde tutulur: kabuk ↔ toplantı modu geçişinde kaybolmaz.
 */
export interface SwMesaji {
  tur: 'denk-baglanti'
  durum: 'cevrimdisi' | 'cevrimici'
  anahtar?: string | null
  alindi?: number | null
  gecerliSon?: number | null
}

export interface BaglantiDurumu {
  /** tarayıcı çevrimiçi mi */
  cevrimici: boolean
  /** son kopyadan gösterilen veri adresleri → alınma zamanı (null = bilinmiyor) */
  eski: Readonly<Record<string, number | null>>
  /** sunucuya ulaşılamadı bildirimi geldi mi (kopyası olmayan istek dahil) */
  sunucuYok: boolean
  /** çevrimdışı erişimin geçerli olduğu son an */
  gecerliSon: number | null
}

export type Baglanti =
  | { durum: 'cevrimici' }
  | { durum: 'cevrimdisi' | 'ag-yok'; sonVeri: number | null; gecerliSon: number | null }

export const BASLANGIC: BaglantiDurumu = { cevrimici: true, eski: {}, sunucuYok: false, gecerliSon: null }

export function swMesajiMi(d: unknown): d is SwMesaji {
  if (!d || typeof d !== 'object') return false
  const o = d as Record<string, unknown>
  return o.tur === 'denk-baglanti' && (o.durum === 'cevrimdisi' || o.durum === 'cevrimici')
}

/** Saf geçiş: SW mesajı durumu nasıl değiştirir. */
export function mesajIsle(s: BaglantiDurumu, m: SwMesaji): BaglantiDurumu {
  const anahtar = m.anahtar ?? null
  if (m.durum === 'cevrimici') {
    if (anahtar === null) return { ...s, sunucuYok: false }
    const eski = { ...s.eski }
    delete eski[anahtar]
    return { ...s, eski, sunucuYok: Object.keys(eski).length > 0 ? s.sunucuYok : false }
  }
  const eski = anahtar !== null ? { ...s.eski, [anahtar]: m.alindi ?? s.eski[anahtar] ?? null } : s.eski
  return { ...s, eski, sunucuYok: true, gecerliSon: m.gecerliSon ?? s.gecerliSon }
}

/** Ekrana yansıyan durum: en ESKİ son-kopya zamanı yazılır. */
export function gorunum(s: BaglantiDurumu): Baglanti {
  const kopuk = !s.cevrimici || s.sunucuYok || Object.keys(s.eski).length > 0
  if (!kopuk) return { durum: 'cevrimici' }
  const zamanlar = Object.values(s.eski).filter((v): v is number => typeof v === 'number')
  return {
    durum: s.cevrimici ? 'ag-yok' : 'cevrimdisi',
    sonVeri: zamanlar.length ? Math.min(...zamanlar) : null,
    gecerliSon: s.gecerliSon,
  }
}

// ── modül düzeyi depo ────────────────────────────────────────────────────────
let durum: BaglantiDurumu = BASLANGIC
let anlik: Baglanti = gorunum(durum)
const dinleyiciler = new Set<() => void>()
const baglanan = new WeakSet<object>()

function degis(s: BaglantiDurumu) {
  durum = s
  anlik = gorunum(s)
  dinleyiciler.forEach((f) => f())
}

function kaynaklaraBaglan() {
  if (typeof window !== 'undefined' && !baglanan.has(window)) {
    baglanan.add(window)
    window.addEventListener('offline', () => degis({ ...durum, cevrimici: false }))
    window.addEventListener('online', () => degis({ ...durum, cevrimici: true }))
    if (typeof navigator !== 'undefined' && navigator.onLine === false) degis({ ...durum, cevrimici: false })
  }
  const sw = typeof navigator !== 'undefined' ? navigator.serviceWorker : undefined
  if (sw && !baglanan.has(sw)) {
    baglanan.add(sw)
    sw.addEventListener('message', (e: Event) => {
      const d = (e as MessageEvent).data
      if (swMesajiMi(d)) degis(mesajIsle(durum, d))
    })
  }
}

/** "Tekrar dene": liste sıfırlanır; çağıran sorguları yeniden ister. */
export function baglantiSifirla() {
  degis({ ...BASLANGIC, cevrimici: typeof navigator === 'undefined' || navigator.onLine !== false })
}

export function useBaglanti(): Baglanti {
  return useSyncExternalStore(
    (cb) => {
      kaynaklaraBaglan()
      dinleyiciler.add(cb)
      return () => dinleyiciler.delete(cb)
    },
    () => anlik,
    () => anlik,
  )
}

/** Servis çalışanına mesaj (kayıtlı değilse sessizce hiçbir şey yapmaz). */
export function swMesaj(mesaj: Record<string, unknown>) {
  const sw = typeof navigator !== 'undefined' ? navigator.serviceWorker : undefined
  if (!sw) return
  if (sw.controller) sw.controller.postMessage(mesaj)
  else
    void sw.ready
      .then((r) => r.active?.postMessage(mesaj))
      .catch(() => undefined)
}

const IKI = (n: number) => String(n).padStart(2, '0')
export function zamanYaz(ms: number): string {
  const d = new Date(ms)
  return `${IKI(d.getDate())}.${IKI(d.getMonth() + 1)} ${IKI(d.getHours())}:${IKI(d.getMinutes())}`
}
