/**
 * Mesaj 38 · Veri bakımı › Yüklemeler — son 5 yükleme (GET /api/import/runs, en yeni önce). "Geri al" tek giriş ve
 * YALNIZ son gerçek (kuru olmayan) yüklemenin satırında. Sunucu da aynı kuralı zorlar (Tur 53 R5,
 * settings_.py `son_yukleme_kapisi`): eski bağlantıyla başka bir yükleme geri alınmak istenirse 409 + neden döner.
 * Daha eski duruma dönüş: Yedekler › Tehlikeli işlemler. Sayılar sunucudan; bilinmeyen sayı "—", asla 0 yazılmaz.
 */
import { useMemo } from 'react'
import { useApiGet } from '../../../api/query'
import { Button, CompactTable, Num, StatusBadge, fmtInt } from '../../../ui'
import { QueryBlock } from '../../yonetim/durum'
import { arr, bool, fmtTs, num, obj, str } from '../../yonetim/istek'
import { kaynakEtiketi, turEtiketi } from '../../iceriAktar/etiketler'
import { parseDataTypes } from '../../iceriAktar/veri'

export const SON_YUKLEME_ADET = 5

export interface YuklemeSatiri {
  id: number
  ts: string | null
  kaynakTur: string | null
  kaynakAd: string | null
  veriTuru: string | null
  deneme: boolean
  satir: number | null
  eklenen: number | null
  guncellenen: number | null
  hata: number | null
  kullanici: string | null
  /** denetim kaydına göre başarıyla geri alındı (sunucu; alan yoksa false) */
  geriAlindi: boolean
}

export function parseYuklemeler(raw: unknown): {
  kayitlar: YuklemeSatiri[]
  toplam: number | null
  /** sunucunun geri alınabilir tek yüklemesi; alan hiç yoksa undefined (istemci aynası kullanılır) */
  sunucuSon: number | null | undefined
} {
  const o = obj(raw)
  const kayitlar = arr(o?.kayitlar).flatMap((x) => {
    const r = obj(x)
    const id = num(r?.id)
    if (!r || id === null) return []
    return [
      {
        id,
        ts: str(r.ts),
        kaynakTur: str(r.kaynak_tur),
        kaynakAd: str(r.kaynak_ad),
        veriTuru: str(r.data_type),
        deneme: bool(r.dry_run) === true,
        satir: num(r.satir),
        eklenen: num(r.eklenen),
        guncellenen: num(r.guncellenen),
        hata: num(r.hata),
        geriAlindi: bool(r.geri_alindi) === true,
        kullanici: str(r.kullanici),
      },
    ]
  })
  const sunucuSon = o && 'son_geri_alinabilir' in o ? num(o.son_geri_alinabilir) : undefined
  return { kayitlar, toplam: num(o?.toplam), sunucuSon }
}

/**
 * Kayıt hiçbir şey yazmadığını KENDİ söylüyor mu (eklenen = güncellenen = 0 · ya da hata verip sayı işlenmemiş)?
 * Sunucudaki `SON_YUKLEME_KOSULU` ile aynı: sayısı bilinmeyen (null, hatasız) kayıt "yazmış olabilir" sayılır.
 */
export const yazmadi = (k: YuklemeSatiri) =>
  (k.eklenen !== null || k.guncellenen !== null || (k.hata ?? 0) > 0) && (k.eklenen ?? 0) === 0 && (k.guncellenen ?? 0) === 0

/**
 * Geri alınabilir tek satır (istemci aynası, sunucu alanı yoksa): listedeki ilk gerçek, veri yazmış olabilecek ve geri alınmamış yükleme. Liste en yeni önce ve kesintisiz
 * olduğu için bu, sunucunun "son yükleme"siyle aynıdır (sunucu yine de kendisi denetler). Bu 5 satırda yoksa null.
 */
