# ApoAid TV - Server unter Windows installieren (oder aktualisieren)
#
# Aufruf in der PowerShell (am besten "Als Administrator ausfuehren"):
#
#   irm https://raw.githubusercontent.com/apoaid/apoaid-tv/stabil/windows/install.ps1 | iex
#
# Einfacher fuer Laien: ApoAidTV-Setup.exe (fuehrt mit Fenstern durch Server UND SD-Karten).
#
# Was passiert:
#   1. Python (eigene, abgeschlossene Kopie - veraendert kein vorhandenes Python) und ffmpeg werden
#      nach C:\Program Files\ApoAidTV geladen, das Programm von GitHub dazu.
#   2. Eine Windows-Aufgabe startet den Server bei jedem Hochfahren (auch ohne Anmeldung).
#   3. Die Windows-Firewall laesst die Bildschirme im Apothekennetz zu.
#   4. Auf dem Desktop liegt eine Verknuepfung "ApoAid TV". Im Netz: http://tv.local
# Die Daten (Medien, Layouts, Kampagnen) liegen in C:\ProgramData\ApoAidTV und bleiben bei
# Aktualisierung und Deinstallation erhalten.

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"     # macht Invoke-WebRequest deutlich schneller
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Repo      = if ($env:APOAIDTV_REPO) { $env:APOAIDTV_REPO } else { "apoaid/apoaid-tv" }
$Zweig     = if ($env:APOAIDTV_ZWEIG) { $env:APOAIDTV_ZWEIG } else { "stabil" }
$Ziel      = Join-Path $env:ProgramFiles "ApoAidTV"
$Daten     = Join-Path $env:ProgramData "ApoAidTV"
$FfUrls    = @("https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
               "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip")
$Aufgabe   = "ApoAid TV"
$ExeName   = "ApoAidTV.exe"     # so heisst der Server im Task-Manager
$PopplerApi = "https://api.github.com/repos/oschwartz10612/poppler-windows/releases/latest"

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

# Ja/Nein-Frage. APOAIDTV_JA=1 beantwortet alles mit der Vorgabe (fuer unbeaufsichtigte Installation).
function Frage($text, $vorgabe) {
    if ($env:APOAIDTV_JA) { return $vorgabe }
    $hinweis = if ($vorgabe) { "[J/n]" } else { "[j/N]" }
    while ($true) {
        try { $a = Read-Host "$text $hinweis" } catch { return $vorgabe }
        $a = "$a".Trim().ToLower()
        if ($a -eq "") { return $vorgabe }
        if ($a -in @("j", "ja", "y", "yes")) { return $true }
        if ($a -in @("n", "nein", "no")) { return $false }
        Write-Host "   Bitte j (ja) oder n (nein) eingeben."
    }
}

# ---------------------------------------------------------------- Administratorrechte
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
         ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Write-Host "Fuer die Installation werden Administratorrechte benoetigt - Windows fragt gleich nach." -ForegroundColor Yellow
    $befehl = "irm https://raw.githubusercontent.com/$Repo/$Zweig/windows/install.ps1 | iex"
    if ($PSCommandPath) { $befehl = "& '$PSCommandPath'" }
    Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -NoExit -Command $befehl"
    return
}

Write-Host "ApoAid TV - Installation" -ForegroundColor Green
if ($Bits -ne "amd64") {
    Write-Host "Der ApoAid-TV-Server braucht ein 64-bit-Windows (das Videowerkzeug ffmpeg gibt es nur so)." -ForegroundColor Red
    Write-Host "Als Schaufenster-Bildschirm geht dieser PC trotzdem (windows\bildschirm-install.ps1)."
    throw "32-bit-Windows wird fuer den Server nicht unterstuetzt"
}

# ---------------------------------------------------------------- schon installiert?
$altVersion = Join-Path $Ziel "app\VERSION"
if (Test-Path $altVersion) {
    $v = (Get-Content $altVersion -ErrorAction SilentlyContinue | Select-Object -First 1)
    Write-Host ""
    Write-Host "Auf diesem PC ist ApoAid TV schon installiert (Version $v)." -ForegroundColor Yellow
    Write-Host "Beim Ueberschreiben wird das Programm erneuert. Ihre Daten (Medien, Layouts, Kampagnen,"
    Write-Host "Bildschirme, Passwort) in $Daten bleiben erhalten."
    if (-not (Frage "Vorhandene Version ueberschreiben?" $true)) {
        Write-Host "Nichts geaendert. Die Installation wurde abgebrochen."
        return
    }
}

