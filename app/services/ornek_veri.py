"""Tur 94-C: örnek veri — ilk açılışta "Örnek veriyle dene" seçeneği.

UYDURMA veri: tüm adlar "Örnek" önekli sabit sözlükten, gerçek firma/kişi yok. Sabit tohum (aynı gün → aynı veri),
tarihler bugünden geriye son 2 yıl. Kayıtlar AYRI iki firma ("ORNEK", "ORNEK2" — kardeş firma kıyasları boş kalmasın) altında,
normal içe aktarma hattından (import_._hat: eşleme + kategori + yükleme kaydı + denetim) yazılır; importer'a özel yol yok.
Silme mevcut veri yönetimi motoruyla (veri_yonetimi.calistir sil, firmalar=örnek firmalar) — gerçek firmalar kapsam dışı,
ortak tedarikçi/ürün gerçek veride kullanılıyorsa kalır (motor yalnız yetim kalanı siler).
Firma kimlikleri settings `ornek_veri` = {"firmalar": [id, id], "ts": ..., "ayarlar": {anahtar: yazılan değer},
"grup_vkn": [vkn]}; şema değişikliği yok. Örnek ayarlar (nakliye kuralı, onay sınırı, grup VKN) YALNIZ kullanıcının o
anahtarda değeri yoksa yazılır; silmede yalnız hâlâ örnek değerinde duranlar geri alınır (kullanıcı değiştirdiyse kalır).
Gerçek veride kodu ORNEK/ORNEK2 olan firma varsa yükleme 409: örnek kayıtlar gerçek firmaya karışmaz, silme onu silmez.
"""
import datetime
import json
import logging
import random
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from app.database import get_db
from app.services.sources.base import Kaynak

log = logging.getLogger(__name__)

AYAR = "ornek_veri"
FIRMA_KODU = "ORNEK"
FIRMA_ADI = "Örnek Sanayi A.Ş."
TOHUM = 94

_KOK = ["Akın", "Yıldız", "Deniz", "Ormanlı", "Kaya", "Ergin", "Toprak", "Bulut", "Ada", "Pınar", "Çınar", "Güneş",
        "Irmak", "Poyraz", "Tepe", "Özgür", "Atlas", "Karan", "Sefa", "Ilgaz"]
_SEKTOR = ["Makina", "Elektrik", "Kimya", "Ambalaj", "Lojistik", "Yapı", "Metal", "Plastik", "Hırdavat", "Teknik"]
_EK = ["Ltd. Şti.", "A.Ş.", "San. ve Tic. Ltd. Şti.", "Tic. A.Ş."]
_URUN = [("Somun M{}", "ADET", "Bağlantı"), ("Cıvata M{}x40", "ADET", "Bağlantı"), ("Rulman 62{:02d}", "ADET", "Rulman"),
         ("Eldiven Nitril No {}", "PAKET", "İSG"), ("Kablo 3x{},5 mm", "M", "Elektrik"), ("Boya Astar Tip {}", "KG", "Boya"),
         ("Hidrolik Yağ Sınıf {}", "LT", "Yağ"), ("Conta Seti {}", "SET", "Yedek Parça"), ("Filtre Kartuş {}", "ADET", "Yedek Parça"),
         ("Karton Koli No {}", "ADET", "Ambalaj"), ("Kaynak Teli {} mm", "KG", "Sarf"), ("Temizlik Sıvısı {}", "LT", "Sarf")]
_DOVIZ = [("TRY", 0.75), ("USD", 0.15), ("EUR", 0.10)]
_KUR = {"TRY": (1.0, 1.0), "USD": (32.0, 36.0), "EUR": (35.0, 39.0)}
# Ekip medyanı en az 5 yeterli verili kişi ister (ekip/ayar.py ekip_esik): her rolde 5'ten çok kişi
_ALICI = [f"Örnek Alıcı {h}" for h in "ABCDEFG"]
_TALEPCI = [f"Örnek Talepçi {i}" for i in range(1, 9)]
_DEPARTMAN = ["Üretim", "Bakım", "Kalite", "Lojistik", "İdari İşler"]
GUN = 730                      # son 2 yıl: önceki dönem / yıllık kıyas raporları boş kalmasın
SIPARIS_SAYISI = 1800
FIRMA2_KODU = "ORNEK2"
FIRMA2_ADI = "Örnek Gıda A.Ş."
_FIRMALAR = [((FIRMA_KODU, FIRMA_ADI, [(("T01", "Örnek Merkez Fabrika"), 0.65), (("T02", "Örnek Gebze Tesisi"), 0.35)]), 0.65),
             ((FIRMA2_KODU, FIRMA2_ADI, [(("T03", "Örnek İzmir Fabrika"), 1.0)]), 0.35)]
