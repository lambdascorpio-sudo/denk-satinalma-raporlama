"""İçe aktarma performans düzeltmesi (Tur 4 M5) — DAVRANIŞ EŞDEĞERLİĞİ kanıtı (KADEME: AĞIR, yüzey: importer).
Tüm veri UYDURMA.

1. Altın özet: küçük "tuzak" seti (tekrarlayan ad/kod, boş/NULL kod, VKN ile bulma, hatalı satır, boş satır,
   internal_req_no UNIQUE hatası, replace, teklif/talep/cari, Excel dosyası, SQL'e bağlanamayan metin) optimizasyon
   ÖNCESİ kodla üretilen DB içeriği + yanıtlarla birebir aynı olmalı. ALTIN değerleri optimizasyon öncesi kodla
   (HEAD cced6b5) üretildi; davranış BİLEREK değiştirilirse `tests/perf_yapistir.py` ile yeniden üretilir.
   BİLİNÇLİ değişiklik (Tur 6 importer-fix): birleştirmede mevcut siparişin kalemleri dosyadakiyle DEĞİŞTİRİLİR
   (eskiden ikileniyordu). Yanıt özeti eski altınla BİREBİR kalır — yalnız yeni üç kalem-özeti anahtarı ayıklanır
   ve ayrı altınla (ALTIN_KALEM) doğrulanır; DB'de yalnız `order_items` ve `_tutar` değişti (başka tablo aynı).
2. Fark testi: önbellekli firma/tedarikçi/ürün araması, eski SQL yolu (onbellek=None) ile rastgele 3.000 işlemde
   aynı id'yi, aynı hatayı ve aynı tablo içeriğini üretir.
3. Pano önbelleği paylaşılmaz: iki okuma birbirinin satırını/uyarısını değiştiremez.
"""
import importlib.util
import json
import os
import random
import shutil
import sqlite3

import pytest

_spec = importlib.util.spec_from_file_location(
    "perf_yapistir", os.path.join(os.path.dirname(__file__), "perf_yapistir.py"))
perf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(perf)

# Optimizasyon ÖNCESİ kodla (HEAD cced6b5) üretildi — bkz. modül belgesi.
# BİLİNÇLİ değişiklik (Tur 11, KAPI 2026-09-28): SD türü ortak Siparişler şablonunun alanlarını tanır. Tuzak senaryosunun
# SD adımı (6) product_code/stock_entry_date/internal_req_no'yu artık sütuna yazar (eskiden serbest alana) → 6–9 yanıtları
# değişti. Sonraki teklif/talep/cari satırlarının bağları (tedarikçi/firma/ürün/sipariş) BİREBİR aynı (KAPI satır kıyası);
# yalnız serbest alan anahtarları "_2" ekini kaybetti. Eski: 83e98d0f…, b0b8fda4…, acd11b01…, b3b00a2b….
# BİLİNÇLİ değişiklik (Tur 11 T11D, şema onaylı 2026-09-28) — HEAD 94eaf56 ile SATIR SATIR kıyaslandı: mevcut her
# sütunun her değeri AYNI (13 sipariş, 17 kalem, 7 teklif, 6 talep, 5 cari, 12 ürün, 7 tedarikçi, 5 firma; denetim kaydı
# yedek adı dışında aynı). Fark yalnız EKLEME: (a) 15 gerçek uygulama yanıtına `kaynak_dosya`; (b) 4 talep/cari yanıtında
# eşlenmeyen dolu sütunlar artık free_fields'ta, free_fields_dropped boş; (c) import_runs'a esleme/kaynak_dosya/
# onceki_run_id, sipariş/teklif/talep/cari'ye import_run_id, talep/cari extra dolu; field_registry 8 → 23 (15 talep/cari
# serbest alanı). Eski yanıt özetleri: 8f54bb52…, 85d4d9ab…, … 4af8aaec… (git geçmişi).
# T16B: 7. yanıt (eski `orders_sd` istemcisi) artık ayrı SD kaydı açmaz, aynı siparişleri günceller
# (eski: eklenen 8 · güncellenen 0 → yeni: eklenen 0 · güncellenen 8, atlanan 3, hata yok) — özet bilinçli değişti.
# T17C (K6, KAPI emri Tur 17): teklif eşlemesinde ürün kodu YOK → teklif satırları kodsuz; artık aynı firma + dahili no'lu
# siparişin aynı adlı kodlu ürününe bağlanır (7.–9. yanıt: 4'er satır, `teklif_kod_tamamlanan` ayrı ayıklanır) → 3 kodsuz
# ürün açılmaz (ürün 12 → 9; sonraki yanıtların kategori özeti `products` sayısı değişti). ÖLÇÜM: bağlama kapatılıp
# (teklif_kodu → kod) order_items'ın yeni currency/exchange_rate sütunları ayıklanınca yanıt ve DB özetlerinin HEPSİ eski
# altınla BİREBİR (K5/K7 tuzak setinde başka hiçbir şeyi değiştirmedi). Eski 7.–16.: f788662d…, 302a0c20…, 3430afe2…,
# 56b6f4df…, c2b50d5c…, c8ab8468…, 30e9d9b8…, e142d5a0…, 53109dec….
# Tur 17A: sipariş yanıtlarında inserted/updated TEKİL SİPARİŞ (eskiden satır; aynı çalıştırmada açılan siparişin 2.
# satırı 'güncellendi' sayılıyordu). HEAD 217673b ile inserted/updated ayıklanınca 16 yanıt özeti BİREBİR (ölçüldü);
# değişen yalnız sipariş yanıtlarının updated'ı: [2,2,8,8,7,2,8,…,8(15.)] → [0,0,6,5,5,0,6,…,6]. inserted değişmedi.
# Önceki (T16B): 507da32a…, afb8581a…, e7cda4a6…, 5fe1dd98…, fc28b465…, b8480bf9…, 8b57cb9a…, …, e142d5a0…
# 17I: 11.–12. (talep) yalnız updated değişti (bkz. ALTIN_T17I notu). Önceki: bbf104140087ab9c, 71d341586895d016.
# Tur 17 birleşim (KAPI): 17A + 17C birlikte → yeniden üretildi.
# Kanıt: 1.–7. ve 15. = 17A'nın değeri, 8.–14. ve 16. = 17C'nin değeri; yalnız ikisinin de değiştirdiği 15. yeni.
# Tur 48-T: kalite raporuna yeni (boş) kategori `kdv_orani_yok` — perf_yapistir._ozet'te yalnız bu anahtar geçici
# ayıklanınca ÖNCEKİ 16 özet (f74621c4… · … · e82b2c06…) AYNEN çıktı (5 passed; RAPOR-48T); yeni değerler yalnız boş kategoriyi içerir.
ALTIN_YANIT = ['a5bf26e6e7a8273e', '0161905f705b49df', '60c586681f1a923a', '8edc217a10b6b092', '6508e143bca4bab8',
               '75643dd0d7e4fc3c', 'd356534880e674f7', 'c8e4ac853f91dcac', '6588017fdf199d62', '206e4c76a8abbd20',
               'c7c46c21240ae633', '0961919fb274ec2e', '522d02b2e44df276', '7dda397c4e474c30', 'e68318bbda81d01d',
               'a03309a4aedb40b4']
