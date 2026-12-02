/**
 * Mesaj 38 · Veri bakımı — ortak "Tehlikeli işlemler" bölgesi (Yüklemeler › sil / komple sil / fabrika ayarları ·
 * Yedekler › yedekten geri yükleme). Akış her işlemde aynı: seç → sunucu sayar → adını yaz → otomatik yedek + işlem.
 * KURAL: sayım sunucudan gelmediyse (okunuyor / hata / uç yok) onay düğmesi KAPALI. "Sayılamadı" 0 değildir; sayı
 * uydurulmaz. Onay metni sunucuda da doğrulanır (settings_.py `_onay_beklenen`); buradaki eşleşme yalnız düğmeyi açar.
 */
import type { ReactNode } from 'react'
import { Button, Card, Field, Icon, Num, TextInput, type IconName } from '../../../ui'

export function TehlikeBolgesi({ aciklama, children }: { aciklama?: ReactNode; children: ReactNode }) {
  return (
    <section className="dui-ayar-veri-tehlike" aria-label="Tehlikeli işlemler" data-testid="tehlike-bolgesi">
      <header className="dui-ayar-veri-tehlike__bas">
        <Icon name="triangle-alert" size={14} />
        <strong>Tehlikeli işlemler</strong>
        <span className="dui-card__sub">{aciklama ?? 'Seç → sunucu sayar → adını yaz → otomatik yedek + işlem. Hiçbiri yedek alınmadan çalışmaz.'}</span>
      </header>
      {children}
    </section>
  )
}

/** Sunucu sayımının durumu. `tamam` dışındaki her durumda onay düğmesi kapalıdır. */
export type TehlikeSayim =
  | { durum: 'okunuyor' }
  | { durum: 'hata'; neden: string }
  /** `bos`: sunucu "bu kapsamda etkilenecek kayıt yok" dedi (gerçek 0) — işlem yapılacak bir şey yok, düğme kapalı */
  | { durum: 'tamam'; metin: ReactNode; bos?: boolean }

/** Onay metnini karşılaştırma biçimi (sunucuyla aynı: boşluklar teke iner, büyük/küçük harf aynen). */
export const onayNormal = (s: string) => s.trim().split(/\s+/).join(' ')

export function tehlikeAcik({
  sayim,
  beklenen,
  onay,
  ekGecerli = true,
  mesgul = false,
}: {
  sayim: TehlikeSayim
  beklenen: string | null
  onay: string
  ekGecerli?: boolean
  mesgul?: boolean
}) {
  return sayim.durum === 'tamam' && !sayim.bos && beklenen !== null && beklenen !== '' && onayNormal(onay) === beklenen && ekGecerli && !mesgul
}

export function TehlikeOnay({
  sayim,
  beklenen,
  onay,
  setOnay,
  etiket,
  yedekNotu,
  dugme,
  dugmeIkon = 'circle-x',
  mesgul = false,
  ek,
  ekGecerli = true,
  onUygula,
  onVazgec,
  children,
}: {
  sayim: TehlikeSayim
  /** kullanıcının yazacağı ad (sunucudan); null → onay mümkün değil */
  beklenen: string | null
  onay: string
  setOnay: (v: string) => void
  etiket: string
  yedekNotu: ReactNode
  dugme: string
  dugmeIkon?: IconName
  mesgul?: boolean
  /** ek alan (ör. fabrika ayarlarında yönetici parolası) */
  ek?: ReactNode
  ekGecerli?: boolean
  onUygula: () => void
  onVazgec?: () => void
  /** düğmelerin üstünde (ör. ilerleme kartı) */
  children?: ReactNode
}) {
  const acik = tehlikeAcik({ sayim, beklenen, onay, ekGecerli, mesgul })
  return (
    <Card
      title={
        <>
          <Icon name="octagon-alert" size={14} /> Adını yazarak onay
        </>
      }
    >
      <div className="dui-ayar-veri-sayim" data-testid="tehlike-sayim" data-durum={sayim.durum}>
        {sayim.durum === 'tamam' ? (
          sayim.metin
        ) : sayim.durum === 'okunuyor' ? (
          <span className="dui-card__sub">Sunucu sayıyor…</span>
        ) : (
          <span role="alert">Sayılamadı: {sayim.neden}. Sayı bilinmeden işlem yapılmaz; düğme kapalı.</span>
        )}
      </div>
      <p className="dui-card__sub">
        <Icon name="database" size={13} /> {yedekNotu}
      </p>
      <Field
        label={etiket}
        hint={
          <>
            Yazılacak: <Num>{beklenen ?? '—'}</Num> · büyük/küçük harf aynen
          </>
        }
        error={onay && beklenen !== null && onayNormal(onay) !== beklenen ? 'Ad eşleşmedi' : undefined}
      >
        <TextInput value={onay} onChange={(e) => setOnay(e.target.value)} autoComplete="off" disabled={sayim.durum !== 'tamam'} />
      </Field>
      {ek}
      {children}
      <div className="dui-toolbar">
        {onVazgec && (
          <Button data-autofocus onClick={onVazgec}>
            Vazgeç
          </Button>
        )}
        {/* M40 K5: kayıt kaldıran eylem birincil düğme değildir */}
        <Button icon={dugmeIkon} disabled={!acik} onClick={onUygula} data-testid="tehlike-uygula">
          {dugme}
        </Button>
      </div>
    </Card>
  )
}
