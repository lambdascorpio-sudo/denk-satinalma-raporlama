/**
 * Tur 53 P0a (Mesaj 38 ayarlar-ana-notes §3) — Ayarlar yan menüsü. 220 px akordeon: TEK grup açık (etkin bölümün grubu;
 * başka grup başlığına basınca o açılır, gezinme olmaz). Kapalı grupta yalnız bölüm sayısı. Tepede arama (`/`).
 * 1024 altı: akordeon yerine açılır liste (Grup › Bölüm). Menü kayıt defterinden (kayit.ts) üretilir.
 * Sayılar yalnız zaten istenen listelerden (ek istek yok); bilinmiyorsa yazılmaz (0 yazılmaz).
 */
import { useId, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { useApiGet } from '../../../api/query'
import { Button, Icon, MQ_NAV_BOTTOM, MQ_PHONE, Select, TelefonSecici, useMedia } from '../../../ui'
import { bolumYolu, gorunurGruplar, grubunBolumleri, useAyarErisimi, type AyarBolumu, type AyarSayaci } from '../kayit'
import type { AyarGrubuAnahtari } from '../yonlendirme'
import { AyarAra } from './AyarAra'

/** Tur 53 P2: yönetici-yalnız uçlar yalnız yöneticide istenir (devir kullanıcısında 403 üretilmez, sayı yazılmaz). */
function useSayaclar(yonetici: boolean, iceriAktar: boolean): Record<AyarSayaci, number | null> {
  const users = useApiGet('/api/auth/users', undefined, { enabled: yonetici })
  const backups = useApiGet('/api/settings/backups', undefined, { enabled: yonetici })
  const profiller = useApiGet('/api/auth/profiller', undefined, { enabled: yonetici })
  const profilN = (profiller.data as { profiller?: unknown } | undefined)?.profiller
  const elle = useApiGet('/api/veri-duzeltme/elle', undefined, { enabled: iceriAktar })
  const elleN = (elle.data as { toplam_acik?: unknown } | undefined)?.toplam_acik
  return {
    kullanici: Array.isArray(users.data) ? users.data.length : null,
    yedek: Array.isArray(backups.data) ? backups.data.length : null,
    profil: Array.isArray(profilN) ? profilN.length : null,
    elle: typeof elleN === 'number' ? elleN : null,
  }
}

export function AyarMenu({ aktif }: { aktif: AyarBolumu }) {
  const dar = useMedia(MQ_NAV_BOTTOM)
  const telefon = useMedia(MQ_PHONE)
  const er = useAyarErisimi()
  const sayac = useSayaclar(er.yonetici, er.iceriAktar)
  const gruplar = gorunurGruplar(er)
  const navigate = useNavigate()
  const id = useId()
  const aktifYol = bolumYolu(aktif)
  // elle açılan grup yalnız o bölümdeyken geçerli: bölüm değişince etkin bölümün grubu açılır (effect yok)
  const [elle, setElle] = useState<{ icin: string; grup: AyarGrubuAnahtari | null } | null>(null)
  const acik = elle?.icin === aktifYol ? elle.grup : aktif.grup

  // Tur 86: telefonda tek satır seçici; ana sayfa bağı ve arama alt sayfanın üstünde
  if (telefon)
    return (
      <nav className="dui-ayar-menu dui-ayar-menu--telefon dui-tel-secici-nav" aria-label="Ayarlar bölümleri">
        <TelefonSecici
          ad="Ayar"
          // Tur 88-A: seçici şeritte sayfa adıdır; grubun "Tümü" bölümü başlıkta grubun adıyla yazılır ("Tümü ▾" ad değil)
          secili={aktif.anahtar === 'tumu' ? (gruplar.find((g) => g.anahtar === aktif.grup)?.ad ?? aktif.ad) : aktif.ad}
          deger={aktifYol}
          secenekler={gruplar.flatMap((g) => grubunBolumleri(g.anahtar, er).map((b) => ({ value: bolumYolu(b), label: `${g.ad} › ${b.ad}` })))}
          onSec={(yol) => void navigate(yol)}
          ust={
            <>
              <Link className="dui-ayar-menu__ana" to="/ayarlar">
                <Icon name="arrow-left" size={16} />
                <span>Ayarlar ana sayfa</span>
              </Link>
              <AyarAra />
            </>
          }
          testId="ayar-secici"
          baslik
        />
      </nav>
    )

  if (dar)
    return (
      <nav className="dui-ayar-menu dui-ayar-menu--dar" aria-label="Ayarlar bölümleri">
        <Link className="dui-ayar-menu__ana" to="/ayarlar">
          <Icon name="arrow-left" size={16} />
          <span>Ayarlar</span>
        </Link>
        <Select
          aria-label="Ayarlar bölümü"
          value={aktifYol}
          onChange={(e) => void navigate(e.target.value)}
          options={gruplar.flatMap((g) => grubunBolumleri(g.anahtar, er).map((b) => ({ value: bolumYolu(b), label: `${g.ad} › ${b.ad}` })))}
        />
        <AyarAra />
      </nav>
    )

  return (
    <nav className="dui-ayar-menu" aria-label="Ayarlar bölümleri">
      <Link className="dui-ayar-menu__ana" to="/ayarlar">
        Ayarlar
      </Link>
      <AyarAra />
      <ul className="dui-ayar-menu__gruplar">
        {gruplar.map((g) => {
          const bolumler = grubunBolumleri(g.anahtar, er)
          const ac = acik === g.anahtar
          const listeId = `${id}-${g.anahtar}`
          return (
            <li key={g.anahtar} className="dui-ayar-menu__grup">
              <Button
                variant="ghost"
                icon={g.ikon}
                className="dui-ayar-menu__grupbas"
                aria-expanded={ac}
                aria-controls={listeId}
                onClick={() => setElle({ icin: aktifYol, grup: ac ? null : g.anahtar })}
              >
                <span className="dui-ayar-menu__grupad">{g.ad}</span>
                {!ac && (
                  <span className="dui-ayar-menu__sayi dui-num" aria-label={`${bolumler.length} bölüm`}>
                    {bolumler.length}
                  </span>
                )}
                <Icon name={ac ? 'chevron-up' : 'chevron-down'} size={14} />
              </Button>
              <ul id={listeId} className="dui-ayar-menu__liste" hidden={!ac}>
                {bolumler.map((b) => {
                  const on = b.grup === aktif.grup && b.anahtar === aktif.anahtar
                  const n = b.sayac ? sayac[b.sayac] : null
                  return (
                    <li key={b.anahtar}>
                      <Link
                        to={bolumYolu(b)}
                        className={on ? 'dui-sidenav__item dui-sidenav__item--on' : 'dui-sidenav__item'}
                        aria-current={on ? 'page' : undefined}
                        title={b.amac}
                      >
                        <Icon name={b.ikon} size={16} />
                        <span className="dui-sidenav__label">{b.ad}</span>
                        {typeof n === 'number' && <span className="dui-sidenav__count dui-num">{n.toLocaleString('tr-TR')}</span>}
                      </Link>
                    </li>
                  )
                })}
              </ul>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
