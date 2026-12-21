<#
.SYNOPSIS
    Dedikeret Windows Event Log Analyzer & Rapport-generator til 1.- og 2.-level IT-support.
.DESCRIPTION
    Gennemsøger en eller flere Windows Event Logs (lokalt eller på fjern-PC) efter Critical, Error og
    Warning-hændelser, filtrerer på Event ID, kilde (Provider) eller søgeord, genkender kendte kritiske
    Windows Event IDs med fejlfindings-tips, viser top-hyppige fejlkilder og kan eksportere resultatet
    til CSV og/eller en overskuelig HTML-rapport til vedhæftning i support-sager.
.PARAMETER LogName
    En eller flere Windows Event Logs (default: "System", "Application"). Kan f.eks. også være "Security",
    "Setup" eller "Microsoft-Windows-GroupPolicy/Operational".
.PARAMETER HoursBack
    Hvor mange timer tilbage loggene skal gennemsøges (default: 24).
.PARAMETER Level
    Alvorlighedsgrader der skal inkluderes: Critical, Error, Warning, Information (default: Critical, Error).
.PARAMETER EventId
    Valgfri liste af specifikke Event IDs (f.eks. 41, 6008, 4625, 4740).
.PARAMETER ProviderName
    Valgfrit wildcard-filter på kilde/provider (f.eks. "*Disk*", "*Print*", "*Service*").
.PARAMETER Keyword
    Valgfrit tekstsøgeord i hændelsesbeskrivelsen.
.PARAMETER ComputerName
    Valgfrit computernavn for fjern-forespørgsel (default: lokal PC).
.PARAMETER MaxEvents
    Maks antal hændelser der vises i konsoltabellen (default: 50).
.PARAMETER ExportCsv
    Eksporterer alle fundne hændelser til CSV i OutputDir.
.PARAMETER ExportHtml
    Eksporterer en formateret HTML-rapport til OutputDir.
.PARAMETER OutputDir
    Mappe til eksporterede rapporter (default: C:\Temp).
.EXAMPLE
    .\Windows_EventLog_Analyzer.ps1 -HoursBack 24
    .\Windows_EventLog_Analyzer.ps1 -LogName System,Application -Level Critical,Error,Warning -HoursBack 48 -ExportHtml -ExportCsv
    .\Windows_EventLog_Analyzer.ps1 -LogName Security -EventId 4625,4740 -HoursBack 12
    .\Windows_EventLog_Analyzer.ps1 -Keyword "timeout" -HoursBack 72
.NOTES
    Forfatter: Hans A. Johannesen
    Bemærk: Læsning af Security-loggen kræver Administrator-rettigheder.
#>

[CmdletBinding()]
param(
    [string[]]$LogName = @("System", "Application"),
    [int]$HoursBack = 24,
    [ValidateSet("Critical", "Error", "Warning", "Information")]
    [string[]]$Level = @("Critical", "Error"),
    [int[]]$EventId,
    [string]$ProviderName,
    [string]$Keyword,
    [string]$ComputerName = $env:COMPUTERNAME,
    [int]$MaxEvents = 50,
    [switch]$ExportCsv,
    [switch]$ExportHtml,
    [string]$OutputDir = "C:\Temp"
)

$ErrorActionPreference = "Stop"

# Oversæt tekst-niveau til Windows Event Log numeriske niveauer
$levelMap = @{
    "Critical"    = 1
    "Error"       = 2
    "Warning"     = 3
    "Information" = 4
}
$levelInts = $Level | ForEach-Object { $levelMap[$_] }

# Kendte Windows Event IDs med hurtige support-tips
$knownHints = @{
    41   = "Kernel-Power: Uventet genstart/strømsvigt — tjek BSOD minidumps, PSU, RAM eller BIOS/drivere."
    6008 = "EventLog: Systemet lukkede uventet ned tidligere — sammenhold med Event ID 41 og 1001."
    7    = "Disk: Bad block registreret — kør SMART-tjek og tag straks backup af brugerdata!"
    51   = "Disk: Paging/I/O-fejl på disk — tjek SSD/HDD-sundhed og kabler/NVMe-driver."
    153  = "Disk/Storage: I/O-operation blev genforsøgt — kan indikere svigtende disk eller controller."
    1000 = "Application Error: Programnedbrud — tjek faulting module/version og evt. add-ins."
    1001 = "Windows Error Reporting / BugCheck: Crash- eller BSOD-rapport gemt."
    1014 = "DNS Client: DNS navneopløsning timede ud — tjek DNS-servere, VPN eller netværksforbindelse."
    7031 = "Service Control Manager: En Windows-tjeneste afsluttede uventet."
    7034 = "Service Control Manager: En tjeneste crashede uventet (genstartes ikke automatisk)."
    4625 = "Security: Fejlet login-forsøg — tjek brugernavn, kilde-IP og evt. forældede gemte credentials."
    4740 = "Security: Brugerkonto blev låst (Account Lockout) — tjek Caller Computer Name."
}

$startTime = (Get-Date).AddHours(-$HoursBack)
$isLocal = ($ComputerName -eq $env:COMPUTERNAME -or $ComputerName -eq "localhost" -or $ComputerName -eq ".")

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "   WINDOWS EVENT LOG ANALYZER & SUPPORT RAPPORT             " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ("   Host:      {0}" -f $ComputerName)
Write-Host ("   Logs:      {0}" -f ($LogName -join ", "))
Write-Host ("   Periode:   Seneste {0} timer (fra {1})" -f $HoursBack, $startTime.ToString("yyyy-MM-dd HH:mm"))
Write-Host ("   Niveauer:  {0}" -f ($Level -join ", "))
if ($EventId)      { Write-Host ("   Event IDs: {0}" -f ($EventId -join ", ")) }
if ($ProviderName) { Write-Host ("   Provider:  {0}" -f $ProviderName) }
if ($Keyword)      { Write-Host ("   Søgeord:   {0}" -f $Keyword) }

# 1. Hent hændelser pr. log
$allEvents = [System.Collections.Generic.List[object]]::new()

foreach ($log in $LogName) {
    $filter = @{
        LogName   = $log
        StartTime = $startTime
        Level     = $levelInts
    }
    if ($EventId) {
        $filter["Id"] = $EventId
    }

    try {
        $params = @{
            FilterHashtable = $filter
            ErrorAction     = "SilentlyContinue"
        }
        if (-not $isLocal) {
            $params["ComputerName"] = $ComputerName
        }

        $found = Get-WinEvent @params
        foreach ($ev in $found) {
            if ($ProviderName -and ($ev.ProviderName -notlike $ProviderName)) { continue }
            $msgClean = if ($ev.Message) { ($ev.Message -replace "\r?\n", " ").Trim() } else { "(Ingen beskrivelse)" }
            if ($Keyword -and ($msgClean -notlike "*$Keyword*")) { continue }

            $allEvents.Add([PSCustomObject]@{
                TimeCreated  = $ev.TimeCreated
                LogName      = $ev.LogName
                Level        = $ev.LevelDisplayName
                EventId      = $ev.Id
                ProviderName = $ev.ProviderName
                Message      = $msgClean
            })
        }
    } catch {
        Write-Warning "Kunne ikke læse loggen '$log' (kræver evt. Administrator-rettigheder): $_"
    }
}

$sorted = $allEvents | Sort-Object TimeCreated -Descending

# 2. Opsummering & Statistik
Write-Host "`n[1] Opsummering" -ForegroundColor Yellow
Write-Host ("   Samlet antal matchende hændelser: {0}" -f $sorted.Count) -ForegroundColor $(if ($sorted.Count -gt 0) { "Yellow" } else { "Green" })

if ($sorted.Count -eq 0) {
    Write-Host "`n[OK] Ingen fejl/hændelser fundet med de valgte filtre." -ForegroundColor Green
    Write-Host "============================================================" -ForegroundColor Cyan
    exit 0
}

$sorted | Group-Object LogName, Level | Sort-Object Count -Descending | ForEach-Object {
    Write-Host ("   - {0}: {1}" -f $_.Name, $_.Count)
}

