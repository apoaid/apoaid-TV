# Passwort der ApoAid-TV-Oberflaeche vergessen? Dieses Skript als Administrator ausfuehren.
# Danach http://tv.local oeffnen und ein neues Passwort festlegen. Alle Daten bleiben erhalten.
$Ziel = Join-Path $env:ProgramFiles "ApoAidTV"
Stop-ScheduledTask -TaskName "ApoAid TV" -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='ApoAidTV.exe'" | Where-Object { $_.ExecutablePath -like "$Ziel*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep -Seconds 2
& (Join-Path $Ziel "python\python.exe") -m tvserver --passwort-zuruecksetzen
Start-ScheduledTask -TaskName "ApoAid TV"
