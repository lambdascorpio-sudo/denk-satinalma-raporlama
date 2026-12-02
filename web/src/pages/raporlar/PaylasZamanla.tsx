/**
 * Paylaş + Zamanla — TEK pencere, iki sekme (Mesaj 39 karar 7–9; tasarım m39-paylas-zamanla). Mesaj 28'in kuralları
 * sürer: alıcı KENDİ yetkisiyle görür (sunucu: hedef ∩ bakan — bakanın göremediği sayı gelmez), e-posta yok, rapor
 * "Gelen raporlar" kutusuna düşer. Yeni olan:
 * - Gönderim ÖNCESİ yetki önizlemesi, alıcı başına: aynı görür · kendi yetkisiyle görür (kaç satır) · gönderilemez
 *   (pasif, üstü çizili, düğmedeki sayıya girmez). Düğme yalnız gidecekleri sayar: "3 kişiye gönder".
 * - Sonuç her zaman açık: başarı YALNIZ sunucu her alıcı için gelen kutusu kaydı döndürünce (kişi başı saat); hata:
 *   kaç kişiye gitti, gitmeyen kim, sunucu kodu + istek no; "Yeniden dene" yalnız gitmeyenlere.
 * - Zamanla: 5 soru (Ne zaman · Hangi dönem · Kime · Biçim · Veri yoksa) + canlı cümle; kayıttan sonra sonraki 3 gönderim.
 * Rol izinleri (rapor.paylas / rapor.zamanla) PROP — kapalı sekme kilitli + neden (KAPI birleştirmede bağlar).
 * Düzenleme, paylaşma, zamanlama masaüstünde (Mesaj 28 karar 10) — telefon bu pencereyi açmaz.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link, useLocation, useSearchParams } from 'react-router'
import { useQueries, useQueryClient } from '@tanstack/react-query'
import { apiGet } from '../../api/client'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import { useFilters } from '../../shell/filters'
import { Button, Card, Checkbox, DateRange, Dialog, dugmeSinifi, EmptyState, ErrorState, Field, Icon, NoticeCard, PageFrame, Segmented, Tabs, Select, Skeleton, TextInput, MetricStrip, fmtDate, fmtInt, type Column } from '../../ui'
import { apiSend, SendError } from '../yonetim/istek'
import { IzinNedeni, useRaporIzinleri } from '../../auth/yetki'
import { CEYREK_ADI, ceyrekKodu, hazirKayitGovdesi, hazirOku, zamanlamaKapsami, type RaporParametresi } from './hazir'
import {
  BICIM_ADI,
  BICIM_SECENEKLERI,
  DONEMLER,
  GUNLER,
  IZIN_NEDENI,
  SIKLIK_ONERISI,
  aliciGorunumuOku,
  donemEtiketi,
  donemSecenekleri,
  sonrakiAralikMetni,
  aliciMetni,
  aliciSecenekleri,
  alicilarOku,
  gelenOzetOku,
  GONDERIM_OKUNAMADI,
  gonderimBasligi,
  gonderimBitisKarti,
  gonderimMetni,
  gonderimSonucuOku,
  gonderimSorunlu,
  hedefAltMetni,
  hedefAnahtari,
  hedefOku,
  kosuMetni,
  onizlemeDurumu,
  onizlemeMetni,
  ozetHucre,
  ozetSayiMetni,
  paylasimDurumu,
  saatGecerli,
  sonGonderimYazisi,
  sonGonderimZamani,
  zamanMetni,
  zamanlamaCumlesi,
  zamanlamaOku,
  zamanlamalarOku,
  type AliciGorunumu,
  type Bicim,
  type GonderimKarti,
  type GonderimKisi,
  type GonderimSonucu,
  type Hedef,
  type KayanDonem,
  type OnizlemeDurumu,
  type RaporIzni,
  type Siklik,
  type Zamanlama,
} from './paylasim'
import { HazirGovde } from './HazirRaporPage'
import { FiltreliGrupTablo, veriTarihi } from '../satinalma/tabloFiltreBag'
import { MQ_PHONE, MQ_TABLET_DOWN, useMedia } from '../../ui/useMedia'
import type { SutunTuru } from '../../ui/tabloKurali'

export type RaporKaynagi = { hazirId: string } | { raporId: number }

const kaynakSorgusu = (k: RaporKaynagi) => ('hazirId' in k ? { hazir_id: k.hazirId } : { rapor_id: k.raporId })

/** Tur 84: arkadaki "Şimdi gönder" sürerken zamanlama listesinin yenilenme aralığı */
const GONDERIM_YENILEME_MS = 5000

function hata(e: unknown): string {
  return e instanceof SendError || e instanceof Error ? e.message : 'İşlem yapılamadı'
}

/** Gidecek sayılan durumlar (karar 7): gönderilemez/denetlenemeyen düğmedeki sayıya girmez. Tur 84: önizlemesi süren alıcı
 * girer — düğme önizlemeyi beklemez, sunucu gönderimde her alıcıyı kendi yetkisiyle yine değerlendirir (boş yetkiye gitmez). */
const GIDER: ReadonlySet<OnizlemeDurumu> = new Set(['ayni', 'farkli', 'herkes', 'bekliyor'])

interface Onizleme {
  h: Hedef
  g: AliciGorunumu | null
  durum: OnizlemeDurumu
  hataMetni: string | null
}

/** Her alıcı için sunucu ön kontrolü (alici-gorunumu — yalnız sayı). useApiGet ile aynı önbellek anahtarı. */
function useOnizleme(hedefler: Hedef[], kaynak: RaporKaynagi): Onizleme[] {
  const { firma, yil, suzgec } = useFilters()
  const sorgular = useQueries({
    queries: hedefler.map((h) => {
      const params = {
        query: {
          hedef_tur: h.tur,
          hedef_id: h.id,
          ...kaynakSorgusu(kaynak),
          year: yil ?? undefined,
          company_id: firma ?? undefined,
          f: suzgec.f.length ? suzgec.f : undefined,
        },
      }
      return {
        queryKey: ['api', '/api/raporlar/alici-gorunumu', params],
        queryFn: ({ signal }: { signal: AbortSignal }) => apiGet('/api/raporlar/alici-gorunumu', params, signal),
        enabled: h.kisi > 0,
      }
    }),
  })
  return hedefler.map((h, i) => {
    const q = sorgular[i]
    const g = aliciGorunumuOku(q?.data)
    return { h, g, durum: onizlemeDurumu(h, g, !!q?.isLoading, !!q?.isError), hataMetni: q?.isError ? errorText(q.error) : null }
  })
}

const kisiSayisi = (l: Onizleme[]) => l.filter((o) => GIDER.has(o.durum)).reduce((t, o) => t + o.h.kisi, 0)

/** Alıcı satırı: ad · profil · yetki durumu (karar 7). Gönderilemez = üstü çizili, pasif. */
function AliciSatiri({ o, kaynak, onKaldir }: { o: Onizleme; kaynak: RaporKaynagi; onKaldir?: () => void }) {
  const { search } = useLocation()
  const { h, g, durum } = o
  const gozuyle = new URLSearchParams(search)
  gozuyle.set('hedef_tur', h.tur)
  gozuyle.set('hedef_id', String(h.id))
  if ('hazirId' in kaynak) gozuyle.set('hazir_id', kaynak.hazirId)
  else gozuyle.set('rapor_id', String(kaynak.raporId))
  const ek = g && (durum === 'farkli' || durum === 'ayni') && g.sayilar.length ? ` — ${aliciMetni(g)}` : ''
  return (
    <li data-testid="alici-satiri" data-durum={durum} className={`dui-pz-alici dui-pz-alici--${durum}`}>
      <div className="dui-pz-alici__ust">
        {durum === 'gonderilemez' ? <s>{h.ad}</s> : <strong>{h.ad}</strong>}
        <span className="muted"> {hedefAltMetni(h)}</span>{' '}
        {onKaldir && <Button variant="ghost" icon="x" label={`${h.ad}: kaldır`} onClick={onKaldir} />}
      </div>
      <div className="muted dui-num" data-testid="alici-gorecegi">
        {durum === 'hata' && o.hataMetni ? `yetkisi denetlenemedi: ${o.hataMetni}` : `${onizlemeMetni(durum, g)}${ek}`}
        {(durum === 'farkli' || durum === 'ayni') && (
          <>
            {' · '}
            <Link to={{ pathname: '/raporlar/gozuyle', search: `?${gozuyle.toString()}` }}>Onun gözüyle</Link>
          </>
        )}
      </div>
    </li>
  )
}

/** Tur 85: sekmenin birincil düğmesi pencerenin sabit alt satırına (Vazgeç'in yanına) taşınır; yuva yoksa çizilmez. */
function AltEylem({ yuva, children }: { yuva: HTMLElement | null; children: React.ReactNode }) {
  return yuva ? createPortal(children, yuva) : null
}

/** Tur 85: yanıt bu sürede gelmezse "yükleniyor" yazmaya devam edilmez (istekte zaman aşımı yok; kopan bağlantı). */
export const ALICI_ZAMAN_ASIMI_MS = 15_000

