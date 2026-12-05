# Security Policy

## Supported Versions

Security fixes are backported to the current minor release line:

| Version | Supported |
|---|---|
| `2.0.x` | Yes |
| `1.0.x` | Security fixes only (upgrade to `2.0.x` recommended) |

## Security & Privacy Architecture

`academic-prose-humanizer` is designed specifically for unpublished academic
manuscripts, peer-review drafts, and institutional Turnitin reports where data
confidentiality matters:

1. **Zero-Network Offline Default:** Core Mode A ingestion, Mode B detection,
   `D1`–`D10` invariant verification, grammar/similarity auditing, local SQLite
   history, the stdio MCP server, and `deterministic_offline` structural-lite
   rewriting make **zero** outbound network requests.
2. **Localhost-Only Web Studio:** `prose-humanize serve` binds strictly to
   `127.0.0.1` by default, applies `Content-Security-Policy`,
   `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, and
   `Referrer-Policy: no-referrer`, loads zero external CDNs/fonts/analytics,
   enforces a 25 MB request cap, and blocks static path traversal (`403`/`404`).
3. **Never-Persisted API Keys:** Optional BYO-LLM keys (`GEMINI_API_KEY`,
   `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_COMPAT_API_KEY`) passed via
   environment variables or Web Studio session inputs are kept strictly in
   memory. Keys are redacted from error messages, excluded from HTTP responses
   and access logs, and stripped before writing records to SQLite history.
4. **Temporary Turnitin Upload Hygiene:** Turnitin PDFs uploaded to
   `POST /api/turnitin/ingest` are written into an isolated temporary directory
   for parsing and immediately removed upon completion.
5. **No Hidden Obfuscation Payloads:** The engine never injects zero-width
   Unicode characters, homoglyph substitutions, invisible prompt-injection
   payloads, or fabricated citations.

## Safe Deployment Guidelines

- **Do not expose port `8765` directly to the public internet** without a
  reverse proxy, TLS, and authentication layer. The Local Web Studio is built for
  trusted single-user localhost operation (`127.0.0.1:8765`).
- **Keep private manuscripts and Turnitin PDFs out of Git commits.** The
  repository `.gitignore` ignores `*.pdf`, `.env`, `*.db`, and `private/` by
  default.
- **Prefer air-gapped or local Ollama inference** for embargoed clinical,
  biomedical, or double-blind peer-review manuscripts.

## Reporting a Vulnerability

Please **do not** report security vulnerabilities through public GitHub issues.

Instead, use **GitHub Private Vulnerability Reporting** (*Security* tab ->
*Report a vulnerability*) on this repository and include:

- A clear description of the vulnerability and affected module/endpoint
- Steps to reproduce or a minimal proof of concept
- Any suggested remediation or mitigation

Maintainers aim to acknowledge reports within **72 hours** and provide a
remediation timeline or patch as quickly as possible.
