"""Build and packaging checks: project file, plugin manifest, event files, assets and the pinned dependency."""
from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET

import yaml
from PIL import Image

from common import read, tracked_files

# SHA-256 of the GPL-3.0 text shipped as LICENSE (the standard FSF text, 674 lines). It is a tripwire against an
# accidental edit of the license text; update it only if you deliberately replace the file.
GPL3_SHA256 = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"

# The 15 waveform names of the MX Master 4 haptic motor, from the Logi Actions SDK haptics documentation.
WAVEFORMS = set("sharp_state_change damp_state_change sharp_collision damp_collision subtle_collision happy_alert "
                "angry_alert completed square wave firework mad knock jingle ringing".split())

# Keys that appear in the SDK's documented LoupedeckPackage.yaml examples. Anything else is a risk: a strict
# manifest validator could reject the whole plugin.
MANIFEST_KEYS = {"type", "name", "displayName", "version", "author", "copyright", "license", "licenseUrl",
                 "minimumLoupedeckVersion", "supportedDevices", "pluginFileName", "pluginFolderWin", "pluginFolderMac",
                 "pluginCapabilities", "homePageUrl", "supportPageUrl", "icon256x256"}

# MSBuild properties that come from the environment, the command line or another target rather than the project file.
EXTERNAL_PROPERTIES = {"MSBuildProjectDirectory", "Configuration", "LocalAppData", "OS", "SkipPluginReload",
                       "InstallDevelopmentLink", "FetchDependencies", "FetchExitCode"}


def _csproj(root, problems):
    bad = problems.append
    text = read(root, "src/GameRumblePlugin.csproj")
    try:
        project = ET.fromstring(text)
    except ET.ParseError as error:
        bad("src/GameRumblePlugin.csproj is not well-formed XML: %s" % error)
        return None
    props = {}
    for group in project.findall("PropertyGroup"):
        for element in group:
            props.setdefault(element.tag, []).append(element.text or "")

    expected = {"TargetFramework": ["net10.0"], "AssemblyName": ["GameRumblePlugin"],
                "RootNamespace": ["Loupedeck.GameRumblePlugin"], "PluginName": ["GameRumble"]}
    for key, value in expected.items():
        if props.get(key) != value:
            bad("csproj %s is %s, expected %s (the manifest, the namespace and the pre-flight rely on it)" % (key, props.get(key), value))

    targets = {t.get("Name"): t for t in project.findall("Target")}
    for name in ("CheckPluginApi", "FetchDependencies", "AssemblePluginPackage", "LinkPluginIntoService", "UnlinkPlugin"):
        if name not in targets:
            bad("csproj target %s is missing" % name)
    for name, target in targets.items():
        for attribute in ("AfterTargets", "BeforeTargets"):
            for ref in (target.get(attribute) or "").split(";"):
                if ref and ref not in targets and ref not in ("Build", "Clean", "ResolveAssemblyReferences"):
                    bad("csproj target %s: %s references unknown target %s" % (name, attribute, ref))

    without_comments = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    for used in sorted(set(re.findall(r"\$\((\w+)\)", without_comments))):
        if used not in props and used not in EXTERNAL_PROPERTIES:
            bad("csproj uses the undefined property $(%s)" % used)

    reference = [r for r in project.iter("Reference") if r.get("Include") == "PluginApi"]
    if not reference or reference[0].findtext("Private") != "false":
        bad("the PluginApi reference must have <Private>false</Private> (the proprietary DLL is never copied)")
    if 'Condition="!HasTrailingSlash(' not in text:
        bad("PluginApiDir no longer gets a trailing slash")
    if "bin\\win\\" not in text:
        bad("OutputPath must put the plugin DLL in bin\\win\\ (the manifest says pluginFolderWin: bin/win/)")
    if "loupedeck:plugin/$(PluginName)/reload" not in text:
        bad("the reload request URL changed")
    for code in ("GRM001", "GRM002"):
        if code not in text:
            bad("csproj lacks error %s" % code)

    fetch = targets.get("FetchDependencies")
    if fetch is not None:
        condition = fetch.get("Condition", "")
        if "!Exists('$(LibViiperPath)')" not in condition or fetch.get("BeforeTargets") != "AssemblePluginPackage":
            bad("FetchDependencies must run only when the DLL is missing, before AssemblePluginPackage")
        if "'$(FetchExitCode)' == '3'" not in text or 'IgnoreExitCode="true"' not in text or 'PropertyName="FetchExitCode"' not in text:
            bad("FetchDependencies must turn exit code 3 (integrity failure) into build error GRM002")
    return props


