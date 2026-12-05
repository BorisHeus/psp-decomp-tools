#!/usr/bin/env python3
"""End-to-end test of the real `decomp vibe` command (the patched thin-client cli.py) against
mock_app.py, whose /api/vibe route runs the real VibeProxy inside the mock app process, exactly
like the app's VibeSession does (minus the tunnel: never the internet in tests).

Checks the whole flow: app found, project auto-picked, one worker started per call (its own bearer
token and MCP connection; all workers share the bridge's URL), the command EXITS (the terminal is
free: the bridge lives in the app process), the proxy answering MCP with each printed token, `--name` carrying a worker label into the app, `--stop 2` ending only that
worker (the others keep the bridge), `--stop` ending every worker, and `--project bogus` refusing cleanly.

Run:  python3 tests/test_vibe_cli.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_vibe_cli.py   # explicit source tree
"""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from http import client as httpclient
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    sys.exit("run ./build-vibe.sh first, or set DECOMP_SRC to the patched source tree's src")


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""))
    PASS, FAIL = PASS + ok, FAIL + (not ok)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def run_cli(src, home, *args):
    env = dict(os.environ, PYTHONPATH=str(src), DECOMP_HOME=str(home), PYTHONUNBUFFERED="1")
    return subprocess.Popen([sys.executable, "-m", "decompnet.app.cli", "vibe", *args],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)


def call_cli(src, home, *args, timeout=60):
    proc = run_cli(src, home, *args)
    out, _ = proc.communicate(timeout=timeout)
    return proc.returncode, out


