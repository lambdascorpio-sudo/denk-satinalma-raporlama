/**
 * Tur 63-I (Mesaj 41 H) — Ayarlar › Hesap kuralları › Hariç tutma: kalıcı kuralların TEK yönetildiği yer.
 * Liste: Ne · Düzey · Neden · Açıklama · Kim · Ne zaman · Etki · Durum · Geri al. Geri alınan kural SİLİNMEZ: soluk satır,
 * kim ve ne zaman geri aldı (tarihçe). Geri al onayı erişimi sayar (GET …/{id}/etki → "N rapor ve M analiz yeniden
 * hesaplanır") ve kalem/TL önce → sonra yazar. Ekle = KuralEkle dialoğu. Yalnız yönetici (kayıt defterinde izin
 * 'yonetici': diğerine menüde görünmez; asıl kapı sunucuda require_admin). Liste 8'er sayfalanır — iç kaydırma yok.
 */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { apiGet } from '../../../api/client'
import { useApiGet } from '../../../api/query'
import { errorText } from '../../../components/ErrorBox'
import { Button, DataTable, Dialog, DialogPoint, EmptyState, InfoTip, NoticeCard, Skeleton, StatusBadge, fmtAmount, fmtInt, type Column } from '../../../ui'
import { QueryBlock } from '../../yonetim/durum'
import { useInvalidateData, useSend } from '../../yonetim/istek'
import { KuralEkle } from './KuralEkle'
import { HARIC_LISTE, erisimOku, haricListesiOku, hedefDurumuMetni, kuralTarihi, type AyarKurali, type HaricListesi } from './haricVeri'

export const HARIC_SAYFA = 8

const etkiMetni = (k: AyarKurali) =>
  k.etki.kalem === null ? 'veri yok' : `${fmtInt(k.etki.kalem)} kalem${k.etki.tutar !== null ? ` · ${fmtAmount(k.etki.tutar, 'TL')}` : ''}`

/** Soluk tarihçe satırı: geri alınan kuralın hücreleri ikincil metin tonunda (yeni stil yok). */
function Hucre({ k, children, mono }: { k: AyarKurali; children: React.ReactNode; mono?: boolean }) {
  const cls = [k.durum === 'geri_alindi' ? 'dui-card__sub' : '', mono ? 'dui-num' : ''].join(' ').trim()
  return <span className={cls || undefined}>{children}</span>
}

export function HaricTutmaBolumu() {
  const q = useApiGet(HARIC_LISTE)
  const [ekle, setEkle] = useState(false)
  const [bilgi, setBilgi] = useState<string | null>(null)
  return (
    <div className="dui-stack" data-testid="haric-tutma">
      <div className="dui-toolbar">
        <span className="dui-card__sub">
          Etki alanı: <b>Fiyat ve tasarruf hesapları</b>{' '}
          <InfoTip label="Etki alanı">Fiyat analizi, pahalı alım, teklif kapsamı, tasarruf ve bunları kullanan raporlar. Harcama toplamları (Özet, Siparişler) değişmez.</InfoTip>
          {' · '}Kayıtlar değişmez; değer düzeltmek için Veri bakımı › Veri düzeltme.
        </span>
        <span className="dui-toolbar__end">
          <Button variant="primary" icon="plus" onClick={() => setEkle(true)} data-testid="haric-ekle-ac">
            Ekle
          </Button>
        </span>
      </div>
      {bilgi && (
        <div data-testid="haric-bilgi">
          <NoticeCard kind="bilgi" title={bilgi} action={<Button variant="ghost" icon="x" label="Kapat" onClick={() => setBilgi(null)} />} />
        </div>
      )}
      <QueryBlock query={q} what="Hariç tutma kuralları">
        {(raw) => <Liste d={haricListesiOku(raw)} onEkle={() => setEkle(true)} onBilgi={setBilgi} />}
      </QueryBlock>
      <KuralEkle open={ekle} onClose={() => setEkle(false)} onEklendi={setBilgi} />
    </div>
  )
}

