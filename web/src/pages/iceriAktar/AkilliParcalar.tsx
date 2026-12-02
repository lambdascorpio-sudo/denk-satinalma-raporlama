/**
 * Akıllı içe aktarma parçaları (Mesaj 13: m13-tanima · m13-pano · m13-kapi). Sihirbazın ve eşleme panosunun ÜSTÜNE
 * gelir; Mesaj 11 panosu korunur. Hiçbir parça kendiliğinden uygulamaz: tür, profil ve eşleme kullanıcı onayıyla.
 * Metinlerdeki sayılar sunucudan (motor eşiği dahil); arayüz sabit eşik yazmaz (KAPI kararı 1).
 */
import { useState } from 'react'
import { Button, Card, Icon, InfoTip, MiniTable, NoticeCard, Num, Segmented, Select, StatusBadge, TextArea, fmtInt, useMedia, MQ_PHONE } from '../../ui'
import type { VeriTuru } from './veri'
import { KADEME_AD, type AlanTanima, type DosyaZekasi, type Kapi, type KontrolToplami, type ProfilOneri, type TurOnerisi } from './akilli'

const sayi = (x: number | null) => (x === null ? 'veri yok' : x.toLocaleString('tr-TR', { maximumFractionDigits: 2 }))

// ── Dosya kartları (çoklu bırakma) ─────────────────────────────────────────

export interface DosyaKarti {
  id: number
  ad: string
  durum: 'okunuyor' | 'hazir' | 'hata'
  hata: string | null
  parola: boolean
  satir: number | null
  sutun: number | null
  turOnerisi: TurOnerisi | null
  profil: ProfilOneri | null
  dosya: DosyaZekasi | null
}

export function DosyaKartlari({
  kartlar,
  aktif,
  types,
  onSec,
  onKaldir,
}: {
  kartlar: DosyaKarti[]
  aktif: number | null
  types: VeriTuru[]
  onSec: (id: number) => void
  onKaldir: (id: number) => void
}) {
  const hazir = kartlar.filter((k) => k.durum === 'hazir').length
  const hata = kartlar.filter((k) => k.durum === 'hata').length
  return (
    <div className="dui-stack" data-testid="dosya-kartlari">
      <span className="dui-card__sub">
        <Num>{fmtInt(kartlar.length)}</Num> dosya · <Num>{fmtInt(hazir)}</Num> hazır{hata ? ` · ${fmtInt(hata)} açılamadı` : ''} · her dosya ayrı denenir ve ayrı uygulanır
      </span>
      {kartlar.map((k) => (
        <Card key={k.id} title={<><Icon name="file-spreadsheet" /> {k.ad}</>} gap="tight" right={k.id === aktif ? <StatusBadge kind="iyilesiyor">seçili</StatusBadge> : undefined}>
          {k.durum === 'okunuyor' && <span className="dui-card__sub">Okunuyor…</span>}
          {k.durum === 'hata' && (
            <div role="alert" className="dui-stack dui-ia-ara-1">
              <strong>{k.parola ? 'Açılamadı: dosya parola korumalı' : `Açılamadı: ${k.hata ?? 'bilinmeyen hata'}`}</strong>
              <span className="dui-card__sub">
                Diğer dosyalar etkilenmez.{k.parola ? ' Excel’de parolayı kaldırıp kaydedin, sonra yeniden bırakın.' : ''}
              </span>
              <span>
                <Button icon="x" onClick={() => onKaldir(k.id)}>
                  Listeden kaldır
                </Button>
              </span>
            </div>
          )}
          {k.durum === 'hazir' && (
            <div className="dui-stack dui-ia-ara-1">
              <Num>{`${fmtInt(k.satir) ?? '—'} satır · ${fmtInt(k.sutun) ?? '—'} sütun`}</Num>
              {k.turOnerisi && <TurSatiri oneri={k.turOnerisi} types={types} />}
              <ProfilSeridi profil={k.profil} />
              {k.dosya && <OkumaSatiri dosya={k.dosya} />}
              {k.id !== aktif && (
                <span>
                  <Button icon="arrow-right" onClick={() => onSec(k.id)}>
                    Bu dosyayla devam
                  </Button>
                </span>
              )}
            </div>
          )}
        </Card>
      ))}
    </div>
  )
}

