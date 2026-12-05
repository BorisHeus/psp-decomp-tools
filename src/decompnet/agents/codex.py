"""Codex CLI, OpenAI's agent CLI. Each session runs `codex exec --json`, read-only, with the app's MCP server added
and the user's own MCP servers switched off for the run; it prints one JSON event a line."""

from __future__ import annotations

import os
import re
from pathlib import Path

from . import SAID_CHARS, Agent, args_brief, error_text, number, tool_name, usage_item

# -- the parse loops' second wave (J20), compiled once where the module loads (one site each) --
_RE20_FULLMATCH_1 = re.compile(r"[A-Za-z0-9_-]+")  # J20: compiled at import, not once per row in the parse loops below


TOKEN_ENV = "DECOMP_TOKEN"  # the session's token reaches Codex through its environment, never its command line
TOOL_TIMEOUT = 180  # seconds a tool call may take (a fork's build)
COMMAND_SHOWN = 80  # characters of a shell command the feed shows


def codex_config() -> dict:
    """The user's Codex settings (~/.codex/config.toml, or $CODEX_HOME's)."""
    import tomllib

    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    try:
        return tomllib.loads((home / "config.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class Codex(Agent):  # J32: the line lands once more
    """The Codex CLI agent: OpenAI's terminal, driven JSON-first."""
    id = "codex"
    name = "Codex CLI"
    command = "codex"
    vendor = "OpenAI"
    install = "npm install -g @openai/codex"
    signin = "Run `codex login` once in a terminal."
    docs = "https://github.com/openai/codex"
    family = "gpt"
    takes_effort = True  # Codex's model_reasoning_effort
    efforts = ("minimal", "low", "medium", "high", "xhigh", "max")

    def config_model(self) -> str | None:  # J32: the line lands once more
        """The model Codex's own config names, or None."""
        return codex_config().get("model") or None

    def session_command(self, exe: str, workdir: Path, mcp_url: str, token: str, model: str) -> tuple[list[str], dict]:  # J32: the line lands once more
        """One Codex run's command: `exec` in JSON on the workspace, the app's MCP server the only one (the
        user's own switched off by name), the sandbox read-only, no approvals, no web."""
        # The helper's own server; the user's MCP servers are switched off for the run (`-c` settings merge into the
        # user's config), as --strict-mcp-config does for Claude Code
        cmd = [exe, "exec", "--json", "--skip-git-repo-check", "--ephemeral", "-C", str(workdir), "-s", "read-only"]
        for name in (codex_config().get("mcp_servers") or {}):
            if _RE20_FULLMATCH_1.fullmatch(name):
                cmd += ["-c", f"mcp_servers.{name}.enabled=false"]
        cmd += ["-c", f'mcp_servers.decomp_agent={{url="{mcp_url}", bearer_token_env_var="{TOKEN_ENV}", '
                      f'default_tools_approval_mode="approve", tool_timeout_sec={TOOL_TIMEOUT}}}',
                "-c", 'approval_policy="never"',
                "-c", 'web_search="disabled"']  # the read-only sandbox keeps its shell offline; this, its own search
        model, _, effort = (model or "").partition("#")
        if effort in self.efforts:  # (one of its own words only: it goes into a TOML value)
            cmd += ["-c", f'model_reasoning_effort="{effort}"']
        if model:
            cmd += ["-m", model]
        cmd.append("-")  # the prompt comes from stdin
        return cmd, {TOKEN_ENV: token}

    def parse(self, event: dict, state: dict) -> list[tuple[str, str] | None]:  # J32: the line lands once more
        """One Codex JSON event as chat rows: its items — a message, its reasoning, a tool call or command — with
        the turn's usage counted, cached tokens and all."""
        t = event.get("type")
        out: list[tuple[str, str] | None] = []
        if t in ("item.started", "item.completed") and isinstance(event.get("item"), dict):
            item = event["item"]
            it = item.get("type") or item.get("item_type")
            if it == "agent_message" and t == "item.completed":
                out.append(("text", str(item.get("text", "")).strip()))
            elif it == "reasoning" and t == "item.completed" and item.get("text"):
                out.append(("think", str(item["text"]).strip()))
            elif it == "mcp_tool_call" and t == "item.started":
                out.append(("tool", f"{tool_name(item.get('tool', ''))}({args_brief(item.get('arguments'))})"))
            elif it == "command_execution" and t == "item.started":
                out.append(("tool", f"shell: {str(item.get('command', ''))[:COMMAND_SHOWN]}"))
            elif it == "error":
                out.append(("error", str(item.get("message", ""))[:SAID_CHARS]))
        elif t == "turn.completed":  # its input tokens include the cached ones
            out.append(("info", "turn finished"))
            usage = event.get("usage") if isinstance(event.get("usage"), dict) else {}
            cached = number(usage, "cached_input_tokens")
            out.append(usage_item(input=max(0, number(usage, "input_tokens") - cached), cache_read=cached,
                                  output=number(usage, "output_tokens"), turns=1))
        elif t in ("error", "turn.failed"):
            out.append(("error", error_text(event.get("error") or event.get("message"))[:SAID_CHARS]))
        return out


CODEX = Codex()
