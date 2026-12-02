/**
 * Tur 63-I (Mesaj 41 G) — kalıcı kuralın UYGULANDIĞI yerde görünmesi:
 * - `KuralKapsamSatiri`: Fiyat analizi / Tasarruf fırsatı kapsam satırı (ScopeBanner deseni) "2 ürün kural gereği hariç"
 *   + "fiyat ve tasarruf hesaplarında · N kalemden" (hesabın kaynağı) + (i) açılır liste (ürün · neden · kim · tarih ·
 *   kalem) + Ayarlar › Hariç tutma bağlantısı (yalnız yönetici) + hedefi bulunamayan kural uyarısı (sessiz kalmaz).
 * - `UrunKuralNotu`: ürün çekmecesinin başında "Fiyat ve tasarruf hesaplarından kural gereği hariç · kim · tarih" + açıklama.
 * Kural yoksa ikisi de HİÇBİR ŞEY çizmez (ekran birebir eski). Yeni stil yok: ScopeBanner, Popover, CompactTable, NoticeCard.
 */
import { useContext } from 'react'
import { Link } from 'react-router'
import { MeContext } from '../../../auth/MeContext'
import { Bilgi, CompactTable, NoticeCard, Popover, ScopeBanner, StatusBadge, fmtInt, type CompactColumn } from '../../../ui'
import { ayarYolu } from '../yonlendirme'
import { kuralTarihi, type BulguKurali, type KaliciKural, type KuralOzeti, type UrunKuralNotu as UrunNotu } from './haricVeri'

export const HARIC_AYAR_YOLU = ayarYolu('kurallar', 'haric')

const POP_KOLON: CompactColumn<KuralOzeti>[] = [
  { key: 'ne', header: 'Ne', render: (k) => <span className="dui-truncate" title={k.ne ?? undefined}>{k.ne ?? 'veri yok'}</span> },
  { key: 'neden', header: 'Neden', render: (k) => k.nedenAdi ?? 'veri yok' },
  // açılır kutu dar: kim ve tarih tek sütunda (Kalem sütunu kesilmesin — 1366 ölçümü)
  { key: 'kim', header: 'Kim · tarih', render: (k) => [k.kim, kuralTarihi(k.neZaman)].filter(Boolean).join(' · ') || 'veri yok' },
  { key: 'kalem', header: 'Kalem', tur: 'sayi', render: (k) => fmtInt(k.cikarilanKalem) ?? 'veri yok' },
]

function useYonetici(): boolean {
  return useContext(MeContext)?.role === 'admin'
}

export function KuralKapsamSatiri({ kk, testId = 'kural-kapsam' }: { kk: KaliciKural | null; testId?: string }) {
  const yonetici = useYonetici()
  if (!kk || (!kk.metin && !kk.uyari)) return null
  const etiket = kk.metin ? kk.metin.replace(/\s*kural gereği hariç$/, '') : null
  return (
    <div className="dui-stack" data-testid={testId}>
      {kk.metin && (
        <ScopeBanner
          icon="filter"
          label="Kural gereği hariç"
          count={etiket}
          name={
            <span data-testid="kural-kapsam-kaynak">
              fiyat ve tasarruf hesaplarında{kk.kaynakMetni ? ` · ${kk.kaynakMetni}` : ''}
            </span>
          }
          intersectionNote={kk.listeFarki ? <span data-testid="kural-liste-farki">{kk.listeFarki}</span> : undefined}
          actions={
            <>
              <Popover trigger="Kurallar" triggerLabel="Kural gereği hariç tutulanlar" title={`Kural gereği hariç · ${kk.metin.replace(/\s*kural gereği hariç$/, '')}`}>
                <div className="dui-stack" data-testid="kural-kapsam-liste">
                  <span className="dui-card__sub">
                    Bu kayıtlar fiyat, teklif kapsamı, pahalı alım ve tasarruf hesaplarına girmez. Kayıtlar değişmedi; Siparişler ve Özet harcamada görünür.
                  </span>
                  <CompactTable label="Kural gereği hariç tutulanlar" columns={POP_KOLON} rows={kk.kurallar} rowKey={(k) => String(k.id)} birim="kural" dar />
                  {kk.kural && <span className="dui-card__sub">{kk.kural}</span>}
                  {yonetici && (
                    <Link className="dui-link" to={HARIC_AYAR_YOLU}>
                      Kuralları aç
                    </Link>
                  )}
                </div>
              </Popover>
              {yonetici && (
                <Link className="dui-link" to={HARIC_AYAR_YOLU} data-testid="kural-kapsam-ayar">
                  Hariç tutma
                </Link>
              )}
            </>
          }
        />
      )}
      {kk.uyari && (
        <NoticeCard kind="kismi" title={kk.uyari.metin}>
          Kuralın hedef kaydı yeniden içe aktarmada bulunamadı ya da kodu değişti; bu kural hesaba etki etmiyor olabilir.
          {yonetici ? (
            <>
              {' '}
              <Link className="dui-link" to={HARIC_AYAR_YOLU}>
                Hariç tutma kurallarını açın
              </Link>
            </>
          ) : (
            ' Yöneticiye bildirin.'
          )}
        </NoticeCard>
      )}
    </div>
  )
}