function turAdlari(oneri: TurOnerisi, types: VeriTuru[]) {
  return oneri.veriTurleri.map((k) => types.find((t) => t.key === k)?.label ?? k)
}

function TurSatiri({ oneri, types }: { oneri: TurOnerisi; types: VeriTuru[] }) {
  if (oneri.uymuyor)
    return (
      <span>
        Veri türü: <strong>bilinen bir türe uymuyor</strong> <StatusBadge kind="uyari">elle seçin</StatusBadge>
      </span>
    )
  return (
    <span>
      Veri türü: <strong>{turAdlari(oneri, types).join(' ya da ')}</strong> <StatusBadge kind={oneri.emin ? 'iyilesiyor' : 'uyari'}>{oneri.emin ? 'kesin' : 'öneri'}</StatusBadge>
      {oneri.kanit[0] ? <span className="dui-card__sub">{` · ${oneri.kanit[0]}`}</span> : null}
    </span>
  )
}

/** Profil şeridi: "Profil X · 33/35 tanıdık · 2 yeni · 1 kaybolan" (dosyadaki başlık = ortak + yeni). */
export function ProfilSeridi({ profil, uygulandi }: { profil: ProfilOneri | null; uygulandi?: boolean }) {
  if (!profil) return <span className="dui-card__sub">Profil: yeni profil · kayıtlı eşlemelerden hiçbiri bu başlıklara uymadı</span>
  const dosyada = profil.ortak + profil.yeniSutunlar.length
  return (
    <span data-testid="profil-seridi">
      Profil: <strong>{profil.ad ?? `#${profil.sablonId}`}</strong>
      {uygulandi ? ' uygulandı' : ''}
      {' · '}
      <Num>{`${fmtInt(profil.ortak)}/${fmtInt(dosyada)} tanıdık`}</Num>
      {profil.yeniSutunlar.length > 0 && (
        <>
          {' · '}
          <Num>{fmtInt(profil.yeniSutunlar.length)}</Num> yeni ({profil.yeniSutunlar.join(', ')})
        </>
      )}
      {profil.kaybolanBasliklar.length > 0 && (
        <>
          {' · '}
          <Num>{fmtInt(profil.kaybolanBasliklar.length)}</Num> kaybolan
        </>
      )}
    </span>
  )
}

const AYIKLAMA: Record<string, string> = { toplam: 'toplam satırı', ara_toplam: 'ara toplam', alt_bilgi: 'alt bilgi', bos: 'boş satır' }

function OkumaSatiri({ dosya }: { dosya: DosyaZekasi }) {
  const top = dosya.ayiklanan.filter((a) => a.tur === 'toplam' || a.tur === 'ara_toplam').length
  return (
    <span className="dui-card__sub">
      Okuma: başlık satırı <Num>{fmtInt((dosya.baslikSatiri ?? 0) + 1)}</Num>
      {dosya.baslikSatirSayisi === 2 ? ' · iki satırlı başlık birleştirildi' : ''}
      {dosya.ustSatirlar.length ? ` · üstteki ${fmtInt(dosya.ustSatirlar.length)} satır atlandı` : ''}
      {top ? ` · ${fmtInt(top)} toplam satırı çıkarıldı` : ''}
    </span>
  )
}

/**
 * Başlık satırı tespiti: atlanan ve çıkarılan satırlar gri; başlık satırı vurgulu. Gizli temizlik yok.
 * 15C "Başlık satırını değiştir" (m13-tanima A/B): otomatik bulunan satır yanlışsa kullanıcı ilk satırlardan birini seçer;
 * önizleme o satırla YENİDEN istenir (otomatik_baslik=false + header_row). Seçim açıkça yazılır, otomatiğe dönülebilir.
 */
