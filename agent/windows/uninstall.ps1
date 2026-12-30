<#
.SYNOPSIS
  Removes the Nebula Meshlight Agent Windows service.

.DESCRIPTION
  Stops and deletes the NebulaMeshlightAgent service and removes installed
  binaries. Data/config directories are kept unless -RemoveData is supplied.
#>
param(
  [string]$InstallDir = "$env:ProgramFiles\NebulaMeshlight",
  [string]$DataDir = "$env:ProgramData\NebulaMeshlight\agent",
  [string]$ConfigDir = "$env:ProgramData\NebulaMeshlight\nebula",
  [switch]$RemoveData
)

$ErrorActionPreference = 'Stop'
$serviceName = 'NebulaMeshlightAgent'

$principal = New-Object Security.Principal.WindowsPrincipal(
  [Security.Principal.WindowsIdentity]::GetCurrent()
)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  throw 'Run uninstall.ps1 from an elevated PowerShell prompt.'
}

$svc = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
if ($svc) {
  if ($svc.Status -ne 'Stopped') {
    Stop-Service -Name $serviceName -Force
    $svc.WaitForStatus('Stopped', [TimeSpan]::FromSeconds(20))
  }
  & sc.exe delete $serviceName | Out-Null
  for ($i = 0; $i -lt 15; $i++) {
    Start-Sleep -Milliseconds 500
    if (-not (Get-Service -Name $serviceName -ErrorAction SilentlyContinue)) { break }
  }
}

$installed = @('nebula-agent.exe', 'nebula.exe', 'nebula-cert.exe', 'wintun.dll')
foreach ($file in $installed) {
  $path = Join-Path $InstallDir $file
  if (Test-Path $path) {
    Remove-Item -Force $path
  }
}

if ($RemoveData) {
  foreach ($dir in @($DataDir, $ConfigDir)) {
    if (Test-Path $dir) {
      Remove-Item -Recurse -Force $dir
    }
  }
  Write-Host 'Data and config directories removed.'
} else {
  Write-Host "Data/config kept in $DataDir and $ConfigDir (use -RemoveData to delete)."
}
