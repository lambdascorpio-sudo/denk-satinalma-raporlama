import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react'
import { Segmented } from './Controls'

/**
 * Yoğunluk belirteç seti (Mesaj 35 karar 1): "siki" (varsayılan) · "rahat". Sağlayıcı `data-yogunluk` taşıyan bir kap
 * çizer; tablo, KPI şeridi, cevap cümlesi ve kart aralığı CSS değişkenlerinden okur (ui.css `.dui-yogunluk`). Sayfaya
 * özel CSS yok: her ekran ve liste aynı sağlayıcıyla aynı belirteçleri alır. Seçim tarayıcıda, çağıranın verdiği
 * anahtarla saklanır (kişiye özel anahtar çağıranın işi — tema tercihiyle aynı kalıp; sunucuya yazılmaz).
 */
export type Density = 'siki' | 'rahat'
export const DENSITY_DEFAULT: Density = 'siki'

interface Ctx {
  density: Density
  setDensity: (d: Density) => void
}
const DensityContext = createContext<Ctx>({ density: DENSITY_DEFAULT, setDensity: () => {} })

export function readDensity(storageKey: string | undefined, fallback: Density = DENSITY_DEFAULT): Density {
  if (!storageKey) return fallback
  try {
    const v = window.localStorage.getItem(storageKey)
    return v === 'siki' || v === 'rahat' ? v : fallback
  } catch {
    return fallback
  }
}

export function DensityProvider({
  storageKey,
  defaultDensity = DENSITY_DEFAULT,
  className,
  children,
}: {
  /** saklama anahtarı (ör. kişiye özel); yoksa seçim yalnız bu görünümde kalır */
  storageKey?: string
  defaultDensity?: Density
  className?: string
  children: ReactNode
}) {
  const [density, setState] = useState<Density>(() => readDensity(storageKey, defaultDensity))
  const setDensity = useCallback(
    (d: Density) => {
      setState(d)
      if (!storageKey) return
      try {
        window.localStorage.setItem(storageKey, d)
      } catch {
        /* depo kapalı: seçim bu oturumda kalır */
      }
    },
    [storageKey],
  )
  const v = useMemo(() => ({ density, setDensity }), [density, setDensity])
  return (
    <DensityContext.Provider value={v}>
      <div className={['dui-yogunluk', className ?? ''].join(' ').trim()} data-yogunluk={density}>
        {children}
      </div>
    </DensityContext.Provider>
  )
}

export function useDensity(): Ctx {
  return useContext(DensityContext)
}

/** Sıkı / Rahat seçimi (bölümlü düğme) — sağlayıcının içinde kullanılır. */
export function DensityToggle() {
  const { density, setDensity } = useDensity()
  return (
    <Segmented<Density>
      label="Yoğunluk"
      value={density}
      onChange={setDensity}
      options={[
        { value: 'siki', label: 'Sıkı' },
        { value: 'rahat', label: 'Rahat' },
      ]}
    />
  )
}
