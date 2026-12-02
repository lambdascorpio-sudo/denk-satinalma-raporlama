"""Hazır raporlar (Mesaj 28 — Raporlar 1/3, sunucu) + rapor düzeltmesinin kapsam dışı notları (EK).

  K   katalog: 9 konu, 24 hazır rapor, tasarımdaki sıra ve metin birebir ("ödedik" değil "sipariş verdik")
  Y   yetki = YOKLUK: kişi raporları yalnız ekip.kisi, Yönetici raporları yalnız yönetici ekranı, kaynak ekranı kapalı
      rapor/konu listede YOK; doğrudan istek 403
  S   evrensel sütunlar: gereken sütun yüklenmemişse rapor listede kalır, kilit "şu sütunu yükle"; çalışınca null
  E   eşitlik: her hazır raporun her sayısı = karşılık gelen ekran ucu (aynı kapsam: yıl, firma, alan süzgeci)
  X   Excel: ilk 4 satır kapak, ham TRY + formüllü toplam, Dayanak / Kur yok / Veri yok sayfaları
  F   firma kapsamı dışından sayı sızmaz
  EK1 rapor BOYUTU da ekran kapısına bağlı (tedarikçi boyutu → Tedarikçiler)
  EK2 Keşfet kişi boyutu ekip.kisi ister
  EK3 bütün ölçülerin n'i iptal kalemi saymaz (tedarikçi sayısı dahil)
  EK4 paylaşılan raporda sahibin kullanıcı adı alıcıya dönmez
Veriler uydurma; firma/tedarikçi/kişi adları gerçek değildir."""
import io
import json
import sqlite3

import openpyxl
import pytest

from app import yetki_profili as YP
from app.services import hazir_raporlar as H
from tests import excel_yardim as EY
from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil

A, B = 1, 2
GIZLI = "GIZLIB"

TASARIM = [  # (konu, soru, ne göreceksiniz) — m28-kutuphane sırası; KAPI: "ödedik" → "sipariş verdik"
    ("harcama", "Hangi tedarikçiye ne kadar sipariş verdik?",
     "Tedarikçi başına harcama; firmaya, kategoriye ya da aya göre kır."),
    ("harcama", "Harcamamız aydan aya nasıl değişti?", "24 ay, her firma ayrı çizgi; geçen yılla fark."),
    ("harcama", "Hangi kategoride kaç tedarikçiyle çalışıyoruz?", "Kategori başına tedarikçi sayısı ve ilk üçün payı."),
    ("harcama", "Hangi ürünleri tek kaynaktan alıyoruz?", "Son 12 ayda tek tedarikçiden alınan ürünler ve harcaması."),
    # Tur 40 (R1): yeni hazır raporlar — harcama + "Ürün ve fiyat" konusu
    ("harcama", "Hangi kategoride harcama arttı ya da azaldı?",
     "Kategori başına iki dönem harcaması ve farkı; seçili yıl önceki yılla, tarih aralığı önceki eşit aralıkla."),
    ("harcama", "Hangi firmamız ne kadar harcıyor, neye?", "Firma × kategori harcaması; yalnız yetkili olduğunuz firmalar."),
    ("harcama", "Döviz cinsinden ne kadar alıyoruz, kur bize ne kadara mal oldu?",
     "Para birimi başına kendi tutarı ve siparişin kuruyla TL karşılığı; kuru olmayan kalem ayrı sayılır."),
    ("harcama", "Bu dönemde ilk kez çalıştığımız tedarikçiler hangileri, ne kadar harcadık?",
     "Seçili dönemden önce hiç siparişi olmayan tedarikçiler ve dönemdeki harcaması."),
    ("urun", "Bu tarih aralığında hangi ürünleri, kaç adet, kaça aldık?",
     "Ürün başına miktar, harcama ve son birim fiyat; tarih aralığı yıl yerine geçer."),
    ("urun", "Hangi ürünün birim fiyatı arttı, ne kadar?",
     "Önceki alıma göre pahalı alınan kalemler ve TL etkisi; ürün başına ilk alım ayına göre son değişim."),
    ("urun", "En çok harcama yaptığımız 50 ürün hangileri, kimden alıyoruz?",
     "Harcamaya göre ilk 50 ürün; payı, ABC sınıfı ve kaç tedarikçiden alındığı. Satır ürün kartını açar."),
    ("urun", "Aynı ürünü farklı tedarikçiden farklı fiyata mı alıyoruz?",
     "Birden çok tedarikçiden alınan ürünler; hep en ucuzdan alınsaydı fark (üst sınır)."),
    ("urun", "Uzun süredir alınmayan ürünler ve tedarikçiler hangileri?",
     "Son alımı en eski ürünler; en eski tedarikçi. Süre veri tarihine göre okunur, bugüne göre değil."),
    # Tur 42 K1: parçalı alım (tanım tek yerde: app/services/analytics/parcali_alim.py)
    ("urun", "Aynı ürünü kısa aralıklarla küçük siparişlerle mi alıyoruz?",
     "Aynı tedarikçiden aynı ürün, kısa pencerede birden çok sipariş (varsayılan 7 gün içinde en az 2; pencere ve "
     "sayı değiştirilebilir). Sipariş başına miktar dağılımı birim bazında; farklı birim toplanmaz. İptal hariç."),
    # Tur 48-R: Sipariş alışkanlığı (tanım app/services/analytics/siparis_aliskanligi.py)
    ('aliskanlik', 'Hangi ürünü ne sıklıkla, ne kadar sipariş ediyoruz?',
     'Ürün başına sipariş sayısı, medyan sipariş aralığı, sipariş başına miktar, son ve beklenen sonraki sipariş, en sık gün ve ay. 3 sipariş gününden az üründe aralık “veri yok”.'),
    ('aliskanlik', 'Hangi ürünü hangi tedarikçiden ne sıklıkla sipariş ediyoruz?',
     'Ürün × tedarikçi başına sipariş sayısı, medyan sipariş aralığı, sipariş başına miktar, son ve beklenen sonraki sipariş, en sık gün ve ay. 3 sipariş gününden az satırda aralık “veri yok”.'),
    ("teklif", "En ucuz teklifi nerede seçmedik, bize kaça mal oldu?",
     "Kazanan ile rakiplerin en düşük teklifi farkı × miktar. Gerekçe alanı gelmiyor."),
    ("teklif", "Teklifle ne kadar tasarruf ettik?", "Medyan teklif ile seçilen teklif farkı; sağlanan ve kaçan yan yana."),
    ("teklif", "Hangi siparişler teklifsiz verildi?", "Teklife bağlanmayan siparişler; 25.000 TL eşiği Ayarlar’dan."),
    # Tur 41 A: dönem satınalma özeti (kullanıcının Q3 / PO001 raporu)
    ("teklif", "Dönem satınalma özeti: en çok aldığımız ürünlerde diğer tekliflere göre neredeyiz?",
     "Seçilen sıralamaya göre (varsayılan harcama) seçilen sayıda ilk ürün: adet, ortalama birim fiyat, seçilen hariç "
     "diğer tekliflerin ortalaması, ortalamaya göre tasarruf ve vade. Yalnız teklif evrakı siparişleri (Ayarlar; "
     "varsayılan PO001)."),
    # Mesaj 29 (m29b): yeni konu "Nakliye ve ticari şartlar" — Teklif ve tasarruf'un altında
    ("nakliye", "Nakliyeye ne kadar ödüyoruz, hangi tedarikçide malın yüzde kaçı?",
     "Nakliye kalemleri; tedarikçi, firma ve kategori başına, malın yüzdesiyle."),
    ("nakliye", "Hangi tekliflerde en ucuz fiyat toplam maliyette en ucuz değildi?",
     "Fiyat + siparişteki nakliye kalemi; nakliye hariç, kargo ve kendi aracımızda bedel bilinmiyorsa ayrı."),
    ("nakliye", "En ucuzu seçmediğimiz yerde fark ticari şarttan mı?",
     "Fiyat farkı ve bilinen toplam maliyet farkı yan yana; yükleme tipi, ödeme koşulu, teslim günü."),
    ("nakliye", "Hangi tedarikçide ayrı nakliye ödüyoruz, hangisinde ödemiyoruz?",
     "Ayrı nakliye kalemi olan ve olmayan tedarikçiler; olmayanda “dahil olabilir, bilinmiyor”."),
    ("ekip", "Kim ne kadar alıyor, ne kadar hızlı?", "Satınalmacı başına harcama, sipariş ve talepten siparişe gün."),
    ("ekip", "Kim ne kadar hızlı onaylıyor?", "Onaylayan başına bekleme süresi ve bekleyen onay sayısı."),
    ("ekip", "Talepleri kim açıyor, ne kadarı siparişe dönüyor?", "Talepçi başına talep sayısı ve siparişe dönüş oranı."),
    ("ekip", "Dönem satınalma özeti: satınalmacı başına tutar ve işlem sayısı?",
     "Satınalmacı başına TL tutar, sipariş (işlem) ve kalem sayısı; iptal hariç. Evrak tipini Süzgeç'ten seçin."),
    ("talep", "Hangi talepler siparişe dönmedi?", "Talep sayısı ve siparişe dönüş medyanı; satır listesi Talepler ekranında."),
    ("talep", "Talepten siparişe kaç gün geçiyor?", "Tedarikçi başına medyan gün; en yavaş on tedarikçi."),
    ("onay", "Hangi siparişler hangi onay aşamasında bekliyor?", "Aşama başına bekleyen sipariş ve en eski bekleyen."),
    ("onay", "Onayı eksik siparişler hangileri?", "Onaylayan alanı boş siparişler, tutar sırasıyla."),
    # Tur 48-R: Açık siparişler (kaynak: Açık siparişler ekranı uçları)
    ('acik', 'Açık siparişlerde hangi tedarikçide ne bekliyor?',
     'Gecikmiş, termini yaklaşan, fatura bekleyen, fiyat farklı ve yanlış bağlanma şüpheli kalemler; tedarikçi başına kalem ve TL. Açık siparişler ekranının kuyruklarıyla aynı hesap.'),
    ('acik', 'Açık siparişler firmalarımıza göre nasıl dağılıyor?',
     'Gecikmiş, termini yaklaşan, fatura bekleyen, fiyat farklı ve yanlış bağlanma şüpheli kalemler; firma başına kalem ve TL. Açık siparişler ekranının kuyruklarıyla aynı hesap.'),
    ('acik', 'Açık siparişler hangi satınalmacıda bekliyor?',
     'Gecikmiş, termini yaklaşan, fatura bekleyen, fiyat farklı ve yanlış bağlanma şüpheli kalemler; satınalmacı başına kalem ve TL. Açık siparişler ekranının kuyruklarıyla aynı hesap.'),
    ('acik', 'Gecikmiş açık kalemler hangi tedarikçide, kaç gün gecikmiş?',
     'Tedarikçi başına gecikmiş açık kalem, gecikme gün dağılımı (1–7, 8–30, 31–90, 90 gün üstü) ve açık tutar; gecikme veri tarihine göre.'),
    ('acik', 'Termini yaklaşan açık kalemler hangileri?',
     'Termini veri tarihinden itibaren Ayarlar’daki gün içinde dolan açık kalemler; kalan miktar ve tutar.'),
    ("teslim", "Tedarikçiler zamanında ve tam teslim ediyor mu?",
     "Tedarikçi başına OTIF ve teslim süresi; kategori medyanıyla."),
    ("teslim", "Geciken açık satırlar hangileri?", "Teslim tarihi geçmiş, gelmemiş kalemler ve gecikme günü."),
    ("teslim", "Tedarikçilerimizin karnesi nasıl?", "Fiyat, teslim ve cüzdan payı tek tabloda; iki dönem yan yana."),
    # Tur 42 K1: söz verilen ile gerçekleşen teslim süresi
    ("teslim", "Söz verilen ile gerçekleşen teslim süresi ürün, kategori ya da tedarikçi bazında nasıl?",
     "Söz verilen süre (termin − onay) ile gerçekleşen süre (stok giriş − onay) yan yana; sapma artı = geç. "
     "Kırılım: tedarikçi, ürün ya da ürün grubu. İptal kalem hariç."),
    # Tur 48-R: teslim durumu dağılımı
    ('teslim', 'Hangi tedarikçi tam, eksik ya da fazla teslim ediyor?',
     'Tedarikçi başına tam, eksik, fazla teslim ve hiç gelmeyen kalem; tolerans Ayarlar’dan. İptal kalem hariç.'),
    ('teslim', 'Teslim durumu aydan aya nasıl değişti?',
     'Sipariş ayına göre tam, eksik, fazla teslim ve hiç gelmeyen kalem; tolerans Ayarlar’dan. İptal kalem hariç.'),
    ("bulgu", "Geçen dönemden bu yana hangi bulgular yeni?", "Yeni, kapanan ve süren bulgular; tutarıyla."),
    ("bulgu", "Açık riskler hangileri, kimde?", "Risk türü, tutar ve sorumlu; en eskiden başlar."),
    ("fatura", "Teslim aldık, faturası gelmedi mi?", "Teslim edilmiş ama faturası eşleşmemiş kalemler."),
    ("fatura", "Fatura siparişle tutmuyor mu?", "Fatura ile sipariş arasında fiyat ya da miktar farkı."),
    ("fatura", "Ödeme vadelerimiz ne durumda?", "Tedarikçi başına vade, peşin ödemeler ve döviz."),
    # Tur 48-R: fatura fiyat sapması kalem listesi
    ('fatura', 'Hangi kalemlerde fatura fiyatı siparişten farklı?',
     'Fatura birim fiyatı sipariş birim fiyatından eşik dışı kalemler: fatura no, tarihler, kur ve TL farkı. Birim/tutar uyumsuz (şüpheli) kalem toplama girmez, ayrı sayılır.'),
    ("yonetici", "Kural dışı ne kadar harcadık?", "Teklifsiz ve onaysız harcama; 2023 ile."),
    ("yonetici", "Hangi siparişler tek siparişte birleşebilirdi?", "Aynı hafta aynı tedarikçiye verilen ayrı siparişler."),
]
KONU_ADLARI = ["Harcama ve tedarikçi", "Ürün ve fiyat", "Sipariş alışkanlığı", "Teklif ve tasarruf",
               "Nakliye ve ticari şartlar", "Ekip", "Talep → sipariş", "Onay akışı", "Açık siparişler", "Teslim ve karne",
               "Bulgular, risk ve uyum", "Fatura ve ödeme", "Yönetici Göstergeleri"]
