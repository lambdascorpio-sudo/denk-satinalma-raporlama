/**
 * Tur 80-A — Ayarlar › Tanımlar › Grup VKN. Yönetici grup şirketlerinin vergi numarasını girer; tedarikçi VKN'si listedeyse
 * sunucu `is_group_co` işaretler. Harcama toplamları değişmez. Doğrulama sunucuda (10-11 hane, tekrar reddi), mesaj uçtan gelir.
 * Liste sessiz kesilmez: `toplam` bitene dek tüm sayfalar okunur; sayfalama istemcide, iç kayan kutu yok.
 */
import { useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { apiGet } from '../../api/client'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import {
  Button,
  EmptyState,
  Input,
  MQ_PHONE,
  MQ_TABLET_DOWN,
  MetricStrip,
  MiniTable,
  NoData,
  StatusBadge,
  TabloSayfaGezgini,
  fmtDate,
  fmtInt,
  useMedia,
  useTabloSayfasi,
} from '../../ui'
import { ResultNote, SecHead } from '../yonetim/durum'
import { arr, num, obj, str, useSend } from '../yonetim/istek'
import { tesisSayfaBoyu, useEkranYuksekligi } from './Tesisler'

const YOL = '/api/settings/grup-vkn'
const SAYFA_BOYUTU = 500

export interface GrupVknSatiri {
  vkn: string
  /** null = uç söylemedi; 0 yazılmaz */
  eslesen: number | null
  eklenme: string | null
}

export interface GrupVknOzeti {
  tedarikci: number | null
  vknLi: number | null
  isaretli: number | null
}

interface GrupVknListesi {
  toplam: number | null
  ozet: GrupVknOzeti | null
  satirlar: GrupVknSatiri[]
}

function parseSatir(x: unknown): GrupVknSatiri[] {
  const o = obj(x)
  const vkn = str(o?.vkn)
  if (!o || vkn === null) return []
  return [{ vkn, eslesen: num(o.eslesen_tedarikci), eklenme: str(o.created_at) }]
}

async function tumListe(signal?: AbortSignal): Promise<GrupVknListesi> {
  const satirlar: GrupVknSatiri[] = []
  let okunan = 0
  let toplam: number | null = null
  let ozet: GrupVknOzeti | null = null
  for (let sayfa = 1; ; sayfa += 1) {
    const yanit = obj(await apiGet(YOL, { query: { sayfa, boyut: SAYFA_BOYUTU } }, signal))
    const ham = arr(yanit?.vknler)
    if (sayfa === 1) {
      toplam = num(yanit?.toplam)
      const oz = obj(yanit?.ozet)
      ozet = oz && { tedarikci: num(oz.tedarikci), vknLi: num(oz.vkn_li_tedarikci), isaretli: num(oz.isaretli_tedarikci) }
    }
    okunan += ham.length
    satirlar.push(...ham.flatMap(parseSatir))
    if (ham.length === 0 || toplam === null || okunan >= toplam) break
  }
  return { toplam, ozet, satirlar }
}

/** Tur 82: `settings.aday_cari_onekleri` — satır yoksa sunucu varsayılanı "A" (importer.ADAY_ONEK_VARSAYILAN); boş = kapalı. */
const ADAY_ONEK_AYARI = 'aday_cari_onekleri'
const ADAY_ONEK_VARSAYILAN = 'A'

/**
 * Tur 82 — aday cari kod önekleri (Canias: "A" aday, "C" gerçek cari). Bu öneklerle başlayan cari kod hiçbir yüklemede
 * tedarikçi kimliği sayılmaz. Yalnız yönetici: okuma ve yazma `require_admin` (GET /api/settings/ · PUT /api/settings/{key}).
 */
export function AdayOnekAlani() {
  const send = useSend()
  const ayarlar = useApiGet('/api/settings/')
  const [taslak, setTaslak] = useState<string | null>(null)
  const [mesgul, setMesgul] = useState(false)
  const [sonuc, setSonuc] = useState<{ ok: boolean; metin: string } | null>(null)
  const kayitli = str(obj(ayarlar.data)?.[ADAY_ONEK_AYARI] ?? null) ?? ADAY_ONEK_VARSAYILAN
  const deger = taslak ?? kayitli

  async function kaydet(e: FormEvent) {
    e.preventDefault()
    setMesgul(true)
    setSonuc(null)
    try {
      await send('PUT', '/api/settings/{key}', { path: { key: ADAY_ONEK_AYARI }, body: { value: deger.trim() } }, ['/api/settings/'])
      setTaslak(null)
      setSonuc({ ok: true, metin: 'Aday cari kod önekleri kaydedildi; bir sonraki yüklemede geçerli' })
    } catch (err) {
      setSonuc({ ok: false, metin: errorText(err) })
    } finally {
      setMesgul(false)
    }
  }

  if (ayarlar.isLoading) return <StatusBadge kind="yukleniyor">Aday cari kod önekleri yükleniyor</StatusBadge>
  if (ayarlar.isError) return <ResultNote ok={false}>{errorText(ayarlar.error)}</ResultNote>
  return (
    <div className="dui-stack" data-testid="ayar-aday-onek">
      <SecHead title="Aday cari kod önekleri" sub="Bu öneklerle başlayan cari kodlar tedarikçi eşlemesinde kullanılmaz (ör. A)" />
      <form className="dui-toolbar" onSubmit={(e) => void kaydet(e)}>
        <Input
          icon="tag"
          label="Aday cari kod önekleri"
          value={deger}
          onChange={(e) => setTaslak(e.target.value)}
          placeholder="boş = kural kapalı"
          autoComplete="off"
          data-testid="aday-onek-giris"
        />
        <Button type="submit" icon="check" disabled={mesgul || taslak === null || taslak.trim() === kayitli.trim()}>
          Kaydet
        </Button>
      </form>
      {sonuc && <ResultNote ok={sonuc.ok}>{sonuc.metin}</ResultNote>}
    </div>
  )
}

export function GrupVknBolumu() {
  const send = useSend()
  const q = useQuery({ queryKey: ['api', YOL, 'tum-sayfalar'], queryFn: ({ signal }) => tumListe(signal) })
  const [giris, setGiris] = useState('')
  const [mesgul, setMesgul] = useState(false)
  const [hata, setHata] = useState<string | null>(null)

  const telefon = useMedia(MQ_PHONE)
  const dar = useMedia(MQ_TABLET_DOWN)
  const yukseklik = useEkranYuksekligi()
  const liste = q.data?.satirlar ?? []
  const sayfa = useTabloSayfasi(liste, tesisSayfaBoyu(yukseklik, telefon, dar, false), String(liste.length))

  async function ekle(e: FormEvent) {
    e.preventDefault()
    setMesgul(true)
    setHata(null)
    try {
      await send('POST', YOL, { body: { vkn: giris.trim() } }, [YOL])
      setGiris('')
    } catch (err) {
      setHata(errorText(err))
    } finally {
      setMesgul(false)
    }
  }

  async function sil(vkn: string) {
    setMesgul(true)
    setHata(null)
    try {
      await send('DELETE', `${YOL}/{vkn}`, { path: { vkn } }, [YOL])
    } catch (err) {
      setHata(errorText(err))
    } finally {
      setMesgul(false)
    }
  }

  if (q.isLoading) return <StatusBadge kind="yukleniyor">Grup VKN listesi yükleniyor</StatusBadge>
  if (q.isError) return <ResultNote ok={false}>{errorText(q.error)}</ResultNote>

  const oz = q.data?.ozet ?? null
  return (
    <div className="dui-stack" data-testid="ayar-grup-vkn">
      <MetricStrip
        label="Grup VKN özeti"
        width={telefon ? 900 : undefined}
        items={[
          { key: 'liste', label: 'Listedeki VKN', value: q.data?.toplam == null ? null : fmtInt(q.data.toplam) },
          { key: 'isaretli', label: 'İşaretli tedarikçi', value: oz?.isaretli == null ? null : fmtInt(oz.isaretli) },
          {
            key: 'vkn',
            label: 'VKN dolu tedarikçi',
            value: oz?.vknLi == null ? null : fmtInt(oz.vknLi),
            sub: oz?.tedarikci == null ? undefined : `${fmtInt(oz.tedarikci)} tedarikçiden`,
          },
        ]}
      />
      <div className="dui-card__sub">Harcama toplamları değişmez; grup içi alım yalnız işaretlenir.</div>
      <form className="dui-toolbar" onSubmit={(e) => void ekle(e)}>
        <Input
          icon="building"
          label="Grup şirketi VKN"
          value={giris}
          onChange={(e) => setGiris(e.target.value)}
          placeholder="10-11 haneli VKN"
          inputMode="numeric"
          autoComplete="off"
          data-testid="grup-vkn-giris"
        />
        <Button type="submit" icon="plus" disabled={mesgul || giris.trim() === ''}>
          Ekle
        </Button>
      </form>
      {hata && <ResultNote ok={false}>{hata}</ResultNote>}
      {liste.length === 0 ? (
        <EmptyState kind="veri-yok" title="Henüz grup VKN girilmedi, grup içi alım ölçülemiyor" testId="grup-vkn-bos" />
      ) : (
        <>
          <MiniTable
            tabloAdi="Grup VKN listesi"
            head={telefon ? ['VKN', 'Tedarikçi', 'Eylem'] : ['VKN', 'Eşleşen tedarikçi', 'Eklenme', 'Eylem']}
            turler={telefon ? ['kod', 'sayi', 'durum'] : ['kod', 'sayi', 'tarih', 'durum']}
            rows={sayfa.gorunen.map((s) => ({
              key: s.vkn,
              cells: [
                <span className="dui-num" key="v">
                  {s.vkn}
                </span>,
                s.eslesen === null ? <NoData key="n" /> : fmtInt(s.eslesen),
                ...(telefon ? [] : [fmtDate(s.eklenme) ?? <NoData key="t" />]),
                <Button
                  key="s"
                  variant="ghost"
                  icon="x"
                  aria-label={`${s.vkn} listeden çıkar`}
                  disabled={mesgul}
                  onClick={() => void sil(s.vkn)}
                >
                  Çıkar
                </Button>,
              ],
            }))}
          />
          <TabloSayfaGezgini s={sayfa} ad="Grup VKN listesi" />
        </>
      )}
      <AdayOnekAlani />
    </div>
  )
}
