import { useEffect, useRef, useState, type InputHTMLAttributes, type ReactNode, type Ref, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react'
import { Icon, type IconName } from './Icon'

/**
 * Form seti (ds-bilesenler · Form): görünür etiketli alan, seçim kutusu, onay kutusu, çok satırlı metin,
 * kural listesi. İş alanı bilmez; metinler çağırandan gelir.
 */

/** Görünür etiket + denetim + ipucu/hata. Etiket denetimi SARAR (erişilebilir ad otomatik). */
export function Field({
  label,
  aside,
  hint,
  error,
  children,
}: {
  label: ReactNode
  /** etiket satırının sağı (ör. "Şifremi unuttum") */
  aside?: ReactNode
  hint?: ReactNode
  error?: ReactNode
  children: ReactNode
}) {
  return (
    <div className="dui-field">
      <label className="dui-field__label-wrap">
        <span className="dui-field__label">{label}</span>
        {children}
      </label>
      {aside && <span className="dui-field__aside">{aside}</span>}
      {hint && <span className="dui-field__hint">{hint}</span>}
      {error && (
        <span className="dui-field__error" role="alert">
          <Icon name="circle-x" size={14} />
          {error}
        </span>
      )}
    </div>
  )
}

export function TextInput({ inputRef, className, ...rest }: InputHTMLAttributes<HTMLInputElement> & { inputRef?: Ref<HTMLInputElement> }) {
  return <input ref={inputRef} className={['dui-textinput', className ?? ''].join(' ').trim()} {...rest} />
}

/**
 * Yerinde düzenlenen tek satır metin (ör. sayfa satırındaki ad): görünümde düğme (metnin kendisi), tıklayınca giriş
 * kutusu. Enter kaydeder (kırpılmış, boş değilse; boşsa kutu açık kalır ve geçersiz işaretlenir), Esc vazgeçer, odak
 * dışarı çıkınca geçerli değer kaydedilir, boşsa vazgeçilir. Uzunluk sınırı çağırandan. Metinler çağırandan gelir.
 */
export function InlineEdit({
  value,
  onCommit,
  label,
  maxLength,
  hint = 'düzenlemek için tıklayın',
}: {
  value: string
  onCommit: (v: string) => void
  /** giriş kutusunun erişilebilir adı */
  label: string
  maxLength?: number
  hint?: string
}) {
  const [taslak, setTaslak] = useState<string | null>(null)
  const [bosHata, setBosHata] = useState(false)
  const kutu = useRef<HTMLInputElement>(null)
  const dugme = useRef<HTMLButtonElement>(null)
  const geriOdak = useRef(false)
  const kapandi = useRef(false) // Enter/Esc sonrası kutu kalkarken gelen odak kaybı ikinci kez işlenmez
  const acik = taslak !== null
  useEffect(() => {
    if (acik) {
      kutu.current?.focus()
      kutu.current?.select()
    } else if (geriOdak.current) {
      geriOdak.current = false
      dugme.current?.focus()
    }
  }, [acik])
  function ac() {
    kapandi.current = false
    setTaslak(value)
  }
  function kapat(odak: boolean) {
    kapandi.current = true
    geriOdak.current = odak
    setBosHata(false)
    setTaslak(null)
  }
  function kaydet(odak: boolean) {
    const v = (taslak ?? '').trim()
    if (!v) {
      if (odak) setBosHata(true)
      else kapat(false)
      return
    }
    if (v !== value) onCommit(v)
    kapat(odak)
  }
  if (!acik) {
    return (
      <button ref={dugme} type="button" className="dui-inlineedit" title={`${value} · ${hint}`} onClick={ac}>
        {value}
      </button>
    )
  }
  return (
    <input
      ref={kutu}
      className="dui-inlineedit__input"
      value={taslak}
      maxLength={maxLength}
      aria-label={label}
      aria-invalid={bosHata || undefined}
      onChange={(e) => {
        setBosHata(false)
        setTaslak(e.currentTarget.value)
      }}
      onKeyDown={(e) => {
        if (e.key === 'Enter') {
          e.preventDefault()
          kaydet(true)
        } else if (e.key === 'Escape') {
          e.preventDefault()
          e.stopPropagation()
          kapat(true)
        }
      }}
      onBlur={() => {
        if (!kapandi.current) kaydet(false)
      }}
    />
  )
}

export function TextArea({ className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={['dui-textarea', className ?? ''].join(' ').trim()} {...rest} />
}

export interface SelectOption {
  value: string
  label: string
  disabled?: boolean
}

/** Yerel seçim kutusu (klavye/ekran okuyucu davranışı tarayıcının). Tabloda `aria-label` verilir. */
export function Select({
  options,
  className,
  dashed,
  ...rest
}: SelectHTMLAttributes<HTMLSelectElement> & { options: SelectOption[]; /** kesikli kenar: "eşlenmedi / serbest" gibi pasif seçim */ dashed?: boolean }) {
  return (
    <span className={['dui-select', dashed ? 'dui-select--dashed' : '', className ?? ''].join(' ').trim()}>
      <select {...rest}>
        {options.map((o) => (
          <option key={o.value} value={o.value} disabled={o.disabled}>
            {o.label}
          </option>
        ))}
      </select>
      <Icon name="chevron-down" size={14} className="dui-select__caret" />
    </span>
  )
}

export function Checkbox({
  label,
  hint,
  className,
  ...rest
}: Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> & { label: ReactNode; hint?: ReactNode }) {
  return (
    <label className={['dui-check', className ?? ''].join(' ').trim()}>
      <input type="checkbox" {...rest} />
      <span className="dui-check__text">
        {label}
        {hint && <span className="dui-check__hint">{hint}</span>}
      </span>
    </label>
  )
}

export interface Rule {
  label: string
  ok: boolean
}

/** Canlı kural listesi: renk tek başına anlam taşımaz — sağlanan kural onay simgesi, sağlanmayan boş daire. */
export function RuleList({ rules, label }: { rules: Rule[]; label: string }) {
  return (
    <ul className="dui-rules" aria-label={label}>
      {rules.map((r) => (
        <li key={r.label} className={r.ok ? 'dui-rules__item dui-rules__item--ok' : 'dui-rules__item'} data-ok={r.ok}>
          <Icon name={r.ok ? 'check' : 'circle'} size={14} />
          {r.label}
          <span className="dui-sr">{r.ok ? ' — sağlandı' : ' — sağlanmadı'}</span>
        </li>
      ))}
    </ul>
  )
}

export interface Choice<V extends string> {
  value: V
  label: string
  hint?: string
  icon?: IconName
  /** Tur 63-H: kapalı seçenek GİZLENMEZ — kilit ikonu + nedeni ipucunda; seçilemez */
  kilit?: string | null
}

/**
 * Seçim kartları (radyo grubu, iki sütun): ikon · ad · kısa ipucu. Segmented'in geniş hâli — seçenek başına açıklama
 * gerektiğinde. Seçili kart vurgu kenarı alır; klavyede Tab + Boşluk/Enter (yerel düğme).
 */
export function ChoiceGrid<V extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string
  options: Choice<V>[]
  value: V
  onChange: (v: V) => void
}) {
  return (
    <div className="dui-choice" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={o.value === value}
          className={o.value === value ? 'dui-choice__opt dui-choice__opt--on' : 'dui-choice__opt'}
          disabled={!!o.kilit}
          title={o.kilit ?? undefined}
          onClick={() => onChange(o.value)}
        >
          {o.icon && <Icon name={o.icon} size={16} />}
          <span className="dui-choice__label">
            {o.label}
            {o.kilit && (
              <>
                {' '}
                <Icon name="lock" size={12} />
              </>
            )}
          </span>
          {(o.kilit || o.hint) && <span className="dui-choice__hint">{o.kilit ?? o.hint}</span>}
        </button>
      ))}
    </div>
  )
}
