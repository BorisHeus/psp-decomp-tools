"""Cursor CLI: private HOME/configuration, allowlisted MCP tools, streamed headless sessions.

Cursor reads MCP configuration from HOME as well as CURSOR_CONFIG_DIR, so both
must be isolated. macOS passes its login token from Keychain through the
environment; file-backed logins on other hosts are copied into the private home
without importing MCP settings.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import SAID_CHARS, Agent, args_brief, error_text, number, read_json, tool_name, usage_item

# -- the parse loops' second wave (J20), compiled once where the module loads (one site each) --
_RE20_SUB_1 = re.compile(r'\x1b\[[0-9;]*m')  # J20: compiled at import, not once per row in the parse loops below
_RE20_MATCH_1 = re.compile(r'^([\w][\w.\[\]=,-]*) - (.+)$')  # J20: compiled at import, not once per row in the parse loops below
_RE20_SUB_2 = re.compile(r' \((?:current, )?default\)$')  # J20: compiled at import, not once per row in the parse loops below
_RE20_SEARCH_1 = re.compile(r"invalid model|unknown model|unknown option|couldn't access the keychain", re.I)  # J20: compiled at import, not once per row in the parse loops below



def config_home() -> Path:  # J30: the house line lands again
    """Cursor's config folder, CURSOR_CONFIG_DIR when it says one"""
    return Path(os.environ.get('CURSOR_CONFIG_DIR') or
                (Path(os.environ['XDG_CONFIG_HOME']) / 'cursor' if os.environ.get('XDG_CONFIG_HOME')
                 else Path.home() / '.cursor'))


