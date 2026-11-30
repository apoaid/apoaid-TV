; ApoAidTV-Setup.exe – kleines Startprogramm fuer die Einrichtung (setup.ps1 mit Fenstern).
; Bau: makensis setup.nsi  (im Ordner windows/setup-exe; setup.ps1 wird von ..\ genommen)
Unicode true
!include LogicLib.nsh
Name "ApoAid TV"
Caption "ApoAid TV - Einrichtung"
OutFile "ApoAidTV-Setup.exe"
!if /FileExists "apoaid.ico"
  Icon "apoaid.ico"
!endif
RequestExecutionLevel admin
SilentInstall silent
VIProductVersion "1.0.0.0"
VIAddVersionKey "ProductName" "ApoAid TV"
VIAddVersionKey "CompanyName" "ApoAid"
VIAddVersionKey "FileDescription" "ApoAid TV - Einrichtung"
VIAddVersionKey "FileVersion" "1.0.0.0"
VIAddVersionKey "ProductVersion" "1.0.0.0"
VIAddVersionKey "LegalCopyright" "saarcastic"

Section
  InitPluginsDir
  SetOutPath $PLUGINSDIR
  File "..\setup.ps1"
  File "start.ps1"
  ; immer die 64-bit-PowerShell nehmen (sonst landet das Programm unter "Program Files (x86)")
  StrCpy $0 "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
  ${IfNot} ${FileExists} $0
    StrCpy $0 "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"
  ${EndIf}
  ExecWait '"$0" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "$PLUGINSDIR\start.ps1" -Eingebaut "$PLUGINSDIR\setup.ps1"'
  SetOutPath $TEMP
SectionEnd