export function OkumaOzeti({
  dosya,
  basliklar,
  onBaslikSec,
  busy = false,
}: {
  dosya: DosyaZekasi
  basliklar: string[]
  /** satır (0 tabanlı) → o satırla yeniden oku; null → otomatik öneriye dön */
  onBaslikSec?: (satir: number | null) => void
  busy?: boolean
}) {
  const [aciik, setAcik] = useState(false)
  const [secim, setSecim] = useState<string>('')
  if (dosya.baslikSatiri === null) return null
  const satirlar: { no: number; metin: string; not: string; gri: boolean }[] = [
    ...dosya.ustSatirlar.map((u) => ({ no: u.satir + 1, metin: u.metin || '(boş)', not: 'atlandı · başlık yazısı', gri: true })),
    // 16D: başlıksız okumada başlık satırı yok — sütun adları sıra numarasıyla, 1. satır kayıt
    ...(dosya.baslikYok
      ? []
      : [{ no: dosya.baslikSatiri + 1, metin: basliklar.join(' · '), not: dosya.baslikSatirSayisi === 2 ? 'başlık satırı (iki satır birleşti)' : 'başlık satırı', gri: false }]),
    ...dosya.ayiklanan.filter((a) => a.tur !== 'bos').map((a) => ({ no: a.satir + 1, metin: a.metin, not: `çıkarıldı · ${AYIKLAMA[a.tur] ?? a.tur}`, gri: true })),
  ]
  if (satirlar.length === 1 && !dosya.kanit && !onBaslikSec) return null
  if (satirlar.length === 0) return null // 16D başlıksız + atlanan/çıkarılan satır yok: gösterilecek satır yok (soru anlatır)
  const secenekler = dosya.ilkSatirlar.filter((u) => u.satir !== dosya.baslikSatiri)
  return (
    <div className="dui-stack dui-ia-ara-2" data-testid="okuma-ozeti">
      <MiniTable
        tabloAdi="Okunan satırlar"
        label="Okunan satırlar"
        head={['Satır', 'İçerik', 'Durum']}
        turler={['sayi', 'metin', 'metin']}
        rows={satirlar.map((s) => ({
          key: `${s.no}-${s.not}`,
          ozellik: { className: s.gri ? 'dui-card__sub' : undefined, 'data-gri': s.gri ? 'true' : undefined },
          cells: [fmtInt(s.no), s.gri ? s.metin : <strong key="m">{s.metin}</strong>, s.not],
        }))}
      />
      {dosya.kanit && !dosya.baslikYok && <span className="dui-card__sub">Neden {fmtInt(dosya.baslikSatiri + 1)}. satır? {dosya.kanit}</span>}
      {onBaslikSec && !dosya.baslikYok && (
        <div className="dui-toolbar" data-testid="baslik-degistir">
          {dosya.elle && <StatusBadge kind="uyari">başlık satırını siz seçtiniz</StatusBadge>}
          {dosya.elle && dosya.oneriSatiri !== null && (
            <Button icon="undo-2" disabled={busy} onClick={() => onBaslikSec(null)}>
              {`Otomatik öneriye dön (${fmtInt(dosya.oneriSatiri + 1)}. satır)`}
            </Button>
          )}
          {!aciik ? (
            <Button icon="grid-3x3" disabled={busy || secenekler.length === 0} onClick={() => setAcik(true)}>
              Başlık satırını değiştir
            </Button>
          ) : (
            <>
              <Select
                aria-label="Başlık satırı"
                value={secim}
                onChange={(e) => setSecim(e.target.value)}
                options={[
                  { value: '', label: 'Satır seçin…' },
                  ...secenekler.map((u) => ({ value: String(u.satir), label: `${fmtInt(u.satir + 1)}. satır · ${u.metin || '(boş)'}` })),
                ]}
              />
              <Button
                variant="primary"
                icon="refresh-cw"
                disabled={busy || secim === ''}
                onClick={() => {
                  onBaslikSec(Number(secim))
                  setAcik(false)
                  setSecim('')
                }}
              >
                {busy ? 'Okunuyor…' : 'Bu satırla yeniden oku'}
              </Button>
              <Button disabled={busy} onClick={() => setAcik(false)}>
                Vazgeç
              </Button>
            </>
          )}
          {aciik && <span className="dui-card__sub">Seçilen satır tek satırlı başlık olur; altındaki toplam satırları yeniden aranır.</span>}
        </div>
      )}
    </div>
  )
}

