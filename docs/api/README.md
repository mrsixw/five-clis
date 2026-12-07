# API guide

How to use the `fiveclis` library, written for a person building a CLI with it. Docstrings remain the line-by-line reference; these pages explain what each part is for and how the parts fit together.

The library is being built ([roadmap](../design/library-roadmap.md)), so this guide grows with it. Pages are added as each part's public API is settled, starting with `AppContext` in [issue 89](https://github.com/mrsixw/five-clis/issues/89).

## What each page covers

Each public part of the library gets one page: `AppContext`, then each public subpackage. Each page has these sections:

1. **What it is for,** and when not to use it.
2. **A worked example:** short, complete and runnable.
3. **The contract:** what you pass in, what you get back, and which errors it raises.
4. **Configuration:** config keys and environment variables, if any.

## Keeping it current

A pull request that changes a documented part updates its page in the same pull request, and one that creates a new public part adds its page. Its worked example is run once during review, so every example is known to work.
