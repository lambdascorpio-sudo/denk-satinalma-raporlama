# YETKİ API — sözleşme

Ayarlar › Yetki profilleri, Kullanıcılar (profil sütunu/seçici), menü, kapsam çipi, kapalı ekran sayfası ve önizleme
şeridi bu uçları kullanır. Tipler: `web/src/api/schema.d.ts` (`npm run api:types`). Model: `app/yetki_profili.py`
(tek kaynak), uçlar: `app/routers/yetki_profilleri.py` + `app/routers/auth.py`.

## Model
- Kullanıcıya **TEK profil** (`users.profile_id`). Rol profilden türer: **Yönetici ⇔ `admin`**, diğerleri `viewer`.
- Profil = **kapsam** + **ekranlar**. Kapsam: firma (`tum_firmalar` ya da seçili `firmalar`) VE değer kuralları
  (`kurallar` — alan başına değerler VEYA, alanlar VE). **Sipariş tipi = `evrak_tipi` alanı** (sipariş `order_type`).
  Kapsam mevcut mekanizmayla uygulanır (gölge görünümler + `po_filter`); ikinci süzme yolu yok.
- `tum_firmalar=false` + boş `firmalar` = **hiçbir firma** (fail-closed). Kapsamlı kullanıcıda teklif/talep/cari kaydı
  görünmez (`veri_yetkisi_kapsam_disi`, önceki kural aynen).
- Profil türleri (`tur`): `yerlesik` (Yönetici, İzleyici — düzenlenmez/silinmez, kopyalanır) · `normal` (adlı) ·
  `ozel` (tek kullanıcıya "Özel kapsam"; kullanıcı ayrılınca silinir). `yerlesik` alanı: `yonetici|izleyici|ozel|null`.
- Değişiklik **bir sonraki istekte** geçerli; oturum kapanmaz. `/me.kapsam_surumu` değişirse arayüz "Yetkiniz güncellendi".

## Ekran kataloğu — GET /api/auth/ekranlar (her oturum)
`ekranlar[{anahtar, ad, grup, yalniz_yonetici}]` (12): `ozet, bulgular, risk` (İzle) · `siparisler, tedarikciler, urunler,
teklifler` (Kayıtlar) · `analizler, ekip, raporlar` (Analiz) · `iceri_aktar, ayarlar` (Yönetim, **yalnız Yönetici**).
`ozel_anahtarlar[{anahtar, ad, bagli_ekran, grup}]`: `ekip.kisi` "Kişi bazlı veriyi görebilir" (bağlı: ekip) ·
`export.excel` "Excel'e aktarma" (grup Diğer). `ekran_toplam` = 12 (+ `yonetici`, yalnız onu görebilen oturumda 13). Yeni ekran eklenince listeye girer; eski profillerde KAPALI.
**Ara (`/ara`) katalogda DEĞİL**: her profilde açık ORTAK yol — arayüzde
`web/src/auth/yetki.tsx` `ORTAK_YOLLAR`, sunucuda `GET /api/ara` = ORTAK; sonuçlar tür bazında süzülür (aşağıda). Profil
düzenleyicisinde açılıp kapanmaz, "N / 12 ekran" sayısına girmez. Detektör `tests/test_t35a_yetki_kucukleri.py`: App.tsx'teki
her üst rota ekran tablosunda (`YOL_EKRAN`) ya da ortak yollarda ya da gerekçeli istisnada.

