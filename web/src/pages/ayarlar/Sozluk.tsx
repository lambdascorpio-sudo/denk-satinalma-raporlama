/**
 * Ayarlar · Kod sözlüğü (mesaj5 ayarlar-sozluk-ve-veri-yetkisi). ERP kodu → ekranda görünen Türkçe ad.
 * Hangi alanın sözlüğü olacağı KULLANICIDAN gelir (alan listesi sunucunun metin alanlarıdır, koda sabit değil).
 * Kod değişmez, yalnız adlandırılır; "veride yok" kod silinmez; etiketsiz kod uydurulmaz, gizlenmez.
 * Sunucu: GET/POST/DELETE /api/settings/sozluk (yazma yalnız yönetici).
 * Tur 53 P4 (Mesaj 38 kararı 5): koda ad vermenin TEK yeri — "Kullanıcı kodu" alanı (eski Kişi eşleme › Kullanıcı
 * kodları) burada bir alan seçeneği: tanim/KullaniciKodlari.tsx. Bölüm adı çerçevede (AyarFrame h1); iç başlık yok.
 */
import { useMemo, useState } from 'react'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import { Button, Card, EmptyState, Field, MQ_PHONE, NoticeCard, Segmented, Select, StatusBadge, TextInput, fmtInt, useMedia } from '../../ui'
import { TelefonAraci } from '../../ui/PageFrame'
import { QueryBlock, ResultNote } from '../yonetim/durum'
import { FiltreliDataTable } from '../satinalma/tabloFiltreBag'
import { arr, bool, num, obj, str, useSend } from '../yonetim/istek'
import { KullaniciKodlari, useKullaniciKoduEtiketi } from './tanim/KullaniciKodlari'

/** Sözlük alanlarıyla çakışmaz: sunucu alan adı `@` ile başlamaz (metin sütun adları). */
export const KULLANICI_KODU_ALANI = '@kullanici_kodu'

export interface SozlukKaydi {
  code: string
  label: string
  count: number
  inData: boolean
}
export interface SozlukAlani {
  field: string
  label: string
  entries: SozlukKaydi[]
  unlabeled: { code: string; count: number }[]
  unlabeledCount: number
}
export interface SozlukVerisi {
  fields: SozlukAlani[]
  available: { field: string; label: string }[]
}

export function parseSozluk(raw: unknown): SozlukVerisi {
  const o = obj(raw)
  const fields = arr(o?.fields).flatMap((f) => {
    const x = obj(f)
    const field = str(x?.field)
    if (!x || !field) return []
    const entries = arr(x.entries).flatMap((e) => {
      const y = obj(e)
      const code = str(y?.code)
      const label = str(y?.label)
      return y && code !== null && label !== null ? [{ code, label, count: num(y.count) ?? 0, inData: bool(y.in_data) === true }] : []
    })
    const unlabeled = arr(x.unlabeled).flatMap((e) => {
      const y = obj(e)
      const code = str(y?.code)
      return y && code !== null ? [{ code, count: num(y.count) ?? 0 }] : []
    })
    return [{ field, label: str(x.label) ?? field, entries, unlabeled, unlabeledCount: num(x.unlabeled_count) ?? unlabeled.length }]
  })
  const available = arr(o?.available_fields).flatMap((f) => {
    const x = obj(f)
    const field = str(x?.field)
    return x && field ? [{ field, label: str(x.label) ?? field }] : []
  })
  return { fields, available }
}

/** "3 kod · 1 etiketsiz" */
export function alanOzeti(a: SozlukAlani): string {
  return `${fmtInt(a.entries.length)} kod${a.unlabeledCount ? ` · ${fmtInt(a.unlabeledCount)} etiketsiz` : ''}`
}

