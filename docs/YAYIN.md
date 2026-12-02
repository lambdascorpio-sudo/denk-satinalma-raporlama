# Yayın profilleri — programa kim, nereden ulaşır?

Denk Dashboard üç şekilde açılabilir. Hangisinin kullanılacağına **kurulumu yapan yönetici** karar verir.
Seçim tek bir ayardır (`profil`) ve program **yeniden başlatılınca** geçerli olur.

| Profil | Kim ulaşır | Nasıl | Oturum süresi | Taşıdığı risk |
|---|---|---|---|---|
| `yerel` (varsayılan) | Yalnız programın kurulu olduğu bilgisayar | Tarayıcıda `http://127.0.0.1:9000` | 30 gün | En düşük. Bilgisayara oturan herkes panoyu görebilir (ekran kilidi şart). |
| `ozel-ag` | Şirket ağındaki / VPN'e bağlı telefon, tablet, bilgisayar | `http://<bilgisayarın ağ adresi>:9000` | 12 saat | Orta. Aynı ağa giren herkes giriş ekranını görür; VPN'siz şirket Wi-Fi'ında trafik **şifresizdir**. Güvenlik duvarı kuralı (aşağıda) şart. |
| `internet` | Dünyanın her yerinden, şifresini bilen herkes | `https://denk.sirketiniz.com` | 12 saat | En yüksek. Giriş sayfası tüm internete açıktır; sürekli şifre denemesi yapılır. Program şartlar tamamlanmadan bu profilde **açılmaz**. |

Her profilde ortak koruma: 5 hatalı şifre denemesinde o kullanıcı adı o cihazdan, hangi cihazdan gelirse gelsin
toplam 8 hatalı denemede ise her yerden 10 dakika kilitlenir ·
önemli işlemler (giriş, çıkış, şifre değişimi, kullanıcı işlemleri, içe aktarma, geri dönüş, yedek, kategori,
dışa aktarma, profil değişimi) **denetim kaydına** yazılır · tarayıcı güvenlik başlıkları açıktır ·
programın iç yapı sayfası (`/api/docs`) yalnız `yerel`'de açıktır.

Denetim kaydı 365 günden eski ve 200.000 satırı aşan en eski kayıtları kendiliğinden siler. Kayıt yazılamazsa
(disk dolu, veritabanı bozuk) **yönetim işlemleri yapılmaz** (kullanıcı ekleme/silme/rol, içe aktarma, geri dönüş,
yedek, kategori, profil, veri silme) ve ekranda "İşlem YAPILMADI — denetim kaydı yazılamıyor" yazar; giriş, çıkış
ve dışa aktarma çalışmaya devam eder. Bu mesajı görürseniz diskte yer açın / sistem yöneticisine haber verin.

> Not: hatalı deneme sayacı programın belleğinde tutulur. Program yeniden başlatılırsa sayaçlar ve kilitler sıfırlanır.
> Programı her zaman `start.bat` ile başlatın: elle `uvicorn` ile başlatılırsa ve istekler vekil başlığı taşırsa,
> program bu istekleri tek ortak sayaca koyar. Kullanıcı adı başına 8 deneme tavanı her durumda geçerlidir.

---

## Profil nasıl seçilir?

Üç yol var; ilk bulunan geçerlidir:

1. **Ortam değişkeni `DENK_PROFIL`** — BT ekibi sunucu kurulumunda kullanır. Tanımlıysa diğerlerini ezer.
2. **`denk.ini` dosyası** — programın klasöründe. `denk.ini.ornek` dosyasını kopyalayıp adını `denk.ini` yapın.
3. Hiçbiri yoksa **`yerel`**.

Ayar yönetici ekranından da değişir: **Ayarlar › Sistem › Yayın**. Seçim `denk.ini`'ye yazılır ve "yeniden başlatınca
geçerli" denir; `internet` seçimi şartlar tamamlanmadan kaydedilmez ve eksikler madde madde döner. `ozel-ag`'da aynı
bölümde **"Diğer bilgisayarlardan"** satırı, ağdaki cihazların yazacağı adresleri (`http://<bilgisayar-adı>:<kapı>/app`
ve `http://<IPv4>:<kapı>/app`) kopyala düğmesiyle gösterir.

Programı `start.bat` ile açtığınızda siyah pencerede hangi profilin çalıştığı ve hangi adresten ulaşılacağı yazar.
Yazılan profil beklediğiniz değilse pencereyi kapatıp ayarı düzeltin.

---

## Veri klasörü, kapı ve sunucu kipi

`denk.ini`'nin `[program]` bölümü (ikisi de isteğe bağlı):

