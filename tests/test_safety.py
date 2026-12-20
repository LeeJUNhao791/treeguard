"""Tests for fail-closed safety guards, redaction, and bounded limits."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from helpers import git_run, init_git_repo, write_text
from treeguard.errors import UnableError
from treeguard.safety import (
    create_output_dir,
    redact_host_paths,
    reject_path_traversal,
    scrub_secrets,
    validate_git_ref,
)
from treeguard.scanner import check_repo


class SafetyTests(unittest.TestCase):
    def test_redact_host_paths_all_os_shapes(self) -> None:
        samples = [
            "C:\\Users\\bob\\repo\\a.py",
            "D:/Users/bob/repo/a.py",
            "/Users/bob/repo/a.py",
            "/home/bob/repo/a.py",
        ]
        for s in samples:
            out = redact_host_paths(s)
            self.assertNotIn("bob", out)
            self.assertIn("<USER_HOME>", out)

    def test_scrub_secrets_prefixes(self) -> None:
        tokens = [
            "sk-" + "1234567890abcdef",
            "ghp_" + "1234567890abcdef",
            "github_pat_" + "1234567890_abcdef",
            "AKIA" + "IOSFODNN7EXAMPLE",
            "AIza" + "SyFakeExampleKey123",
            "xoxb-" + "123456-abcdef",
        ]
        for tok in tokens:
            out = scrub_secrets(f"token={tok}")
            self.assertNotIn(tok, out)
            self.assertIn("<REDACTED_SECRET>", out)

    def test_reject_path_traversal_and_bad_refs(self) -> None:
        with self.assertRaises(UnableError) as ctx:
            reject_path_traversal("../escape")
        self.assertEqual(ctx.exception.code, "E_PATH_TRAVERSAL")

        for bad in ("", "--upload-pack=evil", "main..dev", "HEAD@{0}", "bad ref", "a\x00b"):
            with self.assertRaises(UnableError):
                validate_git_ref(bad)

        self.assertEqual(validate_git_ref("agent/auth-fix"), "agent/auth-fix")
        self.assertEqual(validate_git_ref("v0.1.0-preview.1"), "v0.1.0-preview.1")

    def test_create_output_dir_refuses_empty_and_nonempty_existing(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_out_") as tmp:
            existing_empty = Path(tmp) / "empty"
            existing_empty.mkdir()
            with self.assertRaises(UnableError) as ctx:
                create_output_dir(existing_empty)
            self.assertEqual(ctx.exception.code, "E_OUTPUT_EXISTS")

    def test_max_file_bytes_and_max_files_bounds(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_bounds_") as tmp:
            repo = init_git_repo(Path(tmp) / "repo")
            write_text(repo / "a.py", "def a():\n    return 1\n")
            write_text(repo / "b.py", "def b():\n    return 2\n")
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "base")

            git_run(repo, "checkout", "-b", "agent/big", "main")
            write_text(repo / "a.py", "def a():\n    return '" + ("x" * 200) + "'\n")
            write_text(repo / "b.py", "def b():\n    return 99\n")
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "big")
            git_run(repo, "checkout", "main")

            with self.assertRaises(UnableError) as ctx1:
                check_repo(repo, base="main", branches=["agent/big"], max_file_bytes=50)
            self.assertEqual(ctx1.exception.code, "E_FILE_TOO_LARGE")

            with self.assertRaises(UnableError) as ctx2:
                check_repo(repo, base="main", branches=["agent/big"], max_files=1)
            self.assertEqual(ctx2.exception.code, "E_TOO_MANY_FILES")


if __name__ == "__main__":
    unittest.main()
