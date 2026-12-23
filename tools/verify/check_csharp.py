"""C# source checks: syntax heuristics, P/Invoke declarations, libVIIPER usage rules, lock discipline.

There is no C# compiler in this tool chain. These checks catch the mistakes that are easy to make and that a
compiler would reject (unbalanced braces, a missing semicolon, an invalid escape sequence, a P/Invoke signature that
drifted from the documented one) plus rules of this code base that no compiler enforces (never call libVIIPER from
inside one of its callbacks, never hold a lock while waiting for a worker thread).
"""
from __future__ import annotations

import re

from pygments.lexers import CSharpLexer
from pygments.token import Token

from common import block_after, cs_literals, read, strip_cs, tracked_files, unbalanced

NAMESPACE = "Loupedeck.GameRumblePlugin"
SPDX = "// SPDX-License-Identifier: GPL-3.0-or-later"

# The signatures documented on the "C# Bindings" page of the VIIPER docs (libVIIPER). If libVIIPER changes,
# update this table together with src/LibViiperNative.cs.
EXPECTED_SIGNATURES = {
    "NewUSBServer": ["[In] ref USBServerConfig config", "out UIntPtr outHandle", "VIIPERLogCallbackDelegate logCallback"],
    "CloseUSBServer": ["UIntPtr handle"],
    "CreateUSBBus": ["UIntPtr serverHandle", "ref UInt32 busID"],
    "RemoveUSBBus": ["UIntPtr serverHandle", "UInt32 busID"],
    "CreateXbox360Device": [
        "UIntPtr serverHandle", "out UIntPtr outDeviceHandle", "UInt32 busID",
        "[MarshalAs(UnmanagedType.I1)] Boolean autoAttachLocalhost", "UInt16 idVendor", "UInt16 idProduct", "Byte xinputSubType",
    ],
    "SetXbox360RumbleCallback": ["UIntPtr deviceHandle", "Xbox360RumbleCallbackDelegate callback"],
    "RemoveXbox360Device": ["UIntPtr deviceHandle"],
}
EXPECTED_STRUCT = [("String", "addr"), ("UInt64", "connection_timeout_ms"),
                   ("UInt64", "device_handler_connect_timeout_ms"), ("UInt32", "write_batch_flush_interval_ms")]
EXPECTED_DELEGATES = [
    "delegate void Xbox360RumbleCallbackDelegate(UIntPtr handle, Byte leftMotor, Byte rightMotor)",
    "delegate void VIIPERLogCallbackDelegate(Int32 level, [MarshalAs(UnmanagedType.LPStr)] String message)",
]
EXPECTED_TYPES = ["RumbleBridge", "RumbleEvents", "RumbleSettings", "RumbleLog", "LibViiperNative", "LibViiperPad", "ViiperPad",
                  "IPadBackend", "GameRumblePlugin", "GameRumbleApplication", "RumbleTestCommand", "RumblePadToggleCommand", "StopRumbleCommand"]
VALID_ESCAPES = set("\\'\"0abfnrtvuUx")

_STATEMENT = re.compile(r"(var |this\.|return\b|throw\b|lock \(|[A-Za-z_][\w.]*\(.*\)$)")
_ENDS_OK = re.compile(r"[;{},:(+&|?]$|=>$")


def _missing_semicolons(code: str, name: str) -> list:
    out = []
    lines = code.splitlines()
    for i, line in enumerate(lines):
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("["):
            continue
        nxt = next((l.strip() for l in lines[i + 1:] if l.strip()), "")
        continued = nxt[:1] in ("{", "?", ":", "+", ".") or nxt.startswith(("&&", "||"))
        if _STATEMENT.match(s) and not _ENDS_OK.search(s) and not continued:
            out.append("%s:%d: possible missing ';' -> %s" % (name, i + 1, s))
    return out


