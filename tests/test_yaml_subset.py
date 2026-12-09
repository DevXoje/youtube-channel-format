"""The block YAML subset used by channel repo files."""

import pytest

from channel_format import MalformedYamlError, parse_yaml


def test_nested_maps_lists_and_scalars() -> None:
    text = (
        "# comment\n"
        "schema: 1\n"
        "name: Math Shorts  # trailing comment\n"
        "ratio: 0.5\n"
        "on: true\n"
        "empty:\n"
        "quoted: 'it''s'\n"
        "brand:\n"
        "  logo: brand-logo\n"
        "  nested:\n"
        '    deep: "x: y"\n'
        "tags: [a, b]\n"
        "items:\n"
        "  - one\n"
        "  - two\n"
        "records:\n"
        "- phase: script\n"
        "  decision: approved\n"
        "- phase: research\n"
        "url: https://example.test/a\n"
    )
    assert parse_yaml(text) == {
        "schema": 1,
        "name": "Math Shorts",
        "ratio": 0.5,
        "on": True,
        "empty": None,
        "quoted": "it's",
        "brand": {"logo": "brand-logo", "nested": {"deep": "x: y"}},
        "tags": ["a", "b"],
        "items": ["one", "two"],
        "records": [
            {"phase": "script", "decision": "approved"},
            {"phase": "research"},
        ],
        "url": "https://example.test/a",
    }


def test_empty_document_is_an_empty_map() -> None:
    assert parse_yaml("") == {}
    assert parse_yaml("# only a comment\n\n") == {}


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("a: 1\na: 2\n", "line 2: duplicate key 'a'"),
        ("a:\n\tb: 1\n", "line 2: tabs are not allowed in indentation"),
        ("a: 1\n  b: 2\n", "line 2: unexpected indentation"),
        ("- a\n", "line 1: expected a map at the top level"),
        ("a: |\n  text\n", "line 1: unsupported YAML value"),
        ("a: {b: 1}\n", "line 1: unsupported YAML value"),
        ("a: &x 1\n", "line 1: unsupported YAML value"),
        ("a:\n  - x\n  b: 1\n", "line 3: expected '- item'"),
        ("not a key\n", "line 1: expected 'key: value'"),
    ],
)
def test_outside_the_subset_is_malformed(text: str, reason: str) -> None:
    with pytest.raises(MalformedYamlError) as error:
        parse_yaml(text)
    assert str(error.value) == reason
