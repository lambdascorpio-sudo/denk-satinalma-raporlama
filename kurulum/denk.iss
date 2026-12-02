; Denk Satınalma Raporlama — Windows kurulum dosyası (Tur 94-D). Derleme: kurulum\derle.ps1 (ISCC'ye /D ile ad, sürüm,
; yayıncı ve paket klasörünü verir; değerlerin tek kaynağı app/surum.py). Elle: ISCC /DSurum=1.0.0 /DPaket=<paket> denk.iss
; Sessiz kurulum (IT): DenkSatinalmaRaporlama-Kurulum-<sürüm>.exe /VERYSILENT /SUPPRESSMSGBOXES [/KULLANIM=ofis] [/LOG="<yol>"]
; Çıkış kodu: 0 tamam · 7 kurulum başlamadan durdu (kapılar dolu, veri klasörü bağlantı, izin verilemedi) ·
; 10 kuruldu ama bir adım başarısız (veri klasöründe kurulum-hata.txt)

#ifndef Surum
  #define Surum "0.0.0"
#endif
#ifndef UrunAdi
  #define UrunAdi "Denk Satınalma Raporlama"
#endif
#ifndef Yayinci
  #define Yayinci "Sercan Başar"
#endif
#ifndef Paket
  #define Paket "cikti\paket"
#endif

