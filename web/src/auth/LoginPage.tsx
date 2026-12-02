import { useState, type FormEvent, type KeyboardEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { login } from './session'
import { errorText } from '../components/ErrorBox'
import { ApiError } from '../api/client'
import { Button, Field, Icon, LinkButton, SplitScreen, TextInput } from '../ui'
import { URUN_ALT, URUN_KISA } from '../urun'
import { GelistiriciImzasi } from './GelistiriciImzasi'

/**
 * Giriş (mesaj2 giris-sifre-kapisi, 1. sahne). Kilit / oran sınırı metni SUNUCUNUN döndürdüğü haliyle basılır
 * (429: "… N dakika kilitli"); kalan deneme sayısını sunucu döndürmez, ekran uydurmaz.
 */
export function LoginPage() {
  const qc = useQueryClient()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [show, setShow] = useState(false)
  const [caps, setCaps] = useState(false)
  const [forgot, setForgot] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<{ text: string; locked: boolean } | null>(null)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (!username.trim() || !password) {
      setError({ text: 'Kullanıcı adı ve şifre gerekli', locked: false })
      return
    }
    setBusy(true)
    setError(null)
    try {
      await login(qc, username.trim(), password)
    } catch (err) {
      setError({ text: errorText(err), locked: err instanceof ApiError && err.status === 429 })
      setBusy(false)
    }
  }

  const onKey = (e: KeyboardEvent<HTMLInputElement>) => setCaps(e.getModifierState?.('CapsLock') ?? false)

  return (
    <SplitScreen
      brand={URUN_KISA}
      product={URUN_ALT}
      sentence="Uçtan uca tedarik zinciri raporlama."
      sub="Firmaların satınalma verisi tek yerde. Her sayı dayanağıyla, eksik veri açıkça “veri yok” olarak."
      corner={<GelistiriciImzasi />}
    >
      <form onSubmit={onSubmit} noValidate aria-labelledby="giris-baslik">
        <div className="dui-stack">
          <h1 id="giris-baslik" className="dui-form-title">
            Giriş
          </h1>
          <p className="dui-form-sub">Size verilen kullanıcı adıyla</p>
        </div>
        <Field label="Kullanıcı adı">
          <TextInput name="username" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} autoFocus />
        </Field>
        <Field
          label="Şifre"
          aside={<LinkButton onClick={() => setForgot((v) => !v)}>Şifremi unuttum</LinkButton>}
          hint={
            caps ? (
              <>
                <Icon name="octagon-alert" size={14} /> Caps Lock açık
              </>
            ) : undefined
          }
        >
          <span className="dui-input">
            <input
              name="password"
              type={show ? 'text' : 'password'}
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              onKeyUp={onKey}
              onKeyDown={onKey}
            />
            <Button variant="ghost" icon="eye" label={show ? 'Şifreyi gizle' : 'Şifreyi göster'} aria-pressed={show} onClick={() => setShow((v) => !v)} />
          </span>
        </Field>
        <Button type="submit" variant="primary" className="dui-btn--block" disabled={busy}>
          {busy ? 'Giriş yapılıyor…' : 'Giriş yap'}
          {!busy && <Icon name="arrow-right" />}
        </Button>
        {forgot && (
          <p className="dui-form-sub" role="note">
            Şifrenizi unuttuysanız yöneticiniz size geçici bir şifre verir; ilk girişte değiştirirsiniz.
          </p>
        )}
        {error && (
          <p role="alert" className="dui-field__error" data-state={error.locked ? 'kilitli' : 'hata'}>
            <Icon name={error.locked ? 'lock' : 'circle-x'} size={14} />
            {error.text}
          </p>
        )}
      </form>
    </SplitScreen>
  )
}
