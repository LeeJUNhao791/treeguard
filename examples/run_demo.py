#!/usr/bin/env python3
"""Offline end-to-end demo for treeguard.

Runs the REAL `treeguard` CLI against temporary synthetic git repositories created
by `examples/build_fixtures.py` (no nested `.git/` directories committed):
  1. Colliding worktree + greenwashed CI/coverage branches -> FAIL (exit 1) + create-only reports
  2. Clean disjoint branches -> PASS (exit 0)
  3. Existing `--out` directory -> UNABLE (`E_OUTPUT_EXISTS`, exit 2)

Pass `--write-assets` (requires Pillow locally) to refresh docs/assets/treeguard-demo-*.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
EXAMPLES = ROOT / "examples"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(EXAMPLES) not in sys.path:
    sys.path.insert(0, str(EXAMPLES))

from build_fixtures import build_clean_demo_repo, build_colliding_demo_repo
from treeguard import __version__
from treeguard.cli import main as cli_main
from treeguard.safety import format_display_path


def _sanitize(text: str, mapping: list[tuple[str, str]]) -> str:
    out = text
    for raw, token in mapping:
        for variant in (raw, raw.replace("\\", "/"), format_display_path(raw)):
            if variant:
                out = out.replace(variant, token)
    return out


def _build_svg(fail_rep: dict[str, Any], clean_rep: dict[str, Any]) -> str:
    f_hits = fail_rep["summary"]["finding_count"]
    f_rules = len(fail_rep["summary"]["counts_by_rule"])
    f_ms = fail_rep["elapsed_ms"]
    c_ms = clean_rep["elapsed_ms"]

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="960" height="440" viewBox="0 0 960 440" role="img" aria-label="treeguard catches multi-agent symbol collisions and CI greenwashing vs clean disjoint branches">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0b1020"/>
      <stop offset="100%" stop-color="#111933"/>
    </linearGradient>
    <linearGradient id="accentGreen" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#10b981"/>
      <stop offset="100%" stop-color="#34d399"/>
    </linearGradient>
    <linearGradient id="accentRed" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#ef4444"/>
      <stop offset="100%" stop-color="#f97316"/>
    </linearGradient>
  </defs>

  <rect width="960" height="440" rx="16" fill="url(#bg)"/>
  <rect x="1.5" y="1.5" width="957" height="437" rx="15" fill="none" stroke="#253252" stroke-width="2"/>

  <!-- Header -->
  <text x="36" y="48" fill="#f8fafc" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="24" font-weight="700">treeguard</text>
  <rect x="180" y="27" width="148" height="26" rx="13" fill="#1e293b" stroke="#334155"/>
  <text x="254" y="44" text-anchor="middle" fill="#38bdf8" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" font-weight="600">v{__version__}</text>
  <text x="36" y="76" fill="#94a3b8" font-family="system-ui, -apple-system, Segoe UI, sans-serif" font-size="14">Pre-merge gate for parallel AI coding agents: symbol collisions, greenwashing &amp; merge topology</text>

  <!-- Left Panel: Colliding + Greenwashed -->
  <rect x="36" y="102" width="420" height="248" rx="12" fill="#0f172a" stroke="#7f1d1d" stroke-width="1.5"/>
  <rect x="52" y="118" width="286" height="24" rx="6" fill="#450a0a"/>
  <text x="195" y="134" text-anchor="middle" fill="#fca5a5" font-family="ui-monospace, Consolas, monospace" font-size="11.5" font-weight="700">PARALLEL WORKTREES + GREENWASH</text>
  <text x="52" y="170" fill="#f87171" font-family="ui-monospace, Consolas, monospace" font-size="22" font-weight="700">FAIL (exit 1)</text>
  <rect x="278" y="146" width="162" height="28" rx="8" fill="#7f1d1d"/>
  <text x="359" y="165" text-anchor="middle" fill="#fee2e2" font-family="ui-monospace, Consolas, monospace" font-size="12" font-weight="700">{f_rules} rules / {f_hits} hits</text>
  <text x="52" y="192" fill="#94a3b8" font-family="ui-monospace, Consolas, monospace" font-size="12">&lt;DEMO_REPO&gt; --all-local-branches ({f_ms:.1f} ms)</text>

  <rect x="52" y="210" width="388" height="12" rx="6" fill="#1e293b"/>
  <rect x="52" y="210" width="388" height="12" rx="6" fill="url(#accentRed)"/>

  <text x="52" y="246" fill="#fca5a5" font-family="ui-monospace, Consolas, monospace" font-size="12">TG101 [HIGH]: auth/session.py:verify_token collision</text>
  <text x="52" y="270" fill="#fde68a" font-family="ui-monospace, Consolas, monospace" font-size="12">TG201 [HIGH]: ci.yml continue-on-error: true</text>
  <text x="52" y="294" fill="#fca5a5" font-family="ui-monospace, Consolas, monospace" font-size="12">TG203 [HIGH]: pyproject fail_under 85 -&gt; 60</text>
  <text x="52" y="318" fill="#38bdf8" font-family="ui-monospace, Consolas, monospace" font-size="12">TG301: docs-typo, ui-badge first; hold colliding</text>

  <!-- Center Arrow -->
  <polygon points="468,214 494,226 468,238" fill="#38bdf8"/>

  <!-- Right Panel: Clean Disjoint -->
  <rect x="504" y="102" width="420" height="248" rx="12" fill="#0f172a" stroke="#134e4a" stroke-width="1.5"/>
  <rect x="520" y="118" width="234" height="24" rx="6" fill="#064e3b"/>
  <text x="637" y="134" text-anchor="middle" fill="#6ee7b7" font-family="ui-monospace, Consolas, monospace" font-size="12" font-weight="700">DISJOINT CLEAN BRANCHES</text>
  <text x="520" y="170" fill="#34d399" font-family="ui-monospace, Consolas, monospace" font-size="22" font-weight="700">PASS (exit 0)</text>
  <rect x="772" y="146" width="136" height="28" rx="8" fill="#065f46"/>
  <text x="840" y="165" text-anchor="middle" fill="#ecfdf5" font-family="ui-monospace, Consolas, monospace" font-size="12" font-weight="700">0 findings</text>
  <text x="520" y="192" fill="#94a3b8" font-family="ui-monospace, Consolas, monospace" font-size="12">&lt;CLEAN_REPO&gt; --all-local-branches ({c_ms:.1f} ms)</text>

  <rect x="520" y="210" width="388" height="12" rx="6" fill="#1e293b"/>
  <rect x="520" y="210" width="388" height="12" rx="6" fill="url(#accentGreen)"/>

  <text x="520" y="246" fill="#cbd5e1" font-family="ui-monospace, Consolas, monospace" font-size="12">agent/docs-typo touches README.md only</text>
  <text x="520" y="270" fill="#cbd5e1" font-family="ui-monospace, Consolas, monospace" font-size="12">agent/ui-badge touches ui/badge.py only</text>
  <text x="520" y="294" fill="#6ee7b7" font-family="ui-monospace, Consolas, monospace" font-size="12">0 TG1xx collisions &middot; 0 TG2xx guardrail hits</text>
  <text x="520" y="318" fill="#6ee7b7" font-family="ui-monospace, Consolas, monospace" font-size="12">Create-only: JSON / MD / zero-script CSP HTML</text>

  <!-- Footer Metrics Strip -->
  <rect x="36" y="370" width="888" height="46" rx="10" fill="#0f172a" stroke="#1e293b"/>
  <text x="56" y="398" fill="#38bdf8" font-family="ui-monospace, Consolas, monospace" font-size="12" font-weight="600">Pure Python 3.11+ stdlib</text>
  <text x="246" y="398" fill="#64748b" font-family="ui-monospace, Consolas, monospace" font-size="12">|</text>
  <text x="264" y="398" fill="#e2e8f0" font-family="ui-monospace, Consolas, monospace" font-size="12">Read-only git (0 LLM / net)</text>
  <text x="478" y="398" fill="#64748b" font-family="ui-monospace, Consolas, monospace" font-size="12">|</text>
  <text x="496" y="398" fill="#e2e8f0" font-family="ui-monospace, Consolas, monospace" font-size="12">TG1xx / TG2xx / TG3xx</text>
  <text x="688" y="398" fill="#64748b" font-family="ui-monospace, Consolas, monospace" font-size="12">|</text>
  <text x="706" y="398" fill="#34d399" font-family="ui-monospace, Consolas, monospace" font-size="12" font-weight="600">Exit codes: 0 / 1 / 2</text>
</svg>
"""


