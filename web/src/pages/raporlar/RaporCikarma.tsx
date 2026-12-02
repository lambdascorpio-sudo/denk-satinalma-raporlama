/**
 * Tur 63-H (Mesaj 41 A–F) — rapordan satır çıkarma arayüzü: işaret (StatusBadge), çıkarma diyaloğu (telefonda alt sayfa)
 * ve Dayanak'a bağlı şeffaf not (önce → sonra + çıkarma listesi, 8'er sayfa). Veri: haric.ts; uçlar RAPOR-63F §3.
 * Mevcut bileşenlerle kurulur (Dialog · ChoiceGrid · TextArea · ChangeTotals · CompactTable · Pagination · StatusBadge ·
 * Bilgi); ekrana özel stil yok.
 */
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import {
  Bilgi,
  Button,
  Card,
  ChangeTotals,
  CompactTable,
  Dialog,
  Field,
  MQ_PHONE,
  NoticeCard,
  Pagination,
  Skeleton,
  StatusBadge,
  TextInput,
  UndoNotice,
  fmtInt,
  useMedia,
  type CompactColumn,
} from '../../ui'
import { apiSend, SendError } from '../yonetim/istek'
import { fmtTs } from '../yonetim/istek'
import type { Obj } from '../satinalma/kapsam'
import type { Sonuc } from './veri'
import {
  ACIKLAMA_SINIR,
  DUZEY_ETIKETI,
  KAYIT_DEGISMEZ,
  KURAL_AYARI,
  NEDENLER_VARSAYILAN,
  NOT_SAYFA,
  ONIZLEME_GOVDESI,
  aciklamaHatasi,
  etkiHucreleri,
  etkiMetni,
  gizliNotMetni,
  haricOku,
  type EtkisizBlok,
  type HaricBlok,
  type HaricDuzey,
  type HaricOlcum,
  type HaricSatiri,
  type HaricYetki,
} from './haric'
import { NedenAciklama } from './HaricAlanlari'
import { useIkiSatir } from '../../ui/Answer'

/** "N satır çıkarıldı" — başlıkta, Dayanak'ta, telefonda başlık altında, baskıda 1. sayfa + altbilgi: HER ZAMAN */
export function CikarmaIsareti({ blok, testId = 'cikarma-isareti' }: { blok: Pick<HaricBlok, 'rozet'>; testId?: string }) {
  return (
    <span data-testid={testId}>
      <StatusBadge kind="uyari" icon="circle-minus">
        {blok.rozet}
      </StatusBadge>
    </span>
  )
}

export interface CikarHedef {
  hedef: number
  ad: string
}
export type CikarKaynagi = { tur: 'rapor'; raporId: number } | { tur: 'hazir'; hazirId: string; kapsam: Obj }
export interface CikarGovdesi {
  duzey: HaricDuzey
  hedefler: number[]
  neden: string
  aciklama: string
  kapsam: 'rapor' | 'kural'
}
export interface CikarSonucu {
  raporId: number | null
  kopya: boolean
  govde: CikarGovdesi
  /** EK-H4: kapsam=kural iken kurulan kalıcı kural kimlikleri (başarı bildiriminin "Kuralı geri al"ı) */
  kuralIds: number[]
}

const kuralIdleri = (r: unknown): number[] => {
  const v = (r as { kural_id?: unknown } | null)?.kural_id
  return (Array.isArray(v) ? v : [v]).filter((x): x is number => typeof x === 'number')
}

function hataMetni(e: unknown): string {
  return e instanceof SendError || e instanceof Error ? e.message : 'İşlem tamamlanamadı'
}

/** Kaydı yazan çağrı (diyalog ve UndoNotice "Rapordan çıkar" aynı gövdeyle). EK-H3: motor tanımı olmayan hazır raporda
 * (`yalnizKural`) kalıcı kural mevcut Ayarlar ucuna gider — hazır çıkarma ucu motor tanımı ister (400). */
