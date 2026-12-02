/**
 * Ayarlar (Mesaj 38, Tur 53 P0a). YALNIZ YÖNETİCİ: App.tsx'te RequireAdmin ile sarılır (izleyicide bu bileşen hiç
 * bağlanmaz, hiçbir istek atılmaz); sunucu da 403 döner.
 * Rotalar: /ayarlar (ana sayfa) · /ayarlar/:grup (telefonda grup listesi; geniş ekranda grubun ilk bölümü) ·
 * /ayarlar/:grup/:bolum (bölüm çerçevesi). Grup ve bölümler `ayarlar/kayit.ts` kayıt defterinden.
 * Eski adresler kalıcı: /ayarlar?bolum=X&… → yeni yol + kalan sorgu (`ayarlar/yonlendirme.ts`); bilinmeyen → /ayarlar.
 */
import { Navigate, useParams, useSearchParams } from 'react-router'
import { MQ_PHONE, PageFrame, useMedia } from '../ui'
import { AyarGrupListesi, AyarlarAna } from './ayarlar/AyarlarAna'
import { AyarAra } from './ayarlar/cerceve/AyarAra'
import { AyarFrame } from './ayarlar/cerceve/AyarFrame'
import { bolumAcik, bolumBul, bolumYolu, grubunBolumleri, grupBul, useAyarErisimi } from './ayarlar/kayit'
import { EkranKapali } from '../auth/yetki'
import { ayarYolu, eskiAdresiCevir } from './ayarlar/yonlendirme'

export function AyarlarPage() {
  const { grup: grupP, bolum: bolumP } = useParams()
  const [sp] = useSearchParams()
  const telefon = useMedia(MQ_PHONE)
  const er = useAyarErisimi()

  if (!grupP) {
    if (sp.has('bolum')) return <Navigate replace to={eskiAdresiCevir(sp)} />
    return (
      <PageFrame
        density="pano"
        kabuk={false}
        className="dui-ayar-sayfa"
        baslik="Ayarlar"
        eylemler={<AyarAra />}
        testId="ayarlar-sayfa"
      >
        <AyarlarAna />
      </PageFrame>
    )
  }

  // Tur 78: kısa adres; asıl yer Tanımlar grubu
  if (grupP === 'tesisler' && !bolumP) return <Navigate replace to={ayarYolu('tanim', 'tesisler')} />

  const grup = grupBul(grupP)
  if (!grup) return <Navigate replace to="/ayarlar" />

  if (!bolumP) {
    const ilk = grubunBolumleri(grup.anahtar, er)[0]
    // Tur 53 P2: izinli bölümü olmayan grup (devir kullanıcısı) → yetki yok ekranı
    if (!ilk) return <EkranKapali />
    if (!telefon && ilk) return <Navigate replace to={bolumYolu(ilk)} />
    // Tur 94-E: üst çubuk zaten "Ayarlar" + geri; yol izi tekrar etmez, grup adı listenin başlığında
    return (
      <PageFrame
        density="pano"
        kabuk={false}
        className="dui-ayar-sayfa"
        baslik={grup.ad}
        testId={`ayar-grup-sayfa-${grup.anahtar}`}
      >
        <AyarGrupListesi grup={grup} />
      </PageFrame>
    )
  }

  const bolum = bolumBul(grup.anahtar, bolumP)
  if (!bolum) return <Navigate replace to="/ayarlar" />
  // Tur 53 P2 (S1=B): yönetici bölümüne doğrudan adresle giren devir kullanıcısı → "Bu ekran profilinize açık değil"
  // (bileşen kurulmaz, yönetici-yalnız uç çağrılmaz; asıl kapı sunucuda 403)
  if (!bolumAcik(bolum, er)) return <EkranKapali />
  const Bilesen = bolum.bilesen
  return (
    <AyarFrame bolum={bolum}>
      <Bilesen />
    </AyarFrame>
  )
}