function AliciEkle({ secili, onEkle }: { secili: Hedef[]; onEkle: (h: Hedef) => void }) {
  const q = useApiGet('/api/raporlar/alicilar')
  const sec = useMemo(() => aliciSecenekleri(alicilarOku(q.data), secili), [q.data, secili])
  const [gecikti, setGecikti] = useState(false)
  const [deneme, setDeneme] = useState(0)
  const telefon = useMedia(MQ_PHONE)
  const bekliyor = q.isPending
  useEffect(() => {
    if (!bekliyor) return
    const t = window.setTimeout(() => setGecikti(true), ALICI_ZAMAN_ASIMI_MS)
    return () => window.clearTimeout(t)
  }, [bekliyor, deneme])
  const yanitYok = bekliyor && gecikti
  if (q.isError || yanitYok)
    return (
      <NoticeCard kind="hata" title="Alıcı listesi alınamadı">
        {yanitYok ? 'Sunucu yanıt vermedi.' : errorText(q.error)}{' '}
        <Button
          onClick={() => {
            setGecikti(false)
            setDeneme((n) => n + 1)
            void q.refetch()
          }}
        >
          Yeniden dene
        </Button>
      </NoticeCard>
    )
  return (
    <Field label={telefon ? 'Kime' : 'Kişi ya da profil ekleyin'} hint={telefon ? undefined : 'yalnız Denk kullanıcıları ve profilleri; herkes kendi yetkisiyle görür'}>
      <Select
        aria-label="Kişi ya da profil ekleyin"
        value=""
        onChange={(e) => {
          const h = sec.find((x) => hedefAnahtari(x) === e.target.value)
          if (h) onEkle(h)
        }}
        options={[
          { value: '', label: bekliyor ? 'yükleniyor…' : sec.length === 0 ? 'Eklenecek kişi yok' : 'Seçin…' },
          ...sec.map((h) => ({
            value: hedefAnahtari(h),
            label: `${h.ad} ${hedefAltMetni(h)}`,
          })),
        ]}
      />
    </Field>
  )
}

/** Tur 60-B2 (KAPI): paylaşamayan rol (yalnız Zamanlayabilir) yalnız KENDİNE zamanlar — kişi/profil listesi gösterilmez;
 * sunucu da alıcı listesinde yalnız oturumun kendisini verir. Tek alıcı kendisi, otomatik seçilir, kaldırılamaz. */
function KendineAlici({ secili, onSec }: { secili: Hedef[]; onSec: (h: Hedef) => void }) {
  const q = useApiGet('/api/raporlar/alicilar')
  const ben = useMemo(() => alicilarOku(q.data).kullanicilar.find((k) => k.ben) ?? null, [q.data])
  const tek = secili.length === 1 ? secili[0] : null
  const secildi = !!ben && !!tek && tek.tur === 'kullanici' && tek.id === ben.id
  useEffect(() => {
    if (ben && !secildi) onSec({ tur: 'kullanici', id: ben.id, ad: ben.ad, profil: ben.profil, kisi: 1 })
  }, [ben, secildi, onSec])
  if (q.isError)
    return (
      <NoticeCard kind="hata" title="Alıcı alınamadı">
        {errorText(q.error)}
      </NoticeCard>
    )
  return (
    <p className="muted" data-testid="zamanla-yalniz-kendine">
      {IZIN_NEDENI.paylas} — rapor yalnız size gönderilir
    </p>
  )
}

function AliciListesi({ liste, kaynak, onKaldir }: { liste: Onizleme[]; kaynak: RaporKaynagi; onKaldir?: (h: Hedef) => void }) {
  if (!liste.length) return null
  return (
    <ul className="dui-stack" aria-label="Alıcılar">
      {liste.map((o) => (
        <AliciSatiri key={hedefAnahtari(o.h)} o={o} kaynak={kaynak} onKaldir={onKaldir ? () => onKaldir(o.h) : undefined} />
      ))}
    </ul>
  )
}

/** Kişi başı sonuç satırı: "Ayşe · 13.10.2026 08:00" / "Mert · gitmedi · INBOX_WRITE_FAILED". */
function KisiSonucu({ k }: { k: GonderimKisi }) {
  const gitti = k.durum === 'gitti' && k.gelenId !== null
  return (
    <li data-testid="kisi-sonucu" data-durum={gitti ? 'gitti' : k.durum}>
      <Icon name={gitti ? 'circle-check' : k.durum === 'bos_yetki' ? 'circle-dashed' : 'circle-x'} size={14} /> <strong>{k.ad}</strong>
      <span className="muted dui-num">
        {' · '}
        {gitti ? `gelen kutusuna düştü ${zamanMetni(k.zaman)}` : k.durum === 'bos_yetki' ? 'gitmedi — yetkisi raporu boşaltıyor' : `gitmedi${k.kod ? ` · ${k.kod}` : ''}`}
      </span>
    </li>
  )
}

type PaylasSonucu = { tur: 'teslim'; t: GonderimSonucu } | { tur: 'kaldirildi' } | { tur: 'http'; status: number; mesaj: string }

/** Teslim sonucu (karar 8) — başarı yalnız her alıcının gelen kutusu kaydıyla. */
function PaylasSonucKarti({ s, onYeniden, mesgul }: { s: PaylasSonucu; onYeniden: (ids: number[] | null) => void; mesgul: boolean }) {
  if (s.tur === 'kaldirildi')
    return (
      <NoticeCard kind="bilgi" title="Paylaşım kaldırıldı">
        <span data-testid="paylas-sonuc">Paylaşım kaldırıldı — rapor yalnız size görünür.</span>
      </NoticeCard>
    )
  if (s.tur === 'http')
    return (
      <NoticeCard
        kind="hata"
        title="Paylaşılamadı"
        action={
          <Button disabled={mesgul} onClick={() => onYeniden(null)}>
            {mesgul ? 'Gönderiliyor…' : 'Yeniden dene'}
          </Button>
        }
      >
        <span data-testid="paylas-sonuc">Kimseye gitmedi. {s.mesaj}</span>
        <span className="dui-num muted" data-testid="paylas-kod">
          {' '}
          · sunucu kodu HTTP {s.status || '—'} · istek no —
        </span>
      </NoticeCard>
    )
  const t = s.t
  const d = paylasimDurumu(t)
  if (t.atlandi || t.alici === 0)
    return (
      <NoticeCard kind="bilgi" title="Paylaşım kaydedildi">
        <span data-testid="paylas-sonuc">{gonderimMetni(t)}</span>
      </NoticeCard>
    )
  const baslik = d.basarili
    ? `${fmtInt(d.gidenler.length)} kişiye gönderildi — gelen kutularına düştü`
    : !d.dogrulandi && !t.hata
      ? 'Gönderim doğrulanamadı — sunucu kişi başı kayıt döndürmedi'
      : `${fmtInt(d.gidenler.length)} / ${fmtInt(t.alici)} kişiye gitti`
  const yeniden = d.gitmeyenler.map((k) => k.id)
  return (
    <NoticeCard
      kind={d.basarili ? 'bilgi' : d.gitmeyenler.length || t.hata ? 'hata' : 'kismi'}
      title={baslik}
      action={
        yeniden.length > 0 ? (
          <Button disabled={mesgul} onClick={() => onYeniden(yeniden)}>
            {mesgul ? 'Gönderiliyor…' : `Yeniden dene · ${fmtInt(yeniden.length)} kişi`}
          </Button>
        ) : undefined
      }
    >
      <span data-testid="paylas-sonuc">{gonderimMetni(t)}</span>
      {t.kisiler.length > 0 && (
        <ul className="dui-stack dui-pz-sonuc" aria-label="Kişi başı sonuç">
          {t.kisiler.map((k) => (
            <KisiSonucu key={k.id} k={k} />
          ))}
        </ul>
      )}
      {(d.gitmeyenler.length > 0 || t.hata > 0) && (
        <p className="dui-num muted" data-testid="paylas-kod">
          sunucu kodu {[...new Set(d.gitmeyenler.map((k) => k.kod).filter(Boolean))].join(', ') || '—'} · istek no {t.istekNo ?? '—'}
        </p>
      )}
    </NoticeCard>
  )
}

