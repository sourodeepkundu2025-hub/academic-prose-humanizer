# Academic Prose Humanizer — Claude Code Plugin Pack

Drop-in **Claude Code** plugin providing:
- `.claude-plugin/plugin.json` manifest & `.mcp.json` (`21`-tool local stdio MCP server)
- Lifecycle guard hooks (`hooks/hooks.json` wired to `pre_invocation_route.py`, `pre_write_lock_guard.py`, `post_rewrite_gate.py`)
- 4 Slash commands: `/humanize`, `/detect-ai`, `/turnitin-fix`, `/humanize-swarm`
- 4 AgentSkills packages (`academic-prose-humanizer`, `turnitin-report-remediator`, `ai-prose-auditor`, `editorial-humanizer-swarm`)
- 5 Editorial Team subagents (`diagnostician`, `structural-rewriter`, `semantic-critic`, `voice-editor`, `blind-auditor`)
- Non-destructive `CLAUDE.md` guardrail block

## One-Command Install

```bash
pip install -e .

# User-wide install (~/.claude/ + ~/.claude/mcp_servers.json)
python scripts/install_addon.py --target claude --scope user

# Or project-local install (<project>/.claude/ + <project>/.mcp.json + <project>/CLAUDE.md)
python scripts/install_addon.py --target claude --scope project --project-dir .

# Verify installation
python scripts/install_addon.py --target claude --verify
```

Existing MCP servers, custom slash commands, subagents, and pre-existing `CLAUDE.md` sections are backed up (`.bak`) and preserved verbatim.

## Uninstall

```bash
python scripts/install_addon.py --target claude --uninstall
```