_MARKA = ["Örnek Marka A", "Örnek Marka B", "Örnek Marka C", "Örnek Marka D", "Örnek Marka E"]
_PROJE = ["Örnek Proje Hat Yenileme", "Örnek Proje Enerji Verimliliği", "Örnek Proje Kapasite Artışı", "Genel Gider"]
_DEPO = {"Yedek Parça": "Yedek Parça Deposu", "Rulman": "Yedek Parça Deposu", "Ambalaj": "Ambalaj Deposu"}
_YUKLEME = [("Nakliye Dahil", 0.6), ("Nakliye Hariç", 0.2), ("Kendi Aracımız", 0.1), ("Kargo", 0.1)]
_ODEME_SEKLI = {"Peşin": "Havale/EFT", "30 Gün": "Havale/EFT", "60 Gün": "Çek"}
_ONAYLAYAN = [f"Örnek Müdür {i}" for i in range(1, 6)]
_TEKLIF_NOTU = ["Fiyata nakliye dahildir.", "Stoktan teslim.", "Opsiyon 15 gün.", "Kur teklif tarihinde sabitlenmiştir."]
_TALEP_NOTU = ["Acil ihtiyaç.", "Bakım planı kapsamında.", "Stok seviyesi kritik.", "Yıllık ihtiyaç tahmini."]
# Tur 94-E Z-S: her talebin notu dolu (örnek veride boş yer yok); rutin not sıraya göre, rastgele akış değişmez
_TALEP_NOTU_RUTIN = ["Planlı tüketim.", "Önceki siparişin devamı.", "Depo stoku için.", "Aylık sarf ihtiyacı."]
# Yatırım kalemleri (tek adet, 1-10 Mn TL): süreç-uyum 1–5 Mn ve 5 Mn+ bantları boş kalmasın
_YATIRIM = [("ORN-Y001", "CNC Torna Tezgâhı (örnek)", 2_400_000), ("ORN-Y002", "Endüstriyel Kompresör (örnek)", 1_400_000),
            ("ORN-Y003", "Otomatik Paketleme Hattı (örnek)", 6_800_000), ("ORN-Y004", "Elektrikli Forklift (örnek)", 1_300_000)]
NAKLIYE_GRUBU = "Nakliye"
_NAKLIYE = {"product_code": "ORN-NAK-001", "product_name": "Nakliye Bedeli (örnek)", "unit": "SEFER",
            "malzeme_grubu": NAKLIYE_GRUBU, "alt_grup": "Nakliye", "marka": "Örnek Lojistik", "taban": 1500.0}
GRUP_TED_KODU = "ORN-G001"     # kardeş firma (Örnek Gıda) tedarikçi olarak: grup içi alım örneği (VKN grup listesine yazılır)
ONAY_SINIRI_TL = 50000

SIPARIS_ALANLARI = ["order_no", "company_code", "company_name", "supplier_name", "supplier_code", "supplier_vkn",
                    "product_code", "product_name", "malzeme_grubu", "alt_grup", "marka", "request_date", "order_date",
                    "approval_date", "order_type", "quantity", "unit", "unit_price", "currency", "exchange_rate",
                    "amount_excl_tax", "amount_incl_tax", "payment_terms", "payment_method", "delivery_status",
                    "invoice_status", "received_qty", "stock_entry_date", "waybill_no", "invoice_date", "fatura_no",
                    "fatura_birim_fiyati", "fatura_tutari", "fatura_para_birimi", "fatura_kdv_dahil", "fatura_kdv_orani",
                    "termin_tarihi", "yukleme_tipi", "siparis_durumu", "kapanma_tarihi", "req_no", "rfq_no",
                    "internal_req_no", "buyer", "requestor", "approval_info", "departman", "masraf_merkezi", "proje",
                    "depo", "tesis_kodu", "tesis_aciklamasi"]
TEKLIF_ALANLARI = ["internal_req_no", "rfq_no", "company_code", "company_name", "supplier_name", "supplier_code",
                   "supplier_vkn", "product_code", "product_name", "malzeme_grubu", "alt_grup", "marka", "price",
                   "quantity", "unit", "currency", "exchange_rate", "quote_date", "gecerlilik_tarihi", "teslim_gunu",
                   "odeme_kosulu", "yukleme_tipi", "notes", "tesis_kodu", "tesis_aciklamasi"]
TALEP_ALANLARI = ["req_no", "company_code", "company_name", "product_code", "product_name", "malzeme_grubu", "alt_grup",
                  "marka", "quantity", "unit", "currency", "request_date", "requestor", "dept", "req_type", "notes",
                  "tesis_kodu", "tesis_aciklamasi"]
CARI_ALANLARI = ["company_code", "cari_code", "supplier_name", "supplier_vkn", "debt", "credit", "balance", "currency",
                 "debt_tl", "credit_tl", "balance_tl"]


