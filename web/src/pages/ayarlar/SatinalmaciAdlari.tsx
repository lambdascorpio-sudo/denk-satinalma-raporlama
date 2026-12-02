import { useMemo, useState } from 'react'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import { Bilgi, Button, Checkbox, Field, StatusBadge, TabloSayfaGezgini, TextInput, fmtInt, useTabloSayfasi } from '../../ui'
import { arr, num, obj, str } from '../yonetim/istek'

/**
 * Tur 46-A (Mesaj 34 karar 11) — Ayarlar › Kullanıcılar düzenleyicisi · "Satınalmacı adları". Adlar dökümdeki
 * satınalmacı adlarından, sipariş sayısıyla seçilir (GET /api/users/satinalmaci-adlari, yalnız yönetici). Bir ad = bir
 * kullanıcı: başkasına bağlı ad seçilemez, nedeni yazar (asıl kapı sunucuda: 409). Kullanıcının adına benzeyen ad
 * "önerilen" olarak üstte durur. Birden çok ad bağlanabilir (eski / yeni yazım).
 */
export interface SatinalmaciAdi {
  ad: string
  siparis: number
  bagli: { id: number; ad: string } | null
}

export function parseAdListesi(raw: unknown): SatinalmaciAdi[] {
  return arr(obj(raw)?.adlar).flatMap((x) => {
    const o = obj(x)
    const ad = str(o?.ad)
    if (!o || !ad) return []
    const b = obj(o.bagli)
    const bid = num(b?.id)
    return [{ ad, siparis: num(o.siparis) ?? 0, bagli: b && bid !== null ? { id: bid, ad: str(b.ad) ?? '' } : null }]
  })
}

/** Karşılaştırma anahtarı: küçük harf, aksansız, yalnız harf/rakam ("E.KAYA" → "ekaya", "Çakır" → "cakir"). */
function katla(s: string): string {
  return s
    .toLocaleLowerCase('tr')
    .replace(/ı/g, 'i')
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/[^a-z0-9]/g, '')
}

/** Ad, kişinin adındaki (en az 3 harfli) bir parçayı içeriyorsa benzer sayılır: "Elif Kaya" ~ "EKAYA". */
export function benzerMi(kisiAdlari: string[], ad: string): boolean {
  const a = katla(ad)
  if (!a) return false
  const parcalar = kisiAdlari.flatMap((k) => k.split(/[\s._-]+/)).map(katla).filter((p) => p.length >= 3)
  return parcalar.some((p) => a.includes(p))
}

/** Tur 76 (karar: "sağdaki panel ekranı aşıyor"): ad listesi sayfalanır — 50 onay kutusu tek seferde paneli ekran
 *  boyunun üç katına uzatıyordu; fazlası sessizce kesilmez (sayfa gezgini "9–16 / 40"), arama ilk sayfaya döner. */
export const AD_SAYFA_BOYU = 8

