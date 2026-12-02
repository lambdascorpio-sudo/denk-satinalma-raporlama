import { useMemo, useState, type ReactNode } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { useApiGet } from '../api/query'
import { apiSend, SendError } from '../pages/yonetim/istek'
import { Button, Checkbox, Dialog, Field, TextInput, ViewMenuBody, type ViewItem } from '../ui'
import { parsePositiveInt, parseYear } from './filters'
import { readSuzgecler, yazSuzgecler } from './suzgec'

/**
 * Kayıtlı görünümler (mesaj6 kayitli-gorunum): görünüm = adresin adlandırılmış hâli (firma · yıl · alan
 * süzgeçleri · sekme). Paylaşılan görünüm alıcının KENDİ yetkisiyle açılır (sunucu yetki taşımaz).
 * Açık görünüm adreste `gorunum=<id>`; adres görünümün durumundan farklıysa turuncu nokta + "Üzerine kaydet".
 */
export interface GorunumDurumu {
  firma: number | null
  yil: number | null
  f: string[]
  sekme: string | null
}

export interface Gorunum {
  id: number
  name: string
  screen: string
  state: GorunumDurumu
  shared: boolean
  owner: string
  mine: boolean
  /** alıcının yetkisi dışında ya da bulunamadığı için ayıklanan süzgeç sayısı (sunucu) */
  dropped: number
  warnings: string[]
  /** Tur 46-D (Mesaj 34 karar 12): sistem görünümü "Benim verilerim" — sabit, listede ilk, düzenlenmez/silinmez.
   * Sunucu yalnız `?sistem=1` ve kişi izniyle verir; durumu açanın satınalmacı adlarına çözülmüş gelir. */
  system: boolean
}

const SEKME = /^[a-z0-9_-]{1,40}$/

export function ekranVeSekme(pathname: string): { ekran: string; sekme: string | null } {
  const parts = pathname.split('/').filter(Boolean)
  const ekran = parts[0] && /^[a-z0-9-]{1,40}$/.test(parts[0]) ? parts[0] : 'ozet'
  const sekme = parts[1] && SEKME.test(parts[1]) ? parts[1] : null
  return { ekran, sekme }
}

function durumOku(v: unknown): GorunumDurumu {
  const o = (v && typeof v === 'object' ? v : {}) as Record<string, unknown>
  return {
    firma: typeof o.firma === 'number' ? o.firma : null,
    yil: typeof o.yil === 'number' ? o.yil : null,
    f: Array.isArray(o.f) ? o.f.filter((x): x is string => typeof x === 'string') : [],
    sekme: typeof o.sekme === 'string' && SEKME.test(o.sekme) ? o.sekme : null,
  }
}

export function parseViews(raw: unknown): Gorunum[] {
  if (!Array.isArray(raw)) return []
  const out: Gorunum[] = []
  for (const r of raw) {
    if (!r || typeof r !== 'object') continue
    const o = r as Record<string, unknown>
    if (typeof o.id !== 'number' || typeof o.name !== 'string' || typeof o.screen !== 'string') continue
    out.push({
      id: o.id,
      name: o.name,
      screen: o.screen,
      state: durumOku(o.state),
      shared: o.shared === true,
      owner: typeof o.owner === 'string' ? o.owner : '',
      mine: o.mine === true,
      dropped: typeof o.dropped === 'number' ? o.dropped : 0,
      warnings: Array.isArray(o.warnings) ? o.warnings.filter((w): w is string => typeof w === 'string') : [],
      system: o.system === true,
    })
  }
  // sistem görünümü her zaman ilk (sunucu da öyle verir; istemci sırayı ayrıca garanti eder)
  return [...out.filter((g) => g.system), ...out.filter((g) => !g.system)]
}

/** Karşılaştırma için kanonik biçim: f sırası önemsiz (alanlar arası VE). */
export function durumAnahtari(d: GorunumDurumu): string {
  return JSON.stringify([d.firma, d.yil, [...d.f].sort(), d.sekme])
}

