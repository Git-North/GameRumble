<#
.SYNOPSIS
  Checks that this machine is ready to build and test Game Rumble, and reports what is missing.

.DESCRIPTION
  Read-only except for the optional -Build switch. Prints one line per check (PASS, WARN, FAIL or INFO) and exits
  with the number of FAILs, so 0 means "ready".

  Checks: Windows version and architecture, .NET 10 SDK (and global.json), PluginApi.dll from Logi Options+
  and whether the project's target framework matches it (6.4 and newer need net10.0), whether the Logi Plugin Service runs, libVIIPER.dll against dependencies.json (hash, stamp, Authenticode),
  the usbip-win2 version, TCP ports used by the embedded USB/IP server and a standalone VIIPER, settings.json,
  and, when a build output or a dev link exists, the plugin package layout the Logi Plugin Service expects.

.PARAMETER Build
  Also run a throw-away compile: dotnet build with -p:SkipPluginReload=true -p:FetchDependencies=false
  (no link file, no reload request, no download).

.PARAMETER PluginApiDir
  Folder that contains PluginApi.dll. Default: C:\Program Files\Logi\LogiPluginService\

.EXAMPLE
  .\scripts\Check-Environment.ps1
  .\scripts\Check-Environment.ps1 -Build
#>
[CmdletBinding()]
param(
    [switch]$Build,
    [string]$PluginApiDir = 'C:\Program Files\Logi\LogiPluginService\'
)

$ErrorActionPreference = 'Continue'
$repoRoot = Split-Path -Parent $PSScriptRoot
$native = Join-Path (Join-Path $repoRoot 'src') 'native'
$results = New-Object System.Collections.ArrayList

function Add-Result([string]$Status, [string]$Name, [string]$Detail) {
    [void]$results.Add([pscustomobject]@{ Status = $Status; Name = $Name; Detail = $Detail })
    $color = 'Gray'
    if ($Status -eq 'PASS') { $color = 'Green' }
    elseif ($Status -eq 'WARN') { $color = 'Yellow' }
    elseif ($Status -eq 'FAIL') { $color = 'Red' }
    Write-Host ('[{0}] {1}' -f $Status, $Name) -ForegroundColor $color -NoNewline
    if ($Detail) { Write-Host (' - ' + $Detail) } else { Write-Host '' }
}