def _secim(r: random.Random, agirlikli):
    x, t = r.random(), 0.0
    for v, w in agirlikli:
        t += w
        if x <= t:
            return v
    return agirlikli[-1][0]


def _vkn(r: random.Random, kullanilan: set) -> str:
    """Sağlaması tutan uydurma 10 haneli vergi no (kimlik.vkn_gecerli_mi ile sınanır)."""
    from app.services.kimlik import vkn_gecerli_mi
    while True:
        govde = f"{r.randint(1, 9)}{r.randint(0, 10 ** 8 - 1):08d}"
        for son in range(10):
            v = govde + str(son)
            if v not in kullanilan and vkn_gecerli_mi(v):
                kullanilan.add(v)
                return v


def _onay_zinciri(r: random.Random, siparis_t: datetime.date, onay_t: Optional[datetime.date], tutar_tl: float,
                  sira: int) -> str:
    """Onay Bilgileri metni (ekip.onay_zinciri biçimi): `N - ad / gg.aa.yyyy ss:dd:nn` parçaları `||` ile.
    Bekleyen kademe: boş ad + 01.01.1975 (ERP'nin yer tutucusu). Büyük tutarda üçüncü kademe (genel müdür)."""
    kademeler = ([_ONAYLAYAN[sira % len(_ONAYLAYAN)], "Örnek Satınalma Direktörü"]
                 + (["Örnek Genel Müdür"] if tutar_tl >= 250000 else []))
    parca, an = [], datetime.datetime.combine(siparis_t, datetime.time(9, 0))
    son = datetime.datetime.combine(onay_t, datetime.time(16, 30)) if onay_t else None
    for i, ad in enumerate(kademeler, 1):
        sonuncu = i == len(kademeler)
        if son is None and sonuncu:
            parca.append(f"{i} -  / 01.01.1975 00:00:00")
            continue
        an = son if (son and sonuncu) else an + datetime.timedelta(hours=r.randint(1, 3) if son is None else r.randint(2, 30))
        if son and an > son:
            an = son
        parca.append(f"{i} - {ad} / {an.strftime('%d.%m.%Y %H:%M:%S')}")
    return " || ".join(parca)