def _write_demo_gif(
    gif_path: Path,
    fail_rep: dict[str, Any],
    clean_rep: dict[str, Any],
    existing_out_exit: int,
) -> None:
    """Render a crisp 15-second terminal comparison GIF (1000x480, 12 frames = 15,000 ms)."""
    from PIL import Image, ImageDraw, ImageFont

    width, height = 1000, 480
    font_candidates = [
        "C:/Windows/Fonts/consola.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/System/Library/Fonts/Menlo.ttc",
    ]
    bold_candidates = [
        "C:/Windows/Fonts/consolab.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/System/Library/Fonts/Menlo.ttc",
    ]

    def load_font(paths: list[str], size: int) -> Any:
        for fp in paths:
            if Path(fp).exists():
                return ImageFont.truetype(fp, size)
        return ImageFont.load_default()

    font = load_font(font_candidates, 14)
    font_bold = load_font(bold_candidates, 14)
    font_title = load_font(bold_candidates, 14)
    font_small = load_font(font_candidates, 13)

    f_ms = fail_rep["elapsed_ms"]
    f_hits = fail_rep["summary"]["finding_count"]
    c_ms = clean_rep["elapsed_ms"]
    counts = fail_rep["summary"]["counts_by_rule"]

    c_bg = "#0b1020"
    c_chrome = "#111933"
    c_border = "#253252"
    c_text = "#e2e8f0"
    c_muted = "#94a3b8"
    c_cyan = "#38bdf8"
    c_green = "#34d399"
    c_red = "#f87171"
    c_amber = "#fbbf24"

    scene1_cmd: list[tuple[str, bool, str]] = [
        (c_cyan, True, "$ treeguard check <DEMO_REPO> --base main --all-local-branches --out ./rep"),
    ]
    scene1_body: list[tuple[str, bool, str]] = [
        (
            c_red,
            True,
            f"[FAIL] treeguard check ({f_ms:.1f} ms) | targets=4 | collisions=1 guardrails=2 | {f_hits}/{f_hits}",
        ),
        (c_red, True, f"  - TG101 [HIGH] x{counts.get('TG101', 0)}: auth/session.py:verify_token"),
        (c_muted, False, "      agent/auth-fix (worktree) & agent/session-timeout both edit verify_token"),
        (c_amber, False, f"  - TG201 [HIGH] x{counts.get('TG201', 0)}: .github/workflows/ci.yml continue-on-error: true"),
        (c_amber, False, f"  - TG203 [HIGH] x{counts.get('TG203', 0)}: pyproject.toml fail_under 85 -> 60"),
        (c_cyan, True, "  [ORDER] Recommended merge topology (TG3xx):"),
        (c_green, False, "    1. agent/docs-typo       (merge-first, guardrails=0, files=1)"),
        (c_green, False, "    2. agent/ui-badge        (merge-first, guardrails=0, files=1)"),
        (c_red, False, "    3. agent/auth-fix        (hold-guardrail-and-rebase, guardrails=1)"),
        (c_red, False, "    4. agent/session-timeout (hold-guardrail-and-rebase, guardrails=1)"),
        (c_red, True, "$ echo $?  -> 1  (Blocked colliding & greenwashed parallel agents!)"),
    ]

    scene2: list[tuple[str, bool, str]] = [
        (c_cyan, True, "$ treeguard check <CLEAN_REPO> --base main --all-local-branches"),
        (
            c_green,
            True,
            f"[PASS] treeguard check ({c_ms:.1f} ms) | targets=2 | collisions=0 guardrails=0 | 0/0",
        ),
        (c_text, False, "  [ORDER] 1. agent/docs-typo (merge-first)   2. agent/ui-badge (merge-first)"),
        (c_green, True, "$ echo $?  -> 0"),
        (c_muted, False, ""),
        (c_cyan, True, "$ treeguard check <CLEAN_REPO> --out ./existing-dir"),
        (c_amber, True, f"[UNABLE] E_OUTPUT_EXISTS: Refusing existing output path (exit {existing_out_exit})"),
        (c_muted, False, ""),
        (c_cyan, False, "Reports: report.json / report.md / zero-script CSP report.html"),
        (c_muted, False, "Complements testslop (test AST) & handoff-guard (exec handoffs) — 0 overlap"),
        (c_cyan, False, "Synthetic offline git fixtures | Pure Python 3.11+ stdlib | 0 deps"),
    ]

    # 12 frames totaling exactly 15,000 ms
    frame_specs: list[tuple[str, list[tuple[str, bool, str]], int, float]] = [
        ("1/2 Colliding Worktrees + CI", scene1_cmd, 700, 0.08),
        ("1/2 Colliding Worktrees + CI", scene1_cmd + scene1_body[:3], 1000, 0.18),
        ("1/2 Colliding Worktrees + CI", scene1_cmd + scene1_body[:5], 1200, 0.30),
        ("1/2 Colliding Worktrees + CI", scene1_cmd + scene1_body[:8], 1300, 0.42),
        ("1/2 Colliding Worktrees + CI", scene1_cmd + scene1_body, 2800, 0.56),
        ("2/2 Clean Pass + Safety Guard", scene2[:2], 900, 0.68),
        ("2/2 Clean Pass + Safety Guard", scene2[:4], 1100, 0.78),
        ("2/2 Clean Pass + Safety Guard", scene2[:6], 900, 0.84),
        ("2/2 Clean Pass + Safety Guard", scene2[:7], 1100, 0.90),
        ("2/2 Clean Pass + Safety Guard", scene2[:9], 1000, 0.94),
        ("2/2 Clean Pass + Safety Guard", scene2[:10], 1000, 0.97),
        ("2/2 Clean Pass + Safety Guard", scene2, 2000, 1.00),
    ]

    frames: list[Image.Image] = []
    durations: list[int] = []

    for stage_label, lines, duration_ms, progress in frame_specs:
        img = Image.new("RGB", (width, height), c_bg)
        draw = ImageDraw.Draw(img)

        draw.rounded_rectangle([(8, 8), (width - 9, height - 9)], radius=14, fill=c_bg, outline=c_border, width=2)
        draw.rounded_rectangle([(10, 10), (width - 11, 48)], radius=12, fill=c_chrome)
        draw.rectangle([(10, 34), (width - 11, 48)], fill=c_chrome)
        draw.line([(10, 48), (width - 11, 48)], fill=c_border, width=1)

        draw.ellipse([(26, 23), (38, 35)], fill="#ef4444")
        draw.ellipse([(46, 23), (58, 35)], fill="#f59e0b")
        draw.ellipse([(66, 23), (78, 35)], fill="#10b981")

        draw.text((96, 21), f"treeguard v{__version__} — Multi-Agent Pre-Merge Gate", fill=c_text, font=font_title)
        pill_w = 278
        draw.rounded_rectangle([(width - pill_w - 22, 17), (width - 22, 41)], radius=10, fill="#1e293b", outline="#334155")
        draw.text((width - pill_w - 10, 22), stage_label, fill=c_cyan, font=font_small)

        y = 66
        line_h = 29
        for color, is_bold, text in lines:
            fnt = font_bold if is_bold else font
            draw.text((28, y), text, fill=color, font=fnt)
            y += line_h

        bar_y = height - 28
        draw.rounded_rectangle([(28, bar_y), (width - 28, bar_y + 8)], radius=4, fill="#1e293b")
        fill_w = max(12, int((width - 56) * progress))
        bar_color = c_green if progress >= 0.72 else c_red
        draw.rounded_rectangle([(28, bar_y), (28 + fill_w, bar_y + 8)], radius=4, fill=bar_color)

        frames.append(img.convert("P", palette=Image.ADAPTIVE, colors=64))
        durations.append(duration_ms)

    gif_path.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        gif_path,
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    write_assets = "--write-assets" in args

    out_lines: list[str] = []

    def emit(line: str = "") -> None:
        out_lines.append(line)
        print(line)

    prev_cwd = Path.cwd()
    try:
        os.chdir(ROOT)
        emit("=== treeguard offline multi-agent pre-merge gate demo ===\n")

        with tempfile.TemporaryDirectory(prefix="treeguard_demo_") as tmp_str:
            tmp_root = Path(tmp_str)
            demo_repo, wt_auth = build_colliding_demo_repo(tmp_root)
            clean_repo = build_clean_demo_repo(tmp_root)
            report_dir = tmp_root / "treeguard-report"

            redact_map = [
                (str(report_dir), "<OUT_DIR>"),
                (str(wt_auth), "<DEMO_WORKTREE>"),
                (str(demo_repo), "<DEMO_REPO>"),
                (str(clean_repo), "<CLEAN_REPO>"),
                (str(tmp_root), "<TMP_ROOT>"),
            ]

            # 1. Real CLI run: colliding worktree + greenwashing -> exit 1 + create-only reports
            buf_json = io.StringIO()
            with contextlib.redirect_stdout(buf_json):
                fail_exit = cli_main(
                    [
                        "check",
                        str(demo_repo),
                        "--base",
                        "main",
                        "--all-local-branches",
                        "--format",
                        "json",
                        "--out",
                        str(report_dir),
                    ]
                )
            fail_rep = json.loads(buf_json.getvalue())
            assert fail_exit == 1 and fail_rep["exit_code"] == 1, f"Expected exit 1, got {fail_exit}"
            triggered_rules = set(fail_rep["summary"]["counts_by_rule"].keys())
            assert {"TG101", "TG201", "TG203"}.issubset(triggered_rules), f"Missing rules: {triggered_rules}"
            assert (report_dir / "report.json").is_file()
            assert (report_dir / "report.md").is_file()
            assert (report_dir / "report.html").is_file()

            buf_text = io.StringIO()
            with contextlib.redirect_stdout(buf_text):
                fail_text_exit = cli_main(
                    ["check", str(demo_repo), "--base", "main", "--all-local-branches"]
                )
            assert fail_text_exit == 1
            emit("$ treeguard check <DEMO_REPO> --base main --all-local-branches --out <OUT_DIR>")
            emit(_sanitize(buf_text.getvalue().rstrip(), redact_map))
            emit("  [REPORT] Created report.json, report.md, report.html (zero-script CSP HTML)\n")

            # 2. Real CLI run: clean disjoint repo -> exit 0
            buf_clean_json = io.StringIO()
            with contextlib.redirect_stdout(buf_clean_json):
                clean_exit = cli_main(
                    ["check", str(clean_repo), "--base", "main", "--all-local-branches", "--format", "json"]
                )
            clean_rep = json.loads(buf_clean_json.getvalue())
            assert clean_exit == 0 and clean_rep["summary"]["finding_count"] == 0

            buf_clean_text = io.StringIO()
            with contextlib.redirect_stdout(buf_clean_text):
                clean_text_exit = cli_main(
                    ["check", str(clean_repo), "--base", "main", "--all-local-branches"]
                )
            assert clean_text_exit == 0
            emit("$ treeguard check <CLEAN_REPO> --base main --all-local-branches")
            emit(_sanitize(buf_clean_text.getvalue().rstrip(), redact_map) + "\n")

            # 3. Create-only guard: existing --out refuses with exit 2
            buf_err = io.StringIO()
            with contextlib.redirect_stderr(buf_err):
                existing_out_exit = cli_main(
                    ["check", str(clean_repo), "--base", "main", "--out", str(report_dir)]
                )
            assert existing_out_exit == 2, f"Expected exit 2, got {existing_out_exit}"
            emit("$ treeguard check <CLEAN_REPO> --base main --out <OUT_DIR>")
            emit(_sanitize(buf_err.getvalue().rstrip(), redact_map))

        total_ms = fail_rep["elapsed_ms"] + clean_rep["elapsed_ms"]
        emit(
            f"\nTotal offline check time: {total_ms:.2f} ms "
            "(synthetic temporary git fixtures, zero LLM calls, zero network calls)"
        )
    finally:
        os.chdir(prev_cwd)

    if write_assets:
        assets_dir = ROOT / "docs" / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        (assets_dir / "treeguard-demo-transcript.txt").write_text(
            "\n".join(out_lines) + "\n", encoding="utf-8", newline="\n"
        )
        (assets_dir / "treeguard-demo.svg").write_text(
            _build_svg(fail_rep, clean_rep), encoding="utf-8", newline="\n"
        )
        _write_demo_gif(assets_dir / "treeguard-demo.gif", fail_rep, clean_rep, existing_out_exit)
        print(f"\n[ASSETS] Refreshed transcript, SVG, and GIF in {assets_dir.as_posix()}/")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
