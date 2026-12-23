# Maintainer handoff

Read this first if you are taking over, or joining, this project. It states what is true today, what is not known, and how
to find out. The reasoning behind the design is in [DECISIONS.md](DECISIONS.md).

## What this is

A Logi Options+ plugin (Logi Actions SDK, C#) that plays the MX Master 4 haptic motor when a game vibrates a virtual Xbox 360
controller. The virtual controller comes from VIIPER on top of the usbip-win2 driver, either embedded through
`libVIIPER.dll` (default) or as a separate VIIPER server. No driver is written here.

## Status at handoff

**The plugin has never been compiled, loaded into Options+, or tried with a mouse.** It was written from the SDK and VIIPER
documentation in an environment without a C# compiler, PowerShell, network access or hardware. What exists instead:

- Static checks in `tools/verify` (syntax heuristics, the native signatures against the documented bindings, the project
  file, the manifest, the PowerShell scripts, the workflow, the documentation) and a mutation test that proves the checks
  can fail. See [the tools README](../tools/verify/README.md).
- A Python model of the pulse scheduler, with its invariants checked.
- Everything above passes on the committed state. That says nothing about whether it builds or runs.

Expect the first real build to need small fixes. Section "Risk register" lists where.

**Update, 2026-12-23.** The code now compiles against the stand-in SDK in `tests/stub`, and its behaviour tests pass,
including the `server` backend against a stand-in VIIPER server. It has still never been compiled against the real SDK,
loaded or felt. `Install.cmd` is the way to do that first run.

## How the pieces fit

| Piece | Where | Job |
|-------|-------|-----|
| Plugin entry | `src\GameRumblePlugin.cs`, `src\GameRumbleApplication.cs` | registers the haptic events, starts the bridge; the Application class is an SDK requirement and a stub |
| Bridge | `src\RumbleBridge.cs` | turns rumble values (0-255 per motor) into timed haptic events: three levels, pulse intervals, a minimum gap |
| Backends | `src\LibViiperPad.cs`, `src\LibViiperNative.cs`, `src\ViiperPad.cs`, `src\IPadBackend.cs` | the virtual controller: embedded libVIIPER (P/Invoke) or a client of the VIIPER server's TCP API |
| Actions | `src\Actions` | "Rumble test", "Game rumble on/off" and "Stop rumble" |
| Settings and log | `src\RumbleSettings.cs`, `src\RumbleLog.cs` | `settings.json` and `rumble.log` in the GameRumbleHaptics folder under LOCALAPPDATA |
| Package | `src\package` | manifest, icon, haptic event declarations and the event to waveform mapping |
| Project file | `src\GameRumblePlugin.csproj` | net10.0, assembles the package in `bin\<Configuration>`, fetches the dependency, dev link and reload |
| Install | `Install.cmd`, `scripts\Install.ps1` | one-step install, test and uninstall for the PC with the mouse |
| Dependency | `dependencies.json`, `scripts\Get-LibViiper.ps1` | the libVIIPER release asset, pinned by SHA-256, and the script that installs it |
| Pre-flight | `scripts\Check-Environment.ps1` | checks a machine before building or testing |
| CI | `.github\workflows\build.yml` | compiles on every push on a self-hosted Windows runner |

## First day for a new maintainer

1. Install the Python requirements (`tools/verify/requirements.lock`, see the tools README) and run `python tools/verify/verify.py` and `python tools/verify/mutation_test.py`. Both should pass.
2. On a Windows machine with Logi Options+: `scripts\Check-Environment.ps1`. Fix every FAIL line.
3. `scripts\Check-Environment.ps1 -Build`, then `dotnet build src\GameRumblePlugin.csproj`. Fix compile errors (risks R1 and R9).
4. Restart the Logi Plugin Service, confirm the plugin is listed, bind "Rumble test" and feel it (R2, R3, R6).
5. Open a gamepad tester with a vibration button and read `rumble.log` (R4, R5).
6. Record the outcome in the risk register below: date, what you saw, resolved or not.
7. Configure the repository settings listed further down.

## Risk register

Last updated 2026-12-23. Nothing below was run with Logi Options+, the driver or a haptic mouse. "Confirmed by documents"
means a published source agrees, not that it was seen working.

| ID | Assumption | Evidence | Result |
|----|-----------|----------|--------|
| R1 | `ClientApplication` has the members the stub overrides, and `Plugin` still has `UsesApplicationApiOnly` and `HasNoApplication` | Logitech's API reference for Plugin API 6.4.2 lists all of them with these signatures; Logitech's HapticsPlugin example and five other current plugins use the same stub | confirmed by documents; only the real PC can compile against `PluginApi.dll` |
| R2 | The service loads a plugin from `bin\<Configuration>` (`metadata`, `events`, `bin\win`) through a `.link` file, and reloads on `loupedeck:plugin/GameRumble/reload` | Logitech's C# introduction (the `.link` file), Logitech's HapticsPlugin project file (same link name pattern, content and reload address) and Audio-Switcher's; `pluginFolderWin: bin/win/` is the documented example | confirmed by documents; only the real PC can load it |
| R3 | `supportedDevices: LoupedeckCtFamily` is valid, and the plugin loads for someone who owns only an MX Master 4 | Logitech's own haptics example and most public haptic plugins declare exactly this; the docs name MX Master 4 as the only haptic device | very likely; only the real PC can tell |
| R4 | `libVIIPER.dll` v0.9.0 exports the seven bound functions with these signatures | the release asset's export table, its `libVIIPER.h` and `lib/viiper/*.go` at tag v0.9.0: names, argument types, struct layout and callbacks all match (x64 has one calling convention). Also the export names on a Windows 11 PC | confirmed, without ever running the DLL; loading it is left for the PC |
| R5 | libVIIPER can attach the virtual device from inside the unelevated Logi Plugin Service | usbip-win2 `drivers/ude/vhci.cpp` at v.0.9.8.1 gives Everyone read and write on the device VIIPER opens (`SDDL_DEVOBJ_SYS_ALL_ADM_RWX_WORLD_RW_RES_R`), and VIIPER attaches by IOCTL | no administrator rights needed, by source; only the real PC can tell that it attaches |
| R6 | The levels, intervals, 60 ms gap and waveforms feel right | the waveform names are in Logitech's list; the values are still guesses | only the real PC can tell |
| R7 | The pinned SHA-256 is that of `viiper-libVIIPER-windows-amd64.zip` v0.9.0 | computed from the downloaded file on a Mac and on a Windows 11 PC; equal to the pin; the Authenticode signature is valid on Windows | confirmed |
| R8 | The PowerShell scripts work | a Windows 11 PC ran both in PowerShell 5.1 and 7 and found five faults in the pre-flight, fixed since. `Install.ps1` was run on a Mac with stand-ins for every Windows part; PSScriptAnalyzer finds no errors | the fixes and `Install.ps1` have not run on Windows |
| R9 | `net10.0` is right for Plugin Service 6.4 and newer | Logitech's introduction says .NET 10, and .NET 8 before 6.4; its manifest page requires `minimumLoupedeckVersion` 6.4 for .NET 10 | confirmed by documents |
| R10 | The self-hosted workflow runs: `actions/checkout@v6`, the runner account's PATH, script execution policy | validated statically only | open; register a runner and push |
| R11 | GPL-3.0-or-later is compatible with referencing the proprietary `PluginApi.dll` | no legal review. Logitech's manifest page says GPL licenses are not compatible with its Marketplace, so this cannot be published there as it is; loading it from a build is not affected | open |
| R12 | A virtual USB controller is acceptable to anti-cheat systems | not checked | only the real PC can tell |
| R13 | Games vibrate the virtual controller although the player is not using it | nothing sends input to the pad, and many games rumble only the controller in use | open, and the biggest doubt about usefulness; only a real game can tell |
| R14 | The usbip-win2 installer leaves no dangerous certificate behind | VIIPER's docs warn that releases trust a public test-signing authority; usbip-win2's installer script says releases have not since 0.9.7.5 | `Install.ps1` looks for it and offers to remove it; only the real PC can tell |

The first install, and what to send back, is in [FIRST-RUN.md](FIRST-RUN.md).

## Maintenance playbooks

### Update libVIIPER

1. Read the release notes and compare the new header with `src\LibViiperNative.cs` and with `EXPECTED_SIGNATURES` in `tools/verify/check_csharp.py`.
2. `scripts\Get-LibViiper.ps1 -ComputeOnly` after editing the version and URL fields of `dependencies.json`. It downloads the asset and prints its SHA-256 and signature without installing anything.
3. Compare the hash with the digest GitHub shows on the release page, then update `version`, `releasePage`, `asset`, `url` and `sha256` together and the version mentioned in the README.
4. Run `python tools/verify/verify.py`, then build and test.

### Change the required usbip-win2 version

It is stated in `dependencies.json`, in the README and in `scripts\Check-Environment.ps1`. VIIPER's documentation names the version it requires; follow it.

### A new Logi Plugin Service or .NET version

Check the `PluginApi.dll` file version (the pre-flight prints it). If the target framework must change, edit `src\GameRumblePlugin.csproj`, `global.json`, the README ".NET version" paragraph and the expectations in `tools/verify/check_build.py` and `scripts\Check-Environment.ps1`.

### Change haptic behaviour

Thresholds, intervals and the gap are defaults in `src\RumbleSettings.cs`. If you change the scheduling logic in `src\RumbleBridge.cs`, update `tools/verify/scheduler_model.py` too; its tripwire will tell you.

### Make a release

1. Build Release and package: `dotnet build src\GameRumblePlugin.csproj -c Release`, then `logiplugintool pack .\bin\Release .\GameRumble.lplug4` and `logiplugintool verify`.
2. If the package contains `libVIIPER.dll`, you are distributing GPL-3.0 software: include the license text and say where the matching source is (see `THIRD-PARTY-NOTICES.md`).
3. Publish a checksum for the `.lplug4` with the release.

### Run the CI runner

Use a dedicated machine, VM or Windows account, keep no secrets on it, and give write access only to maintainers: whoever can push can run code on it. Keep the runner software updated. See the README section on continuous integration.

## Repository settings to configure on GitHub

- Branch protection for `main`: require pull requests and a review.
- Actions, General: require approval for fork pull request workflows from outside collaborators; read-only default workflow permissions.
- Security: enable private vulnerability reporting (see `SECURITY.md`).
- Keep at least two owners of the repository or organization (see `MAINTAINERS.md`).
- Add a `CODEOWNERS` file once real handles exist; it is not shipped because placeholders would be invalid.
- Recommended next step: a hosted workflow that runs `tools/verify` on pull requests (an example is in the tools README).

## Not done on purpose

- No artifacts are uploaded by CI (the package contains a GPL-3.0 DLL).
- No driver of our own, and no re-implementation of one.
- No NuGet packages (see decision 4 in DECISIONS.md).
- No support for ARM64 Windows: the pinned libVIIPER asset is x64.

## History

The conversation in which this project was built was exported separately as `GameRumble-chat-export.md`. It holds the
chronological story, the research sources and the corrections that were made along the way. Everything needed to continue
is in this repository; that file is background.
