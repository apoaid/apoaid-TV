# Startet die Einrichtung. Holt dafuer zuerst die neueste Fassung von GitHub (Zweig "stabil");
# ohne Internet wird die in ApoAidTV-Setup.exe eingebaute Fassung genommen.
param([string]$Eingebaut)
$skript = $Eingebaut
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $neu = Join-Path $env:TEMP "apoaidtv-setup.ps1"
    Invoke-WebRequest "https://raw.githubusercontent.com/apoaid/apoaid-tv/stabil/windows/setup.ps1" -OutFile $neu -UseBasicParsing -TimeoutSec 30
    if ((Get-Item $neu).Length -gt 10000) { $skript = $neu }
} catch {}
& $skript
