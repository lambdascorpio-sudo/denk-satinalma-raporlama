import { Bilgi, Icon, StatusBadge } from '../ui'
import { useCurrentUser } from './MeContext'

/**
 * Tur 46-A (Mesaj 34 karar 11) — kabuk kullanıcı menüsü · "Satınalmacı adım": kullanıcı KENDİ satınalmacı adlarını
 * salt okunur, kilit simgesiyle görür. Adları yalnız yönetici tanımlar (Ayarlar › Kullanıcılar). Kişi bazlı veri izni
 * yoksa ve ad tanımsızsa alan HİÇ görünmez (Tur 47-L: kendi adı tanımlıysa izin gerekmez — kendi adını görür).
 * Tanımsızsa neden + kime iletileceği yazar (ölü düğme yok).
 */
export function SatinalmaciAdim() {
  const me = useCurrentUser()
  const adlar = me.satinalmaciAdlari ?? []
  if (!me.kisiIzni && adlar.length === 0) return null
  const yonetici = (me.yoneticiAdlari ?? []).filter((a) => a !== me.username)
  return (
    <dl className="dui-kv" data-testid="satinalmaci-adim">
      <dt>
        Satınalmacı adım{' '}
        <Bilgi label="Satınalmacı adım: açıklama" title="Satınalmacı adım">
          <span className="dui-stack">
            <span>İçeri aktarılan siparişlerdeki satınalmacı adıyla eşleşir; “Benim verilerim” bu adla çalışır.</span>
            <span>Adı yalnız yönetici değiştirir (Ayarlar › Kullanıcılar).</span>
          </span>
        </Bilgi>
      </dt>
      <dd>
        {adlar.length > 0 ? (
          <span className="dui-stack" aria-label="Satınalmacı adlarım (salt okunur)">
            {adlar.map((a) => (
              <span key={a} className="dui-num" title="salt okunur — yönetici tanımlar">
                <Icon name="lock" size={12} /> {a}
              </span>
            ))}
          </span>
        ) : (
          <span className="dui-stack">
            <StatusBadge kind="uyari">tanımsız</StatusBadge>
            <span className="dui-card__sub" role="note">
              {`Profilinizde satınalmacı adı tanımlı değil — yöneticinize iletin${yonetici.length ? ` (${yonetici.join(', ')})` : ''}.`}
            </span>
          </span>
        )}
      </dd>
    </dl>
  )
}
