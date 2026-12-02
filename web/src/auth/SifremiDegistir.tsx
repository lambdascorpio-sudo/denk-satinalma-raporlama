import { useState } from 'react'
import { Button, Dialog } from '../ui'
import { SifreFormu } from './SifreFormu'

/**
 * Kabuk kullanıcı menüsü · "Şifremi değiştir" (denetim 2 · Y2). Yönetici kendine geçici şifre veremez
 * (sunucu 400 ve mesajı buraya yönlendirir); kendi şifresini mevcut şifresiyle burada değiştirir.
 */
export function SifremiDegistir() {
  const [open, setOpen] = useState(false)
  const [done, setDone] = useState(false)
  return (
    <>
      <Button
        variant="ghost"
        icon="lock"
        label="Şifremi değiştir"
        onClick={() => {
          setDone(false)
          setOpen(true)
        }}
      />
      <Dialog
        open={open}
        icon="lock"
        title="Şifremi değiştir"
        sub="mevcut şifrenizle · kurallar giriş kapısıyla aynı"
        onClose={() => setOpen(false)}
        actions={<Button onClick={() => setOpen(false)}>{done ? 'Kapat' : 'Vazgeç'}</Button>}
      >
        {done ? (
          <p role="status">Şifreniz değiştirildi. Oturumunuz yeni şifreyle yenilendi; öteki cihazlardaki oturumlar kapandı.</p>
        ) : (
          <SifreFormu className="dui-form" onDone={() => setDone(true)} />
        )}
      </Dialog>
    </>
  )
}
