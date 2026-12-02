import { useEffect, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { onAuthFailure } from '../api/client'
import { ME_KEY, useKurulum, useMe } from './session'
import { MeContext } from './MeContext'
import { LoginPage } from './LoginPage'
import { IlkAcilisPage } from './IlkAcilis'
import { ChangePasswordGate } from './ChangePasswordGate'
import { ErrorBox } from '../components/ErrorBox'

/**
 * Oturum kapısı (kimlik yüzeyi).
 * /me doğrulanmadan ve şifre kapısı geçilmeden `children` HİÇ bağlanmaz —
 * yani hiçbir sayfa sorgusu başlamaz.
 * Tur 94-C: oturum yokken kurulum durumu sorulur; kurulum yapılmamış ve istek bu bilgisayardan ise giriş yerine ilk açılış
 * ekranı (sunucu kararı: GET /api/auth/kurulum). Sorgu hata verirse giriş ekranı (mevcut kurulum ilk açılış görmez).
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const me = useMe()
  const kurulum = useKurulum(me.data === null)

  useEffect(
    () =>
      onAuthFailure(() => {
        // 401: oturum düştü · 403: şifre kapısı ya da yetki — karar /me'nin yeni cevabına göre.
        void qc.invalidateQueries({ queryKey: ME_KEY })
      }),
    [qc],
  )

  if (me.isPending) {
    return (
      <main className="auth-screen" aria-busy="true">
        <p>Oturum doğrulanıyor…</p>
      </main>
    )
  }
  if (me.isError) {
    return (
      <main className="auth-screen">
        <ErrorBox error={me.error} onRetry={() => void me.refetch()} />
      </main>
    )
  }
  if (me.data === null) {
    if (kurulum.isPending) {
      return (
        <main className="auth-screen" aria-busy="true">
          <p>Oturum doğrulanıyor…</p>
        </main>
      )
    }
    if (kurulum.data && !kurulum.data.tamam && kurulum.data.yerel) return <IlkAcilisPage durum={kurulum.data} />
    return <LoginPage />
  }
  if (me.data.must_change_password) return <ChangePasswordGate me={me.data} />
  return <MeContext.Provider value={me.data}>{children}</MeContext.Provider>
}
