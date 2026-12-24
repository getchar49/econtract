"""
Local Coding Agent MCP Server (Streamable HTTP) for Gemini Web Custom Connectors.

Chạy server này tại thư mục project trên máy local:
    pip install fastmcp
    set MCP_WORKSPACE=D:\\path\\to\\your\\project   (Windows CMD)
    # hoặc: export MCP_WORKSPACE=/path/to/your/project (macOS/Linux)
    python local_agent_mcp.py

Sau đó mở tunnel HTTPS ở terminal thứ 2:
    cloudflared tunnel --url http://127.0.0.1:8765 --http-host-header localhost:8765

Dán URL dạng https://<tunnel>.trycloudflare.com/<SECRET_PATH>/mcp vào:
    https://gemini.google.com/customize/connectors -> + Custom
"""

from __future__ import annotations

import os
import re
import secrets
import subprocess
from pathlib import Path
from typing import Literal

from fastmcp import FastMCP

WORKSPACE_ROOT = Path(os.getenv("MCP_WORKSPACE", os.getcwd())).resolve()
PORT = int(os.getenv("MCP_PORT", "8765"))
SECRET_PATH = os.getenv("MCP_SECRET") or secrets.token_urlsafe(18)
CONTEXT_FILENAME = os.getenv("MCP_CONTEXT_FILE", ".agent_context.md")

IGNORED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
    ".idea",
    ".vscode",
    "dist",
    "build",
}

MAX_OUTPUT_CHARS = 15_000

mcp = FastMCP("LocalCodingAgent")


def _safe_path(rel_path: str = ".") -> Path:
    """Resolve path and ensure it strictly stays inside WORKSPACE_ROOT."""
    target = (WORKSPACE_ROOT / rel_path).resolve()
    try:
        target.relative_to(WORKSPACE_ROOT)
    except ValueError as exc:
        raise ValueError(
            f"Access denied: '{rel_path}' is outside workspace '{WORKSPACE_ROOT}'."
        ) from exc
    return target


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated {len(text) - limit} chars]"


@mcp.tool()
def list_files(subpath: str = ".", max_depth: int = 3) -> str:
    """List files and folders inside the local workspace (skips .git, venv, node_modules)."""
    root = _safe_path(subpath)
    if not root.exists():
        return f"Path not found: {subpath}"
    if root.is_file():
        return str(root.relative_to(WORKSPACE_ROOT))

    lines: list[str] = []
    base_depth = len(root.parts)

    for current, dirs, files in os.walk(root):
        current_path = Path(current)
        depth = len(current_path.parts) - base_depth
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
        if depth >= max_depth:
            dirs[:] = []

        indent = "  " * depth
        rel_dir = current_path.relative_to(WORKSPACE_ROOT)
        if str(rel_dir) != ".":
            lines.append(f"{indent}{rel_dir.name}/")
        for f in sorted(files):
            lines.append(f"{indent}  {f}" if str(rel_dir) != "." else f"{f}")
            if len(lines) >= 500:
                lines.append("... [listing truncated at 500 entries]")
                return "\n".join(lines)

    return "\n".join(lines) if lines else "(empty directory)"


@mcp.tool()
def read_file(path: str, start_line: int = 1, end_line: int = 250) -> str:
    """Read a UTF-8 text file with 1-indexed line numbers."""
    target = _safe_path(path)
    if not target.is_file():
        return f"File not found: {path}"

    content = target.read_text(encoding="utf-8", errors="replace").splitlines()
    total = len(content)
    start = max(1, start_line)
    end = min(total, max(start, end_line))
    chunk = [f"{i}: {content[i - 1]}" for i in range(start, end + 1)]
    header = f"File: {path} (lines {start}-{end} of {total})\n"
    return _truncate(header + "\n".join(chunk))


