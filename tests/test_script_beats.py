"""`script.json` beats reader and the shared duration estimate (#43)."""

import json

import pytest

from channel_format.formats import Beat, FormatError, beats, estimated_duration_s


def _doc(*items: object) -> str:
    return json.dumps({"beats": list(items)})


def _beat(**overrides: object) -> dict[str, object]:
    return {"id": "b1", "block": "hook", "text": "one two", "hold_s": 0} | overrides


def _fixture() -> str:
    """Nine beats: 400 words and 67 s of hold_s."""
    words = [45, 45, 45, 45, 45, 45, 45, 45, 40]
    holds = [6, 8, 7, 9, 5, 8, 7, 9, 8]
    items = [
        _beat(id=f"b{n + 1}", text=" ".join(["w"] * w), hold_s=h)
        for n, (w, h) in enumerate(zip(words, holds, strict=True))
    ]
    return _doc(*items)


def test_reads_beats_in_order() -> None:
    text = _doc(_beat(), _beat(id="b2", block="body", text="x", hold_s=1.5))
    assert beats(text) == [
        Beat("b1", "hook", "one two", 0.0),
        Beat("b2", "body", "x", 1.5),
    ]


def test_nine_beat_fixture_is_227_seconds_at_150_wpm() -> None:
    assert estimated_duration_s(beats(_fixture()), 150) == 227


def test_words_are_whitespace_separated() -> None:
    items = beats(_doc(_beat(text="  a  b\tc\nd  ", hold_s=2)))
    assert estimated_duration_s(items, 60) == 4 * 1 + 2


@pytest.mark.parametrize("key", ["id", "block", "text", "hold_s"])
def test_missing_key_raises(key: str) -> None:
    item = _beat()
    del item[key]
    with pytest.raises(FormatError):
        beats(_doc(item))


def test_unknown_key_raises() -> None:
    with pytest.raises(FormatError, match="unknown key extra"):
        beats(_doc(_beat(extra=1)))


@pytest.mark.parametrize("raw", ["b01x", "B1", "b١", "b1 ", "b", "s1", 1, None])
def test_bad_id_raises(raw: object) -> None:
    with pytest.raises(FormatError, match="id must be"):
        beats(_doc(_beat(id=raw)))


def test_leading_zero_id_is_well_formed() -> None:
    # `^b[0-9]+$`: b01 matches the pattern; uniqueness is by exact string.
    assert beats(_doc(_beat(id="b01")))[0].id == "b01"


def test_duplicate_id_raises() -> None:
    with pytest.raises(FormatError, match="duplicate beat id b1"):
        beats(_doc(_beat(), _beat()))


def test_duplicate_json_key_raises() -> None:
    text = (
        '{"beats": [{"id": "b1", "id": "b2", "block": "h", "text": "", "hold_s": 0}]}'
    )
    with pytest.raises(FormatError, match="malformed"):
        beats(text)


@pytest.mark.parametrize("raw", ["NaN", "Infinity", "-Infinity", "1e999", "-1", "true"])
def test_bad_hold_s_raises(raw: str) -> None:
    text = '{"beats": [{"id": "b1", "block": "h", "text": "", "hold_s": ' + raw + "}]}"
    with pytest.raises(FormatError):
        beats(text)


@pytest.mark.parametrize("raw", ["[]", '"x"', "null", '{"beats": {}}', "{}", "nope"])
def test_not_an_object_with_beats_raises(raw: str) -> None:
    with pytest.raises(FormatError):
        beats(raw)


@pytest.mark.parametrize("field", ["text", "block"])
def test_non_string_field_raises(field: str) -> None:
    with pytest.raises(FormatError, match=f"{field} must be a string"):
        beats(_doc(_beat(**{field: 3})))


def test_beat_not_an_object_raises() -> None:
    with pytest.raises(FormatError, match="must be an object"):
        beats(_doc("b1"))


@pytest.mark.parametrize("wpm", [0, -1, True, float("nan"), float("inf")])
def test_bad_words_per_minute_raises(wpm: float) -> None:
    with pytest.raises(FormatError):
        estimated_duration_s([], wpm)


def test_errors_are_short() -> None:
    with pytest.raises(FormatError) as caught:
        beats(_doc(_beat(id="b" + "x" * 5000)))
    assert len(str(caught.value)) < 200
