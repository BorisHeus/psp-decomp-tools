"""The MCP door's own contract: every tool, and every way a chat gets one wrong.

A chat arrives with the tool list and guesses — a field's name (`name` for `function`), a type (`"3"` for a
count), a tool (`gett_function`). The framework under this service answered those with its internals ("1
validation error for get_functionArguments", a pydantic class, an errors.pydantic.dev URL), which is a turn
spent reading a traceback instead of the game. The door (app/door.py) owns that conversation now, and these
tests are the law it answers to: *no* declared tool may produce a Python-shaped answer to a guessed call, the
audit must be clean over the whole surface, and a call that is right must still arrive at its handler.
"""

import json

import pytest

from .test_mcp_door import connection, door, open_session, rpc


def _registry(tmp_path):
    """The real server's tools, built the way the app builds them."""
    from decompnet.app import door as door_mod, tools
    from decompnet.app.engine import RomNetwork

    net = RomNetwork(tmp_path / "door.db", tmp_path)
    return door_mod.Door(tools.build_mcp(net, lambda ctx: (None, "")))


def test_the_audit_is_clean_over_every_tool(tmp_path):
    """A declaration that would answer a chat with a Python error fails here, not in a session."""
    registry = _registry(tmp_path)
    assert registry.audit() == []
    assert len(registry.tools()) >= 50  # the whole surface, not a handful


@pytest.mark.parametrize("guess", [({"zzz_not_a_field": 1}, "isn't a field of it"),
                                   ({"name": "x"}, "isn't a field of it")])
def test_an_undeclared_field_is_named_back(tmp_path, guess):
    arguments, expect = guess
    registry = _registry(tmp_path)
    for tool in registry.tools().values():
        _, why = registry.check(tool.name, arguments)
        assert why, f"{tool.name} accepted {arguments}"
        assert tool.name in why, (tool.name, why)
        assert expect in why or "did you mean" in why, (tool.name, why)
        assert "pydantic" not in why and "Traceback" not in why and "Arguments" not in why, why


def test_a_required_field_left_out_is_named(tmp_path):
    registry = _registry(tmp_path)
    for tool in registry.tools().values():
        _, why = registry.check(tool.name, {})
        if not tool.required:  # a tool that takes nothing answers a call with no arguments, as it should
            assert why == "", (tool.name, why)
            continue
        assert why, f"{tool.name} accepted a call with no arguments"
        for field in tool.required:
            assert f"`{field}`" in why, (tool.name, field, why)


def test_a_value_of_the_wrong_type_is_named_with_what_it_wants(tmp_path):
    registry = _registry(tmp_path)
    wants = {"string": "wants text", "integer": "wants a whole number", "number": "wants a number",
             "boolean": "wants true or false", "array": "wants a list", "object": "wants an object"}
    for tool in registry.tools().values():
        for field in tool.fields:
            if field.type not in wants:
                continue
            _, why = registry.check(tool.name, {field.name: object() if field.type != "string" else 12})
            if not why:
                continue  # a shape the door reads (a string that parses, a number for a number)
            assert f"`{field.name}`" in why and wants[field.type] in why, (tool.name, field.name, why)


def test_the_three_mistakes_read_as_one_sentence(tmp_path):
    registry = _registry(tmp_path)
    assert registry.check("get_function", {"name": "main"})[1] == (
        "error: get_function takes `function`. `name` isn't a field of it — did you mean `function`?")
    assert registry.check("get_function", {})[1] == "error: get_function takes `function`. `function` is required."
    assert registry.check("get_function", {"function": 12})[1] == (
        "error: get_function takes `function`. `function` wants text; it was sent 12.")
    unknown = registry.check("gett_function", {})[1]
    assert unknown.startswith("error: no tool named `gett_function` — did you mean `get_function`?"), unknown


def test_a_right_call_is_read_not_refused(tmp_path):
    """"3" for a count is the count 3: an unambiguous reading is taken, so a chat isn't sent back for JSON lessons."""
    registry = _registry(tmp_path)
    values, why = registry.check("claim_function", {"count": "3", "strategy": "easiest"})
    assert why == "" and values == {"count": 3, "strategy": "easiest"}, (values, why)
    values, why = registry.check("project_info", {})
    assert why == "" and values == {}, (values, why)


def _seeded(net):
    """The door's own subject is the contract, not an import's half-written rows: the seeded project gets the
    compiler, header and assembly a real import leaves behind, so a claim is a claim."""
    with net.store.tx() as db:
        pid = db.execute("SELECT id FROM projects WHERE slug='game'").fetchone()["id"]
        db.execute("UPDATE projects SET config=? WHERE id=?",
                   (json.dumps({"kind": "rom", "compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}}), pid))
        db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                   "VALUES(?,1,'typedef int s32;',NULL,'',0)", (pid,))
        db.execute("UPDATE functions SET asm='jr $ra\nnop', size=8 WHERE project_id=?", (pid,))


def test_the_wire_answers_in_the_doors_words(tmp_path):
    """The same three mistakes, over HTTP, as a chat sees them — plus an unknown tool, and a call that lands."""
    with door(tmp_path, 6821, net_hook=_seeded) as (client, _):
        headers, _ = open_session(client, connection(client)["token"])
        for arguments, expected in (({"name": "first"}, "did you mean `function`?"),
                                    ({}, "`function` is required."),
                                    ({"function": 12}, "wants text; it was sent 12")):
            _, result, error = rpc(client, headers, "tools/call",
                                  {"name": "get_function", "arguments": arguments}, rpc_id=3)
            assert error is None, error
            text = result["content"][0]["text"]
            assert result["isError"] is True, text
            assert text.startswith("error: get_function takes `function`."), text
            assert expected in text, text
            assert "pydantic" not in text and "validation error" not in text, text
        _, result, _ = rpc(client, headers, "tools/call",
                          {"name": "gett_function", "arguments": {}}, rpc_id=4)
        assert "did you mean `get_function`" in result["content"][0]["text"]
        _, result, _ = rpc(client, headers, "tools/call",
                          {"name": "claim_function", "arguments": {"count": "1", "strategy": "easiest"}}, rpc_id=5)
        text = result["content"][0]["text"]
        assert not result.get("isError"), text
        assert "CLAIMED" in text, text  # the coerced count reached the handler and claimed a function


class _Stub:
    """A server whose declaration is broken on purpose: the audit has to catch it, or it isn't an audit."""
    class _Manager:
        import types as _types

        _tools = {
            "odd": _types.SimpleNamespace(name="odd", description="", parameters={
                "type": "object", "properties": {"count": {"type": "weird"}}, "required": ["missing"]}),
        }

    _tool_manager = _Manager()


def test_the_audit_catches_a_declaration_that_would_answer_in_python():
    from decompnet.app import door as door_mod

    problems = door_mod.Door(_Stub()).audit()
    assert any("weird" in line for line in problems), problems
    assert any("missing" in line for line in problems), problems


def test_an_empty_registry_is_a_finding_not_a_pass():
    """An SDK that moved its shape must not leave the door quietly auditing nothing."""
    from decompnet.app import door as door_mod

    class _Empty:
        class _Manager:
            _tools = {}

        _tool_manager = _Manager()

    problems = door_mod.Door(_Empty()).audit()
    assert len(problems) == 1 and "found no tools" in problems[0], problems