/** Kalıcı kuralı Ayarlar ucuyla kurar (motorsuz hazır rapor ve bildirimdeki "Kuralı yeniden kur") */
export async function kaliciKuralKur(govde: CikarGovdesi): Promise<CikarSonucu> {
  const { duzey, hedefler, neden, aciklama } = govde
  const r = await apiSend('POST', '/api/ayarlar/haric-tutma', { body: { duzey, hedefler, neden, aciklama } })
  return { raporId: null, kopya: false, govde: { ...govde, kapsam: 'kural' }, kuralIds: kuralIdleri(r) }
}

export async function cikarGonder(k: CikarKaynagi, govde: CikarGovdesi, raporAdi?: string, yalnizKural = false): Promise<CikarSonucu> {
  if (yalnizKural && govde.kapsam === 'kural') return kaliciKuralKur(govde)
  if (k.tur === 'rapor') {
    const r = await apiSend('POST', '/api/raporlar/{rapor_id}/haric', { path: { rapor_id: k.raporId }, body: govde })
    return { raporId: k.raporId, kopya: false, govde, kuralIds: govde.kapsam === 'kural' ? kuralIdleri(r) : [] }
  }
  const r = (await apiSend('POST', '/api/raporlar/hazir/{hazir_id}/haric', {
    path: { hazir_id: k.hazirId },
    body: { ...govde, ...k.kapsam, ...(govde.kapsam === 'rapor' ? { rapor_adi: raporAdi } : {}) },
  })) as { rapor_id?: unknown } | null
  const kural = govde.kapsam === 'kural'
  return { raporId: typeof r?.rapor_id === 'number' ? r.rapor_id : null, kopya: !kural, govde, kuralIds: kural ? kuralIdleri(r) : [] }
}

/**
 * EK-H4: kalıcı kural kurulunca / geri alınınca başarı bildirimi (UndoNotice deseni — rapordan geri almanın
 * "Rapordan çıkar" tersi gibi): kuruldu → "Kuralı geri al" (Ayarlar ucu, aynı kimlik); geri alındı → "Kuralı yeniden
 * kur" (aynı gövde). Her işlemden sonra `onYenile` (rapor yeniden hesaplanır). Hata sessiz kalmaz: `onHata`.
 */
export function useKuralBildirimi(onYenile: () => Promise<unknown> | void, onHata: (m: string) => void) {
  const [b, setB] = useState<{ tur: 'kuruldu' | 'geri'; mesaj: string; r: CikarSonucu; ad: string } | null>(null)
  function kuruldu(r: CikarSonucu, ad: string) {
    if (r.govde.kapsam !== 'kural') return
    setB({ tur: 'kuruldu', r, ad, mesaj: `${ad} · kalıcı kural kuruldu · fiyat ve tasarruf hesaplarından hariç` })
  }
  async function geriAl() {
    if (!b) return
    const { r, ad } = b
    setB(null)
    try {
      for (const id of r.kuralIds) await apiSend('POST', '/api/ayarlar/haric-tutma/{kural_id}/geri-al', { path: { kural_id: id } })
    } catch (e) {
      onHata(hataMetni(e))
      return
    }
    await onYenile()
    setB({ tur: 'geri', r, ad, mesaj: `${ad} · kural geri alındı · yeniden fiyat ve tasarruf hesaplarına girer` })
  }
  async function yenidenKur() {
    if (!b) return
    const { r, ad } = b
    setB(null)
    try {
        // kalıcı kural her yerde aynıdır: yeniden kurulum Ayarlar ucuyla, kaynaktan bağımsız
      const yeni = await kaliciKuralKur(r.govde)
      kuruldu(yeni, ad)
    } catch (e) {
      onHata(hataMetni(e))
      return
    }
    await onYenile()
  }
  const eleman = b ? (
    <span data-testid={`kural-bildirim-${b.tur}`}>
      <UndoNotice
        key={`${b.tur}-${b.r.kuralIds.join(',')}`}
        message={b.mesaj}
        undoLabel={b.tur === 'kuruldu' ? 'Kuralı geri al' : 'Kuralı yeniden kur'}
        onUndo={() => void (b.tur === 'kuruldu' ? geriAl() : yenidenKur())}
        onDismiss={() => setB(null)}
      />
    </span>
  ) : null
  return { kuruldu, eleman }
}

