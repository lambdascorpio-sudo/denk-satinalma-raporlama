import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router'
import type { components } from '../../api/schema'
import { useApiGet } from '../../api/query'
import { SON_ARAMA_ONEKI as SON_ANAHTAR, useMe, yerelSahipDenetle } from '../../auth/session'
import { errorCode, errorText } from '../../components/ErrorBox'
import { DRAWER_KINDS, useDrawerStack, type DrawerKind } from '../../drawer/drawerState'
import { filterSearch, useFilters } from '../../shell/filters'
import { Bilgi, Button, DismissChip, EmptyState, ErrorState, Icon, MQ_PHONE, PageFrame, Skeleton, TouchRow, fmtInt, useMedia, type IconName } from '../../ui'
import { FirmaYetkisiz, firmaYetkisizMi } from './FirmaYetkisi'

type AraYaniti = components['schemas']['AraYaniti']
type AraGrup = components['schemas']['AraGrup']
type AraSonuc = components['schemas']['AraSonuc']
type AraEtiket = components['schemas']['AraEtiket']

const EN_AZ = 2
const BEKLE_MS = 300
const ADET = 8
const SON_ADET = 8
/** `etiket: değer` biçimi (sunucunun ayrıştırıcısıyla aynı desen: etiket rakamla başlamaz, en çok 30 harf) */
const ETIKETLI = /^\s*([^:\d][^:]{0,29}?)\s*:\s?(.*)$/s

/** Tür → satır ikonu (Lucide). */
const TUR_IKON: Record<string, IconName> = {
  tedarikci: 'building',
  urun: 'tag',
  siparis: 'inbox',
  talep: 'clipboard-list',
  teklif: 'coins',
  firma: 'building',
  kisi: 'user',
  grup: 'layers',
  ekran: 'chart-column',
}

/** Arama katlaması (sunucunun services/arama.py `bitisik` kuralı): Türkçe/aksanlı harf ve büyük/küçük farkı yok,
 *  harf/rakam dışı her şey atılır. Yalnız etiket tanıma ve "en az 2 harf" denetimi içindir; eşleşme sunucudadır. */
