"""Byte-level hygiene of every tracked file, and the rule that no third-party binary is ever committed."""
from __future__ import annotations

import re

from common import tracked_files

BINARY_SUFFIXES = (".dll", ".exe", ".zip", ".nupkg", ".lplug4", ".so", ".pdb", ".dylib", ".msi")
MAX_BYTES = 1024 * 1024
# The GPL text is a verbatim copy of the FSF file; leave its whitespace alone.
VERBATIM = {"LICENSE"}


def run(root):
    problems = []
    bad = problems.append
    for rel in tracked_files(root):
        data = (root / rel).read_bytes()
        if rel.lower().endswith(BINARY_SUFFIXES):
            bad("%s: binaries must never be committed; dependencies are downloaded and hash-checked instead" % rel)
        if len(data) > MAX_BYTES:
            bad("%s: larger than 1 MB (%d bytes)" % (rel, len(data)))
        if rel.endswith(".png"):
            if data[:8] != b"\x89PNG\r\n\x1a\n":
                bad("%s: not a PNG" % rel)
            continue
        if data.startswith(b"\xef\xbb\xbf"):
            bad("%s: has a byte order mark" % rel)
        if b"\r" in data:
            bad("%s: contains carriage returns (use LF; .gitattributes converts on checkout)" % rel)
        if re.search(rb"[^\x00-\x7f]", data):
            bad("%s: contains non-ASCII characters" % rel)
        if rel in VERBATIM:
            continue
        if b"\t" in data:
            bad("%s: contains tabs" % rel)
        if data and not data.endswith(b"\n"):
            bad("%s: no newline at the end of the file" % rel)
        if re.search(rb"[ \t]+\n", data):
            bad("%s: trailing whitespace" % rel)
    return problems
