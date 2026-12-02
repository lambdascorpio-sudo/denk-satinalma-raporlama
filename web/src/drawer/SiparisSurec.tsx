/**
 * Sipariş çekmecesi · Süreç zaman çizelgesi (Tur 7 M6, tasarım m9-siparis-kalem-firma).
 * Hesap SUNUCUDA (`/api/orders/{id}/process` → `surec`, app/services/analytics/icgoru.siparis_sureci): adımlar, aralıklar,
 * firma medyanı, açık yaş, süreç etiketleri. Tarayıcıda gün/medyan hesabı YOK — yalnız okunur ve biçimlenir.
 * Eksik adım "veri yok" (0 gün değil); yer tutucu tarih gösterilir, hesaba girmez; kilitli adımlar tek bileşenden.
 */
import type { ReactNode } from 'react'
import { useApiGet } from '../api/query'
import { errorCode, errorText } from '../components/ErrorBox'
import {
  Card,
  EmptyState,
  ErrorState,
  LockedPanel,
  MiniTable,
  NoData,
  Skeleton,
  StageChain,
  StatusBadge,
  Timeline,
  TonDeger,
  fmtDate,
  fmtInt,
  fmtOne,
  isNum,
  type ChainStage,
  type TimelineGap,
  type TimelineState,
  type TimelineStep,
} from '../ui'

type AdimDurum = 'var' | 'kismi' | 'veri_yok' | 'yer_tutucu' | 'kilitli'
type OnayKaydiDurum = 'bos' | 'gercek' | 'kismi' | 'yalniz_yer_tutucu' | 'okunamadi'

export interface SurecKilit {
  katalog: string
  sutun: string | null
  ozet: string | null
  erp: { ad: string; alan: string }[]
}

export interface SurecAdim {
  key: string
  ad: string
  durum: AdimDurum
  tarih: string | null
  tarihSon: string | null
  kayit: number
  toplam: number
  yerTutucuTarih: string | null
  kilit: SurecKilit | null
  onayKaydi: { durum: OnayKaydiDurum; gercekAdim: number; yerTutucuAdim: number; yerTutucuTarih: string | null } | null
}

export interface SurecAralik {
  key: string
  ad: string
  durum: 'hesaplandi' | 'veri_yok' | 'acik'
  gun: number | null
  gunMin: number | null
  gunMax: number | null
  kayit: number
  toplam: number
  negatif: number
  acikKalem: number
  acikGun: number | null
  medyan: number | null
  medyanKayit: number
  ton: 'notr' | 'uyari'
}

export interface SurecEtiket {
  key: string
  ton: 'bilgi' | 'dikkat'
  kayit: number
  metin: string
}

export interface Surec {
  adimlar: SurecAdim[]
  araliklar: SurecAralik[]
  etiketler: SurecEtiket[]
  kalem: number
  kural: string | null
  referans: string | null
}

const o = (v: unknown): Record<string, unknown> | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null)
const a = (v: unknown): Record<string, unknown>[] => (Array.isArray(v) ? v.map(o).filter((x): x is Record<string, unknown> => x !== null) : [])
const s = (v: unknown): string | null => (typeof v === 'string' && v.trim() !== '' ? v : null)
const n = (v: unknown): number | null => (isNum(v) ? v : null)
const i0 = (v: unknown): number => (isNum(v) ? v : 0)
const oneOf = <T extends string>(v: unknown, ok: readonly T[], d: T): T => (ok.includes(v as T) ? (v as T) : d)

const ERP_ADLARI: Record<string, string> = { logo: 'Logo', mikro: 'Mikro', canias: 'Canias' }

function parseKilit(v: unknown): SurecKilit | null {
  const k = o(v)
  if (!k) return null
  const erp = o(k.erp)
  return {
    katalog: s(k.katalog) ?? '',
    sutun: s(k.sutun),
    ozet: s(k.ozet),
    erp: erp ? Object.entries(erp).flatMap(([ad, alan]) => (s(alan) ? [{ ad: ERP_ADLARI[ad] ?? ad, alan: alan as string }] : [])) : [],
  }
}

