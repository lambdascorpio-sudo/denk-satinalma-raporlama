@echo off
chcp 65001 >nul
title Denk Satınalma Raporlama
REM ============================================================
REM  Denk Satinalma Raporlama - baslatici (cift tiklayin)
REM  Sunucu: python -m app.sunucu (profil/port/veri klasoru denk.ini'den)
REM  Durdurmak: bu pencerede Ctrl+C ya da: python -m app.sunucu --durdur
REM  Ayrinti: docs\YAYIN.md
REM ============================================================
pushd "%~dp0"

where python >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo HATA: Python bulunamadi! Lutfen Python kurun: https://www.python.org/downloads/
    pause
    popd
    exit /b 1
)

python -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)"
if %ERRORLEVEL% neq 0 (
    echo HATA: Python 3.11+ gerekli
    pause
    popd
    exit /b 1
)

REM Kurulum kontrolu (wheels\ klasoru varsa cevrimdisi kurar)
if exist "venv\Scripts\python.exe" (
    venv\Scripts\python.exe -c "import fastapi" >nul 2>&1
    if errorlevel 1 rmdir /s /q venv
)
if not exist "venv\Scripts\python.exe" (
    echo Ilk kurulum yapiliyor...
    python -m venv venv
    if exist "wheels\" (
        venv\Scripts\pip install --no-index --find-links wheels -r requirements.txt --quiet
    ) else (
        venv\Scripts\pip install -r requirements.txt --quiet
    )
    if errorlevel 1 (
        echo HATA: Kurulum basarisiz!
        pause
        popd
        exit /b 1
    )
    echo Kurulum tamamlandi.
)

REM Yayin profili + kapi (denk.ini / DENK_PROFIL)
set "PROFIL="
set "PORT="
for /f "tokens=1,2" %%a in ('venv\Scripts\python.exe -c "import app.config as c; s=c.yukle(); print(s.profil, s.port)"') do (
    set "PROFIL=%%a"
    set "PORT=%%b"
)
if not defined PORT (
    echo HATA: Yayin ayari okunamadi - yukaridaki mesaja bakin ^(denk.ini ya da DENK_PROFIL^).
    pause
    popd
    exit /b 1
)

REM Sunucu zaten calisiyor mu? (Gorev Zamanlayici ile acilmis olabilir)
powershell -NoProfile -Command "try{$t=New-Object Net.Sockets.TcpClient;$t.Connect('127.0.0.1',%PORT%);$t.Close();exit 0}catch{exit 1}" >nul 2>&1
if %ERRORLEVEL%==0 (
    echo Sunucu zaten calisiyor.
    if not "%PROFIL%"=="internet" start "" "http://127.0.0.1:%PORT%/app"
    popd
    exit /b 0
)

echo Denk Satinalma Raporlama baslatiliyor...
echo Bu pencereyi KAPATMAYIN.
echo.
venv\Scripts\python.exe -c "import app.config as c; c.konsol_ozeti()"
echo.

REM Tarayiciyi 2 saniye gecikmeyle ac (internet profilinde adres alan adidir, yerel acilmaz)
if not "%PROFIL%"=="internet" start "" /B powershell -NoProfile -Command "Start-Sleep -Seconds 2; Start-Process 'http://127.0.0.1:%PORT%/app'"

REM Sunucu: host/port profilden, vekil basliklarina yalniz uygulama karar verir; gunluk veri klasorunde logs\
venv\Scripts\python.exe -m app.sunucu --konsol
if errorlevel 1 (
    echo.
    echo HATA: Sunucu hata koduyla kapandi - yukaridaki mesaji okuyun ^(kapi dolu, internet profili sartlari^).
    pause
)

popd