```
[program]
veri_klasoru = %ProgramData%\Denk Satınalma Raporlama
port = 9000
```

| Ayar | Ne belirler | Öncelik | Yoksa |
|---|---|---|---|
| `veri_klasoru` | Veritabanı (`procurement.db`), `yedekler\`, `yuklemeler\`, `gelen_raporlar\`, `pano_ozet.json`, günlük (`logs\`), geçici yüklemeler (`uploads\`) | ortam değişkeni `DENK_VERI` > `denk.ini` > varsayılan | program klasöründeki `data\` (eski kurulumlar olduğu gibi çalışır; geçici yüklemeler program klasöründeki `uploads\`'ta kalır) |
| `port` | Programın dinlediği kapı | `denk.ini` | `9000` |

`%ProgramData%` gibi ortam değişkenleri açılır; göreli yol program klasörüne göredir. Klasör adı yazılmış ama okunamıyorsa
(bozuk `denk.ini`, tanımsız değişken) program **açılmaz** — boş bir veritabanıyla "veri yok" göstermez.

**Sunucu kipi (pencere yok):** `python -m app.sunucu` profili, bağlanacak adresi ve kapıyı `denk.ini`'den okur, tarayıcı
açmaz, günlüğü veri klasöründe `logs\denk-sunucu.log`'a yazar (5 MB'da döner, 5 eski dosya). Kurulum dosyası bunu Windows
Görev Zamanlayıcı ile "bilgisayar açılınca" başlatır (`pythonw.exe -m app.sunucu`). Kapı doluysa günlüğe Türkçe neden
yazılır ve çıkış kodu 2 olur. Durdurmak: `python -m app.sunucu --durdur` (açık istekler bitince kapanır).
`start.bat` aynı giriş noktasını konsollu (`--konsol`) çalıştırır ve tarayıcıyı açar; `wheels\` klasörü varsa ilk
kurulumu internetsiz yapar.

**Güncelleme öncesi yedek:** program sürümü veritabanını en son açan sürümden farklıysa açılışta, veritabanı
güncellenmeden önce tam yedek alınır (`yedekler\procurement-<tarih>-guncelleme-oncesi-<eski sürüm>.db`). Bu yedeklerin
en yeni 3 tanesi kalır, eskileri yeni yedek alınınca silinir; diğer yedekler bundan etkilenmez. Yedek alınamazsa
program açılmaz, veri değişmez.

## Kurulum dosyası (Windows)

Derleme: `powershell -NoProfile -ExecutionPolicy Bypass -File kurulum\derle.ps1` → `kurulum\cikti\DenkSatinalmaRaporlama-Kurulum-<sürüm>.exe`
(gömülü Python 3.12 + `kurulum\gereksinim-kilit.txt`'teki sabit sürümler + `app\` + `web\dist` + logodan `denk.ico`; Inno Setup 6
gerekir). `requirements.txt` değişince kilit `derle.ps1 -KilitYenile` ile yenilenir: her paket `--hash=sha256:` özetiyle
yazılır, derleme `pip install --require-hashes` ile özeti tutmayan tekerleği reddeder. Pakete `app\`'ten yalnız git'in
izlediği dosyalar girer. Önbellekteki `ISCC.exe` imzası geçerli ve imzalayan Pyrsys B.V. değilse kullanılmaz. `v*` etiketi
itilince `.github/workflows/kurulum.yml` (eylemler commit SHA'sına sabit, Inno Setup 6.7.1, choco deposundaki son sürüm) aynısını derleyip Release'e
ekler. Kurulum imzasızdır, yönetici izni ister.

| Konu | Kurulum ne yapar |
|---|---|
| Yer | Program `C:\Program Files\Denk Satınalma Raporlama`, veri `C:\ProgramData\Denk Satınalma Raporlama` (`denk.ini` `veri_klasoru`) |
| Tek soru | "Programı kim kullanacak?" — *Yalnız bu bilgisayar* → `yerel` · *Ofisteki diğer bilgisayarlar da* → `ozel-ag` |
| İzinler | Veri klasörü: devralma kapalı, sahip Administrators; yalnız SYSTEM ve Administrators tam, LocalService değiştirme — **Users'ın hiç izni yok**. `denk.ini`: SYSTEM/Administrators tam, LocalService değiştirme, Users yalnız okur. Sunucuyu `--durdur` ile yalnız yönetici durdurur. Veri klasörü ilk kurulumda önceden açılmış bir bağlantıysa (junction/sembolik bağ) kurulum durur. `veri_klasoru` ağ yolu (`\\sunucu\...`) ya da ağ sürücüsüyse program açılmaz |
| Güvenlik duvarı | Her kurulumda kural (adı program adı): gelen TCP, yalnız **özel ağ** profili, yalnız programın `pythonw.exe`'si. Yerel kipte sunucu 127.0.0.1'e bağlı olduğundan bir şey açmaz; Ayarlar'dan ofis kipine geçince ek işlem gerekmez |
| Kapı | 9000 boşsa 9000, değilse 9001–9020 arasında ilk boş; `denk.ini` `port`. Hepsi doluysa kurulum dosya yazmadan durur |
| Çalışma | Görev Zamanlayıcı görevi "Denk Satınalma Raporlama": bilgisayar açılınca, LocalService hesabıyla (program klasörüne yazamaz, yalnız veri klasörüne yazar) `python\pythonw.exe -m app.sunucu`; düşerse 1 dk arayla 5 kez yeniden |
| Kısayol | Masaüstü + Başlat menüsü: `http://localhost:<kapı>/app` |
| Güncelleme | Yeni sürümün kurulum dosyası çalıştırılır: sunucu `--durdur` ile kapanır, program dosyaları değişir, `denk.ini` ve veri klasörü korunur, soru sorulmaz |
| Eski veri | Program klasöründe `data\procurement.db` varsa ve veri klasöründe ne `.db` ne `-wal` varsa oraya kopyalanır (önce `.db`, sonra `-wal`/`-shm`; biri başarısızsa hiçbiri bırakılmaz, üzerine yazmaz). `denk.ini`'de `veri_klasoru` olmayan eski kurulumda güncelleme ProgramData yolunu yazar ve veriyi aynı kuralla taşır |
| Kaldırma | Sunucu durur, görev ve güvenlik duvarı kuralı silinir. Veri klasörü varsayılan **korunur** ("Verileriniz de silinsin mi?" — Hayır) |