export function durumAdresi(d: GorunumDurumu, id: number | null): string {
  const q = new URLSearchParams()
  if (d.firma !== null) q.set('firma', String(d.firma))
  if (d.yil !== null) q.set('yil', String(d.yil))
  for (const f of d.f) q.append('f', f)
  if (id !== null) q.set('gorunum', String(id))
  const s = q.toString()
  return s ? `?${s}` : ''
}

/** "Yıl, Evrak tipi" — görünümün neyi taşıdığı (menü alt satırı). */
export function durumOzeti(d: GorunumDurumu): string {
  const p: string[] = []
  if (d.firma !== null) p.push('Firma')
  if (d.yil !== null) p.push('Yıl')
  const { secimler } = readSuzgecler(d.f)
  if (secimler.length) p.push(`${secimler.length} süzgeç`)
  if (d.sekme) p.push(`sekme: ${d.sekme}`)
  return p.length ? p.join(', ') : 'süzgeçsiz'
}

type Pencere = null | { tur: 'kaydet' } | { tur: 'adlandir'; g: Gorunum } | { tur: 'sil'; g: Gorunum }

/**
 * Tur 6 H6: görünümler çubukta ayrı düğme değil, "⋯" (daha fazla) menüsünün alt menüsü. Kanca menü gövdesini
 * (`govde`), açık görünümün adını/kirli hâlini ve menü dışında çizilen parçaları (`ekler`: bilgi şeridi, pencereler) verir.
 */
export interface GorunumlerKancasi {
  ad: string | null
  kirli: boolean
  /** menü açılınca liste istenir */
  ac: () => void
  govde: (kapat: () => void) => ReactNode
  ekler: ReactNode
}

