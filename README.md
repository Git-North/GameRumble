# Game Rumble

Feel your games on the Logitech **MX Master 4**. When a game vibrates a (virtual) Xbox 360 controller, this
Logi Options+ plugin plays the mouse's haptic motor.

It is a [Logi Actions SDK](https://logitech.github.io/actions-sdk-docs/) plugin, so it runs inside Options+ and
nothing has to be stopped or uninstalled. The virtual controller comes from [VIIPER](https://github.com/Alia5/VIIPER)
(embedded through `libVIIPER.dll`, or as a separate server) on top of the usbip-win2 driver. This repository contains
no driver.

> **Status: early and untested on hardware.** The code was written from the SDK and VIIPER documentation without a
> .NET SDK, Options+ or an MX Master 4 at hand, so expect to fix a small compile or runtime issue. Reports and fixes are
> welcome.

## How it works

```
game -> XInput vibration -> virtual Xbox 360 pad (VIIPER + usbip-win2) -> rumble callback / 2-byte TCP packet
     -> this plugin -> haptic event -> Options+ -> MX Master 4
```

The motor plays short fixed waveforms, not a continuous buzz, so held rumble becomes repeated pulses. The larger of the
game's two motor values (0-255) picks a level. Defaults (all editable, see [Settings](#settings)):

| Game strength | Level  | Waveform         | Pulse every |
|---------------|--------|------------------|-------------|
| 1-85          | weak   | subtle_collision | 200 ms      |
| 86-170        | medium | damp_collision   | 140 ms      |
| 171-255       | strong | sharp_collision  | 90 ms       |

Two backends provide the virtual controller (the `Backend` setting):

| Backend | What it is | Needs |
|---------|------------|-------|
| `libviiper` (default) | VIIPER's USB/IP stack runs inside the Logi Plugin Service through `libVIIPER.dll`. No separate server | `libVIIPER.dll` and the usbip-win2 driver |
| `server` | The plugin talks over TCP to a separately running VIIPER server. No DLL | A running VIIPER server and the usbip-win2 driver |

With `libviiper` the device is attached to Windows by a process that is not elevated (the Logi Plugin Service). It is
not confirmed that USB/IP attaching works for such a process. If it does not on your machine, use `server`: the VIIPER
server is installed and started by VIIPER's own installer.

## Requirements

- Windows 10/11 (64-bit) with Logi Options+ (it installs the Logi Plugin Service) and an MX Master 4
- usbip-win2 **0.9.8.1**: VIIPER's docs say to use exactly that version and not to substitute another build
- `libVIIPER.dll` (default backend) or a running VIIPER server (`server` backend)

## Build (compile)

### 1. Prerequisites

| Tool | Why | How |
|------|-----|-----|
| Logi Options+ with Logi Plugin Service **6.4 or newer** | provides `PluginApi.dll` (proprietary, never copied into this repo) at `C:\Program Files\Logi\LogiPluginService\` | [logitech.com](https://www.logitech.com/software/logi-options-plus.html) |
| **.NET 10 SDK** | that `PluginApi.dll` references .NET 10, so a net8.0 project fails with error CS1705 | `winget install Microsoft.DotNet.SDK.10`, then check `dotnet --list-sdks` shows `10.0.x` |
| Git | clone | `winget install Git.Git` |
| Logi Plugin Tool (only to package a `.lplug4`) | `pack` / `verify` | `dotnet tool install --global LogiPluginTool`. It is a .NET 8 tool, so with only .NET 10 installed also run `winget install Microsoft.DotNet.Runtime.8` |

**Which .NET version?** The plugin's target framework must match the `PluginApi.dll` of your installed Logi Plugin
Service. Plugin Service **6.4 and newer** ship a .NET 10 `PluginApi.dll`, so this repository targets `net10.0` and needs
the .NET 10 SDK (a net8.0 project fails with error CS1705). Before 6.4 it was .NET 8: set `<TargetFramework>` in
`src\GameRumblePlugin.csproj` to `net8.0`. Keep the .NET 10 SDK installed in that case too, because `global.json` asks
for it and it builds net8.0 as well. Do not build against the `PluginApi.dll` inside the LogiPluginTool package: it is an
older .NET 8 build, and the installed service can silently refuse to load a plugin built against it. Running the plugin
needs no separate .NET install, since the Logi Plugin Service hosts it. `scripts\Check-Environment.ps1` compares your
`PluginApi.dll` with the project's target framework and tells you if they disagree.

### 2. Dependencies (downloaded and hash-checked, never committed)

`libVIIPER.dll` is not in this repository. It comes from the official VIIPER release, pinned by SHA-256 in
[`dependencies.json`](dependencies.json), and the first build fetches it for you (see
[Dependencies and integrity](#dependencies-and-integrity)). You can also fetch it yourself, which is what the build does:

```powershell
.\scripts\Get-LibViiper.ps1
```

If PowerShell blocks the script, run `powershell -ExecutionPolicy Bypass -File .\scripts\Get-LibViiper.ps1`. Skip this
step entirely if you only use the `server` backend (build with `-p:FetchDependencies=false`).

**Check your setup first.** This read-only script reports PASS / WARN / FAIL for everything the build and the first test
need (Windows version, .NET 10 SDK, `PluginApi.dll`, the Logi Plugin Service, the libVIIPER hash and signature,
usbip-win2, ports) and exits with the number of failures:

```powershell
.\scripts\Check-Environment.ps1          # prerequisites only
.\scripts\Check-Environment.ps1 -Build   # plus a throw-away compile (no link, no reload, no download)
```

Run it again after a build: it then also checks that the package layout matches what the manifest expects.

### 3. Build

```powershell
git clone https://github.com/<you>/GameRumble.git
cd GameRumble
dotnet build src\GameRumblePlugin.csproj
```

Every build downloads `libVIIPER.dll` first if it is missing (hash-checked). A **Debug** build then compiles the plugin, assembles the plugin package in `bin\Debug\`, writes
`GameRumblePlugin.link` into `%LOCALAPPDATA%\Logi\LogiPluginService\Plugins\` (which tells the Logi Plugin Service to
load the plugin straight from the build output) and asks the running service to reload it.

The result should look like this:

```
bin\Debug\
  metadata\LoupedeckPackage.yaml, Icon256x256.png
  events\DefaultEventSource.yaml, extra\eventMapping.yaml
  bin\win\GameRumblePlugin.dll, libVIIPER.dll
```

For a rebuild on every source change: `dotnet watch build --project src\GameRumblePlugin.csproj`.

### 4. Package for distribution

```powershell
dotnet build src\GameRumblePlugin.csproj -c Release
logiplugintool pack .\bin\Release .\GameRumble.lplug4
logiplugintool verify .\GameRumble.lplug4
```

Double-click the `.lplug4` to install it. If you built a Debug version before, run `dotnet clean src\GameRumblePlugin.csproj`
first (or delete `GameRumblePlugin.link`), because a link takes priority over an installed copy.

### Build options

| Option | Effect |
|--------|--------|
| `-p:PluginApiDir="C:\path\to\folder"` | folder that contains `PluginApi.dll`, if Options+ is installed somewhere else |
| `-p:SkipPluginReload=true` | do not write the `.link` file or send the reload request (use this on a machine without a running Logi Plugin Service) |
| `-p:InstallDevelopmentLink=true` | also link a Release build (Debug links by default) |
| `-p:FetchDependencies=false` | do not download `libVIIPER.dll` during the build (offline builds, or the `server` backend) |
| `-c Release` | Release build, ready for `logiplugintool pack` |

`dotnet clean src\GameRumblePlugin.csproj` removes the link file and the `bin\<Configuration>` package.

To compile automatically on every commit, see [Continuous integration](#continuous-integration-self-hosted-runner).

### Build troubleshooting

- **error CS1705** (`PluginApi` uses a higher `System.Runtime` version): the project must target .NET 10 and you need the
  .NET 10 SDK, see the prerequisites. `dotnet --list-sdks` must list a `10.0.x` SDK (`global.json` asks for one).
- **error GRM001, PluginApi.dll not found**: install Logi Options+ or pass `-p:PluginApiDir=`.
- **error GRM002 / "SHA-256 mismatch"**: the downloaded file is not the one pinned in `dependencies.json`, so nothing was
  installed. See [Dependencies and integrity](#dependencies-and-integrity) before doing anything else.
- **warning: libVIIPER.dll was not found** (and the download failed, for example offline): run `scripts\Get-LibViiper.ps1`
  when you have a connection, or ignore it when you use the `server` backend.
- **A "get an app to open this loupedeck link" dialog**: the Logi Plugin Service is not installed or not running. Build with
  `-p:SkipPluginReload=true`.
- **The build cannot overwrite the plugin DLL because it is in use**: restart the Logi Plugin Service (Options+ -> Settings)
  and build again.
- **`logiplugintool` is not recognized**: open a new terminal, and check that `%USERPROFILE%\.dotnet\tools` is on your `PATH`.
- **The tool says it needs a .NET 8 runtime**: `winget install Microsoft.DotNet.Runtime.8`.

## Continuous integration (self-hosted runner)

`.github\workflows\checks.yml` runs on free GitHub-hosted Linux runners on every push and pull request: the source
checks in `tools/verify`, their mutation test, a compile against the stand-in SDK in `tests/stub`, and the behaviour
tests in `tests/GameRumble.Tests`. It can't check the real Logitech SDK, VIIPER or the haptics.


`.github\workflows\build.yml` compiles the plugin on every push. It needs a **self-hosted Windows runner**: the build
references `PluginApi.dll`, a proprietary file that only exists where Logi Options+ is installed, so GitHub-hosted
runners cannot build this project.

What a run does: it checks that the runner has a .NET 10 SDK and `PluginApi.dll`, builds in Release
(with `-p:SkipPluginReload=true`; the build also downloads and hash-checks `libVIIPER.dll`), verifies that the plugin
package is complete, and, if `logiplugintool` is installed for the runner account, packs and verifies a `.lplug4`
(that step cannot fail the run). The job summary lists the SDKs, the `PluginApi.dll` version and the libVIIPER hash.

What it deliberately does not do:
- It never writes the dev link or asks the Logi Plugin Service to reload, so it cannot disturb the installation you use.
- It never runs `dotnet clean`, because the project's clean target deletes your dev link.
- It uploads no artifacts. The package contains the GPL-3.0 `libVIIPER.dll`, so publish releases yourself and follow
  `THIRD-PARTY-NOTICES.md`.

### Security: read this before making the repository public

GitHub recommends self-hosted runners for private repositories only, because a pull request from a fork can run code on
the runner machine. The workflow is built to avoid that: it triggers only on `push` and `workflow_dispatch`, never on
`pull_request`, and its token is read-only. Still:

- Anyone who can push to the repository can run code on the runner, because the build executes repository files (MSBuild
  targets and PowerShell scripts). Give write access only to people you trust.
- Under Settings -> Actions -> General, require approval for fork pull request workflows from outside collaborators, and
  keep the default workflow permissions read-only.
- Prefer a dedicated machine, VM or Windows account for the runner, and keep no secrets on it.
- Never add a `pull_request` or `pull_request_target` trigger to this workflow.

### Set up the runner

1. On the runner machine install Logi Options+ (it provides `PluginApi.dll`), the .NET 10 SDK and Git. Optionally install
   `logiplugintool` for the pack step. Everything has to be on the PATH of the account the runner runs as.
2. In the repository on GitHub open Settings -> Actions -> Runners -> New self-hosted runner, choose Windows and x64, and
   run the commands it shows. GitHub recommends `C:\actions-runner` as the folder so that Windows system accounts can
   access it. The registration token it shows expires after one hour.
3. Start with `.\run.cmd` to see it work. To keep it running, `config.cmd` can install it as a service. Choose the account
   carefully: a service account does not see tools that are installed only for your own user, such as `logiplugintool`.
4. Keep the runner software current (it updates itself by default): `actions/checkout@v6` needs a recent runner.
5. Optional: if Options+ is installed somewhere else, add the repository variable `PLUGIN_API_DIR` (Settings -> Secrets and
   variables -> Actions -> Variables) with the folder that contains `PluginApi.dll`.

6. Add the repository variable `SELF_HOSTED_RUNNER` with the value `true` (same page). Until then the job is skipped,
   so pushes don't leave runs waiting for a runner that doesn't exist.

The job uses the default runner labels `self-hosted`, `Windows` and `X64`. While the variable is set and no runner is
online, the job waits in the queue. Pushing workflow files over HTTPS with a personal access token needs the token to have the `workflow` scope.

## Install and first run

The short way, on the PC with the mouse: install Logi Options+, download this repository, and double-click `Install.cmd`.
It says what is missing, asks before anything that needs administrator rights, builds, links and tests the plugin, and
`Install.cmd -Uninstall` undoes it. The checklist for that visit is [docs/FIRST-RUN.md](docs/FIRST-RUN.md). The steps
below are the same thing by hand.

1. Install usbip-win2 **0.9.8.1**, either from its release page or through VIIPER's installer (see below), and restart
   Windows if asked. Per VIIPER's docs the usbip-win2 installer may add a public "USBIP" test-signing certificate
   authority to your trusted roots, which you can remove afterwards with `certlm.msc`.
2. Build and load the plugin (above). In Options+ choose Settings -> "Restart Logi Plugin Service" once. Under
   All Actions -> Installed Plugins you should see **Game Rumble** with three actions in the "Game rumble" group.
3. Assign **Rumble test** to a mouse button and press it. You should feel a weak, a medium and a strong pulse. That
   checks the haptic side without a game.
4. Check the game side: `%LOCALAPPDATA%\GameRumbleHaptics\rumble.log` should show "Using libVIIPER at ..." and then
   "Virtual Xbox 360 controller ready", and `joy.cpl` should list an Xbox 360 controller. Open a gamepad tester with a
   vibration button in Chrome or Edge, or a game that rumbles. The log shows "First rumble received from a game" once
   something vibrates the pad.
5. Assign **Stop rumble** to a button that is easy to reach, such as the big thumb button on MX Master mice (in Options+,
   select the mouse, then the button, then the action under Installed Plugins -> Game Rumble). If a game crashes or
   freezes while it is rumbling, it never tells the controller to stop, and the mouse keeps pulsing. Pressing the button
   stops the pulses straight away; the virtual controller stays on, so the next vibration from the game works as usual.

**VIIPER server (`server` backend).** In PowerShell, the one-liner from VIIPER's release notes installs it (read the script
first if you prefer):

```powershell
irm https://alia5.github.io/VIIPER/main/install.ps1 | iex
```

Alternatively download the Authenticode-signed `viiper-windows-amd64.exe` from the VIIPER releases and run
`viiper install`. Start the server with `viiper server`; `Test-NetConnection 127.0.0.1 -Port 3242` should then report
`TcpTestSucceeded : True`. Then set `"Backend": "server"` in `settings.json`.

## Settings

`%LOCALAPPDATA%\GameRumbleHaptics\settings.json` is created on first load. Restart the Logi Plugin Service after editing.

| Key | Default | Meaning |
|-----|---------|---------|
| Backend | libviiper | `libviiper` (embedded) or `server` (separate VIIPER server over TCP) |
| UsbIpAddress | localhost:3245 | libviiper: where the embedded USB/IP server listens. Keep it on localhost. Must differ from a standalone VIIPER's 3241 |
| LibraryPath | (empty) | libviiper: full path to `libVIIPER.dll`. Empty = next to the plugin, then `%LOCALAPPDATA%\GameRumbleHaptics` |
| ViiperHost / ViiperPort | 127.0.0.1 / 3242 | server backend: where the VIIPER server's management API listens. Local, no password |
| AutoStart | true | Switch the virtual controller on when the plugin loads. Set false and use the "Game rumble on/off" action if you only want it while gaming |
| ReconnectSeconds | 3 | Wait before retrying when VIIPER is not reachable or setup failed (the libviiper backend backs off up to 30 s) |
| MinStrength | 1 | Game strength below this counts as no rumble |
| WeakMax / MediumMax | 85 / 170 | Upper bounds of the weak and medium levels |
| WeakIntervalMs / MediumIntervalMs / StrongIntervalMs | 200 / 140 / 90 | Time between pulses while rumble is held |
| MinGapMs | 60 | Minimum time between any two pulses |
| VerboseLog | false | Log every vibration change a game sends, and libVIIPER's debug/info messages |

Waveforms are chosen in `src\package\events\extra\eventMapping.yaml` (rebuild after editing). The file lists all 15
available names and shows how to override a waveform for the MX Master 4 only.

## Troubleshooting

- **"libVIIPER.dll not found"**: the log lists every place that was searched. Run `scripts\Get-LibViiper.ps1` and rebuild, or
  set `LibraryPath`. `scripts\Check-Environment.ps1` shows whether the installed file still matches its pin.
- **"does not export ..."**: that `libVIIPER.dll` is not a release this plugin's bindings match. Use VIIPER v0.9.x.
- **"NewUSBServer failed"**: the address in `UsbIpAddress` is probably in use. Change the port.
- **"CreateXbox360Device failed"**: usbip-win2 is missing, is not version 0.9.8.1, or this user may not attach USB/IP
  devices. If usbip-win2 is installed, switch to `"Backend": "server"`, where VIIPER's own process does the attaching.
  With `VerboseLog` on, libVIIPER's own messages end up in `rumble.log`.
- **Server backend: "VIIPER server not reachable"**: start the server (`viiper server`) or fix `ViiperHost` / `ViiperPort`.
  The plugin keeps retrying.
- **Server backend: "VIIPER answered with an error"**: if it mentions authentication, the server was started with
  `--api.require-localhost-auth`. Passwords are not supported by this plugin, so turn that option off.
- **The log says the controller is ready, but `joy.cpl` shows nothing**: the USB/IP attach did not happen. Restart Windows
  after installing usbip-win2, and try the `server` backend.
- **"Rumble test" does nothing**: confirm the mouse appears in Options+, that haptic feedback is not turned off there, that
  the `HasHapticMapping` line is in `src\package\metadata\LoupedeckPackage.yaml`, and that `events\extra\eventMapping.yaml`
  is in the build output. The Logi Plugin Service writes event logs under
  `%LOCALAPPDATA%\Logi\LogiPluginService\Logs\messages\eventSources` and `...\Logs\testing\event_sources.txt`
  (enable logging as described in the SDK's "Logi Plugin Service Logging" page).
- **Test action works but games do not buzz the mouse**: the log never shows "First rumble received". The game is not
  sending vibration to the virtual controller. If you also have a physical controller, the game usually sends rumble to
  that one; some games only rumble a controller that is actively being used for input.
- **Too buzzy or too faint**: change the intervals and thresholds in `settings.json`, or pick other waveforms.

## Project layout

```
src\GameRumblePlugin.csproj        project: net10.0, PluginApi reference, package assembly, dev link/reload
src\GameRumblePlugin.cs            plugin entry point: registers the haptic events, starts the bridge
src\GameRumbleApplication.cs       Application stub the SDK requires next to the plugin class
src\RumbleBridge.cs                turns rumble values into timed haptic events (levels, intervals)
src\IPadBackend.cs                 what a virtual-controller backend provides
src\LibViiperPad.cs                backend: embedded libVIIPER (default)
src\LibViiperNative.cs             P/Invoke declarations for libVIIPER, DLL discovery and export check
src\ViiperPad.cs                   backend: client of a VIIPER server over TCP
src\RumbleSettings.cs, RumbleLog.cs  settings.json and a small file logger
src\Actions\                       "Rumble test", "Game rumble on/off" and "Stop rumble" actions
src\package\metadata\              LoupedeckPackage.yaml (manifest) and Icon256x256.png
src\package\events\                haptic event declarations and the event -> waveform mapping
dependencies.json                  what is downloaded, from where, and the SHA-256 it must have
.github\workflows\build.yml        compiles the plugin on every push (self-hosted Windows runner)
.github\workflows\checks.yml       source checks and tests on every push and pull request (GitHub-hosted)
Install.cmd                        double-click install (runs scripts\Install.ps1); -Uninstall undoes it
scripts\Install.ps1                checks, gets what is missing, builds, links and tests
scripts\Get-LibViiper.ps1          downloads libVIIPER from its release, checks hash and signature, installs it
scripts\Check-Environment.ps1      pre-flight checks for building and testing (optionally compiles)
.github\ISSUE_TEMPLATE\            bug report form; the pull request template is next to it
docs\HANDOFF.md, DECISIONS.md      maintainer handoff (status, risks, playbooks) and the decision log
docs\FIRST-RUN.md                  the ten-minute checklist for the first install on the PC with the mouse
tools\verify\                      static checks and the mutation test: python tools\verify\verify.py
tests\stub\PluginApi.cs            stand-in for the Logitech SDK, so the plugin compiles without it
tests\GameRumble.Tests\Tests.cs     behaviour tests: dotnet run --project tests\GameRumble.Tests
tests\GameRumble.Tests\ViiperPadTests.cs   the server backend against a stand-in VIIPER server
CONTRIBUTING.md, MAINTAINERS.md, SECURITY.md   how to contribute, who maintains it, how to report a vulnerability
```

## Dependencies and integrity

Nothing third-party is committed to this repository. What the build and the plugin need, and how each piece is checked:

| Dependency | Needed for | Where it comes from | How it is verified |
|------------|-----------|---------------------|--------------------|
| `libVIIPER.dll` | the default `libviiper` backend (build copies it next to the plugin) | the `viiper-libVIIPER-windows-amd64.zip` asset of VIIPER release v0.9.0, downloaded by `scripts\Get-LibViiper.ps1` | the archive's SHA-256 must equal the pin in `dependencies.json`; the extracted DLL must carry a valid Authenticode signature; a stamp file records what was installed, so a later change is noticed |
| usbip-win2 0.9.8.1 | run time (kernel driver) | its [release page](https://github.com/vadimgrn/usbip-win2/releases/tag/v.0.9.8.1), installed once as administrator, or via VIIPER's installer | `Install.cmd` downloads it after you say yes and checks the SHA-256 in `dependencies.json` and its signature; by hand, compare the digest GitHub shows next to the installer. `Check-Environment.ps1` reports the installed version |
| `PluginApi.dll` | compile | installed by Logi Options+ (proprietary, never copied) | not downloadable; the project references it in place |
| .NET 10 SDK, LogiPluginTool | compile / package | winget and NuGet | NuGet checks package integrity and signatures |

**How the pin works.** `Get-LibViiper.ps1` downloads the asset, hashes it, and compares with `dependencies.json`. On a
mismatch it deletes the download, installs nothing and exits with code 3, which fails the build with error `GRM002`.
It never falls back to "use it anyway".

**Verifying the pin yourself.** The value pinned for v0.9.0 is the SHA-256 GitHub displays next to
`viiper-libVIIPER-windows-amd64.zip` on the
[release page](https://github.com/Alia5/VIIPER/releases/tag/v0.9.0). It was read from that page, not computed from a
downloaded file, so check it against the page and against your own download:

```powershell
Get-FileHash .\viiper-libVIIPER-windows-amd64.zip -Algorithm SHA256
```

**Updating a pin (maintainers).** Run `.\scripts\Get-LibViiper.ps1 -ComputeOnly`: it downloads the asset and prints its
SHA-256 and signature without installing anything. Compare the hash with the digest on the release page, then update
`version`, `releasePage`, `asset`, `url` and `sha256` in `dependencies.json` together. A new libVIIPER may change its API,
so re-check `src\LibViiperNative.cs` against its header before bumping.

## Contributing and maintenance

This project is meant to have more than one maintainer. Start with [CONTRIBUTING.md](CONTRIBUTING.md). The current state,
the list of things that are assumed but not yet verified, and the maintenance playbooks are in
[docs/HANDOFF.md](docs/HANDOFF.md); the reasons behind the design are in [docs/DECISIONS.md](docs/DECISIONS.md).
[MAINTAINERS.md](MAINTAINERS.md) says who maintains what, and [SECURITY.md](SECURITY.md) how to report a vulnerability.
`python tools/verify/verify.py` runs the repository's static checks, see [tools/verify/README.md](tools/verify/README.md).

## License

GPL-3.0-or-later, see [LICENSE](LICENSE). libVIIPER is GPL-3.0 and its documentation says that linking against it
requires your application to be GPL-3.0 compatible, which is why this project uses the same license. See
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) for what is, and is not, bundled. `libVIIPER.dll` and the Logi SDK's
`PluginApi.dll` are not part of this repository.

## Libraries and drivers considered

Drivers / backends that provide the virtual controller:

| Option | Used | What we lose by not using it |
|--------|------|------------------------------|
| VIIPER + usbip-win2, embedded as libVIIPER | **yes (default)** | n/a. Costs a native GPL-3.0 DLL inside the Logi Plugin Service and a pre-1.0 API |
| VIIPER server over TCP | yes (`server` backend) | n/a. A second process to run, but nothing native inside the Logi service |
| ViGEmBus 1.22 | no | Retired, so no future fixes. It would be one system component instead of two and a tiny API |
| HIDMaestro (UMDF2 driver + .NET SDK, MIT) | no | No usbip-win2 and an in-process SDK. But its README says a process that is not elevated cannot create controllers, and the Logi Plugin Service is probably not elevated (unverified). It also lists .NET 10 as a requirement. Using it would mean a separate elevated helper program |
| DuoController (UMDF2) | no | Emulates an Xbox Elite pad, not an Xbox 360 one, through a native C API. Its README documents building it with the WDK; a signed release could not be confirmed |
| LizardByte libvirtualhid / Virtual HID Driver | no | HID-only; its docs say XInput is not a direct target, so XInput rumble from games would not reach it |
| WinUHid, vJoy | no | HID / DirectInput devices rather than XInput pads. Judged from HIDMaestro's comparison table and memory, not tested |

Libraries:

| Library | Used | What we lose by not using it |
|---------|------|------------------------------|
| libVIIPER (shared library) | **yes (default)** | n/a |
| `Viiper.Client` (NuGet, MIT) | no | Typed API for every device type, async helpers, and password/encrypted sessions for remote servers. It targets net10.0 only and lags the server (0.7.0 in June, server 0.9.0 in October). The ~250 lines in `ViiperPad.cs` replace it for the `server` backend |
| Nefarius.ViGEm.Client + native ViGEmClient.dll | no | Only needed for the ViGEmBus backend. Nothing lost on this one |
| Rust and Python ViGEm wrappers (vigem-rust, vigem-client, vgamepad) | no | Not usable from a C# plugin |
| Vortice.XInput, SharpDX.XInput, Windows.Gaming.Input | no | They read a pad's state and send vibration to real pads; none of them can observe what a game sends to a pad, which is why a virtual pad is needed |
| Serilog, NLog, Microsoft.Extensions.Logging | no | Structured logging, sinks and configurable rotation. A small file logger (a queue and one short-lived writer thread) replaces them |
| Newtonsoft.Json | no | Nothing material: System.Text.Json (in .NET) reads the settings and VIIPER's replies |
| YamlDotNet | no | Nothing: the YAML files are only read by the Logi Plugin Service |
| Haptic Web Plugin (REST/WebSocket) | no | Nothing: inside a plugin we raise haptic events directly |
| Logi `PluginApi.dll` | yes | Unavoidable: it is the SDK itself |
| System.Net.Sockets, System.Text.Json, System.Threading, System.Runtime.InteropServices (in .NET) | yes | n/a |

## Notes

- To games, the virtual controller is a real Xbox 360 controller, and it exists as long as the plugin is switched on.
  That can change on-screen button prompts or controller order in some games.
- libVIIPER's own default would listen for USB/IP connections on every network interface. This plugin always sets a
  localhost address (`UsbIpAddress`), and warns in the log if you change it to something else.
- The Go runtime inside `libVIIPER.dll` cannot be unloaded, so the DLL stays loaded until the Logi Plugin Service exits.
  Switching the pad off and on again works; only the DLL itself remains in memory.
- VIIPER is pre-1.0, so its API could change. The bindings follow its documented API as of VIIPER 0.9.x.
- How anti-cheat systems treat a virtual USB controller has not been checked, so be careful in competitive games.
- The idea and the weak/medium/strong pulse approach follow [MX Options](https://github.com/nictonus/mxoptions); this
  plugin is independent code written for the Logi Actions SDK.