export function CikarDialog({
  hedefler,
  duzey,
  yetki,
  kaynak,
  sonuc,
  simdiki,
  raporAdiVarsayilan,
  onClose,
  onBitti,
}: {
  hedefler: CikarHedef[]
  duzey: HaricDuzey
  yetki: HaricYetki | null
  kaynak: CikarKaynagi
  sonuc: Pick<Sonuc, 'olculer'> | null
  /** raporun ŞU ANKİ (önceki çıkarmalar sonrası) hâli — Etki'nin "önce"si; yoksa önizlemenin çıkarmasız hâli */
  simdiki: HaricOlcum | null
  raporAdiVarsayilan: string
  onClose: () => void
  onBitti: (r: CikarSonucu) => void
}) {
  const [neden, setNeden] = useState('')
  const [aciklama, setAciklama] = useState('')
  // Tur 66-A (karar: "şimdilik sadece rapordan ayırma"): satırdan yalnız bu rapor — kalıcı kural yalnız Ayarlar › Hesap kuralları
  const kapsam = 'rapor' as const
  const [raporAdi, setRaporAdi] = useState(raporAdiVarsayilan)
  const [hata, setHata] = useState<string | null>(null)
  const [gonderiliyor, setGonderiliyor] = useState(false)
  const [denendi, setDenendi] = useState(false)
  const sinir = yetki?.aciklamaSinir ?? ACIKLAMA_SINIR
  const nedenler = yetki?.nedenler ?? [...NEDENLER_VARSAYILAN]
  const ids = hedefler.map((h) => h.hedef)
  const hazir = kaynak.tur === 'hazir'
  // EK-H3: motor tanımı olmayan hazır rapor — kopya çıkarılamaz (menü kilitli + neden); etki önizlemesi motor ister (yapılmaz)
  const yalnizKural = hazir && yetki?.yalnizKural === true

  const onizleme = useQuery({
    queryKey: ['haric-onizleme', kaynak.tur === 'rapor' ? kaynak.raporId : kaynak.hazirId, duzey, ids, hazir ? kaynak.kapsam : null],
    queryFn: () =>
      kaynak.tur === 'rapor'
        ? apiSend('POST', '/api/raporlar/{rapor_id}/haric/onizleme', { path: { rapor_id: kaynak.raporId }, body: { duzey, hedefler: ids, ...ONIZLEME_GOVDESI } })
        : apiSend('POST', '/api/raporlar/hazir/{hazir_id}/haric/onizleme', { path: { hazir_id: kaynak.hazirId }, body: { duzey, hedefler: ids, ...ONIZLEME_GOVDESI, ...kaynak.kapsam } }),
    retry: false,
    staleTime: 0,
    enabled: !yalnizKural,
  })
  const veri = onizleme.data as { gidenler?: { id?: unknown; ne_gider?: unknown }[]; haric?: unknown } | undefined
  const blok = haricOku(veri?.haric)
  const gidenler = (veri?.gidenler ?? []).map((g) => (typeof g.ne_gider === 'string' ? g.ne_gider : null)).filter((x): x is string => !!x)
  const yeniSatirlar = (blok?.satirlar ?? []).filter((s) => s.yeni)
  const once = simdiki ?? blok?.once ?? null
  const hucreler = blok ? etkiHucreleri(once, blok.sonra, sonuc, blok.tumuCikarildi) : []

  const aciklamaH = aciklamaHatasi(aciklama, sinir)
  const nedenH = neden ? null : 'Neden seçin'
  const adH = hazir && !raporAdi.trim() ? 'Kopyanın adını yazın' : null
  const gecerli = !aciklamaH && !nedenH && !adH

  async function onayla() {
    setDenendi(true)
    if (!gecerli || gonderiliyor) return
    setHata(null)
    setGonderiliyor(true)
    try {
      const r = await cikarGonder(kaynak, { duzey, hedefler: ids, neden, aciklama: aciklama.trim(), kapsam }, raporAdi.trim())
      onBitti(r)
    } catch (e) {
      // çıkarma yarım uygulanmaz (sunucu tek işlem): hata diyalogda kalır, rapor değişmedi
      setHata(hataMetni(e))
      setGonderiliyor(false)
    }
  }

  return (
    <Dialog
      open
      bolme="iki"
      title="Rapordan çıkar"
      sub={hedefler.length > 1 ? `${hedefler.length} satır` : hedefler[0]?.ad}
      onClose={onClose}
      testId="cikar-dialog"
      footerNote={KAYIT_DEGISMEZ}
      actions={
        <>
          <Button onClick={onClose}>Vazgeç</Button>
          <Button variant="primary" icon="circle-minus" onClick={() => void onayla()} disabled={gonderiliyor || (yalnizKural && !yetki?.cikarabilir)}>
            Rapordan çıkar
          </Button>
        </>
      }
    >
      <div className="dui-stack">
        <Field label="Çıkan">
          <ul className="dui-stack" aria-label="Çıkan satırlar" data-testid="cikar-cikan">
            {(gidenler.length ? gidenler : hedefler.map((h) => h.ad)).slice(0, 4).map((g, i) => (
              <li key={i}>
                {g} <span className="muted">· {DUZEY_ETIKETI[duzey]}</span>
              </li>
            ))}
            {hedefler.length > 4 && <li className="muted">{`+ ${hedefler.length - 4} satır daha`}</li>}
          </ul>
        </Field>
        <NedenAciklama
          nedenler={nedenler}
          neden={neden}
          onNeden={setNeden}
          aciklama={aciklama}
          onAciklama={setAciklama}
          sinir={sinir}
          denendi={denendi}
          onEnter={() => void onayla()}
          testOnEk="cikar"
        />
        <p className="muted" data-testid="cikar-kapsam">
          Yalnız bu rapor · raporun tanımıyla saklanır; paylaşım, zamanlama ve gelen kutusuyla gider.
        </p>
        {hazir && (
          <Field label="Rapor adı" hint="hazır rapor değişmez; kopyası Raporlarım’a kaydedilir" error={denendi ? (adH ?? undefined) : undefined}>
            <TextInput aria-label="Rapor adı" value={raporAdi} maxLength={80} onChange={(e) => setRaporAdi(e.currentTarget.value)} />
          </Field>
        )}
        {hazir && yetki?.kopyaNotu && (
          <p className="muted" data-testid="cikar-kopya-notu">
            {yetki.kopyaNotu}
          </p>
        )}
        {hata && (
          <NoticeCard kind="kismi" title="Çıkarılamadı">
            {`${hata} — rapor değişmedi.`}
          </NoticeCard>
        )}
      </div>
      <div className="dui-stack" aria-label="Etki" data-testid="cikar-etki">
        <p>
          <strong>Etki</strong> <span className="muted">· önce → sonra, onaydan önce</span>
        </p>
        {yalnizKural ? (
          <p className="muted">{yetki?.neden ?? 'Bu raporda satır çıkarılamaz'}</p>
        ) : onizleme.isLoading ? (
          <Skeleton label="Etki hesaplanıyor" />
        ) : onizleme.isError ? (
          <p className="muted">{`Etki hesaplanamadı: ${hataMetni(onizleme.error)}`}</p>
        ) : (
          <ChangeTotals layout="grid" label="Etki · önce → sonra" items={hucreler} />
        )}
        {yeniSatirlar
          .map((s) => s.etki.siparisNotu)
          .filter((x): x is string => !!x)
          .map((n, i) => (
            <p key={i} className="muted">
              {n}
            </p>
          ))}
        {blok?.tumuCikarildi && <p className="muted">Raporun tüm satırları çıkar — toplamlar “veri yok” olur, 0 değil.</p>}
      </div>
    </Dialog>
  )
}

