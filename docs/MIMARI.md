# Denk Dashboard / Satınalma — Mimari Notları
<!-- 1975 kuralı için aşağıdaki "Veri" bölümüne bakın. -->
**Başlatma (geliştirme):** `python -m venv venv` → `venv\Scripts\pip install -r requirements.txt` → `start.bat`.

## Proje Özeti
Satınalma raporlama panosu: Excel/ERP dökümünden karar panoları, sıfırdan yazılmış sürüm.

**Başlatma:** `start.bat` (veya `venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 9000`)
**URL:** http://localhost:9000/app (kök `/` → `/app` yönlenir)

## Mimari

```
./
├── app/
│   ├── main.py          — FastAPI giriş noktası (tek CSP, `/` ve eski adresler → `/app`)
│   ├── database.py      — SQLite şema + bağlantı
│   ├── routers/
│   │   ├── orders.py    — GET /api/orders/
│   │   ├── suppliers.py — GET /api/suppliers/
│   │   ├── analytics.py — GET /api/analytics/*
│   │   ├── import_.py   — POST /api/import/preview, /apply
│   │   └── settings_.py — GET/PUT /api/settings/, /templates
│   └── services/
│       └── importer.py  — Evrensel column mapping motoru
├── web/                 — React arayüzü (Vite; `npm run build` → web/dist, /app altında sunulur)
├── data/
│   └── procurement.db   — SQLite (normalize)
├── migrate_from_old_db.py — Eski blob DB → normalize migration
├── requirements.txt     — fastapi, uvicorn, openpyxl, python-multipart, aiofiles
└── start.bat
```

## Veritabanı Şeması (normalize)

Eski dashboard 5 blob dataset (CSD/NSD/TD/TLD/BAD) → Yeni normalize tablolar:

| Tablo | İçerik | Eski kaynak |
|-------|---------|------------|
| `companies` | Firmalar | CSD[0], NSD[0] |
| `tesisler` | Firma altı tesis: kimlik (`company_id`, `tesis_anahtari`), ad önceliği panel > döküm > kod. Değer `order_items`, `requisition_items`, `quotes` satırında `tesis_id`; başlık (`purchase_orders`, `requisitions`) `tesis_id` + `tesis_durumu` (tek/karisik) kalemden türer. Boyut: `?f=tesis:<id>`, `/api/analytics/breakdown?dim=tesis` (`KAPILI_DIMS`, kapı `tesis.boyut_acik`: `settings.tesis_boyutu='acik'` + atanmış kalem), `GET /api/analytics/tesisler` | Tesis Kodu, Tesis Açıklaması sütunları |
| `suppliers` | Tedarikçiler | CSD[8]+VKN, BAD |
| `products` | Malzeme/Hizmetler | CSD[4,25], NSD[6] |
| `product_categories` | Ürün kategorileri | — |
| `purchase_orders` | SA+SD siparişler (source='SA'/'SD') | CSD+NSD |
| `order_items` | Sipariş kalemleri | CSD+NSD |
| `requisitions` | Talepler | TLD |
| `quotes` | Teklifler | TD |
| `ledger_balances` | Borç/Alacak | BAD |
| `import_templates` | Sütun eşleme şablonları | — |
| `watchlist` | Takip listesi | — |
| `settings` | Uygulama ayarları | — |

## API Endpoint'leri

