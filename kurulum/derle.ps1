<#
  Denk Satınalma Raporlama — Windows kurulum dosyası derleyici (Tur 94-D)

  powershell -NoProfile -ExecutionPolicy Bypass -File kurulum\derle.ps1 [-Iscc <ISCC.exe>] [-Python <python.exe>] [-WebDerle] [-KilitYenile]

  1) kurulum\cikti\ silinir; kurulum\cikti\paket\ kurulur: gömülü Python 3.12 (python.org, SHA256 denetimli) +
     çevrimdışı bağımlılıklar (kurulum\gereksinim-kilit.txt, --require-hashes; test bağımlılıkları yok) + app\ (yalnız
     'git ls-files app': izlenmeyen dosya girmez) + web\dist + denk.ini.ornek + SURUM.txt + denk.ico
     (web\public\icon-512.png'den 16/32/48/256; derleme Python'u + Pillow, pakete Pillow girmez)
  -KilitYenile: requirements.txt'in tüm bağımlılıkları (dolaylılar dahil) boş bir klasöre win_amd64/cp312 tekerleği olarak
     indirilir; kilit her tekerlek için 'ad==sürüm --hash=sha256:<özet>' satırıyla yeniden yazılır.
     requirements.txt değişince bir kez çalıştırın; kilit depoya girer.
  Önbellekteki ISCC.exe yalnız Authenticode imzası geçerli ve imzalayan Pyrsys B.V. ise kullanılır.
  2) ISCC kurulum\denk.iss → kurulum\cikti\DenkSatinalmaRaporlama-Kurulum-<SURUM>.exe (uyarı varsa derleme başarısız)
  Ad, sürüm, yayıncı app\surum.py'den okunur. İndirilenler kurulum\onbellek\ altında kalır (depoya girmez).
