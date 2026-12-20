---
name: Bug report
about: Report a reproducible collision/guardrail false positive, false negative, or safety issue in treeguard
title: "[bug] "
labels: bug
---

## Summary
A concise description of the unexpected behavior.

## Minimal Synthetic Reproduction
Provide a minimal synthetic git script (no proprietary code, credentials, or host paths) and exact `treeguard` command:

```bash
PYTHONPATH=src python -B -m treeguard check ...
```

## Expected vs Actual Behavior
- **Expected** (including exit code `0` / `1` / `2` and rule IDs `TG101`–`TG301`):
- **Actual**:

## Environment
- OS:
- Python version:
- `git --version`:
- `treeguard --version`:
