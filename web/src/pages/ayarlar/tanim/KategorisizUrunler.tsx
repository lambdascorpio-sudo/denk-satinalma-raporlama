/**
 * Tanımlar › Kategoriler — sağ bölme: kategorisiz ürünler (Tur 53 P4 · Mesaj 38 m38-kategoriler-1366 "iki bölme, sayfalı").
 * Uç (P0b): GET /api/categories/kategorisiz?sayfa&boyut → {toplam, sayfa, boyut, kural, kayitlar[{id, kod, ad, birim,
 * harcama, kalem}]}; SUNUCU sayfalı, sayım hep TOPLAMI söyler ("1–10 / 112 ürün"), sayfadakini değil.
 * Dürüstlük: toplam yalnız uçtan; uç yoksa/hata → "veri yok" (0 değil); toplam 0 → gerçek boş durum.
 * Tasarımdaki "öneri" kategorisi uçta YOK → gösterilmez (uydurulmaz). Atama: seçim → mevcut KategoriAta penceresi.
 * Sayfa boyu ekran yüksekliğinden (mesaj38-bolumler-notes §7: satir = floor((vh − üst) / satirYuk)); 1366×768 → 10.
 */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { apiGet, type GetPath } from '../../../api/client'
import { errorText } from '../../../components/ErrorBox'
import { Button, DataTable, EmptyState, NoticeCard, Skeleton, fmtAmount, fmtInt, type Column } from '../../../ui'
import { arr, num, obj, str } from '../../yonetim/istek'

export const KATEGORISIZ_UCU = '/api/categories/kategorisiz'
/** satır yüksekliği (px) ve satır dışı dikey yer (çatı + çerçeve başlığı + bölme seçici + tablo başlığı + sayfa çubuğu) */
const SATIR_YUK = 40
const UST_PAY = 368
const EN_AZ = 5
const EN_COK = 50

export function kategorisizSayfaBoyu(vh: number): number {
  const n = Math.floor((vh - UST_PAY) / SATIR_YUK)
  return Number.isFinite(n) ? Math.min(EN_COK, Math.max(EN_AZ, n)) : 10
}

export interface KategorisizUrun {
  id: number
  kod: string | null
  ad: string | null
  birim: string | null
  harcama: number | null
  kalem: number | null
}
export interface KategorisizSayfa {
  toplam: number | null
  sayfa: number
  boyut: number
  kural: string | null
  kayitlar: KategorisizUrun[]
}

export function parseKategorisiz(raw: unknown, sayfa: number, boyut: number): KategorisizSayfa {
  const o = obj(raw)
  const kayitlar = arr(o?.kayitlar).flatMap((x) => {
    const r = obj(x)
    const id = num(r?.id)
    return r && id !== null ? [{ id, kod: str(r.kod), ad: str(r.ad), birim: str(r.birim), harcama: num(r.harcama), kalem: num(r.kalem) }] : []
  })
  return { toplam: num(o?.toplam), sayfa: num(o?.sayfa) ?? sayfa, boyut: num(o?.boyut) ?? boyut, kural: str(o?.kural), kayitlar }
}

/** "1–10 / 112 ürün" — aralık sayfadaki satırdan, toplam sunucudan. Toplam yoksa null. */
export function sayfaAraligi(s: KategorisizSayfa): string | null {
  if (s.toplam === null) return null
  if (s.kayitlar.length === 0) return `0 / ${fmtInt(s.toplam)} ürün`
  const bas = (s.sayfa - 1) * s.boyut + 1
  return `${fmtInt(bas)}–${fmtInt(bas + s.kayitlar.length - 1)} / ${fmtInt(s.toplam)} ürün`
}

function getir(sayfa: number, boyut: number, signal?: AbortSignal): Promise<unknown> {
  return apiGet(KATEGORISIZ_UCU as unknown as GetPath, { query: { sayfa, boyut } } as never, signal) as Promise<unknown>
}