[Setup]
AppId={{0AD0C585-216E-4254-AD55-942FF86E3E03}
AppName={#UrunAdi}
AppVersion={#Surum}
AppVerName={#UrunAdi} {#Surum}
AppPublisher={#Yayinci}
VersionInfoVersion={#Surum}
VersionInfoProductName={#UrunAdi}
VersionInfoCompany={#Yayinci}
DefaultDirName={autopf}\{#UrunAdi}
UsePreviousAppDir=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=yes
DisableReadyPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
CloseApplications=no
SetupLogging=yes
Compression=lzma2/max
SolidCompression=yes
OutputBaseFilename=DenkSatinalmaRaporlama-Kurulum-{#Surum}
UninstallDisplayName={#UrunAdi}
SetupIconFile={#Paket}\denk.ico
UninstallDisplayIcon={app}\denk.ico

[Languages]
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"

[InstallDelete]
; Güncellemede eski sürümün artık dosyaları kalmasın (denk.ini ve data\ dokunulmaz)
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\web"

[Files]
Source: "{#Paket}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Run]
Filename: "http://localhost:{code:PortMetni}/app"; Description: "{#UrunAdi}'yı aç"; Flags: postinstall shellexec nowait skipifsilent runasoriginaluser

[UninstallDelete]
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\web"
Type: files; Name: "{app}\denk.ini"
Type: files; Name: "{app}\denk.ini.tmp"
Type: files; Name: "{autodesktop}\{#UrunAdi}.url"
Type: files; Name: "{autoprograms}\{#UrunAdi}.url"
Type: dirifempty; Name: "{app}"

[Code]
const
  GorevAdi = '{#UrunAdi}';
  { dil bağımsız SID'ler }
  SidSistem = '*S-1-5-18';            { SYSTEM }
  SidYonetici = '*S-1-5-32-544';      { Administrators }
  SidServis = '*S-1-5-19';            { NT AUTHORITY\LocalService: sunucu görevinin hesabı }
  SidKullanicilar = '*S-1-5-32-545';  { Users }
  SidHerkesler = '*S-1-5-11 *S-1-1-0 *S-1-3-0';  { Authenticated Users · Everyone · CREATOR OWNER }
  IlkPort = 9000;
  SonPort = 9020;
  ReparsePoint = $400;                { FILE_ATTRIBUTE_REPARSE_POINT }
  GecersizOznitelik = $FFFFFFFF;      { INVALID_FILE_ATTRIBUTES }
  AgSurucusu = 4;                     { DRIVE_REMOTE }
  HataCikisKodu = 10;

var
  KimSayfasi: TInputOptionWizardPage;
  SecilenPort: Integer;
  IlkKurulum: Boolean;
  KurulumHatasi: String;

function GetFileAttributes(lpFileName: String): Cardinal;
  external 'GetFileAttributesW@kernel32.dll stdcall';
function GetDriveType(lpRootPathName: String): Cardinal;
  external 'GetDriveTypeW@kernel32.dll stdcall';

function IniYolu: String;
begin
  Result := ExpandConstant('{app}\denk.ini');
end;

function VeriYolu: String;
begin
  Result := ExpandConstant('{commonappdata}\{#UrunAdi}');
end;

function Calistir(const Dosya, Param, Dizin: String): Integer;
var
  Kod: Integer;
begin
  if Exec(Dosya, Param, Dizin, SW_HIDE, ewWaitUntilTerminated, Kod) then
    Result := Kod
  else
    Result := -1;
  Log('Çalıştırıldı: ' + Dosya + ' ' + Param + ' -> ' + IntToStr(Result));
end;

function Sistem(const Program_, Param: String): Integer;
begin
  Result := Calistir(ExpandConstant('{sys}\') + Program_, Param, '');
end;

function Python(const Param: String): Integer;
begin
  Result := Calistir(ExpandConstant('{app}\python\python.exe'), Param, ExpandConstant('{app}'));
end;

function PortMetni(Deger: String): String;
begin
  Result := IntToStr(SecilenPort);
end;

{ Kurulum bitti ama bir adım başarısız: günlüğe yazılır, sonda kurulum-hata.txt + çıkış kodu 10 }
procedure HataEkle(const Metin: String);
begin
  Log('HATA: ' + Metin);
  if KurulumHatasi <> '' then
    KurulumHatasi := KurulumHatasi + #13#10;
  KurulumHatasi := KurulumHatasi + Metin;
end;

{ Bağlantı (junction / sembolik bağ) mı? }
function YenidenAyristirmaMi(const Yol: String): Boolean;
var
  A: Cardinal;
begin
  A := GetFileAttributes(Yol);
  Result := (A <> GecersizOznitelik) and ((A and ReparsePoint) <> 0);
end;

{ denk.ini'deki veri_klasoru yerel mi? UNC, ağ sürücüsü ya da %DEGISKEN% ise '--durdur' (yönetici) oraya yazmasın }
function IniVeriKlasoruYerelMi(const Ini: String): Boolean;
var
  D: String;
begin
  Result := True;
  if not FileExists(Ini) then
    Exit;
  D := RemoveQuotes(Trim(GetIniString('program', 'veri_klasoru', '', Ini)));
  if D = '' then
    Exit;
  if (Copy(D, 1, 1) = '\') or (Copy(D, 1, 1) = '/') or (Pos('%', D) > 0) then
    Result := False
  else if (Length(D) >= 2) and (D[2] = ':') then
    Result := GetDriveType(Copy(D, 1, 2) + '\') <> AgSurucusu;
end;

{ Sunucuyu düzgün durdur (açık istekler biter), görev hâlâ koşuyorsa sonlandır. Dizin: program klasörü, sonda \ }
procedure SunucuyuDurdur(const Dizin: String);
begin
  if FileExists(Dizin + 'python\python.exe') and DirExists(Dizin + 'app') then
  begin
    if IniVeriKlasoruYerelMi(Dizin + 'denk.ini') then
      Calistir(Dizin + 'python\python.exe', '-m app.sunucu --durdur', Dizin)
    else
      Log('denk.ini veri_klasoru yerel değil; --durdur atlandı, görev sonlandırılıyor');
  end;
  Sistem('schtasks.exe', '/End /TN "' + GorevAdi + '"');
end;

procedure InitializeWizard;
begin
  KimSayfasi := CreateInputOptionPage(wpWelcome, 'Programı kim kullanacak?', '', '', True, False);
  KimSayfasi.Add('Yalnız bu bilgisayar');
  KimSayfasi.Add('Ofisteki diğer bilgisayarlar da');
  if Lowercase(Trim(ExpandConstant('{param:KULLANIM|}'))) = 'ofis' then
    KimSayfasi.Values[1] := True
  else
    KimSayfasi.Values[0] := True;
end;

{ Güncellemede (denk.ini var) soru sorulmaz: kullanıcının ayarı korunur }
function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (PageID = KimSayfasi.ID) and FileExists(AddBackslash(WizardDirValue) + 'denk.ini');
end;

{ Veri klasörü: sahip Administrators, devralma kapalı; yalnız SYSTEM F · Administrators F · LocalService M.
  Users'a izin yok. Hata metni döner ('' = tamam). İlk kurulumda önceden açılmış bağlantı kabul edilmez. }
function VeriKlasoruHazirla: String;
var
  Yol: String;
  B: TFindRec;
  Dolu: Boolean;
begin
  Result := '';
  Yol := VeriYolu;
  if IlkKurulum and YenidenAyristirmaMi(Yol) then
  begin
    Result := 'Veri klasörü bir bağlantı (junction / sembolik bağ): ' + Yol + #13#10 +
      'Güvenlik için kurulum durdu. Bağlantıyı kaldırıp kurulumu yeniden çalıştırın.';
    Exit;
  end;
  if not ForceDirectories(Yol) then
  begin
    Result := 'Veri klasörü oluşturulamadı: ' + Yol;
    Exit;
  end;
  if (Sistem('icacls.exe', '"' + Yol + '" /setowner ' + SidYonetici + ' /Q') <> 0) or
     (Sistem('icacls.exe', '"' + Yol + '" /inheritance:r /grant:r ' + SidSistem + ':(OI)(CI)F ' + SidYonetici +
        ':(OI)(CI)F ' + SidServis + ':(OI)(CI)M /Q') <> 0) or
     (Sistem('icacls.exe', '"' + Yol + '" /remove:g ' + SidKullanicilar + ' ' + SidHerkesler + ' /Q') <> 0) then
  begin
    Result := 'Veri klasörünün izinleri ayarlanamadı: ' + Yol + ' (ayrıntı kurulum günlüğünde)';
    Exit;
  end;
  { eski sürümden kalan alt öğeler: sahip Administrators, açık izinler silinip klasörden devralınır }
  Dolu := False;
  if FindFirst(Yol + '\*', B) then
  try
    repeat
      Dolu := (B.Name <> '.') and (B.Name <> '..');
    until Dolu or not FindNext(B);
  finally
    FindClose(B);
  end;
  if Dolu then
  begin
    Sistem('icacls.exe', '"' + Yol + '\*" /setowner ' + SidYonetici + ' /T /C /Q');
    if Sistem('icacls.exe', '"' + Yol + '\*" /reset /T /Q') <> 0 then
      Result := 'Veri klasöründeki dosyaların izinleri sıfırlanamadı: ' + Yol + ' (ayrıntı kurulum günlüğünde)';
  end;
end;

{ 9000 boşsa 9000, değilse 9001-9020 arasında ilk boş kapı. Paketteki Python ilk kurulumda henüz açılmadığı için
  PowerShell ile: dinleyen var mı (bağlantı) + 127.0.0.1 ve 0.0.0.0'a bağlanabiliyor mu (sunucunun kendi denetimi).
  Dönüş: kapı · 0 = hepsi dolu · başka = arama çalışmadı }
function BosPortBul: Integer;
var
  S: TArrayOfString;
  Betik: String;
begin
  SetArrayLength(S, 17);
  S[0] := '$ErrorActionPreference = ''Stop''';
  S[1] := '$sonuc = 0';
  S[2] := 'foreach ($p in ' + IntToStr(IlkPort) + '..' + IntToStr(SonPort) + ') {';
  S[3] := '  $c = New-Object Net.Sockets.TcpClient; $dinliyor = $false';
  S[4] := '  try { $a = $c.BeginConnect(''127.0.0.1'', $p, $null, $null)';
  S[5] := '    if ($a.AsyncWaitHandle.WaitOne(300)) { try { $c.EndConnect($a); $dinliyor = $true } catch { } }';
  S[6] := '  } finally { $c.Close() }';
  S[7] := '  if ($dinliyor) { continue }';
  S[8] := '  $bos = $true';
  S[9] := '  foreach ($ip in @([Net.IPAddress]::Loopback, [Net.IPAddress]::Any)) {';
  S[10] := '    $l = New-Object Net.Sockets.TcpListener($ip, $p)';
  S[11] := '    try { $l.Start() } catch { $bos = $false } finally { $l.Stop() }';
  S[12] := '  }';
  S[13] := '  if ($bos) { $sonuc = $p; break }';
  S[14] := '}';
  S[15] := 'exit $sonuc';
  S[16] := '';
  Betik := ExpandConstant('{tmp}\denk-kapi.ps1');
  if not SaveStringsToFile(Betik, S, False) then
  begin
    Result := -1;
    Exit;
  end;
  Result := Sistem('WindowsPowerShell\v1.0\powershell.exe', '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' +
    Betik + '"');
end;

{ Hata burada dönerse kurulum hiçbir dosya yazmadan durur; sessiz kurulumda da çıkış kodu 7 }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Kod: Integer;
begin
  IlkKurulum := not FileExists(AddBackslash(WizardDirValue) + 'denk.ini');
  SunucuyuDurdur(AddBackslash(WizardDirValue));
  Result := VeriKlasoruHazirla;
  if (Result = '') and IlkKurulum then
  begin
    Kod := BosPortBul;
    if Kod = 0 then
      Result := IntToStr(IlkPort) + '-' + IntToStr(SonPort) + ' arası kapıların hepsi dolu. ' +
        'Bu kapılardan birini kullanan programı kapatıp kurulumu yeniden çalıştırın.'
    else if (Kod < IlkPort) or (Kod > SonPort) then
      Result := 'Boş kapı aranamadı (PowerShell çıkış kodu ' + IntToStr(Kod) + '). Ayrıntı kurulum günlüğünde.'
    else
      SecilenPort := Kod;
  end;
  if Result <> '' then
    Log('HATA: ' + Result)
  else
    DeleteFile(VeriYolu + '\kurulum-hata.txt');
end;

procedure IniYaz(const Ofis: Boolean);
var
  S: TArrayOfString;
  Profil: String;
begin
  if Ofis then Profil := 'ozel-ag' else Profil := 'yerel';
  SetArrayLength(S, 7);
  S[0] := '; Kurulum dosyası yazdı. Ayarlar ekranından değiştirilebilir. Açıklamalı örnek: denk.ini.ornek';
  S[1] := '[yayin]';
  S[2] := 'profil = ' + Profil;
  S[3] := '';
  S[4] := '[program]';
  S[5] := 'veri_klasoru = ' + VeriYolu;
  S[6] := 'port = ' + IntToStr(SecilenPort);
  if not SaveStringsToUTF8File(IniYolu, S, False) then
    HataEkle('denk.ini yazılamadı: ' + IniYolu);
end;

{ [program] veri_klasoru olmayan eski kurulum: diğer ayarlar korunarak ProgramData yolu eklenir (UTF-8) }
procedure IniVeriKlasoruEkle;
begin
  if Python('-c "import sys,configparser as c;p=c.RawConfigParser();p.read(sys.argv[1],encoding=''utf-8-sig'');' +
     'p.has_section(''program'') or p.add_section(''program'');p.set(''program'',''veri_klasoru'',sys.argv[2]);' +
     'f=open(sys.argv[1],''w'',encoding=''utf-8'');p.write(f);f.close()" "' + IniYolu + '" "' + VeriYolu + '"') <> 0 then
    HataEkle('denk.ini''ye veri klasörü yazılamadı: ' + IniYolu);
end;

{ denk.ini: SYSTEM F · Administrators F · LocalService M (Ayarlar ekranı yazar) · Users yalnız okur }
procedure IniIzinleri;
begin
  if (Sistem('icacls.exe', '"' + IniYolu + '" /setowner ' + SidYonetici + ' /Q') <> 0) or
     (Sistem('icacls.exe', '"' + IniYolu + '" /inheritance:r /grant:r ' + SidSistem + ':F ' + SidYonetici + ':F ' +
        SidServis + ':M ' + SidKullanicilar + ':R /Q') <> 0) or
     (Sistem('icacls.exe', '"' + IniYolu + '" /remove:g ' + SidHerkesler + ' /Q') <> 0) then
    HataEkle('denk.ini izinleri ayarlanamadı: ' + IniYolu);
end;

{ Elle kopyalanmış eski kurulumun veritabanı (program klasöründeki data\) veri klasörüne kopyalanır. Yalnız hedefte ne .db ne -wal
  varken; önce .db, başarılıysa -wal/-shm; biri başarısızsa hedefte hiçbiri bırakılmaz (yarım veritabanı açılmasın). }
procedure EskiVeriyiTasi;
var
  Kaynak, Hedef: String;
  Tamam: Boolean;
begin
  Kaynak := ExpandConstant('{app}\data\procurement.db');
  Hedef := VeriYolu + '\procurement.db';
  if not FileExists(Kaynak) then
    Exit;
  if FileExists(Hedef) or FileExists(Hedef + '-wal') then
  begin
    Log('Eski veritabanı taşınmadı: veri klasöründe veritabanı var (' + Hedef + ')');
    Exit;
  end;
  if FileExists(Hedef + '-shm') then
    DeleteFile(Hedef + '-shm');  { veritabanı olmadan kalmış yetim dosya }
  Tamam := CopyFile(Kaynak, Hedef, True);
  if Tamam and FileExists(Kaynak + '-wal') then
    Tamam := CopyFile(Kaynak + '-wal', Hedef + '-wal', True);
  if Tamam and FileExists(Kaynak + '-shm') then
    Tamam := CopyFile(Kaynak + '-shm', Hedef + '-shm', True);
  if Tamam then
  begin
    Sistem('icacls.exe', '"' + Hedef + '*" /reset /Q');
    Log('Eski veritabanı taşındı: ' + Kaynak + ' -> ' + Hedef);
  end
  else
  begin
    DeleteFile(Hedef);
    DeleteFile(Hedef + '-wal');
    DeleteFile(Hedef + '-shm');
    HataEkle('Eski veritabanı veri klasörüne kopyalanamadı: ' + Kaynak + ' (program klasöründe duruyor)');
  end;
end;

{ Her kurulumda (yerel kipte de): TCP, yalnız özel ağ profili, yalnız bu programın pythonw.exe'si, kapı kısıtı yok.
  Yerel kipte sunucu 127.0.0.1'e bağlandığı için kural bir şey açmaz; Ayarlar'dan ofis kipine geçince ek işlem gerekmez. }
procedure GuvenlikDuvari;
begin
  Sistem('netsh.exe', 'advfirewall firewall delete rule name="' + GorevAdi + '"');
  if Sistem('netsh.exe', 'advfirewall firewall add rule name="' + GorevAdi + '" dir=in action=allow protocol=TCP ' +
     'profile=private program="' + ExpandConstant('{app}\python\pythonw.exe') + '" enable=yes') <> 0 then
    HataEkle('Güvenlik duvarı kuralı eklenemedi (ofis kipinde diğer bilgisayarlar bağlanamaz)');
end;

function XmlKacis(const S: String): String;
begin
  Result := S;
  StringChangeEx(Result, '&', '&amp;', True);
  StringChangeEx(Result, '<', '&lt;', True);
  StringChangeEx(Result, '>', '&gt;', True);
end;

{ Bilgisayar açılınca LocalService hesabıyla (SYSTEM değil: program klasörüne yazamaz), konsolsuz; süre sınırı yok, pilde de çalışır, düşerse 1 dk arayla 5 kez yeniden }
procedure GorevKur;
var
  X: TArrayOfString;
  XmlYolu: String;
begin
  SetArrayLength(X, 31);
  { XML bildirimi YOK: schtasks /XML "UTF-8" bildirimli dosyayı, Register-ScheduledTask -Xml bildirimli metni reddediyor
    (Sandbox sınaması 12-01, çıkış 10); bildirimsiz BOM'lu UTF-8 ikisinde de kuruluyor }
  X[0] := '';
  X[1] := '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">';
  X[2] := '  <RegistrationInfo><Author>' + XmlKacis('{#Yayinci}') + '</Author><Description>' +
          XmlKacis(GorevAdi) + ' sunucusu</Description></RegistrationInfo>';
  X[3] := '  <Triggers><BootTrigger><Enabled>true</Enabled></BootTrigger></Triggers>';
  X[4] := '  <Principals><Principal id="Author"><UserId>S-1-5-19</UserId><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>';
  X[5] := '  <Settings>';
  X[6] := '    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>';
  X[7] := '    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>';
  X[8] := '    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>';
  X[9] := '    <AllowHardTerminate>true</AllowHardTerminate>';
  X[10] := '    <StartWhenAvailable>true</StartWhenAvailable>';
  X[11] := '    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>';
  X[12] := '    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd><RestartOnIdle>false</RestartOnIdle></IdleSettings>';
  X[13] := '    <AllowStartOnDemand>true</AllowStartOnDemand>';
  X[14] := '    <Enabled>true</Enabled>';
  X[15] := '    <Hidden>false</Hidden>';
  X[16] := '    <RunOnlyIfIdle>false</RunOnlyIfIdle>';
  X[17] := '    <WakeToRun>false</WakeToRun>';
  X[18] := '    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>';
  X[19] := '    <Priority>5</Priority>';
  X[20] := '    <RestartOnFailure><Interval>PT1M</Interval><Count>5</Count></RestartOnFailure>';
  X[21] := '  </Settings>';
  X[22] := '  <Actions Context="Author">';
  X[23] := '    <Exec>';
  X[24] := '      <Command>"' + XmlKacis(ExpandConstant('{app}\python\pythonw.exe')) + '"</Command>';
  X[25] := '      <Arguments>-m app.sunucu</Arguments>';
  X[26] := '      <WorkingDirectory>' + XmlKacis(ExpandConstant('{app}')) + '</WorkingDirectory>';
  X[27] := '    </Exec>';
  X[28] := '  </Actions>';
  X[29] := '</Task>';
  X[30] := '';
  XmlYolu := ExpandConstant('{tmp}\denk-gorev.xml');
  SaveStringsToUTF8File(XmlYolu, X, False);
  if Sistem('schtasks.exe', '/Create /TN "' + GorevAdi + '" /XML "' + XmlYolu + '" /F') <> 0 then
    { yedek yol: aynı XML PowerShell ile }
    if Sistem('WindowsPowerShell\v1.0\powershell.exe', '-NoProfile -ExecutionPolicy Bypass -Command "Register-ScheduledTask ' +
      '-TaskName ''' + GorevAdi + ''' -Xml ([IO.File]::ReadAllText(''' + XmlYolu + ''')) -Force | Out-Null"') <> 0 then
      HataEkle('Görev Zamanlayıcı görevi kurulamadı (program bilgisayar açılınca başlamaz)');
end;

procedure KisayolYaz(const Yol: String);
begin
  SaveStringToFile(Yol, '[InternetShortcut]' + #13#10 + 'URL=http://localhost:' + IntToStr(SecilenPort) + '/app' + #13#10 +
    'IconFile=' + ExpandConstant('{app}\denk.ico') + #13#10 + 'IconIndex=0' + #13#10, False);
end;

{ Biriken hatalar: veri klasöründe kurulum-hata.txt (IT için) + ileti (sessizde gösterilmez) }
procedure HatalariKaydet;
var
  S: TArrayOfString;
begin
  if KurulumHatasi = '' then
    Exit;
  SetArrayLength(S, 4);
  S[0] := '{#UrunAdi} {#Surum} kurulumu ' + GetDateTimeString('yyyy-mm-dd hh:nn:ss', '-', ':');
  S[1] := KurulumHatasi;
  S[2] := 'Kurulum günlüğü: ' + ExpandConstant('{log}');
  S[3] := '';
  if not SaveStringsToUTF8File(VeriYolu + '\kurulum-hata.txt', S, False) then
    Log('kurulum-hata.txt yazılamadı');
  SuppressibleMsgBox('Kurulum tamamlandı ama bazı adımlar başarısız:' + #13#10#13#10 + KurulumHatasi + #13#10#13#10 +
    'Ayrıntı: ' + VeriYolu + '\kurulum-hata.txt', mbError, MB_OK, IDOK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  VeriKlasoruYok: Boolean;
begin
  if CurStep <> ssPostInstall then
    Exit;
  VeriKlasoruYok := False;
  if IlkKurulum then
    IniYaz(KimSayfasi.Values[1])
  else
  begin
    SecilenPort := StrToIntDef(Trim(GetIniString('program', 'port', IntToStr(IlkPort), IniYolu)), IlkPort);
    VeriKlasoruYok := Trim(GetIniString('program', 'veri_klasoru', '', IniYolu)) = '';
    if VeriKlasoruYok then
      IniVeriKlasoruEkle;
  end;
  IniIzinleri;
  GuvenlikDuvari;
  { LocalService program klasörüne __pycache__ yazamaz: bayt kodu kurulumda (yönetici) üretilir, açılış hızlanır }
  Python('-m compileall -q -j 0 app python\Lib\site-packages');
  if IlkKurulum or VeriKlasoruYok then
    EskiVeriyiTasi;
  KisayolYaz(ExpandConstant('{autodesktop}\{#UrunAdi}.url'));
  KisayolYaz(ExpandConstant('{autoprograms}\{#UrunAdi}.url'));
  GorevKur;
  WizardForm.StatusLabel.Caption := 'Program başlatılıyor...';
  Sistem('schtasks.exe', '/Run /TN "' + GorevAdi + '"');
  { kapı açılana kadar en çok ~30 sn bekle }
  if Python('-c "import sys,time;from app.sunucu import dinleniyor_mu as d;' +
     'sys.exit(0 if any(d(''127.0.0.1'',' + IntToStr(SecilenPort) + ') or time.sleep(1) for _ in range(30)) else 1)"') <> 0 then
    HataEkle('Program başlatılamadı (kapı ' + IntToStr(SecilenPort) + '). Ayrıntı: ' + VeriYolu + '\logs\denk-sunucu.log');
  HatalariKaydet;
end;

function GetCustomSetupExitCode: Integer;
begin
  if KurulumHatasi <> '' then
    Result := HataCikisKodu
  else
    Result := 0;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
  begin
    SunucuyuDurdur(AddBackslash(ExpandConstant('{app}')));
    Sistem('schtasks.exe', '/Delete /TN "' + GorevAdi + '" /F');
    Sistem('netsh.exe', 'advfirewall firewall delete rule name="' + GorevAdi + '"');
  end
  else if CurUninstallStep = usPostUninstall then
  begin
    if (DirExists(VeriYolu) or YenidenAyristirmaMi(VeriYolu)) and
       (SuppressibleMsgBox('Verileriniz de silinsin mi?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES) then
    begin
      if YenidenAyristirmaMi(VeriYolu) then
      begin
        { bağlantının hedefi silinmez, yalnız bağlantı kaldırılır }
        if not RemoveDir(VeriYolu) then
          DeleteFile(VeriYolu);
        Log('Veri klasörü bir bağlantıydı; hedefi silinmedi, yalnız bağlantı kaldırıldı: ' + VeriYolu);
      end
      else
        DelTree(VeriYolu, True, True, True);
    end;
  end;
end;
