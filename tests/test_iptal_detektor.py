"""DETEKTÖR — "iptal hesaba giriyor" sınıfı (anayasa §7: Tur 15B, Tur 17 H2, Tur 40 → üçüncü kez).

Kural: veriye YALNIZ iptal kalem / tamamı iptal sipariş eklemek hiçbir hazır raporun (RAPORLAR'ın hepsi, aralıklı ve
aralıksız), ürün/tedarikçi listesinin ve rapor motoru tabanlarının (karşılaştırma dahil) sayısını ya da tablo satırını
DEĞİŞTİRMEZ. Önce/sonra karşılaştırması: tohum → anlık görüntü → yalnız iptal ekle → anlık görüntü → eşit olmalı.

Bilinçli istisnalar (iptali BİLEREK sayan alanlar) yalnız ISTISNA listesinde; yeni bir alan iptali sayacaksa buraya
gerekçesiyle eklenir — sessizce değil.
Veriler uydurma."""
import json
import re
import sqlite3

import pytest

from app.services import hazir_raporlar as H
from app.services import rapor_motoru as R
from app.services.analytics import icgoru as I
from tests.test_hazir_raporlar import A, _tohum  # noqa: F401  (tohum: iki firma, A'da iptal kalem zaten var)

# Bilinçli istisnalar: alan adı → gerekçe. Bu alanlar iptal kalemi/siparişi SAYMAK için vardır.
ISTISNA = {
    "iptal": "hazır rapor 'İptal kalem' sütunu / sayacı — iptali bilerek sayar",
    "iptal_items": "ürün/sipariş satırının iptal kalem sayacı — iptali bilerek sayar",
    "cancelled_items": "iptal kalem sayacı — iptali bilerek sayar",
}

# Tesis kapısı AÇIK: `tesis` motor tabanı ve tesis kırılımları da önce/sonra karşılaştırılır (kapalıyken taban 400 döner).
# Ana tohumun yanına (ÖNCE ve SONRA görüntüde aynı) eklenen ana veri: iki tedarikçi + bir ürün, Ted Bes'in 2025'te
# gerçek siparişi var (önce: "ilk kez çalışılan"; iptal-yalnız 2024 siparişi onu "önceden çalışılan" YAPMAMALI).
TABAN_EK = """
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (4, 'Ted Dort', '1004', 'T4'), (5, 'Ted Bes', '1005', 'T5');
INSERT INTO products(id, code, name, category_id, unit) VALUES (3, 'U-3', 'Urun Uc', 1, 'AD');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source) VALUES (70, 'S-70', 1, 5, '2025-04-02', '2025-04-02', 'PO001', 'TRY', 1.0, 'SA');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
    VALUES (70, 1, 1, 'AD', 10.0, 10.0, NULL);
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source) VALUES (71, 'S-71', 2, 5, '2025-04-03', '2025-04-03', 'PO001', 'TRY', 1.0, 'SA');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
    VALUES (71, 1, 1, 'AD', 12.0, 12.0, NULL);
INSERT INTO products(id, code, name, category_id, unit) VALUES (5, 'U-5', 'Urun Bes', 1, 'AD');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source) VALUES (72, 'S-72', 1, 3, '2025-01-05', '2025-01-05', 'PO001', 'TRY', 1.0, 'SA'),
    (73, 'S-73', 1, 3, '2025-02-05', '2025-02-05', 'PO001', 'TRY', 1.0, 'SA'),
    (74, 'S-74', 1, 3, '2025-03-05', '2025-03-05', 'PO001', 'TRY', 1.0, 'SA');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status) VALUES
    (72, 5, 1000, 'AD', 100.0, 100000.0, NULL), (73, 5, 1000, 'AD', 130.0, 130000.0, NULL), (74, 5, 1000, 'AD', 160.0, 160000.0, NULL);
INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari) VALUES (100, 1, '01', '01');
UPDATE order_items SET tesis_id = 100 WHERE order_id IN (SELECT id FROM purchase_orders WHERE company_id = 1);
UPDATE settings SET value = 'acik' WHERE key = 'tesis_boyutu';
"""

