# ApoAid TV - diesen Windows-PC als Schaufenster-Bildschirm einrichten (statt eines Raspberry Pi)
#
# Am einfachsten ueber ApoAidTV-Setup.exe ("Dieser PC steht im Schaufenster"). Von Hand, PowerShell als Administrator:
#   irm https://raw.githubusercontent.com/apoaid/apoaid-tv/stabil/windows/bildschirm-install.ps1 | iex
#
# Was passiert:
#   - Python (eigene Kopie) und das Bildschirm-Programm nach C:\ProgramData\ApoAidTV-Bildschirm
#   - Windows-Aufgabe "ApoAid TV Bildschirm": nach jeder Anmeldung startet die Kampagne im Vollbild (Microsoft Edge)
#   - Bildschirm und PC gehen nicht mehr in Standby
#   - optional: Windows meldet sich beim Einschalten automatisch an
#   - Desktop-Verknuepfung "ApoAid TV Bildschirm an-aus" zum Pausieren
# Umgebung (fuer das Setup-Programm): APOAIDTV_NAME, APOAIDTV_AUTOLOGIN_BENUTZER, APOAIDTV_AUTOLOGIN_PASSWORT

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Repo      = if ($env:APOAIDTV_REPO) { $env:APOAIDTV_REPO } else { "apoaid/apoaid-tv" }
$Zweig     = if ($env:APOAIDTV_ZWEIG) { $env:APOAIDTV_ZWEIG } else { "stabil" }
$Ziel      = Join-Path $env:ProgramData "ApoAidTV-Bildschirm"
$Daten     = Join-Path $Ziel "daten"
$Aufgabe   = "ApoAid TV Bildschirm"
function Schritt($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }

# ---------------------------------------------------------------- Windows 8.1 / 10 / 11
# Python 3.12 laeuft erst ab Windows 10 -> darunter 3.11 (letzte Fassung fuer Windows 8.1).
# Entpacken mit .NET direkt (das Cmdlet dafuer gibt es erst ab PowerShell 5).
$AltesWindows = [Environment]::OSVersion.Version.Major -lt 10
$Bits = if ([Environment]::Is64BitOperatingSystem) { "amd64" } else { "win32" }
Add-Type -AssemblyName System.IO.Compression.FileSystem
function Entpacken($zip, $ziel) {
    if (Test-Path $ziel) { Remove-Item $ziel -Recurse -Force }
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, $ziel)
}
function Laufzeit-Pruefen {
    # Python braucht die "Universal C Runtime" - unter Windows 8.1 fehlt sie ohne Updates
    $sys = if ($Bits -eq "win32" -and [Environment]::Is64BitOperatingSystem) { "SysWOW64" } else { "System32" }
    if (Test-Path (Join-Path $env:SystemRoot "$sys\ucrtbase.dll")) { return }
    Schritt "Microsoft Visual C++ Laufzeit installieren (fehlt auf diesem Windows)"
    $arch = if ($Bits -eq "amd64") { "x64" } else { "x86" }
    $exe = Join-Path $tmp "vc_redist.exe"
    Invoke-WebRequest "https://aka.ms/vs/17/release/vc_redist.$arch.exe" -OutFile $exe -UseBasicParsing
    Start-Process $exe -ArgumentList "/install /quiet /norestart" -Wait
}
$PyVersion = if ($AltesWindows) { "3.11.9" } else { "3.12.10" }
$PyUrl     = "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-embed-$Bits.zip"

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
         ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Write-Host "Fuer die Einrichtung werden Administratorrechte benoetigt - Windows fragt gleich nach." -ForegroundColor Yellow
    $befehl = "irm https://raw.githubusercontent.com/$Repo/$Zweig/windows/bildschirm-install.ps1 | iex"
    if ($PSCommandPath) { $befehl = "& '$PSCommandPath'" }
    Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -NoExit -Command $befehl"
    return
}
Write-Host "ApoAid TV - Schaufenster-PC einrichten" -ForegroundColor Green
$tmp = Join-Path $env:TEMP ("apoaidtv-bs-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Force -Path $tmp, $Ziel, $Daten | Out-Null

# laufende Fassung anhalten (bei einer Neuinstallation)
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.ExecutablePath -like "$Ziel*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

# ---------------------------------------------------------------- Python
$py = Join-Path $Ziel "python"
Laufzeit-Pruefen
if (-not (Test-Path (Join-Path $py "pythonw.exe"))) {
    Schritt "Python $PyVersion laden"
    Invoke-WebRequest $PyUrl -OutFile "$tmp\python.zip" -UseBasicParsing
    Entpacken "$tmp\python.zip" $py
}
$pth = Get-ChildItem $py -Filter "python*._pth" | Select-Object -First 1
$zeilen = Get-Content $pth.FullName | Where-Object { $_ -notmatch "app\\client" }
Set-Content $pth.FullName -Value (@($zeilen) + "..\app\client") -Encoding ASCII

# ---------------------------------------------------------------- Programm
Schritt "Bildschirm-Programm laden ($Repo, Zweig $Zweig)"
$quelle = $null
if ($PSCommandPath) {
    $kandidat = Split-Path (Split-Path $PSCommandPath -Parent) -Parent
    if (Test-Path (Join-Path $kandidat "client\tvclient")) { $quelle = $kandidat }
}
if (-not $quelle) {
    Invoke-WebRequest "https://github.com/$Repo/archive/refs/heads/$Zweig.zip" -OutFile "$tmp\app.zip" -UseBasicParsing
    Entpacken "$tmp\app.zip" "$tmp\app"
    $quelle = (Get-ChildItem "$tmp\app" -Directory | Select-Object -First 1).FullName
}
$app = Join-Path $Ziel "app"
if (Test-Path $app) { Remove-Item $app -Recurse -Force }
New-Item -ItemType Directory -Force -Path $app | Out-Null
foreach ($teil in @("client", "gemeinsam", "VERSION")) { Copy-Item (Join-Path $quelle $teil) -Destination $app -Recurse -Force }
Get-ChildItem $app -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
# Das Programm laeuft unter dem angemeldeten Benutzer und aktualisiert sich selbst -> Benutzer duerfen hier schreiben
& icacls $Ziel /grant "*S-1-5-32-545:(OI)(CI)M" /T /Q | Out-Null

# ---------------------------------------------------------------- Name
$cfgDatei = Join-Path $Daten "config.json"
$cfg = @{}      # vorhandene Einstellungen (z. B. Schluessel vom Server) behalten
$alt = $null; if (Test-Path $cfgDatei) { try { $alt = Get-Content $cfgDatei -Raw | ConvertFrom-Json } catch {} }
if ($alt) { $alt.PSObject.Properties | ForEach-Object { $cfg[$_.Name] = $_.Value } }
$cfg["configured"] = $true
if ($env:APOAIDTV_NAME) { $cfg["name"] = $env:APOAIDTV_NAME }
[IO.File]::WriteAllText($cfgDatei, ($cfg | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))

# ---------------------------------------------------------------- Browser (Edge, sonst Chrome)
$browser = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
             "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe", "$env:ProgramFiles\Google\Chrome\Application\chrome.exe") |
           Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $browser) {
    # Windows 8.1 bringt nur den Internet Explorer mit: Microsoft Edge nachinstallieren
    # (der Installer nimmt von selbst die letzte Fassung, die auf diesem Windows laeuft)
    Schritt "Microsoft Edge installieren (fuer die Vollbild-Anzeige)"
    try {
        Invoke-WebRequest "https://go.microsoft.com/fwlink/?linkid=2108834&Channel=Stable&language=de" -OutFile "$tmp\EdgeSetup.exe" -UseBasicParsing
        Start-Process "$tmp\EdgeSetup.exe" -ArgumentList "/silent /install" -Wait
    } catch { Write-Host "   Edge-Installation fehlgeschlagen: $($_.Exception.Message)" -ForegroundColor Yellow }
    if (-not (Test-Path "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe")) {
        Write-Host "   Bitte Microsoft Edge oder Google Chrome von Hand installieren - sonst bleibt der Bildschirm leer." -ForegroundColor Yellow
    }
}

# ---------------------------------------------------------------- Firewall (Befehle vom Server, z. B. Bildschirmfoto)
Schritt "Windows-Firewall: Server darf den Bildschirm erreichen"
Get-NetFirewallRule -DisplayName "ApoAidTV-Bildschirm*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName "ApoAidTV-Bildschirm" -Direction Inbound -Program (Join-Path $py "python.exe") -Action Allow -Profile Any `
    -Description "ApoAid TV Schaufenster-PC: Befehle vom ApoAid-TV-Server" | Out-Null

