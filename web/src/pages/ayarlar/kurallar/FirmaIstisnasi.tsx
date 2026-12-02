/**
 * Tur 53 P1 (Mesaj 38 notes §5) — firma istisnaları kuralın HEMEN altında (bugün yalnız Onay sınırı, PLAN §0).
 * Her istisna: firma · değer · kim/ne zaman (denetim kaydından; yoksa "kayıt yok") · Kaldır (satır altında onay).
 * Firma ekle tek satır: firma seç + değer → `PUT /api/settings/onay_siniri:<firma_id>` (mevcut uç). Kaldır = boş değer
 * (firma genel sınıra döner; genel sınır yoksa o firmada kart kilitli — metin bunu söyler).
 */
import { useMemo, useState } from 'react'
import { useApiGetWithBasis } from '../../../api/query'
import { errorText } from '../../../components/ErrorBox'
import { Button, Num, Select, TextInput } from '../../../ui'
import { arr, num, obj, str, useSend } from '../../yonetim/istek'
import { degerMetni, istisnaYaz, sayiBirim, yeniDegerDogrula, type FirmaIstisnasi, type Kural } from './kuralVeri'
import { SonDegisiklikHucre } from './SonDegisiklik'

interface Firma {
  id: number
  ad: string
}

function firmalar(raw: unknown): Firma[] {
  return arr(raw).flatMap((r) => {
    const o = obj(r)
    const id = num(o?.id)
    return o && id !== null ? [{ id, ad: str(o.name) ?? str(o.code) ?? `#${id}` }] : []
  })
}

const firmaAdi = (i: FirmaIstisnasi) => i.firmaAdi ?? i.firmaKodu ?? `#${i.firmaId}`

function IstisnaSatiri({ kural, ist, onYazildi }: { kural: Kural; ist: FirmaIstisnasi; onYazildi?: () => void }) {
  const send = useSend()
  const [soru, setSoru] = useState(false)
  const [busy, setBusy] = useState(false)
  const [hata, setHata] = useState<string | null>(null)
  const genel = degerMetni(kural, kural.deger)

  async function kaldir() {
    setBusy(true)
    setHata(null)
    try {
      await istisnaYaz(send, ist.anahtar, null)
      setSoru(false)
      onYazildi?.()
    } catch (e) {
      setHata(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div role="row" className="dui-ayar-kural dui-ayar-kural--istisna" data-testid={`istisna-${ist.firmaId}`} id={`kural-${ist.anahtar}`}>
        <span role="cell" className="dui-ayar-kural__ad">
          <span className="dui-ayar-kural__baslik">{firmaAdi(ist)}</span>
          <span className="dui-ayar-kural__alt">firma istisnası</span>
        </span>
        <span role="cell" className="dui-ayar-kural__sag">
          <Num>{ist.deger !== null ? sayiBirim(ist.deger, kural.birim) : '—'}</Num>
        </span>
        <span role="cell" className="dui-ayar-kural__sag dui-ayar-kural__alt">
          genel: {genel ?? 'ayarlanmamış'}
        </span>
        <span role="cell" />
        <span role="cell">
          <SonDegisiklikHucre son={ist.son} birim={kural.birim} />
        </span>
        <span role="cell" className="dui-ayar-kural__eylem">
          <Button variant="ghost" disabled={busy} onClick={() => setSoru(true)}>
            Kaldır
          </Button>
        </span>
      </div>
      {(soru || hata) && (
        <div role="row" className="dui-ayar-kural-onay" data-testid={`istisna-onay-${ist.firmaId}`}>
          <div role="cell" className="dui-ayar-kural-onay__ic">
            <span className="dui-ayar-kural-onay__ozet">
              <span>
                {firmaAdi(ist)} istisnası kalkar; bu firmada {genel !== null ? <>genel sınır <Num>{genel}</Num> geçerli olur</> : 'genel sınır yok, kart kilitli kalır'}.
              </span>
              <span className="dui-ayar-kural__alt">Etkilenen ekranlar: {kural.kullanan.join(' · ') || 'kayıtta bildirilmedi'}</span>
              {hata && (
                <span className="dui-field__error" role="alert">
                  {hata}
                </span>
              )}
            </span>
            <span className="dui-ayar-kural-onay__eylem">
              <Button variant="primary" disabled={busy} onClick={() => void kaldir()}>
                Kaldır
              </Button>
              <Button
                variant="ghost"
                onClick={() => {
                  setSoru(false)
                  setHata(null)
                }}
              >
                Vazgeç
              </Button>
            </span>
          </div>
        </div>
      )}
    </>
  )
}

function FirmaEkle({ kural, onYazildi }: { kural: Kural; onYazildi?: () => void }) {
  const send = useSend()
  const q = useApiGetWithBasis('/api/analytics/companies')
  const mevcut = useMemo(() => new Set((kural.firmaIstisnasi ?? []).map((i) => i.firmaId)), [kural.firmaIstisnasi])
  const secenek = useMemo(() => firmalar(q.data?.data).filter((f) => !mevcut.has(f.id)), [q.data, mevcut])
  const [firma, setFirma] = useState('')
  const [ham, setHam] = useState('')
  const [busy, setBusy] = useState(false)
  const [not, setNot] = useState<{ ok: boolean; text: string } | null>(null)
  const dogru = ham.trim() !== '' ? yeniDegerDogrula(kural, ham) : null

  async function ekle() {
    if (!dogru?.ok || !firma) return
    setBusy(true)
    setNot(null)
    try {
      await istisnaYaz(send, `${kural.anahtar}:${firma}`, dogru.value)
      setFirma('')
      setHam('')
      setNot({ ok: true, text: 'Firma istisnası eklendi' })
      onYazildi?.()
    } catch (e) {
      setNot({ ok: false, text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div role="row" className="dui-ayar-kural-ekle" data-testid="istisna-ekle">
      <div role="cell" className="dui-ayar-kural-onay__ic">
        <Select
          aria-label="İstisna firması"
          value={firma}
          disabled={!q.isSuccess || secenek.length === 0}
          onChange={(e) => setFirma(e.target.value)}
          options={[
            { value: '', label: q.isError ? 'firmalar alınamadı' : q.isPending ? 'firmalar yükleniyor' : secenek.length === 0 ? 'eklenecek firma yok' : 'Firma seçin' },
            ...secenek.map((f) => ({ value: String(f.id), label: f.ad })),
          ]}
        />
        <TextInput inputMode="decimal" aria-label="İstisna değeri" placeholder={kural.birim ?? ''} value={ham} onChange={(e) => setHam(e.target.value)} />
        {dogru && !dogru.ok && (
          <span className="dui-field__error" role="alert">
            {dogru.error}
          </span>
        )}
        <Button disabled={busy || !firma || !dogru?.ok} onClick={() => void ekle()}>
          Firma ekle
        </Button>
        {not && <span className={not.ok ? 'dui-field__ok' : 'dui-field__error'}>{not.text}</span>}
      </div>
    </div>
  )
}

export function FirmaIstisnasiListesi({ kural, onYazildi }: { kural: Kural; onYazildi?: () => void }) {
  const liste = kural.firmaIstisnasi ?? []
  return (
    <>
      {liste.map((i) => (
        <IstisnaSatiri key={i.anahtar} kural={kural} ist={i} onYazildi={onYazildi} />
      ))}
      <FirmaEkle kural={kural} onYazildi={onYazildi} />
    </>
  )
}
