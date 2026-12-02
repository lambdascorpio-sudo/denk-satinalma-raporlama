import { useLayoutEffect, useState, type ReactNode } from 'react'
import { Icon } from './Icon'
import { TekSatirMetin } from './Bilgi'
import { Select } from './Form'
import { TelefonSecici } from './PageFrame'
import { MQ_PHONE, useMedia } from './useMedia'

/**
 * Adım adım akış iskeleti (Mesaj 31): sol ray (masaüstü) · 6 parçalı şerit (tablet) · "2 / 6" + ilerleme (telefon) ·
 * cümle satırı · alt sabit çubuk (canlı sayı + Geri / Atla / İleri). İş alanı kelimesi içermez; metinler çağırandan.
 */
export type WizardStepState = 'done' | 'on' | 'next' | 'skipped'
export interface WizardStep {
  no: number
  label: string
  short: string
  state: WizardStepState
  /** cevabın kısa cümlesi (rayda) */
  answer?: ReactNode
  /** cevabın altındaki ek satır (ör. "gelişmiş ayar açık · 2") */
  note?: ReactNode
}

export function WizardRail({ steps, onGo, foot }: { steps: WizardStep[]; onGo: (no: number) => void; foot?: ReactNode }) {
  return (
    <nav className="dui-wiz-rail" aria-label="Adımlar">
      <ol>
        {steps.map((s) => (
          <li key={s.no} className={`dui-wiz-rail__item dui-wiz-rail__item--${s.state}`}>
            <button type="button" className="dui-wiz-rail__btn" aria-current={s.state === 'on' ? 'step' : undefined} onClick={() => onGo(s.no)}>
              <span className="dui-wiz-rail__dot" aria-hidden="true">
                {s.state === 'done' ? <Icon name="check" size={13} strokeWidth={3} /> : s.no}
              </span>
              <span className="dui-wiz-rail__text">
                <span className="dui-wiz-rail__label">{s.label}</span>
                {s.answer && <span className="dui-wiz-rail__answer">{s.answer}</span>}
                {s.note && <span className="dui-wiz-rail__note">{s.note}</span>}
              </span>
            </button>
          </li>
        ))}
      </ol>
      {foot && (
        <TekSatirMetin as="p" className="dui-wiz-rail__foot" baslik="Adımlar">
          {foot}
        </TekSatirMetin>
      )}
    </nav>
  )
}

/** Tablet şeridi: 6 parça, her biri dokunulabilir. */
export function WizardStrip({ steps, onGo }: { steps: WizardStep[]; onGo: (no: number) => void }) {
  return (
    <nav className="dui-wiz-strip" aria-label="Adımlar">
      {steps.map((s) => (
        <button
          key={s.no}
          type="button"
          className={`dui-wiz-strip__item dui-wiz-strip__item--${s.state}`}
          aria-current={s.state === 'on' ? 'step' : undefined}
          onClick={() => onGo(s.no)}
        >
          {s.no} · {s.short}
        </button>
      ))}
    </nav>
  )
}

/** Telefon: "2 / 6 Neyin" + 6 parçalı ilerleme çubuğu. */
export function WizardProgress({ current, total, short }: { current: number; total: number; short: string }) {
  return (
    <div className="dui-wiz-progress" role="group" aria-label={`Adım ${current} / ${total}`}>
      <span className="dui-wiz-progress__count">
        <span className="dui-num">
          {current} / {total}
        </span>{' '}
        {short}
      </span>
      <span className="dui-wiz-progress__bar" aria-hidden="true">
        {Array.from({ length: total }, (_, i) => (
          <span key={i} className={i < current ? 'dui-wiz-progress__seg dui-wiz-progress__seg--on' : 'dui-wiz-progress__seg'} />
        ))}
      </span>
    </div>
  )
}

export interface SentencePiece {
  key: string
  text: string
  onClick?: () => void
  /** dokunulunca gidilecek yerin adı (ekran okuyucu) */
  label?: string
}
/** Biriken cümle: her parça dokunulup değiştirilebilir. */
export function SentenceLine({ title, pieces, empty, testId }: { title: string; pieces: SentencePiece[]; empty: string; testId?: string }) {
  return (
    <div className="dui-wiz-sentence" role="group" aria-label={title}>
      <span className="dui-wiz-sentence__title">{title}</span>
      <p className="dui-wiz-sentence__text" data-testid={testId}>
        {pieces.length === 0 ? (
          <span className="muted">{empty}</span>
        ) : (
          pieces.map((p, i) => (
            <span key={p.key}>
              {i > 0 && <span className="dui-wiz-sentence__sep"> · </span>}
              {p.onClick ? (
                <button type="button" className="dui-wiz-sentence__piece" onClick={p.onClick} aria-label={p.label ? `${p.text} — ${p.label}` : undefined}>
                  {p.text}
                </button>
              ) : (
                <span>{p.text}</span>
              )}
            </span>
          ))
        )}
      </p>
    </div>
  )
}

