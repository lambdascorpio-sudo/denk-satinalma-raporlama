"""DETEKTÖR — içe aktarma sütun eşleme önerisi (Tur 4).

Hata sınıfı (iki kez yaşandı → kök anayasa §7 detektör zorunlu): KISA takma adın, daha uzun ve BAŞKA anlamlı bir
başlığın alt-dizesi olarak eşleşmesi.
  1) "miktar" ⊂ "Depo Stok Miktarı" → sipariş miktarı alanına önerildi.
  2) "birim"  ⊂ "Birim Fiyat"       → ölçü birimi alanına önerildi; kalemlerin `unit`'i fiyat oldu.

Detektör takma ad TABLOSUNU gezer (motorun kendi yardımcılarını değil): yeni takma ad eklendiğinde kendiliğinden
kapsanır. Kırmızı olursa ya takma ad tablosu ya öneri motoru bu sınıfa geri düşmüştür.
"""
import io
import json

import openpyxl
import pytest

from app.services import importer as imp
from app.services.importer import DATA_TYPES, RECOGNIZED_FIELDS, suggest_mapping, suggest_mapping_detay

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _n(s):
    return imp._norm_words(s)


def _takma_adlar(field, dt):
    """Tablodan doğrudan: tanınan alanda tanınan takma adlar; şema alanında türe özel ya da genel liste + etiket."""
    if field in RECOGNIZED_FIELDS:
        return list(imp._RECOGNIZED_ALIASES.get(field, []))
    lst = list(imp._ALIASES_BY_TYPE.get(dt, {}).get(field) or imp._ALIASES.get(field, [field]))
    return lst + [DATA_TYPES[dt]["fields"][field]["label"]]


def _tum_basliklar():
    """Tablodaki her takma ad + her etiket, tüm veri türlerinden: (başlık, sahibi olan alan)."""
    out = set()
    for dt, spec in DATA_TYPES.items():
        for g in spec["fields"]:
            for b in _takma_adlar(g, dt):
                out.add((b, g))
    for g, lst in list(imp._ALIASES.items()) + list(imp._RECOGNIZED_ALIASES.items()):
        for b in lst:
            out.add((b, g))
    return sorted(out)


def _alanlari(headers, dt, samples=None):
    """0. sütunu alan alanlar (bir başlık birden çok alana gidiyorsa hepsi görünür)."""
    return sorted(f for f, v in suggest_mapping(headers, dt, samples).items() if v == 0)


# ─── 1. Alt-dize detektörü: tüm tablo ─────────────────────────────────────────

@pytest.mark.parametrize("dt", list(DATA_TYPES))
def test_detektor_kisa_takma_ad_uzun_basligi_calmaz(dt):
    """F alanının takma adı a, başka bir alanın (herhangi bir veri türünde) takma adı b'nin alt-dizesiyse ve b F'nin
    kendi takma adı değilse: b başlığı F'ye ÖNERİLMEZ. ("birim" ⊂ "Birim Fiyat" → unit'e gitmez; "miktar" ⊂
    "Depo Stok Miktarı" ya da "malzeme" ⊂ "Malzeme Kodu" aynı sınıf.)"""
    basliklar = _tum_basliklar()
    ihlal, denenen = [], 0
    for f in DATA_TYPES[dt]["fields"]:
        kendi = {_n(a) for a in _takma_adlar(f, dt)}
        for a in _takma_adlar(f, dt):
            an = _n(a)
            for b, g in basliklar:
                bn = _n(b)
                if g == f or not an or bn == an or bn in kendi or an not in bn:
                    continue
                denenen += 1
                if suggest_mapping([b], dt).get(f) == 0:
                    ihlal.append(f"{dt}: '{b}' ({g} takma adı) → {f} (kısa takma ad '{a}' yakaladı)")
    assert not ihlal, "\n".join(ihlal)
    assert denenen > 0 or dt == "ledger", "detektör hiçbir çift denemedi — tablo okunamıyor"


# ─── 2. Her takma ad kendi alanına gider; aynı türde iki alana verilen takma ad = belirsizlik ────────────────

