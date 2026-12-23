<#
.SYNOPSIS
  Downloads libVIIPER from the official VIIPER release, verifies it, and installs libVIIPER.dll into src\native.

.DESCRIPTION
  libVIIPER is GPL-3.0 software of the VIIPER project (https://github.com/Alia5/VIIPER). It is never committed to
  this repository. What is downloaded, from where, and the SHA-256 it must have are pinned in dependencies.json.

  Steps (any failed check stops the script and installs nothing):
    1. download the pinned release asset (viiper-libVIIPER-windows-amd64.zip)
    2. compare its SHA-256 with the pin in dependencies.json
    3. extract libVIIPER.dll (and libVIIPER.h for reference) from the archive
    4. require a valid Authenticode signature on libVIIPER.dll
    5. copy it to src\native and write src\native\libVIIPER.stamp.json (hashes of what was installed)

  The script is a no-op when the installed DLL already matches its stamp and the pin.

  Exit codes: 0 = installed / already up to date, 1 = failed (for example offline), 3 = integrity check failed.

.PARAMETER Force
  Download and install again even if the installed file looks up to date.

.PARAMETER ComputeOnly
  Maintainer mode: download the asset and print its SHA-256 and signature, but install nothing and do not compare
  with the pin. Use it when preparing a new pin, then compare the value with the digest GitHub shows on the release page.

.PARAMETER Destination
  Folder to install into. Default: src\native.

.EXAMPLE
  .\scripts\Get-LibViiper.ps1
  powershell -ExecutionPolicy Bypass -File .\scripts\Get-LibViiper.ps1   # if script execution is blocked
#>
[CmdletBinding()]
param(
    [switch]$Force,
    [switch]$ComputeOnly,
    [string]$Destination
)

$ErrorActionPreference = 'Stop'
# Progress bars make Invoke-WebRequest extremely slow on Windows PowerShell 5.1.
$ProgressPreference = 'SilentlyContinue'
# Windows PowerShell 5.1 may default to old TLS versions; 3072 is TLS 1.2.
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072

$script:IntegrityFailure = $false
$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $Destination) {
    $Destination = Join-Path (Join-Path $repoRoot 'src') 'native'
}

function Get-Sha256([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Install-LibViiper {
    $manifest = Get-Content -LiteralPath (Join-Path $repoRoot 'dependencies.json') -Raw | ConvertFrom-Json
    $dep = $manifest.downloads.libVIIPER
    $pinned = ([string]$dep.sha256).ToLowerInvariant()

    $dllTarget = Join-Path $Destination 'libVIIPER.dll'
    $stampPath = Join-Path $Destination 'libVIIPER.stamp.json'

    # Already installed and untouched since? Then there is nothing to do.
    if (-not $Force -and -not $ComputeOnly -and (Test-Path -LiteralPath $dllTarget) -and (Test-Path -LiteralPath $stampPath)) {
        $stamp = Get-Content -LiteralPath $stampPath -Raw | ConvertFrom-Json
        if ($stamp.zipSha256 -eq $pinned -and $stamp.dllSha256 -eq (Get-Sha256 $dllTarget)) {
            Write-Host "libVIIPER.dll $($dep.version) is already installed and matches the pinned hash."
            return
        }
    }

    $temp = Join-Path ([IO.Path]::GetTempPath()) ('gamerumble-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Force -Path $temp | Out-Null
    try {
        $zip = Join-Path $temp ([string]$dep.asset)
        Write-Host "Downloading $($dep.url)"
        Invoke-WebRequest -Uri ([string]$dep.url) -OutFile $zip -UseBasicParsing

        $actual = Get-Sha256 $zip
        Write-Host "SHA-256 of $($dep.asset): $actual"

        if ($ComputeOnly) {
            $unpacked = Join-Path $temp 'x'
            Expand-Archive -LiteralPath $zip -DestinationPath $unpacked -Force
            $found = Get-ChildItem -LiteralPath $unpacked -Recurse -File -Filter ([string]$dep.extract) | Select-Object -First 1
            # Why the test: the cmdlet exists only on Windows, and the hash above is still worth printing elsewhere.
            # [Claude Sonnet 5.6, 2026-12-23]
            if ($found -and (Get-Command Get-AuthenticodeSignature -ErrorAction SilentlyContinue)) {
                $sig = Get-AuthenticodeSignature -LiteralPath $found.FullName
                Write-Host "Signature of $($dep.extract): $($sig.Status), signer: $($sig.SignerCertificate.Subject)"
            }
            Write-Host 'Compute-only mode: nothing was installed. Compare the SHA-256 above with the digest shown for this asset on'
            Write-Host $dep.releasePage
            return
        }

        if ($actual -ne $pinned) {
            $script:IntegrityFailure = $true
            throw ("SHA-256 mismatch for $($dep.asset).`n  expected (dependencies.json): $pinned`n  downloaded:                  $actual`n" +
                   "The file was NOT installed. Compare with the digest GitHub shows next to this asset on $($dep.releasePage). " +
                   "If GitHub shows the downloaded value, the release was changed after the pin was made: review it before updating the pin.")
        }

        $unpacked = Join-Path $temp 'x'
        Expand-Archive -LiteralPath $zip -DestinationPath $unpacked -Force
        $dlls = @(Get-ChildItem -LiteralPath $unpacked -Recurse -File -Filter ([string]$dep.extract))
        if ($dlls.Count -ne 1) {
            throw "Expected exactly one $($dep.extract) inside $($dep.asset), found $($dlls.Count)."
        }

        $sig = Get-AuthenticodeSignature -LiteralPath $dlls[0].FullName
        if ($dep.requireSignedFile -and $sig.Status -ne 'Valid') {
            $script:IntegrityFailure = $true
            throw "$($dep.extract) has no valid Authenticode signature (status: $($sig.Status)). It was NOT installed."
        }

        New-Item -ItemType Directory -Force -Path $Destination | Out-Null
        Copy-Item -LiteralPath $dlls[0].FullName -Destination $dllTarget -Force
        $header = Get-ChildItem -LiteralPath $unpacked -Recurse -File -Filter 'libVIIPER.h' | Select-Object -First 1
        if ($header) {
            Copy-Item -LiteralPath $header.FullName -Destination (Join-Path $Destination 'libVIIPER.h') -Force
        }

        $record = [ordered]@{
            version   = [string]$dep.version
            asset     = [string]$dep.asset
            zipSha256 = $actual
            dllSha256 = (Get-Sha256 $dllTarget)
            signer    = [string]$sig.SignerCertificate.Subject
            installed = (Get-Date).ToString('s')
        }
        ($record | ConvertTo-Json) | Set-Content -LiteralPath $stampPath -Encoding UTF8

        Write-Host "Installed: $dllTarget"
        Write-Host "Release:   $($dep.version) ($($dep.asset))"
        Write-Host "Signed by: $($sig.SignerCertificate.Subject)"
    }
    finally {
        Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

$exitCode = 0
try {
    Install-LibViiper
}
catch {
    Write-Host ('ERROR: ' + $_.Exception.Message) -ForegroundColor Red
    if ($script:IntegrityFailure) { $exitCode = 3 } else { $exitCode = 1 }
}
exit $exitCode
