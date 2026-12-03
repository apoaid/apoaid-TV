# ApoAid TV - Diagnose: sammelt Protokolle, Systemangaben und ein Bildschirmfoto in eine Zip-Datei
# auf dem Desktop. Funktioniert auf dem Schaufenster-PC und auf dem Server-PC (Windows 8.1 / PowerShell 4).
# Passwoerter, Schluessel und WLAN-Kennwoerter werden vorher unkenntlich gemacht.
$ErrorActionPreference = "Continue"
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
try { Add-Type -AssemblyName System.IO.Compression.FileSystem } catch {}

$stempel = Get-Date -Format "yyyyMMdd-HHmm"
$tmp = Join-Path $env:TEMP "ApoAidTV-Diagnose-$stempel"
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
$bs  = Join-Path $env:ProgramData "ApoAidTV-Bildschirm"
$srv = Join-Path $env:ProgramData "ApoAidTV"

# Datei kopieren, auch wenn sie gerade beschrieben wird; bei grossen Dateien nur das Ende
function Kopiere($quelle, $name, $hoechstens = 3000000) {
    if (-not (Test-Path $quelle)) { return }
    try {
        $f = [IO.File]::Open($quelle, "Open", "Read", "ReadWrite")
        $start = [Math]::Max(0, $f.Length - $hoechstens)
        [void]$f.Seek($start, "Begin")
        $puffer = New-Object byte[] ($f.Length - $start)
        [void]$f.Read($puffer, 0, $puffer.Length); $f.Close()
        $text = [Text.Encoding]::UTF8.GetString($puffer)
        # Geheimes unkenntlich machen
        $text = [regex]::Replace($text, '("[^"]*(passw|password|hash|psk|token|secret|schluessel|key)[^"]*"\s*:\s*)"[^"]*"', '$1"***"', "IgnoreCase")
        [IO.File]::WriteAllText((Join-Path $tmp $name), $text, (New-Object Text.UTF8Encoding $false))
    } catch { Add-Content (Join-Path $tmp "fehler-beim-sammeln.txt") "$quelle : $($_.Exception.Message)" }
}

# ---- Schaufenster-PC (Bildschirm)
$d = Join-Path $bs "daten"
Kopiere (Join-Path $d "waechter.log")     "bildschirm-waechter.log"
Kopiere (Join-Path $d "bildschirm.log")   "bildschirm-dienst.log"
Kopiere (Join-Path $d "bildschirm.log.1") "bildschirm-dienst-alt.log" 1000000
Kopiere (Join-Path $d "edge.log")         "edge.log"
Kopiere (Join-Path $d "browser\chrome_debug.log") "edge-debug.log"
Kopiere (Join-Path $d "config.json")      "bildschirm-config.json"
Kopiere (Join-Path $d "plan.json")        "bildschirm-plan.json" 2000000
Kopiere (Join-Path $bs "app\VERSION")     "bildschirm-version.txt"
# ---- Server
Kopiere (Join-Path $srv "server.log")          "server.log"
Kopiere (Join-Path $srv "protokoll.jsonl")     "server-protokoll.jsonl" 2000000
Kopiere (Join-Path $srv "aktualisierung.log")  "server-aktualisierung.log"
Kopiere (Join-Path $env:ProgramFiles "ApoAidTV\app\VERSION") "server-version.txt"

