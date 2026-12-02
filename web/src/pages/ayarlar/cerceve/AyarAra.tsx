/**
 * Tur 53 P0a (Mesaj 38 ayarlar-ana-notes §4) — Ayarlarda arama. Ad, eşanlamlı ve açıklama üzerinde (kayit.ts ayarAra).
 * Sonuç = yol + ad (+ neden eşleşti). ↑/↓ seçer, ↵ bölüme gider ve `?vurgu=<bölüm>` ekler (çerçeve 2 sn vurgular).
 * Kısayol `/`: yazı alanında değilken arama kutusuna odaklanır. Sonuç listesi açılır katmandır (en çok 8 satır, kaymaz).
 */
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { Input, Kbd } from '../../../ui'
import { ayarAra, bolumYolu, useAyarErisimi, type AramaSonucu } from '../kayit'

const EN_COK = 8

function yaziAlani(el: EventTarget | null): boolean {
  if (!(el instanceof HTMLElement)) return false
  return el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)
}

function neden(s: AramaSonucu): string | null {
  if (s.neden === 'esanlamli') return `“${s.eslesen ?? ''}”`
  if (s.neden === 'aciklama') return s.bolum.amac
  return null
}

export function AyarAra({ testId = 'ayar-ara' }: { testId?: string }) {
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const [secili, setSecili] = useState(0)
  const [acik, setAcik] = useState(false)
  const ref = useRef<HTMLInputElement>(null)
  const id = useId()
  // Tur 53 P2: yönetici-dışı (devir) kullanıcı aramada yalnız izinli bölümleri bulur
  const er = useAyarErisimi()
  const sonuclar = useMemo(() => ayarAra(q, er).slice(0, EN_COK), [q, er])
  const gorunur = acik && q.trim() !== ''
  const aktif = Math.min(secili, Math.max(0, sonuclar.length - 1))

  useEffect(() => {
    const tus = (e: KeyboardEvent) => {
      if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey || yaziAlani(e.target)) return
      e.preventDefault()
      ref.current?.focus()
    }
    document.addEventListener('keydown', tus)
    return () => document.removeEventListener('keydown', tus)
  }, [])

  const git = (s: AramaSonucu | undefined) => {
    if (!s) return
    setQ('')
    setAcik(false)
    void navigate(bolumYolu(s.bolum, { vurgu: s.bolum.anahtar }))
  }

  return (
    <div className="dui-ayar-ara" data-testid={testId}>
      <Input
        icon="search"
        label="Ayarlarda ara"
        inputRef={ref}
        type="search"
        placeholder="Ayarlarda ara"
        value={q}
        role="combobox"
        aria-expanded={gorunur}
        aria-controls={`${id}-liste`}
        aria-autocomplete="list"
        aria-activedescendant={gorunur && sonuclar.length ? `${id}-${aktif}` : undefined}
        onChange={(e) => {
          setQ(e.target.value)
          setSecili(0)
          setAcik(true)
        }}
        onFocus={() => setAcik(true)}
        onBlur={() => setAcik(false)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') {
            e.preventDefault()
            setSecili(Math.min(aktif + 1, sonuclar.length - 1))
          } else if (e.key === 'ArrowUp') {
            e.preventDefault()
            setSecili(Math.max(aktif - 1, 0))
          } else if (e.key === 'Enter') {
            e.preventDefault()
            git(sonuclar[aktif])
          } else if (e.key === 'Escape') {
            setQ('')
            setAcik(false)
          }
        }}
      />
      {!q && (
        <span className="dui-ayar-ara__kisayol" aria-hidden="true">
          <Kbd>/</Kbd>
        </span>
      )}
      {gorunur && (
        <ul className="dui-ayar-ara__liste" role="listbox" id={`${id}-liste`} aria-label="Ayar arama sonuçları">
          {sonuclar.length === 0 ? (
            <li className="dui-ayar-ara__yok" role="option" aria-selected={false} aria-disabled="true">
              Eşleşen ayar yok
            </li>
          ) : (
            sonuclar.map((s, i) => (
              <li
                key={`${s.bolum.grup}/${s.bolum.anahtar}`}
                id={`${id}-${i}`}
                role="option"
                aria-selected={i === aktif}
                className={i === aktif ? 'dui-ayar-ara__sonuc dui-ayar-ara__sonuc--on' : 'dui-ayar-ara__sonuc'}
                onMouseDown={(e) => {
                  e.preventDefault()
                  git(s)
                }}
              >
                <span className="dui-ayar-ara__yol">{s.grup.ad} ›</span>{' '}
                <span className="dui-ayar-ara__ad">{s.bolum.ad}</span>
                {neden(s) && <span className="dui-ayar-ara__neden">{neden(s)}</span>}
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  )
}
