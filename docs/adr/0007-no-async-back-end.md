# 0007. No async back end; a bounded thread pool instead

## Status

Accepted, 2026-12-06.

## Context

The original idea for the library included an async back end for fetching data. Click is synchronous, so async would bring event-loop management, sync wrappers and two code paths to test.

## Decision

The library has no async back end. It offers a small helper that maps a function over inputs in a bounded thread pool, with cancellation, for apps that make many independent HTTP calls.

## Evidence

The survey on 2026-12-05 found no `asyncio`, `httpx` or `aiohttp` in any of the four apps:

- breakfast (`api.py`, `cli.py`) and gh-snitch (`api.py`) run `requests` calls concurrently with `concurrent.futures.ThreadPoolExecutor`.
- jeeves and grind make their calls one after another.

## Alternatives considered

- **An async core with sync wrappers.** Rejected: it solves a problem none of the apps has, at the cost of a second code path everywhere.
- **No concurrency help at all.** Rejected: breakfast and gh-snitch each wrote their own pool handling, which is the duplication the library exists to remove.

## Consequences

An app that needs true async can still use it in its own code. If two or more apps need it, revisit this with a new ADR.
