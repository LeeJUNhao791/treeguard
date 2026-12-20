"""Tests for TG3xx deterministic merge topology ordering."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from helpers import git_run, init_git_repo, write_text
from treeguard.scanner import check_repo


class TopologyTests(unittest.TestCase):
    def test_clean_branches_ordered_before_colliding_and_guardrailed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_topo_") as tmp:
            repo = init_git_repo(Path(tmp) / "repo")
            write_text(repo / "core.py", "def handle():\n    return 1\n")
            write_text(repo / "README.md", "init\n")
            write_text(repo / "ui.py", "def badge():\n    return 'x'\n")
            write_text(repo / ".github" / "workflows" / "ci.yml", "jobs:\n  test:\n    steps:\n      - run: pytest\n")
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "base")

            # Clean docs branch
            git_run(repo, "checkout", "-b", "agent/docs", "main")
            write_text(repo / "README.md", "updated\n")
            git_run(repo, "add", "README.md")
            git_run(repo, "commit", "-m", "docs")

            # Clean UI branch
            git_run(repo, "checkout", "-b", "agent/ui", "main")
            write_text(repo / "ui.py", "def badge():\n    return 'y'\n")
            git_run(repo, "add", "ui.py")
            git_run(repo, "commit", "-m", "ui")

            # Colliding clean branch
            git_run(repo, "checkout", "-b", "agent/core-clean", "main")
            write_text(repo / "core.py", "def handle():\n    return 2\n")
            git_run(repo, "add", "core.py")
            git_run(repo, "commit", "-m", "core clean")

            # Colliding + greenwashed branch
            git_run(repo, "checkout", "-b", "agent/core-greenwash", "main")
            write_text(repo / "core.py", "def handle():\n    return 3\n")
            write_text(
                repo / ".github" / "workflows" / "ci.yml",
                "jobs:\n  test:\n    steps:\n      - continue-on-error: true\n        run: pytest\n",
            )
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "core greenwash")
            git_run(repo, "checkout", "main")

            rep = check_repo(repo, base="main", all_local_branches=True)
            order = [item["branch"] for item in rep["merge_order"]]
            self.assertEqual(order, ["agent/docs", "agent/ui", "agent/core-clean", "agent/core-greenwash"])
            self.assertEqual(rep["merge_order"][0]["action"], "merge-first")
            self.assertEqual(rep["merge_order"][2]["action"], "merge-with-review")
            self.assertEqual(rep["merge_order"][3]["action"], "hold-guardrail-and-rebase")
            self.assertEqual(rep["merge_order"][3]["rebase_after"], ["agent/core-clean"])
            self.assertTrue(len(rep["conflict_graph"]) == 1)

            # Determinism check
            rep2 = check_repo(repo, base="main", all_local_branches=True)
            self.assertEqual(rep["merge_order"], rep2["merge_order"])
            self.assertEqual(rep["conflict_graph"], rep2["conflict_graph"])


if __name__ == "__main__":
    unittest.main()