/** Paylaş sekmesi: kayıtlı rapor, YALNIZ sahibi. Paylaşımın tamamı yenisiyle değişir; YENİ alıcının kutusuna düşer. */
function PaylasSekmesi({ raporId, sonuc, setSonuc, eylemYuvasi }: { raporId: number; sonuc: PaylasSonucu | null; setSonuc: (s: PaylasSonucu | null) => void; eylemYuvasi: HTMLElement | null }) {
  const qc = useQueryClient()
  const q = useApiGet('/api/raporlar/{rapor_id}/paylasim', { path: { rapor_id: raporId } })
  const sunucu = useMemo(() => {
    const o = q.data as { hedefler?: unknown[] } | undefined
    return (o?.hedefler ?? []).map(hedefOku).filter((h): h is Hedef => h !== null)
  }, [q.data])
  const [yerel, setYerel] = useState<Hedef[] | null>(null)
  const [mesgul, setMesgul] = useState(false)
  // son gönderilen alıcı kümesi: "Yeniden dene" aynı kümeyle gider (sunucudan yeniden okunan listeyi beklemez)
  const [gonderilen, setGonderilen] = useState<Hedef[] | null>(null)
  const telefon = useMedia(MQ_PHONE)
  const hedefler = yerel ?? sunucu
  const kaynak = { raporId }
  const onizleme = useOnizleme(hedefler, kaynak)
  const eski = new Set(sunucu.map(hedefAnahtari))
  const yeniler = onizleme.filter((o) => !eski.has(hedefAnahtari(o.h)))
  const gidecek = kisiSayisi(yeniler)
  const degisti = yerel !== null && (yerel.length !== sunucu.length || yeniler.length > 0)

  async function gonder(yeniden: number[] | null) {
    setMesgul(true)
    const kume = sonuc && gonderilen ? gonderilen : hedefler
    setGonderilen(kume)
    try {
      const body: { hedefler: { tur: string; id: number }[]; yeniden?: number[] } = { hedefler: kume.map((h) => ({ tur: h.tur, id: h.id })) }
      if (yeniden) body.yeniden = yeniden
      const out = await apiSend('PUT', '/api/raporlar/{rapor_id}/paylasim', { path: { rapor_id: raporId }, body })
      const t = gonderimSonucuOku((out as { teslim?: unknown } | null)?.teslim)
      await qc.invalidateQueries({ queryKey: ['api', '/api/raporlar'] })
      await qc.invalidateQueries({ queryKey: ['api', '/api/raporlar/{rapor_id}/paylasim'] })
      setYerel(null)
      if (kume.length === 0) setSonuc({ tur: 'kaldirildi' })
      else if (t && yeniden && sonuc?.tur === 'teslim') {
        // yeniden deneme: önceki gidenler korunur, yeniden denenenlerin satırı yeni sonuçla değişir
        const yeni = new Map(t.kisiler.map((k) => [k.id, k]))
        const kisiler = sonuc.t.kisiler.map((k) => yeni.get(k.id) ?? k)
        const gonderilen = kisiler.filter((k) => k.durum === 'gitti' && k.gelenId !== null).length
        const hataSayisi = kisiler.filter((k) => k.durum === 'hata').length
        setSonuc({ tur: 'teslim', t: { ...sonuc.t, kisiler, gonderilen, hata: hataSayisi, istekNo: t.istekNo, basarisiz: kisiler.filter((k) => k.durum === 'hata').map((k) => k.ad) } })
      } else setSonuc(t ? { tur: 'teslim', t } : { tur: 'teslim', t: { alici: 0, gonderilen: 0, bosYetki: 0, gonderilmeyen: 0, hata: 0, zatenAlindi: 0, paylasimIzniYok: 0, basarisiz: [], atlandi: null, kisiler: [], istekNo: null } })
    } catch (e) {
      setSonuc({ tur: 'http', status: e instanceof SendError ? e.status : 0, mesaj: hata(e) })
    } finally {
      setMesgul(false)
    }
  }

  const etiket = mesgul
    ? 'Gönderiliyor…'
    : gidecek > 0
      ? `${fmtInt(gidecek)} kişiye gönder`
      : hedefler.length === 0 && sunucu.length > 0
        ? 'Paylaşımı kaldır'
        : degisti
          ? 'Paylaşımı güncelle'
          : telefon
            ? 'Gönder' // Tur 86: telefonda kapalılığın nedeni düğmenin yanında (`neden`), uzun etiket satıra sığmaz
            : 'Gönderilecek kişi yok'
  const gonderKapali = mesgul || (gidecek === 0 && !degisti && !(hedefler.length === 0 && sunucu.length > 0))
  const gonderilemez = yeniler.filter((o) => o.durum === 'gonderilemez')
  const cumle =
    gidecek > 0
      ? `Rapor ${fmtInt(gidecek)} kişinin Gelen raporlar kutusuna düşer; her biri kendi yetkisiyle görür.${gonderilemez.length ? ` ${gonderilemez.map((o) => o.h.ad).join(', ')} gönderilemez.` : ''}`
      : hedefler.length === 0
        ? 'Kimseyle paylaşılmıyor — yalnız siz görürsünüz.'
        : 'Yeni alıcı yok — mevcut alıcılara yeniden gönderilmez.'

  if (sonuc)
    return (
      <div className="dui-stack" data-testid="paylas-sonuc-alani">
        <PaylasSonucKarti s={sonuc} mesgul={mesgul} onYeniden={(ids) => void gonder(ids)} />
      </div>
    )
  return (
    <div className="dui-stack">
      {q.isLoading && <Skeleton label="Paylaşım yükleniyor" />}
      {q.isError && (
        <NoticeCard kind="hata" title="Paylaşım alınamadı">
          {errorText(q.error)}
        </NoticeCard>
      )}
      {q.isSuccess && (
        <>
          {hedefler.length > 0 && hedefler.every((h) => h.kisi === 0) && (
            <EmptyState kind="veri-yok" title="Seçilenlerde kimse yok">
              Seçtiğiniz profillerde etkin kullanıcı yok — paylaşım şu an kimsenin kutusuna düşmez. Önce Ayarlar › Kullanıcılar’dan kullanıcı ekleyin.
            </EmptyState>
          )}
          <AliciEkle secili={hedefler} onEkle={(h) => setYerel([...hedefler, h])} />
          {hedefler.length === 0 ? (
            <p className="muted">Henüz kimseyle paylaşılmadı — yalnız siz görürsünüz.</p>
          ) : (
            <AliciListesi liste={onizleme} kaynak={kaynak} onKaldir={(h) => setYerel(hedefler.filter((x) => hedefAnahtari(x) !== hedefAnahtari(h)))} />
          )}
          {!telefon && (
            <p className="dui-pz-cumle" data-testid="paylas-cumle">
              {cumle}
            </p>
          )}
          <AltEylem yuva={eylemYuvasi}>
            <Button variant="primary" disabled={gonderKapali} neden={mesgul ? undefined : hedefler.length === 0 ? 'Önce alıcı ekleyin' : 'Yeni alıcı yok'} onClick={() => void gonder(null)}>
              {etiket}
            </Button>
          </AltEylem>
        </>
      )}
    </div>
  )
}

/** Soru grubu: başlık + denetimler. Field'in <label> sarmalı birden çok düğmeyi tek ada bağlar — burada grup kullanılır. */
function Soru({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="dui-field dui-pz-soru" role="group" aria-label={label}>
      <span className="dui-field__label">{label}</span>
      {children}
      {hint && <span className="dui-field__hint muted">{hint}</span>}
    </div>
  )
}

/** Sabit aralık geçerli mi: iki uç dolu, başlangıç bitişten sonra değil (ISO metin sırası tarih sırasıdır). */
const sabitGecerli = (bas: string, bit: string) => !!bas && !!bit && bas <= bit

/** Tur 78: bir sonraki gönderim ve o gönderimin aralığı — sunucudan (gönderimle aynı hesap, tarayıcı saati yok). */
function useSonrakiGonderim(p: { siklik: Siklik; gun: number | null; saat: string; donem: KayanDonem; bas: string; bit: string }, acik = true) {
  const sabit = p.donem === 'sabit' && sabitGecerli(p.bas, p.bit)
  const q = useApiGet(
    '/api/raporlar/zamanlamalar/onizle',
    {
      query: {
        siklik: p.siklik,
        saat: p.saat,
        kayan_donem: p.donem,
        gun: p.siklik === 'gunluk' ? undefined : (p.gun ?? undefined),
        bas: sabit ? p.bas : undefined,
        bit: sabit ? p.bit : undefined,
      },
    },
    { enabled: acik && saatGecerli(p.saat) && (p.donem !== 'sabit' || sabit || !p.bas) },
  )
  const o = q.data as { sonraki?: string | null; bas?: string | null; bit?: string | null } | undefined
  return { veri: o?.sonraki ? { sonraki: o.sonraki, bas: o.bas ?? null, bit: o.bit ?? null } : null, hata: q.isError }
}

/** Tur 78: Hangi dönem denetimi (Zamanla ve dönem düzenleme aynı parça): seçim · sabitse iki tarih · sonraki gönderim. */
function DonemSecici({
  secenekler,
  donem,
  onDonem,
  sabitTarih,
  bas,
  bit,
  onBas,
  onBit,
  sonraki,
  sonrakiHata,
  donemAdi,
}: {
  secenekler: { value: KayanDonem; label: string }[]
  donem: KayanDonem
  onDonem: (d: KayanDonem) => void
  sabitTarih: boolean
  bas: string
  bit: string
  onBas: (v: string) => void
  onBit: (v: string) => void
  sonraki: { sonraki: string; bas: string | null; bit: string | null } | null
  sonrakiHata: boolean
  donemAdi: string
}) {
  const sabitAcik = sabitTarih && donem === 'sabit'
  return (
    <>
      <Select aria-label="Dönem" value={donem} onChange={(e) => onDonem(e.target.value as KayanDonem)} options={secenekler} />
      {sabitAcik && (
        <span className="dui-pz-tarihler">
          <DateRange satirIci kip="tek" etiketler={{ bas: 'Başlangıç tarihi' }} bas={bas} onBas={onBas} />
          <DateRange satirIci kip="tek" etiketler={{ bas: 'Bitiş tarihi' }} bas={bit} onBas={onBit} />
        </span>
      )}
      {sabitAcik && !sabitGecerli(bas, bit) ? (
        <span className="dui-pz-hata" data-testid="zamanla-tarih-hata">
          {bas && bit ? 'Başlangıç bitişten sonra olamaz' : 'Başlangıç ve bitiş tarihini girin'}
        </span>
      ) : (
        <span className="muted" data-testid="zamanla-sonraki">
          {sonraki ? (
            <>
              Sonraki gönderim <span className="dui-num">{zamanMetni(sonraki.sonraki)}</span>: <span className="dui-num">{sonrakiAralikMetni(sonraki, donemAdi)}</span>
            </>
          ) : sonrakiHata ? (
            'Sonraki gönderim hesaplanamadı'
          ) : (
            'Sonraki gönderim hesaplanıyor'
          )}
        </span>
      )}
    </>
  )
}

