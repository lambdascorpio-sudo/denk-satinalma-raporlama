import { createContext, useContext, useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Icon } from './Icon'
import { MQ_PHONE, useMedia } from './useMedia'

/**
 * Denk UI 1.3 önerisi — gelişmiş süzgeç parçaları (mesaj5/mesaj7 filtre-gelismis). İş alanı BİLMEZ:
 * alanlar, değerler, sayılar ve cümleler çağırandan gelir. Kurallar tasarımdan:
 * - her alan tek çip; alan içinde çoklu seçim; "(boş)" ayrı kova, sayısı 0 olsa da görünür;
 * - değer çubuğu gerçek oranı gösterir, küçük değer en az 1 px ve sayısıyla;
 * - masaüstünde tetikleyicinin altında açılır kutu, telefonda alttan sayfa (başparmak erişimi).
 */

// ── Kapsam notu: aktif süzgeçlerin tek cümlesi (her KPI ve dayanak bunu adlandırır) ────────────────
export interface ScopeNote {
  /** "Alan A = X · Alan B = Y" */
  text: string
}
const ScopeCtx = createContext<ScopeNote | null>(null)

export function ScopeNoteProvider({ note, children }: { note: ScopeNote | null; children: ReactNode }) {
  return <ScopeCtx.Provider value={note}>{children}</ScopeCtx.Provider>
}

export function useScopeNote(): ScopeNote | null {
  return useContext(ScopeCtx)
}

// ── Açılır kutu / alttan sayfa ───────────────────────────────────────────────────────────────────
export function FacetSheet({
  open,
  title,
  onClose,
  children,
  footer,
  wide,
}: {
  open: boolean
  title: ReactNode
  onClose: () => void
  children: ReactNode
  footer?: ReactNode
  /** masaüstünde geniş kutu (üç sütunlu panel); telefonda etkisiz */
  wide?: boolean
}) {
  const id = useId()
  const ref = useRef<HTMLDivElement>(null)
  const phone = useMedia(MQ_PHONE)

  useEffect(() => {
    if (!open) return
    ref.current?.focus()
    function onKey(e: KeyboardEvent) {
      if (e.key !== 'Escape') return
      e.preventDefault()
      e.stopPropagation()
      onClose()
    }
    function onDown(e: MouseEvent) {
      const t = e.target as Node
      if (ref.current && !ref.current.contains(t) && !(t instanceof Element && t.closest('[data-facet-trigger]'))) onClose()
    }
    document.addEventListener('keydown', onKey, true)
    document.addEventListener('mousedown', onDown)
    return () => {
      document.removeEventListener('keydown', onKey, true)
      document.removeEventListener('mousedown', onDown)
    }
  }, [open, onClose])

  if (!open) return null
  // Tur 90-E (gerçek telefon: "Uygula tuşunu göremedim"): telefonda alt sayfa ve perde gövdeye çizilir. Yerinde çizilince
  // yapışık üst çubuğun yığın bağlamında (z-index: 20) kalıyor, kendi z-index'i alt menüyü (30) geçemiyordu: alt menü
  // altbilgideki Uygula/Vazgeç düğmelerinin üstüne biniyor, dokunuş menüye gidiyordu. Masaüstü kutusu çapasında kalır.
  const icerik = (
    <>
      {phone && <div className="dui-facet__scrim" aria-hidden="true" />}
      <div
        ref={ref}
        role="dialog"
        aria-modal={phone ? true : undefined}
        aria-labelledby={`${id}-t`}
        tabIndex={-1}
        className={phone ? 'dui-facet dui-facet--sheet' : wide ? 'dui-facet dui-facet--wide' : 'dui-facet'}
      >
        <div className="dui-facet__head">
          <span id={`${id}-t`} className="dui-facet__title">
            {title}
          </span>
          <button type="button" className="dui-pop__close" aria-label="Kapat" onClick={onClose}>
            <Icon name="x" />
          </button>
        </div>
        <div className="dui-facet__body">{children}</div>
        {footer && <div className="dui-facet__foot">{footer}</div>}
      </div>
    </>
  )
  return phone && typeof document !== 'undefined' ? createPortal(icerik, document.body) : icerik
}

