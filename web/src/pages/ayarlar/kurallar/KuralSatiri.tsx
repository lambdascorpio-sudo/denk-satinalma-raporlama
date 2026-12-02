/**
 * Tur 53 P1 (Mesaj 38 m38-hesap-kurallari notes §1, §4) — tek kural satırı, her kuralda aynı düzen:
 *   ad + etki (sunucu açıklaması) · değer + birim · varsayılan · kullanıldığı yer · son değişiklik · eylem
 * - Değer varsayılandan farklıysa turuncu nokta + "Varsayılana dön"; dönmeden önce satır altında eski → varsayılan ve
 *   etkilenen ekranlar sorulur. Varsayılan bilinmiyorsa (sunucu null) "varsayılan bilinmiyor" ve düğme KAPALI.
 * - Değiştir: satır altında eski → yeni + etkilenen ekranlar + Kaydet (onay satırın kendisi; ayrı pencere yok).
 * - Birleşik kural (seri onay, R6): değerler farklıysa uyarı + iki değer; kaydet iki anahtara aynı değeri yazar.
 * - Liste türleri (evrak tipleri, nakliye kalemi) değer sütununda öğe sayısı; açılınca çipler (ListeKurali).
 * - Firma istisnası yalnız işaretli kuralda (bugün Onay sınırı), satırın hemen altında (FirmaIstisnasi).
 */
import { useState } from 'react'
import { errorText } from '../../../components/ErrorBox'
import { Button, Num, StatusBadge, TextInput } from '../../../ui'
import { useSend } from '../../yonetim/istek'
import { FirmaIstisnasiListesi } from './FirmaIstisnasi'
import { ListeKurali } from './ListeKurali'
import { degerMetni, kuralYaz, sayiBirim, yeniDegerDogrula, type Kural } from './kuralVeri'
import { SonDegisiklikHucre } from './SonDegisiklik'

/** Birleşik kuralın anahtarlarını kullanıcıya hangi ekranın ayarı olduğuyla söyler (kod adı yanında). */
const ANAHTAR_EKRANI: Record<string, string> = {
  toplu_onay_adet: 'Ekip',
  yonetici_seri_onay_min_onay: 'Yönetici Göstergeleri',
}

export const sayisal = (k: Pick<Kural, 'tur'>) => k.tur === 'tamsayi' || k.tur === 'sayi'

function DegerHucre({ kural }: { kural: Kural }) {
  if (kural.degerlerFarkli) {
    return (
      <span className="dui-ayar-kural__deger" data-testid="kural-deger">
        <StatusBadge kind="uyari">iki değer farklı</StatusBadge>
        {kural.anahtarlar.map((a) => (
          <span key={a.anahtar} className="dui-ayar-kural__alt">
            {ANAHTAR_EKRANI[a.anahtar] ?? a.anahtar}: <Num>{degerMetni(kural, a.deger) ?? '—'}</Num>
          </span>
        ))}
      </span>
    )
  }
  if (kural.okumaHatasi) {
    return (
      <span className="dui-ayar-kural__deger" data-testid="kural-deger" title={kural.okumaHatasi}>
        <StatusBadge kind="hata">okunamadı</StatusBadge>
      </span>
    )
  }
  const m = degerMetni(kural, kural.deger)
  return (
    <span className="dui-ayar-kural__deger" data-testid="kural-deger">
      {kural.farkli === true && <span className="dui-ayar-kural__nokta" role="img" aria-label="varsayılandan farklı" data-testid="kural-farkli" />}
      {m !== null ? <Num>{m}</Num> : <StatusBadge kind="veri-yok">ayarlanmamış</StatusBadge>}
    </span>
  )
}

type Kip = null | 'duzenle' | 'varsayilan' | 'liste'

