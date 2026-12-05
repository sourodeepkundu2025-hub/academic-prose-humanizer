# Academic Prose Humanizer — Antigravity Plugin Pack

Drop-in standalone **Google Antigravity** plugin bundle packaging:
- **Global Guardrails:** `rules/AGENTS.md` & `rules/HUMANIZER_GUARDRAILS.md`
- **4 Portable Skills:** `academic-prose-humanizer`, `turnitin-report-remediator`, `ai-prose-auditor`, `editorial-humanizer-swarm`
- **5 Editorial Team Agents:** `diagnostician`, `structural-rewriter`, `semantic-critic`, `voice-editor`, `blind-auditor`
- **Declarative Contracts (`contracts/*.toml`) & Lifecycle Hooks (`hooks.json` + `hooks/*.py`)**
- **21-Tool Local Stdio MCP Server (`mcp_config.json`)** powered by `python -B -m prose_humanizer mcp-serve`

## One-Command Install

```bash
# Install the package first (zero mandatory dependencies)
pip install -e .

# User-wide install (~/.gemini/config/plugins/academic-prose-humanizer/)
python scripts/install_addon.py --target antigravity --scope user

# Or workspace-local install (<project>/.gemini/plugins/academic-prose-humanizer/)
python scripts/install_addon.py --target antigravity --scope project --project-dir .

# Verify installation, JSON/TOML syntax, skills, and MCP entrypoint
python scripts/install_addon.py --target antigravity --verify
```

## Uninstall

```bash
python scripts/install_addon.py --target antigravity --uninstall
```

Uninstalling removes only the `academic-prose-humanizer` plugin folder and never alters sibling user plugins or `~/.gemini/config/config.json`.