function Get-Sha256([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

# ---- 1. Windows -------------------------------------------------------------------------------------------------
# Note: PowerShell variable names are case-insensitive, so this must not be called $build (that is the -Build switch).
$osBuild = [Environment]::OSVersion.Version.Build
if (-not [Environment]::Is64BitOperatingSystem) {
    Add-Result 'FAIL' 'Windows architecture' '64-bit Windows is required.'
}
elseif ($osBuild -lt 18362) {
    Add-Result 'FAIL' 'Windows version' "build $osBuild is older than 18362 (Windows 10 1903), which usbip-win2 requires."
}
else {
    Add-Result 'PASS' 'Windows' "build $osBuild, 64-bit."
}
if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') {
    Add-Result 'WARN' 'CPU architecture' 'ARM64: dependencies.json pins the x64 libVIIPER only.'
}

# ---- 2. .NET SDK ------------------------------------------------------------------------------------------------
$dotnet = Get-Command dotnet -ErrorAction SilentlyContinue
if (-not $dotnet) {
    Add-Result 'FAIL' '.NET SDK' 'dotnet was not found. Install the .NET 10 SDK: winget install Microsoft.DotNet.SDK.10'
}
else {
    $sdks = @(& dotnet --list-sdks 2>&1)
    $has10 = @($sdks | Where-Object { $_ -match '^10\.' }).Count -gt 0
    if ($has10) {
        Add-Result 'PASS' '.NET 10 SDK' (($sdks | Where-Object { $_ -match '^10\.' } | Select-Object -First 1) -replace '\s+\[.*$', '')
    }
    else {
        Add-Result 'FAIL' '.NET 10 SDK' 'not installed (the current PluginApi.dll needs it, a net8.0 build fails with CS1705): winget install Microsoft.DotNet.SDK.10'
    }
    # Only with a .NET 10 SDK present, so a missing SDK counts once. Stderr lines are turned into text and blank ones
    # dropped: Windows PowerShell 5.1 renders them as "System.Management.Automation.RemoteException".
    # [Claude Sonnet 5.6, 2026-12-23]
    if ($has10) {
        Push-Location $repoRoot
        $resolved = @(& dotnet --version 2>&1 | ForEach-Object { "$_".Trim() } |
            Where-Object { $_ -and $_ -ne 'System.Management.Automation.RemoteException' })
        $code = $LASTEXITCODE
        Pop-Location
        if ($code -eq 0) { Add-Result 'PASS' 'global.json' "dotnet resolves to SDK $($resolved[0])." }
        else {
            Add-Result 'FAIL' 'global.json' 'dotnet cannot pick an SDK for this repository:'
            $resolved | ForEach-Object { Write-Host ('    ' + $_) }
        }
    }
}

# ---- 3. Logi Options+ / PluginApi.dll ---------------------------------------------------------------------------
$apiPath = Join-Path $PluginApiDir 'PluginApi.dll'
if (Test-Path -LiteralPath $apiPath) {
    $ver = (Get-Item -LiteralPath $apiPath).VersionInfo.FileVersion
    Add-Result 'PASS' 'PluginApi.dll' "found, file version $ver. (Plugin Service 6.4 or newer is expected.)"
}
else {
    Add-Result 'FAIL' 'PluginApi.dll' "not found in $PluginApiDir. Install Logi Options+, or pass -PluginApiDir (and build with -p:PluginApiDir=...)."
}
# ---- 3b. target framework of the project vs the installed PluginApi.dll ----------------------------------------
# The plugin's target framework must match the service's PluginApi.dll: Plugin Service 6.4 and newer ship a .NET 10 build.
$csproj = Join-Path (Join-Path $repoRoot 'src') 'GameRumblePlugin.csproj'
$tfm = $null
try {
    $tfm = @(([xml](Get-Content -LiteralPath $csproj -Raw)).Project.PropertyGroup | ForEach-Object { $_.TargetFramework } | Where-Object { $_ })[0]
}
catch { }
if (-not (Test-Path -LiteralPath $apiPath) -or -not $tfm) {
    Add-Result 'INFO' 'target framework' "not checked (needs PluginApi.dll and the project file); the project targets $tfm."
}
else {
    $vi = (Get-Item -LiteralPath $apiPath).VersionInfo
    $apiVersion = [version]('{0}.{1}.{2}.{3}' -f $vi.FileMajorPart, $vi.FileMinorPart, $vi.FileBuildPart, $vi.FilePrivatePart)
    if ($apiVersion.Major -lt 6) {
        Add-Result 'INFO' 'target framework' "PluginApi.dll reports version $apiVersion, which does not look like a Plugin Service build; check skipped."
    }
    else {
        if ($apiVersion -ge [version]'6.4') { $needs = 'net10.0' } else { $needs = 'net8.0' }
        if ($tfm -eq $needs) {
            Add-Result 'PASS' 'target framework' "the project targets $tfm, which matches PluginApi.dll $apiVersion."
        }
        elseif ($needs -eq 'net10.0') {
            Add-Result 'FAIL' 'target framework' "the project targets $tfm, but PluginApi.dll $apiVersion references .NET 10 (build error CS1705). Set TargetFramework in src\GameRumblePlugin.csproj to net10.0."
        }
        else {
            Add-Result 'WARN' 'target framework' "the project targets $tfm, but PluginApi.dll $apiVersion is older than 6.4 and probably built for .NET 8, so a net10.0 plugin will likely not load. Set TargetFramework to net8.0."
        }
    }
}

if (Get-Process -Name 'LogiPluginService' -ErrorAction SilentlyContinue) {
    Add-Result 'PASS' 'Logi Plugin Service' 'running.'
}
else {
    Add-Result 'WARN' 'Logi Plugin Service' 'not running. Start Logi Options+; the plugin can only be tested while the service runs.'
}

# ---- 4. libVIIPER.dll against dependencies.json -----------------------------------------------------------------
$dll = Join-Path $native 'libVIIPER.dll'
$stampPath = Join-Path $native 'libVIIPER.stamp.json'
$pin = $null
try { $pin = (Get-Content -LiteralPath (Join-Path $repoRoot 'dependencies.json') -Raw | ConvertFrom-Json).downloads.libVIIPER } catch { }
if (-not (Test-Path -LiteralPath $dll)) {
    Add-Result 'WARN' 'libVIIPER.dll' 'not downloaded yet. A build fetches it automatically, or run scripts\Get-LibViiper.ps1 (not needed for the "server" backend).'
}
else {
    $problems = @()
    if (-not (Test-Path -LiteralPath $stampPath)) {
        $problems += 'no stamp file (not installed by Get-LibViiper.ps1)'
    }
    else {
        $stamp = Get-Content -LiteralPath $stampPath -Raw | ConvertFrom-Json
        if ($pin -and ($stamp.zipSha256 -ne ([string]$pin.sha256).ToLowerInvariant())) { $problems += 'installed from a different release than the pin in dependencies.json' }
        if ($stamp.dllSha256 -ne (Get-Sha256 $dll)) { $problems += 'the DLL changed after it was installed' }
    }
    $sig = Get-AuthenticodeSignature -LiteralPath $dll
    if ($sig.Status -ne 'Valid') { $problems += "Authenticode status is $($sig.Status)" }
    if ($problems.Count -eq 0) {
        Add-Result 'PASS' 'libVIIPER.dll' "$($pin.version), hash matches the pin, signature valid ($($sig.SignerCertificate.Subject))."
    }
    else {
        Add-Result 'FAIL' 'libVIIPER.dll' (($problems -join '; ') + '. Run scripts\Get-LibViiper.ps1 -Force.')
    }
}

# ---- 5. usbip-win2 ----------------------------------------------------------------------------------------------
# Looks in per-user uninstall keys too, under either spelling, and for the driver service itself. Why: an install under
# another name or hive was reported as missing. [Claude Sonnet 5.6, 2026-12-23]
$usbip = @()
foreach ($hive in @('HKLM:\SOFTWARE', 'HKLM:\SOFTWARE\WOW6432Node', 'HKCU:\SOFTWARE')) {
    $usbip += @(Get-ItemProperty -Path "$hive\Microsoft\Windows\CurrentVersion\Uninstall\*" -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -match 'usb[ /-]?ip' })
}
if ($usbip.Count -eq 0) {
    if (Test-Path -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Services\usbip2_ude') {
        Add-Result 'WARN' 'usbip-win2' 'its driver is registered, but no uninstall entry tells the version. VIIPER needs 0.9.8.1.'
    }
    else {
        Add-Result 'WARN' 'usbip-win2' 'not found. It is needed at run time (not to compile): install 0.9.8.1, see README.md.'
    }
}
else {
    $u = $usbip | Select-Object -First 1
    if ([string]$u.DisplayVersion -like '0.9.8.1*') { Add-Result 'PASS' 'usbip-win2' "$($u.DisplayName) $($u.DisplayVersion)" }
    else { Add-Result 'WARN' 'usbip-win2' "$($u.DisplayName) $($u.DisplayVersion) is installed, but VIIPER's docs require exactly 0.9.8.1." }
}