# 3. Top 10 hyppigste fejlkilder (grupperet på EventId + Provider)
Write-Host "`n[2] Top 10 hyppigste hændelser (Event ID + Kilde)" -ForegroundColor Yellow
$sorted | Group-Object EventId, ProviderName | Sort-Object Count -Descending | Select-Object -First 10 | ForEach-Object {
    Write-Host ("   {0,4}x | {1}" -f $_.Count, $_.Name) -ForegroundColor White
}

# 4. Automatiske fejlfindings-tips for kendte Event IDs
$matchedKnown = $sorted.EventId | Select-Object -Unique | Where-Object { $knownHints.ContainsKey([int]$_) }
if ($matchedKnown) {
    Write-Host "`n[3] Kendte kritiske Event IDs opdaget (Support-tips)" -ForegroundColor Red
    foreach ($kid in $matchedKnown) {
        Write-Host ("   [ID {0}] {1}" -f $kid, $knownHints[[int]$kid]) -ForegroundColor Yellow
    }
}

# 5. Seneste hændelser i konsol
Write-Host "`n[4] Seneste hændelser (viser op til $MaxEvents)" -ForegroundColor Yellow
$sorted | Select-Object -First $MaxEvents | ForEach-Object {
    $shortMsg = if ($_.Message.Length -gt 130) { $_.Message.Substring(0, 130) + "..." } else { $_.Message }
    $color = switch ($_.Level) {
        "Critical" { "Red" }
        "Error"    { "DarkYellow" }
        "Warning"  { "Yellow" }
        default    { "Gray" }
    }
    Write-Host ("   [{0}] {1,-8} | {2,-11} | ID {3,-5} | {4}: {5}" -f `
        $_.TimeCreated.ToString("yyyy-MM-dd HH:mm:ss"), $_.Level, $_.LogName, $_.EventId, $_.ProviderName, $shortMsg) -ForegroundColor $color
}

# 6. Eksport til CSV og/eller HTML til vedhæftning i sag
if ($ExportCsv -or $ExportHtml) {
    if (-not (Test-Path -Path $OutputDir)) {
        New-Item -Path $OutputDir -ItemType Directory -Force | Out-Null
    }
    $stamp = Get-Date -Format "yyyyMMdd_HHmm"
    $baseName = "EventLog_{0}_{1}" -f $ComputerName, $stamp

    if ($ExportCsv) {
        $csvPath = Join-Path $OutputDir "$baseName.csv"
        $sorted | Export-Csv -Path $csvPath -NoTypeInformation -Encoding UTF8
        Write-Host "`n[OK] CSV-rapport eksporteret:  $csvPath" -ForegroundColor Green
    }

    if ($ExportHtml) {
        $htmlPath = Join-Path $OutputDir "$baseName.html"
        $css = @"
<style>
  body { font-family: Segoe UI, Arial, sans-serif; background: #0f172a; color: #e2e8f0; margin: 24px; }
  h1 { color: #38bdf8; margin-bottom: 4px; }
  p.meta { color: #94a3b8; margin-top: 0; }
  table { border-collapse: collapse; width: 100%; margin-top: 16px; font-size: 13px; }
  th, td { border: 1px solid #334155; padding: 8px 10px; text-align: left; vertical-align: top; }
  th { background: #1e293b; color: #f8fafc; }
  tr:nth-child(even) { background: #162033; }
</style>
"@
        $pre = "<h1>Windows Event Log Rapport — $ComputerName</h1><p class='meta'>Genereret: $(Get-Date -Format 'yyyy-MM-dd HH:mm') | Periode: Seneste $HoursBack timer | Antal: $($sorted.Count)</p>"
        $sorted | ConvertTo-Html -Head $css -PreContent $pre -Title "Event Log Rapport - $ComputerName" | Out-File -FilePath $htmlPath -Encoding UTF8
        Write-Host "[OK] HTML-rapport eksporteret: $htmlPath" -ForegroundColor Green
    }
}

Write-Host "`n============================================================" -ForegroundColor Cyan