const kuralSatiri = (k: KuralOzeti) => [k.ne, k.nedenAdi, k.kim, kuralTarihi(k.neZaman)].filter(Boolean).join(' · ')

/** EK-H4 (F4): kural gereği hariç satırın tek sözcük durumu (Mesaj 41 "Kural") + (i) hangi kural. Liste satırı SİLİNMEZ. */
export function KuralIsareti({ kuralId, kk, testId = 'kural-isareti' }: { kuralId: number | null; kk: KaliciKural | null; testId?: string }) {
  const k = kk?.kurallar.find((x) => x.id === kuralId) ?? null
  return (
    <span data-testid={testId}>
      <StatusBadge kind="uyari">Kural</StatusBadge>{' '}
      <Bilgi label="Kural bilgisi" title="Kural gereği hariç">
        <span className="dui-stack">
          <span>{k ? kuralSatiri(k) : 'Kalıcı hariç tutma kuralı'}</span>
          {k?.aciklama && <span>{k.aciklama}</span>}
          <span className="dui-card__sub">KPI şeridi bu satırı saymaz; liste ve Excel gösterir.</span>
        </span>
      </Bilgi>
    </span>
  )
}

/** EK-H4: Bulgular kapsam satırı "N bulgu kural gereği gösterilmiyor (i)" — KuralKapsamSatiri deseni (ScopeBanner). */
export function BulguKuralKapsami({ kk, basliklar }: { kk: BulguKurali | null; basliklar: Record<string, string> }) {
  const yonetici = useYonetici()
  if (!kk) return null
  return (
    <div data-testid="bulgu-kural-kapsam">
      <ScopeBanner
        icon="filter"
        label="Kural gereği"
        count={kk.gizlenen ? `${fmtInt(kk.gizlenen)} bulgu` : 'bulgu gizlenmedi'}
        name={<span data-testid="bulgu-kural-metni">{kk.metin ? 'gösterilmiyor' : 'hariç kalem fiyat bulgusuna girmedi'}</span>}
        actions={
          <>
            <Bilgi label="Kural gereği gösterilmeyen bulgular" title="Kural gereği hariç">
              <span className="dui-stack" data-testid="bulgu-kural-liste">
                {kk.kurallar.map((x) => (
                  <span key={x.kural} className="dui-num">{`${basliklar[x.kural] ?? x.kural} · ${x.kalem === null ? 'veri yok' : `${fmtInt(x.kalem)} kalem`} hesaba girmedi`}</span>
                ))}
                {kk.kural && <span className="dui-card__sub">{kk.kural}</span>}
              </span>
            </Bilgi>
            {yonetici && (
              <Link className="dui-link" to={HARIC_AYAR_YOLU} data-testid="bulgu-kural-ayar">
                Hariç tutma
              </Link>
            )}
          </>
        }
      />
    </div>
  )
}

/** Ürün çekmecesi üst notu (kural yoksa çizilmez). */
export function UrunKuralNotu({ not }: { not: UrunNotu | null }) {
  const yonetici = useYonetici()
  if (!not) return null
  const kurallar = [...not.urun, ...not.kalem]
  return (
    <div data-testid="urun-kural-notu">
      <NoticeCard kind="bilgi" title={not.metin}>
        {kurallar.map((k) => (
          <span key={k.id} className="dui-stack">
            <span className="dui-card__sub dui-num">{[k.kim, kuralTarihi(k.neZaman), k.nedenAdi, k.duzey === 'kalem' ? `kalem${k.ne ? ` · ${k.ne}` : ''}` : null].filter(Boolean).join(' · ')}</span>
            {k.aciklama && <span>{k.aciklama}</span>}
          </span>
        ))}
        <span className="dui-card__sub">
          Harcamada (Özet, Siparişler) görünür.
          {yonetici && (
            <>
              {' '}
              <Link className="dui-link" to={HARIC_AYAR_YOLU}>
                Kuralı aç
              </Link>
            </>
          )}
        </span>
      </NoticeCard>
    </div>
  )
}