/** `/process` yanıtının `surec` alanı; yoksa/bozuksa null (çağıran "veri yok" der). */
export function parseSurec(raw: unknown): Surec | null {
  const r = o(o(raw)?.surec)
  if (!r) return null
  const adimlar = a(r.adimlar).map((x): SurecAdim => {
    const ok = o(x.onay_kaydi)
    return {
      key: s(x.key) ?? '',
      ad: s(x.ad) ?? '',
      durum: oneOf(x.durum, ['var', 'kismi', 'veri_yok', 'yer_tutucu', 'kilitli'] as const, 'veri_yok'),
      tarih: s(x.tarih),
      tarihSon: s(x.tarih_son),
      kayit: i0(x.kayit),
      toplam: i0(x.toplam),
      yerTutucuTarih: s(x.yer_tutucu_tarih),
      kilit: parseKilit(x.kilit),
      onayKaydi: ok
        ? {
            durum: oneOf(ok.durum, ['bos', 'gercek', 'kismi', 'yalniz_yer_tutucu', 'okunamadi'] as const, 'okunamadi'),
            gercekAdim: i0(ok.gercek_adim),
            yerTutucuAdim: i0(ok.yer_tutucu_adim),
            yerTutucuTarih: s(ok.yer_tutucu_tarih),
          }
        : null,
    }
  })
  const araliklar = a(r.araliklar).map(
    (x): SurecAralik => ({
      key: s(x.key) ?? '',
      ad: s(x.ad) ?? '',
      durum: oneOf(x.durum, ['hesaplandi', 'veri_yok', 'acik'] as const, 'veri_yok'),
      gun: n(x.gun),
      gunMin: n(x.gun_min),
      gunMax: n(x.gun_max),
      kayit: i0(x.kayit),
      toplam: i0(x.toplam),
      negatif: i0(x.negatif),
      acikKalem: i0(x.acik_kalem),
      acikGun: n(x.acik_gun),
      medyan: n(x.medyan),
      medyanKayit: i0(x.medyan_kayit),
      ton: x.ton === 'uyari' ? 'uyari' : 'notr',
    }),
  )
  const etiketler = a(r.etiketler).map(
    (x): SurecEtiket => ({ key: s(x.key) ?? '', ton: x.ton === 'dikkat' ? 'dikkat' : 'bilgi', kayit: i0(x.kayit), metin: s(x.metin) ?? '' }),
  )
  const b = o(r.basis)
  return { adimlar, araliklar, etiketler, kalem: i0(r.kalem), kural: s(b?.kural), referans: s(b?.reference_date) }
}

/** İşaretli gün: −7 (eksi işareti U+2212). */
function gunSayi(v: number): string {
  return v < 0 ? `−${fmtInt(-v)}` : (fmtInt(v) ?? '')
}

/** Aralığın bu siparişteki metni: tek değer · en az–en çok · açık yaş. null = veri yok. */
export function aralikMetni(r: SurecAralik): string | null {
  const acik = r.acikGun !== null ? `${fmtInt(r.acikGun)}+ · açık` : null
  if (r.durum === 'acik') return acik
  if (r.durum !== 'hesaplandi' || r.gunMin === null || r.gunMax === null) return null
  const deger = r.gun !== null ? gunSayi(r.gun) : `${gunSayi(r.gunMin)} – ${gunSayi(r.gunMax)}`
  return r.acikKalem > 0 && acik ? `${deger} · ${fmtInt(r.acikKalem)} kalem ${acik}` : deger
}

function gapOf(r: SurecAralik | undefined): TimelineGap | null {
  if (!r) return null
  const tone = r.ton === 'uyari' ? 'uyari' : 'notr'
  if (r.durum === 'acik' && r.acikGun !== null) return { text: `${fmtInt(r.acikGun)}+ gün`, tone }
  if (r.durum !== 'hesaplandi' || r.gunMin === null || r.gunMax === null) return null
  return { text: `${r.gun !== null ? gunSayi(r.gun) : `${gunSayi(r.gunMin)} – ${gunSayi(r.gunMax)}`} gün`, tone }
}

const DURUM_STATE: Record<AdimDurum, TimelineState> = { var: 'done', kismi: 'partial', veri_yok: 'none', yer_tutucu: 'placeholder', kilitli: 'locked' }

/** 12.03.2026 → 12.03.<wbr>2026: dar sütunda yıl alt satıra kırılır, komşu adıma taşmaz (Tur 38). */
function yilli(iso: string): ReactNode {
  const t = fmtDate(iso) ?? iso
  return (
    <>
      {t.slice(0, 6)}
      <wbr />
      {t.slice(6)}
    </>
  )
}

