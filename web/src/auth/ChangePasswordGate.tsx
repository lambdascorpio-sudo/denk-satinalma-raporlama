import { useQueryClient } from '@tanstack/react-query'
import { logout, type Me } from './session'
import { GateScreen, LinkButton, StatusBadge } from '../ui'
import { SifreFormu } from './SifreFormu'
import { URUN_ALT, URUN_KISA } from '../urun'

/**
 * Zorunlu şifre değiştirme kapısı (mesaj2 giris-sifre-kapisi, 2. sahne): geçici/varsayılan şifreyle hiçbir veri
 * görülmez (kırmızı çizgi 4). Bu bileşen AuthGate'te çocukların YERİNE basılır — kabuk ve sayfa sorguları hiç bağlanmaz.
 * Form ve kurallar kabuk menüsündeki "Şifremi değiştir" ile ortak (SifreFormu).
 */
export function ChangePasswordGate({ me }: { me: Me }) {
  const qc = useQueryClient()
  return (
    <GateScreen
      brand={URUN_KISA}
      product={URUN_ALT}
      bar={
        <>
          <span>{me.username}</span>
          <LinkButton onClick={() => void logout(qc)}>Çıkış yap</LinkButton>
        </>
      }
    >
      <SifreFormu
        labelledBy="sifre-baslik"
        head={
          <>
            <span>
              <StatusBadge kind="sifre" />
            </span>
            <h1 id="sifre-baslik" className="dui-form-title">
              Şifrenizi değiştirin
            </h1>
            <p className="dui-form-sub">
              <strong>{me.username}</strong> hesabı geçici ya da varsayılan bir şifreyle açık. Pano, şifre değişmeden açılmaz.
            </p>
          </>
        }
      />
    </GateScreen>
  )
}
