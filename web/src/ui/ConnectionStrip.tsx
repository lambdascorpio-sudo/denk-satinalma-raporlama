import type { ReactNode } from 'react'
import { Icon, type IconName } from './Icon'

export type ConnectionKind = 'cevrimdisi' | 'ag-yok'

/**
 * Bağlantı şeridi (mobil-kurallar §4, mobil-bildirim 5/6): sunucuya ulaşılamadığında her ekranın
 * üstünde, eldeki verinin ESKİ olduğunu açıkça yazar. Metin çağırandan gelir; bileşen iddia üretmez.
 * `cevrimdisi` = cihazda bağlantı yok · `ag-yok` = bağlantı var, sunucu yok.
 */
export function ConnectionStrip({
  kind,
  title,
  detail,
  action,
}: {
  kind: ConnectionKind
  title: ReactNode
  detail?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className={`dui-connstrip dui-connstrip--${kind}`} role="status" data-state={kind} data-testid="baglanti-seridi">
      <Icon name={kind === 'cevrimdisi' ? 'circle-dashed' : 'lock'} size={16} />
      <span className="dui-connstrip__text">
        <strong>{title}</strong>
        {detail && <span className="dui-connstrip__detail">{detail}</span>}
      </span>
      {action && <span className="dui-connstrip__action">{action}</span>}
    </div>
  )
}

export type TopStripTone = 'ters' | 'notr' | 'dikkat'

/**
 * Üst şerit (Denk UI 1.6 — mesaj22): kabuğun en üstünde tek satır durum. `ters` = ters renkli (açık temada koyu,
 * koyu temada açık) — uygulamanın BAŞKA bir kipte olduğunu söyler (ör. önizleme); `notr` = sakin bildirim;
 * `dikkat` = uyarı tonlu, ortalı tek satır (Tur 94-C: gösterilen verinin gerçek olmadığı kip).
 * Metin ve eylem çağırandan gelir; bileşen iş alanı kelimesi bilmez.
 */
export function TopStrip({
  tone,
  icon,
  title,
  detail,
  action,
  testId,
}: {
  tone: TopStripTone
  icon?: IconName
  title: ReactNode
  detail?: ReactNode
  action?: ReactNode
  testId?: string
}) {
  return (
    <div className={`dui-topstrip dui-topstrip--${tone}`} role="status" data-testid={testId}>
      {icon && <Icon name={icon} size={16} />}
      <strong className="dui-topstrip__title">{title}</strong>
      {detail && <span className="dui-topstrip__detail">{detail}</span>}
      {action && <span className="dui-topstrip__action">{action}</span>}
    </div>
  )
}