/**
 * Adım tarihi — Tur 38 (karar: "tarihler birbirine giriyor"): yıl tekrarı yok. Yıl çizelgedeki ilk tarihte ve yıl
 * değişince yazılır (05.03.2025 · 06.03 · 01.06 – 22.11 · 02.06 – 01.01.2026); `son.yil` adımlar boyunca taşınır.
 * Tam tarih (iki uç yıllı) `tam`da: ipucu + ekran okuyucu — bilgi kaybı yok. Yer tutucu tarih hep tam, sırayı bozmaz.
 */
function tarihMetni(d: SurecAdim, son: { yil: string | null }): { value: ReactNode; tam?: string } {
  if (d.durum === 'kilitli') return { value: 'kilitli' }
  if (d.durum === 'yer_tutucu') return d.yerTutucuTarih ? { value: yilli(d.yerTutucuTarih), tam: fmtDate(d.yerTutucuTarih) ?? undefined } : { value: <NoData /> }
  if (!d.tarih) return { value: <NoData /> }
  const kisa = (iso: string) => (fmtDate(iso) ?? iso).slice(0, 5)
  const y1 = d.tarih.slice(0, 4)
  if (!d.tarihSon) {
    const value = y1 === son.yil ? kisa(d.tarih) : yilli(d.tarih)
    son.yil = y1
    return { value, tam: fmtDate(d.tarih) ?? undefined }
  }
  // kalemler arası en erken – en geç; tek yıllı aralıkta yıl sonda bir kez (01.06 – 22.06.2026)
  const y2 = d.tarihSon.slice(0, 4)
  const bas = y1 === son.yil || y1 === y2 ? kisa(d.tarih) : yilli(d.tarih)
  const bit = y2 === y1 && y1 === son.yil ? kisa(d.tarihSon) : yilli(d.tarihSon)
  son.yil = y2
  return {
    value: (
      <>
        {bas} – {bit}
      </>
    ),
    tam: `${fmtDate(d.tarih)} – ${fmtDate(d.tarihSon)}`,
  }
}

function adimNotu(d: SurecAdim): ReactNode {
  const parca: string[] = []
  if (d.durum === 'yer_tutucu') parca.push('yer tutucu · hesaba girmez')
  if (d.toplam > 1 && d.durum !== 'kilitli') parca.push(`${fmtInt(d.kayit)} / ${fmtInt(d.toplam)} kalemde tarih`)
  const ok = d.onayKaydi
  if (ok?.durum === 'yalniz_yer_tutucu')
    parca.push(`onay kaydı ${ok.yerTutucuTarih ? fmtDate(ok.yerTutucuTarih) + ' ' : ''}yer tutucu · onay yok sayılır`)
  else if (ok?.durum === 'kismi') parca.push(`${fmtInt(ok.yerTutucuAdim)} yer tutucu adım sayılmadı`)
  else if (ok?.durum === 'bos') parca.push('onay kaydı boş')
  return parca.length ? parca.join(' · ') : undefined
}

/** Kilitli adım — TEK çağrı yeri (M12 kilit bileşeni gelince yalnız bu fonksiyon değişir). */
export function SurecKilidi({ adim }: { adim: SurecAdim }) {
  const k = adim.kilit
  return (
    <LockedPanel need={k?.sutun ?? adim.ad}>
      <span data-testid={`surec-kilit-${adim.key}`}>
        {adim.ad} adımı{k?.ozet ? ` · ${k.ozet}` : ''}
        {k && k.erp.length > 0 && ` · ${k.erp.map((e) => `${e.ad} ${e.alan}`).join(' · ')} (örnek, teyit edin)`}
      </span>
    </LockedPanel>
  )
}

/* ─── Onay akışı (Tur 31-D) ─────────────────────────────────────────────────────────────────────────────────────
 * `/api/orders/{id}/onay-akisi` (app/routers/orders.get_onay_akisi; çözümleme app/services/ekip/onay_zinciri TEK yerde).
 * Süre, en uzun kademe, bekleme ve istisna SUNUCUDA — burada yalnız okunur ve biçimlenir. Zincir dili Mesaj 21
 * (StageChain; telefonda dikey). Turuncu yalnız istisna (en uzun kademe / uzun bekleyen). Boş metin uydurma adım üretmez;
 * çözümlenemeyen parça sayılır ve ham metni gösterilir. */

export interface OnayKademe {
  kademe: number
  kisi: string | null
  zaman: string | null
  durum: 'onaylandi' | 'bekliyor'
  gun: number | null
  neden: string | null
  beklemeGun: number | null
  istisna: 'en_uzun' | 'uzun_bekleyen' | null
}

