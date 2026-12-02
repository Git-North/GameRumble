#!/usr/bin/env python3
"""Mutation test for the checks: break a copy of the repository on purpose and require the intended check to notice.

A check that has never failed proves nothing. Run this after changing anything in tools/verify: every mutation below
must be reported by the check named next to it. If you add a rule to a check, add a mutation here that violates it.

Usage:  python tools/verify/mutation_test.py [--repo PATH] [--filter TEXT]
Exit:   0 = every mutation was caught by its check, 1 = at least one survived, 2 = the repository itself fails the checks
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import common  # noqa: E402
import verify  # noqa: E402


# ---- helpers: each returns a function that breaks a copy of the repository ----------------------------------------

def edit(path, old, new, count=1):
    def apply(root):
        file = root / path
        text = file.read_bytes().decode("utf-8")
        if old not in text:
            raise AssertionError("mutation target not found in %s: %r" % (path, old[:70]))
        file.write_bytes(text.replace(old, new, count).encode("utf-8"))
    return apply


def transform(path, function):
    def apply(root):
        file = root / path
        file.write_bytes(function(file.read_bytes().decode("utf-8")).encode("utf-8"))
    return apply


def write(path, data):
    def apply(root):
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return apply


def small_icon(root):
    from PIL import Image
    Image.new("RGBA", (100, 100), (0, 0, 0, 255)).save(root / "src/package/metadata/Icon256x256.png")


W = ".github/workflows/build.yml"
CS = "src/"
OTHER_WORKFLOW = """name: other
on:
  pull_request:
permissions:
  contents: read
jobs:
  x:
    runs-on: [self-hosted, Windows]
    steps:
      - run: echo hi
