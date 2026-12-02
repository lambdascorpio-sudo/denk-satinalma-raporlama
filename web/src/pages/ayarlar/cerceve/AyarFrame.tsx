/**
 * Tur 53 P0a (Mesaj 38 ayarlar-ana-notes §8) — bölüm çerçevesi: solda yan menü (AyarMenu), sağda PageFrame yuvaları
 * (yol · ad · amaç · tek ana eylem). Bölüm bileşeni içi değişmeden `children` olarak girer.
 * `?vurgu=<bölüm>` (aramadan gelindi): başlık 2 sn vurgulanır, sonra parametre adresten düşer (geri tuşu kirlenmez).
 * Ekran kuralı: sayfa kayar, menü ve içerik kendi içinde kaymaz (CSS: styles/app.css "M38 Ayarlar kabuğu").
 */
import { useEffect, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { MQ_PHONE, PageFrame, useMedia } from '../../../ui'
import { grupBul, type AyarBolumu } from '../kayit'
import { ayarYolu } from '../yonlendirme'
import { AyarMenu } from './AyarMenu'

const VURGU_MS = 2000

export function AyarFrame({ bolum, eylem, children }: { bolum: AyarBolumu; /** tek ana eylem */ eylem?: ReactNode; children: ReactNode }) {
  const [sp, setSp] = useSearchParams()
  const vurgu = sp.get('vurgu') === bolum.anahtar
  const grup = grupBul(bolum.grup)
  const telefon = useMedia(MQ_PHONE)

  useEffect(() => {
    if (!vurgu) return
    const t = window.setTimeout(() => {
      setSp(
        (onceki) => {
          const n = new URLSearchParams(onceki)
          n.delete('vurgu')
          return n
        },
        { replace: true },
      )
    }, VURGU_MS)
    return () => window.clearTimeout(t)
  }, [vurgu, setSp])

  return (
    <div className="dui-ayar-duzen" data-testid="ayar-cerceve">
      {!telefon && <AyarMenu aktif={bolum} />}
      <PageFrame
        as="section"
        density="pano"
        kabuk={false}
        telefonSerit
        telefonSeritSol={telefon ? <AyarMenu aktif={bolum} /> : undefined}
        className={vurgu ? 'dui-ayar-sayfa dui-ayar-sayfa--vurgu' : 'dui-ayar-sayfa'}
        baslikId="ayar-bolum-baslik"
        yol={
          <>
            <Link className="dui-link" to="/ayarlar">
              Ayarlar
            </Link>
            {grup && (
              <>
                {' › '}
                <Link className="dui-link" to={ayarYolu(grup.anahtar)}>
                  {grup.ad}
                </Link>
              </>
            )}
          </>
        }
        baslik={bolum.ad}
        amac={bolum.amac}
        eylemler={eylem}
        testId={`ayar-bolum-${bolum.grup}-${bolum.anahtar}`}
      >
        {children}
      </PageFrame>
    </div>
  )
}