# YALNIZ iptal: mevcut siparişe iptal kalem + tamamı iptal siparişler (yeni/eski tedarikçi, dövizli, yalnız iptal ürün).
IPTAL_EK = """
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
    VALUES (2, 1, 3, 'AD', 5000.0, 15000.0, 'iptal');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source) VALUES
    (80, 'S-80', 1, 4, '2025-04-01', '2025-04-01', 'PO001', 'TRY', 1.0, 'SA'),
    (81, 'S-81', 1, 5, '2024-03-01', '2024-03-01', 'PO001', 'TRY', 1.0, 'SA'),
    (82, 'S-82', 1, 2, '2025-06-01', '2025-06-01', 'PO001', 'EUR', 30.0, 'SA'),
    (83, 'S-83', 1, 1, '2025-05-01', '2025-05-01', 'PO001', 'TRY', 1.0, 'SA'),
    (84, 'S-84', 1, 3, '2024-02-01', '2024-02-01', 'PO001', 'USD', NULL, 'SA'),
    (85, 'S-85', 1, 3, '2025-03-20', '2025-03-20', 'PO001', 'TRY', 1.0, 'SA');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status) VALUES
    (80, 1, 1, 'AD', 10.0, 10.0, 'iptal'),
    (81, 1, 2, 'AD', 70.0, 140.0, 'iptal'),
    (82, 2, 7, 'AD', 999.0, 6993.0, 'iptal'),
    (82, 1, 1, 'AD', 1.0, 1.0, 'iptal'),
    (83, 3, 4, 'AD', 25.0, 100.0, 'iptal'),
    (84, 2, 9, 'AD', 1.0, 9.0, 'iptal'),
    (85, 5, 1, 'AD', 400.0, 400.0, 'iptal');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status, tesis_id)
    VALUES (83, 1, 2, 'AD', 900.0, 1800.0, 'iptal', 100);
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status, delivery_status,
    invoice_status) VALUES (2, 1, 1, 'AD', 1.0, 1.0, 'iptal', 'OK', 'Hiç');
"""

# Bilinen açık: (grup, kaynak, alan) → neden. MANDAL: bu liste yalnız küçülür — düzelen kayıt testi kırmızı yapar ve
# listeden çıkarılır; YENİ KÖK NEDENLİ ihlal buraya eklenmez, düzeltilir. Tek istisna: zaten kayıtlı, KAPI kararıyla
# bilinçli bir kökün YENİ bir yüzeye taşınması (yeni kök değil, aynı kök) — kaydı neden ve kapsamıyla yazılır.
# Tur 40 F40'ta 92 kayıttı; Tur 41 D'de 67'si kapandı → 25. Tur 48-R'de 8 eklendi (aşağıda acik-gecikme): Açık
# siparişler › gecikme dağılımı geciken-acik ile AYNI kök — gecikme GÜN SAYISI veri tarihine (ref_date, iptal siparişi
# de sayar) bağlı; istisna yalnız gün sayısına bağlı 8 alan (ortalama/en uzun gecikme, 90+ sayacı, gün bantları
# 8–30/31–90/90+). Kalem sayısı (.tablo[].kalem, .sayi.gecikmis) ve tutar istisnada DEĞİL: iptal kalem onlara girerse
# detektör kırmızı verir. Toplam 31 kayıt, iki kök: VERI_TARIHI (20, KAPI kararı) ve FIYAT_15H (11, bilinçli değişmez).
# Tur 79: fiyat-artis tablo alanları (2 kayıt) kapandı: kök önceki alım değil ısı haritasıydı, iptal kalem ay açıyordu.
FIYAT_15H = ("önceki alım (fiyat-artış): iptal kalem karşılaştırılır/pahalı sayılır — DENETIM-15H #4 bilinçli değişmezi "
             "(kalem = hesaplanan + kur_yok + miktar_yok + iptal; icgoru.onceki_alim_pahali_toplami). KAPI kararıyla "
             "değişir; Tur 41 D emri: dokunma")
FIYAT_15H_BULGU = ("Bulgular 'son-alim-pahali' satırı = Fiyat ekranı onceki_alim (FIYAT_15H ile aynı hesap); tutarı ve "
                   "tutara göre sıralanan satır düzeni bu yüzden değişir — ayrı açık değil")
VERI_TARIHI = ("veri tarihi (metrikler.ref_date = en son sipariş dönem tarihi) tamamı iptal siparişi de sayar → yaş, "
               "gecikme, 6 ay eğilim penceresi kayar. Tur 41 D'de iptalsiz yapıldı ama T17B/T17I fikstürleri (iptal-yalnız "
               "U-4 2026-06-30 veri tarihi) 4 testte kırıldı → geri alındı. KAPI KARARI 2026-10-06: veri tarihi = "
               "verinin TAZELİĞİ, iptal sipariş de gerçek kayıt → iptal DAHİL kalır (bilinçli istisna)")
