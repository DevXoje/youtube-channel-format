"""Readers for the deliverable formats of contract v3 (`docs/spec-v1.md`).

Each reader takes the text (or bytes) of one deliverable and returns its
parsed content, or raises `FormatError` with a short reason. Reading files
from a video folder goes through `read_text`/`read_bytes`, which refuse paths
that leave the folder.
"""

import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from channel_format.yaml_subset import YamlValue, parse_yaml

__all__ = [
    "FormatError",
    "exists",
    "Scene",
    "claims",
    "findings",
    "frontmatter",
    "normalize",
    "png_size",
    "read_bytes",
    "read_text",
    "read_yaml",
    "scenes",
    "script_blocks",
    "script_words",
    "sources",
]

_SOURCE: Final = re.compile(r"^- \[(S\d+)\] \S")
_CITE: Final = re.compile(r"\[(S\d+)\]")
_CLAIM: Final = re.compile(r"^- claim: (.+)$")
_FINDING: Final = re.compile(r"^- \[(blocking|major|minor)\] ")
_SCENE: Final = re.compile(r"^(\S+) \((.+)\)$")
_ASSETS: Final = re.compile(r"^assets:(.*)$")
_PNG: Final = b"\x89PNG\r\n\x1a\n"


class FormatError(ValueError):
    """A deliverable is missing or does not follow its format."""


def _inside(folder: Path, name: str) -> Path:
    path = (folder / name).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise FormatError(f"{name} is outside the video folder")
    return path


def exists(folder: Path, name: str) -> bool:
    """Whether `name` is a file inside `folder`; paths leaving it raise."""
    return _inside(folder, name).is_file()


def read_bytes(folder: Path, name: str) -> bytes:
    path = _inside(folder, name)
    if not path.is_file():
        raise FormatError(f"missing {name}")
    try:
        return path.read_bytes()
    except OSError as error:
        raise FormatError(f"unreadable {name}") from error


def read_text(folder: Path, name: str) -> str:
    try:
        return read_bytes(folder, name).decode("utf-8")
    except UnicodeDecodeError as error:
        raise FormatError(f"{name} is not valid UTF-8") from error


def read_yaml(folder: Path, name: str) -> dict[str, YamlValue]:
    try:
        return parse_yaml(read_text(folder, name))
    except FormatError:
        raise
    except ValueError as error:
        raise FormatError(f"malformed {name}: {error}") from error


def normalize(text: str) -> str:
    """Trimmed, whitespace collapsed, case-insensitive comparison key."""
    return " ".join(text.split()).casefold()


def frontmatter(text: str, name: str) -> dict[str, YamlValue]:
    """The YAML block between the opening `---` and the next `---` line."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise FormatError(f"{name} has no frontmatter")
    for end, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            try:
                return parse_yaml("\n".join(lines[1:end]))
            except ValueError as error:
                raise FormatError(
                    f"malformed frontmatter in {name}: {error}"
                ) from error
    raise FormatError(f"{name} has no frontmatter")


def _sections(text: str) -> list[tuple[str, list[str]]]:
    """`## heading` sections in order, each with its stripped lines."""
    out: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.startswith("## "):
            out.append((line[3:].strip(), []))
        elif out:
            out[-1][1].append(line.strip())
    return out


def _section(text: str, heading: str) -> list[str]:
    return [
        line for name, lines in _sections(text) if name == heading for line in lines
    ]


def sources(text: str) -> set[str]:
    """Distinct source ids declared under `## Sources`."""
    return {
        m.group(1) for line in _section(text, "Sources") if (m := _SOURCE.match(line))
    }


def claims(text: str) -> list[tuple[str, set[str]]]:
    """Each claim under `## Claims` with the source ids it cites."""
    out: list[tuple[str, set[str]]] = []
    for line in _section(text, "Claims"):
        if m := _CLAIM.match(line):
            body = m.group(1)
            text_only = _CITE.sub("", body).strip()
            out.append((text_only, set(_CITE.findall(body))))
    return out


def script_blocks(text: str) -> list[str]:
    """The `## <block>` headings of a script, in order."""
    return [name for name, _ in _sections(text)]


def script_words(text: str) -> int:
    """Words of the script, headings excluded."""
    return sum(
        len(line.split()) for line in text.splitlines() if not line.startswith("#")
    )


def findings(text: str) -> list[str]:
    """Severities (`blocking`, `major`, `minor`) of the `## Findings` lines."""
    return [
        m.group(1) for line in _section(text, "Findings") if (m := _FINDING.match(line))
    ]


@dataclass(frozen=True, slots=True)
class Scene:
    id: str
    block: str
    assets: tuple[str, ...]


def scenes(text: str) -> list[Scene]:
    """Storyboard scenes: `## <scene-id> (<script block>)` then `assets: a, b`."""
    out: list[Scene] = []
    for heading, lines in _sections(text):
        match = _SCENE.match(heading)
        if match is None:
            raise FormatError(f"not a scene heading: {heading}")
        first = next((line for line in lines if line), "")
        assets = _ASSETS.match(first)
        if assets is None:
            raise FormatError(f"scene {match.group(1)} has no assets line")
        names = tuple(a.strip() for a in assets.group(1).split(",") if a.strip())
        out.append(Scene(match.group(1), match.group(2).strip(), names))
    return out


def png_size(data: bytes, name: str) -> tuple[int, int]:
    """Width and height from a PNG header (IHDR)."""
    if len(data) < 24 or not data.startswith(_PNG) or data[12:16] != b"IHDR":
        raise FormatError(f"{name} is not a PNG")
    width, height = struct.unpack(">II", data[16:24])
    return width, height
