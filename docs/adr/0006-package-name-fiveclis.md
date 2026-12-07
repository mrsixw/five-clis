# 0006. The PyPI package is `fiveclis`

## Status

Accepted, 2026-12-06.

## Context

The library needs a distribution name on PyPI. The import package is already `fiveclis`.

## Decision

Publish as `fiveclis`, matching the import name. Publishing uses [PyPI trusted publishing](https://docs.pypi.org/trusted-publishers/) from this repository's release workflow.

## Evidence

On 2026-12-05 the PyPI JSON API returned 404 for both `fiveclis` and `five-clis`, so neither was registered.

## Alternatives considered

- **`five-clis`,** matching the repository. Rejected: an install name that differs from the import name confuses users.

## Consequences

- PyPI has no reservation step. The name is claimed by the first successful upload ([issue 91](https://github.com/mrsixw/five-clis/issues/91)), and until then someone else could take it.
- A pending trusted publisher must be set up on PyPI by the account owner.