BILINEN_ACIK: dict = {
    ('hazir', 'acik-riskler', '.sayi.eski_bekleyen'): VERI_TARIHI,
    ('hazir', 'acik-riskler', '.tablo[].sayi'): VERI_TARIHI,
    ('hazir', 'acik-riskler', '.tablo[].tutar'): VERI_TARIHI,
    ('hazir', 'bulgular', '.tablo[].kur_yok'): VERI_TARIHI,
    ('hazir', 'geciken-acik', '.sayi.en_uzun'): VERI_TARIHI,
    ('hazir', 'geciken-acik', '.sayi.ort'): VERI_TARIHI,
    ('hazir', 'geciken-acik', '.tablo[].gecikme'): VERI_TARIHI,
    # Tur 48-R: Açık siparişler › gecikme dağılımı — geciken-acik ile AYNI kök (gecikme günü veri tarihine göre)
    **{('hazir', 'acik-gecikme', f): VERI_TARIHI for f in ('.sayi.doksan', '.sayi.en_uzun', '.sayi.ort',
                                                             '.tablo[].en_uzun', '.tablo[].g_8_30',
                                                             '.tablo[].g_31_90', '.tablo[].g_90', '.tablo[].ort')},
    ('ted', '/api/suppliers/', '.#.risk.delayed_orders'): VERI_TARIHI,
    ('ted', '/api/suppliers/', '.#.trend_6m[].missing_rate_items'): VERI_TARIHI,
    ('ted', '/api/suppliers/', '.#.trend_6m[].month'): VERI_TARIHI,
    ('ted', '/api/suppliers/', '.#.trend_6m[].order_count'): VERI_TARIHI,
    ('ted', '/api/suppliers/', '.#.trend_6m[].spend'): VERI_TARIHI,
    ('hazir', 'bulgular', '.sayi.acik'): FIYAT_15H_BULGU,
    ('hazir', 'bulgular', '.sayi.bulgu'): FIYAT_15H_BULGU,
    ('hazir', 'bulgular', '.tablo[].alan'): FIYAT_15H_BULGU,
    ('hazir', 'bulgular', '.tablo[].bulgu'): FIYAT_15H_BULGU,
    ('hazir', 'bulgular', '.tablo[].kayit.id'): FIYAT_15H_BULGU,
    ('hazir', 'bulgular', '.tablo[].ozet'): FIYAT_15H_BULGU,
    ('hazir', 'bulgular', '.tablo[].tutar'): FIYAT_15H_BULGU,
    ('hazir', 'fiyat-artis', '.sayi.etki'): FIYAT_15H,
    ('hazir', 'fiyat-artis', '.sayi.karsilastirilan'): FIYAT_15H,
    ('hazir', 'fiyat-artis', '.sayi.pahali'): FIYAT_15H,
    ('hazir', 'fiyat-artis', '.sayi.supheli'): FIYAT_15H,
}

KAPSAMLAR = [{}, {"company_id": A}, {"year": 2025}, {"company_id": A, "year": 2025}, {"company_id": A, "year": 2024}]
ARALIKLAR = [{"company_id": A, "bas": "2025-01-01", "bit": "2025-06-30"}, {"bas": "2025-02-01", "bit": "2025-12-31"},
             {"company_id": A, "bas": "2024-01-01", "bit": "2024-12-31"}]
OLCU_GRUPLARI = [["harcama", "siparis_sayisi", "kalem_sayisi", "tedarikci_sayisi"], ["otif", "teslim_suresi"]]
# Tur 41 A: teklif ölçüleri (kalem düzeyi — diğer teklif ort., ortalamaya göre tasarruf, vadeler)
OLCU_GRUPLARI.append(["diger_teklif_fiyat", "ortalama_tasarruf", "teklif_ort_vade", "siparis_vadesi"])
OLCU_GRUPLARI.append(["ortalama_tasarruf_dusuk_guven"])     # O42: düşük güvenli tasarruf
OLCU_GRUPLARI.append(["kalem_teklif_en_dusuk", "kalem_teklif_ort", "kalem_teklif_medyan", "kalem_teklif_veren"])  # T43 T2


def _yaz(db_path, sql):
    c = sqlite3.connect(db_path)
    c.executescript(sql)
    c.commit()
    c.close()
    I.onbellek_temizle()


def _temiz(x):
    """İstisna alanları (iptali bilerek sayan) çıkarılmış kopya."""
    if isinstance(x, dict):
        return {k: _temiz(v) for k, v in x.items() if k not in ISTISNA}
    if isinstance(x, list):
        return [_temiz(v) for v in x]
    return x


def _hazir(c):
    out = {}
    for r in H.RAPORLAR:
        for p in KAPSAMLAR + (ARALIKLAR if r.aralikli() else []):
            y = c.get(f"/api/raporlar/hazir/{r.id}", params=p)
            assert y.status_code == 200, (r.id, p, y.text)
            b = y.json()
            out[(r.id, json.dumps(p))] = _temiz({"sayi": {s["anahtar"]: s["deger"] for s in b["sayilar"]},
                                                 "tablo": (b.get("tablo") or {}).get("satirlar")})
    return out