def run(root):
    problems = []
    bad = problems.append
    # Skips tests/stub: it stands in for Logitech's SDK, so it lives in their namespace and follows none of the plugin's
    # rules. Why: checking it would fail on the namespace and add the SDK's types to the plugin's. [Claude Opus 5.5, 2026-12-09]
    files = [f for f in tracked_files(root) if f.endswith(".cs") and not f.startswith("tests/stub/")]
    raw = {f: read(root, f) for f in files}
    code = {f: strip_cs(t) for f, t in raw.items()}
    joined_raw = "\n".join(raw.values())
    joined_code = "\n".join(code.values())
    lexer = CSharpLexer()

    for f in files:
        c = code[f]
        for u in unbalanced(c):
            bad("%s: unbalanced %s" % (f, u))
        if c.find("using ") < c.find("namespace "):
            bad("%s: 'using' directives must be inside the namespace (so Loupedeck.* names cannot shadow them)" % f)
        if "namespace " + NAMESPACE not in c:
            bad("%s: wrong or missing namespace" % f)
        if not raw[f].startswith(SPDX):
            bad("%s: missing SPDX header" % f)
        if "\t" in raw[f]:
            bad("%s: contains tabs" % f)
        for token, value in lexer.get_tokens(raw[f]):
            if token is Token.Error:
                bad("%s: lexer error token %r" % (f, value))
        problems.extend(_missing_semicolons(c, f))
        for literal in cs_literals(raw[f]):
            for m in re.finditer(r"\\(.?)", literal):
                if m.group(1) not in VALID_ESCAPES:
                    bad("%s: invalid escape sequence \\%s in %r (compile error CS1009)" % (f, m.group(1), literal[:50]))
        if re.search(r'(?<![\w])(@"|\$@")|"""', raw[f]):
            bad("%s: verbatim/raw strings are not expected; the escape lint does not cover them" % f)

    for name in EXPECTED_TYPES:
        if not re.search(r"\b(class|interface)\s+" + name + r"\b", joined_code):
            bad("type %s is not declared" % name)

    # ---- classes the Logi SDK requires -------------------------------------------------------------------------
    plugin = code.get("src/GameRumblePlugin.cs", "")
    for need in ("class GameRumblePlugin : Plugin", "override Boolean UsesApplicationApiOnly => true",
                 "override Boolean HasNoApplication => true", "override void Load()", "override void Unload()"):
        if need not in plugin:
            bad("plugin class lacks: %s" % need)
    app = code.get("src/GameRumbleApplication.cs", "")
    for need in ("class GameRumbleApplication : ClientApplication", "override String GetProcessName()",
                 "override String GetBundleName()", "override ClientApplicationStatus GetApplicationStatus()"):
        if need not in app:
            bad("Application stub lacks: %s" % need)

    # ---- P/Invoke declarations vs the documented bindings --------------------------------------------------------
    native = raw.get("src/LibViiperNative.cs", "")
    decls = [m.groups() for m in re.finditer(
        r"((?:[ \t]*\[[^\n]*\]\n)+)[ \t]*internal static extern (\w+) (\w+)\((.*?)\);", native, flags=re.S)]
    for attrs, ret, name, params in decls:
        if "DllImport(Lib, CallingConvention = CallingConvention.Cdecl)" not in attrs:
            bad("%s: needs DllImport(Lib, CallingConvention = CallingConvention.Cdecl)" % name)
        if ret == "Boolean" and "return: MarshalAs(UnmanagedType.I1)" not in attrs:
            bad("%s: a Boolean return value must be marshaled as I1 (one byte)" % name)
        parts = [re.sub(r"\s+", " ", p.strip()) for p in re.split(r",\s*(?![^\[]*\])", params.strip())]
        if name not in EXPECTED_SIGNATURES:
            bad("%s: declared but not in the documented bindings" % name)
        elif parts != EXPECTED_SIGNATURES[name]:
            bad("%s: parameters %s differ from the documented %s" % (name, parts, EXPECTED_SIGNATURES[name]))
    declared = {d[2] for d in decls}
    if declared != set(EXPECTED_SIGNATURES):
        bad("declared externs %s differ from the documented set %s" % (sorted(declared), sorted(EXPECTED_SIGNATURES)))
    match = re.search(r"RequiredExports =\s*\{(.*?)\};", native, flags=re.S)
    exports = set(re.findall(r'"(\w+)"', match.group(1))) if match else set()
    if exports != set(EXPECTED_SIGNATURES):
        bad("RequiredExports %s must list every declared extern" % sorted(exports))
    for d in re.finditer(r"((?:\[[^\]]*\]\s*)*)internal delegate void (\w+)", native):
        if "UnmanagedFunctionPointer(CallingConvention.Cdecl)" not in d.group(1):
            bad("delegate %s lacks [UnmanagedFunctionPointer(CallingConvention.Cdecl)]" % d.group(2))
    for signature in EXPECTED_DELEGATES:
        if signature not in native:
            bad("delegate differs from the docs: %s" % signature)
    struct = re.search(r"struct USBServerConfig\s*\{(.*?)\}", native, flags=re.S)
    if not struct or re.findall(r"public (\w+) (\w+);", struct.group(1)) != EXPECTED_STRUCT:
        bad("USBServerConfig must mirror the C struct: char*, u64, u64, u32")
    if 'DllName = "libVIIPER.dll"' not in native:
        bad("DllName constant changed (dependencies.json and the build copy rely on it)")

    # ---- rules of this code base ---------------------------------------------------------------------------------
    pad = code.get("src/LibViiperPad.cs", "")
    for callback in ("OnNativeLog", "OnNativeRumble", "RaiseRumble"):
        try:
            if "LibViiperNative." in block_after(pad, r"void " + callback + r"\([^)]*\)\s*\{"):
                bad("%s calls into libVIIPER (the docs forbid that inside callbacks)" % callback)
        except KeyError:
            bad("LibViiperPad.%s not found" % callback)
    for source_name in ("src/LibViiperPad.cs", "src/ViiperPad.cs"):
        source = code.get(source_name, "")
        for m in re.finditer(r"lock \(this\._gate\)\s*\{", source):
            body = block_after(source[m.start():], r"lock \(this\._gate\)\s*\{")
            if "LibViiperNative." in body or ".Join(" in body:
                bad("%s: a native call or Join() inside a lock risks a deadlock" % source_name)
    for name in ("LogCallback", "RumbleCallback"):
        if not re.search(r"private static readonly \w+ " + name + " =", pad):
            bad("LibViiperPad.%s must be a static readonly field (native code keeps the pointer)" % name)
    teardown = pad[pad.index("finally"):] if "finally" in pad else ""
    for needle in ("SetXbox360RumbleCallback(device, null)", "RemoveXbox360Device(device)",
                   "RemoveUSBBus(server, bus)", "CloseUSBServer(server)"):
        if needle not in teardown:
            bad("LibViiperPad teardown is missing %s" % needle)
    for need in ("s_active = session;", "s_active == session", "addr = address"):
        if need not in pad:
            bad("LibViiperPad lacks %s" % need)

    bridge = code.get("src/RumbleBridge.cs", "")
    for name in ("OnFeedback", "OnTick"):
        try:
            body = block_after(bridge, r"void " + name + r"\([^)]*\)\s*\{")
        except KeyError:
            bad("RumbleBridge.%s not found" % name)
            continue
        if "_lifecycle" in body or "_pad." in body:
            bad("RumbleBridge.%s runs on a worker thread and must not take _lifecycle or touch the pad" % name)
    if "_lifecycle" not in bridge or "_gate" not in bridge:
        bad("RumbleBridge lost its two-lock structure")

    # ---- events: constants vs registration ------------------------------------------------------------------------
    consts = dict(re.findall(r'public const String (\w+) = "(\w+)";', joined_raw))
    registered = set(re.findall(r"AddEvent\(RumbleEvents\.(\w+)", joined_raw))
    event_consts = {k for k in consts if k in ("Weak", "Medium", "Strong", "PadOn", "PadOff")}
    if registered != event_consts:
        bad("AddEvent registers %s but the constants are %s" % (sorted(registered), sorted(event_consts)))
    return problems
