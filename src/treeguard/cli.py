"""Command-line interface for treeguard with strict three-state exit contract (0 / 1 / 2)."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Sequence

from treeguard import __version__
from treeguard.errors import TreeguardError, UnableError
from treeguard.reporter import write_report_bundle
from treeguard.safety import (
    DEFAULT_MAX_FILE_BYTES,
    DEFAULT_MAX_FILES,
    redact_data,
    redact_text,
)
from treeguard.scanner import check_repo


class _StrictArgumentParser(argparse.ArgumentParser):
    """ArgumentParser raising UnableError so invalid CLI arguments strictly exit 2."""

    def error(self, message: str) -> None:  # type: ignore[override]
        raise UnableError("E_INVALID_ARGS", message)


def _build_parser() -> _StrictArgumentParser:
    parser = _StrictArgumentParser(
        prog="treeguard",
        description=(
            "Offline deterministic pre-merge gate for parallel AI coding agents: "
            "multi-worktree symbol collisions (TG1xx), CI/lint/test/policy greenwashing (TG2xx), "
            "and low-conflict merge topology ordering (TG3xx)."
        ),
    )
    parser.add_argument("--version", action="version", version=f"treeguard {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser(
        "check",
        help="Check worktrees/branches against --base for TG1xx collisions, TG2xx greenwashing, and TG3xx merge order.",
    )
    p_check.add_argument(
        "repo",
        nargs="?",
        default=".",
        help="Path to the target git repository (default: current directory).",
    )
    p_check.add_argument(
        "--base",
        default=None,
        help="Base git ref to diff against (default: auto-detect main, master, or HEAD).",
    )
    p_check.add_argument(
        "--branches",
        default=None,
        help="Comma-separated list of branch/ref names to include (e.g. agent/a,agent/b).",
    )
    p_check.add_argument(
        "--all-local-branches",
        action="store_true",
        help="Include all local refs/heads/* branches (excluding --base).",
    )
    p_check.add_argument(
        "--no-worktrees",
        action="store_true",
        help="Do not inspect active `git worktree` entries automatically.",
    )
    p_check.add_argument(
        "--out",
        default=None,
        help="Create-only directory for report.json, report.md, and zero-script CSP report.html.",
    )
    p_check.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format on stdout (default: text).",
    )
    p_check.add_argument(
        "--fail-on",
        choices=("high", "medium", "low"),
        default="medium",
        help="Minimum severity triggering exit code 1 (default: medium).",
    )
    p_check.add_argument(
        "--max-file-bytes",
        type=int,
        default=DEFAULT_MAX_FILE_BYTES,
        help=f"Maximum inspected blob/file size in bytes (default: {DEFAULT_MAX_FILE_BYTES}).",
    )
    p_check.add_argument(
        "--max-files",
        type=int,
        default=DEFAULT_MAX_FILES,
        help=f"Maximum changed files inspected per branch/worktree (default: {DEFAULT_MAX_FILES}).",
    )
    return parser


def _print_json(obj: dict[str, Any], stream: Any = None) -> None:
    target = sys.stdout if stream is None else stream
    safe = redact_data(obj, scrub_secret_tokens=True)
    target.write(json.dumps(safe, indent=2, ensure_ascii=False) + "\n")


def _print_text_report(report: dict[str, Any], written_files: dict[str, str] | None) -> None:
    summary = report["summary"]
    tag = "PASS" if report["exit_code"] == 0 else "FAIL"
    lines = [
        (
            f"[{tag}] treeguard check ({report['elapsed_ms']} ms) | "
            f"base={report['base']} ({report['base_sha']}) | "
            f"targets={summary['target_count']} | "
            f"collisions={summary['collision_count']} guardrails={summary['guardrail_count']} | "
            f"blocking={summary['blocking_count']}/{summary['finding_count']} (fail-on={report['fail_on']})"
        ),
    ]
    if report["scope_status"] != "checked":
        lines.append(f"  [SCOPE] {report['scope_note']}")

    for item in report.get("findings", []):
        branches_str = ", ".join(item["branches"])
        lines.append(
            f"  - {item['rule_id']} [{item['severity'].upper()}] ({item['rule_name']}, "
            f"conf={item['confidence']}) @ {item['location']} [{branches_str}]"
        )
        lines.append(f"      msg : {item['message']}")
        lines.append(f"      fix : {item['remediation']}")

    if report.get("merge_order"):
        lines.append("  [ORDER] Recommended merge topology (TG3xx):")
        for entry in report["merge_order"]:
            conflicts = f" conflicts={','.join(entry['conflicts_with'])}" if entry["conflicts_with"] else ""
            lines.append(
                f"    {entry['rank']}. {entry['branch']} ({entry['action']}, "
                f"guardrails={entry['guardrail_hits']}, files={entry['changed_files']}{conflicts})"
            )

    if written_files:
        lines.append(f"  [REPORT] Create-only reports written: {', '.join(written_files.values())}")
    sys.stdout.write(redact_text("\n".join(lines) + "\n", scrub_secret_tokens=True))


def _cmd_check(args: argparse.Namespace) -> int:
    branch_list: list[str] | None = None
    if args.branches is not None:
        branch_list = [tok.strip() for tok in args.branches.split(",") if tok.strip()]

    report = check_repo(
        args.repo,
        base=args.base,
        branches=branch_list,
        all_local_branches=args.all_local_branches,
        no_worktrees=args.no_worktrees,
        fail_on=args.fail_on,
        max_file_bytes=args.max_file_bytes,
        max_files=args.max_files,
    )

    written_files: dict[str, str] | None = None
    if args.out is not None:
        written_files = write_report_bundle(report, args.out)
        report["written_reports"] = written_files

    if args.format == "json":
        _print_json(report)
    else:
        _print_text_report(report, written_files)
    return int(report["exit_code"])


def _wants_json(arg_list: list[str]) -> bool:
    for idx, tok in enumerate(arg_list):
        if tok == "--format=json":
            return True
        if tok == "--format" and idx + 1 < len(arg_list) and arg_list[idx + 1] == "json":
            return True
    return False


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning 0 (pass/version), 1 (findings >= fail-on), or 2 (unable)."""
    arg_list = list(sys.argv[1:] if argv is None else argv)
    want_json = _wants_json(arg_list)
    parser = _build_parser()

    try:
        args = parser.parse_args(arg_list)
        if args.command == "check":
            return _cmd_check(args)
        raise UnableError("E_UNKNOWN_COMMAND", f"Unknown command: {args.command}")
    except TreeguardError as exc:
        err_payload = {
            "status": "unable",
            "exit_code": exc.exit_code,
            "error": {
                "code": exc.code,
                "message": redact_text(exc.message, scrub_secret_tokens=True),
            },
        }
        if want_json:
            _print_json(err_payload, stream=sys.stdout)
        else:
            sys.stderr.write(f"[UNABLE] {exc.code}: {err_payload['error']['message']}\n")
        return exc.exit_code
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return 0 if code == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
