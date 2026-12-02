import type { ReactNode } from 'react'
import { Bilgi } from './Bilgi'
import { EntityLink } from './Controls'
import { Icon } from './Icon'
import { NoData } from './StatusBadge'
import { fmtInt } from './format'

/**
 * Bölüm başlığı (Mesaj 25): ad + sayı (mono) + (i). Sayı gerçek sayıdır ya da hazır düğüm ("5 / 200");
 * verilmezse yazılmaz. (i) tanım/dayanak içindir; satırlarda tekrar edilmez.
 */
export function SectionHead({
  title,
  count,
  info,
  infoLabel,
  actions,
  id,
}: {
  title: ReactNode
  count?: number | ReactNode | null
  info?: ReactNode
  /** (i) düğmesinin erişilebilir adı; verilmezse "<ad>: açıklama" */
  infoLabel?: string
  /** sağda eylemler (ör. süzgeç, "Tümü") */
  actions?: ReactNode
  id?: string
}) {
  const ad = typeof title === 'string' ? title : 'Bölüm'
  return (
    <div className="dui-shead">
      <h3 className="dui-shead__title" id={id}>
        <span>{title}</span>
        {count !== undefined && count !== null && <span className="dui-shead__count dui-num">{typeof count === 'number' ? fmtInt(count) : count}</span>}
      </h3>
      {info && (
        <Bilgi label={infoLabel ?? `${ad}: açıklama`} title={title}>
          {info}
        </Bilgi>
      )}
      {actions && <span className="dui-shead__actions">{actions}</span>}
    </div>
  )
}

/**
 * Kaynak satırı (Mesaj 25 bölge 5): veri kümesi · dosya (Yükleme çekmecesine bağlantı) · tarih · (i).
 * Dosya bilinmiyorsa "veri yok" — ad uydurulmaz.
 */
export function SourceLine({
  label,
  file,
  onOpenFile,
  date,
  info,
}: {
  label?: ReactNode
  file: string | null | undefined
  /** dosyaya tıklayınca (ör. Yükleme çekmecesini aç) */
  onOpenFile?: () => void
  date?: string | null
  info?: ReactNode
}) {
  return (
    <div className="dui-source">
      <Icon name="database" size={13} />
      <span className="dui-source__text">
        {label && <>{label} · </>}
        {file ? onOpenFile ? <EntityLink onOpen={onOpenFile}>{file}</EntityLink> : <span>{file}</span> : <NoData />}
        {date && (
          <>
            {' · '}
            <span className="dui-num">{date}</span>
          </>
        )}
      </span>
      {info && (
        <Bilgi label="Kaynak: açıklama" title="Kaynak" align="end">
          {info}
        </Bilgi>
      )}
    </div>
  )
}

export interface SekmeDiziniOgesi {
  key: string
  label: string
  /** içindekiler: sekmenin sorusu / bölümleri (tek satır, sığmazsa "…") */
  desc?: string
  /** sayı rozeti; null/undefined = yazılmaz (0 uydurulmaz) */
  count?: number | null
}

/**
 * "Sekmelerde" dizini (Mesaj 25 K3, Özet'in altında): her satır ad · içindekiler · sayı · ›; tıklayınca o sekme açılır.
 * Satır düğmedir (Tab ile gelinir, Enter/Space açar), dokunma hedefi ≥44 px.
 */
export function SekmeDizini({ items, onOpen, title = 'Sekmelerde' }: { items: readonly SekmeDiziniOgesi[]; onOpen: (key: string) => void; title?: ReactNode }) {
  if (items.length === 0) return null
  return (
    <section className="dui-sdizin">
      <SectionHead title={title} />
      <ul className="dui-sdizin__list">
        {items.map((t) => (
          <li key={t.key}>
            <button type="button" className="dui-sdizin__row" onClick={() => onOpen(t.key)} title={t.desc}>
              <b className="dui-sdizin__ad">{t.label}</b>
              <span className="dui-sdizin__desc">{t.desc}</span>
              <span className="dui-sdizin__sayi">{t.count === null || t.count === undefined ? null : <span className="dui-num">{fmtInt(t.count)}</span>}</span>
              <Icon name="chevron-right" size={14} />
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
