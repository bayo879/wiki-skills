"""步骤契约：解析 WORKFLOW.md 的 `## 步骤` 与 `## 适用` 段。

只做文本解析，不碰文件与账本：`parse_steps` 取第一个 `## 步骤` 段里的顶层列表项，
`_contract` 按四类标记给出错误与修复提示，`_applies` 原样取出 `## 适用` 段。
工作流目录的扫描、加载与条目组装在 workflows.py。
"""

from __future__ import annotations

import re


STEP_HEADING = re.compile(r"^##\s+步骤\s*$")
APPLIES_HEADING = re.compile(r"^##\s+适用\s*$")
HEADING2 = re.compile(r"^##\s")
LIST_ITEM = re.compile(r"^( {0,3})([-*+]|\d+[.)])(?:[ \t]+(.*))?$")
MARKER = re.compile(r"^(tool|human|agent|verify)\s*[:：]\s*(.*)$", re.IGNORECASE)
FENCE = re.compile(r"^(`{3,}|~{3,})(.*)$")


def _applies(text):
    """Return the `## 适用` section verbatim, or an empty string."""
    lines = []
    in_section = False
    for line in text.splitlines():
        stripped = line.strip()
        if APPLIES_HEADING.match(stripped):
            in_section = True
            continue
        if in_section and HEADING2.match(stripped):
            break
        if in_section:
            lines.append(line)
    return "\n".join(lines).strip()


def parse_steps(text):
    """Parse the first `## 步骤` section into typed steps.

    Only the shallowest list items count as steps: sub-bullets and fenced code
    are ignored. A step is typed when its item text starts with `tool:`,
    `human:`, `agent:` or `verify:` (full-width colon and any case accepted).

    Returns `(steps, has_section)`; each step is
    `{"line": int, "type": str|None, "text": str}` and `text` excludes the
    marker when one is present.
    """
    lines = text.splitlines()
    in_section = False
    fence = ''
    in_comment = False
    items = []
    for index, line in enumerate(lines, 1):
        if in_comment:
            _, end, line = line.partition('-->')
            if not end:
                continue
            in_comment = False
        delimiter = FENCE.match(line.lstrip())
        if fence:
            if delimiter:
                marker, rest = delimiter.groups()
                if marker.startswith(fence) and not rest.strip():
                    fence = ''
            continue
        if delimiter:
            fence, rest = delimiter.groups()
            if fence[0] != '`' or '`' not in rest:
                continue
            fence = ''
        if line.lstrip().startswith('<!--'):
            _, end, line = line.partition('-->')
            if not end:
                in_comment = True
                continue
        if not in_section:
            if STEP_HEADING.match(line):
                in_section = True
            continue
        if HEADING2.match(line):
            break
        found = LIST_ITEM.match(line)
        if found:
            items.append((len(found.group(1)), index, (found.group(3) or '').strip()))
    if not in_section:
        return [], False
    if not items:
        return [], True
    base = min(indent for indent, _, _ in items)
    steps = []
    for indent, line, raw in items:
        if indent != base:
            continue
        marker = MARKER.match(raw)
        if marker:
            steps.append(
                {
                    "line": line,
                    "type": marker.group(1).lower(),
                    "text": marker.group(2).strip(),
                }
            )
        else:
            steps.append({"line": line, "type": None, "text": raw})
    return steps, True


def _contract(steps, has_section):
    """Return the first contract error and its repair hint, if any."""
    markers = "tool:, human:, agent: or verify:"
    if not has_section:
        return "missing ## 步骤 section", f"add a ## 步骤 section with steps prefixed by {markers}"
    if not steps:
        return "## 步骤 has no list items", f"add list items and prefix each with {markers}"
    for step in steps:
        where = f"步骤 section (body line {step['line']})"
        if step["type"] is None:
            return f"{where}: step is not typed", f"prefix each step with {markers}"
        if not step["text"]:
            return f"{where}: {step['type']}: step has no content", "add the action after the marker"
    if not any(step["type"] == "tool" for step in steps):
        return ("no tool: step; a pure manual procedure belongs on a process page",
                "write the procedure as a process page, or add the tool steps it calls")
    return "", ""