# Bilinen, BİLİNÇLİ paylaşım: "Açıklama" talepte/teklifte hem ürün adı hem not olabilir. Kazanan alan sırasıyla
# ürün adıdır (eski davranışta ikisine birden yazılıyordu). Yeni paylaşım bu listeye gerekçeyle eklenmeden kırmızı.
PAYLASILAN_IZINLI = {("requisitions", "aciklama"): "product_name", ("quotes", "aciklama"): "product_name"}
# Belirsiz takma ad (KAPI kararı B, denetim B1): tek başına HİÇBİR alana önerilmez. Motorun kümesinden bağımsız
# yazılır: motor "firma"yı belirsiz saymayı bırakırsa bu test kırmızı olur.
BELIRSIZ_BEKLENEN = {"firma"}


@pytest.mark.parametrize("dt", list(DATA_TYPES))
def test_detektor_takma_ad_kendi_alanina_gider(dt):
    sahip = {}
    for f in DATA_TYPES[dt]["fields"]:
        for a in _takma_adlar(f, dt):
            sahip.setdefault(_n(a), set()).add(f)
    paylasilan = {k for k, v in sahip.items() if len(v) > 1}
    assert paylasilan == {k for (d, k) in PAYLASILAN_IZINLI if d == dt}, \
        f"{dt}: aynı takma ad birden çok alanda: {[(k, sorted(sahip[k])) for k in paylasilan]}"
    ihlal = []
    for f in DATA_TYPES[dt]["fields"]:
        for a in _takma_adlar(f, dt):
            beklenen = PAYLASILAN_IZINLI.get((dt, _n(a)), f)
            want = [] if _n(a) in BELIRSIZ_BEKLENEN else [beklenen]
            got = _alanlari([a], dt)
            if got != want:
                ihlal.append(f"{dt}: '{a}' → {got}, beklenen {want}")
    assert not ihlal, "\n".join(ihlal)


# ─── 3. Bilinen tuzak başlıklar — beklenen alan tablosu ────────────────────────

TUZAK = {
    "orders": {
        "Depo Stok Miktarı": None, "Birim Fiyat": "unit_price", "Birim Fiyatı": "unit_price",
        "Sipariş Miktarı": "quantity", "Teslim Alınan Miktar": "received_qty", "Fatura Tarihi": "invoice_date",
        "Sipariş Tarihi": "order_date", "Talep Tarihi": "request_date",   # T24A: ayrı alan "Tedarikçi Kodu": "supplier_code",
        "Malzeme Kodu": "product_code", "Malzeme Adı": "product_name", "Ölçü Birimi": "unit",
        "KDV Hariç Tutar": "amount_excl_tax", "KDV Dahil Tutar": "amount_incl_tax", "Döviz Kuru": "exchange_rate",
        "Para Birimi": "currency", "Stok Miktarı": None, "Sipariş": None, "İrsaliye No": "waybill_no",
    },
    "requisitions": {
        "Depo Stok Miktarı": None, "Birim Fiyat": None, "Birim Fiyatı": None, "Teslim Alınan Miktar": None,
        "Sipariş Tarihi": None, "Malzeme Kodu": "product_code", "Ölçü Birimi": "unit", "Döviz Kuru": None,
        "Para Birimi": "currency", "Sipariş Miktarı": "quantity",
    },
    "quotes": {
        # Tur 13 (şema sözleşmesi §2): teklifte malzeme kodu artık kendi alanı (ürün bağı önce kodla)
        "Depo Stok Miktarı": None, "Birim Fiyat": "price", "Malzeme Kodu": "product_code", "Ölçü Birimi": "unit",
        "Döviz Kuru": "exchange_rate", "Para Birimi": "currency",   # T30A: teklifin kendi kur alanı
    },
}
_TUZAK_DURUM = [(dt, h, f) for dt, d in TUZAK.items() for h, f in d.items()]


def _tr_buyuk(s):
    return s.replace("i", "İ").replace("ı", "I").upper()


@pytest.mark.parametrize("dt,baslik,beklenen", _TUZAK_DURUM)
def test_detektor_tuzak_basliklar(dt, baslik, beklenen):
    want = [beklenen] if beklenen else []
    for varyant in (baslik, _tr_buyuk(baslik), baslik.lower(), f"  {baslik}  "):   # Türkçe İ/ı + boşluk
        assert _alanlari([varyant], dt) == want, (dt, varyant)