const SUTUNLAR: Column<KategorisizUrun>[] = [
  { key: 'kod', header: 'Kod', mono: true, priority: 1, phoneSlot: 'title', cell: (u) => u.kod ?? '—' },
  { key: 'ad', header: 'Ürün', priority: 1, cell: (u) => u.ad ?? '—' },
  { key: 'birim', header: 'Birim', priority: 3, cell: (u) => u.birim ?? '—' },
  { key: 'harcama', header: 'Harcama', tur: 'tutar', mono: true, priority: 2, phoneSlot: 'value', cell: (u) => fmtAmount(u.harcama) ?? 'veri yok' },
  { key: 'kalem', header: 'Kalem', tur: 'sayi', mono: true, priority: 3, cell: (u) => fmtInt(u.kalem) ?? 'veri yok' },
]

export function KategorisizUrunler({ onAta }: { onAta: (ids: number[]) => void }) {
  const [boyut] = useState(() => kategorisizSayfaBoyu(typeof window === 'undefined' ? 768 : window.innerHeight))
  const [sayfa, setSayfa] = useState(1)
  const [secili, setSecili] = useState<Set<string>>(() => new Set())
  const q = useQuery({
    queryKey: ['api', KATEGORISIZ_UCU, { sayfa, boyut }],
    queryFn: ({ signal }) => getir(sayfa, boyut, signal),
    retry: false,
  })
  const s = q.isSuccess ? parseKategorisiz(q.data, sayfa, boyut) : null
  const sonSayfa = s?.toplam != null ? s.toplam <= sayfa * boyut : true

  return (
    <section className="dui-ayar-tanim-bolme__pane" aria-labelledby="kategorisiz-baslik" data-testid="kategorisiz-bolme">
      <div className="dui-ayar-tanim-arac">
        <h2 className="dui-ayar-tanim-bolme__baslik" id="kategorisiz-baslik">
          Kategorisiz ürünler
        </h2>
        <span className="dui-num" data-testid="kategorisiz-toplam">
          {s ? (s.toplam !== null ? `${fmtInt(s.toplam)} ürün` : 'veri yok') : q.isPending ? null : 'veri yok'}
        </span>
      </div>
      {q.isPending ? (
        <Skeleton layout="tablo" satir={boyut} label="Kategorisiz ürünler yükleniyor" />
      ) : q.isError || !s || s.toplam === null ? (
        <EmptyState kind="veri-yok" title="Kategorisiz ürün listesi alınamadı · veri yok" action={{ label: 'Tekrar dene', onClick: () => void q.refetch() }}>
          {q.isError ? errorText(q.error) : 'Sunucu toplam sayıyı göndermedi; sayı uydurulmaz.'}
        </EmptyState>
      ) : s.toplam === 0 ? (
        <NoticeCard kind="gercek-sifir" title="Kategorisiz ürün yok">
          Her ürün bir kategoriye bağlı.
        </NoticeCard>
      ) : (
        <>
          {secili.size > 0 && (
            <div className="dui-ayar-tanim-arac" role="group" aria-label="Seçim">
              <span className="dui-num">{`${fmtInt(secili.size)} seçili`}</span>
              <Button variant="primary" icon="layers" onClick={() => onAta([...secili].map(Number))} data-testid="kategorisiz-ata">
                Kategoriye taşı
              </Button>
              <Button variant="ghost" onClick={() => setSecili(new Set())}>
                Seçimi temizle
              </Button>
            </div>
          )}
          <DataTable label="Kategorisiz ürünler" rows={s.kayitlar} columns={SUTUNLAR} rowKey={(u) => String(u.id)} selectable selected={secili} onSelectionChange={setSecili} />
          <nav className="dui-ayar-tanim-arac" aria-label="Kategorisiz ürün sayfaları">
            <span className="dui-num" data-testid="kategorisiz-aralik">
              {sayfaAraligi(s)}
            </span>
            <Button variant="ghost" icon="chevron-left" disabled={sayfa <= 1 || q.isFetching} onClick={() => setSayfa((p) => p - 1)}>
              Önceki
            </Button>
            <Button variant="ghost" icon="chevron-right" disabled={sonSayfa || q.isFetching} onClick={() => setSayfa((p) => p + 1)}>
              Sonraki
            </Button>
          </nav>
          {s.kural && <span className="dui-card__sub">{s.kural}</span>}
        </>
      )}
    </section>
  )
}
