import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Icon } from './Icon'

/**
 * Adım göstergesi (ds-bilesenler · Stepper): tamamlanan adım onay simgesi, geçerli adım dolu numara,
 * gelecek adım boş numara. Adım adları çağırandan gelir.
 */
export function Stepper({ steps, current, label }: { steps: string[]; /** 0 tabanlı */ current: number; label: string }) {
  return (
    <ol className="dui-steps" aria-label={label}>
      {steps.map((s, i) => {
        const state = i < current ? 'done' : i === current ? 'on' : 'next'
        return (
          <li key={s} className={`dui-steps__item dui-steps__item--${state}`} aria-current={state === 'on' ? 'step' : undefined}>
            <span className="dui-steps__dot" aria-hidden="true">
              {state === 'done' ? <Icon name="check" size={13} strokeWidth={3} /> : i + 1}
            </span>
            <span className="dui-steps__label">{s}</span>
            {state === 'done' && <span className="dui-sr"> (tamamlandı)</span>}
          </li>
        )
      })}
    </ol>
  )
}

export type TimelineState = 'done' | 'partial' | 'none' | 'placeholder' | 'locked'

export interface TimelineStep {
  key: string
  label: string
  /** adımın değeri (tarih ya da aralık); yoksa durum metni çağırandan */
  value?: ReactNode
  /** `value` kısaltılmışsa tam metni (ör. yılı yazılmayan tarih): ipucu (title) + ekran okuyucu; görünen kısa metin gizlenir */
  valueFull?: string
  state: TimelineState
  /** kısa ek (kalem sayısı, yer tutucu notu) */
  note?: ReactNode
}

export interface TimelineGap {
  text: ReactNode
  tone?: 'notr' | 'uyari'
}

/** Aynı şeritteki iki boşluk etiketi arasında en az bu kadar px; daha yakınsa üst şeride çıkar. */
const SERIT_ARALIK = 8
const SERIT_EN_COK = 3

/**
 * Boşluk etiketlerinin şeridi (0 = çizginin hemen üstü). Her etiket, aynı şeritteki hiçbir etiketle yatayda
 * `SERIT_ARALIK` px'ten yakın olmayan en alt şeride konur; en çok üç şerit. `null` = etiket yok (şerit 0).
 */
export function timelineSeritleri(kutular: ({ sol: number; sag: number } | null)[]): number[] {
  const seritler: { sol: number; sag: number }[][] = []
  return kutular.map((k) => {
    if (!k) return 0
    let s = seritler.findIndex((ser) => ser.every((o) => k.sag + SERIT_ARALIK <= o.sol || o.sag + SERIT_ARALIK <= k.sol))
    if (s === -1) s = Math.min(seritler.length, SERIT_EN_COK - 1)
    ;(seritler[s] ??= []).push(k)
    return s
  })
}

/**
 * Zaman çizelgesi (m9 süreç): yatay adımlar, adımlar arası boşluk etiketi. Durumlar: tamam (dolu nokta), kısmi,
 * veri yok (taralı nokta — 0 çizilmez), yer tutucu (kesikli uyarı noktası), kilitli (kilit simgesi). `gaps[i]` adım
 * i ile i+1 arasıdır (null = etiket yok). Dar ekranda dikey akar. Adım adları ve metinler çağırandan gelir.
 * Tur 38: adım metni kendi sütununda kırılır (komşuya taşmaz); boşluk etiketleri ölçülür, yan yana sığmayan üst
 * şeride çıkar — hiçbir etiket başkasının üstüne binmez.
 */
export function Timeline({ steps, gaps, label }: { steps: TimelineStep[]; gaps: (TimelineGap | null)[]; label: string }) {
  const olRef = useRef<HTMLOListElement>(null)
  const [seritler, setSeritler] = useState<number[]>([])
  useLayoutEffect(() => {
    const ol = olRef.current
    if (!ol) return
    const olc = () => {
      const lis = Array.from(ol.children)
      // dar ekranda (dikey akış: adımlar alt alta) etiket kendi satırında durur — şerit gerekmez
      const dikey = lis.length > 1 && lis[1]!.getBoundingClientRect().top > lis[0]!.getBoundingClientRect().top + 1
      const kutular = lis.map((li) => {
        const m = li.querySelector<HTMLElement>('.dui-timeline__gap-metin')
        if (!m || dikey) return null
        const b = m.getBoundingClientRect()
        return b.width > 0 ? { sol: b.left, sag: b.right } : null
      })
      const yeni = timelineSeritleri(kutular)
      setSeritler((eski) => (eski.join() === yeni.join() ? eski : yeni))
    }
    olc()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(olc)
    ro.observe(ol)
    return () => ro.disconnect()
  })
  const enUst = seritler.reduce((a, b) => Math.max(a, b), 0)
  return (
    <ol
      ref={olRef}
      className="dui-timeline"
      aria-label={label}
      style={{ ['--dui-timeline-n' as string]: steps.length, ['--dui-timeline-seritler' as string]: enUst }}
    >
      {steps.map((s, i) => {
        const g = i < steps.length - 1 ? gaps[i] ?? null : null
        const serit = seritler[i] ?? 0
        return (
          <li key={s.key} className={`dui-timeline__step dui-timeline__step--${s.state}`} data-state={s.state}>
            <span className="dui-timeline__dot" aria-hidden="true">
              {s.state === 'locked' && <Icon name="lock" size={11} />}
            </span>
            {g && (
              <span
                className={`dui-timeline__gap dui-num${g.tone === 'uyari' ? ' dui-timeline__gap--uyari' : ''}`}
                data-serit={serit}
                style={{ ['--dui-timeline-serit' as string]: serit }}
              >
                <span className="dui-timeline__gap-metin">{g.text}</span>
              </span>
            )}
            <span className="dui-timeline__label">{s.label}</span>
            <span className="dui-timeline__value dui-num" title={s.valueFull}>
              {s.valueFull ? (
                <>
                  <span aria-hidden="true">{s.value}</span>
                  <span className="dui-sr">{s.valueFull}</span>
                </>
              ) : (
                s.value
              )}
            </span>
            {s.note && <span className="dui-timeline__note">{s.note}</span>}
          </li>
        )
      })}
    </ol>
  )
}