/** 16F: okuma durumu — okunuyor (dönen simge, ekran okuyucuya duyurulur) ya da okundu. Takılı kalmaz: `busy` gerçek istekten. */
export function OkumaDurumu({ busy }: { busy: boolean }) {
  return busy ? (
    <span className="dui-card__sub" role="status" aria-live="polite" data-testid="okuma-durumu" data-durum="okunuyor">
      <Icon name="loader-circle" className="dui-spin" /> okunuyor…
    </span>
  ) : (
    <span role="status" aria-live="polite" data-testid="okuma-durumu" data-durum="okundu">
      <StatusBadge kind="normal">okundu</StatusBadge>
    </span>
  )
}

/** 16D: "İlk satır: başlık / veri" sorusu yanıt bekliyor mu? Motor emin değil (null) ve kullanıcı seçmedi → Devam kapalı. */
export function ilkSatirSorusuBekliyor(dosya: DosyaZekasi | null | undefined): boolean {
  // baslikKanit boşsa sunucu tespit göndermedi (16D öncesi yanıt) — soru yok, engel yok
  return !!dosya && dosya.baslikKanit.length > 0 && dosya.baslikVar === null && !dosya.baslikSecildi && !dosya.elle && dosya.baslikSatiri !== null
}

/**
 * 16D "İlk satır: başlık / veri" (ERP dökümünde başlık satırı olmayabilir). Motor ilk satırı kanıtla sınıflar
 * (tarih/sayı/VKN/kod hücreleri ve alttaki satırlarla aynı tip → veri; bilinen başlık/tip farkı → başlık). Emin değilse
 * soru ZORUNLUDUR (Devam kapalı); eminse seçim gösterilir ve değiştirilebilir. Seçim önizlemeyi yeniden ister
 * (`baslik_yok`); "Başlık satırını değiştir" (15C) yalnız "başlık" seçiliyken kullanılır.
 */
export function IlkSatirSorusu({
  dosya,
  onSec,
  busy = false,
  bekleyen = null,
}: {
  dosya: DosyaZekasi
  onSec: (baslikYok: boolean) => void
  busy?: boolean
  /** 16F: kullanıcının az önce seçtiği, yanıtı beklenen seçim (true = veri) — yanıt gelene kadar seçili görünür */
  bekleyen?: boolean | null
}) {
  const bekliyor = bekleyen === null && ilkSatirSorusuBekliyor(dosya)
  const deger: 'baslik' | 'veri' | '' = bekleyen !== null ? (bekleyen ? 'veri' : 'baslik') : bekliyor ? '' : dosya.baslikYok ? 'veri' : 'baslik'
  const sizin = bekleyen !== null || dosya.baslikSecildi || dosya.elle
  const kaynak = sizin ? 'sizin seçiminiz' : dosya.baslikVar === null ? null : 'dosyadan anlaşıldı'
  // 16F: seçenekler hiçbir zaman devre dışı (üstü çizili) görünmez — okuma sürerken yalnız tıklama alınmaz + dönen simge
  const secenekler = [
    { value: 'baslik' as const, label: 'Başlık' },
    { value: 'veri' as const, label: 'Veri (başlık yok)' },
  ]
  const aciklama =
    deger === 'veri'
      ? '1. satır kayıt olarak yazılır; sütunlar sıra numarasıyla (Sütun 1, Sütun 2 …), eşleme içerikten önerilir.'
      : deger === 'baslik'
        ? '1. satır sütun adı olarak okunur; kayıt olarak yazılmaz.'
        : '1. satır sütun adı mı, ilk kayıt mı? Seçin.'
  const govde = (
    <span className="dui-stack dui-ia-ara-1" data-testid="ilk-satir-sorusu" data-bekliyor={bekliyor ? 'true' : undefined}>
      <span className="dui-toolbar">
        <span>İlk satır:</span>
        <Segmented<'baslik' | 'veri' | ''>
          label="İlk satır başlık mı veri mi"
          value={deger}
          options={secenekler}
          busy={busy}
          onChange={(v) => v && v !== deger && onSec(v === 'veri')}
        />
        {busy ? <OkumaDurumu busy /> : kaynak && <StatusBadge kind={sizin ? 'uyari' : 'notr'}>{kaynak}</StatusBadge>}
        {dosya.baslikKanit.length > 0 && <InfoTip label="İlk satır kanıtı">{dosya.baslikKanit.join(' · ')}</InfoTip>}
      </span>
      <span className="dui-card__sub">{aciklama}</span>
    </span>
  )
  return bekliyor ? (
    <NoticeCard kind="kismi" title="İlk satır başlık mı, veri mi? — seçin">
      {govde}
    </NoticeCard>
  ) : (
    govde
  )
}

