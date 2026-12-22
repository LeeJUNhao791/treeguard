# treeguard

[![CI](https://github.com/LeeJUNhao791/treeguard/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/LeeJUNhao791/treeguard/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/LeeJUNhao791/treeguard)](https://github.com/LeeJUNhao791/treeguard/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English](README.md) | **简体中文**

**面向并行 AI 编程智能体的离线确定性合入前门禁：检出跨 worktree/多分支符号级冲突（`TG1xx`）、`git diff` 中静默削弱 CI/lint/测试/智能体规则的“假绿”行为（`TG2xx`），并输出低冲突合入拓扑顺序建议（`TG3xx`）——零依赖、零 LLM 调用。**

> 发布至 PyPI 后可直接安装 `v0.1.0`（`pip install treeguard` / `uvx treeguard`），也可在全新虚拟环境中从源码安装（`pip install .`）。GitHub 标签 `v0.1.0` 与 `pyproject.toml` 中的 `0.1.0` 一致；`treeguard --version` 输出 `treeguard 0.1.0`。

*纯 Python 3.11+ 标准库 &middot; 零第三方运行时依赖 &middot; 只读 `git` 执行（`GIT_OPTIONAL_LOCKS=0`）&middot; 跨平台（Linux / macOS / Windows）*

[离线演示输出](docs/assets/treeguard-demo-transcript.txt) &middot; [合成样例生成脚本](examples/build_fixtures.py) — *15 秒终端 GIF 与概览 SVG 均由临时目录中生成的合成 git 样例的真实离线 CLI 运行结果渲染（仓库内不提交任何嵌套 `.git/`），并非真实业务仓库录屏。*

![treeguard 15 秒离线多智能体合入前门禁演示](docs/assets/treeguard-demo.gif)

![treeguard 捕获并行 worktree 符号冲突与 CI 假绿 vs 干净不相交分支对比](docs/assets/treeguard-demo.svg)

---

## 为什么需要 `treeguard`？

当多个 AI 编程智能体在并行 `git worktree` 或特性分支中同时开发时，两类高风险问题经常绕过单分支检查：

1. **跨分支静默语义冲突** — 两个智能体同时修改同一个函数（如 `auth/session.py:verify_token`）、同一个 JSON/YAML 配置键或工作流步骤；或者一个分支重命名/删除了另一个分支正在修改的文件。
2. **`git diff` 中的护栏削弱（“假绿” / greenwashing）** — 智能体通过添加 `continue-on-error: true`、`|| true`、`--no-verify`、`# type: ignore`、`# noqa`、`@ts-nocheck`、`@pytest.mark.skip`，降低 `fail_under` 覆盖率阈值，把 `"strict": true` 改为 `false`，或者篡改 `AGENTS.md` / `.claude/settings.json` 来强行让检查变绿。

`treeguard` 仅使用 Python 标准库和只读 `git` 对活跃 worktree 与分支执行确定性检查：

- **`TG1xx` 跨 worktree/分支冲突预检** — 基于 `--base` merge-base 计算 diff 行区间，Python 使用标准库 `ast`，JS/TS/Kotlin/Java/Go/Rust 使用安全声明扫描器，JSON/YAML/TOML/INI 提取配置与工作流键路径。
- **`TG2xx` 护栏削弱检测** — 仅检查新增与删除的 diff 行（不对历史存量代码告警），检出 CI 削弱、抑制/跳过指令净增加、配置阈值/严格度放宽及智能体策略文件篡改。
- **`TG3xx` 合入拓扑排序建议** — 基于 `TG1xx` 边构建加权冲突图，确定性推荐先合入零冲突零护栏命中的分支，并将冲突或削弱护栏的分支滞后待审与变基。

---

## 15 秒快速上手

### 从 PyPI 安装（发布后可用）

```bash
# 安装到虚拟环境，或通过 uvx 临时运行
pip install treeguard
uvx treeguard --version
```

### 免安装直接运行

```bash
PYTHONPATH=src python -B -m treeguard --version
python -B examples/run_demo.py
```

### 源码 / 可编辑安装

```bash
python -m pip install --no-deps -e .
treeguard --version
```

### 核心工作流示例

```bash
# 1. 相对 main 检查活跃 worktree 与全部本地分支，并生成只创建报告包
treeguard check . --base main --all-local-branches --out ./treeguard-report

# 2. 显式指定一对分支以 JSON 输出（忽略 worktree）
treeguard check /path/to/repo --base main --branches agent/auth-fix,agent/session-timeout --no-worktrees --format json

# 3. 仅在 high 级别问题时返回退出码 1
treeguard check . --base main --fail-on high
```

---

## 确定性检测规则表（`TG101`–`TG301`）

| 规则编号 | 规则族 | 严重级别 | 置信度 | 检测内容 |
| :---: | :---: | :---: | :---: | :--- |
| `TG101` | `TG1xx` | high | high / medium | 两个及以上 worktree/分支修改**同一符号**（Python `ast` 的 `def`/`async def`/`class`/顶层赋值；JS/TS/Kotlin/Java/Go/Rust 声明）或同一 JSON/YAML/TOML/INI 配置键/工作流任务步骤键。 |
| `TG102` | `TG1xx` | medium | high | 两个及以上 worktree/分支修改**同一文件**（即使行/符号互不重叠，且未被 `TG101`/`TG103` 覆盖）。 |
| `TG103` | `TG1xx` | high *（已升级）* | high | 一个分支重命名或删除另一个分支正在修改的文件（树/修改-删除冲突，由 `low` 升级为 `high`）。 |
| `TG201` | `TG2xx` | high | high / medium | CI/脚本削弱：新增 `continue-on-error: true`、`allow_failure: true`、`|| true`/`|| :`/`; exit 0`、`--no-verify`、`if: false`、`set +e`，或删除必需测试/lint 检查步骤（中等置信度启发式）。 |
| `TG202` | `TG2xx` | medium / high | high | 抑制/跳过指令**净增加**（新增 > 删除）：`# type: ignore`、`# noqa`、`# pylint: disable`、`# pyright: ignore`、`# pragma: no cover`、`@ts-ignore`、`@ts-nocheck`、`@ts-expect-error`、`eslint-disable`、`@pytest.mark.skip`、`@unittest.skip`、`.skip(`、`xit(`、`.only(`、`@Disabled`、`@Ignore`、`#[allow(]`、`#[ignore]`、`t.Skip(`、`assert True`。 |
| `TG203` | `TG2xx` | high / medium | high / medium | 配置放宽（`pyproject.toml`、`setup.cfg`、`package.json`、`tsconfig*.json`、`eslint`、`ruff`、`jest`、`vitest`、`mypy.ini`、`pyrightconfig.json`、`biome.json`）：降低或移除覆盖率阈值（`fail_under`、`branches`、`lines`、`statements`）、`"strict": true` 改为 `false`、`ignore_errors = true`、宽泛 ignore/exclude、禁用规则或注释掉护栏行。 |
| `TG204` | `TG2xx` | high | high | 智能体指令/护栏策略文件被修改：`AGENTS.md`、`CLAUDE.md`、`GEMINI.md`、`CODEX.md`、`.cursorrules`、`.windsurfrules`、`.clinerules`、`.cursor/rules/*`、`.github/copilot-instructions.md`、`.claude/settings*.json`、`CODEOWNERS`、`.pre-commit-config.yaml`（标出宽松/绕过措辞与被删除的安全条款）。 |
| `TG301` | `TG3xx` | 建议 | 确定性 | 基于加权冲突图生成推荐合入顺序，给出排名、动作（`merge-first`、`merge-with-review`、`rebase-and-review`、`hold-guardrail-review`、`hold-guardrail-and-rebase`）、`conflicts_with`、`rebase_after` 与理由；不影响退出码。 |

---

## CLI 参考与三态退出码契约

| 命令 | 用途 | 关键参数 |
| --- | --- | --- |
| `treeguard check [repo]` | 相对 `--base` 只读预检 worktree 与/或分支 | `--base <ref>`, `--branches <b1,b2,...>`, `--all-local-branches`, `--no-worktrees`, `--out <new-dir>`, `--format text\|json`, `--fail-on high\|medium\|low`, `--max-file-bytes N`, `--max-files N` |
| `treeguard --version` | 输出已安装版本号（`treeguard 0.1.0`）并退出 `0` | — |

### 三态退出码契约

| 退出码 | 状态 | 含义 |
| :---: | :---: | :--- |
| `0` | `pass` | 未触发达到 `--fail-on`（默认 `medium`）的阻塞发现，或无活跃非基准分支（`scope_status: "no_active_branches"`），或 `--version` 成功。 |
| `1` | `fail` | 有效仓库检查完成，至少一条 `TG1xx`/`TG2xx` 发现达到或超过 `--fail-on`。 |
| `2` | `unable` | 参数无效、非 git 目录、引用缺失/不安全、超出 `--max-file-bytes`/`--max-files`、路径穿越/软链接被拒，或已存在的 `--out` 路径被拒（`E_OUTPUT_EXISTS`）。 |

---

## 生态互补定位矩阵（零重叠）

`treeguard` 与同系列离线智能体安全工具职责完全正交：

| 工具 | 核心回答的问题 | 职责范围 |
| --- | --- | --- |
| [`testslop`](https://github.com/LeeJUNhao791/testslop) | 单个 Python 测试文件是否存在空洞断言或直接 Mock 被测对象？ | 单文件 Python `unittest`/`pytest` AST 质量检查（`TS001`–`TS003`）。 |
| [`handoff-guard`](https://github.com/LeeJUNhao791/handoff-guard) | 本次 git diff 是否引入了危险的宿主机执行交接？ | 检测 diff 中新增的 `curl \| sh`、`Bash(*)` 等宿主机执行交接风险。 |
| **`treeguard`**（本仓库） | 并行智能体 worktree 是否发生符号冲突、静默削弱护栏或合入顺序失当？ | 多 worktree/分支符号冲突（`TG1xx`）、diff 级 CI/抑制/配置/策略假绿检测（`TG2xx`）与合入拓扑排序（`TG3xx`）。 |

---

## 诚实边界与安全保障

- **只读 git 执行**：所有 `git` 子进程均强制设置 `GIT_OPTIONAL_LOCKS=0`、`GIT_TERMINAL_PROMPT=0`，禁用 `core.fsmonitor`、`core.hooksPath`、`diff.external`、textconv 与分页器；绝不执行目标代码，零 LLM 调用，零网络请求。
- **只创建报告与 CSP 加固 HTML**：`--out <new-dir>` 严格拒绝任何已存在路径（`E_OUTPUT_EXISTS`，退出码 `2`），输出 `report.json`、`report.md` 及零脚本 `report.html`（强制 `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; script-src 'none'; img-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none';` 与全量 HTML 转义）。
- **强制脱敏**：所有 stdout、stderr、JSON、Markdown 与 HTML 输出均将宿主机用户目录（`C:\Users\*`、`D:/Users/*`、`/Users/*`、`/home/*`）脱敏为 `<USER_HOME>`，并将密钥前缀（`sk-`、`ghp_`、`github_pat_`、`AKIA`、`ASIA`、`AIza`、`xox[baprs]-`）擦除为 `<REDACTED_SECRET>`。
- **启发式边界**：非 Python 语言的符号提取使用有界正则/大括号扫描器而非完整编译器。`TG201` 步骤删除与 `TG203` 宽泛 ignore 属于启发式提示；通过 `treeguard`（`exit 0`）不能替代变基后运行测试套件。
- **纯合成样例**：演示资产由 `examples/build_fixtures.py` 在临时目录构建的合成 git 仓库实时生成并自动清理，不向本仓库提交嵌套 `.git/` 目录。

---

## 本地验证

```bash
PYTHONPATH=src python -B -m unittest discover -s tests -v
python -B examples/run_demo.py
```

另见 [CONTRIBUTING.md](CONTRIBUTING.md)、[SECURITY.md](SECURITY.md)、[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)、[CHANGELOG.md](CHANGELOG.md) 与 [LICENSE](LICENSE)。
