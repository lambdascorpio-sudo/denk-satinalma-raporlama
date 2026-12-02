/**
 * Mesaj 40 (Tur 52 P0) — TEK cevap cümlesi (kural E: 5 karar/cevap varyantı → Answer). DecisionHeader'ın cümlesi
 * bunun üstüne oturur. Cümle ÇAĞIRANIN kuralından gelir; bileşen iddia üretmez. Parça yoksa "veri yok" der.
 * Kısmi veri varsa (`kismi`) cümlenin sonunda "kısmi" etiketi + kaynak kapsamı ("7 / 8 kategori") yazılır.
 */
import { useLayoutEffect, useState, type ReactNode } from 'react'
import { Bilgi } from './Bilgi'
import { Popover } from './Popover'
import { Icon } from './Icon'
import { NoData, VURGU_ISARET } from './StatusBadge'
import { MQ_PHONE, useMedia } from './useMedia'

/** Karar cümlesinin bir parçası: düz metin ya da dayanağını açan bağlantılı değer (LinkedValue). */
export type SentencePart =
  | string
  | {
      text: string
      /** notr = yargısız (varsayılan) · uyari/tehlike yalnız veri o yargıyı taşıyorsa */
      tone?: 'notr' | 'uyari' | 'tehlike' | 'iyi'
      /** sayısal değer → JetBrains Mono */
      mono?: boolean
      /** açılan kutunun başlığı */
      title: string
      detail: ReactNode
    }

/**
 * Bağlantılı değer: noktalı alt çizgi (nötr = vurgu, uyarı = turuncu); dokununca dayanağı açar.
 * Tur 55 vurgu dili: değer kalın + tam kontrast; tonlu değerde Lucide işareti + ekran okuyucu kelimesi
 * (renk tek başına anlam taşımaz). `iyi` yalnız eşik/hedef karşılaştırması olan yerde verilir.
 */
export function LinkedValue({ part }: { part: Exclude<SentencePart, string> }) {
  return (
    <Popover
      inline
      align="start"
      tone={part.tone === 'uyari' || part.tone === 'tehlike' ? 'warn' : 'accent'}
      trigger={
        part.tone && part.tone !== 'notr' ? (
          <>
            <Icon name={VURGU_ISARET[part.tone].icon} size={14} strokeWidth={2.2} className="dui-linked__isaret" label={VURGU_ISARET[part.tone].kelime} />
            {part.text}
          </>
        ) : (
          part.text
        )
      }
      triggerClassName={`dui-linked dui-linked--${part.tone ?? 'notr'}${part.mono ? ' dui-num' : ''}`}
      title={part.title}
    >
      {part.detail}
    </Popover>
  )
}

/** Cümlenin düz metni (tam cümle balonu için) — parçalar aynen, uydurma yok. */
export function cumleMetni(parts: readonly SentencePart[]): string {
  return parts.map((p) => (typeof p === 'string' ? p : p.text)).join('')
}

/**
 * Tur 63-G3 (KAPI kararı): karar cümlesi her genişlikte en çok 2 satır görünür. Ölçülen içerik 2 satırı aşarsa
 * metin kutusu `dui-sentence__metin--kesik` alır (2 satır + üç nokta) ve cümlenin yanında (i) çıkar: tam cümle (ve
 * varsa cümle kuralı) orada okunur. Tam metin DOM'da kalır — ekran okuyucu cümleyi baştan sona okur; klavye odağı
 * kesik kısımdaki bir değere inerse cümle açılır (CSS :has(:focus-visible)).
 * Ölçüm `scrollHeight` ile yapılır (kırpılmış kutuda da tam içerik yüksekliğidir) → sınıf değişimi döngü kurmaz.
 */
export function useIkiSatir<T extends HTMLElement>(): [(el: T | null) => void, boolean] {
  const [el, setEl] = useState<T | null>(null)
  const [kesik, setKesik] = useState(false)
  useLayoutEffect(() => {
    if (!el) return
    const olc = () => {
      // Kesik düzende metin (i) kadar dardır; ölçüm TAM genişlikte yapılır (kesik sınıfları anlık kaldırılıp geri
      // konur, boyamadan önce) — yoksa tam genişlikte 2 satıra sığan cümle (i)'nin daralttığı genişlikte 3 satır
      // ölçülüp kesik kalırdı (Özet @768).
      const kap = el.parentElement
      const kapKesik = kap?.classList.contains('dui-sentence--kesik') ?? false
      const metinKesik = el.classList.contains('dui-sentence__metin--kesik')
      if (kapKesik) kap?.classList.remove('dui-sentence--kesik')
      if (metinKesik) el.classList.remove('dui-sentence__metin--kesik')
      const lh = parseFloat(getComputedStyle(el).lineHeight)
      const icerik = el.scrollHeight
      if (kapKesik) kap?.classList.add('dui-sentence--kesik')
      if (metinKesik) el.classList.add('dui-sentence__metin--kesik')
      if (!Number.isFinite(lh) || lh <= 0) return
      // 2 satır = 2·lh; satır içi işaret/dolgu payı için eşik 2,5·lh
      setKesik(icerik > 2.5 * lh)
    }
    let canli = true
    const sonra = () => {
      if (canli) olc()
    }
    // ResizeObserver ilk gözlemi boyamadan önce verir; kırpılmış kutunun boyu içerik değişince değişmeyebilir →
    // içerik değişimi (parçalar) MutationObserver ile; yazı tipi geç yüklenirse satır sayısı değişir
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(sonra)
    ro?.observe(el)
    const mo = new MutationObserver(sonra)
    mo.observe(el, { childList: true, subtree: true, characterData: true })
    if (!ro) queueMicrotask(sonra)
    document.fonts?.ready.then(sonra)
    return () => {
      canli = false
      ro?.disconnect()
      mo.disconnect()
    }
  }, [el])
  return [setEl, kesik]
}