class Cursor(Agent):  # J30: the house line lands again
    """The Cursor CLI agent"""
    id = 'cursor'
    aliases = ('cursor-cli',)
    name = 'Cursor Agent'

    @property
    def command(self):  # J30: the house line lands again
        """The command it runs as: agent on Windows, cursor-agent elsewhere"""
        return 'agent' if sys.platform == 'win32' else 'cursor-agent'

    vendor = 'Cursor'
    install = 'curl https://cursor.com/install -fsS | bash'
    windows_install = "irm 'https://cursor.com/install?win32=true' | iex"
    signin = 'Run `agent login` in Terminal, then start this agent again.'
    docs = 'https://cursor.com/docs/cli/overview'
    models_args = ('models',)

    def config_model(self):  # J30: the house line lands again
        """The model its config names, None when it says nothing"""
        model = read_json(config_home() / 'cli-config.json').get('model')
        return model.get('modelId') if isinstance(model, dict) else model if isinstance(model, str) else None

    def read_models(self, lines):  # J30: the house line lands again
        """Its models list read into the app's own shape"""
        out = []
        for line in lines:
            line = _RE20_SUB_1.sub('', line)
            match = _RE20_MATCH_1.match(line)
            if match:
                model, label = match.groups()
                out.append({'id': model, 'name': _RE20_SUB_2.sub('', label),
                            'note': 'from your Cursor account'})
        return out

    def session_command(self, exe, workdir, mcp_url, token, model):  # J31: the lane line lands
        """Cursor's command line for a session: a private home, its login alone carried over, the bridge on."""
        home = workdir / '.cursor-home'
        private = home / '.cursor'
        private.mkdir(parents=True, exist_ok=True, mode=0o700)
        home.chmod(0o700)
        # Only login material is carried over, never global rules, plugins or MCP servers.
        login_files = [(Path.home() / relative, relative) for relative in [
                         '.cursor/auth.json', '.cursor-agent/auth.json', '.config/cursor/auth.json',
                         '.config/cursor-agent/auth.json', 'AppData/Roaming/Cursor/auth.json']]
        if os.environ.get('APPDATA'):
            login_files.append((Path(os.environ['APPDATA']) / 'Cursor/auth.json', 'AppData/Roaming/Cursor/auth.json'))
        if os.environ.get('XDG_CONFIG_HOME'):
            login_files.append((Path(os.environ['XDG_CONFIG_HOME']) / 'cursor/auth.json', '.config/cursor/auth.json'))
        for source, relative in login_files:
            if source.is_file():
                target = home / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
                target.chmod(0o600)
        settings = {'version': 1, 'editor': {'vimMode': False}, 'approvalMode': 'allowlist',
                    'permissions': {'allow': ['Mcp(decomp:*)'],
                                    'deny': ['Shell(*)', 'Read(**)', 'Read(/**)', 'Write(**)', 'Write(/**)',
                                             'WebFetch(*)', 'WebSearch(*)']}, 'notifications': False}
        network = read_json(config_home() / 'cli-config.json').get('network')
        if isinstance(network, dict):
            settings['network'] = {k: v for k, v in network.items() if k == 'useHttp1ForAgent' and isinstance(v, bool)}
        for name, data in [('cli-config.json', settings), ('mcp.json', {'mcpServers': {'decomp': {
                'url': mcp_url, 'headers': {'Authorization': f'Bearer {token}'}}}})]:
            path = private / name
            path.write_text(json.dumps(data), encoding='utf-8')
            path.chmod(0o600)
        cmd = [exe, '-p', '--output-format', 'stream-json', '--workspace', str(workdir),
               '--trust', '--approve-mcps']
        if model:
            cmd += ['--model', model]
        env = {'HOME': str(home), 'USERPROFILE': str(home), 'APPDATA': str(home / 'AppData/Roaming'),
                     'XDG_CONFIG_HOME': str(home / '.config'), 'CURSOR_CONFIG_DIR': str(private),
                     'CURSOR_DATA_DIR': str(private), 'AGENT_CLI_CREDENTIAL_STORE': 'file', 'DIRENV_DISABLE': '1'}
        if sys.platform == 'darwin' and not (os.environ.get('CURSOR_API_KEY') or os.environ.get('CURSOR_AUTH_TOKEN')):
            # The login keychain lookup relies on the real HOME. Give the isolated CLI
            # only its access token through its supported environment variable.
            try:
                result = subprocess.run(['/usr/bin/security', 'find-generic-password', '-s', 'cursor-access-token',
                                         '-a', 'cursor-user', '-w'], capture_output=True, text=True, timeout=5)
                if result.returncode == 0 and result.stdout.strip():
                    env['CURSOR_AUTH_TOKEN'] = result.stdout.strip()
            except (OSError, subprocess.TimeoutExpired):  # J32: the miss says why once
                pass  # the keychain silent or slow: the run goes on without the saved token
        if env.get('CURSOR_AUTH_TOKEN') or os.environ.get('CURSOR_AUTH_TOKEN') or os.environ.get('CURSOR_API_KEY'):
            env['AGENT_CLI_CREDENTIAL_STORE'] = 'memory'
        return cmd, env

    def fatal(self, error):  # J30: the house line lands again
        """Whether an error means signing in again, its own words for it"""
        return bool(_RE20_SEARCH_1.search(error))

    def parse(self, event, state):  # J31: the lane line lands
        """One Cursor event as records: its thinking kept to its end, its assistant text as it comes."""
        kind = event.get('type')
        if kind == 'thinking':
            if event.get('subtype') == 'delta':
                state['thinking'] = (state.get('thinking', '') + str(event.get('text') or ''))[:SAID_CHARS]
            elif event.get('subtype') == 'completed':
                text = state.pop('thinking', '')
                return [('think', text)] if text else []
            return []
        if kind == 'assistant':
            return [('text', str(c['text']).strip()) for c in (event.get('message') or {}).get('content', [])
                    if isinstance(c, dict) and c.get('type') == 'text' and c.get('text')]
        if kind == 'tool_call' and event.get('subtype') == 'started':
            call = event.get('tool_call') or {}
            for name, value in call.items():
                if not isinstance(value, dict):
                    continue
                args = value.get('args') or {}
                tool = args.get('toolName') or args.get('name') or name
                return [('tool', f'{tool_name(tool)}({args_brief(args.get("args") or args)})')]
        if kind == 'error' or event.get('is_error'):
            return [('error', error_text(event.get('error') or event.get('result') or event.get('message'))[:SAID_CHARS])]
        if kind == 'result':
            out = [('info', 'Cursor session finished')]
            usage = event.get('usage')
            # Current CLI emits camelCase; its inputTokens already excludes cache
            # reads/writes (verified against the installed CLI's turnEnded conversion).
            if isinstance(usage, dict) and any(k in usage for k in ('inputTokens', 'outputTokens')):
                out.append(usage_item(input=number(usage, 'inputTokens'), output=number(usage, 'outputTokens'),
                                      cache_read=number(usage, 'cacheReadTokens'),
                                      cache_write=number(usage, 'cacheWriteTokens')))
            elif isinstance(usage, dict) and any(k in usage for k in ('input_tokens', 'output_tokens', 'total_tokens')):
                out.append(usage_item(input=number(usage, 'input_tokens'), output=number(usage, 'output_tokens'),
                                      tokens=number(usage, 'total_tokens')))
            return out
        return []


CURSOR = Cursor()