def _liste(c, yol, kimlik):
    out = {}
    for p in KAPSAMLAR + ARALIKLAR:
        if yol == "/api/suppliers/" and "bas" in p:
            continue                              # tedarikçi listesi tarih aralığı almaz
        y = c.get(yol, params={**p, "page_size": 500})
        assert y.status_code == 200, (yol, p, y.text)
        # kimlikle eşlenir: üyelik farkı ('.#') satırların alan farkını gizlemez
        out[(yol, json.dumps(p))] = _temiz({f"#{x[kimlik]}": x for x in y.json()["data"]})
    return out


def _cekmece(c):
    """Tur 41 D: ürün çekmecesi (yıllık harcama + tedarikçi satırı min/maks/son tarih) ve tedarikçi çekmecesi Ürünler."""
    out = {}
    for p in KAPSAMLAR:
        for pid in (1, 2, 3):
            y = c.get(f"/api/analytics/product/{pid}", params=p)
            if y.status_code == 404:
                out[(f"urun/{pid}", json.dumps(p))] = None
                continue
            assert y.status_code == 200, (pid, p, y.text)
            b = y.json()
            out[(f"urun/{pid}", json.dumps(p))] = _temiz({
                "yil": {f"#{r['year']}": r for r in b["spend_by_year"]},
                "ted": {f"#{r['supplier_id']}-{r['currency']}-{r['unit']}": r for r in b["supplier_comparison"]}})
            # Tur 43 T1: ürün teklif geçmişi — iptal kalem teklifin durumunu (kazandı/kaybetti) ve oranı değiştirmez
            t = c.get(f"/api/products/{pid}/teklifler", params=p)
            assert t.status_code == 200, (pid, p, t.text)
            out[(f"urun-teklif/{pid}", json.dumps(p))] = _temiz({f"#{r['teklif_id']}": r for r in t.json()["data"]})
        for sid in (1, 2, 3, 4, 5):
            y = c.get(f"/api/suppliers/{sid}/urunler", params={**p, "page_size": 500})
            assert y.status_code in (200, 404), (sid, p, y.text)
            d = y.json().get("data") if y.status_code == 200 else None
            out[(f"ted/{sid}", json.dumps(p))] = _temiz({f"#{r['product_id']}": r for r in d or []})
    return out


def _motor(c):
    out = {}
    suzgecler = [{"firma": None, "yil": None, "f": []}, {"firma": A, "yil": 2025, "f": []},
                 {"firma": A, "yil": 2024, "f": []}]
    for taban in R.TABANLAR:
        for s in suzgecler:
            for olculer in OLCU_GRUPLARI:
                t = {"taban": taban, "olculer": olculer, "suzgec": s, "limit": 500}
                y = c.get("/api/raporlar/calistir", params={"tanim": json.dumps(t)})
                assert y.status_code == 200, (t, y.text)
                b = y.json()
                b.pop("dayanak", None)
                out[(taban, json.dumps(t))] = _temiz(b)
            k = {"taban": taban, "olculer": ["harcama"], "suzgec": {**s, "yil": None}, "limit": 1,
                 "karsilastirma": {"c1": {"bas": "2024-01-01", "bit": "2024-12-31"},
                                   "c2": {"bas": "2025-01-01", "bit": "2025-12-31"}, "olcu": "harcama"}}
            y = c.get("/api/raporlar/calistir", params={"tanim": json.dumps(k)})
            assert y.status_code == 200, (k, y.text)
            out[(taban + ":karsilastirma", json.dumps(k))] = _temiz(y.json().get("karsilastirma"))
    return out


def _kova(kirilim, *olculer):
    return {f"#{k['tesis_id']}": {o: k.get(o) for o in olculer} for k in kirilim}


TED_OLCU = ("order_count", "total_spend", "missing_rate_items", "otif_pct")
FIYAT_ICGORU = ("anomali", "en_ucuz_tedarikci", "grup_firmasi", "onceki_alim", "son_ort")
SERI_OZET = ("olcekte", "gun", "agirlikli_ort", "en_dusuk", "son", "son_alim")


def _paneller(d):
    """Karşılaştırma yanıtındaki fiyat panelleri (nerede dururlarsa dursunlar): alım sayısı + aylık fiyat."""
    out = {}
    if isinstance(d, dict):
        if isinstance(d.get("seriler"), list) and "para_birimi" in d:
            out[f"{d['para_birimi']}|{d.get('birim')}"] = {f"#{s['id']}": {"alim": s["alim"], "aylik": s["aylik"]}
                                                           for s in d["seriler"]}
        for v in d.values():
            out.update(_paneller(v))
    elif isinstance(d, list):
        for v in d:
            out.update(_paneller(v))
    return out


