"""A live read of the MCP door this build serves: what a Vibe worker gets on the wire, what it costs, and
where it waits. Not a pytest - a measurement, so the patches that follow are aimed at numbers."""

import json
import statistics
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

BASE = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def rpc(client, headers, method, params=None, rpc_id=1):
    body = {"jsonrpc": "2.0", "id": rpc_id, "method": method}
    if params is not None:
        body["params"] = params
    t0 = time.monotonic()
    response = client.post("/mcp", headers=headers, json=body)
    took = (time.monotonic() - t0) * 1000
    text = response.text.split("data: ", 1)[-1].strip()
    try:
        message = json.loads(text)
    except ValueError:
        message = {}
    return took, len(response.content), response, message.get("result"), message.get("error")


@contextmanager
def door(tmp_path, port=6701):
    from starlette.testclient import TestClient

    from decompnet.app import window
    from decompnet.app.engine import RomNetwork
    from decompnet.app.server import build

    home = tmp_path / ".decomp"
    home.mkdir(parents=True, exist_ok=True)
    net = RomNetwork(home / "app.db", home)
    with net.store.tx() as db:
        pid = db.execute("INSERT INTO projects(slug,name,description,arch,big_endian,root,config) "
                         "VALUES(?,?,?,?,?,?,?)",
                         ("game", "Game", "", "ppc", 1, str(home), json.dumps({"kind": "rom"}))).lastrowid
        for name, n, status in [("a", 4, "open"), ("b", 60, "open"), ("c", 12, "matched")]:
            db.execute("INSERT INTO functions(project_id,name,size,n_insns,status,unit) "
                       "VALUES(?,?,?,?,?,?)", (pid, name, n * 4, n, status, "a"))
    net.overview = lambda slug: {  # a real project's header, without needing a real game on this box
        "kind": "rom", "title": "Yu-Gi-Oh! GX Tag Force 2", "platform": "psp",
        "rom": {"game_code": "ULES00925", "region": "Europe"},
        "compiler": {"name": "CodeWarrior PSP 3.0.1", "toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]},
        "compiler_ranges": [], "bytes": 60216, "matched_bytes": 2900, "functions": 15054, "matched": 3879}
    mcp, _, security, _ = build(net, home, port, f"probe-{port}")
    with TestClient(mcp.streamable_http_app(transport_security=security, host="127.0.0.1"),
                    base_url=f"http://127.0.0.1:{port}",
                    headers={"User-Agent": window.TOKEN_AGENT + f"probe-{port}", "X-Decomp": "1"}) as client:
        yield client, net


def open_session(client, token):
    headers = {**BASE, "Authorization": f"Bearer {token}"}
    took, size, response, result, error = rpc(client, headers, "initialize", {
        "protocolVersion": "2026-07-28", "capabilities": {},
        "clientInfo": {"name": "vibe-worker", "version": "1"}})
    headers = {**headers, "mcp-session-id": response.headers["mcp-session-id"]}
    client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    return headers, took, size, result, error


def main():
    tmp = Path(tempfile.mkdtemp())
    with door(tmp) as (client, net):
        connection = client.post("/api/manual-mcp", json={"action": "create", "slug": "game",
                                                          "label": "vibe-probe"}).json()
        token = connection["token"]
        headers, took, size, result, error = open_session(client, token)
        instructions = (result or {}).get("instructions") or ""
        print(f"initialize        {took:7.1f} ms  {size/1024:6.1f} KB  instructions {len(instructions):,} chars")

        took, size, response, result, error = rpc(client, headers, "tools/list", rpc_id=2)
        tools = (result or {}).get("tools", [])
        blob = sum(len(json.dumps(t)) for t in tools)
        print(f"tools/list        {took:7.1f} ms  {size/1024:6.1f} KB  {len(tools)} tools, {blob/1024:.1f} KB JSON"
              f" (~{blob/4:,.0f} tokens)")
        for t in sorted(tools, key=lambda t: -len(json.dumps(t)))[:4]:
            print(f"    {t['name']:<22} {len(json.dumps(t))/1024:5.1f} KB")

        repeat = []
        for _ in range(10):
            took, _, _, _, _ = rpc(client, headers, "tools/list", rpc_id=3)
            repeat.append(took)
        print(f"tools/list x10    p50 {statistics.median(repeat):6.1f} ms  max {max(repeat):6.1f} ms")

        for name, args in [("project_info", {}), ("get_function", {"function": "b"}),
                           ("list_functions", {"limit": 3}), ("my_claims", {}),
                           ("claim_function", {"count": 1})]:
            took, size, response, result, error = rpc(client, headers, "tools/call",
                                                      {"name": name, "arguments": args}, rpc_id=4)
            body = json.dumps(result) if result is not None else json.dumps(error)
            mark = "ERR" if error or (result or {}).get("isError") else "ok "
            print(f"call {name:<15} {took:7.1f} ms  {size/1024:6.1f} KB  {mark}  {body[:90]}")
            if name == "claim_function" and result:
                print(f"      (claim text {len(result.get('content', [{}])[0].get('text', '')):,} chars)")

        times = []
        for _ in range(10):
            took, _, _, _, _ = rpc(client, headers, "tools/call", {"name": "project_info", "arguments": {}},
                                   rpc_id=5)
            times.append(took)
        print(f"project_info x10  p50 {statistics.median(times):6.1f} ms  max {max(times):6.1f} ms")

        took, size, response, result, error = rpc(client, headers, "tools/call",
                                                  {"name": "no_such_tool", "arguments": {}}, rpc_id=6)
        print(f"unknown tool      {took:7.1f} ms  {json.dumps(error or result)[:110]}")
        took, size, response, result, error = rpc(client, headers, "tools/call",
                                                  {"name": "get_function", "arguments": {}}, rpc_id=7)
        print(f"missing argument  {took:7.1f} ms  {json.dumps(error or result)[:110]}")

        wrong, _, _, _, _ = open_session(client, "not-a-token")
        took, size, response, result, error = rpc(client, wrong, "tools/list", rpc_id=8)
        print(f"bad token tools/list: {len((result or {}).get('tools', []))} tools, error={json.dumps(error)[:90]}")

        client.post("/api/manual-mcp", json={"action": "revoke", "id": connection["id"]})
        took, size, response, result, error = rpc(client, headers, "tools/list", rpc_id=9)
        print(f"revoked  tools/list: {len((result or {}).get('tools', []))} tools, error={json.dumps(error)[:90]}")

        took, size, response, result, error = rpc(client, headers, "prompts/list", rpc_id=10)
        print(f"prompts/list      {took:7.1f} ms  {json.dumps(error or result)[:80]}")


if __name__ == "__main__":
    main()