function Liste({ d, onEkle, onBilgi }: { d: HaricListesi; onEkle: () => void; onBilgi: (m: string) => void }) {
  const [geri, setGeri] = useState<AyarKurali | null>(null)
  if (d.kurallar.length === 0)
    return (
      <EmptyState kind="veri-yok" title="Hariç tutma kuralı yok" action={{ label: 'Ekle', onClick: onEkle }} testId="haric-bos">
        Fiyat ve tasarruf hesapları tüm kalemlerden yapılıyor. Yıllık anlaşmalı ya da depozitolu alımları buradan ya da bir raporun satır menüsünden çıkarabilirsiniz.
      </EmptyState>
    )
  // 1366 ölçümü: türlü (ölçülen) 9 metin sütunu 160 px tabanla tabloyu kaydırıyordu → tasarımın 1366 düzeni gibi 8 sütun,
  // kısa sütunlar sabit iz, Ne ve Açıklama esner (iç yatay kaydırma yok). Tek satır; uzun metin üç nokta + ipucu.
  // Geri alınan satır: hücreler ikincil tonda (soluk tarihçe); kim/ne zaman geri aldığı Durum hücresinin ipucunda.
  const geriMetni = (k: AyarKurali) => ['geri alındı', k.geriAlan, kuralTarihi(k.geriAlma)].filter(Boolean).join(' · ')
  const cols: Column<AyarKurali>[] = [
    {
      key: 'ne',
      header: 'Ne',
      width: 'minmax(120px, 1fr)',
      phoneSlot: 'title',
      cell: (k) => (
        <Hucre k={k}>
          <span className="dui-truncate" title={k.ne ?? undefined}>
            {k.ne ?? 'veri yok'}
          </span>
          {hedefDurumuMetni(k.hedefDurumu) && k.durum === 'etkin' && (
            <>
              {' '}
              <StatusBadge kind="uyari" icon="triangle-alert">
                {hedefDurumuMetni(k.hedefDurumu)}
              </StatusBadge>
            </>
          )}
        </Hucre>
      ),
    },
    { key: 'duzey', header: 'Düzey', width: '60px', priority: 2, cell: (k) => <Hucre k={k}>{k.duzeyAdi}</Hucre> },
    { key: 'neden', header: 'Neden', width: '116px', priority: 2, cell: (k) => <Hucre k={k}><span className="dui-truncate" title={k.nedenAdi ?? undefined}>{k.nedenAdi ?? 'veri yok'}</span></Hucre> },
    {
      key: 'aciklama',
      header: 'Açıklama',
      width: 'minmax(140px, 1.5fr)',
      priority: 3,
      cell: (k) => (
        <Hucre k={k}>
          <span className="dui-truncate" title={k.aciklama ?? undefined}>
            {k.aciklama ?? 'veri yok'}
          </span>
        </Hucre>
      ),
    },
    {
      key: 'kim',
      header: 'Kim · tarih',
      width: 'minmax(130px, 0.9fr)',
      priority: 2,
      cell: (k) => {
        const m = [k.kim, kuralTarihi(k.neZaman)].filter(Boolean).join(' · ') || 'veri yok'
        return (
          <Hucre k={k}>
            <span className="dui-truncate" title={m}>
              {m}
            </span>
          </Hucre>
        )
      },
    },
    { key: 'etki', header: 'Etki', width: '150px', phoneSlot: 'meta', cell: (k) => <Hucre k={k} mono><span className="dui-truncate" title={etkiMetni(k)}>{etkiMetni(k)}</span></Hucre> },
    {
      key: 'durum',
      header: 'Durum',
      width: '104px',
      phoneSlot: 'badge',
      cell: (k) =>
        k.durum === 'etkin' ? (
          <StatusBadge kind="normal" icon="check">
            etkin
          </StatusBadge>
        ) : (
          <span className="dui-card__sub dui-truncate" title={geriMetni(k)} data-testid="haric-geri-alindi">
            geri alındı
          </span>
        ),
    },
    {
      key: 'eylem',
      header: 'Eylem',
      width: '100px',
      cell: (k) =>
        k.durum === 'etkin' ? (
          <Button icon="undo-2" onClick={() => setGeri(k)} data-testid="haric-geri-al">
            Geri al
          </Button>
        ) : null,
    },
  ]
  return (
    <>
      <span className="dui-card__sub dui-num" data-testid="haric-ozet">{`${fmtInt(d.etkin)} etkin · ${fmtInt(d.geriAlinan)} geri alındı`}</span>
      <DataTable rows={d.kurallar} columns={cols} rowKey={(k) => String(k.id)} label="Hariç tutma kuralları" sayfaBoyu={HARIC_SAYFA} />
      <GeriAlOnayi kural={geri} onClose={() => setGeri(null)} onBitti={onBilgi} />
    </>
  )
}

