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

Each line is something this project assumes without having verified it. "How to resolve" is what to do on a real machine.

| ID | Assumption | Evidence so far | How to resolve |
|----|-----------|-----------------|----------------|
| R1 | `ClientApplication` has the members the stub overrides, and `Plugin` still has `UsesApplicationApiOnly` and `HasNoApplication` | copied from a 2023 plugin tutorial; not compiled | build; adjust `src\GameRumbleApplication.cs` and `src\GameRumblePlugin.cs` to what the compiler says |
| R2 | The Logi Plugin Service loads a plugin from `bin\<Configuration>` with `metadata`, `events` and `bin\win`, via a `.link` file whose content is that folder, and reloads on `loupedeck:plugin/GameRumble/reload` | the SDK docs and several community plugins; the exact template was never seen | Debug build; check Options+ lists the plugin; `scripts\Check-Environment.ps1` validates the layout |
| R3 | `supportedDevices: LoupedeckCtFamily` is valid, and a plugin loads for someone who owns only an MX Master 4 (the haptic mouse is a separate device category in the SDK docs) | community manifests; not tested | test with only the mouse; change `src\package\metadata\LoupedeckPackage.yaml` if needed |
| R4 | `libVIIPER.dll` v0.9.0 exports the seven functions bound in `src\LibViiperNative.cs` with the documented signatures | the "C# Bindings" page of a docs mirror (a fork's copy of the VIIPER docs) and the upstream release notes; the DLL was never inspected | run the plugin; the load-time export check logs what is missing; compare with `dumpbin /exports` and the shipped header |
| R5 | libVIIPER can attach the virtual device from inside the Logi Plugin Service, which is not elevated | not known; a third-party project reports in-process use from a user-space app | test; if it fails use `"Backend": "server"` |
| R6 | Three levels (strength 85 and 170), pulse intervals 200, 140 and 90 ms, a 60 ms gap, and the waveforms subtle_collision, damp_collision and sharp_collision feel right | guesses; the model only checks invariants | tune `settings.json` and `src\package\events\extra\eventMapping.yaml` |
| R7 | The pinned SHA-256 is the digest of `viiper-libVIIPER-windows-amd64.zip` in release v0.9.0 | read from the digest GitHub displays next to the asset, twice; never computed from the file | run `scripts\Get-LibViiper.ps1`; it stops with both hashes on a mismatch; compare with the release page |
| R8 | The PowerShell scripts work | linted only; they were never executed | run them |
| R9 | `net10.0` is right for Plugin Service 6.4 and newer, `net8.0` before | several community plugins report a .NET 10 `PluginApi.dll` in 6.4.x; the SDK docs still say .NET 8 | the pre-flight compares your `PluginApi.dll` with the project; an error CS1705 means the wrong target |
| R10 | The workflow runs: `actions/checkout@v6`, the runner account's PATH, script execution policy | validated statically only | register a runner and push |
| R11 | GPL-3.0-or-later is compatible with how this project uses the proprietary Logi SDK (`PluginApi.dll` is referenced, never redistributed) | no legal review | read the Logi Actions SDK terms; ask someone qualified before shipping a release |
| R12 | A virtual USB controller is acceptable to anti-cheat systems | not checked | test in the games you care about; document the result |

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
