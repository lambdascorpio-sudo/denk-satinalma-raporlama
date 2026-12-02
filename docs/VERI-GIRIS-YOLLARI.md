# Veri giriş yolları — değerlendirme (2026-09-25)
Hepsi AYNI hattan akar: kaynak → sütun eşleme → ara tablo + kalite raporu → "Önce dene" → yedek → uygula.
Kural: yeni yol yeni doğrulama kuralı İCAT ETMEZ; hattın kalite raporu, yedeği ve denetim kaydı her yolda aynen çalışır.

| # | Yol | Gerçek hayatta | Değer | Emek | Risk | Öneri |
|---|---|---|---|---|---|---|
| 1 | **Panodan yapıştır (Ctrl+V)** — Excel'de hücreleri/sütunları seç, kopyala, sihirbaza yapıştır | dosya kaydetmeden 10 saniyede içeri alma | yüksek | düşük (Excel panoya sekmeyle ayrılmış metin koyar) | düşük | **ilk** |
| 2 | **Zenginleştirme yapıştırması** — yalnız 2+ sütun: bir anahtar (malzeme kodu / VKN / sipariş no) + eklenecek bilgi (malzeme grubu, marka, proje) | "ERP'den malzeme grubunu çekemiyorum" → malzeme listesini kopyala-yapıştır, 4.128 ürünün kategorisi dolar | **çok yüksek** — evrensel sütunlarla birleşince eksik her alanı kullanıcı tamamlar | orta (anahtar eşleşme raporu: eşleşen / eşleşmeyen / çakışan) | orta (yanlış anahtar = yanlış veri → "Önce dene" zorunlu) | **ilk** |
| 3 | Dosya sürükle-bırak (xlsx/csv) | bugünkü yol | var | — | — | var; çok sayfalı Excel eklenecek (tasarımda) |
| 4 | **İzlenen klasör** — ERP her gece dökümü ortak klasöre bırakır, program kendisi alır | elle hiç dokunmadan her sabah güncel veri | yüksek | orta | orta (bozuk dosya → yalnız "Önce dene" sonucu rapor; otomatik uygulama kalite eşiği geçerse) | sonra |
| 5 | **ERP bağlantısı (SQL salt-okur)** | Canias/Logo/Mikro'dan zamanlanmış çekim | en yüksek | yüksek | yüksek (bağlantı sırrı) | son aşama (araştırma hazır) |
| 6 | **E-posta kutusu** — dökümü bir adrese e-postayla gönder | ERP'nin "raporu e-postayla gönder" özelliği varsa sıfır kurulum | orta | orta-yüksek (posta sunucusu) | yüksek (dışarıdan gelen ek) | yerel profilde YOK; sonra değerlendirilir |
| 7 | **Elle tek kayıt formu** — ERP dışı küçük alım, düzeltme | nakit alımlar, sözleşmeler | düşük-orta | düşük | orta ("veriyi değiştirme" kapısı açılır; denetim kaydı şart) | ihtiyaç doğarsa |
| 8 | **API ile gönderme (push)** — başka iç sistem veri yollar | ileride başka Denk panosu / portal | orta | orta | yüksek (kimlik) | internet/özel ağ profilinde, sonra |
| 9 | Şablon indir-doldur-yükle | ERP'si olmayan şirket | orta | var (şablon ucu mevcut) | düşük | var |
| 10 | Fotoğraf/PDF'ten okuma (fatura, irsaliye) | sahadan telefonla | merak uyandırır | yüksek | yüksek (okuma hatası sessiz yalan olur) | şimdilik HAYIR — kırmızı çizgi 1 riski |

## 1 + 2 nasıl çalışır (öneri)
- Sihirbazın ilk adımı: "Dosya bırak" yanında "**Yapıştır**" alanı. Yapıştırılan ilk satır başlıksa tanınır; değilse kullanıcı sütun adlarını seçer.
- Program yapıştırılanın türünü önerir: **tam kayıt** (sipariş/teklif satırları) mı, **zenginleştirme** (anahtar + bilgi) mi.
- Zenginleştirmede "Önce dene" şunu gösterir: 4.128 üründen 3.950'si eşleşti · 178 eşleşmedi (liste) · 12'sinde mevcut değerle çakışıyor (eski → yeni) · hangi analizleri açacağı ("Malzeme grubu → akış haritası orta sütunu açılır").
- Yapıştırılan veri de yedek alınarak, denetim kaydıyla uygulanır; kaynak türü "pano" olarak yükleme kaydına düşer.
- Tasarım: sihirbazda yapıştır alanı çizili.
