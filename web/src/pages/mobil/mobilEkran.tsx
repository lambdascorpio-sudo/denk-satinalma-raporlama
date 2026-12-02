import type { ReactElement } from 'react'
import { MobilOzet } from './MobilOzet'
import { MobilBekleyenler } from './MobilBekleyenler'
import { MobilHarita } from './MobilHarita'

/**
 * Telefonda (≤767 px) aynı adresin telefon ekranı: aynı rota, aynı veri uçları; yalnız düzen değişir.
 * Listede olmayan rota masaüstü ekranını kendi 390 kurallarıyla gösterir (tablo → kart vb.).
 * Paylaşılan bağlantı her cihazda aynı adresi açar.
 */
/** Telefon Özet'indeki "Paranın yolu" adresi: Harcama analizi + bu işaret (Tur 94-E Z: işaretsiz derin bağlantı Harcama'yı açar) */
export const HARITA_PARAM = 'harita'

export function mobilEkrani(pathname: string, search = ''): ReactElement | null {
  const yol = pathname.replace(/\/+$/, '')
  switch (yol) {
    case '/ozet':
      return <MobilOzet />
    case '/risk':
      return <MobilBekleyenler />
    case '/analizler/harcama': // eski /analiz buraya yönlenir; Paranın yolu yalnız işaretle (masaüstünde işaret yok sayılır)
      return new URLSearchParams(search).has(HARITA_PARAM) ? <MobilHarita /> : null
    default:
      return null
  }
}
