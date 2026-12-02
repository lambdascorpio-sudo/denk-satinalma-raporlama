/**
 * Tur 94-C: örnek veri şeridi — gösterilen veri gerçek değilse kabuğun üstünde tek satır, uyarı tonlu.
 * Kendi verisi henüz yoksa "Kendi verimi yükle"; silme yalnız yöneticide, onaydan sonra.
 * Silinince /me yeniden sorulur, `ornekVeri.var` düşer, şerit kaybolur.
 */
import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { useCurrentUser } from '../auth/MeContext'
import { ornekVeriDegisti } from '../auth/session'
import { errorText } from '../components/ErrorBox'
import { ResultNote } from '../pages/yonetim/durum'
import { useSend } from '../pages/yonetim/istek'
import { Button, Dialog, TopStrip } from '../ui'

export function OrnekVeriSeridi() {
  const me = useCurrentUser()
  const qc = useQueryClient()
  const send = useSend()
  const navigate = useNavigate()
  const [onay, setOnay] = useState(false)
  const [busy, setBusy] = useState(false)
  const [hata, setHata] = useState<string | null>(null)
  if (!me.ornekVeri?.var) return null
  const admin = me.role === 'admin'

  async function sil() {
    setBusy(true)
    setHata(null)
    try {
      await send('DELETE', '/api/auth/ornek-veri')
      setOnay(false)
      await ornekVeriDegisti(qc)
    } catch (e) {
      setHata(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <TopStrip
        tone="dikkat"
        icon="flask-conical"
        testId="ornek-veri-seridi"
        title={
          <>
            <span className="dui-topstrip__uzun">Örnek veri gösteriliyor</span>
            <span className="dui-topstrip__kisa">Örnek veri</span>
          </>
        }
        action={
          (!me.ornekVeri.kendiVerisi || admin) && (
            <>
              {!me.ornekVeri.kendiVerisi && (
                <Button variant="primary" icon="upload" label="Kendi verimi yükle" onClick={() => navigate('/iceri-aktar')}>
                  <span className="dui-topstrip__uzun">Kendi verimi yükle</span>
                  <span className="dui-topstrip__kisa">Verimi yükle</span>
                </Button>
              )}
              {admin && (
                <Button
                  icon="trash-2"
                  label="Örnek veriyi sil"
                  onClick={() => {
                    setHata(null)
                    setOnay(true)
                  }}
                >
                  <span className="dui-topstrip__uzun">Örnek veriyi sil</span>
                  <span className="dui-topstrip__kisa">Sil</span>
                </Button>
              )}
            </>
          )
        }
      />
      <Dialog
        open={onay}
        icon="trash-2"
        title="Örnek veri silinsin mi?"
        onClose={() => setOnay(false)}
        testId="ornek-veri-sil-onay"
        actions={
          <>
            <Button data-autofocus onClick={() => setOnay(false)}>
              Vazgeç
            </Button>
            {/* Mesaj 40 kural B (M40 K5): Sil birincil değil — tehlikeli stil; Vazgeç odakta */}
            <Button className="dui-eylem--tehlikeli" icon="trash-2" disabled={busy} onClick={() => void sil()}>
              Sil
            </Button>
          </>
        }
      >
        {hata && <ResultNote ok={false}>{hata}</ResultNote>}
      </Dialog>
    </>
  )
}