**IT için sessiz kurulum:** `DenkSatinalmaRaporlama-Kurulum-<sürüm>.exe /VERYSILENT /SUPPRESSMSGBOXES` (yalnız bu
bilgisayar) · ofis kullanımı: sonuna `/KULLANIM=ofis`. Sessiz kaldırmada veri klasörü korunur.
Günlüğü belli bir yere yazdırmak: sonuna `/LOG="C:\Kurulum\denk-kurulum.log"` (yoksa `%TEMP%\Setup Log *.txt`).
Çıkış kodu: `0` tamam · `7` kurulum başlamadan durdu (kapılar dolu, veri klasörü bağlantı, izin verilemedi; neden günlükte)
· `10` kuruldu ama bir adım başarısız (örn. program başlamadı) — neden veri klasöründe `kurulum-hata.txt` ve günlükte.

---

## 1. `yerel` — yalnız bu bilgisayar

| Adım | Ne yapılır | Neden |
|---|---|---|
| 1 | Hiçbir şey. `denk.ini` yoksa zaten `yerel` çalışır. | Varsayılan en güvenli seçenektir. |
| 2 | `start.bat`'a çift tıklayın. Tarayıcı kendiliğinden açılır. | Program yalnız `127.0.0.1` adresini dinler; ağdaki başka cihaz ulaşamaz. |
| 3 | Bilgisayara ekran kilidi / Windows şifresi koyun. | Oturum 30 gün açık kalır; bilgisayara oturan kişi panoyu görür. |

---

## 2. `ozel-ag` — şirket ağı / VPN üzerinden telefon ve tablet

Önerilen yol **Tailscale**'dir: ücretsiz (küçük ekipler için), kurulumu 10 dakika, trafiği uçtan uca şifreler ve
modem/port ayarı gerektirmez. Program internete açılmaz; yalnız Tailscale'e sizin eklediğiniz cihazlar ulaşır.

### 2a. Tailscale ile (önerilen)

