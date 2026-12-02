"""Documentation checks: the Markdown files must agree with the code, with the configuration and with each other."""
from __future__ import annotations

import json
import re
from pathlib import PurePosixPath

from common import read, read_text_or_none, settings_defaults, tracked_files

# Text that belonged to earlier designs (an overlay on a generated project, the ViGEm backend). The history lives in
# docs/ and tools/, which are exempt; everywhere else such a phrase means a stale instruction.
STALE = ("Directory.Build.targets", "overlay", "logiplugintool generate", "dotnet add package", "NativeLoader",
         "GameRumble-overlay", "ViGEmRumble", "copy this package")
STALE_EXEMPT = ("docs/", "tools/")

# Log lines the README tells the user to look for. Each must exist in the code.
LOG_MESSAGES = ("Using libVIIPER at", "Virtual Xbox 360 controller ready", "First rumble received from a game", "does not export",
                "NewUSBServer failed", "CreateXbox360Device failed", "VIIPER server not reachable", "VIIPER answered with an error")
# Files that the build or a script generates; documentation may mention them although they are not tracked.
GENERATED = {"src/native/libVIIPER.dll", "src/native/libVIIPER.h", "src/native/libVIIPER.stamp.json"}

REQUIRED_README = ("Which .NET version?", "Dependencies and integrity", "Continuous integration (self-hosted runner)",
                   "Security: read this before making the repository public", "Set up the runner", "Check-Environment.ps1",
                   "dotnet build src\\GameRumblePlugin.csproj", "logiplugintool pack .\\bin\\Release", "Microsoft.DotNet.SDK.10",
                   "CS1705", "GRM001", "GRM002", "-ComputeOnly", "Get-FileHash", "actions/checkout@v6", "PLUGIN_API_DIR",
                   "private repositories", "`workflow` scope", "pull_request")
BUILD_OPTIONS = ("-p:PluginApiDir", "-p:SkipPluginReload=true", "-p:InstallDevelopmentLink=true", "-p:FetchDependencies=false")


def _slug(heading):
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def _strip_fences(text):
    return re.sub(r"```.*?```", "", text, flags=re.S)


def _normalise_code_default(expression):
    expression = expression.strip()
    if expression == "BackendLibViiper":
        return "libviiper"
    quoted = re.fullmatch(r'"(.*)"', expression)
    return quoted.group(1) if quoted else expression


def _settings(readme, problems):
    bad = problems.append
    defaults = {k: _normalise_code_default(v) for k, v in settings_defaults_cache.items()}
    section = readme[readme.index("## Settings"):readme.index("## Troubleshooting")]
    documented = {}
    for row in re.findall(r"^\|(.+)\|\s*$", section, flags=re.M):
        cells = [c.strip() for c in row.split("|")]
        if len(cells) < 3 or cells[0] in ("Key",) or set(cells[0]) <= set("-"):
            continue
        keys = [k.strip() for k in cells[0].split("/")]
        values = [v.strip().strip("`") for v in cells[1].split(" / ")]
        values = ["" if v == "(empty)" else v for v in values]
        if len(keys) != len(values):
            bad("README settings row %r: %d keys but %d defaults" % (cells[0], len(keys), len(values)))
            continue
        documented.update(zip(keys, values))
    for key in sorted(set(defaults) - set(documented)):
        bad("setting %s is not documented in the README settings table" % key)
    for key in sorted(set(documented) - set(defaults)):
        bad("the README documents the setting %s, which does not exist" % key)
    for key, value in documented.items():
        if key in defaults and defaults[key] != value:
            bad("README says the default of %s is %r, the code says %r" % (key, value, defaults[key]))


def _layout(readme, files, problems):
    bad = problems.append
    match = re.search(r"## Project layout\n\n```\n(.*?)\n```", readme, flags=re.S)
    if not match:
        bad("README has no Project layout block")
        return
    listed = set()
    for line in match.group(1).splitlines():
        for token in re.findall(r"^([\w\\.]+(?:, [\w.]+)*)", line):
            listed.update(part.strip() for part in token.split(", "))
    for path in (f for f in files if f.endswith((".cs", ".ps1", ".yml", ".py")) or f == "dependencies.json"):
        windows, base = path.replace("/", "\\"), PurePosixPath(path).name
        if path.startswith("tools/verify/") and not path.endswith("verify.py"):
            continue                                   # the layout block names tools\verify as a folder
        if not any(windows == l or base == l or windows.startswith(l) for l in listed):
            bad("the README Project layout block does not mention %s" % path)
    for item in listed:
        posix = item.replace("\\", "/")
        if "." in PurePosixPath(posix).name and not any(f == posix or f.endswith("/" + posix) for f in files):
            bad("the README Project layout block lists %s, which does not exist" % item)


