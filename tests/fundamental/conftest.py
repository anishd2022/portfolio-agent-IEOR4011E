"""Pytest supplies vectors so the embedding model is not downloaded."""

import re

import pytest

_WORDS = re.compile(r"[a-z0-9]+")


@pytest.fixture(autouse=True)
def _supplied_vectors(monkeypatch):
    monkeypatch.setattr("agent.fundamental.tools.search_filings._encoder", _lexical)


def _lexical(texts, *, query=False):
    rows = []
    for text in texts:
        vector = [0.0] * 128
        for token in _WORDS.findall(text.lower()):
            if len(token) < 3:
                continue
            vector[sum(ord(character) for character in token) % 128] += 1.0
        rows.append(vector)
    return rows
