import { useCallback, useState } from 'react'

/**
 * Tur 63-A: tablo sütun tercihleri (genişlik, sıra) — kişiye özel KOLAYLIK, yalnız bu tarayıcıda (localStorage).
 * Okunamazsa / bozuksa / depolama kapalıysa varsayılan (boş) döner; yazılamazsa yalnız oturum içinde kalır.
 * Anahtar tablonun kimliğidir (ör. katalog tablo adı ya da sayfa+sekme); anahtar değişince o tablonun tercihi okunur.
 */

const GENISLIK_ONEKI = 'dui-sutun-genislik:'
const SIRA_ONEKI = 'dui-sutun-sirasi:'

function oku(ad: string): unknown {
  try {
    return JSON.parse(window.localStorage.getItem(ad) ?? 'null')
  } catch {
    return null
  }
}

function yaz(ad: string, deger: unknown) {
  try {
    if (deger === null) window.localStorage.removeItem(ad)
    else window.localStorage.setItem(ad, JSON.stringify(deger))
  } catch {
    /* depolama kapalı / dolu: tercih oturum içinde kalır */
  }
}

/** Kayıtlı genişlikler: yalnız sonlu, pozitif sayılar (px) alınır. */
export function genislikOku(anahtar: string): Record<string, number> {
  const ham = oku(GENISLIK_ONEKI + anahtar)
  if (!ham || typeof ham !== 'object' || Array.isArray(ham)) return {}
  const g: Record<string, number> = {}
  for (const [k, v] of Object.entries(ham as Record<string, unknown>)) if (typeof v === 'number' && Number.isFinite(v) && v > 0) g[k] = Math.round(v)
  return g
}

/** Kayıtlı sütun sırası: metin dizisi değilse null (varsayılan sıra). */
export function siraOku(anahtar: string): string[] | null {
  const ham = oku(SIRA_ONEKI + anahtar)
  return Array.isArray(ham) && ham.every((x) => typeof x === 'string') ? (ham as string[]) : null
}

/**
 * Sütun genişliği tercihi: `onResize` DataTable'ın tutamağına verilir, `genislikler` sütun `width`ine yazılır
 * (`${px}px`). `sifirla` tablonun tüm genişliklerini varsayılana döndürür.
 */
export function useSutunGenislik(anahtar: string): {
  genislikler: Record<string, number>
  onResize: (key: string, px: number) => void
  sifirla: () => void
} {
  const [durum, setDurum] = useState(() => ({ anahtar, g: genislikOku(anahtar) }))
  // anahtar değişti (sekme / başka tablo): o tablonun kaydı okunur — önceki tablonun genişliği taşınmaz
  const cari = durum.anahtar === anahtar ? durum : { anahtar, g: genislikOku(anahtar) }
  if (cari !== durum) setDurum(cari)
  const onResize = useCallback(
    (key: string, px: number) => {
      setDurum((d) => {
        const onceki = d.anahtar === anahtar ? d.g : genislikOku(anahtar)
        if (onceki[key] === px) return d.anahtar === anahtar ? d : { anahtar, g: onceki }
        const g = { ...onceki, [key]: px }
        yaz(GENISLIK_ONEKI + anahtar, g)
        return { anahtar, g }
      })
    },
    [anahtar],
  )
  const sifirla = useCallback(() => {
    yaz(GENISLIK_ONEKI + anahtar, null)
    setDurum({ anahtar, g: {} })
  }, [anahtar])
  return { genislikler: cari.g, onResize, sifirla }
}

/**
 * Sütun sırası / seçimi tercihi (adreste yeri olmayan, sayfa içi tablolar için): `sira` null = varsayılan.
 * `setSira(null)` kaydı siler.
 */
export function useSutunSirasi(anahtar: string): { sira: string[] | null; setSira: (s: string[] | null) => void } {
  const [durum, setDurum] = useState(() => ({ anahtar, s: siraOku(anahtar) }))
  const cari = durum.anahtar === anahtar ? durum : { anahtar, s: siraOku(anahtar) }
  if (cari !== durum) setDurum(cari)
  const setSira = useCallback(
    (s: string[] | null) => {
      yaz(SIRA_ONEKI + anahtar, s)
      setDurum({ anahtar, s })
    },
    [anahtar],
  )
  return { sira: cari.s, setSira }
}

/**
 * Başlıktan sürükle-bırak: `kaynak` sütunu `hedef` sütununun önüne (`sonra` ise arkasına) taşır. `sabitIlk` ise ilk
 * sütun yerinden oynamaz ve önüne bir şey konmaz. Değişiklik yoksa null.
 */
export function siraTasi(sira: readonly string[], kaynak: string, hedef: string, sonra: boolean, sabitIlk: boolean): string[] | null {
  if (kaynak === hedef) return null
  const i = sira.indexOf(kaynak)
  if (i < 0 || !sira.includes(hedef) || (sabitIlk && i === 0)) return null
  const n = sira.filter((x) => x !== kaynak)
  let j = n.indexOf(hedef) + (sonra ? 1 : 0)
  if (sabitIlk && j < 1) j = 1
  n.splice(j, 0, kaynak)
  return n.every((x, k) => x === sira[k]) ? null : n
}