/** Zamanlananlar: var olan zamanlamanın dönemi. Yalnız dönem değişir; alıcı, süzgeç, saat aynen kalır. */
function DonemDuzenleDialog({ z, onClose, onKayit }: { z: Zamanlama; onClose: () => void; onKayit: () => Promise<unknown> }) {
  const hazirAralikli = !!z.hazirId && z.aralikli
  const [donem, setDonem] = useState<KayanDonem>(z.kayanDonem)
  const [bas, setBas] = useState(z.bas ?? '')
  const [bit, setBit] = useState(z.bit ?? '')
  const [hataMetni, setHata] = useState<string | null>(null)
  const [mesgul, setMesgul] = useState(false)
  const adi = donem === 'sabit' && hazirAralikli ? 'Sabit aralık' : donemEtiketi(donem)
  const s = useSonrakiGonderim({ siklik: z.siklik, gun: z.gun, saat: z.saat, donem, bas, bit })
  const gecerli = !(hazirAralikli && donem === 'sabit') || sabitGecerli(bas, bit)
  async function kaydet() {
    setMesgul(true)
    setHata(null)
    try {
      await apiSend('PUT', '/api/raporlar/zamanlamalar/{zamanlama_id}', {
        path: { zamanlama_id: z.id },
        // hazır raporda aralık alanı saklı aralığı yazar ya da siler; kayıtlı raporda aralık saklanmaz
        body: { kayan_donem: donem, ...(z.hazirId ? { aralik: donem === 'sabit' && bas && bit ? { bas, bit } : null } : {}) },
      })
      await onKayit()
      onClose()
    } catch (e) {
      setHata(hata(e))
    } finally {
      setMesgul(false)
    }
  }
  return (
    <Dialog
      open
      title="Dönemi değiştir"
      sub={`${z.ad} · ${z.siklikMetni}`}
      onClose={onClose}
      actions={
        <>
          <Button onClick={onClose}>Vazgeç</Button>
          <Button variant="primary" disabled={!gecerli || mesgul} onClick={() => void kaydet()}>
            Kaydet
          </Button>
        </>
      }
    >
      <div className="dui-stack">
        {hataMetni && (
          <NoticeCard kind="hata" title="Kaydedilemedi">
            {hataMetni}
          </NoticeCard>
        )}
        <Soru label="Hangi dönem" hint="alıcı, süzgeç ve saat aynen kalır">
          <DonemSecici
            secenekler={donemSecenekleri(hazirAralikli ? 'hazir' : z.aralikli ? 'kayitli' : 'yok')}
            donem={donem}
            onDonem={setDonem}
            sabitTarih={hazirAralikli}
            bas={bas}
            bit={bit}
            onBas={setBas}
            onBit={setBit}
            sonraki={s.veri}
            sonrakiHata={s.hata}
            donemAdi={adi}
          />
        </Soru>
      </div>
    </Dialog>
  )
}

/** Zamanla sekmesi: 5 soru + canlı cümle (karar 9). Kapsam = sayfanın süzgeci (firma, alan süzgeci). */
/** Tur 86 (telefon, onaylı tasarım): bu raporun mevcut zamanlamaları, kapalı bölümde. Yoksa ya da okunamazsa bölüm çizilmez. */
function MevcutZamanlamalar({ kaynak }: { kaynak: RaporKaynagi }) {
  const q = useApiGet('/api/raporlar/zamanlamalar')
  const liste = useMemo(() => zamanlamalarOku(q.data).filter((z) => ('raporId' in kaynak ? z.raporId === kaynak.raporId : z.hazirId === kaynak.hazirId)), [q.data, kaynak])
  if (!liste.length) return null
  return (
    <details className="dui-pz-telefon__bolum" data-testid="zamanla-mevcut">
      <summary>Mevcut zamanlamalar · {fmtInt(liste.length)}</summary>
      <ul className="dui-stack">
        {liste.map((z) => (
          <li key={z.id} className="dui-pz-telefon__mevcut">
            <span>{z.siklikMetni}</span>
            <span className="dui-num">{fmtInt(z.aliciSayisi) ?? '—'} alıcı</span>
          </li>
        ))}
      </ul>
    </details>
  )
}

