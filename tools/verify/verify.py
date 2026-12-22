#!/usr/bin/env python3
"""Runs every check in tools/verify against the repository.

Usage:   python tools/verify/verify.py [--repo PATH] [--only NAME ...] [--list]
Exit:    0 = every check passed, 1 = at least one problem, 2 = a Python dependency is missing

These are static checks. They do not replace compiling the plugin (dotnet build) or testing it with Options+ and a
mouse; they catch the mistakes that are cheap to catch and encode the rules of this code base. See README.md.
"""
from __future__ import annotations

import argparse
import importlib
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

CHECKS = [
    ("csharp", "check_csharp", "C# syntax heuristics, P/Invoke declarations, lock and callback rules"),
    ("build", "check_build", "project file, plugin manifest, events, assets, pinned dependency"),
    ("scripts", "check_scripts", "PowerShell 5.1 lint and GitHub Actions workflow rules"),
    ("docs", "check_docs", "Markdown versus code, links, anchors, stale text"),
    ("hygiene", "check_hygiene", "line endings, ASCII, whitespace, no committed binaries"),
    ("scheduler", "scheduler_model", "pulse scheduler model and its drift tripwire"),
]


def _load(module_name):
    try:
        return importlib.import_module(module_name)
    except ImportError as error:
        sys.stderr.write("Missing Python dependency (%s). Install the requirements with:\n  python -m pip install --require-hashes --only-binary :all: -r %s\n"
                         % (error, HERE / "requirements.lock"))
        raise SystemExit(2)


def _run_one(module, root):
    """Runs one check; an exception inside a check is reported as a problem instead of hiding every other result."""
    try:
        return list(module.run(Path(root)))
    except Exception as error:  # noqa: BLE001 - deliberately broad
        return ["check crashed: %s: %s" % (type(error).__name__, error)]


def run_all(root, only=None):
    """Returns {check name: [problems]} for the selected checks."""
    results = {}
    for name, module_name, _ in CHECKS:
        if only and name not in only:
            continue
        results[name] = _run_one(_load(module_name), root)
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", help="repository root (default: two levels above this file)")
    parser.add_argument("--only", nargs="+", metavar="NAME", help="run only these checks")
    parser.add_argument("--list", action="store_true", help="list the checks and exit")
    args = parser.parse_args(argv)

    if args.list:
        for name, _, description in CHECKS:
            print("%-10s %s" % (name, description))
        return 0
    known = {name for name, _, _ in CHECKS}
    if args.only and set(args.only) - known:
        parser.error("unknown check(s): %s (known: %s)" % (sorted(set(args.only) - known), sorted(known)))

    from common import repo_root
    root = repo_root(args.repo)
    print("Verifying %s" % root)
    total = 0
    started = time.time()
    for name, module_name, description in CHECKS:
        if args.only and name not in args.only:
            continue
        problems = _run_one(_load(module_name), root)
        total += len(problems)
        print("[%s] %-10s %s" % ("ok" if not problems else "FAIL", name, description))
        for problem in problems:
            print("       - %s" % problem)
    print("\n%s in %.1f s" % ("All checks passed" if total == 0 else "%d problem(s) found" % total, time.time() - started))
    return 0 if total == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
