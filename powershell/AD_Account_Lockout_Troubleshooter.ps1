<#
.SYNOPSIS
    Fejlsøger låste, deaktiverede eller udløbne Active Directory-brugerkonti og finder lockout-kilden (Event ID 4740).
.DESCRIPTION
    Designet til 1.- og 2.-level IT-support / Servicedesk.
    Tjekker brugerkontoens status i Active Directory (låst, udløbet, password-udløb, fejlslagne loginforsøg),
    spørger PDC Emulator for Event ID 4740 (Caller Computer Name) og giver mulighed for sikker oplåsning med -Unlock.
.PARAMETER Username
    SamAccountName på brugeren, der skal undersøges (f.eks. "hajo").
.PARAMETER HoursBack
    Antal timer tilbage der søges i PDC Security Event Log efter lockout-hændelser (default: 24).
.PARAMETER Unlock
    Switch-parameter der låser brugerkontoen op, hvis den er låst.
.EXAMPLE
    .\AD_Account_Lockout_Troubleshooter.ps1 -Username "jdoe"
    .\AD_Account_Lockout_Troubleshooter.ps1 -Username "jdoe" -HoursBack 48 -Unlock
.NOTES
    Forfatter: Hans A. Johannesen
    Kræver: ActiveDirectory RSAT-modul og læseadgang til PDC Security Log.
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Username,

    [int]$HoursBack = 24,

    [switch]$Unlock
)

$ErrorActionPreference = "Stop"

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "   ACTIVE DIRECTORY ACCOUNT LOCKOUT TROUBLESHOOTER          " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

if (-not (Get-Module -ListAvailable -Name ActiveDirectory)) {
    Write-Error "ActiveDirectory PowerShell-modulet (RSAT) er ikke installeret på denne maskine."
    exit 1
}

Import-Module ActiveDirectory

# 1. Hent brugerstatus fra AD
Write-Host "`n[1] Slår brugerkonto op i Active Directory: $Username" -ForegroundColor Yellow
try {
    $props = @(
        "DisplayName", "Enabled", "LockedOut", "AccountLockoutTime",
        "BadLogonCount", "LastBadPasswordAttempt", "PasswordExpired",
        "PasswordLastSet", "AccountExpirationDate", "UserPrincipalName"
    )
    $user = Get-ADUser -Identity $Username -Properties $props
} catch {
    Write-Error "Kunne ikke finde brugeren '$Username' i Active Directory: $_"
    exit 1
}

Write-Host ("   Navn / UPN:        {0} ({1})" -f $user.DisplayName, $user.UserPrincipalName)
Write-Host ("   Aktiveret:         {0}" -f $user.Enabled) -ForegroundColor $(if ($user.Enabled) { "Green" } else { "Red" })
Write-Host ("   Låst (LockedOut):  {0}" -f $user.LockedOut) -ForegroundColor $(if ($user.LockedOut) { "Red" } else { "Green" })
Write-Host ("   Password udløbet:  {0}" -f $user.PasswordExpired) -ForegroundColor $(if ($user.PasswordExpired) { "Red" } else { "Green" })
Write-Host ("   Password ændret:   {0}" -f $user.PasswordLastSet)
Write-Host ("   Konto udløber:     {0}" -f $(if ($user.AccountExpirationDate) { $user.AccountExpirationDate } else { "Aldrig" }))
Write-Host ("   Fejl-logins:       {0} (Seneste: {1})" -f $user.BadLogonCount, $user.LastBadPasswordAttempt)
if ($user.AccountLockoutTime) {
    Write-Host ("   Låst tidspunkt:    {0}" -f $user.AccountLockoutTime) -ForegroundColor Red
}

# 2. Forespørg PDC Emulator efter Event ID 4740 (hvorfra kom lockouten?)
Write-Host "`n[2] Søger på PDC Emulator efter lockout-kilde (Event ID 4740, seneste $HoursBack timer)..." -ForegroundColor Yellow
try {
    $pdc = (Get-ADDomain).PDCEmulator
    Write-Host "   PDC Emulator: $pdc"
    $startTime = (Get-Date).AddHours(-$HoursBack)

    $events = Get-WinEvent -ComputerName $pdc -FilterHashtable @{
        LogName   = "Security"
        Id        = 4740
        StartTime = $startTime
    } -ErrorAction SilentlyContinue | Where-Object { $_.Properties[0].Value -eq $user.SamAccountName }

    if ($events) {
        $events | Select-Object -First 10 | ForEach-Object {
            $caller = $_.Properties[1].Value
            Write-Host ("   [!] {0} | Kilde-enhed (Caller Computer): {1}" -f $_.TimeCreated.ToString("yyyy-MM-dd HH:mm:ss"), $caller) -ForegroundColor Red
        }
        Write-Host "`n   Tip: Tjek gemte credentials i Windows Credential Manager, mobile mail-apps, mappede netværksdrev eller RDP-sessioner på kilde-enheden." -ForegroundColor DarkCyan
    } else {
        Write-Host "   Ingen Event ID 4740 fundet på PDC for '$Username' i de seneste $HoursBack timer." -ForegroundColor Green
    }
} catch {
    Write-Warning "Kunne ikke forespørge PDC Security Log (kræver evt. udvidede rettigheder / WinRM): $_"
}

# 3. Valgfri oplåsning
if ($Unlock) {
    if ($user.LockedOut) {
        Write-Host "`n[3] Låser brugerkonto '$Username' op..." -ForegroundColor Yellow
        Unlock-ADAccount -Identity $user.SamAccountName
        Write-Host "   [OK] Kontoen '$Username' er nu låst op." -ForegroundColor Green
    } else {
        Write-Host "`n[3] Kontoen '$Username' er ikke låst — ingen handling nødvendig." -ForegroundColor Green
    }
}

Write-Host "`n============================================================" -ForegroundColor Cyan
