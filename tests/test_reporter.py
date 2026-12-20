"""Tests for report generation, CSP hardening, XSS escaping, and redaction."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from treeguard.errors import UnableError
from treeguard.reporter import CSP_POLICY, render_report_html, render_report_json, render_report_markdown, write_report_bundle


class ReporterTests(unittest.TestCase):
    def _sample_report(self) -> dict:
        fake_user = "C:\\Users\\alice\\secret-proj"
        fake_tok = "ghp_" + "AbCdEf1234567890"
        return {
            "treeguard_version": "0.1.0-preview.1",
            "repo": fake_user,
            "base": "main",
            "base_sha": "abcdef123456",
            "fail_on": "medium",
            "status": "fail",
            "exit_code": 1,
            "scope_status": "checked",
            "scope_note": f"Checked inside {fake_user}",
            "elapsed_ms": 12.34,
            "summary": {
                "target_count": 2,
                "collision_count": 1,
                "guardrail_count": 0,
                "finding_count": 1,
                "blocking_count": 1,
                "counts_by_rule": {"TG101": 1},
                "counts_by_severity": {"high": 1},
                "binary_files_skipped": 0,
                "total_changed_files": 2,
                "total_touched_symbols": 2,
            },
            "targets": [
                {
                    "name": "<img src=x onerror=alert(1)>",
                    "source": "branch",
                    "head_sha": "111111111111",
                    "merge_base_sha": "abcdef123456",
                    "is_dirty": False,
                    "worktree_path": f"{fake_user}/wt",
                    "changed_files": 1,
                    "touched_symbols": 1,
                    "binary_files_skipped": 0,
                }
            ],
            "findings": [
                {
                    "rule_id": "TG101",
                    "rule_name": "symbol-collision",
                    "family": "TG1xx",
                    "severity": "high",
                    "confidence": "high",
                    "blocking": True,
                    "location": f"auth/{fake_tok}.py:verify",
                    "branches": ["agent/<script>alert(1)</script>", "agent/b"],
                    "message": f"Collision with token {fake_tok} and <script>evil()</script>",
                    "snippet": "+ <script>alert(2)</script>",
                    "detail": f"path={fake_user}/auth.py",
                    "remediation": "Rebase safely.",
                }
            ],
            "conflict_graph": [],
            "merge_order": [
                {
                    "rule_id": "TG301",
                    "rank": 1,
                    "branch": "agent/<b>bold</b>",
                    "source": "branch",
                    "action": "merge-with-review",
                    "conflicts_with": ["agent/b"],
                    "rebase_after": [],
                    "symbol_collisions": 1,
                    "rename_delete_collisions": 0,
                    "file_collisions": 0,
                    "guardrail_hits": 0,
                    "changed_files": 1,
                    "rationale": "Test <script>bad()</script>",
                }
            ],
            "complementarity": {
                "testslop": "Single-file Python test AST checks.",
                "handoff-guard": "Host exec handoffs.",
            },
        }

    def test_csp_escaping_and_redaction_in_all_formats(self) -> None:
        rep = self._sample_report()
        j_txt = render_report_json(rep)
        md_txt = render_report_markdown(rep)
        h_txt = render_report_html(rep)

        fake_tok = "ghp_" + "AbCdEf1234567890"
        for out in (j_txt, md_txt, h_txt):
            self.assertNotIn("alice", out)
            self.assertNotIn(fake_tok, out)
            self.assertIn("<USER_HOME>", out.replace("&lt;USER_HOME&gt;", "<USER_HOME>"))
            self.assertIn("<REDACTED_SECRET>", out.replace("&lt;REDACTED_SECRET&gt;", "<REDACTED_SECRET>"))

        json.loads(j_txt)
        self.assertIn(CSP_POLICY, h_txt)
        self.assertIn("default-src 'none'; style-src 'unsafe-inline';", h_txt)
        self.assertNotIn("<script", h_txt.lower())
        self.assertNotIn("<img", h_txt.lower())
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", h_txt)

    def test_write_report_bundle_create_only_refuses_overwrite(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_rep_") as tmp:
            out_dir = Path(tmp) / "bundle"
            written = write_report_bundle(self._sample_report(), out_dir)
            self.assertTrue((out_dir / "report.json").is_file())
            self.assertTrue((out_dir / "report.md").is_file())
            self.assertTrue((out_dir / "report.html").is_file())
            self.assertIn("report_html", written)

            with self.assertRaises(UnableError) as ctx:
                write_report_bundle(self._sample_report(), out_dir)
            self.assertEqual(ctx.exception.code, "E_OUTPUT_EXISTS")
            self.assertEqual(ctx.exception.exit_code, 2)


if __name__ == "__main__":
    unittest.main()
