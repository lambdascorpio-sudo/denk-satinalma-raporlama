"""K5 — sütunlar arası kısıtlar (en güçlü kanıt; yapay zekâ YOK).

Her kısıt satır satır sınanır ve `Iliski` döner: hangi sütun hangi rolde, kaç satırda tuttu, kanıt metni. Kısıt
BAŞLIĞA bakmaz — başlık yalan söylese de (miktar ↔ birim fiyat yer değiştirmiş) değerler arasındaki ilişki değişmez.

Kanıt güveni satır sayısıyla ölçeklenir: `guclu` yalnız n ≥ GUCLU_ASGARI_SATIR ve oran ≥ eşik iken. Az satırda
(< 20) kısıt yalnız ZAYIF kanıttır (tasarım: "<20 satırda KESİN yalnız başlık TAM + içerik uyumuyla")."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from app.services.tanima.profil import TL_KODLARI, SutunProfili, sayi_metni
from app.services.importer import _norm_words

GUCLU_ASGARI_SATIR = 20
ESIK = 0.90                     # satırların ≥%90'ı
TOLERANS = 0.01                 # ±%1
KDV_CARPANLARI = (1.0, 1.01, 1.08, 1.10, 1.18, 1.20)   # %0/1/8/10/18/20 (eski oranlar eski dökümler için)
ON_KONTROL = 30                 # üçlü aramada ilk 30 ortak satır ön elemesi (hız)


@dataclass
class Iliski:
    tur: str                                # carpim | kdv | kur_para | gelen_miktar | bakiye | tarih_sirasi | baslik_kalem
    roller: Dict[str, int]                  # rol → sütun
    tutan: int                              # kısıtı sağlayan satır
    n: int                                  # sınanan satır
    metin: str
    ek: Dict = field(default_factory=dict)

    @property
    def oran(self) -> float:
        return self.tutan / self.n if self.n else 0.0

    @property
    def guclu(self) -> bool:
        return self.n >= GUCLU_ASGARI_SATIR and self.oran >= ESIK

    @property
    def guven(self) -> float:
        """0–1: oran × satır ölçeği (20 satırda tam)."""
        return round(self.oran * min(1.0, self.n / GUCLU_ASGARI_SATIR), 3)


def yakin(a: float, b: float, tol: float = TOLERANS) -> bool:
    """±%1 (kuruş yuvarlaması için en az 0,02 mutlak pay)."""
    return abs(a - b) <= max(tol * max(abs(a), abs(b)), 0.02)


def _sayisal(profiller: List[SutunProfili], asgari_farkli: int = 3) -> List[SutunProfili]:
    return [p for p in profiller
            if p.dolu and p.oran(p.sayi_say) >= 0.8 and p.tekil >= asgari_farkli]


def _oran_metni(tutan: int, n: int) -> str:
    return f"{sayi_metni(tutan)}/{sayi_metni(n)} satırda"


# ─── miktar × birim fiyat ≈ tutar ─────────────────────────────────────────────

def carpim_iliskileri(profiller: List[SutunProfili]) -> List[Iliski]:
    """x × y ≈ z (±%1) satırların ≥%90'ında. x,y sırasızdır (çarpma değişmeli) — hangisinin miktar olduğu
    içerik kanıtıyla (tamsayı oranı, gelen miktar ≤ miktar) ayrı belirlenir. Önemsiz çözüm elenir: bir çarpan
    hep 1 ise z = diğer çarpan olur; z'nin iki çarpandan da satırların ≥%30'unda farklı olması gerekir."""
    say = _sayisal(profiller)
    out: List[Iliski] = []
    for ai in range(len(say)):
        for bi in range(ai + 1, len(say)):
            a, b = say[ai], say[bi]
            for c in say:
                if c is a or c is b:
                    continue
                satirlar = [(x, y, z) for x, y, z in zip(a.sayilar, b.sayilar, c.sayilar)
                            if x is not None and y is not None and z is not None and x and y and z]
                if len(satirlar) < 5:
                    continue
                on = satirlar[:ON_KONTROL]
                if sum(yakin(x * y, z) for x, y, z in on) < ESIK * len(on):
                    continue
                tutan = sum(yakin(x * y, z) for x, y, z in satirlar)
                if tutan < ESIK * len(satirlar):
                    continue
                farkli = sum(not yakin(z, x) and not yakin(z, y) for x, y, z in satirlar)
                if farkli < 0.3 * len(satirlar):
                    continue
                out.append(Iliski("carpim", {"x": a.sutun, "y": b.sutun, "z": c.sutun}, tutan, len(satirlar),
                                  f"'{a.baslik}' × '{b.baslik}' ≈ '{c.baslik}' {_oran_metni(tutan, len(satirlar))} ±%1 içinde"))
    return out


# ─── KDV dahil ≈ hariç × {1,01; 1,10; 1,20} ────────────────────────────────────

def kdv_iliskileri(profiller: List[SutunProfili]) -> List[Iliski]:
    """d / h ∈ KDV çarpanları (±%0,5) satırların ≥%90'ında VE satırların ≥%50'sinde d > h (iki eş sütun elenir).
    Yön belirlidir: dahil ≥ hariç."""
    say = _sayisal(profiller)
    out = []
    for h in say:
        for d in say:
            if h is d:
                continue
            satirlar = [(x, y) for x, y in zip(h.sayilar, d.sayilar) if x and y and x > 0 and y > 0]
            if len(satirlar) < 5:
                continue
            tutan = sum(any(abs(y / x - k) <= 0.005 * k for k in KDV_CARPANLARI) for x, y in satirlar)
            buyuk = sum(y > x * 1.005 for x, y in satirlar)
            if tutan >= ESIK * len(satirlar) and buyuk >= 0.5 * len(satirlar):
                out.append(Iliski("kdv", {"haric": h.sutun, "dahil": d.sutun}, tutan, len(satirlar),
                                  f"'{d.baslik}' = '{h.baslik}' × KDV çarpanı {_oran_metni(tutan, len(satirlar))}"))
    return out


# ─── Kur ↔ para birimi ────────────────────────────────────────────────────────

def kur_para_iliskileri(profiller: List[SutunProfili], para_sutunlari: List[int]) -> List[Iliski]:
    """TL satırında kur = 1, döviz satırında 0,5 < kur ≤ 100 ve kur ≠ 1 — satırların ≥%90'ında; en az 5 döviz
    satırı (hepsi TL olan dosyada kur sütunu sabit 1'dir, kanıt olmaz)."""
    out = []
    for pi in para_sutunlari:
        para = profiller[pi]
        for k in _sayisal(profiller, asgari_farkli=2):
            if k.sutun == pi:
                continue
            n = tutan = doviz = 0
            for pb, x in zip(para.anahtarlar, k.sayilar):
                if pb is None or x is None:
                    continue
                n += 1
                tl = _norm_words(pb) in TL_KODLARI or pb.strip() == "₺"
                if tl:
                    tutan += abs(x - 1) < 1e-9
                else:
                    doviz += 1
                    tutan += 0.5 < x <= 100 and abs(x - 1) > 1e-9
            if doviz >= 5 and n and tutan >= ESIK * n:
                out.append(Iliski("kur_para", {"para": pi, "kur": k.sutun}, tutan, n,
                                  f"'{k.baslik}' TL satırında 1, dövizde 0,5–100 {_oran_metni(tutan, n)}"))
    return out


# ─── gelen miktar ≤ miktar ────────────────────────────────────────────────────

def gelen_miktar_iliskileri(profiller: List[SutunProfili], miktar_sutunu: int,
                            haric: Tuple[int, ...] = ()) -> List[Iliski]:
    """r ≤ q satırların ≥%97'sinde, r = q en az %20'sinde (tam teslim), r < q en az %5'inde (kısmi/bekleyen).
    Önemsiz eşitlik (r hep q) ve rastgele küçük sütun (satır no) elenir."""
    q = profiller[miktar_sutunu]
    out = []
    for r in _sayisal(profiller, asgari_farkli=2):
        if r.sutun == miktar_sutunu or r.sutun in haric:
            continue
        satirlar = [(x, y) for x, y in zip(r.sayilar, q.sayilar) if x is not None and y is not None]
        if len(satirlar) < 5:
            continue
        le = sum(x <= y + 1e-9 for x, y in satirlar)
        esit = sum(abs(x - y) < 1e-9 for x, y in satirlar)
        kucuk = sum(x < y - 1e-9 for x, y in satirlar)
        n = len(satirlar)
        if le >= 0.97 * n and esit >= 0.2 * n and kucuk >= 0.05 * n and all(x >= 0 for x, _ in satirlar):
            out.append(Iliski("gelen_miktar", {"gelen": r.sutun, "miktar": miktar_sutunu}, le, n,
                              f"'{r.baslik}' ≤ '{q.baslik}' {_oran_metni(le, n)} (eşit {sayi_metni(esit)})"))
    return out


# ─── bakiye = borç − alacak ───────────────────────────────────────────────────

def bakiye_iliskileri(profiller: List[SutunProfili]) -> List[Iliski]:
    """x − y ≈ z satırların ≥%90'ında. Denklem cebirsel olarak x = y + z'dir: y ile z yer değiştirebilir, borç ile
    alacak da işaret geleneğine göre (bakiye = alacak − borç) yer değiştirebilir. Bu yüzden rol ataması YALNIZ
    işaretle yapılır: üç sütundan yalnız biri negatif değer taşıyorsa (≥%5) o sütun bakiyedir. Aksi halde üçlü
    yalnız 'borç/alacak/bakiye grubu' kanıtıdır; hangisinin hangisi olduğunu başlık söyler."""
    say = _sayisal(profiller, asgari_farkli=2)
    out, gorulen = [], set()
    for x in say:
        for y in say:
            for z in say:
                if len({x.sutun, y.sutun, z.sutun}) < 3:
                    continue
                anahtar = frozenset((x.sutun, y.sutun, z.sutun))
                if anahtar in gorulen:
                    continue
                satirlar = [(a, b, c) for a, b, c in zip(x.sayilar, y.sayilar, z.sayilar)
                            if a is not None and b is not None and c is not None]
                if len(satirlar) < 5:
                    continue
                tutan = kayip = 0
                for a, b, c in satirlar:
                    if abs((a - b) - c) <= max(0.01 * max(abs(a), abs(b), abs(c)), 0.02):
                        tutan += 1
                    else:
                        kayip += 1
                        if len(satirlar) - kayip < ESIK * len(satirlar):
                            break               # 16F hız: tutan en çok N − kayıp; eşiğe artık ulaşamaz (sonuç AYNI)
                # önemsiz: çıkan sütun hep 0 (y ≡ 0 → z = x)
                if tutan < ESIK * len(satirlar) or sum(1 for _, b, _ in satirlar if b) < 0.3 * len(satirlar):
                    continue
                if sum(1 for _, _, c in satirlar if c) < 0.3 * len(satirlar):
                    continue
                gorulen.add(anahtar)
                negatif = [p for p in (x, y, z) if p.negatif_say >= 0.05 * max(p.sayi_say, 1)]
                bakiye = negatif[0].sutun if len(negatif) == 1 else None
                out.append(Iliski("bakiye", {"grup": sorted(anahtar), "bakiye": bakiye}, tutan, len(satirlar),
                                  f"'{x.baslik}' − '{y.baslik}' = '{z.baslik}' {_oran_metni(tutan, len(satirlar))}"
                                  + (f"; yalnız '{profiller[bakiye].baslik}' negatif değer taşıyor" if bakiye is not None
                                     else "")))
    return out


# ─── tarih sırası ─────────────────────────────────────────────────────────────

def tarih_sirasi(profiller: List[SutunProfili], a: int, b: int) -> Tuple[int, int, int]:
    """(a ≤ b tutan, a > b, ortak satır)."""
    le = gt = n = 0
    for x, y in zip(profiller[a].tarihler, profiller[b].tarihler):
        if x is None or y is None:
            continue
        n += 1
        if x <= y:
            le += 1
        else:
            gt += 1
    return le, gt, n


# ─── başlık / kalem yapısı ────────────────────────────────────────────────────

def baslik_kalem(profiller: List[SutunProfili], anahtar: int, bolum: Optional[int] = None) -> Optional[Dict]:
    """Anahtar (sipariş no) tekrar ettiğinde her sütunun sabit kaldığı grup oranı. En az 3 çok satırlı grup gerekir.
    Tur 17E `bolum`: grup anahtarı (bolum değeri, anahtar) — sipariş numarası FİRMA içinde tekildir (üç firma aynı
    numaralamayı kullanır: firma + no). Dönüş: {gruplar: çok satırlı grup sayısı, sabit: {sütun: sabit grup sayısı}}."""
    gruplar: Dict[Any, List[int]] = defaultdict(list)
    ek = profiller[bolum].anahtarlar if bolum is not None else [None] * len(profiller[anahtar].anahtarlar)
    for i, (b, k) in enumerate(zip(ek, profiller[anahtar].anahtarlar)):
        if k is not None:
            gruplar[(b, k)].append(i)
    coklu = [ix for ix in gruplar.values() if len(ix) >= 2]
    if len(coklu) < 3:
        return None
    sabit = {}
    for p in profiller:
        if p.sutun == anahtar or not p.dolu:
            continue
        s = 0
        for ix in coklu:
            degerler = {p.anahtarlar[i] for i in ix}
            s += len(degerler) == 1
        sabit[p.sutun] = s
    return {"gruplar": len(coklu), "sabit": sabit, "bolum": bolum}


# ─── birebir eşlik (Tur 16E) ──────────────────────────────────────────────────

def birebir(profiller: List[SutunProfili], a: int, b: int) -> Optional[Iliski]:
    """a ↔ b eşliği: 'aynı a → aynı b' (a→b) ve 'aynı b → aynı a' (b→a) oranları — her a değeri için en sık b'yi
    taşıyan satır payı. Kod ↔ ad, VKN ↔ unvan, firma kodu ↔ firma adı. Ortak dolu satır < 5 → None.
    ek: {ab, ba (0–1), farkli_a, farkli_b}."""
    pa, pb = profiller[a].anahtarlar, profiller[b].anahtarlar
    ciftler = [(x, y) for x, y in zip(pa, pb) if x is not None and y is not None]
    n = len(ciftler)
    if n < 5:
        return None

    def bagimlilik(cs):
        say: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for x, y in cs:
            say[x][y] += 1
        return sum(max(d.values()) for d in say.values()), len(say)

    ab, fa = bagimlilik(ciftler)
    ba, fb = bagimlilik([(y, x) for x, y in ciftler])
    return Iliski("birebir", {"a": a, "b": b}, min(ab, ba), n,
                  f"'{profiller[a].baslik}' ↔ '{profiller[b].baslik}' birebir eşlik {_oran_metni(min(ab, ba), n)} "
                  f"({sayi_metni(fa)} ↔ {sayi_metni(fb)} farklı değer)",
                  {"ab": ab / n, "ba": ba / n, "farkli_a": fa, "farkli_b": fb})


def kalem_anahtari(profiller: List[SutunProfili], anahtar: int, taraf: List[int],
                   bolum: Optional[int] = None) -> Optional[Dict]:
    """Başlıksız dökümde sipariş no ADAYI sınaması (başlık/kalem yapısı, `baslik_kalem` üstüne): anahtarın her tekrar
    grubunda (≥3 çok satırlı grup) bir TARİH sütunu ve bir TARAF sütunu (VKN ya da tedarikçi adı adayı) grupların
    ≥%95'inde SABİT, en az bir sütun grupların <%50'sinde sabit (kalemler değişir). Dosya genelinde tek değerli
    (sabit) sütun kanıt sayılmaz — her grupta 'sabit' olması bilgi taşımaz. Dönüş: baslik_kalem + {tarih, taraf,
    degisen} ya da None. `bolum` (17E): gruplar firma + anahtar ile kurulur (bkz. baslik_kalem)."""
    bk = baslik_kalem(profiller, anahtar, bolum)
    if not bk:
        return None
    G = bk["gruplar"]
    sabit = {c: s / G for c, s in bk["sabit"].items() if profiller[c].tekil >= 2 and c != bolum}
    tarih = [c for c, o in sabit.items() if o >= 0.95 and profiller[c].oran(profiller[c].tarih_say) >= 0.5]
    tarafta = [c for c in taraf if c != anahtar and sabit.get(c, 0.0) >= 0.95]
    degisen = [c for c, o in sabit.items() if o < 0.5]
    if not (tarih and tarafta and degisen):
        return None
    return {**bk, "tarih": tarih, "taraf": tarafta, "degisen": degisen, "oran": sabit}
