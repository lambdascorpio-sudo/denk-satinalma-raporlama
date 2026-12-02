import { useContext, type ReactNode } from 'react'
import { Answer, type SentencePart } from './Answer'
import { CevapUcuContext } from './PageFrame'

export { LinkedValue, type SentencePart } from './Answer'

/**
 * Her ekranın üst bandı: tek soru, tek cümle (tasarım: DecisionHeader · LinkedValue).
 * Cümle ÇAĞIRANIN kuralından gelir; bileşen iddia üretmez. Parça yoksa yalnız "veri yok" der.
 * `status` verilirse (yükleniyor/hata kartı) cümlenin yerini alır.
 * Cümle kuralı (`rule`) varsayılan görünümde yazılmaz: cümlenin sonundaki (i) içindedir (mesaj18 kural 2).
 * Mesaj 40: cümle `Answer`dır (tek cevap bileşeni); DecisionHeader = görsel olarak gizli h1 + Answer (adaptör).
 */
export function DecisionHeader({
  title,
  parts,
  rule,
  status,
  children,
}: {
  /** ekran adı — h1 olarak kalır, görsel olarak gizli (cümle başlığın yerini alır) */
  title: string
  parts: SentencePart[]
  rule?: ReactNode
  status?: ReactNode
  children?: ReactNode
}) {
  // Tur 54: sayfa çerçevesinin eylemleri (Excel…) ayrı satır açmaz — cümlenin sağ ucundaki yuvaya çizilir
  const ucBildir = useContext(CevapUcuContext)
  const cevap = status ?? <Answer parts={parts} rule={rule} bos="Bu seçim için karar cümlesi kurulamadı." testId="karar-cumlesi" />
  return (
    <header className="dui-decision">
      <h1 id="sayfa-baslik" className="dui-sr">
        {title}
      </h1>
      {ucBildir ? (
        <div className="dui-decision__satir">
          <div className="dui-decision__cevap">{cevap}</div>
          <div ref={ucBildir} className="dui-decision__uc" data-yuva="cevap-ucu" />
        </div>
      ) : (
        cevap
      )}
      {children}
    </header>
  )
}
