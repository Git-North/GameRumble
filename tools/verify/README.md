# Verification tools

Static checks for this repository, written because the plugin was authored in an environment with no C# compiler, no
PowerShell, no network and no mouse. They are **not a replacement** for `dotnet build` and for testing with Options+; they
catch the mistakes that are cheap to catch and they encode the rules of this code base so that a new maintainer cannot
break them by accident.

## Run

```
python -m pip install --require-hashes --only-binary :all: -r tools/verify/requirements.lock
python tools/verify/verify.py
python tools/verify/mutation_test.py
```

Python 3.12 or newer. `requirements.lock` pins every package with its hashes; after editing `requirements.txt`, make it
again with `uv pip compile tools/verify/requirements.txt --universal --python-version 3.12 --generate-hashes
--format requirements.txt -o tools/verify/requirements.lock`. `verify.py` exits with 0 when everything passes. Options: `--repo PATH`, `--only csharp docs`, `--list`.

## The checks

| Check | Module | What it covers |
|-------|--------|----------------|
| csharp | check_csharp.py | brace balance, `using` placement, SPDX headers, missing semicolons, invalid escape sequences (compile error CS1009), the P/Invoke declarations against the documented libVIIPER bindings, the required SDK classes, the rule that libVIIPER is never called from one of its callbacks, lock discipline |
| build | check_build.py | the project file (target framework, properties, targets, `PluginApi.dll` never copied), the plugin manifest, the event files and waveform names, the icon, the LICENSE hash, `global.json`, `.gitignore`, the pinned dependency and the scripts that read it, the issue form |
| scripts | check_scripts.py | PowerShell 5.1 compatibility of the scripts and of the workflow steps, and the GitHub Actions rules: the self-hosted workflow triggers only on push and manual dispatch, a read-only token, no secrets, no artifacts, no `dotnet clean`, every native command followed by an exit-code check |
| docs | check_docs.py | the README settings table against the code, log messages, the layout block, tables, anchors, relative links, repository paths written in backticks, stale text from earlier designs |
| hygiene | check_hygiene.py | ASCII only, LF line endings, no tabs or trailing whitespace, final newline, and no committed binary |
| scheduler | scheduler_model.py | a Python model of the pulse scheduler in `src\RumbleBridge.cs` with a virtual clock, plus a drift tripwire |

## The mutation test

`mutation_test.py` copies the repository, breaks the copy in about 70 deliberate ways, and requires that the intended
check reports each one **for the right reason**. A check that has never failed proves nothing. Run it after changing
anything in this folder. If you add a rule to a check, add a mutation that violates it (and a needle in `NEEDLES`).

## Things to know

- **Keep the scheduler model in sync.** `scheduler_model.py` mirrors `OnFeedback` and `OnTick` in `src\RumbleBridge.cs`.
  `SOURCE_MARKERS` lists the statements it mirrors; if one of them changes, the check fails and tells you to update the model.
- **The libVIIPER signatures are a table** (`EXPECTED_SIGNATURES` in check_csharp.py). When you bump libVIIPER, compare its
  header with `src\LibViiperNative.cs` and update both.
- **The LICENSE hash** (`GPL3_SHA256` in check_build.py) is a tripwire against an accidental edit of the license text.
- **The checks are heuristics.** A passing run does not mean the code compiles. A failing run means something is wrong.
- Untracked files that are not ignored are checked too, so a new file is covered before it is committed.

## Running the checks in CI

The self-hosted workflow compiles the plugin. These checks need no Logi software, so they can run on a GitHub-hosted runner,
which is safe for pull requests from forks. A workflow like this would give every pull request an automatic check (it has
not been run yet):

```
name: verify
on: [push, pull_request]
permissions:
  contents: read
jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
        with:
          persist-credentials: false
      - run: python3 -m venv .venv && . .venv/bin/activate && pip install --require-hashes --only-binary :all: -r tools/verify/requirements.lock && python tools/verify/verify.py
```