/**
 * Hiçbir türe uymayan dosya (m13-tanima C): motor en iyi türün puanını kendi eşiğinin altında bulduysa tür ÖNERİLMEZ.
 * Neden (her türün puanı + ne bulundu) yazılır; kullanıcı türü elle seçer (seçim eşleme panosunu açar, eksik zorunlu
 * alanlar yine eksik kalır). Eşik ve puanlar sunucudan (KAPI kararı 1: arayüz sabit eşik yazmaz).
 */
export function TurUymuyorKarti({ oneri, types, dt, onayli, onSec }: { oneri: TurOnerisi; types: VeriTuru[]; dt: string; onayli: boolean; onSec: (dt: string) => void }) {
  const ad = (k: string) => types.find((t) => t.key === k)?.label ?? k
  const secenek = types.filter((t) => oneri.adaylar.some((a) => a.veriTurleri.includes(t.key)) || oneri.adaylar.length === 0)
  return (
    <NoticeCard kind="kismi" title="Bu dosya bilinen bir türe uymuyor">
      <span className="dui-stack dui-ia-ara-6" data-testid="tur-uymuyor">
        <span className="dui-card__sub">
          {`En yakın tür ${fmtInt(oneri.puan)} puan; tür önerisi için en az ${fmtInt(oneri.uyumEsigi)} puan gerekir. Tür siz seçmeden uygulanmaz.`}
        </span>
        {oneri.adaylar.length > 0 && (
          <MiniTable
            tabloAdi="Türlere uyum"
            label="Türlere uyum"
            head={['En yakın tür', 'Puan', 'Ne bulundu']}
            turler={['metin', 'sayi', 'metin']}
            rows={oneri.adaylar.map((a) => ({ key: a.tur, cells: [a.veriTurleri.map(ad).join(' ya da '), fmtInt(a.puan), a.kanit.join(' · ') || '—'] }))}
          />
        )}
        <span className="dui-toolbar" role="group" aria-label="Türü kendim seçeyim">
          <span className="dui-card__sub">Türü kendim seçeyim:</span>
          {secenek.map((t) => (
            <Button key={t.key} icon="layers" variant={onayli && dt === t.key ? 'primary' : 'default'} onClick={() => onSec(t.key)}>
              {t.label}
            </Button>
          ))}
        </span>
        <span className="dui-card__sub">Seçerseniz eşleme panosu açılır; zorunlu alanlar dosyada yoksa yine eksik kalır.</span>
      </span>
    </NoticeCard>
  )
}

/** Tür onaylanır, seçilmez: kanıtıyla gelir, bir tıkla onaylanır (türün birden çok seçeneği varsa her biri bir düğme). */
export function TurOnerisiKarti({ oneri, types, dt, onayli, onOnayla }: { oneri: TurOnerisi; types: VeriTuru[]; dt: string; onayli: boolean; onOnayla: (dt: string) => void }) {
  const secenek = oneri.veriTurleri.filter((k) => types.some((t) => t.key === k))
  if (!secenek.length) return null
  return (
    <NoticeCard kind="bilgi" title={onayli && secenek.includes(dt) ? 'Veri türü onaylandı' : 'Veri türü dosyadan okundu — onaylayın'}>
      <span className="dui-stack dui-ia-ara-6">
        <TurSatiri oneri={oneri} types={types} />
        {oneri.kanit.slice(1).map((k) => (
          <span key={k} className="dui-card__sub">
            {k}
          </span>
        ))}
        <span className="dui-toolbar">
          {secenek.map((k) => {
            const ad = types.find((t) => t.key === k)?.label ?? k
            return (
              <Button key={k} icon="check" variant={onayli && dt === k ? 'primary' : 'default'} onClick={() => onOnayla(k)}>
                {`Onayla: ${ad}`}
              </Button>
            )
          })}
        </span>
      </span>
    </NoticeCard>
  )
}