ALTIN_DB = {
    # KPI H1 (2026-10-04): tuzak setinin 3 haneli VKN'leri artık kimlik değil (tedarikçiye yazılmaz, eşleşmez) → yalnız
    # suppliers / purchase_orders / quotes / ledger_balances (tedarikçi bağı, satır sayıları AYNI) ve import_runs (kalite
    # JSON'una 2 yeni kategori) değişti; eski VKN anlamıyla yeni kod eski özetleri BİREBİR verdi (bkz. _kpi_ayikla notu).
    # Önceki: import_runs c2b89806… · ledger_balances 73ef48f7… · purchase_orders f2e28944… · quotes 6687ec01… ·
    # suppliers b89814ef…
    # T12A (teklif grubu yenileme): audit_log / import_runs / quotes ve yanıt 7-8 değişti — eski/yeni kod SATIR SATIR
    # kıyası (iç kayıt): yalnız teklif birleştirme adımlarının sayaçları (6 eklenen+1 güncellenen
    # → 7 eklenen: eski kod D5'in iki teklifini tek satıra indiriyordu = hatanın kendisi; 2. adım 2 güncellenen → 0) ve
    # teklif id'leri (grup silinip yeniden yazıldığı için AUTOINCREMENT ilerledi); son teklif satırlarının içeriği AYNI.
    # Önceki: audit_log 4c933b989c4669fa · import_runs 31c5710b66534e28 · quotes c7c99ec3a25dc149 · yanıt a8452c76…/48f7eb0e…
    # T16B: 7. yükleme (eski `orders_sd` istemcisi) tek sipariş türüne yazar — denetim/yükleme kaydında veri türü
    # 'orders' (sayaçlar eklenen 0 · güncellenen 8) ve ayrı SD siparişi açılmaz (purchase_orders 13 → 7, order_items
    # 17 → 9; `_tutar` aşağıda). Önceki: audit_log 068ce34a… · import_runs f39c5aa1… · purchase_orders 13 / 196ce9f3…
    # Tur 17A: sipariş sayacı tekil sipariş — HEAD 217673b ile SATIR SATIR: yalnız import_runs.guncellenen ve
    # audit_log.detail.updated değişti (yedek adı zaman damgası hariç). Önceki: audit_log 73c74931… · import_runs 1c616c14…
    # 17I: talep sayacı tekil talep — yalnız import_runs.guncellenen (11.–12.: 2 → 0, 8 → 6) ve audit_log.detail.updated
    # değişti (HEAD a1cc643 ile tam döküm kıyası). Önceki: audit_log dba7c37e… · import_runs 5ab40420…
    "audit_log": {"satir": 17, "ozet": "52d8d0bf1be1c168"},
    "code_dictionary": {"satir": 0, "ozet": "e3b0c44298fc1c14"},  # Tur 5 F şeması: içe aktarma dokunmaz (boş)
    "companies": {"satir": 5, "ozet": "904eedaec79694f3"},
    # Tur 11: field_registry 11 → 8 (SD adımı 3 serbest alan kaydı açmıyor); quotes/order_items: extra anahtarı / SD sütunları
    # T11D: 8 → 23 (talep/cari serbest alanları). Önceki: {"satir": 8, "ozet": "af9993e07dce05b6"}
    "field_registry": {"satir": 23, "ozet": "3747d8058f754a12"},
    "finding_history": {"satir": 0, "ozet": "e3b0c44298fc1c14"},  # Tur 5 Dalga 3 şeması: içe aktarma dokunmaz (boş)
    "finding_state": {"satir": 0, "ozet": "e3b0c44298fc1c14"},    # Tur 5 Dalga 3 şeması: içe aktarma dokunmaz (boş)
    # Tur 13 (T13C şema + T13F): import_runs.kalite JSON'una 3 yeni BOŞ kalite kategorisi (unknown_status,
    # numara_cakismasi, yazim_farkiyla_eslesen); order_items'a 5, quotes'a 2 yeni sütun (tuzak setinde hepsi NULL);
    # yeni requisition_items tablosu (talep başına kalem). T13F ölçümü: yeni sütunlar/kategoriler ÇIKARILINCA üç tablonun
    # özeti eski altınla BİREBİR (import_runs 90431abbdb8f49f6 · order_items 77bae84a1629df1d · quotes df98575b41d026f5).
    # Tur 48-T: kalite JSON'una boş `kdv_orani_yok` kategorisi — db_ozeti'nde yalnız bu anahtar geçici ayıklanınca ÖNCEKİ
    # db764e4605b8473c AYNEN çıktı (RAPOR-48T)
    "import_runs": {"satir": 16, "ozet": "334daa26c0985860"},   # 17I — önceki 5ab40420… (17A) — önceki 1c616c14… (T16B), f39c5aa1… (T11D)
    "import_templates": {"satir": 0, "ozet": "e3b0c44298fc1c14"},
    # T11E B4 (KAPI 2026-09-28): eşlenmemiş/boş sayısal cari alanı 0 değil NULL. ff64fca ile SATIR SATIR kıyas: 5 satırın
    # yalnız eşlenmemiş/boş hücreleri 0.0 → NULL (credit, debt_tl, credit_tl, balance_tl; T3'te debt de); başka sütun,
    # başka tablo ve yanıt özetleri AYNI. Önceki: 695d1f3164c21943 (T11D), 1199050e…
    # T13K (kalıcı numara anahtarı): 5 tabloya anahtar sütunları (order/req/cari/rfq/internal_req/invoice_key +
    # anahtar_cakisma). T13K ölçümü: bu sütunlar (ve dizinleri) ÇIKARILINCA 5 tablonun özeti eski altınla BİREBİR (ledger
    # e1be215f… · order_items bf8c572a… · purchase_orders c368f32e… · quotes 681e70c6… · requisitions 1187a8f6…); yanıt
    # özetleri ve diğer tablolar değişmedi. Yeni değerler T13K koduyla üretildi.
    "ledger_balances": {"satir": 5, "ozet": "e37045ef7e6be87c"},
    # Tur 6 importer-fix: eski altın {"satir": 25, "ozet": "6fc7ad49e6149dd3"} yeniden yüklemede ikilenmiş kalemleri
    # içeriyordu (hatanın kendisi). Yeni değer düzeltilmiş kodla üretildi; diğer tüm tablolar eski altınla aynı.
    # Veri girişi (2026-10-04, şema onaylı): order_items.invoice_unit_price ve quotes.yukleme_tipi/odeme_kosulu/teslim_gunu/
    # gecerlilik_tarihi BOŞ sütunları eklendi — perf_yapistir._ZAMAN_SUTUN'a bu sütunlar geçici eklenince ÖNCEKİ altın
    # (order_items 4e89842e77c96cf9 · quotes da7fc379b40da627) AYNEN çıktı (5 passed); yeni özet yalnız boş sütunları içerir.
    # Sipariş Yükleme Tipi (2026-10-04, şema onaylı): order_items.yukleme_tipi BOŞ sütunu eklendi — perf_yapistir._ZAMAN_SUTUN'a
    # order_items: {yukleme_tipi} geçici eklenince ÖNCEKİ altın 02b28c006cf98386 AYNEN çıktı (5 passed); yeni özet yalnız boş sütunu içerir.
    # Tur 48-L (şema onayna bağlı): order_items.invoice_currency + invoice_vat_included BOŞ sütunları eklendi —
    # perf_yapistir._ZAMAN_SUTUN'a order_items: {invoice_currency, invoice_vat_included} geçici eklenince ÖNCEKİ altın
    # e795f5ba989084c8 AYNEN çıktı (5 passed); yeni özet yalnız iki boş sütunu içerir.
    # Tur 48-T (aynı göç goc_fatura_pb_kdv, şema onaylı): order_items.invoice_vat_rate BOŞ sütunu — _ZAMAN_SUTUN'a geçici
    # eklenince ÖNCEKİ c7d41d3b3a96c2b0 AYNEN çıktı (5 passed); yeni özet yalnız boş sütunu içerir.
    "order_items": {"satir": 9, "ozet": "390dd447e9082c10"},        # T37D kalem dahili no sütunları — yeni iki sütun
    # ayıklanınca özet önceki f5c0c3f1a44f23fa (T17C) ile BİREBİR (kanıt: iç kayıt)
    "product_categories": {"satir": 5, "ozet": "6f27df94d9a056e4"},
    "products": {"satir": 9, "ozet": "d788c23111d107a4"},         # T17C K6 — önceki 12/21a3bdcc…
    # T24A: purchase_orders'a boş (NULL) order_date sütunu eklendi — sütun hariç tutulunca eski özet 248aa33773ba3ddd
    # AYNEN çıktı (ölçüm: order_date dolu 0); yeni özet yalnız boş sütunu içerir.
    # T31A: purchase_orders'a boş (NULL) buyer sütunu eklendi — sütun hariç tutulunca eski özet e23449f9b8f76b0d
    # AYNEN çıktı (KAPI ölçümü 2026-10-02: perf_yapistir._ZAMAN_SUTUN'a buyer geçici eklenip test yeşil).
    "purchase_orders": {"satir": 7, "ozet": "e802e8c3a03e93c4"},   # T16B — önceki 13/196ce9f3… (T13K c368f32e…)
    # T30A: quotes'a boş (NULL) exchange_rate sütunu eklendi — sütun hariç tutulunca eski özet a804f5fdf6be6595
    # AYNEN çıktı (ölçüm: exchange_rate dolu 0); yeni özet yalnız boş sütunu içerir.
    "quotes": {"satir": 7, "ozet": "109bbaf8f4b8d6e7"},            # veri girişi — önceki da7fc379… (T17C K6)
    "requisition_items": {"satir": 8, "ozet": "e2f78832cb8f3aab"},   # Tur 13 yeni tablo
    "requisitions": {"satir": 6, "ozet": "15d66a730bb5b72c"},      # T13K — önceki 1187a8f6… (T11D ba9b8c46…)
    "kayitli_liste_kalemleri": {"satir": 0, "ozet": "e3b0c44298fc1c14"},  # Tur 14B şeması: içe aktarma dokunmaz (boş)
    "kayitli_listeler": {"satir": 0, "ozet": "e3b0c44298fc1c14"},  # Tur 14B şeması: içe aktarma dokunmaz (boş)
    "kayitli_liste_anahtarlari": {"satir": 0, "ozet": "e3b0c44298fc1c14"},  # Tur 19B şeması: içe aktarma dokunmaz (boş)
    "degisiklik_kaydi": {"satir": 0, "ozet": "e3b0c44298fc1c14"},  # Tur 14E şeması: içe aktarma dokunmaz (boş)
    "ayri_tutulan_kumeler": {"satir": 0, "ozet": "e3b0c44298fc1c14"},  # Tur 14E şeması: içe aktarma dokunmaz (boş)
    "birlesme_takma_adlari": {"satir": 0, "ozet": "e3b0c44298fc1c14"},  # Tur 15B şeması: içe aktarma dokunmaz (boş)
    "saved_reports": {"satir": 0, "ozet": "e3b0c44298fc1c14"},   # Tur 5 D3b şeması: içe aktarma dokunmaz (boş)
    "saved_views": {"satir": 0, "ozet": "e3b0c44298fc1c14"},     # Tur 5 D şeması: içe aktarma dokunmaz (boş)
    "rapor_paylasim": {"satir": 0, "ozet": "e3b0c44298fc1c14"},   # Tur 38 Raporlar 3/3 şeması: içe aktarma dokunmaz
    "rapor_zamanlama": {"satir": 0, "ozet": "e3b0c44298fc1c14"},  # Tur 38 Raporlar 3/3 şeması: içe aktarma dokunmaz
    "gelen_raporlar": {"satir": 0, "ozet": "e3b0c44298fc1c14"},   # Tur 38 Raporlar 3/3 şeması: içe aktarma dokunmaz
    "hesap_haric_kurallari": {"satir": 0, "ozet": "e3b0c44298fc1c14"},  # Tur 63-F şeması: içe aktarma dokunmaz (boş)
    "settings": {"satir": 1, "ozet": "3d1b187f4f17cc94"},
    # Tur 82: cari hattı cari kodu tedarikçi kodu sayar (eş anlam) → 13. yanıt (ilk cari) boş kodu doldurur: Uyd Ted Yeni
    # T2, Uyd Ted VKN Farkli Ad T3 (önceden NULL; diğer 5 satır birebir, eski/yeni döküm karşılaştırıldı). Eşleme tablosu
    # yeni: aynı cari yüklemesinin (run 13) 5 (firma, kod) satırı — içerik testte ayrıca yazılı.
    "suppliers": {"satir": 7, "ozet": "87b4359cad121bb6"},
    "tedarikci_firma_kodlari": {"satir": 5, "ozet": "d8553973c8f06b98"},
    "user_companies": {"satir": 0, "ozet": "e3b0c44298fc1c14"},
    # Tur 32-A: yetki profilleri şeması — içe aktarma dokunmaz; yerleşik Yönetici + İzleyici (2 profil, 2×14 ekran
    # satırı) init_db'de kurulur. Profil oluşturma zamanı (created_at) ayıklanır (perf_yapistir._ZAMAN_SUTUN).
    "access_profiles": {"satir": 2, "ozet": "4625ea6e51b72589"},
    "access_profile_companies": {"satir": 0, "ozet": "e3b0c44298fc1c14"},
    "access_profile_rules": {"satir": 0, "ozet": "e3b0c44298fc1c14"},
    # Tur 36-E: 15. anahtar `yonetici` (Yönetici Göstergeleri) → 2×15 satır. KAPI kanıtı: init_db sonrası
    # screen_key='yonetici' satırları silinince özet eski 28 / e65a1c61ff242f66 AYNEN çıkar (başka fark yok).
    # Tur 47-L: 16. anahtar `acik_siparisler` → 2×16 satır. Kanıt: init_db sonrası screen_key='acik_siparisler'
    # satırları silinince özet eski 30 / 562f3551f56691f0 AYNEN çıkar (başka fark yok).
    # Tur 47-O: 17. anahtar `talepler` → 2×17 satır. Kanıt: init_db sonrası screen_key='talepler' satırları silinince
    # özet eski 32 / 90e936605adce6cd AYNEN çıkar (başka fark yok).
    # Tur 50-C: 18–20. anahtarlar `rapor.paylas`, `rapor.zamanla`, `rapor.kur` → 2×20 satır. Kanıt: init_db sonrası
    # screen_key LIKE 'rapor.%' satırları silinince özet eski 34 / 94b374eb4d1a851f AYNEN çıkar (tüm ALTIN_DB eşit).
    # Tur 53-P5/P6: 21–22. anahtarlar `kisi.satinalmaci_adi`, `tanimlar` → 2×22 satır. KAPI kanıtı: senaryo sonrası bu iki
    # anahtarın satırları silinince özet eski 40 / bc454d27a53c457f AYNEN çıkar (başka fark yok).
    "access_profile_screens": {"satir": 44, "ozet": "912198a93c7f1924"},
    "user_field_rules": {"satir": 0, "ozet": "e3b0c44298fc1c14"},  # Tur 5 F şeması: içe aktarma dokunmaz (boş)
    "watchlist": {"satir": 0, "ozet": "e3b0c44298fc1c14"},
    # T16B: aynı dosyanın eski `orders_sd` ile ikinci yüklemesi artık AYNI siparişleri günceller — ikinci (SD) kopya yok:
    # 13 sipariş / 17 kalem / 5818,5 → 7 / 9 / 3526,5. Önceki: 17 / 5818.5 / 27.5 / 13 (eski: 25 / 8110.5 / 2536.5)
    "_tutar": {"kalem": 9, "toplam_tutar": 3526.5, "toplam_miktar": 16.0, "siparis": 7},
}
# Yanıtlardaki kalem yenileme özeti [değiştirilen sipariş, silinen, eklenen] (sipariş dışı tür: None; son yanıt sarmalı).
KALEM_ANAHTAR = ("items_replaced_orders", "items_deleted", "items_inserted")
# T16B: 7. (eski `orders_sd`) yükleme artık 3. yüklemeyle aynı güncelleme yolunda: [0, 0, 8] → [6, 8, 8]
ALTIN_KALEM = [[0, 0, 8], [0, 0, 8], [6, 8, 8], [5, 7, 8], [5, 8, 7], [0, 0, 8], [6, 8, 8],
               [None] * 3, [None] * 3, [None] * 3, [None] * 3, [None] * 3, [None] * 3, [None] * 3,
               [6, 8, 9], [0, 0, 0]]


