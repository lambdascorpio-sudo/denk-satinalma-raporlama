# Denk Satınalma Raporlama

ERP'nizden aldığınız satınalma dökümlerini (Excel ya da CSV) tek yerde toplayıp anlaşılır raporlara çeviren,
kendi bilgisayarınızda çalışan ücretsiz bir program. Sipariş, talep, teklif ve fatura verisinden tedarikçi,
ürün, fiyat, teslim süresi ve tasarruf raporları çıkarır.

**Neler yapıyor**

- Teklifsiz sipariş, bölünmüş alım, mükerrer fatura, fiyat ve kur sapması gibi 19 kontrolü otomatik yapıyor.
- Tedarikçi, ürün ve teklif mukayesesi tek ekranda.
- Tedarikçinin karnesi, fiyat geçmişi ve açık siparişleri aynı yerde.
- Fiyat, vade, teslim ve harcama analizleri çıkarıyor.
- 53 hazır raporu; dün, geçen hafta, geçen ay ya da bu çeyrek gibi dönemlerle, istediğin gün ve saatte ekibin
  önüne düşürüyor.

İnternet gerekmez; verileriniz kendi bilgisayarınızda kalır. Telefon ve tablette de çalışır (ofis kullanımında).
Geliştiren: Sercan Başar · Sürüm 1.0.0

| | |
|---|---|
| ![Harcama özeti ve paranın yolu](docs/ekran/ekran-01.png) | ![Gözden kaçan kontroller](docs/ekran/ekran-02.png) |
| ![Kaydın arkası](docs/ekran/ekran-03.png) | ![Analizler](docs/ekran/ekran-04.png) |

## Kurulum (Windows 10 / 11, 64 bit)

1. Bu sayfanın **Releases** (Sürümler) bölümünden `DenkSatinalmaRaporlama-Kurulum-<sürüm>.exe` dosyasını indirin.
2. Dosyayı çalıştırın. Program yönetici izni ister. Kurulum dosyası imzasız olduğu için Windows bir uyarı
   gösterebilir.
3. Kurulum tek soru sorar: **"Programı kim kullanacak?"**
   - *Yalnız bu bilgisayar* — önerilen; programa yalnız kurulduğu bilgisayardan girilir.
   - *Ofisteki diğer bilgisayarlar da* — şirket ağındaki bilgisayar, telefon ve tabletler de girebilir.
4. Gerisi "İleri, İleri". Son ekrandan programı açabilirsiniz; masaüstüne ve Başlat menüsüne kısayol konur.

Program bilgisayar her açıldığında arka planda kendiliğinden başlar. Tarayıcıda `http://localhost:9000/app`
adresinden açılır (9000 doluysa kurulum 9001–9020 arasında ilk boş kapıyı seçer; kısayol doğru adresi açar).

Bilgisayarınızda bir yapay zekâ kodlama ajanı (yardımcısı) varsa, bu deponun bağlantısını ona verip kurulumu
yaptırabilirsiniz; ajan için yönerge `AGENTS.md` dosyasındadır.

## İlk açılış

Program ilk kez **kurulduğu bilgisayarda** açıldığında yönetici hesabınızı oluşturursunuz (kullanıcı adı ve
şifre). Sonra iki yoldan birini seçersiniz:

- **Örnek veriyle başla** — uydurma bir şirketin verisiyle bütün ekranları hemen görürsünüz. Ekranın üstündeki
  şeritten "Örnek veriyi sil" ile istediğiniz an silinir; kendi verinize dokunmaz.
- **Kendi verimi yükle** — "İçeri aktar" ekranına gidersiniz.

## Kendi verinizi yükleme

1. ERP'nizden sipariş (isterseniz talep, teklif, fatura) dökümünü Excel ya da CSV olarak alın.
2. **İçeri aktar** ekranına dosyayı bırakın. Program sütunları tanır; tanımadığı sütunu siz eşlersiniz.
   Eşlenmeyen sütun da kaybolmaz, saklanır.
