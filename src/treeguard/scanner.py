"""Core orchestrator for treeguard: target discovery, TG1xx collisions, TG2xx guardrails, TG3xx ordering."""

from __future__ import annotations

from collections import defaultdict
import os
from pathlib import Path
import time
from typing import Any

from treeguard import __version__
from treeguard.errors import UnableError
from treeguard.git_ops import (
    ensure_git_repo,
    get_branch_file_diffs,
    get_merge_base,
    is_worktree_dirty,
    list_local_branches,
    list_worktrees,
    read_git_blob_text,
    read_worktree_file_text,
    ref_exists,
    resolve_commit,
)
from treeguard.guardrails import analyze_guardrails
from treeguard.models import BranchTarget, Finding, SEVERITY_RANK, TouchedSymbol
from treeguard.safety import (
    DEFAULT_MAX_FILE_BYTES,
    DEFAULT_MAX_FILES,
    format_display_path,
    redact_data,
    validate_repo_dir,
)
from treeguard.symbols import extract_touched_symbols
from treeguard.topology import build_merge_topology


def _norm_path_key(path_str: str) -> str:
    return os.path.normcase(os.path.abspath(path_str))


def _resolve_base(repo_root: Path, base_ref: str | None) -> tuple[str, str]:
    if base_ref is not None:
        return base_ref.strip(), resolve_commit(repo_root, base_ref, label="--base")
    for candidate in ("main", "master", "HEAD"):
        if ref_exists(repo_root, candidate):
            return candidate, resolve_commit(repo_root, candidate, label="--base")
    raise UnableError("E_NO_BASE_REF", "Could not auto-detect --base ref (`main`, `master`, or `HEAD`).")


def _discover_targets(
    repo_root: Path,
    base_name: str,
    base_sha: str,
    *,
    branches: list[str] | None,
    all_local_branches: bool,
    use_worktrees: bool,
) -> list[BranchTarget]:
    targets: list[BranchTarget] = []
    seen_names: set[str] = set()

    # 1. Active git worktrees
    if use_worktrees:
        for wt in list_worktrees(repo_root):
            if wt.get("bare") or wt.get("prunable"):
                continue
            wt_raw_path = wt.get("path")
            head_sha = wt.get("head")
            if not wt_raw_path or not head_sha:
                continue
            wt_path = Path(wt_raw_path)
            dirty = is_worktree_dirty(wt_path)
            wt_branch = wt.get("branch")

            is_base_wt = (wt_branch == base_name) or (wt_branch is None and head_sha == base_sha)
            if is_base_wt and not dirty:
                continue

            if is_base_wt and dirty:
                name = f"{wt_branch or 'HEAD'}@working-tree"
                ref_label = "HEAD"
            elif wt_branch:
                name = wt_branch
                ref_label = wt_branch
            else:
                name = f"detached@{head_sha[:8]}"
                ref_label = head_sha

            if name in seen_names:
                continue
            if not dirty and head_sha == base_sha:
                continue

            merge_base = get_merge_base(repo_root, base_sha, head_sha)
            targets.append(
                BranchTarget(
                    name=name,
                    ref=ref_label,
                    source="worktree",
                    head_sha=head_sha,
                    merge_base_sha=merge_base,
                    is_dirty=dirty,
                    worktree_path=str(wt_path),
                )
            )
            seen_names.add(name)

    # 2. Explicit --branches
    if branches:
        for raw_b in branches:
            b_name = raw_b.strip()
            if not b_name:
                continue
            if b_name in seen_names:
                continue
            head_sha = resolve_commit(repo_root, b_name, label="--branches")
            merge_base = get_merge_base(repo_root, base_sha, head_sha)
            targets.append(
                BranchTarget(
                    name=b_name,
                    ref=b_name,
                    source="branch",
                    head_sha=head_sha,
                    merge_base_sha=merge_base,
                    is_dirty=False,
                    worktree_path=None,
                )
            )
            seen_names.add(b_name)

    # 3. --all-local-branches
    if all_local_branches:
        for b_name, head_sha in list_local_branches(repo_root):
            if b_name == base_name or b_name in seen_names:
                continue
            merge_base = get_merge_base(repo_root, base_sha, head_sha)
            targets.append(
                BranchTarget(
                    name=b_name,
                    ref=b_name,
                    source="branch",
                    head_sha=head_sha,
                    merge_base_sha=merge_base,
                    is_dirty=False,
                    worktree_path=None,
                )
            )
            seen_names.add(b_name)

    targets.sort(key=lambda t: (t.name, t.source, t.head_sha))
    return targets