| Endpoint | Açıklama |
|----------|---------|
| `GET /api/analytics/kpis` | Toplam harcama, sipariş sayısı, OTIF, HHI |
| `GET /api/analytics/monthly-trend` | Aylık harcama trendi |
| `GET /api/analytics/pareto` | ABC sınıflandırması |
| `GET /api/analytics/kraljic` | 4-çeyrek Kraljic matrisi |
| `GET /api/analytics/sankey` | Firma→Kategori→Tedarikçi akışı |
| `GET /api/analytics/lead-time` | Lead time istatistikleri + histogram |
| `GET /api/analytics/risk` | Tek kaynak riski, geç fatura, gecikmiş sipariş |
| `GET /api/analytics/supplier-segments` | 4-seviye tedarikçi segmentasyonu |
| `GET /api/analytics/payments` | Ödeme yöntemi, bekleyen ödemeler |
| `GET /api/analytics/three-way-match/{order_id}` | 3-way match sipariş detayı |
| `GET /api/analytics/supplier-spend` | Top N tedarikçi harcama |
| `GET /api/orders/` | Sipariş listesi (sayfalı, filtrelenebilir) |
| `GET /api/orders/{id}` | Sipariş detayı + kalemler |
| `GET /api/suppliers/` | Tedarikçi listesi (sayfalı) |
| `GET /api/suppliers/{id}` | Tedarikçi detayı + spend_by_year + top_products |
| `GET /api/suppliers/{id}/scorecard` | 3 boyutlu tedarikçi skoru |
| `POST /api/import/preview` | Excel/CSV başlıkları + 5 satır önizleme |
| `POST /api/import/apply` | Column mapping ile içeri aktarma |
| `GET /api/import/data-types` | Desteklenen 5 veri türü + alan listesi |
| `GET/PUT /api/settings/` | Uygulama ayarları |
| `GET/POST /api/settings/templates` | Sütun eşleme şablonları |
| `GET /api/settings/sozluk` | Kod sözlüğü: kod → ad. Herkes; izleyiciye yalnız kendi kapsamındaki kodlar. Yönetici: veride yok + etiketsiz kodlar + eklenebilir alanlar |
| `POST /api/settings/sozluk` · `POST /api/settings/sozluk/sil` | Sözlük kaydı ekle/adlandır · kaldır (yönetici, denetim kaydı) — kod değişmez |
| `GET /api/auth/veri-yetkisi/alanlar` | Sütun yetkisi kuralı konabilecek sipariş metin alanları + değerleri (yönetici) |
| ~~`PUT /api/auth/users/{id}/veri-yetkisi`~~ | KALDIRILDI (404/405) — kural yazımı profil düzenlemesinden: `PUT /api/auth/profiller/{id}` (docs/YETKI-API.md) |
| ~~`POST /api/auth/users/{id}/veri-yetkisi/onizleme`~~ · ~~`PUT /api/auth/users/{id}/firmalar`~~ | KALDIRILDI (404/405; arayüzde çağıran yoktu) — önizleme `POST /api/auth/profiller/kapsam-onizleme`, firma kapsamı `PUT /api/auth/profiller/{id}` (docs/YETKI-API.md) |

