# ApoAid TV – Einrichtung mit Fenstern (fuer Laien)
#
# Wird von ApoAidTV-Setup.exe gestartet (oder spaeter ueber die Desktop-Verknuepfung
# "ApoAid TV - SD-Karte bespielen" mit -NurKarte). Fuehrt in Schritten durch:
#   1. Server auf diesem PC installieren oder aktualisieren (laedt das Installationsskript von GitHub)
#   2. SD-Karten fuer die Bildschirme (Raspberry Pi) bespielen: fertiges Image von GitHub laden,
#      auf die Karte schreiben und die WLAN-Daten dazulegen (Datei apoaidtv.txt).
param([switch]$NurKarte)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Repo  = if ($env:APOAIDTV_REPO)  { $env:APOAIDTV_REPO }  else { "apoaid/apoaid-tv" }
$Zweig = if ($env:APOAIDTV_ZWEIG) { $env:APOAIDTV_ZWEIG } else { "stabil" }
$InstallUrl = "https://raw.githubusercontent.com/$Repo/$Zweig/windows/install.ps1"
$BildschirmUrl = "https://raw.githubusercontent.com/$Repo/$Zweig/windows/bildschirm-install.ps1"
$ImageUrl   = "https://github.com/$Repo/releases/download/pi-image/ApoAidTV-Pi.img.zip"
$ShaUrl     = "$ImageUrl.sha256"
$Daten      = Join-Path $env:ProgramData "ApoAidTV"
$Ablage     = Join-Path $Daten "sd-karte"
$Installiert = Test-Path (Join-Path $env:ProgramFiles "ApoAidTV\app\VERSION")
$BsOrdner    = Join-Path $env:ProgramData "ApoAidTV-Bildschirm"
$BsInstalliert = Test-Path (Join-Path $BsOrdner "app")

