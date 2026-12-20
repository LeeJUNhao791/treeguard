"""Tests for TG1xx cross-worktree and multi-branch collision rules."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from helpers import git_run, init_git_repo, write_text
from treeguard.scanner import check_repo


class CollisionTests(unittest.TestCase):
    def test_tg101_python_symbol_collision_with_real_worktree(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_sym_") as tmp:
            root = Path(tmp)
            repo = init_git_repo(root / "repo")
            wt = root / "wt-b"
            write_text(
                repo / "auth" / "session.py",
                "def verify_token(tok):\n"
                "    return bool(tok)\n\n"
                "def logout(sid):\n"
                "    return sid\n",
            )
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "base")

            git_run(repo, "checkout", "-b", "agent/a", "main")
            write_text(
                repo / "auth" / "session.py",
                "def verify_token(tok):\n"
                "    return tok.startswith('a:')\n\n"
                "def logout(sid):\n"
                "    return sid\n",
            )
            git_run(repo, "add", "auth/session.py")
            git_run(repo, "commit", "-m", "agent a edits verify_token")
            git_run(repo, "checkout", "main")

            git_run(repo, "worktree", "add", "-b", "agent/b", str(wt), "main")
            write_text(
                wt / "auth" / "session.py",
                "def verify_token(tok):\n"
                "    return len(tok) > 5\n\n"
                "def logout(sid):\n"
                "    return sid\n",
            )
            git_run(wt, "add", "auth/session.py")
            git_run(wt, "commit", "-m", "agent b edits verify_token")

            rep = check_repo(repo, base="main", branches=["agent/a"], fail_on="medium")
            self.assertEqual(rep["exit_code"], 1)
            tg101 = [f for f in rep["findings"] if f["rule_id"] == "TG101"]
            self.assertEqual(len(tg101), 1)
            self.assertEqual(tg101[0]["severity"], "high")
            self.assertEqual(tg101[0]["location"], "auth/session.py:verify_token")
            self.assertEqual(tg101[0]["branches"], ["agent/a", "agent/b"])
            # Should not duplicate TG102 for the same pair already covered by TG101
            self.assertFalse(any(f["rule_id"] == "TG102" for f in rep["findings"]))

    def test_tg101_config_key_collision_json_and_yaml(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_cfg_") as tmp:
            repo = init_git_repo(Path(tmp) / "repo")
            write_text(
                repo / "tsconfig.json",
                '{\n  "compilerOptions": {\n    "strict": true,\n    "target": "ES2022"\n  }\n}\n',
            )
            write_text(
                repo / ".github" / "workflows" / "ci.yml",
                "name: CI\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - name: Run tests\n        run: pytest\n",
            )
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "base")

            git_run(repo, "checkout", "-b", "branch/one", "main")
            write_text(
                repo / "tsconfig.json",
                '{\n  "compilerOptions": {\n    "strict": true,\n    "target": "ES2021"\n  }\n}\n',
            )
            write_text(
                repo / ".github" / "workflows" / "ci.yml",
                "name: CI\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - name: Run tests\n        run: pytest -q\n",
            )
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "one")

            git_run(repo, "checkout", "-b", "branch/two", "main")
            write_text(
                repo / "tsconfig.json",
                '{\n  "compilerOptions": {\n    "strict": true,\n    "target": "ES2023"\n  }\n}\n',
            )
            write_text(
                repo / ".github" / "workflows" / "ci.yml",
                "name: CI\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - name: Run tests\n        run: pytest -vv\n",
            )
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "two")
            git_run(repo, "checkout", "main")

            rep = check_repo(repo, base="main", branches=["branch/one", "branch/two"])
            locs = {f["location"] for f in rep["findings"] if f["rule_id"] == "TG101"}
            self.assertIn("tsconfig.json:compilerOptions.target", locs)
            self.assertIn(".github/workflows/ci.yml:jobs.test.steps.run-tests", locs)

    def test_tg102_disjoint_symbols_same_file(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_disjoint_") as tmp:
            repo = init_git_repo(Path(tmp) / "repo")
            write_text(
                repo / "service.py",
                "def alpha(x):\n    return x + 1\n\n\ndef beta(y):\n    return y + 2\n",
            )
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "base")

            git_run(repo, "checkout", "-b", "agent/alpha", "main")
            write_text(
                repo / "service.py",
                "def alpha(x):\n    return x + 10\n\n\ndef beta(y):\n    return y + 2\n",
            )
            git_run(repo, "add", "service.py")
            git_run(repo, "commit", "-m", "alpha")

            git_run(repo, "checkout", "-b", "agent/beta", "main")
            write_text(
                repo / "service.py",
                "def alpha(x):\n    return x + 1\n\n\ndef beta(y):\n    return y + 20\n",
            )
            git_run(repo, "add", "service.py")
            git_run(repo, "commit", "-m", "beta")
            git_run(repo, "checkout", "main")

            rep = check_repo(repo, base="main", branches=["agent/alpha", "agent/beta"], fail_on="medium")
            self.assertEqual(rep["exit_code"], 1)
            self.assertEqual(rep["summary"]["counts_by_rule"], {"TG102": 1})
            self.assertEqual(rep["findings"][0]["severity"], "medium")

            rep_high = check_repo(repo, base="main", branches=["agent/alpha", "agent/beta"], fail_on="high")
            self.assertEqual(rep_high["exit_code"], 0)
            self.assertEqual(rep_high["summary"]["blocking_count"], 0)

    def test_tg103_rename_and_delete_conflicts_upgraded_high(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_rndel_") as tmp:
            repo = init_git_repo(Path(tmp) / "repo")
            write_text(repo / "legacy.py", "def old_fn():\n    return 1\n")
            write_text(repo / "obsolete.py", "def gone():\n    return 2\n")
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "base")

            git_run(repo, "checkout", "-b", "agent/move-drop", "main")
            git_run(repo, "mv", "legacy.py", "modern.py")
            git_run(repo, "rm", "obsolete.py")
            git_run(repo, "commit", "-m", "rename and delete")

            git_run(repo, "checkout", "-b", "agent/edit-both", "main")
            write_text(repo / "legacy.py", "def old_fn():\n    return 99\n")
            write_text(repo / "obsolete.py", "def gone():\n    return 100\n")
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "modify both")
            git_run(repo, "checkout", "main")

            rep = check_repo(repo, base="main", branches=["agent/move-drop", "agent/edit-both"])
            tg103 = [f for f in rep["findings"] if f["rule_id"] == "TG103"]
            self.assertEqual(len(tg103), 2)
            for item in tg103:
                self.assertEqual(item["severity"], "high")
                self.assertIn("upgraded", item["detail"])

    def test_dirty_worktree_uncommitted_collision_detected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_dirty_") as tmp:
            root = Path(tmp)
            repo = init_git_repo(root / "repo")
            wt = root / "wt-dirty"
            write_text(repo / "app.py", "def compute(n):\n    return n * 2\n")
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "base")

            git_run(repo, "checkout", "-b", "agent/committed", "main")
            write_text(repo / "app.py", "def compute(n):\n    return n * 3\n")
            git_run(repo, "add", "app.py")
            git_run(repo, "commit", "-m", "committed edit")
            git_run(repo, "checkout", "main")

            git_run(repo, "worktree", "add", "-b", "agent/dirty", str(wt), "main")
            write_text(wt / "app.py", "def compute(n):\n    return n * 4\n")

            rep = check_repo(repo, base="main", branches=["agent/committed"])
            self.assertEqual(rep["exit_code"], 1)
            tg101 = [f for f in rep["findings"] if f["rule_id"] == "TG101"]
            self.assertEqual(len(tg101), 1)
            self.assertEqual(tg101[0]["location"], "app.py:compute")
            self.assertTrue(any(t["name"] == "agent/dirty" and t["is_dirty"] for t in rep["targets"]))

    def test_clean_disjoint_branches_pass_zero(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_clean_") as tmp:
            repo = init_git_repo(Path(tmp) / "repo")
            write_text(repo / "docs.md", "hello\n")
            write_text(repo / "util.py", "def helper():\n    return 1\n")
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "base")

            git_run(repo, "checkout", "-b", "agent/docs", "main")
            write_text(repo / "docs.md", "hello world\n")
            git_run(repo, "add", "docs.md")
            git_run(repo, "commit", "-m", "docs")

            git_run(repo, "checkout", "-b", "agent/util", "main")
            write_text(repo / "util.py", "def helper():\n    return 2\n")
            git_run(repo, "add", "util.py")
            git_run(repo, "commit", "-m", "util")
            git_run(repo, "checkout", "main")

            rep = check_repo(repo, base="main", all_local_branches=True)
            self.assertEqual(rep["exit_code"], 0)
            self.assertEqual(rep["summary"]["finding_count"], 0)


if __name__ == "__main__":
    unittest.main()
