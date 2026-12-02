import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { apiGet } from '../../api/client'
import { useApiGet } from '../../api/query'
import { errorCode, errorText } from '../../components/ErrorBox'
import { indir } from '../../components/indirme'
import { karsilastirRef, useDrawerStack } from '../../drawer/drawerState'
import { apiSend, fmtTs } from '../yonetim/istek'
import { ACTIONS, Button, Checkbox, Dialog, DialogPoint, EmptyState, ErrorState, Icon, InlineEdit, MiniTable, Segmented, Skeleton, fmtInt } from '../../ui'
import { KARSILASTIR_EN_AZ, KARSILASTIR_EN_COK, TUR_BIRIM, listeAnalizYolu, parseAcikListe, parseListeler, topluAnalizNedeni, type KayitliListe, type SecimTur } from './veri'
import { secimExcelUrl, teklifSecimExcelUrl } from './SecimParcalari'
import { useExcelAcik } from '../../auth/yetki'

export type ListeBolum = 'tumu' | 'listeler'

/** Liste adı sınırı (sunucu listeler.AD_EN_COK ile aynı). */
const LISTE_AD_EN_COK = 80

/** Açık listenin görünen kayıtları (ad + alt bilgi) — yalnız kayıt çıkarma penceresi için. `uye` = sunucuya geri
 *  gönderilen üye: kayıt kimliği (metne çevrili) ya da teklif grup anahtarı (Tur 19B). */
export function parseListeKayitlari(raw: unknown): { uye: string; ad: string | null; alt: string | null }[] {
  const r = raw && typeof raw === 'object' && !Array.isArray(raw) ? (raw as Record<string, unknown>) : null
  const liste = Array.isArray(r?.kayitlar) ? (r.kayitlar as unknown[]) : []
  return liste.flatMap((k) => {
    const o = k && typeof k === 'object' ? (k as Record<string, unknown>) : null
    const uye = typeof o?.anahtar === 'string' && o.anahtar !== '' ? o.anahtar : typeof o?.id === 'number' ? String(o.id) : null
    if (!o || uye === null) return []
    return [{ uye, ad: typeof o.ad === 'string' ? o.ad : null, alt: typeof o.alt === 'string' ? o.alt : null }]
  })
}

/** Sayfa bölümü URL'de: ?bolum=listeler (Ürünler › Listeler). */
export function useListeBolumu(): [ListeBolum, (b: ListeBolum) => void] {
  const [sp, setSp] = useSearchParams()
  const bolum: ListeBolum = sp.get('bolum') === 'listeler' ? 'listeler' : 'tumu'
  const set = (b: ListeBolum) =>
    setSp((prev) => {
      const next = new URLSearchParams(prev)
      if (b === 'listeler') next.set('bolum', 'listeler')
      else next.delete('bolum')
      return next
    })
  return [bolum, set]
}

export function ListeBolumu({ bolum, onChange }: { bolum: ListeBolum; onChange: (b: ListeBolum) => void }) {
  return (
    <Segmented
      label="Kayıtlar ya da kayıtlı listeler"
      value={bolum}
      onChange={onChange}
      options={[
        { value: 'tumu', label: 'Tümü' },
        { value: 'listeler', label: 'Listeler' },
      ]}
    />
  )
}

async function listeAc(id: number) {
  const raw = await apiGet('/api/listeler/{liste_id}', { path: { liste_id: id } })
  const l = parseAcikListe(raw)
  if (!l) throw new Error('Liste okunamadı')
  return l
}

/** Kayıtlı listeler (kişisel, PUAN 2): ad · kayıt sayısı · tarih · Toplu analiz · Karşılaştır (2–6) · Excel · sil.
 *  Teklif listesi (Tur 19B) grup anahtarı tutar: Karşılaştır/Excel anahtarlarla; toplu analiz teklifte yok. */
