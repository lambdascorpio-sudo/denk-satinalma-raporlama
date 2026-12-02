import { createContext, useContext, useId, useState, type ReactNode } from 'react'
import { Bilgi } from './Bilgi'
import { Icon } from './Icon'
import { Skeleton, TonDeger } from './StatusBadge'
import { LinkedValue, type SentencePart } from './DecisionHeader'

/**
 * Bulgu satırı (mesaj10 N2 öneri B · PUAN karar 7): 36 px tek satır. Cümle HEP görünür; yalnız ayrıntı kapanır
 * (varsayılan kapalı). Açık/kapalı `storageKey` altında hatırlanır — anahtarı kullanıcıya özgü kurmak çağıranın işidir.
 * Cümle taşarsa kısalır (üç nokta), satır iki satıra çıkmaz; tam metin ayrıntıda ve ipucundadır.
 * Sağ uç (`end`) sayfa eylemleri içindir (görünüm · Excel · ⋯). Bileşen alan bilmez, sayı üretmez.
 */
function readOpen(key: string | undefined): boolean {
  if (!key) return false
  try {
    return window.localStorage.getItem(key) === '1'
  } catch {
    return false
  }
}
function writeOpen(key: string | undefined, open: boolean) {
  if (!key) return
  try {
    window.localStorage.setItem(key, open ? '1' : '0')
  } catch {
    /* depolama kapalıysa yalnız bu oturumda hatırlanır */
  }
}

/**
 * Tur 67-B (karar: "şu info yazısını her sayfadan kaldır"): sayfanın araç satırında (`BulguSatiri`) cümle ekranda
 * YAZILMAZ — sayılar üstteki kartlarda. Bilgi kaybolmasın diye cümle + ayrıntı tek (i) düğmesinin arkasına geçer; cümle
 * ekran okuyucuya açık kalır. Satır dışında (tek başına) bileşen eski düzende çizilir.
 */
export const BulguIpucuContext = createContext(false)

export function FindingRow({
  sentence,
  detail,
  storageKey,
  end,
  loading,
  empty = 'Bu süzgeçte öne çıkan bulgu yok.',
  label = 'Bulgu',
}: {
  /** tek cümle; null = bulgu yok (sakin metin — sayı uydurulmaz) */
  sentence: ReactNode | null
  /** açılınca görünen ayrıntı (dayanak, kapsam, kısa tablo) — yoksa "Ayrıntı" düğmesi çizilmez */
  detail?: ReactNode
  /** açık/kapalı hatırlama anahtarı (ör. `denk.bulgu.<sayfa>.<kullanıcı>`) */
  storageKey?: string
  end?: ReactNode
  loading?: boolean
  empty?: ReactNode
  label?: string
}) {
  const [open, setOpen] = useState(() => readOpen(storageKey))
  const [seenKey, setSeenKey] = useState(storageKey)
  if (seenKey !== storageKey) {
    // kullanıcı/sayfa değişti → o anahtarın kaydı
    setSeenKey(storageKey)
    setOpen(readOpen(storageKey))
  }
  const detailId = useId()
  const canOpen = !loading && sentence !== null && detail !== undefined && detail !== null
  const isOpen = canOpen && open
  const ipucu = useContext(BulguIpucuContext)
  if (ipucu) {
    const metin = sentence === null ? null : typeof sentence === 'string' ? <SayiVurgulu metin={sentence} /> : sentence
    return (
      <section className="dui-finding dui-finding--ipucu" aria-label={label} data-testid="bulgu-satiri">
        <span className="dui-sr" data-testid="bulgu-cumle">
          {loading ? null : sentence === null ? <span className="dui-sr">{empty}</span> : metin}
        </span>
        {!loading && sentence !== null && (
          <Bilgi label={`${label}: özet`} title={label} testId="bulgu-panel" dugmeTestId={canOpen ? 'bulgu-ayrinti' : 'bulgu-ipucu'}>
            <p className="dui-finding__full">{metin}</p>
            {canOpen && detail}
          </Bilgi>
        )}
        {end && <span className="dui-finding__end">{end}</span>}
      </section>
    )
  }
  return (
    <section className={`dui-finding${isOpen ? ' dui-finding--open' : ''}`} aria-label={label} data-testid="bulgu-satiri">
      <div className="dui-finding__line">
        <Icon name="lightbulb" size={14} />
        {loading ? (
          <Skeleton height={14} width="50%" label={`${label} yükleniyor`} />
        ) : (
          <span className={`dui-finding__sentence${sentence === null ? ' dui-finding__sentence--none' : ''}`} data-testid="bulgu-cumle"
            title={typeof sentence === 'string' ? sentence : undefined}
          >
            {/* mesaj18 kural 3: "her şey normal" yazılmaz — bulgu yoksa satır sakin (metin yalnız ekran okuyucuya) */}
            {sentence === null ? <span className="dui-sr">{empty}</span> : typeof sentence === 'string' ? <SayiVurgulu metin={sentence} /> : sentence}
          </span>
        )}
        {canOpen && (
          <button
            type="button"
            className="dui-finding__toggle"
            aria-expanded={isOpen}
            aria-controls={detailId}
            onClick={() => {
              setOpen(!isOpen)
              writeOpen(storageKey, !isOpen)
            }}
            data-testid="bulgu-ayrinti"
          >
            Ayrıntı
            <Icon name={isOpen ? 'chevron-up' : 'chevron-down'} size={14} />
          </button>
        )}
        {end && <span className="dui-finding__end">{end}</span>}
      </div>
      {isOpen && (
        <div className="dui-finding__detail" id={detailId}>
          {detail}
        </div>
      )}
    </section>
  )
}

