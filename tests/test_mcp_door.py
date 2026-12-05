"""The MCP door a Vibe worker (or any chat) knocks on: what it is told, what it is handed, and what it is told
when something is wrong.

These are the things a chat cannot work around: an empty tool list means "this server has nothing", a tool error
stripped to "Error executing tool <name>" means "try again blindly", and a token that quietly answers nothing
looks exactly like a healthy server. Each of those is pinned here, in the words the chat actually receives.
"""

import json
from contextlib import contextmanager

from decompnet.app.engine import RomNetwork
from decompnet.network import NetworkError

HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}

OVERVIEW = {"kind": "rom", "title": "Yu-Gi-Oh! GX Tag Force 2", "platform": "psp",
            "rom": {"game_code": "ULES00925", "region": "Europe"},
            "compiler": {"name": "CodeWarrior PSP 3.0.1", "toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]},
            "compilers": ["mwccpsp-3.0.1-b219"], "compiler_ranges": [], "bytes": 60216, "matched_bytes": 2900,
            "functions": 15054, "matched": 3879, "attempts": 198961, "context_version": 3}


def rpc(client, headers, method, params=None, rpc_id=1):
    body = {"jsonrpc": "2.0", "id": rpc_id, "method": method}
    if params is not None:
        body["params"] = params
    response = client.post("/mcp", headers=headers, json=body)
    message = json.loads(response.text.split("data: ", 1)[-1].strip())
    return response, message.get("result"), message.get("error")


@contextmanager
def door(tmp_path, port: int, net_hook=None):
    """A running app and a client that looks like a chat: the window's user agent opens the door, a manual
    connection's token is the key."""
    from starlette.testclient import TestClient

    from decompnet.app import window
    from decompnet.app.server import build

    home = tmp_path / f".decomp{port}"
    home.mkdir(parents=True, exist_ok=True)
    net = RomNetwork(home / "app.db", home)
    with net.store.tx() as db:
        pid = db.execute("INSERT INTO projects(slug,name,description,arch,big_endian,root,config) "
                         "VALUES(?,?,?,?,?,?,?)",
                         ("game", "Game", "", "ppc", 1, str(home), json.dumps({"kind": "rom"}))).lastrowid
        for name, insns in (("first", 4), ("second", 60)):
            db.execute("INSERT INTO functions(project_id,name,size,n_insns,status,unit) VALUES(?,?,?,?,?,?)",
                       (pid, name, insns * 4, insns, "open", "a"))
    net.overview = lambda slug: dict(OVERVIEW)
    if net_hook:
        net_hook(net)
    mcp, _, security, _ = build(net, home, port, f"door-{port}")
    with TestClient(mcp.streamable_http_app(transport_security=security, host="127.0.0.1"),
                    base_url=f"http://127.0.0.1:{port}",
                    headers={"User-Agent": window.TOKEN_AGENT + f"door-{port}", "X-Decomp": "1"}) as client:
        yield client, net


def open_session(client, token=""):
    headers = dict(HEADERS) | ({"Authorization": f"Bearer {token}"} if token else {})
    response, result, error = rpc(client, headers, "initialize", {
        "protocolVersion": "2026-07-28", "capabilities": {},
        "clientInfo": {"name": "vibe-worker", "version": "1"}})
    assert error is None, error
    headers["mcp-session-id"] = response.headers["mcp-session-id"]
    client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    return headers, result


def connection(client, label="vibe"):
    return client.post("/api/manual-mcp", json={"action": "create", "slug": "game", "label": label}).json()


def tools_of(client, headers):
    _, result, error = rpc(client, headers, "tools/list", rpc_id=2)
    assert error is None, error
    return {tool["name"]: tool for tool in result["tools"]}


def test_a_valid_connection_gets_its_projects_tools(tmp_path):
    with door(tmp_path, 6801) as (client, _):
        headers, _ = open_session(client, connection(client)["token"])
        offered = tools_of(client, headers)
        assert {"project_info", "claim_function", "compile_and_diff", "get_function"} <= set(offered)
        assert not {"read_file", "edit_file", "split_file"} & set(offered), "a ROM project isn't offered a fork's tools"


def test_a_wrong_token_is_told_so_not_handed_an_empty_list(tmp_path):
    """The worst answer a server can give a chat is "no tools": it reads as a healthy server with nothing on it,
    and the chat stops working instead of fixing its token (#the old door returned exactly that)."""
    with door(tmp_path, 6802) as (client, _):
        headers, _ = open_session(client, "not-a-token")
        _, result, error = rpc(client, headers, "tools/list", rpc_id=2)
        assert result is None, "an empty list is a lie: this connection is not a project with no tools"
        assert error and error["code"] == -32001, error
        assert "Agents & models" in error["message"], "the answer says where a token comes from"
        assert "token" in error["message"].lower()


def test_a_revoked_connection_is_told_so(tmp_path):
    with door(tmp_path, 6803) as (client, _):
        made = connection(client, "revoked-chat")
        headers, _ = open_session(client, made["token"])
        assert tools_of(client, headers), "its tools before the revoke"
        client.post("/api/manual-mcp", json={"action": "revoke", "id": made["id"]})
        _, result, error = rpc(client, headers, "tools/list", rpc_id=3)
        assert error and error["code"] == -32001, (result, error)
        assert "Agents & models" in error["message"]


def test_the_tool_list_is_built_once_however_often_a_chat_asks(tmp_path, monkeypatch):
    """49 schemas are ~5 ms of pydantic and ~43 KB on the wire; a chat asks for the list on every reconnect, and
    the app's own page asks too. The server's own list is built once, and each project's slice is kept."""
    from mcp.server.mcpserver import MCPServer

    calls = []
    original = MCPServer.list_tools

    async def counted(self, *a, **k):
        calls.append(1)
        return await original(self, *a, **k)

    monkeypatch.setattr(MCPServer, "list_tools", counted)
    with door(tmp_path, 6804) as (client, _):
        headers, _ = open_session(client, connection(client)["token"])
        first = tools_of(client, headers)
        second = tools_of(client, headers)
        third = tools_of(client, headers)
        assert first == second == third
        assert len(calls) == 1, f"the server's tool list was rebuilt {len(calls)} times for 3 reads"


def test_a_refusal_reaches_the_chat_in_words(tmp_path, monkeypatch):
    """A raised error used to reach the chat as "Error executing tool <name>" and nothing else: no reason, so the
    next turn was a guess. The refusal now comes as text the model can act on, the same shape the app's own
    agents read."""
    from decompnet.app import tools

    monkeypatch.setitem(tools.HANDLERS, "list_functions",
                        lambda net, agent, slug, **kw: (_ for _ in ()).throw(
                            NetworkError("claim a function first: compile_and_diff needs one you hold")))
    with door(tmp_path, 6805) as (client, _):
        headers, _ = open_session(client, connection(client)["token"])
        _, result, error = rpc(client, headers, "tools/call", {"name": "list_functions", "arguments": {}}, rpc_id=3)
        assert error is None, error
        text = result["content"][0]["text"]
        assert text.startswith("error: "), text
        assert "claim a function first" in text, text


def test_an_unexpected_failure_is_named_not_masked(tmp_path, monkeypatch):
    from decompnet.app import tools

    monkeypatch.setitem(tools.HANDLERS, "list_functions",
                        lambda net, agent, slug, **kw: (_ for _ in ()).throw(KeyError("compiler")))
    with door(tmp_path, 6806) as (client, _):
        headers, _ = open_session(client, connection(client)["token"])
        _, result, error = rpc(client, headers, "tools/call", {"name": "list_functions", "arguments": {}}, rpc_id=3)
        text = result["content"][0]["text"]
        assert "KeyError" in text and "compiler" in text, text


def test_the_reads_say_they_are_reads_and_that_nothing_is_structured(tmp_path):
    """readOnlyHint lets a client run the reads freely (and in parallel); no output schema rides along, because
    every tool answers in text and the derived schema was 6.6 KB of tokens a chat can do nothing with."""
    with door(tmp_path, 6807) as (client, _):
        headers, _ = open_session(client, connection(client)["token"])
        offered = tools_of(client, headers)
        assert offered["get_function"]["annotations"]["readOnlyHint"] is True
        assert offered["project_info"]["annotations"]["readOnlyHint"] is True
        assert not (offered["compile_and_diff"].get("annotations") or {}).get("readOnlyHint")
        assert all(tool.get("outputSchema") is None for tool in offered.values())


def test_the_project_brief_rides_the_initialize_answer(tmp_path):
    """A chat that is not one of the app's own helpers has no work prompt: the brief it gets is the project's
    own, so its first turn starts from the game instead of a project_info round trip."""
    with door(tmp_path, 6808) as (client, _):
        headers, result = open_session(client, connection(client)["token"])
        instructions = result.get("instructions") or ""
        assert "Yu-Gi-Oh! GX Tag Force 2" in instructions, instructions[-300:]
        assert "CodeWarrior PSP 3.0.1" in instructions
        assert "claim_function" in instructions, "the loop it is expected to run is named"
