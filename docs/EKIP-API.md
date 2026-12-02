# EKİP API — sözleşme

Ekip sayfası (Satınalmacı · Talepçi · Onaycı), kişi çekmecesi ve Ayarlar › Kişi eşleme bu uçları kullanır.
Tipler: `web/src/api/schema.d.ts` (`npm run api:types`). Hesap tek yerde: `app/services/ekip/hesap.py`.

## Ortak kurallar
- **Süzgeç:** `year`, `company_id`, `f` (alan süzgeci; ürün grubu dahil), `secim` — diğer sayfalarla aynı (`po_filter`).
  Talepler: firma + talep tarihinin yılı. Başka firmaya `company_id` → **403**; girişsiz → **401**.
- **Veri yok:** girdi alanı yoksa değer `null` + `kpi_tanimlari[].durum = "veri_yok"` + `gerekli_alan`. 0 = gerçek sıfır. Hesaplanamayan gösterge (girdi alanı içe aktarmada hiç yok) `durum = "hesaplanmiyor"` döner, ekranda gösterilmez.
- **Para:** TL, kur kuralı Özet ile aynı (`spend_sql`); kuru bilinmeyen sipariş tutara girmez.
- **Kişi:** `kisi_id` = normalize ad anahtarının kısa özeti (URL'de ad taşınmaz). Eşleme kaydı değiştirmez.
- **KVKK:** yetki profilinin `ekip.kisi` anahtarı (docs/YETKI-API.md; eski ayar `kisi_izinli_roller` kaldırıldı). İzin yoksa `/ozet` → `kisi_izni=false`,
  `kisiler=[]`, `kilit_notu` dolu (ekip toplamları yine döner); `/kisi/{id}` → **403**.
- **Adalet:** `n < az_veri_esik` → `az_veri=true` (gri, medyana girmez, `medyan_konum` null). Eşiği geçen kişi sayısı
  `< ekip_esik` → `ekip.medyan_cizgisi=false`, medyanlar null. Sıra numarası yok; varsayılan sıra hacim (azalan).

## GET /api/ekip/ozet?rol=satinalmaci|talepci|onayci
| Alan | Anlam |
|---|---|
| `veri_var`, `bos_durum{gerekli_alan, neden}` | rol için kayıt yok → sakin boş durum ("… sütunu eklenince burada görünür" / "Bu dönemde kayıt yok") |
| `kapsam{alan, birim, toplam, dolu, oran_pct, tutar_oran_pct}` | rol alanının dolu oranı; onaycıda ek `ayristirilamadi, negatif_sure, onceki_onaysiz, siparis_tarihsiz, bekleyen_kademe, aykiri`; satınalmacıda ek `eski_alandan` (değeri eski serbest alandan okunan sipariş) |
| `suzgec_uygulanmadi[]`, `suzgec_notu` | **Talepçi:** talep dökümünde sipariş/kalem alanları yok → `?f=` (alan süzgeci, ürün grubu dahil) ve `?secim=` talepçi rolüne UYGULANAMAZ (yalnız yıl + firma + firma yetkisi). İstekte bu süzgeç varsa adı listede (`f`, `secim`) ve not dolu döner; arayüz bunu göstermelidir. Diğer rollerde boş liste. |
| `kapsam_uyari` | `oran_pct < kapsam_esik_pct (95)` → metin; göstergeler dolu kayıtlardan |
| `ekip{kisi_sayisi, hacim_adet, hacim_tutar_tl, medyanlar{kpi}, medyan_cizgisi, medyan_kisi, hacim_tanimi}` | başlık şeridi |
| `kpi_tanimlari[{anahtar, ad, birim, tanim, gerekli_alan, durum}]` | sütun başlığı (i) metni |
| `kisiler[]` | `kisi_id, ad, n, az_veri, hacim_adet, siparis_adet, hacim_tutar_tl, kpi{}, kpi_n{}, medyan_konum{ust/alt/esit/null}, sparkline[12 ay {ay, adet, tutar_tl}], portfoy_fark_pct, portfoy_farki, diger_roller{rol: n}` |
| `sparkline_aylari` | son 12 ay (YYYY-MM), veri tarihine göre |
| `esikler`, `olasi_tekrar`, `goodhart`, `kisi_izni`, `kilit_notu` | ayarlar · "N olası tekrarlı ad" şeridi · başlık (i) |

**KPI anahtarları**
- Satınalmacı: `dongu_gun` (talep onay tarihi alanı yok → veri yok) · `teklif_kapsam_pct` (≥2 aday teklifli sipariş TL payı;
  teklif bağı = tasarruf bulucu kuralı) · `tasarruf_tl` (tasarruf bulucu formülü) · `tam_teslim_pct` (ortak "Tam teslim":
  OK / durumu bilinen kalem, termine bakmaz) · `kalem_siparis` · `gecikmis_acik_tl` · `sozlesme_pay_pct` (alan yok → veri yok).
- Talepçi: `acil_pct`, `ret_pct`, `ilk_onay_gun` (istenen teslim / talep durumu / talep onay tarihi alanları içe aktarmada yok → `hesaplanmiyor`, ekranda gizli) ·
  `donusum_pct` (aynı firmada talep no → sipariş kalemi; talep başına sayılır, Talepler listesi kalem satırıdır; tesis kısıtında yalnız görünen sipariş sayılır) · `mukerrer` (aynı kişi + aynı ürün `mukerrer_gun` içinde).
- Onaycı: `kuyruk_medyan_gun`, `kuyruk_ort_gun` (kademe süresi) · `yavas_tutar_tl` (kademesi `yavas_gun`'den uzun süren
  onayların sipariş TL'si) · `toplu_onay` (aynı dakikada ≥ `toplu_onay_adet` onay). Onaycı ekip tutarı siparişi bir kez sayar.

## GET /api/ekip/kisi/{kisi_id}?rol=&year=&company_id=&sayfa=1&sayfa_boyu=50
Bilinmeyen / yetki dışı kişi → 200, `bulundu=false` (varlık sızmaz). Sekmeler:
- `ozet{kpi{anahtar: {deger, n, ekip_medyan, benzer_medyan, konum}}, trend[], sparkline_aylari, medyan_cizgisi, hacim_*}`
  — `ekip_trend[{ay, adet, tutar_tl}]` (12 ay kesikli ekip medyanı) aynı eşiğe uyar: `medyan_cizgisi=false` ise hepsi null,
  ayda değeri olan kişi `< ekip_esik` ise o ay null; `ekip_trend_neden` nedeni söyler (null = medyan var).
- `isler{satirlar[{tur: siparis|talep, kimlik, no, tarih, firma_id, tutar_tl, tedarikci, kademe, gun, siparise_donustu}], toplam, sayfa, sayfa_boyu}`
  — `kimlik` mevcut sipariş/talep çekmecesini açar (`/api/icgoru/siparis/{order_id}` vb.).
- `surec{tur: kademe|dongu|istenen_sure, kisi[], ekip[], veri_yok}` — onaycıda kademe başına `{kademe, onay, n, medyan_gun, ortalama_gun}`.
- `portfoy{birim, gruplar[{grup, deger, pay_pct, ekip_pay_pct}], tedarikciler[ilk 10], fark_pct, esik_pct, portfoy_farki, benzer_kisi_sayisi, tanim}`
  — fark = ½ Σ |kişi payı − ekip payı| (ürün grubu); "benzer portföy" = farkı eşiğin altında, yeterli verili kişiler.
- `ad, yazimlar[], roller{rol: n}` (iki rolde kişi bağı).

## GET /api/ekip/onay-zinciri?year=&company_id=
`kademeler[{kademe, onay, n, medyan_gun, ortalama_gun}]` · `en_uzun_kademe` (ortalama) · `uzunluk_dagilimi[{kademe_sayisi, siparis}]` ·
`uctan_uca_medyan_gun, uctan_uca_n` · sayaçlar `ayristirilamadi, negatif_sure, onceki_onaysiz, siparis_tarihsiz, bekleyen_kademe` ·
`uzun_bekleyen_acik{siparis, tutar_tl, gun_esik, tutar_esik_mn_tl, istisna, veri_tarihi}` (istisna = turuncu) · `tanim`.
Zincir kuralı: `||` parça, `N - ad / gg.aa.yyyy ss:dd:nn`; boş ad / 2100+ / 1990 öncesi = onaylanmadı; kademe süresi = bu − önceki
kademe (1. kademede − sipariş tarihi); negatif atlanır ve sayılır. **T31C:** boş ad + GERÇEK tarih de onay sayılmaz (karar: onay kime
yazılacağı bilinmez → bekleyen); kalıba uyan parçanın ardında kalan metin `ayristirilamadi`'ya girer; bugün+1 yıldan sonraki tarih
onay sayılmaz ve 730 günü aşan kademe süresi süreye girmez (`aykiri` sayacı). `yavas_tutar_tl` kişi satırında aynı siparişi bir kez sayar.

## Kişi eşleme (yönetici) — /api/ekip/kisi-esleme
- `GET` → `oneriler[{tur, otomatik, guven, anahtarlar, yazimlar, kayit, neden, belirsiz}]` (tur: ayni_anahtar [bilgi, zaten tek
  kişi] · harf_katlama 0,95 [Yilmaz≡YILMAZ] · duzenleme 0,85 [çift harf] · bas_harf_soyad 0,8 · kisaltma 0,75 [noktalı] · bitisik 0,7;
  `belirsiz=true` → kısa biçim birden çok kişiye uyuyor, güven 0,5). **T31C kuralı:** soyad aynı olmalı; harf DEĞİŞİKLİĞİ
  (AHMET/MEHMET, KAYA/KARA) önerilmez; **geçişli birleştirme yok** — öneri ikilidir ya da tüm çiftleri benzer kümedir. `olasi_tekrar`, `gruplar[{id, kanonik, anahtarlar, yazimlar, zaman,
  kullanici, geri_alindi, geri_alma_zamani, etkilenen_kayit}]`, `kodlar{kod: ad}`, `kisiler[{kisi_id, ad, roller, kayit, iki_rolde}]`.
- `POST {kanonik, yazimlar[]}` → `{grup, etkilenen_kayit}` (birleştir). `POST /{grup_id}/geri-al` → grup (404: yok/zaten geri alındı).
- `POST /kod {kodlar{kod: ad}}` → kullanıcı kodu → ad tablosu (tamamını değiştirir). Hepsi denetim kaydına yazılır.
- Zincirleme (T31C): A→B, sonra B→C birleştirmesi → A da C'ye bağlanır; sonraki grup geri alınınca A yine B'dedir.

## Ayar — /api/ekip/ayar
`GET` (her oturum) → `{ayar, aciklama}` (anlamsız `roller` alanı kaldırıldı); `POST` (yönetici, kısmi) → aynı. Bilinmeyen anahtar / negatif → 422.
Varsayılan: `az_veri_esik 20 · ekip_esik 5 · portfoy_fark_pct 50 · toplu_onay_adet 5 · yavas_gun 7 · yavas_tutar_mn_tl 10 ·
mukerrer_gun 7` (settings `ekip_ayar`; eşleme `ekip_kisi_esleme` — yeni tablo yok).

## Veri alanı
`purchase_orders.buyer` (içe aktarma alanı "Satınalmacı", eşanlamlar eski "satinalmaci" listesi; çok kalemli siparişte en sık
dolu değer). **T31C geri uyum (kayıt değişmez, ALTER/göç yok):** `buyer` boşsa Ekip eski yüklemenin `extra.satinalmaci` değerini
okur (`kapsam.eski_alandan` sayısı); dolu `buyer` her zaman önceliklidir. Zenginleştirme yapıştırmasında "Satınalmacı" başlığı
(ve eski alan adı `satinalmaci`) artık `buyer` sütununa yazılır. Kayıtlı eşleme profili (`import_templates`) ve öğrenilmiş başlıktaki
eski `satinalmaci` alanı OKURKEN `buyer`'a çevrilir (`importer.ALAN_TAKMA`; güncel ad zaten eşliyse o kazanır).

## KARAR — kişi izni kapsamı (karar 2026-10-02)
Kişi izni (`kisi_izinli_roller`) YALNIZ Ekip sayfasının kişi bazlı KPI ve kişi çekmecesi uçlarını kapsar. Sipariş listesi /
çekmecesinde satınalmacı (`buyer`) adı, talep eden ve onay adları gibi, kişi izni olmayan kullanıcıya da GÖSTERİLEBİLİR
(`app/routers/orders.py` sipariş detayı `po.*` — değiştirilmedi). Firma yetkisi her yerde geçerlidir.
