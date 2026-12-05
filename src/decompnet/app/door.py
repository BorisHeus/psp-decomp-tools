"""The MCP door, built to one law: a chat never reads a Python exception.

A Vibe worker or any other chat arrives with the tool list and guesses. When it guesses a field's name
(`name` for `function`), a type (`"3"` for a count) or a tool (`gett_function`), the framework under this
service answers with its own internals — "1 validation error for get_functionArguments", a pydantic
class name, an errors.pydantic.dev URL — and a turn is spent reading a traceback instead of the game.
The door is the layer that owns that conversation instead: it reads the contract the server serves,
checks a call against it itself, and answers every miss in the same one sentence it uses for everything
else — the tool, what it takes, what was sent, and the nearest name that would have worked.

Three parts, one law each:

- `contract()`: the tools as the server declares them (name, fields, types, which are required), read
  off the framework's own registry so it is the contract it serves, never a copy that drifts.
- `check()`: a call against that contract, answering `(arguments the handler can take, "")` or
  `({}, the sentence to send back)`. Unambiguous shapes are read, not refused: `"3"` is the count 3,
  `"true"` is true. Everything else is named.
- `audit()`: every tool broken the three ways a chat breaks one (a field that doesn't exist, a required
  field left out, a value of the wrong type), so a declaration that would produce a dumb error is a
  failed boot check — `decomp check`, and the boot's own patch check — instead of a user's chat.

The middleware below is where it meets the wire: it runs before the framework's validation, so a call
either arrives at its handler with exactly the fields it declares, or never arrives at all.
"""

from __future__ import annotations

import difflib
import json
import logging
from dataclasses import dataclass, replace
from typing import Any

log = logging.getLogger("decompdecomp")

TYPES = {"string": str, "integer": int, "number": float, "boolean": bool, "array": list, "object": dict}
SHOWN = 3  # problems named in one answer: a list longer than this is a wrong tool, not a wrong field
CUTOFF = 0.6  # how close a guessed name has to be before the door names it instead of staying silent
# What a chat calls a thing when it hasn't read the field's name yet: the guesses real sessions made. A key the
# tool doesn't declare is read through this table before it's refused, because "name" for `function` is the
# mistake every model makes first, and the answer that teaches it is worth more than the refusal.
ALIASES = {"name": "function", "fn": "function", "func": "function", "function_name": "function",
           "address": "function", "addr": "function", "symbol": "function", "target": "function",
           "code": "source", "c": "source", "body": "source", "src": "source",
           "slug_ref": "slug", "project_slug": "slug", "proj": "slug",
           "n": "limit", "max": "limit", "num": "limit", "size": "limit",
           "file": "unit", "unit_name": "unit", "why": "note", "msg": "message", "text": "note"}


def _shown(value: Any) -> str:
    """A value as the sentence says it: JSON, so a chat sees the shape it actually sent."""
    try:
        text = json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        text = repr(value)
    return text if len(text) <= 40 else text[:37] + "..."


@dataclass(frozen=True)
class Field:
    """One argument of one tool, as its declaration says it."""
    name: str
    type: str  # one of TYPES, or "any" where the declaration says a union the door leaves to the handler
    required: bool
    default: Any = None
    description: str = ""

    @property
    def takes(self) -> str:
        return f"`{self.name}`" + ("" if self.required else " (optional)")


@dataclass(frozen=True)
class Tool:
    """One tool's contract."""
    name: str
    description: str
    fields: tuple[Field, ...]
    declared_required: tuple[str, ...] = ()  # as the declaration says it: an audit reads this against the fields

    @property
    def takes(self) -> str:
        return ("takes " + ", ".join(f.takes for f in self.fields)) if self.fields else "takes no arguments"

    @property
    def required(self) -> tuple[str, ...]:
        return tuple(f.name for f in self.fields if f.required)


def _kind(prop: dict) -> str:
    """A declared type as the door checks it: the JSON type, or "any" for a union or a free shape."""
    if isinstance(prop.get("type"), str):
        return prop["type"]
    for branch in prop.get("anyOf") or prop.get("oneOf") or ():
        if isinstance(branch, dict) and isinstance(branch.get("type"), str) and branch["type"] != "null":
            return branch["type"]
    return "any"


