# Changelog

All notable changes to `treeguard` are documented in this file.

## [v0.1.1] - 2026-12-24

Maintenance release (`0.1.1` in `pyproject.toml`; `treeguard --version` outputs `treeguard 0.1.1`).

### Changed
- Aligned `.github/workflows/publish-pypi.yml` (OIDC Trusted Publishing for `treeguard`) and `MANIFEST.in` source-distribution packaging metadata inside the tagged `v0.1.1` release.
- Bumped package version, CLI `--version` output (`treeguard 0.1.1`), SVG version badge, README references, and unit-test assertions from `0.1.0` to `0.1.1`.

## [v0.1.0] - 2026-12-22

First stable release (`0.1.0` in `pyproject.toml`; `treeguard --version` outputs `treeguard 0.1.0`).

### Changed
- Promoted `v0.1.0-preview.1` to stable `v0.1.0` after full unit-test (20/20), three-state exit contract (`0`/`1`/`2`), `<USER_HOME>`/`<REDACTED_SECRET>` redaction, and zero-script CSP HTML report verification.
- Updated release badges and packaging metadata (`pyproject.toml` `0.1.0`, `Development Status :: 4 - Beta`).

## [v0.1.0-preview.1] - 2026-12-20

Initial preview release (`0.1.0rc1` in PEP 440 packaging metadata; `treeguard --version` outputs `treeguard 0.1.0-preview.1`).

### Added
- Pure Python 3.11+ standard-library, zero-dependency, offline read-only pre-merge CLI (`treeguard check [repo]`).
- `TG1xx` multi-worktree and multi-branch collision rules:
  - `TG101` (`high`): same symbol (Python AST, JS/TS/Kotlin/Java/Go/Rust regex) or JSON/YAML/TOML config key modified by 2+ branches/worktrees.
  - `TG102` (`medium`): same file modified across disjoint symbols/lines.
  - `TG103` (`high`, upgraded from `low`): rename/delete on one branch colliding with modification on another.
- `TG2xx` diff-based guardrail-weakening ("greenwash") rules:
  - `TG201` (`high`): CI YAML weakening (`continue-on-error: true`, `allow_failure: true`, `|| true`, `exit 0`, `--no-verify`, `if: false`, `set +e`, removed check step heuristic).
  - `TG202` (`medium`/`high`): net increase in suppression/skip directives (`# type: ignore`, `# noqa`, `@ts-ignore`, `@ts-nocheck`, `eslint-disable`, `@pytest.mark.skip`, `@unittest.skip`, `.skip(`, `xit(`, `@Disabled`, `@Ignore`, `assert True`, etc.).
  - `TG203` (`high`/`medium`): config coverage threshold drops/removals, strictness toggled `true -> false`, broad ignores/excludes, disabled rules, and commented-out guards.
  - `TG204` (`high`): agent-instruction and guardrail-policy file edits (`AGENTS.md`, `CLAUDE.md`, `.cursorrules`, `.github/copilot-instructions.md`, `.claude/settings*.json`, `CODEOWNERS`, `.pre-commit-config.yaml`).
- `TG3xx` deterministic conflict graph and greedy merge topology ordering recommendation (`TG301`).
- Strict three-state exit contract (`0` pass, `1` blocking findings, `2` invalid/unable/`E_OUTPUT_EXISTS`).
- Create-only `--out <new-dir>` bundle: `report.json`, `report.md`, and zero-script CSP-hardened `report.html` with mandatory `<USER_HOME>` and `<REDACTED_SECRET>` redaction.
- Temporary synthetic fixture builder (`examples/build_fixtures.py`), offline CLI demo (`examples/run_demo.py`), and generated terminal GIF/SVG/transcript assets under `docs/assets/`.
