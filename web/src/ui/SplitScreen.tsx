import type { ReactNode } from 'react'
import { Icon, type IconName } from './Icon'

/**
 * İki panelli tam ekran (ds-bilesenler · giriş kalıbı): solda marka + tek cümle, sağda form.
 * Aynı kalıp her panonun giriş ekranında kullanılır; yalnız `product` ve `sentence` değişir.
 */
export function SplitScreen({
  brand,
  product,
  sentence,
  sub,
  foot,
  corner,
  children,
}: {
  brand: string
  product: string
  sentence: ReactNode
  sub?: ReactNode
  foot?: ReactNode
  /** sağ alt köşedeki küçük tek satır (ör. imza); telefonda formun altında akar, çakışmaz */
  corner?: ReactNode
  children: ReactNode
}) {
  return (
    <main className="dui-split">
      <section className="dui-split__aside" aria-label={`${brand} · ${product}`}>
        <span className="dui-brand">
          <Icon name="route" size={18} />
          <span className="dui-brand__name">{brand}</span>
          <span className="dui-brand__sub">
            <span className="dui-brand__sep">· </span>
            {product}
          </span>
        </span>
        <div className="dui-split__pitch">
          <p className="dui-split__sentence">{sentence}</p>
          {sub && <p className="dui-split__sub">{sub}</p>}
        </div>
        {foot && <p className="dui-split__foot">{foot}</p>}
      </section>
      <section className="dui-split__main">
        {children}
        {corner && <div className="dui-split__corner">{corner}</div>}
      </section>
    </main>
  )
}

/** Ortalanmış tek kart ekranı (ör. zorunlu şifre değiştirme kapısı): üst şerit + kart. */
export function GateScreen({ brand, product, bar, children }: { brand: string; product: string; bar?: ReactNode; children: ReactNode }) {
  return (
    <main className="dui-gate">
      <header className="dui-gate__bar">
        <span className="dui-brand">
          <Icon name="route" size={18} />
          <span className="dui-brand__name">{brand}</span>
          <span className="dui-brand__sub">
            <span className="dui-brand__sep">· </span>
            {product}
          </span>
        </span>
        {bar && <span className="dui-gate__end">{bar}</span>}
      </header>
      <div className="dui-gate__body">{children}</div>
    </main>
  )
}

/**
 * Tur 94-C — karşılama ekranı (ilk açılış): ortalanmış tek sütun (en çok 1040 px) · marka satırı · büyük başlık · form
 * kartı (çocuk `<form>`); altta tek satırlık alt bilgi: ortada `foot` (varsa şeritli çubuk), sağda `corner`.
 * Telefonda (≤767) zemin yüzey rengi, form kartsız tam genişlik.
 */
export function WelcomeScreen({
  brand,
  product,
  title,
  titleId,
  foot,
  corner,
  children,
}: {
  brand: string
  product: string
  title: ReactNode
  titleId?: string
  foot?: ReactNode
  corner?: ReactNode
  children: ReactNode
}) {
  return (
    <div className={foot ? 'dui-welcome dui-welcome--bar' : 'dui-welcome'}>
      <main className="dui-welcome__main">
        <div className="dui-welcome__col">
          <span className="dui-brand">
            <Icon name="route" size={18} />
            <span className="dui-brand__name">{brand}</span>
            <span className="dui-brand__sub">
              <span className="dui-brand__sep">· </span>
              {product}
            </span>
          </span>
          <h1 className="dui-welcome__title" id={titleId}>
            {title}
          </h1>
          {children}
        </div>
      </main>
      <footer className="dui-welcome__foot">
        <span />
        {foot ? <div className="dui-welcome__center">{foot}</div> : <span />}
        <span className="dui-welcome__corner">{corner}</span>
      </footer>
    </div>
  )
}

/**
 * Tur 94-C — büyük seçim kartı (tek seçimli radyo grubu; `PickGroup` içinde): simge · başlık · radyo, altında süs
 * önizleme (`preview`, aria-hidden). Seçili kart vurgu zemini + vurgu kenarı.
 */
export function PickOption({
  name,
  value,
  checked,
  onChange,
  icon,
  title,
  preview,
}: {
  name: string
  value: string
  checked: boolean
  onChange: (value: string) => void
  icon: IconName
  title: ReactNode
  preview?: ReactNode
}) {
  return (
    <label className={checked ? 'dui-pick__opt dui-pick__opt--on' : 'dui-pick__opt'}>
      <span className="dui-pick__icon">
        <Icon name={icon} size={20} />
      </span>
      <span className="dui-pick__title">{title}</span>
      <input className="dui-pick__radio" type="radio" name={name} value={value} checked={checked} onChange={() => onChange(value)} />
      {preview && (
        <span className="dui-pick__preview" aria-hidden="true">
          {preview}
        </span>
      )}
    </label>
  )
}

export function PickGroup({ legend, children }: { legend: ReactNode; children: ReactNode }) {
  return (
    <fieldset className="dui-pick">
      <legend className="dui-pick__legend">{legend}</legend>
      <div className="dui-pick__grid">{children}</div>
    </fieldset>
  )
}
