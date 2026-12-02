import { useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { kurulumYap, type KurulumDurumu } from './session'
import { errorText } from '../components/ErrorBox'
import { Button, Field, Icon, PickGroup, PickOption, TextInput, WelcomeScreen, metniKopyala } from '../ui'
import { URUN_ALT, URUN_KISA } from '../urun'
import { GelistiriciImzasi } from './GelistiriciImzasi'

/**
 * Tur 94-C — ilk açılış (onaylı tasarım docs/tasarim/ilk-acilis): kurulum yapılmamış ve istek bu bilgisayardan geldiğinde
 * giriş ekranı yerine çıkar. Varsayılan yönetici hesabı devralınır (kullanıcı adı + şifre); "Başla" → oturum açılır →
 * örnek veriyle Özet'e ya da İçeri aktar'a. Ofis kipinde (ozel-ag) altta diğer bilgisayarların adresi + Kopyala.
 */
type Baslangic = 'ornek' | 'excel'

function SifreKutusu({ id, value, onChange }: { id: string; value: string; onChange: (v: string) => void }) {
  const [show, setShow] = useState(false)
  return (
    <span className="dui-input">
      <input id={id} name={id} type={show ? 'text' : 'password'} autoComplete="new-password" value={value} onChange={(e) => onChange(e.target.value)} />
      <Button variant="ghost" icon={show ? 'eye-off' : 'eye'} label={show ? 'Şifreyi gizle' : 'Şifreyi göster'} aria-pressed={show} onClick={() => setShow((v) => !v)} />
    </span>
  )
}

const CUBUKLAR = [34, 42, 28, 50, 38, 46, 32, 56, 40, 48, 36, 44]

function OrnekOnizleme() {
  return (
    <span className="dui-pick__kpis">
      <span className="dui-pick__kpi" />
      <span className="dui-pick__kpi" />
      <span className="dui-pick__kpi" />
      <svg className="dui-pick__bars" viewBox="0 0 300 64" preserveAspectRatio="none" focusable="false">
        {CUBUKLAR.map((h, i) => (
          <rect key={i} className={i === 7 ? 'dui-pick__bar--on' : undefined} x={4 + i * 25} y={64 - h} width={16} height={h} />
        ))}
      </svg>
    </span>
  )
}

function ExcelOnizleme() {
  return (
    <span className="dui-pick__table">
      <span className="dui-pick__tr dui-pick__th">
        <span>Sipariş no</span>
        <span>Tedarikçi</span>
        <span>Tutar</span>
      </span>
      {[0, 1, 2].map((i) => (
        <span key={i} className="dui-pick__tr">
          <span />
          <span />
          <span />
        </span>
      ))}
    </span>
  )
}

function OfisAdresi({ adresler }: { adresler: string[] }) {
  const [olmadi, setOlmadi] = useState(false)
  if (!adresler.length) return null
  return (
    <div role="region" aria-label="Ofis erişimi" className="dui-welcome__center">
      <Icon name="network" />
      <span>Ofisteki diğer bilgisayarlar</span>
      <code data-testid="ofis-adresi">{adresler[0]}</code>
      <Button icon="copy" onClick={() => void metniKopyala(adresler.join('\n')).then((ok) => setOlmadi(!ok))}>
        {olmadi ? 'Kopyalanamadı' : 'Kopyala'}
      </Button>
    </div>
  )
}

export function IlkAcilisPage({ durum }: { durum: KurulumDurumu }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [sirket, setSirket] = useState('')
  const [kullanici, setKullanici] = useState('yonetici')
  const [sifre, setSifre] = useState('')
  const [sifre2, setSifre2] = useState('')
  const [baslangic, setBaslangic] = useState<Baslangic>('ornek')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (!kullanici.trim() || !sifre) {
      setError('Kullanıcı adı ve şifre gerekli')
      return
    }
    if (sifre !== sifre2) {
      setError('Şifreler aynı değil')
      return
    }
    setBusy(true)
    setError(null)
    try {
      const out = await kurulumYap(qc, { sirket_adi: sirket.trim(), kullanici_adi: kullanici.trim(), sifre, sifre_tekrar: sifre2, baslangic })
      navigate(out.ornekYuklendi ? '/ozet' : '/iceri-aktar', { replace: true })
    } catch (err) {
      setError(errorText(err))
      setBusy(false)
    }
  }

  return (
    <WelcomeScreen
      brand={URUN_KISA}
      product={URUN_ALT}
      title="Uçtan uca tedarik zinciri raporlama."
      foot={durum.agAdresleri.length ? <OfisAdresi adresler={durum.agAdresleri} /> : undefined}
      corner={<GelistiriciImzasi />}
    >
      <form onSubmit={onSubmit} noValidate aria-label="İlk kurulum">
        <div className="dui-welcome__fields">
          <Field label="Şirket adı">
            <TextInput name="sirket" autoComplete="organization" placeholder="Raporlarda görünecek ad" value={sirket} onChange={(e) => setSirket(e.target.value)} autoFocus />
          </Field>
          <Field label="Yönetici kullanıcı adı">
            <TextInput name="kullanici" autoComplete="username" value={kullanici} onChange={(e) => setKullanici(e.target.value)} />
          </Field>
          <Field label="Şifre">
            <SifreKutusu id="sifre" value={sifre} onChange={setSifre} />
          </Field>
          <Field label="Şifre tekrar">
            <SifreKutusu id="sifre2" value={sifre2} onChange={setSifre2} />
          </Field>
        </div>
        <PickGroup legend="Nasıl başlayalım?">
          <PickOption name="baslangic" value="ornek" checked={baslangic === 'ornek'} onChange={() => setBaslangic('ornek')} icon="flask-conical" title="Örnek veriyle dene" preview={<OrnekOnizleme />} />
          <PickOption name="baslangic" value="excel" checked={baslangic === 'excel'} onChange={() => setBaslangic('excel')} icon="file-spreadsheet" title="Kendi Excel dökümümü yükle" preview={<ExcelOnizleme />} />
        </PickGroup>
        {error && (
          <p role="alert" className="dui-field__error">
            <Icon name="circle-x" size={14} />
            {error}
          </p>
        )}
        <Button type="submit" variant="primary" className="dui-btn--block" disabled={busy}>
          {busy ? (baslangic === 'ornek' ? 'Örnek veri hazırlanıyor…' : 'Hazırlanıyor…') : 'Başla'}
          {!busy && <Icon name="arrow-right" />}
        </Button>
      </form>
    </WelcomeScreen>
  )
}
