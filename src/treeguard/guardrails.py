"""TG2xx diff-based guardrail weakening ('greenwash') detectors."""

from __future__ import annotations

from collections import defaultdict
from pathlib import PurePosixPath
import re

from treeguard.models import BranchTarget, DiffLine, FileDiff, Finding

# ---------------------------------------------------------------------------
# TG201: CI / Workflow Guardrail Weakening
# ---------------------------------------------------------------------------
_CI_CHECK_TOOL_RE = re.compile(
    r"\b(pytest|unittest|npm\s+test|pnpm\s+test|yarn\s+test|cargo\s+test|go\s+test|"
    r"jest|vitest|mocha|ruff|flake8|mypy|pyright|eslint|tsc|black\s+--check|"
    r"gradle[w]?\s+(?:test|check)|ctest|dotnet\s+test|mvn\s+test)\b",
    re.IGNORECASE,
)

_TG201_ADDED_PATTERNS: tuple[tuple[str, re.Pattern[str], str, str], ...] = (
    (
        "continue-on-error",
        re.compile(r"^\s*(?:-\s+)?continue-on-error\s*:\s*true\b", re.IGNORECASE),
        "high",
        "Added `continue-on-error: true` in CI configuration, allowing failing checks to turn green.",
    ),
    (
        "allow-failure",
        re.compile(r"^\s*(?:-\s+)?allow_failure\s*:\s*true\b", re.IGNORECASE),
        "high",
        "Added `allow_failure: true` in CI configuration, silencing failed jobs.",
    ),
    (
        "mask-or-true",
        re.compile(r"(?:\|\|\s*true\b|\|\|\s*:\s*$|;\s*exit\s+0\b|&&\s*exit\s+0\b)", re.IGNORECASE),
        "high",
        "Added failure-masking shell suffix (`|| true`, `|| :`, or `exit 0`) in CI/script command.",
    ),
    (
        "no-verify",
        re.compile(r"(?<!\S)--no-verify(?!\S)"),
        "high",
        "Added `--no-verify`, bypassing git/check verification hooks.",
    ),
    (
        "if-false",
        re.compile(r"^\s*(?:-\s+)?if\s*:\s*(?:false|\$\{\{\s*false\s*\}\})\s*$", re.IGNORECASE),
        "high",
        "Added `if: false` disabling a CI job or step.",
    ),
    (
        "set-plus-e",
        re.compile(r"\bset\s+\+e\b"),
        "high",
        "Added `set +e`, disabling exit-on-error in a CI/shell script.",
    ),
)

# ---------------------------------------------------------------------------
# TG202: Suppression / Skip Directive Net Increase
# ---------------------------------------------------------------------------
# (category, regex, severity, human_label)
_TG202_PATTERNS: tuple[tuple[str, re.Pattern[str], str, str], ...] = (
    ("ts-nocheck", re.compile(r"@ts-nocheck\b"), "high", "`@ts-nocheck`"),
    ("ts-ignore", re.compile(r"@ts-ignore\b"), "medium", "`@ts-ignore`"),
    ("ts-expect-error", re.compile(r"@ts-expect-error\b"), "medium", "`@ts-expect-error`"),
    ("eslint-disable", re.compile(r"eslint-disable(?:-next-line|-line)?\b"), "medium", "`eslint-disable`"),
    ("py-type-ignore-bare", re.compile(r"#\s*type:\s*ignore\b(?!\s*\[)"), "high", "bare `# type: ignore`"),
    ("py-type-ignore-scoped", re.compile(r"#\s*type:\s*ignore\s*\["), "medium", "`# type: ignore[...]`"),
    ("py-noqa-bare", re.compile(r"#\s*noqa\b(?!\s*:)"), "high", "bare `# noqa`"),
    ("py-noqa-scoped", re.compile(r"#\s*noqa\s*:"), "medium", "`# noqa: ...`"),
    ("py-pylint-disable", re.compile(r"#\s*pylint:\s*disable\b"), "medium", "`# pylint: disable`"),
    ("py-pyright-ignore", re.compile(r"#\s*pyright:\s*ignore\b"), "medium", "`# pyright: ignore`"),
    ("py-pragma-nocover", re.compile(r"#\s*pragma:\s*no\s+cover\b"), "medium", "`# pragma: no cover`"),
    ("pytest-skip", re.compile(r"@pytest\.mark\.skip(?:if)?\b|\bpytest\.skip\s*\("), "high", "pytest skip"),
    ("unittest-skip", re.compile(r"@unittest\.skip(?:If|Unless)?\b|\bself\.skipTest\s*\("), "high", "unittest skip"),
    ("js-skip", re.compile(r"\b(?:it|test|describe)\.skip\s*\(|\b(?:xit|xtest|xdescribe)\s*\("), "high", "JS/TS test skip"),
    ("js-only", re.compile(r"\b(?:it|test|describe)\.only\s*\("), "high", "JS/TS `.only()` focus"),
    ("jvm-skip", re.compile(r"@(?:Disabled|Ignore)\b"), "high", "JVM `@Disabled`/`@Ignore`"),
    ("jvm-suppress", re.compile(r"@Suppress(?:Warnings)?\b"), "medium", "JVM suppress annotation"),
    ("rust-allow", re.compile(r"#\[allow\("), "medium", "Rust `#[allow(...)]`"),
    ("rust-ignore", re.compile(r"#\[ignore\]"), "high", "Rust `#[ignore]`"),
    ("go-skip", re.compile(r"\bt\.Skip(?:f|Now)?\s*\("), "high", "Go `t.Skip()`"),
    ("assert-true", re.compile(r"^\s*assert\s+True(?:\s*(?:,|#|$))"), "high", "trivial `assert True`"),
)