"""

# (name, check that must report it, mutation)
MUTATIONS = [
    # ---- C# ----
    ("cs: call without semicolon", "csharp", edit(CS + "GameRumblePlugin.cs", 'RumbleLog.Info("Plugin loading");', 'RumbleLog.Info("Plugin loading")')),
    ("cs: assignment without semicolon", "csharp", edit(CS + "RumbleBridge.cs", "this._raise = raise;", "this._raise = raise")),
    ("cs: unbalanced brace", "csharp", transform(CS + "RumbleLog.cs", lambda t: t.rstrip()[:-1] + "\n")),
    ("cs: invalid escape sequence", "csharp", edit(CS + "ViiperPad.cs", '"\\0"', '"\\q"')),
    ("cs: tab character", "csharp", edit(CS + "RumbleLog.cs", "    internal static class RumbleLog", "\tinternal static class RumbleLog")),
    ("cs: P/Invoke parameter type changed", "csharp", edit(CS + "LibViiperNative.cs", "UInt16 idVendor", "UInt32 idVendor")),
    ("cs: bool parameter not marshaled as one byte", "csharp",
     edit(CS + "LibViiperNative.cs", "[MarshalAs(UnmanagedType.I1)] Boolean autoAttachLocalhost", "Boolean autoAttachLocalhost")),
    ("cs: calling convention dropped", "csharp",
     edit(CS + "LibViiperNative.cs", "[DllImport(Lib, CallingConvention = CallingConvention.Cdecl)]", "[DllImport(Lib)]")),
    ("cs: required export forgotten", "csharp", edit(CS + "LibViiperNative.cs", ', "RemoveXbox360Device",', ",")),
    ("cs: callback calls into libVIIPER", "csharp",
     edit(CS + "LibViiperPad.cs", "active.Pad.RaiseRumble(leftMotor, rightMotor);", "LibViiperNative.CloseUSBServer(handle);")),
    ("cs: native callback delegate not static", "csharp",
     edit(CS + "LibViiperPad.cs", "private static readonly VIIPERLogCallbackDelegate LogCallback = OnNativeLog;",
          "private VIIPERLogCallbackDelegate LogCallback = OnNativeLog;")),
    ("cs: teardown no longer closes the server", "csharp",
     edit(CS + "LibViiperPad.cs", "LibViiperNative.CloseUSBServer(server);", "// LibViiperNative.CloseUSBServer(server);")),
    ("cs: rumble callback takes the lifecycle lock", "csharp",
     edit(CS + "RumbleBridge.cs", "var previous = this._level;", "var previous = this._level; lock (this._lifecycle) { }")),
    ("cs: Plugin class loses an override", "csharp", edit(CS + "GameRumblePlugin.cs", "public override Boolean HasNoApplication => true;", "")),
    # ---- build and packaging ----
    ("build: event constant renamed", "build", edit(CS + "RumbleBridge.cs", 'public const String Weak = "rumbleWeak";', 'public const String Weak = "rumbleWeakX";')),
    ("build: csproj targets net8.0", "build", edit(CS + "GameRumblePlugin.csproj", "<TargetFramework>net10.0</TargetFramework>", "<TargetFramework>net8.0</TargetFramework>")),
    ("build: csproj undefined property", "build", edit(CS + "GameRumblePlugin.csproj", 'Lines="$(PackageRoot)"', 'Lines="$(PackageRooot)"')),
    ("build: PluginApi.dll would be copied", "build", edit(CS + "GameRumblePlugin.csproj", "<Private>false</Private>", "<Private>true</Private>")),
    ("build: integrity exit code no longer fails the build", "build", edit(CS + "GameRumblePlugin.csproj", "'$(FetchExitCode)' == '3'", "'$(FetchExitCode)' == '9'")),
    ("build: manifest name differs", "build", edit(CS + "package/metadata/LoupedeckPackage.yaml", "name: GameRumble\n", "name: GameRumbl\n")),
    ("build: manifest has an undocumented key", "build", transform(CS + "package/metadata/LoupedeckPackage.yaml", lambda t: t + "description: x\n")),
    ("build: manifest drops the haptics capability", "build", edit(CS + "package/metadata/LoupedeckPackage.yaml", "    - HasHapticMapping", "    - SomethingElse")),
    ("build: unknown waveform", "build", edit(CS + "package/events/extra/eventMapping.yaml", "DEFAULT: subtle_collision", "DEFAULT: subtle_collisionn")),
    ("build: event without a mapping", "build", edit(CS + "package/events/extra/eventMapping.yaml", "    padOff:\n        DEFAULT: damp_state_change\n", "")),
    ("build: icon has the wrong size", "build", small_icon),
    ("build: LICENSE edited", "build", transform("LICENSE", lambda t: t + "x\n")),
    ("build: pinned hash truncated", "build", edit("dependencies.json", '1167c"', '1167"')),
    ("build: pinned asset renamed", "build", edit("dependencies.json", '"asset": "viiper-libVIIPER-windows-amd64.zip"', '"asset": "libVIIPER.dll"')),
    ("build: signature requirement switched off", "build", edit("dependencies.json", '"requireSignedFile": true', '"requireSignedFile": false')),
    ("build: script reads a field the pin lacks", "build", edit("scripts/Get-LibViiper.ps1", "$dep.extract", "$dep.extractt")),
    ("build: .gitignore stops protecting the DLL", "build", edit(".gitignore", "src/native/*\n", "")),
    # ---- PowerShell and workflows ----
    ("scripts: PowerShell 7 operator", "scripts", edit("scripts/Get-LibViiper.ps1", "exit $exitCode", "if ($exitCode) { Write-Host 'x' } && exit $exitCode")),
    ("scripts: missing brace", "scripts", edit("scripts/Check-Environment.ps1", "else { Write-Host '' }", "else { Write-Host ''")),
    ("scripts: Join-Path with three arguments", "scripts", edit("scripts/Check-Environment.ps1", "Join-Path (Join-Path $repoRoot 'src') 'native'", "Join-Path $repoRoot 'src' 'native'")),
    ("scripts: variable overwrites the -Build switch", "scripts", edit("scripts/Check-Environment.ps1", "$osBuild = [Environment]", "$build = [Environment]")),
    ("scripts: non-ASCII character", "scripts", edit("scripts/Get-LibViiper.ps1", "Downloading $($dep.url)", "Downloading \u2014 $($dep.url)")),
    ("scripts: Tls13 enum", "scripts", edit("scripts/Get-LibViiper.ps1", "$ProgressPreference = 'SilentlyContinue'", "$ProgressPreference = 'SilentlyContinue'\n$x = [Net.SecurityProtocolType]::Tls13")),
    ("workflow: pull_request trigger", "scripts", edit(W, "on:\n  push:", "on:\n  pull_request:\n  push:")),
    ("workflow: pull_request_target trigger", "scripts", edit(W, "  workflow_dispatch:\n", "  workflow_dispatch:\n  pull_request_target:\n")),
    ("workflow: write permissions", "scripts", edit(W, "contents: read", "contents: write")),
    ("workflow: no top-level permissions", "scripts", edit(W, "permissions:\n  contents: read\n\n", "")),
    ("workflow: runs on a hosted runner", "scripts", edit(W, "[self-hosted, Windows, X64]", "windows-latest")),
    ("workflow: dotnet clean added", "scripts",
     edit(W, "      - name: Build (Release)", "      - name: Clean\n        run: |\n          dotnet clean src\\GameRumblePlugin.csproj\n          if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n\n      - name: Build (Release)")),
    ("workflow: artifact upload added", "scripts", edit(W, "      - name: Stop build servers", "      - name: Upload\n        uses: actions/upload-artifact@v4\n        with:\n          path: bin\n\n      - name: Stop build servers")),
    ("workflow: credentials persisted", "scripts", edit(W, "persist-credentials: false", "persist-credentials: true")),
    ("workflow: exit code unchecked", "scripts", edit(W, "-v:minimal\n          if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }", "-v:minimal\n          Write-Host done")),
    ("workflow: secret used", "scripts", edit(W, "DOTNET_NOLOGO: '1'", "DOTNET_NOLOGO: '1'\n  TOKEN: ${{ secrets.MY_TOKEN }}")),
    ("workflow: dev link no longer skipped", "scripts", edit(W, " -p:SkipPluginReload=true", "")),
    ("workflow: package file list drifts", "scripts", edit(W, "'metadata\\Icon256x256.png',", "'metadata\\Icon512x512.png',")),
    ("workflow: PowerShell 7 syntax in a step", "scripts", edit(W, 'Write-Host "Plugin package layout is complete in $root"', "if ($root) { Write-Host ok } && Write-Host done")),
    ("workflow: another self-hosted workflow listens to pull requests", "scripts", write(".github/workflows/other.yml", OTHER_WORKFLOW)),
    # ---- documentation ----
    ("docs: undocumented setting", "docs", edit(CS + "RumbleSettings.cs", "public Boolean VerboseLog { get; set; } = false;", "public Boolean VerboseLog { get; set; } = false;\n\n        public Int32 SecretKnob { get; set; } = 1;")),
    ("docs: README default differs from the code", "docs", edit("README.md", "| 200 / 140 / 90 |", "| 200 / 140 / 80 |")),
    ("docs: broken anchor", "docs", edit("README.md", "(#dependencies-and-integrity)", "(#dependencies-and-integrityy)")),
    ("docs: table row with a missing column", "docs", edit("README.md", "| Backend | libviiper | ", "| Backend | ")),
    ("docs: stale instruction from an earlier design", "docs", edit("README.md", "Every build downloads", "Copy this package over the generated project; every build downloads")),
    ("docs: link to a missing file", "docs", edit("README.md", "(LICENSE)", "(LICENSEE)")),
    ("docs: inline path that does not exist", "docs", transform("README.md", lambda t: t + "\nSee `src\\NoSuchFile.cs`.\n")),
    ("docs: README forgets the pinned version", "docs", transform("README.md", lambda t: t.replace("v0.9.0", "v0.9.9"))),
    ("docs: log message no longer documented", "docs", transform("README.md", lambda t: t.replace("VIIPER server not reachable", "server missing"))),
    ("docs: script switch that does not exist", "docs", transform("README.md", lambda t: t + "\nRun `scripts\\Check-Environment.ps1 -Nonsense`.\n")),
    ("build: issue form item without a label", "build", edit(".github/ISSUE_TEMPLATE/bug_report.yml", "      label: Backend\n", "")),
    ("build: issue form with an unknown item type", "build", edit(".github/ISSUE_TEMPLATE/bug_report.yml", "type: dropdown", "type: dropdownn")),
    ("build: blank issues enabled", "build", edit(".github/ISSUE_TEMPLATE/config.yml", "blank_issues_enabled: false", "blank_issues_enabled: true")),
    ("build: pull request template removed", "build", lambda root: (root / ".github/pull_request_template.md").unlink()),
    ("docs: handoff links to a missing document", "docs", edit("docs/HANDOFF.md", "(DECISIONS.md)", "(DECISIONSS.md)")),
    ("docs: handoff names a file that does not exist", "docs", edit("docs/HANDOFF.md", "`src\\RumbleBridge.cs`", "`src\\RumbleBridgee.cs`")),
    ("docs: stale phrase in a document that is not exempt", "docs", transform("CONTRIBUTING.md", lambda t: t + "\nCopy this package over the generated project.\n")),
    # ---- hygiene ----
    ("hygiene: binary committed", "hygiene", write("scripts/helper.exe", b"MZ\x90\x00fake")),
    ("hygiene: CRLF line endings", "hygiene", transform("THIRD-PARTY-NOTICES.md", lambda t: t.replace("\n", "\r\n"))),
    ("hygiene: trailing whitespace", "hygiene", edit("THIRD-PARTY-NOTICES.md", "# Third-party notices\n", "# Third-party notices \n")),
    ("hygiene: non-ASCII in documentation", "hygiene", transform("THIRD-PARTY-NOTICES.md", lambda t: t + "\nSee \u2014 this.\n")),
    ("hygiene: missing final newline", "hygiene", transform("src/native/README.txt", lambda t: t.rstrip("\n"))),
    # ---- scheduler model ----
    ("scheduler: escalation rule changed in C#", "scheduler", edit(CS + "RumbleBridge.cs", "level > previous", "level >= previous")),
    ("scheduler: minimum gap formula changed in C#", "scheduler", edit(CS + "RumbleBridge.cs", "this._settings.MinGapMs - sinceLast", "this._settings.MinGapMs + sinceLast")),
]


# Text that must appear in a problem reported by the expected check. Without it a mutation could be "caught" by an
# unrelated message and the check that is supposed to notice it could be broken without anybody knowing.
NEEDLES = {
    "cs: call without semicolon": "missing ';'",
    "cs: assignment without semicolon": "missing ';'",
    "cs: unbalanced brace": "unbalanced",
    "cs: invalid escape sequence": "invalid escape",
    "cs: tab character": "tabs",
    "cs: P/Invoke parameter type changed": "differ from the documented",
    "cs: bool parameter not marshaled as one byte": "differ from the documented",
    "cs: calling convention dropped": "needs DllImport",
    "cs: required export forgotten": "RequiredExports",
    "cs: callback calls into libVIIPER": "calls into libVIIPER",
    "cs: native callback delegate not static": "static readonly",
    "cs: teardown no longer closes the server": "teardown is missing",
    "cs: rumble callback takes the lifecycle lock": "must not take _lifecycle",
    "cs: Plugin class loses an override": "plugin class lacks",
    "build: event constant renamed": "event names in RumbleBridge.cs",
    "build: csproj targets net8.0": "TargetFramework",
    "build: csproj undefined property": "undefined property",
    "build: PluginApi.dll would be copied": "Private",
    "build: integrity exit code no longer fails the build": "exit code 3",
    "build: manifest name differs": "manifest name",
    "build: manifest has an undocumented key": "outside the documented set",
    "build: manifest drops the haptics capability": "HasHapticMapping",
    "build: unknown waveform": "unknown waveform",
    "build: event without a mapping": "different events",
    "build: icon has the wrong size": "256x256",
    "build: LICENSE edited": "LICENSE differs",
    "build: pinned hash truncated": "64 lowercase hex",
    "build: pinned asset renamed": "unexpected asset name",
    "build: signature requirement switched off": "requireSignedFile",
    "build: script reads a field the pin lacks": "extractt",
    "build: .gitignore stops protecting the DLL": "src/native/*",
    "scripts: PowerShell 7 operator": "pipeline chain",
    "scripts: missing brace": "unbalanced",
    "scripts: Join-Path with three arguments": "Join-Path",
    "scripts: variable overwrites the -Build switch": "overwrites the parameter",
    "scripts: non-ASCII character": "non-ASCII",
    "scripts: Tls13 enum": "Tls13",
    "workflow: pull_request trigger": "listens to",
    "workflow: pull_request_target trigger": "listens to",
    "workflow: write permissions": "read-only",
    "workflow: no top-level permissions": "top-level permissions",
    "workflow: runs on a hosted runner": "runs-on",
    "workflow: dotnet clean added": "dotnet clean",
    "workflow: artifact upload added": "only actions/checkout",
    "workflow: credentials persisted": "persist-credentials",
    "workflow: exit code unchecked": "exit-code check",
    "workflow: secret used": "secrets",
    "workflow: dev link no longer skipped": "SkipPluginReload",
    "workflow: package file list drifts": "package file lists differ",
    "workflow: PowerShell 7 syntax in a step": "pipeline chain",
    "workflow: another self-hosted workflow listens to pull requests": "other.yml",
    "docs: undocumented setting": "SecretKnob",
    "docs: README default differs from the code": "default of StrongIntervalMs",
    "docs: broken anchor": "broken anchor",
    "docs: table row with a missing column": "column counts",
    "docs: stale instruction from an earlier design": "stale reference",
    "docs: link to a missing file": "does not exist",
    "docs: inline path that does not exist": "points to a path that does not exist",
    "docs: README forgets the pinned version": "pinned release",
    "docs: log message no longer documented": "log text",
    "docs: script switch that does not exist": "Nonsense",
    "build: issue form item without a label": "without a label",
    "build: issue form with an unknown item type": "unknown form item type",
    "build: blank issues enabled": "blank issues",
    "build: pull request template removed": "pull_request_template",
    "docs: handoff links to a missing document": "does not exist",
    "docs: handoff names a file that does not exist": "points to a path that does not exist",
    "docs: stale phrase in a document that is not exempt": "stale reference",
    "hygiene: binary committed": "binaries must never",
    "hygiene: CRLF line endings": "carriage returns",
    "hygiene: trailing whitespace": "trailing whitespace",
    "hygiene: non-ASCII in documentation": "non-ASCII",
    "hygiene: missing final newline": "no newline",
    "scheduler: escalation rule changed in C#": "no longer contains",
    "scheduler: minimum gap formula changed in C#": "no longer contains",
}
missing_needles = [m[0] for m in MUTATIONS if m[0] not in NEEDLES]
if missing_needles:
    raise SystemExit("mutations without a NEEDLES entry: %s" % missing_needles)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", help="repository root")
    parser.add_argument("--filter", help="only run mutations whose name contains this text")
    args = parser.parse_args(argv)
    root = common.repo_root(args.repo)

    baseline = verify.run_all(root)
    if any(baseline.values()):
        print("The repository itself fails the checks; fix that before mutation testing:")
        for name, problems in baseline.items():
            for problem in problems:
                print("  [%s] %s" % (name, problem))
        return 2

    chosen = [m for m in MUTATIONS if not args.filter or args.filter in m[0]]
    survived = 0
    for name, expected, mutate in chosen:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "repo"
            shutil.copytree(root, work, ignore=shutil.ignore_patterns(".git", "bin", "obj", "__pycache__"))
            mutate(work)
            results = verify.run_all(work)
        reported = results.get(expected) or []
        needle = NEEDLES[name].lower()
        relevant = [p for p in reported if needle in p.lower() and not p.startswith("check crashed")]
        if relevant:
            print("caught    %-62s [%s] %s" % (name, expected, relevant[0][:78]))
        else:
            survived += 1
            if any(p.startswith("check crashed") for p in reported):
                verdict = "the check crashed: %s" % reported[0][:70]
            elif reported:
                verdict = "reported, but not for the right reason (wanted %r): %s" % (NEEDLES[name], reported[0][:60])
            else:
                others = [k for k, v in results.items() if v]
                verdict = "only %s noticed it" % others if others else "nobody noticed"
            print("SURVIVED  %-62s [%s] %s" % (name, expected, verdict))
    print("\n%d/%d mutations caught" % (len(chosen) - survived, len(chosen)))
    return 0 if survived == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
