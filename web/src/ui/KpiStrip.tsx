import type { ReactNode } from 'react'
import { Bilgi } from './Bilgi'
import { Icon } from './Icon'
import { isNum } from './format'
import { NoData, Skeleton, VURGU_ISARET, type VurguTon } from './StatusBadge'

/**
 * KPI şeridi (mesaj10 N1 · m10-kpi-dili): liste sayfasının tablo üstü 96 px şeridi (8 + 80 + 8), kart 80 px.
 * Kart üç satır: etiket · değer (Mono 20) + birim · bağlam. Tek görsel değerin sağında: 52×18 eğilim YA DA 52 px pay çubuğu.
 * Yedi hâl: bilgi · eğilim · pay çubuğu · kritik (süzer) · etkin süzgeç · veri yok · kilitli. Ton yalnız yargılı kartta
 * (Tur 55: değer rengi + işaret; kenarlık/zemin boyanmaz); şeritte en çok 2 kritik kart (K6) — fazlası nötr çizilir.
 * Bileşen hesap yapmaz, sayı uydurmaz: değer yoksa "veri yok" (asla 0); birim zorunludur (PUAN karar 3).
 * Alan bağımsızdır — iş alanı kelimesi çağırandan gelir.
 * Yazı bütçesi (mesaj18): varsayılan = etiket + değer + birim. Bağlam satırı (dayanak, tanım, kapsam) (i) içindedir;
 * yalnız istisnada (kritik kart · veri yok nedeni) görünür kalır — kart başına en çok 1 yardımcı satır.
 */
export type KpiVisual =
  /** eğilim: dönem noktaları (null = o noktada veri yok → çizgi kesilir) */
  | { kind: 'trend'; values: readonly (number | null)[]; label: string }
  /** pay: 0–1 oran (null = ölçülemedi → taralı iz) */
  | { kind: 'share'; ratio: number | null; label: string }

export interface KpiFilter {
  active: boolean
  onToggle: () => void
  /** ekran okuyucu + ipucu: ne süzülür (ör. "tabloyu bu kümeye süz") */
  hint?: string
}

interface KpiBase {
  /** kararlı kimlik (test kimliği `kpi-<id>`) */
  id: string
  label: string
}
export type KpiCardProps =
  | (KpiBase & {
      state?: 'deger'
      /** biçimlenmiş değer; null = veri yok hâli (bağlam satırı nedeni taşır) */
      value: string | null
      /** birim — sayıyla birlikte ZORUNLU ("adet", "Mn TRY", "%" değerin içindeyse "pay" gibi niteleyici) */
      unit: string
      context?: ReactNode
      visual?: KpiVisual
      critical?: boolean
      /**
       * Tur 55 vurgu dili: değerin yargısı — ÇAĞIRANIN eşiğinden (yoksa verilmez → renksiz). `critical` = 'tehlike'.
       * Değer rengi + küçük işaret; kartın kenarlığı/zemini boyanmaz. `iyi` yalnız hedef/eşik karşılaştırması varsa.
       */
      tone?: VurguTon
      filter?: KpiFilter
      loading?: boolean
    })
  | (KpiBase & { state: 'veri-yok'; reason: ReactNode })
  | (KpiBase & {
      state: 'kilitli'
      /** kilit deseni (ör. LockedPanel size="metric") — çağıran verir, kart yalnız çerçeveler */
      lock: ReactNode
    })

const KRITIK_TAVAN = 2

function Trend({ values, label }: { values: readonly (number | null)[]; label: string }) {
  const W = 52
  const H = 18
  const nums = values.filter(isNum)
  if (nums.length < 2)
    return (
      <svg className="dui-kpicard__visual" width={W} height={H} role="img" aria-label={`${label}: yeterli nokta yok`}>
        <line x1={2} x2={W - 2} y1={H / 2} y2={H / 2} className="dui-spark__none" />
      </svg>
    )
  const mx = Math.max(...nums)
  const mn = Math.min(...nums)
  const step = (W - 4) / Math.max(1, values.length - 1)
  const y = (v: number) => H - 2 - ((v - mn) / (mx - mn || 1)) * (H - 4)
  const segs: string[] = []
  let cur: string[] = []
  let last: [number, number] | null = null
  values.forEach((v, i) => {
    if (isNum(v)) {
      last = [i * step + 2, y(v)]
      cur.push(`${last[0].toFixed(1)},${last[1].toFixed(1)}`)
    } else if (cur.length) {
      segs.push(cur.join(' '))
      cur = []
    }
  })
  if (cur.length) segs.push(cur.join(' '))
  const end = last as [number, number] | null
  return (
    <svg className="dui-kpicard__visual dui-kpicard__trend" width={W} height={H} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={label}>
      {segs.map((p) => (
        <polyline key={p} points={p} fill="none" strokeWidth={1.5} strokeLinejoin="round" />
      ))}
      {end && <circle cx={end[0]} cy={end[1]} r={2.2} />}
    </svg>
  )
}

function Share({ ratio, label }: { ratio: number | null; label: string }) {
  const known = isNum(ratio)
  const w = known ? Math.max(0, Math.min(1, ratio)) * 100 : 0
  return (
    <span className={`dui-kpicard__visual dui-kpicard__share${known ? '' : ' dui-kpicard__share--none'}`} role="img" aria-label={known ? label : `${label}: veri yok`}>
      {known && <span className="dui-kpicard__sharefill" style={{ width: `${w.toFixed(1)}%` }} />}
    </span>
  )
}