export function bitisik(s: string): string {
  return s
    .replace(/[İIı]/g, 'i')
    .normalize('NFKD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/ß/g, 'ss')
    .replace(/[^\p{L}\p{N}]/gu, '')
}

export interface Terim {
  tur: string | null
  deger: string
}

/** Etiket yazımı → tür (yalnız sunucunun döndürdüğü etiket listesinden; istemcide ikinci liste YOK). */
export function etiketTuru(etiketler: readonly AraEtiket[], yazim: string): AraEtiket | null {
  const b = bitisik(yazim)
  if (!b) return null
  return etiketler.find((e) => [e.tur, e.ad, ...e.yazimlar].some((w) => bitisik(w) === b)) ?? null
}

/** Sunucuya giden sorgu: çipler + yazılan (etiketli çip seçiliyse onun değeri). Etiket türün kendi anahtarıyla yazılır. */
export function sorguMetni(cipler: readonly Terim[], etiket: string | null, metin: string): string {
  const parca = (t: Terim) => (t.tur ? `${t.tur}: ${t.deger}` : t.deger)
  return [...cipler, { tur: etiket, deger: metin.trim() }]
    .filter((t) => t.deger.trim() !== '')
    .map(parca)
    .join(', ')
}

function sonlariOku(anahtar: string): string[] {
  try {
    const v: unknown = JSON.parse(window.localStorage.getItem(anahtar) ?? '[]')
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string').slice(0, SON_ADET) : []
  } catch {
    return []
  }
}

function Vurgulu({ s }: { s: AraSonuc }) {
  const parcalar = s.parcalar ?? []
  if (parcalar.length === 0) return <>{s.baslik ?? ''}</>
  return (
    <>
      {parcalar.map((p, i) => (p.vurgu ? <strong key={i}>{p.metin}</strong> : <span key={i}>{p.metin}</span>))}
    </>
  )
}

/** Kapsamlı arama (Tur 33-A; mesaj8 K1 Ara ekranının satır/grup dili): ürün, malzeme kodu, tedarikçi, sipariş, talep,
 *  teklif, firma, kişi, ürün grubu, ekran ve analizler — virgülle birden çok terim, `etiket:` ile tür. Sonuçlar türüne
 *  göre gruplu; yetkinin açmadığı tür hiç gelmez (sunucu). Ctrl K her yerden. */
export function MobilAra() {
  const [sp] = useSearchParams()
  const navigate = useNavigate()
  const { apiQuery, firma } = useFilters()
  const { open } = useDrawerStack()
  const me = useMe()
  const sonAnahtar = SON_ANAHTAR + (me.data?.username ?? '')
  const odakRef = useRef<HTMLInputElement>(null)
  const listeRef = useRef<HTMLDivElement>(null)
  const telefon = useMedia(MQ_PHONE)
  const odak = (useLocation().state as { odak?: boolean } | null)?.odak === true
  useEffect(() => {
    if (odak) odakRef.current?.focus()
  }, [odak])

  // Ham metin tutulur, çip/etiket her çizimde etiket listesinden ÇÖZÜLÜR: liste geç gelirse (hızlı yazım) yazılan
  // etiket yine çipe döner — kayıp yok
  const [ham, setHam] = useState<string[]>([])
  const [girdi, setGirdi] = useState('')
  const [aranan, setAranan] = useState('')
  // son aramalar: kullanıcı başına yerel depoda; yazınca sürüm artar → liste yeniden okunur
  const [sonSurum, setSonSurum] = useState(0)
  // Okumadan ÖNCE cihaz sahibi denetlenir (Tur 33-B): kabuğun sahip denetimi (Shell etkisi) bu bileşenin ilk
  // çiziminden SONRA koşar — başka kullanıcının son aramaları bir an bile görünmesin. Aynı kullanıcıda iş yapmaz.
  const meId = me.data?.id
  const sonlar = useMemo(() => {
    if (meId === undefined) return []
    yerelSahipDenetle(meId)
    return sonSurum >= 0 ? sonlariOku(sonAnahtar) : []
  }, [meId, sonAnahtar, sonSurum])

  // Etiket listesi sunucudan (tek yapılandırma: app/services/arama.py ETIKETLER) — boş sorgu yalnız listeyi döner
  const etiketQ = useApiGet('/api/ara', { query: { q: '' } })
  const etiketler = useMemo(() => etiketQ.data?.etiketler ?? [], [etiketQ.data])
  const coz = (p: string): { etiket: AraEtiket | null; deger: string } => {
    const m = ETIKETLI.exec(p)
    const bulunan = m ? etiketTuru(etiketler, m[1] ?? '') : null
    return bulunan && m ? { etiket: bulunan, deger: m[2] ?? '' } : { etiket: null, deger: p }
  }
  const cipler: Terim[] = ham.map((p) => {
    const c = coz(p)
    return { tur: c.etiket?.tur ?? null, deger: c.deger.trim() }
  })
  const { etiket, deger: metin } = coz(girdi)

  const sorgu = sorguMetni(cipler, etiket?.tur ?? null, metin)
  useEffect(() => {
    const t = setTimeout(() => setAranan(sorgu), BEKLE_MS)
    return () => clearTimeout(t)
  }, [sorgu])

  const etkin = sorguMetni([], null, aranan).split(/[,;]/).some((p) => bitisik(coz(p).deger).length >= EN_AZ)
  const araQ = useApiGet(
    '/api/ara',
    { query: { q: aranan, limit: ADET, company_id: apiQuery.company_id, year: apiQuery.year } },
    { enabled: etkin },
  )
  const yanit: AraYaniti | undefined = etkin ? araQ.data : undefined
  const gruplar: AraGrup[] = yanit?.gruplar ?? []

  // Etiket otomatik tamamlama: yazılan, bir etiket yazımının başı (henüz ':' yok, çip yok)
  const yazilan = bitisik(metin)
  const oneriler =
    etiket || !yazilan || metin.includes(':')
      ? []
      : etiketler.filter((e) => [e.ad, ...e.yazimlar].some((w) => bitisik(w).startsWith(yazilan))).slice(0, 4)

  /** Yazılan (kutudaki değer): etiket çipi varsa onun değeridir; virgül/noktalı virgül → tamamlanan terim çipe döner. */
  const yaz = (v: string) => {
    const parcalar = (etiket ? `${etiket.tur}: ${v}` : v).split(/[,;]/)
    const kalan = parcalar.pop() ?? ''
    const yeni = parcalar.filter((p) => coz(p).deger.trim() !== '')
    if (yeni.length) setHam((h) => [...h, ...yeni.map((p) => p.trim())])
    setGirdi(kalan.replace(/^\s+/, ''))
  }
  const etiketAdi = (tur: string | null) => (tur ? (etiketler.find((e) => e.tur === tur)?.ad ?? tur) : 'Terim')

  const temizle = () => {
    setHam([])
    setGirdi('')
  }
  const sonaEkle = () => {
    const q = sorgu.trim()
    if (!q) return
    const yeni = [q, ...sonlar.filter((x) => x !== q)].slice(0, SON_ADET)
    try {
      window.localStorage.setItem(sonAnahtar, JSON.stringify(yeni))
    } catch {
      /* depolama kapalı: son aramalar tutulmaz */
    }
    setSonSurum((v) => v + 1)
  }
  const sondanYukle = (q: string) => {
    const parcalar = q.split(/[,;]/).map((p) => p.trim())
    const son = parcalar.pop() ?? ''
    setHam(parcalar.filter(Boolean))
    setGirdi(son)
    odakRef.current?.focus()
  }

  const git = (rota: string, sorguP?: Record<string, string> | null) => {
    const keep = new URLSearchParams(filterSearch(sp))
    for (const [k, v] of Object.entries(sorguP ?? {})) keep.set(k, v)
    const s = keep.toString()
    navigate({ pathname: rota, search: s ? `?${s}` : '' })
  }
  const ac = (s: AraSonuc) => {
    sonaEkle()
    const c = s.hedef.cekmece
    if (c && (DRAWER_KINDS as readonly string[]).includes(c.kind)) open({ kind: c.kind as DrawerKind, id: c.id })
    else if (s.hedef.rota) git(s.hedef.rota, s.hedef.sorgu)
  }

  // Klavye: ↓/↑ sonuçlar arasında (öneriler + satırlar + "tümünü gör"), Enter açar (düğme), Esc temizler / geri döner
  const odaklar = () => [...(listeRef.current?.querySelectorAll<HTMLElement>('button.dui-touchrow, button[data-ara-odak]') ?? [])]
  const kutuTusu = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      odaklar()[0]?.focus()
    } else if (e.key === 'Escape') {
      e.preventDefault()
      if (sorgu) temizle()
      else navigate({ pathname: '/ozet', search: filterSearch(sp) })
    } else if (e.key === 'Backspace' && metin === '') {
      if (etiket) setGirdi('')
      else if (ham.length) setHam((c) => c.slice(0, -1))
    } else if (e.key === 'Enter') {
      const ilk = listeRef.current?.querySelector<HTMLElement>('[data-ara-grup] button.dui-touchrow')
      if (ilk) {
        e.preventDefault()
        ilk.click()
      }
    }
  }
  const listeTusu = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp' && e.key !== 'Escape') return
    e.preventDefault()
    if (e.key === 'Escape') {
      odakRef.current?.focus()
      return
    }
    const l = odaklar()
    const i = l.indexOf(document.activeElement as HTMLElement)
    const j = e.key === 'ArrowDown' ? i + 1 : i - 1
    if (j < 0) odakRef.current?.focus()
    else l[Math.min(j, l.length - 1)]?.focus()
  }

  const bekliyor = etkin && araQ.isPending
  const hic = etkin && yanit !== undefined && gruplar.length === 0
  const ornekTed = etiketler.find((e) => e.tur === 'tedarikci')?.ad.toLocaleLowerCase('tr') ?? 'tedarikçi'

  return (
    // Mesaj 40: tek çerçeve; ad gezinmede görünür (Ara sekmesi) — h1 erişilebilir kalır, görsel gizli
    <PageFrame density="liste" kabuk={false} className="page" baslik="Ara" baslikSinifi="dui-sr">
      <label className="dui-searchbox">
        <Icon name="search" size={18} />
        <span className="dui-sr">Her şeyde ara: ürün, kod, tedarikçi, sipariş, analiz…</span>
        {etiket && (
          <span className="dui-chip dui-chip--active" data-testid="ara-etiket">
            <span className="dui-chip__label">{etiket.ad}:</span>
          </span>
        )}
        <input
          ref={odakRef}
          type="search"
          value={metin}
          onChange={(e) => yaz(e.target.value)}
          onKeyDown={kutuTusu}
          placeholder={etiket ? `${etiket.ad} ara…` : 'Ürün, kod, tedarikçi, sipariş, analiz…'}
          autoComplete="off"
          enterKeyHint="search"
          aria-autocomplete="list"
          data-testid="ara-kutu"
        />
      </label>

      {cipler.length > 0 && (
        <div className="dui-fbar__items" data-testid="ara-cipler">
          {cipler.map((c, i) => (
            <DismissChip key={`${i}-${c.tur ?? ''}-${c.deger}`} label={etiketAdi(c.tur)} value={c.deger} onRemove={() => setHam((l) => l.filter((_x, k) => k !== i))} />
          ))}
        </div>
      )}

      <div ref={listeRef} onKeyDown={listeTusu}>
        {oneriler.length > 0 && (
          <div className="dui-touchlist" data-testid="ara-oneriler" role="listbox" aria-label="Etiket önerileri">
            <p className="dui-touchlist__label">Etiketle ara</p>
            {oneriler.map((o) => (
              <TouchRow
                key={o.tur}
                option
                icon={<Icon name={TUR_IKON[o.tur] ?? 'search'} size={18} />}
                primary={`${o.ad}:`}
                secondary={o.yazimlar.slice(0, 4).join(', ')}
                onOpen={() => {
                  setGirdi(`${o.tur}: `)
                  odakRef.current?.focus()
                }}
              />
            ))}
          </div>
        )}

        {!sorgu && sonlar.length > 0 && (
          <div className="dui-touchlist" data-testid="ara-sonlar">
            <p className="dui-touchlist__label">Son aramalar</p>
            {sonlar.map((q) => (
              <TouchRow key={q} icon={<Icon name="clock" size={18} />} primary={q} onOpen={() => sondanYukle(q)} />
            ))}
          </div>
        )}

        {/* Tur 86: telefonda sorgusuz ve son arama yokken ilk ekranda kısa boş durum */}
        {!etkin &&
          (telefon && !sorgu && sonlar.length === 0 ? (
            <EmptyState kind="veri-yok" title="Aramak için yazın" testId="ara-baslangic">
              En az {EN_AZ} harf yazın.
            </EmptyState>
          ) : (
            <p className="dui-freshness">
              En az {EN_AZ} harf yazın.<span className="dui-ara-ipucu__ek"> Virgülle birden çok terim; tür için etiket: <span className="dui-num">{ornekTed}: …, ürün: …</span></span>
            </p>
          ))}
        {bekliyor && <Skeleton layout="tablo" label="Aranıyor" />}
        {etkin && araQ.isError && (firmaYetkisizMi(araQ.error, firma !== null) ? (
          <FirmaYetkisiz hata={araQ.error} />
        ) : (
          <ErrorState title="Arama tamamlanamadı" message={errorText(araQ.error)} code={errorCode(araQ.error)} onRetry={() => void araQ.refetch()} />
        ))}
        {hic && (
          <EmptyState
            kind="veri-yok"
            title={`“${aranan}” için sonuç yok`}
            testId="ara-bos"
            action={
              <Bilgi label="Arama etiketleri" title="Etiketler">
                <ul>
                  {etiketler.map((e) => (
                    <li key={e.tur}>
                      <strong>{e.ad}:</strong> {e.yazimlar.join(', ')}
                    </li>
                  ))}
                </ul>
              </Bilgi>
            }
          >
            Şunu deneyin: <span className="dui-num">{ornekTed}: …</span> ya da daha kısa bir parça.
          </EmptyState>
        )}

        {gruplar.map((g) => (
          <div key={g.tur} className="dui-touchlist" data-testid={`ara-${g.tur}`} data-ara-grup={g.tur}>
            <p className="dui-touchlist__label">
              {g.ad} · <span className="dui-num">{fmtInt(g.toplam)}</span>
              {g.toplam > g.sonuclar.length ? ` · ilk ${g.sonuclar.length}` : ''}
              {g.suzgecli ? ' · süzgeçteki firma/dönem' : ''}
            </p>
            {g.sonuclar.map((s) => (
              <TouchRow key={String(s.kimlik)} icon={<Icon name={TUR_IKON[g.tur] ?? 'search'} size={18} />} primary={<Vurgulu s={s} />} secondary={s.alt ?? undefined} onOpen={() => ac(s)} />
            ))}
            {g.tumu && g.toplam > g.sonuclar.length && (
              <Button variant="ghost" data-ara-odak="tumu" onClick={() => g.tumu && git(g.tumu.rota, g.tumu.sorgu)}>
                Tümünü gör ({fmtInt(g.toplam)})
              </Button>
            )}
          </div>
        ))}
      </div>

      {/* Tur 88-D: boş aramada vazgeçilecek bir şey yok — düğme yalnız yazı ya da etiket varken görünür */}
      {(girdi.trim() !== '' || ham.length > 0) && (
        <Button variant="ghost" onClick={() => navigate({ pathname: '/ozet', search: filterSearch(sp) })}>
          Vazgeç
        </Button>
      )}
    </PageFrame>
  )
}