export function SatinalmaciAdlariAlani({
  uid,
  kisiAdlari,
  mevcut,
  kisiIzni,
  busy,
  onSave,
}: {
  uid: number
  /** benzer ad önerisi için: kullanıcı adı + görünen ad */
  kisiAdlari: string[]
  mevcut: string[]
  kisiIzni: boolean | null
  busy: boolean
  onSave: (adlar: string[]) => void
}) {
  const q = useApiGet('/api/users/satinalmaci-adlari')
  const liste = useMemo(() => parseAdListesi(q.data), [q.data])
  const [secili, setSecili] = useState<string[]>(mevcut)
  const [ara, setAra] = useState('')
  const degisti = secili.length !== mevcut.length || secili.some((a, i) => a !== mevcut[i])
  const sayi = new Map(liste.map((x) => [x.ad, x.siparis]))
  const anahtar = katla(ara)
  const sirali = liste
    .filter((x) => !anahtar || katla(x.ad).includes(anahtar))
    .map((x) => ({ ...x, oneri: !secili.includes(x.ad) && !(x.bagli && x.bagli.id !== uid) && benzerMi(kisiAdlari, x.ad) }))
    .sort((a, b) => Number(b.oneri) - Number(a.oneri) || b.siparis - a.siparis || a.ad.localeCompare(b.ad, 'tr'))
  const sayfa = useTabloSayfasi(sirali, AD_SAYFA_BOYU, anahtar)
  const gosterilen = sayfa.gorunen
  const anaAd = kisiAdlari[kisiAdlari.length - 1] ?? ''

  function degistir(ad: string, acik: boolean) {
    setSecili((s) => (acik ? (s.includes(ad) ? s : [...s, ad]) : s.filter((x) => x !== ad)))
  }

  return (
    <form
      className="dui-form"
      data-testid="satinalmaci-adlari"
      onSubmit={(e) => {
        e.preventDefault()
        if (degisti) onSave(secili)
      }}
    >
      <Field
        label={
          <>
            Satınalmacı adları{' '}
            <Bilgi label="Satınalmacı adları: açıklama" title="Satınalmacı adları">
              <span className="dui-stack">
                <span>İçeri aktarılan siparişlerdeki satınalmacı adıyla eşleşir. “Benim verilerim” bu adla çalışır.</span>
                <span>Kullanıcı kendi profil menüsünde salt okunur görür. Bir ad yalnız bir kullanıcıya bağlanır.</span>
                <span>Eski ve yeni yazım (ör. E.KAYA ve EKAYA) aynı kişiye birlikte bağlanabilir.</span>
              </span>
            </Bilgi>
          </>
        }
      >
        <TextInput value={ara} onChange={(e) => setAra(e.target.value)} placeholder="Ad ara" aria-label="Satınalmacı adı ara" autoComplete="off" data-testid="satinalmaci-ara" />
      </Field>
      <span className="dui-toolbar" aria-label="Seçili satınalmacı adları">
        {secili.length === 0 ? (
          <StatusBadge kind="uyari">tanımsız</StatusBadge>
        ) : (
          secili.map((a) => (
            <span key={a} className="dui-chip">
              <span className="dui-num">{a}</span>
              {sayi.has(a) && <span className="dui-num dui-card__sub">{` · ${fmtInt(sayi.get(a)!)} sipariş`}</span>}
              <Button variant="ghost" icon="x" label={`${a} adını kaldır`} onClick={() => degistir(a, false)} />
            </span>
          ))
        )}
      </span>
      {/* Tur 47-L (KAPI kararı): kendi adıyla süzme kişi izni istemez — ad atanınca kısayol her profilde çalışır */}
      {secili.length > 0 && (
        <span className="dui-card__sub" role="note" data-testid="satinalmaci-benim-notu">
          Bu kullanıcı Benim verilerim ile kendi siparişlerini süzebilir
          {kisiIzni === false ? ' (başka satınalmacıların verisi profilinde kapalı).' : '.'}
        </span>
      )}
      <fieldset className="dui-stack" disabled={busy}>
        <legend className="dui-card__sub">Dökümdeki satınalmacı adları · sipariş</legend>
        {q.isLoading ? (
          <span className="dui-card__sub">Yükleniyor…</span>
        ) : q.error ? (
          <span className="dui-card__sub" role="alert">{errorText(q.error)}</span>
        ) : liste.length === 0 ? (
          <span className="dui-card__sub">Dökümde satınalmacı adı yok — satınalmacı sütunu içeri aktarılınca listelenir.</span>
        ) : gosterilen.length === 0 ? (
          <span className="dui-card__sub">Aramayla eşleşen ad yok.</span>
        ) : (
          gosterilen.map((x) => {
            const baskasi = x.bagli !== null && x.bagli.id !== uid
            return (
              <Checkbox
                key={x.ad}
                data-testid={`satinalmaci-secenek-${x.ad}`}
                label={
                  <>
                    <span className="dui-num">{x.ad}</span> <span className="dui-num dui-card__sub">{`· ${fmtInt(x.siparis)} sipariş`}</span>
                  </>
                }
                hint={baskasi ? `bağlı: ${x.bagli?.ad} — bir ad yalnız bir kullanıcıya bağlanır` : x.oneri ? `önerilen · “${anaAd}” ile benzer` : undefined}
                checked={secili.includes(x.ad)}
                disabled={baskasi && !secili.includes(x.ad)}
                onChange={(e) => degistir(x.ad, e.target.checked)}
              />
            )
          })
        )}
        <TabloSayfaGezgini s={sayfa} ad="Satınalmacı adları" />
      </fieldset>
      <span className="dui-toolbar">
        <Button type="submit" disabled={busy || !degisti}>
          {busy ? 'Kaydediliyor…' : 'Adları kaydet'}
        </Button>
      </span>
    </form>
  )
}
