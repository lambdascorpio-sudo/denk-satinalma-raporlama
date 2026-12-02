/**
 * Tur 63-I (Mesaj 41 H, m41-haric-tutma-1366-ekle) — Ayarlar › Hariç tutma › "Ekle": rapordaki çıkarma dialoğunun
 * ürün/kalem seçicili hâli. Kapsam SABİT "Kalıcı kural" (rapora özel çıkarma raporun satır menüsünden). Alanlar:
 * Ne (arama + SearchSelect: ürün ya da kalem) · Neden (ChoiceGrid) · Açıklama (10–160, sayaç; nedenden kopyalanmaz).
 * Uç: POST /api/ayarlar/haric-tutma (yalnız yönetici; mükerrer 409 → Türkçe neden dialogda kalır, hiçbiri yazılmaz).
 * Neden/Açıklama parçası ve sabitleri rapor tarafıyla ORTAK (EK-H2: `raporlar/HaricAlanlari.tsx` · `raporlar/haric.ts`).
 * Firma (EK-H2): ürün kuralında, yönetici birden çok firma görüyorsa seçilir — boş = tüm firmalar (açıkça yazılı);
 * kalem kuralı kalemin kendi firmasında geçerlidir (sunucu `_kurallari_yaz`).
 * Tur 65-B: "Etki" bölmesi kural KAYDEDİLMEDEN önce → sonra yazar — ortak `HaricAlanlari › KuralEtkiSeridi` (yazmaz):
 * fiyat / tasarruf hesabına giren kalem, sipariş, tutar; fark = etkilenen satır + tutar farkı. Sayı yoksa "veri yok".
 */
import { useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { apiGet } from '../../../api/client'
import { errorText } from '../../../components/ErrorBox'
import { Button, Dialog, DialogPoint, Field, NoticeCard, SearchSelect, Select, TextInput, fmtAmount, type SearchOption } from '../../../ui'
import { useApiGetWithBasis } from '../../../api/query'
import { parseCompanies } from '../../../shell/FilterBar'
import { KAYIT_DEGISMEZ, aciklamaHatasi } from '../../raporlar/haric'
import { KuralEtkiSeridi, NedenAciklama } from '../../raporlar/HaricAlanlari'
import { useInvalidateData, useSend } from '../../yonetim/istek'
import { arr, num, obj, str } from '../../satinalma/kapsam'
import { HARIC_LISTE, NEDENLER, type KuralDuzeyi } from './haricVeri'

interface Aday {
  value: string
  duzey: KuralDuzeyi
  id: number
  ad: string
  alt: string
}

const ARAMA_ADET = 8
const BEKLEME_MS = 250

/** /api/ara (tür ürün) → aday. Alt satır sunucunun ("Kod X · grup · N kalem"). */
export function urunAdaylari(raw: unknown): Aday[] {
  const g = arr(obj(raw)?.gruplar).find((x) => x.tur === 'urun')
  return arr(g?.sonuclar)
    .map((s): Aday | null => {
      const id = num(s.kimlik)
      const ad = str(s.baslik)
      return id === null || !ad ? null : { value: `urun:${id}`, duzey: 'urun', id, ad, alt: `ürün${str(s.alt) ? ` · ${str(s.alt)}` : ''}` }
    })
    .filter((x): x is Aday => x !== null)
}

/** /api/orders/items → aday ("SP-… · ürün adı", alt: tedarikçi · tutar). */
export function kalemAdaylari(raw: unknown): Aday[] {
  return arr(obj(raw)?.data)
    .map((r): Aday | null => {
      const id = num(r.item_id)
      if (id === null) return null
      const ad = [str(r.order_no), str(r.product_name)].filter(Boolean).join(' · ') || `Kalem #${id}`
      const tl = fmtAmount(num(r.amount_try), 'TL')
      return { value: `kalem:${id}`, duzey: 'kalem', id, ad, alt: ['kalem', str(r.supplier_name), tl].filter(Boolean).join(' · ') }
    })
    .filter((x): x is Aday => x !== null)
}

export function KuralEkle({ open, onClose, onEklendi }: { open: boolean; onClose: () => void; onEklendi: (mesaj: string) => void }) {
  const send = useSend()
  const yenile = useInvalidateData()
  const [ara, setAra] = useState('')
  const [q, setQ] = useState('')
  const [secim, setSecim] = useState<Aday | null>(null)
  const [neden, setNeden] = useState('')
  const [firma, setFirma] = useState('')
  const [aciklama, setAciklama] = useState('')
  const [hata, setHata] = useState<string | null>(null)
  const [mesgul, setMesgul] = useState(false)

  useEffect(() => {
    const t = window.setTimeout(() => setQ(ara.trim()), BEKLEME_MS)
    return () => window.clearTimeout(t)
  }, [ara])

  const urunQ = useQuery({
    queryKey: ['haric-ekle', 'urun', q],
    queryFn: ({ signal }) => apiGet('/api/ara', { query: { q, tur: 'urun', limit: ARAMA_ADET } as never }, signal),
    enabled: open && q.length >= 2,
  })
  const kalemQ = useQuery({
    queryKey: ['haric-ekle', 'kalem', q],
    queryFn: ({ signal }) => apiGet('/api/orders/items', { query: { search: q, limit: ARAMA_ADET } as never }, signal),
    enabled: open && q.length >= 2,
  })
  const adaylar = useMemo(() => {
    const l = [...urunAdaylari(urunQ.data), ...kalemAdaylari(kalemQ.data)]
    // seçili kayıt yeni aramada çıkmasa da seçili kalır (etiketi kaybolmaz)
    return secim && !l.some((a) => a.value === secim.value) ? [secim, ...l] : l
  }, [urunQ.data, kalemQ.data, secim])
  const secenekler: SearchOption[] = adaylar.map((a) => ({ value: a.value, label: `${a.ad} — ${a.alt}`, group: a.duzey === 'urun' ? 'Ürün' : 'Kalem' }))

  // firma seçimi yalnız ürün kuralında ve yönetici birden çok firma görüyorsa (tek firmada seçilecek bir şey yok)
  const firmalarQ = useApiGetWithBasis('/api/analytics/companies', undefined, { enabled: open })
  const firmalar = useMemo(() => parseCompanies(firmalarQ.data?.data), [firmalarQ.data])
  const firmaSecimi = secim?.duzey === 'urun' && firmalar.length > 1
  const firmaId = firmaSecimi && firma ? Number(firma) : null
  const firmaAdi = firmaId !== null ? (firmalar.find((f) => f.id === firmaId)?.label ?? `Firma #${firmaId}`) : null
  const gecerli = secim !== null && neden !== '' && aciklamaHatasi(aciklama) === null
  const kapat = () => {
    setAra('')
    setSecim(null)
    setNeden('')
    setFirma('')
    setAciklama('')
    setHata(null)
    onClose()
  }
  const ekle = async () => {
    if (!secim || !gecerli) return
    setMesgul(true)
    setHata(null)
    try {
      await send('POST', HARIC_LISTE, { body: { duzey: secim.duzey, hedefler: [secim.id], neden, aciklama: aciklama.trim(), ...(firmaId !== null ? { firma_id: firmaId } : {}) } }, [HARIC_LISTE])
      await yenile()
      onEklendi(`${secim.ad} · kalıcı kural eklendi${firmaAdi ? ` (${firmaAdi})` : ''} · fiyat ve tasarruf hesaplarına girmez`)
      kapat()
    } catch (e) {
      setHata(errorText(e))
    } finally {
      setMesgul(false)
    }
  }

  const aramaDurumu =
    q.length < 2 ? 'En az 2 harf yazın' : urunQ.isFetching || kalemQ.isFetching ? 'Aranıyor' : adaylar.length ? `${adaylar.length} sonuç` : 'Eşleşen ürün ya da kalem yok'

  return (
    <Dialog
      open={open}
      onClose={kapat}
      icon="filter"
      title="Kalıcı kural ekle"
      sub="Hesap kuralları › Hariç tutma"
      altSayfa
      testId="haric-ekle"
      footerNote={KAYIT_DEGISMEZ}
      actions={
        <>
          <Button onClick={kapat}>Vazgeç</Button>
          <Button variant="primary" icon="check" disabled={!gecerli || mesgul} onClick={() => void ekle()} data-testid="haric-ekle-onay">
            Kuralı ekle
          </Button>
        </>
      }
    >
      <div className="dui-stack">
        {hata && (
          <NoticeCard kind="hata" title="Kural eklenemedi">
            {hata}
          </NoticeCard>
        )}
        <Field label="Ne" hint={aramaDurumu}>
          <TextInput aria-label="Ürün ya da kalem ara" placeholder="ürün adı, kodu ya da sipariş no" value={ara} maxLength={200} onChange={(e) => setAra(e.target.value)} data-testid="haric-ekle-ara" />
        </Field>
        <SearchSelect
          label="Seçilen ürün ya da kalem"
          value={secim?.value ?? ''}
          options={secenekler}
          placeholder={adaylar.length ? 'sonuçlardan seçin' : 'önce arayın'}
          disabled={adaylar.length === 0}
          onChange={(v) => setSecim(adaylar.find((a) => a.value === v) ?? null)}
          testId="haric-ekle-secim"
        />
        {firmaSecimi && (
          <Field label="Firma" hint={firma ? 'kural yalnız bu firmanın kalemlerinde uygulanır' : 'boş = tüm firmalar · kural her firmada uygulanır'}>
            <Select
              aria-label="Firma"
              data-testid="haric-ekle-firma"
              value={firma}
              onChange={(e) => setFirma(e.currentTarget.value)}
              options={[{ value: '', label: 'Tüm firmalar' }, ...firmalar.map((f) => ({ value: String(f.id), label: f.label }))]}
            />
          </Field>
        )}
        <KuralEtkiSeridi duzey={secim?.duzey ?? null} hedefler={secim ? [secim.id] : []} firmaId={firmaId} kilit={null} etkin={open} bos="Kayıt seçilince etki burada hesaplanır (önce → sonra, kural kaydedilmeden)." testOnEk="haric-ekle" />
        <NedenAciklama nedenler={NEDENLER.map((x) => ({ anahtar: x.value, ad: x.label }))} neden={neden} onNeden={setNeden} aciklama={aciklama} onAciklama={setAciklama} testOnEk="haric-ekle" />
        <DialogPoint icon="lock">
          {`Kapsam: Kalıcı kural · ${secim?.duzey === 'kalem' ? 'kalemin kendi firmasında' : firmaAdi ? `yalnız ${firmaAdi}` : 'tüm firmalar'} · rapora özel çıkarma raporun satır menüsünden yapılır.`}
        </DialogPoint>
        <DialogPoint icon="info">
          {secim ? `${secim.ad} (${secim.alt}) ` : 'Seçilen kayıt '}
          fiyat ve tasarruf hesaplarına girmez. Harcama (Özet, Siparişler) değişmez. Etkilenen rapor ve analizler kuraldan sonra listede sayılır.
        </DialogPoint>
      </div>
    </Dialog>
  )
}
