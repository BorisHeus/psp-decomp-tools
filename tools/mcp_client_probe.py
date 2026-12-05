"""The MCP door opened the way a Vibe worker opens it: a real uvicorn server on 127.0.0.1 and the official MCP
client SDK over streamable HTTP - no TestClient, no in-process shortcut."""

import json
import tempfile
import threading
import time
from pathlib import Path

HOST = "127.0.0.1"
PORT = 6791


def serve(tmp):
    """The app on a real socket: the same app object the window serves, run by uvicorn in a thread."""
    import httpx
    import uvicorn

    from decompnet.app import window
    from decompnet.app.engine import RomNetwork
    from decompnet.app.server import build

    home = tmp / ".decomp"
    home.mkdir(parents=True, exist_ok=True)
    net = RomNetwork(home / "app.db", home)
    with net.store.tx() as db:
        pid = db.execute("INSERT INTO projects(slug,name,description,arch,big_endian,root,config) "
                         "VALUES(?,?,?,?,?,?,?)",
                         ("game", "Game", "", "ppc", 1, str(home), json.dumps({"kind": "rom"}))).lastrowid
        for name, insns in (("first", 4), ("second", 60)):
            db.execute("INSERT INTO functions(project_id,name,size,n_insns,status,unit) VALUES(?,?,?,?,?,?)",
                       (pid, name, insns * 4, insns, "open", "a"))
    net.overview = lambda slug: {
        "kind": "rom", "title": "Yu-Gi-Oh! GX Tag Force 2", "platform": "psp",
        "rom": {"game_code": "ULES00925", "region": "Europe"},
        "compiler": {"name": "CodeWarrior PSP 3.0.1", "toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]},
        "compilers": ["mwccpsp-3.0.1-b219"], "compiler_ranges": [], "bytes": 60216, "matched_bytes": 2900,
        "functions": 15054, "matched": 3879, "attempts": 198961, "context_version": 3}
    secret = f"real-{PORT}"
    mcp, _, security, _ = build(net, home, PORT, secret)
    app = mcp.streamable_http_app(transport_security=security, host=HOST)
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    made = httpx.post(f"http://{HOST}:{PORT}/api/manual-mcp",
                      json={"action": "create", "slug": "game", "label": "vibe-real"},
                      headers={"User-Agent": window.TOKEN_AGENT + secret, "X-Decomp": "1",
                               "Host": f"{HOST}:{PORT}"}, timeout=10)
    made.raise_for_status()
    return made.json(), server, net


async def session_checks(token):
    import httpx2
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    url = f"http://{HOST}:{PORT}/mcp"
    headers = {"Authorization": f"Bearer {token}", "User-Agent": "decompdecomp-mcp-probe/1.0"}
    async with httpx2.AsyncClient(headers=headers) as http:
        async with streamable_http_client(url, http_client=http) as (read, write):
            async with ClientSession(read, write) as session:
                t0 = time.monotonic()
                init = await session.initialize()
                print(f"initialize      {(time.monotonic()-t0)*1000:7.1f} ms  {init.server_info.name} "
                      f"v{init.server_info.version}  instructions={len(init.instructions or ''):,} chars")
                t0 = time.monotonic()
                listed = await session.list_tools()
                size = sum(len(json.dumps(t.model_dump())) for t in listed.tools)
                print(f"list_tools      {(time.monotonic()-t0)*1000:7.1f} ms  {len(listed.tools)} tools  "
                      f"{size/1024:.1f} KB")
                for name, args in (("project_info", {}), ("list_functions", {"limit": 3}),
                                   ("my_claims", {}), ("get_function", {"function": "second"})):
                    t0 = time.monotonic()
                    out = await session.call_tool(name, args)
                    text = out.content[0].text if out.content else ""
                    first = text.splitlines()[0][:74] if text else ""
                    print(f"call {name:<14} {(time.monotonic()-t0)*1000:7.1f} ms  isError={str(out.is_error):<5} "
                          f"{len(text):>6} chars  {first}")
                t0 = time.monotonic()
                out = await session.call_tool("no_such_tool", {})
                text = out.content[0].text if out.content else ""
                print(f"call unknown     {(time.monotonic()-t0)*1000:7.1f} ms  isError={str(out.is_error):<5} {text[:60]}")
                prompts = await session.list_prompts()
                print(f"list_prompts    {len(prompts.prompts)} prompts")

                t0 = time.monotonic()
                out = await session.call_tool("list_functions", {"limit": 2})
                print(f"slow call        {(time.monotonic()-t0):6.1f} s   isError={str(out.is_error):<5} "
                      f"{(out.content[0].text if out.content else '')[:50]}")


async def dead_token(token, connection):
    """What the official client makes of a token that was revoked under it."""
    import httpx2
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    from decompnet.app import window

    revoke = httpx2.Client()
    answered = revoke.post(f"http://{HOST}:{PORT}/api/manual-mcp", json={"action": "revoke", "id": connection["id"]},
                           headers={"User-Agent": window.TOKEN_AGENT + f"real-{PORT}", "X-Decomp": "1",
                                    "Host": f"{HOST}:{PORT}"})
    print(f"revoke          {answered.status_code} {answered.text[:60]}")
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx2.AsyncClient(headers=headers) as http:
        async with streamable_http_client(f"http://{HOST}:{PORT}/mcp", http_client=http) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                try:
                    await session.list_tools()
                    print("revoked token   the door answered with a tool list")
                except Exception as e:  # noqa: BLE001 - the client's own error is the measurement
                    print(f"revoked token   refused: {type(e).__name__}: {str(e)[:120]}")


def main():
    import anyio

    from decompnet.app import tools

    connection, server, _net = serve(Path(tempfile.mkdtemp()))
    token = connection["token"]

    def slow(net, agent, slug, **kw):
        """A tool that thinks for four seconds: a compile does, and the client must wait rather than time out."""
        time.sleep(4)
        return "answered after four seconds, as a compile does"

    saved = tools.HANDLERS["list_functions"]
    tools.HANDLERS["list_functions"] = slow
    try:
        anyio.run(session_checks, token)
        anyio.run(dead_token, token, connection)
    finally:
        tools.HANDLERS["list_functions"] = saved
        server.should_exit = True


if __name__ == "__main__":
    main()