def _manifest(root, problems, props):
    bad = problems.append
    manifest = yaml.safe_load(read(root, "src/package/metadata/LoupedeckPackage.yaml"))
    for key in ("type", "name", "displayName", "version", "author", "copyright", "pluginFileName", "pluginFolderWin",
                "supportedDevices", "pluginCapabilities"):
        if key not in manifest:
            bad("manifest lacks %s" % key)
    if manifest.get("type") != "plugin4":
        bad("manifest type must be plugin4")
    unknown = set(manifest) - MANIFEST_KEYS
    if unknown:
        bad("manifest keys outside the documented set: %s" % sorted(unknown))
    if "HasHapticMapping" not in manifest.get("pluginCapabilities", []):
        bad("manifest must declare the HasHapticMapping capability")
    if str(manifest.get("minimumLoupedeckVersion")) != "6.4":
        bad("minimumLoupedeckVersion must be 6.4 (Plugin Service 6.4 ships the .NET 10 PluginApi.dll)")
    if not str(manifest.get("pluginFolderWin", "")).startswith("bin/win"):
        bad("pluginFolderWin must match the csproj output folder bin\\win")
    if props:
        if manifest.get("name") != (props.get("PluginName") or [""])[0]:
            bad("manifest name differs from the csproj PluginName (the reload URL and the link file use it)")
        if manifest.get("pluginFileName") != (props.get("AssemblyName") or [""])[0] + ".dll":
            bad("manifest pluginFileName differs from AssemblyName.dll")


def _events(root, problems):
    bad = problems.append
    source = yaml.safe_load(read(root, "src/package/events/DefaultEventSource.yaml"))
    mapping = yaml.safe_load(read(root, "src/package/events/extra/eventMapping.yaml"))
    names = [event["name"] for event in source["events"]]
    for event in source["events"]:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", event["name"]):
            bad("event name %r violates the SDK naming rule" % event["name"])
        if "displayName" not in event:
            bad("event %s lacks a displayName" % event["name"])
    if sorted(mapping["haptics"]) != sorted(names):
        bad("eventMapping.yaml and DefaultEventSource.yaml declare different events")
    for event, per_device in mapping["haptics"].items():
        if "DEFAULT" not in per_device:
            bad("event %s has no DEFAULT waveform" % event)
        for device, waveform in per_device.items():
            if waveform not in WAVEFORMS:
                bad("event %s (%s): unknown waveform %s" % (event, device, waveform))
    constants = dict(re.findall(r'public const String (\w+) = "(\w+)";', read(root, "src/RumbleBridge.cs")))
    in_code = sorted(constants[k] for k in ("Weak", "Medium", "Strong", "PadOn", "PadOff") if k in constants)
    if in_code != sorted(names):
        bad("event names in RumbleBridge.cs %s differ from the YAML %s" % (in_code, sorted(names)))
    return names


def _assets(root, problems):
    bad = problems.append
    icon = root / "src/package/metadata/Icon256x256.png"
    try:
        with Image.open(icon) as image:
            if image.format != "PNG" or image.size != (256, 256):
                bad("Icon256x256.png must be a 256x256 PNG, got %s %s" % (image.format, image.size))
    except OSError as error:
        bad("Icon256x256.png cannot be read: %s" % error)
    digest = hashlib.sha256((root / "LICENSE").read_bytes()).hexdigest()
    if digest != GPL3_SHA256:
        bad("LICENSE differs from the shipped GPL-3.0 text (sha256 %s). If that is deliberate, update GPL3_SHA256." % digest)
    try:
        sdk = json.loads(read(root, "global.json")).get("sdk", {})
        if not str(sdk.get("version", "")).startswith("10."):
            bad("global.json must ask for a .NET 10 SDK")
    except ValueError as error:
        bad("global.json is not valid JSON: %s" % error)
    ignore = read(root, ".gitignore")
    for rule in ("bin/", "obj/", "*.lplug4", "src/native/*", "!src/native/README.txt"):
        if rule not in ignore:
            bad(".gitignore lacks the rule %s" % rule)
    for required in (".gitattributes", "src/native/README.txt", "THIRD-PARTY-NOTICES.md"):
        if required not in tracked_files(root):
            bad("%s is missing" % required)