def _fields(schema: dict) -> tuple[Field, ...]:
    """A tool's arguments off its JSON schema, in declaration order."""
    required = set(schema.get("required") or ())
    props = schema.get("properties") or {}
    return tuple(Field(name=name, type=_kind(prop), required=name in required,
                       default=prop.get("default"), description=prop.get("description") or "")
                 for name, prop in props.items() if isinstance(prop, dict))


def _declared(mcp) -> dict[str, Any]:  # noqa: ANN001 - the framework's own server object
    """The tools the server declared, off the framework's registry: the contract it serves, never a copy that
    drifts. An SDK that moves this shape answers {} — the door then steps aside and the boot audit says so,
    which is a finding, never a silent pass."""
    manager = getattr(mcp, "_tool_manager", None)
    return dict(getattr(manager, "_tools", None) or {})


class Door:
    """The chat-facing contract of an MCP server: read it, check a call against it, answer the miss."""

    def __init__(self, mcp) -> None:  # noqa: ANN001 - the framework's own server object
        self.mcp = mcp

    # ------------------------------------------------------------------ the contract

    def tools(self) -> dict[str, Tool]:
        """Every declared tool by name."""
        return {name: Tool(name=name, description=getattr(tool, "description", "") or "",
                           fields=_fields(getattr(tool, "parameters", None) or {}),
                           declared_required=tuple((getattr(tool, "parameters", None) or {}).get("required") or ()))
                for name, tool in _declared(self.mcp).items()}

    def tool(self, name: str) -> Tool | None:
        return self.tools().get(name)

    # ------------------------------------------------------------------ one call

    def check(self, name: str, arguments: Any) -> tuple[dict[str, Any], str]:
        """`(the arguments its handler can take, "")`, or `({}, the sentence the chat gets instead)`."""
        tools = self.tools()
        tool = tools.get(name)
        if tool is None:
            near = difflib.get_close_matches(name, list(tools), n=1, cutoff=CUTOFF)
            return {}, (f"error: no tool named `{name}`" + (f" — did you mean `{near[0]}`?" if near else ".")
                        + f" tools/list has all {len(tools)}.")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return {}, (f"error: {tool.name} {tool.takes}, and they arrive as an object: this call sent "
                        f"{_shown(arguments)}.")
        known = {f.name: f for f in tool.fields}
        problems: list[str] = []
        values: dict[str, Any] = {}
        pointed: set[str] = set()
        for key, value in arguments.items():
            field = known.get(key)
            if field is None:
                near = difflib.get_close_matches(key, list(known), n=1, cutoff=CUTOFF) or \
                    ([ALIASES[key]] if ALIASES.get(key) in known else [])
                if near:
                    pointed.add(near[0])
                    problems.append(f"`{key}` isn't a field of it — did you mean `{near[0]}`?")
                else:
                    problems.append(f"`{key}` isn't a field of it.")
                continue
            read, problem = self._typed(field, value)
            if problem:
                problems.append(problem)
            else:
                values[key] = read
        for name_ in tool.required:
            if name_ not in arguments and name_ not in pointed:
                problems.append(f"`{name_}` is required.")
        if problems:
            return {}, self._words(tool, problems)
        return values, ""

    @staticmethod
    def _typed(field: Field, value: Any) -> tuple[Any, str]:
        """`(the value as the handler wants it, "")`, or `(value, what's wrong)`. A chat's "3" for a count is
        the count 3: an unambiguous reading is taken, so the answer isn't a lesson in JSON types."""
        kind = field.type
        if kind in ("any", "") or kind not in TYPES:
            return value, ""
        if kind == "string":
            if isinstance(value, str):
                return value, ""
            return value, f"`{field.name}` wants text; it was sent {_shown(value)}."
        if kind == "integer":
            if isinstance(value, int) and not isinstance(value, bool):
                return value, ""
            if isinstance(value, float) and value.is_integer():
                return int(value), ""
            if isinstance(value, str) and value.strip().lstrip("+-").isdigit():
                return int(value.strip()), ""
            return value, f"`{field.name}` wants a whole number; it was sent {_shown(value)}."
        if kind == "number":
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return value, ""
            try:
                return float(value), "" if str(value).strip() else f"`{field.name}` wants a number."
            except (TypeError, ValueError):
                return value, f"`{field.name}` wants a number; it was sent {_shown(value)}."
        if kind == "boolean":
            if isinstance(value, bool):
                return value, ""
            if isinstance(value, str) and value.strip().lower() in ("true", "false", "yes", "no", "1", "0"):
                return value.strip().lower() in ("true", "yes", "1"), ""
            return value, f"`{field.name}` wants true or false; it was sent {_shown(value)}."
        if kind == "array":
            if isinstance(value, list):
                return value, ""
            return value, f"`{field.name}` wants a list; it was sent {_shown(value)}."
        if isinstance(value, dict):
            return value, ""
        return value, f"`{field.name}` wants an object; it was sent {_shown(value)}."

    @staticmethod
    def _words(tool: Tool, problems: list[str]) -> str:
        """One sentence, the same shape for every miss: what the tool takes, then what went wrong."""
        shown = problems[:SHOWN]
        more = f" and {len(problems) - SHOWN} more" if len(problems) > SHOWN else ""
        return f"error: {tool.name} {tool.takes}. " + " ".join(shown) + more

    # ------------------------------------------------------------------ the wire

    async def __call__(self, ctx, call_next):  # noqa: ANN001 - the framework's own context
        """Every tools/call passes the door before the framework's own validation can answer for it."""
        if getattr(ctx, "method", "") != "tools/call" or not isinstance(ctx.params, dict):
            return await call_next(ctx)
        name = str(ctx.params.get("name") or "")
        values, why = self.check(name, ctx.params.get("arguments"))
        if why:
            return {"content": [{"type": "text", "text": why}], "isError": True}
        return await call_next(replace(ctx, params={**ctx.params, "arguments": values}))

    # ------------------------------------------------------------------ the audit

    def audit(self) -> list[str]:
        """Every tool, broken the three ways a chat breaks one: the answer must name the miss every time."""
        tools = self.tools()
        if not tools:
            return ["the door found no tools: the server's registry read nothing (an SDK that moved its shape?)"]
        problems: list[str] = []
        for tool in tools.values():
            problems += self._audit(tool)
        return problems

    def _audit(self, tool: Tool) -> list[str]:  # noqa: ANN001 - one Tool's contract under test
        """One tool's contract: its types are ones the door can check, and each way of getting it wrong answers."""
        found = []
        stray = sorted(set(tool.declared_required) - {f.name for f in tool.fields})
        if stray:
            found.append(f"{tool.name}: required {stray} isn't among the fields it declares (the schema disagrees "
                         f"with itself)")
        for field in tool.fields:
            if field.type not in ("any", *TYPES):
                found.append(f"{tool.name}.{field.name}: declared type {field.type!r} isn't one the door checks")
        if tool.required:
            _, why = self.check(tool.name, {})
            missing = [n for n in tool.required if f"`{n}`" not in why]
            if not why:
                found.append(f"{tool.name}: a call with no arguments was accepted, and {tool.required} are required")
            elif missing:
                found.append(f"{tool.name}: a call with no arguments didn't name {missing} as required")
        _, why = self.check(tool.name, {"zzz_not_a_field": 1})
        if not why:
            found.append(f"{tool.name}: a field it doesn't declare was accepted")
        elif "zzz_not_a_field" not in why:
            found.append(f"{tool.name}: an undeclared field wasn't named back to the chat")
        for field in tool.fields[:1]:  # one wrong type is enough: the reading is one function for every field
            wrong = {"integer": "not a number", "number": "not a number", "boolean": "not a boolean",
                     "array": "not a list", "object": "not an object", "string": 1234}.get(field.type)
            if wrong is None:
                continue
            _, why = self.check(tool.name, {field.name: wrong})
            if not why:
                found.append(f"{tool.name}.{field.name}: a {field.type} field accepted {_shown(wrong)}")
        return found


def audit(mcp) -> list[str]:  # noqa: ANN001 - the framework's own server object
    """`Door(mcp).audit()`, for a caller that has the server and nothing else."""
    return Door(mcp).audit()
