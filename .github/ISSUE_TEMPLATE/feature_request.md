---
name: Feature request
about: Suggest a new collision, guardrail-weakening, or merge-topology rule aligned with treeguard's zero-dependency design
title: "[feat] "
labels: enhancement
---

## Problem Statement
Describe the multi-agent pre-merge conflict or silent guardrail-weakening gap.

## Proposed CLI / Rule Design
Include proposed rule ID (`TG1xx` / `TG2xx` / `TG3xx`), severity, confidence level, exit codes (`0` / `1` / `2`), and remediation wording.

## Scope Check
- [ ] Works 100% offline with Python 3.11+ standard library only (zero pip runtime deps, zero LLM calls).
- [ ] Preserves read-only git execution (`GIT_OPTIONAL_LOCKS=0`), fail-closed bounds, create-only `--out`, and `<USER_HOME>` + `<REDACTED_SECRET>` redaction.
- [ ] Maintains zero overlap with `testslop` (single-file Python test AST) and `handoff-guard` (host exec handoffs).
