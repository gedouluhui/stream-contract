# Changelog

## 0.1.4 — 2026-11-30

## Unreleased

## 0.2.0 — 2026-11-30

- Add `audit_async` with the same partition plans, budgets, typed result normalization, report schema, and replayable `chunk_sizes` as `audit`; safe to await in an existing event loop.
- Close async chunk iterators and resource-owning adapters deterministically after every case, including failures and cancellation; finish in-flight cleanup despite repeated cancellation and report exceptions by class name only.
- Prove sync/async parity and broken-control behavior, including Unicode replay, running-loop invocation, budgets, normalization, lifecycle hooks, and cancellation.
- Add a runnable async parity example, bilingual documentation, and `v*` tag CI coverage.

## 0.1.3 — 2026-11-28

- Aggregate Chat text deltas in linear time while preserving choice order and finish checks.
- Reject duplicate JSON keys at every nested object depth with strict numeric parsing preserved.
- Add randomized boundary, micro-delta, Unicode, and interleaved-choice regression coverage.
- Pin all external GitHub Actions to immutable commit SHAs.
- Align bilingual quickstarts, governance, support metadata, and documentation validation.
- Record current-source verification separately from the historical OpenAI 2.36.0 decoder comparison.

## 0.1.2

- Current source version at the time of this release. Publication status and supported environments are documented in [README.md](README.md).