export function KodSozluguBolumu() {
  const q = useApiGet('/api/settings/sozluk')
  const veri = useMemo(() => parseSozluk(q.data), [q.data])
  const send = useSend()
  const [secili, setSecili] = useState<string | null>(null)
  const telefon = useMedia(MQ_PHONE)
  const [form, setForm] = useState<{ field: string; code: string; label: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  const kkEtiket = useKullaniciKoduEtiketi()
  const kkSecili = secili === KULLANICI_KODU_ALANI
  const alan = kkSecili ? null : (veri.fields.find((f) => f.field === secili) ?? veri.fields[0] ?? null)
  const alanSecici = [...veri.fields.map((f) => ({ value: f.field, label: `${f.label} · ${alanOzeti(f)}` })), { value: KULLANICI_KODU_ALANI, label: kkEtiket }]
  const refresh = ['/api/settings/sozluk' as const, '/api/filters/values' as const, '/api/filters/count' as const, '/api/auth/veri-yetkisi/alanlar' as const]

  async function kaydet() {
    if (!form) return
    setBusy(true)
    setNote(null)
    try {
      await send('POST', '/api/settings/sozluk', { body: form }, refresh)
      setNote({ ok: true, text: `${form.code} → “${form.label.trim()}” kaydedildi` })
      setSecili(form.field)
      setForm(null)
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  async function sil(field: string, code: string) {
    setBusy(true)
    setNote(null)
    try {
      await send('POST', '/api/settings/sozluk/sil', { body: { field, code } }, refresh)
      setNote({ ok: true, text: `${code} etiketi kaldırıldı — yeniden ham kodla görünür` })
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  const alanSecenekleri = veri.available.map((a) => ({ value: a.field, label: a.label }))

  // Tur 86-g: telefonda açıklama ve "Kod ekle" şeridin ⋯ alt sayfasında; başka genişlikte yerinde.
  // Tur 88-A: masaüstünde alan sekmeleriyle aynı satırda (ayrı satır açmaz, tablo ilk ekrana yaklaşır)
  const arac = (
    <TelefonAraci className="dui-ayar-tanim-arac">
      <span className="dui-card__sub">ERP kodu → ekranda görünen Türkçe ad</span>
      {!kkSecili && (
        <Button variant="primary" icon="tag" onClick={() => setForm({ field: alan?.field ?? veri.available[0]?.field ?? 'evrak_tipi', code: '', label: '' })}>
          Kod ekle
        </Button>
      )}
    </TelefonAraci>
  )

  return (
    <div className="dui-stack">
      {note && <ResultNote ok={note.ok}>{note.text}</ResultNote>}
      {form && !kkSecili && (
        <Card title="Sözlük kaydı" right={<Button variant="ghost" icon="x" label="Formu kapat" onClick={() => setForm(null)} />}>
          <div className="dui-stack">
            <Field label="Alan" hint="Metin alanları; tedarikçi ve kategori zaten adla görünür.">
              <Select aria-label="Alan" value={form.field} options={alanSecenekleri} onChange={(e) => setForm({ ...form, field: e.target.value })} />
            </Field>
            <Field label="Kod" hint="Verideki ham değer — değişmez, yalnız adlandırılır.">
              <TextInput className="dui-num" value={form.code} maxLength={200} onChange={(e) => setForm({ ...form, code: e.target.value })} />
            </Field>
            <Field label="Türkçe etiket">
              <TextInput value={form.label} maxLength={120} onChange={(e) => setForm({ ...form, label: e.target.value })} />
            </Field>
            <span>
              <Button variant="primary" disabled={busy || !form.code.trim() || !form.label.trim()} onClick={() => void kaydet()}>
                {busy ? 'Kaydediliyor…' : 'Kaydet'}
              </Button>
            </span>
          </div>
        </Card>
      )}
      <QueryBlock query={q} what="Kod sözlüğü">
        {() => (
          <>
            <div className="dui-ayar-tanim-arac">
              <Segmented label="Sözlük alanı" value={kkSecili ? KULLANICI_KODU_ALANI : (alan?.field ?? '')} options={alanSecici} onChange={setSecili} />
              {arac}
            </div>
            {kkSecili ? (
              <KullaniciKodlari />
            ) : veri.fields.length === 0 || !alan ? (
              <EmptyState kind="veri-yok" title="Sözlükte kayıt yok">
                Kodlar süzgeçte ve tablolarda ham hâliyle görünür. “Kod ekle” ile bir alanın kodlarını adlandırın.
              </EmptyState>
            ) : (
            <>
              {/* Tur 88-A: başlık seçili sekmeyi tekrar ederdi; telefonda sekme Filtre'de olduğundan başlık orada kalır */}
              <Card title={telefon ? alan.label : undefined} sub={telefon ? alanOzeti(alan) : undefined}>
                <FiltreliDataTable
                  tablo={`sozluk_${alan.field}`}
                  label={`${alan.label} sözlüğü`}
                  rows={[
                    ...alan.entries.map((e) => ({ code: e.code, label: e.label as string | null, count: e.count, durum: e.inData ? 'kullanımda' : 'veride yok', adsiz: false })),
                    // Tur 38: veriden gelen adsız kodlar tabloda hazır — yalnız ad yazılır (firma, sipariş tipi her zaman)
                    ...alan.unlabeled.map((u) => ({ code: u.code, label: null, count: u.count, durum: 'adsız', adsiz: true })),
                  ]}
                  rowKey={(r) => (r.adsiz ? `adsiz-${r.code}` : r.code)}
                  filtrelenmez={['islem']}
                  fit
                  sayfaBoyu={20}
                  columns={[
                    { key: 'kod', header: 'Kod', text: (r) => r.code, mono: true, width: 'minmax(120px, 1fr)', cell: (r) => r.code },
                    // Tur 88-D: adsız kodda boş etiket "—" yazmaz — durum rozeti ("adsız") tek gösterimdir (telefon kartında ikisi
                    // yan yanaydı); alanda hiç adlı kod yoksa sütun tümüyle boştur → gösterilmez (bilgi "adsız" rozetinde)
                    ...(alan.entries.length > 0
                      ? [{ key: 'etiket', header: 'Türkçe etiket', text: (r: { label: string | null }) => r.label ?? '', width: 'minmax(160px, 2fr)', cell: (r: { label: string | null; adsiz: boolean }) => r.label ?? (r.adsiz ? null : '—') }]
                      : []),
                    // Tur 88-D: sayı sütunu başlığı kadar (sağa hizalı başlığın solunda boş sütun görünüyordu)
                    { key: 'kayit', header: 'Verideki kayıt', sortValue: (r) => r.count, tur: 'sayi', width: '136px', cell: (r) => fmtInt(r.count) },
                    {
                      key: 'durum',
                      header: 'Durum',
                      text: (r) => r.durum,
                      cell: (r) =>
                        r.adsiz ? <StatusBadge kind="kismi">adsız</StatusBadge> : r.durum === 'kullanımda' ? <StatusBadge kind="normal">kullanımda</StatusBadge> : <StatusBadge kind="bos">veride yok</StatusBadge>,
                    },
                    {
                      key: 'islem',
                      header: 'İşlemler',
                      cell: (r) =>
                        r.adsiz ? (
                          <Button variant="ghost" icon="tag" onClick={() => setForm({ field: alan.field, code: r.code, label: '' })}>
                            Ad yaz
                          </Button>
                        ) : (
                          <>
                            <Button variant="ghost" onClick={() => setForm({ field: alan.field, code: r.code, label: r.label ?? '' })}>
                              Düzenle
                            </Button>
                            <Button variant="ghost" disabled={busy} onClick={() => void sil(alan.field, r.code)}>
                              Kaldır
                            </Button>
                          </>
                        ),
                    },
                  ]}
                />
              </Card>
              {alan.unlabeled.length > 0 && (
                <NoticeCard kind="kismi" title={`${alan.label} alanında ${fmtInt(alan.unlabeledCount)} etiketsiz kod`}>
                  <span className="dui-stack">
                    <span>
                      Tabloda “adsız” satırlar: “Ad yaz” ile adlandırın. Adsız kod her yerde ham kodla görünür; ad verilince
                      tablolar, grafikler, Excel ve arama adı gösterir (kod ayrıca korunur). Kod uydurulmaz, gizlenmez.
                    </span>
                    {alan.unlabeledCount > alan.unlabeled.length && (
                      <span>İlk {fmtInt(alan.unlabeled.length)} kod listelendi (en çok kullanılan önce).</span>
                    )}
                  </span>
                </NoticeCard>
              )}
              <dl className="dui-kv">
                <dt>Kodlar veridir</dt>
                <dd>Sözlük kodu değiştirmez, yalnız adlandırır. Yeni içeri aktarmada yeni kod gelirse “etiketsiz” uyarısı çıkar.</dd>
                <dt>Sayılar canlı</dt>
                <dd>“Verideki kayıt” sipariş sayısıdır; 0 olan kod silinmez, “veride yok” yazar.</dd>
              </dl>
            </>
            )}
          </>
        )}
      </QueryBlock>
    </div>
  )
}
