# AGENTS.md — installing Denk Satınalma Raporlama

Instructions for an AI coding agent asked by a user to install this program on their Windows computer.
Türkçe özet en altta.

## Ground rules

- Never enter, choose, store or print a password. The first-run screen (admin user name + password) is done by
  the user, in their own browser, on the computer where the program is installed. Do not call
  `POST /api/auth/kurulum` or any login endpoint.
- Ask the user one question before installing: **only this computer**, or **other computers in the office too**?
  Do not decide it for them.
- Do not delete the data folder (`C:\ProgramData\Denk Satınalma Raporlama`) unless the user explicitly asks.
- Installation needs administrator rights (UAC prompt). The installer is unsigned.

## Requirements

Windows 10 or 11, 64-bit. Nothing else for installing from a release.

## 1. Get the installer

Option A — download the latest release asset (preferred):

```powershell
gh release download --repo lambdascorpio-sudo/denk-satinalma-raporlama --pattern "DenkSatinalmaRaporlama-Kurulum-*.exe" --dir $env:TEMP
```

(or download `DenkSatinalmaRaporlama-Kurulum-<version>.exe` from the repository's Releases page).

Option B — build from source (needs Inno Setup 6, Python 3.12 with pip, Node.js with npm), from the repo root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File kurulum\derle.ps1 -WebDerle
```

Output: `kurulum\cikti\DenkSatinalmaRaporlama-Kurulum-<version>.exe`. Optional: `-Iscc <path to ISCC.exe>`,
`-Python <path to python.exe>`. The build must run inside a git checkout (`git ls-files app` selects the files).

## 2. Silent install

```powershell
$exe = "<path to>\DenkSatinalmaRaporlama-Kurulum-<version>.exe"
$log = Join-Path $env:TEMP 'denk-kurulum.log'
$arglar = @('/VERYSILENT', '/SUPPRESSMSGBOXES', "/LOG=`"$log`"")
# office use (other computers / phones on the company network): add '/KULLANIM=ofis'
$p = Start-Process -FilePath $exe -ArgumentList $arglar -Verb RunAs -Wait -PassThru
$p.ExitCode
```

| Exit code | Meaning |
|---|---|
| `0` | Installed. |
| `7` | Stopped before installing (ports 9000–9020 all busy, data folder is a junction/symlink, permissions could not be set). Reason in the log. |
| `10` | Installed, but a step failed (e.g. the program did not start). Reason in `C:\ProgramData\Denk Satınalma Raporlama\kurulum-hata.txt` and the log. |

Without `/LOG` the log is `%TEMP%\Setup Log *.txt`. Running a newer installer over an existing install is an
update: no question is asked, `denk.ini` and the data folder are kept.

## 3. Facts the installer sets

| Item | Value |
|---|---|
| Program folder | `C:\Program Files\Denk Satınalma Raporlama` |
| Data folder | `C:\ProgramData\Denk Satınalma Raporlama` (database, backups, uploads, logs) |
| Settings | `C:\Program Files\Denk Satınalma Raporlama\denk.ini` — `[yayin] profil` (`yerel` / `ozel-ag`), `[program] veri_klasoru`, `[program] port` |
| Port | 9000 if free, otherwise the first free port in 9001–9020 (written to `denk.ini`) |
| Startup | Task Scheduler task "Denk Satınalma Raporlama", at boot, LocalService, `python\pythonw.exe -m app.sunucu` |
| Firewall | inbound TCP rule named after the program, private profile only |
| Shortcuts | Desktop + Start menu → `http://localhost:<port>/app` |

## 4. Verify

```powershell
$ini = Get-Content "C:\Program Files\Denk Satınalma Raporlama\denk.ini"
$port = (($ini | Select-String '^\s*port\s*=\s*(\d+)').Matches[0].Groups[1].Value)
for ($i = 0; $i -lt 30; $i++) {
  try { $r = Invoke-WebRequest "http://127.0.0.1:$port/app" -UseBasicParsing -TimeoutSec 5; if ($r.StatusCode -eq 200) { 'OK'; break } } catch {}
  Start-Sleep -Seconds 2
}
```

`200` on `/app` means the program is running. Then tell the user to open `http://localhost:<port>/app` (or the
desktop shortcut) on this computer and complete the first-run screen themselves. In office mode the addresses
for other devices are shown on that screen and under Ayarlar › Sistem › Yayın.

## 5. Uninstall

```powershell
Start-Process -FilePath "C:\Program Files\Denk Satınalma Raporlama\unins000.exe" -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES' -Verb RunAs -Wait
```

The server is stopped, the task and the firewall rule are removed. A silent uninstall keeps the data folder.

More detail (network/VPN/internet profiles, reverse proxy): `docs/YAYIN.md`.

## Türkçe özet

- Kurulum dosyasını Releases'ten indir ya da `kurulum\derle.ps1 -WebDerle` ile derle.
- Kullanıcıya sor: yalnız bu bilgisayar mı, ofis mi (`/KULLANIM=ofis`).
- Sessiz kur: `/VERYSILENT /SUPPRESSMSGBOXES`, yönetici izniyle; çıkış kodu 0 / 7 / 10.
- Doğrula: `denk.ini`'deki kapıyla `http://127.0.0.1:<kapı>/app` 200 dönmeli.
- Şifreyi ajan girmez: ilk açılışı (yönetici hesabı) kullanıcı kendisi yapar.
- Kaldır: `unins000.exe /VERYSILENT /SUPPRESSMSGBOXES`; veri klasörü korunur, kullanıcı istemeden silinmez.