VERI = list(YP.VERI_EKRANLARI) + [YP.SATINALMACI_ADI]   # yönetim ve gizli (yonetici) ekranı hariç tüm veri ekranları + raporlar; 53-P5: ad açık


def _onay(ad, zaman):
    return f"1 - {ad} / {zaman}"


def _tohum(db_path, termin=True):
    """İki firma; A'da iptal kalem, dövizli + kur yok kalem, teklifli ve teklifsiz sipariş, gecikmiş açık kalem,
    faturası gelmemiş teslim; B tümüyle GIZLI işaretli (sızma tuzağı)."""
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', '{GIZLI}-FIRMA');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Ted Bir', '1001', 'T1'),
            (2, 'Ted Iki', '1002', 'T2'), (3, 'Ted Uc', '1003', 'T3'), (9, '{GIZLI}-TED', '9999', 'TB');
        INSERT INTO product_categories(id, name, parent_id) VALUES (1, 'Kat Kok', NULL), (2, 'Kat Alt', 1),
            (9, '{GIZLI}-KAT', NULL);
        INSERT INTO products(id, code, name, category_id, unit) VALUES (1, 'U-1', 'Urun Bir', 1, 'AD'),
            (2, 'U-2', 'Urun Iki', 2, 'AD'), (9, '{GIZLI}-U', '{GIZLI}-URUN', 9, 'AD');
    """)
    sip = [  # id, firma, ted, tarih, para, kur, onay, talep, alici, vade, odeme
        (1, A, 1, "2025-01-10", "TRY", 1.0, _onay("Onayci Bir", "11.01.2025 10:00:00"), "T-1", "Alici Bir",
         "30 Gün", "Havale"),
        (2, A, 1, "2025-01-12", "TRY", 1.0, _onay("Onayci Bir", "13.01.2025 10:00:00"), None, "Alici Bir",
         "Peşin", "Kredi Kartı"),
        (3, A, 2, "2025-02-03", "EUR", 30.0, None, "T-3", "Alici Iki", "60 Gün", "Havale"),
        (4, A, 3, "2025-03-05", "USD", None, _onay("Onayci Iki", "06.03.2025 09:00:00"), None, "Alici Iki",
         "30 Gün", "Havale"),
        (5, A, 2, "2024-06-01", "TRY", 1.0, _onay("Onayci Bir", "02.06.2024 10:00:00"), None, "Alici Bir",
         "30 Gün", "Havale"),
        (9, B, 9, "2025-01-11", "TRY", 1.0, _onay(f"{GIZLI}-ONAYCI", "12.01.2025 10:00:00"), "B-1", f"{GIZLI}-ALICI",
         "90 Gün", "Havale"),
    ]
    for s in sip:
        no = f"{GIZLI}-S{s[0]}" if s[1] == B else f"S-{s[0]}"
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, "
                  "order_type, currency, exchange_rate, source, approval_info, internal_req_no, buyer, payment_terms, "
                  "payment_method) VALUES (?,?,?,?,?,?,'PO001',?,?,'SA',?,?,?,?,?)",
                  (s[0], no, s[1], s[2], s[3], s[3], s[4], s[5], s[6], s[7], s[8], s[9], s[10]))
    kalem = [  # sipariş, ürün, miktar, fiyat, teslim, stok giriş, termin, fatura durumu, fatura tutarı, satır durumu
        (1, 1, 10, 100.0, "OK", "2025-01-20", "2025-01-25", "Faturalandı", 1000.0, None),
        (1, 2, 5, 40.0, "OK", "2025-01-21", "2025-01-25", None, None, None),
        (1, 2, 1, 999.0, None, None, "2025-01-25", None, None, "iptal"),
        (2, 1, 4, 110.0, "Kısmen", None, "2025-02-01", None, None, None),
        (3, 2, 3, 20.0, "OK", "2025-02-10", "2025-02-08", "Faturalandı", 70.0, None),
        (4, 1, 2, 50.0, None, None, "2025-03-20", None, None, None),
        (5, 1, 6, 90.0, "OK", "2024-06-10", "2024-06-15", "Faturalandı", 540.0, None),
        (9, 9, 7, 777777.0, "Kısmen", None, "2025-01-20", None, None, None),
    ]
    for k in kalem:
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
                  "delivery_status, stock_entry_date, promised_date, invoice_status, invoice_amount, line_status) "
                  "VALUES (?,?,?,'AD',?,?,?,?,?,?,?,?)",
                  (k[0], k[1], k[2], k[3], k[2] * k[3], k[4], k[5], k[6] if termin else None, k[7], k[8], k[9]))
    for talep, ted, firma, urun, fiyat, tarih in [("T-1", 1, A, 1, 100.0, "2025-01-05"), ("T-1", 2, A, 1, 95.0,
                                                                                         "2025-01-06"),
                                                 ("T-3", 2, A, 2, 600.0, "2025-01-30"), ("T-3", 3, A, 2, 650.0,
                                                                                         "2025-01-31"),
                                                 ("B-1", 9, B, 9, 777777.0, "2025-01-05")]:
        c.execute("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, "
                  "unit, currency, quote_date) VALUES (?,?,?,?,?,?,1,'AD','TRY',?)",
                  (f"RFQ-{talep}", talep, ted, firma, urun, fiyat, tarih))
    c.commit()
    c.close()


@pytest.fixture
def veri(admin_client, db_path):
    _tohum(db_path)
    return admin_client


def _katalog(c):
    r = c.get("/api/raporlar/katalog")
    assert r.status_code == 200, r.text
    return r.json()["konular"]


def _idler(konular):
    return [r["id"] for k in konular for r in k["raporlar"]]


def _kul(admin, ad, ekranlar, firmalar=None):
    # Tur 50-C: oluşturucunun serbest tanım çalıştırması "Rapor kurabilir" ister — bu testler ekran kapısını sınar
    pid = _profil(admin, f"P {ad}", firmalar, ekranlar=list(ekranlar) + ["rapor.kur"])
    _kullanici(admin, ad, pid)
    return _istemci(ad)


# ═══ K — katalog ════════════════════════════════════════════════════════════════════════════════════════════════

def test_katalog_9_konu_24_rapor_tasarim_sirasi_ve_metni(veri):
    konular = _katalog(veri)
    assert [k["ad"] for k in konular] == KONU_ADLARI
    satirlar = [(r["konu"], r["soru"], r["aciklama"]) for k in konular for r in k["raporlar"]]
    assert satirlar == TASARIM
    assert len(satirlar) == 51 and len(set(_idler(konular))) == 51
    for k in konular:
        for r in k["raporlar"]:
            assert set(r) >= {"id", "konu", "soru", "aciklama", "gerekli_ekranlar", "gerekli_izinler",
                              "gerekli_sutunlar", "kilit", "motor_tanimi"}
            assert r["gerekli_ekranlar"] and all(e in YP.EKRAN_ANAHTARLARI for e in r["gerekli_ekranlar"])
            assert set(r["gerekli_izinler"]) <= {"ekip.kisi", "yonetici"}
    ekip = next(k for k in konular if k["anahtar"] == "ekip")
    assert all(r["gerekli_izinler"] == ["ekip.kisi"] for r in ekip["raporlar"])
    yon = next(k for k in konular if k["anahtar"] == "yonetici")
    assert all("yonetici" in r["gerekli_izinler"] and "yonetici" in r["gerekli_ekranlar"] for r in yon["raporlar"])


def test_eski_katalog_alanlari_korunur(veri):
    """Oluşturucunun (Kendin kur) beyaz listesi aynı uçta kalır — arayüz bozulmaz."""
    k = veri.get("/api/raporlar/katalog").json()
    assert {"tabanlar", "boyutlar", "olculer", "konular"} <= set(k)


# ═══ Y — yetki = yokluk ═════════════════════════════════════════════════════════════════════════════════════════

def test_kisi_raporlari_yalniz_ekip_kisi_ile(veri):
    izinsiz = _kul(veri, "u_kisisiz", VERI)
    konular = _katalog(izinsiz)
    assert "ekip" not in [k["anahtar"] for k in konular]
    assert not {"satinalmaci", "onayci", "talepci"} & set(_idler(konular))
    for rid in ("satinalmaci", "onayci", "talepci"):
        r = izinsiz.get(f"/api/raporlar/hazir/{rid}")
        assert r.status_code == 403, (rid, r.text)
        assert izinsiz.get(f"/api/raporlar/hazir/{rid}.xlsx").status_code == 403
    izinli = _kul(veri, "u_kisili", VERI + ["ekip.kisi"])
    assert {"satinalmaci", "onayci", "talepci"} <= set(_idler(_katalog(izinli)))
    assert izinli.get("/api/raporlar/hazir/satinalmaci").status_code == 200


def test_yonetici_raporlari_yalniz_yonetici_ekraniyla(veri):
    izleyici = _kul(veri, "u_izleyici", VERI)
    konular = _katalog(izleyici)
    assert "yonetici" not in [k["anahtar"] for k in konular]
    r = izleyici.get("/api/raporlar/hazir/kural-disi")
    assert r.status_code == 403 and r.json().get("ekran_kapali") is True
    mudur = _kul(veri, "u_mudur", VERI + ["yonetici"])
    assert {"kural-disi", "birlestirme"} <= set(_idler(_katalog(mudur)))
    assert mudur.get("/api/raporlar/hazir/birlestirme").status_code == 200


def test_kaynak_ekrani_kapali_rapor_ve_bos_konu_yok(veri):
    """Raporlar + Özet açık profil: Tedarikçiler/Teklifler/Risk/Ekip/Bulgular kaynaklı raporlar ve boşalan konular yok."""
    c = _kul(veri, "u_ozet", ["raporlar", "ozet", "export.excel"])
    konular = _katalog(c)
    ids = set(_idler(konular))
    assert "aylik-harcama" in ids
    assert not ids & {"tedarikci-harcama", "kacan-tasarruf", "tek-kaynak", "bulgular", "onay-bekleyen"}
    assert all(k["raporlar"] for k in konular)
    assert not {"teklif", "ekip", "onay"} & {k["anahtar"] for k in konular}
    r = c.get("/api/raporlar/hazir/tedarikci-harcama")
    assert r.status_code == 403 and r.json()["ekran_kapali"] is True
    assert "tedarikciler" in r.json()["gereken_ekranlar"]
    assert c.get("/api/raporlar/hazir/aylik-harcama").status_code == 200


def test_bilinmeyen_rapor_404(veri):
    assert veri.get("/api/raporlar/hazir/yok-boyle").status_code == 404
    assert veri.get("/api/raporlar/hazir/yok-boyle.xlsx").status_code == 404


def test_uclar_ekran_eslemesinde():
    assert YP.ESLEME["GET /api/raporlar/hazir/{hazir_id}"] == (("raporlar",),)
    assert YP.ESLEME["GET /api/raporlar/hazir/{hazir_id}.xlsx"] == (("raporlar",), ("export.excel",))


# ═══ S — evrensel sütunlar: kilit ═══════════════════════════════════════════════════════════════════════════════

def test_kilit_sutun_yuklenmemis_rapor_listede_kalir(admin_client, db_path):
    _tohum(db_path, termin=False)          # söz verilen teslim tarihi (termin) hiç yok
    konular = _katalog(admin_client)
    r = next(x for k in konular for x in k["raporlar"] if x["id"] == "geciken-acik")
    assert r["kilit"] and "Söz verilen teslim tarihi" in r["kilit"]
    assert next(x for k in konular for x in k["raporlar"] if x["id"] == "tedarikci-harcama")["kilit"] is None
    b = admin_client.get("/api/raporlar/hazir/geciken-acik").json()
    assert b["kilit"] == r["kilit"]
    assert all(s["deger"] is None and s["neden"] == r["kilit"] for s in b["sayilar"])


# ═══ E — eşitlik: rapor sayısı = ekran ucu ══════════════════════════════════════════════════════════════════════

def _ekran_degeri(c, rapor, sayi, kapsam):
    tanim = next(s for s in H.RAPOR[rapor["id"]].sayilar if s.anahtar == sayi["anahtar"])
    kay = H.KAYNAKLAR[tanim.kaynak]
    params = {k: v for k, v in kapsam.items() if v is not None}
    if kay.kur is not None:             # Tur 40: parametreyi bağlamdan kuran uç (rapor motoru tanımı yıl/firma'yı içinde taşır)
        f = [kapsam["f"]] if kapsam.get("f") else []
        params = kay.parametreler(H.Baglam(kapsam.get("year"), kapsam.get("company_id"), f, None, {}, frozenset()))
        if params is None:              # dönem seçilmedi: kaynak çağrılmaz, sayı null + nedeni
            assert sayi["neden"] == kay.yok_neden
            return None
        r = c.get(kay.uc, params=params)
        assert r.status_code == 200, (kay.uc, r.text)
        assert sayi["kaynak"]["parametreler"] == params
        v = H.al(r.json(), tanim.yol)
        return v if isinstance(v, (int, float, str)) and not isinstance(v, bool) else None
    if kay.yil_kaydir:
        if kapsam.get("year") is None:
            return None
        params["year"] = kapsam["year"] + kay.yil_kaydir
    params.update({k: v for k, v in kay.ek.items()})
    r = c.get(kay.uc, params=params)
    assert r.status_code == 200, (kay.uc, r.text)
    assert sayi["kaynak"]["uc"] == kay.uc
    if kay.veri_yok and kay.veri_yok(r.json()) and not tanim.her_zaman:   # ekran boş durum gösteriyor → null
        assert sayi["neden"] == kay.veri_yok(r.json())
        return None
    v = H.al(r.json(), tanim.yol)
    return v if isinstance(v, (int, float, str)) and not isinstance(v, bool) else None


@pytest.mark.parametrize("kapsam", [{}, {"year": 2025}, {"year": 2025, "company_id": A},
                                    {"year": 2025, "f": "evrak_tipi:PO001"}])
def test_her_hazir_raporun_her_sayisi_ekran_ucuna_esit(veri, kapsam):
    c = _kul(veri, "u_tam", VERI + ["ekip.kisi", "yonetici"])
    dolu = 0
    for rid in _idler(_katalog(c)):
        r = c.get(f"/api/raporlar/hazir/{rid}", params=kapsam)
        assert r.status_code == 200, (rid, r.text)
        b = r.json()
        assert set(b) >= {"soru", "cevap", "sayilar", "tablo", "grafik", "dayanak"}
        assert 1 <= len(b["sayilar"]) <= 6, rid
        assert set(b["dayanak"]) >= {"kayit", "kur_yok", "veri_yok", "kapsam_notu", "uygulanmayan_suzgecler"}
        if b["kilit"]:                      # gereken sütun hiç yok: ekran 0/boş derken rapor null + "şu sütunu yükle"
            assert all(s["deger"] is None and s["neden"] == b["kilit"] for s in b["sayilar"]), rid
            continue
        for s in b["sayilar"]:
            assert set(s) >= {"anahtar", "ad", "deger", "birim", "kural", "n"}
            beklenen = _ekran_degeri(c, b, s, {"year": kapsam.get("year"), "company_id": kapsam.get("company_id"),
                                                "f": kapsam.get("f")})
            assert s["deger"] == beklenen, (rid, s["anahtar"], s["deger"], beklenen)
            if s["deger"] is None:          # veri yok: null + neden, 0 değil
                assert s["neden"], (rid, s["anahtar"])
                assert any(v["anahtar"] == s["anahtar"] for v in b["dayanak"]["veri_yok"])
            else:
                dolu += 1
    assert dolu >= 40, dolu          # tohum boş değil: eşitlik körlemesine geçmesin


def test_veri_yok_null_ve_neden_sifir_degil(veri):
    b = veri.get("/api/raporlar/hazir/aylik-harcama", params={"year": 2031}).json()
    s = {x["anahtar"]: x for x in b["sayilar"]}
    assert s["harcama"]["deger"] is None and s["harcama"]["neden"] == "veri yok"
    b = veri.get("/api/raporlar/hazir/aylik-harcama").json()
    s = {x["anahtar"]: x for x in b["sayilar"]}
    assert s["gecen_yil"]["deger"] is None and "yıl" in s["gecen_yil"]["neden"]


def test_kapsam_notu_ve_kur_yok_dayanagi(veri):
    b = veri.get("/api/raporlar/hazir/tedarikci-harcama", params={"year": 2025, "company_id": A}).json()
    assert "2025" in b["dayanak"]["kapsam_notu"] and "A01" in b["dayanak"]["kapsam_notu"]
    assert b["dayanak"]["kur_yok"] == 1                  # USD kuru boş kalem
    assert b["tablo"]["satirlar"] and b["grafik"]["tur"] == "cubuk"
    assert "kur" in (next(x for x in b["sayilar"] if x["anahtar"] == "harcama")["kural"] or "").lower()


def test_motor_tanimi_kendin_kur_ile_calisir(veri):
    """'Bu raporu düzenle' köprüsü: motor tanımı rapor motorunda geçerli ve çalışır."""
    from app.services import rapor_motoru as R
    var = 0
    for r in H.RAPORLAR:
        if r.motor is None:
            continue
        var += 1
        R.dogrula(dict(r.motor))
        x = veri.get("/api/raporlar/calistir", params={"tanim": json.dumps(r.motor)})
        assert x.status_code == 200, (r.id, x.text)
    assert var >= 5


# ═══ X — Excel ══════════════════════════════════════════════════════════════════════════════════════════════════

def test_excel_kapak_yok_formul_ve_sayfalar(veri):
    r = veri.get("/api/raporlar/hazir/tedarikci-harcama.xlsx", params={"year": 2025})
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Rapor", "Dayanak", "Açıklamalar", "Kur yok", "Veri yok"]   # T63-E
    ws = wb["Rapor"]
    # Kapak yok: soru · kapsam · dayanak · hazırlayan Dayanak sayfasında; 1. satır tablo başlığı
    d = EY.dayanak(wb)
    assert d["Rapor"] == "Hangi tedarikçiye ne kadar sipariş verdik?"
    assert "Yıl 2025" in str(d["Kapsam"])
    assert "kayıt" in str(d["Dayanak"]).lower()
    assert "admin" in str(d["Hazırlayan"])
    assert ws.freeze_panes == "A2"
    basliklar = [x.value for x in ws[1]]
    assert "Tutar TL" in basliklar
    ilkler = [ws.cell(i, 1).value for i in range(1, ws.max_row + 1)]
    son = ilkler.index("Toplam") + 1
    assert ilkler[-1] == "Genel toplam (tüm kayıtlar, ekran)"          # ekranın kendi genel toplamı ayrı satırda
    j = basliklar.index("Tutar TL") + 1
    assert ws.cell(son, j).value.startswith("=SUBTOTAL(109,")
    assert isinstance(ws.cell(2, j).value, (int, float))           # ham TRY, metin değil
    ds = EY.kitap(r.content, degerli=True)["Rapor"]                # hesaplanmış değer = veri satırları toplamı (0 değil)
    assert ds.cell(son, j).value == pytest.approx(sum(s[j - 1] for s in EY.veri_satirlari(ds)
                                                      if isinstance(s[j - 1], (int, float))))
    kur = [x for x in wb["Kur yok"].iter_rows(values_only=True)]
    assert any(x and x[0] for x in kur)


def test_excel_yetki_ve_disa_aktarma_izni(veri):
    c = _kul(veri, "u_exceliz", ["raporlar", "ozet"])
    assert c.get("/api/raporlar/hazir/aylik-harcama").status_code == 200
    r = c.get("/api/raporlar/hazir/aylik-harcama.xlsx")
    assert r.status_code == 403 and r.json()["ekran_kapali"] is True


# ═══ F — firma kapsamı ══════════════════════════════════════════════════════════════════════════════════════════

def test_firma_kapsami_disindan_sayi_sizmaz(veri):
    c = _kul(veri, "u_firmaA", VERI + ["ekip.kisi", "export.excel", "yonetici"], firmalar=[A])
    ids = _idler(_katalog(c))
    assert len(ids) == 51
    for rid in ids:
        r = c.get(f"/api/raporlar/hazir/{rid}")
        assert r.status_code == 200, (rid, r.text)
        assert GIZLI not in r.text and "777777" not in r.text, rid
        x = c.get(f"/api/raporlar/hazir/{rid}.xlsx")
        assert x.status_code == 200 and GIZLI.encode() not in x.content
        assert c.get(f"/api/raporlar/hazir/{rid}", params={"company_id": B}).status_code == 403


# ═══ EK — rapor düzeltmesinin kapsam dışı notları ═══════════════════════════════════════════════════════════════

def test_ek1_boyut_ekran_kapisi_tedarikci_boyutu(veri):
    c = _kul(veri, "u_tedsiz", ["raporlar", "ozet", "export.excel"])
    kat = c.get("/api/raporlar/katalog").json()
    assert "tedarikci" not in {b["dim"] for b in kat["boyutlar"]}
    t = {"taban": "firma", "olculer": ["harcama"], "gruplar": ["tedarikci"]}
    r = c.get("/api/raporlar/calistir", params={"tanim": json.dumps(t)})
    assert r.status_code == 403 and r.json().get("ekran_kapali") is True
    assert "tedarikciler" in r.json()["gereken_ekranlar"]
    p = {"taban": "firma", "olculer": ["harcama"], "pivot": {"satir": "ay", "sutun": "tedarikci"}}
    assert c.get("/api/raporlar/calistir", params={"tanim": json.dumps(p)}).status_code == 403
    assert c.get("/api/raporlar/calistir", params={"tanim": json.dumps(
        {"taban": "firma", "olculer": ["harcama"], "gruplar": ["ay"]})}).status_code == 200
    acik = _kul(veri, "u_tedli", ["raporlar", "ozet", "tedarikciler"])
    assert acik.get("/api/raporlar/calistir", params={"tanim": json.dumps(t)}).status_code == 200


def test_ek2_kesfet_kisi_boyutu_ekip_kisi_ister(veri):
    izinsiz = _kul(veri, "u_kesfet", ["analizler"])
    r = izinsiz.get("/api/analytics/breakdown", params={"dim": "alan:satinalmaci", "measure": "harcama"})
    assert r.status_code == 403
    assert izinsiz.get("/api/analytics/breakdown", params={"dim": "firma"}).status_code == 200
    izinli = _kul(veri, "u_kesfet2", ["analizler", "ekip", "ekip.kisi", "kisi.satinalmaci_adi"])   # 53-P5: ad açık
    assert izinli.get("/api/analytics/breakdown",
                      params={"dim": "alan:satinalmaci", "measure": "harcama"}).status_code == 200


@pytest.mark.parametrize("olcu", ["harcama", "siparis_sayisi", "kalem_sayisi", "tedarikci_sayisi", "otif",
                                  "teslim_suresi"])
def test_ek3_butun_olculerin_n_i_iptal_saymaz(veri, olcu):
    """A firmasında 7 kalem var, biri iptal: hiçbir ölçünün n'i 6'yı aşamaz (tedarikçi sayısının n'i 6'dır)."""
    from app.routers.analytics import _BD_MEASURES
    assert olcu in _BD_MEASURES and set(_BD_MEASURES) == {"harcama", "siparis_sayisi", "kalem_sayisi",
                                                          "tedarikci_sayisi", "otif", "teslim_suresi"}
    k = veri.get("/api/analytics/breakdown", params={"dim": "firma", "measure": olcu}).json()
    n = {r["label"]: r["n"] for r in k["rows"]}
    assert n["Firma A"] <= 6, n
    if olcu in ("kalem_sayisi", "tedarikci_sayisi", "siparis_sayisi"):
        assert n["Firma A"] == 6
    t = {"taban": "firma", "olculer": [olcu]}
    b = veri.get("/api/raporlar/calistir", params={"tanim": json.dumps(t)}).json()
    satir = {s["hucreler"]["firma"]: s["n"][olcu] for s in b["satirlar"]}
    assert satir["Firma A"] <= 6


def test_ek4_paylasilan_raporda_sahip_kullanici_adi_donmez(veri):
    r = veri.post("/api/raporlar", json={"name": "Ortak", "tanim": {"taban": "firma", "olculer": ["harcama"]},
                                         "shared": True})
    assert r.status_code == 200, r.text
    c = _kul(veri, "u_alici", VERI)
    liste = c.get("/api/raporlar").json()
    p = next(x for x in (liste if isinstance(liste, list) else liste.get("raporlar", [])) if x["name"] == "Ortak")
    assert p["mine"] is False and p["owner"] in (None, "")
    assert "admin" not in json.dumps(p, ensure_ascii=False)
    kendi = next(x for x in veri.get("/api/raporlar").json() if x["name"] == "Ortak")
    assert kendi["mine"] is True


def test_ekip_bos_durumu_sifir_degil_null(admin_client, db_path):
    """Satınalmacı sütunu yüklü ama seçili yılda boş: Ekip ekranı boş durum gösterir → rapor 0 kişi DEMEZ (null +
    ekranın nedeni); alanın doluluk oranı (%0) gerçek sayıdır, kalır."""
    _tohum(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET buyer = NULL WHERE approval_date LIKE '2025%'")
    c.commit()
    c.close()
    b = admin_client.get("/api/raporlar/hazir/satinalmaci", params={"year": 2025}).json()
    assert b["kilit"] is None                               # 2024'te satınalmacı var: sütun yüklü
    s = {x["anahtar"]: x for x in b["sayilar"]}
    assert s["kisi"]["deger"] is None and s["kisi"]["neden"] and s["kisi"]["neden"] != "veri yok"
    assert s["siparis"]["deger"] is None
    assert s["kapsam"]["deger"] == 0


# ═══ R2B — rötuş: satır → çekmece · Türkçe metin · grafik biçimi · kendin kur kapsamı ═══════════════════════════

KAYIT_TURLERI = {"tedarikci", "urun", "siparis", "kalem", "firma", "tesis", "kisi", "talep", "teklif_grubu", "bulgu"}


def _hepsi(c, **params):
    out = {}
    for r in H.RAPORLAR:
        x = c.get(f"/api/raporlar/hazir/{r.id}", params=params)
        assert x.status_code == 200, (r.id, x.text)
        out[r.id] = x.json()
    return out


def test_r2b_her_raporda_satir_kimligi_ya_da_bilincli_satir_acilmaz(veri):
    """24 raporun her biri: ya tablo satırı varlık kimliği taşır (kaynak ucun satırındaki kimlik) ya da 'satır açılmaz'
    gerekçesi yazılıdır — ikisi birden değil."""
    sonuc = _hepsi(veri)
    kimlikli = 0
    for r in H.RAPORLAR:
        b = sonuc[r.id]
        kayitli = r.tablo is not None and r.tablo.kayit is not None
        assert kayitli != bool(r.satir_acilmaz), r.id
        if not kayitli:
            assert all(s.get("kayit") is None for s in (b["tablo"] or {}).get("satirlar", [])), r.id
            continue
        kimlikli += 1
        assert b["tablo"]["kayit_sutun"] in {c["anahtar"] for c in b["tablo"]["sutunlar"]}, r.id
        for s in b["tablo"]["satirlar"]:
            k = s["kayit"]
            if k is None:
                continue
            assert k["tur"] in KAYIT_TURLERI and k["id"] not in (None, ""), (r.id, k)
    assert kimlikli >= 12


def test_r2b_satir_kimligi_ekran_ucunun_kimligidir(veri):
    b = veri.get("/api/raporlar/hazir/tedarikci-harcama").json()
    # Tur 51-A: rapor tablosu kaynağın TÜM satırlarıdır (eski 50 sınırı kalktı) — ekran ucu tümüyle istenir
    ekran = veri.get("/api/suppliers/", params={"sort_by": "total_spend", "sort_dir": "desc", "page": 1,
                                               "page_size": H.TABLO_TUMU}).json()
    assert [s["kayit"] for s in b["tablo"]["satirlar"]] == [{"tur": "tedarikci", "id": x["id"]} for x in ekran["data"]]
    g = veri.get("/api/raporlar/hazir/geciken-acik").json()
    assert g["tablo"]["satirlar"] and all(s["kayit"]["tur"] == "kalem" for s in g["tablo"]["satirlar"])
    k = veri.get("/api/raporlar/hazir/satinalmaci").json()
    assert k["tablo"]["satirlar"] and all(s["kayit"]["tur"] == "kisi" and s["kayit"]["rol"] == "satinalmaci"
                                          and isinstance(s["kayit"]["id"], str) for s in k["tablo"]["satirlar"])


def test_r2b_kisi_kimligi_yalniz_ekip_kisi_izniyle():
    t = H.RAPOR["satinalmaci"].tablo
    satir = {"kisi_id": "abc", "ad": "Alici"}
    assert H.satir_kaydi(t, satir, frozenset({H.KISI}))["id"] == "abc"
    assert H.satir_kaydi(t, satir, frozenset()) is None


# sunucu kodları ekrana İngilizce düşmesin (kırmızı çizgi 5): segment / Kraljic bölge anahtarları + snake_case kod
INGILIZCE_KOD = {"strategic", "important", "transactional", "routine", "leverage", "bottleneck"}
SNAKE = __import__("re").compile(r"\b[a-z]+_[a-z_]+\b")


def _metinler(b):
    out = [b["cevap"]] + [s["deger"] for s in b["sayilar"] if isinstance(s["deger"], str)]
    t = b["tablo"] or {}
    metin_sutun = [c["anahtar"] for c in t.get("sutunlar", []) if c["tur"] == "text"]
    out += [s.get(k) for s in t.get("satirlar", []) for k in metin_sutun]
    out += [x["etiket"] for x in ((b["grafik"] or {}).get("seri") or [])]
    return [x for x in out if isinstance(x, str)]


def test_r2b_tablo_ve_sayi_metninde_ingilizce_kod_kalmaz(veri):
    for yil in (None, 2025):
        for rid, b in _hepsi(veri, **({"year": yil} if yil else {})).items():
            for m in _metinler(b):
                kelime = set(m.lower().split())
                assert not (kelime & INGILIZCE_KOD), (rid, m)
                assert not SNAKE.search(m), (rid, m)
    seg = veri.get("/api/raporlar/hazir/tedarikci-harcama").json()["tablo"]["satirlar"]
    assert {s["segment"] for s in seg} <= {"Stratejik", "Önemli", "İşlemsel", "Rutin", None}
    assert any(s["segment"] == "Stratejik" for s in seg)


def test_r2b_grafik_deger_turu_tablo_sutunuyla_ayni(veri):
    for rid, b in _hepsi(veri).items():
        r = H.RAPOR[rid]
        if not b["grafik"]:
            continue
        tur = {c["anahtar"]: c["tur"] for c in b["tablo"]["sutunlar"]}
        assert b["grafik"]["deger_turu"] == tur[r.grafik.deger], rid


def test_r2b_kendin_kur_ya_da_gerekce(veri):
    """'Bu raporu düzenle' — motor tanımı olmayan her rapor için gerekçe yazılı (motorun taban/ölçü/boyutuyla aynı sayıyı
    veren tanım yok)."""
    for r in H.RAPORLAR:
        assert (r.motor is not None) != bool(r.motor_yok), r.id


# ═══ RF — rapor 1/3 denetiminin ekran hesap bulguları (ekran düzelince rapor da düzelir) ══════════════════════════

def test_rf1_ekip_ozeti_bos_durumda_kisi_ve_adet_null_sifir_degil(admin_client, db_path):
    """Satınalmacı alanı seçili yılda boş: EKRAN ucu da 0 kişi / 0 sipariş demez — null + neden + açan sütun."""
    _tohum(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET buyer = NULL WHERE approval_date LIKE '2025%'")
    c.commit()
    c.close()
    o = admin_client.get("/api/ekip/ozet", params={"rol": "satinalmaci", "year": 2025}).json()
    assert o["veri_var"] is False
    assert o["ekip"]["kisi_sayisi"] is None and o["ekip"]["hacim_adet"] is None
    assert o["bos_durum"]["gerekli_alan"] == "Satınalmacı" and o["bos_durum"]["neden"]
    assert o["kapsam"]["dolu"] == 0                       # doluluk sayımı gerçek 0'dır, kalır
    dolu = admin_client.get("/api/ekip/ozet", params={"rol": "satinalmaci", "year": 2024}).json()
    assert dolu["veri_var"] is True and dolu["ekip"]["kisi_sayisi"] == 1 and dolu["ekip"]["hacim_adet"] == 1


def test_rf1_onay_zinciri_onay_bilgisi_yokken_veri_yok_ve_rapor_null(admin_client, db_path):
    """Onay bilgisi alanı boş: onay zinciri ucu 'bekleyen 0 / uzun bekleyen 0' yerine veri yok + açan sütun döner;
    hazır rapor sayıları null + aynı neden."""
    _tohum(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET approval_info = NULL WHERE approval_date LIKE '2025%'")
    c.commit()
    c.close()
    z = admin_client.get("/api/ekip/onay-zinciri", params={"year": 2025}).json()
    assert z["veri_var"] is False
    assert z["bos_durum"]["gerekli_alan"] == "Onay Bilgileri" and z["bos_durum"]["neden"]
    b = admin_client.get("/api/raporlar/hazir/onay-bekleyen", params={"year": 2025}).json()
    s = {x["anahtar"]: x for x in b["sayilar"]}
    for k in ("bekleyen", "uzun", "uzun_tutar", "zincirli"):
        assert s[k]["deger"] is None and s[k]["neden"] == z["bos_durum"]["neden"], k
    z24 = admin_client.get("/api/ekip/onay-zinciri", params={"year": 2024}).json()
    assert z24["veri_var"] is True and z24["bos_durum"] is None and z24["zincirli_siparis"] == 1


def _teklif_kur_tohumu(db_path):
    """A'ya iki dövizli teklif grubu: USD (teklif kuru 31 dolu) ve EUR (teklif kuru boş)."""
    _tohum(db_path)
    c = sqlite3.connect(db_path)
    for sid, pb, kur, talep, urun, mik, fiyat in [(6, "USD", 30.0, "T-6", 1, 2, 12.0), (7, "EUR", 35.0, "T-7", 2, 1, 8.0)]:
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, "
                  "order_type, currency, exchange_rate, source, internal_req_no) VALUES (?,?,?,?,?,?,'PO001',?,?,'SA',?)",
                  (sid, f"S-{sid}", A, 1 if sid == 6 else 2, "2025-04-01", "2025-04-01", pb, kur, talep))
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
                  "currency, exchange_rate) VALUES (?,?,?,'AD',?,?,?,?)", (sid, urun, mik, fiyat, mik * fiyat, pb, kur))
    for talep, ted, urun, fiyat, pb, kur in [("T-6", 1, 1, 12.0, "USD", 31.0), ("T-6", 2, 1, 10.0, "USD", 31.0),
                                             ("T-7", 2, 2, 8.0, "EUR", None), ("T-7", 3, 2, 5.0, "EUR", None)]:
        c.execute("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, "
                  "unit, currency, exchange_rate, quote_date) VALUES (?,?,?,?,?,?,1,'AD',?,?,'2025-03-20')",
                  (f"RFQ-{talep}", talep, ted, A, urun, fiyat, pb, kur))
    c.commit()
    c.close()