def uret(bugun: Optional[datetime.date] = None, tohum: int = TOHUM) -> Dict[str, List[Dict[str, Any]]]:
    """{'orders', 'quotes', 'requisitions', 'ledger'} — alan adı → değer sözlükleri. Katalogdaki her alan dolu;
    boşluk yalnız gerçek hayattaki kadar (teslim edilmemiş kalemin stok/irsaliye/fatura alanları, açık kalemin
    kapanma tarihi, onayı bekleyen siparişin onay tarihi, notların çoğu)."""
    r = random.Random(tohum)
    bugun = bugun or datetime.date.today()
    bas = bugun - datetime.timedelta(days=GUN)
    ciftler = [(k, s) for k in _KOK for s in _SEKTOR]
    r.shuffle(ciftler)
    vknler: set = set()
    teds = [{"supplier_name": f"Örnek {k} {s} {r.choice(_EK)}", "supplier_code": f"ORN-T{i + 1:03d}",
             "supplier_vkn": _vkn(r, vknler)} for i, (k, s) in enumerate(ciftler[:200])]
    yukleme = {t["supplier_code"]: _secim(r, _YUKLEME) for t in teds}
    uruns = []
    for i in range(240):
        kalip, birim, grup = _URUN[i % len(_URUN)]
        uruns.append({"product_code": f"ORN-M{10000 + i}", "product_name": f"{kalip.format(4 + i // len(_URUN))} (örnek)",
                      "unit": birim, "malzeme_grubu": grup, "alt_grup": kalip.split()[0], "marka": r.choice(_MARKA),
                      "taban": round(r.lognormvariate(3.4, 1.1), 2) + 0.5})
    urun_alan = ("product_code", "product_name", "malzeme_grubu", "alt_grup", "marka")
    # tedarikçi ağırlığı: birkaç büyük tedarikçi (Pareto görünsün). Her ürün 1-3 tedarikçiden alınır (~%25 tek kaynak).
    agirlik = [1.0 / (1 + i) ** 0.9 for i in range(len(teds))]
    satici: Dict[str, List[Dict[str, Any]]] = {}
    for u in uruns:
        k = _secim(r, [(1, 0.25), (2, 0.40), (3, 0.35)])
        secilen = {id(t): t for t in r.choices(teds, weights=agirlik, k=k)}
        for t in secilen.values():
            satici.setdefault(t["supplier_code"], []).append(u)
    saticilar = [t for t in teds if t["supplier_code"] in satici]
    s_agirlik = [agirlik[teds.index(t)] for t in saticilar]
    grup_ted = {"supplier_name": FIRMA2_ADI, "supplier_code": GRUP_TED_KODU, "supplier_vkn": _vkn(r, vknler)}
    satici[GRUP_TED_KODU] = [u for u in uruns if u["malzeme_grubu"] in ("Ambalaj", "Sarf")][:12]
    yukleme[GRUP_TED_KODU] = "Kendi Aracımız"
    yatirim = [{"product_code": k, "product_name": ad, "unit": "ADET", "malzeme_grubu": "Yatırım", "alt_grup": "Makina",
                "marka": r.choice(_MARKA), "taban": float(taban), "yatirim": True} for k, ad, taban in _YATIRIM]

    siparisler, teklifler, talepler = [], [], []
    cari: Dict[tuple, Dict[str, Any]] = {}
    faturalar: Dict[str, List[str]] = {}
    tum_faturalar: List[tuple] = []          # (tedarikçi kodu, fatura no): farklı tedarikçide aynı fatura no örneği
    for sira in range(1, SIPARIS_SAYISI + 1):
        t = r.choices(saticilar, weights=s_agirlik)[0]
        firma_kodu, firma_adi, tesisler = _secim(r, _FIRMALAR)
        if firma_kodu == FIRMA_KODU and r.random() < 0.03:
            t = grup_ted
        talep_t = bas + datetime.timedelta(days=r.randint(0, GUN - 15))
        siparis_t = talep_t + datetime.timedelta(days=r.randint(1, 12))
        if siparis_t > bugun:
            siparis_t = bugun
        onay_t = siparis_t + datetime.timedelta(days=r.randint(0, 3))
        if onay_t > bugun:
            onay_t = bugun
        bekliyor = (bugun - siparis_t).days <= 7 and r.random() < 0.5      # onay kademesinde bekleyen sipariş
        pb = _secim(r, _DOVIZ)
        kur = round(r.uniform(*_KUR[pb]), 4)
        termin = onay_t + datetime.timedelta(days=r.randint(7, 45))
        order_no = f"ORN-{240000 + sira}"
        req_no = f"ORN-TLP{50000 + sira}"
        # Teklifli sipariş: %35 + son 75 günün tüm talepleri (talep çekmecesinde ilk açılan talebin teklifi olsun)
        ic_no = f"ORN-DS{30000 + sira}" if r.random() < 0.35 or (bugun - talep_t).days <= 75 else None
        rfq_no = f"ORN-RFQ{70000 + sira}" if ic_no else None
        tesis_kodu, tesis_adi = _secim(r, tesisler)
        if r.random() < 0.02:                    # tesisi girilmemiş sipariş (ERP dökümlerindeki gibi seyrek)
            tesis_kodu = tesis_adi = None
        dept = r.choice(_DEPARTMAN)
        talepci = r.choice(_TALEPCI)
        vade = r.choice(["30 Gün", "60 Gün", "Peşin"])
        proje = r.choice(_PROJE)
        talep_notu = (r.choice(_TALEP_NOTU) if r.random() < 0.25
                      else _TALEP_NOTU_RUTIN[sira % len(_TALEP_NOTU_RUTIN)])
        ortak = {"company_code": firma_kodu, "company_name": firma_adi, "tesis_kodu": tesis_kodu,
                 "tesis_aciklamasi": tesis_adi}
        fatura_no = f"ORN-F{900000 + sira}"
        onceki = faturalar.get(t["supplier_code"])
        x_fatura = r.random()
        if onceki and x_fatura < 0.006:              # mükerrer fatura: aynı tedarikçinin önceki fatura numarası
            fatura_no = r.choice(onceki)
        elif x_fatura > 0.994:                       # aynı fatura no başka tedarikçinin kaleminde (yanlış bağlanma)
            baska = [no for kod, no in tum_faturalar[-200:] if kod != t["supplier_code"]]
            if baska:
                fatura_no = r.choice(baska)
        irsaliye_no = f"ORN-IRS{600000 + sira}" if r.random() > 0.004 else f"ORN-IRS{600000 + max(1, sira - 1)}"
        kalemler = [r.choice(satici[t["supplier_code"]]) for _ in range(r.randint(1, 3))]
        if r.random() < 0.012:
            kalemler = [r.choice(yatirim)]
        elif (yukleme[t["supplier_code"]] == "Nakliye Hariç" and r.random() < 0.6) or r.random() < 0.01:
            kalemler.append(_NAKLIYE)            # ayrı nakliye kalemi (Nakliye Dahil'de seyrek: çelişki örneği)
        siparis_tl = 0.0
        satirlar = []
        for u in kalemler:
            q = float(r.choice([1, 2, 5, 10, 12, 20, 25, 50, 100, 200]) * r.randint(1, 3))
            if u.get("yatirim") or u is _NAKLIYE:
                q = 1.0
            fiyat = round(u["taban"] * r.uniform(0.85, 1.25) * (1 + (onay_t - bas).days / 365 * 0.10), 2)
            if pb != "TRY":
                fiyat = round(fiyat / kur, 2) or 0.01
            siparis_tl += q * fiyat * kur
            kdv = 10.0 if u["malzeme_grubu"] == "İSG" else 20.0
            gec = (bugun - onay_t).days
            x = r.random()
            iptal = gec >= 10 and x < 0.03
            if bekliyor or iptal or gec < 10 or x < 0.07:
                gelen = 0.0
            elif x < 0.14:
                gelen = float(int(q * r.uniform(0.3, 0.9)))
            else:
                gelen = q
            teslim = "Teslim Edildi" if gelen == q else ("Bekleniyor" if gelen == 0 else "Kısmi Teslim")
            stok_t = None
            if gelen > 0:
                stok_t = min(bugun, termin + datetime.timedelta(days=r.randint(-6, 14)))
            faturali = gelen > 0 and r.random() < 0.96
            fatura_t = min(bugun, (stok_t or onay_t) + datetime.timedelta(days=r.randint(0, 10))) if faturali else None
            sapma = r.random()
            carpan = 1 + (r.uniform(0.01, 0.08) if sapma < 0.08 else (-r.uniform(0.01, 0.05) if sapma < 0.11 else 0))
            fatura_fiyat = round(fiyat * carpan, 2) if faturali else None
            fatura_tutar = round(gelen * fatura_fiyat, 2) if faturali else None
            if iptal:
                durum, kapanma = "İptal", min(bugun, onay_t + datetime.timedelta(days=r.randint(2, 20)))
            elif gelen == q and faturali:
                durum, kapanma = "Kapandı", max(stok_t, fatura_t)
            else:
                durum, kapanma = "Açık", None
            satirlar.append({
                "order_no": order_no, **ortak, **{k: t[k] for k in t}, **{k: u[k] for k in urun_alan},
                "request_date": talep_t, "order_date": siparis_t, "approval_date": None if bekliyor else onay_t,
                "order_type": "PO001", "quantity": q, "unit": u["unit"], "unit_price": fiyat, "currency": pb,
                "exchange_rate": kur, "amount_excl_tax": round(q * fiyat, 2),
                "amount_incl_tax": round(q * fiyat * (1 + kdv / 100), 2),
                "payment_terms": vade, "payment_method": _ODEME_SEKLI[vade],
                "delivery_status": teslim, "invoice_status": "Faturalandı" if faturali else "Faturalanmadı",
                "received_qty": gelen, "stock_entry_date": stok_t,
                "waybill_no": irsaliye_no if gelen > 0 else None, "invoice_date": fatura_t,
                "fatura_no": fatura_no if faturali else None, "fatura_birim_fiyati": fatura_fiyat,
                "fatura_tutari": fatura_tutar, "fatura_para_birimi": pb if faturali else None,
                "fatura_kdv_dahil": 0 if faturali else None, "fatura_kdv_orani": kdv if faturali else None,
                "termin_tarihi": termin, "yukleme_tipi": yukleme[t["supplier_code"]], "siparis_durumu": durum,
                "kapanma_tarihi": kapanma, "req_no": None if u is _NAKLIYE else req_no,
                "rfq_no": None if u is _NAKLIYE else rfq_no, "internal_req_no": None if u is _NAKLIYE else ic_no,
                "buyer": _ALICI[sira % len(_ALICI)], "requestor": talepci, "departman": dept,
                "masraf_merkezi": f"MM-{_DEPARTMAN.index(dept) + 1:02d} {dept}", "proje": proje,
                "depo": _DEPO.get(u["malzeme_grubu"], "Ana Depo"),
            })
            if faturali:
                c = cari.setdefault((firma_kodu, t["supplier_code"]), {"supplier_name": t["supplier_name"],
                                                                      "supplier_vkn": t["supplier_vkn"], "fatura_tl": 0.0})
                c["fatura_tl"] += fatura_tutar * (1 + kdv / 100) * kur
                faturalar.setdefault(t["supplier_code"], []).append(fatura_no)
                tum_faturalar.append((t["supplier_code"], fatura_no))
            if u is _NAKLIYE:                    # nakliye kalemi talep/teklif almaz (siparişte doğar)
                continue
            talepler.append({"req_no": req_no, **ortak, **{k: u[k] for k in urun_alan}, "quantity": q,
                             "unit": u["unit"], "currency": pb, "request_date": talep_t, "requestor": talepci,
                             "dept": dept, "req_type": r.choice(["Stok", "Masraf", "Yatırım"]), "notes": talep_notu})
            if ic_no:
                rakipler = r.sample([x for x in teds if x is not t], r.randint(1, 3))
                for i, tt in enumerate([t] + rakipler):
                    teklif_fiyat = fiyat if i == 0 else round(fiyat * r.uniform(1.02, 1.30), 2)
                    teklif_t = max(talep_t, siparis_t - datetime.timedelta(days=r.randint(1, 5)))
                    teklifler.append({
                        "internal_req_no": ic_no, "rfq_no": rfq_no, **ortak, **{k: tt[k] for k in tt},
                        **{k: u[k] for k in urun_alan}, "price": teklif_fiyat,
                        "quantity": q, "unit": u["unit"], "currency": pb, "exchange_rate": kur,
                        "quote_date": teklif_t, "gecerlilik_tarihi": teklif_t + datetime.timedelta(days=r.randint(15, 45)),
                        "teslim_gunu": r.randint(3, 30), "odeme_kosulu": r.choice(["30 Gün", "60 Gün", "Peşin"]),
                        "yukleme_tipi": yukleme[tt["supplier_code"]],
                        "notes": r.choice(_TEKLIF_NOTU) if r.random() < 0.3 else _TEKLIF_NOTU[len(teklifler) % len(_TEKLIF_NOTU)],
                    })
        zincir = _onay_zinciri(r, siparis_t, None if bekliyor else onay_t, siparis_tl, sira)
        for s in satirlar:
            s["approval_info"] = zincir
        siparisler.extend(satirlar)
    # Cari bakiye (dönem sonu, TL, firma × tedarikçi): fatura toplamı alacak, ödenen kısmı borç; bakiye = alacak − borç.
    cariler = []
    for (firma_kodu, kod), c in sorted(cari.items()):
        alacak = round(c["fatura_tl"], 2)
        borc = round(alacak * r.uniform(0.55, 0.95), 2)
        bakiye = round(alacak - borc, 2)
        cariler.append({"company_code": firma_kodu, "cari_code": kod, "supplier_name": c["supplier_name"],
                        "supplier_vkn": c["supplier_vkn"], "debt": borc, "credit": alacak, "balance": bakiye,
                        "currency": "TRY", "debt_tl": borc, "credit_tl": alacak, "balance_tl": bakiye})
    return {"orders": siparisler, "quotes": teklifler, "requisitions": talepler, "ledger": cariler,
            "grup_vkn": [grup_ted["supplier_vkn"]]}


