"""Sentetik ERP döküm derlemi üreticisi (Tur 14A). UYDURMA veri — gerçek firma/ürün adı/kod YOK.

Çalıştır: python tests/fixtures/erp_dokumleri/uret.py   (belirlenimci: aynı tohum → aynı dosyalar)
Her dosyanın yanında `<ad>.altin.json`: {"veri_turu": ..., "esleme": {alan: başlık}} — DOĞRU eşleme. Gürültü
sütunları altında yer almaz. Başlıklar Logo / Mikro / Canias / SAP benzeri dökümleri TAKLİT eder (biçim, kısaltma,
İngilizce, anlamsız "KolonN", karışık sıra, ondalık virgül/nokta, Excel'in sayıya çevirdiği numaralar)."""
import csv
import datetime
import json
import os
import random

import openpyxl

DIZIN = os.path.dirname(os.path.abspath(__file__))

KOK = ["Akın", "Yıldız", "Deniz", "Ormanlı", "Kaya", "Ergin", "Toprak", "Bulut", "Ada", "Pınar", "Çınar", "Güneş",
       "Irmak", "Poyraz", "Tepe", "Özgür", "Atlas", "Karan", "Sefa", "Ilgaz"]
SEKTOR = ["Makina", "Elektrik", "Kimya", "Ambalaj", "Lojistik", "Yapı", "Metal", "Plastik", "Hırdavat", "Teknik"]
EK = ["Ltd. Şti.", "A.Ş.", "San. ve Tic. Ltd. Şti.", "Tic. A.Ş."]
URUN = [("Somun M{}", "ADET"), ("Cıvata M{}x40", "ADET"), ("Rulman 62{:02d}", "ADET"), ("Eldiven Nitril No {}", "PAKET"),
        ("Kablo 3x{},5 mm", "M"), ("Boya Astar Tip {}", "KG"), ("Hidrolik Yağ Sınıf {}", "LT"), ("Conta Seti {}", "SET"),
        ("Filtre Kartuş {}", "ADET"), ("Karton Koli No {}", "ADET"), ("Kaynak Teli {} mm", "KG"), ("Temizlik Sıvısı {}", "LT")]
DOVIZ = [("TRY", 0.7), ("USD", 0.2), ("EUR", 0.1)]
KUR = {"TRY": (1.0, 1.0), "USD": (31.5, 35.5), "EUR": (34.0, 38.5)}
KULLANICI = ["kullanici1", "kullanici2", "operator3", "yonetici", "sistem"]
DEPARTMAN = ["Üretim", "Bakım", "Kalite", "Lojistik", "İdari İşler"]


# ─── Kimlik numaraları (sağlaması DOĞRU uydurma numaralar) ─────────────────────

def vkn_uret(r):
    while True:
        d = [r.randint(0, 9) for _ in range(9)]
        t = 0
        for i in range(9):
            x = (d[i] + 9 - i) % 10
            t += 9 if x == 9 else (x * 2 ** (9 - i)) % 9
        s = "".join(map(str, d)) + str((10 - t % 10) % 10)
        if s != "0" * 10:
            return s


def tckn_uret(r):
    d = [r.randint(1, 9)] + [r.randint(0, 9) for _ in range(8)]
    d.append(((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10)
    d.append(sum(d) % 10)
    return "".join(map(str, d))


# ─── Kanonik kayıtlar ─────────────────────────────────────────────────────────

def _secim(r, agirlikli):
    x, t = r.random(), 0.0
    for v, w in agirlikli:
        t += w
        if x <= t:
            return v
    return agirlikli[-1][0]


def tedarikciler(r, n=60):
    out = []
    for i in range(n):
        ad = f"Uyd {r.choice(KOK)} {r.choice(SEKTOR)} {r.choice(EK)}"
        vergi = tckn_uret(r) if r.random() < 0.15 else vkn_uret(r)
        out.append({"supplier_code": f"320.{i + 1:03d}", "supplier_name": ad, "vkn": vergi})
    return out


def urunler(r, n=150):
    out = []
    for i in range(n):
        kalip, birim = r.choice(URUN)
        out.append({"product_code": f"MLZ-{10000 + i}", "product_name": kalip.format(r.randint(2, 30)), "unit": birim,
                    "malzeme_grubu": kalip.split()[0].upper()})
    return out


def _tarih(r, bas=datetime.date(2024, 1, 1), gun=600):
    return bas + datetime.timedelta(days=r.randint(0, gun))


def siparis_kalemleri(r, n):
    teds, uruns = tedarikciler(r), urunler(r)
    out, sira = [], 0
    while len(out) < n:
        sira += 1
        t = r.choice(teds)
        onay = _tarih(r)
        pb = _secim(r, DOVIZ)
        kur = round(r.uniform(*KUR[pb]), 4)
        firma = r.choice(["01", "02", "03"])
        bas = {"company_code": firma, "company_name": {"01": "Merkez Üretim", "02": "Batı Tesisi",
                                                       "03": "Doğu Depo"}[firma],
               "order_no": str(4500010000 + sira * 7), "approval_date": onay,
               "request_date": onay - datetime.timedelta(days=r.randint(1, 25)),
               "termin": onay + datetime.timedelta(days=r.randint(7, 60)),
               "invoice_date": onay + datetime.timedelta(days=r.randint(5, 45)),
               "currency": pb, "kur": kur, "order_type": r.choice(["Normal", "Hizmet", "Acil"]),
               "payment_terms": r.choice(["30 Gün", "60 Gün", "Peşin"]), **t}
        for kalem in range(r.randint(1, 6)):
            u = r.choice(uruns)
            if u["unit"] in ("KG", "LT") and r.random() < 0.4:
                q = round(r.uniform(0.5, 250), 3)
            else:
                q = float(r.choice([1, 2, 3, 5, 10, 12, 20, 24, 50, 100, 200, 250, 500]) * r.randint(1, 3))
            p = round(r.lognormvariate(3.5, 1.4), 2) + 0.01
            if r.random() < 0.1:
                p = float(round(p))
            p = max(p, 0.05)
            tutar = round(q * p, 2)
            kdv = r.choice([0.01, 0.10, 0.20, 0.20, 0.20])
            x = r.random()
            gelen = q if x < 0.6 else (0.0 if x < 0.75 else float(int(q * r.uniform(0.2, 0.9))))
            teslim = ("Teslim Edildi" if gelen == q else "Bekleniyor" if gelen == 0 else "Kısmi Teslim")
            fatura = "Faturalandı" if gelen > 0 and r.random() < 0.8 else "Faturalanmadı"
            out.append({**bas, **u, "quantity": q, "unit_price": p, "amount_excl": tutar,
                        "amount_incl": round(tutar * (1 + kdv), 2), "received": gelen, "delivery_status": teslim,
                        "invoice_status": fatura, "depo": r.choice(["D01", "D02", "Ana Depo"]),
                        "satir_no": kalem + 1})
            if len(out) >= n:
                break
    return out


def talep_kayitlari(r, n):
    uruns = urunler(r)
    out, sira = [], 0
    while len(out) < n:
        sira += 1
        tarih = _tarih(r)
        bas = {"req_no": f"TLP{2400000 + sira}", "company_code": r.choice(["01", "02"]), "request_date": tarih,
               "requestor": r.choice(["A. Demir", "B. Kılıç", "C. Aydın", "D. Şen"]),
               "dept": r.choice(DEPARTMAN), "req_type": r.choice(["Stok", "Masraf", "Yatırım"])}
        for _ in range(r.randint(1, 5)):
            u = r.choice(uruns)
            out.append({**bas, **u, "quantity": float(r.randint(1, 200)),
                        "notes": r.choice(["", "", "acil", "numune istenecek", ""])})
            if len(out) >= n:
                break
    return out


def teklif_kayitlari(r, n):
    teds, uruns = tedarikciler(r), urunler(r)
    out, sira = [], 0
    while len(out) < n:
        sira += 1
        u = r.choice(uruns)
        pb = _secim(r, DOVIZ)
        q = float(r.randint(1, 300))
        taban = round(r.lognormvariate(3.5, 1.2), 2) + 0.01
        tarih = _tarih(r)
        for t in r.sample(teds, r.randint(2, 4)):
            out.append({"internal_req_no": f"DS-{30000 + sira}", "rfq_no": f"RFQ{70000 + sira}",
                        "company_code": r.choice(["01", "02"]), **t, **u, "price": round(taban * r.uniform(0.85, 1.2), 2),
                        "quantity": q, "currency": pb, "quote_date": tarih + datetime.timedelta(days=r.randint(0, 9)),
                        "notes": r.choice(["", "", "nakliye dahil", "opsiyon 15 gün"])})
            if len(out) >= n:
                break
    return out


def cari_kayitlari(r, n):
    teds = tedarikciler(r, n)
    out = []
    for t in teds[:n]:
        pb = _secim(r, DOVIZ)
        kur = round(r.uniform(*KUR[pb]), 4)
        borc = round(r.uniform(0, 500000), 2) if r.random() > 0.1 else 0.0
        alacak = round(r.uniform(0, 500000), 2)
        bakiye = round(borc - alacak, 2)
        out.append({"company_code": r.choice(["01", "02"]), "cari_code": t["supplier_code"], **t, "debt": borc,
                    "credit": alacak, "balance": bakiye, "currency": pb, "debt_tl": round(borc * kur, 2),
                    "credit_tl": round(alacak * kur, 2), "balance_tl": round(bakiye * kur, 2),
                    "son_hareket": _tarih(r)})
    return out


# ─── Biçimlendirme ────────────────────────────────────────────────────────────

def tr_sayi(x, basamak=2):
    s = f"{x:,.{basamak}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def bicimle(v, tur, yerel, r):
    """tur: metin | para | miktar | kur | tarih | kod_sayi (Excel'in sayıya çevirdiği numara) | kod_float ("123.0")."""
    if v is None or v == "":
        return None
    if tur == "tarih":
        if yerel == "xlsx":
            return v
        return v.strftime("%d.%m.%Y") if yerel == "tr" else v.isoformat()
    if tur in ("para", "miktar", "kur"):
        basamak = {"para": 2, "kur": 4, "miktar": 3 if not float(v).is_integer() else 2}[tur]
        if yerel == "xlsx":
            return float(v)
        return tr_sayi(v, basamak) if yerel == "tr" else f"{v:.{basamak}f}"
    if tur == "kod_sayi":
        return int(v) if yerel == "xlsx" else str(int(v))
    if tur == "kod_float":
        return f"{int(v)}.0"
    return str(v)


# Kanonik anahtar → alan (altın eşleme). None = gürültü.
ALAN = {"order_no": "order_no", "company_code": "company_code", "company_name": "company_name",
        "approval_date": "approval_date", "request_date": "request_date", "termin": "termin_tarihi",
        "invoice_date": "invoice_date", "supplier_code": "supplier_code", "supplier_name": "supplier_name",
        "vkn": "supplier_vkn", "product_code": "product_code", "product_name": "product_name",
        "quantity": "quantity", "unit": "unit", "unit_price": "unit_price", "currency": "currency",
        "kur": "exchange_rate", "amount_excl": "amount_excl_tax", "amount_incl": "amount_incl_tax",
        "received": "received_qty", "delivery_status": "delivery_status", "invoice_status": "invoice_status",
        "depo": "depo", "malzeme_grubu": "malzeme_grubu", "order_type": "order_type",
        "payment_terms": "payment_terms", "req_no": "req_no", "requestor": "requestor", "dept": "dept",
        "req_type": "req_type", "notes": "notes", "internal_req_no": "internal_req_no", "rfq_no": "rfq_no",
        "price": "price", "quote_date": "quote_date", "cari_code": "cari_code", "debt": "debt", "credit": "credit",
        "balance": "balance", "debt_tl": "debt_tl", "credit_tl": "credit_tl", "balance_tl": "balance_tl"}
# Tur 24-A: siparişin açıldığı belge tarihi başlıkları AYRI alandır (order_date) — veri aynı (sipariş tarihi sütunu),
# yalnız DOĞRU alan değişti. "Onay" sözcüklü başlık approval_date kalır; başlıksız dosyada rol sırası approval_date.
BASLIK_ALAN = {"Sipariş Tarihi": "order_date", "Sip.Tar.": "order_date", "BELGE TARİHİ": "order_date",
               "Doc. Date": "order_date"}
TUR = {"approval_date": "tarih", "request_date": "tarih", "termin": "tarih", "invoice_date": "tarih",
       "quote_date": "tarih", "son_hareket": "tarih", "guncelleme": "tarih", "quantity": "miktar", "received": "miktar",
       "unit_price": "para", "amount_excl": "para", "amount_incl": "para", "price": "para", "debt": "para",
       "credit": "para", "balance": "para", "debt_tl": "para", "credit_tl": "para", "balance_tl": "para",
       "kur": "kur"}


def _gurultu(anahtar, i, kayit, r):
    if anahtar == "kayit_no":
        return 900000 + i
    if anahtar == "degistiren":
        return r.choice(KULLANICI)
    if anahtar == "guncelleme":
        return _tarih(r, datetime.date(2024, 6, 1), 200)
    if anahtar == "aciklama2":
        return r.choice(["", "", "", "kontrol edildi", "ref 12"])
    if anahtar == "bos":
        return ""
    if anahtar == "onay_seviyesi":
        return r.randint(1, 3)
    if anahtar == "tesis":
        return r.choice(["TS01", "TS02"])
    if anahtar == "onay_durumu":
        return r.choice(["Onaylandı", "Beklemede", "Onaylandı"])
    return kayit.get(anahtar)


GURULTU = {"kayit_no", "degistiren", "guncelleme", "aciklama2", "bos", "onay_seviyesi", "tesis", "satir_no",
           "onay_durumu", "son_hareket"}


def yaz(ad, veri_turu, kayitlar, sutunlar, yerel, tohum, basliksiz=False):
    """sutunlar: [(başlık, kanonik anahtar, (isteğe bağlı) biçim türü)]. yerel: xlsx | tr (csv, ondalık virgül) |
    en (csv, ondalık nokta, ISO tarih).
    basliksiz (Tur 16D): başlık satırı YAZILMAZ — veri 1. satırdan başlar (ERP dökümü); altın eşleme konumla
    ('Sütun k', okuma `baslik_yok`) ve altında "basliksiz": true."""
    r = random.Random(tohum)
    satirlar = []
    for i, k in enumerate(kayitlar):
        satir = []
        for s in sutunlar:
            baslik, anahtar = s[0], s[1]
            tur = s[2] if len(s) > 2 else TUR.get(anahtar, "metin")
            v = _gurultu(anahtar, i, k, r)
            satir.append(bicimle(v, tur, yerel, r))
        satirlar.append(satir)
    basliklar = [s[0] for s in sutunlar]
    if basliksiz:
        basliklar = None
    uzanti = ".xlsx" if yerel == "xlsx" else ".csv"
    yol = os.path.join(DIZIN, ad + uzanti)
    if yerel == "xlsx":
        wb = openpyxl.Workbook()
        ws = wb.active
        if basliklar:
            ws.append(basliklar)
        for s in satirlar:
            ws.append(s)
        wb.save(yol)
    else:
        with open(yol, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            if basliklar:
                w.writerow(basliklar)
            for s in satirlar:
                w.writerow(["" if v is None else v for v in s])
    esleme = {(ALAN[s[1]] if basliksiz else BASLIK_ALAN.get(s[0], ALAN[s[1]])): (f"Sütun {i + 1}" if basliksiz else s[0])
              for i, s in enumerate(sutunlar) if s[1] not in GURULTU and s[1] in ALAN}
    altin = {"dosya": ad + uzanti, "veri_turu": veri_turu, "satir": len(satirlar), "esleme": esleme}
    if basliksiz:
        altin["basliksiz"] = True
        altin["ilk_satir"] = [None if v is None else str(v) for v in satirlar[0]]     # ilk satır kaybı detektörü
    with open(os.path.join(DIZIN, ad + ".altin.json"), "w", encoding="utf-8") as f:
        json.dump(altin, f, ensure_ascii=False, indent=1)


def _uyd_holding(kayitlar):
    """Tur 16D: ERP (holding) dökümü düzeni — tek holding firması, harf+rakamlı sipariş no, P0001 ürün kodu.
    UYDURMA: gerçek ad/kod YOK."""
    kodlar = {}
    for k in kayitlar:
        k["company_code"] = int(k["company_code"])
        k["company_name"] = "Uyd Holding A.Ş."
        k["order_no"] = f"01UYD-SAT-{int(k['order_no']) % 100000 // 7}"
        k["product_code"] = kodlar.setdefault(k["product_code"], f"P{len(kodlar) + 1:04d}")
        k["malzeme_grubu"] = k["malzeme_grubu"].capitalize()
    return kayitlar


def _uyd_erp(kayitlar):
    """Tur 16E: başlıksız ERP dökümü düzeni (gerçekçi sütun sırası + 20+ sütun).
    İki firma (kod '1'/'2' METİN), harf+rakamlı sipariş no, P0001 ürün kodu, 'AD' birim, 'TL' para kodu, saatli tarih
    hücresi, kalem sıra no, 1–3 siparişi kapsayan dahili talep no, faturasız kalemde fatura tarihi BOŞ.
    UYDURMA: gerçek ad/kod YOK."""
    firmalar = {"01": ("1", "Uyd Holding A.Ş."), "02": ("2", "Uyd Enerji A.Ş."), "03": ("1", "Uyd Holding A.Ş.")}
    r = random.Random(25)
    kodlar, talep, kalan, onceki = {}, 0, 0, None

    def saatli(d):
        return datetime.datetime(d.year, d.month, d.day)

    for k in kayitlar:
        if k["order_no"] != onceki:                       # yeni sipariş: talep 1–3 siparişi kapsar
            onceki = k["order_no"]
            if kalan == 0:
                talep, kalan = talep + 1, r.randint(1, 3)
            kalan -= 1
        k["company_code"], k["company_name"] = firmalar[k["company_code"]]
        k["order_no"] = f"01UYD-SAT-{int(k['order_no']) % 100000 // 7}"
        k["internal_req_no"] = f"01UYD-TLP-{talep:04d}"
        k["product_code"] = kodlar.setdefault(k["product_code"], f"P{len(kodlar) + 1:04d}")
        k["malzeme_grubu"] = k["malzeme_grubu"].capitalize()
        k["unit"] = "AD" if k["unit"] == "ADET" else k["unit"]
        k["currency"] = "TL" if k["currency"] == "TRY" else k["currency"]
        for t in ("approval_date", "request_date", "termin", "invoice_date"):
            k[t] = saatli(k[t])
        if k["invoice_status"] == "Faturalanmadı":
            k["invoice_date"] = None
    return kayitlar


def uret():
    r = random.Random(14)
    # 1. Logo benzeri sipariş dökümü (xlsx, 800 satır, gürültü sütunları)
    yaz("logo_siparis", "orders", siparis_kalemleri(random.Random(1), 800), [
        ("Kayıt No", "kayit_no"), ("Firma Kodu", "company_code"), ("Sipariş No", "order_no", "kod_sayi"),
        ("Sipariş Tarihi", "approval_date"), ("Talep Tarihi", "request_date"), ("Cari Hesap Kodu", "supplier_code"),
        ("Cari Hesap Ünvanı", "supplier_name"), ("Vergi No", "vkn", "kod_sayi"), ("Malzeme Kodu", "product_code"),
        ("Malzeme Açıklaması", "product_name"), ("Miktar", "quantity"), ("Birim", "unit"),
        ("Birim Fiyat", "unit_price"), ("Döviz", "currency"), ("Kur", "kur"), ("Tutar", "amount_excl"),
        ("KDV Dahil Tutar", "amount_incl"), ("Gelen Miktar", "received"), ("Teslim Durumu", "delivery_status"),
        ("Fatura Durumu", "invoice_status"), ("Fatura Tarihi", "invoice_date"), ("Ambar", "depo"),
        ("Değiştiren", "degistiren"), ("Güncelleme Zamanı", "guncelleme")], "xlsx", 11)
    # 2. Mikro benzeri (csv, ondalık virgül, kısaltmalı başlıklar, 1.200 satır)
    yaz("mikro_siparis", "orders", siparis_kalemleri(random.Random(2), 1200), [
        ("Sip.No", "order_no"), ("Sip.Tar.", "approval_date"), ("Tlp.Tar.", "request_date"),
        ("Firma Kd.", "company_code"), ("Tdk.Kd.", "supplier_code"), ("Tdk.Adı", "supplier_name"), ("VKN", "vkn"),
        ("Mlz.Kd.", "product_code"), ("Mlz.Adı", "product_name"), ("Mkt", "quantity"), ("Br.", "unit"),
        ("Br.Fyt", "unit_price"), ("PB", "currency"), ("Kur", "kur"), ("Tut.KDV Hr.", "amount_excl"),
        ("Tut.KDV Dh.", "amount_incl"), ("Gelen Mkt", "received"), ("Ft.Tar.", "invoice_date"),
        ("Termin", "termin"), ("Mal Grubu", "malzeme_grubu"), ("Satır No", "satir_no"),
        ("Açıklama2", "aciklama2")], "tr", 12)
    # 3. Canias benzeri satınalma dışı sipariş (xlsx, BÜYÜK HARF, karışık sıra, Excel sayı numaralar)
    yaz("canias_siparis_sd", "orders", siparis_kalemleri(random.Random(3), 300), [
        ("DURUM", "delivery_status"), ("KUR", "kur"), ("CARİ KOD", "supplier_code"), ("MİKTAR", "quantity"),
        ("SİPARİŞ NO", "order_no", "kod_sayi"), ("KAYIT EDEN", "degistiren"), ("FİYAT", "unit_price"),
        ("VERGİ KİMLİK NO", "vkn", "kod_sayi"), ("BİRİM", "unit"), ("FİRMA KODU", "company_code"),
        ("NET TUTAR", "amount_excl"), ("BELGE TARİHİ", "approval_date"), ("CARİ ADI", "supplier_name"),
        ("DÖVİZ CİNSİ", "currency"), ("STOK KODU", "product_code"), ("STOK ADI", "product_name"),
        ("SİPARİŞ TİPİ", "order_type"), ("TESİS", "tesis")], "xlsx", 13)
    # 4. SAP benzeri İngilizce (csv, ondalık nokta, ISO tarih, 5.000 satır)
    yaz("sap_siparis", "orders", siparis_kalemleri(random.Random(4), 5000), [
        ("Purchasing Doc.", "order_no"), ("Company Code", "company_code"), ("Doc. Date", "approval_date"),
        ("Vendor", "supplier_code"), ("Vendor Name", "supplier_name"), ("Tax Number 1", "vkn"),
        ("Material", "product_code"), ("Short Text", "product_name"), ("Quantity", "quantity"),
        ("Order Unit", "unit"), ("Net Price", "unit_price"), ("Currency", "currency"),
        ("Exchange Rate", "kur"), ("Net Value", "amount_excl"), ("Gross Value", "amount_incl"),
        ("Received Qty", "received"), ("Delivery Date", "termin"), ("Plant", "tesis"),
        ("Deletion Ind.", "bos"), ("Created By", "degistiren")], "en", 14)
    # 5. Anlamsız başlıklar ("KolonN") — içerik ve kısıt tek kanıt kaynağı
    yaz("kolon_siparis", "orders", siparis_kalemleri(random.Random(5), 400), [
        ("Sipariş No", "order_no", "kod_float"), ("Firma Kodu", "company_code"), ("Tedarikçi Adı", "supplier_name"),
        ("Kolon4", "vkn"), ("Kolon5", "approval_date"), ("Malzeme Adı", "product_name"), ("Kolon7", "quantity"),
        ("Kolon8", "unit"), ("Kolon9", "unit_price"), ("Kolon10", "currency"), ("Kolon11", "kur"),
        ("Kolon12", "amount_excl"), ("Kolon13", "amount_incl"), ("Kolon14", "degistiren"),
        ("Kolon15", "delivery_status")], "tr", 15)
    # 6. YANILTICI: "Miktar" başlığının altında birim fiyat, "Birim Fiyat" altında miktar (yer değiştirmiş)
    yaz("yaniltici_siparis", "orders", siparis_kalemleri(random.Random(6), 500), [
        ("Sipariş No", "order_no"), ("Firma Kodu", "company_code"), ("Sipariş Tarihi", "approval_date"),
        ("Tedarikçi Adı", "supplier_name"), ("Malzeme Kodu", "product_code"), ("Malzeme Adı", "product_name"),
        ("Miktar", "unit_price"), ("Birim", "unit"), ("Birim Fiyat", "quantity"), ("Para Birimi", "currency"),
        ("Tutar KDV Hariç", "amount_excl")], "xlsx", 16)
    # 7. Az satırlı (10) — kısıt zayıf kanıt, KESİN yalnız başlık TAM + içerik
    yaz("az_satir_siparis", "orders", siparis_kalemleri(random.Random(7), 10), [
        ("Sipariş No", "order_no"), ("Firma Kodu", "company_code"), ("Tedarikçi Adı", "supplier_name"),
        ("VKN", "vkn"), ("Sipariş Tarihi", "approval_date"), ("Malzeme Adı", "product_name"),
        ("Miktar", "quantity"), ("Birim", "unit"), ("Birim Fiyat", "unit_price"), ("Para Birimi", "currency"),
        ("Tutar KDV Hariç", "amount_excl")], "tr", 17)
    # 8. Logo benzeri talep dökümü
    yaz("logo_talep", "requisitions", talep_kayitlari(random.Random(8), 600), [
        ("Talep No", "req_no"), ("Firma Kodu", "company_code"), ("Talep Tarihi", "request_date"),
        ("Talep Eden", "requestor"), ("Departman", "dept"), ("İstek Tipi", "req_type"),
        ("Malzeme Kodu", "product_code"), ("Malzeme Adı", "product_name"), ("Miktar", "quantity"),
        ("Birim", "unit"), ("Notlar", "notes"), ("Kayıt No", "kayit_no"), ("Onay Durumu", "onay_durumu")],
        "xlsx", 18)
    # 9. Mikro benzeri teklif dökümü (csv, kısaltma)
    yaz("mikro_teklif", "quotes", teklif_kayitlari(random.Random(9), 700), [
        ("Dahili Sip. No", "internal_req_no"), ("RFQ No", "rfq_no"), ("Firma Kodu", "company_code"),
        ("Tedarikçi", "supplier_name"), ("Malzeme", "product_name"), ("Teklif Fiyatı", "price"),
        ("Mkt", "quantity"), ("Br.", "unit"), ("PB", "currency"), ("Teklif Tarihi", "quote_date"),
        ("Not", "notes")], "tr", 19)
    # 10. Logo benzeri cari bakiye (borç/alacak, TL karşılıkları)
    yaz("logo_cari", "ledger", cari_kayitlari(random.Random(10), 400), [
        ("Firma Kodu", "company_code"), ("Cari Kod", "cari_code"), ("Cari Adı", "supplier_name"),
        ("VKN/TCKN", "vkn", "kod_sayi"), ("Borç", "debt"), ("Alacak", "credit"), ("Bakiye", "balance"),
        ("Döviz", "currency"), ("Borç TL", "debt_tl"), ("Alacak TL", "credit_tl"), ("Bakiye TL", "balance_tl"),
        ("Son Hareket Tarihi", "son_hareket")], "xlsx", 20)
    # 11. Anlamsız başlıklı cari (50 satır)
    yaz("kolon_cari", "ledger", cari_kayitlari(random.Random(11), 50), [
        ("Firma Kodu", "company_code"), ("Kolon2", "cari_code"), ("Kolon3", "supplier_name"), ("Kolon4", "vkn"),
        ("Kolon5", "debt"), ("Kolon6", "credit"), ("Kolon7", "balance"), ("Kolon8", "currency")], "tr", 21)
    return r


def uret_basliksiz():
    """Tur 16D: başlık satırı OLMAYAN iki döküm (1. satır veri)."""
    # 12. Holding ERP dökümü düzeni (xlsx, tarih hücresi, başlıksız) — gerçek sorunun sütun düzeni, uydurma veri
    yaz("basliksiz_holding_siparis", "orders", _uyd_holding(siparis_kalemleri(random.Random(21), 400)), [
        ("", "company_code"), ("", "company_name"), ("", "order_no"), ("", "malzeme_grubu"),
        ("", "approval_date"), ("", "product_code"), ("", "product_name"), ("", "quantity"), ("", "unit"),
        ("", "unit_price"), ("", "currency"), ("", "amount_excl"), ("", "supplier_name"), ("", "vkn", "kod_sayi")],
        "xlsx", 22, basliksiz=True)
    # 13. Başlıksız CSV (ondalık virgül, gg.aa.yyyy) — başka ERP'nin sade dökümü
    yaz("basliksiz_siparis", "orders", siparis_kalemleri(random.Random(23), 250), [
        ("", "order_no"), ("", "approval_date"), ("", "supplier_name"), ("", "vkn"), ("", "product_code"),
        ("", "product_name"), ("", "quantity"), ("", "unit"), ("", "unit_price"), ("", "currency"),
        ("", "amount_excl")], "tr", 24, basliksiz=True)



def uret_erp_benzeri():
    """Tur 16E: 26 sütunlu başlıksız holding dökümü (xlsx) — içerikten tanıma hedefi (KESİN+ÖNERİ doğru ≥ %70)."""
    yaz("basliksiz_erp_benzeri", "orders", _uyd_erp(siparis_kalemleri(random.Random(26), 450)), [
        ("", "company_code"), ("", "company_name"), ("", "order_no"), ("", "malzeme_grubu"), ("", "approval_date"),
        ("", "termin"), ("", "product_code"), ("", "vkn"), ("", "quantity"), ("", "unit"), ("", "unit_price"),
        ("", "currency"), ("", "amount_excl"), ("", "amount_incl"), ("", "supplier_name"), ("", "product_name"),
        ("", "satir_no"), ("", "internal_req_no"), ("", "request_date"), ("", "invoice_date"), ("", "received"),
        ("", "delivery_status"), ("", "invoice_status"), ("", "depo"), ("", "order_type"), ("", "kur")],
        "xlsx", 27, basliksiz=True)


if __name__ == "__main__":
    uret()
    uret_basliksiz()
    uret_erp_benzeri()
    print("derlem üretildi:", DIZIN)