# T12A: teklif grubu yenileme özeti [değiştirilen grup, silinen, eklenen] (teklif + birleştirme dışı: None).
# T12F: + eşleşme kurulamadığı için eşlenmemiş alanı boş yazılan satır sayısı (sonradan eklenen anahtar, KALEM emsali).
# T13F: + eski kimlikle kurulmuş olup yenilenen teklif grubu (teklif_yeniden_baglanan; aynı emsal) — tuzak setinde 0.
# Tur 47 E: + aynı fiyat/para birimli eski teklifin yerine aynen yazılan satır (quotes_unchanged; "skip" sayacında, gerçek
# atlama değil — önizleme ayırır).
TEKLIF_ANAHTAR = ("quote_groups_replaced", "quotes_deleted", "quotes_inserted", "quotes_alan_korunamadi",
                  "teklif_yeniden_baglanan", "quotes_unchanged")
ALTIN_TEKLIF = [[None] * 6] * 7 + [[0, 0, 7, 0, 0, 0], [6, 7, 7, 0, 0, 7], [None] * 6] + [[None] * 6] * 6


def _kalem_ayikla(j, anahtar=KALEM_ANAHTAR):
    """(kalem anahtarları ayıklanmış yanıt, [kalem özeti]) — sarmal {"durum", "govde"} içine de bakar."""
    j = dict(j)
    if isinstance(j.get("govde"), dict):
        j["govde"], ek = _kalem_ayikla(j["govde"], anahtar)
        return j, ek
    return j, [j.pop(k) for k in anahtar]


