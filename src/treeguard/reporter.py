"""Create-only report emitters: report.json, PR-ready report.md, and zero-script CSP report.html."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from treeguard.safety import (
    create_output_dir,
    redact_data,
    redact_text,
    write_create_only_file,
)

CSP_POLICY = (
    "default-src 'none'; "
    "style-src 'unsafe-inline'; "
    "script-src 'none'; "
    "img-src 'none'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "form-action 'none';"
)


def _esc(val: Any) -> str:
    return html.escape(redact_text(str(val), scrub_secret_tokens=True), quote=True)


def render_report_json(report: dict[str, Any]) -> str:
    """Render canonical redacted JSON report."""
    safe = redact_data(report, scrub_secret_tokens=True)
    return json.dumps(safe, indent=2, sort_keys=False, ensure_ascii=False) + "\n"


def render_report_markdown(report: dict[str, Any]) -> str:
    """Render PR-ready, redacted GitHub-flavored Markdown report."""
    safe = redact_data(report, scrub_secret_tokens=True)
    summary = safe["summary"]
    status = str(safe["status"]).upper()

    lines: list[str] = [
        f"# treeguard Pre-Merge Gate Report — {status}",
        "",
        f"- **Version**: `treeguard {safe['treeguard_version']}`",
        f"- **Repository**: `{safe['repo']}`",
        f"- **Base**: `{safe['base']}` (`{safe['base_sha']}`)",
        f"- **Scope**: `{safe['scope_status']}` — {safe['scope_note']}",
        f"- **Verdict**: `{safe['status']}` (exit `{safe['exit_code']}`, fail-on `{safe['fail_on']}`)",
        f"- **Elapsed**: `{safe['elapsed_ms']} ms`",
        f"- **Targets**: `{summary['target_count']}` (`{summary['total_changed_files']}` changed file entries, `{summary['total_touched_symbols']}` touched symbols)",
        f"- **Findings (blocking / total)**: `{summary['blocking_count']} / {summary['finding_count']}` "
        f"(collisions=`{summary['collision_count']}`, guardrails=`{summary['guardrail_count']}`)",
        "",
    ]

    if safe.get("merge_order"):
        lines.extend(
            [
                "## Recommended Merge Topology (`TG3xx`)",
                "",
                "| Rank | Branch | Source | Action | Conflicts With | Guardrails | Changed Files | Rationale |",
                "| :---: | :--- | :---: | :--- | :--- | :---: | :---: | :--- |",
            ]
        )
        for item in safe["merge_order"]:
            conflicts = ", ".join(f"`{b}`" for b in item["conflicts_with"]) or "—"
            lines.append(
                f"| {item['rank']} | `{item['branch']}` | `{item['source']}` | `{item['action']}` "
                f"| {conflicts} | {item['guardrail_hits']} | {item['changed_files']} | {item['rationale']} |"
            )
        lines.append("")

    if summary["counts_by_rule"]:
        lines.extend(
            [
                "## Findings by Rule",
                "",
                "| Rule | Count |",
                "| :--- | :---: |",
            ]
        )
        for rid, cnt in sorted(summary["counts_by_rule"].items()):
            lines.append(f"| `{rid}` | {cnt} |")
        lines.append("")

    findings = safe.get("findings", [])
    if not findings:
        lines.extend(
            [
                "## Findings",
                "",
                "Zero `TG1xx` collisions or `TG2xx` guardrail-weakening findings detected.",
                "",
            ]
        )
    else:
        lines.extend(["## Findings", ""])
        for idx, item in enumerate(findings, start=1):
            lines.append(
                f"### {idx}. `{item['rule_id']}` ({item['rule_name']}) — `{item['severity'].upper()}`"
            )
            lines.append("")
            lines.append(item["message"])
            lines.append("")
            lines.append(f"- **Location**: `{item['location']}`")
            lines.append(f"- **Branches**: {', '.join(f'`{b}`' for b in item['branches'])}")
            lines.append(f"- **Confidence**: `{item['confidence']}` | **Blocking**: `{item['blocking']}`")
            lines.append(f"- **Evidence**: `{item['snippet']}`")
            lines.append(f"- **Detail**: `{item['detail']}`")
            lines.append(f"- **Remediation**: {item['remediation']}")
            lines.append("")

    if safe.get("targets"):
        lines.extend(
            [
                "## Scanned Targets",
                "",
                "| Name | Source | HEAD | Merge-Base | Dirty | Files | Symbols |",
                "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        for tgt in safe["targets"]:
            lines.append(
                f"| `{tgt['name']}` | `{tgt['source']}` | `{tgt['head_sha']}` | `{tgt['merge_base_sha']}` "
                f"| `{tgt['is_dirty']}` | {tgt['changed_files']} | {tgt['touched_symbols']} |"
            )
        lines.append("")

    lines.extend(
        [
            "## Complementary Tools",
            "",
            f"- **`testslop`**: {safe['complementarity']['testslop']}",
            f"- **`handoff-guard`**: {safe['complementarity']['handoff-guard']}",
            "",
            "---",
            "*Generated offline by `treeguard` (host user paths redacted to `<USER_HOME>`, secret prefixes scrubbed to `<REDACTED_SECRET>`). Static pre-merge checks do not replace running tests after rebasing.*",
            "",
        ]
    )

    return redact_text("\n".join(lines), scrub_secret_tokens=True)


def render_report_html(report: dict[str, Any]) -> str:
    """Render a zero-script, CSP-hardened standalone HTML pre-merge report."""
    safe = redact_data(report, scrub_secret_tokens=True)
    summary = safe["summary"]
    status = str(safe["status"]).lower()
    is_pass = status == "pass"
    badge_bg = "#065f46" if is_pass else "#7f1d1d"
    badge_fg = "#6ee7b7" if is_pass else "#fca5a5"
    status_label = "PASS (EXIT 0)" if is_pass else "FAIL (EXIT 1)"

    order_rows = "\n".join(
        "<tr>"
        f"<td class=\"num\">{_esc(item['rank'])}</td>"
        f"<td class=\"mono\">{_esc(item['branch'])}</td>"
        f"<td class=\"mono\">{_esc(item['source'])}</td>"
        f"<td class=\"mono\">{_esc(item['action'])}</td>"
        f"<td class=\"mono\">{_esc(', '.join(item['conflicts_with']) if item['conflicts_with'] else '-')}</td>"
        f"<td class=\"num\">{_esc(item['guardrail_hits'])}</td>"
        f"<td class=\"num\">{_esc(item['changed_files'])}</td>"
        f"<td>{_esc(item['rationale'])}</td>"
        "</tr>"
        for item in safe.get("merge_order", [])
    )

    finding_blocks: list[str] = []
    for item in safe.get("findings", []):
        sev = str(item.get("severity", "medium")).lower()
        sev_color = "#f87171" if sev == "high" else ("#fbbf24" if sev == "medium" else "#38bdf8")
        finding_blocks.append(
            '<section class="finding">'
            '<div class="finding-head">'
            f'<span class="rule">{_esc(item["rule_id"])}</span>'
            f'<span class="rname">{_esc(item["rule_name"])}</span>'
            f'<span class="sev" style="color:{sev_color}">{_esc(sev.upper())}</span>'
            f'<span class="conf">conf={_esc(item["confidence"])}</span>'
            f'<span class="fam">{_esc(item["location"])}</span>'
            "</div>"
            f'<p class="msg">{_esc(item["message"])}</p>'
            f'<pre class="detail">{_esc(item["snippet"])}\nbranches={_esc(", ".join(item["branches"]))}\n{_esc(item["detail"])}</pre>'
            f'<p class="remedy"><strong>Remediation:</strong> {_esc(item["remediation"])}</p>'
            "</section>"
        )

    findings_section = (
        "\n".join(finding_blocks)
        if finding_blocks
        else '<section class="finding"><p class="msg">Zero TG1xx collisions or TG2xx guardrail-weakening findings detected.</p></section>'
    )

    target_rows = "\n".join(
        "<tr>"
        f"<td class=\"mono\">{_esc(t['name'])}</td>"
        f"<td class=\"mono\">{_esc(t['source'])}</td>"
        f"<td class=\"mono\">{_esc(t['head_sha'])}</td>"
        f"<td class=\"mono\">{_esc(t['merge_base_sha'])}</td>"
        f"<td class=\"num\">{_esc(t['changed_files'])}</td>"
        f"<td class=\"num\">{_esc(t['touched_symbols'])}</td>"
        "</tr>"
        for t in safe.get("targets", [])
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="{html.escape(CSP_POLICY, quote=False)}">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>treeguard Pre-Merge Gate Report — {_esc(status.upper())}</title>
  <style>
    body {{
      margin: 0;
      padding: 28px;
      background: #0b1020;
      color: #e2e8f0;
      font-family: system-ui, -apple-system, Segoe UI, sans-serif;
      line-height: 1.5;
    }}
    .wrap {{ max-width: 1060px; margin: 0 auto; }}
    .header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 20px 24px;
      background: #0f172a;
      border: 1px solid #1e293b;
      border-radius: 12px;
      margin-bottom: 20px;
    }}
    h1 {{ margin: 0; font-size: 22px; font-family: ui-monospace, Consolas, monospace; }}
    h2 {{ margin: 22px 0 10px; font-size: 16px; color: #f8fafc; font-family: ui-monospace, Consolas, monospace; }}
    .badge {{
      padding: 6px 14px;
      border-radius: 999px;
      font-family: ui-monospace, Consolas, monospace;
      font-weight: 700;
      font-size: 13px;
      background: {badge_bg};
      color: {badge_fg};
    }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 20px;
    }}
    .card {{
      background: #0f172a;
      border: 1px solid #1e293b;
      border-radius: 10px;
      padding: 14px 16px;
    }}
    .label {{ font-size: 12px; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.04em; }}
    .value {{ font-size: 18px; font-weight: 700; font-family: ui-monospace, Consolas, monospace; margin-top: 4px; }}
    .sub {{ font-size: 11px; color: #64748b; font-family: ui-monospace, Consolas, monospace; margin-top: 2px; }}
    .finding {{
      background: #0f172a;
      border: 1px solid #334155;
      border-radius: 10px;
      padding: 16px 18px;
      margin-bottom: 14px;
    }}
    .finding-head {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      margin-bottom: 8px;
      font-family: ui-monospace, Consolas, monospace;
      font-size: 13px;
    }}
    .rule {{ background: #1e293b; color: #38bdf8; padding: 2px 8px; border-radius: 6px; font-weight: 700; }}
    .rname {{ color: #f8fafc; font-weight: 600; }}
    .conf {{ color: #94a3b8; font-size: 12px; }}
    .fam {{ color: #cbd5e1; margin-left: auto; font-size: 12px; }}
    .msg {{ margin: 6px 0 8px; color: #cbd5e1; }}
    .remedy {{ margin: 8px 0 0; font-size: 13px; color: #93c5fd; }}
    .mono {{ font-family: ui-monospace, Consolas, monospace; font-size: 12px; color: #94a3b8; word-break: break-all; }}
    .num {{ font-family: ui-monospace, Consolas, monospace; font-size: 12px; text-align: right; color: #cbd5e1; }}
    .detail {{
      background: #020617;
      border: 1px solid #1e293b;
      border-radius: 8px;
      padding: 10px 12px;
      overflow-x: auto;
      font-family: ui-monospace, Consolas, monospace;
      font-size: 12px;
      color: #fca5a5;
      margin: 6px 0 0;
    }}
    table {{ width: 100%; border-collapse: collapse; background: #0f172a; border: 1px solid #1e293b; border-radius: 8px; overflow: hidden; margin-bottom: 12px; }}
    th, td {{ padding: 8px 12px; border-bottom: 1px solid #1e293b; text-align: left; font-size: 13px; }}
    th {{ font-size: 12px; color: #94a3b8; background: #111933; }}
    .footer {{ margin-top: 24px; font-size: 12px; color: #64748b; font-family: ui-monospace, Consolas, monospace; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="header">
      <div>
        <h1>treeguard Multi-Agent Pre-Merge Gate</h1>
        <div class="mono">treeguard {_esc(safe['treeguard_version'])} &middot; repo={_esc(safe['repo'])} &middot; base={_esc(safe['base'])} ({_esc(safe['base_sha'])}) &middot; {_esc(safe['elapsed_ms'])} ms</div>
      </div>
      <div class="badge">{_esc(status_label)}</div>
    </div>
    <div class="grid">
      <div class="card"><div class="label">Targets</div><div class="value">{_esc(summary['target_count'])}</div><div class="sub">{_esc(summary['total_changed_files'])} files / {_esc(summary['total_touched_symbols'])} syms</div></div>
      <div class="card"><div class="label">Collisions (TG1xx)</div><div class="value">{_esc(summary['collision_count'])}</div><div class="sub">symbol / file / rename-del</div></div>
      <div class="card"><div class="label">Guardrails (TG2xx)</div><div class="value">{_esc(summary['guardrail_count'])}</div><div class="sub">CI / suppress / cfg / policy</div></div>
      <div class="card"><div class="label">Blocking Hits</div><div class="value">{_esc(summary['blocking_count'])} / {_esc(summary['finding_count'])}</div><div class="sub">exit {_esc(safe['exit_code'])} (fail-on {_esc(safe['fail_on'])})</div></div>
    </div>
    <h2>Recommended Merge Topology (TG3xx)</h2>
    <table>
      <thead><tr><th>Rank</th><th>Branch</th><th>Source</th><th>Action</th><th>Conflicts</th><th>Guardrails</th><th>Files</th><th>Rationale</th></tr></thead>
      <tbody>{order_rows or '<tr><td colspan="8" class="mono">No active non-base targets found.</td></tr>'}</tbody>
    </table>
    <h2>Findings</h2>
    {findings_section}
    <h2>Scanned Targets</h2>
    <table>
      <thead><tr><th>Name</th><th>Source</th><th>HEAD</th><th>Merge-Base</th><th>Files</th><th>Symbols</th></tr></thead>
      <tbody>{target_rows or '<tr><td colspan="6" class="mono">No active non-base targets found.</td></tr>'}</tbody>
    </table>
    <div class="footer">Generated offline by treeguard (zero scripts, CSP-hardened, host paths redacted to &lt;USER_HOME&gt;, secrets scrubbed to &lt;REDACTED_SECRET&gt;). Complements testslop (single-file test AST quality) and handoff-guard (host exec handoffs).</div>
  </div>
</body>
</html>
"""


def write_report_bundle(report: dict[str, Any], out_dir: str | Path) -> dict[str, str]:
    """Create a brand-new output directory and emit report.json, report.md, and report.html."""
    created = create_output_dir(out_dir)
    json_path = write_create_only_file(created / "report.json", render_report_json(report))
    md_path = write_create_only_file(created / "report.md", render_report_markdown(report))
    html_path = write_create_only_file(created / "report.html", render_report_html(report))
    return {
        "report_json": redact_text(json_path.as_posix(), scrub_secret_tokens=True),
        "report_md": redact_text(md_path.as_posix(), scrub_secret_tokens=True),
        "report_html": redact_text(html_path.as_posix(), scrub_secret_tokens=True),
    }