def test_depo_stok_miktari_yaninda_miktar():
    """RAPOR-m1 devri: iki sütun yan yana — miktar gerçek 'Miktar' sütununa, stok sütunu boşta."""
    for h in (["Depo Stok Miktarı", "Miktar"], ["Miktar", "Depo Stok Miktarı"]):
        m = suggest_mapping(h, "orders")
        assert m["quantity"] == h.index("Miktar"), h
    m = suggest_mapping(["Sipariş No", "Birim", "Birim Fiyat", "Para Birimi", "Döviz Kuru"], "orders")
    assert (m["unit"], m["unit_price"], m["currency"], m["exchange_rate"]) == (1, 2, 3, 4)


# ─── 4. Tür kalkanı + şüpheli bayrağı ─────────────────────────────────────────

def test_kod_alanina_sayisal_sutun_onerilmez():
    h = ["Birim", "Ölçü Birimi"]
    ornek = {0: [3749.17, "200", "9.865,83", 0.22], 1: ["AD", "KG", "M3", "AD"]}
    m, s = suggest_mapping_detay(h, "orders", ornek)
    assert m["unit"] == 1                                           # sayısal 'Birim' atlanır, metin sütunu alınır
    m, s = suggest_mapping_detay(["Birim"], "orders", {0: ornek[0]})
    assert m["unit"] is None
    assert s["unit"]["tur"] == "tur_celiskisi" and s["unit"]["onerildi"] is False and s["unit"]["sutun"] == 0
    m, s = suggest_mapping_detay(["Para Birimi"], "orders", {0: [1, 2, 3]})
    assert m["currency"] is None and s["currency"]["tur"] == "tur_celiskisi"


def test_sayisal_alana_metin_sutun_onerilmez_ve_kismi_isaretlenir():
    m, s = suggest_mapping_detay(["Miktar"], "orders", {0: ["ADET", "KG", "bol"]})
    assert m["quantity"] is None and s["quantity"]["tur"] == "tur_celiskisi"
    m, s = suggest_mapping_detay(["Miktar"], "orders", {0: ["1.234,50", 3, "12"]})
    assert m["quantity"] == 0 and "quantity" not in s
    m, s = suggest_mapping_detay(["Toplam Miktar"], "orders")
    assert m["quantity"] == 0 and s["quantity"]["tur"] == "kismi_eslesme" and s["quantity"]["onerildi"] is True
    m, s = suggest_mapping_detay(["Sipariş No", "Miktar"], "orders")
    assert s == {}                                                  # birebir başlıkta bayrak yok


