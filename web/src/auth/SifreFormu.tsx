import { useState, type FormEvent, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { changePassword } from './session'
import { errorText } from '../components/ErrorBox'
import { Button, Field, RuleList, TextInput } from '../ui'

// Sunucu kuralıyla aynı (app/routers/auth.py MIN_PASSWORD_LEN); son söz sunucunun.
export const MIN_LEN = 8

/** Canlı şifre kuralları — zorunlu kapı ve "Şifremi değiştir" AYNI listeyi kullanır. */
export function sifreKurallari(oldPw: string, newPw: string, newPw2: string) {
  return [
    { label: `En az ${MIN_LEN} karakter`, ok: newPw.length >= MIN_LEN },
    { label: 'Mevcut şifreden farklı', ok: newPw.length > 0 && newPw !== oldPw },
    { label: 'İki alan aynı', ok: newPw.length > 0 && newPw === newPw2 },
  ]
}

/**
 * Şifre değiştirme formu (POST /api/auth/change-password: mevcut + yeni şifre). Tek bileşen:
 * zorunlu şifre kapısı (ChangePasswordGate) ve kabuk menüsündeki "Şifremi değiştir" aynı alanları,
 * aynı kuralları ve aynı hata metinlerini kullanır. Başarıda oturum sunucuda yenilenir (session.changePassword).
 */
export function SifreFormu({
  head,
  className,
  onDone,
  labelledBy,
}: {
  head?: ReactNode
  className?: string
  onDone?: () => void
  labelledBy?: string
}) {
  const qc = useQueryClient()
  const [oldPw, setOldPw] = useState('')
  const [newPw, setNewPw] = useState('')
  const [newPw2, setNewPw2] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const rules = sifreKurallari(oldPw, newPw, newPw2)
  const okCount = rules.filter((r) => r.ok).length

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (newPw.length < MIN_LEN) return setError(`Yeni şifre en az ${MIN_LEN} karakter olmalı`)
    if (newPw !== newPw2) return setError('Yeni şifreler birbiriyle aynı değil')
    if (newPw === oldPw) return setError('Yeni şifre eskisiyle aynı olamaz')
    setBusy(true)
    setError(null)
    try {
      await changePassword(qc, oldPw, newPw)
      setBusy(false)
      onDone?.()
    } catch (err) {
      setError(errorText(err))
      setBusy(false)
    }
  }

  return (
    <form className={className} onSubmit={onSubmit} noValidate aria-labelledby={labelledBy}>
      {head}
      <Field label="Mevcut şifre">
        <TextInput name="old_password" type="password" autoComplete="current-password" value={oldPw} onChange={(e) => setOldPw(e.target.value)} autoFocus data-autofocus />
      </Field>
      <Field label="Yeni şifre">
        <TextInput name="new_password" type="password" autoComplete="new-password" value={newPw} onChange={(e) => setNewPw(e.target.value)} />
      </Field>
      <RuleList label="Şifre kuralları" rules={rules} />
      <Field label="Yeni şifre (tekrar)">
        <TextInput name="new_password_confirm" type="password" autoComplete="new-password" value={newPw2} onChange={(e) => setNewPw2(e.target.value)} />
      </Field>
      {error && (
        <p role="alert" className="dui-field__error">
          {error}
        </p>
      )}
      <Button type="submit" variant="primary" className="dui-btn--block" disabled={busy}>
        {busy ? 'Kaydediliyor…' : 'Şifreyi değiştir'}
      </Button>
      <p className="dui-field__hint">
        {okCount} / {rules.length} kural sağlandı · son denetim sunucuda (varsayılan şifre de kabul edilmez)
      </p>
    </form>
  )
}
