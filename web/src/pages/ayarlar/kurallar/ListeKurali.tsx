/**
 * Tur 53 P1 (Mesaj 38 notes §1) — liste türü kurallar aynı satır düzeninde; değer sütunu öğe sayısı, açılınca çipler.
 * - kod_listesi (teklif analizi evrak tipleri): çip çıkar / kod ekle / "Tüm tipler"; Kaydet'ten önce eski → yeni.
 *   Yazım `PUT /api/settings/teklif_analizi_evrak_tipleri` JSON liste; `[]` = tüm tipler (sunucu sözleşmesi).
 * - kural_listesi (nakliye kalemi kuralı): çipler salt okunur; düzenleme canlı önizlemeli Nakliye bölümünde.
 */
import { useState } from 'react'
import { Link } from 'react-router'
import { errorText } from '../../../components/ErrorBox'
import { Button, Num, TextInput } from '../../../ui'
import { useSend } from '../../yonetim/istek'
import { ayarYolu } from '../yonlendirme'
import { kodListesi, kuralYaz, type Kural } from './kuralVeri'

/** Nakliye kalemi kural alanlarının adı (NakliyeAyar aynı tabloyu kullanır). */
export const NAKLIYE_TUR_ADI: Record<string, string> = { kod: 'Malzeme kodu', ad: 'Kalem adı', malzeme_grubu: 'Malzeme grubu' }

const listeMetni = (l: string[]) => (l.length === 0 ? 'tüm tipler' : l.join(', '))

function KodListesi({ kural, onYazildi }: { kural: Kural; onYazildi?: () => void }) {
  const send = useSend()
  const mevcut = kodListesi(kural.deger)
  const [taslak, setTaslak] = useState<string[] | null>(null)
  const [yeni, setYeni] = useState('')
  const [busy, setBusy] = useState(false)
  const [not, setNot] = useState<{ ok: boolean; text: string } | null>(null)
  const liste = taslak ?? mevcut ?? []
  const degisti = taslak !== null && JSON.stringify(taslak) !== JSON.stringify(mevcut)

  function ekle() {
    const kodlar = yeni
      .split(',')
      .map((k) => k.trim())
      .filter((k) => k && !liste.includes(k))
    if (kodlar.length) setTaslak([...liste, ...kodlar])
    setYeni('')
  }

  async function kaydet() {
    setBusy(true)
    setNot(null)
    const s = await kuralYaz(send, kural, JSON.stringify(liste))
    setBusy(false)
    if (s.hata) return setNot({ ok: false, text: errorText(s.hata.mesaj) })
    setTaslak(null)
    setNot({ ok: true, text: 'Kaydedildi' })
    onYazildi?.()
  }

  return (
    <div className="dui-ayar-kural-liste" data-testid={`liste-${kural.anahtar}`}>
      {mevcut === null && <span className="dui-field__error">Kayıtlı değer okunamadı</span>}
      <ul className="dui-ayar-kural-cipler" aria-label={`${kural.ad} kodları`}>
        {liste.length === 0 ? (
          <li className="dui-ayar-kural__alt">kod yok · tüm evrak tipleri</li>
        ) : (
          liste.map((k) => (
            <li key={k} className="dui-ayar-kural-cip">
              <Num>{k}</Num>
              <Button variant="ghost" icon="x" label={`${k} kodunu çıkar`} onClick={() => setTaslak(liste.filter((x) => x !== k))} />
            </li>
          ))
        )}
      </ul>
      <div className="dui-ayar-kural-onay__ic">
        <TextInput aria-label={`${kural.ad} kod ekle`} placeholder="PO001, PO002" value={yeni} onChange={(e) => setYeni(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && ekle()} />
        <Button variant="ghost" disabled={!yeni.trim()} onClick={ekle}>
          Kod ekle
        </Button>
        <Button variant="ghost" disabled={liste.length === 0} onClick={() => setTaslak([])}>
          Tüm tipler
        </Button>
      </div>
      {degisti && (
        <div className="dui-ayar-kural-onay__ic" data-testid="liste-onay">
          <span className="dui-ayar-kural-onay__ozet">
            <span>
              <Num>{listeMetni(mevcut ?? [])}</Num> → <Num>{listeMetni(liste)}</Num>
            </span>
            <span className="dui-ayar-kural__alt">Etkilenen ekranlar: {kural.kullanan.join(' · ') || 'kayıtta bildirilmedi'}</span>
          </span>
          <span className="dui-ayar-kural-onay__eylem">
            <Button variant="primary" disabled={busy} onClick={() => void kaydet()}>
              Kaydet
            </Button>
            <Button variant="ghost" onClick={() => setTaslak(null)}>
              Vazgeç
            </Button>
          </span>
        </div>
      )}
      {not && <span className={not.ok ? 'dui-field__ok' : 'dui-field__error'}>{not.text}</span>}
    </div>
  )
}

function NakliyeKurallari({ kural }: { kural: Kural }) {
  const liste = Array.isArray(kural.deger) ? kural.deger : null
  return (
    <div className="dui-ayar-kural-liste" data-testid={`liste-${kural.anahtar}`}>
      {liste === null ? (
        <span className="dui-field__error">{kural.okumaHatasi ?? 'Kayıtlı kural okunamadı'}</span>
      ) : liste.length === 0 ? (
        <span className="dui-ayar-kural__alt">tanım yok · hiçbir kalem nakliye sayılmaz</span>
      ) : (
        <ul className="dui-ayar-kural-cipler" aria-label={`${kural.ad} listesi`}>
          {liste.map((x, i) => {
            const o = x && typeof x === 'object' ? (x as Record<string, unknown>) : {}
            const tur = typeof o.tur === 'string' ? o.tur : ''
            return (
              <li key={i} className="dui-ayar-kural-cip">
                {NAKLIYE_TUR_ADI[tur] ?? tur}: <Num>{typeof o.deger === 'string' ? o.deger : '—'}</Num>
              </li>
            )
          })}
        </ul>
      )}
      <Link className="dui-link" to={ayarYolu('kurallar', 'nakliye')}>
        Nakliye kalemi kurallarını önizlemeyle düzenle
      </Link>
    </div>
  )
}

export function ListeKurali({ kural, onYazildi }: { kural: Kural; onYazildi?: () => void }) {
  return kural.tur === 'kod_listesi' ? <KodListesi kural={kural} onYazildi={onYazildi} /> : <NakliyeKurallari kural={kural} />
}
