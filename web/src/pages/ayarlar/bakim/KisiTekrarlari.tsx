/**
 * Veri düzeltme › Benzer adlar › Tür: Kişi (Mesaj 38: "ad birleştirmenin tek yeri"). Kişi eşleme › Olası tekrarlar'ın
 * KOPYASI — Tur 53 P3; KisiEsleme.tsx'teki asıl bileşen P4'te oradan silinir. Uç değişmez: GET/POST /api/ekip/kisi-esleme
 * · POST …/{grup_id}/geri-al (docs/EKIP-API.md). Birleştirme kaydı değiştirmez, kişi kimliğini bağlar; her biri geri alınır.
 * "Bu değil" = öneriyi bu oturumda gizler (sunucuda ret kaydı yok).
 */
import { useState } from 'react'
import { useApiGet } from '../../../api/query'
import { errorText } from '../../../components/ErrorBox'
import { Button, Card, Checkbox, NoticeCard, StatusBadge, TextInput, UndoNotice, fmtInt, fmtOne } from '../../../ui'
import { QueryBlock } from '../../yonetim/durum'
import { useSend } from '../../yonetim/istek'
import type { GetResponse } from '../../../api/client'

type Ekran = GetResponse<'/api/ekip/kisi-esleme'>
type Oneri = Ekran['oneriler'][number]
const ESLEME = '/api/ekip/kisi-esleme' as const

const oneriAnahtari = (o: Oneri) => o.anahtarlar.join('|')

/** Benzer adlar'daki "Kişi" sayısı: sunucunun olası tekrar sayısı; okunamadıysa null ("veri yok", 0 değil). */
export function useKisiTekrarSayisi(): number | null {
  const q = useApiGet(ESLEME)
  const n = q.data?.olasi_tekrar
  return typeof n === 'number' ? n : null
}

export function KisiTekrarlari() {
  const q = useApiGet(ESLEME)
  return (
    <div data-testid="kisi-tekrarlari">
      <QueryBlock query={q} what="Kişi tekrarları">
        {(d) => <Tekrarlar d={d} />}
      </QueryBlock>
    </div>
  )
}

function Tekrarlar({ d }: { d: Ekran }) {
  const send = useSend()
  const [gizli, setGizli] = useState<Set<string>>(() => new Set())
  const [son, setSon] = useState<{ id: string; mesaj: string } | null>(null)
  const [hata, setHata] = useState<string | null>(null)
  const geriAl = async (id: string) => {
    setHata(null)
    try {
      await send('POST', '/api/ekip/kisi-esleme/{grup_id}/geri-al', { path: { grup_id: id } }, [ESLEME])
      setSon(null)
    } catch (err) {
      setHata(errorText(err))
    }
  }
  const birlestir = async (kanonik: string, yazimlar: string[]) => {
    setHata(null)
    try {
      const r = (await send('POST', ESLEME, { body: { kanonik, yazimlar } }, [ESLEME])) as { grup?: { id?: string }; etkilenen_kayit?: number } | undefined
      const id = r?.grup?.id
      if (id)
        setSon({
          id,
          mesaj: `${kanonik} · ${fmtInt(yazimlar.length)} yazım birleşti · ${fmtInt(r?.etkilenen_kayit) ?? '—'} kayıt`,
        })
    } catch (err) {
      setHata(errorText(err))
    }
  }
  const oneriler = d.oneriler.filter((o) => o.tur !== 'ayni_anahtar' && !gizli.has(oneriAnahtari(o)))
  const gruplar = d.gruplar.filter((g) => !g.geri_alindi)
  return (
    <div className="dui-stack">
      {hata && (
        <NoticeCard kind="hata" title="İşlem yapılamadı">
          {hata}
        </NoticeCard>
      )}
      {son && <UndoNotice message={son.mesaj} onUndo={() => void geriAl(son.id)} onDismiss={() => setSon(null)} seconds={30} />}
      {gruplar.map((g) => (
        <Card key={g.id} gap="tight" title={g.kanonik} right={<Button onClick={() => void geriAl(g.id)}>Geri al</Button>}>
          <span className="dui-card__sub">
            <StatusBadge kind="normal" icon="check">
              birleştirildi
            </StatusBadge>{' '}
            {`${fmtInt(g.yazimlar.length)} yazım · ${fmtInt(g.etkilenen_kayit)} kayıt · ${g.yazimlar.join(', ')}`}
          </span>
        </Card>
      ))}
      {oneriler.length === 0 && gruplar.length === 0 && <NoticeCard kind="gercek-sifir" title="Olası tekrarlı ad yok" />}
      {oneriler.map((o) => (
        <OneriKarti key={oneriAnahtari(o)} o={o} onBirlestir={birlestir} onGizle={() => setGizli((s) => new Set(s).add(oneriAnahtari(o)))} />
      ))}
    </div>
  )
}

function OneriKarti({ o, onBirlestir, onGizle }: { o: Oneri; onBirlestir: (kanonik: string, yazimlar: string[]) => Promise<void>; onGizle: () => void }) {
  const [secili, setSecili] = useState<Set<string>>(() => new Set(o.yazimlar))
  const [kanonik, setKanonik] = useState(o.yazimlar[0] ?? '')
  const [mesgul, setMesgul] = useState(false)
  const secilenler = o.yazimlar.filter((y) => secili.has(y))
  const gecerli = secilenler.length >= 2 && kanonik.trim() !== ''
  return (
    <div data-testid="esleme-oneri">
      <Card
        gap="tight"
        title={o.yazimlar[0] ?? '—'}
        info={`${o.neden} · güven ${fmtOne(o.guven) ?? '—'}${o.otomatik ? ' · otomatik öneri' : ''}`}
        right={
          <span className="dui-toolbar">
            {/* Tur 31-C: kısa biçim birden çok kişiye uyuyor (güven 0,5) — sessiz rozet; nedeni (i) içinde */}
            {o.belirsiz === true && (
              <StatusBadge kind="bos" icon="help">
                belirsiz eşleşme
              </StatusBadge>
            )}
            <span className="dui-num">{`${fmtInt(o.yazimlar.length)} yazım · ${fmtInt(o.kayit)} kayıt`}</span>
          </span>
        }
      >
        <div className="dui-stack">
          {o.yazimlar.map((y) => (
            <Checkbox
              key={y}
              label={y}
              checked={secili.has(y)}
              onChange={() =>
                setSecili((s) => {
                  const n = new Set(s)
                  if (n.has(y)) n.delete(y)
                  else n.add(y)
                  return n
                })
              }
            />
          ))}
          <label className="dui-field">
            <span className="dui-field__label">Görünen ad</span>
            <TextInput aria-label="Görünen ad" value={kanonik} maxLength={200} onChange={(e) => setKanonik(e.target.value)} />
          </label>
          <span className="dui-toolbar">
            <Button variant="ghost" onClick={onGizle}>
              Bu değil
            </Button>
            <Button
              variant="primary"
              disabled={!gecerli || mesgul}
              onClick={() => {
                setMesgul(true)
                void onBirlestir(kanonik.trim(), secilenler).finally(() => setMesgul(false))
              }}
            >
              Birleştir
            </Button>
          </span>
        </div>
      </Card>
    </div>
  )
}