# ---------------------------------------------------------------- Administratorrechte
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
         ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    $arg = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$PSCommandPath`""
    if ($NurKarte) { $arg += " -NurKarte" }
    Start-Process powershell -Verb RunAs -ArgumentList $arg
    return
}

Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()

# ---------------------------------------------------------------- Helfer in C#: Laden, Pruefsumme, Karte schreiben
# (laufen in einem eigenen Faden, damit das Fenster nicht einfriert; das Fenster fragt den Stand ab)
Add-Type -ReferencedAssemblies System.IO.Compression, System.IO.Compression.FileSystem -TypeDefinition @"
using System;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Threading;
using System.Security.Cryptography;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

public static class ApoSd {
    public static volatile string Fehler = null;
    public static volatile bool Fertig = false;
    public static volatile string Phase = "";
    public static long Erledigt = 0, Gesamt = 0;
    public static string Ergebnis = null;

    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern SafeFileHandle CreateFile(string name, uint access, uint share, IntPtr sec, uint disp, uint flags, IntPtr tmpl);

    static void Lauf(ThreadStart arbeit) {
        Fehler = null; Fertig = false; Erledigt = 0; Gesamt = 0; Ergebnis = null; Phase = "";
        Thread t = new Thread(() => {
            try { arbeit(); } catch (Exception e) { Fehler = e.Message; } finally { Fertig = true; }
        });
        t.IsBackground = true;
        t.Start();
    }

    public static void Laden(string url, string ziel) {
        Lauf(() => {
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            HttpWebRequest req = (HttpWebRequest)WebRequest.Create(url);
            req.UserAgent = "ApoAidTV-Setup";
            req.Timeout = 60000; req.ReadWriteTimeout = 120000;
            using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse()) {
                Gesamt = resp.ContentLength;
                using (Stream s = resp.GetResponseStream())
                using (FileStream f = File.Create(ziel + ".teil")) {
                    byte[] buf = new byte[1 << 20]; int n;
                    while ((n = s.Read(buf, 0, buf.Length)) > 0) { f.Write(buf, 0, n); Interlocked.Add(ref Erledigt, n); }
                }
            }
            if (File.Exists(ziel)) File.Delete(ziel);
            File.Move(ziel + ".teil", ziel);
        });
    }

    public static void Pruefsumme(string datei) {
        Lauf(() => {
            Gesamt = new FileInfo(datei).Length;
            using (SHA256 sha = SHA256.Create())
            using (FileStream f = File.OpenRead(datei)) {
                byte[] buf = new byte[1 << 20]; int n;
                while ((n = f.Read(buf, 0, buf.Length)) > 0) { sha.TransformBlock(buf, 0, n, null, 0); Interlocked.Add(ref Erledigt, n); }
                sha.TransformFinalBlock(buf, 0, 0);
                Ergebnis = BitConverter.ToString(sha.Hash).Replace("-", "").ToLowerInvariant();
            }
        });
    }

    static int Voll(Stream s, byte[] buf, int len) {
        int n = 0, r;
        while (n < len && (r = s.Read(buf, n, len - n)) > 0) n += r;
        return n;
    }

    // Image aus dem Zip direkt auf die Karte schreiben. Die ersten 1 MB (Partitionstabelle) kommen
    // zuletzt, damit Windows nicht schon waehrend des Schreibens Laufwerke einbindet. Danach wird
    // alles zurueckgelesen und verglichen.
    public static void Schreiben(string zip, int disk, long kartenGroesse) {
        Lauf(() => {
            const int B = 4 << 20, KOPF = 1 << 20;
            using (ZipArchive z = ZipFile.OpenRead(zip)) {
                ZipArchiveEntry e = null;
                foreach (ZipArchiveEntry x in z.Entries) if (x.FullName.EndsWith(".img", StringComparison.OrdinalIgnoreCase)) { e = x; break; }
                if (e == null) throw new Exception("Im Download steckt kein Karten-Image (.img).");
                long laenge = e.Length, gepolstert = (laenge + 4095) / 4096 * 4096;
                if (gepolstert > kartenGroesse) throw new Exception(String.Format("Die SD-Karte ist zu klein: gebraucht werden mindestens {0:0.0} GB.", laenge / 1e9));
                Gesamt = laenge * 2;
                SafeFileHandle h = CreateFile(@"\\.\PhysicalDrive" + disk, 0xC0000000, 3, IntPtr.Zero, 3, 0x80000000, IntPtr.Zero);
                if (h.IsInvalid) throw new Exception("Die SD-Karte laesst sich nicht oeffnen (Windows-Fehler " + Marshal.GetLastWin32Error() + "). Ist sie schreibgeschuetzt (Schiebeschalter an der Seite)?");
                using (FileStream d = new FileStream(h, FileAccess.ReadWrite, 1)) {
                    Phase = "schreiben";
                    byte[] kopf = new byte[KOPF], buf = new byte[B];
                    using (SHA256 soll = SHA256.Create()) {
                        using (Stream s = e.Open()) {
                            int k = Voll(s, kopf, KOPF);
                            soll.TransformBlock(kopf, 0, KOPF, null, 0);
                            Interlocked.Add(ref Erledigt, k);
                            d.Seek(KOPF, SeekOrigin.Begin);
                            while (true) {
                                int n = Voll(s, buf, B);
                                if (n == 0) break;
                                int m = n;
                                if (m % 4096 != 0) { int pad = 4096 - m % 4096; Array.Clear(buf, m, pad); m += pad; }
                                d.Write(buf, 0, m);
                                soll.TransformBlock(buf, 0, m, null, 0);
                                Interlocked.Add(ref Erledigt, n);
                                if (n < B) break;
                            }
                            d.Flush();
                            d.Seek(0, SeekOrigin.Begin);
                            d.Write(kopf, 0, KOPF);
                            d.Flush();
                        }
                        soll.TransformFinalBlock(buf, 0, 0);
                        Phase = "pruefen";
                        d.Seek(0, SeekOrigin.Begin);
                        using (SHA256 ist = SHA256.Create()) {
                            long rest = Math.Max(gepolstert, KOPF);
                            while (rest > 0) {
                                int n = (int)Math.Min(B, rest);
                                int r = Voll(d, buf, n);
                                if (r < n) throw new Exception("Die SD-Karte liefert beim Zuruecklesen zu wenig Daten.");
                                ist.TransformBlock(buf, 0, r, null, 0);
                                rest -= r;
                                Interlocked.Add(ref Erledigt, Math.Min(r, laenge));
                            }
                            ist.TransformFinalBlock(buf, 0, 0);
                            if (Convert.ToBase64String(ist.Hash) != Convert.ToBase64String(soll.Hash))
                                throw new Exception("Beim Pruefen stimmen die Daten auf der SD-Karte nicht. Die Karte ist vermutlich defekt - bitte eine andere nehmen.");
                        }
                    }
                }
            }
        });
    }
}
"@

# ---------------------------------------------------------------- Fenster und Bausteine
$schrift      = New-Object Drawing.Font("Segoe UI", 11)
$schriftFett  = New-Object Drawing.Font("Segoe UI", 11, [Drawing.FontStyle]::Bold)
$schriftTitel = New-Object Drawing.Font("Segoe UI", 17, [Drawing.FontStyle]::Bold)
$rot   = [Drawing.Color]::FromArgb(200, 16, 46)
$dunkel = [Drawing.Color]::FromArgb(31, 42, 51)

$form = New-Object Windows.Forms.Form
$form.Text = "ApoAid TV - Einrichtung"
$form.ClientSize = New-Object Drawing.Size(820, 640)
$form.StartPosition = "CenterScreen"
$form.FormBorderStyle = "FixedDialog"
$form.MaximizeBox = $false
$form.Font = $schrift
$form.BackColor = [Drawing.Color]::White

$kopf = New-Object Windows.Forms.Panel
$kopf.Dock = "Top"; $kopf.Height = 92; $kopf.BackColor = $rot
$kopfTitel = New-Object Windows.Forms.Label
$kopfTitel.ForeColor = [Drawing.Color]::White; $kopfTitel.Font = $schriftTitel
$kopfTitel.Location = New-Object Drawing.Point(28, 14); $kopfTitel.AutoSize = $true
$kopfSchritt = New-Object Windows.Forms.Label
$kopfSchritt.ForeColor = [Drawing.Color]::FromArgb(255, 220, 225)
$kopfSchritt.Location = New-Object Drawing.Point(30, 56); $kopfSchritt.AutoSize = $true
$kopf.Controls.AddRange(@($kopfTitel, $kopfSchritt))

$fuss = New-Object Windows.Forms.Panel
$fuss.Dock = "Bottom"; $fuss.Height = 70; $fuss.BackColor = [Drawing.Color]::FromArgb(246, 243, 238)
function Knopf($text, $x, $breite = 170) {
    $b = New-Object Windows.Forms.Button
    $b.Text = $text; $b.Size = New-Object Drawing.Size($breite, 40); $b.Location = New-Object Drawing.Point($x, 15)
    $b.FlatStyle = "System"
    $fuss.Controls.Add($b); return $b
}
$knopfAbbruch = Knopf "Abbrechen" 24 140
$knopfZurueck = Knopf "< Zurueck" 438 170
$knopfWeiter  = Knopf "Weiter >" 622 175
$knopfWeiter.Font = $schriftFett
$form.AcceptButton = $knopfWeiter

$inhalt = New-Object Windows.Forms.Panel
$inhalt.Location = New-Object Drawing.Point(0, 92); $inhalt.Size = New-Object Drawing.Size(820, 478); $inhalt.AutoScroll = $true   # zu viel Text (grosse Schrift eingestellt): Rollbalken statt abgeschnitten
$form.Controls.AddRange(@($inhalt, $kopf, $fuss))

$script:y = 0
function Leeren($titel, $schritt) {
    foreach ($c in @($inhalt.Controls)) { $c.Dispose() }
    $inhalt.Controls.Clear()
    $inhalt.AutoScrollPosition = New-Object Drawing.Point(0, 0)
    $kopfTitel.Text = $titel; $kopfSchritt.Text = $schritt
    $script:y = 22
    $knopfZurueck.Visible = $true; $knopfZurueck.Enabled = $true
    $knopfWeiter.Visible = $true; $knopfWeiter.Enabled = $true; $knopfWeiter.Text = "Weiter >"
    $knopfAbbruch.Text = "Abbrechen"; $knopfAbbruch.Enabled = $true
}
function Text($text, [switch]$Fett, $farbe = $null, $abstand = 12, $x = 30) {
    $l = New-Object Windows.Forms.Label
    $l.Text = $text; $l.AutoSize = $true; $l.MaximumSize = New-Object Drawing.Size((780 - $x), 0)
    $l.Location = New-Object Drawing.Point($x, $script:y)
    if ($Fett) { $l.Font = $schriftFett }
    if ($farbe) { $l.ForeColor = $farbe }
    $inhalt.Controls.Add($l)
    $script:y += $l.PreferredHeight + $abstand
    return $l
}
function Kasten($text, $farbe) {
    $l = New-Object Windows.Forms.Label
    $l.Text = $text; $l.AutoSize = $false; $l.Padding = New-Object Windows.Forms.Padding(10)
    $l.BackColor = $farbe; $l.Location = New-Object Drawing.Point(30, $script:y)
    $l.Width = 750
    $g = [Windows.Forms.TextRenderer]::MeasureText($text, $schrift, (New-Object Drawing.Size(728, 0)), [Windows.Forms.TextFormatFlags]::WordBreak)
    $l.Height = $g.Height + 22
    $inhalt.Controls.Add($l); $script:y += $l.Height + 12
    return $l
}
$gelb = [Drawing.Color]::FromArgb(255, 246, 214)
$hellrot = [Drawing.Color]::FromArgb(255, 232, 235)
$gruen = [Drawing.Color]::FromArgb(222, 245, 226)
function Balken {
    $p = New-Object Windows.Forms.ProgressBar
    $p.Location = New-Object Drawing.Point(30, $script:y); $p.Size = New-Object Drawing.Size(750, 28)
    $p.Maximum = 1000
    $inhalt.Controls.Add($p); $script:y += 40
    return $p
}
function GB($bytes) { "{0:0.0} GB" -f ($bytes / 1e9) }

# Seiten-Verlauf fuer "Zurueck"
$script:verlauf = New-Object Collections.ArrayList
$script:aktuell = $null
$script:weiter = $null
function Zeige($seite, [switch]$OhneVerlauf) {
    if ($script:aktuell -and -not $OhneVerlauf) { [void]$script:verlauf.Add($script:aktuell) }
    $script:aktuell = $seite
    & $seite
    $knopfZurueck.Enabled = $knopfZurueck.Enabled -and $script:verlauf.Count -gt 0
}
$knopfZurueck.Add_Click({
    if ($script:verlauf.Count) {
        $s = $script:verlauf[$script:verlauf.Count - 1]; $script:verlauf.RemoveAt($script:verlauf.Count - 1)
        $script:aktuell = $s; & $s
        $knopfZurueck.Enabled = $knopfZurueck.Enabled -and $script:verlauf.Count -gt 0
    }
})
$knopfWeiter.Add_Click({ if ($script:weiter) { & $script:weiter } })
$knopfAbbruch.Add_Click({ $form.Close() })
$form.Add_FormClosing({
    param($s, $e)
    if ($script:beschaeftigt) {
        $a = [Windows.Forms.MessageBox]::Show("Gerade laeuft noch etwas (Installation bzw. Schreiben der SD-Karte). Wirklich abbrechen?" +
            "`n`nEine halb beschriebene SD-Karte kann spaeter einfach noch einmal bespielt werden.",
            "ApoAid TV", "YesNo", "Warning", "Button2")
        if ($a -ne "Yes") { $e.Cancel = $true }
    }
})
$script:beschaeftigt = $false
$uhr = New-Object Windows.Forms.Timer
$uhr.Interval = 400
$script:tick = $null
$uhr.Add_Tick({ if ($script:tick) { & $script:tick } })
$uhr.Start()

# ================================================================ Seite: Willkommen
$seiteStart = {
    Leeren "Willkommen bei ApoAid TV" "Schaufenster-Bildschirme fuer Ihre Apotheke"
    $knopfZurueck.Visible = $false
    Text "Dieses Programm richtet alles fuer Sie ein - folgen Sie einfach den Schritten." -abstand 8 | Out-Null
    Text "So funktioniert ApoAid TV:" -Fett -abstand 2 | Out-Null
    Text ("  -  Dieser PC ist die Zentrale (der " + [char]0x201E + "Server" + [char]0x201C + "). Hier gestalten Sie im Browser, was die Bildschirme zeigen.`n" +
          "  -  An jedem Fernseher steckt ein kleiner Computer (Raspberry Pi) und holt sich die Inhalte von hier.`n" +
          "     Auch ein alter Windows-PC geht: dieses Programm dort ausfuehren (Windows 8.1 oder neuer).`n" +
          "  -  Der Server muss nicht immer laufen: die Bildschirme spielen auch weiter, wenn er aus ist.") -abstand 8 | Out-Null
    Text "Was Sie brauchen:" -Fett -abstand 2 | Out-Null
    Text ("  -  Internet (etwa 1-2 GB werden geladen) und etwa 20 Minuten Zeit`n" +
          "  -  je Bildschirm: Raspberry Pi 3, 4 oder 5 mit Netzteil, microSD-Karte (ab 16 GB), HDMI-Kabel, Kartenleser") -abstand 8 | Out-Null
    Text "Was moechten Sie tun?" -Fett -abstand 6 | Out-Null
    function Wahl($text) {
        $r = New-Object Windows.Forms.RadioButton
        $r.Text = $text; $r.Location = New-Object Drawing.Point(40, $script:y); $r.AutoSize = $true
        $r.MaximumSize = New-Object Drawing.Size(740, 0)
        $inhalt.Controls.Add($r); $script:y += $r.PreferredSize.Height + 8
        return $r
    }
    $script:rbAkt = Wahl $(if ($script:Installiert) { "Die Zentrale auf diesem PC auf den neuesten Stand bringen (danach SD-Karten bespielen)" }
                           else { "Dieser PC wird die Zentrale (Server): hier wird gestaltet (danach SD-Karten bespielen)" })
    $script:rbKarte = Wahl "Nur eine SD-Karte fuer einen Raspberry Pi bespielen"
    $script:rbSchaufenster = Wahl "Dieser PC steht im Schaufenster und zeigt die Kampagnen im Vollbild (statt eines Raspberry Pi)"
    $script:rbWeg = $null
    if ($script:Installiert -or $script:BsInstalliert) { $script:rbWeg = Wahl "ApoAid TV von diesem PC entfernen (deinstallieren)" }
    $script:rbAkt.Checked = $true
    $script:weiter = {
        if ($script:rbWeg -and $script:rbWeg.Checked) { Zeige $seiteEntfernen }
        elseif ($script:rbKarte.Checked) { Zeige $seiteKarte }
        elseif ($script:rbSchaufenster.Checked) { Zeige $seiteBildschirm }
        else { $script:installArt = "server"; Zeige $seitePruefen }
    }
}