export interface OnayAkisi {
  durum: 'var' | 'bos' | 'ayristirilamadi'
  kademeler: OnayKademe[]
  ayristirilamadi: number
  hamMetin: string | null
  toplamGun: number | null
  bekleyen: number
  esikGun: number
  veriTarihi: string | null
  tanim: string
}

export function parseOnayAkisi(raw: unknown): OnayAkisi | null {
  const r = o(raw)
  if (!r) return null
  return {
    durum: oneOf(r.durum, ['var', 'bos', 'ayristirilamadi'] as const, 'bos'),
    kademeler: a(r.kademeler).map(
      (x): OnayKademe => ({
        kademe: i0(x.kademe),
        kisi: s(x.kisi),
        zaman: s(x.zaman),
        durum: x.durum === 'onaylandi' ? 'onaylandi' : 'bekliyor',
        gun: n(x.gun),
        neden: s(x.neden),
        beklemeGun: n(x.bekleme_gun),
        istisna: x.istisna === 'en_uzun' || x.istisna === 'uzun_bekleyen' ? x.istisna : null,
      }),
    ),
    ayristirilamadi: i0(r.ayristirilamadi),
    hamMetin: s(r.ham_metin),
    toplamGun: n(r.toplam_gun),
    bekleyen: i0(r.bekleyen),
    esikGun: i0(r.uzun_bekleme_esik_gun),
    veriTarihi: s(r.veri_tarihi),
    tanim: s(r.tanim) ?? '',
  }
}

const SURE_YOK: Record<string, string> = { negatif: 'negatif süre', onceki_onaysiz: 'önceki kademe onaysız', siparis_tarihi_yok: 'sipariş tarihi yok' }

/** 2026-01-11T12:00:00 → 11.01.2026 12:00 (yalnız biçim). */
function zamanMetni(z: string): string {
  return `${fmtDate(z.slice(0, 10)) ?? z.slice(0, 10)} ${z.slice(11, 16)}`.trim()
}

function kademeAsamasi(k: OnayKademe): ChainStage {
  const ist = k.istisna ? { tone: 'istisna' as const, toneText: k.istisna === 'en_uzun' ? 'en uzun' : 'uzun bekliyor' } : {}
  if (k.durum === 'bekliyor')
    return {
      key: String(k.kademe),
      label: `Kademe ${k.kademe}`,
      value: 'bekliyor',
      sub: [k.kisi, k.beklemeGun !== null ? `${fmtInt(k.beklemeGun)} gündür` : null].filter(Boolean).join(' · ') || undefined,
      ...ist,
    }
  return {
    key: String(k.kademe),
    label: `Kademe ${k.kademe}`,
    value: k.gun !== null ? fmtOne(k.gun) : <NoData>{SURE_YOK[k.neden ?? ''] ?? 'süre yok'}</NoData>,
    unit: k.gun !== null ? 'gün' : undefined,
    sub: [k.kisi, k.zaman ? zamanMetni(k.zaman) : null].filter(Boolean).join(' · ') || undefined,
    ...ist,
  }
}

export function OnayAkisiBolumu({ veri }: { veri: OnayAkisi }) {
  const info = (
    <>
      {veri.tanim}
      {` Uzun bekleme sınırı ${fmtInt(veri.esikGun)} gün`}
      {veri.veriTarihi ? ` · veri tarihi ${fmtDate(veri.veriTarihi)}.` : '.'}
    </>
  )
  const right =
    veri.toplamGun !== null ? (
      <span className="dui-num">toplam {fmtOne(veri.toplamGun)} gün</span>
    ) : veri.bekleyen > 0 ? (
      <span className="dui-qualifier">{fmtInt(veri.bekleyen)} kademe bekliyor</span>
    ) : undefined
  const bozuk = veri.ayristirilamadi > 0 && (
    <span data-testid="onay-cozumlenemedi">
      <StatusBadge kind="veri-yok">{fmtInt(veri.ayristirilamadi)} parça çözümlenemedi</StatusBadge>{' '}
      {veri.hamMetin && <span className="dui-qualifier">{veri.hamMetin}</span>}
    </span>
  )
  return (
    <div data-testid="onay-akisi">
      <Card title="Onay akışı" info={info} right={right} gap="tight">
        {veri.kademeler.length === 0 ? (
          <div className="dui-stack">
            <NoData>Bu sipariş için onay bilgisi yok</NoData>
            {bozuk}
          </div>
        ) : (
          <div className="dui-stack">
            <StageChain label="Onay kademeleri" stages={veri.kademeler.map(kademeAsamasi)} />
            {bozuk}
          </div>
        )}
      </Card>
    </div>
  )
}