def _populate_target_diffs_and_symbols(
    repo_root: Path,
    target: BranchTarget,
    *,
    max_file_bytes: int,
    max_files: int,
) -> None:
    wt_path = Path(target.worktree_path) if target.worktree_path else None
    use_wt = bool(target.is_dirty and wt_path is not None)
    file_diffs = get_branch_file_diffs(
        repo_root,
        target.merge_base_sha,
        target.head_sha,
        max_files=max_files,
        worktree_path=wt_path,
        include_working_tree=use_wt,
    )
    target.files = file_diffs
    all_symbols: list[TouchedSymbol] = []
    binary_skipped = 0

    for fdiff in file_diffs:
        if fdiff.is_binary:
            binary_skipped += 1
            continue

        old_text: str | None = None
        new_text: str | None = None
        old_lookup_path = fdiff.old_path or fdiff.path

        if fdiff.old_spans and fdiff.status != "A":
            old_text, old_bin = read_git_blob_text(
                repo_root, target.merge_base_sha, old_lookup_path, max_bytes=max_file_bytes
            )
            if old_bin:
                binary_skipped += 1
                continue

        if fdiff.new_spans and fdiff.status != "D":
            if use_wt and wt_path is not None:
                new_text, new_bin = read_worktree_file_text(wt_path, fdiff.path, max_bytes=max_file_bytes)
            else:
                new_text, new_bin = read_git_blob_text(
                    repo_root, target.head_sha, fdiff.path, max_bytes=max_file_bytes
                )
            if new_bin:
                binary_skipped += 1
                continue

        syms = extract_touched_symbols(
            fdiff.path,
            old_text=old_text,
            new_text=new_text,
            old_spans=fdiff.old_spans,
            new_spans=fdiff.new_spans,
        )
        all_symbols.extend(syms)

    target.binary_files_skipped = binary_skipped
    target.symbols = all_symbols


