"""Comprehensive unit & integration tests for the v3.0 Cross-Platform LLM Add-On Pack & Installer.

Covers:
  1. JSON/TOML validation of all manifests in `plugins/` and `agents/*.toml`
  2. AgentSkills frontmatter + quick_validate.py rules + relative link integrity on all 4 `skills/*/SKILL.md`
  3. Public-safety hygiene scan across all add-on assets (zero local personal paths, emails, or `<`/`>` in skill descriptions)
  4. Full lifecycle tests (`--dry-run` -> install -> idempotent re-install -> `--verify` -> `--uninstall`)
     for ALL 5 targets (`antigravity`, `claude`, `codex`, `cursor`, `copilot`) plus `all`, across both
     `user` and `project` scopes in isolated `TemporaryDirectory` environments
  5. Strict preservation of unrelated pre-existing user MCP servers, TOML configs, rules, skills,
     agents, `CLAUDE.md`, `AGENTS.md`, and `.github/copilot-instructions.md` plus `.bak` backup creation
  6. Fail-closed refusal on corrupt existing JSON/TOML user configs and CLI subprocess smoke check
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALLER_PATH = REPO_ROOT / "scripts" / "install_addon.py"


def _load_installer_module():
    spec = importlib.util.spec_from_file_location("install_addon", str(INSTALLER_PATH))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


installer = _load_installer_module()


class TestV3ManifestsAndSkills(unittest.TestCase):
    """Validate all repo rules, skills, agents, and multi-runtime plugin manifests."""

    def test_rules_guardrails_present_and_within_budget(self) -> None:
        guardrails = REPO_ROOT / "rules" / "HUMANIZER_GUARDRAILS.md"
        self.assertTrue(guardrails.is_file())
        content = guardrails.read_text(encoding="utf-8")
        # Antigravity rule per-file limit is 24,000 bytes
        self.assertLess(len(content.encode("utf-8")), 24000)
        for token in (
            "harness_start_session",
            "harness_next_span",
            "harness_submit_candidate",
            "harness_record_audit",
            "harness_apply_and_certify",
            "harness_validate_contracts",
            "D1",
            "D10",
            "SHA-256",
            "OFFLINE_PROXY_DISCLAIMER",
            "readability",
            "purpose",
            "strength",
            "voice_policy",
            "freeze_terms",
            "locked_sentences",
            "turnitin_report",
        ):
            self.assertIn(token, content)

    def test_all_four_skills_pass_agentskills_quick_validate(self) -> None:
        expected_skills = (
            "academic-prose-humanizer",
            "turnitin-report-remediator",
            "ai-prose-auditor",
            "editorial-humanizer-swarm",
        )
        for skill_name in expected_skills:
            skill_dir = REPO_ROOT / "skills" / skill_name
            self.assertTrue(skill_dir.is_dir(), f"Missing skill dir: {skill_dir}")
            errors = installer.validate_skill_dir(skill_dir)
            self.assertEqual(errors, [], f"Skill validation failed for {skill_name}: {errors}")

        # Verify all 4 deep references and 2 eval JSON suites under academic-prose-humanizer
        main_skill = REPO_ROOT / "skills" / "academic-prose-humanizer"
        for ref_name in (
            "humanization_science.md",
            "turnitin_and_locks.md",
            "defect_guardrails.md",
            "event_harness_protocol.md",
        ):
            ref_file = main_skill / "references" / ref_name
            self.assertTrue(ref_file.is_file(), f"Missing reference: {ref_file}")
            self.assertGreater(len(ref_file.read_text(encoding="utf-8").strip()), 500)

        cases = json.loads((main_skill / "evals" / "cases.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases.get("cases", [])), 5)
        triggers = json.loads((main_skill / "evals" / "trigger_evals.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(triggers.get("trigger_cases", [])), 8)
        self.assertTrue(any(tc["should_trigger"] is False for tc in triggers["trigger_cases"]))

    def test_all_five_editorial_agents_dual_md_and_toml(self) -> None:
        roles = (
            "diagnostician",
            "structural-rewriter",
            "semantic-critic",
            "voice-editor",
            "blind-auditor",
        )
        for role in roles:
            md_path = REPO_ROOT / "agents" / f"{role}.md"
            toml_path = REPO_ROOT / "agents" / f"{role}.toml"
            self.assertTrue(md_path.is_file(), f"Missing {md_path}")
            self.assertTrue(toml_path.is_file(), f"Missing {toml_path}")

            md_text = md_path.read_text(encoding="utf-8")
            self.assertTrue(md_text.startswith("---\n"), f"{md_path} must start with YAML frontmatter")
            self.assertIn(f"name: {role}", md_text)

            toml_raw = toml_path.read_text(encoding="utf-8")
            parsed = tomllib.loads(toml_raw) if tomllib else installer.parse_toml_text(toml_raw)
            self.assertEqual(parsed["agent"]["name"], role)
            self.assertEqual(parsed["agent"]["prompt_file"], f"{role}.md")
            self.assertIn("allowed", parsed["tools"])
            self.assertGreater(len(parsed["tools"]["allowed"]), 0)

        # Separation of duties: structural-rewriter cannot record audit; blind-auditor cannot submit candidate
        rewriter_toml = tomllib.loads((REPO_ROOT / "agents" / "structural-rewriter.toml").read_text(encoding="utf-8"))
        auditor_toml = tomllib.loads((REPO_ROOT / "agents" / "blind-auditor.toml").read_text(encoding="utf-8"))
        self.assertFalse(rewriter_toml["permissions"]["can_record_audit"])
        self.assertFalse(auditor_toml["permissions"]["can_submit_candidates"])
        self.assertTrue(auditor_toml["permissions"]["can_record_audit"])

    def test_all_plugin_json_and_toml_manifests_parse_cleanly(self) -> None:
        # 1. Antigravity plugin.json (strict allowed top-level keys)
        ag_plugin = json.loads((REPO_ROOT / "plugins" / "antigravity" / "plugin.json").read_text(encoding="utf-8"))
        allowed_ag_keys = {
            "name", "displayName", "description", "version", "author",
            "homepage", "repository", "suggestedPrompts", "logo", "disabled",
        }
        self.assertTrue(set(ag_plugin.keys()).issubset(allowed_ag_keys))
        self.assertEqual(ag_plugin["name"], "academic-prose-humanizer")
        self.assertEqual(len(ag_plugin["suggestedPrompts"]), 3)

        # 2. All JSON MCP & hook manifests across Antigravity, Claude Code, Cursor
        json_files = [
            REPO_ROOT / "plugins" / "antigravity" / "mcp_config.json",
            REPO_ROOT / "plugins" / "antigravity" / "hooks.json",
            REPO_ROOT / "plugins" / "claude-code" / ".claude-plugin" / "plugin.json",
            REPO_ROOT / "plugins" / "claude-code" / ".mcp.json",
            REPO_ROOT / "plugins" / "claude-code" / "hooks" / "hooks.json",
            REPO_ROOT / "plugins" / "cursor" / ".cursor" / "mcp.json",
        ]
        for jf in json_files:
            self.assertTrue(jf.is_file(), f"Missing manifest: {jf}")
            parsed = json.loads(jf.read_text(encoding="utf-8"))
            self.assertIsInstance(parsed, dict)

        for mcp_jf in (
            REPO_ROOT / "plugins" / "antigravity" / "mcp_config.json",
            REPO_ROOT / "plugins" / "claude-code" / ".mcp.json",
            REPO_ROOT / "plugins" / "cursor" / ".cursor" / "mcp.json",
        ):
            parsed = json.loads(mcp_jf.read_text(encoding="utf-8"))
            entry = parsed["mcpServers"]["academic-prose-humanizer"]
            self.assertEqual(entry["args"], ["-B", "-m", "prose_humanizer", "mcp-serve"])

        # 3. Claude Code slash commands & CLAUDE.md
        for cmd in ("humanize.md", "detect-ai.md", "turnitin-fix.md", "humanize-swarm.md"):
            self.assertTrue((REPO_ROOT / "plugins" / "claude-code" / "commands" / cmd).is_file())
        self.assertTrue((REPO_ROOT / "plugins" / "claude-code" / "CLAUDE.md").is_file())

        # 4. Codex config.toml & AGENTS.md
        codex_toml_raw = (REPO_ROOT / "plugins" / "codex" / "config.toml").read_text(encoding="utf-8")
        codex_parsed = tomllib.loads(codex_toml_raw) if tomllib else installer.parse_toml_text(codex_toml_raw)
        self.assertIn("academic_prose_humanizer", codex_parsed["mcp_servers"])
        self.assertEqual(
            codex_parsed["mcp_servers"]["academic_prose_humanizer"]["args"],
            ["-B", "-m", "prose_humanizer", "mcp-serve"],
        )
        self.assertTrue((REPO_ROOT / "plugins" / "codex" / "AGENTS.md").is_file())

        # 5. Cursor MDC rule & Copilot instructions
        mdc_text = (
            REPO_ROOT / "plugins" / "cursor" / ".cursor" / "rules" / "academic-prose-humanizer.mdc"
        ).read_text(encoding="utf-8")
        self.assertTrue(mdc_text.startswith("---\n"))
        self.assertIn("globs:", mdc_text)
        self.assertTrue((REPO_ROOT / "plugins" / "copilot" / "copilot-instructions.md").is_file())

        # 6. All 5 plugin READMEs exist
        for rt in ("antigravity", "claude-code", "codex", "cursor", "copilot"):
            self.assertTrue((REPO_ROOT / "plugins" / rt / "README.md").is_file())

    def test_public_safety_hygiene_across_addon_files(self) -> None:
        scan_roots = [
            REPO_ROOT / "rules",
            REPO_ROOT / "skills",
            REPO_ROOT / "agents",
            REPO_ROOT / "plugins",
            REPO_ROOT / "scripts" / "install_addon.py",
        ]
        forbidden_patterns = [
            re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+", re.IGNORECASE),
            re.compile(r"[A-Za-z]:/Users/[A-Za-z0-9._-]+", re.IGNORECASE),
            re.compile(r"(?<![A-Za-z0-9_])/Users/[A-Za-z0-9._-]+", re.IGNORECASE),
            re.compile(
                r"\b[A-Za-z0-9._%+-]+@(?!example\.(?:com|org|net)\b|users\.noreply\.github\.com\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
                re.IGNORECASE,
            ),
        ]
        checked_files = 0
        for root in scan_roots:
            files = [root] if root.is_file() else [p for p in root.rglob("*") if p.is_file()]
            for f in files:
                if "__pycache__" in f.parts or f.suffix == ".pyc":
                    continue
                checked_files += 1
                text = f.read_text(encoding="utf-8")
                for pat in forbidden_patterns:
                    self.assertIsNone(
                        pat.search(text),
                        f"Public-safety hygiene violation ({pat.pattern}) found in {f}",
                    )
        self.assertGreaterEqual(checked_files, 35)


class TestV3AddonInstallerLifecycle(unittest.TestCase):
    """End-to-end isolated lifecycle tests for all 5 targets + all."""

    def _run(self, *args: str) -> tuple[int, dict]:
        return installer.run_cli(list(args))

    def test_antigravity_user_and_project_lifecycle(self) -> None:
        for scope in ("user", "project"):
            with self.subTest(scope=scope), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp) / "home"
                proj = Path(tmp) / "proj"
                home.mkdir()
                proj.mkdir()

                # Pre-existing unrelated sibling plugin must never be touched
                sibling_root = (
                    home / ".gemini" / "config" / "plugins" / "other-plugin"
                    if scope == "user"
                    else proj / ".gemini" / "plugins" / "other-plugin"
                )
                sibling_root.mkdir(parents=True)
                (sibling_root / "plugin.json").write_text('{"name": "other-plugin"}\n', encoding="utf-8")

                # 1. Dry-run creates nothing
                code, out = self._run(
                    "--target", "antigravity", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable, "--dry-run",
                )
                self.assertEqual(code, 0)
                self.assertTrue(out["dry_run"])
                bundle = sibling_root.parent / "academic-prose-humanizer"
                self.assertFalse(bundle.exists())

                # 2. Install
                code, out = self._run(
                    "--target", "antigravity", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable,
                )
                self.assertEqual(code, 0)
                self.assertTrue((bundle / "plugin.json").is_file())
                self.assertTrue((bundle / "mcp_config.json").is_file())
                self.assertTrue((bundle / "hooks.json").is_file())
                self.assertTrue((bundle / "rules" / "AGENTS.md").is_file())
                self.assertTrue((bundle / "rules" / "HUMANIZER_GUARDRAILS.md").is_file())

                # 3. Idempotent re-install
                code, out2 = self._run(
                    "--target", "antigravity", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable,
                )
                self.assertEqual(code, 0)
                statuses = {op["status"] for op in out2["results"][0]["operations"]}
                self.assertEqual(statuses, {"unchanged"})

                # 4. Verify
                code, vout = self._run(
                    "--target", "antigravity", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable, "--verify",
                )
                self.assertEqual(code, 0, msg=json.dumps(vout, indent=2))
                self.assertTrue(vout["ok"])

                # 5. Uninstall preserves unrelated sibling plugin
                code, uout = self._run(
                    "--target", "antigravity", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--uninstall",
                )
                self.assertEqual(code, 0)
                self.assertFalse(bundle.exists())
                self.assertTrue((sibling_root / "plugin.json").is_file())

    def test_claude_user_and_project_non_destructive_lifecycle(self) -> None:
        for scope in ("user", "project"):
            with self.subTest(scope=scope), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp) / "home"
                proj = Path(tmp) / "proj"
                home.mkdir()
                proj.mkdir()

                base = (home / ".claude") if scope == "user" else (proj / ".claude")
                mcp_file = (base / "mcp_servers.json") if scope == "user" else (proj / ".mcp.json")
                claude_md = (base / "CLAUDE.md") if scope == "user" else (proj / "CLAUDE.md")

                # Pre-existing unrelated user state
                (base / "commands").mkdir(parents=True)
                (base / "commands" / "my-custom.md").write_text("# Keep me\n", encoding="utf-8")
                (base / "agents").mkdir(parents=True)
                (base / "agents" / "custom-agent.md").write_text("# Custom agent\n", encoding="utf-8")
                mcp_file.parent.mkdir(parents=True, exist_ok=True)
                mcp_file.write_text(
                    json.dumps({"mcpServers": {"existing-srv": {"command": "node", "args": ["srv.js"]}}}, indent=2) + "\n",
                    encoding="utf-8",
                )
                claude_md.write_text("# My Existing Claude Rules\nKeep this untouched.\n", encoding="utf-8")

                # Dry-run mutates nothing
                code, _ = self._run(
                    "--target", "claude", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable, "--dry-run",
                )
                self.assertEqual(code, 0)
                self.assertNotIn("academic-prose-humanizer", mcp_file.read_text(encoding="utf-8"))
                self.assertFalse(mcp_file.with_name(mcp_file.name + ".bak").exists())

                # Install
                code, out = self._run(
                    "--target", "claude", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable,
                )
                self.assertEqual(code, 0, msg=json.dumps(out, indent=2))
                self.assertTrue(mcp_file.with_name(mcp_file.name + ".bak").is_file())
                self.assertTrue(claude_md.with_name(claude_md.name + ".bak").is_file())
                merged_mcp = json.loads(mcp_file.read_text(encoding="utf-8"))
                self.assertIn("existing-srv", merged_mcp["mcpServers"])
                self.assertIn("academic-prose-humanizer", merged_mcp["mcpServers"])
                self.assertIn("# My Existing Claude Rules", claude_md.read_text(encoding="utf-8"))

                # Idempotent re-install
                code, out2 = self._run(
                    "--target", "claude", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable,
                )
                self.assertEqual(code, 0)
                self.assertEqual({op["status"] for op in out2["results"][0]["operations"]}, {"unchanged"})

                # Verify
                code, vout = self._run(
                    "--target", "claude", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable, "--verify",
                )
                self.assertEqual(code, 0, msg=json.dumps(vout, indent=2))

                # Uninstall cleanly restores existing state
                code, _ = self._run(
                    "--target", "claude", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--uninstall",
                )
                self.assertEqual(code, 0)
                after_mcp = json.loads(mcp_file.read_text(encoding="utf-8"))
                self.assertIn("existing-srv", after_mcp["mcpServers"])
                self.assertNotIn("academic-prose-humanizer", after_mcp["mcpServers"])
                self.assertEqual(claude_md.read_text(encoding="utf-8"), "# My Existing Claude Rules\nKeep this untouched.\n")
                self.assertTrue((base / "commands" / "my-custom.md").is_file())
                self.assertTrue((base / "agents" / "custom-agent.md").is_file())
                self.assertFalse((base / "commands" / "humanize.md").exists())

    def test_codex_user_and_project_toml_preservation_lifecycle(self) -> None:
        for scope in ("user", "project"):
            with self.subTest(scope=scope), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp) / "home"
                proj = Path(tmp) / "proj"
                home.mkdir()
                proj.mkdir()

                base = (home / ".codex") if scope == "user" else (proj / ".codex")
                cfg_toml = base / "config.toml"
                agents_md = (base / "AGENTS.md") if scope == "user" else (proj / "AGENTS.md")

                base.mkdir(parents=True)
                preexisting_toml = (
                    'model = "o3"\n\n'
                    "[mcp_servers.existing_codex_tool]\n"
                    'command = "echo"\n'
                    'args = ["hello"]\n'
                )
                cfg_toml.write_text(preexisting_toml, encoding="utf-8")
                agents_md.write_text("# User Codex Notes\nPreserve this section.\n", encoding="utf-8")

                # Dry-run leaves TOML untouched
                code, _ = self._run(
                    "--target", "codex", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable, "--dry-run",
                )
                self.assertEqual(code, 0)
                self.assertEqual(cfg_toml.read_text(encoding="utf-8"), preexisting_toml)

                # Install
                code, out = self._run(
                    "--target", "codex", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable,
                )
                self.assertEqual(code, 0, msg=json.dumps(out, indent=2))
                self.assertTrue(cfg_toml.with_name("config.toml.bak").is_file())
                merged = tomllib.loads(cfg_toml.read_text(encoding="utf-8"))
                self.assertEqual(merged["model"], "o3")
                self.assertIn("existing_codex_tool", merged["mcp_servers"])
                self.assertIn("academic_prose_humanizer", merged["mcp_servers"])
                self.assertTrue((base / "contracts" / "academic-prose-humanizer" / "routing.toml").is_file())

                # Idempotent re-install
                code, out2 = self._run(
                    "--target", "codex", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable,
                )
                self.assertEqual(code, 0)
                self.assertEqual({op["status"] for op in out2["results"][0]["operations"]}, {"unchanged"})

                # Verify
                code, vout = self._run(
                    "--target", "codex", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable, "--verify",
                )
                self.assertEqual(code, 0, msg=json.dumps(vout, indent=2))

                # Uninstall cleanly removes only our block and preserves existing TOML
                code, _ = self._run(
                    "--target", "codex", "--scope", scope,
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--uninstall",
                )
                self.assertEqual(code, 0)
                restored = tomllib.loads(cfg_toml.read_text(encoding="utf-8"))
                self.assertEqual(restored["model"], "o3")
                self.assertIn("existing_codex_tool", restored["mcp_servers"])
                self.assertNotIn("academic_prose_humanizer", restored["mcp_servers"])
                self.assertEqual(agents_md.read_text(encoding="utf-8"), "# User Codex Notes\nPreserve this section.\n")

    def test_cursor_non_destructive_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            proj = Path(tmp) / "proj"
            home.mkdir()
            proj.mkdir()

            cur_dir = proj / ".cursor"
            (cur_dir / "rules").mkdir(parents=True)
            (cur_dir / "rules" / "my-rule.mdc").write_text("---\ndescription: Custom\n---\nKeep.\n", encoding="utf-8")
            (cur_dir / "mcp.json").write_text(
                json.dumps({"mcpServers": {"cursor-existing": {"command": "uvx", "args": ["tool"]}}}, indent=2) + "\n",
                encoding="utf-8",
            )

            # Dry-run
            code, _ = self._run(
                "--target", "cursor", "--scope", "project",
                "--home-dir", str(home), "--project-dir", str(proj),
                "--python-exe", sys.executable, "--dry-run",
            )
            self.assertEqual(code, 0)
            self.assertFalse((cur_dir / "rules" / "academic-prose-humanizer.mdc").exists())

            # Install + idempotent re-install + verify
            code, _ = self._run(
                "--target", "cursor", "--scope", "project",
                "--home-dir", str(home), "--project-dir", str(proj),
                "--python-exe", sys.executable,
            )
            self.assertEqual(code, 0)
            self.assertTrue((cur_dir / "mcp.json.bak").is_file())
            self.assertTrue((cur_dir / "rules" / "academic-prose-humanizer.mdc").is_file())

            code, out2 = self._run(
                "--target", "cursor", "--scope", "project",
                "--home-dir", str(home), "--project-dir", str(proj),
                "--python-exe", sys.executable,
            )
            self.assertEqual(code, 0)
            self.assertEqual({op["status"] for op in out2["results"][0]["operations"]}, {"unchanged"})

            code, vout = self._run(
                "--target", "cursor", "--scope", "project",
                "--home-dir", str(home), "--project-dir", str(proj),
                "--python-exe", sys.executable, "--verify",
            )
            self.assertEqual(code, 0, msg=json.dumps(vout, indent=2))

            # Uninstall preserves existing rule & MCP server
            code, _ = self._run(
                "--target", "cursor", "--scope", "project",
                "--home-dir", str(home), "--project-dir", str(proj),
                "--uninstall",
            )
            self.assertEqual(code, 0)
            self.assertTrue((cur_dir / "rules" / "my-rule.mdc").is_file())
            self.assertFalse((cur_dir / "rules" / "academic-prose-humanizer.mdc").exists())
            mcp_after = json.loads((cur_dir / "mcp.json").read_text(encoding="utf-8"))
            self.assertIn("cursor-existing", mcp_after["mcpServers"])
            self.assertNotIn("academic-prose-humanizer", mcp_after["mcpServers"])

    def test_copilot_non_destructive_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            proj = Path(tmp) / "proj"
            home.mkdir()
            proj.mkdir()

            gh = proj / ".github"
            (gh / "agents").mkdir(parents=True)
            (gh / "agents" / "existing-bot.md").write_text("# Existing Copilot Agent\n", encoding="utf-8")
            instr = gh / "copilot-instructions.md"
            original_instr = "# Repo Copilot Policy\nFollow PEP 8 and write unit tests.\n"
            instr.write_text(original_instr, encoding="utf-8")

            # Dry-run
            code, _ = self._run(
                "--target", "copilot", "--home-dir", str(home), "--project-dir", str(proj),
                "--python-exe", sys.executable, "--dry-run",
            )
            self.assertEqual(code, 0)
            self.assertEqual(instr.read_text(encoding="utf-8"), original_instr)

            # Install
            code, _ = self._run(
                "--target", "copilot", "--home-dir", str(home), "--project-dir", str(proj),
                "--python-exe", sys.executable,
            )
            self.assertEqual(code, 0)
            self.assertTrue(instr.with_name("copilot-instructions.md.bak").is_file())
            merged_txt = instr.read_text(encoding="utf-8")
            self.assertIn("# Repo Copilot Policy", merged_txt)
            self.assertIn("<!-- BEGIN academic-prose-humanizer -->", merged_txt)
            self.assertIn("<!-- END academic-prose-humanizer -->", merged_txt)
            self.assertTrue((gh / "agents" / "blind-auditor.md").is_file())

            # Idempotent re-install
            code, out2 = self._run(
                "--target", "copilot", "--home-dir", str(home), "--project-dir", str(proj),
                "--python-exe", sys.executable,
            )
            self.assertEqual(code, 0)
            self.assertEqual({op["status"] for op in out2["results"][0]["operations"]}, {"unchanged"})

            # Verify
            code, vout = self._run(
                "--target", "copilot", "--home-dir", str(home), "--project-dir", str(proj),
                "--python-exe", sys.executable, "--verify",
            )
            self.assertEqual(code, 0, msg=json.dumps(vout, indent=2))

            # Uninstall restores original instructions verbatim and keeps custom agent
            code, _ = self._run(
                "--target", "copilot", "--home-dir", str(home), "--project-dir", str(proj),
                "--uninstall",
            )
            self.assertEqual(code, 0)
            self.assertEqual(instr.read_text(encoding="utf-8"), original_instr)
            self.assertTrue((gh / "agents" / "existing-bot.md").is_file())
            self.assertFalse((gh / "agents" / "blind-auditor.md").exists())

    def test_all_targets_install_verify_uninstall_and_subprocess_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            proj = Path(tmp) / "proj"
            home.mkdir()
            proj.mkdir()

            env = os.environ.copy()
            env["PYTHONDONTWRITEBYTECODE"] = "1"

            # Verify before install must fail cleanly (exit code 1)
            pre = subprocess.run(
                [
                    sys.executable, "-B", str(INSTALLER_PATH),
                    "--target", "all", "--scope", "user",
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable, "--verify",
                ],
                capture_output=True, text=True, timeout=30, env=env,
            )
            self.assertEqual(pre.returncode, 1)
            pre_json = json.loads(pre.stdout)
            self.assertFalse(pre_json["ok"])

            # Install all 5 targets via CLI subprocess
            inst = subprocess.run(
                [
                    sys.executable, "-B", str(INSTALLER_PATH),
                    "--target", "all", "--scope", "user",
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable,
                ],
                capture_output=True, text=True, timeout=30, env=env,
            )
            self.assertEqual(inst.returncode, 0, msg=inst.stdout + inst.stderr)
            inst_json = json.loads(inst.stdout)
            self.assertTrue(inst_json["ok"])
            self.assertEqual(len(inst_json["results"]), 5)

            # Verify all 5 targets pass
            ver = subprocess.run(
                [
                    sys.executable, "-B", str(INSTALLER_PATH),
                    "--target", "all", "--scope", "user",
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--python-exe", sys.executable, "--verify",
                ],
                capture_output=True, text=True, timeout=30, env=env,
            )
            self.assertEqual(ver.returncode, 0, msg=ver.stdout + ver.stderr)
            ver_json = json.loads(ver.stdout)
            self.assertTrue(ver_json["ok"])
            for r in ver_json["results"]:
                self.assertTrue(r["ok"], msg=r)
                self.assertTrue(r["mcp_entrypoint"]["reachable"])

            # Uninstall all 5 targets cleanly
            uninst = subprocess.run(
                [
                    sys.executable, "-B", str(INSTALLER_PATH),
                    "--target", "all", "--scope", "user",
                    "--home-dir", str(home), "--project-dir", str(proj),
                    "--uninstall",
                ],
                capture_output=True, text=True, timeout=30, env=env,
            )
            self.assertEqual(uninst.returncode, 0, msg=uninst.stdout + uninst.stderr)
            self.assertTrue(json.loads(uninst.stdout)["ok"])
            self.assertFalse((home / ".gemini" / "config" / "plugins" / "academic-prose-humanizer").exists())
            self.assertFalse((proj / ".cursor" / "rules" / "academic-prose-humanizer.mdc").exists())
            self.assertFalse((proj / ".github" / "copilot-instructions.md").exists())

    def test_refuses_to_overwrite_corrupt_user_configs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            proj = Path(tmp) / "proj"
            home.mkdir()
            proj.mkdir()

            # Corrupt JSON in Cursor mcp.json
            (proj / ".cursor").mkdir()
            bad_json = proj / ".cursor" / "mcp.json"
            bad_json.write_text("{ invalid json", encoding="utf-8")
            code, out = self._run(
                "--target", "cursor", "--scope", "project",
                "--home-dir", str(home), "--project-dir", str(proj),
                "--python-exe", sys.executable,
            )
            self.assertEqual(code, 1)
            self.assertFalse(out["ok"])
            self.assertEqual(bad_json.read_text(encoding="utf-8"), "{ invalid json")

            # Corrupt TOML in Codex config.toml
            (home / ".codex").mkdir()
            bad_toml = home / ".codex" / "config.toml"
            bad_toml.write_text("[broken\nkey = ", encoding="utf-8")
            code, out = self._run(
                "--target", "codex", "--scope", "user",
                "--home-dir", str(home), "--project-dir", str(proj),
                "--python-exe", sys.executable,
            )
            self.assertEqual(code, 1)
            self.assertFalse(out["ok"])
            self.assertEqual(bad_toml.read_text(encoding="utf-8"), "[broken\nkey = ")


if __name__ == "__main__":
    unittest.main()
