# Decision log

The significant decisions behind this project, with what was considered and what each choice costs. Status is "accepted"
unless stated. Confidence says how well the facts behind a decision are established: high, medium or low. Add a new entry
(and do not rewrite old ones) when you change course. The sources are listed at the end; they were consulted in
October and November 2026 and were not re-verified when this file was written.

## Decision 1: a Logi Options+ plugin written in C#

- **Context:** the goal is game rumble on the MX Master 4. Options+ owns the haptic motor, and the SDK's way to trigger it
  is a haptic event raised by a plugin.
- **Decision:** a C# plugin on the Logi Actions SDK (haptic events declared in YAML, mapped to waveforms, raised from code).
- **Alternatives:** MX Options, an unofficial Options+ replacement with a "Game rumble" feature, which cannot run alongside
  Options+; a standalone program that drives the mouse through the third-party Haptic Web Plugin from the Logi Marketplace
  (no .NET in our code, but a second process and a dependency on someone else's plugin); the Node.js SDK (alpha, limited
  features, whether it supports haptics was not checked); Rust or other languages (no SDK).
- **Consequences:** building needs the .NET SDK and the proprietary `PluginApi.dll`; the plugin runs inside the Logi Plugin Service.
- **Confidence:** high that C# is the full-featured path, medium on the alternatives' details.

## Decision 2: the virtual controller comes from VIIPER and usbip-win2

- **Context:** the only way to see the rumble a game sends is to be the controller it sends it to. Libraries that read
  or drive XInput cannot observe that. ViGEmBus, the usual choice, is retired (its repository was archived in November
  2023). The requirements were: use a maintained driver if one exists, write no driver of our own, depend on as little as possible.
- **Decision:** VIIPER (user-space USB device emulation) on top of the signed usbip-win2 kernel driver, which VIIPER's
  documentation requires in exactly version 0.9.8.1.
- **Alternatives:** ViGEmBus 1.22 (works, retired, one system component fewer, tiny API; an earlier version of this
  project used it with `Nefarius.ViGEm.Client` and a native `ViGEmClient.dll`); HIDMaestro (maintained, in-process .NET
  SDK, but its README says a process that is not elevated cannot create controllers, it lists .NET 10 as a requirement and
  signs its driver with a self-signed certificate); DuoController (emulates an Xbox Elite pad through a native API, built
  with the WDK); LizardByte libvirtualhid (HID only, XInput is not a target); WinUHid and vJoy (HID and DirectInput devices).
- **Consequences:** two system components (usbip-win2 and VIIPER or libVIIPER), a pre-1.0 API, and an installer that may
  add a public "USBIP" test-signing authority to the trusted roots (removable with `certlm.msc`).
- **Confidence:** medium. VIIPER is used by DS4Windows builds and other projects, but it is young.

## Decision 3: libVIIPER embedded by default, the VIIPER server as a fallback

- **Context:** libVIIPER runs the whole emulation inside our process (no separate server). Whether it can attach the
  device from the unelevated Logi Plugin Service was not established.
- **Decision:** `"Backend": "libviiper"` is the default (P/Invoke into `libVIIPER.dll`); `"Backend": "server"` is a small
  TCP client of VIIPER's documented API using only the .NET base class library.
- **Alternatives:** server only (an extra process to run); embedded only (no way out if attaching fails); the
  `Viiper.Client` NuGet package (net10.0 only and it lags the server release).
- **Consequences:** the Go runtime inside the DLL cannot be unloaded, so the DLL stays in the service until it exits; two
  backends to keep working; strict rules for native callbacks (see `tools/verify/check_csharp.py`).
- **Confidence:** medium. The embedded path is untested (risks R4 and R5).

## Decision 4: no NuGet packages

- **Decision:** the plugin uses only the .NET base class library: `System.Text.Json` for settings and VIIPER's replies,
  `System.Net.Sockets` for the server backend, a 40-line file logger.
- **Alternatives:** Serilog or NLog (structured logging, sinks), Newtonsoft.Json, YamlDotNet (not needed, the YAML is only
  read by the Logi service), `Nefarius.ViGEm.Client` (only for the old backend).
- **Consequences:** a smaller supply-chain surface and nothing to restore; no structured logging.
- **Confidence:** high.

## Decision 5: target net10.0

- **Context:** a plugin's target framework must match the `PluginApi.dll` of the installed Logi Plugin Service. The SDK
  documentation and the official generator still show .NET 8, but several 2026 plugin projects report that Plugin Service
  6.4 and newer ship a .NET 10 `PluginApi.dll` and that net8.0 projects then fail with error CS1705.
- **Decision:** `net10.0`, the .NET 10 SDK pinned in `global.json`, `minimumLoupedeckVersion: "6.4"` in the manifest.
- **Alternatives:** net8.0 for older services (change the project file by hand; the pre-flight reports the mismatch).
  Never build against the `PluginApi.dll` inside the LogiPluginTool package: it is an older .NET 8 build, and the
  installed service can silently refuse to load a plugin built against it.
- **Consequences:** a user on a service older than 6.4 must retarget.
- **Confidence:** medium (community reports, not Logitech documentation).