# T12C: normal içe aktarmanın tedarikçi doldurma/çatışma sayaçları [doldurulan, çatışma] (sonradan eklenen anahtar —
# KALEM_ANAHTAR emsali: altın özet dışında ayrı karşılaştırılır). Tuzak setinde boş VKN/kod doldurulan ya da dolu
# değerle çatışan tedarikçi yok → hepsi 0 (DB özeti altınla birebir: kimlik eşleşmesi değişmedi).
TEDARIKCI_ANAHTAR = ("tedarikci_doldurulan", "tedarikci_catisma", "yazim_farki_cift")
# T13A: + yazım farkıyla çift kayıt sayacı (sonradan eklenen anahtar, aynı emsal). Tuzak setinde yükleme öncesi aynı
# kimlik anahtarına düşen birden çok kayıt yok → 0; yanıt/DB/kalem/teklif özetleri altınla BİREBİR (ölçüldü).
# Tur 82: 13. yanıt (ilk cari yüklemesi) cari kodu tedarikçi kodu olarak 2 boş kodu doldurur (Yeni T2, VKN Farkli Ad T3);
# Ayni'nin aynı firmadaki ikinci kodu (T1 + T6) cari hattında çatışma değil (TL/USD ayrı cari hesap), Yeni'nin 03'teki
# T5'i başka firma → çatışma değil; ikinci cari yüklemesi 0 (zaten dolu).
ALTIN_TEDARIKCI = [[0, 0, 0]] * 12 + [[2, 0, 0]] + [[0, 0, 0]] * 3
# Tur 82: yanıta eklenen aday cari kod sayacı + geçerli önekler (aynı emsal: ayrı ayıklanır). Tuzak setinde aday önekli
# (varsayılan "A") kod yok → 0; bu iki anahtar ayıklanınca 16 yanıtın özeti eski ALTIN_YANIT ile BİREBİR (ölçüldü).
T82_ANAHTAR = ("aday_cari_kod", "aday_cari_onekleri")
ALTIN_T82 = [[0, ["A"]]] * 16
ALTIN_ESLEME = [("01", "T1", "Uyd Ted Ayni"), ("01", "T6", "Uyd Ted Ayni"), ("02", "T2", "Uyd Ted Yeni"),
                ("02", "T3", "Uyd Ted VKN Farkli Ad"), ("03", "T5", "Uyd Ted Yeni")]