## Zorlama
| Durum | Yanıt |
|---|---|
| girişsiz | **401** |
| ekranı kapalı uç | **403** `{detail, ekran_kapali: true, gereken_ekranlar: [..]}` |
| kapsam dışı kayıt (kimlikle) | **404** (var olmayanla aynı; "gizlendi" sayısı YOK) |
| kapsam dışı `company_id` | **403** (`Bu firmanın verisini görme yetkiniz yok`) |
| yönetim ucu, Yönetici değil | **403** |
| önizlemede yazma | **403** `{detail, onizleme: true}` |
Uç → ekran eşlemesi tek tablo: `yetki_profili.ESLEME` (`"YÖNTEM /yol"` → `ortak` · `yonetici` · koşul grupları).
**Her uç YALNIZ onu gerçekten çağıran ekranlara açıktır:**
| Uç grubu | Açan ekranlar |
|---|---|
| Kayıt çekmecesi zinciri: sipariş detayı/süreç/onay akışı/teklif karşılaştırma (+Excel), tedarikçi detayı/karne/teklifler/fiyat endeksi/zenginlik, ürün detayı/fiyat geçmişi, `icgoru/*`, `karsilastir/*`, `settings/sozluk` | `CEKMECE_EKRANLARI`: Özet, Bulgular, Risk, Siparişler, Tedarikçiler, Ürünler, Teklifler, Analizler, Ekip (Ekip: kişi çekmecesi › İşler › sipariş) — Raporlar çekmece açmaz |
| `analytics/kpis`, `analytics/monthly-trend` | Özet, Analizler |
| `analytics/supplier-scorecard` (karne listesi) | Tedarikçiler, Analizler |
| `analytics/risk`, `analytics/uyum` | Özet, Risk, Analizler |
| `secim/analiz` | Analizler · `settings/veri/sifirlama` Özet · `categories/` Ayarlar |
| `orders/types/list`, `analytics/three-way-match/{id}` (arayüzde çağıranı yok) | Siparişler |
| `ara` (kapsamlı arama) | HERKES (ortak); SONUÇ tür bazında: tedarikçi/ürün/sipariş/firma → `CEKMECE_EKRANLARI` · talep → Siparişler · teklif → Teklifler · ürün grubu → Ürünler · kişi → `ekip.kisi` · ekran → katalogdaki kendi ekranı (Ayarlar bölümleri yalnız Yönetici). Kapalı türün grubu ve toplamı yanıtta YOK (`app/services/arama.py` `tur_kosullari`) |
Kabuk süzgeci (yıl listesi = trend) ve tedarikçi çekmecesi (veri dönemi = KPI, karne listesi) bu uçları yalnız ilgili
ekran açıkken ister (`web/src/auth/yetki.tsx` `UC_EKRANLARI` — sunucuyla aynı küme, pytest denetler); kapalıysa istek
yok: karşılaştırma yılı bilinmez, tedarikçi karnesi kendi 3 boyutundan, aylık harcama dönem işaretsiz. Detektör:
`tests/test_t32c_uc_ekran_matrisi.py` (her uç × her tek ekranlı profil, ayrı beklenti listesi).
Excel uçları: ilgili ekran **VE** `export.excel`. Eşlemede olmayan uç **kapalı** (detektör testte kırmızı).
- **KARAR:** `GET /api/filters/values?field=talep_eden` (ve diğer kişi alanları) kişi adlarını süzgeç
  önerisi olarak oturum açmış herkese döndürür — sipariş/talep ekranlarında kişi adları görünür; `ekip.kisi` yalnız Ekip'in
  kişi BAZLI göstergelerini (kişi listesi/kişi çekmecesi) kapatır. Değiştirilmedi.

## Rapor yazma izinleri (2026-10-13)
- Üç özel anahtar (grup Diğer, bağlı ekran yok; katalogda `aciklama` + `varsayilan_acik: true`): `rapor.paylas`
  "Paylaşabilir" · `rapor.zamanla` "Zamanlayabilir" · `rapor.kur` "Rapor kurabilir". Yönetici her zaman açık; İzleyici,
  yeni kullanıcı (İzleyici ekranları) açık. **Geriye uyum:** profilde bu anahtarın SATIRI HİÇ YOKSA açık
  (`YP.VARSAYILAN_ACIK_OZEL`, yalnız okumada; şema/veri yazımı yok); profil bir kez kaydedilince satır geçerlidir.
- Uçlar (`ESLEME`, Raporlar ekranı VE izin): `POST /api/raporlar`, `PUT /api/raporlar/{id}` → `rapor.kur` ·
  `PUT /{id}/paylasim` → `rapor.paylas` · `POST /zamanlamalar`, `PUT /zamanlamalar/{id}` (şimdi gönder dahil) →
  `rapor.zamanla` · `GET /alicilar` → `rapor.paylas` VEYA `rapor.zamanla`. Red: 403 `ekran_kapali`, `gereken_ekranlar`
  izin anahtarını içerir, `detail` = "Rolünüz paylaşmaya / zamanlamaya / rapor kurmaya izin vermiyor".
