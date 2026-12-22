"""PowerShell and GitHub Actions checks.

There is no PowerShell in this tool chain, so the scripts are linted statically for the mistakes that matter here:
syntax that only exists in PowerShell 7 (these scripts must run on the Windows PowerShell 5.1 that ships with
Windows), a script parameter overwritten by a differently cased variable (PowerShell names are case-insensitive),
and non-ASCII characters (5.1 reads a BOM-less UTF-8 file as ANSI).
"""
from __future__ import annotations

import re

import yaml

from common import collapse_parens, read, strip_ps, tracked_files, unbalanced

SCRIPTS = ("scripts/Get-LibViiper.ps1", "scripts/Check-Environment.ps1", "scripts/Install.ps1")

# Events that outsiders can trigger. A workflow that runs on the self-hosted runner must never listen to them,
# because that would let a stranger's pull request execute code on the maintainer's machine.
OUTSIDER_EVENTS = {"pull_request", "pull_request_target", "workflow_run", "issue_comment", "issues", "fork", "watch",
                   "discussion", "discussion_comment", "pull_request_review", "pull_request_review_comment"}

PS7_ONLY = ((r"&&|\|\|", "pipeline chain operators (PowerShell 7 only)"),
            (r"\?\.", "null-conditional operator (PowerShell 7 only)"),
            (r"\?\?", "null-coalescing operator (PowerShell 7 only)"),
            (r"\s\?\s.*\s:\s", "ternary operator (PowerShell 7 only)"),
            (r"-AsHashtable", "ConvertFrom-Json -AsHashtable (PowerShell 6+)"),
            (r"\[Net\.SecurityProtocolType\]::Tls13", "Tls13 does not exist on .NET Framework"))


def lint_powershell(name, text, problems, declared_params=None):
    bad = problems.append
    code = strip_ps(text)
    for u in unbalanced(code):
        bad("%s: unbalanced %s" % (name, u))
    if "\t" in text:
        bad("%s: contains tabs" % name)
    if re.search(r"[^\x00-\x7f]", text):
        bad("%s: contains non-ASCII characters (Windows PowerShell 5.1 reads BOM-less UTF-8 as ANSI)" % name)
    for pattern, reason in PS7_ONLY:
        if re.search(pattern, code):
            bad("%s: %s" % (name, reason))
    if re.search(r"Join-Path[ \t]+[^\s|;-]\S*[ \t]+[^\s|;-]\S*[ \t]+[^\s|;-]", collapse_parens(code)):
        bad("%s: Join-Path with three or more positional arguments (PowerShell 7 only)" % name)
    if re.search(r"#requires", text, flags=re.I):
        bad("%s: must not require PowerShell 7" % name)

    # A differently cased assignment silently overwrites a parameter; assigning to a [switch] is never intended.
    declared = {}
    block = re.search(r"param\((.*?)\n\)", code, flags=re.S)
    body = code
    if block:
        for m in re.finditer(r"(\[\w+\])?\s*\$(\w+)", block.group(1)):
            declared[m.group(2).lower()] = (m.group(2), m.group(1) == "[switch]")
        body = code.replace(block.group(0), "")
    for m in re.finditer(r"\$(\w+)\s*\+?=(?!=)", body):
        exact = declared.get(m.group(1).lower())
        if exact and m.group(1) != exact[0]:
            bad("%s: $%s overwrites the parameter $%s (variable names are case-insensitive)" % (name, m.group(1), exact[0]))
        elif exact and exact[1]:
            bad("%s: assigns to the switch parameter $%s" % (name, exact[0]))


def _workflow_triggers(wf):
    triggers = wf.get(True, wf.get("on"))       # PyYAML reads the bare key `on` as the boolean True
    if isinstance(triggers, str):
        return {triggers: None}
    if isinstance(triggers, list):
        return {t: None for t in triggers}
    return triggers or {}