/**
 * Tur 55 vurgu dili (kural 3): düz metin cümlede sayılar kalın + tam kontrast, bağlayıcı metin bir ton soluk.
 * Renk vermez (yargı yok) — yalnız ağırlık/kontrast.
 */
export function SayiVurgulu({ metin }: { metin: string }) {
  const parcalar = metin.split(/(-?\d[\d.,]*(?:\s?%)?)/)
  return (
    <>
      {parcalar.map((p, i) =>
        p === '' ? null : i % 2 === 1 ? (
          <b key={i} className="dui-sentence__deger dui-num">
            {p}
          </b>
        ) : (
          <span key={i} className="dui-sentence__bag">
            {p}
          </span>
        ),
      )}
    </>
  )
}

/** Cümle parçaları tek satırda (bulgu satırı): değerler kalın + tam kontrast, tonlu değerde işaret; tıklanmaz (ayrıntı SentenceView'da). */
export function SentenceInline({ parts }: { parts: readonly SentencePart[] }) {
  return (
    <>
      {parts.map((p, i) =>
        typeof p === 'string' ? (
          <span key={i} className="dui-sentence__bag">
            {p}
          </span>
        ) : p.tone && p.tone !== 'notr' ? (
          <TonDeger key={i} ton={p.tone} mono={!!p.mono}>
            {p.text}
          </TonDeger>
        ) : (
          <b key={i} className={`dui-sentence__deger${p.mono ? ' dui-num' : ''}`}>
            {p.text}
          </b>
        ),
      )}
    </>
  )
}

/** Cümle parçalarının düz metni (bulgu satırı tek satırı için; ayrıntıda `SentenceView` bağlantılı hâli verir). */
export function sentencePlain(parts: readonly SentencePart[]): string {
  return parts.map((p) => (typeof p === 'string' ? p : p.text)).join('').trim()
}

/** Cümle parçaları, sayılar dayanak açılır değer olarak (DecisionHeader ile aynı dil) — bulgu ayrıntısında. */
export function SentenceView({ parts }: { parts: readonly SentencePart[] }) {
  return (
    <p className="dui-finding__full">
      {parts.map((p, i) => (typeof p === 'string' ? <span key={i} className="dui-sentence__bag">{p}</span> : <LinkedValue key={i} part={p} />))}
    </p>
  )
}
