"""Tur 68-B hız: sonuç BİREBİR aynı kalır.

  K  veri_duzeltme.kumele (aday sayımı Counter + sıralı üçlü listesi) = Tur 68-B ÖNCESİ gövde (aşağıda birebir kopya),
     rastgele uydurma ad kümelerinde (şirket / ürün, VKN'li / VKN'siz, öncelikli / önceliksiz) çıktı eşit.
  J  hazir_raporlar._kodla = fastapi jsonable_encoder (yalın ağaç + Enum / datetime / Decimal / set / dataclass /
     pydantic / "_sa" anahtarı / sayı-Enum anahtarı); json baytları eşit.
  KR kasten kırmızı: karşılaştırıcı duyarlı — bozuk eş (üçlü tavanı 3, "_sa" atlaması yok) FARK verir.
Veriler uydurma."""
import dataclasses
import datetime as dt
import enum
import json
import random
from collections import defaultdict
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import pytest
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel

from app.services import hazir_raporlar as H
from app.services import veri_duzeltme as V
from app.services.veri_duzeltme import (BENZERLIK_ESIK, ORTAK_UCLU_TAVAN, _govde, _ucluler, ad_benzerligi,
                                        ad_benzerligi_anahtari, kimlik_vkn, numara_anahtari)


def _kumele_eski(adlar: Dict[int, str], sirket: bool, esik: float = BENZERLIK_ESIK,
           oncelik: Optional[Dict[int, Any]] = None, vkn: Optional[Dict[int, Any]] = None) -> List[List[int]]:
    """Tur 68-B öncesi kumele — gövde birebir (referans)."""
    vk = {i: numara_anahtari(kimlik_vkn(v)) for i, v in (vkn or {}).items()}     # KPI H1: yalnız geçerli VKN
    anahtar = {i: ad_benzerligi_anahtari(v) for i, v in adlar.items()}
    anahtar = {i: (k, vk.get(i)) for i, k in anahtar.items() if k}
    ayni: Dict[Tuple[str, Optional[str]], List[int]] = defaultdict(list)
    for i, k in sorted(anahtar.items(), key=lambda x: x[0]):
        ayni[k].append(i)
    onc = oncelik or {}

    def sira(k):
        return max((onc.get(i, 0), -i) for i in ayni[k])

    def uyumlu(a, b) -> bool:
        return a[1] is None or b[1] is None or a[1] == b[1]

    def dsira(k):          # düğümlerin kararlı sırası (None VKN karşılaştırılabilir)
        return (k[0], k[1] or "")

    ad_dugum: Dict[str, List] = defaultdict(list)
    for k in ayni:
        ad_dugum[k[0]].append(k)
    dizin: Dict[str, List[str]] = defaultdict(list)
    uclu = {}
    for a in ad_dugum:
        uclu[a] = _ucluler(_govde(a) if sirket else a) | _ucluler(a)
        for u in uclu[a]:
            dizin[u].append(a)
    komsu: Dict[Any, Dict[Any, float]] = defaultdict(dict)

    def bagla(x, y, b):
        for kx in ad_dugum[x]:
            for ky in ad_dugum[y]:
                if kx != ky and uyumlu(kx, ky):
                    komsu[kx][ky] = komsu[ky][kx] = b

    for a in ad_dugum:
        bagla(a, a, 1.0)                        # aynı gevşek ad, uyumlu VKN (ya da VKN'siz) düğümler
        aday = defaultdict(int)
        for u in uclu[a]:
            lst = dizin[u]
            if len(lst) > ORTAK_UCLU_TAVAN:
                continue
            for o in lst:
                if o > a:
                    aday[o] += 1
        for o, ortak in aday.items():
            if 2 * ortak / (len(uclu[a]) + len(uclu[o])) < 0.4:
                continue
            b = ad_benzerligi(a, o, sirket)
            if b >= esik:
                bagla(a, o, b)
    # VKN'siz düğümün tercih ettiği VKN'li komşu: en benzer (eşitse öncelikli)
    tercih = {}
    for k in ayni:
        if k[1] is None:
            vk_komsu = [(b, sira(o), o) for o, b in komsu.get(k, {}).items() if o[1] is not None]
            if vk_komsu:
                tercih[k] = max(vk_komsu, key=lambda t: (t[0], t[1]))[2]
    atanan: set = set()
    out = []
    for k in sorted(ayni, key=lambda x: (sira(x), dsira(x)), reverse=True):
        if k in atanan:
            continue
        uye, kume_vkn = [k], k[1]
        for o in sorted(komsu.get(k, {}), key=lambda o: (-komsu[k][o], dsira(o))):
            if o in atanan:
                continue
            if o[1] is not None and kume_vkn is not None and o[1] != kume_vkn:
                continue                         # kümede başka dolu VKN var → ayrı küme
            if o[1] is None and o in tercih:
                t = tercih[o]
                if t not in atanan and t[1] != kume_vkn and komsu[o][t] > komsu[k][o]:
                    continue                     # daha benzer VKN'li düğümün kümesine bırak
            uye.append(o)
            if o[1] is not None:
                kume_vkn = o[1]
        atanan.update(uye)
        ids = sorted(i for x in uye for i in ayni[x])
        if len(ids) > 1:
            out.append(ids)
    return sorted(out)


KOKLER = ["REMTA MAKİNA", "ÖZTÜRK AMBALAJ", "DENİZ ELEKTRİK", "ŞAHİN KİMYA", "YILDIZ BOYA", "KUTU FİNCAN", "ZARF FİNCAN",
          "MAKİNE BAKIM", "BİNA BAKIM", "VİDA M8X20", "VİDA M 8X20", "VİDA M10X20", "ÇELİK PROFİL", "CELIK PROFIL",
          "ANADOLU LOJİSTİK", "EGE TEKSTİL", "KARDEŞLER İNŞAAT", "ELEKT MALZEME", "ELEKTRİK MALZEME"]