# ---------------------------------------------------------------- laeuft schon ein Server im Netz?
# Zwei Server in einem Netz wuerden sich um die Bildschirme streiten (beide heissen tv.local).
# Suche wie die Bildschirme: UDP-Rundruf "APOAIDTV-SUCHE" an Port 47820, drei Sekunden auf Antworten warten.
function Andere-Server {
    $eigene = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | ForEach-Object { $_.IPAddress })
    $ziele = @("255.255.255.255")
    foreach ($a in (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
                    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" -and $_.PrefixLength -ge 8 })) {
        $b = ([Net.IPAddress]$a.IPAddress).GetAddressBytes(); [Array]::Reverse($b)
        $ip = [BitConverter]::ToUInt32($b, 0)
        $host_teil = [uint32]([math]::Pow(2, 32 - $a.PrefixLength) - 1)
        $bc = [BitConverter]::GetBytes([uint32](($ip - ($ip % ($host_teil + 1))) + $host_teil)); [Array]::Reverse($bc)
        $ziele += ([Net.IPAddress]$bc).ToString()
    }
    $gefunden = @{}
    $udp = New-Object Net.Sockets.UdpClient
    try {
        $udp.EnableBroadcast = $true
        $udp.Client.ReceiveTimeout = 400
        $text = [Text.Encoding]::ASCII.GetBytes("APOAIDTV-SUCHE")
        foreach ($z in ($ziele | Select-Object -Unique)) { try { [void]$udp.Send($text, $text.Length, $z, 47820) } catch {} }
        $ende = (Get-Date).AddSeconds(3)
        while ((Get-Date) -lt $ende) {
            try {
                $absender = New-Object Net.IPEndPoint([Net.IPAddress]::Any, 0)
                $roh = $udp.Receive([ref]$absender)
                $ip = $absender.Address.ToString()
                if ($eigene -contains $ip -or $gefunden.ContainsKey($ip)) { continue }
                $info = [Text.Encoding]::UTF8.GetString($roh) | ConvertFrom-Json
                if ($info.apoaidtv) { $gefunden[$ip] = $info }
            } catch {}
        }
    } finally { $udp.Close() }
    return $gefunden
}
if (-not $env:APOAIDTV_TROTZDEM) {
    Schritt "Pruefen, ob im Netzwerk schon ein ApoAid-TV-Server laeuft"
    $andere = Andere-Server
    if ($andere.Count) {
        Write-Host ""
        Write-Host "ACHTUNG: Im Netzwerk laeuft bereits ein ApoAid-TV-Server:" -ForegroundColor Red
        foreach ($ip in $andere.Keys) {
            $info = $andere[$ip]
            $name = $info.rechner
            if (-not $name) { try { $name = ([Net.Dns]::GetHostEntry($ip)).HostName } catch { $name = "(Name unbekannt)" } }
            $port = if ($info.port -and $info.port -ne 80) { ":" + $info.port } else { "" }
            Write-Host ("   Computer: {0}   IP-Adresse: {1}   Oberflaeche: http://{1}{2}" -f $name, $ip, $port) -ForegroundColor Red
        }
        Write-Host ""
        Write-Host "Zwei Server in einem Netz stoeren sich gegenseitig (beide heissen tv.local, die Bildschirme"
        Write-Host "wuerden mal den einen, mal den anderen nehmen). Empfohlen: den vorhandenen Server benutzen oder"
        Write-Host "ihn dort zuerst deinstallieren (windows\deinstallieren.ps1) bzw. ausschalten."
        Write-Host ""
        if (-not (Frage "Trotzdem hier installieren?" $false)) {
            Write-Host "Die Installation wurde abgebrochen."
            return
        }
        # Sicherheitsfrage: zwei laufende Server fuehren zu ernsthaften Problemen
        Write-Host ""
        Write-Host "Laufen zwei Server gleichzeitig, holen sich die Bildschirme ihre Inhalte mal hier, mal dort:" -ForegroundColor Yellow
        Write-Host "falsche oder wechselnde Kampagnen, verlorene Einstellungen. Das kann zu ernsthaften Problemen fuehren." -ForegroundColor Yellow
        if (-not (Frage "Ist der andere Server WIRKLICH abgeschaltet?" $false)) {
            Write-Host "Die Installation wurde abgebrochen. Bitte zuerst den anderen Server abschalten oder deinstallieren."
            return
        }
        # nachpruefen, ob er wirklich nicht mehr antwortet
        Schritt "Erneut pruefen, ob der andere Server noch antwortet"
        $nochda = Andere-Server
        if ($nochda.Count) {
            Write-Host ""
            Write-Host "Der andere Server antwortet IMMER NOCH:" -ForegroundColor Red
            foreach ($ip in $nochda.Keys) { Write-Host ("   IP-Adresse: {0}" -f $ip) -ForegroundColor Red }
            Write-Host "Er ist also nicht abgeschaltet. Empfohlen: abbrechen und ihn zuerst abschalten." -ForegroundColor Red
            if (-not (Frage "Trotz laufendem zweiten Server wirklich installieren?" $false)) {
                Write-Host "Die Installation wurde abgebrochen."
                return
            }
            Write-Host "   Es wird trotzdem installiert. Bitte den anderen Server unbedingt abschalten!" -ForegroundColor Yellow
        } else {
            Write-Host "   Der andere Server antwortet nicht mehr - gut."
        }
    } else {
        Write-Host "   Kein anderer Server gefunden."
    }
}
$tmp = Join-Path $env:TEMP ("apoaidtv-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Force -Path $tmp, $Ziel, $Daten | Out-Null

# laufenden Server anhalten (bei einer Aktualisierung)
if (Get-ScheduledTask -TaskName $Aufgabe -ErrorAction SilentlyContinue) {
    Schritt "Laufenden Server anhalten"
    Stop-ScheduledTask -TaskName $Aufgabe -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe' OR Name='$ExeName'" |
        Where-Object { $_.ExecutablePath -like "$Ziel*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
    Start-Sleep -Seconds 2
}

# ---------------------------------------------------------------- Python
$py = Join-Path $Ziel "python"
Laufzeit-Pruefen
if (-not (Test-Path (Join-Path $py "pythonw.exe"))) {
    Schritt "Python $PyVersion laden"
    Invoke-WebRequest $PyUrl -OutFile "$tmp\python.zip" -UseBasicParsing
    Entpacken "$tmp\python.zip" $py
}
# Suchpfad: das Programm liegt in ..\app\server
$pth = Get-ChildItem $py -Filter "python*._pth" | Select-Object -First 1
$zeilen = Get-Content $pth.FullName | Where-Object { $_ -notmatch "app\\server" }
Set-Content $pth.FullName -Value (@($zeilen) + "..\app\server") -Encoding ASCII

# ---------------------------------------------------------------- Programm
Schritt "Programm laden ($Repo, Zweig $Zweig)"
$app = Join-Path $Ziel "app"
$quelle = $null
if ($PSCommandPath) {
    # aus einem entpackten Projektordner gestartet -> diesen nehmen
    $kandidat = Split-Path (Split-Path $PSCommandPath -Parent) -Parent
    if (Test-Path (Join-Path $kandidat "server\tvserver")) { $quelle = $kandidat }
}
if (-not $quelle) {
    Invoke-WebRequest "https://github.com/$Repo/archive/refs/heads/$Zweig.zip" -OutFile "$tmp\app.zip" -UseBasicParsing
    Entpacken "$tmp\app.zip" "$tmp\app"
    $quelle = (Get-ChildItem "$tmp\app" -Directory | Select-Object -First 1).FullName
}
# ffmpeg und poppler bei einer Aktualisierung behalten
$ffAlt = Join-Path $app "ffmpeg"
if (Test-Path $ffAlt) { Move-Item $ffAlt "$tmp\ffmpeg-alt" -Force }
$popAlt = Join-Path $app "poppler"
if (Test-Path $popAlt) { Move-Item $popAlt "$tmp\poppler-alt" -Force }
if (Test-Path $app) { Remove-Item $app -Recurse -Force }
New-Item -ItemType Directory -Force -Path $app | Out-Null
foreach ($teil in @("server", "client", "gemeinsam", "VERSION", "windows")) {
    Copy-Item (Join-Path $quelle $teil) -Destination $app -Recurse -Force
}
if (Test-Path "$tmp\ffmpeg-alt") { Move-Item "$tmp\ffmpeg-alt" $ffAlt -Force }
if (Test-Path "$tmp\poppler-alt") { Move-Item "$tmp\poppler-alt" $popAlt -Force }

# ---------------------------------------------------------------- ffmpeg
$ffBin = Join-Path $app "ffmpeg\bin"
if (-not (Test-Path (Join-Path $ffBin "ffmpeg.exe"))) {
    Schritt "ffmpeg laden (ca. 120 MB, einmalig)"
    $geladen = $false
    foreach ($url in $FfUrls) {
        try {
            Invoke-WebRequest $url -OutFile "$tmp\ffmpeg.zip" -UseBasicParsing
            $geladen = $true; break
        } catch { Write-Host "   $url nicht erreichbar, versuche die naechste Quelle ..." }
    }
    if (-not $geladen) { throw "ffmpeg konnte nicht geladen werden." }
    Entpacken "$tmp\ffmpeg.zip" "$tmp\ffmpeg"
    New-Item -ItemType Directory -Force -Path $ffBin | Out-Null
    foreach ($exe in @("ffmpeg.exe", "ffprobe.exe")) {
        $f = Get-ChildItem "$tmp\ffmpeg" -Recurse -Filter $exe | Select-Object -First 1
        Copy-Item $f.FullName $ffBin -Force
    }
}

# ---------------------------------------------------------------- poppler (PDF -> Bilder)
$popBin = Join-Path $app "poppler\bin"
if (-not (Test-Path (Join-Path $popBin "pdftoppm.exe"))) {
    Schritt "PDF-Werkzeug (poppler) laden"
    try {
        $wc = New-Object Net.WebClient; $wc.Headers.Add("User-Agent", "ApoAidTV-Installer")
        $rel = $wc.DownloadString($PopplerApi) | ConvertFrom-Json
        $asset = $rel.assets | Where-Object { $_.name -like "*.zip" } | Select-Object -First 1
        Invoke-WebRequest $asset.browser_download_url -OutFile "$tmp\poppler.zip" -UseBasicParsing
        Entpacken "$tmp\poppler.zip" "$tmp\poppler"
        $exe = Get-ChildItem "$tmp\poppler" -Recurse -Filter "pdftoppm.exe" | Select-Object -First 1
        New-Item -ItemType Directory -Force -Path $popBin | Out-Null
        Copy-Item (Join-Path $exe.DirectoryName "*") $popBin -Recurse -Force
    } catch {
        Write-Host "   poppler nicht geladen ($($_.Exception.Message)) - PDFs gehen erst nach erneuter Installation." -ForegroundColor Yellow
    }
}

# ---------------------------------------------------------------- eigener Prozessname
# Im Task-Manager soll "ApoAid TV Server" stehen statt "Python": ein kleines eigenes Programm
# ApoAidTV.exe (mit dem C#-Compiler, den Windows mitbringt, hier uebersetzt) laedt Python in den
# eigenen Prozess. pythonw.exe selbst bleibt unveraendert (seine Signatur bleibt gueltig).
# Klappt das nicht, wird pythonw.exe einfach unter dem Namen ApoAidTV.exe kopiert.
$pyw = Join-Path $py $ExeName
$pyDll = (Get-ChildItem $py -Filter "python3*.dll" | Where-Object { $_.Name -match '^python3\d+\.dll$' } | Select-Object -First 1).Name
$startCode = @"
using System;
using System.Reflection;
using System.Runtime.InteropServices;
[assembly: AssemblyTitle("ApoAid TV Server")]
[assembly: AssemblyProduct("ApoAid TV")]
[assembly: AssemblyCompany("ApoAid")]
[assembly: AssemblyFileVersion("1.0.0.0")]
public static class ApoAidTVStart {
    [DllImport("$pyDll", CallingConvention = CallingConvention.Cdecl, CharSet = CharSet.Unicode)]
    static extern int Py_Main(int argc, [MarshalAs(UnmanagedType.LPArray, ArraySubType = UnmanagedType.LPWStr)] string[] argv);
    public static int Main(string[] args) {
        string[] a = new string[args.Length + 1];
        a[0] = System.Diagnostics.Process.GetCurrentProcess().MainModule.FileName;
        Array.Copy(args, 0, a, 1, args.Length);
        return Py_Main(a.Length, a);
    }
}
"@
$eigenesExe = $false
try {
    Remove-Item $pyw -Force -ErrorAction SilentlyContinue
    $cp = New-Object System.CodeDom.Compiler.CompilerParameters
    $cp.GenerateExecutable = $true
    $cp.GenerateInMemory = $false
    $cp.OutputAssembly = $pyw
    $cp.CompilerOptions = "/target:winexe /platform:x64 /optimize"
    Add-Type -TypeDefinition $startCode -CompilerParameters $cp -ErrorAction Stop
    $probe = Start-Process $pyw -ArgumentList '-c "raise SystemExit(7)"' -WorkingDirectory $py -Wait -PassThru
    $eigenesExe = ($probe.ExitCode -eq 7)
} catch {}
if (-not $eigenesExe) {
    Write-Host "   Eigener Programmstart nicht moeglich - nehme eine Kopie von pythonw.exe." -ForegroundColor DarkGray
    Copy-Item (Join-Path $py "pythonw.exe") $pyw -Force
}

# ---------------------------------------------------------------- Port 80 frei?
$port = 80
$belegt = Get-NetTCPConnection -LocalPort 80 -State Listen -ErrorAction SilentlyContinue
if ($belegt) {
    $wer = ($belegt | ForEach-Object { (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName }) -join ", "
    if ($wer -notmatch "python|ApoAidTV") {
        $port = 8080
        Write-Host "   Port 80 ist schon belegt ($wer) - ApoAid TV nimmt Port 8080." -ForegroundColor Yellow
    }
}

# ---------------------------------------------------------------- Firewall
Schritt "Windows-Firewall: Bildschirme im Netzwerk zulassen"
Get-NetFirewallRule -DisplayName "ApoAid TV*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName "ApoAid TV (Server)" -Direction Inbound -Program $pyw -Action Allow -Profile Any `
    -Description "ApoAid TV: Weboberflaeche, tv.local (mDNS) und Bildschirm-Suche" | Out-Null

# ---------------------------------------------------------------- Autostart
Schritt "Autostart beim Hochfahren einrichten"
$aktion = New-ScheduledTaskAction -Execute $pyw -Argument "-m tvserver --port $port" -WorkingDirectory (Join-Path $app "server")
$ausloeser = New-ScheduledTaskTrigger -AtStartup
$wer = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$regeln = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $Aufgabe -Action $aktion -Trigger $ausloeser -Principal $wer -Settings $regeln `
    -Description "ApoAid TV - Server fuer die Bildschirme in der Apotheke" -Force | Out-Null
Start-ScheduledTask -TaskName $Aufgabe

# ---------------------------------------------------------------- Verknuepfungen
$adresse = if ($port -eq 80) { "http://localhost" } else { "http://localhost:$port" }
$inhalt = "[InternetShortcut]`r`nURL=$adresse`r`n"
foreach ($ort in @([Environment]::GetFolderPath("CommonDesktopDirectory"), (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs"))) {
    Set-Content -Path (Join-Path $ort "ApoAid TV.url") -Value $inhalt -Encoding ASCII
    # zweite Verknuepfung: SD-Karte fuer einen weiteren Bildschirm bespielen
    try {
        $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $ort "ApoAid TV - SD-Karte bespielen.lnk"))
        $lnk.TargetPath = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
        $lnk.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$app\windows\setup.ps1`" -NurKarte"
        $lnk.WorkingDirectory = "$app\windows"
        $lnk.Description = "SD-Karte fuer einen weiteren ApoAid-TV-Bildschirm (Raspberry Pi) bespielen"
        $lnk.IconLocation = "$env:SystemRoot\System32\imageres.dll,26"
        $lnk.Save()
    } catch {}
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

# ---------------------------------------------------------------- pruefen
Schritt "Pruefen"
# 127.0.0.1 statt localhost (das waere zuerst IPv6) und ohne Proxy; der erste Start dauert etwas,
# weil der Virenscanner Python prueft.
[Net.WebRequest]::DefaultWebProxy = New-Object Net.WebProxy
$pruef = if ($port -eq 80) { "http://127.0.0.1" } else { "http://127.0.0.1:$port" }
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 2
    try { $r = Invoke-RestMethod "$pruef/api/gesund" -TimeoutSec 5; if ($r.ok) { $ok = $true; break } } catch { $letzter = $_.Exception.Message }
}
Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
Write-Host ""
if ($ok) {
    $netz = if ($port -eq 80) { "http://tv.local" } else { "http://tv.local:$port" }
    Write-Host "Fertig! ApoAid TV laeuft." -ForegroundColor Green
    Write-Host "  Auf diesem PC:          $adresse   (Verknuepfung 'ApoAid TV' auf dem Desktop)"
    Write-Host "  Im Apotheken-Netzwerk:  $netz"
    Write-Host "  Daten:                  $Daten"
    Write-Host "Beim ersten Oeffnen legen Sie das Passwort fuer die Oberflaeche fest."
    if (-not $env:APOAIDTV_KEIN_BROWSER) { Start-Process $adresse }
} else {
    Write-Host "Der Server antwortet noch nicht ($pruef): $letzter" -ForegroundColor Yellow
    Write-Host "Aufgabe: $((Get-ScheduledTask -TaskName $Aufgabe).State)"
    Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in 80, 8080, 8090 } |
        ForEach-Object { Write-Host ("Port {0} {1}: {2}" -f $_.LocalPort, $_.LocalAddress, (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).Path) }
    Write-Host "Protokoll: $Daten\protokoll.jsonl, Fehler: $Daten\server.log"
    Write-Host "Aufgabenplanung -> 'ApoAid TV' pruefen oder den PC neu starten."
}
