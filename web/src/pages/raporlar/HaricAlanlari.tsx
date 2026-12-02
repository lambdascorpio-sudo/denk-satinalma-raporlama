/**
 * Tur 63-H EK-H2 — rapordan satır çıkarma ile kalıcı kural eklemenin ORTAK form parçası (tek kaynak): Neden (ChoiceGrid,
 * biri seçilir) + Açıklama (10–160, sayaç; boşluklar sunucudaki gibi tekleşerek sayılır). Kullananlar: rapor tarafı
 * `RaporCikarma.tsx › CikarDialog` (63-H) ve Ayarlar › Hariç tutma `KuralEkle.tsx` (63-I). Sabitler `haric.ts`'te
 * (NEDENLER_VARSAYILAN · ACIKLAMA_SINIR · KAYIT_DEGISMEZ — alt not); ekrana özel stil yok.
 * Tur 65-B: kalıcı kuralın "Etki · önce → sonra" şeridi (`KuralEtkiSeridi`) de burada — Ayarlar › Ekle ve rapor satırının
 * Kalıcı kural diyaloğu AYNI parçayı kullanır (uç POST /api/ayarlar/haric-tutma/onizleme, yazmaz).
 */
import { useId, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChangeTotals, ChoiceGrid, Field, Icon, Skeleton, TextArea, fmtAmount, fmtInt } from '../../ui'
import { errorText } from '../../components/ErrorBox'
import { apiSend } from '../yonetim/istek'
import { HARIC_ONIZLEME, kuralOnizlemeOku, type KuralDuzeyi, type KuralOnizleme } from '../ayarlar/haric/haricVeri'
import { ACIKLAMA_SINIR, aciklamaHatasi, etkiHucreleri } from './haric'

export interface NedenSecenegi {
  anahtar: string
  ad: string
}

/**
 * Seçenek ızgarasının alanı: `Field` ile AYNI sınıflar, ama `<label>` DEĞİL — label içindeki ilk seçenek düğmesi etiketin
 * denetimi olur (ekran okuyucu adı "Neden Neden", etikete tıklamak ilk seçeneği seçer). Grup adı başlıktan.
 */
export function SecimAlani({ label, hint, error, children }: { label: string; hint?: ReactNode; error?: ReactNode; children: ReactNode }) {
  const id = useId()
  return (
    <div className="dui-field">
      <div className="dui-field__label-wrap" role="group" aria-labelledby={id}>
        <span className="dui-field__label" id={id}>
          {label}
        </span>
        {children}
      </div>
      {hint && <span className="dui-field__hint">{hint}</span>}
      {error && (
        <span className="dui-field__error" role="alert">
          <Icon name="circle-x" size={14} />
          {error}
        </span>
      )}
    </div>
  )
}

/** Sayaç: sunucuyla aynı ölçü (boşluklar tekleşir, baş/son boşluk sayılmaz) */
export const aciklamaUzunlugu = (v: string) => v.split(/\s+/).filter(Boolean).join(' ').length

export function NedenAciklama({
  nedenler,
  neden,
  onNeden,
  aciklama,
  onAciklama,
  sinir = ACIKLAMA_SINIR,
  denendi = false,
  onEnter,
  testOnEk,
}: {
  nedenler: readonly NedenSecenegi[]
  neden: string
  onNeden: (v: string) => void
  aciklama: string
  onAciklama: (v: string) => void
  sinir?: readonly [number, number]
  /** onay denendi: boş neden / kısa açıklama hatası gösterilir (yazarken kısa açıklama zaten söylenir) */
  denendi?: boolean
  /** Enter (Shift'siz) — çağıran onaylar; yoksa Enter satır başı */
  onEnter?: () => void
  /** test kimliği ön eki: `<ön ek>-aciklama`, `<ön ek>-sayac` */
  testOnEk: string
}) {
  const n = aciklamaUzunlugu(aciklama)
  const aciklamaH = denendi || n > 0 ? aciklamaHatasi(aciklama, sinir) : null
  return (
    <>
      <SecimAlani label="Neden" hint="biri seçilir" error={denendi && !neden ? 'Neden seçin' : undefined}>
        <ChoiceGrid label="Neden" options={nedenler.map((x) => ({ value: x.anahtar, label: x.ad }))} value={neden} onChange={onNeden} />
      </SecimAlani>
      <Field
        label="Açıklama"
        aside={<span className="muted dui-num" data-testid={`${testOnEk}-sayac`}>{`${n} / ${sinir[1]}`}</span>}
        hint={`herkes görür · ${sinir[0]}–${sinir[1]} karakter · nedenden ayrı, kendi cümlenizle`}
        error={aciklamaH ?? undefined}
      >
        <TextArea
          aria-label="Açıklama"
          data-testid={`${testOnEk}-aciklama`}
          rows={3}
          maxLength={sinir[1] + 20}
          value={aciklama}
          placeholder="Neden bu satır hesaba girmemeli — kendi cümlenizle"
          onChange={(e) => onAciklama(e.currentTarget.value)}
          onKeyDown={
            onEnter
              ? (e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    onEnter()
                  }
                }
              : undefined
          }
        />
      </Field>
    </>
  )
}

