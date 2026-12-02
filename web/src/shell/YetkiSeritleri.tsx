/**
 * Tur 32-B (Mesaj 22 m22-etki E/F): kabuğun üst şeritleri.
 * - Önizleme: ters renkli şerit "Önizleme · <profil> · salt okunur · Önizlemeden çık · Esc" (sunucu da GET dışını 403'ler).
 * - Yetkiniz güncellendi: oturum açıkken `kapsam_surumu` değişti (bir sonraki istekte geçerli) → sakin şerit + yeni kapsam.
 *   İlk yüklemede ve önizlemeye giriş/çıkışta (kip değişimi, yetki değişimi değil) çıkmaz.
 */
import { ayarYolu } from '../pages/ayarlar/yonlendirme'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { useCurrentUser } from '../auth/MeContext'
import { onizlemedenCik } from '../auth/session'
import { kapsamMetni } from '../auth/yetki'
import { Button, Icon, Kbd, TopStrip } from '../ui'

export function OnizlemeSeridi() {
  const me = useCurrentUser()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [busy, setBusy] = useState(false)
  const acik = me.onizleme != null
  const busyRef = useRef(false)
  // Tur 60-B: kişi önizlemesinden çıkış Kullanıcılar'a, profil önizlemesinden Roller'e döner (başlatılan yere)
  const kisiOnizlemesi = me.onizleme?.kullaniciId != null
  const cik = useCallback(() => {
    if (busyRef.current) return
    busyRef.current = true
    setBusy(true)
    void onizlemedenCik(qc).finally(() => {
      busyRef.current = false
      setBusy(false)
      navigate(ayarYolu('erisim', kisiOnizlemesi ? 'kullanicilar' : 'roller'))
    })
  }, [qc, navigate, kisiOnizlemesi])
  useEffect(() => {
    if (!acik) return
    function onKey(e: KeyboardEvent) {
      // Esc önce açık katmanları (çekmece, (i), pencere) kapatır; tüketilmemiş Esc önizlemeden çıkarır
      if (e.key !== 'Escape' || e.defaultPrevented) return
      if (document.querySelector('[role=dialog], .dui-drawer')) return
      cik()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [acik, cik])
  if (!me.onizleme) return null
  return (
    <TopStrip
      tone="ters"
      icon="eye"
      testId="onizleme-seridi"
      title="Önizleme"
      detail={
        <>
          {me.onizleme.kullaniciId != null ? (
            <span data-testid="onizleme-kisi">
              {me.onizleme.kullaniciAdi ?? 'Kişi'} gözüyle · {me.onizleme.profilAdi || 'rol yok'} · salt okunur
            </span>
          ) : (
            <>{me.onizleme.profilAdi} · salt okunur</>
          )}
        </>
      }
      action={
        <>
          <Button icon="x" onClick={cik} disabled={busy}>
            Önizlemeden çık
          </Button>
          <Kbd>Esc</Kbd>
        </>
      }
    />
  )
}

export function YetkiGuncellendiSeridi() {
  const me = useCurrentUser()
  const onceki = useRef<{ id: number; surum: string | null | undefined; onizleme: boolean } | null>(null)
  const [goster, setGoster] = useState(false)
  const onizleme = me.onizleme != null
  useEffect(() => {
    const o = onceki.current
    onceki.current = { id: me.id, surum: me.kapsamSurumu, onizleme }
    if (!o || o.id !== me.id || o.onizleme !== onizleme) {
      setGoster(false)
      return
    }
    if (o.surum && me.kapsamSurumu && o.surum !== me.kapsamSurumu) setGoster(true)
  }, [me.id, me.kapsamSurumu, onizleme])
  if (!goster) return null
  const metin = kapsamMetni(me.kapsam)
  return (
    <TopStrip
      tone="notr"
      icon="lock"
      testId="yetki-guncellendi"
      title="Yetkiniz güncellendi."
      detail={`${metin ? `Kapsam: ${metin}. ` : ''}Bu sayfadaki sayılar yeni kapsamla.`}
      action={
        <Button onClick={() => setGoster(false)}>
          <Icon name="check" /> Tamam
        </Button>
      }
    />
  )
}
