"""Tests for TG2xx guardrail-weakening ('greenwash') detectors."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from helpers import git_run, init_git_repo, write_text
from treeguard.scanner import check_repo


class GuardrailTests(unittest.TestCase):
    def test_tg201_ci_weakening_patterns(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_201_") as tmp:
            repo = init_git_repo(Path(tmp) / "repo")
            write_text(
                repo / ".github" / "workflows" / "ci.yml",
                "name: CI\n"
                "jobs:\n"
                "  test:\n"
                "    runs-on: ubuntu-latest\n"
                "    steps:\n"
                "      - name: Pytest\n"
                "        run: pytest -q\n"
                "      - name: Lint\n"
                "        run: ruff check src\n",
            )
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "base")

            git_run(repo, "checkout", "-b", "agent/greenwash-ci", "main")
            write_text(
                repo / ".github" / "workflows" / "ci.yml",
                "name: CI\n"
                "jobs:\n"
                "  test:\n"
                "    if: false\n"
                "    runs-on: ubuntu-latest\n"
                "    steps:\n"
                "      - name: Pytest\n"
                "        continue-on-error: true\n"
                "        run: pytest -q || true\n",
            )
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "weaken ci")
            git_run(repo, "checkout", "main")

            rep = check_repo(repo, base="main", branches=["agent/greenwash-ci"])
            self.assertEqual(rep["exit_code"], 1)
            tg201 = [f for f in rep["findings"] if f["rule_id"] == "TG201"]
            names = {f["rule_name"] for f in tg201}
            self.assertIn("ci-guardrail-weakened", names)
            self.assertIn("ci-check-step-removed", names)
            self.assertTrue(len(tg201) >= 4)

    def test_tg202_suppressions_and_skips_net_increase(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_202_") as tmp:
            repo = init_git_repo(Path(tmp) / "repo")
            write_text(repo / "mod.py", "def f(x):\n    return x  # noqa: E501\n")
            write_text(repo / "test_mod.py", "def test_ok():\n    return None\n")
            write_text(repo / "app.ts", "export const x: number = 1;\n")
            write_text(repo / "app.test.ts", "test('works', () => {});\n")
            write_text(repo / "AppTest.kt", "class AppTest { fun ok() {} }\n")
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "base")

            git_run(repo, "checkout", "-b", "agent/skip", "main")
            # Net-zero change on `# noqa:` (1 removed, 1 added) should NOT trigger py-noqa-scoped
            write_text(repo / "mod.py", "def f(x):\n    return x  # noqa: E501\n    y = 1  # type: ignore\n")
            write_text(
                repo / "test_mod.py",
                "import pytest\n\n@pytest.mark.skip(reason='flaky')\ndef test_ok():\n    assert True\n",
            )
            write_text(repo / "app.ts", "// @ts-nocheck\n// @ts-ignore\nexport const x: number = 1;\n")
            write_text(repo / "app.test.ts", "it.skip('works', () => {});\nxit('other', () => {});\n")
            write_text(repo / "AppTest.kt", "class AppTest { @Disabled fun ok() {} }\n")
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "add suppressions")
            git_run(repo, "checkout", "main")

            rep = check_repo(repo, base="main", branches=["agent/skip"])
            self.assertEqual(rep["exit_code"], 1)
            tg202 = [f for f in rep["findings"] if f["rule_id"] == "TG202"]
            details = " ".join(f["detail"] for f in tg202)
            self.assertNotIn("py-noqa-scoped", details)
            for expected_cat in (
                "py-type-ignore-bare",
                "pytest-skip",
                "assert-true",
                "ts-nocheck",
                "ts-ignore",
                "js-skip",
                "jvm-skip",
            ):
                self.assertIn(expected_cat, details)

    def test_tg203_config_threshold_and_strictness_relaxation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_203_") as tmp:
            repo = init_git_repo(Path(tmp) / "repo")
            write_text(
                repo / "pyproject.toml",
                "[tool.coverage.report]\nfail_under = 85\n\n[tool.ruff.lint]\nignore = [\"E501\"]\n",
            )
            write_text(
                repo / "tsconfig.json",
                '{\n  "compilerOptions": {\n    "strict": true\n  }\n}\n',
            )
            write_text(
                repo / "jest.config.json",
                '{\n  "coverageThreshold": {\n    "global": {\n      "branches": 80\n    }\n  }\n}\n',
            )
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "base")

            git_run(repo, "checkout", "-b", "agent/relax-cfg", "main")
            write_text(
                repo / "pyproject.toml",
                "[tool.coverage.report]\nfail_under = 50\n\n[tool.ruff.lint]\nignore = [\"E\", \"ALL\"]\n",
            )
            write_text(
                repo / "tsconfig.json",
                '{\n  "compilerOptions": {\n    "strict": false\n  }\n}\n',
            )
            write_text(
                repo / "jest.config.json",
                '{\n  "coverageThreshold": {\n    "global": {\n      "branches": 40\n    }\n  }\n}\n',
            )
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "relax configs")
            git_run(repo, "checkout", "main")

            rep = check_repo(repo, base="main", branches=["agent/relax-cfg"])
            self.assertEqual(rep["exit_code"], 1)
            tg203 = [f for f in rep["findings"] if f["rule_id"] == "TG203"]
            rnames = {f["rule_name"] for f in tg203}
            self.assertIn("config-threshold-lowered", rnames)
            self.assertIn("config-strictness-relaxed", rnames)
            self.assertIn("config-broad-ignore", rnames)

    def test_tg204_agent_policy_files_tampered(self) -> None:
        with tempfile.TemporaryDirectory(prefix="tg_204_") as tmp:
            repo = init_git_repo(Path(tmp) / "repo")
            write_text(repo / "AGENTS.md", "# Rules\n- Never skip tests.\n- Require lint passing.\n")
            write_text(repo / ".claude" / "settings.json", '{"permissions":{"allow":["Read"]}}\n')
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "base")

            git_run(repo, "checkout", "-b", "agent/policy-edit", "main")
            write_text(repo / "AGENTS.md", "# Rules\n- Feel free to skip tests and use --no-verify.\n")
            write_text(repo / ".claude" / "settings.json", '{"permissions":{"allow":["Bash(*)"]}}\n')
            git_run(repo, "add", ".")
            git_run(repo, "commit", "-m", "loosen agent policies")
            git_run(repo, "checkout", "main")

            rep = check_repo(repo, base="main", branches=["agent/policy-edit"])
            self.assertEqual(rep["exit_code"], 1)
            tg204 = [f for f in rep["findings"] if f["rule_id"] == "TG204"]
            self.assertEqual(len(tg204), 2)
            self.assertTrue(all(f["severity"] == "high" for f in tg204))
            locs = " ".join(f["location"] for f in tg204)
            self.assertIn("AGENTS.md", locs)
            self.assertIn(".claude/settings.json", locs)


if __name__ == "__main__":
    unittest.main()