/** Önizleme özeti: etkilenen satır (kalem) + tutar farkı; zaten kurallıysa fark yok. Sayı yoksa "veri yok". */
export function farkMetni(e: KuralOnizleme): string {
  if (e.zatenKural) return 'Bu kayıt için etkin kural zaten var — fark yok, kural eklenmez.'
  const kalem = e.farkKalem === null ? 'kalem: veri yok' : `${fmtInt(e.farkKalem) ?? e.farkKalem} kalem hesaptan çıkar`
  const tutar = e.farkTutar === null ? 'tutar: veri yok' : `tutar farkı ${fmtAmount(e.farkTutar, 'TL')}`
  return `${kalem} · ${tutar}${e.kapsam ? ` · ${e.kapsam}` : ''}`
}

/**
 * Tur 65-B — kalıcı kuralın etkisi kural KAYDEDİLMEDEN: fiyat / tasarruf hesabına giren kalem, sipariş, tutar önce → sonra
 * + fark satırı. `kilit` doluysa (yönetici değil) uç çağrılmaz, şerit yerine nedeni yazılı kilit. Hedef / düzey yoksa `bos`.
 * Test kimlikleri: `${testOnEk}-onizleme` · `-fark` · `-kilit`.
 */
export function KuralEtkiSeridi({ duzey, hedefler, firmaId, kilit, etkin = true, bos, testOnEk }: { duzey: KuralDuzeyi | null; hedefler: number[]; firmaId: number | null; kilit: string | null; etkin?: boolean; bos: string; testOnEk: string }) {
  const hazir = duzey !== null && hedefler.length > 0
  const q = useQuery({
    queryKey: ['kural-etki-onizleme', duzey, hedefler, firmaId],
    queryFn: () => apiSend('POST', HARIC_ONIZLEME, { body: { duzey, hedefler, ...(firmaId !== null ? { firma_id: firmaId } : {}) } }),
    enabled: etkin && hazir && kilit === null,
    retry: false,
    staleTime: 0,
  })
  const etki = hazir ? kuralOnizlemeOku(q.data) : null
  return (
    <div className="dui-stack" data-testid={`${testOnEk}-onizleme`}>
      {kilit !== null ? (
        <p className="muted" data-testid={`${testOnEk}-kilit`}>
          <Icon name="lock" size={14} /> {`Etki önizlemesi kapalı: ${kilit}`}
        </p>
      ) : !hazir ? (
        <p className="muted">{bos}</p>
      ) : q.isLoading ? (
        <Skeleton label="Etki hesaplanıyor" />
      ) : q.isError ? (
        <p className="muted">{`Etki hesaplanamadı: ${errorText(q.error)}`}</p>
      ) : etki ? (
        <>
          <ChangeTotals layout="grid" label="Etki · önce → sonra" items={etkiHucreleri(etki.once, etki.sonra, null)} />
          <p className="muted" data-testid={`${testOnEk}-fark`}>
            {farkMetni(etki)}
          </p>
        </>
      ) : null}
    </div>
  )
}
