/**
 * Tesis çekmecesine bağlantı ve tesisin liste adresleri. Ayrı dosya: karşılaştırma, kırılım hücresi ve Ayarlar çekmece
 * gövdesini yüklemeden bağlanır (döngü yok). Bağlantıyı gösterip göstermemek çağıranın işi: kapı kapalıyken çizilmez.
 */
import type { ReactNode } from 'react'
import { TESIS_ALANI } from '../shell/filters'
import { formatF } from '../shell/suzgec'
import { EntityLink } from '../ui'
import { useDrawerStack } from './drawerState'

/** Karışık başlık etiketi sunucunun (`tesis_baslik_etiket_sql`); Siparişler tablo filtresi bu sütunda süzer. */
const KARISIK_TF = 'tesis:esit:Karışık'

/** Tek tesisin süzgeç değeri (`?f=`): liste uçları ve liste sayfaları aynı biçimi okur. */
export const tesisSuzgeci = (id: number): string => formatF({ alan: TESIS_ALANI, degerler: [String(id)], bos: false })

/**
 * Karışık siparişlerin Siparişler adresi. Tablo filtresi tek başına TÜM karışık siparişleri getirir; `karisik.siparis` ise seçili
 * tesislerde kalemi olanları sayar. Sayı tutsun diye seçili tesisler de süzgece girer.
 */
export function karisikAdresi(ids: readonly number[], yil: number | null, firma: number | null): string {
  const n = new URLSearchParams()
  if (firma !== null) n.set('firma', String(firma))
  if (yil !== null) n.set('yil', String(yil))
  n.append('f', formatF({ alan: TESIS_ALANI, degerler: ids.map(String), bos: false }))
  n.append('tf', KARISIK_TF)
  return `?${n.toString()}`
}

export function TesisBaglantisi({ id, children, title }: { id: number; children: ReactNode; title?: string }) {
  const { open } = useDrawerStack()
  return (
    <EntityLink onOpen={() => open({ kind: 'tesis', id })} title={title}>
      {children}
    </EntityLink>
  )
}
