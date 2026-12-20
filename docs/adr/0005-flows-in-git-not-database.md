# ADR 0005: Version Conversation Flows in Git Rather Than a Database

* **Status:** Accepted
* **Date:** 2026-12

## Context

The chatbot operates as a deterministic, config-driven state machine backed by localized copy (English and Swahili i18n bundles) and strict UI constraints—including a 20-character button label limit per locale. Storing editable conversation graphs in a live database invites unreviewed edits, missing translation keys, broken transitions, drift between code and copy, and risky mid-session mutations.

## Decision

Store and version all conversation flow YAMLs, JSON schemas, and English/Swahili i18n bundles directly in Git under `flows/`:

* Runtime selection is controlled via `FLOWS_DIR` and `ACTIVE_FLOW_VERSION` (loaded at startup by `FlowRegistry.from_directory`).
* CI and local development run `chatbot flows validate` to verify JSON Schema compliance, node reachability, playthrough integrity, missing i18n copy keys, and the 20-character button label limit per locale.
* Active sessions pin their `flow_version` so in-flight conversations remain consistent and deterministic across rollouts.

## Consequences

### Positive

* Every copy and graph change goes through pull-request review, automated validation, Git blame/history, and reproducible releases.
* Rollbacks are atomic—revert the commit or point `ACTIVE_FLOW_VERSION` to the previous immutable version directory.
* Zero database round-trips are required to load or traverse conversation graphs at runtime, preserving tight latency budgets.
* Code, schemas, tests, and flows evolve together in lockstep.

### Trade-offs

* Updating copy or flow branches requires a Git commit and deployment/version switch rather than an instant edit in an admin dashboard.
* Non-engineering content stakeholders contribute via pull requests (or lightweight Git-backed workflows) rather than a custom live CMS UI.

## Alternatives Considered

* **Database-backed flows with an admin UI:** Enables instant runtime edits without deploys, but introduces CMS build/security overhead, harder automated reachability and playthrough validation, fragile rollbacks, and risk of live graph corruption.
* **External headless CMS:** Decouples content editing from Git, but introduces external runtime availability/latency dependencies and weakens strict version-pinning guarantees between code and flow contracts.