# ================================================================ Seite: Deinstallieren
function Entferne-Server($mitDaten) {
    $ziel = Join-Path $env:ProgramFiles "ApoAidTV"
    Stop-ScheduledTask -TaskName "ApoAid TV" -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName "ApoAid TV" -Confirm:$false -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe' OR Name='ApoAidTV.exe'" |
        Where-Object { $_.ExecutablePath -like "$ziel*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Get-NetFirewallRule -DisplayName "ApoAid TV*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue
    foreach ($ort in @([Environment]::GetFolderPath("CommonDesktopDirectory"), (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs"))) {
        foreach ($n in @("ApoAid TV.url", "ApoAid TV - SD-Karte bespielen.lnk", "ApoAid TV Diagnose.lnk")) { Remove-Item (Join-Path $ort $n) -ErrorAction SilentlyContinue }
    }
    Start-Sleep -Seconds 2
    Remove-Item $ziel -Recurse -Force -ErrorAction SilentlyContinue
    if ($mitDaten) { Remove-Item $Daten -Recurse -Force -ErrorAction SilentlyContinue }
    else { Remove-Item $Ablage -Recurse -Force -ErrorAction SilentlyContinue }   # nur das zwischengespeicherte Karten-Image
    return -not (Test-Path (Join-Path $ziel "app"))
}
function Entferne-Bildschirm($mitDaten) {
    Stop-ScheduledTask -TaskName "ApoAid TV Bildschirm" -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName "ApoAid TV Bildschirm" -Confirm:$false -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
        Where-Object { $_.ExecutablePath -like "$BsOrdner*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Get-CimInstance Win32_Process -Filter "Name='msedge.exe' OR Name='chrome.exe'" |
        Where-Object { $_.CommandLine -like "*ApoAidTV-Bildschirm*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Get-NetFirewallRule -DisplayName "ApoAidTV-Bildschirm*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue
    foreach ($ort in @([Environment]::GetFolderPath("CommonDesktopDirectory"), (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs"))) {
        foreach ($n in @("ApoAid TV Bildschirm an-aus.lnk", "ApoAid TV Diagnose.lnk")) { Remove-Item (Join-Path $ort $n) -ErrorAction SilentlyContinue }
    }
    Remove-Item (Join-Path ([Environment]::GetFolderPath("Desktop")) "ApoAid TV Diagnose.lnk") -ErrorAction SilentlyContinue
    $wl = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon"
    Set-ItemProperty $wl -Name AutoAdminLogon -Value "0" -ErrorAction SilentlyContinue
    Remove-ItemProperty $wl -Name DefaultPassword -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    if ($mitDaten) { Remove-Item $BsOrdner -Recurse -Force -ErrorAction SilentlyContinue }
    else { foreach ($t in @("app", "python")) { Remove-Item (Join-Path $BsOrdner $t) -Recurse -Force -ErrorAction SilentlyContinue } }
    return -not (Test-Path (Join-Path $BsOrdner "app"))
}
$seiteEntfernen = {
    Leeren "ApoAid TV entfernen" "Deinstallieren"
    Text "Was soll von diesem PC entfernt werden?" -Fett -abstand 6 | Out-Null
    $script:cbServer = $null; $script:cbBs = $null
    function Haken($text, $x = 40) {
        $c = New-Object Windows.Forms.CheckBox
        $c.Text = $text; $c.Location = New-Object Drawing.Point($x, $script:y); $c.AutoSize = $true
        $c.MaximumSize = New-Object Drawing.Size((780 - $x), 0)
        $inhalt.Controls.Add($c); $script:y += $c.PreferredSize.Height + 8
        return $c
    }
    if ($script:Installiert) { $script:cbServer = Haken "Die Zentrale (Server) mit Programm, Autostart, Firewall-Regel und Desktop-Verknuepfungen"; $script:cbServer.Checked = $true }
    if ($script:BsInstalliert) { $script:cbBs = Haken "Das Bildschirm-Programm (Schaufenster-PC). Die automatische Anmeldung wird wieder ausgeschaltet."; $script:cbBs.Checked = $true }
    $script:y += 6
    $script:cbDaten = Haken "Auch alle Daten loeschen (Medien, Layouts, Kampagnen, Einstellungen, Passwort)" 40
    $script:cbDaten.ForeColor = $rot
    Text ("Ohne diesen Haken bleiben die Daten in " + $Daten + " liegen. Bei einer spaeteren Neuinstallation ist dann alles wieder da. " +
          "Backups am eingestellten Backup-Ziel (USB-Stick, Netzwerk, WebDAV) werden nie geloescht.") -farbe ([Drawing.Color]::DimGray) -x 62 | Out-Null
    Kasten ("Die Bildschirme (Raspberry Pi) spielen weiter, was sie zuletzt bekommen haben, " +
            "erhalten aber nichts Neues mehr, bis wieder eine Zentrale laeuft.") $gelb | Out-Null
    $knopfWeiter.Text = "Entfernen"
    $script:weiter = {
        $s = $script:cbServer -and $script:cbServer.Checked; $b = $script:cbBs -and $script:cbBs.Checked
        if (-not ($s -or $b)) { [void][Windows.Forms.MessageBox]::Show("Bitte ankreuzen, was entfernt werden soll.", "ApoAid TV"); return }
        $frage = "ApoAid TV jetzt von diesem PC entfernen?"
        if ($script:cbDaten.Checked) { $frage += "`n`nACHTUNG: Alle Medien, Layouts und Kampagnen werden endgueltig geloescht." }
        if ([Windows.Forms.MessageBox]::Show($frage, "ApoAid TV", "YesNo", "Warning", "Button2") -ne "Yes") { return }
        $form.Cursor = "WaitCursor"; $knopfWeiter.Enabled = $false; $knopfZurueck.Enabled = $false; $form.Refresh()
        $ok = $true
        try {
            if ($s) { $ok = (@(Entferne-Server $script:cbDaten.Checked)[-1] -eq $true) -and $ok; $script:Installiert = -not $ok }
            if ($b) { $r = (@(Entferne-Bildschirm $script:cbDaten.Checked)[-1] -eq $true); $ok = $r -and $ok; $script:BsInstalliert = -not $r }
        } catch { $ok = $false }
        $form.Cursor = "Default"
        $script:entferntOk = $ok
        Zeige $seiteEntfernt -OhneVerlauf
    }
}
$seiteEntfernt = {
    Leeren $(if ($script:entferntOk) { "ApoAid TV wurde entfernt" } else { "Nicht alles liess sich entfernen" }) "Deinstallieren"
    $knopfZurueck.Visible = $false; $knopfWeiter.Visible = $false
    $knopfAbbruch.Text = "Schliessen"
    if ($script:entferntOk) {
        Kasten "Fertig. ApoAid TV startet auf diesem PC nicht mehr." $gruen | Out-Null
        if (-not $script:cbDaten.Checked) { Text ("Die Daten liegen weiterhin in " + $Daten + " und koennen bei Bedarf von Hand geloescht werden.") | Out-Null }
    } else {
        Kasten ("Einige Dateien waren noch in Benutzung. Bitte den PC neu starten und dieses Programm danach noch einmal ausfuehren " +
                "(Punkt " + [char]0x201E + "ApoAid TV von diesem PC entfernen" + [char]0x201C + ").") $hellrot | Out-Null
    }
    if ($script:cbBs -and $script:cbBs.Checked) {
        Text "Bildschirmschoner und Energiesparen bitte bei Bedarf in den Windows-Einstellungen wieder einschalten." -farbe ([Drawing.Color]::DimGray) | Out-Null
    }
}

# ================================================================ Seite: anderer Server im Netz?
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
            [Windows.Forms.Application]::DoEvents()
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
function Server-Text($liste) {
    ($liste.Keys | ForEach-Object {
        $n = $liste[$_].rechner; if (-not $n) { $n = "(Name unbekannt)" }
        "      Computer: $n    IP-Adresse: $_"
    }) -join "`n"
}
$seitePruefen = {
    Leeren "Schritt 1: Server einrichten" "Pruefen, ob es im Netzwerk schon einen ApoAid-TV-Server gibt"
    $knopfWeiter.Enabled = $false
    Text "Einen Moment bitte - es wird geprueft, ob in Ihrem Netzwerk schon ein anderer PC die Zentrale ist ..." | Out-Null
    $form.Refresh()
    $andere = Andere-Server
    if (-not $andere.Count) { Zeige $seiteInstall -OhneVerlauf; return }
    $knopfWeiter.Enabled = $true
    $msg = "In Ihrem Netzwerk laeuft schon ein ApoAid-TV-Server:`n`n" + (Server-Text $andere) +
           "`n`nZwei Server in einem Netz stoeren sich gegenseitig: Die Bildschirme holen sich ihre Inhalte mal hier, mal dort " +
           "- falsche oder wechselnde Kampagnen und verlorene Einstellungen waeren die Folge." +
           "`n`nEmpfehlung: NICHT hier installieren, sondern den vorhandenen Server benutzen - oder ihn dort zuerst deinstallieren bzw. ausschalten.`n`nTrotzdem hier installieren?"
    if ([Windows.Forms.MessageBox]::Show($msg, "ApoAid TV - Achtung", "YesNo", "Warning", "Button2") -ne "Yes") { $form.Close(); return }
    if ([Windows.Forms.MessageBox]::Show("Ist der andere Server WIRKLICH abgeschaltet?`n`nLaufen zwei Server gleichzeitig, kann das zu ernsthaften Problemen fuehren.",
            "ApoAid TV - Sicherheitsfrage", "YesNo", "Warning", "Button2") -ne "Yes") {
        [Windows.Forms.MessageBox]::Show("Die Einrichtung wird beendet. Bitte zuerst den anderen Server abschalten oder deinstallieren.", "ApoAid TV") | Out-Null
        $form.Close(); return
    }
    $noch = Andere-Server
    if ($noch.Count) {
        if ([Windows.Forms.MessageBox]::Show("Der andere Server antwortet IMMER NOCH:`n`n" + (Server-Text $noch) +
                "`n`nEr ist also nicht abgeschaltet. Empfohlen: abbrechen und ihn zuerst abschalten.`n`nTrotz laufendem zweiten Server wirklich installieren?",
                "ApoAid TV - Achtung", "YesNo", "Error", "Button2") -ne "Yes") { $form.Close(); return }
    }
    Zeige $seiteInstall -OhneVerlauf
}

# ================================================================ Seite: Installation
$script:installArt = "server"
$seiteInstall = {
    $bs = $script:installArt -eq "bildschirm"
    if ($bs) { Leeren "Schaufenster-PC einrichten" "Das Bildschirm-Programm wird installiert" }
    else { Leeren "Schritt 1: Server einrichten" "ApoAid TV wird auf diesem PC installiert" }
    $knopfZurueck.Enabled = $false; $knopfWeiter.Enabled = $false
    $script:instStatus = Text "Das Installationsprogramm wird geladen ..." -Fett
    $script:instBalken = Balken
    $script:instBalken.Style = "Marquee"; $script:instBalken.MarqueeAnimationSpeed = 30
    Text $(if ($bs) { "Das dauert etwa 2 bis 5 Minuten." } else {
          "Das dauert etwa 3 bis 10 Minuten (Python, Videowerkzeug ffmpeg und das Programm selbst werden geladen). " +
          "Sie koennen in der Zeit etwas anderes machen." }) | Out-Null
    $script:instLog = New-Object Windows.Forms.TextBox
    $script:instLog.Multiline = $true; $script:instLog.ReadOnly = $true; $script:instLog.ScrollBars = "Vertical"
    $script:instLog.Font = New-Object Drawing.Font("Consolas", 9)
    $script:instLog.Location = New-Object Drawing.Point(30, $script:y); $script:instLog.Size = New-Object Drawing.Size(750, (460 - $script:y))
    $inhalt.Controls.Add($script:instLog)

    $tmp = Join-Path $env:TEMP ("apoaidtv-setup-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    $skript = Join-Path $tmp "install.ps1"
    try {
        Invoke-WebRequest $(if ($bs) { $BildschirmUrl } else { $InstallUrl }) -OutFile $skript -UseBasicParsing
    } catch {
        $script:instBalken.Style = "Blocks"
        $script:instStatus.Text = "Das Installationsprogramm konnte nicht aus dem Internet geladen werden."
        $script:instStatus.ForeColor = $rot
        $script:instLog.Text = "Ist dieser PC mit dem Internet verbunden?`r`n`r`n$($_.Exception.Message)"
        $knopfWeiter.Text = "Nochmal versuchen"; $knopfWeiter.Enabled = $true
        $script:weiter = { Zeige $seiteInstall -OhneVerlauf }
        return
    }
    $script:instOut = Join-Path $tmp "ausgabe.txt"
    $script:instErr = Join-Path $tmp "fehler.txt"
    $env:APOAIDTV_JA = "1"; $env:APOAIDTV_TROTZDEM = "1"; $env:APOAIDTV_KEIN_BROWSER = "1"
    $env:APOAIDTV_REPO = $Repo; $env:APOAIDTV_ZWEIG = $Zweig
    if ($bs) {
        $env:APOAIDTV_NAME = $script:bsPcName
        $env:APOAIDTV_AUTOLOGIN_BENUTZER = $script:alBenutzer
        $env:APOAIDTV_AUTOLOGIN_PASSWORT = $script:alPasswort
    }
    $script:instProz = Start-Process powershell -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$skript`"" `
        -RedirectStandardOutput $script:instOut -RedirectStandardError $script:instErr -NoNewWindow -PassThru
    $script:beschaeftigt = $true
    $script:tick = {
        $text = ""
        try { $text = [IO.File]::ReadAllText($script:instOut) } catch {}
        if ($text.Length -ne $script:instLog.TextLength) {
            $script:instLog.Text = $text; $script:instLog.SelectionStart = $text.Length; $script:instLog.ScrollToCaret()
            $schritte = [regex]::Matches($text, "(?m)^== (.+)$")
            if ($schritte.Count) { $script:instStatus.Text = $schritte[$schritte.Count - 1].Groups[1].Value.Trim() + " ..." }
        }
        if (-not $script:instProz.HasExited) { return }
        $script:tick = $null; $script:beschaeftigt = $false
        $script:instBalken.Style = "Blocks"
        $fehler = ""; try { $fehler = [IO.File]::ReadAllText($script:instErr).Trim() } catch {}
        if ($text -match "Fertig! Dieser PC ist jetzt ein ApoAid-TV-Bildschirm") {
            $script:instBalken.Value = 1000
            $env:APOAIDTV_AUTOLOGIN_PASSWORT = ""; $script:alPasswort = ""
            Zeige $seiteBildschirmFertig -OhneVerlauf
        } elseif ($text -match "Fertig! ApoAid TV laeuft") {
            $script:instBalken.Value = 1000
            $m = [regex]::Match($text, "Auf diesem PC:\s+(\S+)")
            $script:adresse = if ($m.Success) { $m.Groups[1].Value } else { "http://localhost" }
            $script:Installiert = $true
            Zeige $seiteServerFertig -OhneVerlauf
        } else {
            $script:instStatus.Text = "Die Installation hat nicht geklappt."
            $script:instStatus.ForeColor = $rot
            if ($fehler) { $script:instLog.AppendText("`r`n`r`nFEHLER:`r`n$fehler") }
            $knopfWeiter.Text = "Nochmal versuchen"; $knopfWeiter.Enabled = $true
            $script:weiter = { Zeige $seiteInstall -OhneVerlauf }
        }
    }
}

# ================================================================ Seite: Schaufenster-PC (Einstellungen)
$seiteBildschirm = {
    Leeren "Schaufenster-PC einrichten" "Dieser PC zeigt die Kampagnen im Vollbild"
    Text ("Nach jeder Anmeldung startet auf diesem PC automatisch die aktuelle Kampagne im Vollbild (mit Microsoft Edge). " +
          "Er holt sich die Inhalte von der Zentrale, wie ein Raspberry Pi, und spielt auch weiter, wenn die Zentrale aus ist.") | Out-Null
    $script:bsSuche = Text "Einen Moment - suche die Zentrale im Netzwerk ..." -farbe ([Drawing.Color]::DimGray)
    $form.Refresh()
    $z = Andere-Server
    if ($z.Count) { $script:bsSuche.Text = "Zentrale gefunden:  " + ((Server-Text $z).Trim()); $script:bsSuche.ForeColor = [Drawing.Color]::DarkGreen }
    else {
        $script:bsSuche.Text = ("Im Netzwerk wurde (noch) keine Zentrale gefunden. Das ist in Ordnung, wenn sie gerade aus ist - der Bildschirm sucht sie spaeter selbst. " +
                                "Sie muss aber im selben Netzwerk wie dieser PC laufen.")
        $script:bsSuche.ForeColor = [Drawing.Color]::DarkOrange
    }
    $script:y = $script:bsSuche.Bottom + 14
    Text "Name des Bildschirms (freiwillig, z. B. Schaufenster rechts):" -abstand 4 | Out-Null
    $script:bsPcNameFeld = New-Object Windows.Forms.TextBox
    $script:bsPcNameFeld.Location = New-Object Drawing.Point(30, $script:y); $script:bsPcNameFeld.Width = 446; $script:bsPcNameFeld.MaxLength = 60
    $inhalt.Controls.Add($script:bsPcNameFeld); $script:y += 44
    $script:alAn = New-Object Windows.Forms.CheckBox
    $script:alAn.Text = "Windows meldet sich beim Einschalten automatisch an (empfohlen - sonst startet die Anzeige erst nach der Anmeldung)"
    $script:alAn.Location = New-Object Drawing.Point(30, $script:y); $script:alAn.AutoSize = $true; $script:alAn.MaximumSize = New-Object Drawing.Size(750, 0)
    $script:alAn.Checked = $true
    $inhalt.Controls.Add($script:alAn); $script:y += $script:alAn.PreferredSize.Height + 8
    Text "Benutzername:" -x 56 -abstand 4 | Out-Null
    $script:alName = New-Object Windows.Forms.TextBox
    $script:alName.Location = New-Object Drawing.Point(56, $script:y); $script:alName.Width = 300; $script:alName.Text = $env:USERNAME
    $inhalt.Controls.Add($script:alName); $script:y += 40
    Text "Passwort dieses Benutzers (zum Anmelden an Windows; leer lassen, wenn es keins gibt):" -x 56 -abstand 4 | Out-Null
    $script:alPw = New-Object Windows.Forms.TextBox
    $script:alPw.Location = New-Object Drawing.Point(56, $script:y); $script:alPw.Width = 300; $script:alPw.UseSystemPasswordChar = $true
    $inhalt.Controls.Add($script:alPw); $script:y += 40
    Text ("Hinweis: Das Passwort wird dafuer in Windows hinterlegt. Am besten fuer den Schaufenster-PC ein eigenes Windows-Konto " +
          "ohne wichtige Daten verwenden. Bei Anmeldung nur per PIN/Microsoft-Konto klappt die automatische Anmeldung evtl. nicht.") -x 56 -farbe ([Drawing.Color]::DimGray) | Out-Null
    $script:alAn.Add_CheckedChanged({ $script:alName.Enabled = $script:alAn.Checked; $script:alPw.Enabled = $script:alAn.Checked })
    $script:weiter = {
        $script:bsPcName = $script:bsPcNameFeld.Text.Trim()
        $script:alBenutzer = if ($script:alAn.Checked) { $script:alName.Text.Trim() } else { "" }
        $script:alPasswort = if ($script:alAn.Checked) { $script:alPw.Text } else { "" }
        if ($script:alAn.Checked -and -not $script:alBenutzer) { [Windows.Forms.MessageBox]::Show("Bitte den Benutzernamen eintragen.", "ApoAid TV") | Out-Null; return }
        if ($script:alAn.Checked -and -not $script:alPasswort) {
            if ([Windows.Forms.MessageBox]::Show("Kein Passwort eingetragen. Hat der Benutzer wirklich kein Passwort?", "ApoAid TV", "YesNo", "Question") -ne "Yes") { return }
        }
        $script:installArt = "bildschirm"
        Zeige $seiteInstall
    }
}

# ================================================================ Seite: Schaufenster-PC fertig
$seiteBildschirmFertig = {
    Leeren "Der Schaufenster-PC ist eingerichtet!" "So geht es weiter"
    $knopfZurueck.Visible = $false
    Kasten "Ab jetzt startet nach jeder Anmeldung automatisch die aktuelle Kampagne im Vollbild." $gruen | Out-Null
    Text "1.  Starten Sie den PC einmal neu. Danach laeuft die Anzeige (der erste Start kann eine Minute dauern)." | Out-Null
    Text ("2.  Der Bildschirm erscheint in ApoAid TV unter " + [char]0x201E + "Uebersicht" + [char]0x201C + ". Dort waehlen Sie wie bei jedem Bildschirm, was er zeigt.") | Out-Null
    Text "Den PC kurz fuer etwas anderes benutzen:" -Fett -abstand 4 | Out-Null
    Text ("Alt+F4 druecken (schliesst die Anzeige) und innerhalb einer Minute auf dem Desktop " + [char]0x201E + "ApoAid TV Bildschirm an-aus" + [char]0x201C +
          " doppelklicken. Danach mit derselben Verknuepfung wieder einschalten. Ohne Pause startet die Anzeige nach einer Minute von selbst wieder.") | Out-Null
    Text "Bildschirmschoner und Standby sind ausgeschaltet. Neue Versionen spielt der PC von selbst ein." -farbe ([Drawing.Color]::DimGray) | Out-Null
    $knopfWeiter.Text = "Jetzt neu starten"
    $knopfAbbruch.Text = "Spaeter"
    $script:weiter = {
        if ([Windows.Forms.MessageBox]::Show("Den PC jetzt neu starten? Bitte vorher alles andere speichern.", "ApoAid TV", "YesNo", "Question") -eq "Yes") {
            & shutdown /r /t 5 | Out-Null; $form.Close()
        }
    }
}

# ================================================================ Seite: Server fertig
$seiteServerFertig = {
    Leeren "Der Server laeuft!" "Schritt 1 ist geschafft"
    $knopfZurueck.Visible = $false
    Kasten "ApoAid TV ist installiert und startet ab jetzt automatisch mit dem PC. Neue Versionen installiert es von selbst." $gruen | Out-Null
    Text "So oeffnen Sie ApoAid TV:" -Fett -abstand 4 | Out-Null
    Text ("  -  Doppelklick auf " + [char]0x201E + "ApoAid TV" + [char]0x201C + " auf dem Desktop`n" +
          "  -  oder von jedem PC und Handy im Apotheken-Netz: http://tv.local`n" +
          "     (meist reicht es, einfach tv.local in die Adresszeile des Browsers einzugeben)") | Out-Null
    Text "Beim ersten Oeffnen legen Sie ein Passwort fest - bitte gut aufheben." | Out-Null
    Text "Schritt 2: Bildschirme" -Fett -abstand 4 | Out-Null
    Text ("Jetzt bespielen Sie fuer jeden Bildschirm eine SD-Karte. Das geht auch spaeter: auf dem Desktop liegt dafuer " +
          [char]0x201E + "ApoAid TV - SD-Karte bespielen" + [char]0x201C + ".") | Out-Null
    $knopfWeiter.Text = "SD-Karte bespielen >"
    $knopfAbbruch.Text = "Spaeter"
    $script:weiter = { Zeige $seiteKarte }
}

# ================================================================ Seite: SD-Karte waehlen
function Karten {
    $liste = @()
    foreach ($d in (Get-Disk -ErrorAction SilentlyContinue | Where-Object {
            $_.BusType -in @("USB", "SD", "MMC") -and -not $_.IsBoot -and -not $_.IsSystem -and $_.Size -gt 3GB -and $_.Size -le 300GB })) {
        $buchst = @(Get-Partition -DiskNumber $d.Number -ErrorAction SilentlyContinue | Where-Object { $_.DriveLetter } |
                    ForEach-Object { "$($_.DriveLetter):" }) -join " "
        $name = if ($d.FriendlyName) { $d.FriendlyName } else { "Wechseldatentraeger" }
        $liste += [pscustomobject]@{ Nummer = $d.Number; Groesse = $d.Size
            Text = ("{0}   {1}   ({2})" -f $(if ($buchst) { $buchst } else { "ohne Laufwerksbuchstaben" }), $name, (GB $d.Size)) }
    }
    return $liste
}
$seiteKarte = {
    Leeren "Schritt 2: SD-Karte waehlen" "Fuer jeden Bildschirm eine eigene Karte"
    Text "1.  Stecken Sie die microSD-Karte in den Kartenleser (bei Bedarf mit dem beiliegenden Adapter)." | Out-Null
    Text "2.  Waehlen Sie die Karte hier aus. Die Liste aktualisiert sich von selbst." | Out-Null
    $script:kartenListe = New-Object Windows.Forms.ListBox
    $script:kartenListe.Location = New-Object Drawing.Point(50, $script:y); $script:kartenListe.Size = New-Object Drawing.Size(710, 110)
    $script:kartenListe.DisplayMember = "Text"
    $inhalt.Controls.Add($script:kartenListe); $script:y += 120
    $script:kartenLeer = Text "Noch keine SD-Karte gefunden. Bitte einstecken ..." -farbe ([Drawing.Color]::Gray) -x 50
    Kasten ("ACHTUNG: Alles, was auf der gewaehlten Karte gespeichert ist (Fotos usw.), wird geloescht. " +
            "Andere USB-Sticks und Festplatten am besten vorher abziehen, damit nichts verwechselt wird.") $hellrot | Out-Null
    $script:kartenOk = New-Object Windows.Forms.CheckBox
    $script:kartenOk.Text = "Ja, die gewaehlte Karte darf komplett geloescht und neu bespielt werden."
    $script:kartenOk.Location = New-Object Drawing.Point(34, $script:y); $script:kartenOk.AutoSize = $true
    $inhalt.Controls.Add($script:kartenOk)
    $pruefen = { $knopfWeiter.Enabled = ($script:kartenListe.SelectedItem -ne $null) -and $script:kartenOk.Checked }
    $script:kartenListe.Add_SelectedIndexChanged($pruefen); $script:kartenOk.Add_CheckedChanged($pruefen)
    $knopfWeiter.Enabled = $false
    if (-not $script:verlauf.Count) { $knopfZurueck.Enabled = $false }
    $script:kartenZuletzt = ""
    $script:kartenZeit = [datetime]::MinValue
    $script:tick = {
        if (((Get-Date) - $script:kartenZeit).TotalSeconds -lt 2) { return }
        $script:kartenZeit = Get-Date
        $k = @(Karten)
        $schluessel = ($k | ForEach-Object { $_.Text }) -join "|"
        if ($schluessel -eq $script:kartenZuletzt) { return }
        $script:kartenZuletzt = $schluessel
        $alt = if ($script:kartenListe.SelectedItem) { $script:kartenListe.SelectedItem.Nummer } else { $null }
        $script:kartenListe.Items.Clear()
        foreach ($x in $k) { [void]$script:kartenListe.Items.Add($x) }
        $script:kartenLeer.Visible = ($k.Count -eq 0)
        for ($i = 0; $i -lt $k.Count; $i++) { if ($k[$i].Nummer -eq $alt) { $script:kartenListe.SelectedIndex = $i } }
        if ($k.Count -eq 1 -and $script:kartenListe.SelectedIndex -lt 0) { $script:kartenListe.SelectedIndex = 0 }
        $knopfWeiter.Enabled = ($script:kartenListe.SelectedItem -ne $null) -and $script:kartenOk.Checked
    }
    $script:weiter = {
        $script:karte = $script:kartenListe.SelectedItem
        $script:tick = $null
        Zeige $seiteNetz
    }
}

# ================================================================ Seite: Netzwerk (WLAN)
function Wlan-Profile {
    # gespeicherte WLANs dieses PCs samt Passwort (wie in den Windows-Einstellungen sichtbar)
    $ergebnis = [ordered]@{}
    try {
        $aktiv = $null
        foreach ($z in @(netsh wlan show interfaces)) {
            if (-not $aktiv -and $z -match "^\s*SSID\s*:\s*(.+)$") { $aktiv = $Matches[1].Trim() }
        }
        $namen = @()
        foreach ($z in @(netsh wlan show profiles)) {
            if ($z -match "(Profil f|All User Profile|Benutzerprofil)[^:]*:\s*(.+)$") { $namen += $Matches[2].Trim() }
        }
        if ($aktiv) { $namen = @($aktiv) + @($namen | Where-Object { $_ -ne $aktiv }) }
        foreach ($n in $namen) {
            if (-not $n -or $ergebnis.Contains($n)) { continue }
            $pw = ""
            foreach ($z in @(netsh wlan show profile name="$n" key=clear)) {
                if ($z -match "(Schl.sselinhalt|Key Content)\s*:\s*(.*)$") { $pw = $Matches[2].Trim() }
            }
            $ergebnis[$n] = $pw
        }
    } catch {}
    return $ergebnis
}
$seiteNetz = {
    Leeren "Schritt 3: Wie kommt der Bildschirm ins Netz?" "Damit der Raspberry Pi diesen PC findet"
    $script:rbWlan = New-Object Windows.Forms.RadioButton
    $script:rbWlan.Text = "Ueber WLAN (am haeufigsten)"; $script:rbWlan.Font = $schriftFett
    $script:rbWlan.Location = New-Object Drawing.Point(30, $script:y); $script:rbWlan.AutoSize = $true; $script:rbWlan.Checked = $true
    $inhalt.Controls.Add($script:rbWlan); $script:y += 34

    $script:wlanProfile = Wlan-Profile
    $script:l1 = Text "Name des WLANs (wie im Handy angezeigt):" -x 56 -abstand 4
    $script:wlanName = New-Object Windows.Forms.ComboBox
    $script:wlanName.Location = New-Object Drawing.Point(56, $script:y); $script:wlanName.Width = 420
    foreach ($n in $script:wlanProfile.Keys) { [void]$script:wlanName.Items.Add($n) }
    if ($script:wlanName.Items.Count) { $script:wlanName.SelectedIndex = 0 }
    $inhalt.Controls.Add($script:wlanName); $script:y += 40
    $script:l2 = Text "WLAN-Passwort:" -x 56 -abstand 4
    $script:wlanPw = New-Object Windows.Forms.TextBox
    $script:wlanPw.Location = New-Object Drawing.Point(56, $script:y); $script:wlanPw.Width = 420; $script:wlanPw.UseSystemPasswordChar = $true
    $script:wlanZeigen = New-Object Windows.Forms.CheckBox
    $script:wlanZeigen.Text = "Passwort anzeigen"; $script:wlanZeigen.AutoSize = $true
    $script:wlanZeigen.Location = New-Object Drawing.Point(490, ($script:y + 2))
    $script:wlanZeigen.Add_CheckedChanged({ $script:wlanPw.UseSystemPasswordChar = -not $script:wlanZeigen.Checked })
    $inhalt.Controls.AddRange(@($script:wlanPw, $script:wlanZeigen)); $script:y += 36
    $fuellen = {
        $n = $script:wlanName.Text
        if ($script:wlanProfile.Contains($n)) { $script:wlanPw.Text = $script:wlanProfile[$n] }
    }
    $script:wlanName.Add_SelectedIndexChanged($fuellen); & $fuellen
    $script:wlanHinweis = Text $(if ($script:wlanProfile.Count) { "Name und Passwort sind schon aus den WLAN-Einstellungen dieses PCs eingetragen. Bitte pruefen: Es muss das WLAN der Apotheke sein, in dem auch dieser PC ist." }
                          else { "Das Passwort steht oft auf der Rueckseite des Routers (z. B. " + [char]0x201E + "WLAN-Netzwerkschluessel" + [char]0x201C + ")." }) -x 56 -farbe ([Drawing.Color]::DimGray)

    $script:rbKabel = New-Object Windows.Forms.RadioButton
    $script:rbKabel.Text = "Mit Netzwerkkabel (der Pi wird per Kabel an Router oder Netzwerkdose angeschlossen)"
    $script:rbKabel.Location = New-Object Drawing.Point(30, $script:y); $script:rbKabel.AutoSize = $true
    $inhalt.Controls.Add($script:rbKabel); $script:y += 32
    $script:rbSpaeter = New-Object Windows.Forms.RadioButton
    $script:rbSpaeter.Text = "Spaeter am Fernseher einrichten (der Fernseher zeigt dann einen QR-Code fuers Handy)"
    $script:rbSpaeter.Location = New-Object Drawing.Point(30, $script:y); $script:rbSpaeter.AutoSize = $true
    $inhalt.Controls.Add($script:rbSpaeter); $script:y += 44

    Text "Name des Bildschirms (freiwillig, z. B. Schaufenster links):" -abstand 4 | Out-Null
    $script:bsName = New-Object Windows.Forms.TextBox
    $script:bsName.Location = New-Object Drawing.Point(30, $script:y); $script:bsName.Width = 446; $script:bsName.MaxLength = 60
    $inhalt.Controls.Add($script:bsName)

    $umschalten = {
        $an = $script:rbWlan.Checked
        foreach ($c in @($script:wlanName, $script:wlanPw, $script:wlanZeigen, $script:l1, $script:l2, $script:wlanHinweis)) { $c.Enabled = $an }
    }
    $script:rbWlan.Add_CheckedChanged($umschalten); $script:rbKabel.Add_CheckedChanged($umschalten); $script:rbSpaeter.Add_CheckedChanged($umschalten)
    $script:weiter = {
        if ($script:rbWlan.Checked) {
            if (-not $script:wlanName.Text.Trim()) { [Windows.Forms.MessageBox]::Show("Bitte den Namen des WLANs eintragen.", "ApoAid TV") | Out-Null; return }
            $pw = $script:wlanPw.Text
            if ($pw -and $pw.Length -lt 8) {
                if ([Windows.Forms.MessageBox]::Show("Ein WLAN-Passwort hat normalerweise mindestens 8 Zeichen. Trotzdem so verwenden?", "ApoAid TV", "YesNo", "Question") -ne "Yes") { return }
            }
            if (-not $pw) {
                if ([Windows.Forms.MessageBox]::Show("Kein Passwort eingetragen. Ist das WLAN wirklich ohne Passwort?", "ApoAid TV", "YesNo", "Question") -ne "Yes") { return }
            }
        }
        $k = $script:karte
        if ([Windows.Forms.MessageBox]::Show("Letzte Sicherheitsfrage:`n`nDie Karte`n`n      $($k.Text)`n`nwird jetzt komplett geloescht und neu bespielt. Fortfahren?",
                "ApoAid TV - SD-Karte bespielen", "YesNo", "Warning", "Button2") -ne "Yes") { return }
        Zeige $seiteSchreiben
    }
}

# ================================================================ Seite: Karte schreiben
$seiteSchreiben = {
    Leeren "Schritt 4: SD-Karte wird bespielt" "Bitte die Karte nicht herausziehen"
    $knopfZurueck.Enabled = $false; $knopfWeiter.Enabled = $false
    $script:sStatus = Text "Vorbereiten ..." -Fett
    $script:sBalken = Balken
    $script:sDetail = Text " " -farbe ([Drawing.Color]::DimGray)
    Kasten ("Falls Windows gleich fragt, ob ein Datentraeger formatiert werden soll: bitte auf " + [char]0x201E + "Abbrechen" + [char]0x201C +
            " klicken! Ein Teil der Karte ist fuer Windows unlesbar - das ist richtig so.") $gelb | Out-Null
    $script:beschaeftigt = $true
    New-Item -ItemType Directory -Force -Path $Ablage | Out-Null
    $script:zip = Join-Path $Ablage "ApoAidTV-Pi.img.zip"
    $script:geprueftDatei = Join-Path $Ablage "geprueft.sha256"
    $script:phase = "start"
    $script:fehlerZeigen = {
        param($t)
        $script:tick = $null; $script:beschaeftigt = $false
        $script:sStatus.Text = "Das hat leider nicht geklappt."; $script:sStatus.ForeColor = $rot
        $script:sDetail.Text = $t; $script:sDetail.ForeColor = $rot
        $knopfWeiter.Text = "Nochmal versuchen"; $knopfWeiter.Enabled = $true
        $knopfZurueck.Enabled = $true
        $script:weiter = { Zeige $seiteSchreiben -OhneVerlauf }
    }
    $script:tick = {
        try {
            switch ($script:phase) {
                "start" {
                    $script:sStatus.Text = "Pruefen, ob ein aktuelles Karten-Image vorliegt ..."
                    $form.Refresh()
                    try { $wc = New-Object Net.WebClient; $script:sha = ($wc.DownloadString($ShaUrl) -split "\s+")[0].Trim().ToLower() }
                    catch {
                        $ex = $_.Exception; while ($ex.InnerException -and -not $ex.Response) { $ex = $ex.InnerException }
                        if ($ex.Response -and [int]$ex.Response.StatusCode -eq 404) { throw "Das Karten-Image ist auf GitHub noch nicht veroeffentlicht. Bitte spaeter noch einmal versuchen." }
                        if ((Test-Path $script:zip) -and (Test-Path $script:geprueftDatei)) { $script:sha = (Get-Content $script:geprueftDatei -Raw).Trim() }
                        else { throw "Keine Verbindung zum Internet (GitHub). $($_.Exception.Message)" }
                    }
                    $vorhanden = (Test-Path $script:zip) -and (Test-Path $script:geprueftDatei) -and ((Get-Content $script:geprueftDatei -Raw).Trim() -eq $script:sha)
                    if ($vorhanden) { $script:phase = "vorbereiten" }
                    else {
                        Remove-Item $script:geprueftDatei -ErrorAction SilentlyContinue
                        [ApoSd]::Laden($ImageUrl, $script:zip); $script:phase = "laden"
                    }
                }
                "laden" {
                    $g = [ApoSd]::Gesamt; $e = [ApoSd]::Erledigt
                    $script:sStatus.Text = "Karten-Image wird aus dem Internet geladen (nur beim ersten Mal) ..."
                    if ($g -gt 0) { $script:sBalken.Value = [int](1000 * $e / $g); $script:sDetail.Text = "{0} von {1}" -f (GB $e), (GB $g) }
                    if ([ApoSd]::Fertig) {
                        if ([ApoSd]::Fehler) { throw "Download fehlgeschlagen: $([ApoSd]::Fehler)" }
                        [ApoSd]::Pruefsumme($script:zip); $script:phase = "pruefsumme"
                    }
                }
                "pruefsumme" {
                    $script:sStatus.Text = "Download wird geprueft ..."
                    $g = [ApoSd]::Gesamt; if ($g -gt 0) { $script:sBalken.Value = [int](1000 * [ApoSd]::Erledigt / $g) }
                    $script:sDetail.Text = " "
                    if ([ApoSd]::Fertig) {
                        if ([ApoSd]::Fehler) { throw [ApoSd]::Fehler }
                        if ([ApoSd]::Ergebnis -ne $script:sha) {
                            Remove-Item $script:zip -ErrorAction SilentlyContinue
                            throw "Der Download ist beschaedigt (Pruefsumme stimmt nicht). Bitte noch einmal versuchen."
                        }
                        Set-Content $script:geprueftDatei $script:sha -Encoding ASCII
                        $script:phase = "vorbereiten"
                    }
                }
                "vorbereiten" {
                    $script:sStatus.Text = "SD-Karte wird vorbereitet ..."; $script:sBalken.Value = 0; $script:sDetail.Text = " "
                    $form.Refresh()
                    $n = $script:karte.Nummer
                    $d = Get-Disk -Number $n -ErrorAction SilentlyContinue
                    if (-not $d -or $d.Size -ne $script:karte.Groesse) { throw "Die SD-Karte ist nicht mehr da (herausgezogen?). Bitte wieder einstecken und neu auswaehlen." }
                    if ($d.IsReadOnly) { try { Set-Disk -Number $n -IsReadOnly $false } catch { throw "Die SD-Karte ist schreibgeschuetzt. Bitte den kleinen Schiebeschalter am Adapter nach oben schieben." } }
                    if ($d.IsOffline) { Set-Disk -Number $n -IsOffline $false }
                    try { Clear-Disk -Number $n -RemoveData -RemoveOEM -Confirm:$false -ErrorAction Stop } catch {}
                    [ApoSd]::Schreiben($script:zip, $n, $d.Size); $script:phase = "schreiben"
                }
                "schreiben" {
                    $g = [ApoSd]::Gesamt; $e = [ApoSd]::Erledigt
                    $script:sStatus.Text = if ([ApoSd]::Phase -eq "pruefen") { "Karte wird geprueft ..." } else { "Karte wird beschrieben ..." }
                    if ($g -gt 0) { $script:sBalken.Value = [Math]::Min(1000, [int](1000 * $e / $g)); $script:sDetail.Text = "{0:0} %   (dauert je nach Karte 5 bis 15 Minuten)" -f (100 * $e / $g) }
                    if ([ApoSd]::Fertig) {
                        if ([ApoSd]::Fehler) { throw [ApoSd]::Fehler }
                        $script:phase = "einstellungen"; $script:einstVersuche = 0
                    }
                }
                "einstellungen" {
                    $script:sStatus.Text = "WLAN-Daten werden auf die Karte gelegt ..."; $script:sBalken.Value = 1000; $script:sDetail.Text = " "
                    $n = $script:karte.Nummer
                    try { Update-HostStorageCache -ErrorAction SilentlyContinue } catch {}
                    try { Update-Disk -Number $n -ErrorAction SilentlyContinue } catch {}
                    $p = Get-Partition -DiskNumber $n -ErrorAction SilentlyContinue | Sort-Object PartitionNumber | Select-Object -First 1
                    if (-not $p) {
                        $script:einstVersuche++
                        if ($script:einstVersuche -gt 40) { throw "Die beschriebene Karte wird von Windows nicht erkannt. Bitte herausziehen, wieder einstecken und noch einmal bespielen." }
                        return
                    }
                    if (-not $p.DriveLetter) {
                        try { Add-PartitionAccessPath -DiskNumber $n -PartitionNumber $p.PartitionNumber -AssignDriveLetter -ErrorAction Stop } catch {}
                        Start-Sleep -Milliseconds 800
                        $p = Get-Partition -DiskNumber $n -PartitionNumber $p.PartitionNumber
                    }
                    if (-not $p.DriveLetter) {
                        $script:einstVersuche++
                        if ($script:einstVersuche -gt 40) { throw "Windows gibt der Karte keinen Laufwerksbuchstaben. Bitte herausziehen, wieder einstecken und noch einmal bespielen." }
                        return
                    }
                    $lw = "$($p.DriveLetter):\"
                    $zeilen = @("# ApoAid TV - Einstellungen fuer diesen Bildschirm (wird beim ersten Start uebernommen)")
                    if ($script:rbWlan.Checked) { $zeilen += "WLAN_NAME=" + $script:wlanName.Text.Trim(); $zeilen += "WLAN_PASSWORT=" + $script:wlanPw.Text }
                    if ($script:bsName.Text.Trim()) { $zeilen += "BILDSCHIRM_NAME=" + $script:bsName.Text.Trim() }
                    if ($zeilen.Count -gt 1) {
                        [IO.File]::WriteAllText((Join-Path $lw "apoaidtv.txt"), (($zeilen -join "`r`n") + "`r`n"), (New-Object Text.UTF8Encoding($false)))
                    }
                    try { Write-VolumeCache -DriveLetter $p.DriveLetter -ErrorAction SilentlyContinue } catch {}
                    $script:tick = $null; $script:beschaeftigt = $false
                    Zeige $seiteFertig -OhneVerlauf
                }
            }
        } catch {
            $t = if ($_.Exception.Message) { $_.Exception.Message } else { "$_" }
            & $script:fehlerZeigen $t
        }
    }
}

# ================================================================ Seite: fertig
$seiteFertig = {
    Leeren "Die SD-Karte ist fertig!" "So geht es weiter"
    $knopfZurueck.Visible = $false
    Kasten "Sie koennen die Karte jetzt aus dem Kartenleser nehmen." $gruen | Out-Null
    Text "1.  Die microSD-Karte in den Raspberry Pi stecken (Schlitz an der Unterseite, Kontakte zur Platine)." | Out-Null
    Text "2.  Den Pi mit dem HDMI-Kabel an den Fernseher anschliessen und den Fernseher einschalten." | Out-Null
    if ($script:rbKabel.Checked) { Text "3.  Das Netzwerkkabel in den Pi stecken." | Out-Null }
    Text "$(if ($script:rbKabel.Checked) { '4' } else { '3' }).  Zuletzt das Netzteil einstecken - der Pi startet von selbst." | Out-Null
    if ($script:rbSpaeter.Checked) {
        Text "Der Fernseher zeigt dann einen QR-Code. Mit der Handy-Kamera scannen und das Apotheken-WLAN auswaehlen." | Out-Null
    }
    Text ("Der erste Start dauert etwa 3 bis 5 Minuten (der Pi startet dabei einmal neu und holt sich die neueste Version). " +
          "Danach erscheint der Bildschirm in ApoAid TV unter " + [char]0x201E + "Uebersicht" + [char]0x201C + ".") | Out-Null
    $knopfWeiter.Text = "Weitere Karte >"
    $knopfAbbruch.Text = "Fertig"
    $script:weiter = { $script:verlauf.Clear(); Zeige $seiteKarte -OhneVerlauf }
    $oeffnen = New-Object Windows.Forms.Button
    $oeffnen.Text = "ApoAid TV oeffnen"; $oeffnen.Size = New-Object Drawing.Size(200, 40); $oeffnen.Location = New-Object Drawing.Point(30, $script:y)
    $oeffnen.Add_Click({
        $url = Join-Path ([Environment]::GetFolderPath("CommonDesktopDirectory")) "ApoAid TV.url"
        if (Test-Path $url) { Start-Process $url } elseif ($script:adresse) { Start-Process $script:adresse } else { Start-Process "http://localhost" }
    })
    $inhalt.Controls.Add($oeffnen)
}

# ---------------------------------------------------------------- los
$form.Add_Shown({ $form.Activate(); if ($NurKarte) { Zeige $seiteKarte } else { Zeige $seiteStart } })
[void]$form.ShowDialog()
$uhr.Stop()
