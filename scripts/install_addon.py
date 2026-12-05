#!/usr/bin/env python3
"""Cross-platform 1-command add-on pack installer for Academic Prose Humanizer v3.0.

Pure Python 3.10+ standard library installer supporting:
  - Antigravity (`--target antigravity`)
  - Claude Code (`--target claude`)
  - OpenAI Codex (`--target codex`)
  - Cursor (`--target cursor`)
  - GitHub Copilot (`--target copilot`)
  - All 5 runtimes (`--target all`)

Guarantees:
  - Atomic writes (`tempfile` + `os.replace`) and automatic `.bak` backups on existing configs
  - Non-destructive JSON/TOML/Markdown merging (never clobbers unrelated user configs)
  - Idempotent re-installation
  - `--dry-run` zero-mutation planning
  - `--verify` file, JSON/TOML syntax, AgentSkills frontmatter, and MCP entrypoint checks
  - `--uninstall` surgical removal of only installer-placed files and delimited sections
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None  # type: ignore[assignment]

ADDON_ID = "academic-prose-humanizer"
CODEX_MCP_KEY = "academic_prose_humanizer"

MD_BEGIN_MARKER = f"<!-- BEGIN {ADDON_ID} -->"
MD_END_MARKER = f"<!-- END {ADDON_ID} -->"

TOML_BEGIN_MARKER = f"# BEGIN {ADDON_ID}"
TOML_END_MARKER = f"# END {ADDON_ID}"

ALL_TARGETS: tuple[str, ...] = ("antigravity", "claude", "codex", "cursor", "copilot")
SKILL_NAMES: tuple[str, ...] = (
    "academic-prose-humanizer",
    "turnitin-report-remediator",
    "ai-prose-auditor",
    "editorial-humanizer-swarm",
)
AGENT_NAMES: tuple[str, ...] = (
    "diagnostician",
    "structural-rewriter",
    "semantic-critic",
    "voice-editor",
    "blind-auditor",
)
CLAUDE_COMMANDS: tuple[str, ...] = (
    "humanize.md",
    "detect-ai.md",
    "turnitin-fix.md",
    "humanize-swarm.md",
)

ALLOWED_SKILL_FRONTMATTER_KEYS = frozenset({
    "name",
    "description",
    "license",
    "allowed-tools",
    "metadata",
    "compatibility",
})
SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")


def get_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# TOML & AgentSkills Validation Helpers (Pure Stdlib, 3.10+ Compatible)
# ---------------------------------------------------------------------------

def parse_toml_text(text: str) -> dict[str, Any]:
    """Parse TOML strictly via stdlib tomllib (3.11+) or a minimal structural check (3.10)."""
    if tomllib is not None:
        return tomllib.loads(text)
    # Minimal Python 3.10 fallback validator (ensures balanced brackets/quotes and valid lines)
    data: dict[str, Any] = {}
    current_section = ""
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            sec = line.strip("[]").strip()
            if not sec:
                raise ValueError(f"Empty TOML section header at line {lineno}")
            current_section = sec
            data.setdefault(current_section, {})
            continue
        if "=" in line:
            key, _, _val = line.partition("=")
            if not key.strip():
                raise ValueError(f"Empty TOML key at line {lineno}")
            continue
        raise ValueError(f"Invalid TOML syntax at line {lineno}: {line}")
    return data


def _parse_simple_frontmatter(fm_text: str) -> dict[str, str]:
    """Parse simple YAML frontmatter key: value pairs (supports scalar and folded/literal blocks)."""
    result: dict[str, str] = {}
    lines = fm_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if ":" not in line:
            raise ValueError(f"Malformed frontmatter line: {line!r}")
        key, _, rest = line.partition(":")
        key = key.strip()
        val = rest.strip()
        if val in (">", ">-", "|", "|-"):
            block_lines: list[str] = []
            i += 1
            while i < len(lines) and (lines[i].startswith(" ") or lines[i].startswith("\t") or not lines[i].strip()):
                block_lines.append(lines[i].strip())
                i += 1
            result[key] = " ".join(ln for ln in block_lines if ln).strip()
            continue
        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            val = val[1:-1]
        result[key] = val
        i += 1
    return result


def validate_skill_dir(skill_dir: Path) -> list[str]:
    """Validate an AgentSkills package against quick_validate.py rules and relative links."""
    errors: list[str] = []
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return [f"Missing SKILL.md in {skill_dir}"]

    content = skill_md.read_text(encoding="utf-8")
    if not content.startswith("---"):
        return [f"{skill_md}: Missing opening YAML frontmatter delimiter '---'"]

    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?", content, re.DOTALL)
    if not m:
        return [f"{skill_md}: Invalid or unclosed YAML frontmatter"]

    try:
        fm = _parse_simple_frontmatter(m.group(1))
    except ValueError as exc:
        return [f"{skill_md}: {exc}"]

    unexpected = set(fm.keys()) - ALLOWED_SKILL_FRONTMATTER_KEYS
    if unexpected:
        errors.append(f"{skill_md}: Unexpected frontmatter keys: {sorted(unexpected)}")

    name = fm.get("name", "").strip()
    if not name:
        errors.append(f"{skill_md}: Missing required 'name' in frontmatter")
    else:
        if len(name) > 64:
            errors.append(f"{skill_md}: Skill name exceeds 64 chars ({len(name)})")
        if not SKILL_NAME_RE.match(name):
            errors.append(f"{skill_md}: Skill name '{name}' must be lowercase hyphen-case")
        if name != skill_dir.name:
            errors.append(f"{skill_md}: Frontmatter name '{name}' does not match directory '{skill_dir.name}'")

    desc = fm.get("description", "").strip()
    if not desc:
        errors.append(f"{skill_md}: Missing required 'description' in frontmatter")
    else:
        if len(desc) > 1024:
            errors.append(f"{skill_md}: Description exceeds 1024 chars ({len(desc)})")
        if "<" in desc or ">" in desc:
            errors.append(f"{skill_md}: Description must not contain '<' or '>' characters")

    body = content[m.end():]
    for target in MD_LINK_RE.findall(body):
        href = target.strip().split("#", 1)[0].strip()
        if not href or "://" in href or href.startswith(("mailto:", "customization:", "conversation:")):
            continue
        resolved = (skill_dir / href).resolve()
        if not resolved.exists():
            errors.append(f"{skill_md}: Broken relative link '{target}' (resolved to {resolved})")

    return errors


# ---------------------------------------------------------------------------
# Atomic I/O, Backup & Non-Destructive Merge Primitives
# ---------------------------------------------------------------------------

def _backup_if_needed(path: Path, *, dry_run: bool) -> str | None:
    """Create `<path>.bak` if `path` already exists and no `.bak` exists yet."""
    if not path.exists():
        return None
    bak_path = path.with_name(path.name + ".bak")
    if bak_path.exists():
        return str(bak_path)
    if not dry_run:
        bak_path.parent.mkdir(parents=True, exist_ok=True)
        raw = path.read_bytes()
        tmp_fd, tmp_name = tempfile.mkstemp(prefix=".bak_", dir=str(bak_path.parent))
        try:
            with os.fdopen(tmp_fd, "wb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, bak_path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
    return str(bak_path)


def atomic_write_text(
    path: Path,
    content: str,
    *,
    dry_run: bool = False,
    backup_existing: bool = False,
) -> dict[str, Any]:
    """Atomically write UTF-8 LF text, preserving idempotency and optional `.bak` backup."""
    normalized = content.replace("\r\n", "\n")
    existed = path.exists()
    if existed:
        try:
            current = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        except OSError:
            current = None
        if current == normalized:
            return {"path": str(path), "status": "unchanged"}

    backup_path = _backup_if_needed(path, dry_run=dry_run) if (existed and backup_existing) else None
    action = "would_update" if existed else "would_create"
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", dir=str(path.parent))
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(normalized)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        action = "updated" if existed else "created"

    rec: dict[str, Any] = {"path": str(path), "status": action}
    if backup_path:
        rec["backup"] = backup_path
    return rec


def atomic_copy_file(src: Path, dst: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Atomically copy a file (byte-exact idempotent)."""
    src_bytes = src.read_bytes()
    existed = dst.exists()
    if existed and dst.read_bytes() == src_bytes:
        return {"path": str(dst), "status": "unchanged"}
    status = "would_update" if existed else "would_create"
    if not dry_run:
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp_fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", dir=str(dst.parent))
        try:
            with os.fdopen(tmp_fd, "wb") as f:
                f.write(src_bytes)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, dst)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        status = "updated" if existed else "created"
    return {"path": str(dst), "status": status}


