# Academic Prose Humanizer — GitHub Copilot Pack

Drop-in **GitHub Copilot** instructions and custom agent profiles:
- Non-destructively merges a delimited `<!-- BEGIN/END academic-prose-humanizer -->` block into `.github/copilot-instructions.md`
- Installs all 5 AI Editorial Team role agents under `.github/agents/` (`diagnostician.md`, `structural-rewriter.md`, `semantic-critic.md`, `voice-editor.md`, `blind-auditor.md`)

## One-Command Install

```bash
pip install -e .

# Install into your repository's .github/ directory
python scripts/install_addon.py --target copilot --project-dir .

# Verify installed instructions, agent files, and CLI/MCP entrypoint
python scripts/install_addon.py --target copilot --verify --project-dir .
```

Pre-existing `.github/copilot-instructions.md` content outside the `academic-prose-humanizer` markers is backed up (`.bak`) and preserved verbatim on both install and uninstall.

## Uninstall

```bash
python scripts/install_addon.py --target copilot --uninstall --project-dir .
```
