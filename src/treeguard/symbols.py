"""Pure-stdlib symbol and config-key extraction across diff line spans."""

from __future__ import annotations

import ast
from pathlib import PurePosixPath
import re
from typing import Iterable

from treeguard.models import TouchedSymbol

_PYTHON_EXTS = {".py", ".pyi"}
_JS_TS_EXTS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
_KT_JAVA_EXTS = {".kt", ".kts", ".java"}
_GO_EXTS = {".go"}
_RUST_EXTS = {".rs"}
_JSON_EXTS = {".json"}
_YAML_EXTS = {".yml", ".yaml"}
_INI_TOML_EXTS = {".toml", ".cfg", ".ini"}

# Safe non-backtracking regexes for declaration lines
_PY_FALLBACK_DEF_RE = re.compile(r"^(\s*)(?:async\s+)?(def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
_JS_DECL_RE = re.compile(
    r"^(\s*)(?:export\s+(?:default\s+)?)?(?:declare\s+)?(?:abstract\s+)?"
    r"(?:async\s+)?(function|class|interface|type|enum)\s+([A-Za-z_$][A-Za-z0-9_$]*)"
)
_JS_VAR_FN_RE = re.compile(
    r"^(\s*)(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][A-Za-z0-9_$]*)\s*=>"
)
_JS_VAR_FUNC_RE = re.compile(
    r"^(\s*)(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s+)?function\b"
)
_JS_METHOD_RE = re.compile(
    r"^(\s+)(?:(?:public|private|protected|static|readonly|async|get|set)\s+)*([A-Za-z_$][A-Za-z0-9_$]*)\s*\([^;]*\)\s*(?::[^{;]+)?\{"
)
_JS_KEYWORDS = {"if", "for", "while", "switch", "catch", "constructor", "return", "function"}

_KT_DECL_RE = re.compile(
    r"^(\s*)(?:(?:public|private|internal|protected|open|final|abstract|data|sealed|suspend|inline|override)\s+)*"
    r"(fun|class|interface|object)\s+(?:<[^>]+>\s*)?([A-Za-z_][A-Za-z0-9_]*)"
)
_JAVA_TYPE_RE = re.compile(
    r"^(\s*)(?:(?:public|private|protected|static|final|abstract|sealed)\s+)*"
    r"(class|interface|enum|record)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_JAVA_METHOD_RE = re.compile(
    r"^(\s+)(?:(?:public|private|protected|static|final|synchronized|abstract|default)\s+)+"
    r"[A-Za-z0-9_<>,\[\]\s?]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?:throws\s+[^{]+)?\{"
)
_GO_FUNC_RE = re.compile(r"^func\s+(?:\([^)]+\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_GO_TYPE_RE = re.compile(r"^type\s+([A-Za-z_][A-Za-z0-9_]*)\s+(struct|interface)\b")
_RUST_DECL_RE = re.compile(
    r"^(\s*)(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(fn|struct|enum|trait)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_RUST_IMPL_RE = re.compile(r"^(\s*)impl(?:<[^>]*>)?\s+(?:[A-Za-z0-9_:<>]+\s+for\s+)?([A-Za-z_][A-Za-z0-9_]*)")

_JSON_KEY_RE = re.compile(r'^\s*"([^"\\]+)"\s*:')
_YAML_KEY_RE = re.compile(r'^(\s*)(?:-\s+)?([A-Za-z0-9_.-]+|"[^"]+"|\'[^\']+\')\s*:(?:\s*(.*))?$')
_YAML_STEP_NAME_RE = re.compile(r'^\s*(?:-\s+)?name\s*:\s*(.+?)\s*$')
_SECTION_RE = re.compile(r"^\s*\[+([^\[\]]+?)\]+\s*$")
_ASSIGN_KEY_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*[=:]")


def _spans_overlap(start: int, end: int, spans: Iterable[tuple[int, int]]) -> list[int]:
    hits: list[int] = []
    for s_start, s_end in spans:
        lo = max(start, s_start)
        hi = min(end, s_end)
        if lo <= hi:
            hits.append(lo)
    return hits


def _is_workflow_yaml(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lower()
    return norm.startswith(".github/workflows/") and (norm.endswith(".yml") or norm.endswith(".yaml"))


def _slugify(value: str) -> str:
    cleaned = value.strip().strip('"').strip("'").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", cleaned).strip("-")
    return slug[:40] if slug else "unnamed"


def _extract_python_symbols(
    rel_path: str,
    text: str,
    spans: tuple[tuple[int, int], ...],
) -> list[TouchedSymbol]:
    if not spans or not text:
        return []
    try:
        tree = ast.parse(text, filename=rel_path)
    except SyntaxError:
        return _extract_python_fallback(rel_path, text, spans)

    # Collect (qualname, kind, start_line, end_line, depth)
    nodes: list[tuple[str, str, int, int, int]] = []

    def _visit(body: list[ast.stmt], prefix: str, depth: int) -> None:
        for stmt in body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                dec_starts = [d.lineno for d in stmt.decorator_list] if stmt.decorator_list else []
                start = min([stmt.lineno, *dec_starts])
                end = getattr(stmt, "end_lineno", stmt.lineno) or stmt.lineno
                qual = f"{prefix}.{stmt.name}" if prefix else stmt.name
                kind = "method" if prefix else "function"
                nodes.append((qual, kind, start, end, depth))
                _visit(stmt.body, qual, depth + 1)
            elif isinstance(stmt, ast.ClassDef):
                dec_starts = [d.lineno for d in stmt.decorator_list] if stmt.decorator_list else []
                start = min([stmt.lineno, *dec_starts])
                end = getattr(stmt, "end_lineno", stmt.lineno) or stmt.lineno
                qual = f"{prefix}.{stmt.name}" if prefix else stmt.name
                nodes.append((qual, "class", start, end, depth))
                _visit(stmt.body, qual, depth + 1)
            elif depth == 0 and isinstance(stmt, ast.Assign):
                end = getattr(stmt, "end_lineno", stmt.lineno) or stmt.lineno
                for target in stmt.targets:
                    if isinstance(target, ast.Name):
                        nodes.append((target.id, "variable", stmt.lineno, end, 0))
            elif depth == 0 and isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                end = getattr(stmt, "end_lineno", stmt.lineno) or stmt.lineno
                nodes.append((stmt.target.id, "variable", stmt.lineno, end, 0))

    _visit(tree.body, "", 0)

    # Attribute each touched line in each span to its innermost enclosing symbol.
    hits_by_symbol: dict[tuple[str, str], set[int]] = {}
    for s_start, s_end in spans:
        # Cap expansion for very large hunks deterministically while checking endpoints + sampled lines
        sample_lines: Iterable[int]
        if (s_end - s_start) > 2000:
            sample_lines = range(s_start, s_end + 1, max(1, (s_end - s_start) // 500))
        else:
            sample_lines = range(s_start, s_end + 1)
        for line_no in sample_lines:
            enclosing = [n for n in nodes if n[2] <= line_no <= n[3]]
            if not enclosing:
                continue
            # Pick deepest (and tightest span on tie)
            best = max(enclosing, key=lambda n: (n[4], -(n[3] - n[2])))
            hits_by_symbol.setdefault((best[0], best[1]), set()).add(line_no)

    results = [
        TouchedSymbol(
            path=rel_path,
            symbol=sym,
            kind=kind,
            confidence="high",
            lines=tuple(sorted(line_set)[:20]),
        )
        for (sym, kind), line_set in sorted(hits_by_symbol.items())
    ]
    return results


def _extract_python_fallback(
    rel_path: str,
    text: str,
    spans: tuple[tuple[int, int], ...],
) -> list[TouchedSymbol]:
    lines = text.splitlines()
    blocks: list[tuple[str, str, int, int]] = []
    stack: list[tuple[int, str, str, int]] = []  # (indent, name, kind, start)

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        while stack and indent <= stack[-1][0]:
            _, name, kind, start = stack.pop()
            blocks.append((name, kind, start, idx - 1))
        match = _PY_FALLBACK_DEF_RE.match(line)
        if match:
            kw, name = match.group(2), match.group(3)
            prefix = stack[-1][1] + "." if stack else ""
            kind = "class" if kw == "class" else ("method" if stack else "function")
            stack.append((indent, f"{prefix}{name}", kind, idx))

    last_line = len(lines)
    while stack:
        _, name, kind, start = stack.pop()
        blocks.append((name, kind, start, last_line))

    found: dict[tuple[str, str], set[int]] = {}
    for name, kind, start, end in blocks:
        overlap = _spans_overlap(start, end, spans)
        if overlap:
            found.setdefault((name, kind), set()).update(overlap)

    return [
        TouchedSymbol(path=rel_path, symbol=sym, kind=kind, confidence="medium", lines=tuple(sorted(ls)[:20]))
        for (sym, kind), ls in sorted(found.items())
    ]


def _extract_brace_language_symbols(
    rel_path: str,
    text: str,
    spans: tuple[tuple[int, int], ...],
    lang: str,
) -> list[TouchedSymbol]:
    """Track declarations with brace depth for JS/TS/Kotlin/Java/Go/Rust."""
    if not spans or not text:
        return []
    lines = text.splitlines()
    decls: list[tuple[str, str, int, int, int]] = []  # (name, kind, start, end, depth)
    # Active brace-scoped declarations: (name, kind, start, brace_depth_at_open)
    active: list[tuple[str, str, int, int]] = []
    depth = 0

    for idx, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
            continue

        matched_name: str | None = None
        matched_kind = "function"

        if lang == "js":
            m = _JS_DECL_RE.match(raw_line)
            if m:
                matched_kind = "class" if m.group(2) in ("class", "interface", "enum") else ("type" if m.group(2) == "type" else "function")
                matched_name = m.group(3)
            elif (m := _JS_VAR_FN_RE.match(raw_line)) or (m := _JS_VAR_FUNC_RE.match(raw_line)):
                matched_kind = "function"
                matched_name = m.group(2)
            elif active and (m := _JS_METHOD_RE.match(raw_line)):
                cand = m.group(2)
                if cand not in _JS_KEYWORDS:
                    matched_kind = "method"
                    matched_name = f"{active[-1][0]}.{cand}"
        elif lang == "kt_java":
            m = _KT_DECL_RE.match(raw_line)
            if m:
                matched_kind = "function" if m.group(2) == "fun" else "class"
                matched_name = f"{active[-1][0]}.{m.group(3)}" if active and m.group(2) == "fun" else m.group(3)
            elif (m := _JAVA_TYPE_RE.match(raw_line)):
                matched_kind = "class"
                matched_name = m.group(3)
            elif (m := _JAVA_METHOD_RE.match(raw_line)):
                cand = m.group(2)
                if cand not in {"if", "for", "while", "switch", "catch"}:
                    matched_kind = "method" if active else "function"
                    matched_name = f"{active[-1][0]}.{cand}" if active else cand
        elif lang == "go":
            m = _GO_FUNC_RE.match(raw_line)
            if m:
                matched_kind = "function"
                matched_name = m.group(1)
            elif (m := _GO_TYPE_RE.match(raw_line)):
                matched_kind = "class"
                matched_name = m.group(1)
        elif lang == "rust":
            m = _RUST_DECL_RE.match(raw_line)
            if m:
                matched_kind = "function" if m.group(2) == "fn" else "class"
                matched_name = f"{active[-1][0]}.{m.group(3)}" if active and m.group(2) == "fn" else m.group(3)
            elif (m := _RUST_IMPL_RE.match(raw_line)):
                matched_kind = "class"
                matched_name = m.group(2)

        # Strip quoted strings superficially before counting braces
        scrubbed = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', "", raw_line)
        if "//" in scrubbed:
            scrubbed = scrubbed.split("//", 1)[0]
        opens = scrubbed.count("{")
        closes = scrubbed.count("}")

        if matched_name:
            if opens > 0:
                active.append((matched_name, matched_kind, idx, depth + 1))
            else:
                # Single-line type alias or forward declaration
                decls.append((matched_name, matched_kind, idx, idx, depth))

        depth = max(0, depth + opens - closes)
        while active and depth < active[-1][3]:
            a_name, a_kind, a_start, a_depth = active.pop()
            decls.append((a_name, a_kind, a_start, idx, a_depth))

    end_eof = len(lines)
    while active:
        a_name, a_kind, a_start, a_depth = active.pop()
        decls.append((a_name, a_kind, a_start, end_eof, a_depth))

    hits: dict[tuple[str, str], set[int]] = {}
    for s_start, s_end in spans:
        span_iter = range(s_start, s_end + 1) if (s_end - s_start) <= 2000 else (s_start, s_end)
        for line_no in span_iter:
            enclosing = [d for d in decls if d[2] <= line_no <= d[3]]
            if not enclosing:
                continue
            best = max(enclosing, key=lambda d: (d[4], -(d[3] - d[2])))
            hits.setdefault((best[0], best[1]), set()).add(line_no)

    return [
        TouchedSymbol(path=rel_path, symbol=sym, kind=kind, confidence="medium", lines=tuple(sorted(ls)[:20]))
        for (sym, kind), ls in sorted(hits.items())
    ]


def _extract_json_keys(
    rel_path: str,
    text: str,
    spans: tuple[tuple[int, int], ...],
) -> list[TouchedSymbol]:
    if not spans or not text:
        return []
    lines = text.splitlines()
    # Stack holds (key_name_or_None, brace_depth_of_object)
    obj_stack: list[tuple[str, int]] = []
    hits: dict[str, set[int]] = {}
    touched_lines = {ln for s, e in spans for ln in range(s, min(e, s + 2000) + 1)}

    brace_depth = 0
    for idx, raw_line in enumerate(lines, start=1):
        match = _JSON_KEY_RE.match(raw_line)
        line_key: str | None = None
        if match:
            key = match.group(1)
            prefix_parts = [k for k, _ in obj_stack]
            line_key = ".".join([*prefix_parts, key])
            if idx in touched_lines:
                hits.setdefault(line_key, set()).add(idx)

        scrubbed = re.sub(r'"(?:\\.|[^"\\])*"', "", raw_line)
        opens = scrubbed.count("{")
        closes = scrubbed.count("}")

        if opens > 0 and match:
            obj_stack.append((match.group(1), brace_depth + 1))
        brace_depth = max(0, brace_depth + opens - closes)
        while obj_stack and brace_depth < obj_stack[-1][1]:
            obj_stack.pop()

    return [
        TouchedSymbol(path=rel_path, symbol=key_path, kind="config_key", confidence="high", lines=tuple(sorted(ls)[:20]))
        for key_path, ls in sorted(hits.items())
    ]


def _extract_yaml_keys(
    rel_path: str,
    text: str,
    spans: tuple[tuple[int, int], ...],
) -> list[TouchedSymbol]:
    if not spans or not text:
        return []
    lines = text.splitlines()
    is_wf = _is_workflow_yaml(rel_path)
    touched_lines = {ln for s, e in spans for ln in range(s, min(e, s + 2000) + 1)}

    stack: list[tuple[int, str]] = []  # (indent, key)
    step_idx_by_indent: dict[int, int] = {}
    step_label: dict[int, str] = {}
    hits: dict[str, set[int]] = {}

    for idx, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        is_list_item = stripped.startswith("- ")

        # Pop scopes strictly deeper than or equal to current indent
        while stack and indent <= stack[-1][0]:
            popped_indent, _ = stack.pop()
            if popped_indent in step_idx_by_indent and indent < popped_indent:
                del step_idx_by_indent[popped_indent]
                step_label.pop(popped_indent, None)

        parent_keys = [k for _, k in stack]
        in_steps = is_wf and len(parent_keys) >= 3 and parent_keys[-1] == "steps"

        if in_steps and is_list_item:
            step_num = step_idx_by_indent.get(indent, 0) + 1
            step_idx_by_indent[indent] = step_num
            name_m = _YAML_STEP_NAME_RE.match(raw_line)
            step_label[indent] = _slugify(name_m.group(1)) if name_m else f"step-{step_num}"
        elif in_steps and not is_list_item:
            name_m = _YAML_STEP_NAME_RE.match(raw_line)
            if name_m and step_idx_by_indent:
                cur_ind = max(step_idx_by_indent.keys())
                step_label[cur_ind] = _slugify(name_m.group(1))

        match = _YAML_KEY_RE.match(raw_line)
        if not match:
            if idx in touched_lines and parent_keys:
                key_path = ".".join(parent_keys[:3])
                hits.setdefault(key_path, set()).add(idx)
            continue

        raw_key = match.group(2).strip('"').strip("'")
        val_part = (match.group(3) or "").strip()

        if is_wf and parent_keys and parent_keys[0] == "jobs" and len(parent_keys) >= 2:
            if "steps" in parent_keys:
                cur_step = step_label[max(step_label.keys())] if step_label else "step"
                jobs_idx = parent_keys.index("jobs")
                job_name = parent_keys[jobs_idx + 1] if jobs_idx + 1 < len(parent_keys) else "job"
                full_key = f"jobs.{job_name}.steps.{cur_step}"
            else:
                full_key = ".".join([*parent_keys[:3], raw_key])
        else:
            full_key = ".".join([*parent_keys[:2], raw_key]) if parent_keys else raw_key

        if idx in touched_lines:
            hits.setdefault(full_key, set()).add(idx)

        if not val_part or val_part in ("|", ">", "|-", ">-", "|+", ">+"):
            stack.append((indent, raw_key))

    kind = "workflow_key" if is_wf else "config_key"
    return [
        TouchedSymbol(path=rel_path, symbol=kp, kind=kind, confidence="medium", lines=tuple(sorted(ls)[:20]))
        for kp, ls in sorted(hits.items())
    ]


def _extract_toml_ini_keys(
    rel_path: str,
    text: str,
    spans: tuple[tuple[int, int], ...],
) -> list[TouchedSymbol]:
    if not spans or not text:
        return []
    touched_lines = {ln for s, e in spans for ln in range(s, min(e, s + 2000) + 1)}
    section = ""
    hits: dict[str, set[int]] = {}

    for idx, raw_line in enumerate(lines := text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith(";"):
            continue
        sec_m = _SECTION_RE.match(stripped)
        if sec_m:
            section = sec_m.group(1).strip()
            if idx in touched_lines and section:
                hits.setdefault(section, set()).add(idx)
            continue
        key_m = _ASSIGN_KEY_RE.match(stripped)
        if key_m and idx in touched_lines:
            key = key_m.group(1)
            full_key = f"{section}.{key}" if section else key
            hits.setdefault(full_key, set()).add(idx)

    return [
        TouchedSymbol(path=rel_path, symbol=kp, kind="config_key", confidence="high", lines=tuple(sorted(ls)[:20]))
        for kp, ls in sorted(hits.items())
    ]


def extract_touched_symbols(
    rel_path: str,
    *,
    old_text: str | None,
    new_text: str | None,
    old_spans: tuple[tuple[int, int], ...],
    new_spans: tuple[tuple[int, int], ...],
) -> list[TouchedSymbol]:
    """Extract deduplicated symbols / config keys touched by diff spans on old and new versions."""
    ext = PurePosixPath(rel_path).suffix.lower()
    merged: dict[tuple[str, str], TouchedSymbol] = {}

    def _run_on(text: str | None, spans: tuple[tuple[int, int], ...]) -> list[TouchedSymbol]:
        if not text or not spans:
            return []
        if ext in _PYTHON_EXTS:
            return _extract_python_symbols(rel_path, text, spans)
        if ext in _JS_TS_EXTS:
            return _extract_brace_language_symbols(rel_path, text, spans, "js")
        if ext in _KT_JAVA_EXTS:
            return _extract_brace_language_symbols(rel_path, text, spans, "kt_java")
        if ext in _GO_EXTS:
            return _extract_brace_language_symbols(rel_path, text, spans, "go")
        if ext in _RUST_EXTS:
            return _extract_brace_language_symbols(rel_path, text, spans, "rust")
        if ext in _JSON_EXTS:
            return _extract_json_keys(rel_path, text, spans)
        if ext in _YAML_EXTS:
            return _extract_yaml_keys(rel_path, text, spans)
        if ext in _INI_TOML_EXTS:
            return _extract_toml_ini_keys(rel_path, text, spans)
        return []

    for sym in [*_run_on(new_text, new_spans), *_run_on(old_text, old_spans)]:
        key = (sym.symbol, sym.kind)
        prev = merged.get(key)
        if prev is None:
            merged[key] = sym
        else:
            combined_lines = tuple(sorted(set(prev.lines) | set(sym.lines))[:20])
            conf = "high" if ("high" in (prev.confidence, sym.confidence)) else "medium"
            merged[key] = TouchedSymbol(
                path=rel_path,
                symbol=sym.symbol,
                kind=sym.kind,
                confidence=conf,
                lines=combined_lines,
            )

    return [merged[k] for k in sorted(merged.keys())]