// ── Eşleme panosu: seviye + kanıt ──────────────────────────────────────────

const ROZET: Record<AlanTanima['kademe'], 'iyilesiyor' | 'uyari' | 'notr' | 'tehlike'> = { KESIN: 'iyilesiyor', ONERI: 'uyari', YOK: 'notr', ADAY_YOK: 'tehlike' }

/** Seviye rozeti + kanıt satırları: masaüstünde üzerine gelince/odakta (InfoTip), telefonda açık. */
export function SeviyeKanit({ a, alanAdi }: { a: AlanTanima; alanAdi: string }) {
  const telefon = useMedia(MQ_PHONE)
  const satirlar = a.kanitlar.length ? a.kanitlar.map((k) => k.metin) : a.kanit ? [a.kanit] : []
  const baslik = a.kademe === 'KESIN' ? 'Neden kesin?' : a.kademe === 'ONERI' ? 'Neden yalnız öneri?' : 'Kanıt'
  const govde = (
    <>
      <strong>{baslik}</strong>
      {satirlar.map((m) => (
        <span key={m} className="dui-ia-blok">
          {m}
        </span>
      ))}
      {a.oneriNedeni && <span className="dui-ia-blok">{a.oneriNedeni}</span>}
    </>
  )
  return (
    <span className="dui-pairrow__state" data-kademe={a.kademe} data-testid={`seviye-${alanAdi}`}>
      <StatusBadge kind={ROZET[a.kademe]}>{KADEME_AD[a.kademe]}</StatusBadge>
      {satirlar.length > 0 &&
        (telefon ? (
          <span className="dui-card__sub" data-testid={`kanit-${alanAdi}`}>
            {govde}
          </span>
        ) : (
          <InfoTip label={`${alanAdi} kanıtı`} align="end" testId={`kanit-${alanAdi}`}>
            {govde}
          </InfoTip>
        ))}
    </span>
  )
}

/** "Neden boş": motor dolduramadığı alanda eşit uygun adayları ve farkı gösterir; seçim kullanıcıda. */
export function AdayTablosu({ alanAdi, a, basliklar, onSec }: { alanAdi: string; a: AlanTanima; basliklar: string[]; onSec: (sutun: number) => void }) {
  const ad = (c: number, b: string | null) => b || basliklar[c] || `${c + 1}. sütun`
  return (
    <div className="dui-stack dui-ia-ara-6" data-testid={`adaylar-${alanAdi}`}>
      <span>
        <StatusBadge kind="tehlike">aday yok</StatusBadge> <strong>{alanAdi} neden boş?</strong>{' '}
        <span className="dui-card__sub">{`${fmtInt(a.adaylar.length)} sütun aynı derecede uygun; biri seçilirse diğeri serbest alan olur.`}</span>
      </span>
      <MiniTable
        tabloAdi={`${alanAdi} adayları`}
        label={`${alanAdi} adayları`}
        head={['Sütun', 'Dolu', 'Farklı değer', 'Kayıtlarla örtüşme', '']}
        turler={['metin', 'sayi', 'sayi', 'sayi', 'durum']}
        rows={a.adaylar.map((d) => ({
          key: String(d.sutun),
          cells: [
            ad(d.sutun, d.baslik),
            d.doluluk === null ? 'veri yok' : `%${fmtInt(d.doluluk)}`,
            fmtInt(d.farkli) ?? 'veri yok',
            <span key="o" title={d.ortusme?.metin}>
              {d.ortusme ? `%${fmtInt(d.ortusme.oran)} (${fmtInt(d.ortusme.sayi)}/${fmtInt(d.ortusme.toplam)})` : 'kanıt yok'}
            </span>,
            <Button key="s" onClick={() => onSec(d.sutun)}>{`${ad(d.sutun, d.baslik)}’ı seç`}</Button>,
          ],
        }))}
      />
      {a.fark !== null && a.esik !== null && (
        <span className="dui-card__sub">{`Fark ${sayi(a.fark)} puan: kesin demek için en az ${sayi(a.esik)} puan fark gerekir.`}</span>
      )}
    </div>
  )
}