# ---- 6. ports ---------------------------------------------------------------------------------------------------
$listening = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue)
if ($listening.Count -eq 0) {
    Add-Result 'INFO' 'TCP ports' 'not checked: Windows reported no listening ports.'
}
else {
    if (@($listening | Where-Object { $_.LocalPort -eq 3245 }).Count -gt 0) {
        Add-Result 'WARN' 'TCP port 3245' 'already in use. The embedded libVIIPER server needs it (change UsbIpAddress in settings.json), unless this is the plugin itself running.'
    }
    else { Add-Result 'PASS' 'TCP port 3245' 'free (embedded libVIIPER USB/IP server).' }
    if (@($listening | Where-Object { $_.LocalPort -eq 3242 }).Count -gt 0) { Add-Result 'INFO' 'VIIPER server' 'a server is listening on 3242 (usable with "Backend": "server").' }
    else { Add-Result 'INFO' 'VIIPER server' 'nothing listens on 3242 (only needed for "Backend": "server").' }
}

# ---- 7. settings.json -------------------------------------------------------------------------------------------
$settings = Join-Path (Join-Path $env:LOCALAPPDATA 'GameRumbleHaptics') 'settings.json'
if (Test-Path -LiteralPath $settings) {
    try {
        $s = Get-Content -LiteralPath $settings -Raw | ConvertFrom-Json
        Add-Result 'PASS' 'settings.json' "valid JSON, Backend = $($s.Backend)."
    }
    catch {
        Add-Result 'WARN' 'settings.json' 'PowerShell cannot parse it (the plugin also accepts comments and trailing commas, so this may be harmless).'
    }
}
else {
    Add-Result 'INFO' 'settings.json' 'not created yet (the plugin writes the defaults on first load).'
}

