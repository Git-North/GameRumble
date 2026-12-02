"""Shared helpers for the verification tools (Python 3.8 or newer)."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

IGNORED_DIRS = {".git", "bin", "obj", ".vs", ".idea", "__pycache__"}


def repo_root(explicit=None) -> Path:
    """The repository root: an explicit path, else $REPO_ROOT, else two levels above this file (tools/verify/)."""
    value = explicit or os.environ.get("REPO_ROOT")
    return Path(value).resolve() if value else Path(__file__).resolve().parents[2]


def tracked_files(root: Path) -> list:
    """Repo-relative POSIX paths of the files that belong to the repository.

    Uses `git ls-files` (tracked files plus untracked files that are not ignored, i.e. what would be committed) when
    the folder is a git repository. Otherwise it walks the tree and applies the same exclusions as .gitignore (build
    output, and downloaded dependencies in src/native).
    """
    if (root / ".git").exists():
        try:
            out = subprocess.check_output(
                ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard"], text=True)
            return sorted(line for line in out.splitlines() if line)
        except (OSError, subprocess.CalledProcessError):
            pass
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS]
        for name in filenames:
            rel = Path(dirpath, name).relative_to(root).as_posix()
            if rel.startswith("src/native/") and rel != "src/native/README.txt":
                continue
            if name.endswith((".lplug4", ".user", ".suo")):
                continue
            files.append(rel)
    return sorted(files)


def read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


# ---- C# -----------------------------------------------------------------------------------------------------------

_CS_TOKEN = re.compile(r"//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])'", re.S)


def strip_cs(text: str) -> str:
    """Remove comments and replace string / char literals by empty ones, in one left-to-right pass."""

    def repl(match):
        token = match.group(0)
        if token.startswith("//") or token.startswith("/*"):
            return ""
        return '""' if token[0] == '"' else "''"

    return _CS_TOKEN.sub(repl, text)


def cs_literals(text: str):
    """Yield the body of every ordinary string / char literal (comments are skipped)."""
    for match in _CS_TOKEN.finditer(text):
        token = match.group(0)
        if token[0] in "\"'":
            yield token[1:-1]


def block_after(src: str, header: str) -> str:
    """The text between the braces of the first block whose header matches the regex `header`."""
    match = re.search(header, src)
    if not match:
        raise KeyError(header)
    depth, i = 1, match.end()
    while depth and i < len(src):
        depth += (src[i] == "{") - (src[i] == "}")
        i += 1
    return src[match.end():i - 1]


# ---- PowerShell ---------------------------------------------------------------------------------------------------

_PS_TOKEN = re.compile(r"<#.*?#>|'(?:''|[^'])*'|\"(?:`.|\"\"|[^\"`])*\"|#[^\n]*", re.S)


def strip_ps(text: str) -> str:
    """Remove comments and replace string literals, in one left-to-right pass (so an apostrophe inside a
    double-quoted string cannot start a bogus single-quoted one)."""

    def repl(match):
        token = match.group(0)
        if token.startswith("<#") or token.startswith("#"):
            return ""
        return "''" if token[0] == "'" else '""'

    return _PS_TOKEN.sub(repl, text)


def collapse_parens(text: str) -> str:
    """Replace every innermost (...) group by X until none is left."""
    while re.search(r"\([^()]*\)", text):
        text = re.sub(r"\([^()]*\)", "X", text)
    return text


def unbalanced(code: str) -> list:
    """Names of the delimiter kinds whose opening and closing counts differ."""
    out = []
    for opening, closing, name in (("{", "}", "braces"), ("(", ")", "parens"), ("[", "]", "brackets")):
        if code.count(opening) != code.count(closing):
            out.append("%s %d/%d" % (name, code.count(opening), code.count(closing)))
    return out


def settings_defaults(root: Path) -> dict:
    """Public settings properties of RumbleSettings with their default expressions, as written in the source."""
    text = read(root, "src/RumbleSettings.cs")
    return dict(re.findall(r"public (?:Int32|String|Boolean) (\w+) \{ get; set; \} = ([^;]+);", text))


def read_text_or_none(root: Path, rel: str):
    """The file as text, or None when it is not valid UTF-8 (a binary file)."""
    try:
        return (root / rel).read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None