function ZamanlaSekmesi({ kaynak, ek, ceyrek, kuruldu, setKuruldu, paylas = true, eylemYuvasi }: { kaynak: RaporKaynagi; ek?: RaporParametresi; ceyrek: boolean; kuruldu: ZamanlaSonucu | null; setKuruldu: (k: ZamanlaSonucu | null) => void; paylas?: boolean; eylemYuvasi: HTMLElement | null }) {
  const telefon = useMedia(MQ_PHONE)
  const qc = useQueryClient()
  const { firma, yil, suzgec } = useFilters()
  const [siklik, setSiklik] = useState<Siklik>('haftalik')
  const [gun, setGun] = useState(0)
  const [ayGunu, setAyGunu] = useState(1)
  const [saat, setSaat] = useState('08:00')
  const [donemSecim, setDonem] = useState<KayanDonem>('bu_yil')
  // Tur 41 P: sayfada tarih aralığı seçiliyse zamanlama o aralıkla kurulur ("Raporun dönemi"; sunucu kayan dönemle 400)
  const sabitAralik = ek?.bas && ek.bit ? { bas: ek.bas, bit: ek.bit } : null
  // Tur 42 K1: sayfadaki aralık bu/geçen çeyrekse varsayılan KAYAN çeyrek (her gönderimde ilerler)
  const sayfaCeyregi = ceyrek ? ceyrekKodu(sabitAralik, new Date()) : null
  // Tur 78: aralık alan hazır raporda dönem seçilir ve kayar. Kullanıcı seçene dek sıklığın önerisi izlenir; sayfadaki elle
  // aralık "Sabit aralık" seçilince dolu gelir, seçili gelmez.
  const hazirAralikli = ceyrek && 'hazirId' in kaynak
  const [donemElle, setDonemElle] = useState<KayanDonem | null>(null)
  const [sabitElle, setSabitElle] = useState<{ bas?: string; bit?: string }>({})
  const sabitBas = sabitElle.bas ?? sabitAralik?.bas ?? ''
  const sabitBit = sabitElle.bit ?? sabitAralik?.bit ?? ''
  const donem: KayanDonem = hazirAralikli ? (donemElle ?? sayfaCeyregi ?? SIKLIK_ONERISI[siklik]) : sabitAralik ? 'sabit' : donemSecim
  const sabitSecili = hazirAralikli && donem === 'sabit'
  const [bicim, setBicim] = useState<Bicim>('xlsx')
  const [veriYoksa, setVeriYoksa] = useState<'gonder' | 'gonderme'>('gonder')
  const [alicilar, setAlicilar] = useState<Hedef[]>([])
  const [hataMetni, setHata] = useState<string | null>(null)
  // Tur 49-P: ilk gönderim bir sonraki vadeyi (haftalık → gelecek hafta) beklemesin — varsayılan "şimdi de gönder"
  const [simdiGonder, setSimdiGonder] = useState(true)
  const [mesgul, setMesgul] = useState(false)
  const onizleme = useOnizleme(alicilar, kaynak)
  const kendineSec = (h: Hedef) => setAlicilar([h])
  const kisi = kisiSayisi(onizleme)
  // Tur 84: önizleme düğmeyi bekletmez; kapalı yalnız önizlemeler bitip gidecek kişi kalmadıysa (`kisi` bekleyenleri sayar)
  const gecerli = kisi > 0 && saatGecerli(saat) && (!sabitSecili || sabitGecerli(sabitBas, sabitBit))
  const gunDegeri = siklik === 'haftalik' ? gun : siklik === 'aylik' ? ayGunu : 0
  const donemAdi = sabitSecili
    ? sabitGecerli(sabitBas, sabitBit)
      ? `${fmtDate(sabitBas)}–${fmtDate(sabitBit)}`
      : 'Sabit aralık'
    : donem === 'sabit' && sabitAralik
      ? `${fmtDate(sabitAralik.bas)}–${fmtDate(sabitAralik.bit)}`
      : donemEtiketi(donem)
  // Aralık almayan raporda adım eski metniyle kalır: sonraki gönderim satırı yalnız dönem seçiminde
  const sonraki = useSonrakiGonderim({ siklik, gun: gunDegeri, saat, donem, bas: sabitSecili ? sabitBas : '', bit: sabitSecili ? sabitBit : '' }, ceyrek)
  const sonrakiCumle =
    ceyrek && sonraki.veri && !(sabitSecili && !sabitGecerli(sabitBas, sabitBit))
      ? `Sonraki gönderim ${zamanMetni(sonraki.veri.sonraki)}: ${sonrakiAralikMetni(sonraki.veri, donemAdi)}`
      : null
  const cumle = zamanlamaCumlesi({ siklik, gun: gunDegeri, saat, donem: donemAdi, kisi, bicim, veriYoksa, sonraki: sonrakiCumle })

  async function kaydet() {
    setMesgul(true)
    setHata(null)
    try {
      const out = await apiSend('POST', '/api/raporlar/zamanlamalar', {
        body: {
          ...kaynakSorgusu(kaynak),
          siklik,
          gun: siklik === 'haftalik' ? gun : siklik === 'aylik' ? ayGunu : null,
          saat,
          kayan_donem: donem,
          bicim,
          veri_yoksa: veriYoksa,
          alicilar: alicilar.map((h) => ({ tur: h.tur, id: h.id })),
          kapsam: zamanlamaKapsami({ firma, yil, f: suzgec.f }, donem, sabitSecili ? { ...ek, bas: sabitBas, bit: sabitBit } : ek),
          simdi_gonder: simdiGonder,
        },
      })
      const z = zamanlamaOku(out)
      const ilk = gonderimSonucuOku((out as { simdi?: unknown } | null)?.simdi)
      await qc.invalidateQueries({ queryKey: ['api', '/api/raporlar/zamanlamalar'] })
      setKuruldu({
        metin: z ? `${z.siklikMetni} · sonraki gönderim ${zamanMetni(z.sonraki)} · ${fmtInt(z.aliciSayisi) ?? '—'} alıcı` : 'Zamanlandı',
        sonrakiUc: z?.sonrakiUc ?? [],
        cumle,
        ilk: ilk ? { metin: ilk.hazirlaniyor ? gonderimMetni(ilk, 'İlk gönderim') : `İlk gönderim şimdi yapıldı: ${gonderimMetni(ilk)}`, sorunlu: gonderimSorunlu(ilk) } : null,
      })
    } catch (e) {
      setHata(hata(e))
    } finally {
      setMesgul(false)
    }
  }

  if (kuruldu)
    return (
      <div className="dui-stack" data-testid="zamanla-kuruldu">
        <NoticeCard kind="bilgi" title="Zamanlandı">
          {kuruldu.metin}
        </NoticeCard>
        <p className="dui-pz-cumle">{kuruldu.cumle}</p>
        {kuruldu.sonrakiUc.length > 0 && (
          <div>
            <p className="muted">Sonraki 3 gönderim</p>
            <ol className="dui-stack dui-num" data-testid="zamanla-sonraki-uc">
              {kuruldu.sonrakiUc.map((v) => (
                <li key={v}>{zamanMetni(v)}</li>
              ))}
            </ol>
          </div>
        )}
        {kuruldu.ilk && (
          <NoticeCard kind={kuruldu.ilk.sorunlu ? 'kismi' : 'bilgi'} title="İlk gönderim">
            <span data-testid="zamanla-ilk-gonderim">{kuruldu.ilk.metin}</span>
          </NoticeCard>
        )}
      </div>
    )
  const hataKarti = hataMetni && (
    <NoticeCard kind="hata" title="Zamanlanamadı">
      {hataMetni}
    </NoticeCard>
  )
  const aliciDenetimi = paylas ? <AliciEkle secili={alicilar} onEkle={(h) => setAlicilar([...alicilar, h])} /> : <KendineAlici secili={alicilar} onSec={kendineSec} />
  const aliciListesi = <AliciListesi liste={onizleme} kaynak={kaynak} onKaldir={paylas ? (h) => setAlicilar(alicilar.filter((x) => hedefAnahtari(x) !== hedefAnahtari(h))) : undefined} />
  const siklikDenetimi = (
    <Segmented<Siklik>
      label="Sıklık"
      value={siklik}
      onChange={setSiklik}
      options={[
        { value: 'gunluk', label: 'Günlük' },
        { value: 'haftalik', label: 'Haftalık' },
        { value: 'aylik', label: 'Aylık' },
      ]}
    />
  )
  const ayGunuDenetimi = (
    <Select
      aria-label="Ayın günü"
      value={String(ayGunu)}
      onChange={(e) => setAyGunu(Number(e.target.value))}
      options={Array.from({ length: 28 }, (_, i) => ({
        value: String(i + 1),
        label: `ayın ${i + 1}’i`,
      }))}
    />
  )
  const saatDenetimi = <TextInput type="time" aria-label="Saat" value={saat} onChange={(e) => setSaat(e.target.value)} />
  const donemDenetimi = hazirAralikli ? (
    <span className="dui-stack" data-testid="zamanla-donem">
      <DonemSecici
        secenekler={donemSecenekleri('hazir')}
        donem={donem}
        onDonem={setDonemElle}
        sabitTarih
        bas={sabitBas}
        bit={sabitBit}
        onBas={(bas) => setSabitElle({ bas, bit: sabitBit })}
        onBit={(bit) => setSabitElle({ bas: sabitBas, bit })}
        sonraki={sonraki.veri}
        sonrakiHata={sonraki.hata}
        donemAdi={donemAdi}
      />
      {(ek?.n !== undefined || !!ek?.hizmet?.length) && (
        <span className="muted">
          {ek?.n !== undefined ? `ilk ${ek.n} ürün` : ''}
          {ek?.n !== undefined && ek?.hizmet?.length ? ' · ' : ''}
          {ek?.hizmet?.length ? `${ek.hizmet.length} hizmet grubu` : ''}
        </span>
      )}
    </span>
  ) : sabitAralik ? (
    <p className="muted" data-testid="zamanla-aralik">
      Raporun aralığı: {fmtDate(sabitAralik.bas)}–{fmtDate(sabitAralik.bit)} · her gönderimde aynı aralık
      {ek?.n !== undefined ? ` · ilk ${ek.n} ürün` : ''}
      {ek?.hizmet?.length ? ` · ${ek.hizmet.length} hizmet grubu` : ''}
    </p>
  ) : ceyrek ? (
    <DonemSecici
      secenekler={donemSecenekleri('kayitli')}
      donem={donem}
      onDonem={setDonem}
      sabitTarih={false}
      bas=""
      bit=""
      onBas={() => undefined}
      onBit={() => undefined}
      sonraki={sonraki.veri}
      sonrakiHata={sonraki.hata}
      donemAdi={donemAdi}
    />
  ) : (
    <Select aria-label="Dönem" value={donem} onChange={(e) => setDonem(e.target.value as KayanDonem)} options={DONEMLER} />
  )
  const bicimDenetimi = (
    <Segmented<Bicim>
      label="Biçim"
      value={bicim}
      onChange={setBicim}
      options={BICIM_SECENEKLERI.map((b) => ({
        value: b,
        label: BICIM_ADI[b],
      }))}
    />
  )
  const veriYoksaDenetimi = (
    <Segmented<'gonder' | 'gonderme'>
      label="Veri yoksa"
      value={veriYoksa}
      onChange={setVeriYoksa}
      options={[
        { value: 'gonder', label: 'Yine gönder' },
        { value: 'gonderme', label: 'O dönem gönderme' },
      ]}
    />
  )
  const kapaliNedeni = mesgul ? undefined : kisi === 0 ? 'Önce alıcı ekleyin' : !saatGecerli(saat) ? 'Saati girin' : 'Tarih aralığını girin'
  const eylem = (
    <AltEylem yuva={eylemYuvasi}>
      <Button variant="primary" disabled={!gecerli || mesgul} neden={kapaliNedeni} onClick={() => void kaydet()}>
        {mesgul ? 'Kuruluyor…' : 'Zamanla'}
      </Button>
    </AltEylem>
  )
  if (telefon)
    return (
      <div className="dui-stack dui-pz-telefon" data-testid="zamanla-telefon">
        {hataKarti}
        {aliciDenetimi}
        {aliciListesi}
        <Soru label="Sıklık">{siklikDenetimi}</Soru>
        <div className="dui-pz-telefon__cift">
          {siklik === 'haftalik' && (
            <Soru label="Gün">
              <Select aria-label="Haftanın günü" value={String(gun)} onChange={(e) => setGun(Number(e.target.value))} options={GUNLER.map((g, i) => ({ value: String(i), label: g }))} />
            </Soru>
          )}
          {siklik === 'aylik' && <Soru label="Gün">{ayGunuDenetimi}</Soru>}
          <Soru label="Saat">{saatDenetimi}</Soru>
        </div>
        <Soru label="Dönem">{donemDenetimi}</Soru>
        <Soru label="Biçim">{bicimDenetimi}</Soru>
        <details className="dui-pz-telefon__bolum" data-testid="zamanla-diger">
          <summary>Diğer seçenekler</summary>
          <Checkbox label="İlk raporu şimdi de gönder" checked={simdiGonder} onChange={(e) => setSimdiGonder(e.currentTarget.checked)} />
          <Soru label="Veri yoksa">{veriYoksaDenetimi}</Soru>
        </details>
        <MevcutZamanlamalar kaynak={kaynak} />
        {eylem}
      </div>
    )
  return (
    <div className="dui-stack">
      {hataKarti}
      <div className="dui-pz-iki">
        <Soru label="1 · Ne zaman">
          {siklikDenetimi}
          {siklik === 'haftalik' && (
            <Segmented<string> label="Haftanın günü" value={String(gun)} onChange={(v) => setGun(Number(v))} options={GUNLER.map((g, i) => ({ value: String(i), label: g }))} />
          )}
          {siklik === 'aylik' && ayGunuDenetimi}
          {saatDenetimi}
        </Soru>
        <div className="dui-stack">
          <Soru label="2 · Hangi dönem" hint={hazirAralikli ? 'kayan dönem her gönderimde o günün tarihine göre yeniden hesaplanır; hafta Pazartesi–Pazar' : 'kayan dönem: her gönderimde o günün yılına ya da çeyreğine göre'}>
            {donemDenetimi}
          </Soru>
          <Checkbox label="İlk raporu şimdi de gönder" hint="kapalıysa ilk rapor bir sonraki gönderim saatinde düşer" checked={simdiGonder} onChange={(e) => setSimdiGonder(e.currentTarget.checked)} />
        </div>
        <div className="dui-stack">
          <Soru label={`3 · Kime · ${fmtInt(kisi) ?? '—'} kişi`}>
            {aliciDenetimi}
          </Soru>
          <Soru label="4 · Biçim" hint="kutuda cevap cümlesi, 4 sayı ve ilk 5 satır; PDF kutudaki PDF eylemiyle">
            {bicimDenetimi}
          </Soru>
          <Soru label="5 · Veri yoksa" hint="yine gönder: kutuda “veri yok” yazar · gönderme: size “gönderilmedi: veri yok” notu düşer">
            {veriYoksaDenetimi}
          </Soru>
        </div>
      </div>
      {aliciListesi}
      <div className="dui-pz-son">
        <p className="dui-pz-cumle" data-testid="zamanla-cumle">
          {cumle}
        </p>
        {eylem}
      </div>
    </div>
  )
}

interface ZamanlaSonucu {
  metin: string
  sonrakiUc: string[]
  cumle: string
  ilk: { metin: string; sorunlu: boolean } | null
}

export type PencereSekmesi = 'paylas' | 'zamanla'

/** Paylaş + Zamanla tek pencere (karar 7). Çubuktaki düğme ilgili sekmeyi açar. Paylaş yalnız kayıtlı raporda
 * (hazır raporda önce Kaydet); izin kapalı sekme kilitli + neden. */