- Uçta: `calistir`/`excel` serbest tanım (rapor_id yok) → `rapor.kur`. Kayıtlı raporu AÇMAK (rapor_id) okumadır:
  izinsiz oturumda gönderilen tanım yok sayılır, kayıtlı tanım ekrandaki süzgeçle çalışır; tanım farklıysa uyarı
  "…kayıtlı tanım çalıştırıldı". Kayıtlı tanımı olmayan rapor kimliği + tanım → 403. `PUT /{id}` paylaşımı değiştirirse
  ayrıca `rapor.paylas`. İzin istemeyenler: okuma uçları, kendi raporunu/zamanlamasını SİLMEK, `alici-gorunumu`.
- Arayüz: `web/src/auth/yetki.tsx` `useRaporIzinleri()` → `{paylas, zamanla, kur, neden{…}}` + `<IzinNedeni neden=… />`.
  Detektör: `tests/test_t50c_rapor_izinleri.py` (uç → izin AYRI beklenti listesi).

## Yönetici Göstergeleri
- Ekran anahtarı **`yonetici`** "Yönetici Göstergeleri" (grup Yönetim, `yalniz_yonetici=false`). `YP.GIZLI_EKRANLAR`:
  Yönetici profili görür; İzleyici, yeni kullanıcı, göç ve mevcut profiller **almaz** (satırı olmayan anahtar kapalı);
  Yönetici başka profile açabilir. Kapalı oturumun `GET /api/auth/ekranlar` kataloğunda **yer almaz** (`ekran_toplam`
  12); Yönetici ve açık profilde 13. Ara kataloğu: aşağıdaki 37-L maddesi. Çekmece zincirine (`CEKMECE_EKRANLARI`)
  girmez — satırdan çekmece açma arayüz turunun kararı.
- Uçlar (`app/routers/yonetici.py`, hepsi GET, `year`/`company_id` + `?f=`; kapalı ekran 403 `ekran_kapali`):
  `/api/yonetici/birlestirme` · `/kural-disi` · `/seri-onay` · `/pazarlik/{supplier_id}` (görünmeyen/olmayan 404) ·
  `/kategori/{category_id}` (ağaç; görünmeyen/olmayan 404) · `/secenekler` (seçici listeleri).
- Eşikler Ayarlar'dan (`PUT /api/settings/{key}`): `yonetici_birlestirme_pencere_gun` (7) · `yonetici_seri_onay_dakika` (1)
  · `yonetici_seri_onay_min_onay` (5, en az 2). Her yanıt `basis` + kayıt sayısı; eksik veri `status: veri_yok|kilitli`
  + `column` (yüklenecek sütun), değerler `null` (0 değil).
- Her erişim `audit_log` `action=yonetici_goster`, `target` = uç adı (`birlestirme`, `seri-onay`…), `detail` = süzgeç.
  Ekran kapısının bu uçlarda verdiği 403 de kaydedilir: `action=yonetici_goster_red`, `ok=0`, aynı `target`, `detail` =
  süzgeç + yol parametresi + `gereken_ekranlar` (403 gövdesi değişmez).
- **Yönetici Excel'leri** (`app/routers/export.py`; ESLEME `yonetici` ekranı VE `export.excel`):
  `/api/export/yonetici.xlsx` · `/api/export/yonetici/pazarlik/{supplier_id}.xlsx` ·
  `/api/export/yonetici/kategori/{category_id}.xlsx` (görünmeyen/olmayan varlık 404, ekran ucuyla aynı). Başarılı indirme
  `action=yonetici_goster`, `target=excel`, `detail` = süzgeç + `kart` (`pano` | `pazarlik` | `kategori`) + yol
  parametresi. Ekran kapısı reddi de aynı kurala düşer (`yonetici.red_kaydedilir`): `action=yonetici_goster_red`, `ok=0`,
  `target=excel`, `detail` = süzgeç + `kart` + yol parametresi + `gereken_ekranlar` + `eksik_izinler` (kullanıcının
  karşılamadığı anahtarlar, ör. yalnız `export.excel`). Başka ekranın Excel reddi bu kayda düşmez.
