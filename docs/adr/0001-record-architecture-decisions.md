# ADR-0001: Record architecture decisions

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

Stellwerk is built in stages over several months (see [PLAN](../PLAN.md)). Many choices (data sources, label definitions, how uncertainty is computed) decide whether a result can be trusted. A reader who opens the repository later, or a reviewer in an interview, needs to see why each choice was made and what was rejected, not only the code that resulted.

## Decision

Every significant decision gets a numbered Architecture Decision Record in `docs/adr/NNNN-<slug>.md`, listed in the [index](README.md). Each record has: Status (Proposed, Accepted, Superseded by ADR-x), Date, Context, Decision, Alternatives considered with the reason each was rejected, Consequences (positive and negative), and Links. Decisions for stages that are not built yet are recorded as **Proposed**; they become Accepted when the code exists and is tested. Records are not rewritten after acceptance; a changed decision gets a new ADR that supersedes the old one.

Commits that implement a decision reference its number, as do experiment records (`docs/experiments/`) and failure records (`docs/failures/`).

## Alternatives considered

- **Design notes in the README only.** Rejected: the README must stay short, and decisions would be lost on every rewrite.
- **A wiki or issue tracker.** Rejected: decisions would live outside the repository and drift away from the code version they describe.
- **No records, comments in code.** Rejected: comments explain how, not why something else was not chosen.

## Consequences

- Positive: every number in the README can be traced to a decision, an experiment and a commit. Rejected options are visible, so the same debate does not happen twice.
- Positive: Proposed ADRs make the plan for later stages concrete without pretending the code exists.
- Negative: writing records costs time; small decisions are deliberately left out to keep the set readable.

## Links

- [ADR index](README.md) · [experiment records](../experiments/README.md) · [failure records](../failures/README.md)
- Michael Nygard, "Documenting Architecture Decisions" (2011).
