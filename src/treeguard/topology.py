"""TG3xx conflict graph and deterministic merge topology ordering."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from treeguard.models import BranchTarget, Finding

_RULE_WEIGHT = {
    "TG103": 5,  # Rename/delete vs modify conflict (high risk)
    "TG101": 4,  # Same symbol / config key collision (high risk)
    "TG102": 1,  # Same file, disjoint symbols/lines (medium risk)
}


def build_merge_topology(
    targets: list[BranchTarget],
    collision_findings: list[Finding],
    guardrail_findings: list[Finding],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return `(merge_order, conflict_edges)` using deterministic greedy peeling.

    Branches with zero guardrail hits, fewest conflicts with remaining branches,
    and smallest changed-file blast radius merge first.
    """
    branch_names = sorted(t.name for t in targets)
    target_map = {t.name: t for t in targets}

    # Pairwise conflict graph: (a, b) -> {weight, rules, locations}
    edge_map: dict[tuple[str, str], dict[str, Any]] = {}
    symbol_hits_per_branch: dict[str, int] = defaultdict(int)
    file_hits_per_branch: dict[str, int] = defaultdict(int)
    rename_hits_per_branch: dict[str, int] = defaultdict(int)
    guardrail_hits_per_branch: dict[str, int] = defaultdict(int)

    for gf in guardrail_findings:
        for b in gf.branches:
            guardrail_hits_per_branch[b] += 1

    for cf in collision_findings:
        weight = _RULE_WEIGHT.get(cf.rule_id, 1)
        involved = sorted(set(cf.branches))
        for b in involved:
            if cf.rule_id == "TG101":
                symbol_hits_per_branch[b] += 1
            elif cf.rule_id == "TG102":
                file_hits_per_branch[b] += 1
            elif cf.rule_id == "TG103":
                rename_hits_per_branch[b] += 1
        for i in range(len(involved)):
            for j in range(i + 1, len(involved)):
                pair = (involved[i], involved[j])
                rec = edge_map.setdefault(
                    pair,
                    {"a": pair[0], "b": pair[1], "weight": 0, "rules": set(), "locations": []},
                )
                rec["weight"] += weight
                rec["rules"].add(cf.rule_id)
                if cf.location not in rec["locations"]:
                    rec["locations"].append(cf.location)

    # Adjacency lookup for greedy peeling
    adj: dict[str, dict[str, int]] = defaultdict(dict)
    for (a, b), rec in edge_map.items():
        adj[a][b] = rec["weight"]
        adj[b][a] = rec["weight"]

    remaining = set(branch_names)
    merged_so_far: list[str] = []
    order: list[dict[str, Any]] = []

    while remaining:
        def _rank_key(name: str) -> tuple[int, int, int, int, int, int, str]:
            active_weight = sum(w for nbr, w in adj[name].items() if nbr in remaining)
            g_hits = guardrail_hits_per_branch.get(name, 0)
            s_hits = symbol_hits_per_branch.get(name, 0) + rename_hits_per_branch.get(name, 0)
            f_hits = file_hits_per_branch.get(name, 0)
            changed = len(target_map[name].files)
            # Clean (no guardrails, no conflicts) first; then smallest active conflict weight, then fewest guardrails & files
            return (
                1 if g_hits > 0 else 0,
                active_weight,
                s_hits,
                f_hits,
                g_hits,
                changed,
                name,
            )

        chosen = min(remaining, key=_rank_key)
        remaining.remove(chosen)

        g_hits = guardrail_hits_per_branch.get(chosen, 0)
        s_hits = symbol_hits_per_branch.get(chosen, 0)
        r_hits = rename_hits_per_branch.get(chosen, 0)
        f_hits = file_hits_per_branch.get(chosen, 0)
        conflicts_with = sorted(adj[chosen].keys())
        rebase_after = [b for b in merged_so_far if b in adj[chosen]]
        changed = len(target_map[chosen].files)

        if g_hits > 0 and conflicts_with:
            action = "hold-guardrail-and-rebase"
            rationale = (
                f"Hold for human review ({g_hits} guardrail hit(s)) and rebase onto "
                f"{', '.join(rebase_after) if rebase_after else ', '.join(conflicts_with)} before merging."
            )
        elif g_hits > 0:
            action = "hold-guardrail-review"
            rationale = f"No cross-branch collisions, but {g_hits} guardrail weakening hit(s) require review first."
        elif rebase_after:
            action = "rebase-and-review"
            rationale = f"Shares files/symbols with {', '.join(rebase_after)}; rebase after prior merge(s)."
        elif conflicts_with:
            action = "merge-with-review"
            rationale = f"Smallest/cleanest side of conflict with {', '.join(conflicts_with)}; land first, then rebase peers."
        else:
            action = "merge-first"
            rationale = "Zero collisions and zero guardrail hits — safe fast-path candidate."

        order.append(
            {
                "rule_id": "TG301",
                "rank": len(order) + 1,
                "branch": chosen,
                "source": target_map[chosen].source,
                "action": action,
                "conflicts_with": conflicts_with,
                "rebase_after": rebase_after,
                "symbol_collisions": s_hits,
                "rename_delete_collisions": r_hits,
                "file_collisions": f_hits,
                "guardrail_hits": g_hits,
                "changed_files": changed,
                "rationale": rationale,
            }
        )
        merged_so_far.append(chosen)

    edges_out = [
        {
            "a": rec["a"],
            "b": rec["b"],
            "weight": rec["weight"],
            "rules": sorted(rec["rules"]),
            "locations": sorted(rec["locations"])[:10],
        }
        for _, rec in sorted(edge_map.items(), key=lambda kv: (-kv[1]["weight"], kv[0]))
    ]
    return order, edges_out