# ---- Systemangaben
$s = New-Object Text.StringBuilder
function Zeile($t) { [void]$s.AppendLine($t) }
Zeile "ApoAid TV Diagnose  $(Get-Date -Format 'dd.MM.yyyy HH:mm:ss')"
try {
    $os = Get-WmiObject Win32_OperatingSystem
    Zeile "Windows: $($os.Caption) $($os.Version) $($os.OSArchitecture), RAM $([math]::Round($os.TotalVisibleMemorySize/1MB,1)) GB, frei $([math]::Round($os.FreePhysicalMemory/1MB,1)) GB"
    Zeile "Gestartet: $($os.ConvertToDateTime($os.LastBootUpTime))"
} catch {}
try { Get-WmiObject Win32_Processor | ForEach-Object { Zeile "Prozessor: $($_.Name)" } } catch {}
try { Get-WmiObject Win32_VideoController | ForEach-Object { Zeile "Grafik: $($_.Name), Treiber $($_.DriverVersion) vom $($_.DriverDate), $($_.CurrentHorizontalResolution)x$($_.CurrentVerticalResolution)" } } catch {}
try { [Windows.Forms.Screen]::AllScreens | ForEach-Object { Zeile "Bildschirm: $($_.DeviceName) $($_.Bounds.Width)x$($_.Bounds.Height) primaer=$($_.Primary)" } } catch {}
foreach ($exe in @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
                   "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe", "$env:ProgramFiles\Google\Chrome\Application\chrome.exe")) {
    if ($exe -and (Test-Path $exe)) { Zeile "Browser: $exe  Version $((Get-Item $exe).VersionInfo.ProductVersion)" }
}
foreach ($py in @("$bs\python\python.exe", "$env:ProgramFiles\ApoAidTV\python\python.exe")) {
    if (Test-Path $py) { Zeile "Python: $py  $((& $py --version) 2>&1)" }
}
Zeile ""
Zeile "== Laufende Programme"
try {
    Get-WmiObject Win32_Process | Where-Object { $_.Name -match "msedge|chrome|python" } |
        ForEach-Object { Zeile ("{0,-14} PID {1,-6} {2}" -f $_.Name, $_.ProcessId, ($_.CommandLine -replace '\s+', ' ').Substring(0, [Math]::Min(300, ($_.CommandLine + "").Length))) }
} catch {}
Zeile ""
Zeile "== Windows-Aufgaben"
try { Get-ScheduledTask -TaskName "ApoAid TV*" | ForEach-Object { Zeile "$($_.TaskName): $($_.State)" } } catch { Zeile "(nicht lesbar)" }
Zeile ""
Zeile "== Erreichbarkeit"
foreach ($url in @("http://127.0.0.1:8765/api/anzeige/zustand", "http://127.0.0.1/api/gesund", "http://127.0.0.1:8080/api/gesund")) {
    try {
        $r = Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 5
        $inh = $r.Content; if ($inh.Length -gt 1500) { $inh = $inh.Substring(0, 1500) + " ..." }
        $inh = [regex]::Replace($inh, '("[^"]*(passw|password|hash|psk|token|secret)[^"]*"\s*:\s*)"[^"]*"', '$1"***"', "IgnoreCase")
        Zeile "$url -> $($r.StatusCode): $inh"
    } catch { Zeile "$url -> $($_.Exception.Message)" }
}
Zeile ""
Zeile "== Netzwerk"
try { Get-WmiObject Win32_NetworkAdapterConfiguration -Filter "IPEnabled=True" | ForEach-Object { Zeile "$($_.Description): $($_.IPAddress -join ', ')" } } catch {}
[IO.File]::WriteAllText((Join-Path $tmp "system.txt"), $s.ToString(), (New-Object Text.UTF8Encoding $false))

# ---- Bildschirmfoto (zeigt, was gerade zu sehen ist)
try {
    $b = [Windows.Forms.SystemInformation]::VirtualScreen
    $g = New-Object Drawing.Bitmap $b.Width, $b.Height
    $z = [Drawing.Graphics]::FromImage($g); $z.CopyFromScreen($b.Left, $b.Top, 0, 0, $g.Size)
    $g.Save((Join-Path $tmp "bildschirmfoto.png"), [Drawing.Imaging.ImageFormat]::Png)
} catch {}

# ---- Zip auf den Desktop
$desktop = [Environment]::GetFolderPath("Desktop")
$zip = Join-Path $desktop "ApoAidTV-Diagnose-$stempel.zip"
try {
    if (Test-Path $zip) { Remove-Item $zip -Force }
    [IO.Compression.ZipFile]::CreateFromDirectory($tmp, $zip)
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    [void][Windows.Forms.MessageBox]::Show("Die Diagnose liegt jetzt auf dem Desktop:`n`n$zip`n`nBitte diese Datei weitergeben. Passwoerter sind darin unkenntlich gemacht.",
        "ApoAid TV Diagnose", "OK", "Information")
    Start-Process explorer.exe "/select,`"$zip`""
} catch {
    [void][Windows.Forms.MessageBox]::Show("Die Zip-Datei liess sich nicht anlegen ($($_.Exception.Message)).`nDie Dateien liegen im Ordner:`n$tmp",
        "ApoAid TV Diagnose", "OK", "Warning")
    Start-Process explorer.exe "`"$tmp`""
}
