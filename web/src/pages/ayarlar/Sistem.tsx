/**
 * Ayarlar › Sistem · Yayın profili, Denetim kaydı (çerçeve başlığı AyarFrame'de; burada ikinci başlık yok).
 * - Yayın: GET/PUT /api/settings/yayin — denk.ini'ye yazılır, YENİDEN BAŞLATINCA geçerli (sunucu metni aynen gösterilir).
 * - Denetim: GET /api/settings/denetim (sayfalı, filtreli) + tablo filtresi `tf` SUNUCUDA (katalog `denetim`, Z4) —
 *   sayfa no tf'ye bağlıdır, tf değişince 1'e döner. Ayrıntı alanı düz metin basılır.
 * - Analiz eşikleri Tur 53 P1'de Hesap kurallarına taşındı (pages/ayarlar/kurallar/).
 */
import { useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { useApiGet } from '../../api/query'
import { MeContext } from '../../auth/MeContext'
import { ME_KEY } from '../../auth/session'
import { errorText } from '../../components/ErrorBox'
import {
  Button,
  Card,
  Checkbox,
  EmptyState,
  Field,
  FiltreliTablo,
  MiniTable,
  NoticeCard,
  Num,
  RuleList,
  Select,
  StatusBadge,
  TextInput,
  fmtInt,
  metniKopyala,
  parseTabloOzeti,
  type Column,
  type KatalogSutun,
  type SutunTuru,
} from '../../ui'
import { tfKatla } from '../../ui/tabloKurali'
import {
  DENETIM_SONUC_ADI,
  DENETIM_SONUC_SECENEKLERI,
  EYLEM_ETIKETLERI,
  denetimSonucu,
  eylemAdi,
  eylemDegerYukleyici,
  eylemSecenekleri,
  eskiSonucTf,
  type DenetimSonucu,
} from './denetimEylemleri'
import { degerYukleyici, katalogKolonu, satirSayaci, useTabloAdresi, useTabloKatalogu } from '../satinalma/tabloFiltreBag'
import { QueryBlock, ResultNote } from '../yonetim/durum'
import { SendError, arr, bool, fmtTs, num, obj, str, useSend, type Obj } from '../yonetim/istek'

// ── Yayın profili ───────────────────────────────────────────────────────────

interface Kontrol {
  kod: string
  madde: string
  tamam: boolean
  aciklama: string | null
}
const parseKontrol = (x: unknown): Kontrol[] =>
  arr(x).flatMap((r) => {
    const o = obj(r)
    const kod = str(o?.kod)
    return o && kod ? [{ kod, madde: str(o.madde) ?? kod, tamam: o.tamam === true, aciklama: str(o.aciklama) }] : []
  })
const strList = (x: unknown) => arr(x).flatMap((v) => (typeof v === 'string' ? [v] : []))

export function YayinBolumu() {
  const q = useApiGet('/api/settings/yayin')
  return (
    <div className="dui-stack">
      <span className="dui-card__sub">Programın ağda nasıl açıldığı · değişiklik yeniden başlatınca geçerli.</span>
      <QueryBlock query={q} what="Yayın profili">
        {(data) => {
          const d = obj(data)
          return !d ? <NoticeCard kind="hata" title="Sunucu yayın profilini tanınmayan biçimde gönderdi" /> : <YayinIcerik d={d} />
        }}
      </QueryBlock>
    </div>
  )
}

/** Tur 94-C: şirket adı (baskı başlığında "Denk · <ad>"); tek satır: ad solda, kutu + Kaydet sağda. */
function SirketAdiSatiri() {
  const me = useContext(MeContext)
  const qc = useQueryClient()
  const send = useSend()
  const kayitli = me?.sirketAdi ?? ''
  const [taslak, setTaslak] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [hata, setHata] = useState<string | null>(null)
  const deger = taslak ?? kayitli
  const degisti = deger.trim() !== kayitli

  async function kaydet() {
    setBusy(true)
    setHata(null)
    try {
      await send('PUT', '/api/settings/{key}', { path: { key: 'sirket_adi' }, body: { value: deger.trim() } })
      await qc.invalidateQueries({ queryKey: ME_KEY })
      setTaslak(null)
    } catch (e) {
      setHata(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  if (!me) return null // oturum bağlamı dışında (yalnız bölüm testleri) satır çıkmaz
  return (
    <>
      <dt>Şirket adı</dt>
      <dd>
        <form
          className="dui-toolbar dui-ayar-sirket-adi"
          onSubmit={(e) => {
            e.preventDefault()
            if (degisti) void kaydet()
          }}
        >
          <TextInput aria-label="Şirket adı" value={deger} maxLength={120} onChange={(e) => setTaslak(e.target.value)} />
          <Button type="submit" disabled={busy || !degisti}>
            Kaydet
          </Button>
        </form>
        {hata && <ResultNote ok={false}>{hata}</ResultNote>}
      </dd>
    </>
  )
}

function YayinIcerik({ d }: { d: Obj }) {
  const send = useSend()
  const profiller = strList(d.profiller)
  const agAdresleri = strList(d.ag_adresleri)
  const [profil, setProfil] = useState(() => str(d.kayitli_profil) ?? '')
  const [alanlar, setAlanlar] = useState(() => strList(d.izinli_alanlar).join(', '))
  const [vekil, setVekil] = useState(() => strList(d.guvenilen_vekil).join(', '))
  const [cerez, setCerez] = useState(() => bool(d.guvenli_cerez) === true)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ ok: boolean; text: string; kontrol?: Kontrol[] } | null>(null)
  const [kopyaOlmadi, setKopyaOlmadi] = useState(false)

  async function kaydet() {
    setBusy(true)
    setNote(null)
    try {
      const out = obj(await send('PUT', '/api/settings/yayin', { body: { profil, izinli_alanlar: alanlar, guvenilen_vekil: vekil, guvenli_cerez: cerez } }, ['/api/settings/yayin']))
      setNote({ ok: true, text: [str(out?.mesaj) ?? 'Kaydedildi', str(out?.uyari)].filter(Boolean).join(' ') })
    } catch (e) {
      const k = e instanceof SendError ? parseKontrol(obj(e.detail)?.kontrol) : []
      setNote({ ok: false, text: errorText(e), kontrol: k.length ? k : undefined })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="dui-grid-2">
      <Card title="Şu an" gap="tight">
        <dl className="dui-kv">
          <SirketAdiSatiri />
          <dt>Çalışan profil</dt>
          <dd>
            <strong>{str(d.calisan_profil) ?? '—'}</strong> <span className="dui-card__sub">({str(d.calisan_kaynak) ?? '—'})</span>
          </dd>
          <dt>Kayıtlı profil</dt>
          <dd>{str(d.kayitli_profil) ?? '—'}</dd>
          <dt>Oturum süresi</dt>
          <dd className="dui-num">{num(d.oturum_saat) !== null ? `${fmtInt(num(d.oturum_saat))} saat` : '—'}</dd>
          <dt>Güvenli çerez</dt>
          <dd>{bool(d.guvenli_cerez) ? 'açık' : 'kapalı'}</dd>
          {agAdresleri.length > 0 && (
            <>
              <dt>Diğer bilgisayarlardan</dt>
              <dd>
                <span className="dui-num">{agAdresleri.join(' · ')}</span>{' '}
                <Button variant="ghost" icon="layers" onClick={() => void metniKopyala(agAdresleri.join('\n')).then((ok) => setKopyaOlmadi(!ok))}>
                  Kopyala
                </Button>
              </dd>
            </>
          )}
        </dl>
        {kopyaOlmadi && <ResultNote ok={false}>Kopyalanamadı; adresleri seçip elle kopyalayın.</ResultNote>}
        {d.ortam_degiskeni_baskin === true && (
          <NoticeCard kind="kismi" title="Ortam değişkeni baskın">
            Profil ortam değişkeniyle belirleniyor; buradaki seçim o değişken kaldırılmadan geçerli olmaz.
          </NoticeCard>
        )}
        <strong>İnternet profili şartları</strong>
        <RuleList label="İnternet profili şartları" rules={parseKontrol(d.internet_kontrol).map((k) => ({ label: k.madde, ok: k.tamam }))} />
      </Card>
      <Card title="Değiştir" gap="tight">
        <form
          className="dui-form"
          onSubmit={(e) => {
            e.preventDefault()
            void kaydet()
          }}
        >
          <Field label="Profil">
            <Select value={profil} onChange={(e) => setProfil(e.target.value)} options={profiller.map((p) => ({ value: p, label: p }))} />
          </Field>
          <Field label="İzinli alan adları" hint="virgülle ayırın · ör. denk.sirket.com, *.sirket.com">
            <TextInput value={alanlar} onChange={(e) => setAlanlar(e.target.value)} />
          </Field>
          <Field label="Güvenilen ters vekil" hint="IP ya da CIDR, virgülle">
            <TextInput value={vekil} onChange={(e) => setVekil(e.target.value)} />
          </Field>
          <Checkbox label="Güvenli çerez (yalnız HTTPS)" checked={cerez} onChange={(e) => setCerez(e.target.checked)} />
          {note && <ResultNote ok={note.ok}>{note.text}</ResultNote>}
          {note?.kontrol && <RuleList label="Eksik şartlar" rules={note.kontrol.map((k) => ({ label: k.madde, ok: k.tamam }))} />}
          <span>
            <Button type="submit" variant="primary" disabled={busy || !profil}>
              {busy ? 'Kaydediliyor…' : 'Kaydet (yeniden başlatınca geçerli)'}
            </Button>
          </span>
        </form>
      </Card>
    </div>
  )
}

// ── Denetim kaydı ───────────────────────────────────────────────────────────

const BOYUT = 50

export function detayMetni(x: unknown): string {
  if (x === null || x === undefined) return ''
  if (typeof x === 'string') return x
  try {
    const s = JSON.stringify(x)
    return s === '{}' ? '' : s
  } catch {
    return ''
  }
}

const EYLEM_SECENEKLERI = [{ value: '', label: 'tümü' }, ...eylemSecenekleri()]

type DenetimSatiri = { key: string; ts: unknown; ham: Obj }
const BOS_KAPSAM = {}
// Katalog ucu yoksa / bozuksa (useTabloKatalogu null) tablo filtre katmanı çizilmeden bu sütunlarla çalışır
const yedekSutun = (anahtar: string, ad: string, tur: SutunTuru): KatalogSutun => ({
  anahtar, ad, grup: 'olay', tur, varsayilanGorunur: true, filtrelenir: false, siralanir: false, veriYok: false,
})
const YEDEK_SUTUNLAR: KatalogSutun[] = [
  yedekSutun('zaman', 'Zaman', 'tarih'), yedekSutun('username', 'Kullanıcı', 'metin'), yedekSutun('action', 'Eylem', 'durum'),
  yedekSutun('target', 'Hedef', 'metin'), yedekSutun('ip', 'IP', 'metin'), yedekSutun('ok', 'Sonuç', 'durum'),
  yedekSutun('detail', 'Ayrıntı', 'metin'),
]

/** Ayrıntı hücresi: en çok 2 satır (CSS line-clamp), tam metin ipucunda; düz metin (HTML olarak yorumlanmaz) */
function DetayHucresi({ metin }: { metin: string }) {
  return (
    <span className="dui-mono-box dui-ayar-denetim__ayrinti" title={metin || undefined}>
      {metin}
    </span>
  )
}

function denetimKolonu(s: KatalogSutun): Column<DenetimSatiri> {
  const c = katalogKolonu<DenetimSatiri>(s)
  if (s.anahtar === 'zaman') return { ...c, cell: (r) => <Num>{fmtTs(r.ts, 'utc') ?? '—'}</Num> }
  if (s.anahtar === 'ok')
    return {
      ...c,
      // Tur 62-A4 Ş1: sonucu henüz yazılmamış kayıt (sürüyor / yarım kaldı) "başarısız" görünmez
      text: (r) => DENETIM_SONUC_ADI[denetimSonucu(r.ham)],
      cell: (r) => {
        const d = denetimSonucu(r.ham)
        const tur = d === 'basarisiz' ? 'hata' : d === 'tamamlanmadi' ? 'uyari' : 'normal'
        return (
          <span title={d === 'tamamlanmadi' ? 'Sonuç henüz yazılmadı: işlem sürüyor ya da yarım kaldı' : undefined}>
            <StatusBadge kind={tur}>{DENETIM_SONUC_ADI[d]}</StatusBadge>
          </span>
        )
      },
    }
  // Tur 62-A EK: eylem kodu ortak sözlükten okunur ada çevrilir (ham kod ipucunda; süzgeç ham kodla çalışır)
  if (s.anahtar === 'action')
    return { ...c, text: (r) => eylemAdi(str(r.ham.action)), cell: (r) => <span title={str(r.ham.action) ?? undefined}>{eylemAdi(str(r.ham.action))}</span> }
  if (s.anahtar === 'detail') return { ...c, text: (r) => detayMetni(r.ham.detail), cell: (r) => <DetayHucresi metin={detayMetni(r.ham.detail)} /> }
  return c
}

export function DenetimBolumu() {
  const katalog = useTabloKatalogu('denetim', BOS_KAPSAM)
  const adres = useTabloAdresi(katalog)
  // Tur 62-A8: eski adres (yer imi / paylaşılan bağlantı: `tf=ok:in:0`) yüklemede yeni sonuç koduna çevrilir; adres
  // YERİNDE değişir (replace — geçmişe yeni kayıt yok), çip okunur adı gösterir. Eşleme sunucuyla aynı (DENETIM_SONUC_ESKI).
  const [adresHam, setAdresHam] = useSearchParams()
  const hamTf = JSON.stringify(adresHam.getAll('tf'))
  useEffect(() => {
    const eski = JSON.parse(hamTf) as string[]
    const yeni = eski.map(eskiSonucTf)
    if (yeni.every((x, i) => x === eski[i])) return
    setAdresHam(
      (prev) => {
        const n = new URLSearchParams(prev)
        n.delete('tf')
        for (const x of yeni) n.append('tf', x)
        return n
      },
      { replace: true },
    )
  }, [hamTf, setAdresHam])
  const tfAnahtari = JSON.stringify(adres.tf)
  // sayfa no tablo filtresine bağlı: tf değişince 1'e döner (eski tf'nin sayfası yeni kümede anlamsız)
  const [sayfaDurumu, setSayfaDurumu] = useState({ tf: tfAnahtari, n: 1 })
  const sayfa = sayfaDurumu.tf === tfAnahtari ? sayfaDurumu.n : 1
  const setSayfa = (n: number) => setSayfaDurumu({ tf: tfAnahtari, n })
  const [kullanici, setKullanici] = useState('')
  const [eylem, setEylem] = useState('')
  // Tur 62-A5: "Sonuç" süzgeci sunucunun tek tanımıyla (`sonuc`): başarısız yalnız başarısız, tamamlanmadı ayrı
  const [sonuc, setSonuc] = useState<'' | DenetimSonucu>('')
  const [f, setF] = useState({ kullanici: '', eylem: '', sonuc: '' as '' | DenetimSonucu })
  const sorgu = {
    kullanici: f.kullanici || undefined,
    eylem: f.eylem || undefined,
    sonuc: f.sonuc || undefined,
    tf: adres.tf.length ? adres.tf : undefined,
  }
  // Tur 62-A5: Eylem ve Sonuç sütunlarının süzgeç değerleri/çipleri okunur adla (ortak bileşenin genel `etiketler`
  // girdisi). Sonuç sütunu sunucuda tek sonuç ifadesidir (basarili | basarisiz | tamamlanmadi) — gösterilenle süzülen aynı.
  const suzgecKatalogu = useMemo(
    () =>
      katalog && {
        ...katalog,
        sutunlar: katalog.sutunlar.map((s) =>
          s.anahtar === 'action' ? { ...s, etiketler: EYLEM_ETIKETLERI } : s.anahtar === 'ok' ? { ...s, etiketler: DENETIM_SONUC_ADI } : s,
        ),
      },
    [katalog],
  )
  // adreste tf varsa katalog gelmeden istek atılmaz (filtresiz küme bir an tablo filtreli gibi görünmesin)
  const q = useApiGet('/api/settings/denetim', { query: { ...sorgu, sayfa, boyut: BOYUT } }, { enabled: katalog !== null || adres.tf.length === 0 })
  const d = obj(q.data)
  const rows = arr(d?.kayitlar).flatMap((r): DenetimSatiri[] => {
    const o = obj(r)
    return o ? [{ key: String(o.id ?? ''), ts: o.ts, ham: o }] : []
  })
  const toplam = num(d?.toplam)
  const son = toplam !== null ? Math.max(1, Math.ceil(toplam / BOYUT)) : 1
  const kolonlar = useMemo(() => {
    if (!katalog) return YEDEK_SUTUNLAR.map(denetimKolonu)
    const byKey = new Map(katalog.sutunlar.map((s) => [s.anahtar, s]))
    return adres.sutunlar.flatMap((a) => {
      const s = byKey.get(a)
      return s ? [denetimKolonu(s)] : []
    })
  }, [katalog, adres.sutunlar])
  const tablo = (h?: { basEki: (key: string) => ReactNode; basSinifi: (key: string) => string | undefined }) => (
    <QueryBlock query={q} what="Denetim kaydı">
      {() =>
        rows.length === 0 ? (
          <EmptyState kind="suzgecle-bos" title={adres.filtreler.length ? 'Bu filtrelerle kayıt yok' : 'Bu süzgeçle kayıt yok'} />
        ) : (
        <>
          {/* Tur 60-F: ortak MiniTable; başlık hunisi + sütun seçici FiltreliTablo'dan, süzme ve sayfalama SUNUCUDA */}
          <MiniTable
            tabloAdi="Denetim kaydı"
            label="Denetim kaydı"
            head={kolonlar.map((c) => c.header)}
            turler={kolonlar.map((c) => c.tur)}
            basEki={(i) => h?.basEki(kolonlar[i]?.key ?? '')}
            basSinifi={(i) => h?.basSinifi(kolonlar[i]?.key ?? '')}
            rows={rows.map((r) => ({ key: r.key, cells: kolonlar.map((c) => c.cell(r)) }))}
          />
          <div className="dui-toolbar">
            <Button icon="chevron-left" disabled={sayfa <= 1} onClick={() => setSayfa(sayfa - 1)}>
              Önceki
            </Button>
            <Num>
              {fmtInt(sayfa)} / {fmtInt(son)}
            </Num>
            <Button disabled={sayfa >= son} onClick={() => setSayfa(sayfa + 1)}>
              Sonraki
            </Button>
          </div>
        </>
        )
      }
    </QueryBlock>
  )

  return (
    <div className="dui-stack">
      {toplam !== null && <span className="dui-card__sub">{fmtInt(toplam)} kayıt · en yeni önce</span>}
      <form
        className="dui-form-row"
        onSubmit={(e) => {
          e.preventDefault()
          setSayfa(1)
          setF({ kullanici: kullanici.trim(), eylem: eylem.trim(), sonuc })
        }}
      >
        <Field label="Kullanıcı">
          <TextInput value={kullanici} onChange={(e) => setKullanici(e.target.value)} placeholder="tam kullanıcı adı" />
        </Field>
        <Field label="Eylem">
          {/* Tur 62-A4 Ş5: tablo okunur adı gösterir → süzgeç de okunur adla seçilir (değer ham kod) */}
          <Select value={eylem} onChange={(e) => setEylem(e.target.value)} options={EYLEM_SECENEKLERI} />
        </Field>
        <Field label="Sonuç">
          <Select
            value={sonuc}
            onChange={(e) => setSonuc(e.target.value as '' | DenetimSonucu)}
            options={DENETIM_SONUC_SECENEKLERI}
          />
        </Field>
        <Button type="submit">Süz</Button>
      </form>
      {!suzgecKatalogu ? (
        tablo()
      ) : (
        <FiltreliTablo
          katalog={suzgecKatalogu}
          filtreler={adres.filtreler}
          onFiltreler={adres.setFiltreler}
          sutunlar={adres.sutunlar}
          onSutunlar={adres.setSutunlar}
          degerYukle={eylemDegerYukleyici(degerYukleyici('denetim', BOS_KAPSAM, { kullanici: sorgu.kullanici, eylem: sorgu.eylem, sonuc: sorgu.sonuc }), tfKatla)}
          ozet={parseTabloOzeti(d?.tablo_ozet)}
          ozetBekliyor={q.isFetching}
          birakilincaSay={satirSayaci('/api/settings/denetim', { ...sorgu, tf: undefined })}
        >
          {(h) => tablo(h)}
        </FiltreliTablo>
      )}
    </div>
  )
}
