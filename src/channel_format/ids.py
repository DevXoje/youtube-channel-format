"""IDs in a channel repo and the global video id `<prefix>.<video-id>`."""

import re
from typing import Final

ID_PATTERN: Final = r"^[A-Za-z0-9][A-Za-z0-9_-]*$"
"""Channel, video and asset IDs: no dots, slashes or spaces."""
PREFIX_PATTERN: Final = r"^[a-z0-9]+$"
"""Channel prefix: lowercase letters and digits only."""
PREFIX_MAX_LENGTH: Final = 16
SEPARATOR: Final = "."
"""Cannot appear in a prefix or an id, so a global id splits unambiguously."""

_ID: Final = re.compile(ID_PATTERN)
_PREFIX: Final = re.compile(PREFIX_PATTERN)


def _valid_prefix(prefix: str) -> bool:
    return len(prefix) <= PREFIX_MAX_LENGTH and _PREFIX.match(prefix) is not None


def global_video_id(prefix: str, video_id: str) -> str:
    """Build `<prefix>.<video-id>`; raises ValueError on an invalid part."""
    if not _valid_prefix(prefix):
        raise ValueError(f"invalid channel prefix: {prefix!r}")
    if _ID.match(video_id) is None:
        raise ValueError(f"invalid video id: {video_id!r}")
    return f"{prefix}{SEPARATOR}{video_id}"


def parse_global_video_id(text: str) -> tuple[str, str]:
    """Split `<prefix>.<video-id>` into its parts; raises ValueError."""
    prefix, separator, video_id = text.partition(SEPARATOR)
    if not separator or not _valid_prefix(prefix) or _ID.match(video_id) is None:
        raise ValueError(f"invalid global video id: {text!r}")
    return prefix, video_id
