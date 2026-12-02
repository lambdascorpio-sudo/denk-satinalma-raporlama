/**
 * Tur 91-B/C: TL karşılığıyla çevrilen teklifin ORİJİNAL fiyatı — TEK kalıp. Hücre metninin yanına küçük ek
 * "(4,10 USD)"; ipucu sunucunun kur notu (kullanılan kur ve kaynağı). Çevrim yoksa (aynı para birimi: sunucu ham alanları
 * null) metin AYNEN döner, hücre birebir eskisi. Teklifler sayfası ve Tedarikçi çekmecesi buradan okur.
 */
import type { ReactNode } from 'react'
import { fmtAnlamli } from '../../ui'

export function hamEkli(metin: ReactNode, ham: number | null, pb: string | null, kurNotu: string | null): ReactNode {
  if (ham === null || !pb) return metin
  return (
    <>
      {metin}
      <span className="dui-gtable__ek dui-gtable__ek--alt" title={kurNotu ?? undefined}> ({fmtAnlamli(ham)} {pb})</span>
    </>
  )
}