class OrnekKaynak(Kaynak):
    """Bellekteki örnek satırlar (başlık + satırlar) — içe aktarma hattının normal kaynağı gibi okunur."""
    tur = "ornek"

    def __init__(self, ad: str, alanlar: List[str], kayitlar: List[Dict[str, Any]]):
        self.ad = ad
        self._satirlar = [list(alanlar)] + [[k.get(a) for a in alanlar] for k in kayitlar]

    def _ham(self, parametreler):
        return self._satirlar


_TURLER = [("orders", SIPARIS_ALANLARI, "Örnek veri · siparişler"),
           ("requisitions", TALEP_ALANLARI, "Örnek veri · talepler"),
           ("quotes", TEKLIF_ALANLARI, "Örnek veri · teklifler"),
           ("ledger", CARI_ALANLARI, "Örnek veri · cari bakiye")]


def _ayar_oku(conn) -> Optional[Dict[str, Any]]:
    r = conn.execute("SELECT value FROM settings WHERE key=?", (AYAR,)).fetchone()
    if not r or not r[0]:
        return None
    try:
        d = json.loads(r[0])
    except ValueError:
        return None
    return d if isinstance(d, dict) and isinstance(d.get("firmalar"), list) else None


def firmalar(conn=None) -> List[int]:
    kapat = conn is None
    conn = conn or get_db()
    try:
        d = _ayar_oku(conn)
        ids = [int(x) for x in (d or {}).get("firmalar", []) if isinstance(x, int)]
        if not ids:
            return []
        return [r[0] for r in conn.execute(
            f"SELECT id FROM companies WHERE id IN ({','.join('?' * len(ids))})", ids)]
    finally:
        if kapat:
            conn.close()


