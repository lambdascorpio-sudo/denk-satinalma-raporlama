"""Onay zinciri çözümleyici — TEK yardımcı (Tur 31-A).

Biçim TANIMA (parametre değil): metin `||` ile parçalara bölünür; her parça `N - ad / gg.aa.yyyy ss:dd:nn`. Parça kalıbı
mevcut sipariş çekmecesi/uyum çözümleyicisinin kalıbıdır (app.routers.analytics._ONAY_ADIMI) — iki kural yazılmaz.
- Boş ad ya da yer tutucu zaman (1990 öncesi, ör. 01.01.1975; 2100 ve sonrası, ör. 01.01.2100) = o kademe HENÜZ
  ONAYLAMADI: adım döner ama `onaylandi=False`, `zaman=None` (onay sayılmaz). Geçersiz tarih (31.02) de onay sayılmaz.
- BOŞ AD + GERÇEK TARİH (Tur 31-C kararı): onay SAYILMAZ — onayı kime yazacağımız bilinmez; adım bekleyen
  (`onaylandi=False`, `zaman=None`) olur, sonraki kademe "önceki onaysız" nedeniyle süre almaz.
- AYKIRI TARİH: `bugün + AYKIRI_GELECEK_GUN` sonrasındaki zaman (ör. 2099) onay sayılmaz, adım `aykiri=True` ve
  `aykiri` sayacına girer; kademe süresi `AZAMI_KADEME_GUN`'ü aşarsa süreye girmez, `neden='aykiri'` (sayaç).
- Kalıba uymayan dolu parça sessizce atlanmaz: `ayristirilamadi` sayacına girer (kapsam şeridinde görünür). Kalıba
  uyan parçanın ARDINDA kalan metin de (ör. tek '|' ile yapışmış sonraki kademe) atılmaz: aynı sayaca girer.
Kademe süresi (gün, kesirli): bu kademenin zamanı − bir önceki kademenin zamanı; 1. kademede − sipariş tarihi
(dönem tarihi: sipariş tarihi, yoksa onay tarihi). Önceki kademe onaysızsa / sipariş tarihi yoksa süre YOK (neden
döner); negatif süre atlanır ve `negatif` nedeniyle sayılır."""
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

GERCEK_ALT_YIL = 1990          # database.MIN_REAL_DATE ile aynı eşik (1975 yer tutucusu)
AYKIRI_GELECEK_GUN = 365       # bugünden bu kadar gün sonrası onay zamanı olamaz (yer tutucu/aykırı)
AZAMI_KADEME_GUN = 730         # bir kademede bundan uzun bekleme aykırı sayılır: süreye girmez, sayılır


def _ust_yil() -> int:
    from app.services.analytics.uyum import YER_TUTUCU_YIL      # 2100: tek tanım uyum modülünde
    return YER_TUTUCU_YIL


def _kalip():
    from app.routers.analytics import _ONAY_ADIMI                # döngüsel içe aktarma: çağrı anında
    return _ONAY_ADIMI


def zinciri_coz(metin: Any, simdi: Optional[datetime] = None) -> Dict[str, Any]:
    """approval_info → {"adimlar": [{kademe, kisi|None, zaman|None, onaylandi, aykiri}], "ayristirilamadi": n}.
    Kademe sırasıyla. `simdi`: aykırı gelecek tavanının dayanağı (test için; varsayılan şimdi)."""
    if metin is None or not str(metin).strip():
        return {"adimlar": [], "ayristirilamadi": 0}
    kalip, ust = _kalip(), _ust_yil()
    tavan = (simdi or datetime.now()) + timedelta(days=AYKIRI_GELECEK_GUN)
    adimlar: List[Dict[str, Any]] = []
    bozuk = 0
    for parca in str(metin).split("||"):
        p = parca.strip()
        if not p:
            continue
        m = kalip.match(p)
        if not m:
            bozuk += 1
            continue
        if p[m.end():].strip():                                  # ardında kalan metin sessizce atılmaz
            bozuk += 1
        ad = m.group(2).strip() or None
        zaman: Optional[datetime]
        try:
            if not m.group(3).isascii():
                raise ValueError
            zaman = datetime(int(m.group(6)), int(m.group(5)), int(m.group(4)),
                             int(m.group(7)), int(m.group(8)), int(m.group(9)))
        except ValueError:
            zaman = None
        if zaman is not None and not (GERCEK_ALT_YIL <= zaman.year < ust):
            zaman = None
        ayk = zaman is not None and zaman > tavan
        if ad is None or ayk:                                    # boş ad / aykırı gelecek: onay değil (karar)
            zaman = None
        adimlar.append({"kademe": int(m.group(1)), "kisi": ad, "zaman": zaman,
                        "onaylandi": ad is not None and zaman is not None, "aykiri": ayk})
    adimlar.sort(key=lambda a: a["kademe"])
    return {"adimlar": adimlar, "ayristirilamadi": bozuk}


def _gun(a: datetime, b: datetime) -> float:
    return round((a - b).total_seconds() / 86400, 6)


def kademe_sureleri(adimlar: List[Dict[str, Any]], siparis_tarihi: Optional[str],
                    azami_gun: float = AZAMI_KADEME_GUN) -> List[Dict[str, Any]]:
    """Onaylanmış her adım için {kademe, kisi, zaman, gun|None, neden|None}. neden: 'negatif' · 'onceki_onaysiz' ·
    'siparis_tarihi_yok' · 'aykiri' (süre > azami_gun)."""
    bas: Optional[datetime] = None
    if siparis_tarihi:
        try:
            bas = datetime.strptime(str(siparis_tarihi)[:10], "%Y-%m-%d")
        except ValueError:
            bas = None
    kademe = {a["kademe"]: a for a in adimlar}
    out = []
    for a in adimlar:
        if not a["onaylandi"]:
            continue
        onceki_zaman, neden = None, None
        if a["kademe"] <= 1 or (a["kademe"] - 1) not in kademe:
            onceki_zaman = bas
            neden = None if bas is not None else "siparis_tarihi_yok"
            if a["kademe"] > 1:                                  # önceki kademe metinde yok: zincir eksik
                onceki_zaman, neden = None, "onceki_onaysiz"
        else:
            o = kademe[a["kademe"] - 1]
            onceki_zaman = o["zaman"] if o["onaylandi"] else None
            neden = None if onceki_zaman is not None else "onceki_onaysiz"
        gun = None
        if onceki_zaman is not None:
            g = _gun(a["zaman"], onceki_zaman)
            if g < 0:
                neden = "negatif"
            elif g > azami_gun:
                neden = "aykiri"
            else:
                gun = round(g, 4)
        out.append({"kademe": a["kademe"], "kisi": a["kisi"], "zaman": a["zaman"], "gun": gun, "neden": neden})
    return out
