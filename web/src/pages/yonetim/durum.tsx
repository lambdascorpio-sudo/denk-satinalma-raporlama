import type { ReactNode } from 'react'
import type { UseQueryResult } from '@tanstack/react-query'
import { errorText } from '../../components/ErrorBox'
import { Button, NoticeCard, Skeleton, TekSatirMetin } from '../../ui'

/** Sorgu durumu (mesaj2 bos-hata-durumlari): yükleniyor iskeleti · hata + Tekrar dene · veri. Eski veri hatada gösterilmez. */
export function QueryBlock<T>({
  query,
  what,
  height = 120,
  children,
}: {
  query: UseQueryResult<T>
  /** "Kullanıcılar" → "Kullanıcılar alınamadı" */
  what: string
  /** iskeletin yaklaşık boyu (px) — tablo iskeletinin satır sayısına çevrilir (px yükseklik verilmez) */
  height?: number
  children: (data: T) => ReactNode
}) {
  // M40 K10: iskelete px yükseklik verilmez — son düzenin biçimi (tablo) satır sayısıyla çizilir (`height` ≈ satır × 44)
  if (query.isPending) return <Skeleton layout="tablo" satir={Math.max(1, Math.round(height / 44) - 1)} label={`${what} yükleniyor`} />
  if (query.isError)
    return (
      <NoticeCard kind="hata" title={`${what} alınamadı`} action={<Button onClick={() => void query.refetch()}>Tekrar dene</Button>}>
        {errorText(query.error)}
      </NoticeCard>
    )
  return <>{children(query.data)}</>
}

/** Bölüm başlığı: başlık · alt bilgi · sağda eylemler. */
export function SecHead({ title, sub, end, id }: { title: ReactNode; sub?: ReactNode; end?: ReactNode; id?: string }) {
  return (
    <header className="dui-sechead">
      <h2 className="dui-sechead__title" id={id}>
        {title}
      </h2>
      {sub && (
        <TekSatirMetin className="dui-sechead__sub" baslik={typeof title === 'string' ? title : 'Açıklama'}>
          {sub}
        </TekSatirMetin>
      )}
      {end && <span className="dui-sechead__end">{end}</span>}
    </header>
  )
}

/** İşlem sonucu satırı (başarı / hata) — ekran okuyucuya duyurulur. */
export function ResultNote({ ok, children }: { ok: boolean; children: ReactNode }) {
  return ok ? (
    <div role="status">
      <NoticeCard kind="gercek-sifir" title={children} />
    </div>
  ) : (
    <NoticeCard kind="hata" title={children} />
  )
}