#>
param(
    [string]$Iscc = '',
    [string]$Python = '',
    [switch]$WebDerle,
    [switch]$KilitYenile
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2

$PyVersion = '3.12.10'
$PyZipAdi = "python-$PyVersion-embed-amd64.zip"
$PyZipUrl = "https://www.python.org/ftp/python/$PyVersion/$PyZipAdi"
# python.org'un yayımladığı SPDX belgesindeki SHA256 (sürüm sayfasındaki MD5 fe8ef205f2e9c3ba44d0cf9954e1abd3 ile de tutar)
$PyZipSha256 = '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3'
$PyPth = 'python312._pth'

$Burasi = $PSScriptRoot
$Kok = Split-Path $Burasi -Parent
$Onbellek = Join-Path $Burasi 'onbellek'
$Cikti = Join-Path $Burasi 'cikti'
$Paket = Join-Path $Cikti 'paket'

function Adim([string]$m) { Write-Host "== $m" }
function Dur([string]$m) { Write-Host "HATA: $m"; exit 1 }

# Yerel program; çıkış kodu 0 değilse dur. (PS 5.1: yerel stderr'i hata kaydına çevirmesin diye EAP geçici Continue)
function Yerel([string]$Exe, [string[]]$Argv) {
    $onceki = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & $Exe @Argv
    $kod = $LASTEXITCODE
    $ErrorActionPreference = $onceki
    if ($kod -ne 0) { Dur "$Exe çıkış kodu $kod" }
}

function Kopyala([string]$Kaynak, [string]$Hedef) {
    $onceki = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & robocopy $Kaynak $Hedef /E /XD __pycache__ /XF *.pyc *.pyo *.db *.db-wal *.db-shm /NFL /NDL /NJH /NJS /NP | Out-Null
    $kod = $LASTEXITCODE
    $ErrorActionPreference = $onceki
    if ($kod -ge 8) { Dur "kopyalanamadı: $Kaynak (robocopy $kod)" }
}

# ── Sürüm bilgisi (tek kaynak: app\surum.py) ───────────────────────────────────
$surumPy = [IO.File]::ReadAllText((Join-Path $Kok 'app\surum.py'), [Text.Encoding]::UTF8)
function SurumDegeri([string]$Ad) {
    $m = [regex]::Match($surumPy, "(?m)^$Ad\s*=\s*""([^""]+)""")
    if (-not $m.Success) { Dur "app\surum.py içinde $Ad bulunamadı" }
    return $m.Groups[1].Value
}
$Surum = SurumDegeri 'SURUM'
$UrunAdi = SurumDegeri 'URUN_ADI'
$Yayinci = SurumDegeri 'GELISTIREN'
Adim "$UrunAdi $Surum ($Yayinci)"

# ── Araçlar ───────────────────────────────────────────────────────────────────
if (-not $Iscc) {
    $adaylar = @(
        (Join-Path $Onbellek 'innosetup\ISCC.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
        (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe')
    )
    foreach ($a in $adaylar) {
        if (-not (Test-Path $a)) { continue }
        if ($a -eq $adaylar[0]) {
            $imza = Get-AuthenticodeSignature -FilePath $a
            $imzalayan = if ($imza.SignerCertificate) { $imza.SignerCertificate.Subject } else { '' }
            if ($imza.Status -ne 'Valid' -or $imzalayan -notmatch '(^|,\s*)CN=Pyrsys B\.V\.(,|$)') {
                Write-Host "UYARI: önbellekteki ISCC.exe kullanılmadı (imza: $($imza.Status), imzalayan: '$imzalayan')"
                continue
            }
        }
        $Iscc = $a; break
    }
    if (-not $Iscc) { $k = Get-Command iscc.exe -ErrorAction SilentlyContinue; if ($k) { $Iscc = $k.Source } }
    if (-not $Iscc) { Dur 'Inno Setup 6 (ISCC.exe) bulunamadı: https://jrsoftware.org/isdl.php ya da -Iscc <yol>' }
}
if (-not $Python) {
    $onceki = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    if (Get-Command py.exe -ErrorAction SilentlyContinue) { $Python = (& py.exe -3.12 -c 'import sys;print(sys.executable)' 2>$null) }
    $ErrorActionPreference = $onceki
    if (-not $Python) { $k = Get-Command python.exe -ErrorAction SilentlyContinue; if ($k) { $Python = $k.Source } }
    if (-not $Python) { Dur 'Derleme için Python 3.12 (pip ile) bulunamadı: -Python <python.exe>' }
}
Adim "ISCC: $Iscc"
Adim "Python (bağımlılık indirme): $Python"

# ── Gömülebilir Python (python.org) ──────────────────────────────────────────
$pyOnbellek = Join-Path $Onbellek 'python'
New-Item -ItemType Directory -Force $pyOnbellek | Out-Null
$pyZip = Join-Path $pyOnbellek $PyZipAdi
if (-not (Test-Path $pyZip)) {
    Adim "indiriliyor: $PyZipUrl"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -UseBasicParsing -Uri $PyZipUrl -OutFile $pyZip
}
$ozet = (Get-FileHash $pyZip -Algorithm SHA256).Hash.ToLower()
if ($ozet -ne $PyZipSha256) {
    Remove-Item -Force $pyZip
    Dur "$PyZipAdi SHA256 tutmadı ($ozet); dosya silindi, yeniden çalıştırın"
}

# ── Temiz paket ───────────────────────────────────────────────────────────────
if (Test-Path $Cikti) { Remove-Item -Recurse -Force $Cikti }
New-Item -ItemType Directory -Force $Paket | Out-Null
$pyHedef = Join-Path $Paket 'python'
$site = Join-Path $pyHedef 'Lib\site-packages'
Adim 'gömülü Python açılıyor'
Expand-Archive -Path $pyZip -DestinationPath $pyHedef
New-Item -ItemType Directory -Force $site | Out-Null
# import site açık; Lib\site-packages bağımlılıklar; '..' program klasörü (app paketi, çalışma dizininden bağımsız)
[IO.File]::WriteAllLines((Join-Path $pyHedef $PyPth), [string[]]@('python312.zip', '.', 'Lib\site-packages', '..', 'import site'))

# ── Bağımlılıklar (çevrimdışı tekerlek önbelleği → site-packages) ───────────────
$tekerlek = Join-Path $Onbellek 'tekerlekler-cp312-win_amd64'
New-Item -ItemType Directory -Force $tekerlek | Out-Null
$gereksinim = Join-Path $Burasi 'gereksinim-kilit.txt'
$platform = @('--only-binary=:all:', '--platform', 'win_amd64', '--python-version', '3.12', '--implementation', 'cp',
    '--abi', 'cp312')
if ($KilitYenile) {
    $kilitIndir = Join-Path $Onbellek 'kilit-indir'
    if (Test-Path $kilitIndir) { Remove-Item -Recurse -Force $kilitIndir }
    New-Item -ItemType Directory -Force $kilitIndir | Out-Null
    Adim 'kilit yenileniyor: requirements.txt → boş klasöre tekerlekler (win_amd64, cp312)'
    Yerel $Python (@('-m', 'pip', 'download', '--disable-pip-version-check', '-q', '--no-cache-dir', '-d', $kilitIndir,
        '-r', (Join-Path $Kok 'requirements.txt')) + $platform)
    $satirlar = @{}
    foreach ($w in Get-ChildItem -LiteralPath $kilitIndir -File) {
        if ($w.Extension -ne '.whl') { Dur "tekerlek olmayan dosya indirildi: $($w.Name)" }
        $parca = $w.BaseName.Split('-')
        $ad = ($parca[0] -replace '[-_.]+', '-').ToLower()
        if ($satirlar.ContainsKey($ad)) { Dur "aynı paketin iki tekerleği indirildi: $ad" }
        $ozetW = (Get-FileHash -LiteralPath $w.FullName -Algorithm SHA256).Hash.ToLower()
        $satirlar[$ad] = "$ad==$($parca[1]) --hash=sha256:$ozetW"
    }
    if ($satirlar.Count -eq 0) { Dur 'kilit yenilenemedi: tekerlek indirilmedi' }
    $kilit = @('# Kurulum dosyasının bağımlılık kilidi (Tur 94-D) — ELLE DÜZENLEMEYİN.',
        '# Kaynak: requirements.txt; yenileme: kurulum\derle.ps1 -KilitYenile (win_amd64/cp312 tekerlekleri + SHA256).') +
        @($satirlar.Keys | Sort-Object | ForEach-Object { $satirlar[$_] })
    [IO.File]::WriteAllLines($gereksinim, [string[]]$kilit)
    Remove-Item -Recurse -Force $kilitIndir
}
if (-not (Test-Path $gereksinim)) { Dur 'kurulum\gereksinim-kilit.txt yok: -KilitYenile ile üretin' }
if (-not (Select-String -LiteralPath $gereksinim -Pattern '--hash=sha256:' -SimpleMatch -Quiet)) {
    Dur 'kurulum\gereksinim-kilit.txt özet (--hash) içermiyor: -KilitYenile ile üretin'
}
Adim 'bağımlılıklar indiriliyor (gereksinim-kilit.txt, özet denetimli)'
Yerel $Python (@('-m', 'pip', 'download', '--disable-pip-version-check', '-q', '--require-hashes', '--no-deps',
        '-d', $tekerlek, '-r', $gereksinim) + $platform)
Adim 'bağımlılıklar pakete kuruluyor'
Yerel $Python (@('-m', 'pip', 'install', '--disable-pip-version-check', '-q', '--require-hashes', '--no-deps',
        '--no-index', '--find-links', $tekerlek, '--target', $site, '--no-compile', '-r', $gereksinim) + $platform)
foreach ($fazla in @('bin', 'Scripts')) { $y = Join-Path $site $fazla; if (Test-Path $y) { Remove-Item -Recurse -Force $y } }
Get-ChildItem -Path $site -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force

# ── Arayüz ────────────────────────────────────────────────────────────────────
$web = Join-Path $Kok 'web'
$dist = Join-Path $web 'dist'
if ($WebDerle -or -not (Test-Path (Join-Path $dist 'index.html'))) {
    if (-not (Test-Path (Join-Path $web 'node_modules'))) { Adim 'npm ci'; Yerel 'npm.cmd' @('--prefix', $web, 'ci') }
    Adim 'arayüz derleniyor (npm run build)'
    Yerel 'npm.cmd' @('--prefix', $web, 'run', 'build')
}
if (-not (Test-Path (Join-Path $dist 'index.html'))) { Dur 'web\dist\index.html yok' }

# ── Program dosyaları ─────────────────────────────────────────────────────────
Adim 'program dosyaları kopyalanıyor'
# app\: yalnız git'in izlediği dosyalar (çalışma ağacındaki hali; izlenmeyen yerel dosya pakete girmez)
$onceki = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
$oncekiKod = [Console]::OutputEncoding
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }
$izlenen = @(& git -C $Kok -c core.quotepath=off ls-files -- app)
$kod = $LASTEXITCODE
try { [Console]::OutputEncoding = $oncekiKod } catch { }
$ErrorActionPreference = $onceki
if ($kod -ne 0 -or $izlenen.Count -eq 0) { Dur "git ls-files app başarısız (çıkış $kod)" }
foreach ($r in $izlenen) {
    if ($r -match '(^|/)__pycache__/|\.(pyc|pyo|db|db-wal|db-shm)$') { continue }
    $kaynak = Join-Path $Kok $r
    if (-not (Test-Path -LiteralPath $kaynak -PathType Leaf)) { Dur "izlenen dosya çalışma ağacında yok: $r" }
    $hedef = Join-Path $Paket $r
    New-Item -ItemType Directory -Force (Split-Path $hedef -Parent) | Out-Null
    Copy-Item -LiteralPath $kaynak -Destination $hedef
}
Kopyala $dist (Join-Path $Paket 'web\dist')
Copy-Item (Join-Path $Kok 'denk.ini.ornek') $Paket

# ── İkon: logo PNG → çok boyutlu .ico (kurulum, kaldırma, kısayollar) ──────────
$logo = Join-Path $web 'public\icon-512.png'
$ikon = Join-Path $Paket 'denk.ico'
$onceki = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
& $Python -c 'import PIL' 2>$null
$pillowVar = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $onceki
if (-not $pillowVar) {
    $pillowYer = Join-Path $Onbellek 'derleme-pillow'
    Adim 'Pillow (yalnız derleme için) kuruluyor'
    Yerel $Python @('-m', 'pip', 'install', '--disable-pip-version-check', '-q', '--only-binary=:all:', '--target',
        $pillowYer, 'pillow==13.0.0')
    $env:PYTHONPATH = $pillowYer
}
Adim 'ikon üretiliyor (16/32/48/256)'
Yerel $Python @('-c', 'import sys;from PIL import Image;im=Image.open(sys.argv[1]).convert(''RGBA'');im.save(sys.argv[2],format=''ICO'',sizes=[(16,16),(32,32),(48,48),(256,256)])', $logo, $ikon)
if (-not (Test-Path $ikon)) { Dur "ikon oluşmadı: $ikon" }
foreach ($lisans in @('LICENSE', 'LICENSE.txt', 'LICENSE.md')) {
    $y = Join-Path $Kok $lisans
    if (Test-Path $y) { Copy-Item $y $Paket }
}
# SURUM.txt: kaynak commit (Hakkında penceresi); izlenen dosyada değişiklik varsa '+degisiklik' eki — uydurma SHA yok
$onceki = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
$sha = (& git -C $Kok rev-parse HEAD 2>$null)
if ($LASTEXITCODE -eq 0 -and $sha) {
    & git -C $Kok diff --quiet HEAD -- 2>$null
    if ($LASTEXITCODE -ne 0) { $sha = "$sha+degisiklik" }
    [IO.File]::WriteAllText((Join-Path $Paket 'SURUM.txt'), "$sha`r`n")
}
$ErrorActionPreference = $onceki

# ── Kurulum dosyası ───────────────────────────────────────────────────────────
Adim 'ISCC derliyor'
$issArg = @("/DSurum=$Surum", "/DUrunAdi=$UrunAdi", "/DYayinci=$Yayinci", "/DPaket=$Paket", "/O$Cikti",
    (Join-Path $Burasi 'denk.iss'))
$onceki = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
$isccCikti = & $Iscc @issArg 2>&1 | ForEach-Object { "$_" }
$kod = $LASTEXITCODE
$ErrorActionPreference = $onceki
$isccCikti | Set-Content -Encoding UTF8 (Join-Path $Cikti 'iscc.log')
$uyarilar = @($isccCikti | Where-Object { $_ -match '^\s*Warning' })
if ($kod -ne 0) { $isccCikti | Select-Object -Last 15 | Write-Host; Dur "ISCC çıkış kodu $kod" }
if ($uyarilar.Count -gt 0) { $uyarilar | Write-Host; Dur "ISCC $($uyarilar.Count) uyarı verdi (kurulum\cikti\iscc.log)" }

$exe = Join-Path $Cikti "DenkSatinalmaRaporlama-Kurulum-$Surum.exe"
if (-not (Test-Path $exe)) { Dur "kurulum dosyası oluşmadı: $exe" }
$mb = [math]::Round((Get-Item $exe).Length / 1MB, 1)
Adim "HAZIR: $exe ($mb MB)"