export function KpiCard(props: KpiCardProps & { toneAllowed?: boolean }) {
  const { label } = props
  if (props.state === 'kilitli') {
    return (
      <article className="dui-kpicard dui-kpicard--kilitli" data-state="kilitli" aria-label={`${label}: kilitli`} data-testid={`kpi-${props.id}`}>
        {props.lock}
      </article>
    )
  }
  if (props.state === 'veri-yok') {
    return (
      <article className="dui-kpicard dui-kpicard--veriyok" data-state="veri-yok" aria-label={`${label}: veri yok`} data-testid={`kpi-${props.id}`}>
        <span className="dui-kpicard__label">{label}</span>
        <span className="dui-kpicard__row">
          <NoData />
        </span>
        <span className="dui-kpicard__ctx">{props.reason}</span>
      </article>
    )
  }
  const { value, unit, context, visual, filter, loading } = props
  const critical = !!props.critical && props.toneAllowed !== false && value !== null
  // ton: kritik → tehlike; değilse çağıranın tonu (veri yoksa / şerit tavanı dolduysa renksiz)
  const ton: VurguTon | null = value === null || props.toneAllowed === false ? null : critical ? 'tehlike' : (props.tone ?? null)
  // bağlam yalnız istisnada görünür (kritik kart); diğer hâlde (i) içinde — metin aynen
  const hasCtx = context !== undefined && context !== null && context !== false && context !== ''
  const ctxGorunur = hasCtx && critical
  const ctxBilgi = hasCtx && !ctxGorunur && !loading
  const cls = [
    'dui-kpicard',
    critical ? 'dui-kpicard--kritik' : '',
    ton ? `dui-kpicard--ton-${ton}` : '',
    filter ? 'dui-kpicard--suzer' : '',
    filter?.active ? 'dui-kpicard--etkin' : '',
    value === null && !loading ? 'dui-kpicard--veriyok' : '',
  ]
    .filter(Boolean)
    .join(' ')
  const state = loading ? 'yukleniyor' : value === null ? 'veri-yok' : filter?.active ? 'etkin' : critical ? 'kritik' : visual ? visual.kind : 'bilgi'
  const body = (
    <>
      <span className="dui-kpicard__label">
        <span className="dui-kpicard__labeltext" title={label}>
          {label}
        </span>
        {filter && (
          <span className="dui-kpicard__filtericon" title={filter.hint ?? 'tabloyu süzer'} aria-hidden="true">
            <Icon name={filter.active ? 'x' : 'filter'} size={13} />
          </span>
        )}
      </span>
      {loading ? (
        <Skeleton height={22} width="60%" label={`${label} yükleniyor`} />
      ) : (
        <span className="dui-kpicard__row">
          {value === null ? (
            <NoData />
          ) : (
            <>
              {ton && (
                <span className="dui-kpicard__isaret" data-ton={ton}>
                  <Icon name={VURGU_ISARET[ton].icon} size={14} strokeWidth={2.2} label={VURGU_ISARET[ton].kelime} />
                </span>
              )}
              <span className="dui-kpicard__value dui-num">{value}</span>
              <span className="dui-kpicard__unit">{unit}</span>
            </>
          )}
          {value !== null && visual?.kind === 'trend' && <Trend values={visual.values} label={visual.label} />}
          {value !== null && visual?.kind === 'share' && <Share ratio={visual.ratio} label={visual.label} />}
        </span>
      )}
      <span className="dui-kpicard__ctx">{ctxGorunur ? context : null}</span>
    </>
  )
  const info = ctxBilgi ? (
    <Bilgi label={`${label}: açıklama`} title={label} align="end" testId={`kpi-${props.id}-bilgi`}>
      <p className="dui-kpicard__ctxtext">{context}</p>
    </Bilgi>
  ) : null
  const sar = (card: ReactNode) =>
    info ? (
      <div className="dui-kpicard-w">
        {card}
        {info}
      </div>
    ) : (
      card
    )
  if (filter && value !== null && !loading)
    return sar(
      <button
        type="button"
        className={cls}
        data-state={state}
        aria-pressed={filter.active}
        aria-label={`${label}: ${value} ${unit}${filter.active ? ' — süzgeç etkin, kaldırmak için tıklayın' : ` — ${filter.hint ?? 'tabloyu süzer'}`}`}
        onClick={filter.onToggle}
        data-testid={`kpi-${props.id}`}
      >
        {body}
      </button>,
    )
  return sar(
    <article className={cls} data-state={state} aria-label={label} data-testid={`kpi-${props.id}`}>
      {body}
    </article>,
  )
}

/** Şerit: kart sırası çağıranındır (hacim → kapsam/pay → kritik → kilitli). İlk iki kritik kart ton alır (K6). */
export function KpiStrip({ cards, label = 'Göstergeler' }: { cards: readonly KpiCardProps[]; label?: string }) {
  let kritik = 0
  return (
    <section className="dui-kpistrip" aria-label={label} data-testid="kpi-serit">
      {cards.map((c) => {
        const tonlu = c.state !== 'kilitli' && c.state !== 'veri-yok' && (!!c.critical || !!c.tone) && c.value !== null
        const allowed = tonlu ? ++kritik <= KRITIK_TAVAN : true
        return <KpiCard key={c.id} {...c} toneAllowed={allowed} />
      })}
    </section>
  )
}
