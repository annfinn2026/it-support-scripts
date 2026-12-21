<#
.SYNOPSIS
    Hurtig Windows klient-triage: Kritiske Event Logs (48 timer), BSOD Minidumps, diskplads, SMART og oppetid.
.DESCRIPTION
    Bruges i IT-support ved ustabile PC'er, uventede genstarter, langsom ydeevne eller mistanke om diskfejl.
    Indsamler systemstatus, oppetid, pending reboots, fysisk disk-sundhed, BSOD-dumps samt seneste
    kritiske fejl fra System- og Application-loggene og eksporterer valgfrit en samlet tekstrapport.
.PARAMETER HoursBack
    Hvor mange timer tilbage der søges i Event Logs (default: 48).
.PARAMETER ExportReport
    Hvis sat, gemmes en samlet triage-rapport i C:\Temp\Triage_<Computer>_<Dato>.txt.
.EXAMPLE
    .\Windows_Disk_EventLog_Triage.ps1
    .\Windows_Disk_EventLog_Triage.ps1 -HoursBack 72 -ExportReport
.NOTES
    Forfatter: Hans A. Johannesen
#>

[CmdletBinding()]
param(
    [int]$HoursBack = 48,
    [switch]$ExportReport
)

$ErrorActionPreference = "SilentlyContinue"
$reportLines = [System.Collections.Generic.List[string]]::new()

function Write-Section {
    param([string]$Title)
    Write-Host "`n=== $Title ===" -ForegroundColor Cyan
    $reportLines.Add("`n=== $Title ===")
}

function Write-Line {
    param([string]$Text, [ConsoleColor]$Color = "White")
    Write-Host $Text -ForegroundColor $Color
    $reportLines.Add($Text)
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "   WINDOWS KLIENT TRIAGE (DISK, BSOD & EVENT LOGS)          " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. System & Oppetid
Write-Section "1. SYSTEM, OPPETID & PENDING REBOOT"
$os = Get-CimInstance Win32_OperatingSystem
$uptime = (Get-Date) - $os.LastBootUpTime
Write-Line ("Host:       {0} ({1} / Build {2})" -f $env:COMPUTERNAME, $os.Caption, $os.BuildNumber)
Write-Line ("Sidst boot: {0} (Oppetid: {1}d {2}t {3}m)" -f $os.LastBootUpTime.ToString("yyyy-MM-dd HH:mm"), $uptime.Days, $uptime.Hours, $uptime.Minutes)

$pendingReboot = (Test-Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending") -or
                 (Test-Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired")
Write-Line ("Afventer genstart (Windows Update/CBS): {0}" -f $(if ($pendingReboot) { "JA" } else { "Nej" })) $(if ($pendingReboot) { "Yellow" } else { "Green" })

# 2. Diskplads & Fysisk Disk-sundhed (SMART/Storage)
Write-Section "2. DISKPLADS & FYSISK DISKSUNDHED"
Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {
    $freeGB = [math]::Round($_.FreeSpace / 1GB, 1)
    $sizeGB = [math]::Round($_.Size / 1GB, 1)
    $pctFree = if ($_.Size -gt 0) { [math]::Round(($_.FreeSpace / $_.Size) * 100, 1) } else { 0 }
    $color = if ($pctFree -lt 10) { "Red" } elseif ($pctFree -lt 20) { "Yellow" } else { "Green" }
    Write-Line ("Drev {0} | Ledig: {1} GB / {2} GB ({3}% ledig)" -f $_.DeviceID, $freeGB, $sizeGB, $pctFree) $color
}

Get-PhysicalDisk | ForEach-Object {
    $color = if ($_.HealthStatus -eq "Healthy") { "Green" } else { "Red" }
    Write-Line ("Fysisk disk: {0} ({1}) | Status: {2} | Op: {3}" -f $_.FriendlyName, $_.MediaType, $_.HealthStatus, $_.OperationalStatus) $color
}

# 3. BSOD / Minidump tjek
Write-Section "3. BLÅ SKÆRM (BSOD / MINIDUMPS)"
$minidumps = Get-ChildItem -Path "C:\Windows\Minidump\*.dmp" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending
if ($minidumps) {
    Write-Line ("Fundet {0} minidump-fil(er) — seneste 5:" -f $minidumps.Count) "Red"
    $minidumps | Select-Object -First 5 | ForEach-Object {
        Write-Line ("  - {0} | {1} | {2} KB" -f $_.LastWriteTime.ToString("yyyy-MM-dd HH:mm"), $_.Name, [math]::Round($_.Length / 1KB, 0)) "Yellow"
    }
} else {
    Write-Line "Ingen BSOD minidumps fundet i C:\Windows\Minidump." "Green"
}

# 4. Kritiske & Fejl-hændelser i System & Application logs
Write-Section "4. EVENT LOGS (CRITICAL & ERROR — SENESTE $HoursBack TIMER)"
$startTime = (Get-Date).AddHours(-$HoursBack)

foreach ($logName in @("System", "Application")) {
    $events = Get-WinEvent -FilterHashtable @{
        LogName   = $logName
        Level     = 1, 2
        StartTime = $startTime
    } -ErrorAction SilentlyContinue

    $count = ($events | Measure-Object).Count
    Write-Line ("`n[$logName] Antal Critical/Error-hændelser: $count") $(if ($count -gt 0) { "Yellow" } else { "Green" })

    if ($count -gt 0) {
        Write-Line "  Top kilder:" "DarkCyan"
        $events | Group-Object ProviderName | Sort-Object Count -Descending | Select-Object -First 5 | ForEach-Object {
            Write-Line ("    - {0}: {1} hændelser" -f $_.Name, $_.Count)
        }
        Write-Line "  Seneste 5 hændelser:" "DarkCyan"
        $events | Select-Object -First 5 | ForEach-Object {
            $msg = ($_.Message -replace "\r?\n", " ")
            if ($msg.Length -gt 120) { $msg = $msg.Substring(0, 120) + "..." }
            Write-Line ("    [{0}] ID {1} ({2}): {3}" -f $_.TimeCreated.ToString("MM-dd HH:mm"), $_.Id, $_.ProviderName, $msg)
        }
    }
}

# 5. Valgfri eksport til sag/ticket
if ($ExportReport) {
    $outDir = "C:\Temp"
    if (-not (Test-Path $outDir)) { New-Item -Path $outDir -ItemType Directory -Force | Out-Null }
    $outFile = Join-Path $outDir ("Triage_{0}_{1}.txt" -f $env:COMPUTERNAME, (Get-Date -Format "yyyyMMdd_HHmm"))
    $reportLines | Out-File -FilePath $outFile -Encoding UTF8
    Write-Host "`n[OK] Triage-rapport gemt til vedhæftning i support-sag: $outFile" -ForegroundColor Green
}

Write-Host "`n============================================================" -ForegroundColor Cyan
