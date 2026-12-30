<#
.SYNOPSIS
  Installs the headless Nebula Meshlight agent as a Windows service.

.DESCRIPTION
  Copies the agent, Nebula binaries and WinTUN driver into Program Files,
  enrolls the peer with the supplied setup key, restricts data/config ACLs,
  and registers the NebulaMeshlightAgent Windows service.

  Run from an elevated PowerShell prompt in the unpacked release directory.
#>
param(
  [Parameter(Mandatory = $true)][string]$Management,
  [Parameter(Mandatory = $true)][string]$SetupKey,
  [Parameter(Mandatory = $true)][string]$Name,
  [string]$Hostname = '',
  [string]$InstallDir = "$env:ProgramFiles\NebulaMeshlight",
  [string]$DataDir = "$env:ProgramData\NebulaMeshlight\agent",
  [string]$ConfigDir = "$env:ProgramData\NebulaMeshlight\nebula"
)

$ErrorActionPreference = 'Stop'
$serviceName = 'NebulaMeshlightAgent'
$sourceDir = $PSScriptRoot

$principal = New-Object Security.Principal.WindowsPrincipal(
  [Security.Principal.WindowsIdentity]::GetCurrent()
)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  throw 'Run install.ps1 from an elevated PowerShell prompt (Run as Administrator).'
}

$required = @('nebula-agent.exe', 'nebula.exe', 'nebula-cert.exe', 'wintun.dll')
$optional = @('nebula-agent-gui.exe')
foreach ($file in $required) {
  if (-not (Test-Path (Join-Path $sourceDir $file))) {
    throw "Required file is missing next to install.ps1: $file"
  }
}

New-Item -ItemType Directory -Force -Path $InstallDir, $DataDir, $ConfigDir | Out-Null
$installExe = Join-Path $InstallDir 'nebula-agent.exe'
$agentConfig = Join-Path $DataDir 'agent.json'

# Stop the running service before replacing a locked executable.
$existing = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
if ($existing -and $existing.Status -ne 'Stopped') {
  Stop-Service -Name $serviceName -Force
  $existing.WaitForStatus('Stopped', [TimeSpan]::FromSeconds(20))
}

# Restrict data and config directories (tokens, private key, certs).
foreach ($dir in @($DataDir, $ConfigDir)) {
  & icacls.exe $dir /inheritance:r /grant:r 'SYSTEM:(OI)(CI)F' 'BUILTIN\Administrators:(OI)(CI)F' | Out-Null
  if ($LASTEXITCODE -ne 0) {
    throw "icacls failed for $dir"
  }
}

foreach ($file in $required) {
  Copy-Item -Force (Join-Path $sourceDir $file) (Join-Path $InstallDir $file)
}
foreach ($file in $optional) {
  $source = Join-Path $sourceDir $file
  if (Test-Path $source) {
    Copy-Item -Force $source (Join-Path $InstallDir $file)
  }
}

if (-not (Test-Path $agentConfig)) {
  if (Test-Path (Join-Path $ConfigDir 'node.key')) {
    throw "Private key already exists at $(Join-Path $ConfigDir 'node.key') without agent.json. Remove the config directory or restore agent.json."
  }
  $enrollArgs = @(
    'enroll',
    '--management', $Management,
    '--setup-key', $SetupKey,
    '--name', $Name,
    '--data-dir', $DataDir,
    '--config-dir', $ConfigDir,
    '--nebula-bin', (Join-Path $InstallDir 'nebula.exe'),
    '--nebula-cert-bin', (Join-Path $InstallDir 'nebula-cert.exe'),
    '--service-mode', 'direct'
  )
  if ($Hostname) {
    $enrollArgs += @('--hostname', $Hostname)
  }
  & $installExe @enrollArgs
  if ($LASTEXITCODE -ne 0) {
    throw "Agent enrollment failed with exit code $LASTEXITCODE"
  }
} else {
  Write-Host "Already enrolled ($agentConfig exists); skipping enrollment."
}

# Recreate the service with current binary path.
if (Get-Service -Name $serviceName -ErrorAction SilentlyContinue) {
  & sc.exe delete $serviceName | Out-Null
  for ($i = 0; $i -lt 15; $i++) {
    Start-Sleep -Milliseconds 500
    if (-not (Get-Service -Name $serviceName -ErrorAction SilentlyContinue)) { break }
  }
}
$binaryPath = "`"$installExe`" run --data-dir `"$DataDir`""
New-Service -Name $serviceName `
  -BinaryPathName $binaryPath `
  -DisplayName 'Nebula Meshlight Agent' `
  -Description 'Nebula Meshlight peer agent and Nebula daemon' `
  -StartupType Automatic | Out-Null

& sc.exe failure $serviceName reset= 86400 actions= restart/5000/restart/5000/restart/5000 | Out-Null
Start-Service -Name $serviceName
$svc = Get-Service -Name $serviceName
Write-Host "Service $serviceName status: $($svc.Status)"
Write-Host "Data:   $DataDir"
Write-Host "Config: $ConfigDir"
Write-Host "Logs:   $(Join-Path $DataDir 'agent.log')"