## Decision 6: GPL-3.0-or-later

- **Context:** libVIIPER is GPL-3.0 and its documentation says that linking against it requires a GPL-3.0 compatible
  application. The author wanted the project open source anyway.
- **Decision:** GPL-3.0-or-later for this project, SPDX headers in every source file, `LICENSE` and `THIRD-PARTY-NOTICES.md`.
- **Consequences:** a release that bundles `libVIIPER.dll` must carry the license text and point to the matching source.
  How this interacts with the proprietary Logi SDK (never redistributed here) was not reviewed by a lawyer (risk R11).
- **Confidence:** high on the libVIIPER requirement, low on the Logi SDK interplay.

## Decision 7: dependencies are downloaded from their releases, pinned by hash, never committed

- **Context:** the requirement was to fetch dependencies from their releases with hash checks and not to put them in the repository.
- **Decision:** `dependencies.json` pins the libVIIPER release asset by SHA-256. `scripts\Get-LibViiper.ps1` downloads it,
  compares the hash, extracts `libVIIPER.dll`, requires a valid Authenticode signature, and records what it installed. The
  build runs it when the DLL is missing, and an integrity failure (exit code 3) fails the build with error GRM002.
- **Alternatives:** committing the DLL (a GPL binary in the repo, bloat); downloading without a pin (trust on first use);
  pinning the DLL instead of the archive (its hash is unknown without downloading it).
- **Consequences:** the pin was read from the digest GitHub displays on the release page, not computed from the file
  (risk R7). usbip-win2 is not automated: its installer asset and digest could not be established.
- **Confidence:** medium.

## Decision 8: how rumble becomes pulses

- **Context:** the motor plays 15 short fixed waveforms; it cannot hum continuously.
- **Decision:** the larger of the two motor values picks a level (up to 85, up to 170, above); each level repeats its
  own waveform (subtle_collision, damp_collision, sharp_collision) every 200, 140 or 90 ms; escalation pulses at once but never
  closer than 60 ms to the last pulse; switching the virtual pad on or off plays a confirmation. Everything is a setting.
- **Consequences:** a pulse train, not true rumble. The numbers are guesses (risk R6).
- **Confidence:** low on the feel, high on the invariants (checked by the model in `tools/verify`).

## Decision 9: verification without a compiler

- **Context:** the authoring environment had no C# compiler, PowerShell, network or hardware.
- **Decision:** static checks, a scheduler model and a mutation test, shipped in `tools/verify`, so that the knowledge of how
  the project was verified outlives the environment it was built in.
- **Consequences:** the checks are heuristics and need upkeep; a real build is still the first thing to do.
- **Confidence:** high that the checks work as described, none that the code compiles.

## Decision 10: CI on a self-hosted runner, push only, no artifacts

- **Context:** compiling needs `PluginApi.dll`, which only exists where Options+ is installed. GitHub recommends
  self-hosted runners for private repositories only, because a pull request from a fork can run code on the runner.
- **Decision:** `.github\workflows\build.yml` runs on `[self-hosted, Windows, X64]`, triggers only on push and manual dispatch,
  has a read-only token, uses no secrets, never writes the dev link or reloads the service, never runs `dotnet clean` and
  uploads nothing. The checks enforce, for every workflow, that nothing which runs on a self-hosted runner listens to events
  outsiders can trigger.
- **Consequences:** pull requests get no automatic build. A hosted workflow running `tools/verify` would fix that (see the
  tools README).
- **Confidence:** high on the security reasoning, none that the workflow runs (risk R10).

## Sources

- MX Options, an unofficial Options+ replacement with a game rumble feature: https://github.com/nictonus/mxoptions
- Logi Actions SDK documentation: https://logitech.github.io/actions-sdk-docs/
- Logitech's sample plugins, including a haptics plugin on .NET 10: https://github.com/Logitech/actions-sdk
- LogiPluginTool: https://www.nuget.org/packages/LogiPluginTool
- VIIPER: https://github.com/Alia5/VIIPER and its v0.9.0 release: https://github.com/Alia5/VIIPER/releases/tag/v0.9.0
- A mirror of the VIIPER documentation (a fork's copy), used for the libVIIPER C# bindings: https://dualsenseclient.github.io/VIIPER/
- usbip-win2: https://github.com/vadimgrn/usbip-win2 and https://github.com/vadimgrn/usbip-win2/releases/tag/v.0.9.8.1
- HIDMaestro: https://github.com/hifihedgehog/HIDMaestro
- Reports that Plugin Service 6.4 ships a .NET 10 `PluginApi.dll`:
  https://github.com/UTshion/Loupedeck-AudioControlPlugin/pull/1,
  https://github.com/KobeBrandt/docker-logi-plugin/pull/4,
  https://github.com/Logitech/cto-HomeAssistantPlugin-OptionsPlus/issues/9,
  https://github.com/aka23/loupedeck-nowplaying-artwork and
  https://github.com/flcdrg/logi-now-playing
- GitHub's guidance on self-hosted runners: https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/add-runners