export function PaylasZamanlaDialog({
  kaynak,
  ad,
  open,
  onClose,
  sekme = 'paylas',
  ek,
  ceyrek = false,
  izin: izinProp,
}: {
  kaynak: RaporKaynagi
  ad: string
  open: boolean
  onClose: () => void
  sekme?: PencereSekmesi
  ek?: RaporParametresi
  /** Tur 42 K1: kayan çeyrek sunulur mu (aralık alan rapor) */
  ceyrek?: boolean
  izin?: RaporIzni
}) {
  // Tur 50-M: izin verilmezse rolün izinleri (/me, Tur 50-C); asıl kilit sunucuda (403 + aynı neden)
  const rolIzni = useRaporIzinleri()
  const izin: RaporIzni = izinProp ?? rolIzni
  const telefon = useMedia(MQ_PHONE)
  const [aktif, setAktif] = useState<PencereSekmesi>(sekme)
  const [acikSekme, setAcikSekme] = useState(sekme)
  if (open && acikSekme !== sekme) {
    // pencere başka sekmeyle yeniden açıldı (render sırasında senkron — ek efekt yok)
    setAcikSekme(sekme)
    setAktif(sekme)
  }
  const [paylasSonuc, setPaylasSonuc] = useState<PaylasSonucu | null>(null)
  const [kuruldu, setKuruldu] = useState<ZamanlaSonucu | null>(null)
  const [eylemYuvasi, setEylemYuvasi] = useState<HTMLElement | null>(null)
  const raporId = 'raporId' in kaynak ? kaynak.raporId : null
  const kilit: Record<PencereSekmesi, string | null> = {
    paylas: !izin.paylas ? IZIN_NEDENI.paylas : raporId === null ? 'Hazır rapor paylaşılmaz — önce Kaydet ile Raporlarım’a alın' : null,
    zamanla: !izin.zamanla ? IZIN_NEDENI.zamanla : null,
  }
  const kapat = () => {
    setPaylasSonuc(null)
    setKuruldu(null)
    onClose()
  }
  const bitti = aktif === 'paylas' ? paylasSonuc !== null : kuruldu !== null
  return (
    <Dialog
      open={open}
      title={aktif === 'paylas' ? 'Paylaş' : 'Zamanla'}
      sub={telefon ? undefined : `${ad} · her alıcı kendi yetkisiyle görür`}
      icon={aktif === 'paylas' ? 'user' : 'clock'}
      onClose={kapat}
      altSayfa
      footerNote={telefon ? undefined : 'Rapor programın içinde “Gelen raporlar” kutusuna düşer (e-posta yok). Yetkisi raporu boşaltan alıcıya gitmez.'}
      actions={
        bitti ? (
          <Button variant="primary" onClick={kapat}>
            Tamam
          </Button>
        ) : (
          <>
            <Button onClick={kapat}>Vazgeç</Button>
            <span ref={setEylemYuvasi} className="dui-pz-alt-yuva" />
          </>
        )
      }
    >
      <Tabs
        size="sm"
        label="Paylaş ya da zamanla"
        idBase="pz-pencere"
        overflow={false}
        items={(['paylas', 'zamanla'] as const).map((k) => ({
          key: k,
          label: `${k === 'paylas' ? 'Paylaş' : 'Zamanla'}${kilit[k] ? ' · kilitli' : ''}`,
          hint: kilit[k] ?? undefined,
        }))}
        active={aktif}
        onChange={setAktif}
      />
      <div role="tabpanel" id={`pz-pencere-panel-${aktif}`} aria-label={aktif === 'paylas' ? 'Paylaş' : 'Zamanla'}>
        {kilit[aktif] ? (
          <NoticeCard kind="bilgi" title={aktif === 'paylas' ? 'Paylaş kapalı' : 'Zamanla kapalı'}>
            <span data-testid="sekme-kilit-nedeni">{kilit[aktif]}</span>
          </NoticeCard>
        ) : aktif === 'paylas' && raporId !== null ? (
          <PaylasSekmesi raporId={raporId} sonuc={paylasSonuc} setSonuc={setPaylasSonuc} eylemYuvasi={eylemYuvasi} />
        ) : (
          <ZamanlaSekmesi kaynak={kaynak} ek={ek} ceyrek={ceyrek} kuruldu={kuruldu} setKuruldu={setKuruldu} paylas={izin.paylas} eylemYuvasi={eylemYuvasi} />
        )}
      </div>
    </Dialog>
  )
}

/** Geriye uyum: eski çağıranlar (oluşturucu) — aynı pencere, Paylaş sekmesinde açılır. */
export function PaylasDialog({ raporId, ad, open, onClose, izin }: { raporId: number; ad: string; open: boolean; onClose: () => void; izin?: RaporIzni }) {
  return <PaylasZamanlaDialog kaynak={{ raporId }} ad={ad} open={open} onClose={onClose} sekme="paylas" izin={izin} />
}

/** Geriye uyum: aynı pencere, Zamanla sekmesinde açılır. */
export function ZamanlaDialog({ kaynak, ad, open, onClose, ek, ceyrek = false, izin }: { kaynak: RaporKaynagi; ad: string; open: boolean; onClose: () => void; ek?: RaporParametresi; ceyrek?: boolean; izin?: RaporIzni }) {
  return <PaylasZamanlaDialog kaynak={kaynak} ad={ad} open={open} onClose={onClose} sekme="zamanla" ek={ek} ceyrek={ceyrek} izin={izin} />
}


/** Alıcı olarak önizle (D): o kişinin/profilin yetkisiyle yeniden hesap — satır yok, toplam küçülür, maske yok. */
export function OnunGozuylePage() {
  const [sp] = useSearchParams()
  const { search } = useLocation()
  const { firma, yil, suzgec } = useFilters()
  const tur = sp.get('hedef_tur') === 'profil' ? 'profil' : 'kullanici'
  const hedefId = Number(sp.get('hedef_id') ?? '-1')
  const hazirId = sp.get('hazir_id')
  const raporId = sp.get('rapor_id') !== null ? Number(sp.get('rapor_id')) : null
  const query = {
    hedef_tur: tur,
    hedef_id: hedefId,
    tam: true,
    ...(hazirId ? { hazir_id: hazirId } : { rapor_id: raporId ?? -1 }),
    year: yil ?? undefined,
    company_id: firma ?? undefined,
    f: suzgec.f.length ? suzgec.f : undefined,
  }
  // Tur 83 (#22): bağlantıda alıcı ya da rapor yoksa istek ATILMAZ (sunucu haklı olarak 422 veriyordu) — ekran nedenini yazar
  const parametreVar = sp.get('hedef_id') !== null && Number.isInteger(hedefId) && hedefId >= 0 && (!!hazirId || (raporId !== null && Number.isInteger(raporId) && raporId >= 0))
  const q = useApiGet('/api/raporlar/alici-gorunumu', { query }, { enabled: parametreVar })
  const o = q.data as Record<string, unknown> | undefined
  const g = aliciGorunumuOku(o)
  const hedef = hedefOku(o?.hedef)
  // satır → çekmece bağlantısı önizlemede YOK (çekmece bakanın kendi yetkisiyle açılırdı)
  const h = useMemo(() => {
    const x = hazirOku(o?.rapor)
    return x && x.tablo ? { ...x, tablo: { ...x.tablo, kayitlar: [] } } : x
  }, [o])
  const geri = new URLSearchParams(search)
  for (const k of ['hedef_tur', 'hedef_id', 'hazir_id', 'rapor_id']) geri.delete(k)
  const donus = hazirId ? `/raporlar/hazir/${encodeURIComponent(hazirId)}` : `/raporlar/${raporId ?? ''}`
  const ozet = o?.ozet as Record<string, unknown> | undefined
  return (
    <PageFrame
      density="belge"
      className="page dui-listpage"
      baslik={h?.soru ?? (typeof ozet?.soru === 'string' ? ozet.soru : 'Rapor')}
      amac="Raporu alıcının yetkisiyle önizlersiniz; yalnız onun görebildiği satırlar ve toplamlar."
    >
      <NoticeCard
        kind="kismi"
        title={`${hedef?.ad ?? 'Alıcı'} olarak görüyorsunuz`}
        action={
          <Link
            className={dugmeSinifi()}
            to={{
              pathname: donus,
              search: geri.toString() ? `?${geri.toString()}` : '',
            }}
          >
            Önizlemeden çık
          </Link>
        }
      >
        {g
          ? `Sizden farkı: ${g.ayni ? 'yok — sizinle aynı' : (g.kapsam ?? '—')}. Yetkisi dışındaki satırlar yok, toplam onun kayıtlarından; sizin göremediğiniz kayıt burada da yok.`
          : ''}
      </NoticeCard>
      {!parametreVar && (
        <EmptyState kind="veri-yok" title="Önizlenecek alıcı ya da rapor seçilmedi" testId="gozuyle-parametre-yok">
          Bu ekran bir raporun Paylaş penceresinde alıcının yanındaki “Onun gözüyle” bağlantısıyla açılır; bağlantıda alıcı ve rapor bilgisi yok.
        </EmptyState>
      )}
      {q.isLoading && <Skeleton label="Alıcının gözüyle hesaplanıyor" />}
      {q.isError && <ErrorState title="Önizleme açılamadı" message={errorText(q.error)} onRetry={() => void q.refetch()} />}
      {g?.bos && (
        <EmptyState kind="yetki-yok" title="Bu alıcıya rapor gitmez">
          {g.bos}
        </EmptyState>
      )}
      {h && <HazirGovde h={h} refTarih={veriTarihi(o)} />}
      {!h && ozet && <OzetGovde v={{ ozet }} refTarih={veriTarihi(o)} />}
    </PageFrame>
  )
}

/** Kutu ve önizleme gövdesi: cevap cümlesi + ≤4 sayı + ilk satırlar + dayanak (karar 8). `refTarih` (Z5): tablonun
 * göreli tarihi ("Onun gözüyle" yanıtının veri tarihi); verilmezse bugün (Gelen kutusu anlık görüntüsü). */
/** Tur 89-G denetim: gelen görüntüsünde listeyi kısaltan kaynak ekran değil gelen kaydın kendisi (ilk 50 satır saklanır) */
const KESIM_NOTU_GELEN = 'gelen kayıt listenin yalnız ilk satırlarını saklar; toplam satırların tümünden — tamamı için Denk’te açın'