def main():
    src = find_src()
    vibe_py = src / "decompnet" / "app" / "vibe.py"
    print(f"patched source: {src}")
    tmp = Path(tempfile.mkdtemp(prefix="vibe-cli-test-"))

    # 1. no app running -> clear refusal, exit 1
    rc, out = call_cli(src, tmp, "--no-tunnel")
    check("no app: refuses and says to start it",
          rc == 1 and "isn't running" in out, f"rc={rc} out={out.strip()!r}")

    # 2. app running: the mock's /api/vibe runs the real VibeProxy in the app's process
    mock_port = free_port()
    mock = subprocess.Popen([sys.executable, str(HERE / "mock_app.py"), "--port", str(mock_port),
                             "--home", str(tmp), "--vibe-py", str(vibe_py)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)

    # 3. start: prints URL + token, and the command EXITS (the bridge stays in the app)
    rc, out = call_cli(src, tmp, "--no-tunnel", timeout=60)
    token = next((re.search(r"Bearer token: (\S+)", ln).group(1) for ln in out.splitlines()
                  if "Bearer token:" in ln), None)
    url = next((re.search(r"Server URL: (\S+)", ln).group(1) for ln in out.splitlines()
                if "Server URL:" in ln), None)
    check("starts the bridge through the app and exits (terminal free)",
          rc == 0 and bool(token and url) and "worker #1" in out and "free to close" in out,
          f"rc={rc} token={token!r} url={url!r}")
    parts = httpclient.urlsplit(url or "http://127.0.0.1:1/mcp")
    proxy_port = parts.port

    # 4. the bridge's proxy (inside the app process) answers MCP with the printed token
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}).encode()
    conn = httpclient.HTTPConnection("127.0.0.1", proxy_port, timeout=5)
    conn.request("POST", "/mcp", body, {**{"Authorization": f"Bearer {token}",
                                          "Content-Type": "application/json",
                                          "Accept": "application/json, text/event-stream"},
                                       "Origin": "https://chat.example"})
    r = conn.getresponse()
    raw = r.read()
    conn.close()
    payload = json.loads(raw.decode().split("data:", 1)[1]) if r.status == 200 else {}
    check("initialize through the app's bridge",
          r.status == 200 and payload.get("result", {}).get("serverInfo", {}).get("name") == "mock-decomp",
          f"status={r.status} body={raw[:120]!r}")

    # 5. wrong token -> 401 + WWW-Authenticate (what Vibe's auto-detection expects)
    conn = httpclient.HTTPConnection("127.0.0.1", proxy_port, timeout=5)
    conn.request("POST", "/mcp", body, {"Authorization": "Bearer nope", "Content-Type": "application/json"})
    r = conn.getresponse(); r.read(); conn.close()
    check("wrong token: 401 + WWW-Authenticate: Bearer",
          r.status == 401 and "Bearer" in (r.headers.get("WWW-Authenticate") or ""),
          f"status={r.status}")

    # 6. a second call starts a SECOND worker: its own token, the same URL
    rc, out = call_cli(src, tmp, "--no-tunnel", timeout=60)
    token2 = next((re.search(r"Bearer token: (\S+)", ln).group(1) for ln in out.splitlines()
                   if "Bearer token:" in ln), None)
    url2 = next((re.search(r"Server URL: (\S+)", ln).group(1) for ln in out.splitlines()
                 if "Server URL:" in ln), None)
    check("second call adds another worker (own bearer, same URL)",
          rc == 0 and "worker #2" in out and token2 and token2 != token and url2 == url,
          f"rc={rc} token2={token2!r} url2={url2!r}")
    body2 = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {}}).encode()
    conn = httpclient.HTTPConnection("127.0.0.1", proxy_port, timeout=5)
    conn.request("POST", "/mcp", body2, {"Authorization": f"Bearer {token2}",
                                        "Content-Type": "application/json",
                                        "Accept": "application/json, text/event-stream"})
    r = conn.getresponse()
    raw = r.read()
    conn.close()
    payload = json.loads(raw.decode().split("data:", 1)[1]) if r.status == 200 else {}
    check("both workers' tokens work at once",
          r.status == 200 and payload.get("result", {}).get("serverInfo", {}).get("name") == "mock-decomp",
          f"status={r.status} body={raw[:120]!r}")

    # 7. --name: the worker carries its label into the app and into its own output line
    rc, out = call_cli(src, tmp, "--no-tunnel", "--name", "Twinscout 2!", timeout=60)
    check("--name labels the worker in the app (claims and notes carry it)",
          rc == 0 and "worker #3" in out and "(Twinscout-2)" in out, f"rc={rc} out={out.strip()!r}")

    # 8. --stop 2 ends only worker 2; workers 1 and 3 keep the bridge and its address alive
    rc, out = call_cli(src, tmp, "--stop", "2", timeout=30)
    check("--stop 2 stops that one worker, not the bridge",
          rc == 0 and "Worker 2 stopped" in out and "surviving 2 keep" in out, f"rc={rc} out={out.strip()!r}")
    conn = httpclient.HTTPConnection("127.0.0.1", proxy_port, timeout=5)
    conn.request("POST", "/mcp", body, {"Authorization": f"Bearer {token}",
                                        "Content-Type": "application/json",
                                        "Accept": "application/json, text/event-stream"})
    r = conn.getresponse(); raw = r.read(); conn.close()
    payload = json.loads(raw.decode().split("data:", 1)[1]) if r.status == 200 else {}
    check("worker 1's token still answers after another worker's stop",
          r.status == 200 and payload.get("result", {}).get("serverInfo", {}).get("name") == "mock-decomp",
          f"status={r.status}")
    rc, out = call_cli(src, tmp, "--stop", "bogus", timeout=30)
    check("--stop bogus: says worker ids are numbers",
          rc == 2 and "numbers" in out, f"rc={rc} out={out.strip()!r}")

    # 9. --stop (no id) ends the whole bridge; the proxy stops answering
    rc, out = call_cli(src, tmp, "--stop", timeout=30)
    conn = httpclient.HTTPConnection("127.0.0.1", proxy_port, timeout=2)
    gone = False
    try:
        conn.request("GET", "/healthz")
        r = conn.getresponse(); r.read(); conn.close()
    except OSError:
        gone = True
    check("--stop ends the bridge (and the app still runs)",
          rc == 0 and "stopped" in out.lower() and gone, f"rc={rc} out={out.strip()!r} gone={gone}")

    # 10. with the bridge stopped, an unknown project is refused with the project list
    rc, out = call_cli(src, tmp, "--project", "bogus", timeout=60)
    check("unknown project: lists the projects instead",
          rc == 1 and "Choose a project" in out and "tag-force-2" in out, f"rc={rc} out={out.strip()!r}")

    mock.terminate(); mock.wait()
    return finish()


def finish():
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