def sync_tree(src_dir: Path, dst_dir: Path, *, dry_run: bool = False) -> list[dict[str, Any]]:
    """Copy a source directory recursively into `dst_dir`, skipping `__pycache__` and `.pyc`."""
    ops: list[dict[str, Any]] = []
    if not src_dir.is_dir():
        return ops
    for item in sorted(src_dir.rglob("*")):
        if "__pycache__" in item.parts or item.suffix == ".pyc":
            continue
        if item.is_file():
            rel = item.relative_to(src_dir)
            ops.append(atomic_copy_file(item, dst_dir / rel, dry_run=dry_run))
    return ops


def remove_path(path: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Remove a file or directory tree if it exists."""
    if not path.exists():
        return {"path": str(path), "status": "absent"}
    if dry_run:
        return {"path": str(path), "status": "would_remove"}
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    return {"path": str(path), "status": "removed"}


def build_mcp_server_entry(python_exe: str) -> dict[str, Any]:
    return {
        "command": python_exe,
        "args": ["-B", "-m", "prose_humanizer", "mcp-serve"],
        "env": {
            "PYTHONDONTWRITEBYTECODE": "1",
        },
    }


def merge_mcp_json(path: Path, python_exe: str, *, dry_run: bool = False) -> dict[str, Any]:
    """Merge `academic-prose-humanizer` into an MCP JSON file without touching sibling entries."""
    if path.exists():
        raw = path.read_text(encoding="utf-8")
        try:
            data = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError as exc:
            raise ValueError(f"Refusing to overwrite invalid JSON in {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"Refusing to overwrite non-object JSON in {path}")
    else:
        data = {}

    servers = data.get("mcpServers")
    if servers is None:
        servers = {}
        data["mcpServers"] = servers
    elif not isinstance(servers, dict):
        raise ValueError(f"Expected 'mcpServers' object in {path}")

    servers[ADDON_ID] = build_mcp_server_entry(python_exe)
    rendered = json.dumps(data, indent=2) + "\n"
    return atomic_write_text(path, rendered, dry_run=dry_run, backup_existing=True)


def unmerge_mcp_json(path: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Remove only `academic-prose-humanizer` from an MCP JSON file."""
    if not path.exists():
        return {"path": str(path), "status": "absent"}
    raw = path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as exc:
        raise ValueError(f"Cannot safely unmerge invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        return {"path": str(path), "status": "unchanged"}

    servers = data.get("mcpServers")
    if not isinstance(servers, dict) or ADDON_ID not in servers:
        return {"path": str(path), "status": "unchanged"}

    del servers[ADDON_ID]
    if not servers and set(data.keys()) == {"mcpServers"}:
        return remove_path(path, dry_run=dry_run)

    rendered = json.dumps(data, indent=2) + "\n"
    return atomic_write_text(path, rendered, dry_run=dry_run, backup_existing=False)


def build_codex_toml_block(python_exe: str) -> str:
    cmd_escaped = json.dumps(python_exe)
    return "\n".join([
        TOML_BEGIN_MARKER,
        f"[mcp_servers.{CODEX_MCP_KEY}]",
        f"command = {cmd_escaped}",
        'args = ["-B", "-m", "prose_humanizer", "mcp-serve"]',
        "startup_timeout_sec = 20",
        "tool_timeout_sec = 120",
        "",
        f"[mcp_servers.{CODEX_MCP_KEY}.env]",
        'PYTHONDONTWRITEBYTECODE = "1"',
        TOML_END_MARKER,
    ])


def merge_codex_config_toml(path: Path, python_exe: str, *, dry_run: bool = False) -> dict[str, Any]:
    """Merge a delimited `[mcp_servers.academic_prose_humanizer]` block into Codex `config.toml`."""
    block = build_codex_toml_block(python_exe)
    if path.exists():
        existing = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        parse_toml_text(existing)
        pattern = re.compile(
            re.escape(TOML_BEGIN_MARKER) + r"[\s\S]*?" + re.escape(TOML_END_MARKER)
        )
        if pattern.search(existing):
            merged = pattern.sub(lambda _m: block, existing, count=1)
        else:
            merged = (existing.rstrip("\n") + "\n\n" + block + "\n") if existing.strip() else (block + "\n")
    else:
        merged = block + "\n"

    if not merged.endswith("\n"):
        merged += "\n"
    # Validate merged TOML before touching disk!
    parse_toml_text(merged)
    return atomic_write_text(path, merged, dry_run=dry_run, backup_existing=True)


def unmerge_codex_config_toml(path: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Remove only the delimited Codex TOML block, preserving all unrelated TOML."""
    if not path.exists():
        return {"path": str(path), "status": "absent"}
    existing = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    pattern = re.compile(
        r"\n*" + re.escape(TOML_BEGIN_MARKER) + r"[\s\S]*?" + re.escape(TOML_END_MARKER) + r"\n*"
    )
    if not pattern.search(existing):
        return {"path": str(path), "status": "unchanged"}
    stripped = pattern.sub("\n\n", existing).strip()
    if not stripped:
        return remove_path(path, dry_run=dry_run)
    restored = stripped + "\n"
    parse_toml_text(restored)
    return atomic_write_text(path, restored, dry_run=dry_run, backup_existing=False)


def merge_marked_markdown(path: Path, body: str, *, dry_run: bool = False) -> dict[str, Any]:
    """Non-destructively insert or update a `<!-- BEGIN/END academic-prose-humanizer -->` block."""
    block = f"{MD_BEGIN_MARKER}\n{body.strip()}\n{MD_END_MARKER}"
    if path.exists():
        existing = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        pattern = re.compile(
            re.escape(MD_BEGIN_MARKER) + r"[\s\S]*?" + re.escape(MD_END_MARKER)
        )
        if pattern.search(existing):
            merged = pattern.sub(lambda _m: block, existing, count=1)
        elif existing.strip():
            merged = existing.rstrip("\n") + "\n\n" + block + "\n"
        else:
            merged = block + "\n"
    else:
        merged = block + "\n"
    if not merged.endswith("\n"):
        merged += "\n"
    return atomic_write_text(path, merged, dry_run=dry_run, backup_existing=True)


def unmerge_marked_markdown(path: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Remove only the `<!-- BEGIN/END academic-prose-humanizer -->` block from Markdown."""
    if not path.exists():
        return {"path": str(path), "status": "absent"}
    existing = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    pattern = re.compile(
        r"\n*" + re.escape(MD_BEGIN_MARKER) + r"[\s\S]*?" + re.escape(MD_END_MARKER) + r"\n*"
    )
    if not pattern.search(existing):
        return {"path": str(path), "status": "unchanged"}
    stripped = pattern.sub("\n\n", existing).strip()
    if not stripped:
        return remove_path(path, dry_run=dry_run)
    return atomic_write_text(path, stripped + "\n", dry_run=dry_run, backup_existing=False)


def _render_hooks_json_with_python(src_path: Path, python_exe: str) -> str:
    """Substitute default `python -B` hook commands with configured `python_exe` safely."""
    data = json.loads(src_path.read_text(encoding="utf-8"))
    if python_exe and python_exe != "python":
        py_cmd = f'"{python_exe}"' if " " in python_exe else python_exe

        def _rewrite(obj: Any) -> Any:
            if isinstance(obj, dict):
                out = {}
                for k, v in obj.items():
                    if k == "command" and isinstance(v, str) and v.startswith("python -B "):
                        out[k] = f"{py_cmd} -B " + v[len("python -B "):]
                    else:
                        out[k] = _rewrite(v)
                return out
            if isinstance(obj, list):
                return [_rewrite(x) for x in obj]
            return obj

        data = _rewrite(data)
    return json.dumps(data, indent=2) + "\n"


def _default_codex_routing_toml() -> str:
    return "\n".join([
        "# Fallback routing contract snippet for OpenAI Codex",
        "[routing]",
        'default_skill = "academic-prose-humanizer"',
        'turnitin_mode_a_skill = "turnitin-report-remediator"',
        'offline_audit_skill = "ai-prose-auditor"',
        'multi_section_swarm_skill = "editorial-humanizer-swarm"',
        "",
        "[routing.mcp]",
        'server = "academic_prose_humanizer"',
        'entrypoint = "python -B -m prose_humanizer mcp-serve"',
        "",
    ])


# ---------------------------------------------------------------------------
# Per-Target Path Resolution
# ---------------------------------------------------------------------------

def resolve_target_paths(
    target: str,
    *,
    scope: str,
    home_dir: Path,
    project_dir: Path,
    project_dir_explicit: bool,
) -> dict[str, Path]:
    if target == "antigravity":
        bundle = (
            home_dir / ".gemini" / "config" / "plugins" / ADDON_ID
            if scope == "user"
            else project_dir / ".gemini" / "plugins" / ADDON_ID
        )
        return {"bundle": bundle}

    if target == "claude":
        if scope == "user":
            base = home_dir / ".claude"
            return {
                "base": base,
                "plugin_dir": base / "plugins" / ADDON_ID,
                "skills_dir": base / "skills",
                "commands_dir": base / "commands",
                "agents_dir": base / "agents",
                "rules_file": base / "rules" / "HUMANIZER_GUARDRAILS.md",
                "mcp_file": base / "mcp_servers.json",
                "claude_md": base / "CLAUDE.md",
            }
        base = project_dir / ".claude"
        return {
            "base": base,
            "plugin_dir": base / "plugins" / ADDON_ID,
            "skills_dir": base / "skills",
            "commands_dir": base / "commands",
            "agents_dir": base / "agents",
            "rules_file": base / "rules" / "HUMANIZER_GUARDRAILS.md",
            "mcp_file": project_dir / ".mcp.json",
            "claude_md": project_dir / "CLAUDE.md",
        }

    if target == "codex":
        if scope == "user":
            base = home_dir / ".codex"
            return {
                "base": base,
                "skills_dir": base / "skills",
                "agents_dir": base / "agents",
                "contracts_dir": base / "contracts" / ADDON_ID,
                "rules_file": base / "rules" / "HUMANIZER_GUARDRAILS.md",
                "config_toml": base / "config.toml",
                "agents_md": base / "AGENTS.md",
            }
        base = project_dir / ".codex"
        return {
            "base": base,
            "skills_dir": base / "skills",
            "agents_dir": base / "agents",
            "contracts_dir": base / "contracts" / ADDON_ID,
            "rules_file": base / "rules" / "HUMANIZER_GUARDRAILS.md",
            "config_toml": base / "config.toml",
            "agents_md": project_dir / "AGENTS.md",
        }

    if target == "cursor":
        cursor_root = (
            project_dir / ".cursor"
            if (scope == "project" or project_dir_explicit)
            else home_dir / ".cursor"
        )
        return {
            "root": cursor_root,
            "rule_file": cursor_root / "rules" / f"{ADDON_ID}.mdc",
            "mcp_file": cursor_root / "mcp.json",
        }

    if target == "copilot":
        gh_root = project_dir / ".github"
        return {
            "root": gh_root,
            "instructions_file": gh_root / "copilot-instructions.md",
            "agents_dir": gh_root / "agents",
        }

    raise ValueError(f"Unsupported target: {target}")


# ---------------------------------------------------------------------------
# Install Handlers
# ---------------------------------------------------------------------------

def install_antigravity(
    repo_root: Path,
    paths: dict[str, Path],
    python_exe: str,
    *,
    dry_run: bool,
) -> dict[str, Any]:
    bundle = paths["bundle"]
    ops: list[dict[str, Any]] = []
    plugin_src = repo_root / "plugins" / "antigravity"

    ops.append(atomic_copy_file(plugin_src / "plugin.json", bundle / "plugin.json", dry_run=dry_run))
    ops.append(atomic_copy_file(plugin_src / "README.md", bundle / "README.md", dry_run=dry_run))
    ops.append(merge_mcp_json(bundle / "mcp_config.json", python_exe, dry_run=dry_run))
    ops.append(
        atomic_write_text(
            bundle / "hooks.json",
            _render_hooks_json_with_python(plugin_src / "hooks.json", python_exe),
            dry_run=dry_run,
        )
    )

    guardrails_src = repo_root / "rules" / "HUMANIZER_GUARDRAILS.md"
    ops.append(atomic_copy_file(guardrails_src, bundle / "rules" / "HUMANIZER_GUARDRAILS.md", dry_run=dry_run))
    ops.append(atomic_copy_file(guardrails_src, bundle / "rules" / "AGENTS.md", dry_run=dry_run))

    for skill in SKILL_NAMES:
        ops.extend(sync_tree(repo_root / "skills" / skill, bundle / "skills" / skill, dry_run=dry_run))

    for agent in AGENT_NAMES:
        ops.append(atomic_copy_file(repo_root / "agents" / f"{agent}.md", bundle / "agents" / f"{agent}.md", dry_run=dry_run))
        ops.append(atomic_copy_file(repo_root / "agents" / f"{agent}.toml", bundle / "agents" / f"{agent}.toml", dry_run=dry_run))

    if (repo_root / "contracts").is_dir():
        ops.extend(sync_tree(repo_root / "contracts", bundle / "contracts", dry_run=dry_run))
    if (repo_root / "hooks").is_dir():
        ops.extend(sync_tree(repo_root / "hooks", bundle / "hooks", dry_run=dry_run))

    return {"target": "antigravity", "ok": True, "root": str(bundle), "operations": ops}


def install_claude(
    repo_root: Path,
    paths: dict[str, Path],
    python_exe: str,
    *,
    dry_run: bool,
) -> dict[str, Any]:
    ops: list[dict[str, Any]] = []
    plugin_src = repo_root / "plugins" / "claude-code"
    plugin_dir = paths["plugin_dir"]

    ops.append(
        atomic_copy_file(
            plugin_src / ".claude-plugin" / "plugin.json",
            plugin_dir / ".claude-plugin" / "plugin.json",
            dry_run=dry_run,
        )
    )
    ops.append(merge_mcp_json(plugin_dir / ".mcp.json", python_exe, dry_run=dry_run))
    ops.append(
        atomic_write_text(
            plugin_dir / "hooks" / "hooks.json",
            _render_hooks_json_with_python(plugin_src / "hooks" / "hooks.json", python_exe),
            dry_run=dry_run,
        )
    )
    ops.append(atomic_copy_file(plugin_src / "README.md", plugin_dir / "README.md", dry_run=dry_run))

    if (repo_root / "contracts").is_dir():
        ops.extend(sync_tree(repo_root / "contracts", plugin_dir / "contracts", dry_run=dry_run))
    if (repo_root / "hooks").is_dir():
        for item in sorted((repo_root / "hooks").glob("*.py")):
            ops.append(atomic_copy_file(item, plugin_dir / "hooks" / item.name, dry_run=dry_run))

    for skill in SKILL_NAMES:
        ops.extend(sync_tree(repo_root / "skills" / skill, paths["skills_dir"] / skill, dry_run=dry_run))

    for cmd in CLAUDE_COMMANDS:
        ops.append(atomic_copy_file(plugin_src / "commands" / cmd, paths["commands_dir"] / cmd, dry_run=dry_run))

    for agent in AGENT_NAMES:
        ops.append(atomic_copy_file(repo_root / "agents" / f"{agent}.md", paths["agents_dir"] / f"{agent}.md", dry_run=dry_run))

    ops.append(atomic_copy_file(repo_root / "rules" / "HUMANIZER_GUARDRAILS.md", paths["rules_file"], dry_run=dry_run))
    ops.append(merge_mcp_json(paths["mcp_file"], python_exe, dry_run=dry_run))
    claude_md_body = (plugin_src / "CLAUDE.md").read_text(encoding="utf-8")
    ops.append(merge_marked_markdown(paths["claude_md"], claude_md_body, dry_run=dry_run))

    return {"target": "claude", "ok": True, "root": str(paths["base"]), "operations": ops}


def install_codex(
    repo_root: Path,
    paths: dict[str, Path],
    python_exe: str,
    *,
    dry_run: bool,
) -> dict[str, Any]:
    ops: list[dict[str, Any]] = []
    plugin_src = repo_root / "plugins" / "codex"

    for skill in SKILL_NAMES:
        ops.extend(sync_tree(repo_root / "skills" / skill, paths["skills_dir"] / skill, dry_run=dry_run))

    for agent in AGENT_NAMES:
        ops.append(atomic_copy_file(repo_root / "agents" / f"{agent}.md", paths["agents_dir"] / f"{agent}.md", dry_run=dry_run))
        ops.append(atomic_copy_file(repo_root / "agents" / f"{agent}.toml", paths["agents_dir"] / f"{agent}.toml", dry_run=dry_run))

    if (repo_root / "contracts").is_dir():
        ops.extend(sync_tree(repo_root / "contracts", paths["contracts_dir"], dry_run=dry_run))
    if not (repo_root / "contracts" / "routing.toml").is_file():
        ops.append(
            atomic_write_text(
                paths["contracts_dir"] / "routing.toml",
                _default_codex_routing_toml(),
                dry_run=dry_run,
            )
        )

    ops.append(atomic_copy_file(repo_root / "rules" / "HUMANIZER_GUARDRAILS.md", paths["rules_file"], dry_run=dry_run))
    ops.append(merge_codex_config_toml(paths["config_toml"], python_exe, dry_run=dry_run))
    agents_md_body = (plugin_src / "AGENTS.md").read_text(encoding="utf-8")
    ops.append(merge_marked_markdown(paths["agents_md"], agents_md_body, dry_run=dry_run))

    return {"target": "codex", "ok": True, "root": str(paths["base"]), "operations": ops}


def install_cursor(
    repo_root: Path,
    paths: dict[str, Path],
    python_exe: str,
    *,
    dry_run: bool,
) -> dict[str, Any]:
    ops: list[dict[str, Any]] = []
    rule_src = repo_root / "plugins" / "cursor" / ".cursor" / "rules" / f"{ADDON_ID}.mdc"
    ops.append(atomic_copy_file(rule_src, paths["rule_file"], dry_run=dry_run))
    ops.append(merge_mcp_json(paths["mcp_file"], python_exe, dry_run=dry_run))
    return {"target": "cursor", "ok": True, "root": str(paths["root"]), "operations": ops}


def install_copilot(
    repo_root: Path,
    paths: dict[str, Path],
    _python_exe: str,
    *,
    dry_run: bool,
) -> dict[str, Any]:
    ops: list[dict[str, Any]] = []
    instr_body = (repo_root / "plugins" / "copilot" / "copilot-instructions.md").read_text(encoding="utf-8")
    ops.append(merge_marked_markdown(paths["instructions_file"], instr_body, dry_run=dry_run))
    for agent in AGENT_NAMES:
        ops.append(atomic_copy_file(repo_root / "agents" / f"{agent}.md", paths["agents_dir"] / f"{agent}.md", dry_run=dry_run))
    return {"target": "copilot", "ok": True, "root": str(paths["root"]), "operations": ops}


# ---------------------------------------------------------------------------
# Uninstall Handlers
# ---------------------------------------------------------------------------

def uninstall_antigravity(paths: dict[str, Path], *, dry_run: bool) -> dict[str, Any]:
    ops = [remove_path(paths["bundle"], dry_run=dry_run)]
    return {"target": "antigravity", "ok": True, "operations": ops}


def uninstall_claude(paths: dict[str, Path], *, dry_run: bool) -> dict[str, Any]:
    ops: list[dict[str, Any]] = [remove_path(paths["plugin_dir"], dry_run=dry_run)]
    for skill in SKILL_NAMES:
        ops.append(remove_path(paths["skills_dir"] / skill, dry_run=dry_run))
    for cmd in CLAUDE_COMMANDS:
        ops.append(remove_path(paths["commands_dir"] / cmd, dry_run=dry_run))
    for agent in AGENT_NAMES:
        ops.append(remove_path(paths["agents_dir"] / f"{agent}.md", dry_run=dry_run))
    ops.append(remove_path(paths["rules_file"], dry_run=dry_run))
    ops.append(unmerge_mcp_json(paths["mcp_file"], dry_run=dry_run))
    ops.append(unmerge_marked_markdown(paths["claude_md"], dry_run=dry_run))
    return {"target": "claude", "ok": True, "operations": ops}


def uninstall_codex(paths: dict[str, Path], *, dry_run: bool) -> dict[str, Any]:
    ops: list[dict[str, Any]] = []
    for skill in SKILL_NAMES:
        ops.append(remove_path(paths["skills_dir"] / skill, dry_run=dry_run))
    for agent in AGENT_NAMES:
        ops.append(remove_path(paths["agents_dir"] / f"{agent}.md", dry_run=dry_run))
        ops.append(remove_path(paths["agents_dir"] / f"{agent}.toml", dry_run=dry_run))
    ops.append(remove_path(paths["contracts_dir"], dry_run=dry_run))
    ops.append(remove_path(paths["rules_file"], dry_run=dry_run))
    ops.append(unmerge_codex_config_toml(paths["config_toml"], dry_run=dry_run))
    ops.append(unmerge_marked_markdown(paths["agents_md"], dry_run=dry_run))
    return {"target": "codex", "ok": True, "operations": ops}


def uninstall_cursor(paths: dict[str, Path], *, dry_run: bool) -> dict[str, Any]:
    ops = [
        remove_path(paths["rule_file"], dry_run=dry_run),
        unmerge_mcp_json(paths["mcp_file"], dry_run=dry_run),
    ]
    return {"target": "cursor", "ok": True, "operations": ops}


def uninstall_copilot(paths: dict[str, Path], *, dry_run: bool) -> dict[str, Any]:
    ops: list[dict[str, Any]] = [unmerge_marked_markdown(paths["instructions_file"], dry_run=dry_run)]
    for agent in AGENT_NAMES:
        ops.append(remove_path(paths["agents_dir"] / f"{agent}.md", dry_run=dry_run))
    return {"target": "copilot", "ok": True, "operations": ops}


# ---------------------------------------------------------------------------
# Verification Handlers
# ---------------------------------------------------------------------------

def probe_mcp_entrypoint(python_exe: str, repo_root: Path) -> dict[str, Any]:
    """Verify `prose_humanizer.mcp_server` is reachable via `python_exe` (or repo src fallback)."""
    probe_code = "import prose_humanizer.mcp_server as m; print(len(m.TOOL_DEFINITIONS))"
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        proc = subprocess.run(
            [python_exe, "-B", "-c", probe_code],
            capture_output=True,
            text=True,
            timeout=15,
            env=env,
        )
        if proc.returncode == 0:
            return {
                "reachable": True,
                "mode": "installed_package",
                "python_exe": python_exe,
                "tool_count": int(proc.stdout.strip()) if proc.stdout.strip().isdigit() else None,
            }
    except OSError as exc:
        return {"reachable": False, "python_exe": python_exe, "error": str(exc)}

    # Fallback check with repo `src/` on PYTHONPATH for editable/uninstalled checkouts
    src_dir = repo_root / "src"
    if src_dir.is_dir():
        env_fb = env.copy()
        prior = env_fb.get("PYTHONPATH", "")
        env_fb["PYTHONPATH"] = str(src_dir) + (os.pathsep + prior if prior else "")
        try:
            proc_fb = subprocess.run(
                [python_exe, "-B", "-c", probe_code],
                capture_output=True,
                text=True,
                timeout=15,
                env=env_fb,
            )
            if proc_fb.returncode == 0:
                return {
                    "reachable": True,
                    "mode": "repo_src_fallback",
                    "python_exe": python_exe,
                    "tool_count": int(proc_fb.stdout.strip()) if proc_fb.stdout.strip().isdigit() else None,
                    "hint": "Run `pip install -e .` so external clients can run `python -m prose_humanizer mcp-serve` without PYTHONPATH.",
                }
        except OSError as exc:
            return {"reachable": False, "python_exe": python_exe, "error": str(exc)}

    return {
        "reachable": False,
        "python_exe": python_exe,
        "error": "Could not import prose_humanizer.mcp_server",
    }


def _check_json_file(path: Path, *, expect_mcp_entry: bool = False) -> list[str]:
    if not path.is_file():
        return [f"Missing JSON file: {path}"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"Invalid JSON in {path}: {exc}"]
    if expect_mcp_entry:
        servers = data.get("mcpServers") if isinstance(data, dict) else None
        if not isinstance(servers, dict) or ADDON_ID not in servers:
            return [f"{path}: Missing mcpServers['{ADDON_ID}'] entry"]
    return []


def _check_toml_file(path: Path, *, expect_codex_mcp: bool = False) -> list[str]:
    if not path.is_file():
        return [f"Missing TOML file: {path}"]
    try:
        data = parse_toml_text(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"Invalid TOML in {path}: {exc}"]
    if expect_codex_mcp:
        mcp_tbl = data.get("mcp_servers") if isinstance(data, dict) else None
        has_key = isinstance(mcp_tbl, dict) and CODEX_MCP_KEY in mcp_tbl
        if not has_key and f"mcp_servers.{CODEX_MCP_KEY}" not in data:
            return [f"{path}: Missing [mcp_servers.{CODEX_MCP_KEY}] block"]
    return []


def verify_target(
    target: str,
    paths: dict[str, Path],
    mcp_probe: dict[str, Any],
) -> dict[str, Any]:
    errors: list[str] = []

    if target == "antigravity":
        bundle = paths["bundle"]
        errors.extend(_check_json_file(bundle / "plugin.json"))
        errors.extend(_check_json_file(bundle / "mcp_config.json", expect_mcp_entry=True))
        errors.extend(_check_json_file(bundle / "hooks.json"))
        for rule_name in ("HUMANIZER_GUARDRAILS.md", "AGENTS.md"):
            if not (bundle / "rules" / rule_name).is_file():
                errors.append(f"Missing rule file: {bundle / 'rules' / rule_name}")
        for skill in SKILL_NAMES:
            errors.extend(validate_skill_dir(bundle / "skills" / skill))
        for agent in AGENT_NAMES:
            if not (bundle / "agents" / f"{agent}.md").is_file():
                errors.append(f"Missing agent markdown: {bundle / 'agents' / f'{agent}.md'}")
            errors.extend(_check_toml_file(bundle / "agents" / f"{agent}.toml"))
        if (bundle / "contracts").is_dir():
            for toml_file in sorted((bundle / "contracts").glob("*.toml")):
                errors.extend(_check_toml_file(toml_file))

    elif target == "claude":
        plugin_dir = paths["plugin_dir"]
        errors.extend(_check_json_file(plugin_dir / ".claude-plugin" / "plugin.json"))
        errors.extend(_check_json_file(plugin_dir / ".mcp.json", expect_mcp_entry=True))
        errors.extend(_check_json_file(plugin_dir / "hooks" / "hooks.json"))
        errors.extend(_check_json_file(paths["mcp_file"], expect_mcp_entry=True))
        if not paths["rules_file"].is_file():
            errors.append(f"Missing rule file: {paths['rules_file']}")
        if not paths["claude_md"].is_file() or MD_BEGIN_MARKER not in paths["claude_md"].read_text(encoding="utf-8"):
            errors.append(f"Missing delimited block in {paths['claude_md']}")
        for skill in SKILL_NAMES:
            errors.extend(validate_skill_dir(paths["skills_dir"] / skill))
        for cmd in CLAUDE_COMMANDS:
            if not (paths["commands_dir"] / cmd).is_file():
                errors.append(f"Missing Claude slash command: {paths['commands_dir'] / cmd}")
        for agent in AGENT_NAMES:
            if not (paths["agents_dir"] / f"{agent}.md").is_file():
                errors.append(f"Missing Claude agent: {paths['agents_dir'] / f'{agent}.md'}")

    elif target == "codex":
        errors.extend(_check_toml_file(paths["config_toml"], expect_codex_mcp=True))
        errors.extend(_check_toml_file(paths["contracts_dir"] / "routing.toml"))
        if not paths["rules_file"].is_file():
            errors.append(f"Missing rule file: {paths['rules_file']}")
        if not paths["agents_md"].is_file() or MD_BEGIN_MARKER not in paths["agents_md"].read_text(encoding="utf-8"):
            errors.append(f"Missing delimited block in {paths['agents_md']}")
        for skill in SKILL_NAMES:
            errors.extend(validate_skill_dir(paths["skills_dir"] / skill))
        for agent in AGENT_NAMES:
            if not (paths["agents_dir"] / f"{agent}.md").is_file():
                errors.append(f"Missing Codex agent markdown: {paths['agents_dir'] / f'{agent}.md'}")
            errors.extend(_check_toml_file(paths["agents_dir"] / f"{agent}.toml"))

    elif target == "cursor":
        if not paths["rule_file"].is_file():
            errors.append(f"Missing Cursor MDC rule: {paths['rule_file']}")
        errors.extend(_check_json_file(paths["mcp_file"], expect_mcp_entry=True))

    elif target == "copilot":
        if not paths["instructions_file"].is_file():
            errors.append(f"Missing Copilot instructions: {paths['instructions_file']}")
        else:
            txt = paths["instructions_file"].read_text(encoding="utf-8")
            if MD_BEGIN_MARKER not in txt or MD_END_MARKER not in txt:
                errors.append(f"Missing delimited markers in {paths['instructions_file']}")
        for agent in AGENT_NAMES:
            if not (paths["agents_dir"] / f"{agent}.md").is_file():
                errors.append(f"Missing Copilot agent: {paths['agents_dir'] / f'{agent}.md'}")

    if not mcp_probe.get("reachable"):
        errors.append(f"MCP entrypoint unreachable: {mcp_probe.get('error', 'unknown error')}")

    return {
        "target": target,
        "ok": len(errors) == 0,
        "errors": errors,
        "mcp_entrypoint": mcp_probe,
    }


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------

def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="install_addon.py",
        description="Install, verify, or uninstall Academic Prose Humanizer v3.0 add-on packs across Antigravity, Claude Code, OpenAI Codex, Cursor, and GitHub Copilot.",
    )
    parser.add_argument(
        "--target",
        required=True,
        choices=(*ALL_TARGETS, "all"),
        help="Runtime target to install/verify/uninstall.",
    )
    parser.add_argument(
        "--scope",
        choices=("user", "project"),
        default="user",
        help="Install scope: 'user' (home config dirs) or 'project' (workspace-local dirs). Default: user.",
    )
    parser.add_argument(
        "--home-dir",
        type=str,
        default=None,
        help="Override home directory (useful for isolated tests or portable profiles).",
    )
    parser.add_argument(
        "--project-dir",
        type=str,
        default=None,
        help="Target project directory for project-scoped configs, Cursor rules, and GitHub Copilot .github/.",
    )
    parser.add_argument(
        "--python-exe",
        type=str,
        default=None,
        help="Python executable written into MCP & hook configs (defaults to current sys.executable).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Plan operations without writing or deleting any files.",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--verify",
        action="store_true",
        help="Verify installed files, JSON/TOML syntax, AgentSkills frontmatter, and MCP reachability.",
    )
    mode_group.add_argument(
        "--uninstall",
        action="store_true",
        help="Cleanly remove only files and delimited config blocks installed by this script.",
    )
    return parser


def run_cli(argv: list[str] | None = None) -> tuple[int, dict[str, Any]]:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    repo_root = get_repo_root()
    home_dir = Path(args.home_dir).expanduser().resolve() if args.home_dir else Path.home().resolve()
    project_dir_explicit = args.project_dir is not None
    project_dir = Path(args.project_dir).expanduser().resolve() if args.project_dir else Path.cwd().resolve()
    python_exe = args.python_exe or sys.executable

    targets = list(ALL_TARGETS) if args.target == "all" else [args.target]
    action = "verify" if args.verify else ("uninstall" if args.uninstall else "install")

    install_dispatch = {
        "antigravity": install_antigravity,
        "claude": install_claude,
        "codex": install_codex,
        "cursor": install_cursor,
        "copilot": install_copilot,
    }
    uninstall_dispatch = {
        "antigravity": uninstall_antigravity,
        "claude": uninstall_claude,
        "codex": uninstall_codex,
        "cursor": uninstall_cursor,
        "copilot": uninstall_copilot,
    }

    results: list[dict[str, Any]] = []
    overall_ok = True
    mcp_probe = probe_mcp_entrypoint(python_exe, repo_root) if action == "verify" else None

    for tgt in targets:
        paths = resolve_target_paths(
            tgt,
            scope=args.scope,
            home_dir=home_dir,
            project_dir=project_dir,
            project_dir_explicit=project_dir_explicit,
        )
        try:
            if action == "install":
                res = install_dispatch[tgt](repo_root, paths, python_exe, dry_run=args.dry_run)
            elif action == "uninstall":
                res = uninstall_dispatch[tgt](paths, dry_run=args.dry_run)
            else:
                res = verify_target(tgt, paths, mcp_probe or {"reachable": False})
        except Exception as exc:
            res = {"target": tgt, "ok": False, "errors": [str(exc)]}
        if not res.get("ok"):
            overall_ok = False
        results.append(res)

    payload = {
        "ok": overall_ok,
        "action": action,
        "scope": args.scope,
        "dry_run": bool(args.dry_run),
        "targets": targets,
        "home_dir": str(home_dir),
        "project_dir": str(project_dir),
        "python_exe": python_exe,
        "results": results,
    }
    return (0 if overall_ok else 1), payload


def main(argv: list[str] | None = None) -> int:
    code, payload = run_cli(argv)
    print(json.dumps(payload, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
