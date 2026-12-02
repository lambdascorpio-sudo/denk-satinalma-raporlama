/**
 * Kilit deseni (mesaj9 M12) — ekranların kilitli analizleri için ortak sarmalayıcı. Görünüm `ui/LockedPanel`'da (üç boy);
 * burada yalnız VERİ bağlanır: katalogdaki sütunun ERP örnek alan adları (`/api/capabilities/katalog`, analiz_katalogu.json
 * — "örnek, teyit edin") ve Veri yol haritası bağlantısı. Kilidin NE ZAMAN çizileceği çağıranın kararıdır (davranış aynı).
 * Katalog alınamazsa ya da sütunun ERP adı yoksa kaynak satırı çizilmez (uydurulmaz).
 */
import { ayarYolu } from '../ayarlar/yonlendirme'
import { useContext, type ReactNode } from 'react'
import { Link } from 'react-router'
import { useApiGet } from '../../api/query'
import { MeContext } from '../../auth/MeContext'
import { Icon, LockedPanel, type LockSize, type LockSource } from '../../ui'
import { parseKatalog } from './katalog'
import { VeriKapsamiLink } from './kapsam'

const SISTEMLER = [
  ['logo', 'Logo'],
  ['mikro', 'Mikro'],
  ['canias', 'Canias'],
] as const

/** Katalog sütununun ERP örnek alan adları (boş olanlar atlanır). */
export function useKatalogKaynaklari(sutun: string | null | undefined): LockSource[] {
  const q = useApiGet('/api/capabilities/katalog', undefined, { enabled: !!sutun })
  if (!sutun || !q.data) return []
  const s = parseKatalog(q.data)?.sutunlar.find((c) => c.key === sutun)
  if (!s) return []
  return SISTEMLER.flatMap(([k, ad]) => (s.erp[k] ? [{ system: ad, field: s.erp[k] as string }] : []))
}

/** Veri yol haritası (yalnız yönetici — Ayarlar). Yönetici değilse eski bağlantı: Veri kapsamı "Nasıl içeri aktarılır". */
export function VeriYolBaglantisi({ yedek }: { yedek?: ReactNode }) {
  const me = useContext(MeContext)
  if (me?.role === 'admin')
    return (
      <Link className="dui-link" to={ayarYolu('sistem', 'yol')}>
        Veri yol haritası <Icon name="chevron-right" size={12} />
      </Link>
    )
  return <>{yedek === undefined ? <VeriKapsamiLink>Nasıl içeri aktarılır</VeriKapsamiLink> : yedek}</>
}

/** Katalog sütununa bağlı kilit: gereken sütun · ERP örnek adları · Veri yol haritası. */
export function KatalogKilidi({
  sutun,
  need,
  size,
  title,
  children,
  yedek,
}: {
  /** analiz_katalogu.json sütun anahtarı (ERP örnek adları için); yoksa kaynak satırı çizilmez */
  sutun?: string | null
  need: ReactNode
  size?: LockSize
  title?: ReactNode
  children?: ReactNode
  /** yönetici olmayan kullanıcıda gösterilecek eylem (verilmezse Veri kapsamı bağlantısı; null = eylem yok) */
  yedek?: ReactNode
}) {
  const sources = useKatalogKaynaklari(sutun)
  return (
    <LockedPanel need={need} size={size} title={title} sources={sources} action={<VeriYolBaglantisi yedek={yedek} />}>
      {children}
    </LockedPanel>
  )
}
