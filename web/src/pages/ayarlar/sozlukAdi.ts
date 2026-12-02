/**
 * Kod sözlüğü (Tur 5 F) — okuma yardımcıları. Sunucu: GET /api/settings/sozluk (herkes; izleyiciye yalnız KENDİ
 * kapsamında geçen kodların adı döner). Kod kaybolmaz: ad varsa "Ad · KOD", yoksa ham kod — ad uydurulmaz.
 */
import { useCallback, useMemo } from 'react'
import { useApiGet } from '../../api/query'
import { obj } from '../yonetim/istek'

export type SozlukHaritasi = Record<string, Record<string, string>>

export function parseSozlukEtiketleri(raw: unknown): SozlukHaritasi {
  const out: SozlukHaritasi = {}
  const labels = obj(obj(raw)?.labels)
  if (!labels) return out
  for (const [alan, kodlar] of Object.entries(labels)) {
    const k = obj(kodlar)
    if (!k) continue
    const m: Record<string, string> = {}
    for (const [kod, ad] of Object.entries(k)) if (typeof ad === 'string' && ad) m[kod] = ad
    out[alan] = m
  }
  return out
}

/** "Yurtiçi · PO001" — ad yoksa ya da koda eşitse yalnız kod; kod yoksa null. */
export function kodMetni(ad: string | null | undefined, kod: string | null | undefined): string | null {
  if (kod === null || kod === undefined || kod === '') return null
  return ad && ad !== kod ? `${ad} · ${kod}` : kod
}

/**
 * Tur 38 TEK GÖSTERİM KURALI — dar yer (tablo hücresi, çip, eksen, kimlik dizisi): ad tanımlıysa yalnız AD, değilse kod.
 * Kod kaybolmaz: hücrede ipucuna (title) yazılır. Geniş yer (çekmece künyesi) `kodMetni` ile "Ad · KOD" gösterir.
 */
export function kodAdiKisa(ad: string | null | undefined, kod: string | null | undefined): string | null {
  if (kod === null || kod === undefined || kod === '') return null
  return ad || kod
}

function useSozlukHaritasi(): SozlukHaritasi {
  const q = useApiGet('/api/settings/sozluk')
  return useMemo(() => parseSozlukEtiketleri(q.data), [q.data])
}

/** (alan, kod) → okunur metin ("Ad · KOD" ya da ham kod). Sözlük yüklenmemişse ham kod. */
export function useKodAdi() {
  const harita = useSozlukHaritasi()
  return useCallback((alan: string, kod: string | null | undefined) => kodMetni(kod ? harita[alan]?.[kod] : null, kod), [harita])
}

/** (alan, kod) → dar yer metni (ad ya da kod; bkz. kodAdiKisa). Firma kodu alanı `firma_kodu`, sipariş tipi `evrak_tipi`. */
export function useKodAdiKisa() {
  const harita = useSozlukHaritasi()
  return useCallback((alan: string, kod: string | null | undefined) => kodAdiKisa(kod ? harita[alan]?.[kod] : null, kod), [harita])
}