| Adım | Ne yapılır | Neden |
|---|---|---|
| 1 | Programın kurulu olduğu bilgisayara `tailscale.com/download` adresinden Tailscale'i kurun ve şirket hesabıyla giriş yapın. | Bilgisayar özel ağa katılır ve `100.x.y.z` şeklinde sabit bir adres alır. |
| 2 | Telefona/tablete App Store veya Google Play'den **Tailscale** uygulamasını kurun, **aynı hesapla** giriş yapın, bağlantıyı açın. | Telefon aynı özel ağa katılır. Bağlantı kapalıyken telefon programa ulaşamaz. |
| 3 | `denk.ini` içinde `profil = ozel-ag` yazın ve programı yeniden başlatın. | Program artık yalnız bu bilgisayardan değil, ağdan gelen bağlantıları da kabul eder. |
| 4 | Güvenlik duvarında 9000 numaralı kapıyı **yalnız Tailscale adreslerine** açın. Yönetici PowerShell'de: `New-NetFirewallRule -DisplayName "Denk Dashboard (Tailscale)" -Direction Inbound -Protocol TCP -LocalPort 9000 -RemoteAddress 100.64.0.0/10 -Action Allow` | Program ağa açıldığında şirket Wi-Fi'ındaki misafir cihazlar da ulaşabilir; bu kural yalnız VPN'dekilere izin verir. |
| 5 | `start.bat` penceresinde yazan `http://100.x.y.z:9000/` adresini telefonun tarayıcısına yazın, ana ekrana ekleyin. | Adres değişmez; kısayol bir kez kurulur. |
| 6 | Tailscale yönetim panelinde ayrılan çalışanın cihazını silin. | Şifre bilinse bile cihaz ağdan çıkınca programa ulaşamaz. |

### 2b. Alternatif: WireGuard ya da şirketin mevcut VPN'i

| Adım | Ne yapılır | Neden |
|---|---|---|
| 1 | BT ekibinden telefon/tablet için VPN profili isteyin (WireGuard, FortiClient, OpenVPN vb.). | Şirketin zaten bir VPN'i varsa ikinci bir sistem kurmaya gerek yok. |
| 2 | Adım 3'teki gibi `profil = ozel-ag` yapıp yeniden başlatın. | — |
| 3 | Güvenlik duvarı kuralında `-RemoteAddress` değerine VPN'in adres aralığını yazın (BT ekibi söyler). | Yalnız VPN'den gelenler ulaşsın. |

> Uyarı: VPN kullanmadan yalnız şirket Wi-Fi'ı üzerinden bağlanmak da çalışır ama trafik **şifresizdir**
> (şifreler ağda okunabilir). Bu durumda en azından güvenlik duvarı kuralını şirket ağ aralığıyla sınırlayın.

---

## 3. `internet` — ters vekil arkasında HTTPS

Program internete **doğrudan** açılmaz. Önüne bir "ters vekil" (reverse proxy) konur: internetten gelen bağlantıyı
HTTPS (kilitli bağlantı) ile karşılar, şifreli trafiği çözüp programa iletir. Önerilen: **Caddy** — HTTPS sertifikasını
kendisi alır ve yeniler.

### Program hangi şartlarda açılır?

`internet` profilinde aşağıdakilerden biri eksikse program **başlamaz** ve siyah pencerede eksikleri Türkçe listeler:

| Şart | Nasıl sağlanır | Neden |
|---|---|---|
| Güvenli çerez | `denk.ini`: `guvenli_cerez = evet` (ya da ortam değişkeni `SECURE_COOKIES=1`) | Oturum bilgisi yalnız şifreli bağlantıda gider. |
| İzinli alan adları | `denk.ini`: `izinli_alanlar = denk.sirketiniz.com` (birden fazla alt alan için `*.sirketiniz.com`; `*` ya da `*.com` kabul edilmez) | Program yalnız kendi adresiyle gelen isteklere cevap verir. |
| Güvenilen vekil | `denk.ini`: `guvenilen_vekil = 127.0.0.1` (Caddy aynı bilgisayardaysa; IP ya da dar ağ — `/8`'den geniş ya da "herkes"i kapsayan liste kabul edilmez) | "Bu istek HTTPS'ten geldi / gerçek IP şu" bilgisine yalnız Caddy'den gelirse inanılır; saldırgan taklit edemez. |
| Varsayılan şifreli hesap yok | Tüm hesapların şifresi `admin123`'ten farklı olmalı (pasif hesaplar dahil) | İnternette ilk denenen şifre budur. |
| HSTS başlığı | Otomatik | Tarayıcı bu adrese bir daha hiç şifresiz bağlanmaz. |
| `/api/docs` kapalı | Otomatik (`ozel-ag`'da da kapalı) | Programın iç yapısı dışarıya gösterilmez. |

Önemli: ilk kurulumda program `admin / admin123` hesabı oluşturur. Bu yüzden önce **`yerel` profilde** açıp
şifreyi değiştirin, sonra `internet`'e geçin.

### Adımlar

| Adım | Ne yapılır | Neden |
|---|---|---|
| 1 | Alan adı sağlayıcınızda (ör. `sirketiniz.com`'u aldığınız yer) `denk` adlı bir **A kaydı** açın ve şirketin sabit dış IP'sini yazın. | `denk.sirketiniz.com` adresi sizin sunucunuzu göstersin. Sabit IP yoksa BT ekibi/internet sağlayıcısıyla konuşun. |
| 2 | Modemde/güvenlik duvarında dışarıdan gelen **80 ve 443** kapılarını bu bilgisayara yönlendirin. **9000'i yönlendirmeyin.** | 443 HTTPS içindir, 80 yalnız sertifika alımı ve HTTPS'e yönlendirme için. Program kapısı (9000) dışarıya kapalı kalır. |
| 3 | Ek önlem olarak 9000'i dışarıya kapatın. Yönetici PowerShell'de: `New-NetFirewallRule -DisplayName "Denk 9000 disari kapali" -Direction Inbound -Protocol TCP -LocalPort 9000 -Action Block` | `internet` profilinde program zaten yalnız `127.0.0.1`'i dinler (yalnız aynı bilgisayardaki Caddy ulaşır); kural, ayar yanlışlıkla değişirse ikinci kilittir. |
| 4 | `caddyserver.com/download` adresinden Caddy'yi indirin, program klasörünün yanına `Caddyfile` adlı dosya açıp aşağıdaki örneği yazın. | Caddy HTTPS'i karşılar, sertifikayı otomatik alır. |
| 5 | Caddy'yi Windows hizmeti olarak kurun (BT ekibi; ör. `nssm` ya da `sc create`). | Bilgisayar yeniden açılınca Caddy de açılsın. |
| 6 | `denk.ini`'yi doldurun (aşağıdaki örnek) ve programı yeniden başlatın. Pencerede eksik yazıyorsa tamamlayın. | Program şartları kendisi denetler. |
| 7 | Telefondan (Wi-Fi kapalı, mobil veriyle) `https://denk.sirketiniz.com` adresini açın; adres çubuğunda kilit simgesini görün. | Dışarıdan erişimin gerçekten HTTPS ile çalıştığını doğrular. |
| 8 | Denetim kaydını (`/api/settings/denetim`; ekranı yeni arayüze eklenecek) haftada bir gözden geçirin; tanımadığınız IP'lerden başarısız giriş yağmuru varsa BT ekibine haber verin. | İnternete açık girişe sürekli deneme yapılır; kayıt bunu görünür kılar. |

**Caddyfile örneği** (Caddy ile program aynı bilgisayarda):

```
denk.sirketiniz.com {
    encode gzip
    reverse_proxy 127.0.0.1:9000
}
```

Program yanıtlarını kendisi gzip ile sıkıştırır (şirket ağında da geçerli): `encode gzip` satırı zararsızdır,
zaten sıkışmış yanıtı Caddy ikinci kez sıkıştırmaz.

Caddy, programa `X-Forwarded-For` (gerçek ziyaretçi IP'si) ve `X-Forwarded-Proto: https` bilgilerini kendiliğinden
iletir; program bunlara yalnız `guvenilen_vekil` adresinden geldiği için inanır.

**denk.ini örneği** (internet):

```
[yayin]
profil = internet
izinli_alanlar = denk.sirketiniz.com
guvenilen_vekil = 127.0.0.1
guvenli_cerez = evet
```

**Caddy başka bir bilgisayardaysa** (önerilmez) üç şey değişir:
1. `denk.ini`'ye `bagla = 0.0.0.0` ekleyin — program ağdan gelen bağlantıyı kabul etsin. Program açılırken
   "UYARI: internet profili 0.0.0.0 adresini dinliyor" yazar; bu beklenen uyarıdır.
2. `guvenilen_vekil` Caddy bilgisayarının iç IP'si olur.
3. 3. adımdaki kural yerine 9000'i **yalnız Caddy'nin IP'sine** açan kural yazın
   (`-RemoteAddress <caddy-ip> -Action Allow`); aksi hâlde şirket ağındaki herkes programa şifresiz bağlantıyla ulaşır.

---

## Sık sorulanlar

- **Profili değiştirdim ama bir şey olmadı.** Program yeniden başlatılmadı ya da `DENK_PROFIL` ortam değişkeni
  tanımlı (o, dosyayı ezer). `start.bat` penceresi profilin nereden okunduğunu (`kaynak`) yazar.
- **`internet`'e geçtim, program açılmıyor.** Siyah pencerede "İNTERNET PROFİLİ BAŞLATILMADI" altında eksikler yazar.
  Hepsini tamamlayın.
- **Telefonda sık sık tekrar giriş istiyor.** `ozel-ag` ve `internet`'te oturum 12 saattir; bilinçli bir güvenlik
  tercihidir (telefon kaybolursa açık oturum en geç 12 saat sonra kapanır).
- **Kilitlendim.** 10 dakika bekleyin ya da programı yeniden başlatın (sayaçlar sıfırlanır).