function GeriAlOnayi({ kural, onClose, onBitti }: { kural: AyarKurali | null; onClose: () => void; onBitti: (m: string) => void }) {
  const send = useSend()
  const yenile = useInvalidateData()
  const [hata, setHata] = useState<string | null>(null)
  const [mesgul, setMesgul] = useState(false)
  const eq = useQuery({
    queryKey: ['haric-etki', kural?.id],
    queryFn: ({ signal }) => apiGet('/api/ayarlar/haric-tutma/{kural_id}/etki', { path: { kural_id: kural?.id ?? 0 } }, signal),
    enabled: kural !== null,
    staleTime: 0,
  })
  const er = eq.data !== undefined ? erisimOku(eq.data) : null
  const kapat = () => {
    setHata(null)
    onClose()
  }
  const onayla = async () => {
    if (!kural) return
    setMesgul(true)
    setHata(null)
    try {
      await send('POST', '/api/ayarlar/haric-tutma/{kural_id}/geri-al', { path: { kural_id: kural.id } }, [HARIC_LISTE])
      await yenile()
      onBitti(`${kural.ne ?? 'Kural'} · kural geri alındı · yeniden fiyat ve tasarruf hesaplarına girer`)
      kapat()
    } catch (e) {
      setHata(errorText(e))
    } finally {
      setMesgul(false)
    }
  }
  return (
    <Dialog
      open={kural !== null}
      onClose={kapat}
      icon="undo-2"
      title="Kalıcı kuralı geri al?"
      testId="haric-geri-al-onay"
      footerNote="Kural silinmez; “geri alındı” olarak geçmişte kalır."
      actions={
        <>
          <Button onClick={kapat}>Vazgeç</Button>
          <Button variant="primary" icon="undo-2" disabled={mesgul || eq.isPending || eq.isError} onClick={() => void onayla()} data-testid="haric-geri-al-evet">
            Geri al
          </Button>
        </>
      }
    >
      {kural && (
        <div className="dui-stack">
          <span>
            <b>{kural.ne ?? 'veri yok'}</b> yeniden fiyat ve tasarruf hesaplarına girer
            {er && er.etki.kalem !== null ? (
              <span className="dui-num">{`: +${fmtInt(er.etki.kalem)} kalem${er.etki.tutar !== null ? ` · +${fmtAmount(er.etki.tutar, 'TL')}` : ''}`}</span>
            ) : null}
            .
          </span>
          {eq.isPending ? (
            <Skeleton layout="cumle" label="Erişim hesaplanıyor" />
          ) : eq.isError ? (
            <NoticeCard kind="hata" title="Erişim hesaplanamadı" action={<Button onClick={() => void eq.refetch()}>Tekrar dene</Button>}>
              {errorText(eq.error)} — sayı bilinmeden geri alınmaz.
            </NoticeCard>
          ) : er ? (
            <>
              <DialogPoint icon="filter">
                <b data-testid="haric-erisim">{er.metin ?? `${fmtInt(er.rapor) ?? 'veri yok'} rapor ve ${fmtInt(er.analiz) ?? 'veri yok'} analiz yeniden hesaplanır`}</b>
                {er.analizler.length ? ` · ${er.analizler.join(', ')}` : ''}
              </DialogPoint>
              {er.cozulemeyen > 0 && <DialogPoint icon="triangle-alert" tone="uyari">{`${fmtInt(er.cozulemeyen)} rapor çözülemedi; sayıya girmedi.`}</DialogPoint>}
            </>
          ) : null}
          {hata && (
            <NoticeCard kind="hata" title="Geri alınamadı">
              {hata}
            </NoticeCard>
          )}
        </div>
      )}
    </Dialog>
  )
}
