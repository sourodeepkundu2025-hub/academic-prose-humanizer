# Academic Prose Humanizer — Cursor Plugin Pack

Drop-in **Cursor** rules and MCP server configuration:
- `.cursor/rules/academic-prose-humanizer.mdc` (contextual rule scoped to scholarly manuscripts `.tex`, `.md`, `.txt`, `.docx`)
- `.cursor/mcp.json` exposing all 21 local stdio MCP tools (`6` `harness_*` + `15` `local_*`)

## One-Command Install

```bash
pip install -e .

# Project-local Cursor install (<project>/.cursor/)
python scripts/install_addon.py --target cursor --scope project --project-dir .

# Or user-wide Cursor install (~/.cursor/)
python scripts/install_addon.py --target cursor --scope user

# Verify JSON syntax, rule file, and MCP entrypoint
python scripts/install_addon.py --target cursor --verify --project-dir .
```

Pre-existing `.cursor/mcp.json` entries and unrelated `.cursor/rules/*.mdc` files are backed up (`.bak`) and never modified or removed.

## Uninstall

```bash
python scripts/install_addon.py --target cursor --uninstall --project-dir .
```
