import { Icon, Popover } from '../ui'
import { GELISTIRICI, type Gelistirici } from '../urun'

/**
 * Tur 94-A: geliştirici imzası (giriş ekranı sağ alt köşe + Hakkında "Geliştiren"). Tek kaynak `GELISTIRICI` (src/urun.ts).
 * Adres yoksa o seçenek çizilmez; ikisi de yoksa imza tıklanamaz düz yazıdır (ölü düğme yok).
 */
export function GelistiriciImzasi({ g = GELISTIRICI }: { g?: Gelistirici }) {
  if (!g.eposta && !g.linkedin) return <span>{g.ad}</span>
  return (
    <Popover trigger={g.ad} triggerLabel={`${g.ad}: iletişim`} title={g.ad}>
      <span className="dui-stack">
        {g.eposta && (
          <a className="dui-btn dui-btn--ghost" href={`mailto:${g.eposta}`}>
            <Icon name="mail" /> E-posta gönder
          </a>
        )}
        {g.linkedin && (
          <a className="dui-btn dui-btn--ghost" href={g.linkedin} target="_blank" rel="noopener noreferrer">
            <Icon name="arrow-up-right" /> LinkedIn profili
          </a>
        )}
      </span>
    </Popover>
  )
}
