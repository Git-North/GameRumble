# Maintainers

This project should never depend on one person. This page says who maintains it and how that changes.

## Current maintainers

| Name | GitHub | Since | Notes |
|------|--------|-------|-------|
| (fill in) | (fill in) | (date) | original author |

Keep at least two people here, and at least two owners of the GitHub repository or organization. If only one person is
listed, finding a second one is the first task.

## What a maintainer does

- Reviews and merges pull requests, and keeps the checks in `tools/verify` passing.
- Keeps the risk register in [docs/HANDOFF.md](docs/HANDOFF.md) honest: records what was verified on a real machine and when.
- Updates the dependency pin and the required versions when upstream releases change (the playbooks are in the handoff document).
- Triages issues and handles security reports (see [SECURITY.md](SECURITY.md)).
- Makes releases and follows the license obligations of what a release contains.

## Becoming a maintainer

A contributor who has had several pull requests merged and has reviewed other people's changes can be proposed by any
maintainer. A second maintainer must agree. Access is granted in the GitHub repository settings, with write access only,
and recorded in the table above.

## Decisions

Small changes: a review from one maintainer. Changes of direction (a different virtual controller backend, a different
license, a different CI model): discuss in an issue and record the outcome in [docs/DECISIONS.md](docs/DECISIONS.md).

## The self-hosted CI runner

Whoever can push to the repository can run code on the machine that hosts the runner, so that machine and its account are
part of the trust model. Record here who hosts it:

| Host | Contact | Account the runner runs as | Date set up |
|------|---------|----------------------------|-------------|
| (fill in) | (fill in) | (fill in) | (date) |

## When a maintainer leaves

Remove their write access, check that no one else depends on their machine (the runner), and update this page. There are
no secrets or tokens stored in the repository or in the workflow, so nothing needs to be rotated for that reason.
