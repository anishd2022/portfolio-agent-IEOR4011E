"""The validator composes the answer with the chat model by default. Graph tests stitch instead."""

import pytest


@pytest.fixture(autouse=True)
def _no_composer(monkeypatch):
    monkeypatch.setenv("VALIDATOR_COMPOSE", "stitch")