export function OzetGovde({ v, refTarih }: { v: unknown; refTarih?: string }) {
  // gelenOzetOku `{ozet}` sarmalını okur
  const oz = useMemo(() => gelenOzetOku(v), [v])
  if (!oz) return null
  // Tur 89-G: hazır raporun görüntüsü hazır rapor sayfasının gövdesiyle (aynı KPI şeridi, sütun grupları, dayanak, baskı)
  if (oz.hazir) return <HazirGovde h={oz.hazir} refTarih={refTarih} kesimNotu={KESIM_NOTU_GELEN} />
  return (
    <>
      <Card>
        <p className="dui-sentence" data-testid="gelen-cevap">
          {oz.cevap}
        </p>
      </Card>
      {oz.sayilar.length > 0 && (
        <MetricStrip
          label="Raporun sayıları"
          // Tur 88-C3: tanım yazısız (i) simgesinde değil, etiketin kendisinde (ekran kuralı A5; hazır raporla aynı)
          bilgiEtikette
          items={oz.sayilar.map((s, i) => ({
            key: `${s.ad}-${i}`,
            label: s.ad,
            value: s.deger === null ? null : ozetSayiMetni(s),
            info: `${s.n === null ? 'kayıt sayısı yok' : `${fmtInt(s.n)} kayıt`}${s.deger === null && s.neden ? ` · ${s.neden}` : ''}`,
          }))}
        />
      )}
      {oz.sutunlar.length > 0 && (
        <Card
          title={
            oz.satirlar.length < oz.satirSayisi ? `İlk ${fmtInt(oz.satirlar.length)} / ${fmtInt(oz.satirSayisi)} satır` : `${fmtInt(oz.satirSayisi)} satır`
          }
        >
          {oz.satirlar.length === 0 ? (
            <p className="muted">veri yok — bu kapsamda listelenecek satır yok</p>
          ) : (
            <FiltreliGrupTablo
              tablo="gelen-rapor"
              label="Rapor tablosu"
              refTarih={refTarih}
              rows={oz.satirlar.map((r, i) => ({ i, r }))}
              rowKey={(x) => String(x.i)}
              columns={oz.sutunlar.map(
                (c): Column<{ i: number; r: Record<string, unknown> }> => ({
                  key: c.anahtar,
                  header: c.baslik,
                  align: OZET_SAYISAL.has(c.tur) ? 'end' : 'start',
                  cell: (x) => ozetHucre(x.r[c.anahtar], c.tur),
                  sortValue: (x) => {
                    const v = x.r[c.anahtar]
                    return typeof v === 'number' || typeof v === 'string' ? v : null
                  },
                }),
              )}
              turler={Object.fromEntries(oz.sutunlar.map((c) => [c.anahtar, (OZET_SAYISAL.has(c.tur) ? 'sayi' : c.tur === 'date' ? 'tarih' : 'metin') as SutunTuru]))}
            />
          )}
        </Card>
      )}
      {oz.dayanak.length > 0 && (
        <footer className="dui-printbreak" aria-label="Dayanak">
          <p className="muted" data-testid="gelen-dayanak">
            <strong>Dayanak</strong> · {oz.dayanak.join(' · ')}
          </p>
        </footer>
      )}
    </>
  )
}

const OZET_SAYISAL = new Set(['int', 'num', 'fiyat', 'kur', 'money', 'pct', 'vade'])


/** Tablo "Ne zaman": saklı sabit aralık tarihiyle yazılır, kayan dönem adıyla (eski kayıt da aynı yoldan). */
const zamanlamaDonemYazisi = (z: Zamanlama) =>
  `${z.siklikMetni} · ${z.kayanDonem === 'sabit' && z.bas && z.bit ? `${fmtDate(z.bas)}–${fmtDate(z.bit)}` : z.donemMetni}`

/** Zamanlananlar (karar 9): Sonraki / Son gönderim / Veri yoksa; Duraklat · Sürdür · Şimdi gönder; altında Gönderim
 * geçmişi (hata ve "veri yok" dahil). Kendi kurduklarınız (Yönetici hepsini görür). Değiştirme masaüstünde. */
