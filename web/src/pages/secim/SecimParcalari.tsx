import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { buildUrl } from '../../api/client'
import { apiSend, detailText } from '../yonetim/istek'
import { errorText } from '../../components/ErrorBox'
import { disaAktarCalistir } from '../../components/indirme'
import { useExcelAcik } from '../../auth/yetki'
import { useDrawerStack, karsilastirRef, type KarsilastirHedef } from '../../drawer/drawerState'
import { ACTIONS, Button, Dialog, DialogPoint, ErrorState, Field, NoticeCard, TextInput, fmtInt, type SelectionAction } from '../../ui'
import { bildirimKapat, seciminiGeriYukle, secimiKoru, useSecimBildirimi, type SecimSayfasi } from './secimDeposu'
import { KAYITLI_LISTE_TURLERI, SECIM_EN_COK, TUR_BIRIM, TUR_SAYFA_ADI, karsilastirNedeni, secimParam, topluAnalizNedeni, topluAnalizYolu, type ListeTur, type SecimTur } from './veri'

/**
 * Seçimin Excel adresi (mevcut dışa aktarma uçları; ürün/kalem kimlik listesi, tedarikçi/sipariş `?secim=`).
 * Seçim SÜZGEÇTEN BAĞIMSIZDIR (Tur 18E2 KAPI kararı): `q`'ya ekrandaki süzgeç VERİLMEZ, yalnız sıralama gibi
 * satır kümesini değiştirmeyen parametreler — sunucu seçim varken süzgeci zaten uygulamaz.
 */
export function secimExcelUrl(tur: ListeTur, ids: readonly (string | number)[], q: Record<string, unknown> = {}): string {
  if (tur === 'urun') return buildUrl('/api/export/products.xlsx', null, { ...q, product_ids: ids.map(String) })
  if (tur === 'kalem') return buildUrl('/api/export/order-items.xlsx', null, { ...q, item_ids: ids.map(String) })
  if (tur === 'tedarikci') return buildUrl('/api/export/suppliers.xlsx', null, { ...q, secim: secimParam('tedarikci', ids) })
  return buildUrl('/api/export/orders.xlsx', null, { ...q, secim: secimParam('siparis', ids) })
}

/** Seçili teklif gruplarının Excel adresi (`keys` tekrarlı grup anahtarı; süzgeçten bağımsız). */
export function teklifSecimExcelUrl(keys: readonly string[], q: Record<string, unknown> = {}): string {
  return buildUrl('/api/export/quotes.xlsx', null, { ...q, keys: [...keys] })
}

/**
 * Seçim çubuğunun standart eylemleri: Karşılaştır (2–6) · Toplu analiz (≤1000) · Excel. Kapalı eylem nedenini yazar.
 * `hedef` null → bu görünümde karşılaştırma yok (ör. sipariş başlıkları).
 */
export function useSecimEylemleri(o: {
  tur: SecimTur
  ids: readonly string[]
  hedef: KarsilastirHedef | null
  excel?: string | null
  /** Toplu analize geçişte seçim bu sayfada korunur (bildirim yok) */
  sayfa?: SecimSayfasi
}): SelectionAction[] {
  const { open } = useDrawerStack()
  const navigate = useNavigate()
  const excelAcik = useExcelAcik()
  const n = o.ids.length
  const kNeden = karsilastirNedeni(n, o.hedef)
  const tNeden = topluAnalizNedeni(n, o.tur)
  const acts: SelectionAction[] = [
    {
      key: 'karsilastir',
      label: 'Karşılaştır',
      icon: 'layers',
      primary: true,
      enabled: kNeden === null,
      reason: kNeden ?? undefined,
      onClick: () => o.hedef && open(karsilastirRef(o.hedef, o.ids)),
      testId: 'secim-karsilastir',
    },
  ]
  if (o.tur !== 'teklif' || tNeden)
    acts.push({
      key: 'toplu',
      label: 'Toplu analiz',
      icon: 'pie-chart',
      enabled: tNeden === null,
      reason: tNeden ?? undefined,
      onClick: () => {
        if (o.tur === 'teklif') return
        if (o.sayfa) secimiKoru(o.sayfa)
        navigate(topluAnalizYolu(o.tur, o.ids))
      },
      testId: 'secim-toplu',
    })
  // Mesaj 40 (Tur 52a-D): ad/ikon eylem sözlüğünden ("Excel" · kapsam "Seçili"); rolde kapalıysa gizlenmez — kilit + neden
  if (o.excel !== undefined) {
    const fazla = n > SECIM_EN_COK
    acts.push({
      key: 'excel',
      label: `${ACTIONS.excel.ad} · Seçili`,
      icon: ACTIONS.excel.ikon,
      enabled: excelAcik && !!o.excel && !fazla,
      reason: !excelAcik ? ACTIONS.excel.kapaliNeden : fazla ? `${ACTIONS.excel.ad} en çok ${fmtInt(SECIM_EN_COK)} kayıt` : undefined,
      // ortak indirme yardımcısı (fetch → blob; 401 → oturum ekranı, diğer hata → bildirim)
      onClick: () => disaAktarCalistir({ secimSayisi: n, secimUrl: o.excel ?? null, listeUrl: null }),
      testId: 'secim-excel',
    })
  }
  return acts
}