_KOK_TABLOLAR = ("purchase_orders", "requisitions", "quotes", "ledger_balances")


def durum() -> Dict[str, Any]:
    """{'var': örnek veri yüklü mü, 'kendi_verisi': örnek firmalar dışında kayıt var mı}."""
    conn = get_db()
    try:
        ids = firmalar(conn)
        yer = ",".join("?" * len(ids))
        kendi = False
        for t in _KOK_TABLOLAR:
            sql = f"SELECT 1 FROM {t}" + (f" WHERE company_id IS NULL OR company_id NOT IN ({yer})" if ids else "") + " LIMIT 1"
            if conn.execute(sql, ids).fetchone():
                kendi = True
                break
        return {"var": bool(ids), "kendi_verisi": kendi}
    finally:
        conn.close()


FIRMA_CAKISMASI = ("Bu veritabanında kodu ORNEK ya da ORNEK2 olan bir firma var; örnek veri ona karışacağı için "
                   "yüklenmedi. Hiçbir kayıt değişmedi.")


def _firma_cakismasi(conn) -> bool:
    return conn.execute("SELECT 1 FROM companies WHERE UPPER(TRIM(code)) IN (?, ?) LIMIT 1",
                        (FIRMA_KODU, FIRMA2_KODU)).fetchone() is not None


