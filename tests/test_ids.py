"""Global video ids: `<prefix>.<video-id>`."""

import pytest

from channel_format import global_video_id, parse_global_video_id


def test_build_and_parse_round_trip() -> None:
    assert global_video_id("math", "why-primes-matter") == "math.why-primes-matter"
    assert parse_global_video_id("math.why-primes-matter") == (
        "math",
        "why-primes-matter",
    )


@pytest.mark.parametrize(
    ("prefix", "video_id"),
    [
        ("Math", "why"),
        ("ma-th", "why"),
        ("", "why"),
        ("abcdefghijklmnopq", "why"),
        ("math", "a.b"),
        ("math", ""),
        ("math", "bad id"),
        ("math", "-why"),
    ],
)
def test_build_rejects_invalid_parts(prefix: str, video_id: str) -> None:
    with pytest.raises(ValueError, match="invalid"):
        global_video_id(prefix, video_id)


@pytest.mark.parametrize(
    "text",
    ["math", "math.", ".why", "math.a.b", "Math.why", "math.bad id", ""],
)
def test_parse_rejects_malformed_ids(text: str) -> None:
    with pytest.raises(ValueError, match="invalid global video id"):
        parse_global_video_id(text)