/** Tur 86: telefonda iki satıra sığan ilk tümce (ya da `;` öbeği) için üst sınır, karakter. */
const TELEFON_CUMLE_SINIRI = 68

/**
 * Telefonda uzun cümleyi tümce sınırından böler: görünen kısım sınırı aşmayan son `.`/`;` noktasına kadardır, kalan parçalar
 * "Cümlenin tamamı" bilgisine gider. Sınır yoksa ya da ilk tümce bile uzunsa `null` (iki satır kırpması geçerli kalır).
 * Metin üretmez; yalnız `;` görünen kısmın sonunda noktaya döner.
 */
export function telefonCumlesi(parts: readonly SentencePart[], sinir = TELEFON_CUMLE_SINIRI): { gorunen: SentencePart[]; kalan: SentencePart[] } | null {
  if (cumleMetni(parts).length <= sinir) return null
  let uzunluk = 0
  let son: { i: number; ofset: number } | null = null
  for (let i = 0; i < parts.length; i++) {
    const p = parts[i]!
    if (typeof p === 'string') {
      for (const m of p.matchAll(/[.;](?=\s|$)/g)) {
        const once = m.index > 0 ? p[m.index - 1]! : ''
        // "LTD." gibi büyük harfli kısaltma tümce sonu değil
        if (m[0] === '.' && once === once.toLocaleUpperCase('tr') && once !== once.toLocaleLowerCase('tr')) continue
        if (uzunluk + m.index + 1 <= sinir) son = { i, ofset: m.index }
      }
    }
    uzunluk += (typeof p === 'string' ? p : p.text).length
  }
  if (!son) return null
  const parca = parts[son.i] as string
  const gorunen = [...parts.slice(0, son.i), `${parca.slice(0, son.ofset)}.`]
  const artan = parca.slice(son.ofset + 1).trimStart()
  const kalan = [...(artan ? [artan] : []), ...parts.slice(son.i + 1)]
  return kalan.length > 0 ? { gorunen, kalan } : null
}

const parcaCiz = (parts: readonly SentencePart[], bas = 0) =>
  parts.map((p, i) => (typeof p === 'string' ? <span key={bas + i} className="dui-sentence__bag">{p}</span> : <LinkedValue key={bas + i} part={p} />))

export function Answer({
  parts,
  rule,
  kismi,
  bos = 'Bu seçim için cevap kurulamadı.',
  testId = 'cevap',
}: {
  parts: readonly SentencePart[]
  /** cümle kuralı — (i) içinde */
  rule?: ReactNode
  /** kısmi kapsam metni (ör. "7 / 8 kategori") — doluysa "kısmi" etiketi yazılır */
  kismi?: string | null
  /** parça yokken "veri yok"un yanındaki açıklama */
  bos?: ReactNode
  testId?: string
}) {
  const [metinRef, kesik] = useIkiSatir<HTMLSpanElement>()
  const phone = useMedia(MQ_PHONE)
  if (parts.length === 0) {
    return (
      <p className="dui-sentence dui-sentence--empty" data-testid={testId}>
        <NoData>veri yok</NoData> {bos}
      </p>
    )
  }
  const tam = cumleMetni(parts)
  // Tur 86: kalan kısım ekran okuyucuda cümlenin devamıdır; bağlantılı değerlerin dayanağı "Cümlenin tamamı" içinde açılır
  const bolunmus = phone ? telefonCumlesi(parts) : null
  return (
    <p className={`dui-sentence${kesik ? ' dui-sentence--kesik' : ''}`} data-testid={testId}>
      <span ref={metinRef} className={`dui-sentence__metin${kesik ? ' dui-sentence__metin--kesik' : ''}`} data-satir-siniri="2">
        {parcaCiz(bolunmus ? bolunmus.gorunen : parts)}
        {bolunmus && <span className="dui-sr"> {cumleMetni(bolunmus.kalan)}</span>}
        {kismi && (
          <>
            {' '}
            <span className="dui-answer__kismi" data-testid={`${testId}-kismi`}>
              kısmi · {kismi}
            </span>
          </>
        )}
        {rule && (
          <>
            {' '}
            <Bilgi label="Cümle kuralı" title="Cümle kuralı" testId="karar-kurali">
              {rule}
            </Bilgi>
          </>
        )}
      </span>
      {(kesik || bolunmus) && (
        <Bilgi label="Cümlenin tamamı" title="Cümlenin tamamı" testId={`${testId}-tam`} className="dui-sentence__tam">
          <span className="dui-sentence__tam-metin" data-testid={`${testId}-tam-metin`}>
            {bolunmus ? parcaCiz(parts, 1000) : tam}
            {kismi ? ` (kısmi · ${kismi})` : ''}
          </span>
          {rule && (
            <>
              <span className="dui-sentence__tam-baslik">Cümle kuralı</span>
              <span className="dui-sentence__tam-kural">{rule}</span>
            </>
          )}
        </Bilgi>
      )}
    </p>
  )
}