# ---- 8. package layout of a finished build / dev link -----------------------------------------------------------
$roots = @()
foreach ($cfg in @('Debug', 'Release')) {
    $candidate = Join-Path (Join-Path $repoRoot 'bin') $cfg
    if (Test-Path -LiteralPath $candidate) { $roots += $candidate }
}
$link = Join-Path (Join-Path $env:LOCALAPPDATA 'Logi\LogiPluginService\Plugins') 'GameRumblePlugin.link'
if (Test-Path -LiteralPath $link) {
    $target = (Get-Content -LiteralPath $link -Raw).Trim()
    Add-Result 'INFO' 'dev link' "$link -> $target"
    if ($target -and (Test-Path -LiteralPath $target)) { $roots += $target.TrimEnd('\') }
    else { Add-Result 'FAIL' 'dev link' 'points to a folder that does not exist. Rebuild, or run dotnet clean to remove the link.' }
}
foreach ($root in ($roots | Select-Object -Unique)) {
    $missing = @()
    foreach ($rel in @('metadata\LoupedeckPackage.yaml', 'metadata\Icon256x256.png', 'events\DefaultEventSource.yaml', 'events\extra\eventMapping.yaml', 'bin\win\GameRumblePlugin.dll')) {
        if (-not (Test-Path -LiteralPath (Join-Path $root $rel))) { $missing += $rel }
    }
    if ($missing.Count -eq 0) { Add-Result 'PASS' "package layout ($root)" 'manifest, icon, events and plugin DLL are where the manifest expects them.' }
    else { Add-Result 'FAIL' "package layout ($root)" ('missing: ' + ($missing -join ', ')) }
    if (-not (Test-Path -LiteralPath (Join-Path $root 'bin\win\libVIIPER.dll'))) {
        Add-Result 'WARN' "libVIIPER.dll in $root" 'not copied next to the plugin (fine for the "server" backend).'
    }
}

# ---- 9. optional throw-away compile -----------------------------------------------------------------------------
if ($Build) {
    if (-not $dotnet) {
        Add-Result 'FAIL' 'compile' 'skipped: dotnet not found.'
    }
    else {
        Write-Host 'Running: dotnet build src\GameRumblePlugin.csproj -p:SkipPluginReload=true -p:FetchDependencies=false' -ForegroundColor Cyan
        $out = & dotnet build (Join-Path (Join-Path $repoRoot 'src') 'GameRumblePlugin.csproj') -p:SkipPluginReload=true -p:FetchDependencies=false -nologo -v:minimal 2>&1
        $code = $LASTEXITCODE
        if ($code -eq 0) { Add-Result 'PASS' 'compile' 'dotnet build succeeded.' }
        else {
            Add-Result 'FAIL' 'compile' "dotnet build failed (exit $code). Last lines:"
            $out | Select-Object -Last 15 | ForEach-Object { Write-Host ('    ' + $_) }
        }
    }
}

$fails = @($results | Where-Object { $_.Status -eq 'FAIL' }).Count
$warns = @($results | Where-Object { $_.Status -eq 'WARN' }).Count
Write-Host ''
if ($fails -eq 0) { Write-Host "Ready: 0 failed, $warns warning(s)." -ForegroundColor Green }
else { Write-Host "$fails check(s) failed, $warns warning(s). Fix the FAIL lines first." -ForegroundColor Red }
exit $fails
