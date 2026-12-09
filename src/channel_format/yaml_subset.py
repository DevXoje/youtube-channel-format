"""Parse the block YAML subset used by channel repo files (`*.yaml`).

Supported: a top-level map; nested block maps; block lists (`- item`) of
scalars or maps (`- key: value` with further keys aligned under the first);
flow string lists (`[a, b]`); scalars (null, booleans, numbers, quoted or
plain strings); `#` comments. Indentation is spaces only. Anything else (flow
maps, multi-line strings, anchors, tags) raises MalformedYamlError instead of
guessing.
"""

import json
import re
from dataclasses import dataclass
from typing import Final

type Scalar = int | float | str | bool | None
type YamlValue = Scalar | list[YamlValue] | dict[str, YamlValue]

_KEY: Final = re.compile(r"([A-Za-z_][A-Za-z0-9_-]*)[ \t]*:(?:[ \t]+(.*)|)$")
_INT: Final = re.compile(r"[-+]?[0-9]+")
_FLOAT: Final = re.compile(
    r"[-+]?(?:[0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)(?:[eE][-+]?[0-9]+)?"
)
_NULLS: Final = frozenset({"null", "Null", "NULL", "~"})
_TRUE: Final = frozenset({"true", "True", "TRUE"})
_FALSE: Final = frozenset({"false", "False", "FALSE"})


class MalformedYamlError(ValueError):
    """A file is outside the supported YAML subset."""


@dataclass(slots=True)
class _Line:
    number: int
    indent: int
    content: str

    @property
    def is_item(self) -> bool:
        return self.content == "-" or self.content.startswith("- ")


def parse_yaml(text: str) -> dict[str, YamlValue]:
    """Parse `text` as a map; raises MalformedYamlError."""
    lines = _lines(text.removeprefix("﻿"))
    if not lines:
        return {}
    if lines[0].is_item:
        raise MalformedYamlError(
            f"line {lines[0].number}: expected a map at the top level"
        )
    parser = _Parser(lines)
    value = parser.mapping(lines[0].indent)
    if parser.position < len(lines):
        line = lines[parser.position]
        raise MalformedYamlError(f"line {line.number}: unexpected indentation")
    return value


def _lines(text: str) -> list[_Line]:
    result: list[_Line] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        body = raw.lstrip(" ")
        if body.startswith("\t"):
            raise MalformedYamlError(
                f"line {number}: tabs are not allowed in indentation"
            )
        result.append(_Line(number, len(raw) - len(body), body.rstrip()))
    return result


class _Parser:
    def __init__(self, lines: list[_Line]) -> None:
        self.lines = lines
        self.position = 0

    def _peek(self) -> _Line | None:
        if self.position < len(self.lines):
            return self.lines[self.position]
        return None

    def mapping(self, indent: int) -> dict[str, YamlValue]:
        values: dict[str, YamlValue] = {}
        while (line := self._peek()) is not None and line.indent >= indent:
            if line.indent > indent:
                raise MalformedYamlError(f"line {line.number}: unexpected indentation")
            match = None if line.is_item else _KEY.match(line.content)
            if match is None:
                raise MalformedYamlError(f"line {line.number}: expected 'key: value'")
            key, raw = match.group(1), (match.group(2) or "").strip()
            if key in values:
                raise MalformedYamlError(f"line {line.number}: duplicate key {key!r}")
            self.position += 1
            if raw == "" or raw.startswith("#"):
                values[key] = self._nested(indent, allow_same_indent_list=True)
            else:
                values[key] = _scalar(raw, line.number)
        return values

    def sequence(self, indent: int, *, ends_at_key: bool = False) -> list[YamlValue]:
        items: list[YamlValue] = []
        while (line := self._peek()) is not None and line.indent >= indent:
            if line.indent > indent:
                raise MalformedYamlError(f"line {line.number}: unexpected indentation")
            if not line.is_item:
                if ends_at_key:
                    break
                raise MalformedYamlError(f"line {line.number}: expected '- item'")
            rest = line.content[1:]
            body = rest.lstrip(" ")
            if body == "" or body.startswith("#"):
                self.position += 1
                items.append(self._nested(indent, allow_same_indent_list=False))
            elif _KEY.match(body) is not None:
                # `- key: value` opens a map aligned on `key`; reparse in place.
                line.indent += 1 + len(rest) - len(body)
                line.content = body
                items.append(self.mapping(line.indent))
            else:
                self.position += 1
                items.append(_scalar(body, line.number))
        return items

    def _nested(self, indent: int, *, allow_same_indent_list: bool) -> YamlValue:
        line = self._peek()
        if line is None:
            return None
        if line.indent > indent:
            if line.is_item:
                return self.sequence(line.indent)
            return self.mapping(line.indent)
        if allow_same_indent_list and line.indent == indent and line.is_item:
            return self.sequence(indent, ends_at_key=True)
        return None


def _scalar(raw: str, number: int) -> YamlValue:
    if raw.startswith("["):
        if not raw.endswith("]"):
            raise MalformedYamlError(f"line {number}: unterminated list")
        inner = raw[1:-1].strip()
        if not inner:
            return []
        return [_plain_string(item.strip(), number) for item in inner.split(",")]
    if raw.startswith(("{", "|", ">", "&", "*", "!")):
        raise MalformedYamlError(f"line {number}: unsupported YAML value")
    if raw.startswith(('"', "'")):
        return _quoted(raw, number)
    text = _strip_comment(raw)
    if text in _NULLS:
        return None
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    if _INT.fullmatch(text):
        return int(text)
    if _FLOAT.fullmatch(text):
        return float(text)
    return text


def _plain_string(raw: str, number: int) -> str:
    if raw.startswith(('"', "'")):
        return _quoted(raw, number)
    return _strip_comment(raw)


def _quoted(raw: str, number: int) -> str:
    quote = raw[0]
    end = raw.rfind(quote)
    if end == 0:
        raise MalformedYamlError(f"line {number}: unterminated string")
    rest = raw[end + 1 :].strip()
    if rest and not rest.startswith("#"):
        raise MalformedYamlError(f"line {number}: text after quoted string")
    literal = raw[: end + 1]
    if quote == "'":
        return literal[1:-1].replace("''", "'")
    try:
        value: object = json.loads(literal)
    except json.JSONDecodeError as exc:
        raise MalformedYamlError(f"line {number}: invalid string") from exc
    if not isinstance(value, str):
        raise MalformedYamlError(f"line {number}: invalid string")
    return value


def _strip_comment(raw: str) -> str:
    position = raw.find(" #")
    return (raw[:position] if position >= 0 else raw).strip()