def _t82_ayikla(j):
    j = dict(j)
    if isinstance(j.get("govde"), dict):
        j["govde"], ek = _t82_ayikla(j["govde"])
        return j, ek
    return j, [j.pop(k, "-") for k in T82_ANAHTAR]
# Tur 13 (T13C numara çakışması + T13F yazım farkıyla eşleşme): sonradan eklenen yanıt anahtarları ve kalite kategorileri
# (aynı emsal: ayrı ayıklanır, özetin geri kalanı BİREBİR). Tuzak setinde hiçbiri tetiklenmez → 0 / boş.
T13_ANAHTAR = ("numara_cakismasi", "yazim_farkiyla_eslesen")
ALTIN_T13 = [[0, {}]] * 16
T13_KALITE = ("unknown_status", "numara_cakismasi", "yazim_farkiyla_eslesen")


def _t13_ayikla(j):
    """(T13 anahtarları + kalite kategorileri ayıklanmış yanıt, [numara_cakismasi, yazim_farkiyla_eslesen]).
    Ayıklanan kalite kategorileri BOŞ olmalı (dolu kategori ayıklanmaz → özet farkı olarak görünür)."""
    j = dict(j)
    if isinstance(j.get("govde"), dict):
        j["govde"], ek = _t13_ayikla(j["govde"])
        return j, ek
    if isinstance(j.get("quality"), dict):
        q = dict(j["quality"])
        for k in T13_KALITE:
            if q.get(k) == {"fields": {}, "examples": []}:
                q.pop(k)
        j["quality"] = q
    return j, [j.pop(k) for k in T13_ANAHTAR]


# Tur 14D (K8): gerçek uygulama yanıtına eklenen `ogrenilen` {olumlu, olumsuz} sayacı (sonradan eklenen anahtar, aynı
# emsal: ayrı ayıklanır, özetin geri kalanı BİREBİR). Tuzak setinde toplam satırı/profil yok → kontrol_toplami,
# profil_imzasi ve ogrenme_hatasi hiç görünmemeli.
T14D_YOK = ("kontrol_toplami", "ayiklanan_satir", "profil_imzasi", "ogrenme_hatasi")


def _t14d_ayikla(j):
    """(ogrenilen ayıklanmış yanıt, ogrenilen | None)."""
    j = dict(j)
    if isinstance(j.get("govde"), dict):
        j["govde"], ek = _t14d_ayikla(j["govde"])
        return j, ek
    assert not set(T14D_YOK) & set(j), set(T14D_YOK) & set(j)
    return j, j.pop("ogrenilen", None)


def _t14g_ayikla(j):
    """Tur 14G K9: yanıta `kapi` eklendi — (kapısız yanıt, kapi). Senaryoda profil (sablon_id) yok → karşılaştırma yok."""
    j = dict(j)
    if isinstance(j.get("govde"), dict):
        j["govde"], ek = _t14g_ayikla(j["govde"])
        return j, ek
    return j, j.pop("kapi", None)


def _tedarikci_ayikla(j):
    j = dict(j)
    if isinstance(j.get("govde"), dict):
        j["govde"], ek = _tedarikci_ayikla(j["govde"])
        return j, ek
    return j, [j.pop(k) for k in TEDARIKCI_ANAHTAR]


