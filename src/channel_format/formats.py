"""Readers for the deliverable formats of contract v4 (`docs/spec-v1.md`).

Each reader takes the text (or bytes) of one deliverable and returns its
parsed content, or raises `FormatError` with a short reason. Reading files
from a video folder goes through `read_text`/`read_bytes`, which refuse paths
that leave the folder and, through `files.find_exact`, symlinks, name variants
(case or Unicode form) and anything but a regular file.
"""

import json
import math
import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from channel_format.files import FileRuleError, find_exact
from channel_format.yaml_subset import YamlValue, parse_yaml

__all__ = [
    "MAX_PANEL_IMAGE_BYTES",
    "MAX_STORYBOARD_JSON_BYTES",
    "TRANSITIONS",
    "Beat",
    "FormatError",
    "Panel",
    "exists",
    "media_path",
    "panels",
    "read_capped",
    "Scene",
    "claims",
    "findings",
    "frontmatter",
    "normalize",
    "beats",
    "estimated_duration_s",
    "png_size",
    "read_bytes",
    "read_text",
    "read_yaml",
    "scenes",
    "script_blocks",
    "script_markdown",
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
_PANEL_ID: Final = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_STORYBOARD_JSON_BYTES: Final = 1024 * 1024
MAX_PANEL_IMAGE_BYTES: Final = 5 * 1024 * 1024
TRANSITIONS: Final = ("cut", "fade", "dissolve")
_REQUIRED: Final = ("id", "block", "narration", "duration_s", "assets")
_BEAT_ID: Final = re.compile(r"b[0-9]+", re.ASCII)
_BEAT_KEYS: Final = ("id", "block", "text", "hold_s")
_OPTIONAL: Final = ("shot", "caption", "transition", "image", "notes")


class FormatError(ValueError):
    """A deliverable is missing or does not follow its format."""


def _locate(folder: Path, name: str) -> Path | None:
    """The exact regular file `name` in `folder`, None when absent; paths
    leaving the folder, symlinks and name variants raise."""
    if not (folder / name).resolve().is_relative_to(folder.resolve()):
        raise FormatError(f"{name} is outside the video folder")
    try:
        return find_exact(folder, name)
    except FileRuleError as error:
        raise FormatError(str(error)) from error


def _file(folder: Path, name: str) -> Path:
    path = _locate(folder, name)
    if path is None:
        raise FormatError(f"missing {name}")
    return path


def exists(folder: Path, name: str) -> bool:
    """Whether `name` is an exact regular file inside `folder`; paths leaving
    it, symlinks and name variants raise."""
    return _locate(folder, name) is not None


def media_path(folder: Path, name: str) -> Path:
    """The path an external tool reads for `name`, held to the same rule as
    the readers; an absent file is left to the tool to report."""
    return _locate(folder, name) or folder / name


def read_bytes(folder: Path, name: str) -> bytes:
    path = _file(folder, name)
    try:
        return path.read_bytes()
    except OSError as error:
        raise FormatError(f"unreadable {name}") from error


def read_capped(folder: Path, name: str, limit: int) -> bytes:
    """Like `read_bytes`, but refuses files larger than `limit` bytes."""
    path = _file(folder, name)
    too_big = FormatError(f"{name} is larger than {limit} bytes")
    try:
        if path.stat().st_size > limit:
            raise too_big
        with path.open("rb") as handle:
            data = handle.read(limit + 1)
    except OSError as error:
        raise FormatError(f"unreadable {name}") from error
    if len(data) > limit:
        raise too_big
    return data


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


@dataclass(frozen=True, slots=True)
class Panel:
    """One `storyboard.json` panel; the file order is the video order."""

    id: str
    block: str
    narration: str
    duration_s: float
    assets: tuple[str, ...]
    shot: str = ""
    caption: str = ""
    transition: str = ""
    image: str = ""
    notes: str = ""


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    out: dict[str, object] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key {key}")
        out[key] = value
    return out


def _no_constant(name: str) -> object:
    raise ValueError(f"not a JSON number: {name}")


def _positive_finite(value: float) -> bool:
    try:
        return math.isfinite(value) and value > 0
    except OverflowError:
        return False


def _panel(item: object) -> Panel:
    if not isinstance(item, dict):
        raise FormatError("every panel must be an object")
    fields: dict[str, object] = item  # pyright: ignore[reportUnknownVariableType]
    raw_id = fields.get("id")
    if not isinstance(raw_id, str) or not _PANEL_ID.fullmatch(raw_id):
        shown = str(raw_id)[:80]
        raise FormatError(f"panel {shown}: id must be [A-Za-z0-9_-], up to 64")
    where = f"panel {raw_id}"
    for key in fields:
        if key not in _REQUIRED and key not in _OPTIONAL:
            raise FormatError(f"{where}: unknown key {key}")
    text: dict[str, str] = {}
    for key in ("block", "narration", *_OPTIONAL):
        value = fields.get(key, "")
        if key in _REQUIRED and key not in fields:
            raise FormatError(f"{where}: missing {key}")
        if not isinstance(value, str):
            raise FormatError(f"{where}: {key} must be a string")
        text[key] = value
    duration = fields.get("duration_s")
    if (
        isinstance(duration, bool)
        or not isinstance(duration, int | float)
        or not _positive_finite(duration)
    ):
        raise FormatError(f"{where}: duration_s must be a positive number")
    assets = fields.get("assets")
    if not isinstance(assets, list) or not all(
        isinstance(a, str)
        for a in assets  # pyright: ignore[reportUnknownVariableType]
    ):
        raise FormatError(f"{where}: assets must be a list of strings")
    if text["transition"] and text["transition"] not in TRANSITIONS:
        raise FormatError(f"{where}: transition must be cut, fade or dissolve")
    if text["image"] and text["image"] != f"images/{raw_id}.png":
        raise FormatError(f"{where}: image must be images/{raw_id}.png")
    return Panel(
        raw_id,
        text["block"],
        text["narration"],
        float(duration),
        tuple(assets),  # pyright: ignore[reportUnknownArgumentType]
        **{key: text[key] for key in _OPTIONAL},
    )


def panels(data: bytes) -> list[Panel]:
    """The panels of `storyboard.json`; unknown keys and duplicate ids raise."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise FormatError("storyboard.json is not valid UTF-8") from error
    try:
        document: object = json.loads(
            text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant
        )
    except (ValueError, RecursionError) as error:
        raise FormatError(f"malformed storyboard.json: {error}") from error
    if (
        not isinstance(document, dict)
        or list(document) != ["panels"]  # pyright: ignore[reportUnknownArgumentType]
        or not isinstance(document["panels"], list)
    ):
        raise FormatError("storyboard.json must be an object with panels")
    items: list[object] = document["panels"]  # pyright: ignore[reportUnknownVariableType]
    out = [_panel(item) for item in items]
    seen: set[str] = set()
    for item in out:
        if item.id in seen:
            raise FormatError(f"duplicate panel id {item.id}")
        seen.add(item.id)
    return out


@dataclass(frozen=True, slots=True)
class Beat:
    """One `script.json` beat; the file order is the video order."""

    id: str
    block: str
    text: str
    hold_s: float


def _beat(item: object) -> Beat:
    if not isinstance(item, dict):
        raise FormatError("every beat must be an object")
    fields: dict[str, object] = item  # pyright: ignore[reportUnknownVariableType]
    raw_id = fields.get("id")
    if not isinstance(raw_id, str) or not _BEAT_ID.fullmatch(raw_id):
        raise FormatError(f"beat {str(raw_id)[:80]!r}: id must be b<number>")
    where = f"beat {raw_id}"
    for key in fields:
        if key not in _BEAT_KEYS:
            raise FormatError(f"{where}: unknown key {str(key)[:80]}")
    for key in _BEAT_KEYS:
        if key not in fields:
            raise FormatError(f"{where}: missing {key}")
    block, text, hold = fields["block"], fields["text"], fields["hold_s"]
    if not isinstance(block, str):
        raise FormatError(f"{where}: block must be a string")
    if not isinstance(text, str):
        raise FormatError(f"{where}: text must be a string")
    if (
        isinstance(hold, bool)
        or not isinstance(hold, int | float)
        or not _non_negative_finite(hold)
    ):
        raise FormatError(f"{where}: hold_s must be a number >= 0")
    return Beat(raw_id, block, text, float(hold))


def _non_negative_finite(value: float) -> bool:
    try:
        return math.isfinite(value) and value >= 0
    except OverflowError:
        return False


def beats(text: str) -> list[Beat]:
    """The beats of `script.json`; unknown keys and duplicate ids raise."""
    try:
        document: object = json.loads(
            text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant
        )
    except (ValueError, RecursionError) as error:
        raise FormatError(f"malformed script.json: {str(error)[:120]}") from error
    if (
        not isinstance(document, dict)
        or list(document) != ["beats"]  # pyright: ignore[reportUnknownArgumentType]
        or not isinstance(document["beats"], list)
    ):
        raise FormatError("script.json must be an object with beats")
    items: list[object] = document["beats"]  # pyright: ignore[reportUnknownVariableType]
    out = [_beat(item) for item in items]
    seen: set[str] = set()
    for item in out:
        if item.id in seen:
            raise FormatError(f"duplicate beat id {item.id}")
        seen.add(item.id)
    return out


def estimated_duration_s(items: list[Beat], words_per_minute: object) -> float:
    """Seconds: each beat's whitespace-separated words / wpm * 60 + hold_s."""
    if (
        isinstance(words_per_minute, bool)
        or not isinstance(words_per_minute, int | float)
        or not _positive_finite(words_per_minute)
    ):
        raise FormatError("words_per_minute must be a positive number")
    return sum(
        len(item.text.split()) / words_per_minute * 60 + item.hold_s for item in items
    )


def script_markdown(items: list[Beat]) -> str:
    """The `script.md` that `channel-format script-md` generates from the beats:
    a `## <block>` heading each time the block changes, then each beat's text
    as its own paragraph (contract v5)."""
    parts: list[str] = []
    block: str | None = None
    for item in items:
        if item.block != block:
            parts.append(f"## {item.block}")
            block = item.block
        parts.append(item.text.strip())
    return "\n\n".join(parts) + "\n" if parts else ""