def _build_workflow(wf, text, root, problems):
    bad = problems.append
    triggers = _workflow_triggers(wf)
    if set(triggers) != {"push", "workflow_dispatch"}:
        bad("build.yml must trigger on exactly push and workflow_dispatch, got %s" % sorted(map(str, triggers)))
    if (triggers.get("push") or {}).get("branches") != ["**"]:
        bad("build.yml: push should cover all branches (and not tags)")
    if wf.get("permissions") != {"contents": "read"}:
        bad("build.yml: the workflow token must be read-only: %s" % wf.get("permissions"))
    if not (wf.get("concurrency") or {}).get("group"):
        bad("build.yml: concurrency group missing")
    if (wf.get("defaults") or {}).get("run", {}).get("shell") != "powershell":
        bad("build.yml: the default shell must be powershell (5.1 exists on every Windows machine)")
    if "secrets." in text:
        bad("build.yml must not use secrets on a self-hosted runner")
    job = wf["jobs"]["build"]
    if job["runs-on"] != ["self-hosted", "Windows", "X64"]:
        bad("build.yml: runs-on is %s" % job["runs-on"])
    if not 0 < job.get("timeout-minutes", 0) <= 30:
        bad("build.yml: timeout-minutes missing or too large")
    steps = job["steps"]
    uses = [step["uses"] for step in steps if "uses" in step]
    if uses != ["actions/checkout@v6"]:
        bad("build.yml: only actions/checkout@v6 is expected, got %s" % uses)
    checkout = next((s for s in steps if s.get("uses", "").startswith("actions/checkout")), {})
    if (checkout.get("with") or {}).get("persist-credentials") is not False:
        bad("build.yml: checkout must set persist-credentials: false")

    runs = {step.get("name", "?"): step["run"] for step in steps if "run" in step}
    everything = "\n".join(runs.values())
    for forbidden in ("dotnet clean", "-c Debug", "upload-artifact", "InstallDevelopmentLink=true", "Remove-Item", "git push",
                      "Invoke-WebRequest", "curl "):
        if forbidden in everything:
            bad("build.yml: run steps must not contain %r" % forbidden)
    build = runs.get("Build (Release)", "")
    for need in ("dotnet build src\\GameRumblePlugin.csproj", "-c Release", "-p:SkipPluginReload=true", "-nodeReuse:false"):
        if need not in build:
            bad("build.yml: the build step lacks %s" % need)
    for step_name, body in runs.items():
        lines = [l.strip() for l in body.splitlines() if l.strip()]
        for i, line in enumerate(lines):
            if re.match(r"(dotnet (build|--list-sdks)|\$sdks = @\(dotnet|logiplugintool (pack|verify))\b", line) \
                    and not line.startswith("dotnet build-server"):
                following = lines[i + 1] if i + 1 < len(lines) else ""
                if "$LASTEXITCODE" not in following:
                    bad("build.yml step %r: a native command is not followed by an exit-code check: %s" % (step_name, line[:60]))
    last = steps[-1]
    if last.get("if") != "always()" or "exit 0" not in last.get("run", "") or "build-server shutdown" not in last.get("run", ""):
        bad("build.yml: the last step must always stop the build servers and exit 0")
    pack = next((s for s in steps if s.get("name", "").startswith("Pack and verify")), {})
    if pack.get("continue-on-error") is not True:
        bad("build.yml: the pack step must not be able to fail the run")
    for step_name, body in runs.items():
        lint_powershell("build.yml step %r" % step_name, body, problems)
    for expression in re.findall(r"\$\{\{(.*?)\}\}", text):
        if expression.strip() not in ("github.ref", "vars.PLUGIN_API_DIR"):
            bad("build.yml: unexpected expression ${{ %s }}" % expression.strip())

    # The package it verifies must be what the pre-flight script verifies and what src/package provides.
    verify = runs.get("Verify the plugin package", "")
    in_workflow = re.findall(r"^\s+'([^']+)'[,]?\s*$", verify, flags=re.M)
    listing = re.search(r"foreach \(\$rel in @\((.*?)\)\)", read(root, "scripts/Check-Environment.ps1"), flags=re.S)
    in_preflight = re.findall(r"'((?:metadata|events|bin)\\[^']+)'", listing.group(1)) if listing else []
    if sorted(in_workflow) != sorted(in_preflight):
        bad("package file lists differ: workflow %s vs Check-Environment.ps1 %s" % (in_workflow, in_preflight))
    for rel in in_workflow:
        if rel.startswith(("metadata", "events")) and rel.replace("\\", "/") not in [
                f[len("src/package/"):] for f in tracked_files(root) if f.startswith("src/package/")]:
            bad("build.yml expects %s, which src/package does not contain" % rel)
    if "bin\\win\\GameRumblePlugin.dll" not in in_workflow:
        bad("build.yml no longer verifies the plugin DLL")
    csproj = read(root, "src/GameRumblePlugin.csproj")
    if (wf.get("env") or {}).get("PluginApiDir") != "${{ vars.PLUGIN_API_DIR }}" or "'$(PluginApiDir)' == ''" not in csproj:
        bad("PluginApiDir is not wired consistently between build.yml and the csproj")


def run(root):
    problems = []
    for name in SCRIPTS:
        lint_powershell(name, read(root, name), problems)

    workflows = [f for f in tracked_files(root) if f.startswith(".github/workflows/") and f.endswith((".yml", ".yaml"))]
    if ".github/workflows/build.yml" not in workflows:
        problems.append("the CI workflow .github/workflows/build.yml is missing")
    for path in workflows:
        text = read(root, path)
        try:
            wf = yaml.safe_load(text)
        except yaml.YAMLError as error:
            problems.append("%s is not valid YAML: %s" % (path, error))
            continue
        runs_on = []
        for job in (wf.get("jobs") or {}).values():
            target = job.get("runs-on", [])
            runs_on.extend(target if isinstance(target, list) else [target])
        if "self-hosted" in runs_on:
            risky = OUTSIDER_EVENTS & set(_workflow_triggers(wf))
            if risky:
                problems.append("%s runs on the self-hosted runner but listens to %s, which outsiders can trigger" % (path, sorted(risky)))
        if "permissions" not in wf:
            problems.append("%s: set top-level permissions (least privilege)" % path)
        if path == ".github/workflows/build.yml":
            _build_workflow(wf, text, root, problems)
    return problems
