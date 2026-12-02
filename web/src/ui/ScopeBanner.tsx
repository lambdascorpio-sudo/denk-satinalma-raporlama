import type { ReactNode } from 'react'
import { Icon, type IconName } from './Icon'

/**
 * Kapsam şeridi (mesaj12 R3): geçici kapsam sayfanın İÇİNDE çizgili zeminli, alt kenarı kalın bir şerit. Adı ve sayısı
 * hep görünür; süzgeçle kesişim notu yazılı; eylemler sağda (ör. kaydet · karşılaştır · kapsamı kaldır).
 * Süzgeç çubuğunun yerini almaz — ikisi birlikte kesişir.
 */
export function ScopeBanner({
  label,
  count,
  name,
  intersectionNote,
  actions,
  icon = 'layers',
}: {
  /** ör. "Seçim" */
  label: string
  /** ör. "42 kayıt" */
  count: ReactNode
  /** kayıtlı adı; yoksa "kaydedilmedi" */
  name?: ReactNode
  intersectionNote?: ReactNode
  actions?: ReactNode
  icon?: IconName
}) {
  return (
    <div className="dui-scope" role="region" aria-label={`${label} kapsamı`} data-testid="kapsam-seridi">
      <Icon name={icon} className="dui-scope__icon" />
      <div className="dui-scope__text">
        <span className="dui-scope__title">
          <strong>
            {label}: <span className="dui-num">{count}</span>
          </strong>
          <span className="dui-scope__name"> · {name ?? 'kaydedilmedi'}</span>
        </span>
        {intersectionNote && (
          <span className="dui-scope__note" data-testid="kapsam-notu">
            {intersectionNote}
          </span>
        )}
      </div>
      {actions && <span className="dui-scope__actions">{actions}</span>}
    </div>
  )
}
