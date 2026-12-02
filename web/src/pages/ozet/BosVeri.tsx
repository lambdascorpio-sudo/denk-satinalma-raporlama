/**
 * Sıfırlama sonrası boş Özet (mesaj13 m13-veri-akis-1280 G). Pano sıfır göstermez: "Henüz veri yok" der, kimin ne
 * zaman sıfırladığını ve dönülebilecek yedeği yazar. Bilgi GET /api/settings/veri/sifirlama'dan (veri içermez).
 * Eylemler (İçeri aktar · Bu yedekten geri dön) yalnız yöneticiye; izleyici yalnız açıklamayı görür.
 */
import { ayarYolu } from '../ayarlar/yonlendirme'
import { useNavigate } from 'react-router'
import { useApiGet } from '../../api/query'
import { useMe } from '../../auth/session'
import { Button, EmptyState, Num } from '../../ui'
import { fmtTs, obj, str } from '../yonetim/istek'

export interface Sifirlama {
  islem: string | null
  kim: string | null
  zaman: string | null
  yedek: string | null
}

export function parseSifirlama(raw: unknown): Sifirlama | null {
  const s = obj(obj(raw)?.sifirlama)
  return s
    ? {
        islem: str(s.islem),
        kim: str(s.kim),
        zaman: str(s.zaman),
        yedek: str(s.yedek),
      }
    : null
}

/** Boş veride çağrılır; sıfırlama kaydı yoksa hiçbir şey çizmez (null) — çağıran olağan görünümde kalır. */
export function useSifirlama() {
  const q = useApiGet('/api/settings/veri/sifirlama')
  return q.data !== undefined ? parseSifirlama(q.data) : null
}

export function BosVeri({ s }: { s: Sifirlama }) {
  const navigate = useNavigate()
  const me = useMe()
  const admin = me.data?.role === 'admin'
  const ne = s.islem === 'fabrika' ? 'Kurulum fabrika ayarlarına döndürüldü' : 'Tüm veri sıfırlandı'
  return (
    <EmptyState
      kind="veri-yok"
      title="Henüz veri yok"
      action={
        admin ? (
          <>
            <Button variant="primary" icon="plus" onClick={() => navigate('/iceri-aktar')}>
              İçeri aktar
            </Button>
            {s.yedek && (
              <Button icon="clock" onClick={() => navigate(ayarYolu('veri', 'yedekler', { yedek: s.yedek! }))}>
                Bu yedekten geri dön
              </Button>
            )}
          </>
        ) : undefined
      }
    >
      {ne}
      {s.zaman ? ` (${fmtTs(s.zaman) ?? s.zaman}` : ' ('}
      {s.kim ? `, ${s.kim}` : ''}).{' '}
      {s.islem === 'fabrika' ? '' : 'Kullanıcılar, ayarlar ve kayıtlı eşlemeler duruyor: aynı ERP dökümleri bırakıldığında tanınır. '}
      {s.yedek && (
        <>
          Önceki hâl yedekte: <Num>{s.yedek}</Num>
        </>
      )}
    </EmptyState>
  )
}
