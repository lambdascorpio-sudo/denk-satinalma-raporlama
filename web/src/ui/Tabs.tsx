/**
 * Mesaj 40 (Tur 52 P0) — TEK sekme bileşeni (kural D). Sekme = hangi satırlar; nasıl gösterilir = `Segmented`.
 * - `size="md"`: sayfa boyu sekme satırı (sayı kendi biriminde, sağda eylem yuvası `end`).
 * - `size="sm"` (varsayılan): kompakt — çekmece, kart, bölüm içi.
 * - `overflow` (varsayılan açık): sığmayan sekmeler "Daha fazla N" menüsüne iner; açık sekme her zaman görünür.
 *   Ölçü yoksa (ilk çizim, test ortamı) hepsi görünür — ölçüsüz taşma kararı verilmez.
 * Ok tuşları / Home / End görünen sekmelerde gezer (WAI-ARIA tabs). Panel: `size="sm"` → `TabPanel`,
 * `size="md"` → `TabStripPanel` (aynı `idBase`).
 * Eski adlar adaptördür: `TabStrip` (= md, taşma metni "+N"), `OverflowTabs` (= sm, "Diğer N"), çekmecenin `Tabs`'ı
 * artık bu bileşendir. P1+ sayfaları doğrudan `Tabs` kullanır.
 */
import type { ReactNode } from 'react'
import type { IconName } from './Icon'
import { fmtInt } from './format'
import { SekmeSeridi, type TabStripItem } from './TabStrip'
import { KompaktSekmeler, type OverflowTabItem } from './OverflowTabs'

export const DAHA_FAZLA = 'Daha fazla'

export interface TabsItem<K extends string> {
  key: K
  label: string
  /** sayı (mono) ya da birimli metin ("14 ürün"); null = "veri yok" (md) / rozet yok (sm) — 0 uydurulmaz */
  count?: number | string | null
  /** kritik sayı kırmızı (md) */
  tone?: 'kritik'
  icon?: IconName
  /** sekmenin sorusu / sayının açıklaması (ipucu) */
  hint?: string
}

export interface TabsProps<K extends string> {
  items: readonly TabsItem<K>[]
  active: K
  onChange: (k: K) => void
  label: string
  idBase?: string
  size?: 'sm' | 'md'
  overflow?: boolean
  /** sağ uç (md: sayfa eylemleri) */
  end?: ReactNode
  /** genişliği sabitle (sm; vitrin/test) */
  width?: number
  /** taşma düğmesinin metni — yalnız adaptörler eski metni korumak için verir */
  dahaFazla?: string
}

export function Tabs<K extends string>({ items, active, onChange, label, idBase, size = 'sm', overflow = true, end, width, dahaFazla = DAHA_FAZLA }: TabsProps<K>) {
  if (size === 'md') {
    const md: TabStripItem<K>[] = items.map((t) => ({
      key: t.key,
      label: t.label,
      count: typeof t.count === 'number' ? (fmtInt(t.count) ?? String(t.count)) : t.count,
      tone: t.tone,
      icon: t.icon,
      title: t.hint,
    }))
    return (
      <SekmeSeridi
        items={md}
        active={active}
        onChange={onChange}
        label={label}
        idBase={idBase}
        end={end}
        overflow={overflow}
        dahaFazla={dahaFazla === '+' ? (n) => `+${n}` : (n) => `${dahaFazla} ${n}`}
      />
    )
  }
  const sm: OverflowTabItem<K>[] = items.map((t) => ({ key: t.key, label: t.label, count: t.count, hint: t.hint }))
  return <KompaktSekmeler items={sm} active={active} onChange={onChange} label={label} idBase={idBase} width={width} overflow={overflow} dahaFazla={dahaFazla} end={end} />
}

/** Adaptör (Mesaj 10 sekme satırı): `Tabs size="md"`, taşma metni eski "+N". */
export function TabStrip<K extends string>(p: { items: TabStripItem<K>[]; active: K; onChange: (k: K) => void; label: string; end?: ReactNode; idBase?: string }) {
  return <Tabs size="md" dahaFazla="+" items={p.items.map((t) => ({ key: t.key, label: t.label, count: t.count, tone: t.tone, icon: t.icon, hint: t.title }))} active={p.active} onChange={p.onChange} label={p.label} end={p.end} idBase={p.idBase} />
}

/** Adaptör (Mesaj 25 çekmece sekmeleri): `Tabs size="sm"`, taşma metni eski "Diğer N". */
export function OverflowTabs<K extends string>(p: { items: readonly OverflowTabItem<K>[]; active: K; onChange: (k: K) => void; label: string; idBase?: string; width?: number }) {
  return <Tabs size="sm" dahaFazla="Diğer" {...p} />
}