def _tesis_ve_fiyat(c, kalem_idleri):
    """Tur 79: yalnız iptal kalem tesis kovası açmaz (hangi kova var + iptal saymayan ölçü) ve fiyat referansı olmaz.
    Firma satırı ve iptali bilerek sayan kova sayaçları (missing_delivery_status, completed, kalem, total_orders) dökümde yok;
    yaş kovaları veri tarihine bağlı (VERI_TARIHI). Boş kırılım eklenmez: yalnız iptal siparişin firma satırı kova sayılmaz."""
    out = {}
    for p in KAPSAMLAR:
        k = json.dumps(p)
        for sid in (1, 2, 3, 4, 5):
            d = c.get(f"/api/suppliers/{sid}", params=p).json()
            out[(f"ted-detay/{sid}", k)] = {
                "toplam": _kova(d.get("tesis_breakdown") or [], *TED_OLCU, "company_id"),
                "firma": {f"#{f['company_id']}": _kova(f["tesis_kirilimi"], *TED_OLCU)
                          for f in d.get("company_breakdown") or [] if f["tesis_kirilimi"]}}
            y = c.get(f"/api/yonetici/pazarlik/{sid}", params=p).json()
            out[(f"pazarlik/{sid}", k)] = _kova((y.get("hacim") or {}).get("tesis_kirilimi") or [], *TED_OLCU)
        out[("odeme", k)] = {f"#{r['order_id']}": _kova(r["tesis_kirilimi"], "total_spend")
                             for r in c.get("/api/analytics/payments", params=p).json()["upcoming_payments"]
                             if r["tesis_kirilimi"]}
        out[("disiplin", k)] = {f"#{r['company_name']}": _kova(r["tesis_kirilimi"])
                                for r in c.get("/api/analytics/firm-discipline", params=p).json() if r["tesis_kirilimi"]}
        out[("firma-gosterge", k)] = {f"#{r['company_id']}": _kova(r["tesis_kirilimi"])
                                      for r in c.get("/api/analiz/firma-gostergeleri", params=p).json()["satirlar"]
                                      if r["tesis_kirilimi"]}
        out[("portfoy-ortak", k)] = {f"#{s['supplier_id']}-{f['company_id']}": _kova(f["tesis_kirilimi"], "harcama_try")
                                     for s in c.get("/api/analiz/portfoy", params=p).json()["ortak"]["satirlar"]
                                     for f in s["firmalar"] if f["tesis_kirilimi"]}
        # Kilit kişi satırı eşiği geçince açılır: yalnız bu döküm için alçaltılır, firma satırı iptal sayar (kova dökümde)
        for a, v in (("risk_kilit_kisi_min_siparis", "1"), ("risk_kilit_kisi_pay_pct", "1")):
            assert c.put(f"/api/settings/{a}", json={"value": v}).status_code == 200
        out[("kilit-kisi", k)] = {f"#{r['company_id']}-{r['grup_id']}": _kova(r["tesis_kirilimi"])
                                  for r in c.get("/api/analiz/risk-turleri", params=p).json()["turler"]["kilit_kisi"]["satirlar"]
                                  if r["tesis_kirilimi"]}
        for a, v in (("risk_kilit_kisi_min_siparis", "10"), ("risk_kilit_kisi_pay_pct", "90")):
            assert c.put(f"/api/settings/{a}", json={"value": v}).status_code == 200
        out[("oynak", k)] = {f"#{r['product_id']}": {"cv_pct": r["cv_pct"], "alim": r["alim"]}
                             for r in c.get("/api/analiz/risk-turleri", params=p).json()["turler"]["oynak_tek_kaynak"]["satirlar"]}
    for i in kalem_idleri:
        # coverage (sütun doluluğu: kaç kalemde fiyat var) fiyat referansı değil, iptal kalemi de sayar: dökümde yok
        out[(f"kalem/{i}", "{}")] = {f"#{s['key']}": {a: v for a, v in s.items() if a != "coverage"}
                                     for s in c.get(f"/api/icgoru/kalem/{i}").json()["items"] if s["key"] in FIYAT_ICGORU}
    for pid in (1, 2, 3, 5):
        y = c.get(f"/api/icgoru/urun/{pid}")
        if y.status_code == 200:
            u = next((s for s in y.json()["items"] if s["key"] == "en_ucuz_tedarikci"), None) or {}
            out[(f"urun-ucuz/{pid}", "{}")] = {f"#{t['tedarikci_id']}": {"son_fiyat": t["son_fiyat"], "son_tarih": t["son_tarih"]}
                                               for t in (u.get("basis") or {}).get("tablo") or []}
            ogeler = {s["key"]: s for s in y.json()["items"]}
            out[(f"urun-firma/{pid}", "{}")] = {f"#{t['firma_id']}": {a: t[a] for a in ("ortalama", "son_fiyat", "alim")}
                                                for t in (ogeler["firma_fiyat"].get("basis") or {}).get("tablo") or []}
            out[(f"urun-egilim/{pid}", "{}")] = {"deger": ogeler["fiyat_egilimi"].get("value")}
        # Seri ve kendi kaydı kalır (ozet.alim, supheli, son_alimlar iptali gösterir); yalnız iptal seri fiyat ölçeği açmaz
        f = c.get(f"/api/products/{pid}/fiyat-gecmisi")
        if f.status_code == 200:
            out[(f"fiyat-gecmisi/{pid}", "{}")] = {
                s["anahtar"]: {**{a: s["ozet"].get(a) for a in SERI_OZET}, "aylik": s["aylik"]}
                for s in f.json().get("seriler") or [] if s["ozet"]["olcekte"]}
    for cid in (1, 2):
        g = next(s for s in c.get(f"/api/icgoru/firma/{cid}").json()["items"] if s["key"] == "grup_pahali")
        out[(f"grup-pahali/{cid}", "{}")] = {a: g.get(a) for a in ("value", "impact", "records")}
    # year: 12 ay penceresi veri tarihine bağlı (VERI_TARIHI); yılla sınırlı kapsamda gerçek alımlar pencerede kalır
    out[("karsilastir-urun", "{}")] = _paneller(c.get("/api/karsilastir/urun", params={"id": [1, 2, 5], "year": 2025}).json())
    return out


