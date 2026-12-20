# Security Policy

## Scope

`treeguard` is an offline, read-only, deterministic pre-merge gate for parallel git worktrees and branches. It never executes target repository code, never mutates git state (`GIT_OPTIONAL_LOCKS=0`), never invokes git hooks/fsmonitor/external diff drivers, makes zero LLM calls, and makes zero network calls.

### Security Guarantees & Known Boundaries

- **Fail-closed bounds & ref validation**: Enforces `--max-file-bytes` (default 4 MiB) and `--max-files` (default 500) before reading blobs or diffs (`exit 2`). Rejects option-like (`-`), control-character, `..`, or `@{` git refs (`E_INVALID_REF`), path traversal (`..`), and symlink/reparse-point targets (`exit 2`).
- **Read-only git invocation**: Every `git` subprocess disables `core.fsmonitor`, `core.hooksPath`, `diff.external`, textconv, pagers, and optional index locks (`GIT_OPTIONAL_LOCKS=0`).
- **Create-only reports & zero-script CSP HTML**: `--out <new-dir>` strictly refuses any existing output path (`E_OUTPUT_EXISTS`, exit 2). `report.html` escapes all dynamic values with `html.escape(..., quote=True)`, includes zero `<script>` elements, and enforces `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; script-src 'none'; img-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none';`.
- **Mandatory redaction**: All stdout, stderr, JSON, Markdown, and HTML outputs redact OS user home paths (`C:\Users\*`, `D:/Users/*`, `/Users/*`, `/home/*`) to `<USER_HOME>` and recognized secret prefixes (`sk-`, `ghp_`, `github_pat_`, `AKIA`, `ASIA`, `AIza`, `xox[baprs]-`) to `<REDACTED_SECRET>`.
- **Heuristic boundary**: Symbol extraction for JS/TS/Kotlin/Java/Go/Rust and YAML/JSON/TOML uses deterministic stdlib scanners (not full language compilers). `TG201` removed-check-step detection and `TG203` broad-ignore checks are heuristic flags — a `pass` (`exit 0`) does not replace running tests after rebasing.

## Reporting a Vulnerability

Please report command-injection vectors, path-traversal/symlink escapes, git-mutation bugs, HTML escaping flaws, or redaction leaks via GitHub Security Advisories with a minimal synthetic reproduction containing no credentials, proprietary code, or host paths.