def ornek_ayarlar(veri: Dict[str, Any]) -> Dict[str, str]:
    """Örnek veride kilitli kalmasın diye yazılan kural ayarları (anahtar → değer, settings biçiminde)."""
    from app.services.analytics import nakliye as NK
    from app.services.analytics import uyum as UY
    return {NK.AYAR: json.dumps([{"tur": "malzeme_grubu", "deger": NAKLIYE_GRUBU}], ensure_ascii=False),
            UY.ONAY_SINIRI: str(ONAY_SINIRI_TL)}


def _ayarlari_yaz(conn, veri: Dict[str, Any]) -> Dict[str, Any]:
    """Yalnız boş anahtarlar yazılır (kullanıcının kendi ayarı ezilmez). Dönen: {"ayarlar": {...}, "grup_vkn": [...]}."""
    from app.services import grup_vkn as G
    yazilan = {}
    for anahtar, deger in ornek_ayarlar(veri).items():
        if conn.execute("SELECT 1 FROM settings WHERE key=?", (anahtar,)).fetchone() is None:
            conn.execute("INSERT INTO settings(key, value) VALUES(?, ?)", (anahtar, deger))
            yazilan[anahtar] = deger
    vknler = []
    for vkn in veri.get("grup_vkn", []):
        if not G.kayitli_mi(conn, vkn):
            G.ekle(conn, vkn, "ornek_veri")
            vknler.append(vkn)                 # ekle tedarikçi bayrağını da eşitler
    return {"ayarlar": yazilan, "grup_vkn": vknler}


def _ayarlari_geri_al(conn, kayit: Dict[str, Any]) -> None:
    """Örnek yüklemenin yazdığı ayarlardan yalnız hâlâ örnek değerinde duranları siler."""
    from app.services import grup_vkn as G
    for anahtar, deger in (kayit.get("ayarlar") or {}).items():
        conn.execute("DELETE FROM settings WHERE key=? AND value=?", (anahtar, deger))
    vknler = [v for v in (kayit.get("grup_vkn") or []) if isinstance(v, str)]
    for vkn in vknler:
        conn.execute("DELETE FROM main.grup_vkn WHERE vkn=? AND created_by=?", (vkn, "ornek_veri"))
    if vknler:
        G.isaretle(conn)


def _yeni_firmalar(conn, son_firma: int) -> List[int]:
    return [x[0] for x in conn.execute("SELECT id FROM companies WHERE id > ? AND UPPER(TRIM(code)) IN (?, ?) "
                                       "ORDER BY id", (son_firma, FIRMA_KODU, FIRMA2_KODU))]


def _yarim_kalani_temizle(son_firma: int, user: dict, yedek_ad: Optional[str]) -> None:
    """Yükleme yarıda düştü: bu yüklemede açılan örnek firmaların kayıtları silme motoruyla gider (yetim firma da),
    yoksa sonraki deneme firma çakışmasına takılır. Ayarlar ve `ornek_veri` kaydı son işlemde yazıldığı için
    yarıda düşen yüklemede hiç kalıcı olmaz. Temizlik de düşerse asıl hata yine yükselir."""
    from app.services import backup as backup_svc
    from app.services import veri_yonetimi as vy
    conn = get_db()
    try:
        ids = _yeni_firmalar(conn, son_firma)
    finally:
        conn.close()
    if not ids:
        return
    try:
        with backup_svc.bakim_kilidi():
            vy.calistir({"islem": "sil", "turler": list(vy.TURLER), "firmalar": ids}, uygula=True, kullanici=user,
                        yedek_ad=yedek_ad)
        vy.sonrasi("sil")
    except Exception:
        log.exception("Yarım kalan örnek veri temizlenemedi (firmalar %s)", ids)


