# Contributing to Academic Prose Humanizer

Thank you for helping improve open-source, scientifically faithful academic
editing tooling. Contributions of bug fixes, format parsers, provider adapters,
invariant rules, tests, documentation, and benchmark reproductions are welcome.

## Design Principles (Please Read Before Opening a PR)

1. **Zero Mandatory Core Dependencies:** Everything inside core
   `src/prose_humanizer/` (Mode B detection, `D1`–`D10` invariants, sentinel
   freezing, `.tex`/`.md`/`.txt`/OOXML `.docx` patching, providers, closed-loop
   rewriter, batch, SQLite history, Local Web Studio, and stdio MCP server)
   must run on **Python 3.10+ standard library only**. Optional features belong
   behind optional extras (`[pdf]`, `[neural]`) with graceful fallbacks.
2. **Never Corrupt Scientific Meaning:** Every rewriting rule or provider change
   must preserve all `D1`–`D10` invariants (LaTeX commands, math, inequalities,
   numbers/units, acronyms/standards, polarity, clause completeness, and
   cryptographic SHA-256 clean-sentence locks).
3. **No Word-Spinning or Integrity-Violating Hacks:** Pull requests that add
   1:1 WordNet synonym spinners, zero-width/homoglyph Unicode obfuscation,
   deliberate typo insertion, or auto-fabricated citations will be rejected.
4. **Honest Measurement Over Hype:** Mode B is an empirically calibrated offline
   proxy, never an official Turnitin guarantee. Benchmarks must be reproducible
   from public or portable synthetic fixtures.
5. **Strict Privacy Hygiene:** Never commit private manuscripts, personal
   Turnitin PDFs, real API keys, or machine-specific absolute paths.

## Local Development Setup

```bash
git clone https://github.com/academic-prose-humanizer/academic-prose-humanizer.git
cd academic-prose-humanizer

python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1

# Editable install (zero required deps; add [pdf] for Turnitin PDF parsing)
pip install -e ".[dev]"
```

## Running the Test Suite

Always run both bytecode compilation and the portable `unittest` suite before
submitting a pull request:

```bash
python -m compileall -q src tests examples
PROSE_HUMANIZER_PORTABLE_TESTS=1 python -B -m unittest discover -s tests -v
```

Also verify the offline CLI smoke checks on `examples/`:

```bash
prose-humanize providers
prose-humanize detect examples/sample_paper.tex --mode zero_ml
prose-humanize grammar examples/sample_manuscript.md
python examples/sdk_quickstart.py
```

## Code Style & Testing Expectations

- Follow PEP 8, clear type annotations (`from __future__ import annotations`),
  and small, testable functions.
- Never log, return, or persist user API keys in any code path, exception
  handler, or SQLite metadata field.
- Include deterministic unit tests in `tests/` for every new invariant rule,
  parser edge case, REST endpoint, CLI command, or MCP tool. All new tests must
  pass offline under `PROSE_HUMANIZER_PORTABLE_TESTS=1` with zero external API
  calls.
- Update the relevant guide in `docs/` (`API_REFERENCE.md`, `PROVIDERS.md`,
  `TURNITIN_MODES.md`, `ARCHITECTURE.md`) when adding public APIs or flags.

## Pull Request Checklist

- [ ] Portable test suite passes (`PROSE_HUMANIZER_PORTABLE_TESTS=1 python -B -m unittest discover -s tests -v`).
- [ ] Zero mandatory third-party packages added to `pyproject.toml` `dependencies`.
- [ ] Zero private paths, personal credentials, or real API keys in diff.
- [ ] Documentation and `examples/` updated if CLI/SDK/REST/MCP contracts changed.
- [ ] PR description explains *why* the change is needed and includes reproduction
      commands or before/after evidence.