EKLER = ["", " SAN TİC LTD ŞTİ", " A.Ş.", " LTD", " VE TİC", " SAN. TİC. A.Ş."]


def _bozuk(s, r):
    s = list(s)
    for _ in range(r.randint(0, 2)):
        k = r.randrange(len(s))
        islem = r.randint(0, 3)
        if islem == 0:
            del s[k]
        elif islem == 1:
            s.insert(k, r.choice("AEIKLMNRST"))
        elif islem == 2 and k + 1 < len(s):
            s[k], s[k + 1] = s[k + 1], s[k]
        else:
            s[k] = s[k].lower()
    return "".join(s) or "X"


def _veri(tohum, n):
    r = random.Random(tohum)
    adlar, vkn, onc = {}, {}, {}
    for i in range(1, n + 1):
        adlar[i] = _bozuk(r.choice(KOKLER), r) + r.choice(EKLER) + (f" {r.randint(1, 3)}" if r.random() < 0.1 else "")
        vkn[i] = r.choice([None, None, "1111111111", "2222222222", "0000000000", "", " 33 33 "])
        if r.random() < 0.7:
            onc[i] = r.randint(0, 5)
    return adlar, vkn, onc


@pytest.mark.parametrize("tohum", range(12))
def test_K_kumele_eski_govdeyle_birebir(tohum):
    adlar, vkn, onc = _veri(tohum, 60 + 25 * tohum)
    for sirket, vk in ((True, vkn), (False, None), (True, None)):
        for oncelik in (onc, None):
            for esik in (BENZERLIK_ESIK, 0.7):
                assert V.kumele(adlar, sirket, esik, oncelik, vk) == _kumele_eski(adlar, sirket, esik, oncelik, vk)


def test_KR_kumele_karsilastirici_duyarli(monkeypatch):
    """Kasten kırmızı: üçlü tavanı 3'e çekilmiş (aday üretimi bozuk) yeni gövde referanstan AYRILMALI."""
    monkeypatch.setattr(V, "ORTAK_UCLU_TAVAN", 3)
    fark = 0
    for tohum in range(6):
        adlar, vkn, onc = _veri(tohum, 120)
        fark += V.kumele(adlar, True, BENZERLIK_ESIK, onc, vkn) != _kumele_eski(adlar, True, BENZERLIK_ESIK, onc, vkn)
    assert fark > 0


class Renk(enum.Enum):
    KIRMIZI = "k"
    MAVI = 2


class Ad(str, enum.Enum):
    SA = "_sa_gizli"
    NORMAL = "normal"


@dataclasses.dataclass
class Nokta:
    x: int
    y: Any


class Model(BaseModel):
    a: int
    b: Optional[str] = None


def _agac(r, derin=0):
    yalin = [1, -7, 0, 3.25, 1e300, True, False, None, "metin", "", "_sa_anahtar_degil", 2 ** 70]
    if derin > 3:
        return r.choice(yalin)
    t = r.randint(0, 12)
    if t < 5:
        return r.choice(yalin)
    if t == 5:
        return {r.choice(["a", "b", "_sa_x", "_saçma", 1, 2, None, True, 2.5, Renk.MAVI, Ad.SA, Ad.NORMAL]): _agac(r, derin + 1)
                for _ in range(r.randint(0, 4))}
    if t == 6:
        return [_agac(r, derin + 1) for _ in range(r.randint(0, 4))]
    if t == 7:
        return tuple(_agac(r, derin + 1) for _ in range(r.randint(0, 3)))
    if t == 8:
        return r.choice([Renk.KIRMIZI, Renk.MAVI, Ad.NORMAL, dt.date(2025, 3, 1), dt.datetime(2025, 3, 1, 10, 5),
                         Decimal("1.50"), Decimal("7"), {"tek"}, frozenset({4})])
    if t == 9:
        return Nokta(r.randint(0, 3), _agac(r, derin + 1))
    if t == 10:
        return Model(a=r.randint(0, 9), b=r.choice([None, "x"]))
    if t == 11:
        return defaultdict(int, {"d": r.randint(0, 3)})
    return {"ic": {"liste": [_agac(r, derin + 1) for _ in range(2)], "_sa": 1}}


def _bayt(v):
    return json.dumps(v, ensure_ascii=False, allow_nan=True, separators=(",", ":")).encode()


@pytest.mark.parametrize("tohum", range(400))
def test_J_kodla_jsonable_encoder_birebir(tohum):
    v = _agac(random.Random(tohum))
    assert _bayt(H._kodla(v)) == _bayt(jsonable_encoder(v))


def test_J_kodla_yeni_agac_kaynaga_dokunmaz():
    kaynak = {"a": [1, {"b": 2}], "t": (1, 2)}
    out = H._kodla(kaynak)
    out["a"][1]["b"] = 99
    assert kaynak == {"a": [1, {"b": 2}], "t": (1, 2)}


def test_KR_kodla_karsilastirici_duyarli():
    """Kasten kırmızı: "_sa" atlaması olmayan bozuk eş karşılaştırıcıda FARK verir."""
    def bozuk(v):
        if isinstance(v, dict):
            return {k: bozuk(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [bozuk(x) for x in v]
        return jsonable_encoder(v)
    v = {"_sa_x": 1, "a": [{"_sa": 2}]}
    assert _bayt(bozuk(v)) != _bayt(jsonable_encoder(v))
    assert _bayt(H._kodla(v)) == _bayt(jsonable_encoder(v))