def _dependencies(root, problems):
    bad = problems.append
    data = json.loads(read(root, "dependencies.json"))
    dep = data["downloads"]["libVIIPER"]
    if not re.fullmatch(r"[0-9a-f]{64}", dep["sha256"]):
        bad("dependencies.json: sha256 must be 64 lowercase hex characters")
    if not re.fullmatch(r"viiper-libVIIPER-windows-amd64\.zip", dep["asset"]):
        bad("dependencies.json: unexpected asset name %s (VIIPER ships viiper-libVIIPER-<os>-<arch>.zip)" % dep["asset"])
    if dep["url"] != "https://github.com/Alia5/VIIPER/releases/download/%s/%s" % (dep["version"], dep["asset"]):
        bad("dependencies.json: url must be .../releases/download/<version>/<asset>")
    if dep["releasePage"] != "https://github.com/Alia5/VIIPER/releases/tag/%s" % dep["version"]:
        bad("dependencies.json: releasePage does not match version")
    if dep["extract"] != "libVIIPER.dll":
        bad("dependencies.json: extract must be libVIIPER.dll (the plugin looks for that file name)")
    if dep.get("requireSignedFile") is not True:
        bad("dependencies.json: requireSignedFile must stay true")

    getter = read(root, "scripts/Get-LibViiper.ps1")
    checker = read(root, "scripts/Check-Environment.ps1")
    for field in sorted(set(re.findall(r"\$dep\.(\w+)", getter))):
        if field not in dep:
            bad("Get-LibViiper.ps1 reads $dep.%s, which dependencies.json does not have" % field)
    for field in sorted(set(re.findall(r"\$pin\.(\w+)", checker))):
        if field not in dep:
            bad("Check-Environment.ps1 reads $pin.%s, which dependencies.json does not have" % field)
    record = re.search(r"\$record = \[ordered\]@\{(.*?)\n        \}", getter, flags=re.S)
    written = set(re.findall(r"^\s+(\w+)\s+= ", record.group(1), flags=re.M)) if record else set()
    read_back = set(re.findall(r"\$stamp\.(\w+)", checker)) | set(re.findall(r"\$stamp\.(\w+)", getter))
    if not read_back <= written:
        bad("the stamp file is read with fields %s but written with %s" % (sorted(read_back), sorted(written)))
    if "$exitCode = 3" not in getter:
        bad("Get-LibViiper.ps1 must exit with code 3 on an integrity failure (the build maps that to GRM002)")


ISSUE_FORM_TYPES = {"markdown", "textarea", "input", "dropdown", "checkboxes"}


def _github_templates(root, problems):
    """The issue form and the pull request template must be valid for GitHub to show them."""
    bad = problems.append
    files = tracked_files(root)
    if ".github/pull_request_template.md" not in files:
        bad(".github/pull_request_template.md is missing")
    for path in files:
        if not path.startswith(".github/ISSUE_TEMPLATE/") or not path.endswith((".yml", ".yaml")):
            continue
        try:
            data = yaml.safe_load(read(root, path))
        except yaml.YAMLError as error:
            bad("%s is not valid YAML: %s" % (path, error))
            continue
        if path.endswith("config.yml"):
            if data.get("blank_issues_enabled") is not False:
                bad("%s should disable blank issues so that reports use the form" % path)
            continue
        for key in ("name", "description", "body"):
            if key not in data:
                bad("%s lacks %s" % (path, key))
        seen = set()
        for item in data.get("body", []):
            kind = item.get("type")
            attributes = item.get("attributes") or {}
            if kind not in ISSUE_FORM_TYPES:
                bad("%s: unknown form item type %r" % (path, kind))
            elif kind == "markdown":
                if "value" not in attributes:
                    bad("%s: a markdown item needs attributes.value" % path)
            else:
                if "label" not in attributes:
                    bad("%s: a %s item without a label" % (path, kind))
                if kind in ("dropdown", "checkboxes") and not attributes.get("options"):
                    bad("%s: a %s item needs options" % (path, kind))
                if item.get("id") in seen:
                    bad("%s: duplicate id %r" % (path, item.get("id")))
                seen.add(item.get("id"))


def run(root):
    problems = []
    props = _csproj(root, problems)
    _manifest(root, problems, props)
    _events(root, problems)
    _assets(root, problems)
    _dependencies(root, problems)
    _github_templates(root, problems)
    return problems
