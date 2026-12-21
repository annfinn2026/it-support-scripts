<#
.SYNOPSIS
    Eksporterer Windows Autopilot Hardware Hash (CSV) og tjekker TPM 2.0, Secure Boot og BitLocker-parathed.
.DESCRIPTION
    Udviklet til PC-klargøring og Microsoft Intune / Autopilot onboarding i 1.- og 2.-level IT-support.
    Henter Hardware Hash direkte fra MDM_DevDetail_Ext01 (WMI/CIM) uden krav om eksterne moduler,
    validerer sikkerhedskrav (TPM, Secure Boot, BitLocker, OS-build) og gemmer en Intune-kompatibel CSV-fil.
.PARAMETER OutputPath
    Sti til den eksporterede Autopilot CSV-fil (default: C:\Temp\Autopilot_<ComputerName>.csv).
.PARAMETER GroupTag
    Valgfrit Intune Autopilot Group Tag (f.eks. "DK-Standard-Laptop" eller "Kiosk").
.EXAMPLE
    .\Intune_Autopilot_HardwareHash.ps1 -GroupTag "DK-Standard-Laptop"
.NOTES
    Forfatter: Hans A. Johannesen
    Kræver: Administrator-rettigheder i PowerShell på Windows 10/11.
#>

[CmdletBinding()]
param(
    [string]$OutputPath = "C:\Temp\Autopilot_$($env:COMPUTERNAME).csv",
    [string]$GroupTag = ""
)

$ErrorActionPreference = "Stop"

function Test-IsAdmin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "   INTUNE AUTOPILOT HARDWARE HASH & SIKKERHEDSTJEK          " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

if (-not (Test-IsAdmin)) {
    Write-Error "Scriptet skal køres som Administrator for at læse MDM Hardware Hash og BitLocker-status."
    exit 1
}

# 1. System- og hardwareinfo
Write-Host "`n[1] Indsamler enhedsoplysninger..." -ForegroundColor Yellow
$cs   = Get-CimInstance -ClassName Win32_ComputerSystem
$bios = Get-CimInstance -ClassName Win32_BIOS
$os   = Get-CimInstance -ClassName Win32_OperatingSystem

Write-Host ("   Computer:     {0}" -f $env:COMPUTERNAME)
Write-Host ("   Producent:    {0} ({1})" -f $cs.Manufacturer, $cs.Model)
Write-Host ("   Serienummer:  {0}" -f $bios.SerialNumber)
Write-Host ("   OS / Build:   {0} (Build {1})" -f $os.Caption, $os.BuildNumber)

# 2. TPM 2.0 & Secure Boot validering
Write-Host "`n[2] Validerer TPM 2.0, Secure Boot & BitLocker..." -ForegroundColor Yellow
try {
    $tpm = Get-Tpm
    $tpmSpec = (Get-CimInstance -Namespace "root\CIMV2\Security\MicrosoftTpm" -ClassName Win32_Tpm -ErrorAction SilentlyContinue).SpecVersion
    Write-Host ("   TPM Present/Ready: {0} / {1} (Spec: {2})" -f $tpm.TpmPresent, $tpm.TpmReady, ($tpmSpec -join ", ")) -ForegroundColor $(if ($tpm.TpmReady) { "Green" } else { "Red" })
} catch {
    Write-Warning "   Kunne ikke aflæse TPM-status: $_"
}

try {
    $sb = Confirm-SecureBootUEFI
    Write-Host ("   Secure Boot:       {0}" -f $(if ($sb) { "AKTIVERET" } else { "DEAKTIVERET" })) -ForegroundColor $(if ($sb) { "Green" } else { "Red" })
} catch {
    Write-Warning "   Secure Boot ikke understøttet (Legacy BIOS eller VM)."
}

try {
    $bl = Get-BitLockerVolume -MountPoint "C:" -ErrorAction SilentlyContinue
    if ($bl) {
        Write-Host ("   BitLocker (C:):    {0} (Beskyttelse: {1})" -f $bl.VolumeStatus, $bl.ProtectionStatus) -ForegroundColor $(if ($bl.ProtectionStatus -eq "On") { "Green" } else { "Yellow" })
    }
} catch {
    Write-Host "   BitLocker-modul ikke tilgængeligt på denne Windows-udgave." -ForegroundColor DarkGray
}

# 3. Hent Autopilot Hardware Hash via CIM
Write-Host "`n[3] Henter Windows Autopilot Hardware Hash..." -ForegroundColor Yellow
$devDetail = Get-CimInstance -Namespace "root/cimv2/mdm/dmmap" -ClassName "MDM_DevDetail_Ext01" -Filter "InstanceID='Ext' AND ParentID='./DevDetail'" -ErrorAction SilentlyContinue

if (-not $devDetail -or [string]::IsNullOrWhiteSpace($devDetail.DeviceHardwareData)) {
    Write-Error "Kunne ikke udlæse DeviceHardwareData. Sørg for at enheden kører Windows 10/11 Pro/Enterprise med gyldig SMBIOS."
    exit 1
}

$hash = $devDetail.DeviceHardwareData
$serial = $bios.SerialNumber.Trim()

# 4. Gem Intune-kompatibel CSV
$outDir = Split-Path -Path $OutputPath -Parent
if ($outDir -and -not (Test-Path -Path $outDir)) {
    New-Item -Path $outDir -ItemType Directory -Force | Out-Null
}

$record = [PSCustomObject]@{
    "Device Serial Number" = $serial
    "Windows Product ID"   = ""
    "Hardware Hash"        = $hash
}

if (-not [string]::IsNullOrWhiteSpace($GroupTag)) {
    $record | Add-Member -MemberType NoteProperty -Name "Group Tag" -Value $GroupTag
}

$record | Export-Csv -Path $OutputPath -NoTypeInformation -Encoding ASCII

Write-Host ("`n[OK] Autopilot Hardware Hash eksporteret til: {0}" -f $OutputPath) -ForegroundColor Green
Write-Host ("     Hash-længde: {0} tegn | Klar til import i Microsoft Intune > Devices > Enrollment > Windows Autopilot." -f $hash.Length) -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Cyan