// ── Alan listesi ─────────────────────────────────────────────────────────────────────────────────
export interface FacetField {
  key: string
  label: string
  /** "2 değer · %100 dolu" */
  meta: string
  group: string
  /** zaten süzgeçte */
  active?: boolean
  /** türün küçük işareti (ör. "≡", "Aa", "#", "31") — ekran okuyucuya gizli */
  mark?: string
  /** şu an sağda açık olan alan (üç sütunlu panel) */
  current?: boolean
}

export function FacetFieldList({
  fields,
  groups,
  searchLabel = 'Alan ara',
  countText,
  footnote,
  ust,
  onPick,
}: {
  fields: FacetField[]
  groups: { key: string; title: string }[]
  searchLabel?: string
  /** "7 alan" */
  countText?: string
  footnote?: ReactNode
  /** aramanın HEMEN altında (Tur 58: arama hep en üstte, kişi bandı gibi notlar altına) */
  ust?: ReactNode
  onPick: (key: string) => void
}) {
  const [q, setQ] = useState('')
  const norm = (s: string) => s.toLocaleLowerCase('tr-TR')
  const shown = useMemo(() => fields.filter((f) => !q || norm(f.label).includes(norm(q)) || norm(f.key).includes(norm(q))), [fields, q])
  return (
    <div className="dui-facet__fields">
      <label className="dui-facet__search">
        <Icon name="search" />
        <input type="search" value={q} placeholder={searchLabel} aria-label={searchLabel} onChange={(e) => setQ(e.target.value)} />
        {countText && <span className="dui-facet__count dui-num">{countText}</span>}
      </label>
      {ust}
      {groups.map((g) => {
        const list = shown.filter((f) => f.group === g.key)
        if (!list.length) return null
        return (
          <section key={g.key} className="dui-facet__group" aria-label={g.title}>
            <h4 className="dui-facet__group-title">{g.title}</h4>
            <ul>
              {list.map((f) => (
                <li key={f.key}>
                  <button
                    type="button"
                    className={f.current ? 'dui-facet__field dui-facet__field--current' : 'dui-facet__field'}
                    aria-pressed={f.active ? true : undefined}
                    aria-current={f.current ? true : undefined}
                    onClick={() => onPick(f.key)}
                  >
                    {/* Tur 56: TEK satır, sola yaslı — [açma oku] [tür işareti] [alan adı …] [sağda meta] */}
                    <Icon name="chevron-right" className="dui-muted-icon dui-facet__ok" />
                    {f.mark !== undefined && (
                      <span className="dui-facet__mark dui-num" aria-hidden="true">
                        {f.mark}
                      </span>
                    )}
                    {/* Tur 58: ad + meta TEK satırda (daha çok alan görünür); sığmazsa önce meta kısalır, ad korunur */}
                    <span className="dui-facet__field-metin">
                      <span className="dui-facet__field-label" title={f.label}>
                        {f.label}
                      </span>
                      <span className="dui-facet__field-meta dui-num">{f.meta}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )
      })}
      {shown.length === 0 && <p className="dui-facet__note">Aramaya uyan alan yok.</p>}
      {footnote && <p className="dui-facet__note">{footnote}</p>}
    </div>
  )
}

// ── Değer seçici ─────────────────────────────────────────────────────────────────────────────────
export interface FacetValue {
  key: string
  label: string
  /** ham kod (etiketten farklıysa küçük gösterilir) */
  code?: string
  count: number
  /** 0–1; payda yoksa null */
  share: number | null
}

export function FacetValuePicker({
  subtitle,
  values,
  empty,
  selected,
  emptySelected,
  onToggle,
  onToggleEmpty,
  notes,
  truncatedNote,
  onBack,
  backLabel = 'Alanlar',
  onExclude,
  excludeLabel = 'hariç',
  excluded,
}: {
  subtitle?: ReactNode
  values: FacetValue[]
  /** "(boş)" kovası — her zaman görünür; `zeroHint`: sayısı 0 iken ipucunun yerine (ör. "bu dönemde boş yok") */
  empty: { label: string; hint?: string; zeroHint?: string; count: number; share: number | null }
  selected: ReadonlySet<string>
  emptySelected: boolean
  onToggle: (key: string) => void
  onToggleEmpty: () => void
  notes?: ReactNode[]
  truncatedNote?: ReactNode
  onBack?: () => void
  backLabel?: string
  /** verilirse her değerin yanında ikinci düğme ("hariç") — telefonda koşulu değiştirmeden dışarıda bırakma */
  onExclude?: (key: string) => void
  excludeLabel?: string
  /** hariç tutulan değerler (düğme basılı görünür) */
  excluded?: ReadonlySet<string>
}) {
  const [q, setQ] = useState('')
  const norm = (s: string) => s.toLocaleLowerCase('tr-TR')
  const eslesen = q ? values.filter((v) => norm(v.label).includes(norm(q)) || norm(v.code ?? '').includes(norm(q))) : values
  // seçilenler hep üstte (aramada da): uzun listede seçim kaybolmaz
  const isaretli = (v: FacetValue) => selected.has(v.key) || (excluded?.has(v.key) ?? false)
  const shown = [...eslesen.filter(isaretli), ...eslesen.filter((v) => !isaretli(v))]
  const many = values.length > 12
  const bar = (share: number | null, count: number) => (
    <span className="dui-facet__bar" aria-hidden="true">
      <span style={{ width: share === null || count === 0 ? 0 : `max(1px, ${(Math.max(0, Math.min(1, share)) * 100).toFixed(2)}%)` }} />
    </span>
  )
  const bosIpucu = empty.count === 0 && empty.zeroHint ? empty.zeroHint : empty.hint
  return (
    <div className="dui-facet__values">
      {onBack && (
        <button type="button" className="dui-facet__back" onClick={onBack}>
          <Icon name="chevron-left" /> {backLabel}
        </button>
      )}
      {subtitle && <p className="dui-facet__sub">{subtitle}</p>}
      {many && (
        <label className="dui-facet__search">
          <Icon name="search" />
          <input type="search" value={q} placeholder="Değer ara" aria-label="Değer ara" onChange={(e) => setQ(e.target.value)} />
          {q && <span className="dui-facet__count dui-num">{`${eslesen.length.toLocaleString('tr-TR')} eşleşme`}</span>}
        </label>
      )}
      <ul className="dui-facet__list">
        {shown.map((v) => (
          <li key={v.key} className={onExclude ? 'dui-facet__row--ex' : undefined}>
            <label className="dui-facet__value">
              <input type="checkbox" checked={selected.has(v.key)} onChange={() => onToggle(v.key)} />
              <span className="dui-facet__value-label">
                {v.label}
                {v.code && v.code !== v.label && <span className="dui-facet__code dui-num">{v.code}</span>}
              </span>
              <span className="dui-facet__value-n dui-num">{v.count.toLocaleString('tr-TR')}</span>
              {bar(v.share, v.count)}
            </label>
            {onExclude && (
              <button
                type="button"
                className="dui-facet__ex"
                aria-pressed={excluded?.has(v.key) ? true : false}
                aria-label={`${v.label} ${excludeLabel}`}
                onClick={() => onExclude(v.key)}
              >
                {excludeLabel}
              </button>
            )}
          </li>
        ))}
        <li className="dui-facet__empty-row">
          <label className="dui-facet__value">
            <input type="checkbox" checked={emptySelected} onChange={onToggleEmpty} />
            <span className="dui-facet__value-label">
              {empty.label}
              {bosIpucu && <span className="dui-facet__code">{bosIpucu}</span>}
            </span>
            <span className="dui-facet__value-n dui-num">{empty.count.toLocaleString('tr-TR')}</span>
            {bar(empty.share, empty.count)}
          </label>
        </li>
      </ul>
      {truncatedNote && <p className="dui-facet__note">{truncatedNote}</p>}
      {notes?.map((n, i) => (
        <p key={i} className="dui-facet__note dui-facet__note--warn">
          <Icon name="info" /> {n}
        </p>
      ))}
    </div>
  )
}

// ── Koşul seçici (alan türüne göre koşul düğmeleri; sözlük çağırandan) ──────────────────────────────
export function ConditionList({
  name,
  options,
  selected,
  onPick,
  note,
}: {
  /** erişilebilir grup adı ("Koşul") */
  name: string
  options: { key: string; label: string }[]
  selected: string
  onPick: (key: string) => void
  note?: ReactNode
}) {
  const gid = useId()
  return (
    <div className="dui-facet__cond">
      <h4 className="dui-facet__group-title" id={`${gid}-t`}>
        {name}
      </h4>
      <ul className="dui-facet__cond-list" role="radiogroup" aria-labelledby={`${gid}-t`}>
        {options.map((o) => (
          <li key={o.key}>
            <label className="dui-facet__value dui-facet__value--choice">
              <input type="radio" name={gid} checked={o.key === selected} onChange={() => onPick(o.key)} />
              <span className="dui-facet__value-label">{o.label}</span>
            </label>
          </li>
        ))}
      </ul>
      {note && <p className="dui-facet__note">{note}</p>}
    </div>
  )
}

// ── Kişi bandı: süzgeç şeridinin üstünde dolu vurgu bandı (kim olarak bakılıyor, kaç kayıt) ─────────
export function PersonaBand({
  title,
  who,
  code,
  stats,
  onClose,
  closeLabel = 'Kapat',
}: {
  /** "Benim verilerim" */
  title: string
  /** "Elif Kaya olarak satınalmacı" */
  who: ReactNode
  /** "EKAYA +1" (mono) */
  code?: string
  /** "318 sipariş" — hesaplanırken yer tutucu verilir (eski sayı yok) */
  stats?: ReactNode
  onClose: () => void
  closeLabel?: string
}) {
  return (
    <div className="dui-persona" role="region" aria-label={title} data-testid="kisi-bandi">
      <Icon name="user" size={16} />
      <span className="dui-persona__title">{title}</span>
      <span className="dui-persona__who">{who}</span>
      {code && <span className="dui-persona__code dui-num">{code}</span>}
      {stats && <span className="dui-persona__stats dui-num">{stats}</span>}
      <button type="button" className="dui-persona__close" onClick={onClose} aria-label={`${title}: ${closeLabel}`}>
        <Icon name="x" size={14} /> {closeLabel}
      </button>
    </div>
  )
}

// ── Tek seçim listesi (kapsam bölümleri: "hepsi" + değerler) ─────────────────────────────────────────
export interface FacetChoice {
  key: string
  label: string
  /** ikincil bilgi (ör. kod, sayı) */
  meta?: string
}

/** Tek seçimli liste (radyo): seçim anında uygulanır. Uzun listede arama kutusu çıkar. */
export function FacetChoiceList({
  name,
  options,
  selected,
  onPick,
  onBack,
  backLabel = 'Süzgeç',
  subtitle,
  searchLabel = 'Ara',
}: {
  /** radyo grubunun adı (erişilebilir ad da bu) */
  name: string
  options: FacetChoice[]
  selected: string
  onPick: (key: string) => void
  onBack?: () => void
  backLabel?: string
  subtitle?: ReactNode
  searchLabel?: string
}) {
  const [q, setQ] = useState('')
  const norm = (s: string) => s.toLocaleLowerCase('tr-TR')
  const shown = q ? options.filter((o) => norm(o.label).includes(norm(q)) || norm(o.meta ?? '').includes(norm(q))) : options
  const gid = useId()
  return (
    <div className="dui-facet__values">
      {onBack && (
        <button type="button" className="dui-facet__back" onClick={onBack}>
          <Icon name="chevron-left" /> {backLabel}
        </button>
      )}
      {subtitle && <p className="dui-facet__sub">{subtitle}</p>}
      {options.length > 12 && (
        <label className="dui-facet__search">
          <Icon name="search" />
          <input type="search" value={q} placeholder={searchLabel} aria-label={searchLabel} onChange={(e) => setQ(e.target.value)} />
        </label>
      )}
      <ul className="dui-facet__list" role="radiogroup" aria-label={name}>
        {shown.map((o) => (
          <li key={o.key}>
            <label className="dui-facet__value dui-facet__value--choice">
              <input type="radio" name={gid} checked={o.key === selected} onChange={() => onPick(o.key)} />
              <span className="dui-facet__value-label">{o.label}</span>
              {o.meta && <span className="dui-facet__value-n dui-num">{o.meta}</span>}
            </label>
          </li>
        ))}
      </ul>
      {shown.length === 0 && <p className="dui-facet__note">Aramaya uyan değer yok.</p>}
    </div>
  )
}

// ── Aktif süzgeç çipi ─────────────────────────────────────────────────────────────────────────────
export function DismissChip({
  label,
  value,
  onOpen,
  onRemove,
  broken,
  brokenNote,
  lead,
  count,
  countTitle,
  badge,
  inapplicable,
  inapplicableNote,
}: {
  label: string
  value: ReactNode
  /** etiketten önce küçük işaret (ör. seri renk karesi); ekran okuyucuya gizli olmalı */
  lead?: ReactNode
  onOpen?: () => void
  onRemove: () => void
  /** alan artık yok / kapsam dışı: çizgili, uygulanmadı */
  broken?: boolean
  brokenNote?: string
  /**
   * Çipte kalan sayı (çizgiyle ayrılmış, mono): sayı · `null` hesaplanıyor (dönen simge, eski sayı YOK) · `'hata'` "—".
   * `undefined`: sayı alanı yok.
   */
  count?: number | null | 'hata'
  countTitle?: string
  /** değerden sonra küçük rozet (ör. "kalem") */
  badge?: string
  /** bu sayfa çipi uygulayamaz: kesikli + üstü çizili; sayı yerine "—" */
  inapplicable?: boolean
  inapplicableNote?: string
}) {
  // tam metin ipucunda: çubukta değer "…" ile kısalır (Tur 6 H6)
  const tam = typeof value === 'string' ? `${label}: ${value}` : undefined
  const not = broken ? brokenNote : inapplicable ? inapplicableNote : undefined
  const ipucu = [tam, not].filter(Boolean).join(' — ') || undefined
  const sinif = ['dui-chip', 'dui-chip--active', 'dui-dchip', broken && 'dui-dchip--broken', inapplicable && 'dui-dchip--na'].filter(Boolean).join(' ')
  const sayi = inapplicable || count === 'hata' ? '—' : count
  return (
    <span className={sinif} title={ipucu}>
      <button
        type="button"
        className="dui-dchip__open"
        onClick={onOpen}
        disabled={!onOpen}
        data-facet-trigger=""
        aria-label={typeof value === 'string' ? `${label}: ${value}` : undefined}
      >
        {lead}
        <span className="dui-chip__label">{label}</span>
        <span className="dui-dchip__value">{value}</span>
        {badge && <span className="dui-dchip__badge">{badge}</span>}
      </button>
      {count !== undefined || inapplicable ? (
        <span className="dui-dchip__n dui-num" title={countTitle} data-testid="cip-sayisi">
          {sayi === null ? (
            <>
              <Icon name="loader-circle" size={12} />
              <span className="dui-sr">sayılıyor</span>
            </>
          ) : typeof sayi === 'number' ? (
            sayi.toLocaleString('tr-TR')
          ) : (
            sayi
          )}
        </span>
      ) : null}
      {not && <span className="dui-sr">{not}</span>}
      <button type="button" className="dui-dchip__x" aria-label={`${label} süzgecini kaldır`} onClick={onRemove}>
        <Icon name="x" size={14} />
      </button>
    </span>
  )
}

// ── 0 kayıt: grafik çizilmez, nedeni ve çıkış yolu yazılır ───────────────────────────────────────
export function EmptyResult({
  title,
  reason,
  actions,
}: {
  /** "0 kayıt — süzgeç: …" */
  title: ReactNode
  reason?: ReactNode
  actions: { key: string; label: string; count?: number | null; unit?: string; onClick: () => void }[]
}) {
  return (
    <section className="dui-empty-result" role="status" aria-live="polite">
      <div className="dui-empty-result__hatch" aria-hidden="true" />
      <h2 className="dui-empty-result__title">{title}</h2>
      {reason && <p className="dui-empty-result__reason">{reason}</p>}
      {actions.length > 0 && (
        <ul className="dui-empty-result__actions">
          {actions.map((a) => (
            <li key={a.key}>
              <button type="button" className="dui-btn dui-btn--default" onClick={a.onClick}>
                {a.count !== undefined && a.count !== null
                  ? `${a.label} · ${a.count.toLocaleString('tr-TR')}${a.unit ? ` ${a.unit}` : ''}`
                  : a.label}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
