<#
.SYNOPSIS
    Sikker cache-nulstilling og fejlsøgning for Microsoft Teams (New & Classic), Outlook og OneDrive.
.DESCRIPTION
    Løser hyppige 1.- og 2.-level Microsoft 365 support-fejl som login-loops, hvide vinduer i Teams,
    synkroniseringsfejl, frosne mødeindkaldelser og korrupte Outlook RoamCache-filer.
    Understøtter -WhatIf (dry-run) og selektiv nulstilling af enkelte apps.
.PARAMETER Target
    Hvilken applikation der skal ryddes: All, Teams, Outlook eller OneDrive (default: Teams).
.PARAMETER RestartApps
    Genstarter de berørte apps automatisk efter oprydning.
.EXAMPLE
    .\M365_Teams_Outlook_CacheReset.ps1 -Target Teams -RestartApps
    .\M365_Teams_Outlook_CacheReset.ps1 -Target All -WhatIf
.NOTES
    Forfatter: Hans A. Johannesen
    Sletter KUN midlertidig lokal cache — ingen mails, dokumenter eller brugerfiler slettes.
#>

[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [ValidateSet("Teams", "Outlook", "OneDrive", "All")]
    [string]$Target = "Teams",

    [switch]$RestartApps
)

$ErrorActionPreference = "Continue"

function Stop-AppProcesses {
    param([string[]]$ProcessNames)
    foreach ($name in $ProcessNames) {
        $procs = Get-Process -Name $name -ErrorAction SilentlyContinue
        if ($procs) {
            if ($PSCmdlet.ShouldProcess($name, "Afslut proces")) {
                Write-Host "   Stopper proces: $name" -ForegroundColor DarkYellow
                $procs | Stop-Process -Force -ErrorAction SilentlyContinue
            }
        }
    }
    Start-Sleep -Seconds 2
}

function Clear-CacheFolder {
    param([string]$Path, [string]$Label)
    if (Test-Path -Path $Path) {
        if ($PSCmdlet.ShouldProcess($Path, "Ryd $Label")) {
            try {
                Remove-Item -Path (Join-Path $Path "*") -Recurse -Force -ErrorAction SilentlyContinue
                Write-Host "   [OK] Ryddet: $Label ($Path)" -ForegroundColor Green
            } catch {
                Write-Warning "   Delvist ryddet ($Label): $_"
            }
        }
    } else {
        Write-Host "   [-] Ikke fundet (springes over): $Label" -ForegroundColor DarkGray
    }
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "   MICROSOFT 365 CACHE RESET & FEJLSØGNING ($Target)        " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. Microsoft Teams (New Teams MSIX + Classic Teams)
if ($Target -in @("Teams", "All")) {
    Write-Host "`n[Teams] Stopper Microsoft Teams og rydder lokal cache..." -ForegroundColor Yellow
    Stop-AppProcesses -ProcessNames @("ms-teams", "Teams", "msteams")

    $newTeamsCache = Join-Path $env:LOCALAPPDATA "Packages\MSTeams_8wekyb3d8bbwe\LocalCache\Microsoft\MSTeams"
    $classicTeamsCache = Join-Path $env:APPDATA "Microsoft\Teams"

    Clear-CacheFolder -Path $newTeamsCache -Label "New Teams Cache"
    Clear-CacheFolder -Path (Join-Path $classicTeamsCache "Cache") -Label "Classic Teams Cache"
    Clear-CacheFolder -Path (Join-Path $classicTeamsCache "Code Cache") -Label "Classic Teams Code Cache"
    Clear-CacheFolder -Path (Join-Path $classicTeamsCache "GPUCache") -Label "Classic Teams GPUCache"
    Clear-CacheFolder -Path (Join-Path $classicTeamsCache "IndexedDB") -Label "Classic Teams IndexedDB"
    Clear-CacheFolder -Path (Join-Path $classicTeamsCache "Local Storage") -Label "Classic Teams Local Storage"
}

# 2. Microsoft Outlook (RoamCache + WebView2 / Add-ins cache — rører IKKE .ost/.pst mailfiler)
if ($Target -in @("Outlook", "All")) {
    Write-Host "`n[Outlook] Stopper Outlook og rydder RoamCache & WebView-cache..." -ForegroundColor Yellow
    Stop-AppProcesses -ProcessNames @("OUTLOOK", "olk")

    $roamCache = Join-Path $env:LOCALAPPDATA "Microsoft\Outlook\RoamCache"
    $newOutlookCache = Join-Path $env:LOCALAPPDATA "Microsoft\Olk\EBWebView"
    $officeWef = Join-Path $env:LOCALAPPDATA "Microsoft\Office\16.0\Wef"

    Clear-CacheFolder -Path $roamCache -Label "Outlook RoamCache"
    Clear-CacheFolder -Path $newOutlookCache -Label "New Outlook WebView Cache"
    Clear-CacheFolder -Path $officeWef -Label "Office Add-in Web Cache (Wef)"
}

# 3. Microsoft OneDrive (Officiel /reset uden datatab)
if ($Target -in @("OneDrive", "All")) {
    Write-Host "`n[OneDrive] Udfører sikker OneDrive sync-reset..." -ForegroundColor Yellow
    $oneDriveExe = @(
        (Join-Path $env:LOCALAPPDATA "Microsoft\OneDrive\OneDrive.exe"),
        "C:\Program Files\Microsoft OneDrive\OneDrive.exe",
        "C:\Program Files (x86)\Microsoft OneDrive\OneDrive.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1

    if ($oneDriveExe) {
        if ($PSCmdlet.ShouldProcess($oneDriveExe, "Kør OneDrive.exe /reset")) {
            Start-Process -FilePath $oneDriveExe -ArgumentList "/reset"
            Write-Host "   [OK] OneDrive /reset udløst (synkroniseringsindeks genopbygges automatisk)." -ForegroundColor Green
        }
    } else {
        Write-Warning "   OneDrive.exe blev ikke fundet på standardstier."
    }
}

# 4. Valgfri genstart af applikationer
if ($RestartApps -and -not $WhatIfPreference) {
    Write-Host "`n[Genstart] Starter applikationer igen..." -ForegroundColor Yellow
    if ($Target -in @("Teams", "All")) {
        Start-Process "ms-teams:" -ErrorAction SilentlyContinue
    }
    if ($Target -in @("Outlook", "All")) {
        Start-Process "outlook.exe" -ErrorAction SilentlyContinue
    }
}

Write-Host "`n[Færdig] Cache-nulstilling gennemført. Brugeren skal evt. logge ind med MFA igen." -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Cyan
