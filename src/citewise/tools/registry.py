"""Turn plain Python functions into tools: JSON schema from type hints, validation, execution."""

from __future__ import annotations

import inspect
import re
import types
import typing
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from citewise.types import ToolCall, ToolResult, ToolSpec

_JSON_TYPES: dict[type, str] = {str: "string", int: "integer", float: "number", bool: "boolean"}
MAX_RESULT_CHARS = 20_000


class ToolError(Exception):
    """Raise inside a tool to return a clean error message to the model."""


@dataclass
class Tool:
    spec: ToolSpec
    fn: Callable[..., Any]


def _param_docs(doc: str) -> dict[str, str]:
    """Parse `name: description` lines from a Google-style `Args:` section."""
    out: dict[str, str] = {}
    in_args = False
    for line in doc.splitlines():
        stripped = line.strip()
        if stripped.lower() in ("args:", "arguments:"):
            in_args = True
            continue
        if in_args:
            m = re.match(r"(\w+)\s*(\(.*?\))?:\s*(.+)", stripped)
            if m:
                out[m.group(1)] = m.group(3)
            elif stripped and not line.startswith((" ", "\t")):
                break
    return out


def _json_type(annotation: Any) -> dict[str, Any]:
    origin = typing.get_origin(annotation)
    if origin in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            return _json_type(args[0])
    if origin is list:
        (item,) = typing.get_args(annotation) or (str,)
        return {"type": "array", "items": _json_type(item)}
    if origin is typing.Literal:
        return {"type": "string", "enum": list(typing.get_args(annotation))}
    if annotation in _JSON_TYPES:
        return {"type": _JSON_TYPES[annotation]}
    raise TypeError(f"unsupported tool parameter type: {annotation!r}")


def tool_from_function(fn: Callable[..., Any], name: str | None = None) -> Tool:
    doc = inspect.getdoc(fn) or ""
    summary = doc.split("\n\nArgs:")[0].split("\nArgs:")[0].strip()
    if not summary:
        raise ValueError(f"tool {fn.__name__} needs a docstring: the model reads it")
    pdocs = _param_docs(doc)
    hints = typing.get_type_hints(fn)
    props: dict[str, Any] = {}
    required: list[str] = []
    for pname, param in inspect.signature(fn).parameters.items():
        schema = _json_type(hints.get(pname, str))
        if pname in pdocs:
            schema["description"] = pdocs[pname]
        props[pname] = schema
        if param.default is inspect.Parameter.empty:
            required.append(pname)
    params = {
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": False,
    }
    return Tool(ToolSpec(name or fn.__name__, summary, params), fn)


class ToolRegistry:
    def __init__(self, functions: list[Callable[..., Any]] | None = None) -> None:
        self._tools: dict[str, Tool] = {}
        for fn in functions or []:
            self.register(fn)

    def register(self, fn: Callable[..., Any], name: str | None = None) -> None:
        t = tool_from_function(fn, name)
        if t.spec.name in self._tools:
            raise ValueError(f"duplicate tool name {t.spec.name!r}")
        self._tools[t.spec.name] = t

    @property
    def specs(self) -> list[ToolSpec]:
        return [t.spec for t in self._tools.values()]

    def execute(self, call: ToolCall) -> ToolResult:
        t = self._tools.get(call.name)
        if t is None:
            return ToolResult(call.id, f"Unknown tool {call.name!r}.", is_error=True)
        problem = _validate(t.spec.parameters, call.arguments)
        if problem:
            return ToolResult(call.id, f"Invalid arguments: {problem}", is_error=True)
        try:
            out = t.fn(**call.arguments)
        except ToolError as e:
            return ToolResult(call.id, str(e), is_error=True)
        except Exception as e:  # a buggy tool must not crash the agent loop
            return ToolResult(call.id, f"Tool failed: {type(e).__name__}: {e}", is_error=True)
        text = out if isinstance(out, str) else repr(out)
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + f"\n[truncated: {len(text)} chars total]"
        return ToolResult(call.id, text)


def _validate(schema: dict[str, Any], args: dict[str, Any]) -> str | None:
    props = schema["properties"]
    missing = [r for r in schema["required"] if r not in args]
    if missing:
        return f"missing {missing}"
    extra = [k for k in args if k not in props]
    if extra:
        return f"unexpected {extra}"
    checks = {
        "string": str,
        "integer": int,
        "number": (int, float),
        "boolean": bool,
        "array": list,
    }
    for k, v in args.items():
        expected = checks.get(props[k].get("type"))
        bad_bool = isinstance(v, bool) and props[k].get("type") in ("integer", "number")
        if expected and (not isinstance(v, expected) or bad_bool):
            return f"{k} should be {props[k]['type']}"
        if "enum" in props[k] and v not in props[k]["enum"]:
            return f"{k} must be one of {props[k]['enum']}"
    return None
