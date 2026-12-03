# ApoAid TV vom Windows-PC entfernen. Die Daten in C:\ProgramData\ApoAidTV bleiben erhalten
# (Medien, Layouts, Kampagnen) - bei Bedarf danach von Hand loeschen.
# Aufruf: PowerShell als Administrator ->  & "C:\Program Files\ApoAidTV\app\windows\deinstallieren.ps1"
$ErrorActionPreference = "Continue"
$Ziel = Join-Path $env:ProgramFiles "ApoAidTV"
Stop-ScheduledTask -TaskName "ApoAid TV" -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName "ApoAid TV" -Confirm:$false -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe' OR Name='ApoAidTV.exe'" |
    Where-Object { $_.ExecutablePath -like "$Ziel*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Get-NetFirewallRule -DisplayName "ApoAid TV*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
foreach ($ort in @([Environment]::GetFolderPath("CommonDesktopDirectory"), (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs"))) {
    foreach ($n in @("ApoAid TV.url", "ApoAid TV - SD-Karte bespielen.lnk", "ApoAid TV Diagnose.lnk")) { Remove-Item (Join-Path $ort $n) -ErrorAction SilentlyContinue }
}
Start-Sleep -Seconds 2
Remove-Item $Ziel -Recurse -Force -ErrorAction SilentlyContinue
Write-Host "ApoAid TV wurde entfernt. Daten liegen weiterhin in $env:ProgramData\ApoAidTV" -ForegroundColor Green
