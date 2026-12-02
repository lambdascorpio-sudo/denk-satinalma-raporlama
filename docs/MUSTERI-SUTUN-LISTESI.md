# Denk Dashboard — Müşteriden istenen veri (sütun listesi)
Sürüm 2026-09-28 · 4 dosya · ERP'den Excel/CSV dökümü. Sütun adları ERP'deki gibi kalabilir; eşleme ekranda yapılır.
İşaretler: **Z** = zorunlu (yoksa dosya yüklenmez) · **A** = analiz açar · **B** = dosyaları birbirine bağlar · **Y** = yeni istenen.

## Yazım kuralları (sayıların doğruluğu buna bağlı)
| Kural | Neden |
|---|---|
| **Firma Kodu** her dosyada aynı yazılır (örn. hep `01`, bir yerde `1` değil) | Aynı sipariş no iki firmada olabilir; kayıtlar firma koduyla ayrılır |
| Sipariş / Talep / Teklif / İstek numaraları ERP'den **olduğu gibi** alınır, elle yazılmaz | Numara, dosyaları birbirine bağlayan tek iptir |
| Tedarikçide **Vergi No (VKN/TCKN)** her satırda dolu | Ad yazımı değişse de ("ABC Ltd." / "ABC LTD ŞTİ") aynı tedarikçi tanınır |
| Üründe **Malzeme Kodu** her satırda dolu | Ad yazımı değişse de aynı ürün tanınır; fiyat kıyası doğru olur |
| Tarih tek biçimde (GG.AA.YYYY); boş tarih boş kalır, `01.01.1900` gibi yer tutucu yazılmaz | Yer tutucu tarih ortalama süreleri bozar |
| Tutar yanında **Para Birimi**; döviz satırında **Kur** | TL toplamı kurla çevrilir |

## 1. Siparişler (33 sütun) — satın alma (SA) ve satış (SD) aynı dosya düzeni
| Sütun | | Ne için |
|---|---|---|
| Sipariş No | Z | kayıt kimliği |
| Firma Kodu | Z | kayıt kimliği |
| Tedarikçi Adı | Z | tedarikçi analizleri |
| Malzeme / Hizmet Adı | Z | ürün analizleri |
| VKN / TCKN | A | tedarikçiyi kesin tanıma |
| Malzeme Kodu | A | ürünü kesin tanıma |
| Sipariş Tipi | A | tür dağılımı |
| Talep Tarihi | A | talep → sipariş süresi |
| **Sipariş Tarihi** (siparişin açıldığı belge tarihi; onay tarihinden ayrı) | A · Y | talep → sipariş, sipariş → onay (onay hızı), Süreç çizelgesi |
| Sipariş Onay Tarihi | A | süreç süresi, dönem |
| Miktar · Birim · Birim Fiyat | A | birim fiyat kıyası, pahalı alım |
| Tutar (KDV Hariç) | A | harcama |
| Para Birimi · Kur | A | TL çevrimi |
| Ödeme Şekli · Ödeme Koşulu | A | ödeme vadesi analizi |
| Teslim Durumu · Gelen Miktar · Stok Giriş Tarihi | A | teslim ve açık kalem |
| Fatura Durumu · Fatura Tarihi | A | faturası gelmemiş alım |
| Talepçi Adı · Onay Bilgileri | A | onay uyumu |
| **Söz Verilen Teslim Tarihi** (termin) | A · Y | zamanında teslim oranı, gecikme günü |
| **Fatura Tutarı** | A · Y | sipariş ↔ fatura farkı |
| **Fatura No** | A · Y | fatura eşleşmesi, mükerrer fatura |
| **Sipariş Durumu** (açık / kapandı / iptal) | A · Y | açık kalem ve gecikme sayıları doğru olur |
| **Kapanma / İptal Tarihi** | A · Y | kapanış süresi |
| Talep No · Teklif No (RFQ) · Dahili Sipariş No | B | talep ve teklif dosyasına bağlanır |

## 2. Talepler (10 sütun)
| Sütun | | Ne için |
|---|---|---|
| Talep No · Firma Kodu | Z | kayıt kimliği; siparişe bağlanır |
| Malzeme Kodu · Malzeme Adı | A | talep edilen ürün |
| Miktar · Birim | A | talep miktarı |
| Tarih | A | talep → sipariş süresi |
| Oluşturan · Departman · İstek Tipi | A | talep kaynağı dağılımı |

## 3. Teklifler (12 sütun)
| Sütun | | Ne için |
|---|---|---|
| Dahili Sipariş No · Firma Kodu · Tedarikçi Adı | Z | kayıt kimliği; siparişe bağlanır |
| RFQ / Teklif İsteği No | B | siparişe bağlanır |
| **Tedarikçi VKN** | A · Y | teklif veren tedarikçiyi kesin tanıma |
| **Malzeme Kodu** | A · Y | teklif ↔ ürün fiyat kıyası (bugün adla bağlanıyor) |
| Malzeme Adı | A | ürün |
| Fiyat · Miktar · Birim · Para Birimi | A | tasarruf, en ucuz seçilmedi |
| Teklif Tarihi | A | dönem |

## 4. Borç / Alacak (7 sütun)
| Sütun | | Ne için |
|---|---|---|
| Firma Kodu · Cari Kod · Cari Adı | Z | kayıt kimliği |
| VKN / TCKN | A | tedarikçiye bağlama |
| Borç TL · Alacak TL · Bakiye TL | A | tedarikçi bakiyesi |

## Sonraki adım — varsa ayrıca iste (analiz, veri gelince eklenir)
| Veri | Hangi dosya | Ne açar |
|---|---|---|
| Teklif sonucu (seçildi/reddedildi) + red nedeni | Teklifler | kazanma oranı kesinleşir |
| Sözleşme / çerçeve anlaşma no | Siparişler | sözleşmeli ↔ sözleşmesiz alım |
| Masraf merkezi + bütçe | Siparişler | bütçe tüketimi |
| Satınalmacı | Siparişler | satınalmacı performansı |
| Gerçek ödeme tarihi · cari vade tarihi | Borç / Alacak | ödeme disiplini, borç yaşlandırma |
| Önceki yılların siparişleri | Siparişler | yıl kıyası, trend |
| Proje · Marka · Satır iskontosu · Fatura kuru | Siparişler | proje harcaması, marka kıyası, iskonto, kur farkı |
| Tedarikçi il/ülke · grup şirketi işareti · kategori adları | Siparişler | coğrafi dağılım, grup içi alım |
| İade / kalite red dökümü · stok + tüketim dökümü | yeni dosya | iade oranı, stok kapsama günü |

