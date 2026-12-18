"""Responses API text extraction."""

import pytest

from src.llm.client import _responses_text


def test_output_text_shortcut() -> None:
    assert _responses_text({"output_text": "hi"}) == "hi"


def test_output_blocks() -> None:
    data = {
        "output": [
            {"type": "reasoning"},
            {
                "content": [
                    {"type": "output_text", "text": "a"},
                    {"type": "output_text", "text": "b"},
                ]
            },
        ]
    }
    assert _responses_text(data) == "ab"


def test_empty_payload_raises() -> None:
    with pytest.raises(ValueError):
        _responses_text({"output": []})