/** "Seçimi kaydet" diyaloğu (kişisel kayıtlı liste — PUAN 2). */
export function SeciminKaydet({ open, tur, ids, onClose, onSaved }: { open: boolean; tur: SecimTur; ids: readonly (string | number)[]; onClose: () => void; onSaved?: (id: number, ad: string) => void }) {
  const [ad, setAd] = useState('')
  const [hata, setHata] = useState<string | null>(null)
  const [sonuc, setSonuc] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const qc = useQueryClient()
  const kapat = () => {
    setAd('')
    setHata(null)
    setSonuc(null)
    onClose()
  }
  async function kaydet() {
    const temiz = ad.trim()
    if (!temiz) {
      setHata('Liste adı yazın')
      return
    }
    setBusy(true)
    setHata(null)
    try {
      // Teklif grubu anahtarı metindir (Tur 19B): `anahtarlar`; diğer türler kayıt kimliği `kayit_ids`
      const body = tur === 'teklif' ? { ad: temiz, tur, anahtarlar: ids.map(String) } : { ad: temiz, tur, kayit_ids: ids.map(Number) }
      const r = (await apiSend('POST', '/api/listeler/', { body })) as { id?: unknown; kayit?: unknown; eklenemeyen?: unknown; urunsuz?: unknown } | undefined
      await qc.invalidateQueries({ queryKey: ['api', '/api/listeler/'] })
      const eklenemeyen = typeof r?.eklenemeyen === 'number' ? r.eklenemeyen : 0
      if (eklenemeyen > 0) {
        // Tur 19B: ürünsüz teklif grubu ayrıca söylenir (görünmeyen/bulunmayandan ayrı neden)
        const urunsuz = typeof r?.urunsuz === 'number' ? r.urunsuz : 0
        const diger = eklenemeyen - urunsuz
        const nedenler = [
          diger > 0 ? `${fmtInt(diger)} kayıt görünmediği ya da bulunmadığı için eklenemedi` : null,
          urunsuz > 0 ? `${fmtInt(urunsuz)} teklif grubunun ürünü olmadığı için eklenemedi` : null,
        ].filter(Boolean)
        setSonuc(`“${temiz}” kaydedildi: ${fmtInt(r?.kayit)} ${TUR_BIRIM[tur]}; ${nedenler.join('; ')}.`)
      } else {
        onSaved?.(typeof r?.id === 'number' ? r.id : 0, temiz)
        kapat()
      }
    } catch (e) {
      setHata(e instanceof Error ? (detailText((e as { detail?: unknown }).detail) ?? e.message) : errorText(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Dialog
      open={open}
      title="Seçimi kaydet"
      icon="bookmark"
      onClose={kapat}
      actions={
        sonuc ? (
          <Button variant="primary" onClick={kapat}>
            Tamam
          </Button>
        ) : (
          <>
            <Button onClick={kapat}>Vazgeç</Button>
            <Button variant="primary" onClick={() => void kaydet()} disabled={busy} data-testid="liste-kaydet">
              {busy ? 'Kaydediliyor…' : 'Kaydet'}
            </Button>
          </>
        )
      }
    >
      {sonuc ? (
        <DialogPoint icon="triangle-alert" tone="uyari">
          {sonuc}
        </DialogPoint>
      ) : (
        <>
          <Field label="Liste adı">
            <TextInput value={ad} onChange={(e) => setAd(e.currentTarget.value)} maxLength={80} data-autofocus data-testid="liste-adi" />
          </Field>
          <DialogPoint icon="info">
            Kayıt {fmtInt(ids.length)} {TUR_BIRIM[tur]} tutar, süzgeci değil. {TUR_SAYFA_ADI[tur]} › Listeler’de durur; yalnız siz görürsünüz.
          </DialogPoint>
          {hata && <ErrorState title="Kaydedilemedi" message={hata} />}
        </>
      )}
    </Dialog>
  )
}

/**
 * "Seçimi kaydet" seçim çubuğu eylemi (Tur 18E4): liste sayfalarında Toplu analizdeki diyaloğun AYNISI (SeciminKaydet).
 * Çağıran `eylem`i çubuğun eylemlerine ekler, `diyalog`u sayfaya koyar (diyalog + kaydedildi bildirimi).
 */
export function useSeciminKaydetEylemi(tur: SecimTur, ids: readonly string[]): { eylem: SelectionAction; diyalog: ReactNode } {
  const [acik, setAcik] = useState(false)
  const [kaydedilen, setKaydedilen] = useState<string | null>(null)
  // Tur 19B: teklif grubu da kaydedilir (liste grup anahtarını metin olarak tutar)
  const fazla = ids.length > SECIM_EN_COK
  const neden = fazla ? `Liste en çok ${fmtInt(SECIM_EN_COK)} kayıt` : null
  const eylem: SelectionAction = {
    key: 'kaydet',
    label: 'Seçimi kaydet',
    icon: 'bookmark',
    enabled: neden === null && ids.length > 0,
    reason: neden ?? undefined,
    onClick: () => {
      setKaydedilen(null)
      setAcik(true)
    },
    testId: 'secim-kaydet',
  }
  const diyalog = (
    <>
      {kaydedilen && (
        <NoticeCard kind="bilgi" title={`“${kaydedilen}” kaydedildi`} action={<Button variant="ghost" icon="x" label="Bildirimi kapat" onClick={() => setKaydedilen(null)} />}>
          {TUR_SAYFA_ADI[tur]} › Listeler’de durur; yalnız siz görürsünüz.
        </NoticeCard>
      )}
      <SeciminKaydet open={acik} tur={tur} ids={ids} onClose={() => setAcik(false)} onSaved={(_id, ad) => setKaydedilen(ad)} />
    </>
  )
  return { eylem, diyalog }
}

/** Sayfadan çıkınca seçim temizlendi — sessiz değil (mesaj12 R5): geri yükle · liste olarak kaydet. */
export function SecimBildirimiKutusu() {
  const b = useSecimBildirimi()
  const navigate = useNavigate()
  const [kaydet, setKaydet] = useState(false)
  if (!b) return null
  const listelenir = (KAYITLI_LISTE_TURLERI as readonly string[]).includes(b.tur)
  return (
    <div data-testid="secim-bildirimi">
      <NoticeCard
        kind="bilgi"
        title={`${b.sayfaAdi}’den çıkıldı; ${fmtInt(b.ids.length)} ${TUR_BIRIM[b.tur]} seçimi temizlendi.`}
        action={
          <span className="dui-eylem-grubu">
            <Button
              variant="primary"
              onClick={() => {
                seciminiGeriYukle(b)
                navigate(b.yol)
              }}
            >
              Seçimi geri yükle
            </Button>
            {listelenir && <Button onClick={() => setKaydet(true)}>Liste olarak kaydet</Button>}
            <Button icon="x" label="Bildirimi kapat" onClick={bildirimKapat} />
          </span>
        }
      />
      {listelenir && (
        <SeciminKaydet
          open={kaydet}
          tur={b.tur as SecimTur}
          ids={b.ids}
          onClose={() => setKaydet(false)}
          onSaved={() => bildirimKapat()}
        />
      )}
    </div>
  )
}
