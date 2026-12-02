/** Tur 53 P1 — kural ve firma istisnası satırlarının "Son değişiklik" hücresi (denetim kaydından; yoksa "kayıt yok",
 * asla "değişmedi": denetim başlamadan önceki değişiklik bilinmez). */
import { Num } from '../../../ui'
import { fmtTs } from '../../yonetim/istek'
import { kayitDegeri, type SonDegisiklik } from './kuralVeri'

export function SonDegisiklikHucre({ son, birim }: { son: SonDegisiklik; birim: string | null }) {
  if (son.durum !== 'var') {
    const bas = fmtTs(son.kayitBaslangic, 'utc', 'tarih')
    return (
      <span className="dui-ayar-kural__son" data-testid="kural-son" title={bas ? `Denetim kaydı ${bas} tarihinden beri tutuluyor; öncesi bilinmez.` : 'Denetim kaydı yok.'}>
        kayıt yok
      </span>
    )
  }
  const eski = kayitDegeri(son.eski, birim)
  const yeni = kayitDegeri(son.yeni, birim)
  return (
    <span className="dui-ayar-kural__son" data-testid="kural-son">
      <span>
        {son.kullanici ?? 'bilinmeyen kullanıcı'} · <Num>{fmtTs(son.ts, 'utc', 'tarih') ?? '—'}</Num>
      </span>
      {eski !== null && yeni !== null && (
        <span className="dui-ayar-kural__alt">
          <Num>{eski}</Num> → <Num>{yeni}</Num>
        </span>
      )}
    </span>
  )
}