def _alanlar(a, b, yol=""):
    """Farklı alanların NORMAL yolu (liste sırası [] olur; liste boyu farkı '#adet') — kapsamdan bağımsız kimlik."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = set()
        for k in dict.fromkeys(list(a) + list(b)):
            out |= _alanlar(a.get(k), b.get(k), f"{yol}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return {f"{yol}#adet"}
        out = set()
        for x, y in zip(a, b):
            out |= _alanlar(x, y, f"{yol}[]")
        return out
    return set() if a == b else {yol}


def _ihlaller(once, sonra):
    """(grup, kaynak, alan) kümesi + her biri için ilk örnek (kapsam, önce → sonra)."""
    out = {}
    for grup in once:
        for (kaynak, kapsam), deger in once[grup].items():
            for alan in _alanlar(deger, sonra[grup].get((kaynak, kapsam))):
                alan = re.sub(r"\.#\d+", ".#", alan)           # satır kimliği → '#' (kapsamdan bağımsız)
                out.setdefault((grup, kaynak, alan), kapsam)
    return out


@pytest.fixture
def iki_goruntu(admin_client, db_path):
    _tohum(db_path)
    _yaz(db_path, TABAN_EK)
    c = admin_client
    b = sqlite3.connect(db_path)
    kalem_idleri = [r[0] for r in b.execute("SELECT id FROM order_items ORDER BY id")]
    b.close()
    once = {"hazir": _hazir(c), "urun": _liste(c, "/api/products/", "product_id"),
            "ted": _liste(c, "/api/suppliers/", "id"), "motor": _motor(c), "cekmece": _cekmece(c),
            "kova": _tesis_ve_fiyat(c, kalem_idleri)}
    _yaz(db_path, IPTAL_EK)
    sonra = {"hazir": _hazir(c), "urun": _liste(c, "/api/products/", "product_id"),
             "ted": _liste(c, "/api/suppliers/", "id"), "motor": _motor(c), "cekmece": _cekmece(c),
             "kova": _tesis_ve_fiyat(c, kalem_idleri)}
    return once, sonra


def test_detektor_iptal_eklemek_hicbir_sayiyi_degistirmez(iki_goruntu):
    once, sonra = iki_goruntu
    # boş döküm geçti sayılmaz: her kırılım ucu ve fiyat içgörüsü fikstürde dolu
    dolu = {k[0].split("/")[0] for k, v in once["kova"].items() if v and (not isinstance(v, dict) or any(v.values()))}
    assert dolu >= {"ted-detay", "pazarlik", "odeme", "disiplin", "firma-gosterge", "portfoy-ortak", "kilit-kisi", "kalem",
                    "urun-ucuz", "oynak", "urun-firma", "urun-egilim", "fiyat-gecmisi", "grup-pahali", "karsilastir-urun"}, dolu
    ihlal = _ihlaller(once, sonra)
    yeni = {k: v for k, v in ihlal.items() if k not in BILINEN_ACIK}
    assert not yeni, "İPTAL veri hesaba girdi (grup, kaynak, alan → ilk kapsam):\n" + "\n".join(
        f"{k} → {v}" for k, v in sorted(yeni.items()))
    # Mandal: düzelen bilinen açık listeden ÇIKARILIR (liste yalnız küçülür, eski kayıt sessizce kalmaz)
    duzelen = sorted(set(BILINEN_ACIK) - set(ihlal))
    assert not duzelen, f"Düzelmiş — BILINEN_ACIK'tan çıkarın: {duzelen}"


def _fk(i, firma, fiyat, durum=None):
    return {"id": i, "company_id": firma, "unit_price": fiyat, "quantity": 1, "line_status": durum}


def test_az_ornekte_iptal_temiz_listesine_girmez_10x_disinda_supheli_kalir():
    """A 100, B 105, A iptal 2000: medyan yok; eski kod iptali koşulsuz temiz sayıp A ortalamasını 1050 yapıyordu."""
    ks = [_fk(1, 1, 100.0), _fk(2, 2, 105.0), _fk(3, 1, 2000.0, "iptal")]
    assert I.kalem_siniflamasi(ks) == (["temiz", "temiz", "supheli"], None)
    temiz, sup, bel = I._ayir(ks)
    assert ([x["id"] for x in temiz], [x["id"] for x in sup], bel) == ([1, 2], [3], [])
    assert I._ort([x for x in temiz if x["company_id"] == 1])[0] == 100.0


@pytest.mark.parametrize("fiyatlar", [(100.0, 105.0), (100.0, 105.0, 90.0)])
def test_10x_icindeki_iptal_referans_olmaz_sayac_degismez(fiyatlar):
    """Medyanlı ya da medyansız: 10× içindeki iptal şüpheli sayacına yazılmaz, temiz listesine de girmez."""
    gercek = [_fk(i, 1, f) for i, f in enumerate(fiyatlar, 1)]
    temiz, sup, bel = I._ayir(gercek + [_fk(99, 1, 110.0, "iptal")])
    assert ([x["id"] for x in temiz], sup, bel) == ([x["id"] for x in gercek], [], [])


def test_detektor_istisna_listesi_bilincli():
    """İstisna yalnız iptali SAYAN alan: adında 'iptal'/'cancel' geçmeyen alan muaf tutulamaz (gizli muafiyet yok)."""
    assert all("iptal" in k or "cancel" in k for k in ISTISNA)
    assert all(v.strip() for v in BILINEN_ACIK.values())


# ── Kırmızı çizgi 1 (Tur 41 D): iptal kalem "veri yok"u 0 yapmaz ─────────────────────────────────────────────────────
# Eski spend_sql iptal kalemi 0 TL sayıyordu: TL'si bilinmeyen (kur yok) kümeye iptal kalem eklenince SUM boş (veri yok)
# yerine 0 dönüyordu. Tedarikçi 6 / ürün 4 yalnız kur yok USD kalemle alındı; aynı siparişe iptal kalem eklenir.
KURSUZ_EK = """
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (6, 'Ted Alti', '1006', 'T6');
INSERT INTO products(id, code, name, category_id, unit) VALUES (4, 'U-4', 'Urun Dort', 1, 'AD');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source) VALUES (90, 'S-90', 1, 6, '2025-05-10', '2025-05-10', 'PO001', 'USD', NULL, 'SA');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
    VALUES (90, 4, 5, 'AD', 10.0, 50.0, NULL);
