import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useApiGet } from '../api/query'
import { Button, Dialog, NoData, SectionHead } from '../ui'
import { URUN_ADI } from '../urun'
import { GelistiriciImzasi } from './GelistiriciImzasi'

/** scripts/ucuncu_taraf.py çıktısı (web/public/ucuncu-taraf.json) — derlemeyle /app/ altında yayınlanır. */
export interface Bilesen {
  ad: string
  surum: string
  lisans: string
  tur: 'python' | 'web'
}

async function bilesenleriGetir(signal: AbortSignal): Promise<Bilesen[]> {
  const r = await fetch(`${import.meta.env.BASE_URL}ucuncu-taraf.json`, { credentials: 'include', signal })
  if (!r.ok) throw new Error(`ucuncu-taraf.json ${r.status}`)
  return (await r.json()) as Bilesen[]
}

/**
 * Tur 94-A · kabuk kullanıcı menüsü "Hakkında": ürün adı, sürüm (GET /api/surum), geliştiren, lisans ve sorumluluk
 * tek cümle, açık kaynak bileşenler (ad · sürüm · lisans). Satırlar dl.dui-kv (ad solda, değer sağda); telefonda alt sayfa.
 */
export function Hakkinda() {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Button variant="ghost" icon="info" label="Hakkında" onClick={() => setOpen(true)} />
      {open && <HakkindaPenceresi onClose={() => setOpen(false)} />}
    </>
  )
}

function HakkindaPenceresi({ onClose }: { onClose: () => void }) {
  const surum = useApiGet('/api/surum')
  const bilesen = useQuery({ queryKey: ['ucuncu-taraf'], queryFn: ({ signal }) => bilesenleriGetir(signal), staleTime: Infinity })
  return (
    <Dialog
      open
      icon="info"
      title="Hakkında"
      altSayfa
      testId="hakkinda"
      onClose={onClose}
      actions={<Button onClick={onClose}>Kapat</Button>}
    >
      <dl className="dui-kv" aria-label="Ürün">
        <dt>Ürün</dt>
        <dd>{surum.data?.ad ?? URUN_ADI}</dd>
        <dt>Sürüm</dt>
        <dd className="dui-num" title={surum.data?.kaynak_sha ?? undefined}>
          {surum.data ? surum.data.surum : surum.isError ? <NoData /> : '…'}
        </dd>
        <dt>Geliştiren</dt>
        <dd>
          <GelistiriciImzasi />
        </dd>
        <dt>Lisans</dt>
        <dd>Ücretsiz kullanılabilir; satılamaz, başka adla dağıtılamaz. Tam metin: LICENSE</dd>
        <dt>Sorumluluk</dt>
        <dd>Olduğu gibi sunulur; hesaplar kaynak verinin doğruluğuna bağlıdır.</dd>
      </dl>
      <SectionHead title="Açık kaynak bileşenler" count={bilesen.data?.length ?? null} />
      {bilesen.data ? (
        <dl className="dui-kv" aria-label="Açık kaynak bileşenler">
          {bilesen.data.map((b) => (
            <BilesenSatiri key={`${b.tur}:${b.ad}`} b={b} />
          ))}
        </dl>
      ) : bilesen.isError ? (
        <NoData />
      ) : null}
    </Dialog>
  )
}

function BilesenSatiri({ b }: { b: Bilesen }) {
  return (
    <>
      <dt>{b.ad}</dt>
      <dd>
        <span className="dui-num">{b.surum}</span> · {b.lisans}
      </dd>
    </>
  )
}
