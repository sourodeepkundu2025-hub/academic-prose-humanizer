# Academic Prose Humanizer — OpenAI Codex Plugin Pack

Drop-in **OpenAI Codex** integration bundling:
- `[mcp_servers.academic_prose_humanizer]` TOML configuration (`config.toml`) wired to the 21-tool stdio MCP server
- 4 AgentSkills packages installed under `~/.codex/skills/` (or `<project>/.codex/skills/`)
- 5 declarative `.toml` + `.md` Editorial Team agent contracts under `~/.codex/agents/`
- `contracts/routing.toml` & harness contracts under `~/.codex/contracts/academic-prose-humanizer/`
- Non-destructive `AGENTS.md` instruction block

## One-Command Install

```bash
pip install -e .

# User-wide install (~/.codex/)
python scripts/install_addon.py --target codex --scope user

# Or project-local install (<project>/.codex/ + <project>/AGENTS.md)
python scripts/install_addon.py --target codex --scope project --project-dir .

# Verify TOML syntax, skills, agents, and MCP reachability
python scripts/install_addon.py --target codex --verify
```

Existing `~/.codex/config.toml` and `AGENTS.md` files are backed up (`.bak`) before merging and remain 100% intact.

## Uninstall

```bash
python scripts/install_addon.py --target codex --uninstall
```