# KPI denetimi H1/H3 (2026-10-04): kalite raporuna `gecersiz_vkn` (yer tutucu / sağlamasız vergi no → kimlik sayılmaz)
# ve `tam_mukerrer` kategorileri, yanıta `tam_mukerrer` {satir, tutar} eklendi (aynı emsal: ayrı ayıklanır).
# Tuzak setinin VKN'leri ("111", "222", "333", "999", vekil) 3 hanelidir → artık kimlik DEĞİL. KANIT: yeni kod ESKİ VKN
# anlamıyla (boş olmayan her değer kimlik) ve yeni anahtarlar ayıklanarak koşturuldu → eski ALTIN_YANIT + ALTIN_DB
# BİREBİR tuttu (iç kayıt). Altın farkının tek nedeni bu kural.
KPI_KALITE = ("gecersiz_vkn", "tam_mukerrer")
_KB, _KN = {"satir": 0, "tutar": {}}, {"satir": 0, "tutar": None}     # tutar None: tutar sütunu eşlenmemiş (teklif/talep/cari)
ALTIN_KPI = [[4, 0, _KB]] * 7 + [[0, 0, _KN]] * 5 + [[4, 0, _KN]] * 2 + [[4, 0, _KB], [1, 0, _KB]]


def _kpi_ayikla(j):
    """(KPI H1/H3 anahtarları ayıklanmış yanıt, [gecersiz_vkn satırı, tam_mukerrer]) — gövde sarmalı dahil."""
    j = dict(j)
    if isinstance(j.get("govde"), dict):
        j["govde"], ek = _kpi_ayikla(j["govde"])
        return j, ek
    q = dict(j.get("quality") or {})
    ek = [sum((q.pop("gecersiz_vkn", None) or {}).get("fields", {}).values()),
          sum((q.pop("tam_mukerrer", None) or {}).get("fields", {}).values()), j.pop("tam_mukerrer", "-")]
    if "quality" in j:
        j["quality"] = q
    return j, ek


def _t15b_ayikla(j):
    """Tur 15B: yanıta `takma_adla_eslesen` {tedarikci, urun} eklendi (aynı emsal: ayrı ayıklanır). Tuzak setinde
    birleşme takma adı yok → hep 0."""
    j = dict(j)
    if isinstance(j.get("govde"), dict):
        j["govde"], ek = _t15b_ayikla(j["govde"])
        return j, ek
    return j, j.pop("takma_adla_eslesen", None)


def _t17c_ayikla(j):
    """T17C (K6): yanıta `teklif_kod_tamamlanan` / `teklif_kodsuz_belirsiz` eklendi (aynı emsal: ayrı ayıklanır)."""
    j = dict(j)
    if isinstance(j.get("govde"), dict):
        j["govde"], ek = _t17c_ayikla(j["govde"])
        return j, ek
    return j, (j.pop("teklif_kod_tamamlanan", None), j.pop("teklif_kodsuz_belirsiz", None))


# Tur 17A: yanıta eklenen anahtarlar (aynı emsal: ayrı ayıklanır) [sayac_birimi, replace_kapsami, items_alan_korunamadi].
# sayac_birimi yalnız sipariş yanıtında ("-" yok); replace_kapsami tüm türlerde (merge: None); 4. yanıtta 1 kalem eski
# kalemle eşleşmedi (ürün farklı). 17A ek: 10. yanıt (teklif replace) grup düzeyinde 7 teklif sildi, firmalar 01-03.
T17A_ANAHTAR = ("sayac_birimi", "replace_kapsami", "items_alan_korunamadi")
_S = "siparis"
ALTIN_T17A = ([[_S, None, 0]] * 3 + [[_S, None, 1], [_S, None, 0]]
              + [[_S, {"birim": "siparis", "firmalar": ["01", "02", "03", "04"], "kayit_silinen": 6, "kalem_silinen": 8}, 0],
                 [_S, None, 0]] + [["-", None, None]] * 2
              + [["-", {"birim": "teklif", "firmalar": ["01", "02", "03"], "kayit_silinen": 7, "kalem_silinen": None}, None]]
              + [["talep", None, None]] * 2 + [["-", None, None]] * 2 + [[_S, None, 0]] * 2)
# 17I: talep yanıtlarında sayaç TEKİL TALEP (sayac_birimi "talep") + talep kalem sayıları (req_items_*; ayrı ayıklanır).
# HEAD a1cc643 ile tuzak seti yanıt + DB tam dökümü kıyaslandı (tuz/oturum hariç): değişen YALNIZ 11.–12. yanıtın
# updated'ı (2 → 0, 8 → 6), yeni üç anahtar ve import_runs.guncellenen (+ denetim kaydının updated'ı).
T17I_ANAHTAR = ("req_items_inserted", "req_items_deleted")
ALTIN_T17I = [["-", "-"]] * 10 + [[8, 0], [8, 8]] + [["-", "-"]] * 4


def _t17i_ayikla(j):
    j = dict(j)
    if isinstance(j.get("govde"), dict):
        j["govde"], ek = _t17i_ayikla(j["govde"])
        return j, ek
    return j, [j.pop(k, "-") for k in T17I_ANAHTAR]


def _t17a_ayikla(j):
    j = dict(j)
    if isinstance(j.get("govde"), dict):
        j["govde"], ek = _t17a_ayikla(j["govde"])
        return j, ek
    return j, [j.pop(k, "-") for k in T17A_ANAHTAR]


# Tur 31E: yanıta eklenen dosyada-olmayan-kalem ölçümü (aynı emsal: ayrı ayıklanır; kural değişmedi, yalnız sayılır).
T31E_ANAHTAR = ("kalem_silinen_dosyada_yok", "kalem_azalan_siparis", "kalem_azalan_ornekler")
# 5. yanıt (dahili no eşlemesi, T1'in bir satırı UNIQUE hatası verdi): T1'in eski kalemi silindi, yerine yazılamadı → 1.
# 6. yanıt (replace, aynı metin): kalem sayısı aynı → 0. Sipariş dışı türler None (alan yok), eski yanıt yolu "-" değil.
# Tur 31F (kimlik tabanlı ölçüm, kural değişmedi — DB dökümü aynı): 6. yanıt 0 → 1. 4. yanıt (dahili no eşlemesi) T6
# satırını (D1, KOD-3) T1 siparişine yazmıştı → T1 = {KOD-1, KOD-3}; replace sipariş no ile yazınca T1 = {KOD-1, KOD-1},
# KOD-3 kalemi T1'den silinir (T6'ya yazılır). Sayı tabanlı tanım (2 → 2) bunu görmüyordu (DENETIM-31E ORTA-1 sınıfı).
_S0, _N3 = [0, 0, []], [None, None, None]
ALTIN_T31E = [_S0] * 4 + [[1, 1, ["T1"]]] * 2 + [_S0] + [_N3] * 7 + [_S0] * 2