export function useGorunumler(): GorunumlerKancasi {
  const [sp] = useSearchParams()
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const { ekran, sekme } = ekranVeSekme(pathname)
  const aktifId = parsePositiveInt(sp.get('gorunum'))
  const [acik, setAcik] = useState(false)
  const [pencere, setPencere] = useState<Pencere>(null)
  const [ad, setAd] = useState('')
  const [paylas, setPaylas] = useState(false)
  const [hata, setHata] = useState<string | null>(null)
  const [mesgul, setMesgul] = useState(false)
  const [bilgi, setBilgi] = useState<string | null>(null)

  const q = useApiGet('/api/views', { query: { screen: ekran, sistem: true } }, { enabled: acik || aktifId !== null })
  const liste = useMemo(() => parseViews(q.data), [q.data])
  const aktif = aktifId !== null ? (liste.find((g) => g.id === aktifId) ?? null) : null

  const simdi: GorunumDurumu = {
    firma: parsePositiveInt(sp.get('firma')),
    yil: parseYear(sp.get('yil')),
    f: sp.getAll('f'),
    sekme,
  }
  const kirli = aktif !== null && durumAnahtari(aktif.state) !== durumAnahtari(simdi)

  function uygula(g: Gorunum) {
    // ayıklanan süzgeç (Ş1/Ş3): adres yalnız uygulanabilir kısmı taşır; neyin uygulanmadığı söylenir
    setBilgi(g.warnings.length ? g.warnings.join(' · ') : null)
    if (g.system) {
      // sistem görünümü kayıt değildir (id 0): bulunduğun ekran/firma/yıl kalır, yalnız Satınalmacı çipi kendi
      // adlarınla değişir (sıradan süzgeç, Benim verilerim bandı çıkar); ad tanımsızsa çip eklenmez, uyarı yazar
      const { secimler: yeniler } = readSuzgecler(g.state.f)
      const benim = yeniler.find((s) => s.alan === 'satinalmaci' && !s.op)
      const { secimler, bozuk } = readSuzgecler(simdi.f)
      const kalan = secimler.filter((s) => !(s.alan === 'satinalmaci' && !s.op))
      const next = yazSuzgecler(new URLSearchParams(sp), benim ? [benim, ...kalan] : kalan)
      for (const b of bozuk) next.append('f', b)
      next.delete('gorunum')
      const s = next.toString()
      navigate(`${pathname}${s ? `?${s}` : ''}`)
      return
    }
    const yol = `/${g.screen}${g.state.sekme ? `/${g.state.sekme}` : ''}`
    navigate(`${yol}${durumAdresi(g.state, g.id)}`)
  }

  async function yenile() {
    await qc.invalidateQueries({ queryKey: ['api', '/api/views'] })
  }

  async function calistir(fn: () => Promise<void>) {
    setMesgul(true)
    setHata(null)
    try {
      await fn()
      setPencere(null)
    } catch (e) {
      setHata(e instanceof SendError || e instanceof Error ? e.message : 'İşlem yapılamadı')
    } finally {
      setMesgul(false)
    }
  }

  async function kaydet() {
    await calistir(async () => {
      const r = (await apiSend('POST', '/api/views', { body: { name: ad, screen: ekran, state: simdi, shared: paylas } })) as { id?: unknown }
      await yenile()
      if (typeof r?.id === 'number') navigate(`${pathname}${durumAdresi(simdi, r.id)}`, { replace: true })
    })
  }

  async function uzerineKaydet() {
    if (!aktif) return
    await calistir(async () => {
      await apiSend('PUT', '/api/views/{view_id}', { path: { view_id: aktif.id }, body: { state: simdi } })
      await yenile()
    })
  }

  const items: ViewItem[] = liste.map((g) => ({
    id: String(g.id),
    name: g.name,
    meta: g.system
      ? `sistem · sabit${g.warnings.length ? ` · ${g.warnings.join(' · ')}` : ''}`
      : `${g.mine ? `benim${g.shared ? ' · paylaşıldı' : ''}` : `${g.owner} · paylaşıldı`} · ${durumOzeti(g.state)}${g.dropped ? ` · ${g.dropped} süzgeç uygulanmaz` : ''}`,
    active: !g.system && g.id === aktifId,
    // sistem görünümü sabittir: yeniden adlandır / sil YOK (sunucu da 403 verir)
    tools: g.mine && !g.system ? (
      <>
        <Button
          icon="tag"
          variant="ghost"
          label={`${g.name}: yeniden adlandır`}
          onClick={() => {
            setAd(g.name)
            setPaylas(g.shared)
            setHata(null)
            setPencere({ tur: 'adlandir', g })
          }}
        />
        <Button icon="x" variant="ghost" label={`${g.name}: sil`} onClick={() => { setHata(null); setPencere({ tur: 'sil', g }) }} />
      </>
    ) : undefined,
  }))

  const suzgecSayisi = readSuzgecler(simdi.f).secimler.length

  const govde = (kapat: () => void) => (
    <ViewMenuBody
      items={items}
      emptyText={q.isPending ? 'Yükleniyor…' : q.isError ? 'Görünümler alınamadı' : 'Bu ekranda kayıtlı görünüm yok.'}
      onSelect={(id) => {
        const g = liste.find((x) => String(x.id) === id)
        if (g) uygula(g)
        kapat()
      }}
      dirtyNote={kirli ? 'Kaydedilmemiş değişiklik: adres görünümden farklı' : undefined}
      actions={
        <>
          {kirli && aktif?.mine && (
            <Button variant="primary" onClick={() => void uzerineKaydet()} disabled={mesgul}>
              Üzerine kaydet
            </Button>
          )}
          {kirli && aktif && <Button onClick={() => uygula(aktif)}>Geri al</Button>}
          <Button
            icon="layers"
            onClick={() => {
              setAd('')
              setPaylas(false)
              setHata(null)
              setPencere({ tur: 'kaydet' })
            }}
          >
            {kirli ? 'Yeni görünüm olarak kaydet' : 'Bu süzgeçleri görünüm olarak kaydet'}
          </Button>
        </>
      }
    />
  )

  const ekler = (
    <>
      {bilgi && (
        <span role="status" className="dui-scope-strip dui-scope-strip--warn" data-testid="gorunum-bilgi">
          {bilgi}
          <Button variant="ghost" icon="x" label="Bilgiyi kapat" onClick={() => setBilgi(null)} />
        </span>
      )}

      <Dialog
        open={pencere?.tur === 'kaydet' || pencere?.tur === 'adlandir'}
        title={pencere?.tur === 'adlandir' ? 'Görünümü yeniden adlandır' : 'Görünümü kaydet'}
        icon="layers"
        onClose={() => setPencere(null)}
        footerNote={hata ? <span role="alert" className="dui-field__error">{hata}</span> : 'Görünüm yetki taşımaz: açan kişi yalnız kendi yetkisindeki kayıtları görür.'}
        actions={
          <>
            <Button onClick={() => setPencere(null)} data-autofocus="">
              Vazgeç
            </Button>
            <Button
              variant="primary"
              disabled={mesgul || !ad.trim()}
              onClick={() => {
                if (pencere?.tur === 'adlandir') {
                  const g = pencere.g
                  void calistir(async () => {
                    await apiSend('PUT', '/api/views/{view_id}', { path: { view_id: g.id }, body: { name: ad, shared: paylas } })
                    await yenile()
                  })
                } else void kaydet()
              }}
            >
              Kaydet
            </Button>
          </>
        }
      >
        <Field label="Ad">
          <TextInput value={ad} maxLength={80} onChange={(e) => setAd(e.target.value)} />
        </Field>
        {pencere?.tur === 'kaydet' && (
          <ul className="dui-facet__note" aria-label="Kaydedilenler">
            <li>Ekran: {ekran}{sekme ? ` · sekme: ${sekme}` : ''}</li>
            <li>Firma: {simdi.firma !== null ? `#${simdi.firma}` : 'tüm firmalar'}</li>
            <li>Yıl: {simdi.yil ?? 'tüm yıllar'}</li>
            <li>Süzgeç: {suzgecSayisi ? `${suzgecSayisi} alan` : 'yok'}</li>
          </ul>
        )}
        <Checkbox checked={paylas} onChange={(e) => setPaylas(e.target.checked)} label="Ekiple paylaş (alıcının yetkisiyle)" />
      </Dialog>

      <Dialog
        open={pencere?.tur === 'sil'}
        title="Görünümü sil"
        icon="x"
        onClose={() => setPencere(null)}
        footerNote={hata ? <span role="alert" className="dui-field__error">{hata}</span> : undefined}
        actions={
          <>
            <Button onClick={() => setPencere(null)} data-autofocus="">
              Vazgeç
            </Button>
            {/* Mesaj 40 kural B: Sil asla birincil değil — tehlikeli stil; Vazgeç odakta */}
            <Button
              className="dui-eylem--tehlikeli"
              icon="trash-2"
              disabled={mesgul}
              onClick={() => {
                if (pencere?.tur !== 'sil') return
                const g = pencere.g
                void calistir(async () => {
                  await apiSend('DELETE', '/api/views/{view_id}', { path: { view_id: g.id } })
                  await yenile()
                  if (g.id === aktifId) navigate(`${pathname}${durumAdresi(simdi, null)}`, { replace: true })
                })
              }}
            >
              Sil
            </Button>
          </>
        }
      >
        {pencere?.tur === 'sil' && <p>“{pencere.g.name}” silinir. Adresteki süzgeçler değişmez.</p>}
      </Dialog>
    </>
  )

  return { ad: aktif?.name ?? null, kirli, ac: () => setAcik(true), govde, ekler }
}
