# ApoAid TV Bildschirm von diesem Windows-PC entfernen (Aufruf als Administrator).
# Die automatische Anmeldung wird wieder ausgeschaltet. Der Zwischenspeicher (daten) bleibt liegen,
# bei Bedarf von Hand loeschen: C:\ProgramData\ApoAidTV-Bildschirm
$ErrorActionPreference = "Continue"
$Ziel = Join-Path $env:ProgramData "ApoAidTV-Bildschirm"
Unregister-ScheduledTask -TaskName "ApoAid TV Bildschirm" -Confirm:$false -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.ExecutablePath -like "$Ziel*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Get-CimInstance Win32_Process -Filter "Name='msedge.exe' OR Name='chrome.exe'" |
    Where-Object { $_.CommandLine -like "*ApoAidTV-Bildschirm*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Get-NetFirewallRule -DisplayName "ApoAidTV-Bildschirm*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
foreach ($ort in @([Environment]::GetFolderPath("CommonDesktopDirectory"), (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs"))) {
    foreach ($n in @("ApoAid TV Bildschirm an-aus.lnk", "ApoAid TV Diagnose.lnk")) { Remove-Item (Join-Path $ort $n) -ErrorAction SilentlyContinue }
}
$wl = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon"
Set-ItemProperty $wl -Name AutoAdminLogon -Value "0" -ErrorAction SilentlyContinue
Remove-ItemProperty $wl -Name DefaultPassword -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
foreach ($t in @("app", "python")) { Remove-Item (Join-Path $Ziel $t) -Recurse -Force -ErrorAction SilentlyContinue }
Write-Host "ApoAid TV Bildschirm wurde entfernt. Zwischenspeicher: $Ziel\daten" -ForegroundColor Green