def _detect_collisions(targets: list[BranchTarget]) -> list[Finding]:
    """Detect TG101 (same symbol/key), TG102 (same file disjoint), and TG103 (rename/delete conflict)."""
    findings: list[Finding] = []
    if len(targets) < 2:
        return findings

    # Track file pairs already reported by TG101 or TG103 to avoid redundant TG102 spam.
    covered_pairs_by_file: dict[str, set[tuple[str, str]]] = defaultdict(set)

    # --- TG103: Rename/Delete vs Modify/Touch (upgraded to HIGH) ---
    destructive_by_old_path: dict[str, list[tuple[str, str, str | None]]] = defaultdict(list)
    active_touch_by_path: dict[str, list[tuple[str, str]]] = defaultdict(list)

    for target in targets:
        for fdiff in target.files:
            if fdiff.status == "D":
                destructive_by_old_path[fdiff.path].append((target.name, "deleted", None))
            elif fdiff.status == "R" and fdiff.old_path:
                destructive_by_old_path[fdiff.old_path].append((target.name, "renamed", fdiff.path))
                active_touch_by_path[fdiff.path].append((target.name, "renamed-to"))
            else:
                active_touch_by_path[fdiff.path].append((target.name, fdiff.status))

    seen_tg103: set[tuple[str, str, str]] = set()
    for old_path in sorted(destructive_by_old_path.keys()):
        dest_list = sorted(destructive_by_old_path[old_path])
        touchers = sorted(active_touch_by_path.get(old_path, ()))
        for d_branch, d_kind, d_new in dest_list:
            for t_branch, t_status in touchers:
                if d_branch == t_branch:
                    continue
                pair = tuple(sorted((d_branch, t_branch)))
                dedup_key = (old_path, pair[0], pair[1])
                if dedup_key in seen_tg103:
                    continue
                seen_tg103.add(dedup_key)
                covered_pairs_by_file[old_path].add(pair)
                action_desc = (
                    f"renamed `{old_path}` -> `{d_new}`" if d_kind == "renamed" else f"deleted `{old_path}`"
                )
                findings.append(
                    Finding(
                        rule_id="TG103",
                        rule_name="rename-delete-conflict",
                        family="TG1xx",
                        severity="high",
                        confidence="high",
                        location=old_path,
                        branches=pair,
                        message=(
                            f"Branch `{d_branch}` {action_desc} while `{t_branch}` modifies it "
                            f"({t_status}) — guaranteed tree/modify-delete conflict (upgraded to HIGH)."
                        ),
                        snippet=f"{d_branch} ({d_kind}) vs {t_branch} ({t_status}) @ {old_path}",
                        detail=(
                            f"old_path={old_path}; {d_branch}={d_kind}"
                            + (f"->{d_new}" if d_new else "")
                            + f"; {t_branch}={t_status}; severity_policy=upgraded_low_to_high"
                        ),
                        remediation="Land the rename/delete first or agree on the target path, then rebase the modifying branch.",
                    )
                )

    # --- TG101: Same Symbol / Config Key ---
    sym_map: dict[tuple[str, str], dict[str, TouchedSymbol]] = defaultdict(dict)
    for target in targets:
        for sym in target.symbols:
            sym_map[(sym.path, sym.symbol)][target.name] = sym

    for (path, symbol) in sorted(sym_map.keys()):
        by_branch = sym_map[(path, symbol)]
        if len(by_branch) < 2:
            continue
        branch_names = tuple(sorted(by_branch.keys()))
        for i in range(len(branch_names)):
            for j in range(i + 1, len(branch_names)):
                covered_pairs_by_file[path].add((branch_names[i], branch_names[j]))

        kinds = sorted({s.kind for s in by_branch.values()})
        confs = {s.confidence for s in by_branch.values()}
        confidence = "high" if confs == {"high"} else "medium"
        line_details = "; ".join(
            f"{b}:L{','.join(str(ln) for ln in by_branch[b].lines[:5])}"
            for b in branch_names
        )
        findings.append(
            Finding(
                rule_id="TG101",
                rule_name="symbol-collision",
                family="TG1xx",
                severity="high",
                confidence=confidence,
                location=f"{path}:{symbol}",
                branches=branch_names,
                message=(
                    f"{len(branch_names)} worktrees/branches modify the same {kinds[0]} "
                    f"`{path}:{symbol}` ({', '.join(branch_names)})."
                ),
                snippet=f"{path}:{symbol} <- {', '.join(branch_names)}",
                detail=f"kind={','.join(kinds)}; {line_details}",
                remediation=f"Serialize merges touching `{symbol}` and rebase later branches before running tests.",
            )
        )

    # --- TG102: Same File (Disjoint Lines/Symbols) ---
    file_branches: dict[str, set[str]] = defaultdict(set)
    for target in targets:
        for fdiff in target.files:
            if fdiff.status != "D":
                file_branches[fdiff.path].add(target.name)

    for path in sorted(file_branches.keys()):
        b_list = sorted(file_branches[path])
        if len(b_list) < 2:
            continue
        covered = covered_pairs_by_file.get(path, set())
        uncovered_pairs = [
            (b_list[i], b_list[j])
            for i in range(len(b_list))
            for j in range(i + 1, len(b_list))
            if (b_list[i], b_list[j]) not in covered
        ]
        if not uncovered_pairs:
            continue
        involved = tuple(sorted({b for pair in uncovered_pairs for b in pair}))
        findings.append(
            Finding(
                rule_id="TG102",
                rule_name="file-collision",
                family="TG1xx",
                severity="medium",
                confidence="high",
                location=path,
                branches=involved,
                message=(
                    f"{len(involved)} worktrees/branches modify the same file `{path}` "
                    f"across disjoint lines/symbols ({', '.join(involved)})."
                ),
                snippet=f"{path} <- {', '.join(involved)}",
                detail=f"uncovered_pairs={[list(p) for p in uncovered_pairs]}",
                remediation="Review semantic interaction and run full tests after merging sequentially.",
            )
        )

    return findings


