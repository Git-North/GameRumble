# Contributing

Thank you for helping. This is a small project with a few unusual constraints; this page lists them so that a pull request
does not have to be redone.

## Licensing

The project is GPL-3.0-or-later (see `LICENSE`). By contributing you agree that your contribution is licensed the same way.
Every source file starts with `// SPDX-License-Identifier: GPL-3.0-or-later`.

## Before you start

- Read [docs/HANDOFF.md](docs/HANDOFF.md): it says what is verified and what is not, and why things are the way they are.
- Significant changes should come with an entry in [docs/DECISIONS.md](docs/DECISIONS.md).
- Open an issue first for anything bigger than a fix.

## Check your change

```
python -m pip install --require-hashes --only-binary :all: -r tools/verify/requirements.lock
python tools/verify/verify.py
```

If you change a check, also run `python tools/verify/mutation_test.py` and add a mutation for every rule you add.
These checks do not replace `dotnet build`; see the README for how to compile and the pre-flight script for your machine.

## Rules of this code base

- **No binaries and no third-party code in the repository.** Dependencies are downloaded from their releases and pinned by
  hash in `dependencies.json`. Never commit `libVIIPER.dll` or `PluginApi.dll`.
- **No NuGet packages** without a discussion (decision 4).
- **Never call libVIIPER from inside one of its callbacks**, never hold a lock while waiting for a worker thread, and
  keep delegates that native code holds alive (static readonly). The checks enforce these.
- **PowerShell scripts must run on Windows PowerShell 5.1**: no `&&`, `||`, `??`, ternary operators or other PowerShell 7
  syntax, ASCII characters only, and remember that variable names are case-insensitive.
- **Text files are ASCII with LF line endings**, no tabs, no trailing whitespace, a newline at the end.
- **Documentation must agree with the code.** The documentation check compares the README with the settings, the log
  messages, the file layout and the project file.
- **Workflows:** a workflow that runs on the self-hosted runner must never listen to pull requests or other events that
  outsiders can trigger. The checks fail if it does.
- Changing a dependency pin follows the playbook in the handoff document: compute the hash, compare it with the release
  page, update every field together.

## Pull requests

Use the template. Say what you ran, and for anything that touches the plugin at run time include the relevant lines of
`rumble.log` and the output of `scripts\Check-Environment.ps1`. Please keep a pull request to one subject.

## Reporting a bug or a vulnerability

Use the bug report form for bugs. For security problems read [SECURITY.md](SECURITY.md) and do not open a public issue.