/** Seçilebilir büyük kart: ad · tek cümle · küçük örnek · sayı · not. */
export function ChoiceCard({
  title,
  desc,
  sample,
  count,
  note,
  selected,
  disabled,
  onSelect,
  children,
  testId,
}: {
  title: ReactNode
  desc?: ReactNode
  sample?: { key: string; label: ReactNode; value?: ReactNode }[]
  count?: ReactNode
  note?: ReactNode
  selected: boolean
  disabled?: boolean
  onSelect: () => void
  children?: ReactNode
  testId?: string
}) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      disabled={disabled}
      className={`dui-wiz-card${selected ? ' dui-wiz-card--on' : ''}`}
      onClick={onSelect}
      data-testid={testId}
    >
      <span className="dui-wiz-card__title">{title}</span>
      {desc && <span className="dui-wiz-card__desc">{desc}</span>}
      {sample && sample.length > 0 && (
        <span className="dui-wiz-card__sample">
          {sample.map((s) => (
            <span key={s.key} className="dui-wiz-card__row">
              <span className="dui-wiz-card__row-label">{s.label}</span>
              {s.value !== undefined && <span className="dui-num">{s.value}</span>}
            </span>
          ))}
        </span>
      )}
      {children}
      {note && <span className="dui-wiz-card__note">{note}</span>}
      {count && <span className="dui-wiz-card__count dui-num">{count}</span>}
    </button>
  )
}

/** Çoklu seçim kutucuğu (en çok N): ad · anlam · örnek değer. */
export function ChoiceTile({
  title,
  desc,
  value,
  checked,
  disabled,
  onToggle,
  testId,
}: {
  title: ReactNode
  desc?: ReactNode
  value?: ReactNode
  checked: boolean
  disabled?: boolean
  onToggle: () => void
  testId?: string
}) {
  return (
    <button type="button" role="checkbox" aria-checked={checked} disabled={disabled} className={`dui-wiz-tile${checked ? ' dui-wiz-tile--on' : ''}`} onClick={onToggle} data-testid={testId}>
      <span className="dui-wiz-tile__box" aria-hidden="true">
        {checked && <Icon name="check" size={13} strokeWidth={3} />}
      </span>
      <span className="dui-wiz-tile__body">
        <span className="dui-wiz-tile__title">{title}</span>
        {desc && <span className="dui-wiz-tile__desc">{desc}</span>}
        {value !== undefined && <TileDegeri value={value} />}
      </span>
    </button>
  )
}

/**
 * Tur 63-D (kullanıcı ekranı: uzun değer başlığın üstüne biniyor, komşu karta taşıyordu): değer kartın gövdesinde, başlığın
 * ALTINDA tek satır. "veri yok · neden…" biçimindeki metinde görünen yalnız ilk parça; neden (i) işaretinin ipucunda ve
 * ekran okuyucu metninde (kart bir düğme olduğundan içine ikinci düğme konmaz).
 */
function TileDegeri({ value }: { value: ReactNode }) {
  const [kisa, ...kalan] = typeof value === 'string' ? value.split(' · ') : [value]
  const neden = kalan.join(' · ')
  return (
    <span className="dui-wiz-tile__deger dui-num">
      <span className="dui-wiz-tile__deger-metin">{kisa}</span>
      {neden && (
        <>
          <span className="dui-wiz-tile__neden" title={neden} aria-hidden="true">
            <Icon name="info" size={13} />
          </span>
          <span className="dui-sr"> · {neden}</span>
        </>
      )}
    </span>
  )
}

/**
 * Sihirbaz çipi (`dui-wiz__chip`). `checked` verilirse radyo seçeneğidir (role="radio" + aria-checked) — kabı
 * (`dui-wiz__chips`, role="radiogroup") çağıran kurar. `checked` yoksa düz eylem çipi (ör. "× kaldır").
 */
export function WizardChip({
  checked,
  onClick,
  disabled,
  title,
  label,
  children,
}: {
  checked?: boolean
  onClick?: () => void
  disabled?: boolean
  title?: string
  /** erişilebilir ad (görünen metinden farklıysa) */
  label?: string
  children: ReactNode
}) {
  return (
    <button
      type="button"
      role={checked === undefined ? undefined : 'radio'}
      aria-checked={checked}
      aria-label={label}
      className="dui-wiz__chip"
      onClick={onClick}
      disabled={disabled}
      title={title}
    >
      {children}
    </button>
  )
}

/**
 * Tur 86-he / 88-C (karar: "liste yapamadın mı?"): ikinci satıra sarkan çip kümesi tek satır seçiciye iner; tek satıra
 * sığan küme çip kalır. Karar seçenek uzunluğuyla verilir: çip ≈ harf × 7,5 px + 26 px iç kenar/çizgi, aralık 8 px; toplam
 * kabın genişliğini aşarsa küme sarkar. Kap ölçülemezse (ilk çizim, test ortamı) telefonda 360 px ekranın içerik genişliği
 * (`CIP_SATIR_TAVAN`) kullanılır, geniş ekranda küme çip kalır.
 */
