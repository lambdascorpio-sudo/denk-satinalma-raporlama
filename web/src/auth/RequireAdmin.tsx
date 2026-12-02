import type { ReactNode } from 'react'
import { useCurrentUser } from './MeContext'
import { EkranKapali, ayarlarAcik, ekranAcik, etkinYonetici, iceriAktarAcik } from './yetki'

/**
 * Yönetici rotası: rol tutmazsa içerik (ve sorguları) hiç bağlanmaz. Asıl kapı sunucuda (require_admin).
 * Tur 32-B: etkin profil Yönetici değilse (önizleme dahil) ya da profilde ekran kapalıysa "Bu ekran profilinize açık
 * değil" sayfası; sunucu ekran listesi bildirmediyse eski "Yetki yok" metni.
 */
export function RequireAdmin({
  children,
  ekran,
  devir,
}: {
  children: ReactNode
  ekran?: string
  /**
   * Tur 53 P2 (S1=B): rolde devredilebilen izin — yönetici-dışı kullanıcı da girer (/me `yetki_devri`).
   * `iceri_aktar`: İçeri aktar sayfası · `ayarlar`: Ayarlar (içeride bölüm başına izin, kayit.ts `izin`).
   */
  devir?: 'iceri_aktar' | 'ayarlar'
}) {
  const me = useCurrentUser()
  const devirAcik = devir === 'iceri_aktar' ? iceriAktarAcik(me) : devir === 'ayarlar' ? ayarlarAcik(me) : false
  const acik = devirAcik || (etkinYonetici(me) && (ekran === undefined || ekranAcik(me, ekran)))
  if (!acik) {
    if (me.ekranlar != null) return <EkranKapali />
    return (
      <section className="page" aria-labelledby="yetki-baslik">
        <h1 id="yetki-baslik">Yetki yok</h1>
        <p role="alert">Bu sayfa için yönetici yetkisi gerekli.</p>
      </section>
    )
  }
  return <>{children}</>
}