def _t31e_ayikla(j):
    j = dict(j)
    if isinstance(j.get("govde"), dict):
        j["govde"], ek = _t31e_ayikla(j["govde"])
        return j, ek
    return j, [j.pop(k, "-") for k in T31E_ANAHTAR]


def test_tuzak_seti_optimizasyon_oncesiyle_birebir(admin_client, db_path):
    yanitlar, db = perf.tuzak_senaryosu(admin_client, db_path)
    t82 = [_t82_ayikla(j) for j in yanitlar]                            # Tur 82
    assert [ek for _, ek in t82] == ALTIN_T82, json.dumps([ek for _, ek in t82], ensure_ascii=False)
    yanitlar = [j for j, _ in t82]
    t31e = [_t31e_ayikla(j) for j in yanitlar]                          # Tur 31E
    assert [ek for _, ek in t31e] == ALTIN_T31E, json.dumps([ek for _, ek in t31e], ensure_ascii=False)
    yanitlar = [j for j, _ in t31e]
    kpi = [_kpi_ayikla(j) for j in yanitlar]                            # KPI H1/H3
    assert [ek for _, ek in kpi] == ALTIN_KPI, json.dumps([ek for _, ek in kpi], ensure_ascii=False)
    yanitlar = [j for j, _ in kpi]
    t17c = [_t17c_ayikla(j) for j in yanitlar]                          # T17C
    assert [ek for _, ek in t17c] == [(0, 0)] * 7 + [(4, 0)] * 3 + [(0, 0)] * 6
    yanitlar = [j for j, _ in t17c]
    t17i = [_t17i_ayikla(j) for j in yanitlar]                          # 17I
    assert [ek for _, ek in t17i] == ALTIN_T17I, json.dumps([ek for _, ek in t17i])
    yanitlar = [j for j, _ in t17i]
    t17a = [_t17a_ayikla(j) for j in yanitlar]                          # Tur 17A
    assert [ek for _, ek in t17a] == ALTIN_T17A, json.dumps([ek for _, ek in t17a])
    t15b = [_t15b_ayikla(j) for j, _ in t17a]                           # Tur 15B
    assert all(ek is None or ek == {"tedarikci": 0, "urun": 0} for _, ek in t15b), [ek for _, ek in t15b]
    t14g = [_t14g_ayikla(j) for j, _ in t15b]                           # Tur 14G K9
    assert all(k is None or (k["onceki_run_id"] is None and k["uyarilar"] == []) for _, k in t14g)
    t14d = [_t14d_ayikla(j) for j, _ in t14g]                           # Tur 14D K8
    assert all(ek is None or set(ek) == {"olumlu", "olumsuz"} for _, ek in t14d)
    t13 = [_t13_ayikla(j) for j, _ in t14d]                             # Tur 13 / T13F
    assert [ek for _, ek in t13] == ALTIN_T13
    ted = [_tedarikci_ayikla(j) for j, _ in t13]                        # T12C
    assert [ek for _, ek in ted] == ALTIN_TEDARIKCI
    teklif_ayik = [_kalem_ayikla(j, TEKLIF_ANAHTAR) for j, _ in ted]   # T12A
    ayik = [_kalem_ayikla(j) for j, _ in teklif_ayik]
    ozet = [perf._ozet(j) for j, _ in ayik]
    teklif = [ek for _, ek in teklif_ayik]
    assert teklif == ALTIN_TEKLIF, f"teklif özeti farklı: {teklif}"
    assert ozet == ALTIN_YANIT, f"yanıt özeti farklı: {ozet}"
    kalem = [ek for _, ek in ayik]
    assert kalem == ALTIN_KALEM, f"kalem özeti farklı: {kalem}"
    # Tur 14D K8: yeni tablo — gerçek uygulamaların onaylı eşlemeleri öğrenildi (satır sayısı; özet `ne_zaman` taşır)
    # T16B: eski `orders_sd` yüklemesinin başlıkları artık aynı türe (orders) öğrenilir → ayrı 13 satır yok (48 → 35)
    assert db.pop("ogrenilen_basliklar")["satir"] == 35
    # Tur 80-A: `grup_vkn` özetten çıktı (perf_yapistir._ZAMAN_SUTUN); içe aktarma bu tabloya yazmamalı
    k = sqlite3.connect(db_path)
    try:
        assert k.execute("SELECT COUNT(*) FROM grup_vkn").fetchone()[0] == 0
        # Tur 82: eşlemeyi yalnız cari yüklemesi yazdı (tuzak sipariş eşlemesinde kod sütunu yok, teklif kodu yazmaz)
        esleme = k.execute("SELECT c.code, t.kod_anahtari, s.name FROM tedarikci_firma_kodlari t JOIN companies c "
                           "ON c.id = t.company_id JOIN suppliers s ON s.id = t.supplier_id ORDER BY 1, 2").fetchall()
        assert esleme == ALTIN_ESLEME, esleme
    finally:
        k.close()
    assert db == ALTIN_DB, f"DB özeti farklı: {db}"


# ─── 2. Önbellekli arama = SQL araması (fark testi) ─────────────────────────

def _tohum_db(path, rnd):
    from app import database
    c = sqlite3.connect(path)
    c.executescript(database.SCHEMA)
    # harf/boşluk varyantlı kayıtlar (M5 denetimi: strip/upper farkı yakalanmalı)
    adlar = [f"Uyd Ad {i}" for i in range(25)] + [" Uyd Ad 1", "Uyd Ad 2 ", "uyd ad 3", "UYD AD 4"]
    kodlar = [f"K{i}" for i in range(15)] + ["k1", " K2", "K3 ", "k4 "]
    for i in range(60):                               # tekrarlayan ad ve kodlar, NULL ve '' kod
        c.execute("INSERT INTO products(name, code) VALUES(?,?)",
                  (rnd.choice(adlar), rnd.choice(kodlar + [None, None, ""])))
    vknler = set()
    for i in range(40):
        v = rnd.choice([None, None, f"{rnd.randrange(30):03d}"])
        if v in vknler:
            v = None
        vknler.add(v)
        c.execute("INSERT INTO suppliers(name, supplier_code, vkn) VALUES(?,?,?)", (rnd.choice(adlar), None, v))
    for k in ("01", "02", "AB"):
        c.execute("INSERT INTO companies(code, name) VALUES(?,?)", (k, k))
    c.commit()
    c.close()
    return adlar, kodlar


