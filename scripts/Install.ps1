<#
.SYNOPSIS
  Installs Game Rumble: checks the machine, gets what is missing, builds, loads the plugin and tests it. -Uninstall undoes it.

.DESCRIPTION
  Written for someone who is not a developer: every step says what it found and what to do. Nothing that needs
  administrator rights happens without a yes. What the script installed is remembered in install.json (next to the
  plugin's settings), so -Uninstall removes only that. Logi Options+ is never installed by this script.

  Exit codes: 0 = done, 1 = a step failed or something is missing, 10 = restart Windows, then run it again.

.PARAMETER Uninstall
  Removes the plugin from Logi Options+, the build output and the downloaded library, and asks about the rest.

.PARAMETER PluginApiDir
  Folder that contains PluginApi.dll. Default: C:\Program Files\Logi\LogiPluginService\

.EXAMPLE
  .\Install.cmd
  .\Install.cmd -Uninstall
#>
# What and why: see above; one script so the first install is one double-click. [Claude Sonnet 5.6, 2026-12-23]
[CmdletBinding()]
param(
    [switch]$Uninstall,
    [string]$PluginApiDir = 'C:\Program Files\Logi\LogiPluginService\'
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$repoRoot = Split-Path -Parent $PSScriptRoot
$dataDir = Join-Path $env:LOCALAPPDATA 'GameRumbleHaptics'
$statePath = Join-Path $dataDir 'install.json'
$logPath = Join-Path $dataDir 'rumble.log'
$linkPath = Join-Path (Join-Path $env:LOCALAPPDATA 'Logi') 'LogiPluginService'
$linkPath = Join-Path (Join-Path $linkPath 'Plugins') 'GameRumblePlugin.link'

function Say([string]$Text, [string]$Color = 'Gray') {
    Write-Host $Text -ForegroundColor $Color
}

# True only for an explicit yes. Why: Enter must never start something that needs administrator rights.
# [Claude Sonnet 5.6, 2026-12-23]
function Confirm-Step([string]$Question) {
    return ((Read-Host "$Question [y/N]") -match '^\s*(y|yes)\s*$')
}

# install.json: what this script added to the machine. [Claude Sonnet 5.6, 2026-12-23]
function Get-State {
    $state = @{ dotnet = $false; usbip = $false; usbipAt = '' }
    if (Test-Path -LiteralPath $statePath) {
        try {
            $saved = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
            foreach ($name in @($state.Keys)) {
                if ($null -ne $saved.$name) { $state[$name] = $saved.$name }
            }
        }
        catch { Say "Could not read $statePath; -Uninstall will not remove system software." 'Yellow' }
    }
    return $state
}

function Save-State($State) {
    New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
    ($State | ConvertTo-Json) | Set-Content -LiteralPath $statePath -Encoding UTF8
}

# ---- the parts that only Windows has ----------------------------------------------------------------------------
function Get-WindowsProblem {
    if (-not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -eq 'ARM64') {
        return 'This needs a 64-bit Intel or AMD PC (not ARM).'
    }
    if ([Environment]::OSVersion.Version.Build -lt 18362) { return 'This needs Windows 10 version 1903 or newer.' }
    return ''
}

function Test-Dotnet10 {
    if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) { return $false }
    return @(& dotnet --list-sdks | Where-Object { $_ -match '^10\.' }).Count -gt 0
}

function Get-UsbipEntry {
    foreach ($hive in @('HKLM:\SOFTWARE', 'HKLM:\SOFTWARE\WOW6432Node', 'HKCU:\SOFTWARE')) {
        $found = Get-ItemProperty -Path "$hive\Microsoft\Windows\CurrentVersion\Uninstall\*" -ErrorAction SilentlyContinue |
            Where-Object { $_.DisplayName -match 'usb[ /-]?ip' } | Select-Object -First 1
        if ($found) { return $found }
    }
    return $null
}

function Test-UsbipDriver {
    return Test-Path -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Services\usbip2_ude'
}

# Test certificates that an usbip-win2 installer may have put among the trusted root authorities.
function Get-UsbipRootCertificate {
    return @(Get-ChildItem -Path 'Cert:\LocalMachine\Root' -ErrorAction SilentlyContinue | Where-Object { $_.Subject -match 'USBip' })
}

function Get-LastBoot {
    return (Get-CimInstance -ClassName Win32_OperatingSystem).LastBootUpTime
}

function Get-SignatureStatus([string]$Path) {
    return [string](Get-AuthenticodeSignature -LiteralPath $Path).Status
}

# Runs one program with administrator rights (Windows asks) and waits for it.
function Start-Elevated([string]$File, [string[]]$Arguments) {
    $options = @{ FilePath = $File; Verb = 'RunAs'; Wait = $true }
    if ($Arguments) { $options.ArgumentList = $Arguments }
    Start-Process @options
}

function Test-LogiService {
    return [bool](Get-Process -Name 'LogiPluginService' -ErrorAction SilentlyContinue)
}

function Send-PluginReload {
    Start-Process 'loupedeck:plugin/GameRumble/reload'
}

# Vibrates every connected XInput controller for a moment, the way a game does; returns how many there were.
# Why: it tests the whole path (Windows, usbip-win2, VIIPER, plugin, mouse) without a game.
# [Claude Sonnet 5.6, 2026-12-23]
function Invoke-TestRumble {
    $members = @'
[StructLayout(LayoutKind.Sequential)] public struct Vibration { public ushort Left; public ushort Right; }
[DllImport("xinput1_4.dll")] public static extern int XInputSetState(int index, ref Vibration vibration);
'@
    if (-not ('GameRumbleTest.Pad' -as [type])) {
        Add-Type -MemberDefinition $members -Name Pad -Namespace GameRumbleTest
    }
    $count = 0
    foreach ($index in 0..3) {
        $vibration = New-Object 'GameRumbleTest.Pad+Vibration'
        $vibration.Left = 65535
        $vibration.Right = 65535
        if ([GameRumbleTest.Pad]::XInputSetState($index, [ref]$vibration) -ne 0) { continue }
        $count++
        Start-Sleep -Milliseconds 1500
        $vibration.Left = 0
        $vibration.Right = 0
        [void][GameRumbleTest.Pad]::XInputSetState($index, [ref]$vibration)
    }
    return $count
}

# ---- steps ------------------------------------------------------------------------------------------------------
# The first line of rumble.log since $Since that matches; lines start with a sortable time stamp.
function Find-LogLine([string]$Since, [string]$Pattern) {
    if (-not (Test-Path -LiteralPath $logPath)) { return $null }
    return Get-Content -LiteralPath $logPath |
        Where-Object { $_.Length -gt 23 -and $_.Substring(0, 23) -ge $Since -and $_ -match $Pattern } | Select-Object -First 1
}

function Wait-LogLine([string]$Since, [string]$Pattern, [int]$Seconds) {
    for ($i = 0; $i -lt $Seconds * 2; $i++) {
        $line = Find-LogLine $Since $Pattern
        if ($line) { return $line }
        Start-Sleep -Milliseconds 500
    }
    return $null
}

function Install-Dotnet($State) {
    if (Test-Dotnet10) { Say 'OK    The .NET 10 SDK is installed.' 'Green'; return $true }
    Say 'MISSING  The .NET 10 SDK (free, from Microsoft). It builds the plugin.' 'Yellow'
    $manual = 'Get it from https://dotnet.microsoft.com/download/dotnet/10.0 (SDK, x64), install it, and run this again.'
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { Say $manual; return $false }
    if (-not (Confirm-Step 'Install it now? Windows will ask for administrator rights.')) { Say $manual; return $false }
    & winget install --id Microsoft.DotNet.SDK.10 --exact | Out-Host
    # This window still has the old PATH.
    $env:PATH = $env:PATH + ';' + $env:ProgramFiles + '\dotnet'
    if (-not (Test-Dotnet10)) { Say ('The install did not finish. ' + $manual) 'Red'; return $false }
    $State.dotnet = $true
    Save-State $State
    Say 'OK    The .NET 10 SDK is installed.' 'Green'
    return $true
}

# Downloads the pinned usbip-win2 installer, checks it and runs it. Returns 0 when the driver is ready, 1 when it is
# missing, 10 when Windows must restart first (the installer always asks for that).
# [Claude Sonnet 5.6, 2026-12-23]
function Install-Usbip($State) {
    $pin = (Get-Content -LiteralPath (Join-Path $repoRoot 'dependencies.json') -Raw | ConvertFrom-Json).installedSeparately.'usbip-win2'
    $entry = Get-UsbipEntry
    if ($State.usbipAt -and (Get-LastBoot) -lt [datetime]$State.usbipAt) {
        Say 'Restart Windows to finish the usbip-win2 install, then run this again.' 'Yellow'
        return 10
    }
    if ($entry -or (Test-UsbipDriver)) {
        if ($entry -and [string]$entry.DisplayVersion -like "$($pin.version)*") { Say "OK    usbip-win2 $($pin.version) is installed." 'Green' }
        else { Say "NOTE  Another usbip-win2 version seems to be installed ($($entry.DisplayVersion)). VIIPER asks for $($pin.version); trying anyway." 'Yellow' }
        return 0
    }

    Say "MISSING  usbip-win2 $($pin.version), a free driver that creates the virtual game controller." 'Yellow'
    Say '  - It is a system driver. Make a restore point first (search Windows for "Create a restore point").'
    Say '  - All USB devices pause for a moment while it installs, and Windows must restart afterwards.'
    Say "  - From: $($pin.releasePage)"
    if (-not (Confirm-Step 'Download and install it now? Windows will ask for administrator rights.')) {
        Say 'Not installed. The plugin cannot create a controller without it.' 'Yellow'
        return 1
    }

    $temp = Join-Path ([IO.Path]::GetTempPath()) ('gamerumble-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Force -Path $temp | Out-Null
    try {
        $installer = Join-Path $temp ([string]$pin.asset)
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072
        Invoke-WebRequest -Uri ([string]$pin.url) -OutFile $installer -UseBasicParsing
        $hash = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($hash -ne [string]$pin.sha256) {
            Say 'STOPPED  The downloaded installer is not the expected file (SHA-256 differs). Nothing was run.' 'Red'
            return 1
        }
        if ((Get-SignatureStatus $installer) -ne 'Valid') {
            Say 'STOPPED  Windows does not accept the signature of the installer. Nothing was run.' 'Red'
            return 1
        }
        # Saved before the installer runs. Why: it may restart Windows while this script is still waiting.
        $State.usbip = $true
        $State.usbipAt = (Get-Date).ToString('o')
        Save-State $State
        Start-Elevated $installer @()
    }
    finally {
        Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
    }

    if (-not (Get-UsbipEntry) -and -not (Test-UsbipDriver)) {
        $State.usbip = $false
        $State.usbipAt = ''
        Save-State $State
        Say 'The driver was not installed (cancelled?). Run this again when ready.' 'Red'
        return 1
    }
    Say 'Restart Windows now, then run this again.' 'Yellow'
    return 10
}

# Offers to remove a test certificate authority. Why: whoever has its key, which is public, can sign software that
# this PC would trust; VIIPER's documentation says it can be removed. [Claude Sonnet 5.6, 2026-12-23]
function Remove-UsbipCertificate {
    foreach ($certificate in (Get-UsbipRootCertificate)) {
        Say "WARNING  A test certificate authority is trusted on this PC: $($certificate.Subject)" 'Yellow'
        Say '  usbip-win2 installers can add it, its key is public, and the driver should work without it.'
        if (Confirm-Step 'Remove it? Windows will ask for administrator rights.') {
            Start-Elevated 'certutil.exe' @('-delstore', 'root', $certificate.Thumbprint)
        }
    }
}

# What the person still needs, in the order of the steps below. Why all of it before the first step: each step stops
# at its own missing part, so they would learn about the next one only after another run. It only looks.
# [Claude Opus 5.6, 2026-12-23]
function Get-MissingPart {
    $missing = @()
    if (-not (Test-Path -LiteralPath (Join-Path $PluginApiDir 'PluginApi.dll'))) { $missing += 'Logi Options+: you install it yourself' }
    if (-not (Test-Dotnet10)) { $missing += 'The .NET 10 SDK: this script offers to install it' }
    if (-not (Get-UsbipEntry) -and -not (Test-UsbipDriver)) {
        $missing += 'usbip-win2, a driver: this script offers to install it, then Windows must restart'
    }
    return $missing
}

function Install-GameRumble {
    $state = Get-State
    Say 'Game Rumble: install' 'Cyan'

    $problem = Get-WindowsProblem
    if ($problem) { Say "MISSING  $problem" 'Red'; return 1 }
    Say 'OK    Windows.' 'Green'

    $missing = @(Get-MissingPart)
    if ($missing.Count -gt 0) {
        Say 'Still missing on this PC:' 'Yellow'
        foreach ($part in $missing) { Say "  - $part" }
    }

    if (-not (Test-Path -LiteralPath (Join-Path $PluginApiDir 'PluginApi.dll'))) {
        Say 'MISSING  Logi Options+. Install it from https://www.logitech.com/software/logi-options-plus, open it once' 'Red'
        Say '  with the mouse connected, let it update, and run this again.'
        Say '  This run changed nothing on this PC. For a detailed list: scripts\Check-Environment.ps1'
        return 1
    }
    Say 'OK    Logi Options+.' 'Green'

    if (-not (Install-Dotnet $state)) { return 1 }
    $usbip = Install-Usbip $state
    if ($usbip -ne 0) { return $usbip }
    Remove-UsbipCertificate

    Say 'Getting libVIIPER (checked against a fixed hash and its signature)...'
    $shell = (Get-Process -Id $PID).Path
    & $shell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'Get-LibViiper.ps1') | Out-Host
    if ($LASTEXITCODE -ne 0) { Say 'FAILED  libVIIPER was not installed; see the message above.' 'Red'; return 1 }

    Say 'Building the plugin...'
    $since = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss.fff')
    $project = Join-Path (Join-Path $repoRoot 'src') 'GameRumblePlugin.csproj'
    $apiDir = $PluginApiDir.TrimEnd('\', '/')
    Push-Location $repoRoot
    try {
        & dotnet build $project -c Release -p:InstallDevelopmentLink=true "-p:PluginApiDir=$apiDir" -nologo -v:minimal | Out-Host
        $code = $LASTEXITCODE
    }
    finally { Pop-Location }
    if ($code -ne 0) {
        Say 'FAILED  The plugin did not build. Send a photo or copy of the lines above to whoever gave you this.' 'Red'
        return 1
    }
    if (-not (Test-Path -LiteralPath $linkPath)) { Say "FAILED  $linkPath was not written." 'Red'; return 1 }
    Say 'OK    Built and linked into Logi Options+. Do not move or delete this folder afterwards.' 'Green'

    if (-not (Test-LogiService)) {
        [void](Read-Host 'Start Logi Options+, wait until it is open, then press Enter')
        Send-PluginReload
    }
    Say 'Waiting for the plugin to start...'
    $ready = Wait-LogLine $since 'controller ready' 30
    if (-not $ready) {
        [void](Read-Host 'No answer yet. In Options+ choose Settings, "Restart Logi Plugin Service", then press Enter')
        $ready = Wait-LogLine $since 'controller ready' 60
    }
    if (-not $ready) {
        Say "FAILED  The virtual controller did not appear. Send this file: $logPath" 'Red'
        $hint = Find-LogLine $since 'problem|ERROR'
        if ($hint) { Say "  $hint" }
        return 1
    }
    Say 'OK    The virtual controller is there.' 'Green'

    [void](Read-Host 'Hold the MX Master 4, then press Enter. It should buzz for about a second')
    $count = Invoke-TestRumble
    if ($count -eq 0 -or -not (Wait-LogLine $since 'First rumble received' 5)) {
        Say "FAILED  The test vibration did not reach the plugin ($count controller(s) found). Send: $logPath" 'Red'
        return 1
    }
    Say 'OK    The plugin received the vibration.' 'Green'
    if (-not (Confirm-Step 'Did the mouse buzz?')) {
        Say 'In Options+ choose the MX Master 4, then "Haptic Feedback": switch it on, also for Game Rumble if listed.' 'Yellow'
        Say "Then run this again. If it still does not buzz, send: $logPath"
        return 1
    }
    Say 'Done. Game Rumble is installed.' 'Green'
    return 0
}

# Undoes Install-GameRumble. System software is offered for removal only if this script installed it.
# [Claude Sonnet 5.6, 2026-12-23]
function Uninstall-GameRumble {
    $state = Get-State
    $result = 0
    Say 'Game Rumble: uninstall' 'Cyan'

    if (Test-Path -LiteralPath $linkPath) {
        Remove-Item -LiteralPath $linkPath -Force
        Say 'OK    Removed the plugin link.' 'Green'
    }
    [void](Read-Host 'In Options+ choose Settings, "Restart Logi Plugin Service" (this frees the files), then press Enter')

    $native = Join-Path (Join-Path $repoRoot 'src') 'native'
    $built = @((Join-Path $repoRoot 'bin'), (Join-Path (Join-Path $repoRoot 'src') 'obj'))
    foreach ($name in @('libVIIPER.dll', 'libVIIPER.h', 'libVIIPER.stamp.json')) {
        $built += Join-Path $native $name
    }
    foreach ($path in $built) {
        if (-not (Test-Path -LiteralPath $path)) { continue }
        try { Remove-Item -LiteralPath $path -Recurse -Force }
        catch {
            Say "Could not delete $path (still in use). Restart Windows and run this again." 'Yellow'
            $result = 1
        }
    }

    if ($state.usbip) {
        $entry = Get-UsbipEntry
        if ($entry -and $entry.UninstallString -and (Confirm-Step 'Remove the usbip-win2 driver too? Other programs may use it.')) {
            Start-Elevated ([string]$entry.UninstallString).Trim('"') @()
            if (Get-UsbipEntry) { $result = 1; Say 'usbip-win2 is still installed.' 'Yellow' }
            else { $state.usbip = $false; $state.usbipAt = ''; Save-State $state }
        }
        Remove-UsbipCertificate
    }
    if ($state.dotnet -and (Confirm-Step 'Remove the .NET 10 SDK that this script installed?')) {
        & winget uninstall --id Microsoft.DotNet.SDK.10 --exact | Out-Host
        if ($LASTEXITCODE -eq 0) { $state.dotnet = $false; Save-State $state }
        else { $result = 1 }
    }
    # Kept while something this script installed is still there, so a later -Uninstall can offer it again.
    if (-not $state.usbip -and -not $state.dotnet -and (Test-Path -LiteralPath $dataDir) -and
        (Confirm-Step "Delete settings and log in $($dataDir)?")) {
        Remove-Item -LiteralPath $dataDir -Recurse -Force
    }
    Say 'Finished. You can now delete this folder.' 'Green'
    return $result
}

# Nothing runs when the file is dot-sourced, so the steps can be tried with stand-ins for the Windows parts.
if ($MyInvocation.InvocationName -ne '.') {
    try {
        if ($Uninstall) { exit (Uninstall-GameRumble) }
        exit (Install-GameRumble)
    }
    catch {
        Say "FAILED  $($_.Exception.Message)" 'Red'
        exit 1
    }
}