def check_repo(
    repo: str | Path = ".",
    *,
    base: str | None = None,
    branches: list[str] | None = None,
    all_local_branches: bool = False,
    no_worktrees: bool = False,
    fail_on: str = "medium",
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    max_files: int = DEFAULT_MAX_FILES,
) -> dict[str, Any]:
    """Run full read-only treeguard pre-merge analysis and return structured redacted report dict."""
    t0 = time.perf_counter()

    if fail_on not in SEVERITY_RANK:
        raise UnableError("E_INVALID_ARGS", f"Invalid --fail-on value: {fail_on}")
    if max_file_bytes <= 0:
        raise UnableError("E_INVALID_ARGS", f"--max-file-bytes must be positive, got {max_file_bytes}.")
    if max_files <= 0:
        raise UnableError("E_INVALID_ARGS", f"--max-files must be positive, got {max_files}.")

    validated_path = validate_repo_dir(repo)
    repo_root = ensure_git_repo(validated_path)
    base_name, base_sha = _resolve_base(repo_root, base)

    targets = _discover_targets(
        repo_root,
        base_name,
        base_sha,
        branches=branches,
        all_local_branches=all_local_branches,
        use_worktrees=not no_worktrees,
    )

    for target in targets:
        _populate_target_diffs_and_symbols(
            repo_root,
            target,
            max_file_bytes=max_file_bytes,
            max_files=max_files,
        )

    collision_findings = _detect_collisions(targets)
    guardrail_findings: list[Finding] = []
    for target in targets:
        guardrail_findings.extend(analyze_guardrails(target))

    all_findings = [*collision_findings, *guardrail_findings]
    all_findings.sort(
        key=lambda f: (-SEVERITY_RANK[f.severity], f.rule_id, f.location, f.branches, f.message)
    )

    merge_order, conflict_edges = build_merge_topology(targets, collision_findings, guardrail_findings)

    finding_dicts = [f.to_dict(fail_on) for f in all_findings]
    counts_by_rule: dict[str, int] = {}
    counts_by_severity: dict[str, int] = {}
    for item in finding_dicts:
        rid = item["rule_id"]
        sev = item["severity"]
        counts_by_rule[rid] = counts_by_rule.get(rid, 0) + 1
        counts_by_severity[sev] = counts_by_severity.get(sev, 0) + 1

    blocking_count = sum(1 for item in finding_dicts if item["blocking"])
    exit_code = 1 if blocking_count > 0 else 0
    status = "fail" if exit_code == 1 else "pass"
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    scope_status = "checked" if targets else "no_active_branches"
    scope_note = (
        f"Inspected {len(targets)} worktree/branch target(s) against `{base_name}` ({base_sha[:12]})."
        if targets
        else f"No active non-base worktrees or branches found relative to `{base_name}` ({base_sha[:12]})."
    )

    target_summaries = [
        t.to_summary_dict(display_worktree=format_display_path(t.worktree_path) if t.worktree_path else None)
        for t in targets
    ]

    report: dict[str, Any] = {
        "treeguard_version": __version__,
        "repo": format_display_path(repo_root),
        "base": base_name,
        "base_sha": base_sha[:12],
        "fail_on": fail_on,
        "status": status,
        "exit_code": exit_code,
        "scope_status": scope_status,
        "scope_note": scope_note,
        "elapsed_ms": elapsed_ms,
        "summary": {
            "target_count": len(targets),
            "collision_count": len(collision_findings),
            "guardrail_count": len(guardrail_findings),
            "finding_count": len(finding_dicts),
            "blocking_count": blocking_count,
            "counts_by_rule": dict(sorted(counts_by_rule.items())),
            "counts_by_severity": dict(sorted(counts_by_severity.items())),
            "binary_files_skipped": sum(t.binary_files_skipped for t in targets),
            "total_changed_files": sum(len(t.files) for t in targets),
            "total_touched_symbols": sum(len(t.symbols) for t in targets),
        },
        "targets": target_summaries,
        "findings": finding_dicts,
        "conflict_graph": conflict_edges,
        "merge_order": merge_order,
        "complementarity": {
            "testslop": "Single-file Python unittest/pytest AST quality (TS001-TS003); zero overlap with multi-branch collisions or CI/config diffs.",
            "handoff-guard": "Host execution handoff risks (curl|sh, Bash(*)) in git diffs; zero overlap with symbol collisions or merge topology.",
        },
    }
    return redact_data(report, scrub_secret_tokens=True)