/** Süreç sekmesindeki bölüm: kendi ucunu çeker; yükleniyor/hata durumları sekmenin geri kalanını bekletmez. */
export function SiparisOnayAkisi({ id }: { id: number }) {
  const q = useApiGet('/api/orders/{order_id}/onay-akisi', { path: { order_id: id } })
  if (q.isPending) return <Skeleton layout="satirlar" satir={3} label="Onay akışı yükleniyor" />
  if (q.isError) return <ErrorState title="Onay akışı alınamadı" message={errorText(q.error)} code={errorCode(q.error)} />
  const veri = parseOnayAkisi(q.data)
  if (!veri) return <EmptyState kind="veri-yok" title="Onay akışı okunamadı" />
  return <OnayAkisiBolumu veri={veri} />
}

export function SurecZamanCizelgesi({ surec, firma }: { surec: Surec; firma: string | null }) {
  const by = new Map(surec.araliklar.map((r) => [r.key, r]))
  const son = { yil: null as string | null }
  const steps: TimelineStep[] = surec.adimlar.map((d) => {
    const yt = d.key === 'onay' && d.onayKaydi?.durum === 'yalniz_yer_tutucu'
    const t = tarihMetni(d, son)
    return { key: d.key, label: d.ad, state: yt ? 'placeholder' : DURUM_STATE[d.durum], value: t.value, valueFull: t.tam, note: adimNotu(d) }
  })
  // boşluk etiketi yalnız iki gerçek komşu adım arasında: onay → teslim → fatura (talep → onay arasında kilitli adım var; tabloda)
  const gaps = surec.adimlar.slice(0, -1).map((d, i) => {
    const next = surec.adimlar[i + 1]?.key
    if (d.key === 'onay' && next === 'teslim') return gapOf(by.get('onay_teslim'))
    if (d.key === 'teslim' && next === 'fatura') return gapOf(by.get('teslim_fatura'))
    return null
  })
  const rows = surec.araliklar.map((r) => {
    const m = aralikMetni(r)
    return {
      key: r.key,
      cells: [
        r.ad,
        m === null ? (
          <NoData />
        ) : (
          <span data-ton={r.ton} data-testid={`aralik-${r.key}`}>
            <TonDeger ton={r.ton === 'uyari' ? 'uyari' : null} mono={false}>
              {m}
            </TonDeger>
          </span>
        ),
        r.medyan === null ? <NoData /> : <span title={`${fmtInt(r.medyanKayit)} kayıt`}>{fmtOne(r.medyan)}</span>,
      ],
    }
  })
  const kilitli = surec.adimlar.filter((d) => d.durum === 'kilitli')
  const eksik = surec.adimlar.filter((d) => d.durum === 'veri_yok' || d.durum === 'yer_tutucu').length
  return (
    <>
      <Card title="Süreç zaman çizelgesi" right={<span className="dui-qualifier">boşluklar gün · {firma ? `${firma} medyanı` : 'firma medyanı'}</span>} gap="tight">
        <Timeline steps={steps} gaps={gaps} label="Sipariş süreç adımları" />
        <MiniTable head={['Aralık', 'Bu sipariş', 'Firma medyanı']} turler={['metin', 'sayi', 'sayi']} rows={rows} label="Süreç aralıkları" />
        {surec.etiketler.length > 0 && (
          <div className="dui-stack" data-testid="surec-etiketleri">
            {surec.etiketler.map((e) => (
              <span key={e.key}>
                <StatusBadge kind={e.ton === 'dikkat' ? 'uyari' : 'notr'}>
                  {fmtInt(e.kayit)} {surec.kalem > 1 || e.key !== 'onay_talepten_once' ? 'kalem' : 'sipariş'}
                </StatusBadge>{' '}
                {e.metin}
              </span>
            ))}
          </div>
        )}
      </Card>
      {kilitli.map((d) => (
        <SurecKilidi key={d.key} adim={d} />
      ))}
      <p className="dui-sentence__rule">
        {eksik > 0 && <StatusBadge kind="veri-yok">{eksik} adımda veri yok</StatusBadge>} Eksik adım 0 gün sayılmaz; “veri yok” yazar ve medyana girmez. Yer tutucu tarih
        (01.01.2100) gösterilir, hesaba girmez. Firma medyanı: geçerli süreler (0–365 gün).
        {surec.referans && ` Açık adımın yaşı veri tarihine göre (${fmtDate(surec.referans)}).`}
      </p>
    </>
  )
}