@mcp.tool()
def search_text(pattern: str, subpath: str = ".", regex: bool = False) -> str:
    """Search for text or regex across workspace files and return matching file:line entries."""
    root = _safe_path(subpath)
    compiled = re.compile(pattern, re.IGNORECASE) if regex else None
    needle = pattern.lower()
    matches: list[str] = []

    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
        for fname in sorted(files):
            fpath = Path(current) / fname
            try:
                if fpath.stat().st_size > 1_500_000:
                    continue
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue

            rel = fpath.relative_to(WORKSPACE_ROOT).as_posix()
            for idx, line in enumerate(text.splitlines(), start=1):
                hit = bool(compiled.search(line)) if compiled else (needle in line.lower())
                if hit:
                    matches.append(f"{rel}:{idx}: {line.strip()}")
                    if len(matches) >= 150:
                        matches.append("... [truncated at 150 matches]")
                        return _truncate("\n".join(matches))

    return "\n".join(matches) if matches else f"No matches found for: {pattern}"


@mcp.tool()
def write_file(path: str, content: str) -> str:
    """Create or overwrite a text file inside the local workspace."""
    target = _safe_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"Written {len(content)} chars to {path}"


@mcp.tool()
def replace_in_file(path: str, old_text: str, new_text: str, count: int = 1) -> str:
    """Replace an exact substring inside a file (safer than rewriting the whole file)."""
    target = _safe_path(path)
    if not target.is_file():
        return f"File not found: {path}"

    original = target.read_text(encoding="utf-8")
    occurrences = original.count(old_text)
    if occurrences == 0:
        return f"Error: old_text not found in {path}"
    if count == 1 and occurrences > 1:
        return (
            f"Error: old_text matched {occurrences} times in {path}. "
            "Provide more surrounding context or pass count=-1 to replace all."
        )

    updated = original.replace(old_text, new_text) if count < 0 else original.replace(old_text, new_text, count)
    target.write_text(updated, encoding="utf-8")
    return f"Updated {path} (replaced {occurrences if count < 0 else min(count, occurrences)} occurrence(s))."


@mcp.tool()
def run_command(command: str, timeout: int = 30) -> str:
    """Run a shell command inside WORKSPACE_ROOT (e.g., pytest, git status, git diff, python)."""
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=str(WORKSPACE_ROOT),
            capture_output=True,
            text=True,
            timeout=min(timeout, 120),
        )
    except subprocess.TimeoutExpired:
        return f"Command timed out after {timeout}s: {command}"

    out = [f"exit_code: {proc.returncode}"]
    if proc.stdout:
        out.append(f"--- stdout ---\n{proc.stdout}")
    if proc.stderr:
        out.append(f"--- stderr ---\n{proc.stderr}")
    return _truncate("\n".join(out))


@mcp.tool()
def sync_context(
    action: Literal["read", "write", "append"],
    content: str = "",
) -> str:
    """Read, overwrite (compact), or append to the local agent context file (.agent_context.md)."""
    ctx_path = _safe_path(CONTEXT_FILENAME)
    if action == "read":
        if not ctx_path.is_file():
            return f"No context file yet ({CONTEXT_FILENAME})."
        return _truncate(ctx_path.read_text(encoding="utf-8"))
    if action == "write":
        ctx_path.write_text(content, encoding="utf-8")
        return f"Compacted/saved context to {CONTEXT_FILENAME} ({len(content)} chars)."
    if action == "append":
        existing = ctx_path.read_text(encoding="utf-8") if ctx_path.is_file() else ""
        sep = "\n\n" if existing and not existing.endswith("\n\n") else ""
        ctx_path.write_text(existing + sep + content, encoding="utf-8")
        return f"Appended {len(content)} chars to {CONTEXT_FILENAME}."
    return f"Unknown action: {action}"


if __name__ == "__main__":
    endpoint_path = f"/{SECRET_PATH}/mcp"
    print("=" * 64)
    print(f"Workspace root : {WORKSPACE_ROOT}")
    print(f"Local endpoint : http://127.0.0.1:{PORT}{endpoint_path}")
    print("Tunnel command :")
    print(f"  cloudflared tunnel --url http://127.0.0.1:{PORT} --http-host-header localhost:{PORT}")
    print("Gemini Web URL : https://<trycloudflare-host>" + endpoint_path)
    print("=" * 64)
    mcp.run(
        transport="streamable-http",
        host="127.0.0.1",
        port=PORT,
        path=endpoint_path,
        stateless_http=True,
        json_response=True,
    )