/** Not listesinin eylem hücresi: rapor çıkarmasında Geri al, kalıcı kuralda Ayarlar bağlantısı */
function NotEylemi({ s, onGeriAl, kilit }: { s: HaricSatiri; onGeriAl: (s: HaricSatiri) => void; kilit: string | null }) {
  if (!s.geriAlinabilir)
    return (
      <Link to={KURAL_AYARI} title={s.geriAlYeri ?? 'Ayarlar › Hesap kuralları › Hariç tutma'} data-testid="not-kural-ayar">
        Ayarlar’da
      </Link>
    )
  return (
    <Button icon="undo-2" onClick={() => onGeriAl(s)} disabled={!!kilit} title={kilit ?? undefined} data-testid={`not-geri-al-${s.id}`}>
      Geri al
    </Button>
  )
}

/**
 * EK-H4 (F4 `haric.etkisiz[]`): etkisi olmayan saklı çıkarmalar — ayrı küçük bölüm "Etkisi yok (N)", satır başına
 * sunucu metni; rozet sayısına girmez; Geri al erişilebilir. Not gizliyse (okuyana liste gelmedi) yalnız sayı.
 */
export function EtkisizBolumu({ etkisiz, onGeriAl, kilit }: { etkisiz: EtkisizBlok; onGeriAl: (s: HaricSatiri) => void; kilit: string | null }) {
  const telefon = useMedia(MQ_PHONE)
  const [sayfa, setSayfa] = useState(0)
  const satirlar = etkisiz.satirlar ?? []
  const off = Math.min(sayfa, Math.max(0, Math.ceil(satirlar.length / NOT_SAYFA) - 1)) * NOT_SAYFA
  const dilim = satirlar.slice(off, off + NOT_SAYFA)
  type E = (typeof satirlar)[number]
  const eylem: CompactColumn<E> = { key: 'eylem', header: '', render: (s) => <NotEylemi s={s} onGeriAl={onGeriAl} kilit={kilit} /> }
  const kolonlar: CompactColumn<E>[] = telefon
    ? [
        {
          key: 'ne',
          header: 'Çıkan',
          render: (s) => (
            <span className="dui-stack">
              <strong>{s.ne}</strong>
              <span className="muted">{s.etkisizMetni}</span>
            </span>
          ),
        },
        eylem,
      ]
    : [
        {
          key: 'ne',
          header: 'Çıkan',
          render: (s) => (
            <span className="dui-stack">
              <strong>{s.ne}</strong>
              <span className="muted">{`${s.duzeyAdi} · ${s.nedenAdi}`}</span>
            </span>
          ),
        },
        { key: 'durum', header: 'Durum', render: (s) => <span data-testid="etkisiz-metni">{s.etkisizMetni}</span> },
        eylem,
      ]
  return (
    <div className="dui-stack" data-testid="haric-etkisiz">
      <p className="muted">
        <strong data-testid="haric-etkisiz-sayi">{`Etkisi yok (${fmtInt(etkisiz.adet) ?? etkisiz.adet})`}</strong>
        {' · işarete ve toplamlara girmez; tanımda saklı, Geri al ile silinir'}
      </p>
      {etkisiz.satirlar && (
        <CompactTable label="Etkisi olmayan çıkarmalar" columns={kolonlar} rows={dilim} rowKey={(s) => s.id} toplam={dilim.length} limit={NOT_SAYFA} dar={telefon} birim="çıkarma" testId="haric-etkisiz-liste" />
      )}
      {satirlar.length > NOT_SAYFA && (
        <Pagination offset={off} limit={NOT_SAYFA} toplam={satirlar.length} birim="çıkarma" sabitBoyut onDegis={(x) => setSayfa(x.offset / NOT_SAYFA)} testId="haric-etkisiz-sayfalama" />
      )}
    </div>
  )
}