export const sonGeriAlinabilir = (kayitlar: YuklemeSatiri[]): number | null => kayitlar.find((k) => !k.deneme && !yazmadi(k) && !k.geriAlindi)?.id ?? null

export function YuklemelerListesi({ onGeriAl, saltOkur = false }: { onGeriAl: (runId: number) => void; /** telefon: geri alma masaüstünde, sayım okunur */ saltOkur?: boolean }) {
  const q = useApiGet('/api/import/runs', {
    query: { sayfa: 1, adet: SON_YUKLEME_ADET },
  })
  const typesQ = useApiGet('/api/import/data-types')
  const types = useMemo(() => parseDataTypes(typesQ.data), [typesQ.data])
  const { kayitlar, toplam, sunucuSon } = useMemo(() => parseYuklemeler(q.data), [q.data])
  // Adım adım: son yükleme geri alınınca düğme bir sonraki uygun satıra geçer; karar sunucunun (`son_geri_alinabilir`)
  const son = sunucuSon !== undefined ? sunucuSon : sonGeriAlinabilir(kayitlar)
  return (
    <section className="dui-stack" aria-label="Son yüklemeler" data-testid="son-yuklemeler">
      <QueryBlock query={q} what="Yüklemeler">
        {() =>
          kayitlar.length === 0 ? (
            <p className="dui-card__sub">Henüz yükleme yok · içeri aktarılan her dosya burada görünür.</p>
          ) : (
            <>
              <CompactTable<YuklemeSatiri>
                label="Son yüklemeler"
                testId="son-yuklemeler-tablo"
                rows={kayitlar}
                rowKey={(k) => String(k.id)}
                limit={SON_YUKLEME_ADET}
                toplam={toplam}
                birim="yükleme"
                columns={[
                  { key: 'no', header: 'No', render: (k) => <Num>{`#${k.id}`}</Num> },
                  { key: 'dosya', header: 'Dosya', render: (k) => kaynakEtiketi(k.kaynakTur, k.kaynakAd) },
                  {
                    key: 'tur',
                    header: 'Tür',
                    render: (k) => (
                      <>
                        {turEtiketi(k.veriTuru, types)}
                        {(k.deneme || yazmadi(k)) && (
                          <>
                            {' '}
                            <StatusBadge kind="bos">{k.deneme ? 'deneme · veri yazmadı' : 'veri yazmadı'}</StatusBadge>
                          </>
                        )}
                        {k.geriAlindi && (
                          <>
                            {' '}
                            <StatusBadge kind="bos" icon="undo-2">
                              geri alındı
                            </StatusBadge>
                          </>
                        )}
                      </>
                    ),
                  },
                  { key: 'zaman', header: 'Zaman', render: (k) => <Num>{fmtTs(k.ts) ?? '—'}</Num> },
                  { key: 'satir', header: 'Satır', tur: 'sayi', render: (k) => <Num>{fmtInt(k.satir) ?? '—'}</Num> },
                  { key: 'kim', header: 'Kim', render: (k) => k.kullanici ?? '—' },
                  {
                    key: 'eylem',
                    header: 'Eylem',
                    render: (k) =>
                      k.id === son ? (
                        <Button icon={saltOkur ? 'eye' : 'undo-2'} onClick={() => onGeriAl(k.id)} data-testid="yukleme-geri-al">
                          {saltOkur ? 'Geri al sayımını gör' : 'Geri al'}
                        </Button>
                      ) : null,
                  },
                ]}
              />
              <p className="dui-card__sub" data-testid="yukleme-not">
                Tümü İçeri aktar › Yükleme geçmişi’nde
                {son === null ? ' · son gerçek yükleme bu listede yok; geri alma yok' : ' · Geri al yalnız son (geri alınmamış) yüklemede; geri alınınca bir öncekine geçer · yedeğe dönüş: Yedekler › Tehlikeli işlemler'}
              </p>
            </>
          )
        }
      </QueryBlock>
    </section>
  )
}