export function KuralSatiri({ kural, vurgulu = false, onYazildi }: { kural: Kural; vurgulu?: boolean; onYazildi?: () => void }) {
  const send = useSend()
  const [kip, setKip] = useState<Kip>(null)
  const [ham, setHam] = useState('')
  const [busy, setBusy] = useState(false)
  const [not, setNot] = useState<{ ok: boolean; text: string } | null>(null)
  const liste = !sayisal(kural)
  const varsayilanBilinmiyor = kural.varsayilan === null
  // Nakliye kalemi kuralı Nakliye bölümünde canlı önizlemeyle düzenlenir; burada varsayılana (= tanım yok) dönülmez
  const donulebilir = !varsayilanBilinmiyor && kural.tur !== 'kural_listesi' && (kural.farkli === true || kural.degerlerFarkli)
  const donGoster = kural.tur !== 'kural_listesi' && (varsayilanBilinmiyor || kural.farkli === true || kural.degerlerFarkli)
  const eskiMetin = degerMetni(kural, kural.deger) ?? (kural.degerlerFarkli ? 'iki farklı değer' : 'ayarlanmamış')
  const varsayilanMetin = varsayilanBilinmiyor ? null : degerMetni(kural, kural.varsayilan)
  const dogru = kip === 'duzenle' && ham.trim() !== '' ? yeniDegerDogrula(kural, ham) : null
  const ayni = dogru?.ok === true && !kural.degerlerFarkli && kural.deger === dogru.value

  function kapat() {
    setKip(null)
    setHam('')
  }

  async function yaz(deger: number | null, varsayilanaDon: boolean) {
    setBusy(true)
    setNot(null)
    const s = await kuralYaz(send, kural, deger, varsayilanaDon)
    setBusy(false)
    if (s.hata) {
      const kismi = s.yazilan.length > 0 ? `${s.yazilan.join(', ')} yazıldı; ` : ''
      setNot({ ok: false, text: `${kismi}${s.hata.anahtar} yazılamadı: ${errorText(s.hata.mesaj)}` })
      if (s.yazilan.length > 0) onYazildi?.()
      return
    }
    kapat()
    setNot({ ok: true, text: 'Kaydedildi' })
    onYazildi?.()
  }

  const etkilenen = kural.kullanan.length > 0 ? kural.kullanan.join(' · ') : 'kayıtta bildirilmedi'

  return (
    <>
      <div
        role="row"
        id={`kural-${kural.anahtar}`}
        className={['dui-ayar-kural', vurgulu ? 'dui-ayar-kural--vurgu' : '', kip ? 'dui-ayar-kural--acik' : ''].join(' ').trim()}
        data-testid={`kural-${kural.anahtar}`}
      >
        <span role="cell" className="dui-ayar-kural__ad">
          <span className="dui-ayar-kural__baslik">
            {kural.ad}
            {kural.anahtarlar.length > 1 && (
              <span title={`Tek kural, ${kural.anahtarlar.length} ayara aynı değer yazılır`}>
                <StatusBadge kind="notr">birleşti</StatusBadge>
              </span>
            )}
          </span>
          {kural.aciklama && <span className="dui-ayar-kural__alt">{kural.aciklama}</span>}
        </span>
        <span role="cell" className="dui-ayar-kural__sag">
          <DegerHucre kural={kural} />
        </span>
        <span role="cell" className="dui-ayar-kural__sag" data-testid="kural-varsayilan">
          {varsayilanMetin !== null ? <Num>{varsayilanMetin}</Num> : <StatusBadge kind="veri-yok">varsayılan bilinmiyor</StatusBadge>}
        </span>
        <span role="cell" className="dui-ayar-kural__yer">
          {kural.kullanan.length > 0 ? kural.kullanan.join(' · ') : <span className="dui-ayar-kural__alt">bildirilmedi</span>}
        </span>
        <span role="cell">
          <SonDegisiklikHucre son={kural.son} birim={kural.birim} />
        </span>
        <span role="cell" className="dui-ayar-kural__eylem">
          {liste ? (
            <Button variant="ghost" aria-expanded={kip === 'liste'} onClick={() => setKip(kip === 'liste' ? null : 'liste')}>
              {kip === 'liste' ? 'Kapat' : 'Aç'}
            </Button>
          ) : (
            <Button variant="ghost" aria-expanded={kip === 'duzenle'} onClick={() => (kip === 'duzenle' ? kapat() : setKip('duzenle'))}>
              Değiştir
            </Button>
          )}
          {donGoster && (
            <Button
              variant="ghost"
              disabled={!donulebilir || busy}
              title={varsayilanBilinmiyor ? 'Varsayılan bilinmiyor — dönülemez' : undefined}
              onClick={() => setKip('varsayilan')}
            >
              Varsayılana dön
            </Button>
          )}
        </span>
      </div>

      {(kip === 'duzenle' || kip === 'varsayilan') && (
        <div role="row" className="dui-ayar-kural-onay" data-testid={`kural-onay-${kural.anahtar}`}>
          <div role="cell" className="dui-ayar-kural-onay__ic">
            {kip === 'duzenle' && (
              <label className="dui-ayar-kural-onay__alan">
                <span>Yeni değer{kural.birim ? ` (${kural.birim})` : ''}</span>
                <TextInput
                  autoFocus
                  inputMode={kural.tur === 'tamsayi' ? 'numeric' : 'decimal'}
                  aria-label={`${kural.ad} yeni değer`}
                  value={ham}
                  onChange={(e) => setHam(e.target.value)}
                  onKeyDown={(e) => e.key === 'Escape' && kapat()}
                />
              </label>
            )}
            <span className="dui-ayar-kural-onay__ozet" data-testid="kural-onay-ozet">
              {kip === 'varsayilan' ? (
                <>
                  <Num>{eskiMetin}</Num> → <Num>{varsayilanMetin ?? '—'}</Num> <span className="dui-ayar-kural__alt">(varsayılan)</span>
                </>
              ) : dogru?.ok ? (
                <>
                  <Num>{eskiMetin}</Num> → <Num>{sayiBirim(dogru.value, kural.birim)}</Num>
                </>
              ) : dogru ? (
                <span className="dui-field__error" role="alert">
                  {dogru.error}
                </span>
              ) : (
                <span className="dui-ayar-kural__alt">şu an {eskiMetin}</span>
              )}
              <span className="dui-ayar-kural__alt">Etkilenen ekranlar: {etkilenen}</span>
              {kural.anahtarlar.length > 1 && (
                <span className="dui-ayar-kural__alt">
                  Aynı değer {kural.anahtarlar.map((a) => `${ANAHTAR_EKRANI[a.anahtar] ?? a.anahtar} (${a.anahtar})`).join(' ve ')} ayarına yazılır.
                </span>
              )}
            </span>
            <span className="dui-ayar-kural-onay__eylem">
              {kip === 'varsayilan' ? (
                <Button variant="primary" disabled={busy || !donulebilir} onClick={() => void yaz(null, true)}>
                  Varsayılana dön
                </Button>
              ) : (
                <Button variant="primary" disabled={busy || !dogru?.ok || ayni} onClick={() => dogru?.ok && void yaz(dogru.value, false)}>
                  Kaydet
                </Button>
              )}
              <Button variant="ghost" onClick={kapat}>
                Vazgeç
              </Button>
            </span>
          </div>
        </div>
      )}

      {kip === 'liste' && (
        <div role="row" className="dui-ayar-kural-onay" data-testid={`kural-liste-${kural.anahtar}`}>
          <div role="cell" className="dui-ayar-kural-onay__ic">
            <ListeKurali kural={kural} onYazildi={onYazildi} />
          </div>
        </div>
      )}

      {not && (
        <div role="row" className="dui-ayar-kural-not">
          <span role={not.ok ? 'status' : 'alert'} className={not.ok ? 'dui-field__ok' : 'dui-field__error'}>
            {not.text}
          </span>
        </div>
      )}

      {kural.firmaIstisnasi !== null && <FirmaIstisnasiListesi kural={kural} onYazildi={onYazildi} />}
    </>
  )
}