/** Etkili çıkarma yokken (yalnız etkisiz saklı çıkarma): işaret yok, Dayanak kartında yalnız "Etkisi yok" bölümü */
export function EtkisizNotu({ etkisiz, yetki, islem, onGeriAl }: { etkisiz: EtkisizBlok; yetki: HaricYetki | null; islem: boolean; onGeriAl: (s: HaricSatiri) => void }) {
  const kilit = islem ? 'İşlem sürüyor' : yetki && !yetki.cikarabilir ? (yetki.neden ?? 'Geri alma kapalı') : null
  return (
    <Card className="dui-printblock" title="Dayanak">
      <EtkisizBolumu etkisiz={etkisiz} onGeriAl={onGeriAl} kilit={kilit} />
    </Card>
  )
}

/**
 * Dayanak'a bağlı şeffaf not (Mesaj 41 C/D): kapalı = tek satır + Göster; açık = önce → sonra + çıkarma listesi (8'er,
 * iç kaydırma yok). Not gizliyse sahip/yönetici "Not gizli" + Notu göster görür; izleyici yalnız işaret + (i).
 */
export function HaricNotu({
  blok,
  yetki,
  acik,
  setAcik,
  onGeriAl,
  onNot,
  islem,
  sonuc,
  saat,
  etkisiz = null,
}: {
  blok: HaricBlok
  /** EK-H4: etkisiz saklı çıkarmalar (rozete girmez) — ayrı küçük bölüm */
  etkisiz?: EtkisizBlok | null
  yetki: HaricYetki | null
  acik: boolean
  setAcik: (v: boolean) => void
  onGeriAl: (s: HaricSatiri) => void
  onNot: (gizli: boolean) => void
  /** bir çıkarma / geri alma sürerken düğmeler kapalı (çift tık iki istek atmasın) */
  islem: boolean
  sonuc: Pick<Sonuc, 'olculer'> | null
  /** son tutarlı hesap zamanı (ms) */
  saat: number | null
}) {
  const telefon = useMedia(MQ_PHONE)
  const [sayfa, setSayfa] = useState(0)
  // Tur 65-A: not cümlesi her genişlikte en çok 2 satır (Tur 63-G3 Answer kalıbı, useIkiSatir); taşarsa tam metin (i)'de
  const [notRef, notKesik] = useIkiSatir<HTMLSpanElement>()
  const ayrinti = blok.satirlar !== null
  const notYetki = yetki?.notDegistirebilir === true
  const geriKilit = islem ? 'İşlem sürüyor' : yetki && !yetki.cikarabilir ? (yetki.neden ?? 'Geri alma kapalı') : null
  const satirlar = blok.satirlar ?? []
  const off = Math.min(sayfa, Math.max(0, Math.ceil(satirlar.length / NOT_SAYFA) - 1)) * NOT_SAYFA
  const dilim = satirlar.slice(off, off + NOT_SAYFA)
  const kolonlar: CompactColumn<HaricSatiri>[] = telefon
    ? [
        {
          key: 'ne',
          header: 'Çıkan',
          render: (s) => (
            <span className="dui-stack">
              <strong>{s.ne}</strong>
              <span className="muted">{`${s.nedenAdi} · ${s.kapsam}`}</span>
              <span>{s.aciklama}</span>
              <span className="muted dui-num">{etkiMetni(s.etki)}</span>
            </span>
          ),
        },
        { key: 'eylem', header: '', render: (s) => <NotEylemi s={s} onGeriAl={onGeriAl} kilit={geriKilit} /> },
      ]
    : [
        {
          key: 'ne',
          header: 'Çıkan',
          render: (s) => (
            <span className="dui-stack">
              <strong>{s.ne}</strong>
              <span className="muted">{`${s.duzeyAdi} · ${s.kapsam}`}</span>
            </span>
          ),
        },
        {
          key: 'neden',
          header: 'Neden',
          render: (s) => (
            <span className="dui-stack">
              <strong>{s.nedenAdi}</strong>
              <span>{s.aciklama}</span>
            </span>
          ),
        },
        {
          key: 'etki',
          header: 'Etki',
          render: (s) => (
            <span className="dui-stack">
              {/* parça başına bir satır: dar ana alanda (Gelişmiş görünüm) yana taşmaz */}
              {etkiMetni(s.etki)
                .split(' · ')
                .map((x) => (
                  <span key={x} className="dui-num" title={s.etki.siparisNotu ?? undefined}>
                    {x}
                  </span>
                ))}
              <span className="muted">{`${s.kim} · ${fmtTs(s.neZaman) ?? s.neZaman}`}</span>
            </span>
          ),
        },
        { key: 'eylem', header: '', render: (s) => <NotEylemi s={s} onGeriAl={onGeriAl} kilit={geriKilit} /> },
      ]
  const sag: ReactNode = (
    <span className="dui-noprint">
      {ayrinti && !blok.notGizli && (
        <Button icon={acik ? 'chevron-up' : 'chevron-down'} aria-expanded={acik} onClick={() => setAcik(!acik)} data-testid="not-goster">
          {acik ? 'Daralt' : 'Göster'}
        </Button>
      )}
      {notYetki && (
        <Button icon={blok.notGizli ? 'eye' : 'eye-off'} onClick={() => onNot(!blok.notGizli)} disabled={islem} data-testid="not-gizle">
          {blok.notGizli ? 'Notu göster' : 'Notu gizle'}
        </Button>
      )}
    </span>
  )
  return (
    <Card
      className="dui-printblock"
      title="Dayanak"
      right={sag}
    >
      <p className={notKesik ? 'dui-sentence--kesik' : undefined} data-testid="haric-notu">
        <span ref={notRef} className={`dui-sentence__metin${notKesik ? ' dui-sentence__metin--kesik' : ''}`} data-satir-siniri="2">
          <span className="dui-num" data-testid="haric-dayanak">
            {blok.dayanak?.metin ?? ''}
          </span>{' '}
          <CikarmaIsareti blok={blok} testId="cikarma-isareti-dayanak" />{' '}
          <span className="muted">toplamlar yeniden hesaplandı</span>
          {!ayrinti && (
            <>
              {' '}
              <Bilgi label="Çıkarma ayrıntısı" title="Not gizli" testId="haric-gizli-bilgi">
                {gizliNotMetni(blok)}
              </Bilgi>
            </>
          )}
          {ayrinti && blok.notGizli && <span className="muted" data-testid="haric-not-gizli">{' · Not gizli — okuyanlar yalnız işareti görür'}</span>}
        </span>
        {notKesik && (
          <Bilgi label="Notun tamamı" title="Notun tamamı" testId="haric-notu-tam" className="dui-sentence__tam">
            <span className="dui-sentence__tam-metin" data-testid="haric-notu-tam-metin">
              {[blok.dayanak?.metin, blok.rozet, 'toplamlar yeniden hesaplandı'].filter(Boolean).join(' · ')}
              {!ayrinti ? ` · ${gizliNotMetni(blok)}` : blok.notGizli ? ' · Not gizli — okuyanlar yalnız işareti görür' : ''}
            </span>
          </Bilgi>
        )}
      </p>
      {ayrinti && (acik || blok.tumuCikarildi) && !blok.notGizli && (
        <div className="dui-stack" data-testid="haric-not-acik">
          <p className="muted">
            <strong>{`Çıkarılanlar · ${satirlar.length}`}</strong>
            {` · Etki önce → sonra · yeniden hesaplandı ${saat ? new Date(saat).toLocaleString('tr-TR', { dateStyle: 'short', timeStyle: 'short' }) : ''}`}
            {blok.kural ? ' ' : ''}
            {blok.kural && (
              <Bilgi label="Hesap kuralı" title="Nasıl hesaplanır">
                {blok.kural}
              </Bilgi>
            )}
          </p>
          <ChangeTotals layout="grid" label="Çıkarma etkisi · önce → sonra" items={etkiHucreleri(blok.once, blok.sonra, sonuc, blok.tumuCikarildi)} />
          <CompactTable label="Çıkarma listesi" columns={kolonlar} rows={dilim} rowKey={(s) => s.id} toplam={dilim.length} limit={NOT_SAYFA} dar={telefon} birim="çıkarma" testId="haric-liste" />
          {satirlar.length > NOT_SAYFA && (
            <Pagination offset={off} limit={NOT_SAYFA} toplam={satirlar.length} birim="çıkarma" sabitBoyut onDegis={(x) => setSayfa(x.offset / NOT_SAYFA)} testId="haric-sayfalama" />
          )}
        </div>
      )}
      {etkisiz && <EtkisizBolumu etkisiz={etkisiz} onGeriAl={onGeriAl} kilit={geriKilit} />}
    </Card>
  )
}