3. "Önce dene" ile sonucu görün, sonra uygulayın. Her yüklemeden önce yedek alınır.

Bir rapor için gereken sütun dökümünüzde yoksa o rapor kapanır ve hangi sütunu yüklemeniz gerektiğini söyler.

## Ofisteki diğer cihazlardan kullanma

Kurulumda *Ofisteki diğer bilgisayarlar da* seçildiyse, diğer cihazların yazacağı adres ilk açılış ekranında ve
**Ayarlar › Sistem › Yayın** bölümünde "Kopyala" düğmesiyle gösterilir. Seçimi sonradan da aynı yerden
değiştirebilirsiniz (program yeniden başlayınca geçerli olur). Şirket dışından erişim ve ayrıntılar:
`docs/YAYIN.md`.

Ofis kullanımında bağlantı şifrelenmez (HTTP). Yalnız güvendiğiniz şirket ağında kullanın; misafir ya da
herkese açık Wi-Fi ağında açmayın.

## Güncelleme

Yeni sürümün kurulum dosyasını çalıştırın. Soru sorulmaz; ayarlarınız ve verileriniz korunur. Güncellemeden önce
veritabanının yedeği kendiliğinden alınır.

## Kaldırma

Windows Ayarlar › Uygulamalar'dan **Denk Satınalma Raporlama**'yı kaldırın. "Verileriniz de silinsin mi?" sorusunda
varsayılan cevap *Hayır*'dır; verileriniz saklanır.

## Program ve veriler nerede?

| Ne | Yer |
|---|---|
| Program | `C:\Program Files\Denk Satınalma Raporlama` |
| Veriler (veritabanı, yedekler, yüklemeler, günlük) | `C:\ProgramData\Denk Satınalma Raporlama` |
| Ayar dosyası (`denk.ini`: kullanım, veri klasörü, kapı) | program klasöründe |

## BT ekibi için: sessiz kurulum

```
DenkSatinalmaRaporlama-Kurulum-<sürüm>.exe /VERYSILENT /SUPPRESSMSGBOXES
```

- Ofis kullanımı: sonuna `/KULLANIM=ofis` ekleyin (yoksa yalnız bu bilgisayar).
- Günlük dosyası: sonuna `/LOG="C:\Kurulum\denk-kurulum.log"` (yoksa `%TEMP%\Setup Log *.txt`).
- Çıkış kodu: `0` tamam · `7` kurulum başlamadan durdu (kapılar dolu, veri klasörü bir bağlantı, izin
  verilemedi; neden günlükte) · `10` kuruldu ama bir adım başarısız (neden veri klasöründe `kurulum-hata.txt`).
- Sessiz kaldırmada veri klasörü korunur.

## Koddan derleme

Gerekenler: Windows, Inno Setup 6, Python 3.12, Node.js (npm).

```
powershell -NoProfile -ExecutionPolicy Bypass -File kurulum\derle.ps1 -WebDerle
```

Çıktı: `kurulum\cikti\DenkSatinalmaRaporlama-Kurulum-<sürüm>.exe`. Depoya `v` ile başlayan bir sürüm etiketi
itildiğinde aynı derleme GitHub Actions'ta (otomatik derleme) yapılır ve Releases'e eklenir. Ayrıntı:
`docs/YAYIN.md` › Kurulum dosyası.

## Lisans

PolyForm Internal Use License 1.0.0 — `LICENSE`. Kısaca: kendi şirketinizde ücretsiz kurup kullanabilir,
ihtiyacınıza göre değiştirebilirsiniz. Satmak, başka birine dağıtmak, adını değiştirip yayımlamak ya da başkalarına
ücretli/ücretsiz hizmet olarak sunmak yasaktır. "Denk" adı ve logosu lisansa dahil değildir (`NOTICE`).