Arama (`app/services/arama.py` tek yardımcı): `GET /api/ara` ve liste uçlarının `?search=` parametresi
(Siparişler, kalem görünümü, Tedarikçiler, Ürünler, Teklifler ve aynı uçların Excel'i) aynı kuralla eşleşir —
Türkçe/ASCII + büyük/küçük + noktalama duyarsız; virgül/noktalı virgül = çoklu terim (VE).
- Sınır: en çok 500 karakter ve 20 terim; aşan istek 422 (liste, Excel ve `/api/ara` aynı).
- Liste aramaları tek karakterle de süzer; yalnız boş / yalnız noktalama terim yok sayılır. Ara ekranı en az 2 harf ister.
- Baştaki sıfır yalnız TAMAMEN rakam terimde ve yalnız alanın kendisi ya da bir rakam parçasıyla SAYI OLARAK eşitlikte
  yok sayılır ("0120" = "120" = "K-00120"); önek/içerir yazıldığı gibidir ("007" K-77'yi, "0001" SA-1001'i bulmaz).
- Siparişler araması sipariş no / talep no / teklif no / tedarikçi adının yanında kalemin ürün kodu, ürün adı ve ürün
  grubu adıyla da eşleşir (kalem görünümünde o kalemin ürünü).
- Bilinmeyen önek ("ABC Ltd: Şube") etiket sayılmaz, terimin tamamı aranır; rol etiketi (onaycı:/satınalmacı:/talepçi:)
  ilişkili aramada yalnız o rolün alanında arar.
- `ara_skor()` SQL işlevinin kaydı YALNIZ `database.get_db`'dedir (detektör: `tests/test_t13k_numara_anahtari.py`).

Sütun yetkisi uygulaması: `auth.firma_kapsami` → `database.get_db` gölge görünümleri (firma + sütun koşulu) → `filters.po_filter`.
Kural varken teklif/talep/cari kayıtları görünmez; her veri yanıtı `X-Veri-Yetkisi` başlığı (`{"alanlar":[…],"kapsam_disi":["teklif","talep","cari"]}`),
`/api/auth/me` `veri_yetkisi` + `veri_yetkisi_kapsam_disi` taşır — ekran "veri yetkiniz kapsamıyor" der, "kayıt yok" demez.

## Hazır raporlar (Raporlar 1/3, `app/services/hazir_raporlar.py`)

Soru kütüphanesi: 9 konu, 24 hazır rapor KODDA tanımlı (düzenleme yok).
**Kopya SQL yok:** her sayı/tablo/grafik bir ekran ucunun (router işlevi) yanıtından okunur, aynı kapsam ve istek bağlamıyla
(firma/sütun yetkisi, `?f=` alan süzgeci — sipariş tipi dahil). Eşitlik testi: `tests/test_hazir_raporlar.py`.

| Uç | Sözleşme |
|----|----------|
| `GET /api/raporlar/katalog` | Eski alanlar (oluşturucu: `tabanlar`, `boyutlar`, `olculer`…) + **`konular`**: `[{anahtar, ad, raporlar:[{id, konu, soru, aciklama, gerekli_ekranlar[], gerekli_izinler[] (ekip.kisi, yonetici), gerekli_sutunlar[], kilit, motor_tanimi}]}]`. Yetki = YOKLUK: görülemeyen rapor ve boşalan konu listede yok. `kilit`: gereken sütun hiç yüklenmemişse "Şu sütunu yükle: …" (rapor listede kalır), yoksa null |
| `GET /api/raporlar/hazir/{hazir_id}` | `?year&company_id&f=` (ekranlarla aynı çip sözleşmesi) → `{id, konu, soru, aciklama, cevap, sayilar[≤6]{anahtar, ad, deger\|null, birim, kural, n, neden, kaynak{uc, parametreler, alan}}, tablo{sutunlar[{anahtar, baslik, tur}], satirlar[≤50]{…, kayit{tur, id, rol?}\|null}, kayit_sutun\|null, toplam\|null, satir_sayisi, kesildi}, grafik{tur: cubuk\|cizgi, seri[{etiket, deger}], deger_turu}\|null, dayanak{kayit, kur_yok, veri_yok[{anahtar, ad, neden}], kapsam_notu, notlar[], uygulanmayan_suzgecler[]}, kapsam{yil, firma, f}, motor_tanimi\|null, kilit}`. Veri yoksa `deger: null` + `neden` (0 değil); kilitliyse kaynak çağrılmaz. Satır `kayit` (R2B): kaynak ekran ucunun satırındaki kimlik — tür tedarikci\|urun\|siparis\|kalem\|firma\|kisi(+rol, yalnız `ekip.kisi`)\|bulgu; satırı varlık olmayan rapor `SATIR_ACILMAZ` gerekçesiyle null. Sunucu kodu etiketi (segment) Türkçe döner (`export.SEGMENT_ADI`). Kapı: `ekip.kisi` gereken raporda izin yoksa 403 kişi metni; kaynak ekranı kapalıysa 403 `ekran_kapali` + `gereken_ekranlar`; bilinmeyen kimlik 404 |
| `GET /api/raporlar/hazir/{hazir_id}.xlsx` | Aynı kapsam + `export.excel`. "Rapor" sayfası: satır 1–4 kapak (soru · kapsam · dayanak · hazırlayan/zaman), 5 başlık, ham TRY hücre, `=SUM()` Toplam + ekranın genel toplamı; ayrı "Dayanak", "Kur yok", "Veri yok" sayfaları |

### Paylaşım · zamanlama · Gelen raporlar (Raporlar 3/3 — `app/services/rapor_paylasim.py`; şema karar 2026-10-04)

Rapor YETKİ TAŞIMAZ: okuyan ve her alıcı KENDİ etkin yetkisiyle görür/alır. Şema (göç `goc_r3`, yedek `goc-r3`, SAVEPOINT,
idempotent): `rapor_paylasim(rapor_id, hedef_tur kullanici|profil, hedef_id)` — profil 0 = "Tüm kullanıcılar" (eski
`saved_reports.shared=1` BİREBİR; `shared` alanı geriye uyumlu, bu hedefi açar/kapatır) · `rapor_zamanlama(rapor_id | hazir_id,
siklik, gun, saat, kayan_donem bu_yil|gecen_yil|tum|sabit, kapsam{firma KODU, yil, f}, bicim xlsx|pdf|ikisi, alicilar[{tur,id}],
veri_yoksa gonder|gonderme, sahip, aktif, olusma, son_calisma, son_sonuc)` · `gelen_raporlar(kullanici_id, rapor_id|hazir_id,
zamanlama_id, olusma, kapsam, baslik, ozet_json, dosya_yolu → data/gelen_raporlar/, okundu)`. Kullanıcı/profil silinince
tetikleyici paylaşım ve alıcı kaydını siler (kimlik yeniden kullanılırsa yetki kaymaz). Üçü de geri dönüşte korunur.

| Uç | Sözleşme |
|----|----------|
| `GET /api/raporlar/alicilar` | `{kullanicilar[{id, ad, profil, ben}], profiller[{id, ad, kisi}], tum_kullanicilar}` — yalnız Denk kullanıcıları (adres yok) |
| `GET/PUT /api/raporlar/{rapor_id}/paylasim` | YALNIZ sahibi (başkası 403/404). PUT `{hedefler:[{tur, id}]}` tamamını değiştirir; denetim `rapor_paylasim` (fail-closed) |
| `GET /api/raporlar/alici-gorunumu` | `?hedef_tur&hedef_id&(rapor_id\|hazir_id)&year&company_id&f&tam` → `{hedef, ayni, kapsam, bos, sayilar[≤2], rapor\|null, ozet\|null}`. Hesap **hedef ∩ bakan** yetkisiyle (firma kesişimi, sütun kuralı VE, ekran kesişimi): bakanın göremediği sayı üretilmez. `tam=1` ("Onun gözüyle") denetim `rapor_onun_gozuyle` |
| `GET/POST /api/raporlar/zamanlamalar`, `PUT/DELETE …/{zamanlama_id}` | Kendi zamanlamaları; Yönetici hepsini görür/değiştirir (başkasına 404). Kayıtlı rapor yalnız sahibince, hazır rapor her Raporlar kullanıcısınca zamanlanır; kapsam firması kuranın yetkisinde olmalı (403). Denetim `rapor_zamanlama_ekle/degistir/sil` |
| `GET /api/raporlar/gelen`, `/gelen/sayi`, `/gelen/{id}`, `POST /gelen/{id}/okundu`, `GET /gelen/{id}/dosya` | YALNIZ sahibine (Yönetici dahil başkasına 404). Kayıt: cevap + ≤4 sayı + raporun tablosu (≤50 satır; eski sabit 5) + dayanak + kapsamda rapor parametreleri (`parametre`: n, sira, hizmet…); Excel yalnız alıcının `export.excel` izni varsa |
| `GET /api/raporlar/gonderilenler?kullanici_id=`, `GET /gonderilenler/kayit/{gelen_id}` | gönderim listesi — kendi listesi herkese, başkasının listesi yalnız Yönetici (403); görüntü yalnız Yönetici (require_admin), ikisi de başkası için denetim kaydı (`rapor_gonderilenler`, `rapor_gonderim_goruntu`) |

Zamanlayıcı sunucu içinde (`main.lifespan`; `DENK_ZAMANLAYICI=0` kapatır), dakikada bir: vadesi gelen zamanlamanın EN SON vadesi
bir kez çalışır (koşullu UPDATE — kaçırılanlar tek koşu). Her alıcı için `gecici_kapsam` ile kendi yetkisi; yetki raporu
boşaltıyorsa (ekran/kişi izni kapalı, firması yok, kapsam firması dışında, süzgecin tamamı düşüyor) gitmez ve kurana "N alıcıya
boş olduğu için gitmedi" bilgisi düşer. Veri yoksa varsayılan yine gönderir ("veri yok"). Dosya tavanı 10 MB; kutu kişi başına
son 200 kayıt / 180 gün (budanan kaydın dosyası silinir). PDF sunucuda üretilmez (yeni bağımlılık yok): kutudaki Yazdır (A4).

`motor_tanimi`: "Bu raporu düzenle" köprüsü — `rapor_motoru` tanımı (taban/ölçü/boyut; süzgeç arayüzdeki çiplerden);
motor karşılığı olmayan raporda null. Rapor motorunda **boyut da ekran kapısına bağlı** (tedarikçi → Tedarikçiler,
kategori → Ürünler, serbest alan varlığına göre); kişi boyutu Keşfet'te de `ekip.kisi` ister.

## Sütun Eşleme (Evrensel Import)

Herhangi bir Excel/CSV formatından veri alınabilir:

1. **POST /api/import/preview** → başlıklar + otomatik öneri
2. Kullanıcı wizard'da eşleme yapar (ör. "Sipariş No" = kolon 3)
3. **POST /api/import/apply** → `mapping_json` + `data_type` + `mode` (merge/replace)
4. Şablon kaydet → sonraki seferde otomatik

### Desteklenen veri türleri:
- `orders_sa` — Satınalma siparişleri (CSD formatı — 30 alan)
- `orders_sd` — SA dışı siparişler (NSD formatı — 18 alan)
- `requisitions` — Talepler (TLD formatı — 12 alan)
- `quotes` — Teklifler (TD formatı — 10 alan)
- `ledger` — Borç/Alacak (BAD formatı — 11 alan)

## Veri (yerel `data/procurement.db`, depoya GİRMEZ)

**ERP boş tarih = 01.01.1975.** İçe aktarma (`importer._date`) ve her açılış (`database._clean_placeholder_dates`)
1990-01-01 öncesini NULL yapar. Bu olmadan ortalama teslim süresi eksi binlerce gün çıkıyordu.

## Tech Stack

| Bileşen | Teknoloji |
|---------|-----------|
| Backend | FastAPI + uvicorn |
| Veritabanı | SQLite (WAL mode, FK enabled) |
| Excel parse | openpyxl |
| Frontend | React 18 + TypeScript + Vite (`web/`, /app altında; tek CSP, satır içi betik/stil etiketi ve dış kaynak yok) |
| Eski arayüz | Vanilla JS (`static/`) — **emekli**, 2026-09-26'da silindi; `/`, `/static/*` ve eski yollar `/app`'e yönlenir |

## Geliştirilecek Özellikler (Backlog)

- [ ] Talep (TLD) sayfası
- [ ] Teklif (TD) karşılaştırma sayfası
- [ ] Çalışma tabloları (fiyat karşılaştırma)
- [ ] Custom dashboard sekmeleri
- [ ] Excel export (siparişler, tedarikçiler)
- [ ] Çok kullanıcı / şifre koruması
- [ ] PyInstaller ile .exe paketleme
- [ ] Dark mode
- [ ] Dashboardtaki aktivite feed (son 7 gün eklenen siparişler)