# ---------------------------------------------------------------- Autostart nach der Anmeldung
Schritt "Autostart nach der Anmeldung einrichten"
$aktion = New-ScheduledTaskAction -Execute (Join-Path $py "pythonw.exe") -Argument "-m tvclient.windows" -WorkingDirectory $Daten
$ausloeser = New-ScheduledTaskTrigger -AtLogOn
$wer = New-ScheduledTaskPrincipal -GroupId "S-1-5-32-545" -RunLevel Limited
$regeln = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $Aufgabe -Action $aktion -Trigger $ausloeser -Principal $wer -Settings $regeln `
    -Description "ApoAid TV - zeigt nach der Anmeldung die Kampagnen im Vollbild" -Force | Out-Null

# ---------------------------------------------------------------- nie schlafen
Schritt "Bildschirmschoner und Standby ausschalten"
foreach ($p in @("monitor-timeout-ac", "standby-timeout-ac", "hibernate-timeout-ac", "monitor-timeout-dc", "standby-timeout-dc")) {
    & powercfg /change $p 0 2>$null | Out-Null
}

# ---------------------------------------------------------------- automatische Anmeldung
if ($env:APOAIDTV_AUTOLOGIN_BENUTZER) {
    Schritt "Automatische Anmeldung fuer $($env:APOAIDTV_AUTOLOGIN_BENUTZER) einschalten"
    $wl = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon"
    Set-ItemProperty $wl -Name AutoAdminLogon -Value "1"
    Set-ItemProperty $wl -Name DefaultUserName -Value $env:APOAIDTV_AUTOLOGIN_BENUTZER
    Set-ItemProperty $wl -Name DefaultDomainName -Value $env:COMPUTERNAME
    Set-ItemProperty $wl -Name DefaultPassword -Value "$env:APOAIDTV_AUTOLOGIN_PASSWORT"
    Remove-ItemProperty $wl -Name AutoLogonCount -ErrorAction SilentlyContinue
    # Windows 11: "Nur Windows Hello zulassen" verhindert sonst die automatische Anmeldung
    $pl = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\PasswordLess\Device"
    if (Test-Path $pl) { Set-ItemProperty $pl -Name DevicePasswordLessBuildVersion -Value 0 -Type DWord }
}

# ---------------------------------------------------------------- Verknuepfungen
Schritt "Verknuepfung zum Pausieren anlegen"
$pyw = Join-Path $py "pythonw.exe"
foreach ($ort in @([Environment]::GetFolderPath("CommonDesktopDirectory"), (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs"))) {
    $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $ort "ApoAid TV Bildschirm an-aus.lnk"))
    $lnk.TargetPath = $pyw
    $lnk.Arguments = "-m tvclient.windows --umschalten"
    $lnk.WorkingDirectory = $Daten
    $lnk.Description = "ApoAid TV: Vollbild-Anzeige pausieren bzw. fortsetzen"
    $lnk.IconLocation = "$env:SystemRoot\System32\imageres.dll,186"
    $lnk.Save()
    # Diagnose: Protokolle einsammeln (Zip auf dem Desktop)
    try {
        $dg = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $ort "ApoAid TV Diagnose.lnk"))
        $dg.TargetPath = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
        $dg.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$app\client\diagnose.ps1`""
        $dg.Description = "Protokolle von ApoAid TV einsammeln (Zip-Datei auf dem Desktop)"
        $dg.IconLocation = "$env:SystemRoot\System32\imageres.dll,76"
        $dg.Save()
    } catch {}
}
Copy-Item (Join-Path $quelle "windows\bildschirm-deinstallieren.ps1") $Ziel -Force -ErrorAction SilentlyContinue

Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
# gleich starten, wenn jemand angemeldet ist (sonst nach der naechsten Anmeldung)
try { Start-ScheduledTask -TaskName $Aufgabe } catch {}
Write-Host ""
Write-Host "Fertig! Dieser PC ist jetzt ein ApoAid-TV-Bildschirm." -ForegroundColor Green
Write-Host "  Nach jeder Anmeldung startet die Kampagne im Vollbild. Er erscheint im ApoAid-TV-Server unter Uebersicht."
Write-Host "  Pausieren: Alt+F4 druecken und innerhalb einer Minute 'ApoAid TV Bildschirm an-aus' auf dem Desktop doppelklicken."
Write-Host "  Entfernen: $Ziel\bildschirm-deinstallieren.ps1"