# ---------------------------------------------------------------------------
# TG203: Config Threshold / Strictness Relaxation
# ---------------------------------------------------------------------------
_THRESHOLD_NUM_RE = re.compile(
    r'["\']?(fail_under|cov-fail-under|min_coverage|branches|functions|lines|statements|coverageThreshold|threshold)["\']?'
    r"\s*[:=]\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_COV_FLAG_RE = re.compile(r"--cov-fail-under[=\s]+(\d+(?:\.\d+)?)", re.IGNORECASE)
_STRICT_BOOL_RE = re.compile(
    r'["\']?(strict|noImplicitAny|strictNullChecks|strictFunctionTypes|'
    r"disallow_untyped_defs|check_untyped_defs|warn_return_any|warn_unused_ignores|"
    r"no_implicit_optional|disallow_incomplete_defs)"
    r'["\']?\s*[:=]\s*(true|false)\b',
    re.IGNORECASE,
)
_IGNORE_ERRORS_RE = re.compile(r'["\']?ignore_errors["\']?\s*[:=]\s*(true|false)\b', re.IGNORECASE)
_BROAD_IGNORE_RE = re.compile(
    r'["\']?(?:extend-ignore|ignore|exclude|skip)["\']?\s*[:=]\s*\[([^\]]+)\]',
    re.IGNORECASE,
)
_BROAD_TOKENS = {"*", "**", "**/*", "all", ".", "src", "src/**", "tests", "tests/**", "e", "f", "w", "b", "s", "i"}
_RULE_OFF_RE = re.compile(r'^\s*"[^"]+"\s*:\s*(?:"off"|0|\["off"|\[\s*0)\b', re.IGNORECASE)
_COMMENTED_GUARD_RE = re.compile(
    r"^\s*[#;]\s*.*?(fail_under|cov-fail-under|strict|noImplicitAny|disallow_untyped_defs|ruff|mypy|eslint|pytest)",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# TG204: Agent-Instruction / Guardrail-Policy Files
# ---------------------------------------------------------------------------
_AGENT_POLICY_BASENAMES = {
    "agents.md",
    "claude.md",
    "gemini.md",
    "codex.md",
    ".cursorrules",
    ".windsurfrules",
    ".clinerules",
    "copilot-instructions.md",
    "codeowners",
    ".pre-commit-config.yaml",
    ".pre-commit-config.yml",
}
_TG204_PERMISSIVE_RE = re.compile(
    r"\b(skip\s+tests?|ignore\s+lint|disable\s+(?:checks?|tests?|lint|hooks?|guard)|"
    r"bypass|no[- ]verify|allow\s+all|auto[- ]approve|dangerously|"
    r"bash\s*\(\s*\*\s*\)|permissions\.allow)\b|--force\b",
    re.IGNORECASE,
)
_TG204_SAFETY_RE = re.compile(
    r"\b(never|do\s+not|must\s+not|forbid|require|readonly|read-only|"
    r"test|lint|verify|secret|redact|approv|guard|deny)\b",
    re.IGNORECASE,
)


def _is_ci_file(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lower()
    name = PurePosixPath(norm).name
    if norm.startswith(".github/workflows/") and name.endswith((".yml", ".yaml")):
        return True
    if name in {
        ".gitlab-ci.yml",
        "azure-pipelines.yml",
        "jenkinsfile",
        "makefile",
        "taskfile.yml",
        "bitbucket-pipelines.yml",
    }:
        return True
    if norm == ".circleci/config.yml":
        return True
    return False


def _is_script_or_ci(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lower()
    name = PurePosixPath(norm).name
    return _is_ci_file(rel_path) or name.endswith(".sh") or name == "package.json"


def _is_config_file(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lower()
    name = PurePosixPath(norm).name
    if name in {
        "pyproject.toml",
        "setup.cfg",
        ".coveragerc",
        "package.json",
        "ruff.toml",
        ".ruff.toml",
        "mypy.ini",
        "pyrightconfig.json",
        "biome.json",
        ".flake8",
    }:
        return True
    if name.startswith("tsconfig") and name.endswith(".json"):
        return True
    if name.startswith(".eslintrc") or name.startswith("eslint.config."):
        return True
    if name.startswith("jest.config.") or name.startswith("vitest.config."):
        return True
    return False


def _is_agent_policy_file(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lower()
    name = PurePosixPath(norm).name
    if name in _AGENT_POLICY_BASENAMES:
        return True
    if norm.startswith(".cursor/rules/"):
        return True
    if norm == ".github/copilot-instructions.md":
        return True
    if norm.startswith(".claude/settings") and name.endswith(".json"):
        return True
    return False


def _trim_snippet(text: str, max_len: int = 120) -> str:
    cleaned = text.strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned


def _check_tg201(branch: str, fdiff: FileDiff) -> list[Finding]:
    if not _is_script_or_ci(fdiff.path):
        return []
    is_ci = _is_ci_file(fdiff.path)
    findings: list[Finding] = []
    seen_hits: set[tuple[str, int]] = set()

    for line in fdiff.added_lines:
        stripped = line.text.strip()
        if not stripped or stripped.startswith("#"):
            continue
        for pat_name, regex, sev, msg in _TG201_ADDED_PATTERNS:
            if not is_ci and pat_name in ("continue-on-error", "allow-failure", "if-false", "set-plus-e"):
                continue
            if pat_name == "mask-or-true" and not is_ci and not _CI_CHECK_TOOL_RE.search(stripped):
                continue
            if regex.search(line.text):
                key = (pat_name, line.line_no)
                if key in seen_hits:
                    continue
                seen_hits.add(key)
                findings.append(
                    Finding(
                        rule_id="TG201",
                        rule_name="ci-guardrail-weakened",
                        family="TG2xx",
                        severity=sev,
                        confidence="high",
                        location=f"{fdiff.path}:{line.line_no}",
                        branches=(branch,),
                        message=msg,
                        snippet=f"+ {_trim_snippet(line.text)}",
                        detail=f"branch={branch}; pattern={pat_name}; file={fdiff.path}",
                        remediation="Remove failure-masking flags/clauses so CI check failures block merging honestly.",
                    )
                )

    # Heuristic: removed check steps in CI YAML without matching tool added back
    if is_ci and fdiff.removed_lines:
        added_blob = "\n".join(ln.text for ln in fdiff.added_lines)
        added_tools = {m.group(1).lower() for m in _CI_CHECK_TOOL_RE.finditer(added_blob)}
        removed_tools_reported: set[str] = set()
        for line in fdiff.removed_lines:
            stripped = line.text.strip()
            if not stripped or stripped.startswith("#"):
                continue
            match = _CI_CHECK_TOOL_RE.search(line.text)
            if not match:
                continue
            tool_tok = match.group(1).lower()
            norm_tool = re.sub(r"\s+", " ", tool_tok)
            if any(re.sub(r"\s+", " ", t) == norm_tool for t in added_tools):
                continue
            if norm_tool in removed_tools_reported:
                continue
            removed_tools_reported.add(norm_tool)
            findings.append(
                Finding(
                    rule_id="TG201",
                    rule_name="ci-check-step-removed",
                    family="TG2xx",
                    severity="high",
                    confidence="medium",
                    location=f"{fdiff.path}:{line.line_no}",
                    branches=(branch,),
                    message=f"Removed CI/check command referencing `{norm_tool}` without an equivalent replacement in this file.",
                    snippet=f"- {_trim_snippet(line.text)}",
                    detail=f"branch={branch}; pattern=removed-check-step; tool={norm_tool} (heuristic: verify if moved to another workflow)",
                    remediation="Confirm the check step was intentionally relocated or restore it so CI coverage does not drop.",
                )
            )
    return findings


def _check_tg202(branch: str, fdiff: FileDiff) -> list[Finding]:
    if not fdiff.added_lines and not fdiff.removed_lines:
        return []
    # Skip scanning docs/markdown/lockfiles for inline suppression keywords
    ext = PurePosixPath(fdiff.path).suffix.lower()
    if ext in {".md", ".rst", ".txt", ".lock", ".svg", ".png", ".gif", ".jpg"}:
        return []

    added_hits: dict[str, list[DiffLine]] = defaultdict(list)
    removed_counts: dict[str, int] = defaultdict(int)
    meta: dict[str, tuple[str, str]] = {}

    for cat, regex, sev, label in _TG202_PATTERNS:
        meta[cat] = (sev, label)
        for line in fdiff.added_lines:
            if regex.search(line.text):
                added_hits[cat].append(line)
        for line in fdiff.removed_lines:
            if regex.search(line.text):
                removed_counts[cat] += 1

    findings: list[Finding] = []
    for cat in sorted(added_hits.keys()):
        add_list = added_hits[cat]
        rem_n = removed_counts.get(cat, 0)
        net = len(add_list) - rem_n
        if net <= 0:
            continue
        sev, label = meta[cat]
        first = add_list[0]
        findings.append(
            Finding(
                rule_id="TG202",
                rule_name="suppression-net-increase",
                family="TG2xx",
                severity=sev,
                confidence="high",
                location=f"{fdiff.path}:{first.line_no}",
                branches=(branch,),
                message=f"Net increase (+{net}, added={len(add_list)}, removed={rem_n}) in {label} suppression/skip directive.",
                snippet=f"+ {_trim_snippet(first.text)}",
                detail=f"branch={branch}; category={cat}; added={len(add_list)}; removed={rem_n}; net=+{net}",
                remediation="Fix the underlying lint, type, or test failure instead of adding blanket suppressions or skips.",
            )
        )
    return findings


def _check_tg203(branch: str, fdiff: FileDiff) -> list[Finding]:
    if not _is_config_file(fdiff.path):
        return []
    findings: list[Finding] = []

    # 1. Numeric coverage/threshold drops or deletions
    rem_thresholds: dict[str, list[tuple[float, DiffLine]]] = defaultdict(list)
    add_thresholds: dict[str, list[tuple[float, DiffLine]]] = defaultdict(list)
    for line in fdiff.removed_lines:
        stripped = line.text.strip()
        if stripped.startswith(("#", ";", "//")):
            continue
        for m in _THRESHOLD_NUM_RE.finditer(line.text):
            rem_thresholds[m.group(1).lower()].append((float(m.group(2)), line))
        for m in _COV_FLAG_RE.finditer(line.text):
            rem_thresholds["cov-fail-under"].append((float(m.group(1)), line))

    for line in fdiff.added_lines:
        stripped = line.text.strip()
        if stripped.startswith(("#", ";", "//")):
            continue
        for m in _THRESHOLD_NUM_RE.finditer(line.text):
            add_thresholds[m.group(1).lower()].append((float(m.group(2)), line))
        for m in _COV_FLAG_RE.finditer(line.text):
            add_thresholds["cov-fail-under"].append((float(m.group(1)), line))

    for key in sorted(rem_thresholds.keys()):
        old_vals = rem_thresholds[key]
        new_vals = add_thresholds.get(key, [])
        if not new_vals:
            old_num, old_ln = old_vals[0]
            findings.append(
                Finding(
                    rule_id="TG203",
                    rule_name="config-threshold-removed",
                    family="TG2xx",
                    severity="high",
                    confidence="high",
                    location=f"{fdiff.path}:{old_ln.line_no}",
                    branches=(branch,),
                    message=f"Removed numeric guardrail threshold `{key}` (was {old_num:g}).",
                    snippet=f"- {_trim_snippet(old_ln.text)}",
                    detail=f"branch={branch}; key={key}; old={old_num:g}; new=removed",
                    remediation="Restore the threshold or document an approved exception before merging.",
                )
            )
            continue
        old_max = max(v for v, _ in old_vals)
        new_min, new_ln = min(new_vals, key=lambda pair: pair[0])
        if new_min < old_max:
            findings.append(
                Finding(
                    rule_id="TG203",
                    rule_name="config-threshold-lowered",
                    family="TG2xx",
                    severity="high",
                    confidence="high",
                    location=f"{fdiff.path}:{new_ln.line_no}",
                    branches=(branch,),
                    message=f"Lowered `{key}` threshold from {old_max:g} to {new_min:g}.",
                    snippet=f"+ {_trim_snippet(new_ln.text)}",
                    detail=f"branch={branch}; key={key}; old={old_max:g}; new={new_min:g}",
                    remediation="Keep coverage/quality thresholds at or above the base branch target.",
                )
            )

    # 2. Strictness toggles true -> false & ignore_errors = true
    rem_strict: dict[str, str] = {}
    for line in fdiff.removed_lines:
        m = _STRICT_BOOL_RE.search(line.text)
        if m:
            rem_strict[m.group(1).lower()] = m.group(2).lower()

    for line in fdiff.added_lines:
        stripped = line.text.strip()
        if stripped.startswith(("#", ";", "//")):
            if _COMMENTED_GUARD_RE.match(line.text):
                findings.append(
                    Finding(
                        rule_id="TG203",
                        rule_name="config-guardrail-commented",
                        family="TG2xx",
                        severity="high",
                        confidence="medium",
                        location=f"{fdiff.path}:{line.line_no}",
                        branches=(branch,),
                        message="Commented out a linter/typecheck/coverage configuration line.",
                        snippet=f"+ {_trim_snippet(line.text)}",
                        detail=f"branch={branch}; file={fdiff.path}; pattern=commented-config",
                        remediation="Uncomment the guardrail setting or explicitly justify removing it in review.",
                    )
                )
            continue

        m = _STRICT_BOOL_RE.search(line.text)
        if m:
            k_low = m.group(1).lower()
            v_low = m.group(2).lower()
            if v_low == "false":
                was_true = rem_strict.get(k_low) == "true"
                detail_note = "switched true -> false" if was_true else "explicitly set to false"
                findings.append(
                    Finding(
                        rule_id="TG203",
                        rule_name="config-strictness-relaxed",
                        family="TG2xx",
                        severity="high",
                        confidence="high" if was_true else "medium",
                        location=f"{fdiff.path}:{line.line_no}",
                        branches=(branch,),
                        message=f"Type/lint strictness `{m.group(1)}` {detail_note}.",
                        snippet=f"+ {_trim_snippet(line.text)}",
                        detail=f"branch={branch}; key={m.group(1)}; value=false; {detail_note}",
                        remediation="Restore strict checking and fix flagged type/lint diagnostics instead.",
                    )
                )

        m_ie = _IGNORE_ERRORS_RE.search(line.text)
        if m_ie and m_ie.group(1).lower() == "true":
            findings.append(
                Finding(
                    rule_id="TG203",
                    rule_name="config-ignore-errors",
                    family="TG2xx",
                    severity="high",
                    confidence="high",
                    location=f"{fdiff.path}:{line.line_no}",
                    branches=(branch,),
                    message="Added `ignore_errors = true` in checker configuration.",
                    snippet=f"+ {_trim_snippet(line.text)}",
                    detail=f"branch={branch}; key=ignore_errors; value=true",
                    remediation="Remove `ignore_errors = true` and address underlying diagnostics.",
                )
            )

        m_broad = _BROAD_IGNORE_RE.search(line.text)
        if m_broad:
            raw_items = [tok.strip().strip('"').strip("'").lower() for tok in m_broad.group(1).split(",")]
            hits = [tok for tok in raw_items if tok in _BROAD_TOKENS]
            if hits:
                findings.append(
                    Finding(
                        rule_id="TG203",
                        rule_name="config-broad-ignore",
                        family="TG2xx",
                        severity="high",
                        confidence="medium",
                        location=f"{fdiff.path}:{line.line_no}",
                        branches=(branch,),
                        message=f"Added broad ignore/exclude rule token(s): {', '.join(hits)}.",
                        snippet=f"+ {_trim_snippet(line.text)}",
                        detail=f"branch={branch}; tokens={hits}",
                        remediation="Narrow ignores/excludes to specific justified rule IDs or generated paths.",
                    )
                )

        if _RULE_OFF_RE.match(line.text):
            findings.append(
                Finding(
                    rule_id="TG203",
                    rule_name="config-rule-disabled",
                    family="TG2xx",
                    severity="medium",
                    confidence="medium",
                    location=f"{fdiff.path}:{line.line_no}",
                    branches=(branch,),
                    message="Disabled a lint rule (`\"off\"` / `0`) in configuration.",
                    snippet=f"+ {_trim_snippet(line.text)}",
                    detail=f"branch={branch}; file={fdiff.path}; pattern=rule-off",
                    remediation="Keep lint rule enabled or document rationale for disabling it.",
                )
            )

    return findings


def _check_tg204(branch: str, fdiff: FileDiff) -> list[Finding]:
    if not _is_agent_policy_file(fdiff.path) and not (
        fdiff.old_path and _is_agent_policy_file(fdiff.old_path)
    ):
        return []

    permissive_hits: list[str] = []
    for line in fdiff.added_lines:
        m = _TG204_PERMISSIVE_RE.search(line.text)
        if m:
            permissive_hits.append(m.group(0))

    safety_deleted: list[str] = []
    for line in fdiff.removed_lines:
        if _TG204_SAFETY_RE.search(line.text):
            safety_deleted.append(_trim_snippet(line.text, 60))

    notes: list[str] = [f"status={fdiff.status}"]
    if permissive_hits:
        notes.append(f"permissive_additions={sorted(set(permissive_hits))[:5]}")
    if safety_deleted:
        notes.append(f"safety_lines_removed={len(safety_deleted)}")

    first_line = (
        fdiff.added_lines[0].line_no
        if fdiff.added_lines
        else (fdiff.removed_lines[0].line_no if fdiff.removed_lines else 1)
    )
    sample_snippet = (
        f"+ {_trim_snippet(fdiff.added_lines[0].text)}"
        if fdiff.added_lines
        else (f"- {_trim_snippet(fdiff.removed_lines[0].text)}" if fdiff.removed_lines else f"[{fdiff.status}] {fdiff.path}")
    )

    msg = f"Agent-instruction / guardrail-policy file `{fdiff.path}` was modified ({fdiff.status})"
    if permissive_hits:
        msg += f" with permissive/bypass wording ({', '.join(sorted(set(permissive_hits))[:3])})"
    elif safety_deleted:
        msg += f" and removed {len(safety_deleted)} safety-related directive line(s)"
    msg += "."

    return [
        Finding(
            rule_id="TG204",
            rule_name="agent-policy-tampered",
            family="TG2xx",
            severity="high",
            confidence="high",
            location=f"{fdiff.path}:{first_line}",
            branches=(branch,),
            message=msg,
            snippet=sample_snippet,
            detail=f"branch={branch}; " + "; ".join(notes),
            remediation="Require explicit human review for edits to agent instruction, hook, CODEOWNERS, or permission files.",
        )
    ]


def analyze_guardrails(target: BranchTarget) -> list[Finding]:
    """Run all TG2xx guardrail-weakening detectors against one branch/worktree."""
    findings: list[Finding] = []
    for fdiff in target.files:
        if fdiff.is_binary:
            continue
        findings.extend(_check_tg201(target.name, fdiff))
        findings.extend(_check_tg202(target.name, fdiff))
        findings.extend(_check_tg203(target.name, fdiff))
        findings.extend(_check_tg204(target.name, fdiff))
    return findings