def yukle(user: dict, request) -> Dict[str, Any]:
    """Dört veri türünü normal içe aktarma hattından yazar; firma kimliğini settings'e kaydeder."""
    from app.routers import import_ as imp
    from app.services import backup as backup_svc
    if firmalar():
        raise HTTPException(409, "Örnek veri zaten yüklü")
    conn = get_db()
    try:
        if _firma_cakismasi(conn):
            raise HTTPException(409, FIRMA_CAKISMASI)
        son_firma = conn.execute("SELECT COALESCE(MAX(id), 0) FROM companies").fetchone()[0]
    finally:
        conn.close()
    # Yedek: kullanıcının kendi verisi yokken korunacak bir şey yok → yedek YOK (kurulumda üç boş yedek birikmesin);
    # kendi verisi varken TEK yedek (dört veri türü için ayrı ayrı değil). Hat yedek almaz (yedek=False).
    yedek_ad = None
    if durum()["kendi_verisi"]:
        try:
            yedek_ad = backup_svc.create_backup("oncesi-ornek-veri")["name"]
        except backup_svc.BackupError as e:
            raise HTTPException(507, f"Yedek alınamadı, örnek veri yüklenmedi. Hiçbir kayıt değişmedi. Neden: {e}")
    sayim = {}
    try:
        veri = uret()
        for tur, alanlar, ad in _TURLER:
            esleme = {a: i for i, a in enumerate(alanlar)}
            sonuc = imp._hat(OrnekKaynak(ad, alanlar, veri[tur]), data_type=tur, mapping=esleme, header_row=0,
                             skip_rows=0, mode="merge", fallback_rates=None, match_key="order_no", dry_run=False,
                             store_unmapped=False, user=user, request=request, yedek=False)
            if not isinstance(sonuc, dict) or sonuc.get("ok") is False:
                raise HTTPException(500, f"Örnek veri yüklenemedi ({tur})")
            sayim[tur] = int(sonuc.get("inserted") or 0) + int(sonuc.get("updated") or 0)
        conn = get_db()
        try:
            # Yalnız BU yüklemede açılan firmalar (yükleme öncesi en büyük kimlikten sonra) — gerçek firma asla girmez
            ids = _yeni_firmalar(conn, son_firma)
            if len(ids) != 2:
                raise HTTPException(500, "Örnek veri yüklenemedi (firma kaydı yok)")
            conn.execute("BEGIN IMMEDIATE")
            ayar = _ayarlari_yaz(conn, veri)
            conn.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET "
                         "value=excluded.value", (AYAR, json.dumps({"firmalar": ids, "ts": datetime.datetime.now()
                                                                    .replace(microsecond=0).isoformat(), **ayar},
                                                                   ensure_ascii=False)))
            conn.commit()                       # ayarlar + kimlik tek işlemde: hata olursa ikisi de yazılmaz
        finally:
            conn.close()
    except Exception as e:
        _yarim_kalani_temizle(son_firma, user, yedek_ad)
        if isinstance(e, HTTPException):
            raise
        raise HTTPException(500, f"Örnek veri yüklenemedi; yarım kalan örnek kayıtlar silindi. Neden: {e}") from e
    imp.analiz_isit_baslat()
    return {"ok": True, "sayim": sayim, "yedek": yedek_ad}


def sil(user: dict, request) -> Dict[str, Any]:
    """Yalnız örnek firmanın kayıtları — veri yönetimi motoru (yedek + denetim kaydı + yetim temizliği)."""
    from app.auth import yonetim_denetimi
    from app.routers import import_ as imp
    from app.services import backup as backup_svc
    from app.services import veri_yonetimi as vy
    ids = firmalar()
    if not ids:
        raise HTTPException(409, "Örnek veri yüklü değil")
    conn = get_db()
    try:
        ornek_kayit = _ayar_oku(conn) or {}
    finally:
        conn.close()
    kapsam = {"islem": "sil", "turler": list(vy.TURLER), "firmalar": ids}
    with yonetim_denetimi(request, "ornek_veri_sil", user=user, target=FIRMA_KODU, detail={"firmalar": ids}) as kayit:
        try:
            with backup_svc.bakim_kilidi():
                try:
                    yedek = backup_svc.create_backup("oncesi-sil")
                except backup_svc.BackupError as e:
                    raise HTTPException(507, f"Yedek alınamadı, işlem çalışmadı. Hiçbir kayıt değişmedi. Neden: {e}")
                kayit.detail["yedek"] = yedek["name"]
                try:
                    out = vy.calistir(kapsam, uygula=True, kullanici=user, yedek_ad=yedek["name"])
                except vy.VeriYonetimiHatasi as e:
                    raise HTTPException(e.durum, e.mesaj)
                conn = get_db()
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    _ayarlari_geri_al(conn, ornek_kayit)
                    conn.execute("DELETE FROM settings WHERE key=?", (AYAR,))
                    conn.commit()
                finally:
                    conn.close()
        except backup_svc.BusyError as e:
            raise HTTPException(409, str(e))
        kayit.detail["tablolar"] = {r["tablo"]: r["satir"] for r in out.get("tablolar", [])}
    vy.sonrasi("sil")
    imp.analiz_isit_baslat()
    return {"ok": True, "silinen": out.get("toplam", 0)}