def _markdown_structure(md_files, files, root, problems):
    bad = problems.append
    file_set = set(files)
    for path in md_files:
        text = read(root, path)
        lines = text.splitlines()
        i = 0
        while i < len(lines):
            if lines[i].startswith("|"):
                j = i
                while j < len(lines) and lines[j].startswith("|"):
                    j += 1
                if len({len(re.findall(r"(?<!\\)\|", l)) for l in lines[i:j]}) != 1:
                    bad("%s: the table at line %d has rows with different column counts" % (path, i + 1))
                i = j
            else:
                i += 1
        if text.count("```") % 2:
            bad("%s: unbalanced code fences" % path)
        anchors = {_slug(h) for h in re.findall(r"^#{1,6} (.+)$", _strip_fences(text), flags=re.M)}
        for target in re.findall(r"\]\(([^)\s]+)\)", _strip_fences(text)):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            file_part, _, anchor = target.partition("#")
            if not file_part:
                if anchor not in anchors:
                    bad("%s: broken anchor link #%s" % (path, anchor))
                continue
            resolved = (PurePosixPath(path).parent / file_part).as_posix()
            resolved = str(PurePosixPath(*[p for p in PurePosixPath(resolved).parts if p != "."]))
            while "/../" in "/" + resolved:
                resolved = re.sub(r"[^/]+/\.\./", "", resolved, count=1)
            if resolved not in file_set and not any(f.startswith(resolved.rstrip("/") + "/") for f in file_set):
                bad("%s: link to %s, which does not exist" % (path, target))


def _inline_paths(md_files, files, root, problems):
    """Paths written in `backticks` that point into this repository must exist."""
    bad = problems.append
    file_set = set(files)
    for path in md_files:
        text = _strip_fences(read(root, path))
        for token in re.findall(r"`([^`\n]+)`", text):
            normalised = token.replace("\\", "/").lstrip("./") if token.startswith((".\\", "./")) else token.replace("\\", "/")
            if not re.match(r"^(src|scripts|tools|docs|\.github)/[^\s<>*]*$", normalised):
                continue
            if normalised in GENERATED:
                continue
            target = normalised.rstrip("/")
            if target not in file_set and not any(f.startswith(target + "/") for f in file_set):
                bad("%s: `%s` points to a path that does not exist" % (path, token))


def run(root):
    global settings_defaults_cache
    problems = []
    bad = problems.append
    files = tracked_files(root)
    md_files = [f for f in files if f.endswith(".md")]
    readme = read(root, "README.md")
    settings_defaults_cache = settings_defaults(root)
    all_code = "\n".join(read(root, f) for f in files if f.endswith(".cs"))

    _settings(readme, problems)
    for message in LOG_MESSAGES:
        if message not in all_code:
            bad("log text %r is missing from the code" % message)
        if message not in readme and message not in ("Using libVIIPER at", "Virtual Xbox 360 controller ready"):
            bad("log text %r exists in the code but the README does not mention it" % message)
    if 'DllName = "libVIIPER.dll"' not in all_code or '" not found. ' not in all_code:
        bad("the DLL-missing message is no longer built from DllName + \" not found. \"")
    _layout(readme, files, problems)
    _markdown_structure(md_files, files, root, problems)
    _inline_paths(md_files, files, root, problems)

    scripts = {n: read(root, "scripts/" + n) for n in ("Get-LibViiper.ps1", "Check-Environment.ps1")}
    for path in md_files:
        for script, switch in re.findall(r"scripts\\(Get-LibViiper\.ps1|Check-Environment\.ps1)\s+-(\w+)", read(root, path)):
            if not re.search(r"\$" + switch + r"\b", scripts[script], flags=re.I):
                bad("%s uses %s -%s, which the script does not define" % (path, script, switch))

    csproj = read(root, "src/GameRumblePlugin.csproj")
    for option in BUILD_OPTIONS:
        if option not in readme:
            bad("the README does not document %s" % option)
        if option.split(":")[1].split("=")[0] not in csproj:
            bad("the README documents %s but the project file does not use that property" % option)
    for phrase in REQUIRED_README:
        if phrase not in readme:
            bad("the README lacks %r" % phrase)

    deps = json.loads(read(root, "dependencies.json"))
    pin = deps["downloads"]["libVIIPER"]
    if pin["version"] not in readme or pin["asset"] not in readme:
        bad("the README does not mention the pinned release %s / %s" % (pin["version"], pin["asset"]))
    usbip = deps["installedSeparately"]["usbip-win2"]["version"]
    if usbip not in readme:
        bad("the README does not mention the required usbip-win2 version %s" % usbip)

    for path in files:
        if path.endswith(".png") or path == "LICENSE" or path.startswith(STALE_EXEMPT):
            continue
        original = read_text_or_none(root, path)
        if original is None:
            continue                                   # a binary file; check_hygiene reports it
        text = original.lower()
        for phrase in STALE:
            if phrase.lower() in text:
                bad("%s: stale reference to %r (belongs to an earlier design; history lives in docs/)" % (path, phrase))
        if path.endswith((".cs", ".ps1")) and re.search(r"Nefarius|ViGEmClient", original):
            bad("%s: still references the old ViGEm client" % path)

    spellings = set()
    for path in files:
        if path.endswith((".cs", ".ps1", ".md")):
            spellings |= set(re.findall(r"(?i)GameRumble[A-Za-z]*Haptic[A-Za-z]*", read(root, path)))
    if spellings != {"GameRumbleHaptics"}:
        bad("the settings folder is spelled differently in places: %s" % sorted(spellings))
    return problems
