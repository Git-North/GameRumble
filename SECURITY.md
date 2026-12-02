# Security policy

## Reporting a vulnerability

Please do not open a public issue for a security problem. Use GitHub's private vulnerability reporting for this repository
(the Security tab, "Report a vulnerability"). If that is not enabled, contact a maintainer listed in [MAINTAINERS.md](MAINTAINERS.md)
privately and ask for a secure channel.

Include what you found, how to reproduce it, and what you think the impact is. You will get an answer as soon as a
maintainer can read it; this is a volunteer project and there is no guaranteed response time.

## Supported versions

Only the current `main` branch and the latest release are supported.

## What this project touches

- The plugin runs inside the Logi Plugin Service with the privileges of the logged-in user and loads a native library
  (`libVIIPER.dll`) into it.
- The default backend starts a USB/IP server on `localhost:3245` (a setting) and creates a virtual USB game controller
  through the usbip-win2 kernel driver.
- The scripts download one release asset from GitHub and install it only if its SHA-256 matches the pin in
  `dependencies.json` and its signature is valid.
- The CI workflow runs on a self-hosted runner. Anyone with push access can run code there.

## Examples of what counts as a vulnerability

- Anything that makes the embedded USB/IP server listen on a non-loopback address by default.
- A way around the hash or signature check in `scripts\Get-LibViiper.ps1`, or a way to make the build run a different file.
- A script or workflow construct that lets a pull request, an issue or a branch name execute code on a maintainer's machine.
- Writing secrets or personal data to `rumble.log`.

## Out of scope

Problems in VIIPER, usbip-win2, Logi Options+ or the Logi SDK belong to those projects. Please report them there. If a
problem there affects this project, tell us as well so that we can document or work around it.