export function Zamanlananlar({ masaustu, izin: izinProp }: { masaustu: boolean; izin?: RaporIzni }) {
  const qc = useQueryClient()
  // Tablet ve altında (<1280) pencere yedi sütunu yatay kaydırmadan almaz: Sonraki, Son gönderim, Veri yoksa dönem sütununda birleşir.
  const dar = useMedia(MQ_TABLET_DOWN)
  // Tur 50-C/50-M: Şimdi gönder · Duraklat/Sürdür = zamanlamayı değiştirmek → rapor.zamanla (silme açık)
  const rolIzni = useRaporIzinleri()
  const zamanlayabilir = (izinProp ?? rolIzni).zamanla
  const q = useApiGet('/api/raporlar/zamanlamalar')
  const liste = useMemo(() => zamanlamalarOku(q.data), [q.data])
  const [hataMetni, setHata] = useState<string | null>(null)
  const [gonderim, setGonderim] = useState<(GonderimKarti & { id: number; ad: string; hazirlaniyor: boolean }) | null>(null)
  const [donemi, setDonemi] = useState<Zamanlama | null>(null)
  const [simdiId, setSimdiId] = useState<number | null>(null)
  const yenile = () => qc.invalidateQueries({ queryKey: ['api', '/api/raporlar/zamanlamalar'] })
  // Tur 84: arkadaki gönderim sürerken liste GONDERIM_YENILEME_MS'de bir tazelenir; bitince durur, Gelen raporlar da tazelenir
  const suruyor = liste.some((z) => z.gonderimSuruyor)
  const onceSuruyor = useRef(false)
  useEffect(() => {
    if (onceSuruyor.current && !suruyor) {
      void qc.invalidateQueries({ queryKey: ['api', '/api/raporlar/gelen'] })
      void qc.invalidateQueries({ queryKey: ['api', '/api/raporlar/gelen/sayi'] })
    }
    onceSuruyor.current = suruyor
    if (!suruyor) return
    const t = window.setInterval(() => void qc.invalidateQueries({ queryKey: ['api', '/api/raporlar/zamanlamalar'] }), GONDERIM_YENILEME_MS)
    return () => window.clearInterval(t)
  }, [suruyor, qc])
  // "Hazırlanıyor" kartı, KENDİ satırının koşusu bitince gerçek sonuca döner (liste "sürüyor"u hiç görmese de, başka satır sürse de).
  // Yalnız taze listeyle karar verilir; kutular koşunun sonucuyla tazelendikten sonra kart değişir.
  useEffect(() => {
    if (!gonderim?.hazirlaniyor || !q.isSuccess || q.isFetching) return
    const satir = liste.find((z) => z.id === gonderim.id)
    if (!satir || satir.gonderimSuruyor) return
    const kart = gonderimBitisKarti(satir)
    if (!kart) return
    void Promise.all([
      qc.invalidateQueries({ queryKey: ['api', '/api/raporlar/gelen'] }),
      qc.invalidateQueries({ queryKey: ['api', '/api/raporlar/gelen/sayi'] }),
    ]).then(() => setGonderim((g) => (g?.hazirlaniyor && g.id === satir.id ? { ...g, ...kart, hazirlaniyor: false } : g)))
  }, [gonderim, liste, q.isSuccess, q.isFetching, qc])
  async function islem(f: () => Promise<unknown>) {
    setHata(null)
    setGonderim(null)
    try {
      await f()
      await yenile()
    } catch (e) {
      setHata(hata(e))
    }
  }
  /** Tur 49-P "Şimdi gönder": takvimi değiştirmeden bir kez çalıştırır; sonuç sayıyla yazılır (sessiz başarı yok). */
  const simdiGonder = async (z: { id: number; ad: string }) => {
    setSimdiId(z.id)
    await islem(async () => {
      const out = await apiSend('PUT', '/api/raporlar/zamanlamalar/{zamanlama_id}', {
        path: { zamanlama_id: z.id },
        body: { simdi_gonder: true },
      })
      const s = gonderimSonucuOku((out as { simdi?: unknown } | null)?.simdi)
      await qc.invalidateQueries({ queryKey: ['api', '/api/raporlar/gelen'] })
      await qc.invalidateQueries({ queryKey: ['api', '/api/raporlar/gelen/sayi'] })
      await yenile() // kart, basıştan önceki listenin simdi_son'uyla değerlendirilmesin
      setGonderim({ id: z.id, ad: z.ad, hazirlaniyor: !!s?.hazirlaniyor, ...(s ? { baslik: gonderimBasligi(s), metin: gonderimMetni(s), sorunlu: gonderimSorunlu(s) } : GONDERIM_OKUNAMADI) })
    })
    setSimdiId(null)
  }
  const gecmis = useMemo(
    () =>
      liste
        .flatMap((z) => z.gecmis.map((k) => ({ z, k })))
        .sort((a, b) => (a.k.vade < b.k.vade ? 1 : -1))
        .slice(0, 10),
    [liste],
  )
  const sonrakiYazisi = (z: (typeof liste)[number]) => (z.aktif ? `${zamanMetni(z.sonraki)}${z.sonrakiAralik ? `: ${sonrakiAralikMetni(z.sonrakiAralik, '')}` : ''}` : 'duraklatıldı')
  const sonYazisi = (z: (typeof liste)[number]) => (z.gonderimSuruyor ? 'Gönderiliyor' : sonGonderimYazisi(z))
  const veriYoksaYazisi = (z: (typeof liste)[number]) => (z.veriYoksa === 'gonderme' ? 'gönderme' : 'yine gönder')
  if (q.isLoading) return <Skeleton label="Zamanlananlar yükleniyor" />
  if (q.isError)
    return (
      <NoticeCard kind="hata" title="Zamanlananlar alınamadı">
        {errorText(q.error)}
      </NoticeCard>
    )
  if (!liste.length) return <p className="muted">Zamanlanmış rapor yok. Bir raporu açıp “Zamanla” ile kurun.</p>
  return (
    <>
      {hataMetni && (
        <NoticeCard kind="hata" title="İşlem yapılamadı">
          {hataMetni}
        </NoticeCard>
      )}
      {gonderim && (
        <NoticeCard kind={gonderim.sorunlu ? 'kismi' : 'bilgi'} title={`${gonderim.baslik} · ${gonderim.ad}`}>
          <span data-testid="zamanlama-simdi-sonuc">{gonderim.metin}</span>
        </NoticeCard>
      )}
      {donemi && <DonemDuzenleDialog z={donemi} onClose={() => setDonemi(null)} onKayit={yenile} />}
      <div className="dui-pz-zamanlananlar">
      <FiltreliGrupTablo
        tablo={dar ? 'zamanlananlar-dar' : 'zamanlananlar'}
        label="Zamanlananlar"
        rows={liste}
        rowKey={(z) => String(z.id)}
        filtrelenmez={['islem']}
        turler={{ son: 'tarih', sonraki: 'tarih' }}
        degerler={{ son: sonGonderimZamani, sonraki: (z) => (z.aktif ? z.sonraki : null) }}
        columns={[
          {
            key: 'rapor',
            header: 'Rapor',
            text: (z) => z.ad,
            cell: (z) => <Link to={z.hazirId ? `/raporlar/hazir/${encodeURIComponent(z.hazirId)}` : `/raporlar/${z.raporId ?? ''}`}>{z.ad}</Link>,
          },
          {
            key: 'siklik',
            header: 'Ne zaman',
            cell: (z) =>
              dar ? (
                <span className="dui-stack" data-testid="zamanlama-donem-birlesik">
                  <span>{zamanlamaDonemYazisi(z)}</span>
                  <span className="muted">Sonraki: {sonrakiYazisi(z)}</span>
                  <span className="muted">Son: {sonYazisi(z)}</span>
                  <span className="muted">Veri yoksa: {veriYoksaYazisi(z)}</span>
                </span>
              ) : (
                zamanlamaDonemYazisi(z)
              ),
            text: zamanlamaDonemYazisi,
          },
          { key: 'alicilar', header: 'Kime', cell: (z) => `${z.alicilar.map((h) => h.ad).join(', ')} · ${fmtInt(z.aliciSayisi) ?? '—'} kişi`, text: (z) => z.alicilar.map((h) => h.ad).join(', ') },
          ...(dar
            ? []
            : [
                { key: 'sonraki', header: 'Sonraki', cell: sonrakiYazisi },
                { key: 'son', header: 'Son gönderim', cell: sonYazisi },
                { key: 'veri', header: 'Veri yoksa', cell: veriYoksaYazisi, text: veriYoksaYazisi },
              ]),
          {
            key: 'islem',
            header: '',
            cell: (z) =>
              masaustu ? (
                <span key="i" className="dui-toolbar">
                  <IzinNedeni neden={zamanlayabilir ? null : IZIN_NEDENI.zamanla} />
                  <Button variant="ghost" icon="inbox" disabled={!zamanlayabilir || z.gonderimSuruyor || simdiId === z.id} aria-label="Şimdi gönder" onClick={() => void simdiGonder(z)}>
                    {z.gonderimSuruyor || simdiId === z.id ? 'Gönderiliyor…' : dar ? 'Gönder' : 'Şimdi gönder'}
                  </Button>
                  <Button variant="ghost" disabled={!zamanlayabilir} aria-label={`${z.ad}: dönemi değiştir`} onClick={() => setDonemi(z)}>
                    {dar ? 'Dönem' : 'Dönemi değiştir'}
                  </Button>
                  <Button
                    variant="ghost"
                    disabled={!zamanlayabilir}
                    onClick={() =>
                      void islem(() =>
                        apiSend('PUT', '/api/raporlar/zamanlamalar/{zamanlama_id}', {
                          path: { zamanlama_id: z.id },
                          body: { aktif: !z.aktif },
                        }),
                      )
                    }
                  >
                    {z.aktif ? 'Duraklat' : 'Sürdür'}
                  </Button>
                  <Button
                    variant="ghost"
                    icon="x"
                    label={`${z.ad}: zamanlamayı sil`}
                    onClick={() => void islem(() => apiSend('DELETE', '/api/raporlar/zamanlamalar/{zamanlama_id}', { path: { zamanlama_id: z.id } }))}
                  />
                </span>
              ) : (
                ''
              ),
          },
        ]}
      />
      </div>
      <section aria-label="Gönderim geçmişi" className="dui-pz-gecmis">
        <h3 className="dui-rk-konu__baslik">Gönderim geçmişi</h3>
        {gecmis.length === 0 ? (
          <p className="muted">Henüz gönderim yok.</p>
        ) : (
          <ul className="dui-stack" data-testid="gonderim-gecmisi">
            {gecmis.map(({ z, k }) => (
              <li key={`${z.id}-${k.vade}`} data-sorun={k.hata > 0 || k.veriYok > 0 ? 'evet' : undefined}>
                <span className="dui-num">{zamanMetni(k.vade)}</span> · <strong>{z.ad}</strong> · <span className={k.hata ? 'dui-pz-hata' : 'muted'}>{kosuMetni(k)}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  )
}

/** Tur 42 K1 — hazır rapor Raporlarım'a kaydedilir: sayfadaki süzgeç (firma, yıl/aralık, alan süzgeci) + raporun
 * parametreleri. Aralık bu/geçen çeyrekse varsayılan KAYAN çeyrek (her açılışta o günün çeyreği); istenirse sabit aralık. */
export function HazirKaydetDialog({ hazirId, ad, open, onClose, ek = {}, ceyrek = false, izin: izinProp }: { hazirId: string; ad: string; open: boolean; onClose: () => void; ek?: RaporParametresi; ceyrek?: boolean; izin?: RaporIzni }) {
  const qc = useQueryClient()
  // Tur 50-C/50-M: Raporlarım'a kaydetmek = rapor kurmak (rapor.kur)
  const rolIzni = useRaporIzinleri()
  const kurabilir = (izinProp ?? rolIzni).kur
  const { firma, yil, suzgec } = useFilters()
  const [isim, setIsim] = useState(ad)
  const sabitAralik = ek.bas && ek.bit ? { bas: ek.bas, bit: ek.bit } : null
  const sayfaCeyregi = ceyrek ? ceyrekKodu(sabitAralik, new Date()) : null
  const [aralikKipi, setAralikKipi] = useState<'kayan' | 'sabit'>('kayan')
  const [hataMetni, setHata] = useState<string | null>(null)
  const [kaydedildi, setKaydedildi] = useState(false)
  const [mesgul, setMesgul] = useState(false)
  const kayan = sayfaCeyregi && aralikKipi === 'kayan' ? sayfaCeyregi : null
  const kapat = () => {
    setHata(null)
    setKaydedildi(false)
    onClose()
  }
  async function kaydet() {
    setMesgul(true)
    setHata(null)
    try {
      await apiSend('POST', '/api/raporlar', { body: { name: isim.trim(), hazir: hazirKayitGovdesi(hazirId, { firma, yil, f: suzgec.f }, ek, kayan) } })
      await qc.invalidateQueries({ queryKey: ['api', '/api/raporlar'] })
      setKaydedildi(true)
    } catch (e) {
      setHata(e instanceof SendError || e instanceof Error ? e.message : 'Kaydedilemedi')
    } finally {
      setMesgul(false)
    }
  }
  return (
    <Dialog
      open={open}
      title="Raporlarım’a kaydet"
      sub={`${ad} · açınca aynı parametrelerle gelir`}
      icon="plus"
      onClose={kapat}
      actions={
        kaydedildi ? (
          <Button variant="primary" onClick={kapat}>
            Tamam
          </Button>
        ) : (
          <>
            <Button onClick={kapat}>Vazgeç</Button>
            <IzinNedeni neden={kurabilir ? null : IZIN_NEDENI.kur} />
            <Button variant="primary" disabled={!isim.trim() || mesgul || !kurabilir} onClick={() => void kaydet()}>
              Kaydet
            </Button>
          </>
        )
      }
    >
      {kaydedildi ? (
        <NoticeCard kind="bilgi" title="Kaydedildi">
          Raporlar › Raporlarım’da “{isim.trim()}” adıyla.
        </NoticeCard>
      ) : (
        <div className="dui-stack" data-testid="hazir-kaydet">
          {hataMetni && (
            <NoticeCard kind="hata" title="Kaydedilemedi">
              {hataMetni}
            </NoticeCard>
          )}
          <Field label="Ad">
            <TextInput aria-label="Rapor adı" value={isim} maxLength={120} onChange={(e) => setIsim(e.target.value)} />
          </Field>
          <Field label="Dönem">
            {sabitAralik && sayfaCeyregi ? (
              <Select
                aria-label="Kayıt dönemi"
                value={aralikKipi}
                onChange={(e) => setAralikKipi(e.target.value === 'sabit' ? 'sabit' : 'kayan')}
                options={[
                  { value: 'kayan', label: `${CEYREK_ADI[sayfaCeyregi]} — her açılışta o günün çeyreği` },
                  { value: 'sabit', label: `Sabit: ${fmtDate(sabitAralik.bas)}–${fmtDate(sabitAralik.bit)}` },
                ]}
              />
            ) : (
              <p className="muted">{sabitAralik ? `${fmtDate(sabitAralik.bas)}–${fmtDate(sabitAralik.bit)}` : yil ? `${yil} yılı` : 'tüm dönem'}</p>
            )}
          </Field>
          <p className="muted">Firma, alan süzgeci ve raporun parametreleri (ilk N, hizmet grupları, kırılım, pencere) aynen saklanır.</p>
        </div>
      )}
    </Dialog>
  )
}
