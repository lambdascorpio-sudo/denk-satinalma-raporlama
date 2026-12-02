/**
 * Ayarlar · Yedekler (mesaj3 ayarlar-yedekler): liste, elle yedek, geri yükleme. Geri yükleme ONAY DİYALOĞU zorunlu:
 * odak "Vazgeç"te başlar, "anladım" işaretlenmeden "Yedeğe dön" açılmaz.
 * Diyalogdaki maddeler sunucunun sözleşmesinden (settings_.py restore_backup): önce "geri-dönüş-öncesi" yedeği alınır,
 * yalnız veri tabloları döner; kullanıcılar, oturumlar ve denetim kaydı korunur.
 * Tur 18E3 — en yeni yedek de GERİ YÜKLENİR: kapalı olmasının kodda/geçmişte gerekçesi yoktu (Tur 4 tasarım kopyası;
 * sunucu `restore_backup` en yeniyi engellemez, önce "geri-dönüş-öncesi" yedeği alır). Son içe aktarmayı geri almanın yolu.
 * Tur 18A — silme: tekli + çoklu seçim; en yeni yedek seçilemez/silinemez (sunucu da 409 verir). Onayda adet + toplam boyut;
 * "geri al"ı silinecek yedeğe bağlı yükleme varsa (liste `bagli_yuklemeler`) uyarı + "anladım" işareti olmadan düğme kapalı.
 */
import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'
import { useApiGet } from '../../api/query'
import { errorText } from '../../components/ErrorBox'
import { Button, Card, Checkbox, Dialog, DialogPoint, EmptyState, Field, Icon, Num, Select, SelectionBar, StatusBadge, fmtInt } from '../../ui'
import { QueryBlock, ResultNote } from '../yonetim/durum'
import { FiltreliDataTable } from '../satinalma/tabloFiltreBag'
import { arr, fmtBytes, fmtTs, num, obj, str, useInvalidateData, useSend } from '../yonetim/istek'
import { TehlikeBolgesi, TehlikeOnay, type TehlikeSayim } from './bakim/TehlikeBolgesi'

/** "Geri al"ı bu yedeğe bağlı yükleme (sunucu: settings_._bagli_yuklemeler). */
export interface BagliYukleme {
  runId: number
  kaynak: string | null
  /** geri_alinamaz: yüklemenin kendi öncesi yedeği · kismi: sonraki yüklemenin öncesi (sonradan değişen ölçülemez) */
  etki: 'geri_alinamaz' | 'kismi'
}

export interface Yedek {
  name: string
  createdAt: string | null
  reason: string | null
  size: number | null
  bagli: BagliYukleme[]
}

function parseBagli(raw: unknown): BagliYukleme[] {
  return arr(raw).flatMap((r) => {
    const o = obj(r)
    const runId = num(o?.run_id)
    const etki = str(o?.etki)
    return o && runId !== null && (etki === 'geri_alinamaz' || etki === 'kismi')
      ? [{ runId, kaynak: str(o.kaynak_ad) ?? str(o.data_type), etki }]
      : []
  })
}

export function parseBackups(raw: unknown): Yedek[] {
  return arr(raw).flatMap((r) => {
    const o = obj(r)
    const name = str(o?.name)
    return o && name
      ? [{ name, createdAt: str(o.created_at), reason: str(o.reason), size: num(o.size), bagli: parseBagli(o.bagli_yuklemeler) }]
      : []
  })
}

const yuklemeAdi = (b: BagliYukleme) => `#${b.runId}${b.kaynak ? ` (${b.kaynak})` : ''}`

/** Silme onayının özeti (saf): adet, toplam boyut (bilinmeyen boyut toplama girmez, ayrıca sayılır), bağlı yüklemeler. */
export function silmeOzeti(secilen: Yedek[]) {
  const bilinen = secilen.filter((b) => b.size !== null)
  const bagli = secilen.flatMap((b) => b.bagli)
  const tekil = (etki: BagliYukleme['etki']) => [...new Map(bagli.filter((b) => b.etki === etki).map((b) => [b.runId, b])).values()]
  return {
    adet: secilen.length,
    toplam: bilinen.reduce((s, b) => s + (b.size ?? 0), 0),
    boyutsuz: secilen.length - bilinen.length,
    geriAlinamaz: tekil('geri_alinamaz'),
    kismi: tekil('kismi'),
  }
}

