"""End-to-end CLI contract tests for treeguard (exit codes 0 / 1 / 2)."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from helpers import git_run, init_git_repo, write_text
from treeguard.cli import main as cli_main


class CliTests(unittest.TestCase):
    def test_version_flag(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli_main(["--version"])
        self.assertEqual(rc, 0)
        self.assertEqual(buf.getvalue().strip(), "treeguard 0.1.0-preview.1")

    def test_exit_codes_0_1_2_and_json_contract(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_cli_") as tmp:
            root = Path(tmp)
            repo = init_git_repo(root / "repo")
            write_text(repo / "svc.py", "def run():\n    return 1\n")
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "base")

            # Clean repo with no non-base branches -> exit 0
            out_ok = io.StringIO()
            with contextlib.redirect_stdout(out_ok):
                rc0 = cli_main(["check", str(repo), "--base", "main", "--format", "json"])
            self.assertEqual(rc0, 0)
            payload0 = json.loads(out_ok.getvalue())
            self.assertEqual(payload0["scope_status"], "no_active_branches")

            # Add two colliding branches
            git_run(repo, "checkout", "-b", "agent/x", "main")
            write_text(repo / "svc.py", "def run():\n    return 2\n")
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "x")

            git_run(repo, "checkout", "-b", "agent/y", "main")
            write_text(repo / "svc.py", "def run():\n    return 3\n")
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "y")
            git_run(repo, "checkout", "main")

            out_dir = root / "report"
            out_fail = io.StringIO()
            with contextlib.redirect_stdout(out_fail):
                rc1 = cli_main(
                    [
                        "check",
                        str(repo),
                        "--base",
                        "main",
                        "--branches",
                        "agent/x,agent/y",
                        "--no-worktrees",
                        "--format",
                        "json",
                        "--out",
                        str(out_dir),
                    ]
                )
            self.assertEqual(rc1, 1)
            payload1 = json.loads(out_fail.getvalue())
            self.assertEqual(payload1["status"], "fail")
            self.assertEqual(payload1["summary"]["counts_by_rule"]["TG101"], 1)
            self.assertTrue((out_dir / "report.html").is_file())

            # Reusing existing --out -> exit 2 (JSON error on stdout)
            out_e2 = io.StringIO()
            with contextlib.redirect_stdout(out_e2):
                rc2 = cli_main(
                    ["check", str(repo), "--base", "main", "--format", "json", "--out", str(out_dir)]
                )
            self.assertEqual(rc2, 2)
            payload2 = json.loads(out_e2.getvalue())
            self.assertEqual(payload2["error"]["code"], "E_OUTPUT_EXISTS")

            # Non-git directory -> exit 2
            plain = root / "not-git"
            plain.mkdir()
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc_ng = cli_main(["check", str(plain)])
            self.assertEqual(rc_ng, 2)
            self.assertIn("E_NOT_A_GIT_REPO", err_buf.getvalue())

            # Missing branch -> exit 2
            err_buf2 = io.StringIO()
            with contextlib.redirect_stderr(err_buf2):
                rc_nb = cli_main(["check", str(repo), "--base", "does-not-exist"])
            self.assertEqual(rc_nb, 2)
            self.assertIn("E_REF_NOT_FOUND", err_buf2.getvalue())

            # Invalid CLI flag -> exit 2
            err_buf3 = io.StringIO()
            with contextlib.redirect_stderr(err_buf3):
                rc_bad = cli_main(["check", str(repo), "--bogus-flag"])
            self.assertEqual(rc_bad, 2)


if __name__ == "__main__":
    unittest.main()