"""
KURSUZ_IPTAL = """
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
    VALUES (90, 4, 7, 'AD', 10.0, 70.0, 'iptal');
"""


def _kursuz_toplamlar(c) -> dict:
    out = {}
    for p in ({}, {"company_id": A}, {"year": 2025}):
        t = {r["id"]: r for r in c.get("/api/suppliers/", params={**p, "page_size": 500}).json()["data"]}
        u = {r["product_id"]: r for r in c.get("/api/products/", params={**p, "page_size": 500}).json()["data"]}
        out[("ted", json.dumps(p))] = t[6]["total_spend"]
        out[("urun", json.dumps(p))] = u[4]["total_spend"]
    for taban, kimlik in (("tedarikci", 6), ("urun", 4)):
        t = {"taban": taban, "olculer": ["harcama"], "suzgec": {"firma": A, "yil": 2025, "f": []}, "limit": 500}
        b = c.get("/api/raporlar/calistir", params={"tanim": json.dumps(t)}).json()
        out[("motor", taban)] = next(r["degerler"]["harcama"] for r in b["satirlar"] if r["anahtar"] == kimlik)
        out[("motor_usd_tl", taban)] = next(r["tl"] for r in b["para_birimleri"] if r["para_birimi"] == "USD")
    return out


def test_kirmizi_cizgi_iptal_kalem_veri_yoku_sifir_yapmaz(admin_client, db_path):
    _tohum(db_path)
    _yaz(db_path, TABAN_EK + KURSUZ_EK)
    once = _kursuz_toplamlar(admin_client)
    _yaz(db_path, KURSUZ_IPTAL)
    sonra = _kursuz_toplamlar(admin_client)
    assert once == sonra, {k: (once[k], sonra[k]) for k in once if once[k] != sonra[k]}
    # kur yok kalemin TL'si bilinmez: toplam "veri yok" (None) — 0 DEĞİL (önce de sonra da)
    assert all(once[k] is None for k in once if k[0] != "motor_usd_tl"), once
    assert all(sonra[k] is None for k in sonra if k[0] != "motor_usd_tl"), sonra


def test_kirmizi_cizgi_python_toplami_iptali_saymaz():
    """Python katmanı (icgoru._tl_topla — Fiyat/Firma profili/anomali toplamları): satır düzeyinde iptal kalemin tl'si 0
    (kalem_tl_sql); toplam bilinen TL'ye girmez → yalnız kur yok + iptal küme "veri yok" (None), 0 değil."""
    xs = [{"tl": 0.0, "kur": 1.0, "line_status": "iptal"}, {"tl": None, "kur": None, "line_status": None}]
    assert I._tl_topla(xs) == (None, 1, 0)
    assert I._tl_topla(xs + [{"tl": 5.0, "kur": 1.0, "line_status": None}]) == (5.0, 1, 0)


