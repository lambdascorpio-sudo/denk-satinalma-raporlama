import { useRef, type HTMLAttributes, type ReactNode, type RefObject } from 'react'
import { Icon, type IconName } from './Icon'
import { useSigarsaYapis } from './useMedia'

export interface SideNavItem<K extends string> {
  key: K
  label: string
  icon?: IconName
  /** bölümdeki kayıt sayısı; bilinmiyorsa verilmez (0 yazılmaz) */
  count?: number | null
}

/**
 * Bölüm gezinmesi (ds-bilesenler · SideNav): sayfa içi sol sütun, etkin bölüm vurgulu, sayılar mono.
 * Bölüm adları ve sayılar çağırandan gelir.
 */
export function SideNav<K extends string>({
  title,
  items,
  active,
  onChange,
  note,
  label,
}: {
  title: ReactNode
  items: SideNavItem<K>[]
  active: K
  onChange: (k: K) => void
  note?: ReactNode
  label: string
}) {
  return (
    <aside className="dui-sidenav">
      <h1 className="dui-sidenav__title">{title}</h1>
      <nav aria-label={label}>
        <ul className="dui-sidenav__list">
          {items.map((it) => (
            <li key={it.key}>
              <button
                type="button"
                className={it.key === active ? 'dui-sidenav__item dui-sidenav__item--on' : 'dui-sidenav__item'}
                aria-current={it.key === active ? 'page' : undefined}
                onClick={() => onChange(it.key)}
              >
                {it.icon && <Icon name={it.icon} size={16} />}
                <span className="dui-sidenav__label">{it.label}</span>
                {typeof it.count === 'number' && <span className="dui-sidenav__count dui-num">{it.count.toLocaleString('tr-TR')}</span>}
              </button>
            </li>
          ))}
        </ul>
      </nav>
      {note && <p className="dui-sidenav__note">{note}</p>}
    </aside>
  )
}

/** SideNav + içerik yerleşimi. */
export function SideNavLayout({ nav, children }: { nav: ReactNode; children: ReactNode }) {
  return (
    <div className="dui-sidenav-layout">
      {nav}
      <div className="dui-sidenav-layout__main">{children}</div>
    </div>
  )
}

/**
 * Tur 61-A3 (denetim Ş3): yan panel / ray — ekrana sığıyorsa sayfa kaydıkça yerinde kalır (sticky), sığmıyorsa sayfada
 * akar. İç kaydırma kutusu açmaz. `className` panelin kendi düzeni (ör. `dui-stack`, `dui-sidenav-layout__side`).
 * `ogeTuru="aside"` yan bölge (complementary) olarak çizer; `aria-label`, `data-*` gibi öznitelikler öğeye geçer.
 * Tek sütuna düşen dar ekranda `.dui-sidenav-layout__side` kuralı (forms.css) paneli yine akışa (static) alır.
 */
export function YapisikPanel({
  ogeTuru = 'div',
  className,
  testId,
  children,
  ...oznitelik
}: { ogeTuru?: 'div' | 'aside'; className?: string; testId?: string; children: ReactNode } & Omit<
  HTMLAttributes<HTMLElement>,
  'className' | 'children'
>) {
  const ref = useRef<HTMLElement>(null)
  const sigar = useSigarsaYapis(ref)
  const sinif = ['dui-yapisik', sigar ? 'dui-yapisik--sigar' : '', className ?? ''].filter(Boolean).join(' ')
  if (ogeTuru === 'aside')
    return (
      <aside {...oznitelik} ref={ref} className={sinif} data-testid={testId}>
        {children}
      </aside>
    )
  return (
    <div {...oznitelik} ref={ref as RefObject<HTMLDivElement>} className={sinif} data-testid={testId}>
      {children}
    </div>
  )
}