// ── Önce dene: kontrol toplamı + güvenlik kapısı ───────────────────────────

export function KontrolSatiri({ k }: { k: KontrolToplami }) {
  return (
    <div data-testid="kontrol-toplami">
      {k.esit ? (
        <span>
          <Icon name="check" /> Kontrol toplamı: kayıtların toplamı = dosya toplamı{' '}
          <Num>{k.sutunlar.map((s) => sayi(s.dosya)).join(' · ')}</Num>
        </span>
      ) : (
        <NoticeCard kind="kismi" title="Kontrol toplamı tutmuyor">
          {k.uyari}
        </NoticeCard>
      )}
    </div>
  )
}

const ORAN = (o: number | null) => (o === null ? '—' : o >= 1 ? `${sayi(Math.round(o * 10) / 10)}×` : `1 / ${sayi(Math.round((1 / o) * 10) / 10)}`)

/** Güvenlik kapısı kartı: uyarı ya düzeltme (Eşlemeyi aç) ya gerekçe (Yine de uygula) ister; gerekçe denetim kaydına. */
export function KapiKarti({ kapi, gerekce, onGerekce, onEslemeyiAc }: { kapi: Kapi; gerekce: string; onGerekce: (v: string) => void; onEslemeyiAc: () => void }) {
  if (!kapi.uyarilar.length) {
    return (
      <span className="dui-card__sub" data-testid="kapi-kart">
        <Icon name="check" /> Güvenlik kapısı: {kapi.metin ?? 'uyarı yok'}
      </span>
    )
  }
  return (
    <div role="alert" data-testid="kapi-kart">
      <NoticeCard kind="kismi" title={`${kapi.oncekiRunId !== null ? 'Önceki yüklemeye göre olağan dışı' : 'Güvenlik kapısı uyarısı'}: ${fmtInt(kapi.uyarilar.length)} ölçü`}>
        <span className="dui-stack dui-ia-ara-2">
          {kapi.uyarilar.map((u) => (
            <span key={u.olcu}>{u.metin}</span>
          ))}
          {/* 17A: kapı metni (karşılaştırma durumu + "yapılamadı" notları) uyarı varken de görünür */}
          {kapi.metin && <span className="dui-card__sub" data-testid="kapi-metin">{kapi.metin}</span>}
          {kapi.olculer.length > 0 && (
            <MiniTable
              tabloAdi="Kapı ölçüleri"
              label="Kapı ölçüleri"
              head={['Ölçü', `#${kapi.oncekiRunId}`, 'Bu dosya', 'Fark']}
              turler={['metin', 'sayi', 'sayi', 'sayi']}
              rows={kapi.olculer.map((o) => ({
                key: o.olcu,
                ozellik: { 'data-uyari': kapi.uyarilar.some((u) => u.olcu === o.olcu) ? 'true' : undefined },
                cells: [o.etiket, sayi(o.onceki), sayi(o.simdi), ORAN(o.oran)],
              }))}
            />
          )}
          <span className="dui-toolbar">
            <Button icon="chevron-left" onClick={onEslemeyiAc}>
              Eşlemeyi aç
            </Button>
          </span>
          <TextArea
            aria-label="Yine de uygula gerekçesi"
            placeholder="Yine de uygulamak için neden yazın (zorunlu) — uyarı, neden ve adınız denetim kaydına yazılır"
            value={gerekce}
            rows={2}
            onChange={(e) => onGerekce(e.target.value)}
          />
          <span className="dui-card__sub">Uyarı hiçbir zaman sessizce engellemez ve sessizce geçmez: eşlemeyi düzeltin ya da nedeni yazıp yine de uygulayın.</span>
        </span>
      </NoticeCard>
    </div>
  )
}