def _xlsx(headers, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def test_onizleme_supheli_bayragi_api(admin_client):
    h = ["Sipariş No", "Birim", "Birim Fiyat"]
    rows = [["S1", 12.5, 12.5], ["S2", 7, 7]]
    j = admin_client.post("/api/import/preview", files={"file": ("v.xlsx", _xlsx(h, rows), XLSX)}).json()
    sm, sp = j["suggested_mappings"]["orders"], j["suspect_mappings"]["orders"]
    assert sm["unit"] is None and sm["unit_price"] == 2
    assert sp["unit"] == {"tur": "tur_celiskisi", "sutun": 1, "baslik": "Birim", "onerildi": False,
                          "neden": sp["unit"]["neden"]}
    assert set(j["suspect_mappings"]) == set(DATA_TYPES)
    metin = "Sipariş No\tBirim\tBirim Fiyat\r\nS1\t12,5\t12,5\r\nS2\t7\t7\r\n"
    p = admin_client.post("/api/import/paste/preview", json={"metin": metin}).json()
    assert p["suggested_mappings"]["orders"]["unit"] is None
    assert p["suspect_mappings"]["orders"]["unit"]["tur"] == "tur_celiskisi"
    json.dumps(p["suspect_mappings"])                                # JSON'a dökülebilir


# ═══ Düzeltme turu — taze-göz denetimi (iç kayıt B1-B4, KAPI kararları) ═══════════

from app.routers import export as ex                                   # noqa: E402

# ─── B1: "Firma" belirsiz başlık (KAPI kararı B) ──────────────────────────────

@pytest.mark.parametrize("dt", ["orders", "quotes", "ledger"])
def test_b1_firma_tek_basina_onerilmez_tedarikci_dogru_sutuna(dt):
    for firma in ("Firma", "FİRMA", "firma"):
        h = ["Sipariş No", firma, "Tedarikçi", "Para Birimi"]          # export.py ORDER_COLUMNS düzeni
        m, s = suggest_mapping_detay(h, dt)
        assert m["supplier_name"] == 2, (dt, firma, m)
        assert 1 not in m.values(), (dt, firma, m)
        m, s = suggest_mapping_detay(["Sipariş No", firma], dt)
        assert 1 not in m.values(), (dt, firma, m)
        assert s["supplier_name"] == {"tur": "belirsiz_baslik", "sutun": 1, "baslik": firma, "onerildi": False,
                                      "neden": s["supplier_name"]["neden"]}


def test_b1_firma_pano_baslik_tanimasi_korunur():
    assert imp.bilinen_baslik("Firma") and imp.bilinen_baslik("FİRMA")


# ─── B2: gidiş-dönüş — uygulamanın KENDİ dışa aktarım başlıkları kendi içe aktarımında ────────────────────────
# Tablo: (export.py sütun listesi, veri türü) → {başlık: beklenen alan}. Tabloda olmayan başlık HİÇBİR alana
# gitmemeli. export.py'ye yeni *_COLUMNS listesi eklenirse test tabloya satır eklenmeden kırmızı olur.

_SIP_ORTAK = {"Sipariş No": "order_no", "Firma Kodu": "company_code", "Tedarikçi": "supplier_name",
              "Tedarikçi VKN": "supplier_vkn", "Onay Tarihi": "approval_date", "Sipariş Tipi": "order_type",
              "Para Birimi": "currency", "Kur": "exchange_rate", "Tutar (KDV Hariç)": "amount_excl_tax",
              "Teslim Durumu": "delivery_status", "Fatura Durumu": "invoice_status"}
GIDIS_DONUS = {
    # Tablo filtresi turu (Talepler listesi): talep Excel'i geri yüklenince her sütun kendi alanına (türetilenler: Durum,
    # Sipariş, Bekleme hiçbir alana önerilmez)
    ("TALEP_COLUMNS", "requisitions"): {"Talep No": "req_no", "Tarih": "request_date", "Firma Kodu": "company_code",
                                        "Malzeme Kodu": "product_code", "Malzeme": "product_name", "Miktar": "quantity",
                                        "Birim": "unit", "Talepçi": "requestor", "İstek Tipi": "req_type"},
    # Tur 29-B: "Sipariş Tarihi" kendi alanına döner; "Dönem Tarihi" türetilmiştir → hiçbir alana önerilmez
    ("ORDER_COLUMNS", "orders"): dict(_SIP_ORTAK, **{"Talep Tarihi": "request_date", "Sipariş Tarihi": "order_date",
                                                        "Tutar (KDV Dahil)": "amount_incl_tax",
                                                        "Ödeme Koşulu": "payment_terms", "Talepçi": "requestor"}),
    ("SUPPLIER_COLUMNS", "orders"): {"Tedarikçi": "supplier_name", "VKN": "supplier_vkn",
                                        "Tedarikçi Kodu": "supplier_code"},
    ("SUPPLIER_COLUMNS", "ledger"): {"Tedarikçi": "supplier_name", "VKN": "supplier_vkn",
                                     "Güncel Bakiye (TL)": "balance_tl"},
    # price YOK: "Kazanan Teklif Fiyatı" ile "Olası Fiyat Birimi Farkı" eşit özgüllükte → belirsiz_baslik, öneri yok
    ("QUOTE_COLUMNS", "quotes"): {"Ürün Adı": "product_name", "Para Birimi": "currency", "Ürün Kodu": "product_code",
                                  "Kazanan Tedarikçi": "supplier_name", "Sipariş Miktarı": "quantity"},
    # Tur 4 M1b seçili kalem Excel'i: "Birim" ölçü birimine, "Birim Fiyat" birim fiyata; türetilmiş sütunlar
    # (TL çevrimli tutar, ürün ortalaması, sapma) hiçbir alana önerilmez (KAPI birleştirmede ekledi).
    ("ITEM_COLUMNS", "orders"): {"Sipariş No": "order_no", "Onay Tarihi": "approval_date", "Firma Kodu": "company_code",
                                    "Tedarikçi": "supplier_name", "Ürün Kodu": "product_code", "Ürün Adı": "product_name",
                                    "Miktar": "quantity", "Birim": "unit", "Birim Fiyat": "unit_price",
                                    "Para Birimi": "currency", "Tutar (KDV Hariç)": "amount_excl_tax",
                                    "Teslim Durumu": "delivery_status", "Fatura Durumu": "invoice_status",
                                    # Tur 13 kalem sütunları kendi alanlarına döner
                                    "Söz Verilen Teslim Tarihi": "termin_tarihi", "Fatura Tutarı": "fatura_tutari",
                                    "Fatura No": "fatura_no", "Sipariş Durumu": "siparis_durumu",
                                    "Kapanma/İptal Tarihi": "kapanma_tarihi"},
    # Tur 5 Ürünler Excel'i: yalnız kod/ad/son birim fiyat/para birimi eşlenir; türetilmiş sütunlar (harcama, sapma,
    # tasarruf, "TL'ye çevrilemeyen kalem") hiçbir alana önerilmez (ilk başlık "Kur Yok Kalem" kur alanına gidiyordu).
    ("PRODUCT_COLUMNS", "orders"): {"Ürün Kodu": "product_code", "Ürün Adı": "product_name",
                                       "Son Birim Fiyat": "unit_price", "Para Birimi": "currency"},
    ("QUOTE_COLUMNS", "orders"):{"Talep No": "req_no", "Ürün Kodu": "product_code", "Ürün Adı": "product_name",
                                     "Para Birimi": "currency", "Kazanan Tedarikçi": "supplier_name",
                                     "Sipariş Birim Fiyatı": "unit_price", "Sipariş Miktarı": "quantity"},
    # Tur 18E2 Tasarruf fırsatı Excel'i: yalnız ürün kodu/adı, miktar, para birimi eşlenir; tutar/tasarruf/en düşük
    # teklif gibi türetilmiş sütunlar hiçbir sipariş alanına önerilmez.
    ("SAVING_COLUMNS", "orders"): {"Ürün Kodu": "product_code", "Ürün Adı": "product_name", "Miktar": "quantity",
                                   "Para Birimi": "currency"},
    # Tur 43 T1 Ürün teklif geçmişi Excel'i (/api/export/products/{id}/teklifler.xlsx): teklif yüklemesine geri döner —
    # her ham alan kendi teklif alanına; türetilmiş sütunlar (Durum, Bağlı sipariş, Vade) hiçbir alana önerilmez.
    ("URUN_TEKLIF_COLUMNS", "quotes"): {"Teklif tarihi": "quote_date", "Tedarikçi": "supplier_name", "Fiyat": "price",
                                        "Ölçü birimi": "unit", "Para birimi": "currency", "Miktar": "quantity",
                                        "RFQ no": "rfq_no", "Ödeme koşulu": "odeme_kosulu"},
}


def test_b2_gidis_donus_tablosu_tum_export_listelerini_kapsar():
    listeler = {n for n in dir(ex) if n.endswith("_COLUMNS") and isinstance(getattr(ex, n), list)}
    assert listeler == {k for k, _ in GIDIS_DONUS}, "export.py'de tabloya girmemiş *_COLUMNS listesi var"


@pytest.mark.parametrize("liste,dt", list(GIDIS_DONUS))
def test_b2_gidis_donus_export_basliklari(liste, dt):
    hs = [c[0] for c in getattr(ex, liste)]
    m = suggest_mapping(hs, dt)
    got = {hs[v]: f for f, v in m.items() if v is not None}
    assert got == GIDIS_DONUS[(liste, dt)]


@pytest.mark.parametrize("dt", list(DATA_TYPES))
def test_b2_gidis_donus_bos_sablon(dt):
    """/api/import/template/{dt} başlıkları (alan etiketleri, alan sırasıyla) → her sütun kendi alanına."""
    fields = list(DATA_TYPES[dt]["fields"])
    labels = [DATA_TYPES[dt]["fields"][f]["label"] for f in fields]
    assert suggest_mapping(labels, dt) == {f: i for i, f in enumerate(fields)}


def _ters_takma_ad_sirasi(monkeypatch):
    ters = lambda d: {k: list(reversed(v)) for k, v in d.items()}      # noqa: E731
    monkeypatch.setattr(imp, "_ALIASES", ters(imp._ALIASES))
    monkeypatch.setattr(imp, "_RECOGNIZED_ALIASES", ters(imp._RECOGNIZED_ALIASES))
    monkeypatch.setattr(imp, "_ALIASES_BY_TYPE", {dt: ters(d) for dt, d in imp._ALIASES_BY_TYPE.items()})


_COK_BASLIKLI = (
    [[c[0] for c in getattr(ex, n)] for n in sorted({k for k, _ in GIDIS_DONUS})]
    + [[f["label"] for f in DATA_TYPES[dt]["fields"].values()] for dt in DATA_TYPES]
    + [["Sipariş No", "Firma", "Tedarikçi"], ["Depo Stok Miktarı", "Miktar"], ["Miktar", "Sipariş Miktarı"],
       ["Birim", "Ölçü Birimi", "Birim Fiyat", "Para Birimi", "Döviz Kuru"], ["Malzeme Adı", "Malzeme Kodu"]]
)


@pytest.mark.parametrize("dt", list(DATA_TYPES))
def test_b2_iki_birebir_aday_takma_ad_sirasindan_bagimsiz(dt, monkeypatch):
    """Çok başlıklı satırda iki TAM aday varsa sonuç takma ad listesinin SIRASINA bağlı olmamalı ("Firma" ile
    "Tedarikçi" gibi). Takma ad listeleri ters çevrilip aynı sonuç beklenir."""
    once = [suggest_mapping(h, dt) for h in _COK_BASLIKLI]
    _ters_takma_ad_sirasi(monkeypatch)
    sonra = [suggest_mapping(h, dt) for h in _COK_BASLIKLI]
    fark = [(h, {f: (once[i][f], sonra[i][f]) for f in once[i] if once[i][f] != sonra[i][f]})
            for i, h in enumerate(_COK_BASLIKLI) if once[i] != sonra[i]]
    assert not fark, fark


# ─── B3: tür kalkanı eşikleri (çoğunluk kuralı) ───────────────────────────────

@pytest.mark.parametrize("baslik,alan,ornek,beklenen", [
    ("Miktar", "quantity", ["AD", "KG", 1], None),          # 1/3 sayı → sayısal alana önerilmez
    ("Miktar", "quantity", ["AD", "KG", 1, 2], None),       # eşitlik (2/4) → sayısal alana önerilmez
    ("Miktar", "quantity", ["AD", 1, 2], 0),                # 2/3 sayı → önerilir
    ("Birim", "unit", ["AD", 1, 2], None),                  # 2/3 SAYI → kod alanına önerilmez
    ("Birim", "unit", ["AD", "KG", 1, 2], 0),               # eşitlik (2/4) → kod alanına önerilir
    ("Birim", "unit", ["AD", "KG", 1], 0),                  # 1/3 sayı → önerilir
    ("Onay Tarihi", "approval_date", ["x", "y", "05.01.2026", "06.01.2026"], None),   # eşitlik → önerilmez
    ("Onay Tarihi", "approval_date", ["x", "05.01.2026", "06.01.2026"], 0),
])
def test_b3_tur_kalkani_esikleri(baslik, alan, ornek, beklenen):
    assert suggest_mapping([baslik], "orders", {0: ornek})[alan] == beklenen


def test_b3_tarih_metni_sayi_sayilmaz():
    assert not imp._looks_number("12.03.2024") and not imp._looks_number("2024-03-12")
    assert imp._looks_number("1.234,50") and imp._looks_number("12.5") and imp._looks_number(3)
    m, s = suggest_mapping_detay(["Miktar"], "orders", {0: ["12.03.2024", "13.03.2024", "14.03.2024"]})
    assert m["quantity"] is None and s["quantity"]["tur"] == "tur_celiskisi"


# ─── B4: çakışmada daha çok sözcüklü (daha özgül) takma ad kazanır ─────────────

@pytest.mark.parametrize("h,alan,beklenen", [
    (["Miktar", "Sipariş Miktarı"], "quantity", "Sipariş Miktarı"),
    (["Sipariş Miktarı", "Miktar"], "quantity", "Sipariş Miktarı"),
    (["Birim", "Ölçü Birimi"], "unit", "Ölçü Birimi"),
    (["Ölçü Birimi", "Birim"], "unit", "Ölçü Birimi"),
])
def test_b4_sozcuk_sayisi_onceligi(h, alan, beklenen):
    assert suggest_mapping(h, "orders")[alan] == h.index(beklenen)