export function ListelerPaneli({ tur }: { tur: SecimTur }) {
  const q = useApiGet('/api/listeler/', { query: { tur } })
  const qc = useQueryClient()
  const navigate = useNavigate()
  const { open } = useDrawerStack()
  const [hata, setHata] = useState<string | null>(null)
  const [silinecek, setSilinecek] = useState<KayitliListe | null>(null)
  const [duzenlenen, setDuzenlenen] = useState<KayitliListe | null>(null)
  const [busy, setBusy] = useState(false)
  const excelAcik = useExcelAcik()
  const listeler = parseListeler(q.data)

  async function karsilastir(l: KayitliListe) {
    setHata(null)
    try {
      const a = await listeAc(l.id)
      if (a.tur === 'siparis') return
      const uyeler = a.tur === 'teklif' ? a.anahtarlar : a.kayitIds
      if (uyeler.length < KARSILASTIR_EN_AZ || uyeler.length > KARSILASTIR_EN_COK) {
        setHata(`“${a.ad}” listesinde görünen ${fmtInt(uyeler.length)} kayıt var — karşılaştırma ${KARSILASTIR_EN_AZ}–${KARSILASTIR_EN_COK} kayıtla yapılır.`)
        return
      }
      open(karsilastirRef(a.tur, uyeler))
    } catch (e) {
      setHata(errorText(e))
    }
  }
  async function excel(l: KayitliListe) {
    setHata(null)
    try {
      const a = await listeAc(l.id)
      if ((a.tur === 'teklif' ? a.anahtarlar : a.kayitIds).length === 0) {
        setHata(`“${a.ad}” listesinde görünen kayıt kalmadı — Excel boş olurdu, aktarılmadı.`)
        return
      }
      // Kayıtlı liste süzgeci değil kayıtları tutar: Excel listenin TÜM (yetkili) üyelerini verir (Tur 18E2 Ş14);
      // teklif listesi seçili grup Excel'i (`keys`, Tur 18E2) ile
      await indir(a.tur === 'teklif' ? teklifSecimExcelUrl(a.anahtarlar) : secimExcelUrl(a.tur, a.kayitIds))
    } catch (e) {
      setHata(errorText(e))
    }
  }
  async function adlandir(l: KayitliListe, ad: string) {
    setHata(null)
    try {
      await apiSend('PUT', '/api/listeler/{liste_id}', { path: { liste_id: l.id }, body: { ad } })
      await qc.invalidateQueries({ queryKey: ['api', '/api/listeler/'] })
    } catch (e) {
      setHata(errorText(e))
    }
  }
  async function sil() {
    if (!silinecek) return
    setBusy(true)
    try {
      await apiSend('DELETE', '/api/listeler/{liste_id}', { path: { liste_id: silinecek.id } })
      await qc.invalidateQueries({ queryKey: ['api', '/api/listeler/'] })
      setSilinecek(null)
    } catch (e) {
      setHata(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  if (q.isPending) return <Skeleton layout="satirlar" satir={4} label="Listeler yükleniyor" />
  if (q.isError) return <ErrorState title="Listeler alınamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
  if (listeler.length === 0)
    return (
      <EmptyState kind="veri-yok" title="Kayıtlı liste yok">
        {tur === 'teklif' ? 'Teklif grubu seçip seçim çubuğunda' : 'Satır seçip Toplu analizde'} “Seçimi kaydet” deyin; liste burada durur. Yalnız siz görürsünüz.
      </EmptyState>
    )
  const karsilastirilamaz = tur === 'siparis'
  return (
    <div className="dui-stack" data-testid="listeler">
      {hata && <ErrorState title="İşlem yapılamadı" message={hata} />}
      <MiniTable
        label="Kayıtlı listeler"
        head={['Liste', 'Kayıt', 'Kaydedildi', 'Eylemler']}
        turler={['metin', 'sayi', 'tarih', 'metin']}
        rows={listeler.map((l) => {
          const n = l.kayit ?? 0
          const tNeden = l.tur === 'teklif' ? topluAnalizNedeni(n, 'teklif') : null
          const kNeden = karsilastirilamaz
            ? 'Sipariş başlıkları karşılaştırılmaz'
            : n < KARSILASTIR_EN_AZ
              ? `Karşılaştırma için en az ${KARSILASTIR_EN_AZ} kayıt`
              : n > KARSILASTIR_EN_COK
                ? `Karşılaştırma en çok ${KARSILASTIR_EN_COK} kayıt`
                : null
          return {
            key: String(l.id),
            cells: [
              <span key="ad" className="dui-cmp__val" data-testid={`liste-${l.id}`}>
                <Icon name="bookmark" />
                <InlineEdit value={l.ad} label={`${l.ad} listesinin yeni adı`} maxLength={LISTE_AD_EN_COK} hint="yeniden adlandırmak için tıklayın" onCommit={(v) => void adlandir(l, v)} />
              </span>,
              <span key="n">
                <span className="dui-num">
                  {fmtInt(l.kayit) ?? '—'} {TUR_BIRIM[l.tur]}
                </span>
                {(l.silinen ?? 0) > 0 && (
                  <span className="dui-cmp__sub" data-testid={`liste-silinen-${l.id}`}>
                    {l.tur === 'teklif' ? `${fmtInt(l.silinen)} teklif grubu artık bulunmuyor (teklifleri silinmiş) — listede sayılmaz` : `${fmtInt(l.silinen)} kayıt silinmiş ya da artık görünmüyor — listede sayılmaz`}
                  </span>
                )}
              </span>,
              <span key="t" className="dui-num">
                {fmtTs(l.olusturma, 'utc', 'tarih') ?? '—'}
              </span>,
              <span key="e" className="dui-eylem-grubu">
                {tNeden ? (
                  <Button icon="lock" disabled className="dui-selbar__locked" title={tNeden} aria-description={tNeden}>
                    Toplu analiz
                  </Button>
                ) : (
                  <Button icon="pie-chart" onClick={() => navigate(listeAnalizYolu(l.id))} disabled={n === 0}>
                    Toplu analiz
                  </Button>
                )}
                {kNeden ? (
                  <Button icon="lock" disabled className="dui-selbar__locked" title={kNeden} aria-description={kNeden}>
                    Karşılaştır
                  </Button>
                ) : (
                  <Button icon="layers" onClick={() => void karsilastir(l)}>
                    Karşılaştır
                  </Button>
                )}
                {/* Mesaj 40: rolde kapalı Excel gizlenmez — kilitli + neden */}
                {excelAcik ? (
                  <Button icon="download" label={`${ACTIONS.excel.ad}: ${l.ad} listesi`} onClick={() => void excel(l)} disabled={n === 0} />
                ) : (
                  <Button icon="lock" disabled className="dui-selbar__locked" label={`${ACTIONS.excel.ad}: ${l.ad} listesi kilitli: ${ACTIONS.excel.kapaliNeden}`} title={ACTIONS.excel.kapaliNeden} />
                )}
                <Button icon="clipboard-list" label={`${l.ad} listesinden kayıt çıkar`} onClick={() => setDuzenlenen(l)} disabled={n === 0} data-testid={`liste-cikar-${l.id}`} />
                <Button icon="x" label={`${l.ad} listesini sil`} onClick={() => setSilinecek(l)} />
              </span>,
            ],
          }
        })}
      />
      <p className="dui-cmp__foot">
        {tur === 'teklif'
          ? 'Liste kaydedildiği andaki teklif gruplarını tutar, süzgeci değil. Teklifleri sonradan silinen grup listede kalır ve satırında “artık bulunmuyor” diye sayılır; yetkiniz dışındaki grup görünmez.'
          : "Liste kaydedildiği andaki kayıtları tutar, süzgeci değil. Artık bulunmayan kayıt satırında yazar; Veri Yönetimi'nden silinen kayıt listeden çıkarılır, kaç kalemin düştüğünü silme sayımı ve özeti söyler."}
        {karsilastirilamaz ? ' Sipariş başlıkları karşılaştırılmaz; karşılaştırma kalem görünümündeki listelerde.' : ''}
      </p>
      <Dialog
        open={silinecek !== null}
        title="Liste silinsin mi?"
        icon="triangle-alert"
        onClose={() => setSilinecek(null)}
        actions={
          <>
            {/* Mesaj 40 kural B: Sil asla birincil değil — tehlikeli stil; güvenli seçenek (Vazgeç) odakta başlar */}
            <Button data-autofocus onClick={() => setSilinecek(null)}>
              Vazgeç
            </Button>
            <Button className="dui-eylem--tehlikeli" icon="trash-2" onClick={() => void sil()} disabled={busy} data-testid="liste-sil-onay">
              {silinecek ? `“${silinecek.ad}” listesini sil` : 'Sil'}
            </Button>
          </>
        }
      >
        <DialogPoint icon="info">“{silinecek?.ad}” listesi silinir; kayıtların kendisine dokunulmaz.</DialogPoint>
        <DialogPoint icon="circle-x" tone="uyari">
          Bu işlem geri alınamaz: silinen liste geri getirilemez.
        </DialogPoint>
      </Dialog>
      <KayitCikar liste={duzenlenen} onClose={() => setDuzenlenen(null)} />
    </div>
  )
}

/** Listeden kayıt çıkar (Tur 18E4): listedeki görünen kayıtlar işaretlenir, onayla çıkarılır. Kaydın kendisine dokunulmaz. */
function KayitCikar({ liste, onClose }: { liste: KayitliListe | null; onClose: () => void }) {
  const q = useApiGet('/api/listeler/{liste_id}', { path: { liste_id: liste?.id ?? 0 } }, { enabled: liste !== null })
  const acik = liste ? parseAcikListe(q.data) : null
  const kayitlar = acik && acik.id === liste?.id ? parseListeKayitlari(q.data) : []
  const qc = useQueryClient()
  const [secili, setSecili] = useState<Set<string>>(() => new Set())
  const [hata, setHata] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const kapat = () => {
    setSecili(new Set())
    setHata(null)
    onClose()
  }
  async function cikar() {
    if (!liste || secili.size === 0) return
    setBusy(true)
    setHata(null)
    try {
      // Teklif listesi grup anahtarıyla (Tur 19B), diğerleri kayıt kimliğiyle
      const body = liste.tur === 'teklif' ? { anahtarlar: [...secili] } : { kayit_ids: [...secili].map(Number) }
      await apiSend('POST', '/api/listeler/{liste_id}/cikar', { path: { liste_id: liste.id }, body })
      await qc.invalidateQueries({ queryKey: ['api', '/api/listeler/'] })
      await qc.invalidateQueries({ queryKey: ['api', '/api/listeler/{liste_id}'] })
      kapat()
    } catch (e) {
      setHata(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Dialog
      open={liste !== null}
      title="Listeden kayıt çıkar"
      sub={liste ? `“${liste.ad}” · ${fmtInt(liste.kayit) ?? '—'} ${TUR_BIRIM[liste.tur]}` : undefined}
      icon="clipboard-list"
      onClose={kapat}
      footerNote="Odak “Vazgeç”te başlar"
      actions={
        <>
          <Button data-autofocus onClick={kapat}>
            Vazgeç
          </Button>
          <Button className="dui-eylem--tehlikeli" onClick={() => void cikar()} disabled={busy || secili.size === 0} data-testid="liste-cikar-onay">
            {secili.size > 0 ? `${fmtInt(secili.size)} kaydı çıkar` : 'Kayıt seçin'}
          </Button>
        </>
      }
    >
      {hata && <ErrorState title="Kayıt çıkarılamadı" message={hata} />}
      {q.isPending ? (
        <Skeleton layout="satirlar" satir={3} label="Liste açılıyor" />
      ) : q.isError ? (
        <ErrorState title="Liste açılamadı" message={errorText(q.error)} code={errorCode(q.error)} onRetry={() => void q.refetch()} />
      ) : (
        <div className="dui-stack" data-testid="liste-kayitlari">
          {kayitlar.map((k) => (
            <Checkbox
              key={k.uye}
              label={k.ad ?? `Kayıt ${k.uye}`}
              hint={k.alt ?? undefined}
              checked={secili.has(k.uye)}
              onChange={() => {
                const s = new Set(secili)
                if (s.has(k.uye)) s.delete(k.uye)
                else s.add(k.uye)
                setSecili(s)
              }}
            />
          ))}
        </div>
      )}
      <DialogPoint icon="info">Çıkarılan kayıtların kendisine dokunulmaz; yalnız bu listeden düşer.</DialogPoint>
      <DialogPoint icon="circle-x" tone="uyari">
        Bu işlem geri alınamaz: çıkarılan kayıt bu listeye geri eklenemez (gerekirse seçimi yeniden kaydedin).
      </DialogPoint>
    </Dialog>
  )
}
