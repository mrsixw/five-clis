# Architecture Decision Records

Short records of hard-to-reverse choices: why the decision was made at the
time, and what it was weighed against. They are written for future maintainers
and agents, and they are append-only. Design docs in [`docs/design/`](../design/)
describe how things work now; ADRs record why they were chosen.

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-library-plus-copier-template.md) | Publish five-clis as a library plus a Copier template | Accepted |
| [0002](0002-separate-template-repo-fries.md) | The template lives in its own repo, mrsixw/fries, which renders the demo app | Accepted |
| [0003](0003-keep-own-xdg-module.md) | Keep our own XDG module rather than `platformdirs` | Accepted |
| [0004](0004-whimsy-off-by-default.md) | Whimsy is off by default in the library | Accepted |
| [0005](0005-stay-on-click.md) | Stay on Click | Accepted |
| [0006](0006-package-name-fiveclis.md) | The PyPI package is `fiveclis` | Accepted |
| [0007](0007-no-async-back-end.md) | No async back end; a bounded thread pool instead | Accepted |
| [0008](0008-subpackages-in-one-distribution.md) | Standalone subpackages inside one distribution | Accepted |
| [0009](0009-app-identity-via-appcontext.md) | App identity is configured once, as a process-wide `AppContext` | Accepted |
| [0010](0010-wrap-click-in-an-app-layer.md) | Wrap Click in an opinionated app layer | Accepted |

## Writing one

- Name it `NNNN-short-title.md`, numbered in order, and add it to the table.
- Sections: **Status**, **Context** (the state before the decision), **Decision**,
  **Evidence**, **Alternatives considered**, **Consequences**.
- Add one when a pull request makes a hard-to-reverse choice, a surprising
  constraint, or a material trade-off. Most pull requests need none.
- Never rewrite an accepted ADR with hindsight. To challenge one, add a new ADR
  with status Proposed that names the record it challenges, and add a one-line
  pointer to the original. When it is decided, mark the new one Accepted and the
  original Superseded, or mark the new one Rejected.