export const CIP_SATIR_TAVAN = 312
export function cipSatiriSarkar(etiketler: readonly string[], tavan = CIP_SATIR_TAVAN): boolean {
  return etiketler.reduce((t, e, i) => t + Math.ceil(e.length * 7.5) + 26 + (i ? 8 : 0), 0) > tavan
}

export interface WizardSecenek {
  value: string
  label: string
  /** çipte etiketin yanında soluk ek (ör. tarih aralığı); seçici listesinde " · " ile etikete eklenir */
  ek?: string
}

/** Öğenin üst kabının genişliği (ResizeObserver); ölçülemezse null. */
function useKapGenisligi(): [(el: HTMLElement | null) => void, number | null] {
  const [el, setEl] = useState<HTMLElement | null>(null)
  const [gen, setGen] = useState<number | null>(null)
  const kap = el?.parentElement ?? null
  useLayoutEffect(() => {
    if (!kap) return
    const olc = () => {
      const g = kap.clientWidth
      setGen(g > 0 ? g : null)
    }
    olc()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(olc)
    ro.observe(kap)
    return () => ro.disconnect()
  }, [kap])
  return [setEl, gen]
}

/**
 * Tekli seçim kümesi: sığan kümede radyo çipleri (`dui-wiz__chips`); sarkan kümede (ya da `secici` ile her zaman) tek satır
 * seçici — telefonda `TelefonSecici` ("Dönem: Tüm dönem ▾", seçenekler alt sayfada), geniş ekranda açılır liste.
 * `bos`: hiçbir seçenek seçili değilken seçicide görünen yazı.
 */
export function WizardSecim({ ad, secenekler, deger, onSec, testId, secici = false, bos = '—' }: { ad: string; secenekler: readonly WizardSecenek[]; deger: string; onSec: (v: string) => void; testId?: string; secici?: boolean; bos?: string }) {
  const telefon = useMedia(MQ_PHONE)
  const [ref, gen] = useKapGenisligi()
  const etiket = (s: WizardSecenek) => (s.ek ? `${s.label} · ${s.ek}` : s.label)
  const tavan = gen ?? (telefon ? CIP_SATIR_TAVAN : Infinity)
  const sarkar = secici || cipSatiriSarkar(secenekler.map(etiket), tavan)
  const secili = secenekler.find((s) => s.value === deger)
  if (sarkar && telefon) {
    return (
      <span ref={ref} className="dui-secim-kap">
        <TelefonSecici ad={ad} secili={secili ? secili.label : bos} deger={deger} secenekler={secenekler.map((s) => ({ value: s.value, label: etiket(s) }))} onSec={onSec} testId={testId} />
      </span>
    )
  }
  if (sarkar) {
    const secenek = secenekler.map((s) => ({ value: s.value, label: `${ad}: ${etiket(s)}` }))
    return (
      <span ref={ref} className="dui-secim-kap">
        <Select aria-label={ad} data-testid={testId} value={secili ? deger : ''} options={secili ? secenek : [{ value: '', label: `${ad}: ${bos}`, disabled: true }, ...secenek]} onChange={(e) => onSec(e.currentTarget.value)} />
      </span>
    )
  }
  return (
    <div ref={ref} className="dui-wiz__chips" role="radiogroup" aria-label={ad} data-testid={testId}>
      {secenekler.map((s) => (
        <WizardChip key={s.value} checked={s.value === deger} onClick={() => onSec(s.value)}>
          {s.label}
          {s.ek ? (
            <>
              {' '}
              <span className="muted">{s.ek}</span>
            </>
          ) : null}
        </WizardChip>
      ))}
    </div>
  )
}

/** Sihirbaz soru satırı (`dui-wiz__soru-satir`): soru metni + altında tarif; tıklanınca seçer. */
export function WizardQuestion({ question, recipe, onSelect }: { question: ReactNode; recipe?: ReactNode; onSelect: () => void }) {
  return (
    <button type="button" className="dui-wiz__soru-satir" onClick={onSelect}>
      <span>{question}</span>
      {recipe !== undefined && <span className="dui-wiz__tarif">{recipe}</span>}
    </button>
  )
}

/** Alt sabit çubuk: solda canlı sayı (hesaplanırken eski sayı YOK), sağda eylemler. */
export function WizardBar({ busy, count, children }: { busy: boolean; count: ReactNode; children: ReactNode }) {
  return (
    <div className="dui-wiz-bar dui-noprint">
      <span className="dui-wiz-bar__count" role="status" aria-live="polite">
        {busy ? (
          <span className="dui-wiz-bar__busy">
            <span className="dui-wiz-bar__pulse" aria-hidden="true" />
            hesaplanıyor
          </span>
        ) : (
          count
        )}
      </span>
      <span className="dui-wiz-bar__actions">{children}</span>
    </div>
  )
}