def test_rf2_fazla_odenen_tl_karsiligi_teklif_kuruyla_kur_yok_toplam_disi(admin_client, db_path):
    _teklif_kur_tohumu(db_path)
    s = admin_client.get("/api/quotes/summary").json()
    assert s["overpaid_by_currency"] == {"TL": 50.0, "USD": 4.0, "EUR": 3.0}      # kırılım KALIR
    t = s["overpaid_try"]
    assert t["tutar"] == 50.0 + 4.0 * 31.0                    # TL + USD × kazanan teklifin kuru
    # Tur 91-B: T-3 (TRY teklifler 600/650, EUR sipariş S-3 kuru 30) artık TL karşılığıyla kıyaslanır: 20 / 21,67 EUR,
    # kazanan (Ted Iki, 20) en ucuz → fazla ödenen HESAPLANDI, 0 (gerçek sıfır; eskiden başka para birimi → hesap yok)
    assert t["grup"] == 3 and t["kur_yok_grup"] == 1 and t["kur_yok"] == {"EUR": 3.0}
    assert "teklif" in t["kural"] and "kur" in t["kural"]
    b = admin_client.get("/api/raporlar/hazir/kacan-tasarruf").json()
    v = {x["anahtar"]: x for x in b["sayilar"]}
    assert v["fazla_try"]["deger"] == t["tutar"]


