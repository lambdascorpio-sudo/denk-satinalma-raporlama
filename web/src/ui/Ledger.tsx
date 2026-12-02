import type { ReactNode } from 'react'
import { Icon, type IconName } from './Icon'

export interface LedgerItem {
  key: string
  primary: ReactNode
  secondary?: ReactNode
  value: ReactNode
  onOpen?: () => void
}

/**
 * Defter bölümü (tasarım `ledger`): ikon · başlık · toplam · alt not · satırlar.
 * Toplam yalnız AYNI türdeki kalemlerindir; bölümler arası toplam kurulmaz.
 */
export function LedgerSection({
  icon,
  tone,
  title,
  total,
  sub,
  items,
  children,
}: {
  icon: IconName
  tone: 'danger' | 'warn' | 'good' | 'muted'
  title: ReactNode
  total: ReactNode
  sub?: ReactNode
  items?: LedgerItem[]
  children?: ReactNode
}) {
  return (
    <section className={`dui-ledger dui-ledger--${tone}`}>
      <div className="dui-ledger__head">
        <Icon name={icon} size={18} className="dui-ledger__icon" />
        <h3 className="dui-ledger__title">{title}</h3>
        <span className="dui-ledger__total dui-num">{total}</span>
        {sub && <span className="dui-ledger__sub">{sub}</span>}
      </div>
      {children}
      {items && items.length > 0 && (
        <ul className="dui-ledger__items">
          {items.map((it) => {
            const body = (
              <>
                <span className="dui-ledger__primary">
                  <span>{it.primary}</span>
                  {it.secondary && <span className="dui-ledger__secondary"> · {it.secondary}</span>}
                </span>
                <span className="dui-num dui-ledger__value">{it.value}</span>
                {it.onOpen ? <Icon name="chevron-right" size={14} className="dui-muted-icon" /> : <span />}
              </>
            )
            return (
              <li key={it.key}>
                {it.onOpen ? (
                  <button type="button" className="dui-ledger__row" onClick={it.onOpen}>
                    {body}
                  </button>
                ) : (
                  <div className="dui-ledger__row">{body}</div>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
