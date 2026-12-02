# Third-party notices

This plugin is licensed under the GNU General Public License, version 3 or (at your option) any later version
(SPDX: GPL-3.0-or-later). The full license text is in `LICENSE`. Put your own name in the copyright
holder line of any release you publish.

## libVIIPER (used by the default "libviiper" backend)

- Project: VIIPER, https://github.com/Alia5/VIIPER, Copyright (C) Peter Repukat
- License: GPL-3.0. The VIIPER documentation states that linking against libVIIPER requires your application to be
  GPL-3.0 compatible.
- This repository does **not** contain `libVIIPER.dll`. `scripts/Get-LibViiper.ps1` (also run by the build) downloads the
  `viiper-libVIIPER-windows-amd64.zip` asset of the VIIPER release pinned in `dependencies.json`, checks its SHA-256 and the
  DLL's Authenticode signature, and installs it into `src/native`, which is git-ignored.
- If you publish a release that bundles `libVIIPER.dll` (for example inside a `.lplug4`), also ship the GPL-3.0 text
  and tell recipients where the corresponding source of that exact libVIIPER version is (the VIIPER repository at the
  matching release tag), or make that source available alongside your release.

## usbip-win2 (required on the machine, not bundled)

- https://github.com/vadimgrn/usbip-win2 provides the USB/IP client driver that VIIPER uses on Windows.
  VIIPER requires version 0.9.8.1. It is installed separately and is not part of this repository.

## Logi Actions SDK (not bundled)

- The plugin is built against `PluginApi.dll` from the Logi Options+ / Logi Plugin Service installation.
  That file is proprietary and is never copied into this repository or its releases.
  Check the Logi Actions SDK terms yourself before publishing.

This file is a convenience summary, not legal advice.