def _islemler(rnd, adlar, kodlar, n):
    ad = adlar + [f"Yeni Ad {i}" for i in range(10)] + ["", None, "Vek\ud800il"]
    kod = kodlar + [f"YK{i}" for i in range(8)] + ["", None, "K\ud800"] + [
        "k5", " K6", "K7 ", "yk1", " yk2 ", "K1"]
    ad = ad + ["  Uyd Ad 5  ", "uyd ad 6", "UYD AD 7", "Uyd Ad 8\t", "yeni ad 1", " Yeni Ad 2"]
    vkn = [None, "", "Z\ud800"] + [f"{i:03d}" for i in range(40)]
    firma = ["01", "02", "ab", "03", "", None, "x\ud800"]
    out = []
    for _ in range(n):
        t = rnd.randrange(3)
        if t == 0:
            out.append(("firma", rnd.choice(firma), rnd.choice([None, "Ad"])))
        elif t == 1:
            out.append(("tedarikci", rnd.choice(ad), rnd.choice([None, "KD"]), rnd.choice(vkn)))
        else:
            out.append(("urun", rnd.choice(ad), rnd.choice(kod)))
    return out


def _uygula(path, islemler, onbellekli):
    from app.services import importer as imp
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.isolation_level = None
    conn.execute("BEGIN")
    ob = imp.KimlikOnbellegi(conn) if onbellekli else None
    sonuc = []
    for op in islemler:
        try:
            if op[0] == "firma":
                r = imp._get_or_create_company(conn, op[1], op[2], ob)
            elif op[0] == "tedarikci":
                r = imp._get_or_create_supplier(conn, op[1], op[2], op[3], onbellek=ob)
            else:
                r = imp._get_or_create_product(conn, op[1], op[2], onbellek=ob)
            sonuc.append(r)
        except Exception as e:                         # hata da davranıştır: türü + metni aynı olmalı
            sonuc.append(f"{type(e).__name__}: {e}")
    conn.execute("COMMIT")
    tablolar = {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY id")]
                for t in ("companies", "suppliers", "products")}
    conn.close()
    return sonuc, tablolar


@pytest.mark.parametrize("tohum", [1, 2, 3])
def test_kimlik_onbellegi_sql_aramasiyla_ayni(tmp_path, tohum):
    rnd = random.Random(tohum)
    a = str(tmp_path / "sql.db")
    adlar, kodlar = _tohum_db(a, rnd)
    b = str(tmp_path / "onbellek.db")
    shutil.copy(a, b)
    islemler = _islemler(rnd, adlar, kodlar, 1000)
    sql_sonuc, sql_tablo = _uygula(a, islemler, onbellekli=False)
    ob_sonuc, ob_tablo = _uygula(b, islemler, onbellekli=True)
    farkli = [(i, islemler[i], x, y) for i, (x, y) in enumerate(zip(sql_sonuc, ob_sonuc)) if x != y]
    assert not farkli, f"ilk farklar: {farkli[:5]}"
    assert ob_tablo == sql_tablo
    assert any(isinstance(x, str) for x in sql_sonuc), "tuzak: bağlanamayan metin hatası denenmedi"


# ─── 3. Pano önbelleği paylaşılmaz ──────────────────────────────────────────

def test_pano_onbellegi_okumalar_arasi_paylasilmaz():
    from app.services.sources import PanoKaynak
    from app.services.sources.pano import hucre_turu
    metin = "Miktar\tTutar\tKod\r\n1.234\t12,5\tA1\r\n2.500\t1.000,00\tA2\r\n05.01.2026\t-3\t00123\r\n"
    k = PanoKaynak(metin)
    assert k._turler() == [[hucre_turu(c) for c in r] for r in k.hucreler()]
    b1, s1 = k.oku({"ilk_satir_baslik": True})
    s1 = list(s1)
    uy1 = k.oku({"ilk_satir_baslik": True}).uyarilar
    s1[0][0] = "BOZULDU"
    s1[0].append("fazla")
    uy1[0]["sayi"] = 999
    uy1[0]["ornekler"].append("x")
    b2, s2 = k.oku({"ilk_satir_baslik": True})
    s2 = list(s2)
    uy2 = k.oku({"ilk_satir_baslik": True}).uyarilar
    taze_b, taze_s = PanoKaynak(metin).oku({"ilk_satir_baslik": True})
    assert s2 == list(taze_s) and b2 == taze_b
    assert uy2 == PanoKaynak(metin).oku({"ilk_satir_baslik": True}).uyarilar
    assert uy2[0]["sayi"] == 2 and uy2[0]["ornekler"] == ["1.234", "2.500"]
    # parametre değişince (binlik kararı) önbellek karışmaz
    _, zorla = k.oku({"ilk_satir_baslik": True, "binlik_nokta_sutunlari": [0]})
    assert [r[0] for r in zorla][:2] == [1234, 2500]
    # ondalık ayarı da önbellek anahtarında (M5 denetimi M7): aynı nesnede farklı ayar = taze okuma
    for ayar in ({"ondalik_nokta_sutunlari": [0]}, {"ondalik_nokta_sutunlari": [0, 1]}, {}):
        p = {"ilk_satir_baslik": True, **ayar}
        _, a = k.oku(p)
        _, t = PanoKaynak(metin).oku(p)
        assert list(a) == list(t), ayar
    _, ond = k.oku({"ilk_satir_baslik": True, "ondalik_nokta_sutunlari": [0]})
    _, vars_ = k.oku({"ilk_satir_baslik": True})
    assert [r[0] for r in ond][:2] != [r[0] for r in vars_][:2]
    sez = k.baslik_sezgisi()
    sez["ilk_satir_baslik"] = "BOZULDU"
    assert k.baslik_sezgisi() == PanoKaynak(metin).baslik_sezgisi()