- Birleştirme `aylik[].ay` = grubun İLK siparişinin dönem tarihi ayı; yıl süzgecinde grup yalnız o yılın
  siparişlerinden kurulur (hafta Pazartesi'si önceki yıla düşse de ay süzgeç içinde kalır; `baslangic` pencere günüdür).
- Seri onay listesinde adı geçen yönetici kendi satırını görür (maskeleme yok).
- **Ek alanlar** (`app/routers/yonetici.py`; eski alanlar aynı anlamda):
  - Davranış kartları (`birlestirme` · `kural-disi` · `seri-onay`): `onceki_yil{year, deger, siparis_toplam}|null` ·
    `fark{deger, yon: kotulesti|iyilesti|ayni}|null` · `fark_olcut` (`grup` · `pay_pct` · `seri`) · `fark_kurali`.
    fark = seçili yıl − önceki yıl, aynı kapsam + eşikler; artış = kötüleşme. Yıl seçili değil / önceki yılda kapsamda
    sipariş yok / ölçüt hesaplanamıyor → `null` (0 değil).
  - `egilim_12ay[{ay, deger}]` (+ `egilim_olcut`): seçili yılın Ocak–Aralık'ı; yıl yoksa kapsamdaki son ayla biten 12 ay.
    Siparişi olup ölçüt düşmeyen ay 0; kapsamda siparişi olmayan ay `null` (veri yok).
  - Kişi bağlantısı: birleştirme `rows[].alicilar[{ad, kisi_id, kisi_rol: satinalmaci}]` + sipariş `alici/alici_kisi_id` ·
    kural dışı `alici/alici_kisi_id` · seri onay `onaylayan_kisi_id`, `kisi_rol: onayci`. **`kisi_id` yalnız profilde
    `ekip.kisi` açıksa dolu** (Ekip ucuyla aynı kural, aynı kimlik = ekip kişi eşlemesi); kapalıysa ad döner, `kisi_id`
    `null` (bağlantı yok). Adı çözülemeyen kişi `null`.
  - Pazarlık `ekler`: `teslim_suresi_gun` (tedarikçi çekmecesi teslim süresi) · `acik_gecikmis_siparis` + `segment`
    (tedarikçi listesiyle aynı hesap; referans tarihi yoksa gecikmiş `null`) · `son_siparis{order_id, order_no, tarih}|null`
    · `vade{en_sik, dagilim[], siparis, siparis_toplam, kural}|null` (yalnız ödeme şartı dolu siparişlerden; hiç yoksa
    `null`, gösterilmez) · `kardes{durum, neden, rows[{…, kardes_birim_fiyat, kardes_tedarikci, fark_pct, daha_ucuz}],
    daha_ucuz_urun}` (aynı ürünü başka görünür firma; pencere ürün başına kapsamdaki son alım − 365 gün) · `basis`.
  - Kategori: tedarikçi satırında `tek_kaynak_urun` · `otif_pct` + `otif_kalem` (OTIF kalemi yoksa `null`) ·
    `kacan_tasarruf{durum: hesaplandi|veri_yok|kapsam_disi, tutar_try, kalem, urun, kur_yok, …}` (tasarruf bulucunun
    aynı hesabı, bu ağacın ürünlerine süzülü) · `aylik_24{aylar[], kural}` (24 ay; veri aralığı içinde alımsız ay 0,
    dışı `null`).
  - Ara/Ctrl K kataloğu (`app/services/arama.py`): `yonetici` satırı yalnız ekranı AÇIK kullanıcıda döner; kapalı
    oturumun aramasında ne ad ne yol görünür.

## GET /api/auth/me — eklenen alanlar
`profil{id, ad, tur, yonetici}` · `ekranlar[]` · `ozel_anahtarlar[]` · `kapsam{tum_firmalar, firmalar[{id, ad}],
tum_siparis_tipleri, siparis_tipleri[], ek_kurallar[{field, label, values[{value,label}]}], tum_tesisler,
tesisler[{tesis_id, company_id, tesis}]}` · `kapsam_kisitli` (S1: tüm firmalar + tüm tipler + ek kural yok + tüm tesisler +
"yalnız kendi" yok → `false`, çip gizli; biri eksikse `true`. Bildirim alanıdır, kapsam hesabı buna bakmaz) · `kapsam_surumu` · `yonetici_adlari[]`
(S2: yalnız kullanıcı adı, e-posta yok) · `onizleme{profil_id, profil_adi}|null`. Eski alanlar (`tum_firmalar`,
`firmalar`, `veri_yetkisi`, `veri_yetkisi_kapsam_disi`) aynı anlamda kalır.

Tesis kapsamı, `/me` kökünde ve `/api/auth/users` satırında aynı biçim; `/me` `kapsam` içinde de `tum_tesisler`,
`tesisler`:
- `tum_tesisler`: kısıt yok (Yönetici her zaman `true`). `tesisler[{tesis_id, company_id, tesis}]`: kapsamdaki tesisler, `tesis`
  sunucu etiketi (`01 / 02 - Ad`, arayüz yeniden kurmaz). Kısıtsızda boş: "tümü" liste değildir, kullanıcının `/me`sine kendi
  kapsamı dışında tesis adı girmez.
- `tesis_sayisi`: kısıtlıda derlenmiş kapsamdaki tesis adedi, kısıtsızda `null` (0 değil). `tesis_atanmamis`: tesisi atanmamış
  kayıtları da görür mü.
- Kapı (`boyut_acik`) kapalıyken `tesisler` boştur, etiket verilmez; `tum_tesisler`, `tesis_sayisi` gerçeği söyler (yetki kapıdan
  bağımsız): `tum_tesisler=false` + boş liste + `tesis_sayisi=3` "hiçbir tesis" demek DEĞİLDİR.
- Şifresini değiştirmesi gereken hesapta `tum_tesisler=false`, `tesisler=[]` (firma kuralıyla aynı, kırmızı çizgi 4).

## GET /api/settings/tesisler
Sayfalı: `sayfa` (1'den), `boyut` (varsayılan 200, en çok 500). Yanıt `toplam`, `sayfa`, `boyut`, `tesisler[]`,
`basis.kayit` (= `toplam`, sayfadaki satır değil). Fazlası kesilmez: tüm listeyi isteyen istemci `toplam`a kadar sayfa gezer.

## Profil tesis kapsamı
- `GET /api/auth/ekranlar` `tesis_boyut_acik`: düzenleyicinin tesis bölümü kapısı, yalnız Yönetici'de `true` olabilir. Kapalıyken
  ya da `GET /api/settings/tesisler` boşken bölüm çizilmez ve gövdeye tesis alanı eklenmez (kayıtlı ayar korunur).
- Profil yanıtı: `tum_tesisler`, `tesisler[{id, ad, company_id}]`, `tesis_firmalari[{company_id, tum, atanmamis}]` (KAYITLI ayar);
  `tesis_sayisi`, `tesis_atanmamis` (derlenmiş kapsam, izinli firmalarla kesişim; kısıtsızda `null` / `false`).
- Gövde (isteğe bağlı): `tum_tesisler`, `tesisler[]` (kimlik), `tesis_firmalari[{company_id, tum, atanmamis}]`. POST'ta yoksa tüm
  tesisler, PUT'ta yoksa kayıtlı değer korunur (kapsam kendiliğinden genişlemez). `tum_tesisler` verilmeden liste 400.
- `tesis_firmalari[].tum=true`: firmanın tüm tesisleri, sonradan gelen tesis dahil; tesisi atanmamış kayıtları da kapsar.
  `atanmamis=true`: yalnız o firmanın tesisi atanmamış kayıtları eklenir. Hiç seçim yapılmayan firmada kalem görünmez (fail-closed);
  `tum_tesisler=false` + boş = hiçbir kalem.
- Firması profilde olmayan tesis ya da firma 400. Arayüz firma kaldırılınca o firmanın tesis seçimini gövdeden çıkarır ve
  kullanıcıya söyler; korunan eski satır firması çıkmışsa etkisizdir.
- Tesis kısıtlı rolde devredilebilen yönetim izinleri (İçeri aktar, Tanımlar) açılmaz: tam veri kapsamı tüm tesis ister.

## Profil yönetimi (yalnız Yönetici)
- `GET /api/auth/profiller` → `{profiller[], ekran_toplam}`; profil: `id, ad, aciklama, tur, yerlesik, yonetici,
  duzenlenebilir, silinebilir, kullanici_sayisi, kullanicilar[], tum_firmalar, firmalar[{id,ad}], tum_siparis_tipleri,
  siparis_tipleri[], kurallar[], ekranlar[], ozel_anahtarlar[], ekran_sayisi, ekran_toplam, olusturma`.
  Sıra: Yönetici, İzleyici, adlılar, özel kapsamlar ("N / 12 ekran" = `ekran_sayisi / ekran_toplam`).
- `GET /api/auth/profiller/{id}` → tek profil (404 yok).
- `POST /api/auth/profiller` · `PUT /api/auth/profiller/{id}` gövde (HEPSİ zorunlu; kısmi gövde 400):
  `{ad, aciklama?, tum_firmalar, firmalar[], kurallar[{field, values[]}], ekranlar[]}` — `ekranlar` ekran + özel
  anahtarlar karışık. 400: bilinmeyen anahtar · `ayarlar`/`iceri_aktar` · `ekip.kisi` Ekip'siz · olmayan firma ·
  geçersiz kural (`/veri-yetkisi/alanlar` alanları). 409: ad dolu. Yerleşik PUT → 403.
- `POST /api/auth/profiller/{id}/kopyala` `{ad?}` → yeni adlı profil (varsayılan "<ad> kopyası"); kopya yönetim
  ekranlarını ve gizli ekranları (`yonetici`) taşımaz — gizli ekran yalnız gövdede açıkça açılırsa gelir.
- `DELETE /api/auth/profiller/{id}` → 200 · yerleşik 403 · kullanımda **409** `{detail, kullanicilar[]}`.
- `PUT /api/auth/users/{uid}/profil` `{profile_id}` → `{ok, profile_id, role}`. Son aktif yönetici Yönetici'den
  çıkarılamaz **409**; kendi hesabını çıkaramaz 400; başkasının özel kapsamı atanamaz 400. Eski özel kapsam silinir.
- `POST /api/auth/users/{uid}/ozel-kapsam/profil-yap` `{ad}` → özel kapsam adlı profile döner (kapsam/ekran aynı).
- `POST /api/auth/profiller/kapsam-onizleme` `{tum_firmalar, firmalar, kurallar, ekranlar?}` → canlı cümle:
  `siparis_sayisi, tum_siparis, firmalar ("tum"|[{id,ad}]), siparis_tipleri ("tum"|[..]), tip_sayilari[{value, label,
  count}]` (firma + ek kural kapsamında her tipin kayıt adedi — seçici listesi), `ek_kurallar, ekran_sayisi,
  ekran_toplam, basis`. `ekran_sayisi/ekran_toplam` liste ucuyla aynı yardımcıdan: gizli ekran (`yonetici`)
  ne sayıya ne toplama girer ("N / 12").
- Kullanıcı oluşturma `POST /api/auth/users` `{…, profile_id?}`: verilirse rol ondan; verilmezse admin → Yönetici,
  viewer → firmasız özel kapsam (eski "yeni izleyici hiçbir firmayı görmez" kuralı).
- `GET /api/auth/users` her satıra `profil{id, ad, tur, yonetici}`; `all_companies/firmalar/veri_yetkisi` PROFİLDEN.
- Eski uçlar `PUT /users/{id}/firmalar` ve `POST /users/{id}/veri-yetkisi/onizleme` **kaldırıldı** (404/405;
  arayüzde çağıran yoktu) — firma kapsamı `PUT /api/auth/profiller/{id}`, önizleme `POST /api/auth/profiller/kapsam-onizleme`.
  Eski `PUT /users/{id}/veri-yetkisi` **kaldırıldı** (arayüzde çağıran yoktu; göçten
  kalan bilinmeyen kurallı özel profili kaydedemiyordu) — kural yazımı `PUT /api/auth/profiller/{id}` ile. Rol değişimi (`PUT /users/{id}` role): `admin` → Yönetici;
  `viewer` → gövdede `profile_id` verilmişse o profil (Yönetici / özel kapsam 400), verilmemişse **yeni kullanıcıyla aynı
  güvenli varsayılan** = firmasız özel kapsam + İzleyici ekranları (32-C: eskiden yerleşik İzleyici = TÜM firmalar idi;
  kısıtlı izleyici → yönetici → izleyici yolu kapsamı genişletiyordu). `profile_id` yalnız rol izleyiciye düşerken verilir (aksi 400).
- Profil PUT'ta bugün doğrulanamayan alanlı kural (göçten aynen taşınmış, ör. silinmiş serbest alan) **mevcutsa korunur**
  ya da daraltılır (değer çıkarılır); o alana yeni değer ya da yeni bilinmeyen alan 400.
- Her değişiklik `audit_log`: `profil_olustur, profil_duzenle, profil_kopyala, profil_sil, kullanici_profil,
  ozel_kapsam_profil_yap, profil_onizleme_basla/bitir` (`kullanici_veri_yetkisi` yalnız 35-A, `kullanici_firmalar` yalnız
  37-C öncesi kayıtlarda).

## Önizleme (salt okunur)
`POST /api/auth/profil-onizle {profile_id}` (Yönetici) → oturum o profilin kapsam + ekranlarıyla çalışır; GET dışı her
istek 403 `onizleme:true`, yönetim uçları 403. Görünürlük rol kontrolleri (kilit kişi adı, sözlük tam listesi, Bulgular
`yazabilir`) önizlemede önizlenen profilin yöneticiliğinden okunur (`auth.yonetici_mi`) — önizleme profilden fazlasını
göstermez. `POST /api/auth/profil-onizle/cik` (her oturum) → `{ok, onizleme_vardi}`;
çıkış (logout) da bitirir. Bellek içidir: sunucu yeniden başlarsa önizleme biter (yönetici kendi yetkisine döner).

## Ekip
`/api/ekip/ozet` kişi listesi ve `/api/ekip/kisi/{id}` artık profilin `ekip.kisi` anahtarına bakar (davranış aynı:
kapalıysa `kisiler=[]` + `kilit_notu`, kişi ucu 403). `ekip_ayar.kisi_izinli_roller` kaldırıldı (POST'ta 422). `GET/POST /api/ekip/ayar` yanıtı
`{ayar, aciklama}` — anlamsız `roller` alanı kaldırıldı.

## Ayarlar ana sayfası ve Hesap kuralları
Üç SALT OKUR uç; ESLEME `_e("ayarlar")` (`ayarlar` yalnız Yönetici ekranı) + uçta `require_admin` → Yönetici dışı **403**:
`GET /api/ayarlar/kurallar` (33 kural: değer, varsayılan, firma istisnası, son değişiklik) · `GET /api/ayarlar/bekleyen`
(ana sayfa kartları; alan hesaplanamazsa `"hesaplanamadi"`, 0 değil) · `GET /api/categories/kategorisiz?sayfa&boyut`
(sunucu sayfalı, `toplam`). Kural kayıt defteri `app/ayar_kayit.py`; yazma mevcut uçlardan (`PUT /api/settings/{key}`,
`POST /api/ekip/ayar`). `GET /api/settings/denetim?eylem=a,b,c` virgüllü liste kabul eder (tek değer davranışı aynı).

## Göç (init_db, bir kez)
admin → Yönetici · izleyici + kuralsız + tüm firmalar → İzleyici · diğerleri → "<kullanıcı> için özel" (aynı firma +
kural kümesi, İzleyici ekranları). İzleyici'nin `ekip.kisi`'si eski ayardan (`kisi_izinli_roller ∋ viewer`). Önce
yedek `goc-t32a` (art arda hatalı denemede aynı gün TEK yedek), SAVEPOINT, idempotent. `user_companies` / `user_field_rules` kalır, yazılmaz, yalnız göçte okunur.
Geri dönüşte profil tabloları korunur; kimliği kayan firmanın satırı düşer (profil daralır, genişlemez).
