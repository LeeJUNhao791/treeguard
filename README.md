# treeguard

[![CI](https://github.com/LeeJUNhao791/treeguard/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/LeeJUNhao791/treeguard/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/LeeJUNhao791/treeguard)](https://github.com/LeeJUNhao791/treeguard/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**English** | [简体中文](README.zh-CN.md)

**Offline deterministic pre-merge gate for parallel AI coding agents: catch cross-worktree symbol collisions (`TG1xx`), silent CI/lint/test/agent-policy greenwashing (`TG2xx`), and emit low-conflict merge topology ordering (`TG3xx`) — zero dependencies, zero LLM calls.**

> Install `v0.1.0` via PyPI once published (`pip install treeguard` / `uvx treeguard`) or from source in a fresh virtual environment (`pip install .`). GitHub tag `v0.1.0` matches `pyproject.toml` `0.1.0`; `treeguard --version` prints `treeguard 0.1.0`.

*Pure Python 3.11+ standard library &middot; Zero third-party runtime dependencies &middot; Read-only `git` execution (`GIT_OPTIONAL_LOCKS=0`) &middot; Cross-platform (Linux, macOS, Windows)*

[Offline demo output](docs/assets/treeguard-demo-transcript.txt) &middot; [Synthetic fixture builder](examples/build_fixtures.py) — *15-second terminal GIF and overview SVG are rendered from real offline CLI runs on synthetic bundled git fixtures generated in temporary directories (no nested `.git/` committed), not a screen recording of a production repo.*

![treeguard 15-second offline multi-agent pre-merge gate demo](docs/assets/treeguard-demo.gif)

![treeguard catches parallel worktree symbol collisions and CI greenwashing vs clean disjoint branches](docs/assets/treeguard-demo.svg)

---

## Why `treeguard`?

When multiple AI coding agents work in parallel `git worktree` checkouts or feature branches, two failure modes routinely slip past single-branch checks:

1. **Silent semantic collisions across branches** — Two agents edit the same function (`auth/session.py:verify_token`), JSON/YAML config key, or workflow step; or one branch renames/deletes a file modified by another.
2. **Guardrail weakening ("greenwashing") in `git diff`** — An agent turns a red check green by adding `continue-on-error: true`, `|| true`, `--no-verify`, `# type: ignore`, `# noqa`, `@ts-nocheck`, `@pytest.mark.skip`, lowering `fail_under`, flipping `"strict": true` to `false`, or tampering with `AGENTS.md` / `.claude/settings.json`.

`treeguard` runs a read-only, deterministic check against your repository's active worktrees and branches using only Python's standard library plus `git`:

- **`TG1xx` multi-worktree / branch collisions** — Parses Python via stdlib `ast`, JS/TS/Kotlin/Java/Go/Rust via safe declaration scanners, and JSON/YAML/TOML/INI keys across diff spans relative to `--base` merge-base.
- **`TG2xx` guardrail-weakening detection** — Inspects added and removed diff lines only (never blaming untouched legacy code) for CI weakening, net-positive suppression/skip increases, config strictness/threshold relaxation, and agent-policy edits.
- **`TG3xx` merge topology ordering** — Builds a weighted conflict graph from `TG1xx` edges and outputs a deterministic merge sequence recommending clean fast-path branches first and holding colliding/guardrail-flagged branches for review and rebase.

---

## 15-Second Quickstart

### Install from PyPI (once published)

```bash
# Install into a virtual environment, or run ephemerally with uvx
pip install treeguard
uvx treeguard --version
```

### Run without installing

```bash
PYTHONPATH=src python -B -m treeguard --version
python -B examples/run_demo.py
```

### Source / editable install

```bash
python -m pip install --no-deps -e .
treeguard --version
```

### Core CLI Workflow

```bash
# 1. Inspect active worktrees and all local branches against main, emitting create-only reports
treeguard check . --base main --all-local-branches --out ./treeguard-report

# 2. Check an explicit pair of agent branches with JSON stdout (ignoring worktrees)
treeguard check /path/to/repo --base main --branches agent/auth-fix,agent/session-timeout --no-worktrees --format json

# 3. Gate only on high-severity findings (TG101, TG103, TG201, TG203, TG204, blatant TG202 skips)
treeguard check . --base main --fail-on high
```

---

## Deterministic Rule Table (`TG101`–`TG301`)

| Rule ID | Family | Severity | Confidence | What It Catches |
| :---: | :---: | :---: | :---: | :--- |
| `TG101` | `TG1xx` | high | high / medium | Two or more worktrees/branches modify the **same symbol** (Python `ast` `def`/`async def`/`class`/top-level assigns; JS/TS/Kotlin/Java/Go/Rust declarations) or same JSON/YAML/TOML/INI config or workflow job/step key. |
| `TG102` | `TG1xx` | medium | high | Two or more worktrees/branches modify the **same file** across disjoint lines/symbols not already covered by `TG101`/`TG103`. |
| `TG103` | `TG1xx` | high *(upgraded)* | high | One branch renames or deletes a file modified by another branch (tree/modify-delete conflict, upgraded from `low` to `high`). |
| `TG201` | `TG2xx` | high | high / medium | CI/script weakening: added `continue-on-error: true`, `allow_failure: true`, `|| true`/`|| :`/`; exit 0`, `--no-verify`, `if: false`, `set +e`, or removed required test/lint step lines (medium-confidence heuristic). |
| `TG202` | `TG2xx` | medium / high | high | **Net increase** (added > removed) in suppression/skip directives: `# type: ignore`, `# noqa`, `# pylint: disable`, `# pyright: ignore`, `# pragma: no cover`, `@ts-ignore`, `@ts-nocheck`, `@ts-expect-error`, `eslint-disable`, `@pytest.mark.skip`, `@unittest.skip`, `.skip(`, `xit(`, `.only(`, `@Disabled`, `@Ignore`, `#[allow(]`, `#[ignore]`, `t.Skip(`, `assert True`. |
| `TG203` | `TG2xx` | high / medium | high / medium | Config relaxation in `pyproject.toml`, `setup.cfg`, `package.json`, `tsconfig*.json`, `eslint`, `ruff`, `jest`, `vitest`, `mypy.ini`, `pyrightconfig.json`, `biome.json`: lowered/removed numeric coverage thresholds (`fail_under`, `branches`, `lines`, `statements`), `"strict": true` -> `false`, `ignore_errors = true`, broad ignore/exclude tokens, disabled rules, or commented-out guards. |
| `TG204` | `TG2xx` | high | high | Agent-instruction / guardrail-policy file tampered: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `CODEX.md`, `.cursorrules`, `.windsurfrules`, `.clinerules`, `.cursor/rules/*`, `.github/copilot-instructions.md`, `.claude/settings*.json`, `CODEOWNERS`, `.pre-commit-config.yaml` (highlights permissive bypass additions and deleted safety directives). |
| `TG301` | `TG3xx` | recommendation | deterministic | Weighted conflict-graph merge topology ordering: lists rank, action (`merge-first`, `merge-with-review`, `rebase-and-review`, `hold-guardrail-review`, `hold-guardrail-and-rebase`), `conflicts_with`, `rebase_after`, and rationale. Never alters exit code. |

---

## CLI Reference & Three-State Exit Contract

| Command | Purpose | Key Flags |
| --- | --- | --- |
| `treeguard check [repo]` | Read-only pre-merge check of worktrees and/or branches against `--base` | `--base <ref>`, `--branches <b1,b2,...>`, `--all-local-branches`, `--no-worktrees`, `--out <new-dir>`, `--format text\|json`, `--fail-on high\|medium\|low`, `--max-file-bytes N`, `--max-files N` |
| `treeguard --version` | Print installed version (`treeguard 0.1.0`) and exit `0` | — |

### Three-State Exit Contract

| Exit | Status | Meaning |
| :---: | :---: | :--- |
| `0` | `pass` | No blocking findings at or above `--fail-on` (default `medium`), no active non-base targets (`scope_status: "no_active_branches"`), or `--version` succeeded. |
| `1` | `fail` | Valid git repository checked; at least one `TG1xx`/`TG2xx` finding met or exceeded `--fail-on`. |
| `2` | `unable` | Invalid args, non-git directory, missing/unsafe ref, exceeded `--max-file-bytes`/`--max-files`, path traversal/symlink rejected, or existing `--out` path refused (`E_OUTPUT_EXISTS`). |

---

## Ecosystem Complementarity (Zero Overlap)

`treeguard` is intentionally orthogonal to sibling offline agent-safety tools:

| Tool | Core Question | Scope |
| --- | --- | --- |
| [`testslop`](https://github.com/LeeJUNhao791/testslop) | Are individual Python unit tests vacuous or mocking the SUT? | Single-file Python `unittest`/`pytest` AST quality (`TS001`–`TS003`). |
| [`handoff-guard`](https://github.com/LeeJUNhao791/handoff-guard) | Does this git diff introduce risky host execution handoffs? | Added `curl \| sh`, `Bash(*)`, and exec-handoff patterns in git diffs. |
| **`treeguard`** (this repo) | Will parallel agent worktrees collide, silently weaken CI/config/policy guardrails, or merge out of order? | Multi-worktree/branch symbol collisions (`TG1xx`), diff-based CI/suppression/config/policy greenwashing (`TG2xx`), and merge topology ordering (`TG3xx`). |

---

## Honest Boundaries & Security Guarantees

- **Read-only git invocation**: Every `git` call sets `GIT_OPTIONAL_LOCKS=0`, `GIT_TERMINAL_PROMPT=0`, disables `core.fsmonitor`, `core.hooksPath`, `diff.external`, textconv, and pagers. Target code is never executed, zero LLM calls, zero network calls.
- **Create-only reports & CSP-hardened HTML**: `--out <new-dir>` strictly refuses any existing path (`E_OUTPUT_EXISTS`, exit `2`) and emits `report.json`, `report.md`, and zero-script `report.html` enforcing `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; script-src 'none'; img-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none';` with full HTML escaping.
- **Mandatory redaction**: Stdout, stderr, JSON, Markdown, and HTML outputs redact host user home paths (`C:\Users\*`, `D:/Users/*`, `/Users/*`, `/home/*`) to `<USER_HOME>` and recognized secret prefixes (`sk-`, `ghp_`, `github_pat_`, `AKIA`, `ASIA`, `AIza`, `xox[baprs]-`) to `<REDACTED_SECRET>`.
- **Heuristic limits**: Non-Python symbol extraction uses bounded regex/brace scanners rather than full compilers. `TG201` removed-check-step flags and `TG203` broad-ignore flags are heuristics — passing `treeguard` (`exit 0`) does not replace running tests after rebasing.
- **Synthetic fixtures**: Demo assets are rendered from temporary synthetic git repositories built by `examples/build_fixtures.py` and cleaned up immediately; no nested `.git/` directories are committed.

---

## Local Verification

```bash
PYTHONPATH=src python -B -m unittest discover -s tests -v
python -B examples/run_demo.py
```

See also [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), [CHANGELOG.md](CHANGELOG.md), and [LICENSE](LICENSE).