def test_kalem_tl_sql_iptal_kalem_satirda_sifir_spend_null(admin_client, db_path):
    """M15 (denetim T41): satır düzeyi kalem TL'si (kalem_tl_sql) iptal kalemde 0 — `tl is None` yalnız "kur yok / tutar
    boş" demektir, iptal oraya düşmez; toplama ifadesi spend_sql aynı kalemde NULL (toplama girmez)."""
    from app.services.analytics import metrikler as M
    _yaz(db_path, """INSERT INTO companies(id, code, name) VALUES (71, 'K71', 'Firma 71');
        INSERT INTO purchase_orders(id, order_no, company_id, approval_date, currency, exchange_rate)
            VALUES (7101, 'S-7101', 71, '2025-02-01', 'TRY', 1.0);
        INSERT INTO order_items(id, order_id, quantity, unit, unit_price, amount_excl_tax, line_status)
            VALUES (710101, 7101, 2, 'AD', 50.0, 100.0, 'iptal'), (710102, 7101, 1, 'AD', 30.0, 30.0, NULL);""")
    c = sqlite3.connect(db_path)
    try:
        q = (f"SELECT oi.id, {M.kalem_tl_sql()}, {M.spend_sql()} FROM order_items oi "
             "JOIN purchase_orders po ON po.id = oi.order_id WHERE oi.order_id = 7101 ORDER BY oi.id")
        assert c.execute(q).fetchall() == [(710101, 0, None), (710102, 30.0, 30.0)]
    finally:
        c.close()


def _fm(i, firma, ted, fiyat, durum=None):
    return {**_fk(i, firma, fiyat, durum), "supplier_id": ted, "product_id": 1, "cur": "TL", "ukey": "AD",
            "donem_tarihi": f"2025-01-{i:02d}", "kur": 1.0, "tesis_id": None}


def test_supheli_liste_orani_kuralla_tutarli():
    """Gerçek [1, 1000] + iptal 90: medyana oran 0,18; 10× dışı değil, "<1/10" listesine yazılmaz. İptal 9000 yazılır."""
    from app.routers import analiz_ekranlari as AE
    gercek = [_fm(1, 1, 1, 1.0), _fm(2, 1, 1, 1000.0)]
    assert AE._supheli_ayir({"k": gercek + [_fm(3, 1, 1, 90.0, "iptal")]})[1] == []
    sup = AE._supheli_ayir({"k": gercek + [_fm(3, 1, 1, 9000.0, "iptal")]})[1]
    assert [x["id"] for x, _ in sup] == [3] and 9000.0 / sup[0][1] > 10


def _kapsama_v(ks):
    V = I._Veri.__new__(I._Veri)
    V.fiyat, V.kalemler, V._kapsama = {"k": ks}, [], None
    return V


def test_kapsama_iptali_saymaz(monkeypatch):
    monkeypatch.setattr(I, "_kapsama", lambda v, payda: v)
    ks = [_fm(1, 1, 1, 100.0), _fm(2, 1, 1, 110.0), _fm(3, 1, 1, 105.0, "iptal")]
    assert _kapsama_v(ks).kapsama("anomali") == 0          # 2 gerçek + 1 iptal: en az 3 alım yok
    assert _kapsama_v(ks).kapsama("onceki_alim") == 1      # yalnız ikinci gerçek alım
    yalniz_iptal = [_fm(1, 1, 1, 100.0, "iptal"), _fm(2, 1, 1, 110.0)]
    assert _kapsama_v(yalniz_iptal).kapsama("onceki_alim") == 0   # önceki yalnız iptal: kapsam yok


def test_tamami_iptal_iki_tedarikci_veri_yok_der():
    ks = [_fm(1, 1, 1, 100.0, "iptal"), _fm(2, 1, 2, 110.0, "iptal")]
    s = I._u_tedarikci(None, (1, "TL", "AD"), ks)
    assert "1 tedarikçiden" not in s["reason"] and "fiyatlı siparişi yok" in s["reason"]