export function YedeklerBolumu() {
  const q = useApiGet('/api/settings/backups')
  const send = useSend()
  const invalidate = useInvalidateData()
  const list = useMemo(() => parseBackups(q.data), [q.data])
  const total = list.reduce((s, b) => s + (b.size ?? 0), 0)
  const [hedef, setHedef] = useState<Yedek | null>(null)
  const [anladim, setAnladim] = useState(false)
  const [onay, setOnay] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  const [secili, setSecili] = useState<Set<string>>(new Set())
  const [silinecek, setSilinecek] = useState<Yedek[] | null>(null)
  const [silAnladim, setSilAnladim] = useState(false)
  const enYeni = list[0]?.name ?? null
  // tablo filtresi açıksa görünen yedekler (gizli satır seçilmez, silinmez)
  const [suzulen, setSuzulen] = useState<Set<string> | null>(null)
  const gorunur = (b: Yedek) => suzulen === null || suzulen.has(b.name)
  // seçim listede kalan, görünen ve en yeni OLMAYAN yedeklerle sınırlı (liste tazelenince silinen ad seçimde kalmaz)
  const secilen = list.filter((b) => b.name !== enYeni && secili.has(b.name) && gorunur(b))
  const secilebilir = list.filter((b) => b.name !== enYeni && gorunur(b))
  const ozet = silmeOzeti(silinecek ?? [])
  // Veri yönetimi sonucundan "Bu yedekten geri dön": ?yedek=<ad> ile gelinirse onay diyaloğu o yedekle açılır
  const [sp, setSp] = useSearchParams()
  const istenen = sp.get('yedek')
  const acik = hedef ?? (istenen ? (list.find((b) => b.name === istenen) ?? null) : null)
  // Mesaj 38: geri yükleme Tehlikeli işlemler bölgesinde. "Sayım" = sunucudaki yedek kaydı (ad, zaman, boyut) taze
  // okunmuş olmalı: liste okunamadıysa ya da yedek listede yoksa düğme kapalı. Satır sayımı ucu YOK (rapora yazıldı).
  const geriYukleSayim: TehlikeSayim = q.isFetching
    ? { durum: 'okunuyor' }
    : q.isError
      ? { durum: 'hata', neden: 'yedek listesi okunamadı' }
      : acik && list.some((b) => b.name === acik.name)
        ? {
            durum: 'tamam',
            metin: (
              <span>
                Sunucudaki kayıt: <Num>{acik.name}</Num> · {fmtBytes(acik.size) ?? 'boyut bilinmiyor'} · {fmtTs(acik.createdAt) ?? 'zaman bilinmiyor'}
              </span>
            ),
          }
        : { durum: 'hata', neden: 'yedek sunucudaki listede yok' }
  function sec1(b: Yedek) {
    setAnladim(false)
    setOnay('')
    setHedef(b)
  }
  const kapat = () => {
    setOnay('')
    setHedef(null)
    if (istenen) {
      const n = new URLSearchParams(sp)
      n.delete('yedek')
      setSp(n, { replace: true })
    }
  }

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.defaultPrevented || e.key !== 'Escape' || silinecek !== null || acik !== null || secili.size === 0) return
      e.preventDefault()
      setSecili(new Set())
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [secili, silinecek, acik])

  function silmeyiAc(y: Yedek[]) {
    setSilAnladim(false)
    setSilinecek(y)
  }

  function sec(name: string, on: boolean) {
    setSecili((x) => {
      const n = new Set(x)
      if (on) n.add(name)
      else n.delete(name)
      return n
    })
  }

  async function sil(y: Yedek[]) {
    setBusy('sil')
    setNote(null)
    try {
      const tek = y.length === 1 ? y[0] : undefined
      const out = obj(
        tek
          ? await send('DELETE', '/api/settings/backups/{name}', { path: { name: tek.name } }, ['/api/settings/backups'])
          : await send('DELETE', '/api/settings/backups', { body: { adlar: y.map((b) => b.name) } }, ['/api/settings/backups']),
      )
      const silinen = arr(out?.silinen).flatMap((x) => (typeof x === 'string' ? [x] : []))
      const hata = arr(out?.silinemeyen).length
      const uyari = str(out?.uyari)
      setSecili((x) => new Set([...x].filter((n) => !silinen.includes(n))))
      setNote({
        ok: hata === 0,
        text:
          `${fmtInt(num(out?.adet) ?? silinen.length)} yedek silindi · ${fmtBytes(out?.bosalan_bayt) ?? '—'} boşaldı.` +
          (hata ? ` ${fmtInt(hata)} yedek silinemedi (dosya kullanımda olabilir).` : '') +
          (uyari ? ` ${uyari}` : ''),
      })
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
    } finally {
      setSilinecek(null)
      setBusy(null)
    }
  }

  async function yedekAl() {
    setBusy('al')
    setNote(null)
    try {
      const out = obj(await send('POST', '/api/settings/backups', {}, ['/api/settings/backups']))
      setNote({ ok: true, text: `Yedek alındı: ${str(out?.name) ?? ''}` })
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
    } finally {
      setBusy(null)
    }
  }

  async function geriDon(y: Yedek) {
    setBusy('don')
    setNote(null)
    try {
      const out = obj(await send('POST', '/api/settings/backups/{name}/restore', { path: { name: y.name } }, ['/api/settings/backups']))
      void invalidate() // veri tabloları döndü: bütün ekranların önbelleği bayat
      const once = str(obj(out?.pre_restore_backup)?.name)
      setNote({ ok: true, text: `Yedeğe dönüldü (${fmtTs(y.createdAt) ?? y.name}).${once ? ` Önceki durum “${once}” olarak yedeklendi.` : ''}` })
      kapat()
    } catch (e) {
      setNote({ ok: false, text: errorText(e) })
      kapat()
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="dui-stack">
      <div className="dui-ayar-veri-ust">
        <span className="dui-card__sub">{q.data ? `${fmtInt(list.length)} yedek · ${fmtBytes(total) ?? '—'} · eski yedekler saklama kuralıyla silinir` : ''}</span>
        <Button variant="primary" icon="database" disabled={busy !== null} onClick={() => void yedekAl()}>
          {busy === 'al' ? 'Yedek alınıyor…' : 'Şimdi yedek al'}
        </Button>
      </div>
      <div className="dui-grid-3">
        <Card title={<><Icon name="info" /> Her içeri aktarmadan önce</>} gap="tight">
          <span>Otomatik yedek alınır; hatalı dosya tek adımda geri alınır.</span>
        </Card>
        <Card title={<><Icon name="info" /> Yedek neyi içerir</>} gap="tight">
          <span>Veri tabloları: siparişler, kalemler, teklifler, talepler, kategoriler ve atamalar.</span>
        </Card>
        <Card title={<><Icon name="info" /> Neyi içermez</>} gap="tight">
          <span>Kullanıcılar, oturumlar ve denetim kaydı; bunlar geri yüklemede değişmez.</span>
        </Card>
      </div>
      {note && <ResultNote ok={note.ok}>{note.text}</ResultNote>}
      <QueryBlock query={q} what="Yedekler">
        {() =>
          list.length === 0 ? (
            <EmptyState kind="veri-yok" title="Henüz yedek yok">
              İlk içeri aktarmada otomatik alınır; “Şimdi yedek al” ile elle de alınabilir.
            </EmptyState>
          ) : (
            <div>
              {/* Tur 61-A: "tümünü seç" ortak tablonun başlık hücresinde değil, tablonun hemen üstünde (DataTable başlığı metin) */}
              <div className="dui-toolbar">
                <Checkbox
                  label="Silinebilir yedeklerin tümünü seç"
                  checked={secilebilir.length > 0 && secilen.length === secilebilir.length}
                  disabled={secilebilir.length === 0 || busy !== null}
                  onChange={(e) => setSecili(e.target.checked ? new Set(secilebilir.map((b) => b.name)) : new Set())}
                />
              </div>
              <FiltreliDataTable
                tablo="yedekler"
                label="Yedekler"
                rows={list}
                rowKey={(b) => b.name}
                filtrelenmez={['sec', 'eylem']}
                fit
                sayfaBoyu={20}
                onSuz={(rows) => setSuzulen(rows ? new Set(rows.map((b) => b.name)) : null)}
                columns={[
                  {
                    key: 'sec',
                    header: 'Seç',
                    cell: (b) => (
                      <Checkbox
                        label={<span className="dui-sr">{b.name === enYeni ? `${b.name}: en yeni yedek, seçilemez` : `${b.name} seç`}</span>}
                        checked={b.name !== enYeni && secili.has(b.name)}
                        disabled={b.name === enYeni || busy !== null}
                        onChange={(e) => sec(b.name, e.target.checked)}
                      />
                    ),
                  },
                  { key: 'tarih', header: 'Tarih', sortValue: (b) => b.createdAt, cell: (b) => <Num>{fmtTs(b.createdAt) ?? '—'}</Num> },
                  { key: 'sebep', header: 'Sebep', text: (b) => b.reason ?? '', cell: (b) => b.reason ?? <StatusBadge kind="veri-yok" /> },
                  {
                    key: 'boyut',
                    header: 'Boyut',
                    tur: 'sayi',
                    sortValue: (b) => b.size,
                    cell: (b) => <Num>{fmtBytes(b.size) ?? '—'}</Num>,
                  },
                  { key: 'dosya', header: 'Dosya', text: (b) => b.name, cell: (b) => <Num className="dui-card__sub">{b.name}</Num> },
                  {
                    key: 'eylem',
                    header: 'Eylem',
                    tur: 'durum',
                    // Tur 61-E1: "en yeni" + Geri yükle + sil tek satıra sığar; durum türünün 144 px'inde sarıp alttaki
                    // satırın üstüne taşıyor, sil düğmesi alttaki satırın altında kalıp tıklanamıyordu (e2e crud › yedek)
                    width: '220px',
                    cell: (b) => (
                      // Tur 18E3: en yeni yedek de geri yüklenir (son içe aktarmayı geri almanın yolu); yalnız silinemez
                      <span className="dui-toolbar">
                        {b.name === enYeni && <span className="dui-card__sub">en yeni</span>}
                        <Button
                          icon="clock"
                          disabled={busy !== null}
                          onClick={() => sec1(b)}
                        >
                          Geri yükle
                        </Button>
                        {b.name !== enYeni && (
                          <Button icon="circle-x" variant="ghost" label={`${b.name}: sil`} disabled={busy !== null} onClick={() => silmeyiAc([b])} />
                        )}
                      </span>
                    ),
                  },
                ]}
              />
              <SelectionBar
                count={secilen.length}
                unit="yedek"
                summary={`Toplam ${fmtBytes(silmeOzeti(secilen).toplam) ?? '—'}`}
                actions={[
                  {
                    key: 'sil',
                    label: 'Seçilenleri sil',
                    icon: 'circle-x',
                    enabled: busy === null,
                    reason: busy !== null ? 'İşlem sürüyor' : undefined,
                    onClick: () => silmeyiAc(secilen),
                    testId: 'yedek-toplu-sil',
                  },
                ]}
                onClear={() => setSecili(new Set())}
                emptyHint="Silmek için yedek seçin · en yeni yedek geri dönüş noktası olarak kalır, seçilemez"
              />
            </div>
          )
        }
      </QueryBlock>
      <TehlikeBolgesi aciklama="Yedekten geri yükleme: seç → sunucudaki kaydı okunur → yedeğin adını yaz → önce otomatik yedek, sonra geri dönüş.">
        <div className="dui-ayar-veri-geri-yukle" data-testid="yedek-geri-yukle">
          <Field label="Geri yüklenecek yedek">
            <Select
              value={acik?.name ?? ''}
              onChange={(e) => {
                const y = list.find((b) => b.name === e.target.value) ?? null
                if (y) sec1(y)
                else kapat()
              }}
              options={[{ value: '', label: 'Yedek seçin' }, ...list.map((b) => ({ value: b.name, label: `${fmtTs(b.createdAt) ?? b.name}${b.reason ? ` · ${b.reason}` : ''}` }))]}
            />
          </Field>
          {acik && (
            <>
              <strong>{`${fmtTs(acik.createdAt) ?? acik.name} yedeğine dönülsün mü?`}</strong>
              <DialogPoint icon="arrow-right">
                <strong>Veri tabloları bu yedeğe döner.</strong> Kayıt sayılarının önce/sonra karşılaştırmasını sunucu bu ekrana vermiyor.
              </DialogPoint>
              <DialogPoint icon="circle-x" tone="uyari">
                <strong>Bu yedekten sonra yapılan içeri aktarmalar geri alınır.</strong>
              </DialogPoint>
              <DialogPoint icon="circle-x" tone="uyari">
                <strong>Kayıtlı listeler de yedekteki hâline döner.</strong> Yedekten sonra açılan liste ve listeye eklenen kayıt geri alınır.
              </DialogPoint>
              <DialogPoint icon="check" tone="iyi">
                <strong>Kullanıcılar, oturumlar ve denetim kaydı korunur.</strong> Kimse çıkış yapmaz.
              </DialogPoint>
              <TehlikeOnay
                sayim={geriYukleSayim}
                beklenen={acik.name}
                onay={onay}
                setOnay={setOnay}
                etiket="Onaylamak için yedeğin adını yazın"
                yedekNotu={<>Önce otomatik yedek alınır (“geri dönüş öncesi”); bu işlem de geri alınabilir.</>}
                ek={<Checkbox label="Sonra yapılan içeri aktarmaların geri alınacağını anladım" checked={anladim} onChange={(e) => setAnladim(e.target.checked)} />}
                ekGecerli={anladim}
                mesgul={busy !== null}
                dugmeIkon="clock"
                dugme={busy === 'don' ? 'Dönülüyor…' : 'Yedeğe dön'}
                onUygula={() => void geriDon(acik)}
                onVazgec={() => kapat()}
              />
            </>
          )}
        </div>
      </TehlikeBolgesi>
      <Dialog
        open={silinecek !== null}
        icon="circle-x"
        title={
          ozet.adet === 1
            ? `${fmtTs(silinecek?.[0]?.createdAt) ?? silinecek?.[0]?.name ?? ''} yedeği silinsin mi?`
            : `${fmtInt(ozet.adet)} yedek silinsin mi?`
        }
        sub={`${fmtInt(ozet.adet)} yedek · toplam ${fmtBytes(ozet.toplam) ?? '—'}${ozet.boyutsuz ? ` · ${fmtInt(ozet.boyutsuz)} yedeğin boyutu bilinmiyor` : ''}`}
        onClose={() => setSilinecek(null)}
        footerNote="Odak “Vazgeç”te başlar"
        actions={
          <>
            <Button data-autofocus onClick={() => setSilinecek(null)}>
              Vazgeç
            </Button>
            <Button
              icon="circle-x"
              disabled={busy !== null || (ozet.geriAlinamaz.length > 0 && !silAnladim)}
              onClick={() => silinecek && void sil(silinecek)}
            >
              {busy === 'sil' ? 'Siliniyor…' : ozet.adet === 1 ? 'Yedeği sil' : `${fmtInt(ozet.adet)} yedeği sil`}
            </Button>
          </>
        }
      >
        <DialogPoint icon="circle-x" tone="uyari">
          <strong>Silinen yedeğe bir daha dönülemez.</strong> Dosya diskten kaldırılır; bu işlem geri alınamaz.
        </DialogPoint>
        {ozet.geriAlinamaz.length > 0 && (
          <DialogPoint icon="triangle-alert" tone="uyari">
            <strong>Şu yüklemeler artık geri alınamaz:</strong> {ozet.geriAlinamaz.map(yuklemeAdi).join(', ')}.
          </DialogPoint>
        )}
        {ozet.kismi.length > 0 && (
          <DialogPoint icon="info">
            <strong>Şu yüklemelerin geri alınmasında</strong> sonradan değişen satırlar ölçülemez: {ozet.kismi.map(yuklemeAdi).join(', ')}.
          </DialogPoint>
        )}
        <DialogPoint icon="check" tone="iyi">
          <strong>En yeni yedek korunur</strong>; geri dönüş noktası kalır. Veri tablolarına dokunulmaz.
        </DialogPoint>
        {ozet.geriAlinamaz.length > 0 && (
          <Checkbox
            label="Bu yüklemelerin artık geri alınamayacağını anladım"
            checked={silAnladim}
            onChange={(e) => setSilAnladim(e.target.checked)}
          />
        )}
      </Dialog>
    </div>
  )
}