def test_rf2_fazla_odenen_tl_karsiligi_kur_yokken_null(admin_client, db_path):
    """Yalnız kuru boş döviz grubu fazla ödemeli: TL karşılığı 0 değil null (kur yok sayılır)."""
    _teklif_kur_tohumu(db_path)
    c = sqlite3.connect(db_path)
    c.execute("DELETE FROM quotes WHERE internal_req_no IN ('T-1', 'T-6')")
    c.commit()
    t = admin_client.get("/api/quotes/summary").json()["overpaid_try"]
    # Tur 91-B: T-3 (TRY teklif, EUR sipariş) TL karşılığıyla hesaplanan TEK grup, kazanan en ucuz → 0 ÖLÇÜLDÜ (grup 1:
    # sayının dayanağı var; "veri yok" değil). Kur yok durumunu yalın sınamak için o grup da çıkarılır.
    assert t["tutar"] == 0.0 and t["grup"] == 1 and t["kur_yok_grup"] == 1
    c.execute("DELETE FROM quotes WHERE internal_req_no = 'T-3'")
    c.commit()
    c.close()
    t = admin_client.get("/api/quotes/summary").json()["overpaid_try"]
    assert t["tutar"] is None and t["grup"] == 0 and t["kur_yok_grup"] == 1


def test_rf3_gerceklesen_tasarruf_medyan_teklife_gore_ve_ekranlar_esit(admin_client, db_path):
    """Tasarım (m26 kategori paneli/göstergeler): 'Sağlanan: medyan teklif − seçilen teklif'. Üç aday teklif 95/100/200:
    medyan 100 (ortalama 131,67 değil). S-1: (100−100)×10 = 0 · S-2 (aynı talep T-1): (100−110)×4 = −40.
    Denetim siparis-kimlik B2 (2026-10-04): pencere eşleşmesi "olası teklif" — tasarrufa girmez; S-2 burada talep
    bağıyla bağlanır (eskiden pencereyle sayılıyordu), sayılar aynı."""
    _tohum(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET internal_req_no='T-1', internal_req_key='T-1' WHERE id=2")
    c.execute("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, "
              "currency, quote_date) VALUES ('RFQ-T-1', 'T-1', 3, ?, 1, 200.0, 1, 'AD', 'TRY', '2025-01-07')", (A,))
    c.commit()
    c.close()
    gt = admin_client.get("/api/quotes/summary", params={"tasarruf": True}).json()["gerceklesen_tasarruf"]
    assert gt["try"]["tutar"] == -40.0 and gt["try"]["kalem"] == 2
    assert "medyan" in gt["kural"] and "ortalama" not in gt["kural"]
    oz = admin_client.get("/api/analiz/ozet-ek").json()["tasarruf"]
    assert oz["try"] == gt["try"]
    b = admin_client.get("/api/raporlar/hazir/tasarruf").json()
    v = {x["anahtar"]: x for x in b["sayilar"]}
    assert v["saglanan_tl"]["deger"] == -40.0
    assert "medyan" in b["cevap"] and "üstünde" in b["cevap"]          # eksi değer "sağladık" diye okunmaz


# ═══ T40 — Tur 40 (R1): yeni hazır raporlar — doğru sayı · yetki · veri yok · tarih aralığı ═══════════════════════════
# Tohum (firma A): 2025 → S-1 (Ted Bir, TRY: U1 10×100, U2 5×40 + iptal U2 1×999), S-2 (Ted Bir, TRY: U1 4×110),
# S-3 (Ted Iki, EUR kur 30: U2 3×20 = 1.800 TL), S-4 (Ted Uc, USD kur YOK: U1 2×50); 2024 → S-5 (Ted Iki, TRY: U1 6×90).

def _sayi(b, anahtar):
    return next(x for x in b["sayilar"] if x["anahtar"] == anahtar)


def _rapor(c, rid, **params):
    r = c.get(f"/api/raporlar/hazir/{rid}", params=params)
    assert r.status_code == 200, (rid, r.text)
    return r.json()


def test_t40_urun_aralik_miktar_iptal_disi_ve_aralik_yil_yerine(veri):
    b = _rapor(veri, "urun-aralik", company_id=A, year=2024, bas="2025-01-01", bit="2025-01-31")
    assert b["aralik"] is True and b["kapsam"]["bas"] == "2025-01-01" and "yılı yerine" in b["dayanak"]["kapsam_notu"]
    satir = {s["kod"]: s for s in b["tablo"]["satirlar"]}
    assert set(satir) == {"U-1", "U-2"}
    assert (satir["U-1"]["miktar"], satir["U-1"]["birim"], satir["U-1"]["harcama"]) == (14, "AD", 1440)
    assert satir["U-2"]["miktar"] == 5                      # iptal kalem (1×999) miktara girmez
    assert satir["U-2"]["para_birimi"] == "TL"
    assert _sayi(b, "urun")["deger"] == 2 and _sayi(b, "siparis")["deger"] == 2
    assert all(s["kayit"] == {"tur": "urun", "id": s["kayit"]["id"]} for s in b["tablo"]["satirlar"])
    ekran = veri.get("/api/products/", params={"company_id": A, "bas": "2025-01-01", "bit": "2025-01-31",
                                               "sort_by": "total_spend", "sort_dir": "desc"}).json()
    assert {x["code"]: x["quantity"] for x in ekran["data"]} == {"U-1": 14, "U-2": 5}


def test_t40_urun_aralik_birim_karisik_toplanmaz_neden_yazar(veri, db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET unit = 'KG' WHERE order_id = 2")
    c.commit()
    c.close()
    b = _rapor(veri, "urun-aralik", company_id=A, bas="2025-01-01", bit="2025-01-31")
    u1 = next(s for s in b["tablo"]["satirlar"] if s["kod"] == "U-1")
    assert u1["miktar"] is None and u1["miktar_notu"] == "birden çok ölçü birimi — toplanmaz"


def test_t40_aralik_gecersiz_400_ve_uygulanmayan_raporda_soylenir(veri):
    assert veri.get("/api/raporlar/hazir/urun-aralik", params={"bas": "2025-01-01"}).status_code == 400
    assert veri.get("/api/raporlar/hazir/urun-aralik", params={"bas": "2025-02-01", "bit": "2025-01-01"}).status_code == 400
    b = _rapor(veri, "fiyat-artis", bas="2025-01-01", bit="2025-01-31")
    assert b["aralik"] is False and H.ARALIK_UYGULANMAZ in b["dayanak"]["uygulanmayan_suzgecler"]
    k = {r["id"]: r for kk in _katalog(veri) for r in kk["raporlar"]}
    assert k["urun-aralik"]["aralik"] is True and k["fiyat-artis"]["aralik"] is False


def test_t40_doviz_tl_karsiligi_kur_yok_ayri(veri):
    b = _rapor(veri, "doviz", company_id=A, year=2025)
    assert _sayi(b, "toplam")["deger"] == 3440               # 1000 + 200 + 440 + 1800 (EUR × 30); USD kur yok hariç
    assert _sayi(b, "doviz_tl")["deger"] == 1800 and _sayi(b, "para_birimi")["deger"] == 2
    assert _sayi(b, "pay")["deger"] == round(1800 / 3440 * 100, 2)
    assert _sayi(b, "kur_yok")["deger"] == 1 and b["dayanak"]["kur_yok"] == 1
    usd = next(s for s in b["tablo"]["satirlar"] if s["para_birimi"] == "USD")
    assert usd["tl"] is None and usd["kur_yok"] == 1 and usd["tutar"] == 100      # tahmini kur yok: TL boş
    bos = _rapor(veri, "doviz", company_id=A, year=2031)
    assert _sayi(bos, "doviz_tl")["deger"] is None and _sayi(bos, "doviz_tl")["neden"]


def test_t40_kategori_degisim_iki_yil_ve_donemsiz_veri_yok(veri):
    b = _rapor(veri, "kategori-degisim", company_id=A, year=2025)
    assert (_sayi(b, "onceki")["deger"], _sayi(b, "simdi")["deger"], _sayi(b, "fark")["deger"]) == (540, 3440, 2900)
    assert _sayi(b, "artan")["deger"] == 1 and _sayi(b, "azalan")["deger"] == 0
    s = {x["kategori"]: x for x in b["tablo"]["satirlar"]}
    assert (s["Kat Kok"]["onceki"], s["Kat Kok"]["simdi"], s["Kat Kok"]["fark"]) == (540, 1440, 900)
    assert s["Kat Alt"]["onceki"] is None and s["Kat Alt"]["fark"] is None           # tek dönemde: fark yok, 0 değil
    hic = _rapor(veri, "kategori-degisim", company_id=A)
    assert all(x["deger"] is None and x["neden"] == H.DONEM_SECIN for x in hic["sayilar"])
    ar = _rapor(veri, "kategori-degisim", company_id=A, bas="2025-01-01", bit="2025-01-31")   # önceki eşit aralık boş
    assert _sayi(ar, "fark")["deger"] is None and "veri yok" in _sayi(ar, "fark")["neden"]


def test_t40_yeni_tedarikci_ilk_kez_ve_onceki_veri_yoksa_ayrim_yok(veri):
    b = _rapor(veri, "yeni-tedarikci", company_id=A, year=2025)
    assert {s["tedarikci"] for s in b["tablo"]["satirlar"]} == {"Ted Bir", "Ted Uc"}   # Ted Iki 2024'te vardı
    assert _sayi(b, "yeni")["deger"] == 2 and _sayi(b, "harcama")["deger"] == 1640   # Ted Bir 1000+200+440; Ted Uc kur yok
    assert _sayi(b, "donem_tedarikci")["deger"] == 3
    assert all(s["kayit"]["tur"] == "tedarikci" for s in b["tablo"]["satirlar"])
    ilk = _rapor(veri, "yeni-tedarikci", company_id=A, year=2024)        # 2024 öncesi veri yok
    assert _sayi(ilk, "yeni")["deger"] is None and _sayi(ilk, "yeni")["neden"] == H.ONCESI_YOK


def test_t40_firma_harcama_yalniz_yetkili_firma(veri):
    b = _rapor(veri, "firma-harcama", year=2025)
    assert _sayi(b, "firma")["deger"] == 2 and GIZLI in json.dumps(b)          # yönetici: iki firma
    c = _kul(veri, "u_t40_firmaA", VERI + ["export.excel"], firmalar=[A])
    a = _rapor(c, "firma-harcama", year=2025)
    assert _sayi(a, "firma")["deger"] == 1 and _sayi(a, "en_cok")["deger"] == "Firma A"
    assert _sayi(a, "harcama")["deger"] == 3440 and GIZLI not in json.dumps(a) and "777777" not in json.dumps(a)
    assert c.get("/api/raporlar/hazir/firma-harcama", params={"company_id": B}).status_code == 403
    x = c.get("/api/raporlar/hazir/firma-harcama.xlsx", params={"year": 2025})
    assert x.status_code == 200 and GIZLI.encode() not in x.content


def test_t40_fiyat_artis_ve_farkli_fiyat(veri):
    b = _rapor(veri, "fiyat-artis", company_id=A)
    assert _sayi(b, "pahali")["deger"] == 2 and _sayi(b, "etki")["deger"] == 140   # 90→100 (×10), 100→110 (×4)
    f = _rapor(veri, "farkli-fiyat", company_id=A)
    assert _sayi(f, "coklu")["deger"] == 1 and _sayi(f, "fark")["deger"] == 180     # Ted Iki 90 en ucuz: 10×10 + 20×4
    assert [s["urun"] for s in f["tablo"]["satirlar"]] == ["Urun Bir"]
    y = _rapor(veri, "farkli-fiyat", company_id=A, year=2025)                       # 2025'te aynı para biriminde tek ted.
    assert _sayi(y, "fark")["deger"] is None and _sayi(y, "fark")["neden"] == H.KONSOLIDASYON_NEDENI["kalem_yok"]


def test_t40_en_cok_urun_ve_uzun_suredir(veri):
    b = _rapor(veri, "en-cok-urun", company_id=A, year=2025)
    assert [s["kod"] for s in b["tablo"]["satirlar"]] == ["U-2", "U-1"]          # 2000 TL, 1440 TL
    assert _sayi(b, "liste_harcama")["deger"] == 3440
    u = _rapor(veri, "uzun-suredir", company_id=A)
    assert _sayi(u, "urun_ad")["deger"] == "Urun Iki" and _sayi(u, "urun_tarih")["deger"].startswith("2025-02-03")
    assert _sayi(u, "ted_ad")["deger"] == "Ted Bir" and _sayi(u, "ted_tarih")["deger"].startswith("2025-01-12")
    bos = _rapor(veri, "uzun-suredir", company_id=A, year=2031)
    assert _sayi(bos, "urun_ad")["deger"] is None and any(v["anahtar"] == "tablo" for v in bos["dayanak"]["veri_yok"])


def test_t40_yeni_raporlar_kaynak_ekrani_kapaliysa_yok(veri):
    c = _kul(veri, "u_t40_ozet", ["raporlar", "ozet", "export.excel"])
    ids = set(_idler(_katalog(c)))
    assert {"doviz", "firma-harcama"} <= ids
    assert not ids & {"urun-aralik", "fiyat-artis", "en-cok-urun", "farkli-fiyat", "uzun-suredir", "kategori-degisim",
                      "yeni-tedarikci"}
    r = c.get("/api/raporlar/hazir/urun-aralik")
    assert r.status_code == 403 and r.json()["ekran_kapali"] is True


# ═══ F40 — Tur 40 taze göz düzeltmesi: iptal hesaba girmez · ilk kez kalemden · önceki eşit aralık · son gün dahil ══════
def _ek(db_path, sql):
    c = sqlite3.connect(db_path)
    c.executescript(sql)
    c.commit()
    c.close()


def _po(id_, firma, ted, tarih, pb="TRY", kur=1.0):
    return (f"INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, "
            f"currency, exchange_rate, source) VALUES ({id_}, 'S-{id_}', {firma}, {ted}, '{tarih}', '{tarih}', 'PO001', "
            f"'{pb}', {kur if kur is not None else 'NULL'}, 'SA');")


def _oi(sip, urun, q, f, durum=None):
    d = f"'{durum}'" if durum else "NULL"
    return (f"INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status) "
            f"VALUES ({sip}, {urun}, {q}, 'AD', {f}, {q * f}, {d});")


_TED_EK = ("INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (4, 'Ted Dort', '1004', 'T4'), "
           "(5, 'Ted Bes', '1005', 'T5'), (6, 'Ted Alti', '1006', 'T6'), (7, 'Ted Yedi', '1007', 'T7');")


def test_f40_yeni_tedarikci_iptal_ve_kalemsiz_siparis_calisilan_saymaz(veri, db_path):
    """H1: iptal-yalnız ya da kalemsiz sipariş tedarikçiyi ne 'dönemde çalışılan' ne 'önceden çalışılan' yapar."""
    _ek(db_path, _TED_EK
        + _po(60, A, 4, "2025-04-01") + _oi(60, 1, 1, 10.0, "iptal")            # Ted Dort: dönemde yalnız iptal
        + _po(61, A, 6, "2025-04-03")                                         # Ted Alti: dönemde kalemsiz sipariş
        + _po(62, A, 7, "2024-03-01") + _oi(62, 1, 1, 10.0, "iptal")            # Ted Yedi: önce yalnız iptal …
        + _po(63, A, 7, "2025-04-04") + _oi(63, 1, 1, 30.0)                     # … dönemde gerçek → İLK KEZ
        + _po(64, A, 5, "2024-03-02") + "" + _po(65, A, 5, "2025-04-05") + _oi(65, 1, 1, 20.0))  # Ted Bes: önce kalemsiz
    b = _rapor(veri, "yeni-tedarikci", company_id=A, year=2025)
    adlar = {s["tedarikci"] for s in b["tablo"]["satirlar"]}
    assert adlar == {"Ted Bir", "Ted Uc", "Ted Yedi", "Ted Bes"}
    assert _sayi(b, "yeni")["deger"] == 4 and _sayi(b, "harcama")["deger"] == 1640 + 30 + 20
    assert _sayi(b, "donem_tedarikci")["deger"] == 5                   # Bir, Iki, Uc, Yedi, Bes — Dort/Alti değil


def test_f40_yeni_tedarikci_ilk_kez_kalemden_kur_yok_onceki_kayittir(veri, db_path):
    """H4 m3: 'ilk kez' kalem varlığından — önceki dönemde yalnız KUR YOK kalemi (harcama boş) olan tedarikçi yeni
    DEĞİLDİR. Kontrol harcamaya (c1 is None) geri çevrilirse kırmızı."""
    _ek(db_path, _TED_EK + _po(66, A, 5, "2024-03-01", "USD", None) + _oi(66, 1, 1, 10.0)
        + _po(67, A, 5, "2025-04-02") + _oi(67, 1, 1, 10.0))
    b = _rapor(veri, "yeni-tedarikci", company_id=A, year=2025)
    assert "Ted Bes" not in {s["tedarikci"] for s in b["tablo"]["satirlar"]}
    assert _sayi(b, "yeni")["deger"] == 2 and _sayi(b, "donem_tedarikci")["deger"] == 4


def test_f40_kategori_degisim_onceki_esit_aralik_gun_gun(veri, db_path):
    """H4 m5: 01.02–28.02 (28 gün) → önceki eşit aralık 04.01–31.01. Sınır günlerine kalem: 03.01 dışarıda, 04.01 ve
    31.01 içeride, 01.02 yalnız seçili dönemde. Aralık bir gün kayarsa (ya da bir gün uzarsa) toplam değişir."""
    _ek(db_path, _po(70, A, 1, "2025-01-03") + _oi(70, 1, 1, 7.0) + _po(71, A, 1, "2025-01-04") + _oi(71, 1, 1, 11.0)
        + _po(72, A, 1, "2025-01-31") + _oi(72, 1, 1, 13.0) + _po(73, A, 1, "2025-02-01") + _oi(73, 1, 1, 17.0))
    b = _rapor(veri, "kategori-degisim", company_id=A, bas="2025-02-01", bit="2025-02-28")
    assert (_sayi(b, "onceki")["deger"], _sayi(b, "simdi")["deger"]) == (1640 + 11 + 13, 1800 + 17)


def test_f40_aralik_son_gunu_dahil_fiyat_onceki_alim(veri):
    """H5a: aralığın SON GÜNÜ dahildir — S-2 (12.01, U-1 110) önceki alımı S-1 (10.01, 100): 10.01–12.01 aralığında
    pahalı kalem 1; 10.01–11.01'de 0. donem_siniri bitişe +1 gün eklemezse son gün düşer → kırmızı."""
    f = veri.get("/api/analiz/fiyat", params={"company_id": A, "bas": "2025-01-10", "bit": "2025-01-12"}).json()
    assert f["onceki_alim"]["kalem"] == 1 and f["onceki_alim"]["etki_try"] == pytest.approx(40.0)
    g = veri.get("/api/analiz/fiyat", params={"company_id": A, "bas": "2025-01-10", "bit": "2025-01-11"}).json()
    assert g["onceki_alim"]["kalem"] == 0


def test_f40_uzun_suredir_ve_urunler_son_alim_iptalden_gelmez(veri, db_path):
    """H2: son alım tarihi ve son birim fiyat iptal kalemden gelmez (Ürünler ekranı + uzun-suredir)."""
    _ek(db_path, _po(74, A, 1, "2025-06-01") + _oi(74, 2, 1, 40.0, "iptal") + _oi(74, 1, 1, 555.0, "iptal"))
    u = _rapor(veri, "uzun-suredir", company_id=A)
    assert _sayi(u, "urun_ad")["deger"] == "Urun Iki" and _sayi(u, "urun_tarih")["deger"].startswith("2025-02-03")
    ekran = {x["code"]: x for x in veri.get("/api/products/", params={"company_id": A}).json()["data"]}
    assert ekran["U-1"]["last_order_date"].startswith("2025-03-05") and ekran["U-1"]["last_unit_price"] == 50
    assert ekran["U-2"]["last_order_date"].startswith("2025-02-03") and ekran["U-2"]["last_unit_price"] == 20


def test_f40_doviz_kendi_para_birimi_tutari_iptali_saymaz(veri, db_path):
    """H3: döviz raporu para birimi tutarı (SUM amt) iptal kalemi saymaz — TL karşılığı gibi."""
    _ek(db_path, _po(75, A, 2, "2025-05-01", "EUR", 30.0) + _oi(75, 2, 1, 100.0, "iptal"))
    b = _rapor(veri, "doviz", company_id=A, year=2025)
    eur = next(s for s in b["tablo"]["satirlar"] if s["para_birimi"] == "EUR")
    assert (eur["tutar"], eur["tl"], eur["kalem"]) == (60, 1800, 1)


def test_f40_firma_harcama_siparis_sayisi_iptal_disi(veri, db_path):
    """Şüphe (analytics category-spend): firma × kategori sipariş sayısı iptal siparişi saymaz."""
    once = veri.get("/api/analytics/category-spend", params={"company_id": A, "year": 2025}).json()
    _ek(db_path, _po(76, A, 1, "2025-05-02") + _oi(76, 1, 1, 10.0, "iptal") + _oi(1, 1, 1, 10.0, "iptal"))
    sonra = veri.get("/api/analytics/category-spend", params={"company_id": A, "year": 2025}).json()
    assert sonra == once
