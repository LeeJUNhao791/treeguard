# Contributing to treeguard

Thank you for helping keep parallel AI coding agent merges safe, conflict-aware, and free of silent guardrail weakening.

## Ground Rules

1. **Zero third-party runtime dependencies**: keep `src/treeguard/` strictly on the Python 3.11+ standard library (only `git` CLI is invoked read-only).
2. **100% offline, read-only & deterministic**: `check` must never modify the target git repository, never execute target code, never call an LLM, and never make network requests. Pass `GIT_OPTIONAL_LOCKS=0` and hook/diff-driver disables on every `git` subprocess.
3. **Fail-closed safety guards**: enforce `--max-file-bytes`, `--max-files`, git ref option-injection rejection, path-traversal and symlink/reparse-point rejection (`exit 2`), create-only `--out` directories (`E_OUTPUT_EXISTS`), and mandatory `<USER_HOME>` + `<REDACTED_SECRET>` redaction.
4. **No nested `.git/` fixtures or real host paths**: keep synthetic test/demo repositories generated strictly inside `tempfile.TemporaryDirectory()` via `examples/build_fixtures.py` and `tests/helpers.py`.
5. **Clear ecosystem separation**: keep `treeguard` focused on multi-worktree/branch collisions (`TG1xx`), diff-based guardrail weakening (`TG2xx`), and merge ordering (`TG3xx`) — do not overlap with `testslop` (single-file Python test AST checks) or `handoff-guard` (host exec handoffs).

## Running Verification Locally

```bash
PYTHONPATH=src python -B -m unittest discover -s tests -v
python -B examples/run_demo.py
```